"""The coordinator command (DECISIONS 122): a projects file, one watcher tick per granted project."""

import json
import sys
from pathlib import Path

import pytest

from spec_forge.coordinator_cli import combined_sample, main, read_projects_file


def make_project(root: Path, name: str, jobs: list[str]) -> Path:
    project = root / name
    inbox = project / ".spec-forge" / "inbox"
    inbox.mkdir(parents=True)
    for job in jobs:
        (inbox / f"{job}.run").write_text("", encoding="utf-8")
    return project


def write_config(path: Path, projects: list[Path], **extra: object) -> Path:
    command = f'"{sys.executable}" -c pass'
    path.write_text(
        json.dumps({"projects": [{"path": str(p), "command": command} for p in projects], **extra}), encoding="utf-8"
    )
    return path


def test_the_file_lists_projects_with_defaults(tmp_path: Path) -> None:
    config = write_config(tmp_path / "projects.json", [tmp_path / "a"])
    settings = read_projects_file(config)
    assert [p.path for p in settings.projects] == [tmp_path / "a"]
    assert settings.slots == 2 and settings.max_five == 90 and settings.max_week == 95


def test_two_projects_each_run_a_job_in_one_tick(tmp_path: Path) -> None:
    a = make_project(tmp_path, "a", ["001"])
    b = make_project(tmp_path, "b", ["002"])
    config = write_config(tmp_path / "projects.json", [a, b])
    code = main(["--config", str(config), "--ticks", "1", "--interval", "0", "--locks", str(tmp_path / "locks")])
    assert code == 0
    assert "DONE 001" in (a / ".spec-forge" / "agent_status.txt").read_text()
    assert "DONE 002" in (b / ".spec-forge" / "agent_status.txt").read_text()
    assert not list((tmp_path / "locks").glob("*.lock"))


def test_one_slot_runs_one_project_per_tick(tmp_path: Path) -> None:
    a = make_project(tmp_path, "a", ["001"])
    b = make_project(tmp_path, "b", ["002"])
    config = write_config(tmp_path / "projects.json", [a, b], slots=1)
    main(["--config", str(config), "--ticks", "1", "--interval", "0", "--locks", str(tmp_path / "locks")])
    assert len(list(a.glob(".spec-forge/inbox/*.run"))) + len(list(b.glob(".spec-forge/inbox/*.run"))) == 1


def test_a_bad_config_stops_the_command(tmp_path: Path) -> None:
    assert main(["--config", str(tmp_path / "missing.json")]) == 2
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    assert main(["--config", str(tmp_path / "bad.json")]) == 2
    (tmp_path / "empty.json").write_text('{"projects": []}', encoding="utf-8")
    assert main(["--config", str(tmp_path / "empty.json")]) == 2


def test_the_shared_sample_takes_the_highest_value_of_each_window() -> None:
    low = {"five": 10.0, "five_resets": 100, "seven": None, "seven_resets": None}
    high = {"five": 80.0, "five_resets": 200, "seven": 30.0, "seven_resets": 300}
    got = combined_sample([low, None, high])
    assert got is not None and got["five"] == 80.0 and got["seven"] == 30.0 and got["five_resets"] == 200
    assert combined_sample([None, None]) is None


def test_unknown_keys_in_projects_json_are_errors_that_name_them(tmp_path: Path) -> None:
    config = write_config(tmp_path / "projects.json", [tmp_path / "a"], slotz=3)
    with pytest.raises(ValueError, match="slotz"):
        read_projects_file(config)
    config.write_text(json.dumps({"projects": [{"path": "a", "modle": "opus"}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="modle"):
        read_projects_file(config)
