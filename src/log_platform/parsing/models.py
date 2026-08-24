"""Stable models produced while parsing external log data."""

from __future__ import annotations

from datetime import datetime, timedelta

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)


class SourceMetadata(BaseModel):
    """Where a raw record came from, retained for auditing and debugging."""

    model_config = ConfigDict(frozen=True)

    source_name: StrictStr = "<memory>"
    line_number: StrictInt = Field(ge=1)


class NormalizedEvent(BaseModel):
    """Validated event shape that later layers can rely on.

    ``raw_line`` and ``source`` keep an auditable link back to the unmodified input.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    timestamp: datetime
    level: StrictStr
    service: StrictStr
    event_type: StrictStr
    message: StrictStr
    request_id: StrictStr
    trace_id: StrictStr
    source: SourceMetadata
    raw_line: StrictStr
    status_code: StrictInt | None = Field(default=None, ge=100, le=599)
    duration_ms: StrictInt | None = Field(default=None, ge=0)
    error_code: StrictStr | None = None

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_utc(cls, value: datetime) -> datetime:
        if value.utcoffset() != timedelta(0):
            raise ValueError("timestamp must be UTC")
        return value

    @field_validator("level")
    @classmethod
    def level_must_be_supported(cls, value: str) -> str:
        if value not in {"INFO", "WARN", "ERROR"}:
            raise ValueError("level must be one of INFO, WARN, or ERROR")
        return value

    @field_validator(
        "service", "event_type", "message", "request_id", "trace_id", "error_code", mode="after"
    )
    @classmethod
    def strings_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("value must not be blank")
        return value


class ParseError(BaseModel):
    """An explicit record of a raw log line that could not be normalized."""

    model_config = ConfigDict(frozen=True)

    source: SourceMetadata
    raw_line: StrictStr
    error_code: StrictStr
    message: StrictStr


class ParseResult(BaseModel):
    """One parsing outcome: exactly one valid event or one parse error."""

    model_config = ConfigDict(frozen=True)

    event: NormalizedEvent | None = None
    error: ParseError | None = None

    @model_validator(mode="after")
    def has_exactly_one_outcome(self) -> ParseResult:
        if (self.event is None) == (self.error is None):
            raise ValueError("a parse result must contain exactly one event or error")
        return self

    @property
    def is_success(self) -> bool:
        """Whether this raw line produced a validated event."""
        return self.event is not None
