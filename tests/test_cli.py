import json
import re
from dataclasses import dataclass, field

import typer.rich_utils
from keyring.errors import KeyringError
from typer.testing import CliRunner

from hme.cli import Dependencies, _table_cell, app
from hme.icloud import (
    HideMyEmailAlias,
    ICloudAuthenticationError,
    ICloudNetworkError,
    ICloudProtocolError,
)
from hme.keychain import KeychainUnavailableError
from hme.login import BrowserLoginError


@dataclass
class FakeService:
    created: list[tuple[str, str]] = field(default_factory=list)
    list_filters: list[bool | None] = field(default_factory=list)
    login_regions: list[str] = field(default_factory=list)
    logged_out: bool = False

    def check_session(self) -> None:
        pass

    def login(self, region: str) -> None:
        self.login_regions.append(region)

    def logout(self) -> None:
        self.logged_out = True

    def create_alias(self, label: str, note: str) -> HideMyEmailAlias:
        self.created.append((label, note))
        return HideMyEmailAlias(
            anonymous_id="alias-1",
            email="violet@example.icloud.com",
            active=True,
            label=label,
            note=note,
            forward_to_email="me@example.com",
            created_at=1000,
        )

    def list_aliases(self, active: bool | None = None) -> list[HideMyEmailAlias]:
        self.list_filters.append(active)
        return [
            HideMyEmailAlias(
                anonymous_id="alias-1",
                email="violet@example.icloud.com",
                active=True,
                label="Example",
                note="signup",
                forward_to_email="me@example.com",
                created_at=1000,
            )
        ]


def test_create_prints_only_the_new_address_by_default() -> None:
    service = FakeService()
    result = CliRunner().invoke(
        app, ["create", "--label", "Example"], obj=Dependencies(service=service)
    )

    assert result.exit_code == 0
    assert result.stdout == "violet@example.icloud.com\n"
    assert service.created == [("Example", "")]


def test_create_can_emit_json_and_copy_only_when_requested() -> None:
    service = FakeService()
    copied: list[str] = []
    result = CliRunner().invoke(
        app,
        ["create", "--label", "Example", "--note", "signup", "--json", "--copy"],
        obj=Dependencies(service=service, copy_to_clipboard=copied.append),
    )

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "active": True,
        "created_at": 1000,
        "email": "violet@example.icloud.com",
        "forward_to_email": "me@example.com",
        "id": "alias-1",
        "label": "Example",
        "note": "signup",
    }
    assert copied == ["violet@example.icloud.com"]


def test_list_emits_json_and_passes_active_filter() -> None:
    service = FakeService()
    result = CliRunner().invoke(
        app, ["list", "--active", "--json"], obj=Dependencies(service=service)
    )

    assert result.exit_code == 0
    assert json.loads(result.stdout) == [
        {
            "active": True,
            "created_at": 1000,
            "email": "violet@example.icloud.com",
            "forward_to_email": "me@example.com",
            "id": "alias-1",
            "label": "Example",
            "note": "signup",
        }
    ]
    assert service.list_filters == [True]


def test_list_uses_aligned_borderless_columns() -> None:
    result = CliRunner().invoke(app, ["list"], obj=Dependencies(service=FakeService()))

    assert result.exit_code == 0
    header, row = result.stdout.splitlines()
    assert "\t" not in result.stdout
    assert header.index("STATUS") == row.index("active")
    assert header.index("LABEL") == row.index("Example")
    assert header.index("NOTE") == row.index("signup")


def test_list_pretty_uses_a_bordered_table() -> None:
    result = CliRunner().invoke(app, ["list", "--pretty"], obj=Dependencies(service=FakeService()))

    assert result.exit_code == 0
    assert "╭" in result.stdout
    assert "EMAIL" in result.stdout
    assert "violet@example.icloud.com" in result.stdout


def test_list_rejects_pretty_json_combination_with_styled_terminal(monkeypatch) -> None:
    monkeypatch.setattr(typer.rich_utils, "FORCE_TERMINAL", True)
    monkeypatch.setattr(typer.rich_utils, "COLOR_SYSTEM", "standard")
    result = CliRunner().invoke(
        app, ["list", "--pretty", "--json"], obj=Dependencies(service=FakeService())
    )

    assert result.exit_code == 2
    assert "Choose only one of --json or --pretty." in re.sub(
        r"\x1b\[[0-?]*[ -/]*[@-~]", "", result.output
    )


def test_list_truncates_long_labels_and_notes() -> None:
    label = "A label that is definitely too long"
    note = "A note that is definitely too long to fit in a compact table"

    class LongTextService(FakeService):
        def list_aliases(self, active: bool | None = None) -> list[HideMyEmailAlias]:
            return [
                HideMyEmailAlias(
                    anonymous_id="alias-1",
                    email="violet@example.icloud.com",
                    active=True,
                    label=label,
                    note=note,
                    forward_to_email="me@example.com",
                    created_at=1000,
                )
            ]

    result = CliRunner().invoke(app, ["list"], obj=Dependencies(service=LongTextService()))

    assert result.exit_code == 0
    assert label not in result.stdout
    assert note not in result.stdout
    assert result.stdout.count("…") == 2


def test_login_and_logout_delegate_to_the_service() -> None:
    service = FakeService()
    runner = CliRunner()

    login_result = runner.invoke(
        app, ["login", "--region", "china"], obj=Dependencies(service=service)
    )
    logout_result = runner.invoke(app, ["logout"], obj=Dependencies(service=service))

    assert login_result.exit_code == 0
    assert login_result.stdout == "Login complete.\n"
    assert logout_result.exit_code == 0
    assert logout_result.stdout == "Local session removed.\n"
    assert service.login_regions == ["china"]
    assert service.logged_out is True


def test_doctor_reports_missing_browser_and_session() -> None:
    result = CliRunner().invoke(
        app,
        ["doctor"],
        obj=Dependencies(
            service=FakeService(), login_ready=lambda: False, session_available=lambda: False
        ),
    )

    assert result.exit_code == 0
    assert result.stdout == "Native login: missing\nKeychain session: missing\n"


def test_doctor_redacts_unavailable_local_services() -> None:
    def keychain_error() -> bool:
        raise KeyringError("private platform error")

    result = CliRunner().invoke(
        app,
        ["doctor"],
        obj=Dependencies(
            service=FakeService(), login_ready=lambda: False, session_available=keychain_error
        ),
    )

    assert result.exit_code == 0
    assert result.stdout == "Native login: missing\nKeychain session: unavailable\n"
    assert "private platform error" not in result.output


def test_cli_no_longer_offers_a_browser_download() -> None:
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "install-browser" not in result.stdout


def test_create_reports_reauthentication_without_a_traceback() -> None:
    class RejectedService(FakeService):
        def create_alias(self, label: str, note: str) -> HideMyEmailAlias:
            raise ICloudAuthenticationError("Saved session was rejected. Run 'hme login'.")

    result = CliRunner().invoke(
        app, ["create", "--label", "Example"], obj=Dependencies(service=RejectedService())
    )

    assert result.exit_code == 4
    assert result.stderr == "Error: Saved session was rejected. Run 'hme login'.\n"


def test_create_redacts_an_unavailable_keychain() -> None:
    class UnavailableKeychainService(FakeService):
        def create_alias(self, label: str, note: str) -> HideMyEmailAlias:
            raise KeychainUnavailableError("platform-specific private detail")

    result = CliRunner().invoke(
        app,
        ["create", "--label", "Example"],
        obj=Dependencies(service=UnavailableKeychainService()),
    )

    assert result.exit_code == 2
    assert result.stderr == "Error: macOS Keychain is unavailable. Run 'hme doctor'.\n"


def test_login_redacts_a_browser_startup_failure() -> None:
    class BrokenBrowserService(FakeService):
        def login(self, region: str) -> None:
            raise BrowserLoginError("private browser detail")

    result = CliRunner().invoke(app, ["login"], obj=Dependencies(service=BrokenBrowserService()))

    assert result.exit_code == 2
    assert result.stderr.endswith(
        "Error: Browser login could not start. Run 'hme doctor' and try again.\n"
    )
    assert "private browser detail" not in result.output


def test_table_cells_remove_terminal_control_characters() -> None:
    assert _table_cell("Label\twith\ncontrols\r\x1b") == "Label with controls  "


def test_search_matches_email_label_and_note_and_handles_no_matches() -> None:
    for query in ("VIOLET", "EXAMPLE", "SIGNUP", "absent"):
        result = CliRunner().invoke(
            app,
            ["list", "--search", query, "--json", "--active"],
            obj=Dependencies(service=FakeService()),
        )
        assert result.exit_code == 0
        assert len(json.loads(result.stdout)) == (0 if query == "absent" else 1)


def test_online_doctor_reports_live_access() -> None:
    result = CliRunner().invoke(
        app,
        ["doctor", "--online"],
        obj=Dependencies(
            service=FakeService(),
            login_ready=lambda: True,
            session_available=lambda: True,
        ),
    )
    assert result.exit_code == 0
    assert "iCloud Hide My Email: ready" in result.stdout


def test_online_doctor_reports_rejected_session_with_auth_exit_code() -> None:
    class ExpiredService(FakeService):
        def check_session(self) -> None:
            raise ICloudAuthenticationError("Saved session was rejected. Run 'hme login'.")

    result = CliRunner().invoke(
        app,
        ["doctor", "--online"],
        obj=Dependencies(
            service=ExpiredService(),
            login_ready=lambda: True,
            session_available=lambda: True,
        ),
    )
    assert result.exit_code == 4
    assert "hme login" in result.stderr


def test_online_doctor_distinguishes_network_and_service_failures() -> None:
    for error, code in (
        (ICloudNetworkError("Could not contact iCloud."), 3),
        (ICloudProtocolError("Hide My Email service is unavailable."), 1),
    ):

        class FailedService(FakeService):
            def check_session(self) -> None:
                raise error

        result = CliRunner().invoke(
            app,
            ["doctor", "--online"],
            obj=Dependencies(
                service=FailedService(),
                login_ready=lambda: True,
                session_available=lambda: True,
            ),
        )
        assert result.exit_code == code
        assert str(error) in result.stderr
        assert "iCloud Hide My Email: ready" not in result.stdout


def test_local_doctor_does_not_contact_icloud() -> None:
    class OfflineService(FakeService):
        def check_session(self) -> None:
            raise AssertionError("Unexpected network call")

    result = CliRunner().invoke(
        app,
        ["doctor"],
        obj=Dependencies(
            service=OfflineService(),
            login_ready=lambda: True,
            session_available=lambda: True,
        ),
    )
    assert result.exit_code == 0
