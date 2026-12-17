# Local Application Data Model

This document describes candidate local metadata concepts, not a finalized schema. Confirm exact fields and migrations during implementation.

## Candidate entities
- **ConnectionProfile:** stable local ID, display name, host, port, database, username, SSL/options, declared purpose/role, created/updated timestamps. No password field.
- **SecretReference:** opaque keyring/service reference associated with a profile; never the secret itself.
- **AppSetting:** non-secret user preferences and UI settings.
- **TransferJob:** job ID, source/target profile IDs, selected tables, status, timestamps, configuration snapshot, summary counters, safe error summary.
- **TableJobProgress:** job ID, table identity, last committed key/cursor, committed row counters, state, last safe error summary.
- **SchemaPlanRecord (optional):** plan ID, source/target identities, metadata fingerprint, generated operations, approval metadata, status and timestamps. Persist only if a real workflow requires it.

## Job states
Candidate states: queued, running, completed, partially_failed, failed, cancelled, interrupted.

Persist progress only after the corresponding target batch commits. A crash between target commit and local metadata update may cause replay; conflict skipping must make replay safe within the documented semantics. Do not claim whole-job atomicity or exactly-once processing.

## Data retention
SQLite is for application metadata only. Never store copied row payloads, full source table snapshots, or credentials. Define retention and cleanup for job history before implementation.
