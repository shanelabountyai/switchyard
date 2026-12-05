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
from tests.helpers import FIXTURES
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
