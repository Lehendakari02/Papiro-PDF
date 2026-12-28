"""Reading the drawing orders of a page (its "content stream"), as far as
needed to put new text in the right place among them (task 6.1).

Where text is in the content decides the order in which programs read it:
search, selection, copying and screen readers. Text added at the end of a
page is read after everything else on it, so a corrected word would be
found apart from its sentence. ``insertion_point`` finds, after the text
that comes before it, a place where new text can go without changing how
the rest is drawn.

Only what is needed is followed: the graphics state (``q``, ``Q``, ``cm``),
text objects (``BT``, ``ET``), text positioning and the operators that show
text. Pictures written inside the content (``BI`` … ``ID`` … ``EI``) are
skipped whole.
"""

import re
from dataclasses import dataclass

Matrix = tuple[float, float, float, float, float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

_WHITE = b" \t\r\n\f\x00"
_DELIMITERS = b"()<>[]{}/%"
SHOW = (b"Tj", b"TJ", b"'", b'"')
MOVES = (b"Td", b"TD", b"Tm", b"T*")


class ContentError(Exception):
    """The content cannot be followed (it is damaged or unusual)."""


def multiply(one: Matrix, other: Matrix) -> Matrix:
    """``one`` then ``other`` (PDF order: a point is a row vector)."""
    a, b, c, d, e, f = one
    g, h, i, j, k, m = other
    return (
        a * g + b * i,
        a * h + b * j,
        c * g + d * i,
        c * h + d * j,
        e * g + f * i + k,
        e * h + f * j + m,
    )


def inverse(matrix: Matrix) -> Matrix:
    a, b, c, d, e, f = matrix
    det = a * d - b * c
    if abs(det) < 1e-12:
        raise ContentError("a drawing scale of zero")
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    return (ia, ib, ic, id_, -(e * ia + f * ic), -(e * ib + f * id_))


def tokens(data: bytes):
    """(start, end, kind, value) for each piece of the content. ``kind`` is
    "op" for operators and "operand" for everything else."""
    at, size = 0, len(data)
    while at < size:
        byte = data[at]
        if byte in _WHITE:
            at += 1
            continue
        if byte == ord("%"):
            while at < size and data[at] not in b"\r\n":
                at += 1
            continue
        start = at
        if byte == ord("("):
            at = _string_end(data, at)
            yield start, at, "operand", data[start:at]
        elif data.startswith(b"<<", at):
            at = _dict_end(data, at)
            yield start, at, "operand", data[start:at]
        elif byte == ord("<"):
            end = data.find(b">", at)
            if end < 0:
                raise ContentError("a hex string without end")
            at = end + 1
            yield start, at, "operand", data[start:at]
        elif byte == ord("["):
            at = _array_end(data, at)
            yield start, at, "operand", data[start:at]
        elif byte == ord("/"):
            at += 1
            while at < size and data[at] not in _WHITE and data[at] not in _DELIMITERS:
                at += 1
            yield start, at, "operand", data[start:at]
        elif byte in b")>]}":
            raise ContentError("a closing bracket without opening")
        else:
            while at < size and data[at] not in _WHITE and data[at] not in _DELIMITERS:
                at += 1
            word = data[start:at]
            if not word:
                raise ContentError("an empty token")
            if _is_number(word) or word in (b"true", b"false", b"null"):
                yield start, at, "operand", word
            elif word == b"BI":
                at = _inline_image_end(data, at)
                yield start, at, "op", b"BI"
            else:
                yield start, at, "op", word


def _is_number(word: bytes) -> bool:
    try:
        float(word)
    except ValueError:
        return False
    return True


def _string_end(data: bytes, at: int) -> int:
    depth, at = 0, at
    size = len(data)
    while at < size:
        byte = data[at]
        if byte == ord("\\"):
            at += 2
            continue
        if byte == ord("("):
            depth += 1
        elif byte == ord(")"):
            depth -= 1
            if depth == 0:
                return at + 1
        at += 1
    raise ContentError("a string without end")


def _dict_end(data: bytes, at: int) -> int:
    depth, size = 0, len(data)
    while at < size:
        if data.startswith(b"<<", at):
            depth += 1
            at += 2
        elif data.startswith(b">>", at):
            depth -= 1
            at += 2
            if depth == 0:
                return at
        elif data[at] == ord("("):
            at = _string_end(data, at)
        elif data[at] == ord("<"):  # a hex string: its ">" may touch the ">>"
            end = data.find(b">", at)
            if end < 0:
                break
            at = end + 1
        else:
            at += 1
    raise ContentError("a dictionary without end")


def _array_end(data: bytes, at: int) -> int:
    depth, size = 0, len(data)
    while at < size:
        byte = data[at]
        if byte == ord("("):
            at = _string_end(data, at)
            continue
        if byte == ord("["):
            depth += 1
        elif byte == ord("]"):
            depth -= 1
            if depth == 0:
                return at + 1
        at += 1
    raise ContentError("an array without end")


def _inline_image_end(data: bytes, at: int) -> int:
    found = data.find(b"ID", at)
    if found < 0:
        raise ContentError("a picture without data")
    at = found + 3
    size = len(data)
    while True:
        found = data.find(b"EI", at)
        if found < 0:
            raise ContentError("a picture without end")
        before_ok = found > 0 and data[found - 1] in _WHITE
        after = found + 2
        after_ok = after >= size or data[after] in _WHITE or data[after] in _DELIMITERS
        if before_ok and after_ok:
            return after
        at = found + 2


def _numbers(operands: list[bytes], count: int) -> list[float]:
    found = operands[-count:] if count else []
    if len(found) != count:
        raise ContentError("an operator without its numbers")
    try:
        return [float(value) for value in found]
    except ValueError as error:
        raise ContentError("an operator with a wrong number") from error


@dataclass
class Shown:
    """One operator that shows text."""

    start: int  # where the operator and its operands begin in the content
    end: int  # just after the operator
    origin: tuple[float, float] | None  # where its first letter starts (PDF space)
    size: float  # font size times the scaling of the drawing


@dataclass
class Place:
    """Where new text can go: ``at`` (a position in the content), what to
    write before and after it, and the drawing matrix in force there."""

    at: int
    ctm: Matrix
    in_text: bool  # inside a text object: it is closed and opened again
    line_matrix: Matrix


@dataclass
class _State:
    ctm: Matrix = IDENTITY
    size: float = 0.0
    leading: float = 0.0
    scaling: float = 1.0
    rise: float = 0.0
    render: int = 0


def read(data: bytes) -> tuple[list[Shown], list]:
    """The operators that show text, and every operator with the state at it:
    (start, end, name, ctm, in_text, line matrix, tagged pieces open since the
    text object began, render mode)."""
    shown: list[Shown] = []
    ops: list = []
    stack: list[_State] = []
    state = _State()
    in_text = False
    tm = tlm = IDENTITY
    tm_known = True
    marked = 0  # tagged pieces (BDC, BMC) opened inside the text object
    operands: list[bytes] = []
    first_operand = None
    for start, end, kind, value in tokens(data):
        if kind == "operand":
            if first_operand is None:
                first_operand = start
            operands.append(value)
            continue
        op_start = first_operand if first_operand is not None else start
        first_operand = None
        ops.append((op_start, end, value, state.ctm, in_text, tlm, marked, state.render))
        if value in (b"BDC", b"BMC") and in_text:
            marked += 1
        elif value == b"EMC" and in_text and marked:
            marked -= 1
        if value == b"q":
            stack.append(_State(**state.__dict__))
        elif value == b"Q":
            if stack:
                state = stack.pop()
        elif value == b"cm":
            state.ctm = multiply(tuple(_numbers(operands, 6)), state.ctm)
        elif value == b"BT":
            in_text, tm, tlm, tm_known, marked = True, IDENTITY, IDENTITY, True, 0
        elif value == b"ET":
            in_text = False
        elif value == b"Tf":
            state.size = _numbers(operands, 1)[0]
        elif value == b"TL":
            state.leading = _numbers(operands, 1)[0]
        elif value == b"Tz":
            state.scaling = _numbers(operands, 1)[0] / 100
        elif value == b"Ts":
            state.rise = _numbers(operands, 1)[0]
        elif value == b"Tr":
            state.render = int(_numbers(operands, 1)[0])
        elif value in (b"Td", b"TD"):
            tx, ty = _numbers(operands, 2)
            if value == b"TD":
                state.leading = -ty
            tlm = multiply((1, 0, 0, 1, tx, ty), tlm)
            tm, tm_known = tlm, True
        elif value == b"Tm":
            tlm = tm = tuple(_numbers(operands, 6))
            tm_known = True
        elif value == b"T*":
            tlm = multiply((1, 0, 0, 1, 0, -state.leading), tlm)
            tm, tm_known = tlm, True
        elif value in SHOW:
            if value in (b"'", b'"'):
                tlm = multiply((1, 0, 0, 1, 0, -state.leading), tlm)
                tm, tm_known = tlm, True
            origin = None
            if tm_known:
                shift = 0.0
                if value == b"TJ" and operands:
                    inside = operands[-1][1:].lstrip()
                    number = inside.split(b"<")[0].split(b"(")[0].split()
                    if number and _is_number(number[0]):
                        shift = -float(number[0]) / 1000 * state.size * state.scaling
                point = multiply((1, 0, 0, 1, shift, state.rise), multiply(tm, state.ctm))
                origin = (point[4], point[5])
            scale = multiply(tm, state.ctm)
            size = state.size * (abs(scale[3]) or 1)
            shown.append(Shown(op_start, end, origin, size))
            tm_known = False  # the letters moved it by their widths
        operands = []
    return shown, ops


def insertion_point(data: bytes, after: tuple[float, float] | None, beyond: int = 0) -> Place:
    """Where to put new text so that it is read right after the letter that
    starts at ``after`` (PDF space; None: at the very start).

    It goes after that operator, at the first place where nothing else
    depends on where the letters left the pen: before the next positioning
    of a line, or after the end of the text object. Never before ``beyond``
    (a position in the content): what is drawn until there, such as a coloured
    background, would hide it."""
    shown, ops = read(data)
    if after is None:
        if beyond:
            return _place_from(ops, beyond, len(data))
        return Place(0, IDENTITY, False, IDENTITY)
    # The operator that shows that letter: on its line, the nearest one that
    # starts before it (or at it).
    best = None
    for item in shown:
        if item.origin is None:
            continue
        ox, oy = item.origin
        tolerance = max(0.5, 0.3 * abs(item.size))
        if abs(oy - after[1]) > tolerance or ox > after[0] + 0.5:
            continue
        if best is None or ox >= best.origin[0] - 0.01:
            best = item
    if best is None:
        raise ContentError("the text before is not in the page's own content")
    return _place_from(ops, max(best.end, beyond), len(data))


def _place_from(ops: list, first: int, size: int) -> Place:
    """The first place from ``first`` on where new text can go."""
    for op_start, end, name, ctm, in_text, line_matrix, marked, render in ops:
        if op_start < first:
            continue
        if name == b"ET":
            return Place(end, ctm, False, IDENTITY)
        # Not inside a tagged piece opened in the text object (it would be
        # cut in two), nor while letters are making a clipping path.
        if in_text and name in MOVES and render < 4 and not marked:
            return Place(op_start, ctm, True, line_matrix)
        if not in_text:
            return Place(op_start, ctm, False, IDENTITY)
    return Place(size, IDENTITY, False, IDENTITY)


def number(value: float) -> str:
    text = f"{value:.5f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def matrix_text(matrix: Matrix) -> str:
    return " ".join(number(value) for value in matrix)


def splice(data: bytes, place: Place, text: bytes) -> bytes:
    """The content with ``text`` (drawing orders in PDF space, balanced)
    put at ``place``."""
    parts = []
    if place.in_text:
        parts.append(b"ET\n")
    parts.append(b"q\n")
    if place.ctm != IDENTITY:
        parts.append(matrix_text(inverse(place.ctm)).encode() + b" cm\n")
    parts.append(text)
    parts.append(b"Q\n")
    if place.in_text:
        parts.append(b"BT\n" + matrix_text(place.line_matrix).encode() + b" Tm\n")
    middle = b"".join(parts)
    before, after = data[: place.at], data[place.at :]
    return before + b"\n" + middle + after


def strings_apart(data: bytes) -> bytes:
    """The same drawing with each string of a ``TJ`` shown on its own:
    ``[(DNI )-20(123)] TJ`` becomes ``(DNI )Tj [-20]TJ (123)Tj``.

    When MuPDF takes out letters from the middle of a string that is in an
    array, it forgets the width of the first one, and what comes after moves
    that much to the left. In a ``Tj`` it does not.
    """
    pieces, last = [], 0
    array = None  # (where it is, what it says), if it is the operand just before
    for start, end, kind, value in tokens(data):
        if kind == "operand":
            array = (start, value) if value.startswith(b"[") else None
            continue
        if value == b"TJ" and array is not None:
            alone, numbers = [], []
            for _start, _end, _kind, one in tokens(array[1][1:-1]):
                if one[:1] in (b"(", b"<"):
                    if numbers:
                        alone.append(b"[" + b" ".join(numbers) + b"]TJ")
                        numbers = []
                    alone.append(one + b"Tj")
                else:
                    numbers.append(one)
            if numbers:
                alone.append(b"[" + b" ".join(numbers) + b"]TJ")
            pieces += [data[last : array[0]], b" ".join(alone)]
            last = end
        array = None
    return b"".join(pieces) + data[last:]


def letters_apart(data: bytes, letter_bytes: dict[bytes, int], rows=None) -> bytes:
    """The same drawing with each letter of a ``Tj`` shown on its own:
    ``(DNI)Tj`` becomes ``(D)Tj (N)Tj (I)Tj``.

    When a single letter in the middle of a string is taken out, MuPDF also
    forgets its width, and what comes after moves to the left. It does not
    when the letter is the first of its string.

    ``letter_bytes``: how many bytes a letter takes in each font, by the name
    it has here; a string of any other font is left as it is. ``rows``: if
    given, only the text written along these heights ((from, to), …, in PDF
    space) is changed, to keep the page as small as it was."""
    _shown, ops = read(data)
    where = {end: (multiply(line, ctm)) for _s, end, _n, ctm, _t, line, _m, _r in ops}
    pieces, last = [], 0
    font, fonts = 0, []
    operands: list[tuple[int, bytes]] = []
    for start, end, kind, value in tokens(data):
        if kind == "operand":
            operands.append((start, value))
            continue
        if value == b"q":
            fonts.append(font)
        elif value == b"Q" and fonts:
            font = fonts.pop()
        elif value == b"Tf" and len(operands) >= 2:
            font = letter_bytes.get(operands[-2][1][1:], 0)
        elif value == b"Tj" and operands and font:
            at, text = operands[-1]
            letters = _string_bytes(text)
            if len(letters) > font and not len(letters) % font and _along(where.get(end), rows):
                pieces.append(data[last:at])
                for first in range(0, len(letters), font):
                    pieces.append(b"<" + letters[first : first + font].hex().encode() + b">Tj ")
                last = end
        operands = []
    return b"".join(pieces) + data[last:]


def _along(matrix: Matrix | None, rows) -> bool:
    if rows is None or matrix is None:
        return True
    if abs(matrix[1]) > 0.001 or abs(matrix[2]) > 0.001:
        return True  # not a level line: its height says nothing
    return any(low <= matrix[5] <= high for low, high in rows)


_ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}


def _string_bytes(text: bytes) -> bytes:
    """What a string of the content holds (ISO 32000-1, 7.3.4)."""
    if text[:1] == b"<":
        digits = b"".join(text[1:-1].split())
        try:
            return bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode("ascii"))
        except ValueError as error:  # (a wrong letter is also a UnicodeDecodeError)
            raise ContentError("a wrong hex string") from error
    inside = text[1:-1].replace(b"\r\n", b"\n").replace(b"\r", b"\n")

    def plain(match) -> bytes:
        said = match.group(1)
        if said[:1] in b"01234567":
            return bytes([int(said, 8) & 255])
        return b"" if said == b"\n" else _ESCAPES.get(said, said)

    return re.sub(rb"\\([0-7]{1,3}|.)", plain, inside, flags=re.DOTALL)
