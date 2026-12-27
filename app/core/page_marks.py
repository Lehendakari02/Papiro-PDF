"""Page numbers, a header and a footer, and a watermark ("COPIA", "BORRADOR"…).

Written into the pages themselves as ordinary PDF text, so Adobe Reader, Edge
and every other reader show them the same and they are printed. Each piece is
marked as page furniture (``/Artifact`` with ``/Pagination``, as Adobe
Acrobat does): screen readers skip it and Acrobat knows it is a header, a
footer or a watermark.

Written as an order (see ``app.core.commands``), so it goes into the journal,
is saved when the user saves and Deshacer takes it back. One order is about
the whole document: it first takes away the marks this program put before (on
any page) and then puts the new ones. Putting them again after adding or
taking pages away numbers the pages anew instead of writing a second number
on top; an order with nothing to put («Quitar») only takes them away.

Like the invisible text of ``app.core.text_layer``, each page with marks gets
content streams of its own and a note of which are ours (``/LectorPDFMarks``);
how the page was before (its list of contents and our notes) is kept in an
object of its own (``/LectorPDFMarksBefore``) so that Deshacer puts back
exactly that. Marks of other programs (an Acrobat header) are never touched.

The letters are Helvetica, which every reader has, with the Windows letters
(WinAnsi): every Spanish letter is there. A letter outside them is written "?".
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from app.core.commands import Color, CommandError, new_name, register_reader
from app.core.i18n import N_
from app.core.text_layer import (
    ENCODING,
    _contents,
    _escaped,
    _inherited_resources,
    _new_stream,
    _raw,
    _references,
)

MARKS_KEY = "LectorPDFMarks"  # on the page: the content streams that are ours
BEFORE_KEY = "LectorPDFMarksBefore"  # on the page: how it was before the last order
ID_KEY = "LectorPDFMarksId"  # on the page: the name of the order that changed it last
FONT = "LectorMarks"  # the names of our fonts in the page's resources
BOLD_FONT = "LectorMarksBold"
FONTS = {
    FONT: "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
    BOLD_FONT: "<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding>>",
}

TOP_LEFT, TOP_CENTER, TOP_RIGHT = "top-left", "top-center", "top-right"
BOTTOM_LEFT, BOTTOM_CENTER, BOTTOM_RIGHT = "bottom-left", "bottom-center", "bottom-right"
PLACES = (TOP_LEFT, TOP_CENTER, TOP_RIGHT, BOTTOM_LEFT, BOTTOM_CENTER, BOTTOM_RIGHT)

# What a text may hold that changes on every page. «{pagina}» (without the
# accent) works too: not everyone writes it.
PAGE, TOTAL = "{página}", "{total}"
_PAGE_SPELLINGS = (PAGE, "{pagina}", "{Página}", "{Pagina}", "{page}", "{Page}")

# The ways of writing the number offered in the window, each as a text (the
# window shows them translated: «Page {página} of {total}»).
NUMBER_STYLES = (
    PAGE,
    N_("Página {página}"),
    N_("Página {página} de {total}"),
    N_("{página} de {total}"),
    f"{PAGE} / {TOTAL}",
    f"- {PAGE} -",
)
GAP = "     "  # between two texts that go in the same place

POINTS_PER_CM = 72 / 2.54
TEXT_COLOR: Color = (0.0, 0.0, 0.0)
WATERMARK_COLOR: Color = (0.55, 0.55, 0.55)
SMALLEST, LARGEST = 5.0, 72.0  # the size of the letters of a header, in points
CAP_HEIGHT = 0.718  # Helvetica's capital letters, at size 1
WATERMARK_SIZES = (0.45, 0.7, 1.0)  # small, medium, big: of the largest that fits


@dataclass(frozen=True)
class Watermark:
    text: str
    color: Color = WATERMARK_COLOR
    opacity: float = 0.3  # 0 cannot be seen, 1 covers what is below
    diagonal: bool = True  # from the lower left corner to the upper right one
    size: float = 0.7  # of the largest that fits on the page (see WATERMARK_SIZES)


@dataclass(frozen=True)
class PageMarks:
    """Put page numbers, headers, footers and a watermark on some pages,
    taking away the ones this program put before. Undo puts those back.

    ``texts`` are (place, text) pairs; a text may hold ``PAGE`` and ``TOTAL``.
    The marks go from page ``first`` to page ``last`` (counting from 0, both
    included); page ``first`` is numbered ``start``.
    """

    texts: tuple[tuple[str, str], ...] = ()
    watermark: Watermark | None = None
    first: int = 0
    last: int = 0
    start: int = 1
    font_size: float = 10.0
    color: Color = TEXT_COLOR
    distance: float = POINTS_PER_CM  # from the edge of the page to the text
    count: int = 0  # the pages the document had (every one may change)
    name: str = field(default_factory=new_name)

    text_change = True  # the letters of the pages are different afterwards

    @property
    def empty(self) -> bool:
        """Nothing to put: the order only takes away the marks there were."""
        return not self.watermark and not any(text.strip() for _place, text in self.texts)

    @property
    def total(self) -> int:
        return self.start + self.last - self.first

    def pages(self) -> list[int]:
        return list(range(self.count))

    def apply(self, doc) -> list[int]:
        if any(_id(doc, doc.page_xref(number)) == self.name for number in range(doc.page_count)):
            return self.pages()  # carried out before (and saved): recovered twice
        if not self.empty and not 0 <= self.first <= self.last < doc.page_count:
            raise CommandError("no such pages")
        for place, _text in self.texts:
            if place not in PLACES:
                raise CommandError(f"unknown place: {place}")
        try:
            for number in range(doc.page_count):
                page_xref = doc.page_xref(number)
                wanted = not self.empty and self.first <= number <= self.last
                if not wanted and not _ours(doc, page_xref):
                    continue
                _remember(doc, page_xref)
                doc.xref_set_key(page_xref, ID_KEY, f"/{self.name}")
                _take_ours_away(doc, page_xref)
                if wanted:
                    _write(doc, number, self, self.start + number - self.first)
        except CommandError:
            self.undo(doc)
            raise
        except Exception as error:  # PyMuPDF raises several unrelated error types
            self.undo(doc)  # all or nothing
            raise CommandError(f"cannot put the page numbers: {error}") from error
        return self.pages()

    def undo(self, doc) -> list[int]:
        for number in range(doc.page_count):
            page_xref = doc.page_xref(number)
            if _id(doc, page_xref) == self.name:
                _put_back(doc, page_xref)
        return self.pages()

    def to_dict(self) -> dict:
        mark = self.watermark
        return {
            "what": "page_marks",
            "texts": [list(pair) for pair in self.texts],
            "watermark": None
            if mark is None
            else {
                "text": mark.text,
                "color": list(mark.color),
                "opacity": mark.opacity,
                "diagonal": mark.diagonal,
                "size": mark.size,
            },
            "first": self.first,
            "last": self.last,
            "start": self.start,
            "font_size": self.font_size,
            "color": list(self.color),
            "distance": self.distance,
            "count": self.count,
            "name": self.name,
        }

    @classmethod
    def from_dict(cls, data: dict) -> PageMarks:
        mark = data.get("watermark")
        watermark = None
        if mark is not None:
            watermark = Watermark(
                str(mark["text"]),
                _color(mark["color"]),
                float(mark["opacity"]),
                bool(mark["diagonal"]),
                float(mark["size"]),
            )
        return cls(
            tuple((str(place), str(text)) for place, text in data["texts"]),
            watermark,
            int(data["first"]),
            int(data["last"]),
            int(data["start"]),
            float(data["font_size"]),
            _color(data["color"]),
            float(data["distance"]),
            int(data["count"]),
            str(data["name"]),
        )


register_reader("page_marks", PageMarks.from_dict)


def _color(values) -> Color:
    red, green, blue = (float(value) for value in values)
    return (red, green, blue)


def remove_all(count: int) -> PageMarks:
    """The order that only takes away the marks this program put."""
    return PageMarks(count=count)


def page_number_text(style: str) -> str:
    """A way of writing the number (one of ``NUMBER_STYLES``), as shown in
    the window: «Página 1 de 12»."""
    return style.replace(PAGE, "1").replace(TOTAL, "12")


def place_texts(pairs) -> tuple[tuple[str, str], ...]:
    """(place, text) pairs with at most one text per place: two texts for
    the same place go side by side. Empty texts are left out."""
    joined: dict[str, str] = {}
    for place, text in pairs:
        text = " ".join(str(text).split())
        if not text:
            continue
        joined[place] = f"{joined[place]}{GAP}{text}" if place in joined else text
    return tuple((place, joined[place]) for place in PLACES if place in joined)


def filled(text: str, number: int, total: int) -> str:
    """A text with the number of its page and how many there are."""
    for spelling in _PAGE_SPELLINGS:
        text = text.replace(spelling, str(number))
    return text.replace(TOTAL, str(total))


def has_marks(doc) -> bool:
    """Whether some page has marks this program put.

    Never raises: it is asked on opening every document, and a damaged one
    that MuPDF repairs ("bad xref" for a page) must still open.
    """
    if not getattr(doc, "is_pdf", False):
        return False
    try:
        return any(_ours(doc, doc.page_xref(number)) for number in range(doc.page_count))
    except Exception:  # PyMuPDF raises several unrelated error types
        return False


# ---- on the page ------------------------------------------------------------


def _id(doc, page_xref: int) -> str:
    kind, value = doc.xref_get_key(page_xref, ID_KEY)
    return value[1:] if kind == "name" else ""


def _ours(doc, page_xref: int) -> list[int]:
    kind, value = doc.xref_get_key(page_xref, MARKS_KEY)
    if kind == "array":
        return [int(part) for part in value.strip("[]").split()[::3] if part.isdigit()]
    return []


def _remember(doc, page_xref: int) -> None:
    note = doc.get_new_xref()
    doc.update_object(
        note,
        f"<</Contents {_raw(doc, page_xref, 'Contents')} "
        f"/Marks {_raw(doc, page_xref, MARKS_KEY)} "
        f"/Before {_raw(doc, page_xref, BEFORE_KEY)} "
        f"/Id {_raw(doc, page_xref, ID_KEY)}>>",
    )
    doc.xref_set_key(page_xref, BEFORE_KEY, f"{note} 0 R")


def _put_back(doc, page_xref: int) -> None:
    kind, value = doc.xref_get_key(page_xref, BEFORE_KEY)
    if kind != "xref":
        return
    note = int(value.split()[0])
    for key, page_key in (
        ("Contents", "Contents"),
        ("Marks", MARKS_KEY),
        ("Id", ID_KEY),
        ("Before", BEFORE_KEY),  # last: it is the note being read
    ):
        doc.xref_set_key(page_xref, page_key, _raw(doc, note, key))


def _take_ours_away(doc, page_xref: int) -> None:
    ours = set(_ours(doc, page_xref))
    if ours:
        left = [xref for xref in _contents(doc, page_xref) if xref not in ours]
        doc.xref_set_key(page_xref, "Contents", _references(left))
    doc.xref_set_key(page_xref, MARKS_KEY, "null")


def _add_resource(doc, page_xref: int, kind: str, name: str, value: str) -> None:
    """Make an object available on the page as ``/kind/name`` (a font, a
    transparency…), without changing the ones it has."""
    found, written = doc.xref_get_key(page_xref, "Resources")
    if found == "xref":
        holder, path = int(written.split()[0]), kind
    else:
        if found != "dict":  # taken from the tree of pages: the page gets its own copy
            doc.xref_set_key(page_xref, "Resources", _inherited_resources(doc, page_xref))
        holder, path = page_xref, f"Resources/{kind}"
    found, written = doc.xref_get_key(holder, path)
    if found == "xref":
        holder, path = int(written.split()[0]), ""
    elif found != "dict":
        doc.xref_set_key(holder, path, "<<>>")
    key = f"{path}/{name}" if path else name
    if doc.xref_get_key(holder, key)[0] != "xref":
        xref = doc.get_new_xref()
        doc.update_object(xref, value)
        doc.xref_set_key(holder, key, f"{xref} 0 R")


_MEASURES: dict[str, object] = {}


def _font(bold: bool = False):
    """Helvetica's measures (``pymupdf.get_text_length`` takes "ñ" as having no width)."""
    import pymupdf

    key = "hebo" if bold else "helv"
    if key not in _MEASURES:
        _MEASURES[key] = pymupdf.Font(key)
    return _MEASURES[key]


def _written(text: str) -> tuple[bytes, str]:
    """The letters as the PDF writes them, and as they are then read."""
    data = text.encode(ENCODING, "replace")
    return data, data.decode(ENCODING)


def _to_pdf(doc, page):
    """From the page as it is shown (y going down from its top left corner,
    turned as the reader shows it) to the coordinates the PDF writes.

    Not ``page.transformation_matrix``: on a page that is cut (/CropBox) and
    turned (/Rotate) it forgets where the cut is.
    """
    import pymupdf

    from app.core.margins import _box

    box = _box(doc, page, "CropBox") or _box(doc, page, "MediaBox")
    media = _box(doc, page, "MediaBox")
    if box is None:
        rect = page.mediabox
        box = [rect.x0, rect.y0, rect.x1, rect.y1]
    if media is not None:  # what is seen is the cut inside the paper
        box = [
            max(min(box[0], box[2]), min(media[0], media[2])),
            max(min(box[1], box[3]), min(media[1], media[3])),
            min(max(box[0], box[2]), max(media[0], media[2])),
            min(max(box[1], box[3]), max(media[1], media[3])),
        ]
    x0, y1 = min(box[0], box[2]), max(box[1], box[3])
    # Where a unit of the PDF is worth several points, it is shown that big.
    kind, value = doc.xref_get_key(page.xref, "UserUnit")
    unit = float(value) if kind in ("int", "float") and float(value) > 0 else 1.0
    small = 1 / unit
    return page.derotation_matrix * pymupdf.Matrix(small, 0, 0, -small, x0, y1)


def page_content(page_width: float, page_height: float, marks: PageMarks, number: int) -> str:
    """What one page gets, as PDF drawing instructions in the coordinates of
    the page as shown, with y going up from its lower left corner (the
    caller turns them into those of the PDF)."""
    lines = []
    mark = marks.watermark
    if mark is not None and mark.text.strip():
        lines += _watermark(page_width, page_height, mark)
    for place, text in marks.texts:
        text = filled(text, number, marks.total).strip()
        if text:
            lines += _line(page_width, page_height, marks, place, text)
    return "\n".join(lines)


def _rgb(color: Color) -> str:
    return " ".join(f"{max(0.0, min(1.0, value)):.3f}" for value in color)


def _line(width: float, height: float, marks: PageMarks, place: str, text: str) -> list[str]:
    data, read = _written(text)
    font = _font()
    size = max(SMALLEST, min(LARGEST, marks.font_size))
    room = width - 2 * marks.distance
    length = font.text_length(read, fontsize=size)
    if length > room > 0:  # too long for the page: smaller letters
        size = max(1.0, size * room / length)
        length = font.text_length(read, fontsize=size)
    top, side = place.split("-")
    x = {
        "left": marks.distance,
        "center": (width - length) / 2,
        "right": width - marks.distance - length,
    }[side]
    if top == "top":
        y = height - marks.distance - CAP_HEIGHT * size  # the baseline, y going up
    else:
        y = marks.distance - font.descender * size
    subtype = "Header" if top == "top" else "Footer"
    return [
        f"/Artifact <</Type/Pagination/Subtype/{subtype}>> BDC",
        f"BT /{FONT} {size:.2f} Tf {_rgb(marks.color)} rg 1 0 0 1 {x:.2f} {y:.2f} Tm "
        f"({_escaped(data)}) Tj ET",
        "EMC",
    ]


def watermark_size(width: float, height: float, mark: Watermark) -> float:
    """The size of the letters of a watermark on a page of that size."""
    _data, read = _written(" ".join(mark.text.split()))
    length = _font(bold=True).text_length(read, fontsize=1)
    if length <= 0:
        return 0.0
    along = math.hypot(width, height) if mark.diagonal else width
    biggest = min(0.75 * along / length, 0.4 * min(width, height) / CAP_HEIGHT)
    return max(1.0, biggest * max(0.1, min(1.0, mark.size)))


def _opacity_name(opacity: float) -> str:
    return f"LectorMarksAlpha{round(opacity * 100):d}"


def _watermark(width: float, height: float, mark: Watermark) -> list[str]:
    import pymupdf

    text = " ".join(mark.text.split())
    data, read = _written(text)
    size = watermark_size(width, height, mark)
    length = _font(bold=True).text_length(read, fontsize=size)
    angle = math.degrees(math.atan2(height, width)) if mark.diagonal else 0.0
    # The middle of the letters on the middle of the page, turned about it.
    place = (
        pymupdf.Matrix(1, 0, 0, 1, -length / 2, -CAP_HEIGHT * size / 2)
        * pymupdf.Matrix(angle)
        * pymupdf.Matrix(1, 0, 0, 1, width / 2, height / 2)
    )
    a, b, c, d, e, f = place
    opacity = max(0.05, min(1.0, mark.opacity))
    return [
        "/Artifact <</Type/Pagination/Subtype/Watermark>> BDC",
        f"q /{_opacity_name(opacity)} gs BT /{BOLD_FONT} {size:.2f} Tf {_rgb(mark.color)} rg "
        f"{a:.5f} {b:.5f} {c:.5f} {d:.5f} {e:.2f} {f:.2f} Tm ({_escaped(data)}) Tj ET Q",
        "EMC",
    ]


def _write(doc, number: int, marks: PageMarks, shown_number: int) -> None:
    page = doc[number]
    page_xref = page.xref
    rect = page.rect  # as shown
    # From the page as shown with y going up, to the PDF.
    flip = _up_to_shown(rect.height)
    a, b, c, d, e, f = flip * _to_pdf(doc, page)
    content = page_content(rect.width, rect.height, marks, shown_number)
    if not content:
        return
    for name, value in FONTS.items():
        _add_resource(doc, page_xref, "Font", name, value)
    mark = marks.watermark
    if mark is not None and mark.text.strip():
        opacity = max(0.05, min(1.0, mark.opacity))
        _add_resource(
            doc,
            page_xref,
            "ExtGState",
            _opacity_name(opacity),
            f"<</Type/ExtGState/ca {opacity:.2f}/CA {opacity:.2f}>>",
        )
    stream = f"Q\nq\n{a:.6f} {b:.6f} {c:.6f} {d:.6f} {e:.4f} {f:.4f} cm\n{content}\nQ\n"
    before = _contents(doc, page_xref)
    # What was on the page is closed in "q … Q", so that whatever it left
    # changed (where the drawing starts, its colours…) does not move ours.
    opening = _new_stream(doc, b"q\n")
    ours = _new_stream(doc, stream.encode("latin-1"))
    doc.xref_set_key(page_xref, "Contents", _references([opening, *before, ours]))
    doc.xref_set_key(page_xref, MARKS_KEY, _references([opening, ours]))


def _up_to_shown(height: float):
    import pymupdf

    return pymupdf.Matrix(1, 0, 0, -1, 0, height)


# ---- seeing it before ---------------------------------------------------------


def preview(path, password: str | None, number: int, marks: PageMarks, width: int) -> bytes:
    """A picture (PNG) of one page with the marks, ``width`` pixels wide, to
    show in the window before they are put. The file does not change."""
    import pymupdf

    with pymupdf.open(path) as source:
        if source.needs_pass and not source.authenticate(password or ""):
            raise CommandError("needs password")
        number = max(0, min(number, source.page_count - 1))
        with pymupdf.open() as doc:
            doc.insert_pdf(source, from_page=number, to_page=number, annots=True)
            shown = (
                marks.start + number - marks.first
                if marks.first <= number <= marks.last
                else marks.start
            )
            single = replace(marks, first=0, last=0, start=shown, count=1)
            single = replace(single, texts=tuple(_fixed_total(single.texts, marks.total)))
            if not single.empty:
                _write(doc, 0, single, shown)
            page = doc[0]
            zoom = width / max(1.0, page.rect.width)
            return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")


def _fixed_total(texts, total: int):
    for place, text in texts:
        yield place, text.replace(TOTAL, str(total))
