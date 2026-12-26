import enum
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    MetaData,
    String,
    Text,
    false,
    func,
    literal,
    text,
    true,
    type_coerce,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, column_property, defer, mapped_column, undefer

from savetube.layout import VideoType


class SourceKind(enum.StrEnum):
    TAB = "tab"
    PLAYLIST = "playlist"
    PLAYLISTS = "playlists"


class VideoState(enum.StrEnum):
    PENDING = "pending"
    DOWNLOADING = "downloading"
    COMPLETE = "complete"
    FAILED = "failed"
    # Downloaded and verified, waiting on staging for the move into the tree.
    STAGED = "staged"
    # The user deleted its files. The row stays, so nothing downloads it again.
    DELETED = "deleted"
    # YouTube no longer serves it: removed, private, or unavailable while
    # another video plays (savetube.jobs.job). Nothing downloads it again.
    GONE = "gone"


class JobKind(enum.StrEnum):
    ARCHIVE = "archive"
    RECORD = "record"
    # One stream of a stored live swapped for a better one (savetube.watch).
    REPLACE = "replace"


class JobState(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    MISSED = "missed"
    CANCELLED = "cancelled"
    # The worker stopped during the run. A new run resumes it, and no attempt counts.
    INTERRUPTED = "interrupted"


class MissReason(enum.StrEnum):
    DVR_OFF = "dvr_off"
    ENDED_BEFORE_DETECTION = "ended_before_detection"
    RECORDER_FAILED = "recorder_failed"


class CancelReason(enum.StrEnum):
    """Why nothing runs a queued job. The poll's are its skips (savetube.poll.SKIPS)."""

    WORDS = "words"
    MEMBERS = "members"
    OTHER = "other"
    DATE = "date"
    LIVE = "live"
    PRIVATE = "private"
    # A user's format pick took over from a queued automatic replace.
    PICK = "pick"


def _enum(cls: type[enum.StrEnum]) -> Enum:
    # VARCHAR plus CHECK instead of a Postgres enum type, so adding a value is
    # a constraint swap rather than ALTER TYPE.
    return Enum(
        cls,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Channel(Base):
    __tablename__ = "channel"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    handle: Mapped[str | None]
    name: Mapped[str]
    # Fixed at first add. A later rename on YouTube changes `name` only.
    dir_name: Mapped[str] = mapped_column(unique=True)
    include_words: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    exclude_words: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    # The listing's approximate timestamp is compared, so the cutoff is coarse.
    date_after: Mapped[date | None]
    format: Mapped[str] = mapped_column(default="bv*+ba/b", server_default="bv*+ba/b")
    watch_lives: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Members-only videos skip the title words. The membership check still applies.
    members_all: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Entries of the channel's playlist sources skip the include words. The
    # exclude words still apply.
    playlists_pass: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Entries of every source of the channel skip all the title words. The
    # other checks still apply.
    keep_all: Mapped[bool] = mapped_column(default=False, server_default=false())
    # The user's pause of this channel's uploads, as DownloadSettings.paused is of all.
    paused: Mapped[bool] = mapped_column(default=False, server_default=false())
    # The profile picture YouTube serves, from a tab listing. Null until a scan or
    # a tab poll finds it.
    avatar_url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GlobalWords(Base):
    """The one row of title words every source merges in."""

    __tablename__ = "global_words"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1, autoincrement=False)
    include_words: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    exclude_words: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")


class DownloadSettings(Base):
    """The one row of archive download limits. Recordings ignore them."""

    __tablename__ = "download_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("max_concurrent BETWEEN 1 AND 10", name="max_concurrent"),
        CheckConstraint("rate_limit_bytes > 0", name="rate_limit_bytes"),
        CheckConstraint(
            "(window_start IS NULL AND window_end IS NULL)"
            " OR (window_start IS NOT NULL AND window_end IS NOT NULL"
            " AND window_start <> window_end)",
            name="window",
        ),
        CheckConstraint("NOT window_enabled OR window_start IS NOT NULL", name="window_enabled"),
        CheckConstraint("daily_limit >= 1", name="daily_limit"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1, autoincrement=False)
    max_concurrent: Mapped[int] = mapped_column(default=1, server_default="1")
    rate_limit_bytes: Mapped[int | None] = mapped_column(BigInteger)
    # Local times in savetube.tz.TIMEZONE. Both set or both null.
    window_start: Mapped[time | None]
    window_end: Mapped[time | None]
    # Off keeps the times and ignores them.
    window_enabled: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Archive downloads per day in savetube.tz.TIMEZONE. Null for no cap.
    daily_limit: Mapped[int | None]
    # The pause after a YouTube block, and the blocks since the last success.
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    block_count: Mapped[int] = mapped_column(default=0, server_default="0")
    # The user's pause: no archive download starts, and running ones stop.
    paused: Mapped[bool] = mapped_column(default=False, server_default=false())
    # The cookie profile of every poll, live probe and non-members download.
    # Null runs them cookie-free.
    cookie_profile: Mapped[str | None] = mapped_column(Text)


class CookieProfile(Base):
    """A cookie profile present in SAVETUBE_COOKIES_DIR, by name. The
    scheduler, which mounts the profiles, records them every tick, so the web
    lists them without the mount."""

    __tablename__ = "cookie_profile"

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The YouTube account the file holds, read once per file content.
    account_name: Mapped[str | None] = mapped_column(Text)
    account_handle: Mapped[str | None] = mapped_column(Text)
    # The sha256 hex of the file the account was read from. Null after a failed
    # read, so the read retries once account_checked_at is old enough.
    account_digest: Mapped[str | None] = mapped_column(Text)
    account_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The pause after googlevideo refused this profile's downloads, and the
    # refusals since its last success or file change.
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    block_count: Mapped[int] = mapped_column(default=0, server_default="0")


class Membership(Base):
    """Whether a cookie profile's account is a member of a channel, from the
    last check (savetube.cookies)."""

    __tablename__ = "membership"

    channel_id: Mapped[str] = mapped_column(
        ForeignKey("channel.id", ondelete="CASCADE"), primary_key=True
    )
    profile: Mapped[str] = mapped_column(Text, primary_key=True)
    is_member: Mapped[bool]
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The members-only video the check read.
    video_id: Mapped[str] = mapped_column(String(16))


class Source(Base):
    __tablename__ = "source"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(unique=True)
    # A playlist's title from YouTube. Null for a tab or a channel's playlists.
    title: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[SourceKind] = mapped_column(_enum(SourceKind))
    # Null for a playlist that spans channels.
    channel_id: Mapped[str | None] = mapped_column(ForeignKey("channel.id"))
    enabled: Mapped[bool] = mapped_column(default=True)
    poll_interval_minutes: Mapped[int] = mapped_column(default=360)
    # Merged with the global, channel and parent lists (savetube.words.effective).
    include_words: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    exclude_words: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    # Off: a playlist source archives only its own channel's uploads.
    other_channels: Mapped[bool] = mapped_column(default=False, server_default=false())
    # The `playlists` source that created this playlist source.
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("source.id", ondelete="CASCADE"))
    # Off: polls record the listing but create no videos and no archive jobs.
    # The server default is on for rows from before the flag existed.
    archiving: Mapped[bool] = mapped_column(default=False, server_default=true())
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # The first failed poll since the last one that worked, or since a gap in the
    # polls (savetube.poll). Null while polls work.
    failing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last listing was empty, so its `listing_entry` rows are of an earlier one.
    listing_empty: Mapped[bool] = mapped_column(default=False, server_default=false())


class ListingEntry(Base):
    """A video the source's last listing showed, before any filter."""

    __tablename__ = "listing_entry"

    source_id: Mapped[int] = mapped_column(
        ForeignKey("source.id", ondelete="CASCADE"), primary_key=True
    )
    video_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    # No foreign key: a playlist lists uploads of channels that are never stored.
    channel_id: Mapped[str | None] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(Text)
    # The listing's approximate timestamp, which a channel's `date_after` is
    # compared with. Null when YouTube showed none.
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # As yt-dlp names them. A stored video keeps the type it had when these change.
    availability: Mapped[str | None] = mapped_column(Text)
    live_status: Mapped[str | None] = mapped_column(Text)


def _stream(codec: str) -> str:
    """savetube.formats.stored_streams in SQL: the first requested format with
    that stream, or the info dict itself without requested formats."""
    return (
        "(CASE WHEN info->'requested_formats'->0 IS NULL THEN info"
        " ELSE jsonb_path_query_first(info,"
        f" '$.requested_formats[*] ? (@.{codec} != null && @.{codec} != \"none\")') END)"
    )


def _number(stream: str, key: str) -> str:
    # A non-number value reads as null, so no info dict fails the insert.
    return f"jsonb_path_query_first({stream}, '$.{key} ? (@.type() == \"number\")')::numeric"


_V = _stream("vcodec")
_A = _stream("acodec")
_VIDEO_KBPS = (
    f"COALESCE({_number(_V, 'filesize')} * 8 / 1000 / NULLIF(duration, 0),"
    f" NULLIF({_number(_V, 'vbr')}, 0), {_number(_V, 'tbr')})::double precision"
)


_LISTS = [
    "formats",
    "automatic_captions",
    "subtitles",
    "thumbnails",
    "heatmap",
    "requested_downloads",
]


class Video(Base):
    __tablename__ = "video"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    channel_id: Mapped[str] = mapped_column(ForeignKey("channel.id"), index=True)
    type: Mapped[VideoType] = mapped_column(_enum(VideoType))
    title: Mapped[str]
    upload_date: Mapped[date | None]
    duration: Mapped[int | None]
    live_status: Mapped[str | None]
    availability: Mapped[str | None]
    format_id: Mapped[str | None]
    # Relative to the archive root.
    dir_path: Mapped[str | None]
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    state: Mapped[VideoState] = mapped_column(_enum(VideoState), default=VideoState.PENDING)
    info: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # `info` without the lists that make up most of it: the top-level fields
    # and `requested_formats` that formats.stored_streams reads.
    stream_info: Mapped[dict[str, Any] | None] = column_property(
        type_coerce(info.op("-")(literal(_LISTS, ARRAY(Text))), JSONB), deferred=True
    )
    # The format ids an interrupted archive download chose, so its retry
    # resumes the parts in `.incoming/<video id>/`. Null without parts.
    resume_format: Mapped[str | None] = mapped_column(Text)
    # The membership level YouTube named when it refused the video, such as a
    # channel's higher tier. Null when no refusal named one.
    members_level: Mapped[str | None] = mapped_column(Text)
    # The integrity checks the stored download passed (savetube.integrity).
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_checks: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # The stored streams' quality, generated from `info` (migration 0022), so
    # the Videos page filters without reading the TOASTed info dict: on 5,000
    # videos that read took about 2 s a query, and these columns about 1 ms.
    video_codec: Mapped[str | None] = mapped_column(
        Text, Computed(f"NULLIF({_V}->>'vcodec', 'none')", persisted=True)
    )
    audio_codec: Mapped[str | None] = mapped_column(
        Text, Computed(f"NULLIF({_A}->>'acodec', 'none')", persisted=True)
    )
    video_width: Mapped[int | None] = mapped_column(
        Computed(f"round({_number(_V, 'width')})::integer", persisted=True)
    )
    video_height: Mapped[int | None] = mapped_column(
        Computed(f"round({_number(_V, 'height')})::integer", persisted=True)
    )
    video_fps: Mapped[float | None] = mapped_column(
        Computed(f"{_number(_V, 'fps')}::double precision", persisted=True)
    )
    # The stream's measured size over the stored duration, else vbr, else
    # tbr: a stream yt-dlp reports only one rate for. The measured size comes
    # first, because a live's DASH manifest states less than the recording holds.
    video_kbps: Mapped[float | None] = mapped_column(Computed(_VIDEO_KBPS, persisted=True))
    # `encode` for savetube's re-encode, `https` for a YouTube download, a
    # recording's protocol otherwise.
    video_protocol: Mapped[str | None] = mapped_column(
        Text, Computed(f"{_V}->>'protocol'", persisted=True)
    )
    # YouTube Premium's higher-bitrate format, such as itag 616.
    premium: Mapped[bool | None] = mapped_column(
        Computed(f"COALESCE({_V}->>'format_note' LIKE '%Premium%', false)", persisted=True)
    )


class VideoSource(Base):
    __tablename__ = "video_source"

    video_id: Mapped[str] = mapped_column(
        ForeignKey("video.id", ondelete="CASCADE"), primary_key=True
    )
    source_id: Mapped[int] = mapped_column(
        ForeignKey("source.id", ondelete="CASCADE"), primary_key=True
    )


class Job(Base):
    __tablename__ = "job"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[JobKind] = mapped_column(_enum(JobKind))
    state: Mapped[JobState] = mapped_column(_enum(JobState), default=JobState.QUEUED, index=True)
    video_id: Mapped[str | None] = mapped_column(ForeignKey("video.id"), index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    miss_reason: Mapped[MissReason | None] = mapped_column(_enum(MissReason))
    # Null for a job cancelled before the column existed too.
    cancel_reason: Mapped[CancelReason | None] = mapped_column(_enum(CancelReason))
    log_tail: Mapped[str | None] = mapped_column(Text)
    # The Kubernetes Job of a recording.
    k8s_job_name: Mapped[str | None]
    # The procrastinate job of a dispatched archive. Null while it waits for
    # the dispatcher (savetube.jobs.dispatch).
    queue_job_id: Mapped[int | None] = mapped_column(BigInteger)
    # A recording's announced start, from the waiting room. Null for a stream
    # found already live, and for an archive.
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The download window's next start, for an archive job waiting outside the
    # window. Null inside it.
    deferred_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The running download's current stream: savetube.logs.progress, written by
    # the worker at most every few seconds. None writes SQL NULL, not JSON
    # null, so `progress IS NULL` holds for a cleared row.
    progress: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The format ids a replace job downloads, `+`-joined. Null for other kinds.
    format_id: Mapped[str | None] = mapped_column(Text)
    # A replace the user picked on the video page. It dispatches before
    # waiting archive jobs (savetube.jobs.dispatch).
    manual: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FormatWatch(Base):
    """The format watch of a stored live, or the formats a user's probe found
    for any complete video."""

    __tablename__ = "format_watch"

    video_id: Mapped[str] = mapped_column(
        ForeignKey("video.id", ondelete="CASCADE"), primary_key=True
    )
    # When the live aired (savetube.watch.aired_at). The automatic watch runs
    # WATCH_DAYS from here. Null for a row a user's probe made: no automatic
    # probe or replace ever touches it.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last probe, failed or not. Null before the first.
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The counted formats of the last probe that succeeded (savetube.formats.counted).
    formats: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    # Seconds: the VOD's from the probe, and the stored file's from ffprobe.
    vod_duration: Mapped[float | None] = mapped_column(Float)
    stored_duration: Mapped[float | None] = mapped_column(Float)
    # The last probe's failure, null after a success.
    probe_error: Mapped[str | None] = mapped_column(Text)
    # A user's pick from the video page ends the automatic replaces.
    manual: Mapped[bool] = mapped_column(default=False, server_default=false())
    # The stored file a replace moved aside, while it is kept. Relative to the
    # archive root. Null before a replace and after the original is deleted.
    original_path: Mapped[str | None] = mapped_column(Text)
    # When the scheduler deletes the original of a swap outside an open watch.
    # Null while an open watch keeps it until its end.
    original_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the automatic watch ended.
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LiveSeen(Base):
    """A video id live detection probed, so no check probes it again."""

    __tablename__ = "live_seen"

    video_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    # The probe's fields that `savetube.live` reads. Null for a video the probe
    # could not read, such as a private or members-only one.
    info: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The last probe. A null `info` is probed again RETRY_UNREADABLE after it
    # (savetube.live), since a member profile or a membership may appear.
    probed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The last check whose feed or Live tab listed the id. The hourly cleanup
    # deletes the row LIVE_SEEN_DAYS later (savetube.cleanup).
    listed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EncodeState(enum.StrEnum):
    # The job file waits in `.encode/queue/`.
    QUEUED = "queued"
    # The encoder renamed it into `.encode/claimed/`.
    CLAIMED = "claimed"
    SUCCEEDED = "succeeded"
    # The encoder failed it, or its result failed the check. The video is not
    # queued again until a user requeues it.
    FAILED = "failed"
    # A user deleted the queue file.
    CANCELLED = "cancelled"
    # A failure the user requeued: the video may be queued again.
    REQUEUED = "requeued"
    # Its file is in no folder for LOST_AFTER (savetube.encode), so the video
    # may be queued again.
    LOST = "lost"
    # A replace swapped out the video stream it encoded, so the video may be
    # queued again.
    SUPERSEDED = "superseded"


class EncodeSettings(Base):
    """The one row of external re-encoding."""

    __tablename__ = "encode_settings"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1, autoincrement=False)
    enabled: Mapped[bool] = mapped_column(default=False, server_default=false())
    # The options `savetube.encode.job_options` puts in a job file.
    tune: Mapped[str] = mapped_column(Text, server_default="hq")
    cq: Mapped[int] = mapped_column(server_default="46")
    # None keeps the source's frame rate.
    fps_cap: Mapped[float | None] = mapped_column(Float)
    # The cap for a title still_words matches.
    still_fps_cap: Mapped[float | None] = mapped_column(Float, server_default="30")
    # A title that is not still keeps a rate above fps_cap when its motion
    # score reaches this. None applies fps_cap without measuring.
    motion_threshold: Mapped[float | None] = mapped_column(Float, server_default="1.0")
    still_words: Mapped[list[str]] = mapped_column(
        ARRAY(Text),
        server_default=text(
            '\'{歌枠,うたわく,ASMR,雑談,karaoke,"singing stream","free talk",freetalk}\'::text[]'
        ),
    )
    # A 3D live often names 歌枠 too.
    still_exclude_words: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{3D}'::text[]")
    )


class EncodeJob(Base):
    """One job file under `.encode/`. The
    scheduler moves `state` along as it finds the file in each folder."""

    __tablename__ = "encode_job"
    __table_args__ = (
        Index(
            "uq_encode_job_open_video",
            "video_id",
            unique=True,
            postgresql_where=text("state IN ('queued', 'claimed')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("video.id"), index=True)
    state: Mapped[EncodeState] = mapped_column(
        _enum(EncodeState), default=EncodeState.QUEUED, index=True
    )
    profile: Mapped[str] = mapped_column(Text)
    # The job file's options. None for a job queued before options existed,
    # whose check reads its named profile.
    options: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The stored file at queueing, relative to the archive root. The swap
    # refuses a stored file that changed since.
    source_path: Mapped[str] = mapped_column(Text)
    source_size: Mapped[int] = mapped_column(BigInteger)
    # From the done or failed job file.
    encoder: Mapped[str | None] = mapped_column(Text)
    ffmpeg_version: Mapped[str | None] = mapped_column(Text)
    result_size: Mapped[int | None] = mapped_column(BigInteger)
    reason: Mapped[str | None] = mapped_column(Text)
    log_tail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # The last scan that found the job file in queue/, claimed/ or work/.
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AttentionDismissal(Base):
    """A Needs attention item the user dismissed."""

    __tablename__ = "attention_dismissal"

    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    # A job id, or the video id of a held replace.
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    dismissed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Notification(Base):
    """An item the scheduler posted to Discord, so it posts once."""

    __tablename__ = "notification"

    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    # A record job id, or a cookie profile name.
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StorageSample(Base):
    __tablename__ = "storage_sample"

    sampled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    total_bytes: Mapped[int] = mapped_column(BigInteger)
    free_bytes: Mapped[int] = mapped_column(BigInteger)


# Loader options for a Video whose code reads stream_info, never info.
STREAMS_ONLY = (defer(Video.info, raiseload=True), undefer(Video.stream_info))
