# Roadmap

The roadmap is a sequence of independently reviewable milestones. It is not authorization to implement all milestones at once.

## Milestone 0 — Repository and environment audit
Audit repository contents, current conventions, Linux distribution/version, Python availability, dependency-manager options, PySide6 compatibility, keyring/Secret Service availability, SQLite/migration options, lint/type/test tools, and packaging constraints. Do not implement product features or install dependencies. Recommend a minimal foundation and request approval.

## Milestone 1 — Desktop foundation
After approval: establish the minimal runnable Qt application shell, XDG paths, logging/configuration, local SQLite metadata, migrations, and secure keyring integration. Keep scope minimal.

## Milestone 2 — Connection profiles
Profile CRUD, secret write/read/delete flow, source/target role labels, asynchronous connection tests, connection identity display, and least-privilege permission diagnostics.

## Milestone 3 — Monitoring and metadata explorer
Database/server overview, schema/table navigation, columns/keys/constraints/indexes, database/table/index sizes, estimated row counts, and explicitly requested exact counts with cost warnings. Define monitoring refresh/health metrics before expanding beyond metadata inspection.

## Milestone 4 — Schema comparison and planning
Read-only comparison, normalized supported metadata, clear difference classification, safe plan preview, unsupported difference reporting, and stale-plan fingerprinting. No DDL during comparison.

## Milestone 5 — Approved schema application
Apply only approved supported operations. Revalidate metadata and permissions immediately before DDL. Abort on stale plans or unsafe differences.

## Milestone 6 — Data copy and incremental synchronization
Stable key validation, dependency ordering, bounded source reads, insert-only target writes with conflict skipping, per-batch commits, supported identity behavior, and explicit unsupported-feature handling.

## Milestone 7 — Persistent jobs and recovery
Persistent job states, per-table committed progress, cooperative cancellation between batches, interruption detection, retry/resume semantics, and honest partial-completion reporting.

## Milestone 8 — Database maintenance specification
Before implementation, define exactly which maintenance/cleaning operations are required. Classify each operation's impact, privileges, locking, confirmation, recovery, and audit requirements. Do not implement destructive actions based on the broad word "clean".

## Milestone 9 — Approved maintenance features
Implement only individually specified and approved operations with previews, safeguards, integration tests, and clear result reporting. The feature list remains undecided.

## Milestone 10 — UX completion and hardening
Improve dashboard/workflow usability, accessibility, error handling, performance, PostgreSQL compatibility coverage, large/interruption testing, and operational diagnostics.

## Milestone 11 — Linux packaging and release readiness
Confirm supported distributions, package format, desktop integration, dependency bundling, keyring behavior, upgrade path, and release verification. PyInstaller remains only a candidate.

## Exit criteria
A milestone is complete only when its acceptance criteria and safety tests pass, its diff is reviewed, and the owner approves the result.
