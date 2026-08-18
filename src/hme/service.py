"""Application service coordinating login, storage, and iCloud calls."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from hme.icloud import HideMyEmailAlias
from hme.session import Region, SessionState


class SessionStore(Protocol):
    def save(self, session: SessionState) -> None: ...

    def load(self) -> SessionState: ...

    def delete(self) -> None: ...


class SessionCapture(Protocol):
    def capture_session(self, region: Region) -> SessionState: ...


class HideMyEmailClient(Protocol):
    def validate_session(self) -> None: ...

    def list_aliases(self) -> list[HideMyEmailAlias]: ...

    def create_alias(self, label: str, note: str) -> HideMyEmailAlias: ...

    def close(self) -> None: ...


class HideMyEmailService:
    """Keep side effects ordered and independently testable."""

    def __init__(
        self,
        store: SessionStore,
        login: SessionCapture,
        client_factory: Callable[[SessionState], HideMyEmailClient],
    ) -> None:
        self._store = store
        self._login = login
        self._client_factory = client_factory

    def login(self, region: Region) -> None:
        session = self._login.capture_session(region)
        client = self._client_factory(session)
        try:
            client.validate_session()
        finally:
            client.close()
        self._store.save(session)

    def list_aliases(self, active: bool | None = None) -> list[HideMyEmailAlias]:
        client = self._client()
        try:
            aliases = client.list_aliases()
        finally:
            client.close()
        if active is None:
            return aliases
        return [alias for alias in aliases if alias.active is active]

    def create_alias(self, label: str, note: str) -> HideMyEmailAlias:
        client = self._client()
        try:
            return client.create_alias(label, note)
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
