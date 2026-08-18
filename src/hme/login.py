"""Visible browser-only iCloud session capture."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from hme.session import JSONValue, Region, SessionState


class BrowserPage(Protocol):
    def goto(self, url: str, wait_until: str) -> object: ...


class BrowserContext(Protocol):
    def new_page(self) -> BrowserPage: ...

    def storage_state(self) -> dict[str, JSONValue]: ...


class Browser(Protocol):
    def new_context(self) -> BrowserContext: ...

    def close(self) -> None: ...


class Chromium(Protocol):
    def launch(self, headless: bool) -> Browser: ...


class PlaywrightInstance(Protocol):
    chromium: Chromium


class PlaywrightManager(Protocol):
    def __enter__(self) -> PlaywrightInstance: ...

    def __exit__(self, *args: object) -> object: ...


class BrowserLoginError(Exception):
    """The dedicated login browser could not start or capture a session."""


def _default_playwright_factory() -> PlaywrightManager:
    return cast(PlaywrightManager, sync_playwright())


class PlaywrightLogin:
    """Open iCloud for user-controlled sign-in and capture only its cookies."""

    def __init__(
        self,
        playwright_factory: Callable[[], PlaywrightManager] = _default_playwright_factory,
        prompt: Callable[[str], object] = input,
    ) -> None:
        self._playwright_factory = playwright_factory
        self._prompt = prompt

    def capture_session(self, region: Region) -> SessionState:
        login_url = "https://www.icloud.com.cn/" if region == "china" else "https://www.icloud.com/"
        try:
            with self._playwright_factory() as playwright:
                browser = playwright.chromium.launch(headless=False)
                try:
                    context = browser.new_context()
                    context.new_page().goto(login_url, wait_until="domcontentloaded")
                    self._prompt(
                        "Complete Apple sign-in and two-factor authentication in the browser, "
                        "then press Enter. "
                    )
                    storage_state = context.storage_state()
                finally:
                    browser.close()
        except PlaywrightError as error:
            raise BrowserLoginError("Could not start the dedicated login browser.") from error

        return SessionState(region=region, storage_state=storage_state)
