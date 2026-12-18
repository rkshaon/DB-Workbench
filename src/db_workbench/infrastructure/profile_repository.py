"""SQLite persistence for connection profiles and secret references."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Column,
    DateTime,
    Engine,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    UniqueConstraint,
    delete,
    insert,
    outerjoin,
    select,
    update,
)
from sqlalchemy.engine import RowMapping

from ..domain.profiles import (
    ConnectionProfile,
    ProfileInput,
    ProfileNotFoundError,
    ProfileRole,
)

metadata = MetaData()

connection_profiles = Table(
    "connection_profiles",
    metadata,
    Column("id", String(length=36), nullable=False),
    Column("display_name", String(length=200), nullable=False),
    Column("host", String(length=255), nullable=False),
    Column("port", Integer, nullable=False),
    Column("database", String(length=255), nullable=False),
    Column("username", String(length=255), nullable=False),
    Column("role", String(length=16), nullable=False),
    Column("sslmode", String(length=32), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("id", name="pk_connection_profiles"),
)

secret_references = Table(
    "secret_references",
    metadata,
    Column("profile_id", String(length=36), nullable=False),
    Column("reference", String(length=255), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["profile_id"],
        ["connection_profiles.id"],
        name="fk_secret_references_profile_id",
        ondelete="CASCADE",
    ),
    PrimaryKeyConstraint("profile_id", name="pk_secret_references"),
    UniqueConstraint("reference", name="uq_secret_references_reference"),
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: object) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("Expected datetime value")
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class ProfileRepository:
    """Local metadata repository for non-secret connection profiles."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list_profiles(self) -> list[ConnectionProfile]:
        statement = (
            select(
                connection_profiles.c.id,
                connection_profiles.c.display_name,
                connection_profiles.c.host,
                connection_profiles.c.port,
                connection_profiles.c.database,
                connection_profiles.c.username,
                connection_profiles.c.role,
                connection_profiles.c.sslmode,
                connection_profiles.c.created_at,
                connection_profiles.c.updated_at,
                secret_references.c.reference,
            )
            .select_from(
                outerjoin(
                    connection_profiles,
                    secret_references,
                    connection_profiles.c.id == secret_references.c.profile_id,
                )
            )
            .order_by(connection_profiles.c.display_name, connection_profiles.c.id)
        )

        with self._engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()

        return [self._to_profile(row) for row in rows]

    def get_profile(self, profile_id: str) -> ConnectionProfile:
        statement = (
            select(
                connection_profiles.c.id,
                connection_profiles.c.display_name,
                connection_profiles.c.host,
                connection_profiles.c.port,
                connection_profiles.c.database,
                connection_profiles.c.username,
                connection_profiles.c.role,
                connection_profiles.c.sslmode,
                connection_profiles.c.created_at,
                connection_profiles.c.updated_at,
                secret_references.c.reference,
            )
            .select_from(
                outerjoin(
                    connection_profiles,
                    secret_references,
                    connection_profiles.c.id == secret_references.c.profile_id,
                )
            )
            .where(connection_profiles.c.id == profile_id)
        )

        with self._engine.connect() as connection:
            row = connection.execute(statement).mappings().first()

        if row is None:
            raise ProfileNotFoundError(profile_id)
        return self._to_profile(row)

    def create_profile(self, profile_id: str, value: ProfileInput) -> ConnectionProfile:
        now = _utc_now()
        with self._engine.begin() as connection:
            connection.execute(
                insert(connection_profiles).values(
                    id=profile_id,
                    display_name=value.display_name,
                    host=value.host,
                    port=value.port,
                    database=value.database,
                    username=value.username,
                    role=value.role.value,
                    sslmode=value.sslmode,
                    created_at=now,
                    updated_at=now,
                )
            )

        return self.get_profile(profile_id)

    def update_profile(self, profile_id: str, value: ProfileInput) -> ConnectionProfile:
        self.get_profile(profile_id)
        with self._engine.begin() as connection:
            connection.execute(
                update(connection_profiles)
                .where(connection_profiles.c.id == profile_id)
                .values(
                    display_name=value.display_name,
                    host=value.host,
                    port=value.port,
                    database=value.database,
                    username=value.username,
                    role=value.role.value,
                    sslmode=value.sslmode,
                    updated_at=_utc_now(),
                )
            )

        return self.get_profile(profile_id)

    def delete_profile(self, profile_id: str) -> bool:
        self.get_profile(profile_id)
        with self._engine.begin() as connection:
            connection.execute(
                delete(secret_references).where(secret_references.c.profile_id == profile_id)
            )
            result = connection.execute(
                delete(connection_profiles).where(connection_profiles.c.id == profile_id)
            )

        return result.rowcount == 1

    def set_secret_reference(self, profile_id: str, reference: str) -> None:
        self.get_profile(profile_id)
        now = _utc_now()
        with self._engine.begin() as connection:
            existing = connection.execute(
                select(secret_references.c.reference).where(
                    secret_references.c.profile_id == profile_id
                )
            ).scalar_one_or_none()

            if existing is None:
                connection.execute(
                    insert(secret_references).values(
                        profile_id=profile_id,
                        reference=reference,
                        created_at=now,
                        updated_at=now,
                    )
                )
            else:
                connection.execute(
                    update(secret_references)
                    .where(secret_references.c.profile_id == profile_id)
                    .values(reference=reference, updated_at=now)
                )

    def get_secret_reference(self, profile_id: str) -> str | None:
        self.get_profile(profile_id)
        with self._engine.connect() as connection:
            return connection.execute(
                select(secret_references.c.reference).where(
                    secret_references.c.profile_id == profile_id
                )
            ).scalar_one_or_none()

    @staticmethod
    def _to_profile(row: RowMapping) -> ConnectionProfile:
        role_value = str(row["role"])
        secret_reference = row["reference"]
        return ConnectionProfile(
            id=str(row["id"]),
            display_name=str(row["display_name"]),
            host=str(row["host"]),
            port=int(row["port"]),
            database=str(row["database"]),
            username=str(row["username"]),
            role=ProfileRole(role_value),
            sslmode=str(row["sslmode"]),
            created_at=_as_utc(row["created_at"]),
            updated_at=_as_utc(row["updated_at"]),
            secret_reference=(str(secret_reference) if secret_reference is not None else None),
        )
