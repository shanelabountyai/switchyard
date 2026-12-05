"""``switchyard replay | explain | report`` over a golden case file, ``switchyard serve`` (Phase 2), and
``switchyard views | sweep | policy diff`` (Phase 3).

Only ``serve`` imports the HTTP library, inside its own function. Exit 2 on bad input.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import typer

from switchyard.cases import CaseError, CaseResult, load_case, run_case
from switchyard.clock import format_utc, parse_utc
from switchyard.config_io import (
    ConfigError,
    load_catalog,
    load_policy,
    load_sample_requests_file,
    load_teams_file,
)
from switchyard.exceptions import section
from switchyard.labels import LABEL
from switchyard.models import LedgerEntry, Trace
from switchyard.money import format_usd
from switchyard.policy_diff import policy_diff
from switchyard.policy_diff import render_markdown as render_policy_diff
from switchyard.policy_diff import to_json as policy_diff_json
from switchyard.report import daily_rows, render_exceptions_markdown, render_json, render_markdown
from switchyard.sweep import SweepError, sweep_file
from switchyard.trace import ReconcileError, to_jsonl
from switchyard.views.render import SiteError, render_site, write_site
from switchyard.views.sources import from_case, from_data_dir, read_lines

app = typer.Typer(
    help="Switchyard engines over golden case files. Fake providers and illustrative prices only.",
    no_args_is_help=True,
    add_completion=False,
)

policy_app = typer.Typer(help="Routing policy tools.", no_args_is_help=True, add_completion=False)
app.add_typer(policy_app, name="policy")

CasePath = Annotated[Path, typer.Argument(help="A case file under fixtures/cases/.")]


def _run(case: Path) -> CaseResult:
    try:
        return run_case(load_case(case))
    except (ConfigError, CaseError, OSError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from None


@app.command()
def replay(
    case: CasePath,
    traces: Annotated[Path | None, typer.Option(help="Write traces as JSON Lines here.")] = None,
    ledger: Annotated[Path | None, typer.Option(help="Write the ledger as JSON Lines here.")] = None,
) -> None:
    """Run a case. One line per request. Exit 1 if any expect block does not match."""
    result = _run(case)
    start = result.loaded.start_ms
    for trace in result.traces:
        models = ",".join(a.model for a in trace.attempts) or "-"
        typer.echo(
            f"{trace.request_id} t={trace.arrived_ms - start} {trace.status.value} cache={trace.cache.value} "
            f"attempts={len(trace.attempts)} [{models}] cost_micro={trace.cost_micro} "
            f"flags={','.join(trace.flags) or '-'}"
        )
    if traces is not None:
        traces.write_text(to_jsonl(result.traces), encoding="utf-8")
    if ledger is not None:
        ledger.write_text(result.ledger.to_jsonl(), encoding="utf-8")
    for difference in result.differences:
        typer.echo(f"reconcile: {difference}")
    for _, message in result.mismatches:
        typer.echo(f"MISMATCH {message}")
    if result.mismatches:
        raise typer.Exit(1)
    typer.echo(f"{result.loaded.case.id}: all expectations matched ({', '.join(result.loaded.case.covers)})")


@app.command()
def explain(
    case: CasePath, request_id: Annotated[str, typer.Argument(help="The request to explain.")]
) -> None:
    """Print one request's route reasons, events and attempts."""
    result = _run(case)
    found = [t for t in result.traces if t.request_id == request_id]
    if not found:
        typer.echo(f"error: no request {request_id!r} in {case}", err=True)
        raise typer.Exit(2)
    start = result.loaded.start_ms
    for trace in found:
        typer.echo(
            f"request {trace.request_id} ({trace.team}/{trace.app}/{trace.use_case}/{trace.task_class})"
        )
        typer.echo(
            f"  arrived {format_utc(trace.arrived_ms)}  status {trace.status.value}"
            f"  cache {trace.cache.value}"
        )
        if trace.route is not None:
            typer.echo(f"  route: rule {trace.route.rule_id}, chain [{', '.join(trace.route.chain)}]")
            for reason in trace.route.reasons:
                detail = ", ".join(f"{k}={v}" for k, v in sorted(reason.detail.items()))
                typer.echo(f"    {reason.code} {reason.subject}" + (f" ({detail})" if detail else ""))
        for event in trace.events:
            detail = ", ".join(f"{k}={v}" for k, v in sorted(event.detail.items()))
            typer.echo(
                f"  event t={event.at_ms - start} {event.code} {event.subject}"
                + (f" ({detail})" if detail else "")
            )
        for a in trace.attempts:
            typer.echo(
                f"  attempt {a.attempt} {a.model} t={a.started_ms - start}..{a.finished_ms - start} "
                f"{a.outcome.value} reserved_micro={a.reserved_micro} cost_micro={a.cost_micro} "
                f"(seq {a.reserve_seq}/{a.settle_seq})"
            )
        typer.echo(
            f"  cost {format_usd(trace.cost_micro)} USD (illustrative)  flags {','.join(trace.flags) or '-'}"
        )


@app.command()
def report(
    case: Annotated[Path | None, typer.Argument(help="A case file under fixtures/cases/.")] = None,
    output: Annotated[Path | None, typer.Option("-o", "--output", help="Write the report here.")] = None,
    as_json: Annotated[bool, typer.Option("--json", help="JSON instead of Markdown (rows only).")] = False,
    ledger: Annotated[Path | None, typer.Option(help="A ledger.jsonl, instead of CASE.")] = None,
    traces: Annotated[Path | None, typer.Option(help="A traces.jsonl, instead of CASE.")] = None,
    teams: Annotated[Path | None, typer.Option(help="A teams file (D-073 shape), instead of CASE.")] = None,
) -> None:
    """Print the daily per-team cost report, then any unsettled holds and adjustments (D-091).

    Give CASE, or --ledger, --traces and --teams together. Exit 1 if reconcile finds a difference other than
    an unsettled hold; exit 2 on bad input."""
    files = (ledger, traces, teams)
    if case is not None and any(f is not None for f in files):
        typer.echo("error: give CASE or --ledger, --traces and --teams, not both", err=True)
        raise typer.Exit(2)
    if case is not None:
        result = _run(case)
        trace_list, entries, team_map = result.traces, list(result.ledger.entries()), result.loaded.teams
        title = f"Daily cost report: {result.loaded.case.id}"
        source: Literal["case", "files"] = "case"
    else:
        if ledger is None or traces is None or teams is None:
            typer.echo("error: give CASE, or all of --ledger, --traces and --teams", err=True)
            raise typer.Exit(2)
        try:
            trace_list = list(read_lines(traces, Trace))
            entries = list(read_lines(ledger, LedgerEntry))
            team_map = load_teams_file(teams)
        except (ConfigError, OSError) as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(2) from None
        title, source = "Daily cost report: files", "files"
    try:
        rows = daily_rows(trace_list, entries, team_map, allow_unsettled=True)
    except ReconcileError as exc:
        for difference in exc.differences:
            typer.echo(f"reconcile: {difference}", err=True)
        raise typer.Exit(1) from None
    found = section(trace_list, entries)
    if as_json:
        text = render_json(rows)
    else:
        text = render_markdown(rows, title, source=source, unsettled_listed=bool(found.holds))
        if not found.empty:
            text += "\n" + render_exceptions_markdown(found)
    if output is None:
        typer.echo(text, nl=False)
    else:
        output.write_text(text, encoding="utf-8")


@app.command()
def serve(
    catalog: Annotated[Path, typer.Option(help="The illustrative catalog file.")],
    policy: Annotated[Path, typer.Option(help="The routing policy file.")],
    teams: Annotated[Path, typer.Option(help="Team budgets: illustrative: true and a teams mapping.")],
    data_dir: Annotated[
        Path, typer.Option(help="ledger.jsonl and traces.jsonl are created here; neither may exist.")
    ],
    scripts: Annotated[
        Path | None, typer.Option(help="Fake scripts: illustrative: true and a scripts mapping. No billing.")
    ] = None,
    host: Annotated[
        str, typer.Option(help="Must be exactly 127.0.0.1; anything else exits 2.")
    ] = "127.0.0.1",
    port: Annotated[
        int, typer.Option(min=0, max=65535, help="Port on 127.0.0.1 (8600 is a proposal).")
    ] = 8600,
    fake_controls: Annotated[
        bool, typer.Option("--fake-controls", help="Accept the X-Switchyard-Fake-* headers (tests, demos).")
    ] = False,
) -> None:
    """Serve POST /v1/chat/completions on 127.0.0.1 in front of the fake providers. Not for deployment."""
    from switchyard.clock import SystemClock
    from switchyard.server.serve import ServePaths
    from switchyard.server.serve import serve as run_server

    code = run_server(
        ServePaths(catalog=catalog, policy=policy, teams=teams, scripts=scripts, data_dir=data_dir),
        host,
        port,
        fake_controls,
        SystemClock(),
        say=typer.echo,
    )
    raise typer.Exit(code)


@app.command()
def sweep(
    ledger: Annotated[Path, typer.Option(help="A canonical ledger.jsonl (as switchyard serve writes it).")],
    policy: Annotated[Path, typer.Option(help="The policy file; its engine.reservation_ttl_ms is the TTL.")],
    now: Annotated[str, typer.Option(help="The sweep time, UTC, e.g. 2026-12-01T00:00:00.000Z.")],
    out: Annotated[Path, typer.Option(help="The new ledger file; must not exist.")],
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Print what would be released; write nothing.")
    ] = False,
) -> None:
    """Release holds at least reservation_ttl_ms old into a new file, flagged unsettled (D-087)."""
    try:
        now_ms = parse_utc(now)
        ttl = load_policy(policy).engine.reservation_ttl_ms
        released = sweep_file(ledger, out, now_ms, ttl, dry_run=dry_run)
    except (ConfigError, SweepError, OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from None
    typer.echo(LABEL)
    for entry in released:
        typer.echo(
            f"released seq {entry.seq}: reserve seq {entry.ref_seq} ({entry.team} {entry.period}, "
            f"request {entry.request_id} attempt {entry.attempt}) at {format_utc(entry.ts_ms)}, "
            "flag unsettled"
        )
    if dry_run:
        typer.echo(f"dry run: {len(released)} hold(s) would be released; nothing written")
    else:
        typer.echo(f"{len(released)} hold(s) released; wrote {out}")


@policy_app.command("diff")
def policy_diff_command(
    old: Annotated[Path, typer.Argument(help="The current policy file.")],
    new: Annotated[Path, typer.Argument(help="The proposed policy file.")],
    catalog: Annotated[Path, typer.Option(help="The illustrative catalog, used for both policies.")],
    requests: Annotated[Path, typer.Option(help="Sample requests: illustrative: true and a requests list.")],
    json_path: Annotated[Path | None, typer.Option("--json", help="Also write canonical JSON here.")] = None,
) -> None:
    """Route each sample under OLD and NEW. Exit 1 if any sample's rule or chain changes, 0 if none, 2 on bad
    input (D-088)."""
    try:
        diff = policy_diff(
            load_policy(old), load_policy(new), load_catalog(catalog), load_sample_requests_file(requests)
        )
        if json_path is not None:
            json_path.write_text(policy_diff_json(diff), encoding="utf-8")
    except (ConfigError, OSError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from None
    typer.echo(render_policy_diff(diff), nl=False)
    raise typer.Exit(1 if diff.any_changed else 0)


@app.command()
def views(
    out: Annotated[Path, typer.Option(help="Folder for the pages; must not exist or must be empty.")],
    case: Annotated[Path | None, typer.Option(help="A case file, run in process.")] = None,
    data_dir: Annotated[
        Path | None, typer.Option(help="A switchyard serve data directory (ledger.jsonl, traces.jsonl).")
    ] = None,
    teams: Annotated[Path | None, typer.Option(help="The teams file for --data-dir (D-073 shape).")] = None,
) -> None:
    """Write static HTML views. Exit 0 when written, even if reconcile finds differences (a banner says so);
    exit 2 on bad input (D-085)."""
    try:
        if (case is None) == (data_dir is None):
            raise ConfigError("give exactly one of --case and --data-dir")
        if case is not None:
            if teams is not None:
                raise ConfigError("--teams goes with --data-dir; a case holds its own teams")
            inputs = from_case(case)
        else:
            assert data_dir is not None
            if teams is None:
                raise ConfigError("--data-dir needs --teams")
            inputs = from_data_dir(data_dir, teams)
        site = render_site(inputs)
        write_site(site, out)
    except (ConfigError, SiteError, OSError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from None
    typer.echo(LABEL)
    typer.echo(f"wrote {len(site)} pages for {inputs.label}")


@app.command()
def demo(
    out: Annotated[Path, typer.Option(help="Folder for the demo's files; must not exist or must be empty.")],
    fixtures: Annotated[Path, typer.Option(help="The fixtures folder of this repository.")] = Path(
        "fixtures"
    ),
) -> None:
    """Run the four-beat demo offline: an outage, a budget limit, a cache hit, a route change (Phase 4).

    Exit 0 when every beat is ok, 1 when a golden expectation does not match or reconcile finds a difference,
    2 on bad input."""
    from switchyard.cases import CaseError
    from switchyard.demo import render, run_demo

    try:
        result = run_demo(fixtures, out)
    except (ConfigError, CaseError, SiteError, OSError) as exc:
        typer.echo(f"error: {exc}", err=True)
        typer.echo("hint: run from the repository root, or pass --fixtures", err=True)
        raise typer.Exit(2) from None
    typer.echo(render(result), nl=False)
    raise typer.Exit(0 if all(result.beats_ok()) else 1)
