"""XDG-compliant application path resolution."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .config import APP_DIRECTORY_NAME


@dataclass(frozen=True, slots=True)
class AppPaths:
    """Resolved application directories."""

    config_dir: Path
    data_dir: Path
    state_dir: Path
    cache_dir: Path


def _xdg_base(env: Mapping[str, str], variable: str, default: Path) -> Path:
    raw = env.get(variable, "").strip()
    if not raw:
        return default
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        return default
    return candidate


def resolve_app_paths(
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> AppPaths:
    """Resolve XDG directories without creating them.

    Relative XDG values are ignored according to the XDG Base Directory
    specification. Tests can inject an environment mapping and home path.
    """

    environ = os.environ if env is None else env
    home_dir = home if home is not None else Path.home()

    return AppPaths(
        config_dir=_xdg_base(environ, "XDG_CONFIG_HOME", home_dir / ".config") / APP_DIRECTORY_NAME,
        data_dir=_xdg_base(environ, "XDG_DATA_HOME", home_dir / ".local" / "share")
        / APP_DIRECTORY_NAME,
        state_dir=_xdg_base(environ, "XDG_STATE_HOME", home_dir / ".local" / "state")
        / APP_DIRECTORY_NAME,
        cache_dir=_xdg_base(environ, "XDG_CACHE_HOME", home_dir / ".cache") / APP_DIRECTORY_NAME,
    )


def ensure_app_directories(paths: AppPaths) -> AppPaths:
    """Create application directories with owner-only permissions."""

    for directory in (
        paths.config_dir,
        paths.data_dir,
        paths.state_dir,
        paths.cache_dir,
    ):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    return paths


def get_app_paths() -> AppPaths:
    """Resolve and create the current user's application directories."""

    return ensure_app_directories(resolve_app_paths())
