"""«Archivos adjuntos»: the files inside the PDF, to open, save or add (task O.11).

The list comes from the helper process, which has the document open with
every change not saved yet; writing a file out is also done there (see
``app.core.attachments``). Attaching a file or taking one away is an order:
it is saved in the PDF when the document is saved and Deshacer undoes it.
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core import attachments
from app.core.attachments import Attachment, AttachmentError
from app.ui.when import size_text

FOLDER_SETTING = "adjuntos/carpeta"  # where files were saved or taken from last


class AttachmentsDialog(QDialog):
    """The list of files inside the PDF, with what can be done with them."""

    pdf_wanted = Signal(object)  # an attached PDF to open in a tab of its own (Path)

    def __init__(self, parent: QWidget | None, view, settings, document_path: Path | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Archivos adjuntos"))
        self.setMinimumSize(620, 380)
        self.view = view
        self.settings = settings
        self.document_path = document_path
        self.found: list[Attachment] = []
        self.listed = False  # the first list has arrived
        # Writings out asked for, by their number: (what for, the files).
        self._asked: dict[int, tuple[str, list[Attachment]]] = {}

        intro = QLabel(
            self.tr(
                "Archivos que van dentro de este PDF, como el XML de una factura electrónica "
                "o un anexo. Ábrelos, guárdalos en una carpeta o añade otros (también "
                "arrastrándolos aquí)."
            )
        )
        intro.setWordWrap(True)

        self.tree = QTreeWidget()
        self.tree.setAccessibleName(self.tr("Archivos adjuntos del documento"))
        self.tree.setHeaderLabels([self.tr("Archivo"), self.tr("Tamaño"), self.tr("Descripción")])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tree.itemDoubleClicked.connect(lambda _item, _column: self.open_picked())
        self.tree.itemSelectionChanged.connect(self._update_buttons)
        self.empty = QLabel(
            self.tr(
                "Este PDF no lleva archivos adjuntos.\n\n"
                "Pulsa «Añadir…» o arrastra aquí un archivo para meterlo dentro del PDF."
            )
        )
        self.empty.setObjectName("panelEmpty")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.waiting = QLabel(self.tr("Mirando qué archivos lleva…"))
        self.waiting.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack = QStackedWidget()
        for widget in (self.waiting, self.tree, self.empty):
            self.stack.addWidget(widget)

        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setOpenExternalLinks(True)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)

        self.open_button = QPushButton(self.tr("&Abrir"))
        self.open_button.setToolTip(self.tr("Abrir el archivo con su programa (Intro)"))
        self.open_button.clicked.connect(self.open_picked)
        self.save_button = QPushButton(self.tr("&Guardar…"))
        self.save_button.setToolTip(self.tr("Guardar los archivos elegidos en el ordenador"))
        self.save_button.clicked.connect(self.save_picked)
        self.save_all_button = QPushButton(self.tr("Guardar &todos…"))
        self.save_all_button.setToolTip(self.tr("Guardar todos los archivos en una carpeta"))
        self.save_all_button.clicked.connect(self.save_all)
        self.add_button = QPushButton(self.tr("Aña&dir…"))
        self.add_button.setToolTip(self.tr("Meter dentro del PDF archivos del ordenador"))
        self.add_button.clicked.connect(self.add_files)
        self.remove_button = QPushButton(self.tr("&Quitar"))
        self.remove_button.setToolTip(
            self.tr("Sacar del PDF los archivos elegidos (Supr). Deshacer los devuelve.")
        )
        self.remove_button.clicked.connect(self.remove_picked)
        self.close_button = QPushButton(self.tr("Cerrar"))
        self.close_button.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        for button in (
            self.open_button,
            self.save_button,
            self.save_all_button,
            self.add_button,
            self.remove_button,
        ):
            button.setMinimumHeight(36)
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.close_button.setMinimumHeight(36)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.message)
        layout.addLayout(buttons)

        for keys, run in (
            (QKeySequence(Qt.Key.Key_Delete), self.remove_picked),
            (QKeySequence(Qt.Key.Key_Return), self.open_picked),
            (QKeySequence(Qt.Key.Key_Enter), self.open_picked),
        ):
            shortcut = QShortcut(keys, self.tree)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(run)
        self.setAcceptDrops(True)

        view.attachments_listed.connect(self._listed)
        view.attachments_changed.connect(view.want_attachments)
        view.attachments_exported.connect(self._exported)
        view.edit_failed.connect(self._change_failed)
        self._update_buttons()
        view.want_attachments()

    # ---- the list ---------------------------------------------------------

    def _listed(self, found: list) -> None:
        picked = {item.key for item in self.picked()}
        self.found = list(found)
        self.listed = True
        self.tree.clear()
        for attachment in self.found:
            where = attachment.description
            if attachment.on_page:
                on_page = self.tr("En la página {0}").format(attachment.page + 1)
                where = f"{on_page}. {where}" if where else on_page
            row = QTreeWidgetItem([attachment.file_name, size_text(attachment.size), where])
            row.setData(0, Qt.ItemDataRole.UserRole, attachment)
            row.setToolTip(0, attachment.file_name)
            row.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.tree.addTopLevelItem(row)
            if attachment.key in picked:
                row.setSelected(True)
        if self.found and not self.tree.selectedItems():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
            self.tree.topLevelItem(0).setSelected(True)
        self.stack.setCurrentWidget(self.tree if self.found else self.empty)
        self._update_buttons()

    def picked(self) -> list[Attachment]:
        return [
            item.data(0, Qt.ItemDataRole.UserRole)
            for item in self.tree.selectedItems()
            if item.data(0, Qt.ItemDataRole.UserRole) is not None
        ]

    def _update_buttons(self) -> None:
        picked = self.picked()
        self.open_button.setEnabled(len(picked) == 1)
        self.save_button.setEnabled(bool(picked))
        self.save_all_button.setEnabled(len(self.found) > 1)
        self.remove_button.setEnabled(any(not item.on_page for item in picked))
        if picked and all(item.on_page for item in picked):
            self.remove_button.setToolTip(
                self.tr(
                    "Este archivo está sujeto a una página (el clip): se quita como cualquier "
                    "nota, eligiéndolo en la página y pulsando Supr."
                )
            )
        else:
            self.remove_button.setToolTip(
                self.tr("Sacar del PDF los archivos elegidos (Supr). Deshacer los devuelve.")
            )

    def _say(self, text: str) -> None:
        self.message.setText(text)

    # ---- opening and saving --------------------------------------------

    def open_picked(self) -> None:
        picked = self.picked()
        if len(picked) != 1:
            return
        attachment = picked[0]
        if attachment.is_program:
            self._say(
                self.tr(
                    "«{0}» es un programa y por seguridad no se abre desde un PDF (tampoco lo "
                    "hace Adobe Reader). Si confías en quien te lo envió, guárdalo y pásale "
                    "el antivirus antes de abrirlo."
                ).format(attachment.file_name)
            )
            return
        attachments.forget_opened()  # the copies opened yesterday or before
        number = self.view.export_attachments([attachment.key], to_open=True)
        self._asked[number] = ("open", [attachment])
        self._say(self.tr("Abriendo «{0}»…").format(attachment.file_name))

    def save_picked(self) -> None:
        picked = self.picked()
        if not picked:
            return
        if len(picked) > 1:
            self._save_in_folder(picked)
            return
        attachment = picked[0]
        suggested = self._folder() / attachments.safe_name(attachment.file_name)
        chosen = self._ask_save_file(suggested, attachment)
        if chosen is None:
            return
        self.settings.set(FOLDER_SETTING, str(chosen.parent))
        number = self.view.export_attachments([attachment.key], target=chosen)
        self._asked[number] = ("save", [attachment])

    def save_all(self) -> None:
        if self.found:
            self._save_in_folder(list(self.found))

    def _save_in_folder(self, chosen: list[Attachment]) -> None:
        folder = self._ask_folder(self._folder())
        if folder is None:
            return
        self.settings.set(FOLDER_SETTING, str(folder))
        number = self.view.export_attachments([item.key for item in chosen], folder=folder)
        self._asked[number] = ("folder", chosen)

    def _exported(self, number: int, written: object, error: str) -> None:
        asked = self._asked.pop(number, None)
        if asked is None:
            return
        what, chosen = asked
        written = [Path(path) for path in written or ()]
        if error or not written:
            self._say(
                self.tr(
                    "No se ha podido sacar «{0}» del PDF. Comprueba que la carpeta existe y "
                    "que se puede escribir en ella."
                ).format(chosen[0].file_name)
                if what != "open"
                else self.tr("No se ha podido abrir «{0}».").format(chosen[0].file_name)
            )
            return
        if what == "open":
            path = written[0]
            if chosen[0].is_pdf:
                self.pdf_wanted.emit(path)
                self.accept()  # the PDF opens in a tab of its own, behind
                return
            if self._open_with_program(path):
                self._say(
                    self.tr(
                        "Abierto «{0}». Es una copia: lo que cambies en ella no se guarda en "
                        "el PDF. Para conservarlo, usa «Guardar…»."
                    ).format(chosen[0].file_name)
                )
            else:
                self._say(
                    (
                        self.tr(
                            "Windows no tiene un programa para abrir «{0}». Guárdalo con "
                            "«Guardar…» y ábrelo desde la carpeta."
                        )
                        if sys.platform == "win32"
                        else self.tr(
                            "El ordenador no tiene un programa para abrir «{0}». Guárdalo con "
                            "«Guardar…» y ábrelo desde la carpeta."
                        )
                    ).format(chosen[0].file_name)
                )
            return
        folder = written[0].parent
        address = QUrl.fromLocalFile(str(folder)).toString()
        link = f'<a href="{address}">{self.tr("Abrir la carpeta")}</a>'
        where = folder.name or str(folder)
        if len(written) == 1:
            text = self.tr("Guardado «{0}» en «{1}».").format(written[0].name, where)
        else:
            text = self.tr("Guardados {0} archivos en «{1}».").format(len(written), where)
        if any(item.is_program for item in chosen):
            text += " " + self.tr(
                "Cuidado: hay un programa. Ábrelo solo si confías en quien te envió el PDF."
            )
        self._say(f"{_escaped(text)} {link}")

    # ---- adding and taking away --------------------------------------------

    def add_files(self) -> None:
        self.add_paths(self._ask_files_to_add(self._folder()))

    def add_paths(self, paths) -> int:
        """Attach the files at ``paths`` to the document. Returns how many."""
        paths = [Path(path) for path in paths or () if Path(path).is_file()]
        if not paths:
            return 0
        if not self.listed:
            self._say(self.tr("Espera un momento: aún se está leyendo la lista."))
            return 0
        taken = [item.key[1] for item in self.found if not item.on_page]
        added, too_big, unreadable = 0, [], []
        for path in paths:
            try:
                order = attachments.add_order(taken, path)
            except AttachmentError as error:
                (too_big if "too big" in str(error) else unreadable).append(path.name)
                continue
            if self.view.attach(order):
                taken.append(order.name)
                added += 1
        self.settings.set(FOLDER_SETTING, str(paths[0].parent))
        said = []
        if added:
            said.append(
                self.tr("Añadido. Se guarda dentro del PDF al guardar; Deshacer lo quita.")
                if added == 1
                else self.tr(
                    "Añadidos {0} archivos. Se guardan dentro del PDF al guardar; Deshacer "
                    "los quita."
                ).format(added)
            )
        if too_big:
            said.append(
                self.tr("No caben dentro de un PDF (más de {0}): {1}.").format(
                    size_text(attachments.MAX_SIZE), ", ".join(too_big)
                )
            )
        if unreadable:
            said.append(self.tr("No se han podido leer: {0}.").format(", ".join(unreadable)))
        self._say(" ".join(said))
        return added

    def remove_picked(self) -> None:
        chosen = [item for item in self.picked() if not item.on_page]
        if not chosen:
            return
        for item in chosen:
            self.view.remove_attachment(item.key[1])
        self._say(
            self.tr("Quitado «{0}». Deshacer (Ctrl+Z) lo devuelve.").format(chosen[0].file_name)
            if len(chosen) == 1
            else self.tr("Quitados {0} archivos. Deshacer (Ctrl+Z) los devuelve.").format(
                len(chosen)
            )
        )

    def _change_failed(self, _details: str = "") -> None:
        if self.isVisible():
            self.view.want_attachments()  # the list says how things really are

    # ---- dropping files on the window --------------------------------------

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.add_paths(paths)

    # ---- asking the user and the computer (tests replace these) ------------

    def _folder(self) -> Path:
        remembered = self.settings.get(FOLDER_SETTING)
        if isinstance(remembered, str) and remembered and Path(remembered).is_dir():
            return Path(remembered)
        if self.document_path is not None and self.document_path.parent.is_dir():
            return self.document_path.parent
        documents = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        return Path(documents) if documents else Path.home()

    def _ask_save_file(self, suggested: Path, attachment: Attachment) -> Path | None:
        ending = Path(suggested).suffix
        kinds = self.tr("Archivos {0} (*{0})").format(ending) if ending else ""
        chosen, _filter = QFileDialog.getSaveFileName(
            self, self.tr("Guardar el archivo adjunto"), str(suggested), kinds
        )
        return Path(chosen).absolute() if chosen else None

    def _ask_folder(self, suggested: Path) -> Path | None:
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Carpeta donde guardar los adjuntos"), str(suggested)
        )
        return Path(chosen).absolute() if chosen else None

    def _ask_files_to_add(self, suggested: Path) -> list[Path]:
        chosen, _filter = QFileDialog.getOpenFileNames(
            self, self.tr("Archivos que meter dentro del PDF"), str(suggested)
        )
        return [Path(path) for path in chosen]

    def _open_with_program(self, path: Path) -> bool:
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def done(self, result: int) -> None:
        for signal, slot in (
            (self.view.attachments_listed, self._listed),
            (self.view.attachments_changed, self.view.want_attachments),
            (self.view.attachments_exported, self._exported),
            (self.view.edit_failed, self._change_failed),
        ):
            with contextlib.suppress(RuntimeError, TypeError):
                signal.disconnect(slot)
        super().done(result)


def _escaped(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
