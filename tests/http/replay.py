"""Replay a golden case through HTTP (PHASE-2-PLAN.md section 8). Test-only.

For a sequential case it builds the same engine ``run_case`` builds, with a ``FakeClock``, via
``wiring.build_gateway(..., fake_controls=True)`` into a temporary data directory, wraps it in
``create_app(gateway)``, and for each request advances the clock to the arrival time and posts through
``werkzeug.test.Client``. Requests carry no ``model`` field, so ``model_hint`` is ``""`` on both sides.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from werkzeug.test import Client, TestResponse

from switchyard.cases import (
    CaseError,
    CaseResult,
    LoadedCase,
    SequentialCase,
    _check_end,
    _check_request,
)
from switchyard.clock import FakeClock
from switchyard.ledger import Ledger
from switchyard.models import BreakerState, ReportRow, Trace
from switchyard.report import daily_rows
from switchyard.server.app import CHAT_PATH, create_app
from switchyard.server.mapping import (
    H_APP,
    H_DATA_TAGS,
    H_FAKE_INPUT,
    H_FAKE_OUTPUT,
    H_MAX_COST,
    H_MAX_LATENCY,
    H_REQUEST_ID,
    H_TASK_CLASS,
    H_TEAM,
    H_USE_CASE,
)
from switchyard.server.wiring import LEDGER_FILE, TRACES_FILE, Gateway, ProviderWrapper, build_gateway
from switchyard.trace import Difference, reconcile, to_jsonl

Headers = list[tuple[str, str]]


def to_http(raw: Mapping[str, Any], fake_output_tokens: int | None = None) -> tuple[Headers, bytes]:
    """A case file's raw request as HTTP headers and a body: the inverse of ``map_request``."""
    headers: Headers = [
        (H_TEAM, raw["team"]),
        (H_APP, raw["app"]),
        (H_USE_CASE, raw["use_case"]),
        (H_TASK_CLASS, raw["task_class"]),
        (H_REQUEST_ID, raw["request_id"]),
        (H_FAKE_INPUT, str(raw["input_tokens"])),
    ]
    tags = raw.get("data_tags") or []
    if tags:
        headers.append((H_DATA_TAGS, ",".join(tags)))
    if raw.get("max_latency_ms") is not None:
        headers.append((H_MAX_LATENCY, str(raw["max_latency_ms"])))
    if raw.get("max_cost_micro") is not None:
        headers.append((H_MAX_COST, str(raw["max_cost_micro"])))
    if fake_output_tokens is not None:
        headers.append((H_FAKE_OUTPUT, str(fake_output_tokens)))
    obj = {"messages": list(raw["messages"]), "max_tokens": raw["max_output_tokens"]}
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    if "temperature" in raw:
        # The engine's decimal string is written back as a JSON number literal (section 5.3).
        text = text[:-1] + ', "temperature": ' + raw["temperature"] + "}"
    return headers, text.encode("utf-8")


def post(client: Client, headers: Headers, body: bytes) -> TestResponse:
    return client.post(CHAT_PATH, headers=headers, data=body)


@dataclass
class Exchange:
    we: str
    status_code: int
    body: dict[str, Any]
    raw_body: bytes
    request_id_header: str | None


@dataclass
class HttpResult:
    gateway: Gateway
    exchanges: list[Exchange]
    traces_file: str
    ledger_file: str
    check: CaseResult
    traces: list[Trace] = field(default_factory=list)
    breakers: dict[str, BreakerState] = field(default_factory=dict)
    cache_sizes: dict[str, int] = field(default_factory=dict)
    differences: list[Difference] = field(default_factory=list)
    report_rows: list[ReportRow] | None = None

    @property
    def ledger(self) -> Ledger:
        return self.gateway.engine.ledger


def build_case_gateway(
    loaded: LoadedCase,
    data_dir: Path | None,
    *,
    wrap_providers: ProviderWrapper | None = None,
) -> tuple[Gateway, FakeClock]:
    case = loaded.case
    assert loaded.policy is not None
    clock = FakeClock(loaded.start_ms)
    scripts = case.scripts if isinstance(case, SequentialCase) else {}
    gateway = build_gateway(
        loaded.policy,
        loaded.catalog,
        loaded.teams,
        scripts,
        clock,
        data_dir=data_dir,
        fake_controls=True,
        opening=[(o.team, o.amount_micro, o.memo) for o in case.opening],
        wrap_providers=wrap_providers,
    )
    return gateway, clock


def replay_case(loaded: LoadedCase, data_dir: Path) -> HttpResult:
    """Replay a sequential case over HTTP, checking every ``expect`` block on the HTTP run as it goes."""
    case = loaded.case
    assert isinstance(case, SequentialCase)
    gateway, clock = build_case_gateway(loaded, data_dir)
    client = Client(create_app(gateway))
    engine = gateway.engine
    check = CaseResult(loaded=loaded, ledger=engine.ledger)
    exchanges: list[Exchange] = []
    for item in case.requests:
        arrival = loaded.start_ms + item.at_ms
        if arrival < clock.now_ms():
            raise CaseError(f"{loaded.path}: {item.we}: arrives before the previous request finished")
        clock.advance_to(arrival)
        headers, body = to_http(item.request, item.fake_output_tokens)
        before = len(engine.traces)
        response = post(client, headers, body)
        assert len(engine.traces) == before + 1, f"{item.we}: expected exactly one new trace"
        data = response.get_data()
        exchanges.append(
            Exchange(
                we=item.we,
                status_code=response.status_code,
                body=json.loads(data),
                raw_body=data,
                request_id_header=response.headers.get("X-Switchyard-Request-Id"),
            )
        )
        _check_request(check, item.we, item, engine.traces[-1], engine, loaded.start_ms)
    gateway.close()
    result = HttpResult(
        gateway=gateway,
        exchanges=exchanges,
        traces_file=data_dir.joinpath(TRACES_FILE).read_text(encoding="utf-8"),
        ledger_file=data_dir.joinpath(LEDGER_FILE).read_text(encoding="utf-8"),
        check=check,
    )
    result.traces = list(engine.traces)
    result.breakers = engine.health.states()
    result.cache_sizes = engine.cache.sizes()
    result.differences = reconcile(result.traces, engine.ledger.entries())
    if not result.differences:
        result.report_rows = daily_rows(result.traces, engine.ledger.entries(), loaded.teams)
    check.traces = result.traces
    check.breakers = result.breakers
    check.cache_sizes = result.cache_sizes
    check.differences = result.differences
    check.report_rows = result.report_rows
    _check_end(check, case.expect_end)
    return result


def memory_files(result: HttpResult) -> tuple[str, str]:
    """(traces, ledger) as the in-memory JSON Lines, for comparison with the files."""
    return to_jsonl(result.traces), result.ledger.to_jsonl()
