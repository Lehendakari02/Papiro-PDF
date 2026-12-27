"""«Crear formulario» (R.9) in the window: the bar, putting fields with the
mouse, picking, moving, changing, taking away and «Buscar huecos»."""

from dataclasses import replace

import pymupdf
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.core import form_design as design
from app.core.forms import page_fields
from app.ui.features import Mode
from app.ui.field_dialog import FieldDialog
from app.ui.pdf_view import FORM_TOOL
from tests.core.test_form_detect import flat_form

LEFT = Qt.MouseButton.LeftButton
NO_KEYS = Qt.KeyboardModifier.NoModifier


def place(view, page: int, x: float, y: float) -> QPoint:
    """Where a point of a page is in the window."""
    zoom = view._render_zoom()
    return QPoint(
        view._to_units(view._page_left(page) + x * zoom),
        view._to_units(view._tops[page] - view._scroll_y() + y * zoom),
    )


def blank_pdf(path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), "Nombre:")
    doc.save(path)
    return path


def start(window, path, wait_until):
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    window.set_mode(Mode.FILL_SIGN)
    return view


def names(view, page=0):
    return [field.spec.name for field in view.form_designer.fields_of(page)]


def test_the_gaps_of_a_form_without_fields_are_filled_at_once(window, tmp_path, wait_until):
    view = start(window, flat_form(tmp_path / "plano.pdf"), wait_until)
    assert window.create_form()
    page = window.current_document
    assert view.markup_tool == FORM_TOOL
    assert window.feature_actions["create_form"].isChecked()
    wait_until(lambda: not page.form_bar.isHidden())
    designer = view.form_designer
    wait_until(lambda: len(designer.fields_of(0)) >= 15)
    assert "Nombre" in names(view) and "Firma del solicitante" in names(view)
    assert "huecos" in window.statusBar().currentMessage()
    # One change: Deshacer takes them all away.
    window.undo()
    wait_until(lambda: designer.fields_of(0) == [])
    # Leaving and coming back does not look again (there are fields now).
    window.redo()
    wait_until(lambda: len(designer.fields_of(0)) >= 15)
    count = len(designer.fields_of(0))
    page.form_bar.done_button.click()
    assert view.markup_tool == "" and page.form_bar.isHidden()
    assert window.create_form()
    wait_until(lambda: designer.names is not None and len(designer.fields_of(0)) == count)


def test_fields_are_put_with_a_click_and_a_drag(window, tmp_path, wait_until):
    window.settings.set(design.FIND_ON_START_SETTING, False)
    view = start(window, blank_pdf(tmp_path / "carta.pdf"), wait_until)
    designer = view.form_designer
    view._want_text(0)  # its words name the fields put by hand
    wait_until(lambda: 0 in view._texts)
    assert window.create_form()
    window.current_document.form_bar.kind_buttons[design.TEXT].click()
    assert designer.kind == design.TEXT
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 100, 95))
    wait_until(lambda: names(view) == ["Nombre"])
    field = designer.fields_of(0)[0]
    assert abs(field.spec.rect[0] - 100) < 1 and field.spec.rect[2] - field.spec.rect[0] == 150
    wait_until(lambda: designer.picked() is not None)
    # A box dragged: as big as the box.
    window.current_document.form_bar.kind_buttons[design.CHECK].click()
    viewport = view.viewport()
    QTest.mousePress(viewport, LEFT, NO_KEYS, place(view, 0, 300, 200))
    QTest.mouseMove(viewport, place(view, 0, 320, 230))
    QTest.mouseRelease(viewport, LEFT, NO_KEYS, place(view, 0, 320, 230))
    wait_until(lambda: len(designer.fields_of(0)) == 2)
    check = next(f for f in designer.fields_of(0) if f.spec.kind == design.CHECK)
    x0, y0, x1, y1 = check.spec.rect
    assert abs((x1 - x0) - (y1 - y0)) < 0.5, "a check box stays square"
    assert check.spec.name == "Casilla 1"


def test_a_field_is_picked_moved_changed_and_taken_away(window, tmp_path, wait_until):
    window.settings.set(design.FIND_ON_START_SETTING, False)
    view = start(window, blank_pdf(tmp_path / "carta.pdf"), wait_until)
    assert window.create_form()
    designer = view.form_designer
    assert designer.put(design.TEXT, 0, (100, 200, 250, 220))
    wait_until(lambda: designer.picked() is not None)
    designer.pick(None)
    viewport = view.viewport()
    QTest.mouseClick(viewport, LEFT, NO_KEYS, place(view, 0, 150, 210))
    assert designer.picked() is not None
    # Dragged 40 points down.
    QTest.mousePress(viewport, LEFT, NO_KEYS, place(view, 0, 150, 210))
    QTest.mouseMove(viewport, place(view, 0, 150, 230))
    QTest.mouseMove(viewport, place(view, 0, 150, 250))
    QTest.mouseRelease(viewport, LEFT, NO_KEYS, place(view, 0, 150, 250))
    wait_until(
        lambda: designer.fields_of(0) and abs(designer.fields_of(0)[0].spec.rect[1] - 240) < 2
    )
    # The arrows move it, with Mayús further.
    wait_until(lambda: designer.picked() is not None)
    QTest.keyClick(view, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    wait_until(lambda: abs(designer.fields_of(0)[0].spec.rect[0] - 110) < 0.5)
    # What it is like.
    wait_until(lambda: designer.picked() is not None)
    spec = designer.picked().spec
    assert window.change_form_field(replace(spec, name="Apellidos", required=True))
    wait_until(lambda: names(view) == ["Apellidos"])
    assert designer.fields_of(0)[0].spec.required
    # Copied with Ctrl+D, taken away with Supr.
    wait_until(lambda: designer.picked() is not None)
    assert view.duplicate_picked()
    wait_until(lambda: len(names(view)) == 2)
    assert "Apellidos 2" in names(view)
    wait_until(
        lambda: designer.picked() is not None and designer.picked().spec.name == "Apellidos 2"
    )
    QTest.keyClick(view, Qt.Key.Key_Delete)
    wait_until(lambda: names(view) == ["Apellidos"])


def test_options_put_one_after_another_make_a_group(window, tmp_path, wait_until):
    window.settings.set(design.FIND_ON_START_SETTING, False)
    view = start(window, blank_pdf(tmp_path / "carta.pdf"), wait_until)
    assert window.create_form()
    designer = view.form_designer
    designer.set_kind(design.RADIO)
    designer.put(design.RADIO, 0, (100, 300, 112, 312))
    wait_until(lambda: designer.picked() is not None)
    designer.put(design.RADIO, 0, (140, 300, 152, 312))
    wait_until(lambda: len(designer.fields_of(0)) == 2)
    options = designer.fields_of(0)
    assert options[0].spec.name == options[1].spec.name
    assert sorted(f.spec.on for f in options) == ["1", "2"]


def test_trying_the_form_fills_it(window, tmp_path, wait_until):
    window.settings.set(design.FIND_ON_START_SETTING, False)
    path = blank_pdf(tmp_path / "carta.pdf")
    view = start(window, path, wait_until)
    assert window.create_form()
    wait_until(lambda: 0 in view._texts)  # asked when the tool is taken
    designer = view.form_designer
    designer.put(design.TEXT, 0, (100, 90, 250, 104))
    wait_until(lambda: names(view))
    window.try_form()
    assert view.markup_tool == ""
    wait_until(lambda: any(field.name == "Nombre" for field in view.fields_of(0)))
    field = next(field for field in view.fields_of(0) if field.name == "Nombre")
    assert view.fill(field, "Ane")
    window.save_document()
    wait_until(lambda: not view.modified)
    with pymupdf.open(path) as saved:
        assert [(f.name, f.value) for f in page_fields(saved, 0)] == [("Nombre", "Ane")]


def test_esc_steps_back_and_then_leaves(window, tmp_path, wait_until):
    window.settings.set(design.FIND_ON_START_SETTING, False)
    view = start(window, blank_pdf(tmp_path / "carta.pdf"), wait_until)
    assert window.create_form()
    designer = view.form_designer
    designer.set_kind(design.TEXT)
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert designer.kind == "" and view.markup_tool == FORM_TOOL
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view.markup_tool == ""


def test_the_field_window_says_what_is_wrong(qt_app):
    spec = design.FieldSpec(design.TEXT, "Nombre", (0, 0, 100, 20))
    kinds = {design.TEXT: "Texto", design.COMBO: "Desplegable", design.RADIO: "Opción"}
    dialog = FieldDialog(spec, {"Nombre", "DNI"}, ["Sexo"], kinds)
    dialog.name_box.setEditText("DNI")
    assert dialog.answer() is None and "DNI" in dialog.problem.text()
    dialog.name_box.setEditText("Apellidos")
    dialog.required_box.setChecked(True)
    assert dialog.answer() == replace(spec, name="Apellidos", required=True)
    dialog.kind_box.setCurrentIndex(dialog.kind_box.findData(design.COMBO))
    dialog.choices_edit.setPlainText("")
    assert dialog.answer() is None
    dialog.choices_edit.setPlainText("Álava\nBizkaia\n\n")
    assert dialog.answer().choices == ("Álava", "Bizkaia")
    dialog.kind_box.setCurrentIndex(dialog.kind_box.findData(design.RADIO))
    dialog.name_box.setEditText("Sexo")  # joins the group
    answer = dialog.answer()
    assert answer.kind == design.RADIO and answer.name == "Sexo" and answer.on == "1"
    assert answer.rect[2] - answer.rect[0] == answer.rect[3] - answer.rect[1]


def test_the_settings_have_their_tab(window):
    from app.ui.settings_dialog import SettingsDialog

    dialog = SettingsDialog(window)
    titles = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
    assert "Formularios" in titles
    dialog.find_gaps_box.setChecked(False)
    assert not design.find_on_start(window.settings)
    dialog.date_format_box.setCurrentIndex(2)
    dialog.date_format_box.activated.emit(2)
    assert design.date_format_wanted(window.settings) == "yyyy-mm-dd"


def test_cells_for_each_letter_say_how_many(qt_app):
    spec = design.FieldSpec(design.TEXT, "DNI", (0, 0, 100, 20), multiline=True, border=False)
    dialog = FieldDialog(spec, {"DNI"}, [], {design.TEXT: "Texto"})
    dialog.taken = set()
    dialog.comb_box.setChecked(True)
    answer = dialog.answer()
    assert answer.comb and answer.max_length == 9 and answer.border and not answer.multiline
    dialog.length_box.setValue(0)  # without a number there are no cells
    assert not dialog.answer().comb
