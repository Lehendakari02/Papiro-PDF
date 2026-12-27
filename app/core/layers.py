"""The layers of a PDF: the parts of a plan or a map that can be seen or hidden.

A PDF calls them «optional content» (`/OCProperties`). What is written there is
how the document opens: which layers are seen, their order and names, which go
one instead of another and which are not to be changed. Turning a layer on or
off while reading only changes how the pages are drawn (``show``): the document
is not touched until it is asked for (``SetLayers``, «Que se abra así»).

A layer is known by its name and its place among those with the same name
(``Layer.key``): its number in the file changes when the file is saved.

Copying pages to another document leaves this list behind, and without it
everything is seen, also what was hidden: ``carry`` takes it along.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from app.core.commands import CommandError, register_reader

GROUP = "group"  # only a title over other layers
BOX = "box"  # seen or not
CHOICE = "choice"  # one of several: seeing it hides the others

Key = tuple[str, int]
Shown = tuple[tuple[Key, bool], ...]  # some layers, and whether each one is seen


@dataclass(frozen=True)
class Layer:
    """One line of the list of layers."""

    key: Key
    depth: int
    kind: str
    on: bool
    locked: bool  # the document does not let it be changed
    opens: bool = True  # whether the document opens with it seen

    @property
    def name(self) -> str:
        return self.key[0]


# ---- seeing and hiding, without touching the document ------------------------

_KINDS = {"label": GROUP, "checkbox": BOX, "radiobox": CHOICE}
_ON, _OFF = 0, 2  # what ``set_layer_ui_config`` calls them


def _lines(doc) -> list[tuple[int, Layer]]:
    if not doc.is_pdf:
        return []
    found, seen = [], {}
    for line in doc.layer_ui_configs():
        name = " ".join(str(line["text"] or "").split())
        rank = seen.get(name, 0)
        seen[name] = rank + 1
        kind = _KINDS.get(line["type"], GROUP)
        found.append(
            (
                line["number"],
                Layer((name, rank), line["depth"], kind, bool(line["on"]), bool(line["locked"])),
            )
        )
    # A group inside another array comes two steps down: one is enough.
    depths = sorted({layer.depth for _number, layer in found})
    return [
        (number, Layer(layer.key, depths.index(layer.depth), layer.kind, layer.on, layer.locked))
        for number, layer in found
    ]


def listed(doc) -> tuple[Layer, ...]:
    """The layers as the document lists them, seen or not as they are now.
    Empty if it has none (or none that can be changed)."""
    written = _read(doc) if doc.is_pdf else None
    if written is None:  # (MuPDF goes on listing those of before, when it had)
        return ()
    layers = [layer for _number, layer in _lines(doc)]
    if all(layer.kind == GROUP for layer in layers):
        return ()
    numbers = _numbers(doc, written)
    return tuple(
        replace(layer, opens=written.seen(numbers[layer.key]) if layer.key in numbers else layer.on)
        for layer in layers
    )


def show(doc, wanted: Shown) -> bool:
    """See or hide layers of the open document, only while it is open.
    Returns whether anything changed."""
    changed = False
    # Those to hide first: seeing one of several hides its companions.
    for key, on in sorted(wanted, key=lambda item: item[1]):
        for number, layer in _lines(doc) if _holder(doc) else ():
            if layer.key == key and layer.kind != GROUP and not layer.locked and layer.on != on:
                doc.set_layer_ui_config(number, _ON if on else _OFF)
                changed = True
    return changed


def shown(doc) -> Shown:
    """How every layer is now, to leave another open document the same."""
    return tuple((layer.key, layer.on) for layer in listed(doc) if layer.kind != GROUP)


# ---- what the document says --------------------------------------------------

_TOKEN = re.compile(
    r"\[|\]|\d+\s+\d+\s+R|\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)|<[0-9A-Fa-f\s]*>"
)


def _holder(doc) -> tuple[int, str] | None:
    """Where the list of layers is written: (object, start of the keys)."""
    catalog = doc.pdf_catalog()
    kind, value = doc.xref_get_key(catalog, "OCProperties")
    if kind == "xref":
        return int(value.split()[0]), ""
    return (catalog, "OCProperties/") if kind == "dict" else None


def _default(doc) -> tuple[int, str] | None:
    """Where the way it opens is written."""
    holder = _holder(doc)
    if holder is None:
        return None
    xref, start = holder
    kind, value = doc.xref_get_key(xref, start + "D")
    if kind == "xref":
        return int(value.split()[0]), ""
    return (xref, start + "D/") if kind == "dict" else None


def _array(doc, xref: int, key: str) -> str:
    kind, value = doc.xref_get_key(xref, key)
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
        kind = "array" if value.startswith("[") else ""
    return value if kind == "array" else ""


def _tree(doc, text: str, depth: int = 0) -> list:
    """An array as a list of objects (int), names (str, as written) and lists."""
    stack: list[list] = [[]]
    for token in _TOKEN.findall(text):
        if token == "[":
            stack.append([])
        elif token == "]":
            if len(stack) > 1:
                done = stack.pop()
                stack[-1].append(done)
        elif token.endswith("R"):
            xref = int(token.split()[0])
            inside = ""
            if depth < 8 and 0 < xref < doc.xref_length():
                inside = doc.xref_object(xref, compressed=True)
            if inside.startswith("["):
                stack[-1].extend(_tree(doc, inside, depth + 1))
            else:
                stack[-1].append(xref)
        else:
            stack[-1].append(token)
    while len(stack) > 1:
        done = stack.pop()
        stack[-1].append(done)
    return stack[0]


def _flat(tree: list) -> list[int]:
    found = []
    for item in tree:
        if isinstance(item, list):
            found += _flat(item)
        elif isinstance(item, int):
            found.append(item)
    return found


def _text(tree: list) -> str:
    inside = " ".join(
        _text(item) if isinstance(item, list) else f"{item} 0 R" if isinstance(item, int) else item
        for item in tree
    )
    return f"[{inside}]"


@dataclass
class _Written:
    """The list of layers of a document, as it is written."""

    groups: list[int] = field(default_factory=list)
    base_on: bool = True
    on: set[int] = field(default_factory=set)
    off: set[int] = field(default_factory=set)
    order: list = field(default_factory=list)
    choices: list[list[int]] = field(default_factory=list)
    locked: list[int] = field(default_factory=list)

    def seen(self, xref: int) -> bool:
        if xref in self.off:
            return False
        return self.base_on or xref in self.on


def _read(doc) -> _Written | None:
    holder, default = _holder(doc), _default(doc)
    if holder is None:
        return None
    found = _Written()

    def tree(place, key: str) -> list:
        text = _array(doc, place[0], place[1] + key)
        read = _tree(doc, text) if text else []
        return read[0] if read and isinstance(read[0], list) else []

    found.groups = list(dict.fromkeys(_flat(tree(holder, "OCGs"))))
    if default is not None:
        base = doc.xref_get_key(default[0], default[1] + "BaseState")
        found.base_on = base != ("name", "/OFF")
        found.on, found.off = set(_flat(tree(default, "ON"))), set(_flat(tree(default, "OFF")))
        found.order = tree(default, "Order")
        found.choices = [
            _flat(item) for item in tree(default, "RBGroups") if isinstance(item, list)
        ]
        found.locked = _flat(tree(default, "Locked"))
    if not found.order:
        found.order = list(found.groups)
    return found


def _write(doc, written: _Written) -> None:
    """Write the list again. What it does not know stays as it was."""
    if _holder(doc) is None:
        doc.xref_set_key(doc.pdf_catalog(), "OCProperties", "<</OCGs[]/D<<>>>>")
    if _default(doc) is None:
        xref, start = _holder(doc)
        doc.xref_set_key(xref, start + "D", "<<>>")
    xref, start = _holder(doc)
    doc.xref_set_key(xref, start + "OCGs", _text(written.groups))
    xref, start = _default(doc)
    on = [group for group in written.groups if written.seen(group)]
    off = [group for group in written.groups if not written.seen(group)]
    doc.xref_set_key(xref, start + "BaseState", "/ON" if written.base_on else "/OFF")
    doc.xref_set_key(xref, start + "ON", _text(on))
    doc.xref_set_key(xref, start + "OFF", _text(off))
    doc.xref_set_key(xref, start + "Order", _text(written.order))
    doc.xref_set_key(xref, start + "RBGroups", _text(written.choices))
    if written.locked:
        doc.xref_set_key(xref, start + "Locked", _text(written.locked))
    _seen_again(doc)


def _seen_again(doc) -> None:
    """The pages are drawn from now on as the document says (PyMuPDF reads
    the list only once)."""
    if doc.get_ocgs():
        doc.set_layer(-1)


def _numbers(doc, written: _Written) -> dict[Key, int]:
    """The object of each layer, by its key."""
    known = set(written.groups)
    # As PyMuPDF goes through the order to make its lines: every name and
    # every layer is one line.
    items: list[int | None] = []

    def walk(tree: list) -> None:
        for item in tree:
            if isinstance(item, list):
                walk(item)
            elif isinstance(item, str):
                items.append(None)
            elif item in known:
                items.append(item)

    walk(written.order)
    lines = [layer for _number, layer in _lines(doc)]
    if len(lines) != len(items):
        return {}
    return {
        layer.key: item
        for layer, item in zip(lines, items, strict=True)
        if item is not None and layer.kind != GROUP
    }


@dataclass(frozen=True)
class SetLayers:
    """«Que se abra así»: the layers the document opens with. An order like
    the others: it can be undone."""

    shown: Shown
    before: Shown = ()
    layers_change = True

    def pages(self) -> list[int]:
        return []

    def prepared(self, doc) -> SetLayers:
        """Remember how it opened, to undo it."""
        written = _read(doc)
        if written is None:
            raise CommandError("the document has no layers")
        numbers = _numbers(doc, written)
        before = tuple((key, written.seen(xref)) for key, xref in numbers.items())
        return SetLayers(self.shown, before)

    def apply(self, doc) -> list[int]:
        return self._set(doc, self.shown)

    def undo(self, doc) -> list[int]:
        return self._set(doc, self.before)

    def _set(self, doc, wanted: Shown) -> list[int]:
        written = _read(doc)
        if written is None:
            raise CommandError("the document has no layers")
        numbers = _numbers(doc, written)
        # Those to hide first: seeing one of several hides its companions.
        for key, on in sorted(wanted, key=lambda item: item[1]):
            xref = numbers.get(key)
            if xref is None:
                continue
            if on:
                for choice in written.choices:
                    if xref in choice:
                        written.off.update(choice)
                        written.on.difference_update(choice)
            (written.on if on else written.off).add(xref)
            (written.off if on else written.on).discard(xref)
        _write(doc, written)
        show(doc, wanted)
        return []

    def to_dict(self) -> dict:
        def plain(some: Shown) -> list:
            return [[name, rank, on] for (name, rank), on in some]

        return {"what": "layers", "shown": plain(self.shown), "before": plain(self.before)}

    @classmethod
    def from_dict(cls, data: dict) -> SetLayers:
        def read(some: list) -> Shown:
            return tuple(((str(name), int(rank)), bool(on)) for name, rank, on in some)

        return cls(read(data["shown"]), read(data["before"]))


register_reader("layers", SetLayers.from_dict)


def open_as(doc, wanted: Shown) -> None:
    """Leave a document that is going to be copied or converted as it was
    being seen: to read its pages, and also what the copy will say."""
    if not wanted:
        return
    if shown(doc) == tuple(wanted):
        return
    SetLayers(tuple(wanted)).apply(doc)


# ---- copying pages to another document ----------------------------------------

_REF = re.compile(r"(\d+) 0 R")
# Those lead out of the page, or to things without layers.
_APART = re.compile(r"/(?:Parent|P|Popup|Dest|A|AA|IRT) ?\d+ 0 R")


def _is_group(text: str) -> bool:
    return "/Type/OCG" in text and "/Type/OCGs" not in text


def _matches(source, target, pairs) -> dict[int, dict[int, list[int]]]:
    """Which layers of ``source`` came with those pages, and as what:
    {layer: {its copy: [the objects of the target that name it]}}.

    The two pages are gone through side by side: copying keeps the order."""
    found: dict[int, dict[int, list[int]]] = {}
    seen: set[tuple[int, int]] = set()

    def both(one: str, other: str, owner: int) -> None:
        first, second = (_REF.findall(_APART.sub("", text)) for text in (one, other))
        if len(first) != len(second):
            return
        for old, new in zip(first, second, strict=True):
            step(int(old), int(new), owner)

    def step(old: int, new: int, owner: int) -> None:
        one = source.xref_object(old, compressed=True)
        if _is_group(one):
            owners = found.setdefault(old, {}).setdefault(new, [])
            if owner not in owners:
                owners.append(owner)
            return
        if (old, new) in seen or "/Type/Page" in one or "/Type/Font" in one:
            return
        seen.add((old, new))
        both(one, target.xref_object(new, compressed=True), new)

    for old_page, new_page in pairs:
        one, other = source.page_xref(old_page), target.page_xref(new_page)
        # What a page gets from the one above it is written on its copy.
        kind, value = _inherited(source, one)
        new_kind, new_value = target.xref_get_key(other, "Resources")
        if kind == new_kind == "xref":
            step(int(value.split()[0]), int(new_value.split()[0]), other)
        elif kind == "dict" and new_kind == "dict":
            both(value, new_value, other)
        elif kind in ("xref", "dict") and new_kind in ("xref", "dict"):
            whole = [
                doc.xref_object(int(text.split()[0]), compressed=True) if way == "xref" else text
                for doc, way, text in ((source, kind, value), (target, new_kind, new_value))
            ]
            both(*whole, int(new_value.split()[0]) if new_kind == "xref" else other)
        both(_array(source, one, "Annots"), _array(target, other, "Annots"), other)
    return found


def _inherited(doc, xref: int) -> tuple[str, str]:
    for _step in range(40):
        kind, value = doc.xref_get_key(xref, "Resources")
        if kind != "null":
            return kind, value
        kind, value = doc.xref_get_key(xref, "Parent")
        if kind != "xref":
            break
        xref = int(value.split()[0])
    return "null", "null"


def carry(source, target, pairs) -> None:
    """After copying pages (``pairs``: number in ``source``, number in
    ``target``): the layers of those pages are layers in ``target`` too, seen
    or hidden as they were, with their names and groups.

    A layer ``target`` already has (the same document copied in several goes,
    or a page put back by undoing) is used again instead of repeating it.
    """
    theirs = _read(source)
    if theirs is None or not theirs.groups:
        return
    came = _matches(source, target, pairs)
    if not came:
        return
    ours = _read(target) or _Written()

    def look(doc, written: _Written, xref: int) -> tuple[str, bool]:
        return doc.xref_get_key(xref, "Name")[1], written.seen(xref)

    def ranked(doc, written: _Written) -> dict[int, tuple]:
        """Name, seen or not, and place among those alike."""
        counted: dict[tuple, int] = {}
        found = {}
        for xref in written.groups:
            alike = look(doc, written, xref)
            found[xref] = (*alike, counted.get(alike, 0))
            counted[alike] = counted.get(alike, 0) + 1
        return found

    known = {what: xref for xref, what in ranked(target, ours).items()}
    now: dict[int, int] = {}  # layer of the source: layer of the target
    for old, what in ranked(source, theirs).items():
        if old not in came:
            continue
        copies = came[old]
        kept = known.get(what)
        if kept is None:
            kept = next(iter(copies))
            ours.groups.append(kept)
            seen_first = theirs.seen(old)
            (ours.on if seen_first else ours.off).add(kept)
            if old in theirs.locked:
                ours.locked.append(kept)
        now[old] = kept
        for new, owners in copies.items():
            if new != kept:
                for owner in owners:
                    _name_instead(target, owner, new, kept)
    _join(ours.order, _only(theirs.order, now))
    for choice in theirs.choices:
        kept_choice = [now[old] for old in choice if old in now]
        if len(kept_choice) > 1 and kept_choice not in ours.choices:
            ours.choices.append(kept_choice)
    _write(target, ours)


def drop_unused(doc, source) -> None:
    """After taking away pages that had come from ``source`` (undoing it): the
    layers that came with them and no page has any more go too."""
    ours, theirs = _read(doc), _read(source)
    if ours is None or theirs is None:
        return
    names = {source.xref_get_key(xref, "Name")[1] for xref in theirs.groups}
    maybe = {xref for xref in ours.groups if doc.xref_get_key(xref, "Name")[1] in names}
    if not maybe:
        return
    seen: set[int] = set()
    waiting: list[str] = []
    for number in range(doc.page_count):
        page = doc.page_xref(number)
        waiting += [_inherited(doc, page)[1], _array(doc, page, "Annots")]
    while waiting and maybe:
        for text in _REF.findall(_APART.sub("", waiting.pop())):
            xref = int(text)
            if xref in seen or not 0 < xref < doc.xref_length():
                continue
            seen.add(xref)
            maybe.discard(xref)
            inside = doc.xref_object(xref, compressed=True)
            if "/Type/Page" not in inside and "/Type/Font" not in inside:
                waiting.append(inside)
    if not maybe:
        return
    stay = {xref: xref for xref in ours.groups if xref not in maybe}
    if not stay:
        doc.xref_set_key(doc.pdf_catalog(), "OCProperties", "null")
        return
    ours.groups = list(stay)
    ours.on, ours.off = ours.on & stay.keys(), ours.off & stay.keys()
    ours.order = _only(ours.order, stay)
    ours.choices = [[x for x in choice if x in stay] for choice in ours.choices]
    ours.choices = [choice for choice in ours.choices if len(choice) > 1]
    ours.locked = [xref for xref in ours.locked if xref in stay]
    _write(doc, ours)


def _name_instead(doc, owner: int, old: int, new: int) -> None:
    text = doc.xref_object(owner, compressed=True)
    changed = re.sub(rf"(?<!\d){old} 0 R\b", f"{new} 0 R", text)
    if changed != text:
        doc.update_object(owner, changed)


def _only(tree: list, now: dict[int, int]) -> list:
    """That order with only the layers that came (and the titles over them)."""
    found: list = []
    for item in tree:
        if isinstance(item, list):
            inside = _only(item, now)
            if _flat(inside):
                found.append(inside)
        elif isinstance(item, int):
            if item in now:
                found.append(now[item])
        else:
            found.append(item)
    return found


def _join(order: list, more: list) -> None:
    """Put ``more`` in ``order``: each layer once, each under its title."""
    listed_now = set(_flat(order))
    for index, item in enumerate(more):
        if isinstance(item, int):
            if item not in listed_now:
                order.append(item)
                listed_now.add(item)
        elif isinstance(item, list):
            home = None
            if item and isinstance(item[0], str):
                home = next((x for x in order if isinstance(x, list) and x[:1] == item[:1]), None)
            elif index and not isinstance(more[index - 1], list) and more[index - 1] in order:
                place = order.index(more[index - 1]) + 1
                if place < len(order) and isinstance(order[place], list):
                    home = order[place]
            if home is None:
                home = [item[0]] if item and isinstance(item[0], str) else []
                order.append(home)
            _join(home, item[1:] if item and isinstance(item[0], str) else item)
            listed_now |= set(_flat(home))
        elif item not in order:
            order.append(item)
