"""Parser for the Milestone 1 JSON Lines log format."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from .models import NormalizedEvent, ParseError, ParseResult, SourceMetadata

REQUIRED_FIELDS = (
    "timestamp",
    "level",
    "service",
    "event_type",
    "message",
    "request_id",
    "trace_id",
)
OPTIONAL_INTEGER_FIELDS = ("status_code", "duration_ms")
OPTIONAL_STRING_FIELDS = ("error_code",)
ALLOWED_FIELDS = set(REQUIRED_FIELDS) | set(OPTIONAL_INTEGER_FIELDS) | set(OPTIONAL_STRING_FIELDS)


def parse_json_line(
    raw_line: str,
    *,
    line_number: int,
    source_name: str = "<memory>",
) -> ParseResult:
    """Parse a single untrusted JSONL record without losing its original text."""
    source = SourceMetadata(source_name=source_name, line_number=line_number)

    if not raw_line.strip():
        return _error(source, raw_line, "empty_line", "line is empty or contains only whitespace")

    try:
        record = json.loads(raw_line)
    except json.JSONDecodeError as error:
        message = f"malformed JSON at column {error.colno}: {error.msg}"
        return _error(source, raw_line, "malformed_json", message)

    if not isinstance(record, Mapping):
        return _error(source, raw_line, "invalid_record", "JSON value must be an object")

    return _normalize_record(record, raw_line, source)


def parse_json_lines(
    raw_lines: Iterable[str], *, source_name: str = "<memory>"
) -> list[ParseResult]:
    """Parse all lines while preserving the order and every parsing failure."""
    return [
        parse_json_line(raw_line, line_number=line_number, source_name=source_name)
        for line_number, raw_line in enumerate(raw_lines, start=1)
    ]


def _normalize_record(
    record: Mapping[str, Any], raw_line: str, source: SourceMetadata
) -> ParseResult:
    unexpected_fields = sorted(set(record) - ALLOWED_FIELDS)
    if unexpected_fields:
        fields = ", ".join(unexpected_fields)
        return _error(source, raw_line, "invalid_record", f"unexpected field(s): {fields}")

    missing_fields = [field for field in REQUIRED_FIELDS if field not in record]
    if missing_fields:
        fields = ", ".join(missing_fields)
        return _error(
            source,
            raw_line,
            "missing_required_field",
            f"missing required field(s): {fields}",
        )

    for field in REQUIRED_FIELDS:
        if field == "timestamp":
            continue
        if not isinstance(record[field], str) or not record[field].strip():
            return _error(
                source,
                raw_line,
                "invalid_field",
                f"{field} must be a non-empty string",
            )

    for field in OPTIONAL_STRING_FIELDS:
        if field in record and (not isinstance(record[field], str) or not record[field].strip()):
            return _error(
                source,
                raw_line,
                "invalid_field",
                f"{field} must be a non-empty string when provided",
            )

    for field in OPTIONAL_INTEGER_FIELDS:
        if field in record and (type(record[field]) is not int):
            return _error(
                source,
                raw_line,
                "invalid_field",
                f"{field} must be an integer when provided",
            )

    timestamp = _parse_utc_timestamp(record["timestamp"])
    if isinstance(timestamp, str):
        return _error(source, raw_line, "invalid_field", timestamp)

    try:
        event = NormalizedEvent(
            timestamp=timestamp,
            level=record["level"],
            service=record["service"],
            event_type=record["event_type"],
            message=record["message"],
            request_id=record["request_id"],
            trace_id=record["trace_id"],
            status_code=record.get("status_code"),
            duration_ms=record.get("duration_ms"),
            error_code=record.get("error_code"),
            source=source,
            raw_line=raw_line,
        )
    except ValidationError as error:
        return _error(source, raw_line, "invalid_field", _validation_message(error))

    return ParseResult(event=event)


def _parse_utc_timestamp(value: Any) -> datetime | str:
    if not isinstance(value, str):
        return "timestamp must be a UTC ISO-8601 string ending in Z"
    if not value.endswith("Z"):
        return "timestamp must use a UTC Z suffix"
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return "timestamp must be a valid UTC ISO-8601 string"


def _error(source: SourceMetadata, raw_line: str, error_code: str, message: str) -> ParseResult:
    return ParseResult(
        error=ParseError(
            source=source,
            raw_line=raw_line,
            error_code=error_code,
            message=message,
        )
    )


def _validation_message(error: ValidationError) -> str:
    first_issue = error.errors()[0]
    field = ".".join(str(part) for part in first_issue["loc"])
    return f"{field}: {first_issue['msg']}"
