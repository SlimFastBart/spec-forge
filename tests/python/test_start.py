"""Watcher slice 7: the real start_job, tested with a fake builder command (DECISIONS 029)."""

import sys
from pathlib import Path

import pytest

from spec_forge.start import builder_call, make_start_job


def spec(root: Path, name: str) -> Path:
    tasks = root / "Docs" / "Tasks"
    tasks.mkdir(parents=True, exist_ok=True)
    path = tasks / name
    path.write_text("# spec", encoding="utf-8")
    return path


def fake_builder(tmp_path: Path) -> list[str]:
    script = tmp_path / "fake_claude.py"
    script.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    return [sys.executable, str(script)]


def test_the_call_points_at_the_spec_and_uses_the_builder_flags(tmp_path: Path) -> None:
    spec(tmp_path, "012-menu.md")
    argv, log = builder_call("012", tmp_path, "opus", "acceptEdits", None, tmp_path / "logs", ["claude"])
    assert argv[0] == "claude"
    assert "012-menu.md" in argv[argv.index("-p") + 1]
    assert log == tmp_path / "logs" / "run-012.log"


def test_a_missing_spec_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        builder_call("099", tmp_path, "opus", "acceptEdits", None, tmp_path / "logs", ["claude"])


def test_the_started_job_writes_the_flags_it_was_given_to_its_log(tmp_path: Path) -> None:
    spec(tmp_path, "012-menu.md")
    start = make_start_job(fake_builder(tmp_path), tmp_path, "opus", "acceptEdits", 60, tmp_path / "logs")
    assert start("012") == 0
    text = (tmp_path / "logs" / "run-012.log").read_text(encoding="utf-8")
    assert "--output-format" in text
    assert "stream-json" in text
    assert "--max-turns" in text
    assert "012-menu.md" in text


def test_the_builder_call_carries_the_allowed_tools(tmp_path: Path) -> None:
    (tmp_path / "Docs" / "Tasks").mkdir(parents=True)
    (tmp_path / "Docs" / "Tasks" / "012-x.md").write_text("# x\n", encoding="utf-8")
    argv, _ = builder_call(
        "012", tmp_path, "opus", "acceptEdits", None, tmp_path / "logs", ["claude"], allowed_tools=["Bash(npm test:*)"]
    )
    assert argv[argv.index("--allowedTools") + 1] == "Bash(npm test:*)"


def test_the_builder_session_is_stopped_at_the_time_limit(tmp_path: Path) -> None:
    spec(tmp_path, "012-menu.md")
    sleeper = [sys.executable, "-c", "import time; print('up', flush=True); time.sleep(60)"]
    start = make_start_job(sleeper, tmp_path, "opus", "acceptEdits", 60, tmp_path / "logs", timeout=1)
    assert start("012") == 124
    assert "stopped after 1 seconds" in (tmp_path / "logs" / "run-012.log").read_text(encoding="utf-8")
