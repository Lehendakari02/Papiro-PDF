"""Opening PDF files and reading their basic facts."""

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.core import page_numbers
from app.core.attachments import document_files
from app.core.page_marks import has_marks
from app.core.xfa import XfaKind, xfa_kind


class PdfOpenError(Exception):
    """The file could not be opened as a PDF (missing, damaged or not a PDF)."""


class NotPdfError(PdfOpenError):
    """The file holds something else (a picture, a web page…) under a PDF name.

    MuPDF looks at what a file holds and opens a picture or a web page even
    when asked for a PDF; such a document has no PDF objects, and asking it
    for them closes the whole program.
    """


@dataclass(frozen=True)
class DocumentInfo:
    """Basic facts about a PDF file."""

    path: Path
    page_count: int
    needs_password: bool


def read_document_info(path: str | Path) -> DocumentInfo:
    """Open the PDF at ``path`` just long enough to read its basic facts.

    Raises ``PdfOpenError`` instead of letting library errors escape, so callers
    can show a friendly message and the program never closes on a bad file.
    """
    path = Path(path)
    if not path.is_file():
        raise PdfOpenError(f"File not found: {path}")
    try:
        with pymupdf.open(path, filetype="pdf") as doc:
            if not doc.is_pdf:
                raise NotPdfError(f"{path.name} is not a PDF")
            return DocumentInfo(
                path=path,
                page_count=doc.page_count,
                needs_password=bool(doc.needs_pass),
            )
    except PdfOpenError:
        raise
    except Exception as exc:  # PyMuPDF raises several unrelated error types
        raise PdfOpenError(f"Cannot open {path.name}: {exc}") from exc


@dataclass(frozen=True)
class PageSize:
    """Size of a page in points (1/72 inch), as it is shown (rotation applied)."""

    width: float
    height: float


class PdfDocument:
    """The facts of a PDF the interface needs to lay out its pages.

    A protected file needs its ``password``; without the right one the document
    says ``needs_password`` and shows no pages.

    The file is read and closed at once: it is not kept open here. Drawing the
    pages is done elsewhere (``app.core.render_service``), in a separate
    process, so this object stays cheap and never blocks the window, and the
    program does not hold the file while other programs want to change it.
    """

    def __init__(self, path: str | Path, password: str | None = None) -> None:
        self.path = Path(path)
        if not self.path.is_file():
            raise PdfOpenError(f"File not found: {self.path}")
        self._sizes: list[PageSize] = []
        # The password that opened the file, kept only in memory while it is open.
        self.password: str | None = None
        # An Adobe LiveCycle form (XFA), which only Adobe Reader fills well.
        self.xfa: XfaKind | None = None
        # Page numbers or a watermark this program put (task O.9).
        self.page_marks = False
        # What the files attached to the document itself are called (task O.11).
        self.attachments: tuple[str, ...] = ()
        # The numbers the document gives its pages («i», «ii», «A-1»…), one per
        # page; empty when it gives none or they are the usual 1, 2, 3…
        self.page_labels: tuple[str, ...] = ()
        try:
            with pymupdf.open(self.path, filetype="pdf") as doc:
                if not doc.is_pdf:
                    raise NotPdfError(f"{self.path.name} is not a PDF")
                self.needs_password = bool(doc.needs_pass)
                if self.needs_password and password and doc.authenticate(password):
                    self.needs_password = False
                    self.password = password
                if not self.needs_password:  # a locked file does not show its pages
                    self._sizes = [PageSize(page.rect.width, page.rect.height) for page in doc]
                    self.xfa = xfa_kind(doc)
                    self.page_marks = has_marks(doc)
                    self.attachments = document_files(doc)
                    self.page_labels = page_numbers.texts(doc)
        except PdfOpenError:
            raise
        except Exception as exc:  # PyMuPDF raises several unrelated error types
            raise PdfOpenError(f"Cannot open {self.path.name}: {exc}") from exc
        if not self.needs_password and not self._sizes:
            # A file cut short "opens" after being repaired, but with nothing inside.
            raise PdfOpenError(f"{self.path.name} has no pages: it is damaged or incomplete")

    @property
    def page_count(self) -> int:
        return len(self._sizes)

    def page_sizes(self) -> list[PageSize]:
        """Sizes of all pages."""
        return self._sizes

    def close(self) -> None:
        """Nothing to release: kept so callers can treat it as an open document."""

    def __enter__(self) -> "PdfDocument":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def engine_version() -> str:
    """Return the version of the PDF engine, for the error report and "About"."""
    return pymupdf.VersionBind
