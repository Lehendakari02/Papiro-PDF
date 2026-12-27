"""Tests for «Editar texto» on scanned pages: the text is read in the picture,
and what is changed is written in the picture itself."""

import pymupdf
import pytest

from app.core import paragraphs, scan_read, text_edit
from app.core.commands import CommandError, command_from_dict
from app.core.paragraphs import Format, edit_paragraph, page_paragraphs
from app.core.redaction import cover_areas
from app.core.replace_text import replace_text
from app.core.scan_read import LYING, UNREAD
from app.core.search import SearchOptions

DPI = 150
FIRST = (
    "La duración del contrato será de cinco años desde la fecha de la firma y se podrá "
    "prorrogar por plazos anuales si las dos partes están conformes."
)
SECOND = "El pago se hará el primer día de cada mes en la cuenta del propietario."
THIRD = "Las reparaciones pequeñas son cosa del inquilino."


@pytest.fixture(autouse=True)
def no_fonts_of_this_computer(monkeypatch):
    monkeypatch.setattr(text_edit, "font_folders", lambda: [])
    monkeypatch.setattr(text_edit, "_installed", None)


def written() -> pymupdf.Document:
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=420)
    top = 50
    for text in (FIRST, SECOND, THIRD):
        page.insert_textbox((50, top, 370, top + 90), text, fontsize=12, fontname="helv")
        top += 90
    page.draw_line((50, 330), (370, 330), width=1)
    return doc


def scan(source=None, slant: float = 0.0, black: bool = False, strips: int = 1, turn: int = 0):
    """Its first page as a scanner gives it: a picture and nothing else."""
    source = source or written()
    page = source[0]
    wide, tall = page.rect.width, page.rect.height
    if slant:
        turned = pymupdf.open()
        there = turned.new_page(width=wide, height=tall)
        there.show_pdf_page(there.rect, source, 0, rotate=slant)
        page = there
    doc = pymupdf.open()
    out = doc.new_page(width=wide, height=tall)
    each = tall / strips
    for at in range(strips):
        piece = pymupdf.Rect(0, at * each, wide, (at + 1) * each)
        seen = page.get_pixmap(dpi=DPI, clip=piece, colorspace=pymupdf.csGRAY)
        if black:
            stride = (seen.width + 7) // 8
            bits, samples = bytearray(stride * seen.height), seen.samples
            for y in range(seen.height):
                for x in range(seen.width):
                    if samples[y * seen.stride + x] > 127:
                        bits[y * stride + x // 8] |= 128 >> (x % 8)
            xref = doc.get_new_xref()
            doc.update_object(
                xref,
                f"<</Type/XObject/Subtype/Image/Width {seen.width}/Height {seen.height}"
                "/ColorSpace/DeviceGray/BitsPerComponent 1>>",
            )
            doc.update_stream(xref, bytes(bits))
            out.insert_image(piece, xref=xref)
        else:
            out.insert_image(piece, stream=seen.tobytes("png"))
    if turn:
        out.set_rotation(turn)
    return pymupdf.open("pdf", doc.tobytes(garbage=3))


def found(doc, start: str):
    those, _why = page_paragraphs(doc, 0, recognise=True)
    return next(one for one in those if one.text.startswith(start))


def change(doc, start: str, old: str, new: str, **more):
    one = found(doc, start)
    assert old in one.text
    order = edit_paragraph(one, one.text.replace(old, new, 1), **more).prepared(doc)
    order.apply(doc)
    return order


def picture(doc, dpi: int = DPI):
    return doc[0].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, annots=False)


def dark(doc, box) -> int:
    """How many dark dots there are in a place of the page."""
    seen = doc[0].get_pixmap(dpi=DPI, clip=box, colorspace=pymupdf.csGRAY)
    return sum(1 for value in seen.samples if value < 128)


def rows_alike(one, other, top: float, bottom: float) -> bool:
    """The same picture between two heights (JPEG moves the shades a bit)."""
    a = one.samples[int(top * DPI / 72) * one.stride : int(bottom * DPI / 72) * one.stride]
    b = other.samples[int(top * DPI / 72) * other.stride : int(bottom * DPI / 72) * other.stride]
    return max(abs(x - y) for x, y in zip(a, b, strict=True)) < 40


def test_a_scan_is_read_only_when_it_is_asked():
    doc = scan()
    assert page_paragraphs(doc, 0) == ([], UNREAD)
    those, why = page_paragraphs(doc, 0, recognise=True)
    assert why == "" and [one.text for one in those] == [FIRST, SECOND, THIRD]
    assert all(one.scan for one in those)
    # And now it is known.
    assert [one.text for one in page_paragraphs(doc, 0)[0]] == [FIRST, SECOND, THIRD]


def test_a_page_without_text_and_one_on_its_side():
    empty = pymupdf.open()
    empty.new_page(width=300, height=300).draw_circle((150, 150), 60)
    assert page_paragraphs(scan(empty), 0, recognise=True)[1] == text_edit.SCANNED
    lying = scan(turn=90)
    assert page_paragraphs(lying, 0, recognise=True) == ([], LYING)


def test_a_word_is_changed_in_the_picture_and_nothing_else():
    doc = scan()
    before = picture(doc)
    order = change(doc, "La duración", "cinco", "quince")
    after = picture(doc)
    assert rows_alike(before, after, 0, 48) and rows_alike(before, after, 135, 420)
    assert not rows_alike(before, after, 50, 90)
    assert len(doc[0].get_images()) == 1 and not doc[0].get_fonts()[1:]
    assert "quince años" in doc[0].get_text() and "cinco" not in doc[0].get_text()
    # What is in the picture is what it says.
    fresh = pymupdf.open()
    fresh.new_page(width=420, height=420).insert_image((0, 0, 420, 420), pixmap=picture(doc, 200))
    assert found(fresh, "La duración").text == FIRST.replace("cinco", "quince")
    order.undo(doc)
    assert rows_alike(before, picture(doc), 0, 420)
    order.apply(doc)
    assert rows_alike(after, picture(doc), 0, 420)


def test_more_lines_push_down_and_it_can_be_taken_away():
    doc = scan()
    before = dark(doc, (50, 140, 370, 175))
    line = dark(doc, (40, 325, 380, 335))
    assert before and line
    order = change(doc, "La duración", "conformes.", "conformes. " + "Y si no, se acaba. " * 7)
    second = found(doc, "El pago")
    assert second.box[1] > 150
    assert abs(dark(doc, second.box) - before) < before * 0.15
    order.undo(doc)
    one = found(doc, "La duración")
    edit_paragraph(one, "").prepared(doc).apply(doc)
    assert found(doc, "El pago").box[1] == pytest.approx(144, abs=1), "as in any other page"
    assert dark(doc, (50, 40, 370, 100)) == 0
    assert "duración" not in doc[0].get_text()


def test_moved_with_its_letters():
    doc = scan()
    one = found(doc, "Las reparaciones")
    ink = dark(doc, one.box)
    edit_paragraph(one, one.text, dx=20, dy=60).prepared(doc).apply(doc)
    again = found(doc, "Las reparaciones")
    assert again.box[0] - one.box[0] == pytest.approx(20, abs=1.5)
    assert again.box[1] - one.box[1] == pytest.approx(60, abs=1.5)
    assert abs(dark(doc, again.box) - ink) < ink * 0.1
    assert dark(doc, one.box) < ink * 0.05


def test_bold_and_another_colour():
    doc = scan()
    one = found(doc, "Las reparaciones")
    ink = dark(doc, one.box)
    at = one.text.index("pequeñas")
    piece = Format(at, at + len("pequeñas"), bold=True, color=(0.8, 0.0, 0.0))
    edit_paragraph(one, one.text, formats=(piece,)).prepared(doc).apply(doc)
    seen = doc[0].get_pixmap(dpi=DPI, clip=one.box, colorspace=pymupdf.csRGB)
    red = sum(
        1 for at in range(0, len(seen.samples), 3) if seen.samples[at] > seen.samples[at + 1] + 80
    )
    assert red > ink * 0.1


def test_black_and_white_stays_so():
    doc = scan(black=True)
    change(doc, "El pago", "primer", "segundo")
    xref = doc[0].get_images()[0][0]
    assert doc.xref_get_key(xref, "BitsPerComponent")[1] == "1"
    assert "segundo día" in doc[0].get_text()


@pytest.mark.parametrize("more", [{"strips": 4}, {"slant": 1.5}])
def test_in_strips_and_slanted(more):
    doc = scan(**more)
    change(doc, "El pago", "primer", "segundo")
    assert found(doc, "El pago").text == SECOND.replace("primer", "segundo")
    assert len(doc[0].get_images()) == 1


def test_changed_again_once_saved_and_the_old_text_is_gone():
    doc = scan()
    old = doc[0].get_images()[0][0]
    raw = doc.xref_stream_raw(old)
    change(doc, "El pago", "propietario", "casero")
    doc = pymupdf.open("pdf", doc.tobytes(garbage=3))
    streams = [
        doc.xref_stream_raw(xref)
        for xref in range(1, doc.xref_length())
        if doc.xref_is_stream(xref)
    ]
    assert raw not in streams
    assert not any(b"propietario" in (doc.xref_stream(at) or b"") for at in range(1, 5))
    assert page_paragraphs(doc, 0)[1] == "", "it is known how its words are"
    change(doc, "El pago", "casero", "señor Ruiz")
    assert "señor Ruiz." in doc[0].get_text() and "casero" not in doc[0].get_text()


def test_a_text_that_is_not_what_the_picture_says_is_read_again(sample):
    with pymupdf.open(sample("ocr-malo.pdf")) as doc:
        assert "Articu1o" in doc[0].get_text()
        assert page_paragraphs(doc, 0) == ([], UNREAD)
        assert found(doc, "Artículo 1.").scan


def test_the_order_survives_a_blackout():
    doc = scan()
    one = found(doc, "El pago")
    order = edit_paragraph(one, SECOND.replace("primer", "último")).prepared(doc)
    again = command_from_dict(order.to_dict())
    assert again.scan == order.scan
    other = scan()
    again.apply(other)
    assert "último día" in other[0].get_text()


def test_a_mark_goes_with_what_moves():
    doc = scan()
    one = found(doc, "El pago")
    doc[0].add_rect_annot(one.box).update()
    change(doc, "La duración", "conformes.", "conformes. " + "Y si no, se acaba. " * 7)
    page = doc[0]
    note = next(page.annots())
    assert note.rect.y0 == pytest.approx(found(doc, "El pago").box[1], abs=2.5)


def test_what_is_covered_for_good_is_forgotten_too():
    doc = scan()
    change(doc, "El pago", "propietario", "casero")
    page = doc[0].xref
    assert doc.xref_get_key(page, scan_read.RECORD_KEY)[0] == "string"
    cover_areas([(0, found(doc, "El pago").box)]).prepared(doc).apply(doc)
    assert doc.xref_get_key(page, scan_read.RECORD_KEY)[0] == "null"
    assert "casero" not in doc[0].get_text()


def test_find_and_replace_in_the_picture():
    doc = scan()
    change(doc, "Las reparaciones", "pequeñas", "menores")  # (now it has its words)
    order, pages = replace_text("del", "de aquel", SearchOptions()).carry_out(doc)
    assert pages == [0] and order.done == 3 and not order.missed
    said = " ".join(doc[0].get_text().split())
    assert "La duración de aquel contrato" in said and "cuenta de aquel propietario" in said
    order.undo(doc)
    assert "de aquel" not in doc[0].get_text()


def test_the_row_of_a_table_grows():
    source = pymupdf.open()
    page = source.new_page(width=420, height=300)
    for y in (60, 90, 120, 150):
        page.draw_line((50, y), (370, y), width=1)
    for x in (50, 170, 370):
        page.draw_line((x, 60), (x, 150), width=1)
    for at, (one, two) in enumerate([("Renta", "Cada mes"), ("Fianza", "Un mes"), ("Luz", "Sí")]):
        page.insert_text((58, 80 + 30 * at), one, fontsize=12)
        page.insert_text((178, 80 + 30 * at), two, fontsize=12)
    page.insert_text((50, 200), "Firmado en Bilbao por las dos partes.", fontsize=12)
    doc = scan(source)
    change(doc, "Cada mes", "Cada mes", "Cada mes, los cinco primeros días, en la cuenta dicha")
    down = found(doc, "Fianza").box[1] - 100
    assert down > 8
    # No bit of the old line is left, and the upright ones go on without a gap.
    for x in (50, 170, 370):
        strip = doc[0].get_pixmap(
            dpi=DPI, clip=(x - 1.5, 62, x + 1.5, 148 + down), colorspace=pymupdf.csGRAY
        )
        wide = strip.width
        assert all(
            min(strip.samples[at * strip.stride : at * strip.stride + wide]) < 140
            for at in range(strip.height)
        )
    beside = doc[0].get_pixmap(dpi=DPI, clip=(173, 88, 176, 92), colorspace=pymupdf.csGRAY)
    assert min(beside.samples) > 180


def test_no_room_leaves_it_as_it_was():
    doc = scan()
    before = picture(doc)
    one = found(doc, "La duración")
    with pytest.raises(CommandError, match=paragraphs.NO_ROOM):
        edit_paragraph(one, "palabra " * 400).prepared(doc).apply(doc)
    assert picture(doc).samples == before.samples
