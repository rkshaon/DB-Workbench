# DB Workbench

DB Workbench is a Linux desktop utility for working with PostgreSQL databases across development, staging, and production environments.

Its planned capabilities include:
- Inspecting database health, structure, metadata, and storage usage.
- Comparing database schemas and reviewing safe change plans.
- Copying and incrementally synchronizing data between databases.
- Managing connection profiles securely on the local machine.
- Providing carefully controlled database maintenance tools, subject to explicit safety requirements.

## Project status

This repository is at the project-foundation stage. The documents describe product intent and constraints; they are not evidence that features have been implemented. The first engineering milestone is a repository and environment audit.

## Technology direction

The intended application is a local Linux desktop app using Python and PySide6/Qt Widgets. PostgreSQL access is planned around SQLAlchemy 2.x and psycopg 3. SQLite is reserved for local application metadata, not copied database rows. Final dependency and packaging choices remain subject to the initial audit.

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

## Documentation

Start with [AGENTS.md](AGENTS.md), then:
- [Product requirements](docs/product-requirements.md)
- [Architecture](docs/architecture.md)
- [Technology stack](docs/technology-stack.md)
- [Security and safety](docs/security.md)
- [Roadmap](docs/roadmap.md)

Specialized agent guidance lives under [.agents/skills](.agents/skills/).
