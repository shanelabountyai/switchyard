"""The request mapping (PHASE-2-PLAN.md 5.1, 5.3) and float-free body parsing (X11). Pure; no HTTP library."""

from __future__ import annotations

import json
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from switchyard.cases import SequentialCase, load_case
from switchyard.models import Request, encodable
from switchyard.server.mapping import (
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
    Mapped,
    NumberText,
    map_request,
    parse_body,
    temperature_text,
)
from tests.helpers import CASES
from tests.http.common import walk
from tests.http.replay import to_http

BASE_HEADERS = [
    (H_TEAM, "support"),
    (H_APP, "helpdesk"),
    (H_USE_CASE, "triage"),
    (H_TASK_CLASS, "classify"),
    (H_REQUEST_ID, "r1"),
]
BASE_BODY: dict[str, Any] = {"messages": [{"role": "user", "content": "Illustrative text"}], "max_tokens": 50}
MARKER = "SECRET-MARKER-7f3a"


def _ids() -> Any:
    counter = iter(range(1, 10_000))
    return lambda: f"sw-{next(counter):08d}"


def mapped(
    headers: list[tuple[str, str]] | None = None,
    body: bytes | dict[str, Any] | None = None,
    *,
    fake_controls: bool = False,
    drop: tuple[str, ...] = (),
    add: tuple[tuple[str, str], ...] = (),
) -> Mapped:
    hs = [h for h in (headers if headers is not None else BASE_HEADERS) if h[0] not in drop] + list(add)
    data = body if body is not None else BASE_BODY
    raw = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")
    return map_request(hs, raw, fake_controls=fake_controls, assign_id=_ids())


def body_with(**changes: Any) -> dict[str, Any]:
    out = dict(BASE_BODY)
    out.update(changes)
    return out


# --- the happy path -----------------------------------------------------------------------------------------


def test_valid_request_maps_to_engine_fields() -> None:
    result = mapped()
    assert result.problem is None
    assert result.raw == {
        "request_id": "r1",
        "team": "support",
        "app": "helpdesk",
        "use_case": "triage",
        "task_class": "classify",
        "data_tags": [],
        "messages": [{"role": "user", "content": "Illustrative text"}],
        "input_tokens": 5,  # 17 code points -> ceil(17 / 4)
        "max_output_tokens": 50,
        "temperature": "0",
    }
    Request.model_validate(result.raw)


# --- headers (5.1) ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("header", [H_TEAM, H_APP, H_USE_CASE, H_TASK_CLASS])
def test_required_header_missing_or_empty(header: str) -> None:
    assert "is required" in (mapped(drop=(header,)).problem or "")
    assert "is empty" in (mapped(drop=(header,), add=((header, "  "),)).problem or "")


def test_header_names_are_case_insensitive() -> None:
    upper = [(name.upper(), value) for name, value in BASE_HEADERS]
    assert mapped(upper).raw == mapped().raw


def test_data_tags() -> None:
    assert mapped(add=((H_DATA_TAGS, "pii, restricted"),)).raw["data_tags"] == ["pii", "restricted"]
    assert mapped(add=((H_DATA_TAGS, ""),)).raw["data_tags"] == []
    assert mapped(add=((H_DATA_TAGS, "pii,,x"),)).problem == f"header {H_DATA_TAGS} has an empty element"


def test_request_id_assigned_when_absent_from_a_counter() -> None:
    assign = _ids()
    hs = [h for h in BASE_HEADERS if h[0] != H_REQUEST_ID]
    one = map_request(hs, json.dumps(BASE_BODY).encode(), fake_controls=False, assign_id=assign)
    two = map_request(hs, json.dumps(BASE_BODY).encode(), fake_controls=False, assign_id=assign)
    assert (one.raw["request_id"], two.raw["request_id"]) == ("sw-00000001", "sw-00000002")
    assert one.problem is None


@pytest.mark.parametrize("value", ["sw-00000001", "sw-anything", "", "a,b", "café"])
def test_unusable_request_id_gives_a_problem_and_no_id(value: str) -> None:
    result = mapped(drop=(H_REQUEST_ID,), add=((H_REQUEST_ID, value),))
    assert result.problem is not None
    assert "request_id" not in result.raw


@pytest.mark.parametrize("header", [H_MAX_LATENCY, H_MAX_COST])
def test_limit_headers(header: str) -> None:
    name = "max_latency_ms" if header == H_MAX_LATENCY else "max_cost_micro"
    assert mapped(add=((header, "2000"),)).raw[name] == 2000
    assert mapped(add=((header, "9" * 18),)).raw[name] == int("9" * 18)
    for bad in ["", "-1", "1.5", "1e3", "9" * 19, "5" * 5000, " 12 3", "\N{ARABIC-INDIC DIGIT ONE}"]:
        result = mapped(add=((header, bad),))
        assert result.problem is not None, bad
        assert name not in result.raw


def test_repeated_header_is_a_problem() -> None:
    assert "more than once" in (mapped(add=((H_TEAM, "support"),)).problem or "")
    # A WSGI server joins a repeated header with a comma.
    joined = mapped(drop=(H_TEAM,), add=((H_TEAM, "support,support"),))
    assert "comma" in (joined.problem or "")
    assert "team" not in joined.raw


def test_non_printable_ascii_header_is_a_problem() -> None:
    for value in ["suppört", "tab\there", "nul\x00"]:
        result = mapped(drop=(H_TEAM,), add=((H_TEAM, value),))
        assert result.problem == f"header {H_TEAM} is not printable ASCII"
        assert "team" not in result.raw


def test_other_headers_are_ignored() -> None:
    assert mapped(add=(("User-Agent", "café/1.0"), ("Accept", "*/*"))).problem is None


def test_fake_controls() -> None:
    controls = ((H_FAKE_INPUT, "400"), (H_FAKE_OUTPUT, "12"))
    on = mapped(add=controls, fake_controls=True)
    assert on.problem is None
    assert (on.raw["input_tokens"], on.fake_output_tokens) == (400, 12)
    off = mapped(add=controls, fake_controls=False)
    assert "fake controls are off" in (off.problem or "")
    assert mapped(add=((H_FAKE_INPUT, "x"),), fake_controls=True).problem is not None


# --- body (5.1) ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        (body_with(stream=True), "stream"),
        (body_with(stream="yes"), "stream"),
        (body_with(n=2), "n other than 1"),
        (body_with(n=True), "n other than 1"),
        (body_with(tools=[]), "tools"),
        (body_with(functions=[]), "functions"),
        ({"max_tokens": 50}, "messages"),
        (body_with(messages=[]), "messages"),
        (body_with(messages="hi"), "messages"),
        (body_with(messages=[{"role": "user", "content": "x", "name": "n"}]), "exactly role and content"),
        (body_with(messages=[{"role": "user", "content": ["part"]}]), "content a string"),
        (body_with(messages=[{"role": "", "content": "x"}]), "role must be"),
        ({"messages": BASE_BODY["messages"]}, "max_tokens is required"),
        (body_with(max_tokens=0), "max_tokens"),
        (body_with(max_tokens=True), "max_tokens"),
        (body_with(max_tokens="50"), "max_tokens"),
        (body_with(model=1), "model"),
        (body_with(model="m" * 201), "model"),
    ],
)
def test_body_rules(body: dict[str, Any], fragment: str) -> None:
    assert fragment in (mapped(body=body).problem or "")


def test_stream_false_n_one_and_unknown_keys_are_fine() -> None:
    assert mapped(body=body_with(stream=False, n=1, user="u", top_p=1)).problem is None


@pytest.mark.parametrize(
    "text",
    [
        '{"messages": [{"role": "user", "content": 1.5}], "max_tokens": 50}',
        '{"messages": [{"role": "user", "content": "x"}], "max_tokens": 50.0}',
        '{"messages": [{"role": "user", "content": "x"}], "max_tokens": 50, "model": 1.5}',
        '{"messages": [{"role": "user", "content": "x"}], "max_tokens": 50, "temperature": "0.7"}',
    ],
)
def test_number_text_only_in_temperature(text: str) -> None:
    assert mapped(body=text.encode()).problem is not None


def test_model_is_a_hint() -> None:
    result = mapped(body=body_with(model="alder-large"))
    assert result.problem is None
    assert result.raw["model_hint"] == "alder-large"
    assert "model_hint" not in mapped().raw


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not json",
        b"[1, 2]",
        b'"a string"',
        b"\xff\xfe",
        b"\xef\xbb\xbf{}",
        b'{"a": 1, "a": 2}',
        b'{"messages": [], "max_tokens": NaN}',
        b'{"max_tokens": Infinity}',
        b"[" * 100_000 + b"]" * 100_000,
        b'{"max_tokens": ' + b"9" * 5000 + b"}",
        b'{"messages": [{"role": "user", "content": "a\\ud800"}], "max_tokens": 50}',
    ],
)
def test_unparseable_bodies_give_a_problem(body: bytes) -> None:
    result = mapped(body=body)
    assert result.problem is not None
    assert result.raw["team"] == "support"  # the fields it could read are kept for the trace


def test_body_problem_from_the_caller() -> None:
    result = map_request(BASE_HEADERS, None, fake_controls=False, assign_id=_ids(), body_problem="too big")
    assert result.problem == "too big"
    assert result.raw["request_id"] == "r1"


def test_header_problem_comes_before_body_problem() -> None:
    result = mapped(drop=(H_TEAM,), body=b"not json")
    assert result.problem == f"header {H_TEAM} is required"


def test_problem_never_repeats_message_content_or_header_values() -> None:
    cases = [
        mapped(body=body_with(messages=[{"role": "user", "content": MARKER, "x": 1}])),
        mapped(body=body_with(messages=[{"role": MARKER, "content": 1}])),
        mapped(drop=(H_TEAM,), add=((H_TEAM, MARKER + "é"),)),
        mapped(drop=(H_REQUEST_ID,), add=((H_REQUEST_ID, "sw-" + MARKER),)),
        mapped(add=((H_MAX_COST, MARKER),)),
        mapped(body=(MARKER + "{").encode()),
    ]
    for result in cases:
        assert result.problem is not None
        assert MARKER not in result.problem


# --- temperature (5.3) --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("0", "0"),
        ("1", "1"),
        ("-0", "0"),
        ("0.0", "0"),
        ("-0.0", "0"),
        ("0.70", "0.7"),
        ("0.7", "0.7"),
        ("1.000", "1"),
        ("-0.50", "-0.5"),
        ("2", "2"),
    ],
)
def test_temperature_literal_to_decimal_string(literal: str, expected: str) -> None:
    body = (
        b'{"messages": [{"role": "user", "content": "x"}], "max_tokens": 5, "temperature": '
        + literal.encode()
    )
    result = mapped(body=body + b"}")
    assert result.problem is None
    assert result.raw["temperature"] == expected
    Request.model_validate(result.raw)


@pytest.mark.parametrize("literal", ["1e-1", "1E2", "0.5e1", '"0.7"', "true", "null", "[0]", "{}"])
def test_temperature_rejects(literal: str) -> None:
    body = (
        b'{"messages": [{"role": "user", "content": "x"}], "max_tokens": 5, "temperature": '
        + literal.encode()
    )
    assert "temperature" in (mapped(body=body + b"}").problem or "")


def test_absent_temperature_is_zero() -> None:
    assert mapped().raw["temperature"] == "0"


def test_temperature_text_unit() -> None:
    assert temperature_text(NumberText("0.10")) == "0.1"
    assert temperature_text("0.1") is None  # a plain string is not a number
    assert temperature_text(False) is None


# --- no float, never raise ----------------------------------------------------------------------------------


def test_body_parse_creates_no_float() -> None:
    text = (
        b'{"a": 1.5, "b": [2.25, -0.0, 1e400, 3E-2], "c": {"d": 0.1}, "temperature": 0.70, '
        b'"messages": [{"role": "user", "content": "x"}], "max_tokens": 7}'
    )
    parsed = parse_body(text)
    values = walk(parsed)
    assert not any(isinstance(v, float) for v in values)
    assert {v for v in values if isinstance(v, NumberText)} == {
        "1.5",
        "2.25",
        "-0.0",
        "1e400",
        "3E-2",
        "0.1",
        "0.70",
    }
    result = mapped(body=text)
    assert not any(isinstance(v, float) for v in walk(result.raw))


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(body=st.binary(max_size=400), headers=st.lists(st.tuples(st.text(max_size=30), st.text(max_size=30))))
def test_map_request_never_raises(body: bytes, headers: list[tuple[str, str]]) -> None:
    for controls in (False, True):
        result = map_request(headers, body, fake_controls=controls, assign_id=_ids())
        assert result.problem is None or isinstance(result.problem, str)


@settings(max_examples=200, deadline=None)
@given(
    content=st.text(max_size=60).filter(encodable),
    temperature=st.sampled_from(["0", "0.7", "1", "-0.5"]),
    tokens=st.integers(min_value=0, max_value=10**6),
)
def test_json_like_bodies_never_raise(content: str, temperature: str, tokens: int) -> None:
    body = json.dumps({"messages": [{"role": "user", "content": content}], "max_tokens": tokens})
    body = body[:-1] + ', "temperature": ' + temperature + "}"
    result = mapped(body=body.encode("utf-8"))
    if tokens >= 1:
        assert result.problem is None
        assert result.raw["temperature"] == temperature
    else:
        assert result.problem is not None


# --- round trip: the transport the golden replay relies on (X3) ---------------------------------------------


def _case_requests() -> list[tuple[dict[str, Any], int | None]]:
    out: list[tuple[dict[str, Any], int | None]] = []
    for path in CASES:
        case = load_case(path).case
        if isinstance(case, SequentialCase):
            out.extend((item.request, item.fake_output_tokens) for item in case.requests)
    return out


@pytest.mark.parametrize(("raw", "fake_out"), _case_requests())
def test_case_requests_round_trip(raw: dict[str, Any], fake_out: int | None) -> None:
    headers, body = to_http(raw, fake_out)
    result = map_request(headers, body, fake_controls=True, assign_id=_ids())
    assert result.problem is None
    assert Request.model_validate(result.raw) == Request.model_validate(raw)
    assert result.fake_output_tokens == fake_out


_name = st.text(
    alphabet=st.characters(min_codepoint=0x21, max_codepoint=0x7E, exclude_characters=","), min_size=1
)


@settings(max_examples=200, deadline=None)
@given(
    request_id=_name.filter(lambda s: not s.startswith("sw-")),
    team=_name,
    app=_name,
    use_case=_name,
    task_class=_name,
    tags=st.lists(st.sampled_from(["pii", "restricted", "other"]), unique=True),
    contents=st.lists(st.text(max_size=40).filter(encodable), min_size=1),
    input_tokens=st.integers(min_value=0, max_value=10**9),
    max_out=st.integers(min_value=1, max_value=10**6),
    temperature=st.sampled_from(["0", "1", "0.5", "-0.25", "2.75"]),
    limits=st.tuples(st.none() | st.integers(0, 10**9), st.none() | st.integers(0, 10**9)),
    fake_out=st.none() | st.integers(min_value=0, max_value=10**6),
)
def test_round_trip_property(
    request_id: str,
    team: str,
    app: str,
    use_case: str,
    task_class: str,
    tags: list[str],
    contents: list[str],
    input_tokens: int,
    max_out: int,
    temperature: str,
    limits: tuple[int | None, int | None],
    fake_out: int | None,
) -> None:
    raw: dict[str, Any] = {
        "request_id": request_id,
        "team": team,
        "app": app,
        "use_case": use_case,
        "task_class": task_class,
        "data_tags": tags,
        "messages": [{"role": "user", "content": c} for c in contents],
        "input_tokens": input_tokens,
        "max_output_tokens": max_out,
        "temperature": temperature,
        "max_latency_ms": limits[0],
        "max_cost_micro": limits[1],
    }
    headers, body = to_http(raw, fake_out)
    result = map_request(headers, body, fake_controls=True, assign_id=_ids())
    assert result.problem is None
    assert Request.model_validate(result.raw) == Request.model_validate(raw)
    assert result.fake_output_tokens == fake_out


def test_body_cap_constant() -> None:
    assert BODY_CAP == 1_048_576
