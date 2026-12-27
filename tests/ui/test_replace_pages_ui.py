"""«Sustituir páginas» from the window (task E1), and «Editar imágenes»."""

import pymupdf

from app.core import page_images


def _open(window, sample, wait_until):
    window.show_problem_dialogs = False
    assert window.open_document(sample("boe.pdf"))
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    return view


def test_pages_are_replaced_with_those_of_another_pdf(window, sample, wait_until, tmp_path):
    import pymupdf

    view = _open(window, sample, wait_until)
    count = view.page_count
    other = tmp_path / "firmada.pdf"
    with pymupdf.open() as doc:
        for _ in range(3):
            doc.new_page(width=612, height=792)
        doc.save(other)
    window.replace_answer = (other, 1, 1, [0, 1])
    assert window.replace_pages()
    wait_until(lambda: view.page_count == count + 1)
    assert view._sizes[1].width == 612 and view._sizes[2].width == 612
    view.undo()
    wait_until(lambda: view.page_count == count)
    assert view._sizes[1].width != 612


def test_fronts_and_backs_are_interleaved_and_undone(window, sample, wait_until):
    view = _open(window, sample, wait_until)
    window.reorder_answer = ("invertir", True)
    assert window.interleave_pages()
    wait_until(lambda: view.modified and not view._changing)
    assert view.can_undo
    view.undo()
    wait_until(lambda: not view.modified)


def test_blank_pages_are_found_and_taken_away(window, wait_until, tmp_path):
    import pymupdf

    path = tmp_path / "escaneo.pdf"
    with pymupdf.open() as doc:
        for number in range(4):
            page = doc.new_page()
            if number != 2:
                page.insert_text((72, 72), f"Hoja {number + 1}")
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    window.blank_answer = True
    assert window.remove_blank_pages()
    wait_until(lambda: view.page_count == 3)
    view.undo()
    wait_until(lambda: view.page_count == 4)


def test_pages_become_a4_and_back(window, wait_until, tmp_path):
    import pymupdf

    path = tmp_path / "mezcla.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=842, height=1191).insert_text((72, 72), "A3")
        doc.new_page(width=595, height=842).insert_text((72, 72), "A4")
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    window.resize_answer = ((595.0, 842.0), [0, 1])
    assert window.resize_pages()
    wait_until(lambda: abs(view._sizes[0].width - 595) < 1)
    assert abs(view._sizes[1].width - 595) < 1
    view.undo()
    wait_until(lambda: abs(view._sizes[0].width - 842) < 1)
    window.resize_answer = ((595.0, 842.0), [1])
    assert not window.resize_pages(), "already that size"


def test_pages_are_duplicated_and_the_copy_taken_away(window, wait_until, tmp_path):
    import pymupdf

    path = tmp_path / "dos.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=595, height=842)
        doc.new_page(width=842, height=595)
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    assert window.duplicate_pages([1])
    wait_until(lambda: view.page_count == 3)
    assert view._sizes[2].width == 842
    view.undo()
    wait_until(lambda: view.page_count == 2)


def test_pages_copied_in_one_tab_are_pasted_in_another(window, wait_until, tmp_path):
    import pymupdf

    first, second = tmp_path / "uno.pdf", tmp_path / "otro.pdf"
    with pymupdf.open() as doc:
        for number in range(3):
            doc.new_page(width=400 + number * 10, height=600).insert_text((50, 50), "x")
        doc.save(first)
    with pymupdf.open() as doc:
        doc.new_page(width=595, height=842)
        doc.save(second)
    window.show_problem_dialogs = False
    assert window.open_document(first)
    assert window.paste_pages() is False  # nothing copied yet
    assert window.copy_pages([1, 2])
    wait_until(lambda: window.copied_pages is not None)
    assert window.copied_pages[2] == 2
    assert window.open_document(second)
    view = window.pdf_view
    wait_until(lambda: view.page_count == 1)
    assert window.paste_pages(at=1)
    wait_until(lambda: view.page_count == 3)
    assert [round(size.width) for size in view._sizes] == [595, 410, 420]
    view.undo()
    wait_until(lambda: view.page_count == 1)


def _picture_pdf(path):
    import pymupdf

    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 20), False)
    pixmap.set_rect(pixmap.irect, (200, 0, 0))
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=600)
        page.insert_text((50, 40), "Texto")
        page.insert_image(pymupdf.Rect(50, 60, 150, 110), stream=pixmap.tobytes("png"))
        doc.save(path)


def test_a_picture_of_the_document_is_dragged_and_taken_away(window, wait_until, tmp_path):
    from PySide6.QtCore import QPoint

    from app.ui.pdf_view import IMAGE_TOOL

    path = tmp_path / "logo.pdf"
    _picture_pdf(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    assert window.take_image_tool()
    assert view.markup_tool == IMAGE_TOOL
    wait_until(lambda: view.image_tool.of(0))
    zoom = view._render_zoom() / view._scale()
    left = view._page_left(0) / view._scale()
    top = (view._tops[0] - view._scroll_y()) / view._scale()

    def at(x, y):
        return QPoint(round(left + x * zoom), round(top + y * zoom))

    view.image_tool.press(at(100, 85))
    assert view.image_tool.picked() is not None
    view.image_tool.move(at(130, 125))
    view.image_tool.release()
    wait_until(lambda: view.modified and not view._changing)
    wait_until(lambda: view.image_tool.of(0))
    x0, y0, _x1, _y1 = view.image_tool.of(0)[0].box
    assert abs(x0 - 80) < 2 and abs(y0 - 100) < 2
    view.image_tool.pick((0, view.image_tool.of(0)[0]))
    assert view.image_tool.remove()
    wait_until(lambda: view.image_tool.of(0) == [])
    view.undo()
    wait_until(lambda: view.image_tool.of(0))
    assert window.take_image_tool() is False  # the button again leaves it
    assert view.markup_tool == ""


def test_a_picture_of_the_document_does_not_leave_the_page(window, wait_until, tmp_path):
    """R.6: a logo could be made bigger than the page, or dragged off it."""
    from PySide6.QtCore import QPoint

    path = tmp_path / "logo.pdf"
    _picture_pdf(path)  # a 100 x 50 picture at (50, 60) on a 400 x 600 page
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    assert window.take_image_tool()
    wait_until(lambda: view.image_tool.of(0))
    zoom = view._render_zoom() / view._scale()
    left = view._page_left(0) / view._scale()
    top = (view._tops[0] - view._scroll_y()) / view._scale()

    def at(x, y):
        return QPoint(round(left + x * zoom), round(top + y * zoom))

    view.image_tool.press(at(100, 85))
    view.image_tool.move(at(-300, -300))  # far off the top left
    assert view.image_tool.grab["box"] == (0, 0, 100, 50)
    view.image_tool.cancel_drag()
    view.image_tool.pick((0, view.image_tool.of(0)[0]))
    corner = view.image_tool.of(0)[0].box[2:]  # the bottom right one
    view.image_tool.press(at(*corner))
    assert view.image_tool.grab["sides"] == (1, 1)
    view.image_tool.move(at(2000, 2000))  # far past the bottom right
    x0, y0, x1, y1 = view.image_tool.grab["box"]
    assert (x0, y0) == (50, 60)
    assert abs(x1 - 400) < 0.01, "it stops at the right edge"
    assert abs((x1 - x0) / (y1 - y0) - 2) < 0.01, "without being deformed"
    view.image_tool.cancel_drag()


def test_a_picture_is_swapped_for_a_file(window, wait_until, tmp_path):
    from PySide6.QtGui import QColor, QImage

    path = tmp_path / "logo.pdf"
    _picture_pdf(path)
    picture = tmp_path / "nuevo.png"
    image = QImage(10, 30, QImage.Format.Format_RGB888)
    image.fill(QColor(0, 0, 200))
    image.save(str(picture))
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    assert window.take_image_tool()
    wait_until(lambda: view.image_tool.of(0))
    view.image_tool.pick((0, view.image_tool.of(0)[0]))
    window.swap_image_answer = picture
    assert window.swap_picked_image()
    wait_until(lambda: view.modified and not view._changing)
    wait_until(lambda: view.image_tool.of(0))
    assert view.image_tool.of(0)[0].pixels == (10, 30)


def _picked_picture(window, tmp_path, wait_until):
    """The picture of ``_picture_pdf``, picked with «Editar imágenes»."""
    from PySide6.QtCore import QPoint

    path = tmp_path / "logo.pdf"
    _picture_pdf(path)  # a 100 x 50 picture at (50, 60) on a 400 x 600 page
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view, tool = window.pdf_view, window.pdf_view.image_tool
    wait_until(lambda: 0 in view.cached_pages())
    assert window.take_image_tool()
    wait_until(lambda: tool.of(0))

    def at(x, y):
        zoom = view._render_zoom() / view._scale()
        left = view._page_left(0) / view._scale()
        top = (view._tops[0] - view._scroll_y()) / view._scale()
        return QPoint(round(left + x * zoom), round(top + y * zoom))

    tool.press(at(100, 85))
    tool.release()
    assert tool.picked() is not None
    return view, tool, at


def _near(box, other, slack=1.5):
    return all(abs(a - b) <= slack for a, b in zip(box, other, strict=True))


def test_the_bar_turns_a_picture_and_it_stays_picked(window, wait_until, tmp_path):
    view, tool, _at = _picked_picture(window, tmp_path, wait_until)
    assert not tool.bar.isHidden()
    tool.bar.turns["right"].click()
    wait_until(lambda: view.modified and not view._changing and tool.picked())
    x0, y0, x1, y1 = tool.picked()[1].box
    assert abs((x1 - x0) - 50) < 1 and abs((y1 - y0) - 100) < 1, "it is now upright"
    assert abs((x0 + x1) / 2 - 100) < 1, "round its middle"
    view.undo()
    wait_until(lambda: not view._changing and tool.picked())
    assert _near(tool.picked()[1].box, (50, 60, 150, 110)), "and picked after undoing"


def test_a_picture_is_cropped_with_its_frame(window, wait_until, tmp_path):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    view, tool, at = _picked_picture(window, tmp_path, wait_until)

    def press(key):
        event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
        view.keyPressEvent(event)

    tool.bar.crop_button.click()
    tool.press(at(50, 85))  # the middle of the left side
    assert tool.grab["sides"] == (-1, 0)
    tool.move(at(90, 85))
    view.viewport().grab()  # it is painted while it is dragged
    tool.release()
    assert _near(tool.crop, (90, 60, 150, 110))
    press(Qt.Key.Key_Escape)
    assert tool.crop is None and not view.modified, "Esc leaves it as it was"
    assert tool.picked() is not None and view.markup_tool

    tool.bar.crop_button.click()
    tool.press(at(50, 85))
    tool.move(at(90, 85))
    tool.release()
    press(Qt.Key.Key_Return)
    wait_until(lambda: view.modified and not view._changing and tool.picked())
    image = tool.picked()[1]
    assert _near(image.box, (90, 60, 150, 110)) and _near(image.whole, (50, 60, 150, 110))
    # Again: the whole picture can be brought back; a click outside does it.
    tool.bar.crop_button.click()
    tool.press(at(90, 85))
    tool.move(at(0, 85))
    tool.release()
    assert _near(tool.crop, (50, 60, 150, 110)), "never more than the picture"
    tool.press(at(300, 400))
    wait_until(lambda: not view._changing and tool.picked())
    assert _near(tool.picked()[1].box, (50, 60, 150, 110))


def test_the_part_chosen_is_not_lost_when_saving(window, wait_until, tmp_path):
    view, tool, at = _picked_picture(window, tmp_path, wait_until)
    tool.bar.crop_button.click()
    tool.press(at(50, 85))
    tool.move(at(90, 85))
    tool.release()
    assert window.save_document()
    wait_until(lambda: not view.modified)
    with pymupdf.open(tmp_path / "logo.pdf") as doc:
        assert _near(page_images.page_images(doc, 0)[0].box, (90, 60, 150, 110))


def test_the_right_button_offers_what_the_bar_does(window, wait_until, tmp_path):
    _view, tool, at = _picked_picture(window, tmp_path, wait_until)
    names = [action.text() for action in tool.view.context_menu(at(100, 85)).actions()]
    for name in ("Sustituir la imagen…", "Girar a la derecha", "Recortar la imagen"):
        assert name in names
    assert "Traer delante de todo" in names and "Quitar la imagen" in names
    assert "Copiar la imagen" in names and "Guardar la imagen…" in names
