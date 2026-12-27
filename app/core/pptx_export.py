"""«Pasar a PowerPoint»: the pages of a PDF as slides (.pptx) to edit.

Each page is a slide with the look of the page: its texts in boxes that can be
written on, with their letters, colours and lists; its pictures, each one
apart; its tables; and its lines and coloured shapes, drawn as shapes. A page
with too many drawings for that (a map, shades of colour) keeps them all
together in a picture behind the texts. A scanned page nobody has recognised
stays as its picture, and is told.
"""

import hashlib
import math
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from app.core.combine import Source, _open, free_name
from app.core.export import ExportError, Progress, _check, _replace
from app.core.word_export import (
    _BAD_XML,
    LIST_START,
    SCAN_DPI,
    Line,
    Look,
    Para,
    Picture,
    Run,
    Table,
    _cell_items,
    _emu,
    _hex,
    _is_bold,
    _is_italic,
    _lines,
    _marks,
    _Media,
    _merge_justified,
    _norm,
    _paragraphs,
    _pictures,
    _smaller,
    _split_runs_at,
    _tables,
    _with_written,
    _x,
    font_name,
)

MOST_SHAPES = 300  # drawings of a page: with more they go together in a picture
MOST_PARTS = 4000  # lines and curves of all of them
BACKGROUND_DPI = 200
LOOK_DPI = 40  # to see if a picture is seen whole in its page
SMALLEST_SIDE, LARGEST_SIDE = 72.0, 4032.0  # points a slide can measure
BULLETS = "•·▪◦‣■□►✓–—-*●○◆❖➢➤"
_BULLET = re.compile(rf"^([{re.escape(BULLETS)}])\s+")
_NUMBER = re.compile(r"^(\(?)(\d{1,3}|[a-zA-Z])([.)])\s+")
_MAIN = "http://schemas.openxmlformats.org/presentationml/2006/main"
_DRAW = "http://schemas.openxmlformats.org/drawingml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACK = "http://schemas.openxmlformats.org/package/2006"
_NS = f'xmlns:a="{_DRAW}" xmlns:r="{_REL}" xmlns:p="{_MAIN}"'
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_KIND = "application/vnd.openxmlformats-officedocument.presentationml"


class _Pictures(_Media):
    """The pictures of the presentation, each different one once."""

    def add(self, _key, data: bytes, extension: str) -> str:
        return super().add(hashlib.sha256(data).digest(), data, extension)


# ---- what a slide is made of -----------------------------------------------


@dataclass
class TextBox:
    paras: list[Para]
    x0: float
    y0: float
    x1: float
    y1: float
    rows: int = 1  # lines of the page it takes
    turn: float = 0.0  # degrees, clockwise
    title: bool = False
    marks: dict[int, float] = field(default_factory=dict)  # paragraph → where its bullet is

    @property
    def text(self) -> str:
        return "\n".join(para.text for para in self.paras)


@dataclass
class Shape:
    x0: float
    y0: float
    x1: float
    y1: float
    parts: list  # as PyMuPDF gives them, in points of the page
    fill: str | None = None  # its colour («» is black), None: not filled
    line: str | None = None
    width: float = 0.0
    dashed: bool = False
    fill_seen: float = 1.0
    line_seen: float = 1.0
    closed: bool = False


@dataclass
class Slide:
    number: int
    width: float
    height: float
    background: str = ""  # a colour
    things: list = field(default_factory=list)  # from back to front
    has_text: bool = True


# ---- reading a page --------------------------------------------------------


def _bare(doc, number: int):
    """The page alone in a document of its own, without its letters nor what
    the user wrote on it: to draw what is left."""
    import pymupdf

    from app.core.page_orders import copy_pages

    alone = pymupdf.open()
    copy_pages(doc, alone, [number])
    page = alone[0]
    for annot in list(page.annots() or []):
        page.delete_annot(annot)
    page.add_redact_annot(page.rect * page.derotation_matrix, fill=False, cross_out=False)
    page.apply_redactions(
        images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE
    )
    return alone


def _hidden_text(page) -> bool:
    """The letters are the invisible ones of a scanned page already recognised."""
    seen = hidden = 0
    for span in page.get_texttrace():
        letters = len(span["chars"])
        if span["type"] == 3 or span.get("opacity", 1) == 0:
            hidden += letters
        else:
            seen += letters
    return hidden > 3 * seen


def _turned_boxes(page, matrix) -> list[TextBox]:
    """The lines that do not go from left to right, each in a turned box."""
    import pymupdf

    found = []
    linear = pymupdf.Matrix(matrix.a, matrix.b, matrix.c, matrix.d, 0, 0)
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for line in block.get("lines", ()):
            way = pymupdf.Point(line["dir"]) * linear
            if abs(way.y) <= 0.1 and way.x >= 0:
                continue
            runs = []
            for span in line["spans"]:
                text = _BAD_XML.sub("", span["text"])
                if text:
                    look = Look(
                        font_name(span["font"]),
                        round(span["size"] * 2) / 2,
                        _is_bold(span),
                        _is_italic(span),
                        _hex(span["color"]),
                    )
                    runs.append(Run(text, look))
            if not "".join(run.text for run in runs).strip():
                continue
            size = max(run.look.size for run in runs)
            box = _norm(line["bbox"], matrix)
            tall = size * 1.2
            across, down = abs(way.x), abs(way.y)
            # its length, from the box it takes once turned
            long = max(
                (box.width - tall * down) / across if across > 0.3 else 0,
                (box.height - tall * across) / down if down > 0.3 else 0,
                size,
            )
            cx, cy = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
            para = Para(runs, 0, 0, long, tall, size, False)
            found.append(
                TextBox(
                    [para],
                    cx - long / 2,
                    cy - tall / 2,
                    cx + long / 2,
                    cy + tall / 2,
                    turn=math.degrees(math.atan2(way.y, way.x)) % 360,
                )
            )
    return found


def _is_mark(line: Line) -> bool:
    """A bullet or a number alone, away from its text."""
    return bool(LIST_START.match(line.text.strip() + " x")) and len(line.text.strip()) <= 5


def _marks_joined(lines: list[Line]) -> list[Line]:
    """The bullets given apart, joined to the line they belong to."""
    out = []
    taken: set[int] = set()
    for mark in lines:
        if not _is_mark(mark):
            continue
        middle = (mark.y0 + mark.y1) / 2
        best = None
        for line in lines:
            if line is mark or id(line) in taken or _is_mark(line):
                continue
            near = 0 <= line.x0 - mark.x1 < 4 * line.size
            if near and line.y0 <= middle <= line.y1 and (best is None or line.x0 < best.x0):
                best = line
        if best is None:
            continue
        head = [Run(run.text, run.look, run.x0, run.x1) for run in mark.runs]
        head[-1].text = head[-1].text.rstrip() + " "
        # it starts where its text does: the others of the paragraph start there
        for run in head:
            run.x0 = run.x1 = best.x0
        taken |= {id(mark), id(best)}
        out.append(Line(head + best.runs, best.y0, best.y1, best.block, mark.x0))
    return out + [line for line in lines if id(line) not in taken]


def _goes_with(above: Line, line: Line) -> bool:
    """The line is the one after ``above`` in the same box."""
    size = max(above.size, line.size) or 1
    if min(above.size, line.size) < 0.7 * size:
        return False
    gap = line.y0 - above.y1
    # Another size of letter is another thing (a title and its text) unless
    # they are close, as the levels of a list are.
    alike = min(above.size, line.size) > 0.85 * size
    if not -0.5 * size < gap < (0.9 if alike else 0.4) * size:
        return False
    if line.y0 <= above.y0:
        return False
    same_left = abs(above.x0 - line.x0) < 2.5 * size
    same_middle = abs(above.x0 + above.x1 - line.x0 - line.x1) < 2 * size
    return (same_left or same_middle) and min(above.x1, line.x1) > max(above.x0, line.x0)


def _boxes(lines: list[Line]) -> list[TextBox]:
    """The lines of the page in text boxes, as a person would have made them."""
    groups: list[list[Line]] = []
    for line in sorted(_marks_joined(lines), key=lambda line: (line.y0, line.x0)):
        fitting = [group for group in groups if _goes_with(group[-1], line)]
        if fitting:
            min(fitting, key=lambda group: abs(group[-1].x0 - line.x0)).append(line)
        else:
            groups.append([line])
    found = []
    for group in groups:
        left = min(line.x0 for line in group)
        right = max(line.x1 for line in group)
        paras = _paragraphs(group, left, right)
        if not paras:
            continue
        if len(group) > 1:
            _align(paras, group, left, right)
        _spaces(paras)
        apart = [line for line in group if line.mark_x is not None]
        marks = {
            place: line.mark_x
            for place, para in enumerate(paras)
            for line in apart
            if abs(line.y0 - para.y0) < 0.1
        }
        found.append(
            TextBox(
                paras,
                min([left, *marks.values()]),
                min(line.y0 for line in group),
                right,
                max(line.y1 for line in group),
                rows=len(group),
                marks=marks,
            )
        )
    return found


def _spaces(paras: list[Para]) -> None:
    """The room above each paragraph so that it starts where it did. Without
    its own distance between lines, a line takes about 1.17 sizes."""
    for before, para in zip(paras, paras[1:], strict=False):
        tall = para.pitch if para.lines > 1 and para.pitch else 1.17 * para.size
        last = before.y0 + (before.lines - 1) * before.pitch  # where its last line starts
        if before.lines > 1 and not before.pitch:
            last = before.y1 - 1.17 * before.size
        para.before = max(0.0, para.y0 - last - tall)


def _align(paras: list[Para], lines: list[Line], left: float, right: float) -> None:
    """Lines of a slide are often short: they are centred or at the right if
    all of them are, whatever each one alone looks like."""
    reaching = sum(right - line.x1 < 0.15 * line.size for line in lines)
    if any(para.align == "both" for para in paras):
        if reaching >= 2:
            return
        for para in paras:  # one line is the longest: that does not make it justified
            para.align = "left" if para.align == "both" else para.align
    lefts = [line.x0 - left for line in lines]
    rights = [right - line.x1 for line in lines]
    size = lines[0].size or 1
    if max(lefts) < 0.3 * size:
        kind = "left"
    elif max(rights) < 0.3 * size:
        kind = "right"
    elif max(abs(a - b) for a, b in zip(lefts, rights, strict=True)) < size:
        kind = "center"
    else:
        return
    for para in paras:
        para.align = kind
        if kind != "left":
            para.left = para.first = para.right = 0


def _shapes(page, matrix, drawings, tables: list[Table]) -> tuple[str, list[Shape]]:
    """The colour of the page and its drawings as shapes, in their order."""
    background = ""
    found: list[Shape] = []
    area = page.rect
    for item in drawings:
        rect = _norm(item["rect"], matrix)
        inside = any(
            table.x0 - 2 <= rect.x0
            and rect.x1 <= table.x1 + 2
            and table.y0 - 2 <= rect.y0
            and rect.y1 <= table.y1 + 2
            for table in tables
        )
        if inside:
            continue
        kind = item.get("type") or ""
        fill = _hex(item.get("fill")) if "f" in kind and item.get("fill") is not None else None
        line = _hex(item.get("color")) if "s" in kind and item.get("color") is not None else None
        if fill is None and line is None:
            continue
        seen = item.get("fill_opacity")
        seen = 1.0 if seen is None else seen
        whole = (
            rect.x0 <= area.x0 + 2
            and rect.y0 <= area.y0 + 2
            and rect.x1 >= area.x1 - 2
            and rect.y1 >= area.y1 - 2
        )
        plain = fill is not None and line is None and seen > 0.99 and _is_box(item["items"])
        if whole and plain and not found:
            background = fill or "000000"
            continue
        rect = rect & (area + (-20, -20, 20, 20))
        if rect.is_infinite or rect.x1 < rect.x0 or rect.y1 < rect.y0:
            continue
        line_seen = item.get("stroke_opacity")
        dashes = (item.get("dashes") or "").strip()
        found.append(
            Shape(
                rect.x0,
                rect.y0,
                rect.x1,
                rect.y1,
                [_turned_part(part, matrix) for part in item["items"]],
                fill,
                line,
                item.get("width") or 0.0,
                bool(dashes) and not dashes.startswith("[]") and not dashes.startswith("[ ]"),
                seen,
                1.0 if line_seen is None else line_seen,
                bool(item.get("closePath")),
            )
        )
    return background, found


def _is_box(parts) -> bool:
    """A drawing that is only a straight rectangle."""
    if len(parts) == 1 and parts[0][0] in ("re", "qu"):
        return True
    return 4 <= len(parts) <= 5 and all(
        part[0] == "l" and (abs(part[1].x - part[2].x) < 0.1 or abs(part[1].y - part[2].y) < 0.1)
        for part in parts
    )


def _turned_part(part, matrix):
    import pymupdf

    kind = part[0]
    if kind == "re":
        quad = pymupdf.Rect(part[1]).quad * matrix
        return ("qu", (quad.ul, quad.ur, quad.lr, quad.ll))
    if kind == "qu":
        quad = part[1] * matrix
        return ("qu", (quad.ul, quad.ur, quad.lr, quad.ll))
    return (kind, tuple(pymupdf.Point(point) * matrix for point in part[1:]))


def _order(page, matrix) -> list[tuple[str, tuple]]:
    """What the page draws, one after the other: (kind, where)."""
    return [(kind, tuple(_norm(box, matrix))) for kind, box in page.get_bboxlog()]


def _seen_whole(bare_page, picture: Picture, data: bytes) -> bool:
    """The picture is seen in the page as it is: not cut nor behind anything."""
    import pymupdf

    try:
        clip = pymupdf.Rect(picture.x0, picture.y0, picture.x1, picture.y1)
        zoom = min(LOOK_DPI / 72, 120 / max(1, clip.width, clip.height))
        seen = bare_page.get_pixmap(
            matrix=pymupdf.Matrix(zoom, zoom), clip=clip, colorspace=pymupdf.csGRAY, annots=False
        )
        own = pymupdf.Pixmap(data)
        if own.alpha:
            clear = own.samples[own.n - 1 :: own.n]
            if sum(clear) < 0.9 * 255 * len(clear):
                return True  # what is behind is seen through it: it cannot be compared
            own = pymupdf.Pixmap(own, 0)
        if own.colorspace is None or own.colorspace.n != 1:
            own = pymupdf.Pixmap(pymupdf.csGRAY, own)
        own = pymupdf.Pixmap(own, seen.width, seen.height)
    except Exception:  # cannot be told: as it is
        return True
    one, other = seen.samples, own.samples
    if not one or len(one) != len(other):
        return True
    far = sum(abs(a - b) > 60 for a, b in zip(one, other, strict=True))
    return far < 0.003 * len(one)


def _as_seen(bare_page, box, media: _Media, dpi: int = BACKGROUND_DPI) -> str:
    return media.add(None, *_smaller(bare_page.get_pixmap(clip=box, dpi=dpi, annots=False)))


def _drawn_by_hand(page, matrix, media: _Media) -> list[Picture]:
    """The drawings, shapes and stamps the user put on the page, as they look."""
    import pymupdf

    kinds = [
        pymupdf.PDF_ANNOT_INK,
        pymupdf.PDF_ANNOT_LINE,
        pymupdf.PDF_ANNOT_SQUARE,
        pymupdf.PDF_ANNOT_CIRCLE,
        pymupdf.PDF_ANNOT_POLYGON,
        pymupdf.PDF_ANNOT_POLY_LINE,
        pymupdf.PDF_ANNOT_STAMP,
    ]
    found = []
    for annot in page.annots(types=kinds) or []:
        try:
            box = _norm(annot.rect, matrix)
            pix = annot.get_pixmap(dpi=BACKGROUND_DPI, alpha=True)
            if box.is_empty:
                continue
            name = media.add(None, pix.tobytes("png"), "png")
            found.append(Picture(box.x0, box.y0, box.x1, box.y1, name))
        except Exception:  # one that cannot be drawn is left out
            continue
    return found


def _real_tables(page, matrix, drawings, lines: list[Line]) -> list[Table]:
    """Tables drawn with lines, with something in most of their cells (two
    boxes side by side in a slide are not a table)."""
    found = []
    for table in _tables(page, matrix, drawings):
        if len(table.columns) < 2 or len(table.heights) < 2:
            continue
        xs, ys = table.edges
        full = 0
        for cell in table.cells:
            full += any(
                xs[cell.c0] <= (line.x0 + line.x1) / 2 <= xs[cell.c1]
                and ys[cell.r0] <= (line.y0 + line.y1) / 2 <= ys[cell.r1]
                for line in _split_runs_at(lines, [table])
            )
        if full >= 0.5 * len(table.cells):
            found.append(table)
    return found


def _within(line: Line, box) -> bool:
    return (
        box.x0 - 1 <= (line.x0 + line.x1) / 2 <= box.x1 + 1
        and box.y0 - 1 <= (line.y0 + line.y1) / 2 <= box.y1 + 1
    )


def read_slide(doc, number: int, media: _Media, annotations: bool = True) -> Slide:
    """Everything on one page, from what is behind to what is in front."""
    page = doc[number]
    matrix = page.rotation_matrix
    area = page.rect
    slide = Slide(number, area.width, area.height)
    marks = _marks(page, matrix, annotations)
    lines = _merge_justified(_lines(page, matrix, marks))
    lines = _with_written(page, matrix, lines, annotations)
    turned = _turned_boxes(page, matrix)
    written = sum(len(line.text.strip()) for line in lines) + sum(len(b.text) for b in turned)
    slide.has_text = written >= 3
    hidden = slide.has_text and _hidden_text(page)
    bare = _bare(doc, number)
    try:
        order = _order(bare[0], matrix)
        drawings = bare[0].get_drawings() if any("path" in kind for kind, _box in order) else []
        shaded = any(kind == "fill-shade" for kind, _box in order)
        busy = (
            shaded
            or len(drawings) > MOST_SHAPES
            or sum(len(item["items"]) for item in drawings) > MOST_PARTS
        )
        behind: list[tuple[int, object]] = []  # (place in the drawing order, thing)
        tables: list[Table] = []
        if hidden:
            pass  # recognised: its letters, not the photo of them too
        elif busy:
            name = _as_seen(bare[0], area, media)
            behind.append((0, Picture(area.x0, area.y0, area.x1, area.y1, name)))
        else:
            tables = _real_tables(page, matrix, drawings, lines) if drawings else []
            slide.background, shapes = _shapes(page, matrix, drawings, tables)
            seqnos = [item.get("seqno", 0) for item in drawings]
            by_box = {}
            for place, item in enumerate(drawings):
                by_box.setdefault(tuple(round(v) for v in _norm(item["rect"], matrix)), []).append(
                    seqnos[place]
                )
            for shape in shapes:
                key = tuple(round(v) for v in (shape.x0, shape.y0, shape.x1, shape.y1))
                places = by_box.get(key)
                behind.append((places.pop(0) if places else 0, shape))
            places = [(at, box) for at, (kind, box) in enumerate(order) if "image" in kind]
            for picture in _pictures(bare, bare[0], matrix, media, False):
                spot = (picture.x0, picture.y0, picture.x1, picture.y1)
                at = min(
                    places,
                    key=lambda place: sum(abs(a - b) for a, b in zip(place[1], spot, strict=True)),
                    default=(0, spot),
                )[0]
                if not _seen_whole(bare[0], picture, media.data[picture.media]):
                    import pymupdf

                    dpi = SCAN_DPI if not slide.has_text else BACKGROUND_DPI
                    picture.media = _as_seen(bare[0], pymupdf.Rect(spot), media, dpi)
                behind.append((at, picture))
    finally:
        bare.close()
    behind.sort(key=lambda item: item[0])
    slide.things = [thing for _at, thing in behind]
    if tables:
        pieces = _split_runs_at(lines, tables)
        for table in tables:
            _cell_items(table, [line for line in pieces if _within(line, table)], [])
            _dress(table, drawings, matrix)
        lines = [line for line in pieces if not any(_within(line, table) for table in tables)]
        slide.things += tables
    boxes = _boxes(lines)
    _title(boxes, area.height)
    slide.things += boxes + turned
    if annotations:
        slide.things += _drawn_by_hand(page, matrix, media)
    return slide


def _dress(table: Table, drawings, matrix) -> None:
    """The colour and the width of the lines of a table."""
    looks: Counter = Counter()
    for item in drawings:
        rect = _norm(item["rect"], matrix)
        if rect.x0 < table.x0 - 2 or rect.x1 > table.x1 + 2:
            continue
        if rect.y0 < table.y0 - 2 or rect.y1 > table.y1 + 2:
            continue
        if item.get("color") is not None and "s" in (item.get("type") or ""):
            looks[(_hex(item["color"]), round(item.get("width") or 0.5, 2))] += 1
        elif item.get("fill") is not None and min(rect.width, rect.height) < 3:
            looks[(_hex(item["fill"]), round(min(rect.width, rect.height), 2))] += 1
    table.look = looks.most_common(1)[0][0] if looks else None


def _title(boxes: list[TextBox], height: float) -> None:
    """The box with the biggest letters, if it is above and short, is the
    title of the slide: PowerPoint names the slide with it."""
    if not boxes:
        return
    biggest = max(boxes, key=lambda box: max(para.size for para in box.paras))
    size = max(para.size for para in biggest.paras)
    others = [para.size for box in boxes if box is not biggest for para in box.paras]
    short = biggest.rows <= 3 and len(biggest.text) < 200
    if biggest.y0 < 0.5 * height and short and size > 1.15 * max(others, default=0):
        biggest.title = True


# ---- writing the slides ----------------------------------------------------


class _Writer:
    def __init__(self, media: _Media, scale: float, dx: float, dy: float) -> None:
        self.media = media
        self.scale, self.dx, self.dy = scale, dx, dy
        self.relations: list[tuple[str, str, bool]] = []  # kind, target, external
        self.last = 1  # the group of all is the first one

    def relation(self, kind: str, target: str, external: bool = False) -> str:
        wanted = (kind, target, external)
        if wanted not in self.relations:
            self.relations.append(wanted)
        return f"rId{self.relations.index(wanted) + 2}"  # 1 is the layout

    def place(self, x0: float, y0: float, x1: float, y1: float, turn: float = 0) -> str:
        rot = f' rot="{round(turn * 60000)}"' if turn else ""
        return (
            f'<a:xfrm{rot}><a:off x="{_emu(self.dx + x0 * self.scale)}" '
            f'y="{_emu(self.dy + y0 * self.scale)}"/>'
            f'<a:ext cx="{max(0, _emu((x1 - x0) * self.scale))}" '
            f'cy="{max(0, _emu((y1 - y0) * self.scale))}"/></a:xfrm>'
        )

    def named(self, name: str, extra: str = "") -> str:
        self.last += 1
        return f'<p:cNvPr id="{self.last}" name="{_x(name)} {self.last}"{extra}/>'

    def thing(self, thing) -> str:
        if isinstance(thing, TextBox):
            return self.box(thing)
        if isinstance(thing, Picture):
            return self.picture(thing)
        if isinstance(thing, Table):
            return self.table(thing)
        return self.shape(thing)

    # -- letters

    def run(self, run: Run) -> str:
        look = run.look
        size = look.size * (1.5 if look.sup or look.sub else 1) * self.scale
        attributes = [f'sz="{max(100, min(400000, round(size * 100)))}"']
        attributes.append(f'b="{int(look.bold)}" i="{int(look.italic)}"')
        if look.underline:
            attributes.append('u="sng"')
        if look.strike:
            attributes.append('strike="sngStrike"')
        if look.sup:
            attributes.append('baseline="30000"')
        elif look.sub:
            attributes.append('baseline="-25000"')
        inside = _filled(look.color)
        if look.fill:
            inside += f'<a:highlight><a:srgbClr val="{look.fill}"/></a:highlight>'
        if look.underline:
            inside += f"<a:uFill>{_filled(look.underline)}</a:uFill>"
        font = _x(look.font or "Arial")
        inside += f'<a:latin typeface="{font}"/><a:cs typeface="{font}"/>'
        if look.link:
            inside += f'<a:hlinkClick r:id="{self.relation("hyperlink", look.link, True)}"/>'
        head = " ".join(attributes)
        out = []
        for piece in re.split(r"(\n)", run.text):
            if piece == "\n":
                out.append(f"<a:br><a:rPr {head}/></a:br>")
            elif piece:
                out.append(f"<a:r><a:rPr {head}>{inside}</a:rPr><a:t>{_x(piece)}</a:t></a:r>")
        return "".join(out)

    def paras(
        self, paras: list[Para], left: float, numbers: bool = True, marks: dict | None = None
    ) -> str:
        out = []
        kind_before = None
        start = 1
        # «1.» with the lines after it back at the margin is not a list of PowerPoint
        numbers = numbers and not any(
            _NUMBER.match(para.text) and para.lines > 1 and para.first > 0 for para in paras
        )
        for place, para in enumerate(paras):
            runs = [Run(run.text, run.look, run.x0, run.x1) for run in para.runs]
            align = {"center": "ctr", "right": "r", "both": "just"}.get(para.align, "l")
            attributes = [f'algn="{align}"']
            marker = "<a:buNone/>"
            text = para.text
            bullet = _BULLET.match(text)
            number = _NUMBER.match(text) if numbers and not bullet else None
            if align in ("l", "just") and (bullet or number) and "\t" not in text:
                found = bullet or number
                _cut(runs, found.end())
                start_at = (marks or {}).get(place, para.x0)
                hang = para.x0 - start_at
                if hang < 0.4 * para.size:
                    hang = 1.1 * para.size
                inwards = start_at - left
                if inwards > 0.5 * para.size:
                    attributes.append(f'lvl="{min(8, round(inwards / (1.5 * para.size)) or 1)}"')
                attributes.append(
                    f'marL="{_emu((inwards + hang) * self.scale)}" '
                    f'indent="{-_emu(hang * self.scale)}"'
                )
                if bullet:
                    marker = f'<a:buFont typeface="Arial"/><a:buChar char="{_x(bullet.group(1))}"/>'
                    kind_before = None
                else:
                    kind, value = _numbering(number)
                    if kind != kind_before:
                        start = value
                    kind_before = kind
                    marker = (
                        f'<a:buFont typeface="+mj-lt"/><a:buAutoNum type="{kind}" '
                        f'startAt="{start}"/>'
                    )
            else:
                kind_before = None
                if align in ("l", "just") and (para.left or para.first):
                    attributes.append(f'marL="{max(0, _emu(para.left * self.scale))}"')
                    first = max(-para.left, para.first)
                    attributes.append(f'indent="{_emu(first * self.scale)}"')
            pitch = para.pitch or 0
            if para.lines > 1 and pitch > 0.8 * para.size:
                spacing = f'<a:lnSpc><a:spcPts val="{round(pitch * self.scale * 100)}"/></a:lnSpc>'
            else:
                spacing = '<a:lnSpc><a:spcPct val="100000"/></a:lnSpc>'
            before = max(0.0, para.before) * self.scale if place else 0
            spacing += f'<a:spcBef><a:spcPts val="{round(before * 100)}"/></a:spcBef>'
            spacing += '<a:spcAft><a:spcPts val="0"/></a:spcAft>'
            tabs = "".join(
                f'<a:tab pos="{max(0, _emu((stop[0] - left) * self.scale))}" '
                f'algn="{"r" if stop[1] == "right" else "l"}"/>'
                for stop in para.tabs
            )
            if tabs:
                tabs = f"<a:tabLst>{tabs}</a:tabLst>"
            out.append(
                f"<a:p><a:pPr {' '.join(attributes)}>{spacing}{marker}{tabs}</a:pPr>"
                f"{''.join(self.run(run) for run in runs if run.text)}</a:p>"
            )
        return "".join(out) or "<a:p/>"

    def box(self, box: TextBox) -> str:
        # Another font may be a little wider: a line alone never wraps, and
        # the others get some more room.
        alone = box.rows == 1
        align = box.paras[0].align
        extra = 0 if alone or box.turn else 0.02 * (box.x1 - box.x0) + 1
        if alone and box.title:  # not every program lets a title not wrap
            alone, extra = False, 0.1 * (box.x1 - box.x0) + box.paras[0].size
        x0, x1 = box.x0, box.x1 + extra
        if align == "center":
            x0 -= extra
        elif align == "right":
            x0, x1 = box.x0 - extra, box.x1
        first = box.paras[0]
        # With a distance of its own, what a line has over its letters goes above.
        up = max(0.0, first.pitch - 1.2 * first.size) if first.lines > 1 else 0.0
        if box.title:
            kind = '<p:nvPr><p:ph type="title"/></p:nvPr>'
            head = self.named("Título") + "<p:cNvSpPr/>" + kind
        else:
            head = self.named("Texto") + '<p:cNvSpPr txBox="1"/><p:nvPr/>'
        anchor = "ctr" if box.turn else "t"
        return (
            f"<p:sp><p:nvSpPr>{head}</p:nvSpPr><p:spPr>"
            f"{self.place(x0, box.y0 - up, x1, box.y1, box.turn)}"
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            f'<p:txBody><a:bodyPr wrap="{"none" if alone else "square"}" lIns="0" tIns="0" '
            f'rIns="0" bIns="0" anchor="{anchor}"><a:noAutofit/></a:bodyPr><a:lstStyle/>'
            f"{self.paras(box.paras, box.x0, marks=box.marks)}</p:txBody></p:sp>"
        )

    # -- pictures, shapes and tables

    def picture(self, picture: Picture) -> str:
        identifier = self.relation("image", f"../media/{picture.media}")
        place = self.place(picture.x0, picture.y0, picture.x1, picture.y1)
        return (
            f"<p:pic><p:nvPicPr>{self.named('Imagen')}"
            '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
            f'<p:blipFill><a:blip r:embed="{identifier}"/><a:stretch><a:fillRect/></a:stretch>'
            f"</p:blipFill><p:spPr>{place}"
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
        )

    def shape(self, shape: Shape) -> str:
        fill = _filled(shape.fill, shape.fill_seen) if shape.fill is not None else "<a:noFill/>"
        if shape.line is None:
            line = "<a:ln><a:noFill/></a:ln>"
        else:
            dash = '<a:prstDash val="dash"/>' if shape.dashed else ""
            width = max(0.25, shape.width) * self.scale
            line = f'<a:ln w="{_emu(width)}">{_filled(shape.line, shape.line_seen)}{dash}</a:ln>'
        return (
            f"<p:sp><p:nvSpPr>{self.named('Forma')}<p:cNvSpPr/><p:nvPr/></p:nvSpPr>"
            f"<p:spPr>{self.place(shape.x0, shape.y0, shape.x1, shape.y1)}"
            f"{self.outline(shape)}{fill}{line}</p:spPr></p:sp>"
        )

    def outline(self, shape: Shape) -> str:
        if len(shape.parts) == 1 and shape.parts[0][0] == "qu":
            corners = shape.parts[0][1]
            straight = all(
                abs(a.x - b.x) < 0.1 or abs(a.y - b.y) < 0.1
                for a, b in zip(corners, (*corners[1:], corners[0]), strict=True)
            )
            if straight:
                return '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'

        def point(at) -> str:
            return (
                f'<a:pt x="{_emu((at.x - shape.x0) * self.scale)}" '
                f'y="{_emu((at.y - shape.y0) * self.scale)}"/>'
            )

        out = []
        last = None
        opened = False
        for kind, points in shape.parts:
            if kind == "qu":
                if opened and shape.closed:
                    out.append("<a:close/>")
                out.append(f"<a:moveTo>{point(points[0])}</a:moveTo>")
                out += [f"<a:lnTo>{point(at)}</a:lnTo>" for at in points[1:]]
                out.append("<a:close/>")
                last, opened = None, False
                continue
            if last is None or abs(last.x - points[0].x) + abs(last.y - points[0].y) > 0.05:
                if opened and (shape.closed or shape.fill is not None):
                    out.append("<a:close/>")
                out.append(f"<a:moveTo>{point(points[0])}</a:moveTo>")
            if kind == "l":
                out.append(f"<a:lnTo>{point(points[1])}</a:lnTo>")
            else:
                curve = "".join(point(at) for at in points[1:])
                out.append(f"<a:cubicBezTo>{curve}</a:cubicBezTo>")
            last, opened = points[-1], True
        if opened and shape.closed:
            out.append("<a:close/>")
        wide = _emu((shape.x1 - shape.x0) * self.scale)
        high = _emu((shape.y1 - shape.y0) * self.scale)
        return (
            "<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/>"
            '<a:rect l="0" t="0" r="r" b="b"/><a:pathLst>'
            f'<a:path w="{wide}" h="{high}">{"".join(out)}</a:path></a:pathLst></a:custGeom>'
        )

    def table(self, table: Table) -> str:
        starts = {(cell.r0, cell.c0): cell for cell in table.cells}
        covered = {
            (r, c): cell
            for cell in table.cells
            for r in range(cell.r0, cell.r1)
            for c in range(cell.c0, cell.c1)
        }
        look = table.look
        sides = []
        for side in ("L", "R", "T", "B"):
            if look is None or (side in "LR" and not table.inner_vertical):
                sides.append(f'<a:ln{side} w="0"><a:noFill/></a:ln{side}>')
            else:
                width = _emu(max(0.25, min(6, look[1])) * self.scale)
                sides.append(f'<a:ln{side} w="{width}">{_filled(look[0])}</a:ln{side}>')
        lines = "".join(sides)
        xs = table.edges[0]
        rows = []
        for r, height in enumerate(table.heights):
            cells = []
            for c in range(len(table.columns)):
                cell = starts.get((r, c))
                merged = covered.get((r, c))
                spans = ""
                content = "<a:p/>"
                if cell is not None:
                    if cell.c1 - cell.c0 > 1:
                        spans += f' gridSpan="{cell.c1 - cell.c0}"'
                    if cell.r1 - cell.r0 > 1:
                        spans += f' rowSpan="{cell.r1 - cell.r0}"'
                    paras = [item for item in cell.items if isinstance(item, Para)]
                    for para in paras:
                        para.before = min(para.before, 6)
                    content = self.paras(paras, xs[cell.c0] + 3, numbers=False)
                elif merged is not None:
                    if c > merged.c0:
                        spans += ' hMerge="1"'
                    if r > merged.r0:
                        spans += ' vMerge="1"'
                fill = _filled(merged.fill) if merged is not None and merged.fill else "<a:noFill/>"
                margin = _emu(2.5 * self.scale)
                small = _emu(1 * self.scale)
                cells.append(
                    f"<a:tc{spans}><a:txBody><a:bodyPr/><a:lstStyle/>{content}</a:txBody>"
                    f'<a:tcPr marL="{margin}" marR="{margin}" marT="{small}" marB="{small}" '
                    f'anchor="ctr">{lines}{fill}</a:tcPr></a:tc>'
                )
            rows.append(f'<a:tr h="{_emu(height * self.scale)}">{"".join(cells)}</a:tr>')
        columns = "".join(f'<a:gridCol w="{_emu(width * self.scale)}"/>' for width in table.columns)
        place = self.place(table.x0, table.y0, table.x1, table.y1).replace("a:xfrm", "p:xfrm")
        return (
            f"<p:graphicFrame><p:nvGraphicFramePr>{self.named('Tabla')}"
            '<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/>'
            f"</p:nvGraphicFramePr>{place}<a:graphic>"
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
            f"<a:tbl><a:tblPr/><a:tblGrid>{columns}</a:tblGrid>{''.join(rows)}</a:tbl>"
            "</a:graphicData></a:graphic></p:graphicFrame>"
        )


def _filled(color: str | None, seen: float = 1.0) -> str:
    color = color or "000000"
    if seen < 0.995:
        alpha = f'<a:alpha val="{round(max(0.0, seen) * 100000)}"/>'
        return f'<a:solidFill><a:srgbClr val="{color}">{alpha}</a:srgbClr></a:solidFill>'
    return f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'


def _cut(runs: list[Run], letters: int) -> None:
    """Take the first ``letters`` out."""
    for run in runs:
        gone = min(letters, len(run.text))
        run.text = run.text[gone:]
        letters -= gone
        if not letters:
            break


def _numbering(found: re.Match) -> tuple[str, int]:
    before, what, after = found.groups()
    if what.isdigit():
        kind, value = "arabic", int(what)
    else:
        kind = "alphaLc" if what.islower() else "alphaUc"
        value = ord(what.lower()) - ord("a") + 1
    ending = "Period" if after == "." else "ParenBoth" if before else "ParenR"
    return kind + ending, max(1, value)


def _slide_xml(writer: _Writer, slide: Slide) -> str:
    background = ""
    if slide.background and slide.background != "FFFFFF":
        background = f"<p:bg><p:bgPr>{_filled(slide.background)}<a:effectLst/></p:bgPr></p:bg>"
    things = "".join(writer.thing(thing) for thing in slide.things)
    return (
        f"{_HEAD}<p:sld {_NS}><p:cSld>{background}<p:spTree>{_GROUP}{things}</p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )


_GROUP = (
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr>'
    '<a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
    '<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
)


def _rels(items: list[tuple[str, str, bool]], first: int = 1) -> bytes:
    lines = []
    for place, (kind, target, external) in enumerate(items):
        mode = ' TargetMode="External"' if external else ""
        lines.append(
            f'<Relationship Id="rId{first + place}" Type="{_REL}/{kind}" '
            f'Target="{_x(target)}"{mode}/>'
        )
    return (
        f'{_HEAD}<Relationships xmlns="{_PACK}/relationships">{"".join(lines)}</Relationships>'
    ).encode()


def _placeholder(wide: int, high: int, text: str) -> str:
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Título"/><p:cNvSpPr><a:spLocks noGrp="1"/>'
        '</p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm>'
        f'<a:off x="{wide // 20}" y="{high // 20}"/>'
        f'<a:ext cx="{wide * 9 // 10}" cy="{high // 6}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
        f'<p:txBody><a:bodyPr anchor="ctr"/><a:lstStyle/><a:p><a:r><a:rPr lang="es-ES"/>'
        f"<a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>"
    )


def _theme() -> str:
    colors = {
        "dk1": "000000",
        "lt1": "FFFFFF",
        "dk2": "44546A",
        "lt2": "E7E6E6",
        "accent1": "4472C4",
        "accent2": "ED7D31",
        "accent3": "A5A5A5",
        "accent4": "FFC000",
        "accent5": "5B9BD5",
        "accent6": "70AD47",
        "hlink": "0563C1",
        "folHlink": "954F72",
    }
    scheme = "".join(
        f'<a:{name}><a:srgbClr val="{value}"/></a:{name}>' for name, value in colors.items()
    )
    font = '<a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/>'
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = f'<a:ln w="9525">{fill}</a:ln>'
    effect = "<a:effectStyle><a:effectLst/></a:effectStyle>"
    return (
        f'{_HEAD}<a:theme xmlns:a="{_DRAW}" name="Papiro PDF"><a:themeElements>'
        f'<a:clrScheme name="Papiro PDF">{scheme}</a:clrScheme><a:fontScheme name="Papiro PDF">'
        f"<a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme>"
        f'<a:fmtScheme name="Papiro PDF"><a:fillStyleLst>{fill * 3}</a:fillStyleLst>'
        f"<a:lnStyleLst>{line * 3}</a:lnStyleLst><a:effectStyleLst>{effect * 3}"
        f"</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme>"
        "</a:themeElements></a:theme>"
    )


def _slide_size(slides: list[Slide]) -> tuple[float, float]:
    """The size of most pages, within what PowerPoint takes."""
    sizes = Counter((round(slide.width), round(slide.height)) for slide in slides)
    wide, high = sizes.most_common(1)[0][0] if sizes else (720, 405)
    scale = min(1.0, LARGEST_SIDE / max(wide, high))
    return max(SMALLEST_SIDE, wide * scale), max(SMALLEST_SIDE, high * scale)


def convert(
    doc, pages: list[int], annotations: bool = True, progress: Progress | None = None
) -> tuple[dict[str, bytes], list[int]]:
    """The parts of the .pptx for ``pages`` of the open ``doc``, and the pages
    that had no text (scanned and not recognised)."""
    media = _Pictures()
    slides: list[Slide] = []
    for done, number in enumerate(pages):
        _check(progress, done, len(pages) + 1)
        try:
            slides.append(read_slide(doc, number, media, annotations))
        except Exception:  # an odd page: how it looks, rather than nothing
            slides.append(_photographed(doc, number, media))
    _check(progress, len(pages), len(pages) + 1)
    wide, high = _slide_size(slides)
    parts: dict[str, bytes] = {}
    for place, slide in enumerate(slides, 1):
        scale = min(wide / slide.width, high / slide.height)
        if abs(scale - 1) < 0.01:
            scale = 1.0
        writer = _Writer(
            media,
            scale,
            (wide - slide.width * scale) / 2,
            (high - slide.height * scale) / 2,
        )
        parts[f"ppt/slides/slide{place}.xml"] = _slide_xml(writer, slide).encode()
        parts[f"ppt/slides/_rels/slide{place}.xml.rels"] = _rels(
            [("slideLayout", "../slideLayouts/slideLayout1.xml", False), *writer.relations]
        )
    # a picture that was changed for how it is seen in the page is not needed
    shown = {
        thing.media for slide in slides for thing in slide.things if isinstance(thing, Picture)
    }
    media.data = {name: data for name, data in media.data.items() if name in shown}
    parts.update(_frame(doc, len(slides), _emu(wide), _emu(high), media))
    for name, data in media.data.items():
        parts[f"ppt/media/{name}"] = data
    return parts, [slide.number for slide in slides if not slide.has_text]


def _photographed(doc, number: int, media: _Media) -> Slide:
    page = doc[number]
    area = page.rect
    name = media.add(None, *_smaller(page.get_pixmap(dpi=SCAN_DPI)))
    whole = Picture(0, 0, area.width, area.height, name)
    return Slide(number, area.width, area.height, "", [whole], has_text=False)


def _frame(doc, count: int, wide: int, high: int, media: _Media) -> dict[str, bytes]:
    """What every presentation has besides its slides."""
    parts: dict[str, bytes] = {}
    tree = f"<p:cSld><p:spTree>{_GROUP}{_placeholder(wide, high, 'Título')}</p:spTree></p:cSld>"
    parts["ppt/slideLayouts/slideLayout1.xml"] = (
        f'{_HEAD}<p:sldLayout {_NS} type="titleOnly" preserve="1">'
        f"{tree.replace('<p:cSld>', '<p:cSld name="Solo el título">')}"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>"
    ).encode()
    parts["ppt/slideLayouts/_rels/slideLayout1.xml.rels"] = _rels(
        [("slideMaster", "../slideMasters/slideMaster1.xml", False)]
    )
    level = (
        '<a:lvl1pPr><a:defRPr sz="{0}"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
        '<a:latin typeface="+mn-lt"/></a:defRPr></a:lvl1pPr>'
    )
    white = (
        '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/>'
        "</p:bgPr></p:bg>"
    )
    parts["ppt/slideMasters/slideMaster1.xml"] = (
        f"{_HEAD}<p:sldMaster {_NS}>{tree.replace('<p:cSld>', f'<p:cSld>{white}')}"
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" '
        'folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
        f"</p:sldLayoutIdLst><p:txStyles><p:titleStyle>{level.format(3200)}</p:titleStyle>"
        f"<p:bodyStyle>{level.format(1800)}</p:bodyStyle><p:otherStyle>{level.format(1800)}"
        "</p:otherStyle></p:txStyles></p:sldMaster>"
    ).encode()
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = _rels(
        [
            ("slideLayout", "../slideLayouts/slideLayout1.xml", False),
            ("theme", "../theme/theme1.xml", False),
        ]
    )
    parts["ppt/theme/theme1.xml"] = _theme().encode()
    slides = "".join(
        f'<p:sldId id="{255 + place}" r:id="rId{place + 1}"/>' for place in range(1, count + 1)
    )
    parts["ppt/presentation.xml"] = (
        f'{_HEAD}<p:presentation {_NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" '
        f'r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>{slides}</p:sldIdLst>'
        f'<p:sldSz cx="{wide}" cy="{high}"/><p:notesSz cx="6858000" cy="9144000"/>'
        "</p:presentation>"
    ).encode()
    parts["ppt/_rels/presentation.xml.rels"] = _rels(
        [("slideMaster", "slideMasters/slideMaster1.xml", False)]
        + [("slide", f"slides/slide{place}.xml", False) for place in range(1, count + 1)]
    )
    metadata = doc.metadata or {}
    title = metadata.get("title") or Path(doc.name or "documento").stem
    parts["docProps/core.xml"] = (
        f'{_HEAD}<cp:coreProperties xmlns:cp="{_PACK}/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{_x(_BAD_XML.sub('', title))}</dc:title>"
        f"<dc:creator>{_x(_BAD_XML.sub('', metadata.get('author') or ''))}</dc:creator>"
        "</cp:coreProperties>"
    ).encode()
    parts["_rels/.rels"] = (
        f'{_HEAD}<Relationships xmlns="{_PACK}/relationships">'
        f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="ppt/presentation.xml"/>'
        f'<Relationship Id="rId2" Type="{_PACK}/relationships/metadata/core-properties" '
        'Target="docProps/core.xml"/></Relationships>'
    ).encode()
    override = '<Override PartName="/{0}" ContentType="{1}"/>'
    kinds = [
        ("ppt/presentation.xml", f"{_KIND}.presentation.main+xml"),
        ("ppt/slideMasters/slideMaster1.xml", f"{_KIND}.slideMaster+xml"),
        ("ppt/slideLayouts/slideLayout1.xml", f"{_KIND}.slideLayout+xml"),
        ("ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml"),
        ("docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
    ] + [(f"ppt/slides/slide{place}.xml", f"{_KIND}.slide+xml") for place in range(1, count + 1)]
    pictures = "".join(
        f'<Default Extension="{kind}" ContentType="image/{kind}"/>'
        for kind in sorted({name.rsplit(".", 1)[1] for name in media.data})
    )
    parts["[Content_Types].xml"] = (
        f'{_HEAD}<Types xmlns="{_PACK}/content-types"><Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{pictures}'
        f"{''.join(override.format(*kind) for kind in kinds)}</Types>"
    ).encode()
    return parts


def export_powerpoint(
    source: Source,
    pages: list[int],
    target: Path,
    annotations: bool = True,
    progress: Progress | None = None,
) -> tuple[Path, list[int]]:
    """``pages`` of the document as a PowerPoint presentation (.pptx) in
    ``target`` («(2)» added if it is taken). Returns the file written and the
    pages that had no text (scanned and not recognised yet). Raises
    ExportError (or CombineError if the document cannot be read)."""
    with _open(source) as doc:
        parts, empty = convert(doc, pages, annotations, progress)
    target = free_name(Path(target))
    temporary = target.with_name(f".{target.name}.tmp")
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
            for name in ("[Content_Types].xml", "_rels/.rels"):
                out.writestr(name, parts.pop(name))
            for name, data in parts.items():
                packed = name.startswith("ppt/media/")  # pictures are packed already
                out.writestr(
                    name, data, compress_type=zipfile.ZIP_STORED if packed else zipfile.ZIP_DEFLATED
                )
    except Exception as error:
        temporary.unlink(missing_ok=True)
        raise ExportError(f"{target.name} cannot be written: {error}") from error
    _replace(temporary, target)
    if progress is not None:
        progress(len(pages) + 1, len(pages) + 1)
    return target, empty
