"""The generated operation groups must cover the spec the package ships with."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from typing import Any

import pytest
import respx
import yaml

from statpad import AsyncStatpad, Statpad

from .conftest import sent

SPEC: dict[str, Any] = yaml.safe_load((Path(__file__).parent.parent / "openapi.yaml").read_text())
OPERATIONS = [
    (tag, op["operationId"])
    for item in SPEC["paths"].values()
    for method, op in item.items()
    if method != "parameters"
    for tag in op["tags"]
]
WRITES = [
    (path, method, op)
    for path, item in SPEC["paths"].items()
    for method, op in item.items()
    if method not in ("parameters", "get")
]
TYPESCRIPT_GROUPS = {
    "leagues",
    "games",
    "play_by_play",
    "statistics",
    "teams",
    "players",
    "league_news",
    "changes",
    "webhooks",
}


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
    assert groups <= TYPESCRIPT_GROUPS
    assert TYPESCRIPT_GROUPS - groups <= {"webhooks"}


@pytest.mark.parametrize(
    ("path", "method", "op"), WRITES, ids=[op["operationId"] for _, _, op in WRITES]
)
def test_every_write_sends_its_method_and_body(
    api: respx.MockRouter, statpad: Statpad, path: str, method: str, op: dict[str, Any]
) -> None:
    names = re.findall(r"{(\w+)}", path)
    route = api.route(method=method.upper(), path=re.sub(r"{(\w+)}", r"id-\1", path))
    codes = sorted(code for code in op["responses"] if code.startswith("2"))
    with_content = [code for code in codes if "content" in op["responses"][code]]
    status = int(with_content[0] if with_content else codes[0])
    payload = {"id": "id-1"}
    if with_content:
        route.respond(status, json=payload)
    else:
        route.respond(status)
    kwargs: dict[str, Any] = {"body": {"probe": True}} if "requestBody" in op else {}

    group = getattr(statpad, snake(op["tags"][0]))
    result = getattr(group, snake(op["operationId"]))(*(f"id-{n}" for n in names), **kwargs)

    request = sent(route)[-1]
    assert request.method == method.upper()
    assert f"`{method.upper()} {path}`" in (getattr(group, snake(op["operationId"])).__doc__ or "")
    if "requestBody" in op:
        assert request.headers["Content-Type"] == "application/json"
        assert json.loads(request.content) == {"probe": True}
    else:
        assert request.content == b""
    assert result.status_code == status
    assert result.data == (payload if with_content else None)
