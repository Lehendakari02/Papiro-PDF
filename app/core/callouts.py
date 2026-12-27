"""The shape of a callout: a text in a box with an arrow to what it is about.

Only the geometry, the same for the PDF and for the screen. The text itself is
the text box of ``app.core.notes``; here is worked out where its frame goes and
how the arrow leaves it: from the middle of the side that looks at the tip, a
short straight stretch and then on to the tip, as Acrobat draws them.
"""

import math

Point = tuple[float, float]
Rect = tuple[float, float, float, float]

ROOM = 3.0  # points between the text box and the frame drawn around it
KNEE = 14.0  # how far the arrow goes straight out of the frame before bending
MIN_HEAD = 6.0  # the length of the head of an arrow drawn with a thin line


def frame_of(box: Rect) -> Rect:
    """The frame drawn around a text box."""
    x0, y0, x1, y1 = box
    return (x0 - ROOM, y0 - ROOM, x1 + ROOM, y1 + ROOM)


def box_of(frame: Rect) -> Rect:
    x0, y0, x1, y1 = frame
    return (x0 + ROOM, y0 + ROOM, x1 - ROOM, y1 - ROOM)


def leader(box: Rect, tip: Point) -> list[Point]:
    """The line of the arrow: its tip, where it bends and where it leaves the
    frame. Empty when the tip is on the text itself."""
    x0, y0, x1, y1 = frame_of(box)
    x, y = tip
    across = max(x0 - x, x - x1, 0.0)
    down = max(y0 - y, y - y1, 0.0)
    if across == 0 and down == 0:
        return []
    if across >= down * 0.5:
        side, way = (x0, -1.0) if x < x0 else (x1, 1.0)
        reach = min(KNEE, across / 2)
        middle = (y0 + y1) / 2
        return [tip, (side + way * reach, middle), (side, middle)]
    side, way = (y0, -1.0) if y < y0 else (y1, 1.0)
    reach = min(KNEE, down / 2)
    middle = (x0 + x1) / 2
    return [tip, (middle, side + way * reach), (middle, side)]


def head(line: list[Point], width: float) -> list[Point]:
    """The two short strokes at the tip of the arrow, as three points."""
    (ex, ey), (sx, sy) = line[0], line[1]
    length = math.hypot(ex - sx, ey - sy)
    if length == 0:
        return [line[0]]
    size = max(MIN_HEAD, width * 4.5)
    ux, uy = (ex - sx) / length, (ey - sy) / length
    back, side = (ex - ux * size, ey - uy * size), size * 0.5
    return [
        (back[0] - uy * side, back[1] + ux * side),
        (ex, ey),
        (back[0] + uy * side, back[1] - ux * side),
    ]


def distance(box: Rect, tip: Point, point: Point) -> float:
    """How far a point is from the arrow (not from the text)."""
    line = leader(box, tip)
    if not line:
        return math.inf
    return min(
        to_segment(point, first, second) for first, second in zip(line, line[1:], strict=False)
    )


def to_segment(point: Point, first: Point, second: Point) -> float:
    (px, py), (ax, ay), (bx, by) = point, first, second
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    if length == 0:
        return math.dist(point, first)
    along = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    return math.dist(point, (ax + along * dx, ay + along * dy))
