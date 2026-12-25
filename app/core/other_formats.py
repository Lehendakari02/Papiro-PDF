"""Opening documents that are not PDF: Word, e-books, XPS, text and pictures.

Each one is written as a PDF in a temporary folder and that PDF is what the
program shows, so everything works on it as on any other (highlighting,
notes, search, signing…). The original file is never changed: keeping the
work means «Guardar como», which offers the same name ending in ``.pdf``.

What a file is comes from what is inside it, not from its name: an academy
uploaded a Word document called «Tema.docx.pdf», which Windows, the browsers
and the PDF readers all took for a broken PDF. Here it opens as what it is.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
import shutil
import tempfile
import time
import zipfile
from collections.abc import Iterable
from pathlib import Path

import pymupdf

from app.core import ole
from app.core.i18n import N_

PDF = "pdf"
WORD = "word"  # .docx (Word 2007 and later)
OLD_WORD = "old_word"  # .doc (Word 97-2003)
EXCEL = "excel"  # .xlsx, .xls
POWERPOINT = "powerpoint"  # .pptx, .ppt
ODT = "odt"  # .odt (LibreOffice, OpenOffice)
RTF = "rtf"  # .rtf (WordPad and many old programs)
EBOOK = "ebook"  # .epub, .mobi, .fb2
XPS = "xps"  # .xps, .oxps (Windows' own format for printing to a file)
COMICS = "comics"  # .cbz: pictures in a zip, a page each
TEXT = "text"  # .txt
PICTURE = "picture"  # .jpg, .png, .tif, .bmp, .gif, .webp…
UNKNOWN = "unknown"

CONVERTED_FOLDER = "Papiro PDF convertidos"  # in the temporary folder of Windows
FORGET_CONVERTED_HOURS = 24.0  # unused for a day: deleted when the program starts

# How each is called to the user, in a sentence such as «Abierto un {0}»
# (translated where it is shown).
NAMES = {
    WORD: N_("documento de Word"),
    OLD_WORD: N_("documento de Word"),
    EXCEL: N_("libro de Excel"),
    POWERPOINT: N_("presentación de PowerPoint"),
    ODT: N_("documento de LibreOffice"),
    RTF: N_("documento RTF"),
    EBOOK: N_("libro electrónico"),
    XPS: N_("documento XPS"),
    COMICS: N_("cómic"),
    TEXT: N_("archivo de texto"),
    PICTURE: N_("imagen"),
}

# The names the open window and dropping files accept (besides .pdf).
SUFFIXES = {
    WORD: (".docx", ".docm", ".dotx", ".dotm"),
    OLD_WORD: (".doc", ".dot"),
    EXCEL: (".xlsx", ".xlsm", ".xltx", ".xltm", ".xls", ".xlt"),
    POWERPOINT: (".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".ppt", ".pps", ".pot"),
    ODT: (".odt", ".ott"),
    RTF: (".rtf",),
    EBOOK: (".epub", ".mobi", ".fb2"),
    XPS: (".xps", ".oxps"),
    COMICS: (".cbz",),
    TEXT: (".txt",),
    PICTURE: (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp", ".jxr"),
}

TEXT_LIMIT = 50 * 1024 * 1024  # a text file bigger than this is not notes


class ConvertError(Exception):
    """The document could not be turned into a PDF."""


def open_suffixes() -> tuple[str, ...]:
    """Every name ending the program opens, PDF first."""
    found = [".pdf"]
    for suffixes in SUFFIXES.values():
        found.extend(suffixes)
    return tuple(found)


def open_filter() -> str:
    """The patterns for the open window, as «*.pdf *.docx …»."""
    return " ".join(f"*{suffix}" for suffix in open_suffixes())


def is_empty(path: str | Path) -> bool:
    """True for a file that exists but has nothing inside (0 bytes): a download
    or a copy that did not finish. It deserves its own message (R.6)."""
    try:
        return Path(path).is_file() and Path(path).stat().st_size == 0
    except OSError:
        return False


def kind_of(path: str | Path) -> str:
    """What the file is, from its first bytes (and, for plain text, its name)."""
    path = Path(path)
    try:
        with path.open("rb") as file:
            head = file.read(4096)
    except OSError:
        return UNKNOWN
    if b"%PDF-" in head[:1024]:
        return PDF
    if head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"{\\rtf"):
        return RTF
    if head.startswith(b"PK\x03\x04"):
        return _kind_of_zip(path)
    if head.startswith(ole.MAGIC):
        return _kind_of_compound(path)
    if head[:4] in (b"\x89PNG", b"GIF8", b"II*\x00", b"MM\x00*") or head.startswith(
        b"\xff\xd8\xff"
    ):
        return PICTURE
    if head.startswith(b"BM") and len(head) > 14:
        return PICTURE
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return PICTURE
    if head[60:68] in (b"BOOKMOBI", b"TEXtREAd"):
        return EBOOK
    stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"<?xml") and b"<FictionBook" in head:
        return EBOOK
    suffix = path.suffix.lower()
    if suffix in SUFFIXES[TEXT] and _looks_like_text(head):
        return TEXT
    return UNKNOWN


def _kind_of_zip(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as package:
            names = package.namelist()
            mimetype = b""
            if "mimetype" in names:
                with contextlib.suppress(KeyError, OSError, zipfile.BadZipFile):
                    mimetype = package.read("mimetype")[:100].strip()
    except (zipfile.BadZipFile, OSError, ValueError):
        return UNKNOWN
    if any(name.startswith("word/") for name in names):
        return WORD
    if any(name.startswith("xl/") for name in names):
        return EXCEL
    if any(name.startswith("ppt/") for name in names):
        return POWERPOINT
    if mimetype in (
        b"application/vnd.oasis.opendocument.text",
        b"application/vnd.oasis.opendocument.text-template",
    ):
        return ODT
    if mimetype == b"application/epub+zip":
        return EBOOK
    if any(name.lower().startswith(("documents/", "fixeddocseq.fdseq")) for name in names) or (
        "FixedDocumentSequence.fdseq" in names
    ):
        return XPS
    if path.suffix.lower() == ".cbz" or (
        names and all(re.search(r"\.(jpe?g|png|gif|webp|bmp)$|/$", n, re.I) for n in names)
    ):
        return COMICS
    return UNKNOWN


def _kind_of_compound(path: Path) -> str:
    """Old Office documents, and new ones kept with a password (which are a
    compound file with the document locked inside: told apart by the name)."""
    try:
        compound = ole.OleFile.open(path)
    except ole.OleError:
        return UNKNOWN
    if compound.exists("WordDocument"):
        return OLD_WORD
    if compound.exists("Workbook") or compound.exists("Book"):
        return EXCEL
    if compound.exists("PowerPoint Document"):
        return POWERPOINT
    if compound.exists("EncryptedPackage"):
        suffix = path.suffix.lower()
        for kind in (WORD, EXCEL, POWERPOINT):
            if suffix in SUFFIXES[kind]:
                return kind
    return UNKNOWN


def _looks_like_text(head: bytes) -> bool:
    if b"\x00" in head:
        return head.startswith((b"\xff\xfe", b"\xfe\xff"))  # UTF-16 has zeros
    return True


def suggested_pdf_name(original: str | Path) -> str:
    """«Tema 5.docx» → «Tema 5.pdf». A name with two endings, such as
    «Tema 5.docx.pdf» (a Word document named as a PDF), loses both."""
    name = Path(original).name
    lowered = name.lower()
    for suffix in sorted(open_suffixes(), key=len, reverse=True):
        if lowered.endswith(suffix) and len(name) > len(suffix):
            name = name[: -len(suffix)]
            lowered = name.lower()
            break
    for suffix in sorted(open_suffixes(), key=len, reverse=True):
        if lowered.endswith(suffix) and len(name) > len(suffix):
            name = name[: -len(suffix)]
            break
    return f"{name}.pdf"


def converted_folder() -> Path:
    """Where the PDFs made from other documents are written: a temporary folder
    (they are copies; the user keeps one with «Guardar como»)."""
    folder = Path(tempfile.gettempdir()) / CONVERTED_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def forget_converted(
    hours: float = FORGET_CONVERTED_HOURS,
    keep: Iterable[str | Path] = (),
    now: float | None = None,
) -> int:
    """Delete the PDFs made from other documents that nobody has used for
    ``hours`` (task R.6: the temporary folder grew for ever). A folder holding
    one of ``keep`` (a PDF with changes waiting in the recovery journal) stays.
    Returns how many folders went. One still open in another program stays
    until the next time."""
    root = Path(tempfile.gettempdir()) / CONVERTED_FOLDER
    now = time.time() if now is None else now
    kept = {Path(path).absolute().parent for path in keep}
    gone = 0
    try:
        folders = [folder for folder in root.iterdir() if folder.is_dir()]
    except OSError:
        return 0
    for folder in folders:
        try:
            if folder.absolute() in kept or now - folder.stat().st_mtime < hours * 3600:
                continue
            shutil.rmtree(folder)
            gone += 1
        except OSError:
            continue  # still open somewhere: next time
    return gone


def converted_path(original: str | Path) -> Path:
    """A PDF of its own for ``original``, in the temporary folder, with its name.

    Each original gets its own subfolder (from its full path and when it was
    last changed), so two «Tema 1.docx» from different folders do not mix,
    and the tab shows the usual name.
    """
    original = Path(original).absolute()
    try:
        changed = original.stat().st_mtime_ns
    except OSError:
        changed = 0
    key = hashlib.sha1(f"{original}|{changed}".encode()).hexdigest()[:12]
    folder = converted_folder() / key
    folder.mkdir(parents=True, exist_ok=True)
    return folder / suggested_pdf_name(original)


def new_document_path(name: str) -> Path:
    """A place of its own in the temporary folder for a new document that has
    not been saved yet."""
    folder = Path(tempfile.mkdtemp(prefix="nuevo-", dir=converted_folder()))
    return folder / name


def convert(
    source: str | Path, target: str | Path, kind: str | None = None, use_apps: bool = True
) -> int:
    """Write ``source`` as the PDF ``target``. Returns how many pages it has.

    Old Word documents, Excel books and PowerPoint presentations are written
    by Office or LibreOffice when the computer has them (and ``use_apps``),
    so they look exactly as there; if not, with the program's own readers.
    Raises ``ConvertError`` if it cannot be read.
    """
    source, target = Path(source), Path(target)
    kind = kind or kind_of(source)
    temporary = target.with_name(f".{target.name}.tmp")
    try:
        if kind in (WORD, ODT, RTF):
            from app.core import odt_import, rtf_import, word_import

            how = {WORD: word_import, ODT: odt_import, RTF: rtf_import}[kind]
            try:
                pages = how.convert(source, temporary)
            except word_import.WordImportError as error:
                raise ConvertError(str(error)) from error
            except Exception as error:  # a document made in a way never seen
                raise ConvertError(f"{type(error).__name__}: {error}") from error
        elif kind in (OLD_WORD, EXCEL, POWERPOINT):
            pages = _convert_office(source, temporary, kind, use_apps)
        elif kind in (EBOOK, XPS, COMICS, TEXT, PICTURE):
            pages = _convert_with_mupdf(source, temporary, kind)
        else:
            raise ConvertError(f"{source.name}: not a document this program opens")
        temporary.replace(target)
        return pages
    finally:
        with contextlib.suppress(OSError):
            temporary.unlink()


_OFFICE = {
    OLD_WORD: ("Word.Application", ".doc"),
    EXCEL: ("Excel.Application", ".xls"),
    POWERPOINT: ("PowerPoint.Application", ".ppt"),
}


def _convert_office(source: Path, target: Path, kind: str, use_apps: bool) -> int:
    """Office, then LibreOffice, then the program's own readers."""
    from app.core import (
        doc_import,
        office_apps,
        ppt_import,
        pptx_import,
        sheet_import,
        word_import,
    )

    zipped = zipfile.is_zipfile(source)
    if use_apps:
        program, suffix = _OFFICE[kind]
        if zipped:
            suffix += "x"
        for attempt in (
            lambda: office_apps.convert_with_office(program, source, target),
            lambda: office_apps.convert_with_libreoffice(source, target, suffix),
        ):
            try:
                attempt()
            except office_apps.AppError:
                continue
            with contextlib.suppress(Exception), pymupdf.open(target) as written:
                if written.page_count:
                    return written.page_count
    if kind == OLD_WORD:
        how = doc_import.convert
    elif kind == EXCEL:
        how = sheet_import.convert
    else:
        how = pptx_import.convert if zipped else ppt_import.convert
    try:
        return how(source, target)
    except word_import.WordImportError as error:
        raise ConvertError(str(error)) from error
    except Exception as error:  # a document made in a way never seen
        raise ConvertError(f"{type(error).__name__}: {error}") from error


def _convert_with_mupdf(source: Path, target: Path, kind: str) -> int:
    """Formats MuPDF reads by itself: it writes them as PDF too."""
    filetypes = {EBOOK: None, XPS: "xps", COMICS: "cbz", TEXT: "txt", PICTURE: None}
    try:
        if kind == TEXT:
            if source.stat().st_size > TEXT_LIMIT:
                raise ConvertError("text file too big")
            doc = pymupdf.open("txt", _text_as_utf8(source.read_bytes()))
        else:
            doc = pymupdf.open(source, filetype=filetypes[kind])
        with doc:
            if not doc.is_pdf and doc.is_reflowable:
                doc.layout(width=595.3, height=841.9, fontsize=11)  # A4, comfortable to read
            data = doc.convert_to_pdf()
            toc = doc.get_toc(simple=False) if kind != PICTURE else []
        with pymupdf.open("pdf", data) as written:
            if written.page_count == 0:
                raise ConvertError("no pages")
            if toc:
                with contextlib.suppress(Exception):
                    written.set_toc(toc)
            if kind == PICTURE:
                return _pictures_on_pages(written, target)
            written.save(target, garbage=3, deflate=True)
            return written.page_count
    except ConvertError:
        raise
    except Exception as error:  # PyMuPDF raises several unrelated error types
        raise ConvertError(f"{source.name}: {error}") from error


def _pictures_on_pages(pictures: pymupdf.Document, target: Path) -> int:
    """A photo of a phone has thousands of pixels, and MuPDF makes a page as
    big as a door of it: each picture goes on a page the size of an A4 sheet
    at most (the same shape as the picture), as Acrobat does."""
    with pymupdf.open() as pages:
        for picture in pictures:
            rect = picture.rect
            scale = min(1.0, 841.9 / max(rect.width, rect.height))
            page = pages.new_page(width=rect.width * scale, height=rect.height * scale)
            page.show_pdf_page(page.rect, pictures, picture.number)
        pages.save(target, garbage=3, deflate=True)
        return pages.page_count


def _text_as_utf8(data: bytes) -> bytes:
    """Text from Windows is often not UTF-8 (Notepad's old «ANSI»)."""
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    with contextlib.suppress(UnicodeDecodeError):
        return data.decode(encoding).encode("utf-8-sig")  # the mark: MuPDF reads it as UTF-8
    return data.decode("cp1252", errors="replace").encode("utf-8-sig")
