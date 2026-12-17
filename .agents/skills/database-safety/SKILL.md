# Skill: Database Safety and Maintenance

## Use when
Reviewing risky database operations, schema DDL, permissions, cleanup, or maintenance.

## Rules
- Identify the exact server, database, schema, and object scope before any target-changing operation.
- Prefer least-privilege roles; never require superuser without a separately approved requirement.
- Schema comparison must be read-only.
- Schema apply requires a preview, explicit approval, and immediate revalidation.
- Never silently alter existing column types, nullability, or defaults.
- Sync safety rules remain insert-only and non-destructive.
- Maintenance is separate from synchronization. A generic request to "clean" does not authorize DELETE, TRUNCATE, DROP, VACUUM FULL, REINDEX, or any other operation.
- Do not implement maintenance until its exact behavior, impact, permissions, preview, confirmation, recovery, and audit requirements are specified.
- Treat cancellation, locking, transaction boundaries, and partial outcomes explicitly.
- Never log secrets or copied row contents.

## Review checklist
Inspect generated SQL and all execution paths. Confirm the target identity is visible, scope is constrained, permissions are checked, preview matches execution, stale plans are rejected, and tests cover both allowed and blocked operations.
