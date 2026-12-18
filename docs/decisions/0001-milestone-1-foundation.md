# 0001 — Milestone 1 desktop foundation

- Status: accepted
- Date: 2026-12-18

## Context and problem

Milestone 0 audited a documentation-only repository and a Linux workstation running Ubuntu 24.04 with Python 3.12, PostgreSQL 18, GNOME Keyring, and no application dependencies. Milestone 1 needed a minimal, reproducible desktop foundation without implementing PostgreSQL product features.

## Decision

- Support Python 3.12 only for this milestone (`requires-python = ">=3.12,<3.13"`).
- Use `uv` with `.venv` and a single `uv.lock`.
- Use `uv_build` as the Python build backend.
- Use the `db_workbench` package and `db-workbench` command name.
- Use `PySide6-Essentials` for Qt Widgets.
- Prepare PostgreSQL access with SQLAlchemy 2.1.x and `psycopg[binary]` 3.3.x.
- Store local metadata in SQLite under the XDG data directory and evolve it with Alembic.
- Start with a non-secret `app_settings` table only.
- Run Alembic `upgrade head` at startup and fail hard on migration errors.
- Use `keyring` backed by the Linux Secret Service for secrets, with fail-closed secret operations and no plaintext fallback.
- Use pytest, pytest-qt, Ruff, and mypy.
- Run lint, type-check, and Qt-offscreen tests in GitHub Actions on Ubuntu 24.04.

## Alternatives considered

- `venv` + pip or pip-tools: available, but weaker reproducibility and more manual lockfile handling.
- Poetry or PDM: not installed in the environment and unnecessary for a single desktop application.
- Full `PySide6` meta-package: rejected for now because WebEngine and Addons are not needed.
- SQLAlchemy 2.0.x: still supported, but 2.1.x is current for the approved Python baseline.
- pyright: viable, but mypy is simpler to install and run in this project.
- Implementing worker, sync, or packaging abstractions immediately: rejected as speculative for the desktop shell.

## Consequences and follow-up work

- Development setup is documented in `README.md`.
- CI checks are defined in `.github/workflows/ci.yml`.
- The first PostgreSQL-dependent feature must use separate source/target connections, read-only source behavior, bounded workers, and the existing safety invariants.
- Linux packaging remains deferred to Milestone 11 and must revisit migration-file bundling and glibc/Qt runtime requirements.
- Future decisions should be recorded in additional ADRs when they materially change scope, safety, dependencies, or compatibility.
