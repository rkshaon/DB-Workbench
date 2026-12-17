# Skill: Safe PostgreSQL Data Synchronization

## Use when
Implementing data copy, incremental transfer, retries, batching, dependency ordering, or transfer progress.

## Non-negotiable behavior
- Source is read-only.
- Target behavior is insert missing rows and skip conflicts only.
- Never update existing target rows; do not use ON CONFLICT DO UPDATE.
- Never delete, truncate, drop, rename, or destructively alter target objects as part of sync.
- Require a supported stable primary key or unique key; support composite keys only when correctly implemented.
- Reject tables without a stable supported key for incremental/resumable transfer.
- Stream rows in bounded batches; never load an entire table into memory.
- Do not stage row payloads in local SQLite.
- Commit per batch. Persist progress/counters only after target commit.
- Explain partial completion and retry semantics; do not claim whole-job atomicity or exactly-once delivery.
- Preserve foreign-key dependency order; detect cycles and unsupported patterns.
- Do not silently disable constraints or triggers.

## Implementation guidance
Inspect existing code and tests first. Define explicit table/key/batch contracts. Handle identity/sequence behavior only for cases with integration coverage. Fail clearly when types or features cannot be transferred safely.

## Required tests
Prove source remains unchanged, existing target values remain unchanged, conflicts are skipped, batch bounds are respected, progress follows commit, cancellation is safe, and retries do not overwrite existing target rows.
