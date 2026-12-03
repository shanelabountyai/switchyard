"""The WSGI app: statuses and bodies (X7), one trace per chat request (X8), the normalized-twin hit (X18)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from werkzeug.test import Client, EnvironBuilder, run_wsgi_app

from switchyard.models import Status
from switchyard.server.app import CHAT_PATH, create_app
from switchyard.server.mapping import (
    BAD_REQUEST_FROM_FAKE,
    BODY_CAP,
    H_APP,
    H_DATA_TAGS,
    H_FAKE_INPUT,
    H_FAKE_OUTPUT,
    H_MAX_COST,
    H_MAX_LATENCY,
    H_REQUEST_ID,
    H_TASK_CLASS,
    H_TEAM,
    H_USE_CASE,
    HTTP_STATUS,
)
from switchyard.server.tokenizer import TOKENIZER_ID
from tests.helpers import team, window
from tests.http.common import (
    assert_projection,
    body_of,
    client,
    gateway,
    post,
    triage,
)

MARKER = "MARKER-not-in-any-error-91c2"


def _request(
    team_name: str,
    app: str,
    use_case: str,
    task_class: str,
    request_id: str,
    *,
    fake_input: int,
    max_tokens: int,
    fake_output: int | None = None,
    tags: str | None = None,
    extra: tuple[tuple[str, str], ...] = (),
    content: str = "Illustrative text",
) -> tuple[list[tuple[str, str]], bytes]:
    headers = [
        (H_TEAM, team_name),
        (H_APP, app),
        (H_USE_CASE, use_case),
        (H_TASK_CLASS, task_class),
        (H_REQUEST_ID, request_id),
        (H_FAKE_INPUT, str(fake_input)),
    ]
    if fake_output is not None:
        headers.append((H_FAKE_OUTPUT, str(fake_output)))
    if tags is not None:
        headers.append((H_DATA_TAGS, tags))
    headers.extend(extra)
    body = {"messages": [{"role": "user", "content": content}], "max_tokens": max_tokens}
    return headers, json.dumps(body).encode()


# --- the response rules of section 5.4 on worked examples ---------------------------------------------------


def test_we01_ok_completion_object() -> None:
    gw, _ = gateway()
    response = post(client(gw), triage("we01"))
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("application/json")
    assert response.headers["X-Switchyard-Request-Id"] == "we01"
    body = body_of(response)
    trace = gw.engine.traces[-1]
    assert_projection(body, trace)
    assert set(body) == {
        "id",
        "object",
        "created",
        "model",
        "choices",
        "usage",
        "latency_ms",
        "cost_usd",
        "switchyard",
    }
    assert body["id"] == "we01" and body["object"] == "chat.completion"
    assert body["created"] == trace.finished_ms // 1000
    assert body["model"] == "alder-small"
    (choice,) = body["choices"]
    assert (choice["index"], choice["finish_reason"], choice["message"]["role"]) == (0, "stop", "assistant")
    prefix = "[fake alder-small] "
    content = choice["message"]["content"]
    assert content.startswith(prefix) and len(content) == len(prefix) + 12
    assert body["usage"] == {"prompt_tokens": 400, "completion_tokens": 12, "total_tokens": 412}
    assert (body["latency_ms"], body["cost_usd"]) == (400, "0.000090")
    block = body["switchyard"]
    assert (block["rule_id"], block["chain"], block["cache"]) == (
        "support-triage",
        ["alder-small", "birch-small"],
        "bypass_team_opt_out",
    )
    assert block["tokenizer"] == TOKENIZER_ID and block["model_hint"] == ""


def test_we25_cache_hit_returns_the_stored_answer_with_zero_usage() -> None:
    gw, clock = gateway(teams={"research": team(cache_on=True)})
    c = client(gw)
    first = post(
        c,
        _request(
            "research",
            "nb",
            "notes",
            "summarize",
            "r1",
            fake_input=1000,
            max_tokens=200,
            fake_output=150,
            content="Illustrative note text",
        ),
    )
    clock.advance(5_000)
    second = post(
        c,
        _request(
            "research",
            "nb",
            "notes",
            "summarize",
            "r2",
            fake_input=1000,
            max_tokens=200,
            fake_output=150,
            content="Illustrative note text  ",
        ),
    )
    one, two = body_of(first), body_of(second)
    assert second.status_code == 200
    assert two["switchyard"]["cache"] == "hit"
    assert two["usage"] == {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    assert two["model"] == one["model"] == "alder-small"
    assert two["choices"][0]["message"]["content"] == one["choices"][0]["message"]["content"]
    assert (two["switchyard"]["avoided_micro"], two["cost_usd"]) == (320, "0.000000")


def test_we15_denied_budget_is_429_with_the_budget_block() -> None:
    gw, _ = gateway(
        teams={"support": team(soft=8_000, hard=10_000)}, opening=[("support", 9_950, "illustrative opening")]
    )
    response = post(client(gw), triage("we15"))
    assert response.status_code == 429
    body = body_of(response)
    assert body["error"] == {
        "type": "switchyard_error",
        "code": "denied_budget",
        "message": "the team budget refused this request",
    }
    assert body["switchyard"]["budget"] == {
        "amount_micro": 120,
        "spent_micro": 9_950,
        "held_micro": 0,
        "ceiling_micro": 10_000,
    }
    assert body["cost_usd"] == "0.000000" and "choices" not in body


def test_we04_no_route_is_422() -> None:
    gw, _ = gateway()
    response = post(
        client(gw),
        _request(
            "legal",
            "clm",
            "contract-review",
            "reason",
            "we04",
            fake_input=20_000,
            max_tokens=2_000,
            tags="restricted",
            extra=((H_MAX_LATENCY, "2000"),),
        ),
    )
    assert response.status_code == 422
    body = body_of(response)
    assert body["error"]["code"] == "no_route"
    assert (body["switchyard"]["rule_id"], body["switchyard"]["chain"]) == ("legal-review", [])
    assert "budget" not in body["switchyard"]


def test_we13_bad_request_from_the_fake_is_400() -> None:
    gw, _ = gateway(scripts={"alder": [window(0, 100, "bad_request", latency_ms=30)]})
    response = post(
        client(gw),
        _request(
            "marketing",
            "site",
            "blurb",
            "summarize",
            "we13",
            fake_input=1_000,
            max_tokens=200,
            fake_output=150,
        ),
    )
    assert response.status_code == 400
    body = body_of(response)
    assert body["error"]["message"] == BAD_REQUEST_FROM_FAKE
    assert body["switchyard"]["attempts"] == 1


@pytest.mark.parametrize(
    ("status", "make"),
    [
        (Status.OK, lambda: (gateway(), triage("a"))),
        (Status.BAD_REQUEST, lambda: (gateway(), triage("a", extra_body={"stream": True}))),
        (Status.UNKNOWN_TEAM, lambda: (gateway(), triage("a", team_name="nobody"))),
        (
            Status.NO_ROUTE,
            lambda: (
                gateway(),
                _request(
                    "legal",
                    "clm",
                    "contract-review",
                    "reason",
                    "a",
                    fake_input=20_000,
                    max_tokens=2_000,
                    tags="restricted",
                    extra=((H_MAX_LATENCY, "2000"),),
                ),
            ),
        ),
        (Status.DENIED_BUDGET, lambda: (gateway(teams={"support": team(soft=0, hard=0)}), triage("a"))),
        (
            Status.FAILED_EXHAUSTED,
            lambda: (
                gateway(
                    scripts={
                        "alder": [window(0, 10**9, "server_error", latency_ms=10)],
                        "birch": [window(0, 10**9, "server_error", latency_ms=10)],
                    }
                ),
                triage("a"),
            ),
        ),
    ],
)
def test_each_status_maps_to_its_http_code(status: Status, make: Any) -> None:
    (gw, _), request = make()
    response = post(client(gw), request)
    trace = gw.engine.traces[-1]
    assert trace.status is status
    assert response.status_code == HTTP_STATUS[status]
    body = body_of(response)
    assert_projection(body, trace)
    if status is Status.OK:
        assert "error" not in body
    else:
        assert body["error"]["code"] == status.value and body["error"]["type"] == "switchyard_error"


def test_status_table() -> None:
    assert {s.value: c for s, c in HTTP_STATUS.items()} == {
        "ok": 200,
        "bad_request": 400,
        "unknown_team": 403,
        "no_route": 422,
        "denied_budget": 429,
        "failed_exhausted": 503,
    }


# --- not chat requests: no trace ----------------------------------------------------------------------------


def test_unknown_path_wrong_method_and_healthz_write_no_trace() -> None:
    gw, _ = gateway()
    c = client(gw)
    assert c.post("/v1/completions", data=b"{}").status_code == 404
    assert body_of(c.get("/nope"))["error"]["code"] == "not_found"
    wrong = c.get(CHAT_PATH)
    assert wrong.status_code == 405 and body_of(wrong)["error"]["code"] == "method_not_allowed"
    assert c.post("/healthz").status_code == 405
    health = c.get("/healthz")
    assert health.status_code == 200
    assert body_of(health) == {"status": "ok", "fakes_only": True, "illustrative": True}
    assert gw.engine.traces == []


# --- X8: one trace per chat request, never 500 --------------------------------------------------------------

_header_names = st.sampled_from(
    [
        H_TEAM,
        H_APP,
        H_USE_CASE,
        H_TASK_CLASS,
        H_DATA_TAGS,
        H_REQUEST_ID,
        H_MAX_LATENCY,
        H_MAX_COST,
        H_FAKE_INPUT,
        H_FAKE_OUTPUT,
        "Content-Type",
        "X-Other",
    ]
)
_header_values = st.text(alphabet=st.characters(min_codepoint=0x20, max_codepoint=0xFF), max_size=20)


@settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    body=st.binary(max_size=300)
    | st.builds(
        lambda d: json.dumps(d).encode(),
        st.dictionaries(st.text(max_size=8), st.integers() | st.text(max_size=8), max_size=4),
    ),
    headers=st.lists(st.tuples(_header_names, _header_values), max_size=8),
    controls=st.booleans(),
)
def test_any_body_gives_exactly_one_trace(
    body: bytes, headers: list[tuple[str, str]], controls: bool
) -> None:
    gw, _ = gateway(fake_controls=controls)
    response = Client(create_app(gw)).post(CHAT_PATH, headers=headers, data=body)
    assert len(gw.engine.traces) == 1
    assert response.status_code != 500
    assert response.status_code == HTTP_STATUS[gw.engine.traces[0].status]


_field = st.one_of(st.none(), st.integers(min_value=-(10**40), max_value=10**40), st.text(max_size=12))


@settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    team_name=st.sampled_from(["support", "marketing", "legal", "nobody"]),
    max_tokens=_field,
    temperature=st.sampled_from(["0", "0.7", "-1.5", "2", "1e2", '"0"', "null", "1000000000000000000000"]),
    fake_input=st.none() | st.integers(min_value=0, max_value=10**18 - 1),
    fake_output=st.none() | st.integers(min_value=0, max_value=10**18 - 1),
    limits=st.tuples(st.none() | st.integers(0, 10**18 - 1), st.none() | st.integers(0, 10**18 - 1)),
    tags=st.sampled_from([None, "", "pii", "pii,pii", "restricted", "secret", "pii, restricted"]),
    content=st.text(max_size=200),
    model=_field,
)
def test_near_valid_requests_give_exactly_one_trace(
    team_name: str,
    max_tokens: object,
    temperature: str,
    fake_input: int | None,
    fake_output: int | None,
    limits: tuple[int | None, int | None],
    tags: str | None,
    content: str,
    model: object,
) -> None:
    """X8 for requests that reach the engine: the four headers are present and the body is mostly valid."""
    extra: list[tuple[str, str]] = []
    if tags is not None:
        extra.append((H_DATA_TAGS, tags))
    for header, value in zip((H_MAX_LATENCY, H_MAX_COST), limits, strict=True):
        if value is not None:
            extra.append((header, str(value)))
    headers, _ = triage(
        "near", team_name=team_name, fake_input=fake_input, fake_output=fake_output, extra_headers=extra
    )
    body: dict[str, Any] = {"messages": [{"role": "user", "content": content}]}
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    if model is not None:
        body["model"] = model
    text = json.dumps(body)[:-1] + ', "temperature": ' + temperature + "}"
    gw, _ = gateway()
    response = post(client(gw), (headers, text.encode("utf-8", "surrogatepass")))
    assert len(gw.engine.traces) == 1
    assert response.status_code != 500
    assert response.status_code == HTTP_STATUS[gw.engine.traces[0].status]


def _environ_without_content_length(body: bytes) -> dict[str, Any]:
    headers, _ = triage("nolen")
    env = EnvironBuilder(path=CHAT_PATH, method="POST", headers=headers, data=body).get_environ()
    env.pop("CONTENT_LENGTH", None)
    env["wsgi.input"] = io.BytesIO(body)
    return env


def _call(gw: Any, env: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    app_iter, status, _ = run_wsgi_app(create_app(gw), env)
    data = b"".join(app_iter)
    return int(status.split()[0]), json.loads(data)


HOSTILE = {
    "lone surrogate": triage("h1", content="placeholder")[1].replace(b"placeholder", b"a\\ud800"),
    "deep nesting": b"[" * 100_000 + b"]" * 100_000,
    "5000-digit integer": b'{"messages": [{"role": "user", "content": "x"}], "max_tokens": '
    + b"7" * 5000
    + b"}",
}


@pytest.mark.parametrize("name", sorted(HOSTILE))
def test_hostile_bodies_give_one_trace_and_400(name: str) -> None:
    gw, _ = gateway()
    response = post(client(gw), (triage(f"id-{len(name)}")[0], HOSTILE[name]))
    assert response.status_code == 400
    assert len(gw.engine.traces) == 1 and gw.engine.traces[0].status is Status.BAD_REQUEST


def test_hostile_limit_header_gives_one_trace_and_400() -> None:
    gw, _ = gateway()
    response = post(client(gw), triage("big", extra_headers=[(H_MAX_COST, "9" * 5000)]))
    assert response.status_code == 400
    assert len(gw.engine.traces) == 1


def test_body_over_the_cap_gives_one_trace_and_400() -> None:
    gw, _ = gateway()
    headers, _ = triage("cap")
    response = post(client(gw), (headers, b" " * (BODY_CAP + 1)))
    assert response.status_code == 400
    assert "over the cap" in body_of(response)["error"]["message"]
    assert len(gw.engine.traces) == 1 and gw.engine.traces[0].request_id == "cap"


def test_missing_content_length_gives_one_trace_and_400() -> None:
    gw, _ = gateway()
    status, body = _call(gw, _environ_without_content_length(triage("x")[1]))
    assert status == 400
    assert "Content-Length" in body["error"]["message"]
    assert len(gw.engine.traces) == 1 and gw.engine.traces[0].request_id == "nolen"


def test_short_body_gives_one_trace_and_400() -> None:
    gw, _ = gateway()
    env = _environ_without_content_length(b'{"a": 1}')
    env["CONTENT_LENGTH"] = "500"
    status, _ = _call(gw, env)
    assert status == 400
    assert len(gw.engine.traces) == 1


def test_error_messages_never_repeat_message_content() -> None:
    gw, _ = gateway()
    c = client(gw)
    requests = [
        triage("m1", content=MARKER, extra_body={"tools": [MARKER]}),
        triage("m2", content=MARKER, extra_body={"messages": [{"role": MARKER, "content": 1}]}),
        triage("m3", content=MARKER, team_name="nobody"),
    ]
    for request in requests:
        response = post(c, request)
        assert response.status_code >= 400
        assert MARKER not in response.get_data(as_text=True)


def test_unusable_request_id_gives_no_response_header() -> None:
    gw, _ = gateway()
    response = post(client(gw), triage("sw-00000001"))
    assert response.status_code == 400
    assert "X-Switchyard-Request-Id" not in response.headers
    assert gw.engine.traces[0].request_id == ""


def test_assigned_ids_are_sequential() -> None:
    gw, _ = gateway()
    c = client(gw)
    ids = [post(c, triage(None)).headers["X-Switchyard-Request-Id"] for _ in range(3)]
    assert ids == ["sw-00000001", "sw-00000002", "sw-00000003"]


def test_fake_control_headers_refused_when_controls_are_off() -> None:
    gw, _ = gateway(fake_controls=False)
    response = post(client(gw), triage("a"))
    assert response.status_code == 400
    assert "fake controls are off" in body_of(response)["error"]["message"]
    ok = post(client(gw), triage("b", fake_input=None, fake_output=None))
    assert ok.status_code == 200


def test_model_hint_is_echoed_and_recorded() -> None:
    gw, _ = gateway()
    body = body_of(post(client(gw), triage("a", extra_body={"model": "alder-large"})))
    assert body["switchyard"]["model_hint"] == "alder-large"
    assert body["model"] == "alder-small"  # the policy picked the model
    assert gw.engine.traces[0].model_hint == "alder-large"


# --- X18: normalized twins over HTTP, no fake controls ------------------------------------------------------


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Line one\r\nline two", "Line one\nline two"),
        ("café note", "café note"),
        ("Illustrative note text", "  Illustrative note text  \n"),
    ],
)
def test_normalized_twin_is_a_cache_hit(first: str, second: str) -> None:
    gw, clock = gateway(teams={"support": team(cache_on=True)}, fake_controls=False)
    c = client(gw)
    one = post(c, triage("t1", content=first, fake_input=None, fake_output=None))
    clock.advance(1_000)
    two = post(c, triage("t2", content=second, fake_input=None, fake_output=None))
    assert one.status_code == two.status_code == 200
    assert body_of(one)["switchyard"]["cache"] == "miss"
    assert body_of(two)["switchyard"]["cache"] == "hit"


# --- the two faults of section 5.6 --------------------------------------------------------------------------


def test_adapter_that_raises_is_500_with_no_trace_and_no_leak() -> None:
    gw, _ = gateway(
        scripts={"alder": [window(0, 10**9, "server_error", latency_ms=10, billed_input_tokens=10_000)]}
    )
    response = post(client(gw), triage("boom"))
    assert response.status_code == 500
    assert body_of(response)["error"]["code"] == "internal_error"
    assert gw.engine.traces == []
    ledger = gw.engine.ledger
    assert [e.kind.value for e in ledger.entries()] == ["reserve", "release"]
    assert ledger.balance("support", "2026-11").held == 0
    assert gw.engine.health.breaker("alder").in_flight == 0


def test_failed_write_is_fail_stop(tmp_path: Path) -> None:
    gw, _ = gateway(data_dir=tmp_path)
    calls: list[str] = []
    gw.on_failed = lambda: calls.append("failed")
    c = client(gw)
    assert post(c, triage("a")).status_code == 200
    assert gw.trace_file is not None
    gw.trace_file.close()  # the next trace line cannot be written
    response = post(c, triage("b"))
    assert response.status_code == 500
    assert body_of(response)["error"]["code"] == "storage_failed"
    assert gw.failed and calls == ["failed"]
    later = post(c, triage("c"))
    assert later.status_code == 500 and body_of(later)["error"]["code"] == "storage_failed"
    assert c.get("/healthz").status_code == 500
    # The file is still a valid prefix of memory: memory is one line ahead.
    lines = tmp_path.joinpath("traces.jsonl").read_text().splitlines()
    assert len(lines) == 1 and len(gw.engine.traces) == 2
