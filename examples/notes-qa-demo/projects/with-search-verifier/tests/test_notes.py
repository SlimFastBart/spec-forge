from notes_qa.notes import Note, load_notes


def test_a_text_splits_into_notes() -> None:
    text = "# Milk\nbuy 2 litres\n\n# Plan\ncall Anna\nbook a room\n"
    assert load_notes(text) == [Note("Milk", "buy 2 litres"), Note("Plan", "call Anna\nbook a room")]


def test_text_before_the_first_title_is_ignored() -> None:
    assert load_notes("stray line\n# A\nx\n") == [Note("A", "x")]
