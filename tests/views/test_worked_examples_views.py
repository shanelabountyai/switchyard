"""Worked examples on the views, with their PRD values and sources (exit criterion Y5)."""

from __future__ import annotations

from tests.views.htmlcheck import Page, Sourced, parse
from tests.views.sites import CASE_BY_ID, case_site


def _row(page: Page, head_rule: str, head_text: str, *, nth: int = 0) -> list[Sourced]:
    rows = [row for row in page.rows if row and row[0].rule == head_rule and row[0].text == head_text]
    return rows[nth]


def _in(row: list[Sourced], rule: str) -> Sourced:
    (found,) = [item for item in row if item.rule == rule]
    return found


def test_we_17_c07_budget_page() -> None:
    page = case_site(CASE_BY_ID["c07-concurrent-overspend"]).page("budgets.html")
    row = _row(page, "key:period", "2026-11")
    spent = _in(row, "spent")
    assert (spent.attrs["value"], spent.text, spent.refs) == ("9970", "9,970", ["L1", "L3", "L5"])
    held = _in(row, "held")
    assert (held.attrs["value"], held.refs) == ("0", [])
    assert any(text == "Team " for text, _, _ in page.texts)


def test_we_30_c02_daily_page() -> None:
    page = case_site(CASE_BY_ID["c02-provider-outage"]).page("daily.html")
    row = _row(page, "key:day", "2026-11-02")
    assert _in(row, "key:team").text == "support"
    expected = {
        "report:requests": "6",
        "report:ok": "6",
        "report:attempts": "11",
        "report:failed_attempts": "5",
        "report:input_tokens": "2,400",
        "report:output_tokens": "72",
        "report:cost_micro": "650",
        "report:cost_usd": "0.000650",
    }
    for rule, text in expected.items():
        assert _in(row, rule).text == text, rule


def test_we_08_to_11_c02_breaker_page() -> None:
    site = case_site(CASE_BY_ID["c02-provider-outage"])
    page = site.page("breakers.html")
    html = site.html["breakers.html"]
    alder = html.split('Breaker timeline for provider <span data-rule="key:provider"', 1)[1]
    assert alder.split(">", 1)[1].startswith("alder<")
    timeline_table = parse(alder.split("</table>", 1)[0] + "</table>")
    timeline = [(row[0].text, row[1].text) for row in timeline_table.rows if len(row) >= 2]
    assert timeline == [
        ("2026-11-02T09:00:02.050Z", "breaker_opened"),
        ("2026-11-02T09:00:03.000Z", "breaker_open_skip"),
        ("2026-11-02T09:00:13.000Z", "probe"),
        ("2026-11-02T09:00:13.050Z", "breaker_opened"),
        ("2026-11-02T09:00:24.000Z", "probe"),
        ("2026-11-02T09:00:24.400Z", "breaker_closed"),
    ]
    text = page.visible_text()
    for state in ("open", "half_open", "closed", "unchanged"):
        assert state in text
    summary = _row(page, "key:provider", "alder", nth=-1)
    assert _in(summary, "count:event:breaker_open_skip").text == "1"


def test_we_22_c11_two_periods() -> None:
    page = case_site(CASE_BY_ID["c11-period-rollover"]).page("budgets.html")
    assert _in(_row(page, "key:period", "2026-11"), "spent").text == "9,950"
    assert _in(_row(page, "key:period", "2026-12"), "spent").text == "90"


def test_we_23_c12_cost_on_the_reserve_day() -> None:
    page = case_site(CASE_BY_ID["c12-period-straddle"]).page("daily.html")
    assert _in(_row(page, "key:day", "2026-11-30"), "report:cost_micro").text == "90"
    assert not [row for row in page.rows if row and row[0].text == "2026-12-01"]


def test_we_25_c13_hit_with_avoided_cost() -> None:
    site = case_site(CASE_BY_ID["c13-cache-exact"])
    hits = []
    for path in sorted(p for p in site.html if p.startswith("traces/T")):
        page = site.page(path)
        cache = [i for i in page.sourced if i.rule == "field:cache"]
        avoided = [i for i in page.sourced if i.rule == "field:avoided_micro"]
        if cache and cache[0].text == "hit":
            hits.append(avoided[0].text)
    assert "320" in hits


def test_we_04_c01_no_route_trace_page() -> None:
    site = case_site(CASE_BY_ID["c01-routing-basics"])
    found = False
    for path in sorted(p for p in site.html if p.startswith("traces/T")):
        page = site.page(path)
        status = [i for i in page.sourced if i.rule == "field:status"]
        if status[0].text != "no_route":
            continue
        found = True
        text = page.visible_text()
        assert "empty chain" in text
        assert "No attempts." in text
        assert not [i for i in page.sourced if i.rule == "field:started_ms"]
    assert found
