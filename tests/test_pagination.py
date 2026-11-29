from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx
from typing_extensions import assert_type

from statpad import Statpad, paginate
from statpad.types import GameList, PlayList

from .conftest import NFL_GAME, NFL_GAME_ID, sample, sent


def pages_of(body: dict[str, Any], size: int) -> list[httpx.Response]:
    """Split a recorded list response into pages linked by next_cursor."""
    items = body["data"]
    chunks = [items[i : i + size] for i in range(0, len(items), size)]
    return [
        httpx.Response(
            200,
            json={
                **body,
                "data": chunk,
                "next_cursor": f"c{n + 1}" if n + 1 < len(chunks) else None,
            },
        )
        for n, chunk in enumerate(chunks)
    ]


def test_follows_next_cursor_across_recorded_pages(api: respx.MockRouter, statpad: Statpad) -> None:
    plays = sample(f"{NFL_GAME}/plays.json")
    route = api.get(f"/v1/nfl/games/{NFL_GAME_ID}/plays")
    route.side_effect = pages_of(plays, 100)

    pages = list(paginate(statpad.play_by_play.list_plays, "nfl", NFL_GAME_ID, limit=100))

    assert_type(pages, list[PlayList])
    assert [play for page in pages for play in page["data"]] == plays["data"]
    assert len(pages) == route.call_count == -(-len(plays["data"]) // 100)
    cursors = [request.url.params.get("cursor") for request in sent(route)]
    assert cursors == [None, *(f"c{n}" for n in range(1, len(pages)))]
    assert all(request.url.params["limit"] == "100" for request in sent(route))


def test_keeps_query_order_and_stops_on_null(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.get("/v1/nba/games")
    route.side_effect = [
        httpx.Response(200, json={"data": [{"id": "a"}], "teams": [], "next_cursor": "c2"}),
        httpx.Response(200, json={"data": [{"id": "b"}], "teams": [], "next_cursor": "c3"}),
        httpx.Response(200, json={"data": [{"id": "c"}], "teams": [], "next_cursor": None}),
    ]

    pages = list(paginate(statpad.games.list_games, "nba", date="2026-11-12"))

    assert_type(pages, list[GameList])
    assert [[game["id"] for game in page["data"]] for page in pages] == [["a"], ["b"], ["c"]]
    assert [request.url.query for request in sent(route)] == [
        b"date=2026-11-12",
        b"date=2026-11-12&cursor=c2",
        b"date=2026-11-12&cursor=c3",
    ]


def test_starts_from_a_cursor_you_pass(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.get("/v1/nba/teams").respond(json={"data": [], "next_cursor": None})

    assert len(list(paginate(statpad.teams.list_teams, "nba", cursor="c9"))) == 1
    assert sent(route)[-1].url.params["cursor"] == "c9"


def test_is_lazy(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.get("/v1/nba/teams").respond(json={"data": [], "next_cursor": "again"})

    pages = paginate(statpad.teams.list_teams, "nba")
    assert route.call_count == 0
    next(pages)
    next(pages)
    assert route.call_count == 2


def test_rejects_operations_that_do_not_page_by_cursor(statpad: Statpad) -> None:
    with pytest.raises(TypeError, match="list_game_changes doesn't page by cursor"):
        next(paginate(statpad.changes.list_game_changes, "nfl", NFL_GAME_ID, after_seq=0))  # type: ignore[type-var]
    with pytest.raises(TypeError, match="get_game doesn't page by cursor"):
        next(paginate(statpad.games.get_game, "nfl", NFL_GAME_ID))  # type: ignore[type-var]


def test_rejects_if_none_match(statpad: Statpad) -> None:
    with pytest.raises(TypeError, match="if_none_match"):
        next(paginate(statpad.teams.list_teams, "nba", if_none_match='"v1"'))  # type: ignore[type-var]
