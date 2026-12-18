from pathlib import Path

from pytestqt.qtbot import QtBot

from db_workbench.app import bootstrap
from db_workbench.domain.profiles import ProfileInput, ProfileRole
from db_workbench.logging_setup import shutdown_logging
from db_workbench.ui.profiles_page import ProfilesPage


class FakeSecretStore:
    def status(self):
        from db_workbench.infrastructure.secrets import SecretStoreStatus

        return SecretStoreStatus(available=False, backend="test", reason="unavailable")

    def is_available(self) -> bool:
        return False

    def set_secret(self, reference: str, secret: str) -> None:
        raise RuntimeError("unused")

    def get_secret(self, reference: str) -> str | None:
        raise RuntimeError("unused")

    def delete_secret(self, reference: str) -> None:
        raise RuntimeError("unused")


def _input() -> ProfileInput:
    return ProfileInput(
        display_name="Primary source",
        host="db.example",
        port=5432,
        database="app",
        username="reader",
        role=ProfileRole.SOURCE,
        sslmode="require",
        password=None,
    )


def test_profiles_page_lists_profiles_and_updates_buttons(
    qtbot: QtBot,
    temp_home: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    try:
        context = bootstrap()
    finally:
        shutdown_logging()

    page = ProfilesPage(context.profiles)
    qtbot.addWidget(page)

    assert page._table.rowCount() == 0
    assert page._edit_button.isEnabled() is False
    assert page._delete_button.isEnabled() is False
    assert page._test_button.isEnabled() is False

    context.profiles.create_profile(_input())
    page.refresh()

    assert page._table.rowCount() == 1
    assert page._table.item(0, 0).text() == "Primary source"
    assert page._table.item(0, 1).text() == "source"

    page._table.selectRow(0)
    assert page._edit_button.isEnabled() is True
    assert page._delete_button.isEnabled() is True
    assert page._test_button.isEnabled() is True

    context.engine.dispose()
