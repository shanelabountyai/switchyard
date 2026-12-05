"""Build the engine, the file sinks and the :class:`Gateway` (does file I/O; imports no HTTP library).

``switchyard serve`` and the test replay helper both call :func:`build_gateway`, so the replay tests exercise
the same wiring the server uses.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from switchyard.breaker import Health
from switchyard.cache import ExactCache
from switchyard.clock import Clock
from switchyard.engine import Engine
from switchyard.ledger import Ledger
from switchyard.models import Catalog, RoutingPolicy, TeamConfig
from switchyard.providers.base import Provider
from switchyard.providers.fake import FakeProvider, ScriptWindow
from switchyard.server.mapping import ASSIGNED_ID_PREFIX
from switchyard.server.sinks import JsonlFile

LEDGER_FILE = "ledger.jsonl"
TRACES_FILE = "traces.jsonl"

ProviderWrapper = Callable[[Mapping[str, Provider]], Mapping[str, Provider]]


@dataclass
class Gateway:
    """One engine behind the HTTP app, plus the request-id counter and the fail-stop flag."""

    engine: Engine
    fake_controls: bool
    ledger_file: JsonlFile | None = None
    trace_file: JsonlFile | None = None
    on_failed: Callable[[], None] | None = None
    _counter: int = field(default=0, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)
    _failed: bool = field(default=False, init=False)

    def assign_id(self) -> str:
        """``sw-00000001``, ``sw-00000002``, ... from a locked counter. No randomness."""
        with self._lock:
            self._counter += 1
            return f"{ASSIGNED_ID_PREFIX}{self._counter:08d}"

    @property
    def failed(self) -> bool:
        with self._lock:
            return self._failed

    def mark_failed(self) -> None:
        """A file write failed. Every later request answers 500 and ``serve`` exits 1."""
        with self._lock:
            first = not self._failed
            self._failed = True
        if first and self.on_failed is not None:
            self.on_failed()

    def close(self) -> None:
        for sink in (self.ledger_file, self.trace_file):
            if sink is not None:
                sink.close()


def build_gateway(
    policy: RoutingPolicy,
    catalog: Catalog,
    teams: Mapping[str, TeamConfig],
    scripts: Mapping[str, Sequence[ScriptWindow]],
    clock: Clock,
    *,
    data_dir: Path | None,
    fake_controls: bool,
    opening: Sequence[tuple[str, int, str]] = (),
    keep_traces: bool = True,
    wrap_providers: ProviderWrapper | None = None,
) -> Gateway:
    """Wire one gateway. ``opening`` holds ``(team, amount_micro, memo)`` adjustments posted at start.

    With ``data_dir``, the directory is created if missing, and ``ledger.jsonl`` and ``traces.jsonl`` are
    created in it (an existing file is an error). The ledger's sink is attached before any opening adjustment,
    so the file holds every line from line 1. Fake script time zero is ``clock.now_ms()``.
    """
    ledger_file: JsonlFile | None = None
    trace_file: JsonlFile | None = None
    if data_dir is not None:
        data_dir.mkdir(parents=True, exist_ok=True)
        ledger_file = JsonlFile(data_dir.joinpath(LEDGER_FILE))
        try:
            trace_file = JsonlFile(data_dir.joinpath(TRACES_FILE))
        except BaseException:
            ledger_file.close()
            raise
    ledger = Ledger(on_append=ledger_file.write_entry if ledger_file is not None else None)
    start = clock.now_ms()
    for team, amount, memo in opening:
        ledger.adjust(team, amount, start, memo)
    health = Health(policy.engine.breaker, policy.engine.retry_budget)
    cache = ExactCache(policy.engine.cache_max_entries)
    providers: Mapping[str, Provider] = {
        p: FakeProvider(p, scripts.get(p, ()), start) for p in catalog.providers()
    }
    if wrap_providers is not None:
        providers = wrap_providers(providers)
    engine = Engine(
        policy,
        catalog,
        teams,
        providers,
        clock,
        ledger,
        health,
        cache,
        on_trace=trace_file.write_trace if trace_file is not None else None,
        keep_traces=keep_traces,
    )
    return Gateway(engine=engine, fake_controls=fake_controls, ledger_file=ledger_file, trace_file=trace_file)
