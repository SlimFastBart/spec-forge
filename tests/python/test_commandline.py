"""Splitting a command line the way the platform does (DECISIONS 124): on Windows quotes are removed, not kept."""

from spec_forge.commandline import split_command


def test_a_posix_line_splits_like_a_shell() -> None:
    assert split_command("claude --model 'a b' -p x", windows=False) == ["claude", "--model", "a b", "-p", "x"]


def test_a_windows_line_keeps_backslashes_and_drops_the_quotes() -> None:
    line = r'"C:\Program Files\Python\python.exe" -c "print(1)" C:\data\x.json'
    assert split_command(line, windows=True) == [
        r"C:\Program Files\Python\python.exe",
        "-c",
        "print(1)",
        r"C:\data\x.json",
    ]


def test_a_windows_path_argument_without_quotes_is_one_token() -> None:
    assert split_command("claude --settings C:\\x\\a.json --x", windows=True) == [
        "claude",
        "--settings",
        r"C:\x\a.json",
        "--x",
    ]


def test_an_empty_line_is_no_command() -> None:
    assert split_command("   ", windows=True) == [] and split_command("", windows=False) == []
