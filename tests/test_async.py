from __future__ import annotations

import httpx
import pytest
import respx
from typing_extensions import assert_type

from statpad import APIResponse, AsyncStatpad, NotFoundError, QuotaExhaustedError, paginate_async
from statpad.types import GameDetail, PlayList

from .conftest import NFL_GAME, NFL_GAME_ID, problem, sample, sent

pytestmark = pytest.mark.anyio


async def test_parses_a_recorded_game(api: respx.MockRouter, async_statpad: AsyncStatpad) -> None:
    route = api.get(f"/v1/nfl/games/{NFL_GAME_ID}").respond(json=sample(f"{NFL_GAME}/game.json"))

    result = await async_statpad.games.get_game("nfl", NFL_GAME_ID)

    assert_type(result, APIResponse[GameDetail])
    assert result.data == sample(f"{NFL_GAME}/game.json")
    assert sent(route)[-1].headers["Authorization"] == "Bearer sk_test"


async def test_returns_a_304(api: respx.MockRouter, async_statpad: AsyncStatpad) -> None:
    api.get(f"/v1/nfl/games/{NFL_GAME_ID}").respond(304, headers={"ETag": '"v1"'})

    result = await async_statpad.games.get_game("nfl", NFL_GAME_ID, if_none_match='"v1"')

    assert_type(result, APIResponse[GameDetail | None])
    assert result.data is None
    assert result.not_modified


async def test_retries_a_429_after_retry_after(
    api: respx.MockRouter, async_statpad: AsyncStatpad, sleeps: list[float]
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [
        problem(429, "rate_limited", {"Retry-After": "3"}),
        httpx.ConnectError("refused"),
        httpx.Response(200, json=sample("leagues.json")),
    ]

    result = await async_statpad.leagues.list_leagues()

    assert result.data == sample("leagues.json")
    assert route.call_count == 3
    assert sleeps[0] == 3.0
    assert len(sleeps) == 2


async def test_raises_typed_errors(api: respx.MockRouter, async_statpad: AsyncStatpad) -> None:
    route = api.get(f"/v1/nfl/games/{NFL_GAME_ID}")
    route.side_effect = [problem(404, "not_found"), problem(429, "quota_exhausted")]

    with pytest.raises(NotFoundError):
        await async_statpad.games.get_game("nfl", NFL_GAME_ID)
    with pytest.raises(QuotaExhaustedError):
        await async_statpad.games.get_game("nfl", NFL_GAME_ID)
    assert route.call_count == 2


async def test_paginates(api: respx.MockRouter, async_statpad: AsyncStatpad) -> None:
    plays = sample(f"{NFL_GAME}/plays.json")
    half = len(plays["data"]) // 2
    route = api.get(f"/v1/nfl/games/{NFL_GAME_ID}/plays")
    route.side_effect = [
        httpx.Response(200, json={**plays, "data": plays["data"][:half], "next_cursor": "c2"}),
        httpx.Response(200, json={**plays, "data": plays["data"][half:], "next_cursor": None}),
    ]

    pages = [
        page
        async for page in paginate_async(async_statpad.play_by_play.list_plays, "nfl", NFL_GAME_ID)
    ]

    assert_type(pages, list[PlayList])
    assert [play for page in pages for play in page["data"]] == plays["data"]
    assert sent(route)[1].url.params["cursor"] == "c2"


async def test_with_options_and_close() -> None:
    client = AsyncStatpad("sk_test", timeout=5)
    copy = client.with_options(max_retries=0)
    assert copy.http_client is client.http_client
    assert (copy.timeout, copy.max_retries) == (5, 0)
    await copy.close()
    assert not client.http_client.is_closed
    await client.close()
    assert client.http_client.is_closed
