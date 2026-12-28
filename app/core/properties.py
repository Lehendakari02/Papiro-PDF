"""The properties of a document (Archivo → Propiedades, Ctrl+D in Acrobat).

What a PDF says about itself: its title, author, subject and key words; the
program that made it and when; the PDF version, the size of its pages, the
letters (fonts) it uses and whether they are inside it; its protection, its
signatures, its form and its attached files.

The title, author, subject and key words can be changed with ``SetInfo``, an
order like any other (see ``app.core.commands``): it goes into the journal, is
saved when the user saves and Deshacer takes it back. It is written in both
places a PDF keeps them: the document information (``/Info``) and, when the
file has it, its XML description (XMP), which Acrobat reads first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

from app.core.commands import CommandError, register_reader

INFO_KEYS = ("title", "author", "subject", "keywords")

# Paper sizes people know by name, in points (width × height, upright).
PAPER = {
    "A0": (2384, 3370),
    "A1": (1684, 2384),
    "A2": (1191, 1684),
    "A3": (842, 1191),
    "A4": (595, 842),
    "A5": (420, 595),
    "Carta": (612, 792),
    "Legal": (612, 1008),
}
PAPER_SLACK = 3  # points: a page made a little off still is an A4


@dataclass(frozen=True)
class FontInfo:
    name: str  # as the PDF calls it, without the six letters of a subset
    kind: str  # "Type1", "TrueType", "Type0"…
    embedded: bool  # inside the file: it looks the same on every computer


@dataclass(frozen=True)
class Properties:
    info: dict[str, str]  # title, author, subject, keywords, creator, producer
    created: str  # «30/11/2026 12:05», or ""
    modified: str
    version: str  # «1.7»
    pages: int
    page_size: str  # of the first page: «A4 vertical, 210 × 297 mm»
    sizes_differ: bool  # not every page is that size
    fonts: tuple[FontInfo, ...]
    encrypted: bool  # protected with a password or with permissions
    permissions: dict[str, bool] = field(default_factory=dict)  # print, copy, change…
    signatures: int = 0
    fields: int = 0
    xfa: bool = False
    attachments: int = 0
    tagged: bool = False  # structure for screen readers (accessible PDF)
    pdfa: str = ""  # «PDF/A-2b» when the file says it is one
    xml_metadata: bool = False
    xml: str = ""  # the XMP as it is (kept by «SetInfo» to undo)


def pdf_date(text: str | None) -> str:
    """A PDF date («D:20261130120500+01'00'») as people read it: «30/11/2026 12:05»."""
    match = re.match(r"(?:D:)?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?", (text or "").strip())
    if not match:
        return ""
    year, month, day, hour, minute = match.groups()
    shown = f"{day or '01'}/{month or '01'}/{year}"
    if hour is not None:
        shown += f" {hour}:{minute or '00'}"
    return shown


def known_paper(width: float, height: float) -> str:
    """The name of a paper size, whichever way it lies, or "" if it has none."""
    short, long = sorted((width, height))
    for name, (paper_short, paper_long) in PAPER.items():
        if abs(short - paper_short) <= PAPER_SLACK and abs(long - paper_long) <= PAPER_SLACK:
            return name
    return ""


def paper_name(width: float, height: float) -> str:
    """«A4 vertical, 210 × 297 mm», «Carta horizontal, 279 × 216 mm», «150 × 100 mm»."""
    millimetres = f"{round(width * 25.4 / 72)} × {round(height * 25.4 / 72)} mm"
    name = known_paper(width, height)
    if not name:
        return millimetres
    way = "vertical" if height >= width else "horizontal"
    return f"{name} {way}, {millimetres}"


def _font_name(name: str) -> str:
    return name.split("+", 1)[1] if re.match(r"^[A-Z]{6}\+", name) else name


def _fonts(doc, most_pages: int = 500) -> tuple[FontInfo, ...]:
    seen: dict[str, FontInfo] = {}
    for number in range(min(doc.page_count, most_pages)):
        try:
            found = doc.get_page_fonts(number, full=False)
        except Exception:  # a damaged page: the others still count
            continue
        for xref, ending, kind, base_name, _ref, _encoding in found:
            name = _font_name(base_name or "")
            if not name or name in seen:
                continue
            seen[name] = FontInfo(name, kind or "", bool(ending) and ending != "n/a")
            del xref
    return tuple(sorted(seen.values(), key=lambda font: font.name.lower()))


def _permissions(doc) -> dict[str, bool]:
    import pymupdf

    allowed = doc.permissions
    return {
        "print": bool(allowed & pymupdf.PDF_PERM_PRINT),
        "copy": bool(allowed & pymupdf.PDF_PERM_COPY),
        "change": bool(allowed & pymupdf.PDF_PERM_MODIFY),
        "annotate": bool(allowed & pymupdf.PDF_PERM_ANNOTATE),
        "fill": bool(allowed & pymupdf.PDF_PERM_FORM),
    }


def _pdfa(xml: str) -> str:
    part = re.search(r"pdfaid:part\s*(?:=\s*[\"']|>)\s*(\d)", xml)
    if not part:
        return ""
    level = re.search(r"pdfaid:conformance\s*(?:=\s*[\"']|>)\s*([A-Za-z])", xml)
    return f"PDF/A-{part.group(1)}{level.group(1).lower() if level else ''}"


def read_properties(doc) -> Properties:
    """Everything the window shows, from the open document. Never raises for a
    damaged part: what cannot be read is left empty."""
    from app.core.attachments import embedded_names
    from app.core.xfa import xfa_kind

    meta = doc.metadata or {}
    info = {
        key: (meta.get(key) or "").strip()
        for key in ("title", "author", "subject", "keywords", "creator", "producer")
    }
    version = ""
    with _quiet():
        version = (meta.get("format") or "").replace("PDF", "").strip()
    size, differ = "", False
    with _quiet():
        first = doc[0].rect
        size = paper_name(first.width, first.height)
        differ = any(
            abs(page.rect.width - first.width) > PAPER_SLACK
            or abs(page.rect.height - first.height) > PAPER_SLACK
            for page in doc
        )
    signatures = fields = attachments = 0
    with _quiet():
        for page in doc:
            for widget in page.widgets() or ():
                fields += 1
                if widget.field_type == 6 and widget.field_value:  # a signature put
                    signatures += 1
    with _quiet():
        attachments = len(embedded_names(doc))
    xml, tagged = "", False
    with _quiet():
        xml = doc.get_xml_metadata() or ""
    with _quiet():
        catalog = doc.pdf_catalog()
        tagged = doc.xref_get_key(catalog, "StructTreeRoot")[0] != "null"
    permissions: dict[str, bool] = {}
    with _quiet():
        permissions = _permissions(doc)
    xfa = False
    with _quiet():
        xfa = xfa_kind(doc) is not None
    return Properties(
        info=info,
        created=pdf_date(meta.get("creationDate")),
        modified=pdf_date(meta.get("modDate")),
        version=version,
        pages=doc.page_count,
        page_size=size,
        sizes_differ=differ,
        fonts=_fonts(doc),
        encrypted=bool(doc.is_encrypted or meta.get("encryption")),
        permissions=permissions,
        signatures=signatures,
        fields=fields - signatures,
        xfa=xfa,
        attachments=attachments,
        tagged=tagged,
        pdfa=_pdfa(xml),
        xml_metadata=bool(xml.strip()),
        xml=xml,
    )


class _quiet:
    """``with _quiet():`` – a part of the document that cannot be read is
    simply left out of the properties."""

    def __enter__(self):
        return self

    def __exit__(self, kind, _value, _traceback) -> bool:
        return kind is not None and issubclass(kind, Exception)


# ---- changing the title, author, subject and key words ----------------------

# Where the XMP keeps each one: (element, kind of list). The first entry of
# the list is the one every program shows.
_XMP_PLACES = {
    "title": ("dc:title", "rdf:Alt"),
    "author": ("dc:creator", "rdf:Seq"),
    "subject": ("dc:description", "rdf:Alt"),
}


def _xmp_with(xml: str, key: str, value: str) -> str:
    """``xml`` with ``key`` set to ``value`` where the XMP already has it."""
    if key == "keywords":
        xml = re.sub(
            r"(<pdf:Keywords>)(.*?)(</pdf:Keywords>)",
            lambda m: m.group(1) + escape(value) + m.group(3),
            xml,
            count=1,
            flags=re.DOTALL,
        )
        return re.sub(
            r"(pdf:Keywords\s*=\s*\")([^\"]*)(\")",
            lambda m: m.group(1) + escape(value, {'"': "&quot;"}) + m.group(3),
            xml,
            count=1,
        )
    element, _list = _XMP_PLACES[key]
    pattern = rf"(<{element}\b[^>]*>.*?<rdf:li\b[^>]*>)(.*?)(</rdf:li>)"
    return re.sub(
        pattern,
        lambda m: m.group(1) + escape(value) + m.group(3),
        xml,
        count=1,
        flags=re.DOTALL,
    )


@dataclass(frozen=True)
class SetInfo:
    """Change the title, author, subject and key words of the document.

    ``before`` and ``after`` hold the four texts; ``xml_before`` is the XMP as
    it was, so Deshacer puts back exactly that.
    """

    before: tuple[str, str, str, str]
    after: tuple[str, str, str, str]
    xml_before: str = ""

    def pages(self) -> list[int]:
        return []  # no page looks different

    def _write(self, doc, values: tuple[str, str, str, str], xml: str | None) -> None:
        meta = dict(doc.metadata or {})
        meta.pop("format", None)
        meta.pop("encryption", None)
        meta.update(dict(zip(INFO_KEYS, values, strict=True)))
        doc.set_metadata(meta)
        if xml is not None:
            doc.set_xml_metadata(xml)

    def apply(self, doc) -> list[int]:
        try:
            xml = doc.get_xml_metadata() or ""
            if xml.strip():
                for key, value in zip(INFO_KEYS, self.after, strict=True):
                    xml = _xmp_with(xml, key, value)
                self._write(doc, self.after, xml)
            else:
                self._write(doc, self.after, None)
        except Exception as error:  # PyMuPDF raises several unrelated error types
            raise CommandError(f"cannot change the properties: {error}") from error
        return []

    def undo(self, doc) -> list[int]:
        try:
            self._write(doc, self.before, self.xml_before if self.xml_before.strip() else None)
        except Exception as error:
            raise CommandError(f"cannot put the properties back: {error}") from error
        return []

    def to_dict(self) -> dict:
        return {
            "what": "set_info",
            "before": list(self.before),
            "after": list(self.after),
            "xml_before": self.xml_before,
        }

    @classmethod
    def from_dict(cls, data: dict) -> SetInfo:
        def four(values) -> tuple[str, str, str, str]:
            a, b, c, d = (str(value) for value in values)
            return (a, b, c, d)

        return cls(four(data["before"]), four(data["after"]), str(data.get("xml_before", "")))


register_reader("set_info", SetInfo.from_dict)
