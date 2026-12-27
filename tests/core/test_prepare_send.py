"""Tests for «Preparar para enviar»: the copy for a portal or the mail."""

import io

import pymupdf
import pytest
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko_certvalidator import ValidationContext

from app.core import file_work
from app.core.combine import NeedsPassword, Source
from app.core.forms import CHECK, TEXT, FillField
from app.core.prepare_send import (
    ANNOTATION_AUTHORS,
    AUTHOR,
    OLD_VERSIONS,
    PROGRAM,
    DynamicXfa,
    Options,
    PrepareError,
    look,
    portal_name,
    prepare,
)
from app.core.protection import state_of
from app.core.signing import load_p12_signer, sign_pdf
from app.core.xfa import xfa_kind
from tests.core.test_protection import picture_document


def filled_form(sample, path):
    """The sample form filled in as the program does it, with a note, an
    author and an old version kept inside (saved twice, the second time
    adding at the end)."""
    with pymupdf.open(sample("formulario.pdf")) as doc:
        doc.set_metadata({"author": "Persona Inventada", "producer": "Procesador de textos"})
        doc.save(path)
    with pymupdf.open(path) as doc:
        FillField(0, "nombre", TEXT, "", "María Ejemplo Núñez").apply(doc)
        FillField(0, "acepto", CHECK, "", "Yes").apply(doc)
        note = doc[0].add_text_annot((400, 700), "solo para mí")
        note.set_info(title="Persona Inventada")
        note.update()
        doc.saveIncr()
    return path


def test_looking_says_what_the_document_has(sample, tmp_path):
    findings = look(Source(filled_form(sample, tmp_path / "f.pdf")))
    assert findings.fields == 7
    assert findings.annotations == 1
    assert {AUTHOR, PROGRAM, OLD_VERSIONS, ANNOTATION_AUTHORS} <= set(findings.hidden)
    assert findings.author == "Persona Inventada"
    assert findings.old_versions == 1
    assert not findings.signed and findings.protection == "none" and findings.xfa is None


def test_the_form_is_fixed_and_the_hidden_data_goes(sample, tmp_path):
    source = filled_form(sample, tmp_path / "f.pdf")
    before = source.read_bytes()
    report = prepare(Source(source), tmp_path / "listo.pdf")
    assert source.read_bytes() == before, "the document does not change"
    assert report.fields == 7 and report.annotations == 1
    assert {AUTHOR, PROGRAM, OLD_VERSIONS} <= set(report.removed)
    with pymupdf.open(report.target) as doc:
        assert not doc.is_form_pdf, "no fields left to change"
        assert list(doc[0].widgets()) == []
        assert list(doc[0].annots()) == [], "the note is part of the page"
        assert "María Ejemplo Núñez" in doc[0].get_text(), "what was filled is on the page"
        assert not any(doc.metadata[key] for key in ("author", "producer", "title", "creator"))
        assert doc.version_count == 1, "no old version inside"
        assert doc.xref_get_key(doc.pdf_catalog(), "Metadata")[0] == "null"
    raw = report.target.read_bytes()
    assert b"Persona Inventada" not in raw and b"Procesador" not in raw
    again = look(Source(report.target))
    assert again.hidden == () and again.fields == 0


def test_the_ticked_box_stays_ticked_on_the_page(sample, tmp_path):
    source = filled_form(sample, tmp_path / "f.pdf")
    report = prepare(Source(source), tmp_path / "listo.pdf")
    with pymupdf.open(source) as doc:
        (box,) = [w for w in doc[0].widgets() if w.field_name == "acepto"]
        area = box.rect
    with pymupdf.open(source) as original, pymupdf.open(report.target) as copy:
        seen = original[0].get_pixmap(clip=area, dpi=72).samples
        assert copy[0].get_pixmap(clip=area, dpi=72).samples == seen, "it looks the same"


def test_notes_can_stay_but_without_their_author(sample, tmp_path):
    source = filled_form(sample, tmp_path / "f.pdf")
    options = Options(flatten_annotations=False)
    report = prepare(Source(source), tmp_path / "listo.pdf", options)
    assert ANNOTATION_AUTHORS in report.removed
    with pymupdf.open(report.target) as doc:
        (note,) = list(doc[0].annots())
        assert note.info["content"] == "solo para mí"
        assert note.info["title"] == ""
    assert b"Persona Inventada" not in report.target.read_bytes()


def test_nothing_hidden_is_touched_when_not_asked(sample, tmp_path):
    source = filled_form(sample, tmp_path / "f.pdf")
    report = prepare(Source(source), tmp_path / "listo.pdf", Options(hidden_data=False))
    assert report.removed == ()
    with pymupdf.open(report.target) as doc:
        assert doc.metadata["author"] == "Persona Inventada"


def test_the_text_recognised_stays_searchable(sample, tmp_path):
    report = prepare(Source(sample("ocr-malo.pdf")), tmp_path / "listo.pdf")
    with pymupdf.open(report.target) as doc:
        assert "Articu1o" in doc[0].get_text(), "the hidden text of the scan is kept"


def test_links_and_outline_are_kept(sample, tmp_path):
    report = prepare(Source(sample("boe.pdf")), tmp_path / "listo.pdf")
    with pymupdf.open(sample("boe.pdf")) as original, pymupdf.open(report.target) as copy:
        assert copy.get_toc() == original.get_toc()
        assert copy.page_count == original.page_count


def test_a_big_copy_is_made_to_fit(tmp_path):
    source = picture_document(tmp_path / "foto.pdf")
    size = source.stat().st_size
    report = prepare(Source(source), tmp_path / "listo.pdf", Options(max_size=size // 4))
    assert not report.over_limit
    assert report.after <= size // 4
    assert report.pictures_at is not None
    with pymupdf.open(report.target) as doc:
        assert "Foto de prueba" in doc[0].get_text()


def test_a_copy_that_cannot_fit_says_so(sample, tmp_path):
    report = prepare(Source(sample("boe.pdf")), tmp_path / "listo.pdf", Options(max_size=10_000))
    assert report.over_limit
    assert report.target.exists(), "the smallest copy is there, to split it"


def test_without_a_limit_the_pictures_are_not_touched(tmp_path):
    source = picture_document(tmp_path / "foto.pdf")
    report = prepare(Source(source), tmp_path / "listo.pdf")
    assert report.pictures_at is None
    with pymupdf.open(report.target) as doc:
        (info,) = doc[0].get_image_info()
        assert info["width"] == 1700


def test_a_password_is_taken_off(sample, tmp_path):
    with pytest.raises(NeedsPassword):
        prepare(Source(sample("con-contrasena.pdf")), tmp_path / "x.pdf")
    report = prepare(Source(sample("con-contrasena.pdf"), "lector"), tmp_path / "listo.pdf")
    assert report.password_removed
    assert state_of(report.target) == "none"
    with pymupdf.open(report.target) as doc:
        assert "Artículo 1" in doc[0].get_text(), "readable, not garbled"


def test_a_restricted_document_keeps_its_protection(sample, tmp_path):
    report = prepare(Source(sample("restringido.pdf")), tmp_path / "listo.pdf")
    assert not report.password_removed
    assert state_of(report.target) == "restricted"
    with pymupdf.open(sample("restringido.pdf")) as original, pymupdf.open(report.target) as copy:
        assert copy.permissions == original.permissions


def test_a_signed_document_is_prepared_and_the_copy_can_be_signed(sample, tmp_path):
    assert look(Source(sample("firmado.pdf"))).signed
    report = prepare(Source(sample("firmado.pdf")), tmp_path / "listo.pdf")
    with pymupdf.open(report.target) as doc:
        assert doc.get_sigflags() <= 0, "the old signature is no longer there"
    signer = load_p12_signer(sample("certificado-prueba.p12"), "prueba")
    signed = sign_pdf(report.target, tmp_path / "firmado.pdf", signer)
    reader = PdfFileReader(io.BytesIO(signed.read_bytes()), strict=False)
    (signature,) = reader.embedded_signatures
    status = validate_pdf_signature(signature, ValidationContext(trust_roots=[signer.signing_cert]))
    assert status.intact and status.valid


def test_xfa_forms(sample, tmp_path):
    with pytest.raises(DynamicXfa):
        prepare(Source(sample("formulario-xfa-dinamico.pdf")), tmp_path / "x.pdf")
    assert not (tmp_path / "x.pdf").exists()
    assert look(Source(sample("formulario-xfa-hibrido.pdf"))).xfa == "hybrid"
    report = prepare(Source(sample("formulario-xfa-hibrido.pdf")), tmp_path / "listo.pdf")
    with pymupdf.open(report.target) as doc:
        assert xfa_kind(doc) is None, "Adobe shows the page, not its XFA copy"


def test_attachments_stay_unless_asked(tmp_path):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 50), "Factura")
        doc.embfile_add("factura.xml", b"<Facturae/>")
        doc.save(tmp_path / "factura.pdf")
    source = Source(tmp_path / "factura.pdf")
    assert look(source).attachments == 1
    kept = prepare(source, tmp_path / "con.pdf")
    with pymupdf.open(kept.target) as doc:
        assert doc.embfile_names() == ["factura.xml"]
    gone = prepare(source, tmp_path / "sin.pdf", Options(attachments=True))
    assert gone.attachments_removed == 1
    with pymupdf.open(gone.target) as doc:
        assert doc.embfile_count() == 0


def test_scripts_go(tmp_path):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 50), "Hola")
        doc.xref_set_key(
            doc.pdf_catalog(), "OpenAction", "<</S/JavaScript/JS(app.alert\\('hola'\\))>>"
        )
        doc.save(tmp_path / "js.pdf")
    report = prepare(Source(tmp_path / "js.pdf"), tmp_path / "listo.pdf")
    assert "javascript" in report.removed
    assert b"JavaScript" not in report.target.read_bytes()


def test_the_original_is_never_written_over(sample, tmp_path):
    source = filled_form(sample, tmp_path / "f.pdf")
    with pytest.raises(PrepareError):
        prepare(Source(source), source)
    assert [p.name for p in tmp_path.iterdir()] == ["f.pdf"]


def test_options_travel_to_the_other_process():
    options = Options(False, True, False, True, 5_000_000)
    assert Options.from_text(options.as_text()) == options
    assert Options.from_text(Options().as_text()) == Options()
    assert Options.from_text("rubbish") == Options()


def test_it_runs_in_a_process_of_its_own(sample, tmp_path):
    answer = file_work.run(
        file_work.PREPARE, str(sample("formulario.pdf")), None, str(tmp_path / "l.pdf"), None
    )
    assert answer[0] == "prepared" and answer[1].target.exists()
    answer = file_work.run(
        file_work.PREPARE,
        str(sample("formulario-xfa-dinamico.pdf")),
        None,
        str(tmp_path / "x.pdf"),
        None,
    )
    assert answer == ("dynamic_xfa",)


@pytest.mark.parametrize(
    ("stem", "name"),
    [
        ("Solicitud de beca (2026)", "Solicitud_de_beca_2026"),
        ("Año fiscal – España", "Ano_fiscal_Espana"),
        ("modelo-145", "modelo-145"),
        ("¿?", "documento"),
        ("x" * 90, "x" * 60),
    ],
)
def test_names_portals_accept(stem, name):
    assert portal_name(stem) == name


def test_what_was_changed_for_another_does_not_travel_in_the_copy(tmp_path):
    """Audit V.18: a header and a logo put first and then changed were still in the file."""
    from app.core.page_marks import PageMarks, Watermark

    with pymupdf.open() as small:
        logo = small.new_page(width=30, height=30).get_pixmap().tobytes("png")
    path = tmp_path / "carta.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 300), "Carta")
        old = PageMarks(
            texts=(("top-left", "SECRETO"),), count=1, watermark=Watermark(text="", picture=logo)
        )
        old.apply(doc)
        PageMarks(texts=(("top-left", "Nuevo"),), count=1).apply(doc)
        doc.save(path)

    def everything(file):
        with pymupdf.open(file) as doc:
            streams = b"".join(
                doc.xref_stream(xref) or b""
                for xref in range(1, doc.xref_length())
                if doc.xref_is_stream(xref)
            )
            return streams, len(doc.get_page_images(0)), doc[0].get_text()

    assert b"SECRETO" in everything(path)[0], "kept to be able to undo"
    target = tmp_path / "copia.pdf"
    prepare(Source(path), target)
    streams, pictures, text = everything(target)
    assert b"SECRETO" not in streams and pictures == 0
    assert "Nuevo" in text and "Carta" in text
