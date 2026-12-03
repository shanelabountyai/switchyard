"""Shared builders for the HTTP tests. Everything is illustrative and uses only fake providers."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from werkzeug.test import Client, TestResponse

from switchyard.clock import FakeClock
from switchyard.models import RoutingPolicy, TeamConfig, Trace
from switchyard.money import format_usd
from switchyard.providers.fake import ScriptWindow
from switchyard.server.app import CHAT_PATH, create_app
from switchyard.server.mapping import (
    H_APP,
    H_FAKE_INPUT,
    H_FAKE_OUTPUT,
    H_REQUEST_ID,
    H_TASK_CLASS,
    H_TEAM,
    H_USE_CASE,
    HTTP_STATUS,
)
from switchyard.server.wiring import Gateway, ProviderWrapper, build_gateway
from tests.helpers import START_MS, catalog, policy, team

Headers = list[tuple[str, str]]


def triage(
    request_id: str | None,
    *,
    team_name: str = "support",
    fake_input: int | None = 400,
    max_tokens: int = 50,
    fake_output: int | None = 12,
    content: str = "Illustrative ticket text",
    extra_headers: Sequence[tuple[str, str]] = (),
    extra_body: Mapping[str, Any] | None = None,
) -> tuple[Headers, bytes]:
    """The triage request of WE-01 (support / helpdesk / triage / classify) as headers and a body."""
    headers: Headers = [
        (H_TEAM, team_name),
        (H_APP, "helpdesk"),
        (H_USE_CASE, "triage"),
        (H_TASK_CLASS, "classify"),
    ]
    if request_id is not None:
        headers.append((H_REQUEST_ID, request_id))
    if fake_input is not None:
        headers.append((H_FAKE_INPUT, str(fake_input)))
    if fake_output is not None:
        headers.append((H_FAKE_OUTPUT, str(fake_output)))
    headers.extend(extra_headers)
    body: dict[str, Any] = {"messages": [{"role": "user", "content": content}], "max_tokens": max_tokens}
    body.update(extra_body or {})
    return headers, json.dumps(body).encode("utf-8")


def gateway(
    *,
    teams: Mapping[str, TeamConfig] | None = None,
    scripts: Mapping[str, Sequence[ScriptWindow]] | None = None,
    the_policy: RoutingPolicy | None = None,
    data_dir: Path | None = None,
    fake_controls: bool = True,
    wrap_providers: ProviderWrapper | None = None,
    opening: Sequence[tuple[str, int, str]] = (),
    start_ms: int = START_MS,
) -> tuple[Gateway, FakeClock]:
    clock = FakeClock(start_ms)
    gw = build_gateway(
        the_policy or policy(),
        catalog(),
        teams if teams is not None else {"support": team(), "marketing": team(), "legal": team()},
        scripts or {},
        clock,
        data_dir=data_dir,
        fake_controls=fake_controls,
        opening=opening,
        wrap_providers=wrap_providers,
    )
    return gw, clock


def client(gw: Gateway) -> Client:
    return Client(create_app(gw))


def post(c: Client, request: tuple[Headers, bytes]) -> TestResponse:
    headers, body = request
    return c.post(CHAT_PATH, headers=headers, data=body)


def body_of(response: TestResponse) -> dict[str, Any]:
    data = json.loads(response.get_data())
    assert isinstance(data, dict)
    return data


def assert_projection(body: Mapping[str, Any], trace: Trace) -> None:
    """The response fields section 5.4 lists under "projection" equal the trace."""
    block = body["switchyard"]
    assert block["request_id"] == trace.request_id
    assert block["status"] == trace.status.value
    assert block["rule_id"] == (trace.route.rule_id if trace.route else "")
    assert block["chain"] == (list(trace.route.chain) if trace.route else [])
    assert block["cache"] == trace.cache.value
    assert block["flags"] == list(trace.flags)
    assert block["attempts"] == len(trace.attempts)
    assert block["cost_micro"] == trace.cost_micro
    assert block["avoided_micro"] == trace.avoided_micro
    assert block["model_hint"] == trace.model_hint
    assert block["config_version"] == trace.config_version
    assert block["fakes_only"] is True and block["illustrative"] is True
    assert body["cost_usd"] == format_usd(trace.cost_micro)
    assert body["latency_ms"] == trace.finished_ms - trace.arrived_ms


def assert_status(code: int, trace: Trace) -> None:
    assert code == HTTP_STATUS[trace.status], (code, trace.status)


def walk(value: object) -> list[object]:
    """Every value inside a parsed JSON document, iteratively."""
    out: list[object] = []
    stack = [value]
    while stack:
        item = stack.pop()
        out.append(item)
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return out
