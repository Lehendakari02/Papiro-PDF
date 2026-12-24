"""Requests in everyday words (task H.2)."""

from app.core.plain_words import CLOSE, EXACT, fit, most_of

SMALL = frozenset(["de", "a", "el", "la", "un", "pdf", "como"])


def test_the_very_words_of_a_request_are_exact():
    assert fit("Firmar PDF", "abrir; firmar pdf", SMALL) == EXACT
    assert fit("¿firmar pdf?", "firmar pdf", SMALL) == EXACT


def test_the_order_tells_one_way_of_converting_from_the_other():
    assert fit("jpg a pdf", "jpg a pdf", SMALL) == EXACT
    assert fit("jpg a pdf", "pdf a jpg", SMALL) == CLOSE


def test_small_words_and_endings_do_not_count():
    assert fit("como firmo un contrato", "firmar contrato", SMALL) == CLOSE
    assert fit("borrar las hojas", "borrar hoja", SMALL | {"las"}) == CLOSE
    assert fit("firm", "firmar contrato", SMALL) == CLOSE  # half written


def test_every_word_must_be_in_the_same_request():
    assert fit("firmar foto", "firmar contrato; borrar foto", SMALL) is None
    assert fit("firmar zzz", "firmar contrato", SMALL) is None


def test_the_enye_is_not_an_n():
    assert fit("contrasena", "contraseña", SMALL) is None
    assert fit("contraseña", "contraseña", SMALL) == EXACT


def test_one_or_two_letters_are_not_a_request():
    assert fit("a", "a mano", SMALL) is None
    assert fit("", "firmar", SMALL) is None
    assert fit("¿?", "firmar", SMALL) is None


def test_a_long_request_can_lose_a_word_but_not_the_first():
    assert most_of("firmar un contrato de trabajo", SMALL) == ["firmar contrato", "firmar trabajo"]
    assert most_of("firmar zzz", SMALL) == []
