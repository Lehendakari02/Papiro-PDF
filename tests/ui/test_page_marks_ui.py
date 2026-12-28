"""Tests for «Números y marca de agua» in the window (task O.9)."""

import shutil

import pymupdf
from PySide6.QtGui import QColor

from app.ui.main_window import Mode
from app.ui.page_marks_dialog import SETTING, PageMarksDialog


def open_copy(window, sample, tmp_path, wait_until, name="boe.pdf"):
    window.show_problem_dialogs = False
    path = tmp_path / name
    shutil.copy(sample(name), path)
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    return view, path


def settle(view, wait_until):
    wait_until(lambda: not view._changing)


def save(window, view, wait_until):
    window.save_document()
    wait_until(lambda: not view.saving)


def test_numbering_with_a_copy_watermark_saved_in_the_pdf(window, sample, tmp_path, wait_until):
    view, path = open_copy(window, sample, tmp_path, wait_until)
    count = view.page_count
    seen = {}

    def answer(dialog):
        seen["remove"] = dialog.remove_button.isVisibleTo(dialog)
        assert dialog.numbers.isChecked(), "page numbers come chosen the first time"
        dialog.watermark.setChecked(True)
        dialog.word.setCurrentText("COPIA")
        dialog.header.setText("Ley de prueba")
        dialog._show_preview()
        picture = dialog.picture.pixmap()
        seen["preview"] = picture is not None and not picture.isNull()
        return True

    window.page_marks_answer = answer
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["page_marks"].trigger()
    settle(view, wait_until)
    assert seen == {"remove": False, "preview": True}
    assert view.has_page_marks() and view.modified
    assert view.breaks_signatures, "a signature does not cover new page content"
    assert window.settings.get(SETTING)["marca"] is True, "remembered for next time"
    save(window, view, wait_until)
    with pymupdf.open(path) as doc:
        last = doc[count - 1].get_text()
        assert f"Página {count} de {count}" in last
        assert "COPIA" in last and "Ley de prueba" in last
    # Undo takes it away from the open document.
    assert view.undo()
    settle(view, wait_until)
    assert not view.has_page_marks()


def test_taking_them_away_after_opening_again(window, sample, tmp_path, wait_until):
    view, path = open_copy(window, sample, tmp_path, wait_until)
    window.page_marks_answer = lambda dialog: True
    assert window.put_page_marks()
    settle(view, wait_until)
    save(window, view, wait_until)
    window.close_document()
    assert window.open_document(path)  # now only the file says it has them
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    assert view.has_page_marks()

    def remove(dialog):
        assert dialog.remove_button.isVisibleTo(dialog)
        dialog.remove_button.click()
        return True

    window.page_marks_answer = remove
    assert window.put_page_marks()
    settle(view, wait_until)
    assert not view.has_page_marks()
    save(window, view, wait_until)
    with pymupdf.open(path) as doc:
        assert "Página 1 de" not in doc[0].get_text()


def test_the_dialog_builds_the_order(window):
    dialog = PageMarksDialog(None, None, None, 10, False, {"numerar": False})
    assert not dialog.put_button.isEnabled(), "nothing chosen: nothing to put"
    dialog.footer.setText("Anexo")
    dialog.some_pages.setChecked(True)
    dialog.first_page.setValue(2)
    dialog.start.setValue(1)
    order = dialog.order()
    assert dialog.put_button.isEnabled()
    assert order.texts == (("bottom-left", "Anexo"),)
    assert (order.first, order.last, order.start, order.total) == (1, 9, 1, 9)
    dialog.deleteLater()


def test_a_logo_and_a_colour_of_paper(window, sample, tmp_path, wait_until):
    view, path = open_copy(window, sample, tmp_path, wait_until)
    logo = tmp_path / "logo.png"
    seal = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 80, 80), False)
    seal.set_rect(seal.irect, (255, 255, 255))
    seal.set_rect(pymupdf.IRect(20, 20, 60, 50), (200, 0, 0))
    seal.save(logo)

    def answer(dialog):
        dialog.numbers.setChecked(False)
        assert not dialog.put_button.isEnabled()
        dialog.watermark.setChecked(True)
        dialog.with_picture.setChecked(True)
        assert dialog.order().watermark is None, "no picture yet"
        dialog.image_answer = str(logo)
        dialog.choose_button.click()
        index = dialog.picture_place.findData("top-right")
        dialog.picture_place.setCurrentIndex(index)
        dialog.picture_place.activated.emit(index)
        assert dialog.strength.value() == 100, "a logo in a corner is not see-through"
        dialog.paper.setChecked(True)
        dialog.paper_color.ask = lambda _color: QColor("#ffe0c0")
        dialog.paper_color.activated.emit(dialog.paper_color.count() - 1)
        assert dialog.order().background == QColor("#ffe0c0").getRgbF()[:3]
        assert dialog.tabs.tabText(1).startswith("✓") and dialog.tabs.tabText(2).startswith("✓")
        return True

    window.page_marks_answer = answer
    assert window.put_page_marks()
    settle(view, wait_until)
    save(window, view, wait_until)
    with pymupdf.open(path) as doc:
        red, green, blue = doc[0].get_pixmap().pixel(5, 400)
        assert red == 255 and abs(green - 224) <= 1 and abs(blue - 192) <= 1
        assert doc[0].get_images()
    kept = window.settings.get(SETTING)
    again = PageMarksDialog(None, path, None, 3, True, kept)
    assert again.with_picture.isChecked() and again.image and again.strength.value() == 100
    assert again.order().background == QColor("#ffe0c0").getRgbF()[:3]
    logo.unlink()
    gone = PageMarksDialog(None, path, None, 3, True, kept)
    assert gone.with_text.isChecked(), "without its picture it starts with the text"
    for dialog in (again, gone):
        dialog.deleteLater()


def test_every_choice_can_be_drawn(qt_app, sample):
    """Without a document (many at once) and with one, whatever is chosen."""
    dialog = PageMarksDialog(None, None, None, 0, False, None, several=True)
    assert dialog.order().digits == 6 and dialog.continuous
    dialog.header.setText("Expediente")
    dialog.watermark.setChecked(True)
    dialog._show_preview()
    assert not dialog.picture.pixmap().isNull()
    summary = dialog.summary()
    assert summary.startswith("Números seguidos desde «000001»") and "«COPIA»" in summary
    dialog.some_pages.setChecked(True)
    dialog.first_page.setValue(3)
    assert dialog.order().first == 2
    dialog.deleteLater()


def test_numbers_over_what_is_written_are_told_and_moved(qt_app, sample):
    dialog = PageMarksDialog(None, sample("boe.pdf"), None, 39, False)
    assert not dialog.warning.isHidden() and "encima" in dialog.warning.text()
    before = dialog.distance.value()
    dialog.move_button.click()
    assert dialog.distance.value() != before
    dialog._show_preview()
    assert dialog.warning.isHidden() and dialog.move_button.isHidden()
    dialog.after_button.click()
    assert "2" in dialog.picture_title.text()
    dialog.reject()
    dialog.deleteLater()


def test_who_asks_only_for_a_watermark_does_not_get_numbers_too(qt_app, sample):
    """Audit V.18: the numbers come ticked, in another tab."""
    dialog = PageMarksDialog(None, sample("boe.pdf"), None, 39, False)
    dialog.watermark.click()
    assert not dialog.numbers.isChecked()
    assert dialog.order().texts == () and dialog.order().watermark is not None
    dialog.reject()
    chosen = PageMarksDialog(None, sample("boe.pdf"), None, 39, False)
    chosen.numbers.click()
    chosen.numbers.click()
    chosen.watermark.click()
    assert chosen.numbers.isChecked(), "asked for by hand: they stay"
    chosen.reject()
    before = PageMarksDialog(None, sample("boe.pdf"), None, 39, False, {"numerar": True})
    before.watermark.click()
    assert before.numbers.isChecked(), "remembered from another time: they stay"
    before.reject()
