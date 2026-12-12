import asyncio
import contextlib

import pytest

from savetube import scheduler
from savetube.config import Settings

# The loops scheduler.run starts besides the staging move. Each is faked to do nothing.
_OTHER_STEPS = [
    "sample_storage",
    "record_profiles",
    "read_accounts",
    "poll_sources",
    "dispatch_archives",
    "reclaim",
    "clean_incoming",
    "clean_database",
    "format_watch",
    "reencode",
    "detect_lives",
    "recorders",
]


async def _settle():
    """Lets every ready task run, so a step that would run again has run."""
    for _ in range(20):
        await asyncio.sleep(0)


@pytest.mark.anyio
async def test_the_staging_loop_moves_at_once_on_a_request_and_again_for_one_made_during_a_move(
    monkeypatch, tmp_path
):
    created = []
    moves = []
    third = asyncio.Event()

    async def nothing(*args, **kwargs):
        pass

    async def serve(api, port):
        await asyncio.Event().wait()

    def create_app(settings, sessionmaker, **kwargs):
        created.append(kwargs["requests"])

    async def move_staged(sessionmaker, settings, *, requested=False):
        moves.append(requested)
        if len(moves) == 2:
            # The user asks again while this move runs.
            created[0].ask_move()
        if len(moves) == 3:
            third.set()

    for name in _OTHER_STEPS:
        monkeypatch.setattr(scheduler, name, nothing)
    monkeypatch.setattr(scheduler, "move_staged", move_staged)
    monkeypatch.setattr(scheduler, "default_sessionmaker", lambda: None)
    monkeypatch.setattr(scheduler.scheduler_api, "create_app", create_app)
    monkeypatch.setattr(scheduler.scheduler_api, "serve", serve)
    monkeypatch.setattr(scheduler.app, "open_async", contextlib.nullcontext)
    settings = Settings(database_url="postgres://x@127.0.0.1/x", staging_root=tmp_path)
    run = asyncio.create_task(scheduler.run(settings))
    try:
        await _settle()
        assert moves == [False]
        created[0].ask_move()
        await asyncio.wait_for(third.wait(), 5)
        await _settle()
        assert moves == [False, True, True]
    finally:
        run.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await run


@pytest.mark.anyio
@pytest.mark.parametrize("in_cluster", [False, True])
async def test_the_recorder_loop_runs_only_inside_a_cluster(monkeypatch, in_cluster):
    ticks = []

    async def nothing(*args, **kwargs):
        pass

    async def recorders(settings):
        ticks.append(settings)

    async def serve(api, port):
        await asyncio.Event().wait()

    for name in _OTHER_STEPS:
        monkeypatch.setattr(scheduler, name, nothing)
    monkeypatch.setattr(scheduler, "recorders", recorders)
    monkeypatch.setattr(scheduler, "default_sessionmaker", lambda: None)
    monkeypatch.setattr(scheduler.scheduler_api, "create_app", lambda *a, **k: None)
    monkeypatch.setattr(scheduler.scheduler_api, "serve", serve)
    monkeypatch.setattr(scheduler.app, "open_async", contextlib.nullcontext)
    if in_cluster:
        monkeypatch.setenv("KUBERNETES_SERVICE_HOST", "10.96.0.1")
    else:
        monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
    run = asyncio.create_task(scheduler.run(Settings(database_url="postgres://x@127.0.0.1/x")))
    try:
        await _settle()
        assert len(ticks) == (1 if in_cluster else 0)
    finally:
        run.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await run


# A scheduler API with one route that answers after the seconds it is given.
_SERVE_SLOW = """
import asyncio
import sys

from fastapi import FastAPI

from savetube.scheduler_api import serve

app = FastAPI()


@app.get("/slow")
async def slow(seconds: float):
    print("started", flush=True)
    await asyncio.sleep(seconds)
    return {"slept": seconds}


asyncio.run(serve(app, int(sys.argv[1])))
"""


def _free_port() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _sigterm_during_a_request(tmp_path, seconds):
    """Serves the scheduler API in its own process, sends SIGTERM while a
    request of `seconds` runs, and returns the exit code, the seconds from the
    signal to the exit, and the request's (status, body) or its error."""
    import signal
    import socket
    import subprocess
    import sys
    import threading
    import time
    import urllib.request

    script = tmp_path / "serve_slow.py"
    script.write_text(_SERVE_SLOW)
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, str(script), str(port)], stdout=subprocess.PIPE, text=True
    )
    try:
        deadline = time.monotonic() + 20
        while True:
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            assert proc.poll() is None and time.monotonic() < deadline, "server never listened"
            time.sleep(0.05)
        answer = {}

        def ask():
            url = f"http://127.0.0.1:{port}/slow?seconds={seconds}"
            try:
                with urllib.request.urlopen(url, timeout=30) as r:
                    answer["result"] = (r.status, r.read())
            except OSError as e:
                answer["result"] = e

        asker = threading.Thread(target=ask)
        asker.start()
        assert proc.stdout.readline() == "started\n"
        signalled = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        code = proc.wait(timeout=30)
        took = time.monotonic() - signalled
        asker.join(30)
        return code, took, answer["result"]
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_on_sigterm_the_scheduler_api_finishes_a_running_request_then_dies_of_the_signal(
    tmp_path,
):
    import signal

    code, _, result = _sigterm_during_a_request(tmp_path, 1)
    assert result == (200, b'{"slept":1.0}')
    assert code == -signal.SIGTERM


def test_on_sigterm_the_scheduler_api_waits_at_most_five_seconds_for_a_running_request(tmp_path):
    import signal

    code, took, result = _sigterm_during_a_request(tmp_path, 60)
    assert 4.5 <= took < 8
    assert isinstance(result, OSError)
    assert code == -signal.SIGTERM
