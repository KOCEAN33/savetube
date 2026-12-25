"""The format watch of stored lives.

YouTube serves a live's VOD first in H.264 with AAC or Opus, and adds VP9 or
AV1 at full resolution hours or days after the stream, if ever. A running live
serves only AAC audio (140), while its VOD serves Opus (251) from the start.
For WATCH_DAYS after a stored live aired, the scheduler probes its
formats every PROBE_EVERY and queues a replace job for a stream that a better
one can take the place of (savetube.jobs.replace).

A user's probe from the video page lists the formats of any complete video
now. A video without a watch gets a row no automatic probe or replace touches."""

import asyncio
import logging
import shutil
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from savetube import cookies, formats, logs, membership
from savetube.config import Settings
from savetube.containment import UnsafePath, checked_dir, contained
from savetube.db.models import (
    STREAMS_ONLY,
    FormatWatch,
    Job,
    JobKind,
    JobState,
    Video,
    VideoState,
)
from savetube.integrity import IntegrityFailed, Tools
from savetube.layout import LIVE_STATUSES, VideoType
from savetube.logs import emit
from savetube.ytdl import members_only

log = logging.getLogger(__name__)

WATCH_DAYS = timedelta(days=7)
PROBE_EVERY = timedelta(hours=6)
# Where a replace moves the first stored file, on the archive's filesystem,
# so the move is a hard link.
ORIGINALS_DIR = ".originals"
# How long the original of a swap outside an open watch stays.
ORIGINAL_KEPT = timedelta(days=7)

# Reads a video id's info dict, formats included, with an optional cookie file.
Probe = Callable[[str, Path | None], dict[str, Any]]

_ACTIVE = (JobState.QUEUED, JobState.RUNNING)


def is_live(video: Video) -> bool:
    return video.live_status in LIVE_STATUSES


def aired_at(video: Video) -> datetime | None:
    """When the live aired: yt-dlp's `release_timestamp`, else `timestamp`,
    else the upload date at midnight UTC."""
    info = video.info or {}
    for field in ("release_timestamp", "timestamp"):
        if info.get(field) is not None:
            return datetime.fromtimestamp(info[field], UTC)
    if video.upload_date is not None:
        return datetime.combine(video.upload_date, time(), UTC)
    return None


async def start(session: AsyncSession, video: Video, now: datetime) -> None:
    """Start the watch of a live video that just turned complete, unless it
    aired WATCH_DAYS or more before `now` or its air time is unknown, as for a
    past live a backfill stores. A video already watched keeps its watch. The
    caller commits."""
    if video.state is not VideoState.COMPLETE or not is_live(video):
        return
    aired = aired_at(video)
    if aired is None or aired <= now - WATCH_DAYS:
        return
    await session.execute(
        insert(FormatWatch)
        .values(video_id=video.id, started_at=aired)
        .on_conflict_do_nothing(index_elements=["video_id"])
    )


def media_path(archive_root: Path, video: Video) -> Path | None:
    """The stored media file, `<video dir>/<video id>.<ext>`."""
    ext = (video.info or {}).get("ext")
    directory = checked_dir(archive_root, video)
    if directory is None or not ext:
        return None
    return directory / f"{video.id}.{ext}"


def probe_duration(path: Path, tools: Tools) -> float | None:
    """The file's duration from ffprobe, None without ffprobe or a duration."""
    probed = tools.probe(path)
    found = ((probed or {}).get("format") or {}).get("duration")
    return float(found) if found is not None else None


async def replace_active(session: AsyncSession, video_id: str) -> Job | None:
    return await session.scalar(
        select(Job)
        .where(Job.video_id == video_id, Job.kind == JobKind.REPLACE, Job.state.in_(_ACTIVE))
        .limit(1)
    )


def ends_at(watch: FormatWatch) -> datetime | None:
    """None for a row without an automatic watch."""
    return None if watch.started_at is None else watch.started_at + WATCH_DAYS


def is_open(watch: FormatWatch, now: datetime) -> bool:
    """The automatic watch runs: it probes and queues replaces."""
    end = ends_at(watch)
    return end is not None and watch.ended_at is None and now < end


class NotComplete(Exception):
    pass


async def probe_now(
    sessionmaker: async_sessionmaker,
    settings: Settings,
    video_id: str,
    *,
    probe: Probe,
    tools: Tools,
    lock: asyncio.Lock,
    now: datetime | None = None,
) -> None:
    """The user's probe of a complete video. It counts as the probe of an
    open watch, and on any other row only stores the formats. A video without
    a row gets one without an automatic watch. Raises LookupError for an
    unknown video, NotComplete for one not stored complete."""
    async with sessionmaker() as session:
        video = await session.get(Video, video_id)
        if video is None:
            raise LookupError(video_id)
        if video.state is not VideoState.COMPLETE:
            raise NotComplete(video_id)
        await session.execute(
            insert(FormatWatch)
            .values(video_id=video_id, started_at=None)
            .on_conflict_do_nothing(index_elements=["video_id"])
        )
        await session.commit()
    emit(log, logging.INFO, "watch.probe_requested", video=video_id)
    async with lock:
        await check(
            sessionmaker,
            settings,
            video_id,
            probe=probe,
            tools=tools,
            now=now or datetime.now(UTC),
        )


async def watch_formats(
    sessionmaker: async_sessionmaker,
    settings: Settings,
    *,
    probe: Probe,
    tools: Tools,
    lock: asyncio.Lock,
    now: datetime | None = None,
) -> None:
    """End the watches past WATCH_DAYS, delete the originals past their
    keep, then probe each watch that is due. `lock` keeps the probes one at a
    time with the user's (probe_now)."""
    now = now or datetime.now(UTC)
    await end_watches(sessionmaker, settings, now)
    await drop_originals(sessionmaker, settings, now)
    async with sessionmaker() as session:
        due = list(
            await session.scalars(
                select(FormatWatch.video_id)
                .join(Video, Video.id == FormatWatch.video_id)
                .where(
                    FormatWatch.ended_at.is_(None),
                    FormatWatch.started_at > now - WATCH_DAYS,
                    Video.state == VideoState.COMPLETE,
                    FormatWatch.checked_at.is_(None)
                    | (FormatWatch.checked_at <= now - PROBE_EVERY),
                )
                .order_by(FormatWatch.checked_at.nulls_first(), FormatWatch.video_id)
            )
        )
    # One at a time: every probe counts against YouTube's request limits.
    for video_id in due:
        with logs.context(video=video_id):
            try:
                async with lock:
                    await check(sessionmaker, settings, video_id, probe=probe, tools=tools, now=now)
            except Exception as e:
                emit(
                    log,
                    logging.ERROR,
                    "watch.failed",
                    video=video_id,
                    reason=logs.error_text(e),
                    exc_info=True,
                )


async def check(
    sessionmaker: async_sessionmaker,
    settings: Settings,
    video_id: str,
    *,
    probe: Probe,
    tools: Tools,
    now: datetime,
) -> Job | None:
    """Probe one video with a row and store what it found. Only an open
    watch queues a replace. Returns the replace job it queued, if any.

    A live can turn members-only after it ends. A members-only refusal of the
    general profile marks the video members-only, so its replace jobs take
    the member profile, and the probe runs once more with that profile."""
    async with sessionmaker() as session:
        video = await session.get(Video, video_id)
        if video.type is VideoType.MEMBERS:
            profile = await membership.member_profile(
                session, video.channel_id, cookies.profiles(settings)
            )
        else:
            profile = await cookies.general(session)
    try:
        try:
            info = await _probe_as(probe, settings, video_id, profile)
        except Exception as e:
            if video.type is VideoType.MEMBERS or not members_only(str(e)):
                raise
            profile = await membership.mark_members(sessionmaker, settings, video_id)
            if profile is None:
                raise
            emit(log, logging.INFO, "watch.member_retry", video=video_id, cookies=profile)
            info = await _probe_as(probe, settings, video_id, profile)
    except Exception as e:
        info, error, reason = None, logs.clip(f"{type(e).__name__}: {e}"), logs.error_text(e)
    stored_duration = None
    media = media_path(settings.archive_root, video)
    async with sessionmaker() as session:
        watch = await session.get(FormatWatch, video_id)
        watch.checked_at = now
        if info is None:
            watch.probe_error = error
            await session.commit()
            emit(log, logging.WARNING, "watch.probe_failed", video=video_id, reason=reason)
            return None
        if watch.stored_duration is None and media is not None:
            try:
                stored_duration = await asyncio.to_thread(probe_duration, media, tools)
            except IntegrityFailed as e:
                emit(
                    log,
                    logging.WARNING,
                    "watch.ffprobe_failed",
                    video=video_id,
                    reason=logs.error_text(e),
                )
            watch.stored_duration = stored_duration
            if stored_duration is not None:
                # A recording's info dict has no duration.
                (await session.get(Video, video_id)).duration = round(stored_duration)
        watch.probe_error = None
        watch.formats = formats.counted(info.get("formats") or [])
        watch.vod_duration = float(info["duration"]) if info.get("duration") else None
        job = await _queue(session, watch, video) if is_open(watch, now) else None
        await session.commit()
    picked = formats.picks(watch.formats, video.info or {})
    emit(
        log,
        logging.INFO,
        "watch.probed",
        video=video_id,
        formats=len(watch.formats),
        audio=picked["audio"].format and picked["audio"].format["format_id"],
        video_pick=picked["video"].format and picked["video"].format["format_id"],
        diff=_diff(watch),
        queued=job.format_id if job is not None else None,
    )
    return job


def _diff(watch: FormatWatch) -> float | None:
    if watch.vod_duration is None or watch.stored_duration is None:
        return None
    return round(watch.vod_duration - watch.stored_duration, 1)


async def _probe_as(
    probe: Probe, settings: Settings, video_id: str, profile: str | None
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="savetube-") as private:
        cookiefile = cookies.cookiefile(settings, profile, Path(private))
        return await asyncio.to_thread(probe, video_id, cookiefile)


def upgrades(watch: FormatWatch, streams: dict[str, Any]) -> list[formats.Pick]:
    """The watch's formats that rank above the stored `streams`, one per kind at most."""
    return [p for p in formats.picks(watch.formats or [], streams).values() if p.above]


async def queued_again(session: AsyncSession, video_ids: list[str], now: datetime) -> set[str]:
    """The videos whose next automatic probe queues a replace, as `_queue` does,
    when it finds the formats of the last one."""
    rows = await session.execute(
        select(FormatWatch, Video)
        .options(*STREAMS_ONLY)
        .join(Video, Video.id == FormatWatch.video_id)
        .where(FormatWatch.video_id.in_(video_ids), FormatWatch.manual.is_(False))
    )
    return {
        video.id
        for watch, video in rows
        if is_open(watch, max(now, watch.checked_at + PROBE_EVERY) if watch.checked_at else now)
        and not formats.held(watch.vod_duration, watch.stored_duration)
        and upgrades(watch, video.stream_info or {})
    }


async def _queue(session: AsyncSession, watch: FormatWatch, video: Video) -> Job | None:
    """Queue a replace job for the streams whose pick ranks above the stored
    one, unless the user picked by hand, the durations differ, or a replace
    is already queued or running."""
    if watch.manual or await replace_active(session, video.id) is not None:
        return None
    up = upgrades(watch, video.info or {})
    if not up:
        return None
    if formats.held(watch.vod_duration, watch.stored_duration):
        emit(log, logging.INFO, "watch.held", video=video.id, diff=_diff(watch))
        return None
    job = Job(
        kind=JobKind.REPLACE,
        video_id=video.id,
        format_id="+".join(p.format["format_id"] for p in up),
    )
    session.add(job)
    await session.flush()
    emit(
        log,
        logging.INFO,
        "watch.queued",
        job=job.id,
        video=video.id,
        format=job.format_id,
        reason="; ".join(p.reason for p in up),
    )
    return job


async def end_watches(sessionmaker: async_sessionmaker, settings: Settings, now: datetime) -> None:
    """End every watch past WATCH_DAYS with no replace queued or running, and
    delete the original a replace in the watch moved aside. An original with
    its own keep (drop_originals) stays."""
    async with sessionmaker() as session:
        over = list(
            await session.scalars(
                select(FormatWatch).where(
                    FormatWatch.ended_at.is_(None), FormatWatch.started_at <= now - WATCH_DAYS
                )
            )
        )
        for watch in over:
            if await replace_active(session, watch.video_id) is not None:
                continue
            original = "none"
            if watch.original_path is not None and watch.original_until is None:
                if _drop_original_dir(settings.archive_root, watch.video_id):
                    watch.original_path = None
                    original = "deleted"
                else:
                    original = "kept"
            elif watch.original_path is not None:
                original = "kept"
            watch.ended_at = now
            emit(log, logging.INFO, "watch.ended", video=watch.video_id, original=original)
        await session.commit()


async def drop_originals(
    sessionmaker: async_sessionmaker, settings: Settings, now: datetime
) -> None:
    """Delete each original past its `original_until` with no replace queued
    or running. The tree keeps the replaced file."""
    async with sessionmaker() as session:
        due = list(
            await session.scalars(
                select(FormatWatch).where(
                    FormatWatch.original_path.is_not(None), FormatWatch.original_until <= now
                )
            )
        )
        for watch in due:
            if await replace_active(session, watch.video_id) is not None:
                continue
            if not _drop_original_dir(settings.archive_root, watch.video_id):
                continue
            watch.original_path = None
            watch.original_until = None
            emit(log, logging.INFO, "watch.original_deleted", video=watch.video_id)
        await session.commit()


def originals_dir(archive_root: Path, video_id: str) -> Path:
    """The directory of the file a replace or a re-encode moved aside. Raises UnsafePath for
    a video id that is not one plain name, or when `.originals` is a symlink."""
    return contained(archive_root, f"{ORIGINALS_DIR}/{video_id}", 2)


def _drop_original_dir(archive_root: Path, video_id: str) -> bool:
    """Delete the video's originals directory. False, with a `video.path_refused` line and
    nothing deleted, when its path is refused."""
    try:
        shutil.rmtree(originals_dir(archive_root, video_id), ignore_errors=True)
    except UnsafePath as e:
        emit(log, logging.WARNING, "video.path_refused", video=video_id, reason=str(e))
        return False
    return True
