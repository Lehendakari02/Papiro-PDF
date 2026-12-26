"""Tests for drawing pages in the helper process."""

import threading
import time

import pymupdf
import pytest

from app.core import render_service
from app.core.render_service import RenderedPage, RenderRequest, RenderService, render_page

WAIT_SECONDS = 30  # generous: starting a process on a busy test machine is slow


class Collector:
    """Receives what the service delivers and lets a test wait for it."""

    def __init__(self):
        self.pages: list[RenderedPage] = []
        self.thumbnails: list[RenderedPage] = []
        self.outlines: list[list] = []
        self.scanned: list[tuple[list[int], int]] = []
        self.readings: list[tuple] = []
        self.page_failures: list[tuple[int, float, str]] = []
        self.open_failures: list[str] = []
        self.crashes = 0
        self._changed = threading.Condition()
        self.service = RenderService(
            on_page=lambda page: self._add(self.pages, page),
            on_page_failed=lambda *failure: self._add(self.page_failures, failure),
            on_open_failed=lambda message: self._add(self.open_failures, message),
            on_crashed=self._crashed,
            on_outline=lambda entries: self._add(self.outlines, entries),
            on_thumbnail=lambda page: self._add(self.thumbnails, page),
            on_scanned=lambda pages, count, recognised: self._add(self.scanned, (pages, count)),
            on_reading=lambda *picture: self._add(self.readings, picture),
            on_reading_failed=lambda *failure: self._add(self.readings, failure),
        )

    def _add(self, where, item):
        with self._changed:
            where.append(item)
            self._changed.notify_all()

    def _crashed(self):
        with self._changed:
            self.crashes += 1
            self._changed.notify_all()

    def wait(self, condition):
        with self._changed:
            assert self._changed.wait_for(condition, WAIT_SECONDS), "timed out"


@pytest.fixture
def collector():
    made = Collector()
    yield made
    made.service.shutdown()


def test_render_page_gives_rgb_pixels_at_the_asked_size(sample):
    with pymupdf.open(sample("boe.pdf")) as doc:
        result = render_page(doc, 0, 2.0)
        assert result.width == round(doc[0].rect.width * 2)
        assert result.height == round(doc[0].rect.height * 2)
    assert result.stride == result.width * 3
    assert len(result.samples) == result.stride * result.height
    assert result.page == 0


def test_render_page_never_makes_a_gigantic_image(sample, monkeypatch):
    monkeypatch.setattr(render_service, "MAX_PIXELS_PER_PAGE", 100_000)
    with pymupdf.open(sample("boe.pdf")) as doc:
        result = render_page(doc, 0, 4.0)
    assert result.width * result.height <= 101_000
    assert result.zoom < 4.0


def test_helper_draws_the_wanted_pages_in_order(collector, sample):
    collector.service.open(sample("boe.pdf"))
    collector.service.want([RenderRequest(2, 1.0), RenderRequest(0, 1.0), RenderRequest(5, 1.5)])
    collector.wait(lambda: len(collector.pages) == 3)
    assert [(page.page, page.zoom) for page in collector.pages] == [(2, 1.0), (0, 1.0), (5, 1.5)]
    with pymupdf.open(sample("boe.pdf")) as doc:
        direct = render_page(doc, 2, 1.0)
    assert collector.pages[0].samples == direct.samples


def test_the_helper_is_another_process(collector, sample):
    import os

    collector.service.open(sample("boe.pdf"))
    assert collector.service.is_running()
    assert collector.service.process_id not in (None, os.getpid())


def test_a_new_list_replaces_the_old_one(collector, sample):
    collector.service.open(sample("largo.pdf"))
    # Both lists are sent before the helper has even started: only the newest counts.
    collector.service.want([RenderRequest(page, 2.0) for page in range(100, 300)])
    collector.service.want([RenderRequest(7, 1.0)])
    collector.wait(lambda: any(page.page == 7 for page in collector.pages))
    time.sleep(0.3)
    assert len(collector.pages) < 50, "pages nobody wants any more were still drawn"


def test_results_of_a_closed_document_are_dropped(collector, sample):
    collector.service.open(sample("largo.pdf"))
    collector.service.want([RenderRequest(page, 1.0) for page in range(50)])
    collector.service.open(sample("escaneado.pdf"))
    collector.service.want([RenderRequest(0, 0.5)])
    collector.wait(lambda: any(page.zoom == 0.5 for page in collector.pages))
    with pymupdf.open(sample("escaneado.pdf")) as doc:
        expected = render_page(doc, 0, 0.5)
    newest = collector.pages[-1]
    assert (newest.width, newest.height) == (expected.width, expected.height)


def test_a_file_that_is_not_a_pdf_reports_open_failed(collector, tmp_path):
    bad = tmp_path / "roto.pdf"
    bad.write_bytes(b"this is not a PDF")
    collector.service.open(bad)
    collector.wait(lambda: collector.open_failures)
    assert collector.service.is_running(), "a bad file must not kill the helper"


def test_password_protected_document(collector, sample):
    collector.service.open(sample("con-contrasena.pdf"))
    collector.wait(lambda: collector.open_failures)
    collector.service.open(sample("con-contrasena.pdf"), password="lector")
    collector.service.want([RenderRequest(0, 1.0)])
    collector.wait(lambda: collector.pages)


def test_a_page_that_does_not_exist_reports_page_failed(collector, sample):
    collector.service.open(sample("escaneado.pdf"))
    collector.service.want([RenderRequest(999, 1.0), RenderRequest(0, 0.5)])
    collector.wait(lambda: collector.page_failures and collector.pages)
    assert collector.page_failures[0][0] == 999


def test_helper_is_started_again_after_a_crash(collector, sample):
    collector.service.open(sample("boe.pdf"))
    collector.service.want([RenderRequest(0, 1.0)])
    collector.wait(lambda: collector.pages)
    first_helper = collector.service.process_id

    collector.service._process.kill()
    collector.wait(lambda: collector.crashes == 1)
    assert collector.service.restarts == 1

    collector.service.want([RenderRequest(1, 1.0)])
    collector.wait(lambda: any(page.page == 1 for page in collector.pages))
    assert collector.service.process_id != first_helper


def test_gives_up_when_a_document_keeps_crashing_the_helper(collector, sample):
    collector.service.open(sample("boe.pdf"))
    for crash in range(1, render_service.MAX_CRASHES_PER_DOCUMENT + 1):
        # Nothing is being drawn, so no single page can be blamed for the crash.
        collector.service.want([])
        assert collector.service.is_running()
        collector.service._process.kill()
        collector.wait(lambda crash=crash: collector.service.restarts == crash)
    collector.wait(lambda: collector.open_failures)
    collector.service.want([RenderRequest(0, 1.0)])
    assert not collector.service.is_running(), "it must stop restarting"

    # Another document gets a fresh start.
    collector.service.open(sample("escaneado.pdf"))
    assert collector.service.is_running()


def test_shutdown_stops_the_helper_and_can_be_repeated(sample):
    collector = Collector()
    collector.service.open(sample("boe.pdf"))
    process = collector.service._process
    collector.service.shutdown()
    collector.service.shutdown()
    assert not process.is_alive()
    collector.service.want([RenderRequest(0, 1.0)])
    assert not collector.service.is_running(), "nothing starts again after shutdown"


def test_drawing_does_not_hold_up_the_main_thread(collector, sample):
    """The reason for the helper process: the window must keep moving."""
    collector.service.open(sample("escaneado.pdf"))
    collector.service.want([RenderRequest(0, 0.5)])
    collector.wait(lambda: collector.pages)  # helper is up
    collector.pages.clear()

    collector.service.want([RenderRequest(page % 3, 3.0 + page / 100) for page in range(12)])
    longest_gap, last = 0.0, time.perf_counter()
    while len(collector.pages) < 12:
        time.sleep(0.001)  # stands in for the window handling the mouse
        now = time.perf_counter()
        longest_gap, last = max(longest_gap, now - last), now
        assert now - last < WAIT_SECONDS
    # Measured: about 10 ms here, 80 ms and more when drawing in a thread.
    # The limit is loose because test machines are shared and noisy.
    assert longest_gap < 0.2, f"main thread stalled for {longest_gap * 1000:.0f} ms"


# ---- searching in the helper ------------------------------------------------


class SearchCollector(Collector):
    def __init__(self):
        super().__init__()
        self.hits = []
        self.finished: list[tuple[int, bool]] = []
        self.service._on_hits = lambda search_id, hits: self._add(self.hits, (search_id, hits))
        self.service._on_search_done = lambda search_id, too_many: self._add(
            self.finished, (search_id, too_many)
        )

    def all_hits(self, search_id):
        return [hit for number, hits in self.hits if number == search_id for hit in hits]


@pytest.fixture
def searcher():
    made = SearchCollector()
    yield made
    made.service.shutdown()


def test_helper_searches_the_whole_document(searcher, sample):
    searcher.service.open(sample("boe.pdf"))
    search_id = searcher.service.search("derecho a la educacion")
    searcher.wait(lambda: searcher.finished)
    assert searcher.finished == [(search_id, False)]
    found = searcher.all_hits(search_id)
    assert [(hit.page, hit.match) for hit in found] == [(7, "derecho a la educación")]


def test_helper_search_respects_the_options(searcher, sample):
    from app.core.search import SearchOptions

    searcher.service.open(sample("texto-partido.pdf"))
    plain = searcher.service.search("año")
    searcher.wait(lambda: len(searcher.finished) == 1)
    whole = searcher.service.search("año", SearchOptions(whole_word=True))
    searcher.wait(lambda: len(searcher.finished) == 2)
    assert len(searcher.all_hits(plain)) == 4  # includes "españoles"
    assert len(searcher.all_hits(whole)) == 3


def test_a_new_search_replaces_the_one_running(searcher, sample):
    searcher.service.open(sample("largo.pdf"))
    old = searcher.service.search("articulo")
    new = searcher.service.search("zzzz")
    searcher.wait(lambda: searcher.finished)
    assert searcher.finished == [(new, False)]
    assert searcher.all_hits(old) == []


def test_search_stops_when_there_are_too_many_results(searcher, sample, monkeypatch):
    searcher.service.open(sample("largo.pdf"))
    search_id = searcher.service.search("a")
    searcher.wait(lambda: searcher.finished)
    assert searcher.finished == [(search_id, True)]
    assert len(searcher.all_hits(search_id)) == render_service.MAX_SEARCH_HITS


def test_pages_are_still_drawn_while_searching(searcher, sample):
    searcher.service.open(sample("largo.pdf"))
    searcher.service.search("articulo")
    searcher.service.want([RenderRequest(400, 1.0)])
    searcher.wait(lambda: searcher.pages)
    assert not searcher.finished, "the page must not wait for the search to end"
    searcher.wait(lambda: searcher.finished)


def test_cancelled_search_delivers_nothing_more(searcher, sample):
    searcher.service.open(sample("largo.pdf"))
    searcher.service.search("articulo")
    searcher.service.cancel_search()
    searcher.service.want([RenderRequest(0, 1.0)])
    searcher.wait(lambda: searcher.pages)
    time.sleep(0.2)
    assert searcher.hits == [] and searcher.finished == []


def test_search_without_document_does_nothing(searcher):
    searcher.service.search("algo")
    assert not searcher.service.is_running()


def test_a_search_cut_short_by_a_crash_still_ends(searcher, sample):
    searcher.service.open(sample("largo.pdf"))
    searcher.service.want([RenderRequest(0, 1.0)])
    searcher.wait(lambda: searcher.pages)
    search_id = searcher.service.search("a b c d e f g que no existe")
    searcher.service._process.kill()
    searcher.wait(lambda: searcher.finished)
    assert searcher.finished[-1][0] == search_id


def test_render_page_can_turn_the_page(sample):
    with pymupdf.open(sample("boe.pdf")) as doc:
        upright = render_page(doc, 0, 1.0)
        sideways = render_page(doc, 0, 1.0, rotation=90)
        upside_down = render_page(doc, 0, 1.0, rotation=180)
    assert (sideways.width, sideways.height) == (upright.height, upright.width)
    assert (upside_down.width, upside_down.height) == (upright.width, upright.height)
    assert sideways.rotation == 90
    assert upside_down.samples != upright.samples


def test_helper_draws_turned_pages(collector, sample):
    collector.service.open(sample("boe.pdf"))
    collector.service.want([RenderRequest(0, 1.0, 270)])
    collector.wait(lambda: len(collector.pages) == 1)
    page = collector.pages[0]
    assert page.rotation == 270
    assert page.width > page.height


def test_helper_sends_the_outline_when_it_opens_a_document(collector, sample):
    collector.service.open(sample("boe.pdf"))
    collector.wait(lambda: len(collector.outlines) == 1)
    outline = collector.outlines[0]
    assert len(outline) > 100
    assert outline[0].title == "Constitución Española."
    assert outline[0].page == 0


def test_a_document_without_outline_sends_an_empty_one(collector, sample):
    collector.service.open(sample("formulario.pdf"))
    collector.wait(lambda: len(collector.outlines) == 1)
    assert collector.outlines[0] == []


def test_small_pictures_wait_for_the_pages_being_read(collector, sample):
    collector.service.open(sample("largo.pdf"))
    collector.service.want_thumbnails([RenderRequest(page, 0.2) for page in range(30)])
    collector.service.want([RenderRequest(100, 1.0)])
    collector.wait(lambda: len(collector.thumbnails) == 30 and len(collector.pages) == 1)
    assert [picture.page for picture in collector.thumbnails] == list(range(30))
    assert collector.thumbnails[0].width < 200
    assert collector.pages[0].page == 100


def test_a_new_list_of_small_pictures_replaces_the_old_one(collector, sample):
    collector.service.open(sample("largo.pdf"))
    collector.service.want_thumbnails([RenderRequest(page, 0.2) for page in range(400)])
    collector.service.want_thumbnails([RenderRequest(500, 0.2)])
    collector.wait(lambda: any(picture.page == 500 for picture in collector.thumbnails))
    assert len(collector.thumbnails) < 400


def test_helper_gives_the_letters_of_a_page(sample):
    texts = {}
    got = threading.Event()

    def on_text(page, text):
        texts[page] = text
        got.set()

    service = RenderService(on_page=lambda page: None, on_text=on_text)
    try:
        service.open(sample("boe.pdf"))
        service.want_text(3)
        assert got.wait(WAIT_SECONDS)
        assert "Artículo 4." in texts[3].chars
        assert len(texts[3].boxes) == 4 * len(texts[3])
    finally:
        service.shutdown()


def test_helper_copies_text_across_pages(sample):
    copied = {}
    got = threading.Event()

    def on_copied(copy_id, text):
        copied[copy_id] = text
        got.set()

    service = RenderService(on_page=lambda page: None, on_copied=on_copied)
    try:
        service.open(sample("texto-dificil.pdf"))
        number = service.copy_text((0, 0), (1, 10_000))  # the whole document
        assert got.wait(WAIT_SECONDS)
        text = copied[number]
        assert "La oficina resolverá el conflicto con eficacia." in text
        assert "El año pasado el camión cruzó la cañada." in text
        assert text.count("Temario de prueba") == 2
    finally:
        service.shutdown()


# ---- damaged documents and pages (task 1.11) ----


def test_a_file_cut_short_is_reported_as_failed(collector, sample, tmp_path):
    whole = sample("boe.pdf").read_bytes()
    cut = tmp_path / "cortado.pdf"
    cut.write_bytes(whole[: len(whole) // 2])
    collector.service.open(cut)
    collector.wait(lambda: collector.open_failures)
    assert not collector.pages


def test_one_page_that_kills_the_helper_does_not_spoil_the_document(collector, sample, monkeypatch):
    monkeypatch.setenv(render_service.TEST_CRASH_PAGES, "2")
    service = collector.service
    service.open(sample("largo.pdf"))
    wanted = [RenderRequest(page, 0.5) for page in range(6)]
    service.want(wanted)
    collector.wait(lambda: collector.page_failures)
    assert collector.page_failures[0][0] == 2
    assert service.restarts == 1
    assert not collector.open_failures

    # The view asks again for what is missing: everything but the bad page arrives.
    for _attempt in range(3):
        service.want(wanted)
        collector.wait(lambda: {page.page for page in collector.pages} >= {0, 1, 3, 4, 5})
    assert service.restarts == 1, "the bad page must not be drawn again"
    assert 2 not in {page.page for page in collector.pages}
    assert service.is_running()


def test_many_bad_pages_do_not_make_it_give_up(collector, sample, monkeypatch):
    bad = {1, 3, 5, 7}
    monkeypatch.setenv(render_service.TEST_CRASH_PAGES, ",".join(map(str, sorted(bad))))
    service = collector.service
    service.open(sample("largo.pdf"))
    wanted = [RenderRequest(page, 0.5) for page in range(9)]
    good = set(range(9)) - bad
    deadline = time.monotonic() + WAIT_SECONDS
    while {page.page for page in collector.pages} < good:
        assert time.monotonic() < deadline, "timed out"
        service.want(wanted)
        time.sleep(0.05)
    assert {failure[0] for failure in collector.page_failures} == bad
    assert service.restarts == len(bad)
    assert not collector.open_failures


def test_another_document_forgets_the_bad_pages(collector, sample, monkeypatch):
    monkeypatch.setenv(render_service.TEST_CRASH_PAGES, "0")
    service = collector.service
    service.open(sample("boe.pdf"))
    service.want([RenderRequest(0, 0.5)])
    collector.wait(lambda: collector.page_failures)
    monkeypatch.delenv(render_service.TEST_CRASH_PAGES)
    service.open(sample("escaneado.pdf"))
    service.want([RenderRequest(0, 0.5)])
    collector.wait(lambda: collector.pages)


def test_an_error_in_the_program_does_not_stop_the_pages(sample, monkeypatch):
    seen = []
    monkeypatch.setattr(render_service.sys, "excepthook", lambda *error: seen.append(error[0]))
    pages = []
    arrived = threading.Event()

    def on_page(page):
        pages.append(page.page)
        if page.page == 0:
            raise RuntimeError("the window tripped over this page")
        arrived.set()

    service = RenderService(on_page=on_page)
    try:
        service.open(sample("boe.pdf"))
        service.want([RenderRequest(0, 0.5), RenderRequest(1, 0.5)])
        assert arrived.wait(WAIT_SECONDS)
        assert pages == [0, 1]
        assert seen == [RuntimeError]  # written down like any unexpected error
        assert service.restarts == 0
    finally:
        service.shutdown()


# ---- pages for the printer (task 1.12) ----


class PrintCollector:
    def __init__(self):
        self.printed: list[RenderedPage] = []
        self.failed: list[int] = []
        self.lost: list[int] = []
        self.pages: list[RenderedPage] = []
        self._changed = threading.Condition()
        self.service = RenderService(
            on_page=lambda page: self._add(self.pages, page),
            on_print=lambda page: self._add(self.printed, page),
            on_print_failed=lambda page: self._add(self.failed, page),
            on_print_lost=lambda page: self._add(self.lost, page),
        )

    def _add(self, where, item):
        with self._changed:
            where.append(item)
            self._changed.notify_all()

    def wait(self, condition):
        with self._changed:
            assert self._changed.wait_for(condition, WAIT_SECONDS), "timed out"


@pytest.fixture
def printer():
    made = PrintCollector()
    yield made
    made.service.shutdown()


def test_pages_for_the_printer_arrive_apart_from_the_ones_on_screen(printer, sample):
    printer.service.open(sample("boe.pdf"))
    printer.service.want([RenderRequest(0, 0.5)])
    printer.service.want_prints([RenderRequest(3, 2.0), RenderRequest(4, 2.0)])
    printer.wait(lambda: len(printer.printed) == 2 and printer.pages)
    assert [page.page for page in printer.printed] == [3, 4]
    assert [page.page for page in printer.pages] == [0]
    assert printer.printed[0].zoom == 2.0
    assert len(printer.printed[0].samples) == printer.printed[0].stride * printer.printed[0].height


def test_a_page_the_printer_cannot_get_is_reported(printer, sample):
    printer.service.open(sample("boe.pdf"))
    printer.service.want_prints([RenderRequest(999, 1.0), RenderRequest(0, 1.0)])
    printer.wait(lambda: printer.failed and printer.printed)
    assert printer.failed == [999]


def test_printing_survives_a_page_that_kills_the_helper(printer, sample, monkeypatch):
    monkeypatch.setenv(render_service.TEST_CRASH_PAGES, "1")
    printer.service.open(sample("boe.pdf"))
    wanted = [RenderRequest(page, 1.0) for page in range(3)]
    printer.service.want_prints(wanted)
    printer.wait(lambda: printer.failed == [1])
    printer.wait(lambda: printer.lost == [2])  # asked for, never drawn: ask again
    printer.service.want_prints([RenderRequest(1, 1.0), RenderRequest(2, 1.0)])
    printer.wait(lambda: {page.page for page in printer.printed} == {0, 2})
    assert printer.failed == [1, 1]  # the bad page is refused at once the second time
    assert printer.service.restarts == 1


def test_an_empty_list_cancels_the_printing(printer, sample):
    printer.service.open(sample("largo.pdf"))
    printer.service.want_prints([RenderRequest(page, 3.0) for page in range(200)])
    printer.service.want_prints([])
    printer.service.want([RenderRequest(0, 0.5)])
    printer.wait(lambda: printer.pages)
    assert len(printer.printed) < 200


# ---- pages drawn clean, without what was put on them --------------------------


def annotated(tmp_path, turned: bool = False):
    """A page with text, a form field with something written, a highlight, a
    note and a drawing."""
    path = tmp_path / "anotado.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=300, height=200)
        page.insert_text((20, 30), "hola")
        field = pymupdf.Widget()
        field.field_name, field.field_type = "nombre", pymupdf.PDF_WIDGET_TYPE_TEXT
        field.rect, field.field_value = pymupdf.Rect(20, 50, 200, 80), "VALOR"
        field.fill_color = (0.6, 0.8, 1)
        page.add_widget(field)
        page.add_highlight_annot(pymupdf.Rect(20, 100, 200, 130))
        page.add_text_annot((220, 100), "una nota")
        page.add_ink_annot([[(20, 150), (120, 180), (200, 150)]])
        if turned:
            page.set_rotation(90)
        doc.save(path)
    return path


def colour_at(result, x: int, y: int) -> tuple[int, int, int]:
    start = y * result.stride + x * 3
    return tuple(result.samples[start : start + 3])


def test_a_page_can_be_drawn_without_its_annotations(tmp_path):
    with pymupdf.open(annotated(tmp_path)) as doc:
        full, clean = render_page(doc, 0, 1.0), render_page(doc, 0, 1.0, annotations=False)
        with_nothing = doc[0].get_pixmap(annots=False)
    assert full.annotations and not clean.annotations
    assert (clean.width, clean.height) == (full.width, full.height)
    assert colour_at(full, 100, 115) != (255, 255, 255), "the highlight"
    assert colour_at(clean, 100, 115) == (255, 255, 255)
    assert colour_at(clean, 120, 180) == (255, 255, 255), "the drawing"
    assert colour_at(clean, 228, 108) == (255, 255, 255), "the note"
    # What the document itself has stays: its text and its form fields.
    assert colour_at(clean, 190, 55) == colour_at(full, 190, 55) != (255, 255, 255)
    assert with_nothing.pixel(190, 55) == (255, 255, 255), "the plain way loses the fields"
    assert clean.samples != bytes(with_nothing.samples)


def test_a_turned_page_is_drawn_clean_the_same_way_round(tmp_path):
    with pymupdf.open(annotated(tmp_path, turned=True)) as doc:
        full, clean = render_page(doc, 0, 1.0), render_page(doc, 0, 1.0, annotations=False)
        again = render_page(doc, 0, 1.5, rotation=90, annotations=False)
    assert (clean.width, clean.height) == (full.width, full.height) == (200, 300)
    assert (again.width, again.height) == (450, 300)
    differ = sum(1 for a, b in zip(full.samples, clean.samples, strict=True) if a != b)
    assert 0 < differ < len(full.samples) * 0.2, "only the annotations are missing"


def test_drawing_a_page_clean_does_not_change_the_document(tmp_path):
    with pymupdf.open(annotated(tmp_path)) as doc:

        def objects():
            return [doc.xref_object(xref) for xref in range(1, doc.xref_length())]

        before = objects()
        render_page(doc, 0, 1.0, annotations=False)
        assert objects() == before
        page = doc[0]
        assert len(list(page.annots())) == 3


def test_the_helper_draws_pages_clean_when_asked(collector, tmp_path):
    collector.service.open(annotated(tmp_path))
    collector.service.want([RenderRequest(0, 1.0, 0, False)])
    collector.wait(lambda: len(collector.pages) == 1)
    collector.service.want([RenderRequest(0, 1.0)])
    collector.wait(lambda: len(collector.pages) == 2)
    clean, full = collector.pages
    assert not clean.annotations and full.annotations
    assert colour_at(clean, 100, 115) == (255, 255, 255) != colour_at(full, 100, 115)


# ---- scanned pages ---------------------------------------------------------------


def test_the_helper_finds_the_scanned_pages_by_itself(collector, sample):
    collector.service.open(sample("escaneado.pdf"))
    collector.wait(lambda: collector.scanned)
    assert collector.scanned == [([0, 1, 2], 3)]


def test_a_document_with_text_has_no_scanned_pages(collector, sample):
    collector.service.open(sample("largo.pdf"))  # 520 pages, looked at in steps
    collector.wait(lambda: collector.scanned)
    assert collector.scanned == [([], 520)]


def test_looking_for_scans_does_not_hold_up_the_pages(collector, sample):
    collector.service.open(sample("largo.pdf"))
    collector.service.want([RenderRequest(0, 1.0)])
    collector.wait(lambda: collector.pages)
    assert collector.pages[0].page == 0


def test_a_mixed_document_says_which_pages(collector, sample, tmp_path):
    path = tmp_path / "mezcla.pdf"
    with pymupdf.open(sample("escaneado.pdf")) as scan, pymupdf.open(sample("boe.pdf")) as text:
        mixed = pymupdf.open()
        mixed.insert_pdf(text, from_page=0, to_page=1)
        mixed.insert_pdf(scan, from_page=0, to_page=0)
        mixed.save(path)
        mixed.close()
    collector.service.open(path)
    collector.wait(lambda: collector.scanned)
    assert collector.scanned == [([2], 3)]


def test_the_picture_to_read_a_page_is_grey_and_at_the_scan_resolution(collector, sample):
    collector.service.open(sample("escaneado.pdf"))
    collector.service.want_reading(1)
    collector.service.want_reading(99)  # no such page
    collector.wait(lambda: len(collector.readings) == 2)
    (page, width, height, dpi, samples), failed = collector.readings
    assert page == 1 and 150 <= dpi <= 160
    assert abs(width - 595 * dpi / 72) <= 1 and len(samples) == width * height
    assert failed[0] == 99 and isinstance(failed[1], str)


def test_after_writing_the_text_the_pages_are_searched_with_it(collector, sample):
    from app.core.ocr import OcrPage, OcrWord
    from app.core.text_layer import AddTextLayer, PageLayer

    hits = []
    done = []
    collector.service._on_hits = lambda search_id, found: collector._add(hits, found)
    collector.service._on_search_done = lambda *args: collector._add(done, args)
    collector.service._on_changed = lambda *args: collector._add(done, args)
    collector.service.open(sample("escaneado.pdf"))
    collector.service.search("camion")
    collector.wait(lambda: done)
    assert not hits, "a picture has no letters"
    word = OcrWord((72, 100, 120, 114), "camión")
    collector.service.apply(AddTextLayer((PageLayer.of(OcrPage(2, (word,))),)))
    collector.wait(lambda: len(done) == 2)
    collector.service.search("camion")
    collector.wait(lambda: hits)
    assert hits[0][0].page == 2


def _rewritten_by_another_program(path):
    """Write ``path`` again in place, as another program saving its changes
    would: every page changed, every object somewhere else in the file."""
    with pymupdf.open(path) as other:
        for page in other:
            page.draw_rect((50, 50, 300, 200), color=(0, 0, 0), fill=(0, 0, 0))
        data = other.tobytes(garbage=4, deflate=True)
    with open(path, "r+b") as file:  # in place, as Windows lets it be done
        file.write(data)
        file.truncate()


def test_a_file_rewritten_by_another_program_keeps_its_text(collector, sample, tmp_path):
    """Julen, 1.2.0: another program saved the PDF while it was open; each
    page drawn afterwards came out blank (MuPDF read it from the new file)."""
    path = tmp_path / "apuntes.pdf"
    path.write_bytes(sample("boe.pdf").read_bytes())
    collector.service.open(path)
    collector.service.want([RenderRequest(0, 1.0)])
    collector.wait(lambda: len(collector.pages) == 1)
    _rewritten_by_another_program(path)
    collector.service.want([RenderRequest(3, 1.0)])
    collector.wait(lambda: len(collector.pages) == 2)
    with pymupdf.open(sample("boe.pdf")) as doc:
        assert collector.pages[1].samples == render_page(doc, 3, 1.0).samples


def test_a_huge_file_is_still_read_from_the_disk(sample, monkeypatch):
    monkeypatch.setattr(render_service, "IN_MEMORY_LIMIT", 10)
    with render_service._open_pdf(str(sample("boe.pdf"))) as doc:
        assert doc.name  # opened from the file, not from its bytes
    monkeypatch.undo()
    with render_service._open_pdf(str(sample("boe.pdf"))) as doc:
        assert not doc.name


class _GoneProgram:
    """The helper's end of the pipe once the program has been closed by force."""

    def __init__(self, path) -> None:
        self.messages = [("open", 1, str(path), None)]

    def poll(self) -> bool:
        return True

    def recv(self):
        return self.messages.pop(0)

    def send(self, message) -> None:
        raise BrokenPipeError(32, "Broken pipe")


def test_helper_ends_quietly_when_the_program_is_gone(tmp_path, capsys):
    path = tmp_path / "una.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(path)
    doc.close()
    render_service._worker_main(_GoneProgram(path))  # returns, raises nothing
    assert "Traceback" not in capsys.readouterr().err


# ---- slow computers and heavy pages (task P.1) ----------------------------------


@pytest.fixture
def plan(tmp_path):
    """A document whose pages have thousands of lines, as plans and maps have."""
    path = tmp_path / "plano.pdf"
    lines = "\n".join(
        f"{x % 590} {x % 830} m {x * 7 % 590} {x * 3 % 830} l S" for x in range(12000)
    )
    with pymupdf.open() as doc:
        for _ in range(3):
            page = doc.new_page()
            xref = doc.get_new_xref()
            doc.update_object(xref, "<<>>")
            doc.update_stream(xref, ("0.2 w\n" + lines).encode(), compress=False)
            doc.xref_set_key(page.xref, "Contents", f"{xref} 0 R")
        doc.new_page().insert_text((50, 60), "ligera")
        doc.save(path)
    return path


@pytest.mark.parametrize(("zoom", "rotation"), [(0.6, 0), (1.37, 90)])
def test_a_page_drawn_in_strips_is_the_same_page(sample, zoom, rotation):
    with pymupdf.open(sample("boe.pdf")) as doc:
        whole = render_page(doc, 0, zoom, rotation)
        strips = render_service.render_in_strips(doc, 0, zoom, rotation, lambda _done: False)
    assert (strips.width, strips.height, strips.stride) == (whole.width, whole.height, whole.stride)
    assert len(strips.samples) == len(whole.samples)
    far = sum(
        abs(a - b) > 40 for a, b in zip(whole.samples[::11], strips.samples[::11], strict=True)
    )
    assert far < 0.001 * len(whole.samples) / 11, "only the rounding of an edge may differ"


def test_a_heavy_page_is_left_when_another_is_wanted(plan):
    with pymupdf.open(plan) as doc:
        assert render_service._looks_heavy(doc, 0)
        assert not render_service._looks_heavy(doc, 3)
        asked = []

        def stop(done):
            asked.append(done)
            return len(asked) == 2

        assert render_service.render_in_strips(doc, 0, 1.0, 0, stop) is None
        assert len(asked) == 2, "nothing more is drawn"


def test_what_is_wanted_first():
    class Pipe:
        def __init__(self, *messages):
            self.messages = list(messages)

        def poll(self):
            return bool(self.messages)

        def recv(self):
            return self.messages.pop(0)

    page, other = (0, 1.0, 0, True, None), (7, 1.0, 0, True, None)

    def left(*messages, request=page, done=0.2):
        waiting = render_service.deque()
        answer = render_service._no_longer_first(Pipe(*messages), waiting, request, done)
        assert list(waiting) == list(messages), "nothing said is lost"
        return answer

    assert not left()
    assert not left(("want", 1, [page, other]))
    assert not left(("notes", 1, 3))
    assert left(("want", 1, [other]))
    assert left(("want", 1, [other, page]))
    assert not left(("want", 1, [other, page]), done=0.8), "almost done: finished first"
    assert left(("close",))
    assert left(("want", 1, [page]), request=None), "a page goes before the small pictures"
    assert not left(("want", 1, []), request=None)


def test_heavy_pages_arrive_and_the_small_pictures_too(collector, plan):
    collector.service.open(plan)
    collector.service.want_thumbnails([RenderRequest(number, 0.2) for number in range(4)])
    collector.service.want([RenderRequest(0, 1.0), RenderRequest(1, 1.0)])
    collector.service.want([RenderRequest(3, 1.0), RenderRequest(2, 1.0)])
    collector.wait(lambda: {3, 2} <= {one.page for one in collector.pages})
    collector.wait(lambda: len(collector.thumbnails) == 4)
    assert [one.page for one in collector.thumbnails] == [0, 1, 2, 3]


def test_the_fields_of_a_long_form_come_page_by_page(tmp_path):
    path = tmp_path / "formulario.pdf"
    with pymupdf.open() as doc:
        for number in range(5):
            page = doc.new_page()
            if number == 2:
                continue
            field = pymupdf.Widget()
            field.field_name, field.field_type = f"campo{number}", pymupdf.PDF_WIDGET_TYPE_TEXT
            field.rect = pymupdf.Rect(50, 50, 200, 70)
            page.add_widget(field)
        doc.save(path)
    found, every = {}, threading.Event()

    def heard(page, fields):
        found[page] = [one.name for one in fields]
        if len(found) == 4:
            every.set()

    service = RenderService(on_page=lambda _page: None, on_fields=heard)
    try:
        service.open(path)
        service.want_fields()
        assert every.wait(WAIT_SECONDS)
        assert found == {number: [f"campo{number}"] for number in (0, 1, 3, 4)}
    finally:
        service.shutdown()
