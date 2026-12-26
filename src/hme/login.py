"""Native WebKit sign-in with private, in-memory cookie transport."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from time import monotonic
from typing import cast

from hme.icloud import ICloudAuthenticationError, ICloudNetworkError
from hme.session import JSONValue, Region, SessionState
from hme.transport import icloud_domain

_MAX_MESSAGE = 1_048_576


class BrowserLoginError(Exception):
    """The dedicated login window could not start or capture a session."""


class BrowserLoginTimeout(BrowserLoginError):
    """Sign-in did not finish before the deadline."""


class BrowserLoginCancelled(BrowserLoginError):
    """The user closed the sign-in window."""


def native_helper_path() -> Path:
    return Path(__file__).with_name("native") / "hme-login"


def native_login_ready() -> bool:
    path = native_helper_path()
    return sys.platform == "darwin" and path.is_file() and os.access(path, os.X_OK)


def _event(line: str) -> dict[str, JSONValue]:
    try:
        value = json.loads(line)
    except (ValueError, RecursionError):
        raise BrowserLoginError("Invalid response from the native login helper.") from None
    if not isinstance(value, dict) or not isinstance(value.get("event"), str):
        raise BrowserLoginError("Invalid response from the native login helper.")
    return cast(dict[str, JSONValue], value)


def _check_event(event: dict[str, JSONValue]) -> None:
    kind = event["event"]
    if kind == "cancelled":
        raise BrowserLoginCancelled("Browser login cancelled.")
    if kind == "timeout":
        raise BrowserLoginTimeout(
            "Browser login timed out. Run the command from Terminal to retry."
        )
    if kind not in {"cookies", "window_ready", "verified"}:
        raise BrowserLoginError("The native login window failed. Run the command from Terminal.")


class NativeLogin:
    """Validate cookies from an isolated WebKit window before saving anything."""

    def __init__(self, command: Sequence[str] | None = None, timeout: float = 300) -> None:
        self._command = list(command) if command is not None else None
        self._timeout = timeout

    def capture_session(
        self, region: Region, validate: Callable[[SessionState], SessionState | None]
    ) -> SessionState:
        command = self._command
        if command is None:
            if not native_login_ready():
                raise BrowserLoginError("Native login helper is unavailable. Reinstall hme-cli.")
            command = [str(native_helper_path())]
        if region == "china":
            command = [*command, "--china"]
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
            )
        except OSError:
            raise BrowserLoginError("Could not start the native login helper.") from None
        assert process.stdout is not None and process.stdin is not None
        output = process.stdout
        events: queue.Queue[str | None] = queue.Queue()

        def read_events() -> None:
            try:
                while line := output.readline(_MAX_MESSAGE + 1):
                    if len(line) > _MAX_MESSAGE:
                        events.put("{}")
                        return
                    events.put(line)
            except (OSError, ValueError):
                events.put("{}")
            finally:
                events.put(None)

        reader = threading.Thread(target=read_events, daemon=True)
        reader.start()
        deadline = monotonic() + self._timeout
        candidate: SessionState | None = None
        next_attempt = 0.0

        def check_deadline() -> None:
            if monotonic() >= deadline:
                raise BrowserLoginTimeout(
                    "Browser login timed out. Run the command from Terminal to retry."
                )

        try:
            while True:
                check_deadline()
                try:
                    line = events.get(timeout=min(0.1, max(0, deadline - monotonic())))
                except queue.Empty:
                    line = ""
                if line is None:
                    raise BrowserLoginCancelled("Browser login cancelled.")
                if line:
                    event = _event(line)
                    _check_event(event)
                    if event["event"] == "cookies":
                        raw = event.get("cookies")
                        if not isinstance(raw, list) or any(
                            not isinstance(cookie, dict)
                            or not isinstance(cookie.get("domain"), str)
                            or not isinstance(cookie.get("name"), str)
                            or not isinstance(cookie.get("value"), str)
                            for cookie in raw
                        ):
                            raise BrowserLoginError("Invalid cookies from the native login helper.")
                        cookies: list[JSONValue] = [
                            cookie
                            for cookie in raw
                            if isinstance(cookie, dict)
                            and icloud_domain(str(cookie["domain"]), region)
                        ]
                        if cookies:
                            candidate = SessionState(region, {"cookies": cookies})
                if candidate is None or monotonic() < next_attempt:
                    continue
                try:
                    refreshed = validate(candidate)
                except (ICloudAuthenticationError, ICloudNetworkError):
                    next_attempt = monotonic() + 1.5
                    continue
                check_deadline()
                # A close event may precede process exit while validation is in flight.
                while True:
                    try:
                        pending = events.get_nowait()
                    except queue.Empty:
                        break
                    if pending is None:
                        raise BrowserLoginCancelled("Browser login cancelled.")
                    _check_event(_event(pending))
                try:
                    process.stdin.write("success\n")
                    process.stdin.flush()
                except (OSError, ValueError):
                    raise BrowserLoginCancelled("Browser login cancelled.") from None
                # Let the native main thread resolve success versus a simultaneous close.
                # Returning before its acknowledgement could save a cancelled login.
                while True:
                    check_deadline()
                    try:
                        acknowledgement = events.get(
                            timeout=min(0.1, max(0, deadline - monotonic()))
                        )
                    except queue.Empty:
                        continue
                    if acknowledgement is None:
                        raise BrowserLoginCancelled("Browser login cancelled.")
                    terminal = _event(acknowledgement)
                    _check_event(terminal)
                    if terminal["event"] == "verified":
                        check_deadline()
                        return refreshed or candidate
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            reader.join(timeout=1)
            process.stdout.close()
