"""«Dos páginas»: the pages two by two, like an open book."""


def _open(window, sample, wait_until):
    window.show_problem_dialogs = False
    assert window.open_document(sample("boe.pdf"))
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    assert view.page_count >= 5
    return view


def test_pages_go_side_by_side_with_the_cover_alone(window, sample, wait_until):
    view = _open(window, sample, wait_until)
    assert not view.two_pages
    window.toggle_two_pages()
    assert view.two_pages and view.cover_alone
    assert window.feature_actions["two_pages"].isChecked()
    assert window.zoom_control.pages_button.isChecked()
    # The cover alone; then 2 and 3 side by side, 4 and 5…
    assert view._tops[0] < view._tops[1] == view._tops[2] < view._tops[3] == view._tops[4]
    assert view._page_left(1) + view._widths[1] < view._page_left(2)
    # Without the cover, 1 and 2 go together.
    window.toggle_cover_alone()
    assert not view.cover_alone
    assert view._tops[0] == view._tops[1] < view._tops[2] == view._tops[3]
    window.toggle_two_pages()
    assert not view.two_pages
    assert view._tops[0] < view._tops[1] < view._tops[2]


def test_a_document_of_two_pages_is_seen_whole(window, tmp_path, wait_until):
    import pymupdf

    path = tmp_path / "dos.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.new_page()
        doc.save(path)
    assert window.open_document(path)
    view = window.pdf_view
    window.toggle_two_pages()
    assert view.two_pages and view.cover_alone
    assert view._tops[0] == view._tops[1]


def test_fitting_the_width_fits_both_pages(window, sample, wait_until):
    view = _open(window, sample, wait_until)
    view.fit_width()
    alone = view.zoom
    window.toggle_two_pages()
    view.fit_width()
    assert view.zoom < alone * 0.6
    width = view.viewport().width()
    row = view._page_left(2) + view._widths[2] - view._page_left(1)
    assert row <= view._to_pixels(width)


def test_the_page_under_the_pointer_is_the_one_on_its_side(window, sample, wait_until):
    view = _open(window, sample, wait_until)
    window.toggle_two_pages()
    middle = view._tops[1] + view._heights[1] // 2
    left = view._page_left(1) + view._widths[1] // 2
    right = view._page_left(2) + view._widths[2] // 2
    assert view._page_at(middle, left) == 1
    assert view._page_at(middle, right) == 2


def test_the_choice_is_kept_for_the_next_document(window, sample, wait_until):
    view = _open(window, sample, wait_until)
    window.toggle_two_pages()
    window.toggle_cover_alone()
    assert window.open_document(sample("formulario.pdf"))
    other = window.pdf_view
    assert other is not view
    assert other.two_pages and not other.cover_alone


def test_whole_page_view_turns_a_whole_page_each_time(window, sample, wait_until):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    view = _open(window, sample, wait_until)
    view.fit_page()
    QTest.keyClick(view, Qt.Key.Key_PageDown)
    assert view.current_page == 1
    QTest.keyClick(view, Qt.Key.Key_PageDown)
    assert view.current_page == 2
    QTest.keyClick(view, Qt.Key.Key_PageUp)
    assert view.current_page == 1
    window.toggle_two_pages()
    view.fit_page()
    QTest.keyClick(view, Qt.Key.Key_Home)
    QTest.keyClick(view, Qt.Key.Key_PageDown)  # the cover, then pages 2 and 3
    QTest.keyClick(view, Qt.Key.Key_PageDown)
    assert view.current_page in (3, 4)  # pages 4 and 5, counted from 0
