"""«Guardar una copia sin anotaciones»: a copy of the document as it was
before one worked on it, to pass it on (a syllabus, a law, a contract).

The document does not change: a new file is written beside it. What goes:

- **One's own** marks, notes, texts, drawings, shapes, quick marks, links to
  other documents and bookmarks («Mis marcadores»): what this program put
  (annotations named ``lectorpdf-…``). Always.
- **What other programs put** (notes of Adobe, Edge…), only if asked.
- **One's handwritten signatures and picture stamps** (a seal, «Recibido»),
  only if asked: on a signed contract they are usually meant to stay.
- **Margins and sheets added** to write on, if asked (asked by default), so
  the pages are the size and number they were. A margin added before its
  room was written in the page (December 2026) cannot be taken away: the
  report counts those pages.

Never touched: form fields and what is filled in them, signature fields
(signatures with a certificate), the document's own links and index, pages
marked to be blacked out, the hidden text of recognised (OCR) pages.

The copy is written whole (never added at the end of the old file), so what
was taken away is really gone: nobody can get it back from the copy. That is
also why a signature with a certificate stops being valid in the copy (the
window says so). A protected document keeps its protection.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from app.core import bookmarks, doc_links, margins, page_numbers, sheets
from app.core.combine import CombineError, Source, _open
from app.core.commands import NAME_PREFIX
from app.core.protection import protection_apart, state_of

# Kinds of annotation never taken away here.
KEPT_TYPES = frozenset({"Widget", "Redact", "Popup"})


class CleanError(CombineError):
    """The copy cannot be written."""


@dataclass(frozen=True)
class Options:
    theirs: bool = False  # also the annotations other programs put
    pictures: bool = False  # also one's handwritten signatures and picture stamps
    additions: bool = True  # also the margins and sheets added

    def as_text(self) -> str:
        chosen = (self.theirs, self.pictures, self.additions)
        return ";".join("1" if value else "0" for value in chosen)

    @classmethod
    def from_text(cls, text: str | None) -> Options:
        try:
            theirs, pictures, additions = (text or "").split(";")
        except ValueError:
            return cls()
        return cls(theirs == "1", pictures == "1", additions == "1")


@dataclass(frozen=True)
class Findings:
    """What the document has (for the window). Counts of annotations."""

    own: int  # marks, notes, drawings, links… put with this program
    pictures: int  # one's signatures and picture stamps
    theirs: int  # put by other programs
    bookmarks: int  # one's bookmarks
    margins: int  # pages with margins added
    sheets: int  # sheets added
    signed: bool  # it has a signature with a certificate

    @property
    def anything(self) -> bool:
        found = (self.own, self.pictures, self.theirs, self.bookmarks, self.margins, self.sheets)
        return any(found)


@dataclass(frozen=True)
class Report:
    target: Path
    annotations: int  # annotations taken away (bookmarks not counted)
    bookmarks: int
    margins: int  # pages that got their size back
    margins_left: int  # pages whose margins could not be taken away
    sheets: int


# ---- what each annotation is -------------------------------------------------

OWN, PICTURE, THEIRS, KEEP = "own", "picture", "theirs", "keep"


def _kind(doc, xref: int) -> str:
    """What an annotation (its object number) is, for this copy."""
    kind, subtype = doc.xref_get_key(xref, "Subtype")
    subtype = subtype.lstrip("/") if kind == "name" else ""
    if not subtype or subtype in KEPT_TYPES:
        return KEEP
    if subtype == "Link":
        # One's links to other documents carry their name; the document's
        # own links (its index, web addresses) stay.
        return OWN if doc_links._string(doc, xref, doc_links.NAME_KEY) else KEEP
    kind, name = doc.xref_get_key(xref, "NM")
    if kind == "string" and name.startswith(NAME_PREFIX):
        return PICTURE if subtype == "Stamp" else OWN
    return THEIRS


def _ref(doc, xref: int, key: str) -> int:
    kind, value = doc.xref_get_key(xref, key)
    if kind != "xref":
        return 0
    try:
        return int(value.split()[0])
    except (ValueError, IndexError):
        return 0


def _page_kinds(doc, page) -> list[tuple[int, str]]:
    _where, _holder, items = doc_links._annots(doc, page)
    return [(xref, _kind(doc, xref)) for xref in items]


def _removed(options: Options) -> set[str]:
    chosen = {OWN}
    if options.theirs:
        chosen.add(THEIRS)
    if options.pictures:
        chosen.add(PICTURE)
    return chosen


def _take_away(doc, page, chosen: set[str]) -> int:
    """Take the chosen annotations off the page, with their pop-ups and the
    replies to them. Returns how many were taken (pop-ups not counted)."""
    where, holder, items = doc_links._annots(doc, page)
    if not items:
        return 0
    gone = {xref for xref in items if _kind(doc, xref) in chosen}
    if not gone:
        return 0
    count = len(gone)
    # Replies (/IRT) to what goes, and replies to those, go too.
    grew = True
    while grew:
        grew = False
        for xref in items:
            if xref not in gone and _ref(doc, xref, "IRT") in gone:
                gone.add(xref)
                count += 1
                grew = True
    for xref in list(gone):
        popup = _ref(doc, xref, "Popup")
        if popup:
            gone.add(popup)
    for xref in items:  # pop-ups that say whose they are
        if _ref(doc, xref, "Parent") in gone:
            gone.add(xref)
    doc_links._set_annots(doc, page, where, holder, [x for x in items if x not in gone])
    return count


def _remove_bookmarks(doc) -> int:
    group = bookmarks._group(doc, False)
    if not group:
        return 0
    count = len(bookmarks._children(doc, group))
    root = bookmarks._outlines(doc, False)
    rest = [item for item in bookmarks._children(doc, root) if item != group]
    bookmarks._link(doc, root, rest)
    if not rest:
        doc.xref_set_key(doc.pdf_catalog(), "Outlines", "null")
    return count


# ---- looking ------------------------------------------------------------------


def look(source: Source) -> Findings:
    """What ``source`` has, without changing anything."""
    from app.core.save_checks import has_signed_field

    doc = _open(source)
    try:
        counts = {OWN: 0, PICTURE: 0, THEIRS: 0, KEEP: 0}
        with_margins = added = 0
        for number in range(doc.page_count):
            page = doc[number]
            for _xref, kind in _page_kinds(doc, page):
                counts[kind] += 1
            if margins._names(doc, page):
                with_margins += 1
            if sheets.is_sheet(doc, number):
                added += 1
        group = bookmarks._group(doc, False)
        try:
            signed = doc.get_sigflags() > 0 and has_signed_field(doc)
        except Exception:  # PyMuPDF raises several unrelated error types
            signed = False
        return Findings(
            own=counts[OWN],
            pictures=counts[PICTURE],
            theirs=counts[THEIRS],
            bookmarks=len(bookmarks._children(doc, group)) if group else 0,
            margins=with_margins,
            sheets=added,
            signed=signed,
        )
    finally:
        doc.close()


# ---- the copy -------------------------------------------------------------------


def clean(source: Source, target: Path, options: Options | None = None) -> Report:
    """Write at ``target`` a copy of ``source`` without what ``options`` says."""
    import pymupdf

    options = options or Options()
    target = Path(target)
    if target.resolve() == Path(source.path).resolve():
        raise CleanError("the copy cannot go over the original")
    temporary = target.with_name(f".{target.name}.tmp")
    doc = _open(source)
    try:
        try:
            protection = state_of(source.path)
            chosen = _removed(options)
            taken = 0
            for number in range(doc.page_count):
                taken += _take_away(doc, doc[number], chosen)
            marks = _remove_bookmarks(doc)
            given_back = left = removed_sheets = 0
            if options.additions:
                for number in range(doc.page_count):
                    page = doc[number]
                    if margins._names(doc, page):
                        done, missing = margins.remove_all(doc, page)
                        given_back += 1 if done and not missing else 0
                        left += 1 if missing else 0
                added = [n for n in range(doc.page_count) if sheets.is_sheet(doc, n)]
                if added and len(added) < doc.page_count:  # never a document without pages
                    with page_numbers.going_with_pages(doc):
                        for number in reversed(added):
                            doc.delete_page(number)
                    removed_sheets = len(added)
            pages = doc.page_count
            keep = protection != "none"
            data = doc.tobytes(
                garbage=3,  # what was taken away is left out of the file
                deflate=True,
                use_objstms=0 if keep else 1,
                encryption=pymupdf.PDF_ENCRYPT_KEEP if keep else pymupdf.PDF_ENCRYPT_NONE,
            )
            temporary.write_bytes(data)
            if keep:
                protection_apart(temporary, source.password)
            with pymupdf.open(temporary, filetype="pdf") as written:
                if written.needs_pass and not (
                    source.password and written.authenticate(source.password)
                ):
                    raise CleanError("the copy does not open")
                if written.page_count != pages:
                    raise CleanError("the copy does not have the same pages")
            os.replace(temporary, target)
        except CombineError:
            raise
        except Exception as error:  # PyMuPDF raises several unrelated error types
            raise CleanError(f"{target.name} cannot be written: {error}") from error
        return Report(target, taken, marks, given_back, left, removed_sheets)
    finally:
        temporary.unlink(missing_ok=True)
        doc.close()


def clean_name(path: Path, word: str = "sin anotaciones") -> Path:
    """«Tema 6.pdf» → «Tema 6 (sin anotaciones).pdf», beside it."""
    return path.with_name(f"{path.stem} ({word}).pdf")
