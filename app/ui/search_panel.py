"""The search panel: type a word and see every place where it appears."""

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core import replace_text
from app.core.search import SearchHit, SearchOptions, prepare_query
from app.ui import icons
from app.ui.item_delegates import SearchHitDelegate, page_range
from app.ui.pdf_view import PdfView

CONTEXT_BEFORE = 30  # letters shown before the result in the list
MANY_PLACES = 300  # replacing more than these takes minutes: it is said before
TYPING_PAUSE_MS = 250  # wait until the person stops typing before searching


class SearchPanel(QWidget):
    """Search box, options and the list of results of one document view."""

    closed = Signal()

    def __init__(self, view: PdfView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("searchPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.view = view
        self.hits: list[SearchHit] = []
        self.current = -1
        self._search_id = 0
        self._searching = False
        self._too_many = False
        self._start_page = 0
        self._closed = False  # with Esc or its button, until it is wanted again
        self._still = False  # what is found is marked, and the page stays where it is

        title = QLabel(self.tr("Buscar"))
        title.setObjectName("panelTitle")

        self.box = QLineEdit()
        self.box.setPlaceholderText(self.tr("Buscar en el documento"))
        self.box.setAccessibleName(self.tr("Texto que buscar"))
        self.box.setClearButtonEnabled(True)
        self.box.setMinimumHeight(40)
        self.box.addAction(
            icons.icon("search", icons.MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.box.setToolTip(
            self.tr(
                "No hace falta poner tildes ni mayúsculas. "
                "Intro o flecha abajo: siguiente resultado. Flecha arriba: el anterior."
            )
        )

        self.whole_word = QCheckBox(self.tr("Palabra completa"))
        self.whole_word.setToolTip(self.tr("«casa» no encuentra «casas»"))
        self.exact = QCheckBox(self.tr("Coincidencia exacta"))
        self.exact.setToolTip(self.tr("Tiene en cuenta las tildes y las mayúsculas"))
        self.approximate = QCheckBox(self.tr("Aproximada, para escaneados"))
        self.approximate.setToolTip(
            self.tr(
                "Encuentra también palabras mal reconocidas en un escaneado: «1» por «l», "
                "«0» por «o», «rn» por «m», «n» por «ñ» o una palabra partida por un espacio"
            )
        )

        self.previous_button = self._icon_button(
            "previous",
            self.tr("Anterior"),
            self.tr("Resultado anterior (flecha arriba o Mayús+Intro)"),
        )
        self.next_button = self._icon_button(
            "next", self.tr("Siguiente"), self.tr("Resultado siguiente (flecha abajo o Intro)")
        )
        self.close_button = self._icon_button(
            "close", self.tr("Cerrar"), self.tr("Cerrar la búsqueda (Esc)")
        )

        self.status = QLabel()
        self.status.setObjectName("searchStatus")
        self.status.setWordWrap(True)
        self.results = QListWidget()
        self.results.setAccessibleName(self.tr("Resultados de la búsqueda"))
        self.results.setUniformItemSizes(True)
        self.results.setMouseTracking(True)
        self.results.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        delegate = SearchHitDelegate(self._hit_of_row, CONTEXT_BEFORE, self.results)
        delegate.page_label = self.tr("Pág. {0}")
        self.results.setItemDelegate(delegate)

        # «Reemplazar» (task H.5): folded until it is wanted.
        self.many_answer: bool | None = None  # for the tests: go on, without asking
        self._replacing: SearchHit | bool | None = None  # what is being replaced (True: all)
        self._after: SearchHit | None = None  # the search goes on after this place
        self.replace_button = QToolButton()
        self.replace_button.setObjectName("foldButton")
        self.replace_button.setText(self.tr("Reemplazar por otro texto"))
        self.replace_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.replace_button.setArrowType(Qt.ArrowType.RightArrow)
        self.replace_button.setCheckable(True)
        self.replace_button.setAutoRaise(True)
        self.replace_button.toggled.connect(self._replace_shown)
        self.replace_box = QLineEdit()
        self.replace_box.setPlaceholderText(self.tr("Reemplazar por…"))
        self.replace_box.setAccessibleName(self.tr("Texto nuevo"))
        self.replace_box.setToolTip(self.tr("Vacío: se quita lo que encuentra"))
        self.replace_box.setClearButtonEnabled(True)
        self.replace_box.setMinimumHeight(40)
        self.replace_box.returnPressed.connect(self.replace_one)
        self.replace_one_button = QPushButton(self.tr("Reemplazar"))
        self.replace_one_button.setToolTip(
            self.tr("Cambia el resultado marcado y pasa al siguiente (Intro)")
        )
        self.replace_one_button.clicked.connect(self.replace_one)
        self.replace_all_button = QPushButton(self.tr("Reemplazar todo"))
        self.replace_all_button.setToolTip(
            self.tr("Cambia todos los sitios del documento. Deshacer los devuelve de una vez.")
        )
        self.replace_all_button.clicked.connect(self.replace_all)
        self.outcome = QLabel()
        self.outcome.setObjectName("dialogNote")
        self.outcome.setWordWrap(True)
        self.outcome.hide()
        self.replace_part = QWidget()
        both = QHBoxLayout()
        both.addWidget(self.replace_one_button)
        both.addWidget(self.replace_all_button)
        both.addStretch(1)
        inside = QVBoxLayout(self.replace_part)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addWidget(self.replace_box)
        inside.addLayout(both)
        inside.addWidget(self.outcome)
        self.replace_part.hide()

        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.close_button)
        navigation = QHBoxLayout()
        navigation.addWidget(self.status, 1)
        navigation.addWidget(self.previous_button)
        navigation.addWidget(self.next_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 12, 8)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(self.box)
        layout.addWidget(self.whole_word)
        layout.addWidget(self.exact)
        layout.addWidget(self.approximate)
        layout.addWidget(self.replace_button)
        layout.addWidget(self.replace_part)
        layout.addLayout(navigation)
        layout.addWidget(self.results, 1)

        self._pause = QTimer(self)
        self._pause.setSingleShot(True)
        self._pause.setInterval(TYPING_PAUSE_MS)
        self._pause.timeout.connect(lambda: self.search_now())

        self.box.textChanged.connect(lambda _text: self._pause.start())
        self.box.returnPressed.connect(self.enter_pressed)
        self.whole_word.toggled.connect(lambda _on: self.search_now())
        self.exact.toggled.connect(lambda _on: self.search_now())
        self.approximate.toggled.connect(self._approximate_toggled)
        self.next_button.clicked.connect(self.go_next)
        self.previous_button.clicked.connect(self.go_previous)
        self.close_button.clicked.connect(self.close_search)
        self.results.currentRowChanged.connect(self._row_chosen)
        for keys, action in (
            (Qt.Key.Key_Escape, self.close_search),
            (Qt.KeyboardModifier.ShiftModifier | Qt.Key.Key_Return, self.go_previous),
            (Qt.KeyboardModifier.ShiftModifier | Qt.Key.Key_Enter, self.go_previous),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)

        self.box.installEventFilter(self)
        view.search_hits.connect(self._hits_arrived)
        view.search_finished.connect(self._finished)
        view.text_corrected.connect(self._replaced)
        view.edit_failed.connect(self._replace_failed)
        view.pages_reshaped.connect(self.pages_changed)  # the pages have other numbers
        self._update_status()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        """While typing, the up and down arrows walk through the results.

        Left and right are not used for this: they move through the letters
        of the word being typed.
        """
        if watched is self.box and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Down:
                self.go_next()
                return True
            if event.key() == Qt.Key.Key_Up:
                self.go_previous()
                return True
        return super().eventFilter(watched, event)

    def _icon_button(self, icon_name: str, name: str, tip: str) -> QToolButton:
        """A small button with only a drawing; its name is kept for screen readers."""
        button = QToolButton()
        button.setObjectName("iconButton")
        button.setIcon(icons.icon(icon_name))
        button.setIconSize(QSize(20, 20))
        button.setMinimumSize(36, 36)
        button.setAccessibleName(name)
        button.setToolTip(tip)
        return button

    def _hit_of_row(self, row: int) -> SearchHit | None:
        return self.hits[row] if 0 <= row < len(self.hits) else None

    # ---- actions --------------------------------------------------------

    def start(self) -> None:
        """Called when the panel is opened: ready to type."""
        self._again()
        self.box.setFocus()
        self.box.selectAll()

    def options(self) -> SearchOptions:
        return SearchOptions(
            whole_word=self.whole_word.isChecked(),
            exact=self.exact.isChecked(),
            approximate=self.approximate.isChecked(),
        )

    def _approximate_toggled(self, on: bool) -> None:
        # An approximate search is neither exact nor by whole words.
        self.whole_word.setEnabled(not on)
        self.exact.setEnabled(not on)
        # What is found that way may be another word: not to be written over.
        self.replace_button.setEnabled(not on)
        if on:
            self.replace_button.setChecked(False)
        self.search_now()

    def _again(self) -> None:
        """Opened after it was closed: what it had found is marked again."""
        if self._closed and self.box.text():
            self.search_now(still=True)

    def search_now(self, still: bool = False) -> None:
        """Search what is in the box, without waiting for the typing pause.
        ``still``: the page being read stays where it is."""
        self._pause.stop()
        self._closed, self._still = False, still
        self.hits = []
        self.current = -1
        self._too_many = False
        if self._after is None:
            self.outcome.hide()  # it was about another search
        self.results.clear()
        self.view.set_search_marks([])
        self._start_page = max(self.view.current_page, 0)
        if self._after is not None:
            self._start_page = self._after.page
        if prepare_query(self.box.text(), self.options()) and self.view.page_count:
            self._searching = True
            self._search_id = self.view.service.search(self.box.text(), self.options())
        else:
            self._searching = False
            self.view.service.cancel_search()
        self._update_status()

    def close_search(self) -> None:
        self._pause.stop()
        self.view.service.cancel_search()
        self._searching = False
        self._closed = True
        self.view.set_search_marks([])
        self.closed.emit()

    def forget(self) -> None:
        """Nothing is looked for any more (the marks of another panel come)."""
        self.box.clear()
        self.search_now()

    def document_changed(self) -> None:
        """Another document was opened: the old results mean nothing now."""
        if self.box.text():
            self.search_now()

    def pages_changed(self) -> None:
        """The pages have other numbers, or another shape. What is looked for
        is found again without moving the page; closed, it stays closed."""
        if self._closed:
            self.hits, self.current = [], -1
            self.results.clear()
            self._update_status()
        elif self.box.text():
            self.search_now(still=True)

    def go_next(self) -> None:
        self._go(1)

    def go_previous(self) -> None:
        self._go(-1)

    def _go(self, step: int) -> None:
        if self.hits and self._still:
            self._still = False  # the one that is marked has not been seen yet
            self._select(max(self.current, 0))
        elif self.hits:
            self._select((self.current + step) % len(self.hits))

    def enter_pressed(self) -> None:
        if self._pause.isActive():
            self.search_now()  # Enter right after typing: search at once
        else:
            self.go_next()

    # ---- replacing ------------------------------------------------------

    def start_replacing(self) -> None:
        """«Buscar y reemplazar»: ready to type what to look for, or what to
        put if that is known."""
        self._again()
        self.approximate.setChecked(False)
        self.replace_button.setChecked(True)
        box = self.replace_box if self.box.text() else self.box
        box.setFocus()
        box.selectAll()

    def _replace_shown(self, shown: bool) -> None:
        self.replace_button.setArrowType(
            Qt.ArrowType.DownArrow if shown else Qt.ArrowType.RightArrow
        )
        self.replace_part.setVisible(shown)
        if shown:
            (self.replace_box if self.box.text() else self.box).setFocus()

    def replace_one(self) -> bool:
        """Change the result in front, and go on to the next one."""
        if self._pause.isActive():
            self.search_now()  # what is found belongs to another text
            return False
        if self._replacing is not None or not 0 <= self.current < len(self.hits):
            return False
        return self._replace(self.hits[self.current])

    def replace_all(self) -> bool:
        if self._pause.isActive():
            self.search_now()
            return False
        if self._replacing is not None or self._searching or not self.hits:
            return False
        if len(self.hits) > MANY_PLACES and not self._many_wanted():
            return False
        return self._replace(None)

    def _many_wanted(self) -> bool:
        if self.many_answer is not None:
            return self.many_answer
        answer = QMessageBox.question(
            self,
            self.tr("Reemplazar todo"),
            self.tr(
                "Son muchos sitios (más de {0}): puede tardar unos minutos, y mientras tanto "
                "las páginas no se mueven. ¿Seguir?"
            ).format(MANY_PLACES),
        )
        return answer == QMessageBox.StandardButton.Yes

    def _replace(self, hit: SearchHit | None) -> bool:
        self._replacing = hit if hit is not None else True
        done = self.view.replace_text(self.box.text(), self.replace_box.text(), self.options(), hit)
        if not done:
            self._replacing = None
        else:
            self._say(self.tr("Reemplazando…"))
        self._update_status()
        return done

    def _say(self, text: str) -> None:
        self.outcome.setText(text)
        self.outcome.setVisible(bool(text))

    def _replaced(self, order: object) -> None:
        if self._replacing is None or not isinstance(order, replace_text.ReplaceText):
            return
        one = self._replacing if isinstance(self._replacing, SearchHit) else None
        self._replacing = None
        self._say("" if one is not None else self.what_was_done(order))
        self._after = one or SearchHit(0, ((0.0, 0.0, 0.0, 0.0),), "", "", "")
        self.search_now()

    def _replace_failed(self, _details: str) -> None:
        if self._replacing is not None:  # the window says why
            self._replacing = None
            self._say("")
            self._update_status()

    def what_was_done(self, order: replace_text.ReplaceText) -> str:
        """How many places, and which ones stay as they were."""
        said = (
            self.tr("1 sitio cambiado.")
            if order.done == 1
            else self.tr("{0} sitios cambiados.").format(order.done)
        )
        for why, count, pages in replace_text.missed_by_reason(order.missed):
            where = ", ".join(str(page + 1) for page in pages[:8]) + ("…" if pages[8:] else "")
            said += "\n" + self.tr("Sin cambiar: {0} (página {1}). {2}").format(
                count, where, replace_text.reason_said(why)
            )
        return said

    def _comes_now(self, hit: SearchHit) -> bool:
        """Whether the search goes on with that result: the first from the page
        being read, or the first after the place that was replaced."""
        after = self._after
        if hit.page != self._start_page or after is None:
            return hit.page >= self._start_page
        (x0, y0, _x1, y1), there = hit.rects[0], after.rects[0]
        below = (y0 + y1) / 2 > there[3]
        beside = y1 > there[1] and x0 > there[0] + 1  # not the new text itself
        return below or beside

    # ---- results --------------------------------------------------------

    def _hits_arrived(self, search_id: int, hits: list[SearchHit]) -> None:
        if search_id != self._search_id or not self._searching:
            return
        first_new = len(self.hits)
        self.hits.extend(hits)
        self.results.addItems([self._describe(hit) for hit in hits])
        self.view.add_search_marks(hits)
        if self.current == -1:
            # Begin with the first result from the page being read onwards.
            for index in range(first_new, len(self.hits)):
                if self._comes_now(self.hits[index]):
                    self._select(index)
                    break
        self._update_status()

    def _finished(self, search_id: int, too_many: bool) -> None:
        if search_id != self._search_id:
            return
        self._searching = False
        self._after = None
        self._too_many = too_many
        if self.current == -1 and self.hits:
            self._select(0)
        self._update_status()

    def _describe(self, hit: SearchHit) -> str:
        before = hit.before
        if len(before) > CONTEXT_BEFORE:
            # Shorten at a space, so the line does not begin in the middle of a word.
            before = before[-CONTEXT_BEFORE:].partition(" ")[2]
        return self.tr("Pág. {0}:  {1}[{2}]{3}").format(
            page_range(hit), before, hit.match, hit.after
        )

    def _row_chosen(self, row: int) -> None:
        if 0 <= row < len(self.hits) and row != self.current:
            self._still = False
            self._select(row)

    def _select(self, index: int) -> None:
        self.current = index
        self.results.setCurrentRow(index)
        self.view.show_search_hit(self.hits[index], move=not self._still)
        self._update_status()

    def _update_status(self) -> None:
        has_hits = bool(self.hits)
        self.next_button.setEnabled(has_hits)
        self.previous_button.setEnabled(has_hits)
        free = has_hits and self._replacing is None
        self.replace_one_button.setEnabled(free)
        self.replace_all_button.setEnabled(free and not self._searching)
        if not prepare_query(self.box.text(), self.options()):
            text = ""
        elif not has_hits:
            text = self.tr("Buscando…") if self._searching else self.tr("Sin resultados")
            scanned = self.view.scanned_pages or self.view.recognised_pages
            if not self._searching and scanned and not self.approximate.isChecked():
                text += self.tr(
                    ". En un escaneado, prueba la búsqueda aproximada: encuentra palabras "
                    "mal reconocidas."
                )
        else:
            text = self.tr("Resultado {0} de {1}").format(max(self.current, 0) + 1, len(self.hits))
            if self._searching:
                text += self.tr(" (buscando…)")
            elif self._too_many:
                text += self.tr(". Hay más: se muestran solo los primeros.")
        self.status.setText(text)
