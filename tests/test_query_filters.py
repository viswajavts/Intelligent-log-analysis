"""Tests for validated event filtering, pagination, and reconstructed models."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from log_platform.parsing import ParseError, SourceMetadata, parse_json_lines
from log_platform.simulation import Scenario, generate_events, render_json_lines
from log_platform.storage import (
    EventFilters,
    EventRepository,
    IngestionRepository,
    ParseErrorRepository,
    database_connection,
    initialize_database,
)

INGESTED_AT = datetime(2026, 1, 15, 9, 1, tzinfo=UTC)
SOURCE_NAME = "query-fixture.jsonl"


@pytest.fixture
def seeded_database(tmp_path):
    database_path = tmp_path / "query.sqlite3"
    initialize_database(database_path)
    with database_connection(database_path) as connection:
        ingestion_id = IngestionRepository(connection).create(SOURCE_NAME, INGESTED_AT, "jsonl-v1")
        EventRepository(connection).insert_many(ingestion_id, _all_scenario_events())
        ParseErrorRepository(connection).insert_many(
            ingestion_id,
            [_error(12), _error(13), _error(14)],
        )
    return database_path, ingestion_id


def _all_scenario_events():
    events = []
    next_line_number = 1
    for scenario in Scenario:
        raw_lines = render_json_lines(generate_events(scenario)).splitlines()
        results = parse_json_lines(raw_lines, source_name=SOURCE_NAME)
        for result in results:
            assert result.event is not None
            events.append(
                result.event.model_copy(
                    update={
                        "source": SourceMetadata(
                            source_name=SOURCE_NAME,
                            line_number=next_line_number,
                        )
                    }
                )
            )
            next_line_number += 1
    return events


def _error(line_number: int) -> ParseError:
    return ParseError(
        source=SourceMetadata(source_name=SOURCE_NAME, line_number=line_number),
        raw_line="not valid JSON",
        error_code="malformed_json",
        message="malformed JSON at column 1",
    )


@pytest.mark.parametrize(
    ("filters", "expected_line_numbers"),
    [
        (EventFilters(service="order-service"), {3, 10}),
        (EventFilters(level="ERROR"), {10, 11}),
        (EventFilters(request_id="req-healthy-001"), {1, 2, 3, 4}),
        (EventFilters(trace_id="trace-auth-failure-001"), {5, 6, 7}),
        (EventFilters(status_code=503), {11}),
        (EventFilters(min_duration_ms=1000), {10, 11}),
    ],
)
def test_individual_filters(seeded_database, filters, expected_line_numbers) -> None:
    database_path, _ = seeded_database

    with database_connection(database_path) as connection:
        events = EventRepository(connection).find(filters)

    assert {event.source.line_number for event in events} == expected_line_numbers


def test_combined_filters_and_count_ignore_pagination(seeded_database) -> None:
    database_path, ingestion_id = seeded_database
    filters = EventFilters(
        ingestion_id=ingestion_id,
        service="api-gateway",
        level="ERROR",
        status_code=503,
        limit=1,
    )

    with database_connection(database_path) as connection:
        repository = EventRepository(connection)
        events = repository.find(filters)
        count = repository.count(filters)

    assert [event.source.line_number for event in events] == [11]
    assert count == 1


def test_ordering_pagination_and_default_limit(seeded_database) -> None:
    database_path, _ = seeded_database

    with database_connection(database_path) as connection:
        repository = EventRepository(connection)
        first_page = repository.find(EventFilters(limit=3))
        second_page = repository.find(EventFilters(limit=3, offset=3))
        all_events = repository.find()

    assert [event.source.line_number for event in first_page] == [11, 10, 4]
    assert [event.source.line_number for event in second_page] == [3, 7, 9]
    assert [event.source.line_number for event in all_events] == [11, 10, 4, 3, 7, 9, 6, 2, 8, 5, 1]


def test_timestamp_boundaries_are_inclusive_and_reconstructed_events_keep_audit_data(
    seeded_database,
) -> None:
    database_path, _ = seeded_database
    filters = EventFilters(
        start_timestamp="2026-01-15T09:00:01.200000Z",
        end_timestamp="2026-01-15T09:00:01.205000Z",
    )

    with database_connection(database_path) as connection:
        events = EventRepository(connection).find(filters)

    assert [event.source.line_number for event in events] == [11, 10]
    assert events[0].timestamp.isoformat() == "2026-01-15T09:00:01.205000+00:00"
    assert events[0].source.source_name == SOURCE_NAME
    assert '"UPSTREAM_UNAVAILABLE"' in events[0].raw_line


def test_empty_results_and_sql_injection_like_input_return_no_rows(seeded_database) -> None:
    database_path, _ = seeded_database
    injection_attempt = "api-gateway' OR 1=1 --"

    with database_connection(database_path) as connection:
        repository = EventRepository(connection)
        events = repository.find(EventFilters(service=injection_attempt))
        count = repository.count(EventFilters(service=injection_attempt))

    assert events == []
    assert count == 0


def test_parse_errors_are_retrieved_by_ingestion_with_pagination(seeded_database) -> None:
    database_path, ingestion_id = seeded_database

    with database_connection(database_path) as connection:
        errors = ParseErrorRepository(connection).find_by_ingestion(
            ingestion_id, limit=2, offset=1
        )

    assert [error.source.line_number for error in errors] == [13, 14]
    assert all(error.source.source_name == SOURCE_NAME for error in errors)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"level": "DEBUG"},
        {"service": "   "},
        {"status_code": 99},
        {"min_duration_ms": -1},
        {"limit": 0},
        {"limit": 1001},
        {"offset": -1},
        {"start_timestamp": "2026-01-15T09:00:00+05:30"},
        {
            "start_timestamp": "2026-01-15T09:00:01Z",
            "end_timestamp": "2026-01-15T09:00:00Z",
        },
    ],
)
def test_invalid_event_filters_are_rejected(kwargs) -> None:
    with pytest.raises(ValidationError):
        EventFilters(**kwargs)


def test_parse_error_pagination_rejects_invalid_values(seeded_database) -> None:
    database_path, ingestion_id = seeded_database

    with database_connection(database_path) as connection:
        repository = ParseErrorRepository(connection)
        with pytest.raises(ValueError, match="limit"):
            repository.find_by_ingestion(ingestion_id, limit=0)
        with pytest.raises(ValueError, match="offset"):
            repository.find_by_ingestion(ingestion_id, offset=-1)
        with pytest.raises(ValueError, match="ingestion_id"):
            repository.find_by_ingestion(0)


def test_event_query_uses_parameterized_values_for_special_characters(seeded_database) -> None:
    database_path, _ = seeded_database

    with database_connection(database_path) as connection:
        repository = EventRepository(connection)
        events = repository.find(EventFilters(request_id="req-healthy-001'; DROP TABLE events; --"))
        table_exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'events'"
        ).fetchone()

    assert events == []
    assert table_exists is not None
