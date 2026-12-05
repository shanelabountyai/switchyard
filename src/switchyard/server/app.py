"""The WSGI app (imports the HTTP library). Two paths: ``POST /v1/chat/completions`` and ``GET /healthz``.

No clock read, no environment read, no outbound call. The body is read as raw bytes and parsed by
``mapping.parse_body`` (never the library's own JSON parsing), so no float is made. Every chat request writes
exactly one trace, except in the two faults of PHASE-2-PLAN.md 5.6, which answer 500.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from werkzeug.exceptions import HTTPException
from werkzeug.wrappers import Request, Response

from switchyard.canonical import canonical_json
from switchyard.engine import Served
from switchyard.server.mapping import (
    BODY_CAP,
    DIGITS_RE,
    H_CONTENT_LENGTH,
    HEALTH_BODY,
    http_status,
    map_request,
    plain_error,
    response_body,
)
from switchyard.server.sinks import StorageError
from switchyard.server.wiring import Gateway

if TYPE_CHECKING:
    from _typeshed.wsgi import WSGIApplication

CHAT_PATH = "/v1/chat/completions"
HEALTH_PATH = "/healthz"
REQUEST_ID_HEADER = "X-Switchyard-Request-Id"


def _json(body: Any, status: int, headers: dict[str, str] | None = None) -> Response:
    return Response(canonical_json(body), status=status, headers=headers, content_type="application/json")


def _read_body(request: Request) -> tuple[bytes | None, str | None]:
    """The raw body, or the reason it was not read. Never reads more than the cap."""
    declared = request.headers.get(H_CONTENT_LENGTH)
    if declared is None or DIGITS_RE.fullmatch(declared.strip()) is None:
        return None, "Content-Length is missing or not a number"
    length = int(declared.strip())
    if length > BODY_CAP:
        return None, f"the body is over the cap of {BODY_CAP} bytes"
    try:
        body = request.stream.read(length)
    except (HTTPException, OSError):
        return None, "the body could not be read"
    if len(body) != length:
        return None, "the body is shorter than Content-Length"
    return body, None


def _chat(gateway: Gateway, request: Request) -> Response:
    body, body_problem = _read_body(request)
    mapped = map_request(
        list(request.headers.items()),
        body,
        fake_controls=gateway.fake_controls,
        assign_id=gateway.assign_id,
        body_problem=body_problem,
    )
    engine = gateway.engine
    served: Served
    try:
        if mapped.problem is not None:
            served = engine.reject(mapped.raw)
        else:
            served = engine.serve_raw(mapped.raw, fake_output_tokens=mapped.fake_output_tokens)
    except StorageError:
        gateway.mark_failed()
        return _json(plain_error("storage_failed", "a ledger or trace line could not be written"), 500)
    except Exception:
        # The one known cause is a fake adapter that raised (D-044): the engine closed the hold and returned
        # the breaker permit. Any other exception here is a gateway bug; either way no trace was written.
        return _json(plain_error("internal_error", "an internal error; no trace was written"), 500)
    trace = served.trace
    headers = {REQUEST_ID_HEADER: trace.request_id} if trace.request_id else None
    return _json(response_body(served, mapped.problem), http_status(trace.status), headers)


def handle(gateway: Gateway, request: Request) -> Response:
    if gateway.failed:
        return _json(plain_error("storage_failed", "the gateway stopped after a failed write"), 500)
    path = request.path
    if path == CHAT_PATH:
        if request.method != "POST":
            return _json(plain_error("method_not_allowed", "use POST"), 405, {"Allow": "POST"})
        return _chat(gateway, request)
    if path == HEALTH_PATH:
        if request.method != "GET":
            return _json(plain_error("method_not_allowed", "use GET"), 405, {"Allow": "GET"})
        return _json(dict(HEALTH_BODY), 200)
    return _json(plain_error("not_found", "unknown path"), 404)


def create_app(gateway: Gateway) -> WSGIApplication:
    @Request.application
    def app(request: Request) -> WSGIApplication:
        return handle(gateway, request)

    return app
