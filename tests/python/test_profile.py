"""The project profile and the generic verify step (DECISIONS 109)."""

import json
import sys
from pathlib import Path

import pytest

from spec_forge.profile import Profile, ProfileError, read_profile, run_verify


def test_no_profile_file_gives_the_defaults(tmp_path: Path) -> None:
    assert read_profile(tmp_path) == Profile()
    assert Profile().base_branch == "main" and Profile().model == "sonnet" and not Profile().git


def test_a_profile_overrides_the_defaults(tmp_path: Path) -> None:
    (tmp_path / "spec-forge.json").write_text(
        json.dumps(
            {
                "name": "shop",
                "verify": "npm test",
                "builder": "claude",
                "settings": "session.json",
                "git": True,
                "baseBranch": "develop",
                "model": "opus",
                "permissionMode": "plan",
            }
        )
    )
    profile = read_profile(tmp_path)
    assert profile == Profile(
        name="shop",
        verify="npm test",
        builder="claude",
        settings="session.json",
        git=True,
        base_branch="develop",
        model="opus",
        permission_mode="plan",
    )


def test_a_broken_or_wrong_profile_is_an_error_naming_the_file(tmp_path: Path) -> None:
    (tmp_path / "spec-forge.json").write_text("{nope")
    with pytest.raises(ProfileError, match="spec-forge.json"):
        read_profile(tmp_path)
    (tmp_path / "spec-forge.json").write_text(json.dumps({"git": "yes"}))
    with pytest.raises(ProfileError, match="git"):
        read_profile(tmp_path)
    (tmp_path / "spec-forge.json").write_text(json.dumps([1]))
    with pytest.raises(ProfileError, match="object"):
        read_profile(tmp_path)


def test_verify_appends_the_build_line_from_the_exit_code(tmp_path: Path) -> None:
    ok = run_verify(f'"{sys.executable}" -c "print(\'tests ok\')"', tmp_path)
    assert "tests ok" in ok and ok.rstrip().endswith("BUILD: PASS")
    bad = run_verify(f'"{sys.executable}" -c "import sys; print(\'boom\'); sys.exit(3)"', tmp_path)
    assert "boom" in bad and bad.rstrip().endswith("BUILD: FAIL")


def test_verify_of_a_missing_command_or_nothing_is_a_failure_or_empty(tmp_path: Path) -> None:
    assert run_verify("no-such-command-xyz", tmp_path).rstrip().endswith("BUILD: FAIL")
    assert run_verify("", tmp_path) == ""


def test_allowed_tools_come_from_the_profile_or_default_to_verify_and_read_only_git(tmp_path: Path) -> None:
    from spec_forge.profile import allowed_tools_of

    (tmp_path / "spec-forge.json").write_text(
        '{"verify": "npm test", "allowedTools": ["Bash(make:*)"]}', encoding="utf-8"
    )
    assert allowed_tools_of(read_profile(tmp_path)) == ["Bash(make:*)"]
    (tmp_path / "spec-forge.json").write_text('{"verify": "npm test"}', encoding="utf-8")
    assert allowed_tools_of(read_profile(tmp_path)) == [
        "Bash(npm test:*)",
        "Bash(git status:*)",
        "Bash(git diff:*)",
        "Bash(git log:*)",
    ]
    (tmp_path / "spec-forge.json").write_text("{}", encoding="utf-8")
    assert allowed_tools_of(read_profile(tmp_path)) == ["Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)"]


def test_allowed_tools_must_be_a_list_of_text(tmp_path: Path) -> None:
    (tmp_path / "spec-forge.json").write_text('{"allowedTools": "Bash"}', encoding="utf-8")
    with pytest.raises(ProfileError):
        read_profile(tmp_path)


def test_commit_ignore_is_read_as_a_list_of_patterns(tmp_path: Path) -> None:
    (tmp_path / "spec-forge.json").write_text('{"commitIgnore": ["uv.lock", "*.log"]}', encoding="utf-8")
    assert read_profile(tmp_path).commit_ignore == ("uv.lock", "*.log")
    (tmp_path / "spec-forge.json").write_text('{"commitIgnore": "uv.lock"}', encoding="utf-8")
    with pytest.raises(ProfileError):
        read_profile(tmp_path)


def test_an_unknown_key_is_an_error_that_names_it(tmp_path: Path) -> None:
    (tmp_path / "spec-forge.json").write_text('{"verify": "x", "alowedTools": []}', encoding="utf-8")
    with pytest.raises(ProfileError, match="alowedTools"):
        read_profile(tmp_path)


def test_timeout_minutes_defaults_to_45_zero_means_off(tmp_path: Path) -> None:
    assert read_profile(tmp_path).timeout_minutes == 45
    (tmp_path / "spec-forge.json").write_text('{"timeoutMinutes": 0}', encoding="utf-8")
    assert read_profile(tmp_path).timeout_minutes == 0
    (tmp_path / "spec-forge.json").write_text('{"timeoutMinutes": 45}', encoding="utf-8")
    assert read_profile(tmp_path).timeout_minutes == 45
    for bad in ('"45"', "-1", "1.5", "true"):
        (tmp_path / "spec-forge.json").write_text(f'{{"timeoutMinutes": {bad}}}', encoding="utf-8")
        with pytest.raises(ProfileError, match="timeoutMinutes"):
            read_profile(tmp_path)
