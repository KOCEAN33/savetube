"""Rules the Needs attention card, the job and encode lists, and the Discord notifications
share."""

from typing import Literal

from sqlalchemy import ColumnElement, Text, and_, cast, exists, or_
from sqlalchemy.orm import InstrumentedAttribute, aliased

from savetube.db.models import (
    AttentionDismissal,
    CookieProfile,
    EncodeJob,
    EncodeState,
    Job,
    JobKind,
    JobState,
    Video,
    VideoState,
)
from savetube.limits import DOWNLOAD_KINDS

Kind = Literal[
    "archive_failed",
    "record_failed",
    "replace_failed",
    "encode_failed",
    "held",
    "source_failing",
    "cookie_signed_out",
]
# What an entry of the card stands for: `needs_member` covers the failures of any
# kind that wait for a member cookie profile, `gone` the failed archives of videos
# YouTube no longer serves, every other cause its own kind.
Cause = Kind | Literal["needs_member", "gone"]
# The other kinds leave the card once fixed.
DISMISSABLE: frozenset[Kind] = frozenset(
    {"archive_failed", "record_failed", "replace_failed", "encode_failed", "held"}
)
# The kind a failed job of each job kind is dismissed under, keyed by its id.
JOB_FAILED: dict[JobKind, Kind] = {
    JobKind.ARCHIVE: "archive_failed",
    JobKind.RECORD: "record_failed",
    JobKind.REPLACE: "replace_failed",
}


def dismissed(key: InstrumentedAttribute[int], *kinds: Kind) -> ColumnElement[bool]:
    """The user dismissed the item with this key under one of the kinds. Every
    list of failures reads it, so a dismissal holds on every page."""
    return exists().where(
        AttentionDismissal.kind.in_(kinds), AttentionDismissal.key == cast(key, Text)
    )


def dismissed_job() -> ColumnElement[bool]:
    return dismissed(Job.id, *JOB_FAILED.values())


def resolved_failure() -> ColumnElement[bool]:
    """A failed or interrupted archive or replace run a later run of its kind
    and video fixed or took over: a success, any later failure, or for a
    failed run a retry waiting or running. So a video lists one failure, its
    newest. The query must join Video on Job.video_id."""
    later = aliased(Job)
    same = and_(later.video_id == Job.video_id, later.kind == Job.kind)
    ended_later = and_(
        later.state.in_([JobState.SUCCEEDED, JobState.FAILED]),
        later.finished_at > Job.finished_at,
    )
    # An interrupted row records a run of an earlier job, which goes back to
    # waiting with its lower id, so only a failed run counts a newer id.
    retrying = and_(
        Job.state == JobState.FAILED,
        later.state.in_([JobState.QUEUED, JobState.RUNNING]),
        later.id > Job.id,
    )
    resolved = exists().where(same, or_(ended_later, retrying))
    return and_(
        Job.kind.in_(DOWNLOAD_KINDS),
        Job.state.in_([JobState.FAILED, JobState.INTERRUPTED]),
        # No run fixes a video YouTube no longer serves.
        or_(resolved, Video.state == VideoState.GONE),
    )


def record_failed() -> ColumnElement[bool]:
    """A failed or missed recording whose live no stored VOD holds. The query
    must join Video on Job.video_id."""
    return and_(
        Job.kind == JobKind.RECORD,
        Job.state.in_([JobState.FAILED, JobState.MISSED]),
        Video.state != VideoState.COMPLETE,
    )


def open_failure() -> ColumnElement[bool]:
    """An archive, replace or record failure the card lists: nothing fixed it
    and the user did not dismiss it. The query must join Video on
    Job.video_id."""
    download = and_(
        Job.kind.in_(DOWNLOAD_KINDS),
        Job.state.in_([JobState.FAILED, JobState.INTERRUPTED]),
        ~resolved_failure(),
        # A replace improves a stored file, so it has nothing to fix once the
        # video is no longer stored.
        or_(Job.kind != JobKind.REPLACE, Video.state == VideoState.COMPLETE),
    )
    return and_(or_(download, record_failed()), ~dismissed_job())


def lost_archive() -> ColumnElement[bool]:
    """The newest failed archive of a video YouTube no longer serves and no run
    ever stored, unless the user dismissed it. The query must join Video on
    Job.video_id. Such a failure is `resolved_failure` too, as no run fixes it."""
    later = aliased(Job)
    newer = exists().where(
        later.video_id == Job.video_id,
        later.kind == Job.kind,
        later.state == JobState.FAILED,
        later.id > Job.id,
    )
    return and_(
        Job.kind == JobKind.ARCHIVE,
        Job.state == JobState.FAILED,
        Video.state == VideoState.GONE,
        Video.completed_at.is_(None),
        ~newer,
        ~dismissed_job(),
    )


def encode_failed() -> ColumnElement[bool]:
    """A stored video's failed encode job the user did not dismiss: the one a
    user requeues or dismisses. The query must join Video on EncodeJob.video_id."""
    return and_(
        EncodeJob.state == EncodeState.FAILED,
        Video.state == VideoState.COMPLETE,
        ~dismissed(EncodeJob.id, "encode_failed"),
    )


def signed_out() -> ColumnElement[bool]:
    """A cookie profile whose account read failed: a failed read clears the
    digest."""
    return and_(
        CookieProfile.account_digest.is_(None), CookieProfile.account_checked_at.is_not(None)
    )
