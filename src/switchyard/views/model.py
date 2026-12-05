"""Page models: every number with the lines it comes from (PHASE-3-PLAN.md 5.2, D-081). Pure.

A page is a list of blocks (headings, paragraphs, tables, lists). Every value that came from the input is a
:class:`Num`, :class:`Stamp` or :class:`Text` carrying ``refs`` (the closed reference grammar of plan 5.2)
and a ``rule`` (how the value follows from those lines). Plain ``str`` parts are template text and hold no
digit. Nothing here formats a number or writes markup: that is ``views/html.py``'s job.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from switchyard.clock import day_of
from switchyard.exceptions import section, unsettled_reserve_seqs
from switchyard.models import (
    OVER_HARD_LIMIT,
    SOFT_LIMIT_CROSSED,
    UNSETTLED,
    DetailValue,
    EntryKind,
    LedgerEntry,
    Overage,
    ReportRow,
    TeamConfig,
    Trace,
)
from switchyard.report import daily_rows
from switchyard.trace import Difference, ReconcileError, reconcile
from switchyard.views.sources import ViewInputs

# --- value types -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Num:
    """An integer shown with comma grouping, or as USD with ``format_usd`` when ``usd``."""

    value: int
    refs: tuple[str, ...]
    rule: str
    usd: bool = False


@dataclass(frozen=True)
class Stamp:
    """A time in milliseconds since the epoch, shown with ``format_utc``."""

    ms: int
    refs: tuple[str, ...]
    rule: str


@dataclass(frozen=True)
class Text:
    """Text from the input (a name, a memo, a period, a day, a difference), shown escaped."""

    value: str
    refs: tuple[str, ...]
    rule: str


@dataclass(frozen=True)
class Link:
    href: str
    parts: tuple[Inline, ...]


Inline = Num | Stamp | Text | Link | str
Cell = tuple[Inline, ...]


@dataclass(frozen=True)
class Heading:
    level: int
    parts: tuple[Inline, ...]


@dataclass(frozen=True)
class Para:
    parts: tuple[Inline, ...]
    banner: bool = False


@dataclass(frozen=True)
class Table:
    caption: tuple[Inline, ...]
    headers: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    row_ids: tuple[str | None, ...] = ()


@dataclass(frozen=True)
class Bullets:
    items: tuple[tuple[Inline, ...], ...]


Block = Heading | Para | Table | Bullets


@dataclass(frozen=True)
class PageModel:
    path: str  # relative, "/" separated
    kind: str  # the page's kind, for the title and the h1; no digit
    h1: tuple[Inline, ...]
    blocks: tuple[Block, ...]


# --- references (plan 5.2 grammar) -------------------------------------------------------------------------


def ref_l(seq: int) -> str:
    return f"L{seq}"


def ref_t(n: int) -> str:
    return f"T{n}"


def ref_ta(n: int, k: int) -> str:
    return f"T{n}.a{k}"


def ref_te(n: int, i: int) -> str:
    return f"T{n}.e{i}"


def ref_tr(n: int, i: int) -> str:
    return f"T{n}.r{i}"


def ref_k(t: int, name: str) -> str:
    return f"K{t}.{name}"


def ref_r(i: int) -> str:
    return f"R{i}"


REF_S = "S"


# --- shared facts ------------------------------------------------------------------------------------------

FAILED_OUTCOMES = ("timeout", "server_error", "rate_limited")
BREAKER_CODES = ("probe", "breaker_opened", "breaker_closed", "breaker_open_skip")
STATE_AFTER = {"probe": "half_open", "breaker_opened": "open", "breaker_closed": "closed"}
NO_RETRY_REASONS = ("max_attempts", "per_request_retry_limit", "breaker_open", "retry_budget_exhausted")
DETAIL_KEYS = (
    "tier",
    "worst_case_micro",
    "declared_latency_ms",
    "max_latency_ms",
    "max_cost_micro",
    "reason",
    "provider",
    "amount_micro",
    "spent_micro",
    "held_micro",
    "ceiling_micro",
    "models",
)
TEAM_FIELDS = ("soft_limit_micro", "hard_limit_micro", "overage", "overage_cap_micro")


@dataclass(frozen=True)
class Facts:
    """Everything computed once per run and shared by the pages."""

    inputs: ViewInputs
    explained: frozenset[int]
    differences: tuple[Difference, ...]
    by_seq: dict[int, LedgerEntry] = field(default_factory=dict)
    team_index: dict[str, int] = field(default_factory=dict)

    @property
    def traces(self) -> tuple[Trace, ...]:
        return self.inputs.traces

    @property
    def entries(self) -> tuple[LedgerEntry, ...]:
        return self.inputs.entries

    def team_config(self, team: str) -> TeamConfig | None:
        return self.inputs.team_map.get(team)

    def trace_file(self, n: int) -> str:
        return trace_file_name(n, len(self.traces))


def facts(inputs: ViewInputs) -> Facts:
    explained = unsettled_reserve_seqs(inputs.traces, inputs.entries)
    differences = reconcile(inputs.traces, inputs.entries, explained_reserves=explained)
    by_seq: dict[int, LedgerEntry] = {}
    for entry in inputs.entries:
        by_seq.setdefault(entry.seq, entry)
    team_index = {name: index for index, (name, _) in enumerate(inputs.teams, start=1)}
    return Facts(inputs, explained, tuple(differences), by_seq, team_index)


def trace_file_name(n: int, total: int) -> str:
    """``T000001.html``: the trace's line number, zero-padded to at least six digits (D-082)."""
    width = max(6, len(str(total)))
    return f"T{n:0{width}d}.html"


def _sorted_refs(refs: Iterable[str]) -> tuple[str, ...]:
    """Unique references in a fixed order: by kind letter, then by every number in them."""

    def key(ref: str) -> tuple[str, tuple[int, ...], str]:
        numbers: list[int] = []
        current = ""
        for char in ref:
            if char.isdigit():
                current += char
            elif current:
                numbers.append(int(current))
                current = ""
        if current:
            numbers.append(int(current))
        return (ref[0], tuple(numbers), ref)

    return tuple(sorted(set(refs), key=key))


def _count(items: Sequence[str], rule: str) -> Num:
    return Num(len(items), _sorted_refs(items), rule)


# --- common header -----------------------------------------------------------------------------------------


def source_text(f: Facts) -> Text:
    return Text(f.inputs.label, (REF_S,), "label")


def header_blocks(f: Facts) -> tuple[Block, ...]:
    blocks: list[Block] = [Para(("Source: ", source_text(f)))]
    if f.differences:
        refs = tuple(ref_r(i) for i in range(1, len(f.differences) + 1))
        blocks.append(
            Para(
                (
                    "Reconcile found ",
                    Num(len(f.differences), refs, "count:differences"),
                    " differences between the traces and the ledger. The pages below still show every "
                    "line; the overview lists each difference. The daily report is not built from a run "
                    "that does not reconcile.",
                ),
                banner=True,
            )
        )
    elif f.explained:
        blocks.append(
            Para(
                (
                    "Reconcile found no difference between the traces and the ledger other than the "
                    "unsettled holds listed on the budgets and daily pages.",
                )
            )
        )
    else:
        blocks.append(Para(("Reconcile found no difference between the traces and the ledger.",)))
    return tuple(blocks)


def difference_items(f: Facts) -> tuple[tuple[Inline, ...], ...]:
    return tuple((Text(str(d), (ref_r(i),), "difference"),) for i, d in enumerate(f.differences, start=1))


# --- index -------------------------------------------------------------------------------------------------


def index_model(f: Facts) -> PageModel:
    blocks: list[Block] = list(header_blocks(f))
    blocks.append(Heading(2, ("Reconcile",)))
    if f.differences:
        blocks.append(Bullets(difference_items(f)))
    else:
        blocks.append(Para(("No difference.",)))
    blocks.append(Heading(2, ("What the run holds",)))
    traces = [ref_t(n) for n in range(1, len(f.traces) + 1)]
    lines = [ref_l(e.seq) for e in f.entries]
    blocks.append(
        Bullets(
            (
                ("Traces: ", _count(traces, "count:traces")),
                ("Ledger lines: ", _count(lines, "count:ledger")),
            )
        )
    )
    blocks.append(Heading(2, ("Pages",)))
    blocks.append(
        Bullets(
            (
                (Link("budgets.html", ("Budgets",)), ": spend, holds and limits per team and period"),
                (Link("ledger.html", ("Ledger",)), ": every entry in order"),
                (Link("breakers.html", ("Breakers",)), ": breaker state changes recorded on traces"),
                (Link("traces/index.html", ("Traces",)), ": every request, with its route and attempts"),
                (Link("daily.html", ("Daily report",)), ": cost per team and UTC day"),
            )
        )
    )
    return PageModel("index.html", "Overview", ("Overview",), tuple(blocks))


# --- budgets -----------------------------------------------------------------------------------------------


def _team_name(f: Facts, team: str) -> Text:
    index = f.team_index.get(team)
    if index is not None:
        return Text(team, (ref_k(index, "team"),), "limit:team")
    first = next(e for e in f.entries if e.team == team)
    return Text(team, (ref_l(first.seq),), "entry:team")


def _closed_reserves(f: Facts) -> set[int]:
    return {
        e.ref_seq
        for e in f.entries
        if e.kind in (EntryKind.SETTLE, EntryKind.RELEASE) and e.ref_seq is not None
    }


def _budget_row(f: Facts, team: str, period: str, closed: set[int]) -> tuple[Cell, ...]:
    lines = [e for e in f.entries if e.team == team and e.period == period]
    spent_lines = [e for e in lines if e.kind in (EntryKind.SETTLE, EntryKind.ADJUSTMENT)]
    held_lines = [e for e in lines if e.kind is EntryKind.RESERVE and e.seq not in closed]
    adjustments = [e for e in lines if e.kind is EntryKind.ADJUSTMENT]
    spent_refs = _sorted_refs(ref_l(e.seq) for e in spent_lines)
    spent = sum(e.amount_micro for e in spent_lines)
    held = sum(e.amount_micro for e in held_lines)
    held_refs = _sorted_refs(ref_l(e.seq) for e in held_lines)

    def reserves_with(flag: str) -> Num:
        found = [ref_l(e.seq) for e in lines if e.kind is EntryKind.RESERVE and flag in e.flags]
        return _count(found, f"count:reserve_flag:{flag}")

    unsettled = [ref_l(e.seq) for e in lines if e.kind is EntryKind.RELEASE and UNSETTLED in e.flags]
    cells: list[Cell] = [
        (Text(period, _sorted_refs(ref_l(e.seq) for e in lines), "key:period"),),
        (Num(spent, spent_refs, "spent"),),
        (Num(held, held_refs, "held"),),
        (Num(spent + held, _sorted_refs((*spent_refs, *held_refs)), "committed"),),
    ]
    index = f.team_index.get(team)
    config = f.team_config(team)
    if index is None or config is None:
        cells += [(), (), (), (), (), ()]
    else:
        budget = config.budget

        def k(name: str) -> str:
            return ref_k(index, name)

        cap_counts = budget.overage is Overage.ALLOW_WITH_FLAG
        cells += [
            (Num(budget.soft_limit_micro, (k("soft_limit_micro"),), "limit:soft_limit_micro"),),
            (Num(budget.hard_limit_micro, (k("hard_limit_micro"),), "limit:hard_limit_micro"),),
            (Text(budget.overage.value, (k("overage"),), "limit:overage"),),
            (Num(budget.overage_cap_micro, (k("overage_cap_micro"),), "limit:overage_cap_micro"),),
            (
                Num(
                    budget.hard_limit_micro + (budget.overage_cap_micro if cap_counts else 0),
                    (k("hard_limit_micro"), k("overage"), k("overage_cap_micro")),
                    "ceiling",
                ),
            ),
            (
                Num(
                    budget.hard_limit_micro - spent,
                    _sorted_refs((*spent_refs, k("hard_limit_micro"))),
                    "remaining",
                ),
            ),
        ]
    cells += [
        (
            Num(
                sum(e.amount_micro for e in adjustments),
                _sorted_refs(ref_l(e.seq) for e in adjustments),
                "sum:adjustments",
            ),
        ),
        (reserves_with(SOFT_LIMIT_CROSSED),),
        (reserves_with(OVER_HARD_LIMIT),),
        (_count(unsettled, "count:unsettled_release"),),
    ]
    return tuple(cells)


BUDGET_HEADERS = (
    "period",
    "spent µUSD",
    "held µUSD",
    "committed µUSD",
    "soft limit µUSD",
    "hard limit µUSD",
    "overage policy",
    "overage cap µUSD",
    "ceiling µUSD",
    "remaining µUSD (hard limit minus spent)",
    "adjustments µUSD",
    "reserves above the soft limit",
    "reserves above the hard limit",
    "unsettled releases",
)


def budgets_model(f: Facts) -> PageModel:
    blocks: list[Block] = list(header_blocks(f))
    blocks.append(
        Para(
            (
                "One row per team and UTC calendar month with at least one ledger line, as of the last line. "
                "Spent is settles plus adjustments; held is reserves not yet closed; committed is both. "
                "Limits come from the team config.",
            )
        )
    )
    closed = _closed_reserves(f)
    teams = sorted({name for name, _ in f.inputs.teams} | {e.team for e in f.entries})
    for team in teams:
        name = _team_name(f, team)
        blocks.append(Heading(2, ("Team ", name)))
        periods = sorted({e.period for e in f.entries if e.team == team})
        if not periods:
            blocks.append(Para(("This team has no ledger entries.",)))
            continue
        if f.team_config(team) is None:
            blocks.append(Para(("This team is not in the team config, so its limits are blank.",)))
        rows = tuple(_budget_row(f, team, period, closed) for period in periods)
        blocks.append(Table(("Budget by period for team ", name), BUDGET_HEADERS, rows))
    blocks += exceptions_blocks(f)
    return PageModel("budgets.html", "Budgets", ("Budgets",), tuple(blocks))


# --- unsettled holds and adjustments (plan 5.4) ------------------------------------------------------------


def _entry(e: LedgerEntry, name: str) -> Num | Stamp | Text:
    ref = (ref_l(e.seq),)
    rule = f"entry:{name}"
    if name == "ts_ms":
        return Stamp(e.ts_ms, ref, rule)
    value = getattr(e, name)
    if isinstance(value, int):
        return Num(value, ref, rule)
    if isinstance(value, tuple):
        return Text(", ".join(value), ref, rule)
    return Text("" if value is None else str(value), ref, rule)


def _usd(e: LedgerEntry) -> Num:
    return Num(e.amount_micro, (ref_l(e.seq),), "entry:amount_micro", usd=True)


def exceptions_blocks(f: Facts) -> tuple[Block, ...]:
    found = section(f.traces, f.entries)
    blocks: list[Block] = [Heading(2, ("Unsettled holds and adjustments",)), Heading(3, ("Unsettled holds",))]
    if found.holds:
        rows: list[tuple[Cell, ...]] = []
        for hold in found.holds:
            release = f.by_seq[hold.release_seq]
            reserve = f.by_seq[hold.reserve_seq]
            rows.append(
                (
                    (_entry(release, "seq"),),
                    (_entry(release, "ts_ms"),),
                    (_entry(reserve, "seq"),),
                    (_entry(reserve, "ts_ms"),),
                    (_entry(reserve, "team"),),
                    (_entry(reserve, "period"),),
                    (_entry(reserve, "request_id"),),
                    (_entry(reserve, "attempt"),),
                    (_entry(reserve, "amount_micro"),),
                    (_usd(reserve),),
                    (Num(hold.age_ms, (ref_l(release.seq), ref_l(reserve.seq)), "age"),),
                )
            )
        blocks.append(
            Table(
                ("Holds released by sweep with the unsettled flag",),
                (
                    "release seq",
                    "released at",
                    "reserve seq",
                    "reserved at",
                    "team",
                    "period",
                    "request",
                    "attempt",
                    "amount held µUSD",
                    "amount held USD",
                    "age at release (ms)",
                ),
                tuple(rows),
            )
        )
        blocks.append(
            Para(
                (
                    "Each hold was released with spend zero. If the provider did bill, the fix is a manual "
                    "adjustment (PRD section six point one).",
                )
            )
        )
    else:
        blocks.append(Para(("None.",)))
    blocks.append(Heading(3, ("Adjustments",)))
    if found.adjustments:
        adj_rows = tuple(
            (
                (_entry(e, "seq"),),
                (_entry(e, "ts_ms"),),
                (_entry(e, "team"),),
                (_entry(e, "period"),),
                (_entry(e, "amount_micro"),),
                (_usd(e),),
                (_entry(e, "memo"),),
            )
            for e in (f.by_seq[a.seq] for a in found.adjustments)
        )
        blocks.append(
            Table(
                ("Adjustments in the ledger",),
                ("seq", "at", "team", "period", "amount µUSD", "amount USD", "memo"),
                adj_rows,
            )
        )
    else:
        blocks.append(Para(("None.",)))
    return tuple(blocks)


# --- ledger ------------------------------------------------------------------------------------------------


def _seq_link(f: Facts, seq: int, prefix: str, cell: Num) -> Inline:
    """A link to ``#L<seq>`` when that entry exists, else the number alone (a broken run)."""
    if seq in f.by_seq:
        return Link(f"{prefix}#L{seq}", (cell,))
    return cell


def ledger_model(f: Facts) -> PageModel:
    blocks: list[Block] = list(header_blocks(f))
    if not f.entries:
        blocks.append(Para(("The ledger is empty.",)))
        return PageModel("ledger.html", "Ledger", ("Ledger",), tuple(blocks))
    rows: list[tuple[Cell, ...]] = []
    ids: list[str | None] = []
    seen: set[int] = set()
    for e in f.entries:
        ref_cell: Cell = ()
        if e.ref_seq is not None:
            ref_cell = (_seq_link(f, e.ref_seq, "", Num(e.ref_seq, (ref_l(e.seq),), "entry:ref_seq")),)
        rows.append(
            (
                (_entry(e, "seq"),),
                (_entry(e, "ts_ms"),),
                (_entry(e, "team"),),
                (_entry(e, "period"),),
                (_entry(e, "kind"),),
                (_entry(e, "request_id"),) if e.request_id is not None else (),
                (_entry(e, "attempt"),) if e.attempt is not None else (),
                (_entry(e, "amount_micro"),),
                (_usd(e),),
                ref_cell,
                (_entry(e, "flags"),) if e.flags else (),
                (_entry(e, "memo"),) if e.memo else (),
            )
        )
        ids.append(None if e.seq in seen else f"L{e.seq}")
        seen.add(e.seq)
    blocks.append(
        Table(
            ("Every ledger entry in file order",),
            (
                "seq",
                "at",
                "team",
                "period",
                "kind",
                "request",
                "attempt",
                "amount µUSD",
                "amount USD",
                "closes reserve",
                "flags",
                "memo",
            ),
            tuple(rows),
            tuple(ids),
        )
    )
    return PageModel("ledger.html", "Ledger", ("Ledger",), tuple(blocks))


# --- breakers (plan 5.3, D-083) ----------------------------------------------------------------------------


@dataclass(frozen=True)
class BreakerItem:
    """One trace item attributed to a provider."""

    ref: str
    kind: str  # "attempt" or an event code
    n: int
    index: int
    at_ms: int
    failed: bool = False
    reason: str = ""


def attempt_before(trace: Trace, at_ms: int, model: str) -> str | None:
    """The provider of the latest attempt on ``model`` that finished at or before ``at_ms`` (D-099)."""
    best: tuple[int, int, str] | None = None
    for a in trace.attempts:
        if a.model == model and a.finished_ms <= at_ms:
            candidate = (a.finished_ms, a.attempt, a.provider)
            if best is None or candidate > best:
                best = candidate
    return None if best is None else best[2]


def provider_items(f: Facts) -> dict[str, list[BreakerItem]]:
    """Attempts, breaker events and retry events, each under the provider it belongs to."""
    items: dict[str, list[BreakerItem]] = defaultdict(list)
    for n, trace in enumerate(f.traces, start=1):
        for k, a in enumerate(trace.attempts, start=1):
            items[a.provider].append(
                BreakerItem(ref_ta(n, k), "attempt", n, k, a.started_ms, a.outcome.value in FAILED_OUTCOMES)
            )
        for i, event in enumerate(trace.events, start=1):
            provider: str | None = None
            if event.code in ("probe", "breaker_opened", "breaker_closed"):
                provider = event.subject or None
            elif event.code == "breaker_open_skip":
                value = event.detail.get("provider")
                provider = value if isinstance(value, str) and value else None
            elif event.code in ("retry", "no_retry"):
                provider = attempt_before(trace, event.at_ms, event.subject)
            if provider is None:
                continue
            reason = event.detail.get("reason", "")
            items[provider].append(
                BreakerItem(
                    ref_te(n, i),
                    event.code,
                    n,
                    i,
                    event.at_ms,
                    reason=reason if isinstance(reason, str) else "",
                )
            )
    return items


def _provider_text(provider: str, items: Sequence[BreakerItem]) -> Text:
    return Text(provider, _sorted_refs(item.ref for item in items), "key:provider")


def _trace_link(f: Facts, n: int, prefix: str) -> Link:
    trace = f.traces[n - 1]
    parts: tuple[Inline, ...] = (
        (Text(trace.request_id, (ref_t(n),), "field:request_id"),)
        if trace.request_id
        else ("(no request id)",)
    )
    return Link(f"{prefix}{f.trace_file(n)}", parts)


BREAKER_SUMMARY: tuple[tuple[str, str], ...] = (
    ("attempts", "count:attempt"),
    ("failed attempts", "count:failed_attempt"),
    ("probes", "count:event:probe"),
    ("opened", "count:event:breaker_opened"),
    ("closed", "count:event:breaker_closed"),
    ("skipped calls", "count:event:breaker_open_skip"),
    ("retries", "count:event:retry"),
    *((f"no retry: {reason}", f"count:no_retry:{reason}") for reason in NO_RETRY_REASONS),
)


def summary_matches(rule: str, item: BreakerItem) -> bool:
    """Whether ``item`` is one of the items a breaker-summary ``count`` rule counts."""
    if rule == "count:attempt":
        return item.kind == "attempt"
    if rule == "count:failed_attempt":
        return item.kind == "attempt" and item.failed
    if rule.startswith("count:event:"):
        return item.kind == rule.removeprefix("count:event:")
    if rule.startswith("count:no_retry:"):
        return item.kind == "no_retry" and item.reason == rule.removeprefix("count:no_retry:")
    raise ValueError(rule)


def breakers_model(f: Facts) -> PageModel:
    blocks: list[Block] = list(header_blocks(f))
    blocks.append(
        Para(
            (
                "This page shows breaker state changes recorded on traces (PRD section five point two), "
                "not a continuous state: an open breaker becomes half open only when a request asks. "
                "Retry and no-retry events are counted against the provider of the attempt they follow.",
            )
        )
    )
    by_provider = provider_items(f)
    providers = sorted(by_provider)
    if not providers:
        blocks.append(Para(("No trace has an attempt or a breaker event.",)))
    for provider in providers:
        items = by_provider[provider]
        name = _provider_text(provider, items)
        blocks.append(Heading(2, ("Provider ", name)))
        events = sorted((i for i in items if i.kind in BREAKER_CODES), key=lambda i: (i.at_ms, i.n, i.index))
        if not events:
            blocks.append(Para(("No breaker state change or skipped call is recorded for this provider.",)))
            continue
        rows: list[tuple[Cell, ...]] = []
        for item in events:
            event = f.traces[item.n - 1].events[item.index - 1]
            rows.append(
                (
                    (Stamp(event.at_ms, (item.ref,), "field:at_ms"),),
                    (Text(event.code, (item.ref,), "field:code"),),
                    (STATE_AFTER.get(event.code, "unchanged"),),
                    (_trace_link(f, item.n, "traces/"),),
                )
            )
        blocks.append(
            Table(
                ("Breaker timeline for provider ", name),
                ("at", "event", "state after", "trace"),
                tuple(rows),
            )
        )
    if providers:
        blocks.append(Heading(2, ("Counts per provider",)))
        summary: list[tuple[Cell, ...]] = []
        for provider in providers:
            items = by_provider[provider]
            row: list[Cell] = [(_provider_text(provider, items),)]
            for _, rule in BREAKER_SUMMARY:
                row.append((_count([i.ref for i in items if summary_matches(rule, i)], rule),))
            summary.append(tuple(row))
        blocks.append(
            Table(
                ("Attempts, breaker events and retries per provider",),
                ("provider", *(label for label, _ in BREAKER_SUMMARY)),
                tuple(summary),
            )
        )
    return PageModel("breakers.html", "Breakers", ("Breakers",), tuple(blocks))


# --- traces ------------------------------------------------------------------------------------------------


def _field(n: int, value: int | str, name: str, ref: str | None = None) -> Num | Text:
    refs = (ref or ref_t(n),)
    if isinstance(value, int):
        return Num(value, refs, f"field:{name}")
    return Text(value, refs, f"field:{name}")


def trace_index_model(f: Facts) -> PageModel:
    blocks: list[Block] = list(header_blocks(f))
    if not f.traces:
        blocks.append(Para(("This run has no traces.",)))
        return PageModel("traces/index.html", "Traces", ("Traces",), tuple(blocks))
    rows: list[tuple[Cell, ...]] = []
    for n, trace in enumerate(f.traces, start=1):
        rows.append(
            (
                (_trace_link(f, n, ""),),
                (_field(n, trace.team, "team"),),
                (_field(n, trace.status.value, "status"),),
                (_field(n, trace.cache.value, "cache"),),
                (_field(n, trace.cost_micro, "cost_micro"),),
                (_count([ref_ta(n, k) for k in range(1, len(trace.attempts) + 1)], "count:attempt"),),
                (Stamp(trace.arrived_ms, (ref_t(n),), "field:arrived_ms"),),
            )
        )
    blocks.append(
        Table(
            ("Every trace in file order",),
            ("request", "team", "status", "cache", "cost µUSD", "attempts", "arrived"),
            tuple(rows),
        )
    )
    return PageModel("traces/index.html", "Traces", ("Traces",), tuple(blocks))


def _detail_parts(detail: dict[str, DetailValue], ref: str, skip: Sequence[str] = ()) -> tuple[Inline, ...]:
    parts: list[Inline] = []
    unknown = False
    for key in sorted(detail):
        if key in skip:
            continue
        if key not in DETAIL_KEYS:
            unknown = True
            continue
        value = detail[key]
        if parts:
            parts.append("; ")
        parts.append(f"{key} ")
        rule = f"field:detail.{key}"
        if isinstance(value, int):
            parts.append(Num(value, (ref,), rule))
        elif isinstance(value, str):
            parts.append(Text(value, (ref,), rule))
        else:
            parts.append(Text(", ".join(value), (ref,), rule))
    if unknown:
        parts.append(("; " if parts else "") + "other detail keys are not shown")
    return tuple(parts)


def trace_model(f: Facts, n: int) -> PageModel:
    trace = f.traces[n - 1]
    t = ref_t(n)
    blocks: list[Block] = list(header_blocks(f))
    usd = Num(trace.cost_micro, (t,), "field:cost_micro", usd=True)
    request_rows: list[tuple[Cell, ...]] = [
        (("request id",), (_field(n, trace.request_id, "request_id"),)),
        (("team",), (_field(n, trace.team, "team"),)),
        (("app",), (_field(n, trace.app, "app"),)),
        (("use case",), (_field(n, trace.use_case, "use_case"),)),
        (("task class",), (_field(n, trace.task_class, "task_class"),)),
        (("data tags",), (_field(n, ", ".join(trace.data_tags), "data_tags"),)),
        (("model hint",), (_field(n, trace.model_hint, "model_hint"),)),
        (("config version",), (_field(n, trace.config_version, "config_version"),)),
        (("arrived",), (Stamp(trace.arrived_ms, (t,), "field:arrived_ms"),)),
        (("finished",), (Stamp(trace.finished_ms, (t,), "field:finished_ms"),)),
        (("duration (ms)",), (Num(trace.finished_ms - trace.arrived_ms, (t,), "duration"),)),
        (("status",), (_field(n, trace.status.value, "status"),)),
        (("cache",), (_field(n, trace.cache.value, "cache"),)),
        (("avoided µUSD (estimate, not in the ledger)",), (_field(n, trace.avoided_micro, "avoided_micro"),)),
        (("cost µUSD",), (_field(n, trace.cost_micro, "cost_micro"),)),
        (("cost USD",), (usd,)),
        (("flags",), (_field(n, ", ".join(trace.flags), "flags"),)),
    ]
    blocks.append(Heading(2, ("Request",)))
    blocks.append(Table(("Request fields",), ("field", "value"), tuple(request_rows)))
    blocks.append(Heading(2, ("Route",)))
    route = trace.route
    if route is None:
        blocks.append(Para(("No route decision was recorded for this request.",)))
    else:
        chain: Cell = (
            (Text(", ".join(route.chain), (t,), "field:route.chain"),) if route.chain else ("empty chain",)
        )
        blocks.append(
            Table(
                ("Route decision",),
                ("field", "value"),
                (
                    (("rule",), (Text(route.rule_id, (t,), "field:route.rule_id"),)),
                    (("max latency (ms)",), (Num(route.max_latency_ms, (t,), "field:route.max_latency_ms"),)),
                    (("max cost µUSD",), (Num(route.max_cost_micro, (t,), "field:route.max_cost_micro"),)),
                    (("chain",), chain),
                ),
            )
        )
        reason_rows: list[tuple[Cell, ...]] = []
        for i, reason in enumerate(route.reasons, start=1):
            r = ref_tr(n, i)

            def known(key: str, ref: str = r, detail: dict[str, DetailValue] = reason.detail) -> Cell:
                value = detail.get(key)
                if isinstance(value, int):
                    return (Num(value, (ref,), f"field:detail.{key}"),)
                if isinstance(value, str):
                    return (Text(value, (ref,), f"field:detail.{key}"),)
                return ()

            reason_rows.append(
                (
                    (Text(reason.code, (r,), "field:code"),),
                    (Text(reason.subject, (r,), "field:subject"),),
                    known("tier"),
                    known("worst_case_micro"),
                    known("declared_latency_ms"),
                    _detail_parts(reason.detail, r, ("tier", "worst_case_micro", "declared_latency_ms")),
                )
            )
        blocks.append(
            Table(
                ("Route reasons in order",),
                ("reason", "subject", "tier", "worst case µUSD", "declared latency (ms)", "other detail"),
                tuple(reason_rows),
            )
        )
    blocks.append(Heading(2, ("Events",)))
    if trace.events:
        event_rows = tuple(
            (
                (Stamp(event.at_ms, (ref_te(n, i),), "field:at_ms"),),
                (Text(event.code, (ref_te(n, i),), "field:code"),),
                (Text(event.subject, (ref_te(n, i),), "field:subject"),) if event.subject else (),
                _detail_parts(event.detail, ref_te(n, i)),
            )
            for i, event in enumerate(trace.events, start=1)
        )
        blocks.append(Table(("Events in order",), ("at", "event", "subject", "detail"), event_rows))
    else:
        blocks.append(Para(("No events.",)))
    blocks.append(Heading(2, ("Attempts",)))
    if trace.attempts:
        attempt_rows: list[tuple[Cell, ...]] = []
        for k, a in enumerate(trace.attempts, start=1):
            ref = ref_ta(n, k)

            def af(value: int | str, name: str, ref: str = ref) -> Cell:
                return (_field(n, value, name, ref),)

            attempt_rows.append(
                (
                    af(a.attempt, "attempt"),
                    af(a.provider, "provider"),
                    af(a.model, "model"),
                    (Stamp(a.started_ms, (ref,), "field:started_ms"),),
                    (Stamp(a.finished_ms, (ref,), "field:finished_ms"),),
                    (Num(a.finished_ms - a.started_ms, (ref,), "duration"),),
                    af(a.outcome.value, "outcome"),
                    af(a.input_tokens, "input_tokens"),
                    af(a.output_tokens, "output_tokens"),
                    af(a.reserved_micro, "reserved_micro"),
                    af(a.cost_micro, "cost_micro"),
                    af(a.period, "period"),
                    (
                        _seq_link(
                            f,
                            a.reserve_seq,
                            "../ledger.html",
                            Num(a.reserve_seq, (ref,), "field:reserve_seq"),
                        ),
                    ),
                    (
                        _seq_link(
                            f, a.settle_seq, "../ledger.html", Num(a.settle_seq, (ref,), "field:settle_seq")
                        ),
                    ),
                )
            )
        blocks.append(
            Table(
                ("Attempts in order",),
                (
                    "attempt",
                    "provider",
                    "model",
                    "started",
                    "finished",
                    "duration (ms)",
                    "outcome",
                    "input tokens",
                    "output tokens",
                    "reserved µUSD",
                    "cost µUSD",
                    "period",
                    "reserve seq",
                    "settle seq",
                ),
                tuple(attempt_rows),
            )
        )
    else:
        blocks.append(Para(("No attempts.",)))
    h1: tuple[Inline, ...] = (
        ("Trace ", Text(trace.request_id, (t,), "field:request_id"))
        if trace.request_id
        else ("Trace with no request id",)
    )
    return PageModel(f"traces/{f.trace_file(n)}", "Trace", h1, tuple(blocks))


# --- daily -------------------------------------------------------------------------------------------------

DAILY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("requests", "requests"),
    ("ok", "ok"),
    ("no_route", "no_route"),
    ("denied_budget", "denied_budget"),
    ("failed_exhausted", "failed_exhausted"),
    ("bad_request", "bad_request"),
    ("unknown_team", "unknown_team"),
    ("cache_hits", "cache hits"),
    ("attempts", "attempts"),
    ("failed_attempts", "failed attempts"),
    ("input_tokens", "input tokens"),
    ("output_tokens", "output tokens"),
    ("cost_micro", "cost µUSD"),
    ("cost_usd", "cost USD"),
    ("avoided_micro", "avoided µUSD (estimate, not in the ledger)"),
    ("adjustments_micro", "adjustments µUSD"),
    ("soft_limit_crossed", "requests with reserves above the soft limit"),
    ("over_hard_limit", "requests with reserves above the hard limit"),
    ("downgraded", "downgraded"),
    ("fallback_used", "fallback used"),
    ("spent_micro", "period-to-date spent µUSD"),
    ("soft_limit_micro", "soft limit µUSD"),
    ("hard_limit_micro", "hard limit µUSD"),
    ("remaining_micro", "remaining µUSD"),
)
ARRIVAL_COLUMNS = frozenset(
    {
        "requests",
        "ok",
        "no_route",
        "denied_budget",
        "failed_exhausted",
        "bad_request",
        "unknown_team",
        "cache_hits",
        "avoided_micro",
        "soft_limit_crossed",
        "over_hard_limit",
        "downgraded",
        "fallback_used",
    }
)
ATTEMPT_COLUMNS = frozenset(
    {"attempts", "failed_attempts", "input_tokens", "output_tokens", "cost_micro", "cost_usd"}
)


@dataclass(frozen=True)
class DayItems:
    arrivals: tuple[str, ...]
    attempts: tuple[str, ...]
    adjustments: tuple[str, ...]
    spent: tuple[str, ...]
    key: tuple[str, ...]


def _day_items(f: Facts, team: str, day: str) -> DayItems:
    arrivals = [
        ref_t(n) for n, t in enumerate(f.traces, start=1) if t.team == team and day_of(t.arrived_ms) == day
    ]
    attempts: list[str] = []
    for n, trace in enumerate(f.traces, start=1):
        if trace.team != team:
            continue
        for k, a in enumerate(trace.attempts, start=1):
            reserve = f.by_seq.get(a.reserve_seq)
            if reserve is not None and day_of(reserve.ts_ms) == day:
                attempts.append(ref_ta(n, k))
    adjustments = [
        ref_l(e.seq)
        for e in f.entries
        if e.kind is EntryKind.ADJUSTMENT and e.team == team and day_of(e.ts_ms) == day
    ]
    period = day[:7]
    spent: list[str] = []
    for e in f.entries:
        if e.team != team or e.period != period:
            continue
        if e.kind is EntryKind.ADJUSTMENT and day_of(e.ts_ms) <= day:
            spent.append(ref_l(e.seq))
        elif e.kind is EntryKind.SETTLE and e.ref_seq is not None:
            reserve = f.by_seq.get(e.ref_seq)
            if reserve is not None and day_of(reserve.ts_ms) <= day:
                spent.append(ref_l(e.seq))
    reserves = [
        ref_l(e.seq)
        for e in f.entries
        if e.kind in (EntryKind.RESERVE, EntryKind.ADJUSTMENT) and e.team == team and day_of(e.ts_ms) == day
    ]
    return DayItems(
        _sorted_refs(arrivals),
        _sorted_refs(attempts),
        _sorted_refs(adjustments),
        _sorted_refs(spent),
        _sorted_refs((*arrivals, *reserves)),
    )


def _daily_row(f: Facts, row: ReportRow) -> tuple[Cell, ...]:
    items = _day_items(f, row.team, row.date)
    index = f.team_index.get(row.team)
    cells: list[Cell] = [(Text(row.date, items.key, "key:day"),), (Text(row.team, items.key, "key:team"),)]
    data = row.model_dump()
    for name, _ in DAILY_COLUMNS:
        rule = f"report:{name}"
        if name in ARRIVAL_COLUMNS:
            cells.append((Num(data[name], items.arrivals, rule),))
        elif name == "cost_usd":
            cells.append((Num(row.cost_micro, items.attempts, rule, usd=True),))
        elif name in ATTEMPT_COLUMNS:
            cells.append((Num(data[name], items.attempts, rule),))
        elif name == "adjustments_micro":
            cells.append((Num(data[name], items.adjustments, rule),))
        elif name == "spent_micro":
            cells.append((Num(data[name], items.spent, rule),))
        elif data[name] is None or index is None:
            cells.append(())
        elif name in ("soft_limit_micro", "hard_limit_micro"):
            cells.append((Num(data[name], (ref_k(index, name),), rule),))
        else:  # remaining_micro
            refs = _sorted_refs((*items.spent, ref_k(index, "hard_limit_micro")))
            cells.append((Num(data[name], refs, rule),))
    return tuple(cells)


def daily_model(f: Facts) -> PageModel:
    blocks: list[Block] = list(header_blocks(f))
    try:
        rows = daily_rows(f.traces, f.entries, f.inputs.team_map, allow_unsettled=True)
    except ReconcileError:
        blocks.append(
            Para(
                (
                    "The daily report cannot be built: reconcile found differences other than "
                    "unsettled holds. They are:",
                )
            )
        )
        blocks.append(Bullets(difference_items(f)))
        blocks += exceptions_blocks(f)
        return PageModel("daily.html", "Daily report", ("Daily report",), tuple(blocks))
    if rows:
        blocks.append(
            Table(
                ("Daily cost per team and UTC day",),
                ("date", "team", *(label for _, label in DAILY_COLUMNS)),
                tuple(_daily_row(f, row) for row in rows),
            )
        )
    else:
        blocks.append(Para(("No team has an arrival, a reserve or an adjustment, so there are no rows.",)))
    blocks.append(
        Bullets(
            (
                (
                    "Requests, status counts, cache hits, flag counts and avoided cost are counted on the "
                    "UTC day the request arrived. Attempts, tokens and cost are counted on the UTC day of "
                    "each attempt's reserve, so a request that arrives before midnight and makes an attempt "
                    "after it is a request on the first day and a cost on the second.",
                ),
                ("Failed attempts count timeout, server_error and rate_limited attempts, not bad_request.",),
                (
                    "Flag columns count requests that carried the flag. The soft and hard limit flags "
                    "are set on reserves, so they describe holds at worst-case cost, not final spend.",
                ),
                (
                    "Period-to-date spent is for the UTC calendar month of the row, as of the end of the "
                    "row's day. Remaining is the hard limit minus spent. A team with no config shows blank "
                    "limits.",
                ),
            )
        )
    )
    blocks += exceptions_blocks(f)
    return PageModel("daily.html", "Daily report", ("Daily report",), tuple(blocks))


# --- the whole site ----------------------------------------------------------------------------------------


def site_models(inputs: ViewInputs) -> tuple[PageModel, ...]:
    f = facts(inputs)
    builders: list[Callable[[Facts], PageModel]] = [
        index_model,
        budgets_model,
        ledger_model,
        breakers_model,
        trace_index_model,
        daily_model,
    ]
    pages = [build(f) for build in builders]
    pages += [trace_model(f, n) for n in range(1, len(f.traces) + 1)]
    return tuple(sorted(pages, key=lambda p: p.path))
