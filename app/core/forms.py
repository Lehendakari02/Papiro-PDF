"""PDF forms: the fields of a page and filling them in.

A form PDF has fields (AcroForm): boxes to write in, check boxes, round
options (radio buttons), drop-down lists and lists. Filling one is a change
like any other (``FillField``): it can be undone, it goes to the recovery
journal, and it is saved as a standard form, so every reader shows the
value. The engine draws again how the field looks with the new value.

A list may keep a code for each choice and show a name ("28" is shown as
"Madrid"): here a choice is always its name, and the code is what is written
in the PDF, as the standard asks. A list where several can be taken has them
all in its value, one a line (``choices_in``).

Signature fields and push buttons are not filled here, nor hidden fields.

Totals and other standard calculations of the form are worked out again after
each change, and amounts and dates are shown with the field's format, without
running the scripts of the PDF (see ``app.core.form_calc``).
"""

from __future__ import annotations

import contextlib
import re
import unicodedata
from dataclasses import dataclass

from app.core import form_calc, form_detect, save_checks
from app.core.commands import CommandError, register_reader
from app.core.notes import MONO, SANS, SERIF

TEXT = "text"
CHECK = "check"
RADIO = "radio"
COMBO = "combo"
LIST = "list"
KINDS = (TEXT, CHECK, RADIO, COMBO, LIST)

Rect = tuple[float, float, float, float]

# Field flags (PDF 1.7, 12.7.3 and 12.7.4).
READ_ONLY = 1 << 0
MULTILINE = 1 << 12
PASSWORD = 1 << 13
EDIT = 1 << 18  # a drop-down list where one can also write
MULTI_SELECT = 1 << 21
COMB = 1 << 24
_WIDGET = 21  # the kind of annotation fields are (pymupdf.PDF_ANNOT_WIDGET)
# Annotation flags (PDF 1.7, 12.5.3): not shown on the screen.
_HIDDEN = (1 << 1) | (1 << 5)


@dataclass(frozen=True)
class FormField:
    """One place of a page where a form field is shown, as this program reads it."""

    page: int
    xref: int  # of this widget (a field shown twice has two)
    name: str  # the whole name of the field ("datos.nombre")
    kind: str  # one of KINDS
    rect: Rect  # on the page as shown
    value: str  # text or choice; for a check box or an option, its "on" name or ""
    on: str = ""  # check box and option: the name of its "on" state
    choices: tuple[str, ...] = ()
    label: str = ""  # the description the form gives; if none, what is printed beside it
    read_only: bool = False
    multiline: bool = False
    max_length: int = 0  # 0: no limit
    editable: bool = False  # a drop-down list where one can also write
    font_size: float = 0.0  # 0: it fits the box
    password: bool = False  # what is written is not shown
    several: bool = False  # a list where more than one choice can be taken
    calculated: bool = False  # the form works it out from other fields (a total)
    format: form_calc.Format | None = None  # an amount, a percentage or a date
    # How the engine draws what is written, for the box to look the same meanwhile.
    align: int = 0  # 0 left, 1 centred, 2 right
    comb: bool = False  # a cell for each letter (``max_length`` of them)
    font: str = SANS  # one of notes.FONTS, the closest one
    ink: tuple[float, float, float] = (0.0, 0.0, 0.0)
    border: float = 0.0  # what is written starts at twice this from the edge

    @property
    def taken(self) -> tuple[str, ...]:
        """The choices taken of a list."""
        return choices_in(self.value) if self.kind == LIST else ()

    @property
    def checked(self) -> bool:
        return self.kind in (CHECK, RADIO) and bool(self.value) and self.value == self.on

    @property
    def title(self) -> str:
        """How the field is called to the user."""
        return self.label or self.name.rsplit(".", 1)[-1].replace("_", " ")


def choices_in(value: str) -> tuple[str, ...]:
    """The choices in the value of a list (one a line)."""
    return tuple(choice for choice in value.split("\n") if choice)


def _kind(widget) -> str | None:
    import pymupdf

    return {
        pymupdf.PDF_WIDGET_TYPE_TEXT: TEXT,
        pymupdf.PDF_WIDGET_TYPE_CHECKBOX: CHECK,
        pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON: RADIO,
        pymupdf.PDF_WIDGET_TYPE_COMBOBOX: COMBO,
        pymupdf.PDF_WIDGET_TYPE_LISTBOX: LIST,
    }.get(widget.field_type)


def _on_state(widget) -> str:
    try:
        state = widget.on_state()
    except Exception:
        return ""
    return raw_name(state) if isinstance(state, str) and state not in ("Off", "") else ""


def raw_name(name: str) -> str:
    """A PDF name as it is written in the file, without its "/": what is not a
    plain letter goes as "#" and its code ("Sí" → "S#C3#AD"). The engine gives
    some names read and others as written; here they are always as written."""
    plain = re.sub(
        r"#([0-9A-Fa-f]{2})",
        lambda code: bytes([int(code[1], 16)]).decode("latin-1"),
        name.encode("utf-8", "surrogateescape").decode("latin-1"),
    )
    return "".join(
        letter if "!" <= letter <= "~" and letter not in "#()<>[]{}/%" else f"#{ord(letter):02X}"
        for letter in plain
    )


def shown_name(raw: str) -> str:
    """A PDF name read ("S#C3#AD" and the old "S#ED" are "Sí")."""
    data = re.sub(
        rb"#([0-9A-Fa-f]{2})",
        lambda code: bytes([int(code[1], 16)]),
        raw.encode("latin-1", "ignore"),
    )
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _ticked(doc, widget, on: str) -> bool:
    """Whether a check box or an option is on."""
    kind, state = doc.xref_get_key(widget.xref, "AS")
    if kind != "name":  # it does not say which look it shows: what the field says
        kind, state = _inherited(doc, widget.xref, "V")
    return bool(on) and kind == "name" and raw_name(state[1:]) == on


def _value(doc, widget, kind: str, on: str) -> str:
    if kind == LIST:
        names = _names(widget)
        return "\n".join(names.get(code, code) for code in _codes(widget))
    if kind in (CHECK, RADIO):
        return on if _ticked(doc, widget, on) else ""
    value = widget.field_value
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    value = "" if value is None else str(value)
    if kind == COMBO:
        return _names(widget).get(value, value)
    return value


def _pairs(widget) -> list[tuple[str, str]]:
    """(code written in the PDF, name shown) of each choice of a list."""
    found = []
    for choice in widget.choice_values or ():
        # PDF 1.7, 12.7.4.4: a choice is a text, or [code, name shown].
        if isinstance(choice, (list, tuple)) and len(choice) >= 2:
            found.append((str(choice[0]), str(choice[1])))
        elif isinstance(choice, (list, tuple)):
            found.append((str(choice[0]), str(choice[0])) if choice else ("", ""))
        else:
            found.append((str(choice), str(choice)))
    return found


def _names(widget) -> dict[str, str]:
    return {code: name for code, name in _pairs(widget)}


def _choices(widget) -> tuple[str, ...]:
    return tuple(name for _code, name in _pairs(widget))


def _codes(widget) -> list[str]:
    """The codes of the choices taken of a list (/V: a text or an array)."""
    from pymupdf import mupdf

    value = mupdf.pdf_dict_get_inheritable(
        mupdf.pdf_annot_obj(widget._annot.this), mupdf.pdf_new_name("V")
    )
    if mupdf.pdf_is_array(value):
        items = [mupdf.pdf_array_get(value, i) for i in range(mupdf.pdf_array_len(value))]
    else:
        items = [value]
    return [text for text in map(mupdf.pdf_to_text_string, items) if text]


def _hidden(doc, xref: int) -> bool:
    kind, flags = doc.xref_get_key(xref, "F")
    try:
        return kind == "int" and bool(int(flags) & _HIDDEN)
    except ValueError:
        return False


def page_fields(doc, number: int) -> list[FormField]:
    """The form fields of a page that can be filled, in the order of the form
    (top to bottom, left to right)."""
    page = doc[number]
    found = []
    worked_out = set(form_calc.calculated_fields(doc))
    words = None  # of the page: read once, and only if some field says nothing
    for widget in page.widgets() or ():
        kind = _kind(widget)
        if kind is None:
            continue
        try:
            if _hidden(doc, widget.xref):
                continue  # not on the screen: nothing to fill there
            flags = int(widget.field_flags or 0)
            on = _on_state(widget) if kind in (CHECK, RADIO) else ""
            rect = (widget.rect * page.rotation_matrix).normalize()
            label = str(widget.field_label or "").strip()
            if not label and kind != RADIO and says_nothing(str(widget.field_name or "")):
                if words is None:
                    words = form_detect.page_words(page)
                label = form_detect.printed_label(words, tuple(rect), kind)
                label = label.replace("_", ".")  # it is read, not a name of the PDF
            found.append(
                FormField(
                    page=number,
                    xref=widget.xref,
                    name=str(widget.field_name or ""),
                    kind=kind,
                    rect=(rect.x0, rect.y0, rect.x1, rect.y1),
                    value=_value(doc, widget, kind, on),
                    on=on,
                    choices=_choices(widget) if kind in (COMBO, LIST) else (),
                    label=label,
                    read_only=bool(flags & READ_ONLY),
                    multiline=kind == TEXT and bool(flags & MULTILINE),
                    max_length=int(widget.text_maxlen or 0) if kind == TEXT else 0,
                    editable=kind == COMBO and bool(flags & EDIT),
                    **_writing(doc, widget),
                    password=kind == TEXT and bool(flags & PASSWORD),
                    several=kind == LIST
                    and (bool(flags & MULTI_SELECT) or len(_codes(widget)) > 1),
                    calculated=kind == TEXT and _calculated(doc, widget.xref, worked_out),
                    format=form_calc.field_format(doc, widget.xref) if kind == TEXT else None,
                    comb=kind == TEXT
                    and bool(flags & COMB)
                    and not flags & (MULTILINE | PASSWORD)
                    and int(widget.text_maxlen or 0) > 0,
                )
            )
        except Exception:
            continue  # a damaged field is left out; the rest are filled
    return _by_rows(found)


# What programs call a field nobody named: "Texto1", "Text Field 3", "undefined_2",
# "Casilla de verificación5", "fill_12", "f1_02[0]", "T7", "23".
_NO_NAME = re.compile(
    r"(cuadro de |campo de |field )?(texto|text|textbox|campo|field|fill|undefined|untitled"
    r"|sin titulo|casilla( de verificacion)?|check ?box|cb|combo( ?box)?|cuadro combinado"
    r"|lista|list( ?box)?|desplegable|dropdown|[a-z])?( ?(field|box|de texto))?( ?\d+)*",
)


def says_nothing(name: str) -> bool:
    """Whether the name of a field is only a number the program gave it."""
    last = re.sub(r"\[\d+\]$", "", name.rsplit(".", 1)[-1])
    last = "".join(
        char
        for char in unicodedata.normalize("NFD", last.lower())
        if not unicodedata.combining(char)
    )
    return _NO_NAME.fullmatch(re.sub(r"[^a-z0-9]+", " ", last).strip()) is not None


def _by_rows(fields: list[FormField]) -> list[FormField]:
    """From top to bottom and, in each row, from left to right. Boxes drawn by
    hand are never at exactly the same height: a row is the ones side by side."""
    rows: list[list[FormField]] = []
    for field in sorted(fields, key=lambda field: (field.rect[1], field.rect[0])):
        first = rows[-1][0].rect if rows else None
        top, bottom = field.rect[1], field.rect[3]
        if (
            first is not None
            and first[1] <= top < first[1] + (first[3] - first[1]) / 2
            and (
                bottom - top <= 2 * (first[3] - first[1])
                and first[3] - first[1] <= 2 * (bottom - top)
            )
        ):
            rows[-1].append(field)
        else:
            rows.append([field])
    return [field for row in rows for field in sorted(row, key=lambda one: one.rect[0])]


_FONT_AND_SIZE = re.compile(r"/(\S+)\s+(-?[\d.]+)\s+Tf")


def _writing(doc, widget) -> dict:
    """How the letters of a field are: size, side, kind of font, colour and border."""
    name, size = str(widget.text_font or ""), float(widget.text_fontsize or 0.0)
    ink = widget.text_color
    if _inherited(doc, widget.xref, "DA")[0] == "null":  # said once for the whole form
        said = _FONT_AND_SIZE.search(_of_the_form(doc, "DA"))
        if said is not None:
            name, size = said[1], float(said[2])
    known = name.lower()
    font = SANS
    if any(word in known for word in ("cour", "mono", "consol")):
        font = MONO
    elif any(word in known for word in ("ti", "roman", "serif", "georgia", "garamond")) and (
        "sans" not in known
    ):
        font = SERIF
    colour = tuple(float(part) for part in ink or ())
    if len(colour) == 1:
        colour *= 3
    side = _side(doc, widget.xref)
    framed = doc.xref_get_key(widget.xref, "MK/BC")[0] == "array"
    return {
        "font_size": size,
        "font": font,
        "ink": colour if len(colour) == 3 else (0.0, 0.0, 0.0),
        "align": int(side) if side in ("1", "2") else 0,
        "border": max(0.0, float(widget.border_width or 0.0)) if framed else 0.0,
    }


def _of_the_form(doc, key: str) -> str:
    """What the form says once for all its fields (/DA, /Q)."""
    kind, value = doc.xref_get_key(doc.pdf_catalog(), f"AcroForm/{key}")
    return "" if kind == "null" else value


def _side(doc, xref: int) -> str:
    """/Q of a field: its own, the one of the fields above it or the form's."""
    kind, value = _inherited(doc, xref, "Q")
    return value if kind != "null" else _of_the_form(doc, "Q")


def _calculated(doc, xref: int, worked_out: set[int]) -> bool:
    """Whether the form works this field out itself (one this program knows how to)."""
    owner = field_object(doc, xref)
    return owner in worked_out and form_calc.field_calculation(doc, owner) is not None


def field_object(doc, xref: int) -> int:
    """The object of the field a widget shows: the first one up with a name."""
    for _step in range(20):
        if doc.xref_get_key(xref, "T")[0] != "null":
            return xref
        kind, parent = doc.xref_get_key(xref, "Parent")
        if kind != "xref":
            return xref
        xref = int(parent.split()[0])
    return xref


def _set(doc, widget, kind: str, value: str) -> None:
    import pymupdf

    if kind == LIST:
        _choose(doc, widget, choices_in(value))
        return
    if kind in (TEXT, COMBO) and doc.xref_get_key(widget.xref, "Q")[0] == "null":
        side = _side(doc, widget.xref)
        if side in ("1", "2"):  # the engine only looks for it in the box itself
            doc.xref_set_key(widget.xref, "Q", side)
    if kind in (TEXT, COMBO) and not value:
        # The engine leaves a value as it was when given an empty one.
        doc.xref_set_key(field_object(doc, widget.xref), "V", "()")
        widget.field_value = ""
        widget.update()
        return
    if kind in (CHECK, RADIO):
        # Only the box whose "on" is the one chosen is on: several boxes with
        # one name ("Sí" and "No") are one answer, like round options.
        # Its looks are in the PDF already: which one it shows is said, and
        # they are left as the form has them.
        on = _on_state(widget)
        doc.xref_set_key(widget.xref, "AS", f"/{on if value and value == on else 'Off'}")
        return
    if kind == TEXT:
        form_calc.write_value(doc, widget, value)  # shown with its format, if any
        return
    code = value
    if kind == COMBO:
        # The name is shown (and drawn); the code of that choice is written.
        code = next((code for code, name in _pairs(widget) if name == value), value)
    widget.field_value = value
    widget.update()
    if code != value:
        doc.xref_set_key(field_object(doc, widget.xref), "V", pymupdf.get_pdf_str(code))


def _choose(doc, widget, names: tuple[str, ...]) -> None:
    """The choices taken of a list, with their places (/I, which Acrobat goes
    by) and its look."""
    import pymupdf

    pairs = _pairs(widget)
    codes, places = [], []
    for name in names:
        place = next((i for i, pair in enumerate(pairs) if pair[1] == name), None)
        codes.append(name if place is None else pairs[place][0])
        if place is not None:
            places.append(place)
    texts = [pymupdf.get_pdf_str(code) for code in codes]
    owner = field_object(doc, widget.xref)
    value = "()" if not texts else texts[0] if len(texts) == 1 else f"[{' '.join(texts)}]"
    doc.xref_set_key(owner, "V", value)
    index = f"[{' '.join(map(str, sorted(places)))}]" if places else "null"
    if places or doc.xref_get_key(owner, "I")[0] != "null":
        doc.xref_set_key(owner, "I", index)
    if owner != widget.xref:  # what the box itself said would win
        for key in ("V", "I"):
            _drop_key(widget, key)
    draw_list(doc, widget)


# The colour Acrobat marks the choices taken of a list with.
_TAKEN = b"0.6 0.757 0.855 rg"
_START = re.compile(rb"(?m)^(-?[\d.]+) (-?[\d.]+) Td$")
_STEP = re.compile(rb"(?m)^0 -([\d.]+) Td$")


def draw_list(doc, widget) -> None:
    """The look of a list: its choices, with the ones taken marked.

    The engine writes the choices, but only when they are in the widget itself
    (not in the field above it), and never marks the ones taken. The mark is
    put here under them, and the list is moved up when the first one taken
    would be out of the box.
    """
    from pymupdf import mupdf

    xref = widget.xref
    owner = field_object(doc, xref)
    borrowed = doc.xref_get_key(xref, "Opt")[0] == "null"
    if borrowed:
        kind, value = _inherited(doc, xref, "Opt")
        if kind == "null":
            return
        doc.xref_set_key(xref, "Opt", value)
    annot = widget._annot.this
    mupdf.pdf_dirty_annot(annot)
    mupdf.pdf_update_annot(annot)
    if borrowed:
        _drop_key(widget, "Opt")
    pairs = _pairs(widget)
    wanted = set(_codes(widget))
    taken = [i for i, (code, _name) in enumerate(pairs) if code in wanted]
    kind, look = doc.xref_get_key(xref, "AP/N")
    if kind != "xref":
        return
    look = int(look.split()[0])
    content = doc.xref_stream(look) or b""
    start, step = _START.search(content), _STEP.search(content)
    top_index = 0
    if taken and start is not None and step is not None and b"BT" in content:
        left, top, line = float(start[1]), float(start[2]), float(step[1])
        box = [float(n) for n in doc.xref_get_key(look, "BBox")[1].strip("[]").split()]
        fit = max(1, int((top - left) // line))  # the border is as wide on every side
        if taken[0] >= fit:
            top_index = min(taken[0], len(pairs) - fit)
        # Moved, a little more: no bottoms of letters of the line before.
        up = top_index * line + (0.22 * line if top_index else 0)
        # From a letter's lowest point to the next line's.
        marks = [
            b"%g %g %g %g re f"
            % (left, top + up - (i + 1) * line - 0.22 * line, box[2] - box[0] - 2 * left, line)
            for i in taken
        ]
        moved = b"%g %g Td" % (left, top + up)
        content = content[: start.start()] + moved + content[start.end() :]
        content = content.replace(b"BT", b"\n".join([b"q", _TAKEN, *marks, b"Q", b"BT"]), 1)
        doc.update_stream(look, content)
    if top_index or doc.xref_get_key(owner, "TI")[0] != "null":
        doc.xref_set_key(owner, "TI", str(top_index))


def _drop_key(widget, key: str) -> None:
    """Take a key off a widget (not a null in its place, which would hide the
    one of the field above it)."""
    from pymupdf import mupdf

    mupdf.pdf_dict_dels(mupdf.pdf_annot_obj(widget._annot.this), key)


def _inherited(doc, xref: int, key: str) -> tuple[str, str]:
    """A key of a widget, or of the fields above it."""
    for _step in range(20):
        kind, value = doc.xref_get_key(xref, key)
        if kind != "null":
            return kind, value
        kind, parent = doc.xref_get_key(xref, "Parent")
        if kind != "xref":
            break
        xref = int(parent.split()[0])
    return "null", "null"


def _set_state(doc, widgets, value: str) -> None:
    """The value of a group of boxes written as the standard wants it: the
    name of the "on" chosen (/Off for none), the same as the box shows."""
    known = any(_on_state(widget) == value for widget in widgets)
    for widget in widgets[:1]:
        owner = field_object(doc, widget.xref)
        doc.xref_set_key(owner, "V", f"/{value if value and known else 'Off'}")


def put_values(doc, values: dict[str, tuple[str, str]]) -> list[int]:
    """Give fields their values, {name: (kind, value)}, and work out the
    totals that depend on them. The pages where something changed."""
    changed: set[int] = set()
    places: dict[str, list] = {name: [] for name in values}
    pages = []  # kept: a widget is of no use once its page is let go
    for number in range(doc.page_count):
        if doc.xref_get_key(doc.page_xref(number), "Annots")[0] == "null":
            continue
        page = doc[number]
        pages.append(page)
        for widget in page.widgets() or ():
            if widget.field_name in places:
                places[widget.field_name].append(widget)
                changed.add(number)
    for name, (kind, value) in values.items():
        if kind not in KINDS or not name:
            raise CommandError("not a field")
        if not places[name]:
            raise CommandError(f"no field {name}")
        for widget in places[name]:
            _set(doc, widget, kind, value)
        if kind in (CHECK, RADIO):
            _set_state(doc, places[name], value)
    # Totals that depend on them follow (undoing gives the old ones back).
    return sorted(changed | set(form_calc.recalculate(doc)))


@dataclass(frozen=True)
class FillField:
    """The value of a field (every place where it is shown) changes from
    ``before`` to ``after``. For a check box or an option the value is the
    name of the "on" state chosen, or "" for none. Undoing puts ``before`` back."""

    page: int  # where it was filled (the others with the same name change too)
    name: str
    kind: str
    before: str
    after: str

    def pages(self) -> list[int]:
        return [self.page]

    def apply(self, doc) -> list[int]:
        return put_values(doc, {self.name: (self.kind, self.after)})

    def undo(self, doc) -> list[int]:
        return put_values(doc, {self.name: (self.kind, self.before)})

    def to_dict(self) -> dict:
        return {
            "what": "fill_field",
            "page": self.page,
            "name": self.name,
            "kind": self.kind,
            "before": self.before,
            "after": self.after,
        }

    @classmethod
    def from_dict(cls, data: dict) -> FillField:
        return cls(
            int(data["page"]),
            str(data["name"]),
            str(data["kind"]),
            str(data["before"]),
            str(data["after"]),
        )


register_reader("fill_field", FillField.from_dict)


@dataclass(frozen=True)
class FillFields:
    """Several fields filled at once (with «Mis datos», the data of a file or
    emptying the form): one change, undone at once."""

    fills: tuple[FillField, ...]

    def pages(self) -> list[int]:
        return sorted({fill.page for fill in self.fills})

    def apply(self, doc) -> list[int]:
        return put_values(doc, {fill.name: (fill.kind, fill.after) for fill in self.fills})

    def undo(self, doc) -> list[int]:
        fills = reversed(self.fills)
        return put_values(doc, {fill.name: (fill.kind, fill.before) for fill in fills})

    def to_dict(self) -> dict:
        return {"what": "fill_fields", "fills": [fill.to_dict() for fill in self.fills]}

    @classmethod
    def from_dict(cls, data: dict) -> FillFields:
        return cls(tuple(FillField.from_dict(fill) for fill in data["fills"]))


register_reader("fill_fields", FillFields.from_dict)


# ---- places to sign ------------------------------------------------------------


def unsigned_places(doc, page) -> list[int]:
    """The widgets of a page that are signatures nobody has made yet."""
    found = []
    for entry in page.annot_xrefs():
        if entry[1] != _WIDGET or _inherited(doc, entry[0], "FT")[1] != "/Sig":
            continue
        if _inherited(doc, entry[0], "V")[0] == "null":
            found.append(entry[0])
    return found


def sign_places(doc, number: int) -> list[tuple[str, tuple[float, float, float, float]]]:
    """The places of a page ready for a signature that nobody has made yet
    («Firma del trabajador»…): the name of each field and its box as shown."""
    import pymupdf

    page = doc[number]
    empty = set(unsigned_places(doc, page))
    if not empty or (save_checks.allows_no_changes(doc) and save_checks.has_signed_field(doc)):
        return []  # a document closed by a signature admits no more
    found = []
    for widget in page.widgets(types=[pymupdf.PDF_WIDGET_TYPE_SIGNATURE]) or ():
        box = (widget.rect * page.rotation_matrix).normalize()
        shown = widget.xref in empty and not _hidden(doc, widget.xref)
        if shown and widget.field_name and box.width > 2 and box.height > 2:
            found.append((str(widget.field_name), (box.x0, box.y0, box.x1, box.y1)))
    return found


@contextlib.contextmanager
def without_sign_flags(doc, page):
    """While drawing a page: the engine puts an orange «SIGN» flag of its own
    over every signature not made yet, which is not in the PDF. For a moment
    they pass for buttons, that it draws as the document says. Nothing of the
    document changes: each one gets back what it had."""
    from pymupdf import mupdf

    kept = []
    for xref in unsigned_places(doc, page):
        kept.append((xref, doc.xref_get_key(xref, "FT")))
        doc.xref_set_key(xref, "FT", "/Btn")
    try:
        yield
    finally:
        for xref, (kind, value) in kept:
            if kind == "name":
                doc.xref_set_key(xref, "FT", value)
            else:  # it was said by the field above
                own = mupdf.pdf_load_object(mupdf.pdf_document_from_fz_document(doc.this), xref)
                mupdf.pdf_dict_dels(own, "FT")
