from hme.session import SessionState
from hme.transport import http_client_for_session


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
