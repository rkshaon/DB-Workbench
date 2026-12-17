# PostgreSQL Support and Compatibility

## Baseline
PostgreSQL is the initial and only planned database engine. The supported server-version range must be decided after testing against the chosen driver and available environments.

## Metadata to inspect
Where permissions and server capabilities allow:
- Server and database identity/version.
- Schemas and tables.
- Columns, types, nullability, defaults, generated/identity attributes.
- Primary keys and unique constraints.
- Foreign keys and dependency relationships.
- Indexes and supported constraints.
- Database, table, and index sizes.
- Estimated row counts; exact counts only when explicitly requested with a cost warning.

## Safe schema operations
Potentially support:
- Creating missing tables after complete plan review.
- Adding missing columns only when the operation is safe under the documented policy (for example nullable columns or supported server-side defaults).
- Creating supported indexes and constraints after checking equivalence and dependencies.

Never silently alter existing types, nullability, or defaults. Unsupported or unsafe differences must be reported for manual handling.

## Data transfer requirements
- Require a stable primary key or explicitly supported unique key.
- Support composite keys when correctly handled.
- Reject tables with no stable supported key for incremental/resumable transfer.
- Read source rows in bounded key-ordered batches.
- Insert into target with conflict skipping; never update conflicts.
- Respect foreign-key dependency order and detect cycles/unsupported dependency patterns.

## Compatibility cases requiring explicit testing
Generated columns, identity and serial sequence behavior, enums, domains, ranges, composites, large objects, partitioning, inheritance, row-level security, extension-defined types, exclusion constraints, triggers and trigger side effects, unusual collations, and unsupported index methods.

The list is not a claim that these features are supported. The application must detect and report cases it cannot safely handle.
