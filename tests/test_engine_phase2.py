"""Phase 2 behaviour of the Phase 1 modules (PHASE-2-PLAN.md section 6). No Phase 1 test file is edited."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from switchyard.breaker import RetryBudget
from switchyard.clock import FakeClock, SystemClock
from switchyard.config_io import ConfigError, load_scripts_file, load_teams_file
from switchyard.ledger import Ledger
from switchyard.models import LedgerEntry, RetryBudgetSettings, Status, Trace
from tests.helpers import FIXTURES, START_MS, engine, request, team, window

RETRY = RetryBudgetSettings(window_ms=10_000, ratio_pct=20, min_retries=1)


# --- Engine.serve / serve_raw / reject ----------------------------------------------------------------------


def test_serve_returns_text_and_model() -> None:
    e = engine()
    served = e.serve(request(), fake_output_tokens=12)
    assert served.trace.status is Status.OK
    assert served.model == "alder-small"
    prefix = "[fake alder-small] "
    assert served.text.startswith(prefix) and len(served.text) == len(prefix) + 12


def test_cache_hit_returns_the_stored_text_and_model() -> None:
    e = engine(teams={"research": team(cache_on=True)})
    raw = request(
        "r1",
        team_name="research",
        app="nb",
        use_case="notes",
        task_class="summarize",
        input_tokens=1000,
        max_output_tokens=200,
    )
    first = e.serve(raw, fake_output_tokens=150)
    second = e.serve(raw.model_copy(update={"request_id": "r2"}), fake_output_tokens=150)
    assert second.trace.cache.value == "hit"
    assert (second.text, second.model) == (first.text, first.model)


def test_non_ok_has_no_text_or_model() -> None:
    e = engine(teams={})
    served = e.serve(request())
    assert served.trace.status is Status.UNKNOWN_TEAM
    assert (served.text, served.model) == ("", "")


def test_handle_and_handle_raw_return_the_trace() -> None:
    e = engine()
    assert isinstance(e.handle(request("a"), fake_output_tokens=1), Trace)
    assert isinstance(e.handle_raw({"request_id": "b"}), Trace)


def test_reject_writes_one_bad_request_trace_and_does_not_mark_the_id_seen() -> None:
    e = engine()
    served = e.reject({"request_id": "r1", "team": "support", "app": 5, "model_hint": "m"})
    trace = served.trace
    assert trace.status is Status.BAD_REQUEST and trace.attempts == () and trace.cache.value == "not_checked"
    assert (trace.request_id, trace.team, trace.app, trace.model_hint) == ("r1", "support", "", "m")
    assert e.serve(request("r1"), fake_output_tokens=1).trace.status is Status.OK
    assert len(e.traces) == 2


def test_reject_drops_unwritable_text() -> None:
    e = engine()
    trace = e.reject({"request_id": "a\ud800", "team": "t", "model_hint": "x" * 201}).trace
    assert (trace.request_id, trace.team, trace.model_hint) == ("", "t", "")


def test_lone_surrogate_is_a_bad_request_not_a_crash() -> None:
    e = engine()
    raw = request().model_dump()
    raw["messages"] = [{"role": "user", "content": "a\ud800"}]
    trace = e.handle_raw(raw)
    assert trace.status is Status.BAD_REQUEST
    raw2 = request("r2").model_dump()
    raw2["team"] = "sup\udc00port"
    trace2 = e.handle_raw(raw2)
    assert trace2.status is Status.BAD_REQUEST and trace2.team == ""


def test_model_hint_is_recorded_and_not_in_the_cache_key() -> None:
    e = engine(teams={"support": team(cache_on=True)})
    one = e.handle(request("a", model_hint="alder-large"), fake_output_tokens=1)
    two = e.handle(request("b", model_hint="something-else"), fake_output_tokens=1)
    assert one.model_hint == "alder-large"
    assert one.cache_key == two.cache_key
    assert two.cache.value == "hit"
    assert one.attempts[0].model == "alder-small"  # routing ignores the hint


def test_model_hint_max_length() -> None:
    with pytest.raises(ValueError):
        request(model_hint="m" * 201)


def test_on_trace_and_keep_traces() -> None:
    seen: list[str] = []
    e = engine()
    e._on_trace = lambda t: seen.append(t.request_id)  # the constructor argument, set directly here
    e.handle(request("a"), fake_output_tokens=1)
    assert seen == ["a"] and len(e.traces) == 1
    e._keep_traces = False
    e.handle(request("b"), fake_output_tokens=1)
    assert seen == ["a", "b"] and len(e.traces) == 1


def test_seen_check_is_atomic_under_threads() -> None:
    e = engine()
    barrier = threading.Barrier(8)
    statuses: list[Status] = []
    lock = threading.Lock()

    def go() -> None:
        barrier.wait()
        status = e.handle(request("same"), fake_output_tokens=1).status
        with lock:
            statuses.append(status)

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(statuses) == sorted([Status.OK] + [Status.BAD_REQUEST] * 7)


# --- clocks -------------------------------------------------------------------------------------------------


def test_fake_clock_advance_to_takes_the_max() -> None:
    clock = FakeClock(100)
    clock.advance_to(150)
    assert clock.now_ms() == 150
    clock.advance_to(120)
    assert clock.now_ms() == 150
    with pytest.raises(TypeError):
        clock.advance_to(1.5)  # type: ignore[arg-type]


def test_two_calls_in_flight_do_not_add_their_latencies() -> None:
    clock = FakeClock(0)
    clock.advance_to(0 + 400)
    clock.advance_to(0 + 300)
    assert clock.now_ms() == 400  # with advance(400) and advance(300) it would be 700


def test_system_clock_advance_and_advance_to() -> None:
    """Closes the Phase 1 note that no test used ``SystemClock``."""
    clock = SystemClock()
    before = clock.now_ms()
    clock.advance(2)
    assert clock.now_ms() - before >= 2
    target = clock.now_ms() + 3
    clock.advance_to(target)
    assert clock.now_ms() >= target
    start = time.monotonic()
    clock.advance_to(clock.now_ms() - 1_000)  # in the past: returns at once
    assert time.monotonic() - start < 0.5
    with pytest.raises(ValueError):
        clock.advance(-1)


# --- retry budget -------------------------------------------------------------------------------------------


def test_take_is_check_and_record_in_one_step() -> None:
    rb = RetryBudget(RETRY)
    rb.note_first_attempt(0)
    assert rb.take(50, 250)
    assert not rb.take(50, 250)  # the one allowed retry is already taken
    assert rb.counts(260) == (1, 1, 1)


def test_give_back_returns_an_unused_grant() -> None:
    rb = RetryBudget(RETRY)
    rb.note_first_attempt(0)
    assert rb.take(50, 250)
    rb.give_back(250)
    assert rb.counts(260) == (1, 0, 1)
    assert rb.take(60, 260)
    rb.give_back(999)  # not held: nothing happens


def test_take_from_many_threads_grants_exactly_the_allowance() -> None:
    rb = RetryBudget(RetryBudgetSettings(window_ms=10_000, ratio_pct=50, min_retries=0))
    for i in range(10):
        rb.note_first_attempt(i)
    barrier = threading.Barrier(16)
    granted: list[bool] = []
    lock = threading.Lock()

    def go() -> None:
        barrier.wait()
        ok = rb.take(100, 300)
        with lock:
            granted.append(ok)

    threads = [threading.Thread(target=go) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert granted.count(True) == 5


def test_retry_budget_lists_are_pruned() -> None:
    rb = RetryBudget(RETRY)
    for i in range(1_000):
        now = i * 1_000
        rb.note_first_attempt(now)
        rb.take(now, now + 200)
        rb.counts(now)
    assert rb.size() < 100  # bounded by the window, not by the number of calls


def test_pruning_never_changes_a_count_for_a_caller_up_to_a_window_behind() -> None:
    pruned, kept = RetryBudget(RETRY), RetryBudget(RETRY)
    stamps = [0, 3_000, 9_999, 10_000, 15_000, 19_999, 20_000, 25_000]
    for ts in stamps:
        for rb in (pruned, kept):
            rb.note_first_attempt(ts)
            rb.note_retry(ts)
    pruned.counts(30_000)  # the largest now seen: prunes
    for now in (20_000, 21_000, 25_000, 30_000):
        assert pruned.counts(now) == kept.counts(now)


# --- ledger on_append ---------------------------------------------------------------------------------------


def test_ledger_on_append_sees_every_entry_in_seq_order() -> None:
    lines: list[LedgerEntry] = []
    ledger = Ledger(on_append=lines.append)
    budget = team().budget
    ledger.adjust("support", 10, START_MS, "illustrative opening")
    ledger.reserve("support", "r1", 1, 120, START_MS, budget)
    ledger.settle("r1", 1, 90, START_MS + 400)
    ledger.reserve("support", "r2", 1, 120, START_MS, budget)
    ledger.release("r2", 1, START_MS, memo="illustrative")
    assert [e.seq for e in lines] == [1, 2, 3, 4, 5]
    assert tuple(lines) == ledger.entries()


def test_refused_reserve_appends_nothing() -> None:
    lines: list[LedgerEntry] = []
    ledger = Ledger(on_append=lines.append)
    assert not ledger.reserve("support", "r1", 1, 120, START_MS, team(soft=10, hard=10).budget).accepted
    assert lines == []


# --- engine retry behaviour is unchanged one request at a time ----------------------------------------------


def test_a_started_retry_is_counted_once() -> None:
    e = engine(scripts={"alder": [window(0, 100_000, "server_error", latency_ms=50)]})
    trace = e.handle(request("r1"), fake_output_tokens=12)
    assert [ev.label() for ev in trace.events] == ["retry", "no_retry:per_request_retry_limit"]
    rb = e.health.retry_budget("alder")
    first, retries, _ = rb.counts(e.clock.now_ms())
    assert (first, retries) == (1, 1)


def test_retry_refused_by_the_budget_is_given_back() -> None:
    """A granted retry that never starts (its reserve is refused) is returned to the retry budget."""
    # First try: reserve 120 of 190, fails billing 400 input tokens (80).
    # The retry needs 80 + 120 = 200 > 190.
    e = engine(
        teams={"support": team(soft=190, hard=190)},
        scripts={"alder": [window(0, 100_000, "server_error", latency_ms=50, billed_input_tokens=400)]},
    )
    trace = e.handle(request("r1"), fake_output_tokens=12)
    assert trace.status is Status.DENIED_BUDGET
    assert [ev.code for ev in trace.events] == ["retry", "budget_refused"]
    assert e.health.retry_budget("alder").counts(e.clock.now_ms())[1] == 0  # the grant was returned


# --- config_io file loaders ---------------------------------------------------------------------------------


def test_load_teams_file_reads_the_fixture() -> None:
    teams = load_teams_file(FIXTURES / "teams" / "illustrative-teams.yaml")
    assert sorted(teams) == ["legal", "marketing", "research", "support"]
    support = teams["support"]
    assert (support.budget.soft_limit_micro, support.budget.hard_limit_micro) == (8_000, 10_000)
    assert support.cache.enabled is True
    assert FIXTURES.joinpath("teams", "illustrative-teams.yaml").read_text().startswith("# ILLUSTRATIVE.")


@pytest.mark.parametrize(
    "text",
    [
        "teams: {}\n",
        "illustrative: false\nteams: {}\n",
        "illustrative: true\n",
        "illustrative: true\nteams: {}\nextra: 1\n",
        "- a list\n",
        "illustrative: true\nteams:\n  support: {budget: {}}\n",
    ],
)
def test_load_teams_file_rejects(tmp_path: Path, text: str) -> None:
    path = tmp_path / "teams.yaml"
    path.write_text(text)
    with pytest.raises(ConfigError):
        load_teams_file(path)


def test_load_scripts_file(tmp_path: Path) -> None:
    path = tmp_path / "scripts.yaml"
    path.write_text(
        "illustrative: true\nscripts:\n  alder:\n    - {from_ms: 0, to_ms: 1000, outcome: server_error}\n"
    )
    scripts = load_scripts_file(path)
    assert list(scripts) == ["alder"] and scripts["alder"][0].to_ms == 1000
    path.write_text("illustrative: true\nscripts:\n  alder: {from_ms: 0}\n")
    with pytest.raises(ConfigError):
        load_scripts_file(path)
    path.write_text("illustrative: true\nscripts:\n  alder:\n    - {from_ms: 5, to_ms: 1, outcome: ok}\n")
    with pytest.raises(ConfigError):
        load_scripts_file(path)
