"""Unsettled holds and adjustments (PHASE-3-PLAN.md 5.4, section 7 ``exceptions.py``; exit criterion Y14).

A hand-built run: request A is served and has a trace; request B reserves and never finishes; ``sweep``
releases B's hold with the ``unsettled`` flag. Nothing here is a worked example; the amounts are illustrative.
"""

from __future__ import annotations

import pytest

from switchyard.engine import Engine
from switchyard.exceptions import section, unsettled_reserve_seqs
from switchyard.models import UNSETTLED, EntryKind, LedgerEntry, Trace
from switchyard.report import daily_rows, render_exceptions_markdown
from switchyard.trace import ReconcileError, reconcile
from tests.helpers import engine, policy, request, team

TTL = 600_000


def _unfinished(*, settle_first: bool = False) -> tuple[Engine, list[Trace], list[LedgerEntry]]:
    """A finished request A, then B reserves (and, with ``settle_first``, settles attempt 1 first)."""
    e = engine(teams={"support": team()})
    e.ledger.adjust("support", 500, e.clock.now_ms(), "illustrative opening balance")
    trace = e.handle(request("A"))
    now = e.clock.now_ms() + 10
    budget = team().budget
    if settle_first:
        e.ledger.reserve("support", "B", 1, 120, now, budget)
        e.ledger.settle("B", 1, 0, now + 50)
        e.ledger.reserve("support", "B", 2, 150, now + 60, budget)
    else:
        e.ledger.reserve("support", "B", 1, 120, now, budget)
    e.ledger.sweep(now + 60 + TTL, TTL)
    return e, [trace], list(e.ledger.entries())


def _b_reserve(entries: list[LedgerEntry]) -> LedgerEntry:
    return max(
        (x for x in entries if x.kind is EntryKind.RESERVE and x.request_id == "B"), key=lambda x: x.seq
    )


def test_the_swept_reserve_is_the_only_explained_one() -> None:
    _, traces, entries = _unfinished()
    reserve = _b_reserve(entries)
    assert unsettled_reserve_seqs(traces, entries) == frozenset({reserve.seq})


def test_reconcile_with_the_set_is_clean_and_without_it_is_not() -> None:
    _, traces, entries = _unfinished()
    explained = unsettled_reserve_seqs(traces, entries)
    assert reconcile(traces, entries, explained_reserves=explained) == []
    plain = [str(d) for d in reconcile(traces, entries)]
    assert plain == [f"unclaimed_entry: seq {_b_reserve(entries).seq} (reserve) is in no trace"]


def test_default_keyword_gives_the_phase_1_result() -> None:
    _, traces, entries = _unfinished()
    assert reconcile(traces, entries) == reconcile(traces, entries, explained_reserves=frozenset())


def test_daily_rows_lists_with_the_option_and_refuses_without_it() -> None:
    _, traces, entries = _unfinished()
    teams = {"support": team()}
    with pytest.raises(ReconcileError):
        daily_rows(traces, entries, teams)
    rows = daily_rows(traces, entries, teams, allow_unsettled=True)
    assert [r.team for r in rows] == ["support"]
    assert rows[0].requests == 1 and rows[0].attempts == 1


def test_section_lists_the_hold_and_the_adjustment() -> None:
    _, traces, entries = _unfinished()
    reserve = _b_reserve(entries)
    release = next(x for x in entries if x.kind is EntryKind.RELEASE)
    found = section(traces, entries)
    assert len(found.holds) == 1
    hold = found.holds[0]
    assert (hold.release_seq, hold.reserve_seq) == (release.seq, reserve.seq)
    assert (hold.team, hold.period, hold.request_id, hold.attempt) == ("support", reserve.period, "B", 1)
    assert hold.amount_micro == 120
    assert hold.release_ts_ms - hold.reserve_ts_ms == hold.age_ms == TTL + 60
    assert UNSETTLED in release.flags
    assert [(a.seq, a.amount_micro, a.memo) for a in found.adjustments] == [
        (1, 500, "illustrative opening balance")
    ]


def test_markdown_section_names_the_release_and_the_reserve() -> None:
    _, traces, entries = _unfinished()
    text = render_exceptions_markdown(section(traces, entries))
    assert text.startswith("## Unsettled holds and adjustments")
    reserve = _b_reserve(entries)
    assert f"| {reserve.seq} |" in text
    assert "illustrative opening balance" in text
    assert "adjustment" in text


def test_an_empty_section_renders_nothing() -> None:
    e = engine(teams={"support": team()})
    trace = e.handle(request("A"))
    entries = list(e.ledger.entries())
    found = section([trace], entries)
    assert found.holds == () and found.adjustments == ()
    assert render_exceptions_markdown(found) == ""


def test_a_release_without_the_flag_is_still_a_difference() -> None:
    """D-044: a release with no ``unsettled`` flag (a broken script) is not explained."""
    e = engine(teams={"support": team()})
    trace = e.handle(request("A"))
    now = e.clock.now_ms() + 10
    e.ledger.reserve("support", "B", 1, 120, now, team().budget)
    e.ledger.release("B", 1, now + 5, memo="illustrative: a fake raised")
    entries = list(e.ledger.entries())
    assert unsettled_reserve_seqs([trace], entries) == frozenset()
    with pytest.raises(ReconcileError):
        daily_rows([trace], entries, {"support": team()}, allow_unsettled=True)


def test_a_claimed_reserve_is_never_explained() -> None:
    e = engine(teams={"support": team()})
    trace = e.handle(request("A"))
    entries = list(e.ledger.entries())
    claimed = trace.attempts[0].reserve_seq
    # Append an unsettled release that points at A's (claimed, already settled) reserve.
    reserve = next(x for x in entries if x.seq == claimed)
    fake_release = LedgerEntry(
        seq=len(entries) + 1,
        ts_ms=reserve.ts_ms + TTL,
        team=reserve.team,
        period=reserve.period,
        kind=EntryKind.RELEASE,
        request_id=reserve.request_id,
        attempt=reserve.attempt,
        amount_micro=0,
        ref_seq=claimed,
        flags=(UNSETTLED,),
        memo="illustrative",
    )
    mutated = [*entries, fake_release]
    assert unsettled_reserve_seqs([trace], mutated) == frozenset()
    assert reconcile([trace], mutated, explained_reserves=unsettled_reserve_seqs([trace], mutated))


def test_ac_e3_mutations_are_still_reported_with_the_option() -> None:
    """PRD 8.4 AC-E3: removing any one reserve or settle, or changing any one cost, is still a difference."""
    _, traces, entries = _unfinished()
    for index, entry in enumerate(entries):
        if entry.kind not in (EntryKind.RESERVE, EntryKind.SETTLE):
            continue
        mutated = entries[:index] + entries[index + 1 :]
        explained = unsettled_reserve_seqs(traces, mutated)
        assert reconcile(traces, mutated, explained_reserves=explained), entry.seq
    trace = traces[0]
    attempt = trace.attempts[0].model_copy(update={"cost_micro": trace.attempts[0].cost_micro + 1})
    changed = trace.model_copy(update={"attempts": (attempt,), "cost_micro": trace.cost_micro + 1})
    explained = unsettled_reserve_seqs([changed], entries)
    assert reconcile([changed], entries, explained_reserves=explained)


def test_known_limit_an_earlier_settle_of_the_unfinished_request_stays_a_difference() -> None:
    """Y14's stated limit: B settled attempt 1 before it stopped, so that settle is unclaimed money."""
    _, traces, entries = _unfinished(settle_first=True)
    explained = unsettled_reserve_seqs(traces, entries)
    b_reserves = sorted(x.seq for x in entries if x.kind is EntryKind.RESERVE and x.request_id == "B")
    assert explained == frozenset({b_reserves[1]})
    remaining = [d.code for d in reconcile(traces, entries, explained_reserves=explained)]
    assert "unclaimed_entry" in remaining
    with pytest.raises(ReconcileError):
        daily_rows(traces, entries, {"support": team()}, allow_unsettled=True)


def test_policy_ttl_is_the_one_the_run_uses() -> None:
    assert policy().engine.reservation_ttl_ms == TTL


def test_a_repeated_seq_resolves_to_the_first_entry_as_the_views_do() -> None:
    """Review finding: in a broken run that repeats a seq, the first entry with that seq is the one used."""
    _, traces, entries = _unfinished()
    reserve = _b_reserve(entries)
    impostor = LedgerEntry(
        seq=reserve.seq, ts_ms=reserve.ts_ms, team="support", period=reserve.period,
        kind=EntryKind.ADJUSTMENT, amount_micro=1, memo="illustrative impostor",
    )  # fmt: skip
    index = entries.index(reserve)
    broken = [*entries[:index], impostor, *entries[index:]]
    assert unsettled_reserve_seqs(traces, broken) == frozenset()
    assert section(traces, broken).holds == ()
