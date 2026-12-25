"""Tests for following links to webs and pages, and for "Volver" (task H.1)."""

import sys

import pymupdf
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest

WEB = pymupdf.Rect(72, 120, 400, 150)
INSIDE = pymupdf.Rect(72, 200, 400, 230)
PROGRAM = pymupdf.Rect(72, 280, 400, 310)


@pytest.fixture
def view(window, tmp_path, wait_until):
    path = tmp_path / "enlaces.pdf"
    with pymupdf.open() as doc:
        for number in range(1, 9):
            doc.new_page().insert_text((72, 100), f"Página {number}", fontsize=20)
        page = doc[0]
        for box, words in ((WEB, "una web"), (INSIDE, "capítulo 4"), (PROGRAM, "programa")):
            page.insert_text((box.x0, box.y1 - 8), words, fontsize=18)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": WEB, "uri": "https://www.boe.es"})
        page.insert_link(
            {"kind": pymupdf.LINK_GOTO, "from": INSIDE, "page": 3, "to": pymupdf.Point(0, 300)}
        )
        page.insert_link({"kind": pymupdf.LINK_URI, "from": PROGRAM, "uri": "file:///C:/a.exe"})
        doc.save(path)
    window.show_problem_dialogs = False
    window.opened = []
    window.open_web_address = lambda address: window.opened.append(address) or True
    window.resize(1200, 900)
    assert window.open_document(path)
    shown = window.pdf_view
    wait_until(lambda: 0 in shown._texts and len(shown.page_links_of(0)) == 3)
    return shown


def place_of(view, box) -> QPoint:
    """A point of the window over a link of the first page."""
    wanted = box.x0 + 20, (box.y0 + box.y1) / 2
    for y in range(0, view.viewport().height(), 4):
        for x in range(0, view.viewport().width(), 8):
            point = view._point_on_page(QPoint(x, y))
            if (
                point
                and point[0] == 0
                and all(abs(is_at - at) < 8 for is_at, at in zip(point[1:], wanted, strict=True))
            ):
                return QPoint(x, y)
    raise AssertionError("not in sight")


def click(view, box) -> None:
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=place_of(view, box))


def test_a_click_on_a_web_opens_the_browser(window, view):
    QTest.mouseMove(view.viewport(), place_of(view, WEB))
    view._update_pointer(place_of(view, WEB))
    assert view.viewport().cursor().shape() == Qt.CursorShape.PointingHandCursor
    click(view, WEB)
    assert window.opened == ["https://www.boe.es"]
    assert not view.can_go_back and window.back_button.isHidden()


def test_a_program_is_never_opened_and_it_says_why(window, view):
    click(view, PROGRAM)
    assert window.opened == []
    assert "por seguridad" in window.statusBar().currentMessage()


def test_dragging_over_a_link_selects_its_words(window, view):
    start = place_of(view, WEB)
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(view.viewport(), start + QPoint(40, 0))
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=start + QPoint(40, 0))
    assert view.has_selection and window.opened == []


def test_a_link_goes_to_its_page_and_volver_comes_back(window, view):
    view.verticalScrollBar().setValue(30)
    click(view, INSIDE)
    assert view.current_page == 3 and view._place_now()[1] > 200
    assert not window.back_button.isHidden()
    window.back_button.click()
    assert view.verticalScrollBar().value() == pytest.approx(30, abs=1)
    assert window.back_button.isHidden() and view.can_go_forward
    window.go_forward_action.trigger()
    assert view.current_page == 3
    QTest.mouseClick(view.viewport(), Qt.MouseButton.BackButton, pos=QPoint(50, 50))
    assert view.verticalScrollBar().value() == pytest.approx(30, abs=1)


def test_other_jumps_are_remembered_too(window, view):
    window.page_box.edit.setText("6")
    window.page_box._go()
    assert view.current_page == 5
    window.page_box.edit.setText("8")
    window.page_box._go()
    assert window.go_back() and view.current_page == 5
    assert window.go_back() and view.current_page == 0
    assert not window.go_back()
    assert "ningún salto" in window.statusBar().currentMessage()


def test_going_through_the_results_of_a_search_is_one_jump(window, view, wait_until):
    window.search_panel.box.setText("Página")
    panel = window.search_panel
    wait_until(lambda: len(panel.hits) == 8)
    for _ in range(5):
        panel.go_next()
    assert view.current_page >= 3
    assert view.go_back()
    assert view.current_page == 0 and not view.can_go_back


def test_the_place_is_kept_after_deleting_pages(window, view, wait_until):
    view.scroll_to_page(7)
    view.remember_place()
    view.scroll_to_page(0)
    assert view.delete_pages([5, 6, 7])
    wait_until(lambda: view.page_count == 5)
    assert view.go_back()


def test_each_document_has_its_own_places(window, view, sample):
    click(view, INSIDE)
    assert window.open_document(sample("boe.pdf"))
    assert window.back_button.isHidden()
    window.document_tabs.setCurrentIndex(0)
    assert not window.back_button.isHidden()


def test_alt_and_an_arrow_still_moves_pages_in_the_thumbnails(window, view, qt_app):
    keys = window.go_back_action.shortcut()
    assert keys.toString() == ("Ctrl+[" if sys.platform == "darwin" else "Alt+Left")
    thumbnails = window.side_panel.thumbnails
    asked = QKeyEvent(
        QEvent.Type.ShortcutOverride, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier
    )
    asked.ignore()
    qt_app.sendEvent(thumbnails, asked)
    assert asked.isAccepted(), "the list takes the key before the window does"
