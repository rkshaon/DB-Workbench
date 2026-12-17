from pathlib import Path

from db_workbench.paths import ensure_app_directories, resolve_app_paths


def test_resolves_xdg_application_directories(tmp_path: Path) -> None:
    env = {
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
    }

    paths = resolve_app_paths(env=env, home=tmp_path / "home")

    assert paths.config_dir == tmp_path / "config" / "db-workbench"
    assert paths.data_dir == tmp_path / "data" / "db-workbench"
    assert paths.state_dir == tmp_path / "state" / "db-workbench"
    assert paths.cache_dir == tmp_path / "cache" / "db-workbench"


def test_falls_back_to_home_when_xdg_variables_are_unset(tmp_path: Path) -> None:
    home = tmp_path / "home"

    paths = resolve_app_paths(env={}, home=home)

    assert paths.config_dir == home / ".config" / "db-workbench"
    assert paths.data_dir == home / ".local" / "share" / "db-workbench"
    assert paths.state_dir == home / ".local" / "state" / "db-workbench"
    assert paths.cache_dir == home / ".cache" / "db-workbench"


def test_ignores_relative_xdg_values(tmp_path: Path) -> None:
    home = tmp_path / "home"
    env = {
        "XDG_CONFIG_HOME": "relative-config",
        "XDG_DATA_HOME": "relative-data",
        "XDG_STATE_HOME": "relative-state",
        "XDG_CACHE_HOME": "relative-cache",
    }

    paths = resolve_app_paths(env=env, home=home)

    assert paths.config_dir == home / ".config" / "db-workbench"
    assert paths.data_dir == home / ".local" / "share" / "db-workbench"
    assert paths.state_dir == home / ".local" / "state" / "db-workbench"
    assert paths.cache_dir == home / ".cache" / "db-workbench"


def test_ensure_app_directories_creates_owner_only_directories(tmp_path: Path) -> None:
    env = {
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
    }
    paths = resolve_app_paths(env=env, home=tmp_path / "home")

    ensure_app_directories(paths)

    for directory in (
        paths.config_dir,
        paths.data_dir,
        paths.state_dir,
        paths.cache_dir,
    ):
        assert directory.is_dir()
        assert directory.stat().st_mode & 0o777 == 0o700
