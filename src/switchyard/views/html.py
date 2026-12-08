"""Markup helpers: escaping, the palette, page and table helpers, and the one number helper (D-079, D-081).

Pure. This is the only module that calls ``html.escape`` or writes a digit into markup. Every string from the
input goes through :func:`esc`. Every number goes through :func:`num` or :func:`stamp`, into an element that
names its sources (``data-src``) and its rule (``data-rule``). Template text may hold no digit.
"""

from __future__ import annotations

import html
from collections.abc import Sequence

from switchyard.clock import format_utc
from switchyard.labels import LABEL
from switchyard.money import format_usd
from switchyard.views.model import (
    Block,
    Bullets,
    Cell,
    Heading,
    Inline,
    Link,
    Num,
    Para,
    Stamp,
    Table,
    Text,
)

TITLE_SUFFIX = "Switchyard views"

# The palette as data (D-090): (selector, text colour, background colour). One light theme. The colour rules
# of the style sheet are generated from this list, the rule colour and the focus outline colour; no other rule
# sets a colour. Design tokens: docs/switchyard/DESIGN-BRIEF.md section 5 (D-118).
INK = "#1b1f24"
PAGE = "#f4f6f9"
WHITE = "#ffffff"
BAND = "#f8fafc"
HEAD = "#e8edf3"
LINK = "#0b4f9c"
MUTED = "#4b5563"
NAVY = "#12263f"
PALETTE: tuple[tuple[str, str, str], ...] = (
    ("body", INK, PAGE),
    ("a", LINK, PAGE),
    (".label", "#5a3b00", "#fff3d1"),
    ("nav.site", WHITE, NAVY),
    ("nav.site .sub", "#9fb3c8", NAVY),
    ("nav.site a", "#d5e0ee", NAVY),
    ("nav.site a[aria-current]", WHITE, "#22456f"),
    ("main > h1 + p", MUTED, PAGE),
    ("td", INK, WHITE),
    ("td a", LINK, WHITE),
    ("tbody tr:nth-child(even) td", INK, BAND),
    ("tbody tr:nth-child(even) td a", LINK, BAND),
    ("th", INK, HEAD),
    ("th a", LINK, HEAD),
    ("caption", MUTED, PAGE),
    (".banner", "#7d1010", "#fdecec"),
)
PAGE_BACKGROUND = PAGE
RULE_COLOUR = "#d4dbe4"  # table and section lines; decorative, not text
FOCUS_OUTLINE = "#a84f00"
FOCUS_ON_NAV = (
    "#ffc46b"  # focus outline inside the navy header: 9.72:1 on NAVY, 6.22:1 on the current tab (D-130)
)

_LAYOUT = """\
*, *::before, *::after { box-sizing: border-box; }
body { font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  font-size: 15px; line-height: 1.5; margin: 0; padding: 0; }
.skip { position: absolute; left: -10000px; }
.skip:focus { position: static; display: inline-block; margin: 0.5rem; }
.label { margin: 0; padding: 0.4rem 1.5rem; font-size: 0.85rem; font-weight: 600; }
nav.site { padding: 0.9rem 1.5rem 0; }
nav.site .brand { margin: 0; font-size: 1.15rem; font-weight: 700; letter-spacing: 0.01em; }
nav.site .sub { font-weight: 400; margin-left: 0.5rem; font-size: 0.9rem; }
nav.site ul { list-style: none; margin: 0.7rem 0 0; padding: 0; display: flex; flex-wrap: wrap;
  gap: 0.25rem; }
nav.site a { display: inline-block; padding: 0.45rem 0.85rem; text-decoration: none;
  border-radius: 6px 6px 0 0; font-weight: 500; }
nav.site a:hover { text-decoration: underline; }
main { max-width: 1240px; margin: 0 auto; padding: 1.5rem 1.5rem 3rem; }
h1 { font-size: 1.75rem; line-height: 1.25; margin: 0.25rem 0 0.75rem; }
h2 { font-size: 1.15rem; margin: 2rem 0 0.75rem; padding-top: 1.25rem; border-top: 1px solid; }
h3 { font-size: 1rem; margin: 1.5rem 0 0.5rem; }
main > h1 + p { margin: 0 0 0.25rem; font-size: 0.9rem; }
main p, main ul { max-width: 72rem; }
li { margin: 0.2rem 0; }
.banner { padding: 0.6rem 0.9rem; border-left: 4px solid; border-radius: 4px; font-weight: 600; }
main { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; margin: 0.5rem 0 1.75rem; border: 1px solid;
  font-size: 0.93rem; }
caption { text-align: left; font-size: 0.78rem; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.06em; padding: 0.6rem 0.75rem; }
th, td { border-bottom: 1px solid; padding: 0.4rem 0.6rem; text-align: left; vertical-align: top; }
thead th { font-size: 0.82rem; font-weight: 600; border-top: 1px solid; vertical-align: bottom; }
tbody th { font-weight: 600; }
td.num { text-align: right; }
td { overflow-wrap: break-word; }
td span[data-rule="field:config_version"] { overflow-wrap: anywhere; }
data { font-variant-numeric: tabular-nums; }
td data, td time, th time { white-space: nowrap; }
tbody tr:last-child th, tbody tr:last-child td { border-bottom: 0; }
@media (max-width: 640px) {
  .label, nav.site { padding-left: 1rem; padding-right: 1rem; }
  main { padding: 1rem 1rem 2rem; }
  h1 { font-size: 1.4rem; }
}
@media print {
  nav.site ul, .skip { display: none; }
  main { overflow: visible; }
}
"""


def color_rules() -> list[str]:
    rules = [f"{sel} {{ color: {fg}; background-color: {bg}; }}" for sel, fg, bg in PALETTE]
    rules.append(f"table, th, td, h2, thead th {{ border-color: {RULE_COLOUR}; }}")
    rules.append(f".banner {{ border-left-color: {PALETTE[-1][1]}; }}")
    rules.append(f":focus-visible {{ outline: 3px solid {FOCUS_OUTLINE}; outline-offset: 2px; }}")
    rules.append(f"nav.site a:focus-visible {{ outline-color: {FOCUS_ON_NAV}; outline-offset: -3px; }}")
    print_nav = "nav.site, nav.site .sub, nav.site a, nav.site a[aria-current]"
    rules.append(f"@media print {{ {print_nav} {{ color: {INK}; background-color: {WHITE}; }} }}")
    return rules


def style_sheet() -> str:
    return _LAYOUT + "".join(rule + "\n" for rule in color_rules())


def esc(text: str) -> str:
    """The one call to ``html.escape``. Quotes are escaped too, so the result is safe in an attribute."""
    return html.escape(text, quote=True)


def static(text: str) -> str:
    """Template text. It may hold no digit: every digit on a page carries a source (Y3)."""
    if any(char.isdigit() for char in text):
        raise ValueError(f"template text holds a digit: {text!r}")
    return esc(text)


def _attrs(refs: Sequence[str], rule: str) -> str:
    return f'data-rule="{esc(rule)}" data-src="{esc(" ".join(refs))}"'


def num(n: Num) -> str:
    """An integer with comma grouping, or ``format_usd`` of the same integer for USD."""
    shown = format_usd(n.value) if n.usd else f"{n.value:,}"
    return f'<data value="{n.value}" {_attrs(n.refs, n.rule)}>{shown}</data>'


def stamp(s: Stamp) -> str:
    shown = format_utc(s.ms)
    return f'<time datetime="{shown}" {_attrs(s.refs, s.rule)}>{shown}</time>'


def text(t: Text) -> str:
    return f"<span {_attrs(t.refs, t.rule)}>{esc(t.value)}</span>"


def inline(part: Inline) -> str:
    if isinstance(part, Num):
        return num(part)
    if isinstance(part, Stamp):
        return stamp(part)
    if isinstance(part, Text):
        return text(part)
    if isinstance(part, Link):
        return f'<a href="{esc(part.href)}">{inlines(part.parts)}</a>'
    return static(part)


def inlines(parts: Sequence[Inline]) -> str:
    return "".join(inline(part) for part in parts)


def table(t: Table) -> str:
    out = [f"<table>\n<caption>{inlines(t.caption)}</caption>\n<thead><tr>"]
    out += [f'<th scope="col">{static(h)}</th>' for h in t.headers]
    out.append("</tr></thead>\n<tbody>\n")
    numeric = len(t.headers) > 2  # right-align numbers in grids, not in two-column field/value tables
    for index, row in enumerate(t.rows):
        row_id = t.row_ids[index] if index < len(t.row_ids) else None
        out.append(f'<tr id="{esc(row_id)}">' if row_id else "<tr>")
        for position, cell in enumerate(row):
            out.append(_cell(cell, head=position == 0, numeric=numeric))
        out.append("</tr>\n")
    out.append("</tbody>\n</table>\n")
    return "".join(out)


def _cell(cell: Cell, *, head: bool, numeric: bool) -> str:
    body = inlines(cell)
    if head:
        return f'<th scope="row">{body}</th>'
    if numeric and len(cell) == 1 and isinstance(cell[0], Num):
        return f'<td class="num">{body}</td>'
    return f"<td>{body}</td>"


def block(b: Block) -> str:
    if isinstance(b, Heading):
        return f"<h{b.level}>{inlines(b.parts)}</h{b.level}>\n"
    if isinstance(b, Para):
        if b.banner:
            return f'<p class="banner" role="status">{inlines(b.parts)}</p>\n'
        return f"<p>{inlines(b.parts)}</p>\n"
    if isinstance(b, Bullets):
        items = "".join(f"<li>{inlines(item)}</li>\n" for item in b.items)
        return f"<ul>\n{items}</ul>\n"
    return table(b)


NAV: tuple[tuple[str, str], ...] = (
    ("index.html", "Overview"),
    ("budgets.html", "Budgets"),
    ("ledger.html", "Ledger"),
    ("breakers.html", "Breakers"),
    ("traces/index.html", "Traces"),
    ("daily.html", "Daily report"),
)


def _current(path: str | None) -> str | None:
    """The nav entry for a page: itself, or the traces index for a request page."""
    if path is None:
        return None
    return "traces/index.html" if path.startswith("traces/") else path


def _aria_current(href: str, current: str | None, path: str | None) -> str:
    """``page`` on the page's own nav entry; ``true`` on Traces from a request page (not that page)."""
    if href != current:
        return ""
    return ' aria-current="page"' if href == path else ' aria-current="true"'


def page(
    kind: str, h1: Sequence[Inline], blocks: Sequence[Block], depth: int, path: str | None = None
) -> str:
    """One whole page. ``depth`` is how many folders below the site root the page sits; ``path`` (relative to
    the site root) marks the current nav entry."""
    prefix = "../" * depth
    current = _current(path)
    nav = "".join(
        f'<li><a href="{esc(prefix + href)}"{_aria_current(href, current, path)}>{static(name)}</a></li>'
        for href, name in NAV
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{static(kind)} · {static(TITLE_SUFFIX)}</title>\n"
        f"<style>\n{style_sheet()}</style>\n</head>\n<body>\n"
        '<a class="skip" href="#main">Skip to main content</a>\n'
        f'<p class="label">{static(LABEL)}</p>\n'
        '<nav class="site" aria-label="Pages">\n'
        '<p class="brand">Switchyard<span class="sub">Admin views</span></p>\n'
        f"<ul>{nav}</ul>\n"
        "</nav>\n"
        '<main id="main">\n'
        f"<h1>{inlines(h1)}</h1>\n" + "".join(block(b) for b in blocks) + "</main>\n</body>\n</html>\n"
    )
