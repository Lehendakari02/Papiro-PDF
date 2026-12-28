"""Tests for changing how something already on a page looks, and for writing
a comment about a mark or a drawing."""

import pymupdf
import pytest

from app.core.annotation_list import page_entries
from app.core.arrange import copy_of, look_of, moved, raised, recolored, with_comment, with_look
from app.core.commands import HIGHLIGHT, AddMarkup, Mark, command_from_dict, new_name
from app.core.drawing import ARROW, BOX, POLYGON, new_ink, new_path, new_shape, page_drawings
from app.core.notes import new_note, new_text_box, page_notes

PAGE = (595.0, 842.0)


@pytest.fixture
def doc():
    document = pymupdf.open()
    page = document.new_page(width=PAGE[0], height=PAGE[1])
    page.insert_text((72, 100), "Artículo 14. Los españoles son iguales ante la ley.")
    rect = tuple(page.search_for("Artículo 14")[0])
    AddMarkup(HIGHLIGHT, (Mark(0, (rect,), new_name()),), (1.0, 0.92, 0.23)).apply(document)
    new_ink(0, [[(100, 200), (150, 250), (200, 210)]]).apply(document)
    new_shape(BOX, 0, (100, 300), (200, 360)).apply(document)
    new_path(POLYGON, 0, [(300, 300), (380, 300), (340, 380)]).apply(document)
    yield document
    document.close()


def test_every_look_is_changed_in_its_place_and_undone(doc):
    wanted = {"width": 4.0, "opacity": 0.5, "dashed": True, "fill": True}
    before = page_drawings(doc, 0)
    changes = [with_look(item.order(), PAGE, **wanted) for item in before]
    for change in changes:
        change.apply(doc)
    for old, now in zip(before, sorted(page_drawings(doc, 0), key=before_order(before)), strict=1):
        look = look_of(now.order())
        assert look == pytest.approx({name: wanted[name] for name in look}, abs=0.01)
        assert now.name == old.name and now.color == pytest.approx(old.color, abs=0.01)
    for change in reversed(changes):
        change.undo(doc)
    for old, now in zip(before, sorted(page_drawings(doc, 0), key=before_order(before)), strict=1):
        assert look_of(now.order()) == pytest.approx(look_of(old.order()), abs=0.01)


def before_order(before):
    names = [item.name for item in before]
    return lambda item: names.index(item.name)


def test_only_what_makes_sense_can_be_chosen_and_the_same_changes_nothing():
    arrow = new_shape(ARROW, 0, (10, 10), (90, 90))
    assert "fill" not in look_of(arrow) and "dashed" in look_of(arrow)
    assert with_look(arrow, PAGE, fill=True) is None
    assert with_look(arrow, PAGE, width=arrow.width) is None
    assert look_of(new_note(0, (10, 10), "Hola")) == {}


def test_a_text_changes_its_letter_and_stays_on_the_page(doc):
    text = new_text_box(0, (400, 780), "Una frase que acaba\ncerca del borde")
    text.apply(doc)
    change = with_look(text, PAGE, size=24.0, font="serif", bold=True)
    change.apply(doc)
    (note,) = page_notes(doc, 0)
    assert (note.size, note.font, note.bold) == (24.0, "serif", True)
    assert note.rect[3] <= PAGE[1] + 0.5, "it goes up to fit"


def test_a_comment_is_written_read_moved_and_undone(doc):
    for item in page_drawings(doc, 0):
        assert item.comment == "" and item.can_say
        change = with_comment(item.order(), "Ojo: ñ, → y «dos»\nlíneas ")
        change.apply(doc)
        assert command_from_dict(change.to_dict()) == change, "it goes in the journal"
    for item in page_drawings(doc, 0):
        assert item.comment == "Ojo: ñ, → y «dos»\nlíneas"
        assert with_comment(item.order(), item.comment) is None
        green = recolored(item.order(), (0.1, 0.9, 0.1)).new
        assert green.comment == item.comment, "another colour keeps the comment"
    box = next(item for item in page_drawings(doc, 0) if item.kind == BOX)
    assert moved(box.order(), 10, 10, PAGE).new.comment == box.comment
    assert copy_of(box.order(), 0, PAGE).comment == box.comment
    texts = [entry.text for entry in page_entries(doc, 0)]
    assert all("Ojo: ñ, → y «dos» líneas" in text for text in texts)
    assert texts[0].startswith("Artículo 14")
    change = with_comment(box.order(), "")
    change.apply(doc)
    assert next(i for i in page_drawings(doc, 0) if i.name == box.name).comment == ""
    change.undo(doc)
    assert next(i for i in page_drawings(doc, 0) if i.name == box.name).comment


def test_other_readers_find_the_comment_where_they_look_and_theirs_is_not_lost(doc, tmp_path):
    item = page_drawings(doc, 0)[0]
    with_comment(item.order(), "Preguntar").apply(doc)
    doc.save(tmp_path / "a.pdf")
    with pymupdf.open(tmp_path / "a.pdf") as other:
        page = other[0]
        mark = next(a for a in page.annots() if a.info["id"] == item.name)
        assert mark.info["content"] == "Preguntar"
        mark.set_info(content="Cambiado en otro programa")
        (read,) = [i for i in page_drawings(other, 0) if i.name == item.name]
        assert read.comment == "Cambiado en otro programa"
        recolored(read.order(), (0.1, 0.9, 0.1)).apply(other)
        (read,) = [i for i in page_drawings(other, 0) if i.name == item.name]
        assert read.comment == "Cambiado en otro programa"


def test_a_text_at_the_foot_of_the_page_goes_up_to_be_read_whole():
    long = new_text_box(0, (555, 800), "en el borde de la hoja")
    up = raised(long, PAGE)
    assert up.origin[1] < 800 and up.origin[0] == 555
    assert raised(up, PAGE) == up
    fits = new_text_box(0, (72, 700), "cabe")
    assert raised(fits, PAGE) is fits
