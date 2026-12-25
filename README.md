# DB Workbench

DB Workbench is a Linux desktop utility for working with PostgreSQL databases across development, staging, and production environments.

Its planned capabilities include:
- Inspecting database health, structure, metadata, and storage usage.
- Comparing database schemas and reviewing safe change plans.
- Copying and incrementally synchronizing data between databases.
- Managing connection profiles securely on the local machine.
- Providing carefully controlled database maintenance tools, subject to explicit safety requirements.

## Project status

Milestone 0 is complete and Milestone 1 provides a minimal desktop foundation: reproducible Python setup, XDG paths, redacted logging, local SQLite metadata with Alembic migrations, keyring-backed secret storage, a minimal Qt shell, and CI checks. Milestone 2 adds secure connection-profile management with asynchronous connection tests and permission diagnostics. Milestone 3 adds a read-only metadata explorer. Milestone 4 adds read-only source-to-target schema comparison and additive change-plan previews. Milestone 5 adds explicitly approved, revalidated additive schema application. Milestone 6 adds insert-only data synchronization with bounded batches, stable-key validation, dependency ordering, and safe cancellation. Milestone 7 adds persistent transfer jobs, per-table committed progress, interruption detection, and resume support. Milestone 9 adds approved `ANALYZE` and plain `VACUUM` maintenance with previews, confirmations, and audit records. Milestone 10 adds staged UX, diagnostics, accessibility, and hardening improvements. Milestone 11 adds Ubuntu 24.04 x86_64 packaging with a PyInstaller one-dir `.deb`, desktop integration, and release artifacts.

## Technology direction

The application is a local Linux desktop app using Python 3.12 and PySide6/Qt Widgets. PostgreSQL access is planned around SQLAlchemy 2.x and psycopg 3. SQLite is reserved for local application metadata, never copied database rows. Secrets are stored through the Linux Secret Service via `keyring`, with fail-closed behavior when secure storage is unavailable. Linux packaging remains deferred to Milestone 11.

## Safety principles

- Source databases are not modified.
- Synchronization only inserts missing target rows and skips conflicts; it never updates existing rows or deletes target rows.
- Schema changes are planned, previewed, approved, and revalidated before application.
- Destructive maintenance is a separate, opt-in capability and is not specified for implementation yet.
- Credentials must be stored through the operating system's secret service, never as plaintext.

## Development setup

The project targets Python 3.12 and uses [uv](https://docs.astral.sh/uv/) for dependency management.

```sh
uv sync --locked
```

This creates a local `.venv/` and installs the locked runtime and development dependencies. Re-run `uv lock` after editing dependency ranges in `pyproject.toml`, then verify the lockfile with:

```sh
uv lock --check
```

Run the application shell:

```sh
uv run db-workbench
```

Run the same checks used in CI:

```sh
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy src
uv run --frozen pytest
```

The application writes only non-secret local metadata to the XDG data directory, for example `$XDG_DATA_HOME/db-workbench/db-workbench.sqlite3`. Credentials are never stored there.

## Documentation

Start with [AGENTS.md](AGENTS.md), then:
- [Product requirements](docs/product-requirements.md)
- [Architecture](docs/architecture.md)
- [Technology stack](docs/technology-stack.md)
- [Security and safety](docs/security.md)
- [Roadmap](docs/roadmap.md)
- [Development workflow](docs/development-workflow.md)
- [Maintenance specification](docs/maintenance-spec.md)
- [Release readiness](docs/release-readiness.md)
- [Decision records](docs/decisions/README.md)

Specialized agent guidance lives under [.agents/skills](.agents/skills/).
