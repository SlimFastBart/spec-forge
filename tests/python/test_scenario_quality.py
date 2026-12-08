"""The test author's quality rules for a scenario (DECISIONS 074).

Port of Get-SpecInterfaceItems, Get-SpecInterface, Get-SpecNamedPaths, Get-SpecInterfaceProblems, Get-ClosestName,
Format-StepTable, Get-StepParamProblems and Test-ScenarioQuality (core/testauthor_lib.ps1)."""

import json
from typing import Any

from spec_forge.scenario_quality import (
    closest_name,
    format_step_table,
    scenario_quality,
    spec_interface,
    spec_interface_items,
    spec_interface_problems,
    spec_named_paths,
    step_param_problems,
)

CAT: dict[str, Any] = {
    "steps": [
        {"name": "wait", "kind": "action", "params": [{"name": "seconds", "type": "number"}]},
        {"name": "press", "kind": "action", "params": [{"name": "key", "type": "text", "required": True}]},
        {"name": "screenshot", "kind": "action", "params": [{"name": "tag", "type": "text"}]},
        {
            "name": "expect",
            "kind": "expect",
            "params": [{"name": "path", "type": "text"}, {"name": "eq", "type": "any"}],
        },
        {
            "name": "expect_event",
            "kind": "expect",
            "params": [{"name": "event", "type": "text"}, {"name": "count", "type": "int"}],
        },
        {"name": "expect_no_error", "kind": "expect", "params": []},
    ],
    "statePaths": ["player.hp", "map.crate[n].x"],
    "events": ["hit"],
}


def scenario(*steps: dict[str, Any], id: str = "jump") -> str:
    return json.dumps({"id": id, "steps": list(steps)})


def test_interface_items_are_read_from_the_line_and_the_bullets() -> None:
    spec = "x\nInterface: `Foo`, Bar(a, b) - does it, baz.qux\n- `Last` - desc\n\nmore\n"
    assert spec_interface_items(spec) == ["Foo", "Bar(a, b)", "baz.qux", "Last"]
    assert spec_interface(spec) == ["Foo", "baz.qux", "Last"]
    assert spec_interface_problems(spec) == ["spec Interface item is not a bare name: Bar(a, b)"]


def test_named_paths_skip_file_names() -> None:
    spec = "uses `map.crate_count`, `map.crate[0].x`, `notes.md`, `map.crate_count`"
    assert spec_named_paths(spec) == ["map.crate_count", "map.crate[0].x"]


def test_closest_name_and_the_step_table() -> None:
    assert closest_name("secnods", ["frames", "seconds"]) == "seconds"
    assert closest_name("x", []) == ""
    table = format_step_table(CAT)
    assert table.startswith("| step | parameters |\n|---|---|\n| wait | seconds (number) |\n")
    assert "| press | key (text, required) |\n" in table and "| expect_no_error | - |\n" in table


def test_step_parameter_problems() -> None:
    wait = CAT["steps"][0]
    assert step_param_problems({"do": "wait", "frames": 1}, wait, 2) == [
        "step 2 (wait): `frames` is not a parameter of `wait`; valid: seconds; did you mean `seconds`?"
    ]
    assert step_param_problems({"do": "wait", "seconds": "x"}, wait, 1) == [
        'step 1 (wait): `seconds` must be a number (type number, got "x")'
    ]
    assert step_param_problems({"do": "press"}, CAT["steps"][1], 3) == [
        "step 3 (press): required parameter `key` is missing"
    ]
    assert step_param_problems({"do": "wait", "seconds": 31}, wait, 1)[0].startswith("step 1 (wait): waits 31")
    assert step_param_problems({"do": "wait", "frames": 3000}, {"name": "wait"}, 1)[0].startswith(
        "step 1 (wait): waits 50"
    )
    assert step_param_problems({"do": "screenshot", "x": 1}, {"name": "screenshot", "params": []}, 1) == [
        "step 1 (screenshot): `x` is not a parameter of `screenshot`; `screenshot` takes no parameters"
    ]


def test_a_good_scenario_has_no_problems() -> None:
    text = scenario({"do": "wait", "seconds": 1}, {"do": "expect", "path": "player.hp", "eq": 5})
    assert scenario_quality(text, CAT) == []


def test_structure_problems() -> None:
    assert scenario_quality("nope", CAT) == ["does not parse as JSON"]
    assert scenario_quality(json.dumps({"id": "a"}), CAT) == ["no steps"]
    assert scenario_quality(json.dumps({"steps": [{"do": "expect_no_error"}]}), CAT)[0] == "no id"
    ok = scenario({"do": "expect", "path": "player.hp", "eq": 1}, id="dup")
    assert scenario_quality(ok, CAT, other_ids=["dup"]) == ["id dup is not unique"]
    assert scenario_quality(scenario({"do": "expect_no_error"}), CAT) == [
        "no expect or expect_event step besides expect_no_error"
    ]


def test_unknown_step_state_path_and_event() -> None:
    assert scenario_quality(scenario({"do": "fly"}), CAT)[0] == "step 1: unknown step 'fly'"
    bad_path = scenario_quality(scenario({"do": "expect", "path": "nope", "eq": 1}), CAT)
    assert bad_path[0].startswith("step 1: unknown state path 'nope'")
    bad_event = scenario_quality(scenario({"do": "expect_event", "event": "boom", "count": 1}), CAT)
    assert bad_event[0] == "step 1: unknown event 'boom'"
    assert scenario_quality(scenario({"do": "expect", "path": "map.crate[3].x", "eq": 1}), CAT) == []


def test_interface_items_count_as_known_and_need_an_expect_on_the_new_state() -> None:
    spec = "Interface: `Dash`, `player.dash`\n"
    only_old = scenario({"do": "expect", "path": "player.hp", "eq": 1})
    assert scenario_quality(only_old, CAT, spec) == ["no expect on the new state (Interface: Dash, player.dash)"]
    assert scenario_quality(scenario({"do": "Dash"}, {"do": "expect", "path": "player.dash", "eq": 1}), CAT, spec) == []


def test_a_spec_named_path_counts_as_new_state() -> None:
    spec = "The crate count lives in `map.crate_count`.\nInterface: `Dash`\n"
    text = scenario({"do": "expect", "path": "map.crate_count", "eq": 1})
    assert scenario_quality(text, CAT, spec) == []


def test_visible_changes_need_a_screenshot() -> None:
    steps: list[dict[str, Any]] = [{"do": "press", "key": "a"}, {"do": "expect", "path": "player.hp", "eq": 1}]
    problems = scenario_quality(scenario(*steps), CAT, visible=True)
    assert len(problems) == 1 and problems[0].startswith("step 2: no screenshot after the visible change of step 1")
    shot = [*steps, {"do": "screenshot", "tag": "t"}]
    assert scenario_quality(scenario(*shot), CAT, visible=True) == []
    assert scenario_quality(scenario(*steps), CAT, visible=False) == []
