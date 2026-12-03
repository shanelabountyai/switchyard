"""X6 (SW-01 over HTTP): each case replayed twice gives byte-identical bodies, trace file and ledger file."""

from __future__ import annotations

from pathlib import Path

import pytest

from switchyard.cases import load_case
from tests.http.replay import replay_case
from tests.http.test_golden_http import SEQUENTIAL


@pytest.mark.parametrize("path", SEQUENTIAL, ids=lambda p: p.stem)
def test_http_replay_twice(path: Path, tmp_path: Path) -> None:
    first = replay_case(load_case(path), tmp_path / "one")
    second = replay_case(load_case(path), tmp_path / "two")
    assert [e.raw_body for e in first.exchanges] == [e.raw_body for e in second.exchanges]
    assert [e.status_code for e in first.exchanges] == [e.status_code for e in second.exchanges]
    assert first.traces_file == second.traces_file
    assert first.ledger_file == second.ledger_file
    assert first.traces_file and first.ledger_file
