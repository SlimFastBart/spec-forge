"""Scenario documents: id, parameter types, validation and file text (DECISIONS 073).

Port of Test-ScenarioId, Get-ScParamError, Test-ScenarioDoc and Format-ScenarioJson (core/scenario_lib.ps1)."""

from typing import Any

import pytest

from spec_forge.scenarios import format_scenario_json, param_error, scenario_doc_problems, scenario_id_ok

CAT: dict[str, Any] = {
    "steps": [
        {"name": "wait", "params": [{"name": "seconds", "type": "number"}]},
        {
            "name": "press",
            "params": [
                {"name": "key", "type": "enum", "choices": ["a", "b"]},
                {"name": "times", "type": "int"},
                {"name": "ids", "type": "int list"},
                {"name": "on", "type": "bool"},
                {"name": "val", "type": "any"},
                {"name": "label", "type": "text"},
            ],
        },
        {"name": "screenshot", "params": []},
    ]
}


@pytest.mark.parametrize(
    ("value", "ok"),
    [("jump", True), ("a-1", True), ("A", False), ("-a", False), ("", False), ("a" * 61, False), ("a" * 60, True)],
)
def test_scenario_ids(value: str, ok: bool) -> None:
    assert scenario_id_ok(value) is ok


@pytest.mark.parametrize(
    ("ptype", "value", "message"),
    [
        ("int", 3, ""),
        ("int", 3.0, ""),
        ("int", 3.5, "must be a whole number"),
        ("int", True, "must be a whole number"),
        ("number", 1.5, ""),
        ("number", "1", "must be a number"),
        ("number", True, "must be a number"),
        ("bool", True, ""),
        ("bool", 1, "must be true or false"),
        ("int list", [1, 2], ""),
        ("int list", "12", "must be a list of whole numbers"),
        ("int list", [1, "x"], "must be a list of whole numbers"),
        ("any", "x", ""),
        ("any", 2, ""),
        ("any", [1], "must be a number, text or true/false"),
        ("text", "x", ""),
        ("text", 1, "must be text"),
        ("text", "x" * 501, "is too long (max 500)"),
    ],
)
def test_param_errors(ptype: str, value: object, message: str) -> None:
    assert param_error({"type": ptype}, value) == message


def test_enum_params_name_the_choices() -> None:
    p = {"type": "enum", "choices": ["a", "b"]}
    assert (
        param_error(p, "a") == ""
        and param_error(p, "c") == "must be one of: a, b"
        and param_error(p, 1) == "must be one of: a, b"
    )


def doc(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "jump",
        "title": "T",
        "tracker": "c05",
        "tags": ["x"],
        "steps": [{"do": "wait", "seconds": 1}],
    }
    base.update(changes)
    return base


def test_a_valid_document_has_no_problems() -> None:
    assert scenario_doc_problems(doc(), CAT) == []


def test_header_problems() -> None:
    assert scenario_doc_problems(doc(id="Bad"), CAT) == ["id: use a-z, 0-9 and - (max 60 chars)"]
    assert scenario_doc_problems(doc(title="x" * 201), CAT) == ["title: text, max 200 chars"]
    assert scenario_doc_problems(doc(tracker="zz"), CAT) == ["tracker: an item id like c05, or empty"]
    assert scenario_doc_problems(doc(tracker=""), CAT) == []
    assert scenario_doc_problems(doc(tags=["a"] * 11), CAT) == ["tags: at most 10"]
    assert scenario_doc_problems(doc(tags=["Bad"]), CAT) == ["tag 'Bad': use a-z, 0-9 and -"]


def test_step_problems() -> None:
    assert scenario_doc_problems(doc(steps=[]), CAT) == ["steps: at least one step"]
    assert scenario_doc_problems(doc(steps=[{"do": "wait"}] * 201), CAT) == ["steps: at most 200"]
    assert scenario_doc_problems(doc(steps=[{"do": "nope"}]), CAT) == ["step 1: unknown step 'nope'"]
    assert scenario_doc_problems(doc(steps=[{"do": "wait", "frames": 1}]), CAT) == [
        "step 1 (wait): unknown param 'frames'"
    ]
    assert scenario_doc_problems(doc(steps=[{"do": "wait", "seconds": "x"}]), CAT) == [
        "step 1 (wait): 'seconds' must be a number"
    ]


def test_file_text_orders_params_by_the_catalogue() -> None:
    document = doc(steps=[{"do": "press", "times": 2, "key": "a", "ids": (1, 2)}, {"do": "screenshot"}])
    assert format_scenario_json(document, CAT) == (
        '{\n  "id": "jump",\n  "title": "T",\n  "tracker": "c05",\n  "tags": ["x"],\n  "steps": [\n'
        '    {"do": "press", "key": "a", "times": 2, "ids": [1,2]},\n    {"do": "screenshot"}\n  ]\n}\n'
    )
