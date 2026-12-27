"""Tests for the shapes of several corners, the callout and the wavy underline
(task V.9): what goes to the PDF, how it is read back and how it changes."""

import math
from dataclasses import replace

import pymupdf
import pytest

from app.core import arrange, callouts, notes
from app.core.commands import SQUIGGLY, AddMarkup, Mark, command_from_dict
from app.core.drawing import (
    CLOUD,
    PATH_SHAPES,
    POLYGON,
    POLYLINE,
    cloud_outline,
    fewest_corners,
    new_path,
    page_drawings,
)

RED = (0.85, 0.15, 0.15)
CORNERS = ((100.0, 100.0), (220.0, 120.0), (200.0, 240.0), (120.0, 200.0))
# Turned and cut pages: where most PDF programs put things in the wrong place.
PAGES = [(0, None), (90, None), (180, (50, 60, 500, 700)), (270, (50, 60, 500, 700))]


def near(first, second, by: float = 0.05) -> bool:
    return all(abs(a - b) <= by for a, b in zip(first, second, strict=True))


def same_corners(first, second) -> bool:
    return len(first) == len(second) and all(map(near, first, second))


@pytest.fixture(params=PAGES, ids=["straight", "90", "180-cut", "270-cut"])
def doc(request):
    turned, cut = request.param
    document = pymupdf.open()
    page = document.new_page()
    if cut:
        page.set_cropbox(pymupdf.Rect(cut))
    page.set_rotation(turned)
    yield document
    document.close()


def reopened(document):
    return pymupdf.open("pdf", document.tobytes())


def red_at(document, x: float, y: float, reach: int = 3) -> bool:
    """Whether there is something red round a point of the page as it is shown."""
    picture = document[0].get_pixmap()
    spots = [
        picture.pixel(round(x) + dx, round(y) + dy)
        for dx in range(-reach, reach + 1)
        for dy in range(-reach, reach + 1)
    ]
    return any(r > 150 and g < 130 and b < 130 for r, g, b in spots)


# ---- polygon, line of several stretches, cloud ---------------------------------------


@pytest.mark.parametrize("kind", PATH_SHAPES)
def test_it_is_read_back_as_it_was_put(doc, kind):
    order = new_path(kind, 0, CORNERS, RED, 2, 0.8, True, True)
    order.apply(doc)
    with reopened(doc) as again:
        (found,) = page_drawings(again, 0)
        assert found.kind == kind and found.ours
        read = found.order()
        assert same_corners(read.points, CORNERS)
        assert read.fill == (kind != POLYLINE) and read.dashed
        assert read.width == 2 and near((read.opacity,), (0.8,)) and near(read.color, RED)
        assert read.name == order.name
    assert order.undo(doc) == [0] and page_drawings(doc, 0) == []


@pytest.mark.parametrize("kind", [POLYLINE, POLYGON])
def test_it_is_seen_where_it_is(doc, kind):
    new_path(kind, 0, CORNERS, RED, 3).apply(doc)
    assert red_at(doc, 160, 110) and red_at(doc, 210, 180)
    closing = red_at(doc, 110, 150)
    assert closing == (kind == POLYGON), "only the polygon goes back to its start"


def test_the_cloud_is_a_standard_one_with_its_puffs_outside(doc):
    new_path(CLOUD, 0, [(100, 100), (240, 100), (240, 200), (100, 200)], RED, 2).apply(doc)
    (made,) = doc[0].annots()
    assert made.type[1] == "Polygon"
    assert "/S /C" in doc.xref_get_key(made.xref, "BE")[1].replace("/S/C", "/S /C")
    picture = doc[0].get_pixmap()
    above = [picture.pixel(170 + dx, 94) for dx in range(-10, 11)]
    below = [picture.pixel(170 + dx, 107) for dx in range(-10, 11)]
    assert any(g < 140 for _, g, _ in above), "the puffs go outwards"
    assert all(g > 200 for _, g, _ in below), "and not inwards"


def test_the_edge_of_a_cloud_is_the_same_whichever_way_it_is_drawn():
    one = cloud_outline(CORNERS, 2)
    other = cloud_outline(tuple(reversed(CORNERS)), 2)
    for x, y in one[::7]:
        assert min(math.dist((x, y), point) for point in other) < 1.5


@pytest.mark.parametrize("kind", PATH_SHAPES)
def test_too_few_corners_are_no_shape(kind):
    corners = CORNERS[: fewest_corners(kind) - 1]
    assert new_path(kind, 0, corners) is None
    assert new_path(kind, 0, [CORNERS[0]] * 5) is None, "all in the same place"


def test_corners_put_twice_count_once():
    twice = (*CORNERS, CORNERS[-1], CORNERS[0])
    assert new_path(POLYGON, 0, twice).points == CORNERS
    assert len(new_path(POLYLINE, 0, twice).points) == 5, "a line may end where it began"


@pytest.mark.parametrize("kind", PATH_SHAPES)
def test_it_goes_to_the_journal_and_comes_back(kind):
    order = new_path(kind, 0, CORNERS, RED, 2, 0.5, True, True)
    assert command_from_dict(order.to_dict()) == order


# ---- moving and changing --------------------------------------------------------------


SIZE = (595.0, 842.0)


def test_it_moves_whole_and_stays_on_the_page():
    order = new_path(POLYGON, 0, CORNERS)
    assert arrange.moved(order, 10, 5, SIZE).new.points[0] == (110, 105)
    far = arrange.moved(order, -900, 0, SIZE).new
    assert min(x for x, _ in far.points) == pytest.approx(0)
    assert far.name == order.name


def test_each_corner_is_moved_on_its_own():
    order = new_path(POLYGON, 0, CORNERS)
    assert arrange.handles(order) == list(CORNERS)
    new = arrange.resized(order, 2, (300, 300), SIZE).new
    assert new.points == (*CORNERS[:2], (300, 300), CORNERS[3])


def test_corners_are_added_and_taken_away():
    order = new_path(POLYGON, 0, CORNERS[:3])
    assert len(arrange.side_middles(order)) == 3
    assert len(arrange.side_middles(new_path(POLYLINE, 0, CORNERS[:3]))) == 2
    more = arrange.with_corner(order, 2, (50, 150), SIZE).new
    assert more.points == (*CORNERS[:3], (50, 150))
    assert arrange.without_corner(more, 3).new.points == CORNERS[:3]
    assert arrange.without_corner(order, 0) is None, "a triangle is the least there is"


def test_a_straight_cloud_is_stretched_by_its_frame():
    order = new_path(CLOUD, 0, [(100, 100), (200, 100), (200, 180), (100, 180)])
    assert len(arrange.handles(order)) == 4 and arrange.side_middles(order) == []
    new = arrange.resized(order, arrange.BOTTOM_RIGHT, (260, 220), SIZE).new
    assert new.points == ((100, 100), (260, 100), (260, 220), (100, 220))


# ---- the callout ----------------------------------------------------------------------


def callout(tip=(60, 220), at=(150, 100), text="Falta la firma\n→ aquí", **look):
    return notes.new_text_box(0, at, text, tip=tip, line_color=RED, line_width=1.5, **look)


def test_a_callout_is_read_back_as_it_was_put(doc):
    order = callout(bold=True)
    order.apply(doc)
    with reopened(doc) as again:
        (note,) = notes.page_notes(again, 0)
        read = note.order()
        assert near(note.tip, (60, 220)) and near(read.origin, (150, 100))
        assert near(read.line_color, RED) and read.line_width == 1.5
        assert (read.text, read.bold, read.size) == (order.text, True, 12)
        assert near(note.rect, arrange.bounds(order, again[0].rect.width), 0.1)
    assert red_at(doc, 60, 220), "the arrow gets to its tip"


def test_a_callout_is_a_standard_one(doc):
    order = callout()
    order.apply(doc)
    (made,) = doc[0].annots()
    assert doc.xref_get_key(made.xref, "IT")[1] == "/FreeTextCallout"
    assert len(doc.xref_get_key(made.xref, "CL")[1].strip("[]").split()) == 6
    order.undo(doc)
    assert list(doc[0].annots()) == []


def test_a_callout_changes_through_the_same_orders(doc):
    order = callout()
    order.apply(doc)
    moved = arrange.moved(order, 30, 10, (doc[0].rect.width, doc[0].rect.height))
    moved.apply(doc)
    (note,) = notes.page_notes(doc, 0)
    assert near(note.tip, (60, 220)) and near(note.order().origin, (180, 110))
    moved.undo(doc)
    (note,) = notes.page_notes(doc, 0)
    assert near(note.order().origin, (150, 100))


def test_its_tip_is_a_handle_and_a_copy_takes_it_along():
    order = callout()
    assert arrange.handles(order, 595)[arrange.TIP] == (60, 220)
    assert arrange.resized(order, arrange.TIP, (30, 300), SIZE).new.tip == (30, 300)
    copy = arrange.copy_of(order, 0, SIZE)
    moved = copy.origin[0] - order.origin[0]
    assert moved > 0 and copy.tip[0] == pytest.approx(60 + moved)


def test_the_arrow_can_be_put_and_taken_away():
    plain = notes.new_text_box(0, (150, 100), "Hola")
    with_it = arrange.with_arrow_changed(plain, SIZE).new
    assert with_it.tip is not None
    assert arrange.with_arrow_changed(with_it, SIZE).new.tip is None


def test_a_click_on_its_arrow_is_on_the_callout(doc):
    order = callout()
    order.apply(doc)
    found = notes.page_notes(doc, 0)
    tip, knee, _start = callouts.leader(found[0].rect, order.tip)
    middle = ((tip[0] + knee[0]) / 2, (tip[1] + knee[1]) / 2)
    assert notes.note_at(found, *middle) == found[0]
    assert notes.note_at(found, 60, 100) is None


def test_the_arrow_leaves_by_the_side_that_looks_at_the_tip():
    box = (100, 100, 200, 120)
    assert callouts.leader(box, (10, 110))[2][0] < 100
    assert callouts.leader(box, (300, 110))[2][0] > 200
    assert callouts.leader(box, (150, 300))[2][1] > 120
    assert callouts.leader(box, (150, 10))[2][1] < 100
    assert callouts.leader(box, (150, 110)) == [], "on the text itself there is no arrow"


def test_a_callout_goes_to_the_journal_and_a_plain_text_is_as_before():
    order = callout()
    assert command_from_dict(order.to_dict()) == order
    plain = notes.new_text_box(0, (10, 10), "Hola").to_dict()
    assert "tip" not in plain and "line_color" not in plain


# ---- the wavy underline ------------------------------------------------------------------


def test_the_wavy_underline_is_the_standard_one(doc):
    line = (100, 100, 200, 114)
    order = AddMarkup(SQUIGGLY, (Mark(0, (line,), "lectorpdf-wave"),), RED)
    order.apply(doc)
    (made,) = doc[0].annots()
    assert made.type[1] == "Squiggly"
    (found,) = page_drawings(doc, 0)
    assert found.kind == SQUIGGLY and found.ours
    assert red_at(doc, 150, 112)
    order.undo(doc)
    assert list(doc[0].annots()) == []


def test_words_of_a_text_box_keep_their_wavy_line(doc):
    order = notes.new_text_box(0, (100, 100), "una falta grave")
    marks = notes.with_mark((), 4, 9, SQUIGGLY, RED)
    order = replace(order, marks=marks)
    order.apply(doc)
    (note,) = notes.page_notes(doc, 0)
    assert note.order().marks == marks
    x0, _, _, y1 = note.rect
    assert red_at(doc, x0 + 35, y1 - 3, 5)
