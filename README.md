# Intelligent Application Log Analysis & Incident Detection Platform

A learning-focused, production-style platform that turns application and distributed-service logs into structured events, anomalies, correlated incidents, and—later—evidence-backed explanations.

## Purpose

We will begin with a small simulated service environment that produces realistic, non-confidential logs. Parsing, normalization, storage, querying, anomaly detection, and incident correlation will be added incrementally. Historical retrieval and LLM-assisted explanations are future phases; any LLM output must be grounded in structured analysis and retrieved evidence, never raw logs alone.

## Current status

Milestones 1–3 are complete and release-reviewed: simulation, parsing/normalization, SQLite storage, repository queries, transactional ingestion, and local CLI commands. Detection, APIs, ML, LLM/RAG, Docker, and cloud deployment remain future work.

## Documentation

- [Architecture overview](docs/architecture.md)
- [Project context](docs/project-context.md)
- [Development roadmap](docs/roadmap.md)
- [Simulator log format](docs/log-format.md)
- [Parsing and normalization](docs/parsing.md)
- [SQLite storage schema](docs/storage.md)
- [JSONL ingestion pipeline](docs/ingestion.md)

## Milestone 1: simulated logs

The first component is a deterministic JSON Lines log simulator. It models one request moving through an API gateway, authentication service, and order service.

After installing development dependencies, generate a scenario with:

```bash
python -m pip install -e '.[dev]'
generate-logs --scenario healthy
```

Available scenarios are `healthy`, `auth-failure`, and `order-service-failure`. Run the checks with `pytest` and `ruff check .`.

## Local CLI workflow

Generate a log file, ingest it, then query the stored events:

```bash
generate-logs --scenario order-service-failure > order-failure.jsonl
ingest-logs order-failure.jsonl --database data/logs.sqlite3
query-logs --database data/logs.sqlite3 --level ERROR
```

All commands support `--output json` for machine-readable output. Query all existing filters with `query-logs --help`; for example:

```bash
query-logs --database data/logs.sqlite3 --service order-service --min-duration-ms 1000 --output json
query-parse-errors --database data/logs.sqlite3 --ingestion-id 1 --output json
```

### Editable-install note

On systems that mark editable-install `.pth` files as hidden, Python may skip the source-path file and console commands can fail with `ModuleNotFoundError`. This is an operating-system/environment issue rather than an application error: clear the hidden flag or use a regular installation until the environment stops marking the installed files hidden.

## Planned repository layout

The folders below are a target structure. They will be created only when their corresponding milestone begins.

```text
.
├── docs/                 # Architecture, decisions, learning notes, runbooks
├── src/log_platform/     # Python application package
│   ├── simulation/       # Synthetic services and log generators
│   ├── ingestion/        # Reading and validating log input
│   ├── parsing/          # Format-specific parsers and normalization
│   ├── storage/          # Database access and migrations (later)
│   ├── analysis/         # Rules, statistics, and ML anomaly detection (later)
│   ├── incidents/        # Event correlation and incident lifecycle (later)
│   ├── retrieval/        # Historical incident retrieval (later)
│   └── api/              # REST API (later)
├── tests/                # Unit, integration, and end-to-end tests
├── data/                 # Small local sample data; generated data ignored
├── scripts/              # Developer and data-generation utilities
└── pyproject.toml        # Python tooling and dependencies (first code milestone)
```

## Principles

- Start simple; introduce a technology only when it solves a real next problem.
- Keep parsing and analysis deterministic before adding generative AI.
- Separate ingestion, normalized events, detection, correlation, retrieval, and explanation.
- Test behavior at every milestone.
- Use only synthetic or public, non-confidential data.
