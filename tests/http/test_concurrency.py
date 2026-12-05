"""X12 to X16: the engine under real overlapping HTTP requests. Gates order the overlaps; nothing sleeps.

All numbers are illustrative. Under a ``FakeClock`` with free-running threads the timestamps are not
meaningful, so the free-running tests assert counts and invariants, never times.
"""

from __future__ import annotations

import functools
import threading
from collections.abc import Callable

from werkzeug.test import TestResponse

from switchyard.breaker import CircuitBreaker
from switchyard.models import BreakerState, EntryKind, LedgerEntry, RoutingPolicy, Status, Trace
from switchyard.server.wiring import Gateway
from switchyard.trace import reconcile
from tests.helpers import policy, team, window
from tests.http.common import client, gateway, post, triage
from tests.http.gated import Gate, gate_provider

JOIN_S = 10

# X12 fixture: team support, soft and hard 1,200 µUSD, deny, cache off, no opening balance.
LIMIT = 1_200
HOLD = 120  # alder-small worst case: 400 in, 50 out
COST = 90  # 400 in, 12 out
REQUESTS = 32


def _run_threads(targets: list[Callable[[], None]]) -> None:
    threads = [threading.Thread(target=t) for t in targets]
    for t in threads:
        t.start()
    for t in threads:
        t.join(JOIN_S)
        assert not t.is_alive(), "a request thread did not finish"


def _assert_committed_never_over(entries: tuple[LedgerEntry, ...], ceiling: int) -> None:
    spent = held = 0
    open_holds: dict[int, int] = {}
    for entry in entries:
        if entry.kind is EntryKind.RESERVE:
            held += entry.amount_micro
            open_holds[entry.seq] = entry.amount_micro
        elif entry.kind in (EntryKind.SETTLE, EntryKind.RELEASE):
            assert entry.ref_seq is not None
            held -= open_holds.pop(entry.ref_seq)
            spent += entry.amount_micro
        else:
            spent += entry.amount_micro
        assert spent + held <= ceiling, f"committed {spent + held} > {ceiling} at seq {entry.seq}"
    assert held == 0


def _bounds() -> tuple[int, int]:
    """Recomputed from the fixture numbers (PHASE-2-PLAN.md X12)."""
    # A reserve is refused only when committed > LIMIT - HOLD. Each accepted request adds at most HOLD to
    # committed, so a refusal needs HOLD * N > LIMIT - HOLD: N >= (LIMIT - HOLD) // HOLD + 1.
    lower = (LIMIT - HOLD) // HOLD + 1
    # When the last accepted reserve is made, the other N - 1 count at least COST each:
    # COST * (N - 1) + HOLD <= LIMIT.
    upper = (LIMIT - HOLD) // COST + 1
    return lower, upper


def test_bounds_from_the_fixture() -> None:
    assert _bounds() == (10, 13)


def _budget_gateway(gates: dict[str, list[Gate]] | None = None) -> Gateway:
    gw, _ = gateway(
        teams={"support": team(soft=LIMIT, hard=LIMIT, cache_on=False)},
        wrap_providers=gate_provider("alder", gates) if gates else None,
    )
    return gw


def _accepted(gw: Gateway) -> int:
    return sum(1 for e in gw.engine.ledger.entries() if e.kind is EntryKind.RESERVE)


def test_budget_with_ten_calls_held() -> None:
    """X12(a): ten calls held in flight; the other 22 are refused; then the ten are released."""
    held_ids = [f"h{i:02d}" for i in range(10)]
    gates = {rid: [Gate()] for rid in held_ids}
    gw = _budget_gateway(gates)
    responses: dict[str, TestResponse] = {}
    lock = threading.Lock()

    def send(rid: str) -> None:
        response = post(client(gw), triage(rid))
        with lock:
            responses[rid] = response

    threads = [threading.Thread(target=send, args=(rid,)) for rid in held_ids]
    for t in threads:
        t.start()
    for rid in held_ids:
        gates[rid][0].wait_entered()
    assert _accepted(gw) == 10
    others = [f"o{i:02d}" for i in range(REQUESTS - 10)]
    for rid in others:
        send(rid)
        assert responses[rid].status_code == 429
    for rid in held_ids:
        gates[rid][0].release.set()
    for t in threads:
        t.join(JOIN_S)
        assert not t.is_alive()
    codes = [r.status_code for r in responses.values()]
    assert (codes.count(200), codes.count(429), len(codes)) == (10, 22, REQUESTS)
    assert _accepted(gw) == codes.count(200)
    entries = gw.engine.ledger.entries()
    _assert_committed_never_over(entries, LIMIT)
    assert reconcile(gw.engine.traces, entries) == []


def _free_run(run: int) -> tuple[Gateway, list[int]]:
    """One X12(b) run: 32 requests released together by a barrier."""
    gw = _budget_gateway()
    barrier = threading.Barrier(REQUESTS)
    codes: list[int] = []
    lock = threading.Lock()

    def send(rid: str) -> None:
        c = client(gw)
        request = triage(rid)
        barrier.wait(JOIN_S)
        code = post(c, request).status_code
        with lock:
            codes.append(code)

    _run_threads([functools.partial(send, f"r{run}-{i}") for i in range(REQUESTS)])
    return gw, codes


def test_budget_holds_under_free_running_threads() -> None:
    """X12(b): 32 threads start on a barrier, 20 runs; accepted stays within the bounds."""
    lower, upper = _bounds()
    for run in range(20):
        gw, codes = _free_run(run)
        accepted = _accepted(gw)
        assert lower <= accepted <= upper, (run, accepted)
        assert codes.count(200) == accepted
        assert codes.count(200) + codes.count(429) == REQUESTS
        entries = gw.engine.ledger.entries()
        _assert_committed_never_over(entries, LIMIT)
        assert reconcile(gw.engine.traces, entries) == []


def _one_failure_opens() -> RoutingPolicy:
    """The illustrative policy with ``min_calls`` 1, so one failure opens a breaker."""
    engine = policy().engine
    breaker = engine.breaker.model_copy(update={"min_calls": 1})
    return policy().model_copy(update={"engine": engine.model_copy(update={"breaker": breaker})})


def _state(breaker: CircuitBreaker) -> BreakerState:
    return breaker.state


def _by_id(gw: Gateway) -> dict[str, Trace]:
    return {t.request_id: t for t in gw.engine.traces}


def test_one_probe_in_flight() -> None:
    """X13: with alder half-open and its probe held, a second request skips alder and birch serves it."""
    probe_gate = Gate()
    gw, clock = gateway(
        the_policy=_one_failure_opens(),
        scripts={"alder": [window(0, 5_000, "server_error", latency_ms=50)]},
        wrap_providers=gate_provider("alder", {"P": [probe_gate]}),
    )
    c = client(gw)
    assert post(c, triage("opener")).status_code == 200  # alder fails and opens; birch serves
    breaker = gw.engine.health.breaker("alder")
    assert _state(breaker) is BreakerState.OPEN
    clock.advance_to(breaker.opened_at + policy().engine.breaker.open_ms)
    responses: dict[str, TestResponse] = {}

    def send_probe() -> None:
        responses["P"] = post(client(gw), triage("P"))

    thread = threading.Thread(target=send_probe)
    thread.start()
    probe_gate.wait_entered()
    assert breaker.probe_in_flight
    responses["Q"] = post(c, triage("Q"))
    probe_gate.release.set()
    thread.join(JOIN_S)
    assert not thread.is_alive()
    assert responses["P"].status_code == responses["Q"].status_code == 200
    traces = _by_id(gw)
    q = traces["Q"]
    assert [(e.code, e.subject) for e in q.events] == [("breaker_open_skip", "alder-small")]
    assert [a.model for a in q.attempts] == ["birch-small"]
    probes = [e for rid in ("P", "Q") for e in traces[rid].events if e.code == "probe"]
    assert len(probes) == 1
    assert [a.model for a in traces["P"].attempts] == ["alder-small"]
    assert _state(breaker) is BreakerState.CLOSED


def test_record_while_open() -> None:
    """X14 (PRD 5.2): two calls allowed while closed; the first failure opens; the second records, changes
    nothing."""
    gate_a, gate_b = Gate(), Gate()
    gw, _ = gateway(
        the_policy=_one_failure_opens(),
        scripts={"alder": [window(0, 10**9, "server_error", latency_ms=50)]},
        wrap_providers=gate_provider("alder", {"A": [gate_a], "B": [gate_b]}),
    )
    responses: dict[str, TestResponse] = {}

    def send(rid: str) -> None:
        responses[rid] = post(client(gw), triage(rid))

    threads = {rid: threading.Thread(target=send, args=(rid,)) for rid in ("A", "B")}
    for t in threads.values():
        t.start()
    gate_a.wait_entered()
    gate_b.wait_entered()  # both allowed while alder was closed
    breaker = gw.engine.health.breaker("alder")
    assert _state(breaker) is BreakerState.CLOSED and breaker.in_flight == 2
    gate_a.release.set()
    threads["A"].join(JOIN_S)
    assert _state(breaker) is BreakerState.OPEN
    opened_at = breaker.opened_at
    gate_b.release.set()
    threads["B"].join(JOIN_S)
    assert not any(t.is_alive() for t in threads.values())
    assert (_state(breaker), breaker.opened_at) == (BreakerState.OPEN, opened_at)
    traces = _by_id(gw)
    b_labels = [e.label() for e in traces["B"].events]
    assert "no_retry:breaker_open" in b_labels and "breaker_opened" not in b_labels
    opened = [e for rid in ("A", "B") for e in traces[rid].events if e.code == "breaker_opened"]
    assert len(opened) == 1
    assert breaker.in_flight == 0 and not breaker.probe_in_flight
    assert responses["A"].status_code == responses["B"].status_code == 200  # birch served both


def _retry_race(run: int) -> Gateway:
    gate_a, gate_b = Gate(), Gate()
    gw, _ = gateway(
        scripts={"alder": [window(0, 10**9, "server_error", latency_ms=50)]},
        wrap_providers=gate_provider("alder", {"A": [gate_a], "B": [gate_b]}),
    )
    rb = gw.engine.health.retry_budget("alder")

    def send(rid: str) -> None:
        post(client(gw), triage(rid))

    threads = [threading.Thread(target=send, args=(rid,)) for rid in ("A", "B")]
    for t in threads:
        t.start()
    gate_a.wait_entered()
    gate_b.wait_entered()
    assert rb.counts(gw.engine.clock.now_ms())[2] == 1, run  # two first attempts, 20 %, floor 1: one retry
    gate_a.release.set()
    gate_b.release.set()
    for t in threads:
        t.join(JOIN_S)
        assert not t.is_alive()
    return gw


def test_retry_grant_is_atomic() -> None:
    """X15: two requests fail on alder while both are in flight, with one retry allowed: exactly one retry."""
    for run in range(10):
        gw = _retry_race(run)
        labels = [e.label() for t in gw.engine.traces for e in t.events]
        assert labels.count("retry") == 1, (run, labels)
        assert labels.count("no_retry:retry_budget_exhausted") == 1, (run, labels)
        assert all(t.status is Status.OK for t in gw.engine.traces)


def _duplicate_race() -> tuple[Gateway, list[int]]:
    gw, _ = gateway()
    barrier = threading.Barrier(2)
    codes: list[int] = []
    lock = threading.Lock()

    def send() -> None:
        c = client(gw)
        request = triage("same-id")
        barrier.wait(JOIN_S)
        code = post(c, request).status_code
        with lock:
            codes.append(code)

    _run_threads([send, send])
    return gw, codes


def test_duplicate_request_id_race() -> None:
    """X16: the same request_id sent twice at once: exactly one is processed, the other is a 400. 20 runs."""
    for run in range(20):
        gw, codes = _duplicate_race()
        assert sorted(codes) == [200, 400], (run, codes)
        statuses = sorted(t.status.value for t in gw.engine.traces)
        assert statuses == ["bad_request", "ok"]
        bad = next(t for t in gw.engine.traces if t.status is Status.BAD_REQUEST)
        assert bad.attempts == () and bad.cache.value == "not_checked"
