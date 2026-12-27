"""Tests for the lines of a plan that measuring sticks to (task V.5)."""

import pymupdf
import pytest

from app.core.plan_lines import CELL, CROSS, END, ON_LINE, plan_lines, sorted_lines


def lines_of(draw, rotation=0):
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=400)
        draw(page)
        page.set_rotation(rotation)
        return plan_lines(doc, 0)


def cross(page):
    page.draw_line((100, 100), (500, 100))
    page.draw_line((300, 50), (300, 350))


@pytest.mark.parametrize(
    ("point", "found", "what"),
    [
        ((103, 98), (100, 100), END),
        ((303, 97), (300, 100), CROSS),
        ((200, 104), (200, 100), ON_LINE),
        ((304, 200), (300, 200), ON_LINE),
    ],
)
def test_it_sticks_to_ends_crossings_and_lines(point, found, what):
    place, kind = lines_of(cross).snap(point, 6)
    assert kind == what and place == pytest.approx(found, abs=0.05)


def test_far_from_everything_it_sticks_to_nothing():
    lines = lines_of(cross)
    assert lines.snap((200, 120), 6) is None and lines.snap((-900, 9000), 6) is None


def test_rectangles_have_their_corners():
    lines = lines_of(lambda page: page.draw_rect((100, 100, 300, 200)))
    for corner in ((100, 100), (300, 100), (300, 200), (100, 200)):
        place, kind = lines.snap((corner[0] + 2, corner[1] - 2), 5)
        assert kind == END and place == pytest.approx(corner, abs=0.05)


def test_a_turned_page_is_read_as_it_is_seen():
    place, _ = lines_of(cross, 90).snap((400 - 100 + 2, 101), 6)
    assert place == pytest.approx((300, 100), abs=0.05)


def test_a_page_with_no_lines_has_none():
    assert not lines_of(lambda page: page.insert_text((50, 50), "Sin dibujos"))


def test_a_long_line_is_found_in_all_its_length():
    lines = sorted_lines([(0.0, 0.0, 40 * CELL, 25 * CELL)])
    for part in (0.1, 0.37, 0.5, 0.93):
        x, y = 40 * CELL * part, 25 * CELL * part
        place, _ = lines.snap((x, y), 1)
        assert place == pytest.approx((x, y), abs=0.01)
