from hme.service import HideMyEmailService
from hme.session import SessionState


class FakeStore:
    def __init__(self) -> None:
        self.saved: list[SessionState] = []

    def save(self, session: SessionState) -> None:
        self.saved.append(session)


class FakeLogin:
    def capture_session(self, region: str) -> SessionState:
        assert region == "global"
        return SessionState(region="global", storage_state={"cookies": [], "origins": []})


class FakeICloudClient:
    def __init__(self) -> None:
        self.validated = False
        self.closed = False

    def validate_session(self) -> None:
        self.validated = True

    def close(self) -> None:
        self.closed = True


def test_login_validates_session_before_saving_it() -> None:
    store = FakeStore()
    client = FakeICloudClient()
    service = HideMyEmailService(store=store, login=FakeLogin(), client_factory=lambda _: client)

    service.login("global")

    assert client.validated is True
    assert client.closed is True
    assert len(store.saved) == 1
