"""Organising the pages of a document: turning, moving, taking them away and
putting in pages of other documents or pictures.

Each one is an order like the others (it can be undone, redone and written in
the recovery journal). They change which page is where, so each one says how
with ``layout``: for every page before, where it is after (or None if it is
gone), and the sizes of the pages after. The window follows with that, without
reading the whole document again.

Taking pages away keeps a copy of them first (``prepared``), so that undo puts
them back as they were (with what was written on them, their form fields,
the links to them and the outline entries that pointed to them), even after
saving.
"""

import base64
import contextlib
from dataclasses import dataclass

from app.core import layers, page_numbers
from app.core.commands import CommandError, register_reader

Size = tuple[float, float]
Mapping = list[int | None]  # for every page before: where it is after, or None

# A copy of the pages taken away bigger than this is not written in the
# recovery journal (it would make every change slow to write down): after a
# power cut, those pages could be taken away again but not put back.
MAX_JOURNAL_COPY = 32 * 1024 * 1024


def _clean_pages(pages, count: int | None = None) -> tuple[int, ...]:
    found = sorted({int(page) for page in pages})
    if not found:
        raise CommandError("no pages")
    if found[0] < 0 or (count is not None and found[-1] >= count):
        raise CommandError("a page that is not in the document")
    return tuple(found)


# ---- turning --------------------------------------------------------------


@dataclass(frozen=True)
class RotatePages:
    """Turn some pages ``by`` 90, 180 or 270 degrees, clockwise."""

    pages_: tuple[int, ...]
    by: int

    def pages(self) -> list[int]:
        return list(self.pages_)

    def layout(self, sizes: list[Size], undone: bool) -> tuple[Mapping, list[Size]]:
        new = list(sizes)
        if self.by % 180:
            for page in self.pages_:
                if 0 <= page < len(new):
                    new[page] = (new[page][1], new[page][0])
        return list(range(len(sizes))), new

    def _turn(self, doc, by: int) -> list[int]:
        if by % 90:
            raise CommandError(f"pages turn by quarters, not by {by}")
        pages = _clean_pages(self.pages_, doc.page_count)
        try:
            for number in pages:
                page = doc[number]
                page.set_rotation((page.rotation + by) % 360)
        except Exception as error:  # PyMuPDF raises several unrelated error types
            raise CommandError(f"cannot turn the page: {error}") from error
        return list(pages)

    def apply(self, doc) -> list[int]:
        return self._turn(doc, self.by)

    def undo(self, doc) -> list[int]:
        return self._turn(doc, -self.by)

    def to_dict(self) -> dict:
        return {"what": "rotate_pages", "pages": list(self.pages_), "by": self.by}

    @classmethod
    def from_dict(cls, data: dict) -> "RotatePages":
        return cls(_clean_pages(data["pages"]), int(data["by"]))


def rotate_pages(pages, by: int) -> RotatePages:
    return RotatePages(_clean_pages(pages), int(by) % 360)


# ---- moving ---------------------------------------------------------------


def moved_order(count: int, pages, to: int) -> list[int]:
    """The new order of the pages (the old number of each one, in order) when
    ``pages`` go together before the page that was at ``to`` (``count``:
    at the end), keeping their order."""
    chosen = list(_clean_pages(pages, count))
    rest = [page for page in range(count) if page not in chosen]
    place = sum(1 for page in rest if page < to)
    return rest[:place] + chosen + rest[place:]


@dataclass(frozen=True)
class MovePages:
    """Put ``pages`` together before the page that was at ``to`` (at the end
    when ``to`` is the number of pages)."""

    pages_: tuple[int, ...]
    to: int

    def pages(self) -> list[int]:
        return list(self.pages_)

    def _order(self, count: int) -> list[int]:
        return moved_order(count, self.pages_, max(0, min(count, self.to)))

    def first_after(self, count: int) -> int:
        """Where the first page moved is after moving them."""
        return self._order(count).index(self.pages_[0])

    def layout(self, sizes: list[Size], undone: bool) -> tuple[Mapping, list[Size]]:
        order = self._order(len(sizes))
        if undone:  # the page at place i goes back to order[i]
            mapping: Mapping = list(order)
            new = [sizes[0]] * len(sizes)
            for place, old in enumerate(order):
                new[old] = sizes[place]
            return mapping, new
        mapping = [0] * len(sizes)
        for place, old in enumerate(order):
            mapping[old] = place
        return mapping, [sizes[old] for old in order]

    def apply(self, doc) -> list[int]:
        order = self._order(doc.page_count)
        return self._select(doc, order)

    def undo(self, doc) -> list[int]:
        order = self._order(doc.page_count)
        back = [0] * len(order)
        for place, old in enumerate(order):
            back[old] = place
        return self._select(doc, back)

    @staticmethod
    def _select(doc, order: list[int]) -> list[int]:
        changed = [place for place, old in enumerate(order) if place != old]
        if changed:
            try:
                with page_numbers.going_with_pages(doc):
                    _rearrange(doc, order)
            except Exception as error:
                raise CommandError(f"cannot move the pages: {error}") from error
        return changed

    def to_dict(self) -> dict:
        return {"what": "move_pages", "pages": list(self.pages_), "to": self.to}

    @classmethod
    def from_dict(cls, data: dict) -> "MovePages":
        return cls(_clean_pages(data["pages"]), int(data["to"]))


def _staying(order: list[int]) -> set[int]:
    """The longest run of pages already in the right order: they stay put."""
    tails: list[int] = []  # place in ``order`` of the smallest tail of each length
    before = [-1] * len(order)
    for place, old in enumerate(order):
        low, high = 0, len(tails)
        while low < high:
            middle = (low + high) // 2
            if order[tails[middle]] < old:
                low = middle + 1
            else:
                high = middle
        before[place] = tails[low - 1] if low else -1
        if low == len(tails):
            tails.append(place)
        else:
            tails[low] = place
    staying, place = set(), tails[-1] if tails else -1
    while place != -1:
        staying.add(order[place])
        place = before[place]
    return staying


def _rearrange(doc, order: list[int]) -> None:
    """Put the pages in ``order`` (the old number of each new place) moving
    as few pages as possible, one by one.

    Not ``Document.select``: MuPDF's ``pdf_rearrange_pages`` reads memory it
    has already freed in documents with a structure tree (seen with valgrind
    on the BOE sample), which on Windows kills the helper process."""
    staying = _staying(order)
    current = list(range(len(order)))
    for old in order:  # first the pages that move go to the end, in their new order
        if old not in staying:
            doc.move_page(current.index(old), -1)
            current.remove(old)
            current.append(old)
    for place, old in enumerate(order):  # then each one to its place
        if old not in staying:
            doc.move_page(current.index(old), place)
            current.remove(old)
            current.insert(place, old)


def move_pages(pages, to: int) -> MovePages:
    return MovePages(_clean_pages(pages), int(to))


@dataclass(frozen=True)
class ReorderPages(MovePages):
    """Every page to a new place at once: ``order`` holds, for each new
    place, the number the page had before (tasks E3: interleave the fronts
    and backs of a scan; and putting the pages the other way round)."""

    order: tuple[int, ...] = ()

    def pages(self) -> list[int]:
        return [place for place, old in enumerate(self.order) if place != old]

    def _order(self, count: int) -> list[int]:
        if sorted(self.order) != list(range(count)):
            raise CommandError("the new order does not have every page once")
        return list(self.order)

    def to_dict(self) -> dict:
        return {"what": "reorder_pages", "order": list(self.order)}

    @classmethod
    def from_dict(cls, data: dict) -> "ReorderPages":
        return reorder_pages([int(old) for old in data["order"]])


def reorder_pages(order) -> ReorderPages:
    return ReorderPages((), 0, tuple(int(old) for old in order))


def interleaved(count: int, backs_reversed: bool = True) -> list[int]:
    """The order that puts the fronts (the first half) and the backs (the
    second half, last to first when ``backs_reversed``, as a scanner gives
    them after turning the pile over) one after the other: front 1, back 1…
    With an odd count the extra page is a front with no back."""
    fronts = list(range((count + 1) // 2))
    backs = list(range(len(fronts), count))
    if backs_reversed:
        backs.reverse()
    order: list[int] = []
    for place, front in enumerate(fronts):
        order.append(front)
        if place < len(backs):
            order.append(backs[place])
    return order


def reversed_order(count: int) -> list[int]:
    return list(range(count - 1, -1, -1))


# ---- taking away ----------------------------------------------------------


@dataclass(frozen=True)
class DeletePages:
    """Take ``pages`` away. ``prepared`` keeps a copy of them first, to undo it."""

    pages_: tuple[int, ...]
    kept: bytes = b""  # a PDF with the pages taken away, as they were
    sizes: tuple[Size, ...] = ()  # their sizes, as shown
    links: tuple = ()  # (page, link) of links on them or to them
    outline: tuple = ()  # the outline before, if some entry pointed to them
    fields: tuple = ()  # the names of their form fields, in order
    # What each entry of ``outline`` says in our own keys (the user's bookmarks).
    outline_keys: tuple = ()

    def pages(self) -> list[int]:
        return list(self.pages_)

    def layout(self, sizes: list[Size], undone: bool) -> tuple[Mapping, list[Size]]:
        taken = set(self.pages_)
        if undone:
            total = len(sizes) + len(self.pages_)
            rest = [page for page in range(total) if page not in taken]
            new: list[Size] = [(0.0, 0.0)] * total
            for place, page in enumerate(rest):
                new[page] = sizes[place]
            for page, size in zip(self.pages_, self.sizes or (), strict=False):
                new[page] = size
            for page in self.pages_:  # not known: as the page before or after
                if new[page] == (0.0, 0.0):
                    new[page] = sizes[min(page, len(sizes) - 1)] if sizes else (595.0, 842.0)
            return list(rest), new
        mapping: Mapping = []
        left = 0
        for page in range(len(sizes)):
            if page in taken:
                mapping.append(None)
            else:
                mapping.append(left)
                left += 1
        return mapping, [size for page, size in enumerate(sizes) if page not in taken]

    def prepared(self, doc) -> "DeletePages":
        """The same order, with a copy of what it takes away."""
        pages = _clean_pages(self.pages_, doc.page_count)
        if len(pages) >= doc.page_count:
            raise CommandError("a document cannot be left without pages")
        return copy_of_pages(doc, pages)

    def apply(self, doc) -> list[int]:
        pages = _clean_pages(self.pages_, doc.page_count)
        if len(pages) >= doc.page_count:
            raise CommandError("a document cannot be left without pages")
        try:
            taken = _field_roots(doc, pages)
            with page_numbers.going_with_pages(doc):
                doc.delete_pages(list(pages))
            # The engine leaves their fields in the form, belonging to no page:
            # a form that still asks for them. Those of no other page go too.
            _drop_fields(doc, taken - _field_roots(doc, range(doc.page_count)))
        except Exception as error:
            raise CommandError(f"cannot take the pages away: {error}") from error
        return list(range(pages[0], doc.page_count))

    def undo(self, doc) -> list[int]:
        import pymupdf

        if not self.kept:
            raise CommandError("no copy of the pages was kept")
        try:
            copy = pymupdf.open("pdf", self.kept)
        except Exception as error:
            raise CommandError(f"the copy of the pages cannot be read: {error}") from error
        if copy.page_count != len(self.pages_):
            raise CommandError("the copy does not have those pages")
        try:
            with copy, page_numbers.going_with_pages(doc, page_numbers.read(copy)):
                for index, page in enumerate(self.pages_):  # in order: each at its place
                    copy_pages(copy, doc, [index], page)
            self._mend(doc)
        except Exception as error:
            raise CommandError(f"cannot put the pages back: {error}") from error
        return list(range(self.pages_[0], doc.page_count))

    def _mend(self, doc, whole: bool = True) -> None:
        """What putting the pages back loses: links, outline entries, field
        names and this program's own keys. Not ``whole``: only what is on the
        pages themselves (they were never away, see ``put_back_pages``)."""
        import pymupdf

        for page in self.pages_:  # their own links come again below, all of them
            shown = doc[page]
            for link in shown.get_links():
                shown.delete_link(link)
            _unpack_keys(doc, page)
        if whole:
            wanted = self.links
            # On the other pages, those links are still there but lead nowhere.
            for number in {item[0] for item in wanted} - set(self.pages_):
                if 0 <= number < doc.page_count:
                    places = [link["from"] for where, link in wanted if where == number]
                    _delete_links(doc[number], places)
        else:  # the page is the same object: what leads to it still does
            wanted = [item for item in self.links if item[0] in self.pages_]
        for number, link in wanted:
            if 0 <= number < doc.page_count:
                page = doc[number]
                back = _link_back(link)
                # Read as seen on the page, but written as if it were not turned.
                back["from"] = (back["from"] * page.derotation_matrix).normalize()
                page.insert_link(back)
        if whole and self.outline:
            doc.set_toc([_entry_back(entry) for entry in self.outline])
            _put_outline_keys(doc, self.outline_keys)
        # The engine renames the fields it copies («nombre [46]»): they get
        # their own names back.
        names = {name.split(".")[0] for page in self.fields for name in page if name}
        for root in _field_roots(doc, self.pages_):
            kind, value = doc.xref_get_key(root, "T")
            if kind != "string":
                continue
            plain, _, number = value.rpartition(" [")
            if plain in names and number.endswith("]") and number[:-1].isdigit():
                doc.xref_set_key(root, "T", pymupdf.get_pdf_str(plain))

    def to_dict(self) -> dict:
        kept = self.kept if len(self.kept) <= MAX_JOURNAL_COPY else b""
        return {
            "what": "delete_pages",
            "pages": list(self.pages_),
            "kept": base64.b64encode(kept).decode("ascii"),
            "sizes": [list(size) for size in self.sizes],
            "links": [[number, link] for number, link in self.links],
            "outline": list(self.outline),
            "fields": [list(names) for names in self.fields],
            "outline_keys": [dict(keys) for keys in self.outline_keys],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DeletePages":
        return cls(
            _clean_pages(data["pages"]),
            base64.b64decode(data.get("kept") or ""),
            tuple((float(w), float(h)) for w, h in data.get("sizes") or ()),
            tuple((int(number), dict(link)) for number, link in data.get("links") or ()),
            tuple(data.get("outline") or ()),
            tuple(tuple(str(name) for name in names) for names in data.get("fields") or ()),
            tuple(dict(keys) for keys in data.get("outline_keys") or ()),
        )


def copy_of_pages(doc, pages) -> DeletePages:
    """A copy of ``pages`` as they are, with what points to them (links,
    outline entries) and the names of their fields: the order that takes them
    away, ready to put them back. Also used to undo covering data."""
    import pymupdf

    pages = _clean_pages(pages, doc.page_count)
    taken = set(pages)
    try:
        copy = pymupdf.open()
        for page in pages:
            with _keys_packed(doc, page):
                copy_pages(doc, copy, [page])
        page_numbers.carry(doc, copy, pages)
        # Not garbage=3: it makes one of two streams that say the same, and
        # the marks of a page are told from its content by their numbers.
        kept = copy.tobytes(garbage=2, deflate=True)
        copy.close()
        links = []
        for number in range(doc.page_count):
            for link in doc[number].get_links():
                if number in taken or link.get("page") in taken:
                    links.append((number, _plain(link)))
        outline = doc.get_toc(simple=False)
        points_there = any(entry[2] - 1 in taken for entry in outline)
        fields = tuple(
            tuple(widget.field_name or "" for widget in doc[page].widgets() or ()) for page in pages
        )
    except Exception as error:
        raise CommandError(f"cannot keep a copy of the pages: {error}") from error
    return DeletePages(
        pages_=pages,
        kept=kept,
        sizes=tuple((doc[page].rect.width, doc[page].rect.height) for page in pages),
        links=tuple(links),
        outline=tuple(map(_plain, outline)) if points_there else (),
        fields=fields,
        outline_keys=_outline_keys(doc) if points_there else (),
    )


# ---- what the engine leaves behind when it copies a page ---------------------

# It copies the content, the resources, the boxes and the annotations of a
# page, but not the other keys. They travel inside the resources, which are
# copied whole, so that what they point to is still the same as in the content.
_PACKED = "LectorPDFKeys"


def _own_keys() -> tuple[str, ...]:
    from app.core import margins, page_marks, scan_read, sheets, split_pages, text_layer

    return (
        margins.MARGINS_KEY,
        margins.ROOM_KEY,
        sheets.SHEET_KEY,
        page_marks.MARKS_KEY,
        page_marks.BEFORE_KEY,
        page_marks.ID_KEY,
        text_layer.LAYER_KEY,
        text_layer.BEFORE_KEY,
        text_layer.ID_KEY,
        scan_read.RECORD_KEY,
        split_pages.HALF_KEY,
        "VP",  # the scale of a plan
        "Group",  # how the page mixes its transparent parts
    )


def _written_key(doc, xref: int, key: str) -> str:
    """A key as the PDF writes it ("null" if it is not there)."""
    import pymupdf

    kind, value = doc.xref_get_key(xref, key)
    return pymupdf.get_pdf_str(value) if kind == "string" else value


@contextlib.contextmanager
def _keys_packed(doc, number: int):
    """While it lasts, the page has its own keys inside its resources too."""
    xref = doc.page_xref(number)
    keys = [(key, _written_key(doc, xref, key)) for key in _own_keys()]
    with _in_resources(doc, number, _PACKED, [item for item in keys if item[1] != "null"]):
        yield


@contextlib.contextmanager
def _in_resources(doc, number: int, name: str, keys: list[tuple[str, str]]):
    """While it lasts, ``keys`` travel with the page as ``name`` in its resources."""
    from app.core.text_layer import _inherited_resources

    if not keys:
        yield
        return
    xref = doc.page_xref(number)
    kind, before = doc.xref_get_key(xref, "Resources")
    if kind == "xref":
        resources = doc.xref_object(int(before.split()[0]), compressed=True)
    elif kind == "dict":
        resources = before
    else:
        resources, before = _inherited_resources(doc, xref), "null"
    packed = "".join(f"/{key} {value} " for key, value in keys)
    end = resources.rindex(">>")
    doc.xref_set_key(xref, "Resources", f"{resources[:end]} /{name} <<{packed}>> >>")
    try:
        yield
    finally:
        doc.xref_set_key(xref, "Resources", before)


def _unpack_keys(doc, number: int) -> None:
    """Give a page put back the keys it carries inside its resources."""
    xref = doc.page_xref(number)
    for key, written in _taken_out(doc, number, _PACKED, _own_keys()).items():
        doc.xref_set_key(xref, key, written)


def _taken_out(doc, number: int, name: str, keys) -> dict[str, str]:
    """What the page carries as ``name`` in its resources, which is taken out."""
    xref = doc.page_xref(number)
    kind, value = doc.xref_get_key(xref, "Resources")
    holder, path = (int(value.split()[0]), name) if kind == "xref" else (xref, f"Resources/{name}")
    kind, value = doc.xref_get_key(holder, path)
    if kind == "null":
        return {}
    if kind == "xref":
        inside, start = int(value.split()[0]), ""
    else:
        inside, start = holder, path + "/"
    found = {key: _written_key(doc, inside, start + key) for key in keys}
    doc.xref_set_key(holder, path, "null")
    return {key: written for key, written in found.items() if written != "null"}


# Nor does it copy the replies to a note or the pop-up windows, and it even
# unties the ones of the document it copies from. They travel the same way.
_ANSWERS = "LectorPDFAnswers"


@contextlib.contextmanager
def _answers_packed(doc, number: int):
    """While it lasts, the page has its replies and pop-ups inside its
    resources too; afterwards, its annotations are tied together as before."""
    from app.core.foreign import _annotations, _subtype

    listed = [xref for xref, _ in _annotations(doc, number)[0]]
    listed = [xref for xref in listed if _subtype(doc, xref) not in ("Link", "Widget", "")]
    popups = []  # each note, and its pop-up after it
    ties = []
    left = False  # whether the engine would leave something behind
    for xref in listed:
        for key in ("P", "Popup"):  # through the page the whole document would come
            kind, value = doc.xref_get_key(xref, key)
            if kind == "null":
                continue
            ties.append((xref, key, value))
            if key == "Popup" and kind == "xref" and int(value.split()[0]) in listed:
                popups += [xref, int(value.split()[0])]
        for key in ("IRT", "Parent"):
            kind, value = doc.xref_get_key(xref, key)
            if kind == "xref" and int(value.split()[0]) in listed:
                left = True
    keys = [
        (key, "[" + " ".join(f"{xref} 0 R" for xref in xrefs) + "]")
        for key, xrefs in (("All", listed), ("Popups", popups))
        if xrefs and (left or popups)
    ]
    try:
        for xref, key, _value in ties:
            doc.xref_set_key(xref, key, "null")
        with _in_resources(doc, number, _ANSWERS, keys):
            yield
    finally:
        for xref, key, value in ties:
            doc.xref_set_key(xref, key, value)


def _unpack_answers(doc, number: int) -> None:
    from app.core.foreign import _REFERENCE, _annotations, _write

    found = _taken_out(doc, number, _ANSWERS, ("All", "Popups"))
    if not found:
        return
    everything, popups = (
        [int(xref) for xref, _ in _REFERENCE.findall(found.get(key, ""))]
        for key in ("All", "Popups")
    )
    listed, holder = _annotations(doc, number)
    rest = [entry for entry in listed if entry[0] not in everything]  # links and fields
    _write(doc, number, [(xref, 0) for xref in everything] + rest, holder)
    for xref in everything:
        doc.xref_set_key(xref, "P", f"{doc.page_xref(number)} 0 R")
    for note, popup in zip(popups[::2], popups[1::2], strict=True):
        doc.xref_set_key(note, "Popup", f"{popup} 0 R")


def _runs(pages: list[int]) -> list[tuple[int, int]]:
    """The pages in stretches of one after the other: (first, last)."""
    found: list[tuple[int, int]] = []
    for page in pages:
        if found and page == found[-1][1] + 1:
            found[-1] = (found[-1][0], page)
        else:
            found.append((page, page))
    return found


def copy_pages(source, target, pages=None, at: int = -1) -> None:
    """Copy pages of ``source`` (from 0, in the order given; None: all) into
    ``target`` at place ``at`` (-1: the end), with everything written on them,
    also the replies to the notes and their pop-ups, and the links from some
    of them to the others."""
    pages = list(range(source.page_count)) if pages is None else list(pages)
    if not pages:
        return
    from app.core import carried_links
    from app.core.measures import viewports_written

    first = target.page_count if at < 0 else at
    scales = [viewports_written(source, source[page]) for page in pages]  # of a plan
    links_here = all(carried_links.can_carry(source, page) for page in pages)
    with contextlib.ExitStack() as stack:
        for page in dict.fromkeys(pages):
            stack.enter_context(_answers_packed(source, page))
        place = first
        for start, end in _runs(pages):
            target.insert_pdf(
                source, from_page=start, to_page=end, start_at=place, links=not links_here
            )
            place += end - start + 1
    for place in range(first, first + len(pages)):
        _unpack_answers(target, place)
        if scales[place - first] != "null":
            target.xref_set_key(target.page_xref(place), "VP", scales[place - first])
    pairs = [(page, first + index) for index, page in enumerate(pages)]
    if links_here:
        carried_links.carry(source, target, pairs)
    layers.carry(source, target, pairs)


def _outline_keys(doc) -> tuple[dict, ...]:
    from app.core.bookmarks import GROUP_KEY, NAME_KEY

    found = []
    for xref in doc.get_outline_xrefs():
        keys = {key: _written_key(doc, xref, key) for key in (GROUP_KEY, NAME_KEY)}
        found.append({key: value for key, value in keys.items() if value != "null"})
    return tuple(found) if any(found) else ()


def _put_outline_keys(doc, kept: tuple[dict, ...]) -> None:
    xrefs = doc.get_outline_xrefs() if kept else []
    if len(xrefs) != len(kept):
        return
    for xref, keys in zip(xrefs, kept, strict=True):
        for key, value in keys.items():
            doc.xref_set_key(xref, key, value)


# What makes a page what it is; its other keys (who its parent is, its place
# in the structure of the document…) stay as they are.
_PAGE_KEYS = (
    "Contents", "Resources", "MediaBox", "CropBox", "BleedBox", "TrimBox", "ArtBox",
    "Rotate", "UserUnit", "Annots",
)  # fmt: skip


def _become(doc, number: int, copy: int) -> None:
    """Make page ``number`` what the page ``copy`` is, and take that one away.

    The page is still the same object of the PDF, so the links and the
    outline entries that lead to it go on leading to it."""
    xref, other = doc.page_xref(number), doc.page_xref(copy)
    annotations = [item[0] for item in doc[copy].annot_xrefs()]
    for key in _PAGE_KEYS:
        doc.xref_set_key(xref, key, _written_key(doc, other, key))
    for key in _own_keys():
        if key != "Group":
            doc.xref_set_key(xref, key, "null")  # the ones it had come packed
    for annotation in annotations:
        if doc.xref_get_key(annotation, "P")[0] != "null":
            doc.xref_set_key(annotation, "P", f"{xref} 0 R")
    doc.xref_set_key(other, "Annots", "null")  # they are the other page's now
    doc.delete_page(copy)


def put_back_pages(doc, copy: "DeletePages | None") -> list[int]:
    """Put the pages kept by ``copy_of_pages`` in place of the pages there
    now (to undo covering data or changing the text). Returns those pages."""
    import pymupdf

    if copy is None or not copy.kept:
        raise CommandError("no copy of the pages was kept")
    try:
        kept = pymupdf.open("pdf", copy.kept)
    except Exception as error:
        raise CommandError(f"the copy of the pages cannot be read: {error}") from error
    if kept.page_count != len(copy.pages_):
        raise CommandError("the copy does not have those pages")
    try:
        with kept, page_numbers.going_with_pages(doc):
            roots: set[int] = set()
            # Each copy goes after its page, which then becomes what it was.
            for index in reversed(range(len(copy.pages_))):
                page = copy.pages_[index]
                copy_pages(kept, doc, [index], page + 1)
                roots |= _field_roots(doc, [page])
                _become(doc, page, page + 1)
            _drop_fields(doc, roots - _field_roots(doc, range(doc.page_count)))
        copy._mend(doc, whole=False)
    except Exception as error:
        raise CommandError(f"cannot put the pages back: {error}") from error
    return list(copy.pages_)


def delete_pages(pages) -> DeletePages:
    return DeletePages(_clean_pages(pages))


# ---- putting pages in -----------------------------------------------------

A4 = (595.0, 842.0)
IMAGE_TYPES = ("png", "jpg", "jpeg", "tif", "tiff", "bmp", "gif", "webp")


class SourceNeedsPassword(CommandError):
    """A PDF to take pages from asks for a password."""

    def __init__(self, path) -> None:
        super().__init__(f"{path} asks for a password")
        self.path = path


@dataclass(frozen=True)
class InsertPages:
    """Pages of other documents (``kept``, a PDF with them) put at place
    ``at``: the first of them becomes that page."""

    at: int
    kept: bytes
    sizes: tuple[Size, ...]  # of the pages put, as shown

    def pages(self) -> list[int]:
        return list(range(self.at, self.at + len(self.sizes)))

    def layout(self, sizes: list[Size], undone: bool) -> tuple[Mapping, list[Size]]:
        count = len(self.sizes)
        if undone:
            mapping: Mapping = [
                page if page < self.at else (None if page < self.at + count else page - count)
                for page in range(len(sizes))
            ]
            return mapping, sizes[: self.at] + sizes[self.at + count :]
        mapping = [page if page < self.at else page + count for page in range(len(sizes))]
        return mapping, sizes[: self.at] + list(self.sizes) + sizes[self.at :]

    def apply(self, doc) -> list[int]:
        import pymupdf

        if not 0 <= self.at <= doc.page_count:
            raise CommandError(f"no place {self.at} for pages")
        try:
            with pymupdf.open("pdf", self.kept) as source:
                if source.page_count != len(self.sizes):
                    raise CommandError("the pages to put are not all there")
                numbers = page_numbers.read(source)
                with page_numbers.going_with_pages(doc, numbers):
                    copy_pages(source, doc, at=self.at)
        except CommandError:
            raise
        except Exception as error:
            raise CommandError(f"cannot put the pages: {error}") from error
        return list(range(self.at, doc.page_count))

    def undo(self, doc) -> list[int]:
        import pymupdf

        last = self.at + len(self.sizes) - 1
        if last >= doc.page_count or len(self.sizes) >= doc.page_count:
            raise CommandError("the pages put are not there")
        with page_numbers.going_with_pages(doc):
            doc.delete_pages(from_page=self.at, to_page=last)
        with contextlib.suppress(Exception), pymupdf.open("pdf", self.kept) as source:
            layers.drop_unused(doc, source)
        return list(range(self.at, doc.page_count))

    def to_dict(self) -> dict:
        return {
            "what": "insert_pages",
            "at": self.at,
            "kept": base64.b64encode(self.kept).decode("ascii"),
            "sizes": [list(size) for size in self.sizes],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "InsertPages":
        return cls(
            int(data["at"]),
            base64.b64decode(data["kept"]),
            tuple((float(w), float(h)) for w, h in data["sizes"]),
        )


def is_image(path) -> bool:
    from pathlib import Path

    return Path(path).suffix.lower().lstrip(".") in IMAGE_TYPES


def _image_page(result, path) -> None:
    """A page the size of an A4 sheet (turned if the picture is wider than
    tall) with the picture filling it, as a scanner would.

    The picture is put as it is seen: a phone keeps an upright photo lying
    on its side, with a note saying how to turn it (EXIF), and only opening
    it as a document follows that note."""
    import pymupdf

    with pymupdf.open(path) as picture:
        rect = picture[0].rect
        seen = pymupdf.open("pdf", picture.convert_to_pdf())
    with seen:
        width, height = A4 if rect.height >= rect.width else (A4[1], A4[0])
        page = result.new_page(width=width, height=height)
        page.show_pdf_page(page.rect, seen, 0, keep_proportion=True)


def insert_pages(at: int, sources) -> InsertPages:
    """The order that puts at ``at`` the pages of ``sources``: each one is a
    path (a PDF, all its pages; or a picture, one page) or a (path, password)
    pair, or (path, password, pages) to take only those pages (from 0)."""
    import pymupdf

    result = pymupdf.open()
    numbers: list[tuple[int, list | None]] = []  # those of the pages of each source
    try:
        for source in sources:
            parts = list(source) if isinstance(source, tuple) else [source]
            path, password, chosen = (parts + [None, None])[:3]
            if is_image(path):
                try:
                    _image_page(result, path)
                except Exception as error:
                    raise CommandError(f"{path} cannot be read: {error}") from error
                numbers.append((1, None))
                continue
            try:
                doc = pymupdf.open(path, filetype="pdf")
            except Exception as error:
                raise CommandError(f"{path} cannot be read: {error}") from error
            with doc:
                if doc.needs_pass and not (password and doc.authenticate(password)):
                    raise SourceNeedsPassword(path)
                pages = range(doc.page_count) if chosen is None else chosen
                pages = [page for page in pages if 0 <= page < doc.page_count]
                copy_pages(doc, result, pages)
                numbers.append((len(pages), page_numbers.of_pages(doc, pages)))
        if result.page_count == 0:
            raise CommandError("no pages to put")
        if any(labels for _count, labels in numbers):
            own = [labels or [page_numbers.NONE] * count for count, labels in numbers]
            page_numbers.write(result, [label for labels in own for label in labels])
        sizes = tuple((page.rect.width, page.rect.height) for page in result)
        kept = result.tobytes(garbage=3, deflate=True)
    finally:
        result.close()
    return InsertPages(int(at), kept, sizes)


# ---- copying pages (task E2) ------------------------------------------------


def kept_pages(doc, pages) -> tuple[bytes, tuple[Size, ...]]:
    """A PDF with a copy of those pages of ``doc`` (with their notes and
    marks), and their sizes as shown: what «Copiar páginas» keeps and what
    «Duplicar» puts."""
    import pymupdf

    result = pymupdf.open()
    try:
        pages = [page for page in pages if 0 <= page < doc.page_count]
        copy_pages(doc, result, pages)
        if result.page_count == 0:
            raise CommandError("no pages to copy")
        page_numbers.carry(doc, result, pages)
        sizes = tuple((page.rect.width, page.rect.height) for page in result)
        return result.tobytes(garbage=3, deflate=True), sizes
    finally:
        result.close()


@dataclass(frozen=True)
class DuplicatePages:
    """A copy of some pages put right after the last of them. The helper
    makes the copy from the document as it is (``prepared``), and the order
    becomes an ``InsertPages``: Deshacer takes the copy away."""

    wanted: tuple[int, ...]

    @property
    def at(self) -> int:
        return max(self.wanted) + 1

    def pages(self) -> list[int]:
        return list(range(self.at, self.at + len(self.wanted)))

    def layout(self, sizes: list[Size], undone: bool) -> tuple[Mapping, list[Size]]:
        copied = tuple(sizes[page] for page in self.wanted if 0 <= page < len(sizes))
        return InsertPages(self.at, b"", copied).layout(sizes, undone)

    def prepared(self, doc) -> InsertPages:
        kept, sizes = kept_pages(doc, self.wanted)
        return InsertPages(self.at, kept, sizes)

    def apply(self, doc) -> list[int]:
        return self.prepared(doc).apply(doc)

    def undo(self, doc) -> list[int]:
        raise CommandError("a copy not made yet cannot be taken away")

    def to_dict(self) -> dict:
        raise CommandError("only the copy made is written down")


def duplicate_pages(pages) -> DuplicatePages:
    return DuplicatePages(_clean_pages(pages))


def _field_roots(doc, pages) -> set[int]:
    """The form fields (the top of each, by number) with a box on those pages."""
    import pymupdf

    roots = set()
    for number in pages:
        page = doc[number]
        for xref in page.annot_xrefs():
            if xref[1] != pymupdf.PDF_ANNOT_WIDGET:
                continue
            root, seen = xref[0], set()
            while root not in seen:
                seen.add(root)
                kind, parent = doc.xref_get_key(root, "Parent")
                if kind != "xref":
                    break
                root = int(parent.split()[0])
            roots.add(root)
    return roots


def _drop_fields(doc, roots: set[int]) -> None:
    if not roots:
        return
    kind, value = doc.xref_get_key(doc.pdf_catalog(), "AcroForm/Fields")
    if kind != "array":
        return
    parts = value.strip("[] ").split()
    refs = [" ".join(parts[i : i + 3]) for i in range(0, len(parts) - 2, 3)]
    if len(refs) * 3 != len(parts):
        return  # not a plain list of references: left as it is
    left = [ref for ref in refs if int(ref.split()[0]) not in roots]
    doc.xref_set_key(doc.pdf_catalog(), "AcroForm/Fields", f"[{' '.join(left)}]")


def _plain(value):
    """A value of PyMuPDF (points, rectangles, dictionaries) as plain lists and
    dictionaries, to be written in the journal."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items() if key not in ("xref", "id")}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    if hasattr(value, "x") and hasattr(value, "y") and not hasattr(value, "x1"):
        return [float(value.x), float(value.y)]
    if hasattr(value, "x0") and hasattr(value, "y1"):
        return [float(value.x0), float(value.y0), float(value.x1), float(value.y1)]
    return value


def _delete_links(page, places: list) -> None:
    """Take away the links of a page that are in some of these places."""
    for link in page.get_links():
        if any(
            all(abs(a - b) < 0.01 for a, b in zip(link["from"], place, strict=True))
            for place in places
        ):
            page.delete_link(link)


def _link_back(link: dict) -> dict:
    import pymupdf

    link = dict(link)
    link["from"] = pymupdf.Rect(link["from"])
    if isinstance(link.get("to"), list):
        link["to"] = pymupdf.Point(link["to"])
    return link


def _entry_back(entry: list) -> list:
    import pymupdf

    entry = list(entry)
    if len(entry) > 3 and isinstance(entry[3], dict):
        details = dict(entry[3])
        if isinstance(details.get("to"), list):
            details["to"] = pymupdf.Point(details["to"])
        entry[3] = details
    return entry


register_reader("rotate_pages", RotatePages.from_dict)
register_reader("move_pages", MovePages.from_dict)
register_reader("reorder_pages", ReorderPages.from_dict)
register_reader("delete_pages", DeletePages.from_dict)
register_reader("insert_pages", InsertPages.from_dict)


# ---- replacing pages (task E1) ----------------------------------------------


@dataclass(frozen=True)
class ReplacePages:
    """Pages of the document swapped for those of another one (Acrobat's
    «Sustituir páginas»): the old ones go and the new ones take their place.
    Deshacer puts the old ones back. The whole document cannot be replaced
    (a document is never left without pages, even for a moment)."""

    remove: DeletePages
    put: InsertPages

    def pages(self) -> list[int]:
        return sorted(set(self.remove.pages()) | set(self.put.pages()))

    def layout(self, sizes: list[Size], undone: bool) -> tuple[Mapping, list[Size]]:
        first, second = (self.put, self.remove) if undone else (self.remove, self.put)
        mapping1, sizes1 = first.layout(sizes, undone)
        mapping2, sizes2 = second.layout(sizes1, undone)
        mapping = [
            None if place is None or place >= len(mapping2) else mapping2[place]
            for place in mapping1
        ]
        return mapping, sizes2

    def prepared(self, doc) -> "ReplacePages":
        return ReplacePages(self.remove.prepared(doc), self.put)

    def apply(self, doc) -> list[int]:
        before = page_numbers.of_pages(doc, self.remove.pages())
        self.remove.apply(doc)
        try:
            self.put.apply(doc)
            # Page 7 changed for a new one that says nothing is still page 7.
            now = page_numbers.read(doc) if before else None
            if now:
                for page, label in zip(self.put.pages(), before, strict=False):
                    if now[page] == page_numbers.NONE:
                        now[page] = label
                page_numbers.write(doc, now)
        except CommandError:
            self.remove.undo(doc)  # all or nothing
            raise
        return list(range(min(self.pages()), doc.page_count))

    def undo(self, doc) -> list[int]:
        self.put.undo(doc)
        self.remove.undo(doc)
        return list(range(min(self.pages()), doc.page_count))

    def to_dict(self) -> dict:
        return {
            "what": "replace_pages",
            "remove": self.remove.to_dict(),
            "put": self.put.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ReplacePages":
        return cls(DeletePages.from_dict(data["remove"]), InsertPages.from_dict(data["put"]))


def replace_pages(first: int, last: int, sources) -> ReplacePages:
    """Pages ``first`` to ``last`` (from 0) swapped for the pages of
    ``sources`` (as ``insert_pages`` takes them)."""
    if last < first:
        first, last = last, first
    return ReplacePages(delete_pages(range(first, last + 1)), insert_pages(first, sources))


register_reader("replace_pages", ReplacePages.from_dict)
