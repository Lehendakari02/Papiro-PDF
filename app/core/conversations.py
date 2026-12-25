"""The notes of other people and the answers to them (task H.15).

In a PDF an answer is one more note that says which annotation it answers
(``/IRT``): Adobe Reader, Edge and others show it under that one. They are
read here as a conversation: the note (or the comment of a mark), and then
its answers, each with who wrote it and when.

What another program wrote is changed in its place, only its words: it
stays the same annotation, with its look, its place and its answers. An
answer is hidden on the page, as Adobe writes them, so that no program draws
a second icon over the first one: it is seen in the conversation.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.core import foreign
from app.core.commands import NAME_PREFIX, CommandError, new_name, register_reader

AUTHOR_SETTING = "notas/nombre"  # the name the answers are signed with
MAX_AUTHOR = 80
# Hidden (seen in the conversation, not on the page), printed as such, and
# never turned nor made larger with the page.
REPLY_FLAGS = 2 | 4 | 8 | 16

Value = tuple[str, str]  # a value of an object, as PyMuPDF reads it: kind, text
NOTHING: Value = ("null", "null")


@dataclass(frozen=True)
class Message:
    """A note, the comment of a mark or an answer to one of them."""

    xref: int
    subtype: str
    name: str  # its own name ("" if it has none)
    author: str
    when: str  # "2026-12-25T10:30" in the time of this computer, or ""
    text: str
    # As written, to put it back exactly when a change is undone.
    rich: Value = NOTHING  # the same words with letters and colours
    modified: Value = NOTHING
    family: tuple[int, ...] = ()  # itself, its pop-up and the answers to it

    @property
    def ours(self) -> bool:
        return self.name.startswith(NAME_PREFIX)


# ---- dates ---------------------------------------------------------------------

_DATE = re.compile(
    r"(?:D:)?(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?(\d\d)?(?:([+\-Zz])(\d\d)?'?(\d\d)?)?"
)


def read_date(written: str) -> str:
    """A date of a PDF in the time of this computer, to the minute ("" if it
    cannot be read)."""
    match = _DATE.match((written or "").strip())
    if match is None:
        return ""
    year, month, day, hour, minute, second = (
        int(part) if part else default
        for part, default in zip(match.groups()[:6], (1, 1, 1, 0, 0, 0), strict=True)
    )
    try:
        moment = datetime(year, month, day, hour, minute, min(second, 59))
        sign = match.group(7)
        if sign:
            away = timedelta(hours=int(match.group(8) or 0), minutes=int(match.group(9) or 0))
            zone = timezone(-away if sign == "-" else away)
            moment = moment.replace(tzinfo=zone).astimezone().replace(tzinfo=None)
        return moment.strftime("%Y-%m-%dT%H:%M")
    except (ValueError, OverflowError, OSError):
        return ""


def date_now() -> str:
    """This moment as a PDF writes it: «D:20261225103000+01'00'»."""
    now = datetime.now().astimezone()
    zone = now.strftime("%z") or "+0000"
    return now.strftime("D:%Y%m%d%H%M%S") + f"{zone[:3]}'{zone[3:5]}'"


# ---- reading ---------------------------------------------------------------------


def _string(doc, xref: int, key: str) -> str:
    kind, value = doc.xref_get_key(xref, key)
    return value if kind == "string" else ""


def answered_by(doc, xref: int) -> int | None:
    """The annotation that this one answers (None: it is not an answer).
    Annotations made in a group (``/RT /Group``) are not answers."""
    kind, value = doc.xref_get_key(xref, "IRT")
    if kind != "xref" or doc.xref_get_key(xref, "RT") == ("name", "/Group"):
        return None
    return int(value.split()[0])


def _message(doc, xref: int, families=None) -> Message:
    return Message(
        xref,
        foreign._subtype(doc, xref),
        _string(doc, xref, "NM"),
        _string(doc, xref, "T").strip(),
        read_date(_string(doc, xref, "M") or _string(doc, xref, "CreationDate")),
        _string(doc, xref, "Contents").replace("\r\n", "\n").replace("\r", "\n"),
        doc.xref_get_key(xref, "RC"),
        doc.xref_get_key(xref, "M"),
        foreign._family_of(doc, xref, families) if families is not None else (xref,),
    )


def conversation_of(doc, xref: int, families) -> tuple[Message, ...]:
    """An annotation and the answers to it (and to those), the oldest first.
    What Adobe keeps as an answer but nobody wrote («Accepted», «Marked») is
    left out."""
    found = []
    waiting = list(families.replies.get(xref, ()))
    seen = {xref}
    for member in waiting:  # it grows: an answer may have answers of its own
        if member in seen or answered_by(doc, member) is None:
            continue
        seen.add(member)
        waiting.extend(families.replies.get(member, ()))
        if doc.xref_get_key(member, "StateModel")[0] == "null":
            message = _message(doc, member, families)
            if message.text.strip():
                found.append(message)
    found.sort(key=lambda message: message.when)  # those without a date, first
    return (_message(doc, xref, families), *found)


def is_an_answer(doc, xref: int, families) -> bool:
    """Whether it answers another annotation of its page (and so it is seen
    in that one's conversation, not by itself)."""
    answered = answered_by(doc, xref)
    return answered is not None and answered != xref and answered in families.listed


def as_text(thread: tuple[Message, ...]) -> str:
    """The answers, to be added to what a list or a summary says of a note."""
    return "".join(
        f" ↳ {message.author}: {message.text}" if message.author else f" ↳ {message.text}"
        for message in thread[1:]
    )


# ---- changing ----------------------------------------------------------------------


def _find(doc, page: int, xref: int, subtype: str, name: str, text: str) -> int:
    """The annotation on its page now. Its number is another one when the page
    was put back from a copy: then it is the one with its name and its words."""
    if not 0 <= page < doc.page_count:
        raise CommandError(f"no page {page}")
    listed = [number for number, _ in foreign._annotations(doc, page)[0]]
    same = [number for number in listed if foreign._subtype(doc, number) == subtype]
    # Changes are done and undone in order: here it says what it said then.
    alike = [number for number in same if _message(doc, number).text == text]
    for found in (
        [number for number in alike if number == xref],
        [number for number in alike if name and _string(doc, number, "NM") == name],
        alike,
    ):
        if found:
            return found[0]
    raise CommandError("that note is not on its page")


def _set(doc, xref: int, key: str, value: Value) -> None:
    import pymupdf

    kind, text = value
    doc.xref_set_key(xref, key, pymupdf.get_pdf_str(text) if kind == "string" else text)


@dataclass(frozen=True)
class EditMessage:
    """Other words for a note, a comment or an answer, in its place."""

    page: int
    xref: int
    subtype: str
    name: str
    old: str
    new: str
    modified: str  # when, as a PDF writes it
    old_rich: Value = NOTHING
    old_modified: Value = NOTHING

    def pages(self) -> list[int]:
        return [self.page]

    def apply(self, doc) -> list[int]:
        # The words with letters and colours would say the old ones: they go.
        return self._write(doc, self.old, self.new, NOTHING, ("string", self.modified))

    def undo(self, doc) -> list[int]:
        return self._write(doc, self.new, self.old, self.old_rich, self.old_modified)

    def _write(self, doc, now: str, wanted: str, rich: Value, modified: Value) -> list[int]:
        xref = _find(doc, self.page, self.xref, self.subtype, self.name, now)
        try:
            _set(doc, xref, "Contents", ("string", wanted))
            _set(doc, xref, "RC", rich)
            _set(doc, xref, "M", modified)
        except Exception as error:  # PyMuPDF raises several unrelated error types
            raise CommandError(f"cannot change the note: {error}") from error
        return self.pages()

    def to_dict(self) -> dict:
        return {
            "what": "edit_message",
            "page": self.page,
            "xref": self.xref,
            "subtype": self.subtype,
            "name": self.name,
            "old": self.old,
            "new": self.new,
            "modified": self.modified,
            "old_rich": list(self.old_rich),
            "old_modified": list(self.old_modified),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EditMessage":
        texts = (str(data[key]) for key in ("subtype", "name", "old", "new", "modified"))
        rich, modified = (
            (str(data[key][0]), str(data[key][1])) for key in ("old_rich", "old_modified")
        )
        return cls(int(data["page"]), int(data["xref"]), *texts, rich, modified)


@dataclass(frozen=True)
class AddReply:
    """An answer to an annotation of a page, as Adobe writes them."""

    page: int
    xref: int  # the annotation answered, and how to find it again
    subtype: str
    to: str
    said: str
    text: str
    author: str
    when: str  # as a PDF writes it
    name: str

    def pages(self) -> list[int]:
        return [self.page]

    def apply(self, doc) -> list[int]:
        import pymupdf

        listed, holder = foreign._annotations(doc, self.page)
        if any(_string(doc, xref, "NM") == self.name for xref, _ in listed):
            return self.pages()  # there already (changes recovered twice)
        answered = _find(doc, self.page, self.xref, self.subtype, self.to, self.said)
        try:
            written = pymupdf.get_pdf_str
            _kind, rect = doc.xref_get_key(answered, "Rect")
            xref = doc.get_new_xref()
            doc.update_object(
                xref,
                f"<</Type/Annot/Subtype/Text/Name/Comment/Rect {rect}"
                f"/P {doc.page_xref(self.page)} 0 R/IRT {answered} 0 R/RT/R/F {REPLY_FLAGS}"
                f"/C[1 0.82 0]/NM{written(self.name)}/Contents{written(self.text)}"
                f"/CreationDate{written(self.when)}/M{written(self.when)}"
                + (f"/T{written(self.author)}" if self.author else "")
                + ">>",
            )
            foreign._write(doc, self.page, [*listed, (xref, 0)], holder)
        except Exception as error:  # PyMuPDF raises several unrelated error types
            raise CommandError(f"cannot answer the note: {error}") from error
        return self.pages()

    def undo(self, doc) -> list[int]:
        if not 0 <= self.page < doc.page_count:
            raise CommandError(f"no page {self.page}")
        listed, holder = foreign._annotations(doc, self.page)
        rest = [entry for entry in listed if _string(doc, entry[0], "NM") != self.name]
        foreign._write(doc, self.page, rest, holder)
        return self.pages()

    def to_dict(self) -> dict:
        return {
            "what": "add_reply",
            "page": self.page,
            "xref": self.xref,
            "subtype": self.subtype,
            "to": self.to,
            "said": self.said,
            "text": self.text,
            "author": self.author,
            "when": self.when,
            "name": self.name,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AddReply":
        keys = ("subtype", "to", "said", "text", "author", "when", "name")
        return cls(int(data["page"]), int(data["xref"]), *(str(data[key]) for key in keys))


register_reader("edit_message", EditMessage.from_dict)
register_reader("add_reply", AddReply.from_dict)


def edited(page: int, message: Message, text: str) -> EditMessage:
    """The order that changes the words of a message."""
    return EditMessage(
        page,
        message.xref,
        message.subtype,
        message.name,
        message.text,
        text,
        date_now(),
        message.rich,
        message.modified,
    )


def reply(page: int, thread: tuple[Message, ...], text: str, author: str = "") -> AddReply:
    """The order that answers the note a conversation is about."""
    note = thread[0]
    return AddReply(
        page,
        note.xref,
        note.subtype,
        note.name,
        note.text,
        text,
        " ".join(author.split())[:MAX_AUTHOR],
        date_now(),
        new_name(),
    )


def answer_order(page: int, message: Message, rect) -> foreign.Foreign:
    """The order of an answer as it is, to take it away with ``notes.Remove``."""
    return foreign.Foreign(page, message.family, message.subtype, tuple(rect))
