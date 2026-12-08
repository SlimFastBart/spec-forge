"""The Haiku predicate for the drafts lane's week exception (DECISIONS 065)."""

import json
from pathlib import Path

from spec_forge.settings import haiku_analysis_check


def settings_file(tmp_path: Path, model: str) -> Path:
    path = tmp_path / "agent_settings.json"
    path.write_text(json.dumps({"analyze_model": model}), encoding="utf-8")
    return path


def test_an_analysis_on_haiku_is_cheap(tmp_path: Path) -> None:
    check = haiku_analysis_check(settings_file(tmp_path, "haiku"))
    assert check("analyze-a10") is True


def test_other_models_and_other_jobs_are_not(tmp_path: Path) -> None:
    assert haiku_analysis_check(settings_file(tmp_path, "opus"))("analyze-a10") is False
    assert haiku_analysis_check(settings_file(tmp_path, "haiku"))("approve-a10") is False
    assert haiku_analysis_check(settings_file(tmp_path, "haiku"))("012") is False


def test_the_file_is_read_each_call(tmp_path: Path) -> None:
    path = settings_file(tmp_path, "opus")
    check = haiku_analysis_check(path)
    assert check("analyze-a10") is False
    settings_file(tmp_path, "haiku")
    assert check("analyze-a10") is True
