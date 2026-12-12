"""Create, seed and drop the database of one frontend smoke run.

Usage, from the repo root with SAVETUBE_TEST_DATABASE_URL set:
  uv run --project backend python seed.py create <db name> <archive root> <manifest path>
  uv run --project backend python seed.py drop <db name>

The database name follows the `test_db` suite, savetube_test_<unix seconds>_<hex>,
so that suite's setup also drops one a killed run leaves behind. The manifest is JSON
with the ids the smoke checks open. Nothing here prints the database URL.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import sqlalchemy as sa
from savetube.config import Settings
from savetube.db.migrate import migrate
from savetube.db.models import (
    Channel,
    CookieProfile,
    DownloadSettings,
    EncodeJob,
    EncodeState,
    FormatWatch,
    Job,
    JobKind,
    JobState,
    Membership,
    MissReason,
    Source,
    SourceKind,
    StorageSample,
    Video,
    VideoSource,
    VideoState,
)
from savetube.layout import VideoType, channel_dir_name, video_dir
from sqlalchemy.orm import Session

DB_RE = re.compile(r"savetube_test_\d+_[0-9a-f]+")
NOW = datetime.now(UTC)

MAIN = "UCe2eMainChannel00000001"
OTHER = "UCe2eOtherChannel0000002"
ALPHA = "UCe2eAlphaChannel0000003"
PLAYABLE = "e2ePlay0001"


def test_dsn(name: str) -> str:
    """SAVETUBE_TEST_DATABASE_URL with its database swapped for `name`."""
    if not DB_RE.fullmatch(name):
        raise SystemExit(f"database name must match {DB_RE.pattern}")
    admin = os.environ.get("SAVETUBE_TEST_DATABASE_URL", "")
    if not admin:
        raise SystemExit("SAVETUBE_TEST_DATABASE_URL is unset")
    return urlunsplit(urlsplit(admin)._replace(path=f"/{name}"))


def _admin_engine() -> sa.Engine:
    admin = Settings(database_url=os.environ["SAVETUBE_TEST_DATABASE_URL"])
    return sa.create_engine(admin.sqlalchemy_url, isolation_level="AUTOCOMMIT")


def ffmpeg() -> str | None:
    """ffmpeg on PATH, else the binary of the imageio-ffmpeg wheel through uvx."""
    if found := shutil.which("ffmpeg"):
        return found
    try:
        out = subprocess.run(
            [
                "uvx",
                "--with",
                "imageio-ffmpeg",
                "python",
                "-I",
                "-c",
                "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def make_media(directory: Path, video_id: str) -> bool:
    """A 2 s H.264/Opus mkv, its Opus audio copy and an English vtt. False without ffmpeg."""
    exe = ffmpeg()
    if exe is None:
        return False
    directory.mkdir(parents=True, exist_ok=True)
    mkv = directory / f"{video_id}.mkv"
    subprocess.run(
        [
            exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=160x90:rate=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440",
            "-t",
            "2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "libopus",
            str(mkv),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    subprocess.run(
        [
            exe,
            "-y",
            "-i",
            str(mkv),
            "-vn",
            "-c:a",
            "copy",
            str(directory / f"{video_id}.opus"),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    (directory / f"{video_id}.en.vtt").write_text(
        "WEBVTT\n\n00:00:00.000 --> 00:00:01.500\nsmoke\n", encoding="utf-8"
    )
    return True


def seed(session: Session, archive_root: Path) -> dict:
    main_dir = channel_dir_name("E2E Main", MAIN)
    session.add_all(
        [
            Channel(
                id=MAIN,
                handle="@e2emain",
                name="E2E Main",
                dir_name=main_dir,
                watch_lives=True,
                avatar_url="https://yt3.ggpht.com/e2e-main-avatar",
            ),
            Channel(
                id=OTHER,
                handle="@e2eother",
                name="E2E Other",
                dir_name=channel_dir_name("E2E Other", OTHER),
            ),
        ]
    )
    session.flush()

    base = "https://www.youtube.com/channel/"
    tab_videos = Source(
        url=f"{base}{MAIN}/videos",
        kind=SourceKind.TAB,
        channel_id=MAIN,
        archiving=True,
        last_polled_at=NOW - timedelta(minutes=30),
    )
    tab_streams = Source(
        url=f"{base}{MAIN}/streams",
        kind=SourceKind.TAB,
        channel_id=MAIN,
        archiving=True,
        last_polled_at=NOW - timedelta(minutes=30),
    )
    playlist = Source(
        url="https://www.youtube.com/playlist?list=PLe2eSmoke",
        kind=SourceKind.PLAYLIST,
        title="E2E Playlist",
        channel_id=MAIN,
        archiving=True,
        last_polled_at=NOW - timedelta(hours=1),
    )
    other_tab = Source(
        url=f"{base}{OTHER}/videos",
        kind=SourceKind.TAB,
        channel_id=OTHER,
        archiving=True,
        last_polled_at=NOW - timedelta(hours=2),
    )
    session.add_all([tab_videos, tab_streams, playlist, other_tab])
    session.flush()

    info = {
        "id": PLAYABLE,
        "title": "Playable smoke video",
        "upload_date": "20261001",
        "ext": "mkv",
        "channel": "E2E Main",
        "duration": 2,
        "webpage_url": f"https://www.youtube.com/watch?v={PLAYABLE}",
        "subtitles": {"en": [{"ext": "vtt", "name": "English"}]},
        "format_id": "137+140",
        "requested_formats": [
            {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none",
             "height": 1080, "fps": 30, "tbr": 1100.0},
            # A VOD download's stream: the listed 140 stands for it.
            {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128.0,
             "protocol": "https"},
        ],
    }
    playable_dir = video_dir(main_dir, VideoType.VIDEOS, info)
    media = make_media(archive_root / playable_dir, PLAYABLE)
    size = (
        sum(p.stat().st_size for p in (archive_root / playable_dir).iterdir())
        if media
        else 1000
    )

    def video(vid, channel, vtype, title, day, state=VideoState.COMPLETE, **kw):
        complete = state is VideoState.COMPLETE
        return Video(
            id=vid,
            channel_id=channel,
            type=vtype,
            title=title,
            upload_date=day,
            duration=kw.pop("duration", 600),
            state=state,
            live_status="was_live" if vtype is VideoType.LIVES else "not_live",
            size_bytes=kw.pop("size_bytes", 50_000_000) if complete else None,
            completed_at=NOW - timedelta(days=kw.pop("age_days", 2))
            if complete
            else None,
            **kw,
        )

    videos = [
        video(
            PLAYABLE,
            MAIN,
            VideoType.VIDEOS,
            info["title"],
            date(2026, 10, 1),
            duration=2,
            size_bytes=size,
            age_days=1,
            dir_path=str(playable_dir),
            info=info,
            verified_at=NOW - timedelta(days=1),
            verified_checks=["size", "probe", "packets"],
        ),
        video(
            "e2eVideo002",
            MAIN,
            VideoType.VIDEOS,
            "Second upload",
            date(2026, 9, 20),
            age_days=10,
        ),
        video(
            "e2eShort001",
            MAIN,
            VideoType.SHORTS,
            "A short",
            date(2026, 9, 25),
            duration=40,
        ),
        video(
            "e2eLive0001",
            MAIN,
            VideoType.LIVES,
            "Past stream",
            date(2026, 9, 18),
            duration=7200,
            age_days=20,
        ),
        video(
            "e2eMembr001",
            MAIN,
            VideoType.MEMBERS,
            "Members stream",
            date(2026, 9, 15),
            duration=3600,
            age_days=25,
        ),
        video(
            "e2ePend0001",
            MAIN,
            VideoType.VIDEOS,
            "Waiting upload",
            date(2026, 10, 15),
            state=VideoState.PENDING,
        ),
        video(
            "e2eRun00001",
            MAIN,
            VideoType.VIDEOS,
            "Downloading upload",
            date(2026, 10, 16),
            state=VideoState.DOWNLOADING,
        ),
        video(
            "e2eFail0001",
            MAIN,
            VideoType.VIDEOS,
            "Broken upload",
            date(2026, 10, 10),
            state=VideoState.FAILED,
        ),
        video(
            "e2eGone0001",
            MAIN,
            VideoType.VIDEOS,
            "Removed upload",
            date(2026, 10, 9),
            state=VideoState.GONE,
        ),
        video(
            "e2eRec00001",
            MAIN,
            VideoType.LIVES,
            "Upcoming stream",
            None,
            state=VideoState.PENDING,
        ),
        video(
            "e2eOther001",
            OTHER,
            VideoType.VIDEOS,
            "Other channel upload",
            date(2026, 9, 30),
            age_days=5,
        ),
    ]
    session.add_all(videos)
    session.flush()
    for v in videos:
        if v.channel_id == MAIN:
            source = tab_streams if v.type is VideoType.LIVES else tab_videos
            session.add(VideoSource(video_id=v.id, source_id=source.id))
    session.add(VideoSource(video_id="e2eVideo002", source_id=playlist.id))
    session.add(VideoSource(video_id="e2eOther001", source_id=other_tab.id))

    session.add_all(
        [
            Job(kind=JobKind.ARCHIVE, state=JobState.QUEUED, video_id="e2ePend0001"),
            # Waits behind the running download, and lists among the downloads.
            Job(
                kind=JobKind.REPLACE,
                state=JobState.QUEUED,
                video_id="e2eVideo002",
                format_id="299",
                manual=True,
            ),
            Job(
                kind=JobKind.ARCHIVE,
                state=JobState.RUNNING,
                video_id="e2eRun00001",
                attempts=1,
                started_at=NOW - timedelta(minutes=3),
                progress={
                    "format": "299",
                    "pct": 42.0,
                    "done": 4_200_000,
                    "total": 10_000_000,
                    "speed": 1_000_000,
                    "eta": 6,
                },
            ),
            Job(
                kind=JobKind.ARCHIVE,
                state=JobState.FAILED,
                video_id="e2eFail0001",
                attempts=3,
                log_tail="ERROR: [youtube] e2eFail0001: Video unavailable",
                started_at=NOW - timedelta(hours=2),
                finished_at=NOW - timedelta(hours=2),
            ),
            Job(
                kind=JobKind.ARCHIVE,
                state=JobState.FAILED,
                video_id="e2eGone0001",
                attempts=1,
                log_tail="ERROR: [youtube] e2eGone0001: This video has been removed by the uploader",
                started_at=NOW - timedelta(hours=3),
                finished_at=NOW - timedelta(hours=3),
            ),
            Job(
                kind=JobKind.ARCHIVE,
                state=JobState.SUCCEEDED,
                video_id=PLAYABLE,
                attempts=1,
                started_at=NOW - timedelta(days=1, minutes=5),
                finished_at=NOW - timedelta(days=1),
            ),
            Job(
                kind=JobKind.RECORD,
                state=JobState.QUEUED,
                video_id="e2eRec00001",
                scheduled_at=NOW + timedelta(hours=5),
            ),
            Job(
                kind=JobKind.RECORD,
                state=JobState.SUCCEEDED,
                video_id="e2eLive0001",
                started_at=NOW - timedelta(days=20, hours=2),
                finished_at=NOW - timedelta(days=20),
            ),
        ]
    )
    # The format watch only reads the row, so the playable video carries one for
    # the video page's format table: AAC stored, Opus offered.
    session.add(
        FormatWatch(
            video_id=PLAYABLE,
            started_at=NOW - timedelta(days=1),
            checked_at=NOW - timedelta(hours=1),
            vod_duration=2.0,
            stored_duration=2.0,
            formats=[
                {"format_id": "140", "protocol": "https", "vcodec": "none",
                 "acodec": "mp4a.40.2", "abr": 129.5, "filesize": 33_000},
                {"format_id": "251", "protocol": "https", "vcodec": "none",
                 "acodec": "opus", "abr": 129.6, "filesize": 33_100},
                {"format_id": "137", "protocol": "https", "vcodec": "avc1.640028",
                 "acodec": "none", "height": 1080, "fps": 30, "tbr": 476.5,
                 "filesize": 120_000},
            ],
        )
    )
    # A migration inserts the row with the defaults.
    session.merge(
        DownloadSettings(
            id=1,
            max_concurrent=2,
            rate_limit_bytes=5_000_000,
            window_start=time(1, 0),
            window_end=time(7, 0),
            window_enabled=False,
            daily_limit=20,
            blocked_until=NOW + timedelta(hours=1),
            block_count=1,
            cookie_profile="main",
        )
    )
    session.add(
        StorageSample(
            sampled_at=NOW, total_bytes=4_000_000_000_000, free_bytes=1_500_000_000_000
        )
    )
    rule_rows(session, video, tab_videos, tab_streams)
    return {
        "channel_id": MAIN,
        "other_channel_id": OTHER,
        "video_id": PLAYABLE,
        "media": media,
        **RULE_IDS,
    }


# The ids ui_rules.py opens, beside the smoke's.
RULE_IDS = {
    "failed_video_id": "e2eFail0001",
    "gone_video_id": "e2eGone0001",
    "staged_video_id": "e2eStag0001",
    "recording_video_id": "e2eRecNow001",
    "held_video_id": "e2eHeld0001",
    "waiting_source_url": "https://www.youtube.com/playlist?list=PLe2eWaitFirst",
}


def rule_rows(session: Session, video, tab_videos: Source, tab_streams: Source) -> None:
    """Rows the frontend rule checks need beyond the smoke's. None of them adds a
    failed archive job or a stored H.264 video, which the smoke counts."""
    # Enough complete uploads for a second page of a channel tab.
    bulk = [
        video(
            f"e2eBulk{i:04d}",
            MAIN,
            VideoType.VIDEOS,
            f"Bulk upload {i:02d}",
            date(2025, 1, 1) + timedelta(days=i),
            age_days=30 + i,
        )
        for i in range(31)
    ]
    others = [
        video(
            "e2eStag0001",
            MAIN,
            VideoType.VIDEOS,
            "Staged upload",
            date(2026, 10, 20),
            state=VideoState.STAGED,
        ),
        video("e2eRecNow001", MAIN, VideoType.LIVES, "Live right now", None,
              state=VideoState.DOWNLOADING),
        video("e2eRecSoon01", MAIN, VideoType.LIVES, "Sooner stream", None,
              state=VideoState.PENDING),
        video("e2eRecLive01", MAIN, VideoType.LIVES, "Found live stream", None,
              state=VideoState.PENDING),
        video("e2ePrep0001", MAIN, VideoType.VIDEOS, "Preparing upload", date(2026, 10, 21),
              state=VideoState.DOWNLOADING),
        # Stored as VP9 and AAC, and the probe offers AV1 and Opus: a held upgrade,
        # because the VOD runs 2 s longer than the stored file.
        video(
            "e2eHeld0001",
            MAIN,
            VideoType.LIVES,
            "Held stream",
            date(2026, 9, 10),
            info={
                "id": "e2eHeld0001",
                "title": "Held stream",
                "format_id": "248+140",
                "requested_formats": [
                    {"format_id": "248", "vcodec": "vp09.00.40.08", "acodec": "none",
                     "height": 1080, "fps": 30, "tbr": 2000.0, "protocol": "https"},
                    {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2",
                     "abr": 128.0, "protocol": "https"},
                ],
            },
        ),
        *[
            video(f"e2eMiss{i:04d}", MAIN, VideoType.LIVES, f"Missed stream {i}", None,
                  state=VideoState.FAILED)
            for i in range(8)
        ],
    ]
    # The helper stores a size for complete videos only.
    others[0].size_bytes = 70_000_000
    session.add_all([*bulk, *others])
    session.flush()
    for v in [*bulk, *others]:
        source = tab_streams if v.type is VideoType.LIVES else tab_videos
        session.add(VideoSource(video_id=v.id, source_id=source.id))

    jobs = [
        Job(kind=JobKind.RECORD, state=JobState.RUNNING, video_id="e2eRecNow001", attempts=1,
            scheduled_at=NOW - timedelta(minutes=35), started_at=NOW - timedelta(minutes=30),
            progress={"done": 734_003_200, "speed": 2_000_000}),
        Job(kind=JobKind.RECORD, state=JobState.QUEUED, video_id="e2eRecSoon01",
            scheduled_at=NOW + timedelta(hours=2)),
        Job(kind=JobKind.RECORD, state=JobState.QUEUED, video_id="e2eRecLive01"),
        Job(kind=JobKind.ARCHIVE, state=JobState.RUNNING, video_id="e2ePrep0001", attempts=1,
            started_at=NOW - timedelta(seconds=20)),
        *[
            Job(kind=JobKind.RECORD, state=JobState.MISSED, video_id=f"e2eMiss{i:04d}",
                miss_reason=MissReason.DVR_OFF, started_at=NOW - timedelta(days=3, hours=i),
                finished_at=NOW - timedelta(days=3, hours=i))
            for i in range(8)
        ],
        # Finished runs for the second page of the finished lists, one of them a year back.
        *[
            Job(kind=JobKind.ARCHIVE, state=JobState.SUCCEEDED, video_id="e2eOther001",
                attempts=1, started_at=NOW - timedelta(days=4, hours=i, minutes=5),
                finished_at=NOW - timedelta(days=4, hours=i))
            for i in range(11)
        ],
        Job(kind=JobKind.ARCHIVE, state=JobState.SUCCEEDED, video_id="e2eOther001",
            attempts=1, started_at=datetime(NOW.year - 1, 3, 4, 1, 0, 0, tzinfo=UTC),
            finished_at=datetime(NOW.year - 1, 3, 4, 1, 2, 3, tzinfo=UTC)),
    ]
    session.add_all(jobs)

    session.add(
        FormatWatch(
            video_id="e2eHeld0001",
            started_at=NOW - timedelta(days=2),
            checked_at=NOW - timedelta(hours=2),
            vod_duration=597.5,
            stored_duration=600.0,
            formats=[
                {"format_id": "398", "protocol": "https", "vcodec": "av01.0.08M.08",
                 "acodec": "none", "height": 1080, "fps": 30, "tbr": 1500.0},
                {"format_id": "248", "protocol": "https", "vcodec": "vp09.00.40.08",
                 "acodec": "none", "height": 1080, "fps": 30, "tbr": 2000.0},
                {"format_id": "251", "protocol": "https", "vcodec": "none",
                 "acodec": "opus", "abr": 130.0},
                {"format_id": "140", "protocol": "https", "vcodec": "none",
                 "acodec": "mp4a.40.2", "abr": 128.0},
            ],
        )
    )
    session.add_all(
        [
            EncodeJob(video_id="e2eOther001", state=EncodeState.QUEUED, profile="hq",
                      source_path="e2e/other.mkv", source_size=50_000_000),
            EncodeJob(video_id="e2eLive0001", state=EncodeState.FAILED, profile="hq",
                      source_path="e2e/live.mkv", source_size=50_000_000,
                      result_size=61_000_000, reason="result larger than its source",
                      log_tail="check: result 61000000 bytes over source 50000000",
                      finished_at=NOW - timedelta(hours=5)),
        ]
    )

    # A tracked channel whose name sorts first, though it is stored last.
    session.add(
        Channel(id=ALPHA, handle="@alphae2e", name="Alpha E2E",
                dir_name=channel_dir_name("Alpha E2E", ALPHA))
    )
    session.flush()
    session.add(
        Source(url=f"https://www.youtube.com/channel/{ALPHA}/videos", kind=SourceKind.TAB,
               channel_id=ALPHA, archiving=True, last_polled_at=NOW - timedelta(hours=3))
    )
    # Playlist sources of the main channel disagree on other_channels: a mixed checkbox.
    session.add(
        Source(url="https://www.youtube.com/playlist?list=PLe2eSmokeTwo", kind=SourceKind.PLAYLIST,
               title="E2E Playlist Two", channel_id=MAIN, archiving=True, other_channels=True,
               last_polled_at=NOW - timedelta(hours=1))
    )
    # A failing source of a tracked channel, and sources no poll has given a channel yet.
    session.add_all(
        [
            Source(url=f"https://www.youtube.com/channel/{MAIN}/shorts", kind=SourceKind.TAB,
                   channel_id=MAIN, archiving=True, last_polled_at=NOW - timedelta(minutes=40),
                   last_error="ERROR: [youtube:tab] shorts: HTTP Error 503: Service Unavailable"),
            Source(url=RULE_IDS["waiting_source_url"], kind=SourceKind.PLAYLIST, archiving=True),
            Source(url="https://www.youtube.com/playlist?list=PLe2eWaitFailed",
                   kind=SourceKind.PLAYLIST, archiving=True,
                   last_polled_at=NOW - timedelta(minutes=10),
                   last_error="ERROR: [youtube:tab] PLe2eWaitFailed: "
                   + "The playlist does not exist or is private, and yt-dlp gave up listing it. " * 3),
            Source(url="https://www.youtube.com/playlist?list=PLe2eWaitOff",
                   kind=SourceKind.PLAYLIST, enabled=False, archiving=True),
        ]
    )

    # main reads its account, spare's read failed and googlevideo refused it.
    session.add_all(
        [
            CookieProfile(name="main", seen_at=NOW, account_name="vivi kikirara",
                          account_handle="@vivikikirara", account_digest="0" * 64,
                          account_checked_at=NOW - timedelta(days=1)),
            CookieProfile(name="spare", seen_at=NOW, account_checked_at=NOW - timedelta(hours=6),
                          blocked_until=NOW + timedelta(hours=3), block_count=1),
        ]
    )
    session.flush()
    session.add_all(
        [
            Membership(channel_id=MAIN, profile="main", is_member=True,
                       checked_at=NOW - timedelta(hours=8), video_id="e2eMembr001"),
            Membership(channel_id=OTHER, profile="spare", is_member=False,
                       checked_at=NOW - timedelta(hours=9), video_id="e2eOther001"),
        ]
    )


def create(name: str, archive_root: Path, manifest: Path) -> None:
    dsn = test_dsn(name)
    engine = _admin_engine()
    with engine.connect() as c:
        c.execute(sa.text(f"CREATE DATABASE {name}"))
    engine.dispose()
    settings = Settings(database_url=dsn, archive_root=archive_root)
    migrate(settings)
    engine = sa.create_engine(settings.sqlalchemy_url)
    with Session(engine) as session, session.begin():
        result = seed(session, archive_root)
    engine.dispose()
    manifest.write_text(json.dumps(result))


def drop(name: str) -> None:
    test_dsn(name)
    engine = _admin_engine()
    with engine.connect() as c:
        c.execute(sa.text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
    engine.dispose()


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["create", name, archive, manifest]:
            create(name, Path(archive), Path(manifest))
        case ["drop", name]:
            drop(name)
        case _:
            raise SystemExit(__doc__)
