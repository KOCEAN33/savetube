"""OpenID Connect login against Zitadel, authorization code with PKCE.

The backend is the OIDC client. The browser holds only a signed session cookie
with the user's claims. No token reaches the frontend.
"""

import logging
from typing import Annotated
from urllib.parse import urlencode

import httpx2
from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict
from starlette.middleware.sessions import SessionMiddleware

from savetube.config import Settings
from savetube.logs import emit

SCOPE = "openid profile email"
SESSION_USER = "user"
SESSION_NEXT = "next"
SESSION_COOKIE = "savetube_session"
# Authlib keeps each pending login's state under this key prefix in the session.
STATE_PREFIX = "_state_zitadel_"
AUTH_ERROR = "auth_error"
# Seconds for each call to the issuer. httpx2's default of 5 s timed out on the
# public route through Cloudflare.
ISSUER_TIMEOUT = 10.0

log = logging.getLogger(__name__)


class User(BaseModel):
    # GET /api/me answers with it, so its response schema marks the defaults required.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    sub: str
    name: str | None = None
    email: str | None = None
    groups: list[str] = []


def _safe_next(value: str | None) -> str:
    # A same-origin path only. `//host` and `/\host` are protocol-relative to a browser.
    if not value or not value.startswith("/") or value.startswith(("//", "/\\")):
        return "/"
    return value


class InternalRoute(httpx2.AsyncBaseTransport):
    """Sends a request for the issuer's host to its internal address, with the
    issuer's Host header. Other hosts pass through unchanged.

    The public issuer URL hairpins through Cloudflare, 1-3.5 s a call from the
    cluster. Zitadel picks its instance by the Host header, so the in-cluster
    service answers with the same public URLs in its metadata.
    """

    def __init__(self, issuer: str, internal: str, inner: httpx2.AsyncBaseTransport):
        self._host = httpx2.URL(issuer).host
        target = httpx2.URL(internal)
        self._target = {"scheme": target.scheme, "host": target.host, "port": target.port}
        self._inner = inner

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.host == self._host:
            # The Host header was set from the original URL and stays.
            request.url = request.url.copy_with(**self._target)
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        # Authlib opens and closes a client per call. The shared pool lives as
        # long as the app.
        pass


def install(app: FastAPI, settings: Settings) -> None:
    if not settings.session_secret.get_secret_value():
        raise RuntimeError("SAVETUBE_SESSION_SECRET is empty")
    if not settings.oidc_client_id:
        raise RuntimeError("SAVETUBE_OIDC_CLIENT_ID is empty")

    oauth = OAuth()
    secret = settings.oidc_client_secret
    # Authlib passes these to every httpx2 client it makes, for the metadata,
    # token, JWKS and userinfo calls alike.
    http: dict[str, object] = {"timeout": ISSUER_TIMEOUT}
    if settings.oidc_internal_url:
        http["transport"] = InternalRoute(
            settings.oidc_issuer, settings.oidc_internal_url, httpx2.AsyncHTTPTransport()
        )
    oauth.register(
        "zitadel",
        client_id=settings.oidc_client_id,
        client_secret=secret.get_secret_value() if secret else None,
        server_metadata_url=f"{settings.oidc_issuer.rstrip('/')}/.well-known/openid-configuration",
        client_kwargs={
            "scope": SCOPE,
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": "client_secret_basic" if secret else "none",
            **http,
        },
    )
    client = oauth.create_client("zitadel")
    public_url = settings.public_url.rstrip("/")

    # Added last so it wraps everything, including the static files.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret.get_secret_value(),
        session_cookie=SESSION_COOKIE,
        max_age=settings.session_max_age,
        same_site="lax",
        https_only=public_url.startswith("https://"),
    )

    app.state.oidc_required_group = settings.oidc_required_group
    router = APIRouter(prefix="/auth", include_in_schema=False)

    @router.get("/login")
    async def login(request: Request, next: str | None = None):
        request.session.pop(SESSION_USER, None)
        request.session[SESSION_NEXT] = _safe_next(next)
        return await client.authorize_redirect(request, f"{public_url}/auth/callback")

    @router.get("/callback")
    async def callback(request: Request):
        try:
            token = await client.authorize_access_token(request)
        except OAuthError as e:
            # `cookie` and `states` tell a lost session cookie from one a later
            # login overwrote. `signed_in` marks a repeated callback after a success.
            emit(
                log,
                logging.WARNING,
                "auth.failed",
                error=e.error,
                description=e.description,
                cookie="yes" if SESSION_COOKIE in request.cookies else "no",
                states=sum(k.startswith(STATE_PREFIX) for k in request.session),
                signed_in="yes" if SESSION_USER in request.session else "no",
                agent=request.headers.get("user-agent", ""),
            )
            # The login wall shows the error and offers a new login. A signed-in
            # session just lands on the app.
            return RedirectResponse(
                f"/?{urlencode({AUTH_ERROR: e.error or 'unknown'})}", status_code=303
            )
        claims = token["userinfo"]
        # Zitadel's flat `groups` claim comes from an Action on the userinfo
        # trigger. The userinfo endpoint carries it whatever the ID token settings.
        userinfo = await client.userinfo(token=token)
        groups = userinfo.get("groups") or claims.get("groups") or []
        if settings.oidc_required_group and settings.oidc_required_group not in groups:
            emit(
                log,
                logging.WARNING,
                "auth.refused",
                sub=claims.get("sub"),
                lacks=settings.oidc_required_group,
            )
            request.session.clear()
            return PlainTextResponse("forbidden: missing required group", status_code=403)
        emit(
            log,
            logging.INFO,
            "auth.login",
            sub=claims["sub"],
        )
        next_path = _safe_next(request.session.get(SESSION_NEXT))
        request.session.clear()
        request.session[SESSION_USER] = User(
            sub=claims["sub"],
            name=userinfo.get("name") or claims.get("name"),
            email=userinfo.get("email") or claims.get("email"),
            groups=groups,
        ).model_dump()
        return RedirectResponse(next_path, status_code=303)

    # POST, so a cross-site <img> cannot log the user out.
    @router.post("/logout")
    async def logout(request: Request):
        request.session.clear()
        metadata = await client.load_server_metadata()
        # Zitadel honours post_logout_redirect_uri only when client_id or
        # id_token_hint names the client, and only if the URI is registered.
        query = urlencode(
            {"client_id": settings.oidc_client_id, "post_logout_redirect_uri": f"{public_url}/"}
        )
        return RedirectResponse(f"{metadata['end_session_endpoint']}?{query}", status_code=303)

    app.include_router(router)


def current_user(request: Request) -> User:
    data = request.session.get(SESSION_USER)
    if not data:
        raise HTTPException(status_code=401, detail="not logged in")
    user = User.model_validate(data)
    required = request.app.state.oidc_required_group
    # The session keeps the groups read at login, so this catches a group
    # required only after that login. The login refuses a user without it.
    if required is not None and required not in user.groups:
        emit(log, logging.WARNING, "auth.refused", sub=user.sub, lacks=required)
        request.session.clear()
        raise HTTPException(status_code=401, detail="not logged in")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
