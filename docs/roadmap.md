# Development Roadmap

Each phase ends with a small demonstrable outcome and review before scope expands. The order is deliberate: create trustworthy data and observability first, then build intelligence on top.

## Phase 0 — Foundation (current)

- Establish repository purpose, architecture, context, roadmap, and Git hygiene.
- Agree on the first small component.

**Outcome:** a shared plan, with no application implementation yet.

## Phase 1 — Synthetic logs and development basics (implemented; review pending)

- Set up Python packaging, test runner, and linting.
- Build a small simulator that emits one documented structured or semi-structured log format.
- Include healthy behavior and a few deterministic failure scenarios.
- Add unit tests for output and scenario behavior.

**Outcome:** a dependency-free simulator package with three deterministic request scenarios, JSON Lines output, pytest tests, and Ruff configuration. The test and lint dependencies are declared in `pyproject.toml` but are not vendored into the repository.

**Learn:** project layout, virtual environments, dependencies, tests, linting, structured logging basics.

## Phase 2 — Parsing and normalized events (implemented; review pending)

- Define the normalized event schema.
- Parse the simulator's log format with validation and clear error handling.
- Retain source metadata and test malformed input.

**Learn:** data contracts, parsing, validation, error handling, test fixtures.

## Phase 3 — Local storage and querying (implemented and review-verified, including local CLI)

- Persist normalized events in SQLite.
- Add a query layer for time, service, severity, and correlation identifier filters.
- Add migrations only when the schema needs to evolve.

**Learn:** SQL, indexes, transactions, ORM tradeoffs, schema migrations.

## Phase 4 — Baseline detection

- Implement transparent rules and statistical baselines (for example, error-rate spikes or latency outliers).
- Record why each anomaly was flagged and link it to source events.
- Establish evaluation scenarios from the simulator.

**Learn:** baselines, thresholds, precision/recall tradeoffs, reproducible evaluation.

## Phase 5 — Incident correlation

- Group related anomalies/events by time window, service relationships, and correlation identifiers.
- Define an incident record with lifecycle and evidence links.
- Test expected incident boundaries using deterministic scenarios.

**Learn:** domain modeling, correlation strategies, explainability.

## Phase 6 — REST API and application workflow

- Add FastAPI endpoints for event queries, anomalies, and incidents.
- Add request validation, API tests, and basic documentation.

**Learn:** REST, HTTP, API design, dependency injection, integration tests.

## Phase 7 — Historical retrieval and ML experiments

- Build structured similar-incident retrieval first.
- Add embeddings/vector search only when enough incident history exists to evaluate it.
- Experiment with classical ML detectors against baseline scenarios; retain simpler approaches if comparable.

**Learn:** retrieval evaluation, embeddings, feature engineering, model evaluation.

## Phase 8 — Grounded explanations and UI

- Construct evidence packages from incidents and retrieved history.
- Add an optional LLM explanation layer that cites supplied evidence and refuses unsupported conclusions.
- Add a small dashboard only after API workflows are useful.

**Learn:** RAG design, prompt constraints, UI/API integration, human review.

## Phase 9 — Delivery, operations, and cloud

- Containerize the stable application.
- Add CI for linting and tests.
- Deploy a small, documented Azure environment.
- Add application monitoring and operational runbooks.

**Learn:** Docker, CI/CD, cloud managed services, configuration, monitoring.

## Checkpoints before advancing

Do not advance merely because a phase is coded. Review whether its demo is reliable, tests are meaningful, the new concept is understood, and the next technology solves a real limitation. This is especially important before adding ML, embeddings, LLMs, containers, or cloud infrastructure.
