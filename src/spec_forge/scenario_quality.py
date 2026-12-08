"""The test author's quality rules for a scenario (DECISIONS 074).

Port of Get-SpecInterfaceItems, Get-SpecInterface, Get-SpecNamedPaths, Get-SpecInterfaceProblems, Get-ClosestName,
Format-StepTable, Get-StepParamProblems and Test-ScenarioQuality (core/testauthor_lib.ps1). The step catalogue is a
dict: steps (name, command, kind, params), statePaths and events.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from spec_forge.scenarios import param_error

MAX_WAIT_SECONDS = 30
_BARE_NAME = re.compile(r"[\w.\[\]-]+")
_INTERFACE_LINE = re.compile(r"^\s*(?:[-*]\s*)?Interface:\s*(.*)$")
_BULLET = re.compile(r"^\s*[-*]\s+(.+)$")
_NAMED_PATH = re.compile(r"`([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*|\[\d+\])+)`")
_FILE_NAME = re.compile(r"\.(cs|md|tres|tscn|json|ps1|png|txt|tsv|gd|bat|log|cfg|csproj|sln)$")
_QUIET = ("wait", "WaitFor", "screenshot", "ScreenshotSeries", "SaveScenario")
_SHOTS = ("screenshot", "ScreenshotSeries")


def spec_interface_items(spec_text: str) -> list[str]:
    """Every Interface item as written (the part before ' - ', backticks stripped; commas inside brackets do not
    split). Items come from the Interface line and the bullet lines right below it."""
    out: list[str] = []
    lines = re.split(r"\r?\n", spec_text)
    for index, line in enumerate(lines):
        match = _INTERFACE_LINE.match(line)
        if match is None:
            continue
        parts = re.split(r",(?![^()]*\))", match.group(1))
        for follow in lines[index + 1 :]:
            bullet = _BULLET.match(follow)
            if bullet is None:
                break
            parts.append(bullet.group(1))
        for part in parts:
            item = re.split(r"\s+-\s+", part)[0].strip().strip("`").strip()
            if item and item not in out:
                out.append(item)
    return out


def spec_interface(spec_text: str) -> list[str]:
    return [item for item in spec_interface_items(spec_text) if _BARE_NAME.fullmatch(item)]


def spec_named_paths(spec_text: str) -> list[str]:
    """The dotted state paths the spec names in backticks, file names left out."""
    out: list[str] = []
    for match in _NAMED_PATH.finditer(spec_text):
        path = match.group(1)
        if not _FILE_NAME.search(path) and path not in out:
            out.append(path)
    return out


def spec_interface_problems(spec_text: str) -> list[str]:
    return [
        f"spec Interface item is not a bare name: {item}"
        for item in spec_interface_items(spec_text)
        if not _BARE_NAME.fullmatch(item)
    ]


def closest_name(word: str, names: Sequence[str]) -> str:
    """The name closest to the word (Levenshtein distance, case-insensitive; the first on a tie)."""
    best, best_distance = "", 1 << 30
    a = word.lower()
    for candidate in names:
        b = candidate.lower()
        previous = list(range(len(b) + 1))
        for i in range(1, len(a) + 1):
            current = [i] + [0] * len(b)
            for j in range(1, len(b) + 1):
                current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (a[i - 1] != b[j - 1]))
            previous = current
        if previous[len(b)] < best_distance:
            best, best_distance = candidate, previous[len(b)]
    return best


def format_step_table(cat: Mapping[str, Any]) -> str:
    """The author brief's registry table: one row per step with its parameters (name, type, required)."""
    table = "| step | parameters |\n|---|---|\n"
    for definition in cat.get("steps", []):
        params = [
            f"{p['name']} ({p.get('type', '')}{', required' if p.get('required') else ''})"
            for p in definition.get("params") or []
        ]
        table += f"| {definition['name']} | {', '.join(params) if params else '-'} |\n"
    return table


def step_param_problems(step: Mapping[str, Any], definition: Mapping[str, Any], number: int) -> list[str]:
    """The registry problems of one step: unknown parameter (with the valid list and the closest name), wrong value
    type, missing required parameter, a wait over MAX_WAIT_SECONDS. A definition without 'params' skips the
    parameter checks."""
    out: list[str] = []
    name = str(definition.get("name", ""))
    if "params" in definition:
        params = list(definition["params"] or [])
        names = [str(p["name"]) for p in params]
        for key, value in step.items():
            if key == "do":
                continue
            match = next((p for p in params if str(p["name"]) == key), None)
            if match is None:
                valid = (
                    f"valid: {', '.join(names)}; did you mean `{closest_name(key, names)}`?"
                    if names
                    else f"`{name}` takes no parameters"
                )
                out.append(f"step {number} ({name}): `{key}` is not a parameter of `{name}`; {valid}")
                continue
            message = param_error(match, value)
            if message:
                shown = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                out.append(f"step {number} ({name}): `{key}` {message} (type {match.get('type')}, got {shown})")
        for param in params:
            if param.get("required") and step.get(str(param["name"])) is None:
                out.append(f"step {number} ({name}): required parameter `{param['name']}` is missing")
    seconds: float | None = None
    try:
        if name == "wait":
            if step.get("seconds") is not None:
                seconds = float(step["seconds"])
            elif step.get("frames") is not None:
                seconds = float(step["frames"]) / 60
        elif name == "WaitFor" and step.get("seconds") is not None:
            seconds = float(step["seconds"])
    except (TypeError, ValueError):
        seconds = None
    if seconds is not None and seconds > MAX_WAIT_SECONDS:
        out.append(
            f"step {number} ({name}): waits {seconds:g} s, longer than {MAX_WAIT_SECONDS} s: a scenario must fail "
            "fast on the unchanged program; use the shortest wait the feature needs"
        )
    return out


def scenario_quality(
    json_text: str,
    cat: Mapping[str, Any],
    spec_text: str = "",
    visible: bool = False,
    other_ids: Sequence[str] = (),
) -> list[str]:
    """[] when the scenario is good, else one text per problem. visible: the test plan marks a criterion visible, so
    each new expected state after a state-changing step needs a screenshot in that segment. Interface items of the
    spec count as known steps, state paths and events; when the spec lists any, one expect must read one of them."""
    try:
        doc = json.loads(json_text)
    except json.JSONDecodeError:
        return ["does not parse as JSON"]
    if not isinstance(doc, dict) or not doc.get("steps"):
        return ["no steps"]
    errors: list[str] = []
    iface = spec_interface(spec_text)
    if not doc.get("id"):
        errors.append("no id")
    elif str(doc["id"]) in other_ids:
        errors.append(f"id {doc['id']} is not unique")
    known: dict[str, Mapping[str, Any]] = {}
    for definition in cat.get("steps", []):
        known[str(definition["name"])] = definition
        if definition.get("command"):
            known[str(definition["command"])] = definition
    state_paths = list(cat.get("statePaths", []))
    events = list(cat.get("events", []))
    named = [re.sub(r"\[\d+\]", "[n]", path) for path in spec_named_paths(spec_text)]
    asserts = 0
    new_state = False
    seen: set[str] = set()
    state = {"act": 0, "new": 0, "shot": False, "do": ""}
    shot_errors: list[str] = []

    def close() -> None:
        if visible and state["new"] and not state["shot"]:
            act, new, do = state["act"], state["new"], state["do"]
            shot_errors.append(
                f"step {new}: no screenshot after the visible change of step {act}: step {act} (`{do}`) changes "
                f'what is visible and step {new} expects the new state; add `{{"do": "screenshot", "tag": '
                f'"after-step-{act}"}}` right after step {new}, before the next action step'
            )

    for number, step in enumerate(doc["steps"], start=1):
        do = str(step.get("do", ""))
        definition = known.get(do)
        if definition is None:
            if do not in iface:
                errors.append(f"step {number}: unknown step '{do}'")
            continue
        name = str(definition["name"])
        errors.extend(step_param_problems(step, definition, number))
        if definition.get("kind") != "expect" and name not in _QUIET:
            close()
            state.update(act=number, do=do, new=0, shot=False)
            continue
        if name in _SHOTS:
            state["shot"] = True
            continue
        if name == "expect":
            asserts += 1
            path = str(step.get("path") or "")
            normal = re.sub(r"\[\d+\]", "[n]", path)
            is_new = bool(path) and normal not in state_paths and normal in named
            if path and normal not in state_paths and path not in iface and not is_new:
                errors.append(
                    f"step {number}: unknown state path '{path}' (use one from the step catalogue, or the spec must "
                    "name the new path in backticks or under Interface:)"
                )
            if path in iface or is_new:
                new_state = True
            key = path + "|" + ",".join(f"{k}={step.get(k, '')}" for k in ("eq", "lt", "gt", "approx"))
        elif name == "expect_event":
            asserts += 1
            event = str(step.get("event") or "")
            if event and event not in events and event not in iface:
                errors.append(f"step {number}: unknown event '{event}'")
            if event in iface:
                new_state = True
            key = f"event|{event}|{step.get('count', '')}"
        else:
            continue
        if key not in seen:
            seen.add(key)
            if not state["new"]:
                state["new"] = number
    close()
    if asserts == 0:
        errors.append("no expect or expect_event step besides expect_no_error")
    elif iface and not new_state:
        errors.append(f"no expect on the new state (Interface: {', '.join(iface)})")
    return errors + shot_errors
