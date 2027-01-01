"""Start the Switchyard gateway on 127.0.0.1 with a fake clock, for the Yardstick demo (D-138).

This calls ``switchyard.server.serve.serve``, the same function ``switchyard serve`` calls, with the same
catalog and teams files. The one difference: ``switchyard serve`` passes the real clock, and this passes a
``FakeClock`` that starts at a fixed time. The fakes answer in each model's ``declared_latency_ms`` and the
engine moves the clock by that amount, so every ``latency_ms`` is exact and two runs give byte-identical
output. With the real clock the engine sleeps, and ``latency_ms`` can be a millisecond over.

Fake providers and illustrative prices only. Listens on 127.0.0.1 only. Not for deployment. Lives under
``examples/``, not ``src/``, so the package gains no module (D-065, D-075).

    uv run python examples/yardstick/serve_fake_clock.py --policy POLICY --data-dir DIR [--port 8600]
"""

from __future__ import annotations

import argparse
import signal
import sys
import threading
from pathlib import Path
from types import FrameType

from werkzeug.serving import BaseWSGIServer

from switchyard.clock import FakeClock, parse_utc
from switchyard.server.serve import DEFAULT_PORT, LOOPBACK, ServePaths, serve
from switchyard.server.wiring import Gateway

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "fixtures" / "catalog" / "illustrative-catalog.yaml"
TEAMS = ROOT / "fixtures" / "teams" / "illustrative-teams.yaml"
START = "2026-12-01T00:00:00.000Z"
START_MS = parse_utc(START)


def paths(policy: Path, data_dir: Path) -> ServePaths:
    return ServePaths(catalog=CATALOG, policy=policy, teams=TEAMS, scripts=None, data_dir=data_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)

    def on_ready(server: BaseWSGIServer, gateway: Gateway) -> None:
        def stop(signum: int, frame: FrameType | None) -> None:
            threading.Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)

    def say(line: str) -> None:
        print(line, flush=True)

    say(f"Fake clock from {START} (examples/yardstick/serve_fake_clock.py; D-138)")
    return serve(
        paths(args.policy, args.data_dir),
        LOOPBACK,
        args.port,
        False,
        FakeClock(START_MS),
        say=say,
        on_ready=on_ready,
    )


if __name__ == "__main__":
    sys.exit(main())
