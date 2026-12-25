"""Changing the document's own index (its outline): adding, renaming, moving,
nesting and taking away sections, also the ones it came with (task H.6).

A section is known by its *place*: ``(2, 0)`` is the first one inside the
third. Only the items that change are written, so what another program put in
the rest (named places, colours, links to a web…) stays as it was. The user's
bookmarks live in the same tree, under an item of their own
(``app.core.bookmarks``), and count as any other item here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from app.core.bookmarks import _children, _destination, _link, _outlines
from app.core.commands import CommandError, register_reader

Place = tuple[int, ...]

# What an item says of its neighbours: written again wherever it goes.
_KIN = frozenset({"Parent", "Prev", "Next", "First", "Last", "Count"})
_CHANGED = ("Title", "Dest", "A")  # what ``ChangeSection`` may write
# The page a place starts with: «[12 0 R /XYZ…» or «/S /GoTo /D [12 0 R…».
_PAGE_REF = re.compile(r"(^\s*\[\s*|/D\s*\[\s*)(\d+) 0 R")
_PLACE_APART = re.compile(r"/D\s+(\d+) 0 R")
_PAGE_MARK = re.compile(r"(^\s*\[\s*|/D\s*\[\s*)<page (\d+)>")


def without(place: Place, gone: Place) -> Place:
    """What ``place`` is called once the item at ``gone`` is taken out."""
    level = len(gone) - 1
    if len(place) > level and place[:level] == gone[:level] and place[level] > gone[level]:
        return (*place[:level], place[level] - 1, *place[level + 1 :])
    return place


def _tidy(title: str) -> str:
    return " ".join(title.split())


def _title(doc, item: int) -> str:
    kind, value = doc.xref_get_key(item, "Title")
    return _tidy(value) if kind == "string" else ""


def _parent_at(doc, place: Place, create: bool = False) -> int:
    parent = _outlines(doc, create)
    for index in place[:-1]:
        children = _children(doc, parent) if parent else []
        if not 0 <= index < len(children):
            raise CommandError(f"no section at {place}")
        parent = children[index]
    if not place or not parent:
        raise CommandError(f"no section at {place}")
    return parent


def _item_at(doc, place: Place, title: str) -> int:
    """The item at a place. Its title is looked at too: better to change
    nothing than another section."""
    children = _children(doc, _parent_at(doc, place))
    if not 0 <= place[-1] < len(children):
        raise CommandError(f"no section at {place}")
    item = children[place[-1]]
    if _title(doc, item) != _tidy(title):
        raise CommandError(f"another section at {place}")
    return item


def _take_out(doc, place: Place, item: int) -> None:
    parent = _parent_at(doc, place)
    _link(doc, parent, [child for child in _children(doc, parent) if child != item])


def _put_in(doc, place: Place, item: int) -> None:
    parent = _parent_at(doc, place, create=True)
    children = _children(doc, parent)
    if not 0 <= place[-1] <= len(children):
        raise CommandError(f"no room for a section at {place}")
    children.insert(place[-1], item)
    _link(doc, parent, children)


def _written(doc, item: int, key: str, pages: dict[int, int]) -> str:
    """A key as the PDF writes it. The page it leads to goes by its number:
    the page may be another object when this is read again."""
    import pymupdf

    kind, value = doc.xref_get_key(item, key)
    if kind == "string":
        return pymupdf.get_pdf_str(value)
    if kind == "null":
        return "null"
    if key not in ("Dest", "A"):
        return value
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    apart = _PLACE_APART.search(value) if key == "A" else None
    if apart is not None:  # some programs write the place as an object of its own
        inside = doc.xref_object(int(apart[1]), compressed=True).strip()
        if inside.startswith("["):
            value = value[: apart.start()] + f"/D {inside}" + value[apart.end() :]
    return _PAGE_REF.sub(
        lambda found: (
            f"{found[1]}<page {pages[int(found[2])]}>" if int(found[2]) in pages else found[0]
        ),
        value,
        count=1,
    )


def _back(doc, value: str) -> str:
    def page(found) -> str:
        number = min(int(found[2]), doc.page_count - 1)
        return f"{found[1]}{doc.page_xref(number)} 0 R"

    return _PAGE_MARK.sub(page, value, count=1)


def _page_numbers(doc) -> dict[int, int]:
    return {doc.page_xref(number): number for number in range(doc.page_count)}


@dataclass(frozen=True)
class Kept:
    """A section taken away, with everything it had and those inside it."""

    keys: tuple[tuple[str, str], ...]
    inside: tuple[Kept, ...] = ()
    closed: bool = False

    def to_list(self) -> list:
        return [dict(self.keys), [kept.to_list() for kept in self.inside], self.closed]

    @classmethod
    def from_list(cls, data: list) -> Kept:
        keys, inside, closed = data
        return cls(
            tuple((str(key), str(value)) for key, value in keys.items()),
            tuple(map(cls.from_list, inside)),
            bool(closed),
        )


def _closed(doc, item: int) -> bool:
    kind, value = doc.xref_get_key(item, "Count")
    return kind == "int" and int(value) < 0


def _keep(doc, item: int, pages: dict[int, int]) -> Kept:
    keys = [key for key in doc.xref_get_keys(item) if key not in _KIN]
    return Kept(
        tuple((key, _written(doc, item, key, pages)) for key in keys),
        tuple(_keep(doc, child, pages) for child in _children(doc, item)),
        _closed(doc, item),
    )


def _make(doc, kept: Kept) -> int:
    item = doc.get_new_xref()
    body = " ".join(f"/{key} {_back(doc, value)}" for key, value in kept.keys)
    doc.update_object(item, f"<< {body} >>")
    if kept.inside:
        if kept.closed:
            doc.xref_set_key(item, "Count", "-1")  # the right number comes with ``_link``
        _link(doc, item, [_make(doc, inside) for inside in kept.inside])
    return item


class _OfTheOutline:
    outline_change = True  # the outline is read again after it

    def pages(self) -> list[int]:
        return []  # no page looks different


@dataclass(frozen=True)
class AddSection(_OfTheOutline):
    """A new section at ``place``, leading to a height of a page (points from
    its top, as it is shown)."""

    place: Place
    title: str
    page: int
    top: float = 0.0

    def apply(self, doc) -> list[int]:
        import pymupdf

        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"no page {self.page}")
        item = doc.get_new_xref()
        doc.update_object(
            item,
            f"<< /Title {pymupdf.get_pdf_str(self.title)}"
            f" /Dest {_destination(doc, self.page, self.top)} >>",
        )
        _put_in(doc, self.place, item)
        return []

    def undo(self, doc) -> list[int]:
        _take_out(doc, self.place, _item_at(doc, self.place, self.title))
        return []

    def to_dict(self) -> dict:
        return {
            "what": "add section",
            "place": list(self.place),
            "title": self.title,
            "page": self.page,
            "top": self.top,
        }

    @classmethod
    def from_dict(cls, data: dict) -> AddSection:
        return cls(_place(data["place"]), str(data["title"]), int(data["page"]), float(data["top"]))


@dataclass(frozen=True)
class ChangeSection(_OfTheOutline):
    """Another title for a section or, with ``page``, another place to lead to.
    ``title`` is the one it has."""

    place: Place
    title: str
    new_title: str = ""  # empty: the same
    page: int = -1  # -1: where it led
    top: float = 0.0
    was: tuple[tuple[str, str], ...] = ()  # what it said before

    def prepared(self, doc) -> ChangeSection:
        item = _item_at(doc, self.place, self.title)
        pages = _page_numbers(doc)
        return replace(self, was=tuple((key, _written(doc, item, key, pages)) for key in _CHANGED))

    def apply(self, doc) -> list[int]:
        import pymupdf

        item = _item_at(doc, self.place, self.title)
        if self.page >= doc.page_count:
            raise CommandError(f"no page {self.page}")
        if self.new_title:
            doc.xref_set_key(item, "Title", pymupdf.get_pdf_str(self.new_title))
        if self.page >= 0:
            doc.xref_set_key(item, "A", "null")
            doc.xref_set_key(item, "Dest", _destination(doc, self.page, self.top))
        return []

    def undo(self, doc) -> list[int]:
        item = _item_at(doc, self.place, self.new_title or self.title)
        for key, value in self.was:
            doc.xref_set_key(item, key, _back(doc, value))
        return []

    def to_dict(self) -> dict:
        return {
            "what": "change section",
            "place": list(self.place),
            "title": self.title,
            "new_title": self.new_title,
            "page": self.page,
            "top": self.top,
            "was": dict(self.was),
        }

    @classmethod
    def from_dict(cls, data: dict) -> ChangeSection:
        return cls(
            _place(data["place"]),
            str(data["title"]),
            str(data.get("new_title", "")),
            int(data.get("page", -1)),
            float(data.get("top", 0.0)),
            tuple((str(key), str(value)) for key, value in dict(data.get("was") or {}).items()),
        )


@dataclass(frozen=True)
class MoveSection(_OfTheOutline):
    """A section, with those inside it, to another place. ``target`` is its
    place once it is there."""

    place: Place
    target: Place
    title: str

    def apply(self, doc) -> list[int]:
        self._move(doc, self.place, self.target)
        return []

    def undo(self, doc) -> list[int]:
        self._move(doc, self.target, self.place)
        return []

    def _move(self, doc, place: Place, target: Place) -> None:
        item = _item_at(doc, place, self.title)
        _take_out(doc, place, item)
        try:
            _put_in(doc, target, item)
        except CommandError:
            _put_in(doc, place, item)  # never lose it
            raise

    def to_dict(self) -> dict:
        return {
            "what": "move section",
            "place": list(self.place),
            "target": list(self.target),
            "title": self.title,
        }

    @classmethod
    def from_dict(cls, data: dict) -> MoveSection:
        return cls(_place(data["place"]), _place(data["target"]), str(data["title"]))


@dataclass(frozen=True)
class RemoveSection(_OfTheOutline):
    """Take away a section and those inside it (the pages stay)."""

    place: Place
    title: str
    kept: Kept | None = None  # how it was, to put it back

    def prepared(self, doc) -> RemoveSection:
        item = _item_at(doc, self.place, self.title)
        return replace(self, kept=_keep(doc, item, _page_numbers(doc)))

    def apply(self, doc) -> list[int]:
        _take_out(doc, self.place, _item_at(doc, self.place, self.title))
        return []

    def undo(self, doc) -> list[int]:
        if self.kept is None:
            raise CommandError("nothing kept to put the section back")
        _put_in(doc, self.place, _make(doc, self.kept))
        return []

    def to_dict(self) -> dict:
        return {
            "what": "remove section",
            "place": list(self.place),
            "title": self.title,
            "kept": self.kept.to_list() if self.kept else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> RemoveSection:
        kept = data.get("kept")
        return cls(
            _place(data["place"]), str(data["title"]), Kept.from_list(kept) if kept else None
        )


def _place(data) -> Place:
    return tuple(int(index) for index in data)


register_reader("add section", AddSection.from_dict)
register_reader("change section", ChangeSection.from_dict)
register_reader("move section", MoveSection.from_dict)
register_reader("remove section", RemoveSection.from_dict)


# ---- where a section goes ----------------------------------------------------


def place_for(entries, page: int, top: float) -> Place:
    """Where a new section that starts there belongs, among the ``entries`` of
    ``outline.read_outline``: right after the last one that starts before it,
    at the same level (or inside it, if it has others that start later)."""
    last, first = None, 0
    for entry in entries:
        if entry.group:
            first = entry.place[0] + 1  # the user's own bookmarks go before
        elif not entry.bookmark and entry.page >= 0 and entry.place:
            if (entry.page, entry.top or 0.0) > (page, top):
                break
            last = entry
    if last is None:
        return (first,)
    if any(entry.place[:-1] == last.place for entry in entries):
        return (*last.place, 0)
    return (*last.place[:-1], last.place[-1] + 1)


def places_near(entries, place: Place) -> dict[str, Place]:
    """Where a section can be moved with one step: «up», «down», «in» (inside
    the one before) and «out» (after the one that holds it)."""
    taken = {entry.place for entry in entries}
    closed = {entry.place for entry in entries if entry.group or entry.bookmark}
    *above, index = place
    near = {}
    before, after = (*above, index - 1), (*above, index + 1)
    if index and before not in closed:
        near["up"] = before
        near["in"] = (*before, sum(1 for other in taken if other[:-1] == before))
    if after in taken and after not in closed:
        near["down"] = after
    if above:
        near["out"] = (*above[:-1], above[-1] + 1)
    return near
