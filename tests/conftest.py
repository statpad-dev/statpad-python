from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import respx

from statpad import AsyncStatpad, Statpad

SAMPLES = Path(__file__).parent / "samples"
BASE_URL = "https://api.statpad.dev"
NFL_GAME = "nfl-bills-at-vikings"
NFL_GAME_ID = "01a1d60f-67be-7bdd-83f4-53286521d9bb"


def sample(name: str) -> Any:
    """A recorded API response from https://statpad.dev/samples/."""
    return json.loads((SAMPLES / name).read_text())


def problem(
    status: int, code: str, headers: dict[str, str] | None = None, **extra: Any
) -> httpx.Response:
    body = {
        "type": f"https://statpad.dev/docs/errors/{code}",
        "title": code,
        "status": status,
        "code": code,
        "detail": f"detail for {code}",
        "request_id": f"req_{code}",
        **extra,
    }
    return httpx.Response(
        status,
        json=body,
        headers={"Content-Type": "application/problem+json", **(headers or {})},
    )


def sent(route: respx.Route) -> list[httpx.Request]:
    """The requests a mocked route received, oldest first."""
    calls = cast("list[respx.models.Call]", route.calls)
    return [call.request for call in calls]


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Records the client's retry waits instead of sleeping."""
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr("statpad._client._sleep", waits.append)
    monkeypatch.setattr("statpad._client._async_sleep", record)
    return waits


@pytest.fixture
def api() -> Iterator[respx.MockRouter]:
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as router:
        yield router


@pytest.fixture
def statpad(sleeps: list[float]) -> Iterator[Statpad]:
    with Statpad("sk_test") as client:
        yield client


@pytest.fixture
async def async_statpad(sleeps: list[float]) -> AsyncIterator[AsyncStatpad]:
    async with AsyncStatpad("sk_test") as client:
        yield client


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
