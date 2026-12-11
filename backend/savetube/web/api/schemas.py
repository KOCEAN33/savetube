"""Pydantic models more than one route module uses."""

from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from savetube.logs import cut, redact
from savetube.ytdl import strip_noise

# Room for a job's whole stored log tail, `savetube.jobs.rows.LOG_TAIL_CHARS`.
_TEXT_CHARS = 4000


def _safe(text: str) -> str:
    return cut(redact(text), _TEXT_CHARS) or ""


# Stored error text a library wrote, which can hold a URL with its token.
Redacted = Annotated[str, AfterValidator(_safe)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SourceOut(_Out):
    id: int
    url: str
    title: str | None
    kind: str
    channel_id: str | None
    enabled: bool
    poll_interval_minutes: int
    include_words: list[str]
    exclude_words: list[str]
    other_channels: bool
    parent_id: int | None
    archiving: bool
    last_polled_at: datetime | None
    last_error: Redacted | None

    @field_validator("last_error")
    @classmethod
    def _plain(cls, v: str | None) -> str | None:
        return strip_noise(v) if v else v


# Every match runs each word against each listed title.
WordList = Annotated[list[Annotated[str, Field(max_length=100)]], Field(max_length=200)]


class WordsIn(BaseModel):
    include_words: WordList = []
    exclude_words: WordList = []


class WordCount(_Out):
    word: str
    count: int
