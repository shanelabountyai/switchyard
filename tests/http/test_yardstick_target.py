"""X20: the committed Yardstick ``http`` target fits a real gateway response (PHASE-2-PLAN.md; D-059, D-139).

The target file is ``examples/yardstick/switchyard-http-target.yaml``, written from Yardstick's own format
(``src/yardstick/adapters/http.py`` at the commit the file names). Yardstick is not a dependency of this
package, so these tests apply the rules that adapter applies, as read from its source:

- a header value comes from the environment variable the file names, never from the file;
- a body string that is exactly ``$input.<path>`` becomes that value, keeping its JSON type;
- ``text`` must be present on a 200; ``latency_ms`` must be an int and not a bool; ``cost_usd``, if mapped,
  must be a JSON number; a mapped ``fields`` value that is absent or null is "not reported".

The gateway is started on 127.0.0.1 (port 0) with the same function ``switchyard serve`` calls and the fake
clock the demo uses, and every suite item is posted over the loopback socket, as Yardstick does. The values
read are then compared with the committed run files, which is the drift check for the demo (D-140).

Fake providers and illustrative prices only: this checks wiring, not answer quality (PRD section 9).
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import re
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from werkzeug.serving import BaseWSGIServer

from switchyard.clock import FakeClock
from switchyard.money import format_usd
from switchyard.server.app import CHAT_PATH
from switchyard.server.mapping import REQUIRED_HEADERS
from switchyard.server.serve import DEFAULT_PORT, EXIT_OK, LOOPBACK, serve
from switchyard.server.wiring import Gateway
from tests.helpers import FIXTURES, ROOT

EXAMPLE = ROOT / "examples" / "yardstick"
TARGET = EXAMPLE / "switchyard-http-target.yaml"
SUITE = EXAMPLE / "suite-reply-draft.yaml"
HEADER_VALUES = EXAMPLE / "header-values.txt"
YARDSTICK_PIN = "49756c3faf1cdb0bf2a161418e76d9274162fa78"
OLD_POLICY = FIXTURES / "policy-diff" / "illustrative-policy-cheaper.yaml"
NEW_POLICY = FIXTURES / "policy" / "illustrative-policy.yaml"
RUNS = {
    "old": (OLD_POLICY, EXAMPLE / "runs" / "old.json"),
    "new": (NEW_POLICY, EXAMPLE / "runs" / "new.json"),
}
MISSING = object()


def _driver() -> ModuleType:
    spec = importlib.util.spec_from_file_location("serve_fake_clock", EXAMPLE / "serve_fake_clock.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _target() -> dict[str, Any]:
    data = yaml.safe_load(TARGET.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _suite_items() -> list[dict[str, Any]]:
    data = yaml.safe_load(SUITE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    items = data["items"]
    assert isinstance(items, list)
    return items


def _header_values() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in HEADER_VALUES.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            name, _, value = line.partition("=")
            values[name] = value
    return values


def _get_path(doc: Any, path: str) -> Any:
    """Yardstick's dotted path: dict keys, and integer indexes into lists."""
    cur = doc
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return MISSING
    return cur


def _render(template: Any, item_input: dict[str, Any]) -> Any:
    if isinstance(template, dict):
        return {k: _render(v, item_input) for k, v in template.items()}
    if isinstance(template, list):
        return [_render(v, item_input) for v in template]
    if isinstance(template, str) and template.startswith("$input."):
        value = _get_path(item_input, template[len("$input.") :])
        assert value is not MISSING, template
        return value
    assert not (isinstance(template, str) and template.startswith("$")), (
        f"placeholder not used here: {template}"
    )
    return template


def _headers(target: dict[str, Any]) -> dict[str, str]:
    env = _header_values()
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    for name, source in target["headers"].items():
        headers[name] = env[source["env"]]
    return headers


def _post_suite(policy: Path, tmp_path: Path) -> Iterator[tuple[str, int, dict[str, Any]]]:
    """Start the gateway on 127.0.0.1:0 as the demo does, post every suite item, stop it."""
    driver = _driver()
    target = _target()
    ready = threading.Event()
    holder: dict[str, BaseWSGIServer] = {}

    def on_ready(server: BaseWSGIServer, gateway: Gateway) -> None:
        holder["server"] = server
        ready.set()

    result: dict[str, int] = {}
    thread = threading.Thread(
        target=lambda: result.update(
            code=serve(
                driver.paths(policy, tmp_path / "data"),
                LOOPBACK,
                0,
                False,
                FakeClock(driver.START_MS),
                say=lambda _: None,
                on_ready=on_ready,
            )
        )
    )
    thread.start()
    assert ready.wait(10)
    server = holder["server"]
    answers: list[tuple[str, int, dict[str, Any]]] = []
    try:
        assert server.server_address[0] == LOOPBACK
        conn = http.client.HTTPConnection(LOOPBACK, server.server_port, timeout=10)
        for item in _suite_items():
            body = json.dumps(_render(target["body"], item["input"])).encode("utf-8")
            conn.request(target["method"], CHAT_PATH, body=body, headers=_headers(target))
            response = conn.getresponse()
            answers.append((item["id"], response.status, json.loads(response.read())))
        conn.close()
    finally:
        server.shutdown()
        thread.join(10)
    assert not thread.is_alive()
    assert result["code"] == EXIT_OK
    yield from answers


def _output(target: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
    """What Yardstick's http adapter records for one response, with its type rules asserted."""
    mapping = target["response"]
    text = _get_path(doc, mapping["text"])
    assert isinstance(text, str), f"text at {mapping['text']!r} must be a string"
    latency = _get_path(doc, mapping["latency_ms"])
    assert isinstance(latency, int) and not isinstance(latency, bool), "latency_ms must be an int"
    assert mapping["error"] is None  # gateway errors are non-2xx statuses; Yardstick stops before the body
    assert "error" not in doc
    fields: dict[str, Any] = {}
    for name, path in sorted(mapping["fields"].items()):
        value = _get_path(doc, path)
        assert value is not MISSING and value is not None, f"field {name} at {path!r} is not reported"
        fields[name] = value
    return {
        "cost_usd": None,
        "error": None,
        "fields": fields,
        "latency_ms": latency,
        "refused": None,
        "text": text,
    }


def test_target_file_is_yardstick_shaped_and_names_the_gateway() -> None:
    target = _target()
    assert set(target) <= {
        "url", "method", "body", "headers", "response", "timeout_s", "max_response_bytes", "on_error",
    }  # fmt: skip
    assert target["url"] == f"http://{LOOPBACK}:{DEFAULT_PORT}{CHAT_PATH}"
    assert target["method"] == "POST"
    text = TARGET.read_text(encoding="utf-8")
    assert YARDSTICK_PIN in text
    assert "FAKES ONLY" in text and "not answer" in text and "quality" in text
    assert "Nothing here is deployed" in text


def test_the_four_headers_and_max_tokens_are_sent() -> None:
    """D-064's question (D-049): yes, from environment variable names, and from the item's input."""
    target = _target()
    sent = {name.lower() for name in target["headers"]}
    assert sent == {header for header, _ in REQUIRED_HEADERS}
    env = _header_values()
    for source in target["headers"].values():
        assert set(source) == {"env", "secret"} and source["secret"] is False
        assert re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", source["env"]) and env[source["env"]]
        value = env[source["env"]]
        assert value == value.strip() and value.isascii() and "\r" not in value and "\n" not in value
    assert target["body"]["max_tokens"] == "$input.max_tokens"
    assert target["body"]["messages"] == [{"role": "user", "content": "$input.prompt"}]
    for item in _suite_items():
        max_tokens = item["input"]["max_tokens"]
        assert isinstance(max_tokens, int) and not isinstance(max_tokens, bool) and max_tokens > 0


def test_cost_usd_is_a_string_so_it_is_not_mapped() -> None:
    """D-136: Yardstick needs a JSON number at cost_usd; the gateway sends a six-decimal string (SW-07)."""
    mapping = _target()["response"]
    assert set(mapping) <= {"text", "refused", "latency_ms", "cost_usd", "error", "fields"}
    assert mapping["cost_usd"] is None and mapping["refused"] is None and mapping["error"] is None
    assert mapping["fields"]["cost_micro"] == "switchyard.cost_micro"


@pytest.mark.parametrize("run", sorted(RUNS))
def test_every_mapped_path_exists_with_the_type_yardstick_reads(run: str, tmp_path: Path) -> None:
    policy, _ = RUNS[run]
    target = _target()
    seen = 0
    for _, status, doc in _post_suite(policy, tmp_path):
        assert status == 200
        out = _output(target, doc)
        assert out["fields"]["rule_id"] == "support-reply" and out["fields"]["fakes_only"] is True
        assert isinstance(out["fields"]["cost_micro"], int)
        assert isinstance(doc["cost_usd"], str) and doc["cost_usd"] == format_usd(out["fields"]["cost_micro"])
        seen += 1
    assert seen == len(_suite_items()) == 6


@pytest.mark.parametrize("run", sorted(RUNS))
def test_committed_run_files_match_a_replay(run: str, tmp_path: Path) -> None:
    """The demo's drift check (D-140): each committed output is what the gateway answers now."""
    policy, run_file = RUNS[run]
    target = _target()
    committed = json.loads(run_file.read_text(encoding="utf-8"))
    assert committed["suite_name"] == "switchyard-reply-draft"
    assert committed["target"]["kind"] == "http" and committed["target"]["name"] == "support-reply"
    assert committed["git_sha"] is None and committed["started_at"].startswith("2026-12-24T00:00:00")
    by_id = {item["item_id"]: item for item in committed["items"]}
    replayed = {item_id: _output(target, doc) for item_id, _, doc in _post_suite(policy, tmp_path)}
    assert sorted(by_id) == sorted(replayed)
    for item_id, out in replayed.items():
        assert by_id[item_id]["output"] == out, item_id
        assert by_id[item_id]["passed"] is True


def test_transcript_agrees_with_the_run_files() -> None:
    transcript = (EXAMPLE / "transcript.txt").read_text(encoding="utf-8")
    script = (EXAMPLE / "run-demo.sh").read_text(encoding="utf-8")
    assert f"YARDSTICK_PIN={YARDSTICK_PIN}" in script
    assert f"Yardstick: shanelabountyai/yardstick at {YARDSTICK_PIN}" in transcript
    assert "not answer quality" in transcript
    for run in sorted(RUNS):
        items = json.loads(RUNS[run][1].read_text(encoding="utf-8"))["items"]
        costs = [item["output"]["fields"]["cost_micro"] for item in items]
        assert f"cost_micro per item {costs}; total {sum(costs)} µUSD (illustrative)" in transcript
        latencies = sorted({item["output"]["latency_ms"] for item in items})
        assert len(latencies) == 1  # one model per route, so p50 = p95 = its declared latency
    old_ms = json.loads(RUNS["old"][1].read_text())["items"][0]["output"]["latency_ms"]
    new_ms = json.loads(RUNS["new"][1].read_text())["items"][0]["output"]["latency_ms"]
    assert re.search(rf"latency_p95_ms\s+{old_ms} ms\s+{new_ms} ms\s+\+{new_ms - old_ms} ms", transcript)
    assert f"FAIL    latency_p95_ms               rose {new_ms - old_ms} ms (max 100 ms)" in transcript
    assert transcript.count("gate PASSED\n[exit 0]") == 1
    assert transcript.count("gate FAILED\n[exit 1]") == 1


def test_the_gate_files_give_the_decisions_the_transcript_shows() -> None:
    """D-145: Yardstick is not in CI, so check the committed gates against the committed runs. Gate 1 allows
    the new route's latency and demands every item pass; gate 2 allows less than the rise the runs show."""
    wiring = yaml.safe_load((EXAMPLE / "gate-wiring.yaml").read_text(encoding="utf-8"))
    rise = yaml.safe_load((EXAMPLE / "gate-latency-rise.yaml").read_text(encoding="utf-8"))
    latency = {
        run: max(i["output"]["latency_ms"] for i in json.loads(path.read_text(encoding="utf-8"))["items"])
        for run, (_, path) in RUNS.items()
    }
    assert latency["new"] <= 3000 and latency["new"] - latency["old"] > 100
    assert wiring == {
        "min_items": 6,
        "rules": [
            {"metric": "pass_rate", "floor": 1.0, "max_drop": 0.0},
            {"metric": "latency_p95_ms", "max": 3000},
        ],
    }
    assert rise == {
        "min_items": 6,
        "rules": [{"metric": "pass_rate", "floor": 1.0}, {"metric": "latency_p95_ms", "max_rise": 100}],
    }


@pytest.mark.parametrize("run", sorted(RUNS))
def test_every_item_meets_its_own_expectation(run: str, tmp_path: Path) -> None:
    """The suite's two scorers, applied to what the gateway answers now: this is what "6/6 passed" means."""
    policy, _ = RUNS[run]
    target = _target()
    expected = {item["id"]: item["expected"] for item in _suite_items()}
    for item_id, _, doc in _post_suite(policy, tmp_path):
        out = _output(target, doc)
        assert set(expected[item_id]) == {"regex", "field-equals"}
        assert expected[item_id]["regex"] == r"^\[fake "
        assert re.search(expected[item_id]["regex"], out["text"])
        assert expected[item_id]["field-equals"] == {"rule_id": "support-reply", "fakes_only": True}
        assert expected[item_id]["field-equals"].items() <= out["fields"].items()
