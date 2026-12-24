from datetime import UTC, datetime

from pytestqt.qtbot import QtBot

from db_workbench.domain.data_sync import SyncResult
from db_workbench.ui.sync_worker import ResumeTask, SyncTask


class FakeJobs:
    def __init__(self, result: SyncResult | None = None, error: Exception | None = None) -> None:
        self.result = result
        self.error = error

    def start_job(self, *args: object, **kwargs: object) -> tuple[object, SyncResult]:
        if self.error is not None:
            raise self.error
        return object(), self.result

    def resume_job(self, *args: object, **kwargs: object) -> tuple[object, SyncResult]:
        if self.error is not None:
            raise self.error
        return object(), self.result


def _result() -> SyncResult:
    return SyncResult(
        ok=True,
        cancelled=False,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        table_results=(),
    )


def test_sync_task_emits_success(qtbot: QtBot) -> None:
    task = SyncTask(
        source=_profile("source"),
        target=_profile("target"),
        selected_tables=(("public", "orders"),),
        batch_size=10,
        jobs=FakeJobs(result=_result()),
    )

    with qtbot.waitSignal(task.signals.succeeded, timeout=1000) as success:
        task.run()

    assert isinstance(success.args[0], SyncResult)


def test_sync_task_emits_failure_without_secrets(qtbot: QtBot) -> None:
    task = SyncTask(
        source=_profile("source"),
        target=_profile("target"),
        selected_tables=(("public", "orders"),),
        batch_size=10,
        jobs=FakeJobs(error=RuntimeError("password=hunter2")),
    )

    with qtbot.waitSignal(task.signals.failed, timeout=1000) as failure:
        task.run()

    assert "hunter2" not in failure.args[0]
    assert "password=<redacted>" in failure.args[0]


def test_resume_task_emits_success(qtbot: QtBot) -> None:
    task = ResumeTask("job-1", FakeJobs(result=_result()))

    with qtbot.waitSignal(task.signals.succeeded, timeout=1000) as success:
        task.run()

    assert isinstance(success.args[0], SyncResult)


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
