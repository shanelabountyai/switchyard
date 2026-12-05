"""X3, X4, X5, X11: the golden cases replayed through HTTP give the same traces and ledger as Phase 1.

Expectations come from the case files, never from the HTTP run itself.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from werkzeug.test import TestResponse

from switchyard.cases import END, InterleavedCase, SequentialCase, load_case, run_case
from switchyard.clock import FakeClock
from switchyard.models import Status
from switchyard.money import format_usd
from switchyard.server.mapping import HTTP_STATUS
from switchyard.server.wiring import LEDGER_FILE, build_gateway
from switchyard.trace import to_jsonl
from tests.helpers import CASES, FIXTURES, case_result, policy
from tests.http.common import assert_projection, body_of, client, post, triage, walk
from tests.http.gated import Gate, gate_provider
from tests.http.replay import HttpResult, replay_case

SEQUENTIAL = [p for p in CASES if isinstance(load_case(p).case, SequentialCase)]
C07 = FIXTURES / "cases" / "c07-concurrent-overspend.yaml"
WORKED_EXAMPLES = {f"WE-{i:02d}" for i in range(1, 31)}


@pytest.fixture(scope="module")
def replays(tmp_path_factory: pytest.TempPathFactory) -> dict[str, HttpResult]:
    return {p.stem: replay_case(load_case(p), tmp_path_factory.mktemp(p.stem)) for p in SEQUENTIAL}


def test_fourteen_sequential_cases_and_c07() -> None:
    assert len(SEQUENTIAL) == 14
    assert isinstance(load_case(C07).case, InterleavedCase)
    assert sorted({*SEQUENTIAL, C07}) == CASES


@pytest.mark.parametrize("path", SEQUENTIAL, ids=lambda p: p.stem)
def test_sequential_case_is_byte_identical(path: Path, replays: dict[str, HttpResult]) -> None:
    http = replays[path.stem]
    ref = case_result(path)
    assert http.traces_file == to_jsonl(ref.traces)
    assert http.ledger_file == ref.ledger.to_jsonl()
    assert http.breakers == ref.breakers
    assert http.cache_sizes == ref.cache_sizes
    assert http.report_rows == ref.report_rows
    assert http.differences == ref.differences == []


@pytest.mark.parametrize("path", SEQUENTIAL, ids=lambda p: p.stem)
def test_request_expectations_over_http(path: Path, replays: dict[str, HttpResult]) -> None:
    http = replays[path.stem]
    case = load_case(path).case
    assert isinstance(case, SequentialCase)
    assert [m for label, m in http.check.mismatches if label != END] == []
    assert len(http.exchanges) == len(case.requests) == len(http.traces)
    for item, exchange, trace in zip(case.requests, http.exchanges, http.traces, strict=True):
        assert exchange.status_code == HTTP_STATUS[item.expect.status], item.we
        assert_projection(exchange.body, trace)
        assert exchange.request_id_header == trace.request_id


@pytest.mark.parametrize("path", SEQUENTIAL, ids=lambda p: p.stem)
def test_end_expectations_over_http(path: Path, replays: dict[str, HttpResult]) -> None:
    http = replays[path.stem]
    assert [m for label, m in http.check.mismatches if label == END] == []


def test_every_worked_example_is_covered() -> None:
    """X3 and X5 (the 14 sequential cases, WE-30 through ``expect_end``) and X4 (WE-17) name every WE."""
    covered = {we for p in SEQUENTIAL for we in load_case(p).case.covers}
    assert load_case(C07).case.covers == ("WE-17",)
    assert covered | {"WE-17"} == WORKED_EXAMPLES
    assert "WE-17" not in covered


def test_money_fields_in_every_response(replays: dict[str, HttpResult]) -> None:
    """X11: no float in any response; ``cost_usd == format_usd(cost_micro)``; money fields are ints."""
    seen = 0
    for http in replays.values():
        for exchange in http.exchanges:
            seen += 1
            body = exchange.body
            assert not any(isinstance(v, float) for v in walk(body))
            block = body["switchyard"]
            assert type(block["cost_micro"]) is int and type(block["avoided_micro"]) is int
            assert body["cost_usd"] == format_usd(block["cost_micro"])
            for value in block.get("budget", {}).values():
                assert type(value) is int
    expected = 0
    for path in SEQUENTIAL:
        case = load_case(path).case
        assert isinstance(case, SequentialCase)
        expected += len(case.requests)
    assert seen == expected


def test_c07_overlapping_requests(tmp_path: Path) -> None:
    """X4 (WE-17): A holds 120 at t=0, B is refused at t=1, A settles at t=400, C reserves at t=401."""
    loaded = load_case(C07)
    case = loaded.case
    assert isinstance(case, InterleavedCase)
    reference = run_case(loaded)
    assert reference.mismatches == []
    # Each step's model is the triage request's planned model.
    assert {s.model for s in case.steps} == {"alder-small"}
    clock = FakeClock(loaded.start_ms)
    gate = Gate()
    gw = build_gateway(
        policy(),
        loaded.catalog,
        loaded.teams,
        {},
        clock,
        data_dir=tmp_path,
        fake_controls=True,
        opening=[(o.team, o.amount_micro, o.memo) for o in case.opening],
        wrap_providers=gate_provider("alder", {"A": [gate]}),
    )
    responses: dict[str, TestResponse] = {}

    def send(rid: str) -> None:
        responses[rid] = post(client(gw), triage(rid))

    thread_a = threading.Thread(target=send, args=("A",))
    thread_a.start()
    gate.wait_entered()  # A has reserved 120 at t=0
    clock.advance_to(loaded.start_ms + 1)
    send("B")
    assert responses["B"].status_code == 429
    gate.release.set()
    thread_a.join(10)
    assert not thread_a.is_alive()
    assert responses["A"].status_code == 200
    clock.advance_to(loaded.start_ms + 401)
    send("C")
    assert responses["C"].status_code == 200
    gw.close()
    assert tmp_path.joinpath(LEDGER_FILE).read_text(encoding="utf-8") == reference.ledger.to_jsonl()
    traces = {t.request_id: t for t in gw.engine.traces}
    assert [traces[r].status for r in "ABC"] == [Status.OK, Status.DENIED_BUDGET, Status.OK]
    assert traces["A"].attempts[0].model == "alder-small"
    assert traces["C"].attempts[0].model == "alder-small"
    assert body_of(responses["B"])["switchyard"]["budget"] == {
        "amount_micro": 120,
        "spent_micro": 9790,
        "held_micro": 120,
        "ceiling_micro": 10000,
    }
