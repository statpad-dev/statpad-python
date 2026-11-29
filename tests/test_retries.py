from __future__ import annotations

import httpx
import pytest
import respx

from statpad import InternalError, QuotaExhaustedError, RateLimitedError, Statpad, UnavailableError

from .conftest import problem, sample

LEAGUES: dict[str, list[object]] = {"data": []}


def test_retries_a_429_rate_limited_after_retry_after(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float]
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [
        problem(429, "rate_limited", {"Retry-After": "2"}),
        httpx.Response(200, json=sample("leagues.json")),
    ]

    result = statpad.leagues.list_leagues()

    assert result.data == sample("leagues.json")
    assert route.call_count == 2
    assert sleeps == [2.0]


def test_raises_a_429_quota_exhausted_at_once(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float]
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [
        problem(
            429, "quota_exhausted", {"Retry-After": "1555200"}, resets_at="2026-12-01T00:00:00Z"
        ),
        httpx.Response(200, json=LEAGUES),
    ]

    with pytest.raises(QuotaExhaustedError) as caught:
        statpad.leagues.list_leagues()

    assert caught.value.retry_after == 1555200
    assert caught.value.resets_at == "2026-12-01T00:00:00Z"
    assert route.call_count == 1
    assert sleeps == []


@pytest.mark.parametrize(("max_retries", "calls"), [(0, 1), (1, 2), (None, 3)])
def test_attempts(
    api: respx.MockRouter, sleeps: list[float], max_retries: int | None, calls: int
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [
        problem(503, "unavailable"),
        problem(500, "internal"),
        problem(503, "unavailable"),
        httpx.Response(200, json=LEAGUES),
    ]
    client = (
        Statpad("sk_test") if max_retries is None else Statpad("sk_test", max_retries=max_retries)
    )

    with pytest.raises((UnavailableError, InternalError)):
        client.leagues.list_leagues()

    assert route.call_count == calls
    assert len(sleeps) == calls - 1


def test_raises_the_last_rate_limit_when_retries_run_out(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float]
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [problem(429, "rate_limited", {"Retry-After": "1"}) for _ in range(3)]

    with pytest.raises(RateLimitedError) as caught:
        statpad.leagues.list_leagues()

    assert caught.value.retry_after == 1
    assert route.call_count == 3
    assert sleeps == [1.0, 1.0]


def test_backs_off_with_jitter_without_retry_after(
    api: respx.MockRouter, sleeps: list[float]
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [problem(503, "unavailable") for _ in range(5)] + [
        httpx.Response(200, json=LEAGUES)
    ]

    Statpad("sk_test", max_retries=5).leagues.list_leagues()

    assert route.call_count == 6
    caps = [0.5, 1.0, 2.0, 4.0, 8.0]
    assert all(0 <= wait <= cap for wait, cap in zip(sleeps, caps, strict=True))


def test_retries_a_network_error(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float]
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [httpx.ConnectError("refused"), httpx.Response(200, json=LEAGUES)]

    assert statpad.leagues.list_leagues().data == LEAGUES
    assert route.call_count == 2
    assert len(sleeps) == 1


def test_retries_a_timeout_then_raises_it(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float]
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = httpx.ReadTimeout("slow")

    with pytest.raises(httpx.ReadTimeout):
        statpad.leagues.list_leagues()

    assert route.call_count == 3


@pytest.mark.parametrize("status", [400, 401, 403, 404, 410, 502])
def test_does_not_retry_other_errors(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float], status: int
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [httpx.Response(status), httpx.Response(200, json=LEAGUES)]

    with pytest.raises(Exception, match=str(status)):
        statpad.leagues.list_leagues()

    assert route.call_count == 1
    assert sleeps == []


def test_retries_a_429_without_a_problem_body(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float]
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [httpx.Response(429, text="slow down"), httpx.Response(200, json=LEAGUES)]

    assert statpad.leagues.list_leagues().data == LEAGUES
    assert route.call_count == 2


@pytest.mark.parametrize("header", ["soon", "-1", "inf", ""])
def test_ignores_an_unusable_retry_after(
    api: respx.MockRouter, statpad: Statpad, sleeps: list[float], header: str
) -> None:
    route = api.get("/v1/leagues")
    route.side_effect = [
        problem(429, "rate_limited", {"Retry-After": header}),
        httpx.Response(200, json=LEAGUES),
    ]

    statpad.leagues.list_leagues()

    assert len(sleeps) == 1
    assert 0 <= sleeps[0] <= 0.5
