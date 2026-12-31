"""The by-hand demo scripts report a wrong result as wrong, and stop their gateway (D-143, D-144).

``run-demo.sh`` and ``run-serve-cli.sh`` need a Yardstick clone, which CI does not have. These tests run the
real scripts in a temporary folder with stand-ins for ``git`` and ``uv`` on ``PATH``: the stand-ins copy the
committed run files, print the gate lines the transcript shows, and play the gateway as a sleeping process. So
they check the scripts' own decisions, not Yardstick and not the gateway. No port is opened.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

from tests.helpers import ROOT

EXAMPLE = ROOT / "examples" / "yardstick"
PIN = "49756c3faf1cdb0bf2a161418e76d9274162fa78"

GIT = f"""#!/usr/bin/env bash
case "$*" in
  *rev-parse*) echo {PIN} ;;
  *status*) if [ "$MODE" = dirty ]; then echo " M src/yardstick/gate.py"; fi ;;
esac
"""

UV = r"""#!/usr/bin/env bash
args="$*"
last_after() {
  local want=$1 prev=; shift
  for a in "$@"; do [ "$prev" = "$want" ] && echo "$a"; prev=$a; done
}
gateway() {
  mkdir -p "$1"; echo '{}' > "$1/traces.jsonl"; echo '{}' > "$1/ledger.jsonl"
  echo $$ >> "$STUB_PIDS"; exec sleep 60
}
case "$args" in
  *"yardstick run"*)
    [ "$MODE" = hang ] && { touch "$STUB_PIDS.hanging"; sleep 5; }
    out=$(last_after -o "$@"); mkdir -p "$(dirname "$out")"
    name=$(basename "$out" .json); [ "$name" = run ] && name=new
    if [ "$MODE" = empty ]; then echo '{"items": []}' > "$out"; else cp "$RUNS/$name.json" "$out"; fi ;;
  *gate-wiring*)
    [ "$MODE" = wiring-silent ] && exit 0
    echo "gate PASSED" ;;
  *gate-latency-rise*)
    [ "$MODE" = crash ] && { echo "Traceback (most recent call last):"; echo "RuntimeError: boom"; exit 1; }
    [ "$MODE" = passes ] && { echo "gate PASSED"; exit 0; }
    echo "FAIL    latency_p95_ms               rose 500 ms (max 100 ms)"; echo "gate FAILED"; exit 1 ;;
  *"--project"*) ;;
  *"policy diff"*) exit 1 ;;
  *serve*--data-dir*) gateway "$(last_after --data-dir "$@")" ;;
  *"import json, sys"*) shift 3; exec python3 "$@" ;;
  *connect_ex*) exit 1 ;;
  *"python -"*) sleep 0.3; [ "$MODE" = no-start ] && exit 1; exit 0 ;;
  *) echo "stand-in uv: unexpected: $args" >&2; exit 97 ;;
esac
"""


def _start(script: str, mode: str, tmp_path: Path) -> subprocess.Popen[str]:
    work = tmp_path / "repo"
    shutil.copytree(EXAMPLE, work / "examples" / "yardstick")
    clone = tmp_path / "clone"
    clone.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("git", GIT), ("uv", UV)):
        (bin_dir / name).write_text(text, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "MODE": mode,
        "RUNS": str(EXAMPLE / "runs"),
        "STUB_PIDS": str(tmp_path / "pids"),
    }
    return subprocess.Popen(
        ["bash", f"examples/yardstick/{script}", str(clone)],
        cwd=work,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _gateways_left(tmp_path: Path) -> list[int]:
    """Stand-in gateways still running, after a short wait for a signal to land. Any left are stopped here."""
    pids_file = tmp_path / "pids"
    pids = [int(p) for p in pids_file.read_text().split()] if pids_file.exists() else []
    left = pids
    for _ in range(20):
        left = [p for p in left if _alive(p)]
        if not left:
            return []
        time.sleep(0.1)
    for pid in left:
        os.kill(pid, signal.SIGKILL)
    return left


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize(
    ("script", "mode", "code"),
    [
        ("run-demo.sh", "ok", 0),
        ("run-demo.sh", "crash", 1),  # an uncaught exception also exits 1, as a failed gate does
        ("run-demo.sh", "passes", 1),
        ("run-demo.sh", "wiring-silent", 1),
        ("run-demo.sh", "empty", 1),
        ("run-demo.sh", "dirty", 2),
        ("run-demo.sh", "no-start", 2),
        ("run-serve-cli.sh", "ok", 0),
        ("run-serve-cli.sh", "empty", 1),
        ("run-serve-cli.sh", "dirty", 2),
        ("run-serve-cli.sh", "no-start", 2),
    ],
)
def test_exit_code_says_whether_this_is_the_demo(script: str, mode: str, code: int, tmp_path: Path) -> None:
    process = _start(script, mode, tmp_path)
    out, err = process.communicate(timeout=30)
    left = _gateways_left(tmp_path)
    assert "stand-in uv: unexpected" not in out + err
    assert process.returncode == code, out + err
    assert left == []
    if script == "run-demo.sh":
        assert ("Done." in out) == (code == 0)


@pytest.mark.parametrize("script", ["run-demo.sh", "run-serve-cli.sh"])
def test_a_stopped_script_stops_its_gateway(script: str, tmp_path: Path) -> None:
    process = _start(script, "hang", tmp_path)
    for _ in range(100):
        if (tmp_path / "pids.hanging").exists():
            break
        time.sleep(0.1)
    process.send_signal(signal.SIGTERM)
    process.communicate(timeout=30)
    assert (tmp_path / "pids").read_text().split()
    assert _gateways_left(tmp_path) == []
    assert process.returncode != 0


def test_both_scripts_name_the_same_yardstick_commit() -> None:
    for script in ("run-demo.sh", "run-serve-cli.sh"):
        assert f"YARDSTICK_PIN={PIN}\n" in (EXAMPLE / script).read_text(encoding="utf-8")
