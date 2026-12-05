# JSONL Ingestion Pipeline (Milestone 3.4)

`ingest_jsonl_file(log_file_path, database_path, batch_size=1000)` connects parsing and storage without changing either component's contract.

## Workflow

```text
Log file (read one line at a time)
  -> parse_json_line(raw line, global line number, source path)
  -> NormalizedEvent or ParseError
  -> batches of at most 1,000 outcomes by default
  -> one SQLite transaction
  -> IngestionSummary
```

The pipeline creates one `ingestions` row per import, including empty imports. A repeated import of the same file intentionally creates a new ingestion record.

## Transaction behavior

The pipeline initializes the schema on its one open connection, explicitly starts an outer transaction, and then creates the ingestion row. Repository batch savepoints are nested inside that transaction. It commits only after the entire file has been read, parsed, and stored.

Malformed or invalid log records are expected: they become stored `ParseError` rows and do not fail the import. Unexpected file-reading, parser, or database failures roll back the ingestion row and every event/error written by that import. File and database resources are always closed.

## Provenance and summary

The source name is the supplied file path string. Each line keeps that source, its global one-based line number, and its original raw text (including a trailing newline when present). `IngestionSummary` returns the ingestion ID, source name, total lines, event count, and parsing-error count; it enforces that total lines equal the two outcome counts combined.

## Command-line usage

After installing the project, import a file with:

```bash
ingest-logs order-failure.jsonl --database data/logs.sqlite3 --batch-size 1000
```

Use `--output json` when another program consumes the summary:

```bash
ingest-logs order-failure.jsonl --database data/logs.sqlite3 --output json
```

`ingest-logs` may create and initialize the specified database. In contrast, the read-only commands require an existing database and never create one:

```bash
query-logs --database data/logs.sqlite3 --trace-id trace-order-service-failure-001
query-parse-errors --database data/logs.sqlite3 --ingestion-id 1 --output json
```
