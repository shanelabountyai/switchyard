"""Page-level behaviour: the label, the banner on a broken run, unsettled holds, and the command's inputs.

Exit criteria Y11, Y14 (views side) and Y17.
"""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from switchyard.cli import app
from switchyard.labels import LABEL
from tests.helpers import ROOT
from tests.views import sites
from tests.views.htmlcheck import parse

runner = CliRunner()
OUTAGE = ROOT / "fixtures" / "cases" / "c02-provider-outage.yaml"


def test_every_page_is_labelled(every_site: list[sites.Site]) -> None:
    for site in every_site:
        for path in sorted(site.html):
            page = site.page(path)
            first, second = page.body_children[0], page.body_children[1]
            assert first.tag == "a" and first.attrs.get("href") == "#main", (site.name, path)
            assert second.tag == "p" and second.attrs.get("class") == "label", (site.name, path)
            assert (
                f'<a class="skip" href="#main">Skip to main content</a>\n<p class="label">{LABEL}</p>'
                in (site.html[path])
            ), (site.name, path)
            assert "Switchyard views" in page.title and not any(c.isdigit() for c in page.title)


def test_unreconciled_run_shows_banner(unfinished: sites.Site) -> None:
    """Y11: a ledger that ends on an open reserve still renders; every page says so; the hold is held."""
    data = unfinished.data
    assert data.differences, "the stopped run must not reconcile"
    for path in sorted(unfinished.html):
        page = unfinished.page(path)
        banners = [e for e in page.elements if e.tag == "p" and e.attrs.get("class") == "banner"]
        assert len(banners) == 1, path
        count = [i for i in page.sourced if i.rule == "count:differences"]
        assert count and count[0].attrs["value"] == str(len(data.differences)), path
    index = unfinished.page("index.html")
    listed = [i.text for i in index.sourced if i.rule == "difference"]
    assert listed == [str(d) for d in data.differences]
    budgets = unfinished.page("budgets.html")
    held = [i for i in budgets.sourced if i.rule == "held"]
    open_reserve = max(e.seq for e in unfinished.inputs.entries)
    assert held[0].attrs["value"] == "120" and held[0].refs == [f"L{open_reserve}"]
    daily = unfinished.page("daily.html").visible_text()
    assert "The daily report cannot be built" in daily


def test_unreconciled_run_exits_0_through_the_cli(tmp_path: Path) -> None:
    data_dir, teams = sites.unfinished_dir(tmp_path, swept=False)
    result = runner.invoke(
        app, ["views", "--data-dir", str(data_dir), "--teams", str(teams), "--out", str(tmp_path / "out")]
    )
    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[0] == LABEL


def test_swept_run_lists_the_hold_on_budgets_and_daily(swept: sites.Site) -> None:
    """Y14, views side: after sweep the run reconciles apart from the listed hold."""
    assert swept.data.differences == []
    release = max(swept.inputs.entries, key=lambda e: e.seq)
    for path in ("budgets.html", "daily.html"):
        page = swept.page(path)
        rows = [
            row
            for row in page.rows
            if row and row[0].rule == "entry:seq" and row[0].refs == [f"L{release.seq}"]
        ]
        assert len(rows) == 1, path
        cells = {item.rule: item for item in rows[0]}
        assert cells["entry:request_id"].text == "B"
        assert cells["entry:amount_micro"].attrs["value"] == "120"
        assert cells["age"].attrs["value"] == "600000"
        text = page.visible_text()
        assert "the fix is a manual adjustment" in text
        assert not [e for e in page.elements if e.attrs.get("class") == "banner"]
    daily = swept.page("daily.html")
    assert [i for i in daily.sourced if i.rule == "report:requests"]


def test_views_bad_input_exits_2(tmp_path: Path) -> None:
    out = str(tmp_path / "out")
    assert runner.invoke(app, ["views", "--out", out]).exit_code == 2  # neither source
    data_dir, teams = sites.unfinished_dir(tmp_path.joinpath("run"), swept=False)
    both = ["views", "--case", str(OUTAGE), "--data-dir", str(data_dir), "--teams", str(teams), "--out", out]
    assert runner.invoke(app, both).exit_code == 2
    assert runner.invoke(app, ["views", "--data-dir", str(data_dir), "--out", out]).exit_code == 2  # no teams
    assert (
        runner.invoke(app, ["views", "--case", str(OUTAGE), "--teams", str(teams), "--out", out]).exit_code
        == 2
    )
    assert (
        runner.invoke(app, ["views", "--case", str(tmp_path / "missing.yaml"), "--out", out]).exit_code == 2
    )
    busy = tmp_path / "busy"
    busy.mkdir()
    busy.joinpath("keep.txt").write_text("keep", encoding="utf-8")
    assert runner.invoke(app, ["views", "--case", str(OUTAGE), "--out", str(busy)]).exit_code == 2
    assert sorted(p.name for p in busy.iterdir()) == ["keep.txt"]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert runner.invoke(app, ["views", "--case", str(OUTAGE), "--out", str(empty)]).exit_code == 0
    assert not tmp_path.joinpath("out").exists()


def test_a_malformed_data_directory_line_exits_2_naming_the_line(tmp_path: Path) -> None:
    data_dir, teams = sites.unfinished_dir(tmp_path, swept=False)
    ledger = data_dir.joinpath("ledger.jsonl")
    ledger.write_text(ledger.read_text(encoding="utf-8") + '{"seq": 1.5}\n', encoding="utf-8")
    result = runner.invoke(
        app, ["views", "--data-dir", str(data_dir), "--teams", str(teams), "--out", str(tmp_path / "out")]
    )
    assert result.exit_code == 2
    assert "ledger.jsonl: line" in result.output
    traces = data_dir.joinpath("traces.jsonl")
    ledger.write_text("", encoding="utf-8")
    traces.write_text("not json\n", encoding="utf-8")
    result = runner.invoke(
        app, ["views", "--data-dir", str(data_dir), "--teams", str(teams), "--out", str(tmp_path / "out2")]
    )
    assert result.exit_code == 2 and "traces.jsonl: line 1" in result.output


def test_an_empty_data_directory_renders(tmp_path: Path) -> None:
    data_dir = tmp_path / "empty-run"
    data_dir.mkdir()
    data_dir.joinpath("ledger.jsonl").write_text("", encoding="utf-8")
    data_dir.joinpath("traces.jsonl").write_text("", encoding="utf-8")
    teams = sites.write_teams_file({}, tmp_path / "teams.yaml")
    out = tmp_path / "out"
    result = runner.invoke(
        app, ["views", "--data-dir", str(data_dir), "--teams", str(teams), "--out", str(out)]
    )
    assert result.exit_code == 0, result.output
    page = parse(out.joinpath("index.html").read_text(encoding="utf-8"))
    assert [i.attrs["value"] for i in page.sourced if i.rule.startswith("count:")] == ["0", "0"]


def test_a_time_past_year_9999_exits_2_not_a_traceback(tmp_path: Path) -> None:
    """Review finding: an unbounded ts_ms used to raise OverflowError (exit 1) in views and report."""
    data_dir = tmp_path / "far-future"
    data_dir.mkdir()
    line = (
        '{"amount_micro":5,"kind":"adjustment","memo":"m","period":"2026-11","seq":1,"team":"support",'
        '"ts_ms":1000000000000000}\n'
    )
    data_dir.joinpath("ledger.jsonl").write_text(line, encoding="utf-8")
    data_dir.joinpath("traces.jsonl").write_text("", encoding="utf-8")
    teams = str(ROOT / "fixtures" / "teams" / "illustrative-teams.yaml")
    views = runner.invoke(
        app, ["views", "--data-dir", str(data_dir), "--teams", teams, "--out", str(tmp_path / "o")]
    )
    assert views.exit_code == 2 and "ts_ms is past" in views.output
    args = ["report", "--ledger", str(data_dir / "ledger.jsonl"), "--traces", str(data_dir / "traces.jsonl")]
    report = runner.invoke(app, [*args, "--teams", teams])
    assert report.exit_code == 2 and "ts_ms is past" in report.output
