"""Tests for the layers of a plan or a map (task V.8)."""

import pymupdf
import pytest

from app.core import combine, layers, page_orders
from app.core.commands import CommandError, command_from_dict
from app.core.split_size import split_by_size


def make_plan(path=None, choice=True):
    doc = pymupdf.open()
    page = doc.new_page()
    furniture = doc.add_ocg("Muebles")
    wires = doc.add_ocg("Electricidad", on=False)
    water = doc.add_ocg("Agua")
    page.insert_text((50, 100), "MUEBLES", fontsize=30, oc=furniture)
    page.insert_text((50, 200), "CABLES", fontsize=30, oc=wires)
    page.insert_text((50, 300), "AGUA", fontsize=30, oc=water)
    page.insert_text((50, 400), "PARED", fontsize=30)
    place = doc.pdf_catalog()
    doc.xref_set_key(
        place, "OCProperties/D/Order", f"[[(Planta baja) {furniture} 0 R {wires} 0 R] {water} 0 R]"
    )
    if choice:
        doc.xref_set_key(place, "OCProperties/D/RBGroups", f"[[{furniture} 0 R {wires} 0 R]]")
    if path is None:
        return pymupdf.open(stream=doc.tobytes())
    doc.save(path)
    return path


def words(doc, page=0):
    return doc[page].get_text().split()


def states(doc):
    return {layer.name: layer.on for layer in layers.listed(doc) if layer.kind != layers.GROUP}


def key(doc, name):
    return next(layer.key for layer in layers.listed(doc) if layer.name == name)


def test_the_list_says_names_groups_and_what_is_seen():
    found = layers.listed(make_plan())
    assert [(one.name, one.depth, one.kind) for one in found] == [
        ("Planta baja", 0, layers.GROUP),
        ("Muebles", 1, layers.CHOICE),
        ("Electricidad", 1, layers.CHOICE),
        ("Agua", 0, layers.BOX),
    ]
    assert [one.opens for one in found if one.kind != layers.GROUP] == [True, False, True]


def test_a_document_without_layers_has_none():
    doc = pymupdf.open()
    doc.new_page()
    assert layers.listed(doc) == ()
    assert layers.show(doc, ((("x", 0), True),)) is False


def test_seeing_and_hiding_changes_nothing_of_the_document():
    doc = make_plan()
    before = doc.xref_get_key(doc.pdf_catalog(), "OCProperties")
    assert layers.show(doc, ((key(doc, "Agua"), False),))
    assert words(doc) == ["MUEBLES", "PARED"]
    assert doc.xref_get_key(doc.pdf_catalog(), "OCProperties") == before
    assert states(pymupdf.open(stream=doc.tobytes()))["Agua"]


def test_of_the_layers_that_go_together_only_one_is_seen():
    doc = make_plan()
    layers.show(doc, ((key(doc, "Electricidad"), True),))
    assert states(doc) == {"Muebles": False, "Electricidad": True, "Agua": True}


def test_opening_as_now_is_kept_and_can_be_undone():
    doc = make_plan(choice=False)
    wanted = ((key(doc, "Agua"), False), (key(doc, "Electricidad"), True))
    order = layers.SetLayers(wanted).prepared(doc)
    order = command_from_dict(order.to_dict())  # as the diary keeps it
    order.apply(doc)
    again = pymupdf.open(stream=doc.tobytes())
    assert states(again) == {"Muebles": True, "Electricidad": True, "Agua": False}
    assert words(again) == ["MUEBLES", "CABLES", "PARED"]
    assert [one.name for one in layers.listed(again)][0] == "Planta baja"
    order.undo(doc)
    again = pymupdf.open(stream=doc.tobytes())
    assert states(again) == {"Muebles": True, "Electricidad": False, "Agua": True}


def test_opening_as_now_needs_layers():
    doc = pymupdf.open()
    doc.new_page()
    with pytest.raises(CommandError):
        layers.SetLayers(((("x", 0), True),)).prepared(doc)


def test_pages_taken_out_keep_what_was_hidden(tmp_path):
    source = combine.Source(make_plan(tmp_path / "plano.pdf"))
    target = combine.extract(source, [0], tmp_path / "hoja.pdf")
    with pymupdf.open(target) as doc:
        assert words(doc) == ["MUEBLES", "AGUA", "PARED"]
        assert states(doc) == {"Muebles": True, "Electricidad": False, "Agua": True}


def test_pages_come_out_as_they_are_seen(tmp_path):
    path = make_plan(tmp_path / "plano.pdf")
    with pymupdf.open(path) as doc:
        seen = ((key(doc, "Agua"), False), (key(doc, "Electricidad"), True))
    before = path.read_bytes()
    target = combine.extract(combine.Source(path, None, seen), [0], tmp_path / "hoja.pdf")
    with pymupdf.open(target) as doc:
        assert words(doc) == ["CABLES", "PARED"]
    assert path.read_bytes() == before


def test_pages_put_in_another_document_bring_their_layers_and_undo_takes_them_away(tmp_path):
    path = make_plan(tmp_path / "plano.pdf")
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 100), "memoria")
    order = page_orders.InsertPages(1, path.read_bytes(), ((595.0, 842.0),))
    order.apply(doc)
    assert words(doc, 1) == ["MUEBLES", "AGUA", "PARED"]
    assert states(doc) == {"Muebles": True, "Electricidad": False, "Agua": True}
    order.undo(doc)
    assert doc.page_count == 1
    assert layers.listed(doc) == ()


def test_the_parts_cut_by_size_come_out_as_they_are_seen(tmp_path):
    """Audit V.18: they came out as the document opens."""
    path = make_plan(tmp_path / "plano.pdf")
    with pymupdf.open(path) as doc:
        seen = ((key(doc, "Agua"), False), (key(doc, "Electricidad"), True))
    parts = split_by_size(combine.Source(path, None, seen), 10_000_000, tmp_path, stem="x")
    with pymupdf.open(parts.files[0]) as doc:
        assert words(doc) == ["CABLES", "PARED"]
