from datetime import UTC, datetime

from pytestqt.qtbot import QtBot

from db_workbench.domain.profiles import ConnectionProfile, ProfileRole
from db_workbench.infrastructure.postgres import (
    ConnectionIdentity,
    ConnectionTestResult,
    PermissionDiagnostics,
)
from db_workbench.ui.connection_test_worker import ConnectionTestTask


class FakeProfiles:
    def get_saved_password(self, profile_id: str) -> str | None:
        return "hunter2"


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


def _result() -> ConnectionTestResult:
    return ConnectionTestResult(
        ok=True,
        identity=ConnectionIdentity(
            current_user="app",
            session_user="app",
            current_database="appdb",
            server_version="PostgreSQL 18.0",
            server_address="127.0.0.1",
            server_port=5432,
            transaction_read_only=True,
        ),
        permissions=PermissionDiagnostics(
            role="app",
            is_superuser=False,
            can_create_databases=False,
            can_create_roles=False,
            is_replication=False,
            can_bypass_rls=False,
            can_connect=True,
            can_create_schema=False,
        ),
    )


def test_connection_test_worker_emits_success(qtbot: QtBot, monkeypatch) -> None:
    monkeypatch.setattr(
        "db_workbench.ui.connection_test_worker.test_connection",
        lambda *args, **kwargs: _result(),
    )
    task = ConnectionTestTask(_profile(), FakeProfiles())

    with qtbot.waitSignal(task.signals.result_ready, timeout=1000) as result:
        task.run()

    assert isinstance(result.args[0], ConnectionTestResult)


def test_connection_test_worker_emits_failure(qtbot: QtBot, monkeypatch) -> None:
    def fail(*args: object, **kwargs: object) -> ConnectionTestResult:
        return ConnectionTestResult(ok=False, error="password=<redacted>")

    monkeypatch.setattr(
        "db_workbench.ui.connection_test_worker.test_connection",
        fail,
    )
    task = ConnectionTestTask(_profile(), FakeProfiles())

    with qtbot.waitSignal(task.signals.failed, timeout=1000) as failure:
        task.run()

    assert failure.args[0] == "password=<redacted>"
