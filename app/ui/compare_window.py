"""The «Comparar» window: the list of what changed between two versions.

It stays open beside the two documents (seen side by side): choosing a
change in the list marks it on both and brings it into view.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.compare import ADDED, CHANGED, REMOVED, Change, Comparison
from app.core.versions import Version
from app.ui.when import when_text


def change_text(change: Change, tr) -> str:
    """The row of a change: what happened, where, and the words around."""
    if change.kind == ADDED:
        what = tr("Añadido: «{0}»").format(change.new_text)
    elif change.kind == REMOVED:
        what = tr("Quitado: «{0}»").format(change.old_text)
    else:
        what = tr("Cambiado: «{0}» por «{1}»").format(change.old_text, change.new_text)
    if change.kind == REMOVED:
        where = tr("Página {0} de la anterior").format(change.old_page + 1)
    else:
        where = tr("Página {0}").format(change.new_page + 1)
    middle = change.old_text if change.kind == REMOVED else change.new_text
    around = f"…{change.before} «{middle}» {change.after}…"
    return f"{where} · {what}\n{around}"


def summary_text(result: Comparison, tr) -> str:
    count = len(result.changes)
    if count == 0:
        return tr("No hay ninguna diferencia en el texto.")
    kinds = (
        (result.changed, tr("1 cambiada"), tr("{0} cambiadas")),
        (result.added, tr("1 añadida"), tr("{0} añadidas")),
        (result.removed, tr("1 quitada"), tr("{0} quitadas")),
    )
    parts = [(one if n == 1 else many.format(n)) for n, one, many in kinds if n]
    if count == 1:
        return tr("1 diferencia.")
    return tr("{0} diferencias: {1}.").format(count, ", ".join(parts))


class CompareChooser(QDialog):
    """What to compare a document with: one of the others that are open, how it
    was before saving it, or another file. After ``exec()``, ``chosen`` is a
    path, a ``Version`` or None (another file)."""

    def __init__(
        self, title: str, others: list[tuple[str, Path]], versions: list[Version], parent=None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Comparar"))
        self.setMinimumWidth(480)
        self.chosen: Path | Version | None = None
        label = QLabel(self.tr("¿Con qué quieres comparar «{0}»?").format(title))
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        self.list = QListWidget()
        self.list.setAccessibleName(label.text())
        for name, path in others:
            item = QListWidgetItem(self.tr("{0} (abierto)").format(name))
            item.setToolTip(str(path))
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.list.addItem(item)
        for version in versions:
            item = QListWidgetItem(self.tr("Como estaba {0}").format(when_text(version.when)))
            item.setToolTip(self.tr("Lo que ha cambiado en este documento desde entonces"))
            item.setData(Qt.ItemDataRole.UserRole, version)
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _item: self._take())
        buttons = QDialogButtonBox()
        self.compare_button = buttons.addButton(
            self.tr("&Comparar"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.compare_button.setDefault(True)
        self.file_button = buttons.addButton(
            self.tr("&Otro archivo…"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.file_button.setAutoDefault(False)
        self.file_button.clicked.connect(self.accept)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._take)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(label)
        layout.addWidget(self.list, 1)
        layout.addWidget(buttons)

    def _take(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self.chosen = item.data(Qt.ItemDataRole.UserRole)
            self.accept()


class CompareWindow(QDockWidget):
    """The changes, one per row, under the two documents so that it never
    covers what it marks. ``picked(index)`` when one is chosen, ``swap_asked``
    for «Intercambiar» (the other one was the earlier), ``closed`` at the end."""

    picked = Signal(int)
    swap_asked = Signal()
    closed = Signal()

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setObjectName("compareDock")
        self.setWindowTitle(self.tr("Comparar versiones"))
        self.setAllowedAreas(
            Qt.DockWidgetArea.BottomDockWidgetArea | Qt.DockWidgetArea.TopDockWidgetArea
        )
        self.result: Comparison | None = None
        self.versions = QLabel()
        self.versions.setWordWrap(True)
        self.versions.setTextFormat(Qt.TextFormat.PlainText)
        self.summary = QLabel()
        self.summary.setObjectName("welcomeRecentTitle")
        self.list = QListWidget()
        self.list.setAccessibleName(self.tr("Diferencias"))
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setAlternatingRowColors(True)
        self.list.setMinimumHeight(90)
        self.list.currentRowChanged.connect(self._row_changed)
        self.list.itemActivated.connect(lambda item: self.picked.emit(self.list.row(item)))

        self.previous_button = QPushButton(self.tr("&Anterior"))
        self.previous_button.setToolTip(self.tr("La diferencia anterior"))
        self.previous_button.clicked.connect(lambda: self.step(-1))
        self.next_button = QPushButton(self.tr("&Siguiente"))
        self.next_button.setToolTip(self.tr("La diferencia siguiente"))
        self.next_button.clicked.connect(lambda: self.step(1))
        self.swap_button = QPushButton(self.tr("&Intercambiar"))
        self.swap_button.setToolTip(self.tr("La versión anterior es la otra: compararlas al revés"))
        self.swap_button.clicked.connect(self.swap_asked)
        self.close_button = QPushButton(self.tr("Cerrar"))
        self.close_button.clicked.connect(self.close)
        top = QHBoxLayout()
        top.addWidget(self.summary)
        top.addSpacing(12)
        top.addWidget(self.versions, 1)
        for button in (
            self.previous_button,
            self.next_button,
            self.swap_button,
            self.close_button,
        ):
            top.addWidget(button)

        inside = QWidget()
        layout = QVBoxLayout(inside)
        layout.setContentsMargins(12, 6, 12, 8)
        layout.addLayout(top)
        layout.addWidget(self.list, 1)
        self.setWidget(inside)
        # The heading is already in the row of the buttons.
        self.setTitleBarWidget(QWidget())

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        self.closed.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def show_result(self, result: Comparison, old_name: str, new_name: str) -> None:
        self.result = result
        self.versions.setText(
            self.tr("A la izquierda, la nueva: «{0}». A la derecha, la anterior: «{1}».").format(
                new_name, old_name
            )
        )
        self.summary.setText(summary_text(result, self.tr))
        self.list.blockSignals(True)
        self.list.clear()
        for change in result.changes:
            item = QListWidgetItem(change_text(change, self.tr))
            item.setData(Qt.ItemDataRole.UserRole, change.kind)
            item.setToolTip(
                {
                    ADDED: self.tr("Está en la nueva y no en la anterior"),
                    REMOVED: self.tr("Estaba en la anterior y ya no está"),
                    CHANGED: self.tr("Ha cambiado de la anterior a la nueva"),
                }[change.kind]
            )
            self.list.addItem(item)
        self.list.blockSignals(False)
        self._refresh_buttons()
        if result.changes:
            self.list.setCurrentRow(0)
        self.list.setFocus()

    def step(self, by: int) -> None:
        row = self.list.currentRow() + by
        if 0 <= row < self.list.count():
            self.list.setCurrentRow(row)

    def _row_changed(self, row: int) -> None:
        self._refresh_buttons()
        if row >= 0:
            self.picked.emit(row)

    def _refresh_buttons(self) -> None:
        row, count = self.list.currentRow(), self.list.count()
        self.previous_button.setEnabled(row > 0)
        self.next_button.setEnabled(0 <= row < count - 1)
