"""Las imágenes del propio documento (task E6): move, resize, take away or
swap a picture that is part of a page (a logo, a photo, a scanned page).

A page draws a picture with an order ``/Name Do`` in its content, under a
drawing matrix that says where it goes. Here the order itself is changed, in
its place among the others, so whatever was drawn over the picture stays over
it:
- moving or resizing wraps the order in ``q … cm … Q`` with the change;
- taking it away removes the order (the picture stays in the file only while
  Deshacer can bring it back: saving drops what no page draws);
- swapping draws another picture in the same place, upright and inside the
  same box, keeping its proportions.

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
    box: Box  # as seen on the page
    pixels: tuple[int, int]  # width and height of the picture itself


@dataclass(frozen=True)
class _Drawn:
    start: int  # where ``/Name Do`` begins in the content
    end: int
    xref: int
    ctm: Matrix  # unit square of the picture to PDF space
    name: bytes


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
    data = _contents(doc, page)
    try:
        _shown, ops = pdf_content.read(data)
    except pdf_content.ContentError:
        return []
    found = []
    for start, end, op, ctm, *_rest in ops:
        if op != b"Do":
            continue
        words = data[start:end].split()
        if len(words) == 2 and words[0] in names:
            found.append(_Drawn(start, end, names[words[0]], ctm, words[0]))
    return found


def page_images(doc, number: int) -> list[PageImage]:
    """The pictures that page ``number`` draws by itself, in drawing order."""
    if not 0 <= number < doc.page_count:
        return []
    page = doc[number]
    seen = _to_seen(page)
    sizes = {item[0]: (int(item[2]), int(item[3])) for item in page.get_images(full=True)}
    return [
        PageImage(index, drawn.xref, _box_of(drawn.ctm, seen), sizes.get(drawn.xref, (0, 0)))
        for index, drawn in enumerate(_drawn(doc, page))
    ]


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


MOVE, REMOVE, SWAP = "move", "remove", "swap"


@dataclass(frozen=True)
class ChangeImage:
    """Move, resize (``box``), take away or swap (``picture``, the file's
    bytes) the ``index``-th picture of a page. ``contents`` keeps the page's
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
            elif self.how == MOVE:
                if self.box is None:
                    raise CommandError("no place to move the picture to")
                old = _box_of(target.ctm, seen)
                change = multiply(multiply(seen, _box_to_box(old, self.box)), inverse(seen))
                extra = multiply(multiply(target.ctm, change), inverse(target.ctm))
                middle = (
                    b"q "
                    + matrix_text(extra).encode()
                    + b" cm "
                    + data[target.start : target.end]
                    + b" Q"
                )
            elif self.how == SWAP:
                middle = self._swap(doc, page, target, seen)
            else:
                raise CommandError(f"unknown change of a picture: {self.how}")
        except pdf_content.ContentError as error:
            raise CommandError(f"cannot change the picture: {error}") from error
        new = data[: target.start] + middle + data[target.end :]
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, new)
        doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")
        return [self.page]

    def _swap(self, doc, page, target: _Drawn, seen: Matrix) -> bytes:
        import pymupdf

        if not self.picture:
            raise CommandError("no picture to put")
        try:
            with pymupdf.open(stream=self.picture) as picture:
                rect = picture[0].rect
        except Exception as error:
            raise CommandError(f"the picture cannot be read: {error}") from error
        old = _box_of(target.ctm, seen)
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
        doc.xref_set_key(doc[self.page].xref, "Contents", self._contents_back(doc))
        return [self.page]

    def _contents_back(self, doc) -> str:
        """The /Contents to put back. The parts still in the document as they
        were are used again; the others (dropped when saving) are written anew."""
        if self.streams is None:
            return self.contents
        parts, all_there = [], True
        for xref, content in self.streams:
            if not _still_says(doc, xref, content):
                all_there = False
                xref = doc.get_new_xref()
                doc.update_object(xref, "<<>>")
                doc.update_stream(xref, content)
            parts.append(f"{xref} 0 R")
        if len(parts) == 1:
            return parts[0]
        # Written as it was when it can be: as a list, or as nothing at all.
        if all_there and not self.contents.endswith("R"):
            return self.contents
        return "[" + " ".join(parts) + "]"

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
        )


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
