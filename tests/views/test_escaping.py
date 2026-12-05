"""Hostile input renders as text (exit criterion Y9; AC-E5 on the views).

A served run whose request id, team, app, use case and opening-adjustment memo hold markup and quotes. The
opening adjustment is posted through ``build_gateway(opening=...)``, the only way a served run gets a memo.
"""

from __future__ import annotations

from pathlib import Path

from switchyard.views.html import esc
from switchyard.views.render import render_site
from switchyard.views.sources import from_data_dir
from tests.helpers import team
from tests.http.common import client, gateway, post, triage
from tests.views.htmlcheck import parse
from tests.views.sites import write_teams_file

HOSTILE = {
    "request_id": "<script>alert(\"r\")</script> & 'id' >",
    "team": "<script>t</script>\"&'>team",
    "app": "<b>app</b> & \"quoted\" 'single' >",
    "use_case": "</td></tr><tr><td>use&case'\">",
    "memo": "<script>document.title='m'</script> & \"memo\" >",
}
MARKER = "MARKER-message-text-that-must-never-appear"
ALLOWED_TAGS = {
    "html", "head", "meta", "title", "style", "body", "a", "p", "nav", "ul", "li", "main", "h1", "h2", "h3",
    "table", "caption", "thead", "tbody", "tr", "th", "td", "data", "time", "span",
}  # fmt: skip


def _hostile_site(root: Path) -> dict[str, str]:
    teams = {HOSTILE["team"]: team()}
    data_dir = root.joinpath("hostile-run")
    gw, _ = gateway(teams=teams, data_dir=data_dir, opening=[(HOSTILE["team"], 500, HOSTILE["memo"])])
    headers, body = triage(HOSTILE["request_id"], team_name=HOSTILE["team"], content=MARKER)
    headers = [
        (
            k,
            HOSTILE["app"]
            if k == "x-switchyard-app"
            else HOSTILE["use_case"]
            if k == "x-switchyard-use-case"
            else v,
        )
        for k, v in headers
    ]
    response = post(client(gw), (headers, body))
    gw.close()
    assert response.status_code == 200, response.get_data()
    return render_site(from_data_dir(data_dir, write_teams_file(teams, root.joinpath("teams.yaml"))))


def test_hostile_fields_are_escaped_and_add_no_element(tmp_path: Path) -> None:
    site = _hostile_site(tmp_path)
    seen = {name: False for name in HOSTILE}
    for path, html in sorted(site.items()):
        page = parse(html)
        assert page.problems == [], (path, page.problems)
        assert {e.tag for e in page.elements} <= ALLOWED_TAGS, path
        text = page.visible_text()
        for name, value in HOSTILE.items():
            if value in text:
                seen[name] = True
                assert esc(value) in html, (path, name)
            assert value not in html, (path, name)  # never raw
        assert "<script" not in html.lower()
    assert all(seen.values()), seen


def test_message_text_appears_on_no_page(tmp_path: Path) -> None:
    for path, html in _hostile_site(tmp_path).items():
        assert MARKER not in html, path
