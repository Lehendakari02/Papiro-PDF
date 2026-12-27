"""The «Contar palabras» window: of what is selected, the page and the whole
document (task V.15). It stays open while one goes on selecting."""

from __future__ import annotations

from PySide6.QtCore import QLocale, Qt, QTimer
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QGridLayout, QLabel, QVBoxLayout

from app.core.word_count import Count, count

SELECTION, PAGE, DOCUMENT = "selection", "page", "document"
_SETTLE_MS = 150  # while selecting, the count waits a moment


class WordCountDialog(QDialog):
    """A small table with the counts of the document of ``view``."""

    def __init__(self, view, parent=None) -> None:
        super().__init__(parent)
        self.view = view
        self.setWindowTitle(self.tr("Contar palabras"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.counts: dict[str, Count | None] = {}  # None: being counted
        self._asked: dict[int, str] = {}  # the text asked for: whose it is
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(8)
        self.page_title = QLabel()
        titles = {
            SELECTION: QLabel(self.tr("Lo seleccionado")),
            PAGE: self.page_title,
            DOCUMENT: QLabel(self.tr("Todo el documento")),
        }
        rows = (
            self.tr("Palabras"),
            self.tr("Caracteres, con espacios"),
            self.tr("Caracteres, sin espacios"),
            self.tr("Párrafos"),
            self.tr("Tiempo de lectura"),
        )
        for row, name in enumerate(rows, start=1):
            grid.addWidget(QLabel(name), row, 0)
        self.cells: dict[str, list[QLabel]] = {}
        for column, (what, title) in enumerate(titles.items(), start=1):
            title.setObjectName("formBarTitle")
            grid.addWidget(title, 0, column, Qt.AlignmentFlag.AlignRight)
            self.cells[what] = []
            for row, name in enumerate(rows, start=1):
                cell = QLabel()
                cell.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                cell.setAccessibleDescription(name)
                grid.addWidget(cell, row, column, Qt.AlignmentFlag.AlignRight)
                self.cells[what].append(cell)
        self.note = QLabel()
        self.note.setObjectName("dialogNote")
        self.note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(14)
        layout.addLayout(grid)
        layout.addWidget(self.note)
        layout.addWidget(buttons)

        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(_SETTLE_MS)
        self._settle.timeout.connect(self._count_selection)
        view.text_given.connect(self._text_came)
        view.selection_changed.connect(self._selection_changed)
        view.page_changed.connect(self._page_changed)
        view.pages_changed.connect(self._document_changed)
        view.pages_reshaped.connect(self._count_all)
        view.document_gone.connect(self.close)
        self._last_selection = view.selection()
        self._look = QTimer(self)  # dragging moves the end of the selection
        self._look.setInterval(300)
        self._look.timeout.connect(self._selection_changed)
        self._look.start()
        self._count_all()

    # ---- asking for the texts --------------------------------------------------------

    def _count_all(self) -> None:
        self._count_selection()
        self._count_page()
        self._count_document()

    def _ask(self, what: str, request: int | None) -> None:
        for old in [number for number, whose in self._asked.items() if whose == what]:
            del self._asked[old]
        self.counts[what] = None if request is not None else Count()
        if request is not None:
            self._asked[request] = what
        self._show(what)

    def _count_selection(self) -> None:
        self._ask(SELECTION, self.view.request_selected_text())

    def _count_page(self) -> None:
        page = max(0, self.view.current_page)
        label = self.view.page_label(page) or page + 1
        self.page_title.setText(self.tr("Página {0}").format(label))
        self._ask(PAGE, self.view.request_page_text(page) if self.view.page_count else None)

    def _count_document(self) -> None:
        self._ask(DOCUMENT, self.view.request_whole_text())
        scanned = len(self.view.scanned_pages)
        self.note.setText(
            self.tr("Cuenta todo lo escrito, también cabeceras, pies y números de página.")
            if not scanned
            else self.tr(
                "Hay páginas escaneadas sin texto, y esas no se cuentan ({0}). Usa antes "
                "«Reconocer texto»."
            ).format(scanned)
        )

    def _selection_changed(self, *_has) -> None:
        now = self.view.selection()
        if now != self._last_selection:
            self._last_selection = now
            self._settle.start()

    def _page_changed(self, *_page) -> None:
        self._count_page()

    def _document_changed(self, _pages) -> None:
        self._count_page()
        self._count_document()

    # ---- showing them ------------------------------------------------------------------

    def _text_came(self, request: int, text: str) -> None:
        what = self._asked.pop(request, None)
        if what is not None:
            self.counts[what] = count(text)
            self._show(what)

    def _show(self, what: str) -> None:
        found = self.counts[what]
        cells = self.cells[what]
        if found is None:
            for cell in cells:
                cell.setText("…")
            return
        if what == SELECTION and not self.view.has_selection:
            for cell in cells:
                cell.setText("–")
            return
        locale = QLocale()
        numbers = (found.words, found.letters, found.letters_alone, found.paragraphs)
        for cell, number in zip(cells, numbers, strict=False):
            cell.setText(locale.toString(number))
        cells[-1].setText(self._time(found.minutes))

    def _time(self, minutes: int) -> str:
        if minutes < 60:
            return self.tr("{0} min").format(minutes)
        return self.tr("{0} h {1} min").format(minutes // 60, minutes % 60)
