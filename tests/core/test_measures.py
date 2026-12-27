"""Tests for measuring with the scale of a plan: distances, perimeters, areas,
the scale of the page and how the PDF keeps them (task V.5)."""

import json
import math
from dataclasses import replace

import pymupdf
import pytest

from app.core import arrange, measures
from app.core.annotation_list import document_entries
from app.core.commands import CommandError, Together, command_from_dict
from app.core.drawing import AREA, DISTANCE, PERIMETER, drawing_at, page_drawings
from app.core.measures import (
    PAPER,
    Scale,
    SetScale,
    amount,
    area_of,
    crossed,
    label_of,
    length_of,
    new_measure,
    new_scale,
    number_text,
    page_measures,
    page_scales,
    read_number,
    read_ratio,
    said,
    scale_at,
    scale_from_known,
    totals,
)
from app.core.notes import Remove, Replace
from app.core.page_orders import copy_pages
from app.core.page_size import ResizePages

FIFTY = new_scale(50)
METRE = 72 / 0.0254 / 50  # points of a metre at 1:50
RIGHT, DOWN = 100 + 4 * METRE, 100 + 3 * METRE
ROOM = ((100, 100), (RIGHT, 100), (RIGHT, DOWN), (100, DOWN))
TURNS = [(0, 0, 1), (90, 1, 1), (180, 1, 1), (0, 0, 2)]  # turned, cropped, its unit


def plan(rotation=0, crop=False, unit=1):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    if crop:
        page.set_cropbox(pymupdf.Rect(40, 60, 560, 800))
    page.set_rotation(rotation)
    if unit != 1:
        doc.xref_set_key(page.xref, "UserUnit", str(unit))
    return pymupdf.open("pdf", doc.tobytes())


@pytest.fixture
def doc():
    with plan() as document:
        yield document


def again(doc):
    return pymupdf.open("pdf", doc.tobytes(garbage=3))


def travelled(order):
    """The order as it reaches the helper and the recovery file."""
    return command_from_dict(json.loads(json.dumps(order.to_dict())))


def put(doc, kind, points, scale=FIFTY, **changes):
    order = replace(new_measure(kind, 0, points, scale), **changes)
    travelled(order).apply(doc)
    return order


# ---- numbers and scales --------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("3,45", 3.45),
        ("3.45", 3.45),
        ("1.234,5", 1234.5),
        ("1,234.5", 1234.5),
        ("1.234.567", 1234567),
        (" 12 ", 12),
        (",5", 0.5),
        ("", None),
        ("tres", None),
        ("1,2,3.4,5", None),
        ("-3", None),
        (",", None),
    ],
)
def test_a_number_is_read_however_it_is_written(text, value):
    assert read_number(text) == value


@pytest.mark.parametrize(
    ("text", "ratio"),
    [
        ("1:50", 50),
        ("1 : 100", 100),
        ("1/200", 200),
        ("75", 75),
        ("2:1", 0.5),
        ("1:1.000", 1000),
        ("1:2,500", 2500),
        ("1:49,8", 49.8),
        ("0:5", None),
        ("1:0", None),
        ("a:b", None),
        ("1:2:3", None),
        ("", None),
    ],
)
def test_a_scale_is_read_however_it_is_written(text, ratio):
    # 1:1.000 is a thousand on every plan, never one with three decimals.
    assert read_ratio(text) == ratio


def test_numbers_are_said_as_the_language_writes_them():
    assert number_text(1234.5, 2) == "1.234,50" and number_text(1234.5, 2, False) == "1,234.50"
    assert (new_scale(50).title(), new_scale(49.83).title(), new_scale(0.5).title()) == (
        "1:50",
        "1:49,8",
        "2:1",
    )


def test_a_known_length_gives_the_scale():
    scale = scale_from_known(3 * METRE, 3, "m")
    assert scale.ratio == pytest.approx(50) and scale.length(METRE) == pytest.approx(1)
    assert scale_from_known(3 * METRE, 300, "cm").ratio == pytest.approx(50)
    for points, real, unit in ((0, 3, "m"), (100, 0, "m"), (100, 3, "varas")):
        with pytest.raises(ValueError):
            scale_from_known(points, real, unit)
    with pytest.raises(ValueError):
        new_scale(0)


def test_the_paper_is_measured_in_centimetres():
    assert PAPER.on_paper and said(DISTANCE, ((0, 0), (72, 0)), PAPER) == "2,5 cm"
    assert PAPER.length(72 / 2.54) == pytest.approx(1)


# ---- how much ------------------------------------------------------------------------


def test_a_room_measures_what_it_should():
    assert area_of(ROOM) == pytest.approx(12 * METRE**2)
    assert said(AREA, ROOM, FIFTY) == "12,00 m²"
    assert said(PERIMETER, (*ROOM, ROOM[0]), FIFTY) == "14,00 m"
    assert said(DISTANCE, ROOM[:2], FIFTY, comma=False) == "4.00 m"
    assert amount(AREA, ROOM, new_scale(50, "cm")) == pytest.approx(120_000)
    assert length_of(ROOM[:3]) == pytest.approx(7 * METRE)


def test_sides_that_cross_are_noticed():
    a, b, c, d = ROOM
    assert not crossed(ROOM) and crossed((a, c, b, d))
    assert not crossed(ROOM[:3])


def test_too_little_is_not_a_measure():
    assert new_measure(DISTANCE, 0, [(10, 10), (10.5, 10)], FIFTY) is None
    assert new_measure(AREA, 0, [(10, 10), (90, 10)], FIFTY) is None
    # A distance has two ends, whatever it is given.
    assert len(new_measure(DISTANCE, 0, ROOM, FIFTY).points) == 2


# ---- its number --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ends",
    [((100, 300), (300, 300)), ((300, 300), (100, 300)), ((100, 300), (100, 100)),
     ((100, 100), (100, 300)), ((300, 100), (100, 250))],
)  # fmt: skip
def test_the_number_is_never_upside_down(ends):
    label = label_of(DISTANCE, ends, 9, ("3,53 m",), (595, 842))
    ux, uy = label.along
    assert ux > 0.01 or uy < 0, "from left to right, or upwards"
    middle = ((ends[0][0] + ends[1][0]) / 2, (ends[0][1] + ends[1][1]) / 2)
    assert math.dist(label.middle, middle) < 12


def test_the_number_never_leaves_the_page():
    for ends in (((60, 3), (260, 3)), ((2, 400), (2, 200)), ((0, 0), (12, 0))):
        label = label_of(DISTANCE, ends, 9, ("Pared del fondo", "3,53 m"), (595, 842))
        assert all(-0.01 <= x <= 595 and -0.01 <= y <= 842 for x, y in label.corners())


def test_the_number_of_an_area_is_inside_it():
    shape = ((100, 100), (400, 100), (400, 140), (140, 140), (140, 400), (100, 400))  # an L
    x, y = label_of(AREA, shape, 9, ("9 m²",), (595, 842)).middle
    assert (x < 140 and y < 400) or (y < 140 and x < 400)


# ---- in the PDF --------------------------------------------------------------------------


@pytest.mark.parametrize(("rotation", "crop", "unit"), TURNS)
@pytest.mark.parametrize("kind", [DISTANCE, PERIMETER, AREA])
def test_a_measure_is_kept_and_read_again(kind, rotation, crop, unit):
    with plan(rotation, crop, unit) as doc:
        order = put(doc, kind, [(x * 0.8, y * 0.8) for x, y in ROOM], title="Salón (sur)")
        with again(doc) as other:
            (back,) = page_drawings(other, 0)
            assert back.measure.ours and back.measure.title == "Salón (sur)"
            assert back.measure.text == order.text and back.measure.scale == FIFTY
            read = back.order()
            assert read.kind == kind
            for one, two in zip(read.points, order.points, strict=True):
                assert math.dist(one, two) < 0.02


def test_it_is_written_as_the_standard_says(doc):
    put(doc, DISTANCE, ROOM[:2])
    put(doc, PERIMETER, ROOM)
    put(doc, AREA, ROOM, title="Salón")
    line, around, area = [annot.xref for annot in doc[0].annots()]
    for xref, kind, intent in (
        (line, "/Line", "/LineDimension"),
        (around, "/PolyLine", "/PolyLineDimension"),
        (area, "/Polygon", "/PolygonDimension"),
    ):
        assert doc.xref_get_key(xref, "Subtype")[1] == kind
        assert doc.xref_get_key(xref, "IT")[1] == intent
        assert doc.xref_get_key(xref, "Measure/Subtype")[1] == "/RL"
        assert doc.xref_get_key(xref, "Measure/R")[1] == "1:50"
        worth = float(doc.xref_get_key(xref, "Measure/X")[1].split("/C")[1].split("/")[0])
        assert worth == pytest.approx(1 / METRE)
        assert doc.xref_get_key(xref, "AP/N")[0] == "xref"
    assert doc.xref_get_key(area, "Contents")[1] == "Salón: 12,00 m²"


def test_it_is_seen_with_its_number(doc):
    put(doc, AREA, ROOM, title="Salón")
    pixmap = doc[0].get_pixmap()
    inside = pixmap.pixel(130, 130)
    assert inside[0] > 200 and inside[1] < 240, "a light tone of its color"
    text = "".join(annot.get_text() for annot in doc[0].annots())
    assert "Salón" in text and "12,00" in text


def test_a_name_in_other_letters_is_kept_but_not_drawn(doc):
    order = put(doc, AREA, ROOM, title="Σαλόνι")
    assert order.texts == ("12,00 m²",)
    assert page_drawings(doc, 0)[0].measure.title == "Σαλόνι"


def test_it_is_taken_away_and_put_back(doc):
    order = put(doc, AREA, ROOM)
    Remove(order).apply(doc)
    assert page_drawings(doc, 0) == []
    Remove(order).undo(doc)
    assert page_measures(doc, 0)[0].text == "12,00 m²"


def test_changing_it_measures_again(doc):
    order = put(doc, AREA, ROOM)
    size = (595, 842)
    moved = arrange.moved(order, 20, 30, size)
    travelled(moved).apply(doc)
    (now,) = page_measures(doc, 0)
    assert now.text == "12,00 m²" and now.points[0] == pytest.approx((120, 130), abs=0.02)
    wider = arrange.resized(now, 1, (now.points[1][0] + METRE, now.points[1][1]), size)
    travelled(wider).apply(doc)
    assert page_measures(doc, 0)[0].text == "13,50 m²"
    travelled(wider).undo(doc)
    assert page_measures(doc, 0)[0].text == "12,00 m²"


def test_a_distance_never_gets_a_third_corner(doc):
    order = put(doc, DISTANCE, ROOM[:2])
    assert arrange.with_corner(order, 0, (150, 300), (595, 842)) is None
    wider = arrange.with_number_sized(order, 1.25)
    assert isinstance(wider, Replace) and wider.new.size == 11


def test_the_eraser_and_a_click_find_its_number(doc):
    order = put(doc, DISTANCE, ROOM[:2])
    x, y = order.label((595, 842)).middle
    (drawing,) = page_drawings(doc, 0)
    assert drawing.on_label(x, y) and drawing.touches(x, y, 0.5)
    assert not drawing.on_label(x, y + 40)
    assert drawing_at([drawing], 150, 100) is not None


# ---- the scale of the page ---------------------------------------------------------------


@pytest.mark.parametrize(("rotation", "crop", "unit"), [(0, 0, 1), (90, 1, 1), (0, 0, 2)])
def test_the_scale_is_kept_on_the_page(rotation, crop, unit):
    with plan(rotation, crop, unit) as doc:
        order = travelled(SetScale((0,), new_scale(75, "cm", 1))).prepared(doc)
        order.apply(doc)
        with again(doc) as other:
            assert scale_at(page_scales(other, 0), (1, 1)) == new_scale(75, "cm", 1)
        order.undo(doc)
        assert page_scales(doc, 0) == []


def test_a_new_scale_takes_the_measures_with_it(doc):
    put(doc, AREA, ROOM, title="Salón")
    order = SetScale((0,), new_scale(100)).prepared(doc)
    travelled(order).apply(doc)
    (now,) = page_measures(doc, 0)
    assert now.text == "48,00 m²" and now.title == "Salón"
    travelled(order).undo(doc)
    assert page_measures(doc, 0)[0].text == "12,00 m²" and page_scales(doc, 0) == []
    SetScale((0,), new_scale(100), remeasure=False).prepared(doc).apply(doc)
    assert page_measures(doc, 0)[0].text == "12,00 m²"


THEIRS = (
    "<</Type/Viewport/BBox[100 500 300 700]/Name(Detalle)/Measure<</Subtype/RL/R(1 in = 1 ft)"
    "/X[<</U(in)/C 0.0138889>>]/D[<</U(ft)/C 1/D 100>>]/A[<</U(sq ft)/C 1>>]>>>>"
)


def test_the_scales_of_other_programs_are_read_and_kept(doc):
    page = doc[0]
    doc.xref_set_key(page.xref, "VP", f"[{THEIRS}]")
    (view,) = page_scales(doc, 0)
    assert not view.ours and view.rect == pytest.approx((100, 142, 300, 342), abs=0.1)
    assert view.scale.unit == "ft" and scale_at([view], (10, 10)) is None
    assert scale_at([view], (200, 200)) == view.scale
    order = SetScale((0,), FIFTY).prepared(doc)
    order.apply(doc)
    assert [one.ours for one in page_scales(doc, 0)] == [False, True]
    assert scale_at(page_scales(doc, 0), (200, 200)) == FIFTY
    order.undo(doc)
    assert [one.ours for one in page_scales(doc, 0)] == [False]
    assert "Detalle" in measures.viewports_written(doc, page)


@pytest.mark.parametrize(
    "written",
    ["(nothing)", "[]", "[null 3]", "[<<>>]", "[<</Measure<</Subtype/GEO>>/BBox[0 0 9 9]>>]",
     "[<</Measure<</Subtype/RL/X[]>>/BBox[0 0 9 9]>>]",
     "[<</Measure<</Subtype/RL/X[<</U(varas)/C 2>>]>>/BBox[0 0 9 9]>>]",
     "[<</Measure<</Subtype/RL/X[<</U(m)/C -2>>]>>/BBox[0 0 9 9]>>]",
     "[<</Measure<</Subtype/RL/X[<</U(m)/C 2>>]>>/BBox[0 0 9]>>]"],
)  # fmt: skip
def test_a_scale_that_makes_no_sense_is_left_aside(doc, written):
    doc.xref_set_key(doc[0].xref, "VP", written)
    assert page_scales(doc, 0) == []


def test_a_measure_of_another_program_is_shown_with_what_it_says(doc):
    page = doc[0]
    annotation = page.add_line_annot((100, 100), (100 + 2 * METRE, 100))
    annotation.update()
    doc.xref_set_key(annotation.xref, "IT", "/LineDimension")
    doc.xref_set_key(annotation.xref, "Measure", measures.measure_written(FIFTY))
    (one,) = page_drawings(doc, 0)
    assert one.measure.kind == DISTANCE and one.measure.text == "2,00 m" and not one.measure.ours
    (entry,) = document_entries(doc)
    assert entry.measure is not None and "2,00 m" in entry.text


# ---- lists and pages -------------------------------------------------------------------------


def test_the_totals_go_by_kind_and_unit(doc):
    put(doc, DISTANCE, ROOM[:2])
    put(doc, DISTANCE, ROOM[1:3])
    put(doc, AREA, ROOM)
    put(doc, DISTANCE, ROOM[:2], scale=new_scale(50, "cm", 0))
    found = totals([entry.measure for entry in document_entries(doc)])
    assert found[AREA] == "12,00 m²"
    assert found[DISTANCE] == "11,00 m", "all in the unit of the first one"


def test_copied_pages_take_their_scale(doc):
    SetScale((0,), FIFTY).prepared(doc).apply(doc)
    put(doc, AREA, ROOM)
    with pymupdf.open() as other:
        copy_pages(doc, other, [0])
        assert page_scales(other, 0)[0].scale == FIFTY
        assert page_measures(other, 0)[0].text == "12,00 m²"


def test_a_page_of_another_size_still_measures_the_same(doc):
    SetScale((0,), FIFTY).prepared(doc).apply(doc)
    put(doc, AREA, ROOM)
    order = ResizePages((), (0,), (842, 1191)).prepared(doc)
    order.apply(doc)
    (now,) = page_measures(doc, 0)
    assert now.text == "12,00 m²", "a bigger sheet, another scale, the same room"
    scale = page_scales(doc, 0)[0].scale
    assert scale.ratio == pytest.approx(50 * 210 / 297, rel=0.01)


def test_orders_that_cannot_be_are_refused(doc):
    order = new_measure(AREA, 0, ROOM, FIFTY)
    with pytest.raises(CommandError):
        replace(order, points=order.points[:2]).apply(doc)
    with pytest.raises(CommandError):
        replace(order, kind="volume").apply(doc)
    with pytest.raises(CommandError):
        replace(order, page=7).apply(doc)
    both = Together((order, SetScale((0,), FIFTY)))
    assert travelled(both).to_dict() == both.to_dict()
    assert Scale.from_dict(FIFTY.to_dict()) == FIFTY
