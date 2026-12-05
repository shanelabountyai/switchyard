"""SW-01 for views: the same input gives byte-identical pages (exit criterion Y7)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from switchyard.cli import app
from switchyard.views.render import render_site
from switchyard.views.sources import from_case
from tests.helpers import CASES, ROOT


@pytest.mark.parametrize("path", CASES, ids=lambda p: p.stem)
def test_each_case_renders_byte_identically_twice(path: Path) -> None:
    first, second = render_site(from_case(path)), render_site(from_case(path))
    assert list(first) == list(second)
    assert first == second


@pytest.mark.parametrize("path", CASES, ids=lambda p: p.stem)
def test_no_generation_time_host_or_absolute_path(path: Path) -> None:
    site = render_site(from_case(path))
    for name, html in site.items():
        for needle in (str(ROOT), "/home/", "/tmp/", "/Users/", "C:\\\\", "localhost", "127.0.0.1"):
            assert needle not in html, (name, needle)
        assert "generated" not in html.lower(), name
        assert not re.search(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z", re.sub(r"<[^>]*>", "", _title(html)))


def _title(html: str) -> str:
    return html.split("<title>", 1)[1].split("</title>", 1)[0]


def test_cli_output_folders_are_identical(tmp_path: Path) -> None:
    case = str(ROOT / "fixtures" / "cases" / "c02-provider-outage.yaml")
    runner = CliRunner()
    for name in ("a", "b"):
        result = runner.invoke(app, ["views", "--case", case, "--out", str(tmp_path / name)])
        assert result.exit_code == 0, result.output
    a = {p.relative_to(tmp_path / "a"): p.read_bytes() for p in (tmp_path / "a").rglob("*") if p.is_file()}
    b = {p.relative_to(tmp_path / "b"): p.read_bytes() for p in (tmp_path / "b").rglob("*") if p.is_file()}
    assert a == b and len(a) == 12
