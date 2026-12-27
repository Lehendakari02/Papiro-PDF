"""What is read aloud, and in what order (task V.4).

``Script`` turns the letters of the pages into the paragraphs a voice says,
one page after another: without headers nor page numbers, a column after the
other, and a paragraph that goes on in the next page whole. It works with the
letters it is given (``give``) and says which ones it still needs
(``missing``), so nobody waits for a document of a thousand pages.

A place in the script is a ``Place``: page, paragraph and character.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from app.core import reading_order
from app.core.reading_order import Passage
from app.core.search import PageText
from app.core.translation import sentence_ends

AROUND = 2  # pages looked at before and after, to know headers and footers
KEPT_AROUND = 12  # letters further away than this are forgotten
LONGEST = 1500  # characters given to the voice in one go
FEWEST_WORDS = 25  # to say that a paragraph is in another language

SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
SPEED_SETTING = "read_aloud_speed"
VOICES_SETTING = "read_aloud_voices"  # {language: the voice chosen for it}


@dataclass(frozen=True)
class Place:
    """Where the voice is: a page, one of its paragraphs, a character of it."""

    page: int
    paragraph: int = 0
    offset: int = 0


# What a voice would spell out and nobody reads: the dots that lead to a page
# number in an index, the line to write on, the bullet of a list.
_NOT_SAID = re.compile(
    r"(?:[.·…_\-–—=*]\s?){4,}|(?<!\S)[•·●○◦▪■□▫◆◇►▶‣⁃∙*\-–—](?=\s)|[\u0000-\u001f\U00010000-\U0010ffff]"
)


def spoken(text: str) -> str:
    """The text as it is given to the voice. It has the same length, so a
    place in one is the same place in the other."""
    return _NOT_SAID.sub(lambda found: " " * len(found.group()), text)


def sentences(text: str) -> list[tuple[int, int]]:
    """Where each sentence of a paragraph begins and ends."""
    found, start = [], 0
    for stop in (*sentence_ends(text), len(text)):
        if text[start:stop].strip():
            found.append((start, stop))
        start = stop
    return found


def sentence_at(text: str, offset: int) -> tuple[int, int]:
    """The sentence a character is in."""
    found = sentences(text)
    for start, stop in found:
        if offset < stop:
            return start, stop
    return found[-1] if found else (0, len(text))


def stretch(text: str, start: int) -> int:
    """Where to stop when the voice begins at ``start``: the end of the
    paragraph or, if it is very long, of a sentence."""
    if len(text) - start <= LONGEST:
        return len(text)
    ends = [stop for _start, stop in sentences(text) if start < stop <= start + LONGEST]
    if ends:
        return ends[-1]
    space = text.rfind(" ", start + 1, start + LONGEST)
    return space + 1 if space > start else start + LONGEST


def is_said(passage: Passage) -> bool:
    """Whether there is something to say in it (not a line of dots)."""
    return any(char.isalnum() for char in spoken(passage.text))


class Script:
    """The paragraphs of a document, as they are read aloud."""

    def __init__(
        self, count: int, height_of: Callable[[int], float], kept: int = KEPT_AROUND
    ) -> None:
        self.count = count
        self._kept = kept
        self._height_of = height_of
        self._texts: dict[int, PageText] = {}
        self._own: dict[int, list[Passage]] = {}
        self._whole: dict[int, list[Passage]] = {}
        # Only this is read: {page: its letters, from one to another}.
        self.only: dict[int, list[tuple[int, int]]] = {}

    # ---- the letters -----------------------------------------------------------------

    def give(self, page: int, text: PageText) -> None:
        """The letters of a page have come."""
        if self._texts.get(page) is text:
            return
        self._texts[page] = text
        for far in [kept for kept in self._texts if abs(kept - page) > self._kept]:
            del self._texts[far]
        self._forget_made(page)

    def forget(self, pages: Iterable[int] | None = None) -> None:
        """The letters of these pages (or of all) are not the same any more."""
        for page in list(self._texts) if pages is None else list(pages):
            self._texts.pop(page, None)
            self._forget_made(page)

    def _forget_made(self, page: int) -> None:
        for near in range(page - AROUND - 1, page + AROUND + 2):
            self._own.pop(near, None)
            self._whole.pop(near, None)

    def _around(self, page: int, how_far: int) -> range:
        return range(max(0, page - how_far), min(self.count, page + how_far + 1))

    def missing(self, page: int) -> list[int]:
        """The pages whose letters are needed to read ``page``, the nearest first."""
        wanted = [near for near in self._around(page, AROUND + 1) if near not in self._texts]
        return sorted(wanted, key=lambda near: abs(near - page))

    # ---- the paragraphs --------------------------------------------------------------

    def _of_page(self, page: int) -> list[Passage]:
        """The paragraphs of a page by itself."""
        if page not in self._own:
            others = {
                near - page: self._texts[near]
                for near in self._around(page, AROUND)
                if near != page and near in self._texts
            }
            self._own[page] = reading_order.passages(
                self._texts[page], page, self._height_of(page), others
            )
            reading_order.mark_headings(self._own[page])
        return self._own[page]

    def _taken_back(self, page: int) -> bool:
        """Whether the first paragraph of a page is the end of the last one of
        the page before, and is read there. A page that is all one paragraph
        is read by itself."""
        if page <= 0 or page >= self.count:
            return False
        before, here = self._of_page(page - 1), self._of_page(page)
        if not before or not here or reading_order.last_of_text(here) == 0:
            return False
        return reading_order.goes_on(before[reading_order.last_of_text(before)], here[0])

    def paragraphs(self, page: int) -> list[Passage] | None:
        """The paragraphs read in a page (None: letters are missing)."""
        if not 0 <= page < self.count:
            return []
        if self.only and page not in self.only:
            return []
        if self.missing(page):
            return None
        if page not in self._whole:
            found = [_copy(passage) for passage in self._of_page(page)]
            if self._taken_back(page + 1):
                last = reading_order.last_of_text(found)
                reading_order.join(found[last], self._of_page(page + 1)[0])
            if self._taken_back(page):
                del found[0]
            if self.only:
                found = self._chosen(page, found)
            self._whole[page] = [passage for passage in found if is_said(passage)]
        return self._whole[page]

    def _chosen(self, page: int, found: list[Passage]) -> list[Passage]:
        """Of the paragraphs of a page, what is chosen to be read."""
        inside = {
            (chosen, letter)
            for chosen in (page, page + 1)
            if chosen in self.only
            for start, stop in self.only[chosen]
            for letter in range(start, min(stop, len(self._texts[chosen])))
        }
        out = []
        for passage in found:
            places = zip(passage.pages, passage.letters, strict=True)
            kept = [offset for offset, place in enumerate(places) if place in inside]
            if kept:
                out.append(_copy(passage, kept[0], kept[-1] + 1))
        if not out and len(self.only) == 1:
            # Only a header, a page number or a box written on the page: that
            # is what is wanted.
            made = Passage()
            chars = self._texts[page].chars
            for _page, letter in sorted(inside):
                char = chars[letter] if chars[letter].isprintable() else " "
                made._put(char, page, letter)
            out = [made]
        return out

    def passage(self, place: Place) -> Passage | None:
        found = self.paragraphs(place.page)
        if found is None or not 0 <= place.paragraph < len(found):
            return None
        return found[place.paragraph]

    # ---- moving through them ---------------------------------------------------------

    def pages(self) -> range | list[int]:
        """The pages that are read."""
        return sorted(self.only) if self.only else range(self.count)

    def letters(self, page: int) -> PageText | None:
        """The letters of a page, if they have come."""
        return self._texts.get(page)

    def letters_in(self, page: int) -> int | None:
        """How many letters a page has (None: not known yet)."""
        text = self._texts.get(page)
        return None if text is None else len(text)

    def sample(self, most: int = 6000) -> str:
        """Some of the text known, to tell what language it is in."""
        return " ".join(self._texts[page].chars for page in sorted(self._texts))[:most]

    def at_letter(self, page: int, letter: int) -> Place | None:
        """The beginning of the sentence of a letter (or of the next one that is
        read). None: there is nothing to read from there in the page."""
        best = None
        for number, passage in enumerate(self.paragraphs(page) or ()):
            offset = passage.offset_of(page, letter)
            if offset is None:
                continue
            distance = passage.letters[offset] - letter
            if best is None or distance < best[0]:
                best = (distance, number, offset, passage)
        if best is None:
            return None
        _distance, number, offset, passage = best
        return Place(page, number, sentence_at(passage.text, offset)[0])

    def at_height(self, page: int, top: float, sentence: bool = True) -> Place | None:
        """Where to begin when the page is seen from ``top`` (in points)
        downwards: the first line that is seen whole, or the ``sentence`` of it."""
        text = self._texts.get(page)
        found = self.paragraphs(page)
        if text is None or not found:
            return None
        for number, passage in enumerate(found):
            for offset, letter in enumerate(passage.letters):
                if passage.pages[offset] != page or passage.text[offset] == " ":
                    continue
                if text.box(letter)[1] >= top - 1:
                    start = sentence_at(passage.text, offset)[0] if sentence else offset
                    return Place(page, number, start)
        return None


def _copy(passage: Passage, start: int = 0, stop: int | None = None) -> Passage:
    stop = len(passage.text) if stop is None else stop
    return Passage(
        passage.text[start:stop],
        passage.pages[start:stop],
        passage.letters[start:stop],
        passage.size,
        passage.lines,
        passage.bold,
        passage.heading,
    )
