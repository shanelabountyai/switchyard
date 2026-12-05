"""``sweep_file`` (PHASE-3-PLAN.md section 7 ``sweep.py``; exit criterion Y13). Illustrative amounts."""

from __future__ import annotations

from pathlib import Path

import pytest

from switchyard.clock import parse_utc
from switchyard.ledger import Ledger
from switchyard.models import UNSETTLED, EntryKind, LedgerEntry
from switchyard.sweep import SweepError, read_canonical_ledger, sweep_file
from tests.helpers import team

TTL = 600_000
T0 = parse_utc("2026-11-30T23:55:00.000Z")


def ledger_file(tmp_path: Path) -> tuple[Path, Ledger]:
    """Two open holds: X at T0 and Y one millisecond later, both in period 2026-11."""
    ledger = Ledger()
    ledger.adjust("support", 1_000, T0 - 10, "illustrative opening balance")
    ledger.reserve("support", "X", 1, 120, T0, team().budget)
    ledger.reserve("support", "Y", 1, 150, T0 + 1, team().budget)
    path = tmp_path / "ledger.jsonl"
    path.write_text(ledger.to_jsonl(), encoding="utf-8")
    return path, ledger


def test_age_ttl_is_released_and_age_ttl_minus_one_is_kept(tmp_path: Path) -> None:
    path, _ = ledger_file(tmp_path)
    out = tmp_path / "swept.jsonl"
    released = sweep_file(path, out, T0 + TTL, TTL, dry_run=False)
    assert [(e.request_id, e.ref_seq) for e in released] == [("X", 2)]
    entry = released[0]
    assert entry.kind is EntryKind.RELEASE and entry.flags == (UNSETTLED,) and entry.amount_micro == 0
    assert entry.period == "2026-11"  # the reserve's period, though "now" is in December
    assert entry.ts_ms == T0 + TTL and entry.seq == 4


def test_output_starts_with_the_input_bytes_and_adds_only_release_lines(tmp_path: Path) -> None:
    path, _ = ledger_file(tmp_path)
    before = path.read_bytes()
    out = tmp_path / "swept.jsonl"
    sweep_file(path, out, T0 + TTL + 1, TTL, dry_run=False)
    after = out.read_bytes()
    assert path.read_bytes() == before  # the input is untouched
    assert after.startswith(before)
    added = after[len(before) :].decode("utf-8").splitlines()
    assert len(added) == 2
    for line in added:
        assert LedgerEntry.model_validate_json(line).kind is EntryKind.RELEASE
    _, entries = read_canonical_ledger(out)  # the output is canonical too
    assert Ledger.from_entries(entries).open_reserves() == ()


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    path, _ = ledger_file(tmp_path)
    out = tmp_path / "swept.jsonl"
    released = sweep_file(path, out, T0 + TTL, TTL, dry_run=True)
    assert len(released) == 1
    assert not out.exists()


def test_nothing_stale_still_writes_a_copy(tmp_path: Path) -> None:
    path, _ = ledger_file(tmp_path)
    out = tmp_path / "swept.jsonl"
    assert sweep_file(path, out, T0 + 5, TTL, dry_run=False) == []
    assert out.read_bytes() == path.read_bytes()


def test_existing_output_is_refused(tmp_path: Path) -> None:
    path, _ = ledger_file(tmp_path)
    out = tmp_path / "swept.jsonl"
    out.write_text("keep me", encoding="utf-8")
    with pytest.raises(SweepError, match="already exists"):
        sweep_file(path, out, T0 + TTL, TTL, dry_run=False)
    assert out.read_text(encoding="utf-8") == "keep me"


def test_now_before_the_last_entry_is_refused(tmp_path: Path) -> None:
    path, _ = ledger_file(tmp_path)
    out = tmp_path / "swept.jsonl"
    with pytest.raises(SweepError, match="earlier than the last entry"):
        sweep_file(path, out, T0, TTL, dry_run=False)
    assert not out.exists()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda text: text + "\n",  # a blank line
        lambda text: text.rstrip("\n"),  # no final newline
        lambda text: text.replace('"seq":1', '"seq": 1'),  # not canonical
        lambda text: text.replace('"seq":1', '"seq":1.0'),  # a float
        lambda text: text.replace("\n", "\r\n"),  # carriage returns
        lambda text: text + "not json\n",
        lambda text: text.replace('"seq":3', '"seq":4'),  # a seq gap
    ],
    ids=["blank", "no-final-newline", "not-canonical", "float", "crlf", "not-json", "seq-gap"],
)
def test_malformed_ledger_is_refused(tmp_path: Path, mutate: object) -> None:
    path, _ = ledger_file(tmp_path)
    assert callable(mutate)
    path.write_text(mutate(path.read_text(encoding="utf-8")), encoding="utf-8", newline="")
    out = tmp_path / "swept.jsonl"
    with pytest.raises(SweepError):
        sweep_file(path, out, T0 + TTL, TTL, dry_run=False)
    assert not out.exists()


def test_empty_ledger_sweeps_nothing(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    path.write_text("", encoding="utf-8")
    out = tmp_path / "swept.jsonl"
    assert sweep_file(path, out, T0, TTL, dry_run=False) == []
    assert out.read_bytes() == b""


def test_a_line_separator_inside_a_memo_is_not_a_line_break(tmp_path: Path) -> None:
    """Review finding: canonical JSON keeps U+2028 as is, so the file is split on "\\n" only."""
    ledger = Ledger()
    ledger.adjust("support", 1_000, T0 - 10, "illustrative" + "\N{LINE SEPARATOR}" + "memo\u0085here")
    ledger.reserve("support", "X", 1, 120, T0, team().budget)
    path = tmp_path / "ledger.jsonl"
    path.write_text(ledger.to_jsonl(), encoding="utf-8", newline="")
    out = tmp_path / "swept.jsonl"
    released = sweep_file(path, out, T0 + TTL, TTL, dry_run=False)
    assert [e.ref_seq for e in released] == [2]
    assert out.read_bytes().startswith(path.read_bytes())
