"""The Phase 3 commands through the CLI: ``sweep``, ``policy diff``, ``report`` file options, ``views``.

Exit criteria Y12, Y13, Y15, Y17 and Y18. Everything is illustrative and runs on the fake providers.
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from switchyard.cli import app
from switchyard.clock import format_utc
from switchyard.labels import LABEL
from tests.helpers import FIXTURES, ROOT, team
from tests.test_sweep import T0, TTL, ledger_file

runner = CliRunner()
POLICY = str(FIXTURES / "policy" / "illustrative-policy.yaml")


def _iso(ms: int) -> str:
    return format_utc(ms)


# --- sweep (Y13, Y17) --------------------------------------------------------------------------------------


def test_sweep_cli_releases_and_labels(tmp_path: Path) -> None:
    path, _ = ledger_file(tmp_path)
    out = tmp_path / "swept.jsonl"
    args = ["sweep", "--ledger", str(path), "--policy", POLICY, "--now", _iso(T0 + TTL), "--out", str(out)]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == LABEL
    assert lines[1].startswith("released seq 4: reserve seq 2 (support 2026-11, request X attempt 1)")
    assert out.read_bytes().startswith(path.read_bytes())
    again = runner.invoke(app, args)
    assert again.exit_code == 2  # the output now exists
    assert runner.invoke(app, args).output == again.output  # byte-identical refusal


def test_sweep_cli_dry_run_writes_nothing(tmp_path: Path) -> None:
    path, _ = ledger_file(tmp_path)
    out = tmp_path / "swept.jsonl"
    args = ["sweep", "--ledger", str(path), "--policy", POLICY, "--now", _iso(T0 + TTL), "--out", str(out)]
    result = runner.invoke(app, [*args, "--dry-run"])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[0] == LABEL
    assert "nothing written" in result.output
    assert not out.exists()


def test_sweep_cli_bad_input_exits_2(tmp_path: Path) -> None:
    path, _ = ledger_file(tmp_path)
    out = tmp_path / "swept.jsonl"
    base = ["sweep", "--ledger", str(path), "--policy", POLICY, "--out", str(out)]
    assert runner.invoke(app, [*base, "--now", _iso(T0 - 1)]).exit_code == 2  # before the last entry
    assert runner.invoke(app, [*base, "--now", "yesterday"]).exit_code == 2
    assert runner.invoke(app, [*base, "--now", "2026-12-01T00:00:00.000+01:00"]).exit_code == 2
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert runner.invoke(app, [*base, "--now", _iso(T0 + TTL)]).exit_code == 2  # malformed (blank line)
    missing = ["sweep", "--ledger", str(tmp_path / "none.jsonl"), "--policy", POLICY, "--out", str(out)]
    assert runner.invoke(app, [*missing, "--now", _iso(T0 + TTL)]).exit_code == 2
    assert not out.exists()


# --- policy diff (Y12, Y17) --------------------------------------------------------------------------------

CATALOG = str(FIXTURES / "catalog" / "illustrative-catalog.yaml")
CHEAPER = str(FIXTURES / "policy-diff" / "illustrative-policy-cheaper.yaml")
REQUESTS = str(FIXTURES / "policy-diff" / "illustrative-requests.yaml")


def _policy_diff(old: str, new: str, *extra: str) -> tuple[int, str]:
    result = runner.invoke(
        app, ["policy", "diff", old, new, "--catalog", CATALOG, "--requests", REQUESTS, *extra]
    )
    return result.exit_code, result.output


def test_policy_diff_exits_1_on_a_changed_sample(tmp_path: Path) -> None:
    out = tmp_path / "diff.json"
    code, text = _policy_diff(POLICY, CHEAPER, "--json", str(out))
    assert code == 1, text
    assert text.splitlines()[0] == LABEL
    assert "| PD-01 | yes | support-reply | support-reply | [alder-medium] |" in text
    assert "| alder-medium | alder-small | 18000 | 1800 | -16200 | 60000 | 60000 |" in text
    assert "| PD-02 | no | support-triage | support-triage |" in text
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["label"] == LABEL
    assert [s["changed"] for s in data["samples"]] == [True, False]


def test_policy_diff_exits_0_against_itself_and_is_byte_identical(tmp_path: Path) -> None:
    first = _policy_diff(POLICY, POLICY, "--json", str(tmp_path / "a.json"))
    second = _policy_diff(POLICY, POLICY, "--json", str(tmp_path / "b.json"))
    assert first[0] == 0 and first == second
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()
    assert _policy_diff(POLICY, CHEAPER) == _policy_diff(POLICY, CHEAPER)


def test_policy_diff_bad_input_exits_2(tmp_path: Path) -> None:
    assert _policy_diff(POLICY, str(tmp_path / "missing.yaml"))[0] == 2
    bad = tmp_path / "bad.yaml"
    bad.write_text("illustrative: true\nrules: []\n", encoding="utf-8")
    assert _policy_diff(POLICY, str(bad))[0] == 2
    result = runner.invoke(
        app, ["policy", "diff", POLICY, CHEAPER, "--catalog", CATALOG, "--requests", str(bad)]
    )
    assert result.exit_code == 2


# --- report with files and the exceptions section (Y15) --------------------------------------------------

OUTAGE = str(FIXTURES / "cases" / "c02-provider-outage.yaml")
SOFT = str(FIXTURES / "cases" / "c04-budget-soft-limit.yaml")


def test_report_for_c02_is_unchanged(tmp_path: Path) -> None:
    out = tmp_path / "r.md"
    assert runner.invoke(app, ["report", OUTAGE, "-o", str(out)]).exit_code == 0
    assert out.read_text(encoding="utf-8") == (ROOT / "examples" / "provider-outage-report.md").read_text(
        encoding="utf-8"
    )
    assert "Unsettled holds and adjustments" not in out.read_text(encoding="utf-8")


def test_report_for_c04_lists_the_opening_adjustment() -> None:
    result = runner.invoke(app, ["report", SOFT])
    assert result.exit_code == 0, result.output
    table, _, section = result.output.partition("## Unsettled holds and adjustments")
    assert "| date | team |" in table
    assert "### Unsettled holds\n\nNone." in section
    assert (
        "| 1 | 2026-11-02T09:00:00.000Z | support | 2026-11 | 7900 | illustrative opening balance |"
        in section
    )
    as_json = runner.invoke(app, ["report", SOFT, "--json"])
    assert as_json.exit_code == 0 and "illustrative opening balance" not in as_json.output  # rows only


def test_report_reads_swept_files_and_lists_the_hold(tmp_path: Path) -> None:
    from tests.views.sites import unfinished_dir

    data_dir, teams = unfinished_dir(tmp_path, swept=True)
    args = ["report", "--ledger", str(data_dir / "ledger.jsonl"), "--traces", str(data_dir / "traces.jsonl")]
    result = runner.invoke(app, [*args, "--teams", str(teams)])
    assert result.exit_code == 0, result.output
    text = result.output
    assert "Switchyard from ledger and trace files." in text
    assert "golden case" not in text
    assert (
        "found no difference between the traces and the ledger other than the unsettled holds listed below."
        in text
    )
    assert "| request | attempt | amount held µUSD | age ms |" in text
    assert "| B | 1 | 120 | 600000 |" in text


def test_report_on_an_unswept_stopped_run_exits_1(tmp_path: Path) -> None:
    from tests.views.sites import unfinished_dir

    data_dir, teams = unfinished_dir(tmp_path, swept=False)
    args = ["report", "--ledger", str(data_dir / "ledger.jsonl"), "--traces", str(data_dir / "traces.jsonl")]
    result = runner.invoke(app, [*args, "--teams", str(teams)])
    assert result.exit_code == 1
    assert "reconcile: unclaimed_entry" in result.output


def test_report_bad_input_exits_2(tmp_path: Path) -> None:
    assert runner.invoke(app, ["report"]).exit_code == 2
    assert runner.invoke(app, ["report", "--ledger", str(tmp_path / "l.jsonl")]).exit_code == 2
    assert runner.invoke(app, ["report", OUTAGE, "--ledger", str(tmp_path / "l.jsonl")]).exit_code == 2
    missing = [
        "report",
        "--ledger",
        str(tmp_path / "l"),
        "--traces",
        str(tmp_path / "t"),
        "--teams",
        str(tmp_path),
    ]
    assert runner.invoke(app, missing).exit_code == 2


# --- import boundaries (Y18) --------------------------------------------------------------------------------


def test_phase3_commands_do_not_import_the_server(tmp_path: Path) -> None:
    import subprocess
    import sys

    from tests.views.sites import write_teams_file

    ledger, _ = ledger_file(tmp_path)
    traces = tmp_path / "traces.jsonl"
    traces.write_text("", encoding="utf-8")
    teams = write_teams_file({"support": team()}, tmp_path / "teams.yaml")

    script = f"""
import sys
from typer.testing import CliRunner
import switchyard.views, switchyard.views.render, switchyard.views.model, switchyard.views.sources
import switchyard.policy_diff, switchyard.sweep, switchyard.exceptions
from switchyard.cli import app
r = CliRunner()
codes = [
    r.invoke(app, ["views", "--case", {OUTAGE!r}, "--out", {str(tmp_path / "v")!r}]).exit_code,
    r.invoke(app, ["policy", "diff", {POLICY!r}, {CHEAPER!r}, "--catalog", {CATALOG!r},
                   "--requests", {REQUESTS!r}]).exit_code,
    r.invoke(app, ["report", {OUTAGE!r}]).exit_code,
    r.invoke(app, ["sweep", "--ledger", {str(ledger)!r}, "--policy", {POLICY!r},
                   "--now", {_iso(T0 + TTL)!r}, "--out", {str(tmp_path / "s.jsonl")!r}]).exit_code,
    r.invoke(app, ["report", "--ledger", {str(tmp_path / "s.jsonl")!r}, "--traces", {str(traces)!r},
                   "--teams", {str(teams)!r}]).exit_code,
]
assert codes == [0, 1, 0, 0, 1], codes  # the swept test ledger still has a hold: report exits 1
loaded = sorted(m for m in sys.modules if m == "werkzeug" or m.startswith(("werkzeug.", "switchyard.server")))
print(loaded)
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]"
