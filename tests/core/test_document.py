"""Tests for app.core.document."""

from pathlib import Path

import pymupdf
import pytest

from app.core.document import (
    NotPdfError,
    PdfDocument,
    PdfOpenError,
    engine_version,
    read_document_info,
)


def make_pdf(path: Path, pages: int = 1, password: str | None = None) -> Path:
    """Create a small PDF with ``pages`` pages, optionally password-protected."""
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((72, 72), f"Página {number}")
    if password:
        doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password)
    else:
        doc.save(path)
    doc.close()
    return path


def test_reads_page_count(tmp_path):
    info = read_document_info(make_pdf(tmp_path / "three.pdf", pages=3))
    assert info.page_count == 3
    assert info.needs_password is False
    assert info.path == tmp_path / "three.pdf"


def test_accepts_path_as_text_with_spanish_characters(tmp_path):
    path = make_pdf(tmp_path / "Constitución española (año 1978).pdf")
    assert read_document_info(str(path)).page_count == 1


def test_detects_password_protected_pdf(tmp_path):
    info = read_document_info(make_pdf(tmp_path / "locked.pdf", password="secreto"))
    assert info.needs_password is True


def test_missing_file_raises_friendly_error(tmp_path):
    with pytest.raises(PdfOpenError):
        read_document_info(tmp_path / "does-not-exist.pdf")


def test_folder_raises_friendly_error(tmp_path):
    with pytest.raises(PdfOpenError):
        read_document_info(tmp_path)


@pytest.mark.parametrize("content", [b"", b"this is not a PDF", b"%PDF-1.7\nbroken"])
def test_damaged_file_raises_friendly_error(tmp_path, content):
    path = tmp_path / "damaged.pdf"
    path.write_bytes(content)
    with pytest.raises(PdfOpenError):
        read_document_info(path)


def test_does_not_keep_the_file_locked(tmp_path):
    # On Windows an open file cannot be deleted; this must not happen after reading.
    path = make_pdf(tmp_path / "temporary.pdf")
    read_document_info(path)
    path.unlink()
    assert not path.exists()


def test_engine_version_is_reported():
    assert engine_version()


def test_pdf_document_gives_page_count_and_sizes(sample):
    with PdfDocument(sample("boe.pdf")) as document:
        assert document.page_count == 39
        sizes = document.page_sizes()
        assert len(sizes) == 39
        assert round(sizes[0].width) == 595 and round(sizes[0].height) == 842
        assert not document.needs_password


def test_pdf_document_reads_520_page_sizes_quickly(sample):
    import time

    started = time.perf_counter()
    with PdfDocument(sample("largo.pdf")) as document:
        assert len(document.page_sizes()) == 520
    assert time.perf_counter() - started < 2  # measured: about 10 ms


def test_pdf_document_says_when_a_password_is_needed(sample):
    with PdfDocument(sample("con-contrasena.pdf")) as document:
        assert document.needs_password


def test_pdf_document_rejects_missing_and_broken_files(tmp_path):
    with pytest.raises(PdfOpenError):
        PdfDocument(tmp_path / "no-existe.pdf")
    broken = tmp_path / "roto.pdf"
    broken.write_bytes(b"not a pdf at all")
    with pytest.raises(PdfOpenError):
        PdfDocument(broken)


def test_pdf_document_can_be_closed_twice(sample):
    document = PdfDocument(sample("boe.pdf"))
    document.close()
    document.close()


def test_the_right_password_opens_a_protected_document(sample):
    with PdfDocument(sample("con-contrasena.pdf"), "lector") as document:
        assert not document.needs_password
        assert document.password == "lector"
        assert document.page_count >= 1


@pytest.mark.parametrize("password", ["mala", "", None])
def test_a_wrong_password_leaves_it_locked(sample, password):
    with PdfDocument(sample("con-contrasena.pdf"), password) as document:
        assert document.needs_password
        assert document.password is None
        assert document.page_count == 0


def test_a_password_given_to_an_open_document_is_not_kept(sample):
    with PdfDocument(sample("boe.pdf"), "sobra") as document:
        assert document.password is None
        assert document.page_count == 39


def test_a_file_cut_short_is_damaged_not_empty(sample, tmp_path):
    # Half a download: the engine "repairs" it into a document without pages.
    whole = sample("boe.pdf").read_bytes()
    cut = tmp_path / "cortado.pdf"
    cut.write_bytes(whole[: len(whole) // 2])
    with pytest.raises(PdfOpenError):
        PdfDocument(cut)


def _picture_bytes(kind: str) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), 0)
    pixmap.clear_with(200)
    return pixmap.tobytes(kind)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(_picture_bytes("jpeg"), id="photo"),
        pytest.param(_picture_bytes("png"), id="picture"),
        pytest.param(b"<!DOCTYPE html><html><body>403 Forbidden</body></html>", id="web page"),
    ],
)
def test_something_else_with_a_pdf_name_is_refused_and_does_not_crash(tmp_path, content):
    """MuPDF opens a picture or a web page even when asked for a PDF; asking
    that document for its PDF objects used to close the whole program."""
    path = tmp_path / "descarga.pdf"
    path.write_bytes(content)
    with pytest.raises(NotPdfError):
        PdfDocument(path)
    with pytest.raises(NotPdfError):
        read_document_info(path)


def test_a_damaged_pdf_that_can_be_repaired_still_opens(tmp_path):
    """A file cut in half whose pages MuPDF still finds must open, as it did
    before page numbers (task O.9) were looked for on opening."""
    whole = make_pdf(tmp_path / "entero.pdf", pages=3).read_bytes()
    cut = tmp_path / "cortado.pdf"
    cut.write_bytes(whole[: len(whole) // 2])
    with pymupdf.open(cut) as repaired:
        if repaired.page_count == 0:
            pytest.skip("this cut leaves no page to repair")
    assert PdfDocument(cut).page_count >= 1


def test_a_list_of_attachments_that_loops_on_itself_does_not_hang(tmp_path):
    path = make_pdf(tmp_path / "bucle.pdf")
    with pymupdf.open(path) as doc:
        branch = doc.get_new_xref()
        doc.update_object(branch, f"<< /Kids [{branch} 0 R {branch} 0 R] >>")
        doc.xref_set_key(doc.pdf_catalog(), "Names", f"<< /EmbeddedFiles {branch} 0 R >>")
        doc.save(tmp_path / "bucle2.pdf")
    assert PdfDocument(tmp_path / "bucle2.pdf").attachments == ()


def _labelled(path: Path) -> Path:
    doc = pymupdf.open()
    for _ in range(7):
        doc.new_page()
    doc.set_page_labels(
        [
            {"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
            {"startpage": 3, "prefix": "", "style": "D", "firstpagenum": 1},
            {"startpage": 6, "prefix": "A-", "style": "A", "firstpagenum": 27},
        ]
    )
    doc.save(path)
    return path


def test_the_document_s_own_page_numbers_are_read(tmp_path):
    labels = PdfDocument(_labelled(tmp_path / "libro.pdf")).page_labels
    assert labels == ("i", "ii", "iii", "1", "2", "3", "A-AA")
    with pymupdf.open(tmp_path / "libro.pdf") as doc:
        assert list(labels) == [page.get_label() for page in doc], "as MuPDF builds them"


def test_without_own_numbers_there_are_no_labels(tmp_path):
    assert PdfDocument(make_pdf(tmp_path / "a.pdf", pages=3)).page_labels == ()


def test_roman_and_letter_numbers():
    from app.core.page_numbers import label_text

    assert label_text("R", 1994) == "MCMXCIV"
    assert label_text("a", 28) == "bb"
    assert label_text("D", 5, "Anexo ") == "Anexo 5"
    assert label_text("", 5, "Portada") == "Portada"
