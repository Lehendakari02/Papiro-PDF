"""Find and replace («Reemplazar», task H.5).

Finds the same as the search panel (``app.core.search``) and writes something
else there with the tools of «Editar texto»: each paragraph is written again,
so a longer name makes the line longer and the rest of the paragraph follows.
Where a paragraph cannot be written again (a tight cell, a turned page), the
words are changed in their line, as «Corregir texto» does. What cannot be
changed either way stays as it was, and the order says how many and on which
pages.

It is worked out first on a copy of each page: only what comes out well there
is done in the document. Undoing puts the pages back in one step.
"""

import re
from collections import Counter
from dataclasses import dataclass, replace

from app.core import notes, paragraphs, text_edit
from app.core.commands import Command, CommandError, command_from_dict, register_reader
from app.core.i18n import tr
from app.core.page_orders import (
    MAX_JOURNAL_COPY,
    DeletePages,
    copy_of_pages,
    copy_pages,
    put_back_pages,
)
from app.core.search import (
    PageText,
    SearchHit,
    SearchOptions,
    _find,
    find_across_pages,
    find_in_page,
    prepare_query,
    read_page_text,
)

NOWHERE = "replace:not_there"  # the text is not in the document
ACROSS = "replace:two_pages"  # it begins on one page and ends on the next
NEAR = 2.0  # points: letters this close to a paragraph are of it

Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class ReplaceText:
    """Write ``wanted`` in every place where ``query`` is found, or only in
    ``only`` (its page and the boxes of its lines). The rest is known once
    the order is prepared: the changes one by one, how many places they are
    and those that stay as they were (page, why)."""

    query: str
    wanted: str
    options: SearchOptions = SearchOptions()
    only: tuple[int, tuple[Box, ...]] | None = None
    parts: tuple[Command, ...] = ()
    done: int = 0
    missed: tuple[tuple[int, str], ...] = ()
    copy: DeletePages | None = None
    look: str = ""  # a font that had to be borrowed

    text_change = True  # the letters of these pages are different afterwards

    def pages(self) -> list[int]:
        return sorted({page for part in self.parts for page in part.pages()})

    def prepared(self, doc) -> "ReplaceText":
        """The same order with what can be done, tried out on copies: the
        document is not touched."""
        hits, missed = self._places(doc)
        order = self._worked_out(doc, hits, missed, on_copies=True)
        return replace(order, copy=copy_of_pages(doc, order.pages()))

    def carry_out(self, doc) -> tuple["ReplaceText", list[int]]:
        """Prepared and applied in one go, in half the time: written straight
        in the document. If something ends badly half way, everything is put
        back and it is done the careful way."""
        hits, missed = self._places(doc)
        if hits:
            copy = copy_of_pages(doc, hits)
            try:
                order = self._worked_out(doc, hits, missed, on_copies=False)
                return replace(order, copy=copy), order.pages()
            except _HalfDone:
                put_back_pages(doc, copy)
        order = self.prepared(doc)
        return order, order.apply(doc)

    def _places(self, doc) -> tuple[dict[int, list[SearchHit]], list[tuple[int, str]]]:
        """Where it is, by page, and the places that go on to the next one."""
        if self.options.approximate or not prepare_query(self.query, self.options):
            raise CommandError(NOWHERE)
        wanted = range(doc.page_count) if self.only is None else [self.only[0]]
        places: dict[int, list[SearchHit]] = {}
        missed: list[tuple[int, str]] = []
        earlier = before = None
        for number in wanted:
            if not 0 <= number < doc.page_count:
                raise CommandError(NOWHERE)
            text = read_page_text(doc[number])
            hits = find_in_page(text, self.query, self.options, number)
            if self.only is not None:
                hits = [hit for hit in hits if _same_place(hit.rects, self.only[1])]
                if not hits:
                    # Chosen where it goes on to the next page, or gone.
                    follows = number + 1 < doc.page_count
                    raise CommandError(ACROSS if follows and self._goes_on(doc, text) else NOWHERE)
            elif before is not None:
                across = find_across_pages(
                    before, text, self.query, self.options, number - 1, earlier
                )
                missed += [(hit.page, ACROSS) for hit in across]
            if hits:
                places[number] = hits
            earlier, before = before, text
        return places, missed

    def _worked_out(self, doc, places, missed, on_copies: bool) -> "ReplaceText":
        parts: list[Command] = []
        missed = list(missed)
        done, look = 0, ""
        for number, hits in places.items():
            work = _PageWork(doc, number, self, hits, on_copies)
            parts += work.parts
            missed += [(number, why) for why in work.missed]
            done += work.done
            look = look or work.look
        if not done:
            raise CommandError(missed[0][1] if missed else NOWHERE)
        missed.sort(key=lambda one: one[0])
        return replace(self, parts=tuple(parts), done=done, missed=tuple(missed), look=look)

    def _goes_on(self, doc, text: PageText) -> bool:
        after = read_page_text(doc[self.only[0] + 1])
        across = find_across_pages(text, after, self.query, self.options, self.only[0])
        return any(_same_place(hit.rects, self.only[1]) for hit in across)

    def apply(self, doc) -> list[int]:
        try:
            for part in self.parts:
                part.apply(doc)
        except Exception as error:  # half done is not done
            if self.copy is not None and self.copy.kept:
                put_back_pages(doc, self.copy)
            if isinstance(error, CommandError):
                raise
            raise CommandError(f"text_edit: cannot replace the text: {error}") from error
        return self.pages()

    def undo(self, doc) -> list[int]:
        return put_back_pages(doc, self.copy)

    def to_dict(self) -> dict:
        copy = self.copy.to_dict() if self.copy is not None else None
        if copy is not None and len(self.copy.kept) > MAX_JOURNAL_COPY:
            copy["kept"] = ""
        only = None if self.only is None else [self.only[0], [list(box) for box in self.only[1]]]
        return {
            "what": "replace_text",
            "query": self.query,
            "new": self.wanted,
            "whole_word": self.options.whole_word,
            "exact": self.options.exact,
            "only": only,
            "parts": [part.to_dict() for part in self.parts],
            "done": self.done,
            "missed": [list(one) for one in self.missed],
            "copy": copy,
            "look": self.look,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ReplaceText":
        copy, only = data.get("copy"), data.get("only")
        return cls(
            str(data["query"]),
            str(data["new"]),
            SearchOptions(bool(data.get("whole_word")), bool(data.get("exact"))),
            None if only is None else (int(only[0]), _boxes(only[1])),
            tuple(command_from_dict(part) for part in data["parts"]),
            int(data.get("done") or 0),
            tuple((int(page), str(why)) for page, why in data.get("missed") or ()),
            DeletePages.from_dict(copy) if copy else None,
            str(data.get("look") or ""),
        )


register_reader("replace_text", ReplaceText.from_dict)


def replace_text(query: str, new: str, options: SearchOptions, hit: SearchHit | None = None):
    """The order that replaces every place, or only the one of ``hit``."""
    only = None if hit is None else (hit.page, _boxes(hit.rects))
    return ReplaceText(query, clean(new), options, only)


def clean(text: str) -> str:
    """One line; the spaces at its ends count (to take a word with its space)."""
    return re.sub(r"\s", " ", text)


def _boxes(rects) -> tuple[Box, ...]:
    return tuple(tuple(float(value) for value in box) for box in rects)


def _same_place(rects, others) -> bool:
    return len(rects) == len(others) and all(
        abs(one - other) < 1.0
        for box, there in zip(rects, others, strict=True)
        for one, other in zip(box, there, strict=True)
    )


def as_found(match: str, new: str, query: str, exact: bool) -> str:
    """``new`` with the capitals of what it takes the place of: «JUAN» gives
    «PEDRO» and «Contrato», «Acuerdo», as word processors do. With an exact
    search, or if what is looked for was typed with capitals of its own, only
    what is all in capitals counts."""
    letters = [letter for letter in match if letter.isalpha()]
    if exact or not letters:
        return new
    capitals = all(letter.isupper() for letter in letters)
    if capitals and len(letters) > 1 and not query.isupper():
        return new.upper()
    if letters[0].isupper() and query[:1].islower() and match[0] == letters[0]:
        return new[:1].upper() + new[1:]
    return new


def spans_of(text: str, query: str, options: SearchOptions) -> list[tuple[int, int]]:
    """Where ``query`` is in a text, found as the search does. What overlaps
    with the one before is left out."""
    page = PageText(text, [(0.0, 0.0, 0.0, 0.0)] * len(text), [0] * len(text))
    found, last = [], 0
    for _hit, letters in _find(page, query, options, 0):
        if letters[0] >= last:
            last = letters[-1] + 1
            found.append((letters[0], last))
    return found


class _HalfDone(Exception):
    """A change went wrong when it was already being written."""


class _PageWork:
    """What can be replaced on a page: tried out on a copy of it, or written
    straight in the document (then ``_HalfDone`` says that it broke)."""

    def __init__(
        self, doc, number: int, order: ReplaceText, hits: list[SearchHit], on_copy: bool
    ) -> None:
        import pymupdf

        self.number, self.order = number, order
        self.parts: list[Command] = []
        self.missed: list[str] = []
        self.done, self.look = 0, ""
        self.kept: bytes | None = None
        if not on_copy:
            self.doc, self.at = doc, number
            self._work(hits)
            return
        self.at = 0
        with pymupdf.open() as single:
            copy_pages(doc, single, [number])
            self.kept = single.tobytes(garbage=2)
        self.doc = pymupdf.open("pdf", self.kept)
        try:
            self._work(hits)
        finally:
            self.doc.close()

    def _work(self, hits: list[SearchHit]) -> None:
        order = self.order
        hits = self._in_text_boxes(hits)
        found, why = paragraphs.page_paragraphs(self.doc, self.at, recognise=None)
        those: dict[int, list[SearchHit]] = {}
        loose = []
        for hit in hits:
            at = _paragraph_of(hit, found)
            if at is None:
                loose.append(hit)
            else:
                those.setdefault(at, []).append(hit)
        # In their line first: that moves nothing. From the end to the
        # beginning, so that the ones that come after stay where they are.
        for hit in reversed(loose):
            self._in_its_line(hit, why)
        for at in sorted(those, key=lambda index: found[index].box[1], reverse=True):
            one, there = found[at], those[at]
            spans = spans_of(one.text, order.query, order.options)
            if order.only is not None:
                # Which one it is: they come in the same order on the page.
                page = read_page_text(self.doc[self.at])
                every = find_in_page(page, order.query, order.options)
                every = [hit for hit in every if _paragraph_of(hit, found) == at]
                place = next(
                    (n for n, hit in enumerate(every) if _same_place(hit.rects, there[0].rects)),
                    None,
                )
                spans = [spans[place]] if place is not None and len(every) == len(spans) else []
            unread = text_edit.SCANNED if one.scan else text_edit.NOT_THERE
            reason = self._whole(one, spans) if spans else unread
            if reason is None:
                self.done += len(spans)
                self.missed += [text_edit.CROWDED] * max(0, len(there) - len(spans))
                continue
            for hit in reversed(there):
                self._in_its_line(hit, reason)

    def _new(self, match: str) -> str:
        order = self.order
        return as_found(match, order.wanted, order.query, order.options.exact)

    def _written(self, text: str, spans) -> str:
        for start, stop in reversed(spans):
            text = text[:start] + self._new(text[start:stop]) + text[stop:]
        return text

    def _whole(self, one, spans) -> str | None:
        """Write the paragraph again. Why it cannot be done, or None."""
        part = paragraphs.edit_paragraph(one, self._written(one.text, spans))
        return self._try(part) if part is not None else None

    def _in_its_line(self, hit: SearchHit, reason: str) -> None:
        if len(hit.rects) == 1:
            new = self._new(hit.match)
            part = text_edit.change_text(self.at, hit.rects, hit.match, new)
            said = self._try(part)
            if said is None:
                self.done += 1
                return
            reason = reason or said
        self.missed.append(reason or text_edit.NOT_ONE_LINE)

    def _in_text_boxes(self, hits: list[SearchHit]) -> list[SearchHit]:
        """The text boxes put with this program. Returns the hits of the page
        itself."""
        rest = list(hits)
        for note in notes.page_notes(self.doc, self.at):
            if note.kind != notes.TEXT_BOX:
                continue
            inside = [hit for hit in rest if _within(hit, note.rect)]
            spans = spans_of(note.text, self.order.query, self.order.options)
            if not inside or not spans:
                continue
            if not note.ours or note.foreign is not None:
                continue  # it is not read by the search: what is there is of the page
            if self.order.only is not None:
                every = find_in_page(
                    read_page_text(self.doc[self.at]), self.order.query, self.order.options
                )
                every = [hit for hit in every if _within(hit, note.rect)]
                spans = [
                    span
                    for span, hit in zip(spans, every, strict=False)
                    if _same_place(hit.rects, inside[0].rects)
                ]
            rest = [hit for hit in rest if hit not in inside]
            text = self._written(note.text, spans)
            if not text.strip():
                part = notes.Remove(note.order())
            else:
                part = notes.changed(note, text=text)
            why = self._try(part)
            if why is None:
                self.done += len(spans)
            else:
                self.missed += [why] * len(inside)
        return rest

    def _try(self, part: Command) -> str | None:
        """Do it, and keep it if it comes out well. Why not, or None."""
        import pymupdf

        begun = False
        look = ""
        try:
            # Working it out fails before anything is touched; writing it, not.
            if isinstance(part, paragraphs.EditParagraph) and not part.scan:
                change = paragraphs._Change(self.doc, part)
                begun, look = True, change.look
                change.carry_out()
            elif isinstance(part, text_edit.ChangeText):
                plan = text_edit._plan(self.doc, self.at, part.boxes, part.old, part.text)
                begun, look = True, plan.look
                text_edit._carry_out(self.doc, plan)
            elif isinstance(part, paragraphs.EditParagraph):  # on a scanned page
                part.prepared(self.doc).apply(self.doc)  # (with its copy to go back)
            else:
                part.apply(self.doc)  # all or nothing by itself
        except Exception as error:  # PyMuPDF raises several unrelated error types
            if begun and self.kept is None:
                raise _HalfDone from error
            if begun:  # the page again, with what did come out well
                self.doc.close()
                self.doc = pymupdf.open("pdf", self.kept)
                for done in self.parts:
                    _on_page(done, 0).apply(self.doc)
            said = str(error)
            return ":".join(said.split(":")[:2]) if said.startswith("text_edit:") else "text_edit:"
        self.look = self.look or look
        self.parts.append(_on_page(part, self.number))
        return None


def _on_page(part: Command, page: int) -> Command:
    if isinstance(part, notes.Replace):
        return notes.Replace(_on_page(part.old, page), _on_page(part.new, page))
    if isinstance(part, notes.Remove):
        return notes.Remove(_on_page(part.order, page))
    return replace(part, page=page)


def _middle(hit: SearchHit) -> tuple[float, float]:
    x0, y0, x1, y1 = hit.rects[0]
    return (x0 + x1) / 2, (y0 + y1) / 2


def _within(hit: SearchHit, box: Box) -> bool:
    x, y = _middle(hit)
    return box[0] - NEAR <= x <= box[2] + NEAR and box[1] - NEAR <= y <= box[3] + NEAR


def _paragraph_of(hit: SearchHit, found: list) -> int | None:
    """Which paragraph it is in: the smallest, if there are several."""
    those = [at for at, one in enumerate(found) if _within(hit, one.box)]
    area = lambda at: (  # noqa: E731
        (found[at].box[2] - found[at].box[0]) * (found[at].box[3] - found[at].box[1])
    )
    return min(those, key=area) if those else None


def reason_said(why: str) -> str:
    """Why a place stays as it was, in a sentence."""
    if why == ACROSS:
        return tr("Empieza en una página y acaba en la siguiente.")
    if why == text_edit.SCANNED:
        return tr("Es una foto y ahí no se lee bien: cámbialo a mano con «Editar texto».")
    if why in (paragraphs.NO_ROOM, text_edit.TOO_LONG):
        return tr("El texto nuevo no cabe ahí.")
    if why == text_edit.NO_LETTER:
        return tr("Alguna letra no está en ninguna fuente del ordenador.")
    return tr("Cámbialo a mano con «Editar texto».")


def missed_by_reason(missed) -> list[tuple[str, int, list[int]]]:
    """(why, how many, on which pages), the most usual first."""
    counted = Counter(why for _page, why in missed)
    return [
        (why, count, sorted({page for page, reason in missed if reason == why}))
        for why, count in counted.most_common()
    ]
