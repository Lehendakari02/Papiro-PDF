"""Sticky notes and text boxes: the orders that put, change and remove them.

Both are ordinary PDF annotations, so Adobe Reader, Edge and any other viewer
show them the same:

- a **note** is a "Text" annotation: a small icon on the page that holds a text;
- a **text box** is a "FreeText" annotation: text written on the page itself.

Text boxes use only the three families every PDF reader has built in (without
serifs, with serifs and typewriter), each in its normal and its bold weight, upright or in italics.
Any other font would have to travel inside the file as a drawing to look the
same elsewhere.

A text box is as wide as its longest line, or as wide as it was made by hand:
then its text is cut into lines to fit. The lines are cut here, with the real
widths of the letters, so the box looks the same in every viewer. What only
this program needs to put a box again just the same (the width chosen and the
weight) is kept in the annotation under keys of its own.

A text box with an arrow to what it is about is a **callout** ("FreeTextCallout"
in the PDF): the same text box, with a frame, white paper behind and the tip of
its arrow (``AddTextBox.tip``).

Changing or removing one is also an order, built on the order that would put
it: ``Remove`` takes it away and ``Replace`` swaps it for another. That needs
everything the annotation is made of, which ``page_notes`` reads back from the
document; so only the notes and boxes made by this program can be changed
(the ones of other programs carry things this program would lose).
"""

import functools
import json
import re
from dataclasses import dataclass

from app.core import callouts, symbols
from app.core.commands import (
    HIGHLIGHT,
    MARKUP_KINDS,
    NAME_PREFIX,
    SQUIGGLY,
    UNDERLINE,
    Color,
    Command,
    CommandError,
    command_from_dict,
    find_annotation,
    new_name,
    register_reader,
)
from app.core.conversations import Message, conversation_of, is_an_answer
from app.core.foreign import Foreign, families_of, foreign_of, key_of
from app.core.search import Rect

NOTE = "note"
TEXT_BOX = "text_box"

NOTE_COLOR: Color = (1.0, 0.82, 0.2)  # sticky-note yellow
NOTE_SIZE = 16.0  # side of the icon, in points (the engine draws it this size)

SANS = "sans"
SERIF = "serif"
MONO = "mono"
# The fonts every PDF reader has, by the names PyMuPDF gives them.
FONTS = {SANS: "Helv", SERIF: "TiRo", MONO: "Cour"}
# Their other looks, by (font, bold, italic): the name PyMuPDF measures with and
# the one PDF readers know.
OTHER_FONTS = {
    (SANS, True, False): ("hebo", "Helvetica-Bold"),
    (SERIF, True, False): ("tibo", "Times-Bold"),
    (MONO, True, False): ("cobo", "Courier-Bold"),
    (SANS, False, True): ("heit", "Helvetica-Oblique"),
    (SERIF, False, True): ("tiit", "Times-Italic"),
    (MONO, False, True): ("coit", "Courier-Oblique"),
    (SANS, True, True): ("hebi", "Helvetica-BoldOblique"),
    (SERIF, True, True): ("tibi", "Times-BoldItalic"),
    (MONO, True, True): ("cobi", "Courier-BoldOblique"),
}
ITALIC_LEAN = 0.21  # how far the symbols lean in italics (their font is only upright)
# Where the document keeps the font of the symbols, normal and bold. The font of
# version 0.6 and earlier (a smaller one, with other numbers for its drawings)
# was kept under "LectorPDFSymbols": texts written with it keep it.
SYMBOL_FONT_KEYS = {False: "LectorPDFSymbols2", True: "LectorPDFSymbols2Bold"}
SYMBOL_FONT_KEY = SYMBOL_FONT_KEYS[False]
WIDTH_KEY = "LectorPDFWidth"  # where the annotation keeps a width chosen by hand
BOLD_KEY = "LectorPDFBold"
ITALIC_KEY = "LectorPDFItalic"
MARKS_KEY = "LectorPDFMarks"  # what is highlighted, underlined or struck out inside
LINE_KEY = "LectorPDFLine"  # the colour of the frame and the arrow of a callout
MULTIPLY = "LectorPDFMultiply"  # how a highlight is laid under the letters
TEXT_COLOR: Color = (0.1, 0.1, 0.1)
TEXT_SIZE = 12.0
CALLOUT = "callout"  # the tool that puts a text with an arrow
CALLOUT_COLOR: Color = (0.85, 0.15, 0.15)  # pen red, like the shapes
CALLOUT_WIDTH = 1.5
MIN_SIZE, MAX_SIZE = 6.0, 72.0

LINE_HEIGHT = 1.25  # of the size of the letter
PADDING = 2.0  # points between the text and the edge of its box
# Room to spare, so that the engine never pushes the last word to another line.
WIDTH_SLACK = 1.02
MIN_BOX_WIDTH = 40.0
MAX_BOX_WIDTH = 5000.0
PAGE_MARGIN = 4.0


@dataclass(frozen=True)
class BoxMark:
    """Part of the text of a text box highlighted, underlined or struck out:
    the letters from ``start`` to ``end`` (as in the text it keeps)."""

    start: int
    end: int
    kind: str  # one of MARKUP_KINDS
    color: Color

    def to_list(self) -> list:
        return [self.start, self.end, self.kind, *(round(c, 4) for c in self.color)]

    @classmethod
    def from_list(cls, values) -> "BoxMark":
        start, end, kind, *color = values
        if kind not in MARKUP_KINDS or len(color) != 3:
            raise ValueError(f"not a mark: {values}")
        return cls(int(start), int(end), str(kind), _color(color))


def tidy_marks(marks, length: int) -> tuple[BoxMark, ...]:
    """The marks inside a text of ``length`` letters, in order, the empty ones out."""
    kept = []
    for mark in marks:
        start, end = max(0, mark.start), min(length, mark.end)
        if start < end and mark.kind in MARKUP_KINDS:
            kept.append(BoxMark(start, end, mark.kind, mark.color))
    return tuple(sorted(kept, key=lambda m: (m.start, m.end, m.kind)))


def marks_after_edit(old: str, new: str, marks) -> tuple[BoxMark, ...]:
    """The marks of ``old`` moved to where their letters are in ``new``.

    What was written before and after the part that changed keeps its marks;
    a mark inside the part that changed shrinks to what is left of it.
    """
    if old == new or not marks:
        return tidy_marks(marks, len(new))
    same_start = 0
    while same_start < min(len(old), len(new)) and old[same_start] == new[same_start]:
        same_start += 1
    same_end = 0
    while (
        same_end < min(len(old), len(new)) - same_start
        and old[len(old) - 1 - same_end] == new[len(new) - 1 - same_end]
    ):
        same_end += 1
    old_stop, new_stop = len(old) - same_end, len(new) - same_end

    def moved(place: int, is_end: bool) -> int:
        if place <= same_start:
            return place
        if place >= old_stop:
            return place + new_stop - old_stop
        return new_stop if is_end else same_start  # inside the part that changed

    kept = [
        BoxMark(moved(mark.start, False), moved(mark.end, True), mark.kind, mark.color)
        for mark in marks
    ]
    return tidy_marks(kept, len(new))


def without_mark(marks, start: int, end: int, kind: str) -> tuple[BoxMark, ...]:
    """The marks with no ``kind`` left between ``start`` and ``end``."""
    kept: list[BoxMark] = []
    for mark in marks:
        if mark.kind != kind or mark.end <= start or mark.start >= end:
            kept.append(mark)
            continue
        if mark.start < start:
            kept.append(BoxMark(mark.start, start, kind, mark.color))
        if mark.end > end:
            kept.append(BoxMark(end, mark.end, kind, mark.color))
    return tuple(sorted(kept, key=lambda m: (m.start, m.end, m.kind)))


def with_mark(marks, start: int, end: int, kind: str, color: Color) -> tuple[BoxMark, ...]:
    """The marks with ``start`` to ``end`` marked with ``kind`` in ``color``
    (taking the place of an earlier mark of that kind there)."""
    kept = list(without_mark(marks, start, end, kind))
    # Joined to a neighbour of the same kind and colour: one mark, not pieces.
    for mark in list(kept):
        if (
            mark.kind == kind
            and mark.color == tuple(color)
            and mark.start <= end
            and start <= mark.end
        ):
            kept.remove(mark)
            start, end = min(start, mark.start), max(end, mark.end)
    kept.append(BoxMark(start, end, kind, tuple(color)))
    return tuple(sorted(kept, key=lambda m: (m.start, m.end, m.kind)))


@dataclass(frozen=True)
class AddNote:
    """Stick a note on a page: an icon at ``point`` that holds ``text``."""

    page: int
    point: tuple[float, float]  # top left of the icon, as the page is shown
    text: str
    color: Color
    name: str

    def pages(self) -> list[int]:
        return [self.page]

    def apply(self, doc) -> list[int]:
        import pymupdf

        try:
            page = doc[self.page]
            if find_annotation(page, self.name) is None:
                x, y = self.point
                shown = pymupdf.Rect(x, y, x + NOTE_SIZE, y + NOTE_SIZE)
                rect = (shown * page.derotation_matrix).normalize()
                annotation = page.add_text_annot(rect.tl, self.text, icon="Note")
                off = rect.tl - annotation.rect.tl
                if abs(off.x) > 0.01 or abs(off.y) > 0.01:
                    # On a turned page the engine puts the icon to another side
                    # of the point: put it again, moved by that much.
                    page.delete_annot(annotation)
                    annotation = page.add_text_annot(rect.tl + off, self.text, icon="Note")
                annotation.set_colors(stroke=self.color)
                annotation.update()
                doc.xref_set_key(annotation.xref, "NM", f"({self.name})")
        except Exception as error:  # PyMuPDF raises several unrelated error types
            raise CommandError(f"cannot put the note: {error}") from error
        return self.pages()

    def undo(self, doc) -> list[int]:
        return _remove(doc, self.page, self.name)

    def to_dict(self) -> dict:
        return {
            "what": "add_note",
            "page": self.page,
            "point": list(self.point),
            "text": self.text,
            "color": list(self.color),
            "name": self.name,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AddNote":
        x, y = (float(value) for value in data["point"])
        return cls(
            int(data["page"]), (x, y), str(data["text"]), _color(data["color"]), str(data["name"])
        )


@dataclass(frozen=True)
class AddTextBox:
    """Write text on a page, from ``origin`` to the right and down."""

    page: int
    origin: tuple[float, float]  # top left of the box, as the page is shown
    text: str
    font: str  # one of FONTS
    size: float
    color: Color
    name: str
    width: float = 0.0  # of the box, chosen by hand; 0: as wide as its longest line
    bold: bool = False
    marks: tuple[BoxMark, ...] = ()
    italic: bool = False
    # A callout: where its arrow points to, as the page is shown, and the
    # colour and thickness of the arrow and the frame.
    tip: tuple[float, float] | None = None
    line_color: Color = CALLOUT_COLOR
    line_width: float = CALLOUT_WIDTH

    # Its letters are searched and selected like those of the page.
    own_text_change = True

    def pages(self) -> list[int]:
        return [self.page]

    def apply(self, doc) -> list[int]:
        import pymupdf

        if self.font not in FONTS:
            raise CommandError(f"unknown font: {self.font}")
        try:
            page = doc[self.page]
            if find_annotation(page, self.name) is None:
                shown_page = page.rect  # as shown: turned pages already count
                text = one_kind_of_line_end(symbols.tidy(self.text))
                spans, shown = box_spans(
                    text,
                    self.font,
                    self.size,
                    self.origin,
                    shown_page.width,
                    self.width,
                    self.bold,
                    self.italic,
                )
                lines = [line for _start, line in spans]
                rect = (pymupdf.Rect(shown) * page.derotation_matrix).normalize()
                # A text with letters no font of ours has (Chinese, Arabic…) is
                # written as the engine can, whole: better than a "?" for them.
                special = symbols.has_symbols(text) and symbols.all_covered(text)
                annotation = page.add_freetext_annot(
                    rect,
                    # The engine writes the plain letters; the symbols come after.
                    "\n".join(_plain(line) for line in lines) if special else "\n".join(lines),
                    fontsize=self.size,
                    fontname=FONTS[self.font],
                    text_color=self.color,
                    border_width=0,
                    rotate=page.rotation,  # upright for the reader on a turned page
                )
                annotation.update()
                xref = annotation.xref
                doc.xref_set_key(xref, "NM", f"({self.name})")
                # PyMuPDF leaves the line of a "callout" that was never asked for.
                doc.xref_set_key(xref, "CL", "null")
                # The text as it was written, not as it was cut into lines.
                doc.xref_set_key(xref, "Contents", pymupdf.get_pdf_str(text))
                if self.width > 0:
                    doc.xref_set_key(xref, WIDTH_KEY, f"{self.width:.2f}")
                marks = tidy_marks(self.marks, len(text))
                if marks:
                    doc.xref_set_key(
                        xref,
                        MARKS_KEY,
                        pymupdf.get_pdf_str(json.dumps([mark.to_list() for mark in marks])),
                    )
                    _draw_marks(
                        doc, xref, spans, marks, self.font, self.size, self.bold, self.italic
                    )
                if self.bold or self.italic:
                    _change_font(doc, xref, self.font, self.bold, self.italic)
                if special:
                    _write_symbols(
                        doc, page, xref, lines, self.font, self.size, self.bold, self.italic
                    )
                if self.tip is not None:
                    _draw_callout(doc, page, xref, self, shown)
        except CommandError:
            raise
        except Exception as error:
            raise CommandError(f"cannot write the text: {error}") from error
        return self.pages()

    def undo(self, doc) -> list[int]:
        return _remove(doc, self.page, self.name)

    def to_dict(self) -> dict:
        return (
            {
                "what": "add_text_box",
                "page": self.page,
                "origin": list(self.origin),
                "text": self.text,
                "font": self.font,
                "size": self.size,
                "color": list(self.color),
                "name": self.name,
            }
            | ({"width": self.width} if self.width > 0 else {})
            | ({"bold": True} if self.bold else {})
            | ({"italic": True} if self.italic else {})
            | ({"marks": [mark.to_list() for mark in self.marks]} if self.marks else {})
            | (
                {
                    "tip": list(self.tip),
                    "line_color": list(self.line_color),
                    "line_width": self.line_width,
                }
                if self.tip is not None
                else {}
            )
        )

    @classmethod
    def from_dict(cls, data: dict) -> "AddTextBox":
        x, y = (float(value) for value in data["origin"])
        return cls(
            int(data["page"]),
            (x, y),
            str(data["text"]),
            str(data["font"]),
            float(data["size"]),
            _color(data["color"]),
            str(data["name"]),
            clamp_box_width(data.get("width", 0.0)),
            data.get("bold") is True,
            tuple(BoxMark.from_list(mark) for mark in data.get("marks", ())),
            data.get("italic") is True,
            tuple(float(value) for value in data["tip"]) if data.get("tip") else None,
            _color(data.get("line_color", CALLOUT_COLOR)),
            float(data.get("line_width", CALLOUT_WIDTH)),
        )


def clamp_box_width(value: object) -> float:
    """A width for a text box: 0 (as wide as its text) or one that can be used."""
    try:
        width = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not width > 0:
        return 0.0
    return max(MIN_BOX_WIDTH, min(MAX_BOX_WIDTH, width))


def _plain(line: str) -> str:
    """A line with a plain letter in the place of every symbol."""
    return "".join("?" if symbols.is_symbol(letter) else letter for letter in line)


def _pdf_text(piece: str) -> str:
    """A piece of plain letters as the look of an annotation writes it."""
    out = []
    for byte in piece.encode("cp1252", errors="replace"):
        if byte in b"()\\":
            out.append("\\" + chr(byte))
        elif 32 <= byte < 127:
            out.append(chr(byte))
        else:
            out.append(f"\\{byte:03o}")
    return f"({''.join(out)}) Tj"


def _symbol_font(doc, page, bold: bool = False) -> int:
    """The font of the symbols inside the document: put in the first time, then reused."""
    catalog = doc.pdf_catalog()
    key = SYMBOL_FONT_KEYS[bold]
    kept = doc.xref_get_key(catalog, key)
    if kept[0] == "xref":
        return int(kept[1].split()[0])
    xref = page.insert_font(fontname=symbols.font_name(bold), fontfile=str(symbols.font_file(bold)))
    doc.xref_set_key(catalog, key, f"{xref} 0 R")
    return xref


def _write_symbols(
    doc,
    page,
    xref: int,
    lines: list[str],
    font: str,
    size: float,
    bold: bool = False,
    italic: bool = False,
) -> None:
    """Write the lines again in the look of a text box, each symbol with its font.

    The engine wrote every line with one letter font and a "?" where a symbol
    goes. Each of those lines is written again in pieces: the plain letters as
    they were, the symbols with the font of the symbols (leaning, in italics).
    """
    look = doc.xref_get_key(xref, "AP/N")
    if look[0] != "xref":
        return
    look_xref = int(look[1].split()[0])
    stream = doc.xref_stream(look_xref).decode("latin-1").split("\n")
    written = _written_lines(stream)
    if len(written) != len(lines):
        return  # not the look that is known: left as the engine made it
    base = f"/{FONTS[font]} {size:g} Tf"
    name = symbols.font_name(bold)
    special = f"/{name} {size:g} Tf"
    for (left, y, place), line in zip(written, lines, strict=True):
        if place is None:
            continue  # a blank line
        pieces = []
        x = left
        for is_special, piece in symbols.runs(line):
            if is_special and italic:
                pieces += [special, f"1 0 {ITALIC_LEAN} 1 {x:.3f} {y:.3f} Tm"]
                pieces += [f"<{symbols.glyphs(piece, bold)}> Tj"]
            elif is_special:
                pieces += [special, f"<{symbols.glyphs(piece, bold)}> Tj"]
            else:
                pieces += [base, _pdf_text(piece)]
            x += text_width(piece, font, size, bold, italic)
            if is_special and italic:  # upright again, where the symbols ended
                pieces.append(f"1 0 0 1 {x:.3f} {y:.3f} Tm")
        if italic:  # the next line is counted from where this one starts
            pieces.append(f"1 0 0 1 {left:.3f} {y:.3f} Tm")
        stream[place] = "\n".join(pieces)
    doc.update_stream(look_xref, "\n".join(stream).encode("latin-1"))
    font_xref = _symbol_font(doc, page, bold)
    doc.xref_set_key(look_xref, f"Resources/Font/{name}", f"{font_xref} 0 R")


def _change_font(doc, xref: int, font: str, bold: bool, italic: bool) -> None:
    """Give the look of a text box the bold weight or the italics of its font.

    The engine only writes with the normal letter; the look it made names its
    font, and that name is pointed to the other one. The lines were already
    cut with the widths of its letters.
    """
    look = doc.xref_get_key(xref, "AP/N")
    if look[0] != "xref":
        return
    other = doc.get_new_xref()
    name = OTHER_FONTS[font, bold, italic][1]
    doc.update_object(
        other, f"<</Type/Font/Subtype/Type1/BaseFont/{name}/Encoding/WinAnsiEncoding>>"
    )
    doc.xref_set_key(int(look[1].split()[0]), f"Resources/Font/{FONTS[font]}", f"{other} 0 R")
    if bold:
        doc.xref_set_key(xref, BOLD_KEY, "true")
    if italic:
        doc.xref_set_key(xref, ITALIC_KEY, "true")


def _draw_callout(doc, page, xref: int, order: AddTextBox, box: Rect) -> None:
    """Make a callout of a text box just put: a frame round it on white paper
    and an arrow, in its look and in the standard keys that tell them."""
    look_xref = _look_of(doc, xref)
    if look_xref is None:
        return

    import pymupdf

    from app.core.page_marks import _to_pdf

    to_file = _to_pdf(doc, page)
    # The look has its own directions when the page is turned: from the page to
    # it, the way back from how the standard lays a look on its place.
    look_box = pymupdf.Rect(_numbers_of(doc, look_xref, "BBox"))
    turned = pymupdf.Matrix(*(_numbers_of(doc, look_xref, "Matrix") or (1, 0, 0, 1, 0, 0)))
    laid, there = (look_box * turned).normalize(), pymupdf.Rect(_numbers_of(doc, xref, "Rect"))
    to_look = pymupdf.Matrix(1, 0, 0, 1, laid.x0 - there.x0, laid.y0 - there.y0) * ~turned

    def place(point) -> tuple[float, float]:
        moved = pymupdf.Point(point) * to_file
        return (moved.x, moved.y)

    def inside(point) -> tuple[float, float]:
        moved = pymupdf.Point(point) * to_look
        return (moved.x, moved.y)

    def box_around(points) -> pymupdf.Rect:
        x0, y0 = min(x for x, _ in points), min(y for _, y in points)
        return pymupdf.Rect(x0, y0, max(x for x, _ in points), max(y for _, y in points))

    def pair(point) -> str:
        return f"{point[0]:.2f} {point[1]:.2f}"

    frame = callouts.frame_of(box)
    corners = [place(frame[:2]), place(frame[2:])]
    paper = box_around([inside(point) for point in corners])
    line = callouts.leader(box, order.tip)
    drawn = ["{:g} {:g} {:g}".format(*order.line_color) + " RG", f"{order.line_width:g} w"]
    drawn += ["1 1 1 rg", f"{pair(paper.tl)} {paper.width:.2f} {paper.height:.2f} re B"]
    points = corners
    if line:
        head = [place(point) for point in callouts.head(line, order.line_width)]
        line = [place(point) for point in line]
        drawn.append("1 J 1 j")
        for stroke in (line, head):
            first, *rest = [pair(inside(point)) for point in stroke]
            drawn.append(f"{first} m " + " ".join(f"{point} l" for point in rest) + " S")
        points = [*corners, *line, *head]
    before = doc.xref_stream(look_xref)
    doc.update_stream(look_xref, "\n".join(["q", *drawn, "Q", ""]).encode("ascii") + before)

    room = order.line_width / 2 + 1
    frame, whole = box_around(corners), box_around(points) + (-room, -room, room, room)
    own = box_around([inside(whole.tl), inside(whole.br)])
    doc.xref_set_key(look_xref, "BBox", f"[{pair(own.tl)} {pair(own.br)}]")
    doc.xref_set_key(xref, "Rect", f"[{pair(whole.tl)} {pair(whole.br)}]")
    sides = (frame.x0 - whole.x0, whole.y1 - frame.y1, whole.x1 - frame.x1, frame.y0 - whole.y0)
    doc.xref_set_key(xref, "RD", "[" + " ".join(f"{side:.2f}" for side in sides) + "]")
    tip = line or [place(order.tip)] * 2
    doc.xref_set_key(xref, "CL", "[" + " ".join(pair(point) for point in tip) + "]")
    doc.xref_set_key(xref, "IT", "/FreeTextCallout")
    doc.xref_set_key(xref, "LE", "/OpenArrow")
    doc.xref_set_key(xref, "BS", f"<</Type/Border/S/S/W {order.line_width:g}>>")
    doc.xref_set_key(xref, "C", "[1 1 1]")  # what is behind the text
    color = " ".join(f"{part:.4f}" for part in order.line_color)
    doc.xref_set_key(xref, LINE_KEY, f"[{color}]")
    written = doc.xref_get_key(xref, "DA")
    if written[0] == "string":  # other programs take the colour of the lines from here
        doc.xref_set_key(xref, "DA", pymupdf.get_pdf_str(f"{written[1]} {color} RG"))


_NUMBERS = re.compile(r"-?\d*\.?\d+")


def _numbers_of(doc, xref: int, key: str) -> list[float]:
    kind, written = doc.xref_get_key(xref, key)
    return [float(n) for n in _NUMBERS.findall(written)] if kind == "array" else []


def _box_and_tip(doc, page, annotation) -> tuple[Rect, tuple[float, float] | None]:
    """Where the text of a text box is, as the page is shown, and where its
    arrow points to if it is one of our callouts."""
    import pymupdf

    xref = annotation.xref
    rect = annotation.rect
    line = room = None
    ours = str(annotation.info.get("id") or "").startswith(NAME_PREFIX)
    if ours and doc.xref_get_key(xref, "IT")[1] == "/FreeTextCallout":
        line, room = annotation.vertices, _numbers_of(doc, xref, "RD")
    if not line or not room or len(room) != 4:
        rect = (rect * page.rotation_matrix).normalize()
        return (rect.x0, rect.y0, rect.x1, rect.y1), None
    left, top, right, bottom = room
    rect = pymupdf.Rect(rect.x0 + left, rect.y0 + top, rect.x1 - right, rect.y1 - bottom)
    rect = (rect * page.rotation_matrix).normalize()
    tip = pymupdf.Point(line[0]) * page.rotation_matrix
    return callouts.box_of((rect.x0, rect.y0, rect.x1, rect.y1)), (tip.x, tip.y)


@dataclass(frozen=True)
class Remove:
    """Take away a note or a text box: the order that put it, the other way round."""

    order: Command

    @property
    def own_text_change(self) -> bool:
        return getattr(self.order, "own_text_change", False)

    def pages(self) -> list[int]:
        return self.order.pages()

    def prepared(self, doc) -> "Remove":
        """Ready to be carried out on ``doc``: what is taken away keeps a copy
        of itself when it needs one (``Foreign.prepared``)."""
        ready = getattr(self.order, "prepared", None)
        return Remove(ready(doc)) if ready is not None else self

    def apply(self, doc) -> list[int]:
        return self.order.undo(doc)

    def undo(self, doc) -> list[int]:
        return self.order.apply(doc)

    def to_dict(self) -> dict:
        return {"what": "remove", "order": self.order.to_dict()}

    @classmethod
    def from_dict(cls, data: dict) -> "Remove":
        return cls(command_from_dict(data["order"]))


@dataclass(frozen=True)
class Replace:
    """Change a note or a text box: the old one goes and the new one comes."""

    old: Command
    new: Command

    @property
    def own_text_change(self) -> bool:
        return any(getattr(order, "own_text_change", False) for order in (self.old, self.new))

    def pages(self) -> list[int]:
        return sorted({*self.old.pages(), *self.new.pages()})

    def prepared(self, doc) -> "Replace":
        """See ``Remove.prepared``: the old one may be of another program."""
        ready = getattr(self.old, "prepared", None)
        return Replace(ready(doc), self.new) if ready is not None else self

    def apply(self, doc) -> list[int]:
        return self._swap(doc, self.old, self.new)

    def undo(self, doc) -> list[int]:
        return self._swap(doc, self.new, self.old)

    def _swap(self, doc, gone: Command, come: Command) -> list[int]:
        gone.undo(doc)
        try:
            come.apply(doc)
        except CommandError:
            gone.apply(doc)  # all or nothing: what was there stays
            raise
        return self.pages()

    def to_dict(self) -> dict:
        return {"what": "replace", "old": self.old.to_dict(), "new": self.new.to_dict()}

    @classmethod
    def from_dict(cls, data: dict) -> "Replace":
        return cls(command_from_dict(data["old"]), command_from_dict(data["new"]))


register_reader("add_note", AddNote.from_dict)
register_reader("add_text_box", AddTextBox.from_dict)
register_reader("remove", Remove.from_dict)
register_reader("replace", Replace.from_dict)


def _remove(doc, page_number: int, name: str) -> list[int]:
    try:
        page = doc[page_number]
        annotation = find_annotation(page, name)
        if annotation is not None:
            page.delete_annot(annotation)
    except Exception as error:
        raise CommandError(f"cannot remove it: {error}") from error
    return [page_number]


def _color(values) -> Color:
    red, green, blue = (max(0.0, min(1.0, float(value))) for value in values)
    return (red, green, blue)


# ---- the size of a text box ---------------------------------------------------


def text_width(
    text: str, font: str, size: float, bold: bool = False, italic: bool = False
) -> float:
    """How wide a line is, in points. Arrows and symbols have their own font."""
    text = symbols.tidy(text)
    if not symbols.has_symbols(text):
        return _font(font, bold, italic).text_length(text, size)
    return sum(
        symbols.width(piece, size, bold)
        if special
        else _font(font, bold, italic).text_length(piece, size)
        for special, piece in symbols.runs(text)
    )


@functools.cache
def _font(font: str, bold: bool = False, italic: bool = False):
    import pymupdf

    other = OTHER_FONTS.get((font, bold, italic))
    return pymupdf.Font(other[0] if other else FONTS[font].lower())


def wrap_text(
    text: str, font: str, size: float, width: float, bold: bool = False, italic: bool = False
) -> list[str]:
    """The lines of ``text``, cutting at spaces those wider than ``width``.

    A word wider than the whole width is cut wherever it has to be.
    """
    return [line for _start, line in wrap_spans(text, font, size, width, bold, italic)]


def one_kind_of_line_end(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def wrap_spans(
    text: str, font: str, size: float, width: float, bold: bool = False, italic: bool = False
) -> list[tuple[int, str]]:
    """Like ``wrap_text``, with where each line starts in ``text`` (after
    ``one_kind_of_line_end``): the space where a line is cut is not in any."""
    lines: list[tuple[int, str]] = []
    base = 0
    for line in one_kind_of_line_end(text).split("\n"):
        current, current_start = "", base
        place = base
        for word in line.split(" "):
            word_start = place
            place += len(word) + 1
            candidate = word if not current else f"{current} {word}"
            if not current or text_width(candidate, font, size, bold, italic) <= width:
                if not current:
                    current_start = word_start
                current = candidate
            else:
                lines.append((current_start, current))
                current, current_start = word, word_start
            while text_width(current, font, size, bold, italic) > width and len(current) > 1:
                cut = len(current) - 1
                while cut > 1 and text_width(current[:cut], font, size, bold, italic) > width:
                    cut -= 1
                lines.append((current_start, current[:cut]))
                current, current_start = current[cut:], current_start + cut
        lines.append((current_start, current))
        base += len(line) + 1
    return lines


def box_layout(
    text: str,
    font: str,
    size: float,
    origin: tuple[float, float],
    page_width: float,
    width: float = 0.0,
    bold: bool = False,
    italic: bool = False,
) -> tuple[list[str], Rect]:
    """The lines of a text box and the rectangle it takes, as the page is shown.

    Without ``width`` the box is as wide as its longest line. With it, the box
    is that wide and its text is cut into lines to fit. Either way it never
    goes past the right edge of the page: lines that would are cut at a space.
    """
    spans, rect = box_spans(text, font, size, origin, page_width, width, bold, italic)
    return [line for _start, line in spans], rect


def box_spans(
    text: str,
    font: str,
    size: float,
    origin: tuple[float, float],
    page_width: float,
    width: float = 0.0,
    bold: bool = False,
    italic: bool = False,
) -> tuple[list[tuple[int, str]], Rect]:
    """``box_layout`` with where each line starts in the text."""
    x, y = origin
    outer = max(MIN_BOX_WIDTH, page_width - PAGE_MARGIN - x)
    if width > 0:
        outer = min(outer, max(MIN_BOX_WIDTH, width))
    spans = wrap_spans(text, font, size, (outer - 2 * PADDING - 2) / WIDTH_SLACK, bold, italic)
    lines = [line for _start, line in spans]
    if width > 0:
        wide = outer
    else:
        widest = max(text_width(line, font, size, bold, italic) for line in lines)
        wide = widest * WIDTH_SLACK + 2 * PADDING + 2
    height = len(lines) * size * LINE_HEIGHT + 2 * PADDING
    return spans, (x, y, x + wide, y + height)


# ---- marks inside a text box ----------------------------------------------------

# Where the marks go, in sizes of the letter from the line the letters sit on.
HIGHLIGHT_TOP, HIGHLIGHT_BOTTOM = 0.95, 0.27
UNDERLINE_AT, STRIKE_AT = -0.13, 0.30
MARK_LINE = 0.07  # thickness of an underline or a strike, in sizes of the letter
_TD = re.compile(r"(-?[\d.]+)\s+(-?[\d.]+)\s+Td")


def _look_of(doc, xref: int) -> int | None:
    look = doc.xref_get_key(xref, "AP/N")
    return int(look[1].split()[0]) if look[0] == "xref" else None


def _written_lines(rows: list[str]) -> list[tuple[float, float, int | None]]:
    """The lines of a text box in the look the engine made: where each starts
    (x, and the line its letters sit on) and the row that writes its letters
    (None for a blank line)."""
    x = y = 0.0
    lines: list[tuple[float, float, int | None]] = []
    moves = 0
    for index, row in enumerate(rows):
        moved = _TD.fullmatch(row.strip())
        if moved:
            x += float(moved.group(1))
            y += float(moved.group(2))
            moves += 1
            if moves > 1:  # the first one only goes to the top of the box
                lines.append((x, y, None))
        elif row.endswith(") Tj") and lines and lines[-1][2] is None:
            lines[-1] = (*lines[-1][:2], index)
    return lines


def line_places(rows: list[str]) -> list[tuple[float, float]]:
    """Where each line of a text box starts (x, and the line its letters sit
    on), in the look the engine made. Blank lines count, and so do those
    written in pieces because they carry symbols."""
    return [(x, y) for x, y, _row in _written_lines(rows)]


def _pieces(spans, marks, font: str, size: float, bold: bool, italic: bool, places):
    """For every mark, the stretch of each line it covers: (mark, x0, x1, y)."""
    for mark in marks:
        for (start, line), (x, y) in zip(spans, places, strict=True):
            first, last = max(mark.start, start), min(mark.end, start + len(line))
            if first >= last:
                continue
            x0 = x + text_width(line[: first - start], font, size, bold, italic)
            x1 = x + text_width(line[: last - start], font, size, bold, italic)
            if x1 - x0 > 0.1:
                yield mark, x0, x1, y


def _draw_marks(
    doc, xref: int, spans, marks, font: str, size: float, bold: bool, italic: bool
) -> None:
    """Draw the marks in the look of a text box, under its letters.

    Highlights are laid with "multiply", as a marker on paper: the letters
    and whatever is under the box show through.
    """
    look_xref = _look_of(doc, xref)
    if look_xref is None:
        return
    rows = doc.xref_stream(look_xref).decode("latin-1").split("\n")
    places = line_places(rows)
    moved = [i for i, row in enumerate(rows) if row.endswith(" cm")]
    if len(places) != len(spans) or not moved:
        return  # not the look that is known: the text stays without them
    drawing = ["q"]
    for mark, x0, x1, y in _pieces(spans, marks, font, size, bold, italic, places):
        red, green, blue = mark.color
        if mark.kind == HIGHLIGHT:
            drawing += [
                "q",
                f"/{MULTIPLY} gs",
                f"{red:.4f} {green:.4f} {blue:.4f} rg",
                f"{x0:.2f} {y - HIGHLIGHT_BOTTOM * size:.2f} {x1 - x0:.2f} "
                f"{(HIGHLIGHT_TOP + HIGHLIGHT_BOTTOM) * size:.2f} re f",
                "Q",
            ]
        elif mark.kind == SQUIGGLY:
            drawing += [
                f"{red:.4f} {green:.4f} {blue:.4f} RG",
                f"{max(0.4, 0.8 * MARK_LINE * size):.2f} w",
                _wave(x0, x1, y + UNDERLINE_AT * size, size),
            ]
        else:
            at = y + (UNDERLINE_AT if mark.kind == UNDERLINE else STRIKE_AT) * size
            drawing += [
                f"{red:.4f} {green:.4f} {blue:.4f} RG",
                f"{max(0.5, MARK_LINE * size):.2f} w",
                f"{x0:.2f} {at:.2f} m {x1:.2f} {at:.2f} l S",
            ]
    drawing.append("Q")
    if len(drawing) == 2:
        return
    place = moved[0] + 1
    rows[place:place] = drawing
    doc.update_stream(look_xref, "\n".join(rows).encode("latin-1"))
    state = doc.get_new_xref()
    doc.update_object(state, "<</Type/ExtGState/BM/Multiply>>")
    doc.xref_set_key(look_xref, f"Resources/ExtGState/{MULTIPLY}", f"{state} 0 R")


def _wave(x0: float, x1: float, y: float, size: float) -> str:
    """A wavy line under the letters, up and down between two places."""
    step, high = 0.14 * size, 0.045 * size
    out, x, up = [f"{x0:.2f} {y - high:.2f} m"], x0, True
    while x < x1:
        x = min(x1, x + step)
        out.append(f"{x:.2f} {y + (high if up else -high):.2f} l")
        up = not up
    return " ".join([*out, "S"])


def own_box_lines(page) -> list[tuple[str, int, list[tuple[str, Rect]]]]:
    """The lines of the text boxes this program wrote on ``page``, as
    (name of the box, where the line starts in its text, its letters), each
    letter with its box on the page as shown: to search and select them.
    """
    doc = page.parent
    found = []
    for annotation in page.annots() or ():
        if annotation.type[1] != "FreeText":
            continue
        name = str(annotation.info.get("id") or "")
        if not name.startswith(NAME_PREFIX):
            continue
        xref = annotation.xref
        font, size, _color = _text_style(doc, xref)
        wide = doc.xref_get_key(xref, WIDTH_KEY)
        box, _tip = _box_and_tip(doc, page, annotation)
        note = PageNote(
            TEXT_BOX,
            page.number,
            name,
            box,
            str(annotation.info.get("content") or ""),
            TEXT_COLOR,
            font,
            size,
            clamp_box_width(wide[1]) if wide[0] in ("int", "float") else 0.0,
            doc.xref_get_key(xref, BOLD_KEY) == ("bool", "true"),
            italic=doc.xref_get_key(xref, ITALIC_KEY) == ("bool", "true"),
        )
        found += [(name, start, letters) for start, letters in box_letters(doc, page, xref, note)]
    return found


def box_letters(doc, page, xref: int, note: "PageNote") -> list[tuple[int, list[tuple[str, Rect]]]]:
    """The letters of one of this program's text boxes, line by line (with
    where the line starts in its text), each with its box on the page as shown.

    Empty when the look of the box is not the one this program makes.
    """
    look_xref = _look_of(doc, xref)
    if look_xref is None:
        return []
    text = one_kind_of_line_end(note.text)
    rows = doc.xref_stream(look_xref).decode("latin-1").split("\n")
    places = line_places(rows)
    x0, _y0, _x1, y1 = note.rect
    spans, _shown = box_spans(
        text,
        note.font,
        note.size,
        (x0, note.rect[1]),
        page.rect.width,
        note.width,
        note.bold,
        note.italic,
    )
    if len(places) != len(spans):
        return []
    size = note.size
    out = []
    for (start, line), (x, y) in zip(spans, places, strict=True):
        top, bottom = y1 - y - 0.9 * size, y1 - y + 0.25 * size
        letters = []
        left = x0 + x
        for index, letter in enumerate(line):
            right = x0 + x + text_width(line[: index + 1], note.font, size, note.bold, note.italic)
            letters.append((letter, (left, top, right, bottom)))
            left = right
        if letters:
            out.append((start, letters))
    return out


# ---- reading them back ----------------------------------------------------------


@dataclass(frozen=True)
class PageNote:
    """A note or a text box that is on a page, with all it is made of."""

    kind: str  # NOTE or TEXT_BOX
    page: int
    name: str  # "" if it has none (it cannot be found again, so not changed)
    rect: Rect  # where it is, as the page is shown
    text: str
    color: Color
    font: str = SANS  # text boxes only
    size: float = TEXT_SIZE  # text boxes only
    width: float = 0.0  # text boxes only: chosen by hand, or 0
    bold: bool = False  # text boxes only
    # Kept as it is on the page: made by another program, or one of ours that
    # somebody has answered (written anew, it would lose the answers).
    foreign: Foreign | None = None
    marks: tuple[BoxMark, ...] = ()  # text boxes only
    italic: bool = False  # text boxes only
    # What another program wrote, or has been answered: it and its answers.
    thread: tuple[Message, ...] = ()
    plain: bool = True  # a text box of another program without a callout nor turned
    # A callout of ours: where its arrow points to, and how it is drawn.
    tip: tuple[float, float] | None = None
    line_color: Color = CALLOUT_COLOR
    line_width: float = CALLOUT_WIDTH

    @property
    def ours(self) -> bool:
        """Made by this program: it can be changed and removed."""
        return self.name.startswith(NAME_PREFIX)

    @property
    def removable(self) -> bool:
        """It can be taken away: made here, or by another program."""
        return self.ours or self.foreign is not None

    @property
    def adoptable(self) -> bool:
        """A text box of another program that can be written in: it becomes
        one of ours, in the same place and with the same look."""
        return (
            self.kind == TEXT_BOX
            and not self.ours
            and self.foreign is not None
            and self.plain
            and len(self.thread) <= 1
        )

    def adopted(self) -> "AddTextBox":
        """The text box of ours that takes the place of this one."""
        x0, y0, x1, _y1 = self.rect
        return new_text_box(
            self.page, (x0, y0), self.text, self.font, self.size, self.color, x1 - x0, self.bold
        )

    def order(self) -> Command:
        """The order that would put it as it is."""
        if self.foreign is not None:
            return self.foreign
        origin = (self.rect[0], self.rect[1])
        if self.kind == NOTE:
            return AddNote(self.page, origin, self.text, self.color, self.name)
        return AddTextBox(
            self.page,
            origin,
            self.text,
            self.font,
            self.size,
            self.color,
            self.name,
            self.width,
            self.bold,
            self.marks,
            self.italic,
            self.tip,
            self.line_color,
            self.line_width,
        )


_APPEARANCE = re.compile(r"/(\S+)\s+([\d.]+)\s+Tf")
_FONT_NAMES = {name.lower(): font for font, name in FONTS.items()}


def page_notes(doc, page_number: int) -> list[PageNote]:
    """The notes and text boxes of a page, of this program or of any other."""
    found: list[PageNote] = []
    page = doc[page_number]
    families = None  # which answer which: read once, if there is any
    for annotation in page.annots() or ():
        kind = {"Text": NOTE, "FreeText": TEXT_BOX}.get(annotation.type[1])
        if kind is None:
            continue
        families = families or families_of(doc, page_number)
        if is_an_answer(doc, annotation.xref, families):
            continue  # seen in the conversation of the one it answers
        box, tip = _box_and_tip(doc, page, annotation)
        info = annotation.info
        colors = annotation.colors or {}
        font, size, color = SANS, TEXT_SIZE, colors.get("stroke") or NOTE_COLOR
        width, bold, marks, italic = 0.0, False, (), False
        if kind == TEXT_BOX:
            font, size, color = _text_style(doc, annotation.xref)
            wide = doc.xref_get_key(annotation.xref, WIDTH_KEY)
            width = clamp_box_width(wide[1]) if wide[0] in ("int", "float") else 0.0
            bold = doc.xref_get_key(annotation.xref, BOLD_KEY) == ("bool", "true")
            italic = doc.xref_get_key(annotation.xref, ITALIC_KEY) == ("bool", "true")
            marks = _marks_of(doc, annotation.xref)
        line_color, line_width = CALLOUT_COLOR, CALLOUT_WIDTH
        if tip is not None:
            own = _numbers_of(doc, annotation.xref, LINE_KEY)
            line_color = _color(own) if len(own) == 3 else CALLOUT_COLOR
            line_width = float((annotation.border or {}).get("width") or CALLOUT_WIDTH)
        name = str(info.get("id") or "")
        foreign, thread, plain = None, (), True
        ours = name.startswith(NAME_PREFIX)
        if not ours or annotation.xref in families.replies:
            thread = conversation_of(doc, annotation.xref, families)
            if ours and len(thread) == 1:
                thread = ()  # nobody has written an answer
        if not ours or thread:
            foreign = foreign_of(doc, page_number, annotation, box, families)
            callout = doc.xref_get_key(annotation.xref, "IT")[1] == "/FreeTextCallout"
            turned = doc.xref_get_key(annotation.xref, "Rotate")[1] not in ("null", "0")
            plain = not callout and not turned
        if not ours:
            name = key_of(annotation.xref)
        found.append(
            PageNote(
                kind,
                page_number,
                name,
                box,
                str(info.get("content") or ""),
                _color(color) if len(color) == 3 else NOTE_COLOR,
                font,
                size,
                width,
                bold,
                foreign,
                marks,
                italic,
                thread,
                plain,
                tip,
                line_color,
                line_width,
            )
        )
    return found


def _marks_of(doc, xref: int) -> tuple[BoxMark, ...]:
    kind, written = doc.xref_get_key(xref, MARKS_KEY)
    if kind != "string":
        return ()
    try:
        return tuple(BoxMark.from_list(values) for values in json.loads(written))
    except (ValueError, TypeError):
        return ()  # damaged: the text is still there, without them


def _text_style(doc, xref: int) -> tuple[str, float, Color]:
    """Font, size and colour of a text box, from its "default appearance"."""
    kind, written = doc.xref_get_key(xref, "DA")
    font, size, color = SANS, TEXT_SIZE, TEXT_COLOR
    if kind != "string":
        return font, size, color
    match = _APPEARANCE.search(written)
    if match:
        font = _FONT_NAMES.get(match.group(1).lower(), SANS)
        size = float(match.group(2)) or TEXT_SIZE
    numbers = re.match(r"\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+rg", written)
    gray = re.match(r"\s*([\d.]+)\s+g\b", written)
    if numbers:
        color = _color(numbers.groups())
    elif gray:
        color = _color([gray.group(1)] * 3)
    return font, size, color


NEAR_ARROW = 4.0  # points around the arrow of a callout that count as on it


def note_at(notes: list[PageNote], x: float, y: float) -> PageNote | None:
    """The note or text box under a point of the page (the last one drawn wins)."""
    for note in reversed(notes):
        x0, y0, x1, y1 = note.rect
        if x0 <= x <= x1 and y0 <= y <= y1:
            return note
        if note.tip is not None and callouts.distance(note.rect, note.tip, (x, y)) <= NEAR_ARROW:
            return note
    return None


def new_note(page: int, point: tuple[float, float], text: str, color: Color = NOTE_COLOR):
    return AddNote(page, point, text, color, new_name())


def new_text_box(
    page: int,
    origin: tuple[float, float],
    text: str,
    font: str = SANS,
    size: float = TEXT_SIZE,
    color: Color = TEXT_COLOR,
    width: float = 0.0,
    bold: bool = False,
    italic: bool = False,
    tip: tuple[float, float] | None = None,
    line_color: Color = CALLOUT_COLOR,
    line_width: float = CALLOUT_WIDTH,
) -> AddTextBox:
    return AddTextBox(
        page,
        origin,
        text,
        font,
        size,
        color,
        new_name(),
        clamp_box_width(width),
        bool(bold),
        italic=bool(italic),
        tip=tuple(tip) if tip is not None else None,
        line_color=tuple(line_color),
        line_width=float(line_width),
    )


def changed(note: PageNote, **changes) -> Replace:
    """The order that changes a note or a text box (text, colour, font, size)."""
    from dataclasses import replace

    return Replace(note.order(), replace(note, **changes).order())


def box_marks_for_selection(
    kind: str,
    start: tuple[int, int],
    stop: tuple[int, int],
    page_text,
    color: Color,
    doc,
) -> list[Replace]:
    """The orders that mark, inside this program's text boxes, the letters of
    theirs between two places, each (page, caret). One per box touched."""
    if kind not in MARKUP_KINDS:
        raise CommandError(f"unknown kind of mark: {kind}")
    if stop < start:
        start, stop = stop, start
    orders: list[Replace] = []
    for number in range(start[0], stop[0] + 1):
        text = page_text(number)
        first = max(start[1] if number == start[0] else 0, text.page_end)
        last = stop[1] if number == stop[0] else len(text)
        reach: dict[str, list[int]] = {}
        for letter in range(first, min(last, len(text))):
            if text.chars[letter].isspace():
                continue
            place = text.own_place(letter)
            if place is not None:
                reach.setdefault(place[0], []).append(place[1])
        if not reach:
            continue
        boxes = {note.name: note for note in page_notes(doc, number) if note.kind == TEXT_BOX}
        for name, places in reach.items():
            note = boxes.get(name)
            if note is None or not note.ours or note.foreign is not None:
                continue
            old = note.order()
            marks = with_mark(note.marks, min(places), max(places) + 1, kind, tuple(color))
            orders.append(Replace(old, replace_order(old, marks=marks)))
    return orders


def replace_order(order: AddTextBox, **changes) -> AddTextBox:
    from dataclasses import replace

    return replace(order, **changes)


# ---- marks of the page that lie on one's own text ------------------------------

# Where the engine writes the letters of a text box, in sizes of the letter:
# the middle of the first line below the top of the box, and from line to line.
_LETTER_MIDDLE, _LINE_STEP = 0.475, 1.2


def box_letter_places(order: AddTextBox, page_width: float) -> list[tuple[int, float, float]]:
    """Where each letter of a text box is, worked out from the order alone:
    (where it is in its text, x and y of its middle, as the page is shown).
    Spaces are left out."""
    text = one_kind_of_line_end(symbols.tidy(order.text))
    spans, rect = box_spans(
        text,
        order.font,
        order.size,
        order.origin,
        page_width,
        order.width,
        order.bold,
        order.italic,
    )
    size = order.size
    places = []
    for row, (start, line) in enumerate(spans):
        y = rect[1] + (_LETTER_MIDDLE + _LINE_STEP * row) * size
        left = rect[0]
        for index, letter in enumerate(line):
            right = rect[0] + text_width(
                line[: index + 1], order.font, size, order.bold, order.italic
            )
            if not letter.isspace():
                places.append((start + index, (left + right) / 2, y))
            left = right
    return places


def _mostly_inside(inner: Rect, outer: Rect) -> bool:
    """At least half of ``inner`` is inside ``outer``."""
    width = min(inner[2], outer[2]) - max(inner[0], outer[0])
    height = min(inner[3], outer[3]) - max(inner[1], outer[1])
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    return width > 0 and height > 0 and width * height >= 0.5 * area


def adopt_page_marks(order: AddTextBox, page_width: float, items) -> tuple[AddTextBox, tuple]:
    """Marks of the page that lie on the letters of one's own text box, taken
    into the box.

    Before task R.3r a marker on one's own text put a mark on the page, which
    stayed behind when the text moved. ``items`` are what is drawn or marked
    on its page (``drawing.PageDrawing``). Returns the box with those marks
    inside and the marks of the page that are now in it (to take them away).
    Only marks of this program lying wholly on the box are taken: one that
    also covers the page's own letters stays where it is.
    """
    text = one_kind_of_line_end(symbols.tidy(order.text))
    _spans, box = box_spans(
        text,
        order.font,
        order.size,
        order.origin,
        page_width,
        order.width,
        order.bold,
        order.italic,
    )
    places = box_letter_places(order, page_width)
    marks, taken = tuple(order.marks), []
    for item in items:
        if (
            item.kind not in MARKUP_KINDS
            or not item.ours
            or item.foreign is not None
            or item.page != order.page
        ):
            continue
        rects = tuple(item.rects)
        if not rects or not all(_mostly_inside(rect, box) for rect in rects):
            continue
        covered = sorted(
            at
            for at, x, y in places
            if any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in rects)
        )
        if not covered:
            continue
        color = tuple(round(part, 4) for part in item.color)  # as a box keeps it
        start = end = covered[0]
        for at in covered[1:]:
            if text[end + 1 : at].strip():  # letters not marked in between
                marks = with_mark(marks, start, end + 1, item.kind, color)
                start = at
            end = at
        marks = with_mark(marks, start, end + 1, item.kind, color)
        taken.append(item)
    if not taken:
        return order, ()
    return replace_order(order, marks=marks), tuple(taken)
