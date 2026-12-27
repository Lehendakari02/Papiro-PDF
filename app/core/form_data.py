"""The data of a form on their own: taking them out to a file, bringing them
back, and emptying the form (task V.10).

What has been filled in goes to a file without the form, and comes back to
the same form or to another with the same fields:

- **Excel** (``.xlsx``) and **CSV**: a table with the names of the fields in
  the first row and what each has in the second, the one «Rellenar en serie»
  fills with. Boxes say «Sí» or «No» and lists the name of the choice.
- **FDF** (PDF 1.7, 12.7.7) and **XFDF** (ISO 19444-1): the standard files
  for this, which Acrobat and other programs read and write. They have the
  codes of the choices, as the PDF itself.

Emptying a form gives each field the value the form itself brings for a new
start (/DV, as Acrobat does), or none. Fields that cannot be changed stay.

Nothing here changes the document: ``fills`` and ``emptying`` give the order
that does (``forms.FillFields``), which is undone at once. Fields that hide
what is written (passwords) never go to a file, nor do hidden fields, which
the user would not know about.
"""

from __future__ import annotations

import csv
import io
import re
import zlib
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from app.core import form_calc, forms, series
from app.core.forms import CHECK, COMBO, LIST, RADIO, TEXT, FillField, FillFields

# Kinds of file, by the end of their name.
XLSX, CSV, FDF, XFDF = ".xlsx", ".csv", ".fdf", ".xfdf"
KINDS = (XLSX, CSV, FDF, XFDF)
MAX_FILE_BYTES = 20_000_000
MAX_DEPTH = 40  # a field inside a field inside a field…

# Why a file cannot be used (the message of ``DataError``); the table ones are
# those of ``series.TableError``.
NOT_READ = "form_data:not_read"
NO_DATA = "form_data:no_data"

# Why a datum is not put in its field.
NOT_A_CHOICE = "not_a_choice"
NOT_VALID = "not_valid"  # letters where an amount or a date goes
TOO_LONG = "too_long"
LOCKED = "locked"  # the form does not let it be changed


class DataError(Exception):
    """The file cannot be read or has nothing for a form."""


@dataclass(frozen=True)
class Answer:
    """One field of the form, wherever and however many times it is shown,
    with what it has now."""

    page: int  # the first where it is
    name: str
    kind: str  # one of forms.KINDS
    value: str  # as ``forms.FormField.value`` (of a group, the one chosen)
    empty: str = ""  # what it has in a form not filled yet
    label: str = ""
    choices: tuple[str, ...] = ()  # names of a list; "on" names of boxes and options
    codes: tuple[str, ...] = ()  # of each choice: what the PDF (and an FDF) has
    read_only: bool = False
    calculated: bool = False  # a total this program works out
    total: bool = False  # a total of the form, known here or not
    password: bool = False
    multiline: bool = False
    several: bool = False
    editable: bool = False
    max_length: int = 0
    format: form_calc.Format | None = None

    @property
    def title(self) -> str:
        return self.label or self.name.rsplit(".", 1)[-1].replace("_", " ")


@dataclass(frozen=True)
class Data:
    """What a file has: (name of the field, its values), in order. ``coded``:
    the values are those of the PDF (FDF, XFDF), not words of a table."""

    values: tuple[tuple[str, tuple[str, ...]], ...]
    coded: bool = False


@dataclass(frozen=True)
class Outcome:
    """What bringing some data into a form would do."""

    order: FillFields | None  # None: nothing changes
    changed: int = 0
    same: int = 0  # fields that have that value already
    unknown: tuple[str, ...] = ()  # names in the file with no field here
    problems: tuple[tuple[str, str, str], ...] = ()  # (why, field, value)


# ---- the form ------------------------------------------------------------------


def read_answers(doc) -> list[Answer]:
    """Every field of the form that can be seen and filled, once each."""
    if not doc.is_form_pdf:
        return []
    totals = set(form_calc.calculated_fields(doc))
    found: dict[str, Answer] = {}
    for number in range(doc.page_count):
        if doc.xref_get_key(doc.page_xref(number), "Annots")[0] == "null":
            continue
        for place in forms.page_fields(doc, number):
            if not place.name:
                continue
            boxes = place.kind in (CHECK, RADIO)
            before = found.get(place.name)
            if before is None:
                found[place.name] = _answer(doc, place, number, totals)
            elif boxes and place.on and place.on not in before.choices:
                # Another box of the same question.
                extra = _answer(doc, place, number, totals)
                found[place.name] = replace(
                    before,
                    value=before.value or place.value,
                    choices=before.choices + extra.choices,
                    codes=before.codes + extra.codes,
                    empty=before.empty or extra.empty,
                    label=before.label or place.label,
                )
    return list(found.values())


def _answer(doc, place: forms.FormField, number: int, totals: set[int]) -> Answer:
    owner = forms.field_object(doc, place.xref)
    boxes = place.kind in (CHECK, RADIO)
    codes: tuple[str, ...] = ()
    choices = place.choices
    if boxes:
        choices = (place.on,) if place.on else ()
        codes = (_option_text(doc, place),) if place.on else ()
    elif choices:
        codes = _codes(doc, place)
    return Answer(
        page=number,
        name=place.name,
        kind=place.kind,
        value=place.value,
        empty=_default(doc, place, choices, codes),
        label=place.label,
        choices=choices,
        codes=codes,
        read_only=place.read_only,
        calculated=place.calculated,
        total=owner in totals,
        password=place.password,
        multiline=place.multiline,
        several=place.several,
        editable=place.editable,
        max_length=place.max_length,
        format=place.format,
    )


def _object(doc, xref: int, key: str):
    import pymupdf
    from pymupdf import mupdf

    pdf = pymupdf._as_pdf_document(doc)
    return mupdf.pdf_dict_get_inheritable(mupdf.pdf_load_object(pdf, xref), mupdf.pdf_new_name(key))


def _texts(value) -> list[str]:
    """A value of the PDF as texts: one, or those of an array."""
    from pymupdf import mupdf

    if mupdf.pdf_is_array(value):
        return [
            text
            for i in range(mupdf.pdf_array_len(value))
            for text in _texts(mupdf.pdf_array_get(value, i))[:1]
        ]
    if mupdf.pdf_is_name(value):
        return [mupdf.pdf_to_name(value)]
    if mupdf.pdf_is_string(value):
        return [mupdf.pdf_to_text_string(value)]
    return []


def _codes(doc, place: forms.FormField) -> tuple[str, ...]:
    """The code of each choice of a list (its name when it has none)."""
    codes = _texts(_object(doc, place.xref, "Opt"))
    return tuple(codes) if len(codes) == len(place.choices) else place.choices


def _option_text(doc, place: forms.FormField) -> str:
    """What a box or an option stands for, when the form says it apart (/Opt:
    options whose "on" names are only "0", "1"…); "" if it does not."""
    texts = _texts(_object(doc, place.xref, "Opt"))
    if not texts:
        return ""
    if place.on.isdigit() and int(place.on) < len(texts):
        return texts[int(place.on)]
    return ""


def _default(doc, place: forms.FormField, choices, codes) -> str:
    """The value the form gives the field for a new start (/DV)."""
    values = _texts(_object(doc, place.xref, "DV"))
    if place.kind in (CHECK, RADIO):
        name = forms.raw_name(values[0]) if values else ""
        return name if name and name == place.on else ""
    if place.kind in (COMBO, LIST):
        names = dict(zip(codes, choices, strict=False))
        named = [names.get(value, value) for value in values if value]
        if place.kind == COMBO:
            return named[0] if named and (named[0] in choices or place.editable) else ""
        return "\n".join(name for name in named if name in choices)
    return values[0] if values else ""


def filled(answers: Iterable[Answer]) -> list[Answer]:
    """Those with something in them."""
    return [answer for answer in answers if answer.value and not answer.password]


# ---- emptying it ----------------------------------------------------------------


def emptying(answers: Iterable[Answer]) -> FillFields | None:
    """The change that empties the form (None: there is nothing to empty).
    What cannot be changed stays, but a total this program cannot work out
    is emptied too, or it would say what the form no longer adds up to."""
    fills = tuple(
        FillField(answer.page, answer.name, answer.kind, answer.value, answer.empty)
        for answer in answers
        if answer.value != answer.empty
        and not answer.calculated
        and (answer.total or not answer.read_only)
    )
    return FillFields(fills) if fills else None


# ---- bringing data in ------------------------------------------------------------


def read_value(answer: Answer, values: tuple[str, ...], coded: bool = False) -> str | None:
    """The value a field takes for what a file says, or None if it cannot."""
    value = values[0] if values else ""
    if answer.kind in (CHECK, RADIO):
        return _read_box(answer, value)
    if answer.kind in (COMBO, LIST):
        if not any(part.strip() for part in values):
            return ""
        if answer.kind == LIST:
            return _read_list(answer, values, coded)
        choice = _read_choice(answer, value, coded)
        return value.strip() if choice is None and answer.editable else choice
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    if not answer.multiline:
        value = " ".join(value.split("\n"))
    plain = re.fullmatch(r"\s*-?(\d+\.?\d*|\.\d+)\s*", value)
    if coded and plain and isinstance(answer.format, form_calc.NumberFormat):
        # An FDF has the plain amount ("1234.5"), not the one people write.
        return value.strip()
    if answer.format is not None and value.strip():
        return form_calc.typed_value(answer.format, value)
    return value


def _read_box(answer: Answer, value: str) -> str | None:
    value = value.strip()
    if not value or value == "Off":
        return ""
    raw = forms.raw_name(value)
    if raw in answer.choices:
        return raw
    if value in answer.codes:
        return answer.choices[answer.codes.index(value)]
    words = [forms.shown_name(on) for on in answer.choices]
    if len(answer.choices) == 1:
        on = series.ticked(value, words[0])
        no = series.key(value) in ("no", "n", "0", "false", "falso", "off", "")
        return answer.choices[0] if on else "" if no else None
    for names in (answer.codes, words):
        named = series._choice(value, names)
        if named:
            return answer.choices[names.index(named)]
    if series.ticked(value):
        yes = series._choice("si", tuple(words))
        return answer.choices[words.index(yes)] if yes else None
    return None


def _read_choice(answer: Answer, value: str, coded: bool) -> str | None:
    ways = [answer.choices, answer.codes]
    if coded:  # the codes are what it has
        ways.reverse()
    for names in ways:
        if value in names:
            return answer.choices[names.index(value)]
    for names in ways:
        named = series._choice(value, names)
        if named is not None and series.key(value):
            return answer.choices[names.index(named)]
    return None


def _read_list(answer: Answer, values: tuple[str, ...], coded: bool) -> str | None:
    if len(values) == 1:
        whole = _read_choice(answer, values[0], coded)
        if whole is not None:
            return whole
        values = tuple(re.split(r"[;\n]", values[0]))
    taken = [_read_choice(answer, value, coded) for value in values if value.strip()]
    if any(choice is None for choice in taken) or (len(taken) > 1 and not answer.several):
        return None
    # In the order of the list, once each.
    return "\n".join(choice for choice in answer.choices if choice in taken)


def bring(answers: Iterable[Answer], data: Data) -> Outcome:
    """What putting ``data`` in the form would do. In a table an empty cell
    leaves its field as it is; an FDF says which fields are to be empty."""
    answers = list(answers)
    places = _places(answers)
    fills: list[FillField] = []
    unknown, problems = [], []
    same = 0
    seen: set[str] = set()
    for name, values in data.values:
        answer = _place(places, name)
        if answer is None:
            if any(values):
                unknown.append(name)
            continue
        if answer.name in seen or (not data.coded and not any(v.strip() for v in values)):
            continue
        seen.add(answer.name)
        if answer.calculated or answer.password:
            continue  # worked out again from the others; never in a file of ours
        value = read_value(answer, values, data.coded)
        shown = "; ".join(values)
        if value is None:
            boxes = answer.kind != TEXT
            problems.append((NOT_A_CHOICE if boxes else NOT_VALID, answer.title, shown))
        elif value == answer.value:
            same += 1
        elif answer.read_only and not answer.total:
            problems.append((LOCKED, answer.title, shown))
        elif answer.max_length and len(value) > answer.max_length:
            problems.append((TOO_LONG, answer.title, shown))
        else:
            fills.append(FillField(answer.page, answer.name, answer.kind, answer.value, value))
    order = FillFields(tuple(fills)) if fills else None
    return Outcome(order, len(fills), same, tuple(unknown), tuple(problems))


def _places(answers: list[Answer]) -> dict[str, Answer]:
    """How each field can be called: by its name, or, when only one is called
    so, by its name without capitals and signs, its last part or its label."""
    exact = {answer.name: answer for answer in answers}
    loose: dict[str, set[str]] = {}
    for way in (
        lambda answer: answer.name,
        lambda answer: answer.name.rsplit(".", 1)[-1],
        lambda answer: answer.label,
    ):
        for answer in answers:
            wanted = series.key(way(answer))
            if wanted:
                loose.setdefault(wanted, set()).add(answer.name)
    for wanted, names in loose.items():
        if len(names) == 1:
            exact.setdefault(f"\0{wanted}", exact[next(iter(names))])
    return exact


def _place(places: dict[str, Answer], name: str) -> Answer | None:
    # «Teléfono (2)» is a second column «Teléfono» (``series`` tells them apart
    # so), or a field with that name.
    plain = re.sub(r" \(\d+\)$", "", name)
    found = places.get(name) or places.get(f"\0{series.key(name)}")
    return found or places.get(plain)


# ---- files: writing -----------------------------------------------------------------


def write(answers: Iterable[Answer], path: Path, title: str = "", delimiter: str = ";") -> int:
    """Write the data of the form to a file, by the end of its name. Returns
    how many fields have something. ``title``: the name of the PDF, which an
    FDF says. Raises ``saving.SaveError`` if it cannot be written."""
    answers = [answer for answer in answers if not answer.password]
    kind = Path(path).suffix.lower()
    if kind == XLSX:
        made = _book(answers)
    elif kind == FDF:
        made = _fdf(answers, title)
    elif kind == XFDF:
        made = _xfdf(answers, title)
    else:
        made = _csv(answers, delimiter)
    _put(Path(path), made)
    return len(filled(answers))


def _put(target: Path, data: bytes) -> None:
    """The whole file or none: it is written next to its place first."""
    from app.core import disk, saving

    temp = disk.beside(target, ".tmp")
    try:
        try:
            temp.write_bytes(data)
        except OSError as error:
            raise saving.SaveError(saving._kind_of(error, target), str(error)) from error
        saving.put_in_place(temp, target)
    except saving.SaveError:
        saving._discard(temp)
        raise


def table_text(answer: Answer) -> str:
    """What a field has, as people write it in a table."""
    if answer.kind in (CHECK, RADIO):
        if len(answer.choices) <= 1:
            return "Sí" if answer.value else "No"
        return forms.shown_name(answer.value)
    if answer.kind == LIST:
        return "; ".join(forms.choices_in(answer.value))
    value = form_calc.editing_text(answer.format, answer.value)
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _csv(answers: list[Answer], delimiter: str) -> bytes:
    text = io.StringIO()
    writer = csv.writer(text, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow([answer.name for answer in answers])
    writer.writerow([table_text(answer) for answer in answers])
    return text.getvalue().encode("utf-8-sig")  # so that Excel reads the accents


def _book(answers: list[Answer]) -> bytes:
    """An Excel book. Everything goes as text: a postal code keeps its zeros,
    and what begins with «=» is not taken for a formula."""
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = "Datos"
    for column, answer in enumerate(answers, 1):
        width = 10
        for row, text in ((1, answer.name), (2, table_text(answer))):
            text = ILLEGAL_CHARACTERS_RE.sub("", text)[:32767]
            cell = sheet.cell(row, column)
            cell.value = text
            if text:
                cell.data_type = "s"
            cell.number_format = "@"
            cell.alignment = Alignment(wrap_text="\n" in text, vertical="top")
            width = max(width, *(len(line) for line in text.split("\n")))
        sheet.cell(1, column).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(column)].width = min(width + 2, 60)
    sheet.freeze_panes = "A2"
    made = io.BytesIO()
    book.save(made)
    return made.getvalue()


def _coded(answer: Answer) -> list[str]:
    """The value of a field as the PDF has it."""
    if answer.kind in (COMBO, LIST):
        codes = dict(zip(answer.choices, answer.codes, strict=False))
        taken = forms.choices_in(answer.value) if answer.kind == LIST else (answer.value,)
        return [codes.get(choice, choice) for choice in taken]
    return [answer.value]


def _tree(answers: list[Answer]) -> dict:
    """The fields by the parts of their names: {"datos": {"nombre": answer}}.
    One that would be a field and hold others too goes with its whole name."""
    tree: dict = {}
    for answer in answers:
        *above, last = answer.name.split(".")
        place = tree
        for part in above:
            inside = place.setdefault(part, {})
            if not isinstance(inside, dict):
                break
            place = inside
        else:
            if last not in place:
                place[last] = answer
                continue
        tree[answer.name] = answer
    return tree


def _pdf_text(text: str) -> bytes:
    """A text as an FDF has it, in brackets."""
    try:
        data = text.encode("ascii")
    except UnicodeEncodeError:
        data = b"\xfe\xff" + text.encode("utf-16-be")
    data = re.sub(rb"([\\()])", rb"\\\1", data)
    return b"(" + data.replace(b"\r", rb"\r").replace(b"\n", rb"\n") + b")"


def _fdf(answers: list[Answer], title: str) -> bytes:
    def value(answer: Answer) -> bytes:
        if answer.kind in (CHECK, RADIO):
            return b"/" + (answer.value or "Off").encode("ascii")
        texts = [_pdf_text(text) for text in _coded(answer)]
        return texts[0] if len(texts) == 1 else b"[" + b" ".join(texts) + b"]" if texts else b"()"

    def fields(tree: dict) -> bytes:
        made = []
        for name, inside in tree.items():
            if isinstance(inside, dict):
                rest = b"/Kids [\n" + fields(inside) + b"]"
            else:
                rest = b"/V " + value(inside)
            made.append(b"<< /T " + _pdf_text(name) + b" " + rest + b" >>\n")
        return b"".join(made)

    of = b"/F " + _pdf_text(title) + b" " if title else b""
    return (
        b"%FDF-1.2\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /FDF << "
        + of
        + b"/Fields [\n"
        + fields(_tree(answers))
        + b"] >> >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"
    )


_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _xfdf(answers: list[Answer], title: str) -> bytes:
    from xml.sax.saxutils import escape, quoteattr

    def clean(text: str) -> str:
        return _NOT_XML.sub("", text)

    def fields(tree: dict, deep: int) -> list[str]:
        made = []
        space = "  " * deep
        for name, inside in tree.items():
            made.append(f"{space}<field name={quoteattr(clean(name))}>")
            if isinstance(inside, dict):
                made += fields(inside, deep + 1)
            else:
                texts = _coded(inside) or [""]
                if inside.kind in (CHECK, RADIO):
                    texts = [forms.shown_name(inside.value) or "Off"]
                for text in texts:
                    text = escape(clean(text), {"\r": "&#13;"})
                    made.append(f"{space}  <value>{text}</value>")
            made.append(f"{space}</field>")
        return made

    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append('<xfdf xmlns="http://ns.adobe.com/xfdf/" xml:space="preserve">')
    if title:
        lines.append(f"  <f href={quoteattr(clean(title))}/>")
    lines += ["  <fields>", *fields(_tree(answers), 2), "  </fields>", "</xfdf>", ""]
    return "\n".join(lines).encode("utf-8")


# ---- files: reading -------------------------------------------------------------------


def read(path: Path) -> Data | series.Table:
    """The data of a file, known by what it holds and not by its name. A table
    with more than one row is given whole, for the user to say which
    (``from_row``). Raises ``DataError`` or ``series.TableError``."""
    path = Path(path)
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise DataError(f"{NOT_READ}: too big")
        data = path.read_bytes()
    except OSError as error:
        raise DataError(f"{NOT_READ}: {error}") from error
    start = data[:1024].lstrip(b"\xef\xbb\xbf \t\r\n")
    if start.startswith(b"%FDF"):
        return _found(parse_fdf(data))
    if start.startswith(b"%PDF"):
        return _found(_from_pdf(data))
    if start.startswith(b"<") or start[:4] in (b"\xff\xfe<\0", b"\xfe\xff\0<"):
        return _found(parse_xfdf(data))
    try:
        table = series.read_table(path)
    except csv.Error as error:
        raise DataError(f"{NOT_READ}: {error}") from error
    return table if len(table.rows) > 1 else from_row(table, 0)


def _found(data: Data) -> Data:
    if not data.values:
        raise DataError(NO_DATA)
    return data


def from_row(table: series.Table, row: int) -> Data:
    """The data of one row of a table."""
    return Data(
        tuple((name, (value,)) for name, value in zip(table.columns, table.rows[row], strict=True))
    )


def standing(table: series.Table, answers: Iterable[Answer]) -> Data | None:
    """A table written downwards, the names in the first column and the data
    in the second, if that is how it is: no name of its first row is a field,
    and some of its first column are."""
    if len(table.columns) < 2:
        return None
    places = _places(list(answers))
    if any(_place(places, name) for name in table.columns[1:]):
        return None
    rows = [table.columns, *table.rows]
    if sum(_place(places, row[0]) is not None for row in rows) < 2:
        return None
    return Data(tuple((row[0], (row[1],)) for row in rows if row[0]))


def _from_pdf(data: bytes) -> Data:
    """The data of another PDF with the same form filled in."""
    import pymupdf

    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise DataError(f"{NOT_READ}: it has a password")
            answers = read_answers(doc)
    except DataError:
        raise
    except Exception as error:
        raise DataError(f"{NOT_READ}: {error}") from error
    return Data(
        tuple(
            (answer.name, tuple(_coded(answer)) or ("",))
            for answer in answers
            if not answer.password
        ),
        coded=True,
    )


def parse_xfdf(data: bytes) -> Data:
    from xml.etree import ElementTree

    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise DataError(f"{NOT_READ}: it defines things of its own")  # no XFDF does
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, ValueError, LookupError) as error:
        raise DataError(f"{NOT_READ}: {error}") from error

    def plain(element) -> str:
        return str(element.tag).rsplit("}", 1)[-1]

    if plain(root) != "xfdf":
        raise DataError(NO_DATA)
    found: list[tuple[str, tuple[str, ...]]] = []

    def walk(element, above: str, deep: int) -> None:
        for inside in element:
            if plain(inside) != "field" or deep > MAX_DEPTH:
                continue
            name = inside.get("name") or ""
            whole = f"{above}.{name}" if above and name else above or name
            values = [part for part in inside if plain(part) == "value"]
            if not values:  # only with its letter styles: its text
                values = [part for part in inside if plain(part) == "value-richtext"]
            if values and whole:
                found.append((whole, tuple("".join(value.itertext()) for value in values)))
            walk(inside, whole, deep + 1)

    for part in root:
        if plain(part) == "fields":
            walk(part, "", 0)
    return Data(tuple(found), coded=True)


# An FDF is written like a PDF, with objects and a few of its kinds of value.


@dataclass(frozen=True)
class _Name:
    text: str  # as written


@dataclass(frozen=True)
class _Ref:
    number: int


@dataclass
class _Stream:
    about: dict = field(default_factory=dict)
    data: bytes = b""


class _Word(bytes):
    """A word that is not a value: ``obj``, ``endobj``, ``R``…"""


_SPACE = b" \t\r\n\f\0"
_ENDS = b"()<>[]{}/%" + _SPACE
_CLOSE_LIST, _CLOSE_DICT = _Word(b"]"), _Word(b">>")
_ESCAPES = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}


class _Reader:
    """Reads the values of an FDF one after another."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.at = 0

    def objects(self) -> dict[int, object]:
        """Every object, and the trailer as number 0."""
        found: dict[int, object] = {}
        held: list = []  # the last values seen
        while (value := self.value()) is not None:
            word = isinstance(value, _Word)
            if word and value == b"obj" and len(held) >= 2 and isinstance(held[-2], int):
                number, inside = held[-2], self.value()
                before = self.at
                after = self.value() if isinstance(inside, dict) else None
                if isinstance(after, _Word) and after == b"stream":
                    inside = self._stream(inside)
                else:
                    self.at = before
                found[number] = inside
                held.clear()
            elif word and value == b"trailer":
                inside = self.value()
                if isinstance(inside, dict):
                    found[0] = inside
            else:
                held = [*held[-1:], value]
        return found

    def _skip(self) -> None:
        data = self.data
        while self.at < len(data):
            if data[self.at] in _SPACE:
                self.at += 1
            elif data[self.at] == ord("%"):
                while self.at < len(data) and data[self.at] not in b"\r\n":
                    self.at += 1
            else:
                return

    def value(self, deep: int = 0):
        """The next value or word; None at the end."""
        self._skip()
        data, at = self.data, self.at
        if at >= len(data):
            return None
        if deep > MAX_DEPTH * 3:
            raise DataError(f"{NOT_READ}: too deep")
        if data.startswith(b"<<", at):
            self.at += 2
            return self._dict(deep)
        if data.startswith(b">>", at):
            self.at += 2
            return _CLOSE_DICT
        byte = data[at : at + 1]
        if byte == b"(":
            return self._text()
        if byte == b"<":
            end = data.find(b">", at)
            end = len(data) if end < 0 else end
            digits = re.sub(rb"[^0-9A-Fa-f]", b"", data[at + 1 : end]).decode()
            self.at = end + 1
            return bytes.fromhex(digits + "0" * (len(digits) % 2))
        if byte == b"[":
            self.at += 1
            return self._list(deep)
        if byte == b"/":
            self.at += 1
            return _Name(self._word().decode("latin-1"))
        if byte in (b"]", b")", b"{", b"}", b">"):
            self.at += 1
            return _CLOSE_LIST if byte == b"]" else _Word(byte)
        word = self._word()
        if re.fullmatch(rb"[+-]?\d+", word) and len(word) < 20:
            return int(word)
        return _Word(word)

    def _word(self) -> bytes:
        start = self.at
        while self.at < len(self.data) and self.data[self.at] not in _ENDS:
            self.at += 1
        return self.data[start : self.at]

    def _list(self, deep: int, close: bytes = _CLOSE_LIST) -> list:
        found: list = []
        while (value := self.value(deep + 1)) is not None and value is not close:
            if isinstance(value, _Word) and value == b"R" and len(found) >= 2:
                found[-2:] = [_Ref(found[-2]) if isinstance(found[-2], int) else None]
            else:
                found.append(value)
        return found

    def _dict(self, deep: int) -> dict:
        items = self._list(deep, _CLOSE_DICT)
        found: dict = {}
        while items:
            key = items.pop(0)
            if isinstance(key, _Name) and items:
                found[key.text] = items.pop(0)
        return found

    def _text(self) -> bytes:
        data, made, deep = self.data, bytearray(), 0
        self.at += 1
        while self.at < len(data):
            byte = data[self.at]
            self.at += 1
            if byte == ord("\\") and self.at < len(data):
                digits = re.match(rb"[0-7]{1,3}", data[self.at : self.at + 3])
                if digits:
                    made.append(int(digits[0], 8) & 255)
                    self.at += len(digits[0])
                    continue
                byte = data[self.at]
                self.at += 1
                if byte in b"\r\n":  # the line goes on
                    if byte == 13 and data[self.at : self.at + 1] == b"\n":
                        self.at += 1
                    continue
                made.append(_ESCAPES.get(byte, byte))
                continue
            if byte == ord("("):
                deep += 1
            elif byte == ord(")"):
                if not deep:
                    break
                deep -= 1
            made.append(byte)
        return bytes(made)

    def _stream(self, about: dict) -> _Stream:
        data = self.data
        self.at += 2 if data.startswith(b"\r\n", self.at) else 1
        length = about.get("Length")
        known = isinstance(length, int) and 0 <= length <= len(data) - self.at
        end = self.at + length if known else data.find(b"endstream", self.at)
        end = len(data) if end < 0 else end
        found, self.at = data[self.at : end], end
        return _Stream(about, found)


def _decoded(data: bytes, encoding: str) -> str:
    """A text of an FDF: Unicode if it says so, or the letters of PDF."""
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be", "replace")
    if data.startswith(b"\xff\xfe"):
        return data[2:].decode("utf-16-le", "replace")
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "replace")
    named = {"utf-8": "utf-8", "utf_8": "utf-8", "Shift-JIS": "cp932", "GBK": "gbk"}
    if encoding in named:
        return data.decode(named[encoding], "replace")
    return "".join(_PDF_LETTERS.get(byte, chr(byte)) for byte in data)


# Where the letters of PDF (PDFDocEncoding) are not those of Latin-1.
_PDF_LETTERS = dict(
    zip(
        range(0x80, 0x9F),
        "•†‡…—–ƒ⁄‹›−‰„“”‘’‚™ﬁﬂŁŒŠŸŽıłœšž",
        strict=True,
    )
) | {0xA0: "€"}


def parse_fdf(data: bytes) -> Data:
    objects = _Reader(data).objects()

    def solved(value, turns: int = 0):
        while isinstance(value, _Ref) and turns < MAX_DEPTH:
            value, turns = objects.get(value.number), turns + 1
        return value

    def inside(holder, key: str):
        return solved(holder.get(key)) if isinstance(holder, dict) else None

    fdf = inside(inside(objects.get(0), "Root"), "FDF")
    if not isinstance(fdf, dict):  # without its trailer: the object that has it
        holders = (inside(value, "FDF") for value in objects.values())
        fdf = next((found for found in holders if isinstance(found, dict)), None)
    if fdf is None:
        raise DataError(NO_DATA)
    encoding = inside(fdf, "Encoding")
    encoding = encoding.text if isinstance(encoding, _Name) else ""
    found: list[tuple[str, tuple[str, ...]]] = []

    def text(value) -> str | None:
        value = solved(value)
        if isinstance(value, _Name):
            return forms.shown_name(value.text)
        if isinstance(value, _Stream):
            packed = solved(value.about.get("Filter"))
            packed = packed[0] if isinstance(packed, list) and len(packed) == 1 else packed
            if packed is None:
                return _decoded(value.data, encoding)
            if packed == _Name("FlateDecode"):
                try:
                    unpacked = zlib.decompressobj().decompress(value.data, MAX_FILE_BYTES)
                except zlib.error:
                    return None
                return _decoded(unpacked, encoding)
            return None
        if isinstance(value, _Word):
            return None if value == b"null" else value.decode("latin-1")
        if isinstance(value, bytes):
            return _decoded(value, encoding)
        return str(value) if isinstance(value, int) else None

    def walk(fields, above: str, deep: int) -> None:
        if not isinstance(fields, list) or deep > MAX_DEPTH:
            return
        for one in map(solved, fields):
            if not isinstance(one, dict):
                continue
            name = text(one.get("T")) or ""
            whole = f"{above}.{name}" if above and name else above or name
            value = solved(one.get("V"))
            values = value if isinstance(value, list) else [value]
            texts = tuple(t for t in map(text, values) if t is not None)
            if whole and "V" in one and (texts or value == []):
                found.append((whole, texts or ("",)))
            walk(solved(one.get("Kids")), whole, deep + 1)

    walk(inside(fdf, "Fields"), "", 0)
    return Data(tuple(found), coded=True)
