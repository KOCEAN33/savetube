"""Source polling: list a channel tab or playlist, record what it references, and
queue an archive job for every listed video not yet in the tree. A channel's
playlists source adds a playlist source per playlist instead."""

import asyncio
import logging
import random
import tempfile
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import ColumnElement, and_, delete, func, insert, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased, defer
from yt_dlp.utils import DownloadError

from savetube import cookies, limits, logs, membership, words
from savetube.config import Settings
from savetube.db.models import (
    Channel,
    GlobalWords,
    Job,
    JobKind,
    JobState,
    ListingEntry,
    Source,
    SourceKind,
    Video,
    VideoSource,
    VideoState,
)
from savetube.joblog import NO_MEMBER
from savetube.layout import VideoType, classify
from savetube.logs import emit, human_duration
from savetube.pipeline import get_or_create_channel
from savetube.scan import NO_TAB
from savetube.sources import InvalidSourceUrl
from savetube.sources import parse as parse_source_url
from savetube.ytdl import avatar_url, permanent

log = logging.getLogger(__name__)

# Failed archive jobs per video before polls wait RETRY_AFTER between jobs.
MAX_ARCHIVE_ATTEMPTS = 3
# Past MAX_ARCHIVE_ATTEMPTS, the wait after each failure that may pass.
RETRY_AFTER = timedelta(days=7)
# A video in one of these is stored, or left alone for good, so no poll queues it.
SETTLED = (VideoState.COMPLETE, VideoState.STAGED, VideoState.DELETED, VideoState.GONE)
# A source keeps failing once its failed polls span this many of its intervals, or
# FAILING_SPAN when that is shorter: three of the longest intervals are three weeks.
FAILING_INTERVALS = 3
FAILING_SPAN = timedelta(days=1)
# Polls further apart than this many intervals, or than GAP_SPAN when that is longer,
# say nothing about the time between them. Polls run one at a time and a dead
# connection holds each for minutes, so short intervals stretch in an outage.
GAP_INTERVALS = 2
GAP_SPAN = timedelta(hours=1)
# Live detection owns these. An archive download of one would wait or fail.
_UNFINISHED_LIVE = frozenset({"is_live", "is_upcoming", "post_live"})

Lister = Callable[[str, Path | None], dict[str, Any]]
# Cancels a queue job that no worker has taken. False when one already has.
Cancel = Callable[[int], Awaitable[bool]]

NO_OWNER = "playlist has no owner channel; turn on other channels to archive it"
UNLISTED = "playlist no longer listed on the channel"


async def disabled(session: AsyncSession, source: Source) -> bool:
    """A disabled source, or a playlist of a disabled `playlists` source:
    due_sources never lists it."""
    if not source.enabled:
        return True
    if source.parent_id is None:
        return False
    return not (await session.get(Source, source.parent_id)).enabled


def keeps_failing(source: Source) -> bool:
    """Its polls have failed for so long that the next one is no answer, which takes
    two of them or more. Counted to the last poll and not the clock, and from
    `_failing_since`, so time without polls fails no source."""
    if source.failing_since is None or source.last_polled_at is None:
        return False
    interval = timedelta(minutes=source.poll_interval_minutes)
    span = min(FAILING_INTERVALS * interval, FAILING_SPAN)
    return source.last_polled_at - source.failing_since >= span


def _failing_since(source: Source, now: datetime) -> datetime:
    """The `failing_since` of a source whose poll at `now` failed. Read before
    `last_polled_at` moves to `now`. It starts again after a gap in the polls,
    such as a disabled source or a stopped scheduler."""
    if source.failing_since is None or source.last_polled_at is None:
        return now
    gap = max(GAP_INTERVALS * timedelta(minutes=source.poll_interval_minutes), GAP_SPAN)
    return now if now - source.last_polled_at > gap else source.failing_since


def polled(parent: type[Source]) -> ColumnElement[bool]:
    """`disabled` in SQL, negated. The query must outer join `parent` on Source.parent_id."""
    return and_(Source.enabled, or_(Source.parent_id.is_(None), parent.enabled))


async def due_sources(session: AsyncSession, now: datetime) -> list[int]:
    interval = func.make_interval(0, 0, 0, 0, 0, Source.poll_interval_minutes)
    parent = aliased(Source)
    q = (
        select(Source.id)
        .outerjoin(parent, parent.id == Source.parent_id)
        .where(
            polled(parent),
            (Source.last_polled_at.is_(None)) | (Source.last_polled_at + interval <= now),
        )
        .order_by(Source.last_polled_at.asc().nulls_first(), Source.id)
    )
    return list(await session.scalars(q))


# Why a listed entry does not pass, named as `poll.done` counts it.
SKIPS = ("words", "members", "other", "date", "live", "private")


def _skip(
    entry: dict[str, Any],
    source: Source,
    channel: Channel | None,
    lists: words.Lists,
    members: set[str],
    members_all: bool,
) -> str | None:
    """None when the entry passes, else the reason it does not. `members` holds
    the channels a present cookie profile is a confirmed member of.
    `members_all` is the uploader channel's switch that exempts its
    members-only videos from the words. A playlist source of a channel with
    `playlists_pass` on keeps only the exclude words. Every source of a channel
    with `keep_all` on skips the words."""
    if entry.get("live_status") in _UNFINISHED_LIVE:
        return "live"
    if source.kind is SourceKind.PLAYLIST and channel is not None and channel.playlists_pass:
        lists = ([], lists[1])
    is_members = classify(entry) is VideoType.MEMBERS
    exempt = (channel is not None and channel.keep_all) or (is_members and members_all)
    if not exempt and not words.matches(entry.get("title") or "", *lists):
        return "words"
    # Without a member's cookies a members-only download fails every attempt.
    if is_members and entry["channel_id"] not in members:
        return "members"
    if (
        source.kind is SourceKind.PLAYLIST
        and not source.other_channels
        and entry["channel_id"] != source.channel_id
    ):
        return "other"
    # The flat timestamp comes from "3 weeks ago", so the cutoff is as coarse
    # as YouTube's relative date. An entry without one passes.
    ts = entry.get("timestamp")
    if channel is not None and channel.date_after and ts is not None:
        if datetime.fromtimestamp(ts, UTC).date() < channel.date_after:
            return "date"
    return None


def _private(channel_id: str | None) -> bool:
    """A playlist lists a private or deleted video without its channel."""
    return not channel_id


@dataclass
class Synced:
    """What one poll did, for `poll.done`."""

    # New archive jobs, and queued archive jobs whose video no longer passes,
    # each with its video id and skip reason.
    job_ids: list[int] = field(default_factory=list)
    drops: list[tuple[int, str, str]] = field(default_factory=list)
    listed: int = 0
    passed: int = 0
    stored: int = 0
    in_flight: int = 0
    gave_up: int = 0
    deleted: int = 0
    skips: Counter[str] = field(default_factory=Counter)
    titles: dict[str, str] = field(default_factory=dict)
    # Set when the poll queued nothing on purpose: "archiving_off", "no_owner",
    # "playlists".
    mode: str | None = None
    playlists: int = 0
    added: int = 0
    disabled: list[Source] = field(default_factory=list)
    # One listed members-only video id per channel, for the membership checks.
    members_only: dict[str, list[str]] = field(default_factory=dict)


async def sync(
    session: AsyncSession, source: Source, listing: dict[str, Any], profiles: list[str]
) -> Synced:
    """Record the listing. Return the new archive jobs, and the queued archive
    jobs whose video no longer passes. `profiles` are the present cookie
    profiles. The caller commits, then cancels."""
    parent = await session.get(Source, source.parent_id) if source.parent_id else None
    if parent is not None:
        # A child keeps its parent's channel, whatever the listing says.
        source.channel_id = parent.channel_id
    elif listing.get("channel_id"):
        channel = await get_or_create_channel(session, listing)
        source.channel_id = listing["channel_id"]
        # A tab listing carries the channel's own thumbnails. A playlist's are
        # the playlist's.
        if source.kind is SourceKind.TAB and (avatar := avatar_url(listing)):
            channel.avatar_url = avatar
    if source.kind is SourceKind.PLAYLISTS:
        return await _add_playlists(session, source, listing)
    if source.kind is SourceKind.PLAYLIST and listing.get("title"):
        source.title = listing["title"]

    shorts = source.url.endswith("/shorts")
    # A tab's entries carry no channel. The listing itself does.
    tab_channel = source.channel_id if source.kind is SourceKind.TAB else None
    listed: dict[str, dict[str, Any]] = {}
    for e in listing.get("entries") or []:
        if e.get("id"):
            listed[e["id"]] = {**e, "channel_id": e.get("channel_id") or tab_channel}
    result = Synced(listed=len(listed))
    for vid, e in listed.items():
        if e["channel_id"] and classify(e) is VideoType.MEMBERS:
            result.members_only.setdefault(e["channel_id"], []).append(vid)
    source.listing_empty = not listed
    if not listed:
        # Keeps the last titles for suggestions and the preview.
        return result
    await _replace_listing(session, source.id, listed)
    ids = list(listed)
    videos = {
        v.id: v
        for v in await session.scalars(
            select(Video).options(defer(Video.info, raiseload=True)).where(Video.id.in_(ids))
        )
    }
    # The Shorts tab lists a members-only short without its availability. A
    # download the general profile was refused stored it as members-only.
    for vid, v in videos.items():
        if v.type is VideoType.MEMBERS:
            listed[vid]["availability"] = "subscriber_only"
            channel_id = listed[vid]["channel_id"]
            if channel_id and vid not in result.members_only.setdefault(channel_id, []):
                result.members_only[channel_id].append(vid)

    if source.kind is SourceKind.PLAYLIST and not source.other_channels and not source.channel_id:
        source.last_error = NO_OWNER
        await _link(session, source.id, list(videos))
        result.mode = "no_owner"
        return result
    if not source.archiving:
        # Listing first: the user sets words against the preview before any download.
        await _link(session, source.id, list(videos))
        result.mode = "archiving_off"
        return result

    own = [(parent.include_words, parent.exclude_words)] if parent is not None else []
    own.append((source.include_words, source.exclude_words))
    # The channel level is the uploader's, so another channel's video in a
    # playlist meets its own channel's words.
    uploaders = {e["channel_id"] for e in listed.values()} - {None}
    lists = {cid: await words.effective(session, cid, *own) for cid in uploaders}
    members_all = set(
        await session.scalars(
            select(Channel.id).where(Channel.id.in_(uploaders), Channel.members_all)
        )
    )
    # The source's channel holds the date cutoff, also for another channel's
    # video in its playlist.
    channel = await session.get(Channel, source.channel_id) if source.channel_id else None
    members = await membership.member_channels(session, list(result.members_only), profiles)
    entries: dict[str, dict[str, Any]] = {}
    skipped: dict[str, str] = {}
    for vid, e in listed.items():
        reason = (
            "private"
            if _private(e["channel_id"])
            else _skip(
                e, source, channel, lists[e["channel_id"]], members, e["channel_id"] in members_all
            )
        )
        if reason is None:
            entries[vid] = e
        else:
            skipped[vid] = reason
    result.passed = len(entries)
    result.skips = Counter(skipped.values())
    result.titles = {vid: e.get("title") or "" for vid, e in listed.items()}

    new_channels = {e["channel_id"]: e for vid, e in entries.items() if vid not in videos}
    new_channels.pop(source.channel_id, None)
    for e in new_channels.values():
        await get_or_create_channel(session, e)
    # The channel rows first, as `get_or_create_channel` requires.
    await session.flush()

    for vid, e in entries.items():
        if vid not in videos:
            videos[vid] = Video(
                id=vid,
                channel_id=e["channel_id"],
                type=classify(e, from_shorts_tab=shorts),
                title=e.get("title") or vid,
                state=VideoState.PENDING,
            )
            session.add(videos[vid])
    await session.flush()
    # Membership is recorded for every stored video, the filtered ones too.
    await _link(session, source.id, list(videos))

    wanted = list(entries)
    active = await in_flight(session, wanted)
    failures = await _failures(session, wanted)
    now = datetime.now(UTC)
    jobs = []
    for vid in wanted:
        if videos[vid].state in (VideoState.COMPLETE, VideoState.STAGED):
            result.stored += 1
        elif videos[vid].state is VideoState.DELETED:
            result.deleted += 1
        elif videos[vid].state is VideoState.GONE:
            result.gave_up += 1
        elif vid in active:
            result.in_flight += 1
        elif vid in failures and _given_up(*failures[vid], now):
            result.gave_up += 1
        else:
            # A retry after a failure waits like a new video.
            videos[vid].state = VideoState.PENDING
            jobs.append(Job(kind=JobKind.ARCHIVE, video_id=vid))
    session.add_all(jobs)
    await session.flush()
    result.job_ids = [j.id for j in jobs]
    result.drops = [
        (job_id, vid, skipped[vid])
        for job_id, vid in await _droppable(
            session, source.id, {vid: listed[vid] for vid in skipped}, members
        )
    ]
    return result


async def in_flight(session: AsyncSession, video_ids: list[str]) -> set[str]:
    """The videos a job is about to store, which no poll queues."""
    return set(
        await session.scalars(
            # A running recording, merging after its live ended, stores the
            # video unless it fails. A VOD beside it would race it for one
            # tree directory. A queued record job does not count: outside a
            # cluster no recorder ever takes it.
            select(Job.video_id).where(
                Job.video_id.in_(video_ids),
                or_(
                    and_(
                        Job.kind == JobKind.ARCHIVE,
                        Job.state.in_([JobState.QUEUED, JobState.RUNNING]),
                    ),
                    and_(Job.kind == JobKind.RECORD, Job.state == JobState.RUNNING),
                ),
            )
        )
    )


# A listed video's own row. A poll links every stored video it lists, and only
# `video_source` has an index by video.
_LISTED = and_(
    VideoSource.source_id == ListingEntry.source_id, VideoSource.video_id == ListingEntry.video_id
)


async def _failures(
    session: AsyncSession, video_ids: list[str]
) -> dict[str, tuple[int, datetime | None, str | None]]:
    """Each video's number of failed archive jobs, and its newest failure's end and log_tail."""
    return {
        vid: (count, finished_at, log_tail)
        for vid, count, finished_at, log_tail in await session.execute(
            select(
                Job.video_id,
                func.count().over(partition_by=Job.video_id),
                Job.finished_at,
                Job.log_tail,
            )
            .where(
                Job.video_id.in_(video_ids),
                Job.kind == JobKind.ARCHIVE,
                Job.state == JobState.FAILED,
            )
            .order_by(Job.video_id, Job.finished_at.desc().nulls_last())
            .ext(distinct_on(Job.video_id))
        )
    }


def _retry_from(count: int, finished_at: datetime | None, log_tail: str | None) -> datetime | None:
    """From when polls queue a video with these failures (`_failures`) again, None for never."""
    if count < MAX_ARCHIVE_ATTEMPTS:
        return datetime.min.replace(tzinfo=UTC)
    tail = log_tail or ""
    if tail == NO_MEMBER or permanent(tail) or finished_at is None:
        return None
    return finished_at + RETRY_AFTER


def _given_up(
    count: int, finished_at: datetime | None, log_tail: str | None, now: datetime
) -> bool:
    retry_from = _retry_from(count, finished_at, log_tail)
    return retry_from is None or now < retry_from


async def _latest_entries(session: AsyncSession, video_ids: list[str]) -> list[ListingEntry]:
    """Each video's entry in the latest listing that holds it."""
    latest = (
        select(ListingEntry)
        .join(VideoSource, _LISTED)
        .join(Source, Source.id == ListingEntry.source_id)
        .where(VideoSource.video_id.in_(video_ids), Source.listing_empty.is_(False))
        .order_by(ListingEntry.video_id, Source.last_polled_at.desc().nulls_last())
        .ext(distinct_on(ListingEntry.video_id))
    )
    return list(await session.scalars(latest))


async def listed_members_only(session: AsyncSession, video_ids: list[str]) -> set[str]:
    """The videos the latest listing that holds them shows as members-only. A
    video that turned members-only once stored keeps its earlier type."""
    return {
        e.video_id for e in await _latest_entries(session, video_ids) if _members(e.availability)
    }


async def listed_private(session: AsyncSession, video_ids: list[str]) -> set[str]:
    """The videos the latest listing that holds them shows as private or deleted."""
    return {e.video_id for e in await _latest_entries(session, video_ids) if _private(e.channel_id)}


def _members(availability: str | None) -> bool:
    return classify({"availability": availability}) is VideoType.MEMBERS


async def retry_times(
    session: AsyncSession, videos: list[Video], profiles: list[str], now: datetime
) -> dict[str, datetime | None]:
    """From when polls queue each video again, a past time for the next poll, and
    None for a live they wait to see finished. A video no poll queues is left
    out. The caller leaves out the videos `in_flight` or SETTLED. A video
    passes by its source's last listing, unless that source `keeps_failing`.
    `profiles` are the present cookie profiles."""
    by_id = {v.id: v for v in videos}
    parent = aliased(Source)
    rows = (
        await session.execute(
            select(ListingEntry, Source, parent)
            .join(VideoSource, _LISTED)
            .join(Source, Source.id == ListingEntry.source_id)
            .outerjoin(parent, parent.id == Source.parent_id)
            .where(
                VideoSource.video_id.in_(by_id),
                ListingEntry.channel_id.is_not(None),
                Source.archiving,
                Source.listing_empty.is_(False),
                polled(parent),
            )
        )
    ).all()
    listed = [r for r in rows if not keeps_failing(r[1])]
    channel_ids = {e.channel_id for e, _, _ in listed} | {s.channel_id for _, s, _ in listed}
    # Held here, so `_wants` reads each row from the session and not from the database.
    held = [
        await session.get(GlobalWords, 1),
        *await session.scalars(select(Channel).where(Channel.id.in_(channel_ids - {None}))),
    ]
    members = await membership.member_channels(
        session, [e.channel_id for e, _, _ in listed], profiles
    )
    # Whether the live of each passing video still runs in every listing that passes it.
    passing: dict[str, bool] = {}
    for row, source, _ in listed:
        unfinished = row.live_status in _UNFINISHED_LIVE
        if row.video_id in passing and (unfinished or not passing[row.video_id]):
            continue
        is_members = by_id[row.video_id].type is VideoType.MEMBERS
        entry = {
            "title": row.title,
            "channel_id": row.channel_id,
            "timestamp": row.published_at.timestamp() if row.published_at else None,
            "availability": "subscriber_only" if is_members else row.availability,
        }
        if await _wants(session, source, entry, members):
            passing[row.video_id] = unfinished
    del held
    failures = await _failures(session, list(passing))
    times: dict[str, datetime | None] = {}
    for vid, unfinished in passing.items():
        at = _retry_from(*failures.get(vid, (0, None, None)))
        if at is not None:
            times[vid] = None if unfinished and at <= now else at
    return times


async def _link(session: AsyncSession, source_id: int, video_ids: list[str]) -> None:
    linked = set(
        await session.scalars(
            select(VideoSource.video_id).where(
                VideoSource.source_id == source_id, VideoSource.video_id.in_(video_ids)
            )
        )
    )
    session.add_all(
        VideoSource(video_id=v, source_id=source_id) for v in video_ids if v not in linked
    )
    await session.flush()


async def _droppable(
    session: AsyncSession,
    source_id: int,
    skipped: dict[str, dict[str, Any]],
    members: set[str],
) -> list[tuple[int, str]]:
    """Queued archive jobs of videos this source's filters now skip, unless
    another enabled, archiving source that lists the video still passes it.
    `skipped` holds this listing's entries by video id."""
    rows = (
        await session.execute(
            select(Job.id, Job.video_id, Video.channel_id)
            .join(Video, Video.id == Job.video_id)
            .where(
                Job.video_id.in_(skipped),
                Job.kind == JobKind.ARCHIVE,
                Job.state == JobState.QUEUED,
            )
        )
    ).all()
    if not rows:
        return []
    parent = aliased(Source)
    others = await session.execute(
        select(VideoSource.video_id, Source)
        .join(Source, Source.id == VideoSource.source_id)
        .outerjoin(parent, parent.id == Source.parent_id)
        .where(
            VideoSource.video_id.in_([r.video_id for r in rows]),
            Source.id != source_id,
            Source.archiving,
            polled(parent),
        )
    )
    # A private playlist entry lists no channel. Its video row holds the uploader's.
    owners = {r.video_id: r.channel_id for r in rows}
    wanted: set[str] = set()
    for vid, other in others:
        if vid in wanted:
            continue
        entry = {**skipped[vid], "channel_id": skipped[vid]["channel_id"] or owners[vid]}
        if await _wants(session, other, entry, members):
            wanted.add(vid)
    return [(r.id, r.video_id) for r in rows if r.video_id not in wanted]


async def _wants(
    session: AsyncSession, source: Source, entry: dict[str, Any], members: set[str]
) -> bool:
    """Whether `source`'s own poll would pass `entry`."""
    parent = await session.get(Source, source.parent_id) if source.parent_id else None
    own = [(parent.include_words, parent.exclude_words)] if parent is not None else []
    own.append((source.include_words, source.exclude_words))
    lists = await words.effective(session, entry["channel_id"], *own)
    channel = await session.get(Channel, source.channel_id) if source.channel_id else None
    uploader = await session.get(Channel, entry["channel_id"])
    members_all = uploader is not None and uploader.members_all
    return _skip(entry, source, channel, lists, members, members_all) is None


async def _replace_listing(
    session: AsyncSession, source_id: int, listed: dict[str, dict[str, Any]]
) -> None:
    """Title suggestions and the preview read every listed title, the skipped ones too."""
    await session.execute(delete(ListingEntry).where(ListingEntry.source_id == source_id))
    await session.execute(
        insert(ListingEntry),
        [
            {
                "source_id": source_id,
                "video_id": vid,
                "channel_id": e["channel_id"],
                "title": e.get("title") or "",
                "published_at": datetime.fromtimestamp(e["timestamp"], UTC)
                if e.get("timestamp") is not None
                else None,
                "availability": e.get("availability"),
                "live_status": e.get("live_status"),
            }
            for vid, e in listed.items()
        ],
    )


async def _add_playlists(session: AsyncSession, parent: Source, listing: dict[str, Any]) -> Synced:
    """A child playlist source per listed playlist that is not a source yet. A
    disabled child is still a source, so it is never created again. A child
    whose playlist left the listing is disabled."""
    titles: dict[str, str | None] = {}
    for e in listing.get("entries") or []:
        try:
            [parsed] = parse_source_url(e.get("url") or "")
        except InvalidSourceUrl:
            continue
        if parsed.kind is SourceKind.PLAYLIST:
            titles.setdefault(parsed.url, e.get("title"))
    urls = list(titles)
    result = Synced(mode="playlists", playlists=len(urls))
    if not urls:
        # An empty listing proves nothing about the channel's playlists.
        return result
    for child in await session.scalars(select(Source).where(Source.parent_id == parent.id)):
        if child.url in titles:
            child.title = titles[child.url] or child.title
        elif child.enabled:
            child.enabled = False
            child.last_error = UNLISTED
            result.disabled.append(child)
    taken = set(await session.scalars(select(Source.url).where(Source.url.in_(urls))))
    now = datetime.now(UTC)
    interval = timedelta(minutes=parent.poll_interval_minutes)
    result.added = len(set(urls) - taken)
    session.add_all(
        Source(
            url=url,
            title=titles[url],
            kind=SourceKind.PLAYLIST,
            channel_id=parent.channel_id,
            poll_interval_minutes=parent.poll_interval_minutes,
            other_channels=parent.other_channels,
            archiving=parent.archiving,
            parent_id=parent.id,
            # Spreads the first polls of many new children over one interval.
            last_polled_at=now - interval * random.random(),
        )
        for url in urls
        if url not in taken
    )
    await session.flush()
    return result


async def poll_source(
    sessionmaker: async_sessionmaker,
    source_id: int,
    settings: Settings,
    *,
    lister: Lister,
    cancel: Cancel,
    prober: membership.Prober,
) -> None:
    # yt-dlp's own lines during the listing carry the source too.
    with logs.context(source=source_id):
        await _poll_source(
            sessionmaker, source_id, settings, lister=lister, cancel=cancel, prober=prober
        )


async def _poll_source(
    sessionmaker: async_sessionmaker,
    source_id: int,
    settings: Settings,
    *,
    lister: Lister,
    cancel: Cancel,
    prober: membership.Prober,
) -> None:
    async with sessionmaker() as session:
        source = await session.get(Source, source_id)
        if source is None:  # deleted since due_sources
            return
        channel = await session.get(Channel, source.channel_id) if source.channel_id else None
        url, profile = source.url, await cookies.general(session)
        kind, channel_id = source.kind, source.channel_id
        emit(
            log,
            logging.INFO,
            "poll.start",
            source=source_id,
            url=url,
            kind=source.kind.value,
            channel=channel.name if channel is not None else None,
        )

    now = datetime.now(UTC)
    started = time.monotonic()
    try:
        missing: DownloadError | None = None
        try:
            listing = await _list(lister, settings, url, profile)
        except DownloadError as e:
            if kind is not SourceKind.TAB or NO_TAB not in str(e):
                raise
            listing, missing = {}, e
        if kind is SourceKind.TAB and channel_id is not None and not _has_entries(listing):
            member = await _member_lister(sessionmaker, settings, channel_id, profile)
            if member is not None:
                emit(
                    log,
                    logging.INFO,
                    "poll.member_listing",
                    source=source_id,
                    url=url,
                    profile=member,
                )
                listing, missing = await _list(lister, settings, url, member), None
        if missing is not None:
            raise missing
        async with sessionmaker() as session:
            source = await session.get(Source, source_id)
            source.last_polled_at = now
            source.last_error = None
            source.failing_since = None
            synced = await sync(session, source, listing, cookies.profiles(settings))
            await session.commit()
    except Exception as e:
        expected = isinstance(e, DownloadError)
        emit(
            log,
            logging.WARNING if expected else logging.ERROR,
            "poll.failed",
            source=source_id,
            url=url,
            reason=logs.error_text(e),
            took=human_duration(time.monotonic() - started),
            exc_info=not expected,
        )
        async with sessionmaker() as session:
            source = await session.get(Source, source_id)
            source.failing_since = _failing_since(source, now)
            source.last_polled_at = now
            source.last_error = logs.clip(f"{type(e).__name__}: {e}", logs.STORED_CHARS)
            await session.commit()
        return

    # The scheduler's dispatcher puts the new jobs on the queue.
    cancelled = 0
    for job_id, video_id, reason in synced.drops:
        cancelled += await _cancel_job(
            sessionmaker,
            job_id,
            cancel,
            video=video_id,
            title=synced.titles.get(video_id),
            source=source_id,
            reason=reason,
        )
    _log_done(source_id, url, synced, cancelled, time.monotonic() - started)
    await membership.check_memberships(sessionmaker, settings, synced.members_only, prober=prober)


async def _list(
    lister: Lister, settings: Settings, url: str, profile: str | None
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="savetube-") as private:
        cookiefile = cookies.cookiefile(settings, profile, Path(private))
        return await asyncio.to_thread(lister, url, cookiefile)


def _has_entries(listing: dict[str, Any]) -> bool:
    return any(e.get("id") for e in listing.get("entries") or [])


async def _member_lister(
    sessionmaker: async_sessionmaker, settings: Settings, channel_id: str, general: str | None
) -> str | None:
    """The member profile that lists a tab the general profile found empty or
    missing, as a channel whose uploads are all members-only shows without a
    member's cookies. The profile a members-only download takes. None while a
    YouTube block holds, or when the general profile is a member itself."""
    present = cookies.profiles(settings)
    async with sessionmaker() as session:
        if limits.blocked(await limits.load(session), datetime.now(UTC)) is not None:
            return None
        if general is not None and await membership.member_profile(session, channel_id, [general]):
            return None
        return await membership.member_profile(session, channel_id, present)


def _log_done(source_id: int, url: str, synced: Synced, cancelled: int, took: float) -> None:
    if synced.mode == "playlists":
        for child in synced.disabled:
            emit(
                log,
                logging.WARNING,
                "playlist.unlisted",
                source=child.id,
                parent=source_id,
                title=child.title,
            )
        emit(
            log,
            logging.INFO,
            "poll.done",
            source=source_id,
            url=url,
            playlists=synced.playlists,
            added=synced.added,
            disabled=len(synced.disabled),
            took=human_duration(took),
        )
        return
    if synced.mode == "no_owner":
        emit(log, logging.WARNING, "poll.no_owner", source=source_id, url=url, reason=NO_OWNER)
    if synced.mode is not None:
        emit(
            log,
            logging.INFO,
            "poll.done",
            source=source_id,
            url=url,
            listed=synced.listed,
            archiving="off" if synced.mode == "archiving_off" else None,
            took=human_duration(took),
        )
        return
    emit(
        log,
        logging.INFO,
        "poll.done",
        source=source_id,
        url=url,
        listed=synced.listed,
        passed=synced.passed,
        queued=len(synced.job_ids),
        stored=synced.stored,
        in_flight=synced.in_flight,
        gave_up=synced.gave_up,
        deleted=synced.deleted,
        cancelled=cancelled,
        **{f"skip_{reason}": synced.skips[reason] for reason in SKIPS},
        took=human_duration(took),
    )


async def _cancel_job(
    sessionmaker: async_sessionmaker,
    job_id: int,
    cancel: Cancel,
    *,
    video: str,
    title: str | None,
    source: int,
    reason: str,
) -> bool:
    async with sessionmaker() as session:
        job = await session.get(Job, job_id)
        if job.state is not JobState.QUEUED:
            return False
        if job.queue_job_id is not None:
            try:
                if not await cancel(job.queue_job_id):
                    return False  # a worker took it first
            except Exception:
                emit(log, logging.ERROR, "job.cancel_failed", job=job_id, exc_info=True)
                return False
        job.state = JobState.CANCELLED
        job.finished_at = datetime.now(UTC)
        await session.commit()
    emit(
        log,
        logging.INFO,
        "job.cancelled",
        job=job_id,
        video=video,
        title=logs.cut(title, 80),
        source=source,
        reason=reason,
    )
    return True
