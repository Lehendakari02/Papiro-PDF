"""Do the same thing to many documents at once («Varios archivos a la vez»):
make them lighter, read the text of their scans, number their pages (one
document going on from the one before, if wanted), put a watermark on them, or
turn them into PDF, Word, Excel, text or pictures.

The originals are never touched: every document gets its copy beside it, or
in a folder chosen for all of them (keeping the subfolders they came from). A
name that is taken gets « (2)». A document that cannot be done (a password,
a damaged file) is told and the others go on.

It all happens in a process of its own, one document after another. If that
process breaks with one of them (a file that makes the PDF reader crash), that
document is told as failed and another process goes on with the rest.
"""

import contextlib
import multiprocessing
import os
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from app.core import i18n, ocr, other_formats
from app.core.combine import CombineError, NeedsPassword, Source, free_name, safe_name
from app.core.compress import LEVELS, NORMAL, NotSmaller, compress
from app.core.i18n import tr
from app.core.page_marks import TOTAL, PageMarks, has_number

# What to do.
COMPRESS = "comprimir"
READ = "reconocer"
TO_PDF = "a-pdf"
TO_WORD = "a-word"
TO_EXCEL = "a-excel"
TO_POWERPOINT = "a-powerpoint"
TO_TEXT = "a-texto"
TO_IMAGES = "a-imagenes"
PICTURES = "sacar-imagenes"
MARKS = "numerar"  # page numbers, header, footer, watermark, colour of the paper
WORKS = (
    COMPRESS,
    READ,
    MARKS,
    TO_PDF,
    TO_WORD,
    TO_POWERPOINT,
    TO_EXCEL,
    TO_TEXT,
    TO_IMAGES,
    PICTURES,
)

# How it went with one document.
DONE = "hecho"
NOTHING = "nada que hacer"  # already a PDF, nothing scanned, already small
NO_TABLES = "sin tablas"
NO_PICTURES = "sin imágenes"
NO_TEXT = "sin texto"  # scanned and not recognised
PASSWORD = "contraseña"
FAILED = "fallo"  # damaged, or not a document
NO_WRITE = "sin permiso"  # its folder does not let write (or the disk is full)

# Something to know about a copy that was made.
UNSIGNED = "firma"  # it was signed: in the copy the signature is not valid
PARTLY = "a medias"  # some pages are scanned and have no text
SHORT = "corto"  # it does not reach the first page to number: copied as it is

MAX_FILES = 2000  # a folder with more is taken only in part
MAX_FOLDERS = 20000
STOP_SECONDS = 20  # to finish what cannot be cut in the middle, then it is ended


class Stopped(Exception):
    """The user stopped it."""


@dataclass(frozen=True)
class Task:
    path: Path
    password: str | None = None
    # The subfolder it came from, to put the copy in the same one.
    inside: str = ""


@dataclass(frozen=True)
class Options:
    work: str
    folder: Path | None = None  # None: each copy beside its original
    level: str = NORMAL
    language: str = ocr.AUTOMATIC  # to read the scans in
    kind: str = "png"
    resolution: int = 150
    # For ``MARKS``: what to put. Its ``first`` page is that of each document,
    # and it goes to the last one. ``continuous``: the numbers go on from one
    # document to the next.
    marks: PageMarks | None = None
    continuous: bool = False


@dataclass(frozen=True)
class Outcome:
    source: Path
    result: str
    targets: tuple[Path, ...] = ()
    notes: tuple[str, ...] = ()
    before: int = 0  # bytes, when making it lighter
    after: int = 0
    details: str = ""  # for the error log
    numbers: tuple[int, int] | None = None  # the first and the last page number


# ---- which documents ---------------------------------------------------------


def suits(work: str, path: Path) -> bool:
    """Whether a file found in a folder is one of those this work is for."""
    suffix = path.suffix.lower()
    if path.name.startswith((".", "~$")):  # hidden, or the mark of a file open in Word
        return False
    if work == TO_PDF:
        return suffix != ".pdf" and suffix in other_formats.open_suffixes()
    if work == READ and suffix in other_formats.SUFFIXES[other_formats.PICTURE]:
        return True
    return suffix == ".pdf"


def documents_in(folder: Path, work: str, subfolders: bool = False) -> list[Task]:
    """The documents of a folder that ``work`` is for, in order of name."""
    folder = Path(folder)
    found: list[Task] = []
    for visited, (place, inner, names) in enumerate(os.walk(folder)):
        if visited >= MAX_FOLDERS:
            break
        inner[:] = sorted((n for n in inner if not n.startswith(".")), key=str.lower)
        inside = Path(place).relative_to(folder).as_posix()
        for name in sorted(names, key=str.lower):
            path = Path(place) / name
            if suits(work, path):
                found.append(Task(path, inside="" if inside == "." else inside))
                if len(found) >= MAX_FILES:
                    return found
        if not subfolders:
            break
    return found


# ---- one document --------------------------------------------------------------

Progress = Callable[[int, int], bool | None]


def _folder_for(task: Task, options: Options) -> Path:
    if options.folder is None:
        return task.path.parent
    return Path(options.folder) / task.inside if task.inside else Path(options.folder)


def _can_write(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def do_one(
    task: Task,
    options: Options,
    progress: Progress | None = None,
    writing: Callable[[Path], None] = lambda _target: None,
) -> Outcome:
    """Do it to one document. ``progress(done, total)`` counts pages and stops
    it by answering False (``Stopped``); ``writing`` is told what file comes."""
    source = Path(task.path)
    kind = other_formats.kind_of(source)
    if kind == other_formats.UNKNOWN:
        return Outcome(source, FAILED, details="not a document this program opens")
    if options.work == TO_PDF and kind == other_formats.PDF:
        return Outcome(source, NOTHING)
    folder = _folder_for(task, options)
    if not _can_write(folder):
        return Outcome(source, NO_WRITE)

    stopped = False

    def step(done: int, total: int) -> bool:
        nonlocal stopped
        if progress is not None and progress(done, total) is False:
            stopped = True
            return False
        return True

    try:
        if kind != other_formats.PDF and options.work != TO_PDF:
            with tempfile.TemporaryDirectory(prefix="papiro-") as place:
                made = Path(place) / "documento.pdf"
                other_formats.convert(source, made, kind)
                return _do(source, Source(made), folder, options, step, writing)
        return _do(source, Source(source, task.password), folder, options, step, writing, kind)
    except NeedsPassword:
        return Outcome(source, PASSWORD)
    except Exception as error:  # noqa: BLE001 - one document must not stop the others
        if stopped or isinstance(error, Stopped):
            raise Stopped from error
        if not _can_write(folder):  # the disk has filled up meanwhile
            return Outcome(source, NO_WRITE, details=str(error))
        return Outcome(source, FAILED, details=f"{type(error).__name__}: {error}")


def _do(
    original: Path,
    source: Source,
    folder: Path,
    options: Options,
    step: Progress,
    writing: Callable[[Path], None],
    kind: str = other_formats.PDF,
) -> Outcome:
    from app.core import export
    from app.core.save_checks import is_signed

    beside = folder.resolve() == original.parent.resolve()
    stem = original.stem

    def target(name: str) -> Path:
        path = free_name(folder / name)
        writing(path)
        return path

    if options.work == TO_PDF:
        made = target(other_formats.suggested_pdf_name(original))
        other_formats.convert(original, made, kind)
        return Outcome(original, DONE, (made,))

    if options.work == COMPRESS:
        name = tr("{0} (comprimido)").format(stem) if beside else stem
        made = target(f"{name}.pdf")
        level = options.level if options.level in LEVELS else NORMAL
        try:
            result = compress(source, made, level)
        except NotSmaller as small:
            if beside:
                return Outcome(original, NOTHING, before=small.before, after=small.before)
            # In a folder of their own nobody expects one to be missing.
            _copy(source.path, made)
            return Outcome(original, NOTHING, (made,), before=small.before, after=small.before)
        notes = (UNSIGNED,) if is_signed(source.path, source.password) else ()
        return Outcome(original, DONE, (made,), notes, result.before, result.after)

    if options.work == MARKS:
        return _mark(original, source, target, beside, options)

    if options.work == READ:
        return _read(original, source, target, beside, options, step)

    from app.core.combine import _open

    with _open(source) as doc:
        count = doc.page_count
        letters = [bool(page.get_text("text").strip()) for page in doc]
    pages = list(range(count))
    if options.work == TO_IMAGES:
        names = export.image_names(stem, pages, count, options.kind)
        place = folder
        if count > 1:  # the pictures of each document together, in a folder of its own
            place = free_name(folder / (safe_name(stem) or tr("documento")))
            place.mkdir()
        targets = [place / name for name in names]
        written: list[Path] = []

        def pictures(done: int, total: int) -> bool:
            if done < total:
                writing(targets[done])
            return step(done, total) is not False

        try:
            written = export.export_images(
                source, pages, targets, options.kind, options.resolution, True, pictures
            )
        finally:
            if not written and place != folder:  # stopped or failed: nothing half done
                for left in place.iterdir():
                    left.unlink()
                place.rmdir()
        return Outcome(original, DONE, tuple(written))

    if options.work == PICTURES:
        from app.core.extract_images import NoPictures, extract_images

        # The ones of each document together, in a folder of its own.
        place = free_name(folder / (safe_name(stem) or tr("documento")))
        try:
            return Outcome(original, DONE, tuple(extract_images(source, pages, place, step, stem)))
        except NoPictures:
            return Outcome(original, NO_PICTURES)

    if not any(letters):
        return Outcome(original, NO_TEXT)
    if options.work == TO_WORD:
        from app.core.word_export import export_word

        made, empty = export_word(source, pages, target(f"{stem}.docx"), progress=step)
    elif options.work == TO_POWERPOINT:
        from app.core.pptx_export import export_powerpoint

        made, empty = export_powerpoint(source, pages, target(f"{stem}.pptx"), progress=step)
    elif options.work == TO_EXCEL:
        from app.core.excel_export import NoTables, export_excel

        try:
            made, _tables, empty = export_excel(
                source, pages, target(f"{stem}.xlsx"), progress=step
            )
        except NoTables:
            return Outcome(original, NO_TABLES)
    elif options.work == TO_TEXT:
        made, empty = export.export_text(source, pages, target(f"{stem}.txt"), step)
    else:
        raise CombineError(f"unknown work {options.work}")
    with _open(source) as doc:
        partly = any(ocr.looks_scanned(doc[number]) for number in empty)
    return Outcome(original, DONE, (made,), (PARTLY,) if partly else ())


def _copy(source: Path, target: Path) -> None:
    import shutil

    temporary = target.with_name(f".{target.name}.tmp")
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _mark(original, source, target, beside, options) -> Outcome:
    """Page numbers, a header, a footer, a watermark or a colour on a copy."""
    from app.core import saving
    from app.core.combine import _open
    from app.core.save_checks import is_signed

    marks = options.marks
    if marks is None or marks.empty:
        raise CombineError("nothing to put")
    numbered = has_number(marks)
    if beside:
        name = tr("{0} (numerado)") if numbered else tr("{0} (con marca)")
        name = name.format(original.stem)
    else:
        name = original.stem
    signed = (UNSIGNED,) if is_signed(source.path, source.password) else ()
    with _open(source) as doc:
        count = doc.page_count
        if marks.first >= count:
            made = target(f"{name}.pdf")
            _copy(source.path, made)
            return Outcome(original, DONE, (made,), (SHORT,))
        order = replace(marks, last=count - 1, count=count)
        order.apply(doc)
        made = target(f"{name}.pdf")
        saving.save_to(doc, made, source.password)
    last = marks.start + count - 1 - marks.first
    return Outcome(
        original, DONE, (made,), signed, numbers=(marks.start, last) if numbered else None
    )


def _pages_to_number(task: Task, first: int) -> int:
    """How many pages of a document get a number (0 if it cannot be read)."""
    from app.core.combine import _open

    try:
        kind = other_formats.kind_of(task.path)
        if kind == other_formats.PDF:
            with _open(Source(task.path, task.password)) as doc:
                return max(0, doc.page_count - first)
        with tempfile.TemporaryDirectory(prefix="papiro-") as place:
            made = Path(place) / "documento.pdf"
            other_formats.convert(task.path, made, kind)
            with _open(Source(made)) as doc:
                return max(0, doc.page_count - first)
    except Exception:  # it will be told when its turn comes
        return 0


def says_total(options: Options) -> bool:
    """Whether the numbers need to know how many pages there are in all."""
    marks = options.marks
    return (
        options.work == MARKS
        and options.continuous
        and marks is not None
        and any(TOTAL in text for _place, text in marks.texts)
    )


def _read(original, source, target, beside, options, step) -> Outcome:
    """The text of the scanned pages, written on a copy as invisible text."""
    from app.core import saving
    from app.core.combine import _open
    from app.core.save_checks import is_signed
    from app.core.text_layer import AddTextLayer, PageLayer

    with _open(source) as doc:
        scanned = [number for number in range(doc.page_count) if ocr.looks_scanned(doc[number])]
        if not scanned:
            return Outcome(original, NOTHING)
        layers = []
        failed = 0
        last = None
        for done, number in enumerate(scanned):
            if step(done, len(scanned)) is False:
                raise Stopped
            try:
                gray, dpi = ocr.page_picture(doc[number])
                page = ocr.read_picture(gray, dpi, number, options.language, last)
            except ocr.OcrError:
                failed += 1
                continue
            last = page.language
            if page.words:
                layers.append(PageLayer.of(page))
        if not layers:
            if failed:
                raise ocr.OcrError("no page could be read")
            return Outcome(original, NO_TEXT)
        AddTextLayer(tuple(layers)).apply(doc)
        name = tr("{0} (con texto)").format(original.stem) if beside else original.stem
        made = target(f"{name}.pdf")
        saving.save_to(doc, made, source.password)
    notes = ((PARTLY,) if failed else ()) + (
        (UNSIGNED,) if is_signed(source.path, source.password) else ()
    )
    return Outcome(original, DONE, (made,), notes)


def going_on(options: Options, outcome: Outcome) -> Options:
    """The options for the document after one that is done."""
    if not options.continuous or outcome.numbers is None:
        return options
    return replace(options, marks=replace(options.marks, start=outcome.numbers[1] + 1))


# ---- the process ---------------------------------------------------------------


def _main(connection, stop, tasks: list[Task], options: Options, language: str) -> None:
    try:
        i18n.use(language)
        if says_total(options) and not options.marks.pages_in_all:
            pages = sum(_pages_to_number(task, options.marks.first) for task in tasks)
            total = options.marks.start + pages - 1
            connection.send(("total", total))
            options = replace(options, marks=replace(options.marks, pages_in_all=total))
        for index, task in enumerate(tasks):
            if stop.is_set():
                break
            connection.send(("start", index))

            def step(done: int, total: int) -> bool:
                connection.send(("page", done, total))
                return not stop.is_set()

            try:
                outcome = do_one(
                    task, options, step, lambda path: connection.send(("writing", path))
                )
            except Stopped:
                break
            connection.send(("done", outcome))
            options = going_on(options, outcome)
        connection.send(("end",))
    except (BrokenPipeError, EOFError, OSError):
        pass  # ended from the other side
    finally:
        connection.close()


class ManyFiles:
    """The whole batch being done. ``poll()`` often; ``finished`` when over."""

    def __init__(self, tasks: Iterable[Task], options: Options) -> None:
        self.tasks = [replace(task, path=Path(task.path)) for task in tasks]
        self.options = options
        self.outcomes: list[Outcome] = []
        self.pages: tuple[int, int] | None = None  # of the document being done
        self.stopped = False
        self.finished = not self.tasks
        self._writing: Path | None = None
        self._stop_by = 0.0
        self._total = 0  # the pages of all of them, if the numbers say it
        self._connection = self._process = self._stop = None
        if self.tasks:
            self._start()

    @property
    def current(self) -> Task | None:
        done = len(self.outcomes)
        return None if self.finished or done >= len(self.tasks) else self.tasks[done]

    def _start(self) -> None:
        context = multiprocessing.get_context("spawn")
        self._connection, sender = context.Pipe(duplex=False)
        self._stop = context.Event()
        rest = self.tasks[len(self.outcomes) :]
        options = self.options
        for outcome in self.outcomes:  # it goes on after one that broke it
            options = going_on(options, outcome)
        if self._total:
            options = replace(options, marks=replace(options.marks, pages_in_all=self._total))
        self._process = context.Process(
            target=_main,
            args=(sender, self._stop, rest, options, i18n.language()),
            daemon=True,
        )
        self._process.start()
        sender.close()

    def poll(self) -> None:
        """Take in what the process has said."""
        if self.finished:
            return
        if self._take():
            return
        if self.stopped and time.monotonic() > self._stop_by:
            self._process.terminate()
            self._end()
        elif not self._process.is_alive() and not self._take():
            self._broken()

    def _take(self) -> bool:
        """What has arrived. True if the whole thing is over (or going on again)."""
        try:
            while self._connection.poll():
                message = self._connection.recv()
                if message[0] == "start":
                    self.pages = None
                elif message[0] == "page":
                    self.pages = message[1:]
                elif message[0] == "total":
                    self._total = message[1]
                elif message[0] == "writing":
                    self._writing = message[1]
                elif message[0] == "done":
                    self.outcomes.append(message[1])
                    self.pages = self._writing = None
                elif message[0] == "end":
                    self._end()
                    return True
        except (EOFError, OSError):
            self._process.join(timeout=2)
            self._broken()
            return True
        return False

    def _broken(self) -> None:
        """The process ended without finishing: the document it was with."""
        self._tidy()
        if self.stopped or len(self.outcomes) >= len(self.tasks):
            self._end()
            return
        self.outcomes.append(
            Outcome(self.tasks[len(self.outcomes)].path, FAILED, details="the process stopped")
        )
        self._connection.close()
        if len(self.outcomes) >= len(self.tasks):
            self.finished = True
            return
        self._start()

    def stop(self) -> None:
        """Stop as soon as it can: at the end of the page, or of what cannot
        be cut in the middle. Then ``poll`` until ``finished``."""
        if not self.finished and not self.stopped:
            self.stopped = True
            self._stop_by = time.monotonic() + STOP_SECONDS
            self._stop.set()

    def _end(self) -> None:
        self.finished = True
        self._process.join(timeout=2)
        if self._process.is_alive():
            self._process.terminate()
            self._process.join(timeout=2)
        with contextlib.suppress(OSError):
            self._connection.close()
        self._tidy()

    def _tidy(self) -> None:
        """Take away what was half written."""
        from app.core.saving import temp_path_for

        path, self._writing = self._writing, None
        if path is None:
            return
        for left in (path.with_name(f".{path.name}.tmp"), temp_path_for(path)):
            with contextlib.suppress(OSError):
                left.unlink(missing_ok=True)
