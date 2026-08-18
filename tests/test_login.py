from contextlib import AbstractContextManager

from hme.login import PlaywrightLogin


class FakePage:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def goto(self, url: str, wait_until: str) -> None:
        assert wait_until == "domcontentloaded"
        self.urls.append(url)


class FakeContext:
    def __init__(self) -> None:
        self.page = FakePage()

    def new_page(self) -> FakePage:
        return self.page

    def storage_state(self) -> dict[str, object]:
        return {"cookies": [], "origins": []}


class FakeBrowser:
    def __init__(self) -> None:
        self.context = FakeContext()
        self.closed = False

    def new_context(self) -> FakeContext:
        return self.context

    def close(self) -> None:
        self.closed = True


class FakeChromium:
    def __init__(self, browser: FakeBrowser) -> None:
        self.browser = browser
        self.headless_values: list[bool] = []

    def launch(self, headless: bool) -> FakeBrowser:
        self.headless_values.append(headless)
        return self.browser


class FakePlaywright:
    def __init__(self, chromium: FakeChromium) -> None:
        self.chromium = chromium


class FakePlaywrightManager(AbstractContextManager[FakePlaywright]):
    def __init__(self, playwright: FakePlaywright) -> None:
        self.playwright = playwright

    def __enter__(self) -> FakePlaywright:
        return self.playwright

    def __exit__(self, *args: object) -> None:
        return None


def test_login_uses_visible_browser_and_discards_it_after_capture() -> None:
    browser = FakeBrowser()
    chromium = FakeChromium(browser)
    prompts: list[str] = []
    login = PlaywrightLogin(
        playwright_factory=lambda: FakePlaywrightManager(FakePlaywright(chromium)),
        prompt=lambda message: prompts.append(message),
    )

    session = login.capture_session("global")

    assert chromium.headless_values == [False]
    assert browser.context.page.urls == ["https://www.icloud.com/"]
    assert prompts
    assert browser.closed is True
    assert session.region == "global"
