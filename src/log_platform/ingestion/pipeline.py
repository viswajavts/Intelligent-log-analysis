"""Transactional, incremental ingestion of Milestone 1 JSON Lines logs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from os import PathLike
from pathlib import Path

from log_platform.parsing import NormalizedEvent, ParseError, parse_json_line
from log_platform.storage.database import DatabasePath, connect_database, initialize_connection
from log_platform.storage.repository import (
    EventRepository,
    IngestionRepository,
    ParseErrorRepository,
)

DEFAULT_BATCH_SIZE = 1000
JSONL_V1_FORMAT = "jsonl-v1"
LogFilePath = str | PathLike[str]


@dataclass(frozen=True)
class IngestionSummary:
    """Counts and provenance for one completed file import."""

    ingestion_id: int
    source_name: str
    total_lines: int
    successful_events: int
    parsing_errors: int

    def __post_init__(self) -> None:
        if self.ingestion_id < 1:
            raise ValueError("ingestion_id must be positive")
        if min(self.total_lines, self.successful_events, self.parsing_errors) < 0:
            raise ValueError("ingestion counts must not be negative")
        if self.total_lines != self.successful_events + self.parsing_errors:
            raise ValueError("total_lines must equal successful_events plus parsing_errors")


def ingest_jsonl_file(
    log_file_path: LogFilePath,
    database_path: DatabasePath,
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> IngestionSummary:
    """Parse and persist one JSONL file as a single transaction.

    Ordinary malformed records become stored ``ParseError`` values. Unexpected file,
    parser, or database failures roll back the ingestion record and every outcome.
    """
    _validate_batch_size(batch_size)
    log_path = Path(log_file_path)
    source_name = str(log_path)
    connection = connect_database(database_path)
    try:
        initialize_connection(connection)
        connection.execute("BEGIN")
        ingestion_id = IngestionRepository(connection).create(
            source_name,
            datetime.now(UTC),
            JSONL_V1_FORMAT,
        )
        event_repository = EventRepository(connection)
        error_repository = ParseErrorRepository(connection)
        event_batch: list[NormalizedEvent] = []
        error_batch: list[ParseError] = []
        total_lines = 0
        successful_events = 0
        parsing_errors = 0

        with log_path.open("r", encoding="utf-8") as log_file:
            for line_number, raw_line in enumerate(log_file, start=1):
                total_lines += 1
                result = parse_json_line(
                    raw_line,
                    line_number=line_number,
                    source_name=source_name,
                )
                if result.event is not None:
                    event_batch.append(result.event)
                    successful_events += 1
                else:
                    assert result.error is not None
                    error_batch.append(result.error)
                    parsing_errors += 1

                if len(event_batch) + len(error_batch) >= batch_size:
                    _persist_batch(
                        ingestion_id,
                        event_batch,
                        error_batch,
                        event_repository,
                        error_repository,
                    )

        _persist_batch(
            ingestion_id,
            event_batch,
            error_batch,
            event_repository,
            error_repository,
        )
        summary = IngestionSummary(
            ingestion_id=ingestion_id,
            source_name=source_name,
            total_lines=total_lines,
            successful_events=successful_events,
            parsing_errors=parsing_errors,
        )
        connection.commit()
        return summary
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _persist_batch(
    ingestion_id: int,
    event_batch: list[NormalizedEvent],
    error_batch: list[ParseError],
    event_repository: EventRepository,
    error_repository: ParseErrorRepository,
) -> None:
    if event_batch:
        event_repository.insert_many(ingestion_id, event_batch)
        event_batch.clear()
    if error_batch:
        error_repository.insert_many(ingestion_id, error_batch)
        error_batch.clear()


def _validate_batch_size(batch_size: int) -> None:
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("batch_size must be a positive integer")
