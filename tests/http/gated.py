"""A test-only gate around a fake provider, so a test can hold calls in flight and release them in order.

It is a fake around a fake. Tests that use it state the interleaving with events; they do not sleep and hope.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from switchyard.models import ModelSpec, Request
from switchyard.providers.base import Provider, ProviderResult
from switchyard.server.wiring import ProviderWrapper

TIMEOUT_S = 10


class GateTimeout(AssertionError):
    """A gate waited too long: the test is broken or the engine deadlocked."""


@dataclass
class Gate:
    entered: threading.Event = field(default_factory=threading.Event)
    release: threading.Event = field(default_factory=threading.Event)

    def wait_entered(self) -> None:
        if not self.entered.wait(TIMEOUT_S):
            raise GateTimeout("a gated call never arrived")


class GatedProvider:
    """``gates`` maps a ``request_id`` to one gate per call that request makes on this provider."""

    def __init__(self, inner: Provider, gates: Mapping[str, Sequence[Gate]]) -> None:
        self._inner = inner
        self._lock = threading.Lock()
        self._gates = {rid: list(g) for rid, g in gates.items()}

    def call(
        self,
        model: ModelSpec,
        request: Request,
        started_ms: int,
        timeout_ms: int,
        fake_output_tokens: int | None,
        tag: str,
    ) -> ProviderResult:
        with self._lock:
            queue = self._gates.get(request.request_id)
            gate = queue.pop(0) if queue else None
        if gate is not None:
            gate.entered.set()
            if not gate.release.wait(TIMEOUT_S):
                raise GateTimeout(f"gate for {request.request_id} was never released")
        return self._inner.call(model, request, started_ms, timeout_ms, fake_output_tokens, tag)


def gate_provider(provider: str, gates: Mapping[str, Sequence[Gate]]) -> ProviderWrapper:
    """A ``wrap_providers`` function for ``build_gateway`` that gates one provider."""

    def wrap(providers: Mapping[str, Provider]) -> Mapping[str, Provider]:
        wrapped = dict(providers)
        wrapped[provider] = GatedProvider(providers[provider], gates)
        return wrapped

    return wrap
