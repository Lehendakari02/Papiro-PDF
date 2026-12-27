"""The window that asks what to print: printer, pages, copies and how."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core.printing import (
    BOOKLET,
    PER_SHEET,
    POSTER,
    PageRangeError,
    Poster,
    Scaling,
    Subset,
    choose_pages,
    parse_pages,
    pick_sides,
    sheets,
)
from app.core.settings import Settings
from app.ui.poster_box import PosterBox, PosterPaper

PRINT_SETTING = "imprimir"  # what was chosen the last time
MAX_COPIES = 99


@dataclass(frozen=True)
class PrintChoices:
    """What the user chose to print."""

    printer: str
    pages: list[int]  # counting from 0, in the order to print
    copies: int = 1
    scaling: Scaling = Scaling.FIT
    both_sides: bool = False
    grey: bool = False
    annotations: bool = True  # False: the pages clean, without marks, notes or drawings
    per_sheet: int | str = 1  # pages on each side of the paper, BOOKLET or POSTER
    sides: Subset = Subset.ALL  # a booklet: only the fronts (ODD) or the backs (EVEN)
    reverse_sides: bool = False  # a booklet: its sides last to first
    poster: Poster | None = None  # one page over several sheets, and how


class PrintDialog(QDialog):
    """Asks what to print. After ``exec`` accepted, ``choices`` has the answer.

    The printer and the way of printing are remembered for the next time; the
    pages and the copies are not (they change with every document).
    """

    def __init__(
        self,
        printers: list[str],
        default_printer: str,
        page_count: int,
        current_page: int,
        settings: Settings,
        parent: QWidget | None = None,
        annotations: bool = True,
        page_sizes: list | None = None,
        paper_of: Callable[[str], PosterPaper] | None = None,
        poster: bool = False,
    ) -> None:
        """``page_sizes`` of the document (without them there is no poster) and
        ``paper_of``, the paper of a printer. With ``poster``, that is what is
        chosen, for the page being seen."""
        super().__init__(parent)
        self._page_count = page_count
        self._current_page = current_page
        self._settings = settings
        self.choices: PrintChoices | None = None
        self.setWindowTitle(self.tr("Imprimir"))
        self.setMinimumWidth(470)
        stored = settings.get(PRINT_SETTING)
        remembered = stored if isinstance(stored, dict) else {}

        whole = QVBoxLayout(self)
        whole.setContentsMargins(22, 18, 22, 18)
        whole.setSpacing(10)
        halves = QHBoxLayout()
        halves.setSpacing(24)
        whole.addLayout(halves, 1)
        layout = QVBoxLayout()
        layout.setSpacing(10)
        halves.addLayout(layout)
        self.poster_box = PosterBox(page_sizes or [], paper_of, remembered.get("poster"))
        self.poster_box.setVisible(False)
        halves.addWidget(self.poster_box, 1)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)

        self.printer_box = QComboBox()
        self.printer_box.setAccessibleName(self.tr("Impresora"))
        self.printer_box.addItems(printers)
        wanted = remembered.get("impresora")
        chosen = wanted if wanted in printers else default_printer
        if chosen in printers:
            self.printer_box.setCurrentIndex(printers.index(chosen))
        form.addRow(self.tr("&Impresora:"), self.printer_box)
        layout.addLayout(form)

        # ---- pages ----
        layout.addWidget(self._heading(self.tr("Páginas")))
        self.all_button = QRadioButton(self.tr("&Todas ({0})").format(page_count))
        self.current_button = QRadioButton(
            self.tr("La página que estoy &viendo ({0})").format(current_page + 1)
        )
        self.some_button = QRadioButton(self.tr("&Estas páginas:"))
        self.pages_edit = QLineEdit()
        self.pages_edit.setAccessibleName(self.tr("Páginas que se imprimen"))
        self.pages_edit.setPlaceholderText(self.tr("Por ejemplo: 1-5, 8, 12-"))
        self.pages_edit.setToolTip(
            self.tr("Páginas sueltas o tramos, separados por comas. «12-» es de la 12 al final")
        )
        self.pages_edit.textEdited.connect(self._pages_typed)
        self.pages_group = QButtonGroup(self)
        for button in (self.all_button, self.current_button, self.some_button):
            self.pages_group.addButton(button)
        self.all_button.setChecked(True)
        layout.addWidget(self.all_button)
        layout.addWidget(self.current_button)
        some_row = QHBoxLayout()
        some_row.addWidget(self.some_button)
        some_row.addWidget(self.pages_edit, 1)
        layout.addLayout(some_row)
        subset_row = QHBoxLayout()
        self.subset_box = QComboBox()
        self.subset_box.setAccessibleName(self.tr("Cuáles de ellas"))
        self.subset_box.addItem(self.tr("Todas"), Subset.ALL)
        self.subset_box.addItem(self.tr("Solo las impares (1, 3, 5…)"), Subset.ODD)
        self.subset_box.addItem(self.tr("Solo las pares (2, 4, 6…)"), Subset.EVEN)
        self.subset_box.setToolTip(
            self.tr(
                "Para imprimir por las dos caras a mano: primero las impares, das la "
                "vuelta al papel y luego las pares"
            )
        )
        subset_label = QLabel(self.tr("C&uáles:"))
        subset_label.setBuddy(self.subset_box)
        subset_row.addWidget(subset_label)
        subset_row.addWidget(self.subset_box, 1)
        self.reverse_box = QCheckBox(self.tr("En orden &inverso"))
        self.reverse_box.setToolTip(
            self.tr("La última primero: para impresoras que dejan las hojas boca arriba")
        )
        self.reverse_box.setChecked(remembered.get("inverso") is True)
        subset_row.addWidget(self.reverse_box)
        layout.addLayout(subset_row)
        self.pages_note = QLabel()
        self.pages_note.setWordWrap(True)
        layout.addWidget(self.pages_note)

        # ---- how ----
        layout.addWidget(self._heading(self.tr("Cómo")))
        how = QFormLayout()
        how.setHorizontalSpacing(14)
        how.setVerticalSpacing(10)
        self.copies_box = QSpinBox()
        self.copies_box.setRange(1, MAX_COPIES)
        self.copies_box.setFixedWidth(90)
        self.copies_box.setAccessibleName(self.tr("Copias"))
        how.addRow(self.tr("&Copias:"), self.copies_box)
        self.scaling_box = QComboBox()
        self.scaling_box.setAccessibleName(self.tr("Tamaño"))
        self.scaling_box.addItem(self.tr("Ajustar al papel (se ve la página entera)"), Scaling.FIT)
        self.scaling_box.addItem(self.tr("Tamaño real (sin agrandar ni encoger)"), Scaling.ACTUAL)
        scaling = Scaling.from_setting(remembered.get("escala"))
        self.scaling_box.setCurrentIndex(self.scaling_box.findData(scaling))
        how.addRow(self.tr("Ta&maño:"), self.scaling_box)
        self.per_sheet_box = QComboBox()
        self.per_sheet_box.setAccessibleName(self.tr("Páginas por hoja"))
        for count in PER_SHEET:
            self.per_sheet_box.addItem(self.tr("1 (normal)") if count == 1 else str(count), count)
        self.per_sheet_box.addItem(self.tr("Folleto (doblar por la mitad y grapar)"), BOOKLET)
        if page_sizes:
            self.per_sheet_box.addItem(self.tr("Póster (una página en varias hojas)"), POSTER)
        self.per_sheet_box.setToolTip(
            self.tr(
                "Varias páginas en cada cara del papel, más pequeñas. «Folleto» pone "
                "dos por cara en el orden justo para doblar las hojas como un libro. «Póster» "
                "hace lo contrario: reparte una página grande en varias hojas para pegarlas"
            )
        )
        how.addRow(self.tr("&Páginas por hoja:"), self.per_sheet_box)
        layout.addLayout(how)
        self.both_sides_box = QCheckBox(self.tr("Por las &dos caras (si la impresora puede)"))
        self.both_sides_box.setChecked(remembered.get("dos_caras") is True)
        layout.addWidget(self.both_sides_box)
        self.grey_box = QCheckBox(self.tr("En &blanco y negro"))
        self.grey_box.setChecked(remembered.get("grises") is True)
        layout.addWidget(self.grey_box)
        # As the document is being seen: clean if the annotations are hidden.
        self.annotations_box = QCheckBox(
            self.tr("Con las &anotaciones (subrayados, notas y dibujos)")
        )
        self.annotations_box.setChecked(annotations)
        layout.addWidget(self.annotations_box)

        layout.addStretch(1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.print_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.print_button.setText(self.tr("Imprimir"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr("Cancelar"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        whole.addWidget(buttons)
        for button in self.pages_group.buttons():
            button.toggled.connect(lambda _on: self.refresh())
        self.subset_box.currentIndexChanged.connect(lambda _index: self.refresh())
        self.per_sheet_box.currentIndexChanged.connect(lambda _index: self._per_sheet_chosen())
        self.printer_box.currentIndexChanged.connect(lambda _index: self.refresh())
        self.poster_box.changed.connect(self.refresh)
        self.annotations_box.toggled.connect(lambda _on: self._annotations_changed())
        if poster and page_sizes:
            self.current_button.setChecked(True)
            self.per_sheet_box.setCurrentIndex(self.per_sheet_box.findData(POSTER))
        self.refresh()

    def _heading(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("settingsHeading")
        return label

    def _pages_typed(self, _text: str) -> None:
        self.some_button.setChecked(True)  # typing pages means wanting those pages
        self.refresh()

    def _annotations_changed(self) -> None:
        self.poster_box.forget_pictures()  # the preview is as it will be printed
        self.refresh()

    def _booklet(self) -> bool:
        return self.per_sheet_box.currentData() == BOOKLET

    def _poster(self) -> bool:
        return self.per_sheet_box.currentData() == POSTER

    def _per_sheet_chosen(self) -> None:
        """A booklet is printed on both sides of the paper: it says so. Its
        odd and even are the sides of the paper (front and back), not pages."""
        names = (
            (self.tr("Todas"), self.tr("Solo las caras de delante"), self.tr("Solo las de detrás"))
            if self._booklet()
            else (
                self.tr("Todas"),
                self.tr("Solo las impares (1, 3, 5…)"),
                self.tr("Solo las pares (2, 4, 6…)"),
            )
        )
        for index, name in enumerate(names):
            self.subset_box.setItemText(index, name)
        if self._booklet():
            self.both_sides_box.setChecked(True)
        # A poster is glued: nothing goes on the back of its sheets.
        self.both_sides_box.setEnabled(not self._poster())
        self.poster_box.setVisible(self._poster())
        if not self._poster():
            self.adjustSize()  # as narrow as before
        # Several pages a side are always fitted to their part of the paper.
        self.scaling_box.setEnabled(self.per_sheet_box.currentData() == 1)
        self.refresh()

    def chosen_pages(self) -> list[int]:
        """The pages asked for, before odd/even and order. Raises ``PageRangeError``."""
        if self.all_button.isChecked():
            return list(range(self._page_count))
        if self.current_button.isChecked():
            return [self._current_page]
        return parse_pages(self.pages_edit.text(), self._page_count)

    def pages(self) -> list[int]:
        """The pages that go to the printer, in order. Raises ``PageRangeError``
        if what was typed makes no sense."""
        if self._booklet():
            return self.chosen_pages()  # a booklet picks sides of paper, not pages
        return choose_pages(
            self.chosen_pages(), self.subset_box.currentData(), self.reverse_box.isChecked()
        )

    def refresh(self) -> None:
        """Say how many sheets it will be, or what is wrong with the pages typed."""
        problem = ""
        count = 0
        try:
            count = len(self.pages())
        except PageRangeError as error:
            if error.reason == PageRangeError.OUT_OF_RANGE:
                problem = self.tr("«{0}» se sale del documento, que tiene {1} páginas.").format(
                    error.piece, self._page_count
                )
            elif error.reason == PageRangeError.NOT_UNDERSTOOD:
                problem = self.tr("No entiendo «{0}». Escribe, por ejemplo: 1-5, 8, 12-").format(
                    error.piece
                )
            else:
                problem = self.tr("Escribe qué páginas quieres, por ejemplo: 1-5, 8, 12-")
        typing_nothing_yet = self.some_button.isChecked() and not self.pages_edit.text().strip()
        self.pages_note.setObjectName(
            "dialogError" if problem and not typing_nothing_yet else "dialogNote"
        )
        self.pages_note.setStyleSheet("")  # take the look of the new name
        self.pages_note.style().unpolish(self.pages_note)
        self.pages_note.style().polish(self.pages_note)
        if problem:
            self.pages_note.setText(problem)
        elif count == 0:
            problem = self.tr("Entre esas páginas no hay ninguna de las que pides.")
            self.pages_note.setText(problem)
        elif count == 1:
            self.pages_note.setText(self.tr("Se imprimirá 1 página."))
        else:
            self.pages_note.setText(self.tr("Se imprimirán {0} páginas.").format(count))
        per_sheet = self.per_sheet_box.currentData()
        if self._poster():
            pages = [] if problem else self.pages()
            self.poster_box.set_printer(self.printer_box.currentText())
            self.poster_box.set_pages(pages)
            papers = self.poster_box.sheets_of(pages)
            if papers:
                self._say_papers(papers)
            elif pages:
                problem = self.tr("El póster saldría en demasiadas hojas: hazlo más pequeño.")
                self.pages_note.setText(problem)
        elif not problem and per_sheet != 1:
            sides = sheets(list(range(count)), per_sheet)
            if self._booklet() and self.subset_box.currentData() is not Subset.ALL:
                papers = len(pick_sides(sides, self.subset_box.currentData()))
            elif self.both_sides_box.isChecked():
                papers = (len(sides) + 1) // 2
            else:
                papers = len(sides)
            self._say_papers(papers)
        self.print_button.setEnabled(not problem and self.printer_box.count() > 0)

    def _say_papers(self, papers: int) -> None:
        self.pages_note.setText(
            self.pages_note.text()
            + " "
            + (
                self.tr("En 1 hoja de papel.")
                if papers == 1
                else self.tr("En {0} hojas de papel.").format(papers)
            )
        )

    def accept(self) -> None:
        try:
            pages = self.pages()
        except PageRangeError:
            self.refresh()
            return
        self.choices = PrintChoices(
            printer=self.printer_box.currentText(),
            pages=pages,
            copies=self.copies_box.value(),
            scaling=self.scaling_box.currentData(),
            both_sides=self.both_sides_box.isChecked() and not self._poster(),
            grey=self.grey_box.isChecked(),
            annotations=self.annotations_box.isChecked(),
            per_sheet=self.per_sheet_box.currentData(),
            sides=self.subset_box.currentData() if self._booklet() else Subset.ALL,
            reverse_sides=self._booklet() and self.reverse_box.isChecked(),
            poster=self.poster_box.poster() if self._poster() else None,
        )
        stored = self._settings.get(PRINT_SETTING)
        self._settings.set(
            PRINT_SETTING,
            {
                "impresora": self.choices.printer,
                "escala": self.choices.scaling.value,
                "dos_caras": self.both_sides_box.isChecked(),
                "grises": self.choices.grey,
                "inverso": self.reverse_box.isChecked(),
                "poster": self.poster_box.to_remember()
                if self._poster()
                else (stored.get("poster") if isinstance(stored, dict) else None),
            },
        )
        super().accept()
