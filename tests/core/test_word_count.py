"""Tests for «Contar palabras» (task V.15)."""

from app.core.word_count import Count, count


def test_words_letters_and_paragraphs():
    found = count("Este es  el contrato.\n\nLa renta: 750,50 €\n")
    assert found.words == 7  # the euro sign alone is not a word
    assert found.letters == len("Este es el contrato.") + len("La renta: 750,50 €")
    assert found.letters_alone == found.letters - 6
    assert found.paragraphs == 2


def test_what_is_not_writing_is_not_a_word():
    assert count("• Preámbulo . . . . . . . 3").words == 2
    assert count("bien-estar 12/03/2026 l'aigua").words == 3


def test_nothing_written():
    assert count(" \n ") == Count()
    assert count("").minutes == 0


def test_the_time_it_takes_to_read():
    assert count("palabra").minutes == 1
    assert count("palabra " * 2300).minutes == 10
