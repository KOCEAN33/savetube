import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from conftest import (
    ADMIN_URL,
    MEMBERS_ONLY_ERROR,
    VESP,
    _api,
    _cancel,
    _fields,
    _finished,
    _job_rows,
    _no_probe,
    _poll,
    _poll_outcome,
    _profiles,
    _run,
    _run_steps,
    _Runner,
    _sql,
    _sql_rows,
    _Steps,
)

from savetube.db import make_engine, make_sessionmaker
from savetube.db.models import (
    Job,
    JobState,
    ListingEntry,
    Source,
    Video,
    VideoSource,
)
from savetube.layout import VideoType

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="SAVETUBE_TEST_DATABASE_URL unset")


BOT_CHECK_ERROR = (
    "ERROR: [youtube] member: Sign in to confirm you’re not a bot."
    " Use --cookies-from-browser or --cookies for the authentication."
)


@pytest.mark.anyio
async def test_members_only_videos_wait_for_a_confirmed_member_profile(settings, caplog):
    import logging

    from yt_dlp.utils import DownloadError

    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES"
        f" ('{VESP}', 'VESPERBELL', 'VESPERBELL [{VESP}]')",
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes) VALUES"
        f" (1, 'https://www.youtube.com/channel/{VESP}/streams', 'tab', '{VESP}', true, 360)",
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        f" ('queued_member', '{VESP}', 'members', 'q', 'pending')",
        "INSERT INTO video_source (video_id, source_id) VALUES ('queued_member', 1)",
        "INSERT INTO job (id, kind, state, video_id, attempts) VALUES"
        " (101, 'archive', 'queued', 'queued_member', 0)",
        "SELECT setval('job_id_seq', 200)",
    )
    settings = _profiles(settings, "main", "alt")

    def e(video_id, availability):
        return {
            "id": video_id,
            "title": video_id,
            "live_status": "was_live",
            "availability": availability,
        }

    listing = {
        "channel_id": VESP,
        "channel": "VESPERBELL",
        "entries": [
            e("public", "public"),
            e("member", "subscriber_only"),
            e("queued_member", "subscriber_only"),
        ],
    }
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    probed = []
    errors = {"alt": MEMBERS_ONLY_ERROR}

    def prober(video_id, cookiefile):
        profile = cookiefile.read_text().removeprefix("# ").strip()
        probed.append((video_id, profile))
        if profile in errors:
            raise DownloadError(errors[profile])
        return {"id": video_id, "formats": [{"format_id": "251"}]}

    async def queued():
        async with sessionmaker() as session:
            return sorted(
                await session.scalars(sa.select(Job.video_id).where(Job.state == JobState.QUEUED))
            )

    def memberships():
        engine = sa.create_engine(settings.sqlalchemy_url)
        with engine.connect() as c:
            rows = c.execute(
                sa.text(
                    "SELECT channel_id, profile, is_member, video_id, checked_at FROM membership"
                    " ORDER BY profile"
                )
            ).all()
        engine.dispose()
        return rows

    # No result yet: the poll skips the members-only videos, then checks
    # each profile with the first one it listed.
    with caplog.at_level(logging.INFO, logger="savetube"):
        await _poll(sessionmaker, settings, 1, listing, prober=prober)
    assert await queued() == ["public"]
    async with sessionmaker() as session:
        assert (await session.get(Job, 101)).state is JobState.CANCELLED
        listed = set(await session.scalars(sa.select(ListingEntry.video_id)))
        linked = set(await session.scalars(sa.select(VideoSource.video_id)))
    assert listed == {"public", "member", "queued_member"}
    assert linked == {"public", "queued_member"}
    assert probed == [("member", "alt"), ("member", "main")]
    assert [tuple(r)[:4] for r in memberships()] == [
        (VESP, "alt", False, "member"),
        (VESP, "main", True, "member"),
    ]
    checked = [_fields(r) for r in caplog.records if r.getMessage() == "membership.checked"]
    assert [(f["channel"], f["profile"], f["member"]) for f in checked] == [
        ("VESPERBELL", "alt", "no"),
        ("VESPERBELL", "main", "yes"),
    ]

    # A confirmed member lets them pass. A poll within `CHECK_EVERY` probes no
    # profile again.
    await _poll(sessionmaker, settings, 1, listing, prober=prober)
    assert await queued() == ["member", "public", "queued_member"]
    assert len(probed) == 2

    # Stale results wait while a YouTube block pauses downloads.
    _sql(
        settings,
        "UPDATE membership SET checked_at = now() - interval '25 hours'",
        "UPDATE download_settings SET blocked_until = now() + interval '1 hour'",
    )
    await _poll(sessionmaker, settings, 1, listing, prober=prober)
    assert len(probed) == 2

    # A bot check keeps the previous result and stops the checks after it.
    _sql(settings, "UPDATE download_settings SET blocked_until = NULL")
    before = memberships()
    errors["alt"] = BOT_CHECK_ERROR
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="savetube"):
        await _poll(sessionmaker, settings, 1, listing, prober=prober)
    assert probed[2:] == [("member", "alt")]
    assert memberships() == before
    [failed] = [r for r in caplog.records if r.getMessage() == "membership.check_failed"]
    assert failed.levelno == logging.WARNING
    assert (_fields(failed)["profile"], _fields(failed)["video"]) == ("alt", "member")
    assert _fields(failed)["reason"] == "DownloadError"
    assert "# alt" not in caplog.text and "# main" not in caplog.text

    # Without a present member profile, the members-only videos are skipped again.
    (settings.cookies_dir / "main.txt").unlink()
    errors["alt"] = MEMBERS_ONLY_ERROR
    await _poll(sessionmaker, settings, 1, listing, prober=prober)
    assert await queued() == ["public"]
    await engine.dispose()


MEMBERS_ALL_LISTING = {
    "channel_id": VESP,
    "channel": "VESPERBELL",
    "entries": [
        {"id": "member_chat", "title": "【メン限】雑談", "availability": "subscriber_only"},
        {"id": "public_chat", "title": "雑談", "availability": "public"},
        {"id": "utawaku", "title": "【歌枠】", "availability": "public"},
    ],
}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("members_all", "profiles", "skips", "cancelled"),
    [
        # Without a confirmed member profile the switch changes nothing: the
        # membership check still skips it and cancels its queued job.
        ("true", (), {"members": 1, "words": 1}, [(101, "member_chat", "members")]),
        # A member keeps it although its title fails the words. A public video
        # of the same channel still meets them.
        ("true", ("main",), {"words": 1}, []),
        ("false", ("main",), {"words": 2}, [(101, "member_chat", "words")]),
    ],
)
async def test_members_all_exempts_members_only_videos_from_the_words(
    settings, caplog, members_all, profiles, skips, cancelled
):
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name, members_all) VALUES"
        f" ('{VESP}', 'VESPERBELL', 'VESPERBELL [{VESP}]', {members_all})",
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes,"
        " include_words) VALUES"
        f" (1, 'https://www.youtube.com/channel/{VESP}/streams', 'tab', '{VESP}', true, 360,"
        "  '{歌枠}')",
        "INSERT INTO membership (channel_id, profile, is_member, video_id, checked_at) VALUES"
        f" ('{VESP}', 'main', true, 'member_chat', now())",
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        f" ('member_chat', '{VESP}', 'members', '雑談', 'pending')",
        "INSERT INTO video_source (video_id, source_id) VALUES ('member_chat', 1)",
        "INSERT INTO job (id, kind, state, video_id, attempts) VALUES"
        " (101, 'archive', 'queued', 'member_chat', 0)",
    )
    settings = _profiles(settings, *profiles)
    assert await _poll_outcome(settings, 1, MEMBERS_ALL_LISTING, caplog) == (
        skips,
        ["utawaku"],
        cancelled,
    )


def test_api_cookie_profiles_the_general_profile_and_memberships(settings, caplog):
    import logging

    _sql(
        settings,
        f"INSERT INTO channel (id, name, dir_name) VALUES ('{VESP}', 'V', 'V [{VESP}]')",
        "INSERT INTO membership (channel_id, profile, is_member, checked_at, video_id) VALUES"
        f" ('{VESP}', 'main', true, '2026-10-21T01:00:00Z', 'm1'),"
        f" ('{VESP}', 'alt', false, '2026-10-21T02:00:00Z', 'm1')",
    )
    with _api(settings) as client:
        assert client.get("/api/cookie-profiles").json() == []
        assert (
            client.put(
                "/api/download-settings", json={"window_enabled": False, "cookie_profile": "main"}
            ).status_code
            == 422
        )
        [channel] = client.get("/api/channels").json()
        assert channel["memberships"] == [
            {"profile": "alt", "is_member": False, "checked_at": "2026-10-21T02:00:00Z"},
            {"profile": "main", "is_member": True, "checked_at": "2026-10-21T01:00:00Z"},
        ]
        patched = client.patch(f"/api/channels/{VESP}", json={"watch_lives": False}).json()
        assert patched["memberships"] == channel["memberships"]

    # The scheduler records what its mount holds. The web reads only the table.
    from savetube.cookies import profiles, record_profiles

    async def record(names):
        engine = make_engine(settings.sqlalchemy_url)
        async with make_sessionmaker(engine)() as session:
            await record_profiles(session, names, datetime.now(UTC))
            await session.commit()
        await engine.dispose()

    asyncio.run(record(["gone", "main"]))
    asyncio.run(record(profiles(_profiles(settings, "main", "throwaway"))))
    with _api(settings) as client:
        assert settings.cookies_dir is None
        assert client.get("/api/cookie-profiles").json() == [
            {"name": "main", "account_name": None, "account_handle": None, "blocked_until": None},
            {
                "name": "throwaway",
                "account_name": None,
                "account_handle": None,
                "blocked_until": None,
            },
        ]
        with caplog.at_level(logging.INFO, logger="savetube"):
            put = client.put(
                "/api/download-settings",
                json={"window_enabled": False, "cookie_profile": "throwaway"},
            )
        assert put.status_code == 200 and put.json()["cookie_profile"] == "throwaway"
        assert client.get("/api/download-settings").json()["cookie_profile"] == "throwaway"
        assert "# throwaway" not in caplog.text and "# throwaway" not in put.text
        [line] = [r for r in caplog.records if r.getMessage() == "settings.download"]
        assert _fields(line)["cookie_profile"] == "throwaway"
        put = client.put(
            "/api/download-settings", json={"window_enabled": False, "cookie_profile": "gone"}
        )
        assert put.status_code == 422
        assert (
            client.put("/api/download-settings", json={"window_enabled": False}).json()[
                "cookie_profile"
            ]
            is None
        )


@pytest.mark.anyio
async def test_each_profile_account_is_read_once_per_file_content(settings, caplog):
    import logging

    from yt_dlp.utils import DownloadError

    from savetube.cookies import read_accounts, record_profiles
    from savetube.ytdl import NotSignedIn

    settings = _profiles(settings, "alt", "main")
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    async with sessionmaker() as session:
        await record_profiles(session, ["alt", "main"], datetime.now(UTC))
        await session.commit()
    read = []
    accounts = {"main": ("vivi kikirara", "@vivikikirara"), "alt": NotSignedIn()}

    def reader(cookiefile):
        profile = cookiefile.read_text().splitlines()[0].removeprefix("# ")
        read.append(profile)
        account = accounts[profile]
        if isinstance(account, Exception):
            raise account
        return account

    def rows():
        engine = sa.create_engine(settings.sqlalchemy_url)
        with engine.connect() as c:
            found = c.execute(
                sa.text(
                    "SELECT name, account_name, account_handle, account_digest IS NOT NULL,"
                    " account_checked_at IS NOT NULL FROM cookie_profile ORDER BY name"
                )
            ).all()
        engine.dispose()
        return [tuple(r) for r in found]

    # No read while a YouTube block pauses downloads.
    _sql(settings, "UPDATE download_settings SET blocked_until = now() + interval '1 hour'")
    await read_accounts(sessionmaker, settings, reader=reader)
    assert read == []
    _sql(settings, "UPDATE download_settings SET blocked_until = NULL")

    with caplog.at_level(logging.INFO, logger="savetube"):
        await read_accounts(sessionmaker, settings, reader=reader)
    assert read == ["alt", "main"]
    assert rows() == [
        ("alt", None, None, False, True),
        ("main", "vivi kikirara", "@vivikikirara", True, True),
    ]
    [failed] = [r for r in caplog.records if r.getMessage() == "cookies.account_failed"]
    assert (failed.levelno, _fields(failed)) == (
        logging.WARNING,
        {"profile": "alt", "reason": "NotSignedIn"},
    )
    assert failed.exc_info is None
    [ok] = [r for r in caplog.records if r.getMessage() == "cookies.account"]
    assert _fields(ok) == {"profile": "main", "name": "vivi kikirara", "handle": "@vivikikirara"}
    assert "# main" not in caplog.text and "# alt" not in caplog.text

    # Same content, and a failure under an hour old: no read.
    await read_accounts(sessionmaker, settings, reader=reader)
    assert read == ["alt", "main"]

    def memberships():
        engine = sa.create_engine(settings.sqlalchemy_url)
        with engine.connect() as c:
            found = c.execute(sa.text("SELECT profile FROM membership ORDER BY profile")).all()
        engine.dispose()
        return [r[0] for r in found]

    _sql(
        settings,
        f"INSERT INTO channel (id, name, dir_name) VALUES ('{VESP}', 'V', 'V [{VESP}]')",
        "INSERT INTO membership (channel_id, profile, is_member, checked_at, video_id) VALUES"
        f" ('{VESP}', 'main', true, now(), 'm1'), ('{VESP}', 'alt', false, now(), 'm1')",
    )

    # A changed file reads again at once, and a replaced file that read
    # before drops its membership results. A failed one waits for the hour.
    (settings.cookies_dir / "main.txt").write_text("# main\n# rotated\n")
    (settings.cookies_dir / "alt.txt").write_text("# alt\n# signed in\n")
    accounts = {"main": ("other", None), "alt": ("alt account", "@alt")}
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="savetube"):
        await read_accounts(sessionmaker, settings, reader=reader)
    assert read == ["alt", "main", "main"]
    assert rows()[1] == ("main", "other", None, True, True)
    assert memberships() == ["alt"]
    [changed] = [r for r in caplog.records if r.getMessage() == "cookies.changed"]
    assert _fields(changed) == {"profile": "main", "memberships": 1}
    _sql(
        settings,
        "UPDATE cookie_profile SET account_checked_at = now() - interval '2 hours'"
        " WHERE name = 'alt'",
    )
    await read_accounts(sessionmaker, settings, reader=reader)
    assert read == ["alt", "main", "main", "alt"]
    assert rows()[0] == ("alt", "alt account", "@alt", True, True)
    # The first successful read after a failure had no digest to replace.
    assert memberships() == ["alt"]

    # A bot check stops the reads of this tick and clears the stale account.
    for name in ("alt", "main"):
        (settings.cookies_dir / f"{name}.txt").write_text(f"# {name}\n# third\n")
    accounts = {"alt": DownloadError(BOT_CHECK_ERROR), "main": ("never", None)}
    await read_accounts(sessionmaker, settings, reader=reader)
    assert read == ["alt", "main", "main", "alt", "alt"]
    assert rows()[0] == ("alt", None, None, False, True)
    assert memberships() == []

    with _api(settings) as client:
        assert client.get("/api/cookie-profiles").json() == [
            {"name": "alt", "account_name": None, "account_handle": None, "blocked_until": None},
            {
                "name": "main",
                "account_name": "other",
                "account_handle": None,
                "blocked_until": None,
            },
        ]
    await engine.dispose()


@pytest.mark.anyio
async def test_every_poll_takes_the_general_profile(settings):
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES"
        f" ('{VESP}', 'VESPERBELL', 'VESPERBELL [{VESP}]')",
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes) VALUES"
        f" (1, 'https://www.youtube.com/channel/{VESP}/streams', 'tab', '{VESP}', true, 360),"
        " (2, 'https://www.youtube.com/playlist?list=PLnew', 'playlist', NULL, true, 360)",
    )
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    cookies = []

    def lister(url, cookiefile):
        cookies.append(cookiefile.read_text() if cookiefile else None)
        return {"entries": []}

    # No general profile: cookie-free.
    await poll_source_with(sessionmaker, settings, 1, lister)
    assert cookies == [None]

    _sql(settings, "UPDATE download_settings SET cookie_profile = 'throwaway'")
    # The profile is not in SAVETUBE_COOKIES_DIR.
    await poll_source_with(sessionmaker, settings, 1, lister)
    async with sessionmaker() as session:
        assert (await session.get(Source, 1)).last_error == (
            "RuntimeError: cookie profile throwaway is not in SAVETUBE_COOKIES_DIR"
        )
    assert cookies == [None]

    with_profiles = _profiles(settings, "throwaway", "member")
    for source_id in (1, 2):
        await poll_source_with(sessionmaker, with_profiles, source_id, lister)
    assert cookies == [None, "# throwaway\n", "# throwaway\n"]

    # A signed-out file is left out until a read of its account succeeds.
    cookies.clear()
    _sql(
        settings,
        "INSERT INTO cookie_profile (name, seen_at, account_checked_at) VALUES"
        " ('throwaway', now(), now())",
    )
    await poll_source_with(sessionmaker, with_profiles, 1, lister)
    _sql(settings, "UPDATE cookie_profile SET account_digest = 'abc'")
    await poll_source_with(sessionmaker, with_profiles, 1, lister)
    assert cookies == [None, "# throwaway\n"]
    await engine.dispose()


async def poll_source_with(sessionmaker, settings, source_id, lister):
    from savetube.poll import poll_source

    await poll_source(
        sessionmaker, source_id, settings, lister=lister, cancel=_cancel, prober=_no_probe
    )


@pytest.mark.anyio
async def test_an_empty_tab_lists_again_with_the_member_profile(settings, caplog):
    """A channel whose uploads are all members-only: without a member's cookies
    its Videos tab lists no entries and its Shorts tab is missing."""
    import logging

    from yt_dlp.utils import DownloadError

    videos = f"https://www.youtube.com/channel/{VESP}/videos"
    shorts = f"https://www.youtube.com/channel/{VESP}/shorts"
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES"
        f" ('{VESP}', 'VESPERBELL', 'VESPERBELL [{VESP}]')",
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes) VALUES"
        f" (1, '{videos}', 'tab', '{VESP}', true, 360),"
        f" (2, '{shorts}', 'tab', '{VESP}', true, 360)",
        "INSERT INTO membership (channel_id, profile, is_member, video_id, checked_at) VALUES"
        f" ('{VESP}', 'alt', false, 'member1', now()),"
        f" ('{VESP}', 'main', true, 'member1', now()),"
        f" ('{VESP}', 'main2', true, 'member1', now()),"
        f" ('{VESP}', 'throwaway', false, 'member1', now())",
    )
    settings = _profiles(settings, "alt", "main", "main2", "throwaway")
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    head = {"channel_id": VESP, "channel": "VESPERBELL"}
    calls = []
    # What a member sees on the Videos tab.
    uploads = ["member1", "member2"]

    def lister(url, cookiefile):
        profile = None if cookiefile is None else cookiefile.read_text().removeprefix("# ").strip()
        calls.append((url.rsplit("/", 1)[1], profile))
        member = profile in ("main", "main2")
        if url == shorts:
            if not member:
                raise DownloadError(
                    "ERROR: [youtube:tab] VESPERBELL: This channel does not have a shorts tab"
                )
            return {**head, "entries": [{"id": "short1", "title": "short"}]}
        entries = [
            {"id": vid, "title": f"【メン限】{vid}", "availability": "subscriber_only"}
            for vid in uploads
        ]
        return {**head, "entries": entries if member else []}

    async def queued():
        async with sessionmaker() as session:
            return sorted(
                await session.scalars(sa.select(Job.video_id).where(Job.state == JobState.QUEUED))
            )

    # Cookie-free, then the first member profile by name. The member listing's
    # entries queue as any poll's do.
    with caplog.at_level(logging.INFO, logger="savetube"):
        await poll_source_with(sessionmaker, settings, 1, lister)
        await poll_source_with(sessionmaker, settings, 2, lister)
    assert calls == [("videos", None), ("videos", "main"), ("shorts", None), ("shorts", "main")]
    assert await queued() == ["member1", "member2", "short1"]
    fallbacks = [_fields(r) for r in caplog.records if r.getMessage() == "poll.member_listing"]
    assert [(f["source"], f["profile"]) for f in fallbacks] == [(1, "main"), (2, "main")]
    async with sessionmaker() as session:
        assert (await session.get(Source, 2)).last_error is None

    # A general profile that is a member lists what a member sees, so an
    # empty tab stays empty.
    calls.clear()
    uploads.clear()
    _sql(settings, "UPDATE download_settings SET cookie_profile = 'main2'")
    await poll_source_with(sessionmaker, settings, 1, lister)
    assert calls == [("videos", "main2")]
    uploads.append("member3")

    # A throwaway general profile falls back to a member.
    calls.clear()
    _sql(settings, "UPDATE download_settings SET cookie_profile = 'throwaway'")
    await poll_source_with(sessionmaker, settings, 1, lister)
    assert calls == [("videos", "throwaway"), ("videos", "main")]

    # No member listing while a YouTube block holds. The missing tab fails the poll.
    calls.clear()
    _sql(settings, "UPDATE download_settings SET blocked_until = now() + interval '1 hour'")
    await poll_source_with(sessionmaker, settings, 1, lister)
    await poll_source_with(sessionmaker, settings, 2, lister)
    assert calls == [("videos", "throwaway"), ("shorts", "throwaway")]
    async with sessionmaker() as session:
        assert "does not have a shorts tab" in (await session.get(Source, 2)).last_error

    # Without a confirmed member, no profile but the general one lists.
    calls.clear()
    _sql(
        settings,
        "UPDATE download_settings SET blocked_until = NULL",
        "UPDATE membership SET is_member = false",
    )
    await poll_source_with(sessionmaker, settings, 1, lister)
    assert calls == [("videos", "throwaway")]
    await engine.dispose()


@pytest.mark.anyio
async def test_a_tab_with_entries_lists_with_the_general_profile_only(settings):
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES"
        f" ('{VESP}', 'VESPERBELL', 'VESPERBELL [{VESP}]')",
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes) VALUES"
        f" (1, 'https://www.youtube.com/channel/{VESP}/videos', 'tab', '{VESP}', true, 360),"
        " (2, 'https://www.youtube.com/playlist?list=PLempty', 'playlist', "
        f" '{VESP}', true, 360)",
        "INSERT INTO membership (channel_id, profile, is_member, video_id, checked_at) VALUES"
        f" ('{VESP}', 'main', true, 'member1', now())",
    )
    settings = _profiles(settings, "main")
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    calls = []

    def lister(url, cookiefile):
        calls.append((url, cookiefile))
        if "playlist" in url:
            return {"channel_id": VESP, "entries": []}
        return {"channel_id": VESP, "entries": [{"id": "public", "title": "public"}]}

    await poll_source_with(sessionmaker, settings, 1, lister)
    # A playlist source never takes the member profile, even when empty.
    await poll_source_with(sessionmaker, settings, 2, lister)
    assert [c for _, c in calls] == [None, None]
    await engine.dispose()


@pytest.mark.anyio
async def test_a_download_takes_format_from_its_sources_channel(settings):
    _job_rows(
        settings,
        "UPDATE channel SET format = 'wa' WHERE id = 'UC1'",
        "INSERT INTO channel (id, name, dir_name, format) VALUES ('UC2', 'B', 'B [UC2]', 'ba')",
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes) VALUES"
        " (1, 'https://www.youtube.com/playlist?list=PLb', 'playlist', 'UC2', true, 360)",
    )
    # Not listed by any source: the video's own channel applies.
    job, runner, _ = await _run(settings)
    assert runner.params["format"] == "wa" and "cookiefile" not in runner.params

    _sql(
        settings,
        "INSERT INTO video_source (video_id, source_id) VALUES ('v1', 1)",
        "UPDATE job SET state = 'queued' WHERE id = 1",
    )
    job, runner, _ = await _run(settings)
    assert runner.params["format"] == "ba"


@pytest.mark.anyio
async def test_the_cookie_copy_lives_in_a_private_directory_outside_the_tree(settings):
    _job_rows(
        settings,
        "UPDATE channel SET format = 'wa'",
        "UPDATE download_settings SET cookie_profile = 'general'",
    )
    settings = _profiles(settings, "general")
    finished = _finished()
    seen = []

    def read(cookiefile):
        return cookiefile.read_text(), cookiefile.parent.stat().st_mode

    async def step(params, report):
        cookiefile = Path(params["cookiefile"])
        seen.append((cookiefile, *await asyncio.to_thread(read, cookiefile)))
        return await finished(params, report)

    jobs, video = await _run_steps(settings, _Steps(step))

    assert jobs[1].state is JobState.SUCCEEDED, jobs[1].log_tail
    [(cookiefile, text, mode)] = seen
    assert text == "# general\n"
    assert not cookiefile.is_relative_to(settings.archive_root)
    assert mode & 0o077 == 0
    assert [p.name for p in (settings.archive_root / video.dir_path).iterdir()] == ["v1.webm"]


class _CookieRunner(_Runner):
    """Records the cookie file's content, which the run deletes afterwards."""

    async def __call__(self, url, params, report):
        path = params.get("cookiefile")
        self.cookies = await asyncio.to_thread(Path(path).read_text) if path else None
        return await super().__call__(url, params, report)


@pytest.mark.anyio
async def test_a_members_only_download_takes_a_member_profile_and_no_other(settings, caplog):
    import logging

    from savetube.jobs import run

    _job_rows(
        settings,
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        " ('m1', 'UC1', 'members', 'm', 'pending')",
        "INSERT INTO job (id, kind, state, video_id, attempts) VALUES"
        " (2, 'archive', 'queued', 'm1', 0)",
        "UPDATE download_settings SET cookie_profile = 'general'",
        "INSERT INTO membership (channel_id, profile, is_member, checked_at, video_id) VALUES"
        " ('UC1', 'b_member', true, now(), 'm1'), ('UC1', 'c_member', true, now(), 'm1'),"
        " ('UC1', 'a_gone', true, now(), 'm1'), ('UC1', 'general', false, now(), 'm1')",
    )
    settings = _profiles(settings, "general", "b_member", "c_member")
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)

    async def run_job(job_id):
        runner = _CookieRunner()
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="savetube"):
            try:
                await run(job_id, settings, runner=runner, sessionmaker=sessionmaker)
            except Exception as e:
                if type(e).__name__ != "DownloadFailed":
                    raise
        [start] = [r for r in caplog.records if r.getMessage() == "job.start"]
        return getattr(runner, "cookies", "not run"), _fields(start)["cookies"]

    # A public video takes the general profile, never a member one.
    assert await run_job(1) == ("# general\n", "general")
    # The first present member by name. `a_gone` has no file any more.
    assert await run_job(2) == ("# b_member\n", "b_member")

    # No member left: the job waits without a download and uses no attempt.
    _sql(
        settings,
        "UPDATE membership SET is_member = false",
        "UPDATE job SET state = 'queued' WHERE id = 2",
    )
    runner = _CookieRunner()
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="savetube"):
        await run(2, settings, runner=runner, sessionmaker=sessionmaker)
    assert not hasattr(runner, "cookies")
    [returned] = [r for r in caplog.records if r.getMessage() == "job.returned"]
    assert _fields(returned)["reason"] == "no_member"
    async with sessionmaker() as session:
        job = await session.get(Job, 2)
        assert (job.state, job.attempts) == (JobState.QUEUED, 1)
    await engine.dispose()


def _cookie_step(cookies, then):
    """A runner step that records the call's cookie profile, then runs `then`."""

    async def step(params, report):
        path = params.get("cookiefile")
        text = await asyncio.to_thread(Path(path).read_text) if path else None
        cookies.append(text and text.removeprefix("# ").strip())
        return await then(params, report)

    return step


def _refuse(message):
    async def step(params, report):
        from savetube.jobs import DownloadFailed

        raise DownloadFailed(message)

    return step


def _short_job_rows(settings, *, member):
    _job_rows(
        settings,
        "UPDATE video SET type = 'shorts' WHERE id = 'v1'",
        "UPDATE download_settings SET cookie_profile = 'general'",
        "INSERT INTO membership (channel_id, profile, is_member, checked_at, video_id) VALUES"
        f" ('UC1', 'main', {str(member).lower()}, now(), 'other')",
    )
    return _profiles(settings, "general", "main")


@pytest.mark.anyio
async def test_a_members_only_refusal_retries_once_with_the_member_profile(settings):
    settings = _short_job_rows(settings, member=True)
    cookies = []
    runner = _Steps(
        _cookie_step(cookies, _refuse(MEMBERS_ONLY_ERROR)),
        _cookie_step(cookies, _finished()),
    )
    jobs, video = await _run_steps(settings, runner)
    assert cookies == ["general", "main"]
    assert jobs[1].state is JobState.SUCCEEDED
    assert (video.type, video.availability) == (VideoType.MEMBERS, "subscriber_only")
    assert video.dir_path.split("/")[1] == "members"


@pytest.mark.anyio
async def test_a_members_only_refusal_without_a_member_profile_fails_once(settings):
    settings = _short_job_rows(settings, member=False)
    cookies = []
    runner = _Steps(_cookie_step(cookies, _refuse(MEMBERS_ONLY_ERROR)))
    jobs, video = await _run_steps(settings, runner)
    assert cookies == ["general"]
    assert (jobs[1].state, jobs[1].log_tail) == (JobState.FAILED, MEMBERS_ONLY_ERROR)
    assert (video.type, video.availability) == (VideoType.MEMBERS, "subscriber_only")


@pytest.mark.anyio
async def test_another_refusal_takes_no_member_profile(settings):
    settings = _short_job_rows(settings, member=True)
    cookies = []
    runner = _Steps(_cookie_step(cookies, _refuse("ERROR: [youtube] v1: Video unavailable")))
    jobs, video = await _run_steps(settings, runner)
    assert cookies == ["general"]
    assert jobs[1].state is JobState.FAILED
    assert (video.type, video.availability) == (VideoType.SHORTS, None)


def _sabr_error():
    from savetube.ytdl import SABR_MARKER

    return (
        f"DownloadError: {SABR_MARKER}: ERROR: [youtube] v1: Requested format is not"
        " available. Use --list-formats for a list of available formats"
    )


@pytest.mark.anyio
async def test_a_sabr_refusal_retries_once_without_cookies(settings):
    settings = _short_job_rows(settings, member=False)
    cookies = []
    runner = _Steps(
        _cookie_step(cookies, _refuse(_sabr_error())),
        _cookie_step(cookies, _finished()),
    )
    jobs, video = await _run_steps(settings, runner)
    assert cookies == ["general", None]
    assert jobs[1].state is JobState.SUCCEEDED
    assert video.type is not VideoType.MEMBERS and video.availability is None


@pytest.mark.anyio
async def test_a_sabr_refusal_of_a_members_video_takes_no_cookie_free_run(settings):
    settings = _short_job_rows(settings, member=True)
    _sql(settings, "UPDATE video SET type = 'members' WHERE id = 'v1'")
    cookies = []
    runner = _Steps(_cookie_step(cookies, _refuse(_sabr_error())))
    jobs, _ = await _run_steps(settings, runner)
    assert cookies == ["main"]
    assert jobs[1].state is not JobState.SUCCEEDED


@pytest.mark.anyio
async def test_a_stored_members_short_needs_a_member_on_the_next_poll(settings):
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES"
        f" ('{VESP}', 'VESPERBELL', 'VESPERBELL [{VESP}]')",
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes) VALUES"
        f" (1, 'https://www.youtube.com/channel/{VESP}/shorts', 'tab', '{VESP}', true, 360)",
        "INSERT INTO video (id, channel_id, type, title, state, availability) VALUES"
        f" ('short', '{VESP}', 'members', 's', 'failed', 'subscriber_only')",
    )
    settings = _profiles(settings, "main")
    # The Shorts tab lists no availability.
    listing = {
        "channel_id": VESP,
        "channel": "VESPERBELL",
        "entries": [{"id": "short", "title": "s"}, {"id": "public", "title": "p"}],
    }
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    probed = []

    def prober(video_id, cookiefile):
        probed.append(video_id)
        return {"id": video_id, "formats": [{"format_id": "251"}]}

    async def queued():
        async with sessionmaker() as session:
            return sorted(
                await session.scalars(sa.select(Job.video_id).where(Job.state == JobState.QUEUED))
            )

    # No result yet: the stored members-only short is skipped, and the poll
    # checks the profile with it.
    await _poll(sessionmaker, settings, 1, listing, prober=prober)
    assert await queued() == ["public"]
    assert probed == ["short"]
    await _poll(sessionmaker, settings, 1, listing, prober=prober)
    assert await queued() == ["public", "short"]
    async with sessionmaker() as session:
        assert (await session.get(Video, "short")).type is VideoType.MEMBERS
    await engine.dispose()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("age", "error", "reads", "on_home"),
    [
        ("5 hours", "signed_out", 1, False),
        ("7 hours", "signed_out", 2, True),
        # A dropped connection says nothing about the account.
        ("7 hours", "network", 2, False),
    ],
)
async def test_an_unchanged_file_reads_again_and_a_session_that_ended_is_on_home(
    settings, age, error, reads, on_home
):
    from yt_dlp.utils import DownloadError

    from savetube.cookies import read_accounts, record_profiles
    from savetube.ytdl import NotSignedIn

    settings = _profiles(settings, "main")
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    async with sessionmaker() as session:
        await record_profiles(session, ["main"], datetime.now(UTC))
        await session.commit()
    answers = [
        ("vivi kikirara", None),
        NotSignedIn() if error == "signed_out" else DownloadError("The read operation timed out"),
    ]
    read = []

    def reader(cookiefile):
        read.append(cookiefile)
        answer = answers[len(read) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    await read_accounts(sessionmaker, settings, reader=reader)
    _sql(
        settings,
        f"UPDATE cookie_profile SET account_checked_at = now() - interval '{age}', block_count = 2",
        f"INSERT INTO channel (id, name, dir_name) VALUES ('{VESP}', 'V', 'V [{VESP}]')",
        "INSERT INTO membership (channel_id, profile, is_member, checked_at, video_id) VALUES"
        f" ('{VESP}', 'main', true, now(), 'm1')",
    )
    for _ in range(2):
        await read_accounts(sessionmaker, settings, reader=reader)
    await engine.dispose()

    assert len(read) == reads
    with _api(settings) as client:
        causes = [e["cause"] for e in client.get("/api/attention").json()]
    assert causes == (["cookie_signed_out"] if on_home else [])
    # The same file is the same account and the same session.
    assert _sql_rows(settings, "SELECT profile FROM membership") == [("main",)]
    assert _sql_rows(settings, "SELECT block_count FROM cookie_profile") == [(2,)]


@pytest.mark.anyio
async def test_a_changed_cookie_file_ends_its_profile_pause(settings):
    from savetube.cookies import read_accounts, record_profiles

    settings = _profiles(settings, "main")
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    async with sessionmaker() as session:
        await record_profiles(session, ["main"], datetime.now(UTC))
        await session.commit()

    def reader(cookiefile):
        return ("vivi kikirara", "@vivikikirara")

    await read_accounts(sessionmaker, settings, reader=reader)

    def block_state():
        engine = sa.create_engine(settings.sqlalchemy_url)
        with engine.connect() as c:
            row = c.execute(
                sa.text("SELECT block_count, blocked_until FROM cookie_profile WHERE name = 'main'")
            ).one()
        engine.dispose()
        return row.block_count, row.blocked_until

    _sql(
        settings,
        "UPDATE cookie_profile SET block_count = 2,"
        " blocked_until = now() + interval '1 hour' WHERE name = 'main'",
    )
    # The same file reads no account and keeps the pause.
    await read_accounts(sessionmaker, settings, reader=reader)
    assert block_state()[0] == 2

    (settings.cookies_dir / "main.txt").write_text("# main\n# rotated\n")
    await read_accounts(sessionmaker, settings, reader=reader)
    assert block_state() == (0, None)
    await engine.dispose()


def test_api_cookie_profiles_shows_the_end_of_a_profile_pause_that_holds(settings):
    _sql(
        settings,
        "INSERT INTO cookie_profile (name, seen_at, block_count, blocked_until) VALUES"
        " ('main', now(), 2, '2099-01-01T00:00:00Z'),"
        " ('alt', now(), 1, '2020-01-01T00:00:00Z')",
    )
    with _api(settings) as client:
        assert client.get("/api/cookie-profiles").json() == [
            {
                "name": "alt",
                "account_name": None,
                "account_handle": None,
                "blocked_until": None,
            },
            {
                "name": "main",
                "account_name": None,
                "account_handle": None,
                "blocked_until": "2099-01-01T00:00:00Z",
            },
        ]


LEVEL = "KMNCLUB Premium"
# YouTube's refusal of a higher-tier members-only video. A non-member and a
# lower-tier member get the same text, so it proves nothing about membership.
LEVEL_ERROR = (
    "ERROR: [youtube] m2: This video is available to this channel's members on level:"
    " KMNCLUB Premium (or any higher level). Join this channel to get access to"
    " members-only content and other exclusive perks."
)


def _level_rows(settings, *extra):
    """A channel tab source, and a stored members-only video m2 without a level."""
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES"
        f" ('{VESP}', 'VESPERBELL', 'VESPERBELL [{VESP}]')",
        "INSERT INTO source (id, url, kind, channel_id, enabled, poll_interval_minutes) VALUES"
        f" (1, 'https://www.youtube.com/channel/{VESP}/streams', 'tab', '{VESP}', true, 360)",
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        f" ('m2', '{VESP}', 'members', 'm2', 'pending')",
        *extra,
    )


def _members_listing(*video_ids):
    return {
        "channel_id": VESP,
        "channel": "VESPERBELL",
        "entries": [
            {"id": v, "title": v, "live_status": "was_live", "availability": "subscriber_only"}
            for v in video_ids
        ],
    }


def _memberships(settings):
    return [
        tuple(r)
        for r in _sql_rows(
            settings,
            "SELECT channel_id, profile, is_member FROM membership ORDER BY profile",
        )
    ]


def _levels(settings):
    return dict(
        tuple(r) for r in _sql_rows(settings, "SELECT id, members_level FROM video ORDER BY id")
    )


async def _poll_level_refusal(settings):
    """One poll of source 1 listing m2, with a prober that refuses with the level text."""
    from yt_dlp.utils import DownloadError

    probed = []

    def prober(video_id, cookiefile):
        probed.append((video_id, cookiefile.read_text().removeprefix("# ").strip()))
        raise DownloadError(LEVEL_ERROR)

    engine = make_engine(settings.sqlalchemy_url)
    await _poll(make_sessionmaker(engine), settings, 1, _members_listing("m2"), prober=prober)
    await engine.dispose()
    return probed


@pytest.mark.anyio
async def test_a_level_refusal_keeps_the_previous_membership_result(settings):
    _level_rows(
        settings,
        "INSERT INTO membership (channel_id, profile, is_member, video_id, checked_at) VALUES"
        f" ('{VESP}', 'main', true, 'old', now() - interval '25 hours')",
    )
    settings = _profiles(settings, "main")
    assert await _poll_level_refusal(settings) == [("m2", "main")]
    assert _memberships(settings) == [(VESP, "main", True)]
    assert _levels(settings)["m2"] == LEVEL


@pytest.mark.anyio
async def test_a_level_refusal_records_no_membership_result(settings):
    _level_rows(settings)
    settings = _profiles(settings, "main")
    assert await _poll_level_refusal(settings) == [("m2", "main")]
    assert _memberships(settings) == []
    assert _levels(settings)["m2"] == LEVEL


@pytest.mark.anyio
async def test_a_membership_check_skips_a_video_with_a_known_level(settings):
    _level_rows(
        settings,
        "INSERT INTO video (id, channel_id, type, title, state, members_level) VALUES"
        f" ('m1', '{VESP}', 'members', 'm1', 'pending', '{LEVEL}')",
    )
    settings = _profiles(settings, "main")
    probed = []

    def prober(video_id, cookiefile):
        probed.append(video_id)
        return {"id": video_id, "formats": [{"format_id": "251"}]}

    engine = make_engine(settings.sqlalchemy_url)
    await _poll(make_sessionmaker(engine), settings, 1, _members_listing("m1", "m2"), prober=prober)
    await engine.dispose()
    assert probed == ["m2"]


@pytest.mark.anyio
async def test_a_level_refusal_of_a_download_fails_the_job_and_records_the_level(settings):
    _job_rows(
        settings,
        "UPDATE video SET type = 'members' WHERE id = 'v1'",
        "INSERT INTO membership (channel_id, profile, is_member, checked_at, video_id) VALUES"
        " ('UC1', 'main', true, now(), 'other')",
    )
    settings = _profiles(settings, "main")
    cookies = []
    runner = _Steps(_cookie_step(cookies, _refuse(LEVEL_ERROR)))
    jobs, video = await _run_steps(settings, runner)
    assert cookies == ["main"]
    assert jobs[1].state is JobState.FAILED
    assert video.members_level == LEVEL


@pytest.mark.anyio
async def test_a_replaced_cookie_file_clears_every_video_level(settings):
    from savetube.cookies import read_accounts, record_profiles

    settings = _profiles(settings, "main")
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    async with sessionmaker() as session:
        await record_profiles(session, ["main"], datetime.now(UTC))
        await session.commit()

    def reader(cookiefile):
        return ("vivi kikirara", "@vivikikirara")

    await read_accounts(sessionmaker, settings, reader=reader)
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES"
        f" ('{VESP}', 'V', 'V [{VESP}]'), ('UC1', 'A', 'A [UC1]')",
        "INSERT INTO video (id, channel_id, type, title, state, members_level) VALUES"
        f" ('m1', '{VESP}', 'members', 'm1', 'pending', '{LEVEL}'),"
        " ('m2', 'UC1', 'members', 'm2', 'failed', 'Gold')",
    )

    # The same file keeps the levels.
    await read_accounts(sessionmaker, settings, reader=reader)
    assert _levels(settings) == {"m1": LEVEL, "m2": "Gold"}

    (settings.cookies_dir / "main.txt").write_text("# main\n# rotated\n")
    await read_accounts(sessionmaker, settings, reader=reader)
    assert _levels(settings) == {"m1": None, "m2": None}
    await engine.dispose()
