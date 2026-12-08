"""The tool subcommands of the one command (DECISIONS 125): the rest of the arguments goes to that tool."""

from collections.abc import Sequence

import pytest

from spec_forge import cli


def test_a_tool_subcommand_gets_the_rest_of_the_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    def fake(argv: Sequence[str]) -> int:
        seen.append(list(argv))
        return 7

    monkeypatch.setitem(cli.TOOLS, "watch", fake)
    assert cli.main(["watch", "--project", "x", "--ticks", "1"]) == 7
    assert seen == [["--project", "x", "--ticks", "1"]]


def test_the_documented_tools_exist() -> None:
    assert set(cli.TOOLS) == {"watch", "coordinate", "scout", "dashboard", "eval"}


def test_the_check_commands_still_work(tmp_path: pytest.TempPathFactory) -> None:
    assert cli.main(["builder", "sonnet"]) == 0


def test_the_watch_time_limit_comes_from_the_profile_and_the_flag_can_turn_it_off() -> None:
    from spec_forge.watch_cli import effective_timeout_minutes

    assert effective_timeout_minutes(None, 45) == 45
    assert effective_timeout_minutes(None, 0) == 0
    assert effective_timeout_minutes(10, 45) == 10
    assert effective_timeout_minutes(0, 45) == 0
