"""Thin argparse commands for ingestion and local SQLite log inspection."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from log_platform.ingestion import ingest_jsonl_file
from log_platform.storage import (
    EventFilters,
    EventRepository,
    ParseErrorRepository,
    connect_database,
)

EXIT_SUCCESS = 0
EXIT_OPERATION_ERROR = 1
EXIT_ARGUMENT_ERROR = 2


def ingest_main(argv: Sequence[str] | None = None) -> int:
    """Run the ``ingest-logs`` command."""
    parser = argparse.ArgumentParser(description="Parse and store a JSON Lines log file.")
    parser.add_argument("log_file", help="Path to the JSONL log file to import.")
    parser.add_argument("--database", required=True, help="SQLite database path.")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Records per write batch (default: 1000).",
    )
    _add_output_argument(parser)
    args = parser.parse_args(argv)

    try:
        summary = ingest_jsonl_file(args.log_file, args.database, batch_size=args.batch_size)
    except ValueError as error:
        return _argument_error(error)
    except (OSError, sqlite3.Error) as error:
        return _operation_error(error)

    if args.output == "json":
        _write_json(asdict(summary))
    else:
        print("Ingestion completed")
        print(f"Ingestion ID: {summary.ingestion_id}")
        print(f"Source: {summary.source_name}")
        print(f"Total lines: {summary.total_lines}")
        print(f"Successful events: {summary.successful_events}")
        print(f"Parsing errors: {summary.parsing_errors}")
    return EXIT_SUCCESS


def query_logs_main(argv: Sequence[str] | None = None) -> int:
    """Run the ``query-logs`` command."""
    parser = argparse.ArgumentParser(description="Query stored normalized log events.")
    parser.add_argument("--database", required=True, help="Existing SQLite database path.")
    parser.add_argument("--service", help="Exact service name.")
    parser.add_argument("--level", choices=["INFO", "WARN", "ERROR"], help="Event severity.")
    parser.add_argument("--request-id", help="Exact request identifier.")
    parser.add_argument("--trace-id", help="Exact trace identifier.")
    parser.add_argument("--ingestion-id", type=int, help="Ingestion identifier.")
    parser.add_argument("--status-code", type=int, help="HTTP-style status code.")
    parser.add_argument("--min-duration-ms", type=int, help="Minimum duration in milliseconds.")
    parser.add_argument("--start-timestamp", help="Inclusive UTC ISO-8601 timestamp.")
    parser.add_argument("--end-timestamp", help="Inclusive UTC ISO-8601 timestamp.")
    parser.add_argument("--limit", type=int, default=100, help="Maximum rows (default: 100).")
    parser.add_argument("--offset", type=int, default=0, help="Rows to skip (default: 0).")
    _add_output_argument(parser)
    args = parser.parse_args(argv)

    try:
        filters = EventFilters(
            service=args.service,
            level=args.level,
            request_id=args.request_id,
            trace_id=args.trace_id,
            ingestion_id=args.ingestion_id,
            status_code=args.status_code,
            min_duration_ms=args.min_duration_ms,
            start_timestamp=args.start_timestamp,
            end_timestamp=args.end_timestamp,
            limit=args.limit,
            offset=args.offset,
        )
        connection = _open_existing_database(args.database)
    except ValidationError as error:
        return _argument_error(error)
    except (OSError, sqlite3.Error) as error:
        return _operation_error(error)

    try:
        repository = EventRepository(connection)
        events = repository.find(filters)
        total = repository.count(filters)
    except sqlite3.Error as error:
        return _operation_error(error)
    finally:
        connection.close()

    if args.output == "json":
        _write_json(
            {
                "total_matching_events": total,
                "returned_events": len(events),
                "events": [event.model_dump(mode="json") for event in events],
            }
        )
    else:
        print(f"Total matching events: {total}")
        print(f"Returned events: {len(events)}")
        for event in events:
            _print_event(event.model_dump(mode="json"))
    return EXIT_SUCCESS


def query_parse_errors_main(argv: Sequence[str] | None = None) -> int:
    """Run the ``query-parse-errors`` command."""
    parser = argparse.ArgumentParser(description="Query parsing errors for one ingestion.")
    parser.add_argument("--database", required=True, help="Existing SQLite database path.")
    parser.add_argument("--ingestion-id", required=True, type=int, help="Ingestion identifier.")
    parser.add_argument("--limit", type=int, default=100, help="Maximum rows (default: 100).")
    parser.add_argument("--offset", type=int, default=0, help="Rows to skip (default: 0).")
    _add_output_argument(parser)
    args = parser.parse_args(argv)

    connection: sqlite3.Connection | None = None
    try:
        connection = _open_existing_database(args.database)
        errors = ParseErrorRepository(connection).find_by_ingestion(
            args.ingestion_id,
            limit=args.limit,
            offset=args.offset,
        )
    except ValueError as error:
        return _argument_error(error)
    except (OSError, sqlite3.Error) as error:
        return _operation_error(error)
    finally:
        if connection is not None:
            connection.close()

    if args.output == "json":
        _write_json(
            {
                "ingestion_id": args.ingestion_id,
                "returned_parse_errors": len(errors),
                "parse_errors": [error.model_dump(mode="json") for error in errors],
            }
        )
    else:
        print(f"Ingestion ID: {args.ingestion_id}")
        print(f"Returned parsing errors: {len(errors)}")
        for error in errors:
            source = error.source
            print(
                f"{source.source_name}:{source.line_number} "
                f"{error.error_code}: {error.message}"
            )
    return EXIT_SUCCESS


def _add_output_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--output",
        choices=["human", "json"],
        default="human",
        help="Output format (default: human).",
    )


def _open_existing_database(database_path: str) -> sqlite3.Connection:
    path = Path(database_path)
    if not path.is_file():
        raise FileNotFoundError(f"database does not exist: {path}")
    return connect_database(path)


def _write_json(value: dict[str, Any]) -> None:
    json.dump(value, sys.stdout, sort_keys=True)
    sys.stdout.write("\n")


def _print_event(event: dict[str, Any]) -> None:
    optional_details = []
    if event["status_code"] is not None:
        optional_details.append(f"status={event['status_code']}")
    if event["duration_ms"] is not None:
        optional_details.append(f"duration_ms={event['duration_ms']}")
    if event["error_code"] is not None:
        optional_details.append(f"error_code={event['error_code']}")
    details = f" {' '.join(optional_details)}" if optional_details else ""
    source = event["source"]
    print(
        f"{event['timestamp']} [{event['level']}] {event['service']} "
        f"{event['event_type']} request_id={event['request_id']} "
        f"trace_id={event['trace_id']}{details} "
        f"source={source['source_name']}:{source['line_number']} — {event['message']}"
    )


def _argument_error(error: Exception) -> int:
    print(f"error: {error}", file=sys.stderr)
    return EXIT_ARGUMENT_ERROR


def _operation_error(error: Exception) -> int:
    print(f"error: {error}", file=sys.stderr)
    return EXIT_OPERATION_ERROR
