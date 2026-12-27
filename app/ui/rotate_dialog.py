"""«Girar otras páginas»: a range, or only the odd or the even ones.

A pile scanned on both sides often comes with every other page upside down:
picking them one by one in the miniatures is no way to mend it.
"""

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from app.core.printing import PageRangeError, Subset, choose_pages, parse_pages


class RotateDialog(QDialog):
    """After ``exec()`` returns ``Accepted``: ``pages`` (counting from 0) and
    ``by`` (degrees, clockwise)."""

    def __init__(self, parent: QWidget | None, count: int) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Girar otras páginas"))
        self.count = count
        self.pages: list[int] = []

        self.by_box = QComboBox()
        self.by_box.addItem(self.tr("A la derecha"), 90)
        self.by_box.addItem(self.tr("A la izquierda"), -90)
        self.by_box.addItem(self.tr("Media vuelta (180°)"), 180)
        self.all_button = QRadioButton(self.tr("&Todas las páginas ({0})").format(count))
        self.some_button = QRadioButton(self.tr("&Estas páginas:"))
        self.all_button.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.all_button)
        group.addButton(self.some_button)
        self.pages_edit = QLineEdit()
        self.pages_edit.setAccessibleName(self.tr("Páginas que se giran"))
        self.pages_edit.setPlaceholderText(self.tr("Por ejemplo: 1-5, 8, 12-"))
        self.pages_edit.textEdited.connect(lambda _text: self.some_button.setChecked(True))
        self.subset_box = QComboBox()
        self.subset_box.addItem(self.tr("Todas"), Subset.ALL)
        self.subset_box.addItem(self.tr("Solo las impares (1, 3, 5…)"), Subset.ODD)
        self.subset_box.addItem(self.tr("Solo las pares (2, 4, 6…)"), Subset.EVEN)
        self.note = QLabel()
        self.note.setWordWrap(True)

        buttons = QDialogButtonBox()
        self.ok_button = buttons.addButton(self.tr("Girar"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok_button.setDefault(True)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        some = QHBoxLayout()
        some.addWidget(self.some_button)
        some.addWidget(self.pages_edit, 1)
        form = QFormLayout()
        form.addRow(self.tr("C&uáles:"), self.subset_box)
        form.addRow(self.tr("&Hacia dónde:"), self.by_box)
        layout = QVBoxLayout(self)
        layout.addWidget(self.all_button)
        layout.addLayout(some)
        layout.addLayout(form)
        layout.addWidget(self.note)
        layout.addWidget(buttons)
        self.setMinimumWidth(420)

        self.pages_edit.textChanged.connect(self.refresh)
        self.subset_box.currentIndexChanged.connect(self.refresh)
        self.all_button.toggled.connect(self.refresh)
        self.refresh()

    @property
    def by(self) -> int:
        return self.by_box.currentData()

    def refresh(self) -> None:
        """Say how many will turn, or what is not understood."""
        problem, self.pages = "", []
        try:
            if self.all_button.isChecked():
                asked = list(range(self.count))
            else:
                asked = sorted(parse_pages(self.pages_edit.text(), self.count))
            self.pages = choose_pages(asked, self.subset_box.currentData())
        except PageRangeError as error:
            if error.reason == PageRangeError.OUT_OF_RANGE:
                problem = self.tr("«{0}» se sale del documento, que tiene {1} páginas.").format(
                    error.piece, self.count
                )
            elif error.reason == PageRangeError.NOT_UNDERSTOOD:
                problem = self.tr("No entiendo «{0}». Escribe, por ejemplo: 1-5, 8, 12-").format(
                    error.piece
                )
            else:
                problem = self.tr("Escribe qué páginas quieres, por ejemplo: 1-5, 8, 12-")
        if not problem and not self.pages:
            problem = self.tr("Ninguna página cumple lo que has pedido.")
        nothing_yet = self.some_button.isChecked() and not self.pages_edit.text().strip()
        self.note.setObjectName("dialogError" if problem and not nothing_yet else "dialogNote")
        self.note.style().unpolish(self.note)
        self.note.style().polish(self.note)
        self.note.setText(problem or self.tr("Páginas que se giran: {0}").format(len(self.pages)))
        self.ok_button.setEnabled(bool(self.pages))
