"""What the PDF files made with Word have that others do not, and that broke
«Editar texto», «Corregir texto» and «Tapar datos» (seen in a real one)."""

import struct

import pymupdf
import pytest

from app.core import text_edit
from app.core.paragraphs import edit_paragraph, page_paragraphs
from app.core.redaction import cover_text
from app.core.text_edit import change_text

ONE, TWO, THREE = "Renglon primero", "Renglon segundo", "Renglon tercero"


@pytest.fixture(autouse=True)
def no_fonts_of_this_computer(monkeypatch):
    monkeypatch.setattr(text_edit, "font_folders", lambda: [])
    monkeypatch.setattr(text_edit, "_installed", None)


@pytest.fixture(scope="module")
def tall_font() -> bytes:
    """A font that says its letters are three times taller than they are, as
    Cambria does (it also holds mathematical signs)."""
    data = bytearray(pymupdf.Font("cjk").buffer)
    per_em = None
    for want in (b"head", b"hhea"):
        for at in range(12, 12 + 16 * struct.unpack(">H", data[4:6])[0], 16):
            if data[at : at + 4] == want:
                start = struct.unpack(">I", data[at + 8 : at + 12])[0]
                if want == b"head":
                    per_em = struct.unpack(">H", data[start + 18 : start + 20])[0]
                else:
                    heights = struct.pack(">hh", int(3.1 * per_em), int(-2.4 * per_em))
                    data[start + 4 : start + 8] = heights
    return bytes(data)


@pytest.fixture
def tall(tall_font):
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_font(fontname="tall", fontbuffer=tall_font)
    for y, text, size in ((100, ONE, 11), (120, TWO, 14), (140, THREE, 11)):
        page.insert_text((50, y), text, fontname="tall", fontsize=size)
    return doc


def by_hand(content: str, accent: bool = False):
    """A page with this content, in Helvetica. With ``accent``, the code
    0xB4 is an accent that takes no room, as Word writes some."""
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_font("helv")
    font = next(xref for xref, *_rest in page.get_fonts())
    if accent:
        base = pymupdf.Font("helv")
        widths = [round(base.glyph_advance(code) * 1000) for code in range(32, 256)]
        widths[0xB4 - 32] = 0
        doc.xref_set_key(font, "FirstChar", "32")
        doc.xref_set_key(font, "LastChar", "255")
        doc.xref_set_key(font, "Widths", "[" + " ".join(map(str, widths)) + "]")
        words = doc.get_new_xref()
        doc.update_object(words, "<<>>")
        doc.update_stream(
            words,
            b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            b"1 begincodespacerange <00> <FF> endcodespacerange\n"
            b"1 beginbfchar <B4> <0301> endbfchar\nendcmap end end",
        )
        doc.xref_set_key(font, "ToUnicode", f"{words} 0 R")
    stream = doc.get_new_xref()
    doc.update_object(stream, "<<>>")
    doc.update_stream(stream, content.encode("latin-1"))
    doc.xref_set_key(page.xref, "Contents", f"{stream} 0 R")
    return doc


def texts(doc) -> list[str]:
    return [one.text for one in page_paragraphs(doc, 0)[0]]


def change(doc, start: str, text: str, **more) -> None:
    paragraph = next(one for one in page_paragraphs(doc, 0)[0] if one.text.startswith(start))
    edit_paragraph(paragraph, text, **more).prepared(doc).apply(doc)


def places(doc) -> dict[str, tuple[int, int]]:
    return {
        word[4]: (round(word[0]), round((word[1] + word[3]) / 2))
        for word in doc[0].get_text("words")
    }


def test_the_font_of_the_test_is_as_tall_as_it_says(tall):
    spans = tall[0].get_text("dict")["blocks"][0]["lines"][0]["spans"]
    assert spans[0]["ascender"] > 3


def test_a_line_goes_and_the_ones_beside_it_stay(tall):
    change(tall, TWO, "")
    assert " ".join(tall[0].get_text().split()) == f"{ONE} {THREE}"


def test_a_word_is_corrected_among_lines_of_a_tall_font(tall):
    box = next(tuple(word[:4]) for word in tall[0].get_text("words") if word[4] == "segundo")
    middle = (box[1] + box[3]) / 2
    row = (box[0], middle - 2, box[2], middle + 2)
    change_text(0, [row], "segundo", "dos").prepared(tall).apply(tall)
    assert " ".join(tall[0].get_text().split()) == f"{ONE} Renglon dos {THREE}"


def test_covering_a_word_does_not_take_the_lines_beside_it(tall):
    height = 11 * 1.6
    order = cover_text("segundo").prepared(tall)
    page, box = order.areas[0]
    middle = 120 - 4
    order = type(order)(areas=((page, (box[0], middle - height / 2, box[2], middle + height / 2)),))
    order.prepared(tall).apply(tall)
    assert " ".join(tall[0].get_text().split()) == f"{ONE} Renglon {THREE}"


def test_the_widths_of_a_font_whose_list_is_apart(tall):
    font = next(xref for xref, *_rest in tall[0].get_fonts())
    apart = tall.get_new_xref()
    tall.update_object(apart, tall.xref_get_key(font, "DescendantFonts")[1])
    tall.xref_set_key(font, "DescendantFonts", f"{apart} 0 R")
    change(tall, TWO, "Renglon segundo Renglon")
    row = [word[0] for word in tall[0].get_text("words") if 105 < (word[1] + word[3]) / 2 < 130]
    size = pymupdf.Font("cjk").text_length
    assert row[1] - row[0] == pytest.approx(size("Renglon ", 14), abs=1.5)
    assert row[2] - row[1] == pytest.approx(size("segundo ", 14), abs=1.5)


def test_text_that_goes_on_without_a_new_place_moves_with_its_line():
    doc = by_hand(
        "BT /helv 11 Tf 50 200 Td (Uno que se borra) Tj 0 -26 Td (   ) Tj (Dos) Tj ( va) Tj "
        "/helv 11 Tf ( junto) Tj 0 -26 Td [(Tr) 10 (es)] TJ ET"
    )
    before = places(doc)
    change(doc, "Uno", "Uno que crece mucho y baja a los otros. " * 5)
    after = places(doc)
    downs = {after[word][1] - before[word][1] for word in ("Dos", "va", "junto", "Tres")}
    assert len(downs) == 1 and downs.pop() > 5
    assert all(before[word][0] == after[word][0] for word in ("Dos", "va", "junto", "Tres"))


def test_a_mark_over_some_words_does_not_cut_the_line():
    doc = by_hand("BT /helv 11 Tf 50 200 Td (Unas palabras con otras subrayadas en medio) Tj ET")
    whole = texts(doc)
    doc[0].add_highlight_annot(doc[0].search_for("con otras"))
    doc[0].add_freetext_annot((50, 20, 200, 60), "Una nota encima")
    assert len(whole) == 1
    assert texts(doc) == whole


def test_accents_drawn_apart_are_part_of_their_letter():
    doc = by_hand("BT /helv 11 Tf 50 200 Td (La relacio\xb4n y la accio\xb4n) Tj ET", accent=True)
    assert texts(doc) == ["La relación y la acción"]
    change(doc, "La", "Una nueva relación y la acción")
    assert texts(doc) == ["Una nueva relación y la acción"]
    marks = [
        char
        for span in doc[0].get_texttrace()
        for char in span["chars"]
        if char[0] in (0x301, 0xF3)
    ]
    assert len(marks) == 2  # none is left behind where it was


def test_a_narrow_f_the_document_does_not_name():
    doc = by_hand("BT /helv 11 Tf 50 200 Td (Hasta el \xb4in) Tj ET", accent=True)
    font = next(xref for xref, *_rest in doc[0].get_fonts())
    words = int(doc.xref_get_key(font, "ToUnicode")[1].split()[0])
    doc.update_stream(words, doc.xref_stream(words).replace(b"<0301>", b"<FFFD>"))
    doc.xref_set_key(font, "Widths", "null")
    assert texts(doc) == ["Hasta el fin"]
