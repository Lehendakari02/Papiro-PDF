"""Tests for the options of «Insertar páginas», «Cambiar el tamaño» and
«Partir páginas dobles» (audit V.18)."""

import shutil

import pymupdf
import pytest

from app.ui.organize_dialogs import InsertWhereDialog, ResizeDialog, SplitPagesDialog


@pytest.fixture
def opened(window, sample, tmp_path, wait_until):
    window.show_problem_dialogs = False
    path = tmp_path / "boe.pdf"
    shutil.copy(sample("boe.pdf"), path)
    assert window.open_document(path)
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    return window.pdf_view


def test_only_some_pages_of_the_other_document(qt_app):
    dialog = InsertWhereDialog(None, "«tema.pdf»", 5, 1, 30)
    assert dialog.at == 2 and dialog.theirs is None
    dialog.theirs_edit.setText("3, 1-2")
    dialog.theirs_edit.textEdited.emit("3, 1-2")
    assert dialog.theirs == [2, 0, 1] and dialog.go_button.isEnabled()
    dialog.theirs_edit.setText("31")
    dialog.theirs_edit.textEdited.emit("31")
    assert not dialog.go_button.isEnabled() and "30" in dialog.note.text()
    dialog.all_theirs.setChecked(True)
    assert dialog.go_button.isEnabled() and dialog.theirs is None
    dialog.deleteLater()
    dialog = InsertWhereDialog(None, "«foto.png»", 5, 1)
    assert not dialog.which_box.isVisibleTo(dialog), "a picture is one page"
    dialog.deleteLater()


def test_a_text_document_is_inserted_as_pages(window, opened, tmp_path, wait_until):
    before = opened.page_count
    notes = tmp_path / "apuntes.txt"
    notes.write_text("Mis apuntes", encoding="utf-8")
    assert window.insert_pages([notes], 1)
    wait_until(lambda: opened.page_count == before + 1)
    wait_until(lambda: not opened._changing)
    window.save_document()
    wait_until(lambda: not opened.saving)
    with pymupdf.open(tmp_path / "boe.pdf") as doc:
        assert "Mis apuntes" in doc[1].get_text()


def test_a_size_that_is_not_a_paper(qt_app):
    dialog = ResizeDialog(None, 8, 2)
    assert dialog.pages == list(range(8))
    dialog.paper_box.setCurrentIndex(dialog.paper_box.count() - 1)
    dialog.width_box.setValue(10)
    dialog.height_box.setValue(15)
    assert dialog.size == pytest.approx((283.46, 425.2), abs=0.1)
    dialog.chooser.type_pages("2-3")
    assert dialog.pages == [1, 2]
    dialog.chooser.type_pages("9")
    assert not dialog.go_button.isEnabled() and "8 páginas" in dialog.problem.text()
    dialog.deleteLater()


def test_the_pages_that_are_split_can_be_typed(qt_app):
    dialog = SplitPagesDialog(None, [1, 2], 0, 6)
    dialog.these_edit.setText("5, 2")
    dialog.these_edit.textEdited.emit("5, 2")
    assert dialog.pages == [1, 4] and dialog.go_button.isEnabled()
    dialog.these_edit.setText("x")
    dialog.these_edit.textEdited.emit("x")
    assert dialog.pages == [] and not dialog.go_button.isEnabled()
    dialog.deleteLater()
