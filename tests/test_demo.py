"""Phase 4: ``switchyard demo`` end to end (PHASE-4-PLAN.md Z1 to Z5).

Every expected value here is read from the golden case files, or is the PD-01 value already asserted by
``tests/test_policy_diff.py`` (18,000 to 1,800, the WE-03 worst case before). No new golden value.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from switchyard.cases import SequentialCase, load_case
from switchyard.cli import app
from switchyard.demo import BUDGET_CASES, CACHE_CASE, OUTAGE_CASE, CaseRun, DemoResult, render, run_demo
from tests.helpers import FIXTURES, ROOT

TRANSCRIPT = ROOT / "examples" / "demo-transcript.txt"
OUT = "demo-output"


def _demo(tmp_path: Path) -> DemoResult:
    return run_demo(FIXTURES, tmp_path / OUT)


def _runs(result: DemoResult) -> list[CaseRun]:
    return [result.outage, *result.budget, result.cache]


def _cli(monkeypatch: pytest.MonkeyPatch, where: Path, *extra: str) -> tuple[int, str]:
    monkeypatch.chdir(where)
    outcome = CliRunner().invoke(app, ["demo", "--out", OUT, "--fixtures", str(FIXTURES), *extra])
    return outcome.exit_code, outcome.output


def test_demo_runs_every_beat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code, output = _cli(monkeypatch, tmp_path)
    assert code == 0, output
    assert output.splitlines()[0] == "Fake providers, illustrative prices. Not deployed."
    for name in ("outage", "budget limit", "cache hit", "route change"):
        assert f"  {name}: ok" in output
    assert "4 of 4 beats ok" in output
    assert "MISMATCH" not in output and "FAILED" not in output


def test_beats_use_the_planned_cases(tmp_path: Path) -> None:
    result = _demo(tmp_path)
    assert [r.case_id for r in _runs(result)] == [OUTAGE_CASE, *BUDGET_CASES, CACHE_CASE]
    assert OUTAGE_CASE == "c02-provider-outage" and CACHE_CASE == "c13-cache-exact"
    assert BUDGET_CASES == (
        "c04-budget-soft-limit",
        "c05-budget-hard-deny",
        "c08-budget-downgrade",
        "c09-budget-downgrade-denied",
        "c10-budget-allow-flag",
    )


def test_every_case_matches_its_golden_file(tmp_path: Path) -> None:
    """Each beat's requests and end state equal the case file's expect blocks, read here independently."""
    result = _demo(tmp_path)
    for run in _runs(result):
        assert run.result.mismatches == [], run.case_id
        assert run.result.differences == [], run.case_id
        case = load_case(FIXTURES / "cases" / f"{run.case_id}.yaml").case
        assert isinstance(case, SequentialCase)
        assert len(run.result.traces) == len(case.requests)
        for item, trace in zip(case.requests, run.result.traces, strict=True):
            exp = item.expect
            assert trace.request_id == item.request["request_id"]
            assert trace.status == exp.status, (run.case_id, item.we)
            assert tuple(sorted(trace.flags)) == tuple(sorted(exp.flags)), (run.case_id, item.we)
            if exp.cost_micro is not None:
                assert trace.cost_micro == exp.cost_micro, (run.case_id, item.we)
            if exp.cache is not None:
                assert trace.cache == exp.cache, (run.case_id, item.we)
            if exp.attempts is not None:
                assert [a.model for a in trace.attempts] == [a.model for a in exp.attempts]
        end = case.expect_end
        for want in end.balances:
            got = run.result.ledger.balance(want.team, want.period)
            assert (got.spent, got.held) == (want.spent_micro, want.held_micro), run.case_id
        if end.ledger_entries is not None:
            assert len(run.result.ledger.entries()) == end.ledger_entries, run.case_id
        if end.cache_entries is not None:
            for team, size in end.cache_entries.items():
                assert run.result.cache_sizes.get(team, 0) == size, run.case_id
        if end.breakers is not None:
            assert run.result.breakers == end.breakers, run.case_id


def test_key_outcomes_are_printed(tmp_path: Path) -> None:
    """The transcript states each beat's key outcome with the golden numbers."""
    result = _demo(tmp_path)
    text = render(result)
    outage = load_case(FIXTURES / "cases" / f"{OUTAGE_CASE}.yaml").case
    assert outage.expect_end.report is not None
    row = outage.expect_end.report[0]
    assert (
        f"totals: {row['requests']} request(s), {row['attempts']} attempt(s) "
        f"({row['failed_attempts']} failed), "
        f"cost {row['cost_micro']} µUSD ({row['cost_usd']} USD, illustrative); "
        f"ledger entries: {outage.expect_end.ledger_entries}"
    ) in text
    assert "t=2050: breaker_opened alder" in text and "t=24400: breaker_closed alder" in text
    assert "t=3000: breaker_open_skip alder-small" in text
    # Budget: each request's own block states the golden status, flags and every refused amount.
    for run in result.budget:
        case = run.result.loaded.case
        assert isinstance(case, SequentialCase)
        block = text.split(f"-- {run.case_id}:", 1)[1].split("\n  -- ", 1)[0].split("\n== ", 1)[0]
        for n, item in enumerate(case.requests, start=1):
            request_id = item.request["request_id"]
            own = block.split(f"  {request_id} (trace line {n})", 1)[1].split("page: ", 1)[0]
            flags = ",".join(sorted(item.expect.flags)) or "-"
            assert own.startswith(f" arrived t={item.at_ms} ms: {item.expect.status.value}, cache"), own
            assert f"flags {flags}\n" in own, (run.case_id, item.we)
            refused = [e.split(":", 1)[1] for e in item.expect.events if e.startswith("budget_refused:")]
            printed = re.findall(r"budget refused \S+: reserve (\d+) on top of", own)
            assert printed == refused, (run.case_id, item.we)
    # Cache: two hits, each avoiding the golden avoided_micro.
    cache = load_case(FIXTURES / "cases" / f"{CACHE_CASE}.yaml").case
    assert isinstance(cache, SequentialCase)
    hits = [i for i in cache.requests if i.expect.cache is not None and i.expect.cache.value == "hit"]
    assert len(hits) == 2
    for item in hits:
        assert f"avoided {item.expect.avoided_micro} µUSD" in text
    # Route change: PD-01's worst case before is WE-03's reserve; 1,800 after is tests/test_policy_diff.py's.
    c01 = load_case(FIXTURES / "cases" / "c01-routing-basics.yaml").case
    assert isinstance(c01, SequentialCase)
    we03 = next(i for i in c01.requests if i.we == "WE-03")
    assert we03.expect.attempts is not None
    before = we03.expect.attempts[0].reserved_micro
    assert before is not None
    assert before == result.diff.samples[0].before.planned_worst_case_micro
    assert result.diff.samples[0].after.planned_worst_case_micro == 1_800
    assert f"worst case of one attempt {before} -> 1800 µUSD (change {1_800 - before}, illustrative)" in text
    assert "PD-02 (unchanged)" in text


def test_every_named_file_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code, output = _cli(monkeypatch, tmp_path)
    assert code == 0
    named = sorted(set(re.findall(r"(?:demo-output|fixtures)/[\w./-]+", output)))
    assert len(named) > 30
    for token in named:
        token = token.rstrip(".,)")
        base = FIXTURES.parent if token.startswith("fixtures/") else tmp_path
        assert (base / token).exists(), token
    # ledger.jsonl line n is seq n, as the transcript says.
    for ledger in sorted((tmp_path / OUT).glob("*/ledger.jsonl")):
        lines = ledger.read_text(encoding="utf-8").splitlines()
        assert all(f'"seq":{n},' in line for n, line in enumerate(lines, start=1)), ledger


def test_demo_is_deterministic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    code_a, out_a = _cli(monkeypatch, tmp_path / "a")
    code_b, out_b = _cli(monkeypatch, tmp_path / "b")
    assert code_a == code_b == 0
    assert out_a == out_b

    def tree(root: Path) -> dict[str, bytes]:
        return {
            p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
        }

    assert tree(tmp_path / "a" / OUT) == tree(tmp_path / "b" / OUT)


def test_committed_transcript_matches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code, output = _cli(monkeypatch, tmp_path)
    assert code == 0
    assert output == TRANSCRIPT.read_text(encoding="utf-8")


def test_refuses_a_folder_that_is_not_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / OUT).mkdir()
    (tmp_path / OUT / "keep.txt").write_text("x", encoding="utf-8")
    code, output = _cli(monkeypatch, tmp_path)
    assert code == 2
    assert "not an empty directory" in output
    assert sorted(p.name for p in (tmp_path / OUT).iterdir()) == ["keep.txt"]


def test_a_golden_mismatch_is_exit_1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """If a case no longer matches its golden file, the beat is FAILED and the demo exits 1."""
    import switchyard.demo as demo_module
    from switchyard.cases import run_case as real  # demo.py imports it by name, so it is patched there

    def broken(loaded: Any) -> Any:
        result = real(loaded)
        if loaded.case.id == CACHE_CASE:
            result.mismatches.append(("WE-25", "injected mismatch"))
        return result

    monkeypatch.setattr(demo_module, "run_case", broken)
    code, output = _cli(monkeypatch, tmp_path)
    assert code == 1
    assert "  cache hit: FAILED" in output and "MISMATCH injected mismatch" in output
    assert "3 of 4 beats ok" in output


def test_bad_fixtures_path_is_exit_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    outcome = CliRunner().invoke(app, ["demo", "--out", OUT, "--fixtures", str(tmp_path / "nope")])
    assert outcome.exit_code == 2


def test_demo_is_offline(tmp_path: Path) -> None:
    """With every outbound socket call replaced by one that raises, the demo still runs, and it loads no
    server module or HTTP library."""
    script = f"""
import socket, sys
def refuse(*args, **kwargs):
    raise AssertionError("network call attempted")
socket.socket.connect = refuse
socket.socket.connect_ex = refuse
socket.create_connection = refuse
socket.getaddrinfo = refuse
from typer.testing import CliRunner
from switchyard.cli import app
r = CliRunner().invoke(app, ["demo", "--out", {str(tmp_path / OUT)!r}, "--fixtures", {str(FIXTURES)!r}])
assert r.exit_code == 0, r.output
loaded = sorted(m for m in sys.modules if m == "werkzeug" or m.startswith(("werkzeug.", "switchyard.server")))
print(loaded)
"""
    done = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=300, check=False
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().splitlines()[-1] == "[]"
