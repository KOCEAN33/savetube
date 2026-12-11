"""Secrets and exception text stay out of the log lines and error responses
of routes and loops that touch the database."""

import httpx2
import pytest
from conftest import ADMIN_URL, _api, _sql
from test_db_delete_video import _delete, _stored
from test_db_notify import _notify, _recording
from test_log_secrets import SECRET, TOKEN, WEBHOOK, output  # noqa: F401 - output is a fixture
from yt_dlp.utils import DownloadError

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="SAVETUBE_TEST_DATABASE_URL unset")

CHANNEL = "https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv"


@pytest.mark.anyio
async def test_a_failed_discord_post_logs_its_error_class_only(settings, output):  # noqa: F811 - the fixture
    _recording(settings, state="missed", miss_reason="ended_before_detection")

    async def refused(url, text):
        raise httpx2.ConnectError(f"{url} refused {SECRET}", request=httpx2.Request("POST", url))

    await _notify(settings, refused, url=WEBHOOK)

    text = output.getvalue()
    assert "event=notify.failed kind=record_failed key=7 error=ConnectError\n" in text
    assert SECRET not in text and TOKEN not in text


def test_a_failed_playlist_listing_answers_a_fixed_message(settings, output):  # noqa: F811 - the fixture
    def fail(url, limit):
        raise DownloadError(f"ERROR: {SECRET}")

    with _api(settings, fail) as client:
        r = client.post("/api/channel-playlists", json={"url": CHANNEL})

    assert r.status_code == 502
    assert r.json() == {"detail": "listing the playlists failed"}
    assert "event=scan.failed" in output.getvalue()
    assert SECRET not in output.getvalue()


def test_a_delete_refused_for_a_path_outside_the_archive_answers_no_path(settings, monkeypatch):
    _stored(settings, dir_path="../outside")

    r, *_ = _delete(settings, monkeypatch)

    assert r.status_code == 409
    assert r.json() == {"detail": "a stored path lies outside the archive"}


def test_a_stored_error_answers_without_its_webhook_token(settings):
    _sql(
        settings,
        "INSERT INTO source (id, url, kind, enabled, poll_interval_minutes, last_error)"
        f" VALUES (1, '{CHANNEL}/videos', 'tab', true, 360, 'HTTPStatusError: 404 for {WEBHOOK}')",
    )

    with _api(settings) as client:
        [source] = client.get("/api/sources").json()

    assert source["last_error"].endswith("404 for https://discord.com/api/webhooks/1234/[redacted]")
