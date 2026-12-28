"""Tests for the text of a page as a person reads it (tasks V.4 and V.15)."""

import pymupdf
import pytest

from app.core import reading_order
from app.core.search import read_page_text

LEFT = "Primera columna con su texto que va contando la historia desde el principio y que sigue "
RIGHT = "Segunda columna que se lee cuando termina la otra y nunca mezclada con ella porque "


def write(page, box, text, size=11):
    assert page.insert_textbox(pymupdf.Rect(box), text, fontsize=size) >= 0


def texts(doc):
    return [read_page_text(page) for page in doc]


def read(doc, number, others=True):
    pages = texts(doc)
    around = {n - number: text for n, text in enumerate(pages) if n != number} if others else {}
    return reading_order.passages(pages[number], number, doc[number].rect.height, around)


@pytest.fixture
def doc():
    made = pymupdf.open()
    yield made
    made.close()


def test_the_lines_of_a_paragraph_are_one_text(doc):
    page = doc.new_page()
    write(page, (72, 100, 300, 300), "Un párrafo que ocupa varias líneas porque la caja es "
          "estrecha y no cabe en una sola.")  # fmt: skip
    write(page, (72, 330, 300, 400), "Otro párrafo distinto.")
    found = read(doc, 0)
    assert [passage.text for passage in found] == [
        "Un párrafo que ocupa varias líneas porque la caja es estrecha y no cabe en una sola.",
        "Otro párrafo distinto.",
    ]
    assert found[0].lines > 1


def test_a_word_cut_at_the_end_of_a_line_is_whole(doc):
    page = doc.new_page()
    page.insert_text((72, 100), ["El presupues-", "to de la obra"], fontsize=11)
    assert read(doc, 0)[0].text == "El presupuesto de la obra"


def test_each_character_knows_its_letter(doc):
    page = doc.new_page()
    page.insert_text((72, 100), ["El presupues-", "to de la obra"], fontsize=11)
    text = read_page_text(page)
    passage = reading_order.passages(text, 0, page.rect.height)[0]
    for offset, char in enumerate(passage.text):
        if char != " ":
            assert text.chars[passage.letters[offset]] == char
    start = passage.text.index("presupuesto")
    spans = passage.spans(start, start + len("presupuesto"))
    # With its hyphen, so that it is marked whole on the page.
    assert "".join(text.chars[a:b] for _page, a, b in spans) == "presupues-to"
    assert passage.offset_of(0, text.chars.index("to de")) == start + len("presupues")


def test_a_column_is_read_after_the_other(doc):
    page = doc.new_page()
    write(page, (60, 60, 540, 90), "Un título que ocupa todo el ancho de la página y va primero",
          14)  # fmt: skip
    # Written in the PDF the other way round.
    write(page, (320, 100, 540, 700), RIGHT * 9)
    write(page, (60, 100, 280, 700), LEFT * 9)
    said = " ".join(passage.text for passage in read(doc, 0))
    assert said.startswith("Un título")
    assert said.count("Primera columna") == said.count("Segunda columna") == 9
    assert said.rindex("Primera columna") < said.index("Segunda columna")
    assert "historia desde el principio y que sigue Primera" in said


def test_headers_footers_and_page_numbers_are_not_read(doc):
    for number in range(3):
        page = doc.new_page()
        write(page, (72, 30, 500, 50), "MANUAL DE INSTRUCCIONES")
        write(page, (72, 200, 500, 300), f"El texto de la hoja con la letra {'abc'[number]}.")
        write(page, (280, 800, 340, 820), f"Página {number + 1} de 3", 8)
    assert [p.text for p in read(doc, 1)] == ["El texto de la hoja con la letra b."]
    # Alone, nobody knows that it is a header (but the page number is known).
    assert [p.text for p in read(doc, 1, others=False)][0] == "MANUAL DE INSTRUCCIONES"
    assert len(read(doc, 1, others=False)) == 2


def test_what_is_written_up_the_margin_is_not_read(doc):
    page = doc.new_page()
    write(page, (72, 100, 500, 200), "El texto de la página, que es lo que interesa.")
    page.insert_text((30, 700), "Código de verificación 1234", fontsize=8, rotate=90)
    assert [p.text for p in read(doc, 0)] == ["El texto de la página, que es lo que interesa."]


def test_a_paragraph_that_goes_on_in_the_next_page():
    first = reading_order.Passage("El arrendatario pagará la", size=11)
    second = reading_order.Passage("renta cada mes.", size=11)
    title = reading_order.Passage("Segunda. Duración", size=11)
    ended = reading_order.Passage("Se acabó.", size=11)
    assert reading_order.goes_on(first, second)
    assert not reading_order.goes_on(first, title)
    assert not reading_order.goes_on(ended, second)


def test_joining_mends_a_cut_word():
    def made(text, page):
        passage = reading_order.Passage(size=11)
        for letter, char in enumerate(text):
            passage._put(char, page, letter)
        return passage

    first, second = made("La adminis-", 0), made("tración pública", 1)
    reading_order.join(first, second)
    assert first.text == "La administración pública"
    assert first.place(first.text.index("tración")) == (1, 0)


def test_titles_are_known_by_their_size(doc):
    page = doc.new_page()
    write(page, (72, 60, 500, 100), "Un gran título", 22)
    write(page, (72, 120, 500, 150), "Un apartado", 14)
    write(page, (72, 160, 500, 400), "El texto corriente del documento. " * 12)
    found = read(doc, 0)
    reading_order.mark_headings(found)
    assert [passage.heading for passage in found] == [1, 2, 0]


def test_titles_in_bold_are_known_too(sample):
    """Audit V.18: in «Ver solo el texto» the articles of a law looked like the rest."""
    with pymupdf.open(sample("boe.pdf")) as boe:
        found = reading_order.passages(read_page_text(boe[13]), 13, boe[13].rect.height)
    reading_order.mark_headings(found)
    titles = [passage.text for passage in found if passage.heading]
    assert {"Artículo 66.", "De las Cortes Generales", "De las Cámaras"} <= set(titles)
    assert all(len(title) < 80 for title in titles)
    assert next(p for p in found if p.text.startswith("1. Las Cortes")).heading == 0


def test_the_sample_documents(sample):
    with pymupdf.open(sample("boe.pdf")) as boe:
        pages = {number: read_page_text(boe[number]) for number in range(18, 23)}
        others = {n - 20: text for n, text in pages.items() if n != 20}
        found = reading_order.passages(pages[20], 20, boe[20].rect.height, others)
        said = "\n".join(passage.text for passage in found)
        assert "BOLETÍN OFICIAL DEL ESTADO" not in said
        assert "Página 21" not in said
        assert "El candidato propuesto conforme a lo previsto en el apartado anterior" in said
    with pymupdf.open(sample("escaneado.pdf")) as scan:
        assert reading_order.passages(read_page_text(scan[0]), 0, 800) == []


def test_the_dots_of_an_index_are_shortened_without_losing_the_place(doc):
    page = doc.new_page()
    write(page, (72, 100, 540, 130), "Preámbulo . . . . . . . . . . . . . . . . 3")
    write(page, (72, 160, 540, 190), "Capítulo I.............................. 14")
    write(page, (72, 220, 540, 250), "Un texto... que sigue.")
    found = read(doc, 0)
    short = [passage.without_leaders() for passage in found]
    assert [passage.text for passage in short] == [
        "Preámbulo … 3",
        "Capítulo I … 14",
        "Un texto... que sigue.",
    ]
    text = texts(doc)[0]
    for passage in short:
        assert len(passage.text) == len(passage.letters) == len(passage.pages)
        letter = passage.letters[len(passage.text) - 1]
        assert text.chars[letter] == passage.text[-1]


def test_the_number_of_a_unit_in_big_letters_is_a_title_and_not_a_header(doc):
    for number in range(3):
        page = doc.new_page()
        write(page, (72, 20, 300, 40), f"Apuntes, hoja {number + 1}", size=9)
        write(page, (72, 50, 300, 90), f"Tema {number + 1}", size=20)
        write(page, (72, 120, 500, 300), LEFT * 3)
    found = [passage.text for passage in read(doc, 1)]
    assert found == ["Tema 2", (LEFT * 3).strip()]
