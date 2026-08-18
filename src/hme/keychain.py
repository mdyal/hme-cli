"""macOS Keychain-backed storage for iCloud session state."""

from __future__ import annotations

import platform
from typing import Protocol, cast

from keyring.errors import KeyringError, PasswordDeleteError

from hme.session import SessionState

KEYCHAIN_SERVICE = "hide-my-email-cli"
KEYCHAIN_ACCOUNT = "session"


class PasswordKeyring(Protocol):
    def get_password(self, service_name: str, username: str) -> str | None: ...

    def set_password(self, service_name: str, username: str, password: str) -> None: ...

    def delete_password(self, service_name: str, username: str) -> None: ...


class KeyringModule(PasswordKeyring, Protocol):
    def get_keyring(self) -> object: ...


class KeychainUnavailableError(Exception):
    """The session cannot be safely stored in the macOS Keychain."""


class SessionNotFoundError(Exception):
    """Raised when no saved iCloud session is available."""


def macos_keyring(
    keyring: KeyringModule, platform_name: str | None = None
) -> PasswordKeyring:
    """Return the keyring only when it resolves to the native macOS backend."""
    if (platform_name or platform.system()) != "Darwin":
        raise KeychainUnavailableError("The macOS Keychain backend is unavailable.")
    try:
        backend = keyring.get_keyring()
    except KeyringError as error:
        raise KeychainUnavailableError("The macOS Keychain backend is unavailable.") from error
    if backend.__class__.__module__ != "keyring.backends.macOS":
        raise KeychainUnavailableError("The macOS Keychain backend is unavailable.")
    return keyring


class KeyringSessionStore:
    """Persist only serialized browser session state in the user Keychain."""

    def __init__(self, keyring: PasswordKeyring, require_macos: bool = False) -> None:
        self._keyring = keyring
        self._require_macos = require_macos

    def save(self, session: SessionState) -> None:
        self._backend().set_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT, session.to_json())

    def load(self) -> SessionState:
        payload = self._backend().get_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT)
        if payload is None:
            raise SessionNotFoundError("No saved iCloud session. Run 'hme login'.")
        return SessionState.from_json(payload)

    def delete(self) -> None:
        try:
            self._backend().delete_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT)
        except PasswordDeleteError:
            pass

    def _backend(self) -> PasswordKeyring:
        if not self._require_macos:
            return self._keyring
        return macos_keyring(cast(KeyringModule, self._keyring))
