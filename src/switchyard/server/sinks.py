"""JSON Lines files for the ledger and the traces (PRD 12; D-057). Does file I/O.

A file is opened for exclusive creation: an existing file is an error, never overwritten or appended to. Each
line is written and flushed as it happens, in the order the engine and the ledger produce it (both call their
sink under their own lock). Lines are flushed, not fsynced; durability is not a goal.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import TextIO

from switchyard.canonical import canonical_json
from switchyard.models import LedgerEntry, Trace


class StorageError(RuntimeError):
    """A line could not be written. The gateway stops serving (fail-stop, PHASE-2-PLAN.md 5.6)."""


def ledger_line(entry: LedgerEntry) -> str:
    """Exactly one line of ``Ledger.to_jsonl``, without the newline."""
    return canonical_json(entry.model_dump(mode="json"))


def trace_line(trace: Trace) -> str:
    """Exactly one line of ``trace.to_jsonl``, without the newline."""
    return canonical_json(trace.model_dump(mode="json"))


class JsonlFile:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        # "x": exclusive creation; raises FileExistsError if the path exists.
        self._file: TextIO = path.open("x", encoding="utf-8", newline="")

    def write(self, line: str) -> None:
        """Append ``line`` and a newline, then flush. Any failure is raised as :class:`StorageError`."""
        with self._lock:
            try:
                self._file.write(line + "\n")
                self._file.flush()
            except Exception as exc:
                raise StorageError(f"could not write to {self.path.name}: {type(exc).__name__}") from exc

    def write_entry(self, entry: LedgerEntry) -> None:
        self.write(ledger_line(entry))

    def write_trace(self, trace: Trace) -> None:
        self.write(trace_line(trace))

    def close(self) -> None:
        with self._lock:
            self._file.close()
