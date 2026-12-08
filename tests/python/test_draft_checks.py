"""Draft checks before auto-approval: front matter, referenced paths, file count, the small-card rule (DECISIONS 050).

Port of Get-DraftFront, Get-DraftPathRefs, Get-DraftPathProblems, Get-DraftSpecFileCount, Get-TextFiles and
Test-AutoApproveSmall (core/dispatch_lib.ps1, core/agent.ps1). The extension list is generic; the game's extra
extensions (tscn, tres, gdshader) belong to its adapter, not here.
"""

from pathlib import Path

from spec_forge.draft_checks import (
    draft_front,
    draft_path_problems,
    draft_path_refs,
    draft_spec_file_count,
    small_card_ok,
    text_files,
)

DRAFT = """---
flow: ready
complexity: simple
---
## Where in the code
- src/a.py:2-3 the function
- src/b.py new file, see docs/notes.md
- src/missing.py:1 nothing there

## Proposed spec
```
# Fix
## Scope
- src/a.py
- src/b.py
```
"""


def test_a_front_matter_key_is_read_and_missing_is_empty() -> None:
    assert draft_front(DRAFT, "complexity") == "simple"
    assert draft_front(DRAFT, "model") == ""
    assert draft_front("no front matter", "flow") == ""


def test_path_references_come_with_their_line_and_new_files_are_skipped() -> None:
    refs = draft_path_refs(DRAFT)
    assert ("src/a.py", 3) in refs
    assert not any(path == "src/b.py" for path, _ in refs)


def test_a_missing_file_and_a_line_past_the_end_are_problems(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    problems = draft_path_problems(tmp_path, "## Where in the code\n- src/a.py:9 here\n- src/gone.py:1\n")
    assert problems == ["src/a.py:9: past the end (3 lines)", "src/gone.py: no such file"]


def test_existing_references_in_range_have_no_problems(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    assert draft_path_problems(tmp_path, "## Where in the code\n- src/a.py:2-3\n") == []


def test_text_files_are_lower_case_and_distinct() -> None:
    assert text_files("Src/A.py and src\\a.py and notes.md") == ["src/a.py", "notes.md"]


def test_the_spec_file_count_comes_from_scope_and_skips_other_extensions() -> None:
    assert draft_spec_file_count(DRAFT) == 2


def test_a_small_simple_fix_with_few_files_passes_the_small_card_rule() -> None:
    assert small_card_ok("fix", DRAFT) is True


def test_the_small_card_rule_refuses_each_risk() -> None:
    assert small_card_ok("feature", DRAFT) is False
    assert small_card_ok("fix", DRAFT.replace("complexity: simple", "complexity: medium")) is False
    assert small_card_ok("fix", DRAFT.replace("flow: ready", "flow: needs-answers")) is False
    assert small_card_ok("fix", DRAFT.replace("complexity: simple", "complexity: simple\ncheck_paths: x")) is False
    assert small_card_ok("fix", DRAFT + "\n## Questions\n1. Is it a Blocker? (default: yes)\n") is False
    assert small_card_ok("fix", DRAFT + "\n1. Blocker: does it stop the build?\n") is False
    many = DRAFT.replace("- src/b.py\n", "- src/b.py\n- src/c.py\n- src/d.py\n")
    assert small_card_ok("fix", many) is False
