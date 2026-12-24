"""Deshacer after saving, and after other changes were undone (review of December 2026).

Each case does some changes, maybe saves in between (saving drops what nothing
uses any more and reads the document again) and undoes them one by one: the
document must go back through the same states, and forward again.
"""

import json

import pymupdf
import pytest

from app.core import bookmarks, margins, page_images, page_marks, page_orders, sheets
from app.core.commands import command_from_dict, new_name
from app.core.page_size import resize_pages
from app.core.redaction import cover_areas
from app.core.saving import save_to, write_copy
from app.core.text_edit import change_text


def _picture() -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 20), False)
    pixmap.set_rect(pixmap.irect, (200, 0, 0))
    return pixmap.tobytes("png")


def _doc():
    doc = pymupdf.open()
    for number in range(3):
        page = doc.new_page()
        page.insert_text((72, 100), f"Texto secreto de la hoja {number}")
        page.insert_text((72, 700), "Lo de abajo se queda")
        page.insert_image(pymupdf.Rect(100, 300, 300, 400), stream=_picture())
        page.add_highlight_annot(pymupdf.Rect(72, 690, 200, 704))
    link = {"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(72, 200, 200, 220), "page": 0}
    doc[1].insert_link({**link, "to": pymupdf.Point(0, 0)})
    doc.set_toc([[1, "Uno", 1], [2, "Dos", 2], [1, "Tres", 3]])
    return pymupdf.open("pdf", doc.tobytes())


def _change(kind: str, doc):
    if kind == "remove picture":
        return page_images.remove_image(page_images.page_images(doc, 0)[0], 0)
    if kind == "move picture":
        picture = page_images.page_images(doc, 0)[0]
        return page_images.move_image(picture, 0, (50, 500, 150, 550))
    if kind == "swap picture":
        return page_images.swap_image(page_images.page_images(doc, 0)[0], 0, _picture())
    if kind == "size":
        return resize_pages([0], (420, 595))
    if kind == "margin":
        return margins.AddMargin((0,), 50, 20, 10, new_name())
    if kind == "numbers":
        texts = (("bottom-center", page_marks.PAGE),)
        return page_marks.PageMarks(texts, first=0, last=doc.page_count - 1, count=doc.page_count)
    if kind == "bookmark":
        return bookmarks.AddBookmark(0, 100.0, "Marca", new_name())
    if kind == "sheet":
        return sheets.new_sheet(0)
    if kind == "turn":
        return page_orders.rotate_pages([0], 90)
    if kind == "cover":
        return cover_areas([(0, (60, 80, 300, 110))])
    if kind == "correct":
        page = doc[0]
        word = next(word for word in page.get_text("words") if word[4] == "secreto")
        box = tuple((pymupdf.Rect(word[:4]) * page.rotation_matrix).normalize())
        return change_text(0, [box], "secreto", "sabido")
    return page_orders.delete_pages([0])


def _state(doc):
    pages = [
        (
            page.get_pixmap(dpi=36, alpha=False).samples,
            page.get_text(),
            sorted(tuple(round(v) for v in link["from"]) for link in page.get_links()),
            sorted(link.get("page", -1) for link in page.get_links()),
            [tuple(round(v) for v in annot.rect) for annot in page.annots()],
            tuple(round(v) for v in page.rect),
        )
        for page in doc
    ]
    return pages, doc.get_toc()


def _alike(one, other) -> bool:
    if one[1] != other[1] or len(one[0]) != len(other[0]):
        return False
    for (picture, *rest), (picture2, *rest2) in zip(one[0], other[0], strict=True):
        if rest != rest2 or len(picture) != len(picture2):
            return False
        # (A number written with four decimals can shade an edge differently.)
        far = sum(abs(a - b) > 60 for a, b in zip(picture, picture2, strict=True))
        if far > len(picture) * 0.001:
            return False
    return True


def _saved(doc, folder):
    temp = write_copy(doc, folder / "a.pdf")
    doc.close()
    return pymupdf.open("pdf", temp.read_bytes())


def _check(kinds, saves, folder):
    doc = _doc()
    states, orders = [_state(doc)], []
    for number, kind in enumerate(kinds):
        order = _change(kind, doc)
        if hasattr(order, "prepared"):
            order = order.prepared(doc)
        order = command_from_dict(json.loads(json.dumps(order.to_dict())))  # as from the journal
        order.apply(doc)
        orders.append(order)
        states.append(_state(doc))
        if number in saves:
            doc = _saved(doc, folder)
    for number in reversed(range(len(orders))):
        orders[number].undo(doc)
        assert _alike(_state(doc), states[number]), f"undoing «{kinds[number]}»"
    for number, order in enumerate(orders):
        order.apply(doc)
        assert _alike(_state(doc), states[number + 1]), f"doing «{kinds[number]}» again"


@pytest.mark.parametrize("kind", ["remove picture", "move picture", "swap picture"])
def test_a_change_of_a_picture_is_undone_after_saving(kind, tmp_path):
    _check([kind], {0}, tmp_path)
    _check(["numbers", kind, "size"], {1}, tmp_path)


BEFORE = [
    "remove picture", "move picture", "swap picture", "size", "margin", "numbers", "bookmark",
    "sheet", "turn",
]  # fmt: skip


@pytest.mark.parametrize("saves", [set(), {0, 1}])
@pytest.mark.parametrize("last", ["cover", "delete", "correct"])
@pytest.mark.parametrize("first", BEFORE)
def test_what_was_done_before_is_undone_too(first, last, saves, tmp_path):
    if (first, last) == ("sheet", "correct"):
        pytest.skip("a new sheet has no text to correct")
    _check([first, last], saves, tmp_path)


def test_the_bookmarks_stay_the_users_own_after_putting_a_page_back():
    with _doc() as doc:
        mark = bookmarks.AddBookmark(0, 100.0, "Marca", new_name())
        mark.apply(doc)
        order = page_orders.delete_pages([0]).prepared(doc)
        order.apply(doc)
        order.undo(doc)
        mark.undo(doc)
        assert [title for _level, title, _page in doc.get_toc()] == ["Uno", "Dos", "Tres"]


def test_links_of_a_turned_page_stay_in_their_place():
    with _doc() as doc:
        doc[1].set_rotation(90)
        before = [tuple(link["from"]) for link in doc[1].get_links()]
        order = cover_areas([(1, (10, 10, 40, 40))]).prepared(doc)
        order.apply(doc)
        order.undo(doc)
        after = [tuple(link["from"]) for link in doc[1].get_links()]
        assert after == [pytest.approx(place, abs=0.1) for place in before]


@pytest.mark.parametrize("before", ["numbers", "recognised"])
def test_covered_data_is_not_kept_with_the_page_as_it_was(before, tmp_path):
    """Numbering a page, or recognising it again, keeps how it was to undo it."""
    from app.core.text_layer import clear_invisible_text

    doc = _doc()
    if before == "numbers":
        _change("numbers", doc).apply(doc)
    else:
        clear_invisible_text(doc, 0)
    order = cover_areas([(0, (60, 80, 500, 110))]).prepared(doc)
    order.apply(doc)
    save_to(doc, tmp_path / "tapado.pdf")
    secret = b"Texto secreto de la hoja 0"
    with pymupdf.open(tmp_path / "tapado.pdf") as saved:
        for xref in range(1, saved.xref_length()):
            if saved.xref_is_stream(xref):
                content = saved.xref_stream(xref).lower()
                assert secret.lower() not in content and secret.hex().encode() not in content
    order.undo(doc)
    assert "secreto" in doc[0].get_text(), "and it can still be undone"
