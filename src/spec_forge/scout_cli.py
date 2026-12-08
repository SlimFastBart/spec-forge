"""The scout command: answers "where is X" from the knowledge base, asks a small read-only model only on a miss.

Port of core/scout.ps1 (DECISIONS 116). Modes: question, refresh, show, dry run, section index, stale report.
The model run is injected (`run_agent(argv, log) -> exit code`, the log is a stream-json file), so tests need no claude.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import uuid
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from spec_forge.job_review import git_lines, job_base
from spec_forge.locks import StateLockTimeout, state_lock
from spec_forge.review import final_result_text
from spec_forge.runner import run_to_log
from spec_forge.scout import ScoutPaths, invoke_scout_lookup
from spec_forge.scout_knowledge import (
    add_scout_knowledge,
    scout_tracked_files,
    set_scout_stale,
    update_section_indexes,
    write_scout_stale_report,
)

RunAgent = Callable[[Sequence[str], Path], int]
LOCK_STALE_SECONDS = 900.0  # a scout that died holding the lock frees it after this
DEFAULT_PATHS = ScoutPaths(Path("Docs/Knowledge"), Path("Docs/CodeMap.md"), Path("Docs/CodeMap"))
_BIG = (
    " Files over 200 lines: find the symbol first ({ix}/*.tsv, Grep -n, or the section index at the top of a "
    "Knowledge doc), then Read with offset and limit; Read a whole file only when it is under 200 lines."
)


class ScoutCommand(NamedTuple):
    prompt: str
    args: list[str]


def scout_command(mode: str, text: str, commit: str, paths: ScoutPaths, stale: str = "") -> ScoutCommand:
    """The prompt and claude arguments of one scout call: haiku, read-only tools, writes only under the knowledge
    folder, a small turn budget, hooks off (a project Stop hook made the scout talk about failing tests)."""
    kb, cm, ix = paths.knowledge.as_posix(), paths.codemap_dir.as_posix(), paths.index.as_posix()
    if mode == "refresh":
        prompt = (
            f"You are the repo scout. Files changed by the last task: {text}. Read only them (a file over 200 lines: "
            "Grep -n its function or class names, then Read those ranges with offset and limit; a Knowledge doc over "
            "200 lines: Read its section index at the top, then only the section you update) and update the matching "
            f"entries in {kb}/*.md (create one small file per area if none fits): one line per symbol 'file | symbol | "
            f"meaning | verified at {commit}'. Fix wrong lines, add new public symbols and hooks. Never edit anything "
            f"except {kb}/*.md; if a file looks wrong, write a line about it into {kb}/notes.md instead. Answer with "
            "one line: what you updated."
        )
    else:
        prompt = (
            f"You are the repo scout. Question: {text}. First read {kb}/*.md and the fitting topic file of {cm}/ "
            f"(index: {paths.codemap.as_posix()}) and answer from them if the entry exists and its file is still "
            f"there. Only when the answer is missing or looks stale, search the repo ({ix}/*.tsv first, then "
            f"Grep/Glob) and write what you found back into {kb}/<area>.md as 'file | symbol | meaning | verified at "
            f"{commit}' lines. Answer only the question. Do not run tests, do not edit code, do not discuss test "
            "failures. Answer format, nothing else, at most 8 lines: 'file:line-range | symbol | one line of meaning' "
            "(the builder will Read with offset/limit for those ranges). Never edit anything outside "
            f"{kb}. Answer with the best verified file:line within 8 tool calls. Never read lock files "
            f"({paths.reports.as_posix()}/scout.lock, {kb}/.lock): they are busy. Always give repo-relative paths "
            "with the folder."
        )
        if stale:
            prompt += f" These knowledge entries are stale (symbol not found any more): re-check and fix them: {stale}"
    prompt += _BIG.format(ix=ix)
    turns = "14" if mode == "refresh" else "20"
    args = [
        "--model", "haiku", "--permission-mode", "default", "--max-turns", turns,
        "--settings", '{"disableAllHooks":true}',
        "--allowedTools", f"Read,Grep,Glob,Write({kb}/**),Edit({kb}/**)",
        "--disallowedTools", "Bash",
    ]  # fmt: skip
    return ScoutCommand(prompt, args)


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    return done.stdout.strip() if done.returncode == 0 else ""


def _tsv(
    path: Path, now: datetime, caller: str, mode: str, turns: object, tokens: object, cost: object, status: str
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    row = "\t".join([now.isoformat(timespec="seconds"), caller, mode, str(turns), str(tokens), str(cost), status])
    with path.open("a", encoding="utf-8") as handle:
        handle.write(row + "\n")


def _result_numbers(lines: Sequence[str]) -> tuple[object, object, object]:
    for line in reversed(lines):
        if '"result"' in line:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and event.get("type") == "result":
                usage = event.get("usage") or {}
                keys = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                tokens = sum(int(usage.get(k) or 0) for k in keys)
                return event.get("num_turns", 0), tokens, event.get("total_cost_usd", 0)
    return 0, 0, 0


def run_scout(
    root: Path,
    *,
    question: str = "",
    refresh: str = "",
    caller: str = "manual",
    paths: ScoutPaths = DEFAULT_PATHS,
    run_agent: RunAgent | None = None,
    now: datetime | None = None,
    out: Callable[[str], None] = print,
    lock_wait: float = 60.0,
) -> int:
    """One scout call; returns the exit code (0 answered or partial, 1 no answer)."""
    moment = now or datetime.now()
    lock = root / paths.reports / "scout.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with state_lock(lock, "scout", timeout=lock_wait, stale_after=LOCK_STALE_SECONDS):
            return _scout_locked(root, question, refresh, caller, paths, run_agent, moment, out)
    except StateLockTimeout:
        out(f"scout: knowledge base is locked by another scout for over {int(lock_wait)} s")
        return 1


def _scout_locked(
    root: Path,
    question: str,
    refresh: str,
    caller: str,
    paths: ScoutPaths,
    run_agent: RunAgent | None,
    moment: datetime,
    out: Callable[[str], None],
) -> int:
    mode = "refresh" if refresh else "question"
    text = refresh or question
    commit = _git(root, "rev-parse", "--short", "HEAD")
    reports = root / paths.reports
    calls = reports / "scout_calls.tsv"
    stale_text = ""
    keywords = ""
    if mode == "question":
        found = invoke_scout_lookup(root, question, paths)
        if found.stale:
            set_scout_stale(root, paths, found.stale)
            update_section_indexes(root / paths.knowledge)
            stale_text = "; ".join(f"{e.file} | {e.symbol}" for e in found.stale[:8])
        if found.hits:
            for hit in found.hits:
                out(hit)
            _tsv(calls, moment, caller, mode, 0, 0, 0, "kb")
            return 0
        for hit in found.stale_hits:
            out(hit)
        keywords = ", ".join(k.word for k in found.keywords if not k.alias)
    if run_agent is None:
        run_agent = lambda argv, log: run_to_log(argv, log, root)  # noqa: E731
    cmd = scout_command(mode, text, commit, paths, stale_text)
    (root / paths.knowledge).mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)
    log = reports / "scout-call.log"
    run_agent(["claude", "-p", cmd.prompt, *cmd.args, "--output-format", "stream-json", "--verbose"], log)
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []
    with (reports / "run-scout.log").open("a", encoding="utf-8") as handle:
        handle.write(f"scout-call {mode} {moment.isoformat(timespec='seconds')}\n" + "\n".join(lines) + "\n")
    answer = final_result_text(lines)
    turns, tokens, cost = _result_numbers(lines)
    status, code = "none", 1
    if '"subtype":"error_max_turns"' in "".join(lines).replace(" ", ""):
        status, code = "partial", 0
        out("scout: stopped at the turn limit")
    elif answer:
        out(answer)
        if mode == "question":
            tracked = scout_tracked_files(root, {})
            added = add_scout_knowledge(
                root, question, answer, commit, keywords, paths, moment, tracked, lambda: uuid.uuid4().hex[:8]
            )
            out(f"scout: lines written {added.valid} of {added.total}")
            if added.total == 0:
                out("scout: answer not in file:line | symbol | meaning format")
            elif added.valid == 0:
                out("scout: no valid line (junk or missing file), nothing written")
            else:
                status, code = "ok", 0
        else:
            status, code = "ok", 0
    else:
        out(f"scout: no answer (see {paths.reports.as_posix()}/run-scout.log)")
    _tsv(calls, moment, caller, mode, turns, tokens, cost, status)
    update_section_indexes(root / paths.knowledge)
    return code


def refresh_after_job(
    root: Path, job: str, run_agent: RunAgent, paths: ScoutPaths = DEFAULT_PATHS, now: datetime | None = None
) -> bool:
    """Refresh the knowledge base for the files a job changed (base..HEAD, knowledge and report files left out).
    Only for a project that has a knowledge folder; the scout never fails the job: any problem returns False."""
    if not (root / paths.knowledge).is_dir():
        return False
    try:
        base = job_base(root, job, "HEAD", "", paths.reports.as_posix()).sha
        if not base:
            return False
        skip = (paths.knowledge.as_posix() + "/", paths.reports.as_posix() + "/")
        files = [f for f in git_lines(root, "diff", "--name-only", base, "HEAD") if not f.startswith(skip)]
        if not files:
            return False
        code = run_scout(root, refresh=",".join(files), caller=f"job-{job}", paths=paths, run_agent=run_agent, now=now)
    except (OSError, ValueError):
        return False
    return code == 0


def main(argv: Sequence[str] | None = None, run_agent: RunAgent | None = None) -> int:
    parser = argparse.ArgumentParser(prog="spec_forge.scout_cli")
    parser.add_argument("--root", default=".")
    parser.add_argument("-q", "--question", default="")
    parser.add_argument("--refresh", default="", help="comma separated files changed by the last task")
    parser.add_argument("--caller", default="manual")
    parser.add_argument("--show", default="", help="print a committed file (git show HEAD:path), no model")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--section-index", action="store_true")
    parser.add_argument("--stale-report", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    paths = DEFAULT_PATHS
    if args.show:
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", args.show) or ".." in args.show:
            print("scout: bad path")
            return 2
        shown = subprocess.run(["git", "-C", str(root), "show", f"HEAD:{args.show}"], check=False)
        return shown.returncode
    if args.section_index:
        print(f"scout: section index rebuilt in {update_section_indexes(root / paths.knowledge)} file(s)")
        return 0
    if args.stale_report:
        count = write_scout_stale_report(root, paths, datetime.now())
        print(f"scout: {count} stale knowledge references, list in scout-stale.md (reports folder)")
        return 0
    if not args.question and not args.refresh:
        print('usage: scout_cli -q "<question>" | --refresh "<file,file>" | --show <path> [--dry-run]')
        return 2
    if args.dry_run:
        mode = "refresh" if args.refresh else "question"
        cmd = scout_command(mode, args.refresh or args.question, _git(root, "rev-parse", "--short", "HEAD"), paths)
        print(f"DRYRUN: claude -p <scout prompt> {' '.join(cmd.args)}")
        print(cmd.prompt)
        return 0
    return run_scout(
        root, question=args.question, refresh=args.refresh, caller=args.caller, paths=paths, run_agent=run_agent
    )


if __name__ == "__main__":
    sys.exit(main())
