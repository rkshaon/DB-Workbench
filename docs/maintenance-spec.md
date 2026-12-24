# Database Maintenance Specification

Status: proposed — no maintenance operation is approved for implementation by this document.

This specification defines candidate maintenance and cleanup operations for DB Workbench. Milestone 9 may implement only operations explicitly approved by the project owner. The word “clean” does not authorize any operation.

## Operating rules

Every maintenance workflow must:

1. Identify the exact server, database, schema, and object scope before execution.
2. Resolve scope from metadata; never accept arbitrary SQL from UI fields.
3. Display the target profile, role, host, port, database, and affected objects before confirmation.
4. Preview estimated impact, object sizes, and relevant statistics before execution.
5. Require explicit user confirmation that names the target database.
6. Verify required privileges immediately before execution.
7. Run through a worker thread and keep the GUI responsive.
8. Support cancellation only where PostgreSQL permits safe cancellation.
9. Report completed, skipped, failed, and partial outcomes honestly.
10. Write a local audit record for every attempted maintenance operation.
11. Never modify the source database.

## Operation specification template

Each candidate must define:

- Exact SQL or command.
- Object scope and scope validation.
- Impact class:
  - **read-only**
  - **non-destructive** — changes physical state or statistics but not logical data.
  - **disruptive** — blocks or degrades concurrent activity.
  - **destructive** — changes or removes logical data or objects.
- Required PostgreSQL privileges.
- Locking and transaction behavior.
- Preview and impact estimation.
- Confirmation requirements.
- Cancellation limits and partial behavior.
- Backup/recovery expectations.
- Audit requirements.
- Tests proving scope and safeguards.

---

## 1. ANALYZE

- **Exact SQL:** `ANALYZE <schema>.<table>;`
- **Object scope:** Explicitly selected ordinary tables. System catalogs, views, and foreign tables are excluded.
- **Impact class:** Non-destructive. Updates planner statistics only.
- **Privileges:** Table owner or PostgreSQL `MAINTAIN` privilege. Do not require superuser.
- **Locking:** Blocks conflicting DDL on the analyzed relation while it runs; concurrent DML is generally allowed.
- **Preview:** List selected tables, current `last_analyze`/`last_autoanalyze`, estimated live/dead tuples, and table sizes.
- **Confirmation:** Identify target database and list every table.
- **Cancellation:** Cancellation is allowed. Statistics already updated remain updated; no rollback is required.
- **Backup/recovery:** None. The operation does not change logical data.
- **Audit:** Record target identity, table list, start/end time, outcome, and PostgreSQL errors.
- **Required tests:** Statistics update only on selected tables; source unchanged; missing ownership/privilege aborts; cancellation reports partial completion.

**Status:** Recommended first Milestone 9 operation, pending approval.

---

## 2. VACUUM

- **Exact SQL:** `VACUUM (ANALYZE false) <schema>.<table>;`
- **Object scope:** Explicitly selected ordinary tables. `VACUUM FULL` is excluded.
- **Impact class:** Non-destructive but potentially disruptive through I/O, CPU, and relation-level lock interactions.
- **Privileges:** Table owner or PostgreSQL `MAINTAIN` privilege. Do not require superuser.
- **Locking:** Concurrent reads/writes are normally allowed, but conflicting DDL is blocked. The operation can be long-running.
- **Preview:** Show `n_dead_tup`, `n_live_tup`, table size, index size, and autovacuum history where available.
- **Confirmation:** Identify target database, tables, and the fact that concurrent DDL may be blocked.
- **Cancellation:** PostgreSQL cancellation is allowed. Vacuum state may remain partially reclaimed; report this honestly.
- **Backup/recovery:** None. Logical data is unchanged.
- **Audit:** Record target identity, table list, start/end time, outcome, and errors.
- **Required tests:** Logical rows unchanged; only selected tables processed; privilege failures abort; cancellation is safe.

**Status:** Proposed for Milestone 9 after ANALYZE.

---

## 3. REINDEX INDEX

- **Exact SQL:** `REINDEX INDEX <schema>.<index>;`
- **Object scope:** Explicitly selected indexes owned by selected tables.
- **Impact class:** Disruptive. The index is unavailable or locked during rebuild, and concurrent activity can be degraded.
- **Privileges:** Index owner or PostgreSQL `MAINTAIN` privilege. Do not require superuser.
- **Locking:** Index and related table activity may be blocked depending on the form of REINDEX.
- **Preview:** Show index definition, size, table, uniqueness, and validity statistics.
- **Confirmation:** Identify target database and every index by full name.
- **Cancellation:** Only if PostgreSQL guarantees safe cancellation for the selected form; otherwise disable cancellation and explain.
- **Backup/recovery:** No logical data change, but the index may be unavailable after interruption. Recovery expectations must be verified against the supported PostgreSQL version before implementation.
- **Audit:** Record target identity, index list, start/end time, outcome, and errors.
- **Required tests:** Logical rows unchanged; no unrelated indexes rebuilt; privilege failures abort; interrupted behavior matches documented recovery guidance.

**Status:** Proposed only after PostgreSQL-version-specific cancellation/recovery verification.

---

## 4. VACUUM FULL

- **Exact SQL:** `VACUUM FULL <schema>.<table>;`
- **Object scope:** Explicitly selected tables.
- **Impact class:** Destructive/disruptive. Rewrites the table, requires an exclusive lock, and can consume disk space up to a full table copy.
- **Privileges:** Table owner or PostgreSQL `MAINTAIN` privilege.
- **Locking:** Exclusive lock blocks all concurrent reads and writes.
- **Preview:** Must show table size, estimated rewrite space, and blocking behavior.
- **Confirmation:** Separate high-risk confirmation naming the target database and table.
- **Cancellation:** Interruption can leave temporary files and high disk usage; recovery behavior must be documented before implementation.
- **Backup/recovery:** Backup or recovery plan required before execution.
- **Audit:** Full audit record and operator acknowledgement.
- **Required tests:** Verify scope and safeguards only after operation is explicitly approved.

**Status:** Rejected for Milestone 9 unless separately approved.

---

## 5. CLUSTER

- **Exact SQL:** `CLUSTER <schema>.<table> USING <index>;`
- **Object scope:** Explicitly selected table and index.
- **Impact class:** Destructive/disruptive. Rewrites table order and blocks concurrent access.
- **Privileges:** Table owner or superuser.
- **Locking:** Exclusive access during rewrite.
- **Status:** Rejected for Milestone 9 unless separately approved.

---

## 6. REFRESH MATERIALIZED VIEW

- **Exact SQL:** `REFRESH MATERIALIZED VIEW <schema>.<view>;`
- **Object scope:** Explicitly selected materialized views.
- **Impact class:** Destructive to current materialized contents and potentially disruptive.
- **Privileges:** View owner.
- **Status:** Rejected as a maintenance operation; define a separate workflow if needed.

---

## 7. Delete, archive, and truncation workflows

Candidate operations such as deleting old rows, exporting/archiving rows, truncating tables, dropping objects, and orphan cleanup are **not specified**. They require a separate specification covering:

- Exact row/object selection predicate.
- Data classification and retention requirements.
- Backup and archive format.
- Recovery expectations.
- Confirmation wording and two-step approval.
- Audit requirements and retention.
- Tests proving scope and safeguards.

**Status:** Rejected until separately specified and approved. No cleanup request authorizes these operations.

---

## 8. Extension-based maintenance

Extension-dependent operations such as `pg_repack` or custom vacuum/index tooling are not supported until the extension dependency, privileges, portability, and recovery behavior are explicitly approved.

**Status:** Rejected for Milestone 9.

---

## Milestone 9 approval requests

The project owner must explicitly approve:

1. Whether `ANALYZE` may be implemented first.
2. Whether plain `VACUUM` may follow.
3. Whether `REINDEX INDEX` is required and which PostgreSQL versions must support it.
4. Whether any destructive operation is required at all.
5. Required audit retention for maintenance jobs.

No Milestone 9 implementation should begin before these decisions are recorded in an ADR.
