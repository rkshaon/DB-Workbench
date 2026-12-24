import logging
from pathlib import Path

from db_workbench.logging_setup import (
    RedactingFormatter,
    configure_logging,
    redact,
    resolve_log_level,
    safe_exception_message,
    shutdown_logging,
)
from db_workbench.paths import AppPaths


def test_redacts_uri_credentials() -> None:
    text = "connecting to postgresql://admin:supersecret@db.example:5432/app"

    result = redact(text)

    assert "supersecret" not in result
    assert result == "connecting to postgresql://<redacted>@db.example:5432/app"


def test_redacts_key_value_credentials() -> None:
    text = "login password=hunter2 api_key='abc123' token: xyz"

    result = redact(text)

    assert "hunter2" not in result
    assert "abc123" not in result
    assert "xyz" not in result
    assert "password=<redacted>" in result


def test_redacts_json_credentials() -> None:
    text = '{"username": "admin", "password": "hunter2", "api_key": "abc123"}'

    result = redact(text)

    assert "hunter2" not in result
    assert "abc123" not in result
    assert '"password": "<redacted>"' in result
    assert '"api_key": "<redacted>"' in result


def test_redacts_authorization_headers_and_bearer_tokens() -> None:
    text = "Authorization: Bearer sk-abc123 and Bearer sk-def456"

    result = redact(text)

    assert "sk-abc123" not in result
    assert "sk-def456" not in result
    assert "<redacted>" in result


def test_keeps_non_sensitive_text() -> None:
    text = "loaded 10 rows from public.orders"

    assert redact(text) == text


def test_safe_exception_message_redacts_and_falls_back() -> None:
    assert safe_exception_message(RuntimeError("password=hunter2"), "failed") == (
        "password=<redacted>"
    )
    assert safe_exception_message(RuntimeError(""), "failed") == "failed"


def test_formatter_redacts_exception_messages() -> None:
    formatter = RedactingFormatter("%(levelname)s %(message)s")
    record = logging.LogRecord(
        name="test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="connection failed password=%s",
        args=("hunter2",),
        exc_info=None,
    )

    result = formatter.format(record)

    assert "hunter2" not in result
    assert "password=<redacted>" in result


def test_configure_logging_writes_redacted_output(tmp_path: Path) -> None:
    app_paths = AppPaths(
        config_dir=tmp_path / "config",
        data_dir=tmp_path / "data",
        state_dir=tmp_path / "state",
        cache_dir=tmp_path / "cache",
    )

    configure_logging(app_paths, level="INFO")
    logging.getLogger("db_workbench.test").error("password=%s", "hunter2")
    shutdown_logging()

    log_text = (app_paths.state_dir / "db-workbench.log").read_text(encoding="utf-8")
    assert "hunter2" not in log_text
    assert "password=<redacted>" in log_text


def test_resolve_log_level_rejects_unknown_values() -> None:
    assert resolve_log_level("INFO") == logging.INFO
    assert resolve_log_level(logging.WARNING) == logging.WARNING

    try:
        resolve_log_level("NOT-A-LEVEL")
    except ValueError as exc:
        assert "Unknown log level" in str(exc)
    else:
        raise AssertionError("expected ValueError")
