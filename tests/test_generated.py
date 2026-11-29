"""The generated operation groups must cover the spec the package ships with."""

from __future__ import annotations

import inspect
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from statpad import AsyncStatpad, Statpad

SPEC: dict[str, Any] = yaml.safe_load((Path(__file__).parent.parent / "openapi.yaml").read_text())
OPERATIONS = [
    (tag, op["operationId"])
    for item in SPEC["paths"].values()
    for method, op in item.items()
    if method != "parameters"
    for tag in op["tags"]
]


def snake(name: str) -> str:
    return re.sub(r"[^0-9a-zA-Z]+|(?<=[a-z0-9])(?=[A-Z])", "_", name).strip("_").lower()


@pytest.mark.parametrize(("tag", "operation_id"), OPERATIONS)
def test_every_operation_has_a_sync_and_an_async_method(tag: str, operation_id: str) -> None:
    sync = getattr(getattr(Statpad("sk_test"), snake(tag)), snake(operation_id))
    asynchronous = getattr(getattr(AsyncStatpad("sk_test"), snake(tag)), snake(operation_id))

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(asynchronous)
    assert inspect.signature(sync) == inspect.signature(asynchronous)
    assert operation_id in (sync.__doc__ or "")


def test_the_operation_list_matches_the_typescript_sdk() -> None:
    groups = {snake(tag) for tag, _ in OPERATIONS}
    assert groups == {
        "leagues",
        "games",
        "play_by_play",
        "statistics",
        "teams",
        "players",
        "league_news",
        "changes",
    }
    assert len({operation_id for _, operation_id in OPERATIONS}) == 18
