# Architecture

## Intended shape
A local Python desktop application built with PySide6 and Qt Widgets. The GUI coordinates user workflows; domain services own database behavior; infrastructure adapters manage PostgreSQL, local metadata, secrets, and background execution.

## Suggested boundaries
- **Presentation:** windows, dialogs, widgets, view models/controllers, Qt signals and slots.
- **Application workflows:** connection testing, inspection, comparison, schema planning/application, transfer jobs, maintenance workflows.
- **Domain:** explicit models and rules for profiles, schema differences, plans, transfer state, safety policies, and operation outcomes.
- **Infrastructure:** SQLAlchemy/psycopg PostgreSQL access, SQLite metadata, keyring, filesystem paths, logging.
- **Workers:** background execution with progress, cancellation, and structured result signals.

Keep boundaries proportional to actual complexity. Do not introduce a repository layer, service locator, event bus, plugin framework, or dependency-injection framework without a demonstrated need.

## Concurrency
- Never run blocking database work on the GUI thread.
- Use worker objects moved to QThread or bounded QRunnable/QThreadPool tasks.
- Communicate through Qt signals/slots.
- Create and dispose database engines/connections/sessions according to a clear worker ownership model.
- Do not share live SQLAlchemy connections or sessions across threads.
- Bound concurrency and batch sizes.

## Database access
- Use SQLAlchemy 2.x and psycopg 3 as the intended direction, subject to Milestone 0 validation.
- Use SQLAlchemy Core/driver-level operations for arbitrary external table structures; do not force external schemas into application ORM models.
- Keep source and target roles explicit in workflow APIs.
- Make read-only source behavior enforceable through connection configuration and least-privilege credentials where possible.

## Local persistence
SQLite stores application metadata only: profiles (excluding secrets), secret references, non-secret settings, jobs, and progress metadata. It must not store copied row payloads.
Use migrations for local schema evolution after the migration tool is confirmed.

## Error handling and observability
Use structured domain errors that distinguish connectivity, permissions, unsupported features, stale plans, constraint failures, cancellation, and partial completion. Logs must not contain passwords, DSNs with credentials, or copied row values.

## Evolution
Confirm actual repository state in Milestone 0 before creating modules or directories. This document describes intended boundaries, not a mandate to generate empty layers.
