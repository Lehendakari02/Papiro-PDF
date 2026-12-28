"""Editing the text of a document by paragraphs («Editar texto»).

A PDF only keeps letters put at exact places. Here they are gathered into
lines and paragraphs, the way a reader sees them, so that a whole paragraph
can be rewritten, moved, made narrower or taken away:

1. The paragraph is found by its place and by what it says.
2. What was typed is compared with what it said: the words that stay keep
   their own letter (bold, italic, colour, size); the new ones take the look
   of the words beside them.
3. The lines are made again **from the first one that changes** and only as
   far as needed: a line that says the same stays exactly as it was.
4. If there are more or fewer lines, what lies under it in its column makes
   room or comes up, as in a word processor (``app.core.page_flow``); a wide
   blank gap absorbs it and the foot of the page never moves. Inside a cell
   or a frame nothing leaves it.

The letters are read and written with the tools of «Corregir texto»
(``app.core.text_edit``): the document's own font, or the same one of the
computer when the document's lacks a letter.

If anything that had to stay would change, the page is put back as it was and
the order says why it cannot be done.
"""

from __future__ import annotations

import contextlib
import difflib
import re
import unicodedata
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import cached_property
from statistics import median

from app.core import page_flow, page_level, pdf_content, scan_read, text_edit
from app.core.commands import CommandError, register_reader
from app.core.font_heights import real_heights
from app.core.page_orders import MAX_JOURNAL_COPY, DeletePages, copy_of_pages, put_back_pages
from app.core.text_edit import (
    BOLD,
    CROWDED,
    INVISIBLE,
    ITALIC,
    MONO,
    NOT_LEVEL,
    NOT_THERE,
    SCANNED,
    WORD_GAP,
)

Box = tuple[float, float, float, float]

NO_ROOM = "text_edit:no_room"  # the paragraph does not fit: page, cell or frame

LEFT, JUSTIFIED, CENTRED, RIGHT = "left", "justified", "centred", "right"
ALIGNMENTS = (LEFT, CENTRED, RIGHT, JUSTIFIED)
CLOSEST, FARTHEST = 0.8, 4.0  # between two lines, in sizes of the letter

BULLETS = frozenset("•●○▪▫■□◦‣⁃∙·–—-*➢➤✓✔❖\uf0b7\uf0a7\uf0d8\uf076\uf0fc\uf02d")
_NUMBERED = re.compile(r"^\(?([0-9]{1,3}|[A-Za-z]|[ivxlcdm]{1,6})([.)º:ª]|\.[0-9.]+|\.?[-–])+$")
_HYPHENS = "-\u00ad\u2010"
TOKENS = re.compile(r"\n|[^\S\n]+|\S+")

# What can start a line of a list here, and how far its text goes from it.
BULLET, DASH, FIRST_NUMBER = "•", "–", "1."
HANG = 1.6  # sizes of the letter
INDENT = 18.0  # points: one step to the right or to the left
_COUNTED = re.compile(r"^(\(?)([0-9]{1,3}|[A-Za-z]|[ivxlcdm]{1,7}|[IVXLCDM]{1,7})([.)º:ª]+)$")
_ROMAN = (
    (100, "c"),
    (90, "xc"),
    (50, "l"),
    (40, "xl"),
    (10, "x"),
    (9, "ix"),
    (5, "v"),
    (4, "iv"),
    (1, "i"),
)

SMALLEST_WIDTH = 30.0  # points: a paragraph is never made narrower than this
# A letter raised or lowered (m², H₂O): how big it is and how far from the line,
# in sizes of the letter it was.
RAISED, LOWERED, LEVEL = "super", "sub", "level"
SMALL_LETTER = 0.62
HEIGHTS = {RAISED: 0.34, LOWERED: -0.14}
# Room added between letters, in sizes of the letter. Not more: from there on
# every reader would take each letter for a word.
MOST_APART = 0.12

FOOT = 0.92  # what starts lower than this (of the page) is its foot: it stays
PAGE_EDGE = 20.0  # points kept free at the bottom of the page
BIG_GAP = 1.6  # a blank gap wider than this (in letters) takes the change
MANY_DRAWINGS = 20000


# ---- numbers of a list ----


def _roman(number: int) -> str:
    out = ""
    for value, letters in _ROMAN:
        while number >= value:
            out += letters
            number -= value
    return out


def counted(marker: str) -> list[tuple[tuple, int]]:
    """The ways to read a number that starts a line of a list: (its kind, how
    much it is). «i)» may be a letter or a Roman number; «•» is none."""
    found = _COUNTED.match(marker)
    if not found:
        return []
    before, said, after = found.groups()
    if said.isdigit():
        return [((before, "1", after), int(said))]
    small = said.lower()
    case = "a" if said == small else "A"
    ways = []
    if len(said) == 1:
        ways.append(((before, case, after), ord(small) - ord("a") + 1))
    for number in range(1, 200):
        if _roman(number) == small:
            way = ((before, "i" if case == "a" else "I", after), number)
            # («i)» alone is where Roman numbers start; «c)» goes after «b)».)
            ways.insert(0 if small == "i" or len(said) > 1 else len(ways), way)
            break
    return ways


def number_text(kind: tuple, number: int) -> str:
    """The ``number``-th marker of a kind of list: «3.», «c)», «(iv)»…"""
    before, what, after = kind
    if what in "aA" and number > 26:
        what = "1"
    said = str(number)
    if what in "aA":
        said = chr(ord(what) + number - 1)
    elif what in "iI":
        said = _roman(number) if what == "i" else _roman(number).upper()
    return f"{before}{said}{after}"


def _goes_after(before: str, after: str) -> tuple | None:
    """The kind of list in which ``after`` comes right after ``before``."""
    for kind, number in counted(before):
        for other, following in counted(after):
            if kind == other and following == number + 1:
                return kind
    return None


def next_marker(marker: str, steps: int = 1) -> str:
    """What starts the line ``steps`` after the one of ``marker``."""
    ways = counted(marker)
    return number_text(ways[0][0], max(1, ways[0][1] + steps)) if ways else marker


def number_for(paragraph: PageParagraph, others: list[PageParagraph]) -> str:
    """The number a paragraph would get: the one after the list right above
    it, or the first."""
    others = [one for one in others if one.turned == paragraph.turned]
    above = [
        one
        for one in others
        if one.marker
        and one.baseline < paragraph.baseline - 1
        and counted(one.marker)
        and abs(one.marker_left - (paragraph.marker_left if paragraph.marker else paragraph.left))
        <= 1.5 * paragraph.size
    ]
    if not above:
        return FIRST_NUMBER
    last = max(above, key=lambda one: one.baseline)
    between = [
        one
        for one in others
        if last.baseline < one.baseline < paragraph.baseline
        and one.left <= last.marker_left + 1
        and one.left + one.width > last.marker_left
    ]
    far = paragraph.baseline - last.box[3] > 4 * paragraph.size
    return FIRST_NUMBER if between or far else next_marker(last.marker)


# ---- reading the paragraphs ------------------------------------------------


@dataclass(frozen=True)
class PageParagraph:
    """A paragraph as the window needs it to show it and write over it."""

    page: int
    box: Box  # as seen on the page
    text: str
    size: float
    color: tuple[float, float, float]
    family: str  # "sans", "serif" or "mono"
    bold: bool
    italic: bool
    align: str
    baseline: float  # of its first line
    step: float  # from one line to the next
    left: float  # where its lines can start
    width: float  # and how wide they can be
    font: str  # its name, as people know it
    # What has another look, as (start, end, bold, italic, colour) of ``text``.
    looks: tuple[tuple[int, int, bool, bool, tuple[float, float, float]], ...] = ()
    # Letters of its first line and how wide they are, all together: the
    # letters of the screen are made as wide.
    probe: tuple[str, float] = ("", 0.0)
    underlined: tuple[tuple[int, int], ...] = ()  # its underlined parts, in ``text``
    struck: tuple[tuple[int, int], ...] = ()  # the ones crossed out
    raised: tuple[tuple[int, int, str], ...] = ()  # (start, end, RAISED or LOWERED)
    apart: float = 0.0  # room added between its letters, in sizes
    marker: str = ""  # the bullet or number of a list it has before it
    marker_left: float = 0.0  # and where that is
    # In a scanned page, its place on the straightened picture: the change is
    # worked out there (``app.core.scan_edit``).
    scan: tuple = ()
    # Words that need the page turned to be level (``app.core.page_level``):
    # how much, how they look on the screen (turned to the right) and, if they
    # are not level there, their box on the page put level, as the measures
    # above are.
    level: int = 0
    turned: int = 0
    lies: tuple = ()


LOOKS = (
    "bold",
    "italic",
    "color",
    "scale",
    "font",
    "underline",
    "strike",
    "raised",
    "apart",
)


@dataclass(frozen=True)
class Format:
    """Another look for part of the new text, from ``start`` to ``end``: only
    what is given changes. ``scale`` is how many times bigger it is."""

    start: int
    end: int
    bold: bool | None = None
    italic: bool | None = None
    color: tuple[float, float, float] | None = None
    scale: float | None = None
    font: str | None = None
    underline: bool | None = None
    strike: bool | None = None  # crossed out
    raised: str | None = None  # RAISED, LOWERED or LEVEL
    apart: float | None = None  # room between its letters, in sizes (0: the usual)

    @property
    def empty(self) -> bool:
        return all(getattr(self, name) is None for name in LOOKS)

    def to_list(self) -> list:
        color = list(self.color) if self.color is not None else None
        look = [self.bold, self.italic, color, self.scale, self.font, self.underline]
        look += [self.strike, self.raised, self.apart]
        return [self.start, self.end, *look]

    @classmethod
    def from_list(cls, data) -> Format:
        # (The journals written before 1.4 have only the first ones.)
        whole = [*data, *[None] * 5][:11]
        start, end, bold, italic, color, scale, font, underline, strike, raised, apart = whole
        return cls(
            int(start),
            int(end),
            None if bold is None else bool(bold),
            None if italic is None else bool(italic),
            None if color is None else tuple(float(value) for value in color),
            None if scale is None else float(scale),
            None if font is None else str(font),
            None if underline is None else bool(underline),
            None if strike is None else bool(strike),
            raised if raised in (RAISED, LOWERED, LEVEL) else None,
            None if apart is None else float(apart),
        )


@dataclass
class _Letter:
    """A letter (or a ligature) with everything drawn with it."""

    glyph: text_edit._Glyph
    text: str
    height: float
    riders: list = field(default_factory=list)
    twins: list = field(default_factory=list)  # the same letter drawn again (false bold)

    @property
    def x(self) -> float:
        return self.glyph.x

    @property
    def end(self) -> float:
        # (the box of a rider may be empty, at the start of the ligature)
        return max(glyph.box[2] for glyph in (self.glyph, *self.riders))

    @property
    def y(self) -> float:
        return self.glyph.y

    def all(self) -> list:
        return [self.glyph, *self.riders, *self.twins]


@dataclass
class _Run:
    """Text that the content writes in one go, on one line."""

    things: list
    left: float
    y: float
    right: float = 1e9


@dataclass
class _Line:
    letters: list[_Letter]
    y: float  # of its baseline
    size: float
    marker: list[_Letter] = field(default_factory=list)  # its bullet or number
    words: list[list[_Letter]] = field(default_factory=list)

    @cached_property  # (its letters do not change once the row is cut)
    def left(self) -> float:
        return self.letters[0].x

    @cached_property
    def right(self) -> float:
        return max(letter.end for letter in self.letters)

    @property
    def middle(self) -> float:
        return (self.left + self.right) / 2


@dataclass
class _Word:
    """A word of the text: its letters, and where a hyphen cut it in two."""

    letters: list[_Letter]
    line: int
    cut: int | None = None  # letters before the cut (the hyphen is apart)
    hyphen: _Letter | None = None

    @property
    def text(self) -> str:
        return "".join(letter.text for letter in self.letters)


@dataclass
class _Paragraph:
    lines: list[_Line]
    align: str = LEFT
    column: float = 0.0  # the right edge its lines can reach
    start: float = 0.0  # and the left one
    pitch: float = 0.0  # between the lines of others like it, if it has only one
    words: list[_Word] = field(default_factory=list)

    @property
    def left(self) -> float:
        return min(line.left for line in self.lines)

    @property
    def right(self) -> float:
        return max(line.right for line in self.lines)

    @property
    def body(self) -> float:
        """Where its lines start (the first one may be indented)."""
        rest = self.lines[1:] or self.lines
        return min(line.left for line in rest)

    @property
    def size(self) -> float:
        return max(line.size for line in self.lines)

    @property
    def top(self) -> float:
        return self.lines[0].y - 0.8 * self.lines[0].size

    @property
    def bottom(self) -> float:
        return self.lines[-1].y + 0.25 * self.lines[-1].size

    @property
    def step(self) -> float:
        if len(self.lines) > 1:
            return (self.lines[-1].y - self.lines[0].y) / (len(self.lines) - 1)
        return self.pitch or 1.2 * self.size

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)

    def everything(self) -> list[_Letter]:
        return [letter for line in self.lines for letter in (*line.marker, *line.letters)]


@dataclass
class _Rule:
    """A straight line drawn on the page, or the edge of a box."""

    x0: float
    y0: float
    x1: float
    y1: float


class _Page:
    """What a page says and draws, gathered for editing it."""

    starts: list[float] = []  # where the lines seen so far start, in order

    def __init__(self, page, turn: int = 0, trace: tuple | None = None) -> None:
        """``turn``: read the words that are level when the page is turned
        so. ``trace``: its letters, if they were read before."""
        self.page = page
        self.width, self.height = page.cropbox.width, page.cropbox.height
        self.spans, self.glyphs = trace or text_edit._read_trace(page)
        seen = None
        if turn:
            seen = page_level.seen_turned(turn, (self.width, self.height))
            self.spans, self.glyphs = _turned_trace(self.spans, self.glyphs, turn, seen)
            if turn in (90, 270):
                self.width, self.height = self.height, self.width
        self.scanned = any(
            self.spans[g.span].kind == INVISIBLE and not g.space for g in self.glyphs if g.letter
        )
        self.across, self.upright, self.frames, self.thin = _rules(page, seen)
        rows = self._rows(self._letters())
        self.lines = [line for row in rows for line in self._pieces(row) if line.letters]
        # Cells side by side without a line between them, closer than usual:
        # the other rows of the table say where each column starts.
        self.starts = sorted(line.left for line in self.lines)
        self.lines = [line for row in rows for line in self._pieces(row) if line.letters]
        self.lines.sort(key=lambda line: (line.y, line.left))
        self._hanging()
        self.paragraphs = self._gather()

    # -- letters

    def _letters(self) -> list[_Letter]:
        found: list[_Letter] = []
        places: dict[tuple, list[_Letter]] = {}
        last: _Letter | None = None
        for at, glyph in enumerate(self.glyphs):
            span = self.spans[glyph.span]
            if not glyph.letter or not span.level or span.kind == INVISIBLE:
                last = None
                continue
            if glyph.rider:
                if last is not None:
                    last.riders.append(glyph)
                    last.text += _spelled(glyph.letter)
                continue
            height = max(span.height, 1.0)
            if glyph.space:
                last = _Letter(glyph, " ", height)
                continue
            whole = _accented(last, glyph, self._room(at)) if last is not None else ""
            if whole:  # an accent drawn by itself over the letter before it
                last.twins.append(glyph)
                last.text = whole
                continue
            letter = _Letter(glyph, _spelled(glyph.letter), height)
            if glyph.letter == "\ufffd" and at + 1 < len(self.glyphs):
                # Some fonts have a narrow «f» for before an «i», and the
                # document does not say which letter it is.
                following = unicodedata.normalize("NFD", self.glyphs[at + 1].letter or " ")
                if following[0] in "iılj":
                    letter.text = "f"
            last = letter
            twin = None
            near = (round(glyph.x / 2), round(glyph.y / 2))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for other in places.get((near[0] + dx, near[1] + dy, glyph.letter), ()):
                        reach = 0.06 * height
                        if abs(other.x - glyph.x) <= reach and abs(other.y - glyph.y) <= reach:
                            twin = other
            if twin is not None:
                twin.twins.append(glyph)
                last = None
                continue
            places.setdefault((*near, glyph.letter), []).append(letter)
            found.append(letter)
        return found

    def _room(self, at: int) -> float:
        """How much a letter takes: up to where the next one starts."""
        glyph = self.glyphs[at]
        room = glyph.box[2] - glyph.box[0]
        if at + 1 < len(self.glyphs):
            following = self.glyphs[at + 1]
            if abs(following.y - glyph.y) < 0.1 and following.x > glyph.x - 0.1:
                room = min(room, following.x - glyph.x)
        return room

    # -- lines

    def _rows(self, letters: list[_Letter]) -> list[list[_Letter]]:
        """Letters on the same baseline, with the small ones above or under it
        (superscripts) that touch them."""
        by_height: dict[float, list[_Letter]] = {}
        rows: list[list] = []  # [baseline, height, letters]
        for letter in sorted(letters, key=lambda one: (round(one.y, 1), one.x)):
            by_height.setdefault(round(letter.y, 1), []).append(letter)
        for y in sorted(by_height):
            group = by_height[y]
            height = max(letter.height for letter in group)
            joined = None
            for row in reversed(rows[-6:]):
                if abs(row[0] - y) <= 0.12 * min(height, row[1]):
                    joined = row
                    break
            if joined is None:
                rows.append([y, height, list(group)])
            else:
                joined[2] += group
                joined[1] = max(joined[1], height)
        # Superscripts and subscripts go to the row of the letters they touch.
        for at, row in enumerate(rows):
            for other in rows[max(0, at - 6) : at + 7]:
                away = abs(other[0] - row[0])
                if other is row or row[1] >= 0.85 * other[1] or away > 0.6 * other[1]:
                    continue
                stay: list[_Letter] = []
                joined = _touching(row[2], other[2], away)
                for letter in row[2]:
                    (other[2] if id(letter) in joined else stay).append(letter)
                row[2] = stay
        whole = [row for row in rows if row[2]]
        return [sorted(row[2], key=lambda one: one.x) for row in whole]

    def _wall(self, x0: float, x1: float, y: float, height: float) -> bool:
        """Whether an upright rule stands between two letters of a line."""
        middle = y - 0.3 * height
        at = bisect_left(self.upright, x0 - 0.5, key=lambda rule: rule.x0)
        while at < len(self.upright) and self.upright[at].x0 <= x1 + 0.5:
            if self.upright[at].y0 <= middle <= self.upright[at].y1:
                return True
            at += 1
        return False

    def _pieces(self, row: list[_Letter]) -> list[_Line]:
        """The row cut where it jumps from one column or cell to another."""
        height = median(letter.height for letter in row)
        gaps = [
            after.x - before.end
            for before, after in zip(row, row[1:], strict=False)
            if after.x - before.end > WORD_GAP * height
        ]
        even = len(gaps) >= 3 and max(gaps) <= 1.6 * median(gaps) and max(gaps) < 4 * height
        limit = 1e9 if even else 1.8 * height
        # Among ordinary spaces, one much wider than the rest is a jump too.
        if not even and len(gaps) >= 4:
            limit = min(limit, max(3.2 * median(gaps), 0.9 * height))
        pieces, piece = [], [row[0]]
        wide = max(1.6 * (median(gaps) if len(gaps) >= 3 else 0.28 * height), 0.45 * height)
        for before, after in zip(row, row[1:], strict=False):
            gap = after.x - max(one.end for one in piece[-3:])
            column = gap > wide and self._starting_at(after.x) >= 3
            if (
                column
                or gap > limit
                or (gap > -0.2 * height and self._wall(before.end, after.x, after.y, height))
            ):
                pieces.append(piece)
                piece = []
            piece.append(after)
        pieces.append(piece)
        lines = [self._line(piece) for piece in pieces]
        # A bullet far from its text is still its bullet.
        joined: list[_Line] = []
        for line in lines:
            before = joined[-1] if joined else None
            if (
                before is not None
                and not before.marker
                and _is_marker("".join(one.text for one in before.letters), far=True)
                and line.left - before.right < 5 * height
                and not self._wall(before.right, line.left, line.y, height)
            ):
                line.marker = before.letters
                joined.pop()
            joined.append(line)
        return joined

    def _hanging(self) -> None:
        """The numbers of a justified list, as far from their text as any word
        from the next: the line below starts where that text does."""
        for at, line in enumerate(self.lines):
            if line.marker:
                continue
            words = _words_of(line.letters[:12])
            if len(words) < 2 or not _is_marker("".join(one.text for one in words[0]), far=True):
                continue
            start = words[1][0].x
            if start - line.left < 0.8 * line.size:
                continue
            for below in self.lines[at + 1 : at + 8]:
                down = below.y - line.y
                if down > 2.2 * line.size:
                    break
                if (
                    down > 0.8 * line.size
                    and abs(below.left - start) < 0.08 * line.size
                    and abs(below.size - line.size) < 0.1 * line.size
                ):
                    whole = line.letters
                    fresh = _Line(whole[len(words[0]) :], line.y, line.size, words[0])
                    self.lines[at] = fresh  # (a line remembers where it started)
                    break

    def _starting_at(self, x: float) -> int:
        return bisect_left(self.starts, x + 0.6) - bisect_left(self.starts, x - 0.6)

    def _line(self, letters: list[_Letter]) -> _Line:
        sizes = [letter.height for letter in letters]
        size = max(sizes, key=lambda one: (sizes.count(one), one)) if len(sizes) < 400 else sizes[0]
        base = [letter.y for letter in letters if letter.height >= 0.85 * size]
        line = _Line(letters, median(base or [letters[0].y]), size)
        words = _words_of(letters)
        if len(words) > 1:
            first = "".join(letter.text for letter in words[0])
            gap = words[1][0].x - max(one.end for one in words[0])
            others = [
                after[0].x - max(one.end for one in before)
                for before, after in zip(words[1:], words[2:], strict=False)
            ]
            usual = median(others) if others else 0.28 * size
            wide = gap > max(1.45 * usual, 0.4 * size)
            if _is_marker(first, far=wide) and (wide or first[0] in "•●○▪▫■□◦‣⁃∙➢➤✓✔❖\uf0b7\uf0a7"):
                line.marker = words[0]
                line.letters = [letter for word in words[1:] for letter in word]
        return line

    # -- paragraphs

    def _fence(
        self, x0: float, x1: float, y0: float, y1: float, above: _Line | None = None
    ) -> bool:
        """Whether a rule across (not an underline, as the one that goes from
        end to end of the line ``above``) lies between two lines."""
        at = bisect_left(self.across, y0, key=lambda rule: rule.y0)
        while at < len(self.across) and self.across[at].y0 <= y1:
            rule = self.across[at]
            if (
                min(rule.x1, x1) - max(rule.x0, x0) > 0.5 * (x1 - x0)
                and (rule.x0 < x0 - 1.2 and rule.x1 > x1 + 1.2)
                and not (
                    above is not None
                    and rule.y1 <= above.y + 0.25 * above.size
                    and abs(rule.x0 - above.left) <= 1.5
                    and abs(rule.x1 - above.right) <= 1.5
                )
            ):
                return True
            at += 1
        return False

    def _edges(self) -> tuple[dict[int, float], dict[int, bool]]:
        """For each line, how far right the ones that start as it does go,
        and whether there is something beside it."""
        starts = sorted(range(len(self.lines)), key=lambda at: self.lines[at].left)
        lefts = [self.lines[at].left for at in starts]
        found: dict[int, float] = {}
        besides: dict[int, bool] = {}
        for number, line in enumerate(self.lines):
            low = bisect_left(lefts, line.left - 2)
            high = bisect_left(lefts, line.left + 2)
            alike = [
                self.lines[at].right
                for at in starts[low:high]
                if abs(self.lines[at].size - line.size) <= 0.12 * line.size
            ]
            beside = min(
                (
                    other.marker[0].x if other.marker else other.left
                    for other in self._beside(line)
                    if other.left > line.right
                ),
                default=1e9,
            )
            for rule in self._walls_right(line):
                beside = min(beside, rule.x0 + 0.3 * line.size)
            # Another column, or the side of its cell, is where its own ends.
            found[number] = max(line.right, min(max(alike), beside - 0.5 * line.size))
            besides[number] = beside < 1e9
        return found, besides

    def _full(self, edges: dict[int, float], besides: dict[int, bool]) -> dict[int, float]:
        """How far right a line goes when no other word fits in it."""
        # A narrow column with others beside it ends where its lines do: the
        # blank between columns is not room for one more word.
        full = dict(edges)
        run: list[int] = []
        for at in [*sorted(range(len(self.lines)), key=self._place), None]:
            line = self.lines[at] if at is not None else None
            last = self.lines[run[-1]] if run else None
            if last is not None and not (
                line is not None
                and abs(line.left - last.left) <= 2
                and 0.7 * last.size <= line.y - last.y <= 1.8 * last.size
                and abs(line.size - last.size) <= 0.12 * last.size
            ):
                self._narrow(run, besides, full)
                run = []
            if at is not None:
                run.append(at)
        return full

    def _place(self, at: int) -> tuple[int, float]:
        line = self.lines[at]
        return round(line.left / 3), line.y

    def _narrow(self, run: list[int], besides: dict[int, bool], full: dict[int, float]) -> None:
        """The lines of a run end where the longest does, if two of them do."""
        lines = [self.lines[at] for at in run]
        if len(lines) < 4 or not any(besides[at] for at in run):
            return
        size = lines[0].size
        rights = sorted((line.right for line in lines), reverse=True)
        if rights[0] - lines[0].left >= 12 * size and rights[2] >= rights[0] - 2.5 * size:
            for at in run:
                full[at] = min(full[at], rights[0])

    def _walls_right(self, line: _Line):
        middle = line.y - 0.3 * line.size
        at = bisect_left(self.upright, line.right - 1, key=lambda rule: rule.x0)
        while at < len(self.upright):
            if self.upright[at].y0 <= middle <= self.upright[at].y1:
                yield self.upright[at]
                return
            at += 1

    def _beside(self, line: _Line):
        """The other lines at the same height as this one."""
        at = bisect_left(self.lines, line.y - line.size, key=lambda one: one.y)
        while at < len(self.lines) and self.lines[at].y <= line.y + line.size:
            other = self.lines[at]
            if other is not line and abs(other.y - line.y) < 0.8 * max(line.size, other.size):
                yield other
            at += 1

    def _gather(self) -> list[_Paragraph]:
        edges, besides = self._edges()
        full = self._full(edges, besides)
        done: list[_Paragraph] = []
        limits: list[float] = []
        fulls: list[float] = []
        open_: list[int] = []
        for number, line in enumerate(self.lines):
            open_ = [
                at for at in open_ if line.y - done[at].lines[-1].y <= 2.4 * done[at].lines[-1].size
            ]
            chosen = None
            for at in reversed(open_):
                if self._goes_on(done[at], line, max(fulls[at], full[number])):
                    chosen = at
                    break
            if chosen is None:
                done.append(_Paragraph([line]))
                limits.append(edges[number])
                fulls.append(full[number])
                open_.append(len(done) - 1)
            else:
                done[chosen].lines.append(line)
                limits[chosen] = max(limits[chosen], edges[number])
                fulls[chosen] = max(fulls[chosen], full[number])
        for paragraph, limit in zip(done, limits, strict=True):
            self._finish(paragraph, limit)
        steps = [(one.size, one.step) for one in done if len(one.lines) > 1]
        for paragraph in done:
            if len(paragraph.lines) > 1:
                continue
            size = paragraph.size
            # The points of its list, one under another, say it best.
            alike = [
                abs(other.lines[0].y - paragraph.lines[0].y)
                for other in done
                if other.lines[0].marker
                and paragraph.lines[0].marker
                and abs(other.lines[0].left - paragraph.left) <= 1.0
            ]
            alike = sorted(gap for gap in alike if 0.9 * size <= gap <= 1.6 * size)[:1]
            alike = alike or [step for other, step in steps if abs(other - size) <= 0.3]
            if alike:
                paragraph.pitch = min(median(alike), 1.6 * size)
        return done

    def _goes_on(self, paragraph: _Paragraph, line: _Line, limit: float) -> bool:
        last = paragraph.lines[-1]
        size = max(last.size, line.size)
        down = line.y - last.y
        if line.marker or not 0.7 * size <= down <= 2.2 * size:
            return False
        if abs(last.size - line.size) > 0.12 * size:
            return False
        if min(last.right, line.right) - max(last.left, line.left) <= 0:
            return False
        if len(paragraph.lines) > 1 and abs(down - paragraph.step) > 0.12 * paragraph.step + 0.5:
            return False
        if self._fence(
            max(last.left, line.left),
            min(last.right, line.right),
            last.y + 0.02 * size,
            line.y - 0.6 * size,
            last,
        ):
            return False
        if (
            self._all_bold(last) != self._all_bold(line)
            and all(self._all_bold(one) == self._all_bold(last) for one in paragraph.lines)
            and (
                self._all_bold(last)
                or len(paragraph.lines) > 1
                or last.letters[-1].text in ".:;!?…"
            )
        ):
            return False  # a title and its text
        first_word = _words_of(line.letters)[0]
        needed = max(one.end for one in first_word) - first_word[0].x + 0.2 * size
        full = last.right + needed > limit - 0.02 * (limit - last.left)
        if full and last.letters[-1].text in ".:;!?…" and not line.letters[0].text.islower():
            # A sentence ends there: a short list of phrases, unless there is
            # a real margin that several lines reach.
            reaching = sum(
                abs(one.right - last.right) <= 0.12 * size or one.right > last.right
                for one in self.lines
                if abs(one.left - line.left) <= 2 and abs(one.size - size) <= 0.12 * size
            )
            full = reaching >= 3 or last.right > self._wide
        near = max(1.5, 0.15 * size)
        if self._at_the_right(last) and self._at_the_right(line):
            return True
        if id(last) in self._flush_right and id(line) in self._flush_right:
            return True
        if len(paragraph.lines) == 1:
            if abs(line.left - last.left) <= near:
                return full
            if abs(line.middle - last.middle) <= 2.0:
                # Two centred lines, unless the second begins a text of its
                # own: a title over a paragraph as wide as the page.
                return last.left < line.left or not any(
                    0.7 * size <= one.y - line.y <= 2.2 * size and abs(one.left - line.left) <= near
                    for one in self.lines
                )
            if abs(line.right - last.right) <= 1.0 and line.left > last.left:
                return False
            if last.left - 6 * size <= line.left < last.left:  # the first line is indented
                return full
            return bool(last.left < line.left <= last.left + 4 * size and full)
        body = paragraph.lines[1].left
        if abs(line.left - body) <= near:
            return full or self._looks_centred(paragraph)
        if any(abs(line.middle - one.middle) > 2.0 for one in paragraph.lines[-2:]):
            return False
        # Centred, or so it is seen now: its first lines were as wide as each other.
        return self._looks_centred(paragraph) or (full and last.letters[-1].text not in ".:;!?…")

    @cached_property
    def _edge(self) -> float:
        """Where the text of the page ends on the right."""
        return max(line.right for line in self.lines)

    @cached_property
    def _wide(self) -> float:
        """What reaches this far has the look of a full line of the page."""
        return self.width - 1.35 * self._margin()

    @cached_property
    def _flush_right(self) -> set[int]:
        """The lines of whole paragraphs put against the right: they end at the
        same place and each starts at its own (justified ones start at one or
        two, with their first line)."""
        found: set[int] = set()
        run: list[_Line] = []

        def close() -> None:
            starts: list[float] = []
            for line in run:
                if all(abs(line.left - one) > 1.0 for one in starts):
                    starts.append(line.left)
            long = sum(line.right - line.left >= 12 * line.size for line in run)
            if len(starts) >= 3 and long >= 2:
                found.update(id(line) for line in run)

        for line in sorted(self.lines, key=lambda one: (round(one.right), one.y)):
            last = run[-1] if run else None
            if last is not None and not (
                abs(line.right - last.right) <= 0.8
                and 0.7 * last.size <= line.y - last.y <= 2.2 * last.size
                and abs(line.size - last.size) <= 0.12 * last.size
                and not line.marker
            ):
                close()
                run = []
            run.append(line)
        close()
        return found

    def _at_the_right(self, line: _Line) -> bool:
        """A line written against the right margin (a date, a signature), or a
        column of figures that ends at the same place."""
        if line.marker:
            return False
        if id(line) in self._flush_right:
            return True
        size = line.size
        alike = [one for one in self.lines if abs(one.right - line.right) <= 0.8]
        same_start = any(
            abs(one.left - line.left) <= 1.0 and abs(one.right - line.right) > 2
            for one in self.lines
            if one is not line and one.size == size
        )
        if same_start:
            return False
        if self._edge - line.right <= 2 and line.left > 0.4 * self.width:
            return True
        ragged = sum(abs(one.left - line.left) > 2 for one in alike)
        return ragged >= 2 and line.right - line.left < 12 * size

    @staticmethod
    def _looks_centred(paragraph: _Paragraph) -> bool:
        lines = paragraph.lines
        middles = [line.middle for line in lines]
        lefts = [line.left for line in lines]
        return (
            len(lines) > 1
            and max(middles) - min(middles) <= 2.0
            and max(lefts) - min(lefts) > max(2.0, 0.15 * paragraph.size)
        )

    def _all_bold(self, line: _Line) -> bool:
        return all(self.is_bold(letter) for letter in line.letters)

    def is_bold(self, letter: _Letter) -> bool:
        span = self.spans[letter.glyph.span]
        return bool(span.flags & BOLD) or "bold" in span.font_name.lower() or bool(letter.twins)

    def _finish(self, paragraph: _Paragraph, limit: float) -> None:
        """Its words, how it is aligned and how wide it can be."""
        lines = paragraph.lines
        width = self.width
        size = paragraph.size
        if all(self._at_the_right(line) for line in lines):
            paragraph.align = RIGHT
        elif self._looks_centred(paragraph):
            paragraph.align = CENTRED
        elif len(lines) == 1:
            line = lines[0]
            if not line.marker and self._in_the_middle(line, width):
                paragraph.align = CENTRED
        else:
            ends = [line.right for line in lines[:-1]]
            tight = sum(abs(end - max(ends)) <= max(1.0, 0.1 * size) for end in ends)
            if tight >= 0.8 * len(ends) and (len(lines) > 2 or self._stretched(lines[0])):
                paragraph.align = JUSTIFIED
        if paragraph.align == JUSTIFIED:
            paragraph.column = max(line.right for line in lines[:-1])
        elif paragraph.align == RIGHT:
            paragraph.column = paragraph.right
        elif paragraph.align == CENTRED:
            half = max(paragraph.right - paragraph.left, 0.0) / 2
            middle = median(line.middle for line in lines)
            margin = min(middle, width - middle) - self._margin()
            paragraph.column = middle + max(half, margin)
        else:
            paragraph.column = max(limit, width - self._margin()) if len(lines) == 1 else limit
        self._keep_clear(paragraph)
        for number, line in enumerate(lines):
            line.words = _words_of(line.letters)
            for at, letters in enumerate(line.words):
                before = paragraph.words[-1] if paragraph.words else None
                if (
                    at == 0
                    and before is not None
                    and before.line == number - 1
                    and before.cut is None
                    and len(before.letters) > 2
                    and before.letters[-1].text in _HYPHENS
                    and before.letters[-2].text[-1:].islower()
                    and letters[0].text[:1].islower()
                ):
                    before.hyphen = before.letters.pop()
                    before.cut = len(before.letters)
                    before.letters = before.letters + letters
                    before.line = number  # where it ends: the next cut is measured from here
                    continue
                paragraph.words.append(_Word(list(letters), number))

    def _in_the_middle(self, line: _Line, width: float) -> bool:
        """A line alone in the middle of the page, or of its text."""
        left = min(one.left for one in self.lines)
        right = max(one.right for one in self.lines)
        middle = (left + right) / 2 if right - left > 0.5 * width else width / 2
        far = line.left > max(0.15 * width, left + 0.08 * width)
        off = min(abs(line.middle - width / 2), abs(line.middle - middle))
        # A title almost as wide as the page: nothing else starts where it does.
        alone = all(one is line or abs(one.left - line.left) > 1.5 for one in self.lines)
        return (far and off <= 2.5) or (alone and len(self.lines) > 3 and off <= 1.0)

    def _stretched(self, line: _Line) -> bool:
        words = _words_of(line.letters)
        gaps = [
            after[0].x - max(one.end for one in before)
            for before, after in zip(words, words[1:], strict=False)
        ]
        # Letters written apart leave their own room at both sides of a space.
        inside = [
            after.x - before.end
            for word in words
            for before, after in zip(word, word[1:], strict=False)
        ]
        apart = min(max(median(inside), 0.0), 0.3 * line.size) if len(inside) >= 6 else 0.0
        return bool(gaps) and not (0.2 * line.size <= median(gaps) - 2 * apart <= 0.3 * line.size)

    def _margin(self) -> float:
        """The left margin of the page (the right one is taken to be the same)."""
        lefts = [line.left for line in self.lines]
        width = self.width
        return min(max(min(lefts, default=36.0), 18.0), 0.2 * width)

    def _keep_clear(self, paragraph: _Paragraph) -> None:
        """Its column ends before a rule or another text on its right."""
        size = paragraph.size
        top, bottom = paragraph.top, paragraph.bottom
        right = paragraph.right
        limit = paragraph.column
        walls = [rule for rule in self.upright if rule.y0 < bottom and rule.y1 > top]
        # In a cell, as far from its right side as it is from its left one.
        before = [rule.x1 for rule in walls if rule.x1 <= paragraph.left + 1]
        pad = min(max(paragraph.left - max(before), 2.0), size) if before else 2.0
        for rule in walls:
            if right - 1 <= rule.x0 < limit + pad:
                limit = min(limit, rule.x0 - pad)
        for line in self.lines:
            if line.left >= limit or line.y < top or line.y - 0.8 * line.size > bottom:
                continue
            start = line.marker[0].x if line.marker else line.left
            if start >= right - 0.5 and line not in paragraph.lines:
                limit = min(limit, start - 0.5 * size)
        cut = max(limit, right)
        if paragraph.align == CENTRED:
            middle = median(line.middle for line in paragraph.lines)
            for rule in self.upright:  # the same room on both sides
                if (
                    middle - (cut - middle) - 2 < rule.x1 <= paragraph.left + 1
                    and rule.y0 < bottom
                    and rule.y1 > top
                ):
                    cut = max(right, min(cut, 2 * middle - rule.x1 - 2))
        paragraph.column = cut
        paragraph.start = min(paragraph.left, paragraph.body)
        if paragraph.align == CENTRED:
            paragraph.start = 2 * median(line.middle for line in paragraph.lines) - cut
        elif paragraph.align == RIGHT:
            start = min(paragraph.left, self._margin())
            for rule in walls:
                if rule.x1 <= paragraph.left + 1:
                    start = max(start, rule.x1 + 2)
            for line in self.lines:
                if (
                    line.right < paragraph.left
                    and top <= line.y
                    and line.y - 0.8 * line.size <= bottom
                ):
                    start = max(start, line.right + 0.5 * size)
            paragraph.start = min(start, paragraph.left)


def _touching(small: list[_Letter], big: list[_Letter], away: float) -> set[int]:
    """Which of the ``small`` letters, on a baseline ``away`` from the one of
    the ``big`` ones, are raised or lowered beside them: the ones that touch a
    big one and the ones that follow those."""
    found: set[int] = set()
    small = sorted(small, key=lambda one: one.x)
    for way in (1, -1):
        before = None
        for letter in small[::way]:
            beside = any(
                letter.height < 0.85 * one.height
                and away <= 0.6 * one.height
                and (
                    -0.15 * one.height <= letter.x - one.end <= 1.2 * one.height
                    if way > 0
                    else -0.15 * one.height <= one.x - letter.end <= 0.35 * one.height
                )
                for one in big
            )
            if not beside and before is not None:
                gap = letter.x - before.end if way > 0 else before.x - letter.end
                beside = gap <= 0.6 * letter.height
            before = letter if beside else None
            if beside:
                found.add(id(letter))
    return found


def _accented(letter: _Letter, glyph, room: float) -> str:
    """The letter with the accent that ``glyph`` draws over it, which takes
    (almost) no ``room`` of its own. "" if it is not that."""
    apart = unicodedata.normalize("NFD", glyph.letter)
    marks = "".join(one for one in apart if unicodedata.combining(one))
    if not marks or not letter.text.strip():
        return ""
    near = 0.3 * letter.height
    if (
        room > 0.05 * letter.height
        or abs(glyph.y - letter.y) > 0.05 * letter.height
        or not letter.x - near <= glyph.x <= letter.end + near
    ):
        return ""
    base = {"ı": "i", "ȷ": "j"}.get(letter.text, letter.text)
    return unicodedata.normalize("NFC", base + marks)


def _is_marker(text: str, far: bool) -> bool:
    if len(text) == 1 and text in BULLETS:
        return far or text not in "-–—*·"
    return far and len(text) <= 8 and bool(_NUMBERED.match(text))


def _words_of(letters: list[_Letter]) -> list[list[_Letter]]:
    words: list[list[_Letter]] = []
    end = None
    for letter in letters:
        if end is None or letter.x - end > WORD_GAP * max(letter.height, words[-1][-1].height) * (
            0.75
        ):
            words.append([])
        words[-1].append(letter)
        end = letter.end if len(words[-1]) == 1 else max(end, letter.end)
    return words


def _turned_trace(spans: list, glyphs: list, turn: int, seen: tuple) -> tuple[list, list]:
    """The letters of a page as they are when it is turned."""
    a, b, c, d, e, f = seen
    out = []
    tall: dict[int, list[float]] = {}
    for glyph in glyphs:
        box = page_level.through(seen, glyph.box)
        tall.setdefault(glyph.span, []).append(box[3] - box[1])
        x, y = glyph.x * a + glyph.y * c + e, glyph.x * b + glyph.y * d + f
        out.append(replace(glyph, x=x, y=y, box=box))
    turned = []
    for at, span in enumerate(spans):
        height = span.height
        if turn in (90, 270) and at in tall:
            height = float(median(tall[at]))
        turned.append(replace(span, turn=_less(span.turn, turn), height=height))
    return turned, out


def _less(turn: int | None, done: int) -> int | None:
    return None if turn is None else (turn - done) % 360


def _own_drawings(page) -> list[dict]:
    """The page's own drawings: a mark or a note over it is not one of them."""
    drawings = page.get_cdrawings()
    if len(drawings) > MANY_DRAWINGS or (page.first_annot is None and page.first_widget is None):
        return drawings
    import pymupdf
    from pymupdf import mupdf

    found: list[dict] = []
    with text_edit._unturned(page) as inner:
        device = pymupdf.JM_new_lineart_device_Device(found, False, None)
        device.ptm = mupdf.FzMatrix(1, 0, 0, -1, 0, mupdf.fz_bound_page(inner).y1)
        mupdf.fz_run_page_contents(inner, device, mupdf.FzMatrix(), mupdf.FzCookie())
        mupdf.fz_close_device(device)
    return found


def _rules(page, seen: tuple | None = None):
    """The straight lines drawn on the page: across and upright, the boxes
    drawn, and every thin drawing (what may be an underline). ``seen``: the
    turn that puts the page level."""
    across: list[_Rule] = []
    upright: list[_Rule] = []
    frames: list[_Rule] = []
    thin: list[dict] = []
    try:
        drawings = _own_drawings(page)
    except Exception:
        drawings = []
    if len(drawings) > MANY_DRAWINGS:
        drawings = []

    def add(x0, y0, x1, y1) -> None:
        if seen is not None:
            x0, y0, x1, y1 = page_level.through(seen, (x0, y0, x1, y1))
        x0, x1 = min(x0, x1), max(x0, x1)
        y0, y1 = min(y0, y1), max(y0, y1)
        if y1 - y0 <= 2.5 and x1 - x0 > 3:
            across.append(_Rule(x0, y0, x1, y1))
        elif x1 - x0 <= 2.5 and y1 - y0 > 3:
            upright.append(_Rule(x0, y0, x1, y1))

    for drawing in drawings:
        items = drawing.get("items") or ()
        for item in items:
            if item[0] == "l":
                add(*item[1], *item[2])
            elif item[0] == "re":
                x0, y0, x1, y1 = item[1]
                if min(x1 - x0, y1 - y0) <= 2.5:
                    add(x0, y0, x1, y1)
                else:
                    add(x0, y0, x1, y0)
                    add(x0, y1, x1, y1)
                    add(x0, y0, x0, y1)
                    add(x1, y0, x1, y1)
                    if seen is not None:
                        x0, y0, x1, y1 = page_level.through(seen, (x0, y0, x1, y1))
                    frames.append(_Rule(x0, y0, x1, y1))
        if len(items) == 1 and items[0][0] in ("l", "re"):
            box = drawing["rect"]
            if seen is not None:
                box = page_level.through(seen, box)
                drawing = {**drawing, "rect": box}
            if box[3] - box[1] <= 3 and box[2] - box[0] > 1:
                thin.append(drawing)
    across.sort(key=lambda rule: rule.y0)
    upright.sort(key=lambda rule: rule.x0)
    return across, upright, frames, thin


def _color(span) -> tuple[float, float, float]:
    color = tuple(float(value) for value in span.color)
    if len(color) == 1:
        return color * 3
    if len(color) == 3:
        return color
    if len(color) == 4:
        c, m, y, k = color
        return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return (0.0, 0.0, 0.0)


def _kind_of(name: str, flags: int) -> str:
    """ "sans", "serif" or "mono": some programs mark every font as serif."""
    plain = text_edit._plain_name(name)
    if flags & MONO or "courier" in plain or "mono" in plain:
        return "mono"
    return "serif" if text_edit.has_serifs(plain, flags) else "sans"


def _known_name(name: str) -> str:
    name = re.sub(r"^[A-Z]{6}\+", "", name)
    name = re.split(r"[-,]", name)[0]
    name = re.sub(r"(PSMT|PS|MT)$", "", name)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)


def _lines_drawn(read, paragraph, still=frozenset()) -> list[dict]:
    """The lines drawn under (or through) its words, with those words."""
    found = []
    for drawing in read.thin:
        x0, y0, x1, y1 = drawing["rect"]
        middle = (y0 + y1) / 2
        for number, line in enumerate(paragraph.lines):
            if number in still or not line.words:
                continue
            size = line.size
            away = middle - line.y
            under = -0.02 * size <= away <= 0.3 * size
            through = -0.45 * size <= away <= -0.15 * size
            if not (under or through) or x0 < line.left - 1.5 or x1 > line.right + 1.5:
                continue
            letters = [
                letter for letter in line.letters if x0 - 0.5 <= (letter.x + letter.end) / 2 <= x1
            ]
            if letters:
                color = drawing.get("fill") or drawing.get("color") or (0.0,)
                thick = max(y1 - y0, float(drawing.get("width") or 0) or 0.3)
                found.append(
                    {
                        "box": (x0, y0, x1, y1),
                        "letters": {id(letter) for letter in letters},
                        "away": away,
                        "under": under,
                        "thick": thick,
                        "color": tuple(color),
                    }
                )
            break
    return found


def _stretches(paragraph, kind_of) -> tuple[tuple, ...]:
    """The stretches of its text whose letters are of a kind: (start, end,
    kind). ``kind_of`` says the one of each letter (None: none)."""
    found: list[list] = []
    at = 0
    for word in paragraph.words:
        for letter in word.letters:
            end = at + len(letter.text)
            kind = kind_of(letter)
            if kind is not None:
                if found and found[-1][1] >= at - 1 and found[-1][2] == kind:
                    found[-1][1] = end
                else:
                    found.append([at, end, kind])
            at = end
        at += 1
    return tuple(tuple(one) for one in found)


def _ruled(read, paragraph) -> tuple[tuple, tuple]:
    """The stretches of its text with a line under them, and with one through."""
    under: set[int] = set()
    through: set[int] = set()
    for line in _lines_drawn(read, paragraph):
        (under if line["under"] else through).update(line["letters"])
    return tuple(
        tuple(
            one[:2]
            for one in _stretches(paragraph, lambda x, w=which: True if id(x) in w else None)
        )
        if which
        else ()
        for which in (under, through)
    )


def _raised(paragraph) -> tuple[tuple[int, int, str], ...]:
    """The stretches of its text written small above or under the line."""
    base = {id(letter): line.y for line in paragraph.lines for letter in line.letters}
    return _stretches(
        paragraph, lambda letter: _height_of(letter, base.get(id(letter)), paragraph.size)
    )


def _height_of(letter: _Letter, base: float | None, size: float) -> str | None:
    if base is None or letter.height >= 0.85 * size:
        return None
    up = base - letter.y
    return RAISED if up > 0.12 * size else LOWERED if up < -0.04 * size else None


def _apart_now(paragraph) -> float:
    """The room its letters have between them besides their own, in sizes: 0
    unless it is seen that they were written apart (or close) on purpose."""
    gaps = [
        (after.x - before.end) / before.height
        for word in paragraph.words
        if word.cut is None
        for before, after in zip(word.letters, word.letters[1:], strict=False)
        if abs(before.y - after.y) < 0.1
    ]
    usual = median(gaps) if len(gaps) >= 4 else 0.0
    return usual if abs(usual) >= 0.012 else 0.0


def _looks(read, paragraph, bold: bool, italic: bool, color: tuple) -> tuple:
    """The stretches of its text that do not look as most of it does."""
    found: list[list] = []
    at = 0
    for word in paragraph.words:
        for letter in word.letters:
            span = read.spans[letter.glyph.span]
            look = (read.is_bold(letter), bool(span.flags & ITALIC), _color(span))
            end = at + len(letter.text)
            if look != (bold, italic, color):
                # (The space between two words alike looks as they do.)
                if found and found[-1][1] >= at - 1 and tuple(found[-1][2:]) == look:
                    found[-1][1] = end
                else:
                    found.append([at, end, *look])
            at = end
        at += 1
    return tuple(tuple(one) for one in found)


def page_paragraphs(
    doc, number: int, recognise: bool | None = False
) -> tuple[list[PageParagraph], str]:
    """The paragraphs of a page that can be edited, and why there are none
    ("" if there are; SCANNED or NOT_LEVEL if that is the reason, or
    ``scan_read.UNREAD`` if it is a picture whose text has to be recognised:
    that takes some seconds, and is done with ``recognise``; None: only if
    the text it has is not what the picture says)."""
    if not 0 <= number < doc.page_count:
        return [], NOT_THERE
    found, why = _paragraphs_of(doc, number)
    if scan_read.is_scan(doc[number]):
        read = _scanned_paragraphs(doc, number, recognise)
        if isinstance(read, str):  # (what was put on it can be edited all the same)
            return found, read
        return read + found, "" if read or found else SCANNED
    return found, why


def _scanned_paragraphs(doc, number: int, recognise: bool | None) -> list[PageParagraph] | str:
    """The paragraphs of a scanned page, where the picture has them, or why
    it has none."""
    import pymupdf

    scan = scan_read.read_scan(doc, number, recognise)
    if isinstance(scan, str):
        return scan
    with scan.sheet() as sheet:
        found, _why = _paragraphs_of(sheet, 0)
    there = pymupdf.Matrix(*scan.matrix)
    out = []
    for one in found:
        start = pymupdf.Point(one.left, one.baseline) * there
        mark = pymupdf.Point(one.marker_left, one.baseline) * there
        out.append(
            replace(
                one,
                page=number,
                box=tuple(pymupdf.Rect(one.box) * there),
                left=start.x,
                baseline=start.y,
                marker_left=mark.x,
                scan=one.box,
            )
        )
    return out


def _paragraphs_of(doc, number: int) -> tuple[list[PageParagraph], str]:
    page = doc[number]
    trace = text_edit._read_trace(page)
    spans, glyphs = trace
    # The ones that are level on the screen, first.
    ways = Counter(
        spans[glyph.span].turn
        for glyph in glyphs
        if glyph.letter.strip() and spans[glyph.span].kind != INVISIBLE
    )
    slanted = ways.pop(None, 0)
    found: list[PageParagraph] = []
    for turn in sorted(ways, key=lambda one: (one - page.rotation) % 360):
        found += _written_so(page, number, turn, trace)
    if found:
        return found, ""
    scanned = any(span.kind == INVISIBLE for span in spans) or page.get_images()
    if scanned:
        return [], SCANNED
    return [], NOT_LEVEL if slanted else NOT_THERE


def _written_so(page, number: int, turn: int, trace: tuple) -> list[PageParagraph]:
    """The paragraphs whose words are level when the page is turned so."""
    import pymupdf

    read = _Page(page, turn, trace)
    turned = (page.rotation - turn) % 360
    size = (page.cropbox.width, page.cropbox.height)
    seen = page_level.from_level(turn, size, page.rotation)
    found = []
    for paragraph in read.paragraphs:
        lines = paragraph.lines
        letters = [letter for line in lines for letter in line.letters]
        first = letters[len(letters) // 2] if len(letters) > 2 else letters[0]
        span = read.spans[first.glyph.span]
        flags = span.flags
        family = _kind_of(span.font_name, flags)

        box = pymupdf.Rect(paragraph.left, paragraph.top, paragraph.right, paragraph.bottom)
        bold = sum(read.is_bold(letter) for letter in letters) * 2 > len(letters)
        found.append(
            PageParagraph(
                number,
                page_level.through(seen, box) if turned else tuple(box),
                paragraph.text,
                round(paragraph.size, 2),
                _color(span),
                family,
                bold,
                bool(flags & ITALIC),
                paragraph.align,
                lines[0].y,
                paragraph.step,
                paragraph.start,
                max(paragraph.column - paragraph.start, 1.0),
                _known_name(span.font_name),
                _looks(read, paragraph, bold, bool(flags & ITALIC), _color(span)),
                (
                    "".join(letter.text for letter in lines[0].letters),
                    sum(max(0.0, letter.end - letter.x) for letter in lines[0].letters),
                ),
                *_ruled(read, paragraph),
                _raised(paragraph),
                round(_apart_now(paragraph), 3),
                "".join(letter.text for letter in lines[0].marker),
                lines[0].marker[0].x if lines[0].marker else 0.0,
                level=turn,
                turned=turned,
                lies=tuple(box) if turned else (),
            )
        )
    return found


# ---- writing it again ----------------------------------------------------------


@dataclass
class _Piece:
    """A letter to write: where it goes, measured from the start of its word."""

    glyph: text_edit._Glyph
    style: tuple
    dx: float
    end: float  # where it ends, from the start of the word too
    up: float = 0.0  # a superscript is written this much higher
    source: _Letter | None = None  # the letter of the page it was
    text: str = ""
    underline: bool | None = None  # None: as it was
    strike: bool | None = None


@dataclass
class _NewWord:
    pieces: list[_Piece]
    word: _Word | None = None  # the word of the page it is, untouched
    scale: float = 1.0  # how many times bigger it was made
    blank: float = 0.0  # how wide its font has the space, if it was given another
    wider: float = 0.0  # room added between its letters: the spaces beside get it too
    broken: bool = False  # it goes on in the next line: it is wider than one

    @property
    def width(self) -> float:
        return max((piece.end for piece in self.pieces), default=0.0)


@dataclass
class _NewLine:
    items: list[tuple[_Piece, float]]  # each letter and its x
    y: float
    same: int | None = None  # the line of the page it repeats
    shifted: bool = False  # not at the height the lines of the page have
    starts: bool = False  # it is the first one, or a line was broken before it

    def tallest(self, size: float) -> float:
        return max((piece.style[5] for piece, _x in self.items if piece.style), default=size)


class _Fonts:
    """Writes letters with the fonts of the page, or borrowed ones."""

    def __init__(self, doc, read: _Page) -> None:
        self.read = read
        self.fonts = text_edit._PageFonts(doc, read.page, read.spans, read.glyphs)
        self.borrowed: dict = {}
        self.look = ""
        self.plain = None  # the span of most of the paragraph
        self.others: dict = {}  # a letter of the page in each look asked for
        self.size = 0.0  # of most letters of the paragraph
        self.apart = 0.0  # room its letters have between them, in sizes

    def dress(self, letter: _Letter) -> None:
        riders = "".join(glyph.letter for glyph in letter.riders)
        for glyph in (letter.glyph, *letter.twins):
            if not glyph.style:
                self.fonts.dress(glyph, riders if glyph is letter.glyph else "")

    def new(self, text: str, model: _Letter) -> list[_Piece]:
        """The pieces that write ``text`` (without spaces) as ``model`` looks."""
        span = self.read.spans[model.glyph.span]
        self.dress(model)
        like = model.glyph if model.glyph.style else None
        written, look, borrowed = text_edit._new_letters(text, like, span, self.fonts, 0.0)
        self.borrowed.update(borrowed)
        self.look = self.look or look
        pieces, x = [], 0.0
        base = 0.0
        for glyph, style in written:
            pieces.append(_Piece(glyph, style, x, x + glyph.width, base, None, glyph.letter))
            x += glyph.width + self.apart * style[5]
        return pieces

    def restyled(self, piece: _Piece, look: Format, span) -> list[_Piece]:
        """The same letter with another look, in the same place. Letters drawn
        joined in one («fi») come out apart if they get another font."""
        font_key, kind, space, color, stroke, height, size = piece.style
        scale = look.scale or 1.0
        up = piece.up * scale
        if look.raised is not None:
            if height < 0.85 * self.size and abs(piece.up) > 0.04 * self.size:  # it was one
                scale *= self.size / height
            up = 0.0
            if look.raised in HEIGHTS:
                up = HEIGHTS[look.raised] * height * scale
                scale *= SMALL_LETTER
        glyph = piece.glyph
        width = piece.end - piece.dx
        now = self._look_of(span)
        wanted = (
            now[0],
            now[1] if look.bold is None else look.bold,
            now[2] if look.italic is None else look.italic,
        )
        if look.font is not None:
            wanted = text_edit.nearest_font(look.font, *wanted[1:])
        source = piece.source.glyph if piece.source is not None else piece.glyph
        if wanted != now and not piece.text and glyph.letter != source.letter:
            return []  # an accent drawn by itself: the new letter has its own
        letters = [(glyph, font_key, width)]
        text = piece.text or glyph.letter
        if wanted != now and text:
            if wanted not in self.others:
                self.others[wanted] = next(
                    (
                        other
                        for other in self.read.glyphs
                        if other.letter.strip()
                        and not other.rider
                        and self._look_of(self.read.spans[other.span]) == wanted
                    ),
                    None,
                )
            like = self.others[wanted]
            if like is not None and not like.style:
                self.fonts.dress(like, "")
            family = wanted[0] if look.font is None else re.sub(r"[-,]", " ", look.font)
            name = family + ("-" if wanted[1] or wanted[2] else "")
            name += ("Bold" if wanted[1] else "") + ("Italic" if wanted[2] else "")
            flags = span.flags & ~(BOLD | ITALIC)
            if look.font is not None:  # nor is it like the one it was
                flags &= ~(MONO | text_edit.SERIF)
            flags |= (BOLD if wanted[1] else 0) | (ITALIC if wanted[2] else 0)
            try:
                written, _look, borrowed = text_edit._new_letters(
                    text,
                    like if like is not None and like.style else None,
                    replace(span, font_name=name, flags=flags, size=size),
                    self.fonts,
                    0.0,
                )
            except CommandError:
                pass  # a sign of its own that no other font has: it stays as it is
            else:
                # (Which font it is is not told: another look was asked for.)
                self.borrowed.update(borrowed)
                letters = [(one, style[0], one.width) for one, style in written]
        if look.color is not None:
            space, color = 3, look.color
            stroke = stroke if kind == text_edit.STROKE else 0.0
        pieces, at = [], piece.dx
        for one, key, wide in letters:
            pieces.append(
                replace(
                    piece,
                    glyph=replace(one, width=one.width * scale),
                    style=(key, kind, space, color, stroke, height * scale, size * scale),
                    dx=at,
                    end=at + wide * scale,
                    up=up,
                    text=one.letter if len(letters) > 1 else piece.text,
                    underline=look.underline,
                    strike=look.strike,
                )
            )
            at += wide * scale
        return pieces

    def blank_of(self, piece: _Piece) -> float:
        """How wide a space is in the font a letter is to be written with."""
        spare = self.borrowed.get(piece.style[0]) if piece.style else None
        return spare.code(" ")[1] * piece.style[6] / 1000 if spare is not None else 0.0

    def _look_of(self, span) -> tuple[str, bool, bool]:
        family, bold, italic = text_edit._family(span.font_name)
        return family, bold or bool(span.flags & BOLD), italic or bool(span.flags & ITALIC)

    def again(self, letter: _Letter, start: float, base: float) -> list[_Piece]:
        """The pieces that write a letter of the page again, as it was."""
        self.dress(letter)
        if not letter.glyph.style:  # its font cannot be written with: a similar one
            pieces = self.new(letter.text, letter)
            for piece in pieces:
                piece.dx += letter.x - start
                piece.end += letter.x - start
                piece.up = base - letter.y
            return pieces
        width = letter.end if not letter.glyph.width else letter.x + letter.glyph.width
        pieces = [
            _Piece(
                letter.glyph,
                letter.glyph.style,
                letter.x - start,
                width - start,
                base - letter.y,
                letter,
                letter.text,
            )
        ]
        for twin in letter.twins:
            if twin.style:
                place = twin.x - start
                pieces.append(_Piece(twin, twin.style, place, width - start, base - twin.y, letter))
        return pieces


def _spelled(letter: str) -> str:
    """Letters drawn joined in one («ﬁ») as the letters they are."""
    return unicodedata.normalize("NFKC", letter) if "\ufb00" <= letter <= "\ufb06" else letter


def _kept_word(fonts: _Fonts, word: _Word, lines: list[_Line], whole_line: int) -> _NewWord:
    """A word of the page, joined again if a hyphen cut it in two."""
    pieces: list[_Piece] = []
    parts = [word.letters]
    first_line = word.line
    if word.cut is not None:
        parts = [word.letters[: word.cut], word.letters[word.cut :]]
        first_line = word.line - 1
    at = 0.0
    for number, letters in enumerate(parts):
        if not letters:
            continue
        base = lines[first_line + number].y if len(parts) > 1 else lines[word.line].y
        start = letters[0].x
        part = [piece for letter in letters for piece in fonts.again(letter, start, base)]
        for piece in part:
            piece.dx += at
            piece.end += at
        pieces += part
        at = max((piece.end for piece in part), default=at)
    return _NewWord(pieces, word)


def _changed_word(fonts: _Fonts, word: _Word, new: str, lines: list[_Line]) -> _NewWord:
    """``word`` turned into ``new``: the letters at its start and its end that
    stay keep their look; the ones in the middle look as those beside them."""
    letters = word.letters
    start = 0
    said = 0
    while start < len(letters) and new.startswith(letters[start].text, said):
        said += len(letters[start].text)
        start += 1
    stop, tail = len(letters), len(new)
    while (
        stop > start
        and tail - len(letters[stop - 1].text) >= said
        and new.endswith(letters[stop - 1].text, 0, tail)
    ):
        tail -= len(letters[stop - 1].text)
        stop -= 1
    model = letters[start - 1] if start else letters[min(start, len(letters) - 1)]
    pieces: list[_Piece] = []
    at = 0.0

    def add(more: list[_Piece]) -> None:
        nonlocal at
        for piece in more:
            piece.dx += at
            piece.end += at
        pieces.extend(more)
        at = max((piece.end + fonts.apart * piece.style[5] for piece in more), default=at)

    def keep(some: list[_Letter]) -> None:
        if not some:
            return
        cut = word.cut
        groups = [some]
        if cut is not None:
            numbers = {id(letter): number for number, letter in enumerate(letters)}
            groups = [
                [letter for letter in some if numbers[id(letter)] < cut],
                [letter for letter in some if numbers[id(letter)] >= cut],
            ]
        for number, group in enumerate(groups):
            if group:
                line = word.line - 1 + number if cut is not None else word.line
                base = lines[line].y
                add([p for one in group for p in fonts.again(one, group[0].x, base)])

    keep(letters[:start])
    if said < tail:
        more = fonts.new(new[said:tail], model)
        add(more)
    keep(letters[stop:])
    return _NewWord(pieces)


def _new_words(fonts: _Fonts, paragraph: _Paragraph, text: str) -> list:
    """The words of the new text, each with its look; "\\n" between two words
    where a line was broken on purpose."""
    old = [word.text for word in paragraph.words]
    new = [token for token in TOKENS.findall(text) if token == "\n" or not token.isspace()]
    out: list = []
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for tag, a0, a1, b0, b1 in matcher.get_opcodes():
        if tag == "equal":
            out += [
                _kept_word(fonts, paragraph.words[at], paragraph.lines, a0) for at in range(a0, a1)
            ]
            continue
        if tag == "delete":
            continue
        fresh = new[b0:b1]
        pairs = _paired(old[a0:a1], fresh)
        for at, token in enumerate(fresh):
            if token == "\n":
                out.append("\n")
                continue
            if at in pairs:
                word = paragraph.words[a0 + pairs[at]]
                out.append(_changed_word(fonts, word, token, paragraph.lines))
                continue
            near = a0 + min(at, max(a1 - a0 - 1, 0)) if a1 > a0 else a0 - 1
            near = min(max(near, 0), len(paragraph.words) - 1)
            word = paragraph.words[near]
            model = word.letters[-1 if a1 == a0 and a0 > 0 else 0]
            if model.height < 0.85 * paragraph.size:  # never as small as a superscript
                model = max(word.letters, key=lambda letter: letter.height)
            out.append(_NewWord(fonts.new(token, model)))
    return out


def _together(looks: list[Format]) -> Format:
    """Several looks over the same letter: of each thing, the last one said."""
    said = {}
    for look in looks:
        for name in LOOKS:
            value = getattr(look, name)
            if value is not None:
                said[name] = value
    return Format(looks[0].start, looks[0].end, **said)


def _with_looks(fonts: _Fonts, words: list, text: str, formats: tuple) -> list:
    """The words with the looks asked for on parts of them."""
    out = []
    tokens = [
        one for one in TOKENS.finditer(text) if one.group() == "\n" or not one.group().isspace()
    ]
    for word, token in zip(words, tokens, strict=True):
        looks = [one for one in formats if one.start < token.end() and one.end > token.start()]
        if word == "\n" or not looks:
            out.append(word)
            continue
        pieces: list[_Piece] = []
        at = place = token.start()
        was = now = shift = 0.0  # where the letter before ended, before and after
        wider = 0.0  # what its last letter leaves besides
        for piece in word.pieces:
            if piece.text:
                place = at
                at += len(piece.text)
            twin = not piece.text  # the same letter drawn again, to look bolder
            new = [piece]
            here = [look for look in looks if look.start <= place < look.end]
            extra = 0.0
            if here:
                look = _together(here)
                if twin and look.bold is False:
                    continue
                source = piece.source.glyph.span if piece.source else piece.glyph.span
                span = fonts.read.spans[source] if source >= 0 else fonts.plain
                new = fonts.restyled(piece, look, span)
                if look.apart is not None and new:
                    apart = max(-MOST_APART, min(MOST_APART, look.apart))
                    extra = (apart - fonts.apart) * new[-1].style[5]
            if not twin:
                shift = now - was
                was, now = piece.end, new[-1].end + shift + extra
                wider = extra
            pieces += [replace(one, dx=one.dx + shift, end=one.end + shift) for one in new]
        whole = [
            one.scale
            for one in looks
            if one.scale and one.start <= token.start() and one.end >= token.end()
        ]
        in_font = any(
            one.font and one.start <= token.start() and one.end >= token.end() for one in looks
        )
        out.append(
            _NewWord(
                pieces,
                scale=whole[-1] if whole else 1.0,
                blank=fonts.blank_of(pieces[0]) if in_font and pieces else 0.0,
                wider=wider,
            )
        )
    return out


def _paired(old: list[str], new: list[str]) -> dict[int, int]:
    """Which of the words taken away each new one was, if it was one."""
    pairs: dict[int, int] = {}
    last = -1
    for at, token in enumerate(new):
        best, best_score = None, 0.5
        for number in range(last + 1, min(len(old), last + 8)):
            score = difflib.SequenceMatcher(None, old[number], token).ratio()
            if score > best_score:
                best, best_score = number, score
        if best is not None:
            pairs[at] = best
            last = best
    return pairs


@dataclass
class _Shape:
    """The room the lines have."""

    first: float  # where the first line starts
    body: float  # and the others
    right: float  # where they end
    space: float  # between two words
    align: str

    def between(self, one: _NewWord, other: _NewWord) -> float:
        """Between these two: as wide as their font has it if both got another."""
        more = 0.0
        if one.wider and other.wider:
            more = one.wider + other.wider
        if one.blank and other.blank:
            return min(one.blank, other.blank) + more
        return max(self.space * min(one.scale, other.scale) + more, 0.05)


def _space_of(fonts: _Fonts, paragraph: _Paragraph) -> float:
    """The room between two words when nothing stretches it."""
    size = paragraph.size
    lines = paragraph.lines
    if paragraph.align == JUSTIFIED:
        lines = lines[-1:]  # the last line of a justified paragraph is not stretched
    gaps = []
    for line in lines:
        gaps += [
            after[0].x - max(one.end for one in before)
            for before, after in zip(line.words, line.words[1:], strict=False)
        ]
    if len(gaps) >= 2 or (gaps and paragraph.align != JUSTIFIED):
        return min(max(median(gaps), 0.15 * size), 0.6 * size)
    letter = paragraph.words[0].letters[0]
    fonts.dress(letter)
    font = letter.glyph.font
    code = font.code_for_new(" ") if font is not None else None
    if code is not None and font.width(code) > 0:
        return font.width(code) * fonts.read.spans[letter.glyph.span].size / 1000
    return 0.25 * size


def _broken(words: list, room: float) -> list:
    """A word wider than the line (in a narrow cell) goes on in the next one,
    instead of over what is beside it."""
    out: list = []
    for word in words:
        if word == "\n" or word.width <= room:
            out.append(word)
            continue
        part: list[_Piece] = []
        start = 0.0
        for piece in word.pieces:
            if part and piece.text and piece.end - start > room:
                out.append(replace(word, pieces=part, word=None, broken=True))
                part, start = [], piece.dx
            part.append(replace(piece, dx=piece.dx - start, end=piece.end - start))
        out.append(replace(word, pieces=part, word=None))
    return out


def _wrapped(
    words: list, paragraph: _Paragraph, shape: _Shape, reshape: bool, listed: bool = False
) -> list[_NewLine]:
    """The words in lines. A line that would say the same as one of the page
    is that line, untouched. ``listed``: each line broken on purpose starts
    another point of a list."""
    lines = paragraph.lines
    old = paragraph.words
    order = {id(word): number for number, word in enumerate(old)}
    firsts: dict[int, int] = {}  # first word of each line → that line
    for number, word in enumerate(old):
        line = word.line if word.cut is None else word.line - 1
        if word.cut is None or number and line not in firsts:
            firsts.setdefault(line, number)
    starts = {number: line for line, number in firsts.items()}
    # Lines of the page that begin or end inside a word cut by a hyphen can
    # only be repeated together with the next one: they are handled as a run.
    out: list[_NewLine] = []
    step = paragraph.step
    at = 0

    def height(number: int) -> float:
        if number < len(lines):
            return lines[number].y
        return lines[-1].y + step * (number - len(lines) + 1)

    def number_of(item) -> int | None:
        if item == "\n" or item.word is None:
            return None
        return order[id(item.word)]

    def repeats(at: int) -> tuple[int, int, int] | None:
        """The lines of the page that can be repeated from word ``at`` on:
        (first line, how many, where the words go on)."""
        first = number_of(words[at])
        if first is None or first not in starts or reshape:
            return None
        line = starts[first]
        if (line == 0) != (not out):
            return None  # the first line may be indented
        end = first
        last = line
        while end < len(old) and (
            (old[end].line if old[end].cut is None else old[end].line - 1) <= last
        ):
            if old[end].cut is not None and old[end].line > last:
                last = old[end].line
            end += 1
        count = end - first
        if at + count > len(words):
            return None
        if any(number_of(words[at + n]) != first + n for n in range(count)):
            return None
        after = words[at + count] if at + count < len(words) else None
        closing = last == len(lines) - 1
        if after is None:
            if not closing and shape.align == JUSTIFIED:
                return None  # it was stretched and now it is the last one
        elif after != "\n" and not (number_of(after) == end and not closing):
            # What follows is not what followed: would its first word have
            # come up to this line?
            right = lines[last].right
            if closing or right + shape.space + after.width <= shape.right + 0.3:
                return None
        return line, last - line + 1, at + count

    starts_here = True
    while at < len(words):
        if words[at] == "\n":
            at += 1
            starts_here = True
            if at < len(words) and words[at] == "\n":  # an empty line
                out.append(_NewLine([], height(len(out))))
            continue
        again = repeats(at)
        if again is not None:
            first, count, at = again
            for number in range(first, first + count):
                out.append(_NewLine([], height(len(out)), number, starts=starts_here))
                starts_here = False
            continue
        left = shape.first if not out or (listed and starts_here) else shape.body
        room = shape.right - left
        chosen = [words[at]]
        wide = words[at].width
        at += 1
        while at < len(words) and words[at] != "\n" and not chosen[-1].broken:
            more = shape.between(chosen[-1], words[at]) + words[at].width
            if wide + more > room + 0.3:
                break
            wide += more
            chosen.append(words[at])
            at += 1
        closing = at >= len(words) or words[at] == "\n"
        spare = 0.0  # what each space is stretched
        x = left
        if shape.align == JUSTIFIED and not closing and len(chosen) > 1:
            spare = (room - wide) / (len(chosen) - 1)
        elif shape.align == CENTRED:
            x = left + (room - wide) / 2
        elif shape.align == RIGHT:
            x = left + room - wide
        items = []
        for word, following in zip(chosen, [*chosen[1:], None], strict=True):
            items += [(piece, x + piece.dx) for piece in word.pieces]
            if following is not None:
                x += word.width + shape.between(word, following) + spare
        out.append(_NewLine(items, height(len(out)), starts=starts_here))
        starts_here = False
    return out


def _apart(lines: list[_NewLine], paragraph: _Paragraph, step: float) -> None:
    """The lines ``step`` points from one another, from the first one on."""
    for number, line in enumerate(lines):
        y = paragraph.lines[0].y + number * step
        if abs(line.y - y) > 0.01:
            line.y = y
            line.shifted = True


def _spread(lines: list[_NewLine], paragraph: _Paragraph, step: float) -> None:
    """Lines with bigger (or smaller) letters need more room (or less)."""
    size = paragraph.size
    drop = 0.0
    for number, line in enumerate(lines):
        more = line.tallest(size) / size - 1
        if line.same is not None or abs(more) < 0.01:
            more = 0.0
        drop += more * (0.8 * size if number == 0 else step)
        if abs(drop) > 0.01:
            line.y += drop
            line.shifted = True


# ---- the change ---------------------------------------------------------------


@dataclass(frozen=True)
class EditParagraph:
    """Write ``text`` in a paragraph that says ``old`` in ``box`` (as seen),
    move it ``dx``, ``dy`` points, make it ``width`` points wide (0: as it
    is) or, with no text, take it away. ``flow``: what lies under it makes
    room or comes up. ``align`` ("" as it is) puts its lines against another
    side, and ``leading`` (0: as they are) says how far apart they go, in sizes
    of its letter. ``mark`` puts before it a bullet or a number («•», «1.»),
    or takes away the one it has (""; None leaves it), and ``indent`` moves it
    to the right (or to the left) that many points, its right side where it is.
    ``copy`` keeps the page as it was; ``look`` says which font had to be
    borrowed."""

    page: int
    box: Box
    old: str
    text: str
    dx: float = 0.0
    dy: float = 0.0
    width: float = 0.0
    flow: bool = True
    copy: DeletePages | None = None
    look: str = ""
    formats: tuple[Format, ...] = ()  # other looks for parts of ``text``
    align: str = ""
    leading: float = 0.0
    mark: str | None = None
    indent: float = 0.0
    scan: tuple = ()  # its place on the straightened picture of a scanned page
    level: int = 0  # the turn that puts its words level (``page_level``); ``box`` and
    # the way it moves are the ones of the page turned so

    text_change = True  # the letters of this page are different afterwards

    @property
    def same_look(self) -> bool:
        """Nothing changes but, maybe, its text, its place and its width."""
        given = self.formats or self.align or self.leading or self.indent
        return not given and self.mark is None

    @property
    def only_moves(self) -> bool:
        return self.text == self.old and self.same_look and bool(self.dx or self.dy)

    def pages(self) -> list[int]:
        return [self.page]

    def prepared(self, doc) -> EditParagraph:
        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"{NOT_THERE}: there is no page {self.page + 1}")
        # (Without a change on a scan: its look is in the picture.) Otherwise
        # it fails here, before touching anything.
        look = ""
        if not self.scan:
            with contextlib.closing(self.steps(doc)) as steps:
                look = next(steps)
        return replace(self, copy=copy_of_pages(doc, [self.page]), look=look)

    def apply(self, doc) -> list[int]:
        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"{NOT_THERE}: there is no page {self.page + 1}")
        try:
            self._apply_once(doc)
        except CommandError:
            # Its letters may be in a piece kept apart from the page: with it
            # written in the page itself they can be moved. (Undo brings back
            # the page as it was.)
            from app.core import page_forms

            if self.scan or not page_forms.unfold(doc, self.page):
                raise
            try:
                self._apply_once(doc)
            except CommandError:
                self._put_back(doc)
                raise
        return [self.page]

    def _apply_once(self, doc) -> None:
        begun = False
        try:
            if self.scan:
                begun = True
                self._on_the_scan(doc)
            else:
                for _look in self.steps(doc):
                    begun = True
        except CommandError:
            if begun:
                self._put_back(doc)
            raise
        except Exception as error:  # PyMuPDF raises several unrelated error types
            if begun:
                self._put_back(doc)
            raise CommandError(f"text_edit: cannot change the paragraph: {error}") from error

    def steps(self, doc):
        """Do it in two steps: once it is worked out (how its letters look is
        given then, and nothing is touched yet), going on writes it."""
        with page_level.levelled(doc, self.page, self.level) as lent:
            change = _Change(doc, self)
            yield change.look
            change.carry_out()
            lent.redraw |= change.redrawn

    def _on_the_scan(self, doc) -> None:
        import pymupdf

        from app.core import scan_edit

        scan = scan_read.read_scan(doc, self.page)
        if isinstance(scan, str):
            raise CommandError(f"{scan}: its text could not be read")
        # The way it was dragged, as the straightened picture sees it.
        back = ~pymupdf.Matrix(*scan.matrix)
        dx = self.dx * back.a + self.dy * back.c
        dy = self.dx * back.b + self.dy * back.d
        order = replace(self, page=0, box=self.scan, dx=dx, dy=dy, copy=None, scan=())
        scan_edit.edit(doc, self.page, order)

    def _put_back(self, doc) -> None:
        if self.copy is not None and self.copy.kept:
            with contextlib.suppress(CommandError):
                put_back_pages(doc, self.copy)

    def undo(self, doc) -> list[int]:
        return put_back_pages(doc, self.copy)

    def to_dict(self) -> dict:
        copy = self.copy.to_dict() if self.copy is not None else None
        if copy is not None and len(self.copy.kept) > MAX_JOURNAL_COPY:
            copy["kept"] = ""
        return {
            "what": "edit_paragraph",
            "page": self.page,
            "box": list(self.box),
            "old": self.old,
            "new": self.text,
            "dx": self.dx,
            "dy": self.dy,
            "width": self.width,
            "flow": self.flow,
            "copy": copy,
            "look": self.look,
            "formats": [one.to_list() for one in self.formats],
            "align": self.align,
            "leading": self.leading,
            "mark": self.mark,
            "indent": self.indent,
            "scan": list(self.scan),
            "level": self.level,
        }

    @classmethod
    def from_dict(cls, data: dict) -> EditParagraph:
        copy = data.get("copy")
        return cls(
            int(data["page"]),
            tuple(float(value) for value in data["box"]),
            str(data["old"]),
            str(data["new"]),
            float(data.get("dx") or 0),
            float(data.get("dy") or 0),
            float(data.get("width") or 0),
            bool(data.get("flow", True)),
            DeletePages.from_dict(copy) if copy else None,
            str(data.get("look") or ""),
            tuple(Format.from_list(one) for one in data.get("formats") or ()),
            str(data.get("align") or ""),
            float(data.get("leading") or 0),
            None if data.get("mark") is None else str(data["mark"]),
            float(data.get("indent") or 0),
            tuple(float(value) for value in data.get("scan") or ()),
            int(data.get("level") or 0),
        )


def clean(text: str) -> str:
    """The text as it is written: single spaces, lines broken on purpose."""
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\u2029", "\n")
    text = text.replace("\u2028", "\n")
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def cleaned(text: str, formats) -> tuple[Format, ...]:
    """The looks of parts of a text as it was typed, for the text as it is
    written (``clean``): its letters are the same, only the spaces change."""
    letters = [0]
    for letter in text:
        letters.append(letters[-1] + (not letter.isspace()))
    places = [at for at, letter in enumerate(clean(text)) if not letter.isspace()]
    out = []
    for one in formats:
        first, last = letters[min(one.start, len(text))], letters[min(one.end, len(text))]
        if first < last <= len(places):
            out.append(replace(one, start=places[first], end=places[last - 1] + 1))
    return tuple(out)


def edit_paragraph(
    paragraph: PageParagraph,
    text: str,
    dx: float = 0.0,
    dy: float = 0.0,
    width: float = 0.0,
    flow: bool = True,
    formats: tuple[Format, ...] = (),
    align: str = "",
    leading: float = 0.0,
    mark: str | None = None,
    indent: float = 0.0,
) -> EditParagraph | None:
    """The order that leaves ``paragraph`` saying ``text``, there and that
    wide. None if nothing changes."""
    text = clean(text)
    moved = abs(dx) > 0.05 or abs(dy) > 0.05
    reshaped = width > 0 and abs(width - paragraph.width) > 0.5
    formats = tuple(one for one in formats if one.start < min(one.end, len(text)))
    if align == paragraph.align or align not in ALIGNMENTS:
        align = ""
    if leading and len(paragraph.text) and abs(leading * paragraph.size - paragraph.step) < 0.05:
        leading = 0.0
    if mark == paragraph.marker:
        mark = None
    if (align or paragraph.align) in (CENTRED, RIGHT):
        indent = 0.0
    same = text == paragraph.text and mark is None
    same = same and not (formats or align or leading or indent)
    if same and not moved and not reshaped:
        return None
    dx, dy = page_level.way(paragraph.turned, float(dx), float(dy))
    return EditParagraph(
        paragraph.page,
        paragraph.lies or paragraph.box,
        paragraph.text,
        text,
        dx if moved else 0.0,
        dy if moved else 0.0,
        max(float(width), SMALLEST_WIDTH) if reshaped else 0.0,
        bool(flow),
        formats=formats,
        align=align,
        leading=min(max(float(leading), CLOSEST), FARTHEST) if leading else 0.0,
        mark=mark,
        indent=float(indent),
        scan=tuple(paragraph.scan),
        level=paragraph.level,
    )


class _Change:
    """A change worked out against the page as it is, ready to be made."""

    def __init__(self, doc, order: EditParagraph) -> None:
        self.doc, self.order = doc, order
        self.redrawn: set[int] = set()  # marks that changed
        self.number = order.page
        page = doc[order.page]
        if page.rotation:
            raise CommandError(f"{NOT_LEVEL}: the page is turned")
        self.read = read = _Page(page)
        self.paragraph = paragraph = self._find()
        self.fonts = _Fonts(doc, read)
        self.fonts.size = paragraph.size
        self.fonts.apart = _apart_now(paragraph)
        self.moved = bool(order.dx or order.dy)
        self.letters = paragraph.everything()
        self.deleted = not order.text
        self.untouched = order.text == order.old and not order.width and order.same_look
        had = paragraph.lines[0].marker
        self.had_mark = "".join(letter.text for letter in had)
        # Every line broken on purpose is another point of the list.
        self.listed = not self.deleted and bool(self.had_mark if order.mark is None else order.mark)
        self.remarked = order.mark is not None or bool(order.indent)
        if self.deleted:
            self.lines: list[_NewLine] = []
        else:
            self.lines = self._new_lines()
        self.look = self.fonts.look
        # The lines that stay exactly where they are are not even taken out.
        self.still = {
            line.same
            for number, line in enumerate(self.lines)
            if line.same is not None and line.same == number and not self.moved and not line.shifted
        }
        self.things: list = []
        self.stretched: list = []  # rules and boxes made longer, and how much
        self._make_room()
        self.counted = self._count_again()

    def _find(self) -> _Paragraph:
        order = self.order
        best, best_away = None, 1e9
        for paragraph in self.read.paragraphs:
            if not text_edit._same_letters(paragraph.text, order.old):
                continue
            away = abs(paragraph.left - order.box[0]) + abs(paragraph.top - order.box[1])
            if away < best_away:
                best, best_away = paragraph, away
        if best is None or best_away > 40:
            if self.read.scanned and not self.read.paragraphs:
                raise CommandError(f"{SCANNED}: these letters were recognised in a picture")
            raise CommandError(f"{NOT_THERE}: the paragraph is not there")
        return best

    # -- the lines

    def _new_lines(self) -> list[_NewLine]:
        paragraph, order = self.paragraph, self.order
        if self.untouched:
            return [_NewLine([], line.y, at) for at, line in enumerate(paragraph.lines)]
        first = paragraph.lines[0].left
        body = paragraph.body if len(paragraph.lines) > 1 else first
        right = paragraph.column
        align = paragraph.align
        left = min(first, body)
        if order.width:
            if align == CENTRED:
                middle = median(line.middle for line in paragraph.lines)
                first = body = middle - order.width / 2
                right = middle + order.width / 2
            elif align == RIGHT:
                first = body = right - order.width
            else:
                right = left + order.width
        elif align in (CENTRED, RIGHT):
            first = body = paragraph.start
        if order.align:
            align = order.align
            if align in (CENTRED, RIGHT):
                first = body = min(first, body)  # neither of them is indented
        marker = paragraph.lines[0].marker
        self.mark_left = marker[0].x if marker else min(first, body)
        if order.mark is not None:
            if align in (CENTRED, RIGHT):
                align = LEFT
                first = body = self.mark_left = paragraph.left
            if not order.mark:  # its text goes where the bullet was
                first = body = self.mark_left
            elif not marker:
                items = 1 + order.text.count("\n")
                widest = max(self._mark_width(next_marker(order.mark, n)) for n in {0, items - 1})
                hang = max(HANG * paragraph.size, widest + 0.5 * paragraph.size)
                first = body = self.mark_left + hang
        if order.indent:
            by = order.indent
            by = max(by, 4.0 - min(self.mark_left, first, body))
            by = min(by, right - max(first, body) - SMALLEST_WIDTH)
            first, body, self.mark_left = first + by, body + by, self.mark_left + by
        shape = _Shape(first, body, right, _space_of(self.fonts, paragraph), align)
        words = _new_words(self.fonts, paragraph, order.text)
        if order.formats:
            self.fonts.plain = self.read.spans[self.letters[0].glyph.span]
            words = _with_looks(self.fonts, words, order.text, order.formats)
        words = _broken(words, right - max(first, body) + 0.45 * paragraph.size)
        reshaped = bool(order.width or order.align or order.indent)
        reshaped = reshaped or order.mark is not None
        lines = _wrapped(words, paragraph, shape, reshaped, self.listed)
        step = order.leading * paragraph.size if order.leading else paragraph.step
        if order.leading:
            _apart(lines, paragraph, step)
        if order.formats:
            _spread(lines, paragraph, step)
        if any(
            x + piece.end - piece.dx > right + 1.0 and len(line.items) > 1
            for line in lines
            for piece, x in line.items[-1:]
            if (x + piece.end - piece.dx) > self.read.page.cropbox.width - 4 - order.dx
        ):
            raise CommandError(f"{NO_ROOM}: a word is wider than the page")
        return lines

    # -- bullets and numbers

    def _mark_width(self, text: str) -> float:
        model = self.paragraph.lines[0].letters[0]
        return max((piece.end for piece in self.fonts.new(text, model)), default=0.0)

    def _marks(self) -> list[tuple[str, float]]:
        """What starts each point of the list, and at what height: only what
        has to be written."""
        if not self.listed:
            return []
        first = self.order.mark if self.order.mark is not None else self.had_mark
        heights = [line.y for line in self.lines if line.starts]
        marks = [(next_marker(first, at), y) for at, y in enumerate(heights)]
        return marks if self.remarked else marks[1:]

    def _count_again(self) -> list[tuple[_Line, str]]:
        """The numbers of the rest of the list, if they are others now: the
        lines and what each one starts with afterwards."""
        order, mine = self.order, self.paragraph
        if self.moved or not (self.had_mark or order.mark):
            return []
        now = "" if self.deleted else self.had_mark if order.mark is None else order.mark
        points = sum(line.starts for line in self.lines) if now else 0
        left = mine.lines[0].marker[0].x if self.had_mark else self.mark_left
        after: list[_Line] = []
        said = self.had_mark
        kind = None
        for paragraph in sorted(self.read.paragraphs, key=lambda one: one.lines[0].y):
            line = paragraph.lines[0]
            if line.y <= mine.lines[-1].y + 0.5 or paragraph is mine:
                continue
            start = line.marker[0].x if line.marker else line.left
            if start > left + 3 or paragraph.right < left:
                continue  # what is inside a point, or in another column
            if abs(start - left) > 3 or not line.marker:
                break
            text = "".join(letter.text for letter in line.marker)
            if said:
                follows = _goes_after(said, text)
            else:  # it was no part of the list: the next one says what it says
                follows = next((way for way, _n in counted(text) if text == now), None)
            if follows is None or (kind is not None and follows != kind):
                break
            kind, said = follows, text
            after.append(line)
        if kind is None:
            return []
        number = dict(counted(now)).get(kind)
        if number is None:  # it is not in the list any more: the rest starts there
            number, points = dict(counted(self.had_mark))[kind], 0
        found = []
        for at, line in enumerate(after):
            text = number_text(kind, number + points + at)
            if text != "".join(letter.text for letter in line.marker):
                found.append((line, text))
        return found

    # -- the room

    def _make_room(self) -> None:
        """What moves under it, and how much. NO_ROOM if it does not fit."""
        paragraph, order, page = self.paragraph, self.order, self.read.page
        size = paragraph.size
        height = page.cropbox.height
        old_bottom = paragraph.bottom
        new_bottom = paragraph.top
        if not self.deleted:
            last = self.lines[-1]
            deep = last.tallest(size) if order.formats else size
            new_bottom = last.y + 0.25 * deep
        floor, framed = self._floor()
        if self.moved:
            x0 = paragraph.left + order.dx
            if (
                x0 < -0.5
                or paragraph.top + order.dy < -0.5
                or new_bottom + order.dy > height + 0.5
                or x0 > page.cropbox.width - 5
            ):
                raise CommandError(f"{NO_ROOM}: it would leave the page")
            return  # it goes where it is put, over whatever is there
        grown = new_bottom - old_bottom
        if abs(grown) < 0.05:
            return
        self.things = self._drawn_things()
        under = self._under(old_bottom, floor)
        bands = _bands(under)
        if grown > 0:
            self._push(bands, grown, new_bottom, floor, framed)
        elif order.flow and bands:
            self._pull(bands, -grown, old_bottom)

    def _floor(self) -> tuple[float, bool]:
        """How far down it can grow: the bottom of its cell or frame, or of
        the page."""
        paragraph, read = self.paragraph, self.read
        page = read.page
        size = paragraph.size
        floor = page.cropbox.height - PAGE_EDGE
        framed = False
        for frame in read.frames:
            if (
                frame.x0 <= paragraph.left + 1
                and frame.x1 >= paragraph.right - 1
                and frame.y0 <= paragraph.top + 0.3 * size
                and frame.y1 >= paragraph.bottom - 0.3 * size
                and frame.y1 < floor
                and frame.y1 - frame.y0 < 0.9 * page.cropbox.height
            ):
                floor, framed = frame.y1, True
        walls = [
            rule
            for rule in read.upright
            if rule.y0 <= paragraph.top + 0.5 * size and rule.y1 >= paragraph.bottom - 0.5 * size
        ]
        left = [rule for rule in walls if rule.x1 <= paragraph.left + 1]
        right = [rule for rule in walls if rule.x0 >= paragraph.right - 1]
        if left and right:
            wall_left = max(rule.x1 for rule in left)
            wall_right = min(rule.x0 for rule in right)
            for rule in read.across:
                if (
                    rule.y0 >= paragraph.bottom - 0.3 * size
                    and rule.x0 <= wall_left + 2.5
                    and rule.x1 >= wall_right - 2.5
                    and rule.y0 < floor
                ):
                    floor, framed = rule.y0, True
        return floor, framed

    def _drawn_things(self) -> list[tuple[str, Box, object]]:
        """Everything the page draws, in the measures of the letters: the
        lines of text, the drawings and the pictures, and what lies on it."""
        page = self.read.page
        self.data = page.read_contents()
        try:
            self.drawn = page_flow.drawn(self.data, page_flow.object_boxes(self.doc, page))
        except pdf_content.ContentError as error:
            raise CommandError(f"{CROWDED}: {error}") from error
        things = []
        for thing in self.drawn:
            if thing.kind in (page_flow.PATH, page_flow.OBJECT) and thing.box is not None:
                things.append(("drawing", self._seen(thing.box), thing))
        mine = {id(line) for line in self.paragraph.lines}
        for line in self.read.lines:
            if id(line) not in mine:
                left = line.marker[0].x if line.marker else line.left
                box = (left, line.y - 0.8 * line.size, line.right, line.y + 0.25 * line.size)
                things.append(("line", box, line))
        for glyph in self.read.glyphs:  # text that is not level, or recognised
            span = self.read.spans[glyph.span]
            if glyph.letter.strip() and (not span.level or span.kind == INVISIBLE):
                things.append(("other", tuple(glyph.box), glyph))
        for annot in page.annots() or ():
            things.append(("annot", tuple(annot.rect), annot.xref))
        for widget in page.widgets() or ():
            things.append(("annot", tuple(widget.rect), widget.xref))
        for link in page.get_links():
            if link.get("xref"):
                things.append(("annot", tuple(link["from"]), link["xref"]))
        return things

    def _seen(self, box: Box) -> Box:
        """From PDF space to the measures of the letters (y down)."""
        page = self.read.page
        left = page.cropbox_position.x
        top = page.mediabox.y1 - page.cropbox.y0
        return (box[0] - left, top - box[3], box[2] - left, top - box[1])

    def _under(self, bottom: float, floor: float) -> list:
        """What lies under the paragraph, in its column, down to ``floor``."""
        paragraph = self.paragraph
        size = paragraph.size
        # An underline of its last line is its own.
        below = [
            thing
            for thing in self.things
            if thing[1][1] >= bottom - 0.12 * size and thing[1][1] < floor - 0.5
        ]
        below = [
            thing
            for thing in below
            if not (
                thing[0] == "drawing"
                and thing[1][3] - thing[1][1] <= 3
                and thing[1][1] <= bottom + 0.05 * size
                and thing[1][0] >= paragraph.left - 1
                and thing[1][2] <= paragraph.right + 1
            )
        ]
        chosen = self._column(below, paragraph.left, max(paragraph.right, paragraph.column))
        x0, x1 = self.reach
        # Widened to the other column, what stands beside the paragraph would
        # be left over a hole: then everything has to stay.
        self.beside = any(
            thing[0] in ("line", "drawing", "other")
            and thing[1][3] > paragraph.top + 0.3 * size
            and thing[1][1] < bottom - 0.12 * size
            and thing[1][3] - thing[1][1] < 0.5 * self.read.page.cropbox.height
            and min(x1, thing[1][2]) - max(x0, thing[1][0]) > 0
            and (thing[1][0] > paragraph.right or thing[1][2] < paragraph.left)
            for thing in self.things
        )
        return chosen

    def _push(self, bands: list, grown: float, new_bottom: float, floor, framed) -> None:
        paragraph = self.paragraph
        size = paragraph.size
        limit = floor - (0.5 if framed else 0.0)
        failed = None
        # If it does not fit with the gaps as they are, a little tighter.
        for tight in (1.0, 0.8, 0.6):
            try:
                self.moves = self._pushed(bands, grown, paragraph.bottom, limit, tight)
            except CommandError as error:
                failed = error
                continue
            if new_bottom <= floor + (0.15 * size if framed else 0.0):
                return
            failed = CommandError(f"{NO_ROOM}: it does not fit")
            break
        if framed and self.order.flow:
            self._widen(bands, grown, new_bottom, floor)
            return
        raise failed

    def _pushed(self, bands: list, grown: float, previous: float, limit, tight=1.0) -> list:
        """How far down each band goes when what is above it grows."""
        size = self.paragraph.size
        height = self.read.page.cropbox.height
        usual = BIG_GAP * size
        shift = grown
        moves = []
        for top, bottom, things in bands:
            gap = top - previous
            keep = gap
            if gap > 0:
                keep = min(gap, usual) * tight if self.order.flow else 0.0
            shift = max(0.0, shift - (gap - keep))
            if shift < 0.05:
                break
            if not self.order.flow:
                raise CommandError(f"{NO_ROOM}: there is something under it")
            if top > FOOT * height and gap > 0.5 * size:
                raise CommandError(f"{NO_ROOM}: the foot of the page is under it")
            if bottom + shift > limit:
                raise CommandError(f"{NO_ROOM}: it would go past the end")
            moves.append((things, shift))
            previous = bottom
        return moves

    def _widen(self, bands: list, grown: float, new_bottom: float, floor: float) -> None:
        """Make its cell or frame taller: the row of the table grows, its
        rules and boxes with it, and what is under it goes down."""
        paragraph, read = self.paragraph, self.read
        page = read.page
        inside = self._pushed(bands, grown, paragraph.bottom, 1e9)
        lowest = max(
            [new_bottom] + [thing[1][3] + down for things, down in inside for thing in things]
        )
        was = max([paragraph.bottom] + [thing[1][3] for band in bands for thing in band[2]])
        more = lowest + max(min(floor - was, 0.6 * paragraph.size), 0.0) - floor
        if more < 0.05:
            self.moves = inside
            return
        # How wide the table (or the frame) is: the rules that go on from one
        # another at that height.
        x0, x1 = paragraph.left, paragraph.right
        changed = True
        while changed:
            changed = False
            for rule in read.across:
                if abs(rule.y0 - floor) > 2.5 or rule.x0 > x1 + 3 or rule.x1 < x0 - 3:
                    continue
                if rule.x0 < x0 - 0.01 or rule.x1 > x1 + 0.01:
                    x0, x1 = min(x0, rule.x0), max(x1, rule.x1)
                    changed = True
        under, taller = [], []
        for thing in self.things:
            kind, box, what = thing
            if box[1] >= floor - 1.5:
                under.append(thing)
                continue
            if box[2] < x0 - 3 or box[0] > x1 + 3 or box[3] < floor - 2.5:
                continue
            if box[3] - box[1] > 0.9 * page.cropbox.height and box[3] > floor + more:
                continue  # the paper itself, or a frame round the whole page
            if box[3] - box[1] <= 3 and kind == "drawing":
                under.append(thing)
                continue
            if kind != "drawing" and box[3] <= floor + 1.5:
                continue  # it is in the same row: it stays where it is
            if kind == "annot":
                continue
            if kind != "drawing" or page_flow.longer(what, more) is None:
                raise CommandError(f"{NO_ROOM}: its cell cannot be made taller")
            taller.append((what, more))
        below = self._column(under, x0, x1)
        moves = self._pushed(_bands(below), more, floor - 1.5, page.cropbox.height - PAGE_EDGE)
        done = {id(thing[2]) for things, _down in moves for thing in things}
        if any(id(thing[2]) not in done for thing in under if abs(thing[1][1] - floor) < 2.5):
            # The rule under the cell always goes with it.
            first = [
                thing
                for thing in below
                if abs(thing[1][1] - floor) < 2.5 and id(thing[2]) not in done
            ]
            if first:
                moves.append((first, more))
        self.moves = inside + moves
        self.stretched = taller

    def _column(self, things: list, x0: float, x1: float) -> list:
        """The ones in that column, and in those they reach."""
        chosen: list = []
        rest = sorted(things, key=lambda thing: thing[1][1])
        changed = True
        while changed:
            changed = False
            for thing in list(rest):
                box = thing[1]
                if box[0] < x1 + 0.01 and box[2] > x0 - 0.01:
                    chosen.append(thing)
                    rest.remove(thing)
                    x0, x1 = min(x0, box[0]), max(x1, box[2])
                    changed = True
        self.reach = (x0, x1)
        return chosen

    def _pull(self, bands: list, shrunk: float, bottom: float) -> None:
        """What is right under it comes up, until the first wide gap."""
        size = self.paragraph.size
        height = self.read.page.cropbox.height
        if self.beside:
            return
        previous = bottom
        moves = []
        for at, (top, low, things) in enumerate(bands):
            if top - previous > 2.5 * size or top > FOOT * height:
                break
            if at == 0 and self.deleted:
                # The wider of the two gaps it had, above and under it, stays.
                above = self._gap_above()
                shrunk = top - self.paragraph.top + min(above, 0.0)
                shrunk -= max(0.0, min(top - bottom, 2.5 * size) - max(above, 0.0))
            moves.append((things, -shrunk))
            previous = low
        self.moves = moves

    def _gap_above(self) -> float:
        paragraph = self.paragraph
        bottoms = [
            box[3]
            for kind, box, _what in self.things
            if kind in ("line", "drawing")
            and box[3] <= paragraph.top + 0.3 * paragraph.size
            and min(box[2], paragraph.right) - max(box[0], paragraph.left) > 0
        ]
        return paragraph.top - max(bottoms) if bottoms else 0.0

    # -- making it

    moves: list = []

    def carry_out(self) -> None:
        page = self.read.page
        removed = [
            letter
            for number, line in enumerate(self.paragraph.lines)
            for letter in self._leaving(number, line)
        ]
        removed += [letter for line, _text in self.counted for letter in line.marker]
        glyphs = [glyph for letter in removed for glyph in letter.all()]
        gone = {id(glyph) for glyph in glyphs}
        # The spaces between them go too.
        spaces = self._spaces(removed)
        gone |= {id(glyph) for glyph in spaces}
        kept = [g for g in self.read.glyphs if id(g) not in gone and g.letter]
        marks = self._own_marks(page)
        self.drawn_lines = lines_drawn = self._underlines()
        links_before = text_edit._link_xrefs(page)
        under = self._drawn_under(page, glyphs)
        if glyphs:
            self._take_out(page, glyphs, kept)
            text_edit._keep_links(self.doc, page, links_before)
        page = self.doc[self.number]
        self._write(page, kept, removed, lines_drawn, under)
        page = self.doc[self.number]
        self._follow(page, marks)
        self._check(self.doc[self.number], kept)

    def _drawn_under(self, page, glyphs: list):
        """The drawing under these letters: a coloured background must stay
        under the new ones too."""
        if not glyphs:
            return None
        first = glyphs[0]
        try:
            things = page_flow.drawn(page.read_contents(), page_flow.object_boxes(self.doc, page))
        except pdf_content.ContentError:
            return None
        return page_flow.background(things, text_edit._pdf_point(page, first.x, first.y))

    def _leaving(self, number: int, line: _Line) -> list[_Letter]:
        gone = self.deleted or self.moved or self.remarked
        if number in self.still:
            return line.marker if gone else []
        marker = line.marker if gone else []
        return [*marker, *line.letters]

    def _spaces(self, removed: list[_Letter]) -> list:
        """The spaces written between the letters that go."""
        rows: dict[int, list[_Letter]] = {}
        for letter in removed:
            rows.setdefault(round(letter.y), []).append(letter)
        spans = {
            y: (min(one.x for one in row), max(one.end for one in row), row[0].height)
            for y, row in rows.items()
        }
        found = []
        for glyph in self.read.glyphs:
            if not glyph.letter or not glyph.space or glyph.rider:
                continue
            if self.read.spans[glyph.span].kind == INVISIBLE:
                continue
            for y in (round(glyph.y), round(glyph.y) - 1, round(glyph.y) + 1):
                place = spans.get(y)
                if place and place[0] - 0.5 <= glyph.x <= place[1] + 0.35 * place[2]:
                    found.append(glyph)
                    break
        return found

    def _take_out(self, page, glyphs: list, kept: list) -> None:
        import pymupdf

        spans = self.read.spans
        rows: dict[int, list] = {}
        for glyph in kept:
            if not glyph.space:
                for band in range(int(glyph.box[1] // 20), int(glyph.box[3] // 20) + 1):
                    rows.setdefault(band, []).append(glyph)
        letters: dict[int, list] = {}
        for glyph in glyphs:
            letters.setdefault(int(glyph.y // 20), []).append(glyph)
        points = []
        for group in letters.values():
            bands = range(
                int(min(glyph.box[1] for glyph in group) // 20),
                int(max(glyph.box[3] for glyph in group) // 20) + 1,
            )
            near = {id(other): other for band in bands for other in rows.get(band, ())}
            points += text_edit._take_out_points(group, list(near.values()), spans)
        for x, y in points:
            page.add_redact_annot(pymupdf.Rect(x - 0.1, y - 0.1, x + 0.1, y + 0.1), fill=False)
        with real_heights(page, *text_edit.LETTERS):
            page.apply_redactions(
                images=pymupdf.PDF_REDACT_IMAGE_NONE,
                graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                text=pymupdf.PDF_REDACT_TEXT_REMOVE,
            )

    def _underlines(self) -> list[dict]:
        return _lines_drawn(self.read, self.paragraph, self.still)

    def _write(self, page, kept: list, removed: list, underlines: list[dict], under) -> None:
        """Move what has to move and put the new letters in their place."""
        data = page.read_contents()
        busy = self.moves or underlines or self.stretched
        flow = page_flow.drawn(data, page_flow.object_boxes(self.doc, page)) if busy else []
        moves, lifted = self._matched(flow)
        gone = []
        for line in underlines:
            for thing in flow:
                if thing.kind == page_flow.PATH and _same_box(
                    self._seen(thing.box), line["box"], 1.2 + line["thick"]
                ):
                    gone.append(thing)
                    line["found"] = True
                    break
        taken = {id(thing) for thing in gone}
        moves = [move for move in moves if id(move[0]) not in taken]
        taller = []
        for what, more in self.stretched:
            for thing in flow:
                if thing.kind == what.kind and _same_box(thing.box, what.box, 0.2):
                    taller.append((thing, page_flow.longer(thing, more)))
                    break
        # The same drawing (a box and its colour) may be there twice.
        taller = list({id(one[0]): one for one in taller}.values())
        if moves or gone or taller:
            data = page_flow.rewritten(data, moves, gone, taller)
        self.lifted = lifted
        self.rows = rows = self._rows_to_write()
        if rows:
            entries = [entry for _y, row in rows for entry in row]
            order = {id(glyph): at for at, glyph in enumerate(self.read.glyphs)}
            first = min(
                (order[id(g)] for letter in removed for g in letter.all()),
                default=0,
            )
            stays = {id(glyph) for glyph in kept}
            before = next(
                (
                    glyph
                    for glyph in reversed(self.read.glyphs[:first])
                    if id(glyph) in stays and glyph.letter.strip() and not glyph.rider
                ),
                None,
            )
            plan = text_edit._Plan(
                self.number, [], entries, kept, [], self.fonts.borrowed, self.look
            )
            names = text_edit._font_names(self.doc, page, plan)
            content = b"".join(
                _row_content(page, y, row, names) for y, row in rows
            ) + self._underline_content(page, underlines)
            whole = self._joined(page, data, content, before, under)
            self._put(page, whole)
            if self._all_seen(self.doc[self.number]):
                return
            # Written there it is cut by a clipping path: at the end, over all.
            data = b"q\n" + data + b"\nQ\n" + content
        self._put(page, data)

    def _all_seen(self, page) -> bool:
        """Whether the letters just written are really seen on the page."""
        seen = {
            (round(char["origin"][0]), round(char["origin"][1]))
            for block in page.get_text("rawdict")["blocks"]
            for line in block.get("lines", ())
            for span in line["spans"]
            for char in span["chars"]
        }
        return all(
            any((round(x) + dx, round(y) + dy) in seen for dx in (0, -1, 1) for dy in (0, -1, 1))
            for y, row in self.rows
            for glyph, x, _style in row
            if glyph.letter.strip() and not glyph.rider
        )

    def _put(self, page, data: bytes) -> None:
        xref = self.doc.get_new_xref()
        self.doc.update_object(xref, "<<>>")
        self.doc.update_stream(xref, data, compress=True)
        self.doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")

    def _joined(self, page, data: bytes, content: bytes, before, under) -> bytes:
        after = None
        if before is not None:
            down = self.lifted.get(id(before), 0.0)
            after = text_edit._pdf_point(page, before.x, before.y + down)
        try:
            things = page_flow.drawn(data, page_flow.object_boxes(self.doc, page))
            # The underlines taken out were drawings too.
            beyond = page_flow.end_of(things, under)
            if self.moved:  # over whatever there is where it goes now
                corners = [
                    text_edit._pdf_point(page, x, y - 1)
                    for y, row in self.rows
                    for _glyph, x, _style in row
                ]
                beyond = max(beyond, page_flow.covering(things, corners))
            place = pdf_content.insertion_point(data, after, beyond)
            return pdf_content.splice(data, place, content)
        except pdf_content.ContentError:
            return b"q\n" + data + b"\nQ\n" + content

    def _runs(self, flow: list) -> list[_Run]:
        """The text of the content by stretches written one after another
        without setting a new place, with how far each may reach: up to the
        next one that starts on its line."""
        runs: list[_Run] = []
        for thing in flow:
            if thing.kind != page_flow.TEXT:
                continue
            if thing.follows and runs:
                runs[-1].things.append(thing)
                continue
            x, y = thing.box[0], thing.box[1]
            seen = self._seen((x, y, x, thing.box[3]))
            runs.append(_Run([thing], seen[0], seen[3] - 0.25 * (seen[3] - seen[1])))
        order = sorted(runs, key=lambda run: run.y)
        heights = [run.y for run in order]
        for run in runs:
            low, high = bisect_left(heights, run.y - 1), bisect_left(heights, run.y + 1)
            run.right = min(
                (other.left for other in order[low:high] if other.left > run.left + 0.5),
                default=1e9,
            )
        # And no further than its own letters go: the last ones of a column
        # do not reach the next one, where the lines are at other heights.
        starts: dict[tuple[int, int], list[int]] = {}
        glyphs = self.read.glyphs
        for at, glyph in enumerate(glyphs):
            if not glyph.rider:
                starts.setdefault((round(glyph.x), round(glyph.y)), []).append(at)
        firsts, past = [], -1
        for run in runs:
            near = [
                at
                for dx in (0, -1, 1)
                for dy in (0, -1, 1)
                for at in starts.get((round(run.left) + dx, round(run.y) + dy), ())
                if at > past
                and abs(glyphs[at].x - run.left) <= 0.3
                and abs(glyphs[at].y - run.y) <= 0.3
            ]
            if near:
                past = min(near)
                firsts.append((past, run))
        for (first, run), (after, _next) in zip(
            firsts, [*firsts, (len(glyphs), None)][1:], strict=True
        ):
            own = glyphs[first:after]
            if len(own) <= 2000:
                end = max(g.box[2] for g in own if abs(g.y - run.y) <= 1.0)
                run.right = min(run.right, end)
        return runs

    def _matched(self, flow: list) -> tuple[list, dict[int, float]]:
        """The orders of the content that draw what moves (up is positive),
        and how far down each letter goes."""
        moves: list = []
        lifted: dict[int, float] = {}
        if not self.moves:
            return moves, lifted
        texts = self._runs(flow)
        others = [thing for thing in flow if thing.kind != page_flow.TEXT and thing.box is not None]
        used: set[int] = set()
        for things, down in self.moves:
            for kind, box, what in things:
                if kind == "line":
                    size = what.size
                    left = box[0] - 0.6
                    for letter in (*what.marker, *what.letters):
                        for glyph in letter.all():
                            lifted[id(glyph)] = down
                    for run in texts:
                        if (
                            abs(run.y - what.y) <= 0.45 * size
                            and run.left <= box[2] + 0.4 * size
                            and (run.left >= left - 0.4 * size or run.right > left + 0.4 * size)
                        ):
                            moves += [(thing, -down) for thing in run.things]
                            run.things = []
                elif kind == "drawing":
                    for thing in others:
                        if (
                            id(thing) not in used
                            and thing.kind == what.kind
                            and _same_box(self._seen(thing.box), box, 0.2)
                        ):
                            used.add(id(thing))
                            moves.append((thing, -down))
                            break
                elif kind == "other":
                    raise CommandError(f"{NO_ROOM}: there is slanted text under it")
            zone = _whole([box for _kind, box, _what in things])
            for thing in others:  # what cuts out what moves, moves with it
                if thing.kind == page_flow.CLIP and id(thing) not in used:
                    seen = self._seen(thing.box)
                    if (
                        seen[1] >= zone[1] - 6
                        and seen[3] <= zone[3] + 6
                        and seen[2] > zone[0]
                        and seen[0] < zone[2]
                    ):
                        used.add(id(thing))
                        moves.append((thing, -down))
        return moves, lifted

    def _rows_to_write(self) -> list[tuple[float, list]]:
        """For each baseline, the letters: (glyph, x, style)."""
        order = self.order
        rows: dict[float, list] = {}
        self.placed: dict[int, tuple[float, float, float]] = {}
        # Letters that lose the line under them (True) or through them (False),
        # and the ones that get one: (under, y, from, to, style).
        self.bare: set[tuple[bool, int]] = set()
        self.ruled: list[tuple] = []
        had = {(line["under"], key) for line in self.drawn_lines for key in line["letters"]}

        def put(piece: _Piece, x: float, y: float) -> None:
            x, y = x + order.dx, y + order.dy
            rows.setdefault(round(y - piece.up, 3), []).append((piece.glyph, x, piece.style))
            end = x + piece.end - piece.dx
            if piece.source is not None:
                self.placed[id(piece.source)] = (x, y, end)
            for under, wanted in ((True, piece.underline), (False, piece.strike)):
                if wanted is False and piece.source is not None:
                    self.bare.add((under, id(piece.source)))
                elif wanted and piece.text and (under, id(piece.source)) not in had:
                    self.ruled.append((under, y, x, end, piece.style))

        for number, line in enumerate(self.lines):
            if line.same is None:
                for piece, x in line.items:
                    put(piece, x, line.y)
            elif number not in self.still or line.same != number:
                source = self.paragraph.lines[line.same]
                for letter in source.letters:
                    for piece in self.fonts.again(letter, 0.0, source.y):
                        put(piece, piece.dx, line.y)
        for text, y in self._marks():
            for piece in self._mark_pieces(text):
                put(piece, self.mark_left + piece.dx, y)
        order = replace(order, dx=0.0, dy=0.0)  # (what follows does not go with it)
        for line, text in self.counted:
            down = self.lifted.get(id(line.marker[0].glyph), 0.0)
            pieces = self.fonts.new(text, line.marker[0])
            wide = max(piece.end for piece in pieces)
            had = line.marker[-1].end - line.marker[0].x
            x = line.marker[0].x - max(0.0, wide - had)
            for piece in pieces:
                put(piece, x + piece.dx, line.y + down)
        order = self.order
        if self.moved and not self.remarked:
            for line in self.paragraph.lines:
                for letter in line.marker:
                    for piece in self.fonts.again(letter, 0.0, line.y):
                        put(piece, piece.dx, line.y)
        return sorted(rows.items())

    def _mark_pieces(self, text: str) -> list[_Piece]:
        """A bullet or a number written as the ones it goes with."""
        line = self.paragraph.lines[0]
        if line.marker and text == self.had_mark:
            start = line.marker[0].x
            return [p for one in line.marker for p in self.fonts.again(one, start, line.y)]
        model = line.marker[0] if line.marker and counted(self.had_mark) else line.letters[0]
        return self.fonts.new(text, model)

    def _underline_content(self, page, underlines: list[dict]) -> bytes:
        out = []
        for line in underlines:
            if not line.get("found"):
                continue
            places = sorted(
                (self.placed[key][1], self.placed[key][0], self.placed[key][2])
                for key in line["letters"]
                if key in self.placed and (line["under"], key) not in self.bare
            )
            runs: list[list[float]] = []
            for y, x0, x1 in places:
                if runs and abs(runs[-1][0] - y) < 0.01 and x0 - runs[-1][2] < self.paragraph.size:
                    runs[-1][2] = max(runs[-1][2], x1)
                else:
                    runs.append([y, x0, x1])
            for y, x0, x1 in runs:
                px, py = text_edit._pdf_point(page, x0, y + line["away"] + line["thick"] / 2)
                numbers = (px, py, x1 - x0, line["thick"])
                color = " ".join(pdf_content.number(value) for value in line["color"])
                paint = {1: "g", 3: "rg", 4: "k"}.get(len(line["color"]), "g")
                box = " ".join(pdf_content.number(value) for value in numbers)
                out.append(f"q {color} {paint} {box} re f Q\n")
        rows: list[list] = []
        for under, y, x0, x1, style in sorted(self.ruled, key=lambda one: one[:4]):
            last = rows[-1] if rows else None
            goes_on = last and last[0] == under and abs(last[1] - y) < 0.01
            if goes_on and x0 - last[3] < style[5] and last[4] == style[3]:
                last[3] = max(last[3], x1)
                last[6] = max(last[6], style[5])
            else:
                rows.append([under, y, x0, x1, style[3], style[2], style[5]])
        for under, y, x0, x1, tone, space, size in rows:
            thick = max(0.4, 0.05 * size)
            middle = y + (0.12 if under else -0.28) * size
            px, py = text_edit._pdf_point(page, x0, middle + thick / 2)
            box = " ".join(pdf_content.number(value) for value in (px, py, x1 - x0, thick))
            out.append(f"q {text_edit._color(space, tone, False)} {box} re f Q\n")
        return "".join(out).encode()

    # -- what lies over it (links, marks, fields)

    def _own_marks(self, page) -> list[tuple[int, str, Box]]:
        """The links and marks over its words: (xref, kind, box)."""
        paragraph = self.paragraph
        found = []
        reach = 0.4 * paragraph.size
        top, bottom = paragraph.top - reach, paragraph.bottom + reach
        for annot in page.annots() or ():
            rect = annot.rect
            if (
                annot.type[0] in (8, 9, 10, 11)
                and rect.x0 < paragraph.right
                and rect.x1 > paragraph.left
                and rect.y0 < paragraph.bottom
                and rect.y1 > paragraph.top
            ):
                found.append((annot.xref, "mark", tuple(annot.rect)))
        boxes = [
            ("link", link["xref"], link["from"]) for link in page.get_links() if link.get("xref")
        ]
        for kind, xref, rect in boxes:
            if (
                rect.y0 >= top
                and rect.y1 <= bottom
                and rect.x0 >= paragraph.left - 4
                and rect.x1 <= paragraph.right + 4
            ):
                found.append((xref, kind, tuple(rect)))
        return found

    def _follow(self, page, marks: list[tuple[int, str, Box]]) -> None:
        """What lay over the words that changed place goes with them."""
        order = self.order
        for things, down in self.moves:
            for kind, _box, what in things:
                if kind == "annot":
                    _move_annotation(self.doc, what, 0.0, -down)
        for xref, kind, box in marks:
            if kind == "mark":
                self._mark_to_words(xref)
            elif self.deleted:
                self._drop(page, xref)
            elif self.untouched:
                _move_annotation(self.doc, xref, order.dx, -order.dy)
            elif kind == "link":
                self._link_to_words(page, xref, box)

    def _drop(self, page, xref: int) -> None:
        left = [x for x, _kind, _id in page.annot_xrefs() if x != xref]
        self.doc.xref_set_key(page.xref, "Annots", "[" + " ".join(f"{x} 0 R" for x in left) + "]")

    def _mark_to_words(self, xref: int) -> None:
        """A highlight (or a line under or through the words) goes where the
        words it lay on are now, line by line."""
        page = self.doc[self.number]
        annot = next((one for one in page.annots() or () if one.xref == xref), None)
        corners = annot.vertices if annot is not None else None
        if not corners or len(corners) % 4:
            return
        quads: list[Box] = []
        touched = False
        for at in range(0, len(corners), 4):
            four = corners[at : at + 4]
            box = (
                min(x for x, _ in four),
                min(y for _, y in four),
                max(x for x, _ in four),
                max(y for _, y in four),
            )
            lies = False
            rows: dict[float, list] = {}
            for number, line in enumerate(self.paragraph.lines):
                if not box[1] <= line.y - 0.3 * line.size <= box[3]:
                    continue
                for letter in line.letters:
                    if not box[0] <= (letter.x + letter.end) / 2 <= box[2]:
                        continue
                    lies = True
                    place = (letter.x, letter.y, letter.end)
                    if number not in self.still:
                        place = self.placed.get(id(letter))
                        touched = True
                    if place is not None:
                        shift = place[1] - letter.y
                        rows.setdefault(round(shift + line.y, 1), []).append(place)
                over, under = box[1] - line.y, box[3] - line.y
            if not lies:
                quads.append(box)
                continue
            for y, row in rows.items():
                x0, x1 = min(one[0] for one in row), max(one[2] for one in row)
                quads.append((x0, y + over, x1, y + under))
        if not touched:
            return
        if not quads:
            self._drop(page, xref)
            return
        points = [
            pdf_content.number(value)
            for x0, y0, x1, y1 in quads
            for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))
            for value in text_edit._pdf_point(page, x, y)
        ]
        self.doc.xref_set_key(xref, "QuadPoints", "[" + " ".join(points) + "]")
        annot.update()
        self.redrawn.add(xref)

    def _link_to_words(self, page, xref: int, box: Box) -> None:
        """A link goes where the words it lay on are now."""
        places = []
        touched = False
        for number, line in enumerate(self.paragraph.lines):
            for letter in line.letters:
                x, y = (letter.x + letter.end) / 2, letter.y - 0.3 * letter.height
                if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                    if number in self.still:
                        return
                    touched = True
                    if id(letter) in self.placed:
                        places.append(self.placed[id(letter)])
        if not touched:
            return
        if not places:
            self._drop(page, xref)
            return
        rows: dict[float, list] = {}
        for x0, y, x1 in places:
            rows.setdefault(round(y, 1), []).append((x0, x1))
        y, row = max(rows.items(), key=lambda one: sum(x1 - x0 for x0, x1 in one[1]))
        size = self.paragraph.size
        x0, y0 = text_edit._pdf_point(page, min(x for x, _ in row), y + 0.25 * size)
        x1, y1 = text_edit._pdf_point(page, max(x for _, x in row), y - 0.8 * size)
        self.doc.xref_set_key(
            xref, "Rect", "[" + " ".join(pdf_content.number(v) for v in (x0, y0, x1, y1)) + "]"
        )
        if self.doc.xref_get_key(xref, "QuadPoints")[0] != "null":
            self.doc.xref_set_key(xref, "QuadPoints", "null")

    # -- the proof

    def _check(self, page, kept: list) -> None:
        """Every letter that was to stay is there, and the ones that move
        have moved exactly as much as they had to."""
        _spans, after = text_edit._read_trace(page)
        unknown = [sum(g.letter == "\ufffd" for g in some) for some in (self.read.glyphs, after)]
        if unknown[1] > unknown[0] + self.order.text.count("\ufffd"):
            # (A font that lacks it leaves a hole where the letter was.)
            raise CommandError(f"{text_edit.NO_LETTER}: a letter was not written")
        places: dict[tuple, list] = {}
        for glyph in after:
            if glyph.letter.strip():
                key = (glyph.letter, round(glyph.x), round(glyph.y))
                places.setdefault(key, []).append(glyph)
        for glyph in kept:
            if not glyph.letter.strip():
                continue
            y = glyph.y + self.lifted.get(id(glyph), 0.0)
            found = None
            for dx in (0, -1, 1):
                for dy in (0, -1, 1):
                    for other in places.get((glyph.letter, round(glyph.x) + dx, round(y) + dy), ()):
                        if abs(other.x - glyph.x) <= 0.3 and abs(other.y - y) <= 0.3:
                            found = other
                            break
                    if found is not None:
                        break
                if found is not None:
                    break
            if found is None:
                raise CommandError(f"{CROWDED}: other letters would change")


def _same_box(one: Box, other: Box, reach: float) -> bool:
    return all(abs(a - b) <= reach for a, b in zip(one, other, strict=True))


def _whole(boxes: list[Box]) -> Box:
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def _bands(things: list) -> list[tuple[float, float, list]]:
    """Things side by side go together: (top, bottom, things), downwards."""
    bands: list[list] = []
    for thing in sorted(things, key=lambda one: one[1][1]):
        top, bottom = thing[1][1], thing[1][3]
        if bands and top < bands[-1][1] - 0.2:
            bands[-1][1] = max(bands[-1][1], bottom)
            bands[-1][2].append(thing)
        else:
            bands.append([top, bottom, [thing]])
    return [tuple(band) for band in bands]


def _row_content(page, y: float, row: list, names: dict) -> bytes:
    """The orders that write the letters of one line."""
    entries = []
    for glyph, x, style in row:
        copy = replace(glyph)
        copy.y = y
        entries.append((copy, x, style))
    plan = text_edit._Plan(page.number, [], entries, [], [])
    return text_edit._content(page, plan, names)


def _move_annotation(doc, xref: int, right: float, up: float) -> None:
    """Move an annotation (a link, a mark, a note, a field) by so many points."""
    for key in ("Rect", *page_level.POINTS):
        value = page_level.points_of(doc, xref, key)
        if value is not None:
            moved = page_level.changed_points(value, lambda x, y: (x + right, y + up))
            doc.xref_set_key(xref, key, moved)


register_reader("edit_paragraph", EditParagraph.from_dict)
