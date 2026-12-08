"""Notes as plain data: a note is a title and a body, split from one text file."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Note:
    title: str
    body: str


def load_notes(text: str) -> list[Note]:
    """Split a text into notes: a line starting with '# ' opens a note, the lines below it are its body."""
    notes: list[Note] = []
    title: str | None = None
    body: list[str] = []
    for line in text.splitlines():
        if line.startswith("# "):
            if title is not None:
                notes.append(Note(title, "\n".join(body).strip()))
            title, body = line[2:].strip(), []
        elif title is not None:
            body.append(line)
    if title is not None:
        notes.append(Note(title, "\n".join(body).strip()))
    return notes
