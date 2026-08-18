"""The ``hme`` command-line interface."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar, cast

import keyring
import typer
from keyring.errors import KeyringError
from rich import box
from rich.console import Console
from rich.table import Table

from hme.icloud import (
    HideMyEmailAlias,
    ICloudAuthenticationError,
    ICloudClient,
    ICloudError,
    ICloudNetworkError,
    IndeterminateCreateError,
)
from hme.keychain import KeychainUnavailableError, KeyringSessionStore, SessionNotFoundError
from hme.login import BrowserLoginError, PlaywrightLogin
from hme.service import HideMyEmailService
from hme.session import Region, SessionState
from hme.transport import http_client_for_session

app = typer.Typer(no_args_is_help=True, add_completion=False)
Result = TypeVar("Result")


@dataclass
class Dependencies:
    """Runtime dependencies, replaceable by CLI tests."""

    service: HideMyEmailService
    copy_to_clipboard: Callable[[str], None] | None = None
    browser_ready: Callable[[], bool] | None = None
    session_available: Callable[[], bool] | None = None
    install_browser: Callable[[], None] | None = None


@app.callback()
def root() -> None:
    """Create and inspect iCloud Hide My Email aliases."""


def _client_for_session(session: SessionState) -> ICloudClient:
    return ICloudClient(http_client_for_session(session), session.region)


def default_dependencies() -> Dependencies:
    return Dependencies(
        service=HideMyEmailService(
            store=KeyringSessionStore(keyring, require_macos=True),
            login=PlaywrightLogin(),
            client_factory=_client_for_session,
        ),
        copy_to_clipboard=_copy_to_clipboard,
        browser_ready=_browser_ready,
        session_available=_session_available,
        install_browser=_install_browser,
    )


def _dependencies(ctx: typer.Context) -> Dependencies:
    if isinstance(ctx.obj, Dependencies):
        return ctx.obj
    return default_dependencies()


def _copy_to_clipboard(value: str) -> None:
    subprocess.run(["pbcopy"], input=value, text=True, check=True)


def _browser_ready(browser_root: Path | None = None) -> bool:
    """Check Playwright's macOS cache without starting its driver process."""
    root = browser_root or Path(
        os.environ.get("PLAYWRIGHT_BROWSERS_PATH", Path.home() / "Library/Caches/ms-playwright")
    )
    return any(root.glob("chromium-*/**/Chromium.app/Contents/MacOS/Chromium"))


def _session_available() -> bool:
    try:
        KeyringSessionStore(keyring, require_macos=True).load()
    except (SessionNotFoundError, ValueError):
        return False
    return True


def _install_browser() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "playwright", "install", "chromium"], check=False
    )
    if completed.returncode != 0:
        raise RuntimeError("Playwright could not install Chromium.")


def _check_status(check: Callable[[], bool]) -> str:
    try:
        return "ready" if check() else "missing"
    except Exception:
        return "unavailable"


def _alias_payload(alias: HideMyEmailAlias) -> dict[str, str | bool | int]:
    return {
        "id": alias.anonymous_id,
        "email": alias.email,
        "active": alias.active,
        "label": alias.label,
        "note": alias.note,
        "forward_to_email": alias.forward_to_email,
        "created_at": alias.created_at,
    }


def _table_cell(value: str) -> str:
    return "".join(
        " " if ord(character) < 32 or ord(character) == 127 else character
        for character in value
    )


def _truncate_cell(value: str, width: int) -> str:
    cell = _table_cell(value)
    return cell if len(cell) <= width else f"{cell[: width - 1]}…"


def _alias_table(aliases: list[HideMyEmailAlias]) -> str:
    email_width = max([len("EMAIL"), *(len(alias.email) for alias in aliases)])
    status_width = len("STATUS")
    label_width = 20
    note_width = 30
    lines = [
        f"{'EMAIL':<{email_width}}  {'STATUS':<{status_width}}  {'LABEL':<{label_width}}  NOTE"
    ]
    for alias in aliases:
        status = "active" if alias.active else "inactive"
        lines.append(
            f"{alias.email:<{email_width}}  {status:<{status_width}}  "
            f"{_truncate_cell(alias.label, label_width):<{label_width}}  "
            f"{_truncate_cell(alias.note, note_width)}"
        )
    return "\n".join(lines)


def _pretty_alias_table(aliases: list[HideMyEmailAlias]) -> Table:
    table = Table(box=box.ROUNDED, header_style="bold")
    table.add_column("EMAIL", no_wrap=True)
    table.add_column("STATUS", justify="center")
    table.add_column("LABEL", overflow="ellipsis")
    table.add_column("NOTE", overflow="ellipsis")
    for alias in aliases:
        status = "[green]active[/]" if alias.active else "[dim yellow]inactive[/]"
        table.add_row(alias.email, status, _table_cell(alias.label), _table_cell(alias.note))
    return table


def _run(action: Callable[[], Result]) -> Result:
    try:
        return action()
    except (KeychainUnavailableError, KeyringError):
        _fail("macOS Keychain is unavailable. Run 'hme doctor'.", exit_code=2)
    except BrowserLoginError:
        _fail("Browser login could not start. Run 'hme doctor' and try again.", exit_code=2)
    except ValueError:
        _fail("Saved session is invalid. Run 'hme login'.", exit_code=4)
    except (ICloudAuthenticationError, SessionNotFoundError) as error:
        _fail(str(error), exit_code=4)
    except ICloudNetworkError as error:
        _fail(str(error), exit_code=3)
    except IndeterminateCreateError as error:
        _fail(str(error), exit_code=5)
    except ICloudError as error:
        _fail(str(error), exit_code=1)
    raise AssertionError("unreachable")


def _fail(message: str, exit_code: int) -> None:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(exit_code)


@app.command()
def create(
    ctx: typer.Context,
    label: str | None = typer.Option(None, "--label", help="Label shown in iCloud."),
    note: str = typer.Option("", "--note", help="Optional note shown in iCloud."),
    json_output: bool = typer.Option(False, "--json", help="Print the complete alias as JSON."),
    copy: bool = typer.Option(False, "--copy", help="Copy the new alias to the clipboard."),
) -> None:
    """Generate and reserve one Hide My Email alias."""
    dependencies = _run(lambda: _dependencies(ctx))
    selected_label = label if label is not None else typer.prompt("Label")
    if not selected_label.strip():
        raise typer.BadParameter("Label must not be blank.", param_hint="--label")

    alias: HideMyEmailAlias = _run(lambda: dependencies.service.create_alias(selected_label, note))
    if copy:
        if dependencies.copy_to_clipboard is None:
            raise typer.BadParameter("Clipboard support is unavailable.", param_hint="--copy")
        dependencies.copy_to_clipboard(alias.email)
    typer.echo(json.dumps(_alias_payload(alias), sort_keys=True) if json_output else alias.email)


@app.command("list")
def list_aliases(
    ctx: typer.Context,
    active: bool = typer.Option(False, "--active", help="Show active aliases only."),
    inactive: bool = typer.Option(False, "--inactive", help="Show inactive aliases only."),
    json_output: bool = typer.Option(False, "--json", help="Print aliases as JSON."),
    pretty: bool = typer.Option(False, "--pretty", help="Show aliases in a bordered table."),
) -> None:
    """List aliases saved in iCloud."""
    if active and inactive:
        raise typer.BadParameter("Choose only one of --active or --inactive.")
    if json_output and pretty:
        raise typer.BadParameter("Choose only one of --json or --pretty.")
    selected_active: bool | None = True if active else False if inactive else None
    aliases = _run(lambda: _dependencies(ctx).service.list_aliases(selected_active))
    if json_output:
        typer.echo(json.dumps([_alias_payload(alias) for alias in aliases], sort_keys=True))
        return
    if pretty:
        Console().print(_pretty_alias_table(aliases))
        return

    typer.echo(_alias_table(aliases))


@app.command()
def login(
    ctx: typer.Context,
    region: str = typer.Option("global", "--region", help="iCloud region: global or china."),
) -> None:
    """Open a dedicated browser for Apple sign-in and two-factor authentication."""
    if region not in ("global", "china"):
        raise typer.BadParameter("Region must be 'global' or 'china'.", param_hint="--region")
    _run(lambda: _dependencies(ctx).service.login(cast(Region, region)))
    typer.echo("Login complete.")


@app.command()
def logout(ctx: typer.Context) -> None:
    """Remove this tool's local Keychain session."""
    _run(lambda: _dependencies(ctx).service.logout())
    typer.echo("Local session removed.")


@app.command("doctor")
def doctor(ctx: typer.Context) -> None:
    """Check the local browser and Keychain prerequisites."""
    dependencies = _dependencies(ctx)
    browser_status = _check_status(dependencies.browser_ready or _browser_ready)
    session_status = _check_status(dependencies.session_available or _session_available)
    typer.echo(f"Browser: {browser_status}")
    typer.echo(f"Keychain session: {'available' if session_status == 'ready' else session_status}")


@app.command("install-browser")
def install_browser(
    ctx: typer.Context,
    yes: bool = typer.Option(False, "--yes", help="Install without an interactive confirmation."),
) -> None:
    """Download the dedicated Playwright Chromium browser."""
    if not yes and not typer.confirm("Download the dedicated Chromium browser?"):
        raise typer.Abort()
    installer = _dependencies(ctx).install_browser or _install_browser
    try:
        installer()
    except (OSError, RuntimeError, subprocess.SubprocessError):
        _fail("Browser download failed. Run 'hme doctor' and try again.", exit_code=2)
    typer.echo("Browser installed.")
