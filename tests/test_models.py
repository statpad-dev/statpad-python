"""The generated TypedDicts must describe the real recorded responses exactly.

Pydantic validates each sample in strict mode and rejects keys the types don't declare, so a
missing, extra or mistyped field in the spec or the generator fails here.
"""

from __future__ import annotations

import json
from typing import Any, cast, get_args

import pytest
from pydantic import ConfigDict, TypeAdapter, ValidationError
from typing_extensions import is_typeddict

from statpad import types

from .conftest import SAMPLES, sample

for _name in types.__all__:
    _type = getattr(types, _name)
    if is_typeddict(_type):
        _type.__pydantic_config__ = ConfigDict(extra="forbid")

GAMES = [
    "nfl-bills-at-vikings",
    "nba-lakers-at-hawks",
    "epl-man-utd-aston-villa",
    "nhl-panthers-at-capitals",
]

CASES: list[tuple[str, Any]] = [
    ("leagues.json", types.LeagueList),
    *((f"{game}/game.json", types.GameDetail) for game in GAMES),
    *((f"{game}/plays.json", types.PlayList) for game in GAMES),
    *((f"{game}/boxscore.json", types.BoxScore) for game in GAMES),
    *((f"{game}/roster.json", types.GameRosterList) for game in GAMES),
    ("nfl-bills-at-vikings/game-live.json", types.GameDetail),
    ("nfl-bills-at-vikings/play-groups.json", types.PlayGroupList),
    ("ncaaf-arkansas-at-auburn/game.json", types.GameDetail),
    ("ncaaf-arkansas-at-auburn/play-groups.json", types.PlayGroupList),
]

PAYLOADS: dict[types.EntityType, Any] = {
    "game": types.Game,
    "live_state": types.LiveState,
    "team": types.Team,
    "venue": types.Venue,
    "season": types.Season,
    "season_week": types.SeasonWeek,
    "player": types.Player,
    "game_roster": types.GameRosterEntry,
    "play_group": types.PlayGroup,
    "play": types.Play,
    "player_game_stats": types.PlayerGameStats,
    "team_game_stats": types.TeamGameStats,
    "injury": types.Injury,
    "transaction": types.Transaction,
    "roster": types.RosterEntry,
    "depth_chart": types.DepthChart,
}
# The API publishes this one next. Move it into PAYLOADS once EntityType has it.
if "team_availability" in get_args(types.EntityType):
    PAYLOADS[cast(Any, "team_availability")] = vars(types)["TeamAvailability"]


@pytest.mark.parametrize(("name", "model"), CASES, ids=[name for name, _ in CASES])
def test_sample_matches_its_type(name: str, model: Any) -> None:
    data = sample(name)
    assert TypeAdapter(model).validate_python(data, strict=True) == data


def test_validation_catches_drift() -> None:
    game = sample("nfl-bills-at-vikings/game.json")
    adapter = TypeAdapter(types.GameDetail)
    without_seq = {key: value for key, value in game.items() if key != "seq"}
    for drifted in ({**game, "surprise": 1}, {**game, "seq": "1277"}, without_seq):
        with pytest.raises(ValidationError):
            adapter.validate_python(drifted, strict=True)


def test_samples_cover_every_sport_block() -> None:
    sports = {
        play_sport for game in GAMES for play_sport in _sport_blocks(sample(f"{game}/plays.json"))
    }
    assert sports == {"football", "basketball", "soccer", "hockey"}


def _sport_blocks(page: types.PlayList) -> set[str]:
    blocks = {"football", "soccer", "basketball", "hockey", "baseball"}
    return {key for play in page["data"] for key in blocks if play.get(key) is not None}


def test_change_payloads_match_their_entity_type() -> None:
    lines = (SAMPLES / "nfl-bills-at-vikings/changes.ndjson").read_text().splitlines()
    changes = TypeAdapter(list[types.Change]).validate_python(
        [json.loads(line) for line in lines], strict=True
    )
    assert len(changes) == len(lines) > 1000
    for change in changes:
        payload_type = (
            types.Tombstone if change["op"] == "delete" else PAYLOADS[change["entity_type"]]
        )
        TypeAdapter(payload_type).validate_python(change["payload"], strict=True)


def test_every_entity_type_has_a_payload_type() -> None:
    assert set(PAYLOADS) == set(get_args(types.EntityType))
