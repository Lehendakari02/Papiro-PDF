"""Tests for Unir, Dividir and Extraer páginas in the window."""

import random
import shutil
import zipfile

import pymupdf
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from app.core import combine, sheets
from app.core.combine import RANGES
from app.core.document import PdfDocument
from app.ui.main_window import Mode
from app.ui.organize_dialogs import MergeDialog, SplitDialog
from app.ui.pages_dialog import DeletePagesDialog, ExtractPagesDialog
from app.ui.side_panel import Tab


@pytest.fixture
def opened(window, sample, tmp_path, wait_until):
    window.show_problem_dialogs = False

    def open_it(name="boe.pdf"):
        path = tmp_path / name
        shutil.copy(sample(name), path)
        assert window.open_document(path)
        view = window.pdf_view
        wait_until(lambda: 0 in view.cached_pages())
        return view, path

    return open_it


def settle(view, wait_until) -> None:
    wait_until(lambda: not view._changing and not view.saving)


def count_of(path) -> int:
    with pymupdf.open(path) as doc:
        return doc.page_count


def first_text(path) -> str:
    with pymupdf.open(path) as doc:
        return doc[0].get_text()[:120]


def test_unir_joins_and_opens_the_result(window, opened, sample, tmp_path, wait_until):
    view, boe = opened()
    other = tmp_path / "partido.pdf"
    shutil.copy(sample("texto-partido.pdf"), other)
    window.merge_answer = [boe, other]
    asked = []
    window.organize_target_answer = lambda suggested: asked.append(suggested) or suggested
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["merge"].trigger()
    assert asked == [tmp_path / "Unido.pdf"]
    target = tmp_path / "Unido.pdf"
    assert count_of(target) == count_of(boe) + count_of(other)
    assert window.current_document.path == target
    assert "2 documentos unidos" in window.statusBar().currentMessage()
    with pymupdf.open(target) as doc:
        tops = [title for level, title, _page in doc.get_toc() if level == 1]
    assert tops == ["boe", "partido"]


def test_unir_asks_the_password_of_a_locked_document(window, opened, sample, tmp_path):
    _view, boe = opened()
    locked = tmp_path / "cerrado.pdf"
    shutil.copy(sample("con-contrasena.pdf"), locked)
    window.merge_answer = [locked, boe]
    window.organize_target_answer = lambda suggested: str(tmp_path / "juntos")
    window.ask_password = lambda path: PdfDocument(path, "lector")
    assert window.merge_documents()
    with pymupdf.open(locked) as doc:
        doc.authenticate("lector")
        locked_pages = doc.page_count
    assert count_of(tmp_path / "juntos.pdf") == count_of(boe) + locked_pages
    window.ask_password = lambda path: None
    window.merge_answer = [locked, boe]
    window.organize_target_answer = lambda suggested: str(tmp_path / "otra")
    assert not window.merge_documents()
    assert not (tmp_path / "otra.pdf").exists()


def test_the_merge_dialog_orders_the_documents(qt_app, tmp_path):
    a, b, c = (tmp_path / name for name in ("a.pdf", "b.pdf", "c.pdf"))
    dialog = MergeDialog(None, [(a, False), (b, True)], [c])
    assert dialog.paths == [c]
    assert not dialog.merge_button.isEnabled()
    dialog.add_open()
    assert dialog.paths == [c, a, b]
    assert dialog.merge_button.text() == "Unir 3 documentos"
    assert "sin guardar" in dialog.note.text()
    dialog.list.item(0).setSelected(True)
    dialog.move_selected(1)
    assert dialog.paths == [a, c, b]
    dialog.remove_selected()
    assert dialog.paths == [a, b]
    dialog.deleteLater()


def test_the_merge_dialog_sorts_by_name_and_takes_only_some_pages(qt_app, tmp_path):
    paths = []
    for name, count in (("Tema 10.pdf", 3), ("Tema 2.pdf", 1), ("anexo.pdf", 4)):
        with pymupdf.open() as doc:
            for _number in range(count):
                doc.new_page()
            doc.save(tmp_path / name)
        paths.append(tmp_path / name)
    dialog = MergeDialog(None, [], paths)
    assert "3 páginas" in dialog.list.item(0).text() and "1 página " in dialog.list.item(1).text()
    dialog.by_name_button.click()
    assert [path.name for path in dialog.paths] == ["anexo.pdf", "Tema 2.pdf", "Tema 10.pdf"]
    assert dialog.pages == [None, None, None]
    dialog.list.clearSelection()
    assert not dialog.pages_edit.isEnabled()
    dialog.list.item(2).setSelected(True)
    QTest.keyClicks(dialog.pages_edit, "3, 1")
    assert dialog.pages == [None, None, [2, 0]]
    assert "solo las páginas 3, 1" in dialog.list.item(2).text()
    QTest.keyClicks(dialog.pages_edit, "-9")
    assert not dialog.merge_button.isEnabled() and "Tema 10.pdf" in dialog.note.text()
    dialog.pages_edit.selectAll()
    QTest.keyClick(dialog.pages_edit, Qt.Key.Key_Delete)
    assert dialog.pages == [None, None, None] and dialog.merge_button.isEnabled()
    dialog.deleteLater()


def test_unir_takes_photos_word_and_text(window, opened, sample, tmp_path, wait_until):
    boe = opened()[1]
    photo, text = tmp_path / "foto.png", tmp_path / "apuntes.txt"
    pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 200)).save(photo)
    text.write_text("Mis apuntes", encoding="utf-8")
    window.merge_answer = [photo, boe, text]
    window.organize_target_answer = lambda suggested: str(suggested)
    assert window.merge_documents()
    made = window.current_document.path
    assert made.parent == tmp_path, "beside the first one, not in the temporary folder"
    assert count_of(made) == count_of(boe) + 2
    with pymupdf.open(made) as doc:
        assert [title for level, title, _page in doc.get_toc() if level == 1] == [
            "foto",
            boe.stem,
            "apuntes",
        ]
        assert "Mis apuntes" in doc[-1].get_text()


def test_unir_says_which_document_cannot_be_read(window, opened, tmp_path):
    boe = opened()[1]
    broken = tmp_path / "roto.docx"
    with zipfile.ZipFile(broken, "w") as made:
        made.writestr("word/document.xml", "<nada")
        made.writestr("[Content_Types].xml", "<Types/>")
    told = []
    window._show_problem = lambda title, text, *rest: told.append(text)
    window.merge_answer = [boe, broken]
    window.organize_target_answer = lambda suggested: str(tmp_path / "junto.pdf")
    assert not window.merge_documents()
    assert "roto.docx" in told[0] and not (tmp_path / "junto.pdf").exists()


def test_a_word_document_that_is_open_is_offered_by_its_own_name(window, tmp_path):
    text = tmp_path / "apuntes.txt"
    text.write_text("Mis apuntes", encoding="utf-8")
    assert window.open_document(text)
    dialog = MergeDialog(None, [(window.current_document.converted_from, False)])
    dialog.add_open()
    dialog.add([tmp_path / "otra.exe", tmp_path / "foto.JPG"])
    assert dialog.paths == [text, tmp_path / "foto.JPG"], "what is not opened stays out"
    dialog.deleteLater()


@pytest.mark.parametrize("kind", sheets.SHEETS)
def test_a_new_blank_document(window, tmp_path, wait_until, kind):
    window.new_document_answer = kind
    window.feature_actions["new_document"].trigger()
    page = window.current_document
    assert page.view.page_count == 1 and page.title.startswith("Documento nuevo")
    assert not page.view.unsaved, "closing it untouched asks nothing"
    assert window.new_document(kind)
    assert window.current_document.title != page.title, "two new ones do not mix"
    view = window.current_document.view
    assert view.put_text_box(0, 60, 80, "Hola")
    settle(view, wait_until)
    proposed = []

    def answer(suggested):
        proposed.append(suggested)
        return str(tmp_path / "mío.pdf")

    window.save_as_answer = answer
    assert window.save_document()
    wait_until(lambda: window.current_document.path == tmp_path / "mío.pdf")
    settle(view, wait_until)
    assert proposed[0].name.startswith("Documento nuevo")
    with pymupdf.open(tmp_path / "mío.pdf") as doc:
        assert doc[0].first_annot.info["content"] == "Hola"


def test_dividir_by_the_outline(window, opened, tmp_path, wait_until):
    view, boe = opened()
    captured = {}

    def answer_from_dialog():
        dialog = SplitDialog(
            window, boe.name, view.page_count, tmp_path / "partes", captured["sections"]
        )
        return dialog.parts, dialog.titles, dialog.folder

    captured["sections"] = combine.outline_parts(boe)
    assert len(captured["sections"]) >= 2
    (tmp_path / "partes").mkdir()
    window.split_answer = answer_from_dialog()
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["split"].trigger()
    made = sorted((tmp_path / "partes").iterdir())
    assert len(made) == len(captured["sections"])
    assert sum(count_of(path) for path in made) == view.page_count
    assert "Dividido en" in window.statusBar().currentMessage()


def test_the_split_dialog_says_what_will_come_out(qt_app, tmp_path):
    dialog = SplitDialog(None, "doc.pdf", 10, tmp_path)
    assert not dialog.outline_button.isEnabled()
    dialog.size_box.setValue(4)
    assert dialog.parts == [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9]]
    assert "3 documentos" in dialog.note.text()
    dialog.ranges_edit.setText("1-3, x")
    dialog.ranges_edit.textEdited.emit("1-3, x")
    assert dialog.chosen_way == RANGES
    assert not dialog.split_button.isEnabled()
    assert "No entiendo" in dialog.note.text()
    dialog.ranges_edit.setText("1-3, 4-")
    dialog.ranges_edit.textEdited.emit("1-3, 4-")
    assert dialog.parts == [[0, 1, 2], list(range(3, 10))]
    assert dialog.split_button.isEnabled()
    dialog.size_box.setValue(10)
    assert not dialog.split_button.isEnabled(), "one part equal to the whole"
    dialog.deleteLater()


def test_extraer_paginas_from_the_miniatures(window, opened, tmp_path, wait_until):
    view, boe = opened()
    window.show_side_panel(Tab.THUMBNAILS)
    window.side_panel.thumbnails.pick_pages([1, 2])
    asked = []
    window.organize_target_answer = lambda suggested: asked.append(suggested) or suggested
    window.side_panel.thumbnails.extract_wanted.emit([1, 2])
    assert asked == [tmp_path / "boe - páginas 2-3.pdf"]
    assert count_of(asked[0]) == 2
    with pymupdf.open(boe) as doc:
        assert first_text(asked[0]) == doc[1].get_text()[:120]
    assert window.current_document.path == asked[0]


def test_changes_not_saved_are_saved_first(window, opened, tmp_path, wait_until):
    view, boe = opened()
    assert view.rotate_pages([0], 90)
    settle(view, wait_until)
    window.organize_target_answer = lambda suggested: str(tmp_path / "primera.pdf")
    window.save_first_answer = False
    assert not window.extract_pages([0])
    assert not (tmp_path / "primera.pdf").exists()
    window.save_first_answer = True
    assert not window.extract_pages([0]), "it goes on once saved"
    wait_until(lambda: (tmp_path / "primera.pdf").exists())
    with pymupdf.open(tmp_path / "primera.pdf") as doc:
        assert doc[0].rotation == 90


def test_dividir_by_size(window, opened, tmp_path):
    view, boe = opened()
    folder = tmp_path / "partes"
    folder.mkdir()

    def fill_in(dialog):
        assert dialog.limit is None and dialog.folder == tmp_path
        dialog.megabytes_box.setValue(1)
        assert dialog.weight_button.isChecked()
        assert not dialog.split_button.isEnabled(), "it already takes less"
        dialog.megabytes_box.setValue(0.1)
        assert dialog.limit == 100_000 and dialog.split_button.isEnabled()
        dialog.folder = folder
        return True

    window.split_answer = fill_in
    window.feature_actions["split"].trigger()
    made = sorted(folder.iterdir())
    assert len(made) > 1 and sum(count_of(path) for path in made) == view.page_count
    sizes = [path.stat().st_size for path in made]
    alone = [count_of(path) == 1 for path in made]
    assert all(size <= 100_000 or one for size, one in zip(sizes, alone, strict=True))
    assert "Dividido en" in window.statusBar().currentMessage()

    def look(dialog):
        assert dialog.megabytes_box.value() == 0.1, "as it was left"
        return False

    window.split_answer = look
    assert not window.split_document()


def test_a_page_over_the_size_is_told(window, tmp_path):
    window.show_problem_dialogs = False
    noise = random.Random(1).randbytes(300_000)
    with pymupdf.open() as doc:
        for _number in range(2):
            doc.new_page()
        doc[1].insert_image(
            doc[1].rect, pixmap=pymupdf.Pixmap(pymupdf.csGRAY, 500, 600, noise, False)
        )
        doc.save(tmp_path / "foto.pdf")
    assert window.open_document(tmp_path / "foto.pdf")

    def fill_in(dialog):
        dialog.megabytes_box.setValue(0.2)
        return True

    window.split_answer = fill_in
    assert window.split_document()
    assert "La página 2 pasa de 0,2 MB" in window.statusBar().currentMessage()


def test_the_parts_of_a_document_with_a_password_have_it_too(window, sample, tmp_path):
    """Audit V.18: they were left open to anybody and nothing said so."""
    window.show_problem_dialogs = False
    path = tmp_path / "cerrado.pdf"
    shutil.copy(sample("con-contrasena.pdf"), path)
    window.ask_password = lambda asked: PdfDocument(asked, "lector")
    assert window.open_document(path)
    dialog = SplitDialog(window, "cerrado", 3, tmp_path, has_password=True)
    assert dialog.keep_password, "it is what is expected"
    assert dialog.password_box.isVisibleTo(dialog)
    window.organize_target_answer = lambda suggested: str(tmp_path / "suelta.pdf")
    window.ask_password = lambda asked: PdfDocument(asked, "lector")
    assert window.extract_pages([0])
    with pymupdf.open(tmp_path / "suelta.pdf") as doc:
        assert doc.needs_pass and doc.authenticate("lector")
    window.open_document(path)
    window.organize_target_answer = lambda suggested: str(tmp_path / "libre.pdf")
    assert window.extract_pages([0], {"keep_password": False})
    with pymupdf.open(tmp_path / "libre.pdf") as doc:
        assert not doc.needs_pass
    dialog.deleteLater()


def test_each_page_taken_out_into_its_own_document(window, opened, tmp_path, wait_until):
    view, _boe = opened()
    before = view.page_count
    folder = tmp_path / "sueltas"
    folder.mkdir()
    window._export_target = lambda *_rest: folder
    assert window.extract_pages([2, 0], {"one_each": True, "take_away": True})
    assert [count_of(path) for path in sorted(folder.iterdir())] == [1, 1]
    assert "uno por página" in window.statusBar().currentMessage()
    wait_until(lambda: view.page_count == before - 2)
    settle(view, wait_until)
    assert view.undo()
    wait_until(lambda: view.page_count == before)


def test_the_dialogs_that_choose_pages(qt_app):
    dialog = ExtractPagesDialog(None, 10, 3, [1, 2])
    assert dialog.pages == [1, 2], "those picked in the miniatures"
    assert not dialog.one_each and not dialog.take_away and not dialog.keep_password
    dialog.one_each_box.setChecked(True)
    assert "2 documentos" in dialog.note.text()
    dialog.chooser.type_pages("4, 1-2")
    assert dialog.pages == [3, 0, 1], "in the order typed"
    dialog.chooser.type_pages("4-20")
    assert not dialog.go_button.isEnabled() and "10 páginas" in dialog.note.text()
    dialog.chooser.type_pages("7")
    assert not dialog.one_each, "a single page has nothing to be told apart"
    dialog.chooser.all_button.setChecked(True)
    assert dialog.go_button.isEnabled()
    dialog.take_away_box.setChecked(True)
    assert not dialog.go_button.isEnabled(), "the document would be left empty"
    dialog.deleteLater()

    dialog = DeletePagesDialog(None, 5, 4, [])
    assert dialog.pages == [4] and not dialog.chooser.picked_button.isVisibleTo(dialog)
    dialog.chooser.type_pages("2-")
    assert dialog.pages == [1, 2, 3, 4] and "4 páginas" in dialog.note.text()
    dialog.chooser.type_pages("1-")
    assert not dialog.go_button.isEnabled()
    dialog.deleteLater()


def test_a_heavy_work_goes_apart_and_can_be_cancelled(window, opened, tmp_path, monkeypatch):
    from app.ui import main_window

    monkeypatch.setattr(main_window, "LIGHT_WORK_BYTES", 0)
    _view, boe = opened()
    window.organize_target_answer = lambda suggested: str(tmp_path / "una.pdf")
    assert window.extract_pages([0])
    assert count_of(tmp_path / "una.pdf") == 1
    window._wait_for = lambda work, *_rest: work.stop()  # «Cancelar»
    window.merge_answer = [boe, boe]
    window.organize_target_answer = lambda suggested: str(tmp_path / "junto.pdf")
    assert not window.merge_documents()
    assert not [path for path in tmp_path.iterdir() if "junto" in path.name]
