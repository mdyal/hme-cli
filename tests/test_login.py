import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hme.icloud import ICloudAuthenticationError, ICloudNetworkError
from hme.login import BrowserLoginCancelled, BrowserLoginError, BrowserLoginTimeout, NativeLogin
from hme.session import SessionState

COOKIE = {"name": "auth", "value": "private-test-cookie", "domain": ".icloud.com", "path": "/"}
SUCCESS = 'input()\nprint(\'{"event": "verified"}\', flush=True)\n'


def helper(tmp_path: Path, script: str, timeout: float = 2) -> NativeLogin:
    path = tmp_path / "helper.py"
    path.write_text(script)
    return NativeLogin(command=[sys.executable, "-u", str(path)], timeout=timeout)


def cookie_event(cookies=None) -> str:
    event = json.dumps({"event": "cookies", "cookies": cookies or [COOKIE]})
    return f"print({event!r}, flush=True)\n"


def test_native_login_filters_region_and_returns_refreshed_session(tmp_path, capfd):
    cookies = [
        COOKIE,
        {**COOKIE, "domain": "idmsa.apple.com"},
        {**COOKIE, "domain": ".icloud.com.cn"},
    ]
    login = helper(tmp_path, cookie_event(cookies) + SUCCESS)
    refreshed = SessionState("global", {"cookies": []})

    def validate(session):
        assert session.storage_state == {"cookies": [COOKIE]}
        return refreshed

    assert login.capture_session("global", validate) is refreshed
    captured = capfd.readouterr()
    assert "private-test-cookie" not in captured.out + captured.err


def test_native_login_passes_china_to_helper_and_filters_cookies(tmp_path):
    china_cookie = {**COOKIE, "domain": ".icloud.com.cn"}
    script = 'import sys\nassert sys.argv[1:] == ["--china"]\n'
    login = helper(tmp_path, script + cookie_event([COOKIE, china_cookie]) + SUCCESS)
    session = login.capture_session("china", lambda session: session)
    assert session.storage_state == {"cookies": [china_cookie]}


def test_native_login_retries_unchanged_cookies_after_transient_failures(tmp_path):
    login = helper(tmp_path, cookie_event() + SUCCESS, timeout=5)
    attempts = []

    def validate(session):
        attempts.append(session)
        if len(attempts) == 1:
            raise ICloudAuthenticationError("not yet")
        if len(attempts) == 2:
            raise ICloudNetworkError("temporary network failure")
        return session

    assert login.capture_session("global", validate).region == "global"
    assert len(attempts) == 3


@pytest.mark.parametrize(
    "event,error",
    [
        ("cancelled", BrowserLoginCancelled),
        ("timeout", BrowserLoginTimeout),
        ("web_process_failed", BrowserLoginError),
    ],
)
def test_native_helper_failure_is_reported(tmp_path, event, error):
    message = json.dumps({"event": event})
    login = helper(tmp_path, f"print({message!r}, flush=True)\ninput()\n")
    with pytest.raises(error):
        login.capture_session("global", lambda session: session)


@pytest.mark.parametrize(
    "message",
    [
        "private-invalid-message",
        "[]",
        "x" * 1_048_577,
        json.dumps({"event": "cookies", "cookies": "private"}),
    ],
)
def test_malformed_helper_message_is_redacted(tmp_path, message, capfd):
    # Read from a file to keep oversized fixtures out of the command line.
    data = tmp_path / "message"
    data.write_text(message + "\n")
    login = helper(tmp_path, f"print(open({str(data)!r}).read(), flush=True)\ninput()\n")
    with pytest.raises(BrowserLoginError) as error:
        login.capture_session("global", lambda session: session)
    assert "private" not in str(error.value)
    assert "private" not in str(capfd.readouterr())


def test_window_closing_during_validation_prevents_success(tmp_path):
    login = helper(tmp_path, cookie_event() + "import time\ntime.sleep(0.05)\n")

    def validate(session):
        time.sleep(0.15)
        return session

    with pytest.raises(BrowserLoginCancelled):
        login.capture_session("global", validate)


def test_deadline_during_validation_prevents_success(tmp_path):
    login = helper(tmp_path, cookie_event() + "input()\n", timeout=0.1)

    def validate(session):
        time.sleep(0.15)
        return session

    with pytest.raises(BrowserLoginTimeout):
        login.capture_session("global", validate)


def test_silent_helper_times_out_and_is_reaped(tmp_path, monkeypatch):
    processes = []
    popen = subprocess.Popen

    def start(*args, **kwargs):
        process = popen(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr("hme.login.subprocess.Popen", start)
    login = helper(tmp_path, "import time\ntime.sleep(60)\n", timeout=0.05)
    with pytest.raises(BrowserLoginTimeout):
        login.capture_session("global", lambda session: session)
    assert processes[0].poll() is not None
    assert processes[0].stdout.closed
    assert processes[0].stdin.closed


def test_keyboard_interrupt_reaps_helper(tmp_path, monkeypatch):
    processes = []
    popen = subprocess.Popen

    def start(*args, **kwargs):
        process = popen(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr("hme.login.subprocess.Popen", start)
    login = helper(tmp_path, cookie_event() + "input()\n")

    def interrupt(session):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        login.capture_session("global", interrupt)
    assert processes[0].poll() is not None


def test_startup_failure_has_safe_error():
    login = NativeLogin(command=["/nonexistent/private-helper"])
    with pytest.raises(BrowserLoginError) as error:
        login.capture_session("global", lambda session: session)
    assert "/nonexistent" not in str(error.value)


def test_native_stderr_is_not_exposed(tmp_path, capfd):
    login = helper(tmp_path, 'import sys\nprint("private-platform-detail", file=sys.stderr)\n')
    with pytest.raises(BrowserLoginError):
        login.capture_session("global", lambda session: session)
    assert "private-platform-detail" not in str(capfd.readouterr())


def test_cancellation_after_success_request_prevents_saving(tmp_path):
    script = cookie_event() + 'input()\nprint(\'{"event": "cancelled"}\', flush=True)\n'
    login = helper(tmp_path, script)
    with pytest.raises(BrowserLoginCancelled):
        login.capture_session("global", lambda session: session)


def test_helper_exit_without_success_acknowledgement_is_not_success(tmp_path):
    login = helper(tmp_path, cookie_event() + "input()\n")
    with pytest.raises(BrowserLoginError):
        login.capture_session("global", lambda session: session)


def test_timeout_event_before_helper_exit_is_not_cancellation(tmp_path):
    login = helper(tmp_path, 'print(\'{"event": "timeout"}\', flush=True)\n')
    with pytest.raises(BrowserLoginTimeout):
        login.capture_session("global", lambda session: session)


def test_login_survives_initial_validation_421_and_saves_only_verified_session(tmp_path):
    import httpx

    from hme.icloud import ICloudClient
    from hme.service import HideMyEmailService

    class Store:
        def __init__(self):
            self.saved = []

        def save(self, session):
            self.saved.append(session)

    store = Store()
    validations = []

    def respond(request):
        assert store.saved == []
        if request.url.path.endswith("/validate"):
            validations.append(request)
            if len(validations) == 1:
                return httpx.Response(421)
            return httpx.Response(
                200,
                json={"webservices": {"premiummailsettings": {"url": "https://hme.icloud.com"}}},
                headers={"set-cookie": "auth=refreshed; Domain=.icloud.com; Path=/; Secure"},
            )
        assert request.url.path == "/v2/hme/list"
        return httpx.Response(200, json={"success": True, "result": {"hmeEmails": []}})

    login = helper(tmp_path, cookie_event() + SUCCESS, timeout=5)
    service = HideMyEmailService(
        store,
        login,
        lambda session: ICloudClient(
            httpx.Client(transport=httpx.MockTransport(respond)), "global"
        ),
    )
    service.login("global")
    assert len(validations) == 2
    assert len(store.saved) == 1
    assert store.saved[0].storage_state["cookies"][0]["value"] == "refreshed"
