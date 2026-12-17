# Security and Database Safety

## Threat model assumptions
The application runs locally and connects to user-selected databases. A mistaken profile selection, excessive database privilege, credential leakage, stale schema plan, partial transfer, or destructive maintenance action could cause significant data loss or exposure.

## Credentials
- Store secrets using Linux Secret Service through keyring.
- Store only a non-secret secret reference in local SQLite.
- Never store plaintext passwords in config files, SQLite, source control, logs, telemetry, or exception messages.
- If secure secret storage is unavailable, fail closed; do not silently fall back to plaintext.
- Redact credential-bearing connection strings from logs and UI diagnostics.

## Least privilege and connection roles
- Prefer a read-only database role for source connections.
- Use a target role limited to the operations required by the selected workflow.
- Do not require PostgreSQL superuser privileges.
- Verify and explain missing permissions before a job begins.
- Show connection identity and role clearly before risky actions.

## Synchronization invariants
- Source is never modified.
- Target sync is insert-only with conflict skipping.
- Never use UPDATE-on-conflict behavior.
- Never DELETE, TRUNCATE, DROP, rename, or destructively ALTER target objects as part of synchronization.
- Never silently disable constraints or triggers.
- Revalidate assumptions and permissions where appropriate.

## Schema changes
- Comparison is read-only.
- Generate a reviewable plan before DDL.
- Require explicit approval.
- Re-read relevant metadata and revalidate the plan immediately before applying.
- Abort on stale plans or unsupported changes.
- Never silently mutate existing column types, nullability, or defaults.

## Maintenance operations
Destructive or disruptive maintenance is not specified yet. Before implementing any operation, define:
1. Exact SQL/operation and affected object scope.
2. Whether it is read-only, non-destructive, disruptive, or destructive.
3. Required privileges and target confirmation.
4. Preview/impact estimate and explicit confirmation.
5. Transaction/locking behavior and cancellation limits.
6. Backup/recovery expectations and audit trail.
7. Tests proving scope and safeguards.

Do not infer permission to delete or truncate from a general request to clean a database.

## Local data and logs
Keep copied database row data out of SQLite and logs. Avoid retaining query parameters or row contents unless a separately approved diagnostic requirement demands it.
