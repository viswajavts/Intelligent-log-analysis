"""Tests for incremental, transactional JSONL file ingestion."""

from __future__ import annotations

import sqlite3

import pytest

from log_platform.ingestion import ingest_jsonl_file, pipeline
from log_platform.simulation import Scenario, generate_events, render_json_lines
from log_platform.storage import (
    EventFilters,
    EventRepository,
    ParseErrorRepository,
    database_connection,
)


def _write_scenario_file(tmp_path, scenario: Scenario = Scenario.HEALTHY):
    log_path = tmp_path / f"{scenario.value}.jsonl"
    log_path.write_text(render_json_lines(generate_events(scenario)), encoding="utf-8")
    return log_path


def test_ingests_valid_file_and_persists_auditable_events(tmp_path) -> None:
    log_path = _write_scenario_file(tmp_path)
    database_path = tmp_path / "logs.sqlite3"

    summary = ingest_jsonl_file(log_path, database_path)

    assert summary.source_name == str(log_path)
    assert summary.total_lines == 4
    assert summary.successful_events == 4
    assert summary.parsing_errors == 0
    with database_connection(database_path) as connection:
        events = EventRepository(connection).find(EventFilters(ingestion_id=summary.ingestion_id))

    assert len(events) == 4
    assert {event.source.line_number for event in events} == {1, 2, 3, 4}
    assert all(event.source.source_name == str(log_path) for event in events)
    assert all(event.raw_line.endswith("\n") for event in events)


def test_mixed_records_store_expected_parse_errors(tmp_path) -> None:
    valid_lines = render_json_lines(generate_events(Scenario.HEALTHY)).splitlines()
    log_path = tmp_path / "mixed.jsonl"
    log_path.write_text(
        "\n".join([valid_lines[0], "not json", valid_lines[1], "", valid_lines[2]]) + "\n",
        encoding="utf-8",
    )
    database_path = tmp_path / "logs.sqlite3"

    summary = ingest_jsonl_file(log_path, database_path, batch_size=2)

    assert (summary.total_lines, summary.successful_events, summary.parsing_errors) == (5, 3, 2)
    with database_connection(database_path) as connection:
        events = EventRepository(connection).find(EventFilters(ingestion_id=summary.ingestion_id))
        errors = ParseErrorRepository(connection).find_by_ingestion(summary.ingestion_id)

    assert {event.source.line_number for event in events} == {1, 3, 5}
    assert [error.source.line_number for error in errors] == [2, 4]
    assert [error.error_code for error in errors] == ["malformed_json", "empty_line"]


def test_empty_file_creates_an_empty_ingestion(tmp_path) -> None:
    log_path = tmp_path / "empty.jsonl"
    log_path.write_text("", encoding="utf-8")
    database_path = tmp_path / "logs.sqlite3"

    summary = ingest_jsonl_file(log_path, database_path)

    assert (summary.total_lines, summary.successful_events, summary.parsing_errors) == (0, 0, 0)
    with database_connection(database_path) as connection:
        ingestion_count = connection.execute("SELECT COUNT(*) FROM ingestions").fetchone()[0]

    assert ingestion_count == 1


def test_missing_file_rolls_back_its_ingestion_record(tmp_path) -> None:
    missing_path = tmp_path / "missing.jsonl"
    database_path = tmp_path / "logs.sqlite3"

    with pytest.raises(FileNotFoundError):
        ingest_jsonl_file(missing_path, database_path)

    with database_connection(database_path) as connection:
        ingestion_count = connection.execute("SELECT COUNT(*) FROM ingestions").fetchone()[0]

    assert ingestion_count == 0


def test_multiple_batches_keep_global_line_numbers(tmp_path) -> None:
    valid_lines = render_json_lines(generate_events(Scenario.HEALTHY)).splitlines()
    log_path = tmp_path / "batched.jsonl"
    log_path.write_text(
        "\n".join([valid_lines[0], "not json", *valid_lines[1:]]) + "\n",
        encoding="utf-8",
    )
    database_path = tmp_path / "logs.sqlite3"

    summary = ingest_jsonl_file(log_path, database_path, batch_size=2)

    assert (summary.total_lines, summary.successful_events, summary.parsing_errors) == (5, 4, 1)
    with database_connection(database_path) as connection:
        events = EventRepository(connection).find(EventFilters(ingestion_id=summary.ingestion_id))
        errors = ParseErrorRepository(connection).find_by_ingestion(summary.ingestion_id)

    assert {event.source.line_number for event in events} == {1, 3, 4, 5}
    assert errors[0].source.line_number == 2


def test_repeated_imports_create_separate_ingestions(tmp_path) -> None:
    log_path = _write_scenario_file(tmp_path, Scenario.AUTH_FAILURE)
    database_path = tmp_path / "logs.sqlite3"

    first = ingest_jsonl_file(log_path, database_path)
    second = ingest_jsonl_file(log_path, database_path)

    assert first.ingestion_id != second.ingestion_id
    with database_connection(database_path) as connection:
        total_events = connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        ingestion_count = connection.execute("SELECT COUNT(*) FROM ingestions").fetchone()[0]

    assert total_events == 6
    assert ingestion_count == 2


def test_later_batch_database_failure_rolls_back_all_outcomes(tmp_path, monkeypatch) -> None:
    log_path = _write_scenario_file(tmp_path)
    database_path = tmp_path / "logs.sqlite3"
    original_insert_many = pipeline.EventRepository.insert_many
    calls = 0

    def fail_on_second_batch(self, ingestion_id, events):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise sqlite3.OperationalError("simulated later-batch database failure")
        return original_insert_many(self, ingestion_id, events)

    monkeypatch.setattr(pipeline.EventRepository, "insert_many", fail_on_second_batch)

    with pytest.raises(sqlite3.OperationalError, match="later-batch"):
        ingest_jsonl_file(log_path, database_path, batch_size=2)

    with database_connection(database_path) as connection:
        counts = connection.execute(
            "SELECT (SELECT COUNT(*) FROM ingestions), (SELECT COUNT(*) FROM events)"
        ).fetchone()

    assert tuple(counts) == (0, 0)


@pytest.mark.parametrize("batch_size", [0, -1, True, "10"])
def test_invalid_batch_size_is_rejected(tmp_path, batch_size) -> None:
    log_path = _write_scenario_file(tmp_path)

    with pytest.raises(ValueError, match="batch_size"):
        ingest_jsonl_file(log_path, tmp_path / "logs.sqlite3", batch_size=batch_size)
