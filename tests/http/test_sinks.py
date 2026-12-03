"""X17 and X19: the files on disk equal memory, and no message text reaches them."""

from __future__ import annotations

from pathlib import Path

import pytest

from switchyard.ledger import Ledger
from switchyard.models import EntryKind
from switchyard.server.sinks import JsonlFile, StorageError, ledger_line, trace_line
from switchyard.server.wiring import LEDGER_FILE, TRACES_FILE, Gateway
from switchyard.trace import from_jsonl, reconcile, to_jsonl
from tests.helpers import team, window
from tests.http.common import client, gateway, post, triage

MARKER = "MARKER-do-not-store-4b1d"


def _run(tmp_path: Path, n: int = 6) -> Gateway:
    gw, clock = gateway(
        teams={"support": team(cache_on=True), "marketing": team()},
        scripts={"alder": [window(0, 1_000, "server_error", latency_ms=50)]},
        data_dir=tmp_path,
        opening=[("support", 500, "illustrative opening balance")],
    )
    c = client(gw)
    for i in range(n):
        clock.advance(700)
        post(c, triage(f"r{i}", content=f"{MARKER} {i % 2}"))
    post(c, triage("r0"))  # a repeated id: bad_request, still one trace
    post(c, triage(None, team_name="nobody"))  # unknown_team, assigned id
    gw.close()
    return gw


def test_files_equal_memory(tmp_path: Path) -> None:
    engine = _run(tmp_path).engine
    ledger_text = tmp_path.joinpath(LEDGER_FILE).read_text(encoding="utf-8")
    traces_text = tmp_path.joinpath(TRACES_FILE).read_text(encoding="utf-8")
    assert ledger_text == engine.ledger.to_jsonl()
    assert traces_text == to_jsonl(engine.traces)
    assert len(traces_text.splitlines()) == 8
    rebuilt = Ledger.from_jsonl(ledger_text)
    for team_name in ("support", "marketing"):
        assert rebuilt.balance(team_name, "2026-11") == engine.ledger.balance(team_name, "2026-11")
    assert reconcile(from_jsonl(traces_text), rebuilt.entries()) == []


def test_first_ledger_line_is_the_opening_adjustment(tmp_path: Path) -> None:
    _run(tmp_path)
    first = Ledger.from_jsonl(tmp_path.joinpath(LEDGER_FILE).read_text()).entries()[0]
    assert (first.seq, first.kind, first.amount_micro) == (1, EntryKind.ADJUSTMENT, 500)


def test_no_message_text_on_disk(tmp_path: Path) -> None:
    _run(tmp_path)
    for name in (LEDGER_FILE, TRACES_FILE):
        assert MARKER not in tmp_path.joinpath(name).read_text(encoding="utf-8")


def test_existing_file_is_never_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "x.jsonl"
    path.write_text("keep\n")
    with pytest.raises(FileExistsError):
        JsonlFile(path)
    assert path.read_text() == "keep\n"


def test_build_gateway_refuses_an_existing_file(tmp_path: Path) -> None:
    tmp_path.joinpath(TRACES_FILE).write_text("old\n")
    with pytest.raises(FileExistsError):
        gateway(data_dir=tmp_path)
    assert tmp_path.joinpath(TRACES_FILE).read_text() == "old\n"


def test_lines_match_the_in_memory_serializers(tmp_path: Path) -> None:
    engine = _run(tmp_path).engine
    assert "".join(ledger_line(e) + "\n" for e in engine.ledger.entries()) == engine.ledger.to_jsonl()
    assert "".join(trace_line(t) + "\n" for t in engine.traces) == to_jsonl(engine.traces)


def test_write_failure_is_a_storage_error(tmp_path: Path) -> None:
    sink = JsonlFile(tmp_path / "y.jsonl")
    sink.close()
    with pytest.raises(StorageError):
        sink.write("line")
