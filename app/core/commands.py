"""Changes to a document, each one an "order" that knows how to apply and undo itself.

Everything that modifies a PDF (a highlight, a note, a deleted page…) is one of
these orders. An order holds everything it needs, as plain data: it can be
applied to the open document, undone, sent to the helper process that owns the
document, and written down (the recovery journal of task 2.5 and undo/redo of
task 2.4 are built on this same piece, not on separate systems).

What an order writes is always standard PDF: the marks made here are ordinary
PDF annotations that Adobe Reader, Edge and any other viewer show the same.
"""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from app.core.search import PageText, Rect
from app.core.selection import selection_rects

HIGHLIGHT = "highlight"
UNDERLINE = "underline"
SQUIGGLY = "squiggly"  # a wavy underline
STRIKEOUT = "strikeout"
MARKUP_KINDS = (HIGHLIGHT, UNDERLINE, SQUIGGLY, STRIKEOUT)

Color = tuple[float, float, float]  # red, green, blue, each from 0 to 1

# The colour each tool starts with (task 2.3 lets the user choose any other).
DEFAULT_COLORS: dict[str, Color] = {
    HIGHLIGHT: (1.0, 0.92, 0.23),  # marker yellow
    UNDERLINE: (0.85, 0.15, 0.15),  # pen red
    SQUIGGLY: (0.85, 0.15, 0.15),
    STRIKEOUT: (0.85, 0.15, 0.15),
}

NAME_PREFIX = "lectorpdf-"


class CommandError(Exception):
    """An order could not be applied or undone on this document."""


def new_name() -> str:
    """A name no other annotation has: it is how an order finds its own later."""
    return NAME_PREFIX + uuid.uuid4().hex


@dataclass(frozen=True)
class Mark:
    """The part of a text mark that lies on one page: one rectangle per line."""

    page: int
    rects: tuple[Rect, ...]  # in the coordinates the page is shown and read with
    name: str
    # On a crooked scan the lines go up or down: for each rectangle (which holds
    # the slanted mark), how much lower its right end is. Empty: all straight.
    slants: tuple[float, ...] = ()

    def corners(self) -> list[tuple[tuple[float, float], ...]]:
        """The four corners of each line: top left, top right and the two below."""
        found = []
        for index, (x0, y0, x1, y1) in enumerate(self.rects):
            slant = self.slants[index] if index < len(self.slants) else 0.0
            slant = max(y0 - y1, min(y1 - y0, slant))
            left, right = max(0.0, -slant), max(0.0, slant)
            found.append(((x0, y0 + left), (x1, y0 + right), (x0, y1 - right), (x1, y1 - left)))
        return found


# Taller than any line of writing: a zone marked on a picture.
TALL_MARK = 36.0
_ROUND_END = re.compile(rb"\S+ \S+ \S+ \S+ (\S+ \S+) c\b")


def _square_ends(doc, xref: int, mark: Mark) -> None:
    """The engine draws a highlight with round ends, as tall as it is: on a
    big zone that makes a barrel of it. Those get straight ends."""
    if all(y1 - y0 <= TALL_MARK for _x0, y0, _x1, y1 in mark.rects):
        return
    kind, value = doc.xref_get_key(xref, "AP/N")
    if kind == "xref":
        look = int(value.split()[0])
        doc.update_stream(look, _ROUND_END.sub(rb"\1 l", doc.xref_stream(look)))


def find_annotation(page, name: str):
    for annotation in page.annots() or ():
        if annotation.info.get("id") == name:
            return annotation
    return None


def write_comment(doc, xref: int, comment: str) -> None:
    """The words of a mark or a drawing, where every reader looks for them."""
    if comment:
        import pymupdf

        doc.xref_set_key(xref, "Contents", pymupdf.get_pdf_str(comment))


def comment_of(annotation) -> str:
    """What is written on an annotation ("" if nothing is)."""
    said = str(annotation.info.get("content") or "")
    return said.replace("\r\n", "\n").replace("\r", "\n").strip()


@dataclass(frozen=True)
class AddMarkup:
    """Highlight, underline (straight or wavy) or strike out text, on one page or several."""

    kind: str
    marks: tuple[Mark, ...]
    color: Color
    opacity: float = 1.0
    comment: str = ""  # what its owner writes about it: it is read over the mark

    def pages(self) -> list[int]:
        return sorted({mark.page for mark in self.marks})

    def apply(self, doc) -> list[int]:
        """Put the marks on ``doc`` (a PyMuPDF document). Returns the pages changed."""
        import pymupdf

        if self.kind not in MARKUP_KINDS:
            raise CommandError(f"unknown kind of mark: {self.kind}")
        done: list[Mark] = []
        try:
            for mark in self.marks:
                page = doc[mark.page]
                if find_annotation(page, mark.name) is not None:
                    continue  # already there (the order is applied only once)
                # The rectangles come from the page as it is shown; an annotation
                # is stored in the page's own coordinates, which differ when the
                # page is kept turned inside the file.
                quads = [
                    pymupdf.Quad(*corners) * page.derotation_matrix for corners in mark.corners()
                ]
                if not quads:
                    continue
                add = {
                    HIGHLIGHT: page.add_highlight_annot,
                    UNDERLINE: page.add_underline_annot,
                    SQUIGGLY: page.add_squiggly_annot,
                    STRIKEOUT: page.add_strikeout_annot,
                }[self.kind]
                annotation = add(quads=quads)
                annotation.set_colors(stroke=self.color)
                annotation.set_opacity(max(0.05, min(1.0, self.opacity)))
                annotation.update()
                if self.kind == HIGHLIGHT:
                    _square_ends(doc, annotation.xref, mark)
                doc.xref_set_key(annotation.xref, "NM", f"({mark.name})")
                write_comment(doc, annotation.xref, self.comment)
                done.append(mark)
        except CommandError:
            raise
        except Exception as error:  # PyMuPDF raises several unrelated error types
            # All or nothing: what was already put is taken away again.
            for mark in done:
                self._remove(doc, mark)
            raise CommandError(f"cannot mark the text: {error}") from error
        return self.pages()

    def undo(self, doc) -> list[int]:
        """Take the marks away again. Returns the pages changed."""
        try:
            for mark in self.marks:
                self._remove(doc, mark)
        except Exception as error:
            raise CommandError(f"cannot remove the mark: {error}") from error
        return self.pages()

    @staticmethod
    def _remove(doc, mark: Mark) -> None:
        page = doc[mark.page]
        annotation = find_annotation(page, mark.name)
        if annotation is not None:
            page.delete_annot(annotation)

    def to_dict(self) -> dict:
        return {
            "what": "add_markup",
            "kind": self.kind,
            "color": list(self.color),
            "opacity": self.opacity,
            "marks": [
                {
                    "page": mark.page,
                    "name": mark.name,
                    "rects": [list(r) for r in mark.rects],
                    **({"slants": list(mark.slants)} if any(mark.slants) else {}),
                }
                for mark in self.marks
            ],
        } | ({"comment": self.comment} if self.comment else {})

    @classmethod
    def from_dict(cls, data: dict) -> "AddMarkup":
        marks = tuple(
            Mark(
                int(mark["page"]),
                tuple(tuple(float(v) for v in rect) for rect in mark["rects"]),
                str(mark["name"]),
                tuple(float(v) for v in mark.get("slants") or ()),
            )
            for mark in data["marks"]
        )
        color = tuple(float(v) for v in data["color"])
        return cls(
            str(data["kind"]),
            marks,
            color,
            float(data.get("opacity", 1.0)),
            str(data.get("comment", "")),
        )


class Command(Protocol):
    """What every order knows how to do. The kinds: ``AddMarkup`` here, the
    notes and text boxes of ``app.core.notes`` and what is drawn (``app.core.drawing``)."""

    def pages(self) -> list[int]: ...

    def apply(self, doc) -> list[int]: ...

    def undo(self, doc) -> list[int]: ...

    def to_dict(self) -> dict: ...


@dataclass(frozen=True)
class Together:
    """Several orders done as one (a signature and its date): one undo takes
    them all away."""

    orders: tuple

    @property
    def own_text_change(self) -> bool:
        return any(getattr(order, "own_text_change", False) for order in self.orders)

    def pages(self) -> list[int]:
        return sorted({page for order in self.orders for page in order.pages()})

    def prepared(self, doc) -> "Together":
        """Ready to be carried out: see ``notes.Remove.prepared``."""
        ready = [
            order.prepared(doc) if hasattr(order, "prepared") else order for order in self.orders
        ]
        return Together(tuple(ready))

    def apply(self, doc) -> list[int]:
        done = []
        try:
            for order in self.orders:
                order.apply(doc)
                done.append(order)
        except CommandError:
            for order in reversed(done):  # all or nothing
                order.undo(doc)
            raise
        return self.pages()

    def undo(self, doc) -> list[int]:
        for order in reversed(self.orders):
            order.undo(doc)
        return self.pages()

    def to_dict(self) -> dict:
        return {"what": "together", "orders": [order.to_dict() for order in self.orders]}

    @classmethod
    def from_dict(cls, data: dict) -> "Together":
        return cls(tuple(command_from_dict(order) for order in data["orders"]))


_READERS: dict[str, Callable[[dict], Command]] = {
    "add_markup": AddMarkup.from_dict,
    "together": Together.from_dict,
}


def register_reader(what: str, reader: Callable[[dict], Command]) -> None:
    """Teach ``command_from_dict`` to read one more kind of order."""
    _READERS[what] = reader


def command_from_dict(data: dict) -> Command:
    """Read back an order written with ``to_dict`` (for the recovery journal)."""
    import app.core.attachments  # noqa: F401
    import app.core.bookmarks  # noqa: F401
    import app.core.conversations  # noqa: F401
    import app.core.crop  # noqa: F401
    import app.core.drawing  # noqa: F401  (their orders register themselves)
    import app.core.foreign  # noqa: F401
    import app.core.form_design  # noqa: F401
    import app.core.forms  # noqa: F401
    import app.core.layers  # noqa: F401
    import app.core.margins  # noqa: F401
    import app.core.measures  # noqa: F401
    import app.core.notes  # noqa: F401
    import app.core.page_images  # noqa: F401
    import app.core.page_marks  # noqa: F401
    import app.core.page_orders  # noqa: F401
    import app.core.page_shapes  # noqa: F401
    import app.core.page_size  # noqa: F401
    import app.core.paragraphs  # noqa: F401
    import app.core.pictures  # noqa: F401
    import app.core.properties  # noqa: F401
    import app.core.redaction  # noqa: F401
    import app.core.replace_text  # noqa: F401
    import app.core.sheets  # noqa: F401
    import app.core.text_edit  # noqa: F401
    import app.core.text_layer  # noqa: F401

    try:
        return _READERS[data["what"]](data)
    except (KeyError, TypeError, ValueError) as error:
        raise CommandError(f"not an order this program knows: {error}") from error


def markup_for_selection(
    kind: str,
    start: tuple[int, int],
    stop: tuple[int, int],
    page_text,
    color: Color | None = None,
    opacity: float = 1.0,
) -> AddMarkup | None:
    """The order that marks the text between two places, each (page, caret).

    ``page_text(number)`` gives the ``PageText`` of a page. Returns None when
    there is no text between the two places. The letters of the text boxes of
    this program are left out: they are marked inside the box
    (``notes.box_marks_for_selection``).
    """
    if kind not in MARKUP_KINDS:
        raise CommandError(f"unknown kind of mark: {kind}")
    if stop < start:
        start, stop = stop, start
    marks = []
    for number in range(start[0], stop[0] + 1):
        text: PageText = page_text(number)
        first = start[1] if number == start[0] else 0
        last = min(stop[1] if number == stop[0] else len(text), text.page_end)
        rects = tuple(_solid(rect) for rect in selection_rects(text, first, last))
        rects = tuple(rect for rect in rects if rect is not None)
        if rects:
            marks.append(Mark(number, rects, new_name()))
    if not marks:
        return None
    return AddMarkup(kind, tuple(marks), color or DEFAULT_COLORS[kind], opacity)


def _solid(rect: Rect) -> Rect | None:
    """The rectangle, if it has some width and height (spaces alone have none)."""
    x0, y0, x1, y1 = rect
    if x1 - x0 < 0.5 or y1 - y0 < 0.5:
        return None
    return (float(x0), float(y0), float(x1), float(y1))
