"""Tests for marking a scanned page with no text to select (task H.7)."""

import pymupdf
import pytest

from app.core.annotation_list import page_entries
from app.core.commands import HIGHLIGHT, UNDERLINE, AddMarkup, Mark, command_from_dict
from app.core.drawing import page_drawings
from app.core.zone_marks import MarkZone, lines_in


@pytest.fixture
def scanned(sample):
    with pymupdf.open(sample("escaneado.pdf")) as doc:
        assert not doc[0].get_text().strip()
        yield doc


def picture_page(draw, turn=0, width=400, height=300):
    """A page that is only a picture of what ``draw`` writes."""
    with pymupdf.open() as paper:
        draw(paper.new_page(width=width, height=height))
        picture = paper[0].get_pixmap(dpi=150)
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    page.insert_image(page.rect, pixmap=picture)
    page.set_rotation(turn)
    return doc


def two_lines(page):
    page.insert_text((50, 100), "La primera línea del papel", fontsize=12)
    page.insert_text((50, 120), "y la segunda, algo más larga que ella", fontsize=12)


def test_a_thin_pass_marks_the_whole_line():
    doc = picture_page(two_lines)
    ((rect, slant),) = lines_in(doc, doc[0], (40, 97), (390, 98))
    x0, y0, x1, y1 = rect
    assert slant == 0
    assert 86 < y0 < 93 and 101 < y1 < 107, "the letters, from the accents to the tails"
    assert 45 < x0 < 51 and 180 < x1 < 220, "it ends where the writing ends"


def test_a_wide_pass_marks_each_of_its_lines():
    doc = picture_page(two_lines)
    first, second = lines_in(doc, doc[0], (40, 88), (390, 124))
    assert first[0][3] < second[0][3] and second[0][2] > first[0][2]
    ((part, _slant),) = lines_in(doc, doc[0], (100, 110), (150, 123))
    assert part[0] >= 100 and part[2] <= 150, "never more to the sides than was passed over"


def test_a_crooked_scan_gets_a_mark_as_crooked_as_its_lines(scanned):
    order = MarkZone(HIGHLIGHT, 0, (75, 199), (505, 188), (1.0, 0.9, 0.0), 0.5).prepared(scanned)
    assert isinstance(order, AddMarkup)
    (mark,) = order.marks
    (slant,) = mark.slants
    assert -12 < slant < -7, "it goes up to the right, as the page does"
    (corners,) = mark.corners()
    assert 10 < corners[2][1] - corners[0][1] < 16, "as tall as a line, not as the drift"
    before = scanned[0].get_pixmap(dpi=50).samples
    order.apply(scanned)
    assert scanned[0].get_pixmap(dpi=50).samples != before
    (read,) = page_drawings(scanned, 0)
    assert read.kind == HIGHLIGHT and read.slants[0] == pytest.approx(slant, abs=0.1)
    again = read.order()
    assert again.marks[0].corners()[0][0] == pytest.approx(corners[0], abs=0.1)
    order.undo(scanned)
    assert scanned[0].get_pixmap(dpi=50).samples == before


def test_what_goes_to_the_journal_is_the_mark_itself(scanned):
    zone = MarkZone(UNDERLINE, 0, (80, 470), (500, 520))
    assert command_from_dict(zone.to_dict()) == zone
    order = zone.prepared(scanned)
    assert len(order.marks[0].rects) == 4, "a title and three lines"
    assert command_from_dict(order.to_dict()) == order
    flat = AddMarkup(HIGHLIGHT, (Mark(0, ((1.0, 2.0, 3.0, 4.0),), "x"),), (1.0, 1.0, 0.0))
    assert "slants" not in flat.to_dict()["marks"][0], "a mark on text is written as always"


def test_where_there_are_no_lines_the_zone_itself_is_marked(scanned):
    order = MarkZone(HIGHLIGHT, 0, (100, 650), (500, 750), (1.0, 1.0, 0.0)).prepared(scanned)
    assert order.marks[0].rects == ((100.0, 650.0, 500.0, 750.0),)
    order.apply(scanned)
    (annotation,) = scanned[0].annots()
    look = int(scanned.xref_get_key(annotation.xref, "AP/N")[1].split()[0])
    assert b" c\n" not in scanned.xref_stream(look), "a big mark has straight ends"
    thin = MarkZone(HIGHLIGHT, 0, (100, 700), (500, 701)).prepared(scanned)
    x0, y0, x1, y1 = thin.marks[0].rects[0]
    assert y1 - y0 == pytest.approx(14.0)


def test_a_photo_is_not_taken_for_a_line():
    doc = picture_page(lambda page: page.draw_rect((50, 50, 350, 250), fill=(0.2, 0.3, 0.2)))
    assert lines_in(doc, doc[0], (60, 100), (300, 140)) == []


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_it_falls_where_it_was_passed_also_on_a_turned_page(turn):
    doc = picture_page(two_lines, turn)
    start = pymupdf.Point(60, 97) * doc[0].rotation_matrix
    stop = pymupdf.Point(150, 99) * doc[0].rotation_matrix
    order = MarkZone(HIGHLIGHT, 0, tuple(start), tuple(stop), (1.0, 1.0, 0.0)).prepared(doc)
    order.apply(doc)
    zone = pymupdf.Rect(start, stop).normalize()
    (read,) = page_drawings(doc, 0)
    assert pymupdf.Rect(read.rects[0]).intersects(zone)
    assert page_entries(doc, 0)[0].text == ""
