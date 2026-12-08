"""Tracker fields images, branch and analysed (DECISIONS 061).

Port of the checks in Test-TrackerFields (core/progress_lib.ps1)."""

import pytest

from spec_forge.tracker import validate_fields


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("", True),
        ("a10-1.png", True),
        ("a10-1.png,a10-2.jpg,b07-12.gif,c100-3.webp", True),
        ("A10-1.png", False),
        ("a10-1.bmp", False),
        (",".join(f"a10-{n}.png" for n in range(1, 8)), False),
    ],
)
def test_images_are_picture_names_up_to_six(value: str, ok: bool) -> None:
    assert (validate_fields({"images": value}) == "") is ok


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("", True),
        ("trial", True),
        ("base:dev", True),
        ("base:feature/x-1", True),
        ("base:bad name", False),
        ("other", False),
    ],
)
def test_branch_is_blank_trial_or_a_base(value: str, ok: bool) -> None:
    assert (validate_fields({"branch": value}) == "") is ok


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("", True),
        ("Docs/Tasks/drafts/a10-analysis.md 2026-12-04", True),
        ("a10 2026-12-04", True),
        ("2026-12-04", False),
    ],
)
def test_analysed_is_blank_or_a_path_and_date(value: str, ok: bool) -> None:
    assert (validate_fields({"analysed": value}) == "") is ok
