"""Tests for the deterministic synthetic log simulator."""

from __future__ import annotations

import json

import pytest

from log_platform.simulation import Scenario, generate_events, render_json_lines


def test_healthy_flow_has_shared_trace_and_successful_completion() -> None:
    events = generate_events(Scenario.HEALTHY)

    assert len(events) == 4
    assert {event.trace_id for event in events} == {"trace-healthy-001"}
    assert {event.request_id for event in events} == {"req-healthy-001"}
    assert events[-1].service == "api-gateway"
    assert events[-1].status_code == 201
    assert all(event.level == "INFO" for event in events)


def test_auth_failure_stops_before_order_service() -> None:
    events = generate_events(Scenario.AUTH_FAILURE)

    assert [event.service for event in events] == ["api-gateway", "auth-service", "api-gateway"]
    assert events[1].event_type == "auth.token_rejected"
    assert events[1].error_code == "TOKEN_EXPIRED"
    assert events[-1].status_code == 401


def test_order_service_failure_preserves_error_evidence() -> None:
    events = generate_events(Scenario.ORDER_SERVICE_FAILURE)

    assert events[-2].service == "order-service"
    assert events[-2].event_type == "database.timeout"
    assert events[-2].error_code == "DATABASE_TIMEOUT"
    assert events[-1].status_code == 503
    assert events[-1].duration_ms == 1205


def test_json_lines_are_parseable_and_omit_empty_optional_fields() -> None:
    output = render_json_lines(generate_events(Scenario.HEALTHY))
    records = [json.loads(line) for line in output.splitlines()]

    assert len(records) == 4
    assert records[0]["timestamp"].endswith("Z")
    assert records[0]["service"] == "api-gateway"
    assert "status_code" not in records[0]
    assert records[-1]["status_code"] == 201


def test_unknown_scenario_is_rejected() -> None:
    with pytest.raises(ValueError, match="not-a-scenario"):
        generate_events("not-a-scenario")
