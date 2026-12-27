"""Tests for page numbers, headers, footers and watermarks (task O.9)."""

from dataclasses import replace

import pymupdf
import pytest

from app.core import page_marks
from app.core.commands import CommandError, command_from_dict
from app.core.page_marks import (
    BOTTOM_CENTER,
    BOTTOM_RIGHT,
    NUMBER_STYLES,
    PAGE,
    TOP_LEFT,
    TOP_RIGHT,
    TOTAL,
    WHOLE_PAGE,
    PageMarks,
    Watermark,
    filled,
    has_marks,
    page_number_text,
    place_texts,
    preview,
    remove_all,
    watermark_size,
)


def make(count=4, text="cuerpo"):
    doc = pymupdf.open()
    for number in range(count):
        page = doc.new_page()
        page.insert_text((72, 100), f"{text} {number}")
    return doc


def words(page):
    return page.get_text().split()


def numbers(count=4, **changes):
    values = dict(
        texts=((BOTTOM_CENTER, f"Página {PAGE} de {TOTAL}"),),
        first=0,
        last=count - 1,
        count=count,
    )
    values.update(changes)
    return PageMarks(**values)


def reopened(doc):
    return pymupdf.open("pdf", doc.tobytes(garbage=3))


def test_every_page_gets_its_number():
    doc = make()
    numbers().apply(doc)
    for number, page in enumerate(doc):
        assert words(page)[-4:] == ["Página", str(number + 1), "de", "4"]
    assert has_marks(doc)


def test_the_number_is_at_the_bottom_in_the_middle():
    doc = make()
    numbers().apply(doc)
    page = doc[0]
    found = page.search_for("Página 1 de 4")[0]
    assert found.y0 > page.rect.height - 60, "near the bottom"
    middle = (found.x0 + found.x1) / 2
    assert middle == pytest.approx(page.rect.width / 2, abs=2)


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_turned_pages_have_it_where_they_are_seen(rotation):
    doc = make(1)
    doc[0].set_cropbox(pymupdf.Rect(30, 40, 500, 700))  # cut too: the hard case
    doc[0].set_rotation(rotation)
    PageMarks(texts=((BOTTOM_RIGHT, "ABC"),), count=1).apply(doc)
    page = doc[0]
    found = page.search_for("ABC")[0] * page.rotation_matrix  # as shown
    shown = page.rect
    assert found.y1 > shown.height - 50 and found.y1 < shown.height, "at the foot"
    assert found.x1 > shown.width - 50 and found.x1 < shown.width, "on the right"
    assert found.width > found.height, "written level, not on its side"


def test_header_footer_and_a_range_starting_at_another_number():
    doc = make(5)
    texts = place_texts(
        [(TOP_LEFT, "Contrato de alquiler"), (TOP_RIGHT, PAGE), (TOP_RIGHT, "Anexo")]
    )
    assert texts == ((TOP_LEFT, "Contrato de alquiler"), (TOP_RIGHT, f"{PAGE}     Anexo"))
    PageMarks(texts=texts, first=1, last=3, start=1, count=5).apply(doc)
    assert words(doc[0]) == ["cuerpo", "0"], "the cover is left as it was"
    assert words(doc[4]) == ["cuerpo", "4"]
    assert "Contrato" in words(doc[1]) and words(doc[1])[-2:] == ["1", "Anexo"]
    assert words(doc[3])[-2:] == ["3", "Anexo"]
    header = doc[2].search_for("Contrato")[0]
    assert header.y1 < 60


def test_texts_are_filled_and_styles_shown():
    assert filled(f"Página {PAGE} de {TOTAL}", 3, 9) == "Página 3 de 9"
    assert filled("{pagina}/{total}", 3, 9) == "3/9", "without the accent too"
    assert page_number_text(NUMBER_STYLES[2]) == "Página 1 de 12"
    assert place_texts([(BOTTOM_CENTER, "  "), (TOP_LEFT, " a   b ")]) == ((TOP_LEFT, "a b"),)


def test_spanish_letters_and_a_long_text_fit():
    doc = make(1)
    long = "Solicitud de autorización de ñandúes " * 8
    PageMarks(texts=((TOP_LEFT, long), (BOTTOM_CENTER, "¿Año? ¡Sí! 25 €")), count=1).apply(doc)
    page = doc[0]
    text = page.get_text()
    assert "¿Año? ¡Sí! 25 €" in text
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            assert line["bbox"][2] <= page.rect.width + 0.5, "nothing outside the page"


def test_the_watermark_crosses_the_page_and_lets_the_text_be_read():
    doc = make(2)
    PageMarks(watermark=Watermark("COPIA"), first=0, last=1, count=2).apply(doc)
    page = doc[0]
    assert "COPIA" in words(page) and "cuerpo" in words(page)
    spans = [
        span
        for block in page.get_text("rawdict")["blocks"]
        for line in block.get("lines", [])
        for span in line["spans"]
        if span["font"].startswith("Helvetica-Bold")
    ]
    assert spans, "in bold Helvetica"
    line = next(
        line
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        if "COPIA" in "".join(span["text"] for span in line["spans"])
    )
    dx, dy = line["dir"]
    assert dx > 0.5 and dy < -0.5, "diagonal, going up to the right"
    # Seen through: the page under it is not covered with solid grey.
    middle = pymupdf.Rect(200, 300, 400, 550)  # nothing else there
    picture = page.get_pixmap(dpi=30, colorspace=pymupdf.csGRAY, clip=middle)
    assert min(picture.samples) > 140, "light: what is below is still read"
    assert min(picture.samples) < 245, "but it is seen"


def test_a_horizontal_watermark_and_its_sizes():
    doc = make(1)
    mark = Watermark("BORRADOR", diagonal=False, size=1.0)
    PageMarks(watermark=mark, count=1).apply(doc)
    line = next(
        line
        for block in doc[0].get_text("dict")["blocks"]
        for line in block.get("lines", [])
        if "BORRADOR" in "".join(span["text"] for span in line["spans"])
    )
    assert line["dir"] == pytest.approx((1, 0))
    assert line["bbox"][0] > 0 and line["bbox"][2] < doc[0].rect.width
    small = watermark_size(595, 842, Watermark("BORRADOR", size=0.45))
    big = watermark_size(595, 842, Watermark("BORRADOR", size=1.0))
    assert small < big
    assert watermark_size(595, 842, Watermark("   ")) == 0


def test_putting_them_again_replaces_the_old_ones():
    doc = make(3)
    numbers(3).apply(doc)
    again = numbers(3, texts=((BOTTOM_RIGHT, PAGE),), watermark=Watermark("COPIA"))
    again.apply(doc)
    assert words(doc[1]) == ["cuerpo", "1", "COPIA", "2"], "one number, not two"
    again.undo(doc)
    assert words(doc[1])[-4:] == ["Página", "2", "de", "3"], "the first ones come back"


def test_remove_and_undo():
    doc = make(3)
    first = numbers(3, watermark=Watermark("CONFIDENCIAL"))
    first.apply(doc)
    removal = remove_all(3)
    assert removal.empty
    removal.apply(doc)
    assert [words(page) for page in doc] == [["cuerpo", str(n)] for n in range(3)]
    assert not has_marks(doc)
    removal.undo(doc)
    assert "CONFIDENCIAL" in words(doc[2])
    first.undo(doc)
    assert [words(page) for page in doc] == [["cuerpo", str(n)] for n in range(3)]


def test_other_programs_marks_are_not_touched():
    doc = make(1)
    page = doc[0]
    page.insert_text((300, 820), "Pie de otro programa")
    order = numbers(1)
    order.apply(doc)
    remove_all(1).apply(doc)
    assert "otro" in words(doc[0]) and "Página" not in words(doc[0])


def test_saved_and_opened_again_then_undone():
    doc = reopened(make(3))
    order = numbers(3, watermark=Watermark("COPIA"))
    order.apply(doc)
    saved = reopened(doc)
    assert has_marks(saved)
    assert words(saved[2])[-4:] == ["Página", "3", "de", "3"]
    order.apply(saved)  # recovered from the journal after it was saved: nothing twice
    assert words(saved[2]).count("COPIA") == 1
    order.undo(saved)
    assert [words(page) for page in saved] == [["cuerpo", str(n)] for n in range(3)]
    remove_all(3).apply(saved)  # the program opens it later and takes them away
    assert not has_marks(saved)


def test_journal_round_trip():
    order = numbers(watermark=Watermark("COPIA", (1, 0, 0), 0.5, False, 0.45), start=7)
    again = command_from_dict(order.to_dict())
    assert again == order
    removal = remove_all(2)
    assert command_from_dict(removal.to_dict()) == removal


def test_wrong_pages_and_places_are_refused():
    doc = make(2)
    with pytest.raises(CommandError):
        numbers(2, last=5).apply(doc)
    with pytest.raises(CommandError):
        PageMarks(texts=(("middle", "x"),), count=2).apply(doc)
    assert not has_marks(doc)


def test_inherited_resources_and_shared_contents(sample):
    """A real PDF (the BOE): its pages keep their letters and pictures."""
    with pymupdf.open(sample("boe.pdf")) as doc:
        before = [page.get_text() for page in doc]
        count = doc.page_count
        PageMarks(
            texts=((BOTTOM_RIGHT, f"{PAGE}/{TOTAL}"),),
            watermark=Watermark("COPIA"),
            last=count - 1,
            count=count,
        ).apply(doc)
        for number, page in enumerate(doc):
            text = page.get_text()
            assert before[number].split()[:20] == text.split()[:20]
            assert f"{number + 1}/{count}" in text


def test_a_form_stays_a_form(sample, tmp_path):
    with pymupdf.open(sample("formulario.pdf")) as doc:
        last = doc.page_count - 1
        PageMarks(watermark=Watermark("COPIA"), count=last + 1, last=last).apply(doc)
        doc.save(tmp_path / "copia.pdf")
    with pymupdf.open(tmp_path / "copia.pdf") as again:
        assert "COPIA" in again[0].get_text()
        assert list(again[0].widgets()), "the form is still a form"


def test_preview_does_not_change_the_file(sample, tmp_path):
    path = tmp_path / "boe.pdf"
    path.write_bytes(sample("boe.pdf").read_bytes())
    before = path.read_bytes()
    order = numbers(1, last=0, watermark=Watermark("COPIA"))
    png = preview(path, None, 0, order, 300)
    assert png.startswith(b"\x89PNG")
    assert path.read_bytes() == before
    picture = pymupdf.Pixmap(png)
    assert picture.width == 300


# ---- a picture, a colour for the paper and numbers that go on (task V.11) ----


def logo(color=(200, 0, 0), size=(60, 30), see_through=False):
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, *size), see_through)
    pixmap.set_rect(pixmap.irect, (*color, 255) if see_through else color)
    if see_through:
        pixmap.set_rect(pymupdf.IRect(0, 0, size[0] // 2, size[1]), (0, 0, 0, 0))
    return pixmap.tobytes("png")


def color_at(page, x, y):
    picture = page.get_pixmap()
    return picture.pixel(int(x), int(y))


def scanned(count=1):
    """Pages that are a picture with a black band."""
    band = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 100, 140), False)
    band.set_rect(band.irect, (255, 255, 255))
    band.set_rect(pymupdf.IRect(0, 68, 100, 72), (0, 0, 0))
    doc = pymupdf.open()
    for _number in range(count):
        page = doc.new_page()
        page.insert_image(page.rect, pixmap=band, keep_proportion=False)
    return doc


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_a_logo_in_a_corner_upright_on_turned_pages(rotation):
    doc = make(1)
    doc[0].set_rotation(rotation)
    half = Watermark("", opacity=1.0, picture=logo(see_through=True), place=TOP_RIGHT, size=1.0)
    PageMarks(watermark=half, count=1).apply(doc)
    page = doc[0]
    found = [info["bbox"] for info in page.get_image_info()]
    shown = pymupdf.Rect(found[0]) * page.rotation_matrix
    assert shown.x1 == pytest.approx(page.rect.width - 28.35, abs=1) and shown.y0 < 40
    middle = (shown.y0 + shown.y1) / 2
    assert color_at(page, shown.x1 - 10, middle) == (200, 0, 0)
    assert color_at(page, shown.x0 + 10, middle) == (255, 255, 255), "see-through on its left"


def test_the_picture_is_kept_once_and_goes_with_undo():
    doc = make(5)
    noise = pymupdf.Pixmap(pymupdf.csRGB, 100, 100, bytes(range(250)) * 120, False)
    mark = Watermark("", picture=noise.tobytes("png"))
    order = PageMarks(watermark=mark, last=4, count=5)
    order.apply(doc)
    assert len({page.get_images()[0][0] for page in doc}) == 1
    assert not order.empty and PageMarks(watermark=Watermark(" "), count=5).empty
    order.undo(doc)
    assert not has_marks(doc) and not doc[0].get_image_info()


def test_a_letterhead_fills_the_whole_page():
    doc = make(1)
    paper = logo((0, 0, 250), (595, 842))
    PageMarks(
        watermark=Watermark("", opacity=1, picture=paper, place=WHOLE_PAGE, behind=True), count=1
    ).apply(doc)
    page = doc[0]
    assert color_at(page, 2, 2) == color_at(page, 590, 838) == (0, 0, 250)
    letters = page.get_pixmap(clip=pymupdf.Rect(70, 90, 130, 104))
    assert min(letters.samples[2::3]) < 100, "the text is over it"


def test_a_colour_of_paper_goes_behind_and_on_a_scan_too():
    cream = (1.0, 0.95, 0.8)
    for doc in (make(1), scanned()):
        order = PageMarks(background=cream, count=1)
        order.apply(doc)
        assert color_at(doc[0], 300, 700)[2] == pytest.approx(204, abs=2)
        order.undo(doc)
        assert color_at(doc[0], 300, 700) == (255, 255, 255)
    order.apply(doc)
    assert color_at(doc[0], 300, 420) == (0, 0, 0), "the ink of the scan stays black"
    from app.core.page_shapes import page_shapes

    text = make(1)
    order.apply(text)
    assert page_shapes(text, 0) == [], "the paper is not one more box to move"


def test_a_watermark_behind_leaves_the_ink_as_it_was():
    doc = scanned()
    mark = Watermark("COPIA", (1, 0, 0), 1.0, diagonal=False, size=1.0, behind=True)
    PageMarks(watermark=mark, count=1).apply(doc)
    picture = doc[0].get_pixmap()
    band = {picture.pixel(x, 421) for x in range(0, 590, 3)}
    assert band == {(0, 0, 0)}, "black over the letters"
    reds = {picture.pixel(x, 445) for x in range(0, 590)}
    assert (255, 0, 0) in reds and (255, 255, 255) in reds


def test_numbers_with_figures_and_a_total_of_several_documents():
    assert filled(f"EXP-{PAGE}/26 de {TOTAL}", 12, 300, 6) == "EXP-000012/26 de 300"
    doc = make(2)
    order = numbers(2, start=41, digits=6, pages_in_all=300)
    order.apply(doc)
    assert words(doc[1])[-4:] == ["Página", "000042", "de", "300"]
    assert command_from_dict(order.to_dict()) == order


def test_round_trip_with_a_picture():
    mark = Watermark("", picture=logo(), place=TOP_LEFT, behind=True)
    order = PageMarks(watermark=mark, background=(1, 0.9, 0.8), count=1)
    assert command_from_dict(order.to_dict()) == order


def test_they_are_taken_away_after_editing_the_text():
    """«Editar texto» writes the whole page again in one piece."""
    doc = make(1)
    numbers(1, watermark=Watermark("COPIA"), background=(1, 1, 0.8)).apply(doc)
    page = doc[0]
    whole = doc.get_new_xref()
    doc.update_object(whole, "<<>>")
    doc.update_stream(whole, page.read_contents())
    doc.xref_set_key(page.xref, "Contents", f"{whole} 0 R")
    numbers(1, start=9).apply(doc)
    assert words(doc[0]) == ["cuerpo", "0", "Página", "9", "de", "9"]
    assert color_at(doc[0], 300, 500) == (255, 255, 255)


def test_a_number_over_what_is_written_is_found_out_and_gets_a_free_place(sample):
    """Audit V.18: the page numbers of the sample are at the bottom, and the new
    ones went right on top of them without a word."""
    marks = page_marks.PageMarks(
        texts=(("bottom-center", "Página {página} de {total}"),), first=0, last=38, count=39
    )
    look = page_marks.PageLook(sample("boe.pdf"), None)
    found = look.first_taken(marks)
    assert found is not None
    distance = look.free_distance(marks)
    assert distance is not None and distance != marks.distance
    assert look.first_taken(replace(marks, distance=distance)) is None
    assert look.first_taken(replace(marks, texts=())) is None
    look.close()


@pytest.mark.parametrize("rotation", [0, 90])
def test_the_box_of_a_text_is_where_it_is_drawn(tmp_path, rotation):
    path = tmp_path / "hoja.pdf"
    with pymupdf.open() as doc:
        doc.new_page().set_rotation(rotation)
        doc.save(path)
    marks = page_marks.PageMarks(
        texts=(("top-right", "Anexo {página}"),), first=0, last=0, count=1, font_size=14
    )
    with pymupdf.open(path) as doc:
        marks.apply(doc)
        page = doc.reload_page(doc[0])
        look = page.get_pixmap(colorspace=pymupdf.csGRAY)
        rows = [
            (x, y)
            for y in range(look.height)
            for x in range(look.width)
            if look.samples[y * look.stride + x] < 128
        ]
        (x0, y0, x1, y1) = page_marks.text_boxes(marks, page.rect.width, page.rect.height, 1)[0]
        assert min(x for x, _y in rows) >= x0 - 1 and max(x for x, _y in rows) <= x1 + 1
        assert min(y for _x, y in rows) >= y0 - 1 and max(y for _x, y in rows) <= y1 + 1
        doc.saveIncr()
    look = page_marks.PageLook(path, None)
    assert not look.taken(marks, 0), "its own ones are changed, not written over"
    look.close()


def test_the_preview_does_not_show_the_old_ones_too(tmp_path):
    path = tmp_path / "hoja.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        PageMarks(texts=(("top-left", "Viejo"),), count=1).apply(doc)
        doc.save(path)
    nothing = PageMarks(count=1)
    with pymupdf.open(stream=preview(path, None, 0, nothing, 200), filetype="png") as seen:
        assert min(seen[0].get_pixmap(colorspace=pymupdf.csGRAY).samples) > 240


def test_looking_does_not_keep_the_file_open(tmp_path):
    """On Windows nothing could be saved over it: what the tests there said."""
    path = tmp_path / "hoja.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Hola")
        doc.save(path)
    look = page_marks.PageLook(path, None)
    path.write_bytes(b"another file")
    marks = PageMarks(texts=(("top-left", "1"),), count=1, distance=60)
    assert look.taken(marks, 0)
    look.close()
