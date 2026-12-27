"""Task H.2: the finder (Ctrl+K) and the help understand everyday words."""

import pytest

from app.core import i18n, plain_words
from app.ui import everyday, help_topics
from app.ui.command_palette import CommandPalette
from app.ui.features import FEATURES, search_features
from app.ui.language import _CatalogTranslator


def found(query: str) -> list[str]:
    return [feature.id for feature in search_features(query)]


@pytest.mark.parametrize(
    ("query", "wanted"),
    [
        ("firmar pdf", "sign_drawn"),
        ("¿cómo firmo un pdf?", "sign_drawn"),
        ("firmar un contrato de trabajo", "sign_drawn"),
        ("autofirma", "sign_certificate"),
        ("jpg a pdf", "photo_to_pdf"),
        ("pasar una foto a pdf", "photo_to_pdf"),
        ("pdf a jpg", "export"),
        ("word a pdf", "open"),
        ("pdf a word", "to_word"),
        ("pdf a excel", "to_excel"),
        ("sacar una tabla", "to_excel"),
        ("quitar permisos", "password"),
        ("¿cómo quito la contraseña?", "password"),
        ("meter una foto", "add_image"),
        ("poner una foto", "add_image"),
        ("añadir texto", "text_box"),
        ("borrar texto", "edit_text"),
        ("juntar varios pdf en uno", "merge"),
        ("el pdf pesa mucho", "compress"),
        ("imprimir folleto", "print"),
        ("borrar una hoja", "delete_pages"),
        ("no me deja subrayar", "ocr"),
        ("buscar en varios pdf", "library"),
        ("tachar dni", "redact"),
        ("cuántas palabras tiene", "word_count"),
        ("contar palabras", "word_count"),
        ("leer con letra grande", "only_text"),
        ("que baje solo", "auto_scroll"),
    ],
)
def test_the_first_answer_is_the_right_one(query, wanted):
    assert found(query)[0] == wanted
    assert help_topics.search_topics(query)[0].id == wanted


@pytest.mark.parametrize("query", ["medir", "código qr", "¿?", "firmar zzz"])
def test_what_the_program_does_not_do_finds_nothing(query):
    assert found(query) == []


def test_every_request_belongs_to_something():
    known = {feature.id for feature in FEATURES} | {topic.id for topic in help_topics.TOPICS}
    known |= {"settings", "check_updates", "copy_report"}  # commands of the menu
    assert set(everyday.REQUESTS) <= known


def _names(palette) -> list[str]:
    return [
        palette.results.item(row).text().split("\n")[0] for row in range(palette.results.count())
    ]


def test_a_command_of_the_menu_comes_first_when_it_is_what_was_asked(window):
    palette = CommandPalette(window)
    palette.query.setText("modo oscuro")
    assert _names(palette)[0] == "Ajustes"
    palette.query.setText("¿?")
    assert _names(palette) == []
    assert not palette.empty.isHidden()


@pytest.mark.parametrize("code", ["en", "ca", "eu", "gl"])
def test_every_language_has_its_own_requests(code):
    """Each request of a catalog finds its function: none is empty or lost."""
    catalog = i18n.read_po(i18n.catalog_path(code).read_text(encoding="utf-8"))
    small = frozenset(plain_words.words_of(catalog[everyday._SMALL]))
    for name, requests in everyday.REQUESTS.items():
        for request in catalog[requests].split(";"):
            words = plain_words.words_of(request)
            assert words, (code, name)
            assert not set(words) <= small, (code, name, request)


def test_in_english_too(qt_app):
    translator = _CatalogTranslator(qt_app)
    i18n.use("en")
    qt_app.installTranslator(translator)
    try:
        assert found("sign pdf")[0] == "sign_drawn"
        assert found("jpg to pdf")[0] == "photo_to_pdf"
        assert found("remove password")[0] == "password"
        assert found("how do I sign a contract")[0] == "sign_drawn"
    finally:
        qt_app.removeTranslator(translator)
        i18n.use(i18n.SOURCE)
