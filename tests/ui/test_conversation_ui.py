"""Tests for answering and correcting, in the window, notes of other programs."""

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.core.conversations import AUTHOR_SETTING
from app.core.notes import NOTE, TEXT_BOX
from app.ui.conversation_panel import ConversationPanel, when_said
from app.ui.note_panel import NotePanel
from app.ui.text_editor import TextEditor

LEFT = Qt.MouseButton.LeftButton
NO_KEYS = Qt.KeyboardModifier.NoModifier


@pytest.fixture
def others(window, sample, tmp_path, wait_until):
    """A BOE page with a note, a commented highlight and a text box of Adobe."""
    path = tmp_path / "ajeno.pdf"
    with pymupdf.open(sample("boe.pdf")) as doc:
        page = doc[0]
        page.add_text_annot((100, 200), "¿Vale así?").set_info(title="Ana")
        page.add_highlight_annot(pymupdf.Rect(100, 300, 300, 315)).set_info(
            title="Ana", content="Ojo con esto"
        )
        page.add_freetext_annot(pymupdf.Rect(100, 500, 300, 540), "De Adobe", fontsize=12)
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages() and 0 in view._notes and 0 in view._drawings)
    return view, path


def place(view, x: float, y: float) -> QPoint:
    zoom = view._render_zoom()
    return QPoint(
        view._to_units(view._page_left(0) + x * zoom),
        view._to_units(view._tops[0] - view._scroll_y() + y * zoom),
    )


def settle(view, wait_until) -> None:
    wait_until(lambda: not view._changing and not view._asked_notes and not view.saving)


def the(view, kind):
    return next(note for note in view.notes_of(0) if note.kind == kind)


def test_a_note_is_answered_saved_and_undone(window, others, wait_until):
    view, path = others
    panel = view.open_note(the(view, NOTE))
    assert isinstance(panel, ConversationPanel)
    assert not panel.save_button.isEnabled()  # nothing written yet
    panel.author_edit.setText("Eva")
    panel.edit.setPlainText("Sí, vale")
    panel.save()
    settle(view, wait_until)
    assert [m.text for m in the(view, NOTE).thread] == ["¿Vale así?", "Sí, vale"]
    assert window.settings.get(AUTHOR_SETTING) == "Eva"  # the next one is signed the same
    assert view.open_note(the(view, NOTE)).author == "Eva"
    view.close_note_panel(keep=False)
    window.save_document()
    settle(view, wait_until)
    with pymupdf.open(path) as doc:
        answer = next(a for a in doc[0].annots() if a.info["content"] == "Sí, vale")
        assert answer.info["title"] == "Eva" and answer.irt_xref
    view.undo()
    settle(view, wait_until)
    assert len(the(view, NOTE).thread) == 1


def test_a_note_and_an_answer_are_corrected_and_the_answer_taken_away(others, wait_until):
    view, _ = others
    panel = view.open_note(the(view, NOTE))
    panel.edit.setPlainText("Sí")
    panel.save()
    settle(view, wait_until)
    panel = view.open_note(the(view, NOTE))
    panel.edit.setPlainText("a medias")
    panel.change(panel.thread[1])
    assert panel.text == "Sí" and not panel.author_row.isVisibleTo(panel)
    panel._close_or_back()
    assert panel.text == "a medias"  # what was being answered is not lost
    panel.change(panel.thread[0])
    panel.edit.setPlainText("¿Vale o no?")
    panel.save()
    settle(view, wait_until)
    note = the(view, NOTE)
    assert [m.text for m in note.thread] == ["¿Vale o no?", "Sí"]
    assert note.thread[0].author == "Ana"
    view.open_note(note)._remove_answer(note.thread[1])
    settle(view, wait_until)
    assert [m.text for m in the(view, NOTE).thread] == ["¿Vale o no?"]


def test_removing_the_note_and_leaving_with_esc(others, wait_until):
    view, _ = others
    panel = view.open_note(the(view, NOTE))
    panel.edit.setPlainText("no")
    panel.cancel()
    settle(view, wait_until)
    assert len(the(view, NOTE).thread) == 1
    view.open_note(the(view, NOTE)).remove()
    settle(view, wait_until)
    assert not [note for note in view.notes_of(0) if note.kind == NOTE]


def test_a_double_click_on_a_commented_mark_opens_it(others, wait_until):
    view, _ = others
    QTest.mouseDClick(view.viewport(), LEFT, NO_KEYS, place(view, 200, 307))
    panel = view.note_panel
    assert isinstance(panel, ConversationPanel) and panel.thread[0].text == "Ojo con esto"
    panel.edit.setPlainText("Visto")
    view.close_note_panel(keep=True)  # a click outside keeps it, as in one's own notes
    settle(view, wait_until)
    (mark,) = view.drawings_of(0)
    assert [m.text for m in mark.thread] == ["Ojo con esto", "Visto"]


def test_the_right_button_offers_to_answer(others):
    view, _ = others
    for x, y, words in (
        (105, 205, "Leer y responder…"),
        (200, 307, "Leer el comentario y responder…"),
        (150, 512, "Responder…"),
    ):
        names = [action.text() for action in view.context_menu(place(view, x, y)).actions()]
        assert words in names


def test_a_text_box_of_another_program_is_changed_in_its_place(others, wait_until):
    view, _ = others
    editor = view.open_note(the(view, TEXT_BOX))
    assert isinstance(editor, TextEditor)
    assert view.change_note(the(view, TEXT_BOX), "Corregido")
    settle(view, wait_until)
    box = the(view, TEXT_BOX)
    assert box.text == "Corregido" and box.ours
    view.undo()
    settle(view, wait_until)
    assert the(view, TEXT_BOX).text == "De Adobe"


def test_ones_own_notes_open_as_always(others, wait_until):
    view, _ = others
    view.put_note(0, 400, 400, "Mía")
    settle(view, wait_until)
    mine = next(note for note in view.notes_of(0) if note.text == "Mía")
    assert isinstance(view.open_note(mine), NotePanel)


def test_dates_are_said_as_the_computer_does():
    assert "2026" in when_said("2026-12-25T10:30") or "26" in when_said("2026-12-25T10:30")
    assert when_said("") == ""
