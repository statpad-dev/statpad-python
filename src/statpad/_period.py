from __future__ import annotations

from typing import Literal

from typing_extensions import TypedDict

from ._generated.models import PeriodHalf, Sport

__all__ = ["period_label"]


class _League(TypedDict):
    sport: Sport
    period_kind: Literal["quarter", "half", "inning", "period"]
    regulation_periods: int


class _Game(TypedDict):
    game_type: Literal["regular", "playoff", "preseason", "exhibition", "allstar"]


class _LiveState(TypedDict):
    period: int | None
    period_half: PeriodHalf | None


_SUFFIXES = {1: "st", 2: "nd", 3: "rd"}


def _ordinal(n: int) -> str:
    suffix = "th" if n % 100 in (11, 12, 13) else _SUFFIXES.get(n % 10, "th")
    return f"{n}{suffix}"


def period_label(league: _League, game: _Game, live: _LiveState) -> str | None:
    """The display label for a live state's period, such as ``2nd quarter``, ``Top 9th``,
    ``OT`` or ``Shootout``, or None when the period is null.

    It takes the league from ``list_leagues``, the game and its live state, or any dicts with
    the keys it reads.

    Example::

        period_label(league, game, live_state)  # "4th quarter"
    """
    period = live["period"]
    if period is None:
        return None
    if league["sport"] == "baseball":
        half = "Top" if live["period_half"] == "top" else "Bottom"
        return f"{half} {_ordinal(period)}"
    if period <= league["regulation_periods"]:
        return f"{_ordinal(period)} {league['period_kind']}"
    if league["sport"] == "soccer":
        return "Penalties" if period == 5 else "Extra time"
    if league["sport"] == "hockey" and period == 5 and game["game_type"] != "playoff":
        return "Shootout"
    overtime = period - league["regulation_periods"]
    return "OT" if overtime == 1 else f"{overtime}OT"
