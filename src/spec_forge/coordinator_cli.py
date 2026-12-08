"""The coordinator command: several projects, one limit view, parallel watcher ticks (DECISIONS 122).

`python -m spec_forge.coordinator_cli --config projects.json [--ticks N] [--interval S] [--locks DIR]`
projects.json: {"slots": 2, "maxFive": 90, "maxWeek": 95, "projects": [{"path": "DIR", "command": "...",
"builderCmd": "claude", "git": true, ...}]}. A project's own spec-forge.json supplies what the entry leaves out.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from spec_forge.coordinator_loop import ProjectRun, run_coordinator
from spec_forge.limit_samples import latest_limit
from spec_forge.watch_cli import STATE_DIR, run_project

_FLAGS = {  # config key -> watch_cli flag
    "command": "--command",
    "builderCmd": "--builder-cmd",
    "settings": "--settings",
    "verifyCommand": "--verify-command",
    "baseBranch": "--base-branch",
    "model": "--model",
    "permissionMode": "--permission-mode",
}


@dataclass(frozen=True)
class ProjectEntry:
    path: Path
    args: list[str]


@dataclass(frozen=True)
class CoordinatorSettings:
    projects: list[ProjectEntry]
    slots: int = 2
    max_five: int = 90
    max_week: int = 95


def read_projects_file(path: Path) -> CoordinatorSettings:
    """Read projects.json; raises ValueError with a plain message when it is missing, not JSON or lists no project."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as error:
        raise ValueError(f"cannot read {path}: {error.strerror}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from error
    if isinstance(data, dict):
        extra = sorted(set(data) - {"projects", "slots", "maxFive", "maxWeek"})
        if extra:
            raise ValueError(f"{path}: unknown key {', '.join(extra)}")
    entries = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{path} lists no projects")
    projects: list[ProjectEntry] = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise ValueError(f"{path}: every project needs a path")
        extra = sorted(set(entry) - {"path", "git"} - set(_FLAGS))
        if extra:
            raise ValueError(f"{path}: project {entry['path']}: unknown key {', '.join(extra)}")
        args = [part for key, flag in _FLAGS.items() if entry.get(key) for part in (flag, str(entry[key]))]
        if entry.get("git"):
            args.append("--git")
        projects.append(ProjectEntry(Path(entry["path"]), args))
    return CoordinatorSettings(
        projects,
        slots=int(data.get("slots", 2)),
        max_five=int(data.get("maxFive", 90)),
        max_week=int(data.get("maxWeek", 95)),
    )


def combined_sample(samples: Sequence[Mapping[str, Any] | None]) -> dict[str, Any] | None:
    """One account-wide sample from the samples of several projects: the highest value of each window, so one
    project's hot log holds all of them back (the limit is the account's, not the project's)."""
    got = [s for s in samples if s is not None]
    if not got:
        return None
    result: dict[str, Any] = {"five": None, "five_resets": None, "seven": None, "seven_resets": None}
    for key in ("five", "seven"):
        best = max((s for s in got if s.get(key) is not None), key=lambda s: s[key], default=None)
        if best is not None:
            result[key], result[f"{key}_resets"] = best[key], best.get(f"{key}_resets")
    return result if result["five"] is not None or result["seven"] is not None else None


def _tick(entry: ProjectEntry) -> Callable[[], list[str]]:
    def run_tick() -> list[str]:
        code, started = run_project(["--project", str(entry.path), *entry.args, "--ticks", "1", "--interval", "0"])
        if code != 0:
            raise RuntimeError(f"watch exited with {code}")
        return started

    return run_tick


def _has_work(inbox: Path) -> Callable[[], bool]:
    return lambda: any(inbox.glob("*.run"))


def project_runs(settings: CoordinatorSettings) -> list[ProjectRun]:
    return [
        ProjectRun(entry.path.name, _has_work(entry.path / STATE_DIR / "inbox"), _tick(entry))
        for entry in settings.projects
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="spec_forge.coordinator_cli")
    parser.add_argument("--config", required=True)
    parser.add_argument("--ticks", type=int, default=1_000_000)
    parser.add_argument("--interval", type=float, default=30.0)
    parser.add_argument("--locks", default="", help="lock folder (default: .spec-forge-locks next to the config)")
    args = parser.parse_args(argv)
    config = Path(args.config)
    try:
        settings = read_projects_file(config)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    locks = Path(args.locks) if args.locks else config.resolve().parent / ".spec-forge-locks"

    def read_sample() -> dict[str, Any] | None:
        now = int(time.time())
        return combined_sample([latest_limit(e.path / "Docs" / "Reports", now) for e in settings.projects])

    run_coordinator(
        project_runs(settings),
        locks,
        read_sample,
        datetime.now,
        time.sleep,
        args.ticks,
        args.interval,
        slots=settings.slots,
        max_five=settings.max_five,
        max_week=settings.max_week,
        on_error=lambda name, error: print(f"coordinator: {name}: {error}", file=sys.stderr),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
