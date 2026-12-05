"""Unsettled holds and adjustments (PHASE-3-PLAN.md 5.4, D-086). Pure.

A hold that ``sweep`` released belongs to a request that never finished, so no trace claims its reserve.
``unsettled_reserve_seqs`` names those reserves so ``reconcile`` can list them instead of counting them as
differences. Only a release carrying the ``unsettled`` flag explains a reserve: a release without it (D-044),
an unclaimed settle and every AC-E3 mutation stay differences.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from switchyard.models import UNSETTLED, EntryKind, LedgerEntry, Trace


@dataclass(frozen=True)
class UnsettledHold:
    release_seq: int
    release_ts_ms: int
    reserve_seq: int
    reserve_ts_ms: int
    team: str
    period: str
    request_id: str
    attempt: int
    amount_micro: int

    @property
    def age_ms(self) -> int:
        return self.release_ts_ms - self.reserve_ts_ms


@dataclass(frozen=True)
class AdjustmentLine:
    seq: int
    ts_ms: int
    team: str
    period: str
    amount_micro: int
    memo: str


@dataclass(frozen=True)
class Section:
    holds: tuple[UnsettledHold, ...]
    adjustments: tuple[AdjustmentLine, ...]

    @property
    def empty(self) -> bool:
        return not self.holds and not self.adjustments


def _claimed_reserves(traces: Sequence[Trace]) -> set[int]:
    return {attempt.reserve_seq for trace in traces for attempt in trace.attempts}


def _unsettled_releases(entries: Sequence[LedgerEntry]) -> list[tuple[LedgerEntry, LedgerEntry]]:
    """``(release, reserve)`` for each release with the ``unsettled`` flag whose ``ref_seq`` is a reserve."""
    by_seq: dict[int, LedgerEntry] = {}
    for entry in entries:
        by_seq.setdefault(entry.seq, entry)  # a broken run may repeat a seq: the first entry wins (D-104)
    pairs: list[tuple[LedgerEntry, LedgerEntry]] = []
    for entry in entries:
        if entry.kind is not EntryKind.RELEASE or UNSETTLED not in entry.flags or entry.ref_seq is None:
            continue
        reserve = by_seq.get(entry.ref_seq)
        if reserve is not None and reserve.kind is EntryKind.RESERVE:
            pairs.append((entry, reserve))
    return pairs


def unsettled_reserve_seqs(traces: Sequence[Trace], entries: Sequence[LedgerEntry]) -> frozenset[int]:
    """Reserves that no trace attempt claims and that a release carrying ``unsettled`` closes."""
    claimed = _claimed_reserves(traces)
    return frozenset(reserve.seq for _, reserve in _unsettled_releases(entries) if reserve.seq not in claimed)


def section(traces: Sequence[Trace], entries: Sequence[LedgerEntry]) -> Section:
    """Every ``unsettled`` release (with the reserve it closes) and every adjustment, in ``seq`` order.

    ``traces`` is part of the signature so callers pass the same pair everywhere; the listing itself depends
    on the ledger alone.
    """
    del traces
    holds: list[UnsettledHold] = []
    for release, reserve in _unsettled_releases(entries):
        assert reserve.request_id is not None and reserve.attempt is not None
        holds.append(
            UnsettledHold(
                release_seq=release.seq,
                release_ts_ms=release.ts_ms,
                reserve_seq=reserve.seq,
                reserve_ts_ms=reserve.ts_ms,
                team=reserve.team,
                period=reserve.period,
                request_id=reserve.request_id,
                attempt=reserve.attempt,
                amount_micro=reserve.amount_micro,
            )
        )
    adjustments = tuple(
        AdjustmentLine(
            seq=entry.seq,
            ts_ms=entry.ts_ms,
            team=entry.team,
            period=entry.period,
            amount_micro=entry.amount_micro,
            memo=entry.memo,
        )
        for entry in entries
        if entry.kind is EntryKind.ADJUSTMENT
    )
    return Section(holds=tuple(holds), adjustments=adjustments)
