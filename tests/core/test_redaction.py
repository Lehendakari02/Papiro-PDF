"""Tests for covering data for real: it cannot be copied or found afterwards."""

import json

import pymupdf
import pytest

from app.core.commands import CommandError, command_from_dict
from app.core.redaction import CoverData, cover_areas, cover_text

DNI = "12345678Z"


@pytest.fixture
def doc():
    document = pymupdf.open()
    for number in range(3):
        page = document.new_page(width=400, height=500)
        page.insert_text((50, 100), f"Página {number + 1}. DNI: {DNI}. Fin.")
        page.insert_text((50, 300), "Texto que se queda.")
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 100, 100), False)
    picture.clear_with(40)
    document[1].insert_image(pymupdf.Rect(50, 350, 150, 450), pixmap=picture)
    first = document[0]
    dni = first.search_for(DNI)[0]
    first.add_text_annot(dni.tl, f"Mi DNI es {DNI}")  # a note on it
    first.insert_link({"kind": pymupdf.LINK_URI, "from": dni, "uri": "https://x.es"})
    del first  # pages held here would be stale after the changes
    document.set_toc([[1, "Dos", 2]])
    yield document
    document.close()


def text_of(document) -> str:
    return "".join(page.get_text() for page in document)


def box_of(page, text) -> tuple[float, ...]:
    """Where a text is, as seen on the page (turned if the page is)."""
    rect = (page.search_for(text)[0] * page.rotation_matrix).normalize()
    return (rect.x0, rect.y0, rect.x1, rect.y1)


def test_covered_text_is_gone_and_the_rest_stays(doc):
    order = cover_areas([(0, box_of(doc[0], DNI))]).prepared(doc)
    assert order.apply(doc) == [0]
    first = doc[0].get_text()
    assert DNI not in first
    assert "Fin." in first and "Texto que se queda." in first
    assert DNI in doc[1].get_text(), "other pages are not touched"


def test_a_black_box_is_left_where_it_was(doc):
    box = box_of(doc[0], DNI)
    cover_areas([(0, box)]).prepared(doc).apply(doc)
    middle = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    assert doc[0].get_pixmap().pixel(*map(int, middle)) == (0, 0, 0)
    assert not list(doc[0].annots(types=[pymupdf.PDF_ANNOT_REDACT]))


def test_notes_and_links_over_it_go_too(doc):
    cover_areas([(0, box_of(doc[0], DNI))]).prepared(doc).apply(doc)
    assert not list(doc[0].annots())
    assert doc[0].get_links() == []


def test_the_part_of_a_picture_under_it_is_painted_over(doc):
    cover_areas([(1, (50, 350, 100, 450))]).prepared(doc).apply(doc)
    xref = doc[1].get_images()[0][0]
    picture = pymupdf.Pixmap(doc, xref)
    left, right = picture.pixel(5, 50), picture.pixel(95, 50)
    assert left != right, "half of the picture is changed"


def test_every_place_of_a_text(doc):
    order = cover_text(DNI).prepared(doc)
    assert order.pages() == [0, 1, 2]
    order.apply(doc)
    assert DNI not in text_of(doc)
    assert text_of(doc).count("Texto que se queda.") == 3


def test_a_text_that_is_not_there(doc):
    with pytest.raises(CommandError):
        cover_text("no está").prepared(doc)


def test_undoing_brings_everything_back(doc):
    before = text_of(doc)
    order = cover_text(DNI).prepared(doc)
    order.apply(doc)
    assert order.undo(doc) == [0, 1, 2]
    assert text_of(doc) == before
    assert [annot.info["content"] for annot in doc[0].annots()] == [f"Mi DNI es {DNI}"]
    assert [link["uri"] for link in doc[0].get_links()] == ["https://x.es"]
    assert doc.get_toc() == [[1, "Dos", 2]]


def test_a_document_of_one_page_can_be_covered_and_undone(tmp_path):
    single = pymupdf.open()
    single.new_page().insert_text((50, 100), DNI)
    order = cover_text(DNI).prepared(single)
    order.apply(single)
    order.undo(single)
    assert single.page_count == 1 and DNI in single[0].get_text()


def test_a_field_over_it_leaves_the_form(doc):
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    widget.field_name = "dni"
    widget.field_value = DNI
    widget.rect = pymupdf.Rect(50, 200, 200, 220)
    doc[2].add_widget(widget)
    order = cover_areas([(2, (40, 190, 210, 230))]).prepared(doc)
    order.apply(doc)
    assert not list(doc[2].widgets())
    assert doc.xref_get_key(doc.pdf_catalog(), "AcroForm/Fields") == ("array", "[]")
    order.undo(doc)
    assert [(w.field_name, w.field_value) for w in doc[2].widgets()] == [("dni", DNI)]


def test_after_saving_nothing_can_be_found(doc, tmp_path):
    cover_text(DNI).prepared(doc).apply(doc)
    target = tmp_path / "tapado.pdf"
    doc.save(target, garbage=4, deflate=True)
    assert DNI.encode() not in target.read_bytes()
    with pymupdf.open(target) as saved:
        assert DNI not in text_of(saved)


def test_on_a_turned_page_the_box_seen_is_covered(doc):
    doc[0].set_rotation(90)
    box = box_of(doc[0], DNI)  # as seen, turned
    cover_areas([(0, box)]).prepared(doc).apply(doc)
    assert DNI not in doc[0].get_text()
    assert "Texto que se queda." in doc[0].get_text()


def test_it_goes_through_the_journal(doc):
    order = cover_text(DNI).prepared(doc)
    read = command_from_dict(json.loads(json.dumps(order.to_dict())))
    assert isinstance(read, CoverData)
    assert read.areas == order.areas and read.copy.kept == order.copy.kept
    read.apply(doc)
    read.undo(doc)
    assert DNI in doc[2].get_text()


def test_boxes_too_thin_cover_nothing(doc):
    with pytest.raises(CommandError):
        cover_areas([(0, (50, 50, 50.5, 90))]).prepared(doc)


def test_a_signed_document_is_written_whole_after_covering(sample, tmp_path):
    from app.core.saving import keeps_signatures, write_copy

    signed = pymupdf.open(sample("firmado.pdf"))
    assert keeps_signatures(signed)
    words = signed[0].get_text().split()
    word = max(words, key=len)
    order = cover_text(word).prepared(signed)
    order.apply(signed)
    assert not keeps_signatures(signed), "the first version would still have it"
    written = write_copy(signed, tmp_path / "tapado.pdf")
    with pymupdf.open(written) as saved:
        assert word not in saved[0].get_text()
    assert word.encode("latin-1", "ignore") not in written.read_bytes()
    signed.close()


def test_every_place_is_found_as_the_search_finds_it():
    """Typed in capitals or without accents, the name is covered everywhere:
    in capitals, in small letters and split between two lines (review of
    phases 5 and 6, A1)."""
    document = pymupdf.open()
    page = document.new_page(width=300, height=300)
    page.insert_text((20, 40), "Firmado: JOSÉ GARCÍA LÓPEZ.", fontname="tiro", fontsize=11)
    page.insert_text((20, 60), "Pagado por José García ayer.", fontname="tiro", fontsize=11)
    page.insert_text((20, 80), "Cuenta a nombre de José", fontname="tiro", fontsize=11)
    page.insert_text((20, 95), "García, sin más.", fontname="tiro", fontsize=11)
    page.set_rotation(90)
    del page
    for typed in ("JOSÉ GARCÍA", "jose garcia"):
        copy = pymupdf.open("pdf", document.tobytes())
        cover_text(typed).prepared(copy).apply(copy)
        left = copy[0].get_text()
        assert "José" not in left and "JOSÉ" not in left, typed
        assert "García" not in left and "GARCÍA" not in left, typed
        assert "LÓPEZ" in left and "ayer." in left and "sin más." in left


def test_the_letter_n_with_tilde_is_still_its_own_letter():
    document = pymupdf.open()
    document.new_page().insert_text((50, 50), "Ibáñez y Ibanez", fontname="tiro")
    cover_text("Ibáñez").prepared(document).apply(document)
    assert "Ibanez" in document[0].get_text()


def _places(page) -> list[tuple[str, float]]:
    return [
        (char["c"], round(char["origin"][0], 1))
        for block in page.get_text("rawdict")["blocks"]
        for line in block["lines"]
        for span in line["spans"]
        for char in span["chars"]
        if char["c"].strip()
    ]


@pytest.mark.parametrize(
    "text",
    [
        "[(con DNI 12345678Z, vive en Bilbao)]TJ",
        "[(con )-30(DNI 123)40(456)10(78Z, )-20(vive)] TJ",
        "[(con DNI 1)20<32333435>-5(678Z, vive)]TJ % [(not)]TJ",
        "(con DNI 12345678Z, vive)Tj",
        "2 Tc 3 Tw [(con DNI 12345678Z, vive)]TJ",
    ],
)
@pytest.mark.parametrize("inside", [False, True])
def test_what_is_left_does_not_move(text, inside):
    """After covering a word in the middle of a line, the rest of the line
    stays where it was (the engine moved it one letter to the left)."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 100), "x", fontsize=11)
    doc.update_stream(page.get_contents()[0], f"BT /helv 11 Tf 60 742 Td {text} ET".encode())
    if inside:  # the text in an object the page draws
        whole = pymupdf.open()
        whole.new_page().show_pdf_page(page.rect, doc, 0)
        doc = whole
    before = _places(doc[0])
    first = "".join(letter for letter, _x in before).index("12345678Z")
    (x0, x1) = before[first][1], before[first + 9][1]
    cover_areas([(0, (x0, 85, x1, 103))]).prepared(doc).apply(doc)
    assert _places(doc[0]) == before[:first] + before[first + 9 :]


def _two_lines(rotation: int = 0):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((100, 100), "Nombre: Ana Ruiz", fontsize=12)
    page.insert_text((100, 115), "Importe: 300 euros", fontsize=12)
    page.set_rotation(rotation)
    return doc, page


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_the_line_below_is_not_emptied_by_a_box_that_brushes_it(rotation):
    """It went without a sign: the letters disappeared, but not under black."""
    doc, page = _two_lines(rotation)
    box = (pymupdf.Rect(90, 88, 260, 107.5) * page.rotation_matrix).normalize()
    cover_areas([(0, tuple(box))]).prepared(doc).apply(doc)
    assert doc[0].get_text().split() == ["Importe:", "300", "euros"]
    # The box ends where the line begins, and black is black over the first.
    pixmap = doc[0].get_pixmap()
    seen = pymupdf.Point(120, 96) * doc[0].rotation_matrix
    assert pixmap.pixel(int(seen.x), int(seen.y)) == (0, 0, 0)
    below = pymupdf.Point(250, 107.4) * doc[0].rotation_matrix
    assert pixmap.pixel(int(below.x), int(below.y)) == (255, 255, 255)


def test_a_box_over_half_a_line_covers_all_of_what_it_takes_out():
    doc, page = _two_lines()
    (letter,) = [
        char["bbox"]
        for block in page.get_text("rawdict")["blocks"]
        for line in block["lines"]
        for span in line["spans"]
        for char in span["chars"]
        if char["c"] == "z"
    ]
    half = (letter[0] + letter[2]) / 2
    cover_areas([(0, (140, 85, half, 97))]).prepared(doc).apply(doc)
    assert "Ruiz" not in doc[0].get_text() and "Importe: 300 euros" in doc[0].get_text()
    # The whole «z», down to the line it rests on.
    ink = doc[0].get_pixmap(clip=(letter[0] + 0.5, 94, letter[2] - 0.5, 99), dpi=144)
    assert set(ink.samples) == {0}


def test_no_letter_is_left_under_the_black(sample):
    """What matters most, tried with many boxes of any size and place."""
    import random

    chance = random.Random(7)
    for name, number in (("boe.pdf", 2), ("texto-dificil.pdf", 0), ("ocr-malo.pdf", 0)):
        data = sample(name).read_bytes()
        for turn in (0, 90):
            for _try in range(12):
                doc = pymupdf.open("pdf", data)
                page = doc[number]
                page.set_rotation((page.rotation + turn) % 360)
                x, y = chance.uniform(20, 400), chance.uniform(20, 500)
                box = (x, y, x + chance.uniform(3, 200), y + chance.uniform(3, 90))
                cover_areas([(number, box)]).prepared(doc).apply(doc)
                page = doc[number]
                turned = (pymupdf.Rect(box) * page.derotation_matrix).normalize()
                black = [
                    drawing["rect"] & turned
                    for drawing in page.get_drawings()
                    if drawing["fill"] == (0.0, 0.0, 0.0) and drawing["rect"].intersects(turned)
                ]
                for block in page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
                    for line in block["lines"]:
                        for span in line["spans"]:
                            for char in span["chars"]:
                                if not char["c"].strip():
                                    continue
                                shape = pymupdf.Rect(char["bbox"])
                                middle = (shape.tl + shape.br) / 2
                                assert not any(middle in rect for rect in black), (name, box, char)


@pytest.mark.parametrize("inside", [False, True])
@pytest.mark.parametrize("turn", [0, 90])
@pytest.mark.parametrize(
    "text", ["(Hijos: 3 \\(tres\\) en casa)Tj", "[(Hijos: )-20(3 \\050tres\\051 en casa)]TJ"]
)
def test_one_letter_alone_does_not_move_the_rest(text, turn, inside):
    """The engine forgot its width: the rest of the line went to its place,
    under the black."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 100), "x", fontsize=11)
    doc.update_stream(page.get_contents()[0], f"BT /helv 11 Tf 60 742 Td {text} ET".encode())
    if inside:
        whole = pymupdf.open()
        whole.new_page().show_pdf_page(page.rect, doc, 0)
        doc = whole
    doc[0].set_rotation(turn)
    before = _places(doc[0])
    three = [letter for letter, _x in before].index("3")
    x = before[three][1]
    box = (pymupdf.Rect(x + 1, 85, x + 4, 103) * doc[0].rotation_matrix).normalize()
    cover_areas([(0, tuple(box))]).prepared(doc).apply(doc)
    assert _places(doc[0]) == before[:three] + before[three + 1 :]


def test_letters_apart_reads_every_way_of_writing_a_string():
    from app.core.pdf_content import letters_apart

    said = rb"q /A 9 Tf (a\)\101\n) Tj /B 9 Tf <0041 0042>Tj Q (cd)Tj"
    apart = letters_apart(said, {b"A": 1, b"B": 2})
    assert apart == (b"q /A 9 Tf <61>Tj <29>Tj <41>Tj <0a>Tj  /B 9 Tf <0041>Tj <0042>Tj  Q (cd)Tj")
    # Only along some heights.
    lines = b"BT /A 9 Tf 1 0 0 1 9 700 Tm (ab)Tj 0 -20 Td (cd)Tj ET"
    assert letters_apart(lines, {b"A": 1}, [(675, 685)]).count(b"Tj") == 3
