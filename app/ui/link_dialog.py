"""Asks where a link goes: to a web or an e-mail, to a page of the same
document, or to another document (and, if the user knows it, where in it)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.doc_links import DocLink
from app.core.link_orders import address_written
from app.core.outline import OutlineEntry
from app.core.page_links import PageLink
from app.ui.form_layout import FormLayout
from app.ui.number_box import NumberBox

PATH_ROLE = Qt.ItemDataRole.UserRole
WEB, PAGE, DOCUMENT = range(3)


@dataclass(frozen=True)
class LinkTarget:
    """Where a link goes without leaving this document: an address or, without
    one, a page (from 0) and how far down it."""

    address: str = ""
    page: int = -1
    top: float | None = None
    line: bool = True  # with a blue line under the words


class LinkDialog(QDialog):
    """``answer`` is a ``LinkTarget``, or (the other document, where in it), or
    None if cancelled. ``now``: the link that is being changed."""

    def __init__(
        self,
        words: str,
        open_documents: list[tuple[str, Path]],
        topics: list[tuple[str, Path]],
        start_folder: str = "",
        parent: QWidget | None = None,
        pages: int = 1,
        outline: list[OutlineEntry] | None = None,
        now: PageLink | DocLink | None = None,
    ) -> None:
        super().__init__(parent)
        self.answer: LinkTarget | tuple[Path, str] | None = None
        self.start_folder = start_folder
        self.setWindowTitle(self.tr("Enlazar") if now is None else self.tr("Cambiar el enlace"))
        self.setMinimumSize(500, 460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        intro = QLabel(self.tr("¿A dónde lleva «{0}»?").format(words))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.kinds = QButtonGroup(self)
        self.places = QStackedWidget()
        for kind, name, place in (
            (WEB, self.tr("A una web o un correo"), self._web_place()),
            (PAGE, self.tr("A otra página de este documento"), self._page_place(pages, outline)),
            (DOCUMENT, self.tr("A otro documento"), self._document_place(open_documents, topics)),
        ):
            button = QRadioButton(name)
            self.kinds.addButton(button, kind)
            layout.addWidget(button)
            self.places.addWidget(place)
        layout.addWidget(self.places, 1)
        self.line = QCheckBox(self.tr("Subrayar las palabras en azul, para que se vea que enlazan"))
        self.line.setChecked(True)
        layout.addWidget(self.line)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr("Cancelar"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.kinds.idToggled.connect(lambda _kind, on: on and self._kind_changed())
        self.kinds.button(self._start(words, now)).setChecked(True)

    def _start(self, words: str, now: PageLink | DocLink | None) -> int:
        """What is offered first: where the link goes now, or what the words
        look like."""
        if isinstance(now, DocLink):
            return DOCUMENT
        if now is not None and not now.address:
            self.page.setValue(now.page + 1)
            return PAGE
        if now is not None:
            self.address.setText(now.address.removeprefix("mailto:"))
        elif address_written(words):
            self.address.setText(words)
        return WEB

    def _kind_changed(self) -> None:
        kind = self.kinds.checkedId()
        self.places.setCurrentIndex(kind)
        self.line.setVisible(kind != DOCUMENT)
        self.ok_button.setText(self.tr("Seguir") if kind == DOCUMENT else self.tr("Enlazar"))
        focus = {WEB: self.address, PAGE: self.page, DOCUMENT: self.documents}[kind]
        focus.setFocus()

    def _web_place(self) -> QWidget:
        place = QWidget()
        layout = QVBoxLayout(place)
        layout.setContentsMargins(22, 6, 0, 0)
        self.address = QLineEdit()
        self.address.setAccessibleName(self.tr("Dirección de la web o del correo"))
        self.address.setPlaceholderText(self.tr("www.ejemplo.es o nombre@ejemplo.es"))
        layout.addWidget(self.address)
        self.wrong = QLabel(self.tr("Escribe la dirección de una web o de un correo."))
        self.wrong.setObjectName("warning")
        self.wrong.setWordWrap(True)
        self.wrong.hide()
        self.address.textChanged.connect(lambda _text: self.wrong.hide())
        layout.addWidget(self.wrong)
        layout.addStretch(1)
        return place

    def _page_place(self, pages: int, outline: list[OutlineEntry] | None) -> QWidget:
        place = QWidget()
        form = FormLayout(place)
        form.setContentsMargins(22, 6, 0, 0)
        self.page = NumberBox()
        self.page.setRange(1, max(1, pages))
        self.page.setSuffix(self.tr(" de {0}").format(max(1, pages)))
        form.addRow(self.tr("Página:"), self.page)
        self.section = QComboBox()
        self.section.setMinimumContentsLength(30)
        self.section.addItem(self.tr("(elige un apartado del índice)"))
        for entry in outline or ():
            if entry.page >= 0:
                self.section.addItem("   " * (entry.level - 1) + entry.title, entry)
        if self.section.count() > 1:
            form.addRow(self.tr("O un apartado:"), self.section)
        else:
            self.section.setParent(place)
            self.section.hide()
        self.section.activated.connect(lambda _index: self._section_chosen())
        return place

    def _section_chosen(self) -> None:
        entry = self.section.currentData()
        if entry is not None:
            self.page.setValue(entry.page + 1)

    def _document_place(
        self, open_documents: list[tuple[str, Path]], topics: list[tuple[str, Path]]
    ) -> QWidget:
        place = QWidget()
        layout = QVBoxLayout(place)
        layout.setContentsMargins(22, 6, 0, 0)
        self.documents = QListWidget()
        self.documents.setAccessibleName(self.tr("Documentos"))
        for title, header in (
            (open_documents, self.tr("Abiertos")),
            (topics, self.tr("De la carpeta de documentos")),
        ):
            if not title:
                continue
            head = QListWidgetItem(header)
            head.setFlags(Qt.ItemFlag.NoItemFlags)
            font = head.font()
            font.setBold(True)
            head.setFont(font)
            self.documents.addItem(head)
            for name, path in title:
                item = QListWidgetItem(name)
                item.setData(PATH_ROLE, str(path))
                item.setToolTip(str(path))
                self.documents.addItem(item)
        self.documents.itemDoubleClicked.connect(lambda _item: self.accept())
        layout.addWidget(self.documents, 1)
        other = QPushButton(self.tr("Otro archivo…"))
        other.setAutoDefault(False)
        other.clicked.connect(self._choose_file)
        layout.addWidget(other, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(QLabel(self.tr("¿Dónde? (si lo sabes)")))
        self.where = QLineEdit()
        self.where.setPlaceholderText(
            self.tr("3.2, capítulo II, 12 (una página)… o vacío para buscarlo tú")
        )
        layout.addWidget(self.where)
        first = next(
            (
                self.documents.item(i)
                for i in range(self.documents.count())
                if self.documents.item(i).data(PATH_ROLE)
            ),
            None,
        )
        if first is not None:
            self.documents.setCurrentItem(first)
        return place

    def _choose_file(self) -> None:
        chosen, _filter = QFileDialog.getOpenFileName(
            self,
            self.tr("Elegir el documento"),
            self.start_folder,
            self.tr("Documentos PDF (*.pdf)"),
        )
        if chosen:
            self.answer = (Path(chosen), self.where.text().strip())
            super().accept()

    def _chosen(self) -> LinkTarget | tuple[Path, str] | None:
        kind = self.kinds.checkedId()
        if kind == WEB:
            address = address_written(self.address.text())
            self.wrong.setVisible(address is None)
            return None if address is None else LinkTarget(address, line=self.line.isChecked())
        if kind == PAGE:
            entry = self.section.currentData()
            page = self.page.value() - 1
            top = entry.top if entry is not None and entry.page == page else None
            return LinkTarget(page=page, top=top, line=self.line.isChecked())
        item = self.documents.currentItem()
        path = item.data(PATH_ROLE) if item is not None else None
        return (Path(path), self.where.text().strip()) if path else None

    def accept(self) -> None:
        self.answer = self._chosen()
        if self.answer is not None:
            super().accept()
