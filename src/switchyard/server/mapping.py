"""HTTP request -> raw engine request, and engine result -> HTTP response (PHASE-2-PLAN.md section 5). Pure.

Imports no HTTP library. Never creates a float and never raises on any input: a request it cannot map becomes
a ``problem`` string, and the engine still writes a ``bad_request`` trace for it (PRD AC-E1). A problem string
names a field or a rule; it never repeats a header value or message content.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from switchyard.engine import Served
from switchyard.models import MAX_MODEL_HINT, Status, Trace, encodable
from switchyard.money import format_usd
from switchyard.server.tokenizer import TOKENIZER_ID, fake_token_count

BODY_CAP = 1_048_576

H_TEAM = "x-switchyard-team"
H_APP = "x-switchyard-app"
H_USE_CASE = "x-switchyard-use-case"
H_TASK_CLASS = "x-switchyard-task-class"
H_DATA_TAGS = "x-switchyard-data-tags"
H_REQUEST_ID = "x-switchyard-request-id"
H_MAX_LATENCY = "x-switchyard-max-latency-ms"
H_MAX_COST = "x-switchyard-max-cost-micro"
H_FAKE_INPUT = "x-switchyard-fake-input-tokens"
H_FAKE_OUTPUT = "x-switchyard-fake-output-tokens"
H_CONTENT_LENGTH = "content-length"

REQUIRED_HEADERS = ((H_TEAM, "team"), (H_APP, "app"), (H_USE_CASE, "use_case"), (H_TASK_CLASS, "task_class"))
LIMIT_HEADERS = ((H_MAX_LATENCY, "max_latency_ms"), (H_MAX_COST, "max_cost_micro"))
FAKE_HEADERS = (H_FAKE_INPUT, H_FAKE_OUTPUT)
# A header that holds one value. A comma means it was sent twice: a WSGI server joins repeats with ",".
SINGLE_VALUE_HEADERS = (
    H_TEAM,
    H_APP,
    H_USE_CASE,
    H_TASK_CLASS,
    H_REQUEST_ID,
    H_MAX_LATENCY,
    H_MAX_COST,
    H_FAKE_INPUT,
    H_FAKE_OUTPUT,
)
ASSIGNED_ID_PREFIX = "sw-"

DIGITS_RE = re.compile(r"[0-9]{1,18}")
_PRINTABLE_ASCII_RE = re.compile(r"[\x20-\x7e]*")
_FRACTION_RE = re.compile(r"(-?)(0|[1-9][0-9]*)\.([0-9]+)")
_MESSAGE_KEYS = frozenset({"role", "content"})

HTTP_STATUS: dict[Status, int] = {
    Status.OK: 200,
    Status.BAD_REQUEST: 400,
    Status.UNKNOWN_TEAM: 403,
    Status.NO_ROUTE: 422,
    Status.DENIED_BUDGET: 429,
    Status.FAILED_EXHAUSTED: 503,
}

ERROR_MESSAGES: dict[Status, str] = {
    Status.UNKNOWN_TEAM: "the team has no config",
    Status.NO_ROUTE: "no model fits the routing rule for this request",
    Status.DENIED_BUDGET: "the team budget refused this request",
    Status.FAILED_EXHAUSTED: "every allowed attempt failed",
}
BAD_REQUEST_FROM_FAKE = "a fake provider answered bad_request"
BAD_REQUEST_FROM_ENGINE = "the request failed validation, repeats a request_id, or names an unknown data tag"


class NumberText(str):
    """The literal text of a JSON number with a fraction or an exponent. Kept as text so no float is made."""

    __slots__ = ()


class _BodyError(ValueError):
    pass


def _reject_constant(name: str) -> object:
    raise _BodyError(f"{name} is not allowed")


def _pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _BodyError("duplicate key")
        result[key] = value
    return result


def parse_body(body: bytes) -> object:
    """Parse UTF-8 JSON with no floats: numbers with a fraction or exponent become :class:`NumberText`.

    ``NaN``, ``Infinity`` and duplicate keys raise ``ValueError``. So do bad UTF-8 and bad JSON. Nesting deep
    enough to exhaust the parser raises ``RecursionError``, and an integer literal too long to convert raises
    ``ValueError``; :func:`map_request` catches all of them.
    """
    text = body.decode("utf-8")
    return json.loads(
        text, parse_float=NumberText, parse_constant=_reject_constant, object_pairs_hook=_pairs_hook
    )


def temperature_text(value: object) -> str | None:
    """A JSON temperature as the engine's decimal string, or ``None`` if it is not allowed (section 5.3)."""
    if type(value) is int:
        return str(value)  # -0 is already 0
    if not isinstance(value, NumberText):
        return None  # a plain string, a boolean, null, a list or an object
    match = _FRACTION_RE.fullmatch(value)
    if match is None:
        return None  # an exponent form
    sign, whole, fraction = match.groups()
    fraction = fraction.rstrip("0")
    text = f"{whole}.{fraction}" if fraction else whole
    if text == "0":
        return "0"
    return f"{sign}{text}"


@dataclass(frozen=True)
class Mapped:
    """``raw`` is the mapping for ``Engine.serve_raw`` (or ``Engine.reject`` when ``problem`` is set)."""

    raw: dict[str, Any]
    fake_output_tokens: int | None
    problem: str | None


def _header_map(headers: Iterable[tuple[str, str]]) -> tuple[dict[str, str], set[str]]:
    values: dict[str, str] = {}
    repeated: set[str] = set()
    for name, value in headers:
        key = name.lower()
        if key in values:
            repeated.add(key)
        values[key] = value
    return values, repeated


class _Problems:
    def __init__(self) -> None:
        self.first: str | None = None

    def add(self, message: str) -> None:
        if self.first is None:
            self.first = message


def _bad_header_text(value: str) -> bool:
    return _PRINTABLE_ASCII_RE.fullmatch(value) is None


def _is_plain_str(value: object) -> bool:
    return type(value) is str


def map_request(
    headers: Iterable[tuple[str, str]],
    body: bytes | None,
    *,
    fake_controls: bool,
    assign_id: Callable[[], str],
    body_problem: str | None = None,
) -> Mapped:
    """Map one chat request. ``body`` is ``None`` when the caller refused to read it (``body_problem``)."""
    values, repeated = _header_map(headers)
    problems = _Problems()
    raw: dict[str, Any] = {}

    # Header names of ours that are malformed in a way that makes the value unusable.
    unusable: set[str] = set()
    for key in sorted(values):
        if not key.startswith("x-switchyard-"):
            continue
        value = values[key]
        if key in repeated:
            problems.add(f"header {key} was sent more than once")
            unusable.add(key)
        elif _bad_header_text(value):
            problems.add(f"header {key} is not printable ASCII")
            unusable.add(key)
        elif key in SINGLE_VALUE_HEADERS and "," in value:
            problems.add(f"header {key} holds a comma (was it sent more than once?)")
            unusable.add(key)

    # Request id: the client's, or one assigned from the counter.
    if H_REQUEST_ID in values:
        request_id = values[H_REQUEST_ID].strip()
        if H_REQUEST_ID in unusable:
            pass
        elif not request_id:
            problems.add(f"header {H_REQUEST_ID} is empty")
        elif request_id.startswith(ASSIGNED_ID_PREFIX):
            problems.add(
                f"header {H_REQUEST_ID} may not start with {ASSIGNED_ID_PREFIX} (kept for assigned ids)"
            )
        else:
            raw["request_id"] = request_id
    else:
        raw["request_id"] = assign_id()

    for header, name in REQUIRED_HEADERS:
        if header not in values:
            problems.add(f"header {header} is required")
            continue
        if header in unusable:
            continue
        text = values[header].strip()
        if not text:
            problems.add(f"header {header} is empty")
            continue
        raw[name] = text

    tags: list[str] = []
    if H_DATA_TAGS in values and H_DATA_TAGS not in unusable:
        text = values[H_DATA_TAGS].strip()
        if text:
            tags = [part.strip() for part in text.split(",")]
            if any(not tag for tag in tags):
                problems.add(f"header {H_DATA_TAGS} has an empty element")
                tags = []
    raw["data_tags"] = tags

    for header, name in LIMIT_HEADERS:
        if header in values and header not in unusable:
            text = values[header].strip()
            if DIGITS_RE.fullmatch(text) is None:
                problems.add(f"header {header} must be 1 to 18 digits")
            else:
                raw[name] = int(text)

    fake_input: int | None = None
    fake_output: int | None = None
    for header in FAKE_HEADERS:
        if header not in values or header in unusable:
            continue
        if not fake_controls:
            problems.add(f"header {header} is refused: fake controls are off")
            continue
        text = values[header].strip()
        if DIGITS_RE.fullmatch(text) is None:
            problems.add(f"header {header} must be 1 to 18 digits")
        elif header == H_FAKE_INPUT:
            fake_input = int(text)
        else:
            fake_output = int(text)

    # Body.
    if body_problem is not None:
        problems.add(body_problem)
    elif body is None:
        problems.add("the body was not read")
    else:
        _map_body(body, raw, problems, fake_input)

    return Mapped(raw=raw, fake_output_tokens=fake_output, problem=problems.first)


def _map_body(body: bytes, raw: dict[str, Any], problems: _Problems, fake_input: int | None) -> None:
    try:
        parsed = parse_body(body)
    except RecursionError:
        problems.add("the body is nested too deeply")
        return
    except UnicodeDecodeError:
        problems.add("the body is not valid UTF-8")
        return
    except ValueError:
        problems.add(
            "the body is not valid JSON (or has a duplicate key, NaN, Infinity or an oversized integer)"
        )
        return
    if not isinstance(parsed, dict):
        problems.add("the body must be a JSON object")
        return

    if "stream" in parsed and parsed["stream"] is not False:
        problems.add("stream is not supported (send false or leave it out)")
    if "n" in parsed and not (type(parsed["n"]) is int and parsed["n"] == 1):
        problems.add("n other than 1 is not supported")
    for key in ("tools", "functions"):
        if key in parsed:
            problems.add(f"{key} is not supported")

    messages = parsed.get("messages")
    mapped_messages: list[dict[str, str]] = []
    if not isinstance(messages, list) or not messages:
        problems.add("messages must be a non-empty list")
    else:
        for message in messages:
            if not isinstance(message, dict) or set(message) != _MESSAGE_KEYS:
                problems.add("each message must be an object with exactly role and content")
                break
            role, content = message["role"], message["content"]
            if not _is_plain_str(role) or not role or not _is_plain_str(content):
                problems.add("message role must be a non-empty string and content a string")
                break
            if not encodable(role) or not encodable(content):
                problems.add("message text must be encodable as UTF-8")
                break
            mapped_messages.append({"role": role, "content": content})
        else:
            raw["messages"] = mapped_messages
            raw["input_tokens"] = fake_input if fake_input is not None else fake_token_count(mapped_messages)

    if "max_tokens" not in parsed:
        problems.add("max_tokens is required")
    else:
        max_tokens = parsed["max_tokens"]
        if type(max_tokens) is not int or max_tokens < 1:
            problems.add("max_tokens must be a whole number of at least 1")
        else:
            raw["max_output_tokens"] = max_tokens

    if "temperature" in parsed:
        temperature = temperature_text(parsed["temperature"])
        if temperature is None:
            problems.add("temperature must be a JSON number with no exponent")
        else:
            raw["temperature"] = temperature
    else:
        raw["temperature"] = "0"

    if "model" in parsed:
        model = parsed["model"]
        if not _is_plain_str(model) or len(model) > MAX_MODEL_HINT or not encodable(model):
            problems.add(f"model must be a string of at most {MAX_MODEL_HINT} characters")
        else:
            raw["model_hint"] = model


# --- response ----------------------------------------------------------------------------------------------


def http_status(status: Status) -> int:
    return HTTP_STATUS[status]


def _block(trace: Trace) -> dict[str, Any]:
    return {
        "request_id": trace.request_id,
        "status": trace.status.value,
        "rule_id": trace.route.rule_id if trace.route is not None else "",
        "chain": list(trace.route.chain) if trace.route is not None else [],
        "cache": trace.cache.value,
        "flags": list(trace.flags),
        "attempts": len(trace.attempts),
        "cost_micro": trace.cost_micro,
        "avoided_micro": trace.avoided_micro,
        "model_hint": trace.model_hint,
        "config_version": trace.config_version,
        "tokenizer": TOKENIZER_ID,
        "fakes_only": True,
        "illustrative": True,
    }


def _error_message(trace: Trace, problem: str | None) -> str:
    if problem is not None:
        return problem
    if trace.status is Status.BAD_REQUEST:
        if trace.attempts:
            return BAD_REQUEST_FROM_FAKE
        return BAD_REQUEST_FROM_ENGINE
    return ERROR_MESSAGES[trace.status]


def response_body(served: Served, problem: str | None) -> dict[str, Any]:
    """The JSON body for one served request (section 5.4). Money fields are ints or six-decimal strings."""
    trace = served.trace
    common: dict[str, Any] = {
        "latency_ms": trace.finished_ms - trace.arrived_ms,
        "cost_usd": format_usd(trace.cost_micro),
        "switchyard": _block(trace),
    }
    if trace.status is Status.OK:
        prompt = sum(a.input_tokens for a in trace.attempts)
        completion = sum(a.output_tokens for a in trace.attempts)
        return {
            "id": trace.request_id,
            "object": "chat.completion",
            "created": trace.finished_ms // 1000,
            "model": served.model,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": served.text},
                }
            ],
            "usage": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": prompt + completion,
            },
            **common,
        }
    body: dict[str, Any] = {
        "error": {
            "type": "switchyard_error",
            "code": trace.status.value,
            "message": _error_message(trace, problem),
        },
        **common,
    }
    if trace.status is Status.DENIED_BUDGET:
        refused = [e for e in trace.events if e.code == "budget_refused"]
        if refused:
            detail = refused[-1].detail
            body["switchyard"]["budget"] = {
                name: detail[name] for name in ("amount_micro", "spent_micro", "held_micro", "ceiling_micro")
            }
    return body


def plain_error(code: str, message: str) -> dict[str, Any]:
    """A body for an answer that is not a chat outcome (404, 405, 500). No trace goes with it."""
    return {"error": {"type": "switchyard_error", "code": code, "message": message}}


HEALTH_BODY: Mapping[str, object] = {"status": "ok", "fakes_only": True, "illustrative": True}
