"""Tests for «Editar líneas y recuadros»: what a page draws is told apart,
and changed without touching the rest."""

import pymupdf
import pytest

from app.core.commands import CommandError, command_from_dict
from app.core.page_shapes import (
    BOX,
    DRAWING,
    LINE,
    NONE,
    all_joined,
    around,
    page_shapes,
    paint_shapes,
    place_shapes,
    remove_shapes,
    shapes_at,
    shapes_within,
    whole_line,
)

RED, BLUE = (0.8, 0.0, 0.0), (0.0, 0.0, 0.8)


def drawn(content: str, rotation: int = 0) -> pymupdf.Document:
    """A page of 200 x 300 with that content (y up, as the PDF says it)."""
    doc = pymupdf.open()
    page = doc.new_page(width=200, height=300)
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, content.encode())
    doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")
    if rotation:
        page.set_rotation(rotation)
    return doc


def seen(doc) -> bytes:
    return doc[0].get_pixmap(dpi=144).samples


def rounded(box) -> list[float]:
    return [round(value, 1) for value in box]


def done(doc, order):
    order = order.prepared(doc)
    order.apply(doc)
    return order


# A table of 2 x 2 in a single path, a thin box as a rule, a box and a curve.
TABLE = "1 w 0 G 20 200 m 120 200 l 20 220 m 120 220 l 20 240 m 120 240 l "
TABLE += "20 200 m 20 240 l 70 200 m 70 240 l 120 200 m 120 240 l S\n"
RULE = "0 0 0.8 rg 20 150 100 0.8 re f\n"
FRAME = "q 0.8 0 0 RG 1 1 0 rg 2 w 20 60 100 50 re B Q\n"
CURVE = "0 G 130 50 m 150 90 170 10 190 50 c S\n"


def test_each_line_and_box_is_told_apart():
    found = page_shapes(drawn(TABLE + RULE + FRAME + CURVE), 0)
    assert [one.kind for one in found] == [LINE] * 7 + [BOX, DRAWING]
    assert rounded(found[0].box) == [20, 100, 120, 100] and found[0].level
    assert rounded(found[3].box) == [20, 60, 20, 100] and found[3].upright
    rule = found[6]
    assert rule.rule and rule.color == (0, 0, 0.8) and rule.width == pytest.approx(0.8)
    frame = found[7]
    assert frame.line == RED and frame.fill == (1, 1, 0) and frame.width == 2


def test_the_rest_stays_to_the_dot():
    doc = drawn(TABLE + RULE + FRAME + CURVE)
    before = seen(doc)
    every = page_shapes(doc, 0)
    # Written again where it was, it is the same page.
    x0, y0, x1, y1 = around(every)
    order = done(doc, place_shapes(0, every, (x0, y0, x1, y1 + 0.011)))
    assert len(page_shapes(doc, 0)) == len(every)
    order.undo(doc)
    assert seen(doc) == before
    done(doc, remove_shapes(0, [every[1]]))
    left = page_shapes(doc, 0)
    assert [rounded(one.box) for one in left] == [
        rounded(one.box) for one in every if one is not every[1]
    ]
    assert seen(doc) == seen(
        drawn((TABLE + RULE + FRAME + CURVE).replace("20 220 m 120 220 l ", ""))
    )


def test_moved_and_made_longer_but_not_thicker():
    doc = drawn(RULE + CURVE)
    rule = page_shapes(doc, 0)[0]
    x0, y0, x1, y1 = rule.box
    done(doc, place_shapes(0, [rule], (x0, y0 + 30, x1 + 50, y1 + 30)))
    now = page_shapes(doc, 0)[0]
    assert rounded(now.box) == [20, 179.2, 170, 180] and now.width == pytest.approx(0.8)
    doc = drawn("3 w 20 100 m 120 100 l S")
    line = page_shapes(doc, 0)[0]
    done(doc, place_shapes(0, [line], (20, 50, 180, 50)))
    now = page_shapes(doc, 0)[0]
    assert rounded(now.box) == [20, 50, 180, 50] and now.width == 3


def test_a_whole_table_changes_together():
    doc = drawn(TABLE + FRAME)
    every = page_shapes(doc, 0)
    table = all_joined(every, every[0])
    assert len(table) == 6
    done(doc, place_shapes(0, table, (40, 20, 140, 80)))
    now = page_shapes(doc, 0)
    assert rounded(around([one for one in now if one.kind == LINE])) == [40, 20, 140, 80]
    assert rounded(next(one for one in now if one.kind == BOX).box) == [20, 190, 120, 240]


def test_colour_thickness_and_no_line():
    doc = drawn(FRAME + RULE + "0 G 1 w 20 20 m 120 20 l S")
    frame, rule, line = page_shapes(doc, 0)
    done(doc, paint_shapes(0, [frame, rule, line], line=BLUE, width=3))
    frame, rule, line = page_shapes(doc, 0)
    assert frame.line == rule.fill == line.line == pytest.approx(BLUE)
    assert frame.fill == (1, 1, 0), "its inside is another thing"
    assert [round(one.width, 2) for one in (frame, rule, line)] == [3, 3, 3]
    assert not rule.stroked
    done(doc, paint_shapes(0, [frame], line=NONE))
    frame = page_shapes(doc, 0)[0]
    assert not frame.stroked and frame.filled
    done(doc, paint_shapes(0, [frame], line=RED, width=2))
    done(doc, paint_shapes(0, [page_shapes(doc, 0)[0]], fill=NONE))
    frame = page_shapes(doc, 0)[0]
    assert frame.stroked and not frame.filled and frame.line == pytest.approx(RED)
    # What comes after keeps its own colour.
    assert page_shapes(doc, 0)[2].line == pytest.approx(BLUE)


def test_a_hole_goes_with_its_drawing():
    doc = drawn("0 g 20 20 60 60 re 40 40 20 20 re f* 100 100 20 20 re 150 100 20 20 re f")
    found = page_shapes(doc, 0)
    assert len(found) == 3 and rounded(found[0].box) == [20, 220, 80, 280]
    done(doc, place_shapes(0, [found[0]], (20, 20, 80, 80)))
    pixmap = doc[0].get_pixmap(colorspace=pymupdf.csGRAY)
    assert pixmap.pixel(25, 25) == (0,) and pixmap.pixel(50, 50) == (255,)


def test_what_clips_or_is_the_paper_is_not_offered():
    doc = drawn("1 g 0 0 200 300 re f q 10 10 50 50 re W n 0 g 20 20 10 10 re f Q")
    found = page_shapes(doc, 0)
    assert [rounded(one.box) for one in found] == [[20, 270, 30, 280]]
    done(doc, remove_shapes(0, found))
    assert min(seen(doc)) == 255


def test_colours_said_in_the_middle_of_a_path_are_kept():
    doc = drawn("20 20 m 120 20 l 5 w 0.8 0 0 RG S 20 60 m 120 60 l S")
    first, second = page_shapes(doc, 0)
    done(doc, remove_shapes(0, [first]))
    now = page_shapes(doc, 0)
    assert len(now) == 1 and now[0].line == RED and now[0].width == 5


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_on_a_turned_page_it_goes_where_it_is_seen(rotation):
    doc = drawn("q 0.5 0 0 0.5 10 10 cm 0 g 40 40 60 20 re f Q", rotation)
    one = page_shapes(doc, 0)[0]
    x0, y0, x1, y1 = one.box
    done(doc, place_shapes(0, [one], (x0 + 15, y0 + 7, x1 + 25, y1 + 7)))
    now = page_shapes(doc, 0)[0]
    assert rounded(now.box) == rounded((x0 + 15, y0 + 7, x1 + 25, y1 + 7))
    pixmap = doc[0].get_pixmap(colorspace=pymupdf.csGRAY)
    middle = (round((now.box[0] + now.box[2]) / 2), round((now.box[1] + now.box[3]) / 2))
    assert pixmap.pixel(*middle) == (0,)


def test_undone_after_saving_and_kept_for_a_blackout():
    doc = drawn(TABLE + FRAME)
    before = seen(doc)
    order = done(doc, remove_shapes(0, page_shapes(doc, 0)[:6]))
    again = command_from_dict(order.to_dict())
    assert again == order
    after = seen(doc)
    doc = pymupdf.open("pdf", doc.tobytes(garbage=3))
    again.undo(doc)
    assert seen(doc) == before
    again.apply(doc)
    assert seen(doc) == after


def test_what_is_not_there_any_more_changes_nothing():
    doc = drawn(TABLE + FRAME)
    order = remove_shapes(0, page_shapes(doc, 0)[-1:])
    done(doc, order)
    before = seen(doc)
    with pytest.raises(CommandError):
        order.prepared(doc)
    assert seen(doc) == before


def test_what_a_click_picks():
    every = page_shapes(drawn(FRAME + "30 85 m 110 85 l S " + CURVE), 0)
    box, line, _curve = every
    assert shapes_at(every, 60, 214, 2)[0] == line, "a line before the box it is on"
    assert shapes_at(every, 60, 230, 2)[0] == box
    assert shapes_at(every, 10, 10, 2) == []
    assert shapes_within(every, (0, 180, 125, 250)) == [box, line]


def test_a_line_in_bits_is_one():
    bits = "".join(f"{x} 100 m {x + 30} 100 l S " for x in (20, 50, 80))
    every = page_shapes(
        drawn("0 G " + bits + "150 100 m 180 100 l S 0.8 0 0 RG 110 100 m 140 100 l S"), 0
    )
    assert whole_line(every, every[1]) == every[:3]


def test_a_map_is_too_much():
    lines = "".join(f"{at % 190} {at // 30} m {at % 190 + 5} {at // 30} l S " for at in range(6100))
    assert page_shapes(drawn(lines), 0) is None


@pytest.mark.parametrize("inside", ["q {} Q", "{}"])
def test_a_line_seen_through_a_window_of_its_size_is_not_lost(inside):
    """The BOE draws each line of its pages so: moved, it was not seen."""
    window = "19 99 102 3 re W n 0 0.3 0.5 RG 1.5 w q 2 0 0 2 0 0 cm 10 50 m 60 50 l S Q"
    doc = drawn(inside.format(window) + (" 20 250 m 120 250 l S" if "q" in inside else ""))
    before = doc[0].get_pixmap(dpi=72)
    line = page_shapes(doc, 0)[0]
    x0, y0, x1, y1 = line.box
    order = place_shapes(0, [line], (x0 + 40, y0 - 60, x1 + 40, y1 - 60))
    done(doc, order)
    after = doc[0].get_pixmap(dpi=72)
    y = round(y0)
    assert before.pixel(70, y) == after.pixel(110, y - 60) != (255, 255, 255)
    assert after.pixel(70, y) == (255, 255, 255)
    if "q" in inside:
        assert before.pixel(70, 50) == after.pixel(70, 50) != (255, 255, 255), (
            "the rest is as it was"
        )
    now = page_shapes(doc, 0)
    assert any(one.line == line.line and one.box[1] == pytest.approx(y0 - 60) for one in now)
