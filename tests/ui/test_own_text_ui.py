"""One's own texts marked like the document (task R.3r): with the marker in
hand, and with the buttons of the bar of the text."""

import shutil

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest

from app.core.commands import HIGHLIGHT, SQUIGGLY, STRIKEOUT, UNDERLINE
from app.core.notes import TEXT_BOX, BoxMark
from app.ui.text_editor import TextEditor

LEFT = Qt.MouseButton.LeftButton
NO_KEYS = Qt.KeyboardModifier.NoModifier
YELLOW = (1.0, 0.92, 0.23)


@pytest.fixture
def opened(window, sample, tmp_path, wait_until):
    window.show_problem_dialogs = False
    path = tmp_path / "boe.pdf"
    shutil.copy(sample("boe.pdf"), path)
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages() and 0 in view._notes)
    return view


def settle(view, wait_until) -> None:
    wait_until(lambda: not view._changing and not view._asked_notes)


def place(view, page: int, x: float, y: float) -> QPoint:
    zoom = view._render_zoom()
    return QPoint(
        view._to_units(view._page_left(page) + x * zoom),
        view._to_units(view._tops[page] - view._scroll_y() + y * zoom),
    )


def own_box(view):
    (box,) = [note for note in view.notes_of(0) if note.kind == TEXT_BOX]
    return box


def letters_of(view, wait_until):
    view._want_text(0)
    wait_until(lambda: 0 in view._texts)
    return view._texts[0]


def test_the_marker_marks_one_word_of_ones_own_text(window, opened, wait_until):
    view = opened
    view.put_text_box(0, 300, 40, "Mis apuntes del tema")
    settle(view, wait_until)
    window.use_marker(HIGHLIGHT)
    text = letters_of(view, wait_until)
    start = text.chars.index("apuntes", text.page_end)
    x0, y0, x1, y1 = text.box(start + 2)
    QTest.mouseDClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, (x0 + x1) / 2, (y0 + y1) / 2))
    settle(view, wait_until)
    box = own_box(view)
    assert box.text == "Mis apuntes del tema", "the box was not moved nor opened"
    assert [(m.start, m.end, m.kind) for m in box.marks] == [(4, 11, HIGHLIGHT)]
    assert view.note_panel is None
    view.undo()
    settle(view, wait_until)
    assert own_box(view).marks == ()


def test_dragging_the_marker_over_ones_own_text(window, opened, wait_until):
    view = opened
    view.put_text_box(0, 300, 40, "uno dos tres")
    settle(view, wait_until)
    window.use_marker(UNDERLINE)
    text = letters_of(view, wait_until)
    first, last = text.box(text.page_end), text.box(text.page_end + 6)
    middle = (first[1] + first[3]) / 2
    QTest.mousePress(view.viewport(), LEFT, NO_KEYS, place(view, 0, first[0] + 0.2, middle))
    for step in range(1, 5):
        x = first[0] + (last[2] - first[0]) * step / 4
        QTest.mouseMove(view.viewport(), place(view, 0, x, middle))
    QTest.mouseRelease(view.viewport(), LEFT, NO_KEYS, place(view, 0, last[2] - 0.2, middle))
    settle(view, wait_until)
    (mark,) = own_box(view).marks
    assert (mark.start, mark.end, mark.kind) == (0, 7, UNDERLINE)


def test_the_bar_of_the_text_marks_and_unmarks(window, opened, wait_until):
    view = opened
    view.put_text_box(0, 300, 40, "Hola mundo")
    settle(view, wait_until)
    editor = view.open_note(own_box(view))
    assert isinstance(editor, TextEditor)
    assert set(editor.mark_buttons) == {HIGHLIGHT, UNDERLINE, SQUIGGLY, STRIKEOUT}
    cursor = editor.edit.textCursor()
    cursor.setPosition(5)
    cursor.setPosition(10, QTextCursor.MoveMode.KeepAnchor)
    editor.edit.setTextCursor(cursor)
    editor.mark_buttons[HIGHLIGHT].click()
    editor.mark_buttons[STRIKEOUT].click()
    assert [(m.start, m.end, m.kind) for m in editor.marks] == [
        (5, 10, HIGHLIGHT),
        (5, 10, STRIKEOUT),
    ]
    editor.mark_buttons[STRIKEOUT].click()  # all of it had it: it goes
    assert [m.kind for m in editor.marks] == [HIGHLIGHT]
    # Writing before it moves it along.
    cursor.setPosition(0)
    editor.edit.setTextCursor(cursor)
    QTest.keyClicks(editor.edit, "¡")
    editor.save()
    settle(view, wait_until)
    box = own_box(view)
    assert box.text == "¡Hola mundo"
    assert [(m.start, m.end, m.kind) for m in box.marks] == [(6, 11, HIGHLIGHT)]
    # Opened again, it shows them; closed without changes, nothing changes.
    again = view.open_note(box)
    assert [(m.start, m.end) for m in again.marks] == [(6, 11)]
    count = len(view._undo)
    again.save()
    settle(view, wait_until)
    assert len(view._undo) == count


def test_a_word_at_the_caret_is_marked_without_selecting(qt_app):
    editor = TextEditor("Hola mundo", marks=(BoxMark(0, 4, UNDERLINE, (0.0, 0.0, 1.0)),))
    assert [(m.start, m.end, m.color) for m in editor.marks] == [(0, 4, (0.0, 0.0, 1.0))]
    cursor = editor.edit.textCursor()
    cursor.setPosition(7)
    editor.edit.setTextCursor(cursor)
    editor.toggle_mark(HIGHLIGHT)
    assert [(m.start, m.end, m.kind) for m in editor.marks][-1] == (5, 10, HIGHLIGHT)


def test_search_finds_ones_own_text(window, opened, wait_until):
    view = opened
    view.put_text_box(0, 300, 40, "zanahoria morada")
    settle(view, wait_until)
    window.show_search()
    panel = window.search_panel
    panel.box.setText("zanahoria")
    panel.search_now()
    wait_until(lambda: not panel._searching)
    assert len(panel.hits) == 1


def _old_highlight(view, wait_until, first: int, last: int) -> str:
    """A mark of the page on letters of one's own text, as versions before
    R.3r put it (it stayed behind when the text moved)."""
    from app.core.commands import AddMarkup, Mark, new_name

    text = letters_of(view, wait_until)
    boxes = [text.box(at) for at in range(text.page_end + first, text.page_end + last)]
    rect = (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )
    name = new_name()
    assert view._do(AddMarkup(HIGHLIGHT, (Mark(0, (rect,), name),), YELLOW, 0.5))
    settle(view, wait_until)
    wait_until(lambda: any(item.name == name for item in view._drawings.get(0, ())))
    return name


def _page_marks(view):
    return [item for item in view._drawings.get(0, ()) if item.kind == HIGHLIGHT]


def test_an_old_highlight_moves_with_ones_own_text(window, opened, wait_until):
    view = opened
    view.put_text_box(0, 300, 40, "Mis apuntes del tema")
    settle(view, wait_until)
    _old_highlight(view, wait_until, 4, 11)  # «apuntes»
    view.pick(own_box(view))
    assert view.move_picked(0, 60)
    settle(view, wait_until)
    wait_until(lambda: not _page_marks(view))
    box = own_box(view)
    assert box.rect[1] > 95
    assert [(m.start, m.end, m.kind) for m in box.marks] == [(4, 11, HIGHLIGHT)]
    # With its marks inside, it moves again (twice in a row, before its page
    # is read again: the second move starts where the first one left it).
    assert view.move_picked(0, 20)
    assert view.move_picked(0, 20)
    settle(view, wait_until)
    box = own_box(view)
    assert box.rect[1] > 135
    assert [(m.start, m.end, m.kind) for m in box.marks] == [(4, 11, HIGHLIGHT)]
    for _ in range(3):  # one undo puts both back as they were
        view.undo()
        settle(view, wait_until)
    wait_until(lambda: len(_page_marks(view)) == 1)
    box = own_box(view)
    assert box.rect[1] < 60 and box.marks == ()


def test_an_old_highlight_goes_with_ones_own_text(window, opened, wait_until):
    view = opened
    view.put_text_box(0, 300, 40, "Mis apuntes del tema")
    settle(view, wait_until)
    _old_highlight(view, wait_until, 0, 3)  # «Mis»
    assert view.remove_note(own_box(view))
    settle(view, wait_until)
    wait_until(lambda: not _page_marks(view))
    assert not [note for note in view.notes_of(0) if note.kind == TEXT_BOX]
