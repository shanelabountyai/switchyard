"""X9 and the serve start-up order: loopback only, and a refused start leaves nothing behind."""

from __future__ import annotations

import http.client
import json
import socket
import threading
from pathlib import Path
from typing import Any

import pytest
from werkzeug.serving import BaseWSGIServer

from switchyard.clock import FakeClock
from switchyard.server.serve import (
    BANNER,
    EXIT_BAD_INPUT,
    EXIT_OK,
    LOOPBACK,
    ServePaths,
    serve,
)
from switchyard.server.wiring import LEDGER_FILE, TRACES_FILE, Gateway
from tests.helpers import FIXTURES, START_MS

CATALOG = FIXTURES / "catalog" / "illustrative-catalog.yaml"
POLICY = FIXTURES / "policy" / "illustrative-policy.yaml"
TEAMS = FIXTURES / "teams" / "illustrative-teams.yaml"


def _paths(data_dir: Path, scripts: Path | None = None) -> ServePaths:
    return ServePaths(catalog=CATALOG, policy=POLICY, teams=TEAMS, scripts=scripts, data_dir=data_dir)


def _no_server(*args: Any, **kwargs: Any) -> BaseWSGIServer:
    raise AssertionError("make_server must not be called")


def _empty(data_dir: Path) -> bool:
    return not data_dir.exists() or not any(data_dir.iterdir())


@pytest.mark.parametrize(
    "host", ["0.0.0.0", "localhost", "::1", "192.168.1.10", "127.0.0.2", " 127.0.0.1", ""]
)
def test_refuses_any_other_host(host: str, tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    said: list[str] = []
    code = serve(
        _paths(data_dir), host, 0, False, FakeClock(START_MS), say=said.append, make_server=_no_server
    )
    assert code == EXIT_BAD_INPUT == 2
    assert said[0] == BANNER
    assert "127.0.0.1" in said[1]
    assert _empty(data_dir)


def test_existing_file_refused_before_binding(tmp_path: Path) -> None:
    for name in (LEDGER_FILE, TRACES_FILE):
        data_dir = tmp_path / name
        data_dir.mkdir()
        data_dir.joinpath(name).write_text("old\n")
        code = serve(
            _paths(data_dir),
            LOOPBACK,
            0,
            False,
            FakeClock(START_MS),
            say=lambda _: None,
            make_server=_no_server,
        )
        assert code == EXIT_BAD_INPUT
        assert [p.name for p in data_dir.iterdir()] == [name]
        assert data_dir.joinpath(name).read_text() == "old\n"


def test_bad_config_and_billing_scripts_refused(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    bad = tmp_path / "teams.yaml"
    bad.write_text("teams: {}\n")
    paths = ServePaths(catalog=CATALOG, policy=POLICY, teams=bad, scripts=None, data_dir=data_dir)
    assert (
        serve(paths, LOOPBACK, 0, False, FakeClock(START_MS), say=lambda _: None, make_server=_no_server)
        == EXIT_BAD_INPUT
    )
    scripts = tmp_path / "scripts.yaml"
    scripts.write_text(
        "illustrative: true\nscripts:\n  alder:\n"
        "    - {from_ms: 0, to_ms: 1000, outcome: timeout, billed_input_tokens: 5}\n"
    )
    said: list[str] = []
    assert (
        serve(
            _paths(data_dir, scripts),
            LOOPBACK,
            0,
            False,
            FakeClock(START_MS),
            say=said.append,
            make_server=_no_server,
        )
        == EXIT_BAD_INPUT
    )
    assert "billed tokens are refused" in said[-1]
    scripts.write_text("illustrative: true\nscripts:\n  nobody: []\n")
    assert (
        serve(
            _paths(data_dir, scripts),
            LOOPBACK,
            0,
            False,
            FakeClock(START_MS),
            say=lambda _: None,
            make_server=_no_server,
        )
        == EXIT_BAD_INPUT
    )
    assert _empty(data_dir)


def test_port_in_use_leaves_the_data_directory_empty(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        blocker.bind((LOOPBACK, 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]
        said: list[str] = []
        code = serve(_paths(data_dir), LOOPBACK, port, False, FakeClock(START_MS), say=said.append)
    finally:
        blocker.close()
    assert code == EXIT_BAD_INPUT
    assert "cannot listen" in said[-1]
    assert _empty(data_dir)


def test_loopback_smoke(tmp_path: Path) -> None:
    """The only test that opens a socket, and the socket is loopback: start, post WE-01, read a 200, stop."""
    data_dir = tmp_path / "data"
    ready = threading.Event()
    holder: dict[str, Any] = {}

    def on_ready(server: BaseWSGIServer, gateway: Gateway) -> None:
        holder["server"], holder["gateway"] = server, gateway
        ready.set()

    result: dict[str, int] = {}
    thread = threading.Thread(
        target=lambda: result.update(
            code=serve(
                _paths(data_dir),
                LOOPBACK,
                0,
                True,
                FakeClock(START_MS),
                say=lambda _: None,
                on_ready=on_ready,
            )
        )
    )
    thread.start()
    assert ready.wait(10)
    server: BaseWSGIServer = holder["server"]
    try:
        assert server.server_address[0] == LOOPBACK
        conn = http.client.HTTPConnection(LOOPBACK, server.server_port, timeout=10)
        body = json.dumps(
            {"messages": [{"role": "user", "content": "Illustrative ticket text 1"}], "max_tokens": 50}
        )
        conn.request(
            "POST",
            "/v1/chat/completions",
            body=body.encode(),
            headers={
                "Content-Type": "application/json",
                "X-Switchyard-Team": "marketing",
                "X-Switchyard-App": "helpdesk",
                "X-Switchyard-Use-Case": "triage",
                "X-Switchyard-Task-Class": "classify",
                "X-Switchyard-Request-Id": "we01",
                "X-Switchyard-Fake-Input-Tokens": "400",
                "X-Switchyard-Fake-Output-Tokens": "12",
            },
        )
        response = conn.getresponse()
        payload = json.loads(response.read())
        assert response.status == 200
        assert payload["switchyard"]["request_id"] == "we01"
        conn.request("GET", "/healthz")
        health = conn.getresponse()
        assert health.status == 200 and json.loads(health.read())["fakes_only"] is True
        conn.close()
    finally:
        server.shutdown()
        thread.join(10)
    assert not thread.is_alive()
    assert result["code"] == EXIT_OK
    assert len(data_dir.joinpath(TRACES_FILE).read_text().splitlines()) == 1
    assert data_dir.joinpath(LEDGER_FILE).read_text().count("\n") == 2  # reserve and settle
