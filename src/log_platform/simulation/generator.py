"""Deterministic scenarios for a small simulated application."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Iterable

from .models import LogEvent


class Scenario(StrEnum):
    """Known request flows used as a reliable baseline for later milestones."""

    HEALTHY = "healthy"
    AUTH_FAILURE = "auth-failure"
    ORDER_SERVICE_FAILURE = "order-service-failure"


DEFAULT_START_TIME = datetime(2026, 1, 15, 9, 0, 0, tzinfo=UTC)


def generate_events(
    scenario: Scenario | str = Scenario.HEALTHY,
    start_time: datetime | None = None,
) -> list[LogEvent]:
    """Generate one deterministic request flow for *scenario*.

    Determinism is intentional: tests and later detector experiments need a known
    sequence of events. A caller may choose a different UTC start time for a run.
    """
    scenario = Scenario(scenario)
    current_time = start_time or DEFAULT_START_TIME
    request_id = f"req-{scenario.value}-001"
    trace_id = f"trace-{scenario.value}-001"

    def event(
        offset_ms: int,
        level: str,
        service: str,
        event_type: str,
        message: str,
        **details: int | str,
    ) -> LogEvent:
        return LogEvent(
            timestamp=current_time + timedelta(milliseconds=offset_ms),
            level=level,
            service=service,
            event_type=event_type,
            message=message,
            request_id=request_id,
            trace_id=trace_id,
            **details,
        )

    events = [
        event(
            0,
            "INFO",
            "api-gateway",
            "request.received",
            "Received POST /orders request",
        ),
        event(
            4,
            "INFO",
            "auth-service",
            "auth.token_validated",
            "Validated bearer token",
            duration_ms=3,
        ),
    ]

    if scenario is Scenario.HEALTHY:
        events.extend(
            [
                event(
                    11,
                    "INFO",
                    "order-service",
                    "order.created",
                    "Created order",
                    status_code=201,
                    duration_ms=6,
                ),
                event(
                    14,
                    "INFO",
                    "api-gateway",
                    "request.completed",
                    "Completed POST /orders request",
                    status_code=201,
                    duration_ms=14,
                ),
            ]
        )
    elif scenario is Scenario.AUTH_FAILURE:
        events[-1] = event(
            4,
            "WARN",
            "auth-service",
            "auth.token_rejected",
            "Rejected expired bearer token",
            status_code=401,
            error_code="TOKEN_EXPIRED",
            duration_ms=3,
        )
        events.append(
            event(
                6,
                "WARN",
                "api-gateway",
                "request.completed",
                "Rejected POST /orders request",
                status_code=401,
                duration_ms=6,
            )
        )
    elif scenario is Scenario.ORDER_SERVICE_FAILURE:
        events.extend(
            [
                event(
                    1200,
                    "ERROR",
                    "order-service",
                    "database.timeout",
                    "Timed out while reserving inventory in database",
                    error_code="DATABASE_TIMEOUT",
                    duration_ms=1189,
                ),
                event(
                    1205,
                    "ERROR",
                    "api-gateway",
                    "request.completed",
                    "Failed POST /orders request",
                    status_code=503,
                    error_code="UPSTREAM_UNAVAILABLE",
                    duration_ms=1205,
                ),
            ]
        )

    return events


def render_json_lines(events: Iterable[LogEvent]) -> str:
    """Serialize events as newline-delimited JSON, the simulator's raw-log output."""
    return "\n".join(json.dumps(event.as_dict(), sort_keys=True) for event in events) + "\n"
