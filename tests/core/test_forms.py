"""Tests for reading and filling the fields of a PDF form."""

import pymupdf
import pytest

from app.core.commands import CommandError, command_from_dict
from app.core.forms import (
    CHECK,
    COMBO,
    LIST,
    RADIO,
    TEXT,
    FillField,
    field_object,
    page_fields,
)
from app.core.my_data import datum_for


def fields_by_name(doc):
    found = {}
    for field in page_fields(doc, 0):
        found.setdefault(field.name, []).append(field)
    return found


def test_every_kind_of_field_is_read(full_form):
    with pymupdf.open(full_form) as doc:
        found = fields_by_name(doc)
    assert found["nombre"][0].kind == TEXT and found["nombre"][0].value == ""
    assert found["observaciones"][0].multiline
    assert found["provincia"][0].kind == COMBO
    assert found["provincia"][0].choices == ("Álava", "Bizkaia", "Gipuzkoa", "Madrid", "A Coruña")
    assert found["acepto"][0].kind == CHECK and found["acepto"][0].on == "Yes"
    assert not found["acepto"][0].checked
    assert [(field.kind, field.on) for field in found["grupo"]] == [(RADIO, "uno"), (RADIO, "dos")]
    assert found["turno"][0].kind == LIST and found["turno"][0].value == "Mañana"
    tops = [field.rect[1] for field in page_fields(pymupdf.open(full_form), 0)]
    assert tops == sorted(tops), "in the order of the form"


def test_a_field_filled_is_saved_as_a_standard_form_and_undone(full_form, tmp_path):
    with pymupdf.open(full_form) as doc:
        order = FillField(0, "nombre", TEXT, "", "Íñigo Pérez Muñoz")
        assert command_from_dict(order.to_dict()) == order
        assert order.apply(doc) == [0]
        assert fields_by_name(doc)["nombre"][0].value == "Íñigo Pérez Muñoz"
        doc.save(tmp_path / "relleno.pdf")
        order.undo(doc)
        assert fields_by_name(doc)["nombre"][0].value == ""
    with pymupdf.open(tmp_path / "relleno.pdf") as saved:
        widget = next(w for w in saved[0].widgets() if w.field_name == "nombre")
        assert widget.field_value == "Íñigo Pérez Muñoz"
        assert "Muñoz" in saved[0].get_text(), "its look is drawn: every reader shows it"


def test_check_boxes_lists_and_options(full_form):
    with pymupdf.open(full_form) as doc:
        FillField(0, "acepto", CHECK, "", "Yes").apply(doc)
        FillField(0, "provincia", COMBO, "", "Bizkaia").apply(doc)
        FillField(0, "turno", LIST, "Mañana", "Tarde").apply(doc)
        FillField(0, "grupo", RADIO, "", "dos").apply(doc)
        found = fields_by_name(doc)
        assert found["acepto"][0].checked
        assert found["provincia"][0].value == "Bizkaia"
        assert found["turno"][0].value == "Tarde"
        assert [field.checked for field in found["grupo"]] == [False, True]
        FillField(0, "grupo", RADIO, "dos", "uno").apply(doc)
        assert [field.checked for field in fields_by_name(doc)["grupo"]] == [True, False]
        FillField(0, "grupo", RADIO, "dos", "uno").undo(doc)
        assert [field.checked for field in fields_by_name(doc)["grupo"]] == [False, True]
        FillField(0, "acepto", CHECK, "", "Yes").undo(doc)
        assert not fields_by_name(doc)["acepto"][0].checked


def test_a_field_that_is_not_there_is_an_error(full_form):
    with pymupdf.open(full_form) as doc, pytest.raises(CommandError):
        FillField(0, "no_existe", TEXT, "", "x").apply(doc)


def test_on_a_page_kept_turned_the_field_is_where_it_is_seen(full_form):
    with pymupdf.open(full_form) as doc:
        straight = fields_by_name(doc)["nombre"][0].rect
        doc[0].set_rotation(90)
        turned = fields_by_name(doc)["nombre"][0].rect
    width = turned[2] - turned[0]
    assert width == pytest.approx(straight[3] - straight[1], abs=0.1), "now it is upright"


def _boxes_with_one_name(doc, page, name="sexo", states=("H", "M")):
    """Two check boxes with one name and an "on" of their own each (Sí / No)."""
    parent, kids = doc.get_new_xref(), []
    height = page.rect.height
    for index, state in enumerate(states):
        shown, empty = doc.get_new_xref(), doc.get_new_xref()
        for xref, stream in ((shown, b"0 0 1 rg 4 4 8 8 re f"), (empty, b"")):
            doc.update_object(xref, "<< /Type /XObject /Subtype /Form /BBox [0 0 16 16] >>")
            doc.update_stream(xref, stream)
        kid = doc.get_new_xref()
        top = 100 + 30 * index
        doc.update_object(
            kid,
            f"<< /Type /Annot /Subtype /Widget /Rect [100 {height - top - 16} 116 {height - top}]"
            f" /Parent {parent} 0 R /P {page.xref} 0 R /AS /Off"
            f" /AP << /N << /{state} {shown} 0 R /Off {empty} 0 R >> >> >>",
        )
        kids.append(kid)
    refs = " ".join(f"{kid} 0 R" for kid in kids)
    doc.update_object(parent, f"<< /FT /Btn /T ({name}) /V /Off /Kids [{refs}] >>")
    doc.xref_set_key(page.xref, "Annots", f"[{refs}]")
    doc.xref_set_key(doc.pdf_catalog(), "AcroForm", f"<< /Fields [{parent} 0 R] >>")
    return parent, kids


def test_boxes_with_one_name_are_one_answer():
    doc = pymupdf.open()
    parent, kids = _boxes_with_one_name(doc, doc.new_page())
    FillField(0, "sexo", CHECK, "", "M").apply(doc)
    assert [(f.on, f.checked) for f in page_fields(doc, 0)] == [("H", False), ("M", True)]
    assert doc.xref_get_key(parent, "V") == ("name", "/M"), "a name, not a text"
    assert [doc.xref_get_key(kid, "AS")[1] for kid in kids] == ["/Off", "/M"]
    FillField(0, "sexo", CHECK, "M", "H").apply(doc)
    assert [f.checked for f in page_fields(doc, 0)] == [True, False]
    FillField(0, "sexo", CHECK, "M", "H").undo(doc)
    assert [f.checked for f in page_fields(doc, 0)] == [False, True]
    FillField(0, "sexo", CHECK, "", "M").undo(doc)
    assert [f.checked for f in page_fields(doc, 0)] == [False, False]
    assert doc.xref_get_key(parent, "V") == ("name", "/Off")


def _list_with_codes(doc, page):
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_COMBOBOX
    widget.field_name = "prov"
    widget.choice_values = ["x"]
    widget.rect = pymupdf.Rect(50, 50, 200, 70)
    page.add_widget(widget)
    field = field_object(doc, next(page.widgets()).xref)
    doc.xref_set_key(field, "Opt", "[[(28) (Madrid)] [(48) (Bizkaia)]]")
    doc.xref_set_key(field, "V", "(28)")
    return field


def test_a_list_with_codes_shows_the_names_and_writes_the_codes():
    doc = pymupdf.open()
    page = doc.new_page()
    field = _list_with_codes(doc, page)
    found = page_fields(doc, 0)[0]
    assert found.choices == ("Madrid", "Bizkaia")
    assert found.value == "Madrid"
    FillField(0, "prov", COMBO, "Madrid", "Bizkaia").apply(doc)
    assert doc.xref_get_key(field, "V") == ("string", "48"), "the code, as the standard says"
    assert page_fields(doc, 0)[0].value == "Bizkaia"
    assert "Bizkaia" in doc[0].get_text("text", clip=pymupdf.Rect(40, 40, 210, 80))
    FillField(0, "prov", COMBO, "Madrid", "Bizkaia").undo(doc)
    assert doc.xref_get_key(field, "V") == ("string", "28")


def test_hidden_fields_are_left_out():
    doc = pymupdf.open()
    page = doc.new_page()
    for name, top in (("visto", 50), ("oculto", 100)):
        widget = pymupdf.Widget()
        widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        widget.field_name = name
        widget.rect = pymupdf.Rect(50, top, 200, top + 20)
        page.add_widget(widget)
    hidden = next(w for w in page.widgets() if w.field_name == "oculto")
    doc.xref_set_key(hidden.xref, "F", "2")
    assert [field.name for field in page_fields(doc, 0)] == ["visto"]


def test_password_fields_and_lists_with_several_taken_are_known():
    doc = pymupdf.open()
    page = doc.new_page()
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    widget.field_name = "clave"
    widget.field_flags = 1 << 13
    widget.rect = pymupdf.Rect(50, 50, 200, 70)
    page.add_widget(widget)
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_LISTBOX
    widget.field_name = "dias"
    widget.choice_values = ["lunes", "martes", "jueves"]
    widget.field_flags = 1 << 21
    widget.rect = pymupdf.Rect(50, 100, 200, 160)
    page.add_widget(widget)
    days = field_object(doc, next(w for w in page.widgets() if w.field_name == "dias").xref)
    doc.xref_set_key(days, "V", "[(lunes) (jueves)]")
    doc.reload_page(page)
    found = {field.name: field for field in page_fields(doc, 0)}
    assert found["clave"].password and not found["dias"].password
    assert found["dias"].several


def _list(names=("lunes", "martes", "jueves"), height=60, flags=1 << 21):
    doc = pymupdf.open()
    page = doc.new_page()
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_LISTBOX
    widget.field_name = "dias"
    widget.choice_values = [(str(n), name) for n, name in enumerate(names)]
    widget.field_flags = flags
    widget.text_fontsize = 10
    widget.rect = pymupdf.Rect(50, 100, 200, 100 + height)
    page.add_widget(widget)
    return doc


def _marked(doc):
    """The choices of the list with the colour of the ones taken under them."""
    pix = doc[0].get_pixmap()
    found = []
    for x0, y0, _x1, y1, word, *_rest in doc[0].get_text("words"):
        if pix.pixel(int(x0) + 80, int((y0 + y1) / 2)) != (255, 255, 255):
            found.append(word)
    return found


def test_the_choices_taken_of_a_list_are_seen():
    """It was left blank: the engine does not find choices kept above the box."""
    doc = _list()
    order = FillField(0, "dias", LIST, "", "lunes\njueves")
    order.apply(doc)
    found = page_fields(doc, 0)[0]
    assert found.value == "lunes\njueves" and found.taken == ("lunes", "jueves")
    assert doc[0].get_text().split() == ["lunes", "martes", "jueves"]
    assert _marked(doc) == ["lunes", "jueves"]
    owner = field_object(doc, found.xref)
    assert doc.xref_get_key(owner, "V") == ("array", "[(0)(2)]")
    assert doc.xref_get_key(owner, "I") == ("array", "[0 2]")
    FillField(0, "dias", LIST, "lunes\njueves", "martes").apply(doc)
    assert _marked(doc) == ["martes"]
    assert doc.xref_get_key(owner, "I") == ("array", "[1]")
    order.undo(doc)
    assert page_fields(doc, 0)[0].value == "" and _marked(doc) == []


def test_a_long_list_is_moved_to_the_choice_taken():
    names = [f"opcion{n}" for n in range(30)]
    doc = _list(names, flags=0)
    assert not page_fields(doc, 0)[0].several
    FillField(0, "dias", LIST, "", "opcion20").apply(doc)
    box = pymupdf.Rect(50, 100, 200, 160)
    inside = [word[4] for word in doc[0].get_text("words", clip=box)]
    assert "opcion20" in inside and _marked(doc) == ["opcion20"]


@pytest.mark.parametrize("state", ["S#ED", "S#C3#AD", "1#2F2"])
def test_an_on_state_with_an_accent_can_be_ticked(state):
    """«Sí» as the name of a box, as many Spanish forms have, was refused or
    never shown as ticked."""
    doc = pymupdf.open()
    parent, kids = _boxes_with_one_name(doc, doc.new_page(), states=(state, "No"))
    assert page_fields(doc, 0)[0].on == state
    FillField(0, "sexo", CHECK, "", state).apply(doc)
    assert [f.checked for f in page_fields(doc, 0)] == [True, False]
    assert f"/AS /{state}" in doc.xref_object(kids[0])
    assert f"/V /{state}" in doc.xref_object(parent)
    FillField(0, "sexo", CHECK, state, "No").apply(doc)
    assert [f.checked for f in page_fields(doc, 0)] == [False, True]


def test_the_side_said_by_the_field_above_is_kept_when_filling():
    """The engine only looks for /Q in the box: amounts went to the left."""
    with pymupdf.open() as doc:
        page = doc.new_page()
        widget = pymupdf.Widget()
        widget.field_name, widget.field_type = "a", pymupdf.PDF_WIDGET_TYPE_TEXT
        widget.rect, widget.text_fontsize = pymupdf.Rect(100, 100, 300, 120), 11
        page.add_widget(widget)
        above = doc.get_new_xref()
        doc.update_object(above, f"<</FT/Tx/T(importe)/Q 2/Kids[{widget.xref} 0 R]>>")
        for key in ("T", "FT"):
            doc.xref_set_key(widget.xref, key, "null")
        doc.xref_set_key(widget.xref, "Parent", f"{above} 0 R")
        doc.xref_set_key(doc.pdf_catalog(), "AcroForm/Fields", f"[{above} 0 R]")
        data = doc.tobytes(garbage=1)
    with pymupdf.open("pdf", data) as doc:
        (field,) = page_fields(doc, 0)
        assert field.align == 2
        FillField(0, field.name, TEXT, "", "1500").apply(doc)
        assert doc[0].get_text("words")[0][0] > 250


def test_fields_side_by_side_go_from_left_to_right():
    """Drawn by hand, the ones of a row are never at exactly the same height."""
    with pymupdf.open() as doc:
        page = doc.new_page()
        for name, x, y in (("apellido", 250, 99), ("nombre", 50, 101), ("calle", 50, 140)):
            widget = pymupdf.Widget()
            widget.field_name, widget.field_type = name, pymupdf.PDF_WIDGET_TYPE_TEXT
            widget.rect = pymupdf.Rect(x, y, x + 150, y + 20)
            page.add_widget(widget)
        assert [field.name for field in page_fields(doc, 0)] == ["nombre", "apellido", "calle"]


def test_a_field_nobody_named_is_called_what_is_printed_beside_it():
    from app.core.forms import says_nothing

    for name in ("Texto1", "undefined_2", "Casilla de verificación5", "a[0].f1_02[0]", "23"):
        assert says_nothing(name), name
    for name in ("DNI", "datos.nombre", "Nombre 1", "cp", "importe2"):
        assert not says_nothing(name), name
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, (name, printed) in enumerate((("Texto1", "D.N.I.:"), ("Texto2", "Código postal"))):
            page.insert_text((50, 114 + i * 40), printed, fontsize=10)
            widget = pymupdf.Widget()
            widget.field_name, widget.field_type = name, pymupdf.PDF_WIDGET_TYPE_TEXT
            widget.rect = pymupdf.Rect(150, 100 + i * 40, 300, 120 + i * 40)
            page.add_widget(widget)
        fields = page_fields(doc, 0)
    assert [field.title for field in fields] == ["D.N.I", "Código postal"]
    assert [datum_for(field.label, field.name) for field in fields] == ["id", "postcode"]
