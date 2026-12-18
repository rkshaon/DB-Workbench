"""Read-only PostgreSQL connection testing and permission diagnostics."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine, NullPool, create_engine, text
from sqlalchemy.engine import URL, Connection

from ..domain.profiles import ConnectionProfile
from ..logging_setup import redact

CONNECT_TIMEOUT_SECONDS = 10
APPLICATION_NAME = "db-workbench"


@dataclass(frozen=True, slots=True)
class ConnectionIdentity:
    current_user: str
    session_user: str
    current_database: str
    server_version: str
    server_address: str | None
    server_port: int | None
    transaction_read_only: bool


@dataclass(frozen=True, slots=True)
class PermissionDiagnostics:
    role: str
    is_superuser: bool
    can_create_databases: bool
    can_create_roles: bool
    is_replication: bool
    can_bypass_rls: bool
    can_connect: bool
    can_create_schema: bool

    @property
    def warnings(self) -> tuple[str, ...]:
        warnings: list[str] = []
        if self.is_superuser:
            warnings.append("Role has SUPERUSER privileges.")
        if self.can_create_databases:
            warnings.append("Role can create databases.")
        if self.can_create_roles:
            warnings.append("Role can create roles.")
        if self.is_replication:
            warnings.append("Role has REPLICATION privileges.")
        if self.can_bypass_rls:
            warnings.append("Role can bypass row-level security.")
        return tuple(warnings)


@dataclass(frozen=True, slots=True)
class ConnectionTestResult:
    ok: bool
    identity: ConnectionIdentity | None = None
    permissions: PermissionDiagnostics | None = None
    error: str | None = None


def build_connection_engine(
    profile: ConnectionProfile,
    password: str | None,
    timeout: int = CONNECT_TIMEOUT_SECONDS,
) -> Engine:
    """Build a read-only, non-pooled engine for one connection test."""

    url = URL.create(
        drivername="postgresql+psycopg",
        username=profile.username,
        password=password,
        host=profile.host,
        port=profile.port,
        database=profile.database,
        query={"sslmode": profile.sslmode},
    )

    return create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": timeout,
            "application_name": APPLICATION_NAME,
            "options": "-c default_transaction_read_only=on",
        },
    )


def test_connection(
    profile: ConnectionProfile,
    password: str | None,
    timeout: int = CONNECT_TIMEOUT_SECONDS,
) -> ConnectionTestResult:
    """Test a profile connection without modifying the remote database."""

    engine: Engine | None = None
    try:
        engine = build_connection_engine(profile, password, timeout)
        with engine.connect() as connection:
            identity = _read_identity(connection)
            permissions = _read_permissions(connection, identity.current_user)
    except Exception as exc:
        return ConnectionTestResult(ok=False, error=redact(str(exc)) or "Connection failed")
    finally:
        if engine is not None:
            engine.dispose()

    return ConnectionTestResult(
        ok=True,
        identity=identity,
        permissions=permissions,
    )


def _read_identity(connection: Connection) -> ConnectionIdentity:
    row = connection.execute(
        text(
            "SELECT current_user, session_user, current_database(), version(), "
            "inet_server_addr()::text, inet_server_port(), "
            "current_setting('transaction_read_only')"
        )
    ).one()
    server_port = row[5]
    return ConnectionIdentity(
        current_user=str(row[0]),
        session_user=str(row[1]),
        current_database=str(row[2]),
        server_version=str(row[3]),
        server_address=str(row[4]) if row[4] is not None else None,
        server_port=int(server_port) if server_port is not None else None,
        transaction_read_only=str(row[6]).lower() in {"on", "true", "1"},
    )


def _read_permissions(connection: Connection, role: str) -> PermissionDiagnostics:
    row = connection.execute(
        text(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = current_user"
        )
    ).one()

    privileges = connection.execute(
        text(
            "SELECT has_database_privilege(current_user, current_database(), 'CONNECT'), "
            "has_schema_privilege(current_user, 'public', 'CREATE')"
        )
    ).one()

    return PermissionDiagnostics(
        role=role,
        is_superuser=bool(row[0]),
        can_create_databases=bool(row[1]),
        can_create_roles=bool(row[2]),
        is_replication=bool(row[3]),
        can_bypass_rls=bool(row[4]),
        can_connect=bool(privileges[0]),
        can_create_schema=bool(privileges[1]),
    )
