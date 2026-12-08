"""Merge a task with the owner's choices from the resolver card (DECISIONS 094).

Port of Resolve-TaskMerge (core/merge_lib.ps1). The merge is made in a temp worktree; the batch branch only moves by a
fast-forward, so a refusal at any step leaves the checkout and the branches as they were.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from spec_forge.branch_plan import (
    any_spec_text,
    base_branch,
    base_conflict,
    check_base_branch_name,
    get_spec_branch,
    is_batch_branch,
    spec_deps_text,
    task_branch_plan,
    task_spec_text,
)
from spec_forge.branch_write import CompleteResult, complete_trial_task, merge_into_branch, set_spec_branch_words
from spec_forge.completed_marks import add_completed_mark
from spec_forge.job_review import git_lines
from spec_forge.merge_carry import (
    hide_untracked_copies,
    restore_carry_files,
    restore_task_data_files,
    save_carry_files,
    show_untracked_copies,
    split_git_output,
)
from spec_forge.merge_conflicts import (
    Resolved,
    add_merge_record,
    format_merge_refusal,
    merge_card,
    merge_card_path,
    merge_worktree_path,
    post_job_child,
    read_merge_conflict,
    remove_merge_worktree,
    resolve_merge_conflicts,
    save_merge_conflict,
)
from spec_forge.merge_rules import (
    DataRels,
    default_path_kinds,
    merge_data_paths,
    merge_queue_text,
    read_path_kinds,
)
from spec_forge.merge_state import branch_merged, set_merge_refusal, task_branch_name
from spec_forge.release import invoke_release_follow
from spec_forge.settings import read_agent_settings


class MergeOutcome(NamedTuple):
    ok: bool
    code: int
    msg: str
    release: str = ""


def _no(msg: str) -> MergeOutcome:
    return MergeOutcome(False, 409, msg)


def _git(root: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False).returncode


def resolve_task_merge(
    root: Path,
    num: str,
    choices: Mapping[str, str] | None,
    rels: DataRels,
    settings_file: Path,
    *,
    by: str = "owner",
    running: str = "",
    now: datetime,
    procs: Sequence[str] = (),
    status: str = "",
    temp_dir: Path | None = None,
) -> MergeOutcome:
    """Merge task `num` into the batch branch with the owner's choice per code file (path -> 'task' | 'keep').
    `running` names a running job, `procs` are the live command lines and `status` the status text (the FINISHING
    guard). Refusals are 409 and change nothing."""
    reports = root / rels.reports
    card = read_merge_conflict(reports, num)
    if card is None:
        return _no(f"no open merge conflict for {num}; press Mark completed")
    if running:
        return _no(f"a job is running ({running}), try again after it")
    child = post_job_child(procs, str(root), status)
    if child:
        return _no(f"the last job's {child} is still running (FINISHING); try again after it, nothing merged")
    branch = task_branch_name(root, num)
    if branch_merged(root, branch, "HEAD"):
        return _no(f"{num} is already merged")
    batch = next(iter(git_lines(root, "rev-parse", "--abbrev-ref", "HEAD")), "")
    if not is_batch_branch(batch, settings_file):
        return _no(f"the checkout is on '{batch}', not on the batch branch (auto/...); nothing merged")
    picked: dict[str, str] = {}
    for entry in card.get("files", []):
        if entry.get("kind") != "code":
            continue
        value = (choices or {}).get(entry["path"], "")
        if value not in ("task", "keep"):
            return _no(f"decide every code file first: {entry['path']}")
        picked[entry["path"]] = value
    kinds = read_path_kinds(settings_file, default_path_kinds(rels))
    wt = (temp_dir or Path(tempfile.gettempdir())) / f"merge-{num}-{uuid.uuid4().hex[:8]}"
    if _git(root, "worktree", "add", "-q", "--detach", str(wt), "HEAD") != 0:
        return _no("could not create the temp worktree; nothing changed")
    done: list[Resolved] = []
    try:
        if (
            _git(wt, "-c", "merge.conflictStyle=diff3", "merge", "-q", "--no-ff", "-m", f"Merge task {num}", branch)
            != 0
        ):
            nums = [str(n) for n in card.get("nums", [])]
            res = resolve_merge_conflicts(wt, num, nums, merge_data_paths(settings_file, rels), picked, kinds["union"])
            if res.left:
                return _no(
                    f"new conflicts since the card was made: {', '.join(res.left)}; press Mark completed again. "
                    "Nothing changed."
                )
            if _git(wt, "commit", "-q", "--no-edit") != 0:
                return _no("the merge commit failed; nothing changed")
            done = list(res.done)
        sha = next(iter(git_lines(wt, "rev-parse", "HEAD")), "")
        hidden = hide_untracked_copies(root, sha, rels)
        carry = save_carry_files(root, sha, kinds, merge=True)
        nums = [str(n) for n in card.get("nums", [])]
        if carry.blocked:
            restore_carry_files(root, carry, nums)
            show_untracked_copies(root, hidden)
            return _no(
                f"your own uncommitted changes in {', '.join(carry.blocked)} would be overwritten; "
                "commit, stash or discard them first. Nothing changed."
            )
        moved = _git(root, "merge", "-q", "--ff-only", sha) == 0
        restore_carry_files(root, carry, nums)
        show_untracked_copies(root, hidden)
        if not moved:
            return _no(
                "the batch branch could not be fast-forwarded (local changes in the merged files?); nothing changed"
            )
    finally:
        remove_merge_worktree(root, wt)
    add_merge_record(reports, num, done, by, now)
    merge_card_path(reports, num).unlink(missing_ok=True)  # the card is answered
    (reports / f"refusal-{num}.txt").unlink(missing_ok=True)
    release = invoke_release_follow(root, num, batch, reports, read_agent_settings(settings_file))
    line = add_completed_mark(reports, num, "COMPLETED", now)
    text = f"{num} merged with your choices ({release.text})"
    return MergeOutcome(True, 200, f"{text}. {line}" if line else text, release.state)


def mark_worktree_path(root: Path, num: str, temp_dir: Path | None = None) -> Path:
    """The temp worktree of a Mark completed during a job: next to the merge agent's merge-NNN, as mark-NNN."""
    return merge_worktree_path(root, num, temp_dir).parent / f"mark-{num}"


def clear_mark_merge_worktrees(root: Path, temp_dir: Path | None = None) -> list[str]:
    """Remove every leftover mark-NNN worktree of root (a crash mid-merge) and prune. Returns the removed paths."""
    folder = mark_worktree_path(root, "000", temp_dir).parent
    removed: list[str] = []
    if folder.is_dir():
        for entry in sorted(p for p in folder.iterdir() if p.is_dir() and p.name.startswith("mark-")):
            remove_merge_worktree(root, entry)
            removed.append(str(entry))
    _git(root, "worktree", "prune")
    return removed


def _git_out(root: Path, *args: str) -> tuple[int, list[str]]:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    return done.returncode, (done.stdout + done.stderr).splitlines()


def _head(root: Path) -> str:
    return next(iter(git_lines(root, "rev-parse", "--abbrev-ref", "HEAD")), "")


def _has_ref(root: Path, name: str) -> bool:
    return bool(git_lines(root, "rev-parse", "-q", "--verify", f"refs/heads/{name}"))


def _mid_merge(root: Path) -> bool:
    return bool(git_lines(root, "rev-parse", "-q", "--verify", "MERGE_HEAD"))


def _open_deps(root: Path, deps: str, into: str) -> list[str]:
    """Dependencies whose task branch is not merged into `into` yet."""
    found = []
    for dep in re.findall(r"\d{3}", deps):
        branch = task_branch_name(root, dep)
        if branch and not branch_merged(root, branch, into):
            found.append(dep)
    return found


def _deps_of(root: Path, rels: DataRels, num: str, spec: str) -> str:
    return spec_deps_text(task_spec_text(root / rels.tasks, num) or spec)


def complete_task_merge(
    root: Path,
    num: str,
    rels: DataRels,
    settings_file: Path,
    *,
    running: str = "",
    now: datetime,
    procs: Sequence[str] = (),
    status: str = "",
    temp_dir: Path | None = None,
    expect: str = "",
    code_dir: str = "agent",
) -> CompleteResult:
    """Mark completed: merge task `num` into its batch branch and write the completed mark. A trial is only marked, a
    task with its own Base: lands there, a job running on another branch gets the merge in a temp worktree. Refusals
    are 409 and change nothing (bookkeeping conflicts are resolved by rule, a code conflict leaves a resolver card).
    `expect` is the batch tip the worktree variant expects; `code_dir` is the folder whose change asks for a restart."""
    if not re.fullmatch(r"\d{3}", num):
        raise ValueError(f"bad mark '{num}' 'COMPLETED'")
    reports = root / rels.reports
    branch = task_branch_name(root, num)
    spec = any_spec_text(root, root / rels.tasks, rels.tasks, num)
    plan = task_branch_plan(root, spec, settings_file)
    head = _head(root)

    def no(msg: str, files: Sequence[str] = ()) -> CompleteResult:
        return CompleteResult(False, 409, msg, files=list(files))

    def refuse(result: CompleteResult) -> CompleteResult:
        set_merge_refusal(reports, num, result.msg)
        return result

    if plan.trial:
        if running and branch:
            return no(f"a job is running ({running}), try again after it")
        return complete_trial_task(root, num, branch, reports, now)
    own = plan.own and plan.base != head
    if own and branch and not _has_ref(root, plan.base):
        return refuse(no(f"Base: no local branch '{plan.base}'; nothing merged"))
    tip_ref = "HEAD"
    if not own and running and not is_batch_branch(head, settings_file):
        bb = base_branch(root, settings_file)
        if bb and _has_ref(root, bb):
            tip_ref = bb
    if branch_merged(root, branch, plan.base if own else tip_ref):
        (reports / f"refusal-{num}.txt").unlink(missing_ok=True)
        return CompleteResult(True, 200, add_completed_mark(reports, num, "COMPLETED", now))
    if running and running == num:
        return no(f"its own job is running ({running}), try again after it; nothing merged")
    if running and tip_ref != "HEAD":
        return complete_task_merge_in_worktree(
            root, num, branch, tip_ref, spec, running, rels, settings_file, now, temp_dir, expect, code_dir
        )
    if running:
        return no(f"a job is running ({running}), try again after it")
    child = post_job_child(procs, str(root), status)
    if child:
        return no(f"the last job's {child} is still running (FINISHING); try again after it, nothing merged")
    batch = head
    if own:
        ok, why = check_base_branch_name(root, plan.base)
        if not ok:
            return refuse(no(f"Base: {why}; nothing merged"))
        deps = spec_deps_text(spec)
        conflict = base_conflict(root, spec, deps, settings_file, root / rels.tasks, rels.tasks)
        if conflict:
            return refuse(no(f"release refused: {conflict}"))
        waiting = _open_deps(root, deps, plan.base)
        if waiting:
            return no(f"complete {', '.join(waiting)} first")
        into = merge_into_branch(root, num, branch, plan.base, temp_dir)
        if not into.ok:
            return refuse(no(into.msg, into.files))
        (reports / f"refusal-{num}.txt").unlink(missing_ok=True)
        line = add_completed_mark(reports, num, "COMPLETED", now)
        prefix = f"{line}; " if line else ""
        return CompleteResult(
            True, 200, f"{prefix}{num} {into.msg} (its own base; nothing else moved)", merged=True, release="merged"
        )
    if not is_batch_branch(batch, settings_file):
        return no(
            f"the checkout is on '{batch}', not on the batch branch ({base_branch(root, settings_file)}); "
            "nothing merged"
        )
    restore_task_data_files(root, num, rels)  # its spec (deps) and QUEUE row need the files its unmerged commit holds
    deps = _deps_of(root, rels, num, spec)
    conflict = base_conflict(root, spec, deps, settings_file, root / rels.tasks, rels.tasks)
    if conflict:
        return refuse(no(f"release refused: {conflict}"))
    waiting = _open_deps(root, deps, batch)
    if waiting:
        return no(f"complete {', '.join(waiting)} first")
    nums = [num, *re.findall(r"\d{3}", deps)]
    hidden = hide_untracked_copies(root, branch, rels)
    kinds = read_path_kinds(settings_file, default_path_kinds(rels))
    carry = save_carry_files(root, branch, kinds, merge=True)
    if carry.blocked:
        restore_carry_files(root, carry, nums)
        show_untracked_copies(root, hidden)
        return refuse(
            no(
                f"merge of {branch} into {batch} refused, nothing changed: your own uncommitted changes in "
                f"{', '.join(carry.blocked)} would be overwritten; commit, stash or discard them first",
                carry.blocked,
            )
        )
    if _git(root, "merge", "-q", "--ff-only", branch) != 0:
        code, output = _git_out(
            root, "-c", "merge.conflictStyle=diff3", "merge", "-q", "--no-ff", "-m", f"Merge task {num}", branch
        )
        if code != 0:
            files = [p for p in git_lines(root, "diff", "--name-only", "--diff-filter=U") if p]
            res = None
            done = False
            if files and _mid_merge(root):
                res = resolve_merge_conflicts(
                    root, num, nums, merge_data_paths(settings_file, rels), None, kinds["union"]
                )
                if not res.left:
                    done = _git(root, "commit", "-q", "--no-edit") == 0
            if not done:
                card = None
                if res and res.left:
                    card = merge_card(root, num, branch, batch, nums, res, now)
                    save_merge_conflict(reports, num, card)
                    files = list(res.left)
                if _mid_merge(root):
                    _git(root, "merge", "--abort")
                mid = _mid_merge(root)  # never say 'nothing changed' over a half merge
                restore_carry_files(root, carry, nums)
                show_untracked_copies(root, hidden)
                warnings, errors = split_git_output(output)
                if card:
                    why = format_merge_refusal(card)
                elif files:
                    why = f"conflicts in: {', '.join(files)}"
                else:
                    why = re.sub(r"\s+", " ", " ".join(errors)).strip()
                state = (
                    "git merge --abort failed, the repo is still mid-merge (run git merge --abort)"
                    if mid
                    else "nothing changed"
                )
                result = no(f"merge of {branch} into {batch} refused, {state}: {why}", files)
                result.card = card
                result.warnings = warnings
                return refuse(result)
            if res:
                add_merge_record(reports, num, res.done, "the watcher (bookkeeping rule)", now)
    restore_carry_files(root, carry, nums)
    (reports / f"refusal-{num}.txt").unlink(missing_ok=True)
    release = invoke_release_follow(root, num, batch, reports, read_agent_settings(settings_file))
    line = add_completed_mark(reports, num, "COMPLETED", now)
    text = f"{line}; {release.text}" if line else f"{num} {release.text}"
    return CompleteResult(True, 200, text, merged=True, release=release.state)


def complete_task_merge_in_worktree(
    root: Path,
    num: str,
    branch: str,
    batch: str,
    spec: str,
    running: str,
    rels: DataRels,
    settings_file: Path,
    now: datetime,
    temp_dir: Path | None = None,
    expect: str = "",
    code_dir: str = "agent",
) -> CompleteResult:
    """Mark completed of task num while a job runs on another branch: `batch` is merged with `branch` in a detached temp
    worktree (bookkeeping conflicts by rule, a code conflict leaves the resolver card), the shared QUEUE row of num and
    the completed mark go into the merge commit, then refs/heads/<batch> moves by compare-and-swap on `expect` (its tip
    now by default) and the release branch follows. The shared checkout is never touched; the worktree is removed."""
    reports = root / rels.reports

    def no(msg: str, files: Sequence[str] = ()) -> CompleteResult:
        return CompleteResult(False, 409, msg, files=list(files))

    def refuse(result: CompleteResult) -> CompleteResult:
        set_merge_refusal(reports, num, result.msg)
        return result

    deps = _deps_of(root, rels, num, spec)
    conflict = base_conflict(root, spec, deps, settings_file, root / rels.tasks, rels.tasks)
    if conflict:
        return refuse(no(f"release refused: {conflict}"))
    waiting = _open_deps(root, deps, batch)
    if waiting:
        return no(f"complete {', '.join(waiting)} first")
    nums = [num, *re.findall(r"\d{3}", deps)]
    old = expect or next(iter(git_lines(root, "rev-parse", "-q", "--verify", f"refs/heads/{batch}")), "")
    wt = mark_worktree_path(root, num, temp_dir)
    remove_merge_worktree(root, wt)
    done: list[Resolved] = []
    line = ""
    new = ""
    try:
        wt.parent.mkdir(parents=True, exist_ok=True)
        if _git(root, "worktree", "add", "-q", "--detach", str(wt), old) != 0:
            return no("could not create the temp merge worktree; nothing merged")
        code, output = _git_out(
            wt,
            "-c",
            "merge.conflictStyle=diff3",
            "merge",
            "-q",
            "--no-ff",
            "--no-commit",
            "-m",
            f"Merge task {num}",
            branch,
        )
        if code != 0:
            files = [p for p in git_lines(wt, "diff", "--name-only", "--diff-filter=U") if p]
            if not files:
                errors = split_git_output(output)[1]
                why = re.sub(r"\s+", " ", " ".join(errors)).strip()
                return refuse(no(f"merge of {branch} into {batch} refused, nothing changed: {why}"))
            kinds = read_path_kinds(settings_file, default_path_kinds(rels))
            res = resolve_merge_conflicts(wt, num, nums, merge_data_paths(settings_file, rels), None, kinds["union"])
            if res.left:
                card = merge_card(wt, num, branch, batch, nums, res, now)
                save_merge_conflict(reports, num, card)
                result = no(
                    f"merge of {branch} into {batch} refused, nothing changed: {format_merge_refusal(card)}", res.left
                )
                result.card = card
                return refuse(result)
            done = list(res.done)
        shared = root / rels.tasks / "QUEUE.md"
        queue_in_wt = wt / rels.tasks / "QUEUE.md"
        if shared.exists():  # the merged task's row from the shared QUEUE (the watcher's copy), no other row
            theirs = queue_in_wt.read_text(encoding="utf-8-sig") if queue_in_wt.exists() else ""
            text = merge_queue_text(theirs, shared.read_text(encoding="utf-8-sig"), [num])
            queue_in_wt.write_bytes(text.encode("utf-8"))
            _git(wt, "add", "--", rels.tasks + "/QUEUE.md")
        line = add_completed_mark(wt / rels.reports, num, "COMPLETED", now)
        _git(wt, "add", "--", rels.reports + "/completed.txt")
        if _git(wt, "commit", "-q", "--no-edit") != 0:
            return no("the merge commit failed in the temp worktree; nothing merged")
        new = next(iter(git_lines(wt, "rev-parse", "HEAD")), "")
        if _git(root, "update-ref", f"refs/heads/{batch}", new, old) != 0:
            return refuse(
                no(
                    f"batch moved, try again: {batch} is no longer at {old[:7]} "
                    "(another merge landed first); nothing merged"
                )
            )
    except OSError as error:
        return refuse(no(f"merge of {branch} into {batch} failed ({error}); nothing merged"))
    finally:
        remove_merge_worktree(root, wt)
    if done:
        add_merge_record(reports, num, done, "the watcher (bookkeeping rule)", now)
    (reports / f"refusal-{num}.txt").unlink(missing_ok=True)
    release = invoke_release_follow(root, num, batch, reports, read_agent_settings(settings_file), tip_ref=batch)
    prefix = f"{line}; " if line else ""
    msg = f"{prefix}{num} {release.text}; merged; the running job ({running}) keeps its old base"
    if any(git_lines(root, "diff", "--name-only", old, new, "--", code_dir)):
        msg += "; restart the watcher to load new code"
        try:
            (reports / "watcher_old_code.txt").write_bytes(
                f"restart the watcher to load new code (task {num} merged {code_dir}/ files)".encode()
            )
        except OSError:
            pass
    return CompleteResult(True, 200, msg, merged=True, release=release.state, worktree=True)


def invoke_land_trial(
    root: Path,
    num: str,
    rels: DataRels,
    settings_file: Path,
    *,
    running: str = "",
    now: datetime,
    procs: Sequence[str] = (),
    status: str = "",
    temp_dir: Path | None = None,
) -> CompleteResult:
    """Land this trial: refused while a job runs; trial/NNN-x goes back to task/NNN-x, the spec's Trial word is removed,
    then Mark completed merges it like a normal task."""
    if not re.fullmatch(r"\d{3}", num):
        raise ValueError(f"bad task '{num}'")
    if running:
        return CompleteResult(False, 409, f"a job is running ({running}), try again after it; nothing changed")
    trial_branch = next(
        iter(git_lines(root, "for-each-ref", "--format=%(refname:short)", f"refs/heads/trial/{num}-*")), ""
    )
    spec_file = next(iter(sorted((root / rels.tasks).glob(f"{num}-*.md"))), None)
    spec_text = spec_file.read_text(encoding="utf-8-sig") if spec_file else ""
    if not trial_branch and not (spec_file and get_spec_branch(spec_text)[1]):
        return CompleteResult(False, 409, f"{num} is not a trial")
    if trial_branch:
        if task_branch_name(root, num):
            return CompleteResult(False, 409, f"{num} has a task/ branch already; nothing changed")
        if _git(root, "branch", "-m", trial_branch, "task/" + trial_branch[6:]) != 0:
            return CompleteResult(False, 409, f"rename of {trial_branch} failed; nothing changed")
    if spec_file:
        base, _ = get_spec_branch(spec_text)
        spec_file.write_bytes(set_spec_branch_words(spec_text, base, False).encode("utf-8"))
    result = complete_task_merge(root, num, rels, settings_file, now=now, procs=procs, status=status, temp_dir=temp_dir)
    result.msg = f"trial landed: {result.msg}"
    return result
