"""Pydantic models more than one route module uses."""

from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from savetube.db.models import SourceKind
from savetube.logs import STORED_CHARS, clip
from savetube.ytdl import strip_noise

# Stored error text a library wrote, which can hold a URL with its token.
Redacted = Annotated[str, AfterValidator(lambda text: clip(text, STORED_CHARS))]


class _Out(BaseModel):
    # A response carries every field, defaults included, so its schema marks them required.
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )


class SourceOut(_Out):
    id: int
    url: str
    title: str | None = Field(
        description="The playlist's title for a `playlist` source. "
        "Null for a tab or `playlists` source."
    )
    kind: SourceKind
    channel_id: str | None
    enabled: bool
    poll_interval_minutes: int
    include_words: list[str]
    exclude_words: list[str]
    other_channels: bool
    parent_id: int | None
    archiving: bool = Field(description="Off: polls list the source but download nothing.")
    last_polled_at: datetime | None
    last_error: Redacted | None

    @field_validator("last_error")
    @classmethod
    def _plain(cls, v: str | None) -> str | None:
        return strip_noise(v) if v else v


# Every match runs each word against each listed title.
WordList = Annotated[list[Annotated[str, Field(max_length=100)]], Field(max_length=200)]


class WordsIn(BaseModel):
    # GET /api/words answers with it, so its response schema marks the defaults required.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    include_words: WordList = []
    exclude_words: WordList = []


class WordCount(_Out):
    word: str
    count: int
