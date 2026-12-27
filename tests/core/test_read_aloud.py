"""Tests for what is read aloud and in what order (task V.4)."""

import pymupdf
import pytest

from app.core import read_aloud
from app.core.read_aloud import Place, Script
from app.core.search import read_page_text


def make(pages, tmp_path=None):
    """A document: for each page, its paragraphs."""
    doc = pymupdf.open()
    for paragraphs in pages:
        page = doc.new_page()
        for number, text in enumerate(paragraphs):
            box = pymupdf.Rect(72, 150 + 80 * number, 520, 225 + 80 * number)
            assert page.insert_textbox(box, text, fontsize=11) >= 0
    return doc


def script_of(doc, give=True):
    script = Script(doc.page_count, lambda page: doc[page].rect.height)
    if give:
        for page in range(doc.page_count):
            script.give(page, read_page_text(doc[page]))
    return script


def said(script, page):
    return [passage.text for passage in script.paragraphs(page)]


# ---- the text for the voice --------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "for_the_voice"),
    [
        ("Capítulo 1 . . . . . . . 28", "Capítulo 1 28"),
        ("Capítulo 1.............28", "Capítulo 1 28"),
        ("• Primera cosa", "Primera cosa"),
        ("- Primera cosa", "Primera cosa"),
        ("Nombre: ____________", "Nombre:"),
        ("Un guion - en medio… y ya.", "Un guion en medio… y ya."),
        ("De 2010-2015, 3-4 veces", "De 2010-2015, 3-4 veces"),
        ("Bien 😀 hecho", "Bien hecho"),
    ],
)
def test_what_nobody_reads_is_not_said(text, for_the_voice):
    spoken = read_aloud.spoken(text)
    assert len(spoken) == len(text)  # each word in its place
    assert " ".join(spoken.split()) == for_the_voice


def test_the_sentences_of_a_paragraph():
    text = "Según el art. 14, todos son iguales. ¿Seguro? Sí, D. José lo dijo."
    assert [text[a:b].strip() for a, b in read_aloud.sentences(text)] == [
        "Según el art. 14, todos son iguales.",
        "¿Seguro?",
        "Sí, D. José lo dijo.",
    ]
    assert read_aloud.sentence_at(text, text.index("Seguro"))[0] == text.index("¿")
    assert read_aloud.sentence_at(text, len(text) + 5)[1] == len(text)


def test_a_very_long_paragraph_is_said_in_stretches():
    text = "Una frase de las normales. " * 200
    start, pieces = 0, []
    while start < len(text):
        stop = read_aloud.stretch(text, start)
        assert start < stop <= start + read_aloud.LONGEST
        pieces.append(text[start:stop])
        start = stop
    assert "".join(pieces) == text
    assert all(piece.endswith("normales. ") for piece in pieces)
    endless = "palabra " * 1000
    assert endless[: read_aloud.stretch(endless, 0)].endswith("palabra ")
    assert read_aloud.stretch("a" * 5000, 0) == read_aloud.LONGEST


# ---- the pages -----------------------------------------------------------------------


def test_it_says_which_pages_it_needs():
    doc = make([[f"Página con la letra {n}."] for n in "abcdefgh"])
    script = script_of(doc, give=False)
    assert script.paragraphs(4) is None
    assert script.missing(4) == [4, 3, 5, 2, 6, 1, 7]
    assert script.missing(0) == [0, 1, 2, 3]
    for page in range(8):
        script.give(page, read_page_text(doc[page]))
    assert said(script, 4) == ["Página con la letra e."]
    assert script.paragraphs(8) == []  # past the end


def test_a_paragraph_over_two_pages_is_read_once_and_whole():
    doc = make(
        [
            ["Primero.", "El arrendatario pagará la renta que"],
            ["se ha acordado entre las partes.", "Otro párrafo."],
        ]
    )
    script = script_of(doc)
    assert said(script, 0) == [
        "Primero.",
        "El arrendatario pagará la renta que se ha acordado entre las partes.",
    ]
    assert said(script, 1) == ["Otro párrafo."]
    long = script.paragraphs(0)[1]
    assert long.place(long.text.index("acordado"))[0] == 1  # it knows it is in the next page


def test_no_text_is_lost_when_a_page_is_all_one_paragraph():
    doc = make([["Empieza aquí y"], ["sigue en esta página y"], ["termina en esta.", "Fin."]])
    script = script_of(doc)
    everything = " ".join(text for page in range(3) for text in said(script, page))
    assert everything == "Empieza aquí y sigue en esta página y termina en esta. Fin."


def test_new_letters_change_what_is_read():
    doc = make([["Uno."], ["Dos."]])
    script = script_of(doc)
    assert said(script, 1) == ["Dos."]
    script.forget([1])
    assert script.paragraphs(1) is None
    script.give(1, read_page_text(make([["Otra cosa."]])[0]))
    assert said(script, 1) == ["Otra cosa."]


def test_only_what_is_chosen_is_read():
    doc = make([["Uno. Dos. Tres.", "Cuatro."], ["Cinco."]])
    script = script_of(doc)
    chars = read_page_text(doc[0]).chars
    script.only[0] = [(chars.index("Dos"), chars.index("Cuatro") + 3)]
    assert said(script, 0) == ["Dos. Tres.", "Cua"]
    assert list(script.pages()) == [0]
    assert script.paragraphs(1) == []


def test_everything_chosen_in_a_long_document_is_read():
    doc = make([["Uno"], ["y dos.", "Tres."]])
    script = script_of(doc)
    script.only = {0: [(0, 1 << 30)], 1: [(0, 1 << 30)]}
    assert said(script, 0) + said(script, 1) == ["Uno y dos.", "Tres."]


def test_a_page_number_chosen_on_purpose_is_read():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 200), "El texto.")
    page.insert_text((290, 820), "Página 7", fontsize=9)
    script = script_of(doc)
    assert said(script, 0) == ["El texto."]
    chars = read_page_text(page).chars
    script = script_of(doc)
    script.only[0] = [(chars.index("Página"), chars.index("7") + 1)]
    assert said(script, 0) == ["Página 7"]


def test_where_to_begin():
    doc = make([["Uno va aquí. Dos va después.", "Tres."]])
    script = script_of(doc)
    text = read_page_text(doc[0])
    # From a letter: the sentence it is in.
    letter = text.chars.index("después")
    place = script.at_letter(0, letter)
    assert place == Place(0, 0, script.passage(Place(0)).text.index("Dos"))
    assert script.at_letter(0, len(text.chars) + 5) is None
    # From what is seen: the first line that is whole in sight.
    assert script.at_height(0, 0) == Place(0, 0, 0)
    assert script.at_height(0, 200) == Place(0, 1, 0)
    assert script.at_height(0, 700) is None


def test_a_line_of_dots_is_passed_over():
    doc = make([["Nombre:", "..................", "Fecha:"]])
    assert said(script_of(doc), 0) == ["Nombre:", "Fecha:"]
