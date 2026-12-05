"""Connection lifecycle and idempotent initialization for the SQLite database."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from importlib.resources import files
from os import PathLike
from pathlib import Path

DatabasePath = str | PathLike[str]
IN_MEMORY_DATABASE = ":memory:"


def connect_database(database_path: DatabasePath) -> sqlite3.Connection:
    """Open a SQLite connection with foreign-key enforcement enabled.

    SQLite foreign keys are disabled by default and the setting is per connection,
    so every connection made by this module enables it immediately.
    """
    path = _prepare_database_path(database_path)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def database_connection(database_path: DatabasePath) -> Generator[sqlite3.Connection, None, None]:
    """Yield a connection and always close it after committing or rolling back."""
    connection = connect_database(database_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(database_path: DatabasePath) -> None:
    """Create the schema if needed; safe to call repeatedly for the same database."""
    with database_connection(database_path) as connection:
        initialize_connection(connection)


def initialize_connection(connection: sqlite3.Connection) -> None:
    """Initialize a supplied connection, including an in-memory connection.

    Use this function after ``connect_database(":memory:")`` because each SQLite
    in-memory connection owns a separate, temporary database.
    """
    connection.execute("PRAGMA foreign_keys = ON")
    schema = files("log_platform.storage").joinpath("schema.sql").read_text(encoding="utf-8")
    connection.executescript(schema)


def serialize_utc_timestamp(value: datetime) -> str:
    """Serialize a UTC datetime using fixed microsecond precision and a Z suffix."""
    if value.utcoffset() != timedelta(0):
        raise ValueError("timestamp must be UTC")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _prepare_database_path(database_path: DatabasePath) -> str:
    path_string = str(database_path)
    if path_string == IN_MEMORY_DATABASE:
        return path_string

    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)
