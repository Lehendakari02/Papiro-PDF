"""The text of a page as a person reads it aloud: paragraph after paragraph.

``reading.reading_text`` gives a screen reader every letter of a page, in the
order of the PDF. To read a document aloud, or to see only its text, one wants
what a person would read (tasks V.4 and V.15):

- a column after the other, whatever the order of the PDF;
- the lines of a paragraph joined, and the words cut at the end of a line whole;
- a paragraph that goes on in the next column or page, in one piece;
- no headers, footers nor page numbers, nor what is printed up the margin.

For every character it is known which letter of which page it comes from, so
the page can show what is being read. It works on the letters the window
already has (``PageText``): it does not open the document again.
"""

from __future__ import annotations

import re
import statistics
from array import array
from dataclasses import dataclass, field

from app.core.search import _LINE_END_HYPHENS, _SAME_HEIGHT_POINTS, _SOFT_HYPHEN, PageText
from app.core.search import _line_keys as line_keys

MARGIN_SHARE = 0.13  # top and bottom of the page, where headers and footers are
FEWEST_IN_COLUMNS = 10  # lines: with fewer there are no columns
SMALL_PRINT = 0.9  # of the usual letter: smaller at the foot of the page is a note
_PAGE_NUMBER = re.compile(
    r"[\W_]*(?:p[aá]g(?:ina)?s?|page|seite|p[aá]xina|orria(?:ldea)?|p)?[\W_]*"
    r"(?:\d{1,4}|[ivxl]{1,7})"
    r"(?:\s*(?:de|of|di|von|sur|/|-)\s*\d{1,4})?[\W_]*",
    re.IGNORECASE,
)


# The dots that lead to the page number in an index.
_LEADERS = re.compile(r"(?:[.·…]\s?){6,}")


@dataclass
class Passage:
    """A paragraph, and where each of its characters is in the document."""

    text: str = ""
    pages: array = field(default_factory=lambda: array("I"))
    letters: array = field(default_factory=lambda: array("I"))
    size: float = 0.0  # about the size of its letters, in points
    lines: int = 1
    bold: bool = False  # all of it
    heading: int = 0  # 1 and 2: a title, by its size; 3: by being in bold; 0: usual text

    def place(self, offset: int) -> tuple[int, int]:
        """The page, and the letter of it, of a character."""
        offset = max(0, min(offset, len(self.text) - 1))
        return self.pages[offset], self.letters[offset]

    def offset_of(self, page: int, letter: int) -> int | None:
        """The first character that comes from that letter or a later one of its page."""
        best = None
        for offset, (its_page, its_letter) in enumerate(zip(self.pages, self.letters, strict=True)):
            if its_page == page and its_letter >= letter:
                if its_letter == letter:
                    return offset
                if best is None or its_letter < self.letters[best]:
                    best = offset
        return best

    def spans(self, start: int, stop: int) -> list[tuple[int, int, int]]:
        """The letters of a stretch of the text: (page, first, one past the last)."""
        found: list[list[int]] = []
        for offset in range(max(0, start), min(stop, len(self.text))):
            page, letter = self.pages[offset], self.letters[offset]
            if found and found[-1][0] == page and 0 <= letter - found[-1][2] <= 1:
                found[-1][2] = letter + 1
            elif not (found and found[-1][0] == page and found[-1][1] <= letter < found[-1][2]):
                found.append([page, letter, letter + 1])
        return [tuple(span) for span in found]

    def without_leaders(self) -> Passage:
        """The same with the row of dots of an index («Title ........ 12») as
        «…»: in another width that row would go over several lines."""
        if not _LEADERS.search(self.text):
            return self
        made = Passage(size=self.size, lines=self.lines, bold=self.bold, heading=self.heading)
        done = 0
        for run in _LEADERS.finditer(self.text):
            made._copy(self, done, run.start())
            words = " … " if run.start() and not self.text[run.start() - 1].isspace() else "… "
            for char in words if run.end() < len(self.text) else words.rstrip():
                made._put(char, *self.place(run.start()))
            done = run.end()
        made._copy(self, done, len(self.text))
        return made

    def _copy(self, other: Passage, start: int, stop: int) -> None:
        self.text += other.text[start:stop]
        self.pages.extend(other.pages[start:stop])
        self.letters.extend(other.letters[start:stop])

    def _put(self, char: str, page: int, letter: int) -> None:
        self.text += char
        self.pages.append(page)
        self.letters.append(letter)

    def _cut_end(self, how_many: int) -> None:
        if how_many:
            self.text = self.text[:-how_many]
            del self.pages[-how_many:]
            del self.letters[-how_many:]


class _Line:
    """One line as it is seen, made of one or more lines of the PDF."""

    def __init__(
        self, text: PageText, spans: list[tuple[int, int]], block: int, bold: bool = False
    ) -> None:
        self.spans = spans
        self.bold = bold
        self.block = block
        boxes = [box for start, stop in spans for box in _inked(text, start, stop)]
        self.x0 = min(box[0] for box in boxes)
        self.y0 = min(box[1] for box in boxes)
        self.x1 = max(box[2] for box in boxes)
        self.y1 = max(box[3] for box in boxes)
        self.size = statistics.median(box[3] - box[1] for box in boxes) / 1.25
        self.text = " ".join(text.chars[start:stop].strip() for start, stop in spans)


def _inked(text: PageText, start: int, stop: int) -> list[tuple]:
    """The boxes of the letters that are seen (not the spaces)."""
    return [text.box(letter) for letter in range(start, stop) if not text.chars[letter].isspace()]


def _goes_up(text: PageText, start: int, stop: int) -> bool:
    """A line written up or down the page (a notice in the margin)."""
    boxes = _inked(text, start, stop)
    if len(boxes) < 4:
        return False
    wide = max(box[2] for box in boxes) - min(box[0] for box in boxes)
    tall = max(box[3] for box in boxes) - min(box[1] for box in boxes)
    return tall > 3 * wide


# ---- headers and footers -----------------------------------------------------------


def _running(
    text: PageText,
    height: float,
    others: dict[int, PageText],
    spans: list[tuple[int, tuple[int, int]]],
) -> set[tuple[int, int]]:
    """The lines at the top and the bottom of the page that are not its text.

    ``others`` are the pages around: {how many pages after this one: its letters}.
    A line is a header or a footer when one of them has the same words at the
    same height, with the same numbers or numbers that count pages (as
    ``search`` does to join a phrase over two pages); and a page number alone
    is never read. In big letters, words with a number that counts («Tema 1»,
    «Tema 2», one on each page) are a title.
    """
    if not height or not spans:
        return set()
    top, bottom = height * MARGIN_SHARE, height * (1 - MARGIN_SHARE)
    known = []
    for distance, other in others.items():
        places: dict[str, list[tuple]] = {}
        for key, there, numbers in line_keys(other):
            places.setdefault(key, []).append((there, numbers))
        known.append((distance, places))
    keys = dict(zip(text.line_spans(), line_keys(text), strict=True))
    in_margin: dict[tuple[int, int], bool] = {}
    for _block, span in spans:
        boxes = _inked(text, *span)
        in_margin[span] = (
            max(box[3] for box in boxes) < top or min(box[1] for box in boxes) > bottom
        )
    tall = {span: statistics.median(b[3] - b[1] for b in _inked(text, *span)) for _n, span in spans}
    usual = statistics.median(tall[span] for _n, span in spans for _ in range(*span))
    of_text = {block for block, span in spans if not in_margin[span]}
    found = set()
    for block, span in spans:
        if block in of_text:
            continue
        said = text.chars[span[0] : span[1]].strip()
        if _PAGE_NUMBER.fullmatch(said):
            found.add(span)
            continue
        key, here, numbers = keys[span]
        title = tall[span] >= usual * 1.3
        for distance, places in known:
            if any(
                abs(here - there) <= _SAME_HEIGHT_POINTS
                and len(numbers) == len(theirs)
                and all(
                    b == a or (b - a == distance and not title)
                    for a, b in zip(numbers, theirs, strict=True)
                )
                for there, theirs in places.get(key, ())
            ):
                found.add(span)
                break
    return found


# ---- the order of the lines ----------------------------------------------------------


def _wide_enough(lines: list[_Line], least: float) -> bool:
    """Whether the lines are text that fills its column (or its columns), and
    not short pieces side by side: a form, or a table."""
    columns: list[list[float]] = []  # left, right, how many of its lines fill it
    for line in sorted(lines, key=lambda line: line.x0 - line.x1):  # the widest first
        width = line.x1 - line.x0
        for column in columns:
            if line.x0 >= column[0] - 3 and line.x1 <= column[1] + 3:
                column[2] += width > 0.6 * (column[1] - column[0])
                break
        else:
            columns.append([line.x0, line.x1, 1])
    filled = sum(column[2] for column in columns)
    return filled >= 0.6 * len(lines) and all(
        column[1] - column[0] >= least for column in columns if column[2] > 2
    )


def _gutter(lines: list[_Line], left: float, right: float) -> float | None:
    """Where the space between two columns is, or None if there are none."""
    width = right - left
    if len(lines) < FEWEST_IN_COLUMNS or width <= 0:
        return None
    crossing = {
        left + width * step / 100: sum(
            1
            for line in lines
            if line.x0 < left + width * step / 100 - 1 and line.x1 > left + width * step / 100 + 1
        )
        for step in range(12, 89)
    }
    fewest = min(crossing.values())
    if fewest > 0.35 * len(lines):
        return None
    for x in (x for x, count in crossing.items() if count == fewest):
        before = [line for line in lines if line.x1 <= x + 1]
        after = [line for line in lines if line.x0 >= x - 1]
        if min(len(before), len(after)) < 4:
            continue
        if _wide_enough(before, 0.12 * width) and _wide_enough(after, 0.12 * width):
            return x
    return None


def _stretches(lines: list[_Line], x: float) -> list[tuple[bool, list[_Line]]]:
    """The lines from top to bottom, in stretches with columns (True) and
    without them (a title or a paragraph as wide as the page)."""
    from app.core.word_export import _above_columns

    found: list[list] = []
    for line in sorted(lines, key=lambda line: line.y0):
        parted = not (line.x0 < x - 1 and line.x1 > x + 1)
        if found and found[-1][0] == parted:
            found[-1][1].append(line)
        else:
            found.append([parted, [line]])
    out: list[list] = []
    for parted, own in found:
        if parted and (len(own) < 4 or len({line.x1 <= x + 1 for line in own}) < 2):
            parted = False
        if parted:
            # A title over the columns, narrower than one of them, goes before both.
            lead = _above_columns(own, x)
            if lead:
                own = [line for line in own if line not in lead]
                out.append([False, lead])
        if out and not parted and not out[-1][0]:
            out[-1][1].extend(own)
        else:
            out.append([parted, own])
    return [(parted, own) for parted, own in out]


def _areas(lines: list[_Line], depth: int = 0) -> list[tuple[list[_Line], float]]:
    """The lines parted in columns, in the order they are read, each stretch
    with where its right edge is."""
    if not lines:
        return []
    left, right = min(line.x0 for line in lines), max(line.x1 for line in lines)
    x = _gutter(lines, left, right) if depth < 4 else None
    if x is None:
        return [(lines, right)]
    found = []
    for parted, stretch in _stretches(lines, x):
        if not parted:
            found.append((stretch, right))
            continue
        for side in (True, False):
            # A column can have columns of its own (three in a page).
            own = [line for line in stretch if (line.x1 <= x + 1) == side]
            found.extend(_areas(own, depth + 1))
    return found


def _one_after_other(items: list, share: float = 0.5) -> list[list]:
    """Things from top to bottom; those side by side, together, from left to right."""
    rows: list[list] = []
    for item in sorted(items, key=lambda item: (item.y0, item.x0)):
        if rows:
            top, bottom = min(i.y0 for i in rows[-1]), max(i.y1 for i in rows[-1])
            shared = min(bottom, item.y1) - max(top, item.y0)
            if shared > share * min(bottom - top, item.y1 - item.y0):
                rows[-1].append(item)
                continue
        rows.append([item])
    for row in rows:
        row.sort(key=lambda item: (item.x0, item.y0))
    return rows


class _Block:
    """Lines the PDF keeps together: a paragraph, or a cell of a table."""

    def __init__(self, lines: list[_Line]) -> None:
        self.lines = lines
        self.x0, self.y0 = min(i.x0 for i in lines), min(i.y0 for i in lines)
        self.x1, self.y1 = max(i.x1 for i in lines), max(i.y1 for i in lines)


def _in_order(text: PageText, lines: list[_Line]) -> list[_Line]:
    """The lines of a column as they are read: a table, cell by cell; and the
    pieces of a line (parted by wide spaces), as one line."""
    blocks: dict[int, list[_Line]] = {}
    for line in lines:
        blocks.setdefault(line.block, []).append(line)
    out = []
    for row in _one_after_other([_Block(own) for own in blocks.values()]):
        for block in row:
            for pieces in _one_after_other(block.lines):
                if len(pieces) == 1:
                    out.append(pieces[0])
                else:
                    spans = [span for piece in pieces for span in piece.spans]
                    out.append(
                        _Line(text, spans, pieces[0].block, all(piece.bold for piece in pieces))
                    )
    return out


def _passage(text: PageText, page: int, lines: list[_Line]) -> Passage:
    """The lines of a paragraph as running text."""
    made = Passage(
        size=statistics.median(line.size for line in lines),
        lines=len(lines),
        bold=all(line.bold for line in lines),
    )
    spans = [span for line in lines for span in line.spans]
    chars: list[str] = []
    places = made.letters
    for number, (start, stop) in enumerate(spans):
        for letter in range(start, stop):
            char = text.chars[letter]
            if char == _SOFT_HYPHEN:
                continue
            if not char.isprintable() or "\ue000" <= char <= "\uf8ff":
                char = " "  # a sign of a special font (a bullet): no letter
            if char.isspace():
                if not chars or chars[-1] == " ":
                    continue
                char = " "
            chars.append(char)
            places.append(letter)
        if number + 1 == len(spans):
            break
        while chars and chars[-1] == " ":
            chars.pop()
            places.pop()
        following = text.chars[spans[number + 1][0] : spans[number + 1][1]].lstrip()[:1]
        if (
            len(chars) > 1
            and chars[-1] in _LINE_END_HYPHENS
            and chars[-2].isalpha()
            and following.islower()
        ):
            chars.pop()
            places.pop()
        elif chars and text.chars[stop - 1] != _SOFT_HYPHEN:
            chars.append(" ")
            places.append(spans[number + 1][0])
    while chars and chars[-1] == " ":
        chars.pop()
        places.pop()
    made.text = "".join(chars)
    made.pages = array("I", [page]) * len(chars)
    return made


def _same_in_a_scan(previous: _Line, line: _Line) -> bool:
    """A line that goes on with the one above though its letters look smaller
    or bigger: read from a scan, the size of the letters is never exact."""
    gap = line.y0 - previous.y1
    return (
        abs(line.size - previous.size) > 1
        and _alike(line.size, previous.size)
        and -0.3 * previous.size < gap < 0.6 * previous.size
        and _unfinished(previous.text, line.text)
    )


def _alike(one: float, other: float) -> bool:
    return max(one, other) <= 1.45 * min(one, other)


def _unfinished(first: str, second: str) -> bool:
    """Whether a text ends in the middle of a sentence that the other goes on."""
    from app.core.word_export import LIST_START

    first, second = first.rstrip(), second.lstrip()
    if not first or not second[:1].islower() or LIST_START.match(second):
        return False
    return first[-1].isalnum() or first[-1] in ",-‐)»”\"'"


def goes_on(first: Passage, second: Passage) -> bool:
    """Whether ``second`` is the rest of ``first`` (cut by a column or a page)."""
    if second.bold and not first.bold:
        return False  # a title
    return _alike(first.size, second.size) and _unfinished(first.text, second.text)


def join(first: Passage, second: Passage) -> None:
    """Put ``second`` after ``first``, as one paragraph."""
    if first.text[-1:] in _LINE_END_HYPHENS and first.text[-2:-1].isalpha():
        first._cut_end(1)
    else:
        first._put(" ", *second.place(0))
    first.text += second.text
    first.pages.extend(second.pages)
    first.letters.extend(second.letters)
    first.lines += second.lines
    first.bold = first.bold and second.bold


def passages(
    text: PageText, page: int, height: float = 0.0, others: dict[int, PageText] | None = None
) -> list[Passage]:
    """The paragraphs of a page (counting from 0), in the order they are read.

    ``height`` is how tall the page is and ``others`` the letters of the pages
    around it, to know its headers and footers.
    """
    from app.core.word_export import _new_paragraph

    spans = [
        (number, span)
        for number, span in enumerate(text.line_spans())
        if text.chars[span[0] : span[1]].strip()
    ]
    # The text boxes written on the page are not its text (unless it is all there is).
    of_page = [item for item in spans if item[1][0] < text.page_end]
    spans = of_page or spans
    level = [item for item in spans if not _goes_up(text, *item[1])]
    if len(level) * 2 >= len(spans):  # otherwise it is the whole page that lies on its side
        spans = level
    known = text.line_blocks
    parts = [(known[n] if n < len(known) else -1 - n, span) for n, span in spans]
    running = _running(text, height, others or {}, parts)
    bold = {span for number, span in spans if number in text.bold_lines}
    lines = [
        _Line(text, [span], block, span in bold) for block, span in parts if span not in running
    ]
    found: list[Passage] = []
    for area, right in _areas(lines):
        groups: list[list[tuple[_Line, tuple]]] = []
        for line in _in_order(text, area):
            if groups and (
                not _new_paragraph(groups[-1], line, groups[-1][-1][0], right)
                or _same_in_a_scan(groups[-1][-1][0], line)
            ):
                groups[-1].append((line, ()))
            else:
                groups.append([(line, ())])
        begun = len(found)
        for group in groups:
            made = _passage(text, page, [line for line, _tabs in group])
            if made.text:
                found.append(made)
        if 0 < begun < len(found) and goes_on(found[begun - 1], found[begun]):
            join(found[begun - 1], found.pop(begun))
    return found


def usual_size(found: list[Passage]) -> float:
    """The size of most of the letters."""
    letters: dict[float, int] = {}
    for passage in found:
        size = round(passage.size * 2) / 2
        letters[size] = letters.get(size, 0) + len(passage.text)
    return max(letters, key=letters.get) if letters else 0.0


def last_of_text(found: list[Passage]) -> int:
    """Which one ends the text of the page: the last that is not a footnote."""
    usual = usual_size(found)
    for index in range(len(found) - 1, -1, -1):
        if found[index].size >= usual * SMALL_PRINT:
            return index
    return len(found) - 1


def mark_headings(found: list[Passage]) -> None:
    """Which paragraphs are titles, by the size of their letters or by being
    short and in bold among text that is not (the articles of a law)."""
    usual = usual_size(found)
    in_bold = sum(len(passage.text) for passage in found if passage.bold)
    stands_out = in_bold * 2 < sum(len(passage.text) for passage in found)
    for passage in found:
        short = len(passage.text) <= 160 and passage.lines <= 3
        letters = any(char.isalpha() for char in passage.text)
        if short and letters and passage.size >= usual * 1.12:
            passage.heading = 1 if passage.size >= usual * 1.45 else 2
        elif short and letters and passage.bold and stands_out:
            passage.heading = 3
        else:
            passage.heading = 0
