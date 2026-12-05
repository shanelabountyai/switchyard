"""``policy_diff`` (PHASE-3-PLAN.md section 7; exit criterion Y12). Worked values are illustrative and were
computed by hand from the catalog in PRD 3.3 (plan section 7)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from switchyard.config_io import ConfigError, load_policy, load_sample_requests_file
from switchyard.labels import LABEL
from switchyard.models import Request
from switchyard.policy_diff import PolicyDiff, policy_diff, render_markdown, to_json
from tests.helpers import FIXTURES, catalog, policy

DIFF = FIXTURES / "policy-diff"
CHEAPER = DIFF / "illustrative-policy-cheaper.yaml"
REQUESTS = DIFF / "illustrative-requests.yaml"


def _diff() -> PolicyDiff:
    return policy_diff(policy(), load_policy(CHEAPER), catalog(), load_sample_requests_file(REQUESTS))


def test_pd_01_changes() -> None:
    sample = _diff().samples[0]
    assert sample.request_id == "PD-01" and sample.changed
    assert (sample.before.rule_id, sample.after.rule_id) == ("support-reply", "support-reply")
    assert sample.before.chain == ("alder-medium",)
    assert sample.after.chain == ("alder-small", "birch-small", "alder-medium")
    assert (sample.before.planned_model, sample.before.planned_worst_case_micro) == ("alder-medium", 18_000)
    assert (sample.after.planned_model, sample.after.planned_worst_case_micro) == ("alder-small", 1_800)
    assert sample.worst_case_change_micro == -16_200
    assert sample.before.request_bound_micro == sample.after.request_bound_micro == 60_000


def test_pd_02_does_not_change() -> None:
    sample = _diff().samples[1]
    assert sample.request_id == "PD-02" and not sample.changed
    assert sample.before.rule_id == sample.after.rule_id == "support-triage"
    assert sample.before.planned_model == sample.after.planned_model == "alder-small"
    assert sample.before.planned_worst_case_micro == sample.after.planned_worst_case_micro == 120


def test_rule_summary_and_config_versions() -> None:
    diff = _diff()
    assert diff.rules_changed == ("support-reply",)
    assert diff.rules_added == () and diff.rules_removed == ()
    assert diff.config_version_before != diff.config_version_after
    assert diff.any_changed
    text = render_markdown(diff)
    assert text.splitlines()[0] == LABEL
    assert "so every cache entry stops matching (PRD 7.1)" in text


def test_same_file_against_itself_changes_nothing() -> None:
    diff = policy_diff(policy(), policy(), catalog(), load_sample_requests_file(REQUESTS))
    assert not diff.any_changed
    assert diff.rules_changed == diff.rules_added == diff.rules_removed == ()
    assert "stops matching" not in render_markdown(diff)


def test_json_is_canonical_and_labelled() -> None:
    text = to_json(_diff())
    data = json.loads(text)
    assert data["label"] == LABEL
    assert json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n" == text
    assert data["samples"][0]["after"]["planned_worst_case_micro"] == 1_800


def test_outputs_are_byte_identical_twice() -> None:
    assert render_markdown(_diff()) == render_markdown(_diff())
    assert to_json(_diff()) == to_json(_diff())


def test_no_route_sample_has_no_planned_model() -> None:
    no_route = Request.model_validate(
        {
            "request_id": "PD-03",
            "team": "legal",
            "app": "clm",
            "use_case": "contract-review",
            "task_class": "reason",
            "data_tags": ["restricted"],
            "max_latency_ms": 2000,
            "messages": [{"role": "user", "content": "Illustrative"}],
            "input_tokens": 20_000,
            "max_output_tokens": 2_000,
        }
    )
    sample = policy_diff(policy(), policy(), catalog(), [no_route]).samples[0]
    assert sample.before.chain == () and sample.before.planned_model is None
    assert sample.before.planned_worst_case_micro is None and sample.worst_case_change_micro is None


def test_duplicate_request_id_is_a_config_error(tmp_path: Path) -> None:
    text = REQUESTS.read_text(encoding="utf-8").replace("PD-02", "PD-01")
    path = tmp_path / "dupe.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="duplicate request_id PD-01"):
        load_sample_requests_file(path)


@pytest.mark.parametrize(
    "text",
    [
        "requests: []\n",
        "illustrative: true\nrequests: []\n",
        "illustrative: true\nrequests: [{request_id: x}]\n",
        "illustrative: true\nrequests: []\nextra: 1\n",
    ],
)
def test_bad_requests_files(tmp_path: Path, text: str) -> None:
    path = tmp_path / "r.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_sample_requests_file(path)


_samples = st.lists(
    st.builds(
        lambda i, which, tokens_in, tokens_out: Request.model_validate(
            {
                "request_id": f"s{i}",
                "team": ["support", "marketing", "legal"][which],
                "app": "helpdesk",
                "use_case": ["triage", "reply-draft", "contract-review"][which],
                "task_class": ["classify", "draft", "reason"][which],
                "messages": [{"role": "user", "content": "Illustrative"}],
                "input_tokens": tokens_in,
                "max_output_tokens": tokens_out,
            }
        ),
        st.integers(0, 10_000),
        st.integers(0, 2),
        st.integers(0, 20_000),
        st.integers(1, 5_000),
    ),
    min_size=1,
    max_size=6,
    unique_by=lambda r: r.request_id,
)


@settings(max_examples=60, deadline=None)
@given(_samples)
def test_a_policy_against_itself_never_changes(samples: list[Request]) -> None:
    for pol in (policy(), load_policy(CHEAPER)):
        assert not policy_diff(pol, pol, catalog(), samples).any_changed


@settings(max_examples=60, deadline=None)
@given(_samples)
def test_swapping_old_and_new_swaps_every_side(samples: list[Request]) -> None:
    forward = policy_diff(policy(), load_policy(CHEAPER), catalog(), samples)
    backward = policy_diff(load_policy(CHEAPER), policy(), catalog(), samples)
    for f, b in zip(forward.samples, backward.samples, strict=True):
        assert (f.before, f.after) == (b.after, b.before)
        assert f.changed == b.changed
    assert forward.rules_added == backward.rules_removed
    assert forward.rules_changed == backward.rules_changed
