from hme.service import HideMyEmailService
from hme.session import SessionState


class FakeStore:
    def __init__(self) -> None:
        self.saved: list[SessionState] = []

    def save(self, session: SessionState) -> None:
        self.saved.append(session)


class FakeLogin:
    def capture_session(self, region: str, validate) -> SessionState:
        assert region == "global"
        session = SessionState(region="global", storage_state={"cookies": []})
        validate(session)
        return session


class FakeICloudClient:
    def __init__(self) -> None:
        self.validated = False
        self.closed = False

    def validate_session(self) -> None:
        self.validated = True

    def close(self) -> None:
        self.closed = True

    def list_aliases(self):
        return []

    def export_session(self):
        return SessionState(region="global", storage_state={"cookies": []})


def test_live_check_persists_rotated_session() -> None:
    import httpx

    from hme.icloud import ICloudClient

    class Store(FakeStore):
        def load(self):
            return SessionState(region="global", storage_state={"cookies": []})

    def respond(request):
        if request.url.path.endswith("/validate"):
            return httpx.Response(
                200,
                json={"webservices": {"premiummailsettings": {"url": "https://hme.icloud.com"}}},
                headers={"set-cookie": "auth=new; Domain=.icloud.com; Path=/; Secure"},
            )
        return httpx.Response(200, json={"success": True, "result": {"hmeEmails": []}})

    store = Store()
    service = HideMyEmailService(
        store,
        FakeLogin(),
        lambda session: ICloudClient(
            httpx.Client(transport=httpx.MockTransport(respond)), "global"
        ),
    )
    service.check_session()
    assert store.saved[0].storage_state["cookies"][0]["value"] == "new"


def test_login_validates_session_before_saving_it() -> None:
    store = FakeStore()
    client = FakeICloudClient()
    service = HideMyEmailService(store=store, login=FakeLogin(), client_factory=lambda _: client)

    service.login("global")

    assert client.validated is True
    assert client.closed is True
    assert len(store.saved) == 1


def test_create_returns_address_when_refreshed_session_cannot_be_saved() -> None:
    from keyring.errors import KeyringError

    from hme.icloud import HideMyEmailAlias

    class FailingStore(FakeStore):
        def load(self):
            return SessionState("global", {"cookies": []})

        def save(self, session):
            raise KeyringError("private keychain detail")

    class Client(FakeICloudClient):
        def create_alias(self, label, note):
            return HideMyEmailAlias("id", "new@icloud.com", True, label, note, "me", 0)

    client = Client()
    messages = []
    service = HideMyEmailService(FailingStore(), FakeLogin(), lambda _: client, messages.append)
    alias = service.create_alias("Example", "")
    assert alias.email == "new@icloud.com"
    assert client.closed
    assert len(messages) == 1
    assert "private keychain detail" not in messages[0]


def test_failed_login_never_overwrites_saved_session() -> None:
    import pytest

    from hme.icloud import ICloudAuthenticationError

    class RejectedClient(FakeICloudClient):
        def validate_session(self):
            raise ICloudAuthenticationError("rejected")

    store = FakeStore()
    client = RejectedClient()
    service = HideMyEmailService(store, FakeLogin(), lambda _: client)
    with pytest.raises(ICloudAuthenticationError):
        service.login("global")
    assert store.saved == []
    assert client.closed
