"""Independent derivations of the view rules (PHASE-3-PLAN.md 5.2 and section 8). Test-only.

This is deliberately a second implementation, written against the Phase 1 models and PRD 8.3. It imports
nothing from ``switchyard.views`` or ``switchyard.report``. For each element that carries ``data-src`` it
re-selects, from the whole ledger, trace set and team config, the lines the element's rule must cite, and
recomputes the value. The cited set, the value and the displayed text must all match (exit criterion Y4).

Scope (D-097): the team and period, the team and day, the provider or the trace an element belongs to is read
from the lines it cites. When a rule selects no line (a sum or count over nothing), the scope is read from the
head of the element's table row instead (the first sourced element of the row, in its first cell).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from switchyard.clock import day_of, format_utc
from switchyard.models import (
    UNSETTLED,
    Attempt,
    EntryKind,
    Event,
    LedgerEntry,
    Overage,
    Reason,
    TeamConfig,
    Trace,
)
from switchyard.money import format_usd
from switchyard.trace import Difference, reconcile
from tests.views.htmlcheck import Page, Sourced

REF_RE = re.compile(
    r"^(?:L[1-9][0-9]*|T[1-9][0-9]*(?:\.[aer][1-9][0-9]*)?|K[1-9][0-9]*\.[a-z_]+|R[1-9][0-9]*|S)$"
)
FAILED = ("timeout", "server_error", "rate_limited")
TEAM_FIELDS = ("team", "soft_limit_micro", "hard_limit_micro", "overage", "overage_cap_micro")
STATUSES = ("ok", "no_route", "denied_budget", "failed_exhausted", "bad_request", "unknown_team")
FLAGS = ("soft_limit_crossed", "over_hard_limit", "downgraded", "fallback_used")


class Mismatch(AssertionError):
    pass


@dataclass
class Data:
    label: str
    traces: Sequence[Trace]
    entries: Sequence[LedgerEntry]
    teams: Sequence[tuple[str, TeamConfig]]  # sorted by name
    differences: list[Difference] = field(default_factory=list)

    def __post_init__(self) -> None:
        claimed = {a.reserve_seq for t in self.traces for a in t.attempts}
        seqs = {e.seq: e for e in reversed(self.entries)}  # the first entry with a seq wins
        explained = set()
        for e in self.entries:
            if e.kind is EntryKind.RELEASE and UNSETTLED in e.flags and e.ref_seq is not None:
                target = seqs.get(e.ref_seq)
                if target is not None and target.kind is EntryKind.RESERVE and target.seq not in claimed:
                    explained.add(target.seq)
        self.differences = reconcile(self.traces, self.entries, explained_reserves=frozenset(explained))

    # --- reference resolution ---

    def entry(self, seq: int) -> LedgerEntry:
        for e in self.entries:
            if e.seq == seq:
                return e
        raise Mismatch(f"L{seq} names no ledger line")

    def trace(self, n: int) -> Trace:
        if not 1 <= n <= len(self.traces):
            raise Mismatch(f"T{n} names no trace")
        return self.traces[n - 1]

    def team(self, t: int) -> tuple[str, TeamConfig]:
        if not 1 <= t <= len(self.teams):
            raise Mismatch(f"K{t} names no team")
        return self.teams[t - 1]

    def resolve(self, ref: str) -> object:
        if not REF_RE.match(ref):
            raise Mismatch(f"reference {ref!r} does not parse")
        if ref == "S":
            return self.label
        kind, rest = ref[0], ref[1:]
        if kind == "L":
            return self.entry(int(rest))
        if kind == "R":
            i = int(rest)
            if not 1 <= i <= len(self.differences):
                raise Mismatch(f"{ref} names no difference")
            return self.differences[i - 1]
        if kind == "K":
            t, name = rest.split(".")
            if name not in TEAM_FIELDS:
                raise Mismatch(f"{ref}: unknown team field")
            return self.team(int(t))
        number, _, sub = rest.partition(".")
        trace = self.trace(int(number))
        if not sub:
            return trace
        index = int(sub[1:])
        items: Sequence[object]
        if sub[0] == "a":
            items = trace.attempts
        elif sub[0] == "e":
            items = trace.events
        else:
            items = trace.route.reasons if trace.route else ()
        if not 1 <= index <= len(items):
            raise Mismatch(f"{ref} names no item")
        return items[index - 1]


# --- independent selections --------------------------------------------------------------------------------


def _l(seqs: Sequence[int]) -> set[str]:
    return {f"L{s}" for s in seqs}


def ledger_scope(data: Data, refs: Sequence[str]) -> set[tuple[str, str]]:
    return {(e.team, e.period) for e in (data.entry(int(r[1:])) for r in refs if r.startswith("L"))}


def spent_lines(data: Data, team: str, period: str) -> list[LedgerEntry]:
    return [
        e
        for e in data.entries
        if e.team == team and e.period == period and e.kind in (EntryKind.SETTLE, EntryKind.ADJUSTMENT)
    ]


def held_lines(data: Data, team: str, period: str) -> list[LedgerEntry]:
    closers = {e.ref_seq for e in data.entries if e.kind in (EntryKind.SETTLE, EntryKind.RELEASE)}
    return [
        e
        for e in data.entries
        if e.team == team and e.period == period and e.kind is EntryKind.RESERVE and e.seq not in closers
    ]


def attempt_provider_for(trace: Trace, event: Event) -> str | None:
    """retry and no_retry name a model: the provider of the latest attempt on it finished by then."""
    found = [a for a in trace.attempts if a.model == event.subject and a.finished_ms <= event.at_ms]
    if not found:
        return None
    return max(found, key=lambda a: (a.finished_ms, a.attempt)).provider


def provider_of_item(data: Data, ref: str) -> str | None:
    item = data.resolve(ref)
    if isinstance(item, Attempt):
        return item.provider
    if isinstance(item, Event):
        if item.code in ("probe", "breaker_opened", "breaker_closed"):
            return item.subject or None
        if item.code == "breaker_open_skip":
            value = item.detail.get("provider")
            return value if isinstance(value, str) and value else None
        if item.code in ("retry", "no_retry"):
            return attempt_provider_for(data.trace(int(ref[1:].split(".")[0])), item)
    return None


def provider_refs(data: Data, provider: str) -> set[str]:
    refs: set[str] = set()
    for n, trace in enumerate(data.traces, start=1):
        for k, attempt in enumerate(trace.attempts, start=1):
            if attempt.provider == provider:
                refs.add(f"T{n}.a{k}")
        for i, _ in enumerate(trace.events, start=1):
            if provider_of_item(data, f"T{n}.e{i}") == provider:
                refs.add(f"T{n}.e{i}")
    return refs


def day_key_refs(data: Data, team: str, day: str) -> set[str]:
    refs = {
        f"T{n}" for n, t in enumerate(data.traces, start=1) if t.team == team and day_of(t.arrived_ms) == day
    }
    refs |= _l(
        [
            e.seq
            for e in data.entries
            if e.team == team
            and e.kind in (EntryKind.RESERVE, EntryKind.ADJUSTMENT)
            and day_of(e.ts_ms) == day
        ]
    )
    return refs


def day_attempts(data: Data, team: str, day: str) -> list[tuple[str, Attempt]]:
    found: list[tuple[str, Attempt]] = []
    for n, trace in enumerate(data.traces, start=1):
        if trace.team != team:
            continue
        for k, a in enumerate(trace.attempts, start=1):
            reserve = next((e for e in data.entries if e.seq == a.reserve_seq), None)
            if reserve is not None and day_of(reserve.ts_ms) == day:
                found.append((f"T{n}.a{k}", a))
    return found


def day_spent(data: Data, team: str, day: str) -> list[LedgerEntry]:
    period = day[:7]
    out: list[LedgerEntry] = []
    for e in data.entries:
        if e.team != team or e.period != period:
            continue
        if e.kind is EntryKind.ADJUSTMENT and day_of(e.ts_ms) <= day:
            out.append(e)
        if e.kind is EntryKind.SETTLE:
            reserve = next((r for r in data.entries if r.seq == e.ref_seq), None)
            if reserve is not None and day_of(reserve.ts_ms) <= day:
                out.append(e)
    return out


# --- the check ---------------------------------------------------------------------------------------------


@dataclass
class Expect:
    value: int | str
    refs: set[str] | list[str]  # a list when order matters
    usd: bool | None = None  # None: either integer form is accepted


def _team_index(data: Data, team: str) -> int | None:
    for index, (name, _) in enumerate(data.teams, start=1):
        if name == team:
            return index
    return None


def _one(refs: Sequence[str], prefix: str) -> str:
    if len(refs) != 1 or not refs[0].startswith(prefix):
        raise Mismatch(f"expected exactly one {prefix} reference, got {refs}")
    return refs[0]


def _field_value(obj: object, name: str) -> int | str:
    if name.startswith("detail."):
        assert isinstance(obj, Event | Reason)
        value = obj.detail.get(name.removeprefix("detail."))
        if value is None:
            raise Mismatch(f"no detail key {name}")
        return ", ".join(value) if isinstance(value, list) else value
    if name.startswith("route."):
        assert isinstance(obj, Trace)
        if obj.route is None:
            raise Mismatch("trace has no route")
        value = getattr(obj.route, name.removeprefix("route."))
    else:
        value = getattr(obj, name)
    if isinstance(value, tuple):
        return ", ".join(str(v) for v in value)
    if isinstance(value, int):
        return value
    return str(value)


def _scope_from_head(page: Page, item: Sourced) -> Sourced:
    head = page.row_head(item)
    if head is None or head.cell != 0 or head is item:
        raise Mismatch(f"{item.rule}: no row head to take the scope from")
    return head


def _ledger_row_scope(data: Data, page: Page, item: Sourced) -> tuple[str, str]:
    scope = ledger_scope(data, [r for r in item.refs if r.startswith("L")])
    if not scope:
        head = _scope_from_head(page, item)
        if head.rule != "key:period":
            raise Mismatch(f"{item.rule}: row head is {head.rule}, not key:period")
        scope = ledger_scope(data, head.refs)
    if len(scope) != 1:
        raise Mismatch(f"{item.rule}: cited lines span {sorted(scope)}")
    return next(iter(scope))


def _day_scope(data: Data, page: Page, item: Sourced) -> tuple[str, str]:
    head = item if item.rule == "key:day" else _scope_from_head(page, item)
    if head.rule != "key:day":
        raise Mismatch(f"{item.rule}: row head is {head.rule}, not key:day")
    teams: set[str] = set()
    days: set[str] = set()
    for ref in head.refs:
        obj = data.resolve(ref)
        if isinstance(obj, Trace):
            teams.add(obj.team)
            days.add(day_of(obj.arrived_ms))
        elif isinstance(obj, LedgerEntry):
            teams.add(obj.team)
            days.add(day_of(obj.ts_ms))
        else:
            raise Mismatch(f"key:day cites {ref}")
    if len(teams) != 1 or len(days) != 1:
        raise Mismatch(f"key:day cites items of {sorted(teams)} on {sorted(days)}")
    return next(iter(teams)), next(iter(days))


def _check_k(data: Data, refs: Sequence[str], team: str, fields: Sequence[str]) -> int:
    t = _team_index(data, team)
    if t is None:
        raise Mismatch(f"a limit is shown for {team!r}, which has no config")
    want = {f"K{t}.{name}" for name in fields}
    got = {r for r in refs if r.startswith("K")}
    if got != want:
        raise Mismatch(f"limit references {sorted(got)}, expected {sorted(want)}")
    return t


def _provider_scope(data: Data, page: Page, item: Sourced) -> str:
    head = item if item.rule == "key:provider" else _scope_from_head(page, item)
    if head.rule != "key:provider":
        raise Mismatch(f"{item.rule}: row head is {head.rule}, not key:provider")
    return head.text


def expect(data: Data, page: Page, item: Sourced) -> Expect:
    rule, refs = item.rule, item.refs
    if rule == "label":
        return Expect(data.label, {"S"})
    if rule == "difference":
        ref = _one(refs, "R")
        diff = data.resolve(ref)
        return Expect(str(diff), {ref})
    if rule == "count:differences":
        return Expect(len(data.differences), {f"R{i}" for i in range(1, len(data.differences) + 1)})
    if rule == "count:traces":
        return Expect(len(data.traces), {f"T{n}" for n in range(1, len(data.traces) + 1)})
    if rule == "count:ledger":
        return Expect(len(data.entries), _l([e.seq for e in data.entries]))
    if rule == "key:period":
        team, period = _ledger_row_scope(data, page, item)
        lines = [e.seq for e in data.entries if e.team == team and e.period == period]
        return Expect(period, _l(lines))
    if rule in (
        "spent",
        "held",
        "committed",
        "sum:adjustments",
        "count:unsettled_release",
    ) or rule.startswith("count:reserve_flag:"):
        team, period = _ledger_row_scope(data, page, item)
        spent = spent_lines(data, team, period)
        held = held_lines(data, team, period)
        if rule == "spent":
            return Expect(sum(e.amount_micro for e in spent), _l([e.seq for e in spent]))
        if rule == "held":
            return Expect(sum(e.amount_micro for e in held), _l([e.seq for e in held]))
        if rule == "committed":
            both = spent + held
            return Expect(sum(e.amount_micro for e in both), _l([e.seq for e in both]))
        if rule == "sum:adjustments":
            adj = [e for e in spent if e.kind is EntryKind.ADJUSTMENT]
            return Expect(sum(e.amount_micro for e in adj), _l([e.seq for e in adj]))
        team_lines = [e for e in data.entries if e.team == team and e.period == period]
        if rule == "count:unsettled_release":
            found = [e for e in team_lines if e.kind is EntryKind.RELEASE and UNSETTLED in e.flags]
        else:
            flag = rule.removeprefix("count:reserve_flag:")
            if flag not in ("soft_limit_crossed", "over_hard_limit"):
                raise Mismatch(f"unknown flag in {rule}")
            found = [e for e in team_lines if e.kind is EntryKind.RESERVE and flag in e.flags]
        return Expect(len(found), _l([e.seq for e in found]))
    if rule == "remaining":
        team, period = _ledger_row_scope(data, page, item)
        t = _check_k(data, refs, team, ["hard_limit_micro"])
        spent = spent_lines(data, team, period)
        hard = data.team(t)[1].budget.hard_limit_micro
        return Expect(
            hard - sum(e.amount_micro for e in spent), _l([e.seq for e in spent]) | {f"K{t}.hard_limit_micro"}
        )
    if rule == "ceiling" or rule.startswith("limit:"):
        k_refs = [r for r in refs if r.startswith("K")]
        if not k_refs:
            raise Mismatch(f"{rule} cites no team field")
        t = int(k_refs[0][1:].split(".")[0])
        name, config = data.team(t)
        if item.row is not None:  # a limit in a budget row belongs to the row's team
            head = page.row_head(item)
            if head is not None and head.rule == "key:period":
                _check_k(
                    data, refs, ledger_scope(data, head.refs).pop()[0], [r.split(".")[1] for r in k_refs]
                )
        budget = config.budget
        if rule == "ceiling":
            cap = budget.overage_cap_micro if budget.overage is Overage.ALLOW_WITH_FLAG else 0
            return Expect(
                budget.hard_limit_micro + cap,
                {f"K{t}.hard_limit_micro", f"K{t}.overage", f"K{t}.overage_cap_micro"},
            )
        field_name = rule.removeprefix("limit:")
        values: dict[str, int | str] = {
            "team": name,
            "soft_limit_micro": budget.soft_limit_micro,
            "hard_limit_micro": budget.hard_limit_micro,
            "overage": budget.overage.value,
            "overage_cap_micro": budget.overage_cap_micro,
        }
        if field_name not in values:
            raise Mismatch(f"unknown limit field {field_name}")
        return Expect(values[field_name], {f"K{t}.{field_name}"})
    if rule.startswith("entry:"):
        ref = _one(refs, "L")
        e = data.resolve(ref)
        assert isinstance(e, LedgerEntry)
        name = rule.removeprefix("entry:")
        if name not in (
            "seq",
            "ts_ms",
            "team",
            "period",
            "kind",
            "request_id",
            "attempt",
            "amount_micro",
            "ref_seq",
            "flags",
            "memo",
        ):
            raise Mismatch(f"unknown entry field {name}")
        value = getattr(e, name)
        if isinstance(value, tuple):
            value = ", ".join(value)
        elif value is None:
            raise Mismatch(f"{ref} has no {name}")
        elif not isinstance(value, int):
            value = str(value)
        return Expect(value, {ref})
    if rule == "age":
        if len(refs) != 2:
            raise Mismatch("age cites two lines")
        release, reserve = data.resolve(refs[0]), data.resolve(refs[1])
        assert isinstance(release, LedgerEntry) and isinstance(reserve, LedgerEntry)
        if release.kind is not EntryKind.RELEASE or release.ref_seq != reserve.seq:
            raise Mismatch("age: the first line must be the release that closes the second")
        return Expect(release.ts_ms - reserve.ts_ms, list(refs))
    if rule.startswith("field:"):
        ref = _one(refs, "T")
        return Expect(_field_value(data.resolve(ref), rule.removeprefix("field:")), {ref})
    if rule == "duration":
        ref = _one(refs, "T")
        obj = data.resolve(ref)
        if isinstance(obj, Trace):
            return Expect(obj.finished_ms - obj.arrived_ms, {ref})
        if isinstance(obj, Attempt):
            return Expect(obj.finished_ms - obj.started_ms, {ref})
        raise Mismatch(f"duration of {ref}")
    if rule == "key:provider":
        provider = item.text
        return Expect(provider, provider_refs(data, provider))
    if rule in ("count:attempt", "count:failed_attempt") or rule.startswith(
        ("count:event:", "count:no_retry:")
    ):
        head = page.row_head(item)
        if head is not None and head.rule == "key:provider":
            provider = _provider_scope(data, page, item)
            mine = provider_refs(data, provider)
            selected: set[str] = set()
            for ref in mine:
                obj = data.resolve(ref)
                if isinstance(obj, Attempt):
                    if rule == "count:attempt" or (
                        rule == "count:failed_attempt" and obj.outcome.value in FAILED
                    ):
                        selected.add(ref)
                elif isinstance(obj, Event):
                    if rule == f"count:event:{obj.code}":
                        selected.add(ref)
                    if obj.code == "no_retry" and rule == f"count:no_retry:{obj.detail.get('reason')}":
                        selected.add(ref)
            return Expect(len(selected), selected)
        if rule != "count:attempt" or head is None or not head.rule.startswith("field:"):
            raise Mismatch(f"{rule}: no provider or trace scope")
        n = int(_one(head.refs, "T")[1:])
        return Expect(
            len(data.trace(n).attempts), {f"T{n}.a{k}" for k in range(1, len(data.trace(n).attempts) + 1)}
        )
    if rule in ("key:day", "key:team"):
        team, day = _day_scope(data, page, item)
        return Expect(day if rule == "key:day" else team, day_key_refs(data, team, day))
    if rule.startswith("report:"):
        team, day = _day_scope(data, page, item)
        column = rule.removeprefix("report:")
        arrivals = [
            (f"T{n}", t)
            for n, t in enumerate(data.traces, start=1)
            if t.team == team and day_of(t.arrived_ms) == day
        ]
        if column in ("requests", "cache_hits", "avoided_micro", *STATUSES, *FLAGS):
            refs_a = {r for r, _ in arrivals}
            traces = [t for _, t in arrivals]
            if column == "requests":
                return Expect(len(traces), refs_a)
            if column in STATUSES:
                return Expect(sum(1 for t in traces if t.status.value == column), refs_a)
            if column == "cache_hits":
                return Expect(sum(1 for t in traces if t.cache.value == "hit"), refs_a)
            if column == "avoided_micro":
                return Expect(sum(t.avoided_micro for t in traces if t.cache.value == "hit"), refs_a)
            return Expect(sum(1 for t in traces if column in t.flags), refs_a)
        if column in (
            "attempts",
            "failed_attempts",
            "input_tokens",
            "output_tokens",
            "cost_micro",
            "cost_usd",
        ):
            on_day = day_attempts(data, team, day)
            refs_t = {r for r, _ in on_day}
            attempts = [a for _, a in on_day]
            values = {
                "attempts": len(attempts),
                "failed_attempts": sum(1 for a in attempts if a.outcome.value in FAILED),
                "input_tokens": sum(a.input_tokens for a in attempts),
                "output_tokens": sum(a.output_tokens for a in attempts),
                "cost_micro": sum(a.cost_micro for a in attempts),
                "cost_usd": sum(a.cost_micro for a in attempts),
            }
            return Expect(values[column], refs_t, usd=column == "cost_usd")
        if column == "adjustments_micro":
            adj = [
                e
                for e in data.entries
                if e.kind is EntryKind.ADJUSTMENT and e.team == team and day_of(e.ts_ms) == day
            ]
            return Expect(sum(e.amount_micro for e in adj), _l([e.seq for e in adj]))
        spent = day_spent(data, team, day)
        if column == "spent_micro":
            return Expect(sum(e.amount_micro for e in spent), _l([e.seq for e in spent]))
        if column in ("soft_limit_micro", "hard_limit_micro"):
            t = _check_k(data, refs, team, [column])
            return Expect(getattr(data.team(t)[1].budget, column), {f"K{t}.{column}"})
        if column == "remaining_micro":
            t = _check_k(data, refs, team, ["hard_limit_micro"])
            hard = data.team(t)[1].budget.hard_limit_micro
            return Expect(
                hard - sum(e.amount_micro for e in spent),
                _l([e.seq for e in spent]) | {f"K{t}.hard_limit_micro"},
            )
        raise Mismatch(f"unknown report column {column}")
    raise Mismatch(f"unknown rule {rule!r}")


def shown(item: Sourced, value: int | str, usd: bool | None) -> None:
    """The element's text and attributes must show ``value`` by the text rules of plan 5.2."""
    if item.tag == "data":
        if not isinstance(value, int):
            raise Mismatch(f"{item.rule}: a <data> element for text {value!r}")
        if item.attrs.get("value") != str(value):
            raise Mismatch(f"{item.rule}: value attribute {item.attrs.get('value')} != {value}")
        grouped, dollars = f"{value:,}", format_usd(value)
        allowed = {True: {dollars}, False: {grouped}, None: {grouped, dollars}}[usd]
        if item.text not in allowed:
            raise Mismatch(f"{item.rule}: text {item.text!r}, expected one of {sorted(allowed)}")
    elif item.tag == "time":
        if not isinstance(value, int):
            raise Mismatch(f"{item.rule}: a <time> element for text {value!r}")
        text = format_utc(value)
        if item.text != text or item.attrs.get("datetime") != text:
            raise Mismatch(f"{item.rule}: time {item.text!r}, expected {text!r}")
    else:
        if item.text != str(value):
            raise Mismatch(f"{item.rule}: text {item.text!r}, expected {value!r}")


def check(data: Data, page: Page, item: Sourced) -> None:
    for ref in item.refs:
        data.resolve(ref)
    want = expect(data, page, item)
    if isinstance(want.refs, list):
        if item.refs != want.refs:
            raise Mismatch(f"{item.rule}: cites {item.refs}, expected {want.refs} in that order")
    elif set(item.refs) != want.refs or len(item.refs) != len(set(item.refs)):
        missing = sorted(want.refs - set(item.refs))
        extra = sorted(set(item.refs) - want.refs)
        raise Mismatch(f"{item.rule}: missing {missing[:5]}, extra {extra[:5]}")
    shown(item, want.value, want.usd)
