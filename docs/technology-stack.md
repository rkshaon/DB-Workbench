# Technology Stack

## Direction (not yet installed or verified)
| Concern | Intended choice | Notes |
|---|---|---|
| Language | Python | Confirm minimum/runtime version during Milestone 0 |
| Desktop UI | PySide6 / Qt Widgets | Native desktop UI; no web frontend |
| PostgreSQL | SQLAlchemy 2.x + psycopg 3 | Validate driver and server compatibility |
| Local metadata | SQLite | Metadata only; never copied row data |
| Local migrations | Alembic | Confirm fit during initial audit |
| Secret storage | Python keyring backed by Linux Secret Service | Fail closed if secure storage is unavailable |
| Validation | Pydantic v2 where useful | Do not force it into every layer |
| Tests | pytest, pytest-qt, PostgreSQL integration tests | Confirm environment and CI feasibility |
| Lint/format | Ruff | Confirm during Milestone 0 |
| Type checking | One selected type checker | Do not run multiple tools without need |

## Dependency management
Not selected. Milestone 0 must inspect the repository and choose one dependency manager based on the environment and project conventions. Do not assume uv, Poetry, PDM, pip-tools, or another tool before that decision. Avoid mixing managers or generating multiple lockfiles.

## Packaging
Linux packaging is a later milestone. PyInstaller is only a candidate, not a decision. Confirm target distributions, desktop integration, Qt plugin handling, keyring dependencies, and installation expectations first.

## Runtime directories
Use XDG-compliant locations for configuration, data, state, and cache. Do not hardcode home-directory paths.

## Selection rule
The stack above is a direction, not permission to install dependencies or scaffold the application before the initial audit and owner approval.
