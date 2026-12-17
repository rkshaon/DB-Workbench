from pathlib import Path

from db_workbench.app import main
from db_workbench.logging_setup import shutdown_logging


def test_main_configures_logging_and_returns_zero(temp_home: Path) -> None:
    try:
        assert main() == 0
    finally:
        shutdown_logging()

    log_file = temp_home.parent / "state" / "db-workbench" / "db-workbench.log"
    assert log_file.is_file()
    assert "Starting DB Workbench" in log_file.read_text(encoding="utf-8")
