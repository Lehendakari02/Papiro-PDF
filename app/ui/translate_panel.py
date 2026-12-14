"""The «Traducir» panel: the translation of the page, or of what is selected,
beside the document (task R.11). The document never changes.

The translation is made inside the computer (``app.core.translation``); the
languages are downloaded once, only when the person asks for them.
"""

import contextlib
import threading
import time
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core import compress, i18n, translation
from app.core.settings import Settings
from app.ui import icons

FOLLOW_PAUSE_MS = 600  # after turning a page, wait a moment before translating it
KEPT_TRANSLATIONS = 60  # pages kept translated, to go back to them at once
FORGET_AFTER_MS = 5 * 60 * 1000  # closed this long: the models leave the memory
PANEL_WIDTH = 380

PAGE, SELECTION = "page", "selection"


def language_name(code: str) -> str:
    return i18n.tr(translation.LANGUAGES[code]) if code in translation.LANGUAGES else code


class _Bridge(QObject):
    """Carries what the threads say to the window (Qt sends it safely)."""

    progress = Signal(int, int, int)  # job, done, total
    finished = Signal(int, str, str)  # job, translation, error ("" if none; "cancelled")
    download_progress = Signal(int, int)  # bytes received, bytes in total
    download_finished = Signal(str)  # error ("" if all went well; "cancelled")


class TranslatePanel(QFrame):
    """Translate the page being read or the text selected, beside the document."""

    closed = Signal()
    recognise_wanted = Signal()  # a scanned page: «Reconocer texto» first

    def __init__(
        self,
        settings: Settings,
        folder: Path,
        parent: QWidget | None = None,
        translator: translation.Translator | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("translatePanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(300)
        self.settings = settings
        self.folder = Path(folder)
        self.translator = translator or translation.Translator(self.folder)
        self.view = None
        self.what = PAGE
        self.source_text = ""  # the text of the last page or selection asked for
        self.result = ""  # the translation shown
        self.last_error = ""
        self._text_request: int | None = None
        self._asked: tuple | None = None  # (what, page) of the text asked for
        self._job = 0
        self._cancel = threading.Event()
        self._download_cancel = threading.Event()
        self._downloading = False
        self._busy = False
        self._done: OrderedDict[tuple, str] = OrderedDict()
        # The language found in each document (by its view), for a few words
        # selected that are too short to tell by themselves.
        self._found_language: dict[int, str] = {}
        self._detect_request: int | None = None
        # Tests replace this to download without the Internet.
        self.download_model = translation.download
        self._bridge = _Bridge(self)
        self._bridge.progress.connect(self._progress)
        self._bridge.finished.connect(self._finished)
        self._bridge.download_progress.connect(self._download_progress)
        self._bridge.download_finished.connect(self._download_finished)

        title = QLabel(self.tr("Traducir"))
        title.setObjectName("panelTitle")
        self.close_button = QToolButton()
        self.close_button.setObjectName("iconButton")
        self.close_button.setIcon(icons.icon("close"))
        self.close_button.setIconSize(QSize(20, 20))
        self.close_button.setMinimumSize(36, 36)
        self.close_button.setAccessibleName(self.tr("Cerrar"))
        self.close_button.setToolTip(self.tr("Cerrar la traducción (Esc)"))

        self.source_box = QComboBox()
        self.source_box.setAccessibleName(self.tr("Idioma del documento"))
        self.source_box.setToolTip(self.tr("El idioma en que está escrito el texto"))
        self.source_box.addItem(self.tr("Detectar el idioma"), "")
        for code in translation.LANGUAGES:
            self.source_box.addItem(language_name(code), code)
        self.target_box = QComboBox()
        self.target_box.setAccessibleName(self.tr("Traducir al idioma"))
        self.target_box.setToolTip(self.tr("El idioma al que se traduce"))
        for code in translation.LANGUAGES:
            self.target_box.addItem(language_name(code), code)
        self._select(self.source_box, settings.get(translation.SOURCE_SETTING, "") or "")
        target = settings.get(translation.TARGET_SETTING, "") or translation.default_target(
            i18n.language()
        )
        self._select(self.target_box, target)

        self.page_button = QPushButton(self.tr("Esta página"))
        self.page_button.setCheckable(True)
        self.page_button.setToolTip(self.tr("Traducir la página que estás leyendo"))
        self.selection_button = QPushButton(self.tr("Lo seleccionado"))
        self.selection_button.setCheckable(True)
        self.selection_button.setToolTip(
            self.tr("Traducir el texto que has seleccionado con el ratón")
        )
        self.page_button.setChecked(True)
        self.follow_box = QCheckBox(self.tr("Traducir cada página al pasar"))
        self.follow_box.setToolTip(
            self.tr("Al cambiar de página, se traduce la nueva sin pulsar nada")
        )
        self.follow_box.setChecked(bool(settings.get(translation.FOLLOW_SETTING, True)))

        self.status = QLabel()
        self.status.setObjectName("translateStatus")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(8)
        self.progress.hide()
        self.stop_button = QPushButton(self.tr("Detener"))
        self.stop_button.hide()
        self.download_button = QPushButton()
        self.download_button.setObjectName("primaryButton")
        self.download_button.hide()
        self.recognise_button = QPushButton(self.tr("Reconocer texto"))
        self.recognise_button.setToolTip(
            self.tr("Leer el texto de las páginas escaneadas para poder traducirlo")
        )
        self.recognise_button.hide()

        self.text = QTextBrowser()
        self.text.setObjectName("translationText")
        self.text.setAccessibleName(self.tr("Traducción"))
        self.text.setOpenLinks(False)
        font = QFont(self.text.font())
        font.setPointSizeF(max(font.pointSizeF(), 10.0) * 1.1)
        self.text.setFont(font)
        self.copy_button = QPushButton(self.tr("Copiar la traducción"))
        self.copy_button.setEnabled(False)
        self.again_button = QPushButton(self.tr("Traducir de nuevo"))
        self.again_button.setToolTip(self.tr("Volver a traducir con los idiomas elegidos"))
        note = QLabel(
            self.tr(
                "Se traduce en tu ordenador: el texto no sale de él. Es una traducción "
                "automática: para algo importante, revísala."
            )
        )
        note.setObjectName("panelNote")
        note.setWordWrap(True)

        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.close_button)
        languages = QHBoxLayout()
        languages.addWidget(QLabel(self.tr("De:")))
        languages.addWidget(self.source_box, 1)
        languages.addWidget(QLabel(self.tr("A:")))
        languages.addWidget(self.target_box, 1)
        what = QHBoxLayout()
        what.addWidget(self.page_button, 1)
        what.addWidget(self.selection_button, 1)
        working = QHBoxLayout()
        working.addWidget(self.progress, 1)
        working.addWidget(self.stop_button)
        buttons = QHBoxLayout()
        buttons.addWidget(self.copy_button, 1)
        buttons.addWidget(self.again_button, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 12, 8)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addLayout(languages)
        layout.addLayout(what)
        layout.addWidget(self.follow_box)
        layout.addWidget(self.status)
        layout.addLayout(working)
        layout.addWidget(self.download_button)
        layout.addWidget(self.recognise_button)
        layout.addWidget(self.text, 1)
        layout.addLayout(buttons)
        layout.addWidget(note)

        self._follow_timer = QTimer(self)
        self._follow_timer.setSingleShot(True)
        self._follow_timer.setInterval(FOLLOW_PAUSE_MS)
        self._follow_timer.timeout.connect(self._follow_page)
        self._selection_timer = QTimer(self)
        self._selection_timer.setSingleShot(True)
        self._selection_timer.setInterval(FOLLOW_PAUSE_MS)
        self._selection_timer.timeout.connect(self._selection_settled)
        self._forget_timer = QTimer(self)
        self._forget_timer.setSingleShot(True)
        self._forget_timer.setInterval(FORGET_AFTER_MS)
        self._forget_timer.timeout.connect(self._forget_models)

        self.close_button.clicked.connect(self.close_panel)
        self.page_button.clicked.connect(lambda: self.translate_page())
        self.selection_button.clicked.connect(lambda: self.translate_selection())
        self.follow_box.toggled.connect(self._follow_toggled)
        self.source_box.currentIndexChanged.connect(self._languages_changed)
        self.target_box.currentIndexChanged.connect(self._languages_changed)
        self.stop_button.clicked.connect(self.stop)
        self.download_button.clicked.connect(self.download_needed)
        self.recognise_button.clicked.connect(self.recognise_wanted)
        self.copy_button.clicked.connect(self.copy_translation)
        self.again_button.clicked.connect(self.translate_again)
        shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.close_panel)
        translation.tidy_downloads(self.folder)

    # ---- the document it works on ----------------------------------------

    def set_view(self, view) -> None:
        """Work on the document of this view (the one in front)."""
        if view is self.view:
            return
        if self.view is not None:
            for signal, slot in self._view_links():
                with contextlib.suppress(RuntimeError, TypeError):
                    signal.disconnect(slot)
        self.view = view
        self._text_request = None
        if view is not None:
            for signal, slot in self._view_links():
                signal.connect(slot)
            if self.isVisible() and self.what == PAGE:
                self.translate_page()

    def _view_links(self):
        view = self.view
        return (
            (view.page_changed, self._page_changed),
            (view.text_given, self._text_given),
            (view.selection_changed, self._selection_changed),
        )

    # ---- what the person asks for ----------------------------------------

    @property
    def source(self) -> str:
        return self.source_box.currentData() or ""

    @property
    def target(self) -> str:
        return self.target_box.currentData() or "es"

    def open_panel(self, what: str | None = None) -> None:
        """Show the panel and translate the page (or what is selected)."""
        self._forget_timer.stop()
        self.show()
        if what is None:
            has_selection = self.view is not None and self.view.has_selection
            what = SELECTION if has_selection else PAGE
        if what == SELECTION:
            self.translate_selection()
        else:
            self.translate_page()

    def close_panel(self) -> None:
        self.stop()
        self._follow_timer.stop()
        self.hide()
        self._forget_timer.start()
        self.closed.emit()

    def translate_page(self) -> None:
        self._set_what(PAGE)
        view = self.view
        if view is None or not view.page_count:
            self._say(self.tr("Abre primero un documento."))
            return
        page = view.current_page
        self._asked = (PAGE, page)
        self._text_request = view.request_page_text(page)
        self._say(self.tr("Leyendo la página {0}…").format(page + 1))

    def translate_selection(self) -> None:
        self._set_what(SELECTION)
        view = self.view
        request = view.request_selected_text() if view is not None else None
        if request is None:
            self._show_result("")
            self._say(
                self.tr("Selecciona con el ratón el texto que quieres traducir y pulsa aquí.")
            )
            return
        self._asked = (SELECTION, None)
        self._text_request = request

    def text_recognised(self, view) -> None:
        """«Reconocer texto» has given text to the pages of ``view``: the page
        that said it had none is translated now, without asking again."""
        if view is self.view and self.isVisible() and self.what == PAGE:
            self.translate_page()

    def translate_again(self) -> None:
        self._done.clear()
        if self.what == SELECTION and self.source_text:
            self._translate(self.source_text)
        else:
            self.translate_page()

    def stop(self) -> None:
        self._cancel.set()
        self._text_request = None
        if self._downloading:
            self._download_cancel.set()

    def copy_translation(self) -> None:
        if self.result:
            QGuiApplication.clipboard().setText(self.result)
            self._say(self.tr("Traducción copiada."))

    def _set_what(self, what: str) -> None:
        self.what = what
        self.page_button.setChecked(what == PAGE)
        self.selection_button.setChecked(what == SELECTION)

    def _select(self, box: QComboBox, code: str) -> None:
        index = box.findData(code)
        if index >= 0:
            box.setCurrentIndex(index)

    def _follow_toggled(self, on: bool) -> None:
        self.settings.set(translation.FOLLOW_SETTING, bool(on))
        if on and self.isVisible() and self.what == PAGE:
            self.translate_page()

    def _languages_changed(self, _index: int) -> None:
        self.settings.set(translation.SOURCE_SETTING, self.source)
        self.settings.set(translation.TARGET_SETTING, self.target)
        if self.isVisible() and self.source_text:
            self._translate(self.source_text)

    def _page_changed(self, _page: int, _count: int) -> None:
        if self.isVisible() and self.what == PAGE and self.follow_box.isChecked():
            self._follow_timer.start()

    def _follow_page(self) -> None:
        if self.isVisible() and self.what == PAGE:
            self.translate_page()

    def _selection_changed(self, has: bool) -> None:
        if has and self.isVisible() and self.what == SELECTION:
            # A new selection while translating selections: translate it once
            # the mouse has stopped.
            self._selection_timer.start()

    def _selection_settled(self) -> None:
        view = self.view
        if view is None or not view.has_selection or self.what != SELECTION:
            return
        if getattr(view, "_selecting", False):
            self._selection_timer.start()  # still dragging
            return
        self.translate_selection()

    # ---- the text arrives ------------------------------------------------

    def _text_given(self, request: int, text: str) -> None:
        if request == self._detect_request:
            self._detect_request = None
            found = translation.detect_language(text)
            if found is not None:
                self._found_language[id(self.view)] = found
            if self.source_text:
                self._translate(self.source_text, may_look=False)
            return
        if request != self._text_request:
            return
        self._text_request = None
        self.source_text = text
        if not translation.has_words(text):
            self._show_result("")
            if self.what == PAGE:
                self._say(
                    self.tr(
                        "Esta página no tiene texto que se pueda leer: parece escaneada. "
                        "Reconoce el texto primero y después se podrá traducir."
                    )
                )
                self.recognise_button.show()
            else:
                self._say(self.tr("Lo seleccionado no tiene texto que traducir."))
            return
        self._translate(text)

    def _drop_running(self) -> None:
        """A translation still running is not wanted any more."""
        self._cancel.set()
        if self._busy:
            self._job += 1  # what it says when it ends is not listened to
            self._busy = False
            self._working(False)

    def _translate(self, text: str, may_look: bool = True) -> None:
        self._drop_running()
        self.recognise_button.hide()
        self.download_button.hide()
        source = self.source or translation.detect_language(text)
        if source is not None and not self.source and self.view is not None:
            self._found_language[id(self.view)] = source
        if source is None and self.view is not None:
            source = self._found_language.get(id(self.view))
            if source is None and may_look and self.view.page_count:
                # A few words: the language of the page they are on tells.
                self._detect_request = self.view.request_page_text(self.view.current_page)
                self._say(self.tr("Buscando el idioma del documento…"))
                return
        if source is None:
            self._show_result("")
            self._say(self.tr("No se reconoce el idioma del texto. Elígelo en «De»."))
            return
        target = self.target
        if source == target:
            self._show_result(text)
            self._say(
                self.tr("El texto ya está en este idioma: {0}.").format(language_name(target))
            )
            return
        models = translation.route(source, target)
        if models is None:
            self._show_result("")
            self._say(
                self.tr("No se puede traducir: {0} → {1}.").format(
                    language_name(source), language_name(target)
                )
            )
            return
        key = (self._key_of_text(), source, target, hash(text))
        kept = self._done.get(key)
        if kept is not None:
            self._done.move_to_end(key)
            self._show_result(kept)
            self._say(self._done_message(source, target))
            return
        missing = translation.missing_models(self.folder, models)
        if missing:
            self._offer_download(source, target, missing)
            return
        self._start(text, source, target, key)

    def _key_of_text(self) -> object:
        what, page = self._asked or (self.what, None)
        return (id(self.view), what, page)

    def _done_message(self, source: str, target: str) -> str:
        detected = "" if self.source else " " + self.tr("(detectado)")
        if self.what == PAGE and self._asked and self._asked[1] is not None:
            return self.tr("Página {0}: {1}{2} → {3}.").format(
                self._asked[1] + 1,
                language_name(source),
                detected,
                language_name(target),
            )
        return self.tr("{0}{1} → {2}.").format(
            language_name(source), detected, language_name(target)
        )

    # ---- translating in the background -----------------------------------

    def _start(self, text: str, source: str, target: str, key: tuple) -> None:
        self._job += 1
        job = self._job
        self._cancel = cancel = threading.Event()
        self._busy = True
        self._working(True)
        self.progress.setRange(0, 0)
        self._say(
            self.tr("Traduciendo: {0} → {1}…").format(language_name(source), language_name(target))
        )
        self._running = (job, key, source, target)
        bridge = self._bridge
        translator = self.translator

        def work() -> None:
            try:
                result = translator.translate(
                    text,
                    source,
                    target,
                    progress=lambda done, total: bridge.progress.emit(job, done, total),
                    cancelled=cancel.is_set,
                )
            except translation.TranslationCancelled:
                bridge.finished.emit(job, "", "cancelled")
            except Exception as error:  # noqa: BLE001 - shown, the window goes on
                bridge.finished.emit(job, "", str(error) or type(error).__name__)
            else:
                bridge.finished.emit(job, result, "")

        threading.Thread(target=work, daemon=True, name="traducir").start()

    def _progress(self, job: int, done: int, total: int) -> None:
        if job != self._job or self._downloading:
            return
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)

    def _finished(self, job: int, result: str, error: str) -> None:
        if job != self._job:
            return
        self._busy = False
        self._working(False)
        _job, key, source, target = self._running
        if error == "cancelled":
            self._say(self.tr("Traducción detenida."))
            return
        if error:
            self.last_error = error
            self._show_result("")
            self._say(
                self.tr(
                    "No se ha podido traducir. Prueba a descargar otra vez el idioma "
                    "en Ajustes → General → Traducir."
                )
            )
            return
        self._done[key] = result
        while len(self._done) > KEPT_TRANSLATIONS:
            self._done.popitem(last=False)
        self._show_result(result)
        self._say(self._done_message(source, target))

    def _working(self, on: bool) -> None:
        self.progress.setVisible(on)
        self.stop_button.setVisible(on)

    @property
    def busy(self) -> bool:
        """Translating or downloading right now."""
        return self._busy or self._downloading or self._text_request is not None

    # ---- downloading a language ------------------------------------------

    def _offer_download(self, source: str, target: str, missing: list) -> None:
        self._show_result("")
        self._pending_download = list(missing)
        if not all(translation.is_published(model) for model in missing):
            self._say(self.tr("Este idioma todavía no se puede descargar."))
            return
        size = compress.size_text(translation.download_size(missing))
        self._say(
            self.tr(
                "Para traducir {0} → {1} hay que descargarlo una sola vez "
                "({2}). Después se traduce sin internet y el texto nunca sale de tu ordenador."
            ).format(language_name(source), language_name(target), size)
        )
        self.download_button.setText(self.tr("Descargar ({0})").format(size))
        self.download_button.show()

    def download_needed(self) -> None:
        missing = list(getattr(self, "_pending_download", []))
        if not missing or self._downloading:
            return
        self.download_button.hide()
        self._downloading = True
        self._download_cancel = cancel = threading.Event()
        self._working(True)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self._say(self.tr("Descargando el idioma…"))
        bridge = self._bridge
        folder, download = self.folder, self.download_model
        total = translation.download_size(missing) or 1
        self._download_started = time.monotonic()

        def work() -> None:
            received_before = 0
            try:
                for model in missing:

                    def tell(received: int, _size: int, before=received_before) -> None:
                        bridge.download_progress.emit(before + received, total)

                    download(folder, model, tell, cancel.is_set)
                    received_before += model.size
            except translation.TranslationCancelled:
                bridge.download_finished.emit("cancelled")
            except Exception as error:  # noqa: BLE001 - shown, the window goes on
                bridge.download_finished.emit(str(error) or type(error).__name__)
            else:
                bridge.download_finished.emit("")

        threading.Thread(target=work, daemon=True, name="descargar idioma").start()

    def _download_progress(self, received: int, total: int) -> None:
        self.progress.setValue(min(100, round(100 * received / max(1, total))))
        self._say(
            self.tr("Descargando el idioma… {0} de {1}").format(
                compress.size_text(received), compress.size_text(total)
            )
        )

    def _download_finished(self, error: str) -> None:
        self._downloading = False
        self._working(False)
        if error == "cancelled":
            self._say(self.tr("Descarga detenida."))
            self.download_button.show()
            return
        if error:
            self.last_error = error
            self._say(
                self.tr(
                    "No se ha podido descargar el idioma. Comprueba la conexión a internet "
                    "y vuelve a intentarlo."
                )
            )
            self.download_button.show()
            return
        self._pending_download = []
        if self.source_text:
            self._translate(self.source_text)

    def _forget_models(self) -> None:
        if not self.isVisible() and not self.busy:
            self.translator.forget()

    # ---- showing ---------------------------------------------------------

    def _show_result(self, text: str) -> None:
        self.result = text
        self.text.setPlainText("\n\n".join(p for p in text.split("\n") if p.strip()))
        self.copy_button.setEnabled(bool(text))

    def _say(self, message: str) -> None:
        self.status.setText(message)
        self.status.setAccessibleDescription(message)
