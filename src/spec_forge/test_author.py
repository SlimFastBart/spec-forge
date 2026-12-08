"""The independent test author: settings, start arguments and the reply check (DECISIONS 076).

Port of Read-TestAuthorSettings, Get-TestAuthorPath, Get-TestAuthorArgs, Get-AuthorReplyCheck, Receive-AuthorReply and
Get-ProbeResult (core/testauthor_lib.ps1). The author has no write tool: its files come back as blocks in the final
reply and the watcher checks and writes them. Every name, glob and command comes from the 'testAuthor' settings object.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import posixpath
import re
import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from spec_forge.file_blocks import (
    FileBlock,
    FileMarkers,
    block_help,
    block_path,
    block_problems,
    read_file_blocks,
    read_file_markers,
    write_allowed,
    write_file_blocks,
)
from spec_forge.red_gate import NEED_FILE_LINE, RedItem, plan_problems, plan_visible, red_gate_decision
from spec_forge.review import AuditRow, scenario_required
from spec_forge.scenario_quality import MAX_WAIT_SECONDS, format_step_table, spec_interface, spec_named_paths


@dataclass(frozen=True)
class AuthorSettings:
    enabled: bool = False
    model: str = "opus"
    turns: int = 30
    skill: str = "testplan"
    write_globs: tuple[str, ...] = ()
    examples: tuple[str, ...] = ()
    steps: str = ""
    plan: str = ""
    lock: str = ""
    runs: str = ""
    run_tool: str = ""
    base_args: tuple[str, ...] = ()
    tip_args: tuple[str, ...] = ()
    objection_pattern: str = ""
    revisions: int = 1
    attempts: int = 3
    markers: FileMarkers = field(default_factory=FileMarkers)


@dataclass
class ReplyCheck:
    files: list[FileBlock]
    why: list[str]


@dataclass
class ReplyOutcome:
    action: str
    line: str = ""
    note: str = ""
    files: list[str] = field(default_factory=list)


def read_test_author_settings(path: Path, builder: str = "") -> AuthorSettings:
    """The 'testAuthor' object of the session file; none (or no file, or broken JSON) means disabled. An empty model
    means the job's builder model, and opus when none is known. The file markers are read either way."""
    values: dict[str, Any] = {"model": builder or "opus", "markers": read_file_markers(path)}
    if not path.exists():
        return AuthorSettings(**values)
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return AuthorSettings(**values)
    author = data.get("testAuthor") if isinstance(data, dict) else None
    if not isinstance(author, dict):
        return AuthorSettings(**values)
    values["enabled"] = True
    for key, name in (
        ("model", "model"),
        ("skill", "skill"),
        ("steps", "steps"),
        ("plan", "plan"),
        ("lock", "lock"),
        ("runs", "runs"),
        ("runTool", "run_tool"),
        ("objectionPattern", "objection_pattern"),
    ):
        if author.get(key):
            values[name] = str(author[key])
    if author.get("turns"):
        values["turns"] = int(author["turns"])
    if author.get("revisions") is not None:
        values["revisions"] = int(author["revisions"])
    if author.get("attempts"):
        values["attempts"] = int(author["attempts"])
    for key, name in (
        ("writeGlobs", "write_globs"),
        ("examples", "examples"),
        ("baseArgs", "base_args"),
        ("tipArgs", "tip_args"),
    ):
        if author.get(key):
            values[name] = tuple(str(item) for item in author[key])
    return AuthorSettings(**values)


def author_path(pattern: str, num: str) -> str:
    """A settings pattern with {id} = the task number."""
    return pattern.replace("{id}", num)


def author_args(settings: AuthorSettings, session_args: Sequence[str] = ()) -> list[str]:
    """The author's start arguments: Read, Grep, Glob and Skill only; every tool not allowed is denied."""
    return [
        "--allowedTools",
        "Read,Grep,Glob,Skill",
        "--disallowedTools",
        "WebFetch,WebSearch",
        "--max-turns",
        str(settings.turns),
        *session_args,
    ]


def author_reply_check(root: str, num: str, settings: AuthorSettings, reply: str) -> ReplyCheck:
    """The reply checked against the write globs: the blocks and the problem texts ('no file block in the reply'
    first when there is none)."""
    blocks = read_file_blocks(reply, settings.markers)
    globs = [author_path(glob, num) for glob in settings.write_globs if glob]
    why = [*blocks.problems, *block_problems(blocks.files, globs, root)]
    if not blocks.files:
        why = ["no file block in the reply", *why]
    return ReplyCheck(files=blocks.files, why=why)


def receive_author_reply(
    root: Path, num: str, settings: AuthorSettings, reply: str, attempt: int, max: int = 2
) -> ReplyOutcome:  # noqa: A002
    """One author reply of run `attempt`: problems retry (the lines go back) before the last run and stop with
    'test author failed: <first>' on it; otherwise the watcher writes the files."""
    check = author_reply_check(str(root), num, settings, reply)
    if check.why:
        if attempt < max:
            return ReplyOutcome("retry", line="\n".join(check.why))
        return ReplyOutcome("stop", note=f"test author failed: {check.why[0]}")
    return ReplyOutcome("ok", files=write_file_blocks(root, check.files))


def probe_result(root: str, num: str, settings: AuthorSettings, reply: str) -> str:
    """The operator probe line: 'PROBE: OK <paths>' or 'PROBE: FAIL <first problem>'."""
    check = author_reply_check(root, num, settings, reply)
    if check.why:
        return f"PROBE: FAIL {check.why[0]}"
    return "PROBE: OK " + ", ".join(block_path(item.path, root) for item in check.files)


@dataclass(frozen=True)
class LockedObjection:
    id: str
    reason: str
    line: str


@dataclass
class RevisionResult:
    action: str
    note: str = ""
    reason: str = ""
    changed: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RevisionOutcome:
    rerun: bool
    verdict: str
    note: str
    section: str


@dataclass(frozen=True)
class LockedRunOutcome:
    verdict: str
    note: str


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_test_lock(root: Path, num: str, files: Sequence[str], settings: AuthorSettings, revision: int = 0) -> str:
    """Write the lock file (settings lock, {id} = num): one '<sha256><TAB><repo path>' line per author scenario, and
    return its text. A revision above 0 appends a 'revision N' line and the new hashes to the existing lock; both
    hashes stay and the last entry per path counts."""
    target = root / author_path(settings.lock, num)
    lines = [
        f"{file_sha256(root / name.replace(chr(92), '/'))}\t{name.replace(chr(92), '/')}" for name in files if name
    ]
    text = "\n".join(lines) + "\n"
    if revision > 0 and target.exists():
        text = target.read_text(encoding="utf-8").rstrip() + f"\nrevision {revision}\n" + text
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode("utf-8"))
    return text


def lock_entries(lock_text: str) -> dict[str, tuple[str, str]]:
    """Path to (first, last) sha256 of a lock text; a revision appends entries and the last one is the locked hash."""
    entries: dict[str, tuple[str, str]] = {}
    for line in re.split(r"\r?\n", lock_text):
        match = re.match(r"^(\S+)\t(.+)$", line)
        if not match:
            continue
        path = match.group(2).strip()
        entries[path] = (entries[path][0], match.group(1)) if path in entries else (match.group(1), match.group(1))
    return entries


def lock_revision(lock_text: str) -> int:
    """The highest 'revision N' line of a lock text (0 = never revised)."""
    return max((int(n) for n in re.findall(r"(?m)^revision (\d+)\s*$", lock_text)), default=0)


def lock_changed(lock_text: str) -> list[str]:
    """The locked paths whose last hash differs from the first (what a revision changed)."""
    return [path for path, (first, last) in lock_entries(lock_text).items() if first != last]


def lock_paths(lock_text: str) -> list[str]:
    return list(lock_entries(lock_text))


def lock_audit_rows(root: Path, lock_text: str) -> list[AuditRow]:
    """A hard row per locked file whose hash differs from its last lock entry, or that is gone. New scenario files
    are not in the lock and give no row."""
    rows: list[AuditRow] = []
    for path, (_, last) in lock_entries(lock_text).items():
        target = root / path
        if not target.exists():
            rows.append(AuditRow("hard", "lock", f"locked scenario changed by the builder: {path} deleted"))
        elif file_sha256(target) != last:
            rows.append(AuditRow("hard", "lock", f"locked scenario changed by the builder: {path}"))
    return rows


def _pattern_regex(pattern: str, parts: dict[str, str]) -> str:
    pieces = re.split(r"(\{[a-z]+\})", pattern)
    return "".join(parts.get(piece, re.escape(piece)) for piece in pieces)


def objection_regex(pattern: str) -> str:
    """The regex of the objection line format ({sid} and {reason}); a list bullet before it is allowed."""
    body = _pattern_regex(pattern, {"{sid}": r"(?P<id>\S+)", "{reason}": r"(?P<reason>.+?)"})
    return r"(?m)^\s*(?:[-*]\s+)?" + body + r"\s*$"


def format_objection_line(pattern: str) -> str:
    """The objection line as the builder brief shows it."""
    return pattern.replace("{sid}", "<scenario id>").replace("{reason}", "<what is wrong and the fix you propose>")


def locked_objection(report_text: str, locked_ids: Sequence[str], pattern: str) -> LockedObjection | None:
    """The first objection line of a report whose id is one of the locked ids; unknown ids are ignored."""
    if not pattern:
        return None
    for match in re.finditer(objection_regex(pattern), report_text):
        if match.group("id") in locked_ids:
            return LockedObjection(match.group("id"), match.group("reason").strip(), match.group(0).strip())
    return None


def objection_step(verdict: str, objection: LockedObjection | None, revision: int, cap: int) -> str:
    """What the watcher does after a builder run: none, revise (revisions left under the cap) or cap (an objection
    after the last allowed revision: NEEDS-EYES, never another loop)."""
    if verdict in ("GREEN", "NEEDS-EYES") or objection is None:
        return "none"
    return "cap" if revision >= cap else "revise"


def locked_verdict_lines(report_text: str) -> list[str]:
    """The report lines about locked scenarios, for the revision brief."""
    return [line.strip() for line in re.split(r"\r?\n", report_text) if re.search(r"(?i)locked scenario", line)]


def author_reason(reply: str, markers: FileMarkers) -> str:
    """The author's reason: the reply text outside the file blocks ('(no reason given)' when empty)."""
    opener = re.compile("^" + ".+?".join(re.escape(part) for part in markers.open.split("{path}")) + r"\s*$")
    inside = False
    out: list[str] = []
    for line in re.split(r"\r?\n", reply):
        if markers.open and opener.match(line):
            inside = True
            continue
        if inside:
            if line.rstrip() == markers.end:
                inside = False
            continue
        out.append(line)
    text = "\n".join(out).strip()
    return text or "(no reason given)"


def revision_outcome(result: RevisionResult, objection: LockedObjection) -> RevisionOutcome:
    """The watcher's step after a revision (or the cap): rerun, or the verdict, QUEUE note and report section."""
    obj = f"Builder objection: {objection.id} :: {objection.reason}"
    if result.action == "revised":
        section = (
            f"scenario revised once after the builder objection; changed: {', '.join(result.changed)}\n"
            f"{obj}\nAuthor: {result.reason}"
        )
        return RevisionOutcome(True, "", "scenario revised once", section)
    if result.action == "same":
        note = f"locked scenario objection: author kept {objection.id}, owner decides"
        return RevisionOutcome(
            False, "NEEDS-EYES", note, f"{obj}\nAuthor reason (file returned unchanged): {result.reason}"
        )
    if result.action == "cap":
        note = f"second locked scenario objection after scenario revised once ({objection.id}), owner decides"
        return RevisionOutcome(
            False, "NEEDS-EYES", note, f"scenario revised once; a second objection ends here (cap reached)\n{obj}"
        )
    note = f"{result.note} (revision after the objection on {objection.id})"
    return RevisionOutcome(False, "RED", note, f"{obj}\nRevision rejected: {result.note}")


def add_revision_note(note: str) -> str:
    """A QUEUE note that carries 'scenario revised once' (added once)."""
    if "scenario revised once" in note:
        return note
    return f"{note}; scenario revised once" if note else "scenario revised once"


def evidence_audit_rows(plan_text: str, report_text: str) -> list[AuditRow]:
    """Hard 'visible criterion N proven by data only' when the plan marks N visible and the report's criteria row
    carries Proof data and neither visual nor user; soft 'no Checks not done list' when the report has none."""
    rows: list[AuditRow] = []
    visible = plan_visible(plan_text)
    for match in re.finditer(r"(?m)^\|\s*C?(\d+)\s*\|([^\r\n]*)$", report_text):
        number = match.group(1)
        if visible.get(number) != "yes":
            continue
        proof = " ".join(p.lower() for p in re.findall(r"(?i)Proof:\s*([a-z ,/+]+)", match.group(2)))
        if re.search(r"\bdata\b", proof) and not re.search(r"\b(visual|user)\b", proof):
            rows.append(AuditRow("hard", "evidence", f"visible criterion {number} proven by data only"))
    if not re.search(r"(?im)^\s*(#+\s*)?Checks not done", report_text):
        rows.append(AuditRow("soft", "evidence", "no Checks not done list"))
    return rows


def author_audit_rows(
    root: Path, num: str, spec_text: str, report_text: str, settings: AuthorSettings
) -> list[AuditRow]:
    """The test author rows of the review audit (only with 'Scenario: required'): no test plan, the lock rows, the
    evidence rows."""
    if not settings.enabled or not scenario_required(spec_text):
        return []
    plan_file = root / author_path(settings.plan, num)
    lock_file = root / author_path(settings.lock, num)
    plan = plan_file.read_text(encoding="utf-8") if plan_file.exists() else ""
    rows: list[AuditRow] = []
    if not plan:
        rows.append(AuditRow("hard", "testplan", "no test plan"))
    if lock_file.exists():
        rows += lock_audit_rows(root, lock_file.read_text(encoding="utf-8"))
    return rows + evidence_audit_rows(plan, report_text)


def locked_run_outcome(verdict: str, runs: Sequence[tuple[str, str, str]]) -> LockedRunOutcome:
    """The watcher verdict from the locked scenarios' runs on the task tip, each (id, result, first failure): a run
    that is not PASS turns the verdict RED whatever the report says; all PASS keeps it."""
    for scenario_id, result, first in runs:
        if result != "PASS":
            return LockedRunOutcome("RED", f"locked scenario {scenario_id} failed: {first}")
    return LockedRunOutcome(verdict, f"locked scenarios pass: {', '.join(run[0] for run in runs)}")


@dataclass(frozen=True)
class RevisionInfo:
    objection: str
    verdicts: Sequence[str]
    old: Mapping[str, str]
    base: str


def locked_brief_block(spec_text: str, lock_text: str, lock_path: str = "", objection_pattern: str = "") -> str:
    """The builder brief block for a 'Scenario: required' spec: the LOCKED list and the Interface list ('' without
    the header). The objection pattern adds the exact objection line; a revised lock adds what the revision changed."""
    if not scenario_required(spec_text):
        return ""
    paths = lock_paths(lock_text)
    interface = spec_interface(spec_text)
    block = f"\n## LOCKED scenarios (written by the test author; sha256 in {lock_path})\n"
    block += (
        "\n".join(f"- LOCKED: {path}" for path in paths) if paths else "- LOCKED: none (no test author run)"
    ) + "\n"
    objection = (
        f" and add this exact line: `{format_objection_line(objection_pattern)}` "
        "(the watcher hands it back to the test author once)"
        if objection_pattern
        else ""
    )
    block += (
        "Make them pass; never change or delete a locked file (the audit compares the hashes). If you believe one is "
        f"wrong, say so under `Decision:`{objection} and end NEEDS-ATTENTION, never GREEN. Every criterion row carries "
        "`Proof: data | visual | user | not checked`; the report ends with a `Checks not done` list.\n"
    )
    revision = lock_revision(lock_text)
    if revision > 0:
        block += (
            f"Scenario revised once (revision {revision}) after a builder objection; changed: "
            f"{', '.join(lock_changed(lock_text))}. The earlier report is from the run before the revision: build on "
            "the same branch and write the report again. Another objection ends NEEDS-EYES (no second revision).\n"
        )
    block += "\n## Interface (state paths / events / steps you may add to the catalogue)\n"
    block += ("\n".join(f"- {item}" for item in interface) if interface else "- none") + "\n"
    named = [path for path in spec_named_paths(spec_text) if path not in interface]
    if named:
        block += (
            "State paths the spec names (the locked scenarios may read them; add the ones that do not exist yet): "
            f"{', '.join(named)}\n"
        )
    return block


def format_author_review(
    plan_text: str, lock_rows: Sequence[AuditRow], lock_count: int, run_lines: Sequence[str]
) -> str:
    """The review brief section of the test author: the test plan, the lock status and the watcher's run lines."""
    fence = "```"
    out = (
        "\n## Test author (task 222)\nOpen every PNG of the Scenario runs section with Read and state what it shows."
        "\n\n### Test plan\n" + (plan_text.strip() if plan_text else "(no test plan)") + "\n"
    )
    if lock_rows:
        status = "\n".join(f"- {row.text}" for row in lock_rows)
    elif lock_count:
        status = f"lock intact: {lock_count} locked scenario(s) unchanged"
    else:
        status = "no lock file"
    out += "\n### Lock status\n" + status + "\n"
    runs = f"{fence}\n" + "\n".join(run_lines) + f"\n{fence}" if run_lines else "(none)"
    return out + "\n### Watcher scenario runs\n" + runs + "\n"


def _read_job_file(root: Path, pattern: str, num: str) -> str:
    target = root / author_path(pattern, num)
    return target.read_text(encoding="utf-8") if pattern and target.exists() else ""


def author_review_text(root: Path, num: str, settings: AuthorSettings) -> str:
    """The review section from the files of a job (plan, lock, run lines)."""
    lock = _read_job_file(root, settings.lock, num)
    runs = [line for line in re.split(r"\r?\n", _read_job_file(root, settings.runs, num)) if line]
    plan = _read_job_file(root, settings.plan, num)
    return format_author_review(plan, lock_audit_rows(root, lock), len(lock_paths(lock)), runs)


def format_revision_brief(objection: str, verdicts: Sequence[str], old: Mapping[str, str], base: str) -> str:
    """The revision section of the author brief: the builder's objection, the report's locked-scenario lines, the old
    scenario files and the rules (still FAIL on the unchanged base; agree = revise, disagree = return the same file)."""
    fence = "```"
    text = "\n## Revision (the builder objected to your locked scenario; one revision per task)\n"
    text += f"The builder's objection:\n{fence}\n{objection}\n{fence}\n"
    lines = "\n".join(verdicts) if verdicts else "(none)"
    text += f"Locked-scenario lines of the builder's report:\n{fence}\n{lines}\n{fence}\n"
    for path in sorted(old):
        text += f"Old scenario {path}:\n{fence}\n{old[path].rstrip()}\n{fence}\n"
    text += (
        f"Rules: the revised scenario must still FAIL on the unchanged base (the commit in {base}) and must prove the "
        "same criteria. If you agree, return the revised file(s). If you disagree, return the same file unchanged and "
        "write your reason outside the blocks; the owner then decides.\n"
    )
    return text


def author_brief(
    num: str,
    spec_text: str,
    settings: AuthorSettings,
    feedback: str = "",
    revision: RevisionInfo | None = None,
    catalogue: Mapping[str, Any] | None = None,
) -> str:
    """The author brief: rules, the feedback of a rejected run, what to read, the spec. A revision adds its section;
    the catalogue adds the step table."""
    allowed = ", ".join(author_path(glob, num) for glob in settings.write_globs)
    text = (
        f"# Test author brief for task {num}\n\nLoad the {settings.skill} skill first and follow it. You write the "
        "tests, someone else builds the feature after you.\n"
    )
    text += (
        "You have no Write tool. Return each file as a block in your final reply: "
        f"{block_help(settings.markers, '<repo path>')}, each marker on its own line. Allowed paths: {allowed}; the "
        f"watcher writes them. Scenario ids: {num}-<short>, with tags and `tracker: none`.\n"
    )
    text += (
        f"Read the step catalogue {settings.steps} and the examples {', '.join(settings.examples)}. Do not read the "
        "builder's brief or the implementation; do not guess code. A state path, event or step that does not exist yet "
        "may be used only when the spec lists it under `Interface:`.\n"
    )
    text += (
        "Every scenario must FAIL on the unchanged program: the watcher runs it there and sends it back once when it "
        "passes.\n"
    )
    text += (
        "\nChecks the watcher runs on every file (get them right the first time):\n"
        f"- steps, state paths and events only from {settings.steps}, the spec's `Interface:` list, or a dotted state "
        "path the spec names in backticks (a new one)\n"
        "- when the test plan marks a criterion `visible: yes`: a `screenshot` step after every step that changes what "
        "is visible, right after the expect of the new state and before the next action step\n"
        "- counts the setup can reach: an `expect_event ... min N` the setup cannot produce fails with and without the "
        "feature (unreachable precondition)\n"
        "- on the unchanged program it must fail AT the expect on the new behaviour, not at an earlier step\n"
        "- every answer carries the scenario file block, also after a rejection\n"
        "- every parameter of a step from the table below (unknown names, missing required ones and wrong types are "
        f"rejected); a `wait` / `WaitFor` of at most {MAX_WAIT_SECONDS} s\n"
    )
    if catalogue:
        text += (
            f"\n## Steps and their parameters (from {settings.steps})\n`expect` filters use only the parameter names "
            f"listed here (there is no `contains`).\n\n{format_step_table(catalogue)}"
        )
    if revision:
        text += format_revision_brief(revision.objection, revision.verdicts, revision.old, revision.base)
    if feedback:
        text += f"\n## Sent back (your first run was rejected)\n{feedback}\n\nYour answer: {NEED_FILE_LINE}.\n"
    return text + f"\n## Spec\n{spec_text.strip()}\n"


def author_prompt(num: str, settings: AuthorSettings, reports_rel: str = "Docs/Reports") -> str:
    return (
        f"You are the test author of task {num} in this repo's automated workflow; you do not build it. Read "
        f"{reports_rel}/testauthor-brief-{num}.md first, load the {settings.skill} skill and follow it. You have no "
        "Write tool: return the files the brief names as file blocks in your final reply. Nobody is watching: do not "
        "ask questions."
    )


def author_run_args(pattern: Sequence[str], scenario_id: str) -> list[str]:
    """Run arguments with {sid} = the scenario id."""
    return [item.replace("{sid}", scenario_id) for item in pattern]


def _matching_files(root: Path, pattern: str) -> list[tuple[str, Path]]:
    folder, leaf = posixpath.split(pattern)
    base = root / folder if folder else root
    if not base.is_dir():
        return []
    names = sorted(entry.name for entry in base.iterdir() if entry.is_file() and fnmatch.fnmatchcase(entry.name, leaf))
    return [((f"{folder}/{name}" if folder else name), base / name) for name in names]


def author_files(root: Path, num: str, settings: AuthorSettings) -> list[str]:
    """The author's scenario files (repo paths) matching the .json write globs."""
    out: list[str] = []
    for glob in settings.write_globs:
        if glob.lower().endswith(".json"):
            out += [rel for rel, _ in _matching_files(root, author_path(glob, num).replace("\\", "/"))]
    return out


def move_author_files(
    root: Path, num: str, settings: AuthorSettings, scenarios_top: str, reports_dir: Path
) -> list[str]:
    """When the author fails, move the scenario files it wrote (under the scenarios' top folder) out of the repo into
    <reports>/testauthor-stopped-<num>/. Returns the repo paths moved."""
    moved: list[str] = []
    top = scenarios_top.lower() + "/"
    for glob in settings.write_globs:
        if not glob or not glob.replace("\\", "/").lower().startswith(top):
            continue
        for rel, source in _matching_files(root, author_path(glob, num).replace("\\", "/")):
            if not write_allowed(rel, settings.write_globs, num):
                continue
            target = reports_dir / f"testauthor-stopped-{num}" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
            moved.append(rel)
    return moved


def set_report_section(text: str, heading: str, body: str) -> str:
    """Add or replace a '## <heading>' section of a report before the Stats footer or the usage block."""
    cleaned = re.sub(rf"(?ms)^## {re.escape(heading)}\r?\n.*?(?=^## |^Stats:|^<!-- usage -->|\Z)", "", text)
    section = f"## {heading}\n{body}\n\n"
    tail = re.search(r"(?m)^(Stats:|<!-- usage -->)", cleaned)
    if tail:
        return cleaned[: tail.start()] + section + cleaned[tail.start() :]
    return cleaned.rstrip() + "\n\n" + section


def scenario_revision(
    root: Path,
    num: str,
    settings: AuthorSettings,
    spec_text: str,
    objection: LockedObjection,
    report_text: str,
    author: Callable[[str, int], str],
    check: Callable[[list[str]], Sequence[RedItem]],
) -> RevisionResult:
    """One author revision after a builder objection. author(brief, try) returns the final reply text (the watcher
    runs a session, a test passes a stub); check(files) returns the red gate items of the .json files written (the
    watcher's quality check and run on the task tip, where the builder's feature is, so their PASS is fine).
    The same checks as a first run: file blocks, quality, red gate (one retry, then stop). Unchanged locked files
    mean 'same': nothing is locked again. A stop puts the locked files back."""
    lock_file = root / author_path(settings.lock, num)
    lock = lock_file.read_text(encoding="utf-8")
    entries = lock_entries(lock)
    originals = {path: (root / path).read_text(encoding="utf-8") for path in entries if (root / path).exists()}
    info = RevisionInfo(objection.line, locked_verdict_lines(report_text), originals, f"jobbase-{num}.txt")

    def restore() -> None:
        for path, text in originals.items():
            (root / path).write_bytes(text.encode("utf-8"))

    def stop(note: str) -> RevisionResult:
        restore()
        return RevisionResult("stop", note=note)

    feedback = ""
    for attempt in (1, 2):
        reply = author(author_brief(num, spec_text, settings, feedback, info), attempt)
        received = receive_author_reply(root, num, settings, reply, attempt)
        if received.action == "stop":
            return stop(received.note)
        if received.action == "retry":
            feedback = received.line
            continue
        files = [name for name in received.files if name.lower().endswith(".json")]
        candidates = [*entries, *(name for name in files if name not in entries)]
        changed = [
            name
            for name in candidates
            if name not in entries or not (root / name).exists() or file_sha256(root / name) != entries[name][1]
        ]
        if not changed:
            return RevisionResult("same", reason=author_reason(reply, settings.markers))
        plan_file = root / author_path(settings.plan, num)
        plan = plan_file.read_text(encoding="utf-8") if plan_file.exists() else ""
        decision = red_gate_decision(list(check(files)), attempt, plan_problems(spec_text, plan))
        if decision.action == "stop":
            return stop(decision.note)
        if decision.action == "accept":
            everything = [name for name in candidates if (root / name).exists()]
            new_lock = save_test_lock(root, num, everything, settings, lock_revision(lock) + 1)
            added = [name for name in files if name not in entries]
            return RevisionResult(
                "revised", reason=author_reason(reply, settings.markers), changed=[*lock_changed(new_lock), *added]
            )
        feedback = decision.line
    return stop("test author failed")
