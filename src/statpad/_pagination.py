from __future__ import annotations

import inspect
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from typing import Any, ParamSpec, TypeVar, cast

from typing_extensions import TypedDict

from ._response import APIResponse

__all__ = ["CursorPage", "paginate", "paginate_async"]


class CursorPage(TypedDict):
    """Any list response that pages by cursor."""

    next_cursor: str | None


P = ParamSpec("P")
PageT = TypeVar("PageT", bound=CursorPage)


def paginate(
    operation: Callable[P, APIResponse[PageT]], *args: P.args, **kwargs: P.kwargs
) -> Iterator[PageT]:
    """Page through a cursor-paginated list.

    It calls `operation` with your arguments, then again with each page's `next_cursor` as
    `cursor` until it is None. It yields whole pages, because they carry sidecars (`teams`,
    `players`) and `seq`. The game changes feed pages by `after_seq` instead, so it isn't
    accepted here.

    Example::

        for page in paginate(statpad.teams.list_teams, "nba"):
            print(len(page["data"]))
    """
    call = cast("Callable[..., APIResponse[PageT]]", operation)
    params = _first_params(operation, kwargs)
    while True:
        page = call(*args, **params).data
        yield page
        cursor = page["next_cursor"]
        if cursor is None:
            return
        params["cursor"] = cursor


async def paginate_async(
    operation: Callable[P, Awaitable[APIResponse[PageT]]], *args: P.args, **kwargs: P.kwargs
) -> AsyncIterator[PageT]:
    """Page through a cursor-paginated list with `AsyncStatpad`. See `paginate`.

    Example::

        async for page in paginate_async(statpad.teams.list_teams, "nba"):
            print(len(page["data"]))
    """
    call = cast("Callable[..., Awaitable[APIResponse[PageT]]]", operation)
    params = _first_params(operation, kwargs)
    while True:
        page = (await call(*args, **params)).data
        yield page
        cursor = page["next_cursor"]
        if cursor is None:
            return
        params["cursor"] = cursor


def _first_params(operation: Callable[..., object], kwargs: Mapping[str, Any]) -> dict[str, Any]:
    if "cursor" not in inspect.signature(operation).parameters:
        name = getattr(operation, "__name__", repr(operation))
        raise TypeError(f"{name} doesn't page by cursor")
    if kwargs.get("if_none_match") is not None:
        raise TypeError("paginate can't send if_none_match, because a 304 has no next_cursor")
    return dict(kwargs)
