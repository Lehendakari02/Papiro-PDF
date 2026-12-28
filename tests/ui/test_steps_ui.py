"""«Varias tareas seguidas» in the window (task V.16)."""

import pymupdf
import pytest
from PySide6.QtWidgets import QBoxLayout

from app.core import many_files
from app.core.many_files import (
    BLANK,
    COMPRESS,
    MARKS,
    PDFA,
    PROTECT,
    READ,
    STEPS,
    TO_PDF,
    TO_TEXT,
    TO_WORD,
)
from app.ui.main_window import TASK_LISTS_SETTING
from app.ui.many_files_dialog import FOLDER, ManyFilesDialog


def make(path, *texts):
    with pymupdf.open() as doc:
        for text in texts:
            page = doc.new_page()
            if text:
                page.insert_text((72, 200), text)
        doc.save(path)
    return path


@pytest.fixture
def dialog(qt_app):
    made = ManyFilesDialog(None, [], {"work": STEPS})
    yield made
    made.deleteLater()


def test_a_folder_done_with_a_list_kept_and_used_again(window, tmp_path):
    window.show_problem_dialogs = False
    place, out = tmp_path / "docs", tmp_path / "copias"
    place.mkdir()
    out.mkdir()
    make(place / "a.pdf", "uno", "", "dos")
    make(place / "b.pdf", "tres")

    def first(dialog):
        assert dialog.work == STEPS and not dialog.start_button.isEnabled()
        for work in (COMPRESS, MARKS, BLANK):
            dialog.steps.add(work)
        assert dialog.steps.works == [BLANK, MARKS, COMPRESS]
        dialog.steps.ask_name = lambda _current: "Mis  escaneados "
        assert dialog.steps.save()
        dialog.add([place])
        dialog.folder = out
        dialog.where_box.setCurrentIndex(dialog.where_box.findData(FOLDER))
        assert dialog.start_button.isEnabled()
        return True

    window.many_files_answer = first
    window.feature_actions["task_list"].trigger()
    assert "Hechos 2 de 2 archivos." in window.many_files_summary
    assert "«a.pdf»: páginas 000001 a 000002" in window.many_files_summary
    with pymupdf.open(out / "b.pdf") as doc:
        assert "000003" in doc[0].get_text()
    kept = window.settings.get(TASK_LISTS_SETTING)
    assert [one["nombre"] for one in kept] == ["Mis escaneados"]
    seen = []

    def again(dialog):
        seen.append((dialog.steps.list_name, dialog.steps.works))
        dialog.steps.set_works([])
        dialog.steps.choose_list("Mis escaneados")
        seen.append((dialog.steps.list_name, dialog.steps.works))
        return False

    window.many_files_answer = again
    window.feature_actions["task_list"].trigger()
    assert seen == [("Mis escaneados", [BLANK, MARKS, COMPRESS])] * 2


def test_the_open_document_is_there_to_begin_with(window, sample):
    window.open_document(sample("boe.pdf"))
    seen = []
    window.many_files_answer = lambda dialog: seen.extend(dialog.tasks)
    window.feature_actions["task_list"].trigger()
    assert [task.path.name for task in seen] == ["boe.pdf"]


def test_each_step_shows_its_choices(dialog):
    assert not dialog.form.isRowVisible(dialog.level_box)
    dialog.steps.add(COMPRESS)
    assert dialog.form.isRowVisible(dialog.level_box)
    assert not dialog.steps.keep_pdf.isVisibleTo(dialog)
    dialog.steps.add(TO_WORD)
    assert dialog.steps.keep_pdf.isVisibleTo(dialog)
    dialog.steps.keep_pdf.setChecked(False)
    options = dialog.options
    assert options.works == (TO_WORD, COMPRESS) and not options.keep_pdf
    assert dialog.body.direction() == QBoxLayout.Direction.LeftToRight
    dialog.work_box.setCurrentIndex(dialog.work_box.findData(COMPRESS))
    assert dialog.body.direction() == QBoxLayout.Direction.TopToBottom
    assert dialog.options.steps == ()


def test_moving_and_taking_steps_away(dialog):
    steps = dialog.steps
    steps.set_works([BLANK, READ, COMPRESS])
    steps.list.setCurrentRow(2)
    steps.up_button.click()
    assert steps.works == [BLANK, COMPRESS, READ]
    assert steps.list.currentItem().text().startswith("2. Comprimir")
    steps.remove_button.click()
    assert steps.works == [BLANK, READ]
    steps._fill_menu()
    free = {action.text(): action.isEnabled() for action in steps.add_menu.actions()}
    assert not free["Quitar las hojas en blanco"] and free["Comprimir (que ocupen menos)"]


def test_what_would_go_wrong_is_said_before(dialog, tmp_path):
    dialog.add([make(tmp_path / "a.pdf", "uno")])
    dialog.steps.set_works([PDFA, COMPRESS])
    assert "PDF/A" in dialog.note.text() and not dialog.start_button.isEnabled()
    dialog.steps.set_works([COMPRESS, PROTECT])
    assert "contraseña" in dialog.note.text() and not dialog.start_button.isEnabled()
    dialog.password_edit.setText("abcd")
    assert dialog.start_button.isEnabled()
    assert dialog.options.steps[1].password == "abcd"
    assert "abcd" not in str(dialog.remembered())
    dialog.steps.set_works([MARKS])
    dialog.marks_choice = {"marca": True, "con_imagen": True, "imagen": str(tmp_path / "x.png")}
    dialog._update()
    assert "x.png" in dialog.note.text() and not dialog.start_button.isEnabled()


def test_the_files_of_a_folder_that_are_not_pdf(dialog, tmp_path):
    make(tmp_path / "a.pdf", "uno")
    (tmp_path / "b.txt").write_text("dos", encoding="utf-8")
    dialog.steps.set_works([COMPRESS])
    dialog.add([tmp_path])
    assert dialog.list.count() == 1 and "Pasar a PDF" in dialog.note.text()
    dialog.steps.add(TO_PDF)
    dialog.add([tmp_path])
    assert dialog.list.count() == 2


def test_the_lists_are_changed_and_deleted(qt_app):
    kept = []
    bad = [{"nombre": "Rota", "pasos": ["no existe"]}, 3, {"nombre": "", "pasos": [READ]}]
    dialog = ManyFilesDialog(None, [], {"work": STEPS}, None, bad, kept.append)
    steps = dialog.steps
    assert steps.lists == []
    steps.choose_list("Escaneados para guardar")
    assert steps.works == [BLANK, READ, COMPRESS] and not steps.delete_button.isEnabled()
    dialog.level_box.setCurrentIndex(1)
    steps.ask_name = lambda _current: "Mía"
    assert steps.save()
    dialog.level_box.setCurrentIndex(0)
    steps.set_works([READ])
    steps.ask_sure = lambda _question: False
    assert not steps.save()  # there is another with that name
    steps.choose_list("Mía")
    assert steps.works == [BLANK, READ, COMPRESS]
    assert dialog.level_box.currentIndex() == 1  # with its own choices
    assert not steps.delete()
    steps.ask_sure = lambda _question: True
    assert steps.delete() and steps.lists == [] and kept[-1] == []
    dialog.deleteLater()


def test_the_step_that_fails_is_named(window, tmp_path):
    from app.ui.many_files_dialog import ManyFilesResult

    path = tmp_path / "a.pdf"
    options = many_files.Options(STEPS, steps=(many_files.Options(TO_TEXT),))
    failed = many_files.Outcome(path, many_files.FAILED, failed_at=TO_TEXT)
    result = ManyFilesResult(window, options, [failed], 1, False)
    assert result.failures == ["«a.pdf»: no se ha podido hacer el paso «Pasar a texto»."]
    result.deleteLater()
