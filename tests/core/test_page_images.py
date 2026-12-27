"""«Editar imágenes» (task E6): the pictures of the document itself."""

import pymupdf
import pytest

from app.core import page_images
from app.core.commands import CommandError, command_from_dict


def _png(width: int, height: int, color=(200, 0, 0)) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pixmap.set_rect(pixmap.irect, color)
    return pixmap.tobytes("png")


def _doc(rotation: int = 0):
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=600)
    page.insert_text((50, 40), "Encima y debajo")
    page.insert_image(pymupdf.Rect(50, 60, 150, 110), stream=_png(40, 20))
    page.insert_image(pymupdf.Rect(200, 300, 300, 400), stream=_png(10, 10, (0, 200, 0)))
    page.set_rotation(rotation)
    return doc


def test_the_pictures_of_a_page_are_found_where_they_are_seen():
    with _doc() as doc:
        found = page_images.page_images(doc, 0)
        assert [image.box for image in found] == [(50, 60, 150, 110), (200, 300, 300, 400)]
        assert found[0].pixels == (40, 20)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_a_picture_moves_and_grows_and_comes_back(rotation):
    with _doc(rotation) as doc:
        image = page_images.page_images(doc, 0)[0]
        x0, y0, x1, y1 = image.box
        wanted = (x0 + 20, y0 + 30, x0 + 20 + (x1 - x0) * 1.5, y0 + 30 + (y1 - y0) * 1.5)
        order = page_images.move_image(image, 0, wanted).prepared(doc)
        order.apply(doc)
        moved = page_images.page_images(doc, 0)[0].box
        assert all(abs(a - b) < 0.01 for a, b in zip(moved, wanted, strict=True))
        assert "Encima y debajo" in doc[0].get_text()
        order.undo(doc)
        assert page_images.page_images(doc, 0)[0].box == image.box


def test_a_picture_is_taken_away_and_put_back_and_the_text_stays():
    with _doc() as doc:
        image = page_images.page_images(doc, 0)[0]
        order = page_images.remove_image(image, 0).prepared(doc)
        order.apply(doc)
        assert len(page_images.page_images(doc, 0)) == 1
        assert "Encima y debajo" in doc[0].get_text()
        order.undo(doc)
        assert len(page_images.page_images(doc, 0)) == 2


@pytest.mark.parametrize("rotation", [0, 90])
def test_a_swapped_picture_is_upright_and_keeps_its_proportions(rotation):
    with _doc(rotation) as doc:
        image = page_images.page_images(doc, 0)[1]  # a square box
        order = page_images.swap_image(image, 0, _png(30, 10, (0, 0, 200))).prepared(doc)
        order.apply(doc)
        new = page_images.page_images(doc, 0)[1]
        assert new.pixels == (30, 10)
        x0, y0, x1, y1 = new.box
        assert abs((x1 - x0) / (y1 - y0) - 3) < 0.01, "wide as the new picture, as seen"
        assert abs((x0 + x1) / 2 - (image.box[0] + image.box[2]) / 2) < 0.01  # centred
        order.undo(doc)
        assert page_images.page_images(doc, 0)[1].pixels == (10, 10)


def test_the_order_is_written_down_and_read_back():
    with _doc() as doc:
        image = page_images.page_images(doc, 0)[0]
        order = page_images.swap_image(image, 0, _png(5, 5)).prepared(doc)
        again = command_from_dict(order.to_dict())
        assert again == order


def test_a_picture_that_is_not_there_any_more_is_not_changed():
    with _doc() as doc:
        image = page_images.page_images(doc, 0)[0]
        page_images.remove_image(image, 0).prepared(doc).apply(doc)
        with pytest.raises(CommandError):
            page_images.remove_image(image, 0).prepared(doc).apply(doc)


def test_too_small_is_not_asked():
    with _doc() as doc:
        image = page_images.page_images(doc, 0)[0]
        assert page_images.move_image(image, 0, (10, 10, 11, 11)) is None


PAGE = (600.0, 800.0)


def test_a_picture_moved_stays_on_the_page():
    box = (100.0, 100.0, 200.0, 150.0)
    assert page_images.moved_box(box, 50, 20, PAGE) == (150, 120, 250, 170)
    assert page_images.moved_box(box, 900, -900, PAGE) == (500, 0, 600, 50)
    # A scanned page wider than the page moves freely sideways.
    wide = (-10.0, 0.0, 700.0, 100.0)
    assert page_images.moved_box(wide, -40, 0, PAGE)[0] == -50


def test_a_picture_grown_stops_at_the_edge_of_the_page():
    box = (400.0, 100.0, 500.0, 150.0)  # 100 x 50
    grown = page_images.resized_box(box, (400, 100), (900, 400), PAGE)
    assert grown[2] == 600, "the right edge of the page"
    assert grown == (400, 100, 600, 200), "without being deformed"
    # Pulling up and left from the bottom right corner stops at the top.
    grown = page_images.resized_box(box, (500, 150), (-300, -300), PAGE)
    assert grown[1] == 0 and grown[3] == 150
    assert abs((grown[2] - grown[0]) / (grown[3] - grown[1]) - 2) < 1e-9
    # Deformed with Mayús: each side stops at its own edge.
    stretched = page_images.resized_box(box, (400, 100), (900, 400), PAGE, keep_shape=False)
    assert stretched == (400, 100, 600, 400)
    # Made smaller freely.
    assert page_images.resized_box(box, (400, 100), (450, 125), PAGE) == (400, 100, 450, 125)


def test_a_picture_already_past_the_edge_keeps_its_size_but_does_not_grow():
    box = (500.0, 100.0, 700.0, 200.0)  # sticks out on the right
    same = page_images.resized_box(box, (500, 100), (800, 200), PAGE)
    assert same == (500, 100, 700, 200)


# ---- through a window, as Word draws them ------------------------------------------


def _through_a_window(window: str = "50 490 100 50", inside: str = "") -> pymupdf.Document:
    """A red picture at (50, 60)-(150, 110), drawn as Word does."""
    doc = _doc()
    page = doc[0]
    page.clean_contents()
    name = next(one[7] for one in page.get_images(full=True) if one[2:4] == (40, 20))
    start = f"1 1 1 rg 0 0 400 600 re f\nq {window} re W* n {inside} "
    draw = f"100 0 0 50 50 490 cm /{name} Do Q\n"
    text = "BT /helv 12 Tf 0 g 50 560 Td (Encima y debajo) Tj ET\n"
    xref = page.get_contents()[0]
    doc.update_stream(xref, (start + draw + text).encode())
    return doc


def _red(doc, *places) -> list[bool]:
    pixmap = doc[0].get_pixmap()
    return [pixmap.pixel(x, y)[:3] == (200, 0, 0) for x, y in places]


def test_a_picture_with_a_window_is_seen_whole_where_it_goes():
    with _through_a_window(inside="/Nothing gs") as doc:
        image = page_images.page_images(doc, 0)[0]
        assert image.box == pytest.approx((50, 60, 150, 110)) and not image.whole
        order = page_images.move_image(image, 0, (200, 300, 400, 400)).prepared(doc)
        order.apply(doc)
        assert _red(doc, (100, 80), (205, 305), (395, 395)) == [False, True, True]
        assert b"/Nothing gs" in doc[0].read_contents().split(b"Do")[0].split(b"Q")[-1]
        (moved,) = page_images.page_images(doc, 0)
        page_images.move_image(moved, 0, (50, 200, 100, 225)).prepared(doc).apply(doc)
        assert _red(doc, (300, 350), (55, 205), (95, 220)) == [False, True, True]
        assert "Encima y debajo" in doc[0].get_text()


def test_a_cropped_picture_keeps_its_crop_when_it_moves():
    with _through_a_window("50 490 50 50") as doc:  # only its left half
        image = page_images.page_images(doc, 0)[0]
        assert image.box == pytest.approx((50, 60, 100, 110))
        assert image.whole == pytest.approx((50, 60, 150, 110))
        page_images.move_image(image, 0, (200, 300, 250, 350)).prepared(doc).apply(doc)
        assert _red(doc, (205, 325), (245, 325), (255, 325)) == [True, True, False]


def test_a_browser_window_round_the_page_changes_nothing_of_the_order():
    with _through_a_window("0 0 400 600") as doc:
        image = page_images.page_images(doc, 0)[0]
        page_images.move_image(image, 0, (200, 300, 300, 350)).prepared(doc).apply(doc)
        data = doc[0].read_contents()
        assert data.index(b" Do") < data.index(b"BT"), "still under the text"
        assert _red(doc, (100, 80), (250, 325)) == [False, True]


@pytest.mark.parametrize("window", ["50 490 100 50", "0 0 400 600"])
def test_a_picture_is_cropped_and_the_rest_can_come_back(window):
    with _through_a_window(window) as doc:
        image = page_images.page_images(doc, 0)[0]
        order = page_images.crop_image(image, 0, (75, 0, 125, 600)).prepared(doc)
        assert command_from_dict(order.to_dict()) == order
        order.apply(doc)
        assert _red(doc, (70, 80), (80, 80), (120, 80), (130, 80)) == [False, True, True, False]
        cropped = page_images.page_images(doc, 0)[0]
        assert cropped.box == pytest.approx((75, 60, 125, 110))
        page_images.crop_image(cropped, 0, cropped.whole).prepared(doc).apply(doc)
        assert _red(doc, (55, 80), (145, 80)) == [True, True]
        assert not page_images.page_images(doc, 0)[0].whole
        assert page_images.crop_image(cropped, 0, (0, 0, 10, 10)) is None


@pytest.mark.parametrize("rotation", [0, 90])
def test_a_picture_is_turned_and_mirrored(rotation):
    with _doc() as doc:
        two = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 20), False)
        two.set_rect(two.irect, (0, 0, 200))
        two.set_rect(pymupdf.IRect(0, 0, 20, 20), (200, 0, 0))  # its left half, red
        doc[0].insert_image(pymupdf.Rect(100, 200, 200, 250), stream=two.tobytes("png"))
        doc[0].set_rotation(rotation)
        size = (doc[0].rect.width, doc[0].rect.height)

        def corners():
            """Whether it is red up left, up right, down right and down left."""
            image = page_images.page_images(doc, 0)[2]
            x0, y0, x1, y1 = (round(value) for value in image.box)
            places = ((x0 + 5, y0 + 5), (x1 - 5, y0 + 5), (x1 - 5, y1 - 5), (x0 + 5, y1 - 5))
            return image, _red(doc, *places)

        image, (a, b, c, d) = corners()
        assert sorted((a, b, c, d)) == [False, False, True, True]
        for how, wanted in (
            (page_images.RIGHT, [d, a, b, c]),
            (page_images.LEFT, [b, c, d, a]),
            (page_images.MIRROR, [b, a, d, c]),
            (page_images.UPSIDE, [d, c, b, a]),
        ):
            order, box = page_images.turn_image(image, 0, how, size)
            order = order.prepared(doc)
            order.apply(doc)
            new, now = corners()
            assert new.box == pytest.approx(box, abs=0.01) and now == wanted, how
            order.undo(doc)


def test_a_long_picture_turned_still_fits_on_the_page():
    with _doc() as doc:
        image = page_images.page_images(doc, 0)[0]
        tall = page_images.move_image(image, 0, (10, 50, 110, 590)).prepared(doc)
        tall.apply(doc)
        image = page_images.page_images(doc, 0)[0]
        order, box = page_images.turn_image(image, 0, page_images.RIGHT, (400, 600))
        assert box[0] >= -0.01 and box[2] <= 400.01 and box[3] <= 600
        order.prepared(doc).apply(doc)
        assert page_images.page_images(doc, 0)[0].box == pytest.approx(box, abs=0.01)


def test_to_the_front_and_to_the_back():
    with _through_a_window() as doc:
        page = doc[0]
        page.draw_rect((50, 60, 100, 110), color=(0, 0, 1), fill=(0, 0, 1))
        assert _red(doc, (70, 80), (120, 80)) == [False, True]
        image = page_images.page_images(doc, 0)[0]
        front = page_images.order_image(image, 0, page_images.FRONT).prepared(doc)
        front.apply(doc)
        assert _red(doc, (70, 80), (120, 80)) == [True, True]
        image = page_images.page_images(doc, 0)[0]
        page_images.order_image(image, 0, page_images.BACK).prepared(doc).apply(doc)
        # Under the blue square, but not under the white the page is painted with.
        assert _red(doc, (70, 80), (120, 80)) == [False, True]
        assert "Encima y debajo" in doc[0].get_text()
