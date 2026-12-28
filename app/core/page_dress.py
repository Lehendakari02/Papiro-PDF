"""What the drawings of a page mean for its text.

A PDF does not say «this is a list» or «this word is underlined»: it draws a
dot, a line or a rectangle near the letters. «Pasar a Word» asks here what
each drawing is, so that it goes on as what it was:
- the dot of a list that is drawn instead of written;
- the line under a word, or through it;
- the coloured or framed box behind some paragraphs (a notice);
- the line that goes across under a title or between two paragraphs;
- the coloured strip at a side of the page (the contact column of a résumé).
What is none of these stays a drawing (a diagram, a logo).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace

THIN = 3.0  # points: a rectangle this thin is a line
WHITE = "FFFFFF"

Side = tuple[str, float]  # its colour ("" is black) and its width


@dataclass(frozen=True)
class Rule:
    """A straight line, or a rectangle so thin that it is one."""

    x0: float
    y0: float
    x1: float
    y1: float
    color: str
    width: float
    source: int  # the drawing it comes from

    @property
    def across(self) -> bool:
        return self.x1 - self.x0 >= self.y1 - self.y0


@dataclass
class Frame:
    """A box drawn behind text."""

    x0: float
    y0: float
    x1: float
    y1: float
    fill: str = ""
    sides: dict[str, Side] = field(default_factory=dict)  # left, top, right, bottom
    sources: set[int] = field(default_factory=set)

    def holds(self, line, slack: float = 1.5) -> bool:
        return (
            self.x0 - slack <= line.x0
            and line.x1 <= self.x1 + slack
            and self.y0 - slack <= (line.y0 + line.y1) / 2 <= self.y1 + slack
        )


def _hex(color) -> str:
    from app.core.word_export import _hex as to_hex

    return to_hex(color)


def _rounded(items) -> bool:
    """A rectangle with round corners."""
    curves = sum(1 for part in items if part[0] == "c")
    straight = [part for part in items if part[0] == "l"]
    return (
        curves in range(4, 41, 4)  # some programs draw each corner in pieces
        and 2 <= len(straight) <= 5
        and len(items) == curves + len(straight)
        and all(
            abs(part[1].x - part[2].x) < 0.2 or abs(part[1].y - part[2].y) < 0.2
            for part in straight
        )
    )


def _is_box(items) -> bool:
    if len(items) == 1 and items[0][0] in ("re", "qu"):
        return True
    if _rounded(items):
        return True
    return 4 <= len(items) <= 5 and all(
        part[0] == "l" and (abs(part[1].x - part[2].x) < 0.2 or abs(part[1].y - part[2].y) < 0.2)
        for part in items
    )


def drawings_of(page) -> list[dict]:
    """The drawings of the page without the marks somebody put over it: three
    highlights in a paragraph are not a diagram. The boxes of a form stay."""
    found = page.get_drawings()
    if not found or page.first_annot is None:
        return found
    from pymupdf import mupdf

    from app.core import text_edit

    # They come in the order they are drawn: the page, the marks, the fields.
    with text_edit._unturned(page) as inner:
        own = _count(inner, mupdf.fz_run_page_contents)
        marks = _count(inner, mupdf.fz_run_page_annots)
    return found[:own] + found[own + marks :]


def _count(inner, run) -> int:
    import pymupdf
    from pymupdf import mupdf

    found: list[dict] = []
    device = pymupdf.JM_new_lineart_device_Device(found, False, None)
    device.ptm = mupdf.FzMatrix(1, 0, 0, -1, 0, mupdf.fz_bound_page(inner).y1)
    run(inner, device, mupdf.FzMatrix(), mupdf.FzCookie())
    mupdf.fz_close_device(device)
    return len(found)


def rules_of(drawings) -> list[Rule]:
    """The straight lines of a page, also the ones drawn as thin rectangles
    and the sides of the frames. A white line is one only over a colour."""
    found = _rules_of(drawings)
    if not any(rule.color == WHITE for rule in found):
        return found
    colours = [
        item["rect"]
        for item in drawings
        if item.get("fill") is not None
        and _hex(item["fill"]) != WHITE
        and min(item["rect"].width, item["rect"].height) > 2 * THIN
    ]
    return [
        rule
        for rule in found
        if rule.color != WHITE
        or any(
            box.x0 <= rule.x0 and box.y0 <= rule.y0 and rule.x1 <= box.x1 and rule.y1 <= box.y1
            for box in colours
        )
    ]


def _rules_of(drawings) -> list[Rule]:
    found = []
    for source, item in enumerate(drawings):
        stroke = _hex(item.get("color")) if item.get("color") is not None else None
        width = item.get("width") or 0.5
        for part in item["items"]:
            if part[0] == "l" and stroke is not None:
                a, b = part[1], part[2]
                if abs(a.x - b.x) < 0.5 or abs(a.y - b.y) < 0.5:
                    box = min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y)
                    found.append(Rule(*box, stroke, width, source))
            elif part[0] == "re":
                box = part[1]
                if min(box.width, box.height) <= THIN and item.get("fill") is not None:
                    color = _hex(item["fill"])
                    wide = max(0.25, min(box.width, box.height))
                    found.append(Rule(box.x0, box.y0, box.x1, box.y1, color, wide, source))
                elif stroke is not None:
                    x0, y0, x1, y1 = box
                    for side in ((x0, y0, x1, y0), (x0, y1, x1, y1)):
                        found.append(Rule(*side, stroke, width, source))
                    for side in ((x0, y0, x0, y1), (x1, y0, x1, y1)):
                        found.append(Rule(*side, stroke, width, source))
        # The slanted corners of the borders of a web page: thin fills.
        if item.get("fill") is not None and all(part[0] == "l" for part in item["items"]):
            box = item["rect"]
            color = _hex(item["fill"])
            if min(box.width, box.height) <= THIN < max(box.width, box.height):
                wide = max(0.25, min(box.width, box.height))
                found.append(Rule(box.x0, box.y0, box.x1, box.y1, color, wide, source))
    return found


# ---- tables with only the lines between their rows --------------------------


def row_grids(rules: list[Rule], drawings) -> list[tuple[list[float], list[float], bool]]:
    """The tables whose lines go only under each row, cut at every column (as
    web pages draw them): the x and the y of their edges, and whether the row
    over the first line is already in (it is coloured)."""
    by_height: dict[int, list[Rule]] = defaultdict(list)
    for rule in rules:
        if rule.across and rule.x1 - rule.x0 > 8:
            by_height[round((rule.y0 + rule.y1) / 2)].append(rule)
    chains: list[tuple[float, list[float]]] = []  # height, the x where its pieces meet
    for near in _together(sorted(by_height)):
        pieces = sorted((rule for y in near for rule in by_height[y]), key=lambda rule: rule.x0)
        xs = [pieces[0].x0, pieces[0].x1]
        for piece in pieces[1:]:
            if abs(piece.x0 - xs[-1]) <= 1.5 and piece.x1 > xs[-1] + 5:
                xs.append(piece.x1)
            elif piece.x0 > xs[-1] + 1.5:
                xs = []
                break
        if len(xs) >= 3:
            y = sum((rule.y0 + rule.y1) / 2 for rule in pieces) / len(pieces)
            chains.append((y, xs))
    found = []
    group: list[tuple[float, list[float]]] = []
    for y, xs in [*chains, (1e9, [])]:
        same = group and len(xs) == len(group[-1][1]) and 6 < y - group[-1][0] < 160
        if same and all(abs(a - b) < 1.5 for a, b in zip(xs, group[-1][1], strict=True)):
            group.append((y, xs))
            continue
        if len(group) >= 2:
            ys = [height for height, _xs in group]
            edges = group[0][1]
            top = _filled_over(drawings, edges, ys[0])
            found.append((edges, ys if top is None else [top, *ys], top is not None))
        group = [(y, xs)]
    return found


def _together(heights: list[int]) -> list[list[int]]:
    groups: list[list[int]] = []
    for height in heights:
        if groups and height - groups[-1][-1] <= 1:
            groups[-1].append(height)
        else:
            groups.append([height])
    return groups


def _filled_over(drawings, xs: list[float], bottom: float) -> float | None:
    """Where the coloured row over the first line starts, if there is one."""
    tops = []
    for item in drawings:
        box = item["rect"]
        if item.get("fill") is None or box.height <= 6 or abs(box.y1 - bottom) > 2:
            continue
        if xs[0] - 2 <= box.x0 and box.x1 <= xs[-1] + 2:
            tops.append(box.y0)
    return min(tops) if tops else None


def cell_sides(box, rules: list[Rule]) -> dict[str, Side]:
    """The sides of a cell that are drawn, with their colour and width."""
    x0, y0, x1, y1 = box
    found: dict[str, Side] = {}
    for name, at, start, stop, across in (
        ("top", y0, x0, x1, True),
        ("bottom", y1, x0, x1, True),
        ("left", x0, y0, y1, False),
        ("right", x1, y0, y1, False),
    ):
        covered = 0.0
        look = None
        for rule in rules:
            if rule.across is not across:
                continue
            place = (rule.y0 + rule.y1) / 2 if across else (rule.x0 + rule.x1) / 2
            if abs(place - at) > 2:
                continue
            low, high = (rule.x0, rule.x1) if across else (rule.y0, rule.y1)
            part = min(high, stop) - max(low, start)
            if part > 0:
                covered = max(covered, part)
                look = look or (rule.color, rule.width)
        if look and covered > 0.6 * (stop - start):
            found[name] = look
    return found


# ---- lists, underlined words ------------------------------------------------


def drawn_bullets(drawings, lines) -> list[tuple[object, str, object, int]]:
    """The dots drawn before a line, as a letter: the line, «•», «◦» or «▪»,
    the box of the dot and its drawing."""
    found = []
    small = [
        (source, item)
        for source, item in enumerate(drawings)
        if 1.2 <= item["rect"].width <= 9
        and 1.2 <= item["rect"].height <= 9
        and 0.7 < item["rect"].width / item["rect"].height < 1.4
    ]
    if not small or len(small) > 400:
        return found
    for source, item in small:
        box = item["rect"]
        middle = (box.y0 + box.y1) / 2
        best = None
        for line in lines:
            if not line.y0 <= middle <= line.y1 or box.width > 0.7 * line.size:
                continue
            if line.x0 - 0.5 <= box.x1 and box.x0 <= line.x1 and line.x0 < box.x0:
                best = None  # among the letters: no bullet
                break
            if box.x1 <= line.x0 + 0.5 <= box.x1 + 2.6 * line.size and (
                best is None or line.x0 < best.x0
            ):
                best = line
        if best is None:
            continue
        curves = any(part[0] == "c" for part in item["items"])
        hollow = item.get("fill") is None
        letter = ("◦" if hollow else "•") if curves else ("□" if hollow else "▪")
        found.append((best, letter, box, source))
    return found


def word_rules(rules: list[Rule], box, size: float) -> list[tuple[tuple, str, str, int]]:
    """The lines under the letters of a line of text or through them: the
    stretch they mark, «underline» or «strike», the colour and the drawing."""
    x0, y0, x1, y1 = box
    found = []
    for rule in rules:
        if not rule.across or rule.width > 0.2 * size + 0.5:
            continue
        if rule.x0 < x0 - 2 or rule.x1 > x1 + 2 or rule.x1 - rule.x0 < 0.3 * size:
            continue
        y = (rule.y0 + rule.y1) / 2
        place = (y1 - y) / max(1.0, y1 - y0)  # 0 at the bottom of the letters, 1 at the top
        if -0.12 < place <= 0.24:
            kind = "underline"
        elif 0.32 <= place <= 0.55:
            kind = "strike"
        else:
            continue
        found.append(((rule.x0, y0, rule.x1, y1), kind, rule.color or "auto", rule.source))
    return found


def fills_of(drawings) -> list[tuple[object, str, int]]:
    """The coloured rectangles that may be behind some words."""
    return [
        (item["rect"], _hex(item["fill"]) or "000000", source)
        for source, item in enumerate(drawings)
        if item.get("fill") is not None
        and 6 < item["rect"].height < 60
        and item["rect"].width > 4
        and _hex(item["fill"]) != WHITE
        and _is_box(item["items"])
    ]


def word_fills(fills, box) -> list[tuple[tuple, str, str, int]]:
    """The colours behind some words of a line of text, as a marker does."""
    x0, y0, x1, y1 = box
    tall = max(1.0, y1 - y0)
    return [
        ((rect.x0, y0, rect.x1, y1), "fill", color, source)
        for rect, color, source in fills
        if 0.6 * tall < rect.height < 1.5 * tall
        and y0 < (rect.y0 + rect.y1) / 2 < y1
        and rect.x0 >= x0 - 3
        and rect.x1 <= x1 + 3
    ]


# ---- boxes, strips and lines across -----------------------------------------


def side_strip(drawings, width: float, height: float, lines) -> tuple[Frame, bool] | None:
    """The coloured strip at a side of the page with its own text, and whether
    it is the left one."""
    for source, item in enumerate(drawings):
        box = item["rect"]
        fill = _hex(item["fill"]) if item.get("fill") is not None else WHITE
        if fill == WHITE or not _is_box(item["items"]):
            continue
        if box.height < 0.6 * height or not 0.12 * width < box.width < 0.5 * width:
            continue
        left = box.x0 < 0.12 * width
        if not left and box.x1 < 0.88 * width:
            continue
        frame = Frame(box.x0, box.y0, box.x1, box.y1, fill, sources={source})
        inside = [line for line in lines if frame.holds(line)]
        crossing = [
            line
            for line in lines
            if line.x0 < (box.x1 if left else box.x0) - 2 < line.x1 - 4 and line not in inside
        ]
        beside = len(lines) - len(inside) - len(crossing)
        if len(inside) >= 2 and beside >= 2 and not crossing:
            return frame, left
    return None


def frames(drawings, rules: list[Rule], lines, page_area: float, used: set[int]) -> list[Frame]:
    """The boxes with whole paragraphs inside and nothing else drawn in them
    or touching them (the boxes of a diagram stay a drawing)."""
    boxes: list[Frame] = []
    for source, item in enumerate(drawings):
        box = item["rect"]
        if source in used or box.width < 40 or box.height < 12:
            continue
        if box.width * box.height > 0.7 * page_area or not _is_box(item["items"]):
            continue
        fill = _hex(item["fill"]) if item.get("fill") is not None else ""
        black = item.get("fill") is not None and not fill
        fill = "000000" if black else "" if fill == WHITE else fill
        sides: dict[str, Side] = {}
        if item.get("color") is not None:
            look = (_hex(item["color"]), item.get("width") or 0.5)
            sides = dict.fromkeys(("left", "top", "right", "bottom"), look)
        if not fill and not sides:
            continue
        twin = next(
            (
                other
                for other in boxes
                if abs(other.x0 - box.x0) < 2
                and abs(other.y0 - box.y0) < 2
                and abs(other.x1 - box.x1) < 2
                and abs(other.y1 - box.y1) < 2
            ),
            None,
        )
        if twin is None:
            boxes.append(Frame(box.x0, box.y0, box.x1, box.y1, fill, sides, {source}))
        else:  # its colour and its line drawn one after the other
            twin.fill = fill or twin.fill
            twin.sides = sides or twin.sides
            twin.sources.add(source)
    held: list[tuple[Frame, list]] = []
    for frame in boxes:
        own = [line for line in lines if frame.holds(line)]
        if not own:
            continue
        if frame.x1 - frame.x0 < 150 and frame.y1 - frame.y0 < 2.2 * own[0].size:
            continue  # a blank of a form, already written
        for rule in rules:
            if rule.source in frame.sources:
                continue
            place = _side_of(frame, rule)
            if place:
                frame.sides[place] = (rule.color, rule.width)
                frame.sources.add(rule.source)
        held.append((frame, own))
    others = {id(frame): frame for frame, _own in held}
    held = [
        (frame, own)
        for frame, own in held
        if _alone(frame, drawings, used, [one for key, one in others.items() if key != id(frame)])
    ]
    while True:  # one that is not a box leaves the ones at its side with loose text
        taken = {id(line) for _frame, own in held for line in own}
        kept = [(frame, own) for frame, own in held if not _loose_beside(frame, own, lines, taken)]
        if len(kept) == len(held):
            return [frame for frame, _own in held]
        held = kept


def _alone(frame: Frame, drawings, used: set[int], others: list[Frame]) -> bool:
    """Nothing else is drawn in the box nor touches it (but other boxes with
    text, and what is behind it)."""
    beside = {
        source
        for other in others
        if other.x0 >= frame.x1 - 2
        or other.x1 <= frame.x0 + 2
        or other.y0 >= frame.y1 - 2
        or other.y1 <= frame.y0 + 2
        for source in other.sources
    }
    for source, item in enumerate(drawings):
        if source in frame.sources or source in used or source in beside:
            continue
        box = item["rect"]
        fill = _hex(item["fill"]) if item.get("fill") is not None else None
        if fill == WHITE and item.get("color") is None:
            continue
        around = (
            box.x0 <= frame.x0 and box.y0 <= frame.y0 and box.x1 >= frame.x1 and box.y1 >= frame.y1
        )
        touching = (
            box.x0 <= frame.x1 + 1
            and box.x1 >= frame.x0 - 1
            and box.y0 <= frame.y1 + 1
            and box.y1 >= frame.y0 - 1
        )
        if touching and not around:
            return False
    return True


def _loose_beside(frame: Frame, own: list, lines, taken: set[int]) -> bool:
    """There is text across the sides of the box, or at its side and not in
    another box: it cannot go in a box of its own."""
    mine = {id(line) for line in own}
    return any(
        frame.y0 < (line.y0 + line.y1) / 2 < frame.y1
        and id(line) not in mine
        and (id(line) not in taken or (line.x0 < frame.x1 - 2 and line.x1 > frame.x0 + 2))
        for line in lines
    )


def in_rows(boxes: list[Frame]) -> list[list[Frame]]:
    """The boxes side by side together, from left to right."""
    rows: list[list[Frame]] = []
    for frame in sorted(boxes, key=lambda frame: (frame.y0, frame.x0)):
        if rows and min(rows[-1][0].y1, frame.y1) - max(rows[-1][0].y0, frame.y0) > 4:
            rows[-1].append(frame)
        else:
            rows.append([frame])
    return [sorted(row, key=lambda frame: frame.x0) for row in rows]


def _side_of(frame: Frame, rule: Rule) -> str:
    """Which side of the box a line is drawn on, "" if none."""
    if rule.across:
        if rule.x1 - rule.x0 < 0.9 * (frame.x1 - frame.x0) or rule.x0 < frame.x0 - 2:
            return ""
        if rule.x1 > frame.x1 + 2:
            return ""
        y = (rule.y0 + rule.y1) / 2
        return "top" if abs(y - frame.y0) < 4 else "bottom" if abs(y - frame.y1) < 4 else ""
    if rule.y1 - rule.y0 < 0.9 * (frame.y1 - frame.y0) or rule.y0 < frame.y0 - 2:
        return ""
    if rule.y1 > frame.y1 + 2:
        return ""
    x = (rule.x0 + rule.x1) / 2
    return "left" if abs(x - frame.x0) < 5 else "right" if abs(x - frame.x1) < 5 else ""


def thick_sides(drawings) -> list[Rule]:
    """The thick bars at the side of a notice (wider than a line)."""
    found = []
    for source, item in enumerate(drawings):
        box = item["rect"]
        if item.get("fill") is None or not THIN < box.width <= 10 or box.height < 12:
            continue
        color = _hex(item["fill"])
        if color != WHITE and box.height > 2 * box.width and _is_box(item["items"]):
            found.append(Rule(box.x0, box.y0, box.x1, box.y1, color, box.width, source))
    return found


def separators(drawings, rules: list[Rule], lines, used: set[int], width: float) -> list[Rule]:
    """The lines that go across the page or a column between paragraphs, not
    beside or behind the letters, nor the sides of a box."""
    found: list[Rule] = []
    for rule in rules:
        if drawings[rule.source]["rect"].height > THIN + rule.width:
            continue
        if not rule.across or rule.source in used or rule.x1 - rule.x0 < 0.12 * width:
            continue
        y = (rule.y0 + rule.y1) / 2
        if any(
            line.y0 + 0.15 * (line.y1 - line.y0) < y < line.y1 - 0.25 * (line.y1 - line.y0)
            and line.x1 > rule.x0 - 60
            and line.x0 < rule.x1 + 60
            for line in lines
        ):
            continue  # a blank to write on, or a line of a drawing
        same = next((one for one in found if abs(one.y0 - rule.y0) < 3), None)
        if same is None:
            found.append(rule)
        elif rule.x0 - 3 <= same.x1 and same.x0 - 3 <= rule.x1:  # in pieces
            place = found.index(same)
            found[place] = replace(same, x0=min(same.x0, rule.x0), x1=max(same.x1, rule.x1))
        else:
            found.append(rule)
    return found
