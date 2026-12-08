"""Agent settings: the keys the Python watcher uses, with the PowerShell defaults and validation (DECISIONS 052).

Port of Read-AgentSettings (core/progress_lib.ps1, the keys in use here). The settings file path is passed in;
the PowerShell side finds it from its own config."""

import json
from pathlib import Path

from spec_forge.settings import read_agent_settings


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "settings.json"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_missing_file_gives_the_defaults(tmp_path: Path) -> None:
    s = read_agent_settings(tmp_path / "none.json")
    assert s.auto_approve_small is False
    assert s.analyzers == 2
    assert s.analyze_model == "opus"
    assert s.analyze_set is False
    assert s.merge_mode == "on-complete"
    assert s.base_branch == ""


def test_valid_values_are_read(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        json.dumps(
            {
                "auto_approve_small": True,
                "analyzers": 3,
                "analyze_model": "sonnet",
                "merge_mode": "immediate",
                "base_branch": "feature/x",
            }
        ),
    )
    s = read_agent_settings(path)
    assert (s.auto_approve_small, s.analyzers, s.analyze_model, s.analyze_set) == (True, 3, "sonnet", True)
    assert (s.merge_mode, s.base_branch) == ("immediate", "feature/x")


def test_invalid_values_fall_back_to_the_defaults(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        json.dumps(
            {
                "auto_approve_small": "yes",
                "analyzers": 9,
                "analyze_model": "gpt",
                "merge_mode": "later",
                "base_branch": "bad branch!",
            }
        ),
    )
    s = read_agent_settings(path)
    assert s.auto_approve_small is False
    assert s.analyzers == 2
    assert s.analyze_model == "opus" and s.analyze_set is False
    assert s.merge_mode == "on-complete"
    assert s.base_branch == ""


def test_a_broken_file_gives_the_defaults(tmp_path: Path) -> None:
    assert read_agent_settings(write(tmp_path, "{ not json")).analyzers == 2


def test_the_settings_file_is_where_the_powershell_side_keeps_it(tmp_path: Path) -> None:
    from spec_forge.settings import settings_path

    assert settings_path(tmp_path) == tmp_path / "Docs" / "Reports" / "agent_settings.json"
