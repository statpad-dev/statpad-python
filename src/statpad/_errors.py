from __future__ import annotations

from typing import Any, cast

import httpx

from ._generated.models import ErrorCode

__all__ = [
    "BadRequestError",
    "ForbiddenError",
    "InternalError",
    "NotFoundError",
    "QuotaExhaustedError",
    "RateLimitedError",
    "ResyncRequiredError",
    "StatpadError",
    "UnauthorizedError",
    "UnavailableError",
]


class StatpadError(Exception):
    """A response the API didn't answer with data.

    That is any status other than 2xx and 304, read from its RFC 9457 problem body, or a 2xx
    response whose body isn't JSON. Branch on `code`, or catch the subclass for it, because
    codes are stable; `title` and `detail` are for people and can change.
    """

    status: int
    code: ErrorCode | None
    title: str
    detail: str | None
    type: str | None
    request_id: str | None
    retry_after: float | None
    """Seconds to wait before retrying, from the `Retry-After` header."""
    resets_at: str | None
    """With `quota_exhausted`, when the next period's allowance starts."""
    min_seq: int | None
    """With `resync_required`, the oldest seq the stream still holds."""
    response: httpx.Response
    body: dict[str, Any]
    """The problem body as parsed, or an empty dict when it wasn't a JSON object."""

    def __init__(self, response: httpx.Response, body: object) -> None:
        problem: dict[str, Any] = (
            dict(cast("dict[str, Any]", body)) if isinstance(body, dict) else {}
        )

        def text(key: str) -> str | None:
            value = problem.get(key)
            return value if isinstance(value, str) else None

        self.status = response.status_code
        self.code = cast("ErrorCode | None", text("code"))
        self.title = text("title") or response.reason_phrase or f"HTTP {response.status_code}"
        self.detail = text("detail")
        self.type = text("type")
        self.request_id = text("request_id")
        self.retry_after = retry_after_seconds(response)
        self.resets_at = text("resets_at")
        min_seq = problem.get("min_seq")
        self.min_seq = (
            min_seq if isinstance(min_seq, int) and not isinstance(min_seq, bool) else None
        )
        self.response = response
        self.body = problem
        code = f" {self.code}" if self.code else ""
        super().__init__(f"{self.status}{code}: {self.detail or self.title}")


class BadRequestError(StatpadError):
    """400 `bad_request`: a parameter is missing or invalid."""


class UnauthorizedError(StatpadError):
    """401 `unauthorized`: the API key is missing, unknown or revoked."""


class ForbiddenError(StatpadError):
    """403 `forbidden`: the plan doesn't cover this league or feature, or the league is unknown."""


class NotFoundError(StatpadError):
    """404 `not_found`: no such game, team, player or season in the league."""


class ResyncRequiredError(StatpadError):
    """410 `resync_required`: the changes feed no longer holds the position you asked for.

    Read the game again and continue from the `seq` it returns. `min_seq` is the oldest seq the
    feed still holds.
    """


class RateLimitedError(StatpadError):
    """429 `rate_limited`: requests came faster than the plan allows.

    The client retries these and raises only when its retries run out.
    """


class QuotaExhaustedError(StatpadError):
    """429 `quota_exhausted`: the account used this billing period's request allowance.

    The client never retries these. `resets_at` says when the next period starts.
    """


class InternalError(StatpadError):
    """500 `internal`: the API failed. The client retries these."""


class UnavailableError(StatpadError):
    """503 `unavailable`: the API is temporarily unavailable. The client retries these."""


ERRORS: dict[ErrorCode, type[StatpadError]] = {
    "bad_request": BadRequestError,
    "unauthorized": UnauthorizedError,
    "forbidden": ForbiddenError,
    "not_found": NotFoundError,
    "resync_required": ResyncRequiredError,
    "rate_limited": RateLimitedError,
    "quota_exhausted": QuotaExhaustedError,
    "internal": InternalError,
    "unavailable": UnavailableError,
}

STREAM_ONLY_CODES: frozenset[ErrorCode] = frozenset(
    {"invalid_resume", "slow_consumer", "too_many_subscriptions", "unknown_stream"}
)
"""Codes only the WebSocket stream sends. A REST response with one raises a plain StatpadError."""


def error_for(response: httpx.Response) -> StatpadError:
    try:
        body: object = response.json()
    except ValueError:
        body = None
    code = problem_code(body)
    cls = ERRORS.get(cast("ErrorCode", code), StatpadError) if code else StatpadError
    return cls(response, body)


def problem_code(body: object) -> str | None:
    if not isinstance(body, dict):
        return None
    code = cast("dict[str, object]", body).get("code")
    return code if isinstance(code, str) else None


def retry_after_seconds(response: httpx.Response) -> float | None:
    header = response.headers.get("Retry-After", "").strip()
    try:
        seconds = float(header)
    except ValueError:
        return None
    return seconds if 0 <= seconds < float("inf") else None
