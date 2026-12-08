"""The merge agent (job merge-NNN): it resolves the real code conflicts of a refused Mark completed in a temp worktree
and leaves a branch merge/NNN-<slug> for the owner's Accept (DECISIONS 099).

Port of core/merge_agent_lib.ps1 and Request-MergeAgent (core/merge_lib.ps1). Bookkeeping files are resolved by rule
first. The owner's checkout, the release branch and the batch branch are never touched before Accept. The agent and the
verify run are callables, so tests use stubs.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from spec_forge.branch_plan import task_spec_text
from spec_forge.branch_write import SimpleResult
from spec_forge.completed_marks import add_completed_mark
from spec_forge.job_review import git_lines
from spec_forge.merge_carry import (
    hide_untracked_copies,
    restore_carry_files,
    save_carry_files,
    show_untracked_copies,
)
from spec_forge.merge_conflicts import (
    Resolved,
    add_merge_record,
    conflict_hunks,
    merge_card_path,
    merge_kind_words,
    merge_worktree_path,
    post_job_child,
    read_merge_conflict,
    remove_merge_worktree,
    resolve_merge_conflicts,
)
from spec_forge.merge_rules import DataRels, default_path_kinds, merge_data_paths, read_path_kinds
from spec_forge.merge_state import task_branch_name
from spec_forge.release import invoke_release_follow
from spec_forge.settings import read_agent_settings
from spec_forge.task_merge import MergeOutcome

_STAMP = "%Y-%m-%dT%H:%M:%S"
_MARKERS = re.compile(r"^(<<<<<<<|>>>>>>>)", re.MULTILINE)


class VerifyResult(NamedTuple):
    passed: bool
    line: str


class NewWorktree(NamedTuple):
    ok: bool
    msg: str
    wt: Path | None
    base: str = ""
    left: list[str] = []  # noqa: RUF012
    done: list[Resolved] = []  # noqa: RUF012


class ReportCheck(NamedTuple):
    stop: str
    missing: list[str]


def _git(root: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False).returncode


def _head(root: Path) -> str:
    return next(iter(git_lines(root, "rev-parse", "--abbrev-ref", "HEAD")), "")


def merge_agent_on(settings_file: Path) -> bool:
    """The setting merge_agent (on by default): off hides the 'Ask the agent to resolve' button and refuses it."""
    return read_agent_settings(settings_file).merge_agent


def merge_agent_state_path(reports_dir: Path, num: str) -> Path:
    """merge-NNN-agent.json: the agent's state of task num (queued | running | ready | needs you)."""
    return reports_dir / f"merge-{num}-agent.json"


def read_merge_agent_state(reports_dir: Path, num: str) -> dict[str, Any] | None:
    file = merge_agent_state_path(reports_dir, num)
    if not re.fullmatch(r"\d{3}", num) or not file.exists():
        return None
    try:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def save_merge_agent_state(reports_dir: Path, num: str, state: Mapping[str, Any]) -> None:
    reports_dir.mkdir(parents=True, exist_ok=True)
    merge_agent_state_path(reports_dir, num).write_bytes(
        json.dumps(state, indent=2, ensure_ascii=False).encode("utf-8")
    )


def new_merge_worktree(
    root: Path,
    num: str,
    branch: str,
    batch: str,
    nums: Sequence[str],
    rels: DataRels,
    settings_file: Path,
    temp_dir: Path | None = None,
) -> NewWorktree:
    """Make the worktree of task num at the tip of `batch` (detached), merge `branch` there with --no-commit (diff3
    markers) and resolve the bookkeeping files by rule. Returns the worktree, the batch sha, the code conflicts left
    and what the rules resolved."""
    wt = merge_worktree_path(root, num, temp_dir)
    remove_merge_worktree(root, wt)  # a leftover of a cut-off run
    base = next(iter(git_lines(root, "rev-parse", "-q", "--verify", f"refs/heads/{batch}")), "")
    if not base or not branch:
        return NewWorktree(False, f"no batch branch '{batch}' or no task branch for {num}", None)
    wt.parent.mkdir(parents=True, exist_ok=True)
    if _git(root, "worktree", "add", "-q", "--detach", str(wt), base) != 0:
        return NewWorktree(False, "could not create the merge worktree", None)
    _git(wt, "-c", "merge.conflictStyle=diff3", "merge", "-q", "--no-commit", "--no-ff", branch)
    kinds = read_path_kinds(settings_file, default_path_kinds(rels))
    res = resolve_merge_conflicts(wt, num, list(nums), merge_data_paths(settings_file, rels), None, kinds["union"])
    return NewWorktree(True, "", wt, base, list(res.left), list(res.done))


def merge_agent_input(
    root: Path, wt: Path, num: str, branch: str, base: str, left: Sequence[str], rels: DataRels
) -> dict[str, Any]:
    """The agent's input: per code file its hunks (both sides and the ancestor), the conflicted file's first 400 lines
    and the test files that name it; the specs and reports of the task and of the batch-side tasks that changed
    those files (commit subjects 'Task NNN')."""
    merge_base = next(iter(git_lines(root, "merge-base", base, branch)), "")
    named = {num: "task branch"}
    files: list[dict[str, Any]] = []
    for path in left:
        file = wt / path
        text = (
            file.read_text(encoding="utf-8-sig", errors="replace")
            if file.is_file() and file.stat().st_size < 2097152
            else ""
        )
        leaf = path.rsplit("/", 1)[-1].lower()
        tests_dir = wt / "Tests"
        tests = []
        if tests_dir.is_dir():
            for test in sorted(p for p in tests_dir.rglob("*") if p.is_file() and p.suffix in (".cs", ".ps1")):
                if leaf in test.read_text(encoding="utf-8", errors="replace").lower():
                    tests.append(test.relative_to(wt).as_posix())
        for side, ref in (("batch branch", base), ("task branch", branch)):
            for subject in git_lines(root, "log", "--format=%s", f"{merge_base}..{ref}", "--", path):
                for found in re.finditer(r"(?i)\btask (\d{3})\b", subject):
                    named.setdefault(found.group(1), side)
        code = "\n".join(text.replace("\r", "").split("\n")[:400])
        files.append({"path": path, "hunks": conflict_hunks(text), "code": code, "tests": tests[:10]})
    tasks = []
    for number, side in named.items():
        report = wt / rels.reports / f"{number}.md"
        tasks.append(
            {
                "num": number,
                "side": side,
                "spec": task_spec_text(wt / rels.tasks, number),
                "report": report.read_text(encoding="utf-8-sig") if report.exists() else "",
            }
        )
    return {"num": num, "branch": branch, "base": base, "files": files, "tasks": tasks}


def format_merge_agent_brief(
    data: Mapping[str, Any], num: str, attempt: int = 1, attempts: int = 2, last_fail: str = ""
) -> str:
    """The brief of the merge agent: the contract (keep both intents, never drop a side silently, smallest edit,
    STOP when both cannot be kept, no force, rebase or skipped test, no commit), the merge-NNN.md format, every
    hunk, the covering tests and both tasks' texts."""

    def cut(text: str, limit: int) -> str:
        return text[:limit] + "\n(cut)" if len(text) > limit else text

    out: list[str] = []
    add = out.append
    add(f"# Merge agent brief: task {num} (attempt {attempt} of {attempts})")
    add("")
    add(
        f"The current folder is a temp git worktree. The batch branch is being merged with {data['branch']} "
        "(git merge --no-commit is in progress). Bookkeeping files (queue, reports, index) are already resolved "
        "by rule; only the files below still have conflict markers."
    )
    add("")
    add("## Contract")
    add("- Keep both intents: every change of the batch side and of the task side stays.")
    add(
        f"- Never drop either side's change silently: Docs/Reports/merge-{num}.md says what you kept from each "
        "side and why."
    )
    add(
        "- Prefer the smallest edit: remove the markers and join both sides; do not refactor and do not touch "
        "other files."
    )
    add(
        "- If two changes cannot both be kept, or both tasks rewrite the same code substantially, do not guess: "
        "write the "
        f"line `STOP: <why>` into Docs/Reports/merge-{num}.md and stop."
    )
    add(
        "- Never force, never rebase, never skip or weaken a test, do not commit: the watcher runs the full "
        "verify profile and commits only when it passes."
    )
    add("- While working run only filtered test runs of the covering tests below.")
    add("")
    add(f"## What to write: Docs/Reports/merge-{num}.md, one section per file")
    add("```")
    add("## <path>")
    add("- From the batch branch: <what you kept>")
    add("- From the task branch: <what you kept>")
    add("- Why: <reason>")
    add("Uncertain: <optional, anything you are not sure about>")
    add("```")
    if last_fail:
        add("")
        add("## The last attempt failed")
        add(last_fail)
    add("")
    add("## Files")
    for entry in data["files"]:
        add(f"### {entry['path']}")
        tests = ", ".join(entry["tests"]) if entry["tests"] else "none found"
        add(f"Covering tests: {tests}")
        for index, hunk in enumerate(entry["hunks"], start=1):
            for label, lines in (
                ("batch branch", hunk["ours"]),
                ("task branch", hunk["theirs"]),
                ("common ancestor", hunk["base"]),
            ):
                add(f"Hunk {index}, {label}:")
                add("```")
                add("\n".join(lines))
                add("```")
        add("Neighbouring code (the file with the markers, first 400 lines):")
        add("```")
        add(entry["code"])
        add("```")
    add("")
    add("## What each task was for")
    for task in data["tasks"]:
        add(f"### Task {task['num']} ({task['side']})")
        if task["spec"]:
            add("Spec:")
            add("```")
            add(cut(task["spec"], 4000))
            add("```")
        if task["report"]:
            add("Report:")
            add("```")
            add(cut(task["report"], 3000))
            add("```")
    return "\n".join(out) + "\n"


def format_merge_agent_prompt(brief_path: str, num: str) -> str:
    """The prompt of the merge agent's claude call."""
    return (
        f"You are the merge agent for task {num}. Read the brief {brief_path} and follow it exactly. "
        "Work only in the current folder."
    )


def merge_report_sections(text: str) -> list[dict[str, str]]:
    """The per-file sections of merge-NNN.md: path, batch, task, why, uncertain."""
    sections: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in text.replace("\r", "").split("\n"):
        head = re.match(r"^##\s+(.+?)\s*$", line)
        if head:
            if current:
                sections.append(current)
            current = {"path": head.group(1).strip("`"), "batch": "", "task": "", "why": "", "uncertain": ""}
            continue
        if current is None:
            continue
        for key, pattern in (
            ("batch", r"^\s*-\s*From the batch branch:\s*(.*)$"),
            ("task", r"^\s*-\s*From the task branch:\s*(.*)$"),
            ("why", r"^\s*-\s*Why:\s*(.*)$"),
            ("uncertain", r"^\s*Uncertain:\s*(.*)$"),
        ):
            found = re.match(pattern, line)
            if found:
                current[key] = found.group(1).strip()
                break
    if current:
        sections.append(current)
    return sections


def check_merge_report(text: str, paths: Sequence[str]) -> ReportCheck:
    """The check of merge-NNN.md against the code paths: the STOP reason ('' = none) and the paths without a section
    that has batch, task and why."""
    stop = re.search(r"^STOP:\s*(.+)$", text, re.MULTILINE)
    sections = merge_report_sections(text)
    missing = [p for p in paths if not any(s["path"] == p and s["batch"] and s["task"] and s["why"] for s in sections)]
    return ReportCheck(stop.group(1).strip() if stop else "", missing)


def invoke_merge_agent_claude(
    claude: str, wt: Path, prompt: str, log: Path, model: str = "opus", turns: int = 60, settings: str = ""
) -> int:
    """One claude call of the merge agent in the worktree (edits allowed); the stream goes to `log`. `claude` may be a
    stub script (tests). Returns the exit code."""
    args = [claude, "-p", prompt, "--model", model, "--permission-mode", "acceptEdits"]
    args += ["--output-format", "stream-json", "--verbose", "--max-turns", str(turns)]
    if settings and Path(settings).exists():
        args += ["--settings", settings]
    done = subprocess.run(args, cwd=wt, capture_output=True, text=True, encoding="utf-8", check=False)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as handle:
        handle.write((done.stdout + done.stderr).encode("utf-8"))
    return done.returncode


def _cut_diff(lines: Sequence[str]) -> str:
    kept = list(lines)
    if len(kept) > 200:
        kept = [*kept[:200], "(diff cut at 200 lines)"]
    return "\n".join(kept)


def invoke_merge_agent_job(
    root: Path,
    num: str,
    rels: DataRels,
    settings_file: Path,
    run_agent: Callable[[Path, Path, int], object],
    run_verify: Callable[[Path], VerifyResult],
    now: datetime,
    attempts: int = 2,
    temp_dir: Path | None = None,
) -> dict[str, Any]:
    """The job merge-NNN: worktree, input, `run_agent(wt, brief_path, attempt)` at most `attempts` times; a resolution
    counts only without markers, with a complete merge-NNN.md and a verify pass. Ready: committed in the worktree,
    branch merge/NNN-<slug>, state 'ready'. Else state 'needs you' and the findings go to the checkout's merge-NNN.md;
    the resolver card stays. The worktree is always removed. Returns the state."""
    reports = root / rels.reports
    state: dict[str, Any] = {
        "num": num,
        "state": "needs you",
        "note": "",
        "base": "",
        "batch": "",
        "branch": "",
        "mergeBranch": "",
        "at": now.strftime(_STAMP),
        "attempts": 0,
        "verify": "",
        "files": [],
        "diffBatch": "",
        "diffTask": "",
    }
    card = read_merge_conflict(reports, num)
    if card is None:
        state["note"] = f"no open merge conflict for {num}"
        save_merge_agent_state(reports, num, state)
        return state
    branch = task_branch_name(root, num)
    state["batch"] = str(card["batch"])
    state["branch"] = branch
    state["mergeBranch"] = f"merge/{num}-{re.sub(r'^task/' + chr(92) + 'd{3}-', '', branch)}"
    fresh = new_merge_worktree(
        root, num, branch, state["batch"], [str(n) for n in card.get("nums", [])], rels, settings_file, temp_dir
    )
    if not fresh.ok or fresh.wt is None:
        state["note"] = fresh.msg
        save_merge_agent_state(reports, num, state)
        return state
    state["base"] = fresh.base
    state["state"] = "running"
    save_merge_agent_state(reports, num, state)
    wt = fresh.wt
    ready = False
    record = reports / f"merge-{num}.md"
    try:
        if not fresh.left:
            state["state"] = "needs you"
            state["note"] = "only bookkeeping conflicts are left: press Mark completed, no agent needed"
            return state
        in_wt = wt / rels.reports / f"merge-{num}.md"
        if record.exists():
            prior = record.read_text(encoding="utf-8-sig")
        elif in_wt.exists():
            prior = in_wt.read_text(encoding="utf-8-sig")
        else:
            prior = ""
        data = merge_agent_input(root, wt, num, branch, fresh.base, fresh.left, rels)
        brief = reports / f"brief-merge-{num}.md"
        fail = ""
        text = ""
        attempt = 1
        while attempt <= attempts and not ready:
            state["attempts"] = attempt
            brief.write_bytes(format_merge_agent_brief(data, num, attempt, attempts, fail).encode("utf-8"))
            in_wt.unlink(missing_ok=True)
            run_agent(wt, brief, attempt)
            text = in_wt.read_text(encoding="utf-8-sig") if in_wt.exists() else ""
            check = check_merge_report(text, fresh.left)
            attempt += 1
            if check.stop:
                state["note"] = f"the agent stopped: {check.stop}"
                break
            marked = [
                p
                for p in fresh.left
                if (wt / p).is_file() and _MARKERS.search((wt / p).read_text(encoding="utf-8", errors="replace"))
            ]
            if marked:
                fail = f"conflict markers left in {', '.join(marked)}"
                continue
            if check.missing:
                fail = (
                    f"Docs/Reports/merge-{num}.md has no complete section (batch, task, why) "
                    f"for {', '.join(check.missing)}"
                )
                continue
            verified = run_verify(wt)
            state["verify"] = verified.line
            if verified.passed:
                ready = True
            else:
                fail = f"verify failed: {verified.line}"
        if not ready:
            if not state["note"]:
                state["note"] = f"not ready after {state['attempts']} attempt(s): {fail}"
            state["state"] = "needs you"
            header = f"# Merge decisions for task {num}\n" if not record.exists() else ""
            body = f"{header}\n## Merge agent: needs you ({now.strftime(_STAMP)})\n{state['note']}\n"
            if text:
                body += f"\n{text.rstrip()}\n"
            reports.mkdir(parents=True, exist_ok=True)
            with record.open("ab") as handle:
                handle.write(body.encode("utf-8"))
            return state
        state["files"] = [
            {k: s[k] for k in ("path", "batch", "task", "why", "uncertain")} for s in merge_report_sections(text)
        ]
        prefix = prior.rstrip() + "\n\n" if prior.strip() else ""
        in_wt.parent.mkdir(parents=True, exist_ok=True)
        in_wt.write_bytes(f"{prefix}{text.rstrip()}\n\nVerify: {state['verify']}\n".encode())
        _git(wt, "add", "-A")
        if _git(wt, "commit", "-q", "-m", f"Merge task {num} (merge agent, verify passed)") != 0:
            state["state"] = "needs you"
            state["note"] = "the merge commit in the worktree failed"
            return state
        sha = next(iter(git_lines(wt, "rev-parse", "HEAD")), "")
        _git(root, "branch", "-f", state["mergeBranch"], sha)
        state["diffBatch"] = _cut_diff(
            git_lines(root, "-c", "core.quotepath=off", "diff", fresh.base, sha, "--", *fresh.left)
        )
        state["diffTask"] = _cut_diff(
            git_lines(root, "-c", "core.quotepath=off", "diff", branch, sha, "--", *fresh.left)
        )
        state["state"] = "ready"
        state["note"] = "verify passed; nothing is merged until you press Accept and complete"
        return state
    finally:
        remove_merge_worktree(root, wt)
        save_merge_agent_state(reports, num, state)


def approve_merge_agent(
    root: Path,
    num: str,
    rels: DataRels,
    settings_file: Path,
    *,
    running: str = "",
    now: datetime,
    procs: Sequence[str] = (),
    status: str = "",
) -> MergeOutcome:
    """Accept and complete: fast-forward the batch branch to merge/NNN-* only while the batch tip is still the agent's
    base (else refused as stale), with the guards and the carry of Mark completed; then the completed mark, the release
    branch follows, the merge branch, card and state are removed."""
    reports = root / rels.reports

    def no(msg: str) -> MergeOutcome:
        return MergeOutcome(False, 409, msg)

    state = read_merge_agent_state(reports, num)
    if state is None or str(state.get("state")) != "ready":
        return no(f"no ready agent resolution for {num}")
    if running:
        return no(f"a job is running ({running}), try again after it")
    child = post_job_child(procs, str(root), status)
    if child:
        return no(f"the last job's {child} is still running (FINISHING); try again after it, nothing merged")
    batch = _head(root)
    if batch != str(state["batch"]):
        return no(f"the checkout is on '{batch}', not on {state['batch']}; nothing merged")
    tip = next(iter(git_lines(root, "rev-parse", "HEAD")), "")
    if tip != str(state["base"]):
        return no(
            f"stale: {batch} moved since the agent started (base {str(state['base'])[:7]}, now {tip[:7]}); "
            "press Discard and ask the agent again. Nothing merged."
        )
    merge_branch = str(state["mergeBranch"])
    sha = next(iter(git_lines(root, "rev-parse", "-q", "--verify", f"refs/heads/{merge_branch}")), "")
    if not sha:
        return no(f"the branch {merge_branch} is gone; press Discard and ask the agent again")
    rel = f"{rels.reports}/merge-{num}.md"
    record = root / rel
    if record.exists():  # the checkout's decisions log is already inside the merge commit
        mine = record.read_text(encoding="utf-8-sig").replace("\r", "").strip()
        theirs = "\n".join(git_lines(root, "show", f"{sha}:{rel}"))
        if mine not in theirs:
            return no(f"{rel} changed since the agent ran; press Discard and ask the agent again. Nothing merged.")
        if (
            subprocess.run(
                ["git", "-C", str(root), "ls-files", "--error-unmatch", "--", rel], capture_output=True, check=False
            ).returncode
            == 0
        ):
            _git(root, "checkout", "-q", "HEAD", "--", rel)
        else:
            record.unlink()
    card = read_merge_conflict(reports, num)
    nums = [str(n) for n in card["nums"]] if card else [num]
    kinds = read_path_kinds(settings_file, default_path_kinds(rels))
    hidden = hide_untracked_copies(root, sha, rels)
    carry = save_carry_files(root, sha, kinds, merge=True)
    if carry.blocked:
        restore_carry_files(root, carry, nums)
        show_untracked_copies(root, hidden)
        return no(
            f"your own uncommitted changes in {', '.join(carry.blocked)} would be overwritten; "
            "commit, stash or discard them first. Nothing merged."
        )
    moved = _git(root, "merge", "-q", "--ff-only", sha) == 0
    restore_carry_files(root, carry, nums)
    show_untracked_copies(root, hidden)
    if not moved:
        return no("the batch branch could not be fast-forwarded; nothing merged")
    _git(root, "branch", "-q", "-D", merge_branch)
    for leftover in (
        merge_agent_state_path(reports, num),
        merge_card_path(reports, num),
        reports / f"refusal-{num}.txt",
    ):
        leftover.unlink(missing_ok=True)
    add_merge_record(reports, num, [Resolved("all code files", "", "agentok")], "owner", now)
    release = invoke_release_follow(root, num, batch, reports, read_agent_settings(settings_file))
    line = add_completed_mark(reports, num, "COMPLETED", now)
    suffix = f" {line}" if line else ""
    return MergeOutcome(True, 200, f"{num} merged with the agent's resolution ({release.text}).{suffix}", release.state)


def clear_merge_agent(root: Path, num: str, rels: DataRels, temp_dir: Path | None = None) -> SimpleResult:
    """Discard: removes the worktree (if any), the merge branch and the agent's state; the resolver card stays for the
    manual choices."""
    reports = root / rels.reports
    state = read_merge_agent_state(reports, num)
    if state is None:
        return SimpleResult(False, 409, f"no agent resolution for {num}")
    if str(state.get("state")) == "running":
        return SimpleResult(False, 409, f"the merge agent is still running for {num}; try again after it")
    remove_merge_worktree(root, merge_worktree_path(root, num, temp_dir))
    if state.get("mergeBranch"):
        _git(root, "branch", "-q", "-D", str(state["mergeBranch"]))
    merge_agent_state_path(reports, num).unlink(missing_ok=True)
    return SimpleResult(
        True,
        200,
        "discarded: the agent's worktree and branch are gone, the batch branch is unchanged; "
        "pick a version per file yourself",
    )


def request_merge_agent(
    root: Path, num: str, rels: DataRels, settings_file: Path, now: datetime, by: str = "owner"
) -> SimpleResult:
    """Ask the agent to resolve: writes the job file inbox/NNN-resolve.md (conflicts, both versions of every hunk)
    and queues inbox/merge-NNN.run (the code paths, one per line; state 'queued'); git is not touched. Refused when the
    setting merge_agent is off, the card has no code file (bookkeeping only) or the agent already has it."""
    reports = root / rels.reports
    card = read_merge_conflict(reports, num)
    if card is None:
        return SimpleResult(False, 409, f"no open merge conflict for {num}")
    if not merge_agent_on(settings_file):
        return SimpleResult(
            False, 409, "the merge agent is off (agent_settings.json merge_agent); pick a version per file"
        )
    code_files = [str(f["path"]) for f in card.get("files", []) if f.get("kind") == "code"]
    if not code_files:
        return SimpleResult(False, 409, "only bookkeeping conflicts, no agent job: press Mark completed")
    existing = read_merge_agent_state(reports, num)
    if existing and str(existing.get("state")) in ("queued", "running", "ready"):
        return SimpleResult(False, 409, f"the merge agent already has {num} ({existing['state']})")
    out = [
        f"# Resolve the merge of task {num}",
        "",
        f"Priority: high   Branch: {card['branch']}   Into: {card['batch']}",
        "",
    ]
    out.append(
        f"Merge {card['batch']} into {card['branch']} on the task branch, merge each hunk below by hand "
        "(keep both intents), "
        f"run the verify profile of the task, commit on {card['branch']}. Do not touch {card['batch']}; "
        "the owner presses Mark completed again."
    )
    out.append("")
    for entry in card.get("files", []):
        out.append(f"## {entry['path']} ({merge_kind_words(entry.get('kind', ''))})")
        for index, hunk in enumerate(entry.get("hunks", []), start=1):
            for label, lines in (
                ("Current (batch branch)", hunk["ours"]),
                ("Task branch", hunk["theirs"]),
                ("Common ancestor", hunk["base"]),
            ):
                out += [f"Hunk {index}, {label}:", "```", "\n".join(lines), "```"]
        out.append("")
    inbox = root / rels.tasks / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / f"{num}-resolve.md").write_bytes(("\n".join(out) + "\n").encode("utf-8"))
    (inbox / f"merge-{num}.run").write_bytes(("\n".join(code_files) + "\n").encode("utf-8"))
    save_merge_agent_state(
        reports,
        num,
        {
            "num": num,
            "state": "queued",
            "note": f"job merge-{num} queued",
            "at": now.strftime(_STAMP),
            "batch": str(card["batch"]),
            "branch": str(card["branch"]),
        },
    )
    add_merge_record(reports, num, [Resolved("all files", "", "agent")], by, now)
    return SimpleResult(
        True,
        200,
        f"job merge-{num} queued: the merge agent resolves {', '.join(code_files)} in a temp worktree and runs verify; "
        "nothing merged until you accept",
    )
