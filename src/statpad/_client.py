from __future__ import annotations

import datetime
import itertools
import os
import random
import time
from collections.abc import Mapping
from types import TracebackType
from typing import Any, Final
from urllib.parse import quote

import anyio
import httpx

from ._errors import StatpadError, error_for, problem_code, retry_after_seconds
from ._generated.resources import AsyncGroups, SyncGroups
from ._response import APIResponse
from ._version import __version__

__all__ = ["DEFAULT_BASE_URL", "DEFAULT_MAX_RETRIES", "DEFAULT_TIMEOUT", "AsyncStatpad", "Statpad"]

DEFAULT_BASE_URL: Final = "https://api.statpad.dev"
DEFAULT_TIMEOUT: Final = httpx.Timeout(30.0, connect=10.0)
DEFAULT_MAX_RETRIES: Final = 2

Timeout = float | httpx.Timeout | None
QueryValue = str | int | float | bool | datetime.date | None


class _NotGiven:
    def __repr__(self) -> str:
        return "NOT_GIVEN"


_NOT_GIVEN: Final = _NotGiven()


class _Base:
    api_key: str
    base_url: str
    timeout: Timeout
    max_retries: int

    def _configure(
        self, api_key: str | None, base_url: str, timeout: Timeout, max_retries: int
    ) -> None:
        if api_key is None:
            api_key = os.environ.get("STATPAD_API_KEY")
        if not api_key:
            raise ValueError(
                "Pass api_key, or set the STATPAD_API_KEY environment variable, "
                "to an API key from the Keys page of your Statpad account."
            )
        if type(max_retries) is not int or max_retries < 0:
            raise ValueError(f"max_retries must be a non-negative integer, got {max_retries!r}")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

    def __repr__(self) -> str:
        return f"{type(self).__name__}(base_url={self.base_url!r})"

    def _build_request(
        self,
        http: httpx.Client | httpx.AsyncClient,
        method: str,
        path: str,
        *,
        path_params: Mapping[str, object] | None,
        query: Mapping[str, QueryValue] | None,
        body: object | None,
        if_none_match: str | None,
    ) -> httpx.Request:
        if path_params:
            path = path.format_map({k: quote(str(v), safe="") for k, v in path_params.items()})
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "User-Agent": f"statpad-python/{__version__}",
        }
        if if_none_match is not None:
            headers["If-None-Match"] = if_none_match
        params = {k: _query_value(v) for k, v in (query or {}).items() if v is not None}
        return http.build_request(
            method.upper(),
            self.base_url + path,
            params=params,
            headers=headers,
            json=body,
            timeout=self.timeout,
        )

    def _retry_delay(
        self, response: httpx.Response, attempt: int, idempotent: bool
    ) -> float | None:
        if attempt >= self.max_retries or not _is_retryable(response, idempotent):
            return None
        retry_after = retry_after_seconds(response)
        return _backoff(attempt) if retry_after is None else retry_after


class Statpad(SyncGroups, _Base):
    """The Statpad API client. Each attribute groups the operations of one API tag.

    Call Statpad from your server: a key shipped to a browser or app is readable by anyone.

    Example::

        from statpad import Statpad

        with Statpad() as statpad:  # reads STATPAD_API_KEY
            page = statpad.games.list_games("nba", date="2026-11-12").data
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: Timeout = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        http_client: httpx.Client | None = None,
    ) -> None:
        """Create a client.

        Args:
            api_key: Your API key, sent as `Authorization: Bearer <key>`. Defaults to the
                `STATPAD_API_KEY` environment variable.
            base_url: The API's address.
            timeout: Seconds, or an `httpx.Timeout`, for each attempt. None waits forever.
            max_retries: How many times to retry a 429 `rate_limited`, a 503, and for a GET a
                500 or any network error, including a timeout. A write retries a network error
                only when the request never reached the API. 0 turns retries off.
            http_client: An `httpx.Client` to send requests through, for proxies, event hooks or
                tests. The Statpad client doesn't close a client you pass.
        """
        self._configure(api_key, base_url, timeout, max_retries)
        self._owns_http = http_client is None
        self._http = http_client if http_client is not None else httpx.Client()
        self._bind_groups(self)

    @property
    def http_client(self) -> httpx.Client:
        """The underlying `httpx.Client`."""
        return self._http

    def with_options(
        self, *, timeout: Timeout | _NotGiven = _NOT_GIVEN, max_retries: int | None = None
    ) -> Statpad:
        """Return a copy with a different timeout or retry limit that shares this connection pool.

        Example::

            statpad.with_options(timeout=5).games.get_game("nfl", game_id)
        """
        return Statpad(
            self.api_key,
            base_url=self.base_url,
            timeout=self.timeout if isinstance(timeout, _NotGiven) else timeout,
            max_retries=self.max_retries if max_retries is None else max_retries,
            http_client=self._http,
        )

    def get(
        self,
        path: str,
        *,
        path_params: Mapping[str, object] | None = None,
        query: Mapping[str, QueryValue] | None = None,
        if_none_match: str | None = None,
    ) -> APIResponse[Any]:
        """Send a GET to an API path, with the client's key, retries and errors.

        Every read method calls this. Use it directly for an endpoint this version of the
        package doesn't have a method for yet. `{name}` placeholders in `path` are filled from
        `path_params`, and query values that are None are left out.
        """
        return self.request(
            "GET", path, path_params=path_params, query=query, if_none_match=if_none_match
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        path_params: Mapping[str, object] | None = None,
        query: Mapping[str, QueryValue] | None = None,
        body: object | None = None,
        if_none_match: str | None = None,
    ) -> APIResponse[Any]:
        """Send a request to an API path, with the client's key, retries and errors.

        Every write method calls this. It takes the arguments of `get`, plus the HTTP method and
        a `body` sent as JSON. A write isn't retried after a 500 or after a network error that
        may have reached the API, because the API may have made the change. A 204 returns
        `data` as None.
        """
        idempotent = method.upper() == "GET"
        request = self._build_request(
            self._http,
            method,
            path,
            path_params=path_params,
            query=query,
            body=body,
            if_none_match=if_none_match,
        )
        for attempt in itertools.count():
            try:
                response = self._http.send(request)
            except httpx.TransportError as error:
                if attempt >= self.max_retries or not _may_resend(error, idempotent):
                    raise
                _sleep(_backoff(attempt))
                continue
            delay = self._retry_delay(response, attempt, idempotent)
            if delay is None:
                return _result(response)
            _sleep(delay)
        raise AssertionError("unreachable")

    def close(self) -> None:
        """Close the connection pool, unless you passed your own `http_client`."""
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> Statpad:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class AsyncStatpad(AsyncGroups, _Base):
    """The asyncio and Trio client. It takes the same options as `Statpad`.

    Example::

        from statpad import AsyncStatpad

        async with AsyncStatpad() as statpad:  # reads STATPAD_API_KEY
            page = (await statpad.games.list_games("nba", date="2026-11-12")).data
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: Timeout = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        """Create a client. The arguments are those of `Statpad`, with an `httpx.AsyncClient`."""
        self._configure(api_key, base_url, timeout, max_retries)
        self._owns_http = http_client is None
        self._http = http_client if http_client is not None else httpx.AsyncClient()
        self._bind_groups(self)

    @property
    def http_client(self) -> httpx.AsyncClient:
        """The underlying `httpx.AsyncClient`."""
        return self._http

    def with_options(
        self, *, timeout: Timeout | _NotGiven = _NOT_GIVEN, max_retries: int | None = None
    ) -> AsyncStatpad:
        """Return a copy with a different timeout or retry limit, sharing the connection pool."""
        return AsyncStatpad(
            self.api_key,
            base_url=self.base_url,
            timeout=self.timeout if isinstance(timeout, _NotGiven) else timeout,
            max_retries=self.max_retries if max_retries is None else max_retries,
            http_client=self._http,
        )

    async def get(
        self,
        path: str,
        *,
        path_params: Mapping[str, object] | None = None,
        query: Mapping[str, QueryValue] | None = None,
        if_none_match: str | None = None,
    ) -> APIResponse[Any]:
        """Send a GET to an API path, with the client's key, retries and errors.

        See `Statpad.get`.
        """
        return await self.request(
            "GET", path, path_params=path_params, query=query, if_none_match=if_none_match
        )

    async def request(
        self,
        method: str,
        path: str,
        *,
        path_params: Mapping[str, object] | None = None,
        query: Mapping[str, QueryValue] | None = None,
        body: object | None = None,
        if_none_match: str | None = None,
    ) -> APIResponse[Any]:
        """Send a request to an API path, with the client's key, retries and errors.

        See `Statpad.request`.
        """
        idempotent = method.upper() == "GET"
        request = self._build_request(
            self._http,
            method,
            path,
            path_params=path_params,
            query=query,
            body=body,
            if_none_match=if_none_match,
        )
        for attempt in itertools.count():
            try:
                response = await self._http.send(request)
            except httpx.TransportError as error:
                if attempt >= self.max_retries or not _may_resend(error, idempotent):
                    raise
                await _async_sleep(_backoff(attempt))
                continue
            delay = self._retry_delay(response, attempt, idempotent)
            if delay is None:
                return _result(response)
            await _async_sleep(delay)
        raise AssertionError("unreachable")

    async def close(self) -> None:
        """Close the connection pool, unless you passed your own `http_client`."""
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> AsyncStatpad:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()


def _query_value(value: str | int | float | bool | datetime.date) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                f"datetime {value.isoformat()} needs a time zone, such as datetime.UTC"
            )
        return value.isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return str(value)


def _is_retryable(response: httpx.Response, idempotent: bool) -> bool:
    # A proxy can answer 503 or 429 after the API already made a write's change, so only a GET is
    # retried on a response.
    if not idempotent:
        return False
    if response.status_code in (500, 503):
        return True
    if response.status_code != 429:
        return False
    try:
        problem: object = response.json()
    except ValueError:
        return True
    return problem_code(problem) != "quota_exhausted"


def _may_resend(error: httpx.TransportError, idempotent: bool) -> bool:
    return idempotent or isinstance(
        error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
    )


def _result(response: httpx.Response) -> APIResponse[Any]:
    if response.status_code in (204, 304):
        return APIResponse(None, response)
    if not response.is_success:
        raise error_for(response)
    try:
        data: Any = response.json()
    except ValueError:
        content_type = response.headers.get("Content-Type")
        got = f"Content-Type {content_type}" if content_type else "no Content-Type"
        raise StatpadError(
            response,
            {
                "title": "Response body is not JSON",
                "detail": f"Expected a JSON body, got {got}. A proxy or captive portal may have "
                "answered instead of the API.",
            },
        ) from None
    return APIResponse(data, response)


def _backoff(attempt: int) -> float:
    return random.random() * min(8.0, 0.5 * 2.0**attempt)


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


async def _async_sleep(seconds: float) -> None:
    await anyio.sleep(seconds)
