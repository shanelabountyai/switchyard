"""Page models to HTML files (D-082). Pure, except :func:`write_site`, which does file I/O."""

from __future__ import annotations

from pathlib import Path

from switchyard.views.html import page
from switchyard.views.model import site_models
from switchyard.views.sources import ViewInputs


class SiteError(ValueError):
    """The output folder cannot be used. Nothing is written."""


def render_site(inputs: ViewInputs) -> dict[str, str]:
    """Relative path (``/`` separated) to the page's HTML, sorted by path."""
    return {
        model.path: page(model.kind, model.h1, model.blocks, model.path.count("/"), model.path)
        for model in site_models(inputs)
    }


def write_site(site: dict[str, str], out_dir: Path) -> None:
    """Write every page under ``out_dir``, which must not exist or must be an empty directory.

    Each file is created with exclusive create, so nothing is overwritten.
    """
    if out_dir.exists() and (not out_dir.is_dir() or any(out_dir.iterdir())):
        raise SiteError(f"{out_dir.name}: exists and is not an empty directory")
    out_dir.mkdir(parents=True, exist_ok=True)
    for relative in sorted(site):
        target = out_dir.joinpath(*relative.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(site[relative])
