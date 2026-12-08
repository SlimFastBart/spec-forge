"""Structured events: one JSON object per line, appended to a file (DECISIONS 134).

Plain files, no global state: the caller passes the path, the time and the fields. A None path does nothing, so the
code that logs needs no `if`. A write error never stops the agent.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


def append_event(path: Path | None, now: datetime, event: str, **fields: Any) -> None:
    """Append {"time", "event", **fields} as one line of JSON."""
    if path is None:
        return
    record = {"time": now.isoformat(timespec="seconds"), "event": event, **fields}
    try:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass
