# Simulator Log Format (v1)

Milestone 1 emits **JSON Lines**: one JSON object per line, suitable for a person to inspect and for a later parser to read incrementally. We use JSON here because it keeps the first parsing milestone focused on validation and normalization rather than fragile string splitting. Supporting other formats remains a future requirement.

## Required fields

| Field | Type | Meaning |
| --- | --- | --- |
| `timestamp` | UTC ISO-8601 string | Time at which the service emitted the event, ending in `Z`. |
| `level` | string | `INFO`, `WARN`, or `ERROR`. |
| `service` | string | Logical source service: `api-gateway`, `auth-service`, or `order-service`. |
| `event_type` | string | Stable machine-oriented event name, such as `request.completed`. |
| `message` | string | Human-readable event description. |
| `request_id` | string | Identifier shared by events in one simulated request. |
| `trace_id` | string | Identifier shared across the simulated distributed request flow. |

## Optional fields

| Field | Type | Meaning |
| --- | --- | --- |
| `status_code` | integer | HTTP-style request outcome where applicable. |
| `duration_ms` | integer | Work or request duration in milliseconds. |
| `error_code` | string | Stable, machine-oriented failure classification. |

## Example

```json
{"duration_ms": 1205, "error_code": "UPSTREAM_UNAVAILABLE", "event_type": "request.completed", "level": "ERROR", "message": "Failed POST /orders request", "request_id": "req-order-service-failure-001", "service": "api-gateway", "status_code": 503, "timestamp": "2026-01-15T09:00:01.205000Z", "trace_id": "trace-order-service-failure-001"}
```

## Available deterministic scenarios

- `healthy`: authenticated order creation succeeds (`201`).
- `auth-failure`: an expired token is rejected (`401`) before `order-service` is called.
- `order-service-failure`: an inventory database timeout in `order-service` propagates to the gateway as `503`.

The fixed default timestamps and IDs make expected behavior easy to test. The future parser will consume rendered lines as raw input and should report malformed records rather than silently dropping them.
