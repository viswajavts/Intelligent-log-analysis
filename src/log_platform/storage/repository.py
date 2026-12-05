"""Repositories that map parsed Pydantic models to SQLite rows."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import datetime

from log_platform.parsing.models import NormalizedEvent, ParseError, SourceMetadata

from .database import serialize_utc_timestamp
from .filters import EventFilters

EVENT_FILTER_COLUMNS = {
    "service": "events.service",
    "level": "events.level",
    "request_id": "events.request_id",
    "trace_id": "events.trace_id",
    "ingestion_id": "events.ingestion_id",
    "status_code": "events.status_code",
}
EVENT_SELECT_COLUMNS = """
    events.timestamp,
    events.level,
    events.service,
    events.event_type,
    events.message,
    events.request_id,
    events.trace_id,
    events.status_code,
    events.duration_ms,
    events.error_code,
    events.raw_line,
    events.source_line_number,
    ingestions.source_name
"""


class ConflictingParseOutcomeError(ValueError):
    """Raised when a source line already has the opposite parsing outcome."""


class IngestionRepository:
    """Create and validate metadata for one source import attempt."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(self, source_name: str, ingested_at: datetime, format_name: str) -> int:
        """Insert an ingestion record and return its generated ID without committing."""
        cursor = self._connection.execute(
            """
            INSERT INTO ingestions (source_name, ingested_at, format_name)
            VALUES (?, ?, ?)
            """,
            (source_name, serialize_utc_timestamp(ingested_at), format_name),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("SQLite did not return an ingestion ID")
        return cursor.lastrowid

    def source_name_for(self, ingestion_id: int) -> str:
        """Return the source name recorded for an ingestion ID."""
        row = self._connection.execute(
            "SELECT source_name FROM ingestions WHERE id = ?", (ingestion_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"ingestion ID {ingestion_id} does not exist")
        return str(row["source_name"])


class EventRepository:
    """Store successful normalized events without taking transaction ownership."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._ingestions = IngestionRepository(connection)

    def insert(self, ingestion_id: int, event: NormalizedEvent) -> int:
        """Insert one event and return its generated ID without committing."""
        return self.insert_many(ingestion_id, [event])[0]

    def insert_many(self, ingestion_id: int, events: Iterable[NormalizedEvent]) -> list[int]:
        """Insert a batch atomically within the caller's transaction."""
        items = tuple(events)
        self._validate_events(ingestion_id, items)
        return _insert_with_savepoint(
            self._connection,
            "events",
            [
                (
                    ingestion_id,
                    event.source.line_number,
                    serialize_utc_timestamp(event.timestamp),
                    event.level,
                    event.service,
                    event.event_type,
                    event.message,
                    event.request_id,
                    event.trace_id,
                    event.status_code,
                    event.duration_ms,
                    event.error_code,
                    event.raw_line,
                )
                for event in items
            ],
            """
            INSERT INTO events (
                ingestion_id, source_line_number, timestamp, level, service, event_type,
                message, request_id, trace_id, status_code, duration_ms, error_code, raw_line
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
        )

    def find(self, filters: EventFilters | None = None) -> list[NormalizedEvent]:
        """Return validated events matching every supplied filter."""
        event_filters = filters or EventFilters()
        where_clause, values = _event_where_clause(event_filters)
        rows = self._connection.execute(
            f"""
            SELECT {EVENT_SELECT_COLUMNS}
            FROM events
            JOIN ingestions ON ingestions.id = events.ingestion_id
            {where_clause}
            ORDER BY events.timestamp DESC, events.id DESC
            LIMIT ? OFFSET ?
            """,
            (*values, event_filters.limit, event_filters.offset),
        ).fetchall()
        return [_normalized_event_from_row(row) for row in rows]

    def count(self, filters: EventFilters | None = None) -> int:
        """Count matches using the same filters as ``find`` but without pagination."""
        event_filters = filters or EventFilters()
        where_clause, values = _event_where_clause(event_filters)
        row = self._connection.execute(
            f"""
            SELECT COUNT(*)
            FROM events
            JOIN ingestions ON ingestions.id = events.ingestion_id
            {where_clause}
            """,
            values,
        ).fetchone()
        return int(row[0])

    def _validate_events(self, ingestion_id: int, events: tuple[NormalizedEvent, ...]) -> None:
        source_name = self._ingestions.source_name_for(ingestion_id)
        _validate_source_metadata(source_name, (event.source for event in events))
        _validate_distinct_line_numbers(event.source.line_number for event in events)
        _reject_conflicting_lines(
            self._connection,
            ingestion_id,
            "parse_errors",
            (event.source.line_number for event in events),
        )


class ParseErrorRepository:
    """Store parsing failures without taking transaction ownership."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._ingestions = IngestionRepository(connection)

    def insert(self, ingestion_id: int, error: ParseError) -> int:
        """Insert one parsing error and return its generated ID without committing."""
        return self.insert_many(ingestion_id, [error])[0]

    def insert_many(self, ingestion_id: int, errors: Iterable[ParseError]) -> list[int]:
        """Insert a batch atomically within the caller's transaction."""
        items = tuple(errors)
        self._validate_errors(ingestion_id, items)
        return _insert_with_savepoint(
            self._connection,
            "parse_errors",
            [
                (
                    ingestion_id,
                    error.source.line_number,
                    error.error_code,
                    error.message,
                    error.raw_line,
                )
                for error in items
            ],
            """
            INSERT INTO parse_errors (
                ingestion_id, source_line_number, error_code, message, raw_line
            ) VALUES (?, ?, ?, ?, ?)
            """,
        )

    def find_by_ingestion(
        self, ingestion_id: int, *, limit: int = 100, offset: int = 0
    ) -> list[ParseError]:
        """Return parsing errors for one ingestion in source-line order."""
        _validate_pagination(limit, offset)
        if type(ingestion_id) is not int or ingestion_id < 1:
            raise ValueError("ingestion_id must be a positive integer")
        rows = self._connection.execute(
            """
            SELECT
                parse_errors.source_line_number,
                parse_errors.error_code,
                parse_errors.message,
                parse_errors.raw_line,
                ingestions.source_name
            FROM parse_errors
            JOIN ingestions ON ingestions.id = parse_errors.ingestion_id
            WHERE parse_errors.ingestion_id = ?
            ORDER BY parse_errors.source_line_number ASC, parse_errors.id ASC
            LIMIT ? OFFSET ?
            """,
            (ingestion_id, limit, offset),
        ).fetchall()
        return [_parse_error_from_row(row) for row in rows]

    def _validate_errors(self, ingestion_id: int, errors: tuple[ParseError, ...]) -> None:
        source_name = self._ingestions.source_name_for(ingestion_id)
        _validate_source_metadata(source_name, (error.source for error in errors))
        _validate_distinct_line_numbers(error.source.line_number for error in errors)
        _reject_conflicting_lines(
            self._connection,
            ingestion_id,
            "events",
            (error.source.line_number for error in errors),
        )


def _validate_source_metadata(source_name: str, sources: Iterable[SourceMetadata]) -> None:
    for source in sources:
        if source.source_name != source_name:
            raise ValueError(
                f"source name {source.source_name!r} does not match "
                f"ingestion source {source_name!r}"
            )


def _validate_distinct_line_numbers(line_numbers: Iterable[int]) -> None:
    seen: set[int] = set()
    for line_number in line_numbers:
        if line_number in seen:
            raise ValueError(f"duplicate source line number in batch: {line_number}")
        seen.add(line_number)


def _reject_conflicting_lines(
    connection: sqlite3.Connection,
    ingestion_id: int,
    opposite_table: str,
    line_numbers: Iterable[int],
) -> None:
    for line_number in line_numbers:
        row = connection.execute(
            f"SELECT 1 FROM {opposite_table} WHERE ingestion_id = ? AND source_line_number = ?",
            (ingestion_id, line_number),
        ).fetchone()
        if row is not None:
            raise ConflictingParseOutcomeError(
                f"source line {line_number} already has a record in {opposite_table}"
            )


def _insert_with_savepoint(
    connection: sqlite3.Connection,
    savepoint_name: str,
    values: list[tuple[object, ...]],
    statement: str,
) -> list[int]:
    if not values:
        return []
    if not connection.in_transaction:
        raise RuntimeError(
            "repository batch writes require an active caller-owned transaction"
        )

    connection.execute(f"SAVEPOINT {savepoint_name}_batch")
    inserted_ids: list[int] = []
    try:
        for row_values in values:
            cursor = connection.execute(statement, row_values)
            if cursor.lastrowid is None:
                raise RuntimeError("SQLite did not return a generated row ID")
            inserted_ids.append(cursor.lastrowid)
    except Exception:
        connection.execute(f"ROLLBACK TO {savepoint_name}_batch")
        connection.execute(f"RELEASE {savepoint_name}_batch")
        raise
    connection.execute(f"RELEASE {savepoint_name}_batch")
    return inserted_ids


def _event_where_clause(filters: EventFilters) -> tuple[str, tuple[object, ...]]:
    conditions: list[str] = []
    values: list[object] = []
    for field_name, column_name in EVENT_FILTER_COLUMNS.items():
        value = getattr(filters, field_name)
        if value is not None:
            conditions.append(f"{column_name} = ?")
            values.append(value)

    if filters.min_duration_ms is not None:
        conditions.append("events.duration_ms >= ?")
        values.append(filters.min_duration_ms)
    if filters.start_timestamp is not None:
        conditions.append("events.timestamp >= ?")
        values.append(serialize_utc_timestamp(filters.start_timestamp))
    if filters.end_timestamp is not None:
        conditions.append("events.timestamp <= ?")
        values.append(serialize_utc_timestamp(filters.end_timestamp))

    if not conditions:
        return "", tuple(values)
    return f"WHERE {' AND '.join(conditions)}", tuple(values)


def _normalized_event_from_row(row: sqlite3.Row) -> NormalizedEvent:
    return NormalizedEvent(
        timestamp=_timestamp_from_storage(row["timestamp"]),
        level=row["level"],
        service=row["service"],
        event_type=row["event_type"],
        message=row["message"],
        request_id=row["request_id"],
        trace_id=row["trace_id"],
        status_code=row["status_code"],
        duration_ms=row["duration_ms"],
        error_code=row["error_code"],
        source=SourceMetadata(
            source_name=row["source_name"], line_number=row["source_line_number"]
        ),
        raw_line=row["raw_line"],
    )


def _parse_error_from_row(row: sqlite3.Row) -> ParseError:
    return ParseError(
        source=SourceMetadata(
            source_name=row["source_name"], line_number=row["source_line_number"]
        ),
        raw_line=row["raw_line"],
        error_code=row["error_code"],
        message=row["message"],
    )


def _timestamp_from_storage(value: str) -> datetime:
    return datetime.fromisoformat(value.removesuffix("Z") + "+00:00")


def _validate_pagination(limit: int, offset: int) -> None:
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("limit must be an integer from 1 through 1000")
    if type(offset) is not int or offset < 0:
        raise ValueError("offset must be a non-negative integer")
