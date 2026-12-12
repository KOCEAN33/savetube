from datetime import UTC, datetime

import pytest
from conftest import ADMIN_URL, _profiles, _sql
from prometheus_client import REGISTRY

from savetube.db import make_engine, make_sessionmaker
from savetube.metrics import refresh

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="SAVETUBE_TEST_DATABASE_URL unset")


def _jobs(kind, state):
    return REGISTRY.get_sample_value("savetube_jobs", {"kind": kind, "state": state})


def _account_read(profile):
    return REGISTRY.get_sample_value(
        "savetube_cookie_account_read_timestamp_seconds", {"profile": profile}
    )


@pytest.mark.anyio
async def test_metrics_count_jobs_by_kind_and_state_and_time_each_profiles_last_account_read(
    settings,
):
    settings = _profiles(settings, "alt", "main")
    _sql(
        settings,
        "INSERT INTO channel (id, name, dir_name) VALUES ('UC1', 'A', 'A [UC1]')",
        "INSERT INTO video (id, channel_id, type, title, state) VALUES"
        " ('v1', 'UC1', 'videos', 't', 'pending'), ('v2', 'UC1', 'videos', 't', 'pending'),"
        " ('v3', 'UC1', 'videos', 't', 'failed'), ('v4', 'UC1', 'lives', 't', 'downloading')",
        "INSERT INTO job (id, kind, state, video_id, attempts) VALUES"
        " (1, 'archive', 'queued', 'v1', 0), (2, 'archive', 'queued', 'v2', 0),"
        " (3, 'archive', 'failed', 'v3', 1), (4, 'record', 'running', 'v4', 1)",
        # main read its account; alt's last read failed; gone has no file any more.
        "INSERT INTO cookie_profile (name, seen_at, account_digest, account_checked_at) VALUES"
        " ('main', now(), 'd1', '2026-12-01 00:00:00+00'),"
        " ('alt', now(), NULL, '2026-12-02 00:00:00+00'),"
        " ('gone', now(), 'd2', '2026-11-01 00:00:00+00')",
    )
    engine = make_engine(settings.sqlalchemy_url)
    await refresh(make_sessionmaker(engine), settings)
    await engine.dispose()

    assert _jobs("archive", "queued") == 2
    assert _jobs("archive", "failed") == 1
    assert _jobs("record", "running") == 1
    assert _jobs("archive", "succeeded") == 0
    assert _jobs("replace", "queued") == 0
    assert _account_read("main") == datetime(2026, 12, 1, tzinfo=UTC).timestamp()
    assert _account_read("alt") is None
    assert _account_read("gone") is None
