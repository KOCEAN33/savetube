"""The Needs attention card's API."""

import pytest
from conftest import ADMIN_URL, _api, _poll, _poll_outcome, _sql

from savetube.db import make_engine, make_sessionmaker

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="SAVETUBE_TEST_DATABASE_URL unset")


def _videos(settings, *states):
    """Channel UC1 with videos v1, v2, ... in the given states."""
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES ('UC1', 'A', 'A [UC1]')",
        *(
            "INSERT INTO video (id, channel_id, type, title, state) VALUES"
            f" ('v{n}', 'UC1', 'videos', 't{n}', '{state}')"
            for n, state in enumerate(states, 1)
        ),
    )


def _job(settings, job_id, kind, state, video, finished, **extra):
    cols = ", ".join(["id", "kind", "state", "video_id", "attempts", "finished_at", *extra])
    vals = ", ".join(
        [str(job_id), f"'{kind}'", f"'{state}'", f"'{video}'", "1", f"'{finished}'"]
        + [f"'{v}'" for v in extra.values()]
    )
    _sql(settings, f"INSERT INTO job ({cols}) VALUES ({vals})")


def _listed(api):
    return [(i["kind"], i["key"]) for e in api.get("/api/attention").json() for i in e["items"]]


def _entries(api):
    """Each entry's cause, detail and item keys."""
    return [
        (e["cause"], e["detail"], [i["key"] for i in e["items"]])
        for e in api.get("/api/attention").json()
    ]


def test_an_unresolved_archive_failure_is_listed_and_a_fixed_one_is_not(settings):
    _videos(settings, "failed", "complete")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 2, "archive", "failed", "v2", "2026-11-01T00:00:00Z")
    _job(settings, 3, "archive", "succeeded", "v2", "2026-11-02T00:00:00Z")

    with _api(settings) as api:
        assert _listed(api) == [("archive_failed", "1")]


def test_a_missed_recording_is_listed_until_its_vod_is_stored(settings):
    _videos(settings, "pending", "complete")
    _job(settings, 1, "record", "missed", "v1", "2026-11-01T00:00:00Z", miss_reason="dvr_off")
    _job(settings, 2, "record", "failed", "v2", "2026-11-01T00:00:00Z")

    with _api(settings) as api:
        body = api.get("/api/attention").json()

    assert [(e["cause"], e["items"][0]["key"], e["detail"]) for e in body] == [
        ("record_failed", "1", "dvr off")
    ]


def test_only_a_video_whose_latest_replace_failed_is_listed(settings):
    _videos(settings, "complete", "complete")
    _job(settings, 1, "replace", "failed", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 2, "replace", "failed", "v2", "2026-11-01T00:00:00Z")
    _job(settings, 3, "replace", "succeeded", "v2", "2026-11-02T00:00:00Z")

    with _api(settings) as api:
        assert _listed(api) == [("replace_failed", "1")]


def test_a_replace_that_failed_after_an_interrupted_run_is_listed(settings):
    _videos(settings, "complete")
    # Job 1 ran once until a network error, which left row 2, then failed.
    _job(settings, 2, "replace", "interrupted", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 1, "replace", "failed", "v1", "2026-11-01T01:00:00Z")

    with _api(settings) as api:
        assert _listed(api) == [("replace_failed", "1")]


def test_only_a_video_whose_latest_encode_failed_is_listed(settings):
    _videos(settings, "complete", "complete")
    _sql(
        settings,
        "INSERT INTO encode_job (id, video_id, state, profile, source_path, source_size,"
        " reason, finished_at) VALUES"
        " (1, 'v1', 'failed', 'p', 'a.mkv', 1, 'ffmpeg exited 1', '2026-11-01T00:00:00Z'),"
        " (2, 'v2', 'failed', 'p', 'b.mkv', 1, 'x', '2026-11-01T00:00:00Z'),"
        " (3, 'v2', 'succeeded', 'p', 'b.mkv', 1, NULL, '2026-11-02T00:00:00Z')",
    )

    with _api(settings) as api:
        body = api.get("/api/attention").json()

    assert [(e["cause"], e["items"][0]["key"], e["detail"]) for e in body] == [
        ("encode_failed", "1", "ffmpeg exited 1")
    ]


def test_a_failing_source_with_a_channel_is_listed(settings):
    _videos(settings)
    _sql(
        settings,
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes,"
        " last_error, last_polled_at) VALUES"
        " (1, 'https://a/1', 'tab', 'UC1', true, 60, 'HTTPError: 500', now()),"
        " (2, 'https://a/2', 'tab', 'UC1', false, 60, 'HTTPError: 500', now()),"
        " (3, 'https://a/3', 'tab', NULL, true, 60, 'HTTPError: 500', now()),"
        " (4, 'https://a/4', 'tab', 'UC1', true, 60, NULL, now())",
    )

    with _api(settings) as api:
        body = api.get("/api/attention").json()

    [entry] = body
    [item] = entry["items"]
    assert (entry["cause"], entry["dismissable"]) == ("source_failing", False)
    assert (item["key"], item["channel_id"]) == ("1", "UC1")


def test_a_failing_playlist_of_a_disabled_playlists_source_is_not_listed(settings):
    _videos(settings)
    _sql(
        settings,
        "INSERT INTO source (id, url, kind, channel_id, parent_id, enabled,"
        " poll_interval_minutes, last_error) VALUES"
        " (1, 'https://a/1', 'playlists', 'UC1', NULL, false, 60, NULL),"
        " (2, 'https://a/2', 'playlist', 'UC1', 1, true, 60, 'HTTPError: 500')",
    )

    with _api(settings) as api:
        off = _listed(api)
        _sql(settings, "UPDATE source SET enabled = true WHERE id = 1")
        on = _listed(api)

    assert off == []
    assert on == [("source_failing", "2")]


def test_a_cookie_profile_whose_account_read_failed_is_listed(settings):
    _sql(
        settings,
        "INSERT INTO cookie_profile (name, seen_at, account_digest, account_checked_at) VALUES"
        " ('out', now(), NULL, now()), ('ok', now(), 'abc', now()), ('new', now(), NULL, NULL)",
    )

    with _api(settings) as api:
        assert _listed(api) == [("cookie_signed_out", "out")]


def test_entries_and_their_items_list_newest_first(settings):
    _videos(settings, "failed", "failed", "failed")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z", log_tail="ERROR: x")
    _job(settings, 2, "archive", "failed", "v2", "2026-11-02T00:00:00Z", log_tail="ERROR: y")
    _job(settings, 3, "archive", "failed", "v3", "2026-11-03T00:00:00Z", log_tail="ERROR: x")

    with _api(settings) as api:
        assert _entries(api) == [
            ("archive_failed", "x", ["3", "1"]),
            ("archive_failed", "y", ["2"]),
        ]


JOIN = "ERROR: [youtube] v: Join this channel to get access to members-only content like this"


def _members_only(settings, *numbers):
    """A failed archive of a members-only video of its own channel per number."""
    for n in numbers:
        _sql(
            settings,
            f"INSERT INTO channel (id, name, dir_name) VALUES ('UCm{n}', 'M{n}', 'M{n}')",
            "INSERT INTO video (id, channel_id, type, title, state) VALUES"
            f" ('m{n}', 'UCm{n}', 'members', 'members {n}', 'failed')",
        )
        _job(settings, n, "archive", "failed", f"m{n}", f"2026-11-0{n}T00:00:00Z", log_tail=JOIN)


def test_members_only_failures_without_a_member_cookie_are_one_entry(settings):
    _members_only(settings, 1, 2, 3, 4)

    with _api(settings) as api:
        [entry] = api.get("/api/attention").json()

    assert (entry["cause"], entry["detail"], entry["dismissable"]) == ("needs_member", None, True)
    assert [(i["kind"], i["key"], i["title"], i["channel_name"]) for i in entry["items"]] == [
        ("archive_failed", "4", "members 4", "M4"),
        ("archive_failed", "3", "members 3", "M3"),
        ("archive_failed", "2", "members 2", "M2"),
        ("archive_failed", "1", "members 1", "M1"),
    ]


def test_dismissing_an_entry_covers_its_failures_and_not_a_later_one(settings):
    _members_only(settings, 1, 2)

    with _api(settings) as api:
        [entry] = api.get("/api/attention").json()
        items = [{"kind": i["kind"], "key": i["key"]} for i in entry["items"]]
        r = api.post("/api/attention/dismiss", json={"items": items})
        after = _entries(api)
        unresolved = api.get("/api/jobs", params={"unresolved": True}).json()
        _members_only(settings, 3)
        later = _entries(api)

    assert r.status_code == 204
    assert (after, unresolved) == ([], [])
    assert later == [("needs_member", None, ["3"])]


def test_a_failure_a_poll_retries_stays_on_downloads_where_it_is_dismissable(settings):
    _videos(settings, "failed", "failed", "failed")
    _sql(
        settings,
        "INSERT INTO source (id, url, kind, channel_id, enabled, archiving, poll_interval_minutes)"
        " VALUES (1, 'https://a/1', 'tab', 'UC1', true, true, 60)",
        "INSERT INTO video_source (video_id, source_id) VALUES ('v1', 1), ('v2', 1)",
        "INSERT INTO listing_entry (source_id, video_id, channel_id, title) VALUES"
        " (1, 'v1', 'UC1', 't1'), (1, 'v2', 'UC1', 't2')",
        # v2 failed three times just now, so polls wait a week. No source lists v3.
        "INSERT INTO job (id, kind, state, video_id, attempts, finished_at) VALUES"
        " (1, 'archive', 'failed', 'v1', 1, now()), (2, 'archive', 'failed', 'v2', 1, now()),"
        " (3, 'archive', 'failed', 'v2', 1, now()), (4, 'archive', 'failed', 'v2', 1, now()),"
        " (5, 'archive', 'failed', 'v3', 1, now())",
    )

    with _api(settings) as api:
        home = _listed(api)
        jobs = {j["id"]: j for j in api.get("/api/jobs").json()}

    assert home == [("archive_failed", "5")]
    assert [(jobs[i]["next"]["event"], jobs[i]["dismissable"]) for i in (1, 4)] == [
        ("next_poll", True),
        ("later", True),
    ]


def test_an_interrupted_run_that_resumes_is_not_listed(settings):
    _videos(settings, "pending")
    _sql(
        settings,
        "INSERT INTO job (id, kind, state, video_id, attempts, finished_at) VALUES"
        " (1, 'archive', 'queued', 'v1', 0, NULL), (2, 'archive', 'interrupted', 'v1', 1, now())",
    )

    with _api(settings) as api:
        assert _listed(api) == []


def test_a_source_whose_poll_lost_the_connection_or_met_a_block_is_not_listed(settings):
    _videos(settings)
    _sql(
        settings,
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes,"
        " last_error) VALUES"
        " (1, 'https://a/1', 'tab', 'UC1', true, 60, 'DownloadError: The read timed out'),"
        " (2, 'https://a/2', 'tab', 'UC1', true, 60, 'DownloadError: HTTP Error 429'),"
        " (3, 'https://a/3', 'tab', 'UC1', true, 60, 'DownloadError: This channel does not exist')",
    )

    with _api(settings) as api:
        assert _listed(api) == [("source_failing", "3")]


def test_a_dismissed_failure_stays_hidden_and_a_new_one_shows(settings):
    _videos(settings, "failed")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")

    with _api(settings) as api:
        r = api.post(
            "/api/attention/dismiss", json={"items": [{"kind": "archive_failed", "key": "1"}]}
        )
        hidden = _listed(api)
        _job(settings, 2, "archive", "failed", "v1", "2026-11-02T00:00:00Z")
        later = _listed(api)

    assert r.status_code == 204
    assert hidden == []
    assert later == [("archive_failed", "2")]


def test_restoring_a_dismissed_failure_lists_it_again_and_no_other(settings):
    _videos(settings, "failed", "failed")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 2, "archive", "failed", "v2", "2026-11-02T00:00:00Z")

    with _api(settings) as api:
        _dismiss(api, "archive_failed", "1")
        _dismiss(api, "archive_failed", "2")
        r = api.post(
            "/api/attention/restore", json={"items": [{"kind": "archive_failed", "key": "1"}]}
        )
        listed = _listed(api)

    assert r.status_code == 204
    assert listed == [("archive_failed", "1")]


def test_a_source_failure_cannot_be_dismissed(settings):
    with _api(settings) as api:
        r = api.post(
            "/api/attention/dismiss", json={"items": [{"kind": "source_failing", "key": "1"}]}
        )

    assert r.status_code == 422


def _dismiss(api, kind, key):
    r = api.post("/api/attention/dismiss", json={"items": [{"kind": kind, "key": key}]})
    assert r.status_code == 204


def test_a_dismissed_archive_failure_leaves_the_unresolved_job_list(settings):
    _videos(settings, "failed", "failed")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 2, "archive", "failed", "v2", "2026-11-02T00:00:00Z")

    def flags(jobs):
        return {j["id"]: (j["dismissable"], j["dismissed"]) for j in jobs}

    with _api(settings) as api:
        before = flags(api.get("/api/jobs", params={"unresolved": True}).json())
        _dismiss(api, "archive_failed", "1")
        unresolved = [j["id"] for j in api.get("/api/jobs", params={"unresolved": True}).json()]
        every = flags(api.get("/api/jobs").json())

    assert before == {1: (True, False), 2: (True, False)}
    assert unresolved == [2]
    assert every == {1: (False, True), 2: (True, False)}


def test_a_failure_a_later_run_fixed_offers_no_dismiss(settings):
    _videos(settings, "complete")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 2, "archive", "succeeded", "v1", "2026-11-02T00:00:00Z")

    with _api(settings) as api:
        jobs = {j["id"]: j["dismissable"] for j in api.get("/api/jobs").json()}

    assert jobs == {1: False, 2: False}


def test_a_dismissed_encode_failure_moves_to_finished_and_leaves_the_failed_count(settings):
    _videos(settings, "complete", "complete")
    _sql(
        settings,
        "INSERT INTO encode_job (id, video_id, state, profile, source_path, source_size,"
        " reason, finished_at) VALUES"
        " (1, 'v1', 'failed', 'p', 'a.mkv', 1, 'larger', '2026-11-01T00:00:00Z'),"
        " (2, 'v2', 'failed', 'p', 'b.mkv', 1, 'x', '2026-11-01T00:00:00Z')",
    )

    def shape(body):
        return (
            [(j["id"], j["dismissed"]) for j in body["waiting"]["items"]],
            body["waiting"]["total"],
            [(j["id"], j["dismissed"]) for j in body["finished"]["items"]],
            body["finished"]["total"],
            body["summary"]["failed"],
        )

    with _api(settings) as api:
        before = shape(api.get("/api/encode").json())
        _dismiss(api, "encode_failed", "1")
        after = shape(api.get("/api/encode").json())

    assert before == ([(1, False), (2, False)], 2, [], 0, 2)
    assert after == ([(2, False)], 1, [(1, True)], 1, 1)


def test_the_job_list_filters_by_video(settings):
    _videos(settings, "failed", "failed")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 2, "archive", "failed", "v2", "2026-11-02T00:00:00Z")

    with _api(settings) as api:
        r = api.get("/api/jobs", params={"video_id": "v2"})

    assert [j["id"] for j in r.json()] == [2]
    assert r.headers["X-Total-Count"] == "1"


def test_a_failed_encode_of_a_deleted_video_waits_on_no_page(settings):
    _videos(settings, "deleted")
    _sql(
        settings,
        "INSERT INTO encode_job (id, video_id, state, profile, source_path, source_size,"
        " reason, finished_at) VALUES"
        " (1, 'v1', 'failed', 'p', 'a.mkv', 1, 'x', '2026-11-01T00:00:00Z')",
    )

    with _api(settings) as api:
        encode = api.get("/api/encode").json()
        listed = _listed(api)

    assert listed == []
    assert encode["waiting"]["total"] == 0
    assert encode["summary"]["failed"] == 0
    assert [j["id"] for j in encode["finished"]["items"]] == [1]


def test_a_job_names_the_kind_its_dismissal_takes(settings):
    _videos(settings, "failed", "pending")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 2, "record", "missed", "v2", "2026-11-02T00:00:00Z", miss_reason="dvr_off")

    with _api(settings) as api:
        kinds = {j["id"]: j["dismiss_kind"] for j in api.get("/api/jobs").json()}
        for job_id, kind in kinds.items():
            _dismiss(api, kind, str(job_id))
        left = _listed(api)

    assert kinds == {1: "archive_failed", 2: "record_failed"}
    assert left == []


def test_a_video_whose_archive_failed_twice_is_listed_once_by_its_newer_job(settings):
    _videos(settings, "failed")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 2, "archive", "failed", "v1", "2026-11-02T00:00:00Z")

    with _api(settings) as api:
        listed = _listed(api)
        failed = api.get("/api/jobs", params={"unresolved": True, "state": "failed"}).json()

    assert listed == [("archive_failed", "2")]
    assert [j["id"] for j in failed] == [2]


@pytest.mark.parametrize("later", ["queued", "running"])
def test_an_archive_failure_a_later_job_is_working_on_is_not_listed(settings, later):
    _videos(settings, "pending")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")
    _sql(
        settings,
        "INSERT INTO job (id, kind, state, video_id, attempts) VALUES"
        f" (2, 'archive', '{later}', 'v1', 0)",
    )

    with _api(settings) as api:
        assert [i for i in _listed(api) if i[0] == "archive_failed"] == []


def test_videos_youtube_removed_before_they_were_stored_are_one_dismissable_entry(settings):
    _videos(settings, "gone", "gone", "gone")
    _sql(settings, "UPDATE video SET completed_at = now() WHERE id = 'v3'")
    _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z", log_tail="ERROR: x")
    _job(settings, 2, "archive", "failed", "v1", "2026-11-02T00:00:00Z", log_tail="Private video")
    _job(settings, 3, "archive", "failed", "v2", "2026-11-03T00:00:00Z", log_tail="was removed")
    # Stored once, so nothing was lost.
    _job(settings, 4, "archive", "failed", "v3", "2026-11-04T00:00:00Z")

    with _api(settings) as api:
        [entry] = api.get("/api/attention").json()
        unresolved = api.get("/api/jobs", params={"unresolved": True}).json()
        for item in entry["items"]:
            _dismiss(api, item["kind"], item["key"])
        after = _listed(api)

    assert (entry["cause"], entry["detail"], entry["dismissable"]) == ("gone", None, True)
    assert [(i["kind"], i["key"], i["title"]) for i in entry["items"]] == [
        ("archive_failed", "3", "t2"),
        ("archive_failed", "2", "t1"),
    ]
    assert unresolved == []
    assert after == []


def test_a_missed_recording_of_a_video_lost_to_youtube_is_listed_once(settings):
    _videos(settings, "gone", "gone")
    _job(settings, 1, "record", "missed", "v1", "2026-11-01T00:00:00Z", miss_reason="dvr_off")
    _job(settings, 2, "archive", "failed", "v1", "2026-11-02T00:00:00Z", log_tail="Private video")
    # No archive of v2 failed, so only its recording tells of the loss.
    _job(settings, 3, "record", "missed", "v2", "2026-11-03T00:00:00Z", miss_reason="dvr_off")

    with _api(settings) as api:
        both = _entries(api)
        _dismiss(api, "archive_failed", "2")
        after = _entries(api)

    assert both == [("record_failed", "dvr off", ["3"]), ("gone", None, ["2"])]
    assert after == [("record_failed", "dvr off", ["3"])]


def _playlist_run_cut_short(settings, *changes):
    """Video v1 of playlist source 1, whose run was interrupted (job 2) and waits to resume
    (job 1)."""
    _videos(settings, "pending")
    _sql(
        settings,
        "INSERT INTO source (id, url, kind, channel_id, enabled, archiving, other_channels,"
        " poll_interval_minutes) VALUES"
        " (1, 'https://www.youtube.com/playlist?list=PL1', 'playlist', 'UC1', true, true, true,"
        " 60)",
        "INSERT INTO job (id, kind, state, video_id, attempts, finished_at) VALUES"
        " (1, 'archive', 'queued', 'v1', 0, NULL),"
        # In the past, because the database server's clock can run ahead of this machine's.
        " (2, 'archive', 'interrupted', 'v1', 1, now() - interval '1 minute')",
        # Above the ids here, so a poll's own job collides with none.
        "SELECT setval('job_id_seq', 100)",
        *changes,
    )


async def _poll_any(settings, source_id, listing):
    """A poll whose own outcome the test does not read, such as one with an empty listing."""
    engine = make_engine(settings.sqlalchemy_url)
    await _poll(make_sessionmaker(engine), settings, source_id, listing)
    await engine.dispose()


def _playlist(**entry):
    video = {"id": "v1", "title": "t1", "channel_id": "UC1", "channel": "A"}
    return {
        "id": "PL1",
        "title": "P",
        "channel_id": "UC1",
        "channel": "A",
        "entries": [{**video, "timestamp": 1767225600, **entry}],
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("reason", "change"),
    [
        ("words", "UPDATE source SET exclude_words = '{t1}'"),
        ("date", "UPDATE channel SET date_after = '2026-06-01'"),
        ("other", "UPDATE source SET other_channels = false"),
    ],
)
async def test_a_run_whose_resume_the_users_rules_cancelled_is_not_listed_for_good(
    settings, caplog, reason, change
):
    _playlist_run_cut_short(settings, change)
    entry = {"channel_id": "UC2", "channel": "B"} if reason == "other" else {}

    _, _, cancelled = await _poll_outcome(settings, 1, _playlist(**entry), caplog)
    with _api(settings) as api:
        home = _listed(api)
        jobs = {j["id"]: j for j in api.get("/api/jobs", params={"unresolved": True}).json()}
    await _poll_outcome(settings, 1, _playlist(channel_id=None), caplog)
    with _api(settings) as api:
        private = _listed(api)

    assert [c[2] for c in cancelled] == [reason]
    assert (home, private) == ([], [])
    assert (jobs[2]["state"], jobs[2]["dismissable"]) == ("interrupted", True)


@pytest.mark.anyio
async def test_a_run_cut_short_whose_video_went_private_is_lost_until_it_is_listed_again(
    settings, caplog
):
    _playlist_run_cut_short(settings)
    private = _playlist(title="[Private video]", channel_id=None, channel=None)

    _, _, cancelled = await _poll_outcome(settings, 1, private, caplog)
    with _api(settings) as api:
        [entry] = api.get("/api/attention").json()
    _, queued, _ = await _poll_outcome(settings, 1, _playlist(), caplog)
    with _api(settings) as api:
        back = _listed(api)

    assert [c[2] for c in cancelled] == ["private"]
    assert (entry["cause"], entry["dismissable"]) == ("gone", True)
    assert [(i["key"], i["title"], i["job_state"]) for i in entry["items"]] == [
        ("2", "t1", "interrupted")
    ]
    assert (queued, back) == (["v1"], [])


@pytest.mark.anyio
async def test_a_dismissed_private_loss_stays_hidden_with_its_missed_recording(settings, caplog):
    _playlist_run_cut_short(settings)
    _job(settings, 3, "record", "missed", "v1", "2026-11-01T00:00:00Z", miss_reason="dvr_off")

    await _poll_outcome(settings, 1, _playlist(channel_id=None), caplog)
    with _api(settings) as api:
        both = _listed(api)
        _dismiss(api, "archive_failed", "2")
        after = _listed(api)

    assert both == [("archive_failed", "2")]
    assert after == []


@pytest.mark.anyio
@pytest.mark.parametrize("left", ["another video", "nothing", "no source"])
async def test_a_private_loss_stays_listed_after_the_video_left_the_listing(settings, caplog, left):
    _playlist_run_cut_short(settings)

    await _poll_outcome(settings, 1, _playlist(channel_id=None), caplog)
    if left == "no source":
        _sql(settings, "DELETE FROM source")
    else:
        after = {**_playlist(id="v9"), "entries": []} if left == "nothing" else _playlist(id="v9")
        await _poll_any(settings, 1, after)
    with _api(settings) as api:
        home = _entries(api)

    assert home == [("gone", None, ["2"])]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("entry", "cause"),
    [
        ({"availability": "subscriber_only"}, "needs_member"),
        ({"live_status": "is_live"}, "archive_failed"),
    ],
)
async def test_a_run_cut_short_by_another_skip_is_listed_after_the_video_left_the_listing(
    settings, entry, cause
):
    _playlist_run_cut_short(settings)

    await _poll_any(settings, 1, _playlist(**entry))
    await _poll_any(settings, 1, _playlist(id="v9"))
    with _api(settings) as api:
        home = _entries(api)

    assert [(c, keys) for c, _, keys in home] == [(cause, ["2"])]


def _cancelled_retry(settings, first, reason):
    """Video v1, whose run ended as `first` (job 1) and whose next run (job 2) was cancelled."""
    _videos(settings, "pending")
    _job(settings, 1, "archive", first, "v1", "2026-11-01T00:00:00Z")
    extra = {"cancel_reason": reason} if reason else {}
    _job(settings, 2, "archive", "cancelled", "v1", "2026-11-02T00:00:00Z", **extra)


@pytest.mark.parametrize(
    ("reason", "home"),
    [
        ("words", []),
        ("date", []),
        ("other", []),
        ("private", ["gone"]),
        ("members", ["needs_member"]),
        # Cancelled before the reason was stored.
        (None, ["archive_failed"]),
    ],
)
def test_a_failed_archive_whose_retry_was_cancelled_reads_the_reason(settings, reason, home):
    _cancelled_retry(settings, "failed", reason)

    with _api(settings) as api:
        assert [c for c, _, _ in _entries(api)] == home


@pytest.mark.parametrize("cancelled", [False, True])
def test_a_failed_archive_is_retryable_until_a_later_run_was_cancelled(settings, cancelled):
    if cancelled:
        _cancelled_retry(settings, "failed", None)
    else:
        _videos(settings, "failed")
        _job(settings, 1, "archive", "failed", "v1", "2026-11-01T00:00:00Z")

    with _api(settings) as api:
        [entry] = api.get("/api/attention").json()

    assert [i["retryable"] for i in entry["items"]] == [not cancelled]


def test_a_failure_after_the_users_rules_cancelled_an_earlier_retry_is_listed(settings):
    _cancelled_retry(settings, "failed", "words")
    _job(settings, 3, "archive", "failed", "v1", "2026-11-03T00:00:00Z")

    with _api(settings) as api:
        assert _listed(api) == [("archive_failed", "3")]


def test_a_run_cut_short_whose_cancel_has_no_reason_is_listed_only_without_a_member(settings):
    _cancelled_retry(settings, "interrupted", None)

    with _api(settings) as api:
        public = _entries(api)
        _sql(settings, "UPDATE video SET type = 'members'")
        members = [c for c, _, _ in _entries(api)]

    assert (public, members) == ([], ["needs_member"])


def test_a_private_video_with_a_failed_and_a_cut_short_run_is_one_item(settings):
    _cancelled_retry(settings, "failed", "private")
    _job(settings, 3, "archive", "interrupted", "v1", "2026-11-01T12:00:00Z")

    with _api(settings) as api:
        both = _entries(api)
        _dismiss(api, "archive_failed", "3")
        after = _entries(api)

    assert both == [("gone", None, ["3"])]
    assert after == []


def test_a_private_video_stored_since_and_then_removed_is_not_lost(settings):
    _cancelled_retry(settings, "interrupted", "private")
    _job(settings, 3, "archive", "succeeded", "v1", "2026-11-03T00:00:00Z")
    _sql(settings, "UPDATE video SET state = 'gone', completed_at = now()")

    with _api(settings) as api:
        assert _entries(api) == []


def test_a_run_whose_resume_a_format_pick_cancelled_is_not_listed(settings):
    _videos(settings, "complete")
    _job(settings, 1, "replace", "interrupted", "v1", "2026-11-01T00:00:00Z")
    _job(settings, 2, "replace", "cancelled", "v1", "2026-11-02T00:00:00Z", cancel_reason="pick")

    with _api(settings) as api:
        assert _listed(api) == []
