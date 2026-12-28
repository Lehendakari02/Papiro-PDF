"""Making a form: putting fields on a PDF, changing them and taking them away.

«Crear formulario» (task R.9) turns any PDF into one that is filled in Adobe
Reader, Edge, a browser or this same program: boxes to write in, check boxes,
round options, drop-down lists, lists, dates and places to sign. Every field
is a standard AcroForm field (PDF 1.7, 12.7), drawn with its own look, so
every reader shows it the same.

Each change is an order (see ``app.core.commands``): it can be undone, it goes
to the recovery journal and it is saved only when the user saves.

- ``AddField`` puts a new field (``FieldSpec`` says what it is like).
- ``MoveField`` moves or resizes one, of this program or of another.
- ``EditField`` changes what it is like (its name, its choices, required…);
  what this program does not handle of a field made elsewhere (its scripts,
  its colours) is left as it was.
- ``RemoveField`` takes one away. As with the annotations of other programs
  (``app.core.foreign``), taking it away only takes it off its page and out
  of the form; Deshacer puts back exactly what was there, also after saving
  (a copy of its objects is kept, ``RemoveField.prepared``).

A field is found again by its widget's number, checked against its name, and
else by its name and where it is: a field made again by Rehacer gets another
number, never another name and place.

Signed signature fields are never touched: they belong to a signature.
"""

from __future__ import annotations

import contextlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field, replace

from app.core.commands import CommandError, register_reader

TEXT = "text"
CHECK = "check"
RADIO = "radio"
COMBO = "combo"
LIST = "list"
DATE = "date"
SIGNATURE = "signature"
BUTTON = "button"  # a push button made elsewhere: it can be moved or taken away
KINDS = (TEXT, CHECK, RADIO, COMBO, LIST, DATE, SIGNATURE)

Rect = tuple[float, float, float, float]

# Field flags (PDF 1.7, tables 221, 226, 228 and 230).
READ_ONLY = 1 << 0
REQUIRED = 1 << 1
MULTILINE = 1 << 12
NO_TOGGLE_OFF = 1 << 14
RADIO_FLAG = 1 << 15
PUSH_BUTTON = 1 << 16
COMBO_FLAG = 1 << 17
EDIT = 1 << 18
COMB = 1 << 24
_MANAGED = READ_ONLY | REQUIRED | MULTILINE | EDIT | COMB

# Size a field has when it is put with one click (points), as Acrobat does.
DEFAULT_SIZES = {
    TEXT: (150.0, 20.0),
    CHECK: (12.0, 12.0),
    RADIO: (12.0, 12.0),
    COMBO: (130.0, 20.0),
    LIST: (130.0, 60.0),
    DATE: (90.0, 20.0),
    SIGNATURE: (180.0, 50.0),
}
SMALLEST = 6.0  # points: a field is never smaller than this
DATE_FORMATS = ("dd/mm/yyyy", "dd-mm-yyyy", "yyyy-mm-dd", "d mmmm yyyy")
BORDER_COLOR = (0.45, 0.45, 0.5)
_NEAR = 0.6  # points: two places closer than this are the same one
_REFERENCE = re.compile(r"(\d+)\s+(\d+)\s+R")
_STATE = re.compile(r"/([^\s/<>\[\]()]+)\s+\d+\s+\d+\s+R")


@dataclass(frozen=True)
class FieldSpec:
    """What a field is like, as this program makes and changes it."""

    kind: str  # one of KINDS (or BUTTON, read only)
    name: str  # the whole name of the field ("datos.nombre"); options share it
    rect: Rect  # on the page as it is shown
    label: str = ""  # what readers show when the mouse is over it (/TU)
    required: bool = False
    read_only: bool = False
    multiline: bool = False  # text: several lines
    max_length: int = 0  # text: 0 for no limit
    comb: bool = False  # text: a cell for each of the ``max_length`` letters
    font_size: float = 0.0  # 0: the letters fit the box
    align: int = 0  # text: 0 left, 1 centre, 2 right
    choices: tuple[str, ...] = ()  # drop-down list and list
    editable: bool = False  # drop-down list: one may write something else
    on: str = ""  # check box and option: the value it gives when ticked
    date_format: str = ""  # date: as Acrobat writes it ("dd/mm/yyyy")
    border: bool = True  # a thin line round it
    value: str = ""  # what it holds (text, a choice)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["rect"] = list(self.rect)
        data["choices"] = list(self.choices)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> FieldSpec:
        values = dict(data)
        values["rect"] = tuple(float(v) for v in values["rect"])
        values["choices"] = tuple(str(v) for v in values.get("choices", ()))
        known = {name for name in cls.__dataclass_fields__}
        return cls(**{key: value for key, value in values.items() if key in known})

    @property
    def title(self) -> str:
        """How the field is called to the user."""
        return self.label or self.name.rsplit(".", 1)[-1].replace("_", " ")


@dataclass(frozen=True)
class DesignField:
    """A field of a page, as «Crear formulario» shows it."""

    page: int
    xref: int  # of the widget (a field shown in two places has two)
    spec: FieldSpec
    locked: bool = False  # a signed signature: never touched
    shared: int = 1  # how many widgets have this name (options of a group, copies)

    @property
    def editable(self) -> bool:
        return not self.locked and self.spec.kind in KINDS


# ---- names --------------------------------------------------------------------


def state_name(text: str) -> str:
    """A value fit to be the "on" name of a check box or an option: plain
    letters, digits, '-' and '_' ("Sí" → "Si", "Opción 2" → "Opcion_2")."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    plain = re.sub(r"[^A-Za-z0-9_-]+", "_", plain).strip("_")
    return plain[:60] or "Si"


def field_names(doc) -> dict[str, str]:
    """The name of every field of the document → what it is (one of KINDS or
    BUTTON, "" for one of a kind not handled here)."""
    found: dict[str, str] = {}
    for number in range(doc.page_count):
        if doc.xref_get_key(doc.page_xref(number), "Annots")[0] == "null":
            continue
        try:
            for widget in doc[number].widgets() or ():
                found.setdefault(str(widget.field_name or ""), _kind(doc, widget))
        except Exception:
            continue
    found.pop("", None)
    return found


def free_name(wanted: str, taken) -> str:
    """``wanted`` if no field has that name, else ``wanted`` with the first
    number that makes it new ("Nombre" → "Nombre 2")."""
    wanted = clean_name(wanted) or "Campo"
    if wanted not in taken:
        return wanted
    stem = re.sub(r" \d+$", "", wanted)
    number = 2
    while f"{stem} {number}" in taken:
        number += 1
    return f"{stem} {number}"


def clean_name(text: str) -> str:
    """A name for a field from what the user (or a label of the page) says:
    one line, no dots (they make a family of fields), at most 60 letters."""
    text = " ".join(str(text).split()).strip(" :.;,*·-_")
    text = text.replace(".", "_")
    return text[:60].strip()


# ---- reading ------------------------------------------------------------------


def _kind(doc, widget) -> str:
    import pymupdf

    kind = {
        pymupdf.PDF_WIDGET_TYPE_TEXT: TEXT,
        pymupdf.PDF_WIDGET_TYPE_CHECKBOX: CHECK,
        pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON: RADIO,
        pymupdf.PDF_WIDGET_TYPE_COMBOBOX: COMBO,
        pymupdf.PDF_WIDGET_TYPE_LISTBOX: LIST,
        pymupdf.PDF_WIDGET_TYPE_SIGNATURE: SIGNATURE,
        pymupdf.PDF_WIDGET_TYPE_BUTTON: BUTTON,
    }.get(widget.field_type, "")
    if kind == TEXT:
        from app.core import form_calc

        if isinstance(form_calc.field_format(doc, widget.xref), form_calc.DateFormat):
            return DATE
    return kind


def _on_state(widget) -> str:
    try:
        state = widget.on_state()
    except Exception:
        return ""
    return state if isinstance(state, str) and state not in ("Off", "") else ""


def _field_object(doc, xref: int) -> int:
    from app.core.forms import field_object

    return field_object(doc, xref)


def _int_key(doc, xref: int, key: str) -> int:
    kind, value = doc.xref_get_key(xref, key)
    try:
        return int(float(value)) if kind in ("int", "real") else 0
    except ValueError:
        return 0


def _inherited(doc, xref: int, key: str) -> tuple[str, str]:
    """A key of a widget or of the fields above it (/Q, /DA… are inherited)."""
    for _step in range(20):
        found = doc.xref_get_key(xref, key)
        if found[0] != "null":
            return found
        kind, parent = doc.xref_get_key(xref, "Parent")
        if kind != "xref":
            break
        xref = int(parent.split()[0])
    return ("null", "null")


def _spec_of(doc, page, widget, kind: str) -> FieldSpec:
    from app.core import form_calc
    from app.core.forms import _choices

    flags = int(widget.field_flags or 0)
    shown = (widget.rect * page.rotation_matrix).normalize()
    on = _on_state(widget) if kind in (CHECK, RADIO) else ""
    shape = form_calc.field_format(doc, widget.xref) if kind == DATE else None
    align = _inherited(doc, widget.xref, "Q")
    value = widget.field_value
    if kind in (CHECK, RADIO, SIGNATURE, BUTTON) or isinstance(value, bool):
        value = ""
    elif isinstance(value, (list, tuple)):
        value = str(value[0]) if value else ""
    width = float(widget.border_width or 0)
    return FieldSpec(
        kind=kind,
        name=str(widget.field_name or ""),
        rect=(shown.x0, shown.y0, shown.x1, shown.y1),
        label=str(widget.field_label or ""),
        required=bool(flags & REQUIRED),
        read_only=bool(flags & READ_ONLY),
        multiline=kind == TEXT and bool(flags & MULTILINE),
        max_length=int(widget.text_maxlen or 0) if kind in (TEXT, DATE) else 0,
        comb=kind == TEXT and bool(flags & COMB) and int(widget.text_maxlen or 0) > 0,
        font_size=float(widget.text_fontsize or 0.0),
        align=int(align[1]) if align[0] == "int" and align[1] in ("0", "1", "2") else 0,
        choices=_choices(widget) if kind in (COMBO, LIST) else (),
        editable=kind == COMBO and bool(flags & EDIT),
        on=on,
        date_format=shape.pattern if isinstance(shape, form_calc.DateFormat) else "",
        border=width > 0 and bool(widget.border_color),
        value=str(value or ""),
    )


def page_design_fields(doc, number: int) -> list[DesignField]:
    """Every field shown on a page, also signatures and buttons, in the order
    of the page (top to bottom, left to right)."""
    page = doc[number]
    found: list[DesignField] = []
    for widget in page.widgets() or ():
        try:
            kind = _kind(doc, widget)
            if not kind:
                continue
            spec = _spec_of(doc, page, widget, kind)
            locked = kind == SIGNATURE and _signed(doc, widget.xref)
            found.append(DesignField(number, widget.xref, spec, locked))
        except Exception:
            continue  # a damaged field is left out
    counts: dict[str, int] = {}
    for item in found:
        counts[item.spec.name] = counts.get(item.spec.name, 0) + 1
    found = [replace(item, shared=counts[item.spec.name]) for item in found]
    found.sort(key=lambda item: (round(item.spec.rect[1] / 4), item.spec.rect[0]))
    return found


def _signed(doc, xref: int) -> bool:
    return _inherited(doc, xref, "V")[0] not in ("null",)


# ---- finding a field again ------------------------------------------------------


def _same_rect(first, second) -> bool:
    return all(abs(a - b) <= _NEAR for a, b in zip(first, second, strict=True))


def _widget(doc, number: int, xref: int, spec: FieldSpec):
    """The widget of a page that shows the field: by its number when it still
    has that name, else by its name and place."""
    if not 0 <= number < doc.page_count:
        raise CommandError(f"no page {number}")
    page = doc[number]
    widgets = list(page.widgets() or ())
    for widget in widgets:
        if widget.xref == xref and str(widget.field_name or "") == spec.name:
            return page, widget
    for widget in widgets:
        if str(widget.field_name or "") != spec.name:
            continue
        shown = (widget.rect * page.rotation_matrix).normalize()
        if not _same_rect((shown.x0, shown.y0, shown.x1, shown.y1), spec.rect):
            continue
        if spec.kind in (CHECK, RADIO) and spec.on and _on_state(widget) != state_name(spec.on):
            continue
        return page, widget
    raise CommandError(f"no field {spec.name} on page {number}")


def _refuse_signed(doc, widget) -> None:
    if widget.field_type == 6 and _signed(doc, widget.xref):  # PDF_WIDGET_TYPE_SIGNATURE
        raise CommandError("a signed signature is not changed")


# ---- the form's lists (page annotations, fields, kids) ---------------------------


def _refs(text: str) -> list[tuple[int, int]]:
    return [(int(x), int(g)) for x, g in _REFERENCE.findall(text)]


def _array_text(listed: list[tuple[int, int]]) -> str:
    return "[" + " ".join(f"{x} {g} R" for x, g in listed) + "]"


def _acroform(doc) -> tuple[int, str]:
    """(object, key path) where the form dictionary is: its own object, or the
    catalogue with the path "AcroForm/"."""
    catalog = doc.pdf_catalog()
    kind, value = doc.xref_get_key(catalog, "AcroForm")
    if kind == "xref":
        return int(value.split()[0]), ""
    if kind != "dict":
        doc.xref_set_key(catalog, "AcroForm", "<</Fields[]>>")
    return catalog, "AcroForm/"


def _read_list(doc, xref: int, key: str) -> tuple[list[tuple[int, int]], int | None]:
    """An array of references kept at ``key`` of ``xref`` (or in its own object)."""
    kind, value = doc.xref_get_key(xref, key)
    if kind == "xref":
        holder = int(value.split()[0])
        return _refs(doc.xref_object(holder, compressed=True)), holder
    if kind == "array":
        return _refs(value), None
    return [], None


def _write_list(doc, xref: int, key: str, listed, holder: int | None) -> None:
    if holder is not None:
        doc.update_object(holder, _array_text(listed))
    else:
        doc.xref_set_key(xref, key, _array_text(listed))


def _holder_of(doc, xref: int) -> tuple[int, str]:
    """Where a field (or a widget) is listed: its parent's /Kids, or the form's /Fields."""
    kind, parent = doc.xref_get_key(xref, "Parent")
    if kind == "xref":
        return int(parent.split()[0]), "Kids"
    form, path = _acroform(doc)
    return form, path + "Fields"


def _unlist(doc, xref: int) -> bool:
    """Take a field out of where it is listed. Returns whether it was there."""
    owner, key = _holder_of(doc, xref)
    listed, holder = _read_list(doc, owner, key)
    kept = [entry for entry in listed if entry[0] != xref]
    if len(kept) != len(listed):
        _write_list(doc, owner, key, kept, holder)
        return True
    return False


def _list(doc, xref: int) -> None:
    """List a field where it belongs (if it is not there already)."""
    owner, key = _holder_of(doc, xref)
    listed, holder = _read_list(doc, owner, key)
    if xref not in {entry[0] for entry in listed}:
        _write_list(doc, owner, key, [*listed, (xref, 0)], holder)


def _detach(doc, number: int, xref: int) -> None:
    """Take a widget off its page and its field out of the form (when no other
    widget shows it). The objects stay in the open document for Deshacer."""
    page_xref = doc.page_xref(number)
    listed, holder = _read_list(doc, page_xref, "Annots")
    _write_list(doc, page_xref, "Annots", [e for e in listed if e[0] != xref], holder)
    node = xref
    for _step in range(20):
        _unlist(doc, node)
        kind, parent = doc.xref_get_key(node, "Parent")
        if kind != "xref":
            break
        parent_xref = int(parent.split()[0])
        kids, _holder = _read_list(doc, parent_xref, "Kids")
        if kids:
            break  # the field is still shown elsewhere (another option of the group)
        node = parent_xref
    _reload(doc, number)


def _attach(doc, number: int, xref: int, before: int | None = None) -> None:
    """Put a widget back on its page and its field back in the form."""
    page_xref = doc.page_xref(number)
    listed, holder = _read_list(doc, page_xref, "Annots")
    if xref not in {entry[0] for entry in listed}:
        listed = list(listed)
        at = len(listed) if before is None else min(before, len(listed))
        listed.insert(at, (xref, 0))
        _write_list(doc, page_xref, "Annots", listed, holder)
    node = xref
    for _step in range(20):
        _list(doc, node)
        kind, parent = doc.xref_get_key(node, "Parent")
        if kind != "xref":
            break
        node = int(parent.split()[0])
    _reload(doc, number)


def _reload(doc, number: int) -> None:
    """Forget what the engine knows of a page, so its widgets are read again."""
    with contextlib.suppress(Exception):
        doc.reload_page(doc[number])


# ---- writing a field -------------------------------------------------------------


_WIDGET_TYPES = {
    TEXT: "PDF_WIDGET_TYPE_TEXT",
    DATE: "PDF_WIDGET_TYPE_TEXT",
    CHECK: "PDF_WIDGET_TYPE_CHECKBOX",
    RADIO: "PDF_WIDGET_TYPE_RADIOBUTTON",
    COMBO: "PDF_WIDGET_TYPE_COMBOBOX",
    LIST: "PDF_WIDGET_TYPE_LISTBOX",
    SIGNATURE: "PDF_WIDGET_TYPE_SIGNATURE",
}


def _unrotated(page, rect: Rect):
    import pymupdf

    return (pymupdf.Rect(rect) * page.derotation_matrix).normalize()


def _flags(spec: FieldSpec, old: int = 0) -> int:
    flags = old & ~_MANAGED
    if spec.read_only:
        flags |= READ_ONLY
    if spec.required:
        flags |= REQUIRED
    if spec.kind == TEXT and spec.multiline:
        flags |= MULTILINE
    elif spec.kind == TEXT and spec.comb and spec.max_length:
        flags |= COMB
    if spec.kind == COMBO and spec.editable:
        flags |= EDIT
    return flags


def _date_scripts(pattern: str) -> tuple[str, str]:
    pattern = pattern.replace('"', "")
    return f'AFDate_FormatEx("{pattern}");', f'AFDate_KeystrokeEx("{pattern}");'


def _look(widget, spec: FieldSpec) -> None:
    """What the widget looks like (and holds), from ``spec``."""
    widget.text_font = "Helv"
    widget.text_fontsize = float(spec.font_size or 0)
    widget.text_color = (0, 0, 0)
    widget.border_width = 1 if spec.border else 0
    widget.border_color = BORDER_COLOR if spec.border else None
    widget.fill_color = None
    if spec.kind in (TEXT, DATE):
        widget.text_maxlen = max(0, int(spec.max_length))
    if spec.kind in (COMBO, LIST):
        widget.choice_values = list(spec.choices)


def _create(doc, number: int, spec: FieldSpec) -> int:
    """Put a new field on a page. Returns its widget's number."""
    import pymupdf

    if spec.kind not in KINDS:
        raise CommandError(f"cannot make a field of kind {spec.kind}")
    if not spec.name:
        raise CommandError("a field needs a name")
    page = doc[number]
    rect = _unrotated(page, spec.rect)
    if rect.width < SMALLEST / 2 or rect.height < SMALLEST / 2:
        raise CommandError("too small")
    flags_before = doc.get_sigflags()
    had_widgets = bool(list(page.widgets() or ()))
    listed, _holder = _read_list(doc, doc.page_xref(number), "Annots")
    widget = pymupdf.Widget()
    widget.field_type = getattr(pymupdf, _WIDGET_TYPES[spec.kind])
    widget.field_name = spec.name
    widget.rect = rect
    widget.field_label = spec.label or None
    widget.field_flags = _flags(spec)
    _look(widget, spec)
    if spec.kind == DATE:
        widget.script_format, widget.script_stroke = _date_scripts(
            spec.date_format or DATE_FORMATS[0]
        )
    if spec.kind in (TEXT, DATE, COMBO, LIST) and spec.value:
        widget.field_value = spec.value
    try:
        made = page.add_widget(widget)
    except Exception as error:  # PyMuPDF raises several unrelated error types
        raise CommandError(f"cannot add the field: {error}") from error
    xref = made.xref
    owner = _field_object(doc, xref)
    if spec.kind in (TEXT, DATE) and spec.align:
        doc.xref_set_key(owner, "Q", str(int(spec.align)))
        doc.xref_set_key(xref, "Q", str(int(spec.align)))  # the engine reads it here
    if spec.kind in (CHECK, RADIO):
        _set_on_name(doc, xref, state_name(spec.on or ("Si" if spec.kind == CHECK else "1")))
        if spec.kind == RADIO:
            doc.xref_set_key(owner, "Ff", str(_flags(spec, RADIO_FLAG | NO_TOGGLE_OFF)))
            if doc.xref_get_key(owner, "V") in (("name", "/None"), ("null", "null")):
                doc.xref_set_key(owner, "V", "/Off")
    if spec.kind == SIGNATURE:
        # An empty place to sign: the document is not signed yet (only bit 1).
        doc.xref_set_key(doc.pdf_catalog(), "AcroForm/SigFlags", str(max(1, flags_before)))
        _signature_look(doc, xref, rect.width, rect.height, spec.border)
    _form_resources(doc)
    _put_in_order(doc, number, xref, listed)
    if not had_widgets and doc.xref_get_key(doc.page_xref(number), "Tabs")[0] == "null":
        # A new form: Tab goes along the rows (Acrobat), whatever order the
        # fields were put in.
        doc.xref_set_key(doc.page_xref(number), "Tabs", "/R")
    _reload(doc, number)
    if (spec.kind in (TEXT, DATE) and spec.align) or (spec.kind == LIST and spec.value):
        _redraw(doc, number, xref)  # drawn with its alignment, or its choice marked
        _reload(doc, number)
    return xref


def _set_on_name(doc, xref: int, name: str) -> None:
    """Call the "on" look of a check box or an option ``name`` (the engine
    calls every new one "Yes" or "None")."""
    for key in ("AP/N", "AP/D"):
        kind, value = doc.xref_get_key(xref, key)
        if kind != "dict":
            continue
        for found in _STATE.findall(value):
            if found != "Off":
                value = re.sub(rf"/{re.escape(found)}(?=\s)", f"/{name}", value, count=1)
        doc.xref_set_key(xref, key, value)
    if doc.xref_get_key(xref, "AS")[1] not in ("/Off",):
        doc.xref_set_key(xref, "AS", "/Off")


def _signature_look(doc, xref: int, width: float, height: float, border: bool) -> None:
    """An empty place to sign looks empty (a thin frame). On the screen the
    engine's orange «SIGN» flag is kept away by ``forms.without_sign_flags``."""
    r, g, b = BORDER_COLOR
    drawing = f"q {r} {g} {b} RG 0.8 w 0.4 0.4 {width - 0.8:.2f} {height - 0.8:.2f} re S Q"
    stream = drawing.encode() if border else b""
    look = doc.get_new_xref()
    doc.update_object(
        look, f"<</Type/XObject/Subtype/Form/BBox[0 0 {width:.2f} {height:.2f}]/Resources<<>>>>"
    )
    doc.update_stream(look, stream)
    doc.xref_set_key(xref, "AP", f"<</N {look} 0 R>>")


def _form_resources(doc) -> None:
    """The letters the form's fields name (/Helv, /ZaDb) are in the form's
    resources (/DR), as Acrobat expects when it draws them again."""
    form, path = _acroform(doc)
    if doc.xref_get_key(form, path + "DR/Font/Helv")[0] == "null":
        doc.xref_set_key(
            form,
            path + "DR/Font/Helv",
            "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
        )
    if doc.xref_get_key(form, path + "DR/Font/ZaDb")[0] == "null":
        doc.xref_set_key(
            form, path + "DR/Font/ZaDb", "<</Type/Font/Subtype/Type1/BaseFont/ZapfDingbats>>"
        )
    if doc.xref_get_key(form, path + "DA")[0] == "null":
        doc.xref_set_key(form, path + "DA", "(/Helv 0 Tf 0 g)")


def _reading_key(page, rect) -> tuple[int, float]:
    shown = (rect * page.rotation_matrix).normalize()
    return (round(shown.y0 / 4), shown.x0)


def _put_in_order(doc, number: int, xref: int, before: list[tuple[int, int]]) -> None:
    """The new widget goes among the page's widgets in reading order, which is
    the order of Tab in readers that follow the list of the page."""
    import pymupdf

    page_xref = doc.page_xref(number)
    listed, holder = _read_list(doc, page_xref, "Annots")
    if (xref, 0) not in listed:
        return
    others = [entry for entry in listed if entry[0] != xref]
    page = doc[number]

    def key(entry_xref: int):
        kind, value = doc.xref_get_key(entry_xref, "Rect")
        if kind != "array":
            return None
        try:
            numbers = [float(v) for v in value.strip("[]").split()]
            box = pymupdf.Rect(numbers) * page.transformation_matrix
        except (ValueError, TypeError):
            return None
        return _reading_key(page, box)

    mine = key(xref)
    at = len(others)
    if mine is not None:
        for index, (other, _generation) in enumerate(others):
            if doc.xref_get_key(other, "Subtype") != ("name", "/Widget"):
                continue
            theirs = key(other)
            if theirs is not None and theirs > mine:
                at = index
                break
    others.insert(at, (xref, 0))
    _write_list(doc, page_xref, "Annots", others, holder)


def _rename(doc, xref: int, old: str, new: str) -> None:
    """Give the field shown by a widget another name. The part of the name that
    comes from the fields above it ("datos." in "datos.nombre") stays."""
    import pymupdf

    owner = _field_object(doc, xref)
    leaf = doc.xref_get_key(owner, "T")[1]
    prefix = old[: -len(leaf) - 1] if old.endswith("." + leaf) else ""
    if prefix and new.startswith(prefix + "."):
        new = new[len(prefix) + 1 :]
    doc.xref_set_key(owner, "T", pymupdf.get_pdf_str(new.replace(".", "_")))


def _redraw(doc, number: int, xref: int) -> None:
    """Draw a widget's look again from what its dictionary says now (the
    engine's own drawing, as when a field is filled)."""
    from pymupdf import mupdf

    from app.core.forms import draw_list

    _reload(doc, number)
    for widget in doc[number].widgets() or ():
        if widget.xref == xref:
            if _kind(doc, widget) == LIST:
                draw_list(doc, widget)
                break
            annot = widget._annot.this
            mupdf.pdf_dirty_annot(annot)
            mupdf.pdf_update_annot(annot)
            break


def _set_key(doc, owner: int, xref: int, key: str, value: str) -> None:
    """Write a key of a field on the field, and take it off the widget below
    (where it would win) when they are not the same object."""
    doc.xref_set_key(owner, key, value)
    if xref != owner and doc.xref_get_key(xref, key)[0] != "null":
        doc.xref_set_key(xref, key, "null")


_SIZE = re.compile(r"(/[^\s/]+\s+)([\d.]+)(\s+Tf)")


def _with_size(look: str, size: float) -> str:
    """A /DA text with another letter size (0: it fits the box)."""
    text = look.strip("()")
    if _SIZE.search(text):
        text = _SIZE.sub(lambda m: f"{m.group(1)}{size:g}{m.group(3)}", text, count=1)
    else:
        text = f"0 0 0 rg /Helv {size:g} Tf"
    return f"({text})"


def _change_in_place(doc, number: int, xref: int, old: FieldSpec, new: FieldSpec) -> None:
    """Change what differs between ``old`` and ``new`` of a field (same kind).
    Only what this program handles is written; the rest stays as it was."""
    page, widget = _widget(doc, number, xref, old)
    _refuse_signed(doc, widget)
    xref = widget.xref
    owner = _field_object(doc, xref)
    was_on = doc.xref_get_key(xref, "AS")[1] not in ("/Off", "null")
    if new.name != old.name:
        _rename(doc, xref, old.name, new.name)
    rect = _unrotated(page, new.rect)
    if new.rect != old.rect:
        doc.xref_set_key(xref, "Rect", _pdf_rect(page, rect))
    flags = _flags(new, _int_key(doc, owner, "Ff") or _int_key(doc, xref, "Ff"))
    _set_key(doc, owner, xref, "Ff", str(flags))
    if new.label != old.label:
        doc.xref_set_key(owner, "TU", pymupdf_str(new.label) if new.label else "null")
    if new.kind in (TEXT, DATE) and new.max_length != old.max_length:
        length = max(0, int(new.max_length))
        _set_key(doc, owner, xref, "MaxLen", str(length) if length else "null")
    if new.kind in (COMBO, LIST) and new.choices != old.choices:
        choices = "[" + "".join(pymupdf_str(choice) for choice in new.choices) + "]"
        _set_key(doc, owner, xref, "Opt", choices)
    if new.font_size != old.font_size:
        look = _inherited(doc, xref, "DA")
        _set_key(
            doc,
            owner,
            xref,
            "DA",
            _with_size(look[1] if look[0] == "string" else "", float(new.font_size or 0)),
        )
    if new.kind in (TEXT, DATE) and new.align != old.align:
        doc.xref_set_key(owner, "Q", str(int(new.align)))
        doc.xref_set_key(xref, "Q", str(int(new.align)))  # the engine reads it here
    if new.kind == DATE and new.date_format != old.date_format:
        shown, typed = _date_scripts(new.date_format or DATE_FORMATS[0])
        doc.xref_set_key(owner, "AA/F", f"<</S/JavaScript/JS{pymupdf_str(shown)}>>")
        doc.xref_set_key(owner, "AA/K", f"<</S/JavaScript/JS{pymupdf_str(typed)}>>")
    if new.border != old.border:
        r, g, b = BORDER_COLOR
        doc.xref_set_key(xref, "MK/BC", f"[{r} {g} {b}]" if new.border else "null")
        doc.xref_set_key(xref, "BS", f"<</S/S/W {1 if new.border else 0}>>")
    if new.kind == SIGNATURE:
        if new.rect != old.rect or new.border != old.border:
            _signature_look(doc, xref, rect.width, rect.height, new.border)
        _reload(doc, number)
        return
    _redraw(doc, number, xref)
    if new.kind in (CHECK, RADIO):
        # The engine calls a look drawn again "Yes": it gets its own name back.
        on = state_name(new.on or old.on or default_on(new.kind))
        _set_on_name(doc, xref, on)
        if was_on:
            doc.xref_set_key(xref, "AS", f"/{on}")
            if new.on != old.on:
                doc.xref_set_key(owner, "V", f"/{on}")
    _reload(doc, number)


def pymupdf_str(text: str) -> str:
    import pymupdf

    return pymupdf.get_pdf_str(text)


def _pdf_rect(page, rect) -> str:
    """A rectangle of the page (top-left origin) as the file writes it."""
    box = rect * page.transformation_matrix
    box = box.normalize()
    return f"[{box.x0:.3f} {box.y0:.3f} {box.x1:.3f} {box.y1:.3f}]"


def _name_now(doc, number: int, xref: int) -> str:
    for widget in doc[number].widgets() or ():
        if widget.xref == xref:
            return str(widget.field_name or "")
    raise CommandError("the field is gone")


# ---- orders ------------------------------------------------------------------------


@dataclass(frozen=True)
class AddField:
    """Put a new field on a page. Deshacer takes it away again."""

    page: int
    spec: FieldSpec

    def pages(self) -> list[int]:
        return [self.page]

    def apply(self, doc) -> list[int]:
        try:
            _widget(doc, self.page, 0, self.spec)
        except CommandError:
            _create(doc, self.page, self.spec)
        return self.pages()

    def undo(self, doc) -> list[int]:
        _page, widget = _widget(doc, self.page, 0, self.spec)
        _detach(doc, self.page, widget.xref)
        return self.pages()

    def to_dict(self) -> dict:
        return {"what": "add_field", "page": self.page, "spec": self.spec.to_dict()}

    @classmethod
    def from_dict(cls, data: dict) -> AddField:
        return cls(int(data["page"]), FieldSpec.from_dict(data["spec"]))


Kept = tuple[int, str, bytes | None]


@dataclass(frozen=True)
class RemoveField:
    """Take a field (one widget of it) away. Deshacer puts back exactly what
    was there, where it was in the page's list."""

    page: int
    xref: int
    spec: FieldSpec
    kept: tuple[Kept, ...] = ()
    too_big: bool = False
    at: int = -1  # where it was in the page's list of annotations

    def pages(self) -> list[int]:
        return [self.page]

    def prepared(self, doc) -> RemoveField:
        """The same order with a copy of the field's objects, taken now."""
        from app.core.foreign import _copy_of

        if self.kept or self.too_big:
            return self
        _page, widget = _widget(doc, self.page, self.xref, self.spec)
        listed, _holder = _read_list(doc, doc.page_xref(self.page), "Annots")
        at = next((i for i, (x, _g) in enumerate(listed) if x == widget.xref), -1)
        kept = _copy_of(doc, (widget.xref,))
        return replace(self, xref=widget.xref, kept=kept, too_big=not kept, at=at)

    def apply(self, doc) -> list[int]:
        _page, widget = _widget(doc, self.page, self.xref, self.spec)
        _refuse_signed(doc, widget)
        _detach(doc, self.page, widget.xref)
        return self.pages()

    def undo(self, doc) -> list[int]:
        from app.core.foreign import _write_again

        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"no page {self.page}")
        there = 0 < self.xref < doc.xref_length() and doc.xref_get_key(self.xref, "Subtype") == (
            "name",
            "/Widget",
        )
        if not there:
            if not self.kept:
                raise CommandError("the field is not in this document")
            _write_again(doc, self.kept)
        _attach(doc, self.page, self.xref, self.at if self.at >= 0 else None)
        return self.pages()

    def to_dict(self) -> dict:
        import base64

        return {
            "what": "remove_field",
            "page": self.page,
            "xref": self.xref,
            "spec": self.spec.to_dict(),
            "at": self.at,
            "too_big": self.too_big,
            "kept": [
                [x, text, base64.b64encode(data).decode() if data is not None else None]
                for x, text, data in self.kept
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> RemoveField:
        import base64

        kept = tuple(
            (int(x), str(text), base64.b64decode(data) if data is not None else None)
            for x, text, data in data.get("kept", ())
        )
        return cls(
            int(data["page"]),
            int(data["xref"]),
            FieldSpec.from_dict(data["spec"]),
            kept,
            bool(data.get("too_big", False)),
            int(data.get("at", -1)),
        )


@dataclass(frozen=True)
class MoveField:
    """Move or resize a field: ``before`` and ``after`` are where it is, as shown."""

    page: int
    xref: int
    spec: FieldSpec  # as it is before
    after: Rect

    def pages(self) -> list[int]:
        return [self.page]

    def _put(self, doc, spec: FieldSpec, rect: Rect) -> None:
        page, widget = _widget(doc, self.page, self.xref, spec)
        _refuse_signed(doc, widget)
        new = _unrotated(page, rect)
        old = (widget.rect * page.rotation_matrix).normalize()
        same_size = (
            abs(old.width - (rect[2] - rect[0])) < 0.05
            and abs(old.height - (rect[3] - rect[1])) < 0.05
        )
        if same_size or widget.field_type in (6, 1):  # signature, push button: keep its look
            # Only moved: it keeps its look exactly (a field of another program too).
            doc.xref_set_key(widget.xref, "Rect", _pdf_rect(page, new))
            if not same_size and widget.field_type == 6:
                _signature_look(doc, widget.xref, new.width, new.height, spec.border)
        else:
            doc.xref_set_key(widget.xref, "Rect", _pdf_rect(page, new))
            on = _on_state(widget)
            was_on = doc.xref_get_key(widget.xref, "AS")[1] not in ("/Off", "null")
            _redraw(doc, self.page, widget.xref)
            if on:  # a check box or an option keeps the name of its "on"
                _set_on_name(doc, widget.xref, on)
                if was_on:
                    doc.xref_set_key(widget.xref, "AS", f"/{on}")
        _reload(doc, self.page)

    def apply(self, doc) -> list[int]:
        self._put(doc, self.spec, self.after)
        return self.pages()

    def undo(self, doc) -> list[int]:
        self._put(doc, replace(self.spec, rect=self.after), self.spec.rect)
        return self.pages()

    def to_dict(self) -> dict:
        return {
            "what": "move_field",
            "page": self.page,
            "xref": self.xref,
            "spec": self.spec.to_dict(),
            "after": list(self.after),
        }

    @classmethod
    def from_dict(cls, data: dict) -> MoveField:
        return cls(
            int(data["page"]),
            int(data["xref"]),
            FieldSpec.from_dict(data["spec"]),
            tuple(float(v) for v in data["after"]),
        )


def _replaced(doc, before: FieldSpec, after: FieldSpec) -> bool:
    """Whether changing ``before`` into ``after`` needs another field (another
    kind, or an option that goes to another group)."""
    if before.kind != after.kind:
        return True
    # An option that leaves its group (and joins another, or a new one).
    return before.kind == RADIO and before.name != after.name


@dataclass(frozen=True)
class EditField:
    """Change what a field is like (its properties, its kind or its group)."""

    page: int
    xref: int
    before: FieldSpec
    after: FieldSpec
    kept: tuple[Kept, ...] = ()
    at: int = -1

    def pages(self) -> list[int]:
        return [self.page]

    def prepared(self, doc) -> EditField:
        if not _replaced(doc, self.before, self.after) or self.kept:
            return self
        removing = RemoveField(self.page, self.xref, self.before).prepared(doc)
        return replace(self, xref=removing.xref, kept=removing.kept, at=removing.at)

    def _removing(self) -> RemoveField:
        return RemoveField(self.page, self.xref, self.before, self.kept, not self.kept, self.at)

    def apply(self, doc) -> list[int]:
        if _replaced(doc, self.before, self.after):
            self._removing().apply(doc)
            try:
                AddField(self.page, self.after).apply(doc)
            except CommandError:
                self._removing().undo(doc)
                raise
        else:
            _change_in_place(doc, self.page, self.xref, self.before, self.after)
        return self.pages()

    def undo(self, doc) -> list[int]:
        if _replaced(doc, self.before, self.after):
            AddField(self.page, self.after).undo(doc)
            self._removing().undo(doc)
        else:
            _change_in_place(doc, self.page, self.xref, self.after, self.before)
        return self.pages()

    def to_dict(self) -> dict:
        removing = self._removing().to_dict()
        return {
            "what": "edit_field",
            "page": self.page,
            "xref": self.xref,
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "kept": removing["kept"],
            "at": self.at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> EditField:
        removing = RemoveField.from_dict(
            {"page": data["page"], "xref": data["xref"], "spec": data["before"], **data}
        )
        return cls(
            int(data["page"]),
            int(data["xref"]),
            FieldSpec.from_dict(data["before"]),
            FieldSpec.from_dict(data["after"]),
            removing.kept,
            int(data.get("at", -1)),
        )


register_reader("add_field", AddField.from_dict)
register_reader("remove_field", RemoveField.from_dict)
register_reader("move_field", MoveField.from_dict)
register_reader("edit_field", EditField.from_dict)


# ---- helpers for the window -------------------------------------------------------


def new_spec(kind: str, name: str, x: float, y: float, page_size, **values) -> FieldSpec:
    """A field of ``kind`` put with one click at (x, y): its usual size, its
    top left corner there, kept inside the page."""
    width, height = DEFAULT_SIZES[kind]
    page_width, page_height = page_size
    width, height = min(width, page_width), min(height, page_height)
    x0 = max(0.0, min(page_width - width, x))
    y0 = max(0.0, min(page_height - height, y - height / 2))
    return FieldSpec(kind=kind, name=name, rect=(x0, y0, x0 + width, y0 + height), **values)


def fitted_rect(rect: Rect, page_size) -> Rect:
    """``rect`` kept inside the page and never smaller than SMALLEST."""
    x0, y0, x1, y1 = rect
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    width, height = page_size
    x1, y1 = max(x1, x0 + SMALLEST), max(y1, y0 + SMALLEST)
    dx = max(0.0, -x0) - max(0.0, x1 - width)
    dy = max(0.0, -y0) - max(0.0, y1 - height)
    return (x0 + dx, y0 + dy, x1 + dx, y1 + dy)


def default_on(kind: str, number: int = 1) -> str:
    """The value a new check box (Sí) or a new option (1, 2…) gives."""
    return "Si" if kind == CHECK else str(number)


@dataclass
class _Names:
    """Names given while several fields are made at once (detected)."""

    taken: set[str] = field(default_factory=set)

    def give(self, wanted: str) -> str:
        name = free_name(wanted, self.taken)
        self.taken.add(name)
        return name


# ---- settings («Ajustes → Formularios») ---------------------------------------------

FIND_ON_START_SETTING = "formularios/buscar_huecos"  # look for gaps when starting a form
BORDER_SETTING = "formularios/borde"  # fields put by hand have a thin line round them
FONT_SIZE_SETTING = "formularios/tamano_letra"  # 0: the letters fit the box
DATE_FORMAT_SETTING = "formularios/formato_fecha"
FONT_SIZES = (0.0, 8.0, 9.0, 10.0, 11.0, 12.0, 14.0)


def find_on_start(settings) -> bool:
    return bool(settings.get(FIND_ON_START_SETTING, True)) if settings is not None else True


def border_wanted(settings) -> bool:
    return bool(settings.get(BORDER_SETTING, True)) if settings is not None else True


def font_size_wanted(settings) -> float:
    value = settings.get(FONT_SIZE_SETTING, 0.0) if settings is not None else 0.0
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0.0
    return value if value in FONT_SIZES else 0.0


def date_format_wanted(settings) -> str:
    value = settings.get(DATE_FORMAT_SETTING, DATE_FORMATS[0]) if settings is not None else ""
    return value if value in DATE_FORMATS else DATE_FORMATS[0]
