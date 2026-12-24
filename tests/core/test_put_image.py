"""Pictures put on a page with «Poner imagen» (task H.3)."""

import pymupdf
import pytest

from app.core import arrange, pictures
from app.core.annotation_list import IMAGE, page_entries
from app.core.commands import command_from_dict, new_name
from app.core.drawing import page_drawings


def photo(kind: str = "jpeg", wide: int = 400, high: int = 200) -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, wide, high), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    pix.set_rect(pymupdf.IRect(0, 0, wide // 2, high // 2), (30, 30, 200))  # top left: blue
    return pix.tobytes(kind)


def put(doc, picture, rect=(100, 100, 300, 200)):
    order = pictures.AddPicture(0, rect, picture, new_name(), "Imagen", signs=False, image=True)
    order.apply(doc)
    return order


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_a_photo_is_seen_upright_and_read_back_as_a_photo(rotation):
    doc = pymupdf.open()
    doc.new_page().set_rotation(rotation)
    order = put(doc, photo())
    pix = doc[0].get_pixmap()
    assert pix.pixel(130, 115)[2] > 150, "blue at the top left"
    assert pix.pixel(270, 185)[0] > 150, "red at the bottom right"
    drawn = page_drawings(doc, 0)[0]
    assert drawn.image and drawn.picture.startswith(b"\xff\xd8\xff"), "not made a big PNG"
    again = drawn.order()
    assert again.image and not again.signs and again.name == order.name
    if rotation == 0:
        assert drawn.picture == photo(), "the very same photo"


def test_moving_it_keeps_what_it_is():
    doc = pymupdf.open()
    doc.new_page()
    put(doc, photo())
    size = (595, 842)
    change = arrange.moved(page_drawings(doc, 0)[0].order(), 50, 60, size)
    change.apply(doc)
    drawn = page_drawings(doc, 0)[0]
    assert drawn.image and drawn.rect == pytest.approx((150, 160, 350, 260), abs=0.5)
    change.undo(doc)
    assert page_drawings(doc, 0)[0].rect == pytest.approx((100, 100, 300, 200), abs=0.5)


def test_the_journal_brings_it_back_the_same():
    order = pictures.AddPicture(
        0, (1.0, 2.0, 3.0, 4.0), photo("png"), "n", "Imagen", signs=False, image=True
    )
    assert command_from_dict(order.to_dict()) == order
    stamp = pictures.AddPicture(0, (1.0, 2.0, 3.0, 4.0), b"x", "n", "Sello", signs=False)
    assert "image" not in stamp.to_dict()
    assert command_from_dict(stamp.to_dict()) == stamp


def test_it_is_listed_as_a_picture_not_as_a_signature(tmp_path):
    doc = pymupdf.open()
    doc.new_page()
    put(doc, photo("png"))
    path = tmp_path / "a.pdf"
    doc.save(path)
    with pymupdf.open(path) as saved:
        assert [entry.kind for entry in page_entries(saved, 0)] == [IMAGE]


def test_the_first_size_is_the_one_on_the_screen_with_room_around():
    page = (595.0, 842.0)
    assert pictures.first_size(photo("png", 100, 50), page) == pytest.approx(75)
    assert pictures.first_size(photo("png", 2000, 500), page) == pytest.approx(357)
    tall = pictures.first_size(photo("png", 500, 2000), page)
    assert tall * 4 == pytest.approx(421)
