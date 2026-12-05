"""Tests for the thin command-line layer."""

from __future__ import annotations

import json
import sys

import pytest

from log_platform import cli
from log_platform.simulation import cli as simulation_cli


def test_end_to_end_generate_ingest_and_query_json_workflow(tmp_path, monkeypatch, capsys) -> None:
    log_path = tmp_path / "order-failure.jsonl"
    database_path = tmp_path / "logs.sqlite3"
    monkeypatch.setattr(sys, "argv", ["generate-logs", "--scenario", "order-service-failure"])

    simulation_cli.main()
    generated_output = capsys.readouterr().out
    log_path.write_text(generated_output, encoding="utf-8")

    assert (
        cli.ingest_main([str(log_path), "--database", str(database_path), "--output", "json"])
        == 0
    )
    ingestion_output = json.loads(capsys.readouterr().out)
    assert ingestion_output["total_lines"] == 4
    assert ingestion_output["successful_events"] == 4

    assert (
        cli.query_logs_main(
            [
                "--database",
                str(database_path),
                "--service",
                "order-service",
                "--output",
                "json",
            ]
        )
        == 0
    )
    query_output = json.loads(capsys.readouterr().out)

    assert query_output["total_matching_events"] == 1
    assert query_output["returned_events"] == 1
    assert query_output["events"][0]["error_code"] == "DATABASE_TIMEOUT"


def test_query_commands_support_human_output_filters_and_parse_errors(tmp_path, capsys) -> None:
    log_path = tmp_path / "mixed.jsonl"
    database_path = tmp_path / "logs.sqlite3"
    log_path.write_text(
        "\n".join(
            [
                '{"timestamp":"2026-01-15T09:00:00Z","level":"INFO",'
                '"service":"api-gateway","event_type":"request.received",'
                '"message":"Received request","request_id":"request-1","trace_id":"trace-1"}',
                "not json",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    assert cli.ingest_main([str(log_path), "--database", str(database_path)]) == 0
    ingestion_text = capsys.readouterr().out
    ingestion_id = int(
        next(line.split(": ")[1] for line in ingestion_text.splitlines() if "ID:" in line)
    )

    assert (
        cli.query_logs_main(
            ["--database", str(database_path), "--level", "INFO", "--limit", "1"]
        )
        == 0
    )
    human_events = capsys.readouterr().out
    assert "Total matching events: 1" in human_events
    assert "Returned events: 1" in human_events
    assert "api-gateway" in human_events

    assert (
        cli.query_parse_errors_main(
            [
                "--database",
                str(database_path),
                "--ingestion-id",
                str(ingestion_id),
                "--output",
                "json",
            ]
        )
        == 0
    )
    errors_output = json.loads(capsys.readouterr().out)
    assert errors_output["returned_parse_errors"] == 1
    assert errors_output["parse_errors"][0]["error_code"] == "malformed_json"


def test_json_output_contains_no_unrelated_console_messages(tmp_path, capsys) -> None:
    log_path = tmp_path / "empty.jsonl"
    database_path = tmp_path / "logs.sqlite3"
    log_path.write_text("", encoding="utf-8")

    assert (
        cli.ingest_main([str(log_path), "--database", str(database_path), "--output", "json"])
        == 0
    )
    captured = capsys.readouterr()

    assert captured.err == ""
    assert json.loads(captured.out)["total_lines"] == 0


def test_missing_file_and_missing_database_write_errors_to_stderr(tmp_path, capsys) -> None:
    database_path = tmp_path / "logs.sqlite3"

    assert cli.ingest_main([str(tmp_path / "missing.jsonl"), "--database", str(database_path)]) == 1
    ingestion_error = capsys.readouterr()
    assert ingestion_error.out == ""
    assert "error:" in ingestion_error.err

    missing_database = tmp_path / "missing.sqlite3"
    assert cli.query_logs_main(["--database", str(missing_database)]) == 1
    query_error = capsys.readouterr()
    assert query_error.out == ""
    assert "database does not exist" in query_error.err
    assert not missing_database.exists()


@pytest.mark.parametrize(
    "command",
    [
        lambda database: cli.query_logs_main(["--database", str(database), "--limit", "0"]),
        lambda database: cli.query_parse_errors_main(
            ["--database", str(database), "--ingestion-id", "0"]
        ),
        lambda database: cli.ingest_main(
            ["missing.jsonl", "--database", str(database), "--batch-size", "0"]
        ),
    ],
)
def test_invalid_domain_arguments_return_argument_exit_code(tmp_path, capsys, command) -> None:
    database_path = tmp_path / "existing.sqlite3"
    database_path.touch()

    assert command(database_path) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error:" in captured.err


def test_argparse_syntax_errors_keep_exit_code_two() -> None:
    with pytest.raises(SystemExit) as result:
        cli.query_logs_main([])

    assert result.value.code == 2
