"""The independent review step after a job: settings, reviewer model and state (DECISIONS 066).

Port of Read-ReviewSettings, Get-ReviewModel and Get-ReviewState (core/review_lib.ps1). The session file is
Docs/agent_session.json (core/paths.ps1); the caller passes its path. Project-specific lists come from that file,
never from this module.
"""

from __future__ import annotations

import fnmatch
import json
import posixpath
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REVIEW_OFF = re.compile(r"(?i)\bReview:\s*no\b")
_LIST_KEYS = {
    "allowed": "allowed",
    "testDirs": "test_dirs",
    "words": "words",
    "ignorePaths": "ignore_paths",
    "newPaths": "new_paths",
}


@dataclass(frozen=True)
class ReviewSettings:
    enabled: bool = False
    model: str = ""
    turns: int = 25
    max_five: int = 85
    allowed: tuple[str, ...] = ()
    test_dirs: tuple[str, ...] = ()
    tests_doc: str = ""
    words: tuple[str, ...] = ()
    ignore_paths: tuple[str, ...] = ()
    skill: str = "review"
    scenario_glob: str = ""
    scenario_history: str = ""
    scenario_shots: str = ""
    new_paths: tuple[str, ...] = ("Scripts/", "Scenes/", "Tests/", "agent/core/", "Docs/")


def read_review_settings(path: Path) -> ReviewSettings:
    """The 'review' object of the session file. No file, broken JSON or no object means no review step."""
    if not path.exists():
        return ReviewSettings()
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return ReviewSettings()
    review = data.get("review") if isinstance(data, dict) else None
    if not isinstance(review, dict):
        return ReviewSettings()
    values: dict[str, Any] = {"enabled": True}
    for key, field in (("model", "model"), ("testsDoc", "tests_doc")):
        if review.get(key):
            values[field] = str(review[key])
    if isinstance(review.get("skill"), str):  # an empty text is kept: no skill to load (DECISIONS 138)
        values["skill"] = review["skill"]
    for key, field in (
        ("scenarioGlob", "scenario_glob"),
        ("scenarioHistory", "scenario_history"),
        ("scenarioShots", "scenario_shots"),
    ):
        if review.get(key):
            values[field] = str(review[key])
    if review.get("turns"):
        values["turns"] = int(review["turns"])
    if review.get("maxFivePercent") is not None:
        values["max_five"] = int(review["maxFivePercent"])
    for key, field in _LIST_KEYS.items():
        if review.get(key):
            values[field] = tuple(str(item) for item in review[key])
    return ReviewSettings(**values)


def review_model(builder: str, setting: str = "") -> str:
    """The reviewer's model: the setting wins, else the builder's."""
    return setting or builder


def review_state(name: str, spec_text: str, verdict: str, five: int | None, max_five: int) -> str:
    """What happens after a job: run, off (Review: no header, or a review job itself), skip (5 h usage at or above
    max_five) or none (no GREEN or NEEDS-EYES verdict)."""
    if name.startswith("review-"):
        return "off"
    if verdict not in ("GREEN", "NEEDS-EYES"):
        return "none"
    if any(_REVIEW_OFF.search(line) for line in re.split(r"\r?\n", spec_text)[:10]):
        return "off"
    if five is not None and five >= max_five:
        return "skip"
    return "run"


_SPEC_PATH = re.compile(
    r"[A-Za-z0-9_.*-]+(?:/[A-Za-z0-9_.*-]*)+|\b[A-Za-z0-9_.-]+\.[A-Za-z0-9]{1,8}\b"
    r"|(?<![\w.])\.[A-Za-z][\w-]*(?:\.[\w-]+)*"  # a dot file such as .gitignore
)
_SCOPE_SECTION = re.compile(r"(?ms)^##\s+Scope[^\n]*\n(.*?)(?=^##\s|\Z)")
_RELATED = re.compile(r"(?i)\b(related|same (folder|directory)|next to|neighbou?ring)\b")
_CRITERIA_SECTION = re.compile(r"(?ms)^##\s+Acceptance criteria[^\n]*\n(.*?)(?=^##\s|\Z)")
_REPORT_ROW = re.compile(r"(?m)^\|\s*(\d+)\s*\|([^\r\n]*)$")
_CRITERION = re.compile(r"(?m)^\s*(\d+)\.\s+([^\r\n]*)")
_OWNER_CRITERION = re.compile(r"(?i)^(\*\*)?(Owner:|Evidence:\s*owner\b)")
_ARTIFACT = re.compile(r"[\w./{}-]+\.(?:png|html)\b")
_TEST_NAME = re.compile(r"^(.+?)Tests?$")


@dataclass(frozen=True)
class AuditRow:
    level: str
    kind: str
    text: str
    why: str = ""
    files: tuple[str, ...] = ()


def spec_paths(spec_text: str) -> list[str]:
    """Path-like tokens and file names in a spec, each once, in order of first mention."""
    found: dict[str, bool] = {}
    for match in _SPEC_PATH.finditer(spec_text):
        found[match.group(0).rstrip(".")] = True
    return list(found)


def in_scope(file: str, tokens: Iterable[str], allowed: Iterable[str]) -> bool:
    """Is the file covered by an allowed prefix or by a spec token (same path, folder prefix, bare name, glob)?"""
    if any(prefix and (file == prefix or file.startswith(prefix)) for prefix in allowed):
        return True
    leaf = posixpath.basename(file)
    for token in tokens:
        if not token:
            continue
        if file == token or leaf == token or file.startswith(token.rstrip("/") + "/"):
            return True
        if "*" in token and fnmatch.fnmatchcase(file, token):
            return True
    return False


def scope_allows_related(spec_text: str) -> bool:
    """True when the spec's Scope section says related files (same folder, next to) are fine."""
    match = _SCOPE_SECTION.search(spec_text)
    return match is not None and _RELATED.search(match.group(1)) is not None


def scope_reason(file: str, tokens: Sequence[str], settings: ReviewSettings, is_new: bool, spec_text: str) -> str:
    """'' when the file is in scope, else why not."""
    if in_scope(file, tokens, settings.allowed):
        return ""
    if is_new and any(prefix and file.startswith(prefix) for prefix in settings.new_paths):
        return ""
    folder = posixpath.dirname(file)
    if scope_allows_related(spec_text):
        for token in tokens:
            if (
                token
                and "/" in token
                and "*" not in token
                and posixpath.splitext(token)[1]
                and posixpath.dirname(token) == folder
            ):
                return ""
    in_tests = not settings.test_dirs or any(prefix and file.startswith(prefix) for prefix in settings.test_dirs)
    if in_tests:
        match = _TEST_NAME.match(posixpath.splitext(posixpath.basename(file))[0])
        if match is not None:
            base = match.group(1)
            for token in tokens:
                if token and "*" not in token and posixpath.splitext(posixpath.basename(token))[0] == base:
                    return ""
    if is_new:
        return "new file outside the folders where new files are fine"
    return (
        "modified existing file, not named in the spec or its Where in the code, not next to a named file with "
        "related files allowed, not a test of one"
    )


def _artifact_exists(root: Path, name: str) -> bool:
    """The named file exists at root, or, for a bare file name, anywhere below it (a fixture a criterion mentions)."""
    if (root / name).exists():
        return True
    if "/" in name or "{" in name:
        return False
    skip = {".git", "node_modules", ".venv", "__pycache__"}
    for found in root.rglob(name):
        if not skip.intersection(found.relative_to(root).parts):
            return True
    return False


def criteria_audit_rows(spec_text: str, report_text: str, root: str = "") -> list[AuditRow]:
    """The criteria rows of the audit. An 'Owner:' criterion is OPEN, never a finding; one naming a .png or .html
    path passes when the file exists under root and is a hard finding when it is missing; any other criterion
    without a test or evidence in the report is a hard finding."""
    section = _CRITERIA_SECTION.search(spec_text)
    if section is None:
        return []
    evidence: set[str] = set()
    for match in _REPORT_ROW.finditer(report_text):
        cells = [cell.strip() for cell in match.group(2).split("|")]
        test = cells[1] if len(cells) >= 2 else ""
        if test and not re.fullmatch(r"(-|none|n/a|)", test, re.IGNORECASE):
            evidence.add(match.group(1))
    rows: list[AuditRow] = []
    for match in _CRITERION.finditer(section.group(1)):
        number, text = match.group(1), match.group(2).strip()
        if _OWNER_CRITERION.match(text):
            rows.append(AuditRow("open", "criteria", f"criterion {number} is for the owner's eyes: OPEN"))
            continue
        artifacts = [found.group(0).strip("`") for found in _ARTIFACT.finditer(text)]
        if artifacts and root:
            missing = [name for name in artifacts if not _artifact_exists(Path(root), name)]
            if missing:
                rows.append(
                    AuditRow("hard", "criteria", f"criterion {number}: required artifact missing: {', '.join(missing)}")
                )
            continue
        if number not in evidence:
            rows.append(AuditRow("hard", "criteria", f"criterion {number} has no test or evidence in the report"))
    return rows


def bookkeeping_path(file: str, globs: Iterable[str]) -> bool:
    """Is the file a bookkeeping path (settings ignorePaths globs; ** and * both match across folders)?"""
    return any(glob and fnmatch.fnmatchcase(file, glob.replace("**", "*")) for glob in globs)


def red_first(lines: Iterable[str]) -> bool:
    """True when the run history (tab-separated: time, id, sha, PASS|FAIL, ...; oldest first) has a FAIL followed
    by a later PASS."""
    failed = False
    for line in lines:
        cells = line.split("\t")
        if len(cells) < 4:
            continue
        if cells[3] == "FAIL":
            failed = True
        elif cells[3] == "PASS" and failed:
            return True
    return False


def scenario_required(spec_text: str) -> bool:
    """True when a header line (one starting with Status:, or a line that is only 'Scenario: required') says so."""
    for line in re.split(r"\r?\n", spec_text)[:8]:
        text = line.strip()
        if re.match(r"(?i)^Status:.*\bScenario:\s*required\b", text) or re.fullmatch(r"(?i)Scenario:\s*required", text):
            return True
    return False


def scenario_audit_rows(
    spec_text: str,
    report_text: str,
    files: Sequence[str],
    glob: str,
    runs: Mapping[str, Sequence[str]] | None = None,
) -> list[AuditRow]:
    """The scenario rows of the audit (only with 'Scenario: required'). runs maps a scenario id to its history lines."""
    if not scenario_required(spec_text):
        return []
    pattern = (glob or "*Scenarios/*.json").replace("**", "*")
    ids = [posixpath.splitext(posixpath.basename(f))[0] for f in files if f and fnmatch.fnmatchcase(f, pattern)]
    rows: list[AuditRow] = []
    if runs:
        for scenario, lines in runs.items():
            if scenario in ids and not red_first(lines):
                rows.append(AuditRow("hard", "scenario", f"scenario {scenario} never failed before it passed"))
    if not ids:
        rows.append(AuditRow("hard", "scenario", "feature task without a scenario file"))
    elif not any(re.search(rf"(?m)SCENARIO PASS {re.escape(name)}\b", report_text) for name in ids):
        rows.append(AuditRow("hard", "scenario", "scenario run not quoted"))
    if not re.search(r"(?i)(shots|scenarios)/\S*\.png", report_text) and not re.search(
        r"(?m)^\s*SCREENSHOT:", report_text
    ):
        rows.append(AuditRow("soft", "scenario", "no screenshot line"))
    return rows


def review_audit(
    spec_text: str,
    report_text: str,
    files: Sequence[str],
    diff: str,
    tests_doc: str,
    settings: ReviewSettings,
    planner_paths: Sequence[str] = (),
    runs: Mapping[str, Sequence[str]] | None = None,
    added: Sequence[str] | None = None,
    root: str = "",
) -> list[AuditRow]:
    """The scripted audit: scope, criteria, deleted test lines, checkable report claims, project words under agent/,
    scenario rows. files are the changed files (git diff --name-only), diff the unified diff, tests_doc the test
    catalogue ('' = no check), planner_paths the planner and watcher data paths that are never a scope finding."""
    rows: list[AuditRow] = []
    tokens = spec_paths(spec_text)
    own = re.match(r"(?m)^#\s*Task\s+(\d+)", spec_text)
    number = own.group(1) if own else ""
    bookkeeping: list[str] = []
    for file in files:
        if not file:
            continue
        if number and (
            fnmatch.fnmatchcase(file, f"*Tasks/{number}-*.md")
            or fnmatch.fnmatchcase(file, f"*Reports/{number}.md")
            # written by the watcher during the round of answers, before the second review (DECISIONS 151)
            or re.search(rf"Reports/(?:review|review-brief|answer-brief)-{number}(?:-\d+)?\.md$", file)
        ):
            continue
        if bookkeeping_path(file, [*settings.ignore_paths, *planner_paths]):
            bookkeeping.append(file)
            continue
        is_new = added is not None and file in added
        why = scope_reason(file, tokens, settings, is_new, spec_text)
        if why:
            rows.append(
                AuditRow("soft" if is_new else "hard", "scope", f"{file} changed outside the spec's scope", why=why)
            )
    if bookkeeping:
        rows.append(
            AuditRow(
                "soft", "bookkeeping", f"bookkeeping files in the commit: {len(bookkeeping)}", files=tuple(bookkeeping)
            )
        )
    if re.search(r"(?m)^Verdict:\s*GREEN\b", report_text) and re.search(
        r"(?m)^(?:Branch:[^\r\n]*\s)?Verify:\s*FAIL\b", report_text
    ):
        rows.append(AuditRow("hard", "verify", "report says GREEN but its Verify line is FAIL"))
    rows.extend(criteria_audit_rows(spec_text, report_text, root))
    deleted: dict[str, int] = {}
    word_net: dict[tuple[str, str], int] = {}
    word_hit: dict[tuple[str, str], str] = {}
    word_regex = (
        re.compile(r"(?i)\b(" + "|".join(re.escape(w) for w in settings.words) + r")\b") if settings.words else None
    )
    current = ""
    for line in re.split(r"\r?\n", diff):
        header = re.match(r"diff --git a/(\S+) b/(\S+)", line)
        if header:
            current = header.group(2)
            continue
        if line.startswith(("---", "+++")):
            continue
        if line.startswith("-") and any(d and current.startswith(d) for d in settings.test_dirs):
            deleted[current] = deleted.get(current, 0) + 1
        if word_regex and current.startswith("agent/") and line[:1] in ("+", "-"):
            sign = 1 if line.startswith("+") else -1
            for found in word_regex.finditer(line):
                key = (current, found.group(1).lower())
                word_net[key] = word_net.get(key, 0) + sign
                if sign > 0 and key not in word_hit:
                    word_hit[key] = found.group(1)
    word_files: dict[str, str] = {}
    for key, net in word_net.items():
        if net > 0 and key[0] not in word_files:
            word_files[key[0]] = word_hit[key]
    for file, count in deleted.items():
        rows.append(AuditRow("soft", "tests", f"{file}: {count} existing test line(s) changed or deleted"))
    if re.search(r"(?m)^\s*Tests documented", report_text) and tests_doc:
        for file in files:
            leaf = posixpath.basename(file)
            in_tests = any(d and file.startswith(d) for d in settings.test_dirs)
            if in_tests and re.search(r"Tests\.cs$", leaf) and leaf not in tests_doc:
                rows.append(
                    AuditRow("soft", "claims", f"Tests documented, but {leaf} has no row in the test catalogue")
                )
    if not re.search(r"(?m)^Stats:", report_text):
        rows.append(AuditRow("soft", "claims", "the report has no Stats: line"))
    for file, word in word_files.items():
        rows.append(AuditRow("hard", "words", f"{file} adds the project word '{word}' under agent/"))
    rows.extend(scenario_audit_rows(spec_text, report_text, files, settings.scenario_glob, runs))
    return rows


@dataclass(frozen=True)
class ScenarioRun:
    id: str
    lines: Sequence[str]
    pngs: Sequence[str]


def _utc(text: str) -> datetime | None:
    """A history time as UTC; a time without an offset counts as UTC, as the runner writes it."""
    try:
        parsed = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def merge_run_lines(history_lines: Iterable[str], runs_text: str, scenario_id: str) -> list[str]:
    """The runner's history lines plus the watcher's own '<time> base|tip <id>: SCENARIO PASS|FAIL <id>' lines of the
    runs file, as history lines (UTC time, id, '-', PASS|FAIL, 'watcher'), sorted by time (stable)."""
    merged = [line for line in history_lines if line]
    pattern = re.compile(
        r"^(\S+) (?:base|tip) "
        + re.escape(scenario_id)
        + ": SCENARIO (PASS|FAIL) "
        + re.escape(scenario_id)
        + r"(\s|$)"
    )
    for line in re.split(r"\r?\n", runs_text):
        match = pattern.match(line)
        moment = _utc(match.group(1)) if match else None
        if match is None or moment is None:
            continue
        merged.append(f"{moment.strftime('%Y-%m-%dT%H:%M:%SZ')}\t{scenario_id}\t-\t{match.group(2)}\twatcher")
    floor = datetime.min.replace(tzinfo=UTC)
    return sorted(merged, key=lambda line: _utc(line.split("\t")[0]) or floor)


def select_history_since(text: str, since: datetime | None) -> list[str]:
    """The history lines written at or after since (UTC; None keeps every non-empty line)."""
    out: list[str] = []
    for line in re.split(r"\r?\n", text):
        if not line.strip():
            continue
        if since is None:
            out.append(line)
            continue
        moment = _utc(line.split("\t")[0])
        if moment is not None and moment >= since:
            out.append(line)
    return out


def format_scenario_runs(runs: Sequence[ScenarioRun] | None) -> str:
    """The brief section with the history lines and PNG paths of the job's scenarios ('' when there are none)."""
    if not runs:
        return ""
    out = (
        "## Scenario runs (history since the job start, written by the runner)\n"
        "Open every PNG below with Read and say in the review what it shows; a missing PNG for a feature with a "
        "visible result is a finding. A scenario whose history has no FAIL before its PASS was not proven red first.\n"
    )
    for item in runs:
        out += f"\n### {item.id}\n"
        out += "```\n" + "\n".join(item.lines) + "\n```\n" if item.lines else "no history lines since the job start\n"
        out += ("\n".join(f"- PNG: {png}" for png in item.pngs) if item.pngs else "- PNG: none") + "\n"
    return out


def format_review_audit(rows: Sequence[AuditRow]) -> str:
    """The audit as a markdown table (one row per hit; 'no findings' when clean)."""
    if not rows:
        return "Audit: no findings."
    lines = ["| Level | Kind | Finding | Why |", "|---|---|---|---|"]
    lines += [f"| {r.level} | {r.kind} | {r.text.replace('|', '/')} | {r.why.replace('|', '/')} |" for r in rows]
    return "\n".join(lines)


def new_review_brief(
    num: str,
    spec_text: str,
    report_text: str,
    audit_rows: Sequence[AuditRow],
    diff_stat: str,
    base: str,
    reports_rel: str,
    base_note: str = "",
    head: str = "HEAD",
    skill: str = "review",
    runs: Sequence[ScenarioRun] | None = None,
    author_text: str = "",
) -> str:
    """The reviewer's brief: the skill, the base commit, the audit table, the scenario and bookkeeping sections, the
    diff stat, the spec and the report."""
    parts = [
        f"# Review brief for task {num}",
        (f"Load the {skill} skill first (Skill tool) and follow it. " if skill.strip() else "")
        + "You are read-only: Read, Grep, Glob and git diff / log / show only; no edits, no build, no verify.",
        f"Base commit: {base} (git diff {base}...{head})." + (f"\n{base_note}" if base_note else ""),
        "Do not write any file. Return the whole review as your final message, first line exactly `Review: PASS` or "
        f"`Review: FAIL`; the watcher saves it as {reports_rel}/review-{num}.md.",
        "Owner-only criteria (spec text starting `Owner:` or `Evidence: owner`, audit level open) are OPEN for the "
        "owner's eyes: never a FAIL reason, also not when the report has no proof for them. A criterion asking for a "
        "screenshot or HTML dump passes when the file exists.",
        "",
        "## Audit (scripted, no model; input, not the verdict)",
        format_review_audit(audit_rows),
    ]
    if scenario_required(spec_text):
        parts.append(
            "\nScenario required (spec header): check that the scenario's expect steps test the new behaviour, not "
            "only expect_no_error; a scenario whose only expect step is expect_no_error is a finding.\n"
        )
    section = format_scenario_runs(runs)
    if section:
        parts.append(f"\n{section}")
    if author_text:
        parts.append(author_text)
    bookkeeping = [name for row in audit_rows if row.kind == "bookkeeping" for name in row.files]
    if bookkeeping:
        parts.append(
            "\n## Bookkeeping files (planner and watcher writes, not the builder's; never a scope issue)\n"
            + "\n".join(f"- {name}" for name in bookkeeping)
            + "\n"
        )
    parts += [
        "## Diff stat",
        f"```\n{diff_stat}\n```",
        "",
        "## Spec",
        f"```\n{spec_text}\n```",
        "",
        "## Report",
        f"```\n{report_text}\n```",
    ]
    return "\n".join(parts) + "\n"


def review_prompt(name: str, skill: str, reports_rel: str) -> str:
    return (
        f"You are the reviewer of task {name} in this repo's automated workflow; you did not build it. Read "
        f"{reports_rel}/review-brief-{name}.md first (spec, report, audit table, diff stat)"
        + (f", load the {skill} skill and follow it" if skill.strip() else "")
        + ". Read-only: do not write or edit any file. Return the whole review as your final message, "
        f"first line exactly Review: PASS or Review: FAIL; the watcher saves it as {reports_rel}/review-{name}.md. "
        "Nobody is watching: do not ask questions."
    )


def review_args(turns: int, session_args: Sequence[str] = ()) -> list[str]:
    """The reviewer's start arguments: read tools only and read-only git; the watcher saves the final message."""
    allow = "Read,Grep,Glob,Skill,Bash(git diff:*),Bash(git log:*),Bash(git show:*)"
    return [
        "--allowedTools",
        allow,
        "--disallowedTools",
        "Edit,NotebookEdit,WebFetch,WebSearch",
        "--max-turns",
        str(turns),
        *session_args,
    ]


@dataclass(frozen=True)
class ReviewOutcome:
    verdict: str
    review: str
    note: str
    issues: list[str]
    text: str = ""  # the saved review, '' when it is missing


_RESULT_LINE = re.compile(r"Review:\s*(PASS|FAIL)\b")
_ISSUE_LINE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+(.+)$")
_REVIEW_SECTION = re.compile(r"(?ms)^## Review\r?\n.*?(?=^## |^Stats:|^<!-- usage -->|\Z)")
_REPORT_TAIL = re.compile(r"(?m)^(Stats:|<!-- usage -->)")
_CHIP = re.compile(r"\breview (PASS|FAIL|missing|off|skipped)\b")
_FINAL_LINE = re.compile(r"\**Review:\s*(PASS|FAIL)\b\**")


def review_result(text: str) -> str:
    """PASS or FAIL from the first non-empty line of the review text, else 'missing'."""
    if not text:
        return "missing"
    for line in re.split(r"\r?\n", text.lstrip("﻿")):
        if line.strip():
            match = _RESULT_LINE.match(line.strip())
            return match.group(1) if match else "missing"
    return "missing"


def review_first_issue(text: str) -> str:
    """The first bullet or numbered line after the verdict line, without bold marks; '' when none."""
    for line in re.split(r"\r?\n", text)[1:]:
        match = _ISSUE_LINE.match(line)
        if match:
            return match.group(1).replace("**", "").strip()
    return ""


def review_outcome(
    num: str, verdict: str, audit_rows: Sequence[AuditRow], review_text: str, state: str
) -> ReviewOutcome:
    """The verdict rule. GREEN stays GREEN only with no hard audit row and Review: PASS; a hard row or a FAIL makes it
    REVIEW-FAIL (the note is the first issue). NEEDS-EYES and RED are kept. Missing, off and skipped never fail."""
    issues = [row.text for row in audit_rows if row.level == "hard"]
    review = {"off": "off", "skip": "skipped"}.get(state) or (review_result(review_text) if state == "run" else "off")
    if review == "FAIL":
        first = review_first_issue(review_text)
        issues.append(f"review: {first}" if first else "review: FAIL (no issue line)")
    failed = state != "none" and bool(issues)
    label = "FAIL" if failed else review
    new_verdict = "REVIEW-FAIL" if failed and verdict == "GREEN" else verdict
    if failed:
        note = f"review FAIL: {issues[0]}"
    elif review == "skipped":
        note = f"Reports/{num}.md; review skipped: limits"
    else:
        note = f"Reports/{num}.md; review {review}"
    return ReviewOutcome(new_verdict, label, note, issues)


def add_review_to_report(report_text: str, outcome: ReviewOutcome, audit_rows: Sequence[AuditRow]) -> str:
    """Add the '## Review' section before the Stats footer and the usage block; a re-run replaces the old section."""
    line = {"skipped": "review skipped: limits", "off": "Review: off (not reviewed)"}.get(
        outcome.review, f"Review: {outcome.review}"
    )
    section = f"## Review\n{line}\n" + "\n".join(f"- {issue}" for issue in outcome.issues) + "\n"
    if audit_rows:
        section += "\n" + format_review_audit(audit_rows) + "\n"
    text = _REVIEW_SECTION.sub("", report_text)
    tail = _REPORT_TAIL.search(text)
    if tail:
        return text[: tail.start()].rstrip() + "\n\n" + section + "\n" + text[tail.start() :]
    return text.rstrip() + "\n\n" + section


def review_chip(note: str) -> str:
    """The card chip of a QUEUE row note written by review_outcome ('' for a row without a review)."""
    match = _CHIP.search(note)
    return match.group(1) if match else ""


def final_result_text(lines: Iterable[str]) -> str:
    """The result of the last 'result' event in stream-json log lines ('' when none or when it is an error)."""
    text = ""
    for line in lines:
        if not line or '"result"' not in line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result" and event.get("result") is not None:
            text = "" if event.get("is_error") is True else str(event["result"])  # an error result is not a reply
    return text


def _review_after_an_introduction(lines: list[str]) -> str:
    """A review that starts after some other text: exactly one line must be a verdict and nothing else, else ''."""
    found = [(index, match) for index, line in enumerate(lines) if (match := _FINAL_LINE.fullmatch(line.strip()))]
    if len(found) != 1:
        return ""
    index, match = found[0]
    return "\n".join([f"Review: {match.group(1)}", *lines[index + 1 :]]).rstrip() + "\n"


def review_text_from_final(final: str) -> str:
    """The review file text of a reviewer's final message: its first non-empty line is Review: PASS or FAIL (markdown
    bold allowed, written plain), or one later line is nothing but the verdict; '' means the review is missing."""
    lines = re.split(r"\r?\n", final.lstrip("﻿"))
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        match = _FINAL_LINE.fullmatch(line.strip()) or _FINAL_LINE.match(line.strip())
        if match is None:
            return _review_after_an_introduction(lines)
        lines[index] = f"Review: {match.group(1)}"
        return "\n".join(lines[index:]).rstrip() + "\n"
    return ""


def save_review_capture(reports: Path, num: str, final: str) -> str:
    """Write review-<num>.md from the reviewer's final message; returns the text written ('' = missing, no file)."""
    text = review_text_from_final(final)
    if text:
        reports.mkdir(parents=True, exist_ok=True)
        (reports / f"review-{num}.md").write_text(text, encoding="utf-8", newline="\n")
    return text
