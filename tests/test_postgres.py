from __future__ import annotations

from datetime import UTC, datetime

import pytest

from db_workbench.domain.profiles import ConnectionProfile, ProfileRole
from db_workbench.infrastructure.postgres import (
    PermissionDiagnostics,
    build_connection_engine,
)
from db_workbench.infrastructure.postgres import test_connection as run_connection_test


class FakeResult:
    def __init__(self, value: tuple[object, ...]) -> None:
        self._value = value

    def one(self) -> tuple[object, ...]:
        return self._value


class FakeConnection:
    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, statement: object) -> FakeResult:
        query = str(statement)
        if "current_user" in query:
            return FakeResult(("app", "app", "appdb", "PostgreSQL 18.0", "127.0.0.1", 5432, "on"))
        if "pg_roles" in query:
            return FakeResult((False, False, False, False, False))
        if "has_database_privilege" in query:
            return FakeResult((True, False))
        raise AssertionError(f"Unexpected query: {query}")


class FakeEngine:
    def __init__(self) -> None:
        self.disposed = False

    def connect(self) -> FakeConnection:
        return FakeConnection()

    def dispose(self) -> None:
        self.disposed = True


def _profile() -> ConnectionProfile:
    return ConnectionProfile(
        id="profile-1",
        display_name="Primary source",
        host="db.example",
        port=5432,
        database="app",
        username="reader",
        role=ProfileRole.SOURCE,
        sslmode="require",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        secret_reference="ref-1",
    )


def test_build_connection_engine_hides_password_and_sets_read_only_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, object]] = []

    def fake_create_engine(url: object, **kwargs: object) -> FakeEngine:
        captured.append({"url": url, "connect_args": kwargs.get("connect_args")})
        return FakeEngine()

    monkeypatch.setattr(
        "db_workbench.infrastructure.postgres.create_engine",
        fake_create_engine,
    )

    read_only_engine = build_connection_engine(_profile(), "hunter2")
    write_engine = build_connection_engine(_profile(), "hunter2", read_only=False)

    try:
        assert "hunter2" not in str(captured[0]["url"])
        assert captured[0]["url"].query["sslmode"] == "require"  # type: ignore[union-attr]
        read_only_args = captured[0]["connect_args"]
        write_args = captured[1]["connect_args"]
        assert isinstance(read_only_args, dict)
        assert isinstance(write_args, dict)
        assert read_only_args["options"] == "-c default_transaction_read_only=on"
        assert "options" not in write_args
    finally:
        read_only_engine.dispose()
        write_engine.dispose()


def test_permission_diagnostics_reports_privilege_warnings() -> None:
    diagnostics = PermissionDiagnostics(
        role="app",
        is_superuser=True,
        can_create_databases=True,
        can_create_roles=True,
        is_replication=True,
        can_bypass_rls=True,
        can_connect=True,
        can_create_schema=True,
    )

    assert diagnostics.warnings == (
        "Role has SUPERUSER privileges.",
        "Role can create databases.",
        "Role can create roles.",
        "Role has REPLICATION privileges.",
        "Role can bypass row-level security.",
    )


def test_test_connection_returns_identity_and_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_engine = FakeEngine()
    monkeypatch.setattr(
        "db_workbench.infrastructure.postgres.build_connection_engine",
        lambda *args, **kwargs: fake_engine,
    )

    result = run_connection_test(_profile(), "hunter2")

    assert result.ok is True
    assert result.identity is not None
    assert result.identity.current_user == "app"
    assert result.identity.transaction_read_only is True
    assert result.permissions is not None
    assert result.permissions.can_connect is True
    assert fake_engine.disposed is True


def test_test_connection_redacts_error_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_engine(*args: object, **kwargs: object) -> object:
        raise RuntimeError("login failed password=hunter2")

    monkeypatch.setattr(
        "db_workbench.infrastructure.postgres.build_connection_engine",
        failing_engine,
    )

    result = run_connection_test(_profile(), "hunter2")

    assert result.ok is False
    assert result.error is not None
    assert "hunter2" not in result.error
    assert "password=<redacted>" in result.error
