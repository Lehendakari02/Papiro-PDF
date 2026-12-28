"""Tests for emptying a form, and taking its data out and back, in the window."""

import shutil

import pymupdf
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QMenu

from app.core import form_data, forms, series
from app.ui.form_data_work import with_kind
from app.ui.main_window import Mode


@pytest.fixture
def form(window, full_form, wait_until):
    window.show_problem_dialogs = False
    assert window.open_document(full_form)
    view = window.pdf_view
    wait_until(lambda: view.fields_of(0))
    window.set_mode(Mode.FILL_SIGN)
    fill(view, "nombre", "Ana Ruiz")
    fill(view, "acepto", "Yes")
    fill(view, "grupo", "dos")
    settle(view, wait_until)
    return view


def field(view, name):
    return next(field for field in view.fields_of(0) if field.name == name)


def fill(view, name, value):
    assert view.fill(field(view, name), value)


def settle(view, wait_until):
    wait_until(lambda: not view._changing and not view._asked_notes)


def value(view, name):
    return next((f.value for f in view.fields_of(0) if f.name == name and f.value), "")


def said(window):
    return window.statusBar().currentMessage()


@pytest.mark.parametrize("kind", form_data.KINDS)
def test_out_emptied_and_back(window, form, wait_until, tmp_path, kind):
    target = tmp_path / f"datos{kind}"
    window.form_work.target_answer = target
    window.feature_actions["export_form"].trigger()
    wait_until(target.exists)
    assert target.name in said(window)
    window.feature_actions["clear_form"].trigger()
    wait_until(lambda: "vacío" in said(window))
    settle(form, wait_until)
    assert [value(form, name) for name in ("nombre", "acepto", "grupo")] == ["", "", ""]
    window.undo()
    settle(form, wait_until)
    assert [value(form, name) for name in ("nombre", "grupo")] == ["Ana Ruiz", "dos"]
    window.redo()
    settle(form, wait_until)
    window.form_work.source_answer = target
    window.feature_actions["import_form"].trigger()
    wait_until(lambda: window.form_work.outcome is not None)
    settle(form, wait_until)
    assert [value(form, name) for name in ("nombre", "acepto", "grupo")] == [
        "Ana Ruiz",
        "Yes",
        "dos",
    ]
    assert "lo deshace" in said(window)  # with Ctrl+Z, or ⌘Z on a Mac


def test_what_is_being_written_counts(window, form, wait_until, tmp_path):
    form.use_field(field(form, "dni"))
    form.field_editor.box.setText("12345678Z")
    window.form_work.target_answer = tmp_path / "d.csv"
    window.form_work.export()
    wait_until((tmp_path / "d.csv").exists)
    table = series.read_table(tmp_path / "d.csv")
    assert table.rows[0][table.column("dni")] == "12345678Z"


def test_an_empty_form_has_nothing_to_empty_nor_to_keep(window, form, wait_until, tmp_path):
    window.form_work.clear()
    settle_empty = lambda: value(form, "nombre") == "" and not form._changing  # noqa: E731
    wait_until(settle_empty)
    window.form_work.clear()
    wait_until(lambda: "ya está vacío" in said(window))


def test_a_table_with_several_people_asks_which(window, form, wait_until, tmp_path):
    table = tmp_path / "gente.csv"
    table.write_text("Nombre;DNI;Moto\nBea;1;x\nCarlos;2;\n", "utf-8")
    window.form_work.source_answer = table
    window.form_work.row_answer = 1
    window.form_work.bring()
    wait_until(lambda: window.form_work.outcome is not None)
    settle(form, wait_until)
    assert value(form, "nombre") == "Carlos" and value(form, "dni") == "2"


def test_what_does_not_fit_is_said(window, form, wait_until, tmp_path):
    table = tmp_path / "t.csv"
    table.write_text("Provincia;Coche\nParís;rojo\n", "utf-8")
    window.form_work.source_answer = table
    window.form_work.bring()
    wait_until(lambda: window.form_work.outcome is not None)
    assert "París" in said(window) and "Coche" in said(window)
    table.write_text("Coche\nrojo\n", "utf-8")
    window.form_work.outcome = None
    window.form_work.bring()
    wait_until(lambda: window.form_work.outcome is not None)
    assert "Ningún dato" in said(window)
    table.write_bytes(b"%FDF-1.2 roto")
    assert not window.form_work.bring()
    assert "no tiene datos" in said(window)


def test_an_fdf_opened_fills_the_form_in_front(window, form, wait_until, tmp_path):
    path = tmp_path / "d.fdf"
    path.write_bytes(b"%FDF-1.2\n1 0 obj<</FDF<</Fields[<</T(nombre)/V(Bea)>>]>>>>endobj")
    assert window.open_document(path)
    wait_until(lambda: window.form_work.outcome is not None)
    settle(form, wait_until)
    assert value(form, "nombre") == "Bea" and len(window.documents) == 1


def test_an_fdf_without_its_form_is_explained(window, tmp_path):
    window.show_problem_dialogs = False
    path = tmp_path / "d.fdf"
    path.write_bytes(b"%FDF-1.2\n1 0 obj<</FDF<</Fields[<</T(nombre)/V(Bea)>>]>>>>endobj")
    assert not window.open_document(path)
    assert "no el formulario" in said(window)


def test_a_document_without_fields_says_so(window, sample, tmp_path, wait_until):
    path = tmp_path / "boe.pdf"
    shutil.copy(sample("boe.pdf"), path)
    window.open_document(path)
    window.form_work.clear()
    wait_until(lambda: "no tiene campos" in said(window))


def test_the_right_button_on_a_field_has_them(window, form):
    x0, y0, x1, y1 = field(form, "nombre").rect
    zoom = form._render_zoom()
    where = QPoint(
        form._to_units(form._page_left(0) + (x0 + x1) / 2 * zoom),
        form._to_units(form._tops[0] - form._scroll_y() + (y0 + y1) / 2 * zoom),
    )
    menu = form.context_menu(where)
    assert window.feature_actions["clear_form"] in menu.actions()


def test_a_list_where_several_can_be_taken(window, tmp_path, wait_until):
    doc = pymupdf.open()
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_LISTBOX
    widget.field_name = "dias"
    widget.choice_values = ["lunes", "martes", "jueves"]
    widget.field_flags = forms.MULTI_SELECT
    widget.rect = pymupdf.Rect(50, 100, 200, 160)
    doc.new_page().add_widget(widget)
    doc.save(tmp_path / "lista.pdf")
    window.open_document(tmp_path / "lista.pdf")
    view = window.pdf_view
    wait_until(lambda: view.fields_of(0))
    for choice in ("jueves", "lunes", "martes", "jueves"):
        view.use_field(field(view, "dias"))
        menu: QMenu = view.choice_menu
        next(a for a in menu.actions() if a.text() == choice).trigger()
        view.choice_menu.close()
    settle(view, wait_until)
    assert value(view, "dias") == "lunes\nmartes"


def test_the_name_follows_the_kind_picked(tmp_path):
    assert with_kind(tmp_path / "a.xlsx", ".csv") == tmp_path / "a.csv"
    assert with_kind(tmp_path / "a.b", ".fdf") == tmp_path / "a.b.fdf"
    (tmp_path / "a.csv").write_text("mío")
    assert with_kind(tmp_path / "a.xlsx", ".csv") == tmp_path / "a (2).csv"
    assert with_kind(tmp_path / "a.csv", ".csv") == tmp_path / "a.csv", "asked by the window"
