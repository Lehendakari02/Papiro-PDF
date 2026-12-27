"""Getting a PDF ready to send («Preparar para enviar»): to an e-government
portal (sede electrónica) or by mail.

One step, on a new copy (the document does not change):

- **Fix what is filled in** (flatten the form): the values become part of the
  page, the same in every program, and nobody can change them by mistake. A
  hybrid XFA form loses its XFA copy of the data too, so Adobe shows what is
  on the page. A dynamic XFA form cannot be prepared here (its pages are only
  «Please wait…»): ``DynamicXfa``.
- **Fix notes, marks, signatures and stamps** on the page (optional).
- **Remove hidden data**: author, program, title and dates, the XML metadata,
  the versions of the file kept inside it (each incremental save leaves the
  old one behind), scripts, thumbnails, private data of other programs
  (PieceInfo) and, for what stays as an annotation, the name of who made it.
  Attached files only if asked: an e-invoice needs its XML.
- **Under a maximum size**: if the copy weighs more, its photos and scanned
  pages are made lighter step by step (150, 120, 100, 80 and 72 points per
  inch). If it still does not fit, the smallest copy is kept and the report
  says so (``Report.over_limit``): then the document has to be split.

A PDF that asks for a password to open is prepared without it (portals do not
accept them); one whose author only restricts some things keeps its
protection, as «Comprimir» does. A copy made this way is never signed:
rewriting a PDF ends the validity of its signatures, so it is signed after.
Nothing is ever done to the hidden text of a recognised (OCR) page: it is
what makes the copy searchable.
"""

import os
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.core import attachments as attached
from app.core import page_marks
from app.core.combine import CombineError, Source, _open
from app.core.compress import WORTH_IT, picture_options
from app.core.pdfa import Outcome, make_pdfa, set_colour
from app.core.protection import protection_apart, state_of

MEGABYTE = 1_000_000  # portals count sizes this way: the stricter of the two
# Steps to make the pictures lighter when the copy is too big:
# (points per inch, JPEG quality).
PICTURE_STEPS = ((150, 75), (120, 65), (100, 60), (80, 55), (72, 45))

# Kinds of hidden data, as ``Findings.hidden`` and ``Report.removed`` name them.
AUTHOR = "autor"
PROGRAM = "programa"
TITLE = "titulo"
DATES = "fechas"
XML_METADATA = "metadatos_xml"
OLD_VERSIONS = "versiones"
SCRIPTS = "javascript"
THUMBNAILS = "miniaturas"
PRIVATE_DATA = "datos_de_programas"
ANNOTATION_AUTHORS = "autores_de_notas"
ATTACHMENTS = "adjuntos"

_SCRIPT_KEYS = ("OpenAction", "AA")  # in the catalog; checked for JavaScript


class PrepareError(CombineError):
    """The copy cannot be written."""


class ProtectedPdfa(PrepareError):
    """A document its author protected cannot be PDF/A (PDF/A allows no
    encryption, and the protection is not ours to take away)."""

    def __init__(self) -> None:
        super().__init__("a protected document cannot be made PDF/A")


class DynamicXfa(PrepareError):
    """A dynamic XFA form: only Adobe Reader builds its pages."""

    def __init__(self) -> None:
        super().__init__("a dynamic XFA form cannot be prepared here")


@dataclass(frozen=True)
class Options:
    flatten_form: bool = True
    flatten_annotations: bool = True
    hidden_data: bool = True
    attachments: bool = False  # also take out the attached files
    max_size: int | None = None  # bytes; None: no limit
    pdfa: bool = False  # a PDF/A-2b copy (``app.core.pdfa``)

    def as_text(self) -> str:
        """The options in one line, to hand them to another process."""
        return ";".join(
            [
                "1" if self.flatten_form else "0",
                "1" if self.flatten_annotations else "0",
                "1" if self.hidden_data else "0",
                "1" if self.attachments else "0",
                str(self.max_size or 0),
                "1" if self.pdfa else "0",
            ]
        )

    @classmethod
    def from_text(cls, text: str | None) -> "Options":
        try:
            form, notes, hidden, attached, size, pdfa = (text or "").split(";")
            return cls(
                form == "1",
                notes == "1",
                hidden == "1",
                attached == "1",
                int(size) or None,
                pdfa == "1",
            )
        except ValueError:
            return cls()


@dataclass(frozen=True)
class Findings:
    """What the document has that the preparation deals with (for the window)."""

    size: int  # bytes
    fields: int  # form fields
    annotations: int  # notes, marks, signatures, stamps… (not the fields)
    attachments: int
    hidden: tuple[str, ...]  # kinds of hidden data found (AUTHOR…)
    author: str  # the author written in the file, to show it
    old_versions: int
    signed: bool
    xfa: str | None  # "dynamic", "hybrid" or None
    protection: str  # "none", "password" or "restricted"


@dataclass(frozen=True)
class Report:
    target: Path
    before: int  # bytes
    after: int
    fields: int  # fields fixed on the page
    annotations: int  # annotations fixed on the page
    removed: tuple[str, ...]  # kinds of hidden data taken out
    pictures_at: int | None  # points per inch the pictures were left at, if lowered
    over_limit: bool  # the limit could not be reached
    password_removed: bool
    attachments_removed: int = 0
    pdfa: "Outcome | None" = None  # what making it PDF/A did, if asked
    steps: list[str] = field(default_factory=list)  # for the error log only


# ---- looking ---------------------------------------------------------------


def look(source: Source) -> Findings:
    """What ``source`` has, without changing anything."""
    from app.core.save_checks import has_signed_field
    from app.core.xfa import xfa_kind

    doc = _open(source)
    try:
        fields, annotations = _counts(doc)
        hidden, author = _hidden_data(doc)
        if any(annot_author for annot_author in _annotation_authors(doc)):
            hidden.append(ANNOTATION_AUTHORS)
        kind = xfa_kind(doc)
        try:
            signed = doc.get_sigflags() > 0 and has_signed_field(doc)
        except Exception:  # PyMuPDF raises several unrelated error types
            signed = False
        return Findings(
            size=Path(source.path).stat().st_size,
            fields=fields,
            annotations=annotations,
            attachments=attached.count(doc),
            hidden=tuple(hidden),
            author=author,
            old_versions=max(0, doc.version_count - 1),
            signed=signed,
            xfa=kind.value if kind is not None else None,
            protection=state_of(source.path),
        )
    finally:
        doc.close()


def _counts(doc) -> tuple[int, int]:
    import pymupdf

    fields = annotations = 0
    for page in doc:
        fields += sum(1 for _widget in page.widgets())
        for annot in page.annots():
            if annot.type[0] not in (pymupdf.PDF_ANNOT_POPUP, pymupdf.PDF_ANNOT_WIDGET):
                annotations += 1
    return fields, annotations


def _annotation_authors(doc) -> list[str]:
    import pymupdf

    authors = []
    for page in doc:
        for annot in page.annots():
            if annot.type[0] != pymupdf.PDF_ANNOT_POPUP:
                authors.append(annot.info.get("title", ""))
    return authors


def _has_script(doc, xref: int, key: str) -> bool:
    kind, value = doc.xref_get_key(xref, key)
    if kind == "null":
        return False
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    return "JavaScript" in value


def _named_scripts(doc, catalog: int) -> bool:
    """Whether the document has scripts of its own (Names → JavaScript)."""
    kind, value = doc.xref_get_key(catalog, "Names")
    if kind == "xref":
        return doc.xref_get_key(int(value.split()[0]), "JavaScript")[0] != "null"
    return kind == "dict" and "/JavaScript" in value


def _hidden_data(doc) -> tuple[list[str], str]:
    """The kinds of hidden data ``doc`` has (fields aside), and its author."""
    found = []
    info = doc.metadata or {}
    author = (info.get("author") or "").strip()
    if author:
        found.append(AUTHOR)
    if (info.get("creator") or "").strip() or (info.get("producer") or "").strip():
        found.append(PROGRAM)
    if any((info.get(key) or "").strip() for key in ("title", "subject", "keywords")):
        found.append(TITLE)
    if (info.get("creationDate") or "").strip() or (info.get("modDate") or "").strip():
        found.append(DATES)
    catalog = doc.pdf_catalog()
    if doc.xref_get_key(catalog, "Metadata")[0] != "null":
        found.append(XML_METADATA)
    if doc.version_count > 1:
        found.append(OLD_VERSIONS)
    scripts = _named_scripts(doc, catalog) or any(
        _has_script(doc, catalog, key) for key in _SCRIPT_KEYS
    )
    thumbnails = private = False
    for page in doc:
        if doc.xref_get_key(page.xref, "Thumb")[0] != "null":
            thumbnails = True
        if doc.xref_get_key(page.xref, "PieceInfo")[0] != "null":
            private = True
        if _has_script(doc, page.xref, "AA"):
            scripts = True
    if doc.xref_get_key(catalog, "PieceInfo")[0] != "null":
        private = True
    if scripts:
        found.append(SCRIPTS)
    if thumbnails:
        found.append(THUMBNAILS)
    if private:
        found.append(PRIVATE_DATA)
    return found, author


# ---- preparing -------------------------------------------------------------


def prepare(
    source: Source,
    target: Path,
    options: Options | None = None,
    progress: Callable[[str], None] | None = None,
) -> Report:
    """Write into ``target`` the copy of ``source`` ready to send."""
    import pymupdf

    from app.core.xfa import XfaKind, xfa_kind

    options = options or Options()
    target = Path(target)
    if target.resolve() == Path(source.path).resolve():
        raise PrepareError("the copy cannot go over the original")
    before = Path(source.path).stat().st_size
    temporary = target.with_name(f".{target.name}.tmp")
    steps: list[str] = []

    def step(what: str) -> None:
        steps.append(what)
        if progress is not None:
            progress(what)

    doc = _open(source)
    try:
        if xfa_kind(doc) == XfaKind.DYNAMIC and (options.flatten_form or options.pdfa):
            raise DynamicXfa()
        protection = state_of(source.path)
        if options.pdfa and protection == "restricted":
            raise ProtectedPdfa()
        keep_protection = protection == "restricted"
        try:
            hidden, _author = _hidden_data(doc) if options.hidden_data else ([], "")
            fields, annotations = _counts(doc)
            fixed_fields = fields if options.flatten_form else 0
            fixed_notes = annotations if options.flatten_annotations else 0
            kept_notes = options.hidden_data and not options.flatten_annotations
            if kept_notes and any(_annotation_authors(doc)):
                hidden.append(ANNOTATION_AUTHORS)
            step("flatten")
            _flatten(doc, options)
            attachments = 0
            if options.attachments or options.pdfa:  # PDF/A-2 allows no attached files
                names = attached.embedded_names(doc)
                attachments = len(names)
                for name in names:
                    attached.delete_embedded(doc, name)
                _empty_attached_annotations(doc)
            if options.hidden_data:
                step("hidden data")
                _remove_hidden_data(doc, keep_annotations=not options.flatten_annotations)
            outcome = None
            if options.pdfa:
                step("pdfa")
                outcome = make_pdfa(doc, keep_information=not options.hidden_data)
            pages = doc.page_count
            save = {
                "garbage": 4,
                "deflate": True,
                "deflate_images": True,
                "deflate_fonts": True,
                # As in «Comprimir»: a protection kept goes at the end, apart.
                "use_objstms": 0 if keep_protection else 1,
                "encryption": pymupdf.PDF_ENCRYPT_KEEP
                if keep_protection
                else pymupdf.PDF_ENCRYPT_NONE,
            }
            step("write")
            base = doc.tobytes(**save)
            _write_and_check(base, temporary, keep_protection, pages)
            pictures_at = None
            over = options.max_size is not None and temporary.stat().st_size > options.max_size
            if over:
                for resolution, quality in PICTURE_STEPS:
                    step(f"pictures {resolution}")
                    smaller = _lighter(base, resolution, quality, save, options.pdfa)
                    if len(smaller) > temporary.stat().st_size * WORTH_IT:
                        continue  # hardly better than what is already written
                    _write_and_check(smaller, temporary, keep_protection, pages)
                    pictures_at = resolution
                    if temporary.stat().st_size <= options.max_size:
                        break
                over = temporary.stat().st_size > options.max_size
        except (PrepareError, CombineError):
            raise
        except Exception as error:  # PyMuPDF raises several unrelated error types
            raise PrepareError(f"{target.name} cannot be written: {error}") from error
        after = temporary.stat().st_size
        try:
            os.replace(temporary, target)
        except OSError as error:
            raise PrepareError(f"{target.name} cannot be written: {error}") from error
        return Report(
            target=target,
            before=before,
            after=after,
            fields=fixed_fields,
            annotations=fixed_notes,
            removed=tuple(hidden),
            pictures_at=pictures_at,
            over_limit=over,
            password_removed=protection == "password",
            attachments_removed=attachments,
            pdfa=outcome,
            steps=steps,
        )
    finally:
        temporary.unlink(missing_ok=True)
        doc.close()


def _flatten(doc, options: Options) -> None:
    """Make the fields and/or the annotations part of their pages."""
    if not (options.flatten_form or options.flatten_annotations):
        return
    if options.flatten_form:
        for page in doc:
            unseen = []
            for widget in page.widgets():
                if widget.rect.is_empty or widget.rect.is_infinite:
                    # An invisible signature: nothing to fix on the page (and
                    # MuPDF cannot flatten an empty place).
                    unseen.append(widget.xref)
                elif doc.xref_get_key(widget.xref, "AP")[0] == "null":
                    # A field without its drawn look would vanish: drawn first.
                    widget.update()
            for xref in unseen:
                page.delete_widget(page.load_widget(xref))
    doc.bake(annots=options.flatten_annotations, widgets=options.flatten_form)
    if options.flatten_form:
        catalog = doc.pdf_catalog()
        if doc.xref_get_key(catalog, "AcroForm")[0] != "null":
            # Only signature fields could be left: nothing that is filled.
            doc.xref_set_key(catalog, "AcroForm/XFA", "null")
            doc.xref_set_key(catalog, "AcroForm/NeedAppearances", "null")
        doc.xref_set_key(catalog, "NeedsRendering", "null")


def _empty_attached_annotations(doc) -> None:
    """Files attached to a spot of a page (a paperclip) are attachments too."""
    import pymupdf

    for page in doc:
        clips = [
            annot.xref
            for annot in page.annots()
            if annot.type[0] == pymupdf.PDF_ANNOT_FILE_ATTACHMENT
        ]
        for xref in clips:
            page.delete_annot(page.load_annot(xref))


def _remove_hidden_data(doc, keep_annotations: bool) -> None:
    import pymupdf

    doc.set_metadata({})
    doc.del_xml_metadata()
    page_marks.forget_the_old(doc)
    catalog = doc.pdf_catalog()
    doc.xref_set_key(catalog, "PieceInfo", "null")
    if _named_scripts(doc, catalog):
        names = doc.xref_get_key(catalog, "Names")
        if names[0] == "xref":
            doc.xref_set_key(int(names[1].split()[0]), "JavaScript", "null")
        else:
            doc.xref_set_key(catalog, "Names/JavaScript", "null")
    for key in _SCRIPT_KEYS:
        if _has_script(doc, catalog, key):
            doc.xref_set_key(catalog, key, "null")
    for page in doc:
        for key in ("Thumb", "PieceInfo", "Metadata"):
            doc.xref_set_key(page.xref, key, "null")
        if _has_script(doc, page.xref, "AA"):
            doc.xref_set_key(page.xref, "AA", "null")
        if keep_annotations:
            for annot in page.annots():
                if annot.type[0] == pymupdf.PDF_ANNOT_POPUP:
                    continue
                if annot.info.get("title"):
                    doc.xref_set_key(annot.xref, "T", "()")
    # The trailer can point at its own copy of the document information.
    if doc.xref_get_key(-1, "Info")[0] != "null":
        doc.set_metadata({})


def _lighter(base: bytes, resolution: int, quality: int, save: dict, pdfa: bool) -> bytes:
    import pymupdf

    with pymupdf.open(stream=base, filetype="pdf") as doc:
        doc.rewrite_images(options=picture_options(resolution, quality))
        if pdfa:
            # Rewriting the pictures writes their pages' resources again,
            # without the colour profile for printing colours (CMYK).
            set_colour(doc)
        return doc.tobytes(**save)


def _write_and_check(data: bytes, temporary: Path, keep_protection: bool, pages: int) -> None:
    import pymupdf

    temporary.write_bytes(data)
    if keep_protection:
        protection_apart(temporary, None)
    with pymupdf.open(temporary, filetype="pdf") as written:
        if written.needs_pass:
            raise PrepareError("the copy asks for a password")
        if written.page_count != pages:
            raise PrepareError("the copy does not have the same pages")


# ---- names -----------------------------------------------------------------


def portal_name(stem: str) -> str:
    """A file name every portal accepts: no accents, «ñ», spaces or signs
    (several sedes refuse them), at most 60 letters. «Solicitud de beca
    (2026)» → «Solicitud_de_beca_2026»."""
    text = unicodedata.normalize("NFKD", stem)
    text = "".join(letter for letter in text if not unicodedata.combining(letter))
    text = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_-")
    text = re.sub(r"_+", "_", text)[:60].strip("_-")
    return text or "documento"
