"""Measuring on a plan: distances, perimeters and areas at its scale (task V.5).

A measure is a standard annotation ("Line", "PolyLine" or "Polygon", each with
its "dimension" intent), so any viewer shows it and Acrobat knows it for a
measure: what one unit of the page is worth goes in its ``/Measure``, and what
it says, in ``/Contents``. Its look (the line, the ends and the number written
over it) is drawn here, the same for every viewer.

The scale of a page is kept where the standard says as well: a viewport
(``/VP``) with its own ``/Measure``. The ones a plan already brings are read,
so a drawing exported with its scale is measured right at once; if a sheet has
several (a floor plan and a detail), each place has its own.

A scale is one number here: how many times bigger reality is than the paper
(50 for 1:50). Measured from something known it need not be round.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace

from app.core import callouts
from app.core.commands import (
    Color,
    CommandError,
    find_annotation,
    new_name,
    register_reader,
)
from app.core.drawing import (
    AREA,
    DISTANCE,
    MEASURES,
    MIN_SHAPE,
    PERIMETER,
    Point,
    _area,
    _color,
    _in_polygon,
    _points,
    _remove,
    clamp_width,
    fewest_corners,
    fill_tone,
    tidy_corners,
)

MEASURE_COLOR: Color = (0.85, 0.15, 0.15)
MEASURE_KEY = "LectorPDFMeasure"  # in the annotation: what it was made with
SCALE_KEY = "LectorPDFScale"  # in a viewport: put by this program, for all the page
POINT = 0.0254 / 72  # metres
MIN_RATIO, MAX_RATIO = 1e-4, 1e9
MIN_TEXT, MAX_TEXT = 4.0, 96.0
MAX_TITLE = 80  # letters
MAX_DECIMALS = 4
SQUARED = "²"

# Each unit: metres, and the decimals its numbers have if nobody says.
UNITS: dict[str, tuple[float, int]] = {
    "m": (1.0, 2),
    "cm": (0.01, 1),
    "mm": (0.001, 0),
    "km": (1000.0, 3),
    "ft": (0.3048, 2),
    "in": (0.0254, 1),
    "yd": (0.9144, 2),
    "mi": (1609.344, 3),
}
_ALIASES = {
    "meter": "m", "meters": "m", "metre": "m", "metres": "m", "metro": "m", "metros": "m",
    "centimeter": "cm", "centimeters": "cm", "millimeter": "mm", "millimeters": "mm",
    "kilometer": "km", "kilometers": "km",
    "'": "ft", "foot": "ft", "feet": "ft", "ft.": "ft",
    '"': "in", "inch": "in", "inches": "in", "in.": "in",
    "yard": "yd", "yards": "yd", "yd.": "yd", "mile": "mi", "miles": "mi", "mi.": "mi",
}  # fmt: skip


def number_text(value: float, decimals: int, comma: bool = True) -> str:
    """A number as it is read: 1.234,50 (or 1,234.50)."""
    text = f"{value:,.{decimals}f}"
    return text.translate(str.maketrans(",.", ".,")) if comma else text


@dataclass(frozen=True)
class Scale:
    """How much what is drawn measures in reality, and how it is said."""

    ratio: float = 1.0  # reality / paper: 50 for 1:50, 1 to measure the paper itself
    unit: str = "m"  # one of UNITS
    decimals: int = 2

    @property
    def on_paper(self) -> bool:
        """Whether it measures the sheet itself, with no scale."""
        return abs(self.ratio - 1) < 1e-9

    def length(self, points: float) -> float:
        """A length of the page (in points), in the unit of the scale."""
        return points * POINT * self.ratio / UNITS[self.unit][0]

    def area(self, points: float) -> float:
        return points * (POINT * self.ratio / UNITS[self.unit][0]) ** 2

    def title(self, comma: bool = True) -> str:
        """The scale as it is written on a plan: "1:50", "1:49,8" or "2:1"."""
        ratio = self.ratio

        def short(value: float) -> str:
            near = round(value)
            if near and abs(value - near) / value < 5e-4:
                return number_text(near, 0, comma)
            return number_text(value, 2 if value < 10 else 1, comma)

        return f"1:{short(ratio)}" if ratio >= 0.9995 else f"{short(1 / ratio)}:1"

    def to_dict(self) -> dict:
        return {"ratio": self.ratio, "unit": self.unit, "decimals": self.decimals}

    @classmethod
    def from_dict(cls, data: dict) -> Scale:
        return new_scale(data["ratio"], str(data["unit"]), data.get("decimals"))


PAPER = Scale(1.0, "cm", 1)


def new_scale(ratio: float, unit: str = "m", decimals: int | None = None) -> Scale:
    """A scale that can be used. Raises ValueError if it cannot be one."""
    ratio = float(ratio)
    if unit not in UNITS or not MIN_RATIO <= ratio <= MAX_RATIO:
        raise ValueError("not a scale")
    if decimals is None:
        decimals = UNITS[unit][1]
    return Scale(ratio, unit, max(0, min(MAX_DECIMALS, int(decimals))))


def scale_from_known(points: float, real: float, unit: str, decimals: int | None = None) -> Scale:
    """The scale with which something ``points`` long on the page measures
    ``real`` in reality. Raises ValueError if it makes no sense."""
    if points <= 0 or real <= 0 or unit not in UNITS:
        raise ValueError("not a measure")
    return new_scale(real * UNITS[unit][0] / (points * POINT), unit, decimals)


def read_number(text: str) -> float | None:
    """A number as anybody writes it: "3,45", "3.45", "1.234,5"."""
    text = re.sub(r"[\s\u00a0\u202f']", "", text)
    if not re.fullmatch(r"\d*(?:[.,]\d+)*[.,]?", text) or not re.search(r"\d", text):
        return None
    marks = re.findall(r"[.,]", text)
    if len(set(marks)) == 2:  # the last one is the decimal one
        thousands = "." if marks[-1] == "," else ","
        if marks.count(marks[-1]) > 1:
            return None
        text = text.replace(thousands, "")
    elif len(marks) > 1:  # 1.234.567
        text = text.replace(marks[0], "")
    return float(text.replace(",", "."))


def read_ratio(text: str) -> float | None:
    """A scale as it is written: "1:50", "1/50", "50" or "2:1"."""
    parts = re.split(r"\s*[:/]\s*", text.strip())
    # On a plan 1:1.000 is a thousand: no scale is written with three decimals.
    parts = [
        re.sub(r"[.,]", "", part) if re.fullmatch(r"[1-9]\d{0,2}(?:[.,]\d{3})+", part) else part
        for part in parts
    ]
    numbers = [read_number(part) for part in parts]
    if len(numbers) == 1:
        numbers = [1.0, *numbers]
    if len(numbers) != 2 or None in numbers or 0 in numbers:
        return None
    ratio = numbers[1] / numbers[0]
    return ratio if MIN_RATIO <= ratio <= MAX_RATIO else None


# ---- how much something measures ---------------------------------------------


def length_of(points) -> float:
    return sum(math.dist(one, other) for one, other in zip(points, points[1:], strict=False))


def outline_length(points) -> float:
    """The way round a closed shape."""
    return length_of([*points, points[0]])


def area_of(points) -> float:
    return abs(_area(tuple(points))) / 2 if len(points) >= 3 else 0.0


def crossed(points) -> bool:
    """Whether the sides of a closed shape cross: then it has no true area."""
    count = len(points)

    def turn(a, b, c) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    for one in range(count):
        a, b = points[one], points[(one + 1) % count]
        for other in range(one + 2, count):
            if (other + 1) % count == one:
                continue
            c, d = points[other], points[(other + 1) % count]
            if turn(a, b, c) * turn(a, b, d) < 0 and turn(c, d, a) * turn(c, d, b) < 0:
                return True
    return False


def amount(kind: str, points, scale: Scale) -> float:
    """What it measures, in the unit of the scale (squared for an area)."""
    if kind == AREA:
        return scale.area(area_of(points))
    return scale.length(length_of(points))


def amount_text(kind: str, value: float, scale: Scale, comma: bool = True) -> str:
    unit = scale.unit + (SQUARED if kind == AREA else "")
    return f"{number_text(value, scale.decimals, comma)} {unit}"


def said(kind: str, points, scale: Scale, comma: bool = True) -> str:
    """What it measures, to read: "3,45 m" or "12,50 m²"."""
    return amount_text(kind, amount(kind, points, scale), scale, comma)


# ---- its look, the same for the PDF and for the screen --------------------------


@dataclass(frozen=True)
class Label:
    """The number written on a measure: where its middle is, towards where it
    is read (a unit vector) and its lines with how wide each is."""

    middle: Point
    along: Point
    lines: tuple[tuple[str, float], ...]
    size: float

    @property
    def half(self) -> tuple[float, float]:
        """Half of its width and of its height, with a little air."""
        width = max(width for _text, width in self.lines)
        return (width / 2 + 0.25 * self.size, len(self.lines) * 0.6 * self.size + 0.1 * self.size)

    def at(self, along: float, down: float) -> Point:
        """A place told from its middle, in its own directions."""
        (x, y), (ux, uy) = self.middle, self.along
        return (x + ux * along - uy * down, y + uy * along + ux * down)

    def corners(self) -> list[Point]:
        across, high = self.half
        return [
            self.at(x, y)
            for x, y in ((-across, -high), (across, -high), (across, high), (-across, high))
        ]

    def baselines(self) -> list[tuple[str, Point]]:
        """Each line with where its first letter stands."""
        count = len(self.lines)
        return [
            (
                text,
                self.at(-width / 2, (row - (count - 1) / 2) * 1.2 * self.size + 0.36 * self.size),
            )
            for row, (text, width) in enumerate(self.lines)
        ]


def _text_width(text: str, size: float) -> float:
    from app.core.notes import SANS, text_width

    return text_width(text, SANS, size)


def _can_write(text: str) -> bool:
    try:
        text.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


def _middle_of(points) -> Point:
    """A good place inside a closed shape for its number: its centre if it is
    well inside, or the place farthest from its sides."""
    corners = list(points)
    sides = list(zip(corners, [*corners[1:], corners[0]], strict=True))

    def room(point: Point) -> float:
        away = min(callouts.to_segment(point, a, b) for a, b in sides)
        return away if _in_polygon(point, corners) else -away

    twice = _area(tuple(corners))
    x0, y0 = min(x for x, _ in corners), min(y for _, y in corners)
    x1, y1 = max(x for x, _ in corners), max(y for _, y in corners)
    spots = [
        (x0 + (x1 - x0) * (column + 0.5) / 12, y0 + (y1 - y0) * (row + 0.5) / 12)
        for row in range(12)
        for column in range(12)
    ]
    best = max(spots, key=room)
    if abs(twice) > 1e-6:
        cx = cy = 0.0
        for (ax, ay), (bx, by) in sides:
            part = ax * by - bx * ay
            cx, cy = cx + (ax + bx) * part, cy + (ay + by) * part
        centre = (cx / (3 * twice), cy / (3 * twice))
        if room(centre) >= 0.6 * room(best):
            return centre
    return best


def label_of(kind: str, points, size: float, texts, page: tuple[float, float]) -> Label | None:
    """Where the number of a measure goes: over its line (the longest one of a
    perimeter) and readable, or in the middle of an area. Never off the page."""
    lines = tuple((text, _text_width(text, size)) for text in texts if text)
    if not lines or len(points) < 2:
        return None
    if kind == AREA and len(points) >= 3:
        return _on_page(Label(_middle_of(points), (1.0, 0.0), lines, size), page)
    first, last = max(
        zip(points, points[1:], strict=False), key=lambda side: math.dist(side[0], side[1])
    )
    dx, dy = last[0] - first[0], last[1] - first[1]
    length = math.hypot(dx, dy)
    ux, uy = (dx / length, dy / length) if length else (1.0, 0.0)
    if ux < -0.01 or (abs(ux) <= 0.01 and uy > 0):  # read from left to right, or upwards
        ux, uy = -ux, -uy
    middle = ((first[0] + last[0]) / 2, (first[1] + last[1]) / 2)
    label = Label(middle, (ux, uy), lines, size)
    away = label.half[1] + 0.3 * size
    over, under = (replace(label, middle=label.at(0, way * away)) for way in (-1, 1))
    inside = _outside(over, page) <= _outside(under, page) + 0.01
    return _on_page(over if inside else under, page)


def _outside(label: Label, page: tuple[float, float]) -> float:
    return sum(
        max(0.0, -x) + max(0.0, x - page[0]) + max(0.0, -y) + max(0.0, y - page[1])
        for x, y in label.corners()
    )


def _on_page(label: Label, page: tuple[float, float]) -> Label:
    """The label pushed inside the page if some of it was out."""
    xs, ys = zip(*label.corners(), strict=True)
    dx = max(0.0, -min(xs)) or min(0.0, page[0] - max(xs))
    dy = max(0.0, -min(ys)) or min(0.0, page[1] - max(ys))
    x, y = label.middle
    return replace(label, middle=(x + dx, y + dy))


def end_marks(kind: str, points, size: float) -> list[list[Point]]:
    """The short strokes across the two ends of what is measured along."""
    if kind == AREA or len(points) < 2 or math.dist(points[0], points[-1]) < 0.01:
        return []
    marks = []
    for end, near in ((points[0], points[1]), (points[-1], points[-2])):
        length = math.dist(end, near)
        if not length:
            continue
        ux, uy = (near[0] - end[0]) / length, (near[1] - end[1]) / length
        half = 0.4 * size
        marks.append(
            [(end[0] - uy * half, end[1] + ux * half), (end[0] + uy * half, end[1] - ux * half)]
        )
    return marks


def text_size_for(page: tuple[float, float]) -> float:
    """The letters of a measure on a page: bigger on the big sheet of a plan,
    where 9 points would be unreadable with the whole of it in sight."""
    return max(8.0, min(24.0, round(min(page) / 66 * 2) / 2))


# ---- putting a measure ---------------------------------------------------------


@dataclass(frozen=True)
class AddMeasure:
    """A distance, a perimeter or an area, through its corners."""

    kind: str  # one of MEASURES
    page: int
    points: tuple[Point, ...]  # as the page is shown
    scale: Scale
    color: Color
    width: float
    size: float  # of the number
    name: str
    title: str = ""  # what the user calls it: "Salón"
    comma: bool = True  # how its numbers are written

    @property
    def text(self) -> str:
        """What it measures, to read."""
        return said(self.kind, self.points, self.scale, self.comma)

    @property
    def texts(self) -> tuple[str, ...]:
        """What is written on the page: its name, if its letters can be
        written there, and what it measures."""
        shown = (self.title,) if self.title and _can_write(self.title) else ()
        return (*shown, self.text)

    def label(self, page: tuple[float, float]) -> Label | None:
        return label_of(self.kind, self.points, self.size, self.texts, page)

    def pages(self) -> list[int]:
        return [self.page]

    def apply(self, doc) -> list[int]:
        if self.kind not in MEASURES:
            raise CommandError(f"unknown measure: {self.kind}")
        if len(self.points) < fewest_corners(self.kind):
            raise CommandError("it has too few corners")
        try:
            page = doc[self.page]
            if find_annotation(page, self.name) is None:
                self._put(doc, page)
        except CommandError:
            raise
        except Exception as error:  # PyMuPDF raises several unrelated error types
            raise CommandError(f"cannot put the measure: {error}") from error
        return self.pages()

    def _put(self, doc, page) -> None:
        import pymupdf

        turn = page.derotation_matrix
        corners = [pymupdf.Point(point) * turn for point in self.points]
        add = {AREA: page.add_polygon_annot, PERIMETER: page.add_polyline_annot}.get(self.kind)
        annotation = add(corners) if add else page.add_line_annot(*corners[:2])
        annotation.set_border(width=clamp_width(self.width))
        if self.kind == AREA:
            annotation.set_colors(stroke=self.color, fill=fill_tone(self.color))
        else:
            annotation.set_colors(stroke=self.color)
        annotation.update()
        xref = annotation.xref
        words = f"{self.title}: {self.text}" if self.title else self.text
        intent = {DISTANCE: "LineDimension", PERIMETER: "PolyLineDimension"}
        keys = {
            "NM": f"({self.name})",
            "Contents": pymupdf.get_pdf_str(words),
            "IT": "/" + intent.get(self.kind, "PolygonDimension"),
            "Measure": measure_written(self.scale, _user_unit(doc, page), self.comma),
            MEASURE_KEY: (
                f"<</Kind/{self.kind}/Ratio {_number(self.scale.ratio)}/Unit/{self.scale.unit}"
                f"/Decimals {self.scale.decimals}/Comma {'true' if self.comma else 'false'}"
                f"/Size {_number(self.size)}/Title{pymupdf.get_pdf_str(self.title)}>>"
            ),
        }
        if self.kind == DISTANCE:
            keys |= {"LE": "[/Butt/Butt]", "Cap": "true", "CP": "/Top"}
        elif self.kind == PERIMETER:
            keys["LE"] = "[/Butt/Butt]"
        for key, value in keys.items():
            doc.xref_set_key(xref, key, value)
        self._draw(doc, page, xref)

    def _draw(self, doc, page, xref: int) -> None:
        """Its look, in the directions of the PDF: the same in every viewer."""
        import pymupdf

        from app.core.page_marks import _to_pdf

        to_file = _to_pdf(doc, page)
        grow = 1 / _user_unit(doc, page)  # of the thicknesses and the letters

        def place(point) -> Point:
            moved = pymupdf.Point(point) * to_file
            return (moved.x, moved.y)

        def pair(point) -> str:
            return f"{point[0]:.2f} {point[1]:.2f}"

        def path(points) -> str:
            first, *rest = [pair(place(point)) for point in points]
            return f"{first} m " + " ".join(f"{point} l" for point in rest)

        color = "{:g} {:g} {:g}".format(*(round(part, 4) for part in self.color))
        tone = "{:g} {:g} {:g}".format(*(round(part, 4) for part in fill_tone(self.color)))
        width = clamp_width(self.width) * grow
        drawn, reach = [], list(self.points)
        if self.kind == AREA:
            drawn.append(f"q /Tint gs {tone} rg {path(self.points)} h f Q")
        drawn.append(f"q {color} RG {width:.3f} w 1 j {path(self.points)}")
        drawn[-1] += " h S" if self.kind == AREA else " S"
        for mark in end_marks(self.kind, self.points, self.size):
            drawn.append(f"{path(mark)} S")
            reach += mark
        drawn.append("Q")
        label = self.label((page.rect.width, page.rect.height))
        if label is not None:
            corners = label.corners()
            reach += corners
            drawn.append(f"q /Paper gs 1 1 1 rg {path(corners)} h f Q")
            (ox, oy), (ax, ay) = place((0, 0)), place(label.along)
            cos, sin = (ax - ox) / grow, (ay - oy) / grow
            drawn.append(f"BT /Helv {label.size * grow:.3f} Tf {color} rg")
            from app.core.notes import _pdf_text

            for text, start in label.baselines():
                drawn.append(
                    f"{cos:.5f} {sin:.5f} {-sin:.5f} {cos:.5f} {pair(place(start))} Tm "
                    + _pdf_text(text)
                )
            drawn.append("ET")
        spots, room = [place(point) for point in reach], width + 1
        x0, y0 = min(x for x, _ in spots) - room, min(y for _, y in spots) - room
        x1, y1 = max(x for x, _ in spots) + room, max(y for _, y in spots) + room
        box = f"[{x0:.2f} {y0:.2f} {x1:.2f} {y1:.2f}]"
        look = doc.get_new_xref()
        doc.update_object(
            look,
            f"<</Type/XObject/Subtype/Form/BBox{box}/Resources<<"
            "/Font<</Helv<</Type/Font/Subtype/Type1/BaseFont/Helvetica"
            "/Encoding/WinAnsiEncoding>>>>"
            "/ExtGState<</Tint<</Type/ExtGState/BM/Multiply>>"
            "/Paper<</Type/ExtGState/ca 0.8>>>>>>>>",
        )
        doc.update_stream(look, "\n".join(drawn).encode("ascii"))
        doc.xref_set_key(xref, "AP", f"<</N {look} 0 R>>")
        doc.xref_set_key(xref, "Rect", box)
        doc.xref_set_key(xref, "RD", "null")

    def undo(self, doc) -> list[int]:
        return _remove(doc, self.page, self.name)

    def to_dict(self) -> dict:
        return {
            "what": "add_measure",
            "kind": self.kind,
            "page": self.page,
            "points": [list(point) for point in self.points],
            "scale": self.scale.to_dict(),
            "color": list(self.color),
            "width": self.width,
            "size": self.size,
            "name": self.name,
            "title": self.title,
            "comma": self.comma,
        }

    @classmethod
    def from_dict(cls, data: dict) -> AddMeasure:
        return cls(
            str(data["kind"]),
            int(data["page"]),
            _points(data["points"]),
            Scale.from_dict(data["scale"]),
            _color(data["color"]),
            float(data["width"]),
            float(data["size"]),
            str(data["name"]),
            str(data.get("title", "")),
            data.get("comma", True) is True,
        )


def new_measure(
    kind: str,
    page: int,
    points,
    scale: Scale,
    color: Color = MEASURE_COLOR,
    width: float = 1.0,
    size: float = 9.0,
    comma: bool = True,
) -> AddMeasure | None:
    """The order for a measure, or None if it has too few corners or is too
    small to be meant."""
    corners = tidy_corners(kind, points)
    if kind == DISTANCE:
        corners = corners[:2]
    if len(corners) < fewest_corners(kind) or outline_length(corners) < 2 * MIN_SHAPE:
        return None
    size = max(MIN_TEXT, min(MAX_TEXT, float(size)))
    return AddMeasure(
        kind, page, corners, scale, color, clamp_width(width), size, new_name(), "", comma
    )


def tidy_title(title: str) -> str:
    return " ".join(title.split())[:MAX_TITLE]


# ---- as the standard writes a scale -----------------------------------------------


def _number(value: float) -> str:
    """A number as a PDF writes it: never with an exponent."""
    decimals = 8 - math.floor(math.log10(abs(value))) if value else 0
    text = f"{value:.{max(0, min(20, decimals))}f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return text or "0"


def _user_unit(doc, page) -> float:
    """What one unit of the coordinates of a page is worth, in points."""
    kind, value = doc.xref_get_key(page.xref, "UserUnit")
    try:
        unit = float(value) if kind in ("int", "float") else 1.0
    except ValueError:
        return 1.0
    return unit if unit > 0 else 1.0


def measure_written(scale: Scale, user_unit: float = 1.0, comma: bool = True) -> str:
    """The ``/Measure`` dictionary of a scale."""
    import pymupdf

    worth = scale.length(user_unit)  # of one unit of the page, in the unit said
    marks = "/RT(.)/RD(,)" if comma else "/RT(,)/RD(.)"
    exact = f"/D {10**scale.decimals}/FD true{marks}"
    unit, square = scale.unit, pymupdf.get_pdf_str(scale.unit + SQUARED)
    return (
        f"<</Type/Measure/Subtype/RL/R({scale.title(comma)})"
        f"/X[<</Type/NumberFormat/U({unit})/C {_number(worth)}{exact}>>]"
        f"/D[<</Type/NumberFormat/U({unit})/C 1{exact}>>]"
        f"/A[<</Type/NumberFormat/U{square}/C 1{exact}>>]>>"
    )


def _unit_of(text: str) -> str | None:
    text = text.strip()
    if text in UNITS:
        return text
    text = text.lower()
    return text if text in UNITS else _ALIASES.get(text)


class _Reader:
    """Reads dictionaries of the PDF whether written in place or apart."""

    def __init__(self, doc) -> None:
        import pymupdf

        self.mupdf = pymupdf.mupdf
        self.pdf = pymupdf._as_pdf_document(doc)

    def object(self, xref: int):
        return self.mupdf.pdf_load_object(self.pdf, xref)

    def get(self, node, *keys):
        for key in keys:
            if node is None or not node.m_internal:
                return None
            if isinstance(key, int):
                if not self.mupdf.pdf_is_array(node) or key >= self.mupdf.pdf_array_len(node):
                    return None
                node = self.mupdf.pdf_array_get(node, key)
            else:
                if not self.mupdf.pdf_is_dict(node):
                    return None
                node = self.mupdf.pdf_dict_gets(node, key)
        return node if node is not None and node.m_internal else None

    def number(self, node, *keys) -> float | None:
        found = self.get(node, *keys)
        if found is None or not self.mupdf.pdf_is_number(found):
            return None
        return self.mupdf.pdf_to_real(found)

    def text(self, node, *keys) -> str:
        found = self.get(node, *keys)
        if found is None:
            return ""
        if self.mupdf.pdf_is_name(found):
            return self.mupdf.pdf_to_name(found)
        return self.mupdf.pdf_to_text_string(found) if self.mupdf.pdf_is_string(found) else ""

    def length(self, node) -> int:
        if node is None or not self.mupdf.pdf_is_array(node):
            return 0
        return self.mupdf.pdf_array_len(node)

    def written(self, node, depth: int = 0) -> str:
        """An object written whole, with no reference to others: it can be
        kept and put back whatever becomes of the numbers of the document."""
        mupdf = self.mupdf
        if node is None or not node.m_internal or depth > 12:
            return "null"
        if mupdf.pdf_is_array(node):
            parts = [
                self.written(mupdf.pdf_array_get(node, index), depth + 1)
                for index in range(mupdf.pdf_array_len(node))
            ]
            return "[" + " ".join(parts) + "]"
        if mupdf.pdf_is_dict(node):
            parts = []
            for index in range(mupdf.pdf_dict_len(node)):
                name = mupdf.pdf_to_name(mupdf.pdf_dict_get_key(node, index))
                value = self.written(mupdf.pdf_dict_get_val(node, index), depth + 1)
                parts.append(f"/{_name_written(name)} {value}")
            return "<<" + " ".join(parts) + ">>"
        if mupdf.pdf_is_name(node):
            return "/" + _name_written(mupdf.pdf_to_name(node))
        if mupdf.pdf_is_string(node):
            import pymupdf

            return pymupdf.get_pdf_str(mupdf.pdf_to_text_string(node))
        if mupdf.pdf_is_bool(node):
            return "true" if mupdf.pdf_to_bool(node) else "false"
        if mupdf.pdf_is_int(node):
            return str(mupdf.pdf_to_int(node))
        if mupdf.pdf_is_real(node):
            return _number(mupdf.pdf_to_real(node))
        return "null"


def _name_written(name: str) -> str:
    plain = re.compile(rb"[A-Za-z0-9_.+-]")
    return "".join(
        chr(byte) if plain.fullmatch(bytes([byte])) else f"#{byte:02X}"
        for byte in name.encode("utf-8")
    )


def _scale_read(reader: _Reader, measure, user_unit: float) -> Scale | None:
    """The scale a ``/Measure`` says, or None if it is of another kind (a map
    with its coordinates) or its units are not known."""
    if reader.get(measure) is None or reader.text(measure, "Subtype") not in ("", "RL"):
        return None
    worth = reader.number(measure, "X", 0, "C")
    if worth is None or worth <= 0:
        return None
    up = reader.number(measure, "Y", 0, "C")
    if up is not None and abs(up - worth) > 0.01 * worth:
        return None  # a graph, not a plan
    unit = _unit_of(reader.text(measure, "X", 0, "U"))
    shown = _unit_of(reader.text(measure, "D", 0, "U"))
    if unit is not None:
        metres = worth * UNITS[unit][0]
    elif shown is not None:  # the first unit is one of its own: the next one tells
        metres = worth * (reader.number(measure, "D", 0, "C") or 1.0) * UNITS[shown][0]
    else:
        return None
    exact = reader.number(measure, "D", 0, "D")
    decimals = None
    if exact is not None and reader.text(measure, "D", 0, "F") in ("", "D"):
        decimals = max(0, round(math.log10(exact))) if exact >= 1 else None
    ratio = metres / (user_unit * POINT)
    if round(ratio) and abs(ratio - round(ratio)) < 1e-6 * ratio:
        ratio = float(round(ratio))  # numbers of a PDF are kept a little rounded
    try:
        return new_scale(ratio, shown or unit, decimals)
    except ValueError:
        return None


# ---- the scale of a page ------------------------------------------------------------


@dataclass(frozen=True)
class PageScale:
    """The scale of a page or of a part of it (as the page is shown)."""

    rect: tuple[float, float, float, float]
    scale: Scale
    ours: bool = False  # put here: it is for all the page


def page_scales(doc, number: int) -> list[PageScale]:
    """The scales a page says, the one that counts more the last."""
    import pymupdf

    from app.core.page_marks import _to_pdf

    page = doc[number]
    if doc.xref_get_key(page.xref, "VP")[0] == "null":
        return []
    reader = _Reader(doc)
    views = reader.get(reader.object(page.xref), "VP")
    found, back, unit = [], ~_to_pdf(doc, page), _user_unit(doc, page)
    for index in range(reader.length(views)):
        view = reader.get(views, index)
        scale = _scale_read(reader, reader.get(view, "Measure"), unit)
        if scale is None:
            continue
        numbers = [reader.number(view, "BBox", at) for at in range(4)]
        ours = reader.get(view, SCALE_KEY) is not None
        if None in numbers:
            if not ours:
                continue
            numbers = [0, 0, 0, 0]
        rect = (pymupdf.Rect(numbers).normalize() * back).normalize()
        found.append(PageScale(tuple(rect), scale, ours))
    return found


def scale_at(scales, point: Point | None) -> Scale | None:
    """The scale at a place of a page, or None if nothing says it. Without a
    place, the one of the page."""
    for one in reversed(list(scales)):
        x0, y0, x1, y1 = one.rect
        if one.ours or point is None or (x0 <= point[0] <= x1 and y0 <= point[1] <= y1):
            return one.scale
    return None


def viewports_written(doc, page) -> str:
    """The viewports of a page, written whole ("null": it has none)."""
    if doc.xref_get_key(page.xref, "VP")[0] == "null":
        return "null"
    reader = _Reader(doc)
    return reader.written(reader.get(reader.object(page.xref), "VP"))


def _write_scale(doc, page, scale: Scale | None, comma: bool = True) -> None:
    """Leave ``scale`` as the one of all the page (None: only the ones it
    brought from elsewhere)."""
    reader = _Reader(doc)
    views = reader.get(reader.object(page.xref), "VP")
    kept = []
    for index in range(reader.length(views)):
        view = reader.get(views, index)
        if view is not None and reader.get(view, SCALE_KEY) is None:
            kept.append(reader.written(view))
    if scale is not None:
        box = page.mediabox
        unit = _user_unit(doc, page)
        kept.append(
            f"<</Type/Viewport/BBox[{box.x0:.2f} {box.y0:.2f} {box.x1:.2f} {box.y1:.2f}]"
            f"/{SCALE_KEY} true/Measure {measure_written(scale, unit, comma)}>>"
        )
    doc.xref_set_key(page.xref, "VP", "[" + " ".join(kept) + "]" if kept else "null")


@dataclass(frozen=True)
class SetScale:
    """Give a scale to some pages and, if wanted, to the measures on them."""

    numbers: tuple[int, ...]
    scale: Scale | None  # None: the one put here is taken away
    remeasure: bool = True  # the measures already there change with it
    comma: bool = True
    # What there was, worked out by the helper (``prepared``).
    before: tuple[tuple[int, str], ...] | None = None  # page, its viewports as written
    changes: tuple[tuple[AddMeasure, AddMeasure], ...] = ()

    def pages(self) -> list[int]:
        return sorted(set(self.numbers))

    def prepared(self, doc) -> SetScale:
        if self.before is not None:
            return self
        before, changes = [], []
        for number in self.pages():
            if not 0 <= number < doc.page_count:
                continue
            before.append((number, viewports_written(doc, doc[number])))
            if self.scale is None or not self.remeasure:
                continue
            for old in page_measures(doc, number):
                new = replace(old, scale=self.scale, comma=self.comma)
                if new != old:
                    changes.append((old, new))
        return replace(self, before=tuple(before), changes=tuple(changes))

    def apply(self, doc) -> list[int]:
        order = self.prepared(doc)
        try:
            for number, _raw in order.before:
                _write_scale(doc, doc[number], self.scale, self.comma)
            for old, new in order.changes:
                old.undo(doc)
                new.apply(doc)
        except CommandError:
            raise
        except Exception as error:
            raise CommandError(f"cannot set the scale: {error}") from error
        return self.pages()

    def undo(self, doc) -> list[int]:
        for old, new in reversed(self.changes):
            new.undo(doc)
            old.apply(doc)
        for number, raw in self.before or ():
            if 0 <= number < doc.page_count:
                doc.xref_set_key(doc.page_xref(number), "VP", raw)
        return self.pages()

    def to_dict(self) -> dict:
        return {
            "what": "set_scale",
            "pages": list(self.numbers),
            "scale": self.scale.to_dict() if self.scale is not None else None,
            "remeasure": self.remeasure,
            "comma": self.comma,
            "before": [list(item) for item in self.before] if self.before is not None else None,
            "changes": [[old.to_dict(), new.to_dict()] for old, new in self.changes],
        }

    @classmethod
    def from_dict(cls, data: dict) -> SetScale:
        before = data.get("before")
        return cls(
            tuple(int(number) for number in data["pages"]),
            Scale.from_dict(data["scale"]) if data.get("scale") else None,
            data.get("remeasure", True) is True,
            data.get("comma", True) is True,
            tuple((int(number), str(raw)) for number, raw in before)
            if before is not None
            else None,
            tuple(
                (AddMeasure.from_dict(old), AddMeasure.from_dict(new))
                for old, new in data.get("changes", ())
            ),
        )


register_reader("add_measure", AddMeasure.from_dict)
register_reader("set_scale", SetScale.from_dict)


# ---- reading them back ----------------------------------------------------------------


@dataclass(frozen=True)
class Reading:
    """What an annotation measures, and how it is written."""

    kind: str
    scale: Scale
    value: float  # in the unit of the scale (squared for an area)
    title: str = ""
    size: float = 9.0
    comma: bool = True
    ours: bool = True
    around: float = 0.0  # of an area: its perimeter
    label: tuple[Point, ...] = ()  # the corners of its number, made here

    @property
    def text(self) -> str:
        return amount_text(self.kind, self.value, self.scale, self.comma)

    @property
    def around_text(self) -> str:
        return amount_text(PERIMETER, self.around, self.scale, self.comma)


_INTENTS = {
    "LineDimension": DISTANCE,
    "PolyLineDimension": PERIMETER,
    "PolygonDimension": AREA,
}


def reading_of(doc, page, annotation, points) -> Reading | None:
    """What an annotation measures, made here or by another program (Acrobat
    and others write their measures the same way), or None if it does not."""
    intent = doc.xref_get_key(annotation.xref, "IT")
    kind = _INTENTS.get(intent[1].lstrip("/")) if intent[0] == "name" else None
    if kind is None or len(points) < fewest_corners(kind):
        return None
    reader = _Reader(doc)
    node = reader.object(annotation.xref)
    own = reader.get(node, MEASURE_KEY)
    title, size, comma = "", text_size_for((page.rect.width, page.rect.height)), True
    if own is not None:
        try:
            scale = new_scale(
                reader.number(own, "Ratio") or 0.0,
                reader.text(own, "Unit"),
                reader.number(own, "Decimals"),
            )
        except ValueError:
            return None
        title = reader.text(own, "Title")
        size = reader.number(own, "Size") or size
        said_so = reader.get(own, "Comma")
        comma = said_so is None or bool(reader.mupdf.pdf_to_bool(said_so))
    else:
        scale = _scale_read(reader, reader.get(node, "Measure"), _user_unit(doc, page))
        if scale is None:
            return None
        comma = reader.text(node, "Measure", "D", 0, "RD") == ","
    around = scale.length(outline_length(points)) if kind == AREA else 0.0
    value = amount(kind, points, scale)
    corners: tuple[Point, ...] = ()
    if own is not None:
        # As it would be put again: only its look matters here.
        put = AddMeasure(
            kind, page.number, points, scale, MEASURE_COLOR, 1.0, size, "", title, comma
        )
        label = put.label((page.rect.width, page.rect.height))
        corners = tuple(label.corners()) if label is not None else ()
    return Reading(kind, scale, value, title, size, comma, own is not None, around, corners)


def totals(readings) -> dict[str, str]:
    """What the measures of each kind add up to, to read, in the unit most of
    them are said in: {DISTANCE: "24,30 m", AREA: "56,20 m²"}."""
    found = {}
    for kind in MEASURES:
        mine = [one for one in readings if one.kind == kind]
        if not mine:
            continue
        units = [one.scale.unit for one in mine]
        unit = max(units, key=units.count)
        power = 2 if kind == AREA else 1
        total = sum(
            one.value * (UNITS[one.scale.unit][0] / UNITS[unit][0]) ** power for one in mine
        )
        shown = next(one for one in mine if one.scale.unit == unit)
        decimals = max(one.scale.decimals for one in mine if one.scale.unit == unit)
        found[kind] = amount_text(kind, total, replace(shown.scale, decimals=decimals), shown.comma)
    return found


def page_measures(doc, number: int) -> list[AddMeasure]:
    """The measures made here that are on a page (the ones nobody answered)."""
    from app.core.drawing import page_drawings

    return [
        order
        for drawn in page_drawings(doc, number)
        if drawn.measure is not None and isinstance(order := drawn.order(), AddMeasure)
    ]


# ---- pages that change their size -------------------------------------------------------


def grow_page(doc, page, grown: float, scales, raw: str | None = None) -> None:
    """The drawing of a page (and what is on it) was made ``grown`` times
    bigger: its scale and its measures go on saying the same.

    ``scales`` is what ``page_scales`` said before; ``raw``, given to go back,
    how its viewports were written.
    """
    if raw is not None:
        doc.xref_set_key(page.xref, "VP", raw)
    elif scales:
        import pymupdf

        from app.core.page_marks import _to_pdf

        turn, unit = _to_pdf(doc, page), _user_unit(doc, page)
        views = []
        for one in scales:
            box = (pymupdf.Rect(one.rect) * turn).normalize()
            mine = f"/{SCALE_KEY} true" if one.ours else ""
            scale = replace(one.scale, ratio=one.scale.ratio / grown)
            views.append(
                f"<</Type/Viewport/BBox[{box.x0:.2f} {box.y0:.2f} {box.x1:.2f} {box.y1:.2f}]"
                f"{mine}/Measure {measure_written(scale, unit)}>>"
            )
        doc.xref_set_key(page.xref, "VP", "[" + " ".join(views) + "]")
    elif doc.xref_get_key(page.xref, "VP")[0] != "null":
        doc.xref_set_key(page.xref, "VP", "null")  # it said other places
    reader = _Reader(doc)
    unit = _user_unit(doc, page)
    for xref, _kind, _name in page.annot_xrefs():
        node = reader.object(xref)
        own = reader.get(node, MEASURE_KEY)
        if own is None:
            scale = _scale_read(reader, reader.get(node, "Measure"), unit)
            if scale is None:
                continue
            comma = reader.text(node, "Measure", "D", 0, "RD") == ","
        else:
            ratio, size = reader.number(own, "Ratio"), reader.number(own, "Size")
            try:
                scale = new_scale(
                    ratio or 0, reader.text(own, "Unit"), reader.number(own, "Decimals")
                )
            except ValueError:
                continue
            said_so = reader.get(own, "Comma")
            comma = said_so is None or bool(reader.mupdf.pdf_to_bool(said_so))
            doc.xref_set_key(xref, f"{MEASURE_KEY}/Ratio", _number(scale.ratio / grown))
            doc.xref_set_key(xref, f"{MEASURE_KEY}/Size", _number((size or 9.0) * grown))
        scale = replace(scale, ratio=scale.ratio / grown)
        doc.xref_set_key(xref, "Measure", measure_written(scale, unit, comma))
