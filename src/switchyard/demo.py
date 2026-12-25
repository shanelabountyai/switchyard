"""``switchyard demo``: the Phase 4 scripted demo (PHASE-4-PLAN.md section 2).

Four beats, each built only from existing golden cases and the Phase 3 tools: a provider outage, a budget
limit, a cache hit and a route change. Every case runs in process under the fake clock with fake providers,
exactly as the golden tests run it, and its ``expect`` blocks are checked by ``run_case``. Nothing here
changes engine behaviour, reads the system clock, opens a socket or imports the server package.

Files are written under ``out``: per case ``ledger.jsonl`` (line n is ledger ``seq`` n), ``traces.jsonl``
(line n is trace ``T<n>``) and the static views; for the route change, the policy diff as Markdown and JSON.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from switchyard.cases import CaseResult, SequentialCase, load_case, run_case
from switchyard.config_io import load_catalog, load_policy, load_sample_requests_file
from switchyard.labels import LABEL
from switchyard.models import Event, Trace
from switchyard.money import format_usd
from switchyard.policy_diff import PolicyDiff, policy_diff
from switchyard.policy_diff import render_markdown as render_policy_diff
from switchyard.policy_diff import to_json as policy_diff_json
from switchyard.trace import to_jsonl
from switchyard.views.model import trace_file_name
from switchyard.views.render import render_site, write_site
from switchyard.views.sources import ViewInputs

OUTAGE_CASE = "c02-provider-outage"
BUDGET_CASES = (
    "c04-budget-soft-limit",
    "c05-budget-hard-deny",
    "c08-budget-downgrade",
    "c09-budget-downgrade-denied",
    "c10-budget-allow-flag",
)
CACHE_CASE = "c13-cache-exact"
OLD_POLICY = "policy/illustrative-policy.yaml"
NEW_POLICY = "policy-diff/illustrative-policy-cheaper.yaml"
CATALOG = "catalog/illustrative-catalog.yaml"
SAMPLES = "policy-diff/illustrative-requests.yaml"
DIFF_DIR = "policy-diff"

BUDGET_WHAT = {
    "c04-budget-soft-limit": "soft limit: the reserve crosses it, so it is flagged, never blocked",
    "c05-budget-hard-deny": "overage deny: the reserve would pass the hard limit, so the request is refused",
    "c08-budget-downgrade": "overage downgrade: the standard-tier reserve is refused; a cheaper tier serves",
    "c09-budget-downgrade-denied": "overage downgrade: no tier fits under the hard limit, so it is refused",
    "c10-budget-allow-flag": "overage allow_with_flag: over the hard limit up to the cap, refused above it",
}


@dataclass(frozen=True)
class CaseRun:
    case_id: str
    result: CaseResult
    folder: Path  # ``out/<case id>``

    @property
    def clean(self) -> bool:
        return not self.result.mismatches and not self.result.differences


@dataclass(frozen=True)
class DemoResult:
    out: Path
    outage: CaseRun
    budget: tuple[CaseRun, ...]
    cache: CaseRun
    diff: PolicyDiff
    files: tuple[Path, ...]  # every file written, in write order

    def beats_ok(self) -> tuple[bool, bool, bool, bool]:
        return (
            self.outage.clean,
            all(run.clean for run in self.budget),
            self.cache.clean,
            self.diff.any_changed,
        )


# --- running -----------------------------------------------------------------------------------------------


def _write(path: Path, text: str, files: list[Path]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    files.append(path)


def _run_case(fixtures: Path, out: Path, case_id: str, files: list[Path]) -> CaseRun:
    loaded = load_case(fixtures.joinpath("cases", f"{case_id}.yaml"))
    result = run_case(loaded)
    folder = out.joinpath(case_id)
    _write(folder.joinpath("ledger.jsonl"), result.ledger.to_jsonl(), files)
    _write(folder.joinpath("traces.jsonl"), to_jsonl(result.traces), files)
    inputs = ViewInputs(
        label=case_id,
        traces=tuple(result.traces),
        entries=tuple(result.ledger.entries()),
        teams=tuple(sorted(loaded.teams.items())),
    )
    site = render_site(inputs)
    write_site(site, folder.joinpath("views"))
    files.extend(folder.joinpath("views", *relative.split("/")) for relative in sorted(site))
    return CaseRun(case_id, result, folder)


def run_demo(fixtures: Path, out: Path) -> DemoResult:
    """Run the four beats and write their files under ``out`` (which must not exist or must be empty).

    Raises ``ConfigError``, ``CaseError``, ``SiteError`` or ``OSError`` on bad input."""
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise OSError(f"{out.as_posix()}: exists and is not an empty directory")
    files: list[Path] = []
    outage = _run_case(fixtures, out, OUTAGE_CASE, files)
    budget = tuple(_run_case(fixtures, out, case_id, files) for case_id in BUDGET_CASES)
    cache = _run_case(fixtures, out, CACHE_CASE, files)
    diff = policy_diff(
        load_policy(fixtures.joinpath(OLD_POLICY)),
        load_policy(fixtures.joinpath(NEW_POLICY)),
        load_catalog(fixtures.joinpath(CATALOG)),
        load_sample_requests_file(fixtures.joinpath(SAMPLES)),
    )
    _write(out.joinpath(DIFF_DIR, "policy-diff.md"), render_policy_diff(diff), files)
    _write(out.joinpath(DIFF_DIR, "policy-diff.json"), policy_diff_json(diff), files)
    return DemoResult(out, outage, budget, cache, diff, tuple(files))


# --- rendering ---------------------------------------------------------------------------------------------


def _p(path: Path) -> str:
    return path.as_posix()


def _event_text(event: Event) -> str:
    d = event.detail
    if event.code == "no_retry":
        return f"no retry ({d.get('reason')})"
    if event.code == "retry":
        return f"retry {event.subject} after the backoff"
    if event.code == "breaker_open_skip":
        return f"skip {event.subject}: {d.get('provider')} breaker is open, no attempt, no ledger entry"
    if event.code == "breaker_opened":
        return f"{event.subject} breaker OPENS"
    if event.code == "probe":
        return f"{event.subject} breaker half-open: one probe allowed"
    if event.code == "breaker_closed":
        return f"{event.subject} breaker CLOSES"
    if event.code == "budget_refused":
        return (
            f"budget refused {event.subject}: reserve {d.get('amount_micro')} on top of spent "
            f"{d.get('spent_micro')} + held {d.get('held_micro')} is over the ceiling "
            f"{d.get('ceiling_micro')}; no ledger entry"
        )
    if event.code == "downgrade_chain":
        models = d.get("models")
        names = ", ".join(str(m) for m in models) if isinstance(models, list) else ""
        return f"downgrade chain [{names}]"
    return f"{event.code} {event.subject}".strip()


def _trace_lines(trace: Trace, n: int, total: int, start_ms: int, case_folder: Path) -> list[str]:
    flags = ",".join(trace.flags) or "-"
    page = case_folder.joinpath("views", "traces", trace_file_name(n, total))
    lines = [
        f"  {trace.request_id} (trace line {n}) arrived t={trace.arrived_ms - start_ms} ms: "
        f"{trace.status.value}, cache {trace.cache.value}, cost {trace.cost_micro} µUSD, flags {flags}"
    ]
    # Events before attempts at the same time: the engine writes a retry or skip decision, then calls.
    items: list[tuple[int, int, int, str]] = []
    for index, event in enumerate(trace.events):
        items.append((event.at_ms, 0, index, _event_text(event)))
    for index, a in enumerate(trace.attempts):
        items.append(
            (
                a.started_ms,
                1,
                index,
                f"attempt {a.attempt} {a.model} {a.outcome.value} "
                f"(t={a.started_ms - start_ms}..{a.finished_ms - start_ms} ms), reserved {a.reserved_micro}, "
                f"cost {a.cost_micro}, ledger seq {a.reserve_seq} and {a.settle_seq}",
            )
        )
    for at_ms, _, _, text in sorted(items):
        lines.append(f"      t={at_ms - start_ms}: {text}")
    if trace.cache.value == "hit":
        lines.append(
            f"      served from cache: no attempt, no ledger entry, avoided {trace.avoided_micro} µUSD"
        )
    lines.append(f"      page: {_p(page)}")
    return lines


def _case_lines(run: CaseRun) -> list[str]:
    result = run.result
    loaded = result.loaded
    case = loaded.case
    traces = result.traces
    lines: list[str] = []
    for n, trace in enumerate(traces, start=1):
        lines.extend(_trace_lines(trace, n, len(traces), loaded.start_ms, run.folder))
    entries = result.ledger.entries()
    attempts = sum(len(t.attempts) for t in traces)
    failed = sum(1 for t in traces for a in t.attempts if a.outcome.value != "ok")
    cost = sum(t.cost_micro for t in traces)
    lines.append(
        f"  totals: {len(traces)} request(s), {attempts} attempt(s) ({failed} failed), cost {cost} µUSD "
        f"({format_usd(cost)} USD, illustrative); ledger entries: {len(entries)}"
    )
    for team, period in sorted({(e.team, e.period) for e in entries}):
        balance = result.ledger.balance(team, period)
        lines.append(f"  {team} {period}: spent {balance.spent} µUSD, held {balance.held}")
    if result.breakers:
        states = ", ".join(f"{p} {s.value}" for p, s in sorted(result.breakers.items()))
        lines.append(f"  breakers at the end: {states}")
    if result.differences:
        lines.append(f"  reconcile: {len(result.differences)} difference(s)")
        lines.extend(f"    {d}" for d in result.differences)
    else:
        lines.append("  reconcile: traces add up exactly to the ledger (no differences)")
    if result.mismatches:
        lines.extend(f"  MISMATCH {message}" for _, message in result.mismatches)
    else:
        lines.append(f"  golden expectations: all matched ({', '.join(case.covers)})")
    folder = _p(run.folder)
    lines.append(
        f"  files: {folder}/ledger.jsonl (line n is seq n), {folder}/traces.jsonl (line n is trace n),"
    )
    lines.append(f"         {folder}/views/ (index, budgets, ledger, breakers, traces, daily pages)")
    return lines


def _team_line(run: CaseRun) -> list[str]:
    loaded = run.result.loaded
    lines = []
    for name, team in sorted(loaded.teams.items()):
        b = team.budget
        cap = f", cap {b.overage_cap_micro}" if b.overage_cap_micro else ""
        lines.append(
            f"  team {name}: soft {b.soft_limit_micro}, hard {b.hard_limit_micro}, "
            f"overage {b.overage.value}{cap} (µUSD per month, illustrative)"
        )
    for opening in loaded.case.opening:
        lines.append(f"  opening balance for {opening.team}: {opening.amount_micro} µUSD already spent")
    return lines


def _header(number: int, title: str) -> list[str]:
    return ["", f"== Beat {number} of 4: {title} =="]


def _outage(run: CaseRun) -> list[str]:
    lines = _header(1, f"a provider outage ({run.case_id})")
    lines.append(
        "  alder answers server_error for every call that starts in the first 20 seconds. Team support sends"
    )
    lines.append("  the same triage request six times. Chain: alder-small, then birch-small.")
    lines.extend(_case_lines(run))
    changes = [
        (n, e)
        for n, t in enumerate(run.result.traces, start=1)
        for e in t.events
        if e.code in ("breaker_opened", "probe", "breaker_closed", "breaker_open_skip")
    ]
    start = run.result.loaded.start_ms
    total = len(run.result.traces)
    lines.append("  breaker timeline (from trace events):")
    for n, e in changes:
        page = run.folder.joinpath("views", "traces", trace_file_name(n, total))
        lines.append(f"    t={e.at_ms - start}: {e.code} {e.subject} (trace line {n}, {_p(page)})")
    case = run.result.loaded.case
    windows = case.scripts.get("alder", ()) if isinstance(case, SequentialCase) else ()
    end = max((w.to_ms for w in windows), default=0)
    during = [t for t in run.result.traces if t.arrived_ms - start < end]
    calls = sum(1 for t in during for a in t.attempts if a.provider == "alder")
    lines.append(
        f"  why it matters: the {len(during)} requests sent during the outage made {calls} calls to alder; "
        f"retrying each once would have made {2 * len(during)} (PRD section 5.5)."
    )
    return lines


def _budget(runs: Sequence[CaseRun]) -> list[str]:
    lines = _header(
        2, "a budget limit (five cases: soft limit, deny, downgrade, downgrade refused, allow_with_flag)"
    )
    for run in runs:
        lines.append("")
        lines.append(f"  -- {run.case_id}: {BUDGET_WHAT[run.case_id]}")
        lines.extend(_team_line(run))
        lines.extend(_case_lines(run))
    return lines


def _cache(run: CaseRun) -> list[str]:
    lines = _header(3, f"an exact cache hit ({run.case_id})")
    lines.append(
        "  Team research sends the same request four times; cache on, TTL 60000 ms. The second copy has"
    )
    lines.append("  two trailing spaces, which normalization removes, so the key is the same.")
    lines.extend(_case_lines(run))
    sizes = ", ".join(f"{team} {size}" for team, size in sorted(run.result.cache_sizes.items()))
    lines.append(f"  cache entries at the end: {sizes}")
    return lines


def _route_change(diff: PolicyDiff, out: Path) -> list[str]:
    lines = _header(4, "a route change (switchyard policy diff)")
    lines.append(f"  OLD fixtures/{OLD_POLICY}")
    lines.append(f"  NEW fixtures/{NEW_POLICY}")
    lines.append(f"  samples fixtures/{SAMPLES}")
    lines.append(
        "  The only change: rule support-reply lists tiers [economy, standard], not [standard, premium]."
    )
    lines.append(f"  rules changed: {', '.join(diff.rules_changed) or 'none'}")
    for s in diff.samples:
        b, a = s.before, s.after
        change = s.worst_case_change_micro
        lines.append(
            f"  {s.request_id} ({'CHANGED' if s.changed else 'unchanged'}) rule {b.rule_id} -> {a.rule_id}: "
            f"planned {b.planned_model} -> {a.planned_model}"
        )
        lines.append(
            f"      worst case of one attempt {b.planned_worst_case_micro} -> "
            f"{a.planned_worst_case_micro} µUSD (change {change}, illustrative)"
        )
        lines.append(f"      chain [{', '.join(b.chain)}] -> [{', '.join(a.chain)}]")
    lines.append(f"  config_version {diff.config_version_before}")
    lines.append(f"              -> {diff.config_version_after} (every cache entry stops matching)")
    lines.append(
        "  As a CI step, `switchyard policy diff` exits 1 here: a sample's route changed, so a person looks."
    )
    lines.append(
        "  It says nothing about answer quality; "
        "the PRD section 9 gate runs by hand on fakes (examples/yardstick)."
    )
    lines.append(
        f"  files: {_p(out.joinpath(DIFF_DIR, 'policy-diff.md'))}, "
        f"{_p(out.joinpath(DIFF_DIR, 'policy-diff.json'))}"
    )
    return lines


def render(result: DemoResult) -> str:
    ok = result.beats_ok()
    lines = [
        LABEL,
        "",
        "Switchyard demo: four beats, each an existing golden case or fixture, run in process under a fake",
        "clock. Amounts are µUSD (1 USD = 1,000,000 µUSD). Times are ms after the case start.",
    ]
    lines.extend(_outage(result.outage))
    lines.extend(_budget(result.budget))
    lines.extend(_cache(result.cache))
    lines.extend(_route_change(result.diff, result.out))
    lines.append("")
    lines.append("== Summary ==")
    names = ("outage", "budget limit", "cache hit", "route change")
    for name, good in zip(names, ok, strict=True):
        lines.append(f"  {name}: {'ok' if good else 'FAILED'}")
    lines.append(f"  {sum(ok)} of 4 beats ok; {len(result.files)} files written under {_p(result.out)}")
    lines.append(
        f"  open {_p(result.outage.folder.joinpath('views', 'index.html'))} in a browser to start; no network"
    )
    lines.append("  is needed. " + LABEL)
    return "\n".join(lines) + "\n"
