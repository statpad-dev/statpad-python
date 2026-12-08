from __future__ import annotations

from typing import Literal, cast

import pytest

from statpad import period_label
from statpad.types import GameDetail, League, LeagueList

from .conftest import NFL_GAME, sample

LEAGUES: dict[str, League] = {
    league["alias"]: league for league in cast(LeagueList, sample("leagues.json"))["data"]
}


def labels(alias: str, game_type: Literal["regular", "playoff"], periods: int) -> list[str | None]:
    return [
        period_label(
            LEAGUES[alias], {"game_type": game_type}, {"period": period, "period_half": None}
        )
        for period in range(1, periods + 1)
    ]


@pytest.mark.parametrize(
    ("alias", "game_type", "expected"),
    [
        ("epl", "regular", ["1st half", "2nd half", "Extra time", "Extra time", "Penalties"]),
        (
            "nba",
            "regular",
            ["1st quarter", "2nd quarter", "3rd quarter", "4th quarter", "OT", "2OT"],
        ),
        ("ncaab", "regular", ["1st half", "2nd half", "OT", "2OT"]),
        ("nfl", "regular", ["1st quarter", "2nd quarter", "3rd quarter", "4th quarter", "OT"]),
        ("nhl", "regular", ["1st period", "2nd period", "3rd period", "OT", "Shootout"]),
        ("nhl", "playoff", ["1st period", "2nd period", "3rd period", "OT", "2OT", "3OT"]),
    ],
)
def test_labels_each_period(
    alias: str, game_type: Literal["regular", "playoff"], expected: list[str]
) -> None:
    assert labels(alias, game_type, len(expected)) == expected


@pytest.mark.parametrize(
    ("period", "half", "expected"),
    [
        (1, "top", "Top 1st"),
        (2, "bottom", "Bottom 2nd"),
        (3, "top", "Top 3rd"),
        (9, "bottom", "Bottom 9th"),
        (11, "top", "Top 11th"),
        (12, "bottom", "Bottom 12th"),
        (13, "top", "Top 13th"),
        (21, "top", "Top 21st"),
    ],
)
def test_labels_baseball_innings(
    period: int, half: Literal["top", "bottom"], expected: str
) -> None:
    label = period_label(
        LEAGUES["mlb"], {"game_type": "regular"}, {"period": period, "period_half": half}
    )
    assert label == expected


@pytest.mark.parametrize("alias", sorted(LEAGUES))
def test_null_period_has_no_label(alias: str) -> None:
    label = period_label(
        LEAGUES[alias], {"game_type": "regular"}, {"period": None, "period_half": None}
    )
    assert label is None


def test_accepts_the_full_game_and_live_state() -> None:
    body: GameDetail = sample(f"{NFL_GAME}/game-live.json")
    live = body["live_state"]
    assert live is not None
    assert period_label(LEAGUES["nfl"], body["game"], live) == "4th quarter"
