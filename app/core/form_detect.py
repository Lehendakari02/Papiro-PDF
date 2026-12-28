"""Finding the gaps of a form that has no fields (task R.9), as Acrobat's
«Preparar formulario» does: where something is meant to be written, a field
is suggested.

What counts as a gap on a page:

- a line to write on (drawn, or made of «____» or «……» in the text), with
  nothing written above it;
- a box with nothing in it, or with only its label at its left or at its top
  (the free part is the field), also the empty cells of a table;
- a small square, drawn or written as a symbol (☐, or the one of the
  Wingdings letters Word uses): a check box;
- a light grey or coloured box with nothing in it (forms made with Word or
  InDesign often mark their gaps so).

The lines and boxes are looked for in a picture of the page, so a scanned
form works as well as one made on a computer. The words of the page (those
of a recognised text too, «Reconocer texto») give each field its name and say
whether it is a date («Fecha») or a place to sign («Firma»).

Nothing here changes the document: it says what it would put, and the window
puts it as one change that Deshacer takes away at once.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core import page_dress
from app.core.form_design import CHECK, DATE, SIGNATURE, TEXT, FieldSpec, _Names

Rect = tuple[float, float, float, float]

ZOOM = 2.0  # the page is looked at with 144 dots per inch
MIN_LINE = 28.0  # points: a shorter line is not a place to write
MIN_EDGE = 5.0  # points: the side of the smallest check box
MAX_THICK = 3.5  # points: thicker than this it is a block, not a line
GAP = 2  # dots: a line may be broken by this much (a scan)
LINE_FIELD = 18.0  # points: how high a field put on a line is, at most
MIN_FIELD_HEIGHT = 8.0
MULTILINE_FROM = 34.0  # points: a box higher than this takes several lines
CHECK_SIDES = (5.0, 26.0)
LABEL_REACH = 180.0  # points: how far a label may be from its gap

_BOX_SYMBOLS = frozenset("☐□▢◻◽❏❐❑❒⬜☒☑")
_WINGDINGS = frozenset("oq¨")
_WINGDINGS_2 = frozenset("£")
_RUN = re.compile(r"_{4,}|\.{6,}|…{3,}|(?:\. ){5,}")
_SIGN_WORDS = re.compile(r"\b(firma|firmado|signature|sign|signatura|sinadura|sinatura)\b", re.I)
_DATE_WORDS = re.compile(r"\b(fecha|date|data|fetxa|eguna)\b", re.I)
_BLANK = re.compile(r"^[\s_.…:·]*$")


@dataclass(frozen=True)
class Gap:
    """A place of a page where a field would go (as the page is shown)."""

    kind: str  # TEXT, CHECK, DATE or SIGNATURE
    rect: Rect
    label: str = ""
    multiline: bool = False
    source: str = ""  # what it was found from ("line", "box", "text", "symbol", "fill")


# ---- the words of the page -----------------------------------------------------


@dataclass(frozen=True)
class _Word:
    rect: Rect
    text: str


def _words(page) -> list[_Word]:
    import pymupdf

    turn = page.rotation_matrix
    found = []
    for x0, y0, x1, y1, text, *_rest in page.get_text("words"):
        if _BLANK.match(text):
            continue  # «____» is a gap, not a word
        box = (pymupdf.Rect(x0, y0, x1, y1) * turn).normalize()
        found.append(_Word((box.x0, box.y0, box.x1, box.y1), text))
    return found


def _text_gaps(page) -> tuple[list[Gap], list[Rect]]:
    """Lines of «____» or «……» in the text, and box symbols (☐). Also the
    places of every such run, so that the picture of the page does not find
    them a second time."""
    import pymupdf

    turn = page.rotation_matrix
    gaps: list[Gap] = []
    runs: list[Rect] = []
    try:
        data = page.get_text("rawdict", flags=0)
    except Exception:
        return gaps, runs
    for block in data.get("blocks", ()):
        for line in block.get("lines", ()):
            chars = []
            for span in line.get("spans", ()):
                font = str(span.get("font", ""))
                for char in span.get("chars", ()):
                    chars.append((char["c"], tuple(char["bbox"]), font, span.get("size", 10)))
            text = "".join(c for c, *_ in chars)
            for c, bbox, font, size in chars:
                symbol = c in _BOX_SYMBOLS
                if "Wingdings" in font:
                    symbol = c in (_WINGDINGS_2 if "2" in font else _WINGDINGS)
                if symbol:
                    box = (pymupdf.Rect(bbox) * turn).normalize()
                    side = min(box.width, box.height, float(size)) * 0.8
                    cx, cy = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
                    rect = (cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2)
                    gaps.append(Gap(CHECK, rect, source="symbol"))
            for match in _RUN.finditer(text):
                part = chars[match.start() : match.end()]
                if not part:
                    continue
                after = text[match.end() :].strip()
                if match.group(0)[0] in ".…" and re.fullmatch(r"\d+", after or "x"):
                    continue  # the dots of an index, before a page number
                x0 = min(c[1][0] for c in part)
                x1 = max(c[1][2] for c in part)
                y0 = min(c[1][1] for c in part)
                y1 = max(c[1][3] for c in part)
                box = (pymupdf.Rect(x0, y0, x1, y1) * turn).normalize()
                if box.width < MIN_LINE * 0.8:
                    continue
                runs.append((box.x0, box.y0, box.x1, box.y1))
                height = max(box.height, 12.0)
                rect = (box.x0, box.y1 - min(height, LINE_FIELD), box.x1, box.y1)
                dots = match.group(0)[0] in ".…"
                gaps.append(Gap(TEXT, rect, source="dots" if dots else "text"))
    return gaps, runs


# ---- the lines of the picture --------------------------------------------------


@dataclass
class _Segment:
    start: int  # first dot along the line
    stop: int  # last dot along the line
    first: int  # first row (or column) across
    last: int

    @property
    def middle(self) -> float:
        return (self.first + self.last) / 2

    @property
    def thick(self) -> int:
        return self.last - self.first + 1


def _runs_of(dark: bytes, smallest: int) -> list[tuple[int, int]]:
    """The stretches of a row of dots that are dark (b"\\x01"), allowing tiny breaks."""
    found = []
    for match in re.finditer(rb"\x01(?:\x00{0,%d}\x01)*" % GAP, dark):
        start, stop = match.span()
        if stop - start >= smallest and dark.count(1, start, stop) >= 0.85 * (stop - start):
            found.append((start, stop - 1))
    return found


def _segments(rows: list[bytes], smallest: int, thickest: int) -> list[_Segment]:
    """Straight stretches along the rows, each row near the one before
    joined into one line (a line is drawn a few dots thick)."""
    done: list[_Segment] = []
    open_: list[_Segment] = []
    for index, row in enumerate(rows):
        still: list[_Segment] = []
        for segment in open_:
            if segment.last >= index - 2:
                still.append(segment)
            else:
                done.append(segment)
        open_ = still
        for start, stop in _runs_of(row, smallest):
            for segment in open_:
                if abs(segment.start - start) <= 3 and abs(segment.stop - stop) <= 3:
                    segment.last = index
                    segment.start = min(segment.start, start)
                    segment.stop = max(segment.stop, stop)
                    break
            else:
                open_.append(_Segment(start, stop, index, index))
    done += open_
    lines = [segment for segment in done if segment.thick <= thickest]
    return _joined(lines)


def _joined(lines: list[_Segment]) -> list[_Segment]:
    """Pieces of one line (a scanned line slightly askew, or broken) made one."""
    lines.sort(key=lambda s: (round(s.middle), s.start))
    joined: list[_Segment] = []
    for segment in lines:
        for other in joined:
            near = abs(other.middle - segment.middle) <= 3
            if near and segment.start <= other.stop + 4 and segment.stop >= other.start - 4:
                other.start = min(other.start, segment.start)
                other.stop = max(other.stop, segment.stop)
                other.first = min(other.first, segment.first)
                other.last = max(other.last, segment.last)
                break
        else:
            joined.append(_Segment(segment.start, segment.stop, segment.first, segment.last))
    return joined


def _picture(page):
    """A grey picture of the page as shown (its fields and notes left out),
    with every dark dot as 1 and every light one as 0."""
    import pymupdf

    picture = page.get_pixmap(
        matrix=pymupdf.Matrix(ZOOM, ZOOM), colorspace=pymupdf.csGRAY, annots=False, alpha=False
    )
    level = 150 if _scanned(page) else 200
    table = bytes(1 if value < level else 0 for value in range(256))
    width, height = picture.width, picture.height
    samples = bytes(picture.samples).translate(table)
    stride = picture.stride
    rows = [samples[row * stride : row * stride + width] for row in range(height)]
    return rows, width, height


def _scanned(page) -> bool:
    """Whether the page is mostly one picture (a scan): its grey is not as clean."""
    try:
        area = abs(page.rect)
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            if (x1 - x0) * (y1 - y0) >= 0.6 * area:
                return True
    except Exception:
        pass
    return False


def _lines(page) -> tuple[list[Rect], list[Rect], list[bytes], int]:
    """The straight lines of the page: (across, down) as thin rectangles in
    points, the rows of the picture and its width."""
    rows, width, height = _picture(page)
    smallest = max(4, round(MIN_EDGE * ZOOM))
    thickest = max(2, round(MAX_THICK * ZOOM))
    across = _segments(rows, smallest, thickest)
    # Columns: the picture read down (a slice every ``width`` dots).
    flat = b"".join(rows)
    columns = [flat[c::width] for c in range(width)]
    down = _segments(columns, smallest, thickest)
    z = ZOOM
    h_lines = [(s.start / z, s.first / z, (s.stop + 1) / z, (s.last + 1) / z) for s in across]
    v_lines = [(s.first / z, s.start / z, (s.last + 1) / z, (s.stop + 1) / z) for s in down]
    return h_lines, v_lines, rows, width


# ---- boxes made by the lines ---------------------------------------------------


def _boxes(h_lines: list[Rect], v_lines: list[Rect]) -> list[Rect]:
    """The smallest closed boxes the lines make (lone boxes and table cells)."""
    tol = 2.5
    found: set[Rect] = set()

    def covers_x(line: Rect, x: float) -> bool:
        return line[0] - tol <= x <= line[2] + tol

    def covers_y(line: Rect, y: float) -> bool:
        return line[1] - tol <= y <= line[3] + tol

    lefts = sorted(v_lines, key=lambda v: v[0])
    for top in h_lines:
        ty = (top[1] + top[3]) / 2
        crossing = [v for v in lefts if covers_x(top, (v[0] + v[2]) / 2) and covers_y(v, ty)]
        crossing = [v for v in crossing if v[3] > ty + MIN_EDGE - tol]
        for index, left in enumerate(crossing):
            lx = (left[0] + left[2]) / 2
            for right in crossing[index + 1 :]:
                rx = (right[0] + right[2]) / 2
                if rx - lx < MIN_EDGE - tol:
                    continue
                bottom_y = None
                for line in h_lines:
                    y = (line[1] + line[3]) / 2
                    if y <= ty + MIN_EDGE - tol or not (covers_x(line, lx) and covers_x(line, rx)):
                        continue
                    ends = covers_y(left, y) and covers_y(right, y)
                    if ends and (bottom_y is None or y < bottom_y):
                        bottom_y = y
                if bottom_y is not None:
                    found.add((round(lx, 1), round(ty, 1), round(rx, 1), round(bottom_y, 1)))
                break  # the nearest line to the right closes the box
    return sorted(found, key=lambda b: (b[1], b[0]))


# ---- labels ----------------------------------------------------------------------


def _overlap(a: Rect, b: Rect) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _area(rect: Rect) -> float:
    return max(0.0, rect[2] - rect[0]) * max(0.0, rect[3] - rect[1])


def _inside(words: list[_Word], rect: Rect) -> list[_Word]:
    return [w for w in words if _overlap(w.rect, rect) >= 0.5 * _area(w.rect)]


def _row_label(
    words: list[_Word], rect: Rect, side: str = "left", reach: float = LABEL_REACH
) -> str:
    """The words just before (or after) a gap on its row, up to a wide space."""
    top, bottom = rect[1], rect[3]
    middle = (top + bottom) / 2
    row = [
        w
        for w in words
        if w.rect[1] - 2 <= middle <= w.rect[3] + 2
        or (w.rect[1] < bottom and w.rect[3] > top and _height(w) < 3 * (bottom - top) + 6)
    ]
    if side == "left":
        row = [w for w in row if w.rect[2] <= rect[0] + 2 and rect[0] - w.rect[2] < LABEL_REACH]
        row.sort(key=lambda w: -w.rect[2])
        edge = rect[0]
    else:
        row = [w for w in row if w.rect[0] >= rect[2] - 2 and w.rect[0] - rect[2] < LABEL_REACH]
        row.sort(key=lambda w: w.rect[0])
        edge = rect[2]
    taken: list[_Word] = []
    for word in row:
        distance = edge - word.rect[2] if side == "left" else word.rect[0] - edge
        limit = 24.0 if not taken else 8.0 + _height(word)
        if distance > (reach if not taken else limit):
            break
        if taken and distance > limit:
            break
        taken.append(word)
        edge = word.rect[0] if side == "left" else word.rect[2]
        if len(taken) >= 6:
            break
    if side == "left":
        taken.reverse()
    return " ".join(w.text for w in taken)


def _height(word: _Word) -> float:
    return word.rect[3] - word.rect[1]


def _above_label(words: list[_Word], rect: Rect) -> str:
    near = [
        w
        for w in words
        if w.rect[3] <= rect[1] + 2
        and rect[1] - w.rect[3] < 16
        and w.rect[2] > rect[0] - 2
        and w.rect[0] < rect[2] + 2
    ]
    if not near:
        return ""
    lowest = max(w.rect[3] for w in near)
    line = sorted((w for w in near if w.rect[3] >= lowest - 3), key=lambda w: w.rect[0])
    return " ".join(w.text for w in line[:6])


def _column_label(words: list[_Word], rect: Rect) -> str:
    """The heading of a column of a table: the nearest words above, in the column."""
    near = [
        w
        for w in words
        if w.rect[3] <= rect[1] + 2
        and rect[1] - w.rect[3] < 120
        and rect[0] <= (w.rect[0] + w.rect[2]) / 2 <= rect[2]
    ]
    if not near:
        return ""
    lowest = max(w.rect[3] for w in near)
    line = sorted((w for w in near if w.rect[3] >= lowest - 3), key=lambda w: w.rect[0])
    return " ".join(w.text for w in line[:6])


def _below_label(words: list[_Word], rect: Rect) -> str:
    near = [
        w
        for w in words
        if w.rect[1] >= rect[3] - 2
        and w.rect[1] - rect[3] < 14
        and w.rect[2] > rect[0]
        and w.rect[0] < rect[2]
    ]
    line = sorted(near, key=lambda w: w.rect[0])
    return " ".join(w.text for w in line[:6])


# ---- the page ---------------------------------------------------------------------


def find_gaps(doc, number: int) -> list[Gap]:
    """The gaps of a page where fields would go, without those where the
    page already has a field. Never raises: a page that cannot be read has none."""
    try:
        return _find_gaps(doc[number])
    except Exception:
        return []


def _find_gaps(page) -> list[Gap]:
    width, height = page.rect.width, page.rect.height
    words = _words(page)
    taken: list[Rect] = []
    for widget in page.widgets() or ():
        box = (widget.rect * page.rotation_matrix).normalize()
        taken.append((box.x0, box.y0, box.x1, box.y1))

    symbol_and_text, runs = _text_gaps(page)
    h_lines, v_lines, rows, dots_wide = _lines(page)
    boxes = _boxes(h_lines, v_lines)

    gaps: list[Gap] = []
    gaps += [gap for gap in symbol_and_text if gap.source == "symbol"]
    gaps += _box_gaps(
        boxes, words, width * height, bool(words), lambda rect: _ink(rows, dots_wide, rect, 0)
    )
    gaps += [
        _named(gap, words)
        for gap in symbol_and_text
        if gap.source == "text" or (gap.source == "dots" and not _page_number_after(gap, words))
    ]
    edges = _edges(boxes)
    for line in h_lines:
        if line[2] - line[0] < MIN_LINE or _on_edge(line, edges):
            continue
        if any(_overlap(_grown(line, 3), run) > 0 for run in runs):
            continue  # «____» of the text, already found
        if _through_words(line, words):
            continue  # a dash or a crossed-out word, not a line to write on
        gap = _line_gap(line, words, h_lines, rows, dots_wide, width, height)
        if gap is not None:
            gaps.append(gap)
    gaps += _fill_gaps(page, words)

    kept: list[Gap] = []
    for gap in gaps:
        x0, y0, x1, y1 = gap.rect
        if x1 - x0 < MIN_EDGE or y1 - y0 < MIN_EDGE * 0.8:
            continue
        if x0 < -1 or y0 < -1 or x1 > width + 1 or y1 > height + 1:
            continue
        if any(_overlap(gap.rect, other) > 0.3 * _area(gap.rect) for other in taken):
            continue
        if any(
            _overlap(gap.rect, other.rect) > 0.3 * min(_area(gap.rect), _area(other.rect))
            for other in kept
        ):
            continue
        kept.append(gap)
    kept.sort(key=lambda gap: (round(gap.rect[1] / 4), gap.rect[0]))
    return kept


def _through_words(line: Rect, words: list[_Word]) -> bool:
    middle = (line[1] + line[3]) / 2
    length = line[2] - line[0]
    for word in words:
        x0, y0, x1, y1 = word.rect
        across = min(line[2], x1) - max(line[0], x0)
        if across >= 0.5 * length and y0 + 0.2 * (y1 - y0) <= middle <= y1 - 0.15 * (y1 - y0):
            return True
    return False


def _grown(rect: Rect, by: float) -> Rect:
    return (rect[0] - by, rect[1] - by, rect[2] + by, rect[3] + by)


def _edges(boxes: list[Rect]) -> list[Rect]:
    found = []
    for x0, y0, x1, y1 in boxes:
        found += [(x0, y0 - 2.5, x1, y0 + 2.5), (x0, y1 - 2.5, x1, y1 + 2.5)]
    return found


def _on_edge(line: Rect, edges: list[Rect]) -> bool:
    """Whether a line is (mostly) the side of a box found."""
    length = line[2] - line[0]
    covered = sum(
        max(0.0, min(line[2], e[2]) - max(line[0], e[0]))
        for e in edges
        if e[1] <= (line[1] + line[3]) / 2 <= e[3]
    )
    return covered >= 0.5 * length


def _box_gaps(
    boxes: list[Rect],
    words: list[_Word],
    page_area: float,
    has_text: bool = True,
    ink=None,
) -> list[Gap]:
    gaps = []
    for box in boxes:
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        if _area(box) > 0.4 * page_area:
            continue  # the frame of the page or of a whole part
        if any(other != box and _overlap(other, box) >= 0.9 * _area(other) for other in boxes):
            continue  # holds other boxes: a frame round them
        inside = _inside(words, box)
        lo, hi = CHECK_SIDES
        if lo <= w <= hi and lo <= h <= hi and 0.7 <= w / h <= 1.4:
            touched = any(_overlap(word.rect, box) > 0.15 * _area(box) for word in words)
            if not inside and not touched and not (ink and _crowded(box, ink)):
                inner = (x0 + 1, y0 + 1, x1 - 1, y1 - 1)
                label = _row_label(words, box, "right", 40) or _row_label(words, box, "left", 40)
                if label or not has_text:  # a square with nothing said by it is a drawing
                    gaps.append(Gap(CHECK, inner, label, source="box"))
            continue
        if h < MIN_FIELD_HEIGHT + 2 or w < 18:
            continue
        pad = 1.5
        if not inside:
            rect = (x0 + pad, y0 + pad, x1 - pad, y1 - pad)
            label = _row_label(words, box) or _above_label(words, box) or _column_label(words, box)
            gaps.append(_kind_of(rect, label, "box"))
            continue
        text = " ".join(word.text for word in sorted(inside, key=lambda w: (w.rect[1], w.rect[0])))
        right = max(word.rect[2] for word in inside)
        bottom = max(word.rect[3] for word in inside)
        one_row = max(word.rect[1] for word in inside) < min(word.rect[3] for word in inside)
        free = x1 - pad - (right + 3)
        titled = text.rstrip().endswith(":") or (
            free >= 0.6 * w and not _heading(box, boxes, words)
        )
        if one_row and free >= 30 and titled:
            rect = (right + 3, y0 + pad, x1 - pad, y1 - pad)
            gaps.append(_kind_of(rect, text, "box"))
        elif bottom < y0 + 0.6 * h and y1 - pad - (bottom + 1) >= MIN_FIELD_HEIGHT + 2:
            rect = (x0 + pad, bottom + 1, x1 - pad, y1 - pad)
            gaps.append(_kind_of(rect, text, "box"))
    return gaps


def _crowded(box: Rect, ink) -> bool:
    """Whether a small square has ink just round it or inside: the strokes
    of letters of a word (on a scan whose text is not read)."""
    x0, y0, x1, y1 = box
    inside = (x0 + 1.5, y0 + 1.5, x1 - 1.5, y1 - 1.5)
    sides = [
        (x0 - 3.5, y0, x0 - 1.2, y1),
        (x1 + 1.2, y0, x1 + 3.5, y1),
        (x0, y0 - 3.5, x1, y0 - 1.2),
        (x0, y1 + 1.2, x1, y1 + 3.5),
    ]
    return ink(inside) > 0.05 or sum(ink(side) > 0.08 for side in sides) >= 2


def _heading(box: Rect, boxes: list[Rect], words: list[_Word]) -> bool:
    """Whether a box is a cell of a row of headings (every cell of its row
    has words): its words name the cells below, not a gap beside them."""
    row = [
        other
        for other in boxes
        if other != box and abs(other[1] - box[1]) < 2 and abs(other[3] - box[3]) < 2
    ]
    return bool(row) and all(_inside(words, other) for other in row)


def _kind_of(rect: Rect, label: str, source: str) -> Gap:
    """A field to write in, a date or a place to sign, by its label."""
    height = rect[3] - rect[1]
    if label and _SIGN_WORDS.search(label) and height >= 24:
        return Gap(SIGNATURE, rect, label, source=source)
    if label and _DATE_WORDS.search(label) and height < MULTILINE_FROM:
        return Gap(DATE, rect, label, source=source)
    if height > MULTILINE_FROM:
        return Gap(TEXT, rect, label, multiline=True, source=source)
    if height > LINE_FIELD + 12:  # a tall box of one line: the field sits low in it
        rect = (rect[0], rect[3] - LINE_FIELD - 4, rect[2], rect[3])
    return Gap(TEXT, rect, label, source=source)


def _page_number_after(gap: Gap, words: list[_Word]) -> bool:
    """Whether dots lead to a number at the end of their row: an index."""
    x0, y0, x1, y1 = gap.rect
    middle = (y0 + y1) / 2
    return any(
        w.rect[1] - 3 <= middle <= w.rect[3] + 3
        and 0 <= w.rect[0] - x1 < 60
        and re.fullmatch(r"[\dIVXLC]+\.?", w.text)
        for w in words
    )


def _named(gap: Gap, words: list[_Word]) -> Gap:
    label = _row_label(words, gap.rect) or _caption(words, gap.rect)
    return _kind_of(gap.rect, label, "text")


def _caption(words: list[_Word], rect: Rect) -> str:
    """The words under a line, only when they say it is for a signature or a
    date («Firma del solicitante»): other words under a line are a heading."""
    below = _below_label(words, rect)
    return below if below and (_SIGN_WORDS.search(below) or _DATE_WORDS.search(below)) else ""


def _line_gap(
    line: Rect,
    words: list[_Word],
    h_lines: list[Rect],
    rows: list[bytes],
    dots_wide: int,
    page_width: float,
    page_height: float = 842.0,
) -> Gap | None:
    """The field that goes on a line to write on, if nothing is written above it."""
    x0, y0, x1, y1 = line
    floor = y0  # the top of the line
    ceiling = floor - 40.0
    for word in words:
        if word.rect[3] <= floor + 1.5 and word.rect[2] > x0 + 2 and word.rect[0] < x1 - 2:
            ceiling = max(ceiling, word.rect[3])
    for other in h_lines:
        if other is line or other[3] > floor - 1:
            continue
        if other[2] > x0 + 2 and other[0] < x1 - 2:
            ceiling = max(ceiling, other[3])
    room = floor - ceiling - 1.0
    if room < MIN_FIELD_HEIGHT:
        return None  # written on (an underlined word), or lines too close
    label = _row_label(words, (x0, floor - 12, x1, floor)) or _caption(words, line)
    is_signature = bool(label and _SIGN_WORDS.search(label))
    tall = min(room, 44.0 if is_signature else LINE_FIELD)
    rect = (x0, floor - tall, x1, floor - 0.5)
    if _ink(rows, dots_wide, rect) > 0.03:
        return None  # something written or drawn there (a scan with no text read)
    if not label and (
        x1 - x0 < 120
        or x1 - x0 > 0.92 * page_width
        or not 0.1 * page_height < floor < 0.9 * page_height
    ):
        # A short rule with nothing said (a drawing), one across the page or
        # that of the top or the bottom of every page.
        return None
    return _kind_of(rect, label, "line")


def _ink(rows: list[bytes], dots_wide: int, rect: Rect, bottom: int = 3) -> float:
    """How much of a place of the picture is dark (0 to 1), leaving out the
    ``bottom`` rows nearest to its bottom (the line itself)."""
    edge = 2 if bottom else 0
    x0 = max(0, int(rect[0] * ZOOM) + edge)
    x1 = min(dots_wide, int(rect[2] * ZOOM) - edge)
    y0 = max(0, int(rect[1] * ZOOM) + (1 if bottom else 0))
    y1 = min(len(rows), int(rect[3] * ZOOM) - bottom)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    dark = sum(rows[y].count(1, x0, x1) for y in range(y0, y1))
    return dark / ((x1 - x0) * (y1 - y0))


def _fill_gaps(page, words: list[_Word]) -> list[Gap]:
    """Light grey or coloured boxes with nothing in them (drawn, not scanned)."""
    import pymupdf

    gaps = []
    try:
        drawings = page_dress.drawings_of(page)
    except Exception:
        return gaps
    turn = page.rotation_matrix
    for path in drawings:
        fill = path.get("fill")
        if not fill or path.get("color") is not None and path.get("width"):
            continue
        items = path.get("items", ())
        if len(items) != 1 or items[0][0] != "re":
            continue
        light = sum(fill) / len(fill)
        if not 0.75 <= light < 0.995:
            continue
        box = (pymupdf.Rect(items[0][1]) * turn).normalize()
        rect = (box.x0, box.y0, box.x1, box.y1)
        if _inside(words, rect):
            continue
        lo, hi = CHECK_SIDES
        if (
            lo <= box.width <= hi
            and lo <= box.height <= hi
            and 0.7 <= box.width / box.height <= 1.4
        ):
            label = _row_label(words, rect, "right") or _row_label(words, rect)
            gaps.append(Gap(CHECK, rect, label, source="fill"))
        elif box.width >= 30 and MIN_FIELD_HEIGHT <= box.height <= 400:
            label = _row_label(words, rect) or _above_label(words, rect)
            gaps.append(_kind_of(rect, label, "fill"))
    return gaps


# ---- fields from the gaps ------------------------------------------------------------


_DEFAULT_NAMES = {TEXT: "Texto", CHECK: "Casilla", DATE: "Fecha", SIGNATURE: "Firma"}


def specs_for(
    gaps: list[tuple[int, Gap]], taken, default_names=None
) -> list[tuple[int, FieldSpec]]:
    """The fields to put for the gaps found ((page, gap) each), named after
    their labels and never as a field that is already there (``taken``).
    ``default_names``: what a field without a label is called, by kind (in
    the language of the window)."""
    names = _Names(set(taken))
    default_names = {**_DEFAULT_NAMES, **(default_names or {})}
    found = []
    for page, gap in gaps:
        wanted = _label_name(gap.label) or f"{default_names[gap.kind]} 1"
        spec = FieldSpec(
            kind=gap.kind,
            name=names.give(wanted),
            rect=tuple(round(v, 2) for v in gap.rect),
            label=_label_name(gap.label),
            multiline=gap.multiline,
            font_size=10.0 if gap.multiline else 0.0,
            on="Si" if gap.kind == CHECK else "",
            date_format="dd/mm/yyyy" if gap.kind == DATE else "",
            border=gap.kind == SIGNATURE,
        )
        found.append((page, spec))
    return found


def _label_name(label: str) -> str:
    from app.core.form_design import clean_name

    text = re.sub(r"[_.…]{2,}", " ", label or "")
    text = re.sub(r"\(\s*\)|\[\s*\]", " ", text)
    words = text.split()
    return clean_name(" ".join(words[:6]))[:40]


def words_of_text(page_text) -> list[_Word]:
    """The words of a page read by the window (``search.PageText``)."""
    words: list[_Word] = []
    chars = getattr(page_text, "chars", "") or ""
    end = getattr(page_text, "page_end", len(chars)) or len(chars)
    current: list[int] = []

    def close() -> None:
        if current:
            boxes = [page_text.box(i) for i in current]
            text = "".join(chars[i] for i in current)
            if not _BLANK.match(text):
                rect = (
                    min(b[0] for b in boxes),
                    min(b[1] for b in boxes),
                    max(b[2] for b in boxes),
                    max(b[3] for b in boxes),
                )
                words.append(_Word(rect, text))
            current.clear()

    for index in range(min(end, len(chars))):
        if chars[index].isspace() or (
            current and page_text.lines[index] != page_text.lines[current[-1]]
        ):
            close()
            if chars[index].isspace():
                continue
        current.append(index)
    close()
    return words


def label_near(page_text, rect: Rect, kind: str) -> str:
    """The name a field put by hand at ``rect`` takes from the words beside
    it, as Acrobat does («Nombre:» → «Nombre»); "" when there are none."""
    if page_text is None:
        return ""
    return printed_label(words_of_text(page_text), rect, kind)


def page_words(page) -> list[_Word]:
    """The words of a page (of the engine), for ``printed_label``."""
    return _words(page)


def printed_label(words: list[_Word], rect: Rect, kind: str) -> str:
    """What is printed beside a field, or over it, tidied up to be its name."""
    if kind in (CHECK, "radio"):
        label = _row_label(words, rect, "right", 40) or _row_label(words, rect, "left", 40)
    else:
        label = _row_label(words, rect, "left", 120) or _above_label(words, rect)
        label = label or _caption(words, rect)
    return _label_name(label)
