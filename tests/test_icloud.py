import json

import httpx
import pytest

from hme.icloud import (
    ICloudAuthenticationError,
    ICloudClient,
    ICloudError,
    IndeterminateCreateError,
)


@pytest.mark.parametrize("region", ["global", "china"])
def test_validate_421_requires_authentication(region) -> None:
    client = ICloudClient(
        httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(421))), region
    )
    with pytest.raises(ICloudAuthenticationError, match="hme login"):
        client.validate_session()
    client.close()


def test_alias_list_421_is_not_reclassified_as_an_authentication_failure() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/validate"):
            return httpx.Response(
                200,
                json={"webservices": {"premiummailsettings": {"url": "https://hme.icloud.com"}}},
            )
        return httpx.Response(421)

    client = ICloudClient(httpx.Client(transport=httpx.MockTransport(respond)), "global")
    with pytest.raises(ICloudError, match="HTTP 421") as error:
        client.list_aliases()
    assert not isinstance(error.value, ICloudAuthenticationError)
    client.close()


def test_list_discovers_service_and_returns_aliases() -> None:
    requests: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/validate"):
            return httpx.Response(
                200,
                json={
                    "webservices": {
                        "premiummailsettings": {
                            "url": "https://pms.example.test",
                            "status": "active",
                        }
                    }
                },
            )
        if request.url.path.endswith("/v2/hme/list"):
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {
                        "hmeEmails": [
                            {
                                "anonymousId": "alias-1",
                                "hme": "violet@example.icloud.com",
                                "isActive": True,
                                "label": "Example",
                                "note": "signup",
                                "forwardToEmail": "me@example.com",
                                "createTimestamp": 1000,
                            }
                        ],
                        "selectedForwardTo": "me@example.com",
                        "forwardToEmails": ["me@example.com"],
                    },
                },
            )
        raise AssertionError(f"Unexpected request: {request.url}")

    client = ICloudClient(httpx.Client(transport=httpx.MockTransport(responder)), region="global")

    aliases = client.list_aliases()

    assert [alias.email for alias in aliases] == ["violet@example.icloud.com"]
    assert [request.url.path for request in requests] == [
        "/setup/ws/1/validate",
        "/v2/hme/list",
    ]
    assert json.loads(requests[0].content) == {}


def test_create_generates_then_reserves_one_alias() -> None:
    requests: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/validate"):
            return httpx.Response(
                200,
                json={"webservices": {"premiummailsettings": {"url": "https://pms.example.test"}}},
            )
        if request.url.path.endswith("/v1/hme/generate"):
            return httpx.Response(200, json={"success": True, "result": {"hme": "rose@x.test"}})
        if request.url.path.endswith("/v1/hme/reserve"):
            assert json.loads(request.content) == {
                "hme": "rose@x.test",
                "label": "Example",
                "note": "signup",
            }
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {
                        "hme": {
                            "anonymousId": "alias-2",
                            "hme": "rose@x.test",
                            "isActive": True,
                            "label": "Example",
                            "note": "signup",
                            "forwardToEmail": "me@example.com",
                            "createTimestamp": 2000,
                        }
                    },
                },
            )
        raise AssertionError(f"Unexpected request: {request.url}")

    client = ICloudClient(httpx.Client(transport=httpx.MockTransport(responder)), region="global")

    alias = client.create_alias(label="Example", note="signup")

    assert alias.email == "rose@x.test"
    assert [request.url.path for request in requests] == [
        "/setup/ws/1/validate",
        "/v1/hme/generate",
        "/v1/hme/reserve",
    ]


def test_create_does_not_retry_when_reservation_times_out() -> None:
    requests: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/validate"):
            return httpx.Response(
                200,
                json={"webservices": {"premiummailsettings": {"url": "https://pms.example.test"}}},
            )
        if request.url.path.endswith("/v1/hme/generate"):
            return httpx.Response(200, json={"success": True, "result": {"hme": "rose@x.test"}})
        if request.url.path.endswith("/v1/hme/reserve"):
            raise httpx.ReadTimeout("timed out", request=request)
        raise AssertionError(f"Unexpected request: {request.url}")

    client = ICloudClient(httpx.Client(transport=httpx.MockTransport(responder)), region="global")

    with pytest.raises(IndeterminateCreateError, match="Do not retry automatically"):
        client.create_alias(label="Example", note="")

    assert [request.url.path for request in requests] == [
        "/setup/ws/1/validate",
        "/v1/hme/generate",
        "/v1/hme/reserve",
    ]


def test_create_reports_an_indeterminate_result_when_reservation_returns_500() -> None:
    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/validate"):
            return httpx.Response(
                200,
                json={"webservices": {"premiummailsettings": {"url": "https://pms.example.test"}}},
            )
        if request.url.path.endswith("/v1/hme/generate"):
            return httpx.Response(200, json={"success": True, "result": {"hme": "rose@x.test"}})
        if request.url.path.endswith("/v1/hme/reserve"):
            return httpx.Response(500, json={"error": "server error"})
        raise AssertionError(f"Unexpected request: {request.url}")

    client = ICloudClient(httpx.Client(transport=httpx.MockTransport(responder)), region="global")

    with pytest.raises(IndeterminateCreateError, match="Do not retry automatically"):
        client.create_alias(label="Example", note="")


def test_create_requires_reauthentication_when_generation_is_rejected() -> None:
    requests: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/validate"):
            return httpx.Response(
                200,
                json={"webservices": {"premiummailsettings": {"url": "https://pms.example.test"}}},
            )
        if request.url.path.endswith("/v1/hme/generate"):
            return httpx.Response(401, json={})
        raise AssertionError(f"Unexpected request: {request.url}")

    client = ICloudClient(httpx.Client(transport=httpx.MockTransport(responder)), region="global")

    with pytest.raises(ICloudAuthenticationError, match="Run 'hme login'"):
        client.create_alias(label="Example", note="")

    assert [request.url.path for request in requests] == [
        "/setup/ws/1/validate",
        "/v1/hme/generate",
    ]


def test_create_requires_reauthentication_when_reservation_is_rejected() -> None:
    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/validate"):
            return httpx.Response(
                200,
                json={"webservices": {"premiummailsettings": {"url": "https://pms.example.test"}}},
            )
        if request.url.path.endswith("/v1/hme/generate"):
            return httpx.Response(200, json={"success": True, "result": {"hme": "rose@x.test"}})
        if request.url.path.endswith("/v1/hme/reserve"):
            return httpx.Response(401, json={})
        raise AssertionError(f"Unexpected request: {request.url}")

    client = ICloudClient(httpx.Client(transport=httpx.MockTransport(responder)), region="global")

    with pytest.raises(ICloudAuthenticationError, match="Run 'hme login'"):
        client.create_alias(label="Example", note="")
