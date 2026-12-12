import asyncio
import multiprocessing
import time

import pytest

from savetube import jobs
from savetube.jobs import pump_progress, runners, youtube_block
from savetube.web.api import job_reason
from savetube.ytdl import network_error


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_the_pump_writes_the_latest_progress_at_most_once_per_interval():
    receive, send = multiprocessing.get_context("spawn").Pipe(duplex=False)
    written = []

    async def report(progress):
        written.append(progress)

    for pct in (1.0, 2.0, 3.0):
        send.send({"pct": pct})
    pump = asyncio.create_task(pump_progress(receive, report, every=0.3))
    await asyncio.sleep(0.1)
    # The first update is written at once, the rest wait for the interval.
    assert written == [{"pct": 1.0}]
    send.send({"pct": 4.0})
    send.close()
    await asyncio.wait_for(pump, 2)
    # The child's exit closes the pipe, and the last update still reaches the row.
    assert written == [{"pct": 1.0}, {"pct": 4.0}]
    receive.close()


@pytest.mark.anyio
async def test_the_pump_passes_every_event_in_order_and_ends_when_the_child_does():
    receive, send = multiprocessing.get_context("spawn").Pipe(duplex=False)
    written = []

    async def report(message):
        written.append(message)

    chosen = {"event": "format", "format_id": "137+140"}
    stream = {"event": "stream", "format_id": "137", "size": 10, "expected": 10}
    send.send(chosen)
    send.send({"pct": 1.0})
    send.send({"pct": 2.0})
    send.send(stream)
    send.close()
    # A long interval: the closed pipe must not wait for it.
    await asyncio.wait_for(pump_progress(receive, report, every=30), 2)
    # Events are never dropped for a newer progress update. Progress is.
    assert written == [chosen, stream, {"pct": 2.0}]
    receive.close()


@pytest.mark.anyio
async def test_a_failed_write_does_not_stop_the_pump():
    receive, send = multiprocessing.get_context("spawn").Pipe(duplex=False)
    calls = []

    async def report(progress):
        calls.append(progress)
        raise OSError("database gone")

    send.send({"pct": 1.0})
    send.close()
    await asyncio.wait_for(pump_progress(receive, report, every=0.05), 2)
    assert calls == [{"pct": 1.0}]
    receive.close()


@pytest.mark.parametrize(
    ("message", "block"),
    [
        ("DownloadError: ERROR: [youtube] v1: Sign in to confirm you’re not a bot.", True),
        ("ERROR: [youtube] v1: Sign in to confirm you're not a bot. Use --cookies", True),
        ("ERROR: unable to download video data: HTTP Error 429: Too Many Requests", True),
        ("ERROR: unable to download video data: HTTP Error 403: Forbidden", False),
        ("ERROR: [youtube] v1: Video unavailable. This video is not a bot test", False),
    ],
)
def test_a_youtube_block_is_the_bot_check_or_429(message, block):
    assert youtube_block(message) is block


@pytest.mark.parametrize(
    ("message", "network"),
    [
        (
            "DownloadError: ERROR: \r[download] Got error: HTTPSConnectionPool("
            "host='rr7---sn-3u-bh2zl.googlevideo.com', port=443): Read timed out."
            " (read timeout=20.0)",
            True,
        ),
        (
            "DownloadError: ERROR: \r[download] Got error:"
            " 4392287 bytes read, 5689076 more expected",
            True,
        ),
        ("ERROR: [download] Got error: [Errno 54] Connection reset by peer", True),
        ("ERROR: Remote end closed connection without response", True),
        ("ERROR: IncompleteRead(1024 bytes read, 2048 more expected)", True),
        (
            "ERROR: [download] Got error: HTTPSConnection(host='x', port=443):"
            " Failed to establish a new connection: [Errno 101] Network is unreachable",
            True,
        ),
        ("ERROR: [download] Got error: [Errno 61] Connection refused", True),
        ("ERROR: [download] Got error: The read operation timed out", True),
        ("ERROR: unable to download video data: HTTP Error 403: Forbidden", False),
        ("ERROR: [youtube] v1: Requested format is not available", False),
        ("ERROR: 4392287 bytes read", False),
    ],
)
def test_a_network_error_is_a_dropped_or_timed_out_connection(message, network):
    assert network_error(message) is network


@pytest.mark.parametrize(
    ("log_tail", "reason"),
    [
        # Production log tails, video ids kept.
        (
            "DownloadError: ERROR: [youtube] LflYydfdhT4: Sign in to confirm you’re not a bot."
            " Use --cookies-from-browser or --cookies for the authentication.",
            "blocked by YouTube",
        ),
        ("blocked by YouTube: ERROR: HTTP Error 429: Too Many Requests", "blocked by YouTube"),
        (
            "DownloadError: ERROR: \r[download] Got error: HTTPSConnectionPool(host='rr7"
            "---sn-3u-bh2zl.googlevideo.com', port=443): Read timed out. (read timeout=20.0)",
            "network error",
        ),
        (
            "DownloadError: ERROR: \r[download] Got error:"
            " 4392287 bytes read, 5689076 more expected",
            "network error",
        ),
        (
            "DownloadError: ERROR: \r[download] Got error: HTTPSConnection(host='x', port=443):"
            " Failed to establish a new connection: [Errno 101] Network is unreachable",
            "network error",
        ),
        (
            "DownloadError: ERROR: unable to download video data: HTTP Error 403: Forbidden",
            "unable to download video data: HTTP Error 403: Forbidden",
        ),
        (
            "DownloadError: ERROR: [youtube] a-b_1: Video unavailable. This video is private",
            "Video unavailable. This video is private",
        ),
        ("worker stopped during the download", "worker stopped"),
        ("worker shut down during the download", "worker shut down"),
        (
            "no cookie profile is a confirmed member of the channel",
            "members-only, no member cookie profile",
        ),
        (
            "DownloadError: ERROR: [youtube] v1: Join this channel to get access to"
            " members-only content like this video, and other exclusive perks.",
            "members-only, no member cookie profile",
        ),
        # A recording that waited on a stream, as savetube.ytdl.download raises it.
        (
            "DownloadError: [youtube] This video is available to this channel's members on"
            " level: KMNCLUB Premium (or any higher level). Join this channel to get access to"
            " members-only content and other exclusive perks.",
            "members-only, needs membership level KMNCLUB Premium",
        ),
        (
            "DownloadError: ERROR: [youtube] v1: This video is available to this channel's"
            " members on level: つな友 (or any higher level). Join this channel to get access to"
            " members-only content and other exclusive perks.",
            "members-only, needs membership level つな友",
        ),
        (
            "integrity check failed: size 137: 100 bytes, expected 200",
            "integrity check failed: size",
        ),
        (None, None),
        ("", None),
    ],
)
def test_a_job_reason_is_one_plain_line_of_its_log_tail(log_tail, reason):
    assert job_reason(log_tail) == reason


def test_a_long_job_reason_is_cut_to_one_short_line():
    reason = job_reason("ERROR: " + "word " * 100)
    assert len(reason) == 120 and reason.startswith("word word") and reason.endswith("...")


def test_the_child_sends_the_merge_step_when_the_merger_starts(monkeypatch):
    def download(url, params, on_format):
        [hook] = params["postprocessor_hooks"]
        hook({"status": "started", "postprocessor": "FFmpegFixupM3u8"})
        hook({"status": "started", "postprocessor": "Merger"})
        hook({"status": "finished", "postprocessor": "Merger"})
        return {}

    monkeypatch.setattr(runners, "download", download)
    sent = []
    jobs.logged_download("u", {}, sent.append)
    assert sent == [{"step": "merging"}]


def _hook_dict(format_id, done):
    return {
        "status": "downloading",
        "downloaded_bytes": done,
        "info_dict": {"format_id": format_id},
    }


@pytest.mark.anyio
async def test_a_recording_reports_the_bytes_and_sizes_of_every_stream(monkeypatch, tmp_path):
    # A live from start downloads its video and audio streams at once, so
    # their progress interleaves in one hook.
    def download(url, params, on_format):
        on_format({"format_id": "299+140"})
        [hook] = params["progress_hooks"]
        hook(_hook_dict("299", 100))
        hook(_hook_dict("140", 10))
        hook(_hook_dict("299", 300))
        stream = tmp_path / "v1.f299"
        stream.write_bytes(b"12345")
        hook({**_hook_dict("299", 300), "status": "finished", "filename": str(stream)})
        return {"id": "v1"}

    monkeypatch.setattr(runners, "download", download)
    monkeypatch.setattr(runners, "PROGRESS_SEND_SECONDS", 0)
    written = []

    async def report(message):
        written.append(message)

    info = await asyncio.wait_for(runners.in_process("u", {}, report), 5)
    assert info == {"id": "v1"}
    # The format pin serves an archive download only.
    events = [m for m in written if "event" in m]
    assert events == [{"event": "stream", "format_id": "299", "size": 5, "expected": None}]
    assert written[-1]["done"] == 310
    assert written[-1]["total"] is None


@pytest.mark.anyio
async def test_a_recording_sums_the_speed_of_its_streams_and_has_no_pct(monkeypatch):
    def download(url, params, on_format):
        on_format({"format_id": "299+140"})
        [hook] = params["progress_hooks"]
        hook({**_hook_dict("299", 100), "speed": 1000.0})
        hook({**_hook_dict("140", 10), "speed": 100.0})
        return {"id": "v1"}

    monkeypatch.setattr(runners, "download", download)
    monkeypatch.setattr(runners, "PROGRESS_SEND_SECONDS", 0)
    written = []

    async def report(message):
        written.append(message)

    await asyncio.wait_for(runners.in_process("u", {}, report), 5)
    assert written[-1]["speed"] == 1100.0
    assert written[-1]["pct"] is None


@pytest.mark.anyio
async def test_a_recording_writes_its_progress_at_most_every_5_seconds(monkeypatch):
    def download(url, params, on_format):
        on_format({"format_id": "299"})
        [hook] = params["progress_hooks"]
        for done in range(1, 21):
            hook(_hook_dict("299", done))
            time.sleep(0.01)
        return {"id": "v1"}

    monkeypatch.setattr(runners, "download", download)
    monkeypatch.setattr(runners, "PROGRESS_SEND_SECONDS", 0)
    written = []

    async def report(message):
        written.append(message)

    await asyncio.wait_for(runners.in_process("u", {}, report), 5)
    # A fraction of a second of progress: the first update at once, the last at the end.
    assert [m["done"] for m in written] == [1, 20]
