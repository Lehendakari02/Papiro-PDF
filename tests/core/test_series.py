"""Tests for filling a document in series («Rellenar en serie»)."""

import shutil
from pathlib import Path

import pymupdf
import pytest

from app.core import forms, series
from app.core.combine import Source
from app.core.file_work import SERIES, run
from app.core.notes import TEXT_BOX, new_text_box, page_notes
from app.core.series import FIELD, MARK, Plan, Table, TableError


def plan_for(template, table, folder, **options) -> Plan:
    chosen = series.guess(template, table)
    return Plan(
        template.places,
        tuple(chosen.get(place.id, -1) for place in template.places),
        str(folder),
        options.pop("stem", "Doc"),
        options.pop("name_column", series.name_column(table)),
        **options,
    )


def letter(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Estimado/a {Nombre}:", fontsize=12)
    page.insert_text((72, 130), "Le escribimos a {direccion} sobre su pedido.", fontsize=12)
    page.insert_text((72, 160), "Atentamente, «Empresa»", fontsize=12)
    page.insert_text((72, 190), "Un «saludo» que no es una marca.", fontsize=12)
    doc.save(path)
    return path


# ---- the table ---------------------------------------------------------------------


def test_a_table_as_excel_saves_it_in_spain(tmp_path):
    path = tmp_path / "clientes.csv"
    text = (
        "sep=;\nNombre;Dirección;Importe\nJosé Núñez;Calle Mayor 1;1.234,50\n;;\n"
        'Ana;"Gran Vía; 2";3\n'
    )
    path.write_bytes(text.encode("cp1252"))
    table = series.read_table(path)
    assert table.columns == ("Nombre", "Dirección", "Importe")
    assert table.rows == (
        ("José Núñez", "Calle Mayor 1", "1.234,50"),
        ("Ana", "Gran Vía; 2", "3"),
    ), "empty rows left out; a «;» between quotes is part of the value"
    assert table.name == "clientes.csv"


@pytest.mark.parametrize(
    ("data", "columns"),
    [
        ("﻿a,b\n1,2\n".encode(), ("a", "b")),  # CSV UTF-8 of Excel
        ("a\tb\n1\t2\n".encode("utf-16"), ("a", "b")),  # «Texto Unicode»
        (b"a;;a\n1;2;3;4\n", ("a", "Columna 2", "a (2)", "Columna 4")),
    ],
)
def test_other_ways_of_writing_a_table(tmp_path, data, columns):
    path = tmp_path / "t.csv"
    path.write_bytes(data)
    table = series.read_table(path)
    assert table.columns == columns
    assert all(len(row) == len(columns) for row in table.rows)


def test_tables_that_cannot_be_used(tmp_path):
    empty = tmp_path / "vacia.csv"
    empty.write_text("\n;;\n")
    only_names = tmp_path / "nombres.csv"
    only_names.write_text("Nombre;DNI\n")
    broken = tmp_path / "libro.xlsx"
    broken.write_bytes(b"PK\x03\x04 a zip, but not a book")
    old = tmp_path / "libro.xls"
    old.write_bytes(b"\xd0\xcf\x11\xe0 old")
    hidden_old = tmp_path / "libro.csv"
    hidden_old.write_bytes(b"\xd0\xcf\x11\xe0 old")
    for path, code in (
        (empty, series.EMPTY),
        (only_names, series.NO_ROWS),
        (broken, series.NOT_READ),
        (old, series.OLD_FORMAT),
        (hidden_old, series.OLD_FORMAT),
        (tmp_path / "no-esta.csv", series.NOT_READ),
    ):
        with pytest.raises(TableError, match=code):
            series.read_table(path)


def test_column_names_do_not_care_about_capitals_or_accents():
    table = series.parse_table("Razón social;DIRECCION\nx;y\n")
    assert table.column("razon_social") == 0
    assert table.column("Dirección") == 1
    assert table.column("ano") is None
    assert series.key("Año") != series.key("ano"), "ñ is not n"


# ---- what the document has -------------------------------------------------------------


def test_a_form_has_its_fields_and_guesses_the_columns(sample):
    template = series.look(Source(sample("formulario.pdf")))
    names = [place.name for place in template.places if place.kind == FIELD]
    assert names[:3] == ["nombre", "dni", "direccion"]
    table = series.parse_table("Nombre y apellidos;DNI;Provincia;otra\na;b;c;d\n")
    chosen = series.guess(template, table)
    assert chosen["campo:nombre"] == 0, "by its description"
    assert chosen["campo:dni"] == 1 and chosen["campo:provincia"] == 2
    assert "campo:observaciones" not in chosen


def test_calculated_and_read_only_fields_are_not_places(sample):
    template = series.look(Source(sample("factura.pdf")))
    calculated = {
        field.name
        for field in forms.page_fields(pymupdf.open(sample("factura.pdf")), 0)
        if field.calculated
    }
    assert calculated, "the invoice has totals"
    assert not calculated & {place.name for place in template.places}


def test_marks_in_a_letter(tmp_path):
    template = series.look(Source(letter(tmp_path / "carta.pdf")))
    assert [place.name for place in template.places] == ["Nombre", "direccion"]
    assert all(place.kind == MARK for place in template.places)
    assert set(template.quoted) == {"Empresa", "saludo"}
    table = series.parse_table("Nombre;Dirección;Empresa\na;b;c\n")
    full = series.with_columns(template, table)
    assert [place.name for place in full.places] == ["Nombre", "direccion", "Empresa"]
    assert series.guess(full, table) == {
        "marca:Nombre": 0,
        "marca:direccion": 1,
        "marca:Empresa": 2,
    }


# ---- the copies ----------------------------------------------------------------------


def test_twenty_clients_give_twenty_filled_forms(sample, tmp_path):
    rows = "\n".join(f"Cliente {n};{n}000000X;Madrid;{'sí' if n % 2 else ''}" for n in range(20))
    table = series.parse_table("nombre;dni;provincia;acepto\n" + rows + "\n")
    source = Source(sample("formulario.pdf"))
    template = series.look(source)
    report = series.fill(
        source, table, plan_for(template, table, tmp_path / "out", stem="Solicitud")
    )
    assert len(report.written) == 20 and not report.problems
    assert report.written[3].name == "Solicitud - Cliente 3.pdf"
    with pymupdf.open(report.written[3]) as doc:
        values = {field.name: field.value for field in forms.page_fields(doc, 0)}
    assert values["nombre"] == "Cliente 3" and values["dni"] == "3000000X"
    assert values["provincia"] == "Madrid" and values["acepto"] == "Yes"
    with pymupdf.open(report.written[4]) as doc:
        assert {f.name: f.value for f in forms.page_fields(doc, 0)}["acepto"] == ""


def test_choices_that_are_not_in_the_list_are_said(sample, tmp_path):
    table = series.parse_table("nombre;provincia\nAna;bizkaia\nBea;Lugo\n")
    source = Source(sample("formulario.pdf"))
    report = series.fill(source, table, plan_for(series.look(source), table, tmp_path))
    with pymupdf.open(report.written[0]) as doc:
        assert {f.name: f.value for f in forms.page_fields(doc, 0)}["provincia"] == "Bizkaia"
    assert [(p.row, p.label, p.what, p.value) for p in report.problems] == [
        (1, "Bea", series.NOT_A_CHOICE, "Lugo")
    ]
    assert len(report.written) == 2, "written, with the list left empty"


def test_a_letter_with_marks(tmp_path):
    source = Source(letter(tmp_path / "carta.pdf"))
    table = series.parse_table(
        "Nombre;Dirección;Empresa\nAna García;Calle Mayor 1, Madrid;ACME\nJosé;;Ñandú SL\n"
    )
    template = series.with_columns(series.look(source), table)
    before = Path(source.path).read_bytes()
    report = series.fill(source, table, plan_for(template, table, tmp_path / "out", stem="Carta"))
    assert [path.name for path in report.written] == ["Carta - Ana García.pdf", "Carta - José.pdf"]
    with pymupdf.open(report.written[0]) as doc:
        text = doc[0].get_text()
    assert "Estimado/a Ana García:" in text
    assert "Le escribimos a Calle Mayor 1, Madrid sobre su pedido." in text
    assert "Atentamente, ACME" in text and "«saludo»" in text
    with pymupdf.open(report.written[1]) as doc:
        text = doc[0].get_text()
    assert "{" not in text and "Ñandú SL" in text
    assert Path(source.path).read_bytes() == before, "the document does not change"


def test_a_value_that_does_not_fit_leaves_its_row_out(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((20, 50), "Hola {Nombre} y un texto que llena toda la línea.", fontsize=11)
    path = tmp_path / "estrecha.pdf"
    doc.save(path)
    table = series.parse_table("Nombre\nAna\n" + "Nombre muy largo " * 6 + "\n")
    source = Source(path)
    report = series.fill(source, table, plan_for(series.look(source), table, tmp_path / "out"))
    assert len(report.written) == 1 and report.left_out == 1
    assert report.problems[0].what == series.NOT_FITTING and report.problems[0].row == 1


def test_marks_in_text_boxes_of_this_program(tmp_path):
    doc = pymupdf.open()
    doc.new_page()
    new_text_box(0, (72, 72), "Para: {Nombre}\nDNI {dni}").apply(doc)
    path = tmp_path / "plantilla.pdf"
    doc.save(path)
    source = Source(path)
    template = series.look(source)
    assert [place.name for place in template.places] == ["Nombre", "dni"]
    table = series.parse_table("nombre;DNI\nAna;1X\n")
    report = series.fill(source, table, plan_for(template, table, tmp_path / "out"))
    with pymupdf.open(report.written[0]) as doc:
        boxes = [note.text for note in page_notes(doc, 0) if note.kind == TEXT_BOX]
    assert boxes == ["Para: Ana\nDNI 1X"]


def test_fixed_copies_and_all_together(sample, tmp_path):
    table = series.parse_table("nombre;dni\nAna;1\nBea;2\nCris;3\n")
    source = Source(sample("formulario.pdf"))
    plan = plan_for(series.look(source), table, tmp_path, flatten=True, together=True)
    report = series.fill(source, table, plan)
    with pymupdf.open(report.written[0]) as doc:
        assert not list(doc[0].widgets()) and "Ana" in doc[0].get_text()
    assert report.together is not None and report.together.name == "Doc - todos.pdf"
    with pymupdf.open(report.together) as doc:
        assert doc.page_count == 3
        assert [("Ana", "Bea", "Cris")[n] in doc[n].get_text() for n in range(3)] == [True] * 3


def test_together_without_fixing_keeps_each_copy_with_its_fields(sample, tmp_path):
    table = series.parse_table("nombre\nAna\nBea\n")
    source = Source(sample("formulario.pdf"))
    report = series.fill(
        source, table, plan_for(series.look(source), table, tmp_path, together=True)
    )
    with pymupdf.open(report.written[1]) as doc:
        assert {f.name: f.value for f in forms.page_fields(doc, 0)}["nombre"] == "Bea"
    with pymupdf.open(report.together) as doc:
        assert "Bea" in doc[1].get_text(), "fixed in the joined one: one name, two values"


def test_names_of_the_copies(tmp_path):
    table = series.parse_table("Nombre;x\nAna/B:C;1\n;2\nAna/B:C;3\n")
    plan = Plan((), (), str(tmp_path), "Carta", 0)
    assert series.file_names(table, plan) == [
        "Carta - Ana B C.pdf",
        "Carta - fila 3.pdf",
        "Carta - Ana B C (2).pdf",
    ]
    (tmp_path / "Carta - fila 3.pdf").write_bytes(b"already there")
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 50), "{x}")
    doc.save(tmp_path / "Carta.pdf")
    source = Source(tmp_path / "Carta.pdf")
    plan = plan_for(series.look(source), table, tmp_path, stem="Carta", name_column=0)
    report = series.fill(source, table, plan)
    assert (tmp_path / "Carta - fila 3 (2).pdf") in report.written, "nothing is written over"
    assert (tmp_path / "Carta - fila 3.pdf").read_bytes() == b"already there"


def test_a_hybrid_xfa_form_loses_its_old_xfa_copy(sample, tmp_path):
    source = Source(sample("formulario-xfa-hibrido.pdf"))
    template = series.look(source)
    assert template.xfa == "hybrid"
    place = next(place for place in template.places if place.field_kind == forms.TEXT)
    table = series.parse_table(f"{place.name}\nAna\n")
    report = series.fill(source, table, plan_for(template, table, tmp_path))
    with pymupdf.open(report.written[0]) as doc:
        assert doc.xref_get_key(doc.pdf_catalog(), "AcroForm/XFA")[0] == "null"


def test_a_dynamic_xfa_form_cannot_be_filled(sample, tmp_path):
    source = Source(sample("formulario-xfa-dinamico.pdf"))
    assert series.look(source).xfa == "dynamic"
    table = series.parse_table("a\n1\n")
    with pytest.raises(series.SeriesError):
        series.fill(source, table, Plan((), (), str(tmp_path), "x"))


def test_a_document_with_a_password(sample, tmp_path):
    path = tmp_path / "p.pdf"
    shutil.copy(sample("con-contrasena.pdf"), path)
    table = series.parse_table("a\n1\n")
    with pytest.raises(series.CombineError):
        series.look(Source(path))
    template = series.look(Source(path, "lector"))
    report = series.fill(Source(path, "lector"), table, plan_for(template, table, tmp_path / "o"))
    with pymupdf.open(report.written[0]) as doc:
        assert not doc.needs_pass


def test_in_a_process_of_its_own(sample, tmp_path):
    table = series.parse_table("nombre\nAna\nBea\n")
    source = Source(sample("formulario.pdf"))
    plan = plan_for(series.look(source), table, tmp_path)
    steps = []
    answer = run(
        SERIES,
        str(source.path),
        None,
        str(tmp_path),
        plan.as_text(table),
        lambda done, total: steps.append((done, total)),
    )
    assert answer[0] == "series" and len(answer[1].written) == 2
    assert steps == [(1, 2), (2, 2)]
    again, same_table = Plan.from_text(plan.as_text(table))
    assert again == plan and same_table.rows == table.rows


def test_ticks():
    assert all(series.ticked(word) for word in ("Sí", "x", "X", "1", "true", "✓"))
    assert not any(series.ticked(word) for word in ("", "no", "0", "falso"))
    assert series.ticked("Yes", "Yes") and series.ticked("on", "Off") is True
    assert Table(("a",), (("1",),)).column("A") == 0


def test_si_and_no_boxes_with_one_name(tmp_path):
    from tests.core.test_forms import _boxes_with_one_name

    doc = pymupdf.open()
    page = doc.new_page()
    _boxes_with_one_name(doc, page, "conforme", ("Si", "No"))
    path = tmp_path / "sino.pdf"
    doc.save(path)
    source = Source(path)
    template = series.look(source)
    assert template.places[0].choices == ("Si", "No")
    table = series.parse_table("conforme\nsí\nNO\nx\n\n")
    report = series.fill(source, table, plan_for(template, table, tmp_path / "o"))
    ticked = []
    for written in report.written:
        with pymupdf.open(written) as copy:
            ticked.append([(f.on, f.checked) for f in forms.page_fields(copy, 0)])
    assert ticked == [
        [("Si", True), ("No", False)],
        [("Si", False), ("No", True)],
        [("Si", True), ("No", False)],
    ]


# ---- Excel books ------------------------------------------------------------------


def excel_book(path: Path, rows, title: str = "Clientes", other_sheet: bool = False) -> Path:
    import datetime

    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = title
    for row in rows:
        sheet.append(row)
    sheet["D2"].number_format = "#,##0.00"
    sheet["E2"].number_format = "0%"
    sheet["F2"] = datetime.datetime(2026, 12, 31)
    sheet["G2"] = "=1+1"
    if other_sheet:
        book.create_sheet("Otra").append(["no", "esta"])
    book.save(path)
    return path


def test_an_excel_book_is_read_as_excel_shows_it(tmp_path):
    path = excel_book(
        tmp_path / "clientes.xlsx",
        [
            ["Nombre", "DNI", "Socio", "Importe", "IVA", "Fecha", "Fórmula"],
            ["José Núñez", 12345678, True, 1234.5, 0.21],
            [None, None, None, None],
            ["Ana", "1X", False, 3, None],
        ],
        other_sheet=True,
    )
    table = series.read_table(path)
    assert table.columns == ("Nombre", "DNI", "Socio", "Importe", "IVA", "Fecha", "Fórmula")
    assert table.rows[0][:6] == ("José Núñez", "12345678", "Sí", "1.234,50", "21%", "31/12/2026")
    assert table.rows[1][:3] == ("Ana", "1X", "No")
    assert len(table.rows) == 2, "the empty row is left out"
    assert table.name == "clientes.xlsx (Clientes)", "several sheets: it says which one"


def test_an_excel_book_with_another_name_is_still_a_book(tmp_path):
    path = excel_book(tmp_path / "x.xlsx", [["Nombre"], ["Ana"]])
    renamed = path.rename(tmp_path / "x.csv")
    assert series.read_table(renamed).rows[0][0] == "Ana"
    assert series.read_table(renamed).name == "x.csv", "one sheet: no sheet name"


def test_cell_texts():
    import datetime

    assert series.cell_text(None) == ""
    assert series.cell_text(3.0) == "3"
    assert series.cell_text(0.1 + 0.2) == "0,3"
    assert series.cell_text(1234.567, "0.00") == "1234,57"
    assert series.cell_text(datetime.datetime(2026, 1, 2, 9, 30)) == "02/01/2026 09:30"
    assert series.cell_text(datetime.date(2026, 1, 2)) == "02/01/2026"


def test_a_postal_code_keeps_the_zeros_its_format_shows(tmp_path):
    """Barcelona's «08001» is kept by Excel as 8001 with the format «00000»."""
    assert series.cell_text(8001, "00000") == "08001"
    assert series.cell_text(5, "000") == "005"
    assert series.cell_text(123456, "00000") == "123456"
    path = excel_book(tmp_path / "cp.xlsx", [["Nombre", "CP"], ["Ana", 8001]])
    import openpyxl

    book = openpyxl.load_workbook(path)
    book.active["B2"].number_format = "00000"
    book.save(path)
    assert series.read_table(path).rows[0][:2] == ("Ana", "08001")


def test_twenty_clients_from_excel(sample, tmp_path):
    rows = [["nombre", "dni", "provincia", "acepto"]]
    rows += [[f"Cliente {n}", f"{n}X", "Madrid", "x" if n % 2 else None] for n in range(20)]
    path = excel_book(tmp_path / "t.xlsx", rows)
    table = series.read_table(path)
    source = Source(sample("formulario.pdf"))
    report = series.fill(source, table, plan_for(series.look(source), table, tmp_path / "out"))
    assert len(report.written) == 20
    with pymupdf.open(report.written[1]) as doc:
        values = {f.name: f.value for f in forms.page_fields(doc, 0)}
    assert values["nombre"] == "Cliente 1" and values["acepto"] == "Yes"


def test_a_book_with_a_cell_typed_far_away_is_read_quickly(tmp_path):
    # Review R.2: the sheet then says it reaches XFD1048576, and every row was
    # read 16,384 cells long (minutes, and all the memory).
    import io

    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Nombre", "DNI"])
    sheet.append(["Ana", "1X"])
    sheet["XFD1048576"] = "perdido"
    data = io.BytesIO()
    book.save(data)
    data.seek(0)
    table = series.read_book(data, "lejos")
    assert table.columns[:2] == ("Nombre", "DNI")
    assert table.rows[0][:2] == ("Ana", "1X")


def test_money_and_long_dates_as_excel_shows_them():
    import datetime

    euros = '#,##0.00\\ "€"'
    assert series.cell_text(1234.5, euros) == "1.234,50 €"
    assert series.cell_text(1000000, euros) == "1.000.000,00 €"
    assert series.cell_text(99, "#,##0.00\\ [$€-C0A]") == "99,00 €"
    assert series.cell_text(-1234.5, "[$$-409]#,##0.00") == "-$1.234,50"
    assert series.cell_text(1500, "#,##0") == "1.500"
    day = datetime.datetime(2026, 3, 1)
    assert series.cell_text(day, 'd" de "mmmm" de "yyyy') == "1 de marzo de 2026"


def test_the_rows_asked_for_have_the_numbers_of_excel():
    from app.core.printing import PageRangeError

    table = series.parse_table("Nombre\nAna\n\nJon\nMiren\n")
    assert [table.number(row) for row in range(3)] == [2, 4, 5]
    assert series.chosen_rows(table, " ") is None
    assert series.chosen_rows(table, "3-5") == (1, 2)
    assert series.chosen_rows(table, "2, 5") == (0, 2)
    for wrong in ("1", "3", "9", "Ana"):  # the names of the columns, an empty row…
        with pytest.raises(PageRangeError):
            series.chosen_rows(table, wrong)
    plan = Plan((), (), "", "", rows=(1,))
    assert Plan.from_text(plan.as_text(table))[1].numbers == table.numbers
