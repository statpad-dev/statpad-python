from __future__ import annotations

import json

import httpx
import pytest
import respx

from statpad import AsyncStatpad, InternalError, NotFoundError, Statpad, StatpadError

from .conftest import problem, sent

ENDPOINT_ID = "01a1d60f-67be-7bdd-83f4-53286521d9bb"
ENDPOINT = {"id": ENDPOINT_ID, "url": "https://example.com/hooks", "enabled": True}


def test_posts_a_json_body(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.post("/v1/webhook-endpoints").respond(201, json=ENDPOINT)

    result = statpad.request(
        "POST", "/v1/webhook-endpoints", body={"url": "https://example.com/hooks"}
    )

    assert result.status_code == 201
    assert result.data == ENDPOINT
    request = sent(route)[-1]
    assert request.method == "POST"
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["Authorization"] == f"Bearer {statpad.api_key}"
    assert json.loads(request.content) == {"url": "https://example.com/hooks"}


def test_patches_with_path_params(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.patch(f"/v1/webhook-endpoints/{ENDPOINT_ID}").respond(
        json={**ENDPOINT, "enabled": False}
    )

    result = statpad.request(
        "PATCH",
        "/v1/webhook-endpoints/{endpoint_id}",
        path_params={"endpoint_id": ENDPOINT_ID},
        body={"enabled": False},
    )

    assert result.data["enabled"] is False
    request = sent(route)[-1]
    assert request.method == "PATCH"
    assert json.loads(request.content) == {"enabled": False}


def test_a_delete_answered_204_has_no_data(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.delete(f"/v1/webhook-endpoints/{ENDPOINT_ID}").respond(204)

    result = statpad.request(
        "DELETE",
        "/v1/webhook-endpoints/{endpoint_id}",
        path_params={"endpoint_id": ENDPOINT_ID},
    )

    assert result.data is None
    assert result.status_code == 204
    request = sent(route)[-1]
    assert request.content == b""
    assert "Content-Type" not in request.headers


def test_a_post_without_a_body_sends_none(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.post(f"/v1/webhook-endpoints/{ENDPOINT_ID}/rotate-secret").respond(json=ENDPOINT)

    statpad.request(
        "POST",
        "/v1/webhook-endpoints/{endpoint_id}/rotate-secret",
        path_params={"endpoint_id": ENDPOINT_ID},
    )

    assert sent(route)[-1].content == b""


def test_raises_typed_errors_for_a_write(api: respx.MockRouter, statpad: Statpad) -> None:
    api.delete(f"/v1/webhook-endpoints/{ENDPOINT_ID}").mock(return_value=problem(404, "not_found"))

    with pytest.raises(NotFoundError):
        statpad.request(
            "DELETE",
            "/v1/webhook-endpoints/{endpoint_id}",
            path_params={"endpoint_id": ENDPOINT_ID},
        )


@pytest.mark.parametrize("method", ["POST", "PATCH", "PUT", "DELETE"])
def test_does_not_retry_a_write_after_a_500(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float], method: str
) -> None:
    route = api.route(method=method, path="/v1/webhook-endpoints")
    route.side_effect = [problem(500, "internal"), httpx.Response(200, json=ENDPOINT)]

    with pytest.raises(InternalError):
        statpad.request(method, "/v1/webhook-endpoints", body={})

    assert route.call_count == 1
    assert sleeps == []


@pytest.mark.parametrize(
    "first",
    [
        problem(503, "unavailable"),
        problem(429, "rate_limited", {"Retry-After": "1"}),
    ],
)
def test_does_not_retry_a_write_after_a_503_or_429(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float], first: httpx.Response
) -> None:
    route = api.post("/v1/webhook-endpoints")
    route.side_effect = [first, httpx.Response(201, json=ENDPOINT)]

    with pytest.raises(StatpadError):
        statpad.request("POST", "/v1/webhook-endpoints", body={"url": "https://example.com"})

    assert route.call_count == 1
    assert sleeps == []


@pytest.mark.parametrize(
    "error", [httpx.ConnectError("refused"), httpx.ConnectTimeout("slow to connect")]
)
def test_retries_a_write_that_never_reached_the_api(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float], error: httpx.TransportError
) -> None:
    route = api.post("/v1/webhook-endpoints")
    route.side_effect = [error, httpx.Response(201, json=ENDPOINT)]

    assert statpad.request("POST", "/v1/webhook-endpoints", body={}).data == ENDPOINT
    assert route.call_count == 2


@pytest.mark.parametrize(
    "error",
    [httpx.ReadTimeout("slow"), httpx.ReadError("reset"), httpx.RemoteProtocolError("closed")],
)
def test_does_not_retry_a_write_that_may_have_reached_the_api(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float], error: httpx.TransportError
) -> None:
    route = api.post("/v1/webhook-endpoints")
    route.side_effect = [error, httpx.Response(201, json=ENDPOINT)]

    with pytest.raises(type(error)):
        statpad.request("POST", "/v1/webhook-endpoints", body={})

    assert route.call_count == 1
    assert sleeps == []


def test_get_still_retries_a_500_through_request(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float]
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [problem(500, "internal"), httpx.Response(200, json={"data": []})]

    assert statpad.request("GET", "/v1/leagues").data == {"data": []}
    assert route.call_count == 2


@pytest.mark.anyio
async def test_async_writes(
    api: respx.MockRouter, async_statpad: AsyncStatpad, sleeps: list[float]
) -> None:
    create = api.post("/v1/webhook-endpoints")
    create.side_effect = [problem(500, "internal"), httpx.Response(201, json=ENDPOINT)]
    delete = api.delete(f"/v1/webhook-endpoints/{ENDPOINT_ID}").respond(204)

    with pytest.raises(InternalError):
        await async_statpad.request("POST", "/v1/webhook-endpoints", body={"url": "https://x.test"})
    deleted = await async_statpad.request(
        "DELETE",
        "/v1/webhook-endpoints/{endpoint_id}",
        path_params={"endpoint_id": ENDPOINT_ID},
    )

    assert create.call_count == 1
    assert json.loads(sent(create)[-1].content) == {"url": "https://x.test"}
    assert deleted.data is None
    assert delete.call_count == 1
    assert sleeps == []


@pytest.mark.anyio
async def test_async_does_not_retry_a_write_after_a_503(
    api: respx.MockRouter, async_statpad: AsyncStatpad, sleeps: list[float]
) -> None:
    route = api.post("/v1/webhook-endpoints")
    route.side_effect = [problem(503, "unavailable"), httpx.Response(201, json=ENDPOINT)]

    with pytest.raises(StatpadError):
        await async_statpad.request("POST", "/v1/webhook-endpoints", body={"url": "https://x.test"})

    assert route.call_count == 1
    assert sleeps == []
