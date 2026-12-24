"""Tests for recognising the text of scanned pages: straightening the
picture, reading it and the process that reads one page after another."""

import hashlib
import time

import pymupdf
import pytest

from app.core import ocr
from app.core.ocr import OcrError, OcrFailure, Recognizer, looks_scanned, recognize_page

WAIT_SECONDS = 120  # generous: test machines are slow and shared


@pytest.fixture(scope="module")
def recognised():
    """The first scanned sample page, recognised once for all the tests."""
    from tests.conftest import SAMPLES_DIR

    with pymupdf.open(SAMPLES_DIR / "escaneado.pdf") as doc:
        yield recognize_page(doc[0])


def wait_for(recognizer: Recognizer, count: int = 1) -> list:
    deadline = time.monotonic() + WAIT_SECONDS
    found = []
    while time.monotonic() < deadline:
        found += recognizer.results()
        if len(found) >= count:
            return found
        time.sleep(0.05)
    recognizer.close()
    raise AssertionError("timed out")


def tilted_page(degrees: float, rotation: int = 0):
    """A page of known text, scanned slanted by ``degrees``, shown turned ``rotation``."""
    from tests.ejemplos import generar

    source = pymupdf.open()
    page = source.new_page(width=595, height=842)
    top = 72.0
    for number in range(1, 4):
        top = generar.write_article(page, top, number, generar.ARTICLE_TEXTS[number])
    matrix = pymupdf.Matrix(150 / 72, 150 / 72).prerotate(degrees)
    picture = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csGRAY, alpha=False)
    scanned = pymupdf.open()
    new = scanned.new_page(width=595, height=842)
    new.insert_image(new.rect, pixmap=picture)
    new.set_rotation(rotation)
    return scanned


def test_the_spanish_language_file_is_the_published_one():
    assert ocr.is_available()
    data = (ocr.tessdata_dir() / "spa.traineddata").read_bytes()
    expected = "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464"
    assert hashlib.sha256(data).hexdigest() == expected
    assert expected in (ocr.tessdata_dir() / "LEEME.md").read_text(encoding="utf-8")


def test_the_english_language_file_is_the_published_one():
    assert ocr.has_language(ocr.ENGLISH)
    data = (ocr.tessdata_dir() / "eng.traineddata").read_bytes()
    expected = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
    assert hashlib.sha256(data).hexdigest() == expected
    assert expected in (ocr.tessdata_dir() / "LEEME.md").read_text(encoding="utf-8")


def test_scanned_pages_are_told_apart_from_pages_with_text(sample):
    def scanned(name):
        with pymupdf.open(sample(name)) as doc:
            return [looks_scanned(page) for page in list(doc)[:3]]

    assert scanned("escaneado.pdf") == [True, True, True]
    assert scanned("boe.pdf") == [False, False, False]
    assert scanned("formulario.pdf") == [False]
    assert scanned("ocr-malo.pdf") == [False, False], "it already has text, even if bad"


def test_spanish_text_is_read_with_accents_and_n_with_tilde(recognised):
    assert recognised.language == ocr.SPANISH
    text = recognised.text
    for expected in ("Artículo 1", "solicitud", "año", "Administración pública", "jerarquía"):
        assert expected in text, f"{expected!r} was not read"
    assert "ano," not in text


def test_most_words_of_the_page_are_right(recognised, sample):
    """Compare with what the page really says (the sample is made from known text)."""
    from tests.ejemplos import generar

    truth = set()
    for number in range(1, 6):
        truth.update(generar.ARTICLE_TEXTS[number % len(generar.ARTICLE_TEXTS)].split())
    read = {word.text for word in recognised.words}
    found = sum(1 for word in truth if word in read)
    assert found / len(truth) > 0.9, f"only {found} of {len(truth)} words were read"


def test_words_come_with_their_place_on_the_page(recognised, sample):
    assert len(recognised.words) > 100
    for word in recognised.words:
        x0, y0, x1, y1 = word.rect
        assert 0 <= x0 < x1 <= 595 and 0 <= y0 < y1 <= 842
    first = recognised.words[0]
    assert first.text == "Artículo"
    assert first.rect[1] < 150, "the first word is at the top of the page"


def test_the_scan_is_recognised_at_its_own_resolution(recognised, sample):
    assert 150 <= recognised.dpi <= 160  # the sample was scanned at about 150
    with pymupdf.open(sample("boe.pdf")) as doc:
        assert ocr.best_dpi(doc[0]) == ocr.MAX_DPI  # no picture: the upper limit


@pytest.mark.parametrize("degrees", [3.0, -1.3, 0.6, 0.0])
def test_the_slant_of_the_lines_is_measured(degrees):
    with tilted_page(degrees) as doc:
        picture, _ = ocr.page_picture(doc[0])
    slant, across = ocr.measure_slant(picture)
    assert not across
    assert slant == pytest.approx(degrees, abs=0.15)


def test_a_slanted_scan_is_straightened_before_reading(recognised):
    assert recognised.turned == pytest.approx(-1.3, abs=0.15)  # the sample's first page
    # The words are on the straightened picture; on the page they are where
    # the picture shows them.
    word = recognised.words[0]
    x0, y0, x1, y1 = recognised.shown_rect(word)
    assert 60 < x0 < 80 and 70 < y0 < 90


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_a_page_upside_down_or_on_its_side_is_read_the_right_way(rotation):
    with tilted_page(0.0, rotation) as doc:
        result = recognize_page(doc[0])
    assert "Artículo 1." in result.text
    assert ocr.quality(word.text for word in result.words) > ocr.GOOD_WORDS


def test_quality_tells_words_from_rubbish():
    assert ocr.quality(["El", "camión", "de", "reparto,", "cada", "año."]) > 0.5
    assert ocr.quality(["“¡e19os", "¡euosiad", "ap", "sejp", "ononuy"]) == 0.0
    assert ocr.quality([]) == 0.0


def test_the_reader_reads_in_another_process(sample):
    with pymupdf.open(sample("escaneado.pdf")) as doc:
        picture, dpi = ocr.page_picture(doc[1])
    recognizer = Recognizer()
    try:
        recognizer.read(7, picture.width, picture.height, dpi, picture.samples)
        recognizer.read(8, 10, 10, dpi, b"too short")  # a picture that makes no sense
        first, second = wait_for(recognizer, 2)
    finally:
        recognizer.close()
    assert first.page == 7 and "Artículo 6" in first.text
    assert isinstance(second, OcrFailure) and second.page == 8


def test_the_reader_stops_at_once():
    recognizer = Recognizer()
    recognizer.close()
    assert not recognizer._process.is_alive()
    assert recognizer.results() == []
    with pytest.raises(OcrError):
        recognizer.read(0, 1, 1, 150, b"\0")


def test_missing_language_file_is_a_clear_error(sample, monkeypatch, tmp_path):
    monkeypatch.setattr(ocr, "tessdata_dir", lambda: tmp_path)
    assert not ocr.is_available()
    with pymupdf.open(sample("escaneado.pdf")) as doc, pytest.raises(OcrError):
        recognize_page(doc[0])


def _page_with_picture(side: float):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50), False)
    picture.clear_with(230)
    page.insert_image(pymupdf.Rect(36, 160, 36 + side, 160 + side), pixmap=picture)
    return doc, page


def test_a_logo_on_a_page_is_not_a_scan():
    doc, page = _page_with_picture(523)  # a big round logo: half the page
    assert not looks_scanned(page)
    doc.close()


def test_a_picture_covering_the_page_is_a_scan():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 70), False)
    picture.clear_with(230)
    page.insert_image(page.rect, pixmap=picture)
    assert looks_scanned(page)
    doc.close()


# ---- English ---------------------------------------------------------------

ENGLISH_WORDS = ("Shipper:", "Consignee:", "Rotterdam.", "kilograms", "Vessel:", "witness")


@pytest.fixture(scope="module")
def bill_of_lading():
    """The scanned bill of lading in English, recognised as it comes by default."""
    from tests.conftest import SAMPLES_DIR

    with pymupdf.open(SAMPLES_DIR / "escaneado-ingles.pdf") as doc:
        yield recognize_page(doc[0])


def test_a_page_in_english_is_found_out_and_read_in_english(bill_of_lading):
    assert bill_of_lading.language == ocr.ENGLISH
    assert "BILL OF LADING" in bill_of_lading.text
    read = {word.text for word in bill_of_lading.words}
    for word in ENGLISH_WORDS:
        assert word in read, f"{word!r} was not read"
    assert not any("á" in word or "é" in word for word in read), "no Spanish accents"


def test_a_page_in_english_is_read_the_right_way_up(bill_of_lading):
    """Few Spanish words on it once made the page look upside down."""
    assert bill_of_lading.turned == pytest.approx(0.8, abs=0.15)
    first = bill_of_lading.words[0]
    assert first.text == "BILL" and first.rect[1] < 120


@pytest.mark.parametrize("choice", [ocr.SPANISH, ocr.ENGLISH])
def test_one_language_can_be_fixed(choice, sample):
    with pymupdf.open(sample("escaneado-ingles.pdf")) as doc:
        result = recognize_page(doc[0], choice=choice)
    assert result.language == choice
    assert result.turned == pytest.approx(0.8, abs=0.15)
    assert "Consignee:" in result.text


def test_a_page_in_spanish_stays_in_spanish_after_english_ones(sample):
    """Within a run the language of the last page is tried first: a Spanish
    page after an English one is read in Spanish all the same."""
    with pymupdf.open(sample("escaneado.pdf")) as doc:
        picture, dpi = ocr.page_picture(doc[0])
    result = ocr.read_picture(picture, dpi, 0, ocr.AUTOMATIC, ocr.ENGLISH)
    assert result.language == ocr.SPANISH
    assert "año" in result.text and "Administración" in result.text


def test_the_language_of_the_words_read():
    assert (
        ocr.language_of(["Shipper:", "to", "the", "order", "of", "the", "shipper"]) == ocr.ENGLISH
    )
    assert (
        ocr.language_of(["El", "plazo", "de", "la", "solicitud", "será", "de", "un", "año"])
        == ocr.SPANISH
    )
    assert ocr.language_of(["24,350", "427W"]) is None, "only numbers: cannot tell"
    assert ocr.quality(["The", "carrier", "shall", "not", "be", "liable"]) > ocr.GOOD_WORDS


def test_the_reader_reads_in_the_language_asked(sample):
    with pymupdf.open(sample("escaneado-ingles.pdf")) as doc:
        picture, dpi = ocr.page_picture(doc[0])
    recognizer = Recognizer(ocr.ENGLISH)
    try:
        recognizer.read(0, picture.width, picture.height, dpi, picture.samples)
        (result,) = wait_for(recognizer)
    finally:
        recognizer.close()
    assert result.language == ocr.ENGLISH and "Consignee:" in result.text


def test_the_language_setting(tmp_path):
    from app.core.settings import Settings

    settings = Settings(tmp_path / "ajustes.json")
    assert ocr.language_choice(settings) == ocr.AUTOMATIC, "found out by default"
    settings.set(ocr.LANGUAGE_SETTING, ocr.ENGLISH)
    assert ocr.language_choice(settings) == ocr.ENGLISH
    settings.set(ocr.LANGUAGE_SETTING, "klingon")
    assert ocr.language_choice(settings) == ocr.AUTOMATIC


def test_without_the_english_file_pages_are_read_in_spanish(sample, monkeypatch):
    real = ocr.has_language
    monkeypatch.setattr(
        ocr, "has_language", lambda language: language != ocr.ENGLISH and real(language)
    )
    assert ocr.missing_language(ocr.AUTOMATIC) == ocr.ENGLISH
    assert ocr.missing_language(ocr.SPANISH) is None
    with pymupdf.open(sample("escaneado-ingles.pdf")) as doc:
        result = recognize_page(doc[0])
        assert result.language == ocr.SPANISH
        with pytest.raises(OcrError):
            recognize_page(doc[0], choice=ocr.ENGLISH)


# ---- Catalan, Basque and Galician -------------------------------------------

OTHER_LANGUAGES = {
    ocr.CATALAN: (
        "Aquest ajuntament ha acordat que les persones interessades puguin presentar les seves "
        "al·legacions en un termini de quinze dies. La sol·licitud s'ha de fer amb el "
        "formulari que és a disposició de tothom a la seu de l'administració, i també per "
        "correu. Els documents han de ser originals o còpies, però no cal que siguin nous.",
        ("Aquest", "però", "també", "sol·licitud", "administració"),
    ),
    ocr.BASQUE: (
        "Udalak erabaki du interesdunek hamabost eguneko epea izango dutela beren alegazioak "
        "aurkezteko. Eskaera formularioarekin egin behar da, eta hori administrazioaren egoitzan "
        "dago guztientzat. Agiriak jatorrizkoak edo kopiak izan daitezke, baina ez dira berriak "
        "izan behar. Lege honen arabera, epea amaitu ondoren ez da eskaerarik onartuko.",
        ("Udalak", "erabaki", "hamabost", "guztientzat.", "eskaerarik"),
    ),
    ocr.GALICIAN: (
        "O concello acordou que as persoas interesadas poidan presentar as súas alegacións nun "
        "prazo de quince días. A solicitude debe facerse co formulario que está á disposición de "
        "todos na sede da administración, e tamén por correo. Os documentos poden ser orixinais "
        "ou copias, pero non é necesario que sexan novos. Unha vez rematado o prazo, xa non se "
        "admitirá ningunha solicitude.",
        ("concello", "alegacións", "tamén", "orixinais", "ningunha"),
    ),
}


def scan_of(text):
    """The text as a scanned page (only the picture of it)."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=595, height=842)
        page.insert_htmlbox((60, 60, 535, 700), f"<p style='font-size:13px'>{text}</p>")
        return page.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY, alpha=False)


@pytest.mark.parametrize("language", OTHER_LANGUAGES)
@pytest.mark.parametrize("first", [None, ocr.ENGLISH])
def test_each_page_is_read_in_its_own_language(language, first):
    text, expected = OTHER_LANGUAGES[language]
    result = ocr.read_picture(scan_of(text), 200, first=first)
    assert result.language == language
    for word in expected:
        assert word in result.text, f"{word!r} was not read"


@pytest.mark.parametrize("language", [ocr.CATALAN, ocr.GALICIAN])
def test_the_other_language_files_are_the_published_ones(language):
    data = (ocr.tessdata_dir() / f"{language}.traineddata").read_bytes()
    readme = (ocr.tessdata_dir() / "LEEME.md").read_text(encoding="utf-8")
    assert hashlib.sha256(data).hexdigest() in readme


def test_a_doubtful_page_stays_in_the_language_it_was_read_in():
    shared = ["de", "que", "se", "por", "para", "entre"]  # both Spanish and Galician
    assert ocr.language_of(shared, ocr.SPANISH) == ocr.SPANISH
    assert ocr.language_of(shared, ocr.GALICIAN) == ocr.GALICIAN


def test_without_the_file_of_a_language_the_page_is_still_read(monkeypatch):
    real = ocr.has_language
    monkeypatch.setattr(ocr, "has_language", lambda code: code != ocr.GALICIAN and real(code))
    result = ocr.read_picture(scan_of(OTHER_LANGUAGES[ocr.GALICIAN][0]), 200)
    assert result.language == ocr.SPANISH and result.words
    assert ocr.missing_language() is None, "nothing the automatic choice cannot do without"
