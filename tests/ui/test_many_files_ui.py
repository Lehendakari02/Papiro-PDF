"""«Varios archivos a la vez» in the window."""

import shutil

import pymupdf

from app.core import many_files
from app.core.document import PdfDocument
from app.ui.main_window import MANY_FILES_SETTING
from app.ui.many_files_dialog import FOLDER, ManyFilesDialog
from app.ui.page_marks_dialog import OWN_STYLE


def choose(box, value) -> None:
    box.setCurrentIndex(box.findData(value))
    assert box.currentData() == value


def test_a_whole_folder_and_the_list_of_those_that_failed(window, sample, tmp_path):
    window.show_problem_dialogs = False
    place, out = tmp_path / "docs", tmp_path / "copias"
    (place / "curso").mkdir(parents=True)
    out.mkdir()
    for name in ("boe.pdf", "con-contrasena.pdf", "escaneado.pdf"):
        shutil.copy(sample(name), place)
    shutil.copy(sample("boe.pdf"), place / "curso" / "tema.pdf")

    def answer(dialog):
        assert not dialog.start_button.isEnabled()
        choose(dialog.work_box, many_files.TO_TEXT)
        dialog.subfolders_box.setChecked(True)
        dialog.add([place])  # as when it is dropped on the list
        dialog.folder = out
        choose(dialog.where_box, FOLDER)
        assert dialog.start_button.isEnabled() and "4" in dialog.start_button.text()
        return True

    window.many_files_answer = answer
    window.feature_actions["many_files"].trigger()
    assert sorted(path.relative_to(out).as_posix() for path in out.rglob("*.txt")) == [
        "boe.txt",
        "curso/tema.txt",
    ]
    said = window.many_files_summary
    assert "Hechos 2 de 4 archivos." in said
    assert "«con-contrasena.pdf»: tiene contraseña" in said
    assert "«escaneado.pdf»: es un escaneado sin texto" in said
    # The next time it starts with the same choices.
    again = ManyFilesDialog(window, [], window.settings.get(MANY_FILES_SETTING))
    assert again.work == many_files.TO_TEXT and again.options.folder == out
    assert again.subfolders_box.isChecked()


def test_the_password_of_an_open_document_is_used(window, sample, tmp_path):
    window.show_problem_dialogs = False
    path = tmp_path / "con-contrasena.pdf"
    shutil.copy(sample("con-contrasena.pdf"), path)
    window.ask_password = lambda asked: PdfDocument(asked, "lector")
    assert window.open_document(path)

    def answer(dialog):
        choose(dialog.work_box, many_files.TO_TEXT)
        dialog.add_open_button.click()
        return True

    window.many_files_answer = answer
    assert window.do_many_files()
    assert path.with_suffix(".txt").exists()


def test_what_each_work_shows(qt_app, tmp_path):
    dialog = ManyFilesDialog(None)
    assert dialog.form.isRowVisible(dialog.level_box)
    assert not dialog.form.isRowVisible(dialog.kind_box)
    choose(dialog.work_box, many_files.TO_IMAGES)
    assert dialog.form.isRowVisible(dialog.kind_box)
    dialog.add([tmp_path])
    assert dialog.list.count() == 0 and tmp_path.name in dialog.note.text()
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF-")
    dialog.add([path, path])
    assert dialog.list.count() == 1
    dialog.list.selectAll()
    dialog.remove_button.click()
    assert not dialog.tasks and not dialog.start_button.isEnabled()


def test_a_file_of_several_documents_numbered_in_order(window, tmp_path):
    window.show_problem_dialogs = False
    for name, count in (("a.pdf", 2), ("b.pdf", 3)):
        with pymupdf.open() as doc:
            for _number in range(count):
                doc.new_page()
            doc.save(tmp_path / name)
    assert window.open_document(tmp_path / "a.pdf")

    def several(dialog):
        dialog.before.setText("EXP-")
        dialog.several_button.click()
        return False

    def answer(dialog):
        assert dialog.work == many_files.MARKS
        assert [task.path.name for task in dialog.tasks] == ["a.pdf"], "the open one is there"
        dialog.marks_answer = choose_numbers
        dialog.marks_button.click()
        assert "EXP-000001" in dialog.marks_label.text()
        dialog.add([tmp_path / "b.pdf"])
        dialog.list.setCurrentRow(1)
        dialog.up_button.click()
        assert [task.path.name for task in dialog.tasks] == ["b.pdf", "a.pdf"]
        return True

    def choose_numbers(dialog):
        assert dialog.before.text() == "EXP-", "what was written in the other window"
        choose(dialog.number_style, OWN_STYLE)
        choose(dialog.digits, 6)
        return True

    window.page_marks_answer = several
    window.many_files_answer = answer
    assert window.put_page_marks()
    assert "«b.pdf»: páginas 000001 a 000003" in window.many_files_summary
    assert "«a.pdf»: páginas 000004 a 000005" in window.many_files_summary
    with pymupdf.open(tmp_path / "a (numerado).pdf") as doc:
        assert "EXP-000005" in doc[1].get_text()
