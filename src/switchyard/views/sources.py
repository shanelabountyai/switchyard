"""Load what the views render: a golden case run, or a ``switchyard serve`` data directory (D-080, D-085).

Does file I/O. A data directory is read line by line, each non-empty line validated as one model, and the
entries are kept as a list: it does not go through ``Ledger.from_jsonl``, which refuses exactly the broken
runs the views must still show (they get a banner instead).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ValidationError

from switchyard.cases import CaseError, load_case, run_case
from switchyard.clock import format_utc, parse_utc
from switchyard.config_io import ConfigError, load_teams_file, validation_message
from switchyard.models import LedgerEntry, TeamConfig, Trace

LEDGER_FILE = "ledger.jsonl"
# The last millisecond the clock helpers can show (9999-12-31T23:59:59.999Z). A later time is bad input.
MAX_TIME_MS = parse_utc("9999-12-31T23:59:59.999Z")
_TIME_FIELDS = ("ts_ms", "arrived_ms", "finished_ms")
TRACES_FILE = "traces.jsonl"


@dataclass(frozen=True)
class ViewInputs:
    label: str
    traces: tuple[Trace, ...]
    entries: tuple[LedgerEntry, ...]
    teams: tuple[tuple[str, TeamConfig], ...]  # sorted by name; ``K<t>`` is the t-th, 1-based

    @property
    def team_map(self) -> Mapping[str, TeamConfig]:
        return dict(self.teams)


def _sorted_teams(teams: Mapping[str, TeamConfig]) -> tuple[tuple[str, TeamConfig], ...]:
    return tuple(sorted(teams.items()))


def from_case(path: Path) -> ViewInputs:
    """Run the case in process (fake clock, fake providers) and keep its traces, ledger and team config."""
    try:
        loaded = load_case(path)
        result = run_case(loaded)
    except CaseError as exc:
        raise ConfigError(str(exc)) from None
    return ViewInputs(
        label=loaded.case.id,
        traces=tuple(result.traces),
        entries=tuple(result.ledger.entries()),
        teams=_sorted_teams(loaded.teams),
    )


def read_lines[M: BaseModel](path: Path, model: type[M]) -> tuple[M, ...]:
    if not path.is_file():
        raise ConfigError(f"{path.name}: not found")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ConfigError(f"{path.name}: not UTF-8") from None
    items: list[M] = []
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            item = model.model_validate_json(line)
        except ValidationError as exc:
            raise ConfigError(validation_message(f"{path.name}: line {number}", exc)) from None
        for name in _TIME_FIELDS:
            value = getattr(item, name, None)
            if isinstance(value, int) and value > MAX_TIME_MS:
                raise ConfigError(f"{path.name}: line {number}: {name} is past {format_utc(MAX_TIME_MS)}")
        if isinstance(item, Trace):
            times = [e.at_ms for e in item.events]
            times += [t for a in item.attempts for t in (a.started_ms, a.finished_ms)]
            if any(t > MAX_TIME_MS for t in times):
                raise ConfigError(f"{path.name}: line {number}: a time is past {format_utc(MAX_TIME_MS)}")
        items.append(item)
    return tuple(items)


def from_data_dir(data_dir: Path, teams_path: Path) -> ViewInputs:
    """``ledger.jsonl`` and ``traces.jsonl`` from a data directory, with the D-073 teams file."""
    if not data_dir.is_dir():
        raise ConfigError(f"{data_dir.name or data_dir}: not a directory")
    teams = load_teams_file(teams_path)
    return ViewInputs(
        label=data_dir.resolve().name,
        traces=read_lines(data_dir.joinpath(TRACES_FILE), Trace),
        entries=read_lines(data_dir.joinpath(LEDGER_FILE), LedgerEntry),
        teams=_sorted_teams(teams),
    )
