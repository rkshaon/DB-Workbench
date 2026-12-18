from pytestqt.qtbot import QtBot

from db_workbench.ui.metadata_worker import MetadataTask


def test_metadata_task_emits_success(qtbot: QtBot) -> None:
    task = MetadataTask(lambda: {"ok": True})

    with qtbot.waitSignal(task.signals.succeeded, timeout=1000) as success:
        task.run()

    assert success.args[0] == {"ok": True}


def test_metadata_task_emits_failure_without_secrets(qtbot: QtBot) -> None:
    def fail() -> object:
        raise RuntimeError("login failed password=hunter2")

    task = MetadataTask(fail)

    with qtbot.waitSignal(task.signals.failed, timeout=1000) as failure:
        task.run()

    assert "hunter2" not in failure.args[0]
    assert "password=<redacted>" in failure.args[0]
