import pytest
from keyring.errors import PasswordDeleteError

from hme.keychain import KeychainUnavailableError, KeyringSessionStore, macos_keyring
from hme.session import SessionState


class FakeKeyring:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.values.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.values[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        del self.values[(service_name, username)]


def test_keyring_store_round_trips_a_session() -> None:
    store = KeyringSessionStore(FakeKeyring())
    session = SessionState(region="global", storage_state={"cookies": [], "origins": []})

    store.save(session)

    assert store.load() == session


def test_keyring_store_delete_is_safe_when_no_session_exists() -> None:
    class EmptyKeyring(FakeKeyring):
        def delete_password(self, service_name: str, username: str) -> None:
            raise PasswordDeleteError("missing")

    KeyringSessionStore(EmptyKeyring()).delete()


def test_macos_keyring_rejects_a_non_macos_backend() -> None:
    class GenericBackend:
        pass

    class GenericKeyring(FakeKeyring):
        def get_keyring(self) -> GenericBackend:
            return GenericBackend()

    with pytest.raises(KeychainUnavailableError, match="macOS Keychain"):
        macos_keyring(GenericKeyring(), platform_name="Darwin")
