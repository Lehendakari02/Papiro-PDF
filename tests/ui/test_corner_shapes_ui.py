# ruff: noqa: F401, F811 (the fixture "opened" comes from the other drawing tests)
"""Tests for the shapes drawn corner by corner, the callout and the wavy
underline in the window (task V.9)."""

import os

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.core import arrange, notes
from app.core.commands import SQUIGGLY, UNDERLINE
from app.core.drawing import BOX, CLOUD, POLYGON, POLYLINE, SHAPE_TOOL
from app.core.notes import CALLOUT, TEXT_BOX
from app.ui.features import Mode
from tests.ui.test_drawing_ui import (
    LEFT,
    NO_KEYS,
    drag,
    in_file,
    near,
    opened,
    place,
    save,
    settle,
)

SHOTS = os.environ.get("PAPIRO_SHOTS")


def shot(window, view, name: str) -> None:
    """A picture to look at by eye, only when asked for."""
    if SHOTS:
        view.viewport().repaint()
        window.grab().save(f"{SHOTS}/{name}.png")


def click(view, x: float, y: float, keys=NO_KEYS) -> None:
    QTest.mouseMove(view.viewport(), place(view, 0, x, y))
    QTest.mouseClick(view.viewport(), LEFT, keys, place(view, 0, x, y))


def double(view, x: float, y: float) -> None:
    click(view, x, y)
    QTest.mouseDClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, x, y))


def take(window, shape: str):
    window.set_mode(Mode.STUDY)
    window.shape_actions[shape].trigger()
    return window.pdf_view


def only(view, wait_until):
    settle(view, wait_until)
    (found,) = view.drawings_of(0)
    return found


def corners(view, wait_until):
    return only(view, wait_until).order().points


# ---- drawing ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("shape", "in_pdf"), [(POLYLINE, "PolyLine"), (POLYGON, "Polygon"), (CLOUD, "Polygon")]
)
def test_clicks_put_corners_and_a_double_click_ends(window, opened, wait_until, shape, in_pdf):
    _, path = opened()
    view = take(window, shape)
    assert view.markup_tool == SHAPE_TOOL and "doble clic" in window.statusBar().currentMessage()
    click(view, 100, 100)
    click(view, 260, 120)
    click(view, 240, 260)
    QTest.mouseMove(view.viewport(), place(view, 0, 130, 280))
    shot(window, view, f"half_{shape}")
    assert view.path_tool.active and not view._changing, "nothing is put until it ends"
    double(view, 120, 240)
    assert not view.path_tool.active
    shape_put = only(view, wait_until)
    assert shape_put.kind == shape
    points = shape_put.order().points
    assert len(points) == 4
    wanted = ((100, 100), (260, 120), (240, 260), (120, 240))
    assert all(near(one, other) for one, other in zip(points, wanted, strict=True))
    assert view.picked_item() == shape_put, "it stays picked, to adjust it"
    shot(window, view, f"put_{shape}")
    save(window, wait_until)
    assert in_file(path) == [in_pdf]


def test_a_click_on_the_first_corner_closes_a_polygon(window, opened, wait_until):
    opened()
    view = take(window, POLYGON)
    for x, y in ((100, 100), (200, 100), (200, 200)):
        click(view, x, y)
    click(view, 101, 101)
    assert len(corners(view, wait_until)) == 3


def test_intro_ends_and_backspace_takes_a_corner_away(window, opened, wait_until):
    opened()
    view = take(window, POLYLINE)
    for x, y in ((100, 100), (200, 100), (200, 200)):
        click(view, x, y)
    QTest.keyClick(view, Qt.Key.Key_Backspace)
    QTest.keyClick(view, Qt.Key.Key_Return)
    points = corners(view, wait_until)
    assert len(points) == 2 and near(points[1], (200, 100))


def test_undo_takes_corners_away_before_anything_else(window, opened, wait_until):
    opened()
    view = take(window, BOX)
    drag(view, 0, (300, 300), (360, 360))
    settle(view, wait_until)
    window.shape_actions[POLYLINE].trigger()
    click(view, 100, 100)
    click(view, 200, 100)
    assert window.undo_action.isEnabled()
    window.undo()
    assert len(view.path_tool.points) == 1
    window.undo()
    assert not view.path_tool.active
    settle(view, wait_until)
    assert len(view.drawings_of(0)) == 1, "the box is still there"


def test_escape_drops_it_and_keeps_the_tool(window, opened, wait_until):
    opened()
    view = take(window, CLOUD)
    for x, y in ((100, 100), (200, 100), (200, 200)):
        click(view, x, y)
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not view.path_tool.active and view.markup_tool == SHAPE_TOOL
    settle(view, wait_until)
    assert view.drawings_of(0) == []


def test_dragging_a_cloud_goes_round_a_zone(window, opened, wait_until):
    opened()
    view = take(window, CLOUD)
    drag(view, 0, (100, 100), (150, 130), (300, 220))
    assert not view.path_tool.active
    order = only(view, wait_until).order()
    assert near(arrange.bounds(order), (100, 100, 300, 220))
    assert len(arrange.handles(order)) == 4
    # By a corner of its frame, it is stretched.
    drag(view, 0, (300, 220), (340, 260))
    assert near(arrange.bounds(only(view, wait_until).order()), (100, 100, 340, 260), 2)
    shot(window, view, "cloud_dragged")


def test_dragging_a_polygon_starts_with_that_side(window, opened, wait_until):
    opened()
    view = take(window, POLYGON)
    drag(view, 0, (100, 100), (150, 110), (200, 100))
    assert len(view.path_tool.points) == 2
    double(view, 150, 200)
    assert len(corners(view, wait_until)) == 3


def test_shift_keeps_the_stretches_straight(window, opened, wait_until):
    opened()
    view = take(window, POLYLINE)
    click(view, 100, 100)
    click(view, 200, 106, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(view, Qt.Key.Key_Return)
    points = corners(view, wait_until)
    assert points[1][1] == pytest.approx(points[0][1], abs=0.1)


def test_changing_the_tool_or_saving_keeps_what_was_drawn(window, opened, wait_until):
    _, path = opened()
    view = take(window, POLYGON)
    for x, y in ((100, 100), (200, 100), (200, 200)):
        click(view, x, y)
    window.shape_actions[POLYLINE].trigger()
    settle(view, wait_until)
    assert [item.kind for item in view.drawings_of(0)] == [POLYGON]
    click(view, 300, 300)
    click(view, 400, 300)
    save(window, wait_until)
    assert in_file(path) == ["Polygon", "PolyLine"]
    click(view, 100, 500)  # one corner is nothing yet
    window.use_writing_tool("draw")
    settle(view, wait_until)
    assert len(view.drawings_of(0)) == 2


def test_the_right_button_ends_it_too(window, opened, wait_until):
    opened()
    view = take(window, POLYLINE)
    click(view, 100, 100)
    where = place(view, 0, 200, 200)
    menu = view.context_menu(where)
    assert not menu.actions()[0].isEnabled(), "one corner is not a line"
    click(view, 200, 100)
    menu = view.context_menu(where)
    assert [a.text() for a in menu.actions()] == [
        "Terminar la forma",
        "Quitar el último punto",
        "Dejarlo sin poner",
    ]
    menu.actions()[0].trigger()
    assert len(corners(view, wait_until)) == 2


def test_with_the_view_turned_it_lands_where_it_is_seen(window, opened, wait_until):
    opened()
    view = take(window, POLYLINE)
    view.set_rotation(90)
    wait_until(lambda: 0 in view.cached_pages())
    spots = [QPoint(250, 200), QPoint(330, 260)]
    wanted = [view._page_point(spot)[1:] for spot in spots]
    for spot in spots:
        QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, spot)
    QTest.keyClick(view, Qt.Key.Key_Return)
    points = corners(view, wait_until)
    assert all(near(a, b) for a, b in zip(points, wanted, strict=True))


# ---- changing it ---------------------------------------------------------------------


@pytest.fixture
def polygon(window, opened, wait_until):
    opened()
    view = take(window, POLYGON)
    for x, y in ((100, 100), (300, 100)):
        click(view, x, y)
    double(view, 200, 260)
    settle(view, wait_until)
    window.use_writing_tool(SHAPE_TOOL)  # put down: nothing in hand
    assert view.markup_tool == ""
    click(view, 200, 100)  # on its line
    assert view.picked_item() is not None
    return view


def test_a_corner_is_dragged(polygon, wait_until):
    drag(polygon, 0, (300, 100), (320, 110), (350, 130))
    points = corners(polygon, wait_until)
    assert near(points[1], (350, 130)) and near(points[0], (100, 100)) and len(points) == 3


def test_the_middle_of_a_side_dragged_makes_a_corner(window, polygon, wait_until):
    shot(window, polygon, "picked_polygon")
    drag(polygon, 0, (200, 100), (200, 80), (200, 60))
    points = corners(polygon, wait_until)
    assert len(points) == 4 and near(points[1], (200, 60))
    polygon.undo()
    assert len(corners(polygon, wait_until)) == 3


def test_it_moves_whole_and_comes_back(polygon, wait_until):
    drag(polygon, 0, (130, 100), (140, 120), (150, 130))
    assert near(corners(polygon, wait_until)[0], (120, 130))
    polygon.undo()
    assert near(corners(polygon, wait_until)[0], (100, 100))
    polygon.redo()
    assert near(corners(polygon, wait_until)[0], (120, 130))


def test_the_right_button_adds_and_takes_corners(polygon, wait_until):
    def named(where, name):
        menu = polygon.context_menu(place(polygon, 0, *where))
        return next((a for a in menu.actions() if a.text() == name), None)

    assert named((300, 100), "Quitar este punto") is None, "a triangle needs its three corners"
    named((160, 100), "Añadir un punto aquí").trigger()
    points = corners(polygon, wait_until)
    assert len(points) == 4 and near(points[1], (160, 100))
    named((160, 100), "Quitar este punto").trigger()
    assert len(corners(polygon, wait_until)) == 3


def test_it_is_duplicated_coloured_and_removed(polygon, wait_until):
    assert polygon.recolor_picked((0.13, 0.39, 0.85))
    assert near(only(polygon, wait_until).color, (0.13, 0.39, 0.85), 0.01)
    assert polygon.duplicate_picked()
    settle(polygon, wait_until)
    assert len(polygon.drawings_of(0)) == 2
    QTest.keyClick(polygon, Qt.Key.Key_Delete)
    settle(polygon, wait_until)
    assert len(polygon.drawings_of(0)) == 1


# ---- the callout -------------------------------------------------------------------------


@pytest.fixture
def callout(window, opened, wait_until):
    """A callout just written, the tool still in hand."""
    _, path = opened()
    window.set_mode(Mode.STUDY)
    window.feature_actions["callout"].trigger()
    view = window.pdf_view
    assert view.markup_tool == CALLOUT and window.feature_actions["callout"].isChecked()
    spots = [place(view, 0, *point) for point in ((120, 300), (200, 240), (300, 200))]
    QTest.mousePress(view.viewport(), LEFT, NO_KEYS, spots[0])
    for spot in spots[1:]:
        QTest.mouseMove(view.viewport(), spot)
    shot(window, view, "callout_dragging")
    QTest.mouseRelease(view.viewport(), LEFT, NO_KEYS, spots[-1])
    editor = view.note_panel
    assert editor is not None
    QTest.keyClicks(editor.edit, "Falta la firma aqui")
    shot(window, view, "callout_writing")
    editor.save()
    settle(view, wait_until)
    view.path_of_test = path
    return view


def the_callout(view, wait_until):
    settle(view, wait_until)
    (note,) = view.notes_of(0)
    return note


def test_a_callout_points_where_the_drag_started(window, callout, wait_until):
    note = the_callout(callout, wait_until)
    assert note.kind == TEXT_BOX and note.text == "Falta la firma aqui"
    assert near(note.tip, (120, 300))
    assert note.rect[0] <= 300 <= note.rect[2] + 40 and note.rect[1] <= 200 <= note.rect[3]
    wait_until(lambda: not callout._settling)
    shot(window, callout, "callout_put")
    save(window, wait_until)
    with pymupdf.open(callout.path_of_test) as doc:
        page = doc[0]
        (made,) = page.annots()
        assert doc.xref_get_key(made.xref, "IT")[1] == "/FreeTextCallout"


def test_moving_a_callout_leaves_its_tip(callout, wait_until):
    note = the_callout(callout, wait_until)
    x, y = (note.rect[0] + note.rect[2]) / 2, (note.rect[1] + note.rect[3]) / 2
    drag(callout, 0, (x, y), (x + 20, y + 20), (x + 60, y + 90))
    moved = the_callout(callout, wait_until)
    assert near(moved.tip, note.tip)
    assert near(moved.rect[:2], (note.rect[0] + 60, note.rect[1] + 90))


def test_the_tip_is_dragged_on_its_own(window, callout, wait_until):
    note = the_callout(callout, wait_until)
    x, y = (note.rect[0] + note.rect[2]) / 2, (note.rect[1] + note.rect[3]) / 2
    click(callout, x, y)
    assert callout.picked_item() is not None
    shot(window, callout, "callout_picked")
    drag(callout, 0, (120, 300), (130, 320), (150, 400))
    moved = the_callout(callout, wait_until)
    assert near(moved.tip, (150, 400)) and near(moved.rect, note.rect, 0.1)


def test_a_callout_is_opened_to_write_and_keeps_its_arrow(callout, wait_until):
    note = the_callout(callout, wait_until)
    x, y = (note.rect[0] + note.rect[2]) / 2, (note.rect[1] + note.rect[3]) / 2
    QTest.mouseDClick(callout.viewport(), LEFT, NO_KEYS, place(callout, 0, x, y))
    editor = callout.note_panel
    assert editor.text == note.text
    editor.edit.setPlainText("Ya esta")
    editor.save()
    after = the_callout(callout, wait_until)
    assert after.text == "Ya esta" and near(after.tip, note.tip)
    callout.undo()
    assert the_callout(callout, wait_until).text == note.text


def test_a_click_puts_the_text_beside(window, opened, wait_until):
    opened()
    window.feature_actions["callout"].trigger()
    view = window.pdf_view
    click(view, 200, 300)
    QTest.keyClicks(view.note_panel.edit, "Aqui")
    # The next click keeps this one and starts another.
    click(view, 550, 40)
    first = view.note_panel
    assert first is not None
    first.cancel()
    note = the_callout(view, wait_until)
    assert near(note.tip, (200, 300)) and note.rect[3] < 300


def test_the_colour_of_a_picked_callout_is_the_one_of_its_line(callout, wait_until):
    note = the_callout(callout, wait_until)
    callout.pick(note)
    assert callout.recolor_picked((0.13, 0.39, 0.85))
    after = the_callout(callout, wait_until)
    assert near(after.line_color, (0.13, 0.39, 0.85), 0.01) and after.color == note.color


def test_a_text_gets_an_arrow_with_the_right_button(window, opened, wait_until):
    view, _ = opened()
    assert view.put_text_box(0, 200, 200, "Mira esto")
    note = the_callout(view, wait_until)
    where = place(view, 0, note.rect[0] + 10, note.rect[1] + 8)

    def named(name):
        return next(a for a in view.context_menu(where).actions() if a.text() == name)

    named("Ponerle una flecha").trigger()
    after = the_callout(view, wait_until)
    assert after.tip is not None and near(after.rect, note.rect, 0.1)
    named("Quitar la flecha y el recuadro").trigger()
    assert the_callout(view, wait_until).tip is None


def test_a_callout_from_the_right_button_of_the_page(window, opened, wait_until):
    view, _ = opened()
    menu = view.context_menu(place(view, 0, 200, 700 / 2))
    next(a for a in menu.actions() if a.text() == "Poner aquí un globo con flecha").trigger()
    QTest.keyClicks(view.note_panel.edit, "Esto")
    view.note_panel.save()
    assert near(the_callout(view, wait_until).tip, (200, 350))


def test_on_a_turned_view_the_callout_is_written_in_the_panel(window, opened, wait_until):
    view, _ = opened()
    view.set_rotation(90)
    wait_until(lambda: 0 in view.cached_pages())
    window.feature_actions["callout"].trigger()
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, QPoint(300, 250))
    tip = view._page_point(QPoint(300, 250))[1:]
    view.note_panel.saved.emit("Girado")
    view.close_note_panel()
    assert near(the_callout(view, wait_until).tip, tip)


# ---- the wavy underline ------------------------------------------------------------------


def test_the_wavy_underline_marks_with_the_colour_of_the_straight_one(window, opened, wait_until):
    view, path = opened()
    window.set_mode(Mode.STUDY)
    window.set_marker_color(UNDERLINE, (0.13, 0.39, 0.85))
    window.feature_actions["squiggly"].trigger()
    assert view.markup_tool == SQUIGGLY and window.feature_actions["squiggly"].isChecked()
    wait_until(lambda: 0 in view._texts)
    letters = view._texts[0]
    view.select((0, 0), (0, 12))
    assert view.mark_selection(SQUIGGLY) and letters is not None
    mark = only(view, wait_until)
    assert mark.kind == SQUIGGLY and near(mark.color, (0.13, 0.39, 0.85), 0.01)
    # Another colour for the underline does not change the wavy one in hand.
    window.set_marker_color(UNDERLINE, (0.85, 0.15, 0.15))
    assert view.markup_tool == SQUIGGLY
    save(window, wait_until)
    assert in_file(path) == ["Squiggly"]


def test_words_of_ones_own_text_are_underlined_wavy(window, opened, wait_until):
    view, _ = opened()
    window.use_writing_tool(TEXT_BOX)
    click(view, 200, 200)
    editor = view.note_panel
    QTest.keyClicks(editor.edit, "una falta")
    editor.edit.selectAll()
    editor.mark_buttons[SQUIGGLY].click()
    shot(window, view, "writing_wavy")
    assert [mark.kind for mark in editor.marks] == [SQUIGGLY]
    editor.save()
    note = the_callout(view, wait_until)
    assert note.marks[0].kind == SQUIGGLY and isinstance(note.order(), notes.AddTextBox)
