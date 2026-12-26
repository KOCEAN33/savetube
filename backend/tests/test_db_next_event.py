"""What /api/jobs says happens next to a job, held against what a real poll then does."""

from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from conftest import ADMIN_URL, _api, _poll, _profiles, _sql, _sql_rows

from savetube.db import make_engine, make_sessionmaker
from savetube.poll import due_sources

pytestmark = [
    pytest.mark.skipif(not ADMIN_URL, reason="SAVETUBE_TEST_DATABASE_URL unset"),
    pytest.mark.anyio,
]

UPLOADED = datetime(2026, 6, 1, 12, tzinfo=UTC)
MEMBERS_ONLY = (
    "ERROR: [youtube] v1: Join this channel to get access to members-only content"
    " like this video, and other exclusive perks."
)


def _entry(video_id="v1", **extra):
    return {"id": video_id, "title": "Song one", "timestamp": UPLOADED.timestamp(), **extra}


def _listing(*entries):
    return {"id": "UC1", "channel_id": "UC1", "channel": "A", "entries": list(entries)}


def _failures(count, *, tail="ERROR: x", newest="1 hour", video="v1", first_id=1):
    rows = ", ".join(
        f"({first_id + n}, 'archive', 'failed', '{video}', 1, $t${tail}$t$,"
        f" now() - interval '{newest}' - interval '{count - 1 - n} minutes')"
        for n in range(count)
    )
    return (
        "INSERT INTO job (id, kind, state, video_id, attempts, log_tail, finished_at) VALUES "
        + rows
    )


def _jobs(settings, **params):
    with _api(settings) as api:
        return {j["id"]: j for j in api.get("/api/jobs", params=params).json()}


async def _poll_due(settings, listing):
    """Poll every source the scheduler would, and return the videos it queued."""
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    async with sessionmaker() as session:
        due = await due_sources(session, datetime.now(UTC))
    for source_id in due:
        await _poll(sessionmaker, settings, source_id, listing)
    await engine.dispose()
    return [
        v
        for (v,) in _sql_rows(
            settings, "SELECT video_id FROM job WHERE state = 'queued' AND kind = 'archive'"
        )
    ]


async def _listed(settings, entry, *, kind="tab", video_type="videos"):
    """Channel UC1 whose source 1 listed the stored video v1 in a poll."""
    url = "https://www.youtube.com/channel/UC1/videos"
    if kind == "playlist":
        url = "https://www.youtube.com/playlist?list=PL1"
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES"
        " ('UC1', 'A', 'A [UC1]'), ('UC2', 'B', 'B [UC2]')",
        "INSERT INTO source (id, url, kind, channel_id, enabled, archiving, other_channels,"
        f" poll_interval_minutes) VALUES (1, '{url}', '{kind}', 'UC1', true, true, true, 60)",
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        f" ('v1', '{entry.get('channel_id', 'UC1')}', '{video_type}', 'Song one', 'complete')",
    )
    assert await _poll_due(settings, _listing(entry)) == []
    _sql(
        settings,
        "UPDATE video SET state = 'failed' WHERE id = 'v1'",
        "UPDATE source SET last_polled_at = NULL",
        # Above the ids the tests give their jobs, so a poll's own job collides with none.
        "SELECT setval('job_id_seq', 100)",
    )


MEMBER = (
    "INSERT INTO cookie_profile (name, seen_at) VALUES ('main', now())",
    "INSERT INTO membership (channel_id, profile, is_member, checked_at, video_id) VALUES"
    " ('UC1', 'main', true, now(), 'v1')",
)
PRIVATE = "ERROR: [youtube] v1: Private video"


@pytest.mark.parametrize(
    ("event", "failures", "change", "listed"),
    [
        ("next_poll", _failures(1), (), {}),
        ("next_poll", _failures(2, tail=PRIVATE), (), {}),
        ("later", _failures(3), (), {}),
        ("next_poll", _failures(3, newest="8 days"), (), {}),
        ("none", _failures(3, newest="8 days", tail=PRIVATE), (), {}),
        ("none", _failures(1), ("UPDATE source SET enabled = false",), {}),
        ("none", _failures(1), ("UPDATE source SET archiving = false",), {}),
        (
            "none",
            _failures(1),
            (
                "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes,"
                " last_polled_at) VALUES"
                " (2, 'https://www.youtube.com/channel/UC1/playlists', 'playlists', 'UC1', false,"
                " 60, now())",
                "UPDATE source SET parent_id = 2 WHERE id = 1",
            ),
            {},
        ),
        ("none", _failures(1), ("UPDATE source SET exclude_words = '{song}'",), {}),
        ("none", _failures(1), ("UPDATE channel SET include_words = '{talk}'",), {}),
        ("none", _failures(1), ("UPDATE global_words SET exclude_words = '{song}'",), {}),
        (
            "next_poll",
            _failures(1),
            ("UPDATE channel SET include_words = '{talk}', keep_all = true",),
            {},
        ),
        ("none", _failures(1), ("UPDATE channel SET date_after = '2026-06-02'",), {}),
        ("next_poll", _failures(1), ("UPDATE channel SET date_after = '2026-06-01'",), {}),
        (
            "none",
            _failures(1),
            ("UPDATE source SET other_channels = false",),
            {"kind": "playlist", "entry": {"channel_id": "UC2"}},
        ),
        (
            "needs_member",
            _failures(1, tail=MEMBERS_ONLY),
            (),
            {"video_type": "members", "entry": {"availability": "subscriber_only"}},
        ),
        (
            "next_poll",
            _failures(1, tail=MEMBERS_ONLY),
            MEMBER,
            {"video_type": "members", "entry": {"availability": "subscriber_only"}},
        ),
    ],
    ids=[
        "first_failure",
        "permanent_text_before_the_third",
        "third_failure",
        "third_failure_a_week_ago",
        "permanent_a_week_ago",
        "disabled",
        "archiving_off",
        "disabled_parent",
        "source_words",
        "channel_words",
        "global_words",
        "keep_all",
        "before_the_date_cutoff",
        "on_the_date_cutoff",
        "other_channel",
        "members_only",
        "members_only_with_a_member",
    ],
)
async def test_a_failed_job_names_what_the_next_poll_does(
    settings, event, failures, change, listed
):
    entry = _entry(**listed.pop("entry", {}))
    await _listed(settings, entry, **listed)
    _sql(settings, failures, *change)
    if change is MEMBER:
        settings = _profiles(settings, "main")

    newest = max(_jobs(settings).values(), key=lambda j: j["id"])
    queued = await _poll_due(settings, _listing(entry))
    after = _jobs(settings)[newest["id"]]

    assert newest["next"]["event"] == event
    assert queued == (["v1"] if event == "next_poll" else [])
    # The poll's own job took the failure over, or the poll changed nothing.
    assert after["next"] == (None if queued else newest["next"])


async def _poll_again(settings, listing):
    """Poll once more, as when the source is due again."""
    _sql(settings, "UPDATE source SET last_polled_at = NULL")
    return await _poll_due(settings, listing)


def _home(settings):
    with _api(settings) as api:
        return [
            (e["cause"], [i["key"] for i in e["items"]]) for e in api.get("/api/attention").json()
        ]


MISSED = (
    "INSERT INTO job (id, kind, state, video_id, attempts, miss_reason, finished_at) VALUES"
    " (1, 'record', 'missed', 'v1', 1, 'recorder_failed', now())"
)


@pytest.mark.parametrize(
    ("video_type", "job"), [("videos", _failures(1)), ("lives", MISSED)], ids=["videos", "lives"]
)
async def test_a_stored_video_the_source_now_lists_as_members_only_needs_a_member(
    settings, video_type, job
):
    await _listed(settings, _entry(), video_type=video_type)
    _sql(settings, job)
    listing = _listing(_entry(availability="subscriber_only"))

    # The first poll records the change, the second one acts on what the first recorded.
    answers = []
    for _ in range(2):
        assert await _poll_again(settings, listing) == []
        answers.append(_jobs(settings)[1])

    assert [(j["next"], j["retry_now"]) for j in answers] == [
        ({"event": "needs_member", "at": None}, False)
    ] * 2
    assert _home(settings) == [("needs_member", ["1"])]


async def test_an_empty_listing_retries_nothing_until_the_video_is_listed_again(settings):
    await _listed(settings, _entry())
    _sql(settings, _failures(1))

    answers = []
    for _ in range(2):
        assert await _poll_again(settings, _listing()) == []
        answers.append(_jobs(settings)[1]["next"])

    assert answers == [{"event": "none", "at": None}] * 2
    # The preview keeps the last titles.
    assert _sql_rows(settings, "SELECT video_id FROM listing_entry") == [("v1",)]
    assert await _poll_again(settings, _listing(_entry())) == ["v1"]


@pytest.mark.parametrize("live_status", ["post_live", "is_upcoming"])
async def test_an_unfinished_live_is_left_to_a_poll_after_it_ends(settings, live_status):
    await _listed(settings, _entry(), video_type="lives")
    _sql(settings, _failures(1))
    listing = _listing(_entry(live_status=live_status))

    answers = []
    for _ in range(2):
        assert await _poll_again(settings, listing) == []
        answers.append(_jobs(settings)[1])

    assert [(j["next"], j["retry_now"]) for j in answers] == [
        ({"event": "later", "at": None}, False)
    ] * 2
    assert _home(settings) == []
    assert await _poll_again(settings, _listing(_entry(live_status="was_live"))) == ["v1"]


async def _fail_poll(settings, error, wait=timedelta(hours=1)):
    """A due poll of source 1 that fails. Then `wait` passes, by default its interval."""
    from yt_dlp.utils import DownloadError

    from savetube.poll import poll_source

    def lister(url, cookiefile):
        raise DownloadError(error)

    engine = make_engine(settings.sqlalchemy_url)
    await poll_source(
        make_sessionmaker(engine), 1, settings, lister=lister, cancel=None, prober=None
    )
    await engine.dispose()
    _sql(
        settings,
        f"UPDATE source SET last_polled_at = last_polled_at - interval '{wait.total_seconds()} s',"
        f" failing_since = failing_since - interval '{wait.total_seconds()} s'",
    )


@pytest.mark.parametrize(
    ("error", "short_on_home"),
    [
        ("ERROR: [youtube:tab] @a: The read operation timed out", False),
        ("ERROR: [youtube:tab] @a: Sign in to confirm you're not a bot", False),
        ("ERROR: [youtube:tab] @a: This channel does not exist", True),
    ],
    ids=["network", "youtube_block", "other"],
)
async def test_a_source_that_keeps_failing_retries_nothing_and_is_on_home(
    settings, error, short_on_home
):
    await _listed(settings, _entry())
    _sql(settings, _failures(1))

    # Three failed polls span two intervals, the fourth makes it three.
    for _ in range(3):
        await _fail_poll(settings, error)
    short = (_jobs(settings)[1]["next"]["event"], ("source_failing", ["1"]) in _home(settings))
    await _fail_poll(settings, error)
    long = (_jobs(settings)[1]["next"]["event"], ("source_failing", ["1"]) in _home(settings))
    queued = await _poll_again(settings, _listing(_entry()))

    assert short == ("next_poll", short_on_home)
    assert long == ("none", True)
    # The first poll that works again retries the video and ends the failure.
    assert queued == ["v1"]
    assert _home(settings) == []
    assert _sql_rows(settings, "SELECT failing_since FROM source") == [(None,)]


MINUTE, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)


@pytest.mark.parametrize(
    ("interval", "waits", "on_home"),
    [
        (10 * MINUTE, [10 * MINUTE] * 3, [False, False, False, True]),
        (10 * MINUTE, [10 * MINUTE, 19 * MINUTE, 10 * MINUTE], [False, False, False, True]),
        (10 * MINUTE, [25 * MINUTE, 25 * MINUTE], [False, False, True]),
        (10 * MINUTE, [70 * MINUTE, 10 * MINUTE], [False, False, False]),
        (HOUR, [HOUR, 110 * MINUTE, 110 * MINUTE], [False, False, False, True]),
        (6 * HOUR, [6 * HOUR] * 3, [False, False, False, True]),
        (12 * HOUR, [12 * HOUR] * 2, [False, False, True]),
        (DAY, [DAY], [False, True]),
        (7 * DAY, [7 * DAY], [False, True]),
        (7 * DAY, [13 * DAY, 13 * DAY], [False, True, True]),
        (HOUR, [5 * HOUR, HOUR, HOUR, HOUR], [False, False, False, False, True]),
        (HOUR, [HOUR, HOUR, HOUR, 5 * HOUR], [False, False, False, True, False]),
        (7 * DAY, [15 * DAY, 7 * DAY], [False, False, True]),
    ],
    ids=[
        "10_minutes",
        "10_minutes_late",
        "10_minutes_in_slow_rounds",
        "10_minutes_gap",
        "1_hour_late_twice",
        "6_hours",
        "12_hours",
        "1_day",
        "7_days",
        "7_days_late_twice",
        "gap_after_the_first",
        "gap_once_listed",
        "7_days_gap",
    ],
)
async def test_a_source_is_on_home_once_its_polls_failed_for_three_intervals_or_a_day(
    settings, interval, waits, on_home
):
    await _listed(settings, _entry())
    _sql(settings, f"UPDATE source SET poll_interval_minutes = {interval // MINUTE}")

    answers = []
    for wait in [*waits, interval]:
        await _fail_poll(settings, "ERROR: [youtube:tab] @a: The read operation timed out", wait)
        answers.append(_home(settings) == [("source_failing", ["1"])])

    assert answers == on_home


@pytest.mark.parametrize(
    ("others", "enabled", "on_home"),
    [(0, True, [False, False]), (23, True, [False, True]), (23, False, [False, False])],
    ids=["alone", "many_sources", "many_disabled_sources"],
)
async def test_a_round_that_many_sources_stretch_past_an_hour_is_no_gap(
    settings, others, enabled, on_home
):
    await _listed(settings, _entry())
    _sql(
        settings,
        "UPDATE source SET poll_interval_minutes = 10",
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes)"
        f" SELECT 100 + n, 'https://a/' || n, 'tab', 'UC1', {enabled}, 10"
        f" FROM generate_series(1, {others}) n",
    )

    answers = []
    for _ in on_home:
        await _fail_poll(
            settings, "ERROR: [youtube:tab] @a: The read operation timed out", 65 * MINUTE
        )
        answers.append(_home(settings) == [("source_failing", ["1"])])

    assert answers == on_home


async def test_a_failure_no_source_lists_anymore_is_retried_by_nothing(settings):
    await _listed(settings, _entry())
    _sql(settings, _failures(1))
    listing = _listing(_entry("v2"))
    _sql(
        settings,
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        " ('v2', 'UC1', 'videos', 't', 'complete')",
    )
    assert await _poll_due(settings, listing) == []

    assert _jobs(settings)[1]["next"] == {"event": "none", "at": None}


async def test_the_third_failure_names_the_day_polls_try_again(settings):
    await _listed(settings, _entry())
    _sql(settings, _failures(3))

    job = _jobs(settings)[3]

    # The wait after the third failure is a week.
    assert datetime.fromisoformat(job["next"]["at"]) - datetime.fromisoformat(
        job["finished_at"]
    ) == timedelta(days=7)
    assert job["next"]["event"] == "later"


async def test_retry_now_shows_only_where_a_retry_helps_and_none_comes_soon(settings):
    await _listed(settings, _entry())
    _sql(
        settings,
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        " ('late', 'UC1', 'videos', 'Song', 'failed'), ('off', 'UC1', 'videos', 'Song', 'failed'),"
        " ('memb', 'UC1', 'members', 'Song', 'failed'), ('gone', 'UC1', 'videos', 'Song', 'gone')",
        "INSERT INTO video_source (video_id, source_id) VALUES ('late', 1)",
        "INSERT INTO listing_entry (source_id, video_id, channel_id, title) VALUES"
        " (1, 'late', 'UC1', 'Song')",
        _failures(1),
        _failures(3, video="late", first_id=2),
        _failures(1, video="off", first_id=5),
        _failures(1, video="memb", first_id=6, tail=MEMBERS_ONLY),
        _failures(1, video="gone", first_id=7, tail="ERROR: This video has been removed"),
    )

    jobs = _jobs(settings)

    assert {i: (jobs[i]["next"]["event"], jobs[i]["retry_now"]) for i in (1, 4, 5, 6, 7)} == {
        1: ("next_poll", False),
        4: ("later", True),
        5: ("none", True),
        6: ("needs_member", False),
        7: ("none", False),
    }


def _rows(settings, *extra, video_type="videos", video_state="pending"):
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES ('UC1', 'A', 'A [UC1]')",
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        f" ('v1', 'UC1', '{video_type}', 't', '{video_state}')",
        "SELECT setval('job_id_seq', 100)",
        *extra,
    )


def _job(job_id, kind, state, *, finished="now()"):
    return (
        "INSERT INTO job (id, kind, state, video_id, attempts, format_id, finished_at) VALUES"
        f" ({job_id}, '{kind}', '{state}', 'v1', 1, '251', {finished})"
    )


@pytest.mark.parametrize("state", ["queued", "running"])
def test_an_interrupted_run_resumes_while_its_job_waits_or_runs(settings, state):
    _rows(
        settings,
        _job(1, "archive", state, finished="NULL"),
        _job(2, "archive", "interrupted"),
    )

    jobs = _jobs(settings)

    assert jobs[2]["next"] == {"event": "resumes", "at": None}
    assert jobs[1]["next"] is None


def test_an_interrupted_run_whose_job_was_cancelled_does_not_resume(settings):
    _rows(settings, _job(1, "archive", "cancelled"), _job(2, "archive", "interrupted"))

    jobs = _jobs(settings)

    assert jobs[2]["next"] == {"event": "none", "at": None}
    assert jobs[1]["next"] is None


def test_an_interrupted_members_only_run_waits_for_a_member_profile(settings):
    _rows(
        settings,
        _job(1, "archive", "queued", finished="NULL"),
        _job(2, "archive", "interrupted"),
        video_type="members",
    )

    assert _jobs(settings)[2]["next"]["event"] == "needs_member"
    with _api(settings) as api:
        [entry] = api.get("/api/attention").json()
    assert (entry["cause"], [i["key"] for i in entry["items"]]) == ("needs_member", ["2"])


@pytest.mark.parametrize(
    ("kind", "later"), [("archive", "queued"), ("archive", "succeeded"), ("archive", "failed")]
)
def test_a_failure_a_later_job_took_over_has_no_next_event(settings, kind, later):
    _rows(
        settings,
        _job(1, kind, "failed", finished="now() - interval '1 hour'"),
        _job(2, kind, later, finished="NULL" if later == "queued" else "now()"),
        video_state="complete" if later == "succeeded" else "failed",
    )

    assert _jobs(settings)[1]["next"] is None


async def test_a_missed_recording_whose_vod_a_source_lists_is_left_to_the_next_poll(settings):
    entry = _entry(live_status="was_live")
    await _listed(settings, entry, video_type="lives")
    _sql(
        settings,
        "INSERT INTO job (id, kind, state, video_id, attempts, miss_reason, finished_at) VALUES"
        " (1, 'record', 'missed', 'v1', 1, 'recorder_failed', now())",
    )

    job = _jobs(settings)[1]
    queued = await _poll_due(settings, _listing(entry))

    assert (job["next"]["event"], job["retry_now"]) == ("next_poll", False)
    assert queued == ["v1"]


OPUS = '[{"format_id": "251", "protocol": "https", "vcodec": "none", "acodec": "opus", "abr": 130}]'
AAC = '{"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128}'


@pytest.mark.parametrize(
    ("aired", "manual", "vod", "event"),
    [
        ("1 day", "false", 60, "next_poll"),
        ("1 day", "true", 60, "none"),
        # Too long a difference holds the replace for a pick.
        ("1 day", "false", 90, "none"),
        ("8 days", "false", 60, "none"),
        # The next probe would come after the watch's seventh day.
        ("6 days 22 hours", "false", 60, "none"),
    ],
    ids=["open_watch", "picked_by_hand", "held", "ended_watch", "last_probe_done"],
)
async def test_a_failed_replace_is_queued_again_only_by_an_open_automatic_watch(
    settings, aired, manual, vod, event
):
    from savetube.integrity import Tools
    from savetube.watch import watch_formats

    _rows(
        settings,
        f"UPDATE video SET info = '{AAC}', live_status = 'was_live' WHERE id = 'v1'",
        "INSERT INTO format_watch (video_id, started_at, checked_at, formats, vod_duration,"
        f" stored_duration, manual) VALUES ('v1', now() - interval '{aired}', now(), '{OPUS}',"
        f" {vod}, 60, {manual})",
        _job(1, "replace", "failed"),
        video_state="complete",
        video_type="lives",
    )

    job = _jobs(settings)[1]

    # The next probe, six hours on, finds the same formats.
    engine = make_engine(settings.sqlalchemy_url)
    import asyncio
    import json

    await watch_formats(
        make_sessionmaker(engine),
        settings,
        probe=lambda video_id, cookiefile: {"formats": json.loads(OPUS), "duration": vod},
        tools=Tools(),
        lock=asyncio.Lock(),
        now=datetime.now(UTC) + timedelta(hours=6, minutes=1),
    )
    await engine.dispose()
    queued = _sql_rows(settings, "SELECT id FROM job WHERE state = 'queued'")

    assert (job["next"]["event"], job["retry_now"]) == (event, event == "none")
    assert bool(queued) == (event == "next_poll")


def test_a_page_of_jobs_costs_the_same_queries_as_one_job(settings):
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) SELECT 'UC' || n, 'A', 'A' || n"
        " FROM generate_series(1, 30) n",
        "INSERT INTO source (id, url, kind, channel_id, enabled, archiving, poll_interval_minutes)"
        " SELECT n, 'https://a/' || n, 'tab', 'UC' || n, true, true, 60"
        " FROM generate_series(1, 30) n",
        "INSERT INTO video (id, channel_id, type, title, state)"
        " SELECT 'v' || n, 'UC' || n, 'videos', 't', 'failed' FROM generate_series(1, 30) n",
        "INSERT INTO video_source (video_id, source_id)"
        " SELECT 'v' || n, n FROM generate_series(1, 30) n",
        "INSERT INTO listing_entry (source_id, video_id, channel_id, title)"
        " SELECT n, 'v' || n, 'UC' || n, 't' FROM generate_series(1, 30) n",
        "INSERT INTO job (id, kind, state, video_id, attempts, finished_at)"
        " SELECT n, 'archive', 'failed', 'v' || n, 1, now() FROM generate_series(1, 30) n",
    )
    statements = []

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    sa.event.listen(sa.engine.Engine, "before_cursor_execute", count)
    try:
        with _api(settings) as api:
            costs = []
            for limit in (1, 30):
                statements.clear()
                jobs = api.get("/api/jobs", params={"limit": limit}).json()
                assert [j["next"]["event"] for j in jobs] == ["next_poll"] * limit
                costs.append(len(statements))
    finally:
        sa.event.remove(sa.engine.Engine, "before_cursor_execute", count)

    assert costs[0] == costs[1]
