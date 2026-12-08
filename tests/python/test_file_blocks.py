"""File blocks in a session's final reply, and the verifier report save (DECISIONS 072).

Port of Read-FileMarkers, Read-FileBlocks, Get-FileBlockPath, Test-TestAuthorWrite, Get-FileBlockProblems,
Write-FileBlocks, Format-FileBlockHelp (core/testauthor_lib.ps1) and Save-VerifierReport (core/review_lib.ps1)."""

import json
from pathlib import Path

from spec_forge.file_blocks import (
    FileBlock,
    FileMarkers,
    block_help,
    block_path,
    block_problems,
    read_file_blocks,
    read_file_markers,
    write_allowed,
    write_file_blocks,
)
from spec_forge.verifier import VerifierSettings, save_verifier_report

MARKERS = FileMarkers(open="<<FILE {path}>>", end="<<END>>")


def test_markers_come_from_the_session_file(tmp_path: Path) -> None:
    assert read_file_markers(tmp_path / "none.json") == FileMarkers("", "")
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"fileMarkers": {"open": "<<FILE {path}>>", "end": "<<END>>"}}), encoding="utf-8")
    assert read_file_markers(path) == MARKERS
    path.write_text("broken", encoding="utf-8")
    assert read_file_markers(path) == FileMarkers("", "")


def test_blocks_are_read_between_the_markers() -> None:
    reply = 'intro\n<<FILE a/b.json>>\n{"x": 1}\n  <<END>>\nmore\n<<END>>\nout\n<<FILE c.md>>\n<<END>>\n'
    result = read_file_blocks(reply, MARKERS)
    assert result.files == [FileBlock("a/b.json", '{"x": 1}\n  <<END>>\nmore\n'), FileBlock("c.md", "")]
    assert result.problems == []


def test_an_unterminated_block_is_dropped_and_reported() -> None:
    result = read_file_blocks("<<FILE a.md>>\nbody\n<<FILE b.md>>\nx\n<<END>>\n<<FILE c.md>>\nz", MARKERS)
    assert [b.path for b in result.files] == ["b.md"]
    assert result.problems == ["unterminated: a.md", "unterminated: c.md"]


def test_no_markers_means_no_blocks() -> None:
    assert read_file_blocks("<<FILE a>>\nx\n<<END>>", FileMarkers("", "")).files == []


def test_block_paths_are_repo_relative() -> None:
    assert block_path("a\\b.md", "/repo") == "a/b.md"
    assert block_path("./a.md", "/repo") == "a.md"
    assert block_path("/repo/a/b.md", "/repo") == "a/b.md"
    assert block_path("C:\\repo\\a.md", "C:\\repo") == "a.md"
    assert block_path("/elsewhere/a.md", "/repo") == ""
    assert block_path("a/../b.md", "/repo") == "" and block_path("  ", "/repo") == ""


def test_write_globs_never_cross_a_folder() -> None:
    globs = ["Tests/Scenarios/{id}-*.json"]
    assert write_allowed("Tests/Scenarios/010-jump.json", globs, "010")
    assert not write_allowed("Tests/Scenarios/sub/010-jump.json", globs, "010")
    assert not write_allowed("Tests/Scenarios/011-jump.json", globs, "010")
    assert write_allowed("Tests\\Scenarios\\010-a.json", globs, "010")


def test_block_problems() -> None:
    blocks = [
        FileBlock("ok.json", "x\n"),
        FileBlock("ok.json", "y\n"),
        FileBlock("bad.txt", "x\n"),
        FileBlock("e.json", " \n"),
    ]
    assert block_problems(blocks, ["*.json"], "/repo") == [
        "duplicate: ok.json",
        "outside its files: bad.txt",
        "empty: e.json",
    ]


def test_blocks_are_written_with_lf_and_no_bom(tmp_path: Path) -> None:
    written = write_file_blocks(tmp_path, [FileBlock("a/b.txt", "one\r\ntwo\r\n"), FileBlock("../x", "no")])
    assert written == ["a/b.txt"]
    assert (tmp_path / "a" / "b.txt").read_bytes() == b"one\ntwo\n"


def test_help_text() -> None:
    assert block_help(MARKERS, "p/v.md") == "`<<FILE p/v.md>>`, the file content, `<<END>>`"


def test_the_verifier_report_is_written_from_its_block(tmp_path: Path) -> None:
    settings = VerifierSettings(enabled=True, report="Docs/verify-{id}.md")
    reply = "text\n<<FILE Docs/verify-010.md>>\n- C1 (visible): Proof: visual\n<<END>>\n"
    assert save_verifier_report(tmp_path, "010", settings, MARKERS, reply) == "- C1 (visible): Proof: visual\n"
    assert (tmp_path / "Docs" / "verify-010.md").read_text(encoding="utf-8") == "- C1 (visible): Proof: visual\n"


def test_without_a_matching_block_the_report_says_unavailable(tmp_path: Path) -> None:
    settings = VerifierSettings(enabled=True, report="Docs/verify-{id}.md")
    out = save_verifier_report(tmp_path, "010", settings, MARKERS, "<<FILE other.md>>\nx\n<<END>>\n")
    assert out == "Verifier: unavailable (no report block in the reply)\n"
    assert (tmp_path / "Docs" / "verify-010.md").read_text(encoding="utf-8") == out
