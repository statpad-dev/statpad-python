from __future__ import annotations

from typing import get_args

import httpx
import pytest
import respx

import statpad
from statpad import (
    BadRequestError,
    ForbiddenError,
    InternalError,
    NotFoundError,
    QuotaExhaustedError,
    RateLimitedError,
    ResyncRequiredError,
    Statpad,
    StatpadError,
    UnauthorizedError,
    UnavailableError,
)
from statpad._errors import ERRORS, STREAM_ONLY_CODES
from statpad.types import ErrorCode

from .conftest import NFL_GAME_ID, problem


def test_carries_every_problem_field_and_retry_after(api: respx.MockRouter) -> None:
    api.get("/v1/leagues").mock(
        return_value=problem(
            429,
            "quota_exhausted",
            {"Retry-After": "86400"},
            title="Quota exhausted",
            resets_at="2026-12-01T00:00:00Z",
        )
    )

    with pytest.raises(StatpadError) as caught:
        Statpad("sk_test").leagues.list_leagues()

    error = caught.value
    assert type(error) is QuotaExhaustedError
    assert str(error) == "429 quota_exhausted: detail for quota_exhausted"
    assert error.status == 429
    assert error.code == "quota_exhausted"
    assert error.title == "Quota exhausted"
    assert error.detail == "detail for quota_exhausted"
    assert error.type == "https://statpad.dev/docs/errors/quota_exhausted"
    assert error.request_id == "req_quota_exhausted"
    assert error.retry_after == 86400
    assert error.resets_at == "2026-12-01T00:00:00Z"
    assert error.min_seq is None
    assert error.body["code"] == "quota_exhausted"
    assert error.response.status_code == 429


def test_carries_min_seq_from_a_410_resync_required(
    api: respx.MockRouter, statpad: Statpad
) -> None:
    api.get(f"/v1/nfl/games/{NFL_GAME_ID}/changes").mock(
        return_value=problem(410, "resync_required", min_seq=1200)
    )

    with pytest.raises(ResyncRequiredError) as caught:
        statpad.changes.list_game_changes("nfl", NFL_GAME_ID, after_seq=40)

    assert (caught.value.status, caught.value.min_seq, caught.value.retry_after) == (
        410,
        1200,
        None,
    )


@pytest.mark.parametrize(
    ("status", "code", "error_type"),
    [
        (400, "bad_request", BadRequestError),
        (401, "unauthorized", UnauthorizedError),
        (403, "forbidden", ForbiddenError),
        (404, "not_found", NotFoundError),
        (410, "resync_required", ResyncRequiredError),
        (429, "rate_limited", RateLimitedError),
        (429, "quota_exhausted", QuotaExhaustedError),
        (500, "internal", InternalError),
        (503, "unavailable", UnavailableError),
    ],
)
def test_raises_the_class_for_each_code(
    api: respx.MockRouter,
    sleeps: list[float],
    status: int,
    code: str,
    error_type: type[StatpadError],
) -> None:
    api.get(f"/v1/nfl/games/{NFL_GAME_ID}").mock(return_value=problem(status, code))

    with pytest.raises(error_type) as caught:
        Statpad("sk_test", max_retries=0).games.get_game("nfl", NFL_GAME_ID)

    assert type(caught.value) is error_type
    assert caught.value.code == code


def test_every_error_code_has_a_class_or_is_stream_only() -> None:
    codes = set(get_args(ErrorCode))
    assert set(ERRORS) | STREAM_ONLY_CODES == codes
    assert not set(ERRORS) & STREAM_ONLY_CODES
    for error_type in ERRORS.values():
        assert getattr(statpad, error_type.__name__) is error_type


def test_a_stream_only_code_raises_the_base_class(api: respx.MockRouter, statpad: Statpad) -> None:
    api.get("/v1/leagues").mock(return_value=problem(400, "unknown_stream"))

    with pytest.raises(StatpadError) as caught:
        statpad.leagues.list_leagues()

    assert type(caught.value) is StatpadError
    assert caught.value.code == "unknown_stream"


def test_falls_back_to_the_status_line_for_a_body_that_is_not_a_problem(
    api: respx.MockRouter, statpad: Statpad
) -> None:
    api.get("/v1/leagues").respond(
        502, text="<html>bad gateway</html>", headers={"Content-Type": "text/html"}
    )

    with pytest.raises(StatpadError) as caught:
        statpad.leagues.list_leagues()

    error = caught.value
    assert type(error) is StatpadError
    assert (error.status, error.code, error.title, str(error)) == (
        502,
        None,
        "Bad Gateway",
        "502: Bad Gateway",
    )
    assert error.body == {}


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [
        ("text/html", "Content-Type text/html"),
        ("application/json", "Content-Type application/json"),
        (None, "no Content-Type"),
    ],
)
def test_raises_for_a_200_whose_body_is_not_json(
    api: respx.MockRouter, statpad: Statpad, content_type: str | None, expected: str
) -> None:
    headers = {"Content-Type": content_type} if content_type else {}
    api.get("/v1/leagues").mock(
        return_value=httpx.Response(
            200, content=b"<!DOCTYPE html><html>Sign in to the Wi-Fi</html>", headers=headers
        )
    )

    with pytest.raises(StatpadError) as caught:
        statpad.leagues.list_leagues()

    error = caught.value
    assert (error.status, error.code, error.title) == (200, None, "Response body is not JSON")
    assert f"got {expected}" in str(error)
