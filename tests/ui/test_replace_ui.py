"""Tests for «Buscar y reemplazar» in the window (task H.5)."""

import pymupdf
import pytest

from app.ui.features import search_features


@pytest.fixture
def contract(window, tmp_path, wait_until):
    path = tmp_path / "contrato.pdf"
    with pymupdf.open() as doc:
        for _ in range(2):
            doc.new_page().insert_textbox(
                (72, 80, 420, 300),
                "Lo firma Juan Pérez en Bilbao. El trabajador, Juan Pérez, recibe el sueldo "
                "acordado cada mes, y la empresa se lo paga a Juan Pérez sin retraso.",
                fontsize=11,
            )
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    return window, path


def look_for(window, wait_until, query, new):
    window.show_replace()
    panel = window.search_panel
    panel.box.setText(query)
    panel.replace_box.setText(new)
    panel.search_now()
    wait_until(lambda: panel.hits and not panel._searching)
    return panel


def settled(window, wait_until):
    view, panel = window.pdf_view, window.search_panel
    wait_until(lambda: not view._changing and panel._replacing is None and not panel._searching)


def said(path_or_doc) -> str:
    with pymupdf.open(path_or_doc) as doc:
        return " ".join(" ".join(page.get_text().split()) for page in doc)


def test_everything_is_replaced_saved_and_undone_at_once(contract, wait_until):
    window, path = contract
    panel = look_for(window, wait_until, "juan pérez", "María Fernández")
    assert panel.replace_part.isVisible() and len(panel.hits) == 6
    assert panel.replace_all()
    assert not panel.replace_all()  # one at a time
    settled(window, wait_until)
    assert "6 sitios cambiados." in panel.outcome.text() and panel.outcome.isVisible()
    assert not panel.hits and "6 sitios" in window.statusBar().currentMessage()
    window.save_document()
    wait_until(lambda: not window.pdf_view.saving and not window.pdf_view.modified)
    assert said(path).count("María Fernández") == 6 and "Juan" not in said(path)
    window.pdf_view.undo()
    settled(window, wait_until)
    window.save_document()
    wait_until(lambda: not window.pdf_view.saving and not window.pdf_view.modified)
    assert said(path).count("Juan Pérez") == 6


def test_one_by_one_and_skipping_one(contract, wait_until):
    window, path = contract
    panel = look_for(window, wait_until, "Juan Pérez", "Juan Pérez García")
    assert panel.current == 0
    assert panel.replace_one()
    settled(window, wait_until)
    assert panel.current == 1  # the next one, not the text just put
    panel.go_next()
    assert panel.replace_one()
    settled(window, wait_until)
    assert panel.hits[panel.current].page == 1
    window.save_document()
    wait_until(lambda: not window.pdf_view.saving and not window.pdf_view.modified)
    text = said(path)
    assert text.count("García") == 2
    assert "trabajador, Juan Pérez, recibe" in text and "a Juan Pérez García sin" in text


def test_a_failed_change_leaves_the_panel_ready(contract, wait_until):
    window, _ = contract
    panel = look_for(window, wait_until, "Juan Pérez", "Luis")
    panel._replacing = True
    window.pdf_view.edit_failed.emit("replace:not_there")
    assert panel._replacing is None and panel.replace_all_button.isEnabled()
    assert "no está en el documento" in window.statusBar().currentMessage()


def test_many_places_are_said_before(contract, wait_until, monkeypatch):
    window, _ = contract
    monkeypatch.setattr("app.ui.search_panel.MANY_PLACES", 3)
    panel = look_for(window, wait_until, "Juan Pérez", "Luis")
    panel.many_answer = False
    assert not panel.replace_all() and not window.pdf_view._changing


def test_the_approximate_search_does_not_replace(contract, wait_until):
    window, _ = contract
    panel = look_for(window, wait_until, "Juan Pérez", "Luis")
    panel.approximate.setChecked(True)
    assert not panel.replace_button.isEnabled() and not panel.replace_part.isVisible()
    window.show_replace()  # asked for again: the usual search
    assert not panel.approximate.isChecked() and panel.replace_part.isVisible()


@pytest.mark.parametrize("words", ["reemplazar", "buscar y reemplazar", "sustituir una palabra"])
def test_it_is_found_with_everyday_words(words):
    assert search_features(words)[0].id == "replace"
