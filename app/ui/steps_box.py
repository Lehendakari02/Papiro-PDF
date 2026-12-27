"""The list of steps of «Varias tareas seguidas», and the lists kept with a
name to use them again."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core import many_files

STEP_NAMES = {
    many_files.TO_PDF: QT_TRANSLATE_NOOP("Steps", "Pasar a PDF lo que no lo sea"),
    many_files.BLANK: QT_TRANSLATE_NOOP("Steps", "Quitar las hojas en blanco"),
    many_files.READ: QT_TRANSLATE_NOOP("Steps", "Reconocer el texto de los escaneados"),
    many_files.MARKS: QT_TRANSLATE_NOOP("Steps", "Numerar o poner una marca de agua"),
    many_files.FIX: QT_TRANSLATE_NOOP("Steps", "Fijar lo rellenado y las notas"),
    many_files.HIDDEN: QT_TRANSLATE_NOOP("Steps", "Quitar los datos ocultos (autor, fechas…)"),
    many_files.COMPRESS: QT_TRANSLATE_NOOP("Steps", "Comprimir (que ocupen menos)"),
    many_files.PDFA: QT_TRANSLATE_NOOP("Steps", "Guardar como PDF/A (para archivar)"),
    many_files.PROTECT: QT_TRANSLATE_NOOP("Steps", "Poner una contraseña"),
    many_files.TO_WORD: QT_TRANSLATE_NOOP("Steps", "Pasar a Word"),
    many_files.TO_POWERPOINT: QT_TRANSLATE_NOOP("Steps", "Pasar a PowerPoint"),
    many_files.TO_EXCEL: QT_TRANSLATE_NOOP("Steps", "Pasar las tablas a Excel"),
    many_files.TO_TEXT: QT_TRANSLATE_NOOP("Steps", "Pasar a texto"),
    many_files.TO_IMAGES: QT_TRANSLATE_NOOP("Steps", "Pasar las páginas a imágenes"),
    many_files.PICTURES: QT_TRANSLATE_NOOP("Steps", "Sacar las fotos e imágenes que llevan dentro"),
}

# Lists already made, to begin with one that is useful.
READY = (
    (
        QT_TRANSLATE_NOOP("Steps", "Escaneados para guardar"),
        (many_files.BLANK, many_files.READ, many_files.COMPRESS),
    ),
    (
        QT_TRANSLATE_NOOP("Steps", "Expediente numerado"),
        (many_files.TO_PDF, many_files.READ, many_files.MARKS, many_files.COMPRESS),
    ),
    (
        QT_TRANSLATE_NOOP("Steps", "Escaneados a Word"),
        (many_files.READ, many_files.TO_WORD),
    ),
    (
        QT_TRANSLATE_NOOP("Steps", "Listos para enviar"),
        (many_files.FIX, many_files.HIDDEN, many_files.COMPRESS),
    ),
)

_WORK = Qt.ItemDataRole.UserRole
MAX_LISTS = 50


def step_name(work: str) -> str:
    return QCoreApplication.translate("Steps", STEP_NAMES[work]) if work in STEP_NAMES else ""


def clean_lists(kept: object) -> list[dict]:
    """The lists kept in the settings, without what is not one."""
    found: list[dict] = []
    for one in kept if isinstance(kept, list) else ():
        if not isinstance(one, dict) or not str(one.get("nombre") or "").strip():
            continue
        works = one.get("pasos")
        works = [work for work in works if work in STEP_NAMES] if isinstance(works, list) else []
        if works:
            found.append({**one, "pasos": list(dict.fromkeys(works))})
    return found[:MAX_LISTS]


class StepsBox(QWidget):
    """The steps, in order. The choices of each one (how much to compress,
    what to number…) are in the window around it: ``choices`` gives them, to
    keep them with the list, and ``list_chosen`` brings them back."""

    changed = Signal()
    list_chosen = Signal(dict)

    def __init__(
        self,
        choices: Callable[[], dict],
        lists: object = None,
        keep: Callable[[list[dict]], None] = lambda _lists: None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._choices = choices
        self._keep = keep
        self.lists = clean_lists(lists)
        self.ask_name = self._ask_name  # the tests answer instead of a person
        self.ask_sure = self._ask_sure

        self.lists_box = QComboBox()
        self.lists_box.setAccessibleName(self.tr("Listas de tareas"))
        self.lists_box.activated.connect(lambda _index: self._use_chosen())
        self.save_button = QPushButton(self.tr("Guardar la &lista…"))
        self.save_button.setToolTip(
            self.tr("Guardar estos pasos con un nombre, para usarlos otro día")
        )
        self.save_button.clicked.connect(lambda _checked=False: self.save())
        self.delete_button = QPushButton(self.tr("Borrar la lista"))
        self.delete_button.clicked.connect(lambda _checked=False: self.delete())
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.lists_box, 1)
        top.addWidget(self.save_button)
        top.addWidget(self.delete_button)

        self.list = QListWidget()
        self.list.setAccessibleName(self.tr("Pasos, en orden"))
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setMinimumHeight(96)
        self.list.setMaximumHeight(150)
        self.list.model().rowsMoved.connect(lambda *_args: self._told())
        self.list.itemSelectionChanged.connect(self._update)

        self.add_button = QPushButton(self.tr("Añadir un &paso"))
        self.add_menu = QMenu(self.add_button)
        self.add_menu.aboutToShow.connect(self._fill_menu)
        self.add_button.setMenu(self.add_menu)
        self.up_button = QPushButton(self.tr("Antes"))
        self.up_button.setToolTip(self.tr("Hacer este paso antes"))
        self.up_button.clicked.connect(lambda _checked=False: self.move(-1))
        self.down_button = QPushButton(self.tr("Después"))
        self.down_button.setToolTip(self.tr("Hacer este paso después"))
        self.down_button.clicked.connect(lambda _checked=False: self.move(1))
        self.remove_button = QPushButton(self.tr("Quitar el paso"))
        self.remove_button.clicked.connect(lambda _checked=False: self.remove())
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        for button in (self.add_button, self.up_button, self.down_button, self.remove_button):
            row.addWidget(button)
        row.addStretch(1)
        self.keep_pdf = QCheckBox(self.tr("Guardar también el PDF"))
        self.keep_pdf.setChecked(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(top)
        layout.addWidget(self.list)
        layout.addLayout(row)
        layout.addWidget(self.keep_pdf)
        self._fill_lists()
        self._update()

    # ---- the steps -----------------------------------------------------------

    @property
    def works(self) -> list[str]:
        return [self.list.item(row).data(_WORK) for row in range(self.list.count())]

    def set_works(self, works, name: str = "") -> None:
        self.list.clear()
        for work in dict.fromkeys(works or ()):
            if work in STEP_NAMES:
                self._put(work, self.list.count())
        self._show_list(name)
        self._told(same_list=True)

    def _put(self, work: str, row: int) -> None:
        item = QListWidgetItem()
        item.setData(_WORK, work)
        self.list.insertItem(row, item)

    def add(self, work: str) -> None:
        """A new step, put where it does best among the others."""
        works = self.works
        if work in works:
            return
        row = many_files.place_for(work, works)
        self._put(work, row)
        self.list.setCurrentRow(row)
        self._told()

    def remove(self) -> None:
        row = self.list.currentRow()
        if row >= 0:
            self.list.takeItem(row)
            self._told()

    def move(self, step: int) -> None:
        row = self.list.currentRow()
        if row >= 0 and 0 <= row + step < self.list.count():
            self.list.insertItem(row + step, self.list.takeItem(row))
            self.list.setCurrentRow(row + step)
            self._told()

    def _fill_menu(self) -> None:
        self.add_menu.clear()
        works = self.works
        for work in STEP_NAMES:
            if work == many_files.TO_WORD:
                self.add_menu.addSeparator()
            action = self.add_menu.addAction(step_name(work), lambda one=work: self.add(one))
            action.setEnabled(work not in works)

    def _told(self, same_list: bool = False) -> None:
        self._update()
        self.changed.emit()

    def _update(self) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setText(f"{row + 1}. {step_name(item.data(_WORK))}")
        row = self.list.currentRow()
        picked = row >= 0 and bool(self.list.selectedItems())
        self.up_button.setEnabled(picked and row > 0)
        self.down_button.setEnabled(picked and row < self.list.count() - 1)
        self.remove_button.setEnabled(picked)
        works = self.works
        exports = [work for work in works if work in many_files.EXPORTS]
        self.keep_pdf.setVisible(bool(exports) and len(exports) < len(works))
        self.save_button.setEnabled(bool(works))
        self.delete_button.setEnabled(isinstance(self.lists_box.currentData(), dict))

    # ---- the lists -------------------------------------------------------------

    def _fill_lists(self) -> None:
        self.lists_box.clear()
        self.lists_box.addItem(self.tr("Elige una lista ya hecha o añade los pasos"), None)
        for one in self.lists:
            self.lists_box.addItem(one["nombre"], one)
        self.lists_box.insertSeparator(self.lists_box.count())
        for name, works in READY:
            self.lists_box.addItem(QCoreApplication.translate("Steps", name), works)

    @property
    def list_name(self) -> str:
        """The name of the list of one's own that is chosen, if any."""
        data = self.lists_box.currentData()
        return data["nombre"] if isinstance(data, dict) else ""

    def _show_list(self, name: str) -> None:
        for index in range(self.lists_box.count()):
            data = self.lists_box.itemData(index)
            if name and isinstance(data, dict) and data["nombre"] == name:
                self.lists_box.setCurrentIndex(index)
                return
        self.lists_box.setCurrentIndex(0)

    def choose_list(self, name: str) -> None:
        """As when it is picked in the box."""
        self.lists_box.setCurrentIndex(max(0, self.lists_box.findText(name)))
        self._use_chosen()

    def _use_chosen(self) -> None:
        index, data = self.lists_box.currentIndex(), self.lists_box.currentData()
        if data is None:
            self._update()
            return
        works = data["pasos"] if isinstance(data, dict) else data
        self.keep_pdf.setChecked(
            data.get("guardar_pdf") is not False if isinstance(data, dict) else True
        )
        self.set_works(works)
        self.lists_box.setCurrentIndex(index)
        self._update()
        if isinstance(data, dict):
            self.list_chosen.emit(data)

    def save(self) -> bool:
        name = " ".join((self.ask_name(self.list_name) or "").split())
        if not name:
            return False
        others = [one for one in self.lists if one["nombre"].casefold() != name.casefold()]
        if len(others) < len(self.lists) and name.casefold() != self.list_name.casefold():
            question = self.tr("Ya hay una lista que se llama «{0}». ¿Cambiarla por esta?")
            if not self.ask_sure(question.format(name)):
                return False
        one = {
            **self._choices(),
            "nombre": name,
            "pasos": self.works,
            "guardar_pdf": self.keep_pdf.isChecked(),
        }
        self.lists = sorted([*others, one], key=lambda item: item["nombre"].casefold())
        self._keep(self.lists)
        self._fill_lists()
        self._show_list(name)
        self._update()
        return True

    def delete(self) -> bool:
        name = self.list_name
        if not name or not self.ask_sure(self.tr("¿Borrar la lista «{0}»?").format(name)):
            return False
        self.lists = [one for one in self.lists if one["nombre"] != name]
        self._keep(self.lists)
        self._fill_lists()
        self._show_list("")
        self._update()
        return True

    def _ask_name(self, current: str) -> str:
        name, accepted = QInputDialog.getText(
            self, self.tr("Guardar la lista"), self.tr("Nombre de la lista:"), text=current
        )
        return name if accepted else ""

    def _ask_sure(self, question: str) -> bool:
        answer = QMessageBox.question(self, self.tr("Varias tareas seguidas"), question)
        return answer == QMessageBox.StandardButton.Yes
