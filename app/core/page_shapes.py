"""«Editar líneas y recuadros»: the lines, boxes and drawings that are part
of a page (the rules of a table, a frame, a coloured band) are moved, made
longer, recoloured or taken away.

A page draws them with paths in its content: the points, and an operator that
strokes or fills them. Here those orders are written again in their place
among the others, so what was over them stays over them:
- each piece of a path is one shape (a whole table is often a single path);
  only the holes of a filled drawing stay with what surrounds them;
- moving or stretching changes the points, not the drawing matrix: a line
  that is made longer is not made thicker;
- what is not touched is written exactly as it was.

Only what the page's own content draws is offered: what is inside a drawing
of its own (a form XObject) is left as it is, and so are the paths that clip.

Boxes are given as seen on the page (turned if the page is turned). The order
keeps a copy of the page's content, so Deshacer puts back exactly that.
"""

from __future__ import annotations

import base64
import zlib
from dataclasses import dataclass, field, replace

from app.core import pdf_content
from app.core.commands import CommandError, register_reader
from app.core.page_flow import BUILD, PAINT
from app.core.page_images import _contents, _to_seen, contents_back
from app.core.pdf_content import (
    IDENTITY,
    ContentError,
    Matrix,
    inverse,
    multiply,
    number,
)

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 as seen (y down)
Color = tuple[float, float, float]

LINE, BOX, DRAWING = "line", "box", "drawing"
RULE = 4.0  # points: a filled box this thin (and long) is a line
MANY = 6000  # a map or a plan: too much to pick one by one
STROKES = (b"S", b"s", b"B", b"B*", b"b", b"b*")
FILLS = (b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*")
EVEN_ODD = (b"f*", b"B*", b"b*")
CLOSES = (b"s", b"b", b"b*")
CROWDED = "page_shapes:crowded"
GONE = "page_shapes:gone"


@dataclass(frozen=True)
class PageShape:
    """A line, a box or a drawing of a page: the ``index``-th one it draws."""

    index: int
    kind: str  # LINE, BOX or DRAWING
    box: Box  # as seen, without the thickness of its line
    line: Color | None  # the colour of its line (None: it has none, or it is not known)
    fill: Color | None  # and of its inside
    width: float  # the thickness of the line, in points
    stroked: bool
    filled: bool
    upright: bool = False  # a line that goes up and down
    slanted: bool = False  # a line that is neither level nor upright

    @property
    def level(self) -> bool:
        return self.kind == LINE and not self.upright and not self.slanted

    @property
    def rule(self) -> bool:
        """A line drawn as a thin box full of colour, as word processors do."""
        return self.kind == LINE and self.filled and not self.stroked

    @property
    def color(self) -> Color | None:
        """The one it is seen with: of the line or, without one, of the inside."""
        return self.fill if self.rule or not self.stroked else self.line

    @property
    def edge(self) -> Box:
        """Where its ink reaches."""
        more = self.width / 2 if self.stroked else 0.0
        x0, y0, x1, y1 = self.box
        return (x0 - more, y0 - more, x1 + more, y1 + more)


@dataclass
class _Ink:
    ctm: Matrix = IDENTITY
    line: Color | None = (0.0, 0.0, 0.0)
    fill: Color | None = (0.0, 0.0, 0.0)
    line_space: bytes = b"/DeviceGray"
    fill_space: bytes = b"/DeviceGray"
    width: float = 1.0


@dataclass
class _Piece:
    """Some steps of a path: (operator, numbers) under the matrix of the path."""

    steps: list[tuple[bytes, tuple[float, ...]]]
    box: Box  # as seen


@dataclass(frozen=True)
class _Window:
    """A clipping path in force."""

    level: int  # how many ``q`` were open when it was made
    box: Box  # in PDF space


@dataclass
class _Path:
    start: int
    end: int
    paint: bytes
    ink: _Ink
    pieces: list[_Piece] = field(default_factory=list)
    extra: list[bytes] = field(default_factory=list)  # colours said in the middle of it
    shapes: list[PageShape] = field(default_factory=list)
    windows: tuple[_Window, ...] = ()
    given: tuple[tuple[int, bytes], ...] = ()  # (level, order): colours, thickness…
    # Each ``q`` open there: {"end": where it closes, "ctm": the matrix before it}
    opens: tuple[dict, ...] = ()


SLACK = 0.75  # points: what a window may take from a shape without cutting it
_LOOK = b"gs g rg k cs sc scn G RG K CS SC SCN w J j M d ri i".split()


def _within(box: Box, window: Box) -> bool:
    return (
        box[0] >= window[0] - SLACK
        and box[1] >= window[1] - SLACK
        and box[2] <= window[2] + SLACK
        and box[3] <= window[3] + SLACK
    )


def _points(steps):
    for op, values in steps:
        if op == b"re":
            x, y, w, h = values
            yield from ((x, y), (x + w, y), (x + w, y + h), (x, y + h))
        else:
            for at in range(0, len(values), 2):
                yield values[at], values[at + 1]


def _through(matrix: Matrix, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = matrix
    return x * a + y * c + e, x * b + y * d + f


def _box_of(points) -> Box:
    xs, ys = zip(*points, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def _cmyk(c: float, m: float, y: float, k: float) -> Color:
    import pymupdf

    shade = pymupdf.Pixmap(pymupdf.csCMYK, pymupdf.IRect(0, 0, 1, 1), False)
    shade.set_rect(shade.irect, tuple(round(255 * min(max(v, 0), 1)) for v in (c, m, y, k)))
    return tuple(value / 255 for value in pymupdf.Pixmap(pymupdf.csRGB, shade).samples[:3])


def _color(values: list[float]) -> Color | None:
    if len(values) == 1:
        return (values[0],) * 3
    if len(values) == 3:
        return tuple(values)
    return _cmyk(*values) if len(values) == 4 else None


def _spaces(doc, page) -> dict[bytes, bool]:
    """The colour spaces of the page's resources: whether their numbers are
    plain grey, RGB or CMYK (a spot ink or a pattern are not)."""
    known = {}
    import pymupdf  # noqa: F401

    kind, value = doc.xref_get_key(page.xref, "Resources")
    where, path = page.xref, "Resources/ColorSpace"
    if kind == "xref":
        where, path = int(value.split()[0]), "ColorSpace"
    kind, value = doc.xref_get_key(where, path)
    if kind == "xref":
        where, path = int(value.split()[0]), ""
        keys = doc.xref_get_keys(where)
    elif kind == "dict":
        keys = [word[1:] for word in value.replace("<<", " ").replace("[", " ").split()]
        keys = [key.split("/")[0] for key in keys]
    else:
        keys = []
    for key in keys:
        kind, value = doc.xref_get_key(where, f"{path}/{key}" if path else key)
        if kind == "xref":
            value = doc.xref_object(int(value.split()[0]), compressed=True)
        if kind != "null":
            known[b"/" + key.encode("latin-1", "replace")] = any(
                name in value for name in ("ICCBased", "CalRGB", "CalGray", "/Device")
            ) and not any(name in value for name in ("Separation", "DeviceN", "Indexed", "Pattern"))
    return known


_PLAIN = (b"/DeviceGray", b"/DeviceRGB", b"/DeviceCMYK", b"/G", b"/RGB", b"/CMYK")


def _read(doc, page) -> tuple[bytes, list[_Path]]:
    """The content of a page and the paths it paints."""
    data = _contents(doc, page)
    seen = _to_seen(page)
    spaces = None
    paths: list[_Path] = []
    stack: list[_Ink] = []
    ink = _Ink()
    operands: list[bytes] = []
    first = begin = None
    steps: list[tuple[bytes, tuple[float, ...]]] = []
    clips = False
    extra: list[bytes] = []
    opens: list[dict] = []
    windows: list[_Window] = []
    given: list[tuple[int, bytes]] = []

    def numbers(count: int) -> list[float]:
        if len(operands) < count:
            raise ContentError("an operator without its numbers")
        try:
            return [float(value) for value in operands[len(operands) - count :]]
        except ValueError as error:
            raise ContentError("an operator with a wrong number") from error

    def plain(space: bytes) -> bool:
        nonlocal spaces
        if space in _PLAIN:
            return True
        if spaces is None:
            spaces = _spaces(doc, page)
        return spaces.get(space, False)

    for start, end, kind, op in pdf_content.tokens(data):
        if kind == "operand":
            first = start if first is None else first
            operands.append(op)
            continue
        here = first if first is not None else start
        first = None
        if op in BUILD:
            if begin is None:
                begin, steps, clips, extra = here, [], False, []
            steps.append((op, tuple(numbers(BUILD[op]))))
        elif op in (b"W", b"W*"):
            clips = True
        elif op in PAINT:
            if begin is not None and steps and not clips and op != b"n":
                pieces = _pieces(steps, ink, seen, op)
                path = _Path(begin, end, op, replace(ink), pieces, extra)
                path.windows, path.given = tuple(windows), tuple(given)
                path.opens = tuple(opens)
                paths.append(path)
            elif begin is not None and steps and clips:
                box = _box_of([_through(ink.ctm, x, y) for x, y in _points(steps)])
                windows.append(_Window(len(opens), box))
            begin, steps, clips = None, [], False
        elif op == b"q":
            stack.append(replace(ink))
            kept = (list(windows), list(given))
            opens.append({"ctm": ink.ctm, "end": len(data), "kept": kept})
        elif op == b"Q":
            ink = stack.pop() if stack else ink
            if opens:
                last = opens.pop()
                last["end"] = end
                windows, given = last["kept"]
        elif op == b"cm":
            ink.ctm = multiply(tuple(numbers(6)), ink.ctm)
        elif op == b"w":
            ink.width = numbers(1)[0]
        elif op == b"gs" and operands:
            ink.width = _width_of(doc, page, operands[-1], ink.width)
        elif op in (b"g", b"rg", b"k"):
            ink.fill = _color(numbers({b"g": 1, b"rg": 3, b"k": 4}[op]))
        elif op in (b"G", b"RG", b"K"):
            ink.line = _color(numbers({b"G": 1, b"RG": 3, b"K": 4}[op]))
        elif op in (b"cs", b"CS") and operands:
            if op == b"cs":
                ink.fill_space, ink.fill = operands[-1], (0.0, 0.0, 0.0)
            else:
                ink.line_space, ink.line = operands[-1], (0.0, 0.0, 0.0)
        elif op in (b"sc", b"scn", b"SC", b"SCN"):
            space = ink.fill_space if op.islower() else ink.line_space
            try:
                color = _color([float(v) for v in operands]) if plain(space) else None
            except ValueError:  # a pattern
                color = None
            if op.islower():
                ink.fill = color
            else:
                ink.line = color
        if op in _LOOK:
            given.append((len(opens), data[here:end]))
        if begin is not None and op not in BUILD:
            extra.append(data[here:end])  # (not as it should be, but it is done)
        operands = []
    index = 0
    size = (page.rect.width, page.rect.height)
    for path in paths:
        for piece in path.pieces:
            path.shapes.append(_shape(index, piece, path, seen, size))
            index += 1
    return data, paths


def _width_of(doc, page, name: bytes, now: float) -> float:
    key = "Resources/ExtGState/" + name[1:].decode("latin-1") + "/LW"
    try:
        kind, value = doc.xref_get_key(page.xref, key)
        return float(value) if kind in ("int", "float", "real") else now
    except (ValueError, RuntimeError):
        return now


def _pieces(steps, ink: _Ink, seen: Matrix, paint: bytes) -> list[_Piece]:
    """The path in the pieces that can be told apart."""
    runs: list[list] = []
    corner = None
    for op, values in steps:
        if op in (b"m", b"re") or not runs:
            if op not in (b"m", b"re"):
                if corner is None:
                    raise ContentError("a path that starts nowhere")
                if op == b"h":
                    continue
                runs.append([(b"m", corner)])  # it goes on after closing
            else:
                runs.append([])
        runs[-1].append((op, values))
        if op == b"m":
            corner = values
        elif op == b"re":
            corner = values[:2]
            runs.append([(b"m", corner)])  # (dropped if nothing follows)
        elif op == b"h":
            corner = corner or (0.0, 0.0)
            runs.append([(b"m", corner)])
    runs = [run for run in runs if any(op not in (b"m", b"h") for op, _values in run)]
    whole = multiply(ink.ctm, seen)
    pieces = [_Piece(run, _box_of([_through(whole, *p) for p in _points(run)])) for run in runs]
    if paint not in FILLS or len(pieces) < 2:
        return pieces
    # A hole goes with what it is a hole of: pieces of a fill that touch, together.
    if len(pieces) > 400:
        overlapping = _overlaps_somewhere(pieces)
        if overlapping:
            return [_joined(pieces)]
        return pieces
    groups: list[list[_Piece]] = []
    for piece in pieces:
        near = [group for group in groups if any(_overlap(piece.box, one.box) for one in group)]
        groups = [group for group in groups if group not in near]
        groups.append([one for group in near for one in group] + [piece])
    return [group[0] if len(group) == 1 else _joined(group) for group in groups]


def _overlap(one: Box, other: Box) -> bool:
    return (
        min(one[2], other[2]) - max(one[0], other[0]) > 0.05
        and min(one[3], other[3]) - max(one[1], other[1]) > 0.05
        and not (_thin(one) or _thin(other))  # (the lines of a table cross)
    )


def _overlaps_somewhere(pieces: list[_Piece]) -> bool:
    ordered = sorted(pieces, key=lambda piece: piece.box[1])
    alive: list[_Piece] = []
    for piece in ordered:
        alive = [one for one in alive if one.box[3] > piece.box[1]]
        if len(alive) > 2000 or any(_overlap(one.box, piece.box) for one in alive):
            return True
        alive.append(piece)
    return False


def _joined(pieces: list[_Piece]) -> _Piece:
    boxes = [piece.box for piece in pieces]
    box = (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )
    return _Piece([step for piece in pieces for step in piece.steps], box)


def _thin(box: Box) -> bool:
    small, big = sorted((box[2] - box[0], box[3] - box[1]))
    return small <= RULE and big > 3 * small


def _shape(index: int, piece: _Piece, path: _Path, seen: Matrix, size) -> PageShape:
    ink, paint = path.ink, path.paint
    stroked, filled = paint in STROKES, paint in FILLS
    whole = multiply(ink.ctm, seen)
    width = ink.width * abs(whole[0] * whole[3] - whole[1] * whole[2]) ** 0.5
    x0, y0, x1, y1 = piece.box
    kind, slanted = DRAWING, False
    ops = [op for op, _values in piece.steps if op != b"h"]
    points = [_through(whole, *point) for point in _points(piece.steps)]
    squared = all(
        min(abs(x - x0), abs(x - x1)) < 0.05 and min(abs(y - y0), abs(y - y1)) < 0.05
        for x, y in points
    )
    if ops == [b"m", b"l"]:
        kind = LINE
        slanted = x1 - x0 > 0.5 and y1 - y0 > 0.5 and not _thin(piece.box)
    elif squared and (ops == [b"re"] or ops in ([b"m"] + [b"l"] * 3, [b"m"] + [b"l"] * 4)):
        kind = LINE if _thin(piece.box) else BOX
    line = ink.line if stroked else None
    fill = ink.fill if filled else None
    return PageShape(
        index,
        kind,
        piece.box,
        line,
        fill,
        width if stroked or kind != LINE else min(x1 - x0, y1 - y0),
        stroked,
        filled,
        kind == LINE and not slanted and y1 - y0 > x1 - x0,
        slanted,
    )


def page_shapes(doc, number: int) -> list[PageShape] | None:
    """What page ``number`` draws, in order. None if it draws too much to
    pick it piece by piece (a map, a plan)."""
    if not 0 <= number < doc.page_count:
        return []
    page = doc[number]
    try:
        _data, paths = _read(doc, page)
    except ContentError:
        return []
    found = [shape for path in paths for shape in path.shapes]
    if len(found) > MANY:
        return None
    wide, tall = page.rect.width, page.rect.height
    return [
        shape
        for shape in found
        # What is out of the page or is the white paper itself cannot be seen.
        if shape.edge[2] > 0 and shape.edge[3] > 0 and shape.edge[0] < wide and shape.edge[1] < tall
        if not (
            shape.fill is not None
            and min(shape.fill) > 0.99
            and not shape.stroked
            and shape.box[2] - shape.box[0] > 0.95 * wide
            and shape.box[3] - shape.box[1] > 0.95 * tall
        )
    ]


NONE = "none"  # without line, or without fill


@dataclass(frozen=True)
class ChangeShapes:
    """Change some of the shapes of a page: take them away (``remove``), take
    them from the box ``around`` to ``there``, or draw them with another colour
    (``line``, ``fill``: a colour, or NONE) or thickness (``width``)."""

    page: int
    indexes: tuple[int, ...]
    places: tuple[Box, ...]  # where they were: to know that they are the same
    remove: bool = False
    around: Box | None = None
    there: Box | None = None
    line: Color | str | None = None
    fill: Color | str | None = None
    width: float | None = None
    contents: str | None = None
    streams: tuple[tuple[int, bytes], ...] = ()

    def pages(self) -> list[int]:
        return [self.page]

    def prepared(self, doc) -> ChangeShapes:
        if self.contents is not None:
            return self
        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"no page {self.page}")
        page = doc[self.page]
        self._rewritten(doc, page)  # it fails here, before touching anything
        _kind, value = doc.xref_get_key(page.xref, "Contents")
        streams = tuple((xref, doc.xref_stream(xref) or b"") for xref in page.get_contents())
        return replace(self, contents=value, streams=streams)

    def apply(self, doc) -> list[int]:
        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"no page {self.page}")
        page = doc[self.page]
        new = self._rewritten(doc, page)
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, new)
        doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")
        return [self.page]

    def undo(self, doc) -> list[int]:
        if self.contents is None or not 0 <= self.page < doc.page_count:
            raise CommandError("the page as it was is not known")
        back = contents_back(doc, self.contents, self.streams)
        doc.xref_set_key(doc[self.page].xref, "Contents", back)
        return [self.page]

    def _rewritten(self, doc, page) -> bytes:
        try:
            data, paths = _read(doc, page)
        except ContentError as error:
            raise CommandError(f"{CROWDED}: {error}") from error
        seen = _to_seen(page)
        wanted = dict(zip(self.indexes, self.places, strict=True))
        # What to put, and in place of what: (start, end, orders).
        edits: list[tuple[int, int, bytes]] = []
        last = []  # what goes over everything
        for path in paths:
            those = [shape for shape in path.shapes if shape.index in wanted]
            if not those:
                continue
            for shape in those:
                place = wanted.pop(shape.index)
                if any(abs(a - b) > 0.5 for a, b in zip(shape.box, place, strict=True)):
                    raise CommandError(f"{GONE}: the drawing is not there any more")
            here, apart = self._written(path, seen, those)
            edits.append((path.start, path.end, here))
            for level, orders in apart:
                if level:
                    place = path.opens[level - 1]["end"]
                    edits.append((place, place, orders))
                else:
                    last.append(orders)
        if wanted:
            raise CommandError(f"{GONE}: the drawing is not there any more")
        out, at = [], 0
        for start, end, orders in sorted(edits, key=lambda one: one[:2]):
            out += [data[at:start], orders]
            at = end
        out.append(data[at:])
        if last:  # (whatever the page leaves changed)
            out = [b"q\n", *out, b"\nQ\n", *last]
        return b"".join(out)

    def _written(self, path: _Path, seen: Matrix, those: list[PageShape]):
        """The path again: what stays as it was, and what changes apart. And
        what has to be drawn out of a window that would cut it in its new
        place: (how many ``q`` are open there, its orders)."""
        chosen = {shape.index for shape in those}
        parts = list(path.extra)
        stay = [
            piece
            for piece, shape in zip(path.pieces, path.shapes, strict=True)
            if shape.index not in chosen
        ]
        if stay:
            steps = [_step(op, values) for piece in stay for op, values in piece.steps]
            parts.append(b"\n".join([*steps, path.paint]))
        apart = []
        if not self.remove:
            for piece, shape in zip(path.pieces, path.shapes, strict=True):
                if shape.index not in chosen:
                    continue
                orders, steps = self._changed(path, piece, shape, seen)
                level = self._cut_there(path, piece.steps, steps)
                if level is None:
                    parts.append(orders)
                else:
                    apart.append((level, self._taken_out(path, level, orders)))
        return b"\n".join(parts) if parts else b" ", apart

    @staticmethod
    def _cut_there(path: _Path, before, after) -> int | None:
        """The outermost window that let see it whole and now would not: the
        BOE, for one, draws each line through a window of its size."""
        if before is after:
            return None
        old, new = (
            _box_of([_through(path.ink.ctm, x, y) for x, y in _points(steps)])
            for steps in (before, after)
        )
        cutting = [
            one.level for one in path.windows if _within(old, one.box) and not _within(new, one.box)
        ]
        return min(cutting, default=None)

    @staticmethod
    def _taken_out(path: _Path, level: int, orders: bytes) -> bytes:
        """The same orders to be given once ``level`` is closed (0: at the end)."""
        now = path.opens[level - 1]["ctm"] if level else IDENTITY
        look = b" ".join(order for where, order in path.given if where >= level)
        there = multiply(path.ink.ctm, inverse(now))
        matrix = pdf_content.matrix_text(there).encode()
        return b"\nq " + look + b" " + matrix + b" cm\n" + orders + b"\nQ\n"

    def _changed(self, path: _Path, piece: _Piece, shape: PageShape, seen: Matrix):
        """Its orders as they have to be, and the steps of its outline."""
        steps, paint, before = piece.steps, path.paint, []
        whole = multiply(path.ink.ctm, seen)
        back = inverse(whole)
        change = None
        if self.around is not None and self.there is not None:
            change = _stretch(self.around, self.there)
            if shape.rule:
                change = _as_thick(shape, change)
        line, fill, width = self.line, self.fill, self.width
        if shape.rule:  # its colour is the one inside it, and its thickness the box
            line, fill = None, line if line is not None else fill
            if fill == NONE:
                fill = None
            if width is not None:
                thicker = _thicker(shape, width)
                change = thicker if change is None else multiply(thicker, change)
                width = None
        elif shape.kind == LINE and not shape.filled:
            fill = None  # a line has no inside
            line = None if line == NONE else line
        if change is not None:
            steps = _moved(steps, multiply(multiply(whole, change), back))
        stroked, filled = shape.stroked, shape.filled
        if isinstance(line, tuple):
            before.append(" ".join(number(v) for v in line) + " RG")
            stroked = True
        elif line == NONE:
            stroked = False
        if isinstance(fill, tuple):
            before.append(" ".join(number(v) for v in fill) + " rg")
            filled = True
        elif fill == NONE:
            filled = False
        if not stroked and not filled:
            return b" ", piece.steps
        scale = abs(whole[0] * whole[3] - whole[1] * whole[2]) ** 0.5 or 1.0
        if stroked and (width is not None or not shape.stroked):
            before.append(number((width or 1.0) / scale) + " w")
        closed = paint in CLOSES
        if (stroked, filled) != (shape.stroked, shape.filled):
            odd = paint in EVEN_ODD
            if filled:
                paint = (b"B" if stroked else b"f") + (b"*" if odd else b"")
                closed = closed or not shape.stroked  # a fill is always closed: its line too
            else:
                paint = b"S"
            if closed and steps[-1][0] not in (b"h", b"re"):
                steps = [*steps, (b"h", ())]
        body = b"\n".join([*(_step(op, values) for op, values in steps), paint])
        if not before:
            return body, steps
        return b"q " + " ".join(before).encode() + b"\n" + body + b"\nQ", steps

    def to_dict(self) -> dict:
        def said(value):
            return list(value) if isinstance(value, tuple) else value

        return {
            "what": "change_shapes",
            "page": self.page,
            "indexes": list(self.indexes),
            "places": [list(box) for box in self.places],
            "remove": self.remove,
            "around": said(self.around),
            "there": said(self.there),
            "line": said(self.line),
            "fill": said(self.fill),
            "width": self.width,
            "contents": self.contents,
            "streams": [
                [xref, base64.b64encode(zlib.compress(content)).decode("ascii")]
                for xref, content in self.streams
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> ChangeShapes:
        def read(value):
            return tuple(float(v) for v in value) if isinstance(value, list) else value

        return cls(
            int(data["page"]),
            tuple(int(index) for index in data["indexes"]),
            tuple(read(box) for box in data["places"]),
            bool(data.get("remove")),
            read(data.get("around")),
            read(data.get("there")),
            read(data.get("line")),
            read(data.get("fill")),
            data.get("width"),
            data.get("contents"),
            tuple(
                (int(xref), zlib.decompress(base64.b64decode(content)))
                for xref, content in data.get("streams") or ()
            ),
        )


register_reader("change_shapes", ChangeShapes.from_dict)


def _step(op: bytes, values) -> bytes:
    return b" ".join([*(number(value).encode() for value in values), op])


def _moved(steps, matrix: Matrix):
    """The same steps with their points taken by ``matrix``."""
    out = []
    plain = abs(matrix[1]) < 1e-9 and abs(matrix[2]) < 1e-9
    for op, values in steps:
        if op == b"re":
            x, y, w, h = values
            if plain:
                x, y = _through(matrix, x, y)
                out.append((op, (x, y, w * matrix[0], h * matrix[3])))
                continue
            corners = [
                _through(matrix, *p) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))
            ]
            out.append((b"m", corners[0]))
            out += [(b"l", corner) for corner in corners[1:]]
            out.append((b"h", ()))
            continue
        flat = []
        for at in range(0, len(values), 2):
            flat += _through(matrix, values[at], values[at + 1])
        out.append((op, tuple(flat)))
    return out


def _stretch(old: Box, new: Box) -> Matrix:
    """The change (as seen) that takes box ``old`` to ``new``. What has no
    width (a line) only moves that way."""
    wide, tall = old[2] - old[0], old[3] - old[1]
    sx = (new[2] - new[0]) / wide if wide > 0.01 else 1.0
    sy = (new[3] - new[1]) / tall if tall > 0.01 else 1.0
    return (sx, 0.0, 0.0, sy, new[0] - old[0] * sx, new[1] - old[1] * sy)


def _as_thick(shape: PageShape, change: Matrix) -> Matrix:
    """That change for a line drawn as a thin box: it does not get thicker."""
    x0, y0, x1, y1 = shape.box
    sx, _b, _c, sy, e, f = change
    if shape.upright:
        middle = (x0 + x1) / 2
        return (1.0, 0.0, 0.0, sy, middle * sx + e - middle, f)
    middle = (y0 + y1) / 2
    return (sx, 0.0, 0.0, 1.0, e, middle * sy + f - middle)


def _thicker(shape: PageShape, width: float) -> Matrix:
    x0, y0, x1, y1 = shape.box
    if shape.upright:
        times, middle = width / max(x1 - x0, 0.01), (x0 + x1) / 2
        return (times, 0.0, 0.0, 1.0, middle * (1 - times), 0.0)
    times, middle = width / max(y1 - y0, 0.01), (y0 + y1) / 2
    return (1.0, 0.0, 0.0, times, 0.0, middle * (1 - times))


# ---- the orders ------------------------------------------------------------------------


def around(shapes) -> Box:
    boxes = [shape.box for shape in shapes]
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def _order(page: int, shapes, **what) -> ChangeShapes:
    shapes = sorted(shapes, key=lambda shape: shape.index)
    return ChangeShapes(
        page, tuple(one.index for one in shapes), tuple(one.box for one in shapes), **what
    )


def remove_shapes(page: int, shapes) -> ChangeShapes | None:
    return _order(page, shapes, remove=True) if shapes else None


def place_shapes(page: int, shapes, new: Box) -> ChangeShapes | None:
    """Take them all from where they are to the box ``new``. None if nothing
    changes."""
    if not shapes:
        return None
    old = around(shapes)
    if all(abs(a - b) < 0.01 for a, b in zip(old, new, strict=True)):
        return None
    return _order(page, shapes, around=old, there=new)


def paint_shapes(page: int, shapes, line=None, fill=None, width=None) -> ChangeShapes | None:
    """Draw them with another colour or thickness (None: as it is)."""
    if not shapes or (line is None and fill is None and width is None):
        return None
    return _order(page, shapes, line=line, fill=fill, width=width)


def shapes_at(shapes, x: float, y: float, reach: float) -> list[PageShape]:
    """The ones under a place, the best first: a line close to it, then the
    smallest box or drawing that holds it (the one on top, if they are the same)."""
    found = []
    for shape in shapes or ():
        x0, y0, x1, y1 = shape.edge
        if not (x0 - reach <= x <= x1 + reach and y0 - reach <= y <= y1 + reach):
            continue
        inner = shape.box
        if shape.slanted:
            if _far_from_diagonal(shape, x, y) <= reach + shape.width / 2:
                found.append((0, 0.0, -shape.index, shape))
            continue
        if shape.kind == LINE:
            off = abs(
                x - (inner[0] + inner[2]) / 2 if shape.upright else y - (inner[1] + inner[3]) / 2
            )
            found.append((0, round(off, 1), -shape.index, shape))
            continue
        area = (inner[2] - inner[0]) * (inner[3] - inner[1])
        inside = inner[0] + reach < x < inner[2] - reach and inner[1] + reach < y < inner[3] - reach
        if inside and not shape.filled:
            found.append((2, area, -shape.index, shape))
        elif inside:
            found.append((1, area, -shape.index, shape))
        else:  # on its edge
            found.append(
                (0 if shape.stroked else 1, area if not shape.stroked else 0.5, -shape.index, shape)
            )
    found.sort(key=lambda one: one[:3])
    return [one[3] for one in found]


def _far_from_diagonal(shape: PageShape, x: float, y: float) -> float:
    # (Which of the two diagonals it is does not matter to pick it.)
    x0, y0, x1, y1 = shape.box
    long = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 or 1.0
    one = abs((x - x0) * (y1 - y0) - (y - y0) * (x1 - x0)) / long
    other = abs((x - x0) * (y0 - y1) - (y - y1) * (x1 - x0)) / long
    return min(one, other)


def whole_line(shapes, one: PageShape) -> list[PageShape]:
    """A line with the pieces that go on with it: the rule of a table is
    often drawn cell by cell."""
    if one.kind != LINE or one.slanted:
        return [one]
    along, across = (1, 0) if one.upright else (0, 1)

    def middle(shape: PageShape) -> float:
        return (shape.box[across] + shape.box[across + 2]) / 2

    same = [
        shape
        for shape in shapes
        if shape.kind == LINE
        and shape.upright == one.upright
        and not shape.slanted
        and shape.color == one.color
        and abs(shape.width - one.width) < 0.1
        and abs(middle(shape) - middle(one)) < 0.2
    ]
    same.sort(key=lambda shape: shape.box[along])
    runs: list[list[PageShape]] = []
    end = 0.0
    for shape in same:
        if runs and shape.box[along] <= end + 1.0:
            runs[-1].append(shape)
            end = max(end, shape.box[along + 2])
        else:
            runs.append([shape])
            end = shape.box[along + 2]
    return next((run for run in runs if one in run), [one])


def all_joined(shapes, one: PageShape) -> list[PageShape]:
    """Everything that touches it, and what touches that: a whole table."""
    shapes = list(shapes)
    found, waiting, left = [], [one], [shape for shape in shapes if shape != one]
    while waiting:
        shape = waiting.pop()
        found.append(shape)
        x0, y0, x1, y1 = shape.edge
        near = [
            other
            for other in left
            if other.edge[0] <= x1 + 1
            and other.edge[2] >= x0 - 1
            and other.edge[1] <= y1 + 1
            and other.edge[3] >= y0 - 1
        ]
        if near:
            left = [other for other in left if other not in near]
            waiting += near
    return sorted(found, key=lambda shape: shape.index)


def shapes_within(shapes, box: Box) -> list[PageShape]:
    """The ones that are whole inside a box dragged with the mouse."""
    x0, y0, x1, y1 = box
    return [
        one
        for one in shapes or ()
        if one.box[0] >= x0 and one.box[1] >= y0 and one.box[2] <= x1 and one.box[3] <= y1
    ]
