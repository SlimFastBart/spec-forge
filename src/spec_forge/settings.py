"""Agent settings the Python watcher uses, read from a JSON file (DECISIONS 052).

Port of the keys in Read-AgentSettings (core/progress_lib.ps1) that the Python side uses: auto_approve_small,
analyzers, analyze_model, merge_mode and base_branch. Each value is checked the way the PowerShell reader checks it;
a bad value keeps the default. The file path comes from the caller. Other keys are not read yet.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MODEL_ORDER = ("haiku", "sonnet", "opus")
MERGE_MODES = ("on-complete", "immediate")
_BRANCH = re.compile(r"[A-Za-z0-9._/-]+")
_BRANCH_OR_EMPTY = re.compile(r"[A-Za-z0-9._/-]*")
MERGE_TARGETS = ("batch", "master", "branch")


def release_branch_of(merge_target: str, target_branch: str) -> str:
    """The branch that follows the batch tip: batch = '' (none), branch = target_branch, anything else master."""
    if merge_target == "batch":
        return ""
    return target_branch if merge_target == "branch" else "master"


@dataclass(frozen=True)
class AgentSettings:
    auto_approve_small: bool = False
    analyzers: int = 2
    analyze_model: str = "opus"
    analyze_set: bool = False
    merge_mode: str = "on-complete"
    base_branch: str = ""
    release_branch: str = "master"
    push_after_complete: bool = False
    merge_agent: bool = True
    merge_target: str = "master"
    target_branch: str = ""


SETTINGS_FILE = ("Docs", "Reports", "agent_settings.json")


def settings_path(project_root: Path) -> Path:
    """Where the owner's agent settings live: Docs/Reports/agent_settings.json.

    The same place as core/paths.ps1 (DataMap settings), DECISIONS 052.
    """
    return project_root.joinpath(*SETTINGS_FILE)


def read_agent_settings(path: Path, policy_analyze_model: str = "opus") -> AgentSettings:
    """The settings from path, or the defaults when the file is missing or not valid JSON."""
    defaults = AgentSettings(analyze_model=policy_analyze_model)
    if not path.exists():
        return defaults
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return defaults
    if not isinstance(data, dict):
        return defaults
    analyzers = data.get("analyzers", defaults.analyzers)
    analyze = data.get("analyze_model")
    analyze_set = analyze in MODEL_ORDER
    merge_mode = data.get("merge_mode")
    base = data.get("base_branch")
    release = data.get("release_branch")
    release_set = (
        release if isinstance(release, str) and _BRANCH_OR_EMPTY.fullmatch(release) else defaults.release_branch
    )
    target = data.get("merge_target")
    target_branch = ""
    if target in MERGE_TARGETS:
        merge_target = str(target)
        branch_value = data.get("target_branch")
        if isinstance(branch_value, str) and _BRANCH_OR_EMPTY.fullmatch(branch_value):
            target_branch = branch_value
    elif release_set == "":
        merge_target = "batch"
    elif release_set != "master":
        merge_target, target_branch = "branch", release_set
    else:
        merge_target = defaults.merge_target
    push = data.get("push_after_complete")
    agent = data.get("merge_agent")
    return AgentSettings(
        auto_approve_small=data.get("auto_approve_small") is True,
        analyzers=analyzers
        if isinstance(analyzers, int) and not isinstance(analyzers, bool) and 1 <= analyzers <= 4
        else defaults.analyzers,
        analyze_model=str(analyze) if analyze_set else policy_analyze_model,
        analyze_set=analyze_set,
        merge_mode=merge_mode if merge_mode in MERGE_MODES else defaults.merge_mode,
        base_branch=base if isinstance(base, str) and _BRANCH.fullmatch(base) else "",
        release_branch=release_branch_of(merge_target, target_branch),
        push_after_complete=push if isinstance(push, bool) else defaults.push_after_complete,
        merge_agent=agent if isinstance(agent, bool) else defaults.merge_agent,
        merge_target=merge_target,
        target_branch=target_branch,
    )


def haiku_analysis_check(path: Path, policy_analyze_model: str = "opus") -> Callable[[str], bool]:
    """A predicate for the tick's week exception (DECISIONS 062, 065): true for an analyze-<id> job when the
    analyst model in the settings file is haiku. The file is read on every call, so a change applies at once."""

    def check(job: str) -> bool:
        return job.startswith("analyze-") and read_agent_settings(path, policy_analyze_model).analyze_model == "haiku"

    return check
