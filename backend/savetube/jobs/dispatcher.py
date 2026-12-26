"""Putting waiting archive jobs on the queue within the download limits."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import Text, column, func, select, table, update
from sqlalchemy.ext.asyncio import AsyncSession

from savetube import cookies
from savetube.db.models import CookieProfile, Job, JobState
from savetube.limits import (
    DISPATCH_ORDER,
    DOWNLOAD_KINDS,
    blocked,
    capped,
    concurrency,
    downloaded_today,
    load,
    lock,
    running,
    videos_of_paused_channels,
    window_label,
    window_opens,
)
from savetube.logs import emit
from savetube.membership import videos_using, videos_without_member

log = logging.getLogger(__package__)

# Puts the `job` row on the queue and returns the queue's job id.
Enqueue = Callable[[int], Awaitable[int]]


_queue_jobs = table("procrastinate_jobs", column("id"), column("status"))
# Queue jobs that still lead to a run of their `job` row.
_LIVE_QUEUE_JOBS = select(_queue_jobs.c.id).where(
    _queue_jobs.c.status.cast(Text).in_(["todo", "doing"])
)


@dataclass
class Dispatched:
    """One dispatch, for the scheduler's log lines."""

    started: list[int]
    # Archive jobs still waiting for the dispatcher.
    waiting: int
    running: int
    max_concurrent: int
    # When the download window next opens. None inside it.
    opens: datetime | None
    # Jobs whose queue job ended before the worker marked the row.
    requeued: list[int]
    rate_limit: int | None
    window: str | None
    # When the pause after a YouTube block ends. None when no pause holds.
    blocked_until: datetime | None = None
    # The user's pause, which has no end until the user resumes.
    paused: bool = False
    # Archive downloads today, succeeded or running, and the daily cap.
    today: int = 0
    daily_limit: int | None = None
    # When the daily cap resets. None while it lets a download start.
    capped_until: datetime | None = None
    # Waiting jobs held by a paused cookie profile: its pause's end and count.
    profile_held: dict[str, tuple[datetime, int]] = field(default_factory=dict)
    # Waiting members-only jobs with no member profile.
    no_member: int = 0
    # Waiting jobs of a channel the user paused.
    channel_paused: int = 0


async def dispatch(session: AsyncSession, now: datetime, enqueue: Enqueue) -> Dispatched:
    """Put waiting jobs on the queue, oldest first within each group: replace
    jobs the user picked, then archive jobs, then automatic replace jobs. One
    per free slot, and only inside the download window, outside a
    block pause, under the daily cap, and while the user has not paused
    downloads or the job's channel. Commits.

    A waiting job is a queued archive job with no queue job. A dispatched job
    holds its slot until a worker takes it or hands it back.
    """
    await lock(session)
    limits = await load(session)
    queued = Job.kind.in_(DOWNLOAD_KINDS) & (Job.state == JobState.QUEUED)
    # A queue job that ended before the worker marked the row, such as an
    # error or a stopped worker, would hold its slot for good.
    requeued = list(
        await session.scalars(
            update(Job)
            .where(queued, Job.queue_job_id.is_not(None), Job.queue_job_id.not_in(_LIVE_QUEUE_JOBS))
            .values(queue_job_id=None)
            .returning(Job.id)
        )
    )
    block_end = blocked(limits, now)
    today = await downloaded_today(session, now)
    cap_end = capped(limits, today, now)
    # The later of the window start, the block's end, and the cap's reset.
    ends = [t for t in (window_opens(limits, now), block_end, cap_end) if t is not None]
    opens = max(ends, default=None)
    # The user's pause has no known end, so a waiting job shows none.
    deferred = None if limits.paused else opens
    max_concurrent = concurrency(limits)
    waiting_rows = queued & Job.queue_job_id.is_(None)
    # A job of a paused channel waits, with no known end, and so does a
    # members-only job with no member profile.
    held_back = waiting_rows & Job.video_id.in_(videos_of_paused_channels())
    channel_paused = await _count(session, held_back)
    without_member = waiting_rows & Job.video_id.in_(videos_without_member())
    no_member = await _count(session, without_member & ~held_back)
    held_back = held_back | without_member
    held_by: dict[str, tuple[datetime, int]] = {}
    await session.execute(
        update(Job).where(held_back, Job.deferred_until.is_not(None)).values(deferred_until=None)
    )
    general = await cookies.general(session)
    # A paused profile holds back only the jobs that would download with it.
    for name, until in await session.execute(
        select(CookieProfile.name, CookieProfile.blocked_until).where(
            CookieProfile.blocked_until > now
        )
    ):
        held = waiting_rows & Job.video_id.in_(videos_using(name, general))
        if count := await _count(session, held & ~held_back):
            held_by[name] = (until, count)
        profile_deferred = None if limits.paused else max(until, opens or until)
        await session.execute(
            update(Job)
            .where(held, ~held_back, Job.deferred_until.is_distinct_from(profile_deferred))
            .values(deferred_until=profile_deferred)
        )
        held_back = held_back | held
    await session.execute(
        update(Job)
        .where(waiting_rows, ~held_back, Job.deferred_until.is_distinct_from(deferred))
        .values(deferred_until=deferred)
    )
    started: list[int] = []
    busy = await running(session)
    if opens is None and not limits.paused:
        dispatched = await session.scalar(
            select(func.count()).select_from(Job).where(queued, Job.queue_job_id.is_not(None))
        )
        free = max_concurrent - busy - dispatched
        if limits.daily_limit is not None:
            free = min(free, limits.daily_limit - today - dispatched)
        waiting = await session.scalars(
            select(Job.id)
            .where(waiting_rows, ~held_back)
            .order_by(*DISPATCH_ORDER)
            .limit(max(free, 0))
        )
        for job_id in list(waiting):
            try:
                queue_job_id = await enqueue(job_id)
            except Exception:
                emit(log, logging.ERROR, "dispatch.enqueue_failed", job=job_id, exc_info=True)
                break
            await session.execute(
                update(Job).where(Job.id == job_id).values(queue_job_id=queue_job_id)
            )
            started.append(job_id)
    left = await session.scalar(
        select(func.count()).select_from(Job).where(queued, Job.queue_job_id.is_(None))
    )
    await session.commit()
    return Dispatched(
        started=started,
        waiting=left,
        running=busy,
        max_concurrent=max_concurrent,
        opens=opens,
        requeued=requeued,
        rate_limit=limits.rate_limit_bytes,
        window=window_label(limits),
        blocked_until=block_end,
        paused=limits.paused,
        today=today,
        daily_limit=limits.daily_limit,
        capped_until=cap_end,
        profile_held=held_by,
        no_member=no_member,
        channel_paused=channel_paused,
    )


async def _count(session: AsyncSession, where) -> int:
    return await session.scalar(select(func.count()).select_from(Job).where(where))
