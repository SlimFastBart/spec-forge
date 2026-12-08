"""Split a command line into arguments the way the platform's shell would (DECISIONS 124).

`shlex.split(posix=False)` keeps the quote characters in each token on Windows, so `"C:\\Program Files\\x.exe"` could
not be started. Here a double-quoted token loses its quotes and backslashes stay as they are.
"""

from __future__ import annotations

import os
import shlex


def split_command(line: str, windows: bool | None = None) -> list[str]:
    """The arguments of line. windows=None means: this platform."""
    use_windows = os.name == "nt" if windows is None else windows
    if not line.strip():
        return []
    if not use_windows:
        return shlex.split(line)
    return [_unquote(token) for token in shlex.split(line, posix=False)]


def _unquote(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] == '"':
        return token[1:-1]
    return token
