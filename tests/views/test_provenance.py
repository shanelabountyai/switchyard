"""Every number on every page ties to a source line, and the tie is right (exit criteria Y3, Y4, Y16).

Pages of every golden case, of a served run (Y10's c02 replay), of a run stopped mid-request (Y11) and of
that run after ``sweep`` (Y14). ``derive.py`` is an independent second implementation of the rules.
"""

from __future__ import annotations

from tests.views import sites
from tests.views.derive import REF_RE, check


def test_every_digit_has_a_source(every_site: list[sites.Site]) -> None:
    checked = 0
    for site in every_site:
        data = site.data
        for path in sorted(site.html):
            page = site.page(path)
            assert page.problems == [], (site.name, path, page.problems)
            for text, sourced, _ in page.texts:
                if any(c.isdigit() for c in text):
                    assert sourced, (site.name, path, text)
            for item in page.sourced:
                for ref in item.refs:
                    assert REF_RE.match(ref), (site.name, path, ref)
                    data.resolve(ref)  # raises when the line does not exist
                if not item.refs:
                    assert item.tag == "data" and item.attrs.get("value") == "0", (site.name, path, item)
                checked += 1
    assert checked > 1000


def test_every_number_is_derived(every_site: list[sites.Site]) -> None:
    checked = 0
    for site in every_site:
        data = site.data
        for path in sorted(site.html):
            page = site.page(path)
            for item in page.sourced:
                try:
                    check(data, page, item)
                except AssertionError as exc:
                    raise AssertionError(f"{site.name} {path} {item.rule} {item.refs[:6]}: {exc}") from None
                checked += 1
    assert checked > 1000


def test_every_usd_figure_is_format_usd_of_the_same_int(every_site: list[sites.Site]) -> None:
    """Y16: a USD figure on a page is ``format_usd`` of its ``value``; a µUSD figure is its grouped int."""
    from switchyard.money import format_usd

    for site in every_site:
        for path in sorted(site.html):
            for item in site.page(path).sourced:
                if item.tag != "data":
                    continue
                value = int(item.attrs["value"])
                assert item.text in (f"{value:,}", format_usd(value)), (site.name, path, item.text)


def test_the_derivation_catches_a_wrong_source_a_wrong_sum_and_a_wrong_text() -> None:
    """The check is not vacuous: tampering with one element of c02's budget page is caught."""
    from tests.views.htmlcheck import parse

    site = sites.case_site(sites.CASE_BY_ID["c02-provider-outage"])
    html = site.html["budgets.html"]
    assert 'value="650" data-rule="spent" data-src="L2 L4 L6' in html
    for old, new in (
        ('data-rule="spent" data-src="L2 L4 L6', 'data-rule="spent" data-src="L4 L6'),  # a missing line
        ('value="650" data-rule="spent"', 'value="651" data-rule="spent"'),  # a wrong sum
        (
            'data-src="L2 L4 L6 L8 L10 L12 L14 L16 L18 L20 L22">650<',
            'data-src="L2 L4 L6 L8 L10 L12 L14 L16 L18 L20 L22">651<',
        ),
        ('data-rule="spent" data-src="L2', 'data-rule="spent" data-src="L1 L2'),  # an extra line
    ):
        page = parse(html.replace(old, new, 1))
        failures = 0
        for item in page.sourced:
            try:
                check(site.data, page, item)
            except AssertionError:
                failures += 1
        assert failures >= 1, old


def test_every_expected_row_is_shown(every_site: list[sites.Site]) -> None:
    """Review finding: Y3 and Y4 check each number shown; this checks that no budget, daily or provider row is
    missing.

    The expected rows are selected here from the inputs, independently of the view code.
    """
    from switchyard.clock import day_of
    from switchyard.models import EntryKind

    for site in every_site:
        data = site.data
        budgets = site.page("budgets.html")
        shown = {(r[0].refs[0], r[0].text) for r in budgets.rows if r and r[0].rule == "key:period"}
        expected = {(e.team, e.period) for e in data.entries}
        assert len(shown) == len(expected), site.name
        assert {text for _, text in shown} == {period for _, period in expected}, site.name
        breakers = site.page("breakers.html")
        providers = {a.provider for t in data.traces for a in t.attempts} | {
            e.subject
            for t in data.traces
            for e in t.events
            if e.code in ("probe", "breaker_opened", "breaker_closed")
        }
        summary = [r[0].text for r in breakers.rows if r and r[0].rule == "key:provider"]
        assert sorted(set(summary)) == sorted(providers), site.name
        assert len(summary) == len(set(summary)), site.name
        if data.differences:
            continue
        daily = site.page("daily.html")
        rows = {(r[1].text, r[0].text) for r in daily.rows if r and r[0].rule == "key:day"}
        want = {(t.team, day_of(t.arrived_ms)) for t in data.traces}
        want |= {
            (e.team, day_of(e.ts_ms))
            for e in data.entries
            if e.kind in (EntryKind.RESERVE, EntryKind.ADJUSTMENT)
        }
        assert rows == want, site.name
