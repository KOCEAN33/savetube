"""No secret, personal value, request body or exception text reaches a log
line or an error response."""

import asyncio
import io
import logging
import multiprocessing
from datetime import UTC, datetime
from typing import Annotated

import httpx2
import psycopg
import pytest
from fastapi import Body
from fastapi.testclient import TestClient
from pydantic import BaseModel
from test_auth import _client, _login, issuer  # noqa: F401 - issuer is a fixture

from savetube import logs, scan
from savetube.config import Settings
from savetube.integrity import Tools
from savetube.scheduler_api import Requests
from savetube.scheduler_api import create_app as scheduler_app
from savetube.web.app import create_app

SECRET = "s3cret-Value-91"
TOKEN = "AbCd-ef_GH.ij"
WEBHOOK = f"https://discord.com/api/webhooks/1234/{TOKEN}"


@pytest.fixture
def output(monkeypatch):
    """Every line the process writes at DEBUG, as the handler formats it."""
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(logs.LogfmtFormatter())
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [handler])
    monkeypatch.setattr(root, "level", logging.DEBUG)
    monkeypatch.setattr(logging.getLogger("savetube"), "level", logging.NOTSET)
    monkeypatch.setattr(logs, "_secrets", ())
    return buf


def _raised(make):
    try:
        make()
    except BaseException as e:  # noqa: BLE001 - the case under test is any exception
        return e
    pytest.fail("nothing raised")


def _chained():
    try:
        raise ValueError(SECRET)
    except ValueError as e:
        raise RuntimeError(SECRET) from e


def _grouped():
    raise ExceptionGroup(SECRET, [ValueError(SECRET), KeyError(SECRET)])


def _duplicate():
    raise psycopg.errors.UniqueViolation(f"Key (url)=({SECRET}) already exists.")


def _form_field():
    httpx2.Request("POST", "http://x.test/", files={"f": (SECRET, 123)}).read()


def _value():
    raise ValueError(SECRET)


@pytest.mark.parametrize(
    ("make", "error"),
    [
        (_value, "ValueError"),
        (_chained, "RuntimeError: ValueError"),
        (_grouped, "ExceptionGroup(ValueError, KeyError)"),
        (_duplicate, "UniqueViolation 23505"),
        (_form_field, "AttributeError 'int' object has no attribute 'read'"),
    ],
)
def test_an_exception_logs_its_classes_and_stack_without_its_text(output, make, error):
    e = _raised(make)
    log = logging.getLogger("savetube.test")
    logs.emit(log, logging.WARNING, "x.failed", reason=logs.error_text(e))
    logging.getLogger("uvicorn.error").error("Exception in ASGI application", exc_info=e)

    text = output.getvalue()
    assert SECRET not in text
    first, *_ = text.split("\n")
    assert first.endswith(f"reason={logs._value(error)}")
    assert f"error={logs._value(error)}" in text
    assert "test_log_secrets.py" in text


def test_redact_drops_webhook_tokens_url_passwords_emails_and_secrets(monkeypatch):
    monkeypatch.setattr(logs, "_secrets", (SECRET,))
    text = f"{WEBHOOK} postgres://savetube:pw0rd@db.test/x kim@example.com key={SECRET}"
    assert logs.redact(text) == (
        "https://discord.com/api/webhooks/1234/[redacted]"
        " postgres://savetube:[redacted]@db.test/x [email] key=[redacted]"
    )


def test_settings_secrets_name_every_secret():
    settings = Settings(
        database_url="postgres://savetube:pw0rd@db.test/savetube",
        session_secret="sess",
        oidc_client_secret="client",
        discord_webhook_url=WEBHOOK,
    )
    assert sorted(settings.secrets) == sorted(["pw0rd", "sess", "client", WEBHOOK])


def test_a_long_value_is_cut(output):
    logs.emit(logging.getLogger("savetube.test"), logging.INFO, "x.y", agent="a" * 5000)
    [line] = output.getvalue().splitlines()
    value = line.split("agent=", 1)[1]
    assert value == "a" * (logs._MAX_VALUE - 1) + "…"


def _web() -> TestClient:
    settings = Settings(
        public_url="http://testserver", session_secret="test-secret", oidc_client_id="c"
    )
    app = create_app(settings)

    class Shape(BaseModel):
        n: int

    @app.post("/test/raise")
    async def raise_(body: Annotated[dict, Body()]):
        raise ValueError(SECRET)

    @app.post("/test/model", response_model=Shape)
    async def wrong_model():
        return {"n": SECRET}

    @app.post("/test/body")
    async def rejected(body: Shape):
        return {}

    return TestClient(app, raise_server_exceptions=False, cookies={"savetube_session": SECRET})


def test_a_request_with_secrets_leaves_none_in_the_log_or_a_500(output):
    sent = {"headers": {"Authorization": f"Bearer {SECRET}"}}
    with _web() as client:
        raised = client.post("/test/raise", json={"v": SECRET}, **sent)
        model = client.post("/test/model", **sent)
        body = client.post("/test/body", json={"n": SECRET}, **sent)

    assert (raised.status_code, raised.text) == (500, "Internal Server Error")
    assert (model.status_code, model.text) == (500, "Internal Server Error")
    assert body.status_code == 422
    text = output.getvalue()
    assert "event=web.request_failed" in text
    assert SECRET not in text


def _scheduler(monkeypatch, failure):
    async def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(scan, "scan_channel", fail)
    app = scheduler_app(
        Settings(),
        None,
        probes=asyncio.Lock(),
        probe=None,
        tools=Tools(),
        requests=Requests(),
        encodes=asyncio.Lock(),
        moves=asyncio.Lock(),
        lister=None,
        prober=None,
        listings=asyncio.Semaphore(1),
    )
    return TestClient(app)


def test_a_failed_channel_scan_answers_a_fixed_message(monkeypatch, output):
    with _scheduler(monkeypatch, scan.ScanFailed(f"ERROR: {SECRET} at /archive/x")) as client:
        r = client.post("/channel-scan", json={"url": "https://www.youtube.com/@a"})

    assert r.status_code == 502
    assert r.json() == {"detail": "scanning the channel failed"}
    assert "event=scan.failed" in output.getvalue()
    assert SECRET not in output.getvalue()


def test_a_login_and_a_refusal_log_the_subject_without_email_or_groups(issuer, output):  # noqa: F811 - the fixture
    with _client() as client:
        _login(client, issuer, ["savetube-admin", "secret-team"])
    with _client() as client:
        _login(client, issuer, ["secret-team"])

    text = output.getvalue()
    assert "event=auth.login sub=u1" in text
    assert "event=auth.refused sub=u1 lacks=savetube-admin" in text
    assert "k@example.test" not in text and "secret-team" not in text


def test_a_secret_holding_a_shorter_secret_is_redacted_whole(output):
    logs.configure("INFO", ["abc", "abcdef"])
    assert logs.redact("key abcdef") == "key [redacted]"


def test_redact_drops_a_versioned_webhook_token_and_a_password_without_a_user():
    text = f"https://discord.com/api/v10/webhooks/1234/{TOKEN} redis://:pw0rd@cache.test/0"
    assert logs.redact(text) == (
        "https://discord.com/api/v10/webhooks/1234/[redacted] redis://:[redacted]@cache.test/0"
    )


def test_settings_secrets_hold_both_forms_of_a_percent_encoded_password():
    settings = Settings(database_url="postgres://savetube:p%40ss%2Fw@db.test/savetube")
    assert {"p%40ss%2Fw", "p@ss/w"} <= set(settings.secrets)


def test_clip_redacts_before_it_cuts(monkeypatch):
    monkeypatch.setattr(logs, "_secrets", (SECRET,))
    ends = f"a long reason then {SECRET}"
    starts = f"{SECRET} then a long reason"
    assert logs.clip(ends, len(ends) - 3) == "a long reason then [redacted]"[: len(ends) - 3]
    assert (
        logs.clip(starts, len(starts) - 3, tail=True)
        == ("[redacted] then a long reason"[-(len(starts) - 3) :])
    )


@pytest.mark.anyio
async def test_a_failed_pause_check_logs_the_error_class_without_its_sql(monkeypatch, output):
    from sqlalchemy.exc import OperationalError

    from savetube.jobs import guards

    def sessionmaker():
        raise OperationalError("SELECT paused WHERE key = %(k)s", {"k": SECRET}, Exception())

    monkeypatch.setattr(guards, "PAUSE_POLL_SECONDS", 0.01)
    work = asyncio.sleep(0.05, "done")
    assert await guards._unless_paused(sessionmaker, 1, datetime.now(UTC), work) == "done"

    text = output.getvalue()
    assert "event=job.pause_check_failed reason=OperationalError\n" in text
    assert SECRET not in text


def test_the_download_child_redacts_the_secrets_it_is_given(monkeypatch, output, capfd, tmp_path):
    from savetube.jobs import runners

    def leak(url, params, send):
        logging.getLogger("savetube.test").warning("token=%s", SECRET)
        return {}

    monkeypatch.setattr(runners, "logged_download", leak)
    monkeypatch.setattr(runners.signal, "signal", lambda *args: None)
    _, send = multiprocessing.Pipe(duplex=False)

    runners._child("u", {}, str(tmp_path / "out.json"), "INFO", {}, send, (SECRET,))

    err = capfd.readouterr().err
    assert 'msg="token=[redacted]"' in err
    assert SECRET not in err
