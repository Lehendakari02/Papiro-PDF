"""Tests for sending pages to a printer (here, a printer that writes a PDF file)."""

import pymupdf
import pytest
from PySide6.QtGui import QPageSize
from PySide6.QtPrintSupport import QPrinter

from app.core import render_service
from app.core.document import PdfDocument
from app.core.printing import Layout, PaperWay, Poster, Scaling, plan_poster
from app.ui.pdf_view import PdfView
from app.ui.print_run import PrintRun
from app.ui.printer_papers import paper_in
from app.ui.sheet_preview import SheetPreview


@pytest.fixture
def view(qt_app):
    made = PdfView()
    made.resize(800, 600)
    made.show()
    yield made
    made.service.shutdown()
    made.close()
    made.deleteLater()


def file_printer(path) -> QPrinter:
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(path))
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    return printer


def run_to_the_end(run, wait_until):
    ended = []
    steps = []
    run.finished.connect(lambda failed, cancelled: ended.append((failed, cancelled)))
    run.progress.connect(lambda done, total: steps.append((done, total)))
    assert run.start()
    wait_until(lambda: ended)
    return ended[0], steps


def ink(page) -> float:
    """Share of the sheet that is not white."""
    pixmap = page.get_pixmap(dpi=20, colorspace=pymupdf.csGRAY)
    dark = sum(1 for value in pixmap.samples if value < 200)
    return dark / len(pixmap.samples)


def test_the_chosen_pages_come_out_in_order(view, sample, tmp_path, wait_until):
    view.set_document(PdfDocument(sample("boe.pdf")))
    out = tmp_path / "impreso.pdf"
    run = PrintRun(view, file_printer(out), [4, 0, 1, 2, 9])
    (failed, cancelled), steps = run_to_the_end(run, wait_until)
    assert (failed, cancelled) == ([], False)
    assert steps[0] == (0, 5) and steps[-1] == (5, 5)
    with pymupdf.open(out) as printed:
        assert printed.page_count == 5
        assert all(ink(page) > 0.005 for page in printed), "no sheet may come out blank"
        # A4 sheets, upright.
        assert round(printed[0].rect.width) == 595 and round(printed[0].rect.height) == 842


def test_what_is_printed_is_the_page_itself(view, tmp_path, wait_until):
    """Each sheet carries the picture of its own page, not of another one."""
    source = tmp_path / "bloques.pdf"
    with pymupdf.open() as doc:
        for number in range(4):  # page N has a black block in the Nth quarter, top to bottom
            page = doc.new_page(width=595, height=842)
            top = 60 + number * 190
            page.draw_rect(pymupdf.Rect(100, top, 495, top + 120), fill=(0, 0, 0))
        doc.save(source)
    view.set_document(PdfDocument(source))
    out = tmp_path / "impreso.pdf"
    run_to_the_end(PrintRun(view, file_printer(out), [2, 0, 3]), wait_until)

    def darkest_quarter(page) -> int:
        pixmap = page.get_pixmap(dpi=20, colorspace=pymupdf.csGRAY)
        rows = pixmap.height // 4
        dark = []
        for quarter in range(4):
            chunk = pixmap.samples[
                quarter * rows * pixmap.stride : (quarter + 1) * rows * pixmap.stride
            ]
            dark.append(sum(1 for value in chunk if value < 100))
        return dark.index(max(dark))

    with pymupdf.open(out) as printed:
        assert [darkest_quarter(page) for page in printed] == [2, 0, 3]


def test_a_landscape_page_gets_a_landscape_sheet(view, tmp_path, wait_until):
    source = tmp_path / "mixto.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=595, height=842).insert_text((72, 100), "De pie", fontsize=40)
        doc.new_page(width=842, height=595).insert_text((72, 100), "Tumbada", fontsize=40)
        doc.new_page(width=595, height=842).insert_text((72, 100), "De pie", fontsize=40)
        doc.save(source)
    view.set_document(PdfDocument(source))
    out = tmp_path / "impreso.pdf"
    run_to_the_end(PrintRun(view, file_printer(out), [0, 1, 2]), wait_until)
    with pymupdf.open(out) as printed:
        shapes = [page.rect.width > page.rect.height for page in printed]
    assert shapes == [False, True, False]


def test_real_size_and_fit_place_a_small_page_differently(view, tmp_path, wait_until):
    source = tmp_path / "pequeno.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=200, height=300)
        page.draw_rect(page.rect, color=(0, 0, 0), fill=(0, 0, 0))
        doc.save(source)
    view.set_document(PdfDocument(source))
    shares = {}
    for scaling in (Scaling.FIT, Scaling.ACTUAL):
        out = tmp_path / f"{scaling.value}.pdf"
        run_to_the_end(PrintRun(view, file_printer(out), [0], scaling), wait_until)
        with pymupdf.open(out) as printed:
            shares[scaling] = ink(printed[0])
    assert shares[Scaling.FIT] > 0.6  # grows to fill the sheet
    assert 0.05 < shares[Scaling.ACTUAL] < 0.2  # 200x300 points on an A4 sheet: about 12 %


def test_a_damaged_page_is_left_out_and_reported(view, sample, tmp_path, wait_until, monkeypatch):
    monkeypatch.setenv(render_service.TEST_CRASH_PAGES, "2")
    view.set_document(PdfDocument(sample("boe.pdf")))
    out = tmp_path / "impreso.pdf"
    run = PrintRun(view, file_printer(out), [0, 1, 2, 3, 4, 5, 6])
    (failed, cancelled), _steps = run_to_the_end(run, wait_until)
    assert (failed, cancelled) == ([2], False)
    with pymupdf.open(out) as printed:
        assert printed.page_count == 6


def test_cancelling_stops_the_job(view, sample, tmp_path, wait_until):
    view.set_document(PdfDocument(sample("largo.pdf")))
    run = PrintRun(view, file_printer(tmp_path / "impreso.pdf"), list(range(300)))
    ended = []
    run.finished.connect(lambda failed, cancelled: ended.append(cancelled))
    run.progress.connect(lambda done, total: run.cancel() if done == 2 else None)
    assert run.start()
    wait_until(lambda: ended)
    assert ended == [True]
    assert not run.running


def test_nothing_to_print_does_not_start(view, sample, tmp_path):
    view.set_document(PdfDocument(sample("boe.pdf")))
    assert not PrintRun(view, file_printer(tmp_path / "impreso.pdf"), []).start()


def test_reading_goes_on_while_printing(view, sample, tmp_path, wait_until):
    view.set_document(PdfDocument(sample("largo.pdf")))
    run = PrintRun(view, file_printer(tmp_path / "impreso.pdf"), list(range(40)))
    ended = []
    run.finished.connect(lambda failed, cancelled: ended.append(cancelled))
    assert run.start()
    view.scroll_to_page(200)
    wait_until(lambda: 200 in view.cached_pages())
    assert not ended, "the page on screen is drawn before the printing ends"
    wait_until(lambda: ended)


def test_four_pages_go_on_one_side_of_paper(view, sample, tmp_path, wait_until):
    view.set_document(PdfDocument(sample("boe.pdf")))
    out = tmp_path / "impreso.pdf"
    run = PrintRun(view, file_printer(out), list(range(9)), per_sheet=4)
    (failed, cancelled), steps = run_to_the_end(run, wait_until)
    assert (failed, cancelled) == ([], False)
    assert steps[-1] == (9, 9)
    with pymupdf.open(out) as printed:
        assert printed.page_count == 3
        assert all(ink(page) > 0.005 for page in printed)
        assert printed[0].rect.height > printed[0].rect.width  # 4 upright: paper upright


def test_a_booklet_puts_the_last_page_beside_the_first(view, tmp_path, wait_until):
    source = tmp_path / "bloques.pdf"
    with pymupdf.open() as doc:
        for number in range(4):  # page N has a black block in the Nth quarter, top to bottom
            page = doc.new_page(width=595, height=842)
            top = 60 + number * 190
            page.draw_rect(pymupdf.Rect(100, top, 495, top + 120), fill=(0, 0, 0))
        doc.save(source)
    view.set_document(PdfDocument(source))
    out = tmp_path / "impreso.pdf"
    from app.core.printing import BOOKLET

    run_to_the_end(PrintRun(view, file_printer(out), [0, 1, 2, 3], per_sheet=BOOKLET), wait_until)

    def darkest_quarter(page, half) -> int:
        width = page.rect.width / 2
        clip = pymupdf.Rect(half * width, 0, (half + 1) * width, page.rect.height)
        pixmap = page.get_pixmap(dpi=20, colorspace=pymupdf.csGRAY, clip=clip)
        rows = pixmap.height // 4
        darkness = []
        for quarter in range(4):
            band = pixmap.samples[
                quarter * rows * pixmap.width : (quarter + 1) * rows * pixmap.width
            ]
            darkness.append(sum(1 for value in band if value < 128))
        return darkness.index(max(darkness))

    with pymupdf.open(out) as printed:
        assert printed.page_count == 2
        assert printed[0].rect.width > printed[0].rect.height  # paper sideways
        # Side one: page 4 on the left, page 1 on the right; side two: 2 and 3.
        assert [darkest_quarter(printed[0], 0), darkest_quarter(printed[0], 1)] == [3, 0]
        assert [darkest_quarter(printed[1], 0), darkest_quarter(printed[1], 1)] == [1, 2]


# ---- a poster ----


def test_a_poster_put_together_is_the_page_again(view, tmp_path, wait_until):
    """The sheets, cut and laid one over another, give the page as it was."""
    source = tmp_path / "plano.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=1191, height=1684)  # an A2
        page.draw_circle((595, 842), 500, color=(0, 0, 0), width=20)
        page.draw_line((0, 0), (1191, 1684), color=(0, 0, 0), width=14)
        doc.save(source)
    view.set_document(PdfDocument(source))
    out = tmp_path / "impreso.pdf"
    printer = file_printer(out)
    paper = paper_in(printer)
    run = PrintRun(view, printer, [0], poster=Poster())
    (failed, cancelled), steps = run_to_the_end(run, wait_until)
    assert (failed, cancelled, steps[-1]) == ([], False, (4, 4))
    plan = plan_poster(1191, 1684, paper.upright, paper.sideways, Poster())
    dpi = 36
    with pymupdf.open(out) as printed, pymupdf.open(source) as original:
        assert printed.page_count == 4
        assert "Hoja 2 de 4" in printed[1].get_text() or printed[1].get_drawings()
        # From the paper's corner to the drawing, in the middle of each side.
        left = (595 - paper.upright[0]) / 2 + plan.edge
        top = (842 - paper.upright[1]) / 2 + plan.edge
        for sheet, page in zip(plan.sheets, printed, strict=True):
            piece = pymupdf.Rect(sheet.left, sheet.top, sheet.right, sheet.bottom)
            zoom = pymupdf.Matrix(dpi / 72 * plan.scale, dpi / 72 * plan.scale)
            wanted = original[0].get_pixmap(matrix=zoom, clip=piece, colorspace=pymupdf.csGRAY)
            drawn = pymupdf.Rect(
                left,
                top,
                left + piece.width * plan.scale,
                top + piece.height * plan.scale,
            )
            got = page.get_pixmap(dpi=dpi, clip=drawn, colorspace=pymupdf.csGRAY)
            width, height = min(wanted.width, got.width), min(wanted.height, got.height)
            assert abs(wanted.width - got.width) <= 1 and abs(wanted.height - got.height) <= 1
            different = sum(
                (wanted.pixel(x, y)[0] < 128) != (got.pixel(x, y)[0] < 128)
                for x in range(0, width, 2)
                for y in range(0, height, 2)
            )
            assert different < width * height / 4 * 0.03


def test_the_sheets_of_a_poster_go_the_way_each_page_needs(view, tmp_path, wait_until):
    source = tmp_path / "mixto.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=1191, height=1684).insert_text((72, 100), "De pie", fontsize=40)
        doc.new_page(width=1684, height=1191).insert_text((72, 100), "Tumbada", fontsize=40)
        doc.save(source)
    view.set_document(PdfDocument(source))
    out = tmp_path / "impreso.pdf"
    run_to_the_end(PrintRun(view, file_printer(out), [0, 1], poster=Poster()), wait_until)
    with pymupdf.open(out) as printed:
        assert [page.rect.width > page.rect.height for page in printed] == [False] * 4 + [True] * 4


def test_a_damaged_page_of_a_poster_is_left_out(view, sample, tmp_path, wait_until, monkeypatch):
    monkeypatch.setenv(render_service.TEST_CRASH_PAGES, "1")
    view.set_document(PdfDocument(sample("boe.pdf")))
    out = tmp_path / "impreso.pdf"
    run = PrintRun(view, file_printer(out), [0, 1, 2], poster=Poster(columns=1, rows=2))
    (failed, cancelled), steps = run_to_the_end(run, wait_until)
    assert (failed, cancelled) == ([1], False) and steps[-1][0] == run.total
    with pymupdf.open(out) as printed:
        assert printed.page_count == run.total * 2 // 3


def test_a_poster_can_be_cancelled(view, sample, tmp_path, wait_until):
    view.set_document(PdfDocument(sample("largo.pdf")))
    run = PrintRun(view, file_printer(tmp_path / "impreso.pdf"), list(range(300)), poster=Poster())
    ended = []
    run.finished.connect(lambda failed, cancelled: ended.append(cancelled))
    run.progress.connect(lambda done, total: run.cancel() if done == 2 else None)
    assert run.start()
    wait_until(lambda: ended)
    assert ended == [True]


def test_the_size_can_be_a_percentage_or_only_shrunk(view, tmp_path, wait_until):
    source = tmp_path / "pequeno.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=200, height=300)
        page.draw_rect(page.rect, color=(0, 0, 0), fill=(0, 0, 0))
        doc.save(source)
    view.set_document(PdfDocument(source))
    shares = []
    for scaling, percent in ((Scaling.SHRINK, 100), (Scaling.PERCENT, 200)):
        out = tmp_path / f"{scaling.value}.pdf"
        run = PrintRun(view, file_printer(out), [0], scaling, percent=percent)
        run_to_the_end(run, wait_until)
        with pymupdf.open(out) as printed:
            shares.append(ink(printed[0]))
    assert 0.05 < shares[0] < 0.2, "it fits: it stays as it is"
    assert 3.6 < shares[1] / shares[0] < 4.4, "twice as wide and twice as tall"


def test_the_paper_goes_the_way_asked(view, sample, tmp_path, wait_until):
    view.set_document(PdfDocument(sample("largo.pdf")))
    out = tmp_path / "impreso.pdf"
    run = PrintRun(view, file_printer(out), [0, 1], way=PaperWay.SIDEWAYS)
    run_to_the_end(run, wait_until)
    with pymupdf.open(out) as printed:
        assert all(page.rect.width > page.rect.height for page in printed)


def test_what_the_preview_shows_is_what_comes_out(view, tmp_path, wait_until, qt_app):
    """The same sums for both: the box of each page on the sheet."""
    source = tmp_path / "negro.pdf"
    with pymupdf.open() as doc:
        for _number in range(3):
            page = doc.new_page(width=300, height=400)
            page.draw_rect(page.rect, color=(0, 0, 0), fill=(0, 0, 0))
        doc.save(source)
    view.set_document(PdfDocument(source))
    out = tmp_path / "impreso.pdf"
    printer = file_printer(out)
    preview = SheetPreview(view.page_sizes())
    layout = Layout(per_sheet=2)
    preview.show_sides([[0, 1], [2]], layout, paper_in(printer), False, False)
    run_to_the_end(PrintRun(view, printer, [0, 1, 2], per_sheet=2), wait_until)
    with pymupdf.open(out) as printed:
        assert printed.page_count == 2
        sheet = printed[0]
        assert (round(sheet.rect.width), round(sheet.rect.height)) == (
            round(preview.picture.paper.width()),
            round(preview.picture.paper.height()),
        )
        places = sorted(info["bbox"] for info in sheet.get_image_info())
        assert len(places) == 2
        for place, (_page, box) in zip(places, preview.picture.boxes, strict=True):
            shown = (box.left(), box.top(), box.right(), box.bottom())
            assert all(abs(a - b) < 2 for a, b in zip(place, shown, strict=True))
    preview.deleteLater()
