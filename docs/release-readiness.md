# Linux Release Readiness

Status: approved for Milestone 11 packaging implementation.

## Approved defaults

- Target: Ubuntu 24.04 x86_64 only.
- Format: PyInstaller one-dir bundled into a `.deb`.
- Bundling: bundle Python, PySide6/Qt, and psycopg/libpq; use system keyring/Secret Service.
- PostgreSQL compatibility: support and test PostgreSQL 16–18.
- Release artifacts: `.deb`, source archive, SHA-256 checksums, and release notes.
- Signing is deferred.

## Runtime and compatibility

- Confirm supported Linux distributions and minimum versions.
- Confirm supported Python runtime and PostgreSQL server range.
- Confirm PySide6/Qt runtime dependencies, including xcb and EGL libraries.
- Confirm glibc baseline implied by bundled Qt/psycopg wheels.
- Test on a clean supported distribution.

## Packaging

- Decide package format: PyInstaller one-dir, AppImage, Flatpak, `.deb`, or another approved format.
- Bundle or explicitly depend on Python, Qt, libpq, and keyring-related libraries.
- Include Alembic migration files and application metadata.
- Provide desktop entry, icon, MIME/file associations if needed.
- Verify Qt plugin discovery and offscreen/headless failure behavior.
- Verify upgrade/uninstall behavior and local data preservation.

## Security

- Verify Linux Secret Service/keyring behavior on supported desktops.
- Verify fail-closed behavior when secure secret storage is unavailable.
- Audit logs, crash reports, and diagnostics for credentials.
- Verify source read-only behavior and insert-only synchronization invariants.
- Verify schema-plan revalidation and maintenance operation whitelisting.
- Confirm no destructive maintenance is enabled by default.

## Data and recovery

- Document XDG config/data/state/cache locations.
- Document local SQLite backup and recovery expectations.
- Document transfer-job replay and partial-completion semantics.
- Document migration rollback expectations and limitations.

## Testing and release

- Run unit, Qt, and PostgreSQL integration tests on the release target.
- Run large-schema, large-table, cancellation, and interruption tests.
- Verify clean-machine installation and first-run behavior.
- Verify application launch from desktop entry and command line.
- Produce checksums and release notes.
- Record known limitations, unsupported PostgreSQL features, and recovery expectations.

## Required approvals

The following decisions are approved for Milestone 11:

1. Ubuntu 24.04 x86_64.
2. PyInstaller one-dir bundled into a `.deb`.
3. Bundle Python, PySide6/Qt, and psycopg/libpq; use system keyring/Secret Service.
4. PostgreSQL 16–18 compatibility target.
5. `.deb`, source archive, SHA-256 checksums, and release notes.
6. Signing is deferred.

Remaining release tasks:

- Build and test the package on a clean Ubuntu 24.04 x86_64 system.
- Verify desktop integration and packaged migrations.
- Verify keyring/Secret Service behavior.
- Run the PostgreSQL compatibility matrix.
- Publish checksums and release notes.
