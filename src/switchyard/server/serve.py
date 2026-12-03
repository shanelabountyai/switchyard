"""``switchyard serve``: load config, refuse any host but 127.0.0.1, run the server (imports werkzeug).

The steps run in this order so a refused start leaves nothing behind (PHASE-2-PLAN.md section 7):

1. refuse any host that is not exactly ``127.0.0.1``;
2. load and check the catalog, policy, teams and scripts, refusing a script that bills tokens (D-061);
3. refuse if ``ledger.jsonl`` or ``traces.jsonl`` already exists in the data directory (D-057);
4. bind the socket with a placeholder app;
5. only then build the gateway, which creates the files, and attach the real app;
6. serve, one thread per request, with the access log off (the trace is the record).

Werkzeug's server is a development server. That suits a project that is never deployed.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from werkzeug.serving import BaseWSGIServer, WSGIRequestHandler, make_server

from switchyard.clock import Clock
from switchyard.config_io import (
    ConfigError,
    load_catalog,
    load_policy,
    load_scripts_file,
    load_teams_file,
)
from switchyard.server.app import create_app
from switchyard.server.wiring import LEDGER_FILE, TRACES_FILE, Gateway, build_gateway

if TYPE_CHECKING:
    from _typeshed.wsgi import StartResponse, WSGIApplication, WSGIEnvironment

LOOPBACK = "127.0.0.1"
DEFAULT_PORT = 8600  # a proposal (D-058)
BANNER = "Fake providers and illustrative prices only. Listening on 127.0.0.1 only. Not for deployment."

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_BAD_INPUT = 2

MakeServer = Callable[..., BaseWSGIServer]


class ServeError(Exception):
    """A refused start. Nothing was created in the data directory."""


@dataclass(frozen=True)
class ServePaths:
    catalog: Path
    policy: Path
    teams: Path
    scripts: Path | None
    data_dir: Path


class _QuietHandler(WSGIRequestHandler):
    """No access log line: the trace is the record, and the library's log line reads the real clock."""

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        return None


def _placeholder(env: WSGIEnvironment, start_response: StartResponse) -> Iterable[bytes]:
    start_response("503 Service Unavailable", [("Content-Type", "text/plain")])
    return [b"starting"]


def check_host(host: str) -> None:
    if host != LOOPBACK:
        raise ServeError(f"--host must be exactly {LOOPBACK}; refusing {host!r}")


def load_config(paths: ServePaths) -> dict[str, Any]:
    catalog = load_catalog(paths.catalog)
    policy = load_policy(paths.policy)
    teams = load_teams_file(paths.teams)
    scripts = load_scripts_file(paths.scripts) if paths.scripts is not None else {}
    unknown = sorted(set(scripts) - set(catalog.providers()))
    if unknown:
        raise ConfigError(f"{paths.scripts}: scripts: unknown provider {', '.join(unknown)}")
    for provider, windows in sorted(scripts.items()):
        for i, window in enumerate(windows):
            if window.billed_input_tokens is not None or window.billed_output_tokens is not None:
                raise ConfigError(
                    f"{paths.scripts}: scripts.{provider}[{i}]: billed tokens are refused by serve "
                    "(a window that bills more than a request has would answer 500; D-061)"
                )
    return {"catalog": catalog, "policy": policy, "teams": teams, "scripts": scripts}


def check_data_dir(data_dir: Path) -> None:
    for name in (LEDGER_FILE, TRACES_FILE):
        if data_dir.joinpath(name).exists():
            raise ServeError(f"{data_dir.joinpath(name)} already exists; serve starts fresh (D-057)")


def serve(
    paths: ServePaths,
    host: str,
    port: int,
    fake_controls: bool,
    clock: Clock,
    *,
    say: Callable[[str], None] = print,
    make_server: MakeServer = make_server,
    on_ready: Callable[[BaseWSGIServer, Gateway], None] | None = None,
) -> int:
    """Run the gateway until stopped. Returns the exit code: 0, 1 after a failed write, 2 on bad input."""
    say(BANNER)
    try:
        check_host(host)
        config = load_config(paths)
        check_data_dir(paths.data_dir)
    except (ServeError, ConfigError, OSError) as exc:
        say(f"error: {exc}")
        return EXIT_BAD_INPUT
    try:
        server = make_server(LOOPBACK, port, _placeholder, threaded=True, request_handler=_QuietHandler)
    except OSError as exc:
        say(f"error: cannot listen on {LOOPBACK}:{port}: {exc.strerror or exc}")
        return EXIT_BAD_INPUT
    except SystemExit:
        # Werkzeug's server prints the bind error and calls sys.exit(1) when the port is taken.
        say(f"error: cannot listen on {LOOPBACK}:{port}")
        return EXIT_BAD_INPUT
    try:
        try:
            gateway = build_gateway(
                config["policy"],
                config["catalog"],
                config["teams"],
                config["scripts"],
                clock,
                data_dir=paths.data_dir,
                fake_controls=fake_controls,
                keep_traces=False,
            )
        except OSError as exc:
            say(f"error: {exc}")
            return EXIT_BAD_INPUT
        gateway.on_failed = lambda: threading.Thread(target=server.shutdown, daemon=True).start()
        app: WSGIApplication = create_app(gateway)
        server.app = app
        address = server.server_address[0]
        host_text = address.decode("ascii") if isinstance(address, bytes) else str(address)
        controls = "on" if fake_controls else "off"
        say(f"Listening on http://{host_text}:{server.server_port}  (fake controls {controls})")
        if on_ready is not None:
            on_ready(server, gateway)
        try:
            server.serve_forever()
        finally:
            gateway.close()
        if gateway.failed:
            say("error: a ledger or trace line could not be written; stopped")
            return EXIT_FAILED
        return EXIT_OK
    finally:
        server.server_close()
