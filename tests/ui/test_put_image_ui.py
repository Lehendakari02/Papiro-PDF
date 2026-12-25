"""«Poner imagen» (task H.3): chosen, pasted or dropped on the page."""

import shutil

import pymupdf
import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QGuiApplication, QImage

from app.core.drawing import PICTURE
from app.ui import picture_input
from app.ui.pdf_view import PdfView
from tests.ui.test_forms_ui import settle


@pytest.fixture(autouse=True)
def clean_clipboard(qt_app):
    PdfView.copied = None
    QGuiApplication.clipboard().clear()
    yield
    PdfView.copied = None
    QGuiApplication.clipboard().clear()


def image(wide=200, high=100) -> QImage:
    made = QImage(wide, high, QImage.Format.Format_RGB32)
    made.fill(Qt.GlobalColor.darkGreen)
    return made


@pytest.fixture
def view(window, sample, tmp_path, wait_until):
    path = tmp_path / "doc.pdf"
    shutil.copy(sample("escaneado.pdf"), path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    return window.pdf_view


def put_ones(view, wait_until, how_many=1):
    settle(view, wait_until)
    wait_until(lambda: len(view.drawings_of(0) or ()) == how_many)
    return view.drawings_of(0)


def dropped(window, view, data, at) -> None:
    where = view.viewport().mapTo(window, at)
    event = QDropEvent(
        QPointF(where),
        Qt.DropAction.CopyAction,
        data,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dropEvent(event)


def test_a_chosen_picture_goes_on_the_page_picked_and_is_saved(window, view, tmp_path, wait_until):
    file = tmp_path / "foto.png"
    image().save(str(file))
    window.add_image_answer = [str(file)]
    window.feature_actions["add_image"].trigger()
    drawn = put_ones(view, wait_until)[0]
    assert drawn.kind == PICTURE and drawn.image
    assert drawn.rect[2] - drawn.rect[0] == pytest.approx(150, abs=1), "as big as on the screen"
    assert view.picked_item() is not None, "ready to be moved"
    assert not view.signed_by_hand
    assert view.undo()
    put_ones(view, wait_until, 0)


def test_several_pictures_do_not_cover_each_other(window, view, tmp_path, wait_until):
    files = []
    for name in ("a.png", "b.png"):
        image().save(str(tmp_path / name))
        files.append(str(tmp_path / name))
    assert window.add_image(files)
    first, second = put_ones(view, wait_until, 2)
    assert first.rect[:2] != second.rect[:2]


def test_what_is_not_a_picture_is_said(window, view, tmp_path):
    file = tmp_path / "foto.png"
    file.write_bytes(b"no")
    assert not window.add_image([str(file)])
    assert "imagen" in window.statusBar().currentMessage()


def test_a_screenshot_is_pasted(window, view, wait_until):
    assert not window.paste_action.isEnabled()
    QGuiApplication.clipboard().setImage(image())
    assert window.paste_action.isEnabled()
    window.paste_action.trigger()
    assert put_ones(view, wait_until)[0].image


def test_the_last_thing_copied_is_pasted(window, view, wait_until):
    QGuiApplication.clipboard().setImage(image())
    window.paste()
    put_ones(view, wait_until)
    QGuiApplication.clipboard().setImage(image(80, 80))
    assert view.copy_picked(), "copied after the screenshot"
    window.paste()
    one, two = put_ones(view, wait_until, 2)
    assert one.rect[2] - one.rect[0] == pytest.approx(two.rect[2] - two.rect[0], abs=1)
    QGuiApplication.clipboard().setImage(image(40, 40))  # and now a screenshot again
    window.paste()
    widths = [round(d.rect[2] - d.rect[0]) for d in put_ones(view, wait_until, 3)]
    assert sorted(widths) == [30, 150, 150]


def test_a_picture_dropped_on_the_page_goes_there(window, view, tmp_path, wait_until):
    file = tmp_path / "foto.png"
    image(40, 40).save(str(file))
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(file))])
    at = view.viewport().rect().center() + QPoint(0, 60)
    dropped(window, view, data, at)
    rect = put_ones(view, wait_until)[0].rect
    _page, x, y = view._page_point(at)
    assert rect[0] < x < rect[2] and rect[1] < y < rect[3]
    assert len(window.documents) == 1, "not opened apart"


def test_a_picture_dropped_out_of_the_page_is_opened(window, view, tmp_path, wait_until):
    file = tmp_path / "foto.png"
    image(40, 40).save(str(file))
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(file))])
    opened = []
    window.open_document = opened.append
    dropped(window, view, data, QPoint(5, -40))
    assert len(opened) == 1


def test_files_are_read_light_and_upright(tmp_path):
    photo = tmp_path / "foto.jpg"
    image().save(str(photo), "JPEG")
    assert picture_input.from_file(photo) == photo.read_bytes(), "a good photo, as it is"
    big = tmp_path / "grande.jpg"
    image(5000, 1000).save(str(big), "JPEG")
    made = picture_input.from_file(big)
    assert made.startswith(b"\xff\xd8\xff")
    assert pymupdf.Pixmap(made).width == picture_input.LONGEST
    seen = QImage(30, 30, QImage.Format.Format_ARGB32)
    seen.fill(Qt.GlobalColor.transparent)
    assert pymupdf.Pixmap(picture_input.from_image(seen)).alpha, "see-through stays so"


def test_only_pictures_count_as_pictures(tmp_path):
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile("/a/foto.jpg"), QUrl.fromLocalFile("/a/doc.pdf")])
    assert not picture_input.has_pictures(data)
    assert not picture_input.has_pictures(None)
    assert picture_input.from_data(QMimeData()) == []
