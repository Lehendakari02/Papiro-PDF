"""Tests for «Ver solo el texto», «Desplazamiento automático» and «Contar
palabras» in the window (task V.15)."""

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest

from app.core.commands import HIGHLIGHT
from app.ui import auto_scroll, text_only
from app.ui.features import Mode
from app.ui.theme import Paper

LEFT = "La columna izquierda cuenta el principio de la historia con todo detalle. " * 6
RIGHT = "La columna derecha cuenta el final y se lee después de la otra. " * 6


def two_columns(path, pages=6, scanned=()):
    doc = pymupdf.open()
    for number in range(pages):
        page = doc.new_page()
        if number in scanned:
            picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 400))
            picture.clear_with(200)
            page.insert_image(page.rect, pixmap=picture)
            continue
        page.insert_text((72, 80), f"Tema {number + 1}", fontsize=20)
        for box, text in (((72, 120, 285, 500), LEFT), ((310, 120, 523, 500), RIGHT)):
            assert page.insert_textbox(pymupdf.Rect(box), text, fontsize=11) >= 0
    doc.save(path)
    doc.close()
    return path


@pytest.fixture
def view(window, tmp_path, wait_until):
    window.resize(900, 600)
    assert window.open_document(two_columns(tmp_path / "Apuntes.pdf"))
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    return window.pdf_view


@pytest.fixture
def text(window, view, wait_until):
    window.feature_actions["only_text"].trigger()
    found = view.text_only
    wait_until(lambda: found.blocks and found._goal is None and found._waiting < 0)
    return found


def paragraphs(found):
    return [passage.text for _page, passage in found.blocks if passage is not None]


def choose(found, words):
    """Select some words of the text, as with the mouse."""
    whole = found.text.document().toPlainText()
    cursor = found.text.textCursor()
    start = whole.index(words)
    cursor.setPosition(start)
    cursor.setPosition(start + len(words), QTextCursor.MoveMode.KeepAnchor)
    found.text.setTextCursor(cursor)


# ---- only the text ---------------------------------------------------------------------


def test_two_columns_are_read_in_one_with_big_letters(window, view, text):
    assert text.isVisible() and window.feature_actions["only_text"].isChecked()
    title, left, right = paragraphs(text)[:3]
    assert title == "Tema 1"
    assert left == LEFT.strip() and right == RIGHT.strip()
    assert text.scale == text_only.DEFAULT_SCALE == view.zoom
    size = text.text.document().findBlockByNumber(2).charFormat().fontPointSize()
    assert size == pytest.approx(18)
    # In one column that fits: never sideways.
    assert text.text.horizontalScrollBar().maximum() == 0
    assert not view.modified


def test_the_size_and_the_letter_are_remembered(window, view, text, wait_until):
    text.bigger.click()
    bigger = view.zoom
    assert bigger > text_only.DEFAULT_SCALE and text.scale == bigger
    text.serif_button.click()
    text.back_button.click()
    assert view.text_only is None and not window.feature_actions["only_text"].isChecked()
    assert view.zoom != bigger  # the pages keep their own size
    window.feature_actions["only_text"].trigger()
    assert view.text_only.scale == pytest.approx(bigger, abs=0.001)
    assert view.text_only.font_kind == text_only.SERIF
    view.fit_width()  # there is no width to fit: the usual size
    assert view.text_only.scale == text_only.DEFAULT_SCALE


def test_the_colours_of_reading(window, view, text):
    text.paper_buttons[Paper.NIGHT].click()
    assert window.paper is Paper.NIGHT
    assert text_only.COLOURS[Paper.NIGHT][0] in text.text.styleSheet()
    window.set_paper(Paper.SEPIA)
    assert text.paper_buttons[Paper.SEPIA].isChecked()
    window.set_paper(Paper.WHITE)


def test_the_text_and_the_pages_go_together(window, view, text, wait_until):
    view.scroll_to_page(3)
    wait_until(lambda: text._goal is None and text.place() and text.place()[0] == 3)
    bar = text.text.verticalScrollBar()

    def to_the_end():  # (more is written as one goes down)
        bar.setValue(bar.maximum())
        return text.is_whole_below and view.current_page >= 4

    wait_until(to_the_end)
    here = view.current_page
    QTest.keyClick(text.text, Qt.Key.Key_Escape)
    assert view.text_only is None and view.current_page == here


def test_what_is_selected_and_marked_here_is_in_the_pdf(window, view, text, wait_until):
    choose(text, "columna derecha")
    (first, start), (last, stop) = view.selection()
    assert first == last == 0
    assert "".join(view._texts[0].chars[start:stop]) == "columna derecha"
    view.mark_selection(HIGHLIGHT)
    wait_until(lambda: any(item.kind == HIGHLIGHT for item in view.drawings_of(0)))
    wait_until(lambda: text._painted)
    assert text._painted[0].cursor.selectedText() == "columna derecha"
    # And what is selected on the pages is selected here.
    view.select((0, start), (0, start + 7))
    assert text.text.textCursor().selectedText() == "columna"
    view.undo()
    wait_until(lambda: not text._painted)


def test_what_works_on_the_pages_goes_back_to_them(window, view, text):
    window.feature_actions["highlight"].trigger()  # this one works here too
    assert view.text_only is not None
    window.feature_actions["note"].trigger()
    assert view.text_only is None and view.markup_tool == "note"
    window.feature_actions["only_text"].trigger()
    assert view.text_only is not None and not view.markup_tool
    window.set_mode(Mode.ORGANIZE)
    assert view.text_only is None
    window.feature_actions["only_text"].trigger()
    assert view.text_only is not None and window._mode is Mode.READ


def test_a_scanned_page_says_so(window, tmp_path, wait_until):
    window.open_document(two_columns(tmp_path / "mixto.pdf", 3, scanned=(1,)))
    view = window.pdf_view
    window.feature_actions["only_text"].trigger()
    found = view.text_only
    wait_until(lambda: found.last == 2)
    assert "Página 2: es una imagen, no tiene texto" in found.text.document().toPlainText()
    assert not found.empty.isVisible()


def test_a_document_of_only_pictures_explains_it(window, tmp_path, wait_until):
    window.open_document(two_columns(tmp_path / "fotos.pdf", 2, scanned=(0, 1)))
    window.feature_actions["only_text"].trigger()
    found = window.pdf_view.text_only
    wait_until(lambda: found.empty.isVisible())
    assert "Reconocer texto" in found.empty.text() and not found.text.isVisible()


def test_nothing_open_nothing_happens(window):
    for feature in ("only_text", "auto_scroll", "word_count"):
        window.feature_actions[feature].trigger()
        assert "Abre primero un documento" in window.statusBar().currentMessage()
    assert not window.feature_actions["only_text"].isChecked()
    assert not window.feature_actions["auto_scroll"].isChecked()


# ---- scrolling by itself -----------------------------------------------------------------


def test_the_document_goes_down_and_space_stops_it(window, view, wait_until):
    bar = window.auto_scroll_bar
    window.feature_actions["auto_scroll"].trigger()
    assert bar.isVisible() and bar.moving
    assert window.feature_actions["auto_scroll"].isChecked()
    bar.slider.setValue(auto_scroll.FASTEST)
    start = view.verticalScrollBar().value()
    wait_until(lambda: view.verticalScrollBar().value() > start + 20)
    QTest.keyClick(view, Qt.Key.Key_Space)
    assert not bar.moving
    there = view.verticalScrollBar().value()
    QTest.qWait(100)
    assert view.verticalScrollBar().value() == there
    QTest.keyClick(view, Qt.Key.Key_Space)
    assert bar.moving
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not bar.is_open and not bar.moving
    assert not window.feature_actions["auto_scroll"].isChecked()
    assert window.settings.get(auto_scroll.SPEED_SETTING) == auto_scroll.FASTEST
    # Space is again the one that goes to the next page.
    QTest.keyClick(view, Qt.Key.Key_Space)
    assert view.verticalScrollBar().value() > there


def test_it_moves_the_text_too_and_stops_at_the_end(window, view, text, wait_until):
    bar = window.auto_scroll_bar
    bar.slider.setValue(auto_scroll.FASTEST)
    window.feature_actions["auto_scroll"].trigger()
    moved = text.text.verticalScrollBar()
    start = moved.value()
    wait_until(lambda: moved.value() > start + 20)
    QTest.keyClick(text.text, Qt.Key.Key_Escape)  # first this; then, the text
    assert not bar.is_open and view.text_only is not None
    view.close_text_only()
    window.feature_actions["auto_scroll"].trigger()
    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
    wait_until(lambda: not bar.moving)
    assert bar.is_open
    assert window.statusBar().currentMessage() == "Has llegado al final del documento."


def test_every_speed_is_faster_than_the_one_before():
    speeds = [
        auto_scroll.points_a_second(speed)
        for speed in range(auto_scroll.SLOWEST, auto_scroll.FASTEST + 1)
    ]
    assert speeds == sorted(set(speeds))


def test_closing_the_document_stops_it(window, view):
    window.feature_actions["auto_scroll"].trigger()
    window._close_page(window.documents[0])
    assert not window.auto_scroll_bar.is_open and not window.auto_scroll_bar.moving


# ---- counting words --------------------------------------------------------------------------


def test_the_words_of_the_selection_the_page_and_the_document(window, view, wait_until):
    window.feature_actions["word_count"].trigger()
    dialog = window.word_count_dialog
    a_page = 2 + len(LEFT.split()) + len(RIGHT.split())
    wait_until(lambda: dialog.counts.get("page") and dialog.counts.get("document"))
    assert dialog.counts["page"].words == a_page
    assert dialog.counts["document"].words == 6 * a_page
    assert dialog.cells["selection"][0].text() == "–"
    assert dialog.cells["page"][0].text() == str(a_page)
    view.select((0, 0), (0, len("Tema 1")))
    wait_until(lambda: dialog.cells["selection"][0].text() == "2")
    view.scroll_to_page(2)
    wait_until(lambda: dialog.page_title.text() == "Página 3" and dialog.counts["page"])
    window.feature_actions["word_count"].trigger()
    assert window.word_count_dialog is dialog  # the same window
    window._close_page(window.documents[0])
    assert window.word_count_dialog is None


def test_the_three_are_found_in_more_than_one_place(window, view):
    reading = window.mode_toolbars[Mode.READ].widgetForAction(
        window.feature_actions["reading_mode"]
    )
    for feature in ("only_text", "auto_scroll", "word_count"):
        assert window.feature_actions[feature] in reading.menu().actions()
    more = window.group_actions["more_study"].menu().actions()
    assert window.feature_actions["only_text"] in more
    assert window.feature_actions["word_count"] in more


def test_the_menu_of_the_text(window, view, text):
    names = [action.text() for action in text.context_menu(QPoint(200, 60)).actions()]
    assert "Leer en voz alta desde aquí" in names
    assert "Contar palabras…" in names and "Volver a las páginas" in names
