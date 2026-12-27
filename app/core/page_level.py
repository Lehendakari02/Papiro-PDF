"""Working on a page as if its text was written level.

A page may be turned (``/Rotate``: a landscape page, a scan put right, a page
turned in «Organizar»), and any page may have words that go up or down its
side. The tools that write text only know how to write it from left to right.
``levelled`` lends them the page turned so that those words are level: the
drawing gets a turn before it, its boxes and what lies on it (links, marks,
notes, fields) are turned too, and ``/Rotate`` is taken away. At the end all
goes back as it was, with what was changed in its place.

A turn is how much the page of the file has to be turned to the right
(clockwise) for the words to be level: 0, 90, 180 or 270.
"""

from __future__ import annotations

import contextlib
import re

from app.core import pdf_content

Box = tuple[float, float, float, float]
Matrix = pdf_content.Matrix

POINTS = ("QuadPoints", "Vertices", "L", "CL", "InkList")
_BOXES = ("MediaBox", "CropBox", "Rotate", "Contents")


def _turning(turn: int, box: Box) -> Matrix:
    """From the space of the page to the one of the page turned (y upwards):
    ``box``, the paper, ends with its corner at 0, 0."""
    x0, y0, x1, y1 = box
    return {
        0: (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        90: (0.0, -1.0, 1.0, 0.0, -y0, x1),
        180: (-1.0, 0.0, 0.0, -1.0, x1, y1),
        270: (0.0, 1.0, -1.0, 0.0, y1, -x0),
    }[turn % 360]


def through(matrix: Matrix, box) -> Box:
    """A box seen through a turn."""
    points = [
        (
            x * matrix[0] + y * matrix[2] + matrix[4],
            x * matrix[1] + y * matrix[3] + matrix[5],
        )
        for x in (box[0], box[2])
        for y in (box[1], box[3])
    ]
    return (
        min(x for x, _ in points),
        min(y for _, y in points),
        max(x for x, _ in points),
        max(y for _, y in points),
    )


def seen_turned(turn: int, size: tuple[float, float]) -> Matrix:
    """From the page not turned, as it is measured on the screen (from the
    top left corner, downwards; ``size``: its width and height), to the same
    page turned to the right."""
    width, height = size
    return {
        0: (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        90: (0.0, 1.0, -1.0, 0.0, height, 0.0),
        180: (-1.0, 0.0, 0.0, -1.0, width, height),
        270: (0.0, -1.0, 1.0, 0.0, 0.0, width),
    }[turn % 360]


def from_level(turn: int, size: tuple[float, float], rotation: int) -> Matrix:
    """From the page put level to the page as it is seen (``rotation``: how
    much the file says it is turned)."""
    back = pdf_content.inverse(seen_turned(turn, size))
    return pdf_content.multiply(back, seen_turned(rotation, size))


def way(turn: int, dx: float, dy: float) -> tuple[float, float]:
    """A move on the screen, as words that look turned ``turn`` to the right
    see it (their own right and down)."""
    return {
        0: (dx, dy),
        90: (dy, -dx),
        180: (-dx, -dy),
        270: (-dy, dx),
    }[turn % 360]


class Levelled:
    """The page while it is level."""

    def __init__(self, turn: int, size: tuple[float, float], rotation: int) -> None:
        self.turn = turn
        self._to_level = pdf_content.inverse(from_level(turn, size, rotation))
        self.redraw: set[int] = set()  # marks whose look has to be made again

    def box(self, seen) -> Box:
        """A box of the page as it is seen, in the page that is level."""
        return through(self._to_level, seen)


@contextlib.contextmanager
def levelled(doc, number: int, turn: int):
    """The page ``number`` with the words that need ``turn`` written level.
    (Without a turn it is the page as it is.)"""
    page = doc[number]
    size = (page.cropbox.width, page.cropbox.height)
    lent = Levelled(turn, size, page.rotation)
    if not turn:
        turned = page.rotation
        if turned:
            page.set_rotation(0)
        del page
        try:
            yield lent
        finally:
            if turned:
                doc[number].set_rotation(turned)
        return
    media = page.mediabox
    left, top = page.cropbox_position.x, media.y1 - page.cropbox.y0
    paper = (media.x0, media.y0, media.x1, media.y1)
    crop = (left, top - size[1], left + size[0], top)
    there = _turning(turn, paper)
    back = pdf_content.inverse(there)
    first = pdf_content.matrix_text(there).encode() + b" cm\n"
    # A page changed before has its drawing wrapped already: it is unwrapped,
    # or each change would add another turn.
    opened = b"q\n" + pdf_content.matrix_text(back).encode() + b" cm\n"
    closed = b"\nQ\n"

    xref = page.xref
    kept = {key: doc.xref_get_key(xref, key) for key in _BOXES}
    data = page.read_contents()
    inside = data.startswith(opened) and data.endswith(closed)
    level = data[len(opened) : -len(closed)] if inside else first + data
    marks = _points_of(doc, page)
    _put_contents(doc, xref, level)
    doc.xref_set_key(xref, "MediaBox", _numbers(through(there, paper)))
    doc.xref_set_key(xref, "CropBox", _numbers(through(there, crop)))
    doc.xref_set_key(xref, "Rotate", "0")
    turned = {}
    for one, key, value in marks:
        turned[one, key] = _through(value, there, key == "Rect")
        doc.xref_set_key(one, key, turned[one, key])
    del page
    try:
        yield lent
    finally:
        page = doc[number]
        after = page.read_contents()
        for key, (kind, value) in kept.items():
            if key != "Contents":
                doc.xref_set_key(xref, key, value if kind != "null" else "null")
        if after == level:
            doc.xref_set_key(xref, "Contents", kept["Contents"][1])
        else:
            whole = after[len(first) :] if after.startswith(first) else opened + after + closed
            _put_contents(doc, xref, whole)
        was = {(one, key): value for one, key, value in marks}
        for one, key, value in _points_of(doc, page):
            if turned.get((one, key)) == value:
                value = was[one, key]  # exactly as it was
            else:
                value = _through(value, back, key == "Rect")
            doc.xref_set_key(one, key, value)
        del page
        if lent.redraw:
            for annot in list(doc[number].annots() or ()):
                if annot.xref in lent.redraw:
                    annot.update()


def _put_contents(doc, page_xref: int, data: bytes) -> None:
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, data, compress=True)
    doc.xref_set_key(page_xref, "Contents", f"{xref} 0 R")


def _numbers(values) -> str:
    return "[" + " ".join(pdf_content.number(value) for value in values) + "]"


def _points_of(doc, page) -> list[tuple[int, str, str]]:
    """Every place written in what lies on the page: (xref, key, numbers)."""
    found = []
    for xref, _kind, _name in page.annot_xrefs():
        if xref <= 0:
            continue
        for key in ("Rect", *POINTS):
            value = points_of(doc, xref, key)
            if value is not None:
                found.append((xref, key, value))
    return found


def points_of(doc, xref: int, key: str) -> str | None:
    """The numbers of a place of an annotation, as they are written."""
    kind, value = doc.xref_get_key(xref, key)
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
        kind = "array"
    return value if kind == "array" and "R" not in value else None


def changed_points(value: str, change) -> str:
    """The same list of places with ``change(x, y)`` done to each."""
    parts = re.split(r"([\[\]\s]+)", value)
    places = []
    for at, part in enumerate(parts):
        with contextlib.suppress(ValueError):
            float(part)
            places.append(at)
    for one, other in zip(places[::2], places[1::2], strict=False):
        x, y = change(float(parts[one]), float(parts[other]))
        parts[one], parts[other] = pdf_content.number(x), pdf_content.number(y)
    return "".join(parts)


def _through(value: str, matrix: Matrix, is_box: bool) -> str:
    a, b, c, d, e, f = matrix
    if is_box:
        numbers = re.findall(r"[-+.\d]+", value)
        if len(numbers) == 4:
            return _numbers(through(matrix, tuple(float(one) for one in numbers)))
    return changed_points(value, lambda x, y: (x * a + y * c + e, x * b + y * d + f))
