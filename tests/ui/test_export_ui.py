"""Tests for «Exportar» in the window: pages as pictures, the text as a file."""

import shutil

import pymupdf
import pytest

from app.core.export import JPEG
from app.ui.main_window import EXPORT_SETTING, Mode
from app.ui.organize_dialogs import EXCEL, POWERPOINT, TEXT, WORD, ExportDialog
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


def test_the_page_being_read_as_a_png(window, opened, tmp_path):
    view, path = opened()
    asked = []
    window.export_answer = lambda dialog: True
    window.export_target_answer = lambda proposal: asked.append(proposal) or proposal
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["export"].trigger()
    assert asked[0] == tmp_path / "boe - página 01.png"
    picture = pymupdf.Pixmap(asked[0])
    assert abs(picture.width - view._sizes[0].width * 150 / 72) <= 1, "at 150 ppp"
    assert "boe - página 01.png" in window.statusBar().currentMessage()


def test_several_pages_go_into_a_folder(window, opened, tmp_path):
    opened()
    folder = tmp_path / "imagenes"
    folder.mkdir()

    def answer(dialog):
        dialog.these_pages.setChecked(True)
        dialog.ranges_edit.setText("2-3, 5")
        dialog.kind_box.setCurrentIndex(dialog.kind_box.findData(JPEG))
        return True

    window.export_answer = answer
    window.export_target_answer = lambda proposal: folder
    assert window.export_pages()
    assert sorted(p.name for p in folder.iterdir()) == [
        "boe - página 02.jpg",
        "boe - página 03.jpg",
        "boe - página 05.jpg",
    ]
    assert window.settings.get(EXPORT_SETTING)["kind"] == JPEG, "remembered for next time"


def test_the_text_of_the_whole_document(window, opened, tmp_path):
    view, _path = opened()

    def answer(dialog):
        dialog.as_text.setChecked(True)
        dialog.all_pages.setChecked(True)
        return True

    window.export_answer = answer
    window.export_target_answer = lambda proposal: proposal
    assert window.export_pages()
    text = (tmp_path / "boe.txt").read_text(encoding="utf-8")
    assert "Constitución Española" in text
    assert text.count("— Página ") == view.page_count


def test_the_pages_picked_in_the_miniatures_are_offered(window, opened):
    view, _path = opened()
    window.show_side_panel(Tab.THUMBNAILS)
    window.side_panel.thumbnails.pick_pages([1, 4])
    seen = []
    window.export_answer = lambda dialog: seen.append(dialog.pages) and False
    window.export_pages()
    assert seen == [[1, 4]]


def test_wrong_pages_are_said(qt_app):
    dialog = ExportDialog(None, 10, 0, [])
    dialog.these_pages.setChecked(True)
    dialog.ranges_edit.setText("3-x")
    dialog.accept()
    assert dialog.result() != ExportDialog.DialogCode.Accepted
    assert "1-3, 7" in dialog.problem.text()
    dialog.ranges_edit.setText("11")
    assert dialog.pages == []
    dialog.deleteLater()


def test_the_choices_of_last_time_come_back(qt_app):
    dialog = ExportDialog(
        None, 5, 2, [], {"what": TEXT, "kind": JPEG, "resolution": 300, "annotations": False}
    )
    assert dialog.what == TEXT
    assert dialog.kind == JPEG and dialog.resolution == 300 and not dialog.annotations
    assert dialog.pages == [2], "the page being read"
    dialog.deleteLater()


def test_changes_not_saved_are_saved_first(window, opened, tmp_path, wait_until):
    view, path = opened()
    assert view.rotate_pages([0], 90)
    settle(view, wait_until)
    window.save_first_answer = True
    window.export_answer = lambda dialog: True
    window.export_target_answer = lambda proposal: proposal
    window.export_pages()
    settle(view, wait_until)
    wait_until(lambda: (tmp_path / "boe - página 01.png").exists())
    picture = pymupdf.Pixmap(tmp_path / "boe - página 01.png")
    assert picture.width > picture.height, "the page turned is exported turned"


def test_pass_to_word_makes_a_docx_of_the_whole_document(window, opened, tmp_path):
    import zipfile

    view, _path = opened()
    window.open_exported = False
    seen = []

    def answer(dialog):
        seen.append((dialog.what, dialog.windowTitle()))
        dialog.all_pages.setChecked(True)
        return True

    window.export_answer = answer
    window.export_target_answer = lambda proposal: proposal
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["to_word"].trigger()
    assert seen == [(WORD, "Pasar a Word")]
    target = tmp_path / "boe.docx"
    with zipfile.ZipFile(target) as package:
        assert "Constitución Española" in package.read("word/document.xml").decode()
    assert "boe.docx" in window.statusBar().currentMessage()
    assert window.settings.get(EXPORT_SETTING)["what"] == WORD


def test_the_word_choices_come_back(qt_app):
    dialog = ExportDialog(
        None, 5, 0, [], {"what": WORD, "keep_pages": True, "word_annotations": False}
    )
    assert dialog.what == WORD and dialog.word_options.isEnabled()
    assert dialog.remembered()["keep_pages"] is True
    assert dialog.remembered()["word_annotations"] is False
    dialog.as_images.setChecked(True)
    assert not dialog.word_options.isEnabled()
    dialog.deleteLater()


def test_the_tables_go_to_an_excel_book(window, tmp_path):
    import openpyxl

    path = tmp_path / "cuentas.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        for y in (100, 120, 140):
            page.draw_line((72, y), (330, y))
        for x in (72, 200, 330):
            page.draw_line((x, 100), (x, 140))
        for place, word in (
            ((76, 114), "Mes"),
            ((204, 114), "Total"),
            ((76, 134), "Mayo"),
            ((204, 134), "7,5"),
        ):
            page.insert_text(place, word, fontsize=10)
        doc.new_page()
        doc.save(path)
    assert window.open_document(path)
    window.open_exported = False
    titles, told = [], []
    window.export_answer = lambda dialog: titles.append((dialog.what, dialog.windowTitle())) or True
    window.export_target_answer = lambda proposal: proposal
    window._show_problem = lambda title, text, *rest: told.append((title, text))
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["to_excel"].trigger()
    assert titles == [(EXCEL, "Pasar tablas a Excel")]
    (made,) = window.last_export
    assert made.name.startswith("cuentas") and made.suffix == ".xlsx"
    assert openpyxl.load_workbook(made).active["B2"].value == 7.5
    assert "Lleva 1 tabla." in window.statusBar().currentMessage()
    before = set(tmp_path.iterdir())
    assert not window.export_pages({"what": EXCEL, "pages": [1]})
    assert told[0][0] == "No se han encontrado tablas" and "Reconocer texto" in told[0][1]
    assert set(tmp_path.iterdir()) == before


def test_pass_to_powerpoint_makes_the_slides_of_the_whole_document(window, opened, tmp_path):
    import zipfile

    view, _path = opened()
    window.open_exported = False
    seen = []

    def answer(dialog):
        seen.append((dialog.what, dialog.windowTitle(), dialog.pages == list(range(dialog.count))))
        assert dialog.slide_options.isEnabled() and not dialog.word_options.isEnabled()
        dialog.slide_annotations_box.setChecked(False)
        return True

    window.export_answer = answer
    window.export_target_answer = lambda proposal: proposal
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["to_powerpoint"].trigger()
    assert seen == [(POWERPOINT, "Pasar a PowerPoint", True)]
    with zipfile.ZipFile(tmp_path / "boe.pptx") as package:
        slides = [name for name in package.namelist() if name.startswith("ppt/slides/slide")]
        assert len(slides) == view.page_count
        assert "Constitución Española" in package.read("ppt/slides/slide1.xml").decode()
    assert "boe.pptx" in window.statusBar().currentMessage()
    kept = window.settings.get(EXPORT_SETTING)
    assert kept["what"] == POWERPOINT and kept["slide_annotations"] is False


def test_a_scan_without_text_makes_no_empty_file(window, sample, tmp_path):
    """Audit V.18: it wrote a file with nothing but the headings of the pages."""
    window.show_problem_dialogs = False
    path = tmp_path / "escaneado.pdf"
    path.write_bytes(sample("escaneado.pdf").read_bytes())
    assert window.open_document(path)

    def answer(dialog):
        dialog.as_text.setChecked(True)
        dialog.all_pages.setChecked(True)
        return True

    window.export_answer = answer
    window.export_target_answer = lambda proposal: proposal
    assert not window.export_pages()
    assert not (tmp_path / "escaneado.txt").exists()


@pytest.mark.parametrize("what", [WORD, EXCEL, POWERPOINT])
def test_to_office_starts_with_the_whole_document(window, opened, what):
    opened()
    offered = []

    def look(dialog):
        offered.append((dialog.all_pages.isChecked(), len(dialog.pages)))
        return False

    window.export_answer = look
    window.export_pages(preset={"what": what})
    assert offered == [(True, window.pdf_view.page_count)]
