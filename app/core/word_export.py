"""Turning a PDF into a Word document that can be edited («Pasar a Word»,
task R.8).

Made here, without any other library: the letters, their look and their
place come from PyMuPDF, and the .docx is written by hand (as the summary
does). A converter such as pdf2docx would add OpenCV and fontTools, more
than 100 MB, to the program.

What is kept:
- paragraphs, joined again across lines (and across pages, unless asked to
  keep the pages), with their alignment, indents and spacing;
- the look of the letters: font, size, bold, italics, colour, superscripts,
  web links, and (if asked) the user's highlights, underlines and
  strikeouts, and their texts on the page;
- headings (bigger or bold short lines) as Word headings, so Word's
  navigation pane shows the outline;
- tables drawn with lines, with joined cells and coloured cells;
- rows laid out with gaps (a form, an invoice without lines) with tab stops;
- two columns, as Word columns;
- pictures (each one only once in the file, and never stored much larger
  than shown) and drawn diagrams (as a picture);
- headers and footers repeated on the pages, once, with the page number;
- the values written in form fields.

Scanned pages without recognised text come out as their picture, and are
returned so the window can say to recognise the text first.
"""

from __future__ import annotations

import html
import re
import statistics
import zipfile
from collections import Counter
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, field, replace
from pathlib import Path

from app.core.combine import Source, _open, free_name
from app.core.export import ExportError, Progress, _check, _replace

# ---- units -----------------------------------------------------------------


def _tw(points: float) -> int:
    """Points to twentieths of a point (Word's measure for spacing)."""
    return round(points * 20)


def _emu(points: float) -> int:
    """Points to English Metric Units (Word's measure for pictures)."""
    return round(points * 12700)


SMALLEST_PICTURE = 6  # points: smaller pictures are specks or lines
PICTURE_DPI = 220  # a picture is never kept much sharper than this when shown
SCAN_DPI = 150  # a scanned page without recognised text, kept as a picture
DIAGRAM_DPI = 200
MOST_TEXT_IN_DIAGRAM = 250  # letters: a frame with more is text, not a diagram
BACKGROUND_SHARE = 0.6  # a picture under this much of a page with text is its background
RUNNING_SHARE = 0.12  # top and bottom of the page where headers and footers are
SENTENCE_END = tuple('.:;!?»"”)')
LIST_START = re.compile(
    r"^(?:[•·▪◦‣■□►✓\-–—*]\s|\(?\d{1,3}[.)º°]\s|\(?[a-zA-Z][.)]\s|[IVXLCDM]{1,6}\.\s)"
)
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")

# ---- what a page is made of ------------------------------------------------


@dataclass(frozen=True)
class Look:
    font: str
    size: float
    bold: bool = False
    italic: bool = False
    color: str = ""  # "" is black
    sup: bool = False
    sub: bool = False
    link: str = ""
    fill: str = ""  # a highlight of the user
    underline: str = ""  # its colour
    strike: bool = False


@dataclass
class Run:
    text: str
    look: Look
    x0: float = 0
    x1: float = 0


@dataclass
class Line:
    runs: list[Run]
    y0: float
    y1: float
    block: int = -1  # the block of text of the PDF it comes from
    mark_x: float | None = None  # where the bullet before it was, if it was apart

    @property
    def x0(self) -> float:
        return min(run.x0 for run in self.runs)

    @property
    def x1(self) -> float:
        return max(run.x1 for run in self.runs)

    @property
    def text(self) -> str:
        return "".join(run.text for run in self.runs)

    @property
    def size(self) -> float:
        return _main(self.runs, lambda run: round(run.look.size * 2) / 2)

    @property
    def bold(self) -> bool:
        letters = [run for run in self.runs if run.text.strip()]
        return bool(letters) and all(run.look.bold for run in letters)


@dataclass
class Para:
    runs: list[Run]
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool
    lines: int = 1
    align: str = "left"  # left, center, right, both
    left: float = 0
    first: float = 0  # first line indent (negative: hanging)
    right: float = 0
    pitch: float = 0  # distance between lines, 0 for Word's own
    tabs: tuple = ()  # (place, kind, leader) for each tab stop
    before: float = 0
    heading: int = 0
    page_break: bool = False
    can_go_on: bool = False  # last of its page or column: may go on after it
    goes_on: bool = False  # first of its page or column: may go on before it
    in_table: bool = False

    @property
    def text(self) -> str:
        return "".join(run.text for run in self.runs)


@dataclass
class Picture:
    x0: float
    y0: float
    x1: float
    y1: float
    media: str  # name in word/media
    before: float = 0
    page_break: bool = False
    align: str = "left"
    left: float = 0
    width: float = 0  # shown size in points
    height: float = 0


@dataclass
class Cell:
    r0: int
    r1: int
    c0: int
    c1: int
    items: list = field(default_factory=list)
    fill: str = ""


@dataclass
class Table:
    x0: float
    y0: float
    x1: float
    y1: float
    columns: list[float]  # widths in points
    heights: list[float]
    cells: list[Cell]
    inner_vertical: bool = True
    before: float = 0
    page_break: bool = False
    left: float = 0
    edges: tuple = ()  # the x and the y of the grid lines
    look: tuple[str, float] | None = None  # colour and width of its lines


@dataclass
class Band:
    """A stretch of a page with one column or two."""

    items: list  # Para, Picture, Table, or lists of them for each column
    columns: list[tuple[float, float]]  # left and right edge of each column


@dataclass
class PageLayout:
    number: int
    width: float
    height: float
    bands: list[Band]
    has_text: bool


@dataclass
class _Media:
    data: dict[str, bytes] = field(default_factory=dict)  # name -> bytes
    by_key: dict = field(default_factory=dict)

    def add(self, key, data: bytes, extension: str) -> str:
        if key in self.by_key:
            return self.by_key[key]
        name = f"imagen{len(self.data) + 1}.{extension}"
        self.data[name] = data
        if key is not None:
            self.by_key[key] = name
        return name


# ---- small helpers ---------------------------------------------------------


def _main(runs: Iterable[Run], value):
    """The value of most letters."""
    counts: Counter = Counter()
    for run in runs:
        counts[value(run)] += len(run.text.strip()) or 0.1
    return counts.most_common(1)[0][0] if counts else 0


def _hex(color: int | tuple | None) -> str:
    if color is None:
        return ""
    if isinstance(color, int):
        text = f"{color:06x}"
    else:
        if len(color) == 1:
            color = (color[0],) * 3
        if len(color) == 4:  # CMYK
            c, m, y, k = color
            color = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
        text = "".join(f"{max(0, min(255, round(part * 255))):02x}" for part in color[:3])
    return "" if text == "000000" else text.upper()


_FONT_NAMES = {
    "arimo": "Arial",
    "helvetica": "Arial",
    "arialmt": "Arial",
    "liberationsans": "Arial",
    "nimbussans": "Arial",
    "tinos": "Times New Roman",
    "times": "Times New Roman",
    "timesroman": "Times New Roman",
    "timesnewroman": "Times New Roman",
    "timesnewromanps": "Times New Roman",
    "liberationserif": "Times New Roman",
    "nimbusroman": "Times New Roman",
    "cousine": "Courier New",
    "courier": "Courier New",
    "couriernewps": "Courier New",
    "liberationmono": "Courier New",
    "glyphlessfont": "Arial",  # the invisible letters of recognised text
    "carlito": "Calibri",
    "caladea": "Cambria",
}
_WEIGHTS = re.compile(
    r"[-,]?(?:bold|black|heavy|semibold|demibold|italic|oblique|regular|medium|book|"
    r"normal|light)+$",
    re.IGNORECASE,
)


def font_name(pdf_name: str) -> str:
    """The name Word knows for a font of the PDF: «ABCDEF+TimesNewRomanPS-BoldMT»
    is «Times New Roman», «Arimo» is «Arial»."""
    name = pdf_name.split("+", 1)[-1] if re.match(r"^[A-Z]{6}\+", pdf_name) else pdf_name
    name = re.sub(r"(PSMT|MT|PS)$", "", name)
    previous = None
    while previous != name:
        previous = name
        name = _WEIGHTS.sub("", name).strip(" -,")
        name = re.sub(r"(PSMT|MT|PS)$", "", name)
    if not name:
        return "Arial"
    key = re.sub(r"[^a-z]", "", name.lower())
    if key in _FONT_NAMES:
        return _FONT_NAMES[key]
    if " " not in name and "-" not in name:  # «ArialNarrow» is «Arial Narrow»
        name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)
    return name.replace("-", " ")


def _is_bold(span: dict) -> bool:
    name = span["font"].lower()
    return bool(span["flags"] & 16) or any(
        word in name for word in ("bold", "black", "heavy", "semibold", "demi")
    )


def _is_italic(span: dict) -> bool:
    name = span["font"].lower()
    return bool(span["flags"] & 2) or "italic" in name or "oblique" in name


def _norm(rect, matrix):
    import pymupdf

    found = pymupdf.Rect(rect) * matrix
    found.normalize()
    return found


# ---- reading a page --------------------------------------------------------


@dataclass
class _Marks:
    """Links and the user's marks on a page, to give to the letters under them."""

    links: list = field(default_factory=list)  # (rect, uri)
    marks: list = field(default_factory=list)  # (rect, kind, colour)


def _marks(page, matrix, annotations: bool) -> _Marks:
    import pymupdf

    found = _Marks()
    try:
        for link in page.get_links():
            if link.get("kind") == pymupdf.LINK_URI and link.get("uri"):
                found.links.append((_norm(link["from"], matrix), link["uri"]))
    except Exception:  # a damaged link list leaves the letters without links
        pass
    if not annotations:
        return found
    kinds = {
        pymupdf.PDF_ANNOT_HIGHLIGHT: "fill",
        pymupdf.PDF_ANNOT_UNDERLINE: "underline",
        pymupdf.PDF_ANNOT_SQUIGGLY: "underline",
        pymupdf.PDF_ANNOT_STRIKE_OUT: "strike",
    }
    for annot in page.annots(types=list(kinds)) or []:
        color = _hex((annot.colors or {}).get("stroke")) or "FFD43B"
        points = annot.vertices or []
        for start in range(0, len(points) - 3, 4):
            xs = [point[0] for point in points[start : start + 4]]
            ys = [point[1] for point in points[start : start + 4]]
            rect = _norm((min(xs), min(ys), max(xs), max(ys)), matrix)
            found.marks.append((rect, kinds[annot.type[0]], color))
    return found


def _look_at(look: Look, x: float, y: float, marks: _Marks) -> Look:
    changes = {}
    for rect, uri in marks.links:
        if rect.x0 <= x <= rect.x1 and rect.y0 <= y <= rect.y1:
            changes["link"] = uri
            break
    for rect, kind, color in marks.marks:
        if rect.x0 <= x <= rect.x1 and rect.y0 <= y <= rect.y1:
            if kind == "fill":
                changes["fill"] = color
            elif kind == "underline":
                changes["underline"] = color
            else:
                changes["strike"] = True
    return replace(look, **changes) if changes else look


def _lines(page, matrix, marks: _Marks, clip=None) -> list[Line]:
    """The lines of letters of a page, in the page's own position (turned
    pages turned). A wide gap within a line splits it in two."""
    import pymupdf

    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP | pymupdf.TEXT_DEHYPHENATE
    raw = page.get_text("rawdict", flags=flags, clip=clip)
    turned = page.rotation % 360 != 0
    lines: list[Line] = []
    for number, block in enumerate(raw["blocks"]):
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            dx, dy = line["dir"]
            if turned:
                linear = pymupdf.Matrix(matrix.a, matrix.b, matrix.c, matrix.d, 0, 0)
                vector = pymupdf.Point(dx, dy) * linear
                dx, dy = vector.x, vector.y
            if abs(dy) > 0.1 or dx < 0:  # text going up or down the margin
                continue
            for found in _split_line(line, matrix if turned else None, marks):
                found.block = number
                lines.append(found)
    return lines


def _lowered(line: dict) -> set[int]:
    """The spans that are a subscript, as the 2 of H₂O: small letters under
    the line of the others."""
    spans = [span for span in line["spans"] if any(char["c"].strip() for char in span["chars"])]
    if len(spans) < 2 or abs(line["dir"][1]) > 0.01 or line["dir"][0] < 0:
        return set()
    main = max(spans, key=lambda span: (span["size"], len(span["chars"])))
    return {
        number
        for number, span in enumerate(line["spans"])
        if span["size"] < 0.8 * main["size"]
        and 0.05 * main["size"] < span["origin"][1] - main["origin"][1] < 0.5 * main["size"]
    }


def _split_line(line: dict, matrix, marks: _Marks) -> list[Line]:
    pieces: list[list[Run]] = [[]]
    splits: list[float] = []  # the gap before each piece after the first
    spaces: list[float] = []  # the gaps between words within the pieces
    previous_x1 = None
    previous_space = True
    top, bottom = [], []
    lowered = _lowered(line)
    for number, span in enumerate(line["spans"]):
        size = span["size"] or 1
        look = Look(
            font=font_name(span["font"]),
            size=round(size * 2) / 2,
            bold=_is_bold(span),
            italic=_is_italic(span),
            color=_hex(span.get("color")),
            sup=bool(span["flags"] & 1) and number not in lowered,
            sub=number in lowered,
        )
        for char in span["chars"]:
            letter = _BAD_XML.sub("", char["c"])
            if not letter:
                continue
            bx0, by0, bx1, by1 = char["bbox"] if matrix is None else _norm(char["bbox"], matrix)
            if letter.isspace():
                letter = " "
                if previous_space:
                    continue
            elif previous_x1 is not None:
                gap = bx0 - previous_x1
                if gap > 1.6 * size:  # far apart: two pieces on one line
                    pieces.append([])
                    splits.append(gap)
                    previous_space = True
                elif gap > 0.25 * size and not previous_space:
                    letter = " " + letter
                    spaces.append(gap)
                elif previous_space:
                    spaces.append(gap)
            here = _look_at(look, (bx0 + bx1) / 2, (by0 + by1) / 2, marks)
            runs = pieces[-1]
            if runs and runs[-1].look == here:
                runs[-1].text += letter
                runs[-1].x1 = max(runs[-1].x1, bx1)
            else:
                runs.append(Run(letter, here, bx0, bx1))
            if letter != " ":
                previous_x1 = bx1
                top.append(by0)
                bottom.append(by1)
            previous_space = letter.endswith(" ")
    if not top:
        return []
    y0, y1 = statistics.median(top), statistics.median(bottom)
    if all("glyphless" in span["font"].lower() for span in line["spans"]):
        # recognised text guesses a size for each word: one size for the line
        size = _main([run for runs in pieces for run in runs], lambda run: run.look.size)
        for runs in pieces:
            for index, run in enumerate(runs):
                runs[index].look = replace(run.look, size=size)
    pieces = _justified_together(pieces, splits, spaces)
    found = []
    for runs in pieces:
        while runs and not runs[-1].text.strip():
            runs.pop()
        if runs:
            runs[-1].text = runs[-1].text.rstrip()
            runs[0].text = runs[0].text.lstrip()
            found.append(Line(runs, y0, y1))
    return found


def _justified_together(pieces: list[list[Run]], splits: list[float], spaces: list[float]):
    """Wide gaps of a justified line are spaces, not a gap between columns:
    join those pieces again. Gaps much wider than the line's spaces stay."""
    if not splits:
        return pieces
    if spaces:
        usual = statistics.median(spaces)
        joins = [gap < 2.5 * usual for gap in splits]
    else:  # every gap is wide: one word in each piece
        joins = [len(splits) >= 2 and max(splits) < 1.5 * min(splits)] * len(splits)
    joined = [pieces[0]]
    for runs, join in zip(pieces[1:], joins, strict=False):
        if join and joined[-1] and runs:
            joined[-1][-1].text = joined[-1][-1].text.rstrip() + " "
            joined[-1].extend(runs)
        else:
            joined.append(runs)
    return joined


def _field_lines(page, matrix) -> list[Line]:
    """What is written in the form fields, as lines of the page."""
    import pymupdf

    found = []
    for widget in page.widgets() or []:
        value = widget.field_value
        if widget.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX:
            text = "☒" if value not in (None, "", "Off", False) else "☐"
        elif widget.field_type == pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON:
            text = "◉" if value not in (None, "", "Off", False) else "○"
        elif widget.field_type in (
            pymupdf.PDF_WIDGET_TYPE_TEXT,
            pymupdf.PDF_WIDGET_TYPE_COMBOBOX,
            pymupdf.PDF_WIDGET_TYPE_LISTBOX,
        ):
            text = value if isinstance(value, str) else ", ".join(value or [])
        else:
            continue
        text = _BAD_XML.sub("", text or "").strip()
        if not text:
            continue
        rect = _norm(widget.rect, matrix)
        size = widget.text_fontsize or min(11, max(6, rect.height * 0.7))
        look = Look(font=font_name(widget.text_font or "Helvetica"), size=round(size * 2) / 2)
        for number, row in enumerate(text.splitlines()):
            y0 = rect.y0 + number * size * 1.2
            found.append(Line([Run(row, look, rect.x0 + 2, rect.x1 - 2)], y0, y0 + size))
    return found


def _note_lines(page, matrix) -> list[Line]:
    """The user's texts written on the page (text boxes), as lines."""
    import pymupdf

    found = []
    for annot in page.annots(types=[pymupdf.PDF_ANNOT_FREE_TEXT]) or []:
        text = _BAD_XML.sub("", (annot.info or {}).get("content", "")).strip()
        if not text:
            continue
        rect = _norm(annot.rect, matrix)
        size = 11.0
        try:
            appearance = page.parent.xref_get_key(annot.xref, "DA")[1]
        except Exception:
            appearance = ""
        match = re.search(r"([\d.]+)\s+Tf", appearance or "")
        if match:
            size = max(4.0, min(72.0, float(match.group(1))))
        look = Look(font="Arial", size=round(size * 2) / 2)
        for number, row in enumerate(text.splitlines()):
            if row.strip():
                y0 = rect.y0 + number * size * 1.2
                found.append(Line([Run(row, look, rect.x0 + 2, rect.x1)], y0, y0 + size))
    return found


def _with_written(page, matrix, lines: list[Line], annotations: bool) -> list[Line]:
    """The lines of a page with what is written in its fields and, with
    ``annotations``, in the user's text boxes: each once. What those draw comes
    already among the letters of the page, but not always, and a tick comes as
    a letter of a font of drawings."""
    import pymupdf

    def inside(line: Line, rect) -> bool:
        middle = ((line.x0 + line.x1) / 2, (line.y0 + line.y1) / 2)
        return rect.x0 <= middle[0] <= rect.x1 and rect.y0 <= middle[1] <= rect.y1

    ticks = (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON)
    boxes = [
        _norm(widget.rect, matrix) for widget in page.widgets() or [] if widget.field_type in ticks
    ]
    if not annotations:
        texts = page.annots(types=[pymupdf.PDF_ANNOT_FREE_TEXT]) or []
        boxes += [_norm(annot.rect, matrix) for annot in texts]
    if boxes:
        lines = [line for line in lines if not any(inside(line, box) for box in boxes)]
    more = _field_lines(page, matrix) + (_note_lines(page, matrix) if annotations else [])
    if not more:
        return lines
    drawn = []
    for kind in (page.widgets() or [], page.annots(types=[pymupdf.PDF_ANNOT_FREE_TEXT]) or []):
        for item in kind:
            box = _norm(item.rect, matrix)
            if any(inside(line, box) for line in lines):
                drawn.append(box)
    return lines + [line for line in more if not any(_starts_in(line, box) for box in drawn)]


def _starts_in(line: Line, box) -> bool:
    return box.x0 <= line.x0 <= box.x1 and box.y0 - 1 <= line.y0 <= box.y1


# ---- headers and footers ---------------------------------------------------


def _running_key(text: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", text.strip().lower()))


@dataclass
class _Running:
    keys: set[str] = field(default_factory=set)
    header: list[tuple[Line, int, bool]] = field(default_factory=list)  # line, page, numbered
    footer: list[tuple[Line, int, bool]] = field(default_factory=list)
    page_width: float = 0


def _find_running(doc, pages: list[int]) -> _Running:
    """Lines repeated at the top or the bottom of most pages."""
    found = _Running()
    if len(pages) < 3:
        return found
    seen: Counter = Counter()
    first: dict[str, tuple[Line, int, str]] = {}
    texts: dict[str, set[str]] = {}
    sample = pages if len(pages) <= 60 else pages[:: max(1, len(pages) // 60)]
    for number in sample:
        page = doc[number]
        matrix = page.rotation_matrix
        height = page.rect.height
        keys = set()
        for line in _lines(page, matrix, _Marks()):
            if line.y1 < height * RUNNING_SHARE:
                where = "top"
            elif line.y0 > height * (1 - RUNNING_SHARE):
                where = "bottom"
            else:
                continue
            key = where + _running_key(line.text)
            if len(key) < 5 and not re.fullmatch(r"(top|bottom)[#\s\-–—|/.]*", key):
                continue  # one or two letters (a lonely page number is kept)
            keys.add(key)
            first.setdefault(key, (line, number, where))
            texts.setdefault(key, set()).add(line.text)
        seen.update(keys)
    least = max(3, (len(sample) + 1) // 2)
    for key, count in seen.items():
        if count < least:
            continue
        found.keys.add(key)
        line, number, where = first[key]
        numbered = len(texts[key]) > 1
        (found.header if where == "top" else found.footer).append((line, number, numbered))
        found.page_width = doc[number].rect.width
    found.header.sort(key=lambda item: (item[0].y0, item[0].x0))
    found.footer.sort(key=lambda item: (item[0].y0, item[0].x0))
    return found


# ---- tables, pictures and diagrams -----------------------------------------


def _merge_close(values: list[float], close: float = 2.0) -> list[float]:
    merged: list[float] = []
    for value in sorted(values):
        if merged and value - merged[-1] <= close:
            continue
        merged.append(value)
    return merged


def _position(value: float, edges: list[float]) -> int:
    return min(range(len(edges)), key=lambda index: abs(edges[index] - value))


def _tables(page, matrix, drawings) -> list[Table]:
    """Tables drawn with lines. A table found without lines around it (the
    dots of an index) is left as text."""
    if page.rotation % 360:
        return []
    ruled = [
        item for item in drawings if any(part[0] in ("l", "re", "qu") for part in item["items"])
    ]
    height = page.rect.height
    body = [  # the rules of a header or a footer do not make a table
        item
        for item in ruled
        if height * RUNNING_SHARE < (item["rect"].y0 + item["rect"].y1) / 2 < height * 0.88
    ]
    boxes = [item for item in body if item["rect"].width > 10 and item["rect"].height > 5]
    if len(body) < 3 and not boxes:
        return []  # looking for tables takes time: only where lines could make one
    try:
        # use_layout=False: never PyMuPDF's page analysis with a trained model
        # (not in the program; «Sin IA»), only the lines drawn on the page
        finder = page.find_tables(use_layout=False)
    except Exception:  # an odd page: its text stays text
        return []
    found = []
    for table in finder.tables:
        box = _norm(table.bbox, matrix)
        if table.col_count < 2 or box.width < 30 or box.height < 8:
            continue
        inside = [item for item in ruled if box.intersects(item["rect"] + (-1, -1, 1, 1))]
        if len(inside) < 2:
            continue
        cells = [cell for cell in table.cells if cell]
        if len(cells) < 2:
            continue
        xs = _merge_close([v for cell in cells for v in (cell[0], cell[2])])
        ys = _merge_close([v for cell in cells for v in (cell[1], cell[3])])
        if len(xs) < 3 or len(ys) < 2:
            continue
        laid = []
        taken = set()
        for cell in cells:
            c0, c1 = _position(cell[0], xs), _position(cell[2], xs)
            r0, r1 = _position(cell[1], ys), _position(cell[3], ys)
            if c1 <= c0 or r1 <= r0:
                continue
            spots = {(r, c) for r in range(r0, r1) for c in range(c0, c1)}
            if spots & taken:
                continue
            taken |= spots
            laid.append(Cell(r0, r1, c0, c1))
        for r in range(len(ys) - 1):  # holes in the grid get an empty cell
            for c in range(len(xs) - 1):
                if (r, c) not in taken:
                    laid.append(Cell(r, r + 1, c, c + 1))
        verticals = any(
            (part[0] == "l" and abs(part[1].x - part[2].x) < 1 and abs(part[1].y - part[2].y) > 3)
            or (part[0] == "re" and part[1].width > 2 and part[1].height > 2)
            or part[0] == "qu"
            for item in inside
            for part in item["items"]
        )
        fills = [
            (item["rect"], _hex(item.get("fill")))
            for item in inside
            if item.get("fill") is not None and _hex(item.get("fill")) not in ("", "FFFFFF")
        ]
        for cell in laid:
            cx = (xs[cell.c0] + xs[cell.c1]) / 2
            cy = (ys[cell.r0] + ys[cell.r1]) / 2
            for rect, color in sorted(fills, key=lambda item: item[0].width * item[0].height):
                if rect.contains((cx, cy)):
                    cell.fill = color
                    break
        found.append(
            Table(
                box.x0,
                box.y0,
                box.x1,
                box.y1,
                [b - a for a, b in zip(xs, xs[1:], strict=False)],
                [b - a for a, b in zip(ys, ys[1:], strict=False)],
                sorted(laid, key=lambda cell: (cell.r0, cell.c0)),
                inner_vertical=verticals,
            )
        )
        found[-1].edges = (xs, ys)
    return found


def _picture_bytes(doc, xref: int, shown_width: float, shown_height: float, dpi: int):
    """The picture ``xref`` as PNG or JPEG bytes no sharper than needed."""
    import pymupdf

    info = doc.extract_image(xref)
    if not info:
        return None
    extension = info.get("ext", "")
    wide = max(1, round(shown_width / 72 * dpi))
    high = max(1, round(shown_height / 72 * dpi))
    too_big = info["width"] > 1.5 * wide and info["height"] > 1.5 * high
    plain = (
        extension in ("png", "jpeg", "jpg")
        and not info.get("smask")
        and info.get("colorspace", 3) in (1, 3)
        and not too_big
    )
    if plain:
        return info["image"], "jpeg" if extension in ("jpeg", "jpg") else "png"
    pix = pymupdf.Pixmap(doc, xref)
    if info.get("smask"):
        with suppress(Exception):  # a mask that does not fit: the picture without it
            pix = pymupdf.Pixmap(pix, pymupdf.Pixmap(doc, info["smask"]))
    if pix.colorspace is not None and pix.colorspace.n not in (1, 3):
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    elif pix.colorspace is None and not pix.alpha:  # a bare mask
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
    if too_big:
        scale = max(wide / pix.width, high / pix.height)
        pix = pymupdf.Pixmap(
            pix, max(1, round(pix.width * scale)), max(1, round(pix.height * scale))
        )
    if pix.alpha:
        return pix.tobytes("png"), "png"
    if extension in ("jpeg", "jpg", "jpx"):
        return pix.tobytes("jpeg", jpg_quality=85), "jpeg"
    return _smaller(pix)


def _smaller(pix) -> tuple[bytes, str]:
    """PNG, sharp for text and drawings; JPEG if that is much smaller (a scan,
    a photo drawn in the page)."""
    png = pix.tobytes("png")
    if len(png) > 150_000 and not pix.alpha:
        jpeg = pix.tobytes("jpeg", jpg_quality=80)
        if len(jpeg) < len(png) / 2:
            return jpeg, "jpeg"
    return png, "png"


def _pictures(doc, page, matrix, media: _Media, has_text: bool) -> list[Picture]:
    found = []
    area = page.rect.width * page.rect.height
    try:
        infos = page.get_image_info(xrefs=True)
    except Exception:
        return found
    for info in infos:
        box = _norm(info["bbox"], matrix) & page.rect
        if box.is_empty or box.width < SMALLEST_PICTURE or box.height < SMALLEST_PICTURE:
            continue
        if has_text and box.width * box.height > BACKGROUND_SHARE * area:
            continue  # the scan under recognised text, or a background
        xref = info.get("xref", 0)
        transform = info.get("transform", (1, 0, 0, 1, 0, 0))
        straight = abs(transform[1]) < 1e-3 and abs(transform[2]) < 1e-3
        whole = (_norm(info["bbox"], matrix) & page.rect) == _norm(info["bbox"], matrix)
        name = None
        dpi = SCAN_DPI if box.width * box.height > area / 2 else PICTURE_DPI
        if xref and straight and whole and transform[0] > 0 and transform[3] > 0:
            try:
                made = _picture_bytes(doc, xref, box.width, box.height, dpi)
            except Exception:
                made = None
            if made:
                name = media.add(("xref", xref), made[0], made[1])
        if name is None:  # turned, flipped, cut or drawn in the page: as it looks
            name = _snapshot(page, matrix, box, media, dpi)
        if name:
            found.append(Picture(box.x0, box.y0, box.x1, box.y1, name))
    return found


def _snapshot(page, matrix, box, media: _Media, dpi: int) -> str | None:
    """A part of the page as it looks, as a picture (without the user's marks)."""
    try:
        # (The clip is as the page is seen, also if it is turned.)
        pix = page.get_pixmap(clip=box, dpi=dpi, annots=False)
        return media.add(None, *_smaller(pix))
    except Exception:  # a part that cannot be drawn is left out
        return None


def _diagrams(page, matrix, drawings, lines: list[Line], tables: list[Table], media: _Media):
    """Drawn pictures (a diagram, a chart, a logo made of lines) as a picture
    each. A frame with much text in it stays text."""
    if page.rotation % 360 or not drawings:
        return []
    try:
        clusters = page.cluster_drawings(drawings=drawings)
    except Exception:
        return []
    found = []
    page_area = page.rect.width * page.rect.height
    for rect in clusters:
        if rect.width < 30 or rect.height < 30 or rect.width * rect.height > 0.8 * page_area:
            continue
        if any(rect.intersects((t.x0 - 2, t.y0 - 2, t.x1 + 2, t.y1 + 2)) for t in tables):
            continue
        parts = [part for item in drawings if rect.contains(item["rect"]) for part in item["items"]]
        curves = sum(1 for part in parts if part[0] in ("c", "qu"))
        if not ((curves and len(parts) >= 4) or len(parts) >= 10):
            continue
        letters = sum(
            len(line.text)
            for line in lines
            if rect.contains(((line.x0 + line.x1) / 2, (line.y0 + line.y1) / 2))
        )
        if letters > MOST_TEXT_IN_DIAGRAM:
            continue
        name = _snapshot(page, matrix, rect, media, DIAGRAM_DPI)
        if name:
            found.append(Picture(rect.x0, rect.y0, rect.x1, rect.y1, name))
    return found


# ---- paragraphs ------------------------------------------------------------


def _rows(lines: list[Line]) -> list[list[Line]]:
    """Lines on the same height, left to right."""
    rows: list[list[Line]] = []
    for line in sorted(lines, key=lambda line: (line.y0, line.x0)):
        if rows:
            last = rows[-1]
            top = min(item.y0 for item in last)
            bottom = max(item.y1 for item in last)
            overlap = min(bottom, line.y1) - max(top, line.y0)
            if overlap > 0.5 * min(bottom - top, line.y1 - line.y0):
                last.append(line)
                continue
        rows.append([line])
    for row in rows:
        row.sort(key=lambda line: line.x0)
    return rows


_LEADER = re.compile(r"(?:\s*[.·…_]){3,}\s*$")


def _merge_justified(lines: list[Line]) -> list[Line]:
    """Words of a justified line that the PDF gives one by one (spread wide
    apart) made one line again, so they are not taken for columns."""
    out: list[Line] = []
    blocks: dict[int, list[Line]] = {}
    for line in lines:
        blocks.setdefault(line.block, []).append(line)
    rows = [row for block in blocks.values() for row in _rows(block)]
    for row in rows:
        if len(row) >= 3:
            gaps = [b.x0 - a.x1 for a, b in zip(row, row[1:], strict=False)]
            size = max(line.size for line in row) or 1
            if min(gaps) > 0 and max(gaps) < 1.5 * min(gaps) and max(gaps) < 3 * size:
                runs: list[Run] = []
                for line in row:
                    _join(runs, line.runs)
                out.append(Line(runs, min(item.y0 for item in row), max(item.y1 for item in row)))
                continue
        out.extend(row)
    return out


def _row_line(row: list[Line], right: float) -> tuple[Line, tuple]:
    """A row of several pieces as one line with tabs between them. The tab
    stops are (place, «left» or «right», leader): the dots of an index
    («Título I . . . . 4») become a dotted tab, and a number at the right
    edge a right tab, so they stay in line whatever the font."""
    if len(row) == 1:
        return row[0], ()
    runs: list[Run] = []
    stops = []
    leader = ""
    for index, line in enumerate(row):
        pieces = [Run(run.text, run.look, run.x0, run.x1) for run in line.runs]
        if index:
            runs.append(Run("\t", line.runs[0].look, line.x0, line.x0))
            if index == len(row) - 1 and right - line.x1 < 3:
                stops.append((right, "right", leader))
            else:
                stops.append((line.x0, "left", leader))
        leader = ""
        if index < len(row) - 1 and pieces:
            match = _LEADER.search(pieces[-1].text)
            if match:
                pieces[-1].text = pieces[-1].text[: match.start()].rstrip()
                leader = "dot"
                if not pieces[-1].text:
                    pieces.pop()
        runs.extend(pieces)
    return Line(runs, min(line.y0 for line in row), max(line.y1 for line in row)), tuple(stops)


def _join(runs: list[Run], more: list[Run]) -> None:
    """Add the runs of the next line, with a space, or joining a word cut
    with a hyphen («alega-» «ciones»)."""
    if not more:
        return
    if runs:
        last = runs[-1]
        following = more[0].text
        if (
            len(last.text) > 1
            and last.text.endswith("-")
            and last.text[-2].isalpha()
            and following[:1].islower()
        ):
            last.text = last.text[:-1]
        elif not last.text.endswith((" ", "\t", "\n")) and not following.startswith(" "):
            last.text += " "
    for run in more:
        if runs and runs[-1].look == run.look and run.text != "\t" and runs[-1].text != "\t":
            runs[-1].text += run.text
            runs[-1].x1 = run.x1
        else:
            runs.append(Run(run.text, run.look, run.x0, run.x1))


def _paragraphs(lines: list[Line], left: float, right: float) -> list[Para]:
    """Lines of one column made into paragraphs."""
    width = max(1.0, right - left)
    groups: list[list[tuple[Line, tuple]]] = []
    for row in _rows(lines):
        line, tabs = _row_line(row, right)
        if groups and not tabs and (not groups[-1][-1][1] or _marker_row(groups[-1])):
            group = groups[-1]
            previous = group[-1][0]
            if not _new_paragraph(group, line, previous, right):
                group.append((line, tabs))
                continue
        groups.append([(line, tabs)])
    return [_make_para(group, left, right, width) for group in groups]


def _marker_row(group) -> bool:
    """A paragraph begun by a number or a bullet set apart by a tab («2)
    «Tratamiento»…»): the next lines may go on with it."""
    line, tabs = group[-1]
    if len(group) != 1 or len(tabs) != 1:
        return False
    marker = line.text.split("\t", 1)[0].strip()
    return 0 < len(marker) <= 5 and bool(LIST_START.match(marker + " "))


def _new_paragraph(group, line: Line, previous: Line, right: float) -> bool:
    size = max(previous.size, line.size, 1)
    gap = line.y0 - previous.y1
    if len(group) >= 2:
        pitch = statistics.median(b[0].y1 - a[0].y1 for a, b in zip(group, group[1:], strict=False))
        if line.y1 - previous.y1 > pitch * 1.35 + 0.5:
            return True
    elif gap > 0.6 * size or gap < -0.3 * size:
        return True
    if abs(line.size - previous.size) > 1:
        return True
    if previous.bold != line.bold:
        return True
    text = line.text
    if LIST_START.match(text):
        return True
    ended = previous.text.rstrip().endswith(SENTENCE_END)
    edge = max(item[0].x1 for item in group[:-1]) if len(group) > 1 else right
    span = right - min(previous.x0, line.x0)
    short = previous.x1 < edge - max(2 * size, 0.12 * span)
    if ended and short:
        return True
    # A line that stops far from the edge, with room left for the first word
    # of the next one, ends its paragraph even without a full stop
    # («PREÁMBULO», «Y ENTENDIEREN,»): had it gone on, that word would be there.
    if (
        short
        and not previous.text.rstrip().endswith("-")  # a word cut in two goes on
        and edge - previous.x1 > _first_word_width(line) + 0.5 * size
    ):
        return True
    indented = line.x0 > previous.x0 + max(6.0, 0.8 * size)
    if indented and (ended or short):
        return True
    return len(group) > 1 and line.x0 < previous.x0 - 6 and line.x0 < group[0][0].x0 - 6


def _first_word_width(line: Line) -> float:
    """About how wide the first word of a line is, in points."""
    text = line.text.lstrip()
    if not text:
        return 0.0
    word = text.split(None, 1)[0]
    return (line.x1 - line.x0) * len(word) / len(text)


def _make_para(group, left: float, right: float, width: float) -> Para:
    lines = [line for line, _tabs in group]
    tabs = group[0][1]
    runs: list[Run] = []
    for line in lines:
        _join(runs, line.runs)
    first, rest = lines[0], lines[1:] or lines[:1]
    x0 = min(line.x0 for line in rest)
    x1 = max(line.x1 for line in lines)
    size = _main(runs, lambda run: round(run.look.size * 2) / 2) or 11
    para = Para(
        runs,
        min(line.x0 for line in lines),
        first.y0,
        x1,
        lines[-1].y1,
        size,
        all(line.bold for line in lines),
        len(lines),
    )
    middle = (left + right) / 2
    if tabs:
        para.tabs = tuple((place - left, kind, leader) for place, kind, leader in tabs)
        if len(lines) > 1 and x0 > first.x0 + 2:  # a numbered paragraph: the number hangs out
            para.left = max(0.0, x0 - left)
            para.first = first.x0 - x0
            para.pitch = statistics.median(
                b.y1 - a.y1 for a, b in zip(lines, lines[1:], strict=False)
            )
            if all(x1 - line.x1 < 2.5 for line in lines[:-1]):
                para.align = "both"
        elif len(lines) > 1:  # «2)» far from its text, the next lines under the number
            para.tabs = ()
            for run in para.runs:
                run.text = run.text.replace("\t", " ")
            para.left = max(0.0, first.x0 - left)
            para.pitch = statistics.median(
                b.y1 - a.y1 for a, b in zip(lines, lines[1:], strict=False)
            )
            if all(x1 - line.x1 < 2.5 for line in lines[:-1]):
                para.align = "both"
        else:
            para.left = max(0.0, first.x0 - left)
        return para
    if len(lines) == 1:
        centre = (first.x0 + first.x1) / 2
        if abs(centre - middle) < 0.04 * width and first.x0 - left > 0.08 * width:
            para.align = "center"
        elif right - first.x1 < 0.02 * width + 2 and first.x0 - left > 0.3 * width:
            para.align = "right"
        else:
            para.left = max(0.0, first.x0 - left)
        return para
    body = lines[:-1]
    widest = max(line.x1 for line in body)
    centres = [(line.x0 + line.x1) / 2 for line in lines]
    if (
        max(centres) - min(centres) < 4
        and max(line.x0 for line in lines) - min(line.x0 for line in lines) > 6
        and abs(statistics.mean(centres) - middle) < 0.05 * width
    ):
        para.align = "center"
        if all(line.x1 - line.x0 < 0.85 * width for line in lines):
            # short lines one under another (a title, an address): each on its own
            para.runs = []
            for line in lines:
                if para.runs:
                    para.runs.append(Run("\n", line.runs[0].look))
                _join(para.runs, line.runs)
    else:
        flush = all(widest - line.x1 < 2.5 for line in body)
        if (
            flush
            and widest - x0 > 0.6 * width
            and (len(body) >= 2 or widest > right - 0.05 * width)
        ):
            para.align = "both"
        para.left = max(0.0, x0 - left)
        para.first = first.x0 - x0
        if para.align == "both" and right - widest > 0.03 * width:
            para.right = right - widest
    pitches = [b.y1 - a.y1 for a, b in zip(lines, lines[1:], strict=False)]
    para.pitch = statistics.median(pitches)
    return para


# ---- laying out a page -----------------------------------------------------


def _gutter(lines: list[Line], objects: list, left: float, right: float):
    """The gap between two columns of text, or None."""
    width = right - left
    if len(lines) < 10:
        return None
    best = None
    for step in range(25, 76):
        x = left + width * step / 100
        crossing = sum(1 for line in lines if line.x0 < x - 1 and line.x1 > x + 1)
        crossing += sum(1 for item in objects if item.x0 < x - 1 and item.x1 > x + 1)
        if best is None or crossing < best[0]:
            best = (crossing, x)
    crossing, x = best
    if crossing > 0.35 * len(lines):
        return None
    left_lines = [line for line in lines if line.x1 <= x + 1]
    right_lines = [line for line in lines if line.x0 >= x - 1]
    if len(left_lines) < 5 or len(right_lines) < 5:
        return None
    left_edge = max(line.x1 for line in left_lines)
    right_edge = min(line.x0 for line in right_lines)
    left_width = left_edge - min(line.x0 for line in left_lines)
    right_width = max(line.x1 for line in right_lines) - right_edge
    if left_width < 0.25 * width or right_width < 0.25 * width:
        return None
    wide_left = sum(1 for line in left_lines if line.x1 - line.x0 > 0.6 * left_width)
    wide_right = sum(1 for line in right_lines if line.x1 - line.x0 > 0.6 * right_width)
    if wide_left < 0.6 * len(left_lines) or wide_right < 0.6 * len(right_lines):
        return None  # short pieces side by side: a form or a table without lines
    return x, left_edge, right_edge


def _bands(lines: list[Line], objects: list, left: float, right: float) -> list[tuple]:
    """Stretches of one or two columns: (kind, lines, objects, gutter)."""
    gutter = _gutter(lines, objects, left, right)
    if gutter is None:
        return [("one", lines, objects, None)]
    x = gutter[0]
    items = [(line.y0, "line", line) for line in lines] + [(o.y0, "obj", o) for o in objects]
    items.sort(key=lambda item: item[0])
    bands: list[list] = []
    for _y, kind, item in items:
        crosses = item.x0 < x - 1 and item.x1 > x + 1
        band_kind = "one" if crosses else "two"
        if bands and bands[-1][0] == band_kind:
            bands[-1][1 if kind == "line" else 2].append(item)
        else:
            bands.append(
                [band_kind, [item] if kind == "line" else [], [item] if kind == "obj" else []]
            )
    result: list[list] = []
    for kind, band_lines, band_objects in bands:
        if kind == "two":
            sides = {line.x1 <= x + 1 for line in band_lines}
            if len(band_lines) < 4 or len(sides) < 2:
                kind = "one"
        if kind == "two":
            # A title above both columns that is narrower than one of them
            # («CONTRATO DE ARRENDAMIENTO» over the clauses) goes before
            # them, not at the top of the left column.
            lead = _above_columns(band_lines, x)
            if lead:
                band_lines = [line for line in band_lines if line not in lead]
                if result and result[-1][0] == "one":
                    result[-1][1].extend(lead)
                else:
                    result.append(["one", lead, []])
        if result and result[-1][0] == kind == "one":
            result[-1][1].extend(band_lines)
            result[-1][2].extend(band_objects)
        else:
            result.append([kind, band_lines, band_objects])
    return [(kind, a, b, gutter if kind == "two" else None) for kind, a, b in result]


def _above_columns(lines: list[Line], x: float) -> list[Line]:
    """The lines at the top of a two-column stretch that end before the
    other column begins: a heading over both, not part of one."""
    left = [line for line in lines if line.x1 <= x + 1]
    right = [line for line in lines if line.x0 >= x - 1]
    if not left or not right:
        return []
    left_top = min(line.y0 for line in left)
    right_top = min(line.y0 for line in right)
    first, other_top = (left, right_top) if left_top < right_top else (right, left_top)
    lead = [line for line in first if line.y1 <= other_top + 1]
    rest = [line for line in first if line not in lead]
    if not lead or len(rest) < 2 or len(lead) > 3:
        return []  # one column simply starts lower: leave it
    gap = min(line.y0 for line in rest) - max(line.y1 for line in lead)
    size = max(line.size for line in lead) or 1
    return lead if gap > 0.4 * size else []


def _flow(lines: list[Line], objects: list, left: float, right: float, top: float) -> list:
    """The paragraphs, pictures and tables of one column, top to bottom."""
    objects = sorted(objects, key=lambda item: item.y0)
    out: list = []
    pending: list[Line] = []
    rest = sorted(lines, key=lambda line: line.y0)
    for item in objects:
        while rest and (rest[0].y0 + rest[0].y1) / 2 < item.y0 + 1:
            pending.append(rest.pop(0))
        out.extend(_paragraphs(pending, left, right))
        pending = []
        out.append(item)
    out.extend(_paragraphs(pending + rest, left, right))
    previous_bottom = top
    for item in out:
        gap = item.y0 - previous_bottom
        if isinstance(item, Para):
            item.before = max(0.0, gap - 0.3 * item.size)
        else:
            item.before = max(0.0, gap)
        item.before = min(item.before, 144.0)
        if isinstance(item, Picture):
            item.width = min(item.x1 - item.x0, right - left)
            item.height = (item.y1 - item.y0) * item.width / max(1e-3, item.x1 - item.x0)
            centre = (item.x0 + item.x1) / 2
            if abs(centre - (left + right) / 2) < 0.05 * (right - left) and item.x0 > left + 10:
                item.align = "center"
            else:
                item.left = max(0.0, min(item.x0 - left, right - left - item.width))
        if isinstance(item, Table):
            item.left = item.x0 - left
        previous_bottom = max(previous_bottom, item.y1)
    return _side_by_side(out)


def _side_by_side(items: list) -> list:
    """Pictures on the same height go in one paragraph, left to right."""
    out: list = []
    for item in items:
        if isinstance(item, Picture) and out and isinstance(out[-1], list | Picture):
            last = out[-1] if isinstance(out[-1], list) else [out[-1]]
            if min(p.y1 for p in last) > item.y0 + 2 and max(p.y0 for p in last) < item.y1 - 2:
                last.append(item)
                out[-1] = last
                continue
        out.append(item)
    return out


def _cell_items(table: Table, lines: list[Line], pictures: list[Picture]) -> None:
    xs, ys = table.edges
    for cell in table.cells:
        x0, x1, y0, y1 = xs[cell.c0], xs[cell.c1], ys[cell.r0], ys[cell.r1]
        inside = [
            line
            for line in lines
            if x0 - 1 <= (line.x0 + line.x1) / 2 <= x1 + 1
            and y0 - 1 <= (line.y0 + line.y1) / 2 <= y1 + 1
        ]
        pics = [
            pic
            for pic in pictures
            if x0 - 1 <= (pic.x0 + pic.x1) / 2 <= x1 + 1
            and y0 - 1 <= (pic.y0 + pic.y1) / 2 <= y1 + 1
        ]
        items = _flow(inside, pics, x0 + 3, x1 - 3, y0 + 1)
        for item in items:
            if isinstance(item, Para):
                item.in_table = True
        cell.items = items


def _split_runs_at(lines: list[Line], tables: list[Table]) -> list[Line]:
    """Lines that run across cells, cut at the edges of the cells."""
    out = []
    for line in lines:
        table = next(
            (
                t
                for t in tables
                if t.y0 - 1 <= (line.y0 + line.y1) / 2 <= t.y1 + 1
                and line.x1 > t.x0
                and line.x0 < t.x1
            ),
            None,
        )
        if table is None:
            out.append(line)
            continue
        xs = table.edges[0]
        pieces: dict[int, list[Run]] = {}
        for run in line.runs:
            column = max(0, sum(1 for edge in xs[1:-1] if (run.x0 + run.x1) / 2 > edge))
            pieces.setdefault(column, []).append(run)
        for runs in pieces.values():
            runs[0].text = runs[0].text.lstrip()
            if runs[0].text or len(runs) > 1:
                out.append(Line(runs, line.y0, line.y1))
    return out


def layout_page(
    doc, number: int, running: _Running, media: _Media, annotations: bool
) -> PageLayout:
    """Everything on one page, in reading order."""
    page = doc[number]
    matrix = page.rotation_matrix
    rect = page.rect
    marks = _marks(page, matrix, annotations)
    lines = _merge_justified(_lines(page, matrix, marks))
    lines = _with_written(page, matrix, lines, annotations)
    if running.keys:
        kept = []
        for line in lines:
            if (
                line.y1 < rect.height * RUNNING_SHARE
                and "top" + _running_key(line.text) in running.keys
            ):
                continue
            if line.y0 > rect.height * (1 - RUNNING_SHARE) and (
                "bottom" + _running_key(line.text) in running.keys
            ):
                continue
            kept.append(line)
        lines = kept
    has_text = sum(len(line.text.strip()) for line in lines) >= 3
    try:
        drawings = page.get_drawings()
    except Exception:
        drawings = []
    tables = _tables(page, matrix, drawings)
    pictures = _pictures(doc, page, matrix, media, has_text)
    diagrams = _diagrams(page, matrix, drawings, lines, tables, media)
    for diagram in diagrams:
        lines = [
            line
            for line in lines
            if not (
                diagram.x0 - 1 <= (line.x0 + line.x1) / 2 <= diagram.x1 + 1
                and diagram.y0 - 1 <= (line.y0 + line.y1) / 2 <= diagram.y1 + 1
            )
        ]
        pictures = [
            pic
            for pic in pictures
            if not (
                diagram.x0 - 1 <= pic.x0
                and pic.x1 <= diagram.x1 + 1
                and diagram.y0 - 1 <= pic.y0
                and pic.y1 <= diagram.y1 + 1
            )
        ]
    pictures += diagrams
    if tables:
        lines = _split_runs_at(lines, tables)
        in_tables = []
        for table in tables:
            box = (table.x0 - 1, table.y0 - 1, table.x1 + 1, table.y1 + 1)
            table_lines = [
                line
                for line in lines
                if box[0] <= (line.x0 + line.x1) / 2 <= box[2]
                and box[1] <= (line.y0 + line.y1) / 2 <= box[3]
            ]
            table_pictures = [
                pic
                for pic in pictures
                if box[0] <= (pic.x0 + pic.x1) / 2 <= box[2]
                and box[1] <= (pic.y0 + pic.y1) / 2 <= box[3]
            ]
            _cell_items(table, table_lines, table_pictures)
            in_tables.extend(table_lines)
            pictures = [pic for pic in pictures if pic not in table_pictures]
        taken = {id(line) for line in in_tables}
        lines = [line for line in lines if id(line) not in taken]
    objects = pictures + tables
    everything = [(line.x0, line.y0, line.x1, line.y1) for line in lines] + [
        (item.x0, item.y0, item.x1, item.y1) for item in objects
    ]
    if not everything:
        return PageLayout(number, rect.width, rect.height, [], has_text)
    left = min(item[0] for item in everything)
    right = max(item[2] for item in everything)
    top = min(item[1] for item in everything)
    bands = []
    for kind, band_lines, band_objects, gutter in _bands(lines, objects, left, right):
        if kind == "one":
            band_top = min([line.y0 for line in band_lines] + [o.y0 for o in band_objects])
            items = _flow(band_lines, band_objects, left, right, top if not bands else band_top)
            bands.append(Band(items, [(left, right)]))
        else:
            x, left_edge, right_edge = gutter
            band_top = min([line.y0 for line in band_lines] + [o.y0 for o in band_objects])
            columns = []
            for side in (0, 1):
                chosen = [line for line in band_lines if (line.x1 <= x + 1) == (side == 0)]
                chosen_objects = [o for o in band_objects if (o.x1 <= x + 1) == (side == 0)]
                edges = (left, left_edge) if side == 0 else (right_edge, right)
                columns.append(_flow(chosen, chosen_objects, edges[0], edges[1], band_top))
            bands.append(Band(columns, [(left, left_edge), (right_edge, right)]))
    return PageLayout(number, rect.width, rect.height, bands, has_text)


# ---- the whole document ----------------------------------------------------


def _paras_of(items: Iterable) -> Iterable[Para]:
    for item in items:
        if isinstance(item, Para):
            yield item
        elif isinstance(item, list):
            yield from _paras_of(item)


def _all_paras(layouts: list[PageLayout]) -> list[Para]:
    found = []
    for layout in layouts:
        for band in layout.bands:
            if len(band.columns) == 1:
                found.extend(_paras_of(band.items))
            else:
                for column in band.items:
                    found.extend(_paras_of(column))
    return found


def _headings(paras: list[Para]) -> tuple[float, str]:
    """Mark headings and return the size and font of most of the text."""
    sizes: Counter = Counter()
    fonts: Counter = Counter()
    for para in paras:
        for run in para.runs:
            letters = len(run.text.strip())
            sizes[round(run.look.size * 2) / 2] += letters
            fonts[run.look.font] += letters
    body = sizes.most_common(1)[0][0] if sizes else 11.0
    font = fonts.most_common(1)[0][0] if fonts else "Arial"
    candidates = []
    for para in paras:
        text = para.text.strip()
        if (
            para.in_table
            or para.tabs
            or not text
            or len(text) > 160
            or para.lines > 3
            or text.endswith((",", ";"))
            or not any(letter.isalpha() for letter in text)
        ):
            continue
        if para.size >= body + 1.2 or (para.bold and para.size >= body - 0.3 and len(text) <= 120):
            candidates.append(para)
    bigger = sorted({para.size for para in candidates if para.size >= body + 1.2}, reverse=True)
    for para in candidates:
        level = bigger.index(para.size) + 1 if para.size in bigger else len(bigger) + 1
        para.heading = min(level, 3)
    return body, font


def _join_across(layouts: list[PageLayout]) -> None:
    """A paragraph cut by the end of a page or a column goes on as one."""
    areas: list[list] = []
    for layout in layouts:
        for band in layout.bands:
            if len(band.columns) == 1:
                areas.append(band.items)
            else:
                areas.extend(band.items)
    for before, after in zip(areas, areas[1:], strict=False):
        if not before or not after:
            continue
        last, first = before[-1], after[0]
        if not (isinstance(last, Para) and isinstance(first, Para)):
            continue
        text = last.text.rstrip()
        if (
            not text
            or text.endswith((".", ":", "!", "?", ";"))
            or last.tabs
            or first.tabs
            or last.heading
            or first.heading
            or abs(last.size - first.size) > 0.6
            or last.bold != first.bold
            or LIST_START.match(first.text)
            or first.first > 3
        ):
            continue
        last.can_go_on = True
        first.goes_on = True


# ---- writing Word's XML ----------------------------------------------------

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
_NAMESPACES = f'xmlns:w="{_W}" xmlns:r="{_R}" xmlns:wp="{_WP}" xmlns:a="{_A}" xmlns:pic="{_PIC}"'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _x(text: str) -> str:
    return html.escape(text, quote=True)


class _Writer:
    def __init__(self, media: _Media, body_size: float, body_font: str) -> None:
        self.media = media
        self.body_size = body_size
        self.body_font = body_font
        self.relations: list[tuple[str, str, str, bool]] = []  # id, type, target, external
        self.links: dict[str, str] = {}
        self.pictures: dict[str, str] = {}
        self.drawing_id = 0

    def relation(self, kind: str, target: str, external: bool = False) -> str:
        identifier = f"rId{len(self.relations) + 10}"
        self.relations.append((identifier, kind, target, external))
        return identifier

    def link_id(self, uri: str) -> str:
        if uri not in self.links:
            self.links[uri] = self.relation(f"{_REL}/hyperlink", uri, True)
        return self.links[uri]

    def picture_id(self, name: str) -> str:
        if name not in self.pictures:
            self.pictures[name] = self.relation(f"{_REL}/image", f"media/{name}")
        return self.pictures[name]

    # -- runs and paragraphs

    def run(self, run: Run) -> str:
        look = run.look
        props = []
        if look.link:
            props.append('<w:rStyle w:val="Hyperlink"/>')
        if look.font and look.font != self.body_font:
            font = _x(look.font)
            props.append(f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>')
        if look.bold:
            props.append("<w:b/><w:bCs/>")
        if look.italic:
            props.append("<w:i/><w:iCs/>")
        if look.strike:
            props.append("<w:strike/>")
        if look.color:
            props.append(f'<w:color w:val="{look.color}"/>')
        size = look.size * 1.5 if look.sup or look.sub else look.size
        if abs(size - self.body_size) > 0.25:
            half = max(2, round(size * 2))
            props.append(f'<w:sz w:val="{half}"/><w:szCs w:val="{half}"/>')
        if look.underline:  # Word wants this order: u, shd, vertAlign
            props.append(f'<w:u w:val="single" w:color="{look.underline}"/>')
        if look.fill:
            props.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{look.fill}"/>')
        if look.sup:
            props.append('<w:vertAlign w:val="superscript"/>')
        elif look.sub:
            props.append('<w:vertAlign w:val="subscript"/>')
        rpr = f"<w:rPr>{''.join(props)}</w:rPr>" if props else ""
        parts = []
        for piece in re.split(r"([\t\n])", run.text):
            if piece == "\t":
                parts.append("<w:tab/>")
            elif piece == "\n":
                parts.append("<w:br/>")
            elif piece:
                parts.append(f'<w:t xml:space="preserve">{_x(piece)}</w:t>')
        return f"<w:r>{rpr}{''.join(parts)}</w:r>"

    def runs(self, runs: list[Run]) -> str:
        out = []
        index = 0
        while index < len(runs):
            uri = runs[index].look.link
            if not uri:
                out.append(self.run(runs[index]))
                index += 1
                continue
            group = []
            while index < len(runs) and runs[index].look.link == uri:
                group.append(self.run(runs[index]))
                index += 1
            out.append(
                f'<w:hyperlink r:id="{self.link_id(uri)}" w:history="1">'
                f"{''.join(group)}</w:hyperlink>"
            )
        return "".join(out)

    def para(self, para: Para, section: str = "") -> str:
        props = []
        if para.heading:
            props.append(f'<w:pStyle w:val="Heading{para.heading}"/>')
        if para.page_break:
            props.append("<w:pageBreakBefore/>")
        if para.tabs:
            stops = "".join(
                f'<w:tab w:val="{kind}"'
                + (f' w:leader="{leader}"' if leader else "")
                + f' w:pos="{_tw(place)}"/>'
                for place, kind, leader in para.tabs
            )
            props.append(f"<w:tabs>{stops}</w:tabs>")
        spacing = f'w:before="{_tw(para.before)}" w:after="0"'
        if para.pitch and para.lines > 1 and para.pitch > para.size * 0.9:
            spacing += f' w:line="{_tw(para.pitch)}" w:lineRule="atLeast"'
        props.append(f"<w:spacing {spacing}/>")
        indent = []
        if para.left > 0.5:
            indent.append(f'w:left="{_tw(para.left)}"')
        if para.right > 0.5:
            indent.append(f'w:right="{_tw(para.right)}"')
        if para.first > 0.5:
            indent.append(f'w:firstLine="{_tw(para.first)}"')
        elif para.first < -0.5:
            indent.append(f'w:hanging="{_tw(min(-para.first, para.left))}"')
        if indent:
            props.append(f"<w:ind {' '.join(indent)}/>")
        if para.align != "left":
            props.append(f'<w:jc w:val="{para.align}"/>')
        props.append(section)
        return f"<w:p><w:pPr>{''.join(props)}</w:pPr>{self.runs(para.runs)}</w:p>"

    def picture_run(self, picture: Picture) -> str:
        self.drawing_id += 1
        number = self.drawing_id
        identifier = self.picture_id(picture.media)
        cx, cy = _emu(picture.width), _emu(picture.height)
        return (
            '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{number}" name="Imagen {number}"/>'
            '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            f'<a:graphic><a:graphicData uri="{_PIC}"><pic:pic><pic:nvPicPr>'
            f'<pic:cNvPr id="{number}" name="{picture.media}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{identifier}"/><a:stretch><a:fillRect/></a:stretch>'
            '</pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
            "</a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline>"
            "</w:drawing></w:r>"
        )

    def pictures_para(self, pictures: list[Picture], section: str = "") -> str:
        first = pictures[0]
        props = []
        if first.page_break:
            props.append("<w:pageBreakBefore/>")
        props.append(f'<w:spacing w:before="{_tw(first.before)}" w:after="0"/>')
        if len(pictures) == 1 and first.align == "center":
            props.append('<w:jc w:val="center"/>')
        elif first.left > 0.5:
            props.append(f'<w:ind w:left="{_tw(first.left)}"/>')
        props.append(section)
        runs = []
        for index, picture in enumerate(pictures):
            if index:
                gap = max(0.0, picture.x0 - pictures[index - 1].x1)
                runs.append(
                    f'<w:r><w:t xml:space="preserve">{" " * max(1, round(gap / 4))}</w:t></w:r>'
                )
            runs.append(self.picture_run(picture))
        return f"<w:p><w:pPr>{''.join(props)}</w:pPr>{''.join(runs)}</w:p>"

    def table(self, table: Table) -> str:
        out = []
        if table.page_break:
            out.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
        elif table.before > 4:
            out.append(
                '<w:p><w:pPr><w:spacing w:before="0" w:after="0" '
                f'w:line="{_tw(max(1.0, table.before))}" w:lineRule="exact"/></w:pPr></w:p>'
            )
        line = '<w:{0} w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        sides = ["top", "left", "bottom", "right", "insideH"]
        if table.inner_vertical:
            sides.append("insideV")
        borders = "".join(line.format(side) for side in sides)
        total = sum(table.columns)
        out.append(
            f'<w:tbl><w:tblPr><w:tblW w:w="{_tw(total)}" w:type="dxa"/>'
            f'<w:tblInd w:w="{_tw(table.left)}" w:type="dxa"/>'
            f"<w:tblBorders>{borders}</w:tblBorders>"
            '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="57" w:type="dxa"/>'
            '<w:right w:w="57" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'
            + "".join(f'<w:gridCol w:w="{_tw(width)}"/>' for width in table.columns)
            + "</w:tblGrid>"
        )
        starts = {(cell.r0, cell.c0): cell for cell in table.cells}
        covering = {}
        for cell in table.cells:
            for r in range(cell.r0 + 1, cell.r1):
                covering[(r, cell.c0)] = cell
        for r, height in enumerate(table.heights):
            out.append(
                f'<w:tr><w:trPr><w:trHeight w:val="{_tw(height)}" w:hRule="atLeast"/></w:trPr>'
            )
            c = 0
            while c < len(table.columns):
                cell = starts.get((r, c))
                merged = None
                if cell is None:
                    merged = covering.get((r, c))
                    if merged is None:
                        c += 1
                        continue
                    cell = merged
                span = cell.c1 - cell.c0
                width = sum(table.columns[cell.c0 : cell.c1])
                props = [f'<w:tcW w:w="{_tw(width)}" w:type="dxa"/>']
                if span > 1:
                    props.append(f'<w:gridSpan w:val="{span}"/>')
                if merged is not None:
                    props.append("<w:vMerge/>")
                elif cell.r1 - cell.r0 > 1:
                    props.append('<w:vMerge w:val="restart"/>')
                if cell.fill:
                    props.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{cell.fill}"/>')
                content = "" if merged is not None else self.items(cell.items, in_cell=True)
                if not content.endswith("</w:p>"):
                    content += '<w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:p>'
                out.append(f"<w:tc><w:tcPr>{''.join(props)}</w:tcPr>{content}</w:tc>")
                c += span
            out.append("</w:tr>")
        out.append("</w:tbl>")
        return "".join(out)

    def items(self, items: list, in_cell: bool = False) -> str:
        out = []
        for item in items:
            if isinstance(item, Para):
                if in_cell:
                    item.before = min(item.before, 6)
                out.append(self.para(item))
            elif isinstance(item, Picture):
                out.append(self.pictures_para([item]))
            elif isinstance(item, list):
                out.append(self.pictures_para(item))
            elif isinstance(item, Table) and not in_cell:
                out.append(self.table(item))
        return "".join(out)


def _section_props(width, height, margins, columns, kind, header_ids=()) -> str:
    top, right, bottom, left = margins
    references = "".join(header_ids)
    orient = ' w:orient="landscape"' if width > height else ""
    if len(columns) > 1:
        widths = [b - a for a, b in columns]
        space = max(6.0, columns[1][0] - columns[0][1])
        cols = (
            f'<w:cols w:num="2" w:space="{_tw(space)}" w:equalWidth="0">'
            + "".join(f'<w:col w:w="{_tw(w)}" w:space="{_tw(space)}"/>' for w in widths[:1])
            + f'<w:col w:w="{_tw(widths[1])}"/></w:cols>'
        )
    else:
        cols = '<w:cols w:space="708"/>'
    return (
        f'<w:sectPr>{references}<w:type w:val="{kind}"/>'
        f'<w:pgSz w:w="{_tw(width)}" w:h="{_tw(height)}"{orient}/>'
        f'<w:pgMar w:top="{_tw(top)}" w:right="{_tw(right)}" w:bottom="{_tw(bottom)}" '
        f'w:left="{_tw(left)}" w:header="{_tw(min(36, top / 2))}" '
        f'w:footer="{_tw(min(36, bottom / 2))}" w:gutter="0"/>'
        f"{cols}</w:sectPr>"
    )


def _margins(layouts: list[PageLayout]) -> dict[tuple[int, int], tuple]:
    """Page margins for each page size: where most pages have their text."""
    by_size: dict[tuple[int, int], list] = {}
    for layout in layouts:
        edges = []
        for band in layout.bands:
            for left, right in band.columns:
                edges.append((left, right))
        if not edges:
            continue
        tops = [
            item.y0
            for band in layout.bands
            for item in (
                band.items if len(band.columns) == 1 else [i for col in band.items for i in col]
            )
            if not isinstance(item, list)
        ]
        bottoms = [
            item.y1
            for band in layout.bands
            for item in (
                band.items if len(band.columns) == 1 else [i for col in band.items for i in col]
            )
            if not isinstance(item, list)
        ]
        key = (round(layout.width), round(layout.height))
        by_size.setdefault(key, []).append(
            (
                min(tops, default=36),
                layout.width - max(right for _left, right in edges),
                layout.height - max(bottoms, default=layout.height - 36),
                min(left for left, _right in edges),
            )
        )
    margins = {}
    for key, found in by_size.items():
        top = statistics.median(item[0] for item in found)
        right = statistics.median(item[1] for item in found)
        bottom = statistics.median(item[2] for item in found)
        left = statistics.median(item[3] for item in found)
        margins[key] = tuple(max(18.0, min(value, 144.0)) for value in (top, right, bottom, left))
    return margins


def _shift(items: Iterable, by: float) -> None:
    for item in items:
        if isinstance(item, list):
            _shift(item, by)
        elif isinstance(item, Para | Picture | Table):
            item.left = max(0.0, item.left + by)


_EMPTY_PARA = '<w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:p>'
_COLUMN_BREAK = (
    '<w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr>'
    '<w:r><w:br w:type="column"/></w:r></w:p>'
)


def _first(items: list):
    first = items[0]
    return first[0] if isinstance(first, list) else first


def _body(writer: _Writer, layouts: list[PageLayout], keep_pages: bool, header_ids) -> str:
    """The body of the document: the pages one after another, with a new
    section (Word's way of changing columns or page size) where they change."""
    margins = _margins(layouts)
    out: list[str] = []
    current: tuple | None = None  # (width, height, margins, columns) of the open section
    current_kind = "nextPage"  # how the open section starts
    closed = 0

    def close(next_kind: str) -> None:
        nonlocal current_kind, closed
        props = _section_props(*current, current_kind, () if closed else header_ids)
        closed += 1
        last = out[-1] if out else ""
        if (
            last.startswith("<w:p><w:pPr>")
            and last.count("<w:p>") == 1
            and "<w:sectPr>" not in last
        ):
            position = last.index("</w:pPr>")
            out[-1] = last[:position] + props + last[position:]
        else:  # after a table, or nothing yet: a tiny paragraph carries it
            out.append(
                '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" '
                f'w:lineRule="exact"/>{props}</w:pPr></w:p>'
            )
        current_kind = next_kind

    first_page = True
    for layout in layouts:
        if not layout.bands:
            continue
        page_margins = margins.get((round(layout.width), round(layout.height)), (36,) * 4)
        text_left = page_margins[3]
        text_right = layout.width - page_margins[1]
        new_size = current is not None and current[:2] != (layout.width, layout.height)
        for index, band in enumerate(layout.bands):
            if len(band.columns) == 1:
                columns = [(text_left, text_right)]
                _shift(band.items, band.columns[0][0] - text_left)
                items = band.items
            else:
                (l0, l1), (r0, r1) = band.columns
                columns = [
                    (text_left, text_left + l1 - l0),
                    (text_left + r0 - l0, min(text_right, text_left + r1 - l0)),
                ]
                items = [*band.items[0], *band.items[1]]
            spec = (layout.width, layout.height, page_margins, columns)
            page_start = index == 0 and not first_page
            if current is None:
                current = spec
            elif new_size and index == 0:
                close("nextPage")
                current = spec
                page_start = False  # the new section starts a new page already
            elif spec[3] != current[3]:
                close("continuous")
                current = spec
            if page_start and keep_pages and items:
                _first(items).page_break = True
            if len(band.columns) == 2 and band.items[0] and band.items[1]:
                out.append(writer.items(band.items[0]))
                out.append(_COLUMN_BREAK)
                out.append(writer.items(band.items[1]))
            else:
                out.append(writer.items(items))
        first_page = False
    if current is None:
        current = (595.0, 842.0, (72.0,) * 4, [(72.0, 523.0)])
        out.append(_EMPTY_PARA)
    elif "".join(out[-1:]).endswith("</w:tbl>"):
        out.append(_EMPTY_PARA)  # Word wants a paragraph after a table at the end
    return "".join(out) + _section_props(*current, current_kind, () if closed else header_ids)


def _merge_across(layouts: list[PageLayout]) -> None:
    """Join the paragraphs marked to go on."""
    areas: list[list] = []
    for layout in layouts:
        for band in layout.bands:
            if len(band.columns) == 1:
                areas.append(band.items)
            else:
                areas.extend(band.items)
    previous_area = None
    for area in areas:
        if previous_area and area and isinstance(area[0], Para) and area[0].goes_on:
            last = previous_area[-1]
            if isinstance(last, Para) and last.can_go_on:
                _join(last.runs, area[0].runs)
                last.lines += area[0].lines
                if last.align == "left" and area[0].align == "both":
                    last.align = "both"
                area.pop(0)
        if area:
            previous_area = area


def _running_xml(
    writer: _Writer, lines: list[tuple[Line, int, bool]], width: float, margins
) -> str:
    """The header or footer: the repeated lines, the page number in place."""
    if not lines:
        return '<w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:p>'
    top, right, _bottom, left = margins
    text_width = width - left - right
    middle, end = text_width / 2, text_width
    rows = _rows([line for line, _page, _numbered in lines])
    numbered = {id(line): (page, flag) for line, page, flag in lines}
    out = []
    for row in rows:
        runs: list[Run] = []
        slot = 0
        for line in row:
            centre = (line.x0 + line.x1) / 2 - left
            want = (
                1
                if abs(centre - middle) < 0.1 * text_width
                else 2
                if line.x1 - left > end - 0.1 * text_width and line.x0 - left > 0.5 * text_width
                else 0
            )
            while slot < want:
                runs.append(Run("\t", line.runs[0].look))
                slot += 1
            page, flag = numbered.get(id(line), (0, False))
            for run in line.runs:
                runs.append(Run(run.text, run.look))
            if flag:
                for run in runs:
                    run.page = page + 1  # type: ignore[attr-defined]
        xml_runs = []
        for run in runs:
            number = getattr(run, "page", None)
            if number is None:
                xml_runs.append(writer.run(run))
                continue
            parts = re.split(rf"(?<!\d)({number})(?!\d)", run.text, maxsplit=1)
            if len(parts) == 3:
                xml_runs.append(writer.run(Run(parts[0], run.look)))
                xml_runs.append(
                    f'<w:fldSimple w:instr=" PAGE ">{writer.run(Run(parts[1], run.look))}'
                    "</w:fldSimple>"
                )
                xml_runs.append(writer.run(Run(parts[2], run.look)))
            else:
                xml_runs.append(writer.run(run))
        tabs = (
            f'<w:tabs><w:tab w:val="center" w:pos="{_tw(middle)}"/>'
            f'<w:tab w:val="right" w:pos="{_tw(end)}"/></w:tabs>'
        )
        out.append(
            f'<w:p><w:pPr>{tabs}<w:spacing w:before="0" w:after="0"/></w:pPr>'
            f"{''.join(xml_runs)}</w:p>"
        )
    return "".join(out)


def _styles(body_size: float, body_font: str) -> str:
    font = _x(body_font)
    half = round(body_size * 2)
    headings = "".join(
        f'<w:style w:type="paragraph" w:styleId="Heading{level}"><w:name w:val="heading {level}"/>'
        '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/>'
        f'<w:pPr><w:keepNext/><w:keepLines/><w:outlineLvl w:val="{level - 1}"/></w:pPr></w:style>'
        for level in (1, 2, 3)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{_W}"><w:docDefaults><w:rPrDefault><w:rPr>'
        f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>'
        f'<w:sz w:val="{half}"/><w:szCs w:val="{half}"/></w:rPr></w:rPrDefault>'
        '<w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
        "</w:pPrDefault></w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
        "<w:qFormat/></w:style>"
        f"{headings}"
        '<w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont">'
        '<w:name w:val="Default Paragraph Font"/><w:uiPriority w:val="1"/><w:semiHidden/></w:style>'
        '<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/>'
        '<w:basedOn w:val="DefaultParagraphFont"/><w:rPr><w:color w:val="0563C1"/>'
        '<w:u w:val="single"/></w:rPr></w:style>'
        '<w:style w:type="table" w:default="1" w:styleId="TableNormal">'
        '<w:name w:val="Normal Table"/>'
        '<w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/>'
        '<w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/>'
        '<w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
        "</w:styles>"
    )


_SETTINGS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:settings xmlns:w="{_W}"><w:defaultTabStop w:val="709"/>'
    '<w:characterSpacingControl w:val="doNotCompress"/><w:compat>'
    '<w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" '
    'w:val="15"/></w:compat></w:settings>'
)


def _core(title: str, author: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
        'core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{_x(title)}</dc:title><dc:creator>{_x(author)}</dc:creator>"
        "</cp:coreProperties>"
    )


def _content_types(media: _Media, header: bool, footer: bool) -> str:
    kinds = {name.rsplit(".", 1)[1] for name in media.data}
    defaults = "".join(
        f'<Default Extension="{kind}" ContentType="image/{kind}"/>' for kind in sorted(kinds)
    )
    main = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    overrides = [
        f'<Override PartName="/word/document.xml" ContentType="{main}.document.main+xml"/>',
        f'<Override PartName="/word/styles.xml" ContentType="{main}.styles+xml"/>',
        f'<Override PartName="/word/settings.xml" ContentType="{main}.settings+xml"/>',
        '<Override PartName="/docProps/core.xml" '
        'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
    ]
    if header:
        overrides.append(
            f'<Override PartName="/word/header1.xml" ContentType="{main}.header+xml"/>'
        )
    if footer:
        overrides.append(
            f'<Override PartName="/word/footer1.xml" ContentType="{main}.footer+xml"/>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f"{defaults}{''.join(overrides)}</Types>"
    )


_PACKAGE_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="word/document.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/'
    'metadata/core-properties" Target="docProps/core.xml"/>'
    "</Relationships>"
)


def _document_rels(writer: _Writer) -> str:
    rows = [
        f'<Relationship Id="rId1" Type="{_REL}/styles" Target="styles.xml"/>',
        f'<Relationship Id="rId2" Type="{_REL}/settings" Target="settings.xml"/>',
    ]
    for identifier, kind, target, external in writer.relations:
        mode = ' TargetMode="External"' if external else ""
        rows.append(f'<Relationship Id="{identifier}" Type="{kind}" Target="{_x(target)}"{mode}/>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{''.join(rows)}</Relationships>"
    )


# ---- the conversion --------------------------------------------------------


def convert(
    doc,
    pages: list[int],
    annotations: bool = True,
    keep_pages: bool = False,
    progress: Progress | None = None,
) -> tuple[dict[str, bytes], list[int]]:
    """The parts of the .docx for ``pages`` of the open ``doc``, and the
    pages that had no text (scanned and not recognised)."""
    media = _Media()
    running = _find_running(doc, pages)
    layouts: list[PageLayout] = []
    empty: list[int] = []
    for done, number in enumerate(pages):
        _check(progress, done, len(pages) + 1)
        try:
            layout = layout_page(doc, number, running, media, annotations)
        except ExportError:
            raise
        except Exception:  # an odd page: its text alone, rather than nothing
            layout = _plain_page(doc, number)
        if not layout.has_text:
            empty.append(number)
        layouts.append(layout)
    _check(progress, len(pages), len(pages) + 1)
    paras = _all_paras(layouts)
    body_size, body_font = _headings(paras)
    if not keep_pages:
        _join_across(layouts)
        _merge_across(layouts)
    writer = _Writer(media, body_size, body_font)
    margins = next(iter(_margins(layouts).values()), (72, 72, 72, 72))
    width = running.page_width or (layouts[0].width if layouts else 595)
    header_ids = []
    parts: dict[str, bytes] = {}
    if running.header:
        identifier = writer.relation(f"{_REL}/header", "header1.xml")
        header_ids.append(f'<w:headerReference w:type="default" r:id="{identifier}"/>')
        parts["word/header1.xml"] = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr {_NAMESPACES}>'
            f"{_running_xml(writer, running.header, width, margins)}</w:hdr>"
        ).encode()
    if running.footer:
        identifier = writer.relation(f"{_REL}/footer", "footer1.xml")
        header_ids.append(f'<w:footerReference w:type="default" r:id="{identifier}"/>')
        parts["word/footer1.xml"] = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {_NAMESPACES}>'
            f"{_running_xml(writer, running.footer, width, margins)}</w:ftr>"
        ).encode()
    body = _body(writer, layouts, keep_pages, header_ids)
    parts["word/document.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {_NAMESPACES}>'
        f"<w:body>{body}</w:body></w:document>"
    ).encode()
    metadata = doc.metadata or {}
    title = metadata.get("title") or Path(doc.name or "documento").stem
    parts["word/styles.xml"] = _styles(body_size, body_font).encode()
    parts["word/settings.xml"] = _SETTINGS.encode()
    parts["word/_rels/document.xml.rels"] = _document_rels(writer).encode()
    parts["docProps/core.xml"] = _core(title, metadata.get("author") or "").encode()
    parts["_rels/.rels"] = _PACKAGE_RELS.encode()
    parts["[Content_Types].xml"] = _content_types(
        media, "word/header1.xml" in parts, "word/footer1.xml" in parts
    ).encode()
    for name, data in media.data.items():
        parts[f"word/media/{name}"] = data
    return parts, empty


def _plain_page(doc, number: int) -> PageLayout:
    page = doc[number]
    lines = _lines(page, page.rotation_matrix, _Marks())
    if not lines:
        return PageLayout(number, page.rect.width, page.rect.height, [], False)
    left = min(line.x0 for line in lines)
    right = max(line.x1 for line in lines)
    items = _flow(lines, [], left, right, min(line.y0 for line in lines))
    return PageLayout(
        number, page.rect.width, page.rect.height, [Band(items, [(left, right)])], True
    )


def export_word(
    source: Source,
    pages: list[int],
    target: Path,
    annotations: bool = True,
    keep_pages: bool = False,
    progress: Progress | None = None,
) -> tuple[Path, list[int]]:
    """``pages`` of the document as a Word document (.docx) in ``target``
    (« (2)» added if it is taken). Returns the file written and the pages
    that had no text (scanned and not recognised yet). Raises ExportError
    (or CombineError if the document cannot be read)."""
    with _open(source) as doc:
        parts, empty = convert(doc, pages, annotations, keep_pages, progress)
    target = free_name(Path(target))
    temporary = target.with_name(f".{target.name}.tmp")
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
            for name in ("[Content_Types].xml", "_rels/.rels"):
                out.writestr(name, parts.pop(name))
            for name, data in parts.items():
                stored = name.startswith("word/media/")  # pictures are packed already
                out.writestr(
                    name, data, compress_type=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
                )
    except Exception as error:
        temporary.unlink(missing_ok=True)
        raise ExportError(f"{target.name} cannot be written: {error}") from error
    _replace(temporary, target)
    if progress is not None:
        progress(len(pages) + 1, len(pages) + 1)
    return target, empty
