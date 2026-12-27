"""Tests for filling a PDF form on the page."""

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.core import stamps
from app.core.forms import page_fields
from app.core.notes import TEXT_BOX

LEFT = Qt.MouseButton.LeftButton
NO_KEYS = Qt.KeyboardModifier.NoModifier


def place(view, page: int, x: float, y: float) -> QPoint:
    """Where a point of a page is in the window."""
    zoom = view._render_zoom()
    return QPoint(
        view._to_units(view._page_left(page) + x * zoom),
        view._to_units(view._tops[page] - view._scroll_y() + y * zoom),
    )


def click_field(view, name: str, index: int = 0) -> None:
    field = [field for field in view.fields_of(0) if field.name == name][index]
    x0, y0, x1, y1 = field.rect
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, (x0 + x1) / 2, (y0 + y1) / 2))


def value_of(view, name: str) -> str:
    return next(field for field in view.fields_of(0) if field.name == name).value


@pytest.fixture
def form(window, full_form, wait_until):
    window.show_problem_dialogs = False
    assert window.open_document(full_form)
    view = window.pdf_view
    wait_until(lambda: view.fields_of(0))
    return view


def settle(view, wait_until) -> None:
    wait_until(lambda: not view._changing and not view._asked_notes)


def test_opening_a_form_says_how_to_fill_it(window, form):
    assert "formulario" in window.statusBar().currentMessage()
    assert form.has_form


def test_writing_in_a_box_and_tab_to_the_next(form, wait_until, full_form):
    click_field(form, "nombre")
    editor = form.field_editor
    assert editor is not None and editor.isVisible() and editor.box.hasFocus()
    editor.box.insert("Íñigo Pérez")  # (QTest types only plain letters)
    QTest.keyClick(editor.box, Qt.Key.Key_Tab)
    wait_until(lambda: form.field_editor is not None and form.field_editor.field.name == "dni")
    assert value_of(form, "nombre") == "Íñigo Pérez", "seen at once"
    QTest.keyClicks(form.field_editor.box, "12345678Z")
    QTest.keyClick(form.field_editor.box, Qt.Key.Key_Return)
    assert form.field_editor is None
    settle(form, wait_until)
    wait_until(lambda: value_of(form, "dni") == "12345678Z")
    assert form.modified
    assert form.undo()
    wait_until(lambda: value_of(form, "dni") == "")
    assert form.redo()
    wait_until(lambda: value_of(form, "dni") == "12345678Z")
    assert form.save()
    wait_until(lambda: not form.modified)
    with pymupdf.open(full_form) as saved:
        values = {field.name: field.value for field in page_fields(saved, 0)}
    assert values["nombre"] == "Íñigo Pérez" and values["dni"] == "12345678Z"


def test_esc_leaves_the_box_as_it_was(form, wait_until):
    click_field(form, "nombre")
    QTest.keyClicks(form.field_editor.box, "borrar")
    QTest.keyClick(form.field_editor.box, Qt.Key.Key_Escape)
    assert form.field_editor is None
    assert value_of(form, "nombre") == "" and not form._changing


def test_check_boxes_and_options_with_a_click(form, wait_until):
    click_field(form, "acepto")
    assert value_of(form, "acepto") == "Yes"
    settle(form, wait_until)
    click_field(form, "grupo", 1)
    settle(form, wait_until)
    wait_until(lambda: [f.checked for f in form.fields_of(0) if f.name == "grupo"] == [False, True])
    click_field(form, "grupo", 0)
    settle(form, wait_until)
    wait_until(lambda: [f.checked for f in form.fields_of(0) if f.name == "grupo"] == [True, False])
    click_field(form, "acepto")
    settle(form, wait_until)
    wait_until(lambda: value_of(form, "acepto") == "")
    assert len(form._undo) == 4


def test_a_list_offers_its_choices(form, wait_until):
    click_field(form, "provincia")
    menu = form.choice_menu
    assert [action.text() for action in menu.actions()] == [
        "Álava",
        "Bizkaia",
        "Gipuzkoa",
        "Madrid",
        "A Coruña",
    ]
    next(action for action in menu.actions() if action.text() == "Bizkaia").trigger()
    menu.close()
    settle(form, wait_until)
    wait_until(lambda: value_of(form, "provincia") == "Bizkaia")
    click_field(form, "turno")
    next(a for a in form.choice_menu.actions() if a.text() == "Tarde").trigger()
    form.choice_menu.close()
    settle(form, wait_until)
    wait_until(lambda: value_of(form, "turno") == "Tarde")


def test_the_keyboard_alone_fills_the_form(window, form, wait_until):
    assert window.fill_form()
    assert form.field_editor.field.name == "nombre"
    QTest.keyClick(form.field_editor.box, Qt.Key.Key_Tab)  # nothing written: no change
    QTest.keyClick(form.field_editor.box, Qt.Key.Key_Tab)
    QTest.keyClick(form.field_editor.box, Qt.Key.Key_Tab)
    wait_until(lambda: form._field_focus is not None and form._field_focus.name == "provincia")
    QTest.keyClick(form, Qt.Key.Key_Tab)
    assert form._field_focus.name == "acepto"
    QTest.keyClick(form, Qt.Key.Key_Space)
    assert value_of(form, "acepto") == "Yes"
    QTest.keyClick(form, Qt.Key.Key_Backtab)
    assert form._field_focus.name == "provincia"
    QTest.keyClick(form, Qt.Key.Key_Escape)
    assert form._field_focus is None
    settle(form, wait_until)
    assert len(form._undo) == 1


def test_what_is_being_written_is_kept_from_a_power_cut(form, wait_until):
    click_field(form, "observaciones")
    editor = form.field_editor
    assert editor.field.multiline
    editor.box.insertPlainText("Primera línea")
    QTest.keyClick(editor.box, Qt.Key.Key_Return)  # a new line, not the end
    QTest.keyClicks(editor.box, "segunda")
    assert form.field_editor is editor
    order = form.draft_order()
    assert order.name == "observaciones" and order.after == "Primera línea\nsegunda"
    form.write_draft()
    assert form.journal.draft() is not None
    QTest.keyClick(editor.box, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    settle(form, wait_until)
    wait_until(lambda: value_of(form, "observaciones") == "Primera línea\nsegunda")
    assert form.journal.draft() is None


def test_a_field_that_cannot_be_changed_says_so(window, tmp_path, sample, wait_until):
    path = tmp_path / "bloqueado.pdf"
    with pymupdf.open(sample("formulario.pdf")) as doc:
        page = doc[0]
        widget = next(w for w in page.widgets() if w.field_name == "nombre")
        parent = int(doc.xref_get_key(widget.xref, "Parent")[1].split()[0])
        doc.xref_set_key(parent, "Ff", "1")  # read only
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: view.fields_of(0))
    click_field(view, "nombre")
    assert view.field_editor is None
    assert "no se puede cambiar" in window.statusBar().currentMessage()


def test_on_a_scan_escribir_writes_anywhere(window, sample, tmp_path, wait_until):
    import shutil

    from app.core.notes import TEXT_BOX
    from app.ui.text_editor import TextEditor

    path = tmp_path / "escaneado.pdf"
    shutil.copy(sample("escaneado.pdf"), path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    window.feature_actions["type_text"].trigger()
    assert view.markup_tool == TEXT_BOX
    assert window.feature_actions["type_text"].isChecked()
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 120, 200))
    editor = view.note_panel
    assert isinstance(editor, TextEditor)
    QTest.keyClicks(editor.edit, "12345678Z")
    QTest.keyClick(editor.edit, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    settle(view, wait_until)
    wait_until(lambda: [note.text for note in view.notes_of(0)] == ["12345678Z"])


# ---- «Mis datos» (3.3) ----------------------------------------------------------


def test_my_data_are_asked_once_and_fill_the_form_in_one_click(window, form, wait_until):
    from app.core.my_data import ID, NAME, PROVINCE, MyData

    window.my_data_answer = MyData.from_setting(
        {NAME: "Íñigo", ID: "12345678Z", PROVINCE: "bizkaia"}
    )
    menu = window.show_my_data()
    assert window.settings.get("mis_datos")["id"] == "12345678Z", "kept for the next time"
    first = menu.actions()[0]
    assert "3 campos" in first.text()
    first.trigger()
    settle(form, wait_until)
    wait_until(lambda: value_of(form, "dni") == "12345678Z")
    assert value_of(form, "nombre") == "Íñigo" and value_of(form, "provincia") == "Bizkaia"
    assert "3 campos" in window.statusBar().currentMessage()
    assert form.undo(), "one change"
    wait_until(lambda: value_of(form, "dni") == "" and value_of(form, "nombre") == "")


def test_a_datum_in_the_menu_of_a_field(window, form, wait_until):
    from app.core.my_data import ID, MyData

    window.my_data_answer = MyData.from_setting({ID: "12345678Z"})
    assert window.edit_my_data()
    field = next(f for f in form.fields_of(0) if f.name == "direccion")
    x0, y0, x1, y1 = field.rect
    menu = form.context_menu(place(form, 0, (x0 + x1) / 2, (y0 + y1) / 2))
    mine = next(a for a in menu.actions() if a.text() == "Poner mis datos").menu()
    (datum,) = mine.actions()
    assert datum.text() == "DNI / NIE: 12345678Z"
    datum.trigger()
    settle(form, wait_until)
    wait_until(lambda: value_of(form, "direccion") == "12345678Z")


def test_on_a_scan_a_datum_goes_where_it_is_clicked(window, sample, tmp_path, wait_until):
    import shutil

    from app.core.my_data import ID, MyData

    path = tmp_path / "escaneado.pdf"
    shutil.copy(sample("escaneado.pdf"), path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    window.my_data_answer = MyData.from_setting({ID: "12345678Z"})
    menu = window.show_my_data()
    assert not any("Rellenar el formulario" in a.text() for a in menu.actions())
    next(a for a in menu.actions() if a.text().startswith("DNI")).trigger()
    assert view.text_to_put == "12345678Z"
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 120, 200))
    settle(view, wait_until)
    wait_until(lambda: [note.text for note in view.notes_of(0)] == ["12345678Z"])
    assert view.markup_tool == "" and view.text_to_put == ""
    note = view.notes_of(0)[0]
    assert note.rect[1] < 200 < note.rect[3], "the middle of the line at the click"


# ---- stamps (3.4) ------------------------------------------------------------------


def test_marks_and_stamps_go_where_it_is_clicked(window, sample, tmp_path, wait_until):
    import shutil
    from datetime import date

    path = tmp_path / "escaneado.pdf"
    shutil.copy(sample("escaneado.pdf"), path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    menu = window.show_stamps()
    names = [action.text() for action in menu.actions() if action.text()]
    assert names[:3] == ["✓  Marca", "✗  Cruz", "●  Punto"]
    assert any(name.startswith("Recibido") for name in names)
    menu.actions()[0].trigger()
    assert view.markup_tool == "stamp" and window.feature_actions["stamps"].isChecked()
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 100, 150))
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 100, 250))
    settle(view, wait_until)
    wait_until(lambda: len(view.drawings_of(0)) == 2)
    assert view.markup_tool == "stamp", "it stays in hand for the next box"
    again = window.show_stamps().actions()  # the button again: another one, or leave it
    assert [a.text() for a in again if a.isChecked()] == ["✓  Marca"]
    again[0].trigger()
    assert view.markup_tool == ""
    window.show_stamps().actions()[3].trigger()  # today's date
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 300, 400))
    settle(view, wait_until)
    today = date.today().strftime("%d/%m/%Y")
    wait_until(lambda: [note.text for note in view.notes_of(0)] == [today])
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view.markup_tool == ""
    window.new_stamp_answer = stamps.own_stamp("  Pagado  ", stamps.GREEN, dated=True)
    assert window.new_stamp()
    kept = {"texto": "Pagado", "color": "verde", "fecha": True}
    assert window.settings.get("sellos/propios") == [kept]
    assert view.stamp.words == "Pagado" and view.markup_tool == "stamp"
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 300, 500))
    settle(view, wait_until)
    wait_until(lambda: len(view.drawings_of(0)) == 3)
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert "Pagado" in [a.text() for a in window.show_stamps().actions()]
    window.forget_stamp(window.new_stamp_answer)
    assert window.settings.get("sellos/propios") == []


def test_a_stamp_with_words_is_seen_before_keeping_it(qt_app):
    from app.ui.stamp_dialogs import WordsStampDialog

    dialog = WordsStampDialog()
    assert not dialog.save_button.isEnabled()
    dialog.words.setPlainText("  Conforme \n\n Ana Ruiz ")
    dialog.color.setCurrentIndex(1)
    assert dialog.save_button.isEnabled() and not dialog.preview.pixmap().isNull()
    assert dialog.stamp() == stamps.own_stamp("Conforme\nAna Ruiz", stamps.BLUE)


# ---- what is written looks as it will (audit V.18) -------------------------


@pytest.fixture
def looks(window, tmp_path, wait_until):
    """A form whose fields say how their letters are."""
    text, combo = pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.PDF_WIDGET_TYPE_COMBOBOX
    path = tmp_path / "letras.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, (name, kind, more) in enumerate(
            [
                ("dni", text, {"text_maxlen": 9, "field_flags": 1 << 24}),
                ("importe", text, {"text_fontsize": 11, "text_color": (1, 0, 0)}),
                ("libre", text, {}),
                ("provincia", combo, {"choice_values": ["Álava", "Bizkaia"]}),
                (
                    "ciudad",
                    combo,
                    {
                        "choice_values": ["Bilbao", "Donostia"],
                        "field_flags": 1 << 17 | 1 << 18,
                        "field_value": "Bilbao",
                    },
                ),
            ]
        ):
            widget = pymupdf.Widget()
            widget.field_name, widget.field_type = name, kind
            widget.rect = pymupdf.Rect(100, 60 + i * 40, 280, 80 + i * 40)
            widget.border_width, widget.border_color = 1, (0, 0, 0)
            for key, value in more.items():
                setattr(widget, key, value)
            page.add_widget(widget)
            if name == "importe":
                doc.xref_set_key(widget.xref, "Q", "2")
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    wait_until(lambda: window.pdf_view.fields_of(0))
    return window.pdf_view


def test_what_is_written_looks_as_it_will(looks):
    click_field(looks, "importe")
    box = looks.field_editor.box
    box.ensurePolished()
    assert box.font().pixelSize() == round(11 * looks._zoom), "the size of the form"
    assert box.alignment() & Qt.AlignmentFlag.AlignRight
    assert box.palette().text().color().name() == "#ff0000"
    looks.field_editor.cancel()

    click_field(looks, "libre")  # no size given: what fits, less and less
    editor = looks.field_editor
    editor.box.insert("corto")
    assert editor.letter_size() == pytest.approx(16, abs=0.5)
    editor.box.insert(" y ahora un texto bastante más largo que su casilla")
    assert editor.letter_size() < 9


def test_a_box_with_cells_shows_a_letter_in_each(looks):
    click_field(looks, "dni")
    box = looks.field_editor.box
    QTest.keyClicks(box, "12345678Z9")
    assert box.text() == "12345678Z", "as many as cells"
    middle = QPoint(round(box.width() * 3 / 9), box.height() // 2)
    QTest.mouseClick(box, LEFT, NO_KEYS, middle)
    assert box.cursorPosition() == 3
    assert not box.grab().isNull()


def test_the_arrows_open_a_list_and_a_click_on_one_to_write_in_too(looks, wait_until):
    field = next(field for field in looks.fields_of(0) if field.name == "provincia")
    looks._field_focus = field
    QTest.keyClick(looks, Qt.Key.Key_Down)
    assert [a.text() for a in looks.choice_menu.actions()] == ["Álava", "Bizkaia"]
    looks.choice_menu.close()

    click_field(looks, "ciudad")
    box = looks.field_editor.box
    assert box.completer().completionCount() == 2, "all the choices, not only «Bilbao»"
    assert box.selectedText() == "Bilbao", "writing puts another one in its place"
    box.completer().popup().hide()


def test_tab_selects_what_a_field_had(looks, wait_until):
    click_field(looks, "libre")
    looks.field_editor.box.insert("Ana")
    looks.field_editor.finish(0)
    wait_until(lambda: not looks._changing)
    looks._field_focus = next(f for f in looks.fields_of(0) if f.name == "importe")
    looks.focus_field(+1)
    assert looks.field_editor.field.name == "libre"
    assert looks.field_editor.box.selectedText() == "Ana"


def test_a_reading_from_before_does_not_hide_what_was_just_written(form, wait_until):
    """Filling fast: the fields read before the last change come after it."""
    before = form.fields_of(0)
    click_field(form, "nombre")
    form.field_editor.box.insert("Ana")
    form.field_editor.finish(0)
    assert form._changing
    form._store_fields(0, before)
    assert value_of(form, "nombre") == "Ana"
    settle(form, wait_until)
    assert form.undo()
    wait_until(lambda: value_of(form, "nombre") == "")


def test_saving_lights_up_with_the_first_letter(window, tmp_path, wait_until):
    """Ctrl+S did nothing while the first field was still being written in."""
    path = tmp_path / "impreso.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        widget = pymupdf.Widget()
        widget.field_type, widget.field_name = pymupdf.PDF_WIDGET_TYPE_TEXT, "lugar"
        widget.rect = pymupdf.Rect(100, 100, 300, 120)
        page.add_widget(widget)
        doc.save(path)
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: view.fields_of(0))
    save = window.feature_actions["save"]
    editor = view.use_field(view.fields_of(0)[0]) and view.field_editor
    assert not save.isEnabled()
    editor.box.setText("Bilbao")
    assert save.isEnabled() and not view.modified
    editor.box.setText("")
    assert not save.isEnabled(), "as it was: nothing to save"
    editor.box.setText("Bilbao")
    save.trigger()
    wait_until(lambda: not view.saving and not view.unsaved)
    with pymupdf.open(path) as doc:
        assert next(doc[0].widgets()).field_value == "Bilbao"
    # The same with a text written on the page.
    view.set_markup_tool(TEXT_BOX)
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 100, 300))
    assert view.note_panel is not None and not save.isEnabled()
    QTest.keyClicks(view.note_panel.edit, "Hola")
    assert save.isEnabled()
