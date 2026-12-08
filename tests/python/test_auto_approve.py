"""Auto-approval: the small-card setting and the auto mode write the approve job
only when their rule passes (DECISIONS 050)."""

from pathlib import Path

from spec_forge.send import auto_approve_mode, auto_approve_small

DRAFT = """---
flow: ready
complexity: simple
---
## Proposed spec
```
# Fix
## Scope
- src/a.py
```
"""


def test_the_small_card_setting_approves_a_small_draft(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    assert auto_approve_small(inbox, "a10", "fix", DRAFT, enabled=True, flow="ready") == "auto-approved"
    assert (inbox / "approve-a10.run").exists()


def test_the_small_card_setting_off_approves_nothing(tmp_path: Path) -> None:
    assert auto_approve_small(tmp_path / "inbox", "a10", "fix", DRAFT, enabled=False, flow="ready") == ""
    assert not (tmp_path / "inbox").exists()


def test_a_draft_that_is_not_small_is_left_for_the_owner(tmp_path: Path) -> None:
    assert auto_approve_small(tmp_path / "inbox", "a10", "feature", DRAFT, enabled=True, flow="ready") == ""
    assert not (tmp_path / "inbox").exists()


def test_the_auto_mode_approves_a_low_priority_fix_with_a_haiku_estimate(tmp_path: Path) -> None:
    draft = DRAFT + "\n## Estimate\nhaiku\n"
    inbox = tmp_path / "inbox"
    assert auto_approve_mode(inbox, "a10", "P3", "fix", draft, enabled=True, flow="ready") == "auto-approved"
    assert (inbox / "approve-a10.run").exists()


def test_the_auto_mode_leaves_a_high_priority_item_alone(tmp_path: Path) -> None:
    draft = DRAFT + "\n## Estimate\nhaiku\n"
    assert auto_approve_mode(tmp_path / "inbox", "a10", "P1", "fix", draft, enabled=True, flow="ready") == ""
