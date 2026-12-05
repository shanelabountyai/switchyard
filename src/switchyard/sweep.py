"""``switchyard sweep``: release stale holds from a ledger file into a new file (D-087). Does file I/O.

The input must be canonical JSON Lines (as ``switchyard serve`` writes it). The output is the input's bytes,
copied unchanged, followed by one canonical ``release`` line per hold at least ``ttl_ms`` old (D-040), each
flagged ``unsettled``. The input is never written to. ``now`` is always given by the caller: this module never
reads the system clock.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from switchyard.canonical import canonical_json
from switchyard.config_io import validation_message
from switchyard.ledger import Ledger, LedgerError
from switchyard.models import LedgerEntry


class SweepError(ValueError):
    """The input cannot be swept as written. Nothing is written."""


def _line(entry: LedgerEntry) -> str:
    return canonical_json(entry.model_dump(mode="json"))


def read_canonical_ledger(path: Path) -> tuple[bytes, list[LedgerEntry]]:
    """The file's bytes and its entries. Every line must equal the canonical form of its entry."""
    data = path.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise SweepError(f"{path.name}: not UTF-8") from None
    if "\r" in text:
        raise SweepError(f"{path.name}: carriage return in the file")
    if text and not text.endswith("\n"):
        raise SweepError(f"{path.name}: the last line has no newline")
    entries: list[LedgerEntry] = []
    lines = text.split("\n")[:-1] if text else []  # "\n" only: U+2028 may sit inside a canonical string
    for number, line in enumerate(lines, start=1):
        if not line:
            raise SweepError(f"{path.name}: line {number} is blank")
        try:
            entry = LedgerEntry.model_validate_json(line)
        except ValidationError as exc:
            raise SweepError(validation_message(f"{path.name}: line {number}", exc)) from None
        if _line(entry) != line:
            raise SweepError(f"{path.name}: line {number} is not canonical JSON")
        entries.append(entry)
    return data, entries


def sweep_file(
    ledger_path: Path, out_path: Path, now_ms: int, ttl_ms: int, *, dry_run: bool
) -> list[LedgerEntry]:
    """Release every reserve at age ``>= ttl_ms`` at ``now_ms``. Returns the release entries.

    Unless ``dry_run``, writes the input bytes plus the release lines to ``out_path`` with exclusive create.
    Every check runs before anything is written.
    """
    if out_path.exists():
        raise SweepError(f"{out_path.name}: already exists")
    data, entries = read_canonical_ledger(ledger_path)
    try:
        ledger = Ledger.from_entries(entries)
    except LedgerError as exc:
        raise SweepError(f"{ledger_path.name}: {exc}") from None
    if entries and now_ms < entries[-1].ts_ms:
        raise SweepError(f"--now is earlier than the last entry (seq {entries[-1].seq})")
    released = ledger.sweep(now_ms, ttl_ms)
    if not dry_run:
        tail = "".join(_line(entry) + "\n" for entry in released).encode("utf-8")
        with out_path.open("xb") as handle:
            handle.write(data + tail)
    return released
