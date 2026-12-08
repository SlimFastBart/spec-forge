"""The red gate: plan checks, reading a scenario run, retry, feasibility and the gate decision (DECISIONS 075).

Port of Get-PlanVisible, Get-SpecCriteria, Get-PlanProblems, Get-AuthorFailLine, Get-ScenarioRunResult,
Invoke-ScenarioRunWithRetry, Get-BaseRunLine, Get-FailStep, Get-ScenarioFeasibility and Get-RedGateDecision
(core/testauthor_lib.ps1)."""

import json

from spec_forge.red_gate import (
    NEED_FILE_LINE,
    RED_GATE_PASS_LINE,
    RED_GATE_STOP_NOTE,
    RedItem,
    author_fail_line,
    base_run_line,
    fail_step,
    plan_problems,
    plan_visible,
    red_gate_decision,
    run_with_retry,
    scenario_feasibility,
    scenario_run_result,
    spec_criteria,
)

SPEC = "# T\n\n## Acceptance criteria\n\n1. it jumps\n2. it lands\n\n## Notes\n\n3. not a criterion\n"


def test_plan_visible_reads_table_rows_and_bullets() -> None:
    plan = "| 1 | jump | visible: yes |\n- C2: lands visible: no\nnoise visible: yes\n"
    assert plan_visible(plan) == {"1": "yes", "2": "no"}


def test_spec_criteria_and_plan_problems() -> None:
    assert spec_criteria(SPEC) == ["1", "2"]
    assert plan_problems(SPEC, "  ") == ["no test plan written"]
    assert plan_problems(SPEC, "| 1 | jump |\n") == ["test plan misses criterion 2"]
    assert plan_problems(SPEC, "| 1 | a |\n- 2: b\n") == []


def test_the_authors_mistake_is_found_when_its_name_is_in_the_file() -> None:
    lines = ["Failed Registry", 'unknown parameter "contains" in step 3']
    assert author_fail_line(lines, '{"contains": 1}') == 'unknown parameter "contains" in step 3'
    assert author_fail_line(lines, '{"other": 1}') == "" and author_fail_line(lines, "") == ""


def test_a_failing_scenario_is_red_with_its_first_failure() -> None:
    out = scenario_run_result("jump", ["STEP 2 FAIL expect hp", "SCENARIO FAIL jump steps 2/3 events abc"])
    assert (out.result, out.line, out.first) == (
        "FAIL",
        "SCENARIO FAIL jump steps 2/3 events abc",
        "STEP 2 FAIL expect hp",
    )


def test_a_pass_is_green_unless_the_overall_line_fails() -> None:
    assert scenario_run_result("jump", ["SCENARIO PASS jump"]).result == "PASS"
    over = scenario_run_result("jump", ["SCENARIO PASS jump", "SCENARIO: FAIL x"])
    assert (over.result, over.first) == ("FAIL", "SCENARIO: FAIL x")


def test_no_result_line_is_broken_with_a_kind() -> None:
    base = scenario_run_result("jump", ["BUILD: FAIL compile error"])
    assert (base.result, base.kind, base.base, base.first) == ("BROKEN", "base", True, "BUILD: FAIL compile error")
    mine = scenario_run_result("jump", ["Failed Registry", 'unknown step "fly"'], '{"do": "fly"}')
    assert mine.kind == "author" and mine.first == 'a test fails on your scenario file (Registry): unknown step "fly"'
    quiet = scenario_run_result("jump", ["RUNLOG started"])
    assert (quiet.kind, quiet.retry) == ("nooutput", True)
    assert quiet.first == "scenario run produced no output: started"
    crash = scenario_run_result("jump", ["RUNLOG Fatal error 0xC0000005"])
    assert (crash.kind, crash.retry) == ("crash", True)
    parse = scenario_run_result("jump", ["INTEGRATION FAIL FormatException bad json"])
    assert (parse.kind, parse.first) == ("broken", "INTEGRATION FAIL FormatException bad json")
    assert scenario_run_result("jump", []).kind == "nooutput"


def test_a_watchdog_names_the_step_it_waited_at() -> None:
    out = scenario_run_result("jump", ["RUNLOG STEP 4 wait", "RUNLOG watchdog 60s"])
    assert out.kind == "watchdog"
    assert out.first.startswith(
        "scenario did not finish within the watchdog (watchdog 60s); it was waiting at STEP 4 wait"
    )


def test_a_crash_is_retried_once_and_the_output_is_kept() -> None:
    runs = [["RUNLOG Fatal"], ["SCENARIO FAIL jump steps 1/2 events h"]]
    calls: list[int] = []

    def runner() -> list[str]:
        calls.append(1)
        return runs[len(calls) - 1]

    out = run_with_retry("jump", runner)
    assert (out.result, out.attempts) == ("FAIL", 2)
    assert out.output == ["RUNLOG Fatal", "--- retry ---", "SCENARIO FAIL jump steps 1/2 events h"]


def test_a_second_identical_crash_says_so() -> None:
    out = run_with_retry("jump", lambda: ["RUNLOG Fatal"])
    assert out.attempts == 2 and out.first.endswith("(also on the retry)")
    assert run_with_retry("jump", lambda: ["SCENARIO PASS jump"]).attempts == 1


def test_base_run_line_is_the_last_base_run() -> None:
    runs = (
        "t1 base jump: SCENARIO FAIL jump steps 1/2 | why\n"
        "t2 tip jump: SCENARIO PASS jump\n"
        "t3 base jump: SCENARIO PASS jump\n"
    )
    assert base_run_line(runs, "jump") == "SCENARIO PASS jump"
    assert base_run_line(runs, "other") == ""


def test_fail_step() -> None:
    assert fail_step("SCENARIO FAIL j events abc steps 3/9") == (3, "abc")
    assert fail_step("SCENARIO FAIL j") == (0, "")


def test_feasibility() -> None:
    doc = json.dumps({"steps": [{"do": "wait"}, {"do": "expect_event", "event": "boom", "min": 5}]})
    base = "SCENARIO FAIL j events h1 steps 2/2"
    assert scenario_feasibility(doc, "spec without it", "SCENARIO PASS j") == ""
    assert scenario_feasibility(doc, "spec names boom here", base) == ""
    reason = scenario_feasibility(doc, "spec", base)
    assert reason.startswith(
        "step 2: unreachable precondition: on the unchanged program it fails at `expect_event boom min 5`"
    )
    same = scenario_feasibility(doc, "spec", base, base)
    assert same.startswith(
        "step 2: unreachable precondition: it fails identically before and after the feature (events h1)"
    )
    assert scenario_feasibility(doc, "spec", base, "SCENARIO FAIL j events h2 steps 2/2") == ""
    assert scenario_feasibility("broken", "spec", base) == ""


def item(**changes: object) -> RedItem:
    return RedItem(id="a", **changes)  # type: ignore[arg-type]


def test_a_red_base_or_a_down_run_stops() -> None:
    assert red_gate_decision([item(base=True, first="BUILD: FAIL x")], 1).note == "base not green: BUILD: FAIL x"
    down = red_gate_decision([item(kind="crash", first="boom")], 1)
    assert (down.action, down.note) == ("stop", "scenario a: boom")


def test_problems_retry_then_stop() -> None:
    items = [item(problems=("no id",), file="a.json", result="FAIL")]
    first = red_gate_decision(items, 1, ["test plan misses criterion 2"])
    assert (first.action, first.line) == ("retry", "scenario a (a.json): no id\ntest plan misses criterion 2")
    last = red_gate_decision(items, 2, [])
    assert (last.action, last.note) == ("stop", "test author failed: scenario a (a.json): no id")
    assert red_gate_decision([], 1).line == f"no scenario file written: {NEED_FILE_LINE}"
    assert red_gate_decision([item(result="BROKEN", first="bad")], 1).line == "scenario a did not run at base: bad"


def test_a_scenario_that_passes_at_base_is_not_red() -> None:
    retry = red_gate_decision([item(result="PASS")], 1)
    assert (retry.action, retry.line) == ("retry", f"{RED_GATE_PASS_LINE} (a)")
    stop = red_gate_decision([item(result="PASS")], 3, max=3)
    assert (stop.action, stop.note) == ("stop", RED_GATE_STOP_NOTE)
    assert red_gate_decision([item(result="PASS", tip=True)], 1).action == "accept"
    assert red_gate_decision([item(result="FAIL")], 1).action == "accept"
