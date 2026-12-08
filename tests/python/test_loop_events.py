"""The loop appends one JSON line per job event to an events file: start, finish, interrupted (DECISIONS 134)."""

import json
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from test_loop_queue import NOW, make

from spec_forge.events import append_event
from spec_forge.loop import run_loop


def lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_append_event_writes_one_json_object_per_line(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    append_event(path, NOW, "job_started", job="012")
    append_event(path, NOW, "job_finished", job="012", outcome="green", exit=0)
    first, second = lines(path)
    assert first == {"time": "2026-12-04T14:00:00", "event": "job_started", "job": "012"}
    assert second["outcome"] == "green" and second["exit"] == 0


def test_append_event_without_a_path_does_nothing() -> None:
    append_event(None, NOW, "job_started", job="012")


def test_a_job_logs_its_start_and_its_finish_with_outcome_and_exit_code(tmp_path: Path) -> None:
    settings, _ = make(tmp_path)
    settings = replace(settings, events_file=tmp_path / "events.jsonl")
    run_loop(settings, lambda: None, lambda: NOW, lambda _: 3, lambda _: None, 1, 0, outcome_of=lambda _: "red")
    got = lines(settings.events_file) if settings.events_file else []
    assert [(e["event"], e["job"]) for e in got] == [("job_started", "012"), ("job_finished", "012")]
    assert got[1]["outcome"] == "red" and got[1]["exit"] == 3


def test_a_recovered_job_logs_an_interrupted_event(tmp_path: Path) -> None:
    settings, _ = make(tmp_path, "| 012 | 012-thing.md | running |  |  |\n")
    settings = replace(settings, events_file=tmp_path / "events.jsonl")
    settings.status_file.write_text("2026-12-04T13:00:00 RUNNING 012\n", encoding="utf-8")
    old = datetime.fromisoformat("2026-12-04T12:59:00").timestamp()
    os.utime(settings.inbox / "012.run", (old, old))
    run_loop(settings, lambda: None, lambda: NOW, lambda _: 0, lambda _: None, 1, 0)
    got = lines(settings.events_file) if settings.events_file else []
    assert [(e["event"], e["job"]) for e in got] == [("job_interrupted", "012")]


def test_the_finish_event_and_status_carry_the_time_the_job_ended(tmp_path: Path) -> None:
    settings, _ = make(tmp_path)
    settings = replace(settings, events_file=tmp_path / "events.jsonl")
    times = iter([NOW, NOW, NOW.replace(minute=7), NOW.replace(minute=7), NOW.replace(minute=7)])
    clock = lambda: next(times)  # noqa: E731
    run_loop(settings, lambda: None, clock, lambda _: 0, lambda _: None, 1, 0, outcome_of=lambda _: "green")
    got = lines(settings.events_file) if settings.events_file else []
    assert got[0]["time"] == "2026-12-04T14:00:00"
    assert got[1]["time"] == "2026-12-04T14:07:00"
    assert settings.status_file.read_text(encoding="utf-8").startswith("2026-12-04T14:07:00 DONE 012")
