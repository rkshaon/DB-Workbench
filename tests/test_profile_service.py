from pathlib import Path

import pytest

from db_workbench.domain.profiles import ProfileInput, ProfileNotFoundError, ProfileRole
from db_workbench.infrastructure.local_db import create_local_engine, run_migrations
from db_workbench.infrastructure.profile_repository import ProfileRepository
from db_workbench.infrastructure.profile_service import ProfileService
from db_workbench.infrastructure.secrets import SecretStorageUnavailableError, SecretStoreStatus


class FakeSecretStore:
    def __init__(self, available: bool = True) -> None:
        self.available = available
        self.data: dict[str, str] = {}

    def status(self) -> SecretStoreStatus:
        return SecretStoreStatus(
            available=self.available,
            backend="test",
            reason=None if self.available else "unavailable",
        )

    def is_available(self) -> bool:
        return self.available

    def set_secret(self, reference: str, secret: str) -> None:
        self.data[reference] = secret

    def get_secret(self, reference: str) -> str | None:
        return self.data.get(reference)

    def delete_secret(self, reference: str) -> None:
        self.data.pop(reference, None)


def _input(password: str | None = "hunter2") -> ProfileInput:
    return ProfileInput(
        display_name="Primary source",
        host="db.example",
        port=5432,
        database="app",
        username="reader",
        role=ProfileRole.SOURCE,
        sslmode="require",
        password=password,
    )


def _service(tmp_path: Path, available: bool = True) -> tuple[ProfileService, FakeSecretStore]:
    database_path = tmp_path / "db-workbench.sqlite3"
    run_migrations(database_path)
    engine = create_local_engine(database_path)
    secret_store = FakeSecretStore(available=available)
    return ProfileService(ProfileRepository(engine), secret_store), secret_store


def test_create_profile_stores_only_a_secret_reference(tmp_path: Path) -> None:
    service, secret_store = _service(tmp_path)

    profile = service.create_profile(_input())

    assert profile.has_saved_secret is True
    assert profile.secret_reference is not None
    assert secret_store.data[profile.secret_reference] == "hunter2"
    assert service.get_saved_password(profile.id) == "hunter2"


def test_create_profile_without_password_has_no_secret_reference(tmp_path: Path) -> None:
    service, secret_store = _service(tmp_path)

    profile = service.create_profile(_input(password=None))

    assert profile.has_saved_secret is False
    assert secret_store.data == {}
    assert service.get_saved_password(profile.id) is None


def test_update_profile_can_set_and_keep_passwords(tmp_path: Path) -> None:
    service, secret_store = _service(tmp_path)
    profile = service.create_profile(_input(password=None))

    updated = service.update_profile(profile.id, _input(password="new-password"))
    assert updated.has_saved_secret is True
    assert service.get_saved_password(profile.id) == "new-password"

    kept = service.update_profile(profile.id, _input(password=None))
    assert kept.secret_reference == updated.secret_reference
    assert service.get_saved_password(profile.id) == "new-password"
    assert list(secret_store.data.values()) == ["new-password"]


def test_delete_profile_removes_secret_and_local_metadata(tmp_path: Path) -> None:
    service, secret_store = _service(tmp_path)
    profile = service.create_profile(_input())
    secret_reference = profile.secret_reference

    assert service.delete_profile(profile.id) is True

    assert secret_store.data == {}
    assert secret_reference is not None
    with pytest.raises(ProfileNotFoundError):
        service.get_profile(profile.id)


def test_delete_profile_fails_closed_when_secret_storage_is_unavailable(tmp_path: Path) -> None:
    service, secret_store = _service(tmp_path)
    profile = service.create_profile(_input())
    secret_store.available = False

    with pytest.raises(SecretStorageUnavailableError):
        service.delete_profile(profile.id)

    assert service.get_profile(profile.id) is not None
    assert secret_store.data


def test_create_profile_fails_closed_when_secret_storage_is_unavailable(tmp_path: Path) -> None:
    service, _ = _service(tmp_path, available=False)

    with pytest.raises(SecretStorageUnavailableError):
        service.create_profile(_input())

    assert service.list_profiles() == []
