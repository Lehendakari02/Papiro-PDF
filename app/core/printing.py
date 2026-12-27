"""The arithmetic of printing: which pages, and where each one goes on the paper.

Nothing here talks to a printer; the interface does that. Kept apart so it can
be tested on its own.
"""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum

# Pages are drawn for the printer at most this sharp. More only makes the job
# slower and heavier without anything the eye can tell on paper.
MAX_PRINT_DPI = 300
MIN_PRINT_DPI = 150


class Scaling(Enum):
    """The value is what is stored in the settings file."""

    FIT = "ajustar"  # as big as the paper allows, whole page visible
    SHRINK = "encoger"  # the size the document says, smaller only if it does not fit
    ACTUAL = "real"  # the size the document says, even if something is cut off
    PERCENT = "porcentaje"  # so many per cent of that size

    @classmethod
    def from_setting(cls, value: object) -> "Scaling":
        return next((scaling for scaling in cls if scaling.value == value), cls.FIT)


class PaperWay(Enum):
    """How the paper goes. The value is what is stored in the settings file."""

    AUTO = "automatica"  # as each page is
    UPRIGHT = "vertical"
    SIDEWAYS = "horizontal"

    @classmethod
    def from_setting(cls, value: object) -> "PaperWay":
        return next((way for way in cls if way.value == value), cls.AUTO)


MIN_PERCENT, MAX_PERCENT = 10, 400


class PageRangeError(ValueError):
    """What was typed in "Páginas" cannot be understood. ``reason`` says why."""

    EMPTY = "empty"
    NOT_UNDERSTOOD = "not understood"
    OUT_OF_RANGE = "out of range"

    def __init__(self, reason: str, piece: str = "") -> None:
        super().__init__(f"{reason}: {piece!r}")
        self.reason = reason
        self.piece = piece


_PIECE = re.compile(r"^(\d*)\s*(?:(-)\s*(\d*))?$")


def parse_pages(text: str, page_count: int) -> list[int]:
    """Turn "1-3, 7, 10-" into page numbers counting from 0, in the order asked.

    "10-" means from page 10 to the end and "-3" from the first to page 3. A
    page asked for twice is printed once. Raises ``PageRangeError``.
    """
    pages: list[int] = []
    pieces = [
        piece.strip() for piece in re.split(r"[,;]", text.replace("–", "-").replace("—", "-"))
    ]
    pieces = [piece for piece in pieces if piece]
    if not pieces:
        raise PageRangeError(PageRangeError.EMPTY)
    for piece in pieces:
        match = _PIECE.match(piece)
        if match is None or not (match.group(1) or match.group(3)):
            raise PageRangeError(PageRangeError.NOT_UNDERSTOOD, piece)
        first_text, dash, last_text = match.groups()
        first = int(first_text) if first_text else 1
        last = (int(last_text) if last_text else page_count) if dash else first
        if not (1 <= first <= page_count and 1 <= last <= page_count):
            raise PageRangeError(PageRangeError.OUT_OF_RANGE, piece)
        step = 1 if last >= first else -1
        for number in range(first, last + step, step):
            if number - 1 not in pages:
                pages.append(number - 1)
    return pages


def print_zoom(printer_dpi: float) -> float:
    """How much to enlarge a page (72 points per inch) when drawing it for a printer."""
    return min(max(printer_dpi, MIN_PRINT_DPI), MAX_PRINT_DPI) / 72


def is_landscape(width: float, height: float) -> bool:
    return width > height


def placement(
    page_width: float,
    page_height: float,
    area_width: float,
    area_height: float,
    scaling: Scaling,
    percent: float = 100,
) -> tuple[float, float, float, float]:
    """Where a page goes inside the printable area: (left, top, width, height).

    All sizes in the same unit, the page at its real size. The page is centred.
    Fitting never enlarges a page more than the paper allows and never deforms it.
    """
    if page_width <= 0 or page_height <= 0:
        return 0.0, 0.0, 0.0, 0.0
    factor = 1.0
    if scaling in (Scaling.FIT, Scaling.SHRINK):
        factor = min(area_width / page_width, area_height / page_height)
        if scaling is Scaling.SHRINK:
            factor = min(factor, 1.0)
    elif scaling is Scaling.PERCENT:
        factor = percent / 100
    width, height = page_width * factor, page_height * factor
    return (area_width - width) / 2, (area_height - height) / 2, width, height


# ---- which pages, and how many on each sheet (task R.3f) ---------------------


class Subset(Enum):
    """«Solo las impares» / «Solo las pares», by the page's number (as Acrobat)."""

    ALL = "todas"
    ODD = "impares"
    EVEN = "pares"

    @classmethod
    def from_setting(cls, value: object) -> "Subset":
        return next((subset for subset in cls if subset.value == value), cls.ALL)


PER_SHEET = (1, 2, 4, 6, 9, 16)  # pages on one side of the paper, as Acrobat offers
BOOKLET = "folleto"  # a folded booklet: 2 pages a side, in the order of the fold
POSTER = "poster"  # the other way round: one page over several sheets, to glue together


def choose_pages(pages: list[int], subset: Subset = Subset.ALL, reverse: bool = False) -> list[int]:
    """The pages that go to the printer, in the order they go."""
    if subset is Subset.ODD:
        pages = [page for page in pages if page % 2 == 0]  # page 1, 3, 5… counting from 1
    elif subset is Subset.EVEN:
        pages = [page for page in pages if page % 2 == 1]
    return list(reversed(pages)) if reverse else list(pages)


def booklet_order(pages: list[int]) -> list[int | None]:
    """The pages of a booklet as they go on the sides of the paper, two a side.

    Folded in the middle and stapled, the sheets read in order. The count is
    made up to a multiple of four with blank pages (``None``) at the end, as
    Acrobat does. Side 1 holds the last page and the first, side 2 the second
    and the one before the last, and so on.
    """
    padded: list[int | None] = list(pages)
    while len(padded) % 4:
        padded.append(None)
    count = len(padded)
    order: list[int | None] = []
    for sheet in range(count // 4):
        front, back = 2 * sheet, 2 * sheet + 1
        order += [padded[count - 1 - front], padded[front]]
        order += [padded[back], padded[count - 1 - back]]
    return order


def sheets(pages: list[int], per_sheet: int | str = 1) -> list[list[int | None]]:
    """The pages of each side of paper, left to right and top to bottom."""
    if per_sheet == BOOKLET:
        order = booklet_order(pages)
        return [order[at : at + 2] for at in range(0, len(order), 2)]
    size = max(1, int(per_sheet))
    return [list(pages[at : at + size]) for at in range(0, len(pages), size)]


def pick_sides(
    sides: list[list[int | None]], subset: Subset = Subset.ALL, reverse: bool = False
) -> list[list[int | None]]:
    """Only the front sides (1st, 3rd…: ``Subset.ODD``) or the back ones, and in
    reverse: a booklet on a printer that cannot print both sides is printed
    the fronts first, the paper turned over, then the backs."""
    if subset is Subset.ODD:
        sides = sides[0::2]
    elif subset is Subset.EVEN:
        sides = sides[1::2]
    return list(reversed(sides)) if reverse else list(sides)


def grid(per_sheet: int | str, sheet_landscape: bool) -> tuple[int, int]:
    """Columns and rows of pages on a side of paper."""
    if per_sheet == BOOKLET:
        per_sheet = 2
    columns, rows = {
        1: (1, 1),
        2: (2, 1),
        4: (2, 2),
        6: (3, 2),
        9: (3, 3),
        16: (4, 4),
    }.get(int(per_sheet), (1, 1))
    return (columns, rows) if sheet_landscape or columns == rows else (rows, columns)


def sheet_landscape(per_sheet: int | str, page_width: float, page_height: float) -> bool:
    """How the paper goes: 2 and 6 upright pages fit best on paper turned
    sideways (and the other way round); 4, 9 and 16 the way the pages are."""
    upright = page_height >= page_width
    if per_sheet == BOOKLET or int(per_sheet) in (2, 6):
        return upright
    return not upright


CELL_GAP = 0.03  # of the smaller side of the paper, between pages on one side


def cells(
    per_sheet: int | str, area_width: float, area_height: float
) -> list[tuple[float, float, float, float]]:
    """The box of each page on a side of paper: (left, top, width, height),
    left to right and top to bottom. A booklet has no gap: the fold is the
    middle."""
    columns, rows = grid(per_sheet, area_width > area_height)
    gap = 0.0 if per_sheet == BOOKLET or columns * rows == 1 else CELL_GAP
    gap *= min(area_width, area_height)
    width = (area_width - gap * (columns - 1)) / columns
    height = (area_height - gap * (rows - 1)) / rows
    return [
        (column * (width + gap), row * (height + gap), width, height)
        for row in range(rows)
        for column in range(columns)
    ]


@dataclass(frozen=True)
class Layout:
    """How the pages go on the paper, for whoever prints it and for whoever
    shows it before (the same sums, so that they cannot differ)."""

    per_sheet: int | str = 1
    scaling: Scaling = Scaling.FIT
    percent: float = 100
    way: PaperWay = PaperWay.AUTO
    frame: bool = False  # a thin line round each page, with several on a side

    def sideways(self, page_width: float, page_height: float) -> bool:
        """Whether the paper goes on its side for a page of this size."""
        if self.per_sheet == BOOKLET:
            return sheet_landscape(BOOKLET, page_width, page_height)  # the fold decides
        if self.way is not PaperWay.AUTO:
            return self.way is PaperWay.SIDEWAYS
        return sheet_landscape(self.per_sheet, page_width, page_height)

    def boxes(
        self,
        side: list[int | None],
        size_of: Callable[[int], tuple[float, float]],
        area_width: float,
        area_height: float,
    ) -> list[tuple[int, tuple[float, float, float, float]]]:
        """Each page of a side of paper with its place in the printable area:
        (left, top, width, height), in points."""
        found = []
        parts = cells(self.per_sheet, area_width, area_height)
        for slot, page in enumerate(side[: len(parts)]):
            if page is None:
                continue  # a blank page of a booklet
            box_left, box_top, box_width, box_height = parts[slot]
            alone = self.per_sheet == 1
            left, top, width, height = placement(
                *size_of(page),
                box_width,
                box_height,
                self.scaling if alone else Scaling.FIT,
                self.percent,
            )
            if self.per_sheet == BOOKLET:  # against the fold, as in a bound book
                left = box_width - width if slot == 0 else 0
            found.append((page, (box_left + left, box_top + top, width, height)))
        return found


# ---- a poster: one page over several sheets (task V.12) ------------------------

POINTS_PER_MM = 72 / 25.4
POSTER_EDGE_MM = 6.0  # round the drawing, for the cutting marks and the name of the sheet
MAX_OVERLAP_MM = 50.0
MAX_POSTER_SHEETS = 400  # of one page: more is surely a mistake with the size
_HAIR = 0.02  # points: a sheet is not added for less than this


class PosterSize(Enum):
    """How big the poster is. The value is what is stored in the settings file."""

    SHEETS = "hojas"  # as big as it fits in so many sheets
    ACTUAL = "real"  # the size the document says
    WIDTH = "ancho"  # so many centimetres wide
    PERCENT = "porcentaje"

    @classmethod
    def from_setting(cls, value: object) -> "PosterSize":
        return next((size for size in cls if size.value == value), cls.SHEETS)


@dataclass(frozen=True)
class Poster:
    """What was asked for. Only the numbers of its ``size`` count."""

    size: PosterSize = PosterSize.SHEETS
    columns: int = 2
    rows: int = 2
    width_cm: float = 60.0
    percent: int = 200
    overlap_mm: float = 10.0  # what each sheet repeats of the one before it
    marks: bool = True  # where to cut and glue, and which sheet it is


@dataclass(frozen=True)
class PosterSheet:
    """One sheet of a poster. ``left``… ``bottom`` are the piece of the page it
    carries, in points of the page."""

    column: int
    row: int
    left: float
    top: float
    right: float
    bottom: float


@dataclass(frozen=True)
class PosterPlan:
    """How one page is shared out. In points of the paper unless said."""

    landscape: bool  # the paper, sideways
    scale: float  # 1.0: the size the document says
    columns: int
    rows: int
    edge: float  # from the printable area to the drawing
    cell_width: float  # what a sheet can carry
    cell_height: float
    overlap: float
    width: float  # of the whole poster
    height: float
    sheets: tuple[PosterSheet, ...]


def _sheets_needed(length: float, cell: float, overlap: float) -> int:
    if length <= cell + _HAIR:
        return 1
    return math.ceil((length - overlap - _HAIR) / (cell - overlap))


def plan_poster(
    page_width: float,
    page_height: float,
    upright: tuple[float, float],
    sideways: tuple[float, float],
    poster: Poster,
) -> PosterPlan:
    """Share a page out over several sheets.

    ``upright`` and ``sideways`` are the printable width and height of the
    paper each way: the one that makes the poster bigger, or needs fewer
    sheets, is chosen. The drawing starts at the top left of the first sheet,
    so that only the last ones have paper left over. Every sheet but the first
    of its row (or column) starts with what the one before it ends with: that
    is where they are glued. A sheet with nothing on it is not printed.
    """
    page_width, page_height = max(page_width, 1.0), max(page_height, 1.0)
    edge = POSTER_EDGE_MM * POINTS_PER_MM if poster.marks else 0.0
    best: PosterPlan | None = None
    # With the same result, the paper goes the way the page is.
    ways = [(False, upright), (True, sideways)]
    if is_landscape(page_width, page_height):
        ways.reverse()
    for landscape, area in ways:
        cell_width = max(area[0] - 2 * edge, 36.0)
        cell_height = max(area[1] - 2 * edge, 36.0)
        overlap = min(max(poster.overlap_mm, 0.0) * POINTS_PER_MM, min(cell_width, cell_height) / 2)
        if poster.size is PosterSize.SHEETS:
            across = cell_width * poster.columns - overlap * (poster.columns - 1)
            down = cell_height * poster.rows - overlap * (poster.rows - 1)
            scale = min(across / page_width, down / page_height)
        elif poster.size is PosterSize.WIDTH:
            scale = poster.width_cm * 10 * POINTS_PER_MM / page_width
        elif poster.size is PosterSize.PERCENT:
            scale = poster.percent / 100
        else:
            scale = 1.0
        width, height = page_width * scale, page_height * scale
        columns = _sheets_needed(width, cell_width, overlap)
        rows = _sheets_needed(height, cell_height, overlap)
        plan = PosterPlan(
            landscape,
            scale,
            columns,
            rows,
            edge,
            cell_width,
            cell_height,
            overlap,
            width,
            height,
            (),
        )
        if best is None:
            best = plan
        elif poster.size is PosterSize.SHEETS:
            best = plan if plan.scale > best.scale * 1.001 else best
        elif columns * rows < best.columns * best.rows:
            best = plan
    return _with_sheets(best, page_width, page_height)


def _with_sheets(plan: PosterPlan, page_width: float, page_height: float) -> PosterPlan:
    if plan.columns * plan.rows > MAX_POSTER_SHEETS:
        return plan  # too many to print: whoever asked sees it in the numbers
    across, down = plan.cell_width - plan.overlap, plan.cell_height - plan.overlap
    found = []
    for row in range(plan.rows):
        for column in range(plan.columns):
            left, top = column * across / plan.scale, row * down / plan.scale
            right = min(page_width, left + plan.cell_width / plan.scale)
            bottom = min(page_height, top + plan.cell_height / plan.scale)
            found.append(PosterSheet(column, row, left, top, right, bottom))
    return replace(plan, sheets=tuple(found))


def poster_lines(plan: PosterPlan, sheet: PosterSheet) -> list[tuple[float, float, float, float]]:
    """The cutting marks of a sheet, outside the drawing: lines (x0, y0, x1, y1)
    from the corner of its printable area, in points.

    The long ones, at the corners, say where to cut. The short ones, where the
    edge of the next sheet goes when it is glued on top.
    """
    left = top = plan.edge
    right = left + (sheet.right - sheet.left) * plan.scale
    bottom = top + (sheet.bottom - sheet.top) * plan.scale
    long, short, gap = plan.edge * 0.8, plan.edge * 0.45, plan.edge * 0.1
    lines = []

    def across(x: float, length: float) -> None:  # upright marks above and below
        lines.append((x, top - gap - length, x, top - gap))
        lines.append((x, bottom + gap, x, bottom + gap + length))

    def down(y: float, length: float) -> None:
        lines.append((left - gap - length, y, left - gap, y))
        lines.append((right + gap, y, right + gap + length, y))

    for x in (left, right):
        across(x, long)
    for y in (top, bottom):
        down(y, long)
    if sheet.column < plan.columns - 1:
        across(left + plan.cell_width - plan.overlap, short)
    if sheet.row < plan.rows - 1:
        down(top + plan.cell_height - plan.overlap, short)
    return lines
