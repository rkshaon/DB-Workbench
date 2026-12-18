# Development Workflow

## Milestone workflow
For every milestone:
1. Audit current state and relevant files without editing.
2. Report findings, risks, and proposed minimal scope.
3. Obtain owner approval for implementation.
4. Implement only the approved scope.
5. Run focused tests and relevant broader checks.
6. Review the diff for safety, regressions, and unrelated changes.
7. Report exact changes, checks/results, and remaining risks.
8. Commit only after the milestone is verified and approved.

## Agent task discipline
- Read AGENTS.md and only the scoped docs/skills needed.
- Inspect existing code before editing.
- State assumptions and unresolved questions; do not fill gaps with guesses.
- Keep changes small and reviewable.
- Do not change architecture, dependencies, lockfiles, CI, packaging, or public behavior outside scope without approval.

## Branching
Use a dedicated feature/docs branch rather than making unreviewed changes on the default development branch. Use descriptive branch names and focused commits. Do not force-push or rewrite shared history.

## Verification commands
The current Python tooling is managed with uv. Before reporting a task complete, run the relevant commands:

```sh
uv lock --check
uv sync --locked
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy src
uv run --frozen pytest
```

Qt tests run with `QT_QPA_PLATFORM=offscreen` in CI. PostgreSQL integration tests must use disposable test databases and must never run against production databases.

## Reports
Every task report should include:
- Scope completed.
- Files changed.
- Key implementation decisions.
- Tests/checks actually run and their results.
- Known limitations or unresolved decisions.
- Suggested next step (without starting it automatically).
