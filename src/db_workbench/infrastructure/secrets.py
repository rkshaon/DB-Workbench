"""Secure local secret storage through the Linux Secret Service."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, cast

import keyring
from keyring.errors import PasswordDeleteError

SERVICE_NAME = "db-workbench"


class SecretStoreError(RuntimeError):
    """Base error for secret-storage operations."""


class SecretStorageUnavailableError(SecretStoreError):
    """Raised when secure secret storage is not available."""


class SecretOperationError(SecretStoreError):
    """Raised when a keyring operation fails."""


class SecretStore(Protocol):
    """Minimal secret-storage interface used by the application."""

    def status(self) -> SecretStoreStatus: ...

    def is_available(self) -> bool: ...

    def set_secret(self, reference: str, secret: str) -> None: ...

    def get_secret(self, reference: str) -> str | None: ...

    def delete_secret(self, reference: str) -> None: ...


class KeyringModule(Protocol):
    """Subset of the ``keyring`` module used by :class:`KeyringSecretStore`."""

    def get_keyring(self) -> object: ...

    def set_password(self, service_name: str, username: str, password: str) -> None: ...

    def get_password(self, service_name: str, username: str) -> str | None: ...

    def delete_password(self, service_name: str, username: str) -> None: ...


@dataclass(frozen=True, slots=True)
class SecretStoreStatus:
    """Secret-store availability without exposing credentials."""

    available: bool
    backend: str
    reason: str | None = None


def _is_secure_backend(backend: object) -> bool:
    qualified_name = f"{type(backend).__module__}.{type(backend).__name__}".lower()

    if "fail" in qualified_name:
        return False
    if "secretservice" in qualified_name or "libsecret" in qualified_name:
        return True
    if "chainer" in qualified_name:
        return any(_is_secure_backend(candidate) for candidate in getattr(backend, "backends", ()))
    return False


class KeyringSecretStore:
    """Keyring-backed secret store that never falls back to plaintext."""

    def __init__(
        self,
        keyring_module: KeyringModule | None = None,
        service_name: str = SERVICE_NAME,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self._keyring = (
            keyring_module if keyring_module is not None else cast("KeyringModule", keyring)
        )
        self._service_name = service_name
        self._env = os.environ if env is None else env

    def status(self) -> SecretStoreStatus:
        try:
            backend = self._keyring.get_keyring()
        except Exception:
            return SecretStoreStatus(
                available=False,
                backend="unknown",
                reason="Unable to inspect the keyring backend.",
            )

        backend_name = f"{type(backend).__module__}.{type(backend).__name__}"
        if not _is_secure_backend(backend):
            return SecretStoreStatus(
                available=False,
                backend=backend_name,
                reason="No supported Linux Secret Service backend is active.",
            )

        if not self._env.get("DBUS_SESSION_BUS_ADDRESS") and not self._env.get("XDG_RUNTIME_DIR"):
            return SecretStoreStatus(
                available=False,
                backend=backend_name,
                reason="No D-Bus session is available for the Linux Secret Service.",
            )

        return SecretStoreStatus(available=True, backend=backend_name)

    def is_available(self) -> bool:
        return self.status().available

    def set_secret(self, reference: str, secret: str) -> None:
        self._require_available()
        self._validate_reference(reference)
        if not secret:
            raise ValueError("Secret must not be empty")

        try:
            self._keyring.set_password(self._service_name, reference, secret)
        except Exception:
            raise SecretOperationError("Unable to store secret") from None

    def get_secret(self, reference: str) -> str | None:
        self._require_available()
        self._validate_reference(reference)

        try:
            return self._keyring.get_password(self._service_name, reference)
        except Exception:
            raise SecretOperationError("Unable to read secret") from None

    def delete_secret(self, reference: str) -> None:
        self._require_available()
        self._validate_reference(reference)

        try:
            self._keyring.delete_password(self._service_name, reference)
        except PasswordDeleteError:
            return
        except Exception:
            raise SecretOperationError("Unable to delete secret") from None

    def _require_available(self) -> None:
        status = self.status()
        if not status.available:
            raise SecretStorageUnavailableError(
                status.reason or "Secure secret storage is unavailable."
            )

    @staticmethod
    def _validate_reference(reference: str) -> None:
        if (
            not reference
            or reference.strip() != reference
            or any(ord(character) < 32 for character in reference)
        ):
            raise ValueError("Secret reference must be a non-empty opaque identifier")
