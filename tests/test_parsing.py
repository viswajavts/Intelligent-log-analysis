"""Tests for JSONL parsing and normalized event validation."""

from __future__ import annotations

import json

from log_platform.parsing import parse_json_line, parse_json_lines
from log_platform.simulation import Scenario, generate_events, render_json_lines


def test_parses_simulator_output_into_auditable_normalized_events() -> None:
    raw_lines = render_json_lines(generate_events(Scenario.ORDER_SERVICE_FAILURE)).splitlines()

    results = parse_json_lines(raw_lines, source_name="simulated-orders.jsonl")

    assert len(results) == 4
    assert all(result.is_success for result in results)
    event = results[-1].event
    assert event is not None
    assert event.service == "api-gateway"
    assert event.level == "ERROR"
    assert event.status_code == 503
    assert event.source.source_name == "simulated-orders.jsonl"
    assert event.source.line_number == 4
    assert event.raw_line == raw_lines[3]


def test_missing_required_field_is_an_explicit_error() -> None:
    raw_line = json.dumps({"timestamp": "2026-01-15T09:00:00Z", "level": "INFO"})

    result = parse_json_line(raw_line, line_number=7, source_name="broken.jsonl")

    assert not result.is_success
    assert result.error is not None
    assert result.error.error_code == "missing_required_field"
    assert "service" in result.error.message
    assert result.error.source.line_number == 7
    assert result.error.raw_line == raw_line


def test_malformed_json_is_an_explicit_error() -> None:
    raw_line = '{"timestamp": "2026-01-15T09:00:00Z",'

    result = parse_json_line(raw_line, line_number=3)

    assert result.error is not None
    assert result.error.error_code == "malformed_json"
    assert "column" in result.error.message
    assert result.error.raw_line == raw_line


def test_invalid_values_are_rejected() -> None:
    raw_record = {
        "timestamp": "2026-01-15T09:00:00+05:30",
        "level": "DEBUG",
        "service": "api-gateway",
        "event_type": "request.received",
        "message": "Received request",
        "request_id": "request-1",
        "trace_id": "trace-1",
    }

    result = parse_json_line(json.dumps(raw_record), line_number=1)

    assert result.error is not None
    assert result.error.error_code == "invalid_field"
    assert "timestamp" in result.error.message


def test_optional_numeric_fields_must_use_integer_json_values() -> None:
    raw_record = {
        "timestamp": "2026-01-15T09:00:00Z",
        "level": "INFO",
        "service": "api-gateway",
        "event_type": "request.received",
        "message": "Received request",
        "request_id": "request-1",
        "trace_id": "trace-1",
        "status_code": "201",
    }

    result = parse_json_line(json.dumps(raw_record), line_number=1)

    assert result.error is not None
    assert result.error.error_code == "invalid_field"
    assert "status_code" in result.error.message


def test_invalid_level_and_numeric_range_are_rejected() -> None:
    raw_record = {
        "timestamp": "2026-01-15T09:00:00Z",
        "level": "DEBUG",
        "service": "api-gateway",
        "event_type": "request.received",
        "message": "Received request",
        "request_id": "request-1",
        "trace_id": "trace-1",
        "duration_ms": -1,
    }

    result = parse_json_line(json.dumps(raw_record), line_number=1)

    assert result.error is not None
    assert result.error.error_code == "invalid_field"
    assert "level" in result.error.message


def test_non_object_json_is_rejected() -> None:
    result = parse_json_line("[]", line_number=2)

    assert result.error is not None
    assert result.error.error_code == "invalid_record"
    assert result.error.message == "JSON value must be an object"


def test_mixed_input_preserves_all_successes_and_failures_in_order() -> None:
    valid = render_json_lines(generate_events(Scenario.HEALTHY)).splitlines()[0]
    results = parse_json_lines([valid, "not json", "", valid], source_name="mixed.jsonl")

    assert [result.is_success for result in results] == [True, False, False, True]
    assert results[1].error is not None
    assert results[1].error.error_code == "malformed_json"
    assert results[2].error is not None
    assert results[2].error.error_code == "empty_line"
    assert results[3].event is not None
    assert results[3].event.source.line_number == 4


def test_unexpected_fields_are_rejected_to_keep_the_contract_explicit() -> None:
    raw_record = {
        "timestamp": "2026-01-15T09:00:00Z",
        "level": "INFO",
        "service": "api-gateway",
        "event_type": "request.received",
        "message": "Received request",
        "request_id": "request-1",
        "trace_id": "trace-1",
        "untracked_data": "not accepted yet",
    }

    result = parse_json_line(json.dumps(raw_record), line_number=1)

    assert result.error is not None
    assert result.error.error_code == "invalid_record"
    assert "untracked_data" in result.error.message
