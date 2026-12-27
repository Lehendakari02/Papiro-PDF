"""Tests for writing in turned pages and in words that go up or down a page:
they are worked on as if they were level (``app.core.page_level``)."""

import pymupdf
import pytest

from app.core import paragraphs, replace_text, text_edit
from app.core.commands import CommandError, command_from_dict
from app.core.paragraphs import edit_paragraph, page_paragraphs
from app.core.search import SearchOptions

LONG = "El plazo de entrega es de diez días desde la firma del contrato por las dos partes."
UNDER = "Este otro párrafo está debajo y hace sitio."


@pytest.fixture(autouse=True)
def no_fonts_of_this_computer(monkeypatch):
    monkeypatch.setattr(text_edit, "font_folders", lambda: [])
    monkeypatch.setattr(text_edit, "_installed", None)


def turned_doc(turn, size=(400, 300)):
    """A page the file says is turned, that is seen ``size`` wide and tall
    with its text upright."""
    paper = size if turn in (0, 180) else size[::-1]
    doc = pymupdf.open()
    page = doc.new_page(width=paper[0], height=paper[1])
    page.set_rotation(turn)
    for text, top in ((LONG, 50), (UNDER, 115)):
        box = pymupdf.Rect(50, top, 250, top + 60) * page.derotation_matrix
        box.normalize()
        assert page.insert_textbox(box, text, fontsize=11, rotate=turn) >= 0
    return doc


def same_picture(one, other) -> bool:
    a, b = one.get_pixmap(dpi=72), other.get_pixmap(dpi=72)
    if (a.width, a.height) != (b.width, b.height):
        return False
    far = sum(abs(x - y) > 90 for x, y in zip(a.samples, b.samples, strict=True))
    return far < 0.004 * len(a.samples)


def found(doc, start):
    return next(one for one in page_paragraphs(doc, 0)[0] if one.text.startswith(start))


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_a_turned_page_is_written_as_one_that_is_not(turn):
    level, doc = turned_doc(0), turned_doc(turn)
    assert same_picture(doc[0], level[0])
    before = doc[0].get_pixmap(dpi=72).samples
    text = LONG + 3 * " Y se añade una frase más, que empuja lo de abajo."
    for one in (level, doc):
        order = edit_paragraph(found(one, "El plazo"), text).prepared(one)
        order = command_from_dict(order.to_dict())
        assert order.apply(one) == [0]
    assert doc[0].rotation == turn
    assert same_picture(doc[0], level[0]), "it is seen the same"
    boxes = [found(one, "Este otro").box for one in (level, doc)]
    assert boxes[0] == pytest.approx(boxes[1], abs=0.5), "what is under it makes room"
    assert boxes[0][1] > 125
    order.undo(doc)
    assert doc[0].get_pixmap(dpi=72).samples == before


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_marks_links_and_notes_go_with_their_words(turn):
    level, doc = turned_doc(0), turned_doc(turn)
    after = []
    for one in (level, doc):
        page = one[0]
        there = page.derotation_matrix
        under = pymupdf.Rect(found(one, "Este otro").box)
        mark = page.add_highlight_annot(under.quad * there)
        mark.update()
        page.insert_link({"kind": pymupdf.LINK_URI, "from": under * there, "uri": "http://a.b"})
        page.add_text_annot(pymupdf.Point(300, under.y0 + 5) * there, "nota")
        one = pymupdf.open("pdf", one.tobytes())
        text = LONG + 3 * " Y se añade una frase más, que empuja lo de abajo."
        edit_paragraph(found(one, "El plazo"), text).prepared(one).apply(one)
        now = pymupdf.Rect(found(one, "Este otro").box)
        assert now.y0 > under.y0 + 5
        page = one[0]
        turned = page.rotation_matrix
        link = page.get_links()[0]["from"]  # (as it is seen)
        assert tuple(link) == pytest.approx(tuple(now), abs=1.5)
        marks = [annot for annot in page.annots() if annot.type[1] == "Highlight"]
        corners = [pymupdf.Point(point) * turned for point in marks[0].vertices]
        assert min(p.y for p in corners) == pytest.approx(now.y0, abs=2)
        assert max(p.y for p in corners) == pytest.approx(now.y1, abs=2)
        after.append(one)
    assert same_picture(after[0][0], after[1][0])


def test_changing_it_many_times_does_not_pile_up_turns():
    doc = turned_doc(90)
    sizes = []
    for number in range(4):
        order = edit_paragraph(found(doc, "El plazo"), f"{LONG} {number}").prepared(doc)
        order.apply(doc)
        sizes.append(doc[0].read_contents().count(b" cm"))
    assert sizes[1] == sizes[-1]


def test_words_up_the_side_of_a_page_are_written_too():
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((60, 60), "Texto normal de la página", fontsize=11)
    page.insert_text((30, 250), "Referencia 2024", fontsize=9, rotate=90)
    page.insert_text((370, 50), "Hacia abajo", fontsize=9, rotate=270)
    normal = found(doc, "Texto normal")
    assert (normal.level, normal.turned, normal.lies) == (0, 0, ())
    side = found(doc, "Referencia")
    assert side.level == 90 and side.turned == 270
    x0, y0, x1, y1 = side.box
    assert x1 - x0 < 15 < 60 < y1 - y0 and abs(y1 - 250) < 2 and x0 > 15
    edit_paragraph(side, "Referencia 2025-B").prepared(doc).apply(doc)
    side = found(doc, "Referencia")
    assert side.text == "Referencia 2025-B" and abs(side.box[3] - 250) < 2
    assert side.box[3] - side.box[1] > y1 - y0, "it grows upwards"
    # Moved as it is seen: 20 to the right and 10 up.
    was = side.box
    edit_paragraph(side, side.text, dx=20, dy=-10).prepared(doc).apply(doc)
    now = found(doc, "Referencia").box
    assert now == pytest.approx((was[0] + 20, was[1] - 10, was[2] + 20, was[3] - 10), abs=0.5)
    down = found(doc, "Hacia abajo")
    assert down.level == 270 and down.turned == 90
    edit_paragraph(down, "").prepared(doc).apply(doc)
    texts = [one.text for one in page_paragraphs(doc, 0)[0]]
    assert sorted(texts) == ["Referencia 2025-B", "Texto normal de la página"]


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_replace_and_correct_in_a_turned_page(turn):
    doc = turned_doc(turn)
    order = replace_text.replace_text("contrato", "documento", SearchOptions()).prepared(doc)
    assert (order.done, order.missed) == (1, ())
    order.apply(doc)
    assert "del documento por" in found(doc, "El plazo").text
    page = doc[0]
    word = next(w for w in page.get_text("words") if w[4] == "diez")
    box = (pymupdf.Rect(word[:4]) * page.rotation_matrix).normalize()
    order = text_edit.change_text(0, [tuple(box)], "diez", "once").prepared(doc)
    order.apply(doc)
    assert "es de once días" in found(doc, "El plazo").text


def test_slanting_words_are_left_alone():
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    pivot = pymupdf.Point(100, 200)
    page.insert_text(pivot, "Borrador", fontsize=30, morph=(pivot, pymupdf.Matrix(30)))
    assert page_paragraphs(doc, 0) == ([], text_edit.NOT_LEVEL)


def test_the_page_is_as_it_was_if_it_cannot_be_done():
    doc = turned_doc(90)
    before = {
        key: doc.xref_get_key(doc[0].xref, key)
        for key in ("MediaBox", "CropBox", "Rotate", "Contents")
    }
    one = found(doc, "El plazo")
    order = paragraphs.EditParagraph(0, one.box, "No está", "x", level=one.level)
    with pytest.raises(CommandError):
        order.prepared(doc)
    after = {key: doc.xref_get_key(doc[0].xref, key) for key in before}
    assert after == before
