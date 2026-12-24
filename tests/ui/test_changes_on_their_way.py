"""A change not answered yet by the helper is not lost by closing or saving."""

import shutil

import pymupdf
import pytest

from app.core.journal import DocumentJournal


@pytest.fixture
def opened(window, sample, tmp_path, wait_until):
    def open_one(name="boe.pdf"):
        window.show_problem_dialogs = False
        path = tmp_path / name
        shutil.copy(sample(name), path)
        assert window.open_document(path)
        wait_until(lambda: window.pdf_view.cached_pages())
        return path

    return open_one


def _notes(path) -> set[str]:
    with pymupdf.open(path) as doc:
        return {annot.info["content"] for page in doc for annot in page.annots() or ()}


@pytest.fixture
def no_wait(monkeypatch):
    """As if the helper were busy with a page that takes very long to draw."""
    from app.ui import pdf_view

    monkeypatch.setattr(pdf_view.PdfView.finish_writing, "__defaults__", (0.0,))


@pytest.mark.parametrize("busy", [False, True])
def test_closing_right_after_a_change_asks(window, opened, busy, request):
    opened()
    if busy:
        request.getfixturevalue("no_wait")
    asked = []
    window._ask_unsaved = lambda pages: (asked.append(len(pages)), "cancel")[1]
    window.pdf_view.put_note(0, 100, 100, "Recién puesta")
    assert window.pdf_view.unsaved
    window.close_document()
    assert asked == [1] and len(window.documents) == 1
    window.close_documents(list(window.documents))
    assert asked == [1, 1]


@pytest.mark.parametrize("busy", [False, True])
def test_saving_right_after_a_change_keeps_it(window, opened, wait_until, busy, request):
    path = opened()
    if busy:
        request.getfixturevalue("no_wait")
    window.pdf_view.put_note(0, 100, 100, "Recién puesta")
    assert window.save_document()
    wait_until(lambda: not window.pdf_view.saving)
    assert "Recién puesta" in _notes(path) and not window.pdf_view.unsaved


@pytest.mark.parametrize("busy", [False, True])
def test_a_change_made_during_a_saving_goes_in_before_closing(
    window, opened, wait_until, busy, request
):
    path = opened("largo.pdf")
    view = window.pdf_view
    view.put_note(0, 100, 100, "Primera")
    wait_until(lambda: view.modified)
    if busy:
        request.getfixturevalue("no_wait")
    window._start_saving(window.current_document, None, by_itself=True)
    view.put_note(0, 200, 200, "Segunda")
    window.unsaved_answer = "save"
    window.close_document()
    wait_until(lambda: not window.documents)
    assert {"Primera", "Segunda"} <= _notes(path)


def test_the_power_goes_between_the_file_and_the_journal(window, opened, wait_until, monkeypatch):
    path = opened("largo.pdf")
    view = window.pdf_view
    pages = view.page_count
    view.delete_pages([1])
    wait_until(lambda: view.modified)
    assert len(window.journal.pending()) == 1
    monkeypatch.setattr(DocumentJournal, "saved", lambda *_args: None)  # it never got there
    window.save_document()
    wait_until(lambda: not view.saving)
    with pymupdf.open(path) as doc:
        assert doc.page_count == pages - 1
    assert window.journal.pending() == [], "the page is not deleted a second time"
