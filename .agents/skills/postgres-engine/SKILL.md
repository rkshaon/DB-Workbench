# Skill: PostgreSQL Inspection and Compatibility

## Use when
Inspecting PostgreSQL metadata, server capabilities, permissions, sizes, schema objects, or compatibility.

## Rules
- Treat PostgreSQL as an external system whose schema is not controlled by this application.
- Use SQLAlchemy 2.x/psycopg 3 only after the repository's chosen versions are confirmed.
- Use parameterized operations and safe identifier composition; never interpolate untrusted identifiers into SQL.
- Use least privilege and clearly distinguish source/read-only from target roles.
- Inspect metadata without assuming every PostgreSQL feature is supported.
- Detect and report unsupported types, generated/identity columns, partitioning, inheritance, RLS, extensions, and unusual constraints where relevant.
- Estimate row counts by default; exact counts require explicit user intent and a cost warning.
- Do not require superuser privileges.

## Verification
Use disposable PostgreSQL integration databases. Test permissions and unsupported cases explicitly. Never point tests at production databases.
