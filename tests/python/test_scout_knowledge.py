"""The scout's knowledge upkeep (DECISIONS 101): answer lines, write-back, stale markers, section index and the stale
reference report (core/scout_lib.ps1, second half). Temporary projects; git only where tracked files matter."""

import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from spec_forge.scout import ScoutPaths
from spec_forge.scout_knowledge import (
    SECTION_INDEX_CLOSE,
    SECTION_INDEX_OPEN,
    add_scout_knowledge,
    convert_scout_answer_line,
    get_scout_call_chunks,
    get_scout_stale_refs,
    get_section_indexed,
    invoke_scout_stale_sweep,
    invoke_scout_unstale,
    repair_scout_knowledge,
    resolve_scout_path,
    scout_answer_has_file,
    scout_tracked_files,
    set_scout_stale,
    update_section_indexes,
    write_refresh_slow,
    write_scout_stale_report,
)

PATHS = ScoutPaths(Path("Docs/Knowledge"), Path("Docs/CodeMap.md"), Path("Docs/CodeMap"))
NOW = datetime(2026, 3, 5, 12, 0, 0)
TRACKED = ["src/Dmg.cs", "src/ui/Popup.cs", "Docs/Knowledge/kb.md"]
SRC = "class DamageCalc {\n    public int Taken(int amount) { return amount; }\n}\n"


def write(root: Path, rel: str, text: str) -> None:
    file = root / rel
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode("utf-8"))


def read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


# --- answer lines


@pytest.mark.parametrize(
    "line",
    [
        "src/Dmg.cs:2 | DamageCalc.Taken | damage after armor",
        "- src/Dmg.cs:2 | DamageCalc.Taken | damage after armor",
        "1. **src/Dmg.cs:2** | DamageCalc.Taken | damage after armor",
        "| src/Dmg.cs:2 | DamageCalc.Taken | damage after armor |",
        "src/Dmg.cs#L2 | DamageCalc.Taken | damage after armor",
        "src/Dmg.cs:2:5 | DamageCalc.Taken | damage after armor",
    ],
)
def test_answer_lines_in_every_shape_parse(tmp_path: Path, line: str) -> None:
    parsed = convert_scout_answer_line(line, tmp_path, TRACKED)
    assert parsed is not None and parsed.ok
    assert (parsed.file, parsed.line, parsed.symbol, parsed.meaning) == (
        "src/Dmg.cs",
        2,
        "DamageCalc.Taken",
        "damage after armor",
    )
    assert parsed.loc == "src/Dmg.cs:2" and parsed.reason == ""


def test_a_range_a_pipe_inside_backticks_and_extra_columns(tmp_path: Path) -> None:
    ranged = convert_scout_answer_line("src/Dmg.cs:2-30 | X | m", tmp_path, TRACKED)
    assert ranged is not None and ranged.loc == "src/Dmg.cs:2-30"
    piped = convert_scout_answer_line("src/Dmg.cs:2 | `a|b` | one | two", tmp_path, TRACKED)
    assert piped is not None and piped.symbol == "a|b" and piped.meaning == "one | two"
    only = convert_scout_answer_line("src/Dmg.cs:2", tmp_path, TRACKED)
    assert only is not None and only.symbol == "" and only.meaning == ""


def test_bare_names_and_wrong_case_become_the_tracked_path(tmp_path: Path) -> None:
    bare = convert_scout_answer_line("Popup.cs:7 | Show | opens it", tmp_path, TRACKED)
    assert bare is not None and (bare.file, bare.raw, bare.loc) == ("src/ui/Popup.cs", "Popup.cs", "src/ui/Popup.cs:7")
    case = convert_scout_answer_line("SRC/dmg.cs:2 | X | m", tmp_path, TRACKED)
    assert case is not None and case.file == "src/Dmg.cs" and case.raw == "SRC/dmg.cs"


def test_junk_missing_and_locationless_lines_are_not_ok(tmp_path: Path) -> None:
    assert convert_scout_answer_line("   ", tmp_path, TRACKED) is None
    junk = convert_scout_answer_line("src/Dmg.cs:2 | X | NOT FOUND in code", tmp_path, TRACKED)
    assert junk is not None and not junk.ok and junk.reason == "junk word"
    missing = convert_scout_answer_line("src/Nope.cs:2 | X | m", tmp_path, TRACKED)
    assert missing is not None and not missing.ok and missing.reason == "file missing"
    nowhere = convert_scout_answer_line("the damage is computed somewhere", tmp_path, TRACKED)
    assert nowhere is not None and not nowhere.ok and nowhere.reason == "no location"


def test_resolving_a_path_needs_one_clear_match(tmp_path: Path) -> None:
    tracked = ["a/Util.cs", "b/Util.cs", "src/Dmg.cs"]
    assert resolve_scout_path(tmp_path, "src/Dmg.cs", tracked) == "src/Dmg.cs"
    assert resolve_scout_path(tmp_path, "Util.cs", tracked) == ""  # two files with that name: ambiguous
    assert resolve_scout_path(tmp_path, "a/util.cs", tracked) == "a/Util.cs"
    write(tmp_path, "untracked.txt", "x")
    assert resolve_scout_path(tmp_path, "untracked.txt", tracked) == "untracked.txt"
    assert resolve_scout_path(tmp_path, "gone.txt", tracked) == ""


def test_the_answer_check_accepts_the_file_as_written_or_resolved(tmp_path: Path) -> None:
    answer = "- Popup.cs:7 | Show | opens it\nsome prose\n"
    assert scout_answer_has_file(answer, "src/ui/Popup.cs", tmp_path, TRACKED)
    assert scout_answer_has_file(answer, "Popup.cs", tmp_path, TRACKED)
    assert not scout_answer_has_file(answer, "src/Dmg.cs", tmp_path, TRACKED)


def test_tracked_files_are_read_once_per_root(tmp_path: Path) -> None:
    assert scout_tracked_files(tmp_path, {}) == []  # not a git repo
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    write(tmp_path, "src/a.cs", "x")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    cache: dict[str, list[str]] = {}
    assert scout_tracked_files(tmp_path, cache) == ["src/a.cs"]
    write(tmp_path, "src/b.cs", "x")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    assert scout_tracked_files(tmp_path, cache) == ["src/a.cs"]  # cached for the process


# --- write-back


def test_a_model_answer_is_written_back_as_one_group(tmp_path: Path) -> None:
    answer = (
        "- src/Dmg.cs:2 | DamageCalc.Taken | damage after armor\n- src/ui/Popup.cs:7 | Popup.Show | opens it\nprose\n"
    )
    got = add_scout_knowledge(
        tmp_path,
        "Where is  damage computed?",
        answer,
        "abc1234",
        "damage, armor",
        PATHS,
        NOW,
        TRACKED,
        lambda: "0123abcd",
    )
    assert got == (2, 2)
    text = read(tmp_path, "Docs/Knowledge/scout.md")
    assert text.startswith(
        "# Scout answers (written by the scout after a model answer)\n\nfile | symbol | meaning | verified at\n"
    )
    assert (
        "src/Dmg.cs:2 | DamageCalc.Taken | damage after armor (a: 0123abcd) (q: Where is damage computed?) "
        "[kw: damage, armor] | verified at abc1234"
    ) in text
    assert text.count("(a: 0123abcd)") == 2


def test_the_same_question_is_not_written_twice_and_junk_is_logged(tmp_path: Path) -> None:
    answer = "src/Dmg.cs:2 | A | one\nsrc/Nope.cs:3 | B | two\nsrc/Dmg.cs:2 | C | NOT FOUND\n"
    first = add_scout_knowledge(tmp_path, "q one", answer, "", "", PATHS, NOW, TRACKED, lambda: "11111111")
    assert first == (1, 3)
    assert "verified at n/a" in read(tmp_path, "Docs/Knowledge/scout.md")
    log = read(tmp_path, "Docs/Reports/scout.log").splitlines()
    assert log == [
        "2026-03-05T12:00:00\tq one\trejected file missing: src/Nope.cs:3 | B | two",
        "2026-03-05T12:00:00\tq one\trejected junk word: src/Dmg.cs:2 | C | NOT FOUND",
    ]
    again = add_scout_knowledge(
        tmp_path, "Q ONE", "src/Dmg.cs:2 | A | one\n", "x", "", PATHS, NOW, TRACKED, lambda: "22222222"
    )
    assert again == (1, 1) and "22222222" not in read(tmp_path, "Docs/Knowledge/scout.md")


# --- stale markers


def stale_project(tmp_path: Path) -> Path:
    write(tmp_path, "src/Dmg.cs", SRC)
    write(
        tmp_path,
        "Docs/Knowledge/kb.md",
        "# kb\nfile | symbol | meaning | verified at\n"
        "src/Dmg.cs:2 | DamageCalc.Taken | damage after armor | verified at a\n"
        "src/Gone.cs:5 | Gone.Thing | a vanished thing | verified at a\n"
        "src/Dmg.cs:2 | Ghost.Phantom | a phantom symbol | verified at a\n",
    )
    write(tmp_path, "Docs/CodeMap.md", "- `Ghost.Map` in src/Gone.cs\n")
    return tmp_path


def test_the_sweep_marks_dead_entries_once_and_runs_once_a_day(tmp_path: Path) -> None:
    root = stale_project(tmp_path)
    assert invoke_scout_stale_sweep(root, PATHS, NOW) == 2
    lines = read(root, "Docs/Knowledge/kb.md").splitlines()
    assert lines[3:5] == [
        "src/Gone.cs:5 | Gone.Thing | a vanished thing | verified at a",
        "<!-- stale: symbol or file not found, re-check -->",
    ]
    assert lines.count("<!-- stale: symbol or file not found, re-check -->") == 2
    assert read(root, "Docs/CodeMap.md") == "- `Ghost.Map` in src/Gone.cs\n"  # the code map is never marked
    assert read(root, "Docs/Reports/scout_sweep.txt") == "2026-03-05T12:00:00"
    stamp = root / "Docs/Reports/scout_sweep.txt"
    os.utime(stamp, (NOW.timestamp(), NOW.timestamp()))
    assert invoke_scout_stale_sweep(root, PATHS, NOW + timedelta(hours=1)) == -1
    marked = read(root, "Docs/Knowledge/kb.md")
    assert invoke_scout_stale_sweep(root, PATHS, NOW + timedelta(hours=25)) == 2  # still stale, but already marked
    assert invoke_scout_stale_sweep(root, PATHS, NOW + timedelta(hours=1), force=True) == 2
    assert read(root, "Docs/Knowledge/kb.md") == marked


def test_a_stale_marker_is_not_added_twice(tmp_path: Path) -> None:
    root = stale_project(tmp_path)
    set_scout_stale(root, PATHS, [])
    invoke_scout_stale_sweep(root, PATHS, NOW, force=True)
    before = read(root, "Docs/Knowledge/kb.md")
    invoke_scout_stale_sweep(root, PATHS, NOW, force=True)
    assert read(root, "Docs/Knowledge/kb.md") == before


def test_unstale_removes_only_the_markers_of_entries_that_are_alive_again(tmp_path: Path) -> None:
    root = stale_project(tmp_path)
    invoke_scout_stale_sweep(root, PATHS, NOW, force=True)
    write(root, "src/Gone.cs", "class Gone { void Thing() {} }\n")
    result = invoke_scout_unstale(root, PATHS)
    assert result.removed == 1 and result.kept == ["kb.md | src/Dmg.cs | Ghost.Phantom"]
    text = read(root, "Docs/Knowledge/kb.md")
    assert (
        text.count("<!-- stale") == 1
        and "src/Gone.cs:5 | Gone.Thing | a vanished thing | verified at a\nsrc/Dmg.cs" in text
    )


def test_repair_drops_write_backs_and_mojibake(tmp_path: Path) -> None:
    mojibake = "caf" + chr(0xC4) + "x"
    write(
        tmp_path,
        "Docs/Knowledge/kb.md",
        "keep me\nsrc/a.cs:1 | A | m (a: 11111111) (q: question) | verified at x\n"
        f"<!-- stale: symbol or file not found, re-check -->\n{mojibake}\nlast\n",
    )
    assert repair_scout_knowledge(tmp_path, PATHS) == 3
    assert read(tmp_path, "Docs/Knowledge/kb.md") == "keep me\nlast\n"
    assert repair_scout_knowledge(tmp_path, PATHS) == 0


# --- section index


DOC = "# Title\n\nintro\n\n## One\ntext\n```\n## not a heading\n```\n## Two\nmore\n"


def test_a_section_index_lists_the_line_ranges_of_the_sections() -> None:
    indexed = get_section_indexed(DOC)
    lines = indexed.splitlines()
    assert lines[0] == "# Title" and lines[1] == SECTION_INDEX_OPEN and lines[4] == SECTION_INDEX_CLOSE
    assert lines[2:4] == ["- 9-13: One", "- 14-15: Two"]
    assert lines[8] == "## One" and lines[13] == "## Two"  # the numbers are lines of the file with the index
    assert get_section_indexed(indexed) == indexed  # rebuilding changes nothing


def test_the_index_keeps_crlf_and_is_rebuilt_when_the_text_changes() -> None:
    crlf = get_section_indexed(DOC.replace("\n", "\r\n"))
    assert "\r\n" in crlf and "\n" not in crlf.replace("\r\n", "")
    grown = get_section_indexed(get_section_indexed(DOC).replace("more\n", "more\nmore\nmore\n"))
    assert "- 14-17: Two" in grown


def test_only_files_with_the_marker_are_indexed(tmp_path: Path) -> None:
    write(tmp_path, "k/plain.md", DOC)
    write(tmp_path, "k/indexed.md", f"# T\n{SECTION_INDEX_OPEN}\n{SECTION_INDEX_CLOSE}\n## A\nx\n")
    assert update_section_indexes(tmp_path / "k") == 1
    assert read(tmp_path, "k/indexed.md").splitlines()[2] == "- 5-6: A"
    assert read(tmp_path, "k/plain.md") == DOC
    assert update_section_indexes(tmp_path / "k") == 0


# --- stale references


def refs_project(tmp_path: Path) -> Path:
    write(tmp_path, "src/Dmg.cs", "class DamageCalc { int Armor; }\n")
    write(
        tmp_path, "Docs/Index/symbols.tsv", "class\tDamageCalc\tsrc/Dmg.cs:1\nmethod\tDamageCalc.Taken\tsrc/Dmg.cs:2\n"
    )
    write(
        tmp_path,
        "Docs/Knowledge/kb.md",
        "# kb\nsee src/Dmg.cs and src/Gone.cs and src/Gone.cs again\nsrc/NNN-spec.cs is a pattern, src/x*.cs too\n"
        "runtime Docs/Reports/run.log is skipped\n"
        "uses `DamageCalc.Taken` and `DamageCalc.Armor` and `DamageCalc.Missing` and `Other.Thing`\n",
    )
    return tmp_path


def test_missing_paths_and_members_are_reported_once_each(tmp_path: Path) -> None:
    root = refs_project(tmp_path)
    misses = get_scout_stale_refs(root, PATHS)
    assert [(m.kb, m.line, m.kind, m.ref) for m in misses] == [
        ("kb.md", 2, "path", "src/Gone.cs"),
        ("kb.md", 5, "symbol", "DamageCalc.Missing"),
    ]


def test_the_stale_report_lists_every_miss(tmp_path: Path) -> None:
    root = refs_project(tmp_path)
    assert write_scout_stale_report(root, PATHS, NOW) == 2
    text = read(root, "Docs/Reports/scout-stale.md")
    assert text.startswith("# Stale knowledge references")
    assert "Generated 2026-03-05T12:00:00." in text and "not in the tree or the code index any more: 2." in text
    assert "- kb.md:2 | path | src/Gone.cs\n- kb.md:5 | symbol | DamageCalc.Missing\n" in text


# --- refresh log and call chunks


def test_a_slow_refresh_is_logged_with_its_files(tmp_path: Path) -> None:
    log = tmp_path / "housekeeping.log"
    assert write_refresh_slow(log, 90, ["a.md"], NOW) == "" and not log.exists()
    line = write_refresh_slow(log, 125.7, ["a.md", "b.md"], NOW)
    assert line == "scout refresh slow: 126 s, files: a.md, b.md"  # rounds like the [int] cast
    assert log.read_text() == "2026-03-05T12:00:00 scout: scout refresh slow: 126 s, files: a.md, b.md\n"


def test_call_chunks_return_the_stream_of_the_last_calls_of_one_mode() -> None:
    lines = ["noise", "scout-call refresh t1", "a1", "a2", "scout-call ask t2", "b1", "scout-call refresh t3", "c1"]
    assert get_scout_call_chunks(lines, "refresh", 5) == [["a1", "a2"], ["c1"]]
    assert get_scout_call_chunks(lines, "refresh", 1) == [["c1"]]
    assert get_scout_call_chunks(lines, "ask", 3) == [["b1"]]
    assert get_scout_call_chunks(lines, "none", 3) == []
