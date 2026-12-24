"""Logging setup with credential redaction."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler

from .config import DEFAULT_LOG_LEVEL, LOG_FILE_NAME
from .paths import AppPaths, ensure_app_directories

_REDACTED = "<redacted>"
_MANAGED_HANDLER_ATTR = "_db_workbench_managed"

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
LOG_MAX_BYTES = 2_000_000
LOG_BACKUP_COUNT = 3

_SENSITIVE_KEY_PATTERN = (
    r"[A-Za-z0-9_.\-]*(?:password|passwd|pwd|secret|token|api[_-]?key|"
    r"authorization|auth)[A-Za-z0-9_.\-]*"
)

_AUTH_HEADER_PATTERN = re.compile(
    r"(?P<prefix>\bauthorization\s*[:=]\s*)[^\r\n,;]+",
    re.IGNORECASE,
)
_BEARER_PATTERN = re.compile(
    r"\b(?P<method>Bearer|Basic)\s+[A-Za-z0-9._~+/=\-]+",
    re.IGNORECASE,
)
_URI_CREDENTIAL_PATTERN = re.compile(r"(?P<scheme>[A-Za-z][A-Za-z0-9+.\-]*://)[^/\s@]+@")
_JSON_SECRET_PATTERN = re.compile(
    rf"(?P<open>[\"'])(?P<key>{_SENSITIVE_KEY_PATTERN})(?P=open)\s*:\s*"
    r"(?P<value_quote>[\"'])(?P<value>[^\"']*)(?P=value_quote)",
    re.IGNORECASE,
)
_KEY_VALUE_PATTERN = re.compile(
    rf"(?P<key>{_SENSITIVE_KEY_PATTERN})\s*[=:]\s*"
    r"(?P<value>\"[^\"]*\"|'[^']*'|[^\s,;&)\]}}]+)",
    re.IGNORECASE,
)


def redact(text: str) -> str:
    """Redact common credential shapes from text destined for logs."""

    redacted = _AUTH_HEADER_PATTERN.sub(r"\g<prefix>" + _REDACTED, text)
    redacted = _BEARER_PATTERN.sub(r"\g<method> " + _REDACTED, redacted)
    redacted = _URI_CREDENTIAL_PATTERN.sub(r"\g<scheme>" + _REDACTED + "@", redacted)

    def _json_repl(match: re.Match[str]) -> str:
        return (
            f"{match.group('open')}{match.group('key')}{match.group('open')}"
            f": {match.group('value_quote')}{_REDACTED}{match.group('value_quote')}"
        )

    redacted = _JSON_SECRET_PATTERN.sub(_json_repl, redacted)
    return _KEY_VALUE_PATTERN.sub(r"\g<key>=" + _REDACTED, redacted)


def safe_exception_message(exc: BaseException, fallback: str) -> str:
    """Return a user-safe error message without credential leakage."""

    return redact(str(exc)) or fallback


class RedactingFormatter(logging.Formatter):
    """Formatter that strips credential-bearing text from formatted records."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def resolve_log_level(level: str | int) -> int:
    """Return a valid logging level integer."""

    if isinstance(level, int):
        return level

    resolved = logging.getLevelNamesMapping().get(level.upper())
    if not isinstance(resolved, int):
        raise ValueError(f"Unknown log level: {level}")
    return resolved


def _mark_managed(handler: logging.Handler) -> None:
    setattr(handler, _MANAGED_HANDLER_ATTR, True)


def _is_managed(handler: logging.Handler) -> bool:
    return bool(getattr(handler, _MANAGED_HANDLER_ATTR, False))


def _remove_managed_handlers(root: logging.Logger) -> None:
    for handler in list(root.handlers):
        if _is_managed(handler):
            root.removeHandler(handler)
            handler.close()


def configure_logging(
    app_paths: AppPaths,
    level: str | int = DEFAULT_LOG_LEVEL,
) -> logging.Logger:
    """Configure redacted stderr and rotating-file logging."""

    ensure_app_directories(app_paths)
    root = logging.getLogger()
    root.setLevel(resolve_log_level(level))
    _remove_managed_handlers(root)

    formatter = RedactingFormatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    _mark_managed(stream_handler)
    root.addHandler(stream_handler)

    try:
        file_handler = RotatingFileHandler(
            app_paths.state_dir / LOG_FILE_NAME,
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
    except OSError:
        root.warning(
            "File logging is disabled; unable to open %s",
            app_paths.state_dir / LOG_FILE_NAME,
        )
    else:
        file_handler.setFormatter(formatter)
        _mark_managed(file_handler)
        root.addHandler(file_handler)

    return root


def shutdown_logging() -> None:
    """Close handlers created by :func:`configure_logging`."""

    _remove_managed_handlers(logging.getLogger())
