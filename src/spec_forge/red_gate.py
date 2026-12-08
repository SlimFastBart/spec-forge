"""The red gate of the test author: plan checks, reading a scenario run, retry, feasibility, decision (DECISIONS 075).

Port of Get-PlanVisible, Get-SpecCriteria, Get-PlanProblems, Get-AuthorFailLine, Get-ScenarioRunResult,
Invoke-ScenarioRunWithRetry, Get-BaseRunLine, Get-FailStep, Get-ScenarioFeasibility and Get-RedGateDecision
(core/testauthor_lib.ps1). PowerShell's -match is case-insensitive, and so are the patterns here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from spec_forge.scenario_quality import MAX_WAIT_SECONDS

RED_GATE_PASS_LINE = "scenario passes on the unchanged game: it must fail until the feature exists"
RED_GATE_STOP_NOTE = "test author failed: scenario passes at base"
NEED_FILE_LINE = (
    "your answer MUST contain a corrected scenario file block. If you believe a rejection is wrong, write your "
    "objection in the test plan under `## Objection` and still return your best scenario file; never answer with "
    "the plan only"
)
_BASE_FAIL = re.compile(r"^(?!SCENARIO|VERIFY)[A-Z][A-Z0-9-]*: FAIL", re.IGNORECASE)
_CRASH = re.compile(r"Fatal|0xC0000005|Unhandled|crash|already running|Failed to", re.IGNORECASE)
_I = re.IGNORECASE


@dataclass
class RunResult:
    result: str
    line: str
    first: str
    base: bool = False
    kind: str = ""
    retry: bool = False
    attempts: int = 0
    output: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RedItem:
    id: str
    problems: Sequence[str] = ()
    result: str = ""
    base: bool = False
    kind: str = ""
    first: str = ""
    file: str = ""
    tip: bool = False


@dataclass(frozen=True)
class GateDecision:
    action: str
    line: str = ""
    note: str = ""


def plan_visible(plan_text: str) -> dict[str, str]:
    """Criterion number to 'yes' or 'no' from the plan lines that carry 'visible: yes|no' (table row or bullet)."""
    pattern = re.compile(r"^\s*(?:\||[-*])\s*C?(\d+)\b[^\r\n]*?\bvisible:\s*(yes|no)\b", re.MULTILINE | _I)
    return {m.group(1): m.group(2).lower() for m in pattern.finditer(plan_text)}


def spec_criteria(spec_text: str) -> list[str]:
    section = re.search(r"(?ms)^##\s+Acceptance criteria[^\n]*\n(.*?)(?=^##\s|\Z)", spec_text)
    return re.findall(r"(?m)^\s*(\d+)\.\s", section.group(1)) if section else []


def plan_problems(spec_text: str, plan_text: str) -> list[str]:
    """'no test plan written', or one line per criterion that the plan does not mention."""
    if not plan_text.strip():
        return ["no test plan written"]
    have = set(re.findall(r"^\s*(?:\||[-*])\s*C?(\d+)\b", plan_text, re.MULTILINE | _I))
    return [f"test plan misses criterion {n}" for n in spec_criteria(spec_text) if n not in have]


def author_fail_line(lines: Sequence[str], author_text: str) -> str:
    """The first output line that is the author's mistake: an unknown parameter or step whose quoted name occurs as
    a JSON string in the author's file. '' when none."""
    if not author_text:
        return ""
    for line in lines:
        match = re.search(r"unknown (?:parameter|param|step) [\\\"'`]*([\w.-]+)", line, _I)
        if match and f'"{match.group(1)}"' in author_text:
            return line.strip()
    return ""


def scenario_run_result(scenario_id: str, lines: Sequence[str], author_text: str = "") -> RunResult:
    """The result of one run from the run tool's output: PASS, FAIL (a 'SCENARIO FAIL <id>' line) or BROKEN (no
    result line: a malformed file, an unknown step, a crash; never red)."""
    ls = [line.strip() for line in lines if line.strip()]
    rx = re.escape(scenario_id)
    fail = [ln for ln in ls if re.match(rf"^SCENARIO FAIL {rx}(\s|$)", ln, _I)]
    passed = [ln for ln in ls if re.match(rf"^SCENARIO PASS {rx}(\s|$)", ln, _I)]
    over = [ln for ln in ls if re.match(r"^SCENARIO(-WINDOWED)?: FAIL", ln, _I)]
    if fail:
        why = next((ln for ln in ls if re.search(r"^(STEP|EXPECT)\b.*FAIL|^INTEGRATION FAIL", ln, _I)), fail[0])
        return RunResult("FAIL", fail[0], why)
    if passed and not over:
        return RunResult("PASS", passed[0], "")
    if passed:
        return RunResult("FAIL", over[0], over[0])
    candidates = [ln for ln in ls if re.search(r"^INTEGRATION FAIL|FormatException", ln, _I)]
    candidates += [ln for ln in ls if re.match(r"^SCENARIO", ln, _I)]
    own = [ln for ln in ls if not ln.startswith("RUNLOG ")]
    not_ours = not any(re.search(rf"{rx}|FormatException", ln, _I) for ln in own)
    base_fail = next((ln for ln in own if _BASE_FAIL.match(ln)), "")
    log = [ln[7:].strip() for ln in ls if ln.startswith("RUNLOG ") and ln[7:].strip()][:5]
    excerpt = " / ".join(log) if log else "the run tool printed no game log lines"
    mine = author_fail_line(own, author_text)
    watchdog = next((re.sub(r"^RUNLOG\s+", "", ln) for ln in ls if re.search("watchdog", ln, _I)), "")
    step_lines = [s for s in (re.sub(r"^RUNLOG\s+", "", ln) for ln in ls) if re.match(r"^STEP\b", s, _I)]
    step_text = step_lines[-1] if step_lines else "no STEP line (it never finished step 1)"
    watchdog_text = (
        f"scenario did not finish within the watchdog ({watchdog}); it was waiting at {step_text}; use the shortest "
        f"wait the feature needs (at most {MAX_WAIT_SECONDS} s)"
        if watchdog
        else ""
    )
    kind = "broken"
    if not_ours:
        if mine:
            kind = "author"
        elif base_fail:
            kind = "base"
        elif watchdog:
            kind = "watchdog"
        elif any("timeout" in ln.lower() for ln in over):
            kind = "timeout"
        elif any(_CRASH.search(ln) for ln in log):
            kind = "crash"
        else:
            kind = "nooutput"
    failed_test = next((m.group(1) for ln in ls if (m := re.match(r"^Failed (\S+)", ln, _I))), "")
    if kind == "author":
        text = f"a test fails on your scenario file{f' ({failed_test})' if failed_test else ''}: {mine}"
        text += f"; also: {watchdog_text}" if watchdog_text else ""
    elif kind == "watchdog":
        text = watchdog_text
    elif kind == "base":
        text = base_fail
    elif kind == "timeout":
        text = f"scenario run timed out: {excerpt}"
    elif kind == "crash":
        text = f"scenario run crashed: {excerpt}"
    elif kind == "nooutput":
        text = f"scenario run produced no output: {excerpt}"
    else:
        text = candidates[0] if candidates else "no SCENARIO line in the output"
    return RunResult(
        "BROKEN",
        f"SCENARIO BROKEN {scenario_id}",
        text,
        base=kind == "base",
        kind=kind,
        retry=kind in ("nooutput", "crash"),
    )


def run_with_retry(scenario_id: str, runner: Callable[[], Sequence[str]], author_text: str = "") -> RunResult:
    """One run with one automatic retry for a crash-like result (no output, crash). Returns the last result with
    the attempts and every line of both runs."""
    output = [str(line) for line in runner()]
    result = scenario_run_result(scenario_id, output, author_text)
    result.attempts = 1
    if result.retry:
        more = [str(line) for line in runner()]
        output += ["--- retry ---", *more]
        again = scenario_run_result(scenario_id, more, author_text)
        again.attempts = 2
        if again.result == "BROKEN" and again.kind == result.kind:
            again.first = f"{again.first} (also on the retry)"
        result = again
    result.output = output
    return result


def base_run_line(runs_text: str, scenario_id: str) -> str:
    """The result line of the last '<time> base <id>:' run in a runs file ('' when none)."""
    last = ""
    pattern = re.compile(rf"^\S+ base {re.escape(scenario_id)}: (.*?)(?: \| .*)?$", _I)
    for line in re.split(r"\r?\n", runs_text):
        match = pattern.match(line)
        if match:
            last = match.group(1)
    return last


def fail_step(line: str) -> tuple[int, str]:
    """The failing step number and the event hash of a 'SCENARIO FAIL <id> events <hash> steps N/M' line (0 = none)."""
    step = re.search(r"\bsteps (\d+)/\d+", line, _I)
    digest = re.search(r"\bevents (\S+)", line, _I)
    return (int(step.group(1)) if step else 0, digest.group(1) if digest else "")


def scenario_feasibility(json_text: str, spec_text: str, base_line: str, tip_line: str = "") -> str:
    """'' when a red scenario is feasible. The same failing step and event hash before and after the feature is an
    unreachable precondition. At base only: a failure at a count threshold (min, gt, lt) on an event or path the spec
    never names is a precondition, not the new behaviour."""
    step_no, digest = fail_step(base_line)
    if not re.match(r"^\s*SCENARIO FAIL ", base_line, _I) or not step_no:
        return ""
    if tip_line:
        tip_step, tip_digest = fail_step(tip_line)
        if re.match(r"^\s*SCENARIO FAIL ", tip_line, _I) and tip_step == step_no and tip_digest == digest:
            return (
                f"step {step_no}: unreachable precondition: it fails identically before and after the feature "
                f"(events {digest}), so the scenario never reaches the new behaviour"
            )
        return ""
    try:
        steps = json.loads(json_text).get("steps", [])
    except (json.JSONDecodeError, AttributeError):
        return ""
    if not isinstance(steps, list) or step_no > len(steps) or not isinstance(steps[step_no - 1], dict):
        return ""
    step = steps[step_no - 1]
    what = (
        str(step.get("event", ""))
        if step.get("do") == "expect_event"
        else str(step.get("path", ""))
        if step.get("do") == "expect"
        else ""
    )
    count_key = next((k for k in ("min", "gt", "lt") if step.get(k) is not None), "")
    if not what or not count_key:
        return ""
    if re.search(r"(?<![\w.])" + re.escape(what) + r"(?!\w)", spec_text, _I):
        return ""
    return (
        f"step {step_no}: unreachable precondition: on the unchanged program it fails at "
        f"`{step.get('do')} {what} {count_key} {step[count_key]}`, a count the spec does not name, before any step "
        "that checks the new behaviour; a precondition that fails without the feature fails with it too. Make the "
        "setup reach it (more time, nearer enemies, a lower count) so the scenario fails at the expect on the new "
        "behaviour"
    )


def red_gate_decision(
    items: Sequence[RedItem],
    attempt: int,
    plan_problem_lines: Sequence[str] = (),
    max: int = 2,  # noqa: A002
) -> GateDecision:
    """accept, retry (the line goes back to the author) or stop (the note goes to the QUEUE row). A red base is
    never sent to the author; a no-output, crash or timeout run stops with its log excerpt; an item that ran on the
    task tip (a revision) may pass."""
    red = [i for i in items if i.base]
    if red:
        return GateDecision("stop", note=f"base not green: {red[0].first}")
    down = [i for i in items if i.kind in ("nooutput", "crash", "timeout")]
    if down:
        return GateDecision("stop", note=f"scenario {down[0].id}: {down[0].first}")
    why: list[str] = []
    if not items:
        why.append(f"no scenario file written: {NEED_FILE_LINE}")
    for entry in items:
        label = f"scenario {entry.id} ({entry.file})" if entry.file else f"scenario {entry.id}"
        why += [f"{label}: {problem}" for problem in entry.problems]
        if entry.result == "BROKEN":
            why.append(f"{label} did not run at base: {entry.first}")
    why += list(plan_problem_lines)
    passes = [i.id for i in items if i.result == "PASS" and not i.tip]
    if why:
        if attempt < max:
            return GateDecision("retry", line="\n".join(why))
        return GateDecision("stop", note=f"test author failed: {why[0]}")
    if passes:
        if attempt < max:
            return GateDecision("retry", line=f"{RED_GATE_PASS_LINE} ({', '.join(passes)})")
        return GateDecision("stop", note=RED_GATE_STOP_NOTE)
    return GateDecision("accept")
