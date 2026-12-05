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
from switchyard.config_io import ConfigError, load_teams_file, validation_message
from switchyard.models import LedgerEntry, TeamConfig, Trace

LEDGER_FILE = "ledger.jsonl"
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


def _read_lines[M: BaseModel](path: Path, model: type[M]) -> tuple[M, ...]:
    if not path.is_file():
        raise ConfigError(f"{path.name}: not found in the data directory")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ConfigError(f"{path.name}: not UTF-8") from None
    items: list[M] = []
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            items.append(model.model_validate_json(line))
        except ValidationError as exc:
            raise ConfigError(validation_message(f"{path.name}: line {number}", exc)) from None
    return tuple(items)


def from_data_dir(data_dir: Path, teams_path: Path) -> ViewInputs:
    """``ledger.jsonl`` and ``traces.jsonl`` from a data directory, with the D-073 teams file."""
    if not data_dir.is_dir():
        raise ConfigError(f"{data_dir.name or data_dir}: not a directory")
    teams = load_teams_file(teams_path)
    return ViewInputs(
        label=data_dir.resolve().name,
        traces=_read_lines(data_dir.joinpath(TRACES_FILE), Trace),
        entries=_read_lines(data_dir.joinpath(LEDGER_FILE), LedgerEntry),
        teams=_sorted_teams(teams),
    )
