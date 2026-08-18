"""Convert an authenticated browser state into an iCloud HTTP client."""

from __future__ import annotations

from typing import cast

import httpx

from hme.session import JSONValue, SessionState


def http_client_for_session(session: SessionState) -> httpx.Client:
    """Create an HTTP client with only the cookies captured during login."""
    origin = "https://www.icloud.com.cn" if session.region == "china" else "https://www.icloud.com"
    client = httpx.Client(
        timeout=httpx.Timeout(20.0),
        headers={
            "Accept": "application/json",
            "User-Agent": "hide-my-email-cli/0.1",
            "Origin": origin,
            "Referer": f"{origin}/",
        },
    )
    cookies = session.storage_state.get("cookies")
    if not isinstance(cookies, list):
        raise ValueError("Saved session has no browser cookies")

    for raw_cookie in cookies:
        cookie = _cookie_object(raw_cookie)
        client.cookies.set(
            cookie["name"], cookie["value"], domain=cookie["domain"], path=cookie["path"]
        )
    return client


def _cookie_object(raw_cookie: JSONValue) -> dict[str, str]:
    if not isinstance(raw_cookie, dict):
        raise ValueError("Saved session contains an invalid browser cookie")
    cookie = raw_cookie
    fields = ("name", "value", "domain", "path")
    if any(not isinstance(cookie.get(field), str) for field in fields):
        raise ValueError("Saved session contains an incomplete browser cookie")
    return cast(dict[str, str], {field: cookie[field] for field in fields})
