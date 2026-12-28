"""«Crear formulario» (R.9): fields put on a PDF, moved, changed and taken away."""

from dataclasses import replace

import pymupdf
import pytest

from app.core import form_design as design
from app.core.commands import CommandError, Together, command_from_dict
from app.core.form_design import (
    CHECK,
    COMBO,
    DATE,
    LIST,
    RADIO,
    SIGNATURE,
    TEXT,
    AddField,
    EditField,
    FieldSpec,
    MoveField,
    RemoveField,
    page_design_fields,
)
from app.core.forms import FillField, page_fields
from app.core.signing import empty_signature_fields


def blank(pages: int = 1, rotation: int = 0):
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page()
        page.set_rotation(rotation)
    return doc


def every_kind() -> list[AddField]:
    return [
        AddField(0, FieldSpec(TEXT, "Nombre", (50, 50, 250, 70), label="Tu nombre")),
        AddField(0, FieldSpec(CHECK, "Acepto", (50, 80, 62, 92), on="Sí")),
        AddField(0, FieldSpec(RADIO, "Sexo", (50, 100, 62, 112), on="Mujer")),
        AddField(0, FieldSpec(RADIO, "Sexo", (80, 100, 92, 112), on="Hombre")),
        AddField(
            0, FieldSpec(COMBO, "Provincia", (50, 120, 200, 140), choices=("Álava", "Bizkaia"))
        ),
        AddField(0, FieldSpec(LIST, "Turno", (250, 120, 350, 180), choices=("Mañana", "Tarde"))),
        AddField(
            0,
            FieldSpec(DATE, "Fecha", (50, 150, 150, 170), date_format="dd/mm/yyyy", required=True),
        ),
        AddField(0, FieldSpec(SIGNATURE, "Firma", (50, 200, 250, 250))),
    ]


def by_name(doc, page=0):
    found = {}
    for field in page_design_fields(doc, page):
        found.setdefault(field.spec.name, []).append(field)
    return found


def test_every_kind_of_field_is_put_and_read_back(tmp_path):
    doc = blank()
    for order in every_kind():
        assert order.apply(doc) == [0]
    found = by_name(doc)
    assert [found[name][0].spec.kind for name in ("Nombre", "Acepto", "Provincia", "Turno")] == [
        TEXT,
        CHECK,
        COMBO,
        LIST,
    ]
    assert found["Nombre"][0].spec.label == "Tu nombre"
    assert found["Acepto"][0].spec.on == "Si", "a value fit to be a PDF name"
    assert [field.spec.on for field in found["Sexo"]] == ["Mujer", "Hombre"]
    assert found["Sexo"][0].shared == 2
    assert found["Provincia"][0].spec.choices == ("Álava", "Bizkaia")
    assert found["Fecha"][0].spec.kind == DATE and found["Fecha"][0].spec.required
    assert found["Firma"][0].spec.kind == SIGNATURE and not found["Firma"][0].locked
    assert doc.get_sigflags() == 1, "a place to sign: the document is not signed"
    path = tmp_path / "formulario.pdf"
    doc.save(path)
    # It is a form every reader fills: this program's own filling sees it.
    with pymupdf.open(path) as saved:
        kinds = {(field.name, field.kind) for field in page_fields(saved, 0)}
        assert ("Nombre", "text") in kinds and ("Sexo", "radio") in kinds
        form, path_key = design._acroform(saved)
        assert saved.xref_get_key(form, path_key + "DR/Font/Helv")[0] != "null"
        assert saved.xref_get_key(saved.page_xref(0), "Tabs") == ("name", "/R")
    # And signing with a certificate finds the empty place to sign.
    assert [name for name, _page, _box in empty_signature_fields(path)] == ["Firma"]


def test_options_of_a_group_are_one_answer():
    doc = blank()
    for order in every_kind():
        order.apply(doc)
    FillField(0, "Sexo", RADIO, "", "Hombre").apply(doc)
    chosen = [(field.on, field.checked) for field in page_fields(doc, 0) if field.kind == RADIO]
    assert chosen == [("Mujer", False), ("Hombre", True)]
    FillField(0, "Sexo", RADIO, "Hombre", "Mujer").apply(doc)
    chosen = [(field.on, field.checked) for field in page_fields(doc, 0) if field.kind == RADIO]
    assert chosen == [("Mujer", True), ("Hombre", False)]


def test_a_date_field_is_written_as_its_format():
    doc = blank()
    AddField(0, FieldSpec(DATE, "Fecha", (50, 150, 150, 170), date_format="dd/mm/yyyy")).apply(doc)
    field = next(field for field in page_fields(doc, 0) if field.name == "Fecha")
    assert field.format is not None and field.format.pattern == "dd/mm/yyyy"


def test_adding_is_undone_and_done_again():
    doc = blank()
    orders = every_kind()
    for order in orders:
        order.apply(doc)
    for order in reversed(orders):
        order.undo(doc)
    assert page_design_fields(doc, 0) == []
    assert doc.xref_get_key(doc.pdf_catalog(), "AcroForm/Fields") == ("array", "[]")
    for order in orders:
        order.apply(doc)
    assert len(page_design_fields(doc, 0)) == len(orders)


def test_a_field_is_moved_and_resized_and_back():
    doc = blank()
    AddField(0, FieldSpec(TEXT, "Nombre", (50, 50, 250, 70))).apply(doc)
    field = page_design_fields(doc, 0)[0]
    moving = MoveField(0, field.xref, field.spec, (60, 60, 260, 80))
    moving.apply(doc)
    assert page_design_fields(doc, 0)[0].spec.rect == (60, 60, 260, 80)
    moving.undo(doc)
    assert page_design_fields(doc, 0)[0].spec.rect == (50, 50, 250, 70)
    growing = MoveField(0, field.xref, field.spec, (50, 50, 300, 90))
    growing.apply(doc)
    assert page_design_fields(doc, 0)[0].spec.rect == (50, 50, 300, 90)
    growing.undo(doc)
    assert page_design_fields(doc, 0)[0].spec.rect == (50, 50, 250, 70)


def test_a_check_box_moved_keeps_its_value_name():
    doc = blank()
    AddField(0, FieldSpec(CHECK, "Acepto", (50, 80, 62, 92), on="Si")).apply(doc)
    field = page_design_fields(doc, 0)[0]
    MoveField(0, field.xref, field.spec, (50, 80, 70, 100)).apply(doc)
    assert page_design_fields(doc, 0)[0].spec.on == "Si"
    FillField(0, "Acepto", CHECK, "", "Si").apply(doc)
    assert next(f for f in page_fields(doc, 0)).checked


def test_what_a_field_is_like_changes_in_place_and_back():
    doc = blank()
    AddField(0, FieldSpec(TEXT, "Nombre", (50, 50, 250, 70))).apply(doc)
    field = page_design_fields(doc, 0)[0]
    wanted = replace(
        field.spec,
        name="Apellidos",
        label="Tus dos apellidos",
        required=True,
        multiline=True,
        max_length=40,
        align=1,
        font_size=12.0,
        border=False,
    )
    editing = EditField(0, field.xref, field.spec, wanted)
    editing.apply(doc)
    now = page_design_fields(doc, 0)[0]
    assert now.xref == field.xref, "the same field, changed"
    assert now.spec == replace(wanted, rect=now.spec.rect)
    assert next(f for f in page_fields(doc, 0)).multiline
    editing.undo(doc)
    assert page_design_fields(doc, 0)[0].spec == field.spec


def test_a_list_gets_other_choices():
    doc = blank()
    AddField(0, FieldSpec(COMBO, "Provincia", (50, 50, 250, 70), choices=("A", "B"))).apply(doc)
    field = page_design_fields(doc, 0)[0]
    EditField(
        0,
        field.xref,
        field.spec,
        replace(field.spec, choices=("Álava", "Bizkaia", "Gipuzkoa"), editable=True),
    ).apply(doc)
    now = page_design_fields(doc, 0)[0]
    assert now.spec.choices == ("Álava", "Bizkaia", "Gipuzkoa") and now.spec.editable
    assert next(f for f in page_fields(doc, 0)).editable


def test_another_kind_is_another_field_and_back():
    doc = blank()
    AddField(0, FieldSpec(TEXT, "Cuándo", (50, 50, 250, 70), value="hola")).apply(doc)
    field = page_design_fields(doc, 0)[0]
    editing = EditField(
        0,
        field.xref,
        field.spec,
        replace(field.spec, kind=DATE, date_format="d mmmm yyyy", value=""),
    )
    editing = editing.prepared(doc)
    editing.apply(doc)
    assert [(f.spec.kind, f.spec.date_format) for f in page_design_fields(doc, 0)] == [
        (DATE, "d mmmm yyyy")
    ]
    editing.undo(doc)
    back = page_design_fields(doc, 0)
    assert [(f.spec.kind, f.spec.value) for f in back] == [(TEXT, "hola")]


def test_an_option_goes_to_another_group():
    doc = blank()
    for on, x in (("1", 50), ("2", 80)):
        AddField(0, FieldSpec(RADIO, "A", (x, 50, x + 12, 62), on=on)).apply(doc)
    AddField(0, FieldSpec(RADIO, "B", (50, 90, 62, 102), on="1")).apply(doc)
    second = by_name(doc)["A"][1]
    editing = EditField(
        0, second.xref, second.spec, replace(second.spec, name="B", on="2")
    ).prepared(doc)
    editing.apply(doc)
    found = by_name(doc)
    assert [f.spec.on for f in found["A"]] == ["1"]
    assert sorted(f.spec.on for f in found["B"]) == ["1", "2"]
    editing.undo(doc)
    found = by_name(doc)
    assert [f.spec.on for f in found["A"]] == ["1", "2"]


def test_a_field_taken_away_comes_back_exactly_even_after_saving(tmp_path, full_form):
    with pymupdf.open(full_form) as doc:
        before = page_design_fields(doc, 0)
        field = next(f for f in before if f.spec.name == "provincia")
        removing = RemoveField(0, field.xref, field.spec).prepared(doc)
        assert removing.kept
        assert command_from_dict(removing.to_dict()) == removing
        removing.apply(doc)
        assert "provincia" not in by_name(doc)
        doc.save(tmp_path / "sin.pdf", garbage=1)  # its objects leave the file
        removing.undo(doc)
        assert page_design_fields(doc, 0) == before
        doc.save(tmp_path / "con.pdf", garbage=1)
    with pymupdf.open(tmp_path / "con.pdf") as saved:
        assert any(f.name == "provincia" and f.kind == COMBO for f in page_fields(saved, 0))


def test_one_option_of_a_group_taken_away_leaves_the_others():
    doc = blank()
    for on, x in (("1", 50), ("2", 80), ("3", 110)):
        AddField(0, FieldSpec(RADIO, "A", (x, 50, x + 12, 62), on=on)).apply(doc)
    middle = by_name(doc)["A"][1]
    removing = RemoveField(0, middle.xref, middle.spec).prepared(doc)
    removing.apply(doc)
    assert [f.spec.on for f in by_name(doc)["A"]] == ["1", "3"]
    removing.undo(doc)
    assert sorted(f.spec.on for f in by_name(doc)["A"]) == ["1", "2", "3"]


def test_orders_are_written_down_and_read_back():
    doc = blank()
    for order in every_kind():
        assert command_from_dict(order.to_dict()) == order
    AddField(0, FieldSpec(TEXT, "Nombre", (50, 50, 250, 70))).apply(doc)
    field = page_design_fields(doc, 0)[0]
    for order in (
        MoveField(0, field.xref, field.spec, (1, 2, 3, 4)),
        EditField(0, field.xref, field.spec, replace(field.spec, name="Otro")),
        Together(tuple(every_kind())),
    ):
        assert command_from_dict(order.to_dict()) == order


def test_fields_are_put_on_a_turned_page_where_they_are_seen():
    doc = blank(rotation=90)
    AddField(0, FieldSpec(TEXT, "Nombre", (50, 60, 250, 80))).apply(doc)
    assert page_design_fields(doc, 0)[0].spec.rect == pytest.approx((50, 60, 250, 80))
    assert next(f for f in page_fields(doc, 0)).rect == pytest.approx((50, 60, 250, 80))


def test_a_signed_signature_is_never_touched(sample):
    with pymupdf.open(sample("firmado.pdf")) as doc:
        signed = [
            field
            for page in range(doc.page_count)
            for field in page_design_fields(doc, page)
            if field.spec.kind == SIGNATURE
        ]
        assert signed and all(field.locked and not field.editable for field in signed)
        field = signed[0]
        with pytest.raises(CommandError):
            RemoveField(field.page, field.xref, field.spec).apply(doc)
        with pytest.raises(CommandError):
            MoveField(field.page, field.xref, field.spec, (0, 0, 50, 50)).apply(doc)


def test_names_are_never_repeated():
    taken = {"Nombre", "Nombre 2", "Texto 1"}
    assert design.free_name("Nombre", taken) == "Nombre 3"
    assert design.free_name("Texto 1", taken) == "Texto 2"
    assert design.free_name("DNI:", taken) == "DNI"
    assert design.clean_name("  datos.nombre  ") == "datos_nombre"
    assert design.state_name("Opción 2") == "Opcion_2"
    assert design.state_name("") == "Si"


def test_names_of_every_field_of_the_document(full_form):
    with pymupdf.open(full_form) as doc:
        names = design.field_names(doc)
    assert names["provincia"] == COMBO and names["grupo"] == RADIO


def test_a_field_named_elsewhere_keeps_its_family_name():
    doc = blank()
    AddField(0, FieldSpec(TEXT, "nombre", (50, 50, 250, 70))).apply(doc)
    # Made by another program: "datos.nombre" (a family of fields).
    field = page_design_fields(doc, 0)[0]
    owner = design._field_object(doc, field.xref)
    parent = doc.get_new_xref()
    doc.update_object(parent, f"<</T(datos)/Kids[{owner} 0 R]>>")
    doc.xref_set_key(owner, "Parent", f"{parent} 0 R")
    form, key = design._acroform(doc)
    doc.xref_set_key(form, key + "Fields", f"[{parent} 0 R]")
    field = page_design_fields(doc, 0)[0]
    assert field.spec.name == "datos.nombre"
    EditField(0, field.xref, field.spec, replace(field.spec, name="datos.apellido")).apply(doc)
    assert page_design_fields(doc, 0)[0].spec.name == "datos.apellido"


def test_new_spec_is_put_inside_the_page():
    spec = design.new_spec(TEXT, "x", 590, 830, (595, 842))
    x0, y0, x1, y1 = spec.rect
    assert x1 <= 595 and y1 <= 842 and x1 - x0 == 150
    assert design.fitted_rect((10, 10, 11, 11), (595, 842)) == (10, 10, 16, 16)


def test_settings_have_coherent_defaults(tmp_path):
    from app.core.settings import Settings

    settings = Settings(tmp_path / "ajustes.json")
    assert design.find_on_start(settings) and design.border_wanted(settings)
    assert design.font_size_wanted(settings) == 0.0
    assert design.date_format_wanted(settings) == "dd/mm/yyyy"
    settings.set(design.FONT_SIZE_SETTING, "rubbish")
    settings.set(design.DATE_FORMAT_SETTING, "yy")
    assert design.font_size_wanted(settings) == 0.0
    assert design.date_format_wanted(settings) == "dd/mm/yyyy"


def test_a_text_field_can_have_a_cell_for_each_letter():
    doc = blank()
    spec = FieldSpec(TEXT, "DNI", (50, 50, 230, 70), max_length=9)
    AddField(0, spec).apply(doc)
    (field,) = page_design_fields(doc, 0)
    assert not field.spec.comb
    order = design.EditField(0, field.xref, field.spec, replace(field.spec, comb=True))
    order.apply(doc)
    (field,) = page_design_fields(doc, 0)
    assert field.spec.comb and page_fields(doc, 0)[0].comb
    FillField(0, "DNI", "text", "", "12345678Z").apply(doc)
    letters = doc[0].get_text("rawdict")["blocks"][0]["lines"][0]["spans"]
    starts = [char["origin"][0] for span in letters for char in span["chars"]]
    assert starts[-1] - starts[0] > 140, "one in each cell"
    order.undo(doc)
    assert not page_design_fields(doc, 0)[0].spec.comb


def test_the_engines_sign_flag_is_not_drawn_over_an_empty_signature(tmp_path):
    from app.core.render_service import render_page

    doc = blank()
    AddField(0, FieldSpec(SIGNATURE, "Firma", (50, 200, 250, 250), border=False)).apply(doc)
    (field,) = page_design_fields(doc, 0)
    before = doc.xref_object(field.xref)
    for annotations in (True, False):
        picture = render_page(doc, 0, 1.0, annotations=annotations)
        assert set(picture.samples) == {255}, "nothing there, as in the PDF"
    assert doc.xref_object(field.xref) == before
    assert page_design_fields(doc, 0) == [field]
