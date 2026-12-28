"""Tests for the print window and for printing from the main window."""

import pymupdf
import pytest
from PySide6.QtGui import QPageSize
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo

from app.core.document import PageSize
from app.core.printing import BOOKLET, POSTER, PaperWay, PosterSize, Scaling, Subset
from app.ui.print_dialog import PRINT_SETTING, PrintChoices, PrintDialog
from app.ui.printer_papers import A4, PaperChoice, PrinterPaper, papers_of, put_paper

PRINTERS = ["Impresora del salón", "Microsoft Print to PDF"]


@pytest.fixture
def dialog(qt_app, settings):
    made = PrintDialog(PRINTERS, "Microsoft Print to PDF", 39, 6, settings)
    made.show()
    yield made
    made.close()
    made.deleteLater()


def file_printer(path) -> QPrinter:
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(path))
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    return printer


# ---- the print window ----


def test_it_starts_with_sensible_choices(dialog):
    assert dialog.printer_box.currentText() == "Microsoft Print to PDF"  # the Windows default
    assert dialog.all_button.isChecked()
    assert dialog.copies_box.value() == 1
    assert dialog.scaling_box.currentData() is Scaling.FIT
    assert not dialog.both_sides_box.isChecked() and not dialog.grey_box.isChecked()
    assert "39" in dialog.pages_note.text()
    assert dialog.print_button.isEnabled()


def test_the_page_being_read_can_be_printed_alone(dialog):
    assert "7" in dialog.current_button.text()
    dialog.current_button.setChecked(True)
    assert dialog.pages() == [6]
    assert "1 página" in dialog.pages_note.text()


def test_typing_pages_chooses_them_and_counts_them(dialog):
    dialog.pages_edit.setText("1-3, 10")
    dialog.pages_edit.textEdited.emit("1-3, 10")
    assert dialog.some_button.isChecked()
    assert dialog.pages() == [0, 1, 2, 9]
    assert "4 páginas" in dialog.pages_note.text()
    assert dialog.print_button.isEnabled()


@pytest.mark.parametrize(("typed", "said"), [("40", "se sale"), ("uno", "No entiendo")])
def test_pages_that_make_no_sense_are_explained_and_cannot_be_printed(dialog, typed, said):
    dialog.pages_edit.setText(typed)
    dialog.pages_edit.textEdited.emit(typed)
    assert said in dialog.pages_note.text()
    assert not dialog.print_button.isEnabled()
    dialog.accept()
    assert dialog.choices is None and dialog.isVisible()


def test_accepting_gives_the_choices(dialog):
    dialog.printer_box.setCurrentIndex(0)
    dialog.pages_edit.setText("2-4")
    dialog.pages_edit.textEdited.emit("2-4")
    dialog.copies_box.setValue(3)
    dialog.scaling_box.setCurrentIndex(dialog.scaling_box.findData(Scaling.ACTUAL))
    dialog.both_sides_box.setChecked(True)
    dialog.grey_box.setChecked(True)
    dialog.print_button.click()
    assert dialog.choices == PrintChoices(
        "Impresora del salón", [1, 2, 3], 3, Scaling.ACTUAL, both_sides=True, grey=True
    )


def test_the_printer_and_the_way_are_remembered_but_not_the_pages(qt_app, settings):
    first = PrintDialog(PRINTERS, PRINTERS[1], 39, 0, settings)
    first.printer_box.setCurrentIndex(0)
    first.scaling_box.setCurrentIndex(first.scaling_box.findData(Scaling.ACTUAL))
    first.grey_box.setChecked(True)
    first.copies_box.setValue(5)
    first.pages_edit.setText("3")
    first.some_button.setChecked(True)
    first.accept()
    assert settings.get(PRINT_SETTING)["impresora"] == "Impresora del salón"

    second = PrintDialog(PRINTERS, PRINTERS[1], 39, 0, settings)
    assert second.printer_box.currentText() == "Impresora del salón"
    assert second.scaling_box.currentData() is Scaling.ACTUAL
    assert second.grey_box.isChecked()
    assert second.copies_box.value() == 1
    assert second.all_button.isChecked()
    for made in (first, second):
        made.deleteLater()


def test_a_remembered_printer_that_is_gone_falls_back_to_the_default(qt_app, settings):
    settings.set(PRINT_SETTING, {"impresora": "La de la oficina"})
    made = PrintDialog(PRINTERS, PRINTERS[1], 5, 0, settings)
    assert made.printer_box.currentText() == PRINTERS[1]
    made.deleteLater()


def test_strange_stored_choices_are_ignored(qt_app, settings):
    settings.set(PRINT_SETTING, "roto")
    made = PrintDialog(PRINTERS, PRINTERS[0], 5, 0, settings)
    assert made.scaling_box.currentData() is Scaling.FIT
    made.deleteLater()


# ---- a poster ----

A2 = PageSize(1191, 1684)


@pytest.fixture
def big(qt_app, settings):
    sizes = [A2, PageSize(595, 842), PageSize(842, 595)]
    made = PrintDialog(PRINTERS, PRINTERS[0], 3, 0, settings, page_sizes=sizes)
    made.show()
    yield made
    made.close()
    made.deleteLater()


def choose_poster(dialog):
    dialog.per_sheet_box.setCurrentIndex(dialog.per_sheet_box.findData(POSTER))


def test_choosing_a_poster_shows_how_it_is_shared_out(big):
    assert not big.poster_box.isVisible()
    choose_poster(big)
    assert big.poster_box.isVisible()
    assert not big.scaling_box.isEnabled() and not big.both_sides_box.isEnabled()
    big.current_button.setChecked(True)
    assert "4 hojas" in big.pages_note.text()
    assert "2 de ancho y 2 de alto" in big.poster_box.note.text()
    big.poster_box.columns_box.setValue(3)
    big.poster_box.rows_box.setValue(3)
    assert "9 hojas" in big.pages_note.text()
    big.per_sheet_box.setCurrentIndex(0)
    assert not big.poster_box.isVisible() and big.both_sides_box.isEnabled()


def test_the_preview_goes_through_the_pages_asked_for(big):
    asked = []
    big.poster_box.picture_wanted.connect(asked.append)
    choose_poster(big)
    box = big.poster_box
    assert "página 1" in box.title.text() and not box.before_button.isEnabled()
    box.after_button.click()
    box.after_button.click()
    assert "página 3" in box.title.text() and not box.after_button.isEnabled()
    assert asked == [0, 1, 2]
    box.overlap_box.setValue(20)
    assert asked == [0, 1, 2], "changing the overlap does not draw the page again"
    big.subset_box.setCurrentIndex(big.subset_box.findData(Subset.EVEN))
    assert "página 2" in box.title.text() and not box.after_button.isVisible()


def test_a_poster_of_too_many_sheets_cannot_be_printed(big):
    choose_poster(big)
    big.poster_box.size_box.setCurrentIndex(big.poster_box.size_box.findData(PosterSize.PERCENT))
    big.poster_box.percent_box.setValue(2000)
    assert "demasiadas hojas" in big.pages_note.text()
    assert not big.print_button.isEnabled()
    big.poster_box.percent_box.setValue(100)
    assert big.print_button.isEnabled()


def test_the_poster_is_remembered_but_not_chosen_by_itself(qt_app, settings, big):
    big.both_sides_box.setChecked(True)
    choose_poster(big)
    big.poster_box.columns_box.setValue(4)
    big.poster_box.overlap_box.setValue(25)
    big.poster_box.marks_box.setChecked(False)
    big.accept()
    poster = big.choices.poster
    assert (poster.columns, poster.overlap_mm, poster.marks) == (4, 25, False)
    assert big.choices.per_sheet == POSTER and not big.choices.both_sides

    # A normal job in between does not forget it.
    for _time in range(2):
        again = PrintDialog(PRINTERS, PRINTERS[0], 1, 0, settings, page_sizes=[A2])
        assert again.per_sheet_box.currentData() == 1
        assert again.both_sides_box.isChecked()
        assert again.poster_box.columns_box.value() == 4
        assert again.poster_box.overlap_box.value() == 25
        assert not again.poster_box.marks_box.isChecked()
        again.accept()
        assert again.choices.poster is None
        again.deleteLater()


def test_strange_stored_posters_are_ignored(qt_app, settings):
    settings.set(PRINT_SETTING, {"poster": {"ancho_hojas": "dos", "solape": 9999, "tamano": 3}})
    made = PrintDialog(PRINTERS, PRINTERS[0], 1, 0, settings, page_sizes=[A2], poster=True)
    assert made.per_sheet_box.currentData() == POSTER and made.current_button.isChecked()
    assert made.poster_box.columns_box.value() == 2 and made.poster_box.overlap_box.value() == 10
    made.deleteLater()


# ---- printing from the main window ----


@pytest.fixture
def quiet(window):
    window.show_problem_dialogs = False
    return window


def test_print_is_a_working_function_with_its_shortcut(quiet):
    assert "print" in quiet.feature_handlers
    assert "todavía no" not in quiet.feature_actions["print"].toolTip()
    assert quiet.print_action.shortcut().toString() == "Ctrl+P"


def test_without_a_document_there_is_nothing_to_print(quiet):
    quiet.print_document()
    assert "Abre primero" in quiet.statusBar().currentMessage()


def test_without_printers_it_says_so(quiet, sample, monkeypatch):
    quiet.open_document(sample("boe.pdf"))
    monkeypatch.setattr(QPrinterInfo, "availablePrinterNames", staticmethod(lambda: []))
    quiet.print_document()
    assert "impresora" in quiet.statusBar().currentMessage()


def test_printing_some_pages_of_the_open_document(quiet, sample, tmp_path, wait_until):
    quiet.open_document(sample("boe.pdf"))
    out = tmp_path / "impreso.pdf"
    choices = PrintChoices("", [0, 2, 4], grey=True)
    assert quiet.start_printing(file_printer(out), choices)
    wait_until(lambda: quiet._print_run is None)
    assert "3 páginas enviadas" in quiet.statusBar().currentMessage()
    with pymupdf.open(out) as printed:
        assert printed.page_count == 3


def test_a_second_job_waits_for_the_first(quiet, sample, tmp_path, wait_until):
    quiet.open_document(sample("largo.pdf"))
    assert quiet.start_printing(file_printer(tmp_path / "a.pdf"), PrintChoices("", list(range(30))))
    quiet.print_document()
    assert "Espera" in quiet.statusBar().currentMessage()
    wait_until(lambda: quiet._print_run is None)


def test_the_dialog_answer_is_what_gets_printed(quiet, sample, tmp_path, wait_until, monkeypatch):
    quiet.open_document(sample("boe.pdf"))
    out = tmp_path / "impreso.pdf"
    monkeypatch.setattr(QPrinterInfo, "availablePrinterNames", staticmethod(lambda: PRINTERS))
    monkeypatch.setattr(QPrinterInfo, "defaultPrinterName", staticmethod(lambda: PRINTERS[0]))

    def choose(dialog):
        dialog.pages_edit.setText("38-39")
        dialog.pages_edit.textEdited.emit("38-39")
        dialog.print_button.click()
        return dialog.result()

    monkeypatch.setattr(PrintDialog, "exec", choose)
    started = []

    def start(printer, choices):
        started.append(choices)
        return type(quiet).start_printing(quiet, file_printer(out), choices)

    monkeypatch.setattr(quiet, "start_printing", start)
    quiet.print_document()
    wait_until(lambda: started and quiet._print_run is None)
    assert started[0].printer == PRINTERS[0]
    assert started[0].pages == [37, 38]
    with pymupdf.open(out) as printed:
        assert printed.page_count == 2


def test_cancelling_the_dialog_prints_nothing(quiet, sample, monkeypatch):
    quiet.open_document(sample("boe.pdf"))
    monkeypatch.setattr(QPrinterInfo, "availablePrinterNames", staticmethod(lambda: PRINTERS))
    monkeypatch.setattr(PrintDialog, "exec", lambda dialog: PrintDialog.DialogCode.Rejected)
    quiet.print_document()
    assert quiet._print_run is None


def test_damaged_pages_are_named_when_the_job_ends(quiet, sample, tmp_path, wait_until):
    quiet.open_document(sample("boe.pdf"))
    assert quiet.start_printing(file_printer(tmp_path / "a.pdf"), PrintChoices("", [0, 1]))
    run = quiet._print_run
    wait_until(lambda: quiet._print_run is None)
    # The same ending, with two pages that could not be drawn.
    from PySide6.QtWidgets import QProgressDialog

    progress = QProgressDialog(quiet)
    progress.canceled.connect(run.cancel)
    quiet._printing_finished(run, progress, [4, 8], False)
    message = quiet.statusBar().currentMessage()
    assert "5, 9" in message and "no se han impreso" in message


def test_closing_the_program_while_printing_cancels_cleanly(quiet, sample, tmp_path):
    quiet.open_document(sample("largo.pdf"))
    assert quiet.start_printing(
        file_printer(tmp_path / "a.pdf"), PrintChoices("", list(range(200)))
    )
    quiet.close()
    assert quiet._print_run is None


def test_odd_even_reversed_and_several_a_side(dialog):
    from app.core.printing import BOOKLET, Subset

    dialog.pages_edit.setText("1-6")
    dialog.some_button.setChecked(True)
    dialog.subset_box.setCurrentIndex(dialog.subset_box.findData(Subset.EVEN))
    dialog.reverse_box.setChecked(True)
    assert dialog.pages() == [5, 3, 1]
    dialog.subset_box.setCurrentIndex(dialog.subset_box.findData(Subset.ALL))
    dialog.reverse_box.setChecked(False)
    dialog.per_sheet_box.setCurrentIndex(dialog.per_sheet_box.findData(4))
    assert "2 hojas" in dialog.pages_note.text()
    dialog.per_sheet_box.setCurrentIndex(dialog.per_sheet_box.findData(BOOKLET))
    assert dialog.both_sides_box.isChecked(), "a booklet is printed on both sides"
    assert "2 hojas" in dialog.pages_note.text()  # 6 pages → 8 → 2 sheets of paper
    dialog.accept()
    assert dialog.choices.per_sheet == BOOKLET
    assert dialog.choices.pages == [0, 1, 2, 3, 4, 5]


def test_a_choice_that_leaves_no_page_cannot_be_printed(dialog):
    from app.core.printing import Subset

    dialog.current_button.setChecked(True)  # page 7, odd
    dialog.subset_box.setCurrentIndex(dialog.subset_box.findData(Subset.EVEN))
    assert not dialog.print_button.isEnabled()


def test_a_booklet_picks_fronts_or_backs_not_pages(dialog):
    from app.core.printing import BOOKLET, Subset

    dialog.per_sheet_box.setCurrentIndex(dialog.per_sheet_box.findData(BOOKLET))
    dialog.subset_box.setCurrentIndex(dialog.subset_box.findData(Subset.ODD))
    assert "delante" in dialog.subset_box.currentText()
    dialog.accept()
    assert dialog.choices.pages == list(range(39))
    assert dialog.choices.sides is Subset.ODD


def test_a_poster_from_the_menu_shows_its_preview_and_is_printed(
    quiet, sample, tmp_path, wait_until, monkeypatch
):
    quiet.open_document(sample("boe.pdf"))
    wait_until(lambda: quiet.pdf_view.cached_pages())
    out = tmp_path / "poster.pdf"
    seen = []

    def choose(dialog):
        dialog.show()
        assert dialog.per_sheet_box.currentData() == POSTER
        wait_until(lambda: 0 in dialog.poster_box._pictures)
        dialog.annotations_box.setChecked(False)
        assert 0 not in dialog.poster_box._pictures, "drawn again, clean"
        wait_until(lambda: 0 in dialog.poster_box._pictures)
        seen.append(dialog.poster_box.note.text())
        dialog.accept()
        return PrintDialog.DialogCode.Accepted

    monkeypatch.setattr(QPrinterInfo, "availablePrinterNames", lambda: PRINTERS)
    monkeypatch.setattr(PrintDialog, "exec", choose)
    start = quiet.start_printing
    monkeypatch.setattr(
        quiet, "start_printing", lambda _printer, choices: start(file_printer(out), choices)
    )
    quiet.feature_actions["print_poster"].trigger()
    assert seen and "4 hojas" in seen[0]
    wait_until(lambda: quiet._print_run is None)
    assert "4 hojas" in quiet.statusBar().currentMessage()
    with pymupdf.open(out) as printed:
        assert printed.page_count == 4


# ---- the paper and the preview (audit V.18) ----

A3 = PrinterPaper("A3", (814.0, 1163.0), (1163.0, 814.0), (842.0, 1191.0))
PAPERS = {
    PRINTERS[0]: [PaperChoice("A4|A4", "A4 (210 × 297 mm)"), PaperChoice("A3|A3", "A3", True)],
    PRINTERS[1]: [PaperChoice("A4|A4", "A4 (210 × 297 mm)", True), PaperChoice("A3|A3", "A3")],
}


@pytest.fixture
def seen(qt_app, settings):
    made = PrintDialog(
        PRINTERS,
        PRINTERS[1],
        5,
        0,
        settings,
        page_sizes=[PageSize(595, 842)] * 4 + [PageSize(842, 595)],
        paper_of=lambda _printer, key: A3 if key == "A3|A3" else A4,
        papers_of=PAPERS.__getitem__,
    )
    made.show()
    yield made
    made.close()
    made.deleteLater()


def test_the_paper_can_be_chosen(seen):
    """Until now it was always the one the printer had."""
    assert seen.paper_box.currentText().startswith("A4"), "the usual one of the printer"
    assert "Papel A4" in seen.sheet_box.note.text()
    seen.printer_box.setCurrentIndex(0)
    assert seen.paper_box.currentData() == "A3|A3", "that one uses A3"
    seen.paper_box.setCurrentIndex(0)
    seen.printer_box.setCurrentIndex(1)
    seen.printer_box.setCurrentIndex(0)
    assert seen.paper_box.currentData() == "A4|A4", "the one picked by hand stays"
    seen.paper_box.setCurrentIndex(1)
    assert "141 %" in seen.sheet_box.note.text() or "137 %" in seen.sheet_box.note.text()
    seen.accept()
    assert seen.choices.paper == "A3|A3"


def test_the_preview_goes_with_what_is_chosen(seen):
    box = seen.sheet_box
    asked = []
    seen.pictures_wanted.connect(asked.append)
    assert box.title.text() == "Hoja 1 de 5"
    box.after_button.click()
    assert asked == [[1]] and [page for page, _box in box.picture.boxes] == [1]
    for _step in range(3):
        box.after_button.click()
    assert box.picture.paper.width() > box.picture.paper.height(), "the last one is sideways"
    assert not box.after_button.isEnabled()
    seen.per_sheet_box.setCurrentIndex(seen.per_sheet_box.findData(4))
    assert box.title.text() == "Hoja 2 de 2"
    assert not seen.frame_box.isHidden() and not seen.scaling_box.isEnabled()
    seen.both_sides_box.setChecked(True)
    assert box.title.text() == "Hoja 1 de 1, por detrás"
    assert "En 1 hoja" in seen.pages_note.text()
    seen.per_sheet_box.setCurrentIndex(seen.per_sheet_box.findData(BOOKLET))
    assert box.picture.fold and not seen.way_box.isEnabled()
    seen.pages_edit.setText("9")
    seen.pages_edit.textEdited.emit("9")
    assert box.picture.boxes == [] and box.title.text() == ""


def test_a_page_that_does_not_fit_is_told(seen):
    seen.scaling_box.setCurrentIndex(seen.scaling_box.findData(Scaling.PERCENT))
    seen.percent_box.setValue(90)
    assert "se cortan" not in seen.sheet_box.note.text()
    seen.percent_box.setValue(150)
    assert "150 %" in seen.sheet_box.note.text() and "se cortan" in seen.sheet_box.note.text()
    seen.way_box.setCurrentIndex(seen.way_box.findData(PaperWay.SIDEWAYS))
    assert seen.sheet_box.picture.paper.width() > seen.sheet_box.picture.paper.height()
    seen.accept()
    assert (seen.choices.percent, seen.choices.way) == (150, PaperWay.SIDEWAYS)


def test_the_window_fits_in_a_laptop(seen):
    seen.per_sheet_box.setCurrentIndex(seen.per_sheet_box.findData(4))
    assert seen.sizeHint().height() <= 720


def test_a_printer_that_says_nothing_uses_the_paper_it_has(qt_app):
    assert papers_of("No existe") == []
    printer = QPrinter()
    assert put_paper(printer, None)
    assert not put_paper(printer, "Raro|Raro")


def test_the_window_grows_for_the_poster(big):
    """Its half squeezed the other one: the names of the boxes were not seen."""
    dialog, _asked = big if isinstance(big, tuple) else (big, None)
    dialog.show()
    choose_poster(dialog)
    room = dialog.screen().availableGeometry().width()
    assert dialog.width() >= min(room, dialog.sizeHint().width())
    dialog.hide()
