"""Dependency hold check: which Depends on numbers still block a job (DECISIONS 039).

Port of Get-SpecDeps and Get-DepBlock (core/progress_lib.ps1). Pure functions; the watcher does not call them yet.
"""

from spec_forge.deps import QueueState, dep_block, spec_deps

DONE = QueueState(status="done", verdict="GREEN")


def test_depends_on_is_read_from_the_header_only() -> None:
    assert spec_deps(["Status: todo   Depends on: 012, 013", "# 020", "Depends on: 099"]) == ["012", "013"]


def test_no_depends_on_line_means_no_dependencies() -> None:
    assert spec_deps(["Status: todo", "# 020", "body"]) == []


def test_depends_on_after_the_sixth_line_is_ignored() -> None:
    lines = ["a", "b", "c", "d", "e", "f", "Depends on: 012"]
    assert spec_deps(lines) == []


def test_a_green_or_needs_eyes_dependency_does_not_block() -> None:
    assert dep_block(["012"], {"012": DONE}, redo=set()) == []
    assert dep_block(["012"], {"012": QueueState("done", "NEEDS-EYES")}, redo=set()) == []


def test_a_missing_dependency_blocks_as_not_in_queue() -> None:
    assert dep_block(["012"], {}, redo=set()) == ["012 (not in queue)"]


def test_a_red_dependency_blocks() -> None:
    assert dep_block(["012"], {"012": QueueState("done", "RED")}, redo=set()) == ["012 (RED)"]
    assert dep_block(["012"], {"012": QueueState("failed", "")}, redo=set()) == ["012 (RED)"]


def test_an_unfinished_dependency_blocks_with_its_status() -> None:
    assert dep_block(["012"], {"012": QueueState("todo", "")}, redo=set()) == ["012 (todo)"]
    assert dep_block(["012"], {"012": QueueState("hold", "")}, redo=set()) == ["012 (hold)"]


def test_a_dependency_the_owner_asked_to_redo_blocks_even_when_done() -> None:
    assert dep_block(["012"], {"012": DONE}, redo={"012"}) == ["012 (redo)"]


def test_blocking_dependencies_keep_their_order() -> None:
    rows = {"013": QueueState("todo", ""), "012": DONE}
    assert dep_block(["013", "012", "014"], rows, redo=set()) == ["013 (todo)", "014 (not in queue)"]
