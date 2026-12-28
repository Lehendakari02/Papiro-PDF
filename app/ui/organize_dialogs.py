"""«Unir», «Dividir», «Insertar páginas», «Exportar», «Comprimir» and
«Contraseña»: which documents go together, how one is cut, where pages go,
what is taken out, how much it is packed and with which password."""

import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core import other_formats
from app.core.combine import EVERY, OUTLINE, RANGES, SIZE, every, parse_ranges
from app.core.compress import NORMAL, STRONG
from app.core.document import PdfOpenError, read_document_info
from app.core.export import IMAGE_KINDS, JPEG, PNG, RESOLUTIONS
from app.core.printing import PageRangeError, parse_pages
from app.core.protection import CHANGE, COPY, FILL, MIN_LENGTH, PRINT
from app.core.split_size import MEGABYTE, megabytes_text
from app.ui.form_layout import FormLayout
from app.ui.number_box import DecimalBox, NumberBox
from app.ui.pages_dialog import PageChooser, password_box, show_as

PATH_ROLE = Qt.ItemDataRole.UserRole
COUNT_ROLE = Qt.ItemDataRole.UserRole + 1  # its pages, 0 if they are not known
LOCKED_ROLE = Qt.ItemDataRole.UserRole + 3  # whether it asks for a password
PAGES_ROLE = Qt.ItemDataRole.UserRole + 2  # which ones go, as typed ("": all)
DEFAULT_PART_MB = 10.0  # a usual limit of mail and e-government portals


class _FileList(QListWidget):
    """A list put in order by dragging, where files of the computer can be dropped."""

    def __init__(self, dropped) -> None:
        super().__init__()
        self._dropped = dropped

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        if self.count():
            return
        painter = QPainter(self.viewport())
        painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(
            self.viewport().rect().adjusted(16, 8, -16, -8),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            self.tr("Arrastra aquí los archivos o una carpeta, o añádelos con los botones."),
        )

    @staticmethod
    def _files(event) -> list[str]:
        return [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._files(event):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self._files(event):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        files = self._files(event)
        if files:
            event.acceptProposedAction()
            self._dropped(files)
        else:
            super().dropEvent(event)

    def move_selected(self, step: int) -> None:
        """The picked ones, one place up (-1) or down (1)."""
        rows = sorted(self.row(item) for item in self.selectedItems())
        if not rows or (step < 0 and rows[0] == 0):
            return
        if step > 0 and rows[-1] == self.count() - 1:
            return
        for row in rows if step < 0 else reversed(rows):
            item = self.takeItem(row)
            self.insertItem(row + step, item)
            item.setSelected(True)


class MergeDialog(QDialog):
    """After ``exec()`` returns ``Accepted``: ``paths``, in the order chosen,
    and ``pages``: for each one, which of its pages go (None: all)."""

    def __init__(
        self,
        parent: QWidget | None = None,
        open_documents: list[tuple[Path, bool]] | None = None,
        first: list[Path] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Unir documentos"))
        self.setMinimumSize(640, 460)
        self.open_documents = open_documents or []
        self.unsaved = {path for path, modified in self.open_documents if modified}

        explanation = QLabel(
            self.tr(
                "Se juntan en un PDF nuevo, en el orden de la lista (arrastra para cambiarlo). "
                "Valen PDF, fotos, Word y lo demás que abre el programa. Cada uno queda como "
                "un apartado del índice. Los originales no se tocan."
            )
        )
        explanation.setWordWrap(True)

        self.list = _FileList(self.add)
        self.list.setAccessibleName(self.tr("Documentos que se van a unir, en orden"))
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.model().rowsMoved.connect(lambda *_args: self._update_buttons())

        add = QPushButton(self.tr("&Añadir documentos…"))
        add.clicked.connect(self.choose_files)
        self.add_open_button = QPushButton(self.tr("Añadir los &abiertos"))
        self.add_open_button.setEnabled(bool(self.open_documents))
        self.add_open_button.clicked.connect(self.add_open)
        self.up_button = QPushButton(self.tr("&Subir"))
        self.up_button.clicked.connect(lambda: self.move_selected(-1))
        self.down_button = QPushButton(self.tr("&Bajar"))
        self.down_button.clicked.connect(lambda: self.move_selected(1))
        self.remove_button = QPushButton(self.tr("&Quitar"))
        self.remove_button.clicked.connect(self.remove_selected)
        self.by_name_button = QPushButton(self.tr("Por &nombre"))
        self.by_name_button.setToolTip(
            self.tr("Ordena la lista por el nombre: «Tema 2» va antes que «Tema 10»")
        )
        self.by_name_button.clicked.connect(self.sort_by_name)
        row = QHBoxLayout()
        for button in (
            add,
            self.add_open_button,
            self.up_button,
            self.down_button,
            self.by_name_button,
            self.remove_button,
        ):
            row.addWidget(button)
        row.addStretch(1)

        self.pages_edit = QLineEdit()
        self.pages_edit.setAccessibleName(self.tr("Páginas que entran del documento elegido"))
        self.pages_edit.setPlaceholderText(self.tr("Todas. O escribe cuáles: 1-5, 8, 12-"))
        self.pages_edit.textEdited.connect(self._pages_typed)
        pages_label = QLabel(self.tr("&Páginas del elegido:"))
        pages_label.setBuddy(self.pages_edit)
        pages_row = QHBoxLayout()
        pages_row.addWidget(pages_label)
        pages_row.addWidget(self.pages_edit, 1)

        self.note = QLabel()
        self.note.setObjectName("dialogNote")
        self.note.setWordWrap(True)

        self.buttons = QDialogButtonBox()
        self.merge_button = self.buttons.addButton(
            self.tr("Unir"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(explanation)
        layout.addWidget(self.list, 1)
        layout.addLayout(row)
        layout.addLayout(pages_row)
        layout.addWidget(self.note)
        layout.addWidget(self.buttons)
        self.add(first or [])
        self._update_buttons()

    @property
    def paths(self) -> list[Path]:
        return [Path(self.list.item(row).data(PATH_ROLE)) for row in range(self.list.count())]

    def _chosen_of(self, item: QListWidgetItem) -> list[int] | None:
        """The pages that go of a document (None: all). Raises ``PageRangeError``."""
        typed = item.data(PAGES_ROLE) or ""
        return parse_pages(typed, item.data(COUNT_ROLE)) if typed.strip() else None

    @property
    def pages(self) -> list[list[int] | None]:
        return [self._chosen_of(self.list.item(row)) for row in range(self.list.count())]

    @staticmethod
    def _look_at(path: Path) -> tuple[int, bool]:
        """How many pages it has (0: not known) and whether it is locked."""
        if other_formats.kind_of(path) != other_formats.PDF:
            return 0, False  # known once it is converted
        try:
            info = read_document_info(path)
        except (PdfOpenError, OSError):
            return 0, False
        return (0, True) if info.needs_password else (info.page_count, False)

    def _name(self, item: QListWidgetItem) -> None:
        path, count = Path(item.data(PATH_ROLE)), item.data(COUNT_ROLE)
        typed = (item.data(PAGES_ROLE) or "").strip()
        text = path.name
        if typed:
            text += "  —  " + self.tr("solo las páginas {0}").format(typed)
        elif count:
            text += "  —  " + (
                self.tr("1 página") if count == 1 else self.tr("{0} páginas").format(count)
            )
        elif item.data(LOCKED_ROLE):
            text += "  —  " + self.tr("con contraseña")
        text += f"  —  {path.parent}"
        if path in self.unsaved:
            text += self.tr("  (tiene cambios sin guardar: se une lo guardado)")
        item.setText(text)

    def add(self, paths) -> None:
        """Put documents at the end of the list. The same one may go twice."""
        for path in map(Path, paths):
            if path.suffix.lower() not in other_formats.open_suffixes():
                continue
            item = QListWidgetItem()
            item.setData(PATH_ROLE, str(path))
            count, locked = self._look_at(path)
            item.setData(COUNT_ROLE, count)
            item.setData(LOCKED_ROLE, locked)
            item.setToolTip(str(path))
            self._name(item)
            self.list.addItem(item)
        self._update_buttons()

    def _pages_typed(self, text: str) -> None:
        items = self.list.selectedItems()
        if len(items) == 1:
            items[0].setData(PAGES_ROLE, text)
            self._name(items[0])
        self._update_buttons()

    def sort_by_name(self) -> None:
        def key(item: QListWidgetItem) -> list:
            pieces = re.split(r"(\d+)", Path(item.data(PATH_ROLE)).name.casefold())
            return [(piece.isdigit(), int(piece) if piece.isdigit() else piece) for piece in pieces]

        items = [self.list.takeItem(0) for _row in range(self.list.count())]
        # A number and a word are never compared: they are at odd and even places.
        for item in sorted(items, key=key):
            self.list.addItem(item)
        self._update_buttons()

    def add_open(self) -> None:
        there = set(self.paths)
        self.add(path for path, _modified in self.open_documents if path not in there)

    def choose_files(self) -> None:
        chosen, _filter = QFileDialog.getOpenFileNames(
            self,
            self.tr("Elegir los documentos que se van a unir"),
            "",
            self.tr("Documentos y fotos ({0});;PDF (*.pdf);;Todos los archivos (*)").format(
                other_formats.open_filter()
            ),
        )
        self.add(chosen)

    def move_selected(self, step: int) -> None:
        self.list.move_selected(step)
        self._update_buttons()

    def remove_selected(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))
        self._update_buttons()

    def _update_buttons(self) -> None:
        count = self.list.count()
        self.merge_button.setEnabled(count >= 2)
        self.merge_button.setText(
            self.tr("Unir {0} documentos").format(count) if count >= 2 else self.tr("Unir")
        )
        picked = self.list.selectedItems()
        for button in (self.up_button, self.down_button, self.remove_button):
            button.setEnabled(bool(picked))
        self.by_name_button.setEnabled(count > 1)
        one = picked[0] if len(picked) == 1 else None
        self.pages_edit.setEnabled(one is not None and one.data(COUNT_ROLE) > 1)
        if not self.pages_edit.hasFocus() or one is None:
            self.pages_edit.setText((one.data(PAGES_ROLE) or "") if one is not None else "")
        wrong = self._wrong_pages()
        show_as(self.note, "dialogError" if wrong else "dialogNote")
        if wrong:
            self.merge_button.setEnabled(False)
            text = wrong
        elif count < 2:
            text = self.tr("Añade al menos dos documentos.")
        elif any(path in self.unsaved for path in self.paths):
            text = self.tr(
                "Hay documentos con cambios sin guardar: guárdalos antes si los quieres."
            )
        else:
            text = ""
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _wrong_pages(self) -> str:
        """Which document has pages typed that make no sense, if any."""
        for row in range(self.list.count()):
            item = self.list.item(row)
            try:
                self._chosen_of(item)
            except PageRangeError:
                return self.tr(
                    "No entiendo las páginas de «{0}», que tiene {1}. Escribe, por ejemplo: "
                    "1-5, 8, 12-"
                ).format(Path(item.data(PATH_ROLE)).name, item.data(COUNT_ROLE))
        return ""


class SplitDialog(QDialog):
    """After ``exec()`` returns ``Accepted``: ``parts`` (lists of pages,
    counting from 0), ``titles`` (section titles, or None) and ``folder``; or
    ``limit``, the bytes of each part at most, when it is cut by size."""

    def __init__(
        self,
        parent: QWidget | None,
        name: str,
        count: int,
        folder: Path,
        sections: list[tuple[str, list[int]]] | None = None,
        size: int = 1,
        weight: int = 0,
        megabytes: float = DEFAULT_PART_MB,
        has_password: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Dividir «{0}»").format(name))
        self.setMinimumWidth(520)
        self.count = count
        self.sections = sections or []
        self.folder = Path(folder)
        self.weight = weight  # bytes of the whole document

        explanation = QLabel(
            self.tr(
                "Se crea un documento nuevo por cada parte, con sus notas y su trozo del "
                "índice. El original no se toca. Tiene {0} páginas."
            ).format(count)
        )
        explanation.setWordWrap(True)

        self.way = QButtonGroup(self)
        self.every_button = QRadioButton(self.tr("Cada"))
        self.size_box = NumberBox()
        self.size_box.setRange(1, max(1, count))
        self.size_box.setValue(max(1, min(size, count)))
        self._name_size()
        self.size_box.valueChanged.connect(lambda _value: self._name_size())
        self.size_box.setAccessibleName(self.tr("Páginas de cada parte"))
        self.ranges_button = QRadioButton(self.tr("Por páginas:"))
        self.ranges_edit = QLineEdit()
        self.ranges_edit.setPlaceholderText(self.tr("Por ejemplo: 1-3, 4-10, 11-"))
        self.ranges_edit.setAccessibleName(self.tr("Páginas de cada parte, separadas por comas"))
        self.outline_button = QRadioButton(
            self.tr("Por los apartados principales del índice ({0})").format(len(self.sections))
            if self.sections
            else self.tr("Por los apartados del índice (este documento no tiene)")
        )
        self.outline_button.setEnabled(bool(self.sections))
        self.weight_button = QRadioButton(self.tr("Por tamaño, cada parte de hasta"))
        self.weight_button.setToolTip(
            self.tr(
                "Para un correo o una web que no admite archivos más grandes. En cada parte "
                "van todas las páginas que caben."
            )
        )
        self.megabytes_box = DecimalBox()
        self.megabytes_box.setDecimals(1)
        self.megabytes_box.setRange(0.1, 2000)
        self.megabytes_box.setStepType(QDoubleSpinBox.StepType.AdaptiveDecimalStepType)
        self.megabytes_box.setSuffix(" MB")
        self.megabytes_box.setValue(megabytes)
        self.megabytes_box.setAccessibleName(self.tr("Tamaño máximo de cada parte, en megas"))
        for button, value in (
            (self.every_button, EVERY),
            (self.ranges_button, RANGES),
            (self.outline_button, OUTLINE),
            (self.weight_button, SIZE),
        ):
            button.setProperty("way", value)
            self.way.addButton(button)
        (self.outline_button if self.sections else self.every_button).setChecked(True)

        grid = QGridLayout()
        grid.addWidget(self.every_button, 0, 0)
        grid.addWidget(self.size_box, 0, 1)
        grid.addWidget(self.ranges_button, 1, 0)
        grid.addWidget(self.ranges_edit, 1, 1)
        grid.addWidget(self.weight_button, 2, 0)
        grid.addWidget(self.megabytes_box, 2, 1)
        grid.addWidget(self.outline_button, 3, 0, 1, 2)
        grid.setColumnStretch(1, 1)

        self.folder_label = QLabel()
        self.folder_label.setWordWrap(True)
        change = QPushButton(self.tr("&Cambiar carpeta…"))
        change.setAutoDefault(False)  # the main one is «Dividir»
        change.setMinimumWidth(change.sizeHint().width())
        change.clicked.connect(self.choose_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(change)
        for box in (self.size_box, self.megabytes_box):
            box.setMinimumHeight(34)  # as tall as the field between them
        self.password_box = password_box(has_password)

        self.note = QLabel()
        self.note.setObjectName("dialogNote")
        self.note.setWordWrap(True)

        self.buttons = QDialogButtonBox()
        self.split_button = self.buttons.addButton(
            self.tr("Dividir"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(explanation)
        layout.addLayout(grid)
        layout.addLayout(folder_row)
        layout.addWidget(self.password_box)
        self.password_box.setVisible(has_password)
        layout.addWidget(self.note)
        layout.addWidget(self.buttons)

        self.way.buttonClicked.connect(lambda _button: self._update())
        self.size_box.valueChanged.connect(lambda _value: self._choose(self.every_button))
        self.ranges_edit.textEdited.connect(lambda _text: self._choose(self.ranges_button))
        self.megabytes_box.valueChanged.connect(lambda _value: self._choose(self.weight_button))
        self._show_folder()
        self._update()

    def _name_size(self) -> None:
        one = self.size_box.value() == 1
        self.size_box.setSuffix(self.tr(" página") if one else self.tr(" páginas"))

    @property
    def keep_password(self) -> bool:
        return not self.password_box.isHidden() and self.password_box.isChecked()

    @property
    def chosen_way(self) -> str:
        return self.way.checkedButton().property("way")

    def _choose(self, button: QRadioButton) -> None:
        button.setChecked(True)
        self._update()

    @property
    def limit(self) -> int | None:
        """The bytes of each part at most, or None if it is not cut by size."""
        if self.chosen_way != SIZE:
            return None
        return round(self.megabytes_box.value() * MEGABYTE)

    @property
    def parts(self) -> list[list[int]]:
        way = self.chosen_way
        if way == SIZE:  # known once they are written
            return []
        if way == OUTLINE:
            return [pages for _title, pages in self.sections]
        if way == RANGES:
            try:
                return parse_ranges(self.ranges_edit.text(), self.count)
            except ValueError:
                return []
        return every(self.count, self.size_box.value())

    @property
    def titles(self) -> list[str] | None:
        return [title for title, _pages in self.sections] if self.chosen_way == OUTLINE else None

    def choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Carpeta para las partes"), str(self.folder)
        )
        if chosen:
            self.folder = Path(chosen)
            self._show_folder()

    def _show_folder(self) -> None:
        self.folder_label.setText(self.tr("Se guardan en: {0}").format(self.folder))

    def _update(self) -> None:
        parts = self.parts
        limit = self.limit
        if limit is not None:
            small = 0 < self.weight <= limit
            text = (
                self.tr("El documento entero ya ocupa menos: {0}. No hace falta dividirlo.").format(
                    megabytes_text(self.weight)
                )
                if small
                else self.tr(
                    "El documento ocupa {0}. En cada parte van todas las páginas que caben."
                ).format(megabytes_text(self.weight))
            )
            self.note.setText(text)
            self.note.setVisible(True)
            self.split_button.setEnabled(not small)
            return
        if self.chosen_way == RANGES and self.ranges_edit.text().strip() and not parts:
            text = self.tr(
                "No entiendo esas páginas. Escribe trozos separados por comas, por "
                "ejemplo «1-3, 4-10, 11-» (del 1 al {0})."
            ).format(self.count)
        elif len(parts) == 1 and len(parts[0]) == self.count:
            text = self.tr("Así sale una sola parte igual que el original.")
            parts = []
        elif parts:
            text = self.tr("Saldrán {0} documentos.").format(len(parts))
        else:
            text = ""
        self.note.setText(text)
        self.note.setVisible(bool(text))
        self.split_button.setEnabled(bool(parts))


class InsertWhereDialog(QDialog):
    """Where the pages go. After ``exec()`` returns ``Accepted``: ``at``,
    the place the first of them takes (counting from 0), and ``theirs``: which
    pages go of the only PDF chosen, of ``their_count`` pages (None: all)."""

    def __init__(
        self,
        parent: QWidget | None,
        what: str,
        count: int,
        current: int,
        their_count: int = 0,
        at: int | None = None,
    ) -> None:
        super().__init__(parent)
        self.their_count = their_count
        self.setWindowTitle(self.tr("Insertar páginas"))
        self.count = count
        explanation = QLabel(self.tr("¿Dónde van {0}?").format(what))
        explanation.setWordWrap(True)
        self.after_current = QRadioButton(
            self.tr("Después de la página que estás leyendo ({0})").format(current + 1)
        )
        self.after_current.setProperty("at", current + 1)
        self.first = QRadioButton(self.tr("Al principio"))
        self.first.setProperty("at", 0)
        self.last = QRadioButton(self.tr("Al final"))
        self.last.setProperty("at", count)
        self.after_page = QRadioButton(self.tr("Después de la página:"))
        self.page_box = NumberBox()
        self.page_box.setRange(1, max(1, count))
        self.page_box.setValue(max(1, current + 1))
        self.page_box.setAccessibleName(self.tr("Número de página"))
        self.page_box.valueChanged.connect(lambda _value: self.after_page.setChecked(True))
        self.after_current.setChecked(True)
        if at is not None:  # said already: after the miniature picked
            (self.first if at == 0 else self.last if at == count else self.after_page).setChecked(
                True
            )
            if 0 < at < count:
                self.page_box.setValue(at)
        grid = QGridLayout()
        grid.addWidget(self.after_current, 0, 0, 1, 2)
        grid.addWidget(self.first, 1, 0, 1, 2)
        grid.addWidget(self.last, 2, 0, 1, 2)
        grid.addWidget(self.after_page, 3, 0)
        grid.addWidget(self.page_box, 3, 1)
        grid.setColumnStretch(1, 1)
        # Two groups: where they go and which ones are asked apart.
        where = QButtonGroup(self)
        for button in (self.after_current, self.first, self.last, self.after_page):
            where.addButton(button)
        self.all_theirs = QRadioButton(self.tr("Todas ({0})").format(their_count))
        self.some_theirs = QRadioButton(self.tr("Solo estas:"))
        self.theirs_edit = QLineEdit()
        self.theirs_edit.setPlaceholderText(self.tr("Por ejemplo: 1-5, 8, 12-"))
        self.theirs_edit.setAccessibleName(self.tr("Páginas que se insertan"))
        which = QButtonGroup(self)
        which.addButton(self.all_theirs)
        which.addButton(self.some_theirs)
        self.all_theirs.setChecked(True)
        self.theirs_edit.textEdited.connect(lambda _text: self.some_theirs.setChecked(True))
        self.theirs_edit.textEdited.connect(lambda _text: self._update())
        which.buttonToggled.connect(lambda _button, on: on and self._update())
        self.note = QLabel()
        self.note.setObjectName("dialogError")
        self.note.setWordWrap(True)
        buttons = QDialogButtonBox()
        self.go_button = buttons.addButton(
            self.tr("Insertar"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(explanation)
        layout.addLayout(grid)
        self.which_box = QWidget()
        which_layout = QVBoxLayout(self.which_box)
        which_layout.setContentsMargins(0, 8, 0, 0)
        which_layout.addWidget(QLabel(self.tr("¿Cuáles?")))
        which_layout.addWidget(self.all_theirs)
        row = QHBoxLayout()
        row.addWidget(self.some_theirs)
        row.addWidget(self.theirs_edit, 1)
        which_layout.addLayout(row)
        self.which_box.setVisible(their_count > 1)
        layout.addWidget(self.which_box)
        layout.addWidget(self.note)
        layout.addWidget(buttons)
        self._update()

    @property
    def theirs(self) -> list[int] | None:
        """None: all of them. Raises ``PageRangeError``."""
        if self.their_count < 2 or self.all_theirs.isChecked():
            return None
        return parse_pages(self.theirs_edit.text(), self.their_count)

    def _update(self) -> None:
        text, right = "", True
        try:
            _ = self.theirs
        except PageRangeError:
            right = False
            if self.theirs_edit.text().strip():
                text = self.tr(
                    "No entiendo esas páginas. Escribe, por ejemplo: 1-5, 8, 12- (tiene {0})."
                ).format(self.their_count)
        self.note.setText(text)
        self.note.setVisible(bool(text))
        self.go_button.setEnabled(right)

    @property
    def at(self) -> int:
        if self.after_page.isChecked():
            return self.page_box.value()
        for button in (self.after_current, self.first, self.last):
            if button.isChecked():
                return int(button.property("at"))
        return self.count


IMAGES = "imagenes"
TEXT = "texto"
WORD = "word"
EXCEL = "excel"
POWERPOINT = "powerpoint"
PICTURES = "fotos"  # the pictures inside the document


class ExportDialog(QDialog):
    """What to take out of the document and which pages. After ``exec()``
    returns ``Accepted``: ``what`` (IMAGES, TEXT, WORD, POWERPOINT, EXCEL or
    PICTURES), ``pages`` (counting from 0), ``kind``, ``resolution`` and
    ``annotations`` for pictures, ``word_annotations``
    and ``keep_pages`` for Word, and ``slide_annotations`` for PowerPoint."""

    def __init__(
        self,
        parent: QWidget | None,
        count: int,
        current: int,
        picked: list[int],
        remembered: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Exportar"))
        self.count = count
        self.picked = sorted(picked)
        remembered = remembered or {}

        self.as_images = QRadioButton(self.tr("Las páginas como &imagen"))
        self.as_text = QRadioButton(self.tr("El &texto, en un archivo de texto"))
        self.as_word = QRadioButton(self.tr("Un documento de &Word (.docx) para editarlo"))
        self.as_slides = QRadioButton(
            self.tr("Una presentación de &PowerPoint (.pptx) para editarla")
        )
        self.as_slides.setToolTip(
            self.tr(
                "Cada página en una diapositiva, con sus textos, imágenes, tablas y dibujos "
                "sueltos, para cambiarlos o moverlos."
            )
        )
        self.as_excel = QRadioButton(self.tr("Las &tablas, en un libro de Excel (.xlsx)"))
        self.as_excel.setToolTip(
            self.tr("Cada tabla en una hoja, con sus números y fechas listos para sumar y ordenar.")
        )
        self.as_pictures = QRadioButton(
            self.tr("Las &fotos e imágenes que lleva dentro, con su calidad original")
        )
        self.as_pictures.setToolTip(
            self.tr("Cada una en su archivo. Las que se repiten, como un logotipo, salen una vez.")
        )
        chosen = {
            TEXT: self.as_text,
            WORD: self.as_word,
            POWERPOINT: self.as_slides,
            EXCEL: self.as_excel,
            PICTURES: self.as_pictures,
        }.get(remembered.get("what"))
        (chosen or self.as_images).setChecked(True)

        self.word_annotations_box = QCheckBox(
            self.tr("Con mis &subrayados y mis textos escritos en la página")
        )
        self.word_annotations_box.setChecked(bool(remembered.get("word_annotations", True)))
        self.keep_pages_box = QCheckBox(self.tr("Cada página del PDF &empieza una página de Word"))
        self.keep_pages_box.setToolTip(
            self.tr(
                "Sin marcar, el texto sigue de una página a otra y Word lo reparte al editarlo."
            )
        )
        self.keep_pages_box.setChecked(bool(remembered.get("keep_pages", False)))
        word_options = QVBoxLayout()
        word_options.addWidget(self.word_annotations_box)
        word_options.addWidget(self.keep_pages_box)
        word_options.setContentsMargins(24, 0, 0, 0)
        self.word_options = QWidget()
        self.word_options.setLayout(word_options)
        self.as_word.toggled.connect(self.word_options.setEnabled)
        self.word_options.setEnabled(self.as_word.isChecked())

        self.slide_annotations_box = QCheckBox(
            self.tr("Con mis subrayados, textos y di&bujos de la página")
        )
        self.slide_annotations_box.setChecked(bool(remembered.get("slide_annotations", True)))
        slide_options = QVBoxLayout()
        slide_options.addWidget(self.slide_annotations_box)
        slide_options.setContentsMargins(24, 0, 0, 0)
        self.slide_options = QWidget()
        self.slide_options.setLayout(slide_options)
        self.as_slides.toggled.connect(self.slide_options.setEnabled)
        self.slide_options.setEnabled(self.as_slides.isChecked())

        self.kind_box = QComboBox()
        self.kind_box.setAccessibleName(self.tr("Formato de la imagen"))
        self.kind_box.addItem(self.tr("PNG (nítida, para documentos)"), PNG)
        self.kind_box.addItem(self.tr("JPG (ocupa menos, para fotos)"), JPEG)
        self.kind_box.setCurrentIndex(max(0, self.kind_box.findData(remembered.get("kind", PNG))))
        self.resolution_box = QComboBox()
        self.resolution_box.setAccessibleName(self.tr("Resolución"))
        names = {
            96: self.tr("Pantalla (96 ppp)"),
            150: self.tr("Normal (150 ppp)"),
            300: self.tr("Alta, para imprimir (300 ppp)"),
        }
        for resolution in RESOLUTIONS:
            self.resolution_box.addItem(names[resolution], resolution)
        self.resolution_box.setCurrentIndex(
            max(0, self.resolution_box.findData(remembered.get("resolution", 150)))
        )
        self.annotations_box = QCheckBox(
            self.tr("Con mis &anotaciones (subrayados, notas, dibujos)")
        )
        self.annotations_box.setChecked(bool(remembered.get("annotations", True)))
        image_options = QGridLayout()
        kind_label = QLabel(self.tr("&Formato:"))
        kind_label.setBuddy(self.kind_box)
        resolution_label = QLabel(self.tr("&Resolución:"))
        resolution_label.setBuddy(self.resolution_box)
        image_options.addWidget(kind_label, 0, 0)
        image_options.addWidget(self.kind_box, 0, 1)
        image_options.addWidget(resolution_label, 1, 0)
        image_options.addWidget(self.resolution_box, 1, 1)
        image_options.addWidget(self.annotations_box, 2, 0, 1, 2)
        image_options.setContentsMargins(24, 0, 0, 0)
        self.image_options = QWidget()
        self.image_options.setLayout(image_options)
        self.as_images.toggled.connect(self.image_options.setEnabled)
        self.image_options.setEnabled(self.as_images.isChecked())

        self.current_page = QRadioButton(
            self.tr("La página que estás leyendo ({0})").format(current + 1)
        )
        self.current_page.setProperty("pages", [current])
        self.picked_pages = QRadioButton(
            self.tr("Las {0} páginas elegidas en las miniaturas").format(len(self.picked))
        )
        self.picked_pages.setProperty("pages", self.picked)
        self.picked_pages.setVisible(len(self.picked) > 1)
        self.all_pages = QRadioButton(self.tr("Todas ({0})").format(count))
        self.all_pages.setProperty("pages", list(range(count)))
        self.these_pages = QRadioButton(self.tr("Estas:"))
        self.ranges_edit = QLineEdit()
        self.ranges_edit.setPlaceholderText(self.tr("por ejemplo 1-3, 7"))
        self.ranges_edit.setAccessibleName(self.tr("Páginas que se exportan"))
        self.ranges_edit.textEdited.connect(lambda _text: self.these_pages.setChecked(True))
        (self.picked_pages if len(self.picked) > 1 else self.current_page).setChecked(True)
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet("color: palette(link);")
        pages_grid = QGridLayout()
        pages_grid.addWidget(self.current_page, 0, 0, 1, 2)
        pages_grid.addWidget(self.picked_pages, 1, 0, 1, 2)
        pages_grid.addWidget(self.all_pages, 2, 0, 1, 2)
        pages_grid.addWidget(self.these_pages, 3, 0)
        pages_grid.addWidget(self.ranges_edit, 3, 1)
        pages_grid.setColumnStretch(1, 1)
        what_group = QButtonGroup(self)
        what_group.addButton(self.as_images)
        what_group.addButton(self.as_text)
        what_group.addButton(self.as_word)
        what_group.addButton(self.as_slides)
        what_group.addButton(self.as_excel)
        what_group.addButton(self.as_pictures)
        pages_group = QButtonGroup(self)
        for button in (self.current_page, self.picked_pages, self.all_pages, self.these_pages):
            pages_group.addButton(button)

        buttons = QDialogButtonBox()
        buttons.addButton(self.tr("Exportar"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr("¿Qué quieres sacar?")))
        layout.addWidget(self.as_images)
        layout.addWidget(self.image_options)
        layout.addWidget(self.as_text)
        layout.addWidget(self.as_word)
        layout.addWidget(self.word_options)
        layout.addWidget(self.as_slides)
        layout.addWidget(self.slide_options)
        layout.addWidget(self.as_excel)
        layout.addWidget(self.as_pictures)
        layout.addSpacing(8)
        layout.addWidget(QLabel(self.tr("¿De qué páginas?")))
        layout.addLayout(pages_grid)
        layout.addWidget(self.problem)
        layout.addWidget(buttons)

    def choose_all_pages(self) -> None:
        """Start with the whole document, unless some pages were picked."""
        if not self.picked_pages.isChecked():
            self.all_pages.setChecked(True)

    @property
    def what(self) -> str:
        if self.as_word.isChecked():
            return WORD
        if self.as_slides.isChecked():
            return POWERPOINT
        if self.as_excel.isChecked():
            return EXCEL
        if self.as_pictures.isChecked():
            return PICTURES
        return TEXT if self.as_text.isChecked() else IMAGES

    @property
    def kind(self) -> str:
        kind = self.kind_box.currentData()
        return kind if kind in IMAGE_KINDS else PNG

    @property
    def resolution(self) -> int:
        return int(self.resolution_box.currentData())

    @property
    def annotations(self) -> bool:
        return self.annotations_box.isChecked()

    @property
    def pages(self) -> list[int]:
        """The pages chosen, counting from 0 (empty if what is written is wrong)."""
        if self.these_pages.isChecked():
            try:
                parts = parse_ranges(self.ranges_edit.text(), self.count)
            except ValueError:
                return []
            return sorted({page for part in parts for page in part})
        for button in (self.current_page, self.picked_pages, self.all_pages):
            if button.isChecked():
                return list(button.property("pages"))
        return []

    def remembered(self) -> dict:
        """The choices to offer again next time."""
        return {
            "what": self.what,
            "kind": self.kind,
            "resolution": self.resolution,
            "annotations": self.annotations,
            "word_annotations": self.word_annotations_box.isChecked(),
            "keep_pages": self.keep_pages_box.isChecked(),
            "slide_annotations": self.slide_annotations_box.isChecked(),
        }

    def accept(self) -> None:
        if not self.pages:
            self.problem.setText(
                self.tr("Escribe las páginas así: 1-3, 7 (del 1 al {0}).").format(self.count)
            )
            self.ranges_edit.setFocus()
            return
        super().accept()


class CompressDialog(QDialog):
    """How much to compress. After ``exec()`` returns ``Accepted``: ``level``
    (NORMAL or STRONG)."""

    def __init__(
        self, parent: QWidget | None, size: str, signed: bool, level: str = NORMAL
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Comprimir"))
        explanation = QLabel(
            self.tr(
                "Ahora ocupa {0}. Se crea una copia que ocupa menos; el documento no cambia."
            ).format(size)
        )
        explanation.setWordWrap(True)
        self.normal = QRadioButton(self.tr("&Normal: todo se ve exactamente igual"))
        self.strong = QRadioButton(
            self.tr("&Fuerte: las fotos y las páginas escaneadas pierden algo de nitidez")
        )
        strong_note = QLabel(
            self.tr(
                "Se quedan a 150 ppp: se leen e imprimen bien, pero al ampliar mucho se "
                "nota. Es la que más reduce en documentos escaneados."
            )
        )
        strong_note.setWordWrap(True)
        strong_note.setContentsMargins(24, 0, 0, 0)
        (self.strong if level == STRONG else self.normal).setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.normal)
        group.addButton(self.strong)
        self.signed_note = QLabel(
            self.tr(
                "Este documento está firmado con certificado: en la copia las firmas ya "
                "no serán válidas. Si hay que enviarlo firmado, comprímelo antes de firmar."
            )
        )
        self.signed_note.setWordWrap(True)
        self.signed_note.setStyleSheet("color: palette(link);")
        self.signed_note.setVisible(signed)
        buttons = QDialogButtonBox()
        buttons.addButton(self.tr("Comprimir"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(explanation)
        layout.addWidget(self.normal)
        layout.addWidget(self.strong)
        layout.addWidget(strong_note)
        layout.addWidget(self.signed_note)
        layout.addWidget(buttons)

    @property
    def level(self) -> str:
        return STRONG if self.strong.isChecked() else NORMAL


class AuthorPasswordDialog(QDialog):
    """Taking off a protection that opens but does not let everything be done:
    it needs the author's password. After ``Accepted``: ``password``."""

    def __init__(self, parent: QWidget | None, is_right, signed: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Contraseña"))
        self._is_right = is_right
        explanation = QLabel(
            self.tr(
                "Quien hizo este documento lo protegió para que no se pueda imprimir, "
                "copiar o cambiar del todo. Si tienes su contraseña de autor, se crea una copia "
                "sin esa protección; el documento no cambia."
            )
        )
        explanation.setWordWrap(True)
        self.edit = QLineEdit()
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.setAccessibleName(self.tr("Contraseña de autor"))
        label = QLabel(self.tr("Contraseña de &autor:"))
        label.setBuddy(self.edit)
        show = QCheckBox(self.tr("&Mostrar lo que escribo"))
        show.toggled.connect(
            lambda on: self.edit.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
            )
        )
        signed_note = QLabel(
            self.tr(
                "Este documento está firmado con certificado: en la copia las firmas ya "
                "no serán válidas. Puedes firmar la copia después."
            )
        )
        signed_note.setWordWrap(True)
        signed_note.setVisible(signed)
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet("color: palette(link);")
        buttons = QDialogButtonBox()
        buttons.addButton(self.tr("Crear la copia"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        for widget in (explanation, label, self.edit, show, signed_note, self.problem, buttons):
            layout.addWidget(widget)

    @property
    def password(self) -> str:
        return self.edit.text()

    def accept(self) -> None:
        if not self._is_right(self.password):
            self.problem.setText(self.tr("Esa no es la contraseña de autor de este documento."))
            self.edit.selectAll()
            self.edit.setFocus()
            return
        super().accept()


class ProtectDialog(QDialog):
    """Put a password on the document, or take it off or change it if it has
    one. After ``exec()`` returns ``Accepted``: ``password`` (the new one, or
    "" to take it off) and ``forbidden``: what the copy asks not to be done,
    if it opens without the password (empty if it asks for it)."""

    def __init__(self, parent: QWidget | None, has_password: bool, signed: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Contraseña"))
        self.has_password = has_password
        self.take_off = QRadioButton(self.tr("&Quitar la contraseña"))
        self.change = QRadioButton(self.tr("&Cambiarla por otra"))
        group = QButtonGroup(self)
        group.addButton(self.take_off)
        group.addButton(self.change)
        self.take_off.setChecked(True)
        self.take_off.setVisible(has_password)
        self.change.setVisible(has_password)
        if has_password:
            intro = self.tr(
                "Este documento pide contraseña al abrirlo. Se crea una copia con lo que "
                "elijas; el documento no cambia."
            )
        else:
            intro = self.tr(
                "Se crea una copia protegida; el documento no cambia. ¿Cómo quieres protegerla?"
            )
        explanation = QLabel(intro)
        explanation.setWordWrap(True)
        self.to_open = QRadioButton(self.tr("Que pida la contraseña para &abrirla"))
        open_note = QLabel(
            self.tr(
                "La protección de verdad: sin la contraseña no se puede leer. Quien la sepa "
                "puede hacer de todo con la copia."
            )
        )
        self.to_restrict = QRadioButton(self.tr("Que se abra sin contraseña, pero no &deje:"))
        self.forbid_boxes = {
            PRINT: QCheckBox(self.tr("&Imprimirla")),
            COPY: QCheckBox(self.tr("C&opiar su texto y sus imágenes")),
            CHANGE: QCheckBox(self.tr("Cam&biarla o anotarla")),
            FILL: QCheckBox(self.tr("&Rellenar su formulario")),
        }
        restrict_note = QLabel(
            self.tr(
                "Es una protección débil: Adobe Reader y los navegadores la respetan, pero hay "
                "programas que no, y siempre se puede hacer una foto. Para algo privado, usa la "
                "de arriba. La contraseña sirve para quitarla después."
            )
        )
        how = QVBoxLayout()
        how.setContentsMargins(0, 0, 0, 0)
        how.addWidget(self.to_open)
        how.addWidget(open_note)
        how.addWidget(self.to_restrict)
        for action, box in self.forbid_boxes.items():
            box.setChecked(action != FILL)
            box.setEnabled(False)
            self.to_restrict.toggled.connect(box.setEnabled)
            row = QHBoxLayout()
            row.setContentsMargins(24, 0, 0, 0)
            row.addWidget(box)
            how.addLayout(row)
        how.addWidget(restrict_note)
        for note in (open_note, restrict_note):
            note.setWordWrap(True)
            note.setContentsMargins(24, 0, 0, 0)
        for widget in (
            self.to_open,
            open_note,
            self.to_restrict,
            *self.forbid_boxes.values(),
            restrict_note,
        ):
            widget.setVisible(not has_password)
        self.setMinimumWidth(460)
        self.to_open.setChecked(True)
        self.first = QLineEdit()
        self.first.setEchoMode(QLineEdit.EchoMode.Password)
        self.first.setAccessibleName(self.tr("Contraseña nueva"))
        self.second = QLineEdit()
        self.second.setEchoMode(QLineEdit.EchoMode.Password)
        self.second.setAccessibleName(self.tr("Repite la contraseña"))
        self.show_box = QCheckBox(self.tr("&Mostrar lo que escribo"))
        self.show_box.toggled.connect(self._show)
        fields = QGridLayout()
        first_label = QLabel(self.tr("Contraseña &nueva:"))
        first_label.setBuddy(self.first)
        second_label = QLabel(self.tr("&Repítela:"))
        second_label.setBuddy(self.second)
        fields.addWidget(first_label, 0, 0)
        fields.addWidget(self.first, 0, 1)
        fields.addWidget(second_label, 1, 0)
        fields.addWidget(self.second, 1, 1)
        fields.addWidget(self.show_box, 2, 1)
        if has_password:
            fields.setContentsMargins(24, 0, 0, 0)
        self.fields = QWidget()
        self.fields.setLayout(fields)
        self.fields.setEnabled(not has_password)
        self.change.toggled.connect(self.fields.setEnabled)
        self.change.toggled.connect(lambda on: on and self.first.setFocus())
        for edit in (self.first, self.second):
            edit.textEdited.connect(lambda _text: self.change.setChecked(True))
        self.warning = warning = QLabel(
            self.tr(
                "Apúntala en un sitio seguro: si se olvida, nadie puede abrir la copia, "
                "tampoco este programa."
            )
        )
        warning.setWordWrap(True)
        self.to_restrict.toggled.connect(warning.setHidden)
        warning.setHidden(has_password)  # taking it off, there is none to write down
        self.change.toggled.connect(warning.setVisible)
        self.signed_note = QLabel(
            self.tr(
                "Este documento está firmado con certificado: en la copia las firmas ya "
                "no serán válidas. Puedes firmar la copia después."
            )
        )
        self.signed_note.setWordWrap(True)
        self.signed_note.setStyleSheet("color: palette(link);")
        self.signed_note.setVisible(signed)
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet("color: palette(link);")
        buttons = QDialogButtonBox()
        buttons.addButton(self.tr("Crear la copia"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(explanation)
        layout.addLayout(how)  # not in a widget: the wrapped notes would be cut
        layout.addWidget(self.take_off)
        layout.addWidget(self.change)
        layout.addWidget(self.fields)
        layout.addWidget(warning)
        layout.addWidget(self.signed_note)
        layout.addWidget(self.problem)
        layout.addWidget(buttons)
        if not has_password:
            self.first.setFocus()

    def _show(self, shown: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if shown else QLineEdit.EchoMode.Password
        self.first.setEchoMode(mode)
        self.second.setEchoMode(mode)

    @property
    def removing(self) -> bool:
        return self.has_password and self.take_off.isChecked()

    @property
    def password(self) -> str:
        return "" if self.removing else self.first.text()

    @property
    def forbidden(self) -> tuple[str, ...]:
        if self.has_password or not self.to_restrict.isChecked():
            return ()
        return tuple(action for action, box in self.forbid_boxes.items() if box.isChecked())

    def accept(self) -> None:
        if self.to_restrict.isChecked() and not self.has_password and not self.forbidden:
            self.problem.setText(self.tr("Marca al menos una cosa que no deje hacer."))
            return
        if not self.removing:
            if len(self.first.text()) < MIN_LENGTH:
                self.problem.setText(
                    self.tr("La contraseña tiene que tener al menos {0} caracteres.").format(
                        MIN_LENGTH
                    )
                )
                self.first.setFocus()
                return
            if self.first.text() != self.second.text():
                self.problem.setText(self.tr("Las dos contraseñas no son iguales."))
                self.second.setFocus()
                return
        super().accept()


class ReplaceDialog(QDialog):
    """«Sustituir páginas»: which pages go and which of the other PDF take
    their place. After ``exec()`` returns ``Accepted``: ``first`` and ``last``
    (of this document) and ``theirs`` (pages of the other one), from 0."""

    def __init__(
        self, parent: QWidget | None, name: str, count: int, current: int, other_count: int
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Sustituir páginas"))
        self.count, self.other_count = count, other_count
        self.from_box = self._page_box(count, current + 1, self.tr("Primera página que se quita"))
        self.to_box = self._page_box(count, current + 1, self.tr("Última página que se quita"))
        self.their_from = self._page_box(other_count, 1, self.tr("Primera página que se pone"))
        self.their_to = self._page_box(
            other_count, min(other_count, 1), self.tr("Última página que se pone")
        )
        grid = QGridLayout()
        grid.addWidget(QLabel(self.tr("Quitar de este documento las páginas")), 0, 0)
        grid.addWidget(self.from_box, 0, 1)
        grid.addWidget(QLabel(self.tr("a")), 0, 2)
        grid.addWidget(self.to_box, 0, 3)
        grid.addWidget(QLabel(self.tr("y poner las páginas de «{0}»").format(name)), 1, 0)
        grid.addWidget(self.their_from, 1, 1)
        grid.addWidget(QLabel(self.tr("a")), 1, 2)
        grid.addWidget(self.their_to, 1, 3)
        note = QLabel(
            self.tr(
                "Las notas y subrayados de las páginas quitadas se van con ellas. "
                "Deshacer (Ctrl+Z) las devuelve."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        self.problem = QLabel()
        self.problem.setObjectName("dialogError")
        self.problem.setWordWrap(True)
        self.problem.hide()
        buttons = QDialogButtonBox()
        buttons.addButton(self.tr("Sustituir"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(grid)
        layout.addWidget(note)
        layout.addWidget(self.problem)
        layout.addWidget(buttons)

    def _page_box(self, count: int, value: int, name: str) -> QSpinBox:
        box = NumberBox()
        box.setRange(1, max(1, count))
        box.setValue(max(1, min(value, count)))
        box.setAccessibleName(name)
        return box

    @property
    def first(self) -> int:
        return min(self.from_box.value(), self.to_box.value()) - 1

    @property
    def last(self) -> int:
        return max(self.from_box.value(), self.to_box.value()) - 1

    @property
    def theirs(self) -> list[int]:
        start, end = sorted((self.their_from.value(), self.their_to.value()))
        return list(range(start - 1, end))

    def accept(self) -> None:
        if self.last - self.first + 1 >= self.count:
            self.problem.setText(
                self.tr(
                    "No se pueden sustituir todas las páginas: para eso, abre el otro documento."
                )
            )
            self.problem.show()
            return
        super().accept()


INTERLEAVE = "intercalar"
REVERSE = "invertir"


class ReorderDialog(QDialog):
    """«Intercalar caras escaneadas»: put the pages in the order of the paper.
    After ``exec()`` returns ``Accepted``: ``way`` (INTERLEAVE or REVERSE) and
    ``backs_reversed``."""

    def __init__(self, parent: QWidget | None, count: int) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Intercalar caras escaneadas"))
        self.interleave = QRadioButton(
            self.tr("&Intercalar: primero están todas las caras de delante y después las de detrás")
        )
        self.backs_reversed = QCheckBox(
            self.tr("Las de &detrás van de la última a la primera (diste la vuelta al montón)")
        )
        self.backs_reversed.setChecked(True)
        self.reverse = QRadioButton(self.tr("Dar la &vuelta al orden: la última página primero"))
        self.interleave.setChecked(True)
        self.interleave.toggled.connect(self.backs_reversed.setEnabled)
        note = QLabel(
            self.tr(
                "Para un escáner que solo lee una cara: escanea las de delante, da la "
                "vuelta al montón y escanea las de detrás en el mismo documento."
            )
            if count % 2 == 0
            else self.tr(
                "El documento tiene {0} páginas: la última de delante se queda sin su "
                "cara de detrás."
            ).format(count)
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        buttons = QDialogButtonBox()
        buttons.addButton(self.tr("Ordenar"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.interleave)
        backs = QHBoxLayout()
        backs.setContentsMargins(24, 0, 0, 0)
        backs.addWidget(self.backs_reversed)
        layout.addLayout(backs)
        layout.addWidget(self.reverse)
        layout.addWidget(note)
        layout.addWidget(buttons)

    @property
    def way(self) -> str:
        return INTERLEAVE if self.interleave.isChecked() else REVERSE


class SplitPagesDialog(QDialog):
    """«Partir páginas dobles»: which pages and where. After ``exec()`` returns
    ``Accepted``: ``pages`` and ``by_fold``."""

    def __init__(
        self, parent: QWidget | None, wide: list[int], current: int, count: int | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Partir páginas dobles"))
        self.wide, self.current = wide, current
        self.count = count if count is not None else max([current, *wide]) + 1
        self.all_wide = QRadioButton(
            self.tr("&Todas las que son más anchas que altas ({0})").format(len(wide))
        )
        self.this_page = QRadioButton(self.tr("Solo es&ta página ({0})").format(current + 1))
        self.these = QRadioButton(self.tr("&Estas páginas:"))
        self.these_edit = QLineEdit()
        self.these_edit.setPlaceholderText(self.tr("Por ejemplo: 1-5, 8, 12-"))
        self.these_edit.setAccessibleName(self.tr("Páginas que se parten"))
        self.these_edit.textEdited.connect(lambda _text: self.these.setChecked(True))
        self.these_edit.textEdited.connect(lambda _text: self._update())
        self.all_wide.setEnabled(bool(wide))
        (self.all_wide if wide else self.this_page).setChecked(True)
        for button in (self.all_wide, self.this_page, self.these):
            button.toggled.connect(lambda _on: self._update())
        self.fold = QCheckBox(self.tr("&Buscar el pliegue en cada una (si no, justo por la mitad)"))
        self.fold.setChecked(True)
        note = QLabel(
            self.tr(
                "Para un libro escaneado abierto: de cada hoja salen dos páginas, primero la "
                "izquierda y después la derecha. No pierde calidad, y lo que hayas escrito va "
                "con su mitad. Si las hojas salen tumbadas, gíralas antes."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        self.problem = QLabel()
        self.problem.setObjectName("dialogError")
        self.problem.setWordWrap(True)
        buttons = QDialogButtonBox()
        self.go_button = buttons.addButton(
            self.tr("Partir"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.all_wide)
        layout.addWidget(self.this_page)
        row = QHBoxLayout()
        row.addWidget(self.these)
        row.addWidget(self.these_edit, 1)
        layout.addLayout(row)
        for widget in (self.fold, note, self.problem, buttons):
            layout.addWidget(widget)
        self._update()

    @property
    def pages(self) -> list[int]:
        if self.all_wide.isChecked():
            return list(self.wide)
        if self.this_page.isChecked():
            return [self.current]
        try:
            return sorted(parse_pages(self.these_edit.text(), self.count))
        except PageRangeError:
            return []

    def _update(self) -> None:
        pages = self.pages
        self.go_button.setEnabled(bool(pages))
        wrong = not pages and bool(self.these_edit.text().strip())
        self.problem.setText(
            self.tr("No entiendo esas páginas. Escribe, por ejemplo: 1-5, 8, 12-") if wrong else ""
        )
        self.problem.setVisible(wrong)

    @property
    def by_fold(self) -> bool:
        return self.fold.isChecked()


class ResizeDialog(QDialog):
    """«Cambiar el tamaño de las páginas»: which paper and which pages. After
    ``exec()`` returns ``Accepted``: ``size`` (points, upright) and ``pages``."""

    def __init__(
        self,
        parent: QWidget | None,
        count: int,
        current: int,
        picked: list[int] | None = None,
    ) -> None:
        from app.core.properties import PAPER

        super().__init__(parent)
        self.setWindowTitle(self.tr("Cambiar el tamaño de las páginas"))
        self.count, self.current = count, current
        self.paper_box = QComboBox()
        self.paper_box.setAccessibleName(self.tr("Tamaño del papel"))
        for name in ("A4", "A3", "A5", "Carta", "Legal"):
            width, height = PAPER[name]
            millimetres = f"{round(width * 25.4 / 72)} × {round(height * 25.4 / 72)} mm"
            self.paper_box.addItem(f"{name} ({millimetres})", (float(width), float(height)))
        self.paper_box.addItem(self.tr("Otro tamaño…"), None)
        self.width_box, self.height_box = DecimalBox(), DecimalBox()
        for box, name, value in (
            (self.width_box, self.tr("Ancho"), 21.0),
            (self.height_box, self.tr("Alto"), 29.7),
        ):
            box.setRange(2, 300)
            box.setDecimals(1)
            box.setSuffix(" cm")
            box.setValue(value)
            box.setAccessibleName(name)
        self.own_size = QWidget()
        own = QHBoxLayout(self.own_size)
        own.setContentsMargins(0, 0, 0, 0)
        own.addWidget(self.width_box)
        own.addWidget(QLabel(self.tr("de ancho  ×")))
        own.addWidget(self.height_box)
        own.addWidget(QLabel(self.tr("de alto")))
        own.addStretch(1)
        self.chooser = PageChooser(count, current, picked)
        if not picked or len(picked) < 2:
            self.chooser.all_button.setChecked(True)
        self.problem = QLabel()
        self.problem.setObjectName("dialogError")
        self.problem.setWordWrap(True)
        note = QLabel(
            self.tr(
                "Cada página se hace más grande o más pequeña, sin deformarse, y se centra "
                "en el papel nuevo; las tumbadas siguen tumbadas. Notas, enlaces y campos "
                "van con ella, y el texto se sigue pudiendo buscar."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        form = FormLayout()
        form.addRow(self.tr("&Papel:"), self.paper_box)
        form.addRow(self.tr("Medidas:"), self.own_size)
        buttons = QDialogButtonBox()
        self.go_button = buttons.addButton(
            self.tr("Cambiar"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.chooser)
        layout.addWidget(self.problem)
        layout.addWidget(note)
        layout.addWidget(buttons)

        def refresh() -> None:
            form.setRowVisible(self.own_size, self.paper_box.currentData() is None)
            self.problem.setText(self.chooser.problem())
            self.problem.setVisible(bool(self.chooser.problem()))
            self.go_button.setEnabled(bool(self.chooser.pages()))

        self.chooser.changed.connect(refresh)
        self.paper_box.currentIndexChanged.connect(lambda _index: refresh())
        refresh()

    @property
    def size(self) -> tuple[float, float]:
        known = self.paper_box.currentData()
        if known is not None:
            return known
        return (self.width_box.value() * 72 / 2.54, self.height_box.value() * 72 / 2.54)

    @property
    def pages(self) -> list[int]:
        return sorted(self.chooser.pages())
