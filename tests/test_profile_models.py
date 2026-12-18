import pytest

from db_workbench.domain.profiles import (
    ProfileInput,
    ProfileRole,
    validate_profile_input,
)


def _input(**overrides: object) -> ProfileInput:
    values = {
        "display_name": "Primary source",
        "host": "db.example",
        "port": 5432,
        "database": "app",
        "username": "reader",
        "role": ProfileRole.SOURCE,
        "sslmode": "require",
        "password": "hunter2",
    }
    values.update(overrides)
    return ProfileInput(**values)


def test_valid_profile_input_passes_validation() -> None:
    validate_profile_input(_input())


def test_profile_rejects_invalid_host_and_whitespace() -> None:
    with pytest.raises(ValueError):
        validate_profile_input(_input(host="bad host"))
    with pytest.raises(ValueError):
        validate_profile_input(_input(database=" trailing "))


def test_profile_rejects_invalid_port_and_sslmode() -> None:
    with pytest.raises(ValueError):
        validate_profile_input(_input(port=0))
    with pytest.raises(ValueError):
        validate_profile_input(_input(port=65536))
    with pytest.raises(ValueError):
        validate_profile_input(_input(sslmode="insecure"))


def test_profile_rejects_control_characters_and_empty_names() -> None:
    with pytest.raises(ValueError):
        validate_profile_input(_input(display_name=""))
    with pytest.raises(ValueError):
        validate_profile_input(_input(username="bad\nname"))
