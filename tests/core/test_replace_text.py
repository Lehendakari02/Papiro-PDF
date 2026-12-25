"""Tests for finding and replacing in the whole document (task H.5)."""

import pymupdf
import pytest

from app.core import text_edit
from app.core.commands import CommandError, command_from_dict
from app.core.notes import new_text_box, page_notes
from app.core.replace_text import (
    ACROSS,
    NOWHERE,
    as_found,
    missed_by_reason,
    replace_text,
    spans_of,
)
from app.core.search import SearchOptions, find_in_page, read_page_text

PARAGRAPH = (
    "Este contrato lo firman por una parte Juan Pérez, con domicilio en Bilbao, y por otra "
    "la empresa. El trabajador, Juan Pérez, se compromete a cumplir su jornada de trabajo y "
    "la empresa se compromete a pagar a Juan Pérez el sueldo acordado cada mes del año."
)
ANY = SearchOptions()


@pytest.fixture
def doc():
    document = pymupdf.open()
    for number in range(2):
        page = document.new_page()
        page.insert_text((72, 80), "CONTRATO DE JUAN PÉREZ", fontsize=16, fontname="hebo")
        page.insert_textbox((72, 110, 420, 300), PARAGRAPH, fontsize=11, fontname="helv")
        page.insert_text((72, 700), f"Firmado: Juan Pérez, hoja {number + 1}", fontsize=11)
        del page
    yield document
    document.close()


def words(document, page=0) -> str:
    return " ".join(document[page].get_text().split())


def done(document, query, new, options=ANY, hit=None):
    """Both ways of doing it leave the same."""
    order = replace_text(query, new, options, hit)
    other = pymupdf.open("pdf", document.tobytes())
    careful = order.prepared(other)
    careful.apply(other)
    order, pages = order.carry_out(document)
    assert pages == order.pages() == careful.pages()
    assert (order.done, order.missed) == (careful.done, careful.missed)
    assert [words(other, n) for n in pages] == [words(document, n) for n in pages]
    return order


def test_every_place_of_every_page_and_one_undo(doc):
    before = [words(doc, page) for page in range(2)]
    order = done(doc, "Juan Pérez", "María Isabel Fernández de la Fuente")
    assert order.done == 10 and not order.missed and order.pages() == [0, 1]
    for page in range(2):
        said = words(doc, page)
        assert "Juan" not in said and "JUAN" not in said
        assert said.count("María Isabel Fernández de la Fuente") == 4
        assert "CONTRATO DE MARÍA ISABEL FERNÁNDEZ DE LA FUENTE" in said
        assert "el sueldo acordado cada mes del año." in said
    # The lines are made again: none goes out of its column.
    lines = [
        line["bbox"]
        for block in doc[0].get_text("dict")["blocks"]
        for line in block["lines"]
        if 100 < line["bbox"][1] < 300
    ]
    assert len(lines) > 5 and max(box[2] for box in lines) < 424
    order.undo(doc)
    assert [words(doc, page) for page in range(2)] == before


def test_a_shorter_text_and_taking_words_away(doc):
    done(doc, "Juan Pérez", "Eva")
    assert "por una parte Eva, con domicilio" in words(doc)
    done(doc, ", con domicilio en Bilbao,", "")
    assert "por una parte Eva y por otra" in words(doc)


def test_only_the_one_chosen(doc):
    hits = find_in_page(read_page_text(doc[0]), "Juan Pérez", ANY)
    order = done(doc, "Juan Pérez", "Luis", hit=hits[2])
    assert order.done == 1 and order.pages() == [0]
    said = words(doc)
    assert "parte Juan Pérez," in said and "trabajador, Luis," in said
    assert "pagar a Juan Pérez" in said and "Juan Pérez" in words(doc, 1)


def test_the_text_may_be_in_the_new_one(doc):
    order = done(doc, "Juan Pérez", "Juan Pérez García")
    assert order.done == 10
    assert "García García" not in words(doc) and words(doc).count("Juan Pérez García") == 4


def test_the_options_of_the_search_count(doc):
    done(doc, "Juan Pérez", "Luis", SearchOptions(exact=True))
    assert "CONTRATO DE JUAN PÉREZ" in words(doc) and "Juan" not in words(doc)
    before = words(doc)
    with pytest.raises(CommandError, match=NOWHERE):
        replace_text("empres", "x", SearchOptions(whole_word=True)).prepared(doc)
    with pytest.raises(CommandError, match=NOWHERE):
        replace_text("no está", "x", ANY).prepared(doc)
    with pytest.raises(CommandError, match=NOWHERE):
        replace_text("empresa", "x", SearchOptions(approximate=True)).prepared(doc)
    assert words(doc) == before


def test_written_in_the_journal_and_read_back(doc):
    copy = pymupdf.open("pdf", doc.tobytes())
    order = replace_text("Juan Pérez", "Luis", ANY).prepared(doc)
    again = command_from_dict(order.to_dict())
    assert again == order
    again.apply(copy)
    assert "Luis" in words(copy) and "Juan" not in words(copy)
    again.undo(copy)
    assert "Juan Pérez" in words(copy)


def test_text_boxes_of_this_program_too(doc):
    new_text_box(0, (72, 400), "Llamar a Juan Pérez", "sans", 12, (0, 0, 0)).apply(doc)
    order = done(doc, "Juan Pérez", "Luis")
    assert order.done == 11
    assert [note.text for note in page_notes(doc, 0)] == ["Llamar a Luis"]
    order.undo(doc)
    assert [note.text for note in page_notes(doc, 0)] == ["Llamar a Juan Pérez"]


def test_a_turned_page_is_changed_in_its_lines(doc):
    doc[0].set_rotation(90)
    order = done(doc, "Juan Pérez", "Luis Soto")
    assert order.done + len(order.missed) == 10
    assert words(doc).count("Luis Soto") >= 4


def test_a_scanned_page_stays_as_it_was_and_it_says_so(doc, sample):
    with pymupdf.open(sample("ocr-malo.pdf")) as scan:
        some = next(word[4] for word in scan[0].get_text("words") if len(word[4]) > 4)
        doc.insert_pdf(scan, to_page=0)
    doc[1].insert_text((72, 600), some)
    order = done(doc, some, "Otracosa")
    assert order.pages() == [1]
    ((why, _count, pages),) = missed_by_reason(order.missed)
    assert why == text_edit.SCANNED and pages == [2]


def test_what_goes_on_to_the_next_page_is_counted():
    document = pymupdf.open()
    document.new_page()
    document.new_page()
    document[0].insert_text((72, 700), "Lo firma el señor Juan")
    document[1].insert_text((72, 80), "Pérez en Bilbao. Copia para Juan Pérez.")
    order = done(document, "Juan Pérez", "Luis")
    assert order.done == 1 and order.missed == ((0, ACROSS),)
    assert "Copia para Luis." in words(document, 1)
    document.close()


@pytest.mark.parametrize(
    ("match", "new", "query", "exact", "wanted"),
    [
        ("JUAN", "Luis", "Juan", False, "LUIS"),
        ("Contrato", "acuerdo", "contrato", False, "Acuerdo"),
        ("contrato", "acuerdo", "contrato", False, "acuerdo"),
        ("Contrato", "acuerdo", "Contrato", False, "acuerdo"),
        ("JUAN", "Luis", "JUAN", True, "Luis"),
        ("DNI", "nif", "DNI", False, "nif"),
        ("12", "a", "12", False, "a"),
    ],
)
def test_capitals_as_they_were(match, new, query, exact, wanted):
    assert as_found(match, new, query, exact) == wanted


def test_what_overlaps_counts_once():
    assert spans_of("aaaa", "aa", ANY) == [(0, 2), (2, 4)]
    assert spans_of("El Artículo y el articulo", "articulo", ANY) == [(3, 11), (17, 25)]


def test_something_that_breaks_half_way_is_put_back(doc, monkeypatch):
    from app.core import paragraphs

    real = paragraphs._Change.carry_out

    def breaks(change):
        real(change)
        if "Firmado" in change.order.old:
            raise CommandError(text_edit.CROWDED)

    monkeypatch.setattr(paragraphs._Change, "carry_out", breaks)
    order, _pages = replace_text("Juan Pérez", "Luis", ANY).carry_out(doc)
    assert order.done == 10  # those were changed in their line instead
    assert "Juan" not in words(doc) and words(doc).count("Luis") == 4
    order.undo(doc)
    assert "Firmado: Juan Pérez, hoja 1" in words(doc)
