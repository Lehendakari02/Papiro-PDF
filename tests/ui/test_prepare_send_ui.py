"""Tests for «Preparar para enviar» in the window."""

import shutil

import pymupdf
import pytest

from app.core.combine import Source
from app.core.prepare_send import MEGABYTE, look
from app.ui.main_window import PREPARE_SETTING, Mode
from app.ui.prepare_dialog import PrepareDialog
from tests.core.test_prepare_send import filled_form


@pytest.fixture
def opened(window, sample, tmp_path, wait_until):
    window.show_problem_dialogs = False
    window.organize_target_answer = lambda proposal: proposal

    def open_it(path):
        assert window.open_document(path)
        wait_until(lambda: 0 in window.pdf_view.cached_pages())
        return path

    return open_it


def test_preparing_a_filled_form(window, opened, sample, tmp_path):
    path = opened(filled_form(sample, tmp_path / "Solicitud de beca.pdf"))
    before = path.read_bytes()
    seen = {}

    def answer(dialog):
        seen["fields"] = dialog.form.isVisibleTo(dialog)
        seen["hidden"] = dialog.hidden_note.text()
        dialog.megabytes.setValue(2)
        return True

    window.prepare_answer = answer
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["prepare_send"].trigger()
    copy = tmp_path / "Solicitud_de_beca_para_enviar.pdf"
    assert window.last_file_work[0] == "prepared"
    assert copy.exists() and path.read_bytes() == before
    assert seen["fields"]
    assert "Persona Inventada" in seen["hidden"] and "versión anterior" in seen["hidden"]
    with pymupdf.open(copy) as doc:
        assert not doc.is_form_pdf
    assert "Listo para enviar" in window.statusBar().currentMessage()
    assert window.settings.get(PREPARE_SETTING)["mb"] == 2, "remembered for next time"
    # A second time, the name is not taken over.
    window.prepare_answer = lambda dialog: True
    assert window.prepare_to_send()
    assert (tmp_path / "Solicitud_de_beca_para_enviar_2.pdf").exists()


def test_a_dynamic_xfa_form_is_explained(window, opened, sample, tmp_path):
    path = tmp_path / "xfa.pdf"
    shutil.copy(sample("formulario-xfa-dinamico.pdf"), path)
    opened(path)
    window.prepare_answer = lambda dialog: pytest.fail("no window: it cannot be done")
    assert not window.prepare_to_send()
    assert "Adobe Reader" in window.statusBar().currentMessage()


def test_too_big_says_what_to_do(window, opened, sample, tmp_path):
    path = tmp_path / "boe.pdf"
    shutil.copy(sample("boe.pdf"), path)
    opened(path)
    window.prepare_answer = lambda dialog: True
    from app.core import prepare_send

    assert window.prepare_to_send(prepare_send.Options(max_size=10_000))
    assert "dividirlo en partes de hasta" in window.statusBar().currentMessage()

    window.split_prepared_answer = True
    assert window.prepare_to_send(prepare_send.Options(max_size=150_000))
    parts = sorted(tmp_path.glob("*parte*.pdf"))
    assert len(parts) > 1 and all(part.stat().st_size <= 150_000 for part in parts)


def test_the_dialog_warns_and_gives_the_options(qt_app, sample):
    findings = look(Source(sample("firmado.pdf")))
    dialog = PrepareDialog(None, findings, {"mb": 10, "limite": True, "anotaciones": False})
    assert not dialog.warning.isHidden()
    assert "firmado" in dialog.warning.text()
    options = dialog.options
    assert options.max_size == 10 * MEGABYTE
    dialog.limit.setChecked(False)
    assert dialog.options.max_size is None
    assert not dialog.megabytes.isEnabled()
    locked = PrepareDialog(None, look(Source(sample("con-contrasena.pdf"), "lector")))
    assert "contraseña" in locked.warning.text()
    plain = PrepareDialog(None, look(Source(sample("boe.pdf"))))
    assert plain.warning.isHidden()
    assert plain.form.isHidden(), "no fields: nothing to fix"


def test_the_dialog_offers_pdfa(qt_app, sample, tmp_path):
    plain = PrepareDialog(None, look(Source(sample("boe.pdf"))))
    assert plain.pdfa.isEnabled() and not plain.pdfa.isChecked(), "off unless asked"
    assert not plain.options.pdfa
    plain.pdfa.setChecked(True)
    assert plain.options.pdfa
    assert plain.remembered_choice()["pdfa"] is True
    again = PrepareDialog(None, look(Source(sample("boe.pdf"))), plain.remembered_choice())
    assert again.pdfa.isChecked(), "remembered for next time"
    protected = PrepareDialog(None, look(Source(sample("restringido.pdf"))), {"pdfa": True})
    assert not protected.pdfa.isEnabled() and not protected.options.pdfa
    assert "protegió" in protected.pdfa_note.text()
    assert protected.remembered_choice()["pdfa"] is True, "kept for other documents"
    with pymupdf.open(sample("boe.pdf")) as doc:
        doc.embfile_add("datos.xml", b"<a/>")
        doc.save(tmp_path / "adjunto.pdf")
    attached = PrepareDialog(None, look(Source(tmp_path / "adjunto.pdf")))
    assert not attached.attachments.isChecked()
    attached.pdfa.setChecked(True)
    assert attached.attachments.isChecked() and not attached.attachments.isEnabled()
    assert attached.options.attachments, "a PDF/A copy carries no attached files"
    attached.pdfa.setChecked(False)
    assert not attached.attachments.isChecked() and attached.attachments.isEnabled()


def test_preparing_as_pdfa_says_so(window, opened, sample, tmp_path):
    path = opened(filled_form(sample, tmp_path / "Escrito.pdf"))

    def answer(dialog):
        dialog.pdfa.setChecked(True)
        return True

    window.prepare_answer = answer
    assert window.prepare_to_send()
    assert window.last_file_work[0] == "prepared"
    assert "PDF/A-2b" in window.statusBar().currentMessage()
    with pymupdf.open(tmp_path / "Escrito_para_enviar.pdf") as doc:
        assert "pdfaid:part" in doc.get_xml_metadata()
    assert path.exists()


def test_a_missing_font_is_explained(window, opened, tmp_path):
    from tests.core.test_pdfa import unknown_font

    opened(unknown_font(tmp_path / "raro.pdf"))
    window.prepare_answer = lambda dialog: dialog.pdfa.setChecked(True) or True
    assert window.prepare_to_send()
    message = window.statusBar().currentMessage()
    assert "no es PDF/A" in message and "FuenteInventada" in message
