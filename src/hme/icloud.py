"""Small client for the iCloud Hide My Email web service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

import httpx

from hme.session import JSONValue, Region, SessionState
from hme.transport import session_for_http_client

GLOBAL_SETUP_URL = "https://setup.icloud.com/setup/ws/1"
CHINA_SETUP_URL = "https://setup.icloud.com.cn/setup/ws/1"


class ICloudError(Exception):
    """Base exception for redacted iCloud request failures."""


class ICloudAuthenticationError(ICloudError):
    """The saved browser session is missing, expired, or rejected."""


class ICloudProtocolError(ICloudError):
    """iCloud returned a response outside the supported protocol."""


class ICloudRejectedError(ICloudError):
    """iCloud returned a completed request with ``success: false``."""


class ICloudNetworkError(ICloudError):
    """A request could not reach iCloud or complete in time."""


class IndeterminateCreateError(ICloudError):
    """An alias creation request may have reached iCloud but has no safe result."""


JSONResponse = dict[str, JSONValue]


@dataclass(frozen=True)
class HideMyEmailAlias:
    anonymous_id: str
    email: str
    active: bool
    label: str
    note: str
    forward_to_email: str
    created_at: int


class ICloudClient:
    """Discover and call the minimal Hide My Email service surface."""

    def __init__(self, http_client: httpx.Client, region: Region) -> None:
        self._http_client = http_client
        self._region = region
        self._premium_mail_settings_url: str | None = None

    def close(self) -> None:
        """Release the underlying HTTP client's connections."""
        self._http_client.close()

    def export_session(self) -> SessionState:
        return session_for_http_client(self._http_client, self._region)

    @property
    def setup_url(self) -> str:
        return CHINA_SETUP_URL if self._region == "china" else GLOBAL_SETUP_URL

    def validate_session(self) -> None:
        response = self._request("POST", f"{self.setup_url}/validate", json={})
        webservices = response.get("webservices")
        if not isinstance(webservices, dict):
            raise ICloudAuthenticationError("Saved session was rejected. Run 'hme login'.")
        premium_mail_settings = webservices.get("premiummailsettings")
        if not isinstance(premium_mail_settings, dict):
            raise ICloudProtocolError(
                "Hide My Email service is unavailable. Check account access or iCloud changes."
            )
        url = premium_mail_settings.get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ICloudProtocolError("iCloud returned an invalid Hide My Email service URL.")
        self._premium_mail_settings_url = url.rstrip("/")

    def list_aliases(self) -> list[HideMyEmailAlias]:
        self._ensure_service_url()
        response = self._request("GET", f"{self._premium_mail_settings_url}/v2/hme/list")
        result = self._successful_result(response)
        records = result.get("hmeEmails")
        if not isinstance(records, list):
            raise ICloudProtocolError("iCloud returned an invalid alias list.")
        return [self._parse_alias(record) for record in records]

    def create_alias(self, label: str, note: str) -> HideMyEmailAlias:
        """Generate and reserve one alias without retrying either side effect."""
        self._ensure_service_url()
        try:
            generated = self._request(
                "POST", f"{self._premium_mail_settings_url}/v1/hme/generate", json={}
            )
            generated_result = self._successful_result(generated)
            email = generated_result.get("hme")
            if not isinstance(email, str):
                raise ICloudProtocolError("iCloud returned an invalid generated alias.")
        except (ICloudAuthenticationError, ICloudRejectedError):
            raise
        except ICloudError as error:
            raise IndeterminateCreateError(
                "Creation may have completed. Do not retry automatically; run 'hme list'."
            ) from error

        try:
            reserved = self._request(
                "POST",
                f"{self._premium_mail_settings_url}/v1/hme/reserve",
                json={"hme": email, "label": label, "note": note},
            )
            reserved_result = self._successful_result(reserved)
            record = reserved_result.get("hme")
            return self._parse_alias(record)
        except (ICloudAuthenticationError, ICloudRejectedError):
            raise
        except ICloudError as error:
            raise IndeterminateCreateError(
                "Creation may have completed. Do not retry automatically; run 'hme list'."
            ) from error

    def _ensure_service_url(self) -> None:
        if self._premium_mail_settings_url is None:
            self.validate_session()

    def _request(
        self, method: Literal["GET", "POST"], url: str, json: JSONResponse | None = None
    ) -> JSONResponse:
        try:
            response = self._http_client.request(method, url, json=json)
        except httpx.RequestError as error:
            raise ICloudNetworkError("Could not contact iCloud.") from error

        # The setup validation endpoint also returns 421 before browser sign-in
        # completes. Keep this specific to validation; other endpoints may use
        # 421 for a different failure, especially during an uncertain create.
        validation_pending = (
            response.status_code == 421
            and method == "POST"
            and url == f"{self.setup_url}/validate"
        )
        if response.status_code in (401, 403) or validation_pending:
            raise ICloudAuthenticationError("Saved session was rejected. Run 'hme login'.")
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise ICloudError(f"iCloud request failed with HTTP {response.status_code}.") from error

        try:
            payload = response.json()
        except ValueError as error:
            raise ICloudProtocolError("iCloud returned a non-JSON response.") from error
        if not isinstance(payload, dict):
            raise ICloudProtocolError("iCloud returned an invalid response.")
        return cast(JSONResponse, payload)

    @staticmethod
    def _successful_result(response: JSONResponse) -> JSONResponse:
        if response.get("success") is not True:
            raise ICloudRejectedError("iCloud rejected the request.")
        result = response.get("result")
        if not isinstance(result, dict):
            raise ICloudProtocolError("iCloud returned an invalid result.")
        return result

    @staticmethod
    def _parse_alias(record: JSONValue) -> HideMyEmailAlias:
        if not isinstance(record, dict):
            raise ICloudProtocolError("iCloud returned an invalid alias record.")

        def string(name: str) -> str:
            value = record.get(name)
            if not isinstance(value, str):
                raise ICloudProtocolError("iCloud returned an incomplete alias record.")
            return value

        active = record.get("isActive")
        created_at = record.get("createTimestamp")
        if not isinstance(active, bool) or not isinstance(created_at, int):
            raise ICloudProtocolError("iCloud returned an incomplete alias record.")

        return HideMyEmailAlias(
            anonymous_id=string("anonymousId"),
            email=string("hme"),
            active=active,
            label=string("label"),
            note=string("note"),
            forward_to_email=string("forwardToEmail"),
            created_at=created_at,
        )
