"""Tests for repository insertion, provenance, and transaction behavior."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest

from log_platform.parsing import ParseError, SourceMetadata, parse_json_lines
from log_platform.simulation import Scenario, generate_events, render_json_lines
from log_platform.storage import (
    EventRepository,
    IngestionRepository,
    ParseErrorRepository,
    connect_database,
    database_connection,
    initialize_connection,
    initialize_database,
)
from log_platform.storage.repository import ConflictingParseOutcomeError

INGESTED_AT = datetime(2026, 1, 15, 9, 0, 2, tzinfo=UTC)
SOURCE_NAME = "simulated-orders.jsonl"


@pytest.fixture
def database_path(tmp_path):
    path = tmp_path / "logs.sqlite3"
    initialize_database(path)
    return path


def _healthy_events():
    raw_lines = render_json_lines(generate_events(Scenario.HEALTHY)).splitlines()
    results = parse_json_lines(raw_lines, source_name=SOURCE_NAME)
    return [result.event for result in results if result.event is not None]


def _parse_error(line_number: int, source_name: str = SOURCE_NAME) -> ParseError:
    return ParseError(
        source=SourceMetadata(source_name=source_name, line_number=line_number),
        raw_line="not valid JSON",
        error_code="malformed_json",
        message="malformed JSON at column 1",
    )


def _create_ingestion(connection: sqlite3.Connection, source_name: str = SOURCE_NAME) -> int:
    return IngestionRepository(connection).create(source_name, INGESTED_AT, "jsonl-v1")


def test_creates_ingestion_with_fixed_precision_utc_timestamp(database_path) -> None:
    with database_connection(database_path) as connection:
        ingestion_id = _create_ingestion(connection)
        row = connection.execute(
            "SELECT source_name, ingested_at, format_name FROM ingestions WHERE id = ?",
            (ingestion_id,),
        ).fetchone()

    assert ingestion_id == 1
    assert dict(row) == {
        "source_name": SOURCE_NAME,
        "ingested_at": "2026-01-15T09:00:02.000000Z",
        "format_name": "jsonl-v1",
    }


def test_batch_inserts_events_and_errors_with_audit_data(database_path) -> None:
    events = _healthy_events()

    with database_connection(database_path) as connection:
        ingestion_id = _create_ingestion(connection)
        event_ids = EventRepository(connection).insert_many(ingestion_id, events)
        error_id = ParseErrorRepository(connection).insert(ingestion_id, _parse_error(5))
        rows = connection.execute(
            """
            SELECT source_line_number, timestamp, raw_line
            FROM events WHERE ingestion_id = ? ORDER BY source_line_number
            """,
            (ingestion_id,),
        ).fetchall()
        error_row = connection.execute(
            "SELECT source_line_number, raw_line FROM parse_errors WHERE id = ?", (error_id,)
        ).fetchone()

    assert len(event_ids) == 4
    assert [row["source_line_number"] for row in rows] == [1, 2, 3, 4]
    assert rows[1]["timestamp"] == "2026-01-15T09:00:00.004000Z"
    assert rows[0]["raw_line"] == events[0].raw_line
    assert dict(error_row) == {"source_line_number": 5, "raw_line": "not valid JSON"}


def test_duplicate_line_handling_prevents_partial_batch_inserts(database_path) -> None:
    events = _healthy_events()

    with database_connection(database_path) as connection:
        ingestion_id = _create_ingestion(connection)
        repository = EventRepository(connection)
        repository.insert(ingestion_id, events[0])

        with pytest.raises(sqlite3.IntegrityError):
            repository.insert(ingestion_id, events[0])
        with pytest.raises(ValueError, match="duplicate source line number"):
            repository.insert_many(ingestion_id, [events[1], events[1]])

        count = connection.execute(
            "SELECT COUNT(*) FROM events WHERE ingestion_id = ?", (ingestion_id,)
        ).fetchone()[0]

    assert count == 1


def test_repositories_reject_conflicting_outcomes_for_a_source_line(database_path) -> None:
    events = _healthy_events()

    with database_connection(database_path) as connection:
        ingestion_id = _create_ingestion(connection)
        event_repository = EventRepository(connection)
        error_repository = ParseErrorRepository(connection)
        error_repository.insert(ingestion_id, _parse_error(1))

        with pytest.raises(ConflictingParseOutcomeError, match="parse_errors"):
            event_repository.insert(ingestion_id, events[0])

        event_repository.insert(ingestion_id, events[1])
        with pytest.raises(ConflictingParseOutcomeError, match="events"):
            error_repository.insert(ingestion_id, _parse_error(2))


def test_repositories_require_source_metadata_to_match_ingestion(database_path) -> None:
    event = _healthy_events()[0]

    with database_connection(database_path) as connection:
        ingestion_id = _create_ingestion(connection)
        with pytest.raises(ValueError, match="does not match ingestion source"):
            EventRepository(connection).insert(
                ingestion_id,
                event.model_copy(
                    update={"source": SourceMetadata(source_name="other.jsonl", line_number=1)}
                ),
            )

        with pytest.raises(ValueError, match="does not match ingestion source"):
            ParseErrorRepository(connection).insert(
                ingestion_id, _parse_error(2, source_name="other.jsonl")
            )


def test_repositories_do_not_commit_and_caller_can_roll_back(database_path) -> None:
    event = _healthy_events()[0]

    with pytest.raises(RuntimeError, match="force rollback"):
        with database_connection(database_path) as connection:
            ingestion_id = _create_ingestion(connection)
            EventRepository(connection).insert(ingestion_id, event)
            raise RuntimeError("force rollback")

    with database_connection(database_path) as connection:
        ingestion_count = connection.execute("SELECT COUNT(*) FROM ingestions").fetchone()[0]
        event_count = connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    assert ingestion_count == 0
    assert event_count == 0


def test_in_memory_database_can_be_initialized_on_its_open_connection() -> None:
    connection = connect_database(":memory:")
    try:
        initialize_connection(connection)
        ingestion_id = _create_ingestion(connection)
        assert ingestion_id == 1
    finally:
        connection.close()


def test_batch_writes_require_outer_transaction(database_path) -> None:
    event = _healthy_events()[0]
    with database_connection(database_path) as connection:
        ingestion_id = _create_ingestion(connection)

    connection = connect_database(database_path)
    try:
        assert not connection.in_transaction
        with pytest.raises(RuntimeError, match="active caller-owned transaction"):
            EventRepository(connection).insert(ingestion_id, event)
        assert not connection.in_transaction
    finally:
        connection.close()

    with database_connection(database_path) as connection:
        event_count = connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    assert event_count == 0
