"""«Pasar tablas a Excel»: the tables of a PDF as an Excel book (.xlsx).

Two kinds of tables are found: the ones drawn with lines (as «Pasar a Word»
finds them) and the ones with only their columns lined up, as most bank
statements and price lists. Each table goes to a sheet of its own; one that
goes on in the next page stays in one sheet, with its headings once.

What looks like a number, an amount, a percentage or a date is written as
such, so that Excel can add it up; what only looks like one (a code with
zeros in front, an account number) stays as text, whole. «1.234» is one
thousand and something or one and a bit depending on the country: it is
decided by the rest of the numbers of the document.
"""

import re
import statistics
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.core import i18n, page_dress
from app.core.combine import CombineError, Source, _open, free_name
from app.core.export import ExportError, Progress, _check, _replace
from app.core.word_export import (
    LIST_START,
    RUNNING_SHARE,
    Line,
    Para,
    Table,
    _cell_items,
    _find_running,
    _lines,
    _Marks,
    _merge_justified,
    _rows,
    _running_key,
    _split_runs_at,
    _tables,
    _with_written,
)

FEWEST_ROWS = 3  # of a table without lines
MOST_WIDTH = 60  # letters of an Excel column
SAME_EDGE = 12  # points two pieces of a table may differ from page to page
NARROWEST_GUTTER = 5  # points between two columns of a table without lines
PROSE = 32  # letters: a piece as long as this is text in columns, not a table


class NoTables(CombineError):
    """There is nothing like a table in those pages. ``empty``: the ones
    without text (scanned and not recognised)."""

    def __init__(self, empty: list[int]) -> None:
        super().__init__("no tables found")
        self.empty = empty


@dataclass
class Box:
    """One cell: from row ``r0`` to ``r1`` and column ``c0`` to ``c1`` (not included)."""

    r0: int
    r1: int
    c0: int
    c1: int
    text: str
    bold: bool = False
    fill: str = ""


@dataclass
class Grid:
    """One table, with where its columns end in the page."""

    pages: list[int]
    rows: int
    edges: list[float]
    boxes: list[Box] = field(default_factory=list)
    ruled: bool = True

    @property
    def columns(self) -> int:
        return len(self.edges) - 1

    def row(self, number: int) -> list[tuple]:
        return [(b.c0, b.c1, b.text) for b in self.boxes if b.r0 == number and b.r1 == number + 1]


# ---- numbers and dates -------------------------------------------------------

_MONEY = r"(?:€|\$|£|¥|EUR|USD|GBP|euros?)"
_NUMBER = re.compile(
    rf"^(?P<open>\()?\s*(?P<sign>[-−–+])?\s*(?P<before>{_MONEY})?\s*(?P<sign2>[-−–])?\s*"
    rf"(?P<digits>\d[\d.,'’   ]*)\s*(?P<after>{_MONEY}|%)?\s*(?P<late>[-−])?\s*(?P<close>\))?$",
    re.IGNORECASE,
)
_DATE = re.compile(r"^(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})$")
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
MONEY_SIGNS = {"eur": "€", "euro": "€", "euros": "€", "usd": "$", "gbp": "£"}


@dataclass(frozen=True)
class Habits:
    """How the document writes its numbers and dates."""

    decimal: str = ","  # "," or "."
    day_first: bool | None = True  # None: cannot be told, dates stay as text


def habits_of(texts) -> Habits:
    """Find out from everything written in the tables. In doubt, what is usual
    in the language of the program."""
    comma = point = day = month = 0
    for text in texts:
        for word in re.findall(r"\d[\d.,/-]*\d", text):
            if re.search(r"\.\d{3},\d+$", word) or re.fullmatch(r"\d+,(\d{1,2}|\d{4,})", word):
                comma += 1
            elif re.search(r",\d{3}\.\d+$", word) or re.fullmatch(r"\d+\.(\d{1,2}|\d{4,})", word):
                point += 1
            date = _DATE.match(word)
            if date:
                day += int(date[1]) > 12
                month += int(date[3]) > 12
    english = i18n.language() == "en"
    usual = "." if english else ","
    decimal = usual if comma == point else "," if comma > point else "."
    unsaid = None if english and decimal == "." else True
    return Habits(decimal, day >= month if day or month else unsaid)


# A phone number as they are written in Spain, not six hundred million.
_PHONE = re.compile(r"[6-9]\d{2}[ \u00a0]\d{3}[ \u00a0]\d{3}")


def _plain_number(digits: str, decimal: str) -> tuple[float | int, int, bool] | None:
    """The value, how many decimals it was written with, and whether it had
    its thousands apart. None: not a number (a code, a phone, a section)."""
    digits = digits.strip()
    other = "." if decimal == "," else ","
    joined = re.sub(r"(?<=\d)[ '’  ](?=\d{3}(?!\d))", other, digits)
    for point in (decimal, other):
        apart = re.escape("," if point == "." else ".")
        match = re.fullmatch(
            rf"(\d{{1,3}}(?:{apart}\d{{3}})+|\d+)(?:{re.escape(point)}(\d+))?", joined
        )
        if match:
            break
    else:
        return None
    if point == other and not match[2]:
        return None
    whole = re.sub(r"\D", "", match[1])
    if len(whole) > 1 and whole.startswith("0"):
        return None  # a code: its zeros matter
    if len(whole) + len(match[2] or "") > 15:
        return None  # Excel would round it
    decimals = len(match[2] or "")
    value = float(f"{whole}.{match[2]}") if decimals else int(whole)
    return value, decimals, len(whole) != len(match[1])


def value_of(text: str, habits: Habits) -> tuple[object, str]:
    """What goes in the cell for ``text`` and its Excel format ("" for text)."""
    said = " ".join(text.split())
    date = _DATE.match(said)
    if date and habits.day_first is not None:
        first, second, year = int(date[1]), int(date[3]), int(date[4])
        year += 0 if len(date[4]) == 4 else (2000 if year < 70 else 1900)
        day, month = (first, second) if habits.day_first else (second, first)
        return _date(year, month, day, text, "dd/mm/yyyy" if habits.day_first else "mm/dd/yyyy")
    if iso := _ISO_DATE.match(said):
        return _date(int(iso[1]), int(iso[2]), int(iso[3]), text, "yyyy-mm-dd")
    if _PHONE.fullmatch(said):
        return text, ""
    match = _NUMBER.match(said)
    if not match or bool(match["open"]) != bool(match["close"]):
        return text, ""
    read = _plain_number(match["digits"], habits.decimal)
    if read is None:
        return text, ""
    value, decimals, apart = read
    signs = [match["sign"], match["sign2"], match["late"]]
    if match["open"] or any(sign and sign != "+" for sign in signs):
        value = -value
    zeros = "." + "0" * decimals if decimals else ""
    money = match["before"] or match["after"]
    if money == "%":
        return value / 100, f"0{zeros}%"
    if money:
        sign = MONEY_SIGNS.get(money.lower(), money)
        shape = f"#,##0{zeros}"
        return value, f'"{sign}"{shape}' if match["before"] else f'{shape} "{sign}"'
    return value, f"#,##0{zeros}" if apart else (f"0{zeros}" if decimals else "0")


def _date(year: int, month: int, day: int, text: str, shape: str) -> tuple[object, str]:
    try:
        when = datetime(year, month, day)
    except ValueError:
        return text, ""
    return (when, shape) if year >= 1901 else (text, "")  # Excel begins in 1900


_ANY = Habits()


def _is_figure(text: str) -> bool:
    return value_of(text, _ANY)[1] != "" or value_of(text, Habits("."))[1] != ""


# ---- tables drawn with lines -------------------------------------------------


def _text_of(items) -> tuple[str, bool]:
    paras = [item for item in items if isinstance(item, Para)]
    text = "\n".join(" ".join(para.text.split()) for para in paras)
    return text.strip(), bool(paras) and all(para.bold for para in paras)


def _ruled_grid(table: Table, lines: list[Line], page: int) -> Grid | None:
    """A table with lines. A row of its drawing may hold many rows of the
    table (only its columns are drawn): they are told apart by the figures."""
    xs, ys = table.edges
    _cell_items(table, lines, [])
    grid = Grid([page], 0, list(xs))
    for r in range(len(ys) - 1):
        cells = [cell for cell in table.cells if cell.r0 == r]
        alone = all(cell.r1 == r + 1 for cell in table.cells if cell.r0 <= r < cell.r1)
        apart = _inner_rows(cells, lines, xs, ys) if alone else None
        if apart:
            for texts in apart:
                for cell, (text, bold) in zip(cells, texts, strict=True):
                    grid.boxes.append(
                        Box(grid.rows, grid.rows + 1, cell.c0, cell.c1, text, bold, cell.fill)
                    )
                grid.rows += 1
            continue
        for cell in cells:
            text, bold = _text_of(cell.items)
            last = grid.rows + cell.r1 - cell.r0
            grid.boxes.append(Box(grid.rows, last, cell.c0, cell.c1, text, bold, cell.fill))
        grid.rows += 1
    return grid if any(box.text for box in grid.boxes) else None


def _inner_rows(cells, lines: list[Line], xs, ys) -> list[list[tuple[str, bool]]] | None:
    """The rows inside one drawn row, or None if it is only one: a column with
    a figure on each line says where each row starts."""
    held = []
    for cell in cells:
        inside = [
            line
            for line in lines
            if xs[cell.c0] - 1 <= (line.x0 + line.x1) / 2 <= xs[cell.c1] + 1
            and ys[cell.r0] - 1 <= (line.y0 + line.y1) / 2 <= ys[cell.r1] + 1
        ]
        held.append(_rows(inside))
    figures = [
        rows
        for rows in held
        if len(rows) >= 2 and all(_is_figure(_said(row).split("\n")[0]) for row in rows)
    ]
    if not figures:
        return None
    guide = max(figures, key=len)
    if sum(1 for rows in held if len(rows) >= len(guide)) < 2:
        return None  # nothing beside those figures: one cell with several
    starts = [min(line.y0 for line in row) for row in guide]
    found = [[[] for _cell in cells] for _start in starts]
    for column, rows in enumerate(held):
        for row in rows:
            middle = statistics.mean((line.y0 + line.y1) / 2 for line in row)
            place = max(0, sum(1 for start in starts if start <= middle) - 1)
            found[place][column].append(row)
    return [
        [
            (
                " ".join(_said(row) for row in rows),
                bool(rows) and all(line.bold for row in rows for line in row),
            )
            for rows in columns
        ]
        for columns in found
    ]


def _said(row: list[Line]) -> str:
    return " ".join(" ".join(line.text.split()) for line in row)


# ---- tables without lines ----------------------------------------------------


def _loose_grids(lines: list[Line], page: int) -> list[Grid]:
    """Tables with only their columns lined up."""
    found = []
    group: list[list[Line]] = []
    rows = _rows([line for line in lines if line.text.strip()])
    for row in [*rows, None]:
        if row is not None and group:
            previous = group[-1]
            height = max(line.y1 - line.y0 for line in previous)
            gap = min(line.y0 for line in row) - max(line.y1 for line in previous)
            near = gap <= 1.8 * height
        else:
            near = row is not None
        if row is not None and near and (len(row) > 1 or (group and _within(row[0], group))):
            group.append(row)
            continue
        grid = _loose_grid(group, page)
        if grid is not None:
            found.append(grid)
        group = [row] if row is not None and len(row) > 1 else []
    return found


def _within(line: Line, group: list[list[Line]]) -> bool:
    """A piece alone in its row goes with the table if it lies in one of its
    columns (a cell of two lines, or a row with only its first cell)."""
    previous = max(group[-3:], key=len)
    right = max(piece.x1 for piece in previous)
    others = sum(1 for piece in previous if piece.x0 < line.x1 and line.x0 < piece.x1)
    return others <= 1 and line.x1 <= right + 2


def _loose_grid(group: list[list[Line]], page: int) -> Grid | None:
    while group and len(group[-1]) == 1:
        group = group[:-1]
    full = [row for row in group if len(row) > 1]
    if len(full) < FEWEST_ROWS:
        return None
    edges = _gutters(full)
    if len(edges) < 3:
        return None
    grid = Grid([page], 0, edges, ruled=False)
    for row in group:
        cells: dict[int, list[Line]] = {}
        for line in row:
            middle = (line.x0 + line.x1) / 2
            column = max(0, sum(1 for edge in edges[1:-1] if middle > edge))
            cells.setdefault(column, []).append(line)
        if len(cells) == 1 and grid.rows and 0 not in cells:
            ((column, pieces),) = cells.items()  # the second line of a cell
            above = [b for b in grid.boxes if b.r0 == grid.rows - 1 and b.c0 == column]
            if above and not _is_figure(_said(pieces)):
                above[0].text += " " + _said(pieces)
                continue
        for column, pieces in sorted(cells.items()):
            bold = all(line.bold for line in pieces)
            grid.boxes.append(
                Box(grid.rows, grid.rows + 1, column, column + 1, _said(pieces), bold)
            )
        grid.rows += 1
    return grid if _looks_like_a_table(grid) else None


def _gutters(rows: list[list[Line]]) -> list[float]:
    """Where the columns are parted: the stripes that (nearly) no row crosses.
    Returns the edges of the columns, from the left one to the right one."""
    left = min(line.x0 for row in rows for line in row)
    right = max(line.x1 for row in rows for line in row)
    crossed = [0] * (int(right - left) + 2)
    for row in rows:
        spots = {
            spot for line in row for spot in range(int(line.x0 - left), int(line.x1 - left) + 1)
        }
        for spot in spots:
            crossed[spot] += 1
    allowed = len(rows) // 10  # a long title over two columns does not join them
    edges, start = [left], None
    for spot, count in enumerate(crossed):
        if count <= allowed:
            start = spot if start is None else start
        else:
            if start is not None and start > 0 and spot - start >= NARROWEST_GUTTER:
                edges.append(left + (start + spot) / 2)
            start = None
    return [*edges, right]


def _looks_like_a_table(grid: Grid) -> bool:
    """Not two columns of prose, nor a list with its numbers apart, nor an index."""
    filled = [len(grid.row(number)) for number in range(grid.rows)]
    if sum(1 for count in filled if count > 1) < max(FEWEST_ROWS, grid.rows / 2):
        return False
    columns = [[b.text for b in grid.boxes if b.c0 == c] for c in range(grid.columns)]
    figures = [sum(map(_is_figure, texts)) >= max(2, len(texts) / 2) for texts in columns]
    if all(LIST_START.match(text + " ") for text in columns[0]) and grid.columns == 2:
        return False
    if any(re.search(r"(?:[.·…_]\s?){4,}", text) for text in columns[0]):
        return False
    long = [statistics.median(map(len, texts)) > PROSE for texts in columns if texts]
    if any(figures):
        return sum(long) <= max(1, grid.columns // 2)
    return not any(long) or (grid.columns > 2 and sum(long) == 1)


# ---- a page, and all of them ---------------------------------------------------


def _upright(page):
    """The page as it is seen: a turned one is set upright (the finder of lines
    does not know about turns). Only in memory: the file is not written."""
    if page.rotation % 360:
        page.remove_rotation()
    return page


def page_grids(doc, number: int, running, annotations: bool = True) -> tuple[list[Grid], bool]:
    """The tables of a page, from top to bottom, and whether it has any text."""
    page = _upright(doc[number])
    matrix = page.rotation_matrix
    height = page.rect.height
    try:
        drawings = page_dress.drawings_of(page)
    except Exception:  # an odd page: only its text
        drawings = []
    tables = _tables(page, matrix, drawings)
    lines = _merge_justified(_lines(page, matrix, _Marks(), tables=tables))
    lines = _with_written(page, matrix, lines, annotations)
    has_text = sum(len(line.text.strip()) for line in lines) >= 3
    lines = [line for line in lines if not _repeated(line, height, running)]
    lines = _split_runs_at(lines, tables)
    placed = []
    for table in tables:
        inside = [line for line in lines if _in_table(line, table)]
        lines = [line for line in lines if not _in_table(line, table)]
        grid = _ruled_grid(table, inside, number)
        if grid is not None:
            placed.append((table.y0, grid))
    for start, stop in _between(tables, height):
        band = [line for line in lines if start <= (line.y0 + line.y1) / 2 < stop]
        for grid in _loose_grids(band, number):
            placed.append((start + 1, grid))
    return [grid for _top, grid in sorted(placed, key=lambda item: item[0])], has_text


def _between(tables: list[Table], height: float) -> list[tuple[float, float]]:
    """The stretches of the page over, between and under its tables with lines."""
    tops = sorted((table.y0, table.y1) for table in tables)
    starts = [-1.0, *(bottom for _top, bottom in tops)]
    stops = [*(top for top, _bottom in tops), height + 1]
    return list(zip(starts, stops, strict=True))


def _in_table(line: Line, table: Table) -> bool:
    x, y = (line.x0 + line.x1) / 2, (line.y0 + line.y1) / 2
    return table.x0 - 1 <= x <= table.x1 + 1 and table.y0 - 1 <= y <= table.y1 + 1


def _repeated(line: Line, height: float, running) -> bool:
    key = _running_key(line.text)
    if line.y1 < height * RUNNING_SHARE:
        return "top" + key in running.keys
    return line.y0 > height * (1 - RUNNING_SHARE) and "bottom" + key in running.keys


def _goes_on(before: Grid, after: Grid) -> bool:
    return (
        before.ruled == after.ruled
        and before.pages[-1] + 1 == after.pages[0]
        and before.columns == after.columns
        and all(
            abs(a - b) <= SAME_EDGE
            for a, b in zip(before.edges[1:-1], after.edges[1:-1], strict=True)
        )
    )


def _joined(before: Grid, after: Grid) -> None:
    """Put ``after`` under ``before``, without its headings if they are the same."""
    skip = 0
    while skip < min(after.rows, 3) and after.row(skip) and after.row(skip) == before.row(skip):
        skip += 1
    for box in after.boxes:
        if box.r0 >= skip:
            by = before.rows - skip
            before.boxes.append(
                Box(box.r0 + by, box.r1 + by, box.c0, box.c1, box.text, box.bold, box.fill)
            )
    before.rows += after.rows - skip
    before.pages += after.pages


def find_grids(
    doc, pages: list[int], annotations: bool = True, progress: Progress | None = None
) -> tuple[list[Grid], list[int]]:
    """The tables of ``pages``, those that go on from page to page in one, and
    the pages without text."""
    running = _find_running(doc, pages)
    found: list[Grid] = []
    empty: list[int] = []
    for done, number in enumerate(pages):
        _check(progress, done, len(pages) + 1)
        grids, has_text = page_grids(doc, number, running, annotations)
        if not has_text:
            empty.append(number)
        for place, grid in enumerate(grids):
            if place == 0 and found and _goes_on(found[-1], grid):
                _joined(found[-1], grid)
            else:
                found.append(grid)
    return found, empty


# ---- the book ------------------------------------------------------------------


def _sheet_name(grid: Grid, taken: set[str]) -> str:
    first, last = grid.pages[0] + 1, grid.pages[-1] + 1
    name = (
        i18n.tr("Página {0}").format(first)
        if first == last
        else i18n.tr("Páginas {0}-{1}").format(first, last)
    )[:26]
    found, number = name, 2
    while found.lower() in taken:
        found = f"{name} ({number})"
        number += 1
    taken.add(found.lower())
    return found


def _fill_sheet(sheet, grid: Grid, habits: Habits) -> None:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    thin = Side(style="thin", color="B0B0B0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    widths = [8.0] * grid.columns
    for box in grid.boxes:
        cell = sheet.cell(box.r0 + 1, box.c0 + 1)
        value, shape = value_of(box.text, habits)
        if box.text:
            cell.value = value
            if isinstance(value, str):
                cell.data_type = "s"  # «=A1» is what was written, never a formula
        if shape:
            cell.number_format = shape
        long = max((len(row) for row in box.text.split("\n")), default=0)
        cell.alignment = Alignment(
            vertical="top", wrap_text="\n" in box.text or long > MOST_WIDTH or None
        )
        if box.bold:
            cell.font = Font(bold=True)
        if box.fill:
            cell.fill = PatternFill("solid", start_color=box.fill, end_color=box.fill)
        if grid.ruled:
            for r in range(box.r0, box.r1):
                for c in range(box.c0, box.c1):
                    sheet.cell(r + 1, c + 1).border = border
        if box.r1 - box.r0 > 1 or box.c1 - box.c0 > 1:
            sheet.merge_cells(
                start_row=box.r0 + 1, end_row=box.r1, start_column=box.c0 + 1, end_column=box.c1
            )
        elif box.text:
            widths[box.c0] = max(widths[box.c0], min(MOST_WIDTH, long + 2))
    for column, width in enumerate(widths):
        sheet.column_dimensions[get_column_letter(column + 1)].width = width
    heading = [box for box in grid.boxes if box.r0 == 0 and box.text]
    if grid.rows > 2 and heading and all(b.r1 == 1 and (b.bold or b.fill) for b in heading):
        sheet.freeze_panes = "A2"


def export_excel(
    source: Source,
    pages: list[int],
    target: Path,
    annotations: bool = True,
    progress: Progress | None = None,
) -> tuple[Path, int, list[int]]:
    """The tables of ``pages`` as an Excel book in ``target`` (« (2)» added if
    it is taken). Returns the file, how many tables it has and the pages that
    had no text. Raises NoTables, ExportError or CombineError."""
    from openpyxl import Workbook

    with _open(source) as doc:
        grids, empty = find_grids(doc, pages, annotations, progress)
    if not grids:
        raise NoTables(empty)
    _check(progress, len(pages), len(pages) + 1)
    habits = habits_of(box.text for grid in grids for box in grid.boxes)
    book = Workbook()
    book.remove(book.active)
    taken: set[str] = set()
    for grid in grids:
        _fill_sheet(book.create_sheet(_sheet_name(grid, taken)), grid, habits)
    target = free_name(Path(target))
    temporary = target.with_name(f".{target.name}.tmp")
    try:
        book.save(temporary)
    except Exception as error:
        temporary.unlink(missing_ok=True)
        raise ExportError(f"{target.name} cannot be written: {error}") from error
    _replace(temporary, target)
    if progress is not None:
        progress(len(pages) + 1, len(pages) + 1)
    return target, len(grids), empty
