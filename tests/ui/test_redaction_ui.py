"""Tests for «Tapar datos» in the window: dragging a box, the selected text and
«Buscar y tapar datos», with Deshacer, saving and the warning."""

import shutil

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.core.personal_data import CARD, ID, PHONE, TEXT
from app.ui.main_window import COVER_WARNING_SETTING, DATA_KINDS_SETTING, Mode
from app.ui.pdf_view import REDACT_TOOL

WORD = "Constitución"


@pytest.fixture
def opened(window, sample, tmp_path, wait_until):
    window.show_problem_dialogs = False
    window.cover_warning_answer = True

    def open_it(name="boe.pdf"):
        path = tmp_path / name
        shutil.copy(sample(name), path)
        assert window.open_document(path)
        view = window.pdf_view
        wait_until(lambda: 0 in view.cached_pages())
        return view, path

    return open_it


def place(view, page: int, x: float, y: float) -> QPoint:
    """Where a point of a page is in the window."""
    zoom = view._render_zoom()
    return QPoint(
        view._to_units(view._page_left(page) + x * zoom),
        view._to_units(view._tops[page] - view._scroll_y() + y * zoom),
    )


def settle(view, wait_until) -> None:
    wait_until(lambda: not view._changing and not view.saving)


def saved_text(path, page=0) -> str:
    with pymupdf.open(path) as doc:
        return doc[page].get_text()


def word_box(path, page=0):
    with pymupdf.open(path) as doc:
        rect = doc[page].search_for(WORD)[0]
        return (rect.x0, rect.y0, rect.x1, rect.y1)


def test_dragging_a_box_covers_what_is_under_it(window, opened, wait_until):
    view, path = opened()
    x0, y0, x1, y1 = word_box(path)
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["redact"].trigger()
    assert view.markup_tool == REDACT_TOOL
    assert window.feature_actions["redact"].isChecked()
    start = place(view, 0, x0 - 2, y0 - 2)
    end = place(view, 0, x1 + 2, y1 + 2)
    viewport = view.viewport()
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(viewport, (start + end) / 2)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    settle(view, wait_until)
    assert view.breaks_signatures
    assert window.save_document()
    settle(view, wait_until)
    assert WORD not in saved_text(path)
    assert view.markup_tool == REDACT_TOOL, "it stays in hand for the next box"


def test_a_click_covers_nothing(window, opened, wait_until):
    view, path = opened()
    window.cover_data()
    point = place(view, 0, 100, 100)
    QTest.mouseClick(
        view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point
    )
    settle(view, wait_until)
    assert not view.can_undo


def test_the_selected_text_and_undoing_it(window, opened, wait_until):
    view, path = opened()
    wait_until(lambda: 0 in view._texts)
    text = view._texts[0]
    start = "".join(text.chars).index(WORD)
    view.select((0, start), (0, start + len(WORD)))
    assert window.cover_data()
    settle(view, wait_until)
    assert not view.has_selection
    assert view.undo()
    settle(view, wait_until)
    assert view.redo()
    settle(view, wait_until)
    window.save_document()
    settle(view, wait_until)
    assert WORD not in saved_text(path)


def test_the_warning_comes_once_and_can_be_cancelled(window, opened):
    view, _path = opened()
    window.cover_warning_answer = False
    assert not window.cover_data()
    assert view.markup_tool != REDACT_TOOL
    window.cover_warning_answer = True
    assert window.cover_data()
    view.set_markup_tool("")
    window.cover_warning_answer = False  # not asked again in this document
    assert window.cover_data()


def test_the_warning_can_be_left_off(window, opened):
    view, _path = opened()
    window.settings.set(COVER_WARNING_SETTING, False)
    window.cover_warning_answer = False  # would cancel if it were asked
    assert window.cover_data()
    assert view.markup_tool == REDACT_TOOL


def test_pressing_the_button_again_leaves_the_box(window, opened):
    view, _path = opened()
    window.cover_data()
    window.feature_actions["redact"].trigger()
    assert view.markup_tool == ""
    assert not window.feature_actions["redact"].isChecked()


# ---- «Buscar y tapar datos» (task V.6) ------------------------------------


@pytest.fixture
def letter(window, tmp_path, wait_until):
    """A document with data of several kinds, one of them twice, open with the panel."""
    window.show_problem_dialogs = False
    window.cover_warning_answer = True
    path = tmp_path / "carta.pdf"
    with pymupdf.open() as doc:
        first = doc.new_page()
        first.insert_text((72, 100), "Yo, Ana Gil, con DNI 12345678Z y tel. 612 345 678,")
        first.insert_text((72, 120), "autorizo a Luis, con DNI 87654321A, a recogerlo.")
        doc.new_page().insert_text((72, 100), "Firmado: Ana Gil, DNI 12.345.678-Z.")
        doc.save(path)
    assert window.open_document(path)
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    window.feature_actions["find_data"].trigger()
    panel = window.current_document.data_panel
    assert panel.isVisible()
    wait_until(lambda: not panel._searching)
    return window.pdf_view, panel, path


def rows(panel) -> dict[str, tuple[Qt.CheckState, list[str]]]:
    """{kind: (its tick, the first line of what it holds)}"""
    found = {}
    for number in range(panel.tree.topLevelItemCount()):
        top = panel.tree.topLevelItem(number)
        held = [top.child(at).text(0).splitlines()[0] for at in range(top.childCount())]
        found[top.data(0, Qt.ItemDataRole.UserRole + 1)] = (top.checkState(0), held)
    return found


def test_the_data_are_listed_by_kind_and_the_doubts_apart(letter):
    view, panel, _path = letter
    checked, unchecked = Qt.CheckState.Checked, Qt.CheckState.Unchecked
    assert rows(panel) == {
        ID: (checked, ["12345678Z"]),  # the same one twice: a single row
        PHONE: (checked, ["612 345 678"]),
        "doubts": (unchecked, ["87654321A"]),
    }
    assert "(3)" in panel.cover_button.text()
    assert {page: len(marks) for page, marks in view.search_marks().items()} == {0: 2, 1: 1}
    assert not view.modified, "nothing is covered by looking"


def test_covering_what_is_ticked_at_once(letter, window, wait_until):
    view, panel, path = letter
    phones = panel.tree.topLevelItem(1)
    phones.setCheckState(0, Qt.CheckState.Unchecked)
    assert len(panel.ticked()) == 2
    window.show()
    panel.box.setFocus()
    panel.cover_button.click()
    wait_until(view.hasFocus)  # Ctrl+Z is for the page
    settle(view, wait_until)
    wait_until(lambda: not panel._searching and not panel._covering)
    assert set(rows(panel)) == {PHONE, "doubts"}
    assert "2" in panel.outcome.text()
    assert not panel.cover_button.isEnabled(), "the telephone is still without its tick"
    assert view.undo()
    settle(view, wait_until)
    wait_until(lambda: ID in rows(panel))
    assert view.redo()
    settle(view, wait_until)
    window.save_document()
    settle(view, wait_until)
    assert "12345678Z" not in saved_text(path) and "612 345 678" in saved_text(path)
    assert "12.345.678" not in saved_text(path, 1)


def test_a_kind_without_its_tick_is_remembered(letter, window, wait_until):
    _view, panel, _path = letter
    panel.tree.topLevelItem(1).setCheckState(0, Qt.CheckState.Unchecked)
    assert window.settings.get(DATA_KINDS_SETTING) == [PHONE]
    panel.close_panel()
    window.feature_actions["find_data"].trigger()
    wait_until(lambda: not panel._searching)
    assert rows(panel)[PHONE][0] == Qt.CheckState.Unchecked
    panel.tree.topLevelItem(1).setCheckState(0, Qt.CheckState.Checked)
    assert window.settings.get(DATA_KINDS_SETTING) == []


def test_one_of_several_places_can_be_left(letter, wait_until):
    _view, panel, _path = letter
    same = panel.tree.topLevelItem(0).child(0)
    assert same.childCount() == 2
    same.child(1).setCheckState(0, Qt.CheckState.Unchecked)
    assert same.checkState(0) == Qt.CheckState.PartiallyChecked
    assert panel.tree.topLevelItem(0).checkState(0) == Qt.CheckState.PartiallyChecked
    assert [hit.page for hit in panel.ticked() if hit.kind == ID] == [0]


def test_a_doubt_can_be_ticked(letter):
    _view, panel, _path = letter
    doubt = panel.tree.topLevelItem(2).child(0)
    assert "letra no cuadra" in doubt.text(0)
    doubt.setCheckState(0, Qt.CheckState.Checked)
    assert len(panel.ticked()) == 4


def test_a_name_typed_is_found_too(letter, wait_until):
    _view, panel, _path = letter
    panel.box.setText("ana gil")
    panel.search_now()
    wait_until(lambda: not panel._searching)
    assert rows(panel)[TEXT] == (Qt.CheckState.Checked, ["Ana Gil"])
    assert len(panel.ticked()) == 5


def test_choosing_a_row_goes_to_its_page(letter, wait_until):
    view, panel, _path = letter
    second = panel.tree.topLevelItem(0).child(0).child(1)
    panel.tree.setCurrentItem(second)
    assert view._current_mark.page == 1


def test_the_search_and_this_panel_take_turns(letter, window):
    view, panel, _path = letter
    window.show_search()
    assert window.search_panel.isVisible() and not panel.isVisible()
    window.show_data_panel()
    assert panel.isVisible() and not window.search_panel.isVisible()
    panel.close_panel()
    assert not panel.isVisible() and not view.search_marks()


def test_cancelling_the_warning_covers_nothing(letter, window, wait_until):
    view, panel, _path = letter
    window.cover_warning_answer = False
    panel.cover_button.click()
    settle(view, wait_until)
    assert not view.modified and panel.cover_button.isEnabled()


def test_what_is_written_meanwhile_is_found(letter, wait_until):
    view, panel, _path = letter
    assert view.put_text_box(1, 100, 300, "Tarjeta 4111 1111 1111 1111")
    settle(view, wait_until)
    wait_until(lambda: CARD in rows(panel))


def test_scanned_pages_are_said(window, opened, wait_until):
    view, _path = opened("escaneado.pdf")
    window.show_data_panel()
    panel = window.current_document.data_panel
    wait_until(lambda: view.scanned_known and not panel._searching)
    assert "3" in panel.scanned.text() and panel.recognise_button.isVisible()
    assert not panel.cover_button.isEnabled()
