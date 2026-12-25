"""Highlighting, underlining or striking out a zone of a page, with no text to
select: a scanned page, a table that is a picture (task H.7).

The marker is passed over the paper and the lines of writing under it are
looked for in the picture of the page, so that the mark covers the line and
not a crooked box. What goes to the PDF is a mark like the ones on the text
(``commands.AddMarkup``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import median

from app.core.commands import (
    DEFAULT_COLORS,
    MARKUP_KINDS,
    AddMarkup,
    Color,
    CommandError,
    Mark,
    new_name,
    register_reader,
)
from app.core.ocr import SLANT_WIDTH, measure_slant

Rect = tuple[float, float, float, float]
Point = tuple[float, float]

DOTS = 100  # per inch, of the picture looked at
AROUND = 24.0  # points above and below the zone where its lines may go on
TALLEST = 34.0  # points: anything taller is a picture, not a line of writing
USUAL = 14.0  # the height of a mark where no line is found
STRAIGHT = 0.3  # degrees: less than this is not seen in a line
MARGIN = 1.5  # left around the ink of a line
_KNOWN = "_papiro_slopes"  # where an open document keeps what was measured


def _bands(rows: list[int], least: int) -> list[tuple[int, int]]:
    """The runs of rows with ink, [start, stop). Accents and the dots of the
    «i», apart from their line by a hair, go with it."""
    found: list[list[int]] = []
    for number, dark in enumerate(rows):
        if dark <= least:
            continue
        if found and number == found[-1][1]:
            found[-1][1] = number + 1
        else:
            found.append([number, number + 1])
    if len(found) < 2:
        return [tuple(band) for band in found]
    usual = median(sorted(stop - start for start, stop in found)[len(found) // 2 :])
    joined: list[list[int]] = []
    for start, stop in found:
        if joined:
            gap = start - joined[-1][1]
            small = min(stop - start, joined[-1][1] - joined[-1][0]) < usual * 0.35
            if small and gap <= max(1, usual * 0.3):
                joined[-1][1] = stop
                continue
        joined.append([start, stop])
    return [(start, stop) for start, stop in joined if stop - start >= max(2, usual * 0.25)]


def _slope(doc, page) -> float:
    """How much the writing of a page goes down for each point to the right
    (0 on a straight page). Looked at once for each page."""
    import pymupdf

    known = doc.__dict__.setdefault(_KNOWN, {})
    key = (page.xref, page.rotation)
    if key not in known:
        dpi = max(20, round(SLANT_WIDTH * 72 / max(1.0, page.rect.width)))
        picture = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, annots=False)
        degrees, across = measure_slant(picture)
        straight = across or abs(degrees) < STRAIGHT
        known[key] = 0.0 if straight else math.tan(math.radians(degrees))
    return known[key]


def _dark(picture) -> bytes:
    """One byte for each point of a grey picture: 1 if it is ink."""
    samples = bytes(picture.samples)
    amounts = [samples.count(tone) for tone in range(256)]
    # The paper is the lighter part, even if it is grey or yellowed.
    paper, seen = 255, 0
    while paper > 0 and seen < len(samples) * 0.4:
        seen += amounts[paper]
        paper -= 1
    ink = max(20, paper - 70)
    return samples.translate(bytes(1 if tone < ink else 0 for tone in range(256)))


def _ends(columns: list[int]) -> tuple[int, int] | None:
    """The first and the last column with writing; a lone speck does not count."""
    inked = [amount >= 2 for amount in columns]

    def first(places) -> int | None:
        return next((at for at in places if inked[at] and sum(inked[max(0, at - 8) : at + 9]) > 2),
                    None)  # fmt: skip

    left, right = first(range(len(inked))), first(range(len(inked) - 1, -1, -1))
    return None if left is None or right is None else (left, right + 1)


def lines_in(doc, page, start: Point, stop: Point) -> list[tuple[Rect, float]]:
    """The lines of writing under a marker passed from ``start`` to ``stop``
    (points of the page as shown): the rectangle that holds each one and how
    much it goes down to the right. Empty if they cannot be told (a photo)."""
    import pymupdf

    x0, x1 = sorted((start[0], stop[0]))
    centre, slope = (x0 + x1) / 2, _slope(doc, page)
    # As if the page were straight: the heights at the middle of the zone.
    y0, y1 = sorted(y - slope * (x - centre) for x, y in (start, stop))
    drift = abs(slope) * (x1 - x0) / 2
    clip = pymupdf.Rect(x0, y0 - AROUND - drift, x1, y1 + AROUND + drift) & page.rect
    if clip.is_empty or clip.width < 2:
        return []
    picture = page.get_pixmap(dpi=DOTS, clip=clip, colorspace=pymupdf.csGRAY, annots=False)
    width, height, stride = picture.width, picture.height, picture.stride
    if not width or not height:
        return []
    marks = _dark(picture)
    scale = 72 / DOTS
    middle_column = (centre - clip.x0) / scale

    def shift(column: float) -> int:
        return round(slope * (column - middle_column))

    # The ink of each row, following the slant a few columns at a time.
    step = max(4, min(width, int(1 / abs(slope)) if slope else width))
    rows = [0] * height
    for column in range(0, width, step):
        wide = min(step, width - column)
        moved = shift(column + wide / 2)
        for row in range(max(0, -moved), min(height, height - moved)):
            at = (row + moved) * stride + column
            rows[row] += marks.count(1, at, at + wide)
    # Specks and the vertical rules of a table darken every row a little.
    least = sorted(rows)[len(rows) // 5] + max(1, width // 120)
    found = []
    for first, last in _bands(rows, least):
        top, bottom = clip.y0 + first * scale, clip.y0 + last * scale
        if bottom - top > TALLEST:
            if bottom > y0 and top < y1:
                return []
            continue
        columns = []
        for column in range(width):
            moved = shift(column)
            up, down = max(0, first + moved), min(height, last + moved)
            columns.append(marks[up * stride + column : down * stride + column : stride].count(1))
        ends = _ends(columns)
        if ends is None:
            continue
        left = max(x0, clip.x0 + ends[0] * scale - MARGIN)
        right = min(x1, clip.x0 + ends[1] * scale + MARGIN)
        found.append((left, top - MARGIN, right, bottom + MARGIN))
    if not found:
        return []

    def inside(line: Rect) -> float:
        return (min(line[3], y1) - max(line[1], y0)) / (line[3] - line[1])

    chosen = [line for line in found if inside(line) >= 0.5]
    if not chosen or y1 - y0 < USUAL / 2:
        # A thin pass, over a line or just under it: the nearest one.
        middle = (y0 + y1) / 2

        def away(line: Rect) -> float:
            return max(line[1] - middle, middle - line[3], 0.0)

        nearest = min(found, key=away)
        near = max(4.0, (nearest[3] - nearest[1]) / 2)
        chosen = [nearest] if away(nearest) <= near else []
    lines = []
    for left, top, right, bottom in chosen:
        at_left, at_right = slope * (left - centre), slope * (right - centre)
        rect = (left, top + min(at_left, at_right), right, bottom + max(at_left, at_right))
        lines.append((rect, at_right - at_left))
    return lines


def _plain_box(page, start: Point, stop: Point) -> Rect:
    (x0, x1), (y0, y1) = sorted((start[0], stop[0])), sorted((start[1], stop[1]))
    if y1 - y0 < USUAL / 2:
        middle = (y0 + y1) / 2
        y0, y1 = middle - USUAL / 2, middle + USUAL / 2
    return (max(0.0, x0), max(0.0, y0), min(page.rect.width, x1), min(page.rect.height, y1))


@dataclass(frozen=True)
class MarkZone:
    """Mark a zone of a page. It is only the asking: ``prepared`` looks at the
    page and gives the mark itself, which is what is done, undone and written
    in the journal."""

    kind: str
    page: int
    start: Point  # where the marker went down, on the page as shown
    stop: Point  # and where it was lifted
    color: Color | None = None
    opacity: float = 1.0

    def prepared(self, doc) -> AddMarkup:
        if self.kind not in MARKUP_KINDS or not 0 <= self.page < doc.page_count:
            raise CommandError("nothing to mark there")
        page = doc[self.page]
        try:
            lines = lines_in(doc, page, self.start, self.stop)
        except Exception:
            lines = []  # a page that cannot be drawn: the box as it was made
        lines = lines or [(_plain_box(page, self.start, self.stop), 0.0)]
        rects = tuple(tuple(round(float(n), 2) for n in rect) for rect, _slant in lines)
        slants = tuple(round(slant, 2) for _rect, slant in lines)
        mark = Mark(self.page, rects, new_name(), slants if any(slants) else ())
        return AddMarkup(self.kind, (mark,), self.color or DEFAULT_COLORS[self.kind], self.opacity)

    def pages(self) -> list[int]:
        return [self.page]

    def apply(self, doc) -> list[int]:
        return self.prepared(doc).apply(doc)

    def undo(self, doc) -> list[int]:
        raise CommandError("the mark itself is what is undone")

    def to_dict(self) -> dict:
        return {
            "what": "mark_zone",
            "kind": self.kind,
            "page": self.page,
            "start": list(self.start),
            "stop": list(self.stop),
            "color": list(self.color) if self.color else None,
            "opacity": self.opacity,
        }

    @classmethod
    def from_dict(cls, data: dict) -> MarkZone:
        color = data.get("color")
        return cls(
            str(data["kind"]),
            int(data["page"]),
            tuple(float(n) for n in data["start"]),
            tuple(float(n) for n in data["stop"]),
            tuple(float(n) for n in color) if color else None,
            float(data.get("opacity", 1.0)),
        )


register_reader("mark_zone", MarkZone.from_dict)
