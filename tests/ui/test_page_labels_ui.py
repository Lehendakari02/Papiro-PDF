"""The book's own page numbers (i, ii, iii…) in the page box."""

import pymupdf


def labelled_book(path):
    doc = pymupdf.open()
    for number in range(12):
        doc.new_page().insert_text((72, 72), f"Hoja {number + 1}")
    doc.set_page_labels(
        [
            {"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
            {"startpage": 4, "prefix": "", "style": "D", "firstpagenum": 1},
        ]
    )
    doc.save(path)
    return path


def test_the_page_box_shows_and_takes_the_book_s_numbers(window, tmp_path, wait_until):
    window.show_problem_dialogs = False
    assert window.open_document(labelled_book(tmp_path / "libro.pdf"))
    box = window.page_box
    wait_until(lambda: box.edit.text() == "i")
    assert box.total.text() == "(1 de 12)"
    box.edit.setText("iii")
    box._go()
    wait_until(lambda: window.pdf_view.current_page == 2)
    box.edit.setText("5")  # the book's page 5 is the ninth sheet
    box._go()
    wait_until(lambda: window.pdf_view.current_page == 8)
    box.refresh()
    assert box.edit.text() == "5" and box.total.text() == "(9 de 12)"


def test_the_numbers_follow_the_pages_when_they_change(window, tmp_path, wait_until):
    window.show_problem_dialogs = False
    assert window.open_document(labelled_book(tmp_path / "libro.pdf"))
    view, box = window.pdf_view, window.page_box
    wait_until(lambda: box.edit.text() == "i")
    view.delete_pages([0])
    wait_until(lambda: view.page_label(0) == "ii")
    assert box.edit.text() == "ii" and box.total.text() == "(1 de 11)"
    view.undo()
    wait_until(lambda: view.page_label(0) == "i" and view.page_count == 12)
    # The page being read goes on being the same one: «ii», now the second.
    assert view.current_page == 1
    assert box.edit.text() == "ii" and box.total.text() == "(2 de 12)"


def test_dividing_says_that_the_author_s_limits_are_kept(window, tmp_path, wait_until):
    window.show_problem_dialogs = False
    path = tmp_path / "limitado.pdf"
    with pymupdf.open(labelled_book(tmp_path / "libro.pdf")) as doc:
        doc.save(
            path,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="jefa1",
            user_pw="",
            permissions=pymupdf.PDF_PERM_PRINT,
        )
    assert window.open_document(path)
    (tmp_path / "partes").mkdir()
    window.split_answer = ([[0, 1], [4, 5]], None, tmp_path / "partes")
    assert window.split_document()
    assert "restricciones" in window.statusBar().currentMessage()
    made = sorted((tmp_path / "partes").iterdir())
    for part, labels in zip(made, (["i", "ii"], ["1", "2"]), strict=True):
        with pymupdf.open(part) as doc:
            assert [page.get_label() for page in doc] == labels
            assert not doc.permissions & pymupdf.PDF_PERM_COPY
