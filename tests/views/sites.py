"""Builders for the runs the view tests render (shared by the test files and ``conftest.py``)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from switchyard.cases import load_case
from switchyard.models import TeamConfig
from switchyard.sweep import sweep_file
from switchyard.views.render import render_site
from switchyard.views.sources import LEDGER_FILE, TRACES_FILE, ViewInputs, from_case, from_data_dir
from tests.helpers import CASES, START_MS, policy, team
from tests.http.common import client, gateway, post, triage
from tests.http.replay import replay_case
from tests.views.derive import Data
from tests.views.htmlcheck import Page, parse

__all__ = ["CASES", "CASE_BY_ID", "SEQUENTIAL", "Site"]

CASE_BY_ID = {path.stem: path for path in CASES}
SEQUENTIAL = [path for path in CASES if "c07" not in path.name]
TTL = 600_000


@dataclass(frozen=True)
class Site:
    name: str
    inputs: ViewInputs
    html: dict[str, str]

    @property
    def data(self) -> Data:
        return Data(self.inputs.label, self.inputs.traces, self.inputs.entries, self.inputs.teams)

    def page(self, path: str) -> Page:
        return parse(self.html[path])


def site_of(name: str, inputs: ViewInputs) -> Site:
    return Site(name, inputs, render_site(inputs))


@cache
def case_site(path: Path) -> Site:
    return site_of(path.stem, from_case(path))


def write_teams_file(teams: dict[str, TeamConfig], path: Path) -> Path:
    """A D-073 teams file: ``illustrative: true`` and the ``teams`` mapping."""
    data = {"illustrative": True, "teams": {name: cfg.model_dump(mode="json") for name, cfg in teams.items()}}
    path.write_text(yaml.safe_dump(data, sort_keys=True), encoding="utf-8")
    return path


def served_case_dir(path: Path, root: Path) -> tuple[Path, Path]:
    """Replay a sequential case over HTTP into ``root/<case id>``; write its teams file next to it."""
    loaded = load_case(path)
    data_dir = root.joinpath(loaded.case.id)
    replay_case(loaded, data_dir)
    teams_file = write_teams_file(dict(loaded.teams), root.joinpath(f"{loaded.case.id}-teams.yaml"))
    return data_dir, teams_file


def served_case_site(path: Path, root: Path) -> Site:
    data_dir, teams_file = served_case_dir(path, root)
    return site_of(f"served-{path.stem}", from_data_dir(data_dir, teams_file))


def unfinished_dir(root: Path, *, swept: bool) -> tuple[Path, Path]:
    """A served run: request A finishes; request B reserves its first attempt and never finishes.

    With ``swept``, the ledger is then swept into a new data directory (B's hold released ``unsettled``).
    """
    teams = {"support": team()}
    served = root.joinpath("served-run")
    gw, clock = gateway(teams=teams, data_dir=served, opening=[("support", 500, "illustrative opening")])
    response = post(client(gw), triage("A"))
    assert response.status_code == 200
    now = clock.now_ms() + 10
    gw.engine.ledger.reserve("support", "B", 1, 120, now, team().budget)
    gw.close()
    teams_file = write_teams_file(teams, root.joinpath("teams.yaml"))
    if not swept:
        return served, teams_file
    out = root.joinpath("swept-run")
    out.mkdir()
    sweep_file(served.joinpath(LEDGER_FILE), out.joinpath(LEDGER_FILE), now + TTL, TTL, dry_run=False)
    out.joinpath(TRACES_FILE).write_bytes(served.joinpath(TRACES_FILE).read_bytes())
    assert policy().engine.reservation_ttl_ms == TTL and now > START_MS
    return out, teams_file


def unfinished_site(root: Path, *, swept: bool) -> Site:
    data_dir, teams_file = unfinished_dir(root, swept=swept)
    return site_of("swept" if swept else "unfinished", from_data_dir(data_dir, teams_file))
