"""Look at the signatures a PDF already has: who signed, when, and whether the
signature still holds.

Everything is checked on this computer, without the internet (principle 1):
- the signature matches the document as it was signed (nobody has changed
  those bytes), and what was added afterwards (more signatures, filled fields,
  annotations, or real changes);
- whether the certificate comes from an authority this computer trusts (the
  ones Windows trusts, which include the FNMT and the DNIe ones when their
  roots are installed).

It does not ask whether the certificate was revoked: that needs the internet.
For the official check there is VALIDe, and the window says so.
"""

import contextlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# What happened to the document after a signature.
UNCHANGED = "sin cambios"  # the signature covers the whole file
MORE_SIGNATURES = "mas firmas"  # only other signatures or validation data were added
FORM_FILLED = "campos"  # fields filled in or more signatures added afterwards (allowed)
ANNOTATED = "anotaciones"  # annotations were added (usually allowed)
CHANGED = "cambiado"  # the document was really changed after signing

# What a signature that sets it lets be done after it (it certifies or locks).
ANYTHING_USUAL = 0  # it says nothing: filling in, signing and notes are accepted
NOTHING = 1  # the document is closed
FILLING_IN = 2  # filling in fields and signing
FILLING_IN_AND_NOTES = 3


@dataclass(frozen=True)
class SignatureReport:
    field: str
    signer: str
    issuer: str
    signed_at: datetime | None
    timestamped: bool
    intact: bool  # the signed bytes are exactly as signed and the maths holds
    trusted: bool  # the certificate comes from an authority this computer trusts
    after: str  # one of UNCHANGED, MORE_SIGNATURES, FORM_FILLED, ANNOTATED, CHANGED
    page: int | None = None  # where it is seen, if it is visible
    problem: str = ""  # it could not be checked at all
    permits: int = ANYTHING_USUAL  # what it lets be done after it

    @property
    def overstepped(self) -> bool:
        """Something was added afterwards that this signature does not permit."""
        forbidden = {
            NOTHING: (FORM_FILLED, ANNOTATED, CHANGED),
            FILLING_IN: (ANNOTATED, CHANGED),
        }.get(self.permits, (CHANGED,))
        return self.after in forbidden

    @property
    def good(self) -> bool:
        """Intact, nothing serious changed afterwards and from a known authority."""
        return self.intact and self.trusted and not self.overstepped and not self.problem


def trusted_roots() -> list:
    """The root authorities this computer trusts (Windows' list), as asn1crypto
    certificates. Elsewhere, none."""
    from asn1crypto import x509

    from app.core import windows_store

    if not windows_store.is_available():
        return []
    roots = []
    try:
        found = windows_store.store_certificates(windows_store.ROOT_STORE)
    except windows_store.StoreError:
        return []
    for der in found:
        try:
            roots.append(x509.Certificate.load(der))
        except Exception:  # noqa: S112 - one unreadable root must not hide the rest
            continue
    return roots


def known_authorities() -> list:
    """The intermediate authorities this computer knows (Windows' list): many
    signatures made with other programs do not carry them inside."""
    from asn1crypto import x509

    from app.core import windows_store

    if not windows_store.is_available():
        return []
    try:
        found = windows_store.store_certificates(windows_store.INTERMEDIATE_STORE)
    except windows_store.StoreError:
        return []
    authorities = []
    for der in found:
        try:
            authorities.append(x509.Certificate.load(der))
        except Exception:  # noqa: S112 - one unreadable certificate must not hide the rest
            continue
    return authorities


def _name(name) -> str:
    fields = name.native
    for key in ("common_name", "organization_name"):
        value = fields.get(key)
        if value:
            return value if isinstance(value, str) else ", ".join(value)
    return name.human_friendly


def permitted_by(signature) -> int:
    """What the signature (as pyHanko reads it) lets be done after it, if it
    says it: certifying the document (DocMDP), in the lock of its field, or
    inside the signature itself, where Acrobat and this program write it
    (FieldMDP). The strictest counts."""
    found = []
    with contextlib.suppress(Exception):  # a damaged one says nothing
        if signature.docmdp_level is not None:
            found.append(signature.docmdp_level.value)
    with contextlib.suppress(Exception):
        for reference in signature.sig_object.get("/Reference", ()):
            allowed = reference.get_object()["/TransformParams"].get("/P")
            if allowed in (NOTHING, FILLING_IN, FILLING_IN_AND_NOTES):
                found.append(int(allowed))
    return min(found, default=ANYTHING_USUAL)


def _after(status) -> str:
    from pyhanko.sign.diff_analysis import ModificationLevel
    from pyhanko.sign.validation.status import SignatureCoverageLevel

    if status.coverage == SignatureCoverageLevel.ENTIRE_FILE:
        return UNCHANGED
    if status.coverage != SignatureCoverageLevel.ENTIRE_REVISION:
        return CHANGED
    level = status.modification_level
    if level in (None, ModificationLevel.NONE, ModificationLevel.LTA_UPDATES):
        return MORE_SIGNATURES
    if level == ModificationLevel.FORM_FILLING:
        return FORM_FILLED
    if level == ModificationLevel.ANNOTATIONS:
        return ANNOTATED
    return CHANGED


def _looked_at_by_hand(data: bytes, signed_until: int, password: str | None = None) -> str:
    """What was added after a signature, judged by the pages themselves, for
    when the signing library cannot explain the changes (it is stricter than
    Adobe: notes or filled fields saved by PyMuPDF look unexplained to it).

    Same pages with the same content and size: only annotations (ANNOTATED)
    or only form fields (FORM_FILLED) changed. Anything else: CHANGED. What
    the content draws with counts as well: a page can say the same orders and
    show another picture, other letters or another drawing kept apart (what a
    scanned document is made of).
    """
    import pymupdf

    def look(doc) -> list:
        pages = []
        for page in doc:
            marks = sorted(
                (annot.type[1], tuple(round(v, 1) for v in annot.rect))
                for annot in page.annots(types=None) or ()
                if annot.type[0] != pymupdf.PDF_ANNOT_WIDGET
            )
            pages.append(
                (
                    page.read_contents(),
                    tuple(page.mediabox),
                    tuple(page.cropbox),
                    page.rotation,
                    marks,
                )
            )
        return pages

    try:
        with (
            pymupdf.open(stream=data[:signed_until], filetype="pdf") as signed,
            pymupdf.open(stream=data, filetype="pdf") as now,
        ):
            if any(
                doc.needs_pass and not doc.authenticate(password or "") for doc in (signed, now)
            ):
                return CHANGED
            before, after = look(signed), look(now)
            same_drawing = len(before) == len(after) and _SameDrawing(signed, now).check()
    except Exception:
        return CHANGED
    if len(before) != len(after):
        return CHANGED
    if any(old[:4] != new[:4] for old, new in zip(before, after, strict=True)):
        return CHANGED
    if not same_drawing:
        return CHANGED
    if any(old[4] != new[4] for old, new in zip(before, after, strict=True)):
        return ANNOTATED
    return FORM_FILLED


_REFERENCE = re.compile(r"\b(\d+) \d+ R\b")
# Only how a stream is packed: what it says is compared unpacked.
_PACKING = frozenset({"Length", "Filter", "DecodeParms", "DL"})


class _SameDrawing:
    """Whether what the pages draw with (pictures, letters, drawings kept
    apart, colours) and which layers are shown are the same in two versions
    of a document. Followed object by object, wherever they lead."""

    def __init__(self, signed, now) -> None:
        self._signed, self._now = signed, now
        self._seen: set[tuple[int, int]] = set()
        self._waiting: list[tuple[int, int]] = []

    def check(self) -> bool:
        signed, now = self._signed, self._now
        for number in range(signed.page_count):
            pages = signed.page_xref(number), now.page_xref(number)
            for key in ("Resources", "UserUnit", "Group"):
                if not self._same_value(
                    self._of_page(signed, pages[0], key), self._of_page(now, pages[1], key)
                ):
                    return False
        layers = [doc.xref_get_key(doc.pdf_catalog(), "OCProperties") for doc in (signed, now)]
        if not self._same_value(*layers):
            return False
        while self._waiting:
            if not self._same_object(*self._waiting.pop()):
                return False
        return True

    @staticmethod
    def _of_page(doc, xref: int, key: str) -> tuple[str, str]:
        """A key of a page, its own or taken from the tree of pages."""
        for _ in range(64):  # a damaged tree must not loop forever
            found = doc.xref_get_key(xref, key)
            if found[0] != "null" or key != "Resources":
                return found
            kind, parent = doc.xref_get_key(xref, "Parent")
            if kind != "xref":
                break
            xref = int(parent.split()[0])
        return ("null", "null")

    def _same_value(self, old: tuple[str, str], new: tuple[str, str]) -> bool:
        if old == new and old[0] not in ("xref", "array", "dict"):
            return True
        if old[0] != new[0]:
            return False
        if old[0] == "string":
            return old[1] == new[1]
        old_refs, new_refs = _REFERENCE.findall(old[1]), _REFERENCE.findall(new[1])
        if _REFERENCE.sub("R", old[1]) != _REFERENCE.sub("R", new[1]):
            return False
        for pair in zip(map(int, old_refs), map(int, new_refs), strict=True):
            if pair not in self._seen:
                self._seen.add(pair)
                self._waiting.append(pair)
        return True

    def _same_object(self, old: int, new: int) -> bool:
        signed, now = self._signed, self._now
        for doc, xref in ((signed, old), (now, new)):
            if doc.xref_get_key(xref, "Type")[1] in ("/Page", "/Pages", "/Catalog"):
                return old == new  # not a thing drawn with: not followed
        if signed.xref_is_stream(old) != now.xref_is_stream(new):
            return False
        left_out: frozenset[str] = frozenset()
        if signed.xref_is_stream(old):
            left_out = frozenset({"Length"})
            if signed.xref_stream_raw(old) != now.xref_stream_raw(new):
                if signed.xref_stream(old) != now.xref_stream(new):
                    return False
                left_out = _PACKING
        keys = [
            set(doc.xref_get_keys(xref)) - left_out for doc, xref in ((signed, old), (now, new))
        ]
        if keys[0] != keys[1]:
            return False
        if not keys[0]:  # not a dictionary: an array, a number…
            return self._same_value(
                ("array", signed.xref_object(old, compressed=True)),
                ("array", now.xref_object(new, compressed=True)),
            )
        return all(
            self._same_value(signed.xref_get_key(old, key), now.xref_get_key(new, key))
            for key in keys[0]
        )


def _pages_of_fields(path: Path, password: str | None = None) -> dict[str, int]:
    """On which page each signature can be seen (fields with a box)."""
    import pymupdf

    found: dict[str, int] = {}
    try:
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                doc.authenticate(password or "")
            for number, page in enumerate(doc):
                for widget in page.widgets() or ():
                    if widget.field_type_string == "Signature" and not widget.rect.is_empty:
                        found.setdefault(widget.field_name, number)
    except Exception:
        return {}
    return found


def check_signatures(
    path: str | Path,
    roots: list | None = None,
    intermediates: list | None = None,
    password: str | None = None,
) -> list[SignatureReport]:
    """Every signature of the document, in the order they were made.

    ``roots``: the authorities to trust (by default, the ones of Windows);
    ``intermediates``: others that may complete a chain (the same).
    ``password``: the one the document was opened with, if it has one.
    A document without signatures gives an empty list; one that cannot be
    read raises ``OSError`` or ``ValueError``.
    """
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import KeyUsageConstraints, validate_pdf_signature
    from pyhanko.sign.validation.status import SignatureCoverageLevel
    from pyhanko_certvalidator import ValidationContext

    path = Path(path)
    if roots is None:
        roots = trusted_roots()
    if intermediates is None:
        intermediates = known_authorities()
    # Either mark makes a certificate good for signing, as Adobe takes it
    # (the library asks for «non-repudiation» alone by default).
    usage = KeyUsageConstraints(
        key_usage={"digital_signature", "non_repudiation"}, match_all_key_usages=False
    )
    pages = _pages_of_fields(path, password)
    data = path.read_bytes()
    reports = []
    with path.open("rb") as handle:
        try:
            reader = PdfFileReader(handle, strict=False)
            if reader.encrypted:  # also the ones only protected against changes
                reader.decrypt(password or "")
            signatures = list(reader.embedded_signatures)
        except Exception as exc:
            raise ValueError(f"The signatures cannot be read: {exc}") from exc
        for signature in signatures:
            field = signature.field_name or ""
            try:
                certificate = signature.signer_cert
                signer, issuer = _name(certificate.subject), _name(certificate.issuer)
            except Exception:
                signer = issuer = ""
            try:
                context = ValidationContext(
                    trust_roots=roots,
                    other_certs=intermediates,
                    allow_fetching=False,
                    revocation_mode="soft-fail",
                )
                status = validate_pdf_signature(signature, context, key_usage_settings=usage)
            except Exception as exc:
                reports.append(
                    SignatureReport(
                        field, signer, issuer, None, False, False, False, CHANGED,
                        pages.get(field), problem=str(exc) or type(exc).__name__,
                    )
                )  # fmt: skip
                continue
            stamp = status.timestamp_validity
            after = _after(status)
            if after == CHANGED and status.coverage == SignatureCoverageLevel.ENTIRE_REVISION:
                start, length = signature.byte_range[2], signature.byte_range[3]
                after = _looked_at_by_hand(data, start + length, password)
            when = stamp.timestamp if stamp is not None else status.signer_reported_dt
            reports.append(
                SignatureReport(
                    field=field,
                    signer=signer,
                    issuer=issuer,
                    signed_at=when,
                    timestamped=stamp is not None,
                    intact=bool(status.intact and status.valid),
                    trusted=bool(status.trusted),
                    after=after,
                    page=pages.get(field),
                    permits=permitted_by(signature),
                )
            )
    return reports
