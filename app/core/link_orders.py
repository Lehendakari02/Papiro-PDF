"""Making and taking away links to a web, an e-mail or a page of the same
document (task H.4). Links to other documents are made in ``doc_links``.

A link is a standard /Link annotation over some words, one for each line:

    << /Subtype /Link /Rect [...] /BS << /W 1 /S /U >> /C [0.12 0.35 0.86]
       /A << /S /URI /URI (https://www.boe.es) >> /LectorPDFLink (name) >>

One to a page points to the page itself (/Dest [12 0 R /XYZ x y null]), so it
still goes to the right one when the pages change their order.

Any link is taken away like an annotation of another program
(``foreign.Foreign``): Deshacer puts back exactly the one that was there, also
after saving.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core import notes
from app.core.commands import CommandError, Together, register_reader
from app.core.doc_links import NAME_KEY, _annots, _pdf_string, _set_annots, _shown_rect, _string
from app.core.foreign import Foreign
from app.core.page_links import address_of

Rect = tuple[float, float, float, float]
COLOR = (0.12, 0.35, 0.86)  # of the line under the words
_SPACES = str.maketrans({" ": "%20"})


def address_written(typed: str) -> str | None:
    """The address of a link for what someone typed: «www.boe.es» gets its
    «https://» and an e-mail its «mailto:». None if it is not a web nor an
    e-mail."""
    typed = typed.strip()
    address, blocked = address_of(typed)
    if blocked or not address or "\\" in address:
        return None
    if address.startswith("http://") and not typed.lower().startswith("http://"):
        address = "https://" + address.removeprefix("http://")
    scheme, _colon, rest = address.partition(":")
    if not rest.strip("/ "):
        return None  # «https://» and nothing else
    if scheme.lower() == "mailto" and "@" not in rest:
        return None
    return address.translate(_SPACES)


@dataclass(frozen=True)
class AddPageLink:
    """A link over some words of a page (rectangles as shown) to an address
    or, without one, to a place of this document. Undoing it takes it away."""

    page: int
    rects: tuple[Rect, ...]
    name: str
    address: str = ""
    target_page: int = -1
    target_top: float | None = None  # how far down that page as shown, in points
    line: bool = True  # a blue line under the words, as other readers show it

    def pages(self) -> list[int]:
        return [self.page]

    def apply(self, doc) -> list[int]:
        import pymupdf

        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"no page {self.page}")
        if not self.rects or not (self.address or 0 <= self.target_page < doc.page_count):
            raise CommandError("nothing to link")
        page = doc[self.page]
        kind, holder, items = _annots(doc, page)
        if any(_string(doc, item, NAME_KEY) == self.name for item in items):
            return [self.page]  # already there (recovered twice)
        to_pdf = page.derotation_matrix * ~page.transformation_matrix
        look = "/Border [0 0 0]"
        if self.line:
            look = f"/BS << /W 1 /S /U >> /C [{' '.join(map(str, COLOR))}]"
        for rect in self.rects:
            box = pymupdf.Rect(rect) * to_pdf
            box.normalize()
            xref = doc.get_new_xref()
            doc.update_object(
                xref,
                f"<< /Type /Annot /Subtype /Link /F 4 /Rect [{box.x0:.2f} {box.y0:.2f} "
                f"{box.x1:.2f} {box.y1:.2f}] {look} /P {page.xref} 0 R {self._leads(doc)}"
                f" /{NAME_KEY} {_pdf_string(self.name)} >>",
            )
            items.append(xref)
        _set_annots(doc, page, kind if kind != "none" else "array", holder, items)
        return [self.page]

    def _leads(self, doc) -> str:
        import pymupdf

        if self.address:
            return f"/A << /S /URI /URI {_pdf_string(self.address)} >>"
        target = doc[self.target_page]
        if self.target_top is None:
            return f"/Dest [{target.xref} 0 R /XYZ null null null]"
        top = max(0.0, min(target.rect.height, self.target_top))
        to_pdf = target.derotation_matrix * ~target.transformation_matrix
        spot = pymupdf.Point(0, top) * to_pdf
        return f"/Dest [{target.xref} 0 R /XYZ {spot.x:.2f} {spot.y:.2f} null]"

    def undo(self, doc) -> list[int]:
        if not 0 <= self.page < doc.page_count:
            return []
        page = doc[self.page]
        kind, holder, items = _annots(doc, page)
        kept = [item for item in items if _string(doc, item, NAME_KEY) != self.name]
        if len(kept) != len(items):
            _set_annots(doc, page, kind, holder, kept)
        return [self.page]

    def to_dict(self) -> dict:
        return {
            "what": "page_link",
            "page": self.page,
            "rects": [list(rect) for rect in self.rects],
            "name": self.name,
            "address": self.address,
            "target_page": self.target_page,
            "target_top": self.target_top,
            "line": self.line,
        }

    @classmethod
    def from_dict(cls, data: dict) -> AddPageLink:
        top = data.get("target_top")
        return cls(
            int(data["page"]),
            tuple(tuple(float(n) for n in rect) for rect in data["rects"]),
            str(data["name"]),
            str(data.get("address", "")),
            int(data.get("target_page", -1)),
            None if top is None else float(top),
            data.get("line") is not False,
        )


register_reader("page_link", AddPageLink.from_dict)


def parts_of(doc, number: int, xref: int) -> tuple[tuple[int, Rect], ...]:
    """The pieces (object, rectangle as shown) of the link ``xref``: one made
    here over several lines has one for each."""
    page = doc[number]
    name = _string(doc, xref, NAME_KEY)
    items = _annots(doc, page)[2] if name else [xref]
    found = []
    for item in items:
        if item != xref and _string(doc, item, NAME_KEY) != name:
            continue
        rect = _shown_rect(doc, page, item)
        if rect is not None:
            found.append((item, rect))
    return tuple(found)


def remove(page: int, parts: tuple[tuple[int, Rect], ...], *instead):
    """The order that takes a link away (all its pieces), and puts
    ``instead`` in its place, if given: one change."""
    gone = [notes.Remove(Foreign(page, (xref,), "Link", rect)) for xref, rect in parts]
    return Together((*gone, *instead))
