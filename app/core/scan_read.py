"""Reads a scanned page as if it was written: its words, with the letter that
looks most like the one in the picture, in the place they have on it.

A scan is a picture. When its text has been recognised, the page also has the
words, invisible, more or less over their picture. Here each word is looked
for in the picture to know exactly where its ink is, how big its letters are,
whether they are bold and what colour they have, and which font of the
computer has the same widths. With all that a page of real text is made (the
``sheet``), never seen by anybody: «Editar texto» works out every change on
it, and ``app.core.scan_edit`` takes the outcome to the picture.

What the picture has besides words (the lines of a table, a stamp, a
signature) goes on the sheet too, as drawings, so that the text knows what is
around it.

Everything is measured on the straightened picture: a sheet is seldom put
straight on the scanner. ``Scan.matrix`` goes from there to the page as shown.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from operator import mul
from statistics import median

from app.core import ocr, text_edit, text_layer

Box = tuple[float, float, float, float]

RECORD_KEY = "LectorPDFScanLooks"  # how the words of an edited scan look
SCANS = "lector_scans"  # on the open document: the pages already read
KEPT_SCANS = 4
UNREAD = "scan:unread"  # its text has to be recognised first
LYING = "scan:lying"  # it is on its side or upside down
FEW_OWN = 200

INK = 0.62  # darker than this part of the paper is ink
RULE_INK = 0.74  # the thin lines of a table are paler
LONG_RULE = 26.0  # points: a straight stroke this long is a drawn line, not a letter
THICK_RULE = 3.2
SPECK = 3.0  # points: what is smaller than this is dust
BOLD_LINE, BOLD_WORD = 0.1, 0.2  # how bold it has to look (see ``_boldness``)

# The fonts documents are usually written in, the likeliest first: between two
# that fit the same, the first one.
USUAL_FAMILIES = (
    "arial", "timesnewroman", "calibri", "cambria", "couriernew", "verdana", "georgia",
    "garamond", "tahoma", "helvetica", "times", "courier", "bookantiqua", "palatinolinotype",
    "palatino", "centuryschoolbook", "bookmanoldstyle", "centurygothic", "trebuchet",
    "trebuchetms", "segoeui", "aptos", "franklingothicbook", "gillsansmt", "constantia",
    "candara", "corbel", "consolas", "liberationsans", "liberationserif", "liberationmono",
    "carlito", "caladea", "dejavusans", "dejavuserif", "dejavusansmono",
)  # fmt: skip
_MEASURE = 100.0
MODELS = 9  # words of the page a font is compared with
CANDIDATES = 12
SAME_WORDS = 0.42  # words less alike than this are not where the picture has them


@dataclass(frozen=True)
class ScanWord:
    """A word of the picture, on the straightened page, in points."""

    text: str
    x: float  # where its first letter starts
    base: float  # its baseline
    width: float
    size: float
    family: str
    bold: bool = False
    italic: bool = False
    color: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ink: Box = (0.0, 0.0, 0.0, 0.0)  # where its ink is

    @property
    def look(self) -> tuple[str, bool, bool]:
        return self.family, self.bold, self.italic


@dataclass
class Scan:
    """A scanned page, read."""

    number: int
    words: list[ScanWord]
    rules: list[Box]  # straight lines drawn on it
    blobs: list[Box]  # stamps, signatures, pictures…
    matrix: tuple  # from the straightened page to the page as it is shown
    size: tuple[float, float]  # of the straightened page
    dpi: int
    aside: list = field(default_factory=list)  # (text, box) not found in the picture
    deep: bool = False  # what the first reading missed was read too
    glyphs: list[int] = field(default_factory=list)  # word of each letter of the sheet

    def sheet(self):
        """The page of real text (a new document each time: it is changed)."""
        return _sheet(self)


# ---- fonts --------------------------------------------------------------------


class _Shape:
    """The measures of the letters of a font, for a size of 1. They are taken
    from the letters drawn: the boxes that font files give are not to be
    trusted."""

    def __init__(self, font) -> None:
        self.font = font
        self._known: dict[str, tuple[float, float, float, float, float]] = {}
        self._mass: dict[str, float] = {}

    def learn(self, text: str) -> None:
        """Measure at once the letters of ``text`` not measured yet."""
        import pymupdf

        new = sorted(set(text) - set(self._known))
        if not new:
            return
        side = int(_MEASURE * 2)
        pen, base = 0.5 * _MEASURE, 1.35 * _MEASURE
        drawn = pymupdf.open()
        page = drawn.new_page(width=side * len(new), height=side)
        writer = pymupdf.TextWriter(page.rect)
        for at, letter in enumerate(new):
            if self.font.has_glyph(ord(letter)):
                writer.append((at * side + pen, base), letter, self.font, _MEASURE)
        writer.write_text(page)
        seen = page.get_pixmap(colorspace=pymupdf.csGRAY, alpha=False)
        samples, stride = seen.samples, seen.stride
        dark = samples.translate(_table(128))
        for at, letter in enumerate(new):
            wide = self.font.glyph_advance(ord(letter))
            left, right, top, bottom, mass = side, 0, side, 0, 0
            for y in range(side):
                start = y * stride + at * side
                first = dark.find(1, start, start + side)
                if first < 0:
                    continue
                left = min(left, first - start)
                right = max(right, dark.rfind(1, start, start + side) - start + 1)
                top, bottom = min(top, y), y + 1
                mass += 255 * side - sum(samples[start : start + side])
            if right <= left:
                known = (wide, 0.0, 0.0, 0.0, 0.0)
                if not letter.isspace() and not self.font.has_glyph(ord(letter)):
                    known = (0.5, 0.05, 0.0, 0.45, 0.7)
            else:
                box = (left - pen, base - bottom, right - pen, base - top)
                known = (wide, *(value / _MEASURE for value in box))
            self._known[letter] = known
            self._mass[letter] = mass / 255 / _MEASURE**2
        drawn.close()

    def letter(self, letter: str) -> tuple[float, float, float, float, float]:
        """How far it goes, and where its ink starts and ends, across and up."""
        if letter not in self._known:
            self.learn(letter)
        return self._known[letter]

    def ink(self, text: str) -> Box:
        """The ink of a word from its pen: left, bottom, right, top (y up)."""
        pen, left, right, low, high = 0.0, None, 0.0, 9.0, -9.0
        for letter in text:
            wide, x0, y0, x1, y1 = self.letter(letter)
            if x1 > x0:
                left = pen + x0 if left is None else min(left, pen + x0)
                right = max(right, pen + x1)
                low, high = min(low, y0), max(high, y1)
            pen += wide
        if left is None:
            return 0.0, 0.0, max(pen, 0.1), 0.5
        return left, low, right, high

    def width(self, text: str) -> float:
        return sum(self.letter(letter)[0] for letter in text)

    def mass(self, text: str) -> float:
        """How much ink a word takes (in squares of its size)."""
        self.learn(text)
        return sum(self._mass[letter] for letter in text)


_shapes: dict[tuple[str, bool, bool], _Shape] = {}
_BASE = {"helvetica": "helv", "times": "tiro", "courier": "cour"}
_BASE_BOLD = {"helv": "hebo", "tiro": "tibo", "cour": "cobo"}
_BASE_ITALIC = {"helv": "heit", "tiro": "tiit", "cour": "coit"}


def _file_of(look: tuple[str, bool, bool]):
    installed = text_edit._installed_fonts()
    return installed.get(look) or installed.get(text_edit.nearest_font(*look))


def shape_of(look: tuple[str, bool, bool]) -> _Shape:
    """The letters of that family with that look, or of the one most like it."""
    import pymupdf

    if look not in _shapes:
        path = _file_of(look)
        try:
            font = pymupdf.Font(fontfile=str(path)) if path is not None else None
        except Exception:
            font = None
        _shapes[look] = _Shape(font if font is not None else pymupdf.Font(_base_name(look)))
    return _shapes[look]


def _base_name(look: tuple[str, bool, bool]) -> str:
    name = _BASE.get(look[0], "helv")
    if look[1]:
        return _BASE_BOLD[name]
    return _BASE_ITALIC[name] if look[2] else name


def _best_family(ink: _Ink, seen: list[tuple[str, tuple]]) -> tuple[str, float, float]:
    """The family whose letters look the most like the words ``seen`` (text and
    box, in dots), how many dots the ink loses in all at its edges, which are
    blurred, and how alike they are (1: the same)."""
    sample = [(text, box[2] - box[0], box[3] - box[1]) for text, box in seen]
    installed = text_edit._installed_fonts()
    families = [
        family
        for family in USUAL_FAMILIES
        if (family, False, False) in installed or family in _BASE
    ]
    letters = "".join(text for text, _wide, _high in sample)
    found = []
    for place, family in enumerate(families):
        shape = shape_of((family, False, False))
        shape.learn(letters)
        inks = [(shape.ink(text), wide, high) for text, wide, high in sample]
        across = [(box[2] - box[0], wide) for box, wide, _high in inks]
        size, lost = _line_through(across)
        if size <= 0:
            continue
        off = [abs((wide + lost) / (size * one) - 1) for one, wide in across]
        tall = median((high + lost) / (box[3] - box[1]) for box, _wide, high in inks)
        score = median(off) + sum(min(one, 0.15) for one in off) / len(off)
        score += 0.25 * abs(tall / size - 1)
        found.append((score, place, family, lost, size))
    if not found:
        return "helvetica", 0.0, 0.0
    # The widths leave a few; the drawing of the letters tells them apart.
    found.sort()
    models = seen[:MODELS]
    best = (-1e9, "helvetica", 0.0, 0.0)
    for score, place, family, lost, size in found[:CANDIDATES]:
        shape = shape_of((family, False, False))
        alike = median(_alike(ink, shape, text, box, size) for text, box in models)
        best = max(best, (alike - 0.8 * score - 0.0006 * place, family, lost, alike))
    return best[1:]


def _alike(ink: _Ink, shape: _Shape, text: str, box, size: float) -> float:
    """How much a word of the picture looks like the same one in that font:
    the correlation between both."""
    import pymupdf

    x0, y0, x1, y1 = box
    wide, tall = x1 - x0 + 4, y1 - y0 + 6
    left, low, right, _top = shape.ink(text)
    size = min(max((x1 - x0 + 1) / (right - left), 0.8 * size), 1.25 * size)  # as wide
    drawn = pymupdf.open()
    page = drawn.new_page(width=wide, height=tall)
    writer = pymupdf.TextWriter(page.rect)
    writer.append((1.5 - left * size, tall - 2.5 + low * size), text, shape.font, size)
    writer.write_text(page)
    one = page.get_pixmap(colorspace=pymupdf.csGRAY, alpha=False).samples
    drawn.close()
    best = -1.0
    for up in (-1, 0, 1, 2):
        other = b"".join(
            ink.grey[y * ink.stride + x0 - 2 : y * ink.stride + x0 - 2 + wide].ljust(wide, b"\xff")
            for y in range(max(0, y0 - 3 + up), y0 - 3 + up + tall)
        )
        if len(other) == len(one):
            best = max(best, _correlation(one, other))
    return best


def _correlation(one: bytes, other: bytes) -> float:
    count = len(one)
    mean, mean_other = sum(one) / count, sum(other) / count
    both = sum(map(mul, one, other)) / count - mean * mean_other
    spread = sum(map(mul, one, one)) / count - mean * mean
    spread *= sum(map(mul, other, other)) / count - mean_other * mean_other
    return both / math.sqrt(spread) if spread > 0 else 0.0


def _line_through(places: list[tuple[float, float]]) -> tuple[float, float]:
    """The size and the loss that explain widths: seen = size * width - lost."""
    slopes = sorted(
        (other[1] - one[1]) / (other[0] - one[0])
        for at, one in enumerate(places)
        for other in places[at + 1 :]
        if abs(other[0] - one[0]) > 0.8
    )
    plain = median(seen / wide for wide, seen in places)
    if len(slopes) < 12:
        return plain, 0.0
    size = median(slopes)
    lost = median(size * wide - seen for wide, seen in places)
    if not -2.5 <= lost <= 4.0:
        return plain, 0.0
    return size, lost


# ---- the picture ----------------------------------------------------------------


class _Ink:
    """The straightened picture, as ink (1) and paper (0)."""

    def __init__(self, picture, dpi: int) -> None:
        import pymupdf

        self.colour = picture if picture.n == 3 else None
        grey = pymupdf.Pixmap(pymupdf.csGRAY, picture) if picture.n != 1 else picture
        self.width, self.height, self.stride = grey.width, grey.height, grey.stride
        self.scale = dpi / 72
        self.grey = grey.samples
        shades = Counter(self.grey[:: max(1, len(self.grey) // 200000)])
        light = {shade: count for shade, count in shades.items() if shade >= 110}
        self.paper = max(light, key=light.__getitem__) if light else 255
        self.ink = bytearray(self.grey.translate(_table(INK * self.paper)))
        self.lines = self.grey.translate(_table(RULE_INK * self.paper))

    # -- the lines drawn on it

    def rules(self) -> list[Box]:
        """The straight lines, across and upright, taken out of the ink."""
        long = int(LONG_RULE * self.scale)
        thick = max(2, int(THICK_RULE * self.scale))
        reach = max(1, round(self.scale / 2))
        across = self._strokes(self.lines, self.width, self.height, self.stride, 1, long, reach)
        upright = self._strokes(self.lines, self.height, self.width, 1, self.stride, long, reach)
        found = []
        for a0, b0, a1, b1 in across:
            if b1 - b0 <= thick:
                found.append((a0, b0, a1, b1))
        for a0, b0, a1, b1 in upright:
            if b1 - b0 <= thick:
                found.append((b0, a0, b1, a1))
        for x0, y0, x1, y1 in found:
            self.clear(x0 - 1, y0 - 1, x1 + 1, y1 + 1, reach)
        whole = [  # (the edge of a slanted line can be seen as short lines)
            one
            for one in found
            if not any(
                one != two
                and two[0] - 2 <= one[0]
                and two[1] - 2 <= one[1]
                and one[2] <= two[2] + 2
                and one[3] <= two[3] + 2
                and (one[2] - one[0] > one[3] - one[1]) == (two[2] - two[0] > two[3] - two[1])
                and max(one[2] - one[0], one[3] - one[1]) < max(two[2] - two[0], two[3] - two[1])
                for two in found
            )
        ]
        return [tuple(value / self.scale for value in box) for box in whole]

    @staticmethod
    def _strokes(data, length, count, stride, step, long, reach):
        """Long runs of ink along each row (or column), those of rows next to
        each other joined: (start, first row, end, last row + 1)."""
        pattern = re.compile(b"\x01{%d,}" % max(8, long // 3))
        done, live = [], []
        for row in range(count):
            start = row * stride
            line = data[start : start + length * step : step]
            runs = []
            if b"\x01" * (long // 3) in line:
                for match in pattern.finditer(line):
                    if runs and match.start() - runs[-1][1] <= 3 * reach:
                        runs[-1][1] = match.end()
                    else:
                        runs.append([match.start(), match.end()])
            still = []
            for one in live:
                if row - one[3] > reach:
                    done.append(one)
                else:
                    still.append(one)
            live = still
            for first, last in runs:
                for one in live:
                    if first <= one[2] + 3 * reach and last >= one[0] - 3 * reach:
                        one[0], one[2] = min(one[0], first), max(one[2], last)
                        one[3] = row + 1
                        break
                else:
                    live.append([first, row, last, row + 1])
        done += live
        return [tuple(one) for one in done if one[2] - one[0] >= long]

    def clear(self, x0, y0, x1, y1, more: int = 0) -> None:
        x0, x1 = max(0, int(x0) - more), min(self.width, math.ceil(x1) + more)
        blank = bytes(max(0, x1 - x0))
        for y in range(max(0, int(y0) - more), min(self.height, math.ceil(y1) + more)):
            self.ink[y * self.stride + x0 : y * self.stride + x0 + len(blank)] = blank

    # -- the words

    def of_word(self, box: Box) -> tuple[int, int, int, int] | None:
        """Where the ink of a word is, looked for around its box (in points)."""
        k = self.scale
        tall = (box[3] - box[1]) * k
        x0 = max(0, int(box[0] * k - 0.06 * tall))
        x1 = min(self.width, math.ceil(box[2] * k + 0.06 * tall))
        y0 = max(0, int(box[1] * k - 0.2 * tall))
        y1 = min(self.height, math.ceil(box[3] * k + 0.2 * tall))
        if x1 - x0 < 2 or y1 - y0 < 2:
            return None
        ink = self.ink
        rows = [ink.count(1, y * self.stride + x0, y * self.stride + x1) for y in range(y0, y1)]
        # Bands of rows with ink, one over another; the specks of the paper out.
        bands: list[list[int]] = []
        for at, some in enumerate(rows):
            if some and bands and bands[-1][1] == at:
                bands[-1][1] = at + 1
                bands[-1][2] += some
            elif some:
                bands.append([at, at + 1, some])
        speck = max(2, 0.003 * tall * tall)
        # (What only shows beyond its box is the line above or the one below.)
        over, under = box[1] * k - 0.06 * tall - y0, box[3] * k + 0.06 * tall - y0
        bands = [band for band in bands if band[2] >= speck and band[1] > over and band[0] < under]
        if not bands:
            return None
        middle = int((box[1] + box[3]) / 2 * k) - y0
        # From the middle out: past a wide gap it is another line.
        start = min(
            range(len(bands)),
            key=lambda at: max(bands[at][0] - middle, middle - bands[at][1], 0),
        )
        gap = max(2, int(0.2 * tall))
        low = high = start
        while high + 1 < len(bands) and bands[high + 1][0] - bands[high][1] <= gap:
            high += 1
        while low and bands[low][0] - bands[low - 1][1] <= gap:
            low -= 1
        top, bottom = y0 + bands[low][0], y0 + bands[high][1]
        wide = x1 - x0
        inside = b"".join(
            ink[y * self.stride + x0 : y * self.stride + x1] for y in range(top, bottom)
        )
        across: list[list[int]] = []
        for at in range(wide):
            some = inside[at::wide].count(1)
            if some and across and across[-1][1] == at:
                across[-1][1] = at + 1
                across[-1][2] += some
            elif some:
                across.append([at, at + 1, some])
        across = [band for band in across if band[2] >= speck] or across
        left, right = x0 + across[0][0], x0 + across[-1][1]
        return left, top, right, bottom

    def within(self, box, top: float, bottom: float, more: float):
        """The ink of a word between the heights its letters have: without a
        bit of the lines above and below, with what was left out."""
        high, low = max(0, int(top - more)), min(self.height, math.ceil(bottom + more))
        if box[1] >= high and box[3] <= low and box[1] <= top + more and box[3] >= bottom - more:
            return box
        rows = [
            y
            for y in range(high, low)
            if self.ink.find(1, y * self.stride + box[0], y * self.stride + box[2]) >= 0
        ]
        return (box[0], rows[0], box[2], rows[-1] + 1) if rows else box

    def mass(self, box) -> int:
        x0, y0, x1, y1 = box
        return sum(
            self.ink.count(1, y * self.stride + x0, y * self.stride + x1) for y in range(y0, y1)
        )

    def colour_of(self, box) -> tuple[int, int, int]:
        """The colour of the ink there: of its darkest dots."""
        x0, y0, x1, y1 = box
        step = max(1, (y1 - y0) // 24)
        dots = [
            (self.grey[y * self.stride + x], x, y)
            for y in range(y0, y1, step)
            for x in range(x0, x1, max(1, (x1 - x0) // 80))
            if self.ink[y * self.stride + x]
        ]
        if not dots:
            return 0, 0, 0
        dots.sort()
        dots = dots[: max(3, len(dots) // 10)]
        if self.colour is None:
            shade = int(median(dot[0] for dot in dots))
            return shade, shade, shade
        samples, stride = self.colour.samples_mv, self.colour.stride
        return tuple(
            int(median(samples[y * stride + 3 * x + part] for _shade, x, y in dots))
            for part in range(3)
        )

    # -- the rest

    def blobs(self) -> list[Box]:
        """What is left when the words and the lines are out, put together."""
        cell = max(2, int(self.scale * 1.5))
        wide, tall = self.width // cell + 1, self.height // cell + 1
        marks: dict[int, set[int]] = {}
        for y in range(self.height):
            start = y * self.stride
            row = bytes(self.ink[start : start + self.width])
            at = row.find(1)
            if at < 0:
                continue
            into = marks.setdefault(y // cell, set())
            while at >= 0:
                into.add(at // cell)
                at = row.find(1, (at // cell + 1) * cell)
        cells = {(x, y) for y, row in marks.items() for x in row}
        found = []
        inked = 1.5 * self.scale**2  # a few specks together are nothing
        while cells:
            first = cells.pop()
            group, edge = [first], [first]
            while edge:
                x, y = edge.pop()
                for near in (
                    (x + dx, y + dy) for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2)
                ):
                    if near in cells:
                        cells.discard(near)
                        group.append(near)
                        edge.append(near)
            x0, x1 = min(x for x, _ in group), max(x for x, _ in group) + 1
            y0, y1 = min(y for _, y in group), max(y for _, y in group) + 1
            box = (x0 * cell, y0 * cell, min(x1, wide) * cell, min(y1, tall) * cell)
            box = tuple(value / self.scale for value in box)
            big = max(box[2] - box[0], box[3] - box[1]) >= SPECK and len(group) >= 3
            if big and self.mass([round(value * self.scale) for value in box]) >= inked:
                found.append(box)
        return found


def _table(cut: float) -> bytes:
    return bytes(1 if shade < cut else 0 for shade in range(256))


# ---- reading --------------------------------------------------------------------


def _layer_words(page) -> tuple[list[tuple[str, Box]], bool]:
    """The recognised words of a page and where they are on it as it is
    shown, and whether they are upright there."""
    import pymupdf

    spans, glyphs = text_edit._read_trace(page)
    turn = page.rotation_matrix
    words: list[list] = []
    last = None
    directions: Counter = Counter()
    for glyph in glyphs:
        span = spans[glyph.span]
        if span.kind != text_layer.INVISIBLE or not glyph.letter:
            last = None
            continue
        if glyph.space:
            last = None
            continue
        if last is not None:
            gone = math.hypot(glyph.x - last.x, glyph.y - last.y)
            across = abs(glyph.x - last.x) >= abs(glyph.y - last.y)
            box = last.box
            wide = box[2] - box[0] if across else box[3] - box[1]
            if gone > wide + 0.35 * max(span.height, 1.0):
                last = None
        if last is None:
            words.append([glyph.letter, pymupdf.Rect(glyph.box), glyph, glyph])
        else:
            words[-1][0] += glyph.letter
            words[-1][1] |= pymupdf.Rect(glyph.box)
            words[-1][3] = glyph
        last = glyph
    found = []
    for text, box, first, final in words:
        box = (box * turn).normalize()
        found.append((text, tuple(box)))
        if len(text) > 2:
            start = pymupdf.Point(first.x, first.y) * turn
            end = pymupdf.Point(final.x, final.y) * turn
            across = abs(end.x - start.x) > abs(end.y - start.y)
            directions[across and end.x > start.x] += 1
    return found, directions[True] >= directions[False]


def _own_letters(page) -> int:
    """How many letters of its own (not recognised ones) a page has."""
    return sum(
        len(span.get("chars") or ())
        for span in text_edit._own_trace(page)
        if span.get("type") != text_layer.INVISIBLE
    )


def is_scan(page) -> bool:
    """A picture of a page: with no letters of its own, or just a few put
    later (the number of the page, a watermark)."""
    return ocr._is_picture(page) and _own_letters(page) <= FEW_OWN


def _fingerprint(doc, page) -> str:
    """What the picture and its words are: it stays the same when a note is
    put on the page, or when a change is undone."""
    digest = hashlib.sha256(page.read_contents())
    for item in page.get_images(full=True):
        digest.update(repr((item[2:7], doc.xref_get_key(item[0], "Length"))).encode())
    digest.update(repr((page.rotation, tuple(page.cropbox), tuple(page.mediabox))).encode())
    digest.update(doc.xref_get_key(page.xref, text_layer.ID_KEY)[1].encode())
    return digest.hexdigest()


def read_scan(doc, number: int, recognise: bool | None = None) -> Scan | str:
    """The scanned page ``number``, or why its text cannot be edited: SCANNED
    (it could not be read), LYING (it is on its side) or UNREAD (nobody has
    recognised its text yet). ``recognise``: read all the text there is in the
    picture, which takes some seconds; False: never; None: only if needed."""
    kept = getattr(doc, SCANS, None)
    if kept is None:
        kept = {}
        setattr(doc, SCANS, kept)
    key = (number, _fingerprint(doc, doc[number]))
    if key in kept:
        scan = kept.pop(key)  # the last one used is the last one dropped
        enough = scan != UNREAD if recognise is None else not recognise
        if enough or (scan.deep if isinstance(scan, Scan) else scan != UNREAD):
            kept[key] = scan
            return scan
    scan = _read(doc, number, recognise)
    kept[key] = scan
    while len(kept) > KEPT_SCANS:
        kept.pop(next(iter(kept)))
    return scan


def _read(doc, number: int, recognise: bool | None) -> Scan | str:
    import pymupdf

    page = doc[number]
    dpi = ocr.best_dpi(page)
    space = pymupdf.csRGB if _coloured(page) else pymupdf.csGRAY
    if _own_letters(page):  # they are not in the picture
        from app.core.pptx_export import _bare

        with _bare(doc, number) as alone:
            shown = alone[0].get_pixmap(dpi=dpi, colorspace=space, alpha=False)
    else:
        shown = page.get_pixmap(dpi=dpi, colorspace=space, alpha=False, annots=False)
    grey = pymupdf.Pixmap(pymupdf.csGRAY, shown) if shown.n == 3 else shown
    record = _recorded(doc, page)
    if record is not None:
        ink, matrix = _straight(shown, dpi, record["slant"])
        rules = ink.rules()
        words = [ScanWord(*one) for one in record["words"]]
        words = [replace(word, color=tuple(word.color), ink=tuple(word.ink)) for word in words]
        for word in words:
            ink.clear(*(value * ink.scale for value in word.ink), 2)
        scan = _scan_of(number, words, rules, ink, matrix, dpi, True)
        scan.aside = [(text, tuple(box)) for text, box in record["aside"]]
        return scan
    found, upright = _layer_words(page)
    if found and not upright:
        return LYING
    if found:
        slant, across = ocr.measure_slant(grey)
        ink, matrix = _straight(shown, dpi, 0.0 if across else slant)
        rules = ink.rules()
        placed = _placed(found, ~pymupdf.Matrix(*matrix))
        words, alike, aside = _measured(ink, placed)
        if alike >= SAME_WORDS:
            if recognise:
                scan = _deep(number, shown, slant if not across else 0.0, dpi, placed, words)
            else:
                scan = _scan_of(number, words, rules, ink, matrix, dpi)
            scan.aside = aside  # what was recognised is not lost
            return scan
    # Not recognised yet, or its words are not where the picture has them.
    if recognise is False:
        return UNREAD
    try:
        read = ocr.read_picture(grey, dpi, number)
    except ocr.OcrError:
        return text_edit.SCANNED
    if not read.words:
        return text_edit.SCANNED
    if abs(read.turned) > 45:
        return LYING
    placed = [(word.text, word.rect) for word in read.words]
    ink, _matrix = _straight(shown, dpi, read.turned)
    ink.rules()
    words, *_rest = _measured(ink, placed)
    if not words:
        return text_edit.SCANNED
    return _deep(number, shown, read.turned, dpi, placed, words, read.language)


def _deep(number, shown, slant, dpi, placed, words, language: str = "") -> Scan:
    """Read again what is left of the picture without the words found and
    without its lines: the text in the cells of a table is often missed."""
    import pymupdf

    ink, matrix = _straight(shown, dpi, slant)
    rules = ink.rules()
    for word in words:
        ink.clear(*(value * ink.scale for value in word.ink), 2)
    tall = median(word.size for word in words)
    left = [
        box
        for box in ink.blobs()
        if 0.35 * tall < box[3] - box[1] < 4 * tall and box[2] - box[0] > 0.4 * tall
    ]
    more = []
    if left:
        # Only that, black on white, in a picture as big as the page.
        table = bytes(0 if value else 255 for value in range(256))
        paper = bytearray(b"\xff" * len(ink.ink))
        for box in left:
            x0, y0, x1, y1 = (round(value * ink.scale) for value in box)
            x0, y0 = max(0, x0 - 2), max(0, y0 - 2)
            x1, y1 = min(ink.width, x1 + 2), min(ink.height, y1 + 2)
            for y in range(y0, y1):
                start = y * ink.stride
                paper[start + x0 : start + x1] = ink.ink[start + x0 : start + x1].translate(table)
        grey = pymupdf.Pixmap(pymupdf.csGRAY, ink.width, ink.height, bytes(paper), False)
        picture = pymupdf.Pixmap(pymupdf.csRGB, grey)
        picture.set_dpi(dpi, dpi)
        try:
            found, _text = ocr._read_picture(picture, language or ocr.LANGUAGE)
        except Exception:
            found = []
        more = [
            (word.text, word.rect)
            for word in found
            if any(letter.isalnum() for letter in word.text)
            and 0.4 * tall < word.rect[3] - word.rect[1] < 4 * tall
            and (word.rect[2] - word.rect[0]) > 0.25 * tall * len(word.text)
        ]
    ink, matrix = _straight(shown, dpi, slant)
    ink.rules()
    words, *_rest = _measured(ink, placed + more)
    return _scan_of(number, words, rules, ink, matrix, dpi, True)


def _straight(shown, dpi: int, slant: float) -> tuple[_Ink, tuple]:
    import pymupdf

    picture, matrix = ocr._turned(shown, dpi, slant)
    if shown.n == 1:
        picture = pymupdf.Pixmap(pymupdf.csGRAY, picture)
    return _Ink(picture, dpi), tuple(matrix)


def _scan_of(number, words, rules, ink: _Ink, matrix, dpi: int, deep: bool = False) -> Scan:
    size = (ink.width / ink.scale, ink.height / ink.scale)
    return Scan(number, words, rules, ink.blobs(), matrix, size, dpi, deep=deep)


def _coloured(page) -> bool:
    return any((info.get("colorspace") or 1) > 1 for info in page.get_image_info())


def _placed(found, back) -> list[tuple[str, Box]]:
    """The boxes of the words, on the straightened page."""
    import pymupdf

    placed = []
    for text, box in found:
        middle = pymupdf.Point((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) * back
        wide, tall = (box[2] - box[0]) / 2, (box[3] - box[1]) / 2
        placed.append((text, (middle.x - wide, middle.y - tall, middle.x + wide, middle.y + tall)))
    return placed


def _measured(ink: _Ink, found: list[tuple[str, Box]]) -> tuple[list[ScanWord], float, list]:
    """Each word as it is in the picture, how well they agree with it, and
    the ones that are not there (a stroke of a signature read as letters)."""
    k = ink.scale
    seen, whose, aside = [], [], []
    for one in found:
        place = ink.of_word(one[1])
        if place is not None and place[2] - place[0] >= 1:
            seen.append((one[0], place))
            whose.append(one)
        else:
            aside.append(one)
    if not seen:
        return [], 0.0, aside
    sample = [(text, box) for text, box in seen if len(text) >= 4 and text.isalpha()]
    if len(sample) < 3:
        sample = list(seen)
    sample.sort(key=lambda one: -len(one[0]))
    sample = sample[:: max(1, len(sample) // 60)][:60]
    family, lost, alike = _best_family(ink, sample)
    plain = shape_of((family, False, False))
    heavy = shape_of((family, True, False))
    for shape in (plain, heavy):
        shape.learn("".join(text for text, _box in seen))
    seen, whose = _unjoined(ink, plain, lost, seen, whose)
    # The size and the baseline that the ink of each word says.
    first = []
    for text, box in seen:
        left, low, right, top = plain.ink(text)
        size = (box[3] - box[1] + lost) / max(top - low, 0.05)
        sure = len(text) >= 2 and any(letter.isalnum() for letter in text) and top - low > 0.35
        if len(text) >= 4:
            wide = (box[2] - box[0] + lost) / (right - left)
            if abs(wide / size - 1) > 0.18:  # something of the next line, or a bit missing
                size, sure = wide, False
        first.append([text, box, size, box[3] + lost / 2 + low * size, sure])
    rows = _rows(first)
    heavier = _boldness(ink, first, plain, heavy)
    words = []
    sizes = {}
    for at, row in enumerate(rows):
        bolds = _runs_of_bold([first[one][0] for one in row], [heavier[one] for one in row])
        bold = sum(bolds) * 2 > len(bolds)
        shape = heavy if bold else plain
        across = []
        for one in row:
            text, box = first[one][:2]
            left, _low, right, _top = shape.ink(text)
            if len(text) >= 3 and right > left:
                across.append((box[2] - box[0] + lost) / (right - left))
        tall = [first[one][2] for one in row if first[one][4]] or [first[one][2] for one in row]
        size = median(tall)
        # The widths say it better: a dot more or less is much in the height.
        wrong = abs(median(across) / size - 1) if across else 1.0
        long = any(len(first[one][0]) >= 5 for one in row)
        if wrong < (0.35 if long or len(across) >= 2 else 0.2):
            size = median(across)
        sizes[at] = size
    _settle(sizes, rows)
    colours = _colours(ink, first)
    levels = {}
    for at, row in enumerate(rows):
        bases = [
            first[one][1][3] + lost / 2 + plain.ink(first[one][0])[1] * sizes[at]
            for one in row
            if first[one][4]
        ]
        levels[at] = median(bases or [first[one][3] for one in row])
    _level(levels, sizes, rows, first)
    for at, row in enumerate(rows):
        size, base = sizes[at], levels[at]
        bolds = _runs_of_bold([first[one][0] for one in row], [heavier[one] for one in row])
        for one, bold in zip(row, bolds, strict=True):
            text, box = first[one][:2]
            shape = heavy if bold else plain
            left, low, right, top = shape.ink(text)
            box = ink.within(box, base - top * size, base - low * size, 0.12 * size)
            pen = box[0] - lost / 2 - left * size
            tail = shape.width(text) - right
            words.append(
                ScanWord(
                    text,
                    pen / k,
                    base / k,
                    (box[2] + lost / 2 + tail * size - pen) / k,
                    size / k,
                    family,
                    bold,
                    False,
                    colours[one],
                    tuple(value / k for value in box),
                )
            )
    kept = []
    usual = median(word.size for word in words)
    at = 0
    for row in rows:
        for one in row:
            word, at = words[at], at + 1
            text, box = seen[one]
            likely = any(letter.isalnum() for letter in text) or len(row) > 1 or word.size > 5
            if likely and (len(row) == 1 or abs(word.size / usual - 1) > 0.3):
                shape = shape_of(word.look)
                enough = 0.55 if len(text) < 3 else 0.25
                likely = _alike(ink, shape, text, box, word.size * k) > enough
            if likely:
                kept.append(word)
                ink.clear(*box, 2)
            else:
                aside.append(whose[one])
    return _edges(kept), alike, aside


def _unjoined(ink: _Ink, shape: _Shape, lost: float, seen, whose) -> tuple[list, list]:
    """Two words read as one ("derechoa"), each one apart, when the picture
    has between two of its letters the room of a space."""
    apart_seen, apart_whose = [], []
    for (text, box), one in zip(seen, whose, strict=True):
        cuts = _spaces_in(ink, shape, lost, text, box) if len(text) >= 3 else []
        if not cuts:
            apart_seen.append((text, box))
            apart_whose.append(one)
            continue
        start, left = 0, box[0]
        for at, before, after in [*cuts, (len(text), box[2], 0)]:
            whole = one[1]
            piece = ink.of_word((left / ink.scale, whole[1], before / ink.scale, whole[3]))
            if piece is not None:
                apart_seen.append((text[start:at], piece))
                place = (left / ink.scale, whole[1], before / ink.scale, whole[3])
                apart_whose.append((text[start:at], place))
            start, left = at, after
    return apart_seen, apart_whose


def _spaces_in(ink: _Ink, shape: _Shape, lost: float, text: str, box) -> list[tuple]:
    """After which letters of a word there is a space, and where it is."""
    x0, y0, x1, y1 = box
    left, low, right, top = shape.ink(text)
    if top - low < 0.35 or right <= left:
        return []
    size = (y1 - y0 + lost) / (top - low)
    wide = x1 - x0
    inside = b"".join(ink.ink[y * ink.stride + x0 : y * ink.stride + x1] for y in range(y0, y1))
    gaps, start = [], None
    for at in range(wide):
        blank = inside[at::wide].count(1) == 0
        if blank and start is None:
            start = at
        elif not blank and start is not None:
            if at - start > 0.17 * size:
                gaps.append((start, at))
            start = None
    if not gaps or len(gaps) > 3:
        return []
    # Where each letter would end and the next one start, as wide as the ink.
    pen, edges = 0.0, []
    for letter, after in zip(text, text[1:], strict=False):
        known, following = shape.letter(letter), shape.letter(after)
        wide_now = known[0]
        edges.append((pen + known[3], pen + wide_now + following[1]))
        pen += wide_now
    found = []
    room = sum(end - begin for begin, end in gaps)
    natural = (right - left) * size
    scale = size if natural + 0.1 * size < wide + lost else (wide - room + lost) / (right - left)
    gone = 0.0  # the spaces before
    for begin, end in gaps:
        said = [
            (abs((first + second) / 2 * scale - left * scale + gone - begin), at)
            for at, (first, second) in enumerate(edges)
        ]
        off, at = min(said)
        first, second = edges[at]
        more = (end - begin) - max(second - first, 0.0) * scale - lost
        if more < 0.14 * size or off > 0.35 * size:
            return []
        found.append((at + 1, x0 + begin, x0 + end))
        gone += more
    return found if len({at for at, _begin, _end in found}) == len(found) else []


def _rows(first: list[list]) -> list[list[int]]:
    """The words of each line, in the order they were read."""
    rows: list[list[int]] = []
    for at, (_text, box, size, base, _sure) in enumerate(first):
        if rows:
            other = first[rows[-1][-1]]
            sure = [first[one] for one in rows[-1] if first[one][4]]
            usual = median(one[2] for one in sure) if sure else other[2]
            tall = max(size, usual) if _sure and sure else usual
            level = median(one[3] for one in sure) if sure else other[3]
            here = base if _sure else (box[1] + box[3]) / 2
            apart = 0.4 * tall if _sure else 1.0 * tall
            if (
                abs(here - level) < apart
                and -0.5 * tall < box[0] - other[1][2] < 2.5 * tall
                and (not (_sure and sure) or 0.7 < size / usual < 1.45)
            ):
                rows[-1].append(at)
                continue
        rows.append([at])
    return rows


def _boldness(ink: _Ink, first: list[list], plain: _Shape, heavy: _Shape) -> list[float]:
    """How bold each word looks (0: as the usual ones of the page), by its ink
    and by whether its letters are more like the bold ones of the font."""
    raw = []
    for text, box, size, _base, _sure in first:
        should = plain.mass(text) * size * size
        raw.append(ink.mass(box) / should if should > 0 else 1.0)
    usual = [one for one, word in zip(raw, first, strict=True) if len(word[0]) >= 3]
    # A page mostly in bold is taken for a page of plain, heavy letters.
    level = median(usual or raw) or 1.0
    spans = [(plain.ink(text), box) for text, box, *_rest in first if len(text) >= 5]
    spans = [(box[2] - box[0]) / (edge[2] - edge[0]) for edge, box in spans]
    whole = median(spans) if spans else 1.0  # the size of most of the page
    found = []
    for one, (text, box, size, _base, _sure) in zip(raw, first, strict=True):
        more = min(one / level, 1.6) - 1
        score = 0.4 * more
        if heavy is not plain and more > 0.05 and len(text) >= 3:
            score += _alike(ink, heavy, text, box, size) - _alike(ink, plain, text, box, size)
            if len(text) >= 5:  # the bold letters are wider: which ones fit?
                off, off_heavy = (
                    abs((box[2] - box[0]) / (edge[2] - edge[0]) / whole - 1)
                    for edge in (plain.ink(text), heavy.ink(text))
                )
                if off < 0.035 and off_heavy > 0.05:
                    score -= 0.15
                elif off_heavy < 0.035 and off > 0.05:
                    score += 0.1
        found.append(score)
    return found


def _runs_of_bold(texts: list[str], scores: list[float]) -> list[bool]:
    """Whether each word of a line is bold. A line in bold is easier to tell
    than a word alone; a short word is as those beside it."""
    long = [sum(letter.isalnum() for letter in text) >= 3 for text in texts]
    told = [score for score, enough in zip(scores, long, strict=True) if enough] or scores
    if median(told) > BOLD_LINE and min(told) > -0.02:
        return [True] * len(texts)
    known = [score > BOLD_WORD if sure else None for score, sure in zip(scores, long, strict=True)]
    out = []
    for at, one in enumerate(known):
        if one is None:
            before = next((other for other in reversed(known[:at]) if other is not None), False)
            after = next((other for other in known[at + 1 :] if other is not None), before)
            one = before and after
        out.append(one)
    return out


def _settle(sizes: dict[int, float], rows: list[list[int]]) -> None:
    """Lines of about the same size have the same one: that of the longest
    ones, which is the surest."""
    left = sorted(sizes, key=lambda one: -len(rows[one]))
    while left:
        near = [one for one in left if abs(sizes[one] / sizes[left[0]] - 1) < 0.045]
        same = median(sorted(sizes[one] for one in near for _word in rows[one]))
        group = [one for one in left if abs(sizes[one] / same - 1) < 0.045 + 0.05 / len(rows[one])]
        for one in group or near:
            sizes[one] = same
        left = [one for one in left if one not in (group or near)]


def _level(levels, sizes, rows, first) -> None:
    """The bits of a line that were read apart go at the same height."""
    order = sorted(levels, key=lambda one: first[rows[one][0]][1][0])
    lines: list[list[int]] = []
    for at in order:
        x0 = first[rows[at][0]][1][0]
        best = None
        for line in lines:
            last = line[-1]
            size = max(sizes[last], min(sizes[at], 1.5 * sizes[last]))
            away = x0 - first[rows[last][-1]][1][2]
            apart = abs(levels[last] - levels[at])
            if -0.3 * size < away < 2.5 * size and apart < 0.3 * size:
                best = min(best or (1e9, []), (apart, line), key=lambda one: one[0])
        if best is None:
            lines.append([at])
        else:
            best[1].append(at)
    for line in lines:
        surest = max(line, key=lambda one: len(rows[one]))
        for at in line:
            levels[at] = levels[surest]
            unsure = all(len(first[one][0]) < 3 for one in rows[at])
            far = abs(sizes[at] / sizes[surest] - 1)
            if far < (0.7 if unsure else 0.25) and len(rows[at]) <= 2:
                sizes[at] = sizes[surest]


def _colours(ink: _Ink, first: list[list]) -> list[tuple[float, float, float]]:
    """The colour of each word; those of about the same one have the same."""
    raw = [ink.colour_of(word[1]) for word in first]
    greys = [one for one in raw if max(one) - min(one) < 48]
    shade = int(median(sum(one) / 3 for one in greys)) if greys else 0
    groups: list[list] = []
    found: list = []
    for one in raw:
        if max(one) - min(one) < 48 and abs(sum(one) / 3 - shade) < 60:
            found.append(None)
            continue
        for group in groups:
            if max(abs(a - b) for a, b in zip(group[0], one, strict=True)) < 56:
                group.append(one)
                found.append(group)
                break
        else:
            groups.append([one])
            found.append(groups[-1])
    out = []
    for group in found:
        colour = (
            (shade,) * 3
            if group is None
            else tuple(median(one[part] for one in group) for part in range(3))
        )
        out.append(tuple(round(value / 255, 3) for value in colour))
    return out


def _edges(words: list[ScanWord]) -> list[ScanWord]:
    """Lines that start (or end) at the same place start at exactly the same."""
    # (Two words in the middle of their lines are one over another by chance.)
    lines: dict[float, list[tuple[float, float, int]]] = {}
    for at, word in enumerate(words):
        lines.setdefault(round(word.base, 1), []).append((word.x, word.x + word.width, at))
    first, last = set(), set()
    for row in lines.values():
        row.sort()
        first.add(row[0][2])
        last.add(row[-1][2])
        for one, other in zip(row, row[1:], strict=False):
            if other[0] - one[1] > 1.2 * words[one[2]].size:
                last.add(one[2])
                first.add(other[2])
    for start in (True, False):
        places = sorted(
            (word.x if start else word.x + word.width, at)
            for at, word in enumerate(words)
            if at in (first if start else last)
        )
        group: list[tuple[float, int]] = []
        for place in [*places, (1e9, -1)]:
            reach = 0.14 * words[group[0][1]].size if group else 0.0
            if group and place[0] - group[0][0] > reach:
                if len({round(words[at].base) for _x, at in group}) > 2:
                    same = median(x for x, _at in group)
                    for _x, at in group:
                        word = words[at]
                        if start:
                            end = word.x + word.width
                            words[at] = replace(word, x=same, width=end - same)
                        else:
                            words[at] = replace(word, width=same - word.x)
                group = []
            group.append(place)
    return words


# ---- the sheet -------------------------------------------------------------------


def _usual_room(words: list[ScanWord]) -> dict[tuple, float]:
    """How far apart the letters of each font are, for a size of 1."""
    said: dict[tuple, list[float]] = {}
    for word in words:
        if len(word.text) >= 5:
            more = word.width / word.size - shape_of(word.look).width(word.text)
            said.setdefault(word.look, []).append(more / (len(word.text) - 1))
    return {look: median(some) for look, some in said.items() if len(some) >= 3}


def _sheet(scan: Scan):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=scan.size[0], height=scan.size[1])
    height = scan.size[1]
    names: dict[tuple, tuple[str, _Shape]] = {}
    content = []
    for x0, y0, x1, y1 in scan.rules:
        content.append(f"0 g {x0:.2f} {height - y1:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re f")
    scan.glyphs = []
    usual = _usual_room(scan.words)
    for at, word in enumerate(scan.words):
        if word.look not in names:
            shape = shape_of(word.look)
            name = f"F{len(names)}"
            path = _file_of(word.look)
            if path is not None:
                page.insert_font(fontname=name, fontfile=str(path))
            else:
                page.insert_font(fontname=name, fontbuffer=shape.font.buffer)
            names[word.look] = (name, shape)
        name, shape = names[word.look]
        letters = [one for one in word.text if shape.font.has_glyph(ord(one))]
        if not letters:
            continue
        codes = "".join(f"{shape.font.has_glyph(ord(one)):04x}" for one in letters)
        natural = shape.width("".join(letters)) * word.size
        apart = (word.width - natural) / max(1, len(letters) - 1)
        squeezed = 100.0
        # The new letters go like the ones beside: a dot more or less in a
        # short word is not how the letters of the page are.
        same = usual.get(word.look, 0.0) * word.size
        enough = 0.08 if len(letters) > 2 else 0.25
        if abs(apart - same) * max(1, len(letters) - 1) < enough * word.size:
            apart = same
        if abs(apart) > 0.1 * word.size and natural > 0:
            # Read wrong, or in another font: as wide as it is all the same.
            squeezed = min(max(100 * word.width / natural, 40.0), 250.0)
            apart = 0.0
        red, green, blue = word.color
        content.append(
            f"BT {red:.3f} {green:.3f} {blue:.3f} rg /{name} {word.size:.3f} Tf {apart:.4f} Tc "
            f"{squeezed:.2f} Tz "
            f"1 0 0 1 {word.x:.3f} {height - word.base:.3f} Tm <{codes}> Tj ET"
        )
        scan.glyphs += [at] * len(letters)
    if scan.blobs:
        dot = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 1, 1))
        dot.clear_with(255)
        page.insert_image(page.rect, pixmap=dot)
        name = page.get_images()[0][7]
        for x0, y0, x1, y1 in scan.blobs:
            content.append(
                f"q {x1 - x0:.2f} 0 0 {y1 - y0:.2f} {x0:.2f} {height - y1:.2f} cm /{name} Do Q"
            )
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, "\n".join(content).encode("latin-1"))
    doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")
    return doc


# ---- what is kept with the page ----------------------------------------------------


def _recorded(doc, page) -> dict | None:
    """How the words of a page edited here look, if they are still the same."""
    kind, value = doc.xref_get_key(page.xref, RECORD_KEY)
    if kind != "string":
        return None
    try:
        record = json.loads(value)
        same = doc.xref_get_key(page.xref, text_layer.ID_KEY)[1] == f"/{record['layer']}"
        return record if same and record["words"] else None
    except (ValueError, KeyError, TypeError):
        return None


def record(doc, page_xref: int, slant: float, words: list[ScanWord], aside, layer: str) -> None:
    import pymupdf

    kept = {
        "layer": layer,
        "slant": slant,
        "aside": aside,
        "words": [
            [
                word.text,
                round(word.x, 3),
                round(word.base, 3),
                round(word.width, 3),
                round(word.size, 3),
                word.family,
                word.bold,
                word.italic,
                word.color,
                [round(value, 2) for value in word.ink],
            ]
            for word in words
        ],
    }
    written = pymupdf.get_pdf_str(json.dumps(kept, separators=(",", ":")))
    doc.xref_set_key(page_xref, RECORD_KEY, written)
