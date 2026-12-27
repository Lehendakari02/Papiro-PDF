"""«Recortar páginas» from the window: cut, see the page smaller, Deshacer."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest

from app.core.document import PageSize
from app.core.printing import Subset
from app.ui.crop_dialog import CropChoice, CropDialog


def _open(window, sample, wait_until):
    window.show_problem_dialogs = False
    assert window.open_document(sample("boe.pdf"))
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    return view


def test_white_margins_are_cut_and_undone(window, sample, wait_until):
    view = _open(window, sample, wait_until)
    before = view._sizes[0]
    counts = []
    view.cropped.connect(counts.append)
    window.crop_answer = CropChoice([0, 1], ("auto", 0.0))  # right down to the text
    assert window.crop_pages()
    wait_until(lambda: counts)
    assert counts == [2]
    wait_until(lambda: view._sizes[0] != before)  # once the helper has done it
    after = view._sizes[0]
    assert after.width < before.width - 30 and after.height < before.height - 30
    assert view._sizes[2] == before, "only the pages asked for"
    assert view.modified
    view.undo()
    wait_until(lambda: view._sizes[0] == before)


def test_nothing_to_cut_is_said(window, sample, wait_until):
    view = _open(window, sample, wait_until)
    counts = []
    view.cropped.connect(counts.append)
    window.crop_answer = CropChoice([0], ("whole",))
    window.crop_pages()
    wait_until(lambda: counts)
    assert counts == [0]
    assert not view.modified


def test_the_window_gives_the_measures_in_points(qt_app):
    dialog = CropDialog(3, 10)
    dialog.room_button.setChecked(True)
    for box in dialog.measure_boxes.values():
        box.setValue(0)
    dialog.measure_boxes["izquierda"].setValue(25)
    dialog.this_page.setChecked(True)
    dialog.accept()
    assert dialog.choice.pages == [3]
    assert dialog.choice.how[0] == "room"
    assert abs(dialog.choice.how[1] - 25 * 72 / 25.4) < 0.01 and dialog.choice.how[2:] == (0, 0, 0)
    assert dialog.remembered()["modo"] == "room"
    dialog.deleteLater()


def test_the_window_leaves_6_mm_around_what_is_printed_unless_changed(qt_app):
    dialog = CropDialog(0, 2)
    assert dialog.air_box.value() == 6
    dialog.accept()
    assert dialog.choice.how[0] == "auto"
    assert abs(dialog.choice.how[1] - 6 * 72 / 25.4) < 0.01
    dialog.air_box.setValue(0)
    assert dialog.remembered()["aire"] == 0
    again = CropDialog(0, 2, dialog.remembered())
    assert again.air_box.value() == 0
    dialog.deleteLater()
    again.deleteLater()


def with_page(qt_app, count=3):
    """The window with a page of 100 × 200 mm: black from 20 mm to 80, and
    from 50 to 150."""
    side = 72 / 25.4
    dialog = CropDialog(0, count, None, None, [PageSize(100 * side, 200 * side)] * count)
    picture = QImage(200, 400, QImage.Format.Format_RGB888)
    picture.fill(QColor("white"))
    painter = QPainter(picture)
    painter.fillRect(40, 100, 120, 200, QColor("black"))
    painter.end()
    dialog.show()
    qt_app.processEvents()
    dialog.set_picture(0, picture)
    return dialog


def spot(preview, x_mm: float, y_mm: float) -> QPoint:
    page = preview.page_rect()
    return QPoint(
        round(page.left() + page.width() * x_mm / 100),
        round(page.top() + page.height() * y_mm / 200),
    )


def test_the_white_margins_are_shown_before_cutting_them(qt_app):
    dialog = with_page(qt_app)
    dialog.air_box.setValue(5)
    assert "70 × 110 mm" in dialog.told.text()
    dialog.whole_button.setChecked(True)
    assert "estaba recortado" in dialog.told.text() and not dialog.preview.by_hand
    dialog.deleteLater()


def test_the_part_that_stays_is_marked_on_the_page(qt_app):
    """Audit V.18: only with millimetres, one had to guess."""
    dialog = with_page(qt_app)
    dialog.whole_button.setChecked(True)
    dialog.measure_boxes["izquierda"].setValue(0)
    for box in dialog.measure_boxes.values():
        box.setValue(0)
    dialog.room_button.setChecked(True)
    preview = dialog.preview
    left, still = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier

    def drag(start, end):
        QTest.mousePress(preview, left, still, spot(preview, *start))
        QTest.mouseMove(preview, spot(preview, *end))
        QTest.mouseRelease(preview, left, still, spot(preview, *end))

    def cut():
        return [round(box.value()) for box in dialog.measure_boxes.values()]

    def near(found, wanted):
        return all(abs(a - b) <= 1 for a, b in zip(found, wanted, strict=True))

    drag((20, 50), (80, 150))  # a new part
    assert near(cut(), [20, 50, 20, 50]), cut()
    drag((20, 100), (30, 100))  # its left side
    assert near(cut(), [30, 50, 20, 50]), cut()
    drag((50, 100), (60, 120))  # the whole of it
    assert near(cut(), [40, 70, 10, 30]), cut()
    drag((50, 120), (99, 120))  # never out of the page
    assert near(cut(), [50, 70, 0, 30]), cut()
    dialog.subset_box.setCurrentIndex(dialog.subset_box.findData(Subset.EVEN))
    dialog.accept()
    assert dialog.choice.pages == [1] and dialog.choice.how[0] == "room"
    dialog.deleteLater()


def test_going_to_another_page_asks_for_its_picture(qt_app):
    dialog = with_page(qt_app)
    asked = []
    dialog.picture_wanted.connect(asked.append)
    dialog.after_button.click()
    assert asked == [1] and "Página 2 de 3" in dialog.title.text()
    dialog.deleteLater()


def test_the_page_comes_from_the_document_as_it_is(window, sample, wait_until, monkeypatch):
    _open(window, sample, wait_until)

    def choose(dialog):
        dialog.show()
        wait_until(lambda: 0 in dialog._pictures)
        return CropDialog.DialogCode.Rejected

    monkeypatch.setattr(CropDialog, "exec", choose)
    assert not window.crop_pages()
