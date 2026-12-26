"""Checks around a running archive or replace download: pause, ownership, YouTube blocks,
and network stalls."""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from savetube import logs
from savetube.db.models import (
    CookieProfile,
    DownloadSettings,
    Job,
    JobKind,
    JobState,
    Video,
    VideoState,
)
from savetube.joblog import BLOCKED_LOG, NETWORK_LOG, PROFILE_BLOCKED_LOG
from savetube.jobs.rows import LOG_TAIL_CHARS, _interrupt, _owner_lost
from savetube.jobs.runners import DownloadFailed
from savetube.limits import DOWNLOAD_KINDS, backoff, blocked, channel_paused, load, lock
from savetube.logs import emit, human_duration
from savetube.tz import TIMEZONE
from savetube.ytdl import bare_unavailable

log = logging.getLogger(__package__)

# The `log_tail` prefix of a run a network error interrupted that added no bytes
# before it. NETWORK_LOG is the prefix of any network interruption.
NETWORK_STALL_LOG = "network error, no progress"
# A running archive download reads the user's pause this often.
PAUSE_POLL_SECONDS = 5


class Paused(Exception):
    """The user paused archive downloads, or this one's channel, while it ran."""


class Disowned(Exception):
    """The job row is no longer this run's. A reclaim took it from a worker it
    read as stalled, and a second run may work in the same directory."""


async def _unless_paused[T](
    sessionmaker: async_sessionmaker, job_id: int, started_at: datetime, work: Awaitable[T]
) -> T:
    """Await `work`, and cancel it when the user pauses archive downloads or
    the video's channel, raising Paused, or when the job row is no longer the run's that set
    `started_at`, raising Disowned. A cancel kills the download child and
    keeps its parts, as a shutdown does."""
    task = asyncio.ensure_future(work)
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=PAUSE_POLL_SECONDS)
            if task.done():
                break
            try:
                async with sessionmaker() as session:
                    paused = (await load(session)).paused or await channel_paused(session, job_id)
                    lost = await _owner_lost(session, job_id, started_at)
            except Exception as e:
                # A database hiccup must not end a download that runs for hours.
                emit(log, logging.WARNING, "job.pause_check_failed", reason=logs.error_text(e))
                continue
            if paused or lost is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
                # A download that ended before the cancel keeps its result.
                if task.cancelled():
                    raise Paused if lost is None else Disowned(lost)
    except asyncio.CancelledError:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        raise
    return task.result()


async def _blocked(
    sessionmaker: async_sessionmaker,
    job_id: int,
    e: DownloadFailed,
    disowned: Callable[[AsyncSession], Awaitable[bool]],
    reason: str = BLOCKED_LOG,
) -> bool:
    """Interrupt an archive job YouTube refused, so it counts no attempt and
    keeps its parts, and pause archive downloads. `reason` heads the
    interrupted row's log_tail, such as CHALLENGE_LOG for a failure every
    download shares until yt-dlp is updated. Jobs refused together pause
    once: only the first one past an expired pause lengthens it. A run whose
    row `disowned` finds is no longer its own writes nothing, and this returns
    False."""
    async with sessionmaker() as session:
        await lock(session)
        if await disowned(session):
            return False
        limits = await session.get(DownloadSettings, 1)
        if limits is None:
            limits = DownloadSettings(id=1, max_concurrent=1, block_count=0)
            session.add(limits)
        now = datetime.now(UTC)
        pause: timedelta | None = None
        if blocked(limits, now) is None:
            limits.block_count += 1
            pause = backoff(limits.block_count)
            limits.blocked_until = now + pause
        job = await session.get(Job, job_id)
        text = str(e)
        tail = text if text.startswith(reason) else f"{reason}: {text}"
        await _interrupt(session, job, logs.clip(tail, LOG_TAIL_CHARS))
        await session.commit()
    if pause is not None:
        emit(
            log,
            logging.WARNING,
            "dispatch.blocked",
            until=limits.blocked_until.astimezone(TIMEZONE).isoformat(timespec="minutes"),
            backoff=human_duration(pause.total_seconds()),
            count=limits.block_count,
            job=job_id,
            video=job.video_id,
            reason=logs.error_text(e),
        )
    return True


async def _profile_blocked(
    sessionmaker: async_sessionmaker,
    job_id: int,
    profile: str,
    e: DownloadFailed,
    disowned: Callable[[AsyncSession], Awaitable[bool]],
) -> bool:
    """Interrupt a job googlevideo refused for `profile`, as `_blocked` does,
    and pause that profile only. Returns False when `disowned` holds."""
    async with sessionmaker() as session:
        await lock(session)
        if await disowned(session):
            return False
        row = await session.get(CookieProfile, profile)
        now = datetime.now(UTC)
        pause: timedelta | None = None
        # A profile whose file left the directory has no row to pause.
        if row is not None and blocked(row, now) is None:
            row.block_count += 1
            pause = backoff(row.block_count)
            row.blocked_until = now + pause
        job = await session.get(Job, job_id)
        await _interrupt(session, job, logs.clip(f"{PROFILE_BLOCKED_LOG}: {e}", LOG_TAIL_CHARS))
        await session.commit()
    if pause is not None:
        emit(
            log,
            logging.WARNING,
            "dispatch.profile_blocked",
            profile=profile,
            until=row.blocked_until.astimezone(TIMEZONE).isoformat(timespec="minutes"),
            backoff=human_duration(pause.total_seconds()),
            count=row.block_count,
            job=job_id,
            video=job.video_id,
            reason=logs.error_text(e),
        )
    return True


async def _network_stalls(sessionmaker: async_sessionmaker, video_id: str, kind: JobKind) -> int:
    """The video's network interruptions of `kind` that added no bytes, since
    its last failed or succeeded job or network interruption of `kind` that
    added bytes. Ordered by `finished_at`, because a failed job keeps the id
    it had before its interrupted rows."""
    archive = (Job.video_id == video_id) & (Job.kind == kind)
    last_end = (
        select(func.max(Job.finished_at))
        .where(
            archive,
            Job.state.in_([JobState.FAILED, JobState.SUCCEEDED])
            | (
                (Job.state == JobState.INTERRUPTED)
                & Job.log_tail.startswith(f"{NETWORK_LOG}: ", autoescape=True)
            ),
        )
        .scalar_subquery()
    )
    async with sessionmaker() as session:
        return await session.scalar(
            select(func.count())
            .select_from(Job)
            .where(
                archive,
                Job.state == JobState.INTERRUPTED,
                Job.log_tail.startswith(f"{NETWORK_STALL_LOG}: ", autoescape=True),
                (Job.finished_at > last_end) | last_end.is_(None),
            )
        )


async def _unavailable_streak(
    sessionmaker: async_sessionmaker, video_id: str, count: int, within: timedelta
) -> bool:
    """Whether the last `count` failed or succeeded archive or replace jobs
    of other videos, newest by `finished_at`, all failed on a bare unavailable
    within `within` of now. A failure of a video found gone does not count,
    so retries of gone videos read as no block."""
    since = datetime.now(UTC) - within
    async with sessionmaker() as session:
        ended = (
            await session.execute(
                select(Job.state, Job.log_tail, Job.finished_at)
                .join(Video, Video.id == Job.video_id)
                .where(
                    Job.kind.in_(DOWNLOAD_KINDS),
                    Job.video_id != video_id,
                    Job.state.in_([JobState.FAILED, JobState.SUCCEEDED]),
                    Video.state != VideoState.GONE,
                )
                .order_by(Job.finished_at.desc().nulls_last())
                .limit(count)
            )
        ).all()
    return len(ended) == count and all(
        state == JobState.FAILED
        and finished_at is not None
        and finished_at >= since
        and bare_unavailable(log_tail or "")
        for state, log_tail, finished_at in ended
    )


async def _unblock(session: AsyncSession, now: datetime) -> int:
    """End the probe after a block: a success resets the count. Returns the
    count it cleared, 0 when none. A success while a pause holds clears
    nothing, because that download started before the block."""
    limits = await load(session)
    if not limits.block_count or blocked(limits, now) is not None:
        return 0
    await lock(session)
    await session.refresh(limits)
    count = limits.block_count
    if not count or blocked(limits, now) is not None:
        return 0
    limits.block_count = 0
    limits.blocked_until = None
    return count


async def _unblock_profile(session: AsyncSession, profile: str | None, now: datetime) -> int:
    """`_unblock` for one cookie profile after its download succeeded."""
    if profile is None:
        return 0
    row = await session.get(CookieProfile, profile)
    if row is None or not row.block_count or blocked(row, now) is not None:
        return 0
    count = row.block_count
    row.block_count = 0
    row.blocked_until = None
    return count
