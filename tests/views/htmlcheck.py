"""An ``html.parser`` reader for the view pages (PHASE-3-PLAN.md section 8). Test-only.

It collects visible text with whether each piece sits inside a ``data-src`` element, every element's
attributes, the ``data-src`` elements with their text and the table row they sit in, headings, links, ids and
tables, and it checks that tags balance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser

VOID = {"meta", "link", "br", "img", "hr", "input", "source", "wbr", "area", "base", "col", "embed", "track"}


@dataclass
class Sourced:
    """One element that carries ``data-src``."""

    tag: str
    attrs: dict[str, str]
    text: str = ""
    row: int | None = None  # index into Page.rows of the enclosing <tr>, if any
    cell: int | None = None  # index of the enclosing <td>/<th> within that row
    order: int = 0

    @property
    def refs(self) -> list[str]:
        value = self.attrs["data-src"]
        return value.split(" ") if value else []

    @property
    def rule(self) -> str:
        return self.attrs.get("data-rule", "")


@dataclass
class Element:
    tag: str
    attrs: dict[str, str]
    parents: tuple[str, ...]


@dataclass
class TableInfo:
    has_caption: bool = False
    th_scopes: list[str | None] = field(default_factory=list)


@dataclass
class Page:
    elements: list[Element] = field(default_factory=list)
    texts: list[tuple[str, bool, tuple[str, ...]]] = field(default_factory=list)  # (text, sourced, open tags)
    sourced: list[Sourced] = field(default_factory=list)
    rows: list[list[Sourced]] = field(default_factory=list)
    headings: list[tuple[int, str]] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)  # (href, text)
    ids: list[str] = field(default_factory=list)
    tables: list[TableInfo] = field(default_factory=list)
    title: str = ""
    style: str = ""
    body_children: list[Element] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def row_head(self, item: Sourced) -> Sourced | None:
        if item.row is None:
            return None
        row = self.rows[item.row]
        return row[0] if row else None

    def visible_text(self) -> str:
        return "".join(text for text, _, _ in self.texts)


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.page = Page()
        self.stack: list[tuple[str, dict[str, str]]] = []
        self.sourced_open: list[Sourced] = []
        self.link_text: list[list[str]] = []
        self.heading_text: list[list[str]] = []
        self.row_index: int | None = None
        self.cell_index = -1
        self.order = 0

    # --- tags ---

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        attrs = {k: (v if v is not None else "") for k, v in attrs_list}
        parents = tuple(t for t, _ in self.stack)
        element = Element(tag, attrs, parents)
        self.page.elements.append(element)
        if parents and parents[-1] == "body":
            self.page.body_children.append(element)
        if "id" in attrs:
            self.page.ids.append(attrs["id"])
        if tag == "table":
            self.page.tables.append(TableInfo())
        elif tag == "caption" and self.page.tables:
            self.page.tables[-1].has_caption = True
        elif tag == "th" and self.page.tables:
            self.page.tables[-1].th_scopes.append(attrs.get("scope"))
        if tag == "tr":
            self.page.rows.append([])
            self.row_index = len(self.page.rows) - 1
            self.cell_index = -1
        elif tag in ("td", "th"):
            self.cell_index += 1
        if "data-src" in attrs:
            if self.sourced_open:
                self.page.problems.append(f"nested data-src element <{tag}>")
            self.order += 1
            in_row = self.row_index if "tr" in parents else None
            item = Sourced(
                tag, attrs, row=in_row, cell=self.cell_index if in_row is not None else None, order=self.order
            )
            self.page.sourced.append(item)
            if in_row is not None:
                self.page.rows[in_row].append(item)
            self.sourced_open.append(item)
        if tag == "a":
            self.link_text.append([])
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.heading_text.append([])
        if tag not in VOID:
            self.stack.append((tag, attrs))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        if not self.stack or self.stack[-1][0] != tag:
            self.page.problems.append(f"unbalanced </{tag}> (open: {[t for t, _ in self.stack]})")
            return
        _, attrs = self.stack.pop()
        if "data-src" in attrs and self.sourced_open:
            self.sourced_open.pop()
        if tag == "a" and self.link_text:
            self.page.links.append((attrs.get("href", ""), "".join(self.link_text.pop())))
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self.heading_text:
            self.page.headings.append((int(tag[1]), "".join(self.heading_text.pop())))
        if tag == "tr":
            self.row_index = None

    # --- text ---

    def handle_data(self, data: str) -> None:
        open_tags = tuple(t for t, _ in self.stack)
        if "style" in open_tags:
            self.page.style += data
            return
        if "script" in open_tags:
            return
        if "title" in open_tags:
            self.page.title += data
        sourced = bool(self.sourced_open)
        self.page.texts.append((data, sourced, open_tags))
        if self.sourced_open:
            self.sourced_open[-1].text += data
        for parts in self.link_text:
            parts.append(data)
        for parts in self.heading_text:
            parts.append(data)


def parse(text: str) -> Page:
    reader = _Reader()
    reader.feed(text)
    reader.close()
    if reader.stack:
        reader.page.problems.append(f"unclosed tags: {[t for t, _ in reader.stack]}")
    return reader.page
