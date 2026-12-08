"""Brief slice 2: the generic brief the builder gets for a job (DECISIONS 032)."""

from spec_forge.brief import build_brief


def test_the_brief_names_the_job_the_spec_and_the_budget() -> None:
    text = build_brief("012", "012-menu.md", "# Menu\nzrób menu", 45)
    assert "012" in text
    assert "012-menu.md" in text
    assert "45" in text


def test_the_brief_carries_the_spec_unchanged() -> None:
    spec = "# Menu\n\n- punkt A\n- punkt B"
    assert spec in build_brief("012", "012-menu.md", spec, 45)


def test_the_brief_asks_for_a_report_at_the_end() -> None:
    text = build_brief("012", "012-menu.md", "# t", 45)
    assert "Docs/Reports/012.md" in text
    assert "GREEN" in text and "RED" in text


def test_the_brief_spells_out_the_report_format_the_review_audit_reads() -> None:
    text = build_brief("012", "012-menu.md", "# t", 45)
    assert "Status: GREEN" in text  # the line job_outcome reads
    assert "| N | criterion | test |" in text  # one table row per acceptance criterion, with its test


def test_the_brief_is_in_english() -> None:
    text = build_brief("012", "012-menu.md", "# t", 45)
    assert text.startswith("Task 012 (012-menu.md).")
    assert "Turn limit: 45" in text


def test_the_brief_names_the_one_test_command_the_session_may_run() -> None:
    text = build_brief("012", "012-menu.md", "# t", 45, verify_command="uv run --with pytest python -m pytest -q")
    assert "Run the tests with exactly: `uv run --with pytest python -m pytest -q`" in text
    assert "Run the tests with exactly" not in build_brief("012", "012-menu.md", "# t", 45)
