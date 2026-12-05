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
# of the style sheet are generated from this list and the focus outline colour; no other rule sets a colour.
PALETTE: tuple[tuple[str, str, str], ...] = (
    ("body", "#1b1b1b", "#ffffff"),
    ("a", "#0a4a85", "#ffffff"),
    ("th a", "#0a4a85", "#eef1f4"),
    (".label", "#5a3b00", "#fff3d1"),
    (".banner", "#7d1010", "#fdecec"),
    ("th", "#1b1b1b", "#eef1f4"),
    ("caption", "#1b1b1b", "#ffffff"),
)
PAGE_BACKGROUND = "#ffffff"
FOCUS_OUTLINE = "#a84f00"

_LAYOUT = """\
body { font-family: system-ui, sans-serif; line-height: 1.45; margin: 0 auto; padding: 1rem; }
.skip { position: absolute; left: -10000px; }
.skip:focus { position: static; }
.label, .banner { padding: 0.25rem 0.5rem; }
nav ul { list-style: none; padding: 0; display: flex; flex-wrap: wrap; gap: 1rem; }
table { border-collapse: collapse; margin: 0.5rem 0 1.5rem; }
caption { text-align: left; font-weight: bold; padding: 0.25rem 0; }
th, td { border: 1px solid; padding: 0.2rem 0.4rem; text-align: left; vertical-align: top; }
td data, td time { white-space: nowrap; }
"""


def color_rules() -> list[str]:
    rules = [f"{sel} {{ color: {fg}; background-color: {bg}; }}" for sel, fg, bg in PALETTE]
    rules.append(f":focus-visible {{ outline: 3px solid {FOCUS_OUTLINE}; outline-offset: 2px; }}")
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
    for index, row in enumerate(t.rows):
        row_id = t.row_ids[index] if index < len(t.row_ids) else None
        out.append(f'<tr id="{esc(row_id)}">' if row_id else "<tr>")
        for position, cell in enumerate(row):
            out.append(_cell(cell, head=position == 0))
        out.append("</tr>\n")
    out.append("</tbody>\n</table>\n")
    return "".join(out)


def _cell(cell: Cell, *, head: bool) -> str:
    body = inlines(cell)
    return f'<th scope="row">{body}</th>' if head else f"<td>{body}</td>"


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


def page(kind: str, h1: Sequence[Inline], blocks: Sequence[Block], depth: int) -> str:
    """One whole page. ``depth`` is how many folders below the site root the page sits."""
    prefix = "../" * depth
    nav = "".join(f'<li><a href="{esc(prefix + href)}">{static(name)}</a></li>' for href, name in NAV)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{static(kind)} · {static(TITLE_SUFFIX)}</title>\n"
        f"<style>\n{style_sheet()}</style>\n</head>\n<body>\n"
        '<a class="skip" href="#main">Skip to main content</a>\n'
        f'<p class="label">{static(LABEL)}</p>\n'
        f'<nav aria-label="Pages"><ul>{nav}</ul></nav>\n'
        '<main id="main">\n'
        f"<h1>{inlines(h1)}</h1>\n" + "".join(block(b) for b in blocks) + "</main>\n</body>\n</html>\n"
    )
