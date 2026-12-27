"""Tests for «Editar líneas y recuadros» in the window."""

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.core.page_shapes import BOX, LINE, NONE
from app.ui.features import search_features
from app.ui.main_window import Mode
from app.ui.pdf_view import RULES_TOOL


@pytest.fixture
def opened(window, tmp_path, wait_until):
    window.show_problem_dialogs = False
    path = tmp_path / "tabla.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=500)
        for y in (100, 130, 160):  # a table, its lines cell by cell
            page.draw_line((50, y), (150, y))
            page.draw_line((150, y), (250, y))
        for x in (50, 150, 250):
            page.draw_line((x, 100), (x, 160))
        page.draw_rect((60, 300, 200, 360), color=(0, 0, 0), fill=(0.8, 0.9, 1), width=1)
        page.insert_text((60, 120), "Renta", fontsize=12)
        doc.new_page(width=400, height=500)
        doc.save(path)
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["edit_shapes"].trigger()
    assert view.markup_tool == RULES_TOOL
    wait_until(lambda: view.shape_tool.of(0))
    return view, path


def place(view, x: float, y: float, page: int = 0) -> QPoint:
    zoom = view._render_zoom()
    return QPoint(
        view._to_units(view._page_left(page) + x * zoom),
        view._to_units(view._tops[page] - view._scroll_y() + y * zoom),
    )


def click(view, x: float, y: float, keys=Qt.KeyboardModifier.NoModifier, page: int = 0) -> None:
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, keys, pos=place(view, x, y, page))


def drag(view, start, end, keys=Qt.KeyboardModifier.NoModifier) -> None:
    here, there = place(view, *start), place(view, *end)
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, keys, pos=here)
    view.shape_tool.move((here + there) / 2, keys)
    view.viewport().grab()  # it is drawn while it goes
    view.shape_tool.move(there, keys)
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, keys, pos=there)


def settle(view, wait_until) -> None:
    wait_until(lambda: not view._changing and not view.saving)
    wait_until(lambda: view.shape_tool.of(0) is not None)


def picked(view) -> list:
    found = view.shape_tool.picked()
    return found[1] if found else []


def rounded(box) -> list[int]:
    return [round(value) for value in box]


def test_a_click_a_second_one_and_a_double_click(opened):
    view, _path = opened
    click(view, 100, 130)
    assert len(picked(view)) == 2, "the whole line, though it is in two bits"
    assert view.shape_tool.bar.isVisible() and not view.shape_tool.bar.fill_button.isVisible()
    click(view, 100, 130)
    assert [rounded(one.box) for one in picked(view)] == [[50, 130, 150, 130]]
    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=place(view, 100, 130))
    assert len(picked(view)) == 9, "the whole table"
    click(view, 300, 420)
    assert not picked(view) and not view.shape_tool.bar.isVisible()


def test_picked_several_with_keys_and_with_a_box(opened):
    view, _path = opened
    click(view, 100, 130)
    click(view, 100, 330, Qt.KeyboardModifier.ControlModifier)
    assert {one.kind for one in picked(view)} == {LINE, BOX}
    click(view, 100, 330, Qt.KeyboardModifier.ControlModifier)
    assert {one.kind for one in picked(view)} == {LINE}
    drag(view, (30, 80), (270, 180))
    assert len(picked(view)) == 9


def test_moved_stretched_painted_and_undone(window, opened, wait_until):
    view, path = opened
    click(view, 100, 330)
    drag(view, (100, 330), (140, 350))
    settle(view, wait_until)
    assert [rounded(one.box) for one in picked(view)] == [[100, 320, 240, 380]], "still picked"
    drag(view, (240, 380), (300, 400))  # its corner
    settle(view, wait_until)
    assert [rounded(one.box) for one in picked(view)] == [[100, 320, 300, 400]]
    view.shape_tool.bar.fill_chosen.emit((1.0, 0.92, 0.4))
    settle(view, wait_until)
    view.shape_tool.bar.line_chosen.emit(NONE)
    settle(view, wait_until)
    (box,) = picked(view)
    assert box.fill == pytest.approx((1.0, 0.92, 0.4)) and not box.stroked
    assert view.modified and view.breaks_signatures
    for _ in range(4):
        assert view.undo()
        settle(view, wait_until)
    box = next(one for one in view.shape_tool.of(0) if one.kind == BOX)
    assert rounded(box.box) == [60, 300, 200, 360] and box.stroked
    for _ in range(4):
        assert view.redo()
        settle(view, wait_until)
    assert window.save_document()
    settle(view, wait_until)
    with pymupdf.open(path) as doc:
        assert "Renta" in doc[0].get_text()
        assert any(rounded(one["rect"]) == [100, 320, 300, 400] for one in doc[0].get_drawings())


def test_a_line_from_its_end_and_with_the_keys(opened, wait_until):
    view, _path = opened
    click(view, 200, 160)
    drag(view, (250, 160), (300, 175))
    settle(view, wait_until)
    boxes = sorted(rounded(one.box) for one in picked(view))
    assert boxes[0][0] == 50 and boxes[-1][2] == 300, "longer"
    assert {box[1] for box in boxes} == {160}, "and as level as it was"
    QTest.keyClick(view, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    settle(view, wait_until)
    assert {rounded(one.box)[1] for one in picked(view)} == {170}
    QTest.keyClick(view, Qt.Key.Key_Delete)
    settle(view, wait_until)
    assert not picked(view)
    assert not any(rounded(one.box)[1] > 165 for one in view.shape_tool.of(0) if one.level)


def test_width_and_the_right_button(opened, wait_until):
    view, _path = opened
    click(view, 100, 100)
    view.shape_tool.bar.width_chosen.emit(3.0)
    settle(view, wait_until)
    assert {one.width for one in picked(view)} == {3.0}
    assert view.shape_tool.bar.width_box.currentData() == 3.0
    menu = view.context_menu(place(view, 100, 330))
    assert [one.kind for one in picked(view)] == [BOX]
    names = [action.text() for action in menu.actions()]
    assert "Quitar de la página" in names and "Color de dentro" in names


def test_a_page_without_lines_says_so(window, opened, wait_until):
    view, _path = opened
    view.scroll_to_page(1)
    wait_until(lambda: view.shape_tool.of(1) == [])
    click(view, 200, 60, page=1)
    assert "no hay líneas" in window.statusBar().currentMessage()


def test_esc_lets_go_first_and_then_leaves(window, opened):
    view, _path = opened
    click(view, 100, 130)
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not picked(view) and view.markup_tool == RULES_TOOL
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view.markup_tool == ""
    assert not view.shape_tool.bar.isVisible()


@pytest.mark.parametrize("words", ["borrar una línea", "color de fondo", "quitar recuadro"])
def test_it_is_found_with_everyday_words(words):
    assert "edit_shapes" in [feature.id for feature in search_features(words)][:4]
