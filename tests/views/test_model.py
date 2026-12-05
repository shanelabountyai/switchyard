"""Page models on small inputs, and the worked examples at model level (PHASE-3-PLAN.md section 7)."""

from __future__ import annotations

from switchyard.views.model import (
    Num,
    PageModel,
    Stamp,
    Table,
    Text,
    _sorted_refs,
    breakers_model,
    budgets_model,
    daily_model,
    facts,
    site_models,
    trace_file_name,
)
from switchyard.views.sources import from_case
from tests.views.sites import CASE_BY_ID


def _tables(model: PageModel) -> list[Table]:
    return [b for b in model.blocks if isinstance(b, Table)]


def test_trace_file_names_sort_and_pad() -> None:
    assert trace_file_name(1, 6) == "T000001.html"
    assert trace_file_name(42, 1_234_567) == "T0000042.html"
    names = [trace_file_name(n, 12) for n in range(1, 13)]
    assert names == sorted(names)


def test_refs_are_sorted_by_kind_then_number() -> None:
    assert _sorted_refs(["L10", "L2", "K1.team", "T3.a2", "T3", "T10.e1", "L2"]) == (
        "K1.team",
        "L2",
        "L10",
        "T3",
        "T3.a2",
        "T10.e1",
    )


def test_we_17_budget_row_at_model_level() -> None:
    f = facts(from_case(CASE_BY_ID["c07-concurrent-overspend"]))
    (table,) = _tables(budgets_model(f))[:1]
    row = table.rows[0]
    period, spent, held = row[0][0], row[1][0], row[2][0]
    assert isinstance(period, Text) and period.value == "2026-11"
    assert isinstance(spent, Num) and (spent.value, spent.refs) == (9_970, ("L1", "L3", "L5"))
    assert isinstance(held, Num) and (held.value, held.refs) == (0, ())


def test_we_30_daily_row_at_model_level() -> None:
    f = facts(from_case(CASE_BY_ID["c02-provider-outage"]))
    table = _tables(daily_model(f))[0]
    (row,) = table.rows
    values = {}
    for header, cell in zip(("date", "team", *table.headers[2:]), row, strict=True):
        if cell and isinstance(cell[0], Num):
            values[header] = cell[0].value
    assert values["requests"] == 6 and values["ok"] == 6
    assert values["attempts"] == 11 and values["failed attempts"] == 5
    assert values["input tokens"] == 2_400 and values["output tokens"] == 72
    assert values["cost µUSD"] == 650 and values["cost USD"] == 650


def test_we_08_to_11_breaker_timeline_at_model_level() -> None:
    f = facts(from_case(CASE_BY_ID["c02-provider-outage"]))
    timeline = _tables(breakers_model(f))[0]
    events = []
    for row in timeline.rows:
        at, code = row[0][0], row[1][0]
        assert isinstance(at, Stamp) and isinstance(code, Text)
        events.append((at.ms - f.inputs.traces[0].arrived_ms, code.value, row[2][0]))
    assert events == [
        (2_050, "breaker_opened", "open"),
        (3_000, "breaker_open_skip", "unchanged"),
        (13_000, "probe", "half_open"),
        (13_050, "breaker_opened", "open"),
        (24_000, "probe", "half_open"),
        (24_400, "breaker_closed", "closed"),
    ]


def test_site_has_one_page_per_trace_and_the_six_fixed_pages() -> None:
    inputs = from_case(CASE_BY_ID["c02-provider-outage"])
    paths = [m.path for m in site_models(inputs)]
    assert paths == sorted(paths)
    assert {
        "index.html",
        "budgets.html",
        "ledger.html",
        "breakers.html",
        "daily.html",
        "traces/index.html",
    } <= set(paths)
    assert sorted(p for p in paths if p.startswith("traces/T")) == [
        f"traces/T00000{n}.html" for n in range(1, 7)
    ]


def test_a_configured_team_with_no_ledger_line_is_named() -> None:
    inputs = from_case(CASE_BY_ID["c01-routing-basics"])
    model = budgets_model(facts(inputs))
    texts = [part for b in model.blocks for part in getattr(b, "parts", ()) if isinstance(part, str)]
    configured = {name for name, _ in inputs.teams}
    with_lines = {e.team for e in inputs.entries}
    if configured - with_lines:
        assert "This team has no ledger entries." in texts
