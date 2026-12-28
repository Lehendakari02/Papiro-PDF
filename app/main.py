"""Program entry point: creates the Qt application and shows the main window."""

import contextlib
import os
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from app import APP_NAME, __version__
from app.core import i18n, linux_desktop
from app.core.interface_size import NORMAL_SIZE, apply_before_start
from app.core.paths import data_dir, move_old_data, program_dir
from app.core.restart import give_back_system_libraries, relaunch, relaunch_environment
from app.core.settings import Settings
from app.core.single_instance import InstanceServer, become_main_copy
from app.core.updates import (
    APPLY_FLAG,
    NO_START_FLAG,
    apply_appimage_update,
    apply_mac_update,
    apply_portable_update,
    clean_leftovers,
    hold_instance_mutex,
    mac_bundle,
    running_appimage,
)
from app.ui import screen_tour
from app.ui.icons import logo_icon
from app.ui.language import wanted_language
from app.ui.main_window import MainWindow
from app.ui.theme import prepare_application

# Hidden option used by the automatic builds: open the window, then quit. With
# a PDF it quits when the first page is on screen. It checks that the packaged
# program really starts and draws, and measures how long it takes.
AUTOCLOSE_FLAG = "--autoclose"
AUTOCLOSE_TIMEOUT_MS = 60_000
EXIT_PAGE_NOT_SHOWN = 3
# Hidden option of the automatic builds: --check-signing PDF P12_FILE PASSWORD
CHECK_SIGNING_FLAG = "--check-signing"
EXIT_SIGNING_FAILED = 4
# Hidden option of the automatic builds: --check-ocr PDF WORD_IT_MUST_READ
CHECK_OCR_FLAG = "--check-ocr"
EXIT_OCR_FAILED = 5
# Hidden option of the automatic builds: --check-print PDF PDF_FILE_TO_WRITE
CHECK_PRINT_FLAG = "--check-print"
EXIT_PRINT_FAILED = 6
EXIT_UPDATE_FAILED = 7
# Hidden option of the automatic builds: --check-symbols
CHECK_SYMBOLS_FLAG = "--check-symbols"
EXIT_SYMBOLS_FAILED = 8
# Hidden option of the automatic builds: --check-translation FOLDER_WITH_MODELS
CHECK_TRANSLATION_FLAG = "--check-translation"
EXIT_TRANSLATION_FAILED = 9
# Hidden option of the automatic builds: --check-spelling (Spanish of the system)
CHECK_SPELLING_FLAG = "--check-spelling"
EXIT_SPELLING_FAILED = 10
# Hidden option of the automatic builds: --check-scanner PDF_FILE_TO_WRITE
CHECK_SCANNER_FLAG = "--check-scanner"
EXIT_SCANNER_FAILED = 11
# Hidden option of the automatic builds of the Mac: --check-scanner-search
CHECK_SCANNER_SEARCH_FLAG = "--check-scanner-search"
# Hidden option of the automatic builds: --check-card-signing PDF PIN
CHECK_CARD_FLAG = "--check-card-signing"
EXIT_CARD_FAILED = 12
UPDATE_CHECK_DELAY_MS = 4000  # after starting: first let the user see their documents
TIP_DELAY_MS = 2500  # the tip of the day, once the documents are on screen


def check_signing(source: str, certificate_file: str, password: str) -> int:
    """Sign a copy of ``source`` in a temporary folder; 0 if it worked.

    Used by the automatic builds to check that everything signing needs really
    is inside the packaged program.
    """
    import tempfile
    from pathlib import Path

    from app.core.signing import load_p12_signer, sign_pdf

    with tempfile.TemporaryDirectory() as folder:
        signer = load_p12_signer(certificate_file, password)
        signed = sign_pdf(source, Path(folder) / "firmado.pdf", signer)
        return 0 if signed.stat().st_size > Path(source).stat().st_size else EXIT_SIGNING_FAILED


def check_card_signing(source: str, pin: str) -> int:
    """Sign a copy of ``source`` with the first certificate of a card; 0 if
    it worked.

    Used by the automatic builds of Linux, with a made-up card (SoftHSM), to
    check that the packaged program reaches the cards (task 7.6).
    """
    import tempfile
    from pathlib import Path

    from app.core import linux_card, windows_store
    from app.core.signing import WindowsStoreSigner, sign_pdf

    usable = [one for one in windows_store.list_certificates() if one.usable]
    if not usable:
        return EXIT_CARD_FAILED
    linux_card.ask_pin = lambda _name, _last_try: pin
    with tempfile.TemporaryDirectory() as folder:
        signed = sign_pdf(source, Path(folder) / "firmado.pdf", WindowsStoreSigner(usable[0]))
        return 0 if signed.stat().st_size > Path(source).stat().st_size else EXIT_CARD_FAILED


def check_symbols() -> int:
    """Write a text with arrows on a page; 0 if the font of the symbols is in it.

    Used by the automatic builds to check that the font really is inside the
    packaged program.
    """
    import pymupdf

    from app.core import notes

    with pymupdf.open() as doc:
        doc.new_page()
        notes.new_text_box(0, (60, 80), "uno → dos ✓").apply(doc)
        notes.new_text_box(0, (60, 160), "Ἀθῆναι Москва", bold=True).apply(doc)
        page = doc[0]
        catalog = doc.pdf_catalog()
        kept = all(
            doc.xref_get_key(catalog, key)[0] == "xref" for key in notes.SYMBOL_FONT_KEYS.values()
        )
        text = page.get_text()
        return 0 if kept and "→" in text and "Ἀθῆναι" in text else EXIT_SYMBOLS_FAILED


def check_translation(folder: str) -> int:
    """Translate an English sentence into Spanish with the model in ``folder``.

    Used by the automatic builds to check that the translation engine (and
    its DLLs) really is inside the packaged program (task R.11).
    """
    from app.core import translation

    # Named arguments: tools/idiomas.py takes the second argument of any
    # call named «translate» for a text of the interface.
    text = translation.Translator(Path(folder)).translate(
        text="The applicant must submit the signed form.", source="en", target="es"
    )
    return 0 if "formulario" in text.lower() else EXIT_TRANSLATION_FAILED


def check_spelling() -> int:
    """Ask the spell checker of the system about a Spanish word, right and wrong.

    Used by the automatic builds to check that the packaged program reaches the
    checker of the system (on Linux, a library of the system, task 7.6).
    """
    from app.core import spelling

    checker = spelling.system_checkers().get(spelling.SPANISH)
    if checker is None:
        return EXIT_SPELLING_FAILED
    right = checker.check("artículo") and not checker.check("artiuclo")
    return 0 if right and checker.suggest("artiuclo") else EXIT_SPELLING_FAILED


def _run_check(check, failure_code: int) -> int:
    """Run a self-check so that it always ends with an exit code.

    The packaged program has no console: an error that escaped would open a
    message box and wait there for ever. The details go to the file named in
    ``PAPIRO_PDF_CHECK_LOG``, if set.
    """
    import os
    import traceback

    try:
        return check()
    except BaseException:
        log = os.environ.get("PAPIRO_PDF_CHECK_LOG")
        if log:
            with open(log, "a", encoding="utf-8") as out:
                out.write(traceback.format_exc())
        return failure_code


def check_ocr(source: str, expected_word: str) -> int:
    """Recognise the first page of ``source``; 0 if ``expected_word`` is read.

    Used by the automatic builds to check that text recognition works inside
    the packaged program, with nothing else installed.
    """
    from app.core.ocr import recognize_file_page

    text = recognize_file_page(source, 0).text
    return 0 if expected_word in text else EXIT_OCR_FAILED


class _OtherCopies(QObject):
    """Brings to the window the files another copy of the program was asked to open.

    The listening happens in a background thread and starts before the window
    exists: what arrives meanwhile waits here. The signal carries the files
    safely to the thread of the interface.
    """

    files_arrived = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._waiting: list[list[str]] | None = []

    def deliver(self, files: list[str]) -> None:
        """Called from the listening thread every time another copy starts."""
        with self._lock:
            if self._waiting is not None:
                self._waiting.append(files)
                return
        self.files_arrived.emit(files)

    def window_ready(self) -> None:
        """From now on the files go straight to the window; first, the ones waiting."""
        with self._lock:
            waiting, self._waiting = self._waiting or [], None
        for files in waiting:
            self.files_arrived.emit(files)


class _FilesFromTheSystem(QObject):
    """PDF files the Mac asks the program to open (task 7.3).

    On a Mac, a PDF opened from Finder (double click, «Abrir con», dropped on
    the icon in the Dock) does not come on the command line: macOS sends it to
    the program as an event, also when the program is already open. Each one
    goes the same way as the files of another copy (``_OtherCopies``), so the
    ones that come while the window is being built wait for it.
    """

    def __init__(self, other_copies: _OtherCopies) -> None:
        super().__init__()
        self._other_copies = other_copies

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt's name)
        if event.type() != QEvent.Type.FileOpen:
            return False
        path = event.file() or event.url().toLocalFile()
        if path:
            self._other_copies.deliver([path])
        return True


def check_print(source: str, output: str) -> int:
    """Print the first two pages of ``source`` into the PDF file ``output``; 0 if it worked.

    Used by the automatic builds to check that printing works inside the
    packaged program (no real printer is needed).
    """
    from PySide6.QtPrintSupport import QPrinter

    from app.core.document import PdfDocument, read_document_info
    from app.ui.pdf_view import PdfView
    from app.ui.print_run import PrintRun

    qt_app = QApplication.instance() or QApplication([])
    view = PdfView()
    run = printer = None
    give_up = QTimer()
    give_up.setSingleShot(True)
    give_up.timeout.connect(qt_app.quit)
    try:
        view.set_document(PdfDocument(source))
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(output)
        run = PrintRun(view, printer, list(range(min(2, view.page_count))))
        run.finished.connect(lambda failed, cancelled: qt_app.quit())
        give_up.start(AUTOCLOSE_TIMEOUT_MS)
        if not run.start():
            return EXIT_PRINT_FAILED
        qt_app.exec()
        printed_well = not run.running and not run.failed
        wanted = run.total
    finally:
        # Everything that belongs to Qt goes before the application does.
        give_up.stop()
        view.service.shutdown()
        if run is not None:
            run.cancel()
        del run, printer, give_up
        view.close()
        del view
    if not printed_well:
        return EXIT_PRINT_FAILED
    return 0 if read_document_info(output).page_count == wanted else EXIT_PRINT_FAILED


def check_scanner(output: str) -> int:
    """Scan a sheet from the glass of the first scanner and make the PDF.

    Used by the automatic builds of Linux, with the made-up scanner of SANE,
    to check that the packaged program reaches SANE, a library of the system
    (task 7.8).
    """
    import tempfile

    import pymupdf

    from app.core import scanner

    found = scanner.scanners()
    if not found:
        return EXIT_SCANNER_FAILED
    with tempfile.TemporaryDirectory() as folder:
        read: list[Path] = []
        scanner.scan(found[0].id, scanner.GLASS, scanner.DOCUMENT, 200, Path(folder), read.append)
        pages = [scanner.make_ready(path, scanner.DOCUMENT, 200) for path in read]
        scanner.write_pdf([page for page in pages if page], Path(output))
    with pymupdf.open(output) as made:
        return 0 if len(pages) == 1 and made.page_count == 1 else EXIT_SCANNER_FAILED


def check_scanner_search() -> int:
    """Look for scanners as the «Escanear» window does: from another thread,
    while the window's event loop runs; 0 if it answers (a list, maybe empty).

    Used by the automatic builds of the Mac (task 7.8): ImageCaptureCore
    answers on the main thread, through Qt's event loop.
    """
    from PySide6.QtCore import QEventLoop, QTimer

    from app.core import scanner

    qt_app = QApplication.instance() or QApplication([])
    box: dict[str, object] = {}

    def look() -> None:
        try:
            box["found"] = scanner.scanners()
        except Exception as error:  # noqa: BLE001 - said in the exit code
            box["error"] = error

    worker = threading.Thread(target=look, daemon=True)
    worker.start()
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: None if worker.is_alive() else loop.quit())
    timer.start(100)
    QTimer.singleShot(60_000, loop.quit)
    loop.exec()
    del qt_app
    found = box.get("found")
    print(f"Scanners found: {found!r} {box.get('error', '')}")
    return 0 if isinstance(found, list) else EXIT_SCANNER_FAILED


def main(argv: list[str] | None = None) -> int:
    """Start the program and return its exit code."""
    args = list(sys.argv if argv is None else argv)
    give_back_system_libraries()  # Linux: what this program opens uses its own (task 7.6)
    if CHECK_OCR_FLAG in args:
        values = args[args.index(CHECK_OCR_FLAG) + 1 :]
        if len(values) < 2:
            return EXIT_OCR_FAILED
        return _run_check(lambda: check_ocr(*values[:2]), EXIT_OCR_FAILED)
    if CHECK_SYMBOLS_FLAG in args:
        return _run_check(check_symbols, EXIT_SYMBOLS_FAILED)
    if CHECK_SPELLING_FLAG in args:
        return _run_check(check_spelling, EXIT_SPELLING_FAILED)
    if CHECK_SCANNER_SEARCH_FLAG in args:
        return _run_check(check_scanner_search, EXIT_SCANNER_FAILED)
    if CHECK_CARD_FLAG in args:
        values = args[args.index(CHECK_CARD_FLAG) + 1 :]
        if len(values) < 2:
            return EXIT_CARD_FAILED
        return _run_check(lambda: check_card_signing(*values[:2]), EXIT_CARD_FAILED)
    if CHECK_SCANNER_FLAG in args:
        values = args[args.index(CHECK_SCANNER_FLAG) + 1 :]
        if not values:
            return EXIT_SCANNER_FAILED
        return _run_check(lambda: check_scanner(values[0]), EXIT_SCANNER_FAILED)
    if CHECK_TRANSLATION_FLAG in args:
        values = args[args.index(CHECK_TRANSLATION_FLAG) + 1 :]
        if not values:
            return EXIT_TRANSLATION_FAILED
        return _run_check(lambda: check_translation(values[0]), EXIT_TRANSLATION_FAILED)
    if APPLY_FLAG in args:
        # Run by a NEW version just unpacked: take the place of the old one.
        values = [arg for arg in args[args.index(APPLY_FLAG) + 1 :] if arg != NO_START_FLAG]
        if len(values) < 2 or not values[1].lstrip("-").isdigit():
            return EXIT_UPDATE_FAILED
        start = NO_START_FLAG not in args
        new_bundle = mac_bundle()
        new_appimage = running_appimage()
        if sys.platform == "darwin" and new_bundle is not None:
            updated = apply_mac_update(new_bundle, Path(values[0]), int(values[1]), start=start)
        elif sys.platform.startswith("linux") and new_appimage is not None:
            updated = apply_appimage_update(
                new_appimage, Path(values[0]), int(values[1]), start=start
            )
        else:
            updated = apply_portable_update(
                program_dir(), Path(values[0]), int(values[1]), start=start
            )
        return 0 if updated else EXIT_UPDATE_FAILED
    if CHECK_PRINT_FLAG in args:
        values = args[args.index(CHECK_PRINT_FLAG) + 1 :]
        if len(values) < 2:
            return EXIT_PRINT_FAILED
        return _run_check(lambda: check_print(*values[:2]), EXIT_PRINT_FAILED)
    if CHECK_SIGNING_FLAG in args:
        values = args[args.index(CHECK_SIGNING_FLAG) + 1 :]
        if len(values) < 3:
            return EXIT_SIGNING_FAILED
        return _run_check(lambda: check_signing(*values[:3]), EXIT_SIGNING_FAILED)
    autoclose = AUTOCLOSE_FLAG in args
    if autoclose:
        args.remove(AUTOCLOSE_FLAG)
    tour_folder = None
    if screen_tour.FLAG in args:  # pictures of every screen, then quit
        at = args.index(screen_tour.FLAG)
        if at + 1 >= len(args):
            return screen_tour.EXIT_FAILED
        tour_folder = Path(args[at + 1])
        del args[at : at + 2]
        autoclose = True  # like it: nothing of the last time, nothing asked

    # The program was called Lector-PDF: its data folder takes the new name now,
    # before anything reads it.
    if not autoclose:
        move_old_data()

    # A file given on the command line ("Abrir con…", double click) is opened.
    files = [arg for arg in args[1:] if not arg.startswith("-")]
    # If the program is already open, its window opens the files in new tabs.
    # Which copy is the main one is decided now, before anything slow, so that
    # several copies started at once (several PDFs opened together) end in one.
    other_copies = listening = None
    if not autoclose and QApplication.instance() is None:
        other_copies = _OtherCopies()
        listening = InstanceServer(other_copies.deliver)
        if not become_main_copy(listening, files):
            return 0

    # The size of the interface must be known before the application exists.
    settings = Settings()
    interface_size = NORMAL_SIZE
    starting = QApplication.instance() is None  # not inside the tests
    if starting:
        interface_size = apply_before_start(settings, os.environ)
    qt_app = QApplication.instance() or QApplication(args)
    from_the_system = None
    if other_copies is not None:
        from_the_system = _FilesFromTheSystem(other_copies)
        qt_app.installEventFilter(from_the_system)
    qt_app.setApplicationName(APP_NAME)
    qt_app.setApplicationVersion(__version__)
    # The language too is chosen only by a program that starts (the tests stay
    # in the language they began with).
    language = wanted_language(settings, starting=True) if starting else i18n.language()
    prepare_application(qt_app, language)
    qt_app.setWindowIcon(logo_icon())

    running = hold_instance_mutex()  # the installer waits for this to disappear
    window = MainWindow(settings)
    window.interface_size = interface_size
    window.reporter.install(window)
    window.fit_the_first_time()
    window.show()

    if autoclose:
        window.show_problem_dialogs = False
    opened = False
    if not autoclose:
        window.restore_session()  # the tabs of the last time, each on its page
    for file in files:  # each one in its own tab
        opened = window.open_document(file) or opened
    if other_copies is not None:
        other_copies.files_arrived.connect(window.open_from_another_copy)
        other_copies.window_ready()  # what other copies brought while starting
    if window.pdf_view.page_count:
        window.pdf_view.setFocus()  # AvPág moves through the page from the start
    if not autoclose:
        # Changes left by a power cut or a forced close, once the window is up.
        QTimer.singleShot(0, window.offer_recovery)
    if not autoclose:
        window.warm_up()  # the next document will open without waiting
        threading.Thread(target=clean_leftovers, args=(data_dir(),), daemon=True).start()
        if sys.platform.startswith("linux"):  # the AppImage moved: its desktop entry follows
            threading.Thread(target=linux_desktop.refresh, daemon=True).start()
        window.forget_old_temporary()  # Word documents opened and attachments, a day later
        QTimer.singleShot(UPDATE_CHECK_DELAY_MS, window.updater.check)
        QTimer.singleShot(TIP_DELAY_MS, window.offer_tip)  # "¿Sabías que…?"

    if tour_folder is not None and opened:
        window.pdf_view.first_page_shown.connect(
            lambda: screen_tour.take(window, tour_folder, qt_app.exit)
        )
        QTimer.singleShot(AUTOCLOSE_TIMEOUT_MS * 3, lambda: qt_app.exit(screen_tour.EXIT_FAILED))
    elif autoclose and opened:
        window.pdf_view.first_page_shown.connect(qt_app.quit)
        QTimer.singleShot(AUTOCLOSE_TIMEOUT_MS, lambda: qt_app.exit(EXIT_PAGE_NOT_SHOWN))
    elif autoclose:
        code = EXIT_PAGE_NOT_SHOWN if files else 0
        QTimer.singleShot(0, lambda: qt_app.exit(code))
    try:
        code = qt_app.exec()
    finally:
        if listening is not None:
            listening.close()  # from now on, a new copy is the main one
        window.shutdown_documents()
        window.reporter.uninstall()
    del running
    if window.after_exit_command:
        # A new version is ready: it is installed now that everything is closed.
        with contextlib.suppress(OSError):
            subprocess.Popen(  # noqa: S603 (the installer or the new version, checked)
                window.after_exit_command, env=relaunch_environment(os.environ)
            )
    elif window.restart_wanted:
        relaunch()  # everything is saved and the helpers are stopped
    return code


if __name__ == "__main__":
    sys.exit(main())
