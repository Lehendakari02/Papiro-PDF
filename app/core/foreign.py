"""Annotations made by other programs (Edge, Adobe…): they can be taken away.

They are not changed, moved or copied: what another program made is kept as it
is, and only taken off the page or put back. Taking one away removes it from
its page's list of annotations, and Deshacer puts back exactly what was
there, with its look, its pop-up and the replies to it.

Saving leaves out of the file whatever nothing uses any more, so what was taken
away really goes (see ``app.core.saving``). For Deshacer to work after saving
too (also when the program saves by itself), the order that takes one away
keeps a copy of its objects (``Foreign.prepared``, done by the helper just
before taking it away): putting it back writes them again under their own
numbers, which nothing else takes in the meantime.

Never touched: form fields and signatures (``Widget``), links, pop-ups on
their own (they go with their annotation) and areas marked to be blacked out.
Those are not read as annotations at all.
"""

import base64
import re
from dataclasses import dataclass, replace

from app.core.commands import CommandError, register_reader
from app.core.search import Rect

OTHER = "other"  # what is not read as a note, a text, a drawing or a mark
KEY_PREFIX = "#"  # the name an annotation of another program goes by here
# Kinds of annotation that are read only as "something there", to be taken away.
OTHER_TYPES = frozenset(
    {"Polygon", "PolyLine", "Squiggly", "Stamp", "Caret", "FileAttachment", "Sound"}
)
_REFERENCE = re.compile(r"(\d+)\s+(\d+)\s+R")
_TIES = frozenset({"P", "Popup", "IRT", "Parent"})  # where an annotation belongs
# A copy is kept only of what is reasonably small: beyond this, taking it away
# and saving cannot be undone (the window says so before saving).
MAX_KEPT_OBJECTS = 64
MAX_KEPT_BYTES = 4 * 1024 * 1024

Kept = tuple[int, str, bytes | None]  # an object: its number, its text, its stream


def key_of(xref: int) -> str:
    return f"{KEY_PREFIX}{xref}"


@dataclass(frozen=True)
class Foreign:
    """An annotation of another program, as it is on its page.

    Applying it puts it on the page (back); undoing it takes it away. So
    ``notes.Remove(foreign)`` takes it away, and Deshacer puts it back.
    """

    page: int
    xrefs: tuple[int, ...]  # the annotation, then its pop-up and the replies to it
    subtype: str  # what it is ("Highlight", "Ink"…): checked before touching it
    rect: Rect  # where it is, as the page is shown
    # A copy of its objects, to put it back after a save left them out.
    kept: tuple[Kept, ...] = ()
    # Whether a copy was tried and could not be made (too big): see ``prepared``.
    too_big: bool = False

    @property
    def name(self) -> str:
        return key_of(self.xrefs[0])

    def pages(self) -> list[int]:
        return [self.page]

    @property
    def restorable(self) -> bool:
        """Whether it can be put back even after saving without it."""
        return bool(self.kept)

    def prepared(self, doc) -> "Foreign":
        """The same order with a copy of its objects, taken from ``doc`` now."""
        if self.kept or self.too_big:
            return self
        self._check(doc)
        kept = _copy_of(doc, self.xrefs)
        return replace(self, kept=kept) if kept else replace(self, too_big=True)

    def apply(self, doc) -> list[int]:
        if self.kept and not self._is_there(doc):
            _write_again(doc, self.kept)
        self._check(doc)
        listed, holder = _annotations(doc, self.page)
        there = {xref for xref, _ in listed}
        listed += [(xref, 0) for xref in self.xrefs if xref not in there]
        _write(doc, self.page, listed, holder)
        # Its page may be another object now (taken away and put back since):
        # the old one, with all it had, must not stay in the file for this.
        page = f"{doc.page_xref(self.page)} 0 R"
        for xref in self.xrefs:
            kind, value = doc.xref_get_key(xref, "P")
            if kind == "xref" and value != page:
                doc.xref_set_key(xref, "P", page)
            kind, value = doc.xref_get_key(xref, "IRT")
            answered = int(value.split()[0]) if kind == "xref" else xref
            if answered not in there and answered not in self.xrefs:
                now = _same_one(doc, _what_it_says(doc, answered), there)
                if now is not None:
                    doc.xref_set_key(xref, "IRT", f"{now} 0 R")
        return self.pages()

    def undo(self, doc) -> list[int]:
        self._check_page(doc)
        listed, holder = _annotations(doc, self.page)
        gone = self._on_the_page(doc, {xref for xref, _ in listed})
        _write(doc, self.page, [entry for entry in listed if entry[0] not in gone], holder)
        return self.pages()

    def _on_the_page(self, doc, listed: set[int]) -> set[int]:
        """The numbers it has on its page now, with its family.

        They are others when the page was put back from a copy (undoing
        «Tapar datos», redoing pages put in…): it is then the annotation that
        says exactly the same."""
        if self.xrefs[0] in listed and self._is_there(doc):
            return set(self.xrefs)
        wanted = None
        if self.kept:
            wanted = _what_text_says(self.kept[0][1])
        elif self._is_there(doc):
            wanted = _what_it_says(doc, self.xrefs[0])
        now = _same_one(doc, wanted, listed) if wanted else None
        if now is None:
            raise CommandError("the annotation is not on its page")
        return set(_family_of(doc, now, families_of(doc, self.page)))

    def _is_there(self, doc) -> bool:
        xref = self.xrefs[0]
        return 0 < xref < doc.xref_length() and _subtype(doc, xref) == self.subtype

    def _check_page(self, doc) -> None:
        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"no page {self.page}")

    def _check(self, doc) -> None:
        self._check_page(doc)
        xref = self.xrefs[0]
        if not 0 < xref < doc.xref_length() or _subtype(doc, xref) != self.subtype:
            raise CommandError("that annotation is not in this document")

    def to_dict(self) -> dict:
        return (
            {
                "what": "foreign",
                "page": self.page,
                "xrefs": list(self.xrefs),
                "subtype": self.subtype,
                "rect": list(self.rect),
            }
            | (
                {
                    "kept": [
                        [xref, text, None if data is None else base64.b64encode(data).decode()]
                        for xref, text, data in self.kept
                    ]
                }
                if self.kept
                else {}
            )
            | ({"too_big": True} if self.too_big else {})
        )

    @classmethod
    def from_dict(cls, data: dict) -> "Foreign":
        xrefs = tuple(int(xref) for xref in data["xrefs"])
        if not xrefs:
            raise ValueError("no annotation")
        x0, y0, x1, y1 = (float(value) for value in data["rect"])
        kept = tuple(
            (int(xref), str(text), None if stream is None else base64.b64decode(stream))
            for xref, text, stream in data.get("kept", ())
        )
        return cls(
            int(data["page"]),
            xrefs,
            str(data["subtype"]),
            (x0, y0, x1, y1),
            kept,
            data.get("too_big") is True,
        )


register_reader("foreign", Foreign.from_dict)


@dataclass(frozen=True)
class PageFamilies:
    """What is on a page's list, and which annotations answer which."""

    listed: frozenset[int]
    replies: dict[int, tuple[int, ...]]  # an annotation -> the ones that answer it


def families_of(doc, page_number: int) -> PageFamilies:
    """Read once for a page, for every annotation of it."""
    listed = [xref for xref, _ in _annotations(doc, page_number)[0]]
    replies: dict[int, list[int]] = {}
    for xref in listed:
        kind, value = doc.xref_get_key(xref, "IRT")
        if kind == "xref":
            replies.setdefault(int(value.split()[0]), []).append(xref)
    return PageFamilies(frozenset(listed), {k: tuple(v) for k, v in replies.items()})


def foreign_of(
    doc, page_number: int, annotation, rect: Rect, families: PageFamilies | None = None
) -> Foreign:
    """The order for an annotation of another program, with its family:
    its pop-up and the replies to it (with theirs)."""
    families = families or families_of(doc, page_number)
    family = _family_of(doc, annotation.xref, families)
    return Foreign(page_number, family, annotation.type[1], rect)


def _family_of(doc, xref: int, families: PageFamilies) -> tuple[int, ...]:
    """An annotation, its pop-up and the replies to it (with theirs)."""
    family = [xref]

    def with_popup(member: int) -> None:
        kind, value = doc.xref_get_key(member, "Popup")
        if kind == "xref":
            popup = int(value.split()[0])
            if popup in families.listed and popup not in family:
                family.append(popup)

    with_popup(xref)
    answered = [xref]
    for member in answered:  # it grows: a reply may have replies of its own
        for reply in families.replies.get(member, ()):
            if reply not in family:
                family.append(reply)  # a reply to it: it goes with it
                with_popup(reply)
                answered.append(reply)
    return tuple(family)


def _what_it_says(doc, xref: int) -> dict[str, tuple[str, str]]:
    """What an annotation has, without the numbers of the objects it points to
    nor what ties it to its page and to others: the same for an annotation
    and for a copy of it."""
    said = {}
    for key in doc.xref_get_keys(xref):
        kind, value = doc.xref_get_key(xref, key)
        if kind != "null" and key not in _TIES:
            said[key] = (kind, value if kind == "string" else _REFERENCE.sub("R", value))
    return said


def _same_one(doc, wanted: dict, listed) -> int | None:
    """The annotation of a page that says just that, if there is one."""
    return next((xref for xref in sorted(listed) if _what_it_says(doc, xref) == wanted), None)


def _what_text_says(text: str) -> dict[str, tuple[str, str]]:
    """The same, of an object as a copy of it keeps it (``Kept``)."""
    import pymupdf

    with pymupdf.open() as scratch:
        xref = scratch.get_new_xref()
        scratch.update_object(xref, text)
        return _what_it_says(scratch, xref)


def _subtype(doc, xref: int) -> str:
    kind, value = doc.xref_get_key(xref, "Subtype")
    return value.lstrip("/") if kind == "name" else ""


def _annotations(doc, page_number: int) -> tuple[list[tuple[int, int]], int | None]:
    """The page's list of annotations, (xref, generation) each, and the object
    that holds the list when it is kept apart from the page (else None)."""
    page_xref = doc.page_xref(page_number)
    kind, value = doc.xref_get_key(page_xref, "Annots")
    holder = None
    if kind == "xref":
        holder = int(value.split()[0])
        value = doc.xref_object(holder, compressed=True)
    elif kind != "array":
        return [], None
    return [(int(x), int(g)) for x, g in _REFERENCE.findall(value)], holder


def _write(doc, page_number: int, listed: list[tuple[int, int]], holder: int | None) -> None:
    text = "[" + " ".join(f"{xref} {generation} R" for xref, generation in listed) + "]"
    if holder is not None:
        doc.update_object(holder, text)
    else:
        doc.xref_set_key(doc.page_xref(page_number), "Annots", text)


def _copy_of(doc, xrefs: tuple[int, ...]) -> tuple[Kept, ...]:
    """The objects of an annotation and its family, with all they point to
    (their look, its fonts…), except the page. Empty if it is too much."""
    seen: set[int] = set()
    waiting = list(xrefs)
    kept: list[Kept] = []
    size = 0
    while waiting:
        xref = waiting.pop(0)
        if xref in seen or not 0 < xref < doc.xref_length():
            continue
        seen.add(xref)
        text = doc.xref_object(xref, compressed=True)
        if doc.xref_get_key(xref, "Type") in (("name", "/Page"), ("name", "/Pages")):
            continue  # the page stays where it is
        data = doc.xref_stream(xref) if doc.xref_is_stream(xref) else None
        size += len(text) + len(data or b"")
        if len(kept) >= MAX_KEPT_OBJECTS or size > MAX_KEPT_BYTES:
            return ()
        kept.append((xref, text, data))
        waiting += [int(number) for number, _ in _REFERENCE.findall(text)]
    return tuple(kept)


def _write_again(doc, kept: tuple[Kept, ...]) -> None:
    """Write the copied objects back where they were missing.

    Only numbers left empty are written (what is still there, like a font
    others use too, is not touched). A number taken by something else means
    the copy no longer fits this document: nothing is written.
    """
    missing = []
    for xref, text, data in kept:
        if not 0 < xref < doc.xref_length():
            raise CommandError("that annotation is not in this document")
        if doc.xref_object(xref, compressed=True).strip() == "null":
            missing.append((xref, text, data))
    for xref, text, data in missing:
        doc.update_object(xref, text)
        if data is not None:
            doc.update_stream(xref, data)
