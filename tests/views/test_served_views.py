"""Views from a served run equal views from the case (exit criterion Y10).

Each of the 14 sequential cases is replayed over HTTP into a data directory named after the case id, the
case's ``teams`` mapping is written as a D-073 file, and ``switchyard views --data-dir`` renders it. The files
must equal those from ``--case`` byte for byte. The only place the two could differ is the source label (a
case id or a directory name); naming the directory after the case id makes even that equal, and the second
test shows the label is the only thing a different directory name changes.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from switchyard.cli import app
from switchyard.views.html import esc
from tests.views.sites import SEQUENTIAL, served_case_dir

runner = CliRunner()


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.mark.parametrize("path", SEQUENTIAL, ids=lambda p: p.stem)
def test_served_views_equal_case_views(path: Path, tmp_path: Path) -> None:
    assert len(SEQUENTIAL) == 14
    data_dir, teams_file = served_case_dir(path, tmp_path.joinpath("served"))
    from_case = runner.invoke(app, ["views", "--case", str(path), "--out", str(tmp_path / "case")])
    assert from_case.exit_code == 0, from_case.output
    served = runner.invoke(
        app,
        ["views", "--data-dir", str(data_dir), "--teams", str(teams_file), "--out", str(tmp_path / "http")],
    )
    assert served.exit_code == 0, served.output
    assert _files(tmp_path / "case") == _files(tmp_path / "http")


def test_only_the_source_label_depends_on_the_directory_name(tmp_path: Path) -> None:
    path = next(p for p in SEQUENTIAL if p.stem == "c02-provider-outage")
    data_dir, teams_file = served_case_dir(path, tmp_path.joinpath("served"))
    renamed = data_dir.rename(data_dir.with_name("another-name"))
    runner.invoke(app, ["views", "--case", str(path), "--out", str(tmp_path / "case")])
    result = runner.invoke(
        app,
        ["views", "--data-dir", str(renamed), "--teams", str(teams_file), "--out", str(tmp_path / "http")],
    )
    assert result.exit_code == 0, result.output
    case, http = _files(tmp_path / "case"), _files(tmp_path / "http")
    assert case.keys() == http.keys()
    label = f'data-rule="label" data-src="S">{esc(path.stem)}<'
    for name in case:
        relabelled = case[name].decode().replace(label, 'data-rule="label" data-src="S">another-name<')
        assert relabelled == http[name].decode(), name
