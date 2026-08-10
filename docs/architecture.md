# High-Level Architecture

## Scope

This describes intended evolution, not a commitment to implement every layer now. The first implementation milestone will be a small Python log simulator with a stable, testable event shape.

## Architectural approach

The system is a pipeline: each stage produces a clearer representation of the data. This makes the system explainable and prevents a future LLM from becoming its source of truth.

```text
Simulated / external logs
        |
        v
Ingestion -> Parsing -> Normalized events -> Storage & querying
                                             |
                                             v
                              Detection -> Correlation -> Incidents
                                                              |
                                                              v
                                  Historical retrieval -> Evidence package
                                                              |
                                                              v
                                  Optional grounded LLM explanation
```

## Layers and responsibilities

| Layer | Responsibility | Initial status |
| --- | --- | --- |
| Simulation | Generate controlled, realistic logs and known failure scenarios. | First implementation milestone |
| Ingestion and parsing | Read supported formats, validate records, and normalize fields. | Early |
| Storage and query | Persist normalized events and support useful filters. | After parsing |
| Detection | Identify unusual rates, patterns, or metric values with rules/statistics, then ML if justified. | After baseline data exists |
| Correlation | Group related anomalous events into an incident with clear evidence. | After detection |
| Retrieval | Find similar resolved incidents using structured filters and later embeddings. | Later |
| Explanation | Present incident evidence; optionally use an LLM constrained to retrieved evidence. | Later |
| API/UI | Expose capabilities to users and integrations. | Later |

## Core data flow

1. A source produces raw log lines. Initially this is our simulator, so expected failures are known.
2. A parser turns a line into a normalized event; parsing errors are recorded explicitly rather than silently discarded.
3. A normalized event has a stable minimum schema: timestamp, service, severity, message, event type, correlation/request identifier when available, and source metadata.
4. Detection operates on normalized fields and derived aggregates, not unstructured text alone.
5. Detection produces an anomaly finding with its exact rule/model signal and contributing event references.
6. Correlation groups findings and related events into an incident that retains an evidence trail.
7. Retrieval finds comparable historical incidents. A future LLM receives only that evidence and must cite it.

## Technology choices, introduced gradually

| Technology | Eventual role | Why it fits | When to introduce |
| --- | --- | --- | --- |
| Python 3.12+ | Backend and analysis | Matches existing experience; strong API, testing, and ML ecosystem. | First code milestone |
| `pytest` | Automated tests | Simple, widely used, and ideal for learning test-first behavior. | First code milestone |
| `ruff` | Formatting and linting | Fast feedback with minimal configuration. | First code milestone |
| Pydantic | Validation and event models | Explicit data contracts and early invalid-input detection. | Parser milestone |
| SQLite | First persistent store | No server to operate while learning database concepts and SQL. | Storage milestone |
| SQLAlchemy + Alembic | Database access and migrations | Supports a future PostgreSQL move and teaches migrations. | When persistence is useful |
| PostgreSQL | Production-oriented relational store | Strong querying, indexes, JSON support, and cloud compatibility. | When requirements justify it |
| FastAPI | REST API | Type-friendly and naturally works with Pydantic. | After useful query/incident workflows exist |
| scikit-learn | Baseline ML detection | Transparent classical models and experiments. | After rule/statistical baselines |
| Embeddings + vector search | Similar-incident retrieval | Semantic similarity complements structured filtering. | After historical incidents exist |
| LLM/RAG | Grounded explanations | Useful for synthesis only after evidence retrieval is reliable. | Last AI-facing phase |
| Docker | Runtime packaging | Valuable once the app has a service and dependencies worth packaging. | After API and database |
| GitHub Actions | Automated checks/CI | Runs tests and linting on every change. | Once local checks are established |
| Azure | Hosting and managed services | Appropriate after the system has a stable local deployment shape. | Final deployment phase |

## Deliberate non-decisions

- No microservices: a modular Python application is easier to learn and sufficient initially.
- No Docker, cloud, frontend, vector database, or LLM in the first milestones.
- No production database choice yet: SQLite is the learning bridge; PostgreSQL is a likely later destination.
- No fixed log standard: the normalized event contract follows the simulator's first format.

## Quality and safety principles

- Preserve raw source context or a reference to it for auditability.
- Treat parsing failures as data, with reason and source location.
- Give every anomaly and incident traceable evidence references.
- Keep synthetic/public data separate from configuration and secrets.
- Add tests alongside each capability, before adding external services.
