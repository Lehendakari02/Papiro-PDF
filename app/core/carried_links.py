"""The links of pages that are copied to another document («Unir», «Dividir»,
«Insertar», «Extraer», «Copiar páginas»).

The engine makes them again from what it understands of them, and on the way
loses those to a place with a name (the usual ones in the index of a law), the
line under their words and this program's own mark. Here each one is copied as
it is written. A link to another page follows it to the new document; if that
page has not been copied, the link has nowhere to go and is left out.
"""

from __future__ import annotations

import re

from app.core.doc_links import _annots, _set_annots

MAX_DEPTH = 6  # objects inside objects: more is a loop
# What is left out: it points to the document it came from.
_NOT_COPIED = frozenset(
    {"P", "Parent", "Popup", "StructParent", "AP", "AS", "OC", "A", "Dest", "PA"}
)
_FOLLOWED = frozenset({"/URI", "/GoTo", "/GoToR", "/Launch", "/Named"})
# A text in brackets (left alone), or a reference to another object.
_PIECES = re.compile(r"\((?:\\.|[^\\()])*\)|(\d+)\s+\d+\s+R\b", re.DOTALL)


def _whole(doc, text: str, pages: dict[int, str], depth: int = 0) -> str | None:
    """The same text with what it refers to written inside it. A page becomes
    its reference in the new document (``pages``); None if it has none."""
    failed = False

    def put(found: re.Match) -> str:
        nonlocal failed
        if found.group(1) is None:
            return found.group(0)
        xref = int(found.group(1))
        if xref in pages:
            return pages[xref]
        inside = None
        if depth < MAX_DEPTH and 0 < xref < doc.xref_length() and not doc.xref_is_stream(xref):
            inside = doc.xref_object(xref, compressed=True)
        if inside is None or doc.xref_get_key(xref, "Type")[1] == "/Page":
            failed = True
            return "null"
        written = _whole(doc, inside, pages, depth + 1)
        if written is None:
            failed = True
            return "null"
        return written

    text = _PIECES.sub(put, text)
    return None if failed else text


def _written(doc, xref: int, key: str, pages: dict[int, str]) -> str | None:
    kind, value = doc.xref_get_key(xref, key)
    if kind == "null":
        return None
    if kind == "string":
        import pymupdf

        return pymupdf.get_pdf_str(value)
    return _whole(doc, value, pages)


class _Names:
    """The places with a name of a document, read only if a link needs them."""

    def __init__(self, doc) -> None:
        self._doc, self._found = doc, None

    def place(self, name: str, pages: dict[int, str]) -> str | None:
        if self._found is None:
            try:
                self._found = self._doc.resolve_names()
            except Exception:  # a broken list of names: those links lead nowhere
                self._found = {}
        spot = self._found.get(name)
        if not spot or not 0 <= spot.get("page", -1) < self._doc.page_count:
            return None
        page = pages.get(self._doc.page_xref(spot["page"]))
        if page is None:
            return None
        if spot.get("dest"):  # «/Fit», «/FitH 700»…
            return f"[{page} {str(spot['dest']).strip('[] ')}]"
        x, y = spot.get("to") or (0, 0)
        return f"[{page} /XYZ {x:g} {y:g} {spot.get('zoom') or 0:g}]"


def _destination(doc, xref: int, key: str, names: _Names, pages: dict[int, str]) -> str | None:
    kind, value = doc.xref_get_key(xref, key)
    if kind == "xref":  # an array kept apart (or a name, hardly ever)
        value = doc.xref_object(int(value.split()[0]), compressed=True).strip()
        kind = "array" if value.startswith("[") else kind
    if kind == "name":
        return names.place(value.lstrip("/"), pages)
    if kind == "string":
        return names.place(value, pages)
    return _whole(doc, value, pages) if kind == "array" else None


def _link(doc, xref: int, names: _Names, pages: dict[int, str]) -> str | None:
    """The link ``xref`` as it goes in the new document, or None."""
    if doc.xref_get_key(xref, "Dest")[0] != "null":
        place = _destination(doc, xref, "Dest", names, pages)
        leads = f"/Dest {place}" if place else None
    else:
        action = doc.xref_get_key(xref, "A/S")[1]
        if action not in _FOLLOWED:
            return None
        if action == "/GoTo":
            place = _destination(doc, xref, "A/D", names, pages)
            leads = f"/A <</S/GoTo/D {place}>>" if place else None
        else:
            written = _written(doc, xref, "A", pages)
            leads = f"/A {written}" if written else None
    if leads is None:
        return None
    kept = []
    for key in doc.xref_get_keys(xref):
        if key not in _NOT_COPIED:
            value = _written(doc, xref, key, pages)
            if value is not None:
                kept.append(f"/{key} {value}")
    return " ".join([*kept, leads])


def can_carry(doc, number: int) -> bool:
    """Whether every link of the page is an object of its own: the few
    documents that write them inside the page are left to the engine."""
    return all(link.get("xref") for link in doc[number].get_links())


def carry(source, target, pairs) -> None:
    """Write in the pages of ``target`` the links of those of ``source``
    (``pairs``: number in ``source``, number in ``target``). A link to a
    page copied twice goes to its first copy, or to its own page."""
    copies: dict[int, list[int]] = {}
    for old, new in pairs:
        copies.setdefault(old, []).append(new)
    names = _Names(source)
    first = {source.page_xref(old): found[0] for old, found in copies.items()}
    pages = {xref: f"{target.page_xref(new)} 0 R" for xref, new in first.items()}
    for old, new in pairs:
        links = [
            xref
            for xref in _annots(source, source[old])[2]
            if source.xref_get_key(xref, "Subtype")[1] == "/Link"
        ]
        if not links:
            continue
        own = {**pages, source.page_xref(old): f"{target.page_xref(new)} 0 R"}
        page = target[new]
        kind, holder, items = _annots(target, page)
        items = list(items)
        for xref in links:
            text = _link(source, xref, names, own)
            if text is None:
                continue
            made = target.get_new_xref()
            target.update_object(made, f"<<{text} /P {page.xref} 0 R>>")
            items.append(made)
        _set_annots(target, page, kind if kind != "none" else "array", holder, items)
