"""The numbers a document gives its pages (i, ii, iii…) go with the pages."""

import random

import pymupdf
import pytest

from app.core import page_numbers, page_orders, sheets, split_pages
from app.core.combine import Source, extract, merge, split
from app.core.split_size import split_by_size

BOOK = ("i", "ii", "iii", "1", "2", "3", "A-1", "Índice")


def book(path=None, count=8):
    doc = pymupdf.open()
    for number in range(count):
        doc.new_page().insert_text((72, 72), f"Hoja {number + 1}")
    page_numbers.write(
        doc,
        [("r", 1, ""), ("r", 2, ""), ("r", 3, ""), ("D", 1, ""), ("D", 2, ""), ("D", 3, "")]
        + [("D", 1, "A-"), ("", 1, "Índice")],
    )
    if path is not None:
        doc.save(path)
        return path
    return pymupdf.open("pdf", doc.tobytes())


def plain(path, count):
    with pymupdf.open() as doc:
        for _number in range(count):
            doc.new_page()
        doc.save(path)
    return path


def numbers(path):
    with pymupdf.open(path) as doc:
        return page_numbers.texts(doc)


def test_what_is_written_is_what_other_programs_read(tmp_path):
    doc = book()
    assert page_numbers.texts(doc) == BOOK
    assert [page.get_label() for page in doc] == list(BOOK)
    assert doc.xref_get_key(doc.pdf_catalog(), "PageLabels/Nums")[1].count("<<") == 4


def test_a_numbering_cut_in_pieces_is_read_whole():
    doc = book()
    kids = []
    for body in ("0<</S/r>>", "3<</S/D/St 5>>"):
        kids.append(doc.get_new_xref())
        doc.update_object(kids[-1], f"<</Nums[{body}]>>")
    written = " ".join(f"{xref} 0 R" for xref in kids)
    doc.xref_set_key(doc.pdf_catalog(), "PageLabels", f"<</Kids[{written}]>>")
    assert page_numbers.texts(doc) == ("i", "ii", "iii", "5", "6", "7", "8", "9")


def test_one_two_three_is_no_numbering_of_its_own():
    doc = pymupdf.open()
    doc.new_page()
    doc.new_page()
    assert page_numbers.read(doc) is None
    doc.set_page_labels([{"startpage": 0, "prefix": "", "style": "D", "firstpagenum": 1}])
    assert page_numbers.read(doc) is None


def test_the_parts_keep_the_numbers_of_their_pages(tmp_path):
    path = book(tmp_path / "libro.pdf")
    made = split(Source(path), [[1, 2, 3], [5, 7, 0]], tmp_path, ["a.pdf", "b.pdf"])
    assert [numbers(one) for one in made] == [("ii", "iii", "1"), ("3", "Índice", "i")]
    assert numbers(extract(Source(path), [6], tmp_path / "c.pdf")) == ("A-1",)
    parts = split_by_size(Source(path), 10**6, tmp_path)
    assert numbers(parts.files[0]) == BOOK


def test_the_joined_document_has_the_numbers_of_each(tmp_path):
    path, other = book(tmp_path / "libro.pdf"), plain(tmp_path / "otro.pdf", 2)
    target = tmp_path / "unido.pdf"
    merge([Source(other), Source(path), Source(other)], target, pages=[None, [0, 3], None])
    assert numbers(target) == ("1", "2", "i", "1", "5", "6")
    merge([Source(other), Source(other)], target)
    assert numbers(target) == ()
    with pymupdf.open(target) as doc:
        assert doc.xref_get_key(doc.pdf_catalog(), "PageLabels")[0] == "null"


def test_moving_pages_moves_their_numbers():
    doc = book()
    order = page_orders.move_pages([6, 7], 0)
    order.apply(doc)
    assert page_numbers.texts(doc) == ("A-1", "Índice", "i", "ii", "iii", "1", "2", "3")
    order.undo(doc)
    assert page_numbers.texts(doc) == BOOK


def test_a_page_put_in_between_does_not_change_the_others():
    doc = book()
    sheet = sheets.new_sheet(4)
    sheet.apply(doc)
    assert page_numbers.texts(doc) == ("i", "ii", "iii", "1", "", "2", "3", "A-1", "Índice")
    sheet.undo(doc)
    assert page_numbers.texts(doc) == BOOK


def test_a_page_changed_for_another_is_still_that_page(tmp_path):
    doc = book()
    order = page_orders.replace_pages(4, 4, [plain(tmp_path / "nueva.pdf", 1)]).prepared(doc)
    order.apply(doc)
    assert page_numbers.texts(doc) == BOOK
    order.undo(doc)
    assert page_numbers.texts(doc) == BOOK


def test_the_halves_of_a_sheet_have_its_number():
    doc = book()
    order = split_pages.SplitPages((3,)).prepared(doc)
    order.apply(doc)
    assert page_numbers.texts(doc)[3:5] == ("1", "1")
    order.undo(doc)
    assert page_numbers.texts(doc) == BOOK


def test_undoing_the_loss_of_the_whole_preface_brings_its_numbers_back():
    doc = book()
    order = page_orders.delete_pages([0, 1, 2, 6, 7]).prepared(doc)
    order.apply(doc)
    assert page_numbers.texts(doc) == ()  # 1, 2, 3
    order.undo(doc)
    assert page_numbers.texts(doc) == BOOK


@pytest.mark.parametrize("seed", range(40))
def test_undoing_always_leaves_the_numbers_as_they_were(seed, tmp_path):
    chance = random.Random(seed)
    doc = book()
    history = []
    for _step in range(5):
        count = doc.page_count
        some = sorted(chance.sample(range(count), chance.randint(1, max(1, min(3, count - 1)))))
        what = chance.randrange(5) if count > 1 else 4
        if what == 0:
            order = page_orders.delete_pages(some)
        elif what == 1:
            order = page_orders.move_pages(some, chance.randint(0, count))
        elif what == 2:
            order = page_orders.duplicate_pages(some)
        elif what == 3:
            source = book(tmp_path / "otro.pdf")
            order = page_orders.insert_pages(chance.randint(0, count), [source])
        else:
            order = sheets.new_sheet(chance.randint(0, count))
        order = order.prepared(doc) if hasattr(order, "prepared") else order
        before = page_numbers.texts(doc)
        order.apply(doc)
        history.append((order, before))
    for order, before in reversed(history):
        order.undo(doc)
        assert page_numbers.texts(doc) == before
