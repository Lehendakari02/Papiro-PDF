"""Covering data for real («Tapar datos»).

What is covered does not only get a black box on top: it is taken out of the
page. The letters under the box are removed (also an invisible text layer
from OCR), the parts of pictures under it are painted black, and the lines
and shapes it covers go. Notes, marks, links and form fields that touch the
box go too, because they may hold the same data. Once the document is saved,
nothing of it can be copied, searched or recovered.

Until then it can be undone: before covering, the order keeps a copy of the
pages as they were (with their links, outline entries and field names, as
when taking pages away) and undoing puts that copy in their place.

Boxes are given as seen on the page (turned if the page is turned), like
everything else the window sends; here they are turned back to the page's
own coordinates.
"""

from contextlib import suppress
from dataclasses import dataclass, replace

from app.core import pdf_content
from app.core.commands import CommandError, register_reader
from app.core.font_heights import real_heights
from app.core.page_orders import (
    MAX_JOURNAL_COPY,
    DeletePages,
    _drop_fields,
    _field_roots,
    copy_of_pages,
    put_back_pages,
)
from app.core.split_pages import hidden_twins

Box = tuple[float, float, float, float]
COVER = (0.0, 0.0, 0.0)
# Counted on the open document while something covered is in it: such a
# document is always written whole, never "adding at the end" (as a signed
# one is), because the earlier version at the start of the file would still
# have what was covered.
COVERED = "lector_covered"  # the boxes are black, as on paper
MIN_SIDE = 1.0  # points: a box thinner than this covers nothing
# How a letter is, in parts of its size: from the line it rests on, up and down.
ABOVE, BELOW = 0.76, 0.22
ROOM = 40.0  # points around a box where the line a letter rests on can be
BRUSHED_LINE = 0.35  # less than this of the height of a line: the box went a bit too far
BRUSHED_LETTER = 0.1  # the same with a letter at its ends


@dataclass(frozen=True)
class CoverData:
    """Cover ``areas`` ((page, box), …); or, with ``query``, every place where
    that text is written (found when the order is prepared).
    ``copy`` keeps the pages as they were, to undo it."""

    areas: tuple[tuple[int, Box], ...] = ()
    query: str = ""
    copy: DeletePages | None = None

    text_change = True  # the letters of these pages are different afterwards

    def pages(self) -> list[int]:
        return sorted({page for page, _box in self.areas})

    def prepared(self, doc) -> "CoverData":
        """The same order, with the places of the text found and a copy of
        the pages as they are now."""
        areas = self.areas
        if self.query.strip():
            areas = tuple(find_text(doc, self.query))
            if not areas:
                raise CommandError("the text is not in the document")
        areas = tuple(
            (page, box) for page, box in areas if 0 <= page < doc.page_count and _big(box)
        )
        if not areas:
            raise CommandError("nothing to cover")
        areas += tuple(hidden_twins(doc, areas))  # a page split in two has it twice
        pages = sorted({page for page, _box in areas})
        return replace(self, areas=areas, copy=copy_of_pages(doc, pages))

    def apply(self, doc) -> list[int]:
        import pymupdf

        by_page: dict[int, list[Box]] = {}
        for page, box in self.areas:
            if not 0 <= page < doc.page_count:
                raise CommandError(f"there is no page {page + 1}")
            by_page.setdefault(page, []).append(box)
        try:
            for number, boxes in by_page.items():
                page = doc[number]
                rects = [(pymupdf.Rect(box) * page.derotation_matrix).normalize() for box in boxes]
                black, letters = _fitted(page, rects)
                _take_away_what_touches(doc, page, black)
                page = _strings_apart(doc, page, letters)
                for rect in letters:  # the letters, that say what is written…
                    page.add_redact_annot(rect, fill=False, cross_out=False)
                with real_heights(page):
                    page.apply_redactions(
                        images=pymupdf.PDF_REDACT_IMAGE_NONE,
                        graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                        text=pymupdf.PDF_REDACT_TEXT_REMOVE,
                    )
                for rect in black:  # … and the pictures and drawings, and the box
                    page.add_redact_annot(rect, fill=COVER, cross_out=False)
                page.apply_redactions(
                    images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                    text=pymupdf.PDF_REDACT_TEXT_NONE,
                )
                _forget_how_it_was(doc, page.xref)
        except CommandError:
            raise
        except Exception as error:
            raise CommandError(f"cannot cover the data: {error}") from error
        setattr(doc, COVERED, getattr(doc, COVERED, 0) + 1)
        return sorted(by_page)

    def undo(self, doc) -> list[int]:
        pages = put_back_pages(doc, self.copy)
        setattr(doc, COVERED, max(0, getattr(doc, COVERED, 0) - 1))
        return pages

    def to_dict(self) -> dict:
        copy = self.copy.to_dict() if self.copy is not None else None
        if copy is not None and len(self.copy.kept) > MAX_JOURNAL_COPY:
            copy["kept"] = ""
        return {
            "what": "cover_data",
            "areas": [[page, list(box)] for page, box in self.areas],
            "query": self.query,
            "copy": copy,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CoverData":
        copy = data.get("copy")
        return cls(
            tuple((int(page), tuple(float(v) for v in box)) for page, box in data["areas"]),
            str(data.get("query") or ""),
            DeletePages.from_dict(copy) if copy else None,
        )


def has_covered(doc) -> bool:
    """Whether something was covered in the open document since it was read."""
    return getattr(doc, COVERED, 0) > 0


def _big(box: Box) -> bool:
    x0, y0, x1, y1 = box
    return abs(x1 - x0) >= MIN_SIDE and abs(y1 - y0) >= MIN_SIDE


def _fitted(page, rects) -> tuple[list, list]:
    """The boxes as they fit the lines written there: (what goes black, where
    letters are taken out). What is black and what is taken out are the same:

    - The engine takes a letter out if the box as much as brushes the space
      around it, so a box drawn a little too big emptied the line below
      without covering it. A line that is only brushed is left as it is, and
      the box ends where it begins.
    - A letter taken out is black whole, not half of it.

    Over a picture (a scan) or slanted text, the box stays as it was drawn:
    there it is not known what the ink says."""
    import pymupdf

    pictures = [pymupdf.Rect(info["bbox"]) for info in page.get_image_info()]
    lines = []  # (upright, where its letters begin and end across, [(from, to), …])
    slanted = []
    for block in page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT & ~4)["blocks"]:
        for line in block.get("lines", ()):
            right, down = line["dir"]
            straight = abs(right) > 0.999 or abs(down) > 0.999
            for span in line["spans"]:
                if not straight:
                    slanted.append(pymupdf.Rect(span["bbox"]))
                    continue
                upright = abs(right) > 0.999
                size = span["size"]
                for char in span["chars"]:
                    if not char["c"].strip():
                        continue
                    x, y = char["origin"]
                    # From the baseline to the top of a capital, and to the foot of a «p».
                    if upright:
                        ends = (y - ABOVE * size * right, y + BELOW * size * right)
                        along = (char["bbox"][0], char["bbox"][2])
                    else:
                        ends = (x + ABOVE * size * down, x - BELOW * size * down)
                        along = (char["bbox"][1], char["bbox"][3])
                    lines.append((upright, min(ends), max(ends), *along))
    black, letters = [], []
    for rect in rects:
        whole = any(rect.intersects(other) for other in pictures + slanted)
        fitted = None if whole else _fit(rect, lines)
        if fitted is None:
            black.append(rect)
            letters.append(rect)
        else:
            black += fitted[0]
            if fitted[1] is not None:
                letters.append(fitted[1])
    return black, letters


def _fit(rect, lines) -> tuple[list, object] | None:
    """One box fitted to the letters it touches; None to leave it as it is."""
    import pymupdf

    touched = []
    for upright, top, foot, start, end in lines:
        box = (rect.y0, rect.y1, rect.x0, rect.x1)
        low, high, left, right = box if upright else (*box[2:], *box[:2])
        if min(end, right) - max(start, left) <= BRUSHED_LETTER * (end - start):
            continue
        height = min(foot, high) - max(top, low)
        if height <= -BELOW * (foot - top):
            continue
        middle = low <= (top + foot) / 2 <= high
        within = top <= low and high <= foot  # a thin stroke over the letters
        taken = middle or within or height >= BRUSHED_LINE * (foot - top)
        touched.append((upright, top, foot, start, end, taken))
    if len({one[0] for one in touched}) != 1:  # none, or some lines turned
        return None
    upright = touched[0][0]
    low, high = (rect.y0, rect.y1) if upright else (rect.x0, rect.x1)
    left, right = (rect.x0, rect.x1) if upright else (rect.y0, rect.y1)
    middles = [(top + foot) / 2 for _u, top, foot, _s, _e, taken in touched if taken]
    # (Without any taken, those above and below are told by the middle of the box.)
    first = min(middles, default=(low + high) / 2)
    last = max(middles, default=(low + high) / 2)
    for _u, top, foot, _start, _end, taken in touched:
        if taken:
            low, high = min(low, top), max(high, foot)
    for _u, top, foot, _start, _end, taken in touched:
        if taken:
            continue
        middle = (top + foot) / 2
        if middle < first:
            low = max(low, foot)
        elif middle > last:
            high = min(high, top)
    if high - low < MIN_SIDE:
        return None

    def as_rect(across, along):
        (y0, y1), (x0, x1) = (across, along) if upright else (along, across)
        return pymupdf.Rect(x0, y0, x1, y1)

    boxes = [as_rect((low, high), (left, right))]
    for _u, top, foot, start, end, taken in touched:
        if taken and (start < left or end > right):  # a letter cut in two
            boxes.append(as_rect((max(low, top), min(high, foot)), (start, end)))
    return boxes, as_rect((first - 0.5, last + 0.5), (left, right)) if middles else None


def _strings_apart(doc, page, rects):
    """Get the content of the page ready so that what is left stays in its
    place when letters go (see ``pdf_content.strings_apart`` and
    ``letters_apart``)."""
    fonts: dict[int, dict[bytes, int]] = {}  # by what draws with them: the page is 0
    for font in page.get_fonts(full=True):
        kind, name, encoding, drawn_in = font[2], font[4], font[5], font[6]
        two = kind == "Type0" and str(encoding).startswith("Identity")
        size = 2 if two else 0 if kind == "Type0" else 1
        fonts.setdefault(drawn_in, {})[str(name).encode()] = size
    rows = None
    if not page.rotation:
        to_pdf = ~page.transformation_matrix
        boxes = [(rect * to_pdf).normalize() for rect in rects]
        rows = [(box.y0 - ROOM, box.y1 + ROOM) for box in boxes]

    def apart(data: bytes, drawn_in: int) -> bytes:
        with suppress(pdf_content.ContentError):
            data = pdf_content.strings_apart(data)
            names = fonts.get(drawn_in, {})
            data = pdf_content.letters_apart(data, names, None if drawn_in else rows)
        return data

    data = page.read_contents()
    changed = apart(data, 0)
    if changed != data:
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, changed)
        doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")
    for xref in {found[0] for found in page.get_xobjects()}:
        data = doc.xref_stream(xref) or b""
        changed = apart(data, xref)
        if changed != data:
            doc.update_stream(xref, changed)
    return doc[page.number]


def _take_away_what_touches(doc, page, rects) -> None:
    """Notes, marks, links and fields over the boxes: they may say the same."""
    import pymupdf

    def touches(rect) -> bool:
        return any(rect.intersects(box) for box in rects)

    gone = set()
    for annotation in list(page.annots() or ()):
        if annotation.type[0] != pymupdf.PDF_ANNOT_REDACT and touches(annotation.rect):
            gone.add(annotation.xref)
            page.delete_annot(annotation)
    # A note's pop-up window is an annotation of its own that keeps pointing at
    # the note (and its text) from the page: it goes as well.
    for xref, *_rest in page.annot_xrefs():
        kind, parent = doc.xref_get_key(xref, "Parent")
        if kind == "xref" and int(parent.split()[0]) in gone:
            _unlist_annotation(doc, page, xref)
    for link in page.get_links():
        if touches(pymupdf.Rect(link["from"]) * page.derotation_matrix):
            page.delete_link(link)
    before = _field_roots(doc, [page.number])
    gone = False
    for widget in list(page.widgets() or ()):
        if touches(widget.rect):
            page.delete_widget(widget)
            gone = True
    if gone:  # their fields leave the form too, unless another page has them
        _drop_fields(doc, before - _field_roots(doc, range(doc.page_count)))


def _forget_how_it_was(doc, page_xref: int) -> None:
    """Page numbers, watermarks and recognised text keep on the page how it was
    before them, to undo them: that is the content from before covering, with
    the data in it, and it would be saved with the PDF. Undoing the covering
    brings it back with the page."""
    from app.core import page_marks, scan_read, text_layer

    for key in (
        page_marks.MARKS_KEY,
        page_marks.BEFORE_KEY,
        page_marks.ID_KEY,
        text_layer.LAYER_KEY,
        text_layer.BEFORE_KEY,
        text_layer.ID_KEY,
        scan_read.RECORD_KEY,  # it says the words
    ):
        if doc.xref_get_key(page_xref, key)[0] != "null":
            doc.xref_set_key(page_xref, key, "null")


def _unlist_annotation(doc, page, xref: int) -> None:
    kind, value = doc.xref_get_key(page.xref, "Annots")
    if kind == "array":
        kept = [part for part in value.strip("[] ").split(" 0 R") if part.strip()]
        kept = [int(part) for part in kept if int(part) != xref]
        doc.xref_set_key(page.xref, "Annots", "[" + " ".join(f"{x} 0 R" for x in kept) + "]")


def find_text(doc, query: str) -> list[tuple[int, Box]]:
    """Every place where ``query`` is written, as seen on each page.

    Found with the same rules as «Buscar» (accents and capitals do not
    matter, a word split at the end of a line or a phrase that goes on to
    the next line or page is found too; "ñ" is still its own letter), and
    also with the engine's own plain search: what is covered must never be
    less than what the person would find."""
    from app.core.search import search_document

    found: list[tuple[int, Box]] = []
    for number, hits in search_document(doc, query.strip()):
        for hit in hits:
            found += [(number, tuple(rect)) for rect in hit.rects]
            found += [(number + 1, tuple(rect)) for rect in hit.next_rects]
    for number in range(doc.page_count):
        page = doc[number]
        for rect in page.search_for(query.strip()):  # on the page not turned
            seen = (rect * page.rotation_matrix).normalize()
            found.append((number, (seen.x0, seen.y0, seen.x1, seen.y1)))
    return list(dict.fromkeys(found))


def cover_areas(areas) -> CoverData:
    """Cover these boxes: ((page, (x0, y0, x1, y1)), …), as seen on the page."""
    return CoverData(tuple((int(page), tuple(map(float, box))) for page, box in areas))


def cover_text(query: str) -> CoverData:
    """Cover every place where this text is written."""
    return CoverData(query=query)


register_reader("cover_data", CoverData.from_dict)
