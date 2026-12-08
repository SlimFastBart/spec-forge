"""Keyword search over notes, best match first."""

from notes_qa.notes import Note


def search(notes: list[Note], query: str) -> list[Note]:
    """Return the notes containing every query word, ordered by occurrences (title ones count double)."""
    words = set(query.casefold().split())
    if not words:
        return []
    scored: list[tuple[int, Note]] = []
    for note in notes:
        title, body = note.title.casefold(), note.body.casefold()
        counts = [2 * title.count(word) + body.count(word) for word in words]
        if all(counts):
            scored.append((sum(counts), note))
    # sorted() is stable, also with reverse=True, so ties keep the input order.
    return [note for _, note in sorted(scored, key=lambda pair: pair[0], reverse=True)]
