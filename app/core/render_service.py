"""Draws PDF pages (and searches them) in a separate process, so the window never freezes.

Why a separate process and not a thread: the PDF engine does not let other
Python code run while it draws a page (it holds Python's global lock). Measured
in task 0.6, a scanned page takes 30 to 150 ms to draw; from a thread, the
window would stall for that long on every page while scrolling. In another
process the window keeps moving and the page appears when it is ready.

A second benefit: if a damaged PDF makes the engine crash, only the helper
process dies. The program stays open and starts a new helper.

How it talks: the window sends the list of pages it wants, most urgent first.
A new list replaces the old one, so pages scrolled past are never drawn.
"""

import atexit
import contextlib
import multiprocessing
import multiprocessing.connection
import os
import sys
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection
from pathlib import Path
from weakref import WeakSet

from app.core import attachments, computer, layers, page_numbers
from app.core.annotation_list import Entry, document_entries
from app.core.blank_pages import blank_pages
from app.core.bookmarks import changes_outline
from app.core.commands import (
    DEFAULT_COLORS,
    Color,
    Command,
    CommandError,
    Together,
    markup_for_selection,
)
from app.core.crop import crop_boxes
from app.core.doc_links import page_doc_links
from app.core.drawing import PageDrawing, page_drawings
from app.core.forms import page_fields, sign_places, without_sign_flags
from app.core.journal import write_seal
from app.core.measures import page_scales
from app.core.notes import PageNote, box_marks_for_selection, page_notes
from app.core.ocr import looks_recognised, looks_scanned, page_picture
from app.core.outline import OutlineEntry, read_outline
from app.core.page_images import page_images
from app.core.page_links import page_links
from app.core.page_orders import kept_pages
from app.core.page_shapes import page_shapes
from app.core.personal_data import page_data
from app.core.places import Place, PlaceSearch, Wanted
from app.core.plan_lines import PlanLines, plan_lines
from app.core.properties import read_properties
from app.core.saving import FAILED as SAVE_FAILED
from app.core.saving import SaveError, put_in_place, write_copy, written_again_from
from app.core.search import (
    DEFAULT_OPTIONS,
    PageText,
    SearchHit,
    SearchOptions,
    find_across_pages,
    find_in_page,
    read_page_text,
)
from app.core.selection import selected_text
from app.core.versions import VersionError, Versions

# A page that takes longer than this, or with so many bytes of drawing, is
# drawn in strips, so that it can be left halfway.
SLOW_PAGE_S = 0.25
HEAVY_CONTENT_BYTES = 200_000
STRIPS = 12
# Never draw absurdly large images, whatever is asked (protects memory).
MAX_PIXELS_PER_PAGE = 60_000_000
# If the helper dies this many times with the same document, the document is
# the cause: stop restarting it and report the document as unreadable.
MAX_CRASHES_PER_DOCUMENT = 3
GOOD_PAGES_TO_FORGET_CRASHES = 3
TEST_CRASH_PAGES = "PAPIRO_PDF_TEST_CRASH_PAGES"
# A search stops after this many results ("a" in a long book has 100 000).
MAX_SEARCH_HITS = 5000
# Pages whose letters are kept ready, so the next search is much faster.
MAX_PAGE_TEXT_BYTES = 96 * 1024 * 1024  # letters of pages kept to search again faster


@dataclass(frozen=True)
class RenderRequest:
    """One page to draw. ``zoom`` is pixels per point (1.0 = 72 dpi)."""

    page: int
    zoom: float
    rotation: int = 0  # extra quarter turns for viewing: 0, 90, 180 or 270
    # False: the page without what was put on it (marks, notes, drawings).
    # A tuple of names: with everything but those (a text being changed).
    annotations: bool | tuple[str, ...] = True
    # Only a piece of the page (a "tile", for high zoom): (left, top, right,
    # bottom) in pixels of the whole picture the page would be at this zoom.
    tile: tuple[int, int, int, int] | None = None


@dataclass(frozen=True)
class RenderedPage:
    """A drawn page: plain RGB pixels, three bytes per pixel, row after row."""

    page: int
    zoom: float
    width: int
    height: int
    stride: int
    samples: bytes
    seconds: float
    rotation: int = 0
    annotations: bool | tuple[str, ...] = True  # as asked in the RenderRequest
    # For a piece of the page: the tile asked for and where the picture really
    # starts, in pixels of the whole page (it may be a pixel bigger than asked).
    tile: tuple[int, int, int, int] | None = None
    left: int = 0
    top: int = 0


def page_pixels(doc_page, zoom: float, rotation: int = 0) -> tuple[int, int]:
    """How big the picture of a whole page is at this zoom, in pixels."""
    import pymupdf

    box = (doc_page.rect * pymupdf.Matrix(zoom, zoom).prerotate(rotation % 360)).irect
    return box.width, box.height


def _clean_pixmap(page, matrix, clip=None):
    """The picture of a page without its annotations.

    What the document itself has stays: its text and pictures and also its
    form fields with what was written in them (and the look of a signature),
    which the PDF keeps next to the annotations.
    """
    import pymupdf
    from pymupdf import mupdf

    inner, still = page.this, mupdf.FzMatrix()
    drawn = mupdf.fz_new_display_list(mupdf.fz_bound_page(inner))
    device = mupdf.fz_new_list_device(drawn)
    mupdf.fz_run_page_contents(inner, device, still, mupdf.FzCookie())
    mupdf.fz_run_page_widgets(inner, device, still, mupdf.FzCookie())
    mupdf.fz_close_device(device)
    return pymupdf.DisplayList(drawn).get_pixmap(matrix=matrix, alpha=False, clip=clip)


@contextlib.contextmanager
def _hidden(doc, page, names: tuple[str, ...]):
    """Some annotations of a page left out of its picture for a moment (the
    text being changed, so that only its editor shows it). Nothing of the
    document changes: each one gets back its own flags."""
    from app.core.commands import find_annotation

    kept = []
    for name in names:
        annotation = find_annotation(page, name)
        if annotation is None:
            continue
        xref = annotation.xref
        flags = doc.xref_get_key(xref, "F")
        number = int(flags[1]) if flags[0] == "int" else 0
        kept.append((xref, flags))
        doc.xref_set_key(xref, "F", str(number | HIDDEN_FLAG))
    try:
        yield
    finally:
        for xref, flags in kept:
            doc.xref_set_key(xref, "F", flags[1] if flags[0] == "int" else "null")


HIDDEN_FLAG = 2  # the "Hidden" flag of an annotation in the PDF standard


def render_page(
    doc,
    page_index: int,
    zoom: float,
    rotation: int = 0,
    annotations: bool | tuple[str, ...] = True,
    tile: tuple[int, int, int, int] | None = None,
) -> RenderedPage:
    """Draw one page of an open PyMuPDF document.

    ``rotation`` turns the picture clockwise for viewing; the file is not changed.
    Without ``annotations`` the page is drawn clean: marks, notes and drawings
    are left out (they stay in the document). With a tuple of names, only
    those are left out.

    With ``tile`` only that piece of the page is drawn, at the zoom asked (the
    limit of pixels is for a whole page, not for a piece): that is how a page
    is seen very close without drawing all of it.
    """
    import pymupdf

    started = time.perf_counter()
    page = doc[page_index]
    pixels = page.rect.width * zoom * page.rect.height * zoom
    if pixels > MAX_PIXELS_PER_PAGE and tile is None:
        zoom *= (MAX_PIXELS_PER_PAGE / pixels) ** 0.5
    matrix = pymupdf.Matrix(zoom, zoom).prerotate(rotation % 360)
    clip = None
    whole = (page.rect * matrix).irect
    if tile is not None:
        left, top, right, bottom = tile
        piece = pymupdf.Rect(whole.x0 + left, whole.y0 + top, whole.x0 + right, whole.y0 + bottom)
        clip = (piece & pymupdf.Rect(whole)) * ~matrix
    with without_sign_flags(doc, page):
        if isinstance(annotations, tuple):
            with _hidden(doc, page, annotations):
                pixmap = page.get_pixmap(matrix=matrix, alpha=False, clip=clip)
        elif annotations:
            pixmap = page.get_pixmap(matrix=matrix, alpha=False, clip=clip)
        else:
            pixmap = _clean_pixmap(page, matrix, clip)
    return RenderedPage(
        page=page_index,
        zoom=zoom,
        width=pixmap.width,
        height=pixmap.height,
        stride=pixmap.stride,
        samples=pixmap.samples,
        seconds=time.perf_counter() - started,
        rotation=rotation % 360,
        annotations=annotations,
        tile=tile,
        left=pixmap.x - whole.x0 if tile is not None else 0,
        top=pixmap.y - whole.y0 if tile is not None else 0,
    )


def _looks_heavy(doc, page_index: int) -> bool:
    """Whether a page has so much drawn on it (a plan, a map) that it may take
    seconds. Only what the document says is read: nothing is drawn."""
    total = 0
    try:
        for xref in doc[page_index].get_contents():
            kind, value = doc.xref_get_key(xref, "Length")
            if kind == "xref":
                value = doc.xref_object(int(value.split()[0]))
            total += int(value)
    except Exception:
        return False
    return total > HEAVY_CONTENT_BYTES


def render_in_strips(
    doc, page_index: int, zoom: float, rotation: int, stop: Callable[[float], bool]
) -> RenderedPage | None:
    """As ``render_page``, from top to bottom and strip by strip. Between two
    of them, ``stop(part done)`` says whether to leave it (None is returned):
    the engine cannot be interrupted while it draws, and jumping to another
    page would otherwise wait for one that nobody looks at any more."""
    import pymupdf

    started = time.perf_counter()
    page = doc[page_index]
    pixels = page.rect.width * zoom * page.rect.height * zoom
    if pixels > MAX_PIXELS_PER_PAGE:
        zoom *= (MAX_PIXELS_PER_PAGE / pixels) ** 0.5
    matrix = pymupdf.Matrix(zoom, zoom).prerotate(rotation % 360)
    whole = (page.rect * matrix).irect
    with without_sign_flags(doc, page):
        drawn = page.get_displaylist()
    back = ~matrix
    pieces = []
    for number in range(STRIPS):
        top = whole.y0 + whole.height * number // STRIPS
        bottom = whole.y0 + whole.height * (number + 1) // STRIPS
        if bottom <= top:
            continue
        if number and stop(number / STRIPS):
            return None
        box = pymupdf.IRect(whole.x0, top, whole.x1, bottom)
        piece = drawn.get_pixmap(matrix=matrix, alpha=False, clip=pymupdf.Rect(box) * back)
        if piece.irect != box:  # rounded to other pixels: all of it at once
            return render_page(doc, page_index, zoom, rotation)
        pieces.append(piece.samples)
        stride = piece.stride
    return RenderedPage(
        page=page_index,
        zoom=zoom,
        width=whole.width,
        height=whole.height,
        stride=stride,
        samples=b"".join(pieces),
        seconds=time.perf_counter() - started,
        rotation=rotation % 360,
    )


def _no_longer_first(connection, waiting: deque, request: tuple | None, done: float) -> bool:
    """Whether the window wants something else before the page being drawn
    (``request`` None: a small picture, that any page goes before). What it
    says meanwhile goes to ``waiting``."""
    while connection.poll():
        waiting.append(connection.recv())
    latest = None
    for message in waiting:
        if message[0] in ("open", "close", "quit"):
            return True
        if message[0] == "want":
            latest = message[2]
    if latest is None:
        return False
    if request is None:
        return bool(latest)
    if request not in map(tuple, latest):
        return True
    return tuple(latest[0]) != request and done < 0.5


@dataclass
class _SearchJob:
    search_id: int
    query: str
    options: SearchOptions
    next_page: int = 0
    found: int = 0
    data: bool = False  # personal data (``app.core.personal_data``) and ``query``


def _page_text(doc, number: int, page_texts: dict[int, PageText]) -> PageText:
    """The letters of a page, read once and kept while they fit in memory."""
    text = page_texts.get(number)
    if text is None:
        used = sum(kept.size_in_bytes() for kept in page_texts.values())
        if used > MAX_PAGE_TEXT_BYTES:
            page_texts.clear()
        text = page_texts[number] = read_page_text(doc[number])
    return text


def _marks_for_selection(doc, page_texts, kind, start, stop, color, opacity) -> Command:
    """The order that marks the text selected: on the page, and inside this
    program's text boxes (as one order if both, so one undo takes it away)."""

    def text_of(number: int) -> PageText:
        return _page_text(doc, number, page_texts)

    orders = [markup_for_selection(kind, start, stop, text_of, color, opacity)]
    orders += box_marks_for_selection(
        kind, start, stop, text_of, color or DEFAULT_COLORS[kind], doc
    )
    orders = [order for order in orders if order is not None]
    if not orders:
        raise CommandError("there is no text there")
    return orders[0] if len(orders) == 1 else Together(tuple(orders))


def _text_between(doc, start: tuple[int, int], stop: tuple[int, int], page_texts) -> str:
    """The text from one place of the document to another, each (page, caret)."""
    (first, first_caret), (last, last_caret) = start, stop
    pieces = []
    for number in range(max(first, 0), min(last, doc.page_count - 1) + 1):
        text = _page_text(doc, number, page_texts)
        begin = first_caret if number == first else 0
        end = last_caret if number == last else len(text)
        piece = selected_text(text, begin, end)
        if piece:
            pieces.append(piece)
    return "\n".join(pieces)


def _search_next_page(connection, token, doc, job: _SearchJob, page_texts) -> bool:
    """Search one page and send what was found. False when the search is over."""
    if job.next_page >= doc.page_count or job.found >= MAX_SEARCH_HITS:
        too_many = job.found >= MAX_SEARCH_HITS
        connection.send(("search_done", token, job.search_id, too_many))
        return False
    number = job.next_page
    job.next_page += 1
    try:
        text = _page_text(doc, number, page_texts)
        if job.data:
            following = (
                _page_text(doc, number + 1, page_texts) if number + 1 < doc.page_count else None
            )
            before = _page_text(doc, number - 1, page_texts) if number else None
            hits = page_data(job.query, text, number, following, before, doc[number])
        else:
            hits = find_in_page(text, job.query, job.options, number)
        if not job.data and number + 1 < doc.page_count:
            # A phrase that goes on to the next page.
            following = _page_text(doc, number + 1, page_texts)
            before = _page_text(doc, number - 1, page_texts) if number else None
            hits += find_across_pages(text, following, job.query, job.options, number, before)
    except Exception:
        hits = []  # a page that cannot be read has no results; the search goes on
    if hits:
        hits = hits[: MAX_SEARCH_HITS - job.found]
        job.found += len(hits)
        connection.send(("hits", token, job.search_id, hits))
    return True


def _place_next_page(connection, token, doc, job: tuple[int, PlaceSearch], page_texts) -> bool:
    """Look for a place on one more page. False (and the answer sent) when done."""
    place_id, looking = job
    if not looking.done:
        number = looking.next_page()
        try:
            text = _page_text(doc, number, page_texts) if number < doc.page_count else None
        except Exception:
            text = None  # a page that cannot be read: the others are looked at
        looking.take(text)
    if not looking.done:
        return True
    connection.send(("place_found", token, place_id, looking.answer))
    return False


class _SaveFailed(Exception):
    """Saving did not work; ``doc`` is the document to go on with."""

    def __init__(self, doc, error: SaveError) -> None:
        super().__init__(str(error))
        self.doc = doc
        self.error = error


def _same_file(first: str, second: str) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:  # the target does not exist yet
        return os.path.normcase(os.path.abspath(first)) == os.path.normcase(os.path.abspath(second))


# Up to this size the open document is read whole into memory (see _open_pdf);
# less in a computer with little memory.
IN_MEMORY_LIMIT = computer.at_most(512 * 1024 * 1024)


def _open_pdf(source):
    """Open a PDF from its bytes or from a file name.

    A file is read whole first. MuPDF otherwise keeps reading the file while
    the document is open, a piece at a time as pages are needed, and when
    another program rewrites the file meanwhile (the document is not locked)
    those pieces come from the new file: the letters of a page not read yet
    vanish. Read into memory, the document stays exactly as it was opened;
    saving over a file changed outside is then asked (``save_checks``).
    Only a huge file is still read from the disk, to spare the memory.
    """
    import pymupdf

    if isinstance(source, bytes):
        return pymupdf.open(stream=source, filetype="pdf")
    try:
        small = os.path.getsize(source) <= IN_MEMORY_LIMIT
    except OSError:
        small = False  # MuPDF gives the reason
    if small:
        with open(source, "rb") as file:
            return pymupdf.open(stream=file.read(), filetype="pdf")
    return pymupdf.open(source, filetype="pdf")


def _open_checked(source, password: str | None):
    """Open a PDF from a file name or from its bytes, with its password."""
    doc = _open_pdf(source)
    if not doc.is_pdf:  # a picture or a web page with a PDF name (MuPDF opens it)
        doc.close()
        raise ValueError("not a PDF")
    if doc.needs_pass and not (password and doc.authenticate(password)):
        doc.close()
        raise ValueError("password required")
    return doc


def _to_go_on(doc, password: str | None):
    """The document to go on with after a save that failed (``saving.ADDED``)."""
    data = written_again_from(doc)
    if data is None:
        return doc
    try:
        new = _open_checked(data, password)
    except Exception:
        return doc
    doc.close()
    return new


def _save_document(doc, path: str, password: str | None, target: str, seal=None, placed=None):
    """Save the open ``doc`` (which lives in ``path``) into ``target``.

    Returns the document to go on with, opened from ``target``. Raises
    ``_SaveFailed`` with the document to go on with when it could not be saved:
    in both cases every change is still there.

    The whole document is first written next to ``target`` and checked. To
    save over its own file the document has to let go of it (Windows does not
    replace a file in use). If the file then cannot be replaced, because another
    program holds it for example, the document goes on from the written copy,
    kept in memory, so nothing is lost and the file on disk is the old one.

    ``seal`` is called with the written copy just before it takes the place of
    the file, and ``placed`` just after: from then on the changes are saved,
    whatever happens next (see ``app.core.journal``).
    """
    try:
        temp = write_copy(doc, target, password)
    except SaveError as error:
        raise _SaveFailed(_to_go_on(doc, password), error) from error
    if not _same_file(path, target):
        # "Save as": the document being read is not touched if this fails.
        try:
            put_in_place(temp, target)
            new = _open_checked(target, password)
        except SaveError as error:
            with contextlib.suppress(OSError):
                temp.unlink()
            raise _SaveFailed(_to_go_on(doc, password), error) from error
        except Exception as error:
            failure = SaveError(SAVE_FAILED, str(error))
            raise _SaveFailed(_to_go_on(doc, password), failure) from error
        doc.close()
        return new
    # Read before it takes its place, whenever it fits in memory: an antivirus
    # or a cloud folder may hold the file for a moment right after replacing it.
    new = None
    with contextlib.suppress(Exception):
        if os.path.getsize(temp) <= IN_MEMORY_LIMIT:
            new = _open_checked(temp.read_bytes(), password)
    doc.close()
    if seal is not None:
        seal(temp)
    try:
        put_in_place(temp, target)
    except SaveError as error:
        try:
            kept = new if new is not None else _open_checked(temp.read_bytes(), password)
        except Exception:
            # Not even the copy can be read back: go on from the file as it was.
            kept = _open_checked(path, password)
        with contextlib.suppress(OSError):
            temp.unlink()
        raise _SaveFailed(kept, error) from error
    if placed is not None:
        placed()
    return new if new is not None else _open_patiently(target, password)


OPEN_TRIES = 20
OPEN_PAUSE = 0.25  # seconds


def _open_patiently(path: str, password: str | None):
    """Open a file just saved, trying again while another program holds it."""
    for _ in range(OPEN_TRIES - 1):
        try:
            return _open_checked(path, password)
        except OSError:
            time.sleep(OPEN_PAUSE)
    return _open_checked(path, password)


SCAN_CHECK_STEP = 10  # pages looked at between two looks at the messages


def _check_scanned(
    connection, token: int, doc, start: int, scanned: list[int], recognised: list[int]
) -> int | None:
    """Look at a few more pages for scans, and for scans whose text was
    already recognised. Returns where to go on, or None once the whole
    document is seen (and the window has been told)."""
    if doc is None:
        return None
    stop = min(doc.page_count, start + SCAN_CHECK_STEP)
    for number in range(start, stop):
        try:
            page = doc[number]
            if looks_scanned(page):
                scanned.append(number)
            elif looks_recognised(page):
                recognised.append(number)
        except Exception:  # noqa: S112 - a damaged page is not taken for a scan
            continue
    if stop < doc.page_count:
        return stop
    connection.send(("scanned", token, list(scanned), doc.page_count, list(recognised)))
    return None


def _send_reading(connection, token: int, doc, page_index: int) -> None:
    """The grey picture of a page, to read its text (see ``app.core.ocr``)."""
    try:
        picture, dpi = page_picture(doc[page_index])
    except Exception as exc:
        connection.send(("reading_failed", token, page_index, str(exc)))
        return
    connection.send(("reading", token, page_index, picture.width, picture.height, dpi))
    connection.send_bytes(picture.samples)


def _send_next_fields(connection, token: int, doc, number: int) -> int | None:
    """Send the form fields of the next page that has some, from ``number`` on.
    The page to go on with, or None at the end."""
    try:
        if not doc.is_form_pdf:
            return None
        while number < doc.page_count:
            # Only pages with annotations can have fields (no page is loaded for
            # the others: a long document with a form on page 1 stays quick).
            if doc.xref_get_key(doc.page_xref(number), "Annots")[0] != "null":
                break
            number += 1
        else:
            return None
    except Exception:
        return None  # a damaged document: the pages seen still give theirs
    with contextlib.suppress(Exception):
        fields = page_fields(doc, number)
        if fields:
            connection.send(("fields", token, {number: fields}))
    return number + 1


def _worker_main(connection: Connection) -> None:
    """The helper process: open documents and draw the pages asked for."""
    try:
        _serve(connection)
    except (BrokenPipeError, ConnectionResetError):
        # The program is gone (closed by force, or it crashed): nobody is
        # left to answer, so the helper just ends, without a scary error.
        return


def _serve(connection: Connection) -> None:
    doc = None
    doc_path = doc_password = None  # where the open document lives, to save it
    wanted: list[tuple[int, float, int, bool]] = []
    thumbnails: list[tuple[int, float, int, bool]] = []  # small pictures, drawn when idle
    prints: list[tuple[int, float, int, bool]] = []  # pages for the printer
    token = 0
    search: _SearchJob | None = None
    place: tuple[int, PlaceSearch] | None = None  # an article or section looked for
    page_texts: dict[int, PageText] = {}  # letters of pages already read
    # Looking, when there is nothing else to do, for pages that are only a
    # picture (scanned): the next page to look at (None: done) and those found.
    checking: int | None = None
    scanned: list[int] = []
    recognised: list[int] = []
    # Pages whose picture is wanted to read their text (OCR), drawn after the
    # pages being read and the printer, before the small pictures.
    readings: list[int] = []
    # The page whose form fields are read next (None: all are known). One page
    # at a time and after drawing: a form of many pages opens at once.
    filling: int | None = None
    slow_pages: set[int] = set()  # those that take long are drawn in strips
    waiting: deque = deque()  # messages read while a page was being drawn
    seen_layers: layers.Shown = ()  # as they are being looked at, once someone chose
    # Only for the automatic tests: pages that "kill" the helper when drawn.
    crash_pages = {int(n) for n in os.environ.get(TEST_CRASH_PAGES, "").split(",") if n.strip()}
    while True:
        # Read every waiting message before doing anything, so a newer list of
        # wanted pages (or a newer search) always wins over an older one.
        busy = (
            wanted
            or prints
            or readings
            or thumbnails
            or search
            or place is not None
            or checking is not None
            or filling is not None
        )
        if waiting or not busy or connection.poll():
            try:
                message = waiting.popleft() if waiting else connection.recv()
            except (EOFError, OSError):
                return  # the program has gone
            kind = message[0]
            if kind == "quit":
                return
            if kind == "open":
                _, token, path, password = message
                wanted, prints, thumbnails, search, readings = [], [], [], None, []
                place = filling = None
                seen_layers = ()
                slow_pages.clear()
                page_texts.clear()
                if doc is not None:
                    doc.close()
                    doc = None
                try:
                    doc = _open_pdf(path)
                    if doc.needs_pass and not (password and doc.authenticate(password)):
                        raise ValueError("password required")
                    if doc.page_count == 0:
                        raise ValueError("the document has no pages")
                    doc_path, doc_password = path, password
                    connection.send(("opened", token, doc.page_count))
                    connection.send(("outline", token, read_outline(doc)))
                    checking, scanned, recognised = 0, [], []
                except Exception as exc:
                    doc = None
                    connection.send(("open_failed", token, str(exc)))
            elif kind == "want":
                _, want_token, items = message
                wanted = list(items) if want_token == token and doc is not None else []
            elif kind == "thumbnails":
                _, want_token, items = message
                thumbnails = list(items) if want_token == token and doc is not None else []
            elif kind == "prints":
                _, want_token, items = message
                prints = list(items) if want_token == token and doc is not None else []
            elif kind == "reading":
                _, reading_token, page_index = message
                if reading_token == token and doc is not None and page_index not in readings:
                    readings.append(page_index)
            elif kind == "search":
                _, search_token, search_id, query, whole_word, exact, approximate = message
                search = None
                if search_token == token and doc is not None:
                    search = _SearchJob(
                        search_id, query, SearchOptions(whole_word, exact, approximate)
                    )
            elif kind == "find_data":
                _, search_token, search_id, query = message
                search = None
                if search_token == token and doc is not None:
                    search = _SearchJob(search_id, query, DEFAULT_OPTIONS, data=True)
            elif kind == "cancel_search":
                search = None
            elif kind == "place":
                _, place_token, place_id, wanted_place, after = message
                place = None
                if place_token == token and doc is not None:
                    place = (place_id, PlaceSearch(wanted_place, doc.page_count, after))
            elif kind == "text":
                _, text_token, page_index = message
                if text_token == token and doc is not None:
                    try:
                        letters = _page_text(doc, page_index, page_texts).without_caches()
                    except Exception:
                        letters = PageText()  # a page that cannot be read has no text
                    connection.send(("text", token, page_index, letters))
            elif kind == "notes":
                _, notes_token, page_index = message
                if notes_token == token and doc is not None:
                    try:
                        found = page_notes(doc, page_index)
                        drawn = page_drawings(doc, page_index)
                    except Exception:
                        found, drawn = [], []  # a page that cannot be read has none
                    try:
                        linked = page_doc_links(doc, page_index)
                    except Exception:
                        linked = []
                    with contextlib.suppress(Exception):  # damaged ones are as none
                        linked = [*linked, *page_links(doc, page_index)]
                    try:
                        fields = page_fields(doc, page_index)
                    except Exception:
                        fields = []
                    try:
                        scales = page_scales(doc, page_index)
                    except Exception:
                        scales = []
                    try:
                        places = sign_places(doc, page_index)
                    except Exception:
                        places = []
                    read = (found, drawn, linked, fields, scales, places)
                    connection.send(("notes", token, page_index, *read))
            elif kind == "fields":
                _, fields_token = message
                if fields_token == token and doc is not None:
                    filling = 0
            elif kind == "annotations":
                list_token, list_id = message[1], message[2]
                whole = len(message) > 3 and message[3]  # for the summary: nothing cut
                if list_token == token and doc is not None:
                    listed = document_entries(doc, None) if whole else document_entries(doc)
                    connection.send(("annotations", token, list_id, listed))
            elif kind == "layers":
                # Which layers there are, after seeing or hiding some (only here:
                # the document stays as it was).
                _, list_token, wished = message
                if list_token == token and doc is not None:
                    turned = False
                    try:
                        turned = layers.show(doc, wished)
                        found = layers.listed(doc)
                        if wished:
                            seen_layers = layers.shown(doc)
                    except Exception:
                        found = ()
                    if turned:  # other letters are seen now
                        page_texts.clear()
                        slow_pages.clear()
                    connection.send(("layers", token, found, turned))
            elif kind == "attachments":
                _, list_token, list_id = message
                if list_token == token and doc is not None:
                    try:
                        found = attachments.listing(doc)
                    except Exception:
                        found = []
                    connection.send(("attachments", token, list_id, found))
            elif kind == "blank_pages":
                _, ask_token, ask_id = message
                if ask_token == token and doc is not None:
                    try:
                        found = blank_pages(doc)
                    except Exception:
                        found = None
                    connection.send(("blank_pages", token, ask_id, found))
            elif kind == "page_images":
                _, ask_token, ask_id, number = message
                if ask_token == token and doc is not None:
                    try:
                        found = page_images(doc, number)
                    except Exception:
                        found = []
                    connection.send(("page_images", token, ask_id, (number, found)))
            elif kind == "plan_lines":
                _, ask_token, number = message
                if ask_token == token and doc is not None:
                    try:
                        lines = plan_lines(doc, number)
                    except Exception:
                        lines = PlanLines()
                    connection.send(("plan_lines", token, number, lines))
            elif kind == "page_shapes":
                _, ask_token, ask_id, number = message
                if ask_token == token and doc is not None:
                    try:
                        found = page_shapes(doc, number)
                    except Exception:
                        found = []
                    connection.send(("page_shapes", token, ask_id, (number, found)))
            elif kind == "page_paragraphs":
                _, ask_token, ask_id, number, recognise = message
                if ask_token == token and doc is not None:
                    try:
                        from app.core.paragraphs import page_paragraphs

                        found, why = page_paragraphs(doc, number, recognise)
                    except Exception:
                        found, why = [], ""
                    connection.send(("page_paragraphs", token, ask_id, (number, found, why)))
            elif kind == "font_families":
                try:
                    from app.core.text_edit import font_families

                    families = font_families()
                except Exception:
                    families = []
                connection.send(("font_families", token, families))
            elif kind == "picture":
                _, ask_token, ask_id, number, xref, box = message
                if ask_token == token and doc is not None:
                    try:
                        from app.core.extract_images import picture_at

                        found = picture_at(doc, number, xref, box)
                    except Exception:
                        found = None
                    connection.send(("picture", token, ask_id, found))
            elif kind == "form_design":
                _, ask_token, ask_id, what, number = message
                if ask_token == token and doc is not None:
                    try:
                        if what == "gaps":
                            from app.core.form_detect import find_gaps

                            found = find_gaps(doc, number)
                        elif what == "names":
                            from app.core.form_design import field_names

                            found = field_names(doc)
                        else:
                            from app.core.form_design import page_design_fields

                            found = page_design_fields(doc, number)
                    except Exception:
                        found = {} if what == "names" else []
                    connection.send(("form_design", token, ask_id, (what, number, found)))
            elif kind == "form_data":
                _, ask_token, ask_id = message
                if ask_token == token and doc is not None:
                    try:
                        from app.core.form_data import read_answers

                        found = read_answers(doc)
                    except Exception:
                        found = []
                    connection.send(("form_data", token, ask_id, found))
            elif kind == "page_copy":
                _, ask_token, ask_id, pages = message
                if ask_token == token and doc is not None:
                    try:
                        found = kept_pages(doc, list(pages))
                    except Exception:
                        found = None
                    connection.send(("page_copy", token, ask_id, found))
            elif kind == "crop_boxes":
                _, ask_token, ask_id, pages, how = message
                if ask_token == token and doc is not None:
                    try:
                        found = crop_boxes(doc, list(pages), tuple(how))
                    except Exception:
                        found = None
                    connection.send(("crop_boxes", token, ask_id, found))
            elif kind == "properties":
                _, ask_token, ask_id = message
                if ask_token == token and doc is not None:
                    try:
                        found = read_properties(doc)
                    except Exception:
                        found = None
                    connection.send(("properties", token, ask_id, found))
            elif kind == "export_attachments":
                # Write attached files out: into a folder, to the very file
                # chosen, or as a copy to open with its program.
                _, out_token, out_id, keys, folder, target, to_open = message
                if out_token == token and doc is not None:
                    try:
                        if to_open:
                            written = [attachments.export_to_open(doc, keys[0], folder)]
                        elif target:
                            written = [attachments.export_to(doc, keys[0], target)]
                        else:
                            written = attachments.export(doc, keys, folder)
                    except Exception as exc:
                        connection.send(("attachments_exported", token, out_id, [], str(exc)))
                    else:
                        connection.send(("attachments_exported", token, out_id, written, ""))
            elif kind == "copy":
                _, copy_token, copy_id, start, stop = message
                if copy_token == token and doc is not None:
                    try:
                        copied = _text_between(doc, start, stop, page_texts)
                    except Exception:
                        copied = ""
                    connection.send(("copied", token, copy_id, copied))
            elif kind in ("mark", "apply"):
                # A change to the document: a new mark on the text selected, or
                # an order that already exists (to undo it, or to do it again).
                change_token, change_id = message[1], message[2]
                if change_token == token and doc is not None:
                    try:
                        if kind == "mark":
                            _, _, _, mark_kind, start, stop, color, opacity = message
                            at_once = None
                            order, undo = (
                                _marks_for_selection(
                                    doc, page_texts, mark_kind, start, stop, color, opacity
                                ),
                                False,
                            )
                        else:
                            _, _, _, order, undo = message
                            prepared = getattr(order, "prepared", None)
                            at_once = None if undo else getattr(order, "carry_out", None)
                            if at_once is None and prepared is not None and not undo:
                                # Takes what it needs from the document first
                                # (a copy of what it takes away, to undo it
                                # after saving): the window gets this order back.
                                order = prepared(doc)
                        if at_once is not None:  # both things together
                            order, pages = at_once(doc)
                        else:
                            pages = order.undo(doc) if undo else order.apply(doc)
                    except Exception as exc:
                        connection.send(("change_failed", token, change_id, str(exc)))
                    else:
                        if seen_layers:  # they are looked at as before the change
                            with contextlib.suppress(Exception):
                                layers.show(doc, seen_layers)
                        connection.send(("changed", token, change_id, order, pages, undo))
                        if hasattr(order, "layout") or getattr(order, "layers_change", False):
                            with contextlib.suppress(Exception):
                                connection.send(("layers", token, layers.listed(doc), False))
                        if changes_outline(order):
                            connection.send(("outline", token, read_outline(doc)))
                        if getattr(order, "text_change", False):
                            for page_index in pages:  # their letters are different now
                                page_texts.pop(page_index, None)
                            checking, scanned, recognised = 0, [], []  # looked at again
                        elif getattr(order, "own_text_change", False):
                            for page_index in pages:  # a text box of theirs changed
                                page_texts.pop(page_index, None)
                        if hasattr(order, "page_change") or hasattr(order, "layout"):
                            # Pages were put or taken away: the letters read so
                            # far belong to other places now, and the index
                            # points elsewhere. The window searches again.
                            page_texts.clear()
                            slow_pages.clear()
                            search = place = None
                            connection.send(("outline", token, read_outline(doc)))
                            connection.send(("page_numbers", token, page_numbers.texts(doc)))
                            checking, scanned, recognised = 0, [], []  # other numbers now
                            readings = []  # the window asks again with the new numbers
            elif kind == "save":
                _, save_token, save_id, target, keep_version, seal = message
                if save_token == token and doc is not None:
                    if keep_version is not None:
                        try:
                            Versions(*keep_version).keep(target)
                        except (VersionError, OSError):
                            connection.send(("version_failed", token, save_id))
                    try:
                        doc = _save_document(
                            doc,
                            doc_path,
                            doc_password,
                            target,
                            (lambda temp, s=seal: write_seal(temp, *s)) if seal else None,
                            lambda t=(token, save_id, target): connection.send(("placed", *t)),
                        )
                    except _SaveFailed as failed:
                        doc = failed.doc  # still open, with every change in it
                        error = failed.error
                        connection.send(("save_failed", token, save_id, error.kind, error.details))
                    else:
                        if seen_layers:  # it may have been opened again
                            with contextlib.suppress(Exception):
                                layers.show(doc, seen_layers)
                        doc_path = target
                        connection.send(("saved", token, save_id, target))
            elif kind == "close":
                wanted, prints, thumbnails, search, readings = [], [], [], None, []
                place = filling = None
                checking = None
                page_texts.clear()
                if doc is not None:
                    doc.close()
                    doc = None
            continue

        if readings and not wanted and not prints:
            _send_reading(connection, token, doc, readings.pop(0))
            continue

        if filling is not None and not wanted and not prints:
            filling = _send_next_fields(connection, token, doc, filling)
            continue

        if not wanted and not prints and not thumbnails:
            # Nothing to draw: search one more page. Drawing always goes first,
            # so searching a long document never slows the scrolling down.
            if place is not None:
                if not _place_next_page(connection, token, doc, place, page_texts):
                    place = None
            elif search is not None:
                if not _search_next_page(connection, token, doc, search, page_texts):
                    search = None
            elif checking is not None:
                checking = _check_scanned(connection, token, doc, checking, scanned, recognised)
            continue

        # The pages being read go first, then the printer, then the small
        # pictures of the side panel.
        kind = "page" if wanted else "print" if prints else "thumbnail"
        page_index, zoom, rotation, annotations, tile = (wanted or prints or thumbnails).pop(0)
        # Said first: if drawing this page kills the helper, the program knows which.
        connection.send(("drawing", token, page_index))
        if page_index in crash_pages:
            os._exit(13)
        try:
            request = (page_index, zoom, rotation, annotations, tile)
            if kind != "print" and tile is None and annotations is True:
                in_strips = page_index in slow_pages or _looks_heavy(doc, page_index)
            else:
                in_strips = False
            if in_strips:
                result = render_in_strips(
                    doc,
                    page_index,
                    zoom,
                    rotation,
                    lambda done, asked=request, small=kind == "thumbnail": _no_longer_first(
                        connection, waiting, None if small else asked, done
                    ),
                )
                if result is None:  # something more urgent is wanted now
                    if kind == "thumbnail":
                        thumbnails.insert(0, request)
                    continue
            else:
                result = render_page(doc, *request)
            if kind == "page" and result.seconds > SLOW_PAGE_S:
                slow_pages.add(page_index)
            connection.send(
                (
                    kind,
                    token,
                    page_index,
                    zoom,
                    result.width,
                    result.height,
                    result.stride,
                    result.seconds,
                    result.rotation,
                    result.annotations,
                    (result.tile, result.left, result.top),
                )
            )
            connection.send_bytes(result.samples)
        except Exception as exc:
            failed = "print_failed" if kind == "print" else "page_failed"
            connection.send((failed, token, page_index, zoom, str(exc)))


# Every service still alive, so that none outlives the program (see below).
_LIVE_SERVICES: WeakSet = WeakSet()


@atexit.register
def _shut_down_all() -> None:
    """Stop the helpers and the threads that read them before Python ends.

    Python stops while the thread that reads a helper's results may still be
    handing one over; if it then writes an error, Python can abort as it
    closes (seen on Linux, Fase 7). Shutting each service down first ends
    those threads in an orderly way. Safe if the window already did it.
    """
    for service in list(_LIVE_SERVICES):
        with contextlib.suppress(Exception):
            service.shutdown()


class RenderService:
    """Owns the helper process and delivers drawn pages through callbacks.

    The callbacks are called from a background thread. The interface layer is
    responsible for passing the results to its own thread.
    """

    def __init__(
        self,
        on_page: Callable[[RenderedPage], None],
        on_page_failed: Callable[[int, float, str], None] | None = None,
        on_open_failed: Callable[[str], None] | None = None,
        on_crashed: Callable[[], None] | None = None,
        on_hits: Callable[[int, list[SearchHit]], None] | None = None,
        on_search_done: Callable[[int, bool], None] | None = None,
        on_outline: Callable[[list[OutlineEntry]], None] | None = None,
        on_page_numbers: Callable[[tuple[str, ...]], None] | None = None,
        on_thumbnail: Callable[[RenderedPage], None] | None = None,
        on_text: Callable[[int, PageText], None] | None = None,
        on_copied: Callable[[int, str], None] | None = None,
        on_print: Callable[[RenderedPage], None] | None = None,
        on_print_failed: Callable[[int], None] | None = None,
        on_print_lost: Callable[[int], None] | None = None,
        on_saved: Callable[[int, Path], None] | None = None,
        on_save_failed: Callable[[int, str, str], None] | None = None,
        on_version_failed: Callable[[int], None] | None = None,
        on_changed: Callable[[int, Command, list[int], bool], None] | None = None,
        on_change_failed: Callable[[int, str], None] | None = None,
        on_notes: Callable[[int, list[PageNote]], None] | None = None,
        on_drawings: Callable[[int, list[PageDrawing]], None] | None = None,
        on_links: Callable[[int, list], None] | None = None,
        on_fields: Callable[[int, list], None] | None = None,
        on_scanned: Callable[[list[int], int, list[int]], None] | None = None,
        on_reading: Callable[[int, int, int, int, bytes], None] | None = None,
        on_reading_failed: Callable[[int, str], None] | None = None,
        on_annotations: Callable[[int, list[Entry]], None] | None = None,
        on_place: Callable[[int, Place | None], None] | None = None,
        on_attachments: Callable[[int, list], None] | None = None,
        on_layers: Callable[[tuple, bool], None] | None = None,
        on_attachments_exported: Callable[[int, list, str], None] | None = None,
        on_properties: Callable[[int, object], None] | None = None,
        on_crop_boxes: Callable[[int, object], None] | None = None,
        on_blank_pages: Callable[[int, object], None] | None = None,
        on_page_copy: Callable[[int, object], None] | None = None,
        on_form_data: Callable[[int, object], None] | None = None,
        on_page_images: Callable[[int, object], None] | None = None,
        on_page_shapes: Callable[[int, object], None] | None = None,
        on_plan_lines: Callable[[int, object], None] | None = None,
        on_scales: Callable[[int, object], None] | None = None,
        on_sign_places: Callable[[int, object], None] | None = None,
        on_form_design: Callable[[int, object], None] | None = None,
        on_page_paragraphs: Callable[[int, object], None] | None = None,
        on_font_families: Callable[[object], None] | None = None,
        on_picture: Callable[[int, object], None] | None = None,
    ) -> None:
        _LIVE_SERVICES.add(self)
        self._on_form_design = on_form_design or (lambda ask_id, found: None)
        self._design_id = 0
        self._on_picture = on_picture or (lambda ask_id, found: None)
        self._picture_id = 0
        self._on_page_images = on_page_images or (lambda ask_id, found: None)
        self._on_page_shapes = on_page_shapes or (lambda ask_id, found: None)
        self._on_plan_lines = on_plan_lines or (lambda page, found: None)
        self._on_scales = on_scales or (lambda page, found: None)
        self._on_sign_places = on_sign_places or (lambda page, found: None)
        self._images_id = 0
        self._shapes_id = 0
        self._on_page_paragraphs = on_page_paragraphs or (lambda ask_id, found: None)
        self._on_font_families = on_font_families or (lambda families: None)
        self._paragraphs_id = 0
        self._on_form_data = on_form_data or (lambda ask_id, found: None)
        self._form_data_id = 0
        self._on_page_copy = on_page_copy or (lambda ask_id, found: None)
        self._copy_id = 0
        self._on_blank_pages = on_blank_pages or (lambda ask_id, found: None)
        self._blank_id = 0
        self._on_crop_boxes = on_crop_boxes or (lambda ask_id, found: None)
        self._crop_id = 0
        self._on_properties = on_properties or (lambda ask_id, found: None)
        self._properties_id = 0
        self._on_attachments = on_attachments or (lambda list_id, found: None)
        self._on_layers = on_layers or (lambda found, turned: None)
        self._layers: layers.Shown = ()  # as they are looked at, for a new helper
        self._on_attachments_exported = on_attachments_exported or (
            lambda out_id, paths, error: None
        )
        self._attachments_id = 0
        self._exporting: set[int] = set()  # attached files asked to be written out
        self._on_annotations = on_annotations or (lambda list_id, entries: None)
        self._list_id = 0
        self._place_id = 0
        self._on_place = on_place or (lambda place_id, place: None)
        self._on_reading = on_reading or (lambda page, width, height, dpi, samples: None)
        self._on_reading_failed = on_reading_failed or (lambda page, details: None)
        self._readings: set[int] = set()  # pictures asked for to read, not yet back
        self._on_scanned = on_scanned or (lambda pages, count, recognised: None)
        self._on_notes = on_notes or (lambda page, notes: None)
        self._on_drawings = on_drawings or (lambda page, drawings: None)
        self._on_links = on_links or (lambda page, links: None)
        self._on_fields = on_fields or (lambda page, fields: None)
        self._on_changed = on_changed or (lambda number, order, pages, undo: None)
        self._on_change_failed = on_change_failed or (lambda number, details: None)
        self._change_id = 0
        # Changes that are in the helper's document and not yet in the file, in
        # order, each (order, undone). A new helper is given them again.
        self._unsaved: list[tuple[Command, bool]] = []
        # Savings whose file is in its place but whose answer has not come yet.
        self._placed: dict[int, Path] = {}
        self.session = uuid.uuid4().hex  # tells its changes from those of another time
        self._on_saved = on_saved or (lambda save_id, path: None)
        self._on_save_failed = on_save_failed or (lambda save_id, kind, details: None)
        self._on_version_failed = on_version_failed or (lambda save_id: None)
        self._save_id = 0
        self._saving: set[int] = set()  # saves asked for, not yet answered
        self._in_flight: set[int] = set()  # changes asked for, not yet answered
        self._on_print = on_print or (lambda page: None)
        self._on_print_failed = on_print_failed or (lambda page: None)
        self._on_print_lost = on_print_lost or (lambda page: None)
        self._printing: set[int] = set()  # pages asked for the printer, not yet back
        self._on_text = on_text or (lambda page, text: None)
        self._on_copied = on_copied or (lambda copy_id, text: None)
        self._copy_id = 0
        self._on_outline = on_outline or (lambda entries: None)
        self._on_page_numbers = on_page_numbers or (lambda numbers: None)
        self._on_thumbnail = on_thumbnail or (lambda page: None)
        self._on_hits = on_hits or (lambda search_id, hits: None)
        self._on_search_done = on_search_done or (lambda search_id, too_many: None)
        self._search_id = 0
        self._searching = False
        self._on_page = on_page
        self._on_page_failed = on_page_failed or (lambda page, zoom, message: None)
        self._on_open_failed = on_open_failed or (lambda message: None)
        self._on_crashed = on_crashed or (lambda: None)
        self._lock = threading.RLock()
        self._process = None
        self._connection: Connection | None = None
        self._reader: threading.Thread | None = None
        self._token = 0
        self._path: Path | None = None
        self._password: str | None = None
        self._closing = False
        self._crashes = 0  # with the current document
        self._drawing: int | None = None  # the page the helper is drawing now
        self._bad_pages: set[int] = set()  # pages that killed the helper
        self._drawn_since_crash = 0
        self.restarts = 0
        self.sleeps = 0  # times the helper was stopped to free memory

    # ---- public API -----------------------------------------------------

    def open(self, path: str | Path, password: str | None = None) -> None:
        """Tell the helper which document to draw from now on."""
        with self._lock:
            self._path, self._password = Path(path), password
            self._token += 1
            self._crashes = 0
            self._drawing = None
            self._bad_pages = set()
            self._unsaved = []
            self._in_flight.clear()
            self._readings.clear()
            self._layers = ()
            self._ensure_started()
            self._send(("open", self._token, str(self._path), password))
            self._send(("layers", self._token, ()))

    def warm_up(self) -> None:
        """Start the helper before any document is opened, so the first one is quicker."""
        with self._lock:
            self._ensure_started()

    def want(self, requests: list[RenderRequest]) -> None:
        """Replace the list of pages to draw, most urgent first."""
        with self._lock:
            if self._path is None:
                return
            if self._ensure_started():
                # A new helper knows nothing yet: give it the document again.
                self._reopen()
            self._send(("want", self._token, self._drawable(requests)))

    def want_thumbnails(self, requests: list[RenderRequest]) -> None:
        """Replace the list of small pictures to draw. They wait for the pages."""
        with self._lock:
            if self._path is None:
                return
            if self._ensure_started():
                self._reopen()
            self._send(("thumbnails", self._token, self._drawable(requests)))

    def want_prints(self, requests: list[RenderRequest]) -> None:
        """Replace the list of pages to draw for the printer (an empty list cancels).

        Each arrives in ``on_print``, or its number in ``on_print_failed`` if it
        cannot be drawn. They do not disturb the pages being read.
        """
        with self._lock:
            if self._path is None:
                return
            if self._ensure_started():
                self._reopen()
            bad = [r.page for r in requests if r.page in self._bad_pages]
            self._printing = {r.page for r in requests} - set(bad)
            self._send(("prints", self._token, self._drawable(requests)))
        for page in bad:
            self._tell(self._on_print_failed, page)

    def search(self, query: str, options: SearchOptions = DEFAULT_OPTIONS) -> int:
        """Start looking for ``query`` in the whole document.

        Replaces any search still running. Results arrive page by page through
        ``on_hits`` and the end through ``on_search_done``, both with the
        number this method returns.
        """
        with self._lock:
            self._search_id += 1
            if self._path is None:
                return self._search_id
            if self._ensure_started():
                self._reopen()
            self._searching = True
            self._send(
                (
                    "search",
                    self._token,
                    self._search_id,
                    query,
                    options.whole_word,
                    options.exact,
                    options.approximate,
                )
            )
            return self._search_id

    def find_data(self, query: str = "") -> int:
        """Look for the personal data of the whole document (DNI, telephones,
        accounts…: ``app.core.personal_data``) and for ``query``. It is a
        search like the others: it takes the place of the one running, and its
        results (``DataHit``) arrive in the same way."""
        with self._lock:
            self._search_id += 1
            if self._path is None:
                return self._search_id
            if self._ensure_started():
                self._reopen()
            self._searching = True
            self._send(("find_data", self._token, self._search_id, query))
            return self._search_id

    def want_reading(self, page: int) -> None:
        """Ask for the grey picture of a page, to read its text (OCR).

        It arrives in ``on_reading(page, width, height, dpi, samples)``, or
        ``on_reading_failed(page, details)``; also if the helper ends first.
        """
        with self._lock:
            if self._path is None:
                return
            if self._ensure_started():
                self._reopen()
            self._readings.add(page)
            self._send(("reading", self._token, page))

    def want_text(self, page: int) -> None:
        """Ask for the letters of a page and where they are. Arrives in ``on_text``."""
        with self._lock:
            if self._path is None:
                return
            if self._ensure_started():
                self._reopen()
            self._send(("text", self._token, page))

    def want_notes(self, page: int) -> None:
        """Ask for the notes and text boxes of a page (counting from 0).

        They arrive through ``on_notes(page, notes)``, each an
        ``app.core.notes.PageNote``, as the document is at that moment. Just
        before, ``on_drawings(page, drawings)`` gives what is drawn or marked
        on it (``app.core.drawing.PageDrawing``).
        """
        with self._lock:
            if self._path is None:
                return
            if self._ensure_started():
                self._reopen()
            self._send(("notes", self._token, page))

    def want_fields(self) -> None:
        """Ask for the fields of a form on every page at once (a form is
        filled as a whole, not only the pages seen). They arrive through
        ``on_fields(page, fields)``, one call for each page that has some."""
        with self._lock:
            if self._path is None:
                return
            if self._ensure_started():
                self._reopen()
            self._send(("fields", self._token))

    def copy_text(self, start: tuple[int, int], stop: tuple[int, int]) -> int:
        """Ask for the text between two places, each (page, caret).

        It arrives in ``on_copied`` with the number this method returns.
        """
        with self._lock:
            self._copy_id += 1
            if self._path is None:
                return self._copy_id
            if self._ensure_started():
                self._reopen()
            self._send(("copy", self._token, self._copy_id, start, stop))
            return self._copy_id

    def list_annotations(self, whole: bool = False) -> int:
        """Ask for every annotation of the document, in reading order
        (``app.core.annotation_list.Entry``), as it is at that moment. With
        ``whole`` what each one says comes whole (for the summary).

        They arrive in ``on_annotations`` with the number this method returns.
        """
        with self._lock:
            self._list_id += 1
            if self._path is None:
                return self._list_id
            if self._ensure_started():
                self._reopen()
            self._send(("annotations", self._token, self._list_id, whole))
            return self._list_id

    def show_layers(self, wished: layers.Shown) -> None:
        """See or hide some layers (``app.core.layers``), only to look at the
        document: nothing of it changes. How they are then arrives in
        ``on_layers``, with whether the pages look different."""
        with self._lock:
            if self._path is None:
                return
            if self._ensure_started():
                self._reopen()
            self._send(("layers", self._token, tuple(wished)))

    def list_attachments(self) -> int:
        """Ask for the files attached inside the document, as it is at that
        moment (``app.core.attachments.Attachment``). They arrive in
        ``on_attachments`` with the number this method returns."""
        with self._lock:
            self._attachments_id += 1
            if self._path is None:
                self._tell(self._on_attachments, self._attachments_id, [])
                return self._attachments_id
            if self._ensure_started():
                self._reopen()
            self._send(("attachments", self._token, self._attachments_id))
            return self._attachments_id

    def ask_properties(self) -> int:
        """Ask for the properties of the document as it is now
        (``app.core.properties.Properties``, None if they cannot be read).
        They arrive in ``on_properties`` with the number returned."""
        with self._lock:
            self._properties_id += 1
            if self._path is None:
                self._tell(self._on_properties, self._properties_id, None)
                return self._properties_id
            if self._ensure_started():
                self._reopen()
            self._send(("properties", self._token, self._properties_id))
            return self._properties_id

    def ask_blank_pages(self) -> int:
        """Ask which pages are blank (``app.core.blank_pages``; None if it
        cannot be worked out). It arrives in ``on_blank_pages``."""
        with self._lock:
            self._blank_id += 1
            if self._path is None:
                self._tell(self._on_blank_pages, self._blank_id, None)
                return self._blank_id
            if self._ensure_started():
                self._reopen()
            self._send(("blank_pages", self._token, self._blank_id))
            return self._blank_id

    def ask_page_images(self, page: int) -> int:
        """Ask for the pictures a page draws (``app.core.page_images``): they
        arrive in ``on_page_images`` as (page, [PageImage, …])."""
        with self._lock:
            self._images_id += 1
            if self._path is None:
                self._tell(self._on_page_images, self._images_id, (page, []))
                return self._images_id
            if self._ensure_started():
                self._reopen()
            self._send(("page_images", self._token, self._images_id, int(page)))
            return self._images_id

    def ask_plan_lines(self, page: int) -> None:
        """Ask for the lines of a page, to measure along them
        (``app.core.plan_lines``): they arrive in ``on_plan_lines``."""
        with self._lock:
            if self._path is None:
                return
            if self._ensure_started():
                self._reopen()
            self._send(("plan_lines", self._token, int(page)))

    def ask_page_shapes(self, page: int) -> int:
        """Ask for the lines and boxes a page draws (``app.core.page_shapes``):
        they arrive in ``on_page_shapes`` as (page, [PageShape, …] or None)."""
        with self._lock:
            self._shapes_id += 1
            if self._path is None:
                self._tell(self._on_page_shapes, self._shapes_id, (page, []))
                return self._shapes_id
            if self._ensure_started():
                self._reopen()
            self._send(("page_shapes", self._token, self._shapes_id, int(page)))
            return self._shapes_id

    def ask_page_paragraphs(self, page: int, recognise: bool = False) -> int:
        """Ask for the paragraphs of a page (``app.core.paragraphs``): they
        arrive in ``on_page_paragraphs`` as (page, [PageParagraph, …], why
        there are none). ``recognise``: read them in its picture, if it is a
        scan (some seconds)."""
        with self._lock:
            self._paragraphs_id += 1
            if self._path is None:
                self._tell(self._on_page_paragraphs, self._paragraphs_id, (page, [], ""))
                return self._paragraphs_id
            if self._ensure_started():
                self._reopen()
            self._send(
                ("page_paragraphs", self._token, self._paragraphs_id, int(page), bool(recognise))
            )
            return self._paragraphs_id

    def ask_font_families(self) -> None:
        """Ask for the fonts of the computer that can be written with
        (``text_edit.font_families``): they arrive in ``on_font_families``."""
        with self._lock:
            if self._ensure_started() and self._path is not None:
                self._reopen()
            self._send(("font_families",))

    def ask_picture(self, page: int, xref: int, box) -> int:
        """Ask for a picture of a page as a file (``extract_images.Picture``,
        or None if it cannot be read): it arrives in ``on_picture``."""
        with self._lock:
            self._picture_id += 1
            if self._path is None:
                self._tell(self._on_picture, self._picture_id, None)
                return self._picture_id
            if self._ensure_started():
                self._reopen()
            self._send(("picture", self._token, self._picture_id, page, xref, tuple(box)))
            return self._picture_id

    def ask_form_design(self, what: str, page: int) -> int:
        """Ask, for «Crear formulario», for the fields of a page ("fields":
        ``form_design.page_design_fields``) or for its gaps where fields would
        go ("gaps": ``form_detect.find_gaps``). They arrive in
        ``on_form_design`` as (what, page, [found, …])."""
        with self._lock:
            self._design_id += 1
            if self._path is None:
                self._tell(self._on_form_design, self._design_id, (what, page, []))
                return self._design_id
            if self._ensure_started():
                self._reopen()
            self._send(("form_design", self._token, self._design_id, what, int(page)))
            return self._design_id

    def ask_form_data(self) -> int:
        """Ask for every field of the form with what it has now
        (``form_data.read_answers``), changes not saved included. They arrive
        in ``on_form_data``."""
        with self._lock:
            self._form_data_id += 1
            if self._path is None:
                self._tell(self._on_form_data, self._form_data_id, [])
                return self._form_data_id
            if self._ensure_started():
                self._reopen()
            self._send(("form_data", self._token, self._form_data_id))
            return self._form_data_id

    def ask_page_copy(self, pages: list[int]) -> int:
        """Ask for a copy of those pages (``page_orders.kept_pages``: the PDF
        and the sizes; None if it cannot be made). It arrives in ``on_page_copy``."""
        with self._lock:
            self._copy_id += 1
            if self._path is None:
                self._tell(self._on_page_copy, self._copy_id, None)
                return self._copy_id
            if self._ensure_started():
                self._reopen()
            self._send(("page_copy", self._token, self._copy_id, list(pages)))
            return self._copy_id

    def ask_crop_boxes(self, pages: list[int], how: tuple) -> int:
        """Ask what cutting ``pages`` would do (``app.core.crop.crop_boxes``;
        None if it cannot be worked out). It arrives in ``on_crop_boxes``."""
        with self._lock:
            self._crop_id += 1
            if self._path is None:
                self._tell(self._on_crop_boxes, self._crop_id, None)
                return self._crop_id
            if self._ensure_started():
                self._reopen()
            self._send(("crop_boxes", self._token, self._crop_id, list(pages), tuple(how)))
            return self._crop_id

    def export_attachments(
        self,
        keys: list,
        folder: str | Path | None = None,
        target: str | Path | None = None,
        to_open: bool = False,
    ) -> int:
        """Write attached files out (see ``app.core.attachments``): all of
        ``keys`` into ``folder``, the first one to exactly ``target``, or
        (``to_open``) the first one as a copy to open with its program.

        The answer comes through ``on_attachments_exported`` with the number
        returned here, the files written and, if it failed, why. A copy to
        open goes into a folder of its own inside ``folder`` (by default
        ``attachments.opened_root()``, worked out here and not in the helper).
        """
        if to_open and folder is None:
            folder = attachments.opened_root()
        with self._lock:
            self._attachments_id += 1
            number = self._attachments_id
            if self._path is None:
                self._tell(self._on_attachments_exported, number, [], "no document is open")
                return number
            if self._ensure_started():
                self._reopen()
            self._exporting.add(number)
            message = (
                "export_attachments",
                self._token,
                number,
                list(keys),
                None if folder is None else str(folder),
                None if target is None else str(target),
                to_open,
            )
            self._send(message)
            return number

    def find_place(self, wanted: Wanted, after: tuple[int, int] | None = None) -> int:
        """Look for an article, a section… (``app.core.places``) in the document.

        ``after`` (page, letter) is the place found before, to go on to the
        next one. The answer (a ``Place``, or None) comes through ``on_place``
        with the number returned here; a newer question replaces an older one.
        """
        with self._lock:
            self._place_id += 1
            if self._path is None:
                self._tell(self._on_place, self._place_id, None)
                return self._place_id
            if self._ensure_started():
                self._reopen()
            self._send(("place", self._token, self._place_id, wanted, after))
            return self._place_id

    def _reopen(self) -> None:
        """Give a new helper the document again, with the changes not yet saved."""
        self._send(("open", self._token, str(self._path), self._password))
        for order, undo in self._unsaved:
            self._send(("apply", self._token, 0, order, undo))
        if self._layers:
            self._send(("layers", self._token, self._layers))

    def mark_text(
        self,
        kind: str,
        start: tuple[int, int],
        stop: tuple[int, int],
        color: Color | None = None,
        opacity: float = 1.0,
    ) -> int:
        """Highlight, underline or strike out the text between two places.

        ``kind`` is one of ``app.core.commands.MARKUP_KINDS``; each place is
        (page, caret). Returns a number; the answer comes with it through
        ``on_changed`` (with the order that was carried out, which can undo
        it) or ``on_change_failed``. The file is not touched until it is saved.
        """
        return self._change(
            lambda number: ("mark", self._token, number, kind, start, stop, color, opacity)
        )

    def apply(self, order: Command, undo: bool = False) -> int:
        """Carry out an order on the open document, or undo it. Answers like ``mark_text``."""
        return self._change(lambda number: ("apply", self._token, number, order, undo))

    def _change(self, message) -> int:
        with self._lock:
            self._change_id += 1
            number = self._change_id
            ready = self._path is not None
            if ready:
                if self._ensure_started():
                    self._reopen()
                self._in_flight.add(number)
                self._send(message(number))
        if not ready:
            self._tell(self._on_change_failed, number, "no document is open")
        return number

    def save(
        self,
        target: str | Path | None = None,
        keep_version: tuple | None = None,
        seal: str | Path | None = None,
    ) -> int:
        """Save the open document, in its own file or (``target``) in another one.

        Returns a number; the answer comes with it through ``on_saved`` (with the
        file the document lives in from then on) or ``on_save_failed`` (with
        one of the kinds of ``app.core.saving`` and the details). Saving never
        leaves a file half written, and a failure loses nothing.

        ``keep_version`` (the arguments of ``app.core.versions.Versions``): first
        keep a copy of the file as it is, among the earlier versions. The helper
        does it, so that copying a big file never holds the window up; if it
        cannot, ``on_version_failed`` says so and the saving goes on.

        ``seal`` is the file of the recovery journal that says which changes
        this saving puts in the PDF (``app.core.journal.write_seal``).
        """
        with self._lock:
            self._save_id += 1
            number = self._save_id
            if self._path is None:
                failed = True
            else:
                failed = False
                if self._ensure_started():
                    self._reopen()
                self._saving.add(number)
                where = os.path.abspath(target if target is not None else self._path)
                sealed = (str(seal), self.session, self._change_id) if seal is not None else None
                self._send(("save", self._token, number, where, keep_version, sealed))
        if failed:
            self._tell(self._on_save_failed, number, SAVE_FAILED, "no document is open")
        return number

    def cancel_search(self) -> None:
        with self._lock:
            self._search_id += 1
            self._searching = False
            if self.is_running():
                self._send(("cancel_search",))

    def close_document(self) -> None:
        with self._lock:
            self._path = None
            self._search_id += 1
            self._searching = False
            self._token += 1
            self._unsaved = []
            self._in_flight.clear()
            self._readings.clear()
            if self.is_running():
                self._send(("close",))

    def shutdown(self) -> None:
        """Stop the helper process. Safe to call more than once."""
        with self._lock:
            self._closing = True
            process, connection = self._process, self._connection
            self._process = self._connection = None
        if connection is not None:
            with contextlib.suppress(OSError, ValueError):
                connection.send(("quit",))
        if process is not None:
            process.join(timeout=2)
            if process.is_alive():
                process.terminate()
                process.join(timeout=2)
        if connection is not None:
            with contextlib.suppress(OSError):
                connection.close()
        reader = self._reader
        if reader is not None and reader is not threading.current_thread():
            reader.join(timeout=2)

    def sleep(self) -> bool:
        """Stop the helper to free its memory, keeping the document ("sleeping").

        The next request starts a new helper and gives it the document again,
        with the changes not yet saved, as after a crash but without telling
        anyone. Never while the helper has work in hand: saving, a change, a
        search, pages for the printer or for reading text. Returns whether it
        went to sleep.
        """
        with self._lock:
            busy = (
                self._saving
                or self._in_flight
                or self._printing
                or self._readings
                or self._searching
            )
            if busy or self._path is None or not self.is_running():
                return False
            process, connection = self._process, self._connection
            # From here the thread that reads its results sees an old helper
            # ending, not a crash.
            self._process = self._connection = None
            self._drawing = None
        with contextlib.suppress(OSError, ValueError):
            connection.send(("quit",))
        process.join(timeout=2)
        if process.is_alive():
            process.terminate()
            process.join(timeout=2)
        with contextlib.suppress(OSError):
            connection.close()
        self.sleeps += 1
        return True

    @property
    def asleep(self) -> bool:
        """Whether a document is open and its helper is stopped, waiting to be needed."""
        return self._path is not None and self._process is None

    def is_running(self) -> bool:
        return self._process is not None and self._process.is_alive()

    @property
    def process_id(self) -> int | None:
        return self._process.pid if self._process is not None else None

    # ---- internals ------------------------------------------------------

    def _ensure_started(self) -> bool:
        """Start the helper if needed. Returns True if a new one was started."""
        if self.is_running() or self._closing or self._crashes >= MAX_CRASHES_PER_DOCUMENT:
            return False
        if self._process is not None:
            # The helper has just died and the thread that reads its results has
            # not dealt with it yet. Starting another one here would hide the
            # crash from that thread: which page was to blame, and the notice
            # that makes the window ask for its pages again.
            return False
        # "spawn" everywhere: it is the only way on Windows, and using it on
        # every system means the tests exercise the same path.
        context = multiprocessing.get_context("spawn")
        parent_end, child_end = context.Pipe()
        process = context.Process(
            target=_worker_main, args=(child_end,), name="papiro-pdf-render", daemon=True
        )
        process.start()
        child_end.close()
        self._process, self._connection = process, parent_end
        self._reader = threading.Thread(
            target=self._read_results,
            args=(parent_end, process.sentinel),
            name="render-results",
            daemon=True,
        )
        self._reader.start()
        return True

    def _drawable(self, requests: list[RenderRequest]) -> list[tuple]:
        """The requests as the helper wants them, without the pages that killed it."""
        return [
            (r.page, r.zoom, r.rotation, r.annotations, r.tile)
            for r in requests
            if r.page not in self._bad_pages
        ]

    @staticmethod
    def _tell(callback: Callable, *values: object) -> None:
        """Call a callback of the program. Its own errors must not stop the results.

        The error is handed to the program's error log like any unexpected one.
        """
        try:
            callback(*values)
        except RuntimeError as error:
            if "deleted" not in str(error):  # (its window was closed meanwhile)
                sys.excepthook(*sys.exc_info())
        except Exception:
            sys.excepthook(*sys.exc_info())

    def _send(self, message: tuple) -> None:
        if self._connection is None:
            return
        with contextlib.suppress(OSError, ValueError):
            self._connection.send(message)

    def _read_results(self, connection: Connection, process_ended: int) -> None:
        while True:
            try:
                # Wait for a result or for the helper to die. Watching only the
                # connection is not enough: on Windows, if the helper dies while
                # it is still starting, the connection never reports it.
                ready = multiprocessing.connection.wait([connection, process_ended])
                if connection not in ready and not connection.poll():
                    break
                message = connection.recv()
                kind = message[0]
                has_picture = kind in ("page", "thumbnail", "print", "reading")
                samples = connection.recv_bytes() if has_picture else b""
            except (EOFError, OSError, ValueError, TypeError):
                break
            if message[1] != self._token:
                continue  # belongs to a document that is no longer open
            if kind == "drawing":
                self._drawing = message[2]
            elif kind == "print_failed":
                self._drawing = None
                self._printing.discard(message[2])
                self._tell(self._on_print_failed, message[2])
            elif kind == "print":
                _, _, page, zoom, width, height, stride, seconds, rotation, shown, piece = message
                self._drawing = None
                self._printing.discard(page)
                drawn = RenderedPage(
                    page, zoom, width, height, stride, samples, seconds, rotation, shown, *piece
                )
                self._tell(self._on_print, drawn)
            elif kind in ("page", "thumbnail"):
                _, _, page, zoom, width, height, stride, seconds, rotation, shown, piece = message
                self._drawing = None
                self._drawn_since_crash += 1
                if self._drawn_since_crash >= GOOD_PAGES_TO_FORGET_CRASHES:
                    self._crashes = 0  # the document is fine: the crash was a one-off
                tile, left, top = piece
                drawn = RenderedPage(
                    page,
                    zoom,
                    width,
                    height,
                    stride,
                    samples,
                    seconds,
                    rotation,
                    shown,
                    tile,
                    left,
                    top,
                )
                self._tell(self._on_page if kind == "page" else self._on_thumbnail, drawn)
            elif kind == "outline":
                self._tell(self._on_outline, message[2])
            elif kind == "page_numbers":
                self._tell(self._on_page_numbers, message[2])
            elif kind == "reading":
                _, _, page, width, height, dpi = message
                self._readings.discard(page)
                self._tell(self._on_reading, page, width, height, dpi, samples)
            elif kind == "reading_failed":
                self._readings.discard(message[2])
                self._tell(self._on_reading_failed, message[2], message[3])
            elif kind == "scanned":
                self._tell(self._on_scanned, message[2], message[3], message[4])
            elif kind == "text":
                self._tell(self._on_text, message[2], message[3])
            elif kind == "copied":
                self._tell(self._on_copied, message[2], message[3])
            elif kind == "place_found":
                if message[2] == self._place_id:
                    self._tell(self._on_place, message[2], message[3])
            elif kind == "annotations":
                self._tell(self._on_annotations, message[2], message[3])
            elif kind == "layers":
                found = message[2]
                self._layers = tuple(
                    (layer.key, layer.on) for layer in found if layer.kind != layers.GROUP
                )
                self._tell(self._on_layers, found, message[3])
            elif kind == "attachments":
                self._tell(self._on_attachments, message[2], message[3])
            elif kind == "properties":
                self._tell(self._on_properties, message[2], message[3])
            elif kind == "crop_boxes":
                self._tell(self._on_crop_boxes, message[2], message[3])
            elif kind == "blank_pages":
                self._tell(self._on_blank_pages, message[2], message[3])
            elif kind == "form_data":
                self._tell(self._on_form_data, message[2], message[3])
            elif kind == "page_copy":
                self._tell(self._on_page_copy, message[2], message[3])
            elif kind == "page_images":
                self._tell(self._on_page_images, message[2], message[3])
            elif kind == "plan_lines":
                self._tell(self._on_plan_lines, message[2], message[3])
            elif kind == "page_shapes":
                self._tell(self._on_page_shapes, message[2], message[3])
            elif kind == "page_paragraphs":
                self._tell(self._on_page_paragraphs, message[2], message[3])
            elif kind == "font_families":
                self._tell(self._on_font_families, message[2])
            elif kind == "picture":
                self._tell(self._on_picture, message[2], message[3])
            elif kind == "form_design":
                self._tell(self._on_form_design, message[2], message[3])
            elif kind == "attachments_exported":
                self._exporting.discard(message[2])
                self._tell(self._on_attachments_exported, message[2], message[3], message[4])
            elif kind == "fields":
                for page, fields in message[2].items():
                    self._tell(self._on_fields, page, fields)
            elif kind == "notes":
                if len(message) > 5:
                    self._tell(self._on_links, message[2], message[5])
                if len(message) > 6:
                    self._tell(self._on_fields, message[2], message[6])
                if len(message) > 7:
                    self._tell(self._on_scales, message[2], message[7])
                if len(message) > 8:
                    self._tell(self._on_sign_places, message[2], message[8])
                self._tell(self._on_drawings, message[2], message[4])
                self._tell(self._on_notes, message[2], message[3])
            elif kind == "page_failed":
                self._drawing = None
                self._tell(self._on_page_failed, message[2], message[3], message[4])
            elif kind == "changed":
                _, _, number, order, pages, undo = message
                if number:  # 0: given again to a new helper, already counted
                    with self._lock:
                        self._unsaved.append((order, undo))
                        self._in_flight.discard(number)
                    self._tell(self._on_changed, number, order, pages, undo)
            elif kind == "change_failed":
                with self._lock:
                    self._in_flight.discard(message[2])
                if message[2]:
                    self._tell(self._on_change_failed, message[2], message[3])
            elif kind == "placed":
                # The file has the changes from here on: if the helper ended
                # now, they must not be done again on top of it.
                with self._lock:
                    self._unsaved = []
                    self._placed[message[2]] = Path(message[3])
            elif kind == "saved":
                with self._lock:
                    self._unsaved = []  # everything done before is in the file now
                    self._placed.pop(message[2], None)
                    self._saving.discard(message[2])
                    self._path = Path(message[3])  # after "Save as", the new file
                self._tell(self._on_saved, message[2], Path(message[3]))
            elif kind == "version_failed":
                self._tell(self._on_version_failed, message[2])
            elif kind == "save_failed":
                self._saving.discard(message[2])
                self._tell(self._on_save_failed, message[2], message[3], message[4])
            elif kind == "open_failed":
                self._tell(self._on_open_failed, message[2])
            elif kind == "hits" and message[2] == self._search_id:
                self._tell(self._on_hits, message[2], message[3])
            elif kind == "search_done" and message[2] == self._search_id:
                self._searching = False
                self._tell(self._on_search_done, message[2], message[3])
        lost_search = bad_page = None
        lost_prints: set[int] = set()
        lost_saves: set[int] = set()
        placed: dict[int, Path] = {}
        lost_changes: set[int] = set()
        lost_readings: set[int] = set()
        lost_exports: set[int] = set()
        with self._lock:
            crashed = not self._closing and connection is self._connection
            if crashed:
                with contextlib.suppress(OSError):
                    connection.close()
                self._process = self._connection = None
                self.restarts += 1
                self._drawn_since_crash = 0
                bad_page, self._drawing = self._drawing, None
                if bad_page is not None:
                    # One page is to blame: it is not drawn again, the rest go on.
                    self._bad_pages.add(bad_page)
                else:
                    self._crashes += 1
                gave_up = self._crashes >= MAX_CRASHES_PER_DOCUMENT
                lost_search = self._search_id if self._searching else None
                self._searching = False
                lost_prints, self._printing = self._printing, set()
                lost_saves, self._saving = self._saving, set()
                placed, self._placed = self._placed, {}
                # A change on its way died with the helper: the window is told,
                # so that nothing is shown as done that is not in the document.
                lost_changes, self._in_flight = self._in_flight, set()
                lost_readings, self._readings = self._readings, set()
                lost_exports, self._exporting = self._exporting, set()
        # The printer is told about every page it was waiting for: it asks again
        # for the good ones and leaves out the one that killed the helper.
        for page in sorted(lost_prints):
            self._tell(self._on_print_failed if page == bad_page else self._on_print_lost, page)
        for page in sorted(lost_readings):
            self._tell(self._on_reading_failed, page, "the helper ended before drawing it")
        for number in sorted(lost_changes):
            self._tell(self._on_change_failed, number, "the helper ended before doing it")
        for number in sorted(lost_exports):
            self._tell(self._on_attachments_exported, number, [], "the helper ended")
        for number in sorted(lost_saves):
            if number in placed:  # it ended just after: the file is saved
                self._tell(self._on_saved, number, placed[number])
                continue
            self._tell(self._on_save_failed, number, SAVE_FAILED, "the helper ended while saving")
        if crashed and bad_page is not None:
            self._tell(self._on_page_failed, bad_page, 0.0, "the helper ended while drawing it")
        if crashed and lost_search is not None:
            self._tell(self._on_search_done, lost_search, False)  # ends early, with what was found
        if crashed and gave_up:
            self._tell(self._on_open_failed, "the helper process keeps crashing with this document")
        elif crashed:
            self._tell(self._on_crashed)
