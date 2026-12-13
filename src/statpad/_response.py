from __future__ import annotations

from dataclasses import dataclass, field
from typing import Generic, TypeVar

import httpx

T = TypeVar("T")


@dataclass(frozen=True)
class RateLimit:
    """Your plan's allowance and what is left of it.

    It comes from the `RateLimit-Policy` header (`q` requests per `w` seconds)
    and the `RateLimit` header (`r` requests left, `t` seconds until the period
    resets). A field is None when its header or parameter is missing.
    """

    limit: int | None
    window: int | None
    remaining: int | None
    reset: int | None

    @classmethod
    def from_headers(cls, headers: httpx.Headers) -> RateLimit | None:
        policy = _parameters(headers.get("RateLimit-Policy"))
        current = _parameters(headers.get("RateLimit"))
        if not policy and not current:
            return None
        return cls(
            limit=policy.get("q"),
            window=policy.get("w"),
            remaining=current.get("r"),
            reset=current.get("t"),
        )


def _parameters(header: str | None) -> dict[str, int]:
    if not header:
        return {}
    parameters: dict[str, int] = {}
    for item in header.split(";")[1:]:
        key, _, value = item.strip().partition("=")
        try:
            parameters[key] = int(value)
        except ValueError:
            continue
    return parameters


@dataclass(frozen=True)
class APIResponse(Generic[T]):
    """What every operation returns: the parsed body and the raw HTTP response.

    `data` is None after a 304, which the API sends when a request's `if_none_match`
    still matches, and after a 204, which has no body. The operations that take
    `if_none_match` type `data` as optional when you pass it, and those answering 204 type
    it as None.
    """

    data: T = field(repr=False)
    response: httpx.Response

    @property
    def status_code(self) -> int:
        return self.response.status_code

    @property
    def headers(self) -> httpx.Headers:
        return self.response.headers

    @property
    def etag(self) -> str | None:
        """The `ETag` header, to send back later as `if_none_match`."""
        etag: str | None = self.response.headers.get("ETag")
        return etag

    @property
    def not_modified(self) -> bool:
        """Whether the API answered 304 because `if_none_match` still matched."""
        return self.response.status_code == 304

    @property
    def rate_limit(self) -> RateLimit | None:
        return RateLimit.from_headers(self.response.headers)
