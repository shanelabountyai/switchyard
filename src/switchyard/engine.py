"""The request engine (PRD 3.7, 5.3, 6.3). The only module that advances the clock.

Order for one request: validation, team lookup, route, cache, attempt loop (breaker check, budget reserve,
provider call, settle, then retry, fall back or stop), cache store, trace. Every request gets one trace.

Phase 2 (PHASE-2-PLAN.md section 6): requests may overlap. The seen-id check and the trace list share one
lock; a call finishes at its start plus its latency (``Clock.advance_to``), so two calls in flight do not add
their latencies; a retry is granted and recorded in one step. With one request at a time nothing changes.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from switchyard.breaker import PROBE, CircuitBreaker, Health
from switchyard.budget import downgrade_chain
from switchyard.cache import CacheEntry, ExactCache, bypass_reason, cache_key
from switchyard.clock import Clock
from switchyard.config_io import config_version
from switchyard.ledger import Ledger
from switchyard.models import (
    DOWNGRADED,
    FALLBACK_USED,
    MAX_MODEL_HINT,
    Attempt,
    BreakerState,
    CacheStatus,
    Catalog,
    DetailValue,
    Event,
    ModelSpec,
    Outcome,
    Overage,
    Request,
    RouteDecision,
    RouteRule,
    RoutingPolicy,
    Status,
    TeamConfig,
    Trace,
    encodable,
)
from switchyard.money import cost_micro
from switchyard.providers.base import Provider
from switchyard.routing import route, worst_case

# no_retry reasons, checked in this order (PRD 5.3)
MAX_ATTEMPTS = "max_attempts"
PER_REQUEST_RETRY_LIMIT = "per_request_retry_limit"
BREAKER_OPEN = "breaker_open"
RETRY_BUDGET_EXHAUSTED = "retry_budget_exhausted"


@dataclass
class _Run:
    request_id: str
    team: str
    app: str
    use_case: str
    task_class: str
    data_tags: tuple[str, ...]
    arrived_ms: int
    events: list[Event] = field(default_factory=list)
    attempts: list[Attempt] = field(default_factory=list)
    flags: set[str] = field(default_factory=set)
    route: RouteDecision | None = None
    cache: CacheStatus = CacheStatus.NOT_CHECKED
    cache_key: str = ""
    avoided_micro: int = 0
    model_hint: str = ""


def _text(value: object) -> str:
    """A raw field copied onto a ``bad_request`` trace: a string that can be written as UTF-8, else ``""``."""
    return value if isinstance(value, str) and encodable(value) else ""


def _hint(value: object) -> str:
    text = _text(value)
    return text if len(text) <= MAX_MODEL_HINT else ""


@dataclass(frozen=True)
class Served:
    """What one request produced: its trace, and on ``ok`` the answer text and the model that gave it.

    On a cache hit ``text`` and ``model`` are the stored ones. On any other status both are ``""``.
    """

    trace: Trace
    text: str
    model: str


class Engine:
    def __init__(
        self,
        policy: RoutingPolicy,
        catalog: Catalog,
        teams: Mapping[str, TeamConfig],
        providers: Mapping[str, Provider],
        clock: Clock,
        ledger: Ledger,
        health: Health,
        cache: ExactCache,
        *,
        on_trace: Callable[[Trace], None] | None = None,
        keep_traces: bool = True,
    ) -> None:
        """``on_trace`` is called under the trace lock right after each trace is kept (the Phase 2 file).
        ``keep_traces=False`` skips the in-memory list (a long-running server)."""
        missing = sorted(set(catalog.providers()) - set(providers))
        if missing:
            raise ValueError(f"no provider adapter for: {', '.join(missing)}")
        self.policy = policy
        self.catalog = catalog
        self.teams = dict(teams)
        self.providers = dict(providers)
        self.clock = clock
        self.ledger = ledger
        self.health = health
        self.cache = cache
        self.config_version = config_version(policy, catalog)
        self.traces: list[Trace] = []
        self._seen: set[str] = set()
        self._lock = threading.Lock()  # the seen ids and the trace list
        self._on_trace = on_trace
        self._keep_traces = keep_traces

    # --- public --------------------------------------------------------------------------------------------

    def handle_raw(
        self, raw: Mapping[str, Any], *, arrival_ms: int | None = None, fake_output_tokens: int | None = None
    ) -> Trace:
        """Validate a raw request first. A malformed one ends ``bad_request`` with no attempts."""
        return self.serve_raw(raw, arrival_ms=arrival_ms, fake_output_tokens=fake_output_tokens).trace

    def handle(
        self, request: Request, *, arrival_ms: int | None = None, fake_output_tokens: int | None = None
    ) -> Trace:
        return self.serve(request, arrival_ms=arrival_ms, fake_output_tokens=fake_output_tokens).trace

    def serve_raw(
        self, raw: Mapping[str, Any], *, arrival_ms: int | None = None, fake_output_tokens: int | None = None
    ) -> Served:
        """``handle_raw`` that also returns the answer text and the serving model (Phase 2)."""
        try:
            request = Request.model_validate(raw)
        except ValidationError:
            self._arrive(arrival_ms)
            return self._reject(raw)
        return self.serve(request, arrival_ms=arrival_ms, fake_output_tokens=fake_output_tokens)

    def reject(self, raw: Mapping[str, Any]) -> Served:
        """End a request the HTTP mapper could not build as ``bad_request``: one trace, no attempts.

        Text fields are copied from ``raw`` when they are strings, else left ``""`` (D-041). The request id
        is not marked as seen, as for any request that fails validation.
        """
        return self._reject(raw)

    def _reject(self, raw: Mapping[str, Any]) -> Served:
        run = _Run(
            request_id=_text(raw.get("request_id")),
            team=_text(raw.get("team")),
            app=_text(raw.get("app")),
            use_case=_text(raw.get("use_case")),
            task_class=_text(raw.get("task_class")),
            data_tags=(),
            arrived_ms=self.clock.now_ms(),
            model_hint=_hint(raw.get("model_hint")),
        )
        return self._served(run, Status.BAD_REQUEST)

    def serve(
        self, request: Request, *, arrival_ms: int | None = None, fake_output_tokens: int | None = None
    ) -> Served:
        """``handle`` that also returns the answer text and the serving model (Phase 2)."""
        self._arrive(arrival_ms)
        run = _Run(
            request_id=request.request_id,
            team=request.team,
            app=request.app,
            use_case=request.use_case,
            task_class=request.task_class,
            data_tags=request.data_tags,
            arrived_ms=self.clock.now_ms(),
            model_hint=request.model_hint,
        )
        # 0. validation
        unknown_tags = set(request.data_tags) - set(self.catalog.known_tags)
        with self._lock:
            duplicate = request.request_id in self._seen
            self._seen.add(request.request_id)
        if duplicate or unknown_tags:
            return self._served(run, Status.BAD_REQUEST)
        # 1. team lookup
        team = self.teams.get(request.team)
        if team is None:
            return self._served(run, Status.UNKNOWN_TEAM)
        # 2. route
        decision = route(request, self.policy, self.catalog)
        run.route = decision
        if not decision.chain:
            return self._served(run, Status.NO_ROUTE)
        rule = next(r for r in self.policy.rules if r.id == decision.rule_id)
        # 3. cache
        key = cache_key(
            request, rule.id, decision.max_latency_ms, decision.max_cost_micro, self.config_version
        )
        bypass = bypass_reason(request, team.cache)
        if bypass is not None:
            run.cache = bypass
        else:
            run.cache_key = key
            hit = self.cache.get(request.team, key, self.clock.now_ms(), team.cache.ttl_ms)
            if hit is not None:
                run.cache = CacheStatus.HIT
                run.avoided_micro = hit.cost_micro
                return self._served(run, Status.OK, hit.text, hit.model)
            run.cache = CacheStatus.MISS
        # 4. attempt loop
        status, served, text = self._attempt_loop(run, request, rule, team, decision, fake_output_tokens, key)
        # 5. cache store
        if (
            status is Status.OK
            and served is not None
            and run.cache is CacheStatus.MISS
            and DOWNGRADED not in run.flags
            and served.tier is rule.tiers[0]
        ):
            last = run.attempts[-1]
            self.cache.put(
                request.team,
                key,
                CacheEntry(
                    stored_at=last.finished_ms, model=served.id, cost_micro=last.cost_micro, text=text
                ),
                request,
                team.cache,
            )
        # 6. trace
        if status is Status.OK and served is not None:
            return self._served(run, status, text, served.id)
        return self._served(run, status)

    # --- internals -----------------------------------------------------------------------------------------

    def _arrive(self, arrival_ms: int | None) -> None:
        """A request starts at ``max(clock, arrival)``."""
        if arrival_ms is not None:
            now = self.clock.now_ms()
            if arrival_ms > now:
                self.clock.advance(arrival_ms - now)

    def _event(self, run: _Run, code: str, subject: str = "", **detail: DetailValue) -> None:
        run.events.append(Event(code=code, at_ms=self.clock.now_ms(), subject=subject, detail=detail))

    def _breaker_event(self, run: _Run, change: str | None, provider: str) -> None:
        if change is not None:
            self._event(run, change, provider)

    def _no_retry_reason(
        self, run: _Run, provider: str, retries_on: Mapping[str, int], breaker: CircuitBreaker, now: int
    ) -> str | None:
        settings = self.policy.engine
        if len(run.attempts) >= settings.max_attempts:
            return MAX_ATTEMPTS
        if retries_on.get(provider, 0) >= settings.max_retries_per_provider:
            return PER_REQUEST_RETRY_LIMIT
        if breaker.state is not BreakerState.CLOSED:
            return BREAKER_OPEN
        # The retry budget is checked last, by an atomic take in the attempt loop (Phase 2, X15).
        return None

    def _attempt_loop(
        self,
        run: _Run,
        request: Request,
        rule: RouteRule,
        team: TeamConfig,
        decision: RouteDecision,
        fake_output_tokens: int | None,
        key: str,
    ) -> tuple[Status, ModelSpec | None, str]:
        settings = self.policy.engine
        budget = team.budget
        chain = [self.catalog.model(m) for m in decision.chain]
        index = 0
        is_retry = False
        retries_on: dict[str, int] = {}
        first_seen: set[str] = set()
        touched: set[str] = set()  # models attempted or skipped by their breaker
        in_downgrade = False
        downgrade_attempted = False
        granted: tuple[str, int] | None = None  # (provider, start_ts) of a retry granted but not yet started

        def give_back() -> None:
            nonlocal granted
            if granted is not None:
                self.health.retry_budget(granted[0]).give_back(granted[1])
                granted = None

        while index < len(chain):
            if len(run.attempts) >= settings.max_attempts:
                give_back()
                return Status.FAILED_EXHAUSTED, None, ""
            model = chain[index]
            provider = model.provider
            breaker = self.health.breaker(provider)
            now = self.clock.now_ms()
            allow = breaker.allow(now)
            if allow.change == PROBE:
                self._event(run, PROBE, provider)
            if not allow.allowed:
                give_back()
                self._event(run, "breaker_open_skip", model.id, provider=provider)
                touched.add(model.id)
                index += 1
                is_retry = False
                continue
            attempt_no = len(run.attempts) + 1
            reserved = self.ledger.reserve(
                request.team, request.request_id, attempt_no, worst_case(request, model), now, budget
            )
            if not reserved.accepted or reserved.entry is None:
                give_back()
                breaker.cancel(is_probe=allow.is_probe)
                self._event(
                    run,
                    "budget_refused",
                    model.id,
                    amount_micro=reserved.amount,
                    spent_micro=reserved.before.spent,
                    held_micro=reserved.before.held,
                    ceiling_micro=reserved.ceiling,
                )
                if in_downgrade:
                    index += 1
                    is_retry = False
                    continue
                if budget.overage is Overage.DOWNGRADE:
                    in_downgrade = True
                    attempted = {a.model for a in run.attempts}
                    lower = downgrade_chain(request, rule, self.catalog, model.tier, attempted)
                    self._event(run, "downgrade_chain", rule.id, models=[m.id for m in lower])
                    chain = chain[: index + 1] + lower
                    index += 1
                    is_retry = False
                    continue
                return Status.DENIED_BUDGET, None, ""
            run.flags.update(reserved.flags)
            if in_downgrade:
                downgrade_attempted = True
            retry_budget = self.health.retry_budget(provider)
            if provider not in first_seen:
                first_seen.add(provider)
                retry_budget.note_first_attempt(now)
            elif is_retry:
                # Recorded when it was granted (RetryBudget.take); the retry has now started.
                granted = None
                retries_on[provider] = retries_on.get(provider, 0) + 1
            try:
                result = self.providers[provider].call(
                    model,
                    request,
                    now,
                    decision.max_latency_ms,
                    fake_output_tokens,
                    key.removeprefix("sha256:")[:12],
                )
            except Exception:
                # A broken adapter (e.g. an invalid fake script) is a programming error, not an outcome.
                # Close the hold and give the breaker permit back so nothing leaks, then re-raise.
                self.ledger.release(
                    request.request_id, attempt_no, now, memo="provider adapter raised; no call was made"
                )
                breaker.cancel(is_probe=allow.is_probe)
                raise
            # Finish at start plus latency: with one request at a time this is ``advance(latency)``.
            self.clock.advance_to(now + result.latency_ms)
            finished = self.clock.now_ms()
            cost = cost_micro(
                result.input_tokens,
                result.output_tokens,
                model.input_price_micro_per_1m,
                model.output_price_micro_per_1m,
            )
            settle = self.ledger.settle(request.request_id, attempt_no, cost, finished)
            run.attempts.append(
                Attempt(
                    attempt=attempt_no,
                    provider=provider,
                    model=model.id,
                    started_ms=now,
                    finished_ms=finished,
                    outcome=result.outcome,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    reserved_micro=reserved.amount,
                    cost_micro=cost,
                    period=reserved.entry.period,
                    reserve_seq=reserved.entry.seq,
                    settle_seq=settle.seq,
                )
            )
            if result.outcome is Outcome.OK:
                self._breaker_event(
                    run, breaker.record(Outcome.OK, finished, is_probe=allow.is_probe), provider
                )
                if any(m != model.id for m in touched):
                    run.flags.add(FALLBACK_USED)
                if in_downgrade:
                    run.flags.add(DOWNGRADED)
                return Status.OK, model, result.text
            touched.add(model.id)
            if result.outcome is Outcome.BAD_REQUEST:
                breaker.cancel(is_probe=allow.is_probe)
                return Status.BAD_REQUEST, None, ""
            self._breaker_event(
                run, breaker.record(result.outcome, finished, is_probe=allow.is_probe), provider
            )
            reason = self._no_retry_reason(run, provider, retries_on, breaker, finished)
            start_ts = finished + settings.backoff_ms
            if reason is None and not retry_budget.take(finished, start_ts):
                reason = RETRY_BUDGET_EXHAUSTED
            if reason is None:
                granted = (provider, start_ts)
                self._event(run, "retry", model.id)
                self.clock.advance_to(start_ts)
                is_retry = True
                continue
            self._event(run, "no_retry", model.id, reason=reason)
            if reason == MAX_ATTEMPTS:
                return Status.FAILED_EXHAUSTED, None, ""
            index += 1
            is_retry = False
        if in_downgrade and not downgrade_attempted:
            return Status.DENIED_BUDGET, None, ""
        return Status.FAILED_EXHAUSTED, None, ""

    def _served(self, run: _Run, status: Status, text: str = "", model: str = "") -> Served:
        return Served(trace=self._finish(run, status), text=text, model=model)

    def _finish(self, run: _Run, status: Status) -> Trace:
        trace = Trace(
            request_id=run.request_id,
            team=run.team,
            app=run.app,
            use_case=run.use_case,
            task_class=run.task_class,
            data_tags=run.data_tags,
            arrived_ms=run.arrived_ms,
            finished_ms=self.clock.now_ms(),
            config_version=self.config_version,
            route=run.route,
            cache_key=run.cache_key,
            cache=run.cache,
            avoided_micro=run.avoided_micro,
            events=tuple(run.events),
            attempts=tuple(run.attempts),
            status=status,
            flags=tuple(sorted(run.flags)),
            cost_micro=sum(a.cost_micro for a in run.attempts),
            model_hint=run.model_hint,
        )
        with self._lock:
            if self._keep_traces:
                self.traces.append(trace)
            if self._on_trace is not None:
                self._on_trace(trace)
        return trace
