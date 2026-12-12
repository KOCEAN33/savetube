import pytest
import sqlalchemy as sa
from conftest import (
    ADMIN_URL,
    _api,
    _cancel,
    _events,
    _fields,
    _finished,
    _home,
    _job_rows,
    _no_probe,
    _run_steps,
    _sql,
    _Steps,
)

from savetube.db import make_engine, make_sessionmaker
from savetube.db.models import (
    Job,
    JobState,
    Video,
    VideoState,
)

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="SAVETUBE_TEST_DATABASE_URL unset")


def _staging(settings):
    return settings.model_copy(update={"staging_root": settings.archive_root.parent / "staging"})


@pytest.mark.anyio
async def test_a_staged_download_waits_on_staging_outside_the_tree(settings):
    _job_rows(settings, "UPDATE channel SET format = 'wa'")
    staged = _staging(settings)
    runner = _Steps(_finished())

    jobs, video = await _run_steps(staged, runner)

    assert _home(runner.calls[0]) == staged.staging_root / "incoming" / "v1"
    assert jobs[1].state is JobState.SUCCEEDED
    assert (video.state, video.size_bytes) == (VideoState.STAGED, 5)
    assert (staged.staging_root / "ready" / "v1" / "v1.webm").read_bytes() == b"m" * 5
    assert video.dir_path and not (settings.archive_root / video.dir_path).exists()


@pytest.mark.anyio
async def test_poll_counts_a_staged_video_as_stored(settings):
    from savetube.poll import poll_source

    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES ('UC1', 'Chan', 'Chan [UC1]')",
        "INSERT INTO source (id, url, kind, enabled, poll_interval_minutes) VALUES"
        " (1, 'https://www.youtube.com/@chan/videos', 'tab', true, 360)",
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        " ('done', 'UC1', 'videos', 'd', 'staged')",
    )
    listing = {
        "channel_id": "UC1",
        "channel": "Chan",
        "uploader_id": "@chan",
        "entries": [{"id": "done", "title": "Done"}],
    }
    engine = make_engine(settings.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    await poll_source(
        sessionmaker, 1, settings, lister=lambda url, c: listing, cancel=_cancel, prober=_no_probe
    )
    async with sessionmaker() as session:
        assert list(await session.scalars(sa.select(Job))) == []
        assert (await session.get(Video, "done")).state is VideoState.STAGED
    await engine.dispose()


def _staged_rows(settings, *, waited="2 hours", files=True, extra=()):
    """Video s1, staged `waited` ago, with its files in the ready directory."""
    staged = _staging(settings)
    staged.staging_root.mkdir(parents=True)
    if files:
        ready = staged.staging_root / "ready" / "s1"
        ready.mkdir(parents=True)
        (ready / "s1.mkv").write_bytes(b"x" * 10)
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES ('UC1', 'A', 'A [UC1]')",
        "INSERT INTO video (id, channel_id, type, title, state, dir_path, size_bytes,"
        " completed_at) VALUES ('s1', 'UC1', 'videos', 't', 'staged',"
        f" 'A [UC1]/videos/t [s1]', 10, now() - interval '{waited}')",
        *extra,
    )
    return staged


async def _move(staged, *, requested=False):
    from savetube.staging import move_staged

    engine = make_engine(staged.sqlalchemy_url)
    sessionmaker = make_sessionmaker(engine)
    await move_staged(sessionmaker, staged, requested=requested)
    async with sessionmaker() as session:
        video = await session.get(Video, "s1")
    await engine.dispose()
    return video


@pytest.mark.anyio
async def test_the_mover_moves_staged_videos_into_the_tree_after_an_idle_hour(settings, caplog):
    import logging

    staged = _staged_rows(settings)
    with caplog.at_level(logging.INFO, logger="savetube"):
        video = await _move(staged)

    assert video.state is VideoState.COMPLETE
    assert (settings.archive_root / "A [UC1]/videos/t [s1]/s1.mkv").read_bytes() == b"x" * 10
    assert not (staged.staging_root / "ready" / "s1").exists()
    assert list(settings.incoming_root.iterdir()) == []
    [start] = _events(caplog, "staging.move")
    assert (_fields(start)["reason"], _fields(start)["count"]) == ("idle", 1)
    assert len(_events(caplog, "staging.moved")) == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("waited", "extra"),
    [
        ("5 minutes", ()),
        (
            "2 hours",
            (
                "INSERT INTO job (kind, state, video_id, attempts)"
                " VALUES ('archive', 'running', 's1', 1)",
            ),
        ),
    ],
    ids=["recent", "downloading"],
)
async def test_the_mover_waits_while_the_batch_is_small(settings, waited, extra):
    staged = _staged_rows(settings, waited=waited, extra=extra)

    video = await _move(staged)

    assert video.state is VideoState.STAGED
    assert (staged.staging_root / "ready" / "s1" / "s1.mkv").is_file()
    assert not (settings.archive_root / "A [UC1]").exists()


@pytest.mark.anyio
async def test_the_mover_finishes_a_move_cut_off_after_the_rename(settings):
    staged = _staged_rows(settings, files=False)
    final = settings.archive_root / "A [UC1]/videos/t [s1]"
    final.mkdir(parents=True)
    (final / "s1.mkv").write_bytes(b"x" * 10)

    video = await _move(staged)

    assert video.state is VideoState.COMPLETE
    assert (final / "s1.mkv").is_file()


@pytest.mark.anyio
async def test_the_mover_requeues_a_staged_video_whose_files_are_gone(settings, caplog):
    import logging

    staged = _staged_rows(settings, files=False)
    with caplog.at_level(logging.INFO, logger="savetube"):
        video = await _move(staged)

    assert video.state is VideoState.PENDING
    assert len(_events(caplog, "staging.missing")) == 1


@pytest.mark.anyio
async def test_the_mover_touches_nothing_while_staging_is_unmounted(settings, caplog):
    import logging
    import shutil

    staged = _staged_rows(settings, files=False)
    shutil.rmtree(staged.staging_root)
    with caplog.at_level(logging.INFO, logger="savetube"):
        video = await _move(staged)

    assert video.state is VideoState.STAGED
    assert len(_events(caplog, "staging.unmounted")) == 1


@pytest.mark.anyio
async def test_the_mover_moves_a_video_of_a_channel_directory_that_starts_with_a_dot(settings):
    staged = _staged_rows(settings)
    _sql(
        settings,
        "UPDATE channel SET dir_name = '.hack [UC1]'",
        "UPDATE video SET dir_path = '.hack [UC1]/videos/t [s1]' WHERE id = 's1'",
    )

    video = await _move(staged)

    assert video.state is VideoState.COMPLETE
    assert (settings.archive_root / ".hack [UC1]/videos/t [s1]/s1.mkv").is_file()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case",
    [
        "channel_dir",
        "type_dir",
        "dotdot",
        "absolute",
        "symlink_out",
        "symlink_in",
        "other_video",
        "originals",
        "incoming",
    ],
)
async def test_the_mover_refuses_a_dir_path_that_is_not_the_videos_directory(
    settings, tmp_path, caplog, case
):
    import logging

    outside = tmp_path / "outside"
    outside.mkdir()
    root = settings.archive_root
    (root / "B [UC1]").mkdir(parents=True)
    (root / "B [UC1]" / "videos").symlink_to(outside)
    (root / "A [UC1]" / "lives").mkdir(parents=True)
    (root / "C [UC1]").mkdir()
    (root / "C [UC1]" / "videos").symlink_to(root / "A [UC1]" / "lives")
    dir_path = {
        "channel_dir": "A [UC1]",
        "type_dir": "A [UC1]/videos",
        "dotdot": "A [UC1]/../escaped",
        "absolute": str(outside / "s1"),
        "symlink_out": "B [UC1]/videos/t [s1]",
        "symlink_in": "C [UC1]/videos/t [s1]",
        "other_video": "A [UC1]/videos/t [s9]",
        "originals": ".originals/s1/x",
        "incoming": ".incoming/1/x",
    }[case]
    staged = _staged_rows(settings)
    _sql(settings, f"UPDATE video SET dir_path = '{dir_path}' WHERE id = 's1'")
    before = sorted(root.rglob("*"))

    with caplog.at_level(logging.INFO, logger="savetube"):
        video = await _move(staged)

    assert video.state is VideoState.STAGED
    assert (staged.staging_root / "ready" / "s1" / "s1.mkv").is_file()
    assert sorted(root.rglob("*")) == before
    assert list(outside.iterdir()) == [] and not (root / "escaped").exists()
    [line] = _events(caplog, "staging.refused")
    assert _fields(line)["video"] == "s1"


@pytest.mark.anyio
async def test_the_mover_refuses_a_ready_directory_that_leads_out_of_staging(
    settings, tmp_path, caplog
):
    import logging

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "s1.mkv").write_bytes(b"o" * 10)
    staged = _staged_rows(settings, files=False)
    ready = staged.staging_root / "ready" / "s1"
    ready.parent.mkdir()
    ready.symlink_to(outside)

    with caplog.at_level(logging.INFO, logger="savetube"):
        video = await _move(staged)

    assert video.state is VideoState.STAGED
    assert not (settings.archive_root / "A [UC1]").exists()
    assert not any(settings.incoming_root.glob("*"))
    assert ready.is_symlink() and [p.name for p in outside.iterdir()] == ["s1.mkv"]
    [line] = _events(caplog, "staging.refused")
    assert (line.levelno, _fields(line)["video"]) == (logging.ERROR, "s1")


@pytest.mark.anyio
async def test_switching_staging_on_downloads_again_from_zero_and_old_parts_go_after_7_days(
    settings,
):
    import os
    import time

    from savetube.jobs import clean_incoming

    _job_rows(settings, "UPDATE channel SET format = 'wa'")
    old = settings.incoming_root / "v1"
    (old / ".tmp").mkdir(parents=True)
    (old / ".tmp" / "v1.f251.webm.part").write_bytes(b"x" * 2048)
    staged = _staging(settings)
    finished = _finished()
    found = []

    async def step(params, report):
        found.extend(_home(params).rglob("*"))
        return await finished(params, report)

    runner = _Steps(step)
    jobs, video = await _run_steps(staged, runner)

    assert _home(runner.calls[0]) == staged.staging_root / "incoming" / "v1"
    assert found == [] and video.state is VideoState.STAGED
    assert (old / ".tmp" / "v1.f251.webm.part").stat().st_size == 2048

    async def clean():
        engine = make_engine(staged.sqlalchemy_url)
        await clean_incoming(make_sessionmaker(engine), staged)
        await engine.dispose()

    await clean()
    assert old.is_dir()
    week = time.time() - 8 * 86400
    for p in (old / ".tmp" / "v1.f251.webm.part", old / ".tmp", old):
        os.utime(p, (week, week))
    await clean()
    assert not old.exists()


def test_api_counts_the_videos_waiting_on_staging(settings):
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES ('UC1', 'A', 'A [UC1]')",
        "INSERT INTO video (id, channel_id, type, title, state, size_bytes) VALUES"
        " ('s1', 'UC1', 'videos', 't', 'staged', 10), ('s2', 'UC1', 'videos', 't', 'staged', 5),"
        " ('c1', 'UC1', 'videos', 't', 'complete', 100)",
    )
    with _api(settings) as client:
        assert client.get("/api/staging").json() == {"count": 2, "bytes": 15}


@pytest.mark.anyio
async def test_a_move_request_moves_a_small_batch_during_a_download(settings, caplog):
    import logging

    staged = _staged_rows(
        settings,
        waited="5 minutes",
        extra=(
            "INSERT INTO job (kind, state, video_id, attempts)"
            " VALUES ('archive', 'running', 's1', 1)",
        ),
    )
    with caplog.at_level(logging.INFO, logger="savetube"):
        video = await _move(staged, requested=True)

    assert video.state is VideoState.COMPLETE
    [start] = _events(caplog, "staging.move")
    assert _fields(start)["reason"] == "manual"
