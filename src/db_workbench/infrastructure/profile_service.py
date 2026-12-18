"""Profile workflows coordinating local metadata and keyring secrets."""

from __future__ import annotations

from uuid import uuid4

from ..domain.profiles import (
    ConnectionProfile,
    ProfileInput,
    ProfileNotFoundError,
    validate_profile_input,
)
from .profile_repository import ProfileRepository
from .secrets import SecretStorageUnavailableError, SecretStore


class ProfileService:
    """Create, update, delete, and inspect connection profiles safely."""

    def __init__(self, repository: ProfileRepository, secret_store: SecretStore) -> None:
        self._repository = repository
        self._secret_store = secret_store

    def list_profiles(self) -> list[ConnectionProfile]:
        return self._repository.list_profiles()

    def get_profile(self, profile_id: str) -> ConnectionProfile:
        return self._repository.get_profile(profile_id)

    def create_profile(self, value: ProfileInput) -> ConnectionProfile:
        validate_profile_input(value)
        self._require_secret_storage_for_password(value.password)

        profile_id = uuid4().hex
        secret_reference = uuid4().hex if value.password else None
        profile = self._repository.create_profile(profile_id, value)

        if secret_reference is None or value.password is None:
            return profile

        try:
            self._secret_store.set_secret(secret_reference, value.password)
            self._repository.set_secret_reference(profile_id, secret_reference)
        except Exception:
            self._cleanup_failed_secret_write(profile_id, secret_reference)
            raise

        return self._repository.get_profile(profile_id)

    def update_profile(self, profile_id: str, value: ProfileInput) -> ConnectionProfile:
        validate_profile_input(value)
        existing = self._repository.get_profile(profile_id)
        self._require_secret_storage_for_password(value.password)

        profile = self._repository.update_profile(profile_id, value)
        if value.password is None or value.password == "":
            return profile

        secret_reference = existing.secret_reference or uuid4().hex
        is_new_reference = existing.secret_reference is None

        try:
            self._secret_store.set_secret(secret_reference, value.password)
            self._repository.set_secret_reference(profile_id, secret_reference)
        except Exception:
            if is_new_reference:
                self._try_delete_secret(secret_reference)
            raise

        return self._repository.get_profile(profile_id)

    def delete_profile(self, profile_id: str) -> bool:
        profile = self._repository.get_profile(profile_id)
        if profile.secret_reference is not None:
            self._require_secret_storage()
            self._secret_store.delete_secret(profile.secret_reference)

        return self._repository.delete_profile(profile_id)

    def get_saved_password(self, profile_id: str) -> str | None:
        profile = self._repository.get_profile(profile_id)
        if profile.secret_reference is None:
            return None

        self._require_secret_storage()
        return self._secret_store.get_secret(profile.secret_reference)

    def _require_secret_storage_for_password(self, password: str | None) -> None:
        if password is not None and password != "":
            self._require_secret_storage()

    def _require_secret_storage(self) -> None:
        if not self._secret_store.is_available():
            raise SecretStorageUnavailableError(
                "Secure secret storage is unavailable; passwords cannot be saved or read."
            )

    def _cleanup_failed_secret_write(self, profile_id: str, secret_reference: str) -> None:
        self._try_delete_secret(secret_reference)
        try:
            self._repository.delete_profile(profile_id)
        except ProfileNotFoundError:
            return

    def _try_delete_secret(self, secret_reference: str) -> None:
        try:
            self._secret_store.delete_secret(secret_reference)
        except Exception:
            return
