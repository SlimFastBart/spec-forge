"""Priority ranks of tracker items for the job order (DECISIONS 063)."""

import json
from pathlib import Path

from spec_forge.tracker import priority_ranks


def write(tmp_path: Path, items: list[dict[str, str]]) -> Path:
    path = tmp_path / "Tracker.json"
    path.write_text(json.dumps({"version": 1, "items": items}), encoding="utf-8")
    return path


def test_ranks_come_from_the_item_priority(tmp_path: Path) -> None:
    path = write(tmp_path, [{"id": "a10", "priority": "P0"}, {"id": "a11", "priority": "P3"}, {"id": "a12"}])
    assert priority_ranks(path) == {"a10": 0, "a11": 3, "a12": 2}


def test_an_unknown_priority_counts_as_p2(tmp_path: Path) -> None:
    assert priority_ranks(write(tmp_path, [{"id": "a10", "priority": "high"}])) == {"a10": 2}


def test_a_missing_file_gives_no_ranks(tmp_path: Path) -> None:
    assert priority_ranks(tmp_path / "none.json") == {}
