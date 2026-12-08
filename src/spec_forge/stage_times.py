"""Where a task spends its minutes, part 1: interventions, durations, verify times and job file names (DECISIONS 082).

Port of the first part of core/stage_times_lib.ps1. Everything reads only what is already on disk; a missing source
gives None for that stage (printed n/a), never an exception. Times are naive local datetimes, as Get-Date was.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from spec_forge.md_table import md_table

log = logging.getLogger(__name__)

# Owner and planner interventions, one tab-separated line each in interventions.log: <ISO time>, kind, job, who.
INTERVENTION_KINDS = ("approve", "continue", "redo", "ok", "queue-repair", "dashboard-restart")
_LINE_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")
_LINE_JOB = re.compile(r"\d{3}|-|[A-Za-z]+\d+")
_STAMP = "%Y-%m-%dT%H:%M:%S"


@dataclass(frozen=True)
class Intervention:
    time: str
    kind: str
    job: str
    who: str


@dataclass
class InterventionCounts:
    per_job: dict[str, int] = field(default_factory=dict)
    unassigned: int = 0


@dataclass(frozen=True)
class VerifyTimes:
    build: int = 0
    tests: int = 0
    index: int = 0
    other: int = 0
    runs: int = 0


def add_intervention(
    reports_dir: Path, kind: str, job: str = "-", who: str = "owner", now: datetime | None = None
) -> bool:
    """Append one line to interventions.log; True when written. Never raises: a logging failure must not break the
    caller. An unknown kind is not written."""
    try:
        if kind not in INTERVENTION_KINDS:
            return False
        reports_dir.mkdir(parents=True, exist_ok=True)
        moment = (now or datetime.now()).strftime(_STAMP)
        fields = [moment, kind, re.sub(r"[\t\r\n]", " ", job or "-"), re.sub(r"[\t\r\n]", " ", who)]
        with (reports_dir / "interventions.log").open("ab") as handle:
            handle.write(("\t".join(fields) + "\n").encode("utf-8"))
    except OSError as error:
        log.warning("add_intervention failed: %s", error)
        return False
    return True


def read_interventions(reports_dir: Path) -> list[Intervention]:
    """The good lines of interventions.log; malformed lines are skipped."""
    file = reports_dir / "interventions.log"
    if not file.exists():
        return []
    out: list[Intervention] = []
    for line in file.read_text(encoding="utf-8").splitlines():
        cols = line.split("\t")
        if (
            len(cols) != 4
            or not _LINE_TIME.fullmatch(cols[0])
            or cols[1] not in INTERVENTION_KINDS
            or not _LINE_JOB.fullmatch(cols[2])
            or not cols[3]
        ):
            continue
        out.append(Intervention(*cols))
    return out


def intervention_counts(lines: list[Intervention]) -> InterventionCounts:
    """Interventions per job, and how many have no job ('-')."""
    counts = InterventionCounts()
    for line in lines:
        if line.job == "-":
            counts.unassigned += 1
        else:
            counts.per_job[line.job] = counts.per_job.get(line.job, 0) + 1
    return counts


def get_secs(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None:
        return None
    return round((end - start).total_seconds())


def format_dur(seconds: float | None) -> str:
    """'n/a', '5s', '2m05s' (minutes keep counting past 60), a minus sign for a negative span."""
    if seconds is None:
        return "n/a"
    whole = round(float(seconds))
    negative = whole < 0
    whole = abs(whole)
    text = f"{whole}s" if whole < 60 else f"{whole // 60}m{whole % 60:02d}s"
    return f"-{text}" if negative else text


_VERIFY_START = re.compile(r'(?m)(?:^|(?<!\\)"|(?<!\\)\\n)Verify started ')


def verify_times(text: str, since: datetime | None) -> VerifyTimes | None:
    """Verify step seconds of one run log, only for verify runs that started at or after since; None when there is
    none. Only real starts count (line start, after an unescaped quote or a JSON newline), each start time once."""
    if not text:
        return None
    seen: set[str] = set()
    totals = {"build": 0, "tests": 0, "index": 0, "other": 0}
    runs = 0
    for chunk in _VERIFY_START.split(text)[1:]:
        match = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", chunk)
        if not match or match.group(1) in seen:
            continue
        if since is not None and datetime.strptime(match.group(1), _STAMP) < since:
            continue
        times = re.search(r"TIMES: ((?:[A-Z-]+ \d+ s(?:, )?)+)", chunk)
        if not times:
            continue
        seen.add(match.group(1))
        runs += 1
        for step in re.finditer(r"([A-Z-]+) (\d+) s", times.group(1)):
            key = {"BUILD": "build", "TESTS": "tests", "INDEX": "index"}.get(step.group(1), "other")
            totals[key] += int(step.group(2))
    return VerifyTimes(**totals, runs=runs) if runs else None


def done_run_name(name: str, at: datetime) -> str:
    """Done job file name; milliseconds, so two runs of one job in the same second keep two files."""
    return f"{name}-{at.strftime('%Y%m%d-%H%M%S')}-{at.microsecond // 1000:03d}.run"


def parse_done_run_name(file: str) -> tuple[str, datetime] | None:
    """(job number, start) of a numbered done job file, the old whole-second names too; None for any other name."""
    match = re.fullmatch(r"(\d{3})-(\d{8}-\d{6})(?:-(\d{3}))?\.run", file)
    if not match:
        return None
    start = datetime.strptime(match.group(2), "%Y%m%d-%H%M%S")
    if match.group(3):
        start += timedelta(milliseconds=int(match.group(3)))
    return match.group(1), start


def missing_verify_line(log_text: str, verify_text: str, since: datetime | None) -> str:
    """A verify whose output went to a file never reached the run log. The run-log line carrying the start, TIMES and
    VERIFY lines of last_verify.txt, or '' when the log has that run's TIMES already, the verify started before
    `since` or has no TIMES line."""
    started = re.search(r"Verify started (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", verify_text)
    times = re.search(r"(?m)^TIMES: [^\r\n]+", verify_text)
    if not started or not times:
        return ""
    at = started.group(1)
    if since is not None and datetime.strptime(at, _STAMP) < since:
        return ""
    for chunk in re.split("Verify started ", log_text):
        if chunk.startswith(at) and re.search(r"TIMES: [A-Z]", chunk):
            return ""
    verdict = re.search(r"(?m)^VERIFY: [^\r\n]+", verify_text)
    text = "\n".join(
        part for part in (f"Verify started {at}", times.group(0), verdict.group(0) if verdict else "") if part
    )
    return json.dumps(
        {"type": "watcher", "subtype": "verify_times", "text": text}, separators=(",", ":"), ensure_ascii=False
    )


def add_missing_verify_times(reports_dir: Path, name: str, since: datetime | None) -> bool:
    """The finish step of a numbered job: append that line to run-<name>.log; True when it did."""
    log_file = reports_dir / f"run-{name}.log"
    verify_file = reports_dir / "last_verify.txt"
    if not log_file.exists() or not verify_file.exists():
        return False
    line = missing_verify_line(log_file.read_text(encoding="utf-8"), verify_file.read_text(encoding="utf-8"), since)
    if not line:
        return False
    with log_file.open("ab") as handle:
        handle.write((line + "\n").encode("utf-8"))
    return True


def setup_end(
    brief_time: datetime | None, log_created: datetime | None, start: datetime | None, log_end: datetime | None = None
) -> datetime | None:
    """The end of setup. The branch switch at the job's end rewrites the brief, so its time is the job end; the run
    log is created right after the brief and never rewritten, so its creation time wins when it is after the start
    and earlier than the brief. A retried job appends to the log of its first attempt: a brief within 2 minutes of the
    log end then gives None (n/a), not the job length."""
    if (
        log_created is not None
        and start is not None
        and log_created >= start
        and (brief_time is None or log_created < brief_time)
    ):
        return log_created
    if brief_time is not None and log_end is not None and brief_time >= log_end - timedelta(seconds=120):
        return None
    return brief_time


def usage_minutes(report: str) -> float | None:
    """Model minutes from the total row of the usage block the watcher writes into the report."""
    match = re.search(r"(?m)^\| \*\*total\*\* \|[^|]*\|[^|]*\|\s*([\d.]+)\s*\|", report)
    return float(match.group(1)) if match else None


# The thresholds in seconds (the one place). Queue counts only the part while the watcher was idle.
STAGE_LIMITS = {"queue": 120, "model": 720, "verify": 240, "post": 90}
STAGE_KINDS = ("queue", "setup", "model", "verify", "post", "merge")


@dataclass(frozen=True)
class DeniedShape:
    """One refused command: its shape (first two words) and whether it was chained (| && ; > here-doc)."""

    shape: str
    chained: bool


@dataclass
class StageFacts:
    """What the files say about one finished numbered job; any time may be None. The efficiency fields (tools per
    turn, index and grep counts, turns and so on) are carried through to the row and filled by the run-log reader."""

    num: str
    start: datetime | None = None
    queued: datetime | None = None
    brief: datetime | None = None
    end: datetime | None = None
    commit: datetime | None = None
    merge: datetime | None = None
    post_last: datetime | None = None
    model_min: float | None = None
    verify: VerifyTimes | None = None
    scout_sec: int | None = None
    post_steps: dict[str, int] | None = None
    interventions: int = 0
    tpt: float | None = None
    tool_min: float | None = None
    idx_first: bool | None = None
    index_miss: int | None = None
    explore: int | None = None
    greps: int | None = None
    greps_edit: int | None = None
    denied: int | None = None
    measure: int | None = None
    edits: int | None = None
    tools: int | None = None
    single: int | None = None
    pairs: int | None = None
    turns: int | None = None
    brief_bytes: int | None = None
    turn_counts: dict[str, int] | None = None
    edit_run: int | None = None
    denied_shapes: list[DeniedShape] = field(default_factory=list)


@dataclass
class StageRow:
    num: str
    wait: int | None
    queue: int | None
    setup: int | None
    model: int | None
    verify: int | None
    v: VerifyTimes | None
    post: int | None
    scout: int | None
    post_steps: dict[str, int] | None
    merge: int | None
    total: int | None
    interventions: int
    tpt: float | None
    tool_min: float | None
    idx_first: bool | None
    index_miss: int | None
    explore: int | None
    greps: int | None
    greps_edit: int | None
    denied: int | None
    measure: int | None
    edits: int | None
    tools: int | None
    single: int | None
    pairs: int | None
    turns: int | None
    brief_bytes: int | None
    turn_counts: dict[str, int] | None
    edit_run: int | None
    gap_seconds: int | None = None
    slowest: str = ""
    over: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class StageTop:
    stage: str
    total: float
    avg: float
    over: int


@dataclass(frozen=True)
class ToolMinutes:
    wall: float
    api: float
    tool: float


@dataclass(frozen=True)
class StageCells:
    """The per-job stage seconds of the first table of stage-times.md."""

    num: str
    scout: int | None
    build: int | None
    verify: int | None
    review: int | None


def stage_row(f: StageFacts, prev_end: datetime | None = None) -> StageRow:
    """One row from the facts of a job: stage seconds, the slowest stage and the stages over their limit. prev_end is
    the previous job's model end (the watcher is idle from then on)."""
    verify = f.verify.build + f.verify.tests + f.verify.index + f.verify.other if f.verify else None
    model: int | None = None
    if f.model_min is not None and f.model_min > 0:
        # a 0.0 usage total, or usage under the verify time, cannot be split: n/a, never negative
        model = round(f.model_min * 60 - (verify or 0))
        if model < 0:
            model = None
    idle_from = f.queued
    if prev_end is not None and f.queued is not None and prev_end > f.queued:
        idle_from = prev_end
    last = f.post_last if f.post_last is not None else f.merge if f.merge is not None else f.end
    row = StageRow(
        num=f.num,
        wait=get_secs(f.queued, f.start),
        queue=get_secs(idle_from, f.start),
        setup=get_secs(f.start, f.brief),
        model=model,
        verify=verify,
        v=f.verify,
        post=get_secs(f.end, f.post_last),
        scout=f.scout_sec,
        post_steps=f.post_steps,
        merge=get_secs(f.commit, f.merge),
        total=get_secs(f.queued, last),
        interventions=int(f.interventions),
        tpt=f.tpt,
        tool_min=f.tool_min,
        idx_first=f.idx_first,
        index_miss=f.index_miss,
        explore=f.explore,
        greps=f.greps,
        greps_edit=f.greps_edit,
        denied=f.denied,
        measure=f.measure,
        edits=f.edits,
        tools=f.tools,
        single=f.single,
        pairs=f.pairs,
        turns=f.turns,
        brief_bytes=f.brief_bytes,
        turn_counts=f.turn_counts,
        edit_run=f.edit_run,
    )
    # the start stamp has whole seconds, the queued time has fractions
    row.wait = 0 if row.wait is not None and row.wait < 0 else row.wait
    row.queue = 0 if row.queue is not None and row.queue < 0 else row.queue
    best = -1
    for kind in STAGE_KINDS:
        value = getattr(row, kind)
        if value is not None and value > best:
            best = value
            row.slowest = kind
    row.over = [k for k, limit in STAGE_LIMITS.items() if getattr(row, k) is not None and getattr(row, k) > limit]
    return row


def stage_rows(facts: Sequence[StageFacts]) -> list[StageRow]:
    """Rows in start order; each knows the previous job's model end and the gap to the next job's start."""
    ordered = sorted(facts, key=lambda f: f.start or datetime.min)
    rows: list[StageRow] = []
    previous: datetime | None = None
    for index, f in enumerate(ordered):
        row = stage_row(f, previous)
        if index + 1 < len(ordered):
            row.gap_seconds = get_secs(f.end, ordered[index + 1].start)
        rows.append(row)
        if f.end is not None:
            previous = f.end
    return rows


def stage_top(rows: Sequence[StageRow], n: int = 3) -> list[StageTop]:
    """The stages that cost the most over the rows, sorted by total, at most n."""
    out: list[StageTop] = []
    for kind in STAGE_KINDS:
        values = [getattr(row, kind) for row in rows if getattr(row, kind) is not None]
        if not values:
            continue
        total = sum(values)
        out.append(StageTop(kind, total, total / len(values), sum(1 for row in rows if kind in row.over)))
    return sorted(out, key=lambda item: item.total, reverse=True)[:n]


def verify_runs_avg(rows: Sequence[StageRow]) -> float | None:
    """Average verify runs per job over the rows that have a verify; None = none."""
    runs = [float(row.v.runs) for row in rows if row.v]
    return round(sum(runs) / len(runs), 1) if runs else None


def row_avg(rows: Sequence[StageRow], key: str) -> float | None:
    """Average of a row field over the rows that have it, one decimal; None = none."""
    values = [float(getattr(row, key)) for row in rows if getattr(row, key) is not None]
    return round(sum(values) / len(values), 1) if values else None


def tool_minutes(text: str) -> ToolMinutes | None:
    """Minutes of one run log from its result lines (the only ones with duration_api_ms; field order varies):
    wall = duration_ms, api = duration_api_ms, tool = wall minus api, summed over the sessions of the job."""
    wall = api = 0.0
    count = 0
    for line in re.split(r"\r?\n", text):
        api_match = re.search(r'"duration_api_ms"\s*:\s*(\d+)', line)
        wall_match = re.search(r'"duration_ms"\s*:\s*(\d+)', line)
        if not api_match or not wall_match:
            continue
        wall += float(wall_match.group(1))
        api += float(api_match.group(1))
        count += 1
    if not count:
        return None
    return ToolMinutes(round(wall / 60000, 2), round(api / 60000, 2), round((wall - api) / 60000, 2))


def stage_span(cell: str) -> int | None:
    """Seconds of a stage-times cell ('8m44s', '54s', '1h02m03s', '2m11s (2/119/8/2 s, 2 runs)'); None for n/a."""
    match = re.match(r"\s*(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", cell)
    if match is None or not any(match.groups()):
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def read_stage_rows(reports_dir: Path) -> list[StageCells]:
    """The per-job stage seconds of the first table of stage-times.md; no file means no rows."""
    file = reports_dir / "stage-times.md"
    if not file.exists():
        return []
    table_lines: list[str] = []
    for line in file.read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            table_lines.append(line)
        elif table_lines:
            break
    table = md_table(table_lines)
    if not table.head:
        return []
    head = table.head

    def column(prefix: str) -> int:
        return next((i for i, name in enumerate(head) if name.startswith(prefix)), -1)

    index = {
        key: column(prefix)
        for key, prefix in (
            ("num", "Job"),
            ("scout", "Setup"),
            ("build", "Model"),
            ("verify", "Verify"),
            ("review", "Post-job"),
        )
    }

    def cell(row: list[str], key: str) -> str:
        i = index[key]
        return row[i] if 0 <= i < len(row) else ""

    return [
        StageCells(
            num=cell(row, "num").strip(),
            scout=stage_span(cell(row, "scout")),
            build=stage_span(cell(row, "build")),
            verify=stage_span(cell(row, "verify")),
            review=stage_span(cell(row, "review")),
        )
        for row in table.rows
    ]


def _created(path: Path) -> datetime | None:
    """The creation time of a file where the platform gives it (Windows, macOS); None elsewhere."""
    birth = getattr(path.stat(), "st_birthtime", None)
    return datetime.fromtimestamp(birth) if birth is not None else None


def _mtime(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime)


def stage_facts(
    root: Path, reports_rel: str = "Docs/Reports", tasks_rel: str = "Docs/Tasks", last: int = 0
) -> list[StageFacts]:
    """The facts of every finished numbered job from the files under root:
    inbox/done/NNN-<start stamp>.run (mtime = queued, stamp = start), brief-NNN.md (setup done), run-NNN.log (model
    done, verify steps, tool minutes), NNN.md usage block (model minutes), .git/logs/HEAD (task commit and merge
    times), housekeeping.log (post-job lines). A missing source gives None for that stage. last above 0 reads only the
    newest jobs plus two (the previous end and a job without a log). The run-log job statistics and the turn audit are
    not read here."""
    reports = root / reports_rel
    tasks = root / tasks_rel
    jobs: dict[str, tuple[datetime, datetime]] = {}
    done = tasks / "inbox" / "done"
    for file in sorted(done.glob("*.run")) if done.is_dir() else []:
        parsed = parse_done_run_name(file.name)
        if parsed is None or not file.is_file():
            continue
        number, start = parsed
        if number not in jobs or jobs[number][1] < start:
            jobs[number] = (_mtime(file), start)
    reflog: list[tuple[datetime, str]] = []
    head = root / ".git" / "logs" / "HEAD"
    if head.exists():
        for line in head.read_text(encoding="utf-8", errors="replace").splitlines():
            found = re.search(r"> (\d+) [+-]\d{4}\t(.*)$", line)
            if found:
                reflog.append((datetime.fromtimestamp(int(found.group(1))), found.group(2)))
    housekeeping: list[tuple[datetime, str]] = []
    hk_file = reports / "housekeeping.log"
    if hk_file.exists():
        for line in hk_file.read_text(encoding="utf-8").splitlines():
            found = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d) (.*)$", line)
            if found:
                housekeeping.append((datetime.strptime(found.group(1), _STAMP), found.group(2)))
    redo: list[str] = []
    verdicts = reports / "owner_verdicts.txt"
    if verdicts.exists():
        redo = [
            m.group(1)
            for m in (re.match(r"(\d{3}) REDO ", line) for line in verdicts.read_text(encoding="utf-8").splitlines())
            if m
        ]
    logged = intervention_counts(read_interventions(reports))
    queue_file = tasks / "QUEUE.md"
    queue = queue_file.read_text(encoding="utf-8") if queue_file.exists() else ""
    ordered = sorted(jobs.items(), key=lambda item: item[1][1])
    if last > 0:
        ordered = ordered[-(last + 2) :]
    facts: list[StageFacts] = []
    for number, (queued, start) in ordered:
        job = StageFacts(num=number, queued=queued, start=start)
        brief = reports / f"brief-{number}.md"
        if brief.exists() and _mtime(brief) >= start:
            job.brief = _mtime(brief)
            job.brief_bytes = brief.stat().st_size
        log_file = reports / f"run-{number}.log"
        if log_file.exists() and _mtime(log_file) >= start:
            job.end = _mtime(log_file)
            log_text = log_file.read_text(encoding="utf-8", errors="replace")
            job.verify = verify_times(log_text, start)
            minutes = tool_minutes(log_text)
            job.tool_min = minutes.tool if minutes else None
        if job.brief:
            created = _created(log_file) if log_file.exists() else None
            job.brief = setup_end(job.brief, created, start, job.end)
        report = reports / f"{number}.md"
        if report.exists() and _mtime(report) >= start:
            report_text = report.read_text(encoding="utf-8")
            job.model_min = usage_minutes(report_text)
            job.index_miss = len(re.findall(r"(?m)^[\s*-]*Index miss:", report_text))
        for moment, message in reflog:
            if moment < start:
                continue
            lowered = message.lower()
            if lowered.startswith(f"commit: task {number}:") and job.merge is None:
                job.commit = moment  # the last task commit before the merge
            elif lowered.startswith(f"merge task/{number}-") and job.merge is None:
                job.merge = moment
        spec = next(iter(sorted(tasks.glob(f"{number}-*.md"))), None) if tasks.is_dir() else None
        job.interventions = redo.count(number)
        if spec is not None:
            text = spec.read_text(encoding="utf-8")
            auto = re.search(rf"(?m)^\| {number} \|.*auto-continued (\d)/2", queue)
            auto_count = int(auto.group(1)) if auto else 0
            job.interventions += len(re.findall(r"(?m)^## Owner feedback \(dashboard", text))
            job.interventions += max(0, len(re.findall(r"(?m)^## Continue \(dashboard", text)) - auto_count)
        if number in logged.per_job:
            job.interventions = logged.per_job[number]
        facts.append(job)
    # post-job lines: after this job's model end, before the next job's end, at most 10 minutes later
    for index, job in enumerate(facts):
        if job.end is None:
            continue
        following = next((f.end for f in facts[index + 1 :] if f.end is not None), None)
        steps: dict[str, int] = {}
        for moment, text in housekeeping:
            if (
                moment < job.end
                or moment > job.end + timedelta(minutes=10)
                or (following is not None and moment >= following)
            ):
                continue
            if job.post_last is None or moment > job.post_last:
                job.post_last = moment
            step = re.match(r"post-job: (housekeeping|slow tests|scout refresh) done in (\d+) s", text)
            if step:
                steps[step.group(1)] = steps.get(step.group(1), 0) + int(step.group(2))
        if steps:
            job.post_steps = steps
            job.scout_sec = steps.get("scout refresh")
    return facts


def _cell(value: float | None) -> str:
    return "n/a" if value is None else f"{float(value):.1f}"


def format_post_step_table(rows: Sequence[StageRow]) -> str:
    """Per job the post-job stage and the seconds of each step; n/a = no line (skipped, pending, or an older job)."""
    lines = [
        "## Post-job steps",
        f"| Job | Post-job | {' | '.join(POST_STEPS)} |",
        "|---|---|" + "---|" * len(POST_STEPS),
    ]
    for row in rows:
        cells = [f"{row.post_steps[k]} s" if row.post_steps and k in row.post_steps else "n/a" for k in POST_STEPS]
        lines.append(f"| {row.num} | {format_dur(row.post)} | {' | '.join(cells)} |")
    return "\n".join(lines)


# The post-job steps; each logs 'post-job: <step> done in N s' to housekeeping.log when it ran.
POST_STEPS = ("housekeeping", "slow tests", "scout refresh")


def format_stage_report(
    rows: Sequence[StageRow], last: int, now: datetime, unassigned: int = 0, coverage_line: str = ""
) -> str:
    """The markdown report of the last `last` finished jobs: one row per job, the top slow stages, averages, owner
    interventions and the post-job step table. The run-log efficiency columns (tools per turn, index, greps, turns)
    are not in this report until their reader is ported."""
    count = len(rows)
    limits = ", ".join(f"{name} > {format_dur(limit)}" for name, limit in STAGE_LIMITS.items())
    out = [
        f"# Stage times (last {last} jobs)",
        "",
        f"Written by spec-forge at {now.strftime(_STAMP)}. Times come from files already on disk (job files, brief, "
        "run log, usage block, git reflog, housekeeping.log); n/a = no timestamp for that stage.",
        f"Limits: {limits}. Queue = wait in the inbox since the run file was written or released from hold (idle part "
        "in brackets: only that counts). Model = usage minutes minus verify (n/a when the usage block has no minutes). "
        "Post-job = model end to the last housekeeping.log line (scout in brackets).",
        "",
        "| Job | Queue (idle) | Setup | Model | Verify (build/tests/index/other) | Post-job (scout) | Merge | Total "
        "| Slowest | Over limit | Tool min |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        verify = (
            f"{format_dur(row.verify)} ({row.v.build}/{row.v.tests}/{row.v.index}/{row.v.other} s, {row.v.runs} runs)"
            if row.v
            else "n/a"
        )
        post = f"{format_dur(row.post)} ({format_dur(row.scout)})" if row.scout is not None else format_dur(row.post)
        over = ", ".join(f"**{k}**" for k in row.over) if row.over else "-"
        out.append(
            f"| {row.num} | {format_dur(row.wait)} ({format_dur(row.queue)}) | {format_dur(row.setup)} | "
            f"{format_dur(row.model)} | {verify} | {post} | {format_dur(row.merge)} | {format_dur(row.total)} | "
            f"{row.slowest or 'n/a'} | {over} | {_cell(row.tool_min)} |"
        )
    out += ["", "## Top slow stages", "| Stage | Total | Avg per job | Jobs over limit |", "|---|---|---|---|"]
    out += [f"| {t.stage} | {format_dur(t.total)} | {format_dur(t.avg)} | {t.over} |" for t in stage_top(rows, 3)]
    out.append("")
    verify_avg = verify_runs_avg(rows)
    out.append(
        f"Verify runs per job (last {count}): {f'avg {verify_avg:g}' if verify_avg is not None else 'n/a'}. Target 1.0."
    )
    sizes = [f"{row.num} {row.brief_bytes}" for row in rows if row.brief_bytes is not None]
    out.append(
        f"Brief bytes per job (last {count}): {', '.join(sizes) if sizes else 'n/a'}. Cap 40 KB without the spec text."
    )
    tool_avg = row_avg(rows, "tool_min")
    out.append(
        f"Tool minutes per job (last {count}): {f'avg {tool_avg:.1f}' if tool_avg is not None else 'n/a'}. Wall minus "
        "API time from the run log result lines."
    )
    if coverage_line:
        out.append(coverage_line)
    out.append("")
    with_interventions = [row for row in rows if row.interventions > 0]
    total = sum(row.interventions for row in with_interventions)
    parts = [f"{row.num} x{row.interventions}" for row in with_interventions]
    if unassigned > 0:
        parts.append(f"unassigned x{unassigned}")
    out.append(
        f"Owner interventions (last {count} jobs): {total + unassigned} total in {len(with_interventions)} jobs"
        f"{' (' + ', '.join(parts) + ')' if parts else ''}. Source: interventions.log (jobs older than the log: "
        "inferred from Continue and Redo sections and REDO lines)."
    )
    out += ["", format_post_step_table(rows), ""]
    return "\n".join(out)


def format_refused_report(facts: Sequence[StageFacts], now: datetime, top: int = 10) -> str:
    """refused-commands.md: the most frequent refused shapes over the given job facts (count, how many chained,
    which jobs)."""
    jobs = [f for f in facts if f.denied is not None]
    by_shape: dict[str, dict[str, Any]] = {}
    total = 0
    for job in jobs:
        for denied in job.denied_shapes:
            total += 1
            entry = by_shape.setdefault(denied.shape, {"count": 0, "chained": 0, "jobs": {}})
            entry["count"] += 1
            entry["chained"] += 1 if denied.chained else 0
            entry["jobs"][job.num] = entry["jobs"].get(job.num, 0) + 1
    average = f"{total / len(jobs):.1f}" if jobs else "n/a"
    out = [
        f"# Refused commands (last {len(jobs)} jobs)",
        "",
        f"Written by spec-forge at {now.strftime(_STAMP)} from the permission_denials array of each run log's result "
        "line. Shape = first 2 words of the command (a leading cd dir &&, VAR=x prefixes and the powershell switches "
        "-NoProfile, -ExecutionPolicy x, -File dropped); chained = it had | && ; > a here-doc or `$(.",
        "",
        f"Refused calls: {total} in {len(jobs)} jobs (avg {average} per job). Target 2 or less.",
        "",
        "| # | Shape | Count | Chained | Jobs |",
        "|---|---|---|---|---|",
    ]
    ranked = sorted(by_shape.items(), key=lambda item: (-item[1]["count"], item[0]))[:top]
    for position, (shape, entry) in enumerate(ranked, start=1):
        names = ", ".join(f"{num} x{n}" if n > 1 else num for num, n in entry["jobs"].items())
        cell = shape.replace("|", "\\|").replace("`", "'")
        out.append(f"| {position} | {cell} | {entry['count']} | {entry['chained']} | {names} |")
    return "\n".join(out) + "\n"


def write_stage_times(
    root: Path,
    last: int = 10,
    now: datetime | None = None,
    reports_rel: str = "Docs/Reports",
    tasks_rel: str = "Docs/Tasks",
) -> str:
    """Write stage-times.md (last `last` jobs) and refused-commands.md (last 15 jobs) into the reports folder and
    return the stage text."""
    moment = now or datetime.now()
    facts = stage_facts(root, reports_rel, tasks_rel, max(last, 15))
    rows = [row for row in stage_rows(facts) if row.total is not None][-last:]
    unassigned = intervention_counts(read_interventions(root / reports_rel)).unassigned
    text = format_stage_report(rows, last, moment, unassigned)
    reports = root / reports_rel
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "stage-times.md").write_bytes(text.encode("utf-8"))
    refused = sorted((f for f in facts if f.denied is not None), key=lambda f: f.start or datetime.min)[-15:]
    (reports / "refused-commands.md").write_bytes(format_refused_report(refused, moment).encode("utf-8"))
    return text
