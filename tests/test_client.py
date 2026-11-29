from __future__ import annotations

import datetime
import socket
import threading
import time
from collections.abc import Iterator

import httpx
import pytest
import respx
from typing_extensions import assert_type

import statpad
from statpad import DEFAULT_TIMEOUT, APIResponse, RateLimit, Statpad
from statpad.types import BoxScore, GameDetail, LeagueList

from .conftest import BASE_URL, NFL_GAME, NFL_GAME_ID, sample, sent


def test_sends_the_key_as_a_bearer_token_to_the_configured_base_url(sleeps: list[float]) -> None:
    with respx.mock(base_url="https://example.test") as api:
        route = api.get("/v1/nba/games").respond(
            json={"data": [], "teams": [], "next_cursor": None}
        )
        Statpad("sk_test", base_url="https://example.test/").games.list_games(
            "nba", date="2026-11-12"
        )

    request = sent(route)[-1]
    assert request.method == "GET"
    assert str(request.url) == "https://example.test/v1/nba/games?date=2026-11-12"
    assert request.headers["Authorization"] == "Bearer sk_test"
    assert request.headers["Accept"] == "application/json"
    assert request.headers["User-Agent"] == f"statpad-python/{statpad.__version__}"


def test_defaults_to_the_production_base_url(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.get("/v1/leagues").respond(json=sample("leagues.json"))

    result = statpad.leagues.list_leagues()

    assert_type(result, APIResponse[LeagueList])
    assert result.data == sample("leagues.json")
    assert result.status_code == 200
    assert str(sent(route)[-1].url) == f"{BASE_URL}/v1/leagues"


def test_reads_the_key_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STATPAD_API_KEY", "sk_env")
    assert Statpad().api_key == "sk_env"
    assert Statpad("sk_arg").api_key == "sk_arg"


@pytest.mark.parametrize("value", [None, ""])
def test_requires_a_key(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    monkeypatch.delenv("STATPAD_API_KEY", raising=False)
    with pytest.raises(ValueError, match="STATPAD_API_KEY"):
        Statpad(value)


@pytest.mark.parametrize("max_retries", [-1, 1.5, True])
def test_rejects_an_invalid_max_retries(max_retries: int) -> None:
    with pytest.raises(ValueError, match="max_retries"):
        Statpad("sk_test", max_retries=max_retries)


def test_repr_leaves_out_the_key() -> None:
    assert repr(Statpad("sk_secret")) == "Statpad(base_url='https://api.statpad.dev')"


def test_parses_a_recorded_game(api: respx.MockRouter, statpad: Statpad) -> None:
    api.get(f"/v1/nfl/games/{NFL_GAME_ID}").respond(
        json=sample(f"{NFL_GAME}/game.json"), headers={"ETag": '"v15"'}
    )

    result = statpad.games.get_game("nfl", NFL_GAME_ID)

    assert_type(result, APIResponse[GameDetail])
    game = result.data
    assert game["game"]["id"] == NFL_GAME_ID
    assert (game["away_team"]["name"], game["home_team"]["name"]) == ("Bills", "Vikings")
    assert (game["game"]["away_score"], game["game"]["home_score"]) == (23, 6)
    assert result.etag == '"v15"'
    assert not result.not_modified


def test_parses_a_recorded_box_score(api: respx.MockRouter, statpad: Statpad) -> None:
    api.get(f"/v1/nfl/games/{NFL_GAME_ID}/boxscore").respond(
        json=sample(f"{NFL_GAME}/boxscore.json")
    )

    box = statpad.statistics.get_box_score("nfl", NFL_GAME_ID).data

    assert_type(box, BoxScore)
    assert box["game_id"] == NFL_GAME_ID
    passing = [p["stats"]["passing"] for p in box["players"] if "passing" in p["stats"]]
    assert passing
    assert all(isinstance(line.get("yards", 0), (int, float)) for line in passing)


def test_serializes_query_values(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.get("/v1/nba/games").respond(json={"data": [], "teams": [], "next_cursor": None})
    start = datetime.datetime(2026, 11, 12, 15, 30, tzinfo=datetime.timezone.utc)

    statpad.games.list_games("nba", from_=start, to=start + datetime.timedelta(days=1), limit=50)
    statpad.games.list_games("nba", date=datetime.date(2026, 11, 12), tz="America/Chicago")

    first, second = (request.url for request in sent(route))
    assert first.params["from"] == "2026-11-12T15:30:00+00:00"
    assert first.params["to"] == "2026-11-13T15:30:00+00:00"
    assert first.params["limit"] == "50"
    assert "date" not in first.params
    assert b"from=2026-11-12T15%3A30%3A00%2B00%3A00" in first.query
    assert second.query == b"date=2026-11-12&tz=America%2FChicago"


def test_rejects_a_naive_datetime(api: respx.MockRouter, statpad: Statpad) -> None:
    with pytest.raises(ValueError, match="time zone"):
        statpad.league_news.list_transactions("nfl", since=datetime.datetime(2026, 11, 1))
    assert not api.calls


def test_fills_path_parameters(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.get(url__regex=r"/v1/nfl/seasons/.*").respond(
        json={"data": [], "players": [], "next_cursor": None}
    )

    statpad.statistics.list_leaders(
        "nfl", 2026, "REG", category="passing", stat="yards", order="desc"
    )

    assert sent(route)[-1].url.path == "/v1/nfl/seasons/2026/REG/leaders"
    assert sent(route)[-1].url.params["category"] == "passing"


def test_get_escapes_path_parameters(api: respx.MockRouter, statpad: Statpad) -> None:
    route = api.get(url__startswith=f"{BASE_URL}/v1/nfl/games/").respond(json={})

    statpad.get("/v1/{league}/games/{game_id}", path_params={"league": "nfl", "game_id": "a/b?c"})

    assert sent(route)[-1].url.raw_path == b"/v1/nfl/games/a%2Fb%3Fc"


def test_rate_limit_headers(api: respx.MockRouter, statpad: Statpad) -> None:
    api.get("/v1/leagues").respond(
        json={"data": []},
        headers={
            "RateLimit-Policy": '"allowance";q=100000;w=2592000',
            "RateLimit": '"allowance";r=99120;t=1723456',
        },
    )

    result = statpad.leagues.list_leagues()

    assert result.rate_limit == RateLimit(
        limit=100000, window=2592000, remaining=99120, reset=1723456
    )


def test_rate_limit_is_none_without_headers(api: respx.MockRouter, statpad: Statpad) -> None:
    api.get("/v1/leagues").respond(json={"data": []})
    assert statpad.leagues.list_leagues().rate_limit is None


def test_sends_the_configured_timeout(api: respx.MockRouter, sleeps: list[float]) -> None:
    route = api.get("/v1/leagues").respond(json={"data": []})
    client = Statpad("sk_test", timeout=7.5)

    client.leagues.list_leagues()
    client.with_options(timeout=None).leagues.list_leagues()
    Statpad("sk_test").leagues.list_leagues()

    timeouts = [request.extensions["timeout"] for request in sent(route)]
    assert timeouts[0] == httpx.Timeout(7.5).as_dict()
    assert timeouts[1] == httpx.Timeout(None).as_dict()
    assert timeouts[2] == DEFAULT_TIMEOUT.as_dict()


def test_with_options_shares_the_connection_pool() -> None:
    client = Statpad("sk_test", max_retries=5)

    copy = client.with_options(max_retries=0)

    assert copy.http_client is client.http_client
    assert (copy.max_retries, copy.timeout, copy.api_key) == (0, client.timeout, "sk_test")
    copy.close()
    assert not client.http_client.is_closed
    client.close()
    assert client.http_client.is_closed


def test_does_not_close_a_client_you_pass() -> None:
    http = httpx.Client()
    with Statpad("sk_test", http_client=http):
        pass
    assert not http.is_closed
    http.close()


def test_sends_through_a_client_you_pass(sleeps: list[float]) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": []})

    http = httpx.Client(transport=httpx.MockTransport(handler), headers={"X-Proxy": "1"})

    Statpad("sk_test", http_client=http).leagues.list_leagues()

    assert seen[0].headers["X-Proxy"] == "1"
    assert seen[0].headers["Authorization"] == "Bearer sk_test"


@pytest.fixture
def silent_server() -> Iterator[str]:
    """A server that accepts connections and never answers."""
    server = socket.create_server(("127.0.0.1", 0))
    connections: list[socket.socket] = []
    stop = threading.Event()

    def accept() -> None:
        server.settimeout(0.05)
        while not stop.is_set():
            try:
                connections.append(server.accept()[0])
            except TimeoutError:
                continue

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.getsockname()[1]}"
    stop.set()
    thread.join()
    for connection in connections:
        connection.close()
    server.close()


def test_times_out_when_the_server_never_answers(silent_server: str) -> None:
    client = Statpad("sk_test", base_url=silent_server, timeout=0.3, max_retries=0)

    started = time.monotonic()
    with pytest.raises(httpx.ReadTimeout):
        client.leagues.list_leagues()

    assert time.monotonic() - started < 3
    client.close()
