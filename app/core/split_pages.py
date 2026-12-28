"""Splitting scans of two pages at a time (task H.8): a book open on the glass
gives one wide page; here it becomes two, in the order of reading.

Each half is the same page of the PDF shown through another /CropBox, so the
picture is stored once and the file hardly grows. What is written on the page
(notes, marks, fields) stays with the half it is on. Both halves carry the
same key, ``HALF_KEY``: covering data on one also covers it in the part of the
other that is not seen (``hidden_twins``), so nothing is left behind.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.core import page_numbers
from app.core.commands import CommandError, new_name, register_reader
from app.core.crop import _media, _normal, _write, shown_box
from app.core.margins import _box, unturned

Box = tuple[float, float, float, float]
HALF_KEY = "LectorPDFHalf"  # on both halves: the name of the split
WIDE = 1.1  # a page this many times wider than tall has two pages on it
CENTRE = (0.4, 0.6)  # where the fold is looked for
FOLD_DPI = 40


def two_on_it(width: float, height: float) -> bool:
    return width > height * WIDE


def fold_of(page) -> float:
    """Where the fold of a wide page is, from 0 (left) to 1. It is the strip
    near the middle that is the same from top to bottom: the dark shadow of the
    fold or, without it, the blank paper between the two texts."""
    import pymupdf

    picture = page.get_pixmap(dpi=FOLD_DPI, colorspace=pymupdf.csGRAY, annots=False)
    width, height, stride = picture.width, picture.height, picture.stride
    samples = bytes(picture.samples)
    first, last = int(width * CENTRE[0]), int(width * CENTRE[1])
    if height < 8 or last - first < 8:
        return 0.5
    changes, tones = [], []
    for column in range(first, last):
        strip = samples[column : height * stride : stride]
        steps = sum(abs(a - b) > 24 for a, b in zip(strip, strip[1:], strict=False))
        changes.append(steps / height)
        tones.append(sorted(strip)[height // 2])
    quiet = min(changes) + 0.01
    even = [index for index, change in enumerate(changes) if change <= quiet]
    paper = sorted(tones[index] for index in even)[len(even) // 2]
    darkest = min(even, key=lambda index: tones[index])
    if paper - tones[darkest] > 12:
        shadow = [index for index in even if tones[index] <= tones[darkest] + 6]
        return (first + sum(shadow) / len(shadow) + 0.5) / width

    # No shadow: blank paper, as near the middle as it can be without touching
    # the letters on either side.
    def room(index: int) -> int:
        reach = 0
        while (
            reach < 4
            and changes[max(0, index - reach - 1)] <= quiet
            and changes[min(len(changes) - 1, index + reach + 1)] <= quiet
        ):
            reach += 1
        return reach

    def best(index: int) -> tuple[int, float]:
        return (-room(index), abs(first + index + 0.5 - width / 2))

    return (first + min(even, key=best) + 0.5) / width


@dataclass(frozen=True)
class Split:
    """How one page is split. ``right``: which of its annotations (counting
    from 0) are on the second half."""

    page: int  # its number before anything is split
    own_before: Box | None  # its own /CropBox (None: it had none)
    halves: tuple[Box, Box]  # what each one shows, as the PDF writes it
    sizes: tuple[tuple[float, float], tuple[float, float]]
    name: str
    right: tuple[int, ...] = ()

    def to_dict(self) -> dict:
        return {
            "page": self.page,
            "own_before": list(self.own_before) if self.own_before else None,
            "halves": [list(box) for box in self.halves],
            "sizes": [list(size) for size in self.sizes],
            "name": self.name,
            "right": list(self.right),
        }

    @classmethod
    def from_dict(cls, data: dict) -> Split:
        def numbers(values) -> tuple:
            return tuple(float(value) for value in values)

        own = data.get("own_before")
        return cls(
            int(data["page"]),
            numbers(own) if own else None,
            tuple(numbers(box) for box in data["halves"]),
            tuple(numbers(size) for size in data["sizes"]),
            str(data["name"]),
            tuple(int(index) for index in data.get("right") or ()),
        )


def _annotations(doc, page_xref: int) -> list[int]:
    kind, value = doc.xref_get_key(page_xref, "Annots")
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    elif kind != "array":
        return []
    return [int(part) for part in value.strip("[] \n").split()[::3] if part.isdigit()]


def _list(doc, page_xref: int, annotations: Sequence[int]) -> None:
    written = "[" + " ".join(f"{xref} 0 R" for xref in annotations) + "]"
    doc.xref_set_key(page_xref, "Annots", written if annotations else "null")
    for xref in annotations:
        doc.xref_set_key(xref, "P", f"{page_xref} 0 R")


def _cut(doc, number: int, fold: float | None) -> Split:
    page = doc[number]
    box = shown_box(doc, page)
    width, height = page.rect.width, page.rect.height
    middle = width * (0.5 if fold is None else fold)
    turn = page.rotation
    halves = []
    for room in ((0.0, 0.0, width - middle, 0.0), (middle, 0.0, 0.0, 0.0)):
        left, top, right, bottom = unturned(turn, room)
        halves.append((box[0] + left, box[1] + bottom, box[2] - right, box[3] - top))
    second = halves[1]
    right_ones = []
    for index, xref in enumerate(_annotations(doc, page.xref)):
        place = _box_of(doc, xref)
        if place is not None:
            x, y = (place[0] + place[2]) / 2, (place[1] + place[3]) / 2
            if second[0] <= x <= second[2] and second[1] <= y <= second[3]:
                right_ones.append(index)
    own = _box(doc, page, "CropBox")
    own_kind = doc.xref_get_key(page.xref, "CropBox")[0]
    return Split(
        number,
        _normal(own) if own is not None and own_kind == "array" else None,
        (halves[0], second),
        ((middle, height), (width - middle, height)),
        new_name(),
        tuple(right_ones),
    )


def _box_of(doc, xref: int) -> Box | None:
    kind, value = doc.xref_get_key(xref, "Rect")
    try:
        return _normal(value.strip("[]").split()) if kind == "array" else None
    except ValueError:
        return None


def _twin(doc, number: int) -> int:
    """Another page like ``number``, put after it, without its annotations.
    The pictures and the letters are shared; what is drawn has streams of its
    own, because this program changes them page by page."""
    from app.core.page_orders import _own_keys, _written_key
    from app.core.text_layer import LAYER_KEY, _contents, _inherited_resources, _references

    source = doc.page_xref(number)
    page = doc[number]
    media, rotation = _media(doc, page), page.rotation
    kind, resources = doc.xref_get_key(source, "Resources")
    if kind == "null":
        resources = _inherited_resources(doc, source)
    with page_numbers.going_with_pages(doc, page_numbers.of_pages(doc, [number])):
        doc.new_page(number + 1)  # both halves of sheet 7 are still sheet 7
    twin = doc.page_xref(number + 1)
    copies = {}
    for stream in _contents(doc, source):
        copies[stream] = doc.get_new_xref()
        doc.update_object(copies[stream], "<<>>")
        doc.update_stream(copies[stream], doc.xref_stream(stream) or b"")
    doc.xref_set_key(twin, "Contents", _references(list(copies.values())))
    doc.xref_set_key(twin, "Resources", resources)
    doc.xref_set_key(twin, "MediaBox", "[" + " ".join(f"{n:.4f}" for n in media) + "]")
    doc.xref_set_key(twin, "Rotate", str(rotation))
    for key in ("UserUnit", *_own_keys()):
        value = _written_key(doc, source, key)
        if key == LAYER_KEY and value != "null":
            ours = [int(part) for part in value.strip("[]").split()[::3] if part.isdigit()]
            value = _references([copies.get(stream, stream) for stream in ours])
        if value != "null":
            doc.xref_set_key(twin, key, value)
    return twin


@dataclass(frozen=True)
class SplitPages:
    """Split ``wanted`` pages in two. ``by_fold``: each one by its fold;
    otherwise, right in the middle."""

    wanted: tuple[int, ...]
    by_fold: bool = True
    splits: tuple[Split, ...] = ()

    text_change = True  # the letters of each half are fewer than before

    def prepared(self, doc) -> SplitPages:
        splits = tuple(
            _cut(doc, number, fold_of(doc[number]) if self.by_fold else None)
            for number in sorted(set(self.wanted))
            if 0 <= number < doc.page_count
        )
        if not splits:
            raise CommandError("no pages to split")
        return replace(self, splits=splits)

    def pages(self) -> list[int]:
        """The halves, once split."""
        return [
            split.page + index + half for index, split in enumerate(self.splits) for half in (0, 1)
        ]

    def layout(self, sizes: list, undone: bool) -> tuple[list, list]:
        by_page = {split.page: split for split in self.splits}
        if not undone:
            mapping, then = [], []
            for page, size in enumerate(sizes):
                mapping.append(len(then))
                split = by_page.get(page)
                then += [size] if split is None else list(split.sizes)
            return mapping, then
        mapping, then, place = [], [], 0
        while place < len(sizes):
            split = by_page.get(len(then))
            mapping.append(len(then))
            if split is None:
                then.append(sizes[place])
                place += 1
                continue
            mapping.append(None)
            first, second = split.sizes
            then.append((first[0] + second[0], first[1]))
            place += 2
        return mapping, then

    def apply(self, doc) -> list[int]:
        ready = self if self.splits else self.prepared(doc)
        if any(split.page >= doc.page_count for split in ready.splits):
            raise CommandError("the pages to split are not there")
        try:
            for split in reversed(ready.splits):  # from the end: the numbers hold
                source = doc.page_xref(split.page)
                twin = _twin(doc, split.page)
                everything = _annotations(doc, source)
                right = [xref for index, xref in enumerate(everything) if index in split.right]
                if right:
                    _list(doc, source, [xref for xref in everything if xref not in right])
                    _list(doc, twin, right)
                for number, box in zip((split.page, split.page + 1), split.halves, strict=True):
                    _write(doc, number, box)
                for xref in (source, twin):
                    doc.xref_set_key(xref, HALF_KEY, f"/{split.name}")
        except Exception as error:
            raise CommandError(f"cannot split the pages: {error}") from error
        return list(range(ready.splits[0].page, doc.page_count))

    def undo(self, doc) -> list[int]:
        if not self.splits or max(self.pages()) >= doc.page_count:
            raise CommandError("the halves are not there")
        try:
            for split in self.splits:  # each one leaves the numbers of the next right
                source, twin = doc.page_xref(split.page), doc.page_xref(split.page + 1)
                left, right = _annotations(doc, source), _annotations(doc, twin)
                if right:
                    everything, places = [], set(split.right)
                    while left or right:
                        from_right = right and (not left or len(everything) in places)
                        everything.append((right if from_right else left).pop(0))
                    _list(doc, twin, [])
                    _list(doc, source, everything)
                with page_numbers.going_with_pages(doc):
                    doc.delete_page(split.page + 1)
                _write(doc, split.page, split.own_before)
                doc.xref_set_key(source, HALF_KEY, "null")
        except Exception as error:
            raise CommandError(f"cannot put the pages together: {error}") from error
        return list(range(self.splits[0].page, doc.page_count))

    def to_dict(self) -> dict:
        return {
            "what": "split_pages",
            "wanted": list(self.wanted),
            "by_fold": self.by_fold,
            "splits": [split.to_dict() for split in self.splits],
        }

    @classmethod
    def from_dict(cls, data: dict) -> SplitPages:
        return cls(
            tuple(int(page) for page in data["wanted"]),
            bool(data.get("by_fold", True)),
            tuple(Split.from_dict(split) for split in data.get("splits") or ()),
        )


register_reader("split_pages", SplitPages.from_dict)


def hidden_twins(doc, areas) -> list[tuple[int, Box]]:
    """The same ``areas`` (page, box as shown) in the hidden part of the other
    half of their pages. Empty if no page was split."""
    import pymupdf

    halves: dict[str, list[int]] = {}
    for number in range(doc.page_count):
        kind, name = doc.xref_get_key(doc.page_xref(number), HALF_KEY)
        if kind == "name":
            halves.setdefault(name, []).append(number)
    if not halves:
        return []
    found = []
    for number, box in areas:
        name = doc.xref_get_key(doc.page_xref(number), HALF_KEY)[1]
        for other in halves.get(name, ()):
            if other == number:
                continue
            here, there = shown_box(doc, doc[number]), shown_box(doc, doc[other])
            rect = (pymupdf.Rect(box) * doc[number].derotation_matrix).normalize()
            rect += (here[0] - there[0], there[3] - here[3]) * 2
            shown = pymupdf.Rect(0, 0, there[2] - there[0], there[3] - there[1])
            if rect not in shown:
                back = (rect * doc[other].rotation_matrix).normalize()
                found.append((other, tuple(float(value) for value in back)))
    return found
