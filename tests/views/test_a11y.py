"""Accessibility basics as defined in PHASE-3-PLAN.md 5.5 (exit criterion Y8). Not a WCAG conformance claim.

Checked on every page of every golden case. The contrast ratio is computed here (floats are fine in tests;
SW-07 scans ``src/`` only).
"""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest

from switchyard.views.html import FOCUS_OUTLINE, PAGE_BACKGROUND, PALETTE, color_rules, style_sheet
from tests.helpers import CASES
from tests.views.htmlcheck import Page
from tests.views.sites import case_site

INTERACTIVE = {"button", "input", "select", "textarea", "form", "details", "summary"}


def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_contrast_helper_matches_known_values() -> None:
    assert round(contrast("#000000", "#ffffff"), 1) == 21.0
    assert round(contrast("#777777", "#ffffff"), 2) == 4.48


def test_every_palette_pair_meets_four_and_a_half_to_one() -> None:
    for selector, fg, bg in PALETTE:
        assert contrast(fg, bg) >= 4.5, (selector, fg, bg, contrast(fg, bg))


def test_focus_outline_meets_three_to_one_against_the_page() -> None:
    assert contrast(FOCUS_OUTLINE, PAGE_BACKGROUND) >= 3.0
    assert ("body", PALETTE[0][1], PAGE_BACKGROUND) == PALETTE[0]


def test_colour_rules_are_exactly_the_generated_ones() -> None:
    sheet = style_sheet()
    colour_lines = [
        line for line in sheet.splitlines() if re.search(r"(color|background|outline|border)[^;]*#", line)
    ]
    assert colour_lines == color_rules()
    assert not re.search(
        r"#[0-9a-fA-F]{3,8}|rgb|hsl", sheet.replace("".join(r + "\n" for r in color_rules()), "")
    )


def _check_page(name: str, page: Page) -> None:
    html = next(e for e in page.elements if e.tag == "html")
    assert html.attrs.get("lang") == "en", name
    assert page.title.strip(), name
    metas = [e.attrs for e in page.elements if e.tag == "meta"]
    assert {"charset": "utf-8"} in metas, name
    assert any(m.get("name") == "viewport" for m in metas), name
    levels = [level for level, _ in page.headings]
    assert levels.count(1) == 1 and levels[0] == 1, name
    for before, after in itertools.pairwise(levels):
        assert after <= before + 1, (name, levels)
    for table in page.tables:
        assert table.has_caption, name
        assert table.th_scopes and all(scope in ("col", "row") for scope in table.th_scopes), name
    links = [e for e in page.elements if e.tag == "a"]
    assert links and links[0].attrs.get("href") == "#main", name
    assert any(e.tag == "main" and e.attrs.get("id") == "main" for e in page.elements), name
    for element in page.elements:
        assert element.tag not in INTERACTIVE, (name, element.tag)
        tabindex = element.attrs.get("tabindex")
        assert tabindex is None or int(tabindex) <= 0, name
        if element.tag == "a":
            assert element.attrs.get("href"), name
    for href, text in page.links:
        assert text.strip(), (name, href)
    assert len(page.ids) == len(set(page.ids)), name
    focus = re.search(r":focus-visible \{ outline: ([0-9]+)px solid #[0-9a-f]{6};", page.style)
    assert focus and int(focus.group(1)) >= 2, name


@pytest.mark.parametrize("path", CASES, ids=lambda p: p.stem)
def test_every_page_meets_the_basics(path: Path) -> None:
    site = case_site(path)
    for name in sorted(site.html):
        _check_page(name, site.page(name))


def test_status_words_are_printed_not_coloured() -> None:
    site = case_site(CASES[1])
    assert "ok" in site.page("traces/index.html").visible_text()
