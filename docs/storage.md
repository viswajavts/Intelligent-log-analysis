# SQLite Storage (Milestones 3.1–3.3)

Milestone 3.1 introduces the local SQLite schema and safe connection lifecycle. Milestone 3.2 adds repository classes that insert already-parsed Pydantic models. Milestone 3.3 adds validated event retrieval and counting. Ingestion orchestration and command-line commands remain out of scope.

## Timestamp convention

All stored timestamps are UTC ISO-8601 text ending in `Z`, matching the raw JSONL contract. Repositories serialize every timestamp with exactly six fractional-second digits; for example: `2026-01-15T09:00:01.205000Z`. This preserves lexical chronological ordering for timestamps expressed at the same UTC offset.

## Tables

- `ingestions` records one import attempt, including its source name, import time, and format name.
- `events` stores the fields of a successful `NormalizedEvent`, linked to its ingestion.
- `parse_errors` stores the fields of a `ParseError`, linked to its ingestion.

`source_line_number` is positive and unique within each outcome table for an ingestion. Keeping the original `raw_line` in both outcome tables preserves auditability.

## Repositories and transactions

- `IngestionRepository.create(...)` inserts an ingestion and returns its generated ID.
- `EventRepository` inserts one or many `NormalizedEvent` values.
- `ParseErrorRepository` inserts one or many `ParseError` values.

All repository constructors receive an existing SQLite connection. Repository methods use parameterized SQL, do not commit, and validate that each model's `source.source_name` matches the `ingestions.source_name` record. Batch writes require an active caller-owned transaction; this prevents a repository savepoint from becoming SQLite's outermost transaction and committing on release. This allows callers to put an ingestion, its valid events, and its parsing errors in one transaction.

Batch writes use a SQLite savepoint: a failed batch is rolled back without committing or rolling back other caller-owned work. Repository operations also reject an attempt to store an event and parsing error for the same ingestion and source line.

## Retrieval and filtering

`EventFilters` validates optional filters for service, level, request ID, trace ID, ingestion ID, status code, minimum duration, and an inclusive UTC timestamp range. Filters combine with `AND` conditions. `EventRepository.find(filters)` returns `NormalizedEvent` objects ordered by `timestamp DESC, id DESC`; `count(filters)` uses the same conditions but ignores pagination.

Results default to 100 rows and accept a maximum of 1,000 rows, with a non-negative offset. Values are always parameterized. SQL column fragments come only from a fixed internal allow-list, never from caller input.

`ParseErrorRepository.find_by_ingestion(ingestion_id, limit, offset)` returns `ParseError` objects ordered by source line number. Retrieved models retain raw lines and source metadata.

## Connection and initialization behavior

`connect_database(path)` enables SQLite foreign-key enforcement for every connection. `database_connection(path)` commits successful work, rolls back failed work, and always closes the connection. `initialize_database(path)` reads `schema.sql` and can be called repeatedly without changing an existing schema.

Database paths are supplied by callers. Parent directories are created for file-backed paths. `:memory:` is supported, but it has an important SQLite limitation: every connection gets a separate temporary database. Therefore, `initialize_database(":memory:")` cannot prepare a later connection. For an in-memory database, call `initialize_connection(connection)` on the same connection returned by `connect_database(":memory:")`.

## Indexes

The schema includes non-redundant indexes for planned filtering by timestamp, service plus timestamp, level plus timestamp, request ID, and trace ID. SQLite automatically creates indexes for the `UNIQUE (ingestion_id, source_line_number)` constraints, so no duplicate indexes are declared.

Representative `EXPLAIN QUERY PLAN` checks show:

| Filter | Observed plan behavior |
| --- | --- |
| Service | Uses `idx_events_service_timestamp`; joins ingestion by primary key. |
| Level | Uses `idx_events_level_timestamp`; joins ingestion by primary key. |
| UTC timestamp range | Uses `idx_events_timestamp`; joins ingestion by primary key. |
| Trace ID | Uses `idx_events_trace_id`, then a temporary sort to maintain required `timestamp DESC, id DESC` ordering. |

No index was added for this milestone. A composite trace-and-order index would only be justified after representative data volume and query frequency show that the temporary sort is a measurable concern.
