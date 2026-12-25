import logging
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, TypedDict

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import Field, TypeAdapter, WithJsonSchema
from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from savetube.attention import JOB_FAILED, Kind, dismissed_job, open_failure, resolved_failure
from savetube.db.models import Channel, Job, JobKind, JobState, MissReason, Video, VideoState
from savetube.joblog import (
    BLOCKED_LOG,
    CHALLENGE_LOG,
    NETWORK_LOG,
    NO_MEMBER,
    PROFILE_BLOCKED_LOG,
    SHUTDOWN_LOG,
    STALLED_LOG,
)
from savetube.limits import DISPATCH_ORDER
from savetube.logs import emit
from savetube.next_event import NextEvent, next_events
from savetube.poll import SETTLED
from savetube.web.api.deps import Session, _of_channel, log
from savetube.web.api.schemas import Redacted, _Out
from savetube.ytdl import members_level, members_only, network_error, strip_noise, youtube_block

router = APIRouter()

_REASON_CHARS = 120


def job_reason(log_tail: str | None) -> str | None:
    """One plain line for a finished job's log_tail."""
    if not log_tail:
        return None
    text = log_tail.lower()
    if log_tail.startswith(PROFILE_BLOCKED_LOG):
        return PROFILE_BLOCKED_LOG
    if log_tail.startswith(BLOCKED_LOG) or youtube_block(log_tail):
        return BLOCKED_LOG
    if log_tail.startswith(CHALLENGE_LOG):
        return CHALLENGE_LOG
    if log_tail.startswith(STALLED_LOG):
        return "worker stopped"
    if log_tail.startswith(SHUTDOWN_LOG):
        return "worker shut down"
    if level := members_level(log_tail):
        return f"members-only, needs membership level {level}"
    if NO_MEMBER in log_tail or members_only(log_tail):
        return "members-only, no member cookie profile"
    if "integrity check failed" in text:
        check = text.split("integrity check failed:", 1)[-1].split()
        return f"integrity check failed: {check[0]}" if check else "integrity check failed"
    if log_tail.startswith(NETWORK_LOG) or network_error(log_tail):
        return NETWORK_LOG
    line = strip_noise(log_tail)
    return line if len(line) <= _REASON_CHARS else line[: _REASON_CHARS - 3] + "..."


class JobProgress(TypedDict):
    format: str | None
    pct: Annotated[float | None, Field(description="Null without a total.")]
    done: Annotated[int | None, Field(description="Bytes.")]
    total: Annotated[float | None, Field(description="Bytes, or yt-dlp's estimate.")]
    speed: Annotated[float | None, Field(description="Bytes per second.")]
    eta: Annotated[float | None, Field(description="Seconds.")]


class JobStep(TypedDict):
    step: Literal["merging", "verifying", "audio"]


# The schema only: the job runners own the stored dict, so a response passes it
# through unchecked.
_PROGRESS_SCHEMA = {
    "anyOf": [
        TypeAdapter(JobProgress).json_schema(),
        TypeAdapter(JobStep).json_schema(),
        {"type": "null"},
    ]
}


class JobOut(_Out):
    id: int
    kind: JobKind
    state: JobState
    video_id: str | None
    format_id: str | None = Field(
        description='The format ids a replace job downloads, "+"-joined. Null for other kinds.'
    )
    title: str | None = Field(description="The video's title. Null for a job without a video.")
    channel_id: str | None = Field(
        description="The video's uploader channel. Null for a job without a video."
    )
    channel_name: str | None
    log_tail: Redacted | None = Field(description="The run's error or interruption text.")
    reason: Redacted | None = Field(description="One plain line made from `log_tail`.")
    attempts: int
    miss_reason: MissReason | None
    scheduled_at: datetime | None
    deferred_until: datetime | None = Field(
        description="A queued archive job waiting for the download window or a free slot."
    )
    progress: Annotated[dict[str, Any] | None, WithJsonSchema(_PROGRESS_SCHEMA)] = Field(
        description="A running download's current stream, written every few seconds, "
        "or the step after its last byte."
    )
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    next: NextEvent | None = Field(
        description="What happens next to a failed, missed or interrupted job: `resumes` by "
        "itself, `next_poll` retries it (for an automatic replace, the next format probe), a poll "
        "`later` than `at` does (null `at`: once the video's live is over), it `needs_member`, a "
        "member cookie profile, or `none` retries it. Null for any other state, and once the "
        "video is stored or deleted or another job took it over."
    )
    retry_now: bool = Field(
        description="POST /api/jobs/{id}/retry takes the job, a retry can help, and none comes "
        "soon: `next` is `none`, or `later` with a date."
    )
    video_state: VideoState | None = Field(
        description="The video's state, `gone` once YouTube no longer serves it."
    )
    # savetube.attention.open_failure.
    dismissable: bool = Field(
        description="A failure Needs attention lists: nothing fixed it and no one dismissed it. "
        "POST /api/attention/dismiss takes it off every list."
    )
    dismissed: bool
    dismiss_kind: Kind = Field(
        description="The kind its dismissal takes, with the job id as the key."
    )


def _retryable() -> ColumnElement[bool]:
    """A failed archive job, the newest job of its video, whose video is not
    stored or deleted. Past its attempts, polls wait days between retries.
    Or a failed replace job, the newest replace of its stored video: no poll
    queues a picked replace again."""
    later = aliased(Job)
    # An interrupted row records a run of an earlier job, so it is no newer job.
    newer = and_(
        later.video_id == Job.video_id,
        later.id > Job.id,
        later.state != JobState.INTERRUPTED,
    )
    archive = and_(
        Job.kind == JobKind.ARCHIVE,
        Video.state.not_in(SETTLED),
        ~exists().where(newer),
    )
    replace = and_(
        Job.kind == JobKind.REPLACE,
        Video.state == VideoState.COMPLETE,
        ~exists().where(newer, later.kind == JobKind.REPLACE),
    )
    return and_(Job.state == JobState.FAILED, or_(archive, replace))


@router.get("/jobs")
async def jobs(
    session: Session,
    response: Response,
    # Repeat either parameter for several kinds or states.
    kind: Annotated[list[JobKind] | None, Query()] = None,
    state: Annotated[list[JobState] | None, Query()] = None,
    channel_id: str | None = None,
    video_id: str | None = None,
    # Drop a failed or interrupted archive or replace run once a later run of
    # its kind and video succeeded, and an interrupted one once such a run ended.
    # Drop a dismissed failure too.
    unresolved: bool = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    # newest: latest first. dispatch: the order the worker takes them, running
    # first, then jobs on the procrastinate queue, then the dispatcher's order.
    order: Literal["newest", "dispatch"] = "newest",
) -> list[JobOut]:
    """A page of jobs. X-Total-Count counts every matching job, so the body stays a list."""
    if order == "dispatch":
        by = (Job.state != JobState.RUNNING, Job.queue_job_id.is_(None), *DISPATCH_ORDER)
    else:
        by = (Job.id.desc(),)
    where = []
    if kind:
        where.append(Job.kind.in_(kind))
    if state:
        where.append(Job.state.in_(state))
    if channel_id:
        where.append(_of_channel(channel_id))
    if video_id:
        where.append(Job.video_id == video_id)
    if unresolved:
        where.extend([~resolved_failure(), ~dismissed_job()])
    total = await session.scalar(
        select(func.count())
        .select_from(Job)
        .outerjoin(Video, Video.id == Job.video_id)
        .where(*where)
    )
    response.headers["X-Total-Count"] = str(total or 0)
    q = (
        select(
            Job,
            Video.title,
            Video.channel_id,
            Channel.name,
            Video.state,
            _retryable(),
            open_failure(),
            dismissed_job(),
        )
        .outerjoin(Video, Video.id == Job.video_id)
        .outerjoin(Channel, Channel.id == Video.channel_id)
        .where(*where)
        .order_by(*by)
        .limit(limit)
        .offset(offset)
    )
    own = JobOut.model_fields.keys() - {
        "title",
        "channel_id",
        "channel_name",
        "reason",
        "next",
        "retry_now",
        "video_state",
        "dismissable",
        "dismissed",
        "dismiss_kind",
    }
    rows = (await session.execute(q)).all()
    events = await next_events(session, [r[0] for r in rows], datetime.now(UTC))
    return [
        JobOut(
            **{f: getattr(j, f) for f in own},
            title=title,
            channel_id=cid,
            channel_name=name,
            reason=job_reason(j.log_tail),
            next=(event := events.get(j.id)),
            retry_now=bool(retryable)
            and event is not None
            and (event.event == "none" or event.at is not None),
            video_state=video_state,
            dismissable=bool(dismissable),
            dismissed=dismissed,
            dismiss_kind=JOB_FAILED[j.kind],
        )
        for j, title, cid, name, video_state, retryable, dismissable, dismissed in rows
    ]


@router.post("/jobs/{job_id}/retry")
async def retry_job(session: Session, job_id: int) -> dict[str, int]:
    """Queue a new archive job for a retryable archive job's video, or the
    same replace for a retryable replace job. Returns the new job's id."""
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="no such job")
    ok = await session.scalar(
        select(_retryable())
        .select_from(Job)
        .join(Video, Video.id == Job.video_id)
        .where(Job.id == job_id)
    )
    if not ok:
        raise HTTPException(status_code=409, detail="the job is not a retryable failure")
    new = await _retry(session, job)
    await session.commit()
    emit(log, logging.INFO, "job.retried", job=job_id, video=job.video_id, new_job=new.id)
    return {"job_id": new.id}


@router.post("/jobs/retry-failed")
async def retry_failed(session: Session, channel_id: str | None = None) -> dict[str, list[int]]:
    """Retry every job POST /api/jobs/{id}/retry takes, of one channel with
    `channel_id`. Returns the new jobs' ids."""
    q = select(Job).join(Video, Video.id == Job.video_id).where(_retryable())
    if channel_id:
        q = q.where(_of_channel(channel_id))
    retried = [(job, await _retry(session, job)) for job in await session.scalars(q)]
    await session.commit()
    for job, new in retried:
        emit(log, logging.INFO, "job.retried", job=job.id, video=job.video_id, new_job=new.id)
    return {"job_ids": [new.id for _, new in retried]}


async def _retry(session: AsyncSession, job: Job) -> Job:
    """Add the job that retries `job`, flushed so it has its id. The caller commits."""
    if job.kind is JobKind.REPLACE:
        new = Job(
            kind=JobKind.REPLACE, video_id=job.video_id, format_id=job.format_id, manual=job.manual
        )
    else:
        video = await session.get(Video, job.video_id)
        video.state = VideoState.PENDING
        new = Job(kind=JobKind.ARCHIVE, video_id=job.video_id)
    session.add(new)
    await session.flush()
    return new


@router.get("/jobs/counts")
async def job_counts(
    session: Session,
    kind: Annotated[list[JobKind] | None, Query()] = None,
    channel_id: str | None = None,
) -> dict[JobState, int]:
    """The number of jobs in each state, every state present."""
    q = select(Job.state, func.count()).group_by(Job.state)
    if kind:
        q = q.where(Job.kind.in_(kind))
    if channel_id:
        q = q.outerjoin(Video, Video.id == Job.video_id).where(_of_channel(channel_id))
    counts = dict.fromkeys(JobState, 0)
    counts.update({state: n for state, n in await session.execute(q)})
    return counts
