import httpx

from hme.session import SessionState
from hme.transport import http_client_for_session


def test_cookie_boundaries_and_expiry_are_preserved() -> None:
    session = SessionState(
        region="global",
        storage_state={
            "cookies": [
                {
                    "name": "auth",
                    "value": "secret",
                    "domain": ".icloud.com",
                    "path": "/",
                    "secure": True,
                    "httpOnly": True,
                    "expires": 4102444800,
                },
                {
                    "name": "expired",
                    "value": "old",
                    "domain": ".icloud.com",
                    "path": "/",
                    "expires": 1,
                },
                {"name": "foreign", "value": "private", "domain": "evilicloud.com", "path": "/"},
            ]
        },
    )
    with http_client_for_session(session) as client:
        https = client.build_request("GET", "https://setup.icloud.com/")
        assert https.headers.get("cookie") == "auth=secret"
        assert "cookie" not in client.build_request("GET", "http://setup.icloud.com/").headers
        assert "cookie" not in client.build_request("GET", "https://evilicloud.com/").headers


def test_export_keeps_rotated_cookies_and_drops_local_storage() -> None:
    from hme.transport import session_for_http_client

    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                headers={
                    "set-cookie": "auth=rotated; Domain=.icloud.com; Path=/; Secure; HttpOnly"
                },
            )
        )
    ) as client:
        client.get("https://setup.icloud.com/")
        saved = session_for_http_client(client, "global")
    assert "origins" not in saved.storage_state
    with http_client_for_session(saved) as restored:
        assert restored.build_request("GET", "https://setup.icloud.com/").headers["cookie"] == (
            "auth=rotated"
        )
        cookie = next(iter(restored.cookies.jar))
        assert cookie.secure is True
        assert cookie.has_nonstandard_attr("HttpOnly")


def test_host_only_cookies_do_not_leak_to_subdomains(monkeypatch) -> None:
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request", lambda self, request: httpx.Response(200)
    )
    session = SessionState(
        "global",
        {
            "cookies": [
                {
                    "name": "auth",
                    "value": "private",
                    "domain": "www.icloud.com",
                    "path": "/",
                    "secure": True,
                    "expires": -1,
                },
            ]
        },
    )
    with http_client_for_session(session) as client:
        assert client.get("https://www.icloud.com/").request.headers["cookie"] == ("auth=private")
        assert "cookie" not in client.get("https://child.www.icloud.com/").request.headers


def test_http_client_uses_cookies_from_saved_browser_state() -> None:
    session = SessionState(
        region="global",
        storage_state={
            "cookies": [
                {
                    "name": "dsid",
                    "value": "secret",
                    "domain": ".icloud.com",
                    "path": "/",
                }
            ],
            "origins": [],
        },
    )

    client = http_client_for_session(session)

    assert client.cookies.get("dsid", domain=".icloud.com", path="/") == "secret"
    client.close()


def test_http_client_uses_the_matching_icloud_browser_origin() -> None:
    session = SessionState(region="china", storage_state={"cookies": [], "origins": []})

    client = http_client_for_session(session)

    assert client.headers["origin"] == "https://www.icloud.com.cn"
    assert client.headers["referer"] == "https://www.icloud.com.cn/"
    client.close()
