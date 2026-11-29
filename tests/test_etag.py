from __future__ import annotations

import httpx
import respx
from typing_extensions import assert_type

from statpad import APIResponse, Statpad
from statpad.types import BoxScore, GameDetail

from .conftest import NFL_GAME, NFL_GAME_ID, sample, sent


def test_returns_a_304_without_raising(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.get(f"/v1/nfl/games/{NFL_GAME_ID}").mock(
        return_value=httpx.Response(304, headers={"ETag": '"v1"'})
    )

    result = statpad.games.get_game("nfl", NFL_GAME_ID, if_none_match='"v1"')

    assert_type(result, APIResponse[GameDetail | None])
    assert result.data is None
    assert result.not_modified
    assert result.status_code == 304
    assert result.etag == '"v1"'
    assert sent(route)[-1].headers["If-None-Match"] == '"v1"'


def test_sends_the_etag_back_and_keeps_the_first_body(
    api: respx.MockRouter, statpad: Statpad
) -> None:
    box = sample(f"{NFL_GAME}/boxscore.json")
    route = api.get(f"/v1/nfl/games/{NFL_GAME_ID}/boxscore")
    route.side_effect = [
        httpx.Response(200, json=box, headers={"ETag": '"seq-1277"'}),
        httpx.Response(304, headers={"ETag": '"seq-1277"'}),
    ]

    first = statpad.statistics.get_box_score("nfl", NFL_GAME_ID)
    following = statpad.statistics.get_box_score("nfl", NFL_GAME_ID, if_none_match=first.etag)
    current = following.data or first.data

    assert_type(current, BoxScore)
    assert current == box
    assert "If-None-Match" not in sent(route)[0].headers
    assert sent(route)[1].headers["If-None-Match"] == '"seq-1277"'


def test_returns_new_data_when_the_etag_no_longer_matches(
    api: respx.MockRouter, statpad: Statpad
) -> None:
    game = sample(f"{NFL_GAME}/game.json")
    api.get(f"/v1/nfl/games/{NFL_GAME_ID}").respond(json=game, headers={"ETag": '"v15"'})

    result = statpad.games.get_game("nfl", NFL_GAME_ID, if_none_match='"v14"')

    assert result.data == game
    assert not result.not_modified
    assert result.etag == '"v15"'
