"""Command line for the ported core. Read-only: it reports on files and never writes to them.

  python -m spec_forge.cli queue QUEUE.md --tasks DIR     check each row of a QUEUE file
  python -m spec_forge.cli verdict REPORT.md [--exit-code N] [--over]
  python -m spec_forge.cli limit SAMPLE.json --now 2026-12-03T12:00:00 [--force]
  python -m spec_forge.cli builder SETTING

and the tools, each handed the rest of the arguments (DECISIONS 125); `spec-forge` is the installed command:

  spec-forge watch --project DIR ...        one project's watcher loop
  spec-forge coordinate --config FILE ...   several projects, one limit view
  spec-forge scout -q "where is X"          the knowledge lookup
  spec-forge dashboard --project DIR        the read-only board
  spec-forge eval --cases FILE --work DIR   reference tasks, outcome vs expected

Run with PYTHONPATH=src (or through uv: uv run with PYTHONPATH=src). Exit code 0 = all clean, 1 = problems found.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge import coordinator_cli, dashboard, eval_run, scout_cli, watch_cli
from spec_forge.limit_guard import check_limit_guard
from spec_forge.model_policy import select_builder_model
from spec_forge.queue_rows import get_queue_cells, is_queue_row_valid, repair_queue_row
from spec_forge.verdicts import get_job_red_of, get_report_text_verdict


def cmd_queue(args: argparse.Namespace) -> int:
    lines = Path(args.queue).read_text(encoding="utf-8").splitlines()
    tasks = Path(args.tasks)
    valid = 0
    problems: list[str] = []
    for number, line in enumerate(lines, start=1):
        if get_queue_cells(line) is None:
            continue
        if is_queue_row_valid(line, tasks):
            valid += 1
            continue
        fixed = repair_queue_row(line)
        if fixed:
            problems.append(f"line {number}: repairable -> {fixed}")
        else:
            problems.append(f"line {number}: invalid: {line.strip()}")
    print(f"rows valid: {valid}, problems: {len(problems)}")
    for problem in problems:
        print(problem)
    return 0 if not problems else 1


def cmd_verdict(args: argparse.Namespace) -> int:
    text = Path(args.report).read_text(encoding="utf-8")
    verdict = get_report_text_verdict(text)
    red = get_job_red_of(args.exit_code, args.over, text)
    print(f"verdict: {verdict or 'none'}, job red: {'yes' if red else 'no'}")
    return 0 if not red else 1


def cmd_limit(args: argparse.Namespace) -> int:
    sample: dict[str, Any] | None = json.loads(Path(args.sample).read_text(encoding="utf-8")) if args.sample else None
    now = datetime.fromisoformat(args.now)
    result = check_limit_guard(sample, args.force, args.max_five, args.max_week, now)
    print(
        json.dumps(
            {
                "block": result.block,
                "forced": result.forced,
                "reason": result.reason,
                "until": result.until.isoformat() if result.until else None,
            },
            ensure_ascii=False,
        )
    )
    return 1 if result.block else 0


def cmd_builder(args: argparse.Namespace) -> int:
    pick = select_builder_model(args.setting)
    print(f"{pick.model} ({pick.reason})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="spec_forge",
        description="Read-only checks of the ported agent core.",
        epilog="tools (they take their own options): watch, coordinate, scout, dashboard, eval",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    queue = sub.add_parser("queue", help="check each row of a QUEUE file")
    queue.add_argument("queue")
    queue.add_argument("--tasks", required=True, help="folder with the spec files")
    queue.set_defaults(func=cmd_queue)

    verdict = sub.add_parser("verdict", help="verdict of one report")
    verdict.add_argument("report")
    verdict.add_argument("--exit-code", type=int, default=0)
    verdict.add_argument("--over", action="store_true", help="the job hit its turn budget")
    verdict.set_defaults(func=cmd_verdict)

    limit = sub.add_parser("limit", help="would the limit guard block a new job")
    limit.add_argument("sample", nargs="?", default="", help="JSON sample file (omit when there is none)")
    limit.add_argument("--now", required=True, help="local time, ISO format")
    limit.add_argument("--force", action="store_true")
    limit.add_argument("--max-five", type=int, default=90)
    limit.add_argument("--max-week", type=int, default=95)
    limit.set_defaults(func=cmd_limit)

    builder = sub.add_parser("builder", help="builder model for an owner setting")
    builder.add_argument("setting")
    builder.set_defaults(func=cmd_builder)
    return parser


TOOLS: dict[str, Callable[[Sequence[str]], int]] = {
    "watch": lambda argv: watch_cli.main(list(argv)),
    "coordinate": lambda argv: coordinator_cli.main(argv),
    "scout": lambda argv: scout_cli.main(argv),
    "dashboard": lambda argv: dashboard.main(argv),
    "eval": lambda argv: eval_run.main(argv),
}


def main(argv: list[str] | None = None) -> int:
    args_in = list(sys.argv[1:] if argv is None else argv)
    if args_in and args_in[0] in TOOLS:
        return TOOLS[args_in[0]](args_in[1:])
    args = build_parser().parse_args(args_in)
    code: int = args.func(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
