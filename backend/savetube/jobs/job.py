"""Running one archive or replace job, from the `job` row to the tree. A
recording runs without the database (savetube.jobs.recording)."""

import asyncio
import logging
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from savetube import audio, cookies, integrity, logs, membership, watch
from savetube.config import Settings
from savetube.db import default_sessionmaker
from savetube.db.models import CookieProfile, Job, JobKind, JobState, Video, VideoState
from savetube.joblog import (
    BLOCKED_LOG,
    CHALLENGE_LOG,
    NETWORK_LOG,
    PROFILE_BLOCKED_LOG,
    SHUTDOWN_LOG,
)
from savetube.jobs import replace
from savetube.jobs.archive import _archive, _media_path
from savetube.jobs.guards import (
    NETWORK_STALL_LOG,
    Disowned,
    Paused,
    _blocked,
    _network_stalls,
    _profile_blocked,
    _unavailable_streak,
    _unblock,
    _unblock_profile,
    _unless_paused,
)
from savetube.jobs.rows import (
    LOG_TAIL_CHARS,
    _describe,
    _interrupt,
    _owner_lost,
    _pin,
    _set_video_state,
    incoming_dir,
)
from savetube.jobs.runners import DownloadFailed, Runner
from savetube.layout import VideoType
from savetube.limits import (
    admit,
    blocked,
    capped,
    channel_paused,
    downloaded_today,
    load,
    window_opens,
)
from savetube.logs import emit, human_bytes, human_duration
from savetube.pipeline import from_shorts_tab, settings_channel, store
from savetube.poll import MAX_ARCHIVE_ATTEMPTS
from savetube.storage import dir_size
from savetube.ytdl import (
    DEFAULT_FORMAT,
    bare_unavailable,
    build_params,
    challenge_failed,
    degraded_formats,
    forbidden,
    gone,
    members_only,
    network_error,
    probe_video,
    sabr_only,
    youtube_block,
)

log = logging.getLogger(__package__)

# Network interruptions in a row that added no bytes. A run that adds bytes
# resets the count, so a download that moves on is retried until it ends.
MAX_NETWORK_STALLS = 5
# Bare "Video unavailable" failures of different videos in a row, within the
# window, that read as a YouTube block rather than deleted videos.
UNAVAILABLE_STREAK = 3
UNAVAILABLE_STREAK_WINDOW = timedelta(hours=1)
PAUSED_LOG = "paused by user"
# How long the check that another video plays may take (_another_plays).
PLAYS_TIMEOUT_SECONDS = 60


_RECORDED = "savetube_recorded"


def recorded(e: BaseException) -> bool:
    """Whether `run` already wrote the failure to the job row and logged it."""
    return getattr(e, _RECORDED, False)


async def run(
    job_id: int,
    settings: Settings,
    *,
    runner: Runner,
    sessionmaker: async_sessionmaker | None = None,
    tools: integrity.Tools | None = None,
) -> None:
    """Run one job. A job outside the download window, with no free slot, at
    the daily cap, or while it or its channel is paused, goes back to waiting for the dispatcher.
    A pause while it runs interrupts it. A replace runs as an archive job
    does, up to the move into the tree, which savetube.jobs.replace takes
    over."""
    sessionmaker = sessionmaker or default_sessionmaker()
    begun = await _begin(sessionmaker, job_id, settings)
    if begun is None:
        return
    r = _Run.after(begun, job_id, settings, sessionmaker=sessionmaker)
    with logs.context(job=job_id, video=r.video_id):
        r.log_start(begun)
        # Any failure past RUNNING must reach the row, or the job stays running and
        # no poll queues the video again.
        try:
            tools = tools or integrity.Tools()
            info, checks = await _download(r, begun, settings, runner, tools)
            await _finish(r, settings, info, checks, tools, shorts=begun.shorts)
        except Disowned as e:
            r.log_disowned(str(e))
        except (asyncio.CancelledError, Paused) as e:
            await _record_stop(r, e)
            # A pause ends the queue job. The dispatcher queues the job again.
            if isinstance(e, Paused):
                return
            raise
        except Exception as e:
            if await _record_failure(r, e, settings):
                raise


@dataclass
class _Begun:
    """What the run's first session read, once it marked the job running."""

    video_id: str
    kind: JobKind
    ratelimit: int | None
    fmt: str
    shorts: bool
    members: bool
    profile: str | None
    pinned: str | None
    run_started: datetime
    attempt: int
    limit: int | None
    described: dict[str, Any]


async def _begin(
    sessionmaker: async_sessionmaker, job_id: int, settings: Settings
) -> _Begun | None:
    """Mark the job running in one session. An archive or replace job the
    limits keep from starting goes back to waiting, and this returns None."""
    ratelimit = None
    async with sessionmaker() as session:
        job = await session.get(Job, job_id)
        if job is None or job.video_id is None:
            raise LookupError(f"job {job_id} has no video")
        if job.kind is JobKind.REPLACE and not job.format_id:
            raise LookupError(f"replace job {job_id} has no format")
        video_id = job.video_id
        # A cancel can leave the queue job `todo`, so the worker gets a row it must not run.
        if job.state is not JobState.QUEUED:
            emit(
                log,
                logging.WARNING,
                "job.skipped",
                job=job_id,
                video=video_id,
                state=job.state.value,
            )
            return None
        now = datetime.now(UTC)
        limits = await admit(session, now)
        if limits is None:
            await _hand_back(session, job_id, video_id, now)
            return None
        if await channel_paused(session, job_id):
            await _hand_back(session, job_id, video_id, now, reason="channel_paused")
            return None
        ratelimit = limits.rate_limit_bytes
        video = await session.get(Video, video_id)
        if job.kind is JobKind.REPLACE:
            # Its own directory holds only this format's parts, so the format
            # is pinned whenever the directory exists.
            fmt = pinned = job.format_id
            shorts = False
        else:
            channel = await settings_channel(session, video_id)
            fmt = channel.format if channel is not None else DEFAULT_FORMAT
            shorts = await from_shorts_tab(session, video_id)
            pinned = video.resume_format if video is not None else None
        members = video is not None and video.type is VideoType.MEMBERS
        profile = (
            await membership.for_video(session, video, cookies.profiles(settings))
            if video is not None
            else await cookies.general(session)
        )
        if members and profile is None:
            # The next membership check or the poll's cancel ends the wait.
            await _hand_back(session, job_id, video_id, now, reason="no_member")
            return None
        if await _profile_paused(session, profile, now):
            await _hand_back(session, job_id, video_id, now, reason="profile_blocked")
            return None
        run_started = await _mark_running(session, job, video_id)
        attempt, limit = await _attempt(session, job, video_id)
        described = await _describe(session, video_id)
        await session.commit()
    return _Begun(
        video_id=video_id,
        kind=job.kind,
        ratelimit=ratelimit,
        fmt=fmt,
        shorts=shorts,
        members=members,
        profile=profile,
        pinned=pinned,
        run_started=run_started,
        attempt=attempt,
        limit=limit,
        described=described,
    )


async def _profile_paused(session: AsyncSession, profile: str | None, now: datetime) -> bool:
    row = await session.get(CookieProfile, profile) if profile is not None else None
    return row is not None and blocked(row, now) is not None


async def _hand_back(
    session: AsyncSession, job_id: int, video_id: str, now: datetime, *, reason: str | None = None
) -> None:
    """Return an archive job the limits or a `reason` of the caller's refuse
    to waiting, and log why."""
    # A core UPDATE: the row loaded above may predate the
    # dispatcher's commit of queue_job_id.
    await session.execute(update(Job).where(Job.id == job_id).values(queue_job_id=None))
    await session.commit()
    if reason is None:
        reason = await _refusal(session, now)
    emit(log, logging.INFO, "job.returned", job=job_id, video=video_id, reason=reason)


async def _refusal(session: AsyncSession, now: datetime) -> str:
    """The first limit that keeps an archive job from starting."""
    current = await load(session)
    if current.paused:
        reason = "paused"
    elif blocked(current, now) is not None:
        reason = "blocked"
    elif capped(current, await downloaded_today(session, now), now):
        reason = "daily_limit"
    elif window_opens(current, now):
        reason = "window"
    else:
        reason = "slots"
    return reason


async def _mark_running(session: AsyncSession, job: Job, video_id: str) -> datetime:
    """Set the job and its video running. Returns the run's `started_at`."""
    job.deferred_until = None
    job.state = JobState.RUNNING
    job.attempts += 1
    # Marks the row as this run's (_owner_lost).
    run_started = job.started_at = datetime.now(UTC)
    await _set_video_state(session, video_id, VideoState.DOWNLOADING)
    return run_started


async def _attempt(session: AsyncSession, job: Job, video_id: str) -> tuple[int, int | None]:
    """This run's attempt number, and the attempts an archive job has, None
    past them (savetube.poll.RETRY_AFTER). No poll retries a replace, so it
    has no limit."""
    if job.kind is not JobKind.ARCHIVE:
        return job.attempts, None
    failed = await session.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.video_id == video_id,
            Job.kind == JobKind.ARCHIVE,
            Job.state == JobState.FAILED,
        )
    )
    return failed + 1, MAX_ARCHIVE_ATTEMPTS if failed < MAX_ARCHIVE_ATTEMPTS else None


def _present_label(workdir: Path) -> str | None:
    """The bytes in the working directory, for a log line."""
    return human_bytes(dir_size(workdir)) if workdir.exists() else None


@dataclass
class _Run:
    """One run past its `running` mark: its row, its directory, and its log lines."""

    job_id: int
    video_id: str
    kind: JobKind
    sessionmaker: async_sessionmaker
    run_started: datetime
    described: dict[str, Any]
    workdir: Path
    attempt: int
    limit: int | None
    attempt_label: str
    started: float
    started_bytes: int
    streams: list[dict[str, Any]] = field(default_factory=list)
    # The cookie profile of the download that ran last.
    profile: str | None = None
    # Where a replace writes its remuxed result, None for other kinds.
    outdir: Path | None = None

    @classmethod
    def after(
        cls,
        begun: _Begun,
        job_id: int,
        settings: Settings,
        *,
        sessionmaker: async_sessionmaker,
    ) -> _Run:
        video_id = begun.video_id
        outdir = None
        if begun.kind is JobKind.REPLACE:
            # Numbered by job, so the incoming cleanup keeps them while the job
            # is active. Without staging both roots are one, so the result
            # gets a directory of its own inside.
            workdir = settings.download_root / str(job_id)
            outdir = settings.incoming_root / str(job_id) / "remux"
        else:
            workdir = incoming_dir(settings, video_id)
        attempt, limit = begun.attempt, begun.limit
        attempt_label = f"{attempt}/{limit}" if limit else str(attempt)
        started = time.monotonic()
        started_bytes = dir_size(workdir) if workdir.exists() else 0
        return cls(
            job_id=job_id,
            video_id=video_id,
            kind=begun.kind,
            sessionmaker=sessionmaker,
            run_started=begun.run_started,
            described=begun.described,
            workdir=workdir,
            attempt=attempt,
            limit=limit,
            attempt_label=attempt_label,
            started=started,
            started_bytes=started_bytes,
            outdir=outdir,
        )

    def log_start(self, begun: _Begun) -> None:
        ratelimit = begun.ratelimit
        emit(
            log,
            logging.INFO,
            "job.start",
            job=self.job_id,
            video=self.video_id,
            kind=self.kind.value,
            **self.described,
            attempt=self.attempt_label,
            format_pref=begun.fmt,
            cookies=begun.profile or "none",
            ratelimit=f"{human_bytes(ratelimit)}/s" if ratelimit else None,
        )

    async def disowned(self, session: AsyncSession) -> bool:
        """Whether the row is no longer this run's, which then writes
        nothing and leaves the directory to the owner. Locks the row
        until the session commits."""
        reason = await _owner_lost(session, self.job_id, self.run_started, for_update=True)
        if reason is not None:
            self.log_disowned(reason)
        return reason is not None

    def log_disowned(self, reason: str) -> None:
        emit(
            log,
            logging.WARNING,
            "job.disowned",
            job=self.job_id,
            video=self.video_id,
            **self.described,
            took=human_duration(time.monotonic() - self.started),
            reason=reason,
        )

    def interrupted(self, level: int, reason: str, present: str | None, **extra: Any) -> None:
        emit(
            log,
            level,
            "job.interrupted",
            job=self.job_id,
            video=self.video_id,
            **self.described,
            took=human_duration(time.monotonic() - self.started),
            present=present,
            **extra,
            reason=reason,
        )

    async def report(self, message: dict[str, Any]) -> None:
        if message.get("event") == "stream":
            self.streams.append(message)
            return
        async with self.sessionmaker() as session:
            if message.get("event") == "format":
                # The pin belongs to the run that owns the directory. A
                # replace's format is its job's, and the video's pin is an
                # archive download's.
                if self.kind is JobKind.REPLACE:
                    return
                if await _owner_lost(session, self.job_id, self.run_started) is None:
                    await _pin(session, self.video_id, message["format_id"])
            else:
                await session.execute(
                    update(Job)
                    .where(
                        Job.id == self.job_id,
                        Job.state == JobState.RUNNING,
                        Job.started_at == self.run_started,
                    )
                    .values(progress=message)
                )
            await session.commit()

    async def step(self, name: str) -> None:
        """Name the stage after the last byte on the job row: `merging`
        (from the child), `verifying`, or `audio`."""
        try:
            await self.report({"step": name})
        except Exception as e:
            # Display only. A failure here must not fail a stored download.
            emit(log, logging.WARNING, "job.progress_failed", reason=logs.error_text(e))


def _params(
    workdir: Path,
    format: str,
    *,
    cookiefile: Path | None,
    ratelimit: int | None,
    video_id: str,
    media_only: bool = False,
) -> dict[str, Any]:
    p = build_params(workdir, format=format, cookiefile=cookiefile, ratelimit=ratelimit)
    if media_only:
        # A replace's stored directory keeps its own sidecar files.
        p.update(writeinfojson=False, writethumbnail=False, writesubtitles=False)
    # A `.part` file left by an interrupted run resumes.
    p["continuedl"] = True
    # yt-dlp rewrites every subtitle it finds, and the chat
    # replay cannot resume. A finished one has its final name.
    chat = f"{video_id}.live_chat.json"
    if (workdir / chat).is_file() or (workdir / ".tmp" / chat).is_file():
        p["subtitleslangs"] = [*p["subtitleslangs"], "-live_chat"]
    return p


async def _download(
    r: _Run,
    begun: _Begun,
    settings: Settings,
    runner: Runner,
    tools: integrity.Tools,
) -> tuple[dict[str, Any], list[str] | None]:
    """Download into the working directory, verified, and return the checks
    that passed. An archive download gets its audio copy.

    A members-only refusal of the general profile marks the video
    members-only, and the download runs once more with the channel's member
    profile, if one exists. A profile YouTube served only SABR formats
    (savetube.ytdl.sabr_only) on a video not members-only gets one more run
    without cookies."""
    download = partial(_download_as, r, begun, settings, runner, tools)
    try:
        info, checks = await download(begun.profile)
    except DownloadFailed as e:
        if begun.members:
            raise
        if begun.profile is not None and sabr_only(str(e)):
            emit(
                log,
                logging.WARNING,
                "job.cookie_free_retry",
                job=r.job_id,
                video=r.video_id,
                cookies=begun.profile,
                reason="SABR",
            )
            info, checks = await download(None)
        else:
            if not members_only(str(e)):
                raise
            profile = await membership.mark_members(r.sessionmaker, settings, r.video_id)
            if profile is None:
                raise
            emit(
                log,
                logging.INFO,
                "job.member_retry",
                job=r.job_id,
                video=r.video_id,
                cookies=profile,
            )
            info, checks = await download(profile)
            # The general profile's refusal proves the video members-only.
            info = {**info, "availability": "subscriber_only"}
    media = _media_path(info) or r.workdir / "missing"
    if r.kind is JobKind.REPLACE:
        # The swap writes the audio copy of the remuxed file.
        return info, checks
    await r.step("audio")
    await audio.add(media, tools)
    return info, checks


async def _download_as(
    r: _Run,
    begun: _Begun,
    settings: Settings,
    runner: Runner,
    tools: integrity.Tools,
    profile: str | None,
) -> tuple[dict[str, Any], list[str] | None]:
    """One download with `profile`'s cookies, verified."""
    r.profile = profile
    # Outside the working directory, so the cookie jar never moves into the tree.
    with tempfile.TemporaryDirectory(prefix="savetube-") as private:
        cookiefile = cookies.cookiefile(settings, profile, Path(private))
        params = partial(
            _params,
            r.workdir,
            cookiefile=cookiefile,
            ratelimit=begun.ratelimit,
            video_id=r.video_id,
            media_only=r.kind is JobKind.REPLACE,
        )
        return await _unless_paused(
            r.sessionmaker,
            r.job_id,
            r.run_started,
            _archive(
                r.sessionmaker,
                r.video_id,
                r.workdir,
                runner=runner,
                params=params,
                fmt=begun.fmt,
                pinned=begun.pinned,
                report=r.report,
                step=r.step,
                streams=r.streams,
                tools=tools,
            ),
        )


async def _finish(
    r: _Run,
    settings: Settings,
    info: dict[str, Any],
    checks: list[str] | None,
    tools: integrity.Tools,
    *,
    shorts: bool,
) -> None:
    """Move the download into the tree, or into `ready/` on staging, or swap
    a replace's result in, and mark the job succeeded. A run that lost its
    row writes nothing."""
    prepared = None
    if r.kind is JobKind.REPLACE and r.outdir is not None:
        prepared = await replace.prepare(
            r.sessionmaker,
            settings,
            r.video_id,
            r.outdir,
            _media_path(info) or r.workdir / "missing",
            info,
            r.streams,
            tools,
            r.step,
        )
        # Before the row lock below: this writes the same row from its own session.
        await r.step("audio")
    async with r.sessionmaker() as session:
        if await r.disowned(session):
            return
        job = await session.get(Job, r.job_id)
        original = None
        if prepared is not None:
            video, swapped = await replace.swap_in(session, settings, job, prepared, tools)
            original = swapped.original_path
        else:
            video = await store(
                session,
                job=job,
                info=info,
                incoming=r.workdir,
                archive_root=settings.archive_root,
                ready_root=settings.ready_root,
                from_shorts_tab=shorts,
            )
            await watch.start(session, video, video.completed_at)
            if checks is not None:
                video.resume_format = None
                video.verified_at = video.completed_at
                video.verified_checks = checks
        now = datetime.now(UTC)
        unblocked = await _unblock(session, now)
        profile_unblocked = await _unblock_profile(session, r.profile, now)
        await session.commit()
    if prepared is not None:
        _remove_dirs(r)
        emit(
            log,
            logging.INFO,
            "replace.swapped",
            video=r.video_id,
            size=human_bytes(video.size_bytes),
            original=original or "none",
        )
    if unblocked:
        emit(log, logging.INFO, "dispatch.unblocked", count=unblocked)
    if profile_unblocked:
        emit(
            log,
            logging.INFO,
            "dispatch.profile_unblocked",
            profile=r.profile,
            count=profile_unblocked,
        )
    emit(
        log,
        logging.INFO,
        "job.done",
        job=r.job_id,
        video=r.video_id,
        kind=r.kind.value,
        **r.described,
        size=human_bytes(video.size_bytes) if video.size_bytes is not None else None,
        took=human_duration(time.monotonic() - r.started),
        path=video.dir_path,
    )


async def _record_stop(r: _Run, e: asyncio.CancelledError | Paused) -> None:
    """Interrupt an archive job a shutdown or a pause stopped. A run that
    lost its row writes nothing."""
    reason = PAUSED_LOG if isinstance(e, Paused) else SHUTDOWN_LOG
    async with r.sessionmaker() as session:
        if await r.disowned(session):
            return
        job = await session.get(Job, r.job_id)
        await _interrupt(session, job, reason)
        await session.commit()
    r.interrupted(logging.INFO, reason, _present_label(r.workdir))


async def _record_failure(r: _Run, e: Exception, settings: Settings) -> bool:
    """Write the failure to the job row and log it: a YouTube block, a JS
    challenge yt-dlp could not solve, an HTTP 403, a degraded format list, a
    bare unavailable while another video does not play, or ends a
    streak when no check tells, or a network error interrupts an archive job,
    anything else fails it. A failure that
    says the video is removed or private, or a bare unavailable
    while another video plays, also marks the video gone. Returns whether it
    wrote, False when the run lost its row."""
    message = str(e)
    archive_failure = isinstance(e, DownloadFailed)
    refused = forbidden(message) or degraded_formats(message)
    # A bare unavailable is a deleted video or this client refused.
    unavailable = archive_failure and bare_unavailable(message)
    plays = await _another_plays(r, settings) if unavailable else None
    # Deleted videos retried together also make a streak, so it counts only
    # when the check cannot tell.
    streak = (
        unavailable
        and plays is None
        and await _unavailable_streak(
            r.sessionmaker, r.video_id, UNAVAILABLE_STREAK - 1, UNAVAILABLE_STREAK_WINDOW
        )
    )
    if archive_failure and challenge_failed(message):
        if not await _blocked(r.sessionmaker, r.job_id, e, r.disowned, CHALLENGE_LOG):
            return False
        r.interrupted(logging.WARNING, CHALLENGE_LOG, _present_label(r.workdir))
        setattr(e, _RECORDED, True)
        return True
    if archive_failure and not youtube_block(message) and refused and r.profile is not None:
        if not await _profile_blocked(r.sessionmaker, r.job_id, r.profile, e, r.disowned):
            return False
        r.interrupted(logging.WARNING, PROFILE_BLOCKED_LOG, _present_label(r.workdir))
        setattr(e, _RECORDED, True)
        return True
    if archive_failure and (
        youtube_block(message)
        # A cookie-free session refused is this client refused.
        or refused
        or streak
        or plays is False
    ):
        if not await _blocked(r.sessionmaker, r.job_id, e, r.disowned):
            return False
        r.interrupted(logging.WARNING, BLOCKED_LOG, _present_label(r.workdir))
        setattr(e, _RECORDED, True)
        return True
    present = dir_size(r.workdir) if r.workdir.exists() else 0
    progressed = present > r.started_bytes
    if (
        isinstance(e, DownloadFailed)
        and network_error(str(e))
        and (
            progressed
            or await _network_stalls(r.sessionmaker, r.video_id, r.kind) < MAX_NETWORK_STALLS
        )
    ):
        return await _record_network(r, e, present, progressed=progressed)
    # A replace failure leaves the stored video as it is.
    gone_video = r.kind is JobKind.ARCHIVE and archive_failure and (gone(message) or plays is True)
    return await _record_failed(r, e, gone=gone_video)


async def _another_plays(r: _Run, settings: Settings) -> bool | None:
    """Whether YouTube serves the newest other stored public video to the
    run's cookie profile, None when no video or no answer tells."""
    async with r.sessionmaker() as session:
        other = await session.scalar(
            select(Video.id)
            .where(
                Video.state == VideoState.COMPLETE,
                Video.availability == "public",
                Video.id != r.video_id,
            )
            .order_by(Video.completed_at.desc().nulls_last())
            .limit(1)
        )
    if other is None:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="savetube-") as private:
            cookiefile = cookies.cookiefile(settings, r.profile, Path(private))
            await asyncio.wait_for(
                asyncio.to_thread(probe_video, other, cookiefile), PLAYS_TIMEOUT_SECONDS
            )
    except TimeoutError:
        return None
    except Exception as e:
        emit(log, logging.INFO, "job.control_refused", video=other, reason=logs.error_text(e))
        return False
    return True


async def _record_network(r: _Run, e: Exception, present: int, *, progressed: bool) -> bool:
    """Interrupt an archive job a network error stopped, keeping its parts.
    Returns False when the run lost its row."""
    prefix = NETWORK_LOG if progressed else NETWORK_STALL_LOG
    async with r.sessionmaker() as session:
        if await r.disowned(session):
            return False
        job = await session.get(Job, r.job_id)
        await _interrupt(session, job, logs.clip(f"{prefix}: {e}", LOG_TAIL_CHARS))
        await session.commit()
    r.interrupted(
        logging.WARNING,
        prefix,
        human_bytes(present),
        added=human_bytes(max(present - r.started_bytes, 0)),
    )
    setattr(e, _RECORDED, True)
    return True


async def _record_failed(r: _Run, e: Exception, *, gone: bool = False) -> bool:
    """Fail the job and delete its parts, and with `gone` mark the video
    gone. Returns False when the run lost its row."""
    async with r.sessionmaker() as session:
        if await r.disowned(session):
            return False
        # A retry after a real failure starts over, so the parts would
        # otherwise stay on the dataset for good.
        _remove_dirs(r)
        job = await session.get(Job, r.job_id)
        job.state = JobState.FAILED
        job.finished_at = datetime.now(UTC)
        job.log_tail = logs.clip(str(e) or type(e).__name__, LOG_TAIL_CHARS, tail=True)
        await membership.note_level(session, r.video_id, str(e))
        await _set_video_state(session, r.video_id, VideoState.GONE if gone else VideoState.FAILED)
        await _pin(session, r.video_id, None)
        await session.commit()
    final = r.limit is not None and r.attempt >= r.limit
    emit(
        log,
        logging.ERROR if final else logging.WARNING,
        "job.failed",
        job=r.job_id,
        video=r.video_id,
        **r.described,
        attempt=r.attempt_label,
        took=human_duration(time.monotonic() - r.started),
        reason=logs.error_text(e),
        # An expected failure is one line. Anything else needs its traceback.
        exc_info=not isinstance(e, (DownloadFailed, replace.ReplaceFailed)),
    )
    if gone:
        emit(log, logging.INFO, "video.gone", job=r.job_id, video=r.video_id, **r.described)
    setattr(e, _RECORDED, True)
    return True


def _remove_dirs(r: _Run) -> None:
    shutil.rmtree(r.workdir, ignore_errors=True)
    if r.outdir is not None:
        shutil.rmtree(r.outdir, ignore_errors=True)
