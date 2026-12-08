"""Model routing policy: pure functions from spec facts and the policy file to a model.

Port of core/model_policy_lib.ps1 (the rules, the ceiling, the escalation ladder).
Weights and thresholds come from defaults/model_policy.json. Only read_model_policy touches the disk.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MODEL_ORDER: tuple[str, ...] = ("haiku", "sonnet", "opus")

Facts = Mapping[str, Any]
Policy = Mapping[str, Any]
Predicate = Callable[[Facts, Policy], bool]


@dataclass(frozen=True)
class PolicyPick:
    model: str
    reason: str
    haiku: int
    sonnet: int
    opus: int
    fired: tuple[str, ...]


@dataclass(frozen=True)
class EscalationStep:
    to: str
    blocked: bool


@dataclass(frozen=True)
class EscalationDecision:
    escalate: bool
    cause: str


@dataclass(frozen=True)
class BuilderPick:
    model: str
    reason: str


def read_model_policy(path: Path) -> dict[str, Any]:
    """Read the policy file (UTF-8 JSON)."""
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def get_area_default(p: Policy, area: str) -> str:
    """The default model for an area from the policy file, or '' when none is set."""
    if not area:
        return ""
    return str(p.get("areaDefaults", {}).get(area, ""))


# One predicate per rule name. A missing fact counts as unknown, and the rule does not fire.
def _kind_in_haiku_kinds(f: Facts, p: Policy) -> bool:
    return f.get("kind") is not None and str(f["kind"]) in p["haikuKinds"]


def _few_files(f: Facts, p: Policy) -> bool:
    limit = int(p["thresholds"]["maxFilesHaiku"])
    return bool(f.get("files") is not None and int(f["files"]) <= limit and not f.get("newType"))


def _small_fix(f: Facts, p: Policy) -> bool:
    th = p["thresholds"]
    deps_ok = f.get("deps") is None or int(f["deps"]) <= int(th["maxDepsSmallFix"])
    return bool(
        f.get("kind") == "fix"
        and f.get("criteria") is not None
        and int(f["criteria"]) <= int(th["maxCriteriaSmallFix"])
        and deps_ok
        and not f.get("newSystem")
        and not f.get("hardKind")
        and not f.get("unclear")
    )


def _many_deps(f: Facts, p: Policy) -> bool:
    return bool(f.get("deps") is not None and int(f["deps"]) >= int(p["thresholds"]["minDepsSonnet"]))


def _many_criteria(f: Facts, p: Policy) -> bool:
    return bool(f.get("criteria") is not None and int(f["criteria"]) >= int(p["thresholds"]["minCriteriaSonnet"]))


def _area_raised(f: Facts, p: Policy) -> bool:
    return get_area_default(p, str(f.get("area") or "")) == "sonnet"


def _cross_cutting(f: Facts, p: Policy) -> bool:
    th = p["thresholds"]
    many_files = f.get("files") is not None and int(f["files"]) >= int(th["minFilesOpus"])
    many_areas = f.get("areas") is not None and int(f["areas"]) >= int(th["minAreasOpus"])
    return bool(many_files or many_areas)


PREDICATES: dict[str, Predicate] = {
    "kind-docs-art-data": _kind_in_haiku_kinds,
    "few-files": _few_files,
    "constants-only": lambda f, p: bool(f.get("constants")),
    "tests-only": lambda f, p: bool(f.get("testsOnly")),
    "ui-tweak": lambda f, p: bool(f.get("uiTweak")),
    "tracker-docs-update": lambda f, p: bool(f.get("trackerDocs")),
    "small-fix": _small_fix,
    "new-type-or-system": lambda f, p: bool(f.get("newSystem")),
    "hard-kind": lambda f, p: bool(f.get("hardKind")),
    "many-deps": _many_deps,
    "many-criteria": _many_criteria,
    "area-raised": _area_raised,
    "unclear-scope": lambda f, p: bool(f.get("unclear")),
    "touches-agent-code": lambda f, p: bool(f.get("touchesAgent")),
    "cross-cutting": _cross_cutting,
    "new-subsystem": lambda f, p: bool(f.get("newSubsystem")),
    "risky-data": lambda f, p: bool(f.get("riskyData")),
    "owner-flag": lambda f, p: bool(f.get("ownerFlag")),
}


def select_model(facts: Facts, policy: Policy) -> PolicyPick:
    """Add up the weights of the fired rules per model and pick one.

    Haiku only when its weights beat sonnet's; a tie or no rule means sonnet.
    Opus when its weights beat haiku's and reach sonnet's. The owner's ceiling caps it later.
    """
    h = 0
    s = 0
    o = 0
    fired: list[str] = []
    for name, rule in policy["rules"].items():
        pred = PREDICATES.get(name)
        if pred is None or not pred(facts, policy):
            continue
        weight = int(rule["weight"])
        if rule["model"] == "haiku":
            h += weight
        elif rule["model"] == "opus":
            o += weight
        else:
            s += weight
        fired.append(name)

    if o > 0 and o > h and o >= s:
        model = "opus"
    elif h > s:
        model = "haiku"
    else:
        model = "sonnet"

    if not fired:
        reason = "no rule fired, default sonnet"
    else:
        reason = f"haiku {h} vs sonnet {s}"
        if o:
            reason += f" vs opus {o}"
        reason += ": " + ", ".join(fired)
    return PolicyPick(model, reason, h, s, o, tuple(fired))


def get_model_rank(model: str) -> int:
    """Position on the ladder (haiku 0, sonnet 1, opus 2); -1 for an unknown name."""
    return MODEL_ORDER.index(model) if model in MODEL_ORDER else -1


def get_capped_model(choice: str, ceiling: str) -> str:
    """The lower of the policy choice and the ceiling."""
    return ceiling if get_model_rank(choice) > get_model_rank(ceiling) else choice


def select_builder_model(setting: str = "opus") -> BuilderPick:
    """The builder model is the owner's setting. An unknown setting means opus."""
    model = setting if setting.lower() in MODEL_ORDER else "opus"
    return BuilderPick(model, f"setting: {model}")


def get_escalation_step(model: str, ceiling: str) -> EscalationStep:
    """One step up the ladder. Blocked when the next step would be above the ceiling."""
    i = get_model_rank(model)
    if i < 0 or i >= len(MODEL_ORDER) - 1:
        return EscalationStep("", False)
    nxt = MODEL_ORDER[i + 1]
    if get_model_rank(nxt) > get_model_rank(ceiling):
        return EscalationStep("", True)
    return EscalationStep(nxt, False)


_CAUSE_LINE = re.compile(
    r"^\s*\**Cause\**:\s*\**\s*(capability|spec|dependency|environment)", re.IGNORECASE | re.MULTILINE
)
_CAUSE_PROSE = re.compile(
    r"spec conflict|criterion looks wrong|dependency needs redo|dependency .{0,20}(missing|RED)"
    r"|stale \.claude|environment (problem|error|issue)|\w+_BIN (not|missing)",
    re.IGNORECASE,
)


def get_escalation_decision(model: str, report_text: str) -> EscalationDecision:
    """Does a RED task go one model up? Only a capability cause does; the top model never does."""
    if model not in ("haiku", "sonnet"):
        return EscalationDecision(False, "top model")
    cause = "capability"
    match = _CAUSE_LINE.search(report_text)
    if match:
        cause = match.group(1).lower()
    elif _CAUSE_PROSE.search(report_text):
        if re.search("dependency", report_text, re.IGNORECASE):
            cause = "dependency"
        elif re.search("spec conflict|criterion looks wrong", report_text, re.IGNORECASE):
            cause = "spec"
        else:
            cause = "environment"
    return EscalationDecision(cause == "capability", cause)
