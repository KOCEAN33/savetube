"""The Needs attention card on Home: what the user must act on or know was lost,
one entry per cause. A failure a poll or a resume handles stays on its own page."""

from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from savetube import formats
from savetube.attention import (
    BY_USER,
    DISMISSABLE,
    JOB_FAILED,
    UNKNOWN,
    Cause,
    Kind,
    encode_failed,
    lost_archive,
    next_run_cancelled,
    open_failure,
    resolved_failure,
    signed_out,
)
from savetube.db.models import (
    STREAMS_ONLY,
    AttentionDismissal,
    CancelReason,
    Channel,
    CookieProfile,
    EncodeJob,
    FormatWatch,
    Job,
    JobKind,
    JobState,
    Source,
    Video,
    VideoState,
)
from savetube.next_event import LEFT_TO_USER, next_events
from savetube.poll import keeps_failing, polled
from savetube.watch import replace_active, upgrades
from savetube.web.api.deps import Session
from savetube.web.api.jobs import job_reason, retryable
from savetube.web.api.schemas import Redacted
from savetube.ytdl import network_error, youtube_block

router = APIRouter()

_ERROR_CHARS = 120


class AttentionItem(BaseModel):
    """One failure, held replace, source or cookie profile an entry stands for."""

    kind: Kind = Field(description="Dismissed with `key`.")
    key: str = Field(
        description="A job id for a job item, the video id for `held`, the source id for "
        "`source_failing`, the profile name for `cookie_signed_out`."
    )
    video_id: str | None
    channel_id: str | None
    title: str
    channel_name: str | None
    at: datetime | None
    job_state: JobState | None = Field(
        description="The state of the archive, replace or record job. Null for any other item."
    )
    retryable: bool = Field(
        False, description="POST /api/jobs/{id}/retry takes the archive or replace job."
    )


class AttentionOut(BaseModel):
    cause: Cause = Field(
        description="`needs_member` for the failures that wait for a member cookie profile, "
        "`gone` for the failed or cut short archives of videos YouTube no longer serves, else "
        "the kind of every item."
    )
    detail: Redacted | None = Field(
        description="The reason the items share. Null for `needs_member` and `gone`, "
        "whose cause says it."
    )
    log_tail: Redacted | None = Field(
        description="The full text behind the newest item's `detail`."
    )
    at: datetime | None = Field(description="The newest item's time.")
    dismissable: bool
    items: list[AttentionItem] = Field(
        description="What the entry stands for, newest first, never empty. Dismissing the entry "
        "dismisses these, and a later failure of the same cause lists again."
    )


class DismissItem(BaseModel):
    kind: Kind
    key: str


class DismissalsIn(BaseModel):
    items: list[DismissItem] = Field(min_length=1, max_length=10_000)


@dataclass(frozen=True)
class _Found:
    cause: Cause
    detail: str | None
    log_tail: str | None
    item: AttentionItem


def _found(
    kind: Kind,
    key: object,
    *,
    detail: str | None,
    log_tail: str | None,
    cause: Cause | None = None,
    job_state: JobState | None = None,
    **fields: object,
) -> _Found:
    item = AttentionItem(kind=kind, key=str(key), job_state=job_state, **fields)
    return _Found(cause or kind, detail, log_tail, item)


def _at(item: AttentionItem) -> datetime:
    return item.at or datetime.min.replace(tzinfo=UTC)


# Each item of these has its own action: a source, a profile, or a pick on the video page.
_APART: frozenset[Cause] = frozenset({"held", "source_failing", "cookie_signed_out"})


def _entries(found: list[_Found]) -> list[AttentionOut]:
    """One entry per cause and reason, the newest first."""
    groups: dict[tuple[Cause, str | None], list[_Found]] = {}
    for f in sorted(found, key=lambda f: _at(f.item), reverse=True):
        groups.setdefault((f.cause, f.item.key if f.cause in _APART else f.detail), []).append(f)
    return [
        AttentionOut(
            cause=cause,
            detail=group[0].detail,
            log_tail=group[0].log_tail,
            at=group[0].item.at,
            dismissable=group[0].item.kind in DISMISSABLE,
            items=[f.item for f in group],
        )
        for (cause, _), group in groups.items()
    ]


def _short(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= _ERROR_CHARS else flat[: _ERROR_CHARS - 3] + "..."


async def _jobs(session: AsyncSession) -> list[_Found]:
    rows = (
        await session.execute(
            select(
                Job,
                Video.title,
                Video.channel_id,
                Channel.name,
                next_run_cancelled(),
                retryable(),
            )
            .join(Video, Video.id == Job.video_id)
            .join(Channel, Channel.id == Video.channel_id)
            .where(open_failure())
        )
    ).all()
    events = await next_events(session, [r[0] for r in rows], datetime.now(UTC))
    out = []
    for job, title, channel_id, channel_name, cancelled, can_retry in rows:
        event = events.get(job.id)
        if event is None or event.event not in LEFT_TO_USER or cancelled in BY_USER:
            continue
        needs_member = event.event == "needs_member" or cancelled == CancelReason.MEMBERS
        # Without its reason, a cancelled resume passes for the user's own.
        if job.state is JobState.INTERRUPTED and cancelled == UNKNOWN and not needs_member:
            continue
        cause = "needs_member" if needs_member else None
        if cause is not None:
            detail = None
        elif job.kind is JobKind.RECORD and job.miss_reason is not None:
            detail = job.miss_reason.replace("_", " ")
        else:
            detail = job_reason(job.log_tail)
        out.append(
            _found(
                JOB_FAILED[job.kind],
                job.id,
                cause=cause,
                video_id=job.video_id,
                channel_id=channel_id,
                title=title,
                channel_name=channel_name,
                detail=detail,
                log_tail=job.log_tail,
                at=job.finished_at,
                job_state=job.state,
                retryable=can_retry,
            )
        )
    return out


async def _gone(session: AsyncSession) -> list[_Found]:
    went_private = and_(
        Job.kind == JobKind.ARCHIVE,
        Job.state.in_([JobState.FAILED, JobState.INTERRUPTED]),
        ~resolved_failure(),
        next_run_cancelled() == CancelReason.PRIVATE,
    )
    rows = (
        await session.execute(
            select(Job, Video.title, Video.channel_id, Channel.name)
            .join(Video, Video.id == Job.video_id)
            .join(Channel, Channel.id == Video.channel_id)
            .where(or_(lost_archive(), went_private))
            .order_by(Job.finished_at)
        )
    ).all()
    # A source may list a video that went private with its channel again.
    events = await next_events(session, [r[0] for r in rows], datetime.now(UTC))
    # The newest run stands for its video.
    lost = {r[0].video_id: r for r in rows if (e := events.get(r[0].id)) and e.event == "none"}
    return [
        _found(
            "archive_failed",
            job.id,
            cause="gone",
            video_id=job.video_id,
            channel_id=channel_id,
            title=title,
            channel_name=channel_name,
            detail=None,
            log_tail=job.log_tail,
            at=job.finished_at,
            job_state=job.state,
        )
        for job, title, channel_id, channel_name in lost.values()
    ]


async def _encodes(session: AsyncSession) -> list[_Found]:
    latest = select(func.max(EncodeJob.id)).group_by(EncodeJob.video_id).scalar_subquery()
    rows = await session.execute(
        select(EncodeJob, Video.title, Video.channel_id, Channel.name)
        .join(Video, Video.id == EncodeJob.video_id)
        .join(Channel, Channel.id == Video.channel_id)
        .where(EncodeJob.id.in_(latest), encode_failed())
    )
    return [
        _found(
            "encode_failed",
            job.id,
            video_id=job.video_id,
            channel_id=channel_id,
            title=title,
            channel_name=channel_name,
            detail=job.reason,
            log_tail=job.log_tail,
            at=job.finished_at,
        )
        for job, title, channel_id, channel_name in rows
    ]


async def _held(session: AsyncSession) -> list[_Found]:
    """The replaces only a pick starts: the videos whose watch logs
    `watch.held` instead of queueing (watch._queue)."""
    rows = await session.execute(
        select(FormatWatch, Video, Channel.name)
        .options(*STREAMS_ONLY)
        .join(Video, Video.id == FormatWatch.video_id)
        .join(Channel, Channel.id == Video.channel_id)
        .where(
            Video.state == VideoState.COMPLETE,
            FormatWatch.manual.is_(False),
            func.abs(FormatWatch.vod_duration - FormatWatch.stored_duration) > formats.HOLD_SECONDS,
        )
    )
    out = []
    for watch, video, channel_name in rows:
        up = upgrades(watch, video.stream_info or {})
        if not up or await replace_active(session, video.id) is not None:
            continue
        diff = watch.vod_duration - watch.stored_duration
        upgrade = " + ".join(
            f"{_codec(p)} ({p.format['format_id']})"
            for p in sorted(up, key=lambda p: p.kind != "video")
        )
        out.append(
            _found(
                "held",
                video.id,
                video_id=video.id,
                channel_id=video.channel_id,
                title=video.title,
                channel_name=channel_name,
                detail=f"{diff:+.1f} s, {upgrade}",
                log_tail=None,
                at=watch.checked_at,
            )
        )
    return out


def _codec(pick: formats.Pick) -> str:
    if pick.kind == "video":
        return formats.video_codec(pick.format.get("vcodec"))[1]
    return formats.audio_codec(pick.format.get("acodec"))[1]


async def _sources(session: AsyncSession) -> list[_Found]:
    # A source without a channel shows in Sources waiting instead.
    parent = aliased(Source)
    rows = await session.execute(
        select(Source, Channel.name)
        .join(Channel, Channel.id == Source.channel_id)
        .outerjoin(parent, parent.id == Source.parent_id)
        .where(polled(parent), Source.last_error.is_not(None))
    )
    return [
        _found(
            "source_failing",
            source.id,
            video_id=None,
            channel_id=source.channel_id,
            title=source.title or source.url,
            channel_name=channel_name,
            detail=_short(source.last_error),
            log_tail=source.last_error,
            at=source.last_polled_at,
        )
        for source, channel_name in rows
        # The next poll gets past a dropped connection or YouTube's block, until
        # one lasts. The header names only a block that a download met.
        if keeps_failing(source)
        or not (network_error(source.last_error) or youtube_block(source.last_error))
    ]


async def _cookies(session: AsyncSession) -> list[_Found]:
    rows = await session.scalars(select(CookieProfile).where(signed_out()))
    return [
        _found(
            "cookie_signed_out",
            profile.name,
            video_id=None,
            channel_id=None,
            title=profile.name,
            channel_name=None,
            detail="the account read failed, such as a logged-out cookie file",
            log_tail=None,
            at=profile.account_checked_at,
        )
        for profile in rows
    ]


@router.get("/attention")
async def attention(session: Session) -> list[AttentionOut]:
    dismissed = set(await session.execute(select(AttentionDismissal.kind, AttentionDismissal.key)))
    gone = await _gone(session)
    # The video's other failures are the same loss, also once `gone` is dismissed.
    lost = {f.item.video_id for f in gone}
    found = [
        *(f for f in await _jobs(session) if f.item.video_id not in lost),
        *gone,
        *await _encodes(session),
        *await _held(session),
        *await _sources(session),
        *await _cookies(session),
    ]
    return _entries([f for f in found if (f.item.kind, f.item.key) not in dismissed])


@router.post("/attention/dismiss", status_code=204)
async def dismiss(session: Session, body: DismissalsIn) -> None:
    refused = sorted({i.kind for i in body.items} - DISMISSABLE)
    if refused:
        raise HTTPException(status_code=422, detail=f"{', '.join(refused)} cannot be dismissed")
    await session.execute(
        insert(AttentionDismissal)
        .values([{"kind": i.kind, "key": i.key} for i in body.items])
        .on_conflict_do_nothing()
    )
    await session.commit()


@router.post("/attention/restore", status_code=204)
async def restore(session: Session, body: DismissalsIn) -> None:
    """Undo a dismissal. A failure fixed since stays off the lists."""
    await session.execute(
        delete(AttentionDismissal).where(
            tuple_(AttentionDismissal.kind, AttentionDismissal.key).in_(
                [(i.kind, i.key) for i in body.items]
            )
        )
    )
    await session.commit()
