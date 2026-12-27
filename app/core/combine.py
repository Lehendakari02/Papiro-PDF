"""Joining documents into one, cutting one into several, and taking some pages
out into a new document.

The originals are never touched: the result is always a new file, written
whole beside its place and then put there (nothing is left half written).
What is written on the pages (notes, marks, filled fields, links between
them) goes with them, and so does the outline: when joining, each document
becomes an entry with its own sections inside; when cutting, each part keeps
the sections of its pages. The pages keep the numbers the document gives them
(i, ii, iii…: ``page_numbers``), and what its author asks not to be done with
it (print, copy, change…) is asked in the new ones too (``Limits``).
"""

import os
import re
import secrets
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from app.core import page_numbers
from app.core.i18n import tr
from app.core.layers import open_as
from app.core.page_orders import copy_pages

EVERY = "cada"  # cut every so many pages
RANGES = "rangos"  # cut where the user says: "1-3, 4-10, 11-"
OUTLINE = "indice"  # cut at the main sections of the outline
SIZE = "tamaño"  # parts of so many megabytes at most (``split_size``)
WAYS = (EVERY, RANGES, OUTLINE, SIZE)

MAX_NAME = 80  # letters of a section title used in a file name


class CombineError(Exception):
    """A document cannot be read or the result cannot be written."""


class NeedsPassword(CombineError):
    """A document asks for a password and the right one was not given."""

    def __init__(self, path: Path) -> None:
        super().__init__(f"{path.name} asks for a password")
        self.path = path


class OverASource(CombineError):
    """The new document would go over one of the documents it is made from."""


@dataclass(frozen=True)
class Source:
    path: Path
    password: str | None = None
    # The layers as they are being seen, if not as the document opens
    # (``app.core.layers``): what comes out has what is seen.
    layers: tuple = ()


def _open(source: Source):
    import pymupdf

    try:
        doc = pymupdf.open(source.path, filetype="pdf")
    except Exception as error:  # PyMuPDF raises several unrelated error types
        raise CombineError(f"{source.path.name} cannot be read: {error}") from error
    if not doc.is_pdf:  # a picture or a web page with a PDF name (MuPDF opens it)
        doc.close()
        raise CombineError(f"{source.path.name} is not a PDF")
    if doc.needs_pass and not (source.password and doc.authenticate(source.password)):
        doc.close()
        raise NeedsPassword(source.path)
    if doc.page_count == 0:
        doc.close()
        raise CombineError(f"{source.path.name} has no pages")
    if source.layers:
        with suppress(Exception):  # never worth failing
            open_as(doc, source.layers)
    return doc


# ---- what the author does not let be done -----------------------------------


@dataclass(frozen=True)
class Limits:
    """What the author of a document asks not to be done with it (print, copy,
    change…), for the documents made from it.

    ``like``: the document whose protection they have, the very same, so that
    the author's password, which this program does not know, takes the limits
    off them too. Without it (documents of several authors, or one that no
    longer asks for its password) they have a protection of their own, with
    an author's password that nobody has."""

    permissions: int
    like: Source | None = None


def _every_permission() -> int:
    import pymupdf

    return (
        pymupdf.PDF_PERM_PRINT
        | pymupdf.PDF_PERM_PRINT_HQ
        | pymupdf.PDF_PERM_COPY
        | pymupdf.PDF_PERM_MODIFY
        | pymupdf.PDF_PERM_ANNOTATE
        | pymupdf.PDF_PERM_ASSEMBLE
        | pymupdf.PDF_PERM_FORM
    )


def limits_of(doc, source: Source, password: str | None = None) -> Limits | None:
    """The limits for what is made from ``doc``, which will ask for
    ``password``. None: its author lets everything be done, or it is the author
    who opened it and wants the new ones without a password."""
    import pymupdf

    if doc.xref_get_key(-1, "Encrypt")[0] == "null":
        return None
    every = _every_permission()
    if doc.permissions & every == every:
        return None
    permissions = doc.permissions
    # Asked of the file, not of ``doc``: the engine tries an empty password to
    # answer, and ``doc`` would read nonsense from there on.
    with pymupdf.open(source.path, filetype="pdf") as closed:
        if not closed.needs_pass or (password and password == source.password):
            return Limits(permissions, source)
        if source.password and closed.authenticate(source.password) & 4:
            return None
    return Limits(permissions)


def _joined_limits(found: list[Limits]) -> Limits | None:
    """All of them at once: what any of the authors does not want."""
    if not found:
        return None
    permissions = found[0].permissions
    for limits in found[1:]:
        permissions &= limits.permissions
    every = _every_permission()
    for limits in found:
        if limits.like is not None and limits.permissions & every == permissions & every:
            return limits
    return Limits(permissions)


def has_limits(source: Source) -> bool:
    """Whether what is made from this document keeps limits of its author."""
    try:
        doc = _open(source)
    except CombineError:
        return False
    with doc:
        return limits_of(doc, source, source.password) is not None


def _new_document(limits: Limits | None = None):
    """An empty document to put pages in, with the protection of the one they
    come from if it has to be kept (nothing else of that one)."""
    import pymupdf

    if limits is None or limits.like is None:
        return pymupdf.open()
    doc = _open(Source(limits.like.path, limits.like.password))
    try:
        # The engine keeps the protection of a file, but cannot give it to
        # another: so it is the same document, left without anything.
        nothing = doc.get_new_xref()
        doc.update_object(nothing, "<</Type/Pages/Kids[]/Count 0>>")
        doc.update_object(doc.pdf_catalog(), f"<</Type/Catalog/Pages {nothing} 0 R>>")
        doc.xref_set_key(-1, "Info", "null")
        if doc.page_count != 0:
            raise CombineError("the protection cannot be kept")
    except Exception:
        doc.close()
        raise
    return doc


def _save(doc, target: Path, password: str | None = None, limits: Limits | None = None) -> None:
    """Each copied page brings its own copy of the letters and the pictures it
    shares with the others: with ``garbage=4`` they are kept once (39 pages of
    the BOE went from 330 KB to 2,3 MB without it). With ``password``, the
    file asks for it to be opened, as those of «Contraseña». With ``limits``
    (those ``doc`` was made with), it has them."""
    if not password and limits is None:
        doc.save(target, garbage=4, deflate=True, deflate_fonts=True, use_objstms=1)
        return
    import pymupdf

    from app.core.protection import protection_apart

    if limits is not None and limits.like is not None:
        how = {"encryption": pymupdf.PDF_ENCRYPT_KEEP}
    else:
        how = {
            "encryption": pymupdf.PDF_ENCRYPT_AES_256,
            "owner_pw": password if limits is None else secrets.token_urlsafe(24),
            "user_pw": password or "",
            "permissions": -1 if limits is None else limits.permissions,
        }
    doc.save(target, garbage=4, deflate=True, deflate_fonts=True, **how)
    protection_apart(target, password)  # so that it can be signed afterwards


def _write(doc, target: Path, password: str | None = None, limits: Limits | None = None) -> None:
    """Write the whole file beside its place, then put it there."""
    target = Path(target)
    temporary = target.with_name(f".{target.name}.tmp")
    try:
        _save(doc, temporary, password, limits)
        os.replace(temporary, target)
    except Exception as error:
        temporary.unlink(missing_ok=True)
        raise CombineError(f"{target.name} cannot be written: {error}") from error


def free_name(target: Path) -> Path:
    """``target``, or «name (2).pdf», «name (3).pdf»… if it is taken."""
    target = Path(target)
    number = 2
    found = target
    while found.exists():
        found = target.with_name(f"{target.stem} ({number}){target.suffix}")
        number += 1
    return found


# ---- outline -------------------------------------------------------------


def _clean_outline(entries: list[list]) -> list[list]:
    """An outline PyMuPDF accepts: it starts at level 1 and never jumps
    more than one level down."""
    clean = []
    last = 0
    for level, title, page, *rest in entries:
        level = max(1, min(level, last + 1))
        clean.append([level, title, page, *rest])
        last = level
    return clean


def _outline_of(doc, pages: list[int]) -> list[list]:
    """The entries of the outline of ``doc`` that point to ``pages``, with the
    page numbers they have in a document made of those pages (from 1)."""
    place = {page: index for index, page in enumerate(pages)}
    found = []
    for level, title, page, *_rest in doc.get_toc(simple=True):
        if page - 1 in place:
            found.append([level, title, place[page - 1] + 1])
    if not found:
        return []
    top = min(entry[0] for entry in found)
    return [[level - top + 1, title, page] for level, title, page in found]


# ---- joining ---------------------------------------------------------------


def merge(
    sources: list[Source],
    target: Path,
    titles: list[str] | None = None,
    pages: list[list[int] | None] | None = None,
    password: str | None = None,
    progress: Callable[[int, int], object] | None = None,
) -> int:
    """Join the documents, in that order, into ``target``. Returns how many
    pages it has. Each document is an entry of the outline (``titles``, or the
    name of its file), with its own sections inside. ``pages``: for each
    document, which ones go (from 0; None: all). With ``password``, the new
    document asks for it. ``progress(done, total)`` counts documents."""
    if not sources:
        raise CombineError("no documents to join")
    _not_over(target, sources)
    found = []
    for source in sources:
        with _open(source) as doc:
            limits = limits_of(doc, source, password)
        found += [limits] if limits is not None else []
    limits = _joined_limits(found)
    if password and limits is not None and password != getattr(limits.like, "password", None):
        limits = Limits(limits.permissions)  # with this password, not as that document opens
    result = _new_document(limits)
    outline: list[list] = []
    numbers: list[tuple[int, list | None]] = []  # those of the pages of each document
    try:
        for index, source in enumerate(sources):
            if progress is not None:
                progress(index, len(sources) + 1)
            doc = _open(source)
            with doc:
                start = result.page_count
                chosen = pages[index] if pages and index < len(pages) else None
                chosen = list(range(doc.page_count)) if chosen is None else list(chosen)
                if not chosen or min(chosen) < 0 or max(chosen) >= doc.page_count:
                    raise CombineError(f"{source.path.name} does not have those pages")
                try:
                    copy_pages(doc, result, chosen)
                except Exception as error:
                    raise CombineError(f"{source.path.name} cannot be joined: {error}") from error
                numbers.append((len(chosen), page_numbers.of_pages(doc, chosen)))
                title = titles[index] if titles and index < len(titles) else source.path.stem
                outline.append([1, title, start + 1])
                for level, name, page in _outline_of(doc, chosen):
                    outline.append([level + 1, name, start + page])
        with suppress(Exception):  # an outline that cannot be made is not worth failing
            result.set_toc(_clean_outline(outline))
        page_numbers.write(result, page_numbers.joined(numbers))
        if progress is not None:
            progress(len(sources), len(sources) + 1)
        _write(result, target, password, limits)
        return result.page_count
    finally:
        result.close()


# ---- cutting ---------------------------------------------------------------


def parse_ranges(text: str, count: int) -> list[list[int]]:
    """The parts the user wrote ("1-3, 5, 7-", counting from 1), as lists of
    pages counting from 0. Each part separated by a comma is one part.
    Raises ``ValueError`` saying what is wrong."""
    parts = []
    pieces = [piece.strip() for piece in re.split(r"[,;]", text) if piece.strip()]
    if not pieces:
        raise ValueError("empty")
    for piece in pieces:
        match = re.fullmatch(r"(\d*)\s*[-–]\s*(\d*)|(\d+)", piece)
        if not match:
            raise ValueError(piece)
        if match.group(3):
            first = last = int(match.group(3))
        else:
            if not match.group(1) and not match.group(2):
                raise ValueError(piece)
            first = int(match.group(1)) if match.group(1) else 1
            last = int(match.group(2)) if match.group(2) else count
        if not 1 <= first <= last <= count:
            raise ValueError(piece)
        parts.append(list(range(first - 1, last)))
    return parts


def every(count: int, size: int) -> list[list[int]]:
    """Parts of ``size`` pages (the last one may be shorter)."""
    size = max(1, int(size))
    return [list(range(start, min(start + size, count))) for start in range(0, count, size)]


def outline_parts(path: Path, password: str | None = None) -> list[tuple[str, list[int]]]:
    """The main sections of the outline, each with its pages. When the outline
    has a single entry on top (the title of a law), the sections are those
    inside it. Pages before the first section join it; sections that start on
    the same page go together. Empty if there are not two sections."""
    doc = _open(Source(Path(path), password))
    with doc:
        count = doc.page_count
        outline = [
            (level, title.strip(), page - 1)
            for level, title, page in doc.get_toc(simple=True)
            if 1 <= page <= count
        ]
    for depth in sorted({level for level, _title, _page in outline}):
        starts: list[tuple[str, int]] = []
        for level, title, page in outline:
            if level != depth:
                continue
            if starts and starts[-1][1] >= page:
                continue  # on the same page as the one before: one part
            starts.append((title, page))
        if len(starts) >= 2:
            break
    else:
        return []
    parts = []
    for index, (title, first) in enumerate(starts):
        first = 0 if index == 0 else first
        last = starts[index + 1][1] if index + 1 < len(starts) else count
        parts.append((title, list(range(first, last))))
    return parts


def safe_name(text: str) -> str:
    """A piece of a file name Windows accepts."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:MAX_NAME].strip(" .")


def part_names(stem: str, count: int, titles: list[str] | None = None) -> list[str]:
    """«name - parte 1.pdf» (numbered with as many figures as needed), or
    «name - 1 Título.pdf» with the titles of the sections."""
    width = len(str(count))
    names = []
    for index in range(count):
        number = str(index + 1).zfill(width)
        title = safe_name(titles[index]) if titles and index < len(titles) else ""
        names.append(
            f"{stem} - {number} {title}.pdf"
            if title
            else tr("{0} - parte {1}.pdf").format(stem, number)
        )
    return names


def _not_over(target: Path, sources: list[Source]) -> None:
    for source in sources:
        try:
            same = Path(target).resolve() == Path(source.path).resolve()
        except OSError:
            same = False
        if same:
            raise OverASource(f"{Path(target).name} is one of the documents used")


def _pages_apart(doc, pages: list[int], limits: Limits | None = None):
    """Those pages of ``doc``, in a new document in memory, with their links,
    their numbers and their part of the outline."""
    part = _new_document(limits)
    try:
        copy_pages(doc, part, pages)
        with suppress(Exception):
            part.set_toc(_clean_outline(_outline_of(doc, pages)))
        page_numbers.carry(doc, part, pages)
    except Exception:
        part.close()
        raise
    return part


def split(
    source: Source,
    parts: list[list[int]],
    folder: Path,
    names: list[str],
    overwrite: bool = False,
    password: str | None = None,
    progress: Callable[[int, int], object] | None = None,
) -> list[Path]:
    """One new document for each part, in ``folder``, with those names (a name
    already taken gets a number, unless ``overwrite``). Returns the files made.
    With ``password``, they ask for it. If one cannot be made, or this is
    stopped, none is left. ``progress(done, total)`` counts parts."""
    folder = Path(folder)
    for name in names:
        _not_over(folder / name, [source])
    written: list[tuple[Path, str]] = []
    doc = _open(source)
    try:
        limits = limits_of(doc, source, password)
        for index, (pages, name) in enumerate(zip(parts, names, strict=True)):
            if progress is not None:
                progress(index, len(parts))
            if not pages or min(pages) < 0 or max(pages) >= doc.page_count:
                raise CombineError("a part with pages that are not in the document")
            # «.name.pdf.tmp»: what ``FileWork.stop`` takes away if it is cancelled.
            temporary = folder / f".{name}.tmp"
            written.append((temporary, name))
            try:
                part = _pages_apart(doc, pages, limits)
                try:
                    _save(part, temporary, password, limits)
                finally:
                    part.close()
            except Exception as error:
                raise CombineError(f"{name} cannot be made: {error}") from error
        made = []
        for temporary, name in written:
            target = folder / name if overwrite else free_name(folder / name)
            try:
                os.replace(temporary, target)
            except OSError as error:
                for path in made if not overwrite else ():
                    path.unlink(missing_ok=True)
                raise CombineError(f"{name} cannot be written: {error}") from error
            made.append(target)
        return made
    finally:
        doc.close()
        for temporary, _name in written:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)


def extract(source: Source, pages: list[int], target: Path, password: str | None = None) -> Path:
    """A new document with those pages, in that order (``target`` is
    replaced if it exists: the user chose it)."""
    target = Path(target)
    return split(source, [list(pages)], target.parent, [target.name], True, password)[0]
