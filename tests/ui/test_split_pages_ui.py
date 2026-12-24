"""Tests for «Partir páginas dobles» (task H.8)."""

import pymupdf
import pytest

from app.ui.organize_dialogs import SplitPagesDialog


@pytest.fixture
def opened(window, tmp_path, wait_until):
    path = tmp_path / "libro.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=420, height=595).insert_text((60, 100), "Portada")
        for sheet in range(2):
            page = doc.new_page(width=840, height=595)
            page.insert_text((60, 100), f"Hoja {sheet * 2 + 1}")
            page.insert_text((500, 100), f"Hoja {sheet * 2 + 2}")
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    return view, path


def test_the_wide_sheets_are_split_and_the_cover_stays(window, opened, wait_until):
    view, path = opened
    dialog = SplitPagesDialog(window, [1, 2], 0)
    assert dialog.pages == [1, 2] and dialog.by_fold
    dialog.this_page.setChecked(True)
    assert dialog.pages == [0]
    window.split_pages_answer = ([1, 2], True)
    assert window.split_pages()
    wait_until(lambda: view.page_count == 5)
    assert [round(size.width) for size in view.page_sizes()] == [420] * 5
    assert "Deshacer" in window.statusBar().currentMessage()
    window.save_document()
    wait_until(lambda: not view.saving)
    with pymupdf.open(path) as doc:
        assert [page.get_text().strip() for page in doc] == [
            "Portada",
            *(f"Hoja {number}" for number in range(1, 5)),
        ]
    assert view.undo()
    wait_until(lambda: view.page_count == 3)
    assert [round(size.width) for size in view.page_sizes()] == [420, 840, 840]


def test_without_wide_sheets_only_this_page_is_offered(window):
    dialog = SplitPagesDialog(window, [], 0)
    assert not dialog.all_wide.isEnabled() and dialog.pages == [0]
