"""Pipe tables in markdown, read as cells (DECISIONS 083).

Port of Get-MdCells and Get-MdTable (core/progress_lib.ps1).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field


@dataclass
class MdTable:
    head: list[str] | None = None
    rows: list[list[str]] = field(default_factory=list)


def md_cells(line: str) -> list[str]:
    """The cells of one table line: outer pipes dropped, each cell trimmed."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [cell.strip() for cell in text.split("|")]


def md_table(lines: Iterable[str]) -> MdTable:
    """A pipe table from its lines: the first table line is the header, separator lines are skipped, lines that are
    not table lines are ignored."""
    table = MdTable()
    for line in lines:
        if not re.match(r"\s*\|", line) or re.fullmatch(r"\s*\|[\s:|-]+", line):
            continue
        cells = md_cells(line)
        if table.head is None:
            table.head = cells
        else:
            table.rows.append(cells)
    return table
