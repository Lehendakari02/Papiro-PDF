"""Tests for the arithmetic of printing."""

import pytest

from app.core.printing import (
    BOOKLET,
    MAX_POSTER_SHEETS,
    MAX_PRINT_DPI,
    Layout,
    PageRangeError,
    PaperWay,
    Poster,
    PosterSize,
    Scaling,
    Subset,
    booklet_order,
    cells,
    choose_pages,
    grid,
    is_landscape,
    parse_pages,
    pick_sides,
    placement,
    plan_poster,
    poster_lines,
    print_zoom,
    sheet_landscape,
    sheets,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3", [2]),
        ("1-3", [0, 1, 2]),
        ("1-3, 7", [0, 1, 2, 6]),
        ("1 - 3 ; 7", [0, 1, 2, 6]),
        ("8-", [7, 8, 9]),
        ("-2", [0, 1]),
        ("5,1", [4, 0]),  # in the order asked
        ("3-1", [2, 1, 0]),
        ("2,2,1-3", [1, 0, 2]),  # never twice
        ("1–2", [0, 1]),  # a long dash, as Word writes it
        (" 4 ,, ", [3]),
    ],
)
def test_pages_typed_by_the_user(text, expected):
    assert parse_pages(text, 10) == expected


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", PageRangeError.EMPTY),
        (" , ", PageRangeError.EMPTY),
        ("uno", PageRangeError.NOT_UNDERSTOOD),
        ("1-2-3", PageRangeError.NOT_UNDERSTOOD),
        ("-", PageRangeError.NOT_UNDERSTOOD),
        ("1.5", PageRangeError.NOT_UNDERSTOOD),
        ("0", PageRangeError.OUT_OF_RANGE),
        ("11", PageRangeError.OUT_OF_RANGE),
        ("8-12", PageRangeError.OUT_OF_RANGE),
    ],
)
def test_pages_that_cannot_be_understood(text, reason):
    with pytest.raises(PageRangeError) as error:
        parse_pages(text, 10)
    assert error.value.reason == reason


def test_the_piece_that_is_wrong_is_named():
    with pytest.raises(PageRangeError) as error:
        parse_pages("1-3, 40", 10)
    assert error.value.piece == "40"


def test_pages_are_drawn_sharp_but_not_absurdly():
    assert print_zoom(300) == pytest.approx(300 / 72)
    assert print_zoom(1200) == pytest.approx(MAX_PRINT_DPI / 72)
    assert print_zoom(72) == pytest.approx(150 / 72)


def test_fitting_keeps_the_shape_and_centres_the_page():
    # A wide page on tall paper: full width, centred up and down.
    left, top, width, height = placement(200, 100, 100, 100, Scaling.FIT)
    assert (left, width, height) == (0, 100, 50)
    assert top == 25
    # A small page grows until it touches the paper.
    assert placement(10, 20, 100, 100, Scaling.FIT) == (25, 0, 50, 100)


def test_real_size_does_not_change_the_page():
    assert placement(50, 80, 100, 100, Scaling.ACTUAL) == (25, 10, 50, 80)
    # Bigger than the paper: centred, the edges fall outside.
    assert placement(120, 100, 100, 100, Scaling.ACTUAL) == (-10, 0, 120, 100)


def test_an_empty_page_takes_no_room():
    assert placement(0, 0, 100, 100, Scaling.FIT) == (0, 0, 0, 0)


def test_landscape_pages_are_recognised():
    assert is_landscape(842, 595)
    assert not is_landscape(595, 842)
    assert not is_landscape(500, 500)


def test_scaling_from_the_settings():
    assert Scaling.from_setting("real") is Scaling.ACTUAL
    assert Scaling.from_setting("otra cosa") is Scaling.FIT


# ---- odd or even, reversed, several a side and booklets (task R.3f) --------


def test_odd_and_even_go_by_the_page_number_and_can_be_reversed():
    pages = list(range(7))  # pages 1 to 7
    assert choose_pages(pages, Subset.ODD) == [0, 2, 4, 6]
    assert choose_pages(pages, Subset.EVEN) == [1, 3, 5]
    assert choose_pages(pages, Subset.EVEN, reverse=True) == [5, 3, 1]
    assert choose_pages([4, 0, 2], reverse=True) == [2, 0, 4]
    assert Subset.from_setting("raro") is Subset.ALL


def test_a_booklet_of_eight_pages_folds_in_order():
    # Sheet 1: side one 8|1, side two 2|7; sheet 2: 6|3, then 4|5.
    assert booklet_order(list(range(8))) == [7, 0, 1, 6, 5, 2, 3, 4]


def test_a_booklet_is_made_up_with_blank_pages_at_the_end():
    order = booklet_order(list(range(5)))
    assert len(order) == 8
    assert order == [None, 0, 1, None, None, 2, 3, 4]
    assert sheets(list(range(5)), BOOKLET) == [[None, 0], [1, None], [None, 2], [3, 4]]


def test_several_pages_a_side_go_left_to_right_and_top_to_bottom():
    assert sheets(list(range(9)), 4) == [[0, 1, 2, 3], [4, 5, 6, 7], [8]]
    assert grid(2, sheet_landscape=True) == (2, 1)
    assert grid(6, sheet_landscape=False) == (2, 3)
    assert grid(16, sheet_landscape=False) == (4, 4)
    boxes = cells(4, 1000, 1400)
    assert len(boxes) == 4
    (left0, top0, width, height), (left1, top1, _w, _h) = boxes[0], boxes[1]
    assert top0 == top1 and left1 > left0 + width - 0.01
    assert boxes[2][1] > top0 + height - 0.01
    assert cells(BOOKLET, 1400, 1000) == [(0, 0, 700, 1000), (700, 0, 700, 1000)]


def test_the_paper_turns_to_fit_two_or_six_upright_pages():
    assert sheet_landscape(2, 595, 842)
    assert sheet_landscape(BOOKLET, 595, 842)
    assert not sheet_landscape(4, 595, 842)
    assert sheet_landscape(4, 842, 595)
    assert not sheet_landscape(2, 842, 595)


def test_a_booklet_can_be_printed_fronts_first_and_backs_after():
    sides = sheets(list(range(8)), BOOKLET)  # [[7, 0], [1, 6], [5, 2], [3, 4]]
    assert pick_sides(sides, Subset.ODD) == [[7, 0], [5, 2]]
    assert pick_sides(sides, Subset.EVEN, reverse=True) == [[3, 4], [1, 6]]
    assert pick_sides(sides) == sides


# ---- a poster: one page over several sheets ----

MM = 72 / 25.4
A4_UPRIGHT, A4_SIDEWAYS = (200 * MM, 287 * MM), (287 * MM, 200 * MM)


def share_out(width_mm, height_mm, **asked):
    return plan_poster(width_mm * MM, height_mm * MM, A4_UPRIGHT, A4_SIDEWAYS, Poster(**asked))


def test_an_a2_comes_out_in_four_a4():
    plan = share_out(420, 594)
    assert (plan.columns, plan.rows, len(plan.sheets), plan.landscape) == (2, 2, 4, False)
    assert 0.8 < plan.scale < 1  # the margins and what is repeated have to come from somewhere
    # Sideways, the paper goes sideways too.
    plan = share_out(594, 420)
    assert (plan.columns, plan.rows, plan.landscape) == (2, 2, True)


def test_every_bit_of_the_page_is_on_a_sheet_and_neighbours_repeat_the_overlap():
    plan = share_out(420, 594, size=PosterSize.PERCENT, percent=130, overlap_mm=15)
    by_place = {(sheet.column, sheet.row): sheet for sheet in plan.sheets}
    assert len(by_place) == plan.columns * plan.rows == len(plan.sheets)
    for (column, row), sheet in by_place.items():
        assert sheet.right > sheet.left and sheet.bottom > sheet.top, "no empty sheet"
        assert (sheet.right - sheet.left) * plan.scale <= plan.cell_width + 0.01
        after = by_place.get((column + 1, row))
        below = by_place.get((column, row + 1))
        if after is not None:
            assert (sheet.right - after.left) * plan.scale == pytest.approx(15 * MM)
        if below is not None:
            assert (sheet.bottom - below.top) * plan.scale == pytest.approx(15 * MM)
    last = by_place[(plan.columns - 1, plan.rows - 1)]
    assert (by_place[(0, 0)].left, by_place[(0, 0)].top) == (0, 0)
    assert (last.right, last.bottom) == pytest.approx((420 * MM, 594 * MM))


def test_the_size_can_be_the_real_one_or_so_many_centimetres():
    assert share_out(420, 594, size=PosterSize.ACTUAL).scale == 1
    plan = share_out(210, 297, size=PosterSize.WIDTH, width_cm=60)
    assert plan.width == pytest.approx(600 * MM) and plan.scale == pytest.approx(600 / 210)
    # The paper goes the way that needs fewer sheets.
    other = max(
        len(share_out(210, 297, size=PosterSize.WIDTH, width_cm=wide).sheets) for wide in (59.9, 60)
    )
    assert len(plan.sheets) <= other


def test_a_page_that_fits_is_one_sheet_and_an_absurd_size_is_none():
    assert len(share_out(100, 150, size=PosterSize.ACTUAL).sheets) == 1
    absurd = share_out(841, 1189, size=PosterSize.PERCENT, percent=2000)
    assert absurd.sheets == () and absurd.columns * absurd.rows > MAX_POSTER_SHEETS


def test_without_marks_the_drawing_uses_all_the_paper():
    marked, bare = share_out(420, 594), share_out(420, 594, marks=False)
    assert bare.edge == 0 and bare.scale > marked.scale


def test_the_marks_stay_out_of_the_drawing_and_inside_the_paper():
    plan = share_out(420, 594, size=PosterSize.ACTUAL)
    area = A4_SIDEWAYS if plan.landscape else A4_UPRIGHT
    for sheet in plan.sheets:
        left = top = plan.edge
        right = left + (sheet.right - sheet.left) * plan.scale
        bottom = top + (sheet.bottom - sheet.top) * plan.scale
        for x0, y0, x1, y1 in poster_lines(plan, sheet):
            assert min(x0, x1) >= 0 and max(x0, x1) <= area[0] + 0.01
            assert min(y0, y1) >= 0 and max(y0, y1) <= area[1] + 0.01
            assert (
                max(x0, x1) < left
                or min(x0, x1) > right
                or max(y0, y1) < top
                or (min(y0, y1) > bottom)
            )
    # Where the next one is glued: only if there is a next one.
    first, last = plan.sheets[0], plan.sheets[-1]
    assert len(poster_lines(plan, first)) == 12 and len(poster_lines(plan, last)) == 8


def test_a_page_is_shrunk_only_if_it_does_not_fit():
    assert placement(100, 100, 300, 300, Scaling.SHRINK) == (100, 100, 100, 100)
    assert placement(600, 300, 300, 300, Scaling.SHRINK) == (0, 75, 300, 150)
    assert placement(100, 100, 300, 300, Scaling.PERCENT, 200) == (50, 50, 200, 200)


def test_the_way_of_the_paper_can_be_asked_for():
    assert not Layout().sideways(595, 842) and Layout().sideways(842, 595)
    assert Layout(way=PaperWay.SIDEWAYS).sideways(595, 842)
    assert not Layout(way=PaperWay.UPRIGHT, per_sheet=2).sideways(595, 842)
    assert Layout(per_sheet=BOOKLET, way=PaperWay.UPRIGHT).sideways(595, 842), "the fold decides"
    assert PaperWay.from_setting("raro") is PaperWay.AUTO
