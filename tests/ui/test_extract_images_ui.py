"""«Sacar las imágenes» in the window, and one with the right button."""

import pymupdf
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from app.ui.main_window import Mode


@pytest.fixture
def photo():
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 80), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    return pix.tobytes("jpeg")


@pytest.fixture
def view(window, photo, tmp_path, wait_until):
    window.show_problem_dialogs = False
    doc = pymupdf.open()
    doc.new_page().insert_image((100, 100, 340, 260), stream=photo)
    doc.new_page().insert_text((72, 72), "Solo texto")
    doc.save(tmp_path / "fotos.pdf")
    assert window.open_document(tmp_path / "fotos.pdf")
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    return window.pdf_view


def over(view, x, y) -> QPoint:
    rect = view._page_rect_in_view(0) if hasattr(view, "_page_rect_in_view") else None
    if rect is not None:
        return QPoint(round(rect.x() + x * view._zoom), round(rect.y() + y * view._zoom))
    for across in range(0, view.viewport().width(), 4):
        for down in range(0, view.viewport().height(), 4):
            point = view._point_on_page(QPoint(across, down))
            if point and point[0] == 0 and abs(point[1] - x) < 5 and abs(point[2] - y) < 5:
                return QPoint(across, down)
    raise AssertionError("that place is not seen")


def test_all_of_them_into_a_folder(window, view, photo, tmp_path):
    folder = tmp_path / "salida"
    window.export_target_answer = lambda _proposal: folder

    def answer(dialog):
        assert dialog.as_pictures.isChecked() and dialog.pages == [0, 1]
        return True

    window.export_answer = answer
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["extract_images"].trigger()
    files = list(folder.iterdir())
    assert len(files) == 1 and files[0].read_bytes() == photo


def test_pages_without_pictures_are_told(window, view, tmp_path):
    problems = []
    window._show_problem = lambda title, text: problems.append(title)
    window.export_target_answer = lambda _proposal: tmp_path / "nada"
    assert not window.export_pages({"what": "fotos", "pages": [1]})
    assert problems == ["No se han encontrado imágenes"]
    assert not (tmp_path / "nada").exists()


def test_one_with_the_right_button(window, view, photo, tmp_path, wait_until):
    menu = view.context_menu(over(view, 200, 180))
    actions = {action.text(): action for action in menu.actions()}
    window.export_target_answer = lambda proposal: proposal
    actions["Guardar la imagen…"].trigger()
    wait_until(lambda: (tmp_path / "fotos - imagen.jpg").exists())
    assert (tmp_path / "fotos - imagen.jpg").read_bytes() == photo
    QApplication.clipboard().clear()
    actions["Copiar la imagen"].trigger()
    wait_until(lambda: not QApplication.clipboard().image().isNull())
    assert QApplication.clipboard().image().width() == 120
    outside = view.context_menu(over(view, 60, 60))
    assert "Guardar la imagen…" not in {action.text() for action in outside.actions()}
