# Product Requirements

## Product vision
Provide a reliable local Linux desktop workspace for inspecting, comparing, copying, synchronizing, and maintaining PostgreSQL databases. The primary use case is safely working across development, staging, and live environments.

## User and operating model
- Single-user desktop utility; no hosted multi-tenant service is planned.
- Users register connection profiles on their own machine.
- Profiles should make connection purpose and risk clear (for example source/read-only and target).
- The application must not assume that a database named "production" is safe to write to.

## Capability areas

### 1. Connections
- Create, edit, test, and remove local connection profiles.
- Store passwords in the Linux Secret Service through a supported keyring integration.
- Display connection status and permission diagnostics.
- Never expose saved secrets in profile listings or logs.

### 2. Monitoring and inspection
- Show server/database identity and connection information.
- Inspect schemas, tables, columns, keys, constraints, indexes, and supported object metadata.
- Display database, table, and index sizes.
- Provide row-count information with a clear distinction between estimates and exact counts.
- Surface connection/permission issues and operational diagnostics.
- Do not imply comprehensive monitoring of server metrics unless a later requirement defines those metrics and their collection cost.

### 3. Comparison and schema synchronization
- Compare source and target schema metadata without changing either database.
- Produce a reviewable plan for supported, safe changes.
- Apply only explicitly approved operations after revalidation.
- Report unsupported differences rather than guessing.

### 4. Data copy and synchronization
- Copy records from a source to a target in bounded batches.
- Support incremental/resumable work only where a stable supported primary or unique key exists.
- Insert missing records and skip uniqueness conflicts.
- Never update existing target records or delete target records.
- Track per-table progress and job outcomes.

### 5. Maintenance and cleaning
This is an intended product area, but its exact feature set is unresolved. Candidate categories such as vacuuming, reindexing, archiving, deleting, or truncating are not approved requirements. Each operation needs its own specification, risk classification, permission model, preview, confirmation, and recovery guidance before implementation.

## Quality attributes
- GUI remains responsive during database operations.
- Clear progress, cancellation, errors, and partial-completion reporting.
- Predictable behavior on large tables and interrupted jobs.
- Explicit compatibility and unsupported-feature reporting.
- Local-first operation; no data payloads sent to a remote service.
- Secure handling of credentials and connection information.

## Out of scope unless approved
- Web frontend, REST backend, cloud control plane, team collaboration, or hosted service.
- Arbitrary SQL console.
- Automatic destructive cleanup.
- Automatic overwrite/merge of existing target data.
- Silent schema transformations or best-effort conversion of unsupported PostgreSQL types.

## Open product decisions
- Exact monitoring metrics and refresh behavior.
- Exact maintenance/cleaning operations and their safeguards.
- Supported Linux distributions and minimum versions.
- Whether multiple PostgreSQL major versions need simultaneous support.
- Backup/restore integration expectations.
