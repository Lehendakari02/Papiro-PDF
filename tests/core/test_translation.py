"""Tests for «Traducir» (task R.11): languages, sentences, models and downloads.

The real engine is tested only where a model is at hand (the tests on GitHub
download one, see .github/workflows/pruebas.yml); everything else uses a
pretend engine, so these tests need neither the Internet nor a model.
"""

import hashlib
import io
import os
import zipfile
from pathlib import Path

import pytest

from app.core import translation
from app.core.translation import (
    LANGUAGES,
    MODELS,
    Model,
    TranslationCancelled,
    TranslationError,
    Translator,
    detect_language,
    route,
    split_sentences,
)

SAMPLES = {
    "es": "El solicitante debe presentar el formulario firmado antes de que acabe el mes, "
    "y la administración tiene que contestar en un plazo de tres meses.",
    "en": "The applicant must submit the signed form before the end of the month, and the "
    "office has to answer within three months.",
    "fr": "Le demandeur doit présenter le formulaire signé avant la fin du mois, et "
    "l'administration doit répondre dans un délai de trois mois.",
    "de": "Der Antragsteller muss das unterschriebene Formular vor Monatsende einreichen, "
    "und die Behörde muss innerhalb von drei Monaten antworten.",
    "it": "Il richiedente deve presentare il modulo firmato prima della fine del mese, e "
    "l'amministrazione deve rispondere entro tre mesi.",
    "pt": "O requerente deve apresentar o formulário assinado antes do fim do mês, e a "
    "administração tem de responder no prazo de três meses.",
    "ca": "El sol·licitant ha de presentar el formulari signat abans que acabi el mes, i "
    "l'administració ha de contestar en un termini de tres mesos.",
    "eu": "Eskatzaileak sinatutako inprimakia aurkeztu behar du hilabetea amaitu baino "
    "lehen, eta administrazioak hiru hilabeteko epean erantzun behar du.",
    "gl": "O solicitante debe presentar o formulario asinado antes de que remate o mes, e "
    "a administración ten que contestar nun prazo de tres meses.",
}


# ---- languages and ways ------------------------------------------------------


def test_every_language_can_be_translated_into_every_other():
    for source in LANGUAGES:
        for target in LANGUAGES:
            if source != target:
                models = route(source, target)
                assert models, (source, target)
                assert models[0].source == source and models[-1].target == target
                assert len(models) <= 3


def test_a_model_of_its_own_is_preferred_and_otherwise_spanish_then_english():
    assert [m.name for m in route("en", "es")] == ["en-es"]
    assert [m.name for m in route("fr", "gl")] == ["fr-es", "es-gl"]
    assert [m.name for m in route("pt", "es")] == ["ROMANCE-en", "en-es"]
    assert [m.name for m in route("es", "pt")] == ["es-en", "en-ROMANCE"]
    assert route("es", "es") is None
    assert route("xx", "es") is None


def test_catalan_middle_dots_are_put_back_together():
    assert (
        translation._tidy("El sol· licitant i la col· lecció") == "El sol·licitant i la col·lecció"
    )


def test_the_default_target_is_the_language_of_the_interface():
    assert translation.default_target("eu") == "eu"
    assert translation.default_target("zz") == "es"


def test_every_model_is_published_with_its_size_and_fingerprint():
    for model in MODELS.values():
        assert translation.is_published(model), model.name
        assert model.file_name == f"traduccion-{model.name}.zip"


# ---- finding out the language ------------------------------------------------


@pytest.mark.parametrize("code", list(SAMPLES))
def test_the_language_of_a_text_is_found(code):
    assert detect_language(SAMPLES[code]) == code


def test_too_little_text_has_no_language():
    assert detect_language("12 345") is None
    assert detect_language("Hola") is None
    assert detect_language("") is None


# ---- sentences ---------------------------------------------------------------


def test_sentences_are_cut_but_not_at_abbreviations_or_initials():
    text = (
        "Según el art. 14 de la Constitución, todos son iguales. Lo dijo el Dr. "
        "J. Smith en la pág. 3. ¿Qué pasa después? «Nada». Fin"
    )
    assert split_sentences(text) == [
        "Según el art. 14 de la Constitución, todos son iguales.",
        "Lo dijo el Dr. J. Smith en la pág. 3.",
        "¿Qué pasa después?",
        "«Nada».",
        "Fin",
    ]


def test_no_letter_is_lost_and_long_sentences_are_cut_at_commas():
    text = ", ".join(["una frase bastante larga sin punto"] * 40) + "."
    pieces = split_sentences(text)
    assert len(pieces) > 1
    assert all(len(piece) <= translation.MAX_SENTENCE * 2 for piece in pieces)
    assert " ".join(pieces).replace(" ", "") == text.replace(" ", "")


def test_a_very_long_word_run_without_commas_is_cut_between_words():
    text = " ".join(["palabra"] * 400)
    pieces = split_sentences(text)
    assert len(pieces) > 1
    assert " ".join(pieces) == text


def test_only_numbers_are_not_translated():
    assert not translation.has_words("12 / 2026 — 3.4")
    assert translation.has_words("Artículo 3")


# ---- translating with a pretend engine ---------------------------------------


class FakeEngine:
    """Writes each sentence in capitals with the model's name in front."""

    made: list[str] = []

    def __init__(self, folder: Path) -> None:
        self.name = Path(folder).name
        FakeEngine.made.append(self.name)

    def translate(self, sentences, prefix=""):
        first = f"{prefix} " if prefix else ""
        return [f"[{self.name}] {first}{sentence.upper()}" for sentence in sentences]


def install(folder: Path, *names: str) -> None:
    for name in names:
        place = folder / name
        place.mkdir(parents=True, exist_ok=True)
        for file in ("model.bin", "source.spm", "target.spm"):
            (place / file).write_bytes(b"x")


def test_paragraphs_stay_as_they_were_and_numbers_are_kept(tmp_path):
    install(tmp_path, "en-es")
    translator = Translator(tmp_path, FakeEngine)
    seen = []
    text = "First sentence. Second one.\n\n12\nA new paragraph"
    out = translator.translate(text, "en", "es", progress=lambda d, t: seen.append((d, t)))
    assert out == ("[en-es] FIRST SENTENCE. [en-es] SECOND ONE.\n\n12\n[en-es] A NEW PARAGRAPH")
    assert seen[0] == (0, 3) and seen[-1] == (3, 3)


def test_through_spanish_both_models_are_used_in_order(tmp_path):
    install(tmp_path, "fr-es", "es-gl")
    out = Translator(tmp_path, FakeEngine).translate("Bonjour.", "fr", "gl")
    assert out == "[es-gl] [FR-ES] BONJOUR."


def test_a_model_of_several_languages_is_told_which_one(tmp_path):
    install(tmp_path, "en-ROMANCE")
    out = Translator(tmp_path, FakeEngine).translate("Hello.", "en", "pt")
    assert out == "[en-ROMANCE] >>pt<< HELLO."


def test_a_model_not_downloaded_or_no_way_is_an_error(tmp_path):
    translator = Translator(tmp_path, FakeEngine)
    with pytest.raises(TranslationError, match="not downloaded"):
        translator.translate("Hello there.", "en", "es")
    with pytest.raises(TranslationError):
        translator.translate("Hola.", "es", "es")


def test_it_can_be_stopped(tmp_path):
    install(tmp_path, "en-es")
    with pytest.raises(TranslationCancelled):
        Translator(tmp_path, FakeEngine).translate("One. Two.", "en", "es", cancelled=lambda: True)


def test_the_last_two_models_stay_loaded(tmp_path):
    install(tmp_path, "en-es", "fr-es", "de-es")
    FakeEngine.made = []
    translator = Translator(tmp_path, FakeEngine)
    for source in ("en", "fr", "en", "de", "en", "fr"):
        translator.translate("Text here.", source, "es")
    assert FakeEngine.made == ["en-es", "fr-es", "de-es", "fr-es"]
    translator.forget()
    translator.translate("Text here.", "en", "es")
    assert FakeEngine.made[-1] == "en-es"


# ---- the models on the computer ----------------------------------------------


def packed_model(extra: dict | None = None) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name in ("model.bin", "source.spm", "target.spm", "config.json"):
            archive.writestr(name, f"contents of {name}")
        for name, contents in (extra or {}).items():
            archive.writestr(name, contents)
    return data.getvalue()


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *details):
        self.close()


def published(data: bytes, name: str = "en-es") -> Model:
    return Model(name, "en", "es", len(data), hashlib.sha256(data).hexdigest())


def test_a_model_is_downloaded_checked_and_put_in_place(tmp_path):
    data = packed_model()
    model = published(data)
    asked = []

    def opener(url, timeout):
        asked.append(url)
        return Answer(data)

    seen = []
    translation.download(tmp_path, model, lambda r, t: seen.append((r, t)), opener=opener)
    assert asked == [translation.DOWNLOAD_PREFIX + "traduccion-en-es.zip"]
    assert asked[0].startswith("https://github.com/Lehendakari02/Papiro-PDF/releases/download/")
    assert translation.is_installed(tmp_path, model)
    assert seen[-1] == (len(data), len(data))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["en-es"]  # nothing left over
    [(found, size)] = [item for item in translation.installed(tmp_path) if item[0].name == "en-es"]
    assert size > 0
    translation.remove(tmp_path, found)
    assert not translation.is_installed(tmp_path, model)


def test_a_download_that_is_not_the_published_file_is_refused(tmp_path):
    data = packed_model()
    model = Model("en-es", "en", "es", len(data), "0" * 64)
    with pytest.raises(TranslationError):
        translation.download(tmp_path, model, opener=lambda url, timeout: Answer(data))
    assert not translation.is_installed(tmp_path, model)
    assert list(tmp_path.iterdir()) == []


def test_a_download_can_be_stopped(tmp_path):
    data = packed_model()
    with pytest.raises(TranslationCancelled):
        translation.download(
            tmp_path,
            published(data),
            cancelled=lambda: True,
            opener=lambda url, timeout: Answer(data),
        )
    assert list(tmp_path.iterdir()) == []


def test_a_package_with_folders_or_strange_names_is_refused(tmp_path):
    data = packed_model({"../fuera.txt": "x"})
    with pytest.raises(TranslationError):
        translation.download(tmp_path, published(data), opener=lambda u, t: Answer(data))
    assert not (tmp_path.parent / "fuera.txt").exists()
    assert list(tmp_path.iterdir()) == []


def test_a_model_not_published_is_not_downloaded(tmp_path):
    with pytest.raises(TranslationError):
        translation.download(tmp_path, Model("en-es", "en", "es"))


def test_leftovers_of_an_interrupted_download_are_cleared(tmp_path):
    (tmp_path / "descargas").mkdir()
    (tmp_path / "en-es.nuevo").mkdir()
    install(tmp_path, "fr-es")
    translation.tidy_downloads(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["fr-es"]


# ---- the real engine ---------------------------------------------------------

REAL_MODELS = os.environ.get("PAPIRO_PDF_MODELOS_TRADUCCION")


@pytest.mark.skipif(not REAL_MODELS, reason="no translation model at hand")
def test_the_real_model_translates_english_into_spanish():
    folder = Path(REAL_MODELS)
    model = MODELS[("en", "es")]
    assert translation.is_installed(folder, model)
    out = Translator(folder).translate(
        "The applicant must submit the signed form. Article 14 applies.\nSecond paragraph.",
        "en",
        "es",
    )
    lines = out.split("\n")
    assert len(lines) == 2
    assert "formulario" in lines[0].lower() and "14" in lines[0]
    assert detect_language(out) == "es"


def test_lines_of_one_paragraph_are_joined_before_translating():
    """Text read from a scan gives each line apart (found on Julen's PC,
    07/12/2026): a sentence cut in two goes back together; a new line that
    starts with a capital, or after a full stop, stays apart."""
    from app.core.translation import join_wrapped_lines

    scanned = (
        "BILL OF LADING\n"
        "Freight prepaid. The carrier shall not be liable for any loss or damage which\n"
        "occurs before the goods are loaded on board.\n"
        "Received in apparent good order and condi-\n"
        "tion, unless otherwise stated.\n"
        "\n"
        "Port of loading: Rotterdam."
    )
    assert join_wrapped_lines(scanned) == (
        "BILL OF LADING\n"
        "Freight prepaid. The carrier shall not be liable for any loss or damage which "
        "occurs before the goods are loaded on board.\n"
        "Received in apparent good order and condition, unless otherwise stated.\n"
        "\n"
        "Port of loading: Rotterdam."
    )


def test_specks_of_a_scan_do_not_cut_a_paragraph():
    """Found on Julen's PC with 1.3.0 (15/12/2026): «Reconocer texto» read a
    speck as a line «:» in the middle of a sentence, and a lone «z»."""
    from app.core.translation import join_wrapped_lines

    scanned = (
        "Ningún cañón podrá instalarse en la vía\n"
        ":\n"
        "pública sin autorización.\n"
        "z\n"
        "Artículo 5.\n"
        "Página 3"
    )
    assert join_wrapped_lines(scanned) == (
        "Ningún cañón podrá instalarse en la vía pública sin autorización.\nArtículo 5.\nPágina 3"
    )
