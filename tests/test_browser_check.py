from pathlib import Path

from hme.cli import _browser_ready


def test_browser_check_finds_a_downloaded_playwright_chromium(tmp_path: Path) -> None:
    executable = (
        tmp_path
        / "chromium-1234"
        / "chrome-mac-arm64"
        / "Chromium.app"
        / "Contents"
        / "MacOS"
        / "Chromium"
    )
    executable.parent.mkdir(parents=True)
    executable.touch()

    assert _browser_ready(tmp_path) is True


def test_browser_check_reports_missing_when_no_chromium_is_downloaded(tmp_path: Path) -> None:
    assert _browser_ready(tmp_path) is False
