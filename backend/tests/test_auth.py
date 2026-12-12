import base64
import logging
import time
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from conftest import _events, _fields
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey

from savetube.config import Settings
from savetube.web.app import create_app
from savetube.web.auth import SESSION_COOKIE, InternalRoute

ISSUER = "https://issuer.test"
INTERNAL = "http://zitadel.test:8080"
CLIENT_ID = "1234"
KEY = RSAKey.generate_key(2048, parameters={"kid": "k1", "use": "sig", "alg": "RS256"})


def _id_token(nonce: str) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": "u1",
        "aud": CLIENT_ID,
        "iat": now,
        "exp": now + 300,
        "nonce": nonce,
        "name": "Kim",
    }
    return jwt.encode({"alg": "RS256", "kid": "k1"}, claims, KEY)


def _addressed(request: httpx2.Request) -> str:
    # The issuer URL a request names by its Host header, so a request routed to
    # the internal address still finds its route.
    return f"https://{request.headers['host']}{request.url.path}"


class FakeIssuer:
    """Answers the outbound httpx2 calls Authlib makes. TestClient's own transport is untouched."""

    def __init__(self):
        self.routes: dict[tuple[str, str], object] = {}
        self.requests: list[httpx2.Request] = []

    def respond(self, method: str, path: str, json: object) -> None:
        self.routes[(method, f"{ISSUER}{path}")] = json

    def last(self, method: str, path: str) -> httpx2.Request:
        url = f"{ISSUER}{path}"
        return [r for r in self.requests if r.method == method and _addressed(r) == url][-1]

    async def handle(self, request: httpx2.Request) -> httpx2.Response:
        await request.aread()
        self.requests.append(request)
        key = (request.method, _addressed(request))
        if key not in self.routes:
            return httpx2.Response(404, request=request)
        return httpx2.Response(200, json=self.routes[key], request=request)


@pytest.fixture
def issuer(monkeypatch):
    fake = FakeIssuer()
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", fake.handle)
    fake.respond(
        "GET",
        "/.well-known/openid-configuration",
        {
            "issuer": ISSUER,
            "authorization_endpoint": f"{ISSUER}/oauth/v2/authorize",
            "token_endpoint": f"{ISSUER}/oauth/v2/token",
            "userinfo_endpoint": f"{ISSUER}/oidc/v1/userinfo",
            "jwks_uri": f"{ISSUER}/oauth/v2/keys",
            "end_session_endpoint": f"{ISSUER}/oidc/v1/end_session",
            "id_token_signing_alg_values_supported": ["RS256"],
        },
    )
    fake.respond("GET", "/oauth/v2/keys", {"keys": [KEY.as_dict(private=False)]})
    return fake


def _client(
    required_group: str | None = "savetube-admin",
    internal_url: str | None = None,
    raise_server_exceptions: bool = True,
    allow_any_user: bool = False,
) -> TestClient:
    settings = Settings(
        public_url="http://testserver",
        session_secret="test-secret",
        oidc_issuer=ISSUER,
        oidc_client_id=CLIENT_ID,
        oidc_required_group=required_group,
        oidc_allow_any_user=allow_any_user,
        oidc_internal_url=internal_url,
    )
    return TestClient(create_app(settings), raise_server_exceptions=raise_server_exceptions)


def _login(client: TestClient, issuer: FakeIssuer, groups: list[str], next: str | None = "/videos"):
    params = {} if next is None else {"next": next}
    r = client.get("/auth/login", params=params, follow_redirects=False)
    assert r.status_code == 302
    url = urlsplit(r.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == f"{ISSUER}/oauth/v2/authorize"
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert q["client_id"] == CLIENT_ID
    assert q["redirect_uri"] == "http://testserver/auth/callback"
    assert q["code_challenge_method"] == "S256"
    assert q["scope"] == "openid profile email"

    issuer.respond(
        "POST",
        "/oauth/v2/token",
        {
            "access_token": "at",
            "token_type": "Bearer",
            "expires_in": 300,
            "id_token": _id_token(q["nonce"]),
        },
    )
    issuer.respond(
        "GET",
        "/oidc/v1/userinfo",
        {"sub": "u1", "name": "Kim", "email": "k@example.test", "groups": groups},
    )
    r = client.get(
        "/auth/callback", params={"code": "c1", "state": q["state"]}, follow_redirects=False
    )
    body = parse_qs(issuer.last("POST", "/oauth/v2/token").content.decode())
    return r, body


def test_unauthenticated_api_is_401(issuer):
    with _client() as client:
        assert client.get("/api/me").status_code == 401
        assert client.get("/api/videos").status_code == 401
        assert client.get("/healthz").status_code == 200


def test_login_sets_session_and_logout_ends_it(issuer):
    with _client() as client:
        r, token_body = _login(client, issuer, ["savetube-admin", "internal-viewer"])
        assert r.status_code == 303
        assert r.headers["location"] == "/videos"
        # Public client: PKCE verifier, no secret.
        assert "code_verifier" in token_body
        assert "client_secret" not in token_body
        assert token_body["client_id"] == [CLIENT_ID]

        me = client.get("/api/me")
        assert me.status_code == 200
        assert me.json() == {
            "sub": "u1",
            "name": "Kim",
            "email": "k@example.test",
            "groups": ["savetube-admin", "internal-viewer"],
        }

        r = client.post("/auth/logout", follow_redirects=False)
        assert r.status_code == 303
        loc = urlsplit(r.headers["location"])
        assert f"{loc.scheme}://{loc.netloc}{loc.path}" == f"{ISSUER}/oidc/v1/end_session"
        assert parse_qs(loc.query) == {
            "client_id": [CLIENT_ID],
            "post_logout_redirect_uri": ["http://testserver/"],
        }
        assert client.get("/api/me").status_code == 401


def test_user_without_required_group_is_refused(issuer):
    with _client() as client:
        r, _ = _login(client, issuer, ["internal-viewer"])
        assert r.status_code == 403
        assert client.get("/api/me").status_code == 401


def test_allowing_any_user_admits_a_user_without_groups(issuer):
    with _client(required_group=None, allow_any_user=True) as client:
        r, _ = _login(client, issuer, [])
        assert r.status_code == 303
        assert client.get("/api/me").json()["groups"] == []


def test_session_minted_without_the_group_is_refused_once_the_group_is_required(issuer):
    with _client(required_group=None, allow_any_user=True) as before:
        _login(before, issuer, ["internal-viewer"])
        cookie = before.cookies[SESSION_COOKIE]
    with _client() as after:
        after.cookies.set(SESSION_COOKIE, cookie)
        r = after.get("/api/me")
        assert r.status_code == 401
        # The refusal also ends the session in the browser.
        assert r.headers["set-cookie"].startswith(f"{SESSION_COOKIE}=null;")


def test_session_holding_the_group_survives_a_restart(issuer):
    with _client() as before:
        _login(before, issuer, ["savetube-admin"])
        cookie = before.cookies[SESSION_COOKIE]
    with _client() as after:
        after.cookies.set(SESSION_COOKIE, cookie)
        assert after.get("/api/me").json()["sub"] == "u1"


def test_callback_with_forged_state_is_rejected(issuer, caplog):
    with _client() as client:
        client.get("/auth/login", follow_redirects=False)
        with caplog.at_level(logging.WARNING, logger="savetube"):
            r = client.get(
                "/auth/callback",
                params={"code": "c1", "state": "forged"},
                headers={"user-agent": "Firefox/1"},
                follow_redirects=False,
            )
        assert r.status_code == 303
        assert r.headers["location"] == "/?auth_error=mismatching_state"
        assert client.get("/api/me").status_code == 401
    [line] = _events(caplog, "auth.failed")
    assert _fields(line) == {
        "error": "mismatching_state",
        "description": "CSRF Warning! State not equal in request and response.",
        "cookie": "yes",
        "states": 1,
        "signed_in": "no",
        "agent": "Firefox/1",
    }


def test_callback_without_session_cookie_logs_no_cookie(issuer, caplog):
    with _client() as client:
        r = client.get("/auth/login", follow_redirects=False)
        state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
        client.cookies.clear()
        with caplog.at_level(logging.WARNING, logger="savetube"):
            r = client.get(
                "/auth/callback",
                params={"code": "c1", "state": state},
                follow_redirects=False,
            )
        assert r.headers["location"] == "/?auth_error=mismatching_state"
    [line] = _events(caplog, "auth.failed")
    assert (_fields(line)["cookie"], _fields(line)["states"]) == ("no", 0)


def test_repeated_callback_keeps_the_session(issuer, caplog):
    with _client() as client:
        r, _ = _login(client, issuer, ["savetube-admin"])
        assert r.status_code == 303
        with caplog.at_level(logging.WARNING, logger="savetube"):
            r = client.get(
                "/auth/callback", params={"code": "c1", "state": "used"}, follow_redirects=False
            )
        assert r.headers["location"] == "/?auth_error=mismatching_state"
        assert client.get("/api/me").status_code == 200
    [line] = _events(caplog, "auth.failed")
    assert _fields(line)["signed_in"] == "yes"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("/videos?type=lives", "/videos?type=lives"),
        (None, "/"),
        ("https://evil.test/", "/"),
        ("//evil.test/", "/"),
        ("/\\evil.test/", "/"),
    ],
)
def test_next_is_same_origin_only(issuer, value, expected):
    with _client() as client:
        r, _ = _login(client, issuer, ["savetube-admin"], next=value)
    assert r.status_code == 303
    assert r.headers["location"] == expected


def test_confidential_client_sends_basic_auth(issuer):
    settings = Settings(
        public_url="http://testserver",
        session_secret="s",
        oidc_issuer=ISSUER,
        oidc_client_id=CLIENT_ID,
        oidc_client_secret="shh",
    )
    with TestClient(create_app(settings)) as client:
        r = client.get("/auth/login", follow_redirects=False)
        q = {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}
        issuer.respond(
            "POST",
            "/oauth/v2/token",
            {"access_token": "at", "token_type": "Bearer", "id_token": _id_token(q["nonce"])},
        )
        issuer.respond("GET", "/oidc/v1/userinfo", {"sub": "u1"})
        r = client.get(
            "/auth/callback", params={"code": "c", "state": q["state"]}, follow_redirects=False
        )
        assert r.status_code == 303
        auth = issuer.last("POST", "/oauth/v2/token").headers["authorization"]
        assert auth == "Basic " + base64.b64encode(f"{CLIENT_ID}:shh".encode()).decode()


class RecordingTransport(httpx2.AsyncBaseTransport):
    def __init__(self):
        self.requests: list[httpx2.Request] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return httpx2.Response(200, request=request)


@pytest.mark.anyio
async def test_internal_route_sends_issuer_requests_inside_with_public_host():
    inner = RecordingTransport()
    async with httpx2.AsyncClient(transport=InternalRoute(ISSUER, INTERNAL, inner)) as client:
        await client.get(f"{ISSUER}/oauth/v2/keys?x=1")
    [sent] = inner.requests
    assert str(sent.url) == "http://zitadel.test:8080/oauth/v2/keys?x=1"
    assert sent.headers["host"] == "issuer.test"


@pytest.mark.anyio
async def test_internal_route_leaves_other_hosts_alone():
    inner = RecordingTransport()
    async with httpx2.AsyncClient(transport=InternalRoute(ISSUER, INTERNAL, inner)) as client:
        await client.get("https://other.test/oauth/v2/keys")
    [sent] = inner.requests
    assert str(sent.url) == "https://other.test/oauth/v2/keys"
    assert sent.headers["host"] == "other.test"


def test_internal_url_routes_server_calls_but_not_browser_redirects(issuer):
    with _client(internal_url=INTERNAL) as client:
        r, _ = _login(client, issuer, ["savetube-admin"])
        assert r.status_code == 303
        logout = client.post("/auth/logout", follow_redirects=False)
    loc = urlsplit(logout.headers["location"])
    assert f"{loc.scheme}://{loc.netloc}{loc.path}" == f"{ISSUER}/oidc/v1/end_session"
    sent = {(q.method, q.url.path) for q in issuer.requests}
    assert sent == {
        ("GET", "/.well-known/openid-configuration"),
        ("POST", "/oauth/v2/token"),
        ("GET", "/oauth/v2/keys"),
        ("GET", "/oidc/v1/userinfo"),
    }
    for q in issuer.requests:
        assert (q.url.scheme, q.url.host, q.url.port) == ("http", "zitadel.test", 8080)
        assert q.headers["host"] == "issuer.test"


def test_unhandled_exception_logs_the_request_without_its_query(issuer, monkeypatch, caplog):
    async def timeout(self, request):
        raise httpx2.ReadTimeout("timed out", request=request)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", timeout)
    with _client(raise_server_exceptions=False) as client:
        with caplog.at_level(logging.INFO):
            r = client.get(
                "/auth/login?next=/videos",
                headers={"user-agent": "Safari/18"},
                follow_redirects=False,
            )
    assert r.status_code == 500
    [line] = _events(caplog, "web.request_failed")
    assert line.levelno == logging.ERROR
    assert _fields(line) == {
        "method": "GET",
        "path": "/auth/login",
        "error": "ReadTimeout",
        "agent": "Safari/18",
    }


def test_answered_requests_log_nothing(issuer, caplog):
    with _client(raise_server_exceptions=False) as client:
        with caplog.at_level(logging.DEBUG):
            assert client.get("/healthz").status_code == 200
            assert client.get("/api/me").status_code == 401
            assert client.get("/auth/nowhere").status_code == 404
    assert [r for r in caplog.records if r.name.startswith("savetube")] == []


def test_a_session_ends_seven_days_after_its_login_however_often_it_is_used(issuer, monkeypatch):
    with _client() as client:
        r, _ = _login(client, issuer, ["savetube-admin"])
        assert r.status_code == 303
        login_cookie = client.cookies[SESSION_COOKIE]
        login = time.time()
        monkeypatch.setattr(time, "time", lambda: login + 6 * 24 * 3600)
        assert client.get("/api/me").status_code == 200
        monkeypatch.setattr(time, "time", lambda: login + 7 * 24 * 3600 + 60)
        # As a browser that keeps whatever cookie the server last set.
        assert client.get("/api/me").status_code == 401
    with _client() as later:
        # The cookie the login set, presented after its age ran out.
        later.cookies.set(SESSION_COOKIE, login_cookie)
        assert later.get("/api/me").status_code == 401


FORWARDED = {
    "host": "web.internal:8000",
    "x-forwarded-host": "evil.test",
    "x-forwarded-proto": "http",
    "forwarded": "host=evil.test;proto=http",
}


def _cookie_flags(response) -> set[str]:
    return {p.strip().lower() for p in response.headers["set-cookie"].split(";")[1:]}


def test_redirect_uris_and_the_secure_flag_come_from_the_public_url_not_forwarded_headers(issuer):
    settings = Settings(
        public_url="https://savetube.example",
        session_secret="test-secret",
        oidc_issuer=ISSUER,
        oidc_client_id=CLIENT_ID,
        oidc_required_group="savetube-admin",
    )
    with TestClient(create_app(settings)) as client:
        r = client.get("/auth/login", headers=FORWARDED, follow_redirects=False)
        q = parse_qs(urlsplit(r.headers["location"]).query)
        assert q["redirect_uri"] == ["https://savetube.example/auth/callback"]
        assert "secure" in _cookie_flags(r)
        r = client.post("/auth/logout", headers=FORWARDED, follow_redirects=False)
        q = parse_qs(urlsplit(r.headers["location"]).query)
        assert q["post_logout_redirect_uri"] == ["https://savetube.example/"]
    with _client() as client:
        r = client.get(
            "/auth/login", headers={"x-forwarded-proto": "https"}, follow_redirects=False
        )
        assert "secure" not in _cookie_flags(r)


def test_the_web_role_runs_uvicorn_with_proxy_headers_off(monkeypatch):
    import sys

    import uvicorn

    from savetube import cli
    from savetube.config import get_settings

    runs = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: runs.append(kwargs))
    monkeypatch.setattr(cli, "start_http_server", lambda port: None)
    monkeypatch.setattr(cli.logs, "configure", lambda *args: None)
    monkeypatch.setenv("SAVETUBE_OIDC_REQUIRED_GROUP", "savetube-admin")
    monkeypatch.setattr(sys, "argv", ["savetube", "web"])
    get_settings.cache_clear()
    try:
        cli.main()
    finally:
        get_settings.cache_clear()
    [kwargs] = runs
    assert kwargs["proxy_headers"] is False
