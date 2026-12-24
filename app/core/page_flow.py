"""Moving up or down part of what a page draws («Editar texto»).

When a paragraph grows or shrinks, what lies under it makes room or closes the
gap, as in a word processor. A PDF has no lines that flow, so each drawing
order of the page's content that lies there is moved, in its place among the
others: what was drawn over something stays over it, and the text is still
read in the same order.

- a drawing, a picture or a clipping path is wrapped in two changes of the
  drawing matrix, one that undoes the other;
- text, which cannot be wrapped inside its text object, is written with a
  "rise" (``Ts``), the PDF's own way of writing above or under the line.

Places are in PDF space (y up).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.core.pdf_content import (
    IDENTITY,
    SHOW,
    ContentError,
    Matrix,
    inverse,
    matrix_text,
    multiply,
    number,
    tokens,
)

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 with y up

PAINT = (b"f", b"F", b"f*", b"S", b"s", b"B", b"B*", b"b", b"b*", b"n")
BUILD = {b"m": 2, b"l": 2, b"c": 6, b"v": 4, b"y": 4, b"re": 4, b"h": 0}

TEXT, PATH, CLIP, OBJECT, NOTHING = "text", "path", "clip", "object", "nothing"


@dataclass
class Drawn:
    """One thing drawn by the content: from ``start`` to ``end``."""

    kind: str
    start: int
    end: int
    box: Box | None  # None: it is not known where it is
    ctm: Matrix
    scale: float = 0.0  # text: page units for each unit of rise (0: not level)
    rise: float = 0.0  # text: the rise it is written with
    heights: tuple[float, ...] = ()  # a drawing: the heights of its points
    follows: bool = False  # text: it goes on where the one before it ended


@dataclass
class _State:
    ctm: Matrix = IDENTITY
    size: float = 0.0
    leading: float = 0.0
    rise: float = 0.0


def _box_of(points) -> Box:
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _at(matrix: Matrix, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = matrix
    return (x * a + y * c + e, x * b + y * d + f)


def square(matrix: Matrix, box: Box = (0.0, 0.0, 1.0, 1.0)) -> Box:
    """The box that ``box`` takes once drawn under ``matrix``."""
    x0, y0, x1, y1 = box
    return _box_of([_at(matrix, x, y) for x in (x0, x1) for y in (y0, y1)])


def drawn(data: bytes, object_box: Callable[[bytes], Box | None]) -> list[Drawn]:
    """Everything the content draws, in order. ``object_box`` says how big an
    external object (``/Name``) is, in its own space (None: not known)."""
    found: list[Drawn] = []
    stack: list[_State] = []
    state = _State()
    tm = tlm = IDENTITY
    operands: list[bytes] = []
    first = None
    path_start, points, clips = None, [], False
    follows = False

    def numbers(count: int) -> list[float]:
        if len(operands) < count:
            raise ContentError("an operator without its numbers")
        try:
            return [float(value) for value in operands[len(operands) - count :]]
        except ValueError as error:
            raise ContentError("an operator with a wrong number") from error

    for start, end, kind, op in tokens(data):
        if kind == "operand":
            first = start if first is None else first
            operands.append(op)
            continue
        begin = first if first is not None else start
        first = None
        if op in BUILD:
            if path_start is None:
                path_start, points, clips = begin, [], False
            values = numbers(BUILD[op])
            if op == b"re":
                x, y, w, h = values
                corners = ((x, y), (x + w, y), (x, y + h), (x + w, y + h))
                points += [_at(state.ctm, *corner) for corner in corners]
            else:
                points += [
                    _at(state.ctm, values[at], values[at + 1]) for at in range(0, len(values), 2)
                ]
        elif op in (b"W", b"W*"):
            clips = True
        elif op in PAINT:
            if path_start is not None and points:
                what = CLIP if clips else PATH if op != b"n" else NOTHING
                heights = tuple(sorted({round(y, 2) for _x, y in points}))
                found.append(
                    Drawn(what, path_start, end, _box_of(points), state.ctm, heights=heights)
                )
            path_start, points, clips = None, [], False
        elif op == b"q":
            stack.append(_State(**state.__dict__))
        elif op == b"Q":
            if stack:
                state = stack.pop()
        elif op == b"cm":
            state.ctm = multiply(tuple(numbers(6)), state.ctm)
        elif op == b"BT":
            tm = tlm = IDENTITY
            follows = False
        elif op == b"Tf":
            state.size = numbers(1)[0]
        elif op == b"TL":
            state.leading = numbers(1)[0]
        elif op == b"Ts":
            state.rise = numbers(1)[0]
        elif op in (b"Td", b"TD"):
            x, y = numbers(2)
            if op == b"TD":
                state.leading = -y
            tm = tlm = multiply((1, 0, 0, 1, x, y), tlm)
            follows = False
        elif op == b"Tm":
            tm = tlm = tuple(numbers(6))
            follows = False
        elif op == b"T*":
            tm = tlm = multiply((1, 0, 0, 1, 0, -state.leading), tlm)
            follows = False
        elif op in SHOW:
            if op in (b"'", b'"'):
                tm = tlm = multiply((1, 0, 0, 1, 0, -state.leading), tlm)
                follows = False
            whole = multiply(tm, state.ctm)
            level = abs(whole[2]) < 1e-3 * abs(whole[3] or 1) and whole[3] != 0
            x, y = _at(whole, 0, state.rise)
            # How far it reaches to the right is not known here: whoever asks
            # looks at the letters. It is on this line, from here on.
            size = abs(state.size * whole[3])
            box = (x, y - 0.25 * size, x, y + 0.75 * size)
            scale = whole[3] if level else 0.0
            found.append(
                Drawn(TEXT, begin, end, box, state.ctm, scale, state.rise, follows=follows)
            )
            follows = True
        elif op == b"Do":
            own = object_box(operands[-1]) if operands else None
            box = square(state.ctm, own) if own is not None else None
            found.append(Drawn(OBJECT, begin, end, box, state.ctm))
        elif op == b"BI":
            found.append(Drawn(OBJECT, begin, end, square(state.ctm), state.ctm))
        elif op == b"sh":
            found.append(Drawn(OBJECT, begin, end, None, state.ctm))
        operands = []
    return found


Under = tuple[str, Box, int]  # what kind of drawing, where, and which of the ones like it


def _like(thing: Drawn, kind: str, box: Box) -> bool:
    """The same drawing, also if its bottom was taken lower since."""
    return (
        thing.kind == kind
        and thing.box is not None
        and all(abs(thing.box[at] - box[at]) <= 0.3 for at in (0, 2, 3))
    )


def covering(things: list[Drawn], places: list[tuple[float, float]]) -> int:
    """Where the last drawing or picture over any of these places ends."""
    end = 0
    for thing in things:
        box = thing.box
        if (
            thing.kind in (PATH, OBJECT)
            and box is not None
            and box[3] - box[1] > 3
            and any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in places)
        ):
            end = thing.end
    return end


def background(things: list[Drawn], place: tuple[float, float]) -> Under | None:
    """The last drawing or picture that lies under the text that starts at
    (or just before) ``place``: a new text written before it would be hidden."""
    best, under = None, None
    last: Drawn | None = None
    x, y = place[0] + 0.5, place[1] + 0.5
    for thing in things:
        if thing.kind != TEXT:
            box = thing.box
            covers = box is not None and box[0] <= x <= box[2] and box[1] <= y <= box[3]
            if thing.kind in (PATH, OBJECT) and covers and box[3] - box[1] > 3:
                last = thing
            continue
        left, low, _x1, high = thing.box
        base = low + 0.25 * (high - low)
        if abs(base - place[1]) > max(0.5, 0.3 * (high - low)) or left > place[0] + 0.5:
            continue
        if best is None or left >= best - 0.01:
            best, under = left, last
    if best is None:
        under = last
    if under is None:
        return None
    count = 0
    for thing in things:
        count += _like(thing, under.kind, under.box)
        if thing is under:
            break
    return under.kind, under.box, count


def end_of(things: list[Drawn], under: Under | None) -> int:
    """Where that drawing ends in the content (0 if there is none)."""
    if under is None:
        return 0
    kind, box, count = under
    end = 0
    for thing in things:
        if count and _like(thing, kind, box):
            count, end = count - 1, thing.end
    return end


def object_boxes(doc, page) -> Callable[[bytes], Box | None]:
    """How big each picture and drawing kept apart in the page's resources is."""
    boxes: dict[bytes, Box] = {}
    for item in page.get_images(full=True):
        if item[-1] == 0 and item[7]:
            boxes[b"/" + item[7].encode("latin-1", "replace")] = (0.0, 0.0, 1.0, 1.0)
    for xref, name, referencer, _box in page.get_xobjects():
        if referencer == 0 and name:
            matrix, box = IDENTITY, None
            kind, value = doc.xref_get_key(xref, "BBox")
            if kind == "array":
                box = tuple(float(v) for v in value.strip("[]").split())
            kind, value = doc.xref_get_key(xref, "Matrix")
            if kind == "array":
                matrix = tuple(float(v) for v in value.strip("[]").split())
            if box is not None and len(box) == 4 and len(matrix) == 6:
                boxes[b"/" + name.encode("latin-1", "replace")] = square(matrix, box)
    return boxes.get


def longer(thing: Drawn, down: float) -> Matrix | None:
    """The change that takes the bottom of a plain drawing (a rule, a box)
    ``down`` points lower and leaves its top where it is. None if it is not
    that plain: what it has in between would change too."""
    if thing.box is None or not thing.heights:
        return None
    _x0, low, _x1, high = thing.box
    if high - low < 1 or any(low + 1.5 < y < high - 1.5 for y in thing.heights):
        return None
    grow = (high - low + down) / (high - low)
    return (1, 0, 0, grow, 0, high - high * grow)


def rewritten(
    data: bytes,
    moves: list[tuple[Drawn, float]],
    gone: list[Drawn] = (),
    changed: list[tuple[Drawn, Matrix]] = (),
) -> bytes:
    """The content with each thing of ``moves`` that much higher (in points),
    without the ones in ``gone`` (drawings, not text) and with those of
    ``changed`` drawn under another matrix."""
    changes: list[tuple[int, int, bytes]] = []
    for thing in gone:
        changes.append((thing.start, thing.end, b" "))
    pushed = [(thing, up, (1, 0, 0, 1, 0, up)) for thing, up in moves]
    pushed += [(thing, 0.0, matrix) for thing, matrix in changed]
    for thing, up, matrix in pushed:
        middle = data[thing.start : thing.end]
        if thing.kind == TEXT:
            if not thing.scale:
                raise ContentError("text that is not level cannot be moved")
            before = f"{number(thing.rise + up / thing.scale)} Ts "
            after = f" {number(thing.rise)} Ts"
        else:
            there = multiply(multiply(thing.ctm, matrix), inverse(thing.ctm))
            before = matrix_text(there) + " cm "
            after = " " + matrix_text(inverse(there)) + " cm"
        changes.append((thing.start, thing.end, before.encode() + middle + after.encode()))
    out, at = [], 0
    for start, end, new in sorted(changes, key=lambda change: change[0]):
        if start < at:
            raise ContentError("two changes in the same place")
        out += [data[at:start], b"\n", new, b"\n"]
        at = end
    out.append(data[at:])
    return b"".join(out)
