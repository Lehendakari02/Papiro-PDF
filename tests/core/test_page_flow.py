"""Tests for the reading of what a page draws, one thing after another."""

import pytest

from app.core import page_flow

CONTENT = (
    b"q 1 0 0 1 10 20 cm 0 0 100 50 re f Q\n"
    b"BT /F1 12 Tf 30 700 Td (Hola) Tj 0 -14 Td (adios) Tj ET\n"
    b"0 0 200 200 re W n\n"
)


def drawn():
    return page_flow.drawn(CONTENT, lambda name: None)


def test_what_a_page_draws():
    things = [one for one in drawn() if one.kind != page_flow.NOTHING]
    kinds = [one.kind for one in things]
    assert kinds[:3] == [page_flow.PATH, page_flow.TEXT, page_flow.TEXT]
    assert things[0].box == pytest.approx((10, 20, 110, 70))


def test_one_line_moves_and_the_next_stays():
    first = next(one for one in drawn() if one.kind == page_flow.TEXT)
    after = page_flow.rewritten(CONTENT, [(first, -30.0)], [], [])
    assert b"(Hola)" in after and b"(adios)" in after
    assert after != CONTENT
    again = [one for one in page_flow.drawn(after, lambda name: None) if one.kind == "text"]
    assert len(again) == 2


def test_only_plain_boxes_are_made_longer():
    things = page_flow.drawn(b"10 100 50 20 re f\n5 5 m 9 9 20 20 30 5 c S\n", lambda name: None)
    box, curve = (one for one in things if one.kind == page_flow.PATH)
    assert page_flow.longer(box, 12) is not None
    assert page_flow.longer(curve, 12) is None
