"""The lines of a plan, so that measuring sticks to them (task V.5).

A wall is measured from one corner to the other. Hitting the corner by eye is
hard, so the pointer goes by itself to the end of a line, to where two cross
or to the nearest line, as in the programs that draw plans.

A plan has tens of thousands of lines: the helper that owns the document reads
them once for each page and gives them sorted in squares, so that only the few
near the pointer are ever looked at.
"""

from __future__ import annotations

import math
from array import array
from dataclasses import dataclass, field

Point = tuple[float, float]

CELL = 32.0  # points: the side of each square
MOST = 400_000  # lines: a page with more is not read whole
END, CROSS, ON_LINE = "end", "cross", "line"
NEAREST = 40  # lines looked at to find where they cross


@dataclass(frozen=True)
class PlanLines:
    """The lines of a page by squares: four numbers for each (x0, y0, x1, y1),
    as the page is shown. A long line is in every square it goes through."""

    cells: dict[tuple[int, int], array] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.cells)

    def near(self, point: Point, reach: float) -> list[tuple[float, float, float, float]]:
        """The lines that may pass within ``reach`` of a point."""
        found = set()
        x, y = point
        for column in range(math.floor((x - reach) / CELL), math.floor((x + reach) / CELL) + 1):
            for row in range(math.floor((y - reach) / CELL), math.floor((y + reach) / CELL) + 1):
                numbers = self.cells.get((column, row))
                if numbers is not None:
                    found.update(zip(*[iter(numbers)] * 4, strict=True))
        return list(found)

    def snap(self, point: Point, reach: float) -> tuple[Point, str] | None:
        """The place of the plan a point is meant to be on, and what it is: the
        end of a line, a crossing or just a line. None if nothing is near."""
        lines = []
        end, away = None, reach
        for x0, y0, x1, y1 in self.near(point, reach):
            for corner in ((x0, y0), (x1, y1)):
                distance = math.dist(point, corner)
                if distance <= away:
                    end, away = corner, distance
            foot = _foot(point, (x0, y0), (x1, y1))
            distance = math.dist(point, foot)
            if distance <= reach:
                lines.append((distance, foot, (x0, y0), (x1, y1)))
        if end is not None:
            return end, END
        lines.sort(key=lambda one: one[0])
        cross, away = None, reach
        for index, one in enumerate(lines[:NEAREST]):
            for other in lines[index + 1 : NEAREST]:
                place = _crossing(one[2], one[3], other[2], other[3])
                if place is not None and math.dist(point, place) <= away:
                    cross, away = place, math.dist(point, place)
        if cross is not None:
            return cross, CROSS
        if lines and lines[0][0] <= reach * 0.7:
            return lines[0][1], ON_LINE
        return None


def _foot(point: Point, first: Point, last: Point) -> Point:
    """The place of a piece of line that is nearest to a point."""
    dx, dy = last[0] - first[0], last[1] - first[1]
    length = dx * dx + dy * dy
    if not length:
        return first
    along = ((point[0] - first[0]) * dx + (point[1] - first[1]) * dy) / length
    along = max(0.0, min(1.0, along))
    return (first[0] + along * dx, first[1] + along * dy)


def _crossing(a: Point, b: Point, c: Point, d: Point) -> Point | None:
    """Where two pieces of line cross, or None (also if they run together)."""
    rx, ry, sx, sy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    turn = rx * sy - ry * sx
    if abs(turn) < 1e-3 * math.hypot(rx, ry) * math.hypot(sx, sy) or not turn:
        return None
    t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / turn
    u = ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / turn
    if not (-1e-6 <= t <= 1 + 1e-6 and -1e-6 <= u <= 1 + 1e-6):
        return None
    return (a[0] + t * rx, a[1] + t * ry)


def sorted_lines(lines) -> PlanLines:
    """Put lines (x0, y0, x1, y1) in the squares they go through."""
    cells: dict[tuple[int, int], array] = {}
    for x0, y0, x1, y1 in lines:
        numbers = (x0, y0, x1, y1)
        first, last = (int(x0 // CELL), int(y0 // CELL)), (int(x1 // CELL), int(y1 // CELL))
        if first == last:
            places = (first,)
        elif first[0] == last[0]:
            low, high = sorted((first[1], last[1]))
            places = [(first[0], row) for row in range(low, high + 1)]
        elif first[1] == last[1]:
            low, high = sorted((first[0], last[0]))
            places = [(column, first[1]) for column in range(low, high + 1)]
        else:  # slanting: a column at a time
            places = []
            slope = (y1 - y0) / (x1 - x0)
            left, right = (x0, x1) if x0 < x1 else (x1, x0)
            for column in range(int(left // CELL), int(right // CELL) + 1):
                here = max(left, column * CELL), min(right, (column + 1) * CELL)
                rows = sorted(int((y0 + (x - x0) * slope) // CELL) for x in here)
                places += [(column, row) for row in range(rows[0], rows[1] + 1)]
        for place in places:
            square = cells.get(place)
            if square is None:
                square = cells[place] = array("f")
            square.extend(numbers)
    return PlanLines(cells)


def plan_lines(doc, number: int) -> PlanLines:
    """The lines that the page draws, straight ones and the ends of the curves."""
    page = doc[number]
    turn = page.rotation_matrix
    a, b, c, d, e, f = turn
    width, height = page.rect.width, page.rect.height
    lines: list[tuple[float, float, float, float]] = []

    def add(first, last) -> None:
        x0, y0 = first[0] * a + first[1] * c + e, first[0] * b + first[1] * d + f
        x1, y1 = last[0] * a + last[1] * c + e, last[0] * b + last[1] * d + f
        # What is wholly off the page is not seen; the rest is cut near it.
        if max(x0, x1) < 0 or min(x0, x1) > width or max(y0, y1) < 0 or min(y0, y1) > height:
            return
        if min(x0, y0, x1, y1) < -width - height or max(x0, y0, x1, y1) > 2 * (width + height):
            return
        lines.append((x0, y0, x1, y1))

    for path in page.get_cdrawings():
        if path.get("type") not in ("s", "f", "fs"):
            continue  # what only cuts or groups is not seen
        items = path["items"]
        for item in items:
            kind = item[0]
            if kind == "l":
                add(item[1], item[2])
            elif kind == "re":
                x0, y0, x1, y1 = item[1]
                corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
                for index, corner in enumerate(corners):
                    add(corner, corners[(index + 1) % 4])
            elif kind == "qu":
                ul, ur, ll, lr = item[1]
                for first, last in ((ul, ur), (ur, lr), (lr, ll), (ll, ul)):
                    add(first, last)
            elif kind == "c":  # a door that opens: where it starts and ends
                add(item[1], item[1])
                add(item[4], item[4])
        if path.get("closePath") and items[-1][0] == "l" and items[0][0] == "l":
            add(items[-1][2], items[0][1])
        if len(lines) > MOST:
            break
    return sorted_lines(lines)
