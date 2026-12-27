"""Recortar páginas: show only part of each page (task R.3g, Acrobat's «Recortar»).

What is cut is only hidden, as in Acrobat: the page's /CropBox becomes
smaller and every reader shows (and prints) the page from that box. Nothing of
the content is taken out of the file; «Quitar el recorte» shows it whole again.
That is why cutting is not a way to hide data: «Tapar datos» is.

Three ways to choose what stays:
- ``("room", left, top, right, bottom)``: so many points off each side of the
  page as it is shown;
- ``("auto", room)``: down to what is printed on the page, leaving ``room``
  points of paper around it (the white margins go), page by page; without
  ``room``, ``AUTO_ROOM``;
- ``("whole",)``: the whole page again.

The window asks the helper for the boxes (``crop_boxes``) and then makes an
order ``CropPages`` with the boxes before and after, so that Deshacer puts back
exactly what there was.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.commands import CommandError, register_reader
from app.core.margins import _box, unturned

SMALLEST = 36.0  # points: a page is never cut smaller than half an inch
# Points of paper left around what is printed, when cutting it out: 6 mm, as
# a printed page keeps (8 points, about 3 mm, looked glued to the text).
AUTO_ROOM = 17.0
AUTO_DPI = 36  # how sharp the page is looked at to find what is printed
LIGHT = 240  # grey from which a dot counts as paper (scans are rarely pure white)

Box = tuple[float, float, float, float]  # x0, y0, x1, y1, as the PDF writes it (y up)


def _normal(box) -> Box:
    x0, y0, x1, y1 = (float(value) for value in box)
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _media(doc, page) -> Box:
    box = _box(doc, page, "MediaBox")
    if box is None:
        media = page.mediabox
        box = [media.x0, media.y0, media.x1, media.y1]
    return _normal(box)


def shown_box(doc, page) -> Box:
    """The part of the page every reader shows: its /CropBox inside its /MediaBox."""
    media = _media(doc, page)
    crop = _box(doc, page, "CropBox")
    if crop is None:
        return media
    x0, y0, x1, y1 = _normal(crop)
    box = (max(x0, media[0]), max(y0, media[1]), min(x1, media[2]), min(y1, media[3]))
    return box if box[2] > box[0] and box[3] > box[1] else media


def _less(box: Box, room: tuple[float, ...]) -> Box | None:
    """``box`` with ``room`` (left, top, right, bottom before the page's turn)
    taken off, or None when too little would be left."""
    left, top, right, bottom = room
    x0, y0, x1, y1 = box[0] + left, box[1] + bottom, box[2] - right, box[3] - top
    if x1 - x0 < SMALLEST or y1 - y0 < SMALLEST:
        return None
    return (x0, y0, x1, y1)


def _printed_room(page, room: float = AUTO_ROOM) -> tuple[float, float, float, float] | None:
    """White room on each side of the page as shown (left, top, right,
    bottom, in points) less ``room``, or None for a page with nothing printed."""
    import pymupdf

    pixmap = page.get_pixmap(dpi=AUTO_DPI, colorspace=pymupdf.csGRAY, annots=False)
    return white_room(
        pixmap.samples, pixmap.width, pixmap.height, pixmap.stride, 72 / AUTO_DPI, room
    )


def white_room(
    samples: bytes, width: int, height: int, stride: int, scale: float, room: float = AUTO_ROOM
) -> tuple[float, float, float, float] | None:
    """The same, from the picture of a page in greys (a byte a dot), ``scale``
    points each dot."""
    light = bytes(range(LIGHT, 256))
    top = bottom = None
    left, right = width, width
    for row in range(height):
        line = samples[row * stride : row * stride + width]
        rest = line.lstrip(light)
        if not rest:
            continue
        if top is None:
            top = row
        bottom = row
        left = min(left, width - len(rest))
        right = min(right, width - len(line.rstrip(light)))
    if top is None or bottom is None:
        return None
    return (
        max(0.0, left * scale - room),
        max(0.0, top * scale - room),
        max(0.0, right * scale - room),
        max(0.0, (height - 1 - bottom) * scale - room),
    )


@dataclass(frozen=True)
class PageCrop:
    """One page's cut: its own /CropBox before (None: it had none of its own)
    and the box shown before and after."""

    page: int
    own_before: Box | None
    before: Box
    after: Box
    turned: bool  # the page is kept turned a quarter: its width is the box's height


def crop_boxes(doc, pages: list[int], how: tuple) -> list[PageCrop]:
    """What cutting ``pages`` the way ``how`` says would do. Pages that would
    not change (or would become too small) are left out."""
    found: list[PageCrop] = []
    for number in pages:
        if not 0 <= number < doc.page_count:
            continue
        page = doc[number]
        before = shown_box(doc, page)
        if how[0] == "whole":
            after: Box | None = _media(doc, page)
        elif how[0] == "auto":
            room = float(how[1]) if len(how) > 1 else AUTO_ROOM
            shown = _printed_room(page, max(0.0, room))
            after = None if shown is None else _less(before, unturned(page.rotation, shown))
        else:
            shown = tuple(max(0.0, float(value)) for value in how[1:5])
            after = _less(before, unturned(page.rotation, shown))
        if after is None or all(abs(a - b) < 0.5 for a, b in zip(after, before, strict=True)):
            continue
        own = _box(doc, page, "CropBox")
        own_kind = doc.xref_get_key(page.xref, "CropBox")[0]
        found.append(
            PageCrop(
                number,
                _normal(own) if own is not None and own_kind == "array" else None,
                before,
                after,
                page.rotation % 180 == 90,
            )
        )
    return found


def _write(doc, number: int, box: Box | None) -> None:
    page = doc[number]
    if box is None:
        doc.xref_set_key(page.xref, "CropBox", "null")
    else:
        x0, y0, x1, y1 = box
        doc.xref_set_key(page.xref, "CropBox", f"[{x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f}]")


@dataclass(frozen=True)
class CropPages:
    """Show only part of some pages (see the module). Deshacer shows them as they were."""

    crops: tuple[PageCrop, ...]

    text_change = True  # the letters are where they were, but the page starts elsewhere

    def pages(self) -> list[int]:
        return sorted({crop.page for crop in self.crops})

    def size_change(self, undone: bool) -> dict[int, tuple[float, float]]:
        """How much wider and taller each page is shown afterwards."""
        changes = {}
        for crop in self.crops:
            first, then = (crop.after, crop.before) if undone else (crop.before, crop.after)
            wider = (then[2] - then[0]) - (first[2] - first[0])
            taller = (then[3] - then[1]) - (first[3] - first[1])
            changes[crop.page] = (taller, wider) if crop.turned else (wider, taller)
        return changes

    def apply(self, doc) -> list[int]:
        for crop in self.crops:
            if not 0 <= crop.page < doc.page_count:
                raise CommandError(f"no page {crop.page}")
        for crop in self.crops:
            _write(doc, crop.page, crop.after)
        return self.pages()

    def undo(self, doc) -> list[int]:
        for crop in self.crops:
            if 0 <= crop.page < doc.page_count:
                _write(doc, crop.page, crop.own_before)
        return self.pages()

    def to_dict(self) -> dict:
        return {
            "what": "crop",
            "crops": [
                {
                    "page": crop.page,
                    "own_before": list(crop.own_before) if crop.own_before else None,
                    "before": list(crop.before),
                    "after": list(crop.after),
                    "turned": crop.turned,
                }
                for crop in self.crops
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> CropPages:
        def box(values) -> Box:
            x0, y0, x1, y1 = (float(value) for value in values)
            return (x0, y0, x1, y1)

        return cls(
            tuple(
                PageCrop(
                    int(item["page"]),
                    box(item["own_before"]) if item.get("own_before") else None,
                    box(item["before"]),
                    box(item["after"]),
                    bool(item.get("turned", False)),
                )
                for item in data["crops"]
            )
        )


register_reader("crop", CropPages.from_dict)
