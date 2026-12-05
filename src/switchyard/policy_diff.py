"""``switchyard policy diff``: route sample requests under two policies and compare (D-088). Pure.

Per sample: the matched rule, the chain, the planned model (the head of the chain), its worst case, and the
whole-request bound ``max_attempts * effective max_cost_micro`` (PRD 4.1), before and after. A sample is
``changed`` when its rule id or its chain differs. Prices are illustrative.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from switchyard.canonical import canonical_json
from switchyard.config_io import config_version
from switchyard.labels import LABEL
from switchyard.models import Catalog, Request, RoutingPolicy
from switchyard.routing import route, worst_case


@dataclass(frozen=True)
class Side:
    rule_id: str
    chain: tuple[str, ...]
    planned_model: str | None
    planned_worst_case_micro: int | None
    request_bound_micro: int

    def as_json(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "chain": list(self.chain),
            "planned_model": self.planned_model,
            "planned_worst_case_micro": self.planned_worst_case_micro,
            "request_bound_micro": self.request_bound_micro,
        }


@dataclass(frozen=True)
class SampleDiff:
    request_id: str
    before: Side
    after: Side

    @property
    def changed(self) -> bool:
        return self.before.rule_id != self.after.rule_id or self.before.chain != self.after.chain

    @property
    def worst_case_change_micro(self) -> int | None:
        if self.before.planned_worst_case_micro is None or self.after.planned_worst_case_micro is None:
            return None
        return self.after.planned_worst_case_micro - self.before.planned_worst_case_micro


@dataclass(frozen=True)
class PolicyDiff:
    config_version_before: str
    config_version_after: str
    rules_added: tuple[str, ...]
    rules_removed: tuple[str, ...]
    rules_changed: tuple[str, ...]
    samples: tuple[SampleDiff, ...]

    @property
    def any_changed(self) -> bool:
        return any(s.changed for s in self.samples)


def _side(request: Request, policy: RoutingPolicy, catalog: Catalog) -> Side:
    decision = route(request, policy, catalog)
    planned = decision.chain[0] if decision.chain else None
    return Side(
        rule_id=decision.rule_id,
        chain=decision.chain,
        planned_model=planned,
        planned_worst_case_micro=None if planned is None else worst_case(request, catalog.model(planned)),
        request_bound_micro=policy.engine.max_attempts * decision.max_cost_micro,
    )


def policy_diff(
    old: RoutingPolicy, new: RoutingPolicy, catalog: Catalog, samples: Sequence[Request]
) -> PolicyDiff:
    old_rules = {r.id: r for r in old.rules}
    new_rules = {r.id: r for r in new.rules}
    return PolicyDiff(
        config_version_before=config_version(old, catalog),
        config_version_after=config_version(new, catalog),
        rules_added=tuple(sorted(set(new_rules) - set(old_rules))),
        rules_removed=tuple(sorted(set(old_rules) - set(new_rules))),
        rules_changed=tuple(
            sorted(i for i in set(old_rules) & set(new_rules) if old_rules[i] != new_rules[i])
        ),
        samples=tuple(
            SampleDiff(
                request_id=sample.request_id,
                before=_side(sample, old, catalog),
                after=_side(sample, new, catalog),
            )
            for sample in samples
        ),
    )


def _md(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def _opt(value: int | str | None) -> str:
    return "" if value is None else _md(str(value))


def _names(ids: Sequence[str]) -> str:
    return ", ".join(f"`{_md(i)}`" for i in ids) if ids else "none"


def render_markdown(diff: PolicyDiff) -> str:
    lines = [
        LABEL,
        "",
        "# Policy diff",
        "",
        "Every sample request is routed under the OLD and the NEW policy with the same illustrative catalog.",
        "Worst cases are µUSD for one attempt. The bound is `max_attempts` times the effective",
        "`max_cost_micro`, in µUSD.",
        "",
        f"- `config_version` before: `{diff.config_version_before}`",
        f"- `config_version` after: `{diff.config_version_after}`",
    ]
    if diff.config_version_before != diff.config_version_after:
        lines.append(
            "- Applying NEW changes `config_version`, so every cache entry stops matching (PRD 7.1)."
        )
    lines += [
        "",
        "## Rules",
        "",
        f"- added: {_names(diff.rules_added)}",
        f"- removed: {_names(diff.rules_removed)}",
        f"- changed: {_names(diff.rules_changed)}",
        "",
        "## Samples",
        "",
        "| request | changed | rule before | rule after | chain before | chain after | planned before "
        "| planned after | worst case before | worst case after | change | bound before | bound after |",
        "|---|---|---|---|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for s in diff.samples:
        lines.append(
            "| "
            + " | ".join(
                [
                    _md(s.request_id),
                    "yes" if s.changed else "no",
                    _md(s.before.rule_id),
                    _md(s.after.rule_id),
                    "[" + ", ".join(_md(m) for m in s.before.chain) + "]",
                    "[" + ", ".join(_md(m) for m in s.after.chain) + "]",
                    _opt(s.before.planned_model),
                    _opt(s.after.planned_model),
                    _opt(s.before.planned_worst_case_micro),
                    _opt(s.after.planned_worst_case_micro),
                    _opt(s.worst_case_change_micro),
                    str(s.before.request_bound_micro),
                    str(s.after.request_bound_micro),
                ]
            )
            + " |"
        )
    changed = sum(1 for s in diff.samples if s.changed)
    lines += ["", f"{changed} of {len(diff.samples)} sample(s) changed rule or chain.", ""]
    return "\n".join(lines)


def to_json(diff: PolicyDiff) -> str:
    return (
        canonical_json(
            {
                "label": LABEL,
                "config_version": {
                    "before": diff.config_version_before,
                    "after": diff.config_version_after,
                },
                "rules": {
                    "added": list(diff.rules_added),
                    "removed": list(diff.rules_removed),
                    "changed": list(diff.rules_changed),
                },
                "samples": [
                    {
                        "request_id": s.request_id,
                        "changed": s.changed,
                        "before": s.before.as_json(),
                        "after": s.after.as_json(),
                        "worst_case_change_micro": s.worst_case_change_micro,
                    }
                    for s in diff.samples
                ],
            }
        )
        + "\n"
    )
