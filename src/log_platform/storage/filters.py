"""Validated filter inputs for event retrieval and counting."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)


class EventFilters(BaseModel):
    """Optional AND-combined filters and pagination for stored events."""

    model_config = ConfigDict(frozen=True)

    service: StrictStr | None = None
    level: Literal["INFO", "WARN", "ERROR"] | None = None
    request_id: StrictStr | None = None
    trace_id: StrictStr | None = None
    ingestion_id: StrictInt | None = Field(default=None, ge=1)
    status_code: StrictInt | None = Field(default=None, ge=100, le=599)
    min_duration_ms: StrictInt | None = Field(default=None, ge=0)
    start_timestamp: datetime | None = None
    end_timestamp: datetime | None = None
    limit: StrictInt = Field(default=100, ge=1, le=1000)
    offset: StrictInt = Field(default=0, ge=0)

    @field_validator("service", "request_id", "trace_id")
    @classmethod
    def strings_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("value must not be blank")
        return value

    @field_validator("start_timestamp", "end_timestamp")
    @classmethod
    def timestamps_must_be_utc(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() != timedelta(0):
            raise ValueError("timestamp must be UTC")
        return value

    @model_validator(mode="after")
    def timestamp_range_must_be_valid(self) -> EventFilters:
        if (
            self.start_timestamp
            and self.end_timestamp
            and self.start_timestamp > self.end_timestamp
        ):
            raise ValueError("start_timestamp must be before or equal to end_timestamp")
        return self
