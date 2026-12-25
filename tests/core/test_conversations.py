"""Tests for answering and correcting the notes of other programs (task H.15)."""

from dataclasses import replace

import pymupdf
import pytest

from app.core import conversations, notes
from app.core.commands import CommandError, command_from_dict
from app.core.conversations import AddReply, EditMessage, as_text, read_date
from app.core.drawing import page_drawings
from app.core.notes import AddNote, AddTextBox, Remove, page_notes


@pytest.fixture
def doc():
    """What Adobe leaves: a note with a state and an answer, a highlight with
    a comment, and a text box."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((100, 312), "Texto subrayado por otra persona")
    note = page.add_text_annot((100, 100), "¿Esto es así?")
    note.set_info(title="Ana", modDate="D:20261201100000Z")
    document.xref_set_key(note.xref, "RC", pymupdf.get_pdf_str("<body><p>¿Esto es así?</p></body>"))
    document.xref_set_key(note.xref, "NM", pymupdf.get_pdf_str("ana-1"))
    for text, extra in (("Sí, mira el artículo 3", ""), ("Accepted set by Ana", "Review")):
        answer = page.add_text_annot((100, 100), text)
        answer.set_info(title="Luis", modDate="D:20261202100000Z")
        document.xref_set_key(answer.xref, "IRT", f"{note.xref} 0 R")
        if extra:
            document.xref_set_key(answer.xref, "StateModel", pymupdf.get_pdf_str(extra))
    mark = page.add_highlight_annot(pymupdf.Rect(100, 300, 300, 315))
    mark.set_info(title="Ana", content="Importante")
    page.add_freetext_annot(pymupdf.Rect(100, 500, 300, 540), "De otro programa", fontsize=12)
    del page, note, answer, mark  # nobody else holds the page, as in the program
    yield document
    document.close()


def note_of(document):
    return next(note for note in page_notes(document, 0) if note.kind == notes.NOTE)


def said(thread):
    return [(message.author, message.text) for message in thread]


def test_a_note_is_read_with_its_answers_and_without_the_states(doc):
    note = note_of(doc)
    assert said(note.thread) == [("Ana", "¿Esto es así?"), ("Luis", "Sí, mira el artículo 3")]
    assert as_text(note.thread) == " ↳ Luis: Sí, mira el artículo 3"
    assert sum(note.kind == notes.NOTE for note in page_notes(doc, 0)) == 1


def test_the_comment_of_a_mark_is_a_conversation_too(doc):
    (mark,) = page_drawings(doc, 0)
    assert said(mark.thread) == [("Ana", "Importante")]
    conversations.reply(0, mark.thread, "De acuerdo", "Eva").apply(doc)
    (mark,) = page_drawings(doc, 0)
    assert said(mark.thread)[1:] == [("Eva", "De acuerdo")]


def test_an_answer_is_written_as_adobe_does_and_undone(doc):
    before = doc.xref_get_key(doc[0].xref, "Annots")
    order = conversations.reply(0, note_of(doc).thread, "Gracias", "  Eva   Ruiz ")
    order.apply(doc)
    order.apply(doc)  # recovered twice: only one
    thread = note_of(doc).thread
    assert said(thread)[1:] == [("Luis", "Sí, mira el artículo 3"), ("Eva Ruiz", "Gracias")]
    answer = thread[-1]
    assert answer.ours and answer.when
    assert doc.xref_get_key(answer.xref, "IRT") == ("xref", f"{thread[0].xref} 0 R")
    assert doc.xref_get_key(answer.xref, "RT") == ("name", "/R")
    assert int(doc.xref_get_key(answer.xref, "F")[1]) & 2  # no second icon over the first
    order.undo(doc)
    assert doc.xref_get_key(doc[0].xref, "Annots") == before


def test_an_answer_is_saved_and_read_by_others(doc, tmp_path):
    conversations.reply(0, note_of(doc).thread, "Gracias (ñ €)", "").apply(doc)
    path = tmp_path / "respuesta.pdf"
    doc.save(path, garbage=3)
    with pymupdf.open(path) as saved:
        thread = note_of(saved).thread
        assert said(thread)[-1] == ("", "Gracias (ñ €)")
        assert any(
            annot.info["content"] == "Gracias (ñ €)" and annot.irt_xref == thread[0].xref
            for annot in saved[0].annots()
        )


def test_an_answer_is_taken_away_and_put_back(doc):
    note = note_of(doc)
    answer = note.thread[1]
    order = Remove(conversations.answer_order(0, answer, note.rect))
    order.apply(doc)
    assert said(note_of(doc).thread) == [("Ana", "¿Esto es así?")]
    order.undo(doc)
    assert said(note_of(doc).thread) == said(note.thread)


def test_other_words_keep_everything_else_and_undo_is_exact(doc):
    note = note_of(doc)
    xref = note.thread[0].xref
    keys = [key for key in doc.xref_get_keys(xref)]
    before = [doc.xref_get_key(xref, key) for key in keys]
    order = conversations.edited(0, note.thread[0], "¿Y esto?")
    order.apply(doc)
    after = note_of(doc)
    assert after.text == "¿Y esto?" and after.thread[0].author == "Ana"
    assert said(after.thread)[1:] == said(note.thread)[1:]
    assert doc.xref_get_key(xref, "RC")[0] == "null"  # it would say the old words
    order.undo(doc)
    assert [doc.xref_get_key(xref, key) for key in keys] == before


@pytest.mark.parametrize("kind", [EditMessage, AddReply])
def test_written_in_the_journal_and_read_back(doc, kind):
    thread = note_of(doc).thread
    make = conversations.edited if kind is EditMessage else conversations.reply
    order = make(0, thread[0] if kind is EditMessage else thread, "Otra cosa")
    assert isinstance(order, kind)
    assert command_from_dict(order.to_dict()) == order


def test_found_again_by_its_name_when_its_number_changed(doc):
    order = conversations.edited(0, note_of(doc).thread[0], "Cambiada")
    data = {**order.to_dict(), "xref": doc[0].xref}
    command_from_dict(data).apply(doc)
    assert note_of(doc).text == "Cambiada"


def test_answering_what_is_not_there_says_so(doc):
    order = conversations.reply(0, note_of(doc).thread, "Gracias")
    note = note_of(doc)
    Remove(note.order()).apply(doc)
    with pytest.raises(CommandError):
        order.apply(doc)


def test_ours_answered_keeps_its_answers_when_changed(doc):
    ours = AddNote(0, (400.0, 400.0), "Mía", (1.0, 0.8, 0.0), "lectorpdf-mia")
    ours.apply(doc)
    mine = next(note for note in page_notes(doc, 0) if note.text == "Mía")
    assert mine.ours and mine.foreign is None
    conversations.reply(0, _alone(doc, mine), "Vista", "Ana").apply(doc)
    mine = next(note for note in page_notes(doc, 0) if note.text == "Mía")
    assert mine.foreign is not None
    conversations.edited(0, mine.thread[0], "Mía, corregida").apply(doc)
    mine = next(note for note in page_notes(doc, 0) if note.text == "Mía, corregida")
    assert said(mine.thread)[1:] == [("Ana", "Vista")]


def _alone(document, note):
    """The conversation of a note that nobody has answered yet."""
    xref = next(annot.xref for annot in document[0].annots() if annot.info["id"] == note.name)
    message = conversations._message(document, xref)
    return (message,)


def test_a_text_box_of_another_program_becomes_ours_and_comes_back(doc):
    box = next(note for note in page_notes(doc, 0) if note.kind == notes.TEXT_BOX)
    assert box.adoptable
    new = replace(box.adopted(), text="Corregido")
    assert isinstance(new, AddTextBox)
    order = notes.Replace(box.order(), new)
    order.apply(doc)
    now = [note for note in page_notes(doc, 0) if note.kind == notes.TEXT_BOX]
    assert [(note.text, note.ours) for note in now] == [("Corregido", True)]
    order.undo(doc)
    now = [note for note in page_notes(doc, 0) if note.kind == notes.TEXT_BOX]
    assert [(note.text, note.ours) for note in now] == [("De otro programa", False)]


def test_dates():
    assert read_date("D:20261225103000") == "2026-12-25T10:30"
    assert read_date("D:2026") == "2026-01-01T00:00"
    assert read_date("ayer") == "" and read_date("D:20261399") == ""
    assert read_date(conversations.date_now())[:4].isdigit()
    assert read_date("D:20261225100000+02'00'") == read_date("D:20261225080000Z")
