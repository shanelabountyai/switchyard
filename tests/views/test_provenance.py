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
