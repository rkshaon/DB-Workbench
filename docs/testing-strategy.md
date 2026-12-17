# Testing Strategy

## Test layers
- Unit tests for pure domain rules, key validation, planning, state transitions, and safety policies.
- Qt/UI tests with pytest-qt for navigation, dialogs, validation, progress, cancellation presentation, and error states.
- PostgreSQL integration tests against disposable databases for metadata inspection, schema plans, transfer behavior, constraints, and permission boundaries.
- Large-data and interruption tests for bounded memory, batching, retry, and persisted progress.

## Safety-critical assertions
- Source database is unchanged.
- Existing target rows are never updated.
- Conflicting rows are skipped.
- Sync never issues DELETE, TRUNCATE, DROP, rename, or destructive ALTER.
- Tables without a stable supported key are rejected for incremental transfer.
- No full-table materialization occurs.
- Progress counters advance only after successful target commit.
- Stale schema plans are rejected before DDL.
- Unsupported PostgreSQL features fail clearly rather than being silently approximated.
- Secrets never appear in local metadata or captured logs.

## Test data
Use isolated disposable PostgreSQL databases and deterministic fixtures. Never run tests against user production databases. Tests requiring destructive setup must validate database identity before proceeding.

## Tooling
Intended direction: pytest, pytest-qt, PostgreSQL integration tests, Ruff, and one type checker. Confirm actual tools and commands during Milestone 0; do not invent successful test results.
