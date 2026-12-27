"""Taking the data out of a form, bringing them back, and emptying it."""

import pymupdf
import pytest

from app.core import form_data, forms, saving, series
from app.core.commands import command_from_dict
from app.core.form_data import Data, bring, emptying, read, read_answers, write
from app.core.forms import CHECK, COMBO, LIST, RADIO, TEXT, FillField, FillFields

NOTE = "Portal 2 (izq.)\nTimbre \\ «B»; 3,5 €"


def _field(page, name, kind, top, **what):
    widget = pymupdf.Widget()
    widget.field_type = kind
    widget.field_name = name
    widget.rect = pymupdf.Rect(50, top, 250, top + what.pop("height", 20))
    for key, value in what.items():
        setattr(widget, key, value)
    page.add_widget(widget)
    return next(w.xref for w in doc_widgets(page) if w.field_name == name)


def doc_widgets(page):
    return list(page.widgets())


@pytest.fixture
def form():
    """A form with every kind of field, on two pages."""
    doc = pymupdf.open()
    page = doc.new_page()
    _field(page, "datos.nombre", pymupdf.PDF_WIDGET_TYPE_TEXT, 40, field_label="Nombre completo")
    _field(page, "datos.cp", pymupdf.PDF_WIDGET_TYPE_TEXT, 70, text_maxlen=5)
    _field(page, "acepto", pymupdf.PDF_WIDGET_TYPE_CHECKBOX, 100)
    country = _field(
        page,
        "pais",
        pymupdf.PDF_WIDGET_TYPE_COMBOBOX,
        130,
        choice_values=[("ES", "España"), ("PT", "Portugal")],
    )
    owner = forms.field_object(doc, country)
    doc.xref_set_key(owner, "V", "(ES)")
    doc.xref_set_key(owner, "DV", "(ES)")
    _field(
        page,
        "dias",
        pymupdf.PDF_WIDGET_TYPE_LISTBOX,
        160,
        height=70,
        choice_values=[("1", "lunes"), ("2", "martes"), ("3", "jueves")],
        field_flags=1 << 21,
    )
    page = doc.new_page()
    _field(page, "notas", pymupdf.PDF_WIDGET_TYPE_TEXT, 40, height=80, field_flags=1 << 12)
    _field(page, "clave", pymupdf.PDF_WIDGET_TYPE_TEXT, 140, field_flags=1 << 13)
    _field(
        page,
        "registro",
        pymupdf.PDF_WIDGET_TYPE_TEXT,
        170,
        field_flags=1,
        field_value="R-1",
    )
    for index, top in enumerate((200, 230)):
        _field(page, "estado", pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON, top)
        xref = [w.xref for w in page.widgets() if w.field_name == "estado"][index]
        for key in ("AP/N", "AP/D"):
            kind, value = doc.xref_get_key(xref, key)
            if kind == "dict":
                for made in ("/Yes", "/None"):
                    value = value.replace(made, ("/Casad#ED#73#69#6Do", "/Soltero")[index])
                doc.xref_set_key(xref, key, value)
        doc.xref_set_key(xref, "AS", "/Off")
    data = doc.tobytes()
    return pymupdf.open(stream=data, filetype="pdf")


FILLED = {
    "datos.nombre": "Íñigo Pérez, S. L.",
    "datos.cp": "08001",
    "acepto": "Yes",
    "pais": "Portugal",
    "dias": "lunes\njueves",
    "notas": NOTE,
    "clave": "secreta",
    "estado": "Casad#EDsimo",
}


def values(doc):
    return {answer.name: answer.value for answer in read_answers(doc)}


def fill(doc):
    found = {answer.name: answer for answer in read_answers(doc)}
    order = FillFields(
        tuple(
            FillField(found[name].page, name, found[name].kind, found[name].value, value)
            for name, value in FILLED.items()
        )
    )
    order.apply(doc)
    assert {name: values(doc)[name] for name in FILLED} == FILLED
    return order


def test_every_field_is_read_once(form):
    found = {answer.name: answer for answer in read_answers(form)}
    assert set(found) == {*FILLED, "registro"}
    assert [found[name].kind for name in ("datos.nombre", "acepto", "pais", "dias", "estado")] == [
        TEXT,
        CHECK,
        COMBO,
        LIST,
        RADIO,
    ]
    assert found["pais"].codes == ("ES", "PT") and found["pais"].empty == "España"
    assert found["estado"].choices == ("Casad#EDsimo", "Soltero")
    assert found["registro"].read_only and found["clave"].password


@pytest.mark.parametrize("kind", form_data.KINDS)
def test_taken_out_emptied_and_brought_back(form, tmp_path, kind):
    fill(form)
    path = tmp_path / f"datos{kind}"
    assert write(read_answers(form), path, "solicitud.pdf") == 8, "all but the password"
    assert [file.name for file in tmp_path.iterdir()] == [path.name]
    assert b"secreta" not in path.read_bytes()

    order = emptying(read_answers(form))
    order = command_from_dict(order.to_dict())
    order.apply(form)
    emptied = values(form)
    assert emptied.pop("pais") == "España", "what the form itself brings"
    assert emptied.pop("registro") == "R-1", "it cannot be changed: it stays"
    assert not any(emptied.values())
    assert emptying(read_answers(form)) is None

    outcome = bring(read_answers(form), read(path))
    assert outcome.changed == 7 and not outcome.unknown and not outcome.problems
    outcome.order.apply(form)
    assert values(form) == {**FILLED, "clave": "", "registro": "R-1"}
    outcome.order.undo(form)
    order.undo(form)
    assert values(form) == {**FILLED, "registro": "R-1"}, "undone, everything is as it was"
    assert bring(read_answers(form), read(path)).order is None, "it has them already"


def test_the_standard_files_have_the_codes_and_the_tree_of_names(form, tmp_path):
    fill(form)
    write(read_answers(form), tmp_path / "d.xfdf", "a & b.pdf")
    text = (tmp_path / "d.xfdf").read_text("utf-8")
    assert '<f href="a &amp; b.pdf"/>' in text
    assert '<field name="datos">\n      <field name="nombre">' in text
    assert "<value>PT</value>" in text and "<value>1</value>" in text
    assert "<value>Casadísimo</value>" in text
    write(read_answers(form), tmp_path / "d.fdf")
    data = (tmp_path / "d.fdf").read_bytes()
    assert data.startswith(b"%FDF-1.2\n") and b"/V /Casad#EDsimo" in data
    assert b"/V [(1) (3)]" in data and b"/T (datos) /Kids [" in data


def test_the_table_is_the_one_of_rellenar_en_serie(form, tmp_path):
    fill(form)
    write(read_answers(form), tmp_path / "d.csv")
    table = series.read_table(tmp_path / "d.csv")
    row = dict(zip(table.columns, table.rows[0], strict=True))
    assert row["acepto"] == "Sí" and row["dias"] == "lunes; jueves"
    assert row["estado"] == "Casadísimo" and row["notas"] == NOTE
    (tmp_path / "formulario.pdf").write_bytes(form.tobytes())
    order = emptying(read_answers(form))
    order.apply(form)
    blank = tmp_path / "vacio.pdf"
    blank.write_bytes(form.tobytes())
    source = series.Source(blank, None)
    template = series.look(source)
    chosen = series.guess(template, table)
    plan = series.Plan(
        places=template.places,
        columns=tuple(chosen.get(place.id, -1) for place in template.places),
        folder=str(tmp_path / "salen"),
        stem="copia",
        name_column=0,
    )
    report = series.fill(source, table, plan)
    assert not report.problems
    with pymupdf.open(report.written[0]) as made:
        assert values(made) == {**FILLED, "clave": "", "registro": "R-1"}


def test_an_excel_book_keeps_the_zeros_and_is_never_a_formula(form, tmp_path):
    import openpyxl

    FillField(0, "datos.nombre", TEXT, "", "=1+1").apply(form)
    FillField(0, "datos.cp", TEXT, "", "00800").apply(form)
    write(read_answers(form), tmp_path / "d.xlsx")
    sheet = openpyxl.load_workbook(tmp_path / "d.xlsx").active
    assert [sheet.cell(2, n).value for n in (1, 2)] == ["=1+1", "00800"]
    assert sheet.cell(2, 1).data_type == "s"


def test_what_cannot_go_in_a_field_is_said(form):
    data = Data(
        (
            ("Nombre completo", ("Ana",)),  # by its label
            ("CP", ("480011",)),
            ("Acepto", ("x",)),
            ("País", ("Francia",)),
            ("dias", ("martes; domingo",)),
            ("registro", ("R-2",)),
            ("teléfono", ("600",)),
            ("fax", ("",)),
        )
    )
    outcome = bring(read_answers(form), data)
    assert outcome.unknown == ("teléfono",), "an empty one does not matter"
    assert outcome.problems == (
        (form_data.TOO_LONG, "cp", "480011"),
        (form_data.NOT_A_CHOICE, "pais", "Francia"),
        (form_data.NOT_A_CHOICE, "dias", "martes; domingo"),
        (form_data.LOCKED, "registro", "R-2"),
    )
    assert [(fill.name, fill.after) for fill in outcome.order.fills] == [
        ("datos.nombre", "Ana"),
        ("acepto", "Yes"),
    ]


def test_an_empty_cell_of_a_table_leaves_the_field_and_an_fdf_empties_it(form):
    FillField(0, "datos.nombre", TEXT, "", "Ana").apply(form)
    answers = read_answers(form)
    assert bring(answers, Data((("datos.nombre", ("",)),))).order is None
    outcome = bring(answers, Data((("datos.nombre", ("",)),), coded=True))
    assert outcome.order.fills[0].after == ""


def test_an_fdf_of_acrobat(form):
    """Names in one go or in a tree, texts in every way they are written, an
    object apart and a value in a compressed stream."""
    import zlib

    packed = zlib.compress(b"una nota")
    data = (
        b"%FDF-1.2\r%\xe2\xe3\xcf\xd3\r\n"
        b"1 0 obj\r<</FDF<</Fields[<</T(datos)/Kids[2 0 R<</T(cp)/V<3438303031>>>]>>"
        b"<</T(acepto)/V/Yes>><</T(dias)/V[(1)(2)]>><</T(estado)/V/Casad#EDsimo>>"
        b"<</T(notas)/V 3 0 R>><</T(boton)>>]/F(C:\\\\a.pdf)>>/Type/Catalog>>\rendobj\r"
        b"2 0 obj\r<</T(nombre)/V(\xcd\\361igo \\(\xa0\\) \\\r\nP(x)rez)>>\rendobj\r"
        b"3 0 obj\r<</Filter/FlateDecode/Length " + str(len(packed)).encode() + b">>stream\r\n"
    )
    data += packed + b"\r\nendstream\rendobj\rtrailer\r\n<</Root 1 0 R>>\r\n%%EOF\r\n"
    found = dict(form_data.parse_fdf(data).values)
    assert found == {
        "datos.nombre": ("Íñigo (€) P(x)rez",),
        "datos.cp": ("48001",),
        "acepto": ("Yes",),
        "dias": ("1", "2"),
        "estado": ("Casadísimo",),
        "notas": ("una nota",),
    }
    outcome = bring(read_answers(form), form_data.parse_fdf(data))
    assert outcome.changed == 6 and not outcome.problems


@pytest.mark.parametrize(
    "data",
    [
        b"%FDF-1.2",
        b"%FDF-1.2\n1 0 obj << /FDF << /Fields [ << /T (a",
        b"%FDF-1.2\n1 0 obj << /FDF << /Fields 1 0 R >> >> endobj trailer << /Root 1 0 R >>",
        b"%FDF-1.2\n" + b"[" * 5000,
        b"%FDF-1.2\n1 0 obj << /FDF << /Annots [] >> >> endobj",
        b"<html><body>hola</body></html>",
        b"<xfdf",
        b'<!DOCTYPE x [<!ENTITY a "b">]><xfdf><fields><field name="n"><value>&a;</value>'
        b"</field></fields></xfdf>",
        b"%PDF-1.7 nada",
    ],
)
def test_a_file_without_data_is_said(tmp_path, data):
    path = tmp_path / "datos.fdf"
    path.write_bytes(data)
    with pytest.raises(form_data.DataError):
        read(path)


def test_from_another_pdf_with_the_same_form(form, tmp_path):
    blank = form.tobytes()
    fill(form)
    path = tmp_path / "relleno.pdf"
    path.write_bytes(form.tobytes())
    with pymupdf.open(stream=blank, filetype="pdf") as other:
        bring(read_answers(other), read(path)).order.apply(other)
        assert values(other) == {**FILLED, "clave": "", "registro": "R-1"}


def test_a_table_with_several_rows_and_one_written_downwards(form, tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("nombre;cp\nAna;48001\nBea;28001\n", "utf-8")
    table = read(path)
    assert isinstance(table, series.Table)
    outcome = bring(read_answers(form), form_data.from_row(table, 1))
    assert [fill.after for fill in outcome.order.fills] == ["Bea", "28001"]
    assert form_data.standing(table, read_answers(form)) is None
    path.write_text("Nombre completo;Ana\nCP;48001\nAcepto;Sí\n", "utf-8")
    data = form_data.standing(read(path), read_answers(form))
    outcome = bring(read_answers(form), data)
    assert [fill.after for fill in outcome.order.fills] == ["Ana", "48001", "Yes"]


def test_a_folder_where_it_cannot_be_written(form, tmp_path):
    with pytest.raises(saving.SaveError):
        write(read_answers(form), tmp_path / "no" / "d.csv")


def test_amounts_go_out_as_they_are_written_and_totals_are_worked_out(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    euros = 'AFNumber_Format(2, 2, 0, 0, " €", false);'
    _field(page, "a", pymupdf.PDF_WIDGET_TYPE_TEXT, 40, script_format=euros)
    _field(page, "b", pymupdf.PDF_WIDGET_TYPE_TEXT, 70, script_format=euros)
    _field(
        page,
        "total",
        pymupdf.PDF_WIDGET_TYPE_TEXT,
        100,
        script_format=euros,
        script_calc='AFSimple_Calculate("SUM", new Array("a", "b"));',
        field_flags=1,
    )
    total = next(w.xref for w in page.widgets() if w.field_name == "total")
    if not forms.form_calc.calculated_fields(doc):
        doc.xref_set_key(
            doc.pdf_catalog(), "AcroForm/CO", f"[{forms.field_object(doc, total)} 0 R]"
        )
    FillField(0, "a", TEXT, "", "1234.5").apply(doc)
    FillField(0, "b", TEXT, "", "1.234").apply(doc)
    before = values(doc)
    assert before == {"a": "1234.5", "b": "1.234", "total": "1235.734"}
    for kind in form_data.KINDS:
        path = tmp_path / f"t{kind}"
        write(read_answers(doc), path)
        order = emptying(read_answers(doc))
        order.apply(doc)
        assert not values(doc)["a"] and values(doc)["total"] in ("", "0")
        bring(read_answers(doc), read(path)).order.apply(doc)
        assert values(doc) == before, kind
    assert series.read_table(tmp_path / "t.csv").rows[0][:2] == ("1234,5", "1,234")
