"""Moving, resizing and copying what was put on a page.

Nothing is changed in place: an annotation that moves is taken away and put
again somewhere else, in one order (``notes.Replace``), so undo brings it back
exactly where it was. Everything here works on the orders that put things
(``AddNote``, ``AddTextBox``, ``AddInk``, ``AddShape``, ``AddPath``,
``AddPicture``), which is what ``PageNote.order()`` and ``PageDrawing.order()``
give for what is on a page.

A mark on the text (highlight, underline, strike-out) belongs to its words: it
can be picked, given another colour and removed, not moved.
"""

import math
from dataclasses import replace

from app.core.callouts import to_segment
from app.core.commands import AddMarkup, Command, new_name
from app.core.drawing import (
    BRACE,
    DISTANCE,
    FILLABLE,
    LINE_SHAPES,
    MIN_SHAPE,
    AddInk,
    AddPath,
    AddShape,
    fewest_corners,
    frame_corners,
    framed,
)
from app.core.foreign import Foreign
from app.core.measures import MAX_TEXT, MIN_TEXT, AddMeasure
from app.core.notes import (
    MAX_SIZE,
    MIN_BOX_WIDTH,
    MIN_SIZE,
    NOTE_SIZE,
    PAGE_MARGIN,
    AddNote,
    AddTextBox,
    Replace,
    box_layout,
)
from app.core.pictures import AddPicture
from app.core.search import Rect

Point = tuple[float, float]
Size = tuple[float, float]  # width and height of a page, as it is shown

MIN_SIDE = 4.0  # points; nothing is squeezed smaller than this
PASTE_STEP = 12.0  # how far from the original a copy lands

# The corners of a frame, in the order the handles are numbered. A text has
# two more, in the middle of its sides, that make it wider or narrower.
TOP_LEFT, TOP_RIGHT, BOTTOM_RIGHT, BOTTOM_LEFT = range(4)
RIGHT_SIDE, LEFT_SIDE = 4, 5
TIP = 6  # of a callout: the point of its arrow


def can_move(order: Command) -> bool:
    return isinstance(
        order, AddNote | AddTextBox | AddInk | AddShape | AddPath | AddMeasure | AddPicture
    )


def can_resize(order: Command) -> bool:
    """A note is an icon of a fixed size; everything else that moves can be resized."""
    return can_move(order) and not isinstance(order, AddNote)


def bounds(order: Command, page_width: float = 1e9) -> Rect:
    """The rectangle around what an order puts, as the page is shown."""
    if isinstance(order, Foreign | AddPicture):
        return order.rect
    if isinstance(order, AddNote):
        x, y = order.point
        return (x, y, x + NOTE_SIZE, y + NOTE_SIZE)
    if isinstance(order, AddTextBox):
        return box_layout(
            order.text,
            order.font,
            order.size,
            order.origin,
            page_width,
            order.width,
            order.bold,
            order.italic,
        )[1]
    if isinstance(order, AddInk):
        points = [point for stroke in order.strokes for point in stroke]
    elif isinstance(order, AddShape):
        points = [order.start, order.end]
    elif isinstance(order, AddPath | AddMeasure):
        points = order.points
    elif isinstance(order, AddMarkup):
        points = [
            corner
            for mark in order.marks
            for x0, y0, x1, y1 in mark.rects
            for corner in ((x0, y0), (x1, y1))
        ]
    else:
        raise TypeError(f"not something on a page: {order!r}")
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return (min(xs), min(ys), max(xs), max(ys))


def handles(order: Command, page_width: float = 1e9) -> list[Point]:
    """Where an order can be grabbed to resize it.

    A line or an arrow (any of them), by its two ends; the rest, by the four corners of its
    frame (``TOP_LEFT``…). A text also by the middle of its right and left
    sides (``RIGHT_SIDE``, ``LEFT_SIDE``): they change how wide it is, and its
    lines are cut again to fit; a callout, by the tip of its arrow as well
    (``TIP``). A shape of several corners, by each of them, unless it is a
    straight rectangle (``corner_by_corner``). A note has none.
    """
    if not can_resize(order):
        return []
    if isinstance(order, AddShape) and order.kind in LINE_SHAPES:
        return [order.start, order.end]
    if corner_by_corner(order):
        return list(order.points)
    x0, y0, x1, y1 = bounds(order, page_width)
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if isinstance(order, AddTextBox):
        middle = (y0 + y1) / 2
        corners += [(x1, middle), (x0, middle)]
        if order.tip is not None:
            corners.append(order.tip)
    return corners


def corner_by_corner(order: Command) -> bool:
    """Whether each corner of a shape is moved on its own."""
    if isinstance(order, AddMeasure):
        return True
    return isinstance(order, AddPath) and not framed(order.points)


def side_middles(order: Command) -> list[Point]:
    """The middle of each side of a shape of several corners: dragged, a new
    corner is born there. Empty for the rest."""
    if not corner_by_corner(order) or order.kind == DISTANCE:
        return []
    points = order.points
    after = [*points[1:], points[0]] if fewest_corners(order.kind) == 3 else points[1:]
    return [
        ((ax + bx) / 2, (ay + by) / 2) for (ax, ay), (bx, by) in zip(points, after, strict=False)
    ]


def with_corner(order: AddPath | AddMeasure, side: int, point: Point, page: Size) -> Replace | None:
    """The order that puts a new corner in the side ``side`` (as in
    ``side_middles``), at ``point``."""
    if not 0 <= side < len(side_middles(order)):
        return None
    points = [*order.points]
    points.insert(side + 1, _inside(point, page))
    return Replace(order, replace(order, points=tuple(points)))


def without_corner(order: Command, corner: int) -> Replace | None:
    """The order that takes a corner away. None if it would be left with too few."""
    if not corner_by_corner(order) or not 0 <= corner < len(order.points):
        return None
    if len(order.points) <= fewest_corners(order.kind):
        return None
    points = tuple(point for at, point in enumerate(order.points) if at != corner)
    return Replace(order, replace(order, points=points))


def _shifted(order: Command, dx: float, dy: float, with_tip: bool = True) -> Command:
    """The same thing somewhere else. ``with_tip`` false: a callout keeps
    pointing to the same place."""

    def move(point: Point) -> Point:
        return (point[0] + dx, point[1] + dy)

    if isinstance(order, AddNote):
        return replace(order, point=move(order.point))
    if isinstance(order, AddTextBox):
        tip = move(order.tip) if order.tip is not None and with_tip else order.tip
        return replace(order, origin=move(order.origin), tip=tip)
    if isinstance(order, AddInk):
        return replace(
            order, strokes=tuple(tuple(move(point) for point in stroke) for stroke in order.strokes)
        )
    if isinstance(order, AddShape):
        return replace(order, start=move(order.start), end=move(order.end))
    if isinstance(order, AddPath | AddMeasure):
        return replace(order, points=tuple(move(point) for point in order.points))
    if isinstance(order, AddPicture):
        x0, y0, x1, y1 = order.rect
        return replace(order, rect=(x0 + dx, y0 + dy, x1 + dx, y1 + dy))
    raise TypeError(f"it cannot be moved: {order!r}")


def _kept_inside(order: Command, dx: float, dy: float, page: Size) -> tuple[float, float]:
    """The same movement, cut short where the thing would leave the page."""
    width, height = page
    x0, y0, x1, y1 = bounds(order, width)
    if isinstance(order, AddTextBox):
        # Nearer the edge than this, its lines would be cut again to fit.
        width -= PAGE_MARGIN - 2
    dx = max(-x0, min(width - x1, dx)) if x1 - x0 <= width else 0.0
    dy = max(-y0, min(height - y1, dy)) if y1 - y0 <= height else 0.0
    return dx, dy


def raised(order: AddTextBox, page: Size) -> AddTextBox:
    """A text that would go on below its page, higher up so that all of it is
    read. One taller than the page starts at its top."""
    below = bounds(order, page[0])[3] - page[1]
    if below <= PAGE_MARGIN:
        return order
    return _shifted(order, 0.0, -min(below, order.origin[1]), with_tip=False)


def moved(order: Command, dx: float, dy: float, page: Size) -> Replace | None:
    """The order that moves something by that much, without leaving its page.

    A callout moves its text; its arrow goes on pointing to the same place.
    None if it cannot be moved or would not move at all.
    """
    if not can_move(order):
        return None
    dx, dy = _kept_inside(order, dx, dy, page)
    if abs(dx) < 0.01 and abs(dy) < 0.01:
        return None
    return Replace(order, _shifted(order, dx, dy, with_tip=False))


def can_recolor(order: Command) -> bool:
    """Everything made here has a colour that can change; what another
    program made is only taken away."""
    return isinstance(
        order, AddMarkup | AddNote | AddTextBox | AddInk | AddShape | AddPath | AddMeasure
    )


def color_of(order: Command):
    """The colour shown and changed when something is picked, or None. Of a
    callout, the one of its arrow (its letters have theirs in the editor)."""
    if isinstance(order, AddTextBox) and order.tip is not None:
        return order.line_color
    return getattr(order, "color", None)


def recolored(order: Command, color) -> Replace | None:
    """The order that gives something another colour, in the same place.

    None if it cannot change colour or already has that one.
    """
    if not can_recolor(order):
        return None
    color = tuple(max(0.0, min(1.0, float(part))) for part in color)
    if all(abs(a - b) < 0.004 for a, b in zip(color_of(order), color, strict=True)):
        return None
    if isinstance(order, AddTextBox) and order.tip is not None:
        return Replace(order, replace(order, line_color=color))
    return Replace(order, replace(order, color=color))


def with_comment(order: Command, comment: str) -> Replace | None:
    """The order that writes something about a mark or a drawing (or, with "",
    takes it away). None if it says that already."""
    comment = comment.strip()
    if not hasattr(order, "comment") or order.comment == comment:
        return None
    return Replace(order, replace(order, comment=comment))


def look_of(order: Command) -> dict:
    """What can be chosen of how something on a page looks, besides its colour:
    each choice, by its name in the order, and how it is now."""
    if isinstance(order, AddMarkup):
        names = ("opacity",)
    elif isinstance(order, AddInk):
        names = ("width", "opacity")
    elif isinstance(order, AddShape | AddPath):
        names = ("width", "opacity", "dashed")
        if order.kind in FILLABLE:
            names = (*names, "fill")
    elif isinstance(order, AddMeasure):
        names = ("width",)
    elif isinstance(order, AddTextBox):
        names = ("font", "size", "bold", "italic")
        if order.tip is not None:
            names = (*names, "line_width")
    else:
        return {}
    return {name: getattr(order, name) for name in names}


def with_look(order: Command, page: Size, **wanted) -> Replace | None:
    """The order that changes how something looks (see ``look_of``), in its
    place. None if nothing would change."""
    now = look_of(order)
    wanted = {name: value for name, value in wanted.items() if name in now}
    if all(now[name] == value for name, value in wanted.items()):
        return None
    new = replace(order, **wanted)
    if isinstance(new, AddTextBox):  # it may take more room now
        new = _shifted(new, *_kept_inside(new, 0.0, 0.0, page), with_tip=False)
    return Replace(order, new)


def _length(points) -> float:
    return sum(math.dist(one, other) for one, other in zip(points, points[1:], strict=False))


def _inside(point: Point, page: Size) -> Point:
    return (max(0.0, min(page[0], point[0])), max(0.0, min(page[1], point[1])))


def resized(order: Command, handle: int, point: Point, page: Size) -> Replace | None:
    """The order that takes a handle of something to another point.

    ``handle`` is the place in ``handles(order)`` of the one that is dragged.
    The opposite corner (or the other end of a line) stays where it is. None
    if nothing would change.
    """
    grips = handles(order, page[0])
    if not 0 <= handle < len(grips):
        return None
    point = _inside(point, page)
    if isinstance(order, AddShape) and len(grips) == 2:
        ends = [order.start, order.end]
        ends[handle] = point
        new = replace(order, start=ends[0], end=ends[1])
        if abs(ends[0][0] - ends[1][0]) + abs(ends[0][1] - ends[1][1]) < MIN_SHAPE:
            return None
    elif corner_by_corner(order):
        points = [*order.points]
        points[handle] = point
        if isinstance(order, AddMeasure) and _length(points) < MIN_SHAPE:
            return None
        new = replace(order, points=tuple(points))
    elif handle == TIP:
        new = replace(order, tip=point)
    elif handle in (RIGHT_SIDE, LEFT_SIDE):
        new = _widened(order, handle, point[0], bounds(order, page[0]), page)
    else:
        fixed = grips[(handle + 2) % 4]
        new = _stretched(order, fixed, point, bounds(order, page[0]), page)
    if new is None or new == order:
        return None
    return Replace(order, new)


def _widened(order: AddTextBox, handle: int, x: float, old: Rect, page: Size) -> AddTextBox:
    """A text with one of its sides taken to ``x``: the other side stays."""
    if handle == RIGHT_SIDE:
        left = old[0]
        right = min(x, page[0] - (PAGE_MARGIN - 2))
    else:
        right = old[2]
        left = max(0.0, x)
    width = max(MIN_BOX_WIDTH, right - left)
    if handle == LEFT_SIDE:
        left = right - width
    return replace(order, origin=(max(0.0, left), order.origin[1]), width=round(width, 2))


def _stretched(order: Command, fixed: Point, point: Point, old: Rect, page: Size):
    """What is in the frame ``old``, in the frame from ``fixed`` to ``point``."""
    # The dragged corner never crosses the fixed one: the frame keeps a size.
    right, below = fixed[0] <= (old[0] + old[2]) / 2, fixed[1] <= (old[1] + old[3]) / 2
    x = max(point[0], fixed[0] + MIN_SIDE) if right else min(point[0], fixed[0] - MIN_SIDE)
    y = max(point[1], fixed[1] + MIN_SIDE) if below else min(point[1], fixed[1] - MIN_SIDE)
    x0, x1 = sorted((fixed[0], x))
    y0, y1 = sorted((fixed[1], y))
    if isinstance(order, AddShape):
        if order.kind == BRACE:
            # A brace keeps its tip on the side it had.
            (sx, sy), (ex, ey) = order.start, order.end
            xs = (x0, x1) if sx <= ex else (x1, x0)
            ys = (y0, y1) if sy <= ey else (y1, y0)
            return replace(order, start=(xs[0], ys[0]), end=(xs[1], ys[1]))
        return replace(order, start=(x0, y0), end=(x1, y1))
    if isinstance(order, AddPath):  # a straight rectangle
        return replace(order, points=frame_corners((x0, y0), (x1, y1)))
    old_width, old_height = old[2] - old[0], old[3] - old[1]
    if isinstance(order, AddPicture):
        # A picture keeps its shape: it grows as far as the corner dragged goes.
        grow = max((x1 - x0) / max(old_width, 0.01), (y1 - y0) / max(old_height, 0.01))
        grow = min(grow, page[0] / max(old_width, 0.01), page[1] / max(old_height, 0.01))
        width, height = old_width * grow, old_height * grow
        if min(width, height) < MIN_SIDE:
            return None
        left = fixed[0] if right else fixed[0] - width
        top = fixed[1] if below else fixed[1] - height
        left = max(0.0, min(page[0] - width, left))
        top = max(0.0, min(page[1] - height, top))
        return replace(order, rect=(left, top, left + width, top + height))
    if isinstance(order, AddInk):
        # A stroke that is a flat line has no height to stretch: it only moves.
        scale_x = (x1 - x0) / old_width if old_width >= 0.01 else 1.0
        scale_y = (y1 - y0) / old_height if old_height >= 0.01 else 1.0

        left = x0 if old_width >= 0.01 else old[0]
        top = y0 if old_height >= 0.01 else old[1]

        def fit(spot: Point) -> Point:
            return (left + (spot[0] - old[0]) * scale_x, top + (spot[1] - old[1]) * scale_y)

        return replace(
            order, strokes=tuple(tuple(fit(spot) for spot in stroke) for stroke in order.strokes)
        )
    if isinstance(order, AddTextBox):
        # A text grows or shrinks whole: its letter changes size, in half points.
        grow = max((x1 - x0) / max(old_width, 0.01), (y1 - y0) / max(old_height, 0.01))
        size = max(MIN_SIZE, min(MAX_SIZE, round(order.size * grow * 2) / 2))
        if size == order.size:
            return None
        # A width chosen by hand grows with the letter: the lines stay as they are.
        sized = replace(order, size=size, width=round(order.width * size / order.size, 2))
        new = bounds(replace(sized, origin=(0.0, 0.0)))
        width, height = new[2] - new[0], new[3] - new[1]
        left = fixed[0] if right else fixed[0] - width
        top = fixed[1] if below else fixed[1] - height
        left = max(0.0, min(page[0] - (PAGE_MARGIN - 2) - width, left))
        top = max(0.0, min(page[1] - height, top))
        return replace(sized, origin=(left, top))
    return None


def copy_of(
    order: Command,
    page: int,
    size: Size,
    center: Point | None = None,
) -> Command | None:
    """The order that puts a copy of something on a page, with a name of its own.

    With ``center``, the copy is centred there; without, a little down and to
    the right of the original. It never leaves the page. None if it is
    something that cannot be copied (a mark on the text belongs to its words).
    """
    if not can_move(order):
        return None
    copy = replace(order, page=page, name=new_name())
    x0, y0, x1, y1 = bounds(copy, size[0])
    if center is None:
        dx = dy = PASTE_STEP
    else:
        dx, dy = center[0] - (x0 + x1) / 2, center[1] - (y0 + y1) / 2
    if isinstance(copy, AddTextBox):
        # A text is wrapped again where it lands: it must have its room there.
        dx = min(dx, size[0] - x1)
    dx, dy = _kept_inside(copy, dx, dy, size)
    copy = _shifted(copy, dx, dy)
    if isinstance(copy, AddTextBox) and copy.tip is not None:
        copy = replace(copy, tip=_inside(copy.tip, size))
    return copy


def side_near(order: AddPath | AddMeasure, point: Point, reach: float) -> int | None:
    """The side of a shape of several corners that passes by a point, or None."""
    if not side_middles(order):
        return None
    points = order.points
    after = [*points[1:], points[0]] if fewest_corners(order.kind) == 3 else points[1:]
    away, side = min(
        (to_segment(point, first, last), side)
        for side, (first, last) in enumerate(zip(points, after, strict=False))
    )
    return side if away <= reach else None


def corner_near(order: AddPath | AddMeasure, point: Point, reach: float) -> int | None:
    """The corner of a shape that is at a point, or None."""
    if not corner_by_corner(order):
        return None
    away, corner = min((math.dist(point, at), index) for index, at in enumerate(order.points))
    return corner if away <= reach else None


def with_arrow_changed(order: AddTextBox, page: Size) -> Replace:
    """The order that gives a text an arrow (down and to its left, or wherever
    there is room, to be taken from there to its place) or takes it away."""
    if order.tip is not None:
        return Replace(order, replace(order, tip=None))
    x0, y0, x1, y1 = bounds(order, page[0])
    x = x0 - 40 if x0 >= 48 else min(page[0], x1 + 40)
    y = y1 + 40 if y1 + 44 <= page[1] else max(0.0, y0 - 40)
    return Replace(order, replace(order, tip=(x, y)))


def with_number_sized(order: AddMeasure, times: float) -> Replace | None:
    """The order that makes the number of a measure bigger or smaller."""
    size = max(MIN_TEXT, min(MAX_TEXT, round(order.size * times * 2) / 2))
    return Replace(order, replace(order, size=size)) if size != order.size else None
