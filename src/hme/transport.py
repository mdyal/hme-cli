"""Convert an authenticated browser state into an iCloud HTTP client."""

from __future__ import annotations

from http.cookiejar import Cookie, DefaultCookiePolicy
from typing import cast

import httpx

from hme.session import JSONValue, Region, SessionState


def icloud_domain(domain: str, region: Region) -> bool:
    host = domain.lstrip(".").lower()
    root = "icloud.com.cn" if region == "china" else "icloud.com"
    return host == root or host.endswith(f".{root}")


def http_client_for_session(session: SessionState) -> httpx.Client:
    """Create an HTTP client with only the cookies captured during login."""
    origin = "https://www.icloud.com.cn" if session.region == "china" else "https://www.icloud.com"

    def apply_cookie_policy(request: httpx.Request) -> None:
        # HTTPX copies cookies into a default-policy jar while building requests.
        # Apply the original jar's host-only policy immediately before sending.
        request.headers.pop("cookie", None)
        client.cookies.set_cookie_header(request)

    client = httpx.Client(
        timeout=httpx.Timeout(20.0),
        headers={
            "Accept": "application/json",
            "User-Agent": "hide-my-email-cli/0.1",
            "Origin": origin,
            "Referer": f"{origin}/",
        },
        event_hooks={"request": [apply_cookie_policy]},
    )
    client.cookies.jar.set_policy(
        DefaultCookiePolicy(strict_ns_domain=DefaultCookiePolicy.DomainStrictNonDomain)
    )
    cookies = session.storage_state.get("cookies")
    if not isinstance(cookies, list):
        client.close()
        raise ValueError("Saved session has no browser cookies")

    try:
        for raw_cookie in cookies:
            cookie = _cookie_object(raw_cookie)
            if not icloud_domain(cookie["domain"], session.region):
                continue
            metadata = cast(dict[str, JSONValue], raw_cookie)
            expires = metadata.get("expires", -1)
            if not isinstance(expires, (int, float)):
                raise ValueError("Saved session contains an invalid cookie expiry")
            expiry = int(expires) if expires >= 0 else None
            client.cookies.jar.set_cookie(
                Cookie(
                    version=0,
                    name=cookie["name"],
                    value=cookie["value"],
                    port=None,
                    port_specified=False,
                    domain=cookie["domain"],
                    domain_specified=bool(
                        metadata.get("domainSpecified", cookie["domain"].startswith("."))
                    ),
                    domain_initial_dot=cookie["domain"].startswith("."),
                    path=cookie["path"],
                    path_specified=True,
                    secure=metadata.get("secure") is True,
                    expires=expiry,
                    discard=expiry is None,
                    comment=None,
                    comment_url=None,
                    rest={"HttpOnly": ""} if metadata.get("httpOnly") is True else {},
                )
            )
    except (ValueError, OverflowError):
        client.close()
        raise ValueError("Saved session contains invalid browser cookies") from None
    return client


def session_for_http_client(client: httpx.Client, region: Region) -> SessionState:
    client.cookies.jar.clear_expired_cookies()
    cookies: list[JSONValue] = []
    for cookie in client.cookies.jar:
        if icloud_domain(cookie.domain, region):
            cookies.append(
                {
                    "name": cookie.name,
                    "value": cookie.value or "",
                    "domain": cookie.domain,
                    "path": cookie.path,
                    "secure": cookie.secure,
                    "httpOnly": cookie.has_nonstandard_attr("HttpOnly"),
                    "expires": cookie.expires if cookie.expires is not None else -1,
                    "domainSpecified": cookie.domain_specified,
                }
            )
    return SessionState(region=region, storage_state={"cookies": cookies})


def _cookie_object(raw_cookie: JSONValue) -> dict[str, str]:
    if not isinstance(raw_cookie, dict):
        raise ValueError("Saved session contains an invalid browser cookie")
    cookie = raw_cookie
    fields = ("name", "value", "domain", "path")
    if any(not isinstance(cookie.get(field), str) for field in fields):
        raise ValueError("Saved session contains an incomplete browser cookie")
    return cast(dict[str, str], {field: cookie[field] for field in fields})
