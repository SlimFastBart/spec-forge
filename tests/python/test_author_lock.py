"""The test author's lock file, objection rules and watcher outcomes (DECISIONS 077).

Port of Get-FileSha256, Save-TestLock, Get-LockEntries, Get-LockRevision, Get-LockChanged, Get-LockPaths,
Get-LockAuditRows, Get-ObjectionRegex, Format-ObjectionLine, Get-LockedObjection, Get-ObjectionStep,
Get-LockedVerdictLines, Get-AuthorReason, Get-RevisionOutcome, Add-RevisionNote, Get-EvidenceAuditRows,
Get-TestAuthorAuditRows and Get-LockedRunOutcome (core/testauthor_lib.ps1)."""

import hashlib
from dataclasses import replace
from pathlib import Path

from spec_forge.file_blocks import FileMarkers
from spec_forge.test_author import (
    AuthorSettings,
    LockedObjection,
    RevisionResult,
    add_revision_note,
    author_audit_rows,
    author_reason,
    evidence_audit_rows,
    file_sha256,
    format_objection_line,
    lock_audit_rows,
    lock_changed,
    lock_entries,
    lock_paths,
    lock_revision,
    locked_objection,
    locked_run_outcome,
    locked_verdict_lines,
    objection_step,
    revision_outcome,
    save_test_lock,
)

PATTERN = "Objection: {sid} :: {reason}"
SETTINGS = AuthorSettings(enabled=True, lock="Docs/lock-{id}.txt", plan="Docs/plan-{id}.md", objection_pattern=PATTERN)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(text.encode())


def test_save_lock_writes_hash_tab_path_lines(tmp_path: Path) -> None:
    write(tmp_path, "T/a.json", "A")
    write(tmp_path, "T/b.json", "B")
    text = save_test_lock(tmp_path, "7", ["T/a.json", "", "T\\b.json"], SETTINGS)
    assert text == f"{sha('A')}\tT/a.json\n{sha('B')}\tT/b.json\n"
    assert (tmp_path / "Docs/lock-7.txt").read_text(encoding="utf-8") == text
    assert file_sha256(tmp_path / "T/a.json") == sha("A")


def test_a_revision_appends_and_both_hashes_stay(tmp_path: Path) -> None:
    write(tmp_path, "T/a.json", "A")
    first = save_test_lock(tmp_path, "7", ["T/a.json"], SETTINGS)
    write(tmp_path, "T/a.json", "A2")
    second = save_test_lock(tmp_path, "7", ["T/a.json"], SETTINGS, revision=1)
    assert second == f"{first.rstrip()}\nrevision 1\n{sha('A2')}\tT/a.json\n"
    entries = lock_entries(second)
    assert entries == {"T/a.json": (sha("A"), sha("A2"))}
    assert lock_revision(second) == 1 and lock_changed(second) == ["T/a.json"] and lock_paths(second) == ["T/a.json"]


def test_lock_reading_ignores_other_lines() -> None:
    text = "h1\ta\nrevision 2\nrevision 10\nnoise\nh2\ta\nh3\tb\n"
    assert lock_entries(text) == {"a": ("h1", "h2"), "b": ("h3", "h3")}
    assert lock_revision(text) == 10 and lock_revision("") == 0
    assert lock_changed(text) == ["a"]


def test_audit_rows_flag_a_changed_or_deleted_locked_file(tmp_path: Path) -> None:
    write(tmp_path, "a.json", "A")
    write(tmp_path, "b.json", "B")
    lock = f"{sha('A')}\ta.json\n{sha('B')}\tb.json\n{sha('C')}\tc.json\n"
    write(tmp_path, "b.json", "B changed")
    rows = lock_audit_rows(tmp_path, lock)
    assert [(r.level, r.kind, r.text) for r in rows] == [
        ("hard", "lock", "locked scenario changed by the builder: b.json"),
        ("hard", "lock", "locked scenario changed by the builder: c.json deleted"),
    ]
    assert lock_audit_rows(tmp_path, "") == []


def test_objection_line_and_lookup() -> None:
    assert format_objection_line(PATTERN) == "Objection: <scenario id> :: <what is wrong and the fix you propose>"
    report = "x\n- Objection: jump :: it waits too long  \nObjection: ghost :: no\n"
    found = locked_objection(report, ["jump"], PATTERN)
    assert found == LockedObjection(
        id="jump", reason="it waits too long", line="- Objection: jump :: it waits too long"
    )
    assert locked_objection(report, ["other"], PATTERN) is None
    assert locked_objection(report, ["jump"], "") is None


def test_objection_step() -> None:
    obj = LockedObjection("a", "r", "l")
    assert objection_step("GREEN", obj, 0, 1) == "none" and objection_step("RED", None, 0, 1) == "none"
    assert objection_step("RED", obj, 0, 1) == "revise" and objection_step("RED", obj, 1, 1) == "cap"
    assert objection_step("NEEDS-EYES", obj, 0, 1) == "none"


def test_verdict_lines_and_author_reason() -> None:
    assert locked_verdict_lines("a\n  Locked scenario x passed \nb\nLOCKED SCENARIO y") == [
        "Locked scenario x passed",
        "LOCKED SCENARIO y",
    ]
    markers = FileMarkers(open="<<FILE {path}>>", end="<<END>>")
    reply = "I changed it.\n<<FILE a.json>>\nbody\n<<END>>\nBecause the wait was long."
    assert author_reason(reply, markers) == "I changed it.\nBecause the wait was long."
    assert author_reason("<<FILE a.json>>\nx\n<<END>>", markers) == "(no reason given)"
    assert author_reason("plain", FileMarkers()) == "plain"


def test_revision_outcome() -> None:
    obj = LockedObjection("jump", "too slow", "l")
    done = revision_outcome(RevisionResult("revised", reason="shorter wait", changed=["a.json"]), obj)
    assert (done.rerun, done.verdict, done.note) == (True, "", "scenario revised once")
    assert done.section == (
        "scenario revised once after the builder objection; changed: a.json\n"
        "Builder objection: jump :: too slow\nAuthor: shorter wait"
    )
    same = revision_outcome(RevisionResult("same", reason="kept"), obj)
    assert (same.rerun, same.verdict) == (False, "NEEDS-EYES")
    assert same.note == "locked scenario objection: author kept jump, owner decides"
    cap = revision_outcome(RevisionResult("cap"), obj)
    assert cap.note.startswith("second locked scenario objection after scenario revised once (jump)")
    stop = revision_outcome(RevisionResult("stop", note="bad"), obj)
    assert (stop.verdict, stop.note) == ("RED", "bad (revision after the objection on jump)")
    assert stop.section == "Builder objection: jump :: too slow\nRevision rejected: bad"


def test_add_revision_note_once() -> None:
    assert add_revision_note("") == "scenario revised once"
    assert add_revision_note("x") == "x; scenario revised once"
    assert add_revision_note("a; scenario revised once") == "a; scenario revised once"


def test_evidence_rows() -> None:
    plan = "| 1 | a | visible: yes |\n| 2 | b | visible: no |\n"
    report = "| 1 | ok | Proof: data |\n| 2 | ok | Proof: data |\nChecks not done\n"
    rows = evidence_audit_rows(plan, report)
    assert [(r.level, r.kind, r.text) for r in rows] == [
        ("hard", "evidence", "visible criterion 1 proven by data only")
    ]
    assert evidence_audit_rows(plan, "| 1 | ok | Proof: data, visual |\n")[0].text == "no Checks not done list"
    assert evidence_audit_rows(plan, "| 1 | ok | Proof: data + user |\n## Checks not done\n") == []


def test_author_audit_rows_need_scenario_required(tmp_path: Path) -> None:
    spec = "# T\nStatus: todo   Scenario: required\n"
    rows = author_audit_rows(tmp_path, "7", spec, "Checks not done", SETTINGS)
    assert [r.text for r in rows] == ["no test plan"]
    write(tmp_path, "Docs/plan-7.md", "| 1 | a |\n")
    write(tmp_path, "T/a.json", "A")
    write(tmp_path, "Docs/lock-7.txt", f"{sha('other')}\tT/a.json\n")
    texts = [r.text for r in author_audit_rows(tmp_path, "7", spec, "Checks not done", SETTINGS)]
    assert texts == ["locked scenario changed by the builder: T/a.json"]
    assert author_audit_rows(tmp_path, "7", "# T\nStatus: todo\n", "", SETTINGS) == []
    assert author_audit_rows(tmp_path, "7", spec, "", replace(SETTINGS, enabled=False)) == []


def test_locked_run_outcome() -> None:
    green = locked_run_outcome("GREEN", [("a", "PASS", ""), ("b", "PASS", "")])
    assert (green.verdict, green.note) == ("GREEN", "locked scenarios pass: a, b")
    red = locked_run_outcome("GREEN", [("a", "PASS", ""), ("b", "FAIL", "STEP 2 FAIL")])
    assert (red.verdict, red.note) == ("RED", "locked scenario b failed: STEP 2 FAIL")
