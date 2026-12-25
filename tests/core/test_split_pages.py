"""Tests for splitting scans of two pages at a time (task H.8)."""

import pymupdf
import pytest

from app.core.commands import HIGHLIGHT, AddMarkup, Mark, command_from_dict
from app.core.notes import AddNote
from app.core.page_orders import copy_of_pages
from app.core.redaction import CoverData
from app.core.saving import save_to
from app.core.split_pages import SplitPages, fold_of, two_on_it


def book(turn=0, sheets=3, fold=400, scanned=True):
    """Wide pages, each with two pages of a book: 1 and 2, 3 and 4…"""
    doc = pymupdf.open()
    for sheet in range(sheets):
        with pymupdf.open() as paper:
            page = paper.new_page(width=800, height=560)
            for side, start in ((0, 60), (1, fold + 50)):
                for line in range(20):
                    page.insert_text((start, 80 + line * 22), f"Hoja {sheet * 2 + side + 1} línea")
            page.draw_line((fold, 0), (fold, 560), color=(0.5, 0.5, 0.5), width=4)
            if scanned:
                picture = page.get_pixmap(dpi=100)
        new = doc.new_page(width=800, height=560)
        if scanned:
            new.insert_image(new.rect, pixmap=picture)
        words = doc[sheet]
        for side, start in ((0, 60), (1, fold + 50)):
            for line in range(20):
                words.insert_text(
                    (start, 80 + line * 22), f"Hoja {sheet * 2 + side + 1} línea", render_mode=3
                )
        new.set_rotation(turn)
    return doc


def do(doc, order):
    order = command_from_dict(order.prepared(doc).to_dict())
    order.apply(doc)
    return order


def look(doc):
    return [page.get_pixmap(dpi=40).samples for page in doc]


def texts(doc):
    return [{word[4] for word in page.get_text("words") if word[4].isdigit()} for page in doc]


def test_each_wide_page_becomes_two_in_the_order_of_reading():
    doc = book()
    done = do(doc, SplitPages((0, 1, 2)))
    assert doc.page_count == 6
    assert texts(doc) == [{"1"}, {"2"}, {"3"}, {"4"}, {"5"}, {"6"}]
    assert all(390 < page.rect.width < 410 and page.rect.height == 560 for page in doc)
    assert done.pages() == [0, 1, 2, 3, 4, 5]


@pytest.mark.parametrize("turn", [0, 180])
def test_undo_leaves_everything_as_it_was(turn):
    doc = book(turn)
    doc[1].set_cropbox(pymupdf.Rect(10, 10, 790, 550))
    before = look(doc)
    done = do(doc, SplitPages((0, 1, 2)))
    split = look(doc)
    done.undo(doc)
    assert doc.page_count == 3 and look(doc) == before
    done.apply(doc)
    assert look(doc) == split


def test_undo_works_after_saving(tmp_path):
    doc = book()
    before = look(doc)
    done = do(doc, SplitPages((0, 2)))
    save_to(doc, tmp_path / "partido.pdf")
    done.undo(doc)
    assert look(doc) == before


def test_a_page_turned_a_quarter_is_split_as_it_is_seen():
    doc = pymupdf.open()
    page = doc.new_page(width=560, height=800)  # seen wide, once turned
    page.set_rotation(90)
    for x, text in ((100, "izquierda"), (500, "derecha")):
        place = pymupdf.Point(x, 200) * page.derotation_matrix
        page.insert_text(place, text, rotate=90)
    assert two_on_it(page.rect.width, page.rect.height)
    done = do(doc, SplitPages((0,), by_fold=False))
    assert [page.get_text().strip() for page in doc] == ["izquierda", "derecha"]
    assert [round(page.rect.width) for page in doc] == [400, 400]
    done.undo(doc)
    assert doc[0].rect.width == 800


def test_the_fold_is_found_where_it_is():
    for fold in (360, 400, 430):  # the shadow of the fold, not just the middle
        doc = book(fold=fold, sheets=1)
        assert fold_of(doc[0]) * 800 == pytest.approx(fold, abs=8)
    with pymupdf.open() as paper:  # no shadow, and the text of the left goes on past the middle
        page = paper.new_page(width=800, height=560)
        for line in range(20):
            page.insert_text((40, 60 + line * 22), "texto que llena la hoja " * 3, fontsize=13)
            page.insert_text((470, 60 + line * 22), "la otra hoja, más corta", fontsize=12)
        end = max(word[2] for word in page.get_text("words") if word[0] < 460)
        assert 405 < end < 450
        assert end < fold_of(page) * 800 < 470
    with pymupdf.open() as blank:
        assert fold_of(blank.new_page(width=800, height=560)) == pytest.approx(0.5, abs=0.02)


def test_the_file_hardly_grows(tmp_path):
    doc = book(sheets=4)
    before = len(doc.tobytes(garbage=1))
    do(doc, SplitPages((0, 1, 2, 3)))
    assert len(doc.tobytes(garbage=1)) < before * 1.1, "each picture is there once"


def test_what_is_written_on_the_page_stays_with_its_half():
    doc = book(sheets=1)
    AddNote(0, (100, 100), "en la primera", (1, 1, 0), "lectorpdf-a").apply(doc)
    AddNote(0, (600, 100), "en la segunda", (1, 1, 0), "lectorpdf-b").apply(doc)
    mark = Mark(0, ((60.0, 200.0, 200.0, 214.0),), "lectorpdf-c")
    AddMarkup(HIGHLIGHT, (mark,), (1.0, 1.0, 0.0)).apply(doc)

    def names(page):
        return [a.info["id"] for a in page.annots() if a.info["id"].startswith("lectorpdf")]

    before, pictures = names(doc[0]), look(doc)
    done = do(doc, SplitPages((0,)))
    assert names(doc[0]) == ["lectorpdf-a", "lectorpdf-c"] and names(doc[1]) == ["lectorpdf-b"]
    done.undo(doc)
    assert names(doc[0]) == before and look(doc) == pictures


def test_the_layout_says_where_each_page_went():
    doc = book()
    order = SplitPages((0, 2)).prepared(doc)
    sizes = [(800.0, 560.0)] * 3
    mapping, then = order.layout(sizes, False)
    assert mapping == [0, 2, 3] and len(then) == 5
    back, before = order.layout(then, True)
    assert back == [0, None, 1, 2, None]
    assert before == [pytest.approx(size) for size in sizes]


def everything_in(data: bytes) -> str:
    """All the letters of a file, also what no page shows."""
    with pymupdf.open(stream=data) as saved:
        found = []
        for page in saved:
            page.set_cropbox(page.mediabox)
            found.append(page.get_text())
        return " ".join(found)


@pytest.mark.parametrize("turn", [0, 180])
def test_covering_data_on_a_half_covers_it_in_the_other_too(turn):
    doc = book(turn=0, sheets=1)
    doc[0].insert_text((100, 540), "DNI 12345678Z", fontsize=11)
    doc[0].set_rotation(turn)
    do(doc, SplitPages((0,)))
    assert "12345678Z" in everything_in(doc.tobytes())
    half = next(page.number for page in doc if page.search_for("12345678Z"))
    (box,) = doc[half].search_for("12345678Z")
    box = (box * doc[half].rotation_matrix).normalize()  # as it is seen
    cover = CoverData(((half, tuple(box)),)).prepared(doc)
    cover.apply(doc)
    assert "12345678Z" not in everything_in(doc.tobytes(garbage=1))
    other = doc[1 - half].get_pixmap(dpi=40).samples
    cover.undo(doc)
    assert doc[1 - half].get_pixmap(dpi=40).samples == other, "nothing seen on the other half"
    assert "12345678Z" in doc[half].get_text()


def test_halves_deleted_and_brought_back_still_know_each_other():
    doc = book(sheets=1)
    do(doc, SplitPages((0,)))
    pages = copy_of_pages(doc, [1])
    pages.apply(doc)
    pages.undo(doc)
    (box, *_rest) = doc[1].search_for("Hoja 2")
    cover = CoverData(((1, tuple(box)),)).prepared(doc)
    assert {page for page, _box in cover.areas} == {0, 1}
