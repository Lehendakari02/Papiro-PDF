"""The links of a page that do not open another PDF: to a web, to an e-mail
address, or to another place of the same document (task H.1).

The links to other PDFs are in ``app.core.doc_links``. Here they are read,
whoever made them; ``app.core.link_orders`` makes them and takes them away.

Only webs (http, https) and e-mail addresses are ever opened. Any other
address (a file of the computer, a program, a script) is kept as ``blocked``,
so that a click says why nothing opens instead of doing nothing.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from urllib.parse import quote

Rect = tuple[float, float, float, float]

OPENED = frozenset({"http", "https", "mailto"})
_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*):")
# «www.boe.es/algo»: many documents write the address without its «https://».
_BARE_WEB = re.compile(r"^(?:[\w\-]+\.)+[A-Za-z]{2,}(?::\d+)?(?:[/?#]|$)")
_BARE_MAIL = re.compile(r"^[^\s@/:]+@(?:[\w\-]+\.)+[A-Za-z]{2,}$")


@dataclass(frozen=True)
class PageLink:
    """A link to a web or an e-mail (``address``) or to a page (``page``)."""

    rect: Rect  # on the page as shown
    address: str = ""
    blocked: bool = False  # an address this program never opens
    page: int = -1  # of this document, from 0
    top: float | None = None  # how far down that page as shown, in points
    name: str = ""  # "" for one made by another program
    line: bool = False  # it has a line under its words
    # Its pieces, one for each line it covers: object of the PDF and rectangle.
    parts: tuple[tuple[int, Rect], ...] = ()


def address_of(written: str) -> tuple[str, bool]:
    """The address to open for the one written in a link, and whether it is
    one that is never opened."""
    written = "".join(letter for letter in written if letter.isprintable()).strip()
    if _BARE_MAIL.match(written):
        return f"mailto:{written}", False
    if _BARE_WEB.match(written):
        return f"http://{written}", False
    scheme = _SCHEME.match(written)
    return written, scheme is None or scheme.group(1).lower() not in OPENED


def _place_of(doc, link: dict) -> tuple[int, float | None]:
    """The page a link leads to (-1: nowhere) and how far down it, as shown."""
    name = link.get("nameddest")
    if name:
        # For a place with a name, ``get_links`` gives the height as written
        # in the PDF (from the bottom, before turning the page): asked again.
        page, _x, top = doc.resolve_link(f"#nameddest={quote(str(name))}")
        return int(page), None if math.isnan(top) else float(top)
    page, point = link.get("page", -1), link.get("to")
    return page if isinstance(page, int) else -1, getattr(point, "y", None)


def page_links(doc, number: int) -> list[PageLink]:
    """The links of a page to a web, an e-mail or a place of the document.

    One that leads nowhere (a page that does not exist) is not a link."""
    import pymupdf

    from app.core.doc_links import NAME_KEY, _string
    from app.core.link_orders import parts_of

    found = []
    for link in doc[number].get_links():
        xref = link.get("xref") or 0
        whose = {
            "name": _string(doc, xref, NAME_KEY) if xref else "",
            "line": bool(xref) and doc.xref_get_key(xref, "BS/S")[1] == "/U",
            "parts": parts_of(doc, number, xref) if xref else (),
        }
        kind = link.get("kind")
        rect = tuple(float(n) for n in link["from"])
        # An address with no «https://» comes as LINK_LAUNCH, and the order to
        # start a program or open a file as LINK_GOTOR, like another PDF.
        if kind in (pymupdf.LINK_URI, pymupdf.LINK_LAUNCH):
            written = str(link.get("uri") or link.get("file") or "")
            if written.strip():
                address, blocked = address_of(written)
                found.append(PageLink(rect, address, blocked, **whose))
        elif kind == pymupdf.LINK_GOTOR:
            file = str(link.get("file") or "")
            if file and not file.lower().endswith(".pdf"):  # a PDF is a DocLink
                found.append(PageLink(rect, file, blocked=True, **whose))
        elif kind in (pymupdf.LINK_GOTO, pymupdf.LINK_NAMED):
            page, top = _place_of(doc, link)
            if 0 <= page < doc.page_count:
                found.append(PageLink(rect, page=page, top=top, **whose))
    return found
