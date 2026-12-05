"""The pages need no network (exit criterion Y6)."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from typer.testing import CliRunner

from switchyard.cli import app
from tests.helpers import ROOT
from tests.views import sites

FORBIDDEN_TAGS = {"script", "iframe", "img", "object", "embed", "video", "audio", "source", "base", "form"}
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def test_no_script_stylesheet_link_frame_or_remote_reference(every_site: list[sites.Site]) -> None:
    for site in every_site:
        for path in sorted(site.html):
            page = site.page(path)
            for element in page.elements:
                assert element.tag not in FORBIDDEN_TAGS, (site.name, path, element.tag)
                assert element.tag != "link", (site.name, path)
                for name in ("href", "src", "action", "srcset", "poster"):
                    value = element.attrs.get(name)
                    if value is None:
                        continue
                    assert not SCHEME.match(value) and not value.startswith("//"), (site.name, path, value)
            assert "@import" not in page.style and "url(" not in page.style


def test_every_link_resolves_to_a_written_file_or_an_id(every_site: list[sites.Site]) -> None:
    for site in every_site:
        ids = {path: set(site.page(path).ids) for path in site.html}
        for path in sorted(site.html):
            for href, _ in site.page(path).links:
                target, _, anchor = href.partition("#")
                if target:
                    joined = PurePosixPath(path).parent.joinpath(target)
                    parts: list[str] = []
                    for part in joined.parts:
                        if part == "..":
                            assert parts, (site.name, path, href)
                            parts.pop()
                        elif part != ".":
                            parts.append(part)
                    resolved = "/".join(parts)
                else:
                    resolved = path
                assert resolved in site.html, (site.name, path, href)
                if anchor:
                    assert anchor in ids[resolved], (site.name, path, href)


CACHES = {".git", "__pycache__", ".pytest_cache", ".hypothesis", ".mypy_cache", ".ruff_cache", ".venv"}


def _tree(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if not CACHES & set(p.parts))


def test_views_writes_nothing_outside_out(tmp_path: Path) -> None:
    work = tmp_path.joinpath("work")
    work.mkdir()
    out = work.joinpath("out")
    case = ROOT / "fixtures" / "cases" / "c02-provider-outage.yaml"
    before = _tree(ROOT)
    result = CliRunner().invoke(app, ["views", "--case", str(case), "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in work.iterdir()) == ["out"]
    assert _tree(ROOT) == before
    written = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert "index.html" in written and len(written) == 12
