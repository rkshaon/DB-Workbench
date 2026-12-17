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


## GitHub issue, branch, commit, and pull request workflow

For every implementation task, follow this workflow unless the project owner explicitly instructs otherwise:

1. **Create one GitHub issue first.** Describe the problem or objective, exact scope, acceptance criteria, and out-of-scope items. Keep unrelated work in separate issues.
2. **Start from the latest `dev`.** Fetch the latest repository state and create a task branch from the latest `dev` only after the issue exists. Never work directly on `dev` or `main`.
3. **Name the branch consistently:**
   - `feature/issue-<number>-<short-description>`
   - `fix/issue-<number>-<short-description>`
   - `docs/issue-<number>-<short-description>`
   - `test/issue-<number>-<short-description>`
   - `refactor/issue-<number>-<short-description>`
4. **Implement incrementally.** Follow the approved issue scope, inspect before editing, and complete the task in small, verifiable steps. Ask the project owner before materially expanding scope or making an unresolved architectural decision.
5. **Verify the work.** Run the relevant tests, lint, and type checks available in the repository. Do not hide or bypass failures. Review the complete diff for scope, regressions, secrets, and unsafe database operations.
6. **Commit meaningful units of work.** Use clear commit messages and reference the issue number where practical. Do not include unrelated changes.
7. **Push the task branch** after verification.
8. **Create a Pull Request targeting `dev`.** Link the issue (for example, `Closes #<number>` when the PR should close that issue after merge). Include a summary, implementation details, verification results, and known limitations or risks.
9. **Stop after creating the PR.** Report the issue, branch, commits, checks, and PR URL to the project owner. The project owner reviews and merges the PR.

### Authority and restrictions

- The agent's responsibility ends at creating the Pull Request and reporting its status.
- **The agent must never merge a Pull Request**, enable auto-merge, or otherwise cause a PR to merge.
- Do not push directly to `dev` or `main`.
- Do not delete task branches or close issues manually unless the project owner explicitly authorizes it.
- Do not claim a task is completed and integrated before the project owner merges the PR.
- If GitHub permissions, branch protection, failing checks, or conflicts prevent progress, stop at the safe point and report the exact blocker. Do not bypass repository protections.

### Audit-only tasks

Audit, diagnostic, and planning tasks are not implementation tasks:

- Do not modify repository files during an audit-only task.
- An issue may be created to track the audit when appropriate, but do not create an implementation branch or Pull Request if the audit produces no repository changes.
- Report findings with evidence, severity or impact, and recommendations.
- If implementation is needed, obtain approval and create a separate implementation issue before changing files.
