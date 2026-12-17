# Agent Instructions

## Project
DB Workbench is a local Linux desktop application for PostgreSQL monitoring, inspection, comparison, synchronization/copying, and explicitly controlled maintenance.

## Mandatory first steps
1. Read this file.
2. Read only the documents and skills relevant to the requested task.
3. Inspect the existing repository and current implementation before proposing or editing anything.
4. Identify the exact scope, affected files, invariants, and verification commands before implementation.

## Working rules
- Work milestone-by-milestone. Do not implement the whole roadmap in one task.
- For audits, diagnostics, and planning requests, do not modify files.
- Do not invent requirements. Record unresolved decisions and ask the project owner when they block safe implementation.
- Prefer the smallest complete change. Follow DRY, KISS, and YAGNI; avoid speculative refactors and unnecessary abstractions.
- Preserve existing behavior unless the task explicitly authorizes a change.
- Do not add dependencies, change the dependency manager, or alter packaging strategy without approval.
- Do not modify unrelated files, generated files, lockfiles, or repository settings.
- Use Python and PySide6/Qt Widgets for the desktop application. This is not a web application or API service.
- Keep UI responsive: database/network/file work must not block the GUI thread.
- Never share live SQLAlchemy connections or sessions across threads.
- Keep credentials out of source control, logs, crash reports, and ordinary local application databases.
- Never execute arbitrary SQL entered through a UI field.

## Database safety invariants
- Source connections are read-only by application design; recommend read-only database credentials as an additional enforcement layer.
- Data synchronization is additive: insert missing rows and skip uniqueness conflicts. Never update existing target rows.
- Sync must never DELETE, TRUNCATE, DROP, rename, or destructively ALTER target objects. Never modify the source.
- Schema changes require an explicit preview/plan, user approval, and revalidation immediately before applying DDL.
- Never silently change existing column types, nullability, or defaults.
- Incremental transfer requires a supported stable primary key or unique key. Reject tables without one.
- Stream in bounded batches; never load an entire table into memory or stage copied row payloads in local SQLite.
- Persist batch progress only after the target transaction commits.
- Cancellation is cooperative at safe batch boundaries. Report partial completion honestly.
- Unsupported PostgreSQL features must be detected and reported; never silently approximate them.

## Maintenance boundary
Cleaning and maintenance are separate from synchronization. No destructive cleanup behavior may be implemented until its exact operation, scope, preview, confirmation, permission requirements, and recovery expectations are specified and approved. Never infer that "clean" means truncate or delete.

## Implementation and verification
- Add focused tests for behavior and safety invariants.
- Run relevant tests, lint, and type checks available in the repository.
- Do not claim checks passed unless they were actually run.
- Review the final diff for scope, secrets, accidental destructive SQL, and unrelated changes.
- Report: files changed, behavior changed, checks run/results, unresolved risks, and any decisions needed.

## Current project status
The repository foundation is being documented. No application architecture or dependency setup should be assumed to exist until Milestone 0 audits the repository and environment.
