"""File blocks in a read-only session's final reply (DECISIONS 072).

Port of Read-FileMarkers, Read-FileBlocks, Get-FileBlockPath, Test-TestAuthorWrite, Get-FileBlockProblems,
Write-FileBlocks and Format-FileBlockHelp (core/testauthor_lib.ps1). A session without a write tool returns each
file as a block: a line with the open marker and the path, the content, a line with the end marker. The watcher
checks the blocks against its allowed globs and writes them.
"""

from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class FileMarkers:
    open: str = ""
    end: str = ""


@dataclass(frozen=True)
class FileBlock:
    path: str
    content: str


@dataclass
class FileBlocks:
    files: list[FileBlock] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def read_file_markers(session_file: Path) -> FileMarkers:
    """The fileMarkers object of the session file (open holds {path}); none means no block is ever read."""
    if not session_file.exists():
        return FileMarkers()
    try:
        data = json.loads(session_file.read_bytes().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return FileMarkers()
    markers = data.get("fileMarkers") if isinstance(data, dict) else None
    if not isinstance(markers, dict):
        return FileMarkers()
    return FileMarkers(open=str(markers.get("open", "")), end=str(markers.get("end", "")))


def read_file_blocks(reply: str, markers: FileMarkers) -> FileBlocks:
    """The blocks of a reply. Markers count only at the line start (an indented one is content); text outside blocks
    is ignored; content is LF with a final LF. An unterminated block is dropped and reported."""
    result = FileBlocks()
    if not markers.open or not markers.end:
        return result
    opener = re.compile("^" + "(.+?)".join(re.escape(part) for part in markers.open.split("{path}")) + r"\s*$")
    current: str | None = None
    buffer: list[str] = []
    for line in re.split(r"\r?\n", reply):
        match = opener.match(line)
        if match:
            if current is not None:
                result.problems.append(f"unterminated: {current}")
            current, buffer = match.group(1).strip(), []
            continue
        if current is None:
            continue
        if line.rstrip() == markers.end:
            result.files.append(FileBlock(current, "\n".join(buffer) + "\n" if buffer else ""))
            current = None
            continue
        buffer.append(line)
    if current is not None:
        result.problems.append(f"unterminated: {current}")
    return result


def block_path(path: str, root: str) -> str:
    """A block path as a repo path ('/' separators); an absolute path under root becomes relative; '..', a rooted
    path elsewhere or an empty one gives ''."""
    cleaned = path.strip().replace("\\", "/")
    if re.match(r"^([A-Za-z]:)?/", cleaned):
        prefix = root.replace("\\", "/").rstrip("/") + "/"
        if not cleaned.lower().startswith(prefix.lower()):
            return ""
        cleaned = cleaned[len(prefix) :]
    if cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned or ".." in cleaned.split("/"):
        return ""
    return cleaned


def write_allowed(path: str, globs: Iterable[str], num: str) -> bool:
    """May the author write the path? Only the globs with {id} filled; * never crosses a folder."""
    wanted = path.replace("\\", "/")
    for glob in globs:
        if not glob:
            continue
        pattern = "^" + re.escape(glob.replace("{id}", num)).replace(r"\*", "[^/]*") + "$"
        if re.match(pattern, wanted):
            return True
    return False


def block_problems(blocks: Iterable[FileBlock], allowed_globs: Sequence[str], root: str) -> list[str]:
    """One text per bad block: 'outside its files: <path>', 'duplicate: <path>' or 'empty: <path>'."""
    problems: list[str] = []
    seen: set[str] = set()
    for block in blocks:
        path = block_path(block.path, root)
        if not path or not write_allowed(path, allowed_globs, ""):
            problems.append(f"outside its files: {block.path}")
            continue
        if path in seen:
            problems.append(f"duplicate: {path}")
            continue
        seen.add(path)
        if not block.content.strip():
            problems.append(f"empty: {path}")
    return problems


def write_file_blocks(root: Path, blocks: Iterable[FileBlock]) -> list[str]:
    """Write checked blocks (UTF-8 without BOM, LF). Returns the repo paths written; a bad path is skipped."""
    written: list[str] = []
    for block in blocks:
        path = block_path(block.path, str(root))
        if not path:
            continue
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(block.content.replace("\r\n", "\n").encode("utf-8"))
        written.append(posixpath.normpath(path))
    return written


def block_help(markers: FileMarkers, path: str) -> str:
    """How a session returns one file, for briefs."""
    return f"`{markers.open.replace('{path}', path)}`, the file content, `{markers.end}`"
