"""The outline of a document: its sections and the page where each one starts."""

from dataclasses import dataclass


@dataclass(frozen=True)
class OutlineEntry:
    """One line of the outline. ``page`` counts from 0; -1 means it leads nowhere."""

    level: int  # 1 for the main sections, 2 for those inside them...
    title: str
    page: int
    top: float | None = None  # where on the page (points, from the top), if known
    bookmark: str = ""  # the name of one of the user's bookmarks (app.core.bookmarks)
    group: bool = False  # the item that holds the user's bookmarks
    place: tuple[int, ...] = ()  # which one it is in the PDF: (2, 0), the first in the third


def _places(doc) -> dict[int, tuple[int, ...]]:
    """The place of every item in the PDF, by its object number."""
    from app.core.bookmarks import _children, _outlines

    places: dict[int, tuple[int, ...]] = {}
    waiting = [((), _outlines(doc, False))]
    while waiting:
        place, parent = waiting.pop()
        for index, item in enumerate(_children(doc, parent) if parent else ()):
            if item not in places:
                places[item] = (*place, index)
                waiting.append((places[item], item))
    return places


def _height(doc, details: dict, page: int) -> float | None:
    """How far down its page an item leads, in points as the page is shown;
    None if it only says the page."""
    import pymupdf

    point = details.get("to")
    if not isinstance(point, pymupdf.Point) or point.y != point.y:  # not a number
        return None
    if details.get("kind") == pymupdf.LINK_NAMED:
        # A place with a name comes as the PDF writes it, from below.
        if not point.x and not point.y:
            return None
        shown = doc[page]
        point = pymupdf.Point(0 if point.x != point.x else point.x, point.y)
        point = point * shown.transformation_matrix * shown.rotation_matrix
        return max(0.0, float(point.y))
    xref = details["xref"]
    kind, value = doc.xref_get_key(xref, "Dest")
    if kind == "null":
        kind, value = doc.xref_get_key(xref, "A/D")
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    parts = value.strip("[] ").replace("/", " /").split()
    for way, skipped in (("/XYZ", 2), ("/FitH", 1)):
        if way in parts:
            height = parts[parts.index(way) + skipped :][:1]
            if height and height[0] != "null":
                return max(0.0, float(point.y))
    return None


def read_outline(doc) -> list[OutlineEntry]:
    """Read the outline of an open PyMuPDF document. Empty if it has none.

    Outlines written by other programs are often sloppy: empty titles, pages
    that do not exist, levels that skip steps. They are tidied here so the
    interface can show them as they come.
    """
    from app.core.bookmarks import GROUP_KEY, NAME_KEY

    try:
        raw = doc.get_toc(simple=False)
    except Exception:
        return []  # a damaged outline is the same as no outline
    try:
        places = _places(doc)
    except Exception:
        places = {}  # it can be read, not changed
    entries: list[OutlineEntry] = []
    previous_level = 0
    for level, title, page, *rest in raw:
        title = " ".join(str(title).split())
        if not title:
            continue
        level = max(1, min(int(level), previous_level + 1))  # never skip a step down
        previous_level = level
        page = int(page) - 1
        if not 0 <= page < doc.page_count:
            page = -1
        details = rest[0] if rest and isinstance(rest[0], dict) else {}
        top, name, group = None, "", False
        xref = details.get("xref", 0)
        try:
            if xref:
                kind, value = doc.xref_get_key(xref, NAME_KEY)
                name = value if kind == "string" else ""
                group = doc.xref_get_key(xref, GROUP_KEY)[1] == "true"
                if page >= 0:
                    top = _height(doc, details, page)
        except Exception:
            pass  # a sloppy item still leads to its page
        entries.append(OutlineEntry(level, title, page, top, name, group, places.get(xref, ())))
    return entries
