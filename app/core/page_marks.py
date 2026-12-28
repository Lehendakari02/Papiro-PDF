"""Page numbers, a header and a footer, a watermark ("COPIA", or a logo) and a
colour for the paper.

Written into the pages themselves as ordinary PDF text and pictures, so Adobe Reader, Edge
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

What goes behind (the colour, or a watermark behind the text) is drawn before
the page. On a page with nothing see-through (a scan, a page of a browser with
its white paper painted) that would not be seen: there it is drawn on top,
multiplied, which looks the same: the white takes the colour and the ink stays.

The letters are Helvetica, which every reader has, with the Windows letters
(WinAnsi): every Spanish letter is there. A letter outside them is written "?".
"""

from __future__ import annotations

import base64
import hashlib
import math
import os
import re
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
PICTURE = "LectorMarksPicture"  # and the first letters of what the picture is
PAPER = "LectorMarksPaper"  # and the colour
FONTS = {
    FONT: "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
    BOLD_FONT: "<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding>>",
}

TOP_LEFT, TOP_CENTER, TOP_RIGHT = "top-left", "top-center", "top-right"
BOTTOM_LEFT, BOTTOM_CENTER, BOTTOM_RIGHT = "bottom-left", "bottom-center", "bottom-right"
CENTER, WHOLE_PAGE = "center", "page"  # for a picture only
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
PICTURE_ROOM = (0.9, 0.9)  # of the page: the biggest a picture in the middle is
LOGO_ROOM = (0.45, 0.16)  # and at the top or at the bottom
MOST_DIGITS = 9
COVERED = 0.5  # with more of the page than this painted, what is behind is not seen


@dataclass(frozen=True)
class Watermark:
    text: str
    color: Color = WATERMARK_COLOR
    opacity: float = 0.3  # 0 cannot be seen, 1 covers what is below
    diagonal: bool = True  # from the lower left corner to the upper right one
    size: float = 0.7  # of the largest that fits on the page (see WATERMARK_SIZES)
    picture: bytes = b""  # a PNG or a JPEG (a logo), instead of the text
    place: str = CENTER  # where the picture goes: CENTER, WHOLE_PAGE or one of PLACES
    behind: bool = False  # behind what the page has

    @property
    def empty(self) -> bool:
        return not self.picture and not self.text.strip()


@dataclass(frozen=True)
class PageMarks:
    """Put page numbers, headers, footers and a watermark on some pages,
    taking away the ones this program put before. Undo puts those back.

    ``texts`` are (place, text) pairs; a text may hold ``PAGE`` and ``TOTAL``.
    The marks go from page ``first`` to page ``last`` (counting from 0, both
    included); page ``first`` is numbered ``start``, with ``digits`` figures at
    least («000001»). ``pages_in_all`` is what ``TOTAL`` says when the numbers
    go on from one document to the next.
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
    background: Color | None = None  # the colour of the paper
    digits: int = 0
    pages_in_all: int = 0

    text_change = True  # the letters of the pages are different afterwards

    @property
    def empty(self) -> bool:
        """Nothing to put: the order only takes away the marks there were."""
        return (
            (self.watermark is None or self.watermark.empty)
            and self.background is None
            and not any(text.strip() for _place, text in self.texts)
        )

    @property
    def total(self) -> int:
        return self.pages_in_all or self.start + self.last - self.first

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
        if self.watermark is not None and self.watermark.place not in _PICTURE_PLACES:
            raise CommandError(f"unknown place: {self.watermark.place}")
        shared: dict[str, int] = {}  # the picture is kept once for all the pages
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
                    _write(doc, number, self, self.start + number - self.first, shared)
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
                "picture": base64.b64encode(mark.picture).decode("ascii"),
                "place": mark.place,
                "behind": mark.behind,
            },
            "first": self.first,
            "last": self.last,
            "start": self.start,
            "font_size": self.font_size,
            "color": list(self.color),
            "distance": self.distance,
            "count": self.count,
            "name": self.name,
            "background": None if self.background is None else list(self.background),
            "digits": self.digits,
            "pages_in_all": self.pages_in_all,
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
                base64.b64decode(mark.get("picture") or ""),
                str(mark.get("place") or CENTER),
                mark.get("behind") is True,
            )
        background = data.get("background")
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
            _color(background) if background else None,
            int(data.get("digits") or 0),
            int(data.get("pages_in_all") or 0),
        )


register_reader("page_marks", PageMarks.from_dict)


_PICTURE_PLACES = (CENTER, WHOLE_PAGE, *PLACES)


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


def filled(text: str, number: int, total: int, digits: int = 0) -> str:
    """A text with the number of its page («000012» with 6 ``digits``) and how
    many there are."""
    for spelling in _PAGE_SPELLINGS:
        text = text.replace(spelling, str(number).zfill(min(digits, MOST_DIGITS)))
    return text.replace(TOTAL, str(total))


def has_number(marks: PageMarks) -> bool:
    """Whether some text changes with the number of the page."""
    return any(spelling in text for _place, text in marks.texts for spelling in _PAGE_SPELLINGS)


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


def forget_the_old(doc) -> bool:
    """Take out what was kept to undo: the numbers, texts and pictures changed
    for others, and the text recognised before. For a copy that is given to
    somebody. Whether there was anything."""
    from app.core import text_layer

    found = False
    pages = [doc.page_xref(number) for number in range(doc.page_count)]
    for page_xref in pages:
        for key in (BEFORE_KEY, text_layer.BEFORE_KEY):
            if doc.xref_get_key(page_xref, key)[0] != "null":
                doc.xref_set_key(page_xref, key, "null")
                found = True
    if not found:
        return False
    # The pictures that no page draws any more: several may share the place
    # where they are named, so what counts is all the pages together.
    named: dict[str, list[int]] = {}
    for number, page_xref in enumerate(pages):
        for image in doc.get_page_images(number):
            if str(image[7]).startswith(PICTURE):
                named.setdefault(image[7], []).append(page_xref)
    if named:
        drawn = set()
        for page_xref in pages:
            for xref in _contents(doc, page_xref):
                data = (doc.xref_stream(xref) or b"").decode("latin-1")
                drawn.update(name for name in named if name in data)
        for name in named.keys() - drawn:
            for page_xref in named[name]:
                holder, key = _resource_place(doc, page_xref, "XObject", name)
                doc.xref_set_key(holder, key, "null")
    return True


# Each piece as it is written: a line that opens it, one of ours and «EMC».
_PIECE = re.compile(
    rb"/Artifact <</Type/Pagination/Subtype/\w+>> BDC\n[^\n]*/LectorMarks[^\n]*\nEMC\n?"
)


def _take_ours_away(doc, page_xref: int) -> None:
    ours = set(_ours(doc, page_xref))
    if ours:
        there = _contents(doc, page_xref)
        left = [xref for xref in there if xref not in ours]
        if len(left) == len(there):  # the page was written whole again («Editar texto»)
            for index, xref in enumerate(there):
                data = doc.xref_stream(xref) or b""
                without = _PIECE.sub(b"", data)
                if without != data:
                    left[index] = _new_stream(doc, without)
        doc.xref_set_key(page_xref, "Contents", _references(left))
    doc.xref_set_key(page_xref, MARKS_KEY, "null")


def _add_resource(doc, page_xref: int, kind: str, name: str, value: str) -> None:
    """Make an object available on the page as ``/kind/name`` (a font, a
    transparency…), without changing the ones it has."""
    holder, key = _resource_place(doc, page_xref, kind, name)
    if doc.xref_get_key(holder, key)[0] != "xref":
        xref = doc.get_new_xref()
        doc.update_object(xref, value)
        doc.xref_set_key(holder, key, f"{xref} 0 R")


def _share_resource(doc, page_xref: int, kind: str, name: str, xref: int) -> None:
    """The same with an object that is there and several pages use."""
    holder, key = _resource_place(doc, page_xref, kind, name)
    if doc.xref_get_key(holder, key)[0] != "xref":
        doc.xref_set_key(holder, key, f"{xref} 0 R")


def _resource_place(doc, page_xref: int, kind: str, name: str) -> tuple[int, str]:
    """The object and the key of ``/kind/name`` in the resources of a page."""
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
    return holder, f"{path}/{name}" if path else name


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


def page_content(
    page_width: float, page_height: float, marks: PageMarks, number: int, covered: bool = False
) -> tuple[str, str]:
    """What one page gets behind what it has and on top of it, as PDF drawing
    instructions in the coordinates of the page as shown, with y going up from
    its lower left corner (the caller turns them into those of the PDF).
    ``covered``: what is behind would not be seen, so all goes on top."""
    behind, over = [], []
    if marks.background is not None:
        (over if covered else behind).extend(
            _paper(page_width, page_height, marks.background, covered)
        )
    mark = marks.watermark
    if mark is not None and not mark.empty:
        draw = _picture if mark.picture else _watermark
        (behind if mark.behind and not covered else over).extend(
            draw(page_width, page_height, mark, mark.behind and covered)
        )
    for place, text in marks.texts:
        text = filled(text, number, marks.total, marks.digits).strip()
        if text:
            over += _line(page_width, page_height, marks, place, text)
    return "\n".join(behind), "\n".join(over)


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


def _opacity_name(opacity: float, multiplied: bool = False) -> str:
    return f"LectorMarksAlpha{round(opacity * 100):d}{'M' if multiplied else ''}"


def _seen(mark: Watermark) -> float:
    return max(0.05, min(1.0, mark.opacity))


def _paper(width: float, height: float, color: Color, multiplied: bool) -> list[str]:
    # A drawing of its own: «Editar líneas y recuadros» does not take the
    # colour of the paper for one more box.
    return [
        "/Artifact <</Type/Pagination/Subtype/Background>> BDC",
        f"q /{_opacity_name(1.0, multiplied)} gs {width:.2f} 0 0 {height:.2f} 0 0 cm "
        f"/{_paper_name(color)} Do Q",
        "EMC",
    ]


def _paper_name(color: Color) -> str:
    return PAPER + "".join(f"{round(max(0.0, min(1.0, part)) * 255):02X}" for part in color)


def _picture_name(picture: bytes) -> str:
    return PICTURE + hashlib.sha256(picture).hexdigest()[:12]


def picture_box(
    width: float, height: float, mark: Watermark, pixels: tuple[int, int]
) -> tuple[float, float, float, float]:
    """Where the picture goes on a page of that size, with y going up: its
    lower left corner, its width and its height."""
    wide, high = max(1, pixels[0]), max(1, pixels[1])
    if mark.place == WHOLE_PAGE:
        # A sheet with a letterhead: the paper of the picture on this one. If
        # they are almost alike, exactly; if not, whole and in the middle.
        across, up = width / wide, height / high
        if abs(across / up - 1) < 0.05:
            return 0.0, 0.0, width, height
        scale = min(across, up)
    else:
        room = PICTURE_ROOM if mark.place == CENTER else LOGO_ROOM
        scale = min(width * room[0] / wide, height * room[1] / high)
        scale *= max(0.1, min(1.0, mark.size))
    wide, high = wide * scale, high * scale
    if mark.place in (WHOLE_PAGE, CENTER):
        return (width - wide) / 2, (height - high) / 2, wide, high
    top, side = mark.place.split("-")
    edge = min(POINTS_PER_CM, width / 10, height / 10)
    x = {"left": edge, "center": (width - wide) / 2, "right": width - edge - wide}[side]
    return x, height - edge - high if top == "top" else edge, wide, high


def _picture(width: float, height: float, mark: Watermark, multiplied: bool) -> list[str]:
    from app.core.pictures import size_of_picture

    x, y, wide, high = picture_box(width, height, mark, size_of_picture(mark.picture))
    return [
        "/Artifact <</Type/Pagination/Subtype/Watermark>> BDC",
        f"q /{_opacity_name(_seen(mark), multiplied)} gs {wide:.2f} 0 0 {high:.2f} {x:.2f} {y:.2f} "
        f"cm /{_picture_name(mark.picture)} Do Q",
        "EMC",
    ]


def _watermark(width: float, height: float, mark: Watermark, multiplied: bool) -> list[str]:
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
    return [
        "/Artifact <</Type/Pagination/Subtype/Watermark>> BDC",
        f"q /{_opacity_name(_seen(mark), multiplied)} gs BT "
        f"/{BOLD_FONT} {size:.2f} Tf {_rgb(mark.color)} rg "
        f"{a:.5f} {b:.5f} {c:.5f} {d:.5f} {e:.2f} {f:.2f} Tm ({_escaped(data)}) Tj ET Q",
        "EMC",
    ]


def covered(page) -> bool:
    """Whether the page is painted all over (a scan, a picture of a page, the
    white paper some programs draw): what is behind would not be seen."""
    try:
        zoom = 60 / max(1.0, page.rect.width, page.rect.height)
        import pymupdf

        matrix = pymupdf.Matrix(zoom, zoom)
        picture = page.get_pixmap(matrix=matrix, alpha=True, annots=False)
        opaque = sum(value > 250 for value in picture.samples[picture.n - 1 :: picture.n])
        return opaque > COVERED * picture.width * picture.height
    except Exception:  # a damaged page: on top it is surely seen
        return True


def _picture_xref(doc, picture: bytes) -> int:
    from pymupdf import mupdf

    image = mupdf.fz_new_image_from_buffer(mupdf.fz_new_buffer_from_copied_data(picture))
    return mupdf.pdf_to_num(mupdf.pdf_add_image(mupdf.pdf_document_from_fz_document(doc), image))


def _write(
    doc, number: int, marks: PageMarks, shown_number: int, shared: dict[str, int] | None = None
) -> None:
    shared = {} if shared is None else shared
    page = doc[number]
    page_xref = page.xref
    rect = page.rect  # as shown
    # From the page as shown with y going up, to the PDF.
    flip = _up_to_shown(rect.height)
    a, b, c, d, e, f = flip * _to_pdf(doc, page)
    mark = marks.watermark if marks.watermark is not None and not marks.watermark.empty else None
    needs_behind = marks.background is not None or (mark is not None and mark.behind)
    on_top = needs_behind and covered(page)
    behind, over = page_content(rect.width, rect.height, marks, shown_number, on_top)
    if not behind and not over:
        return
    for name, value in FONTS.items():
        _add_resource(doc, page_xref, "Font", name, value)
    looks = []
    if marks.background is not None:
        looks.append((1.0, on_top))
        name = _paper_name(marks.background)
        if name not in shared:
            shared[name] = doc.get_new_xref()
            doc.update_object(shared[name], "<</Type/XObject/Subtype/Form/BBox[0 0 1 1]>>")
            paint = f"{_rgb(marks.background)} rg 0 0 1 1 re f"
            doc.update_stream(shared[name], paint.encode("ascii"))
        _share_resource(doc, page_xref, "XObject", name, shared[name])
    if mark is not None:
        looks.append((_seen(mark), mark.behind and on_top))
        if mark.picture:
            name = _picture_name(mark.picture)
            if name not in shared:
                shared[name] = _picture_xref(doc, mark.picture)
            _share_resource(doc, page_xref, "XObject", name, shared[name])
    for opacity, multiplied in looks:
        blend = "/BM/Multiply" if multiplied else ""
        _add_resource(
            doc,
            page_xref,
            "ExtGState",
            _opacity_name(opacity, multiplied),
            f"<</Type/ExtGState/ca {opacity:.2f}/CA {opacity:.2f}{blend}>>",
        )
    place = f"q\n{a:.6f} {b:.6f} {c:.6f} {d:.6f} {e:.4f} {f:.4f} cm\n"
    before = _contents(doc, page_xref)
    # What was on the page is closed in "q … Q", so that whatever it left
    # changed (where the drawing starts, its colours…) does not move ours.
    opening = _new_stream(doc, (f"{place}{behind}\nQ\nq\n" if behind else "q\n").encode("latin-1"))
    ours = _new_stream(doc, (f"Q\n{place}{over}\nQ\n" if over else "Q\n").encode("latin-1"))
    doc.xref_set_key(page_xref, "Contents", _references([opening, *before, ours]))
    doc.xref_set_key(page_xref, MARKS_KEY, _references([opening, ours]))


def _up_to_shown(height: float):
    import pymupdf

    return pymupdf.Matrix(1, 0, 0, -1, 0, height)


# ---- whether it falls on something already there --------------------------------

LOOKED_AT = 200 * 1024 * 1024  # bytes: a bigger document is not looked at
SEEN_ZOOM = 1.0  # dots of the picture looked at, each point
_CONTRAST = 40  # greys between the lightest and the darkest dot of a clean place
_AIR = 1.5  # points round the letters that have to be clean too


def text_boxes(marks: PageMarks, width: float, height: float, number: int) -> list[tuple]:
    """Where each text goes on a page as it is shown: (x0, y0, x1, y1), with y
    going down, in points."""
    font = _font()
    found = []
    for place, text in marks.texts:
        text = filled(text, number, marks.total, marks.digits).strip()
        if not text:
            continue
        line = _line(width, height, marks, place, text)[1]
        words = line.split()
        size, x, y = float(words[2]), float(words[words.index("Tm") - 2]), 0.0
        y = float(words[words.index("Tm") - 1])
        length = font.text_length(_written(text)[1], fontsize=size)
        found.append(
            (x, height - y - CAP_HEIGHT * size, x + length, height - y - font.descender * size)
        )
    return found


class PageLook:
    """The pages of a document as they are, without what this program put, to
    find out whether a number would fall on something written."""

    def __init__(self, path, password: str | None) -> None:
        import pymupdf

        # Read whole: on Windows a file that is open cannot be saved over.
        if os.path.getsize(path) > LOOKED_AT:
            raise CommandError("too big to look at it")
        with open(path, "rb") as file:
            self._doc = pymupdf.open(stream=file.read(), filetype="pdf")
        if self._doc.needs_pass and not self._doc.authenticate(password or ""):
            raise CommandError("needs password")
        self._greys: dict[int, tuple] = {}

    def _grey(self, number: int) -> tuple:
        """(dots, their width, height and stride, width and height in points)"""
        if number not in self._greys:
            import pymupdf

            # Taken away here and not in the copy, that does not know which are
            # ours. The document is never saved.
            _take_ours_away(self._doc, self._doc.page_xref(number))
            with pymupdf.open() as alone:
                alone.insert_pdf(self._doc, from_page=number, to_page=number)
                page = alone[0]
                look = page.get_pixmap(
                    matrix=pymupdf.Matrix(SEEN_ZOOM, SEEN_ZOOM), colorspace=pymupdf.csGRAY
                )
                self._greys[number] = (
                    look.samples, look.width, look.height, look.stride,
                    page.rect.width, page.rect.height,
                )  # fmt: skip
        return self._greys[number]

    def taken(self, marks: PageMarks, number: int) -> bool:
        """Whether any of the texts falls on something the page has."""
        dots, across, down, stride, width, height = self._grey(number)
        for x0, y0, x1, y1 in text_boxes(marks, width, height, marks.start + number - marks.first):
            left = max(0, int((x0 - _AIR) * SEEN_ZOOM))
            right = min(across, int((x1 + _AIR) * SEEN_ZOOM) + 1)
            top, bottom = max(0, int((y0 - _AIR) * SEEN_ZOOM)), int((y1 + _AIR) * SEEN_ZOOM) + 1
            darkest, lightest = 255, 0
            for row in range(top, min(down, bottom)):
                line = dots[row * stride + left : row * stride + right]
                if line:
                    darkest, lightest = min(darkest, min(line)), max(lightest, max(line))
            if lightest - darkest > _CONTRAST:
                return True
        return False

    def first_taken(self, marks: PageMarks) -> int | None:
        """The first of a few pages (looking at all would take long in a big
        document) where a text would fall on something; None if none."""
        last = min(marks.last, self._doc.page_count - 1)
        some = {marks.first, marks.first + 1, marks.first + 2, (marks.first + last) // 2, last - 1}
        for number in sorted({*some, last}):
            if marks.first <= number <= last and self.taken(marks, number):
                return number
        return None

    def free_distance(self, marks: PageMarks) -> float | None:
        """A distance to the edge where nothing is in the way: the nearest to
        the one there is, in points. None if there is not."""
        nearest = sorted(
            (step * POINTS_PER_CM / 10 for step in range(4, 41)),
            key=lambda distance: abs(distance - marks.distance),
        )
        for distance in nearest:
            if self.first_taken(replace(marks, distance=distance)) is None:
                return distance
        return None

    def close(self) -> None:
        self._doc.close()


# ---- seeing it before ---------------------------------------------------------


def preview(path, password: str | None, number: int, marks: PageMarks, width: int) -> bytes:
    """A picture (PNG) of one page with the marks, ``width`` pixels wide, to
    show in the window before they are put. The file does not change. Without
    ``path``, on a blank sheet."""
    import pymupdf

    with pymupdf.open(path) if path is not None else pymupdf.open() as source:
        if path is None:
            source.new_page()
        if source.needs_pass and not source.authenticate(password or ""):
            raise CommandError("needs password")
        number = max(0, min(number, source.page_count - 1))
        _take_ours_away(source, source.page_xref(number))  # they will be changed, not kept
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
