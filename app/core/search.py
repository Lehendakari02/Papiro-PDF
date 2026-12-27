"""Finds text in PDF pages the way a person expects.

- Accents and capitals do not matter: "articulo" finds "Artículo". But "ñ" is
  its own letter: "año" never finds "ano".
- A word split with a hyphen at the end of a line ("Artícu-" / "lo") is found
  as one word, and a phrase that continues on the next line is found too.
- Options: whole words only, and exact match (accents and capitals count).

How it works: the text of a page is turned into one long simplified string
(the "stream"), remembering which letter of the page each character came from.
Searching is then a plain search in that string, and every result can be
traced back to its place on the page.
"""

import re
import unicodedata
from array import array
from dataclasses import dataclass, field
from functools import lru_cache

from app.core.text import normalize_for_search

# Hyphens that can split a word at the end of a line. The soft hyphen is an
# invisible "may be split here" mark and is always ignored.
_LINE_END_HYPHENS = "-‐"
_SOFT_HYPHEN = "­"
CONTEXT_CHARS = 45
# A phrase that goes on to the next page is looked for in the last lines of one
# page followed by the first lines of the next.
BOUNDARY_LINES = 6
# A long phrase reaches further: one more line for every so many letters, up to a limit.
SHORT_LINE_CHARS = 20
MAX_BOUNDARY_LINES = 60
PASTED_PHRASE_CHARS = 40
MAX_BOUNDARIES_KEPT = 4  # per pair of pages, to keep memory small
# Lines at the same height of two pages in a row with the same words (numbers
# aside) are headers, footers or page numbers, not part of the reading text.
_SAME_HEIGHT_POINTS = 2.0

Rect = tuple[float, float, float, float]


@dataclass(frozen=True)
class SearchOptions:
    whole_word: bool = False
    exact: bool = False  # accents and capitals must match too
    # Also finds words badly read in scans ("Articu1o", "carnion", "ano"): the
    # letters text recognition mixes up count as the same, and spaces do not
    # count. Leaves out ``exact`` and ``whole_word``.
    approximate: bool = False


DEFAULT_OPTIONS = SearchOptions()


@dataclass(frozen=True)
class SearchHit:
    """One result: where it is and the sentence around it."""

    page: int
    rects: tuple[Rect, ...]  # one per line the result touches, in page points
    before: str
    match: str
    after: str
    # For a result that starts at the end of ``page`` and ends on the next one:
    # its marks on that next page.
    next_rects: tuple[Rect, ...] = ()


@dataclass
class PageText:
    """The letters of one page, in reading order, ready to be searched.

    Kept compact (one string and two arrays of numbers, not a Python object per
    letter): a long document has millions of letters.
    """

    chars: str = ""  # one character per letter of the page
    boxes: array = field(default_factory=lambda: array("f"))  # x0, y0, x1, y1 per letter
    lines: array = field(default_factory=lambda: array("I"))  # line number of every letter
    # Position of the hyphen where a word is split at a line end.
    split_hyphens: set[int] = field(default_factory=set)
    # Paragraph (block of the page) every line belongs to, by line number.
    line_blocks: array = field(default_factory=lambda: array("I"))
    # The lines of the text boxes this program wrote, after those of the page:
    # (first letter, one past the last, name of the box, where in its text).
    own: list = field(default_factory=list)
    # The lines in bold from end to end, by line number (the titles of a law).
    bold_lines: set[int] = field(default_factory=set)
    _streams: dict = field(default_factory=dict, repr=False)
    _line_spans: list | None = field(default=None, repr=False)
    _line_keys: list | None = field(default=None, repr=False)
    # The lines around the break with the next page, built once: (next page, {how: joint}).
    _boundary: tuple | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        # Accept plain lists too (handy in tests): letters, (x0, y0, x1, y1), numbers.
        if not isinstance(self.chars, str):
            self.chars = "".join(self.chars)
        if not isinstance(self.boxes, array):
            self.boxes = array("f", (value for box in self.boxes for value in box))
        if not isinstance(self.lines, array):
            self.lines = array("I", self.lines)

    def __len__(self) -> int:
        return len(self.chars)

    def box(self, letter: int) -> Rect:
        return tuple(self.boxes[4 * letter : 4 * letter + 4])

    def size_in_bytes(self) -> int:
        """Rough memory this page takes, counting the simplified copies made to search."""
        letters = len(self.chars)
        own = 4 * letters + self.boxes.itemsize * len(self.boxes) + self.lines.itemsize * letters
        return own + 2 * 8 * letters  # up to two simplified copies with their maps

    def without_caches(self) -> "PageText":
        """A copy with only the letters, to send to another process."""
        return PageText(
            self.chars,
            self.boxes,
            self.lines,
            set(self.split_hyphens),
            self.line_blocks,
            list(self.own),
            set(self.bold_lines),
        )

    @property
    def page_end(self) -> int:
        """One past the last letter of the page itself (the text boxes come after)."""
        return self.own[0][0] if self.own else len(self.chars)

    def own_place(self, letter: int) -> tuple[str, int] | None:
        """For a letter of a text box: the name of the box and where it is in its text."""
        for first, stop, name, start in self.own:
            if first <= letter < stop:
                return name, start + letter - first
        return None

    def page_line_spans(self) -> list[tuple[int, int]]:
        """``line_spans`` of the page itself, without the text boxes."""
        end = self.page_end
        return [span for span in self.line_spans() if span[0] < end]

    def line_spans(self) -> list[tuple[int, int]]:
        """First letter and one past the last letter of every line, in order."""
        if self._line_spans is None:
            spans: list[tuple[int, int]] = []
            start = 0
            for index in range(1, len(self.lines) + 1):
                if index == len(self.lines) or self.lines[index] != self.lines[start]:
                    spans.append((start, index))
                    start = index
            self._line_spans = spans
        return self._line_spans


@lru_cache(maxsize=4096)
def _simplify(char: str) -> str:
    return normalize_for_search(char)


@lru_cache(maxsize=4096)
def _keep_exact(char: str) -> str:
    return unicodedata.normalize("NFC", char)


# Letters text recognition mixes up, each turned into one way of writing it.
# "m" and "d" are written as the two letters they are mistaken for, so that
# "carnion" and "camion" become the same; "ñ" read without its tilde is an "n".
LOOK_ALIKES = {
    "1": "l",
    "|": "l",
    "!": "l",
    "0": "o",
    "m": "rn",
    "d": "cl",
    "ñ": "n",
    "5": "s",
    "8": "b",
}


@lru_cache(maxsize=4096)
def _look_alike(char: str) -> str:
    return "".join(LOOK_ALIKES.get(piece, piece) for piece in normalize_for_search(char))


def approximate_text(text: str) -> str:
    """``text`` as the approximate search compares it: simplified, with the
    letters that look alike made the same and without spaces."""
    return "".join(_look_alike(char) for char in text if not char.isspace())


TALL_FONT = 1.6  # ascender to descender, in font sizes: more is a font with wrong measures
ASCENT, DESCENT = 0.9, 0.25  # of a usual font, in font sizes, for those


def _is_bold(span: dict) -> bool:
    return bool(span.get("flags", 0) & 16) or "bold" in span.get("font", "").lower()


def read_page_text(page, own: bool = True) -> PageText:
    """Collect the letters of a PyMuPDF page with their position.

    Positions are on the page as it is shown: PyMuPDF gives them on the page
    before its saved turn (``/Rotate``), so on a turned page they are turned too.

    With ``own``, the letters of the text boxes this program wrote come after
    those of the page, so they are searched and selected like them; without
    it, they are left out.
    """
    import pymupdf

    turn = page.rotation_matrix if page.rotation % 360 else None

    # The engine reads the text of the boxes drawn on the page too. Those of
    # this program are left for the end, read from the box with where each
    # letter is in its text; here they are known by their place.
    from app.core.notes import own_box_lines

    try:
        written = own_box_lines(page)
    except Exception:  # noqa: BLE001 - a box that cannot be read is not text
        written = []
    own_places: dict[tuple[str, int, int], int] = {}
    for _name, _start, letters in written:
        for letter, (x0, y0, x1, y1) in letters:
            key = (letter, round((x0 + x1) / 2), round((y0 + y1) / 2))
            own_places[key] = own_places.get(key, 0) + 1

    def is_own(letter: str, box) -> bool:
        if not own_places:
            return False
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        for dx in (0, -1, 1):
            for dy in (0, -1, 1, -2, 2):
                key = (letter, round(x) + dx, round(y) + dy)
                if own_places.get(key):
                    own_places[key] -= 1
                    return True
        return False

    chars: list[str] = []
    boxes = array("f")
    lines = array("I")
    # Ligatures are not preserved: "ﬁ" arrives as "f" and "i", so "oficina" is found.
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE
    line_number = 0
    line_blocks = array("I")
    bold_lines: set[int] = set()
    for block_number, block in enumerate(page.get_text("rawdict", flags=flags)["blocks"]):
        for line in block.get("lines", ()):
            before = len(chars)
            for span in line["spans"]:
                # Some fonts (Cambria in documents made with Word, for one) say
                # their letters are several lines tall: a selection would take
                # the lines above and below. Their boxes are made the height a
                # letter of that size has, as Adobe shows them.
                tall = span["ascender"] - span["descender"] > TALL_FONT
                size = span["size"]
                for char in span["chars"]:
                    letter, box = char["c"], char["bbox"]
                    if len(letter) != 1:
                        continue
                    if tall:
                        base = char["origin"][1]
                        box = (box[0], base - size * ASCENT, box[2], base + size * DESCENT)
                    if turn is not None:
                        box = tuple((pymupdf.Rect(box) * turn).normalize())
                    if is_own(letter, box):
                        continue
                    if unicodedata.combining(letter):
                        # An accent written as a separate piece ("n" + "~"): make it
                        # one letter with the one before, as if it had been typed "ñ".
                        if len(chars) > before:
                            joined = unicodedata.normalize("NFC", chars[-1] + letter)
                            if len(joined) == 1:
                                chars[-1] = joined
                        continue
                    chars.append(letter)
                    boxes.extend(box)
                    lines.append(line_number)
            if len(chars) > before:
                inked = [
                    span for span in line["spans"] if any(c["c"].strip() for c in span["chars"])
                ]
                if inked and all(_is_bold(span) for span in inked):
                    bold_lines.add(line_number)
                line_number += 1
                line_blocks.append(block_number)
    own_lines = []
    if own and written:
        blocks_seen: dict[str, int] = {}
        for name, start, letters in written:
            first = len(chars)
            for letter, box in letters:
                chars.append(letter)
                boxes.extend(box)
                lines.append(line_number)
            line_number += 1
            # Each box is a paragraph of its own, after those of the page.
            line_blocks.append(blocks_seen.setdefault(name, 1_000_000 + len(blocks_seen)))
            own_lines.append((first, len(chars), name, start))
    text = PageText(
        "".join(chars),
        boxes,
        lines,
        line_blocks=line_blocks,
        own=own_lines,
        bold_lines=bold_lines,
    )
    _mark_split_hyphens(text)
    return text


def _mark_split_hyphens(text: PageText) -> None:
    """Find the hyphens that split a word at the end of a line."""
    chars, lines = text.chars, text.lines
    text.split_hyphens.clear()
    for _start, stop in text.line_spans()[:-1]:
        end = stop - 1
        last = end
        while last > 0 and chars[last].isspace() and lines[last - 1] == lines[end]:
            last -= 1
        following = end + 1
        while following < len(chars) and chars[following].isspace():
            following += 1
        if (
            chars[last] in _LINE_END_HYPHENS
            and last > 0
            and chars[last - 1].isalpha()
            and lines[last - 1] == lines[last]
            and following < len(chars)
            and chars[following].islower()
        ):
            text.split_hyphens.add(last)


def _stream(
    text: PageText, exact: bool, keep_split_hyphens: bool, approximate: bool = False
) -> tuple[str, array]:
    """Simplified text of the page and, for each character, its source letter.

    A source of -1 marks a space that stands for a line break. The
    approximate stream has no spaces and makes look-alike letters the same.
    """
    key = (exact, keep_split_hyphens, approximate)
    if key in text._streams:
        return text._streams[key]
    simplify = _look_alike if approximate else _keep_exact if exact else _simplify
    out: list[str] = []
    source = array("i")
    previous_line = 0
    joined = False  # the previous line ended in a split word
    pending_space = -2  # source of a space waiting to be written, -2 = none
    for index, char in enumerate(text.chars):
        line = text.lines[index]
        if line != previous_line:
            previous_line = line
            if not joined and pending_space == -2:
                pending_space = -1
            joined = False
        if char == _SOFT_HYPHEN:
            continue
        if index in text.split_hyphens:
            joined = True
            pending_space = -2
            if keep_split_hyphens:
                out.append("-")
                source.append(index)
            continue
        if char.isspace():
            if not joined and pending_space == -2:
                pending_space = index
            continue
        if pending_space != -2 and not approximate:
            if out:
                out.append(" ")
                source.append(pending_space)
            pending_space = -2
        for piece in simplify(char):
            out.append(piece)
            source.append(index)
    result = ("".join(out), source)
    text._streams[key] = result
    return result


def prepare_query(query: str, options: SearchOptions = DEFAULT_OPTIONS) -> str:
    """Simplify what the person typed in the same way as the page text."""
    query = query.replace(_SOFT_HYPHEN, "")
    if options.approximate:
        return approximate_text(query)
    query = unicodedata.normalize("NFC", query) if options.exact else normalize_for_search(query)
    return re.sub(r"\s+", " ", query).strip()


# A word that was split at a line end and then copied and pasted: "artícu- lo".
_PASTED_SPLIT = re.compile(r"(?<=[^\W\d_])[-‐] (?=[^\W\d_])")


def _needles(query: str, options: SearchOptions) -> list[str]:
    """What to look for: the query and, if it was pasted with a word split at a
    line end ("artícu- lo"), also with that word joined ("artículo")."""
    needle = prepare_query(query, options)
    if not needle:
        return []
    joined = _PASTED_SPLIT.sub("", needle)
    return [needle] if joined == needle else [needle, joined]


def _is_word_char(char: str) -> bool:
    return char.isalnum()


def _find_spans(stream: str, needle: str, whole_word: bool) -> list[tuple[int, int]]:
    spans = []
    start = stream.find(needle)
    while start != -1:
        end = start + len(needle)
        inside_word = (
            start > 0 and _is_word_char(stream[start - 1]) and _is_word_char(needle[0])
        ) or (end < len(stream) and _is_word_char(stream[end]) and _is_word_char(needle[-1]))
        if not (whole_word and inside_word):
            spans.append((start, end))
        start = stream.find(needle, start + 1)
    return spans


def _line_rects(text: PageText, letters: list[int]) -> tuple[Rect, ...]:
    by_line: dict[int, list[float]] = {}
    for letter in letters:
        x0, y0, x1, y1 = text.box(letter)
        box = by_line.get(text.lines[letter])
        if box is None:
            by_line[text.lines[letter]] = [x0, y0, x1, y1]
        else:
            box[0], box[1] = min(box[0], x0), min(box[1], y0)
            box[2], box[3] = max(box[2], x1), max(box[3], y1)
    return tuple(tuple(box) for box in by_line.values())


def _readable(text: PageText, source: array, start: int, end: int) -> str:
    """The original letters (capitals and accents) of a stretch of the stream."""
    pieces = []
    previous = None
    for position in range(max(0, start), min(len(source), end)):
        letter = source[position]
        if letter == previous and letter != -1:
            continue  # one letter that became two characters when simplified
        previous = letter
        pieces.append(" " if letter == -1 or text.chars[letter].isspace() else text.chars[letter])
    return "".join(pieces)


def _plain(text: PageText, start: int, stop: int) -> str:
    """The letters of the page from ``start`` to ``stop``, a line break as a space."""
    start, stop = max(0, start), min(len(text.chars), stop)
    pieces = []
    for index in range(start, stop):
        if index > start and text.lines[index] != text.lines[index - 1]:
            pieces.append(" ")
        char = text.chars[index]
        pieces.append(" " if char.isspace() else char)
    return re.sub(" +", " ", "".join(pieces))


def _around(text: PageText, start: int, stop: int) -> tuple[str, str, str]:
    """Before, the letters themselves and after, as the page has them."""
    return (
        _plain(text, start - CONTEXT_CHARS, start),
        _plain(text, start, stop),
        _plain(text, stop, stop + CONTEXT_CHARS),
    )


def find_in_page(
    text: PageText, query: str, options: SearchOptions = DEFAULT_OPTIONS, page: int = 0
) -> list[SearchHit]:
    """All the places of a page where ``query`` appears, in reading order."""
    return [hit for hit, _letters in _find(text, query, options, page)]


def _find(
    text: PageText, query: str, options: SearchOptions, page: int
) -> list[tuple[SearchHit, list[int]]]:
    """The results of a page, each with the letters of the page it covers."""
    needles = _needles(query, options)
    if not needles:
        return []
    found: dict[tuple[int, int], tuple[SearchHit, list[int]]] = {}
    # A split word is tried joined ("articu-lo" as "articulo") and, for words
    # that really carry a hyphen ("físico-químico"), with the hyphen kept.
    variants = [(needles[0], False)]
    if "-" in needles[0] and text.split_hyphens:
        variants.append((needles[0], True))
    variants += [(needle, False) for needle in needles[1:]]
    for needle, keep_split_hyphens in variants:
        stream, source = _stream(text, options.exact, keep_split_hyphens, options.approximate)
        whole_word = options.whole_word and not options.approximate
        for start, end in _find_spans(stream, needle, whole_word):
            letters = [letter for letter in source[start:end] if letter >= 0]
            if not letters or (letters[0], letters[-1]) in found:
                continue
            if options.approximate:  # the stream has no spaces: read the page itself
                before, match, after = _around(text, letters[0], letters[-1] + 1)
            else:
                before = _readable(text, source, start - CONTEXT_CHARS, start)
                match = _readable(text, source, start, end)
                after = _readable(text, source, end, end + CONTEXT_CHARS)
            hit = SearchHit(
                page=page,
                rects=_line_rects(text, [n for n in letters if not text.chars[n].isspace()]),
                before=before,
                match=match,
                after=after,
            )
            found[(letters[0], letters[-1])] = (hit, letters)
    return [found[key] for key in sorted(found)]


def _line_keys(text: PageText) -> list[tuple[str, float, tuple[int, ...]]]:
    """For every line: what it says without numbers, its height on the page and
    the numbers it carries.

    Without numbers, "Página 4" and "Página 5" say the same.
    """
    if text._line_keys is None:
        keys = []
        for start, stop in text.line_spans():
            line = normalize_for_search(text.chars[start:stop])
            words = "".join(" " if char.isdigit() else char for char in line)
            numbers = tuple(int(number) for number in re.findall(r"\d{1,9}", line))
            keys.append((" ".join(words.split()), text.boxes[4 * start + 1], numbers))
        text._line_keys = keys
    return text._line_keys


def _reading_lines(text: PageText, others: list[tuple[PageText, int]]) -> list[tuple[int, int]]:
    """Lines of ``text`` that are not headers, footers or page numbers.

    ``others`` are neighbouring pages, each with how many pages after ``text``
    it comes (-1: the one before). A line is a header or footer when every
    neighbour has the same words at the same height, and its numbers are the
    same or count pages ("Página 4", "Página 5"). So "Artículo 21" and
    "Artículo 27" opening two pages in a row are text, not headers.
    """
    elsewhere = []
    for other, distance in others:
        places: dict[str, list[tuple[float, tuple[int, ...]]]] = {}
        for key, top, numbers in _line_keys(other):
            places.setdefault(key, []).append((top, numbers))
        elsewhere.append((places, distance))

    def same_line(top, numbers, there, their_numbers, distance) -> bool:
        if abs(top - there) > _SAME_HEIGHT_POINTS or len(numbers) != len(their_numbers):
            return False
        return all(b - a in (0, distance) for a, b in zip(numbers, their_numbers, strict=True))

    kept = []
    for span, (key, top, numbers) in zip(text.line_spans(), _line_keys(text), strict=True):
        repeated = all(
            any(same_line(top, numbers, *place, distance) for place in places.get(key, ()))
            for places, distance in elsewhere
        )
        if not repeated:
            kept.append(span)
    return kept


def _boundary(
    first: PageText,
    second: PageText,
    line_count: int,
    reading_only: bool,
    before: PageText | None = None,
) -> tuple[PageText, int] | None:
    """A small page made of the last lines of ``first`` and the first of ``second``.

    Returns it with the position of the first letter that belongs to ``second``.
    With ``reading_only``, headers, footers and page numbers are left out.
    """
    if first._boundary is None or first._boundary[0] is not second:
        first._boundary = (second, {})
    made_before = first._boundary[1]
    key = (line_count, reading_only, id(before))
    if key in made_before:
        return made_before[key]
    if reading_only:
        known = before is not None and len(before) > 0
        tail = _reading_lines(first, [(second, 1)] + ([(before, -1)] if known else []))
        head = _reading_lines(second, [(first, -1)] + ([(before, -2)] if known else []))
        tail = [span for span in tail if span[0] < first.page_end]
        head = [span for span in head if span[0] < second.page_end]
        tail, head = tail[-line_count:], head[:line_count]
    else:
        tail = first.page_line_spans()[-line_count:]
        head = second.page_line_spans()[:line_count]
    made = None
    if tail and head:
        chars: list[str] = []
        boxes = array("f")
        lines = array("I")
        for text, spans in ((first, tail), (second, head)):
            for start, stop in spans:
                number = (lines[-1] + 1) if lines else 0
                chars.append(text.chars[start:stop])
                boxes.extend(text.boxes[4 * start : 4 * stop])
                lines.extend([number] * (stop - start))
        joint = PageText("".join(chars), boxes, lines)
        _mark_split_hyphens(joint)
        made = (joint, sum(stop - start for start, stop in tail))
    if len(made_before) >= MAX_BOUNDARIES_KEPT:
        made_before.clear()
    made_before[key] = made
    return made


def _boundary_lines(needle: str) -> int:
    """How many lines of each page a phrase of this length can reach."""
    wanted = len(needle) // SHORT_LINE_CHARS + 2
    return max(BOUNDARY_LINES, min(wanted, MAX_BOUNDARY_LINES))


def find_across_pages(
    first: PageText,
    second: PageText,
    query: str,
    options: SearchOptions = DEFAULT_OPTIONS,
    page: int = 0,
    before: PageText | None = None,
) -> list[SearchHit]:
    """Results that start at the end of ``first`` (page ``page``) and end on ``second``.

    Covers a phrase that goes on to the next page and a word split by a hyphen
    at the very end of a page. Headers and footers in between are skipped; a
    long phrase copied from the document with them in the middle is found too.
    ``before`` is the page before ``first``, if there is one: it helps to tell
    headers and footers from the text.
    """
    needle = prepare_query(query, options)
    if not len(first) or not len(second) or not needle:
        return []
    line_count = _boundary_lines(needle)
    hits: dict[tuple, SearchHit] = {}
    # Only a long phrase can be a copy that carries the header and footer along.
    ways = (True, False) if len(needle) >= PASTED_PHRASE_CHARS else (True,)
    for reading_only in ways:
        boundary = _boundary(first, second, line_count, reading_only, before)
        if boundary is None:
            continue
        joint, seam = boundary  # seam: first letter of the second page
        for hit, letters in _find(joint, query, options, page):
            if not (letters[0] < seam <= letters[-1]):
                continue  # entirely on one page: the search of that page already has it
            visible = [n for n in letters if not joint.chars[n].isspace()]
            rects = _line_rects(joint, [n for n in visible if n < seam])
            next_rects = _line_rects(joint, [n for n in visible if n >= seam])
            if not rects or not next_rects:
                continue
            # The same place found both ways counts once.
            where = (rects[0], next_rects[-1])
            hits.setdefault(
                where,
                SearchHit(
                    page=page,
                    rects=rects,
                    before=hit.before,
                    match=hit.match,
                    after=hit.after,
                    next_rects=next_rects,
                ),
            )
    return list(hits.values())


def search_document(doc, query: str, options: SearchOptions = DEFAULT_OPTIONS):
    """Yield ``(page_number, hits)`` for every page of an open PyMuPDF document.

    Results that go on to the next page come with the page where they start.
    """
    following = read_page_text(doc[0]) if doc.page_count else None
    text = None
    for number in range(doc.page_count):
        before, text = text, following
        hits = find_in_page(text, query, options, number)
        if number + 1 < doc.page_count:
            following = read_page_text(doc[number + 1])
            hits += find_across_pages(text, following, query, options, number, before)
        yield number, hits
