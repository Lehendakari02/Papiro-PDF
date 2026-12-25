"""Tests for passing a marker over a scanned page (task H.7)."""

import shutil

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.core.commands import HIGHLIGHT, UNDERLINE


def place(view, page, x, y) -> QPoint:
    zoom = view._render_zoom()
    return QPoint(
        view._to_units(view._page_left(page) + x * zoom),
        view._to_units(view._tops[page] - view._scroll_y() + y * zoom),
    )


def drag(view, start, stop, keys=Qt.KeyboardModifier.NoModifier):
    area = view.viewport()
    first, last = place(view, 0, *start), place(view, 0, *stop)
    QTest.mousePress(area, Qt.MouseButton.LeftButton, keys, first)
    QTest.mouseMove(area, (first + last) / 2)
    QTest.mouseMove(area, last)
    QTest.mouseRelease(area, Qt.MouseButton.LeftButton, keys, last)


@pytest.fixture
def opened(window, sample, tmp_path, wait_until):
    def open_it(name):
        window.show_problem_dialogs = False
        path = tmp_path / name
        shutil.copy(sample(name), path)
        assert window.open_document(path)
        view = window.pdf_view
        wait_until(lambda: 0 in view.cached_pages() and 0 in view._texts)
        return view, path

    return open_it


def marks(view):
    return [item for item in view.drawings_of(0) if item.ours]


def test_the_marker_marks_the_lines_of_a_scan(window, opened, wait_until):
    view, path = opened("escaneado.pdf")
    view.set_markup_tool(HIGHLIGHT)
    drag(view, (75, 199), (400, 191))
    wait_until(lambda: marks(view))
    assert marks(view)[0].kind == HIGHLIGHT and marks(view)[0].slants
    assert "Reconocer texto" in window.statusBar().currentMessage()
    assert view.markup_tool == HIGHLIGHT, "it stays in the hand"
    QTest.mouseClick(
        view.viewport(), Qt.MouseButton.LeftButton, pos=place(view, 0, 200, 196)
    )  # a click on it picks it, to change its colour
    assert view.picked_item() == marks(view)[0]
    window.save_document()
    wait_until(lambda: not view.saving)
    with pymupdf.open(path) as doc:
        assert [annotation.type[1] for annotation in doc[0].annots()] == ["Highlight"]
    assert view.undo()
    wait_until(lambda: not marks(view))


def test_a_click_alone_marks_nothing(opened, wait_until):
    view, _path = opened("escaneado.pdf")
    view.set_markup_tool(UNDERLINE)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=place(view, 0, 300, 600))
    assert not view._changing and view._sketch is None


def test_on_a_page_with_text_ctrl_marks_a_zone(opened, wait_until):
    view, _path = opened("factura.pdf")
    view.set_markup_tool(HIGHLIGHT)
    drag(view, (60, 500), (200, 560), Qt.KeyboardModifier.ControlModifier)
    wait_until(lambda: marks(view))
