"""What happens next to a job that ended without its video. The scheduler's own
rules decide it (savetube.poll, savetube.watch), so the job lists and the Needs
attention card agree with what the scheduler does."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from savetube.attention import resolved_failure
from savetube.cookies import recorded_profiles
from savetube.db.models import Job, JobKind, JobState, Video, VideoState
from savetube.joblog import NO_MEMBER
from savetube.layout import VideoType
from savetube.membership import member_channels
from savetube.poll import SETTLED, in_flight, listed_members_only, retry_times
from savetube.watch import queued_again
from savetube.ytdl import members_only

Event = Literal["resumes", "next_poll", "later", "needs_member", "none"]
# The events that leave the video to the user.
LEFT_TO_USER: frozenset[Event] = frozenset({"needs_member", "none"})


@dataclass(frozen=True)
class NextEvent:
    event: Event
    # Set for `later` only: the first poll after it retries the video. Null there
    # while the video's live runs or YouTube still processes it.
    at: datetime | None = None


async def next_events(
    session: AsyncSession, jobs: Iterable[Job], now: datetime
) -> dict[int, NextEvent]:
    """The next event of each failed, missed or interrupted job by its id. A job
    is left out when its video is stored or deleted, or another job took it
    over. The number of queries does not grow with the jobs."""
    ended = [
        j.id for j in jobs if j.state in (JobState.FAILED, JobState.MISSED, JobState.INTERRUPTED)
    ]
    if not ended:
        return {}
    rows = (
        await session.execute(
            select(Job, Video, resolved_failure())
            .options(defer(Video.info, raiseload=True))
            .join(Video, Video.id == Job.video_id)
            .where(Job.id.in_(ended))
        )
    ).all()
    # Nothing brings back a video YouTube no longer serves.
    events = {job.id: NextEvent("none") for job, video, _ in rows if video.state is VideoState.GONE}
    left = [
        (job, video)
        for job, video, resolved in rows
        if job.id not in events and not resolved and _wanted(job, video)
    ]
    ids = list({video.id for _, video in left})
    active = {
        (video_id, kind): state
        for video_id, kind, state in await session.execute(
            select(Job.video_id, Job.kind, Job.state)
            .where(Job.video_id.in_(ids), Job.state.in_([JobState.QUEUED, JobState.RUNNING]))
            .order_by(Job.state)
        )
    }
    busy = await in_flight(session, ids)
    profiles = await recorded_profiles(session)
    members = await member_channels(session, list({v.channel_id for _, v in left}), profiles)
    downloads = {v.id: v for job, v in left if job.kind is not JobKind.REPLACE and v.id not in busy}
    polls = await retry_times(session, list(downloads.values()), profiles, now)
    listed_members = await listed_members_only(session, list(downloads))
    replaces = [v.id for job, v in left if job.kind is JobKind.REPLACE]
    probes = await queued_again(session, replaces, now)
    for job, video in left:
        # A members-only download waits, and its polls skip it, without a member.
        no_member = video.type is VideoType.MEMBERS and video.channel_id not in members
        state = active.get((video.id, job.kind))
        if state is not None:
            if job.state is JobState.INTERRUPTED:
                waits = no_member and state is JobState.QUEUED
                events[job.id] = NextEvent("needs_member" if waits else "resumes")
            continue
        if job.kind is JobKind.REPLACE:
            if video.id in probes and not no_member:
                events[job.id] = NextEvent("next_poll")
                continue
        elif video.id in busy:
            continue
        elif video.id in polls:
            at = polls[video.id]
            due = at is not None and at <= now
            events[job.id] = NextEvent("next_poll") if due else NextEvent("later", at)
            continue
        members_video = video.id in listed_members or _refused(job.log_tail or "")
        if no_member or (video.channel_id not in members and members_video):
            events[job.id] = NextEvent("needs_member")
        else:
            events[job.id] = NextEvent("none")
    return events


def _wanted(job: Job, video: Video) -> bool:
    """A replace improves a stored video. Any other job is to store it."""
    if job.kind is JobKind.REPLACE:
        return video.state is VideoState.COMPLETE
    return video.state not in SETTLED


def _refused(log_tail: str) -> bool:
    return NO_MEMBER in log_tail or members_only(log_tail)
