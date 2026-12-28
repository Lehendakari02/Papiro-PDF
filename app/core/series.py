"""Filling a document in series («Rellenar en serie», task O.10).

A form or a letter, and a table (a list of clients, of workers…): one PDF
for each row of the table, with the data of that row in its place, like the
mail merge of Word ("combinar correspondencia").

Where the data goes:

- **Form fields**: each field takes the column chosen for it. Columns whose
  name is the name (or the description) of a field are chosen at the start.
  Check boxes are ticked by «sí», «x», «1»…; options and lists take the
  choice whose name or code is written.
- **Marks in the text**: ``{Nombre}`` written in the document (a letter made
  in Word and saved as PDF, or a text written with «Escribir») becomes the
  value of the column «Nombre» (capitals and accents do not count). The
  marks of Word's mail merge, ``«Nombre»``, count too when a column has that
  name. In the text of the document the value is written the way «Corregir
  texto» does it, with the font of the document; in a text box of this
  program, by changing its text.

The table is an Excel book (``.xlsx``, its first sheet, read with openpyxl:
values as Excel shows them, results of formulas included) or a CSV file the
way Excel writes it («Guardar como → CSV»): in Spain with «;» between columns
and the letters of Windows, or UTF-8.

Every copy is a new file; the document itself does not change. A row whose
copy cannot be made right (a value that does not fit in its line) is left
out and said, and the rest are made.
"""

import contextlib
import csv
import io
import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.core.combine import CombineError, Source, _open, _write, free_name, safe_name
from app.core.page_orders import copy_pages
from app.core.text import normalize_for_search

MAX_TABLE_BYTES = 20_000_000
MAX_ROWS = 5000
MAX_MARK = 60  # letters of a column name in a mark

# Kinds of place for the data.
FIELD = "campo"
MARK = "marca"

# Why a table cannot be used: the message of ``TableError``.
NOT_READ = "series:not_read"
EMPTY = "series:empty"  # nothing in it
NO_ROWS = "series:no_rows"  # only the names of the columns
TOO_BIG = "series:too_big"
OLD_FORMAT = "series:old_format"  # an old Excel book (.xls) or a LibreOffice one (.ods)

# What people write to tick a box.
YES = {
    "si",
    "s",
    "x",
    "1",
    "true",
    "verdadero",
    "yes",
    "y",
    "on",
    "✓",
    "✔",
    "☑",
    "marcado",
    "marcada",
    "activado",
    "ok",
}

_BRACES = re.compile(rf"\{{\s*([^{{}}\n]{{1,{MAX_MARK}}}?)\s*\}}")
_QUOTES = re.compile(rf"«\s*([^«»\n]{{1,{MAX_MARK}}}?)\s*»")


class TableError(CombineError):
    """The table cannot be read (the message says why: one of the codes above)."""


class SeriesError(CombineError):
    """The copies cannot be made."""


def key(text: str) -> str:
    """A name ready to compare: no capitals, accents, spaces or signs
    («Razón social» and «razon_social» are the same; «ñ» is still «ñ»)."""
    return re.sub(r"[^0-9a-zñ]+", "", normalize_for_search(text))


# ---- the table ---------------------------------------------------------------


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]  # each as long as ``columns``
    name: str = ""  # of the file
    numbers: tuple[int, ...] = ()  # of each row in the table, as Excel counts them

    def number(self, row: int) -> int:
        """The number a row has in the table (the names of the columns are row 1)."""
        return self.numbers[row] if row < len(self.numbers) else row + 2

    def column(self, name: str) -> int | None:
        wanted = key(name)
        return next((i for i, column in enumerate(self.columns) if key(column) == wanted), None)


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")  # Excel «Texto Unicode»
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # Excel in Spain


def _delimiter(text: str) -> str:
    """The sign between columns: the one the first line has most of, outside
    quotes (« ; » in Spain, «,» elsewhere, a tab when copied from a sheet)."""
    first = next((line for line in text.splitlines() if line.strip()), "")
    outside = re.sub(r'"[^"]*"', "", first)
    counts = {sign: outside.count(sign) for sign in (";", ",", "\t", "|")}
    best = max(counts, key=lambda sign: counts[sign])
    return best if counts[best] else ";"


def parse_table(text: str, name: str = "") -> Table:
    """A table from the text of a CSV file. The first row has the names of
    the columns; empty rows are left out."""
    text = text.lstrip("﻿")
    lines = text.splitlines()
    delimiter = None
    if lines and re.fullmatch(r"\s*sep=(.)\s*", lines[0]):  # Excel's own hint
        delimiter = lines[0].strip()[4]
        text = "\n".join(lines[1:])
    delimiter = delimiter or _delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return _table([[cell.strip() for cell in row] for row in reader], name)


def _table(rows: list[list[str]], name: str) -> Table:
    """A table from its rows of text; the first has the names of the columns."""
    counted = [(number, row) for number, row in enumerate(rows, 1) if any(row)]
    if not counted:
        raise TableError(EMPTY)
    header, rows = counted[0][1], [row for _number, row in counted[1:]]
    numbers = tuple(number for number, _row in counted[1:])
    if not rows:
        raise TableError(NO_ROWS)
    if len(rows) > MAX_ROWS:
        raise TableError(f"{TOO_BIG}: more than {MAX_ROWS} rows")
    width = max(len(header), *(len(row) for row in rows))
    columns: list[str] = []
    seen: set[str] = set()
    for index in range(width):
        title = header[index] if index < len(header) else ""
        title = title or f"Columna {index + 1}"
        unique, number = title, 2
        while key(unique) in seen:
            unique = f"{title} ({number})"
            number += 1
        seen.add(key(unique))
        columns.append(unique)
    full = tuple(tuple(row + [""] * (width - len(row))) for row in rows)
    return Table(tuple(columns), full, name, numbers)


def read_table(path: Path) -> Table:
    """The table of a CSV file or an Excel book (by what it holds, not by
    the end of its name)."""
    path = Path(path)
    if path.suffix.lower() in (".xls", ".ods", ".xlsb"):
        raise TableError(OLD_FORMAT)
    try:
        if path.stat().st_size > MAX_TABLE_BYTES:
            raise TableError(f"{TOO_BIG}: the file is too big")
        data = path.read_bytes()
    except OSError as error:
        raise TableError(f"{NOT_READ}: {error}") from error
    if data.startswith(b"PK\x03\x04"):  # a zip: an Excel book
        return read_book(io.BytesIO(data), path.name)
    if data.startswith(b"\xd0\xcf\x11\xe0"):  # an old Excel book with another name
        raise TableError(OLD_FORMAT)
    return parse_table(_decode(data), path.name)


def read_book(data, name: str = "") -> Table:
    """The table of the first sheet of an Excel book (``.xlsx``), with its
    values written as Excel shows them in Spain."""
    try:
        import openpyxl
    except ImportError as error:  # pragma: no cover - it is always installed
        raise TableError(f"{NOT_READ}: {error}") from error
    try:
        book = openpyxl.load_workbook(data, read_only=True, data_only=True)
    except Exception as error:  # damaged, with a password, not a book…
        raise TableError(f"{NOT_READ}: {error}") from error
    try:
        sheet = book.worksheets[0] if book.worksheets else None
        if sheet is None:
            raise TableError(EMPTY)
        # Rows only as long as what they hold: a sheet that says it reaches
        # column XFD (a cell typed far away) would give 16,384 cells a row.
        sheet.reset_dimensions()
        rows: list[list[str]] = []
        held = 0  # rows with something in them
        for cells in sheet.iter_rows():
            row = [cell_text(cell.value, getattr(cell, "number_format", "")) for cell in cells]
            while row and not row[-1]:
                row.pop()
            rows.append(row)
            held += any(row)
            if held > MAX_ROWS + 1:
                raise TableError(f"{TOO_BIG}: more than {MAX_ROWS} rows")
    finally:
        book.close()
    title = sheet.title if len(book.sheetnames) > 1 else ""
    return _table(rows, f"{name} ({title})" if title else name)


_MONTHS = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def _day(value, shape: str) -> str:
    """A date as its cell shows it: «31/12/2026», or «31 de diciembre de
    2026» in a cell with the long date."""
    if "mmmm" in shape.lower():
        return f"{value.day} de {_MONTHS[value.month - 1]} de {value.year}"
    return value.strftime("%d/%m/%Y")


def _with_money(text: str, shape: str) -> str:
    """The amount with the sign of money its cell shows, on its side."""
    plain = re.sub(r"\[\$([^\-\]]*)[^\]]*\]", r"\1", shape.split(";")[0])
    sign = re.search("[€£$]", plain)
    if sign is None:
        return text
    digits = re.search(r"[0#]", plain)
    if digits is not None and sign.start() < digits.start():
        return f"-{sign.group(0)}{text[1:]}" if text.startswith("-") else sign.group(0) + text
    return f"{text} {sign.group(0)}"


def cell_text(value, shape: str = "") -> str:
    """A value of a cell as Excel shows it in Spain: «1234,5», «1.234,50 €»,
    «21%», «31/12/2026», «Sí»."""
    import datetime
    from decimal import Decimal

    if value is None:
        return ""
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, datetime.datetime):
        if value.time() == datetime.time(0):
            return _day(value, shape or "")
        return value.strftime("%d/%m/%Y %H:%M")
    if isinstance(value, datetime.date):
        return _day(value, shape or "")
    if isinstance(value, datetime.time):
        return value.strftime("%H:%M")
    if isinstance(value, int | float):
        shape = shape or ""
        zeros = re.fullmatch(r"0+", shape.strip())
        if zeros and float(value).is_integer() and value >= 0:
            # A postal code or a number with its zeros in front («08001»):
            # Excel keeps 8001 and shows it with the zeros its format asks for.
            return str(int(value)).zfill(len(zeros.group(0)))
        if "%" in shape:
            value = value * 100
        decimals = re.search(r"0[.,](0+)", shape)
        grouped = "#,#" in shape  # «1.234»: with a dot every three digits
        if decimals or grouped:
            places = len(decimals.group(1)) if decimals else 0
            text = f"{Decimal(repr(value)):{',' if grouped else ''}.{places}f}"
            text = text.replace(",", " ")
        elif float(value).is_integer() and abs(value) < 1e15:
            text = str(int(value))
        else:
            text = f"{value:.12g}"
        text = text.replace(".", ",").replace(" ", ".")
        return text + "%" if "%" in shape else _with_money(text, shape)
    return str(value).strip()


# ---- the document ---------------------------------------------------------------


@dataclass(frozen=True)
class Place:
    """Where a column can go: a form field or a mark in the text."""

    kind: str  # FIELD or MARK
    name: str  # of the field («datos.nombre») or of the mark («Nombre»)
    field_kind: str = ""  # for a field: one of forms.KINDS
    label: str = ""  # the description the form gives
    choices: tuple[str, ...] = ()  # of a list, or the "on" names of options
    page: int = 0  # the first where it is

    @property
    def id(self) -> str:
        return f"{self.kind}:{self.name}"

    @property
    def shown_name(self) -> str:
        if self.kind == MARK:
            return "{" + self.name + "}"
        return self.label or self.name.rsplit(".", 1)[-1] or self.name


@dataclass(frozen=True)
class Template:
    places: tuple[Place, ...]
    pages: int
    signed: bool = False
    xfa: str = ""  # "", "hybrid" or "dynamic"
    quoted: tuple[str, ...] = ()  # «…» found in the text: marks if a column has the name


def _text_marks(doc) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    """Marks ``{…}`` and words between «» of the text and of the text boxes,
    with the first page of each (in order, once)."""
    from app.core.notes import TEXT_BOX, page_notes

    braces: dict[str, tuple[str, int]] = {}
    quotes: dict[str, tuple[str, int]] = {}
    for number in range(doc.page_count):
        texts = [doc[number].get_text("text")]
        with contextlib.suppress(Exception):
            texts += [note.text for note in page_notes(doc, number) if note.kind == TEXT_BOX]
        for text in texts:
            for match in _BRACES.finditer(text):
                braces.setdefault(key(match.group(1)), (match.group(1), number))
            for match in _QUOTES.finditer(text):
                quotes.setdefault(key(match.group(1)), (match.group(1), number))
    return [v for k, v in braces.items() if k], [v for k, v in quotes.items() if k]


def look(source: Source) -> Template:
    """The places of a document where data can go."""
    from app.core import forms
    from app.core.save_checks import has_signed_field
    from app.core.xfa import XfaKind, xfa_kind

    doc = _open(source)
    try:
        kind = xfa_kind(doc)
        places: list[Place] = []
        seen: set[str] = set()
        for number in range(doc.page_count):
            for item in forms.page_fields(doc, number):
                if item.read_only or item.calculated or item.password or not item.name:
                    continue
                if item.name in seen:
                    continue
                seen.add(item.name)
                choices = item.choices
                if item.kind in (forms.RADIO, forms.CHECK):
                    choices = tuple(
                        other.on
                        for page in range(doc.page_count)
                        for other in forms.page_fields(doc, page)
                        if other.name == item.name and other.on
                    )
                places.append(
                    Place(
                        FIELD,
                        item.name,
                        item.kind,
                        item.label,
                        tuple(dict.fromkeys(choices)),
                        number,
                    )
                )
        braces, quotes = _text_marks(doc)
        places += [Place(MARK, name, page=page) for name, page in braces]
        return Template(
            tuple(places),
            doc.page_count,
            signed=_signed(doc, has_signed_field),
            xfa={XfaKind.HYBRID: "hybrid", XfaKind.DYNAMIC: "dynamic"}.get(kind, ""),
            quoted=tuple(name for name, _page in quotes),
        )
    finally:
        doc.close()


def _signed(doc, has_signed_field) -> bool:
    try:
        return doc.get_sigflags() > 0 and bool(has_signed_field(doc))
    except Exception:
        return False


def with_columns(template: Template, table: Table) -> Template:
    """The template with the words between «» that are the name of a column
    as marks too (Word's mail merge writes them so)."""
    names = {key(place.name) for place in template.places if place.kind == MARK}
    extra = [
        Place(MARK, name)
        for name in template.quoted
        if table.column(name) is not None and key(name) not in names
    ]
    return Template(
        template.places + tuple(extra),
        template.pages,
        template.signed,
        template.xfa,
        template.quoted,
    )


def guess(template: Template, table: Table) -> dict[str, int]:
    """The column chosen at the start for each place (by its id): the one
    with its name, or the name of its last part, or its description."""
    chosen: dict[str, int] = {}
    for place in template.places:
        names = [place.name]
        if place.kind == FIELD:
            names += [place.name.rsplit(".", 1)[-1], place.label]
        for name in names:
            column = table.column(name) if name else None
            if column is not None:
                chosen[place.id] = column
                break
    return chosen


def name_column(table: Table) -> int:
    """The column that names each copy at the start: a name, a company…"""
    wanted_names = (
        "nombre completo",
        "nombre y apellidos",
        "razon social",
        "nombre",
        "cliente",
        "empresa",
        "apellidos",
        "titular",
    )
    for wanted in wanted_names:
        column = table.column(wanted)
        if column is not None:
            return column
    return 0


# ---- the work ---------------------------------------------------------------------


@dataclass(frozen=True)
class Plan:
    """What to do: which column goes to each place, where the copies go and
    how they are named."""

    places: tuple[Place, ...]
    columns: tuple[int, ...]  # for each place; -1: nothing
    folder: str
    stem: str  # of the names: «{stem} - {value}.pdf»
    name_column: int = 0
    flatten: bool = False
    together: bool = False  # also one PDF with all of them, to print
    rows: tuple[int, ...] | None = None  # which rows; None: all

    def as_text(self, table: Table) -> str:
        data = asdict(self)
        data["table"] = {
            "columns": list(table.columns),
            "rows": [list(r) for r in table.rows],
            "numbers": list(table.numbers),
        }
        return json.dumps(data, ensure_ascii=False)

    @classmethod
    def from_text(cls, text: str) -> tuple["Plan", Table]:
        data = json.loads(text)
        stored = data.pop("table")
        table = Table(
            tuple(stored["columns"]),
            tuple(tuple(row) for row in stored["rows"]),
            "",
            tuple(stored["numbers"]),
        )
        data["places"] = tuple(
            Place(**{**place, "choices": tuple(place["choices"])}) for place in data["places"]
        )
        data["columns"] = tuple(data["columns"])
        if data.get("rows") is not None:
            data["rows"] = tuple(data["rows"])
        return cls(**data), table


@dataclass(frozen=True)
class Problem:
    row: int  # in the table, from 0 (the names of the columns are not a row)
    label: str  # the value that names the row
    what: str  # NOT_FITTING, NOT_A_CHOICE, NOT_WRITTEN
    place: str = ""  # shown name of the place
    value: str = ""


NOT_FITTING = "no_cabe"  # left out: the value does not fit where the mark is
NOT_A_CHOICE = "no_es_opcion"  # written, but the list has no such choice: left empty
NOT_A_NUMBER = "no_es_numero"  # written as it is in a field for amounts or dates
NOT_WRITTEN = "no_escrito"  # left out: the copy could not be written


@dataclass
class Report:
    written: list[Path] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    together: Path | None = None
    left_out: int = 0  # rows without a copy

    @property
    def folder(self) -> Path | None:
        return self.written[0].parent if self.written else None


def file_names(table: Table, plan: Plan) -> list[str]:
    """The name of the copy of each row chosen: «Carta - Ana García.pdf»,
    «Carta - fila 3.pdf» (its number in the table) without a value; repeated ones get «(2)»."""
    names: list[str] = []
    taken: set[str] = set()
    for index in _rows(table, plan):
        value = ""
        if 0 <= plan.name_column < len(table.columns):
            value = safe_name(table.rows[index][plan.name_column])
        middle = value or f"fila {table.number(index)}"
        name = f"{plan.stem} - {middle}.pdf" if plan.stem else f"{middle}.pdf"
        unique, number = name, 2
        while unique.lower() in taken:
            unique = name[:-4] + f" ({number}).pdf"
            number += 1
        taken.add(unique.lower())
        names.append(unique)
    return names


def _rows(table: Table, plan: Plan) -> list[int]:
    if plan.rows is None:
        return list(range(len(table.rows)))
    return [row for row in plan.rows if 0 <= row < len(table.rows)]


def chosen_rows(table: Table, text: str) -> tuple[int, ...] | None:
    """The rows asked for as «2-10, 15», with the numbers Excel gives them;
    None (all) for an empty text. Raises ``PageRangeError``."""
    from app.core.printing import PageRangeError, parse_pages

    if not text.strip():
        return None
    where = {table.number(row): row for row in range(len(table.rows))}
    asked = parse_pages(text, max(where))
    rows = tuple(where[number + 1] for number in asked if number + 1 in where)
    if not rows:  # only the names of the columns, or empty rows
        raise PageRangeError(PageRangeError.OUT_OF_RANGE, text.strip())
    return rows


def ticked(value: str, on: str = "") -> bool:
    plain = key(value) or value.strip()
    return plain in YES or (bool(on) and plain == key(on))


def _choice(value: str, choices: tuple[str, ...]) -> str | None:
    wanted = key(value)
    return next((choice for choice in choices if key(choice) == wanted), None)


def fill(
    source: Source,
    table: Table,
    plan: Plan,
    progress: Callable[[int, int], None] | None = None,
) -> Report:
    """Write the copies. ``progress(done, total)`` after each one."""
    import pymupdf

    folder = Path(plan.folder)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise SeriesError(f"the folder cannot be made: {error}") from error
    doc = _open(source)
    try:
        if _xfa_dynamic(doc):
            raise SeriesError("a dynamic XFA form")
        base = doc.tobytes(garbage=1)
    finally:
        doc.close()
    if Path(source.path).resolve().parent == folder.resolve():
        own = Path(source.path).name.lower()
    else:
        own = ""
    report = Report()
    rows = _rows(table, plan)
    names = file_names(table, plan)
    together = pymupdf.open() if plan.together else None
    try:
        for done, (index, name) in enumerate(zip(rows, names, strict=True)):
            values = table.rows[index]
            label = values[plan.name_column] if 0 <= plan.name_column < len(values) else ""
            label = label or f"fila {table.number(index)}"
            copy = pymupdf.open("pdf", base)
            try:
                problems = _fill_one(copy, plan, values)
                for problem in problems:
                    report.problems.append(Problem(index, label, *problem))
                if any(problem[0] == NOT_FITTING for problem in problems):
                    report.left_out += 1
                    continue
                if name.lower() == own:
                    name = name[:-4] + " (copia).pdf"
                target = free_name(folder / name)
                if plan.flatten:
                    _fix(copy)
                try:
                    _write(copy, target)
                except CombineError:
                    report.problems.append(Problem(index, label, NOT_WRITTEN))
                    report.left_out += 1
                    continue
                report.written.append(target)
                if together is not None:
                    if not plan.flatten:
                        _fix(copy)  # one name per field in the whole PDF
                    copy_pages(copy, together)
            finally:
                copy.close()
                if progress is not None:
                    progress(done + 1, len(rows))
        if together is not None and together.page_count:
            target = free_name(folder / f"{plan.stem or 'Todos'} - todos.pdf")
            _write(together, target)
            report.together = target
    finally:
        if together is not None:
            together.close()
    return report


def _xfa_dynamic(doc) -> bool:
    from app.core.xfa import XfaKind, xfa_kind

    return xfa_kind(doc) == XfaKind.DYNAMIC


def _fix(doc) -> None:
    """The values become part of the page (as «Preparar para enviar» does)."""
    from app.core.prepare_send import Options, _flatten

    _flatten(doc, Options(flatten_form=True, flatten_annotations=True, hidden_data=False))


def _fill_one(doc, plan: Plan, values: tuple[str, ...]) -> list[tuple]:
    """Put a row in a copy. The problems as (what, place, value)."""
    problems: list[tuple] = []
    marks: dict[str, str] = {}
    fields: dict[str, tuple[Place, str]] = {}
    for place, column in zip(plan.places, plan.columns, strict=True):
        value = values[column] if 0 <= column < len(values) else ""
        if column < 0 and place.kind == FIELD:
            continue  # a field nobody chose a column for stays as it is
        if place.kind == MARK:
            marks[place.name] = value
        else:
            fields[place.name] = (place, value)
    if marks:
        problems += _put_marks(doc, marks)
    if fields:
        problems += _put_fields(doc, fields)
    catalog = doc.pdf_catalog()
    if doc.xref_get_key(catalog, "AcroForm/XFA")[0] != "null":
        # A hybrid form: Adobe would show its XFA copy of the data, the old one.
        doc.xref_set_key(catalog, "AcroForm/XFA", "null")
    return problems


def _put_marks(doc, marks: dict[str, str]) -> list[tuple]:
    from app.core import notes, text_edit
    from app.core.commands import CommandError

    problems: list[tuple] = []
    wanted = {key(name): value for name, value in marks.items()}

    def replaced(text: str) -> str:
        def swap(match: re.Match) -> str:
            found = key(match.group(1))
            return wanted[found] if found in wanted else match.group(0)

        return _QUOTES.sub(swap, _BRACES.sub(swap, text))

    for number in range(doc.page_count):
        page = doc[number]
        # Text boxes and notes: their text changes.
        for note in notes.page_notes(doc, number):
            new = replaced(note.text)
            if new == note.text:
                continue
            try:
                if note.foreign is None:
                    notes.changed(note, text=new).apply(doc)
                else:
                    annotation = _annotation(doc[number], note.foreign.xrefs[0])
                    if annotation is not None:
                        annotation.set_info(content=new)
                        annotation.update()
            except Exception:
                problems.append((NOT_FITTING, note.text[:40], new[:40]))
        # The text of the page: each mark, as «Corregir texto» does.
        page = doc[number]
        text = page.get_text("text")
        found = [m.group(0) for regex in (_BRACES, _QUOTES) for m in regex.finditer(text)]
        for mark in dict.fromkeys(found):
            inner = mark[1:-1]
            if key(inner) not in wanted:
                continue
            value = wanted[key(inner)]
            for _attempt in range(50):  # each place it is written, once
                page = doc[number]
                hits = page.search_for(mark)
                if not hits:
                    break
                hit = hits[0]
                shown = (hit * page.rotation_matrix).normalize()
                order = text_edit.change_text(
                    number, [(shown.x0, shown.y0, shown.x1, shown.y1)], mark, value or " "
                )
                try:
                    order.prepared(doc).apply(doc)
                except CommandError:
                    problems.append((NOT_FITTING, mark, value))
                    break
    return problems


def _annotation(page, xref: int):
    for annotation in page.annots() or ():
        if annotation.xref == xref:
            return annotation
    return None


def _put_fields(doc, fields: dict[str, tuple[Place, str]]) -> list[tuple]:
    from app.core import form_data, forms

    problems: list[tuple] = []
    written: dict[str, tuple[str, str]] = {}
    answers = {answer.name: answer for answer in form_data.read_answers(doc)}
    for name, (place, value) in fields.items():
        answer = answers.get(name)
        if answer is None:
            continue
        found = form_data.read_value(answer, (value,))
        if found is None:
            text = answer.kind == forms.TEXT
            problems.append((NOT_A_NUMBER if text else NOT_A_CHOICE, place.shown_name, value))
            found = value if text else ""
        written[name] = (answer.kind, found)
    if written:
        forms.put_values(doc, written)
    return problems
