"""One author revision after a builder objection (DECISIONS 080).

Port of Invoke-ScenarioRevision (core/testauthor_lib.ps1): the author session and the watcher's check are functions
passed in, so a test uses stubs."""

from collections.abc import Callable
from pathlib import Path

from spec_forge.file_blocks import FileMarkers
from spec_forge.red_gate import RED_GATE_STOP_NOTE, RedItem
from spec_forge.test_author import (
    AuthorSettings,
    LockedObjection,
    RevisionResult,
    lock_changed,
    lock_revision,
    save_test_lock,
    scenario_revision,
)

SPEC = "# T\n\n## Acceptance criteria\n\n1. it jumps\n"
SETTINGS = AuthorSettings(
    enabled=True,
    write_globs=("Tests/Scenarios/{id}-*.json", "Docs/plan-{id}.md"),
    plan="Docs/plan-{id}.md",
    lock="Docs/lock-{id}.txt",
    markers=FileMarkers(open="<<FILE {path}>>", end="<<END>>"),
)
OBJECTION = LockedObjection("7-a", "waits too long", "Objection: 7-a :: waits too long")
A = "Tests/Scenarios/7-a.json"
B = "Tests/Scenarios/7-b.json"


def block(path: str, body: str) -> str:
    return f"<<FILE {path}>>\n{body}\n<<END>>\n"


def write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(text.encode())


def setup(root: Path) -> None:
    write(root, A, "A\n")
    write(root, "Docs/plan-7.md", "| 1 | jump |\n")
    save_test_lock(root, "7", [A], SETTINGS)


class Author:
    def __init__(self, replies: list[str]) -> None:
        self.replies = replies
        self.briefs: list[str] = []

    def __call__(self, brief: str, attempt: int) -> str:
        self.briefs.append(brief)
        return self.replies[attempt - 1]


def red(files: list[str]) -> list[RedItem]:
    return [RedItem(id="7-a", result="FAIL", tip=True)]


def run(root: Path, author: Author, check: Callable[[list[str]], list[RedItem]] = red) -> RevisionResult:
    report = "locked scenario 7-a failed\n"
    return scenario_revision(root, "7", SETTINGS, SPEC, OBJECTION, report, author, check)


def test_an_unchanged_file_means_the_author_kept_it(tmp_path: Path) -> None:
    setup(tmp_path)
    out = run(tmp_path, Author(["I disagree, the wait is needed.\n" + block(A, "A")]))
    assert (out.action, out.reason, out.changed) == ("same", "I disagree, the wait is needed.", [])
    assert lock_revision((tmp_path / "Docs/lock-7.txt").read_text(encoding="utf-8")) == 0


def test_a_changed_file_is_locked_again_as_revision_one(tmp_path: Path) -> None:
    setup(tmp_path)
    out = run(tmp_path, Author(["Shorter wait.\n" + block(A, "A2") + block(B, "B")]))
    assert (out.action, out.reason) == ("revised", "Shorter wait.")
    assert out.changed == [A, B]
    lock = (tmp_path / "Docs/lock-7.txt").read_text(encoding="utf-8")
    assert lock_revision(lock) == 1 and lock_changed(lock) == [A]
    assert (tmp_path / A).read_text(encoding="utf-8") == "A2\n" and B in lock


def test_the_brief_carries_the_objection_and_the_old_file(tmp_path: Path) -> None:
    setup(tmp_path)
    author = Author([block(A, "A")])
    run(tmp_path, author)
    brief = author.briefs[0]
    assert "## Revision (the builder objected" in brief and "Objection: 7-a :: waits too long" in brief
    assert f"Old scenario {A}:\n```\nA\n```\n" in brief and "(the commit in jobbase-7.txt)" in brief
    assert "locked scenario 7-a failed" in brief


def test_a_rejected_reply_is_retried_with_the_feedback(tmp_path: Path) -> None:
    setup(tmp_path)
    author = Author(["no blocks here", block(A, "A2")])
    out = run(tmp_path, author)
    assert (
        out.action == "revised" and "Sent back" in author.briefs[1] and "no file block in the reply" in author.briefs[1]
    )


def test_two_rejected_replies_stop_and_restore(tmp_path: Path) -> None:
    setup(tmp_path)
    out = run(tmp_path, Author(["x", "y"]))
    assert (out.action, out.note) == ("stop", "test author failed: no file block in the reply")


def test_a_revision_that_passes_at_base_twice_stops_and_puts_the_locked_file_back(tmp_path: Path) -> None:
    setup(tmp_path)

    def passing(files: list[str]) -> list[RedItem]:
        return [RedItem(id="7-a", result="PASS")]

    out = run(tmp_path, Author([block(A, "A2"), block(A, "A3")]), passing)
    assert (out.action, out.note) == ("stop", RED_GATE_STOP_NOTE)
    assert (tmp_path / A).read_text(encoding="utf-8") == "A\n"
    assert lock_revision((tmp_path / "Docs/lock-7.txt").read_text(encoding="utf-8")) == 0


def test_a_missing_plan_criterion_goes_back_to_the_author(tmp_path: Path) -> None:
    setup(tmp_path)
    write(tmp_path, "Docs/plan-7.md", "| 2 | other |\n")
    author = Author([block(A, "A2"), block(A, "A3")])
    out = run(tmp_path, author)
    assert out.action == "stop" and out.note == "test author failed: test plan misses criterion 1"
    assert "test plan misses criterion 1" in author.briefs[1]
