"""Application service coordinating login, storage, and iCloud calls."""

from __future__ import annotations

import warnings
from collections.abc import Callable
from typing import Protocol

from keyring.errors import KeyringError

from hme.icloud import HideMyEmailAlias
from hme.keychain import KeychainUnavailableError
from hme.session import Region, SessionState


class SessionStore(Protocol):
    def save(self, session: SessionState) -> None: ...

    def load(self) -> SessionState: ...

    def delete(self) -> None: ...


class SessionCapture(Protocol):
    def capture_session(
        self, region: Region, validate: Callable[[SessionState], SessionState | None]
    ) -> SessionState: ...


class HideMyEmailClient(Protocol):
    def validate_session(self) -> None: ...

    def list_aliases(self) -> list[HideMyEmailAlias]: ...

    def create_alias(self, label: str, note: str) -> HideMyEmailAlias: ...

    def close(self) -> None: ...

    def export_session(self) -> SessionState: ...


def _warn_session(message: str) -> None:
    warnings.warn(message, stacklevel=2)


class HideMyEmailService:
    """Keep side effects ordered and independently testable."""

    def __init__(
        self,
        store: SessionStore,
        login: SessionCapture,
        client_factory: Callable[[SessionState], HideMyEmailClient],
        session_warning: Callable[[str], None] = _warn_session,
    ) -> None:
        self._store = store
        self._login = login
        self._client_factory = client_factory
        self._session_warning = session_warning

    def login(self, region: Region) -> None:
        session = self._login.capture_session(region, self._validate_login)
        self._store.save(session)

    def _validate_login(self, session: SessionState) -> SessionState:
        client = self._client_factory(session)
        try:
            client.validate_session()
            client.list_aliases()
            return client.export_session()
        finally:
            client.close()

    def check_session(self) -> None:
        self.list_aliases()

    def _persist(self, client: HideMyEmailClient) -> None:
        try:
            self._store.save(client.export_session())
        except (KeyringError, KeychainUnavailableError):
            self._session_warning(
                "The iCloud operation succeeded, but refreshed cookies could not be saved. "
                "Do not repeat a create operation; you may need to run 'hme login' later."
            )

    def list_aliases(self, active: bool | None = None) -> list[HideMyEmailAlias]:
        client = self._client()
        try:
            aliases = client.list_aliases()
            self._persist(client)
        finally:
            client.close()
        if active is None:
            return aliases
        return [alias for alias in aliases if alias.active is active]

    def create_alias(self, label: str, note: str) -> HideMyEmailAlias:
        client = self._client()
        try:
            alias = client.create_alias(label, note)
            self._persist(client)
            return alias
        finally:
            client.close()

    def logout(self) -> None:
        self._store.delete()

    def _client(self) -> HideMyEmailClient:
        session = self._store.load()
        client = self._client_factory(session)
        try:
            client.validate_session()
        except Exception:
            client.close()
            raise
        return client
