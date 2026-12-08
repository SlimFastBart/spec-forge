"""The red gate checks of the test author step (DECISIONS 112): quality of each scenario file and its run at base.

`make_red_check` returns the `check(files)` that run_author and scenario_revision take: for each scenario file the
quality problems (when a step catalogue is known) and the result of running it on the unchanged program, with one
automatic retry for a crash-like run. The run itself is injected (`run_base(file) -> output lines`): it is the
project's scenario tool, which must print `SCENARIO PASS <id>` or `SCENARIO FAIL <id> events <hash> steps N/M`.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import Any

from spec_forge.red_gate import RedItem, plan_visible, run_with_retry, scenario_feasibility
from spec_forge.scenario_quality import scenario_quality


def make_red_check(
    root: Path,
    num: str,
    settings: Any,
    spec_text: str,
    catalogue: Mapping[str, Any],
    run_base: Callable[[str], Sequence[str]],
    plan_text: str = "",
) -> Callable[[Sequence[str]], list[RedItem]]:
    """The red gate items of the scenario files written. Quality is checked only with a non-empty step catalogue.
    A failure at base that is an unreachable precondition becomes a problem (scenario_feasibility)."""
    visible = any(value == "yes" for value in plan_visible(plan_text).values())

    def check(files: Sequence[str]) -> list[RedItem]:
        items: list[RedItem] = []
        ids: list[str] = []
        for file in files:
            text = (root / file).read_text(encoding="utf-8")
            try:
                parsed = json.loads(text)
                scenario_id = str(parsed.get("id", "")) if isinstance(parsed, dict) else ""
            except json.JSONDecodeError:
                scenario_id = ""
            problems = scenario_quality(text, catalogue, spec_text, visible, ids) if catalogue else []
            if scenario_id:
                ids.append(scenario_id)
            result = run_with_retry(scenario_id or Path(file).stem, partial(run_base, file), text)
            if result.result == "FAIL":
                reason = scenario_feasibility(text, spec_text, result.line)
                if reason:
                    problems = [*problems, reason]
            items.append(
                RedItem(
                    id=scenario_id or Path(file).stem,
                    problems=problems,
                    result=result.result,
                    base=result.base,
                    kind=result.kind,
                    first=result.first,
                    file=file,
                )
            )
        return items

    return check
