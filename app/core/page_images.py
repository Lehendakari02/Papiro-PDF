"""Las imágenes del propio documento (task E6): move, resize, turn, crop, take
away or swap a picture that is part of a page (a logo, a photo, a scanned page).

A page draws a picture with an order ``/Name Do`` in its content, under a
drawing matrix that says where it goes. Here the order itself is changed, in
its place among the others, so whatever was drawn over the picture stays over
it:
- moving, resizing, turning or mirroring wraps the order in ``q … cm … Q``
  with the change;
- cropping draws it through a window (a clipping path), as Word does: the
  whole picture stays in the file, and cropping again can bring it back;
- taking it away removes the order (the picture stays in the file only while
  Deshacer can bring it back: saving drops what no page draws);
- swapping draws another picture in the same place, upright and inside the
  same box, keeping its proportions;
- to the front or to the back takes the order to the end of the content, or
  to its beginning.

Word and LibreOffice draw every picture through a window of its size. Moved
under it, it would be cut or not seen at all: then the order leaves the piece
of content (``q … Q``) that has the window, and takes with it the window (moved
as the picture) and the colours and effects set there. A window that shows the
picture whole in its new place, such as the one browsers put round the whole
page, is left alone.

Only pictures drawn by the page's own content are offered. One inside a
drawing of its own (a form XObject) or written inside the content
(``BI``…``EI``) is left as it is.

Boxes are given as seen on the page (turned if the page is turned), like the
rest of what the window sends. Before changing, the order keeps a copy of the
page's content as it was, so Deshacer puts back exactly that, also when the
PDF has been saved since (saving drops the content nothing uses any more).
"""

from __future__ import annotations

import base64
import zlib
from dataclasses import dataclass, replace

from app.core import pdf_content
from app.core.commands import CommandError, register_reader
from app.core.pdf_content import Matrix, inverse, matrix_text, multiply

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 as seen (y down)
SMALLEST = 4.0  # points: a picture is never made smaller than this


@dataclass(frozen=True)
class PageImage:
    """A picture drawn by a page: the ``index``-th one in its content."""

    index: int
    xref: int
    box: Box  # as seen on the page (the part that is not cropped)
    pixels: tuple[int, int]  # width and height of the picture itself
    whole: Box = ()  # with what is cropped, if something is


@dataclass(frozen=True)
class _Window:
    """A clipping path in force."""

    level: int  # how many ``q`` were open when it was made
    path: bytes  # its orders, up to the last point
    rule: bytes  # W or W*
    ctm: Matrix
    box: Box  # in PDF space


@dataclass(frozen=True)
class _Drawn:
    start: int  # where ``/Name Do`` begins in the content
    end: int
    xref: int
    ctm: Matrix  # unit square of the picture to PDF space
    name: bytes
    windows: tuple[_Window, ...] = ()
    given: tuple[tuple[int, bytes], ...] = ()  # (level, order): colours and effects
    ends: tuple[tuple[int, Matrix], ...] = ()  # each open ``q``: where it closes, and the matrix


def _contents(doc, page) -> bytes:
    parts = []
    for xref in page.get_contents():
        parts.append(doc.xref_stream(xref) or b"")
    return b"\n".join(parts)


def _to_seen(page) -> Matrix:
    """PDF space (y up) to the page as seen (turned, y down)."""
    return multiply(tuple(page.transformation_matrix), tuple(page.rotation_matrix))


def _box_of(ctm: Matrix, seen: Matrix) -> Box:
    whole = multiply(ctm, seen)
    corners = [
        (u * whole[0] + v * whole[2] + whole[4], u * whole[1] + v * whole[3] + whole[5])
        for u, v in ((0, 0), (1, 0), (0, 1), (1, 1))
    ]
    xs, ys = [x for x, _ in corners], [y for _, y in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def _drawn(doc, page) -> list[_Drawn]:
    names = {}
    sizes = {}
    for item in page.get_images(full=True):
        xref, width, height, name, referencer = item[0], item[2], item[3], item[7], item[-1]
        if referencer == 0 and name:
            names[b"/" + name.encode("latin-1", "replace")] = xref
            sizes[xref] = (int(width), int(height))
    if not names:
        return []
    try:
        found = _walk(_contents(doc, page), names)
    except pdf_content.ContentError:
        return []
    return found


_PATH = (b"m", b"l", b"c", b"v", b"y", b"h", b"re")
_LOOK = (b"gs", b"g", b"rg", b"k", b"cs", b"sc", b"scn", b"ri")


def _walk(data: bytes, names: dict[bytes, int]) -> list[_Drawn]:
    """Every picture the content draws, with the windows it is seen through."""
    _shown, ops = pdf_content.read(data)
    found: list[_Drawn] = []
    opens: list[dict] = []  # the ``q`` open now
    windows: list[_Window] = []
    given: list[tuple[int, bytes]] = []
    path: list[tuple[int, int, bytes]] = []  # the path being made
    clips = b""
    waiting = []  # (picture, the ``q`` open there), to know where each one closes
    for start, end, op, ctm, *_rest in ops:
        if op == b"q":
            opens.append({"ctm": ctm, "kept": (list(windows), list(given)), "end": len(data)})
        elif op == b"Q" and opens:
            last = opens.pop()
            last["end"] = end
            windows, given = last["kept"]
        elif op in _PATH:
            path.append((start, end, op))
        elif op in (b"W", b"W*"):
            clips = op
        elif op in _LOOK:
            given.append((len(opens), data[start:end]))
        elif op == b"Do":
            words = data[start:end].split()
            if len(words) == 2 and words[0] in names:
                drawn = _Drawn(
                    start, end, names[words[0]], ctm, words[0], tuple(windows), tuple(given)
                )
                waiting.append((drawn, tuple(opens)))
        elif path and op not in (b"BMC", b"BDC", b"EMC", b"cm", b"w", b"J", b"j", b"M", b"d", b"i"):
            if clips:  # the path was a window too
                orders = data[path[0][0] : path[-1][1]]
                box = _path_box(data, path, ctm)
                if box is not None:
                    windows.append(_Window(len(opens), orders, clips, ctm, box))
            path, clips = [], b""
    for drawn, levels in waiting:
        found.append(replace(drawn, ends=tuple((one["end"], one["ctm"]) for one in levels)))
    return found


_FILLS = (b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*")


def _behind(data: bytes, target: _Drawn, page: Box) -> tuple[int, Matrix]:
    """Where the back of the page is: after a colour or a picture that fills
    it whole (behind that it would not be seen)."""
    _shown, ops = pdf_content.read(data)
    place, path = (0, pdf_content.IDENTITY), []
    area = (page[2] - page[0]) * (page[3] - page[1])

    def fills(box: Box | None) -> bool:
        if box is None:
            return False
        wide = min(box[2], page[2]) - max(box[0], page[0])
        tall = min(box[3], page[3]) - max(box[1], page[1])
        return wide > 0 and tall > 0 and wide * tall > 0.9 * area

    for start, end, op, ctm, *_rest in ops:
        if op in pdf_content.SHOW or start >= target.start:
            break
        if op in _PATH:
            path.append((start, end, op))
        elif op in _FILLS:
            if not fills(_path_box(data, path, ctm)):
                break
            place, path = (end, ctm), []
        elif op == b"Do":
            if not fills(_box_of(ctm, pdf_content.IDENTITY)):
                break
            place = (end, ctm)
        elif op in (b"n", b"S", b"s"):
            path = []
    return place


def _path_box(data: bytes, path, ctm: Matrix) -> Box | None:
    points = []
    for start, end, op in path:
        try:
            values = [float(word) for word in data[start:end].split()[:-1]]
        except ValueError:
            return None
        if op == b"re" and len(values) == 4:
            x, y, w, h = values
            points += [(x, y), (x + w, y), (x, y + h), (x + w, y + h)]
        else:
            points += list(zip(values[::2], values[1::2], strict=False))
    if not points:
        return None
    a, b, c, d, e, f = ctm
    xs = [x * a + y * c + e for x, y in points]
    ys = [x * b + y * d + f for x, y in points]
    return (min(xs), min(ys), max(xs), max(ys))


SLACK = 0.75  # points: a window this much smaller than the picture is not a crop


def _within(box: Box, window: Box, slack: float = SLACK) -> bool:
    return (
        box[0] >= window[0] - slack
        and box[1] >= window[1] - slack
        and box[2] <= window[2] + slack
        and box[3] <= window[3] + slack
    )


def _seen_part(drawn: _Drawn) -> Box:
    """The part of a picture its windows let see (PDF space)."""
    box = whole = _box_of(drawn.ctm, pdf_content.IDENTITY)
    for window in drawn.windows:
        if not _within(whole, window.box):
            box = (
                max(box[0], window.box[0]),
                max(box[1], window.box[1]),
                min(box[2], window.box[2]),
                min(box[3], window.box[3]),
            )
    return box if box[2] - box[0] > 0.5 and box[3] - box[1] > 0.5 else whole


def _shown_box(drawn: _Drawn, seen: Matrix) -> Box:
    return _box_through(_seen_part(drawn), seen)


def _box_through(box: Box, matrix: Matrix) -> Box:
    x0, y0, x1, y1 = box
    return _box_of((x1 - x0, 0.0, 0.0, y1 - y0, x0, y0), matrix)


def page_images(doc, number: int) -> list[PageImage]:
    """The pictures that page ``number`` draws by itself, in drawing order."""
    if not 0 <= number < doc.page_count:
        return []
    page = doc[number]
    seen = _to_seen(page)
    sizes = {item[0]: (int(item[2]), int(item[3])) for item in page.get_images(full=True)}
    found = []
    for index, drawn in enumerate(_drawn(doc, page)):
        whole, box = _box_of(drawn.ctm, seen), _shown_box(drawn, seen)
        cropped = not _within(whole, box)
        found.append(
            PageImage(
                index,
                drawn.xref,
                box if cropped else whole,
                sizes.get(drawn.xref, (0, 0)),
                whole if cropped else (),
            )
        )
    return found


def _box_matrix(box: Box) -> Matrix:
    """The unit square onto ``box`` (seen), the picture upright."""
    x0, y0, x1, y1 = box
    return (x1 - x0, 0.0, 0.0, -(y1 - y0), x0, y1)


def _box_to_box(old: Box, new: Box) -> Matrix:
    """The change (seen) that takes box ``old`` to ``new``."""
    sx = (new[2] - new[0]) / max(old[2] - old[0], 1e-6)
    sy = (new[3] - new[1]) / max(old[3] - old[1], 1e-6)
    return (sx, 0.0, 0.0, sy, new[0] - old[0] * sx, new[1] - old[1] * sy)


def fitted(box: Box, pixels: tuple[int, int]) -> Box:
    """A picture of ``pixels`` inside ``box``, centred, keeping its proportions."""
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    ratio = pixels[0] / pixels[1] if pixels[0] > 0 and pixels[1] > 0 else width / height
    if width / height > ratio:
        new_width = height * ratio
        return (x0 + (width - new_width) / 2, y0, x0 + (width + new_width) / 2, y1)
    new_height = width / ratio
    return (x0, y0 + (height - new_height) / 2, x1, y0 + (height + new_height) / 2)


MOVE, REMOVE, SWAP, TURN, CROP = "move", "remove", "swap", "turn", "crop"
FRONT, BACK = "front", "back"
RIGHT, LEFT, MIRROR, UPSIDE = "right", "left", "mirror", "upside"


@dataclass(frozen=True)
class ChangeImage:
    """Move, resize (``box``), turn or mirror (``change``, as seen), crop
    (``box``: what is still seen), take to the front or to the back, take away
    or swap (``picture``, the file's bytes) the ``index``-th picture of a
    page. ``contents`` keeps the page's
    /Contents as the PDF wrote it before (None until prepared), ``streams``
    what each of its parts said (number of the object, content) and ``name``
    how the page calls the picture (its number changes if the page is ever
    put back from a copy)."""

    page: int
    index: int
    xref: int
    how: str
    box: Box | None = None
    picture: bytes = b""
    contents: str | None = None
    streams: tuple[tuple[int, bytes], ...] | None = None  # None: an order of an older version
    name: str = ""
    change: Matrix | None = None

    def pages(self) -> list[int]:
        return [self.page]

    def prepared(self, doc) -> ChangeImage:
        if self.contents is not None:
            return self
        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"no page {self.page}")
        page = doc[self.page]
        _kind, value = doc.xref_get_key(page.xref, "Contents")
        drawn = _drawn(doc, page)
        known = 0 <= self.index < len(drawn) and drawn[self.index].xref == self.xref
        return replace(
            self,
            contents=value,
            streams=tuple((xref, doc.xref_stream(xref) or b"") for xref in page.get_contents()),
            name=drawn[self.index].name.decode("latin-1") if known else "",
        )

    def apply(self, doc) -> list[int]:
        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"no page {self.page}")
        page = doc[self.page]
        drawn = _drawn(doc, page)
        target = drawn[self.index] if 0 <= self.index < len(drawn) else None
        if target is None or (
            target.xref != self.xref and target.name.decode("latin-1") != self.name
        ):
            raise CommandError("the picture is not there any more")
        data = _contents(doc, page)
        seen = _to_seen(page)
        try:
            if self.how == REMOVE:
                middle = b""
            elif self.how in (MOVE, TURN, CROP, FRONT, BACK):
                new = self._drawn_again(
                    data, target, seen, _box_through(tuple(page.rect), inverse(seen))
                )
                self._write(doc, page, new)
                return [self.page]
            elif self.how == SWAP:
                middle = self._swap(doc, page, target, seen)
            else:
                raise CommandError(f"unknown change of a picture: {self.how}")
        except pdf_content.ContentError as error:
            raise CommandError(f"cannot change the picture: {error}") from error
        self._write(doc, page, data[: target.start] + middle + data[target.end :])
        return [self.page]

    @staticmethod
    def _write(doc, page, data: bytes) -> None:
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, data)
        doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")

    def _drawn_again(self, data: bytes, target: _Drawn, seen: Matrix, page: Box) -> bytes:
        """The content with the picture drawn where, and how, it is asked."""
        change = pdf_content.IDENTITY  # in PDF space
        crop = None
        if self.how == MOVE:
            if self.box is None:
                raise CommandError("no place to move the picture to")
            old = _shown_box(target, seen)
            change = multiply(multiply(seen, _box_to_box(old, self.box)), inverse(seen))
        elif self.how == TURN:
            if self.change is None:
                raise CommandError("no turn for the picture")
            change = multiply(multiply(seen, self.change), inverse(seen))
        elif self.how == CROP:
            if self.box is None:
                raise CommandError("no place to crop the picture to")
            crop = _box_through(self.box, inverse(seen))
        whole = _box_of(target.ctm, pdf_content.IDENTITY)
        there = _box_of(multiply(target.ctm, change), pdf_content.IDENTITY)
        # The windows that would cut it now, and the ones it is cropped with.
        cutting = [one for one in target.windows if not _within(there, one.box)]
        crops = [one for one in target.windows if not _within(whole, one.box)]
        level = min((one.level for one in (*cutting, *crops)), default=None)
        if level is None and self.how not in (FRONT, BACK):
            level = len(target.ends) + 1  # it can stay where it is
        elif self.how in (FRONT, BACK) or level == 0:
            level = 0
        given = b"".join(
            b" " + order for where, order in target.given if where >= level or level == 0
        )
        drawing = [b"q "]
        if level > len(target.ends):
            at, now = target.start, target.ctm
        elif level == 0:
            at, now = len(data), pdf_content.IDENTITY
            if self.how == BACK:
                at, now = _behind(data, target, page)
        else:
            at, now = target.ends[level - 1]
        base = inverse(now)
        if level <= len(target.ends):
            drawing.append(given + b" ")
        if crop is not None:
            x0, y0, x1, y1 = crop
            box = " ".join(pdf_content.number(v) for v in (x0, y0, x1 - x0, y1 - y0))
            drawing.append(matrix_text(base).encode() + b" cm " + box.encode() + b" re W n ")
            base = pdf_content.IDENTITY
        else:
            moved = multiply(change, base)
            for one in crops:
                # Its window goes with it, changed as it is.
                drawing.append(matrix_text(multiply(one.ctm, moved)).encode() + b" cm ")
                drawing.append(one.path + b" " + one.rule + b" n ")
                moved = inverse(one.ctm)
            base = moved
        drawing.append(matrix_text(multiply(target.ctm, base)).encode() + b" cm ")
        drawing.append(target.name + b" Do Q")
        order = b"".join(drawing)
        if at == target.start:
            return data[: target.start] + order + data[target.end :]
        rest = data[: target.start] + data[target.end :]
        if at == len(data):
            return b"q\n" + rest + b"\nQ\n" + order + b"\n"  # (whatever it leaves changed)
        if at > target.start:
            at -= target.end - target.start
        return rest[:at] + b"\n" + order + b"\n" + rest[at:]

    def _swap(self, doc, page, target: _Drawn, seen: Matrix) -> bytes:
        import pymupdf

        if not self.picture:
            raise CommandError("no picture to put")
        try:
            with pymupdf.open(stream=self.picture) as picture:
                rect = picture[0].rect
        except Exception as error:
            raise CommandError(f"the picture cannot be read: {error}") from error
        old = _shown_box(target, seen)
        box = fitted(old, (rect.width, rect.height))
        before = doc.xref_get_key(page.xref, "Contents")
        try:
            xref = page.insert_image(pymupdf.Rect(0, 0, 10, 10), stream=self.picture)
        except Exception as error:
            raise CommandError(f"the picture cannot be put: {error}") from error
        doc.xref_set_key(page.xref, "Contents", before[1] if before[0] != "null" else "null")
        name = next(
            (item[7] for item in page.get_images(full=True) if item[0] == xref and item[-1] == 0),
            None,
        )
        if not name:
            raise CommandError("the picture put has no name")
        # The new picture, upright in the box as seen, under the matrix in
        # force where the old one was drawn.
        wanted = multiply(_box_matrix(box), inverse(seen))
        extra = multiply(wanted, inverse(target.ctm))
        return b"q " + matrix_text(extra).encode() + b" cm /" + name.encode("latin-1") + b" Do Q"

    def undo(self, doc) -> list[int]:
        if self.contents is None or not 0 <= self.page < doc.page_count:
            raise CommandError("the page as it was is not known")
        doc.xref_set_key(
            doc[self.page].xref, "Contents", contents_back(doc, self.contents, self.streams)
        )
        return [self.page]

    def to_dict(self) -> dict:
        return {
            "what": "change_image",
            "page": self.page,
            "index": self.index,
            "xref": self.xref,
            "how": self.how,
            "box": list(self.box) if self.box is not None else None,
            "picture": base64.b64encode(self.picture).decode("ascii"),
            "contents": self.contents,
            "streams": None
            if self.streams is None
            else [
                [xref, base64.b64encode(zlib.compress(content)).decode("ascii")]
                for xref, content in self.streams
            ],
            "name": self.name,
            "change": list(self.change) if self.change is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ChangeImage:
        box = data.get("box")
        return cls(
            int(data["page"]),
            int(data["index"]),
            int(data["xref"]),
            str(data["how"]),
            tuple(float(value) for value in box) if box else None,
            base64.b64decode(data.get("picture") or ""),
            data.get("contents"),
            None
            if data.get("streams") is None
            else tuple(
                (int(xref), zlib.decompress(base64.b64decode(content)))
                for xref, content in data["streams"]
            ),
            str(data.get("name") or ""),
            tuple(float(value) for value in data["change"]) if data.get("change") else None,
        )


def contents_back(doc, contents: str, streams) -> str:
    """The /Contents to put back. The parts still in the document as they
    were are used again; the others (dropped when saving) are written anew."""
    if streams is None:
        return contents
    parts, all_there = [], True
    for xref, content in streams:
        if not _still_says(doc, xref, content):
            all_there = False
            xref = doc.get_new_xref()
            doc.update_object(xref, "<<>>")
            doc.update_stream(xref, content)
        parts.append(f"{xref} 0 R")
    if len(parts) == 1:
        return parts[0]
    # Written as it was when it can be: as a list, or as nothing at all.
    if all_there and not contents.endswith("R"):
        return contents
    return "[" + " ".join(parts) + "]"


def _still_says(doc, xref: int, content: bytes) -> bool:
    try:
        return (
            0 < xref < doc.xref_length()
            and doc.xref_is_stream(xref)
            and doc.xref_stream(xref) == content
        )
    except Exception:  # an object that is not there any more
        return False


register_reader("change_image", ChangeImage.from_dict)


def moved_box(box: Box, dx: float, dy: float, page: tuple[float, float]) -> Box:
    """``box`` moved by ``dx``, ``dy`` but kept on the page (as seen). A picture
    wider or taller than the page (a scanned page) moves freely that way."""
    x0, y0, x1, y1 = box
    width, height = page
    if x1 - x0 <= width:
        dx = max(-x0, min(width - x1, dx))
    if y1 - y0 <= height:
        dy = max(-y0, min(height - y1, dy))
    return (x0 + dx, y0 + dy, x1 + dx, y1 + dy)


def resized_box(
    box: Box,
    fixed: tuple[float, float],
    point: tuple[float, float],
    page: tuple[float, float],
    keep_shape: bool = True,
) -> Box:
    """``box`` with the corner opposite ``fixed`` taken to ``point``, never
    beyond the edge of the page (as seen). With ``keep_shape`` it is not
    deformed, as in Word. A picture that already went past the edge may keep
    its size, but not grow further."""
    x0, y0, x1, y1 = box
    width, height = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    fixed_x, fixed_y = fixed
    x, y = point
    right, down = x >= fixed_x, y >= fixed_y
    room_w = max(page[0] - fixed_x if right else fixed_x, width)
    room_h = max(page[1] - fixed_y if down else fixed_y, height)
    new_w, new_h = min(abs(x - fixed_x), room_w), min(abs(y - fixed_y), room_h)
    if keep_shape:
        scale = max(new_w / width, new_h / height)
        scale = min(scale, room_w / width, room_h / height)
        new_w, new_h = width * scale, height * scale
    return (
        fixed_x if right else fixed_x - new_w,
        fixed_y if down else fixed_y - new_h,
        fixed_x + new_w if right else fixed_x,
        fixed_y + new_h if down else fixed_y,
    )


def move_image(image: PageImage, page: int, box: Box) -> ChangeImage | None:
    """``image`` to ``box`` (as seen). None if it would be too small."""
    x0, y0, x1, y1 = box
    box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    if box[2] - box[0] < SMALLEST or box[3] - box[1] < SMALLEST:
        return None
    return ChangeImage(page, image.index, image.xref, MOVE, box)


def remove_image(image: PageImage, page: int) -> ChangeImage:
    return ChangeImage(page, image.index, image.xref, REMOVE)


def swap_image(image: PageImage, page: int, picture: bytes) -> ChangeImage:
    return ChangeImage(page, image.index, image.xref, SWAP, picture=picture)


def turn_image(
    image: PageImage, page: int, how: str, size: tuple[float, float]
) -> tuple[ChangeImage, Box]:
    """``image`` turned a quarter (``RIGHT``, ``LEFT``) or mirrored
    (``MIRROR``, ``UPSIDE``) in its place, and its box then. Turned, it
    still fits on the page, whose size is ``size``."""
    x0, y0, x1, y1 = image.box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if how in (MIRROR, UPSIDE):
        across = how == MIRROR
        change = (
            (-1.0, 0.0, 0.0, 1.0, 2 * cx, 0.0) if across else (1.0, 0.0, 0.0, -1.0, 0.0, 2 * cy)
        )
        return ChangeImage(page, image.index, image.xref, TURN, change=change), image.box
    s = 1.0 if how == RIGHT else -1.0
    turned = (0.0, s, -s, 0.0, cx + s * cy, cy - s * cx)
    half_w, half_h = (y1 - y0) / 2, (x1 - x0) / 2
    scale = min(1.0, size[0] / (2 * half_w), size[1] / (2 * half_h))
    if image.box[2] - image.box[0] > size[0] or image.box[3] - image.box[1] > size[1]:
        scale = 1.0  # it already went past the edges
    box = (cx - half_w * scale, cy - half_h * scale, cx + half_w * scale, cy + half_h * scale)
    there = moved_box(box, 0.0, 0.0, size)
    fit = (
        scale,
        0.0,
        0.0,
        scale,
        there[0] - (cx - half_w) * scale,
        there[1] - (cy - half_h) * scale,
    )
    return ChangeImage(page, image.index, image.xref, TURN, change=multiply(turned, fit)), there


def crop_image(image: PageImage, page: int, box: Box) -> ChangeImage | None:
    """Only the part of ``image`` inside ``box`` (as seen) is still seen; what
    was cropped before can come back."""
    whole = image.whole or image.box
    box = (
        max(min(box[0], box[2]), whole[0]),
        max(min(box[1], box[3]), whole[1]),
        min(max(box[0], box[2]), whole[2]),
        min(max(box[1], box[3]), whole[3]),
    )
    if box[2] - box[0] < SMALLEST or box[3] - box[1] < SMALLEST:
        return None
    return ChangeImage(page, image.index, image.xref, CROP, box)


def order_image(image: PageImage, page: int, how: str) -> ChangeImage:
    """``image`` over everything else of its page (``FRONT``) or under it (``BACK``)."""
    return ChangeImage(page, image.index, image.xref, how)
