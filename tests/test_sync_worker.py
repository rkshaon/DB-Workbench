from datetime import UTC, datetime

from pytestqt.qtbot import QtBot

from db_workbench.domain.data_sync import SyncResult
from db_workbench.ui.sync_worker import SyncTask


class FakeProfiles:
    def get_saved_password(self, profile_id: str) -> str | None:
        return None


def test_sync_task_emits_success(qtbot: QtBot, monkeypatch) -> None:
    result = SyncResult(
        ok=True,
        cancelled=False,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        table_results=(),
    )
    monkeypatch.setattr(
        "db_workbench.ui.sync_worker.run_transfer",
        lambda *args, **kwargs: result,
    )
    task = SyncTask(
        source=_profile("source"),
        target=_profile("target"),
        selected_tables=(("public", "orders"),),
        batch_size=10,
        profiles=FakeProfiles(),
    )

    with qtbot.waitSignal(task.signals.succeeded, timeout=1000) as success:
        task.run()

    assert success.args[0] is result


def test_sync_task_emits_failure_without_secrets(qtbot: QtBot, monkeypatch) -> None:
    def fail(*args: object, **kwargs: object) -> object:
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr("db_workbench.ui.sync_worker.run_transfer", fail)
    task = SyncTask(
        source=_profile("source"),
        target=_profile("target"),
        selected_tables=(("public", "orders"),),
        batch_size=10,
        profiles=FakeProfiles(),
    )

    with qtbot.waitSignal(task.signals.failed, timeout=1000) as failure:
        task.run()

    assert "hunter2" not in failure.args[0]
    assert "password=<redacted>" in failure.args[0]


def _profile(profile_id: str):
    from db_workbench.domain.profiles import ConnectionProfile, ProfileRole

    return ConnectionProfile(
        id=profile_id,
        display_name="Profile",
        host="db.example",
        port=5432,
        database="app",
        username="reader",
        role=ProfileRole.SOURCE if profile_id == "source" else ProfileRole.TARGET,
        sslmode="require",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        secret_reference=None,
    )
