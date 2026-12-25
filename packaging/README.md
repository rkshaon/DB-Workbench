# DB Workbench Packaging

This directory contains the approved Ubuntu 24.04 x86_64 packaging build.

## Build

```sh
./packaging/build-deb.sh
```

The script:

1. Installs the optional `packaging` dependency group.
2. Builds a PyInstaller one-dir application.
3. Copies Alembic migrations into `/opt/db-workbench/migrations`.
4. Installs the `db-workbench` wrapper, desktop entry, icon, and documentation.
5. Builds `dist/db-workbench_0.1.0_amd64.deb`.
6. Writes `dist/db-workbench_0.1.0_amd64.deb.sha256`.

## Installed layout

```text
/opt/db-workbench/
  db-workbench
  migrations/
/usr/bin/db-workbench
/usr/share/applications/db-workbench.desktop
/usr/share/icons/hicolor/scalable/apps/db-workbench.svg
/usr/share/doc/db-workbench/
```

## Runtime behavior

- The wrapper sets `DB_WORKBENCH_MIGRATIONS_DIR` to the packaged migrations directory.
- Configuration, metadata, logs, and cache data remain in XDG locations.
- Credentials remain in the Linux Secret Service keyring.
- The package does not bundle secrets or local user data.

## Release artifacts

- `db-workbench_<version>_amd64.deb`
- `db-workbench_<version>_amd64.deb.sha256`
- source archive generated from the repository
- release notes and known limitations

## Verification checklist

- Install the `.deb` on a clean Ubuntu 24.04 x86_64 system.
- Launch from the desktop entry and `/usr/bin/db-workbench`.
- Confirm the app finds packaged migrations and creates XDG metadata.
- Confirm keyring/Secret Service behavior.
- Run unit and Qt tests from the repository.
- Verify artifact checksums.
