"""Branch words and the screenshots line in a spec header (DECISIONS 060).

Port of Set-SpecBranchWords, Get-ItemBranch, Get-ItemImages, Get-ItemImagePaths and Add-ScreenshotsLine
(core/branch_lib.ps1, core/dispatch_lib.ps1, core/progress_lib.ps1)."""

from spec_forge.spec_text import add_screenshots_line, item_branch, item_image_paths, set_branch_words

SPEC = "# Task 010: Thing\nStatus: todo   Depends on: none   Model: sonnet\n\nGoal.\n"


def test_a_base_branch_is_added_to_the_status_line() -> None:
    out = set_branch_words(SPEC, base="dev", trial=False)
    assert out.splitlines()[1] == "Status: todo   Depends on: none   Model: sonnet   Base: dev"


def test_an_old_base_and_trial_word_are_replaced() -> None:
    text = "# Task 010: T\nStatus: todo   Base: old   trial: no\n"
    out = set_branch_words(text, base="", trial=True)
    assert out.splitlines()[1] == "Status: todo   Trial: yes"


def test_crlf_line_endings_stay() -> None:
    out = set_branch_words(SPEC.replace("\n", "\r\n"), base="dev", trial=False)
    assert out.splitlines()[1].endswith("Base: dev")
    assert "\r\n" in out


def test_no_status_line_changes_nothing() -> None:
    assert set_branch_words("# Task 010: T\nGoal.\n", base="dev", trial=True) == "# Task 010: T\nGoal.\n"


def test_branch_field_reads_as_base_and_trial() -> None:
    assert item_branch("trial") == ("", True)
    assert item_branch("base:dev") == ("dev", False)
    assert item_branch("base:bad name") == ("", False)
    assert item_branch("") == ("", False)


def test_screenshots_line_goes_under_the_status_line() -> None:
    out = add_screenshots_line(SPEC, ["Docs/Tasks/attachments/a10-1.png", "Docs/Tasks/attachments/a10-2.png"])
    lines = out.splitlines()
    assert lines[2] == "Screenshots: Docs/Tasks/attachments/a10-1.png, Docs/Tasks/attachments/a10-2.png"
    assert lines[3:] == SPEC.splitlines()[2:]


def test_no_pictures_or_an_existing_line_change_nothing() -> None:
    assert add_screenshots_line(SPEC, []) == SPEC
    with_line = SPEC.replace("Goal.", "Screenshots: x.png\nGoal.")
    assert add_screenshots_line(with_line, ["y.png"]) == with_line


def test_only_pictures_named_for_the_item_are_used() -> None:
    entry = {"id": "a10", "images": "a10-1.png, a10-2.png, b01-1.png, a10-x.png, notes.txt"}
    assert item_image_paths(entry, tasks_rel="Docs/Tasks") == [
        "Docs/Tasks/attachments/a10-1.png",
        "Docs/Tasks/attachments/a10-2.png",
    ]
    assert item_image_paths({"id": "a10"}, tasks_rel="Docs/Tasks") == []
