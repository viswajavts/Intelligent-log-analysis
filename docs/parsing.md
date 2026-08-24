# JSON Lines Parsing and Normalization (v1)

Milestone 2 treats every JSON Lines record as untrusted external input. It does not reuse the simulator's `LogEvent` objects: it receives raw text and produces one explicit result per input line.

## Outcomes

Each raw line becomes a `ParseResult` containing exactly one of:

- `NormalizedEvent`: a validated event with a stable schema.
- `ParseError`: an auditable failure that includes the source name, line number, original raw line, an error code, and a useful message.

Batch parsing preserves source order. A bad line never prevents following lines from being processed, and it is never silently discarded.

## Normalized event contract

The normalized event retains the documented v1 fields: UTC timestamp, level, service, event type, message, request ID, trace ID, and optional status code, duration, and error code. It also adds:

- `source`: source name and one-based line number.
- `raw_line`: the original unmodified line for auditability.

The parser accepts only JSON objects with fields documented in [log-format.md](log-format.md). Required text fields must be non-empty. Timestamps must be valid ISO-8601 UTC values with a `Z` suffix; levels are `INFO`, `WARN`, or `ERROR`; status codes are 100–599; and durations are non-negative integers.

## Why Pydantic now

Pydantic defines the stable event and outcome models in one place and validates their constraints at construction. The small JSONL parser still performs format-specific checks so it can return focused parsing errors such as `malformed_json` or `missing_required_field` rather than exposing framework-specific exceptions to later layers.
