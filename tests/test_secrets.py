from typing import Any

import pytest
from keyring.errors import PasswordDeleteError

from db_workbench.infrastructure.secrets import (
    KeyringSecretStore,
    SecretOperationError,
    SecretStorageUnavailableError,
)


class SecretServiceBackend:
    pass


class FailBackend:
    pass


class ChainerBackend:
    def __init__(self, backends: list[Any]) -> None:
        self.backends = backends


class FakeKeyring:
    def __init__(
        self,
        backend: Any,
        failures: dict[str, Exception] | None = None,
    ) -> None:
        self.backend = backend
        self.failures = failures or {}
        self.data: dict[tuple[str, str], str] = {}

    def get_keyring(self) -> Any:
        return self.backend

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self._maybe_fail("set_password")
        self.data[(service_name, username)] = password

    def get_password(self, service_name: str, username: str) -> str | None:
        self._maybe_fail("get_password")
        return self.data.get((service_name, username))

    def delete_password(self, service_name: str, username: str) -> None:
        self._maybe_fail("delete_password")
        if (service_name, username) not in self.data:
            raise PasswordDeleteError("not found")
        del self.data[(service_name, username)]

    def _maybe_fail(self, operation: str) -> None:
        failure = self.failures.get(operation)
        if failure is not None:
            raise failure


def _store(backend: Any, **kwargs: Any) -> tuple[KeyringSecretStore, FakeKeyring]:
    fake = FakeKeyring(backend, **kwargs)
    return (
        KeyringSecretStore(keyring_module=fake, env={"DBUS_SESSION_BUS_ADDRESS": "test"}),
        fake,
    )


def test_status_reports_secret_service_backend() -> None:
    store, _ = _store(SecretServiceBackend())

    status = store.status()

    assert status.available is True
    assert status.reason is None


def test_status_rejects_fail_backend() -> None:
    store, _ = _store(FailBackend())

    status = store.status()

    assert status.available is False
    assert status.reason is not None


def test_status_rejects_secure_backend_without_dbus_session() -> None:
    store = KeyringSecretStore(
        keyring_module=FakeKeyring(SecretServiceBackend()),
        env={},
    )

    status = store.status()

    assert status.available is False
    assert "D-Bus" in (status.reason or "")


def test_status_accepts_chainer_only_with_secure_child() -> None:
    secure_store, _ = _store(ChainerBackend([FailBackend(), SecretServiceBackend()]))
    insecure_store, _ = _store(ChainerBackend([FailBackend()]))

    assert secure_store.is_available() is True
    assert insecure_store.is_available() is False


def test_secret_operations_fail_closed_when_storage_is_unavailable() -> None:
    store, _ = _store(FailBackend())

    for operation in (
        lambda: store.set_secret("profile-1", "hunter2"),
        lambda: store.get_secret("profile-1"),
        lambda: store.delete_secret("profile-1"),
    ):
        with pytest.raises(SecretStorageUnavailableError):
            operation()


def test_set_get_delete_round_trip() -> None:
    store, fake = _store(SecretServiceBackend())

    store.set_secret("profile-1", "hunter2")
    assert store.get_secret("profile-1") == "hunter2"

    store.delete_secret("profile-1")
    assert store.get_secret("profile-1") is None
    assert fake.data == {}


def test_missing_secret_returns_none() -> None:
    store, _ = _store(SecretServiceBackend())

    assert store.get_secret("missing") is None


def test_delete_missing_secret_is_idempotent() -> None:
    store, _ = _store(SecretServiceBackend())

    store.delete_secret("missing")


def test_operation_errors_do_not_leak_the_secret() -> None:
    store, _ = _store(
        SecretServiceBackend(),
        failures={"set_password": RuntimeError("hunter2")},
    )

    with pytest.raises(SecretOperationError) as error:
        store.set_secret("profile-1", "hunter2")

    assert "hunter2" not in str(error.value)


def test_invalid_references_and_empty_secrets_are_rejected() -> None:
    store, _ = _store(SecretServiceBackend())

    with pytest.raises(ValueError):
        store.set_secret("", "hunter2")
    with pytest.raises(ValueError):
        store.set_secret("bad\nreference", "hunter2")
    with pytest.raises(ValueError):
        store.set_secret("profile-1", "")
