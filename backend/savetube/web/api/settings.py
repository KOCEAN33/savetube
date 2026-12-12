"""The signed-in user, global words, staging, download settings and cookie profiles."""

import logging
from datetime import UTC, datetime, time
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from savetube import cookies, limits, logs
from savetube.db.models import CookieProfile, DownloadSettings, GlobalWords, Video, VideoState
from savetube.logs import emit
from savetube.tz import TIMEZONE
from savetube.web.api.deps import Session, _normalize, call_scheduler, log
from savetube.web.api.schemas import WordsIn, _Out
from savetube.web.auth import CurrentUser, User

router = APIRouter()


@router.get("/me")
async def me(user: CurrentUser) -> User:
    return user


@router.get("/words")
async def global_words(session: Session) -> WordsIn:
    row = await session.get(GlobalWords, 1)
    if row is None:
        return WordsIn()
    return WordsIn(include_words=row.include_words, exclude_words=row.exclude_words)


@router.put("/words")
async def replace_global_words(session: Session, body: WordsIn) -> WordsIn:
    _normalize(body)
    row = await session.get(GlobalWords, 1)
    if row is None:
        row = GlobalWords(id=1)
        session.add(row)
    row.include_words, row.exclude_words = body.include_words, body.exclude_words
    await session.commit()
    emit(
        log,
        logging.INFO,
        "words.update",
        scope="global",
        include=len(body.include_words),
        exclude=len(body.exclude_words),
    )
    return body


class StagedOut(BaseModel):
    count: int
    bytes: int


# The scheduler only marks the move, so it answers at once.
MOVE_TIMEOUT = 10


@router.get("/staging")
async def staging(session: Session) -> StagedOut:
    """The videos waiting on staging for the move into the tree."""
    count, size = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(Video.size_bytes), 0)).where(
                Video.state == VideoState.STAGED
            )
        )
    ).one()
    return StagedOut(count=count, bytes=size)


@router.post("/staging/move")
async def move_staging(session: Session, request: Request) -> StagedOut:
    """Ask the scheduler to move every staged video now (savetube.staging). It
    answers before the move. The web pod cannot move them, because it mounts
    neither staging nor a writable archive."""

    def failed(status: int, reason: str) -> None:
        emit(log, logging.WARNING, "staging.move_request_failed", status=status, reason=reason)

    await call_scheduler(request, "/staging/move", seconds=MOVE_TIMEOUT, failed=failed)
    emit(log, logging.INFO, "staging.move_requested")
    return await staging(session)


_HHMM = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class DownloadSettingsIn(BaseModel):
    max_concurrent: Annotated[int, Field(ge=1, le=10)] = 1
    rate_limit_bytes: Annotated[int | None, Field(gt=0)] = None
    window_start: _HHMM | None = None
    window_end: _HHMM | None = None
    # Required: a default would turn the window off for a client that sends only the times.
    window_enabled: bool = Field(description="Off keeps the times and ignores them.")
    daily_limit: Annotated[int | None, Field(ge=1)] = Field(
        default=None, description="Archive downloads per Asia/Seoul day. Null for no cap."
    )
    cookie_profile: str | None = Field(
        default=None,
        description="A present cookie profile's name, used by every poll, live probe and "
        "non-members download. Null runs them cookie-free.",
    )

    @model_validator(mode="after")
    def _window(self) -> DownloadSettingsIn:
        if (self.window_start is None) != (self.window_end is None):
            raise ValueError("set both window_start and window_end, or neither")
        if self.window_start is not None and self.window_start == self.window_end:
            raise ValueError("window_start and window_end must differ")
        if self.window_enabled and self.window_start is None:
            raise ValueError("set window_start and window_end to enable the window")
        return self


class DownloadSettingsOut(DownloadSettingsIn):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    timezone: str
    # Set by savetube.jobs.
    blocked_until: datetime | None = Field(
        default=None,
        description="The pause after a YouTube block. Read-only, and past once it ends.",
    )
    block_count: int = 0
    paused: bool = Field(
        default=False,
        description="The user's pause of archive downloads. "
        "Set through PUT /api/download-settings/paused only.",
    )
    downloaded_today: int = Field(
        default=0,
        description="Archive downloads succeeded today in Asia/Seoul, plus running ones. "
        "Read-only.",
    )


class PausedIn(BaseModel):
    paused: bool


def _hhmm(t: time | None) -> str | None:
    return t.strftime("%H:%M") if t is not None else None


async def _settings_out(session: AsyncSession, row: DownloadSettings) -> DownloadSettingsOut:
    return DownloadSettingsOut(
        max_concurrent=row.max_concurrent,
        rate_limit_bytes=row.rate_limit_bytes,
        window_start=_hhmm(row.window_start),
        window_end=_hhmm(row.window_end),
        window_enabled=row.window_enabled,
        daily_limit=row.daily_limit,
        cookie_profile=row.cookie_profile,
        timezone=TIMEZONE.key,
        blocked_until=row.blocked_until,
        block_count=row.block_count,
        paused=row.paused,
        downloaded_today=await limits.downloaded_today(session, datetime.now(UTC)),
    )


@router.get("/download-settings")
async def download_settings(session: Session) -> DownloadSettingsOut:
    return await _settings_out(session, await limits.load(session))


@router.put("/download-settings")
async def replace_download_settings(
    session: Session, body: DownloadSettingsIn
) -> DownloadSettingsOut:
    """The scheduler's next dispatch applies the new limits to waiting jobs."""
    present = await cookies.recorded_profiles(session)
    if body.cookie_profile is not None and body.cookie_profile not in present:
        raise HTTPException(
            status_code=422, detail=f"no cookie profile named {body.cookie_profile}"
        )
    row = await session.get(DownloadSettings, 1)
    if row is None:
        row = DownloadSettings(id=1)
        session.add(row)
    row.max_concurrent = body.max_concurrent
    row.rate_limit_bytes = body.rate_limit_bytes
    row.window_start = time.fromisoformat(body.window_start) if body.window_start else None
    row.window_end = time.fromisoformat(body.window_end) if body.window_end else None
    row.window_enabled = body.window_enabled
    row.daily_limit = body.daily_limit
    row.cookie_profile = body.cookie_profile
    await session.commit()
    emit(
        log,
        logging.INFO,
        "settings.download",
        max_concurrent=body.max_concurrent,
        rate_limit=f"{logs.human_bytes(body.rate_limit_bytes)}/s"
        if body.rate_limit_bytes
        else "none",
        window=limits.window_label(row) or "none",
        daily_limit=body.daily_limit or "none",
        cookie_profile=body.cookie_profile or "none",
    )
    return await _settings_out(session, row)


@router.put("/download-settings/paused")
async def pause_downloads(session: Session, body: PausedIn) -> DownloadSettingsOut:
    """Pause or resume archive downloads. The next dispatch, and every running
    download within PAUSE_POLL_SECONDS, applies it. Recordings ignore it."""
    row = await session.get(DownloadSettings, 1)
    if row is None:
        row = DownloadSettings(id=1)
        session.add(row)
    changed = row.paused != body.paused
    row.paused = body.paused
    running = await limits.running(session)
    await session.commit()
    if changed:
        emit(
            log,
            logging.INFO,
            "dispatch.paused" if body.paused else "dispatch.resumed",
            running=running,
        )
    return await _settings_out(session, row)


class CookieProfileOut(_Out):
    """A cookie file in SAVETUBE_COOKIES_DIR, by name. The API never sends its content."""

    name: str
    account_name: str | None = Field(
        description="The YouTube account the file signs in. Null until a read succeeds."
    )
    account_handle: str | None
    blocked_until: datetime | None = Field(
        description="The end of the pause after googlevideo refused the profile. "
        "Null when none holds."
    )


@router.get("/cookie-profiles")
async def cookie_profiles(session: Session) -> list[CookieProfileOut]:
    """The profiles the scheduler last found in SAVETUBE_COOKIES_DIR, by name.
    The web pod does not mount them."""
    rows = await session.scalars(select(CookieProfile).order_by(CookieProfile.name))
    now = datetime.now(UTC)
    return [
        CookieProfileOut(
            name=r.name,
            account_name=r.account_name,
            account_handle=r.account_handle,
            blocked_until=limits.blocked(r, now),
        )
        for r in rows
    ]
