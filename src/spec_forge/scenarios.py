"""Scenario documents: id, parameter types, validation against the step catalogue, file text (DECISIONS 073).

Port of Test-ScenarioId, Get-ScParamError, Test-ScenarioDoc and Format-ScenarioJson (core/scenario_lib.ps1). The
catalogue is a dict {"steps": [{"name", "params": [{"name", "type", "choices", "required"}]}]}, as the adapter's
test run writes it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,59}")
_TRACKER = re.compile(r"([a-z]\d{2,3})?")
_TAG = re.compile(r"[a-z0-9-]{1,30}")
MAX_TEXT = 500


def scenario_id_ok(value: str) -> bool:
    return _ID.fullmatch(value) is not None


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value: object) -> bool:
    return (isinstance(value, int) and not isinstance(value, bool)) or (
        isinstance(value, float) and value == int(value)
    )


def param_error(param: Mapping[str, Any], value: object) -> str:
    """What is wrong with one parameter value for the catalogue type ('' = fine)."""
    kind = str(param.get("type", ""))
    if kind == "int":
        return "" if _is_int(value) else "must be a whole number"
    if kind == "number":
        return "" if _is_number(value) else "must be a number"
    if kind == "bool":
        return "" if isinstance(value, bool) else "must be true or false"
    if kind == "enum":
        choices = list(param.get("choices") or [])
        return "" if isinstance(value, str) and value in choices else "must be one of: " + ", ".join(choices)
    if kind == "int list":
        ok = isinstance(value, (list, tuple)) and all(_is_int(item) for item in value)
        return "" if ok else "must be a list of whole numbers"
    if kind == "any":
        return "" if _is_number(value) or isinstance(value, (str, bool)) else "must be a number, text or true/false"
    if not isinstance(value, str):
        return "must be text"
    return "is too long (max 500)" if len(value) > MAX_TEXT else ""


def scenario_doc_problems(doc: Mapping[str, Any], cat: Mapping[str, Any]) -> list[str]:
    """Every problem of a scenario document against the catalogue; [] means valid. Unknown steps and unknown
    parameters are refused."""
    errors: list[str] = []
    if not scenario_id_ok(str(doc.get("id", ""))):
        errors.append("id: use a-z, 0-9 and - (max 60 chars)")
    title = doc.get("title")
    if title is not None and (not isinstance(title, str) or len(title) > 200):
        errors.append("title: text, max 200 chars")
    tracker = doc.get("tracker")
    if tracker is not None and not _TRACKER.fullmatch(str(tracker)):
        errors.append("tracker: an item id like c05, or empty")
    tags = doc.get("tags")
    if tags is not None:
        items = list(tags) if isinstance(tags, (list, tuple)) else [tags]
        if len(items) > 10:
            errors.append("tags: at most 10")
        for tag in items:
            if not _TAG.fullmatch(str(tag)):
                errors.append(f"tag '{tag}': use a-z, 0-9 and -")
                break
    steps = list(doc.get("steps") or [])
    if not steps:
        errors.append("steps: at least one step")
    if len(steps) > 200:
        errors.append("steps: at most 200")
    definitions = {str(d.get("name")): d for d in cat.get("steps", [])}
    for number, step in enumerate(steps, start=1):
        name = str(step.get("do", ""))
        definition = definitions.get(name)
        if definition is None:
            errors.append(f"step {number}: unknown step '{name}'")
            continue
        params = {str(p.get("name")): p for p in definition.get("params") or []}
        for key, value in step.items():
            if key == "do":
                continue
            if key not in params:
                errors.append(f"step {number} ({name}): unknown param '{key}'")
                continue
            message = param_error(params[key], value)
            if message:
                errors.append(f"step {number} ({name}): '{key}' {message}")
    return errors


def _compact(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def format_scenario_json(doc: Mapping[str, Any], cat: Mapping[str, Any]) -> str:
    """The file text of a valid document: header keys, then one step per line (do first, parameters in catalogue
    order). LF, no BOM, a final newline."""
    definitions = {str(d.get("name")): d for d in cat.get("steps", [])}
    lines: list[str] = []
    for step in doc.get("steps") or []:
        definition = definitions[str(step.get("do", ""))]
        parts = [f'"do": {_compact(str(step.get("do", "")))}']
        for param in definition.get("params") or []:
            value = step.get(str(param["name"]))
            if value is not None:
                shown = list(value) if param.get("type") == "int list" else value
                parts.append(f"{_compact(str(param['name']))}: {_compact(shown)}")
        lines.append("    {" + ", ".join(parts) + "}")
    tags: Sequence[Any] = list(doc.get("tags") or [])
    tag_text = "[" + ", ".join(_compact(str(tag)) for tag in tags) + "]"
    return (
        "{\n"
        f'  "id": {_compact(str(doc.get("id", "")))},\n'
        f'  "title": {_compact(str(doc.get("title", "")))},\n'
        f'  "tracker": {_compact(str(doc.get("tracker", "")))},\n'
        f'  "tags": {tag_text},\n  "steps": [\n' + ",\n".join(lines) + "\n  ]\n}\n"
    )
