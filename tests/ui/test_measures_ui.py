# ruff: noqa: F811 (the fixture "plan" is used by its name)
"""Tests for «Medir» in the window: the tool, the scale, the panel (task V.5)."""

import os

import pymupdf
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from app.core import measures
from app.core.drawing import AREA, DISTANCE, PERIMETER
from app.core.measures import PAPER, new_scale
from app.ui.features import Mode
from app.ui.measure_tool import MEASURE_TOOL, Asked
from app.ui.scale_dialog import KNOWN, NONE, WRITTEN, ScaleChoice, ScaleDialog
from app.ui.side_panel import Tab
from tests.ui.test_drawing_ui import LEFT, NO_KEYS, in_file, near, place, save, settle

SHOTS = os.environ.get("PAPIRO_SHOTS")
FIFTY = new_scale(50)
# The walls of the plan: a house of 8,82 × 7,06 m at 1:50.
HOUSE = (100, 100, 600, 500)


def draw_plan(path, pages=1, rotation=0):
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page(width=842, height=595)
        page.draw_rect(HOUSE, width=3)
        page.draw_line((350, 100), (350, 500), width=2)
        page.draw_line((100, 300), (600, 300), width=2)
        page.insert_text((620, 560), "Planta baja. Escala 1:50", fontsize=14)
        page.set_rotation(rotation)
    doc.save(path)
    doc.close()
    return path


def shot(window, name: str) -> None:
    """A picture to look at by eye, only when asked for."""
    if SHOTS:
        QTest.qWait(80)
        window.grab().save(f"{SHOTS}/{name}.png")


@pytest.fixture
def open_plan(window, wait_until, tmp_path):
    window.resize(1280, 860)
    window.asked = []

    def open_it(**how):
        path = draw_plan(tmp_path / "plano.pdf", **how)
        assert window.open_document(path)
        view = window.pdf_view
        wait_until(lambda: 0 in view.cached_pages() and 0 in view._notes)
        window.set_mode(Mode.STUDY)
        return view, path

    return open_it


def answering(window, choice) -> None:
    """The scale dialog answers this: a scale, or what a function does to it."""

    def answer(dialog):
        window.asked.append(dialog)
        if callable(choice):
            choice(dialog)
            return dialog.choice
        return ScaleChoice(choice, False, True) if choice is not None else None

    window.run_scale_dialog = answer


def take(window, wait_until, kind=DISTANCE, scale=FIFTY):
    """The tool in hand, the page with a scale and its lines read."""
    view = window.pdf_view
    if scale is not None:
        view.measure_tool.set_scale(scale, [0])
        settle(view, wait_until)
    window.measure(kind)
    view.measure_tool.want_lines(0)
    if view.measure_tool.snapping:
        wait_until(lambda: view.measure_tool._lines.get(0) is not None)
    return view


def click(view, x: float, y: float, keys=NO_KEYS) -> None:
    QTest.mouseMove(view.viewport(), place(view, 0, x, y))
    QTest.mouseClick(view.viewport(), LEFT, keys, place(view, 0, x, y))


def double(view, x: float, y: float) -> None:
    click(view, x, y)
    QTest.mouseDClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, x, y))


def measured(view, wait_until) -> list:
    settle(view, wait_until)
    return [one for one in view.drawings_of(0) if one.measure is not None]


def middle(view, item):
    """The middle of the number of a measure."""
    xs, ys = zip(*item.measure.label, strict=True)
    return sum(xs) / 4, sum(ys) / 4


# ---- measuring -----------------------------------------------------------------


def test_the_first_measure_asks_for_the_scale_and_is_put(window, open_plan, wait_until):
    view, path = open_plan()
    answering(window, FIFTY)
    window.feature_actions["measure"].trigger()
    assert view.markup_tool == MEASURE_TOOL and window.side_panel.tab is Tab.MEASURES
    view.measure_tool.want_lines(0)
    wait_until(lambda: view.measure_tool._lines.get(0) is not None)
    click(view, 102, 97)
    click(view, 597, 102)
    wait_until(lambda: window.asked)
    assert window.asked[0]._length == pytest.approx(500, abs=0.1), "it stuck to the corners"
    (one,) = measured(view, wait_until)
    assert one.measure.text == "8,82 m" and near(one.strokes[0][1], (600, 100), 0.1)
    assert view.measure_tool.scale_at(0) == FIFTY
    assert view.picked_item() is None, "the next one may start at the same corner"
    save(window, wait_until)
    assert in_file(path) == ["Line"]
    with pymupdf.open(path) as doc:
        assert measures.page_scales(doc, 0)[0].scale == FIFTY


def test_refusing_the_scale_puts_nothing(window, open_plan, wait_until):
    view, _ = open_plan()
    answering(window, None)
    window.measure(DISTANCE)
    click(view, 200, 200)
    click(view, 300, 200)
    wait_until(lambda: window.asked)
    assert measured(view, wait_until) == [] and not view.modified


def test_an_area_and_a_perimeter_are_measured_corner_by_corner(window, open_plan, wait_until):
    view, _ = open_plan()
    take(window, wait_until, AREA)
    for x, y in ((101, 101), (349, 102), (351, 298)):
        click(view, x, y)
    QTest.mouseMove(view.viewport(), place(view, 0, 103, 299))
    assert view.measure_tool.being_drawn().text.endswith("m²")
    shot(window, "measure_half_drawn")
    double(view, 102, 299)
    (room,) = measured(view, wait_until)
    assert room.kind == AREA and len(room.strokes[0]) == 4
    assert room.measure.text == "15,56 m²"
    window.measure(PERIMETER)
    for x, y in ((350, 300), (600, 300), (600, 500), (350, 500)):
        click(view, x, y)
    click(view, 351, 301)  # back to the first corner: all the way round
    around = measured(view, wait_until)[-1]
    assert around.kind == PERIMETER and len(around.strokes[0]) == 5
    assert around.strokes[0][0] == pytest.approx(around.strokes[0][-1])


def test_the_scale_comes_from_something_known(window, open_plan, wait_until):
    view, _ = open_plan()

    def goes_to_measure(dialog):
        dialog._go_and_measure()

    answering(window, goes_to_measure)
    window.ask_scale()
    tool = view.measure_tool
    assert tool.calibrating and view.markup_tool == MEASURE_TOOL
    tool.want_lines(0)
    wait_until(lambda: tool._lines.get(0) is not None)

    def says_it(dialog):
        assert dialog.way == KNOWN
        dialog.real_box.setText("8,82")
        dialog._show()
        dialog._accept()

    answering(window, says_it)
    window.asked.clear()
    click(view, 100, 100)
    click(view, 600, 100)
    wait_until(lambda: window.asked)
    assert measured(view, wait_until) == [], "it was only to know the scale"
    assert tool.scale_at(0).ratio == pytest.approx(50, rel=0.001) and not tool.calibrating


def test_a_new_scale_changes_the_measures_already_put(window, open_plan, wait_until):
    view, _ = open_plan()
    take(window, wait_until)
    click(view, 100, 100)
    click(view, 600, 100)
    assert measured(view, wait_until)[0].measure.text == "8,82 m"
    answering(window, new_scale(100))
    assert window.ask_scale()
    assert measured(view, wait_until)[0].measure.text == "17,64 m"
    view.undo()
    settle(view, wait_until)
    assert measured(view, wait_until)[0].measure.text == "8,82 m"
    assert view.measure_tool.scale_at(0) == FIFTY


def test_sticking_to_the_lines_can_be_turned_off(window, open_plan, wait_until):
    view, _ = open_plan()
    take(window, wait_until)
    QTest.mouseMove(view.viewport(), place(view, 0, 104, 103))
    assert view.measure_tool.aim[2] == "end"
    shot(window, "measure_sticks")
    window.side_panel.measures.snap_box.click()
    assert not view.measure_tool.snapping
    click(view, 104, 103)
    click(view, 304, 103)
    (one,) = measured(view, wait_until)
    assert near(one.strokes[0][0], (104, 103), 1.2)


def test_ctrl_leaves_the_pointer_free(window, open_plan, wait_until):
    view, _ = open_plan()
    take(window, wait_until)
    click(view, 104, 104, Qt.KeyboardModifier.ControlModifier)
    click(view, 304, 104, Qt.KeyboardModifier.ControlModifier)
    (one,) = measured(view, wait_until)
    assert near(one.strokes[0][0], (104, 104), 1.2)


# ---- changing them ---------------------------------------------------------------


def test_its_number_picks_it_and_its_corners_change_it(window, open_plan, wait_until):
    view, _ = open_plan()
    take(window, wait_until)
    click(view, 100, 100)
    click(view, 350, 100)
    (one,) = measured(view, wait_until)
    click(view, *middle(view, one))
    assert view.picked_item() == one
    start, end = place(view, 0, 350, 100), place(view, 0, 598, 102)
    QTest.mousePress(view.viewport(), LEFT, NO_KEYS, start)
    QTest.mouseMove(view.viewport(), (start + end) / 2)
    QTest.mouseMove(view.viewport(), end)
    QTest.mouseRelease(view.viewport(), LEFT, NO_KEYS, end)
    (one,) = measured(view, wait_until)
    assert one.measure.text == "8,82 m", "the corner stuck to the wall and it was read again"
    view.move_picked(0, 30)
    (one,) = measured(view, wait_until)
    assert one.measure.text == "8,82 m" and near(one.strokes[0][0], (100, 130), 0.1)
    view.recolor_picked((0.13, 0.39, 0.85))
    settle(view, wait_until)
    assert view.measure_tool.color == (0.13, 0.39, 0.85), "the next ones are like it"
    view.remove_picked()
    assert measured(view, wait_until) == []
    for _ in range(4):
        view.undo()
        settle(view, wait_until)
    assert measured(view, wait_until)[0].measure.text == "4,41 m"


def test_without_the_tool_it_is_moved_like_any_shape(window, open_plan, wait_until):
    view, _ = open_plan()
    take(window, wait_until, AREA)
    for x, y in ((350, 300), (600, 300), (600, 500)):
        click(view, x, y)
    double(view, 350, 500)
    settle(view, wait_until)
    window.measure()  # put down
    assert view.markup_tool == ""
    start, end = place(view, 0, 400, 330), place(view, 0, 420, 350)
    QTest.mousePress(view.viewport(), LEFT, NO_KEYS, start)
    QTest.mouseMove(view.viewport(), (start + end) / 2)
    QTest.mouseMove(view.viewport(), end)
    QTest.mouseRelease(view.viewport(), LEFT, NO_KEYS, end)
    (one,) = measured(view, wait_until)
    assert near(one.strokes[0][0], (370, 320)) and one.measure.text == "15,56 m²"


def test_the_right_button_offers_what_can_be_done(window, open_plan, wait_until):
    view, _ = open_plan()
    take(window, wait_until, AREA)
    for x, y in ((350, 300), (600, 300), (600, 500)):
        click(view, x, y)
    menu = view.context_menu(place(view, 0, 500, 400))
    assert "Terminar la medida" in [action.text() for action in menu.actions()]
    double(view, 350, 500)
    measured(view, wait_until)
    window.measure()
    menu = view.context_menu(place(view, 0, 475, 300))
    names = {action.text(): action for action in menu.actions()}
    assert {
        "Ponerle nombre…",
        "Número más grande",
        "Añadir un punto aquí",
        "Borrar la medida",
    } <= set(names)
    before = measured(view, wait_until)[0].measure.size
    names["Número más grande"].trigger()
    assert measured(view, wait_until)[0].measure.size > before


def test_a_double_click_gives_it_a_name(window, open_plan, wait_until):
    view, _ = open_plan()
    take(window, wait_until, AREA)
    for x, y in ((350, 300), (600, 300), (600, 500)):
        click(view, x, y)
    double(view, 350, 500)
    (room,) = measured(view, wait_until)
    window.ask_measure_name = lambda current: "  Salón "
    QTest.mouseDClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, *middle(view, room)))
    (room,) = measured(view, wait_until)
    assert room.measure.title == "Salón"
    window.measure()
    window.ask_measure_name = lambda current: current + " grande"
    QTest.mouseDClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 400, 330))
    assert measured(view, wait_until)[0].measure.title == "Salón grande"


def test_backspace_and_escape_while_measuring(window, open_plan, wait_until):
    view, _ = open_plan()
    take(window, wait_until, AREA)
    click(view, 200, 200)
    click(view, 250, 200)
    QTest.keyClick(view, Qt.Key.Key_Backspace)
    assert len(view.path_tool.points) == 1
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not view.path_tool.active and view.markup_tool == MEASURE_TOOL
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view.markup_tool == ""


def test_putting_the_tool_down_half_way_asks_nothing(window, open_plan, wait_until):
    view, _ = open_plan()
    answering(window, FIFTY)
    window.measure(AREA)
    for x, y in ((200, 200), (300, 200), (300, 280)):
        click(view, x, y)
    view.set_markup_tool("")
    settle(view, wait_until)
    QApplication.processEvents()
    assert not window.asked and measured(view, wait_until) == []


def test_a_turned_page_measures_the_same(window, open_plan, wait_until):
    view, _ = open_plan(rotation=90)
    take(window, wait_until)
    x0, y0 = 595 - 100, 100  # the corner of the house, on the page as it is seen
    click(view, x0, y0)
    click(view, x0, y0 + 500)
    (one,) = measured(view, wait_until)
    assert one.measure.text == "8,82 m"
    shot(window, "measure_turned")


# ---- the panel ---------------------------------------------------------------------


def some_measures(window, view, wait_until):
    take(window, wait_until)
    click(view, 100, 100)
    click(view, 350, 100)
    window.measure(AREA)
    for x, y in ((100, 100), (350, 100), (350, 300)):
        click(view, x, y)
    double(view, 100, 300)
    for x, y in ((350, 300), (600, 300), (600, 500)):
        click(view, x, y)
    double(view, 350, 500)
    settle(view, wait_until)
    panel = window.side_panel.measures
    wait_until(lambda: len(panel.entries) == 3)
    return panel


def test_the_panel_lists_them_and_adds_them_up(window, open_plan, wait_until):
    view, _ = open_plan()
    panel = some_measures(window, view, wait_until)
    assert panel.total_label.text().split("\n") == [
        "Suman todas:",
        "Distancias: 4,41 m",
        "Superficies: 31,11 m²",
    ]
    assert "escala 1:50" in panel.scale_label.text()
    shot(window, "measure_panel")
    for row, item in enumerate(panel.list.item(n) for n in range(3)):
        item.setSelected(panel.entries[row].measure.kind == AREA)
    assert panel.total_label.text().startswith("Suman las 2 elegidas:")
    for n in range(3):
        panel.list.item(n).setSelected(False)
    panel.copy_list()
    rows = [row.split("\t") for row in QApplication.clipboard().text().split("\n")]
    assert len(rows) == 4 and ["1", "Superficie", "", "15,56", "m²", "15,88"] in rows


def test_the_panel_names_goes_to_and_removes(window, open_plan, wait_until):
    view, _ = open_plan()
    panel = some_measures(window, view, wait_until)
    window.ask_measure_name = lambda current: "Fachada"
    line = next(n for n in range(3) if panel.entries[n].measure.kind == DISTANCE)
    panel._name(panel.list.item(line))
    wait_until(lambda: any(entry.measure.title == "Fachada" for entry in panel.entries))
    line = next(n for n in range(3) if panel.entries[n].measure.title == "Fachada")
    item = panel.list.item(line)
    item.setSelected(True)
    panel._go(item)
    wait_until(lambda: view.picked_item() is not None)
    assert view.picked_item().measure.title == "Fachada"
    panel._remove()
    wait_until(lambda: len(panel.entries) == 2)
    view.undo()
    wait_until(lambda: len(panel.entries) == 3)


def test_the_tab_is_only_there_when_it_is_of_use(window, open_plan, wait_until):
    view, _ = open_plan()
    window.show_side_panel(Tab.THUMBNAILS)
    tab = window.side_panel.tab_buttons[Tab.MEASURES]
    assert not tab.isVisible()
    window.measure()
    assert tab.isVisible() and window.side_panel.tab is Tab.MEASURES
    window.measure()
    window.show_side_panel(Tab.THUMBNAILS)
    assert not tab.isVisible()


def test_how_it_measures_is_remembered(window, open_plan, wait_until):
    view, _ = open_plan()
    window.measure(AREA)
    view.measure_tool.set_snapping(False)
    assert window.settings.get("medir/como")["kind"] == AREA
    other = type("View", (), {"measure_tool": type(view.measure_tool)(view)})
    window._give_measuring(other)
    assert other.measure_tool.kind == AREA and not other.measure_tool.snapping


# ---- the scale dialog -----------------------------------------------------------------


def test_the_dialog_reads_the_scale_as_it_is_written(qt_app):
    dialog = ScaleDialog((842, 1191), 3, 100.0)
    assert dialog.way == WRITTEN and "A3" in dialog.paper_label.text()
    for text, ratio in (("1:75", 75), ("1/200", 200), ("50", 50), ("2:1", 0.5)):
        dialog.ratio_box.setCurrentText(text)
        assert dialog.scale().ratio == ratio
    dialog.ratio_box.setCurrentText("uno")
    assert dialog.scale() is None
    ok = dialog.buttons.button(dialog.buttons.StandardButton.Ok)
    assert not ok.isEnabled()
    dialog.real_box.setText("3,5")
    dialog._typed(dialog.known_button)
    assert ok.isEnabled() and dialog.scale().ratio == pytest.approx(3.5 / (100 * 0.0254 / 72))
    dialog.unit_box.setCurrentIndex(dialog.unit_box.findData("cm"))
    assert dialog.scale().unit == "cm" and dialog.decimals_box.value() == 1
    dialog.none_button.setChecked(True)
    assert dialog.way == NONE and dialog.scale() == PAPER
    dialog.every_page.setChecked(True)
    dialog._accept()
    assert dialog.choice == ScaleChoice(PAPER, True, True)


def test_the_dialog_without_anything_measured_offers_to_measure(qt_app):
    dialog = ScaleDialog((842, 595))
    if SHOTS:
        dialog.show()
        dialog.grab().save(f"{SHOTS}/scale_dialog.png")
    assert not dialog.known_button.isEnabled() and not dialog.measure_button.isHidden()
    assert dialog.every_page.isHidden() and dialog.remeasure.isHidden()
    dialog.measure_button.click()
    assert dialog.wants_to_measure and dialog.choice is None
    assert dialog.result() == QDialog.DialogCode.Rejected
    known = ScaleDialog((842, 595), 2, 250.0, known_first=True, has_measures=True)
    if SHOTS:
        known.real_box.setText("4,41")
        known._show()
        known.show()
        known.grab().save(f"{SHOTS}/scale_dialog_known.png")
    assert known.way == KNOWN and known.measure_button.isHidden()


def test_an_area_cannot_tell_the_scale():
    assert Asked(0, AREA, ((0, 0), (9, 0), (9, 9)), True).length == 0
    assert Asked(0, DISTANCE, ((0, 0), (9, 0)), True).length == 9


def test_every_page_can_get_the_scale(window, open_plan, wait_until):
    view, _ = open_plan(pages=3)

    def every(dialog):
        dialog.every_page.setChecked(True)
        dialog._accept()

    answering(window, every)
    window.ask_scale()
    settle(view, wait_until)
    assert [view.measure_tool.scale_at(page).title() for page in range(3)] == ["1:50"] * 3
    window.ask_scale()
    assert window.asked[-1].every_page.isChecked(), "remembered"


def test_a_long_day_measuring(window, open_plan, wait_until):
    """Everything mixed, as a person would: measure, shape, turn, save, open again."""
    view, path = open_plan()
    panel = some_measures(window, view, wait_until)
    window.set_mode(Mode.STUDY)
    window.feature_actions["shapes"].trigger()
    assert view.markup_tool != MEASURE_TOOL
    window.measure(PERIMETER)
    for x, y in ((100, 300), (350, 300), (350, 500)):
        click(view, x, y)
    QTest.keyClick(view, Qt.Key.Key_Return)
    wait_until(lambda: len(panel.entries) == 4)
    view.rotate_pages([0], 90)
    settle(view, wait_until)
    wait_until(lambda: 0 in view.cached_pages() and len(view.drawings_of(0)) == 4)
    texts = sorted(one.measure.text for one in view.drawings_of(0))
    assert texts == ["15,56 m²", "15,56 m²", "4,41 m", "7,94 m"]
    shot(window, "measure_long_turned")
    view.undo()
    settle(view, wait_until)
    save(window, wait_until)
    window.close_document()
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages() and len(view.drawings_of(0)) == 4)
    wait_until(lambda: view.measure_tool.scale_at(0) == FIFTY)
    window.show_side_panel(Tab.THUMBNAILS)
    assert window.side_panel.tab_buttons[Tab.MEASURES].isVisible(), "it has something measured"
    window.measure()
    before = view.drawings_of(0)[0]
    click(view, *middle(view, before))
    assert view.picked_item() == before
    shot(window, "measure_picked_again")


def test_intro_keeps_the_scale_that_is_written(qt_app):
    """The helper of the list chose its first scale instead (audit V.18)."""
    for written in ("1:50", "1:5", "1:75"):
        dialog = ScaleDialog((842, 1191), 3, 100.0)
        dialog.show()
        dialog.ratio_box.setFocus()
        dialog.ratio_box.lineEdit().selectAll()
        QTest.keyClicks(dialog.ratio_box.lineEdit(), written)
        QTest.keyClick(dialog.ratio_box.lineEdit(), Qt.Key.Key_Return)
        assert dialog.ratio_box.currentText() == written
        assert dialog.choice is not None, "and the window is accepted"
        dialog.deleteLater()
