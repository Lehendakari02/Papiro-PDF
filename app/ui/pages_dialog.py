"""Choosing pages: the pages picked in the miniatures, the one being read, all
of them or the ones typed. Used by «Eliminar», «Extraer», «Cambiar el tamaño»
and «Partir páginas dobles»."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from app.core.printing import PageRangeError, parse_pages


def show_as(label: QLabel, name: str) -> None:
    """Give a text the look of another kind («dialogNote», «dialogError»)."""
    if label.objectName() != name:
        label.setObjectName(name)
        label.style().unpolish(label)
        label.style().polish(label)


class PageChooser(QWidget):
    """``pages()`` gives the pages chosen, counting from 0, in the order
    typed; empty if what is typed makes no sense (``problem()`` says why)."""

    changed = Signal()

    def __init__(
        self,
        count: int,
        current: int,
        picked: list[int] | None = None,
        every: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._count, self._current = count, current
        self._picked = sorted(picked or [])
        self.picked_button = QRadioButton(
            self.tr("Las {0} páginas elegidas en las &miniaturas").format(len(self._picked))
        )
        self.picked_button.setVisible(len(self._picked) > 1)
        self.current_button = QRadioButton(
            self.tr("La página que estás &leyendo ({0})").format(current + 1)
        )
        self.all_button = QRadioButton(self.tr("&Todas ({0})").format(count))
        self.all_button.setVisible(every)
        self.these_button = QRadioButton(self.tr("&Estas páginas:"))
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(self.tr("Por ejemplo: 1-5, 8, 12-"))
        self.edit.setAccessibleName(self.tr("Páginas, separadas por comas"))
        self.edit.setToolTip(
            self.tr("Páginas sueltas o tramos, separados por comas. «12-» es de la 12 al final")
        )
        group = QButtonGroup(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for button in (self.picked_button, self.current_button, self.all_button):
            layout.addWidget(button)
        row = QHBoxLayout()
        row.addWidget(self.these_button)
        row.addWidget(self.edit, 1)
        layout.addLayout(row)
        for button in (
            self.picked_button,
            self.current_button,
            self.all_button,
            self.these_button,
        ):
            group.addButton(button)
        (self.picked_button if len(self._picked) > 1 else self.current_button).setChecked(True)
        group.buttonToggled.connect(lambda _button, on: on and self.changed.emit())
        self.these_button.clicked.connect(lambda _on: self.edit.setFocus())
        self.edit.textEdited.connect(self._typed)

    def _typed(self, _text: str) -> None:
        self.these_button.setChecked(True)  # typing pages means wanting those pages
        self.changed.emit()

    def type_pages(self, text: str) -> None:
        self.edit.setText(text)
        self._typed(text)

    def _read(self) -> list[int]:
        if self.picked_button.isChecked():
            return list(self._picked)
        if self.current_button.isChecked():
            return [self._current]
        if self.all_button.isChecked():
            return list(range(self._count))
        return parse_pages(self.edit.text(), self._count)

    def pages(self) -> list[int]:
        try:
            return self._read()
        except PageRangeError:
            return []

    def problem(self) -> str:
        """What is wrong with what is typed. Nothing typed yet is not wrong."""
        try:
            self._read()
        except PageRangeError as error:
            if error.reason == PageRangeError.OUT_OF_RANGE:
                return self.tr("«{0}» se sale del documento, que tiene {1} páginas.").format(
                    error.piece, self._count
                )
            if error.reason == PageRangeError.NOT_UNDERSTOOD:
                return self.tr("No entiendo «{0}». Escribe, por ejemplo: 1-5, 8, 12-").format(
                    error.piece
                )
        return ""


class _PagesDialog(QDialog):
    """A chooser, what will happen with those pages, and the button to do it."""

    def __init__(self, parent: QWidget | None, title: str, go: str, chooser: PageChooser) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        self.chooser = chooser
        self.note = QLabel()
        self.note.setObjectName("dialogNote")
        self.note.setWordWrap(True)
        self.buttons = QDialogButtonBox()
        self.go_button = self.buttons.addButton(go, QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(22, 18, 22, 18)
        self.body.setSpacing(10)
        self.body.addWidget(chooser)
        self.body.addWidget(self.note)
        self.body.addWidget(self.buttons)
        chooser.changed.connect(self.refresh)

    @property
    def pages(self) -> list[int]:
        return self.chooser.pages()

    def add_options(self, *widgets: QWidget) -> None:
        place = self.body.indexOf(self.note)
        for step, widget in enumerate(widgets):
            self.body.insertWidget(place + step, widget)

    def refresh(self) -> None:
        pages = self.pages
        problem = self.chooser.problem() or (self.wrong(pages) if pages else "")
        show_as(self.note, "dialogError" if problem else "dialogNote")
        self.note.setText(problem or (self.told(pages) if pages else ""))
        self.go_button.setEnabled(bool(pages) and not problem)

    def wrong(self, _pages: list[int]) -> str:
        return ""

    def told(self, _pages: list[int]) -> str:
        return ""


class DeletePagesDialog(_PagesDialog):
    """«Eliminar»: which pages. After ``Accepted``: ``pages``."""

    def __init__(self, parent: QWidget | None, count: int, current: int, picked: list[int]) -> None:
        self._count = count
        chooser = PageChooser(count, current, picked, every=False)
        super().__init__(parent, self.tr("Eliminar páginas"), self.tr("Eliminar"), chooser)
        self.refresh()

    def wrong(self, pages: list[int]) -> str:
        if len(pages) >= self._count:
            return self.tr(
                "No se pueden eliminar todas las páginas: el documento se quedaría vacío."
            )
        return ""

    def told(self, pages: list[int]) -> str:
        what = (
            self.tr("Se quita 1 página.")
            if len(pages) == 1
            else self.tr("Se quitan {0} páginas.").format(len(pages))
        )
        return (
            what
            + " "
            + self.tr(
                "El archivo no cambia hasta que guardes, y Deshacer (Ctrl+Z) las recupera, "
                "incluso después de guardar."
            )
        )


class ExtractPagesDialog(_PagesDialog):
    """«Extraer»: which pages and how. After ``Accepted``: ``pages`` (in the
    order typed), ``one_each``, ``take_away`` and ``keep_password``."""

    def __init__(
        self,
        parent: QWidget | None,
        count: int,
        current: int,
        picked: list[int],
        has_password: bool = False,
    ) -> None:
        self._count = count
        chooser = PageChooser(count, current, picked)
        super().__init__(parent, self.tr("Extraer páginas"), self.tr("Extraer"), chooser)
        self.one_each_box = QCheckBox(self.tr("Cada página en su &propio documento"))
        self.take_away_box = QCheckBox(self.tr("&Quitarlas después de este documento"))
        self.password_box = password_box(has_password)
        self.add_options(self.one_each_box, self.take_away_box, self.password_box)
        self.password_box.setVisible(has_password)
        self.one_each_box.toggled.connect(lambda _on: self.refresh())
        self.take_away_box.toggled.connect(lambda _on: self.refresh())
        self.refresh()

    @property
    def one_each(self) -> bool:
        return self.one_each_box.isChecked() and len(self.pages) > 1

    @property
    def take_away(self) -> bool:
        return self.take_away_box.isChecked()

    @property
    def keep_password(self) -> bool:
        return not self.password_box.isHidden() and self.password_box.isChecked()

    def refresh(self) -> None:
        self.one_each_box.setEnabled(len(self.pages) > 1)
        super().refresh()

    def wrong(self, pages: list[int]) -> str:
        if self.take_away and len(pages) >= self._count:
            return self.tr("No se pueden quitar todas: el documento se quedaría vacío.")
        return ""

    def told(self, pages: list[int]) -> str:
        if self.one_each:
            text = self.tr("Se crean {0} documentos nuevos.").format(len(pages))
        elif len(pages) == 1:
            text = self.tr("Se crea un documento nuevo con 1 página.")
        else:
            text = self.tr("Se crea un documento nuevo con {0} páginas, en ese orden.").format(
                len(pages)
            )
        if not self.take_away:
            text += " " + self.tr("Este no cambia.")
        return text


def password_box(on: bool) -> QCheckBox:
    """«The same password»: for the documents made from one that has it."""
    from PySide6.QtCore import QCoreApplication

    def tr(text: str) -> str:
        return QCoreApplication.translate("PageChooser", text)

    box = QCheckBox(tr("Con la misma &contraseña que este documento"))
    box.setToolTip(tr("Sin marcar, los documentos nuevos se abren sin contraseña"))
    box.setChecked(on)
    return box
