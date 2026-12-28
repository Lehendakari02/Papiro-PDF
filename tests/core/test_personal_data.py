"""«Buscar y tapar datos» (task V.6): what is found, what is sure and what not."""

import pymupdf
import pytest

from app.core import personal_data
from app.core.personal_data import (
    ACCOUNT,
    CARD,
    COMPANY,
    EMAIL,
    ID,
    NO_LETTER,
    NOT_CHECKED,
    PHONE,
    SOCIAL,
    TEXT,
    TWO_LINES,
    find_data,
    find_in_text,
)
from app.core.redaction import cover_areas


def found(text: str) -> list[tuple[str, str, str]]:
    return [(one.kind, text[one.start : one.end], one.doubt) for one in find_in_text(text)]


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        ("12345678Z", ID, "12345678Z"),
        ("12345678-z", ID, "12345678Z"),
        ("12.345.678-Z", ID, "12345678Z"),
        ("12345678 Z", ID, "12345678Z"),
        ("12.345.678 - Z", ID, "12345678Z"),
        ("1.234.567-L", ID, "01234567L"),  # an old one, of seven digits
        ("X1234567L", ID, "X1234567L"),
        ("X-1234567-L", ID, "X1234567L"),
        ("Y0000000Z", ID, "Y0000000Z"),
        ("A58818501", COMPANY, "A58818501"),
        ("A-58.818.501", COMPANY, "A58818501"),
        ("Q2826000H", COMPANY, "Q2826000H"),
        ("ES91 2100 0418 4502 0005 1332", ACCOUNT, "ES9121000418450200051332"),
        ("ES9121000418450200051332", ACCOUNT, "ES9121000418450200051332"),
        ("ES91-2100-0418-4502-0005-1332", ACCOUNT, "ES9121000418450200051332"),
        ("GB82 WEST 1234 5698 7654 32", ACCOUNT, "GB82WEST12345698765432"),
        ("FR14 2004 1010 0505 0001 3M02 606", ACCOUNT, "FR1420041010050500013M02606"),
        ("2100 0418 45 0200051332", ACCOUNT, "21000418450200051332"),
        ("4111 1111 1111 1111", CARD, "4111111111111111"),
        ("5500005555555559", CARD, "5500005555555559"),
        ("3782 822463 10005", CARD, "378282246310005"),
        ("28/12345678/40", SOCIAL, "281234567840"),
        ("281234567840", SOCIAL, "281234567840"),
        ("612345678", PHONE, "612345678"),
        ("612 34 56 78", PHONE, "612345678"),
        ("612.345.678", PHONE, "612345678"),
        ("+34 612 345 678", PHONE, "612345678"),
        ("(+34) 612 345 678", PHONE, "612345678"),
        ("0034943123456", PHONE, "943123456"),
        ("91 123 45 67", PHONE, "911234567"),
        ("(91) 123 45 67", PHONE, "911234567"),
        ("900 123 456", PHONE, "900123456"),
        ("+44 20 7946 0958", PHONE, "+442079460958"),
        ("+1 (212) 555-1234", PHONE, "+12125551234"),
        ("Ana.Perez-Gil@mi-empresa.com", EMAIL, "ana.perez-gil@mi-empresa.com"),
        ("ñandú@correo.co.uk", EMAIL, "ñandú@correo.co.uk"),
    ],
)
def test_the_ways_people_write_it(text, kind, value):
    for around in ("{}", "Es {}, como consta.", "Dato: {}.", "({})", "a {} b"):
        written = around.format(text)
        [one] = find_in_text(written)
        assert (one.kind, one.value, one.doubt) == (kind, value, ""), written
        assert written[one.start : one.end] == text


@pytest.mark.parametrize(
    "text",
    [
        "BOE-A-1978-31229",
        "Expediente 2024/612345678",
        "Importe: 612.345.678 € y 912.345.678 euros",
        "12345678 y otros",
        "Real Decreto 1234/2024, de 12 de mayo",
        "artículos 28.1.2 y 149.1.18",
        "del 01/02/2024 al 31.12.2024",
        "1234567890123456789012345",
        "ref. 00012345678Z99",
        "@papiro y arroba@ sola",
        "ISBN 978-84-376-0494-7",
        "total 4.500.200 y 3.800.410",
    ],
)
def test_other_numbers_are_left_alone(text):
    assert find_in_text(text) == []


@pytest.mark.parametrize(
    ("text", "kind", "piece", "doubt"),
    [
        ("DNI 12345678A", ID, "12345678A", NOT_CHECKED),
        ("DNI: 12345678, de Bilbao", ID, "12345678", NO_LETTER),
        ("D.N.I. nº 12.345.678, de Bilbao", ID, "12.345.678", NO_LETTER),
        ("ES91 2100 0418 4502 0005 1333", ACCOUNT, "ES91 2100 0418 4502 0005 1333", NOT_CHECKED),
        ("4111 1111 1111 1112", CARD, "4111 1111 1111 1112", NOT_CHECKED),
        ("28/12345678/41", SOCIAL, "28/12345678/41", NOT_CHECKED),
        ("B12345678", COMPANY, "B12345678", NOT_CHECKED),
        ("Llame al 612 345\n678", PHONE, "612 345\n678", TWO_LINES),
    ],
)
def test_what_does_not_pass_the_check_is_said(text, kind, piece, doubt):
    assert found(text) == [(kind, piece, doubt)]


def test_cut_at_the_end_of_a_line():
    text = "Cuenta ES91 2100 0418\n4502 0005 1332 y correo ana@\nempresa.com. Fin"
    assert [(kind, doubt) for kind, _piece, doubt in found(text)] == [(ACCOUNT, ""), (EMAIL, "")]


def test_an_address_at_the_end_of_a_sentence_does_not_take_the_next_line():
    assert found("Escriba a ana@empresa.com.\nEs gratis") == [(EMAIL, "ana@empresa.com", "")]


def test_the_check_of_every_letter():
    for number in range(23):
        good = personal_data.dni_letter(12345600 + number)
        assert personal_data.is_id(f"{12345600 + number}{good}")
        assert not personal_data.is_id(f"{12345600 + number}{'A' if good != 'A' else 'B'}")


def _document(*pages: list[tuple[float, str]]) -> pymupdf.Document:
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page()
        for top, text in lines:
            page.insert_text((72, top), text, fontsize=11)
    return doc


def _all(doc, query=""):
    return [hit for _page, hits in find_data(doc, query) for hit in hits]


def test_covering_what_was_found_leaves_nothing_of_it():
    doc = _document(
        [(100, "Yo, con DNI 12.345.678-Z y cuenta ES91 2100 0418"), (114, "4502 0005 1332 firmo.")],
        [(100, "Tel. 612 345 678 / ana@empresa.com. Exp. 2024/77")],
    )
    doc[1].set_rotation(90)
    hits = _all(doc)
    assert [hit.kind for hit in hits] == [ID, ACCOUNT, PHONE, EMAIL]
    assert len(hits[1].rects) == 2
    order = cover_areas([area for hit in hits for area in hit.areas()]).prepared(doc)
    order.apply(doc)
    text = " ".join(page.get_text() for page in doc)
    for gone in ("12.345", "2100", "4502", "612", "ana@", "empresa"):
        assert gone not in text
    for kept in ("Yo, con DNI", "y cuenta", "firmo.", "Tel.", "Exp. 2024/77"):
        assert kept in text
    assert _all(doc) == []


def test_an_account_that_goes_on_to_the_next_page():
    doc = _document(
        [(700, "La cuenta es ES91 2100 0418")], [(80, "4502 0005 1332, abierta en Bilbao.")]
    )
    [hit] = _all(doc)
    assert hit.kind == ACCOUNT and hit.page == 0
    assert [page for page, _box in hit.areas()] == [0, 1]


def test_what_is_written_in_the_fields_of_a_form():
    doc = _document([(100, "DNI:")])
    field = pymupdf.Widget()
    field.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    field.field_name = "dni"
    field.rect = pymupdf.Rect(100, 88, 250, 106)
    field.field_value = "12345678Z"
    doc[0].add_widget(field)
    doc = pymupdf.open(stream=doc.tobytes(), filetype="pdf")
    hits = _all(doc)
    assert [hit.value for hit in hits] == ["12345678Z"]
    cover_areas(hits[0].areas()).prepared(doc).apply(doc)
    assert list(doc[0].widgets()) == []
    assert b"12345678Z" not in doc.tobytes(garbage=4, expand=255)


def test_words_typed_are_found_as_in_the_search():
    doc = _document([(100, "Doña María Ibáñez, con DNI 12345678Z."), (114, "MARIA IBAÑEZ firma.")])
    hits = _all(doc, "maria ibañez")
    assert [hit.kind for hit in hits].count(TEXT) == 2
    assert len({hit.value for hit in hits if hit.kind == TEXT}) == 1


def test_the_samples_give_no_false_ones(sample):
    for name in ("boe.pdf", "largo.pdf", "texto-dificil.pdf"):
        with pymupdf.open(sample(name)) as doc:
            assert _all(doc) == [], name
