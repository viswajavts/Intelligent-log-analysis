"""Tests for SQLite schema initialization and database-level constraints."""

from __future__ import annotations

import sqlite3

import pytest

from log_platform.storage import database_connection, initialize_database

INGESTED_AT = "2026-01-15T09:00:02.000000Z"
EVENT_TIMESTAMP = "2026-01-15T09:00:00.004000Z"


@pytest.fixture
def database_path(tmp_path):
    return tmp_path / "logs.sqlite3"


def _insert_ingestion(connection: sqlite3.Connection) -> int:
    cursor = connection.execute(
        """
        INSERT INTO ingestions (source_name, ingested_at, format_name)
        VALUES (?, ?, ?)
        """,
        ("simulated-orders.jsonl", INGESTED_AT, "jsonl-v1"),
    )
    return cursor.lastrowid


def _insert_event(
    connection: sqlite3.Connection,
    ingestion_id: int,
    *,
    source_line_number: int = 1,
    level: str = "INFO",
    status_code: int | None = None,
    duration_ms: int | None = 4,
    timestamp: str = EVENT_TIMESTAMP,
) -> None:
    connection.execute(
        """
        INSERT INTO events (
            ingestion_id, source_line_number, timestamp, level, service, event_type,
            message, request_id, trace_id, status_code, duration_ms, error_code, raw_line
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ingestion_id,
            source_line_number,
            timestamp,
            level,
            "api-gateway",
            "request.received",
            "Received POST /orders request",
            "request-1",
            "trace-1",
            status_code,
            duration_ms,
            None,
            '{"event_type":"request.received"}',
        ),
    )


def test_initialization_is_idempotent_and_creates_expected_tables(database_path) -> None:
    initialize_database(database_path)
    initialize_database(database_path)

    with database_connection(database_path) as connection:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    assert {"ingestions", "events", "parse_errors"}.issubset(tables)


def test_each_connection_enforces_foreign_keys(database_path) -> None:
    initialize_database(database_path)

    with database_connection(database_path) as connection:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            _insert_event(connection, ingestion_id=999)


def test_event_constraints_prevent_invalid_or_duplicate_data(database_path) -> None:
    initialize_database(database_path)

    with database_connection(database_path) as connection:
        ingestion_id = _insert_ingestion(connection)
        _insert_event(connection, ingestion_id)

        with pytest.raises(sqlite3.IntegrityError):
            _insert_event(connection, ingestion_id)
        with pytest.raises(sqlite3.IntegrityError):
            _insert_event(connection, ingestion_id, source_line_number=0)
        with pytest.raises(sqlite3.IntegrityError):
            _insert_event(connection, ingestion_id, source_line_number=2, level="DEBUG")
        with pytest.raises(sqlite3.IntegrityError):
            _insert_event(connection, ingestion_id, source_line_number=3, status_code=99)
        with pytest.raises(sqlite3.IntegrityError):
            _insert_event(connection, ingestion_id, source_line_number=4, duration_ms=-1)
        with pytest.raises(sqlite3.IntegrityError):
            _insert_event(
                connection,
                ingestion_id,
                source_line_number=5,
                timestamp="2026-01-15T09:00:00+00:00",
            )


def test_parse_error_constraints_and_foreign_key_are_enforced(database_path) -> None:
    initialize_database(database_path)

    with database_connection(database_path) as connection:
        ingestion_id = _insert_ingestion(connection)
        values = (ingestion_id, 2, "malformed_json", "Unexpected end of input", "{")
        connection.execute(
            """
            INSERT INTO parse_errors (
                ingestion_id, source_line_number, error_code, message, raw_line
            ) VALUES (?, ?, ?, ?, ?)
            """,
            values,
        )

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO parse_errors (
                    ingestion_id, source_line_number, error_code, message, raw_line
                ) VALUES (?, ?, ?, ?, ?)
                """,
                values,
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO parse_errors (
                    ingestion_id, source_line_number, error_code, message, raw_line
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (ingestion_id, 0, "empty_line", "line is empty", ""),
            )
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            connection.execute(
                """
                INSERT INTO parse_errors (
                    ingestion_id, source_line_number, error_code, message, raw_line
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (999, 1, "empty_line", "line is empty", ""),
            )


def test_database_connection_closes_after_context_exits(database_path) -> None:
    initialize_database(database_path)

    with database_connection(database_path) as connection:
        assert connection.execute("SELECT 1").fetchone()[0] == 1

    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        connection.execute("SELECT 1")


def test_configurable_nested_database_path_is_created(tmp_path) -> None:
    database_path = tmp_path / "runtime" / "local" / "logs.sqlite3"

    initialize_database(database_path)

    assert database_path.exists()
    with database_connection(database_path) as connection:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
