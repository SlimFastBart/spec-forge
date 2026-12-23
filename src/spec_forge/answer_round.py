"""One round of answers to the review (DECISIONS 151): the author fixes or answers every finding, the tests run, a
second review looks at what is still open, and what a person has to decide goes to the top of the report.

The rules and the instructions come from the merge-jury project, where they were measured. The step is off unless the
session file has an `answers` object. The sessions, the verify step and the commit are injected. Nothing is undone: the
author's work is a commit of its own on the job's branch.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from spec_forge.job_review import job_base
from spec_forge.review import ReviewOutcome, final_result_text

MAX_AUTHOR_SESSIONS = 2  # the second one only when the tests fail
TAIL = 4000  # characters of failed test output the author gets
SECOND = "-2"  # suffix of the files of the second review
ACTIONS = ("fixed", "rejected", "blocked")

FINDINGS_FORMAT = """
## List of findings (required)
After the review, end your final message with one json code block that lists every finding, blocking ones and notes,
also when the verdict is PASS. The author gets this list and must answer each entry; what is only in the prose is lost.
```json
{"findings": [{"file": "path from the project root", "line": 12, "severity": "block",
  "claim": "what is wrong, in one sentence", "evidence": "why, with the place in the code"}]}
```
Use severity block for a problem that must be fixed before the merge and note for anything else. Use null for line when
no single line fits. Use an empty list when there is nothing to report. The first line of the message stays the verdict.
"""

AUTHOR_TEXT = """You are the author of this change. A reviewer who has not talked to you read it before the merge. The
findings are below, blocking ones and notes. Nobody is watching: do not ask questions.

Go through the findings one by one. Check each in the code before you act; the reviewer can be wrong.
- `fixed`: the finding is right and you may fix it. Fix it with the smallest change that solves it, and add or adjust a
  test when the project has tests for that code. A small fix is not a reason to skip it, and neither is the word note.
- `rejected`: only for a finding that is wrong or only taste. Change nothing and say why, with the place in the code or
  the sentence of the spec.
- `blocked`: the finding holds or probably holds, and you may not or cannot fix it here, because the spec asks for the
  criticised thing, the fix is outside the scope of the task, or it needs a command that you cannot run. Say why and
  what a person has to decide.

A finding that is right about the behaviour is never `rejected` with the reason that the spec asks for it: that is
`blocked`, with the sentence of the spec and what a person has to decide.

Do not change anything that no finding is about. Do not weaken or delete a test to make it pass. Do not commit, and do
not edit the report of the task.

Your final message is one JSON object and nothing else: {"answers": [
{"finding": 1, "action": "fixed", "reason": "what you changed"},
{"finding": 2, "action": "rejected", "reason": "why the finding does not hold"},
{"finding": 3, "action": "blocked", "reason": "why you cannot fix it here and what a person has to decide"}]}.
Answer every finding exactly once."""

SECOND_TEXT = """
## This is the second review of the task
You reviewed this change before. The author has answered your findings and changed the code; the tests pass. Your first
findings and the answers are below; the base commit still shows the whole change. Report only what is still open:
1. A finding that was called fixed and is not fixed in the code.
2. A finding that was rejected with a reason that does not hold. A good reason closes it, also when you would have done
   it otherwise. When the only reason is that the spec asks for it, a finding about wrong behaviour is not closed.
3. A finding that was called blocked although the author could have fixed it within the spec. Any other blocked finding
   goes to a person: do not report it again.
4. A new defect that the fix brought in.
Do not repeat closed findings and do not add new wishes about code the fix did not touch. FAIL only when something that
must be fixed before the merge is still open; a blocked finding alone is not a FAIL.
"""


@dataclass(frozen=True)
class AnswerSettings:
    enabled: bool = False
    turns: int = 40


@dataclass(frozen=True)
class Finding:
    file: str
    line: int | None
    severity: str
    claim: str
    evidence: str


@dataclass(frozen=True)
class Answer:
    finding: int
    action: str
    reason: str


@dataclass(frozen=True)
class RoundResult:
    verdict: str
    verify_text: str


def read_answer_settings(path: Path) -> AnswerSettings:
    """The 'answers' object of the session file. No file, broken JSON or no object means no round."""
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return AnswerSettings()
    found = data.get("answers") if isinstance(data, dict) else None
    if not isinstance(found, dict):
        return AnswerSettings()
    return AnswerSettings(True, int(found.get("turns") or AnswerSettings.turns))


def _last_list(text: str, key: str) -> list[Any] | None:
    """The list under key in the last JSON object of the text that has one; None when there is none."""
    decoder = json.JSONDecoder()
    found: list[Any] | None = None
    start = text.find("{")
    while start != -1:
        try:
            data, end = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            end = start + 1
        else:
            if isinstance(data.get(key), list):
                found = data[key]
        start = text.find("{", end)
    return found


def read_findings(text: str) -> tuple[Finding, ...] | None:
    """The reviewer's list; None when it is missing or an entry has a wrong shape, never a shorter list."""
    items = _last_list(text, "findings")
    if items is None:
        return None
    findings = []
    for item in items:
        if not (
            isinstance(item, dict)
            and all(isinstance(item.get(key), str) for key in ("file", "claim", "evidence"))
            and item.get("severity") in ("block", "note")
        ):
            return None
        line = item.get("line") if type(item.get("line")) is int else None
        findings.append(Finding(item["file"], line, item["severity"], item["claim"], item["evidence"]))
    return tuple(findings)


def read_answers(text: str, count: int) -> dict[int, Answer]:
    """The answers by finding number. An entry that cannot be used is left out, so its finding counts as unanswered; two
    answers to one finding are none."""
    answers: dict[int, Answer] = {}
    twice = set()
    for item in _last_list(text, "answers") or []:
        if not (
            isinstance(item, dict)
            and type(item.get("finding")) is int
            and 1 <= item["finding"] <= count
            and item.get("action") in ACTIONS
            and isinstance(item.get("reason"), str)
        ):
            continue
        number = item["finding"]
        if number in answers:
            twice.add(number)
        answers[number] = Answer(number, item["action"], item["reason"])
    return {number: answer for number, answer in answers.items() if number not in twice}


def _json(items: Sequence[dict[str, Any]]) -> str:
    return json.dumps(items, indent=2, ensure_ascii=False)


def _numbered(findings: Sequence[Finding]) -> str:
    return _json([{"finding": number, **asdict(item)} for number, item in enumerate(findings, 1)])


def _answer_rows(answers: dict[int, Answer]) -> str:
    return _json([asdict(answers[number]) for number in sorted(answers)])


def author_brief(
    spec: str, base: str, findings: Sequence[Finding], answers: dict[int, Answer], failed_tests: str = ""
) -> str:
    parts = [AUTHOR_TEXT, f"The change is `git diff {base}...HEAD`.", "## Task spec", spec, "## Findings"]
    parts.append(_numbered(findings))
    if failed_tests:
        parts += [
            "## The tests fail after your first answers",
            "Repair that. Your final message must again answer every finding with its state now: a finding fixed in "
            "the first session is still `fixed`. Your first answers:",
            _answer_rows(answers),
            "## Output of the failed tests",
            failed_tests[-TAIL:],
        ]
    return "\n\n".join(parts) + "\n"


def second_brief(findings: Sequence[Finding], answers: dict[int, Answer]) -> str:
    missing = [str(number) for number in range(1, len(findings) + 1) if number not in answers]
    text = f"{SECOND_TEXT}\n### Your first findings\n{_numbered(findings)}\n\n### The author's answers\n"
    text += _answer_rows(answers) + "\n"
    if missing:
        text += f"\nFindings without an answer: {', '.join(missing)}. A finding without an answer is open.\n"
    return text


def _named(finding: Finding) -> str:
    place = f"{finding.file}:{finding.line}" if finding.line else finding.file
    return " ".join(f"{place}: {finding.claim}".split())


_DECIDE = re.compile(r"(?ms)^\*\*For a person before the merge \(\d+\):\*\*\n.*?\n\n")
_SECTION = re.compile(r"(?ms)^## Answers to the review\n.*?(?=^## |^Stats:|^<!-- usage -->|\Z)")
_TAIL = re.compile(r"(?m)^(## Review$|Stats:|<!-- usage -->)")


def put_in_report(text: str, verdict: str, decide: Sequence[str], rows: Sequence[str]) -> str:
    """The points for a person under the header lines, the answers before the Review section, and the verdict line when
    the round lowered the verdict. A re-run replaces what an earlier one wrote."""
    text = _SECTION.sub("", _DECIDE.sub("", text))
    if verdict in ("NEEDS-EYES", "RED"):
        text = re.sub(r"(?m)^Verdict:.*$", f"Verdict: {verdict}", text, count=1)
    if decide:
        lines = text.split("\n")
        at = max((i + 1 for i, row in enumerate(lines[:10]) if row.startswith(("Verdict:", "Timing:"))), default=1)
        block = ["", f"**For a person before the merge ({len(decide)}):**", *(f"- {item}" for item in decide)]
        rest = lines[at:] if lines[at : at + 1] == [""] else ["", *lines[at:]]
        text = "\n".join([*lines[:at], *block, *rest])
    if rows:
        section = "## Answers to the review\n" + "\n".join(f"- {row}" for row in rows) + "\n\n"
        tail = _TAIL.search(text)
        cut = tail.start() if tail else len(text)
        text = text[:cut].rstrip() + "\n\n" + section + text[cut:]
    return text


def _failed(verify_text: str) -> bool:
    return verify_text.rstrip().endswith("BUILD: FAIL")


def run_answers(
    root: Path,
    num: str,
    first: ReviewOutcome,
    verify_text: str,
    *,
    author: Callable[[str, Path], int],
    review_again: Callable[[str], ReviewOutcome],
    verify: Callable[[str], str],
    commit: Callable[[str], None],
    tasks_rel: str = "Docs/Tasks",
    reports_rel: str = "Docs/Reports",
) -> RoundResult:
    """The round of job `num` after its first review. `author(prompt, log)` runs a session that may edit; `review_again`
    runs the second review with the given text added to its brief."""
    reports = root / reports_rel
    report = reports / f"{num}.md"

    def finish(verdict: str, decide: Sequence[str], rows: Sequence[str] = (), hold: bool = True) -> RoundResult:
        if verdict == "GREEN" and decide and hold:
            verdict = "NEEDS-EYES"
        text = put_in_report(report.read_text(encoding="utf-8"), verdict, decide, rows)
        report.write_text(text, encoding="utf-8", newline="\n")
        return RoundResult(verdict, verify_text)

    if first.review not in ("PASS", "FAIL", "missing") or not first.verdict:
        return RoundResult(first.verdict, verify_text)
    if first.review == "missing":
        return finish(first.verdict, ["There is no review of this change."])
    findings = read_findings(first.text)
    if findings is None:
        return finish(first.verdict, [f"The review has no readable list of findings: read review-{num}.md."])
    if not findings:
        return finish(first.verdict, [])
    if _failed(verify_text):
        rows = [f"{number}. not sent, {item.severity}, {_named(item)}" for number, item in enumerate(findings, 1)]
        return finish(first.verdict, ["The tests failed before the round, so no finding went to the author."], rows)

    spec_file = next(iter(sorted((root / tasks_rel).glob(f"{num}-*.md"))), None)
    spec = spec_file.read_text(encoding="utf-8") if spec_file else ""
    base = job_base(root, num, "HEAD", "", reports_rel).sha
    answers: dict[int, Answer] = {}
    failure = ""
    for session in range(1, MAX_AUTHOR_SESSIONS + 1):
        name = f"{num}-{session}"
        brief = author_brief(spec, base, findings, answers, failure)
        (reports / f"answer-brief-{name}.md").write_text(brief, encoding="utf-8", newline="\n")
        log = reports / f"answer-run-{name}.log"
        author(f"Read {reports_rel}/answer-brief-{name}.md and do what it says. Nobody is watching.", log)
        reply = final_result_text(log.read_text(encoding="utf-8").splitlines()) if log.is_file() else ""
        answers |= read_answers(reply, len(findings))
        commit(num)
        verify_text = verify(num)
        failure = verify_text if _failed(verify_text) else ""
        if not failure:
            break

    rows, decide = [], []
    for number, item in enumerate(findings, 1):
        answer = answers.get(number)
        action = answer.action if answer else "no answer"
        words = _named(item) + (f" Answer: {' '.join(answer.reason.split())}" if answer else "")
        rows.append(f"{number}. {action}, {item.severity}, {words}")
        if action in ("blocked", "no answer"):
            decide.append(f"{action}: {words}")
    if failure:
        return finish("RED", ["The tests fail after the answers to the review.", *decide], rows)

    second = review_again(second_brief(findings, answers))
    still_open = read_findings(second.text)
    hold = bool(decide) or still_open is None or any(item.severity == "block" for item in still_open)
    if still_open is None:
        decide.append(f"The second review ({second.review}) has no readable list: read review-{num}{SECOND}.md.")
    decide += [f"second review, {item.severity}: {_named(item)}" for item in still_open or ()]
    return finish(second.verdict, decide, rows, hold)
