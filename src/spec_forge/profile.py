"""The project profile `spec-forge.json` and the generic verify step (DECISIONS 109).

The profile holds what differs per project: the verify command, builder command, session file, branch handling and
model. Everything is optional; no file means the defaults. The verify step runs the project's own command and appends
`BUILD: PASS` or `BUILD: FAIL` from its exit code, which is what the verifier mode reads. Nothing here knows a stack:
the stack is the command.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from spec_forge.commandline import split_command

PROFILE_FILE = "spec-forge.json"


class ProfileError(ValueError):
    """A profile file that cannot be used."""


@dataclass(frozen=True)
class Profile:
    name: str = ""
    verify: str = ""
    builder: str = ""
    settings: str = ""
    git: bool = False
    base_branch: str = "main"
    model: str = "sonnet"
    permission_mode: str = "acceptEdits"
    allowed_tools: tuple[str, ...] = ()
    commit_ignore: tuple[str, ...] = ()
    timeout_minutes: int = 45  # per claude session; 0 = no limit (DECISIONS 135)


_TEXT_KEYS = {
    "name": "name",
    "verify": "verify",
    "builder": "builder",
    "settings": "settings",
    "baseBranch": "base_branch",
    "model": "model",
    "permissionMode": "permission_mode",
}


_OTHER_KEYS = {"git", "allowedTools", "commitIgnore", "timeoutMinutes"}


def _known_keys() -> str:
    return ", ".join(sorted(set(_TEXT_KEYS) | _OTHER_KEYS))


def read_profile(project: Path) -> Profile:
    """The project's spec-forge.json; the defaults when there is none. Raises ProfileError for broken JSON, a non-object
    or a value of the wrong type."""
    path = project / PROFILE_FILE
    if not path.is_file():
        return Profile()
    try:
        data: Any = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ProfileError(f"{PROFILE_FILE}: not valid JSON ({error})") from error
    if not isinstance(data, dict):
        raise ProfileError(f"{PROFILE_FILE}: expected a JSON object")
    unknown = sorted(set(data) - set(_TEXT_KEYS) - _OTHER_KEYS)
    if unknown:
        raise ProfileError(f"{PROFILE_FILE}: unknown key {', '.join(unknown)} (known: {_known_keys()})")
    values: dict[str, Any] = {}
    for key, field in _TEXT_KEYS.items():
        if key in data:
            if not isinstance(data[key], str):
                raise ProfileError(f"{PROFILE_FILE}: {key} must be text")
            values[field] = data[key]
    if "git" in data:
        if not isinstance(data["git"], bool):
            raise ProfileError(f"{PROFILE_FILE}: git must be true or false")
        values["git"] = data["git"]
    if "allowedTools" in data:
        tools = data["allowedTools"]
        if not isinstance(tools, list) or not all(isinstance(tool, str) for tool in tools):
            raise ProfileError(f"{PROFILE_FILE}: allowedTools must be a list of text")
        values["allowed_tools"] = tuple(tools)
    if "commitIgnore" in data:
        ignore = data["commitIgnore"]
        if not isinstance(ignore, list) or not all(isinstance(item, str) for item in ignore):
            raise ProfileError(f"{PROFILE_FILE}: commitIgnore must be a list of text")
        values["commit_ignore"] = tuple(ignore)
    if "timeoutMinutes" in data:
        minutes = data["timeoutMinutes"]
        if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 0:
            raise ProfileError(f"{PROFILE_FILE}: timeoutMinutes must be a whole number of minutes (0 = no limit)")
        values["timeout_minutes"] = minutes
    return Profile(**values)


_READ_ONLY_GIT = ("Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)")


def allowed_tools_of(profile: Profile) -> list[str]:
    """What the headless builder may run without asking: the profile's list, else the verify command (so it can test
    its own work) and read-only git. A headless claude refuses anything else under acceptEdits."""
    if profile.allowed_tools:
        return list(profile.allowed_tools)
    verify = [f"Bash({profile.verify.strip()}:*)"] if profile.verify.strip() else []
    return [*verify, *_READ_ONLY_GIT]


def run_verify(command: str, cwd: Path) -> str:
    """Run the verify command in the project and return its output with a final BUILD: PASS or BUILD: FAIL line (exit
    code 0 or not; a command that cannot start is a failure). An empty command gives ''."""
    if not command.strip():
        return ""
    try:
        done = subprocess.run(
            split_command(command),
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as error:
        return f"{error}\nBUILD: FAIL\n"
    text = done.stdout + done.stderr
    if text and not text.endswith("\n"):
        text += "\n"
    return text + ("BUILD: PASS\n" if done.returncode == 0 else "BUILD: FAIL\n")
