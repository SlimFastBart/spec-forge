from pathlib import Path
from typing import Any

import pytest

from spec_forge.model_policy import read_model_policy


@pytest.fixture(scope="session")
def policy() -> dict[str, Any]:
    """The real defaults/model_policy.json, so the weights tested are the ones the agent uses."""
    return read_model_policy(Path(__file__).resolve().parents[2] / "defaults" / "model_policy.json")


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """A hermetic git identity (DECISIONS 128): many tests commit in temporary repositories, and without this they
    depend on the machine's global identity and fail on a clean machine such as a CI runner."""
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "spec-forge test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")
