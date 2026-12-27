"""Cambiar el tamaño de las páginas (task E5): every page to one paper size.

Each page keeps everything on it: its content is drawn smaller or bigger
(never deformed) and centred on the new paper, and the notes, links and form
fields on it move and grow with it, so it all stays where it was over the
text. It is the same page, not a picture of it: the text can still be
searched and copied.

How: the page's drawing is wrapped in a change of scale (a ``cm`` at the
start, inside ``q``…``Q``), its boxes become the new size and the places of
its annotations are worked out again. The order keeps what each page had
before, written as the PDF wrote it, so Deshacer puts back exactly that.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from app.core.commands import CommandError, register_reader
from app.core.crop import shown_box
from app.core.measures import grow_page, page_scales, viewports_written

SLACK = 3.0  # points: a page this close to the size asked is left as it is
PAGE_KEYS = ("Contents", "MediaBox", "CropBox", "TrimBox", "BleedBox", "ArtBox")
# Annotation keys that hold places on the page (pairs of numbers).
ANNOT_KEYS = ("Rect", "QuadPoints", "InkList", "Vertices", "L", "CL", "RD")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?|-?\.\d+")


@dataclass(frozen=True)
class PageBefore:
    page: int
    keys: tuple[tuple[str, str], ...]  # the page's own keys, raw ("null": it had none)
    annots: tuple[tuple[int, str, str], ...]  # (xref, key, raw value)
    shown_before: tuple[float, float]
    shown_after: tuple[float, float]
    # The scale and the shift given to the page (None: an order of an older version).
    change: tuple[float, float, float] | None = None


def _scale_for(box, rotation: int, size: tuple[float, float]):
    """The scale and the shift that put ``box`` (x0, y0, x1, y1 of the PDF)
    in the middle of a new page of ``size`` (width, height as shown)."""
    width, height = box[2] - box[0], box[3] - box[1]
    target_w, target_h = size
    if rotation % 180 == 90:  # shown lying down: the paper goes the other way
        target_w, target_h = target_h, target_w
    scale = min(target_w / width, target_h / height)
    shift_x = (target_w - width * scale) / 2 - box[0] * scale
    shift_y = (target_h - height * scale) / 2 - box[1] * scale
    return scale, shift_x, shift_y, target_w, target_h


def _moved(raw: str, key: str, scale: float, shift_x: float, shift_y: float) -> str:
    """An annotation's raw value with every point moved (``RD`` only grows)."""
    count = 0

    def each(match: re.Match) -> str:
        nonlocal count
        value = float(match.group(0))
        if key == "RD":
            moved = value * scale
        else:
            moved = value * scale + (shift_x if count % 2 == 0 else shift_y)
        count += 1
        return f"{moved:.4f}"

    return _NUMBER.sub(each, raw)


def _moved_back(raw: str, key: str, change: tuple[float, float, float]) -> str:
    """The opposite of ``_moved``."""
    scale, shift_x, shift_y = change
    return _moved(raw, key, 1 / scale, -shift_x / scale, -shift_y / scale)


def _key_before(doc, page, key: str) -> str:
    """A key of the page as the PDF writes it ("null": it had none). A box is
    written out: one shared with other objects or taken from the tree of pages
    may not be there, or not be the same, when the page is put back."""
    from app.core.margins import _box

    kind, value = doc.xref_get_key(page.xref, key)
    if key != "Contents" and kind != "array":
        box = None
        if kind == "xref":
            text = doc.xref_object(int(value.split()[0]), compressed=True)
            box = [float(number) for number in _NUMBER.findall(text)]
        elif key == "MediaBox" or key == "CropBox":
            box = _box(doc, page, key)
        if not box or len(box) != 4:
            return "null"
        return "[" + " ".join(f"{number:.4f}" for number in box) + "]"
    return value if kind != "null" else "null"


def planned(doc, pages: list[int], size: tuple[float, float]) -> list[PageBefore]:
    """What changing ``pages`` to ``size`` (points, width and height of an
    upright sheet) would change. A page lying down goes on the sheet lying
    down. Pages already of that size are left out."""
    found = []
    for number in pages:
        if not 0 <= number < doc.page_count:
            continue
        page = doc[number]
        shown = (page.rect.width, page.rect.height)
        wanted = size
        if (shown[0] > shown[1]) != (size[0] > size[1]):
            wanted = (size[1], size[0])  # a page lying down stays lying down
        if abs(shown[0] - wanted[0]) <= SLACK and abs(shown[1] - wanted[1]) <= SLACK:
            continue
        keys = tuple((key, _key_before(doc, page, key)) for key in PAGE_KEYS)
        keys += (("VP", viewports_written(doc, page)),)  # the scale of a plan
        change = _scale_for(shown_box(doc, page), page.rotation, wanted)[:3]
        annots = []
        for annot_xref in _annot_xrefs(doc, page):
            for key in ANNOT_KEYS:
                kind, value = doc.xref_get_key(annot_xref, key)
                if kind != "null":
                    annots.append((annot_xref, key, value))
        found.append(PageBefore(number, keys, tuple(annots), shown, wanted, change))
    return found


def _resized_rect(rect, before: tuple[float, float], after: tuple[float, float]):
    """Where a part of a page is once the page is another size, as shown."""
    grown = min(after[0] / before[0], after[1] / before[1])
    left, top = (after[0] - before[0] * grown) / 2, (after[1] - before[1] * grown) / 2
    x0, y0, x1, y1 = rect
    return (x0 * grown + left, y0 * grown + top, x1 * grown + left, y1 * grown + top)


def _alike(one: str, other: str) -> bool:
    """Whether two values say the same places (they may be spaced differently)."""
    first, second = ([float(n) for n in _NUMBER.findall(text)] for text in (one, other))
    return len(first) == len(second) and all(
        abs(a - b) < 0.01 for a, b in zip(first, second, strict=True)
    )


def _annot_xrefs(doc, page) -> list[int]:
    kind, value = doc.xref_get_key(page.xref, "Annots")
    if kind == "xref":
        kind, value = "array", doc.xref_object(int(value.split()[0]), compressed=True)
    if kind != "array":
        return []
    return [int(found) for found in re.findall(r"(\d+)\s+0\s+R", value)]


def _new_stream(doc, data: bytes) -> int:
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, data)
    return xref


@dataclass(frozen=True)
class ResizePages:
    """Pages to a new paper size, content scaled and centred (see the module)."""

    befores: tuple[PageBefore, ...]
    # What was asked, before the helper works out ``befores`` (``prepared``).
    wanted: tuple[int, ...] = ()
    size: tuple[float, float] = (0.0, 0.0)

    def pages(self) -> list[int]:
        if not self.befores:
            return sorted(self.wanted)
        return sorted(before.page for before in self.befores)

    def prepared(self, doc) -> ResizePages:
        if self.befores:
            return self
        return ResizePages(tuple(planned(doc, list(self.wanted), self.size)))

    def size_change(self, undone: bool) -> dict[int, tuple[float, float]]:
        changes = {}
        for before in self.befores:
            first, then = (
                (before.shown_after, before.shown_before)
                if undone
                else (before.shown_before, before.shown_after)
            )
            changes[before.page] = (then[0] - first[0], then[1] - first[1])
        return changes

    def apply(self, doc) -> list[int]:
        if not self.befores:
            raise CommandError("every page is that size already")
        for before in self.befores:
            if not 0 <= before.page < doc.page_count:
                raise CommandError(f"no page {before.page}")
        try:
            for before in self.befores:
                self._resize(doc, before)
        except CommandError:
            raise
        except Exception as error:
            raise CommandError(f"cannot change the size of the pages: {error}") from error
        return self.pages()

    def _resize(self, doc, before: PageBefore) -> None:
        page = doc[before.page]
        box = shown_box(doc, page)
        scales = page_scales(doc, before.page)
        scale, shift_x, shift_y, width, height = _scale_for(box, page.rotation, before.shown_after)
        parts = [f"{xref} 0 R" for xref in page.get_contents()]
        # Only what was shown (the crop box) is drawn, smaller or bigger.
        clip = f"{box[0]:.4f} {box[1]:.4f} {box[2] - box[0]:.4f} {box[3] - box[1]:.4f} re W n"
        start = _new_stream(
            doc,
            f"q {scale:.6f} 0 0 {scale:.6f} {shift_x:.4f} {shift_y:.4f} cm {clip}\n".encode(),
        )
        end = _new_stream(doc, b"\nQ\n")
        doc.xref_set_key(
            page.xref, "Contents", "[" + " ".join([f"{start} 0 R", *parts, f"{end} 0 R"]) + "]"
        )
        doc.xref_set_key(page.xref, "MediaBox", f"[0 0 {width:.4f} {height:.4f}]")
        for key in ("CropBox", "TrimBox", "BleedBox", "ArtBox"):
            doc.xref_set_key(page.xref, key, "null")
        # The annotations there now, not the ones listed when the order was
        # prepared: doing it again, they may have other numbers.
        for annot_xref in _annot_xrefs(doc, page):
            for key in ANNOT_KEYS:
                kind, raw = doc.xref_get_key(annot_xref, key)
                if kind != "null":
                    doc.xref_set_key(annot_xref, key, _moved(raw, key, scale, shift_x, shift_y))
        turned = [
            replace(one, rect=_resized_rect(one.rect, before.shown_before, before.shown_after))
            for one in scales
        ]
        grow_page(doc, doc[before.page], scale, turned)

    def undo(self, doc) -> list[int]:
        for before in self.befores:
            if not 0 <= before.page < doc.page_count:
                continue
            if before.change is not None:
                self._put_back(doc, before)
                continue
            page = doc[before.page]
            for key, raw in before.keys:
                doc.xref_set_key(page.xref, key, raw)
            for annot_xref, key, raw in before.annots:
                doc.xref_set_key(annot_xref, key, raw)
        return self.pages()

    @staticmethod
    def _put_back(doc, before: PageBefore) -> None:
        """The page as it was, also when it has been put back from a copy since
        (undoing «Tapar datos», for example): then its content and its
        annotations are the same but have other numbers."""
        page = doc[before.page]
        parts = page.get_contents()
        if len(parts) < 2 or not (doc.xref_stream(parts[0]) or b"").startswith(b"q "):
            raise CommandError("the page is not as it was left when its size changed")
        inside = " ".join(f"{xref} 0 R" for xref in parts[1:-1])
        for key, raw in before.keys:
            if key == "Contents":
                as_written = " ".join(re.findall(r"\d+\s+0\s+R", raw))
                if as_written != inside:
                    raw = f"[{inside}]" if inside else "null"
            doc.xref_set_key(page.xref, key, raw)
        known = {(xref, key): raw for xref, key, raw in before.annots}
        for xref in _annot_xrefs(doc, page):
            for key in ANNOT_KEYS:
                kind, now = doc.xref_get_key(xref, key)
                if kind == "null":
                    continue
                raw = known.get((xref, key))
                if raw is None or not _alike(_moved(raw, key, *before.change), now):
                    raw = _moved_back(now, key, before.change)
                doc.xref_set_key(xref, key, raw)
        viewports = dict(before.keys).get("VP", "null")
        grow_page(doc, doc[before.page], 1 / before.change[0], (), viewports)

    def to_dict(self) -> dict:
        return {
            "what": "resize_pages",
            "befores": [
                {
                    "page": before.page,
                    "keys": [list(item) for item in before.keys],
                    "annots": [list(item) for item in before.annots],
                    "before": list(before.shown_before),
                    "after": list(before.shown_after),
                    "change": list(before.change) if before.change is not None else None,
                }
                for before in self.befores
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> ResizePages:
        return cls(
            tuple(
                PageBefore(
                    int(item["page"]),
                    tuple((str(key), str(raw)) for key, raw in item["keys"]),
                    tuple((int(xref), str(key), str(raw)) for xref, key, raw in item["annots"]),
                    (float(item["before"][0]), float(item["before"][1])),
                    (float(item["after"][0]), float(item["after"][1])),
                    tuple(float(v) for v in item["change"]) if item.get("change") else None,
                )
                for item in data["befores"]
            )
        )


register_reader("resize_pages", ResizePages.from_dict)


def resize_pages(pages, size: tuple[float, float]) -> ResizePages:
    """The order asked by the window; the helper prepares it."""
    return ResizePages((), tuple(sorted(set(pages))), (float(size[0]), float(size[1])))
