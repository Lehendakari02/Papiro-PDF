"""«Girar otras páginas»: a range, or only the odd or the even ones.

A pile scanned on both sides often comes with every other page upside down:
picking them one by one in the miniatures is no way to mend it.
"""

from PySide6.QtWidgets import QComboBox, QWidget

from app.core.printing import Subset, choose_pages
from app.ui.form_layout import FormLayout
from app.ui.pages_dialog import PageChooser, _PagesDialog


class RotateDialog(_PagesDialog):
    """After ``exec()`` returns ``Accepted``: ``pages`` (counting from 0) and
    ``by`` (degrees, clockwise)."""

    def __init__(self, parent: QWidget | None, count: int, current: int, picked: list[int]) -> None:
        self.subset_box = QComboBox()
        chooser = PageChooser(count, current, picked)
        if len(picked) < 2:
            chooser.all_button.setChecked(True)
        super().__init__(parent, self.tr("Girar otras páginas"), self.tr("Girar"), chooser)
        self.subset_box.addItem(self.tr("Todas"), Subset.ALL)
        self.subset_box.addItem(self.tr("Solo las impares (1, 3, 5…)"), Subset.ODD)
        self.subset_box.addItem(self.tr("Solo las pares (2, 4, 6…)"), Subset.EVEN)
        self.by_box = QComboBox()
        self.by_box.addItem(self.tr("A la derecha"), 90)
        self.by_box.addItem(self.tr("A la izquierda"), -90)
        self.by_box.addItem(self.tr("Media vuelta (180°)"), 180)
        options = QWidget()
        form = FormLayout(options)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow(self.tr("C&uáles:"), self.subset_box)
        form.addRow(self.tr("&Hacia dónde:"), self.by_box)
        self.add_options(options)
        self.subset_box.currentIndexChanged.connect(self.refresh)
        self.refresh()

    @property
    def pages(self) -> list[int]:
        return choose_pages(sorted(self.chooser.pages()), self.subset_box.currentData())

    @property
    def by(self) -> int:
        return self.by_box.currentData()

    def refresh(self) -> None:
        super().refresh()
        if self.chooser.pages() and not self.pages:
            self.note.setText(self.tr("Ninguna página cumple lo que has pedido."))

    def told(self, pages: list[int]) -> str:
        return self.tr("Páginas que se giran: {0}").format(len(pages))
