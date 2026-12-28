"""«Varios archivos a la vez»: what to do, with which documents and where the
copies go; and, at the end, how it went."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core import compress, export, many_files, other_formats
from app.core.many_files import Options, Outcome, Task
from app.core.page_marks import PageMarks
from app.core.protection import MIN_LENGTH
from app.ui.form_layout import FormLayout
from app.ui.organize_dialogs import _FileList
from app.ui.page_marks_dialog import PageMarksDialog
from app.ui.steps_box import StepsBox, step_name
from app.ui.theme import enter_presses

BESIDE, FOLDER = "al lado", "carpeta"
ROLE = 256


class ManyFilesDialog(QDialog):
    """After ``exec()`` returns ``Accepted``: ``tasks`` and ``options``."""

    def __init__(
        self,
        parent: QWidget | None = None,
        open_documents: list[tuple[Path, bool]] | None = None,
        remembered: dict | None = None,
        first: list[Path] | None = None,
        lists: object = None,
        keep_lists: Callable[[list[dict]], None] = lambda _lists: None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Varios archivos a la vez"))
        self.setMinimumSize(620, 500)
        self.open_documents = open_documents or []
        self.unsaved = {path for path, modified in self.open_documents if modified}
        remembered = remembered if isinstance(remembered, dict) else {}

        explanation = QLabel(
            self.tr(
                "Se hace lo mismo con todos, uno detrás de otro. De cada uno sale una copia; "
                "los originales no se tocan."
            )
        )
        explanation.setWordWrap(True)

        self.work_box = QComboBox()
        self.work_box.setAccessibleName(self.tr("Qué hacer con ellos"))
        for work, name in (
            (many_files.STEPS, self.tr("Varias tareas seguidas (una lista de pasos)")),
            (many_files.COMPRESS, self.tr("Comprimir (que ocupen menos)")),
            (many_files.READ, self.tr("Reconocer el texto de los escaneados")),
            (many_files.MARKS, self.tr("Numerar las páginas o poner una marca de agua")),
            (many_files.BLANK, self.tr("Quitar las hojas en blanco")),
            (many_files.FIX, self.tr("Fijar lo rellenado y las notas en la página")),
            (many_files.HIDDEN, self.tr("Quitar los datos ocultos (autor, fechas…)")),
            (many_files.PDFA, self.tr("Guardar como PDF/A (para archivar)")),
            (many_files.PROTECT, self.tr("Poner una contraseña")),
            (many_files.TO_PDF, self.tr("Pasar a PDF (Word, Excel, fotos…)")),
            (many_files.TO_WORD, self.tr("Pasar a Word")),
            (many_files.TO_POWERPOINT, self.tr("Pasar a PowerPoint")),
            (many_files.TO_EXCEL, self.tr("Pasar las tablas a Excel")),
            (many_files.TO_TEXT, self.tr("Pasar a texto")),
            (many_files.TO_IMAGES, self.tr("Pasar las páginas a imágenes")),
            (many_files.PICTURES, self.tr("Sacar las fotos e imágenes que llevan dentro")),
        ):
            self.work_box.addItem(name, work)
        self.work_box.insertSeparator(1)
        self.work_box.setMaxVisibleItems(20)
        known = self.work_box.findData(str(remembered.get("work") or ""))
        self.work_box.setCurrentIndex(
            known if known >= 0 else self.work_box.findData(many_files.COMPRESS)
        )
        self.work_box.currentIndexChanged.connect(lambda _index: self._update())

        self.level_box = QComboBox()
        self.level_box.setAccessibleName(self.tr("Cuánto comprimir"))
        self.level_box.addItem(self.tr("Normal: todo se ve exactamente igual"), compress.NORMAL)
        self.level_box.addItem(
            self.tr("Fuerte: las fotos y las páginas escaneadas pierden algo de nitidez"),
            compress.STRONG,
        )
        self.level_box.setCurrentIndex(max(0, self.level_box.findData(remembered.get("level"))))
        self.kind_box = QComboBox()
        self.kind_box.setAccessibleName(self.tr("Tipo de imagen"))
        self.kind_box.addItem(self.tr("PNG (nítidas, para documentos)"), export.PNG)
        self.kind_box.addItem(self.tr("JPG (ocupan menos, para fotos)"), export.JPEG)
        self.kind_box.setCurrentIndex(max(0, self.kind_box.findData(remembered.get("kind"))))
        self.resolution_box = QComboBox()
        self.resolution_box.setAccessibleName(self.tr("Calidad de las imágenes"))
        for resolution, name in (
            (96, self.tr("Pantalla (96 ppp)")),
            (150, self.tr("Normal (150 ppp)")),
            (300, self.tr("Alta, para imprimir (300 ppp)")),
        ):
            self.resolution_box.addItem(name, resolution)
        self.resolution_box.setCurrentIndex(
            max(0, self.resolution_box.findData(remembered.get("resolution", 150)))
        )

        # What to put on the pages: chosen in the window of one document.
        self.marks: PageMarks | None = None
        self.continuous = False
        self.marks_choice = remembered.get("marcas")
        self.marks_answer = None  # the tests fill that window in instead of a person
        self.marks_button = QPushButton(self.tr("&Elegir…"))
        self.marks_button.clicked.connect(lambda _checked=False: self.choose_marks())
        self.marks_label = QLabel()
        self.marks_label.setWordWrap(True)
        self.marks_label.setTextFormat(Qt.TextFormat.PlainText)
        marks = QHBoxLayout()
        marks.setContentsMargins(0, 0, 0, 0)
        marks.addWidget(self.marks_label, 1)
        marks.addWidget(self.marks_button)
        self.marks_row = QWidget()
        self.marks_row.setLayout(marks)

        # Never kept: it is typed every time.
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setAccessibleName(self.tr("Contraseña para las copias"))
        self.password_edit.textChanged.connect(lambda _text: self._update())
        show = QCheckBox(self.tr("&Mostrar lo que escribo"))
        show.toggled.connect(
            lambda on: self.password_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
            )
        )
        password = QHBoxLayout()
        password.setContentsMargins(0, 0, 0, 0)
        password.addWidget(self.password_edit, 1)
        password.addWidget(show)
        self.password_row = QWidget()
        self.password_row.setLayout(password)

        self.steps = StepsBox(self._choices, lists, keep_lists)
        self.steps.keep_pdf.setChecked(remembered.get("guardar_pdf") is not False)
        self.steps.set_works(remembered.get("pasos"), str(remembered.get("lista") or ""))
        self.steps.changed.connect(self._update)
        self.steps.list_chosen.connect(self._use_choices)

        self.form = FormLayout()
        self.form.addRow(self.tr("&Qué hacer:"), self.work_box)
        self.form.addRow(self.tr("Pasos:"), self.steps)
        self.form.addRow(self.tr("Qué poner:"), self.marks_row)
        self.form.addRow(self.tr("Nivel:"), self.level_box)
        self.form.addRow(self.tr("Imágenes:"), self.kind_box)
        self.form.addRow(self.tr("Calidad:"), self.resolution_box)
        self.form.addRow(self.tr("Contraseña:"), self.password_row)

        self.list = _FileList(self.add)
        self.list.setAcceptDrops(True)
        self.list.setAccessibleName(self.tr("Archivos que se van a hacer"))
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self._update)

        add_folder = QPushButton(self.tr("Añadir una &carpeta…"))
        add_folder.clicked.connect(self.choose_folder)
        self.subfolders_box = QCheckBox(self.tr("Con sus &subcarpetas"))
        self.subfolders_box.setChecked(remembered.get("subfolders") is True)
        add = QPushButton(self.tr("&Añadir archivos…"))
        add.clicked.connect(self.choose_files)
        self.add_open_button = QPushButton(self.tr("Los a&biertos"))
        self.add_open_button.setEnabled(bool(self.open_documents))
        self.add_open_button.clicked.connect(
            lambda: self.add(path for path, _modified in self.open_documents)
        )
        # The order matters when the numbers go on from one to the next.
        self.up_button = QPushButton(self.tr("S&ubir"))
        self.up_button.clicked.connect(lambda: self.move_selected(-1))
        self.down_button = QPushButton(self.tr("&Bajar"))
        self.down_button.clicked.connect(lambda: self.move_selected(1))
        self.remove_button = QPushButton(self.tr("&Quitar"))
        self.remove_button.clicked.connect(self.remove_selected)
        row = QHBoxLayout()
        for widget in (add_folder, add, self.add_open_button):
            row.addWidget(widget)
        row.addStretch(1)
        below = QHBoxLayout()
        below.addWidget(self.subfolders_box)
        below.addStretch(1)
        for widget in (self.up_button, self.down_button, self.remove_button):
            below.addWidget(widget)

        self.where_box = QComboBox()
        self.where_box.setAccessibleName(self.tr("Dónde se guardan las copias"))
        self.where_box.addItem(self.tr("Junto a cada original"), BESIDE)
        self.where_box.addItem(self.tr("Todas en una carpeta"), FOLDER)
        self.folder: Path | None = None
        kept = remembered.get("folder")
        if isinstance(kept, str) and kept and Path(kept).is_dir():
            self.folder = Path(kept)
            self.where_box.setCurrentIndex(1)
        self.where_box.currentIndexChanged.connect(lambda _index: self._where_changed())
        self.folder_button = QPushButton()
        self.folder_button.clicked.connect(self.choose_target)
        where = QHBoxLayout()
        where.addWidget(self.where_box, 1)
        where.addWidget(self.folder_button, 2)
        where_label = QLabel(self.tr("&Guardar:"))
        where_label.setBuddy(self.where_box)
        where.insertWidget(0, where_label)

        self.note = QLabel()
        self.note.setObjectName("dialogNote")
        self.note.setWordWrap(True)

        self.buttons = QDialogButtonBox()
        self.start_button = self.buttons.addButton(
            self.tr("Empezar"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        # What to do over the files; beside them when it is a list of steps,
        # which needs more room.
        files = QVBoxLayout()
        files.addWidget(self.list, 1)
        files.addLayout(row)
        files.addLayout(below)
        files.addLayout(where)
        self.body = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.body.setSpacing(12)
        self.body.addLayout(self.form)
        self.body.addLayout(files, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(explanation)
        layout.addLayout(self.body, 1)
        layout.addWidget(self.note)
        layout.addWidget(self.buttons)
        enter_presses(self, self.start_button)
        self._told = ""  # about the last folder added
        self.add(first or [])

    # ---- what was chosen -----------------------------------------------------

    @property
    def work(self) -> str:
        return self.work_box.currentData()

    @property
    def tasks(self) -> list[Task]:
        return [self.list.item(row).data(ROLE) for row in range(self.list.count())]

    @property
    def works(self) -> list[str]:
        """What is done to each one: one thing, or the steps."""
        return self.steps.works if self.work == many_files.STEPS else [self.work]

    def _options_for(self, work: str) -> Options:
        return Options(
            work=work,
            level=self.level_box.currentData(),
            kind=self.kind_box.currentData(),
            resolution=self.resolution_box.currentData(),
            marks=self.marks if work == many_files.MARKS else None,
            continuous=work == many_files.MARKS and self.continuous,
            password=self.password_edit.text() if work == many_files.PROTECT else "",
        )

    @property
    def options(self) -> Options:
        steps = self.work == many_files.STEPS
        return replace(
            self._options_for(self.work),
            folder=self.folder if self.where_box.currentData() == FOLDER else None,
            steps=tuple(map(self._options_for, self.works)) if steps else (),
            keep_pdf=self.steps.keep_pdf.isChecked(),
        )

    def _choices(self) -> dict:
        """How each thing is done, to have it again another day."""
        return {
            "level": self.level_box.currentData(),
            "kind": self.kind_box.currentData(),
            "resolution": self.resolution_box.currentData(),
            "marcas": self.marks_choice,
        }

    def _use_choices(self, kept: dict) -> None:
        for box, name in (
            (self.level_box, "level"),
            (self.kind_box, "kind"),
            (self.resolution_box, "resolution"),
        ):
            index = box.findData(kept.get(name))
            if index >= 0:
                box.setCurrentIndex(index)
        if isinstance(kept.get("marcas"), dict):
            self.marks_choice, self.marks = kept["marcas"], None  # made again from it
        self._update()

    def remembered(self) -> dict:
        options = self.options
        return {
            "work": options.work,
            **self._choices(),
            "pasos": self.steps.works,
            "lista": self.steps.list_name,
            "guardar_pdf": options.keep_pdf,
            "subfolders": self.subfolders_box.isChecked(),
            "folder": str(options.folder) if options.folder else "",
        }

    # ---- numbers and watermark ------------------------------------------------

    def _marks_dialog(self) -> PageMarksDialog:
        paths = [task.path for task in self.tasks if task.path.suffix.lower() == ".pdf"]
        path = paths[0] if paths and paths[0].is_file() else None
        return PageMarksDialog(self, path, None, 0, False, self.marks_choice, several=True)

    def choose_marks(self) -> bool:
        dialog = self._marks_dialog()
        if self.marks_answer is not None:
            go_on = self.marks_answer(dialog)
        else:
            go_on = dialog.exec() == QDialog.DialogCode.Accepted
        if go_on:
            self._take_marks(dialog)
        dialog.deleteLater()
        self._update()
        return bool(go_on)

    def _take_marks(self, dialog: PageMarksDialog) -> None:
        self.marks = dialog.order()
        self.continuous = dialog.continuous
        self.marks_choice = dialog.remembered_choice()
        self.marks_label.setText(dialog.summary())

    # ---- the list --------------------------------------------------------------

    def add(self, paths) -> None:
        """Put files in the list (each once), and all the ones of a folder."""
        self._told = ""
        for path in map(Path, paths):
            if path.is_dir():
                self.add_folder(path)
            else:
                self._add_tasks([Task(path)])
        self._update()

    def add_folder(self, folder: Path) -> None:
        works = tuple(self.works) if self.work == many_files.STEPS else ()
        subfolders = self.subfolders_box.isChecked()
        found = many_files.documents_in(folder, self.work, subfolders, works)
        others = 0
        if works and many_files.TO_PDF not in works:
            every = (*works, many_files.TO_PDF)
            others = len(many_files.documents_in(folder, self.work, subfolders, every))
            others -= len(found)
        if others:
            self._told = self.tr(
                "En «{0}» hay además {1} archivos que no son PDF. Para incluirlos, añade el paso "
                "«Pasar a PDF lo que no lo sea» y vuelve a añadir la carpeta."
            ).format(folder.name, others)
        elif not found:
            self._told = self.tr("En «{0}» no hay archivos para esto.").format(folder.name)
        elif len(found) >= many_files.MAX_FILES:
            self._told = self.tr(
                "«{0}» tiene muchísimos archivos: se han añadido los {1} primeros."
            ).format(folder.name, len(found))
        self._add_tasks(found)
        self._update()

    def _add_tasks(self, tasks: list[Task]) -> None:
        there = {task.path for task in self.tasks}
        for task in tasks:
            if task.path in there:
                continue
            there.add(task.path)
            text = f"{task.path.name}  —  {task.path.parent}"
            if task.path in self.unsaved:
                text += self.tr("  (tiene cambios sin guardar: se usa lo guardado)")
            item = QListWidgetItem(text)
            item.setData(ROLE, task)
            item.setToolTip(str(task.path))
            self.list.addItem(item)

    def choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, self.tr("Elegir una carpeta"))
        if chosen:
            self._told = ""
            self.add_folder(Path(chosen))

    def choose_files(self) -> None:
        chosen, _filter = QFileDialog.getOpenFileNames(
            self,
            self.tr("Elegir los archivos"),
            "",
            self.tr("Documentos ({0})").format(
                "*.pdf"
                if not {many_files.TO_PDF, many_files.READ} & set(self.works)
                else other_formats.open_filter()
            ),
        )
        self.add(chosen)

    def remove_selected(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))
        self._update()

    def move_selected(self, step: int) -> None:
        self.list.move_selected(step)
        self._update()

    # ---- where the copies go -----------------------------------------------------

    def _where_changed(self) -> None:
        if self.where_box.currentData() == FOLDER and self.folder is None:
            self.choose_target()
            if self.folder is None:  # cancelled
                self.where_box.setCurrentIndex(0)
        self._update()

    def choose_target(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Carpeta para las copias"), str(self.folder or "")
        )
        if chosen:
            self.folder = Path(chosen)
        self._update()

    def _update(self) -> None:
        works, count = self.works, self.list.count()
        marking = many_files.MARKS in works
        if marking and self.marks is None:
            dialog = self._marks_dialog()  # as it was left, or as it comes
            self._take_marks(dialog)
            dialog.deleteLater()
        for box, wanted in (
            (self.steps, self.work == many_files.STEPS),
            (self.marks_row, marking),
            (self.level_box, many_files.COMPRESS in works),
            (self.kind_box, many_files.TO_IMAGES in works),
            (self.resolution_box, many_files.TO_IMAGES in works),
            (self.password_row, many_files.PROTECT in works),
        ):
            self.form.setRowVisible(box, wanted)
        self._make_room(self.work == many_files.STEPS)
        in_folder = self.where_box.currentData() == FOLDER
        self.folder_button.setVisible(in_folder)
        self.folder_button.setText(str(self.folder or self.tr("Elegir la carpeta…")))
        wrong = self._wrong(works)
        self.start_button.setEnabled(
            count > 0 and wrong is None and (not in_folder or self.folder is not None)
        )
        self.start_button.setText(
            self.tr("Empezar con {0} archivos").format(count) if count > 1 else self.tr("Empezar")
        )
        picked = bool(self.list.selectedItems())
        self.remove_button.setEnabled(picked)
        ordered = marking and self.continuous
        self.list.setDragDropMode(
            QListWidget.DragDropMode.InternalMove if ordered else QListWidget.DragDropMode.DropOnly
        )
        for button in (self.up_button, self.down_button):
            button.setVisible(ordered)
            button.setEnabled(picked)
        notes = [text for text in (wrong, self._told) if text]
        if ordered and count > 1:
            notes.append(self.tr("Se numeran en este orden: arrástralos para cambiarlo."))
        if any(task.path in self.unsaved for task in self.tasks):
            notes.append(
                self.tr("Hay documentos con cambios sin guardar: se usa lo que está guardado.")
            )
        self.note.setText("\n".join(notes))
        self.note.setVisible(bool(notes))

    def _make_room(self, steps: bool) -> None:
        ways = QBoxLayout.Direction
        way = ways.LeftToRight if steps else ways.TopToBottom
        if self.body.direction() != way:
            self.body.setDirection(way)
            self.setMinimumWidth(1000 if steps else 620)
            if not steps:
                self.resize(620, self.height())
        self.layout().activate()
        needed = self.layout().minimumSize().height()
        if self.height() < needed:
            self.resize(self.width(), needed)

    def _wrong(self, works: list[str]) -> str | None:
        """What is missing or would not come out right (None if it is fine)."""
        if not works:
            return self.tr("Elige una lista ya hecha o añade los pasos con «Añadir un paso».")
        problem = {
            many_files.PDFA_LAST: self.tr(
                "«Guardar como PDF/A» tiene que ir después de los otros cambios: si no, lo que "
                "se hace luego lo estropea."
            ),
            many_files.PASSWORD_LAST: self.tr(
                "«Poner una contraseña» tiene que ir después de los otros cambios."
            ),
            many_files.PDFA_OR_PASSWORD: self.tr(
                "Un PDF/A no puede llevar contraseña: quita uno de los dos pasos."
            ),
        }.get(many_files.problem_with(works))
        if problem:
            return problem
        if many_files.MARKS in works:
            choice = self.marks_choice if isinstance(self.marks_choice, dict) else {}
            picture = choice.get("imagen") if choice.get("marca") else ""
            if choice.get("con_imagen") and picture and not Path(str(picture)).is_file():
                return self.tr(
                    "La imagen de la marca de agua («{0}») ya no está donde estaba: pulsa "
                    "«Elegir…»."
                ).format(Path(str(picture)).name)
            if self.marks is None or self.marks.empty:
                return ""
        if many_files.PROTECT in works and len(self.password_edit.text()) < MIN_LENGTH:
            return self.tr("Escribe la contraseña: al menos {0} letras o números.").format(
                MIN_LENGTH
            )
        return None


class ManyFilesResult(QDialog):
    """How it went: the count, and one line for each one that needs a look."""

    def __init__(
        self,
        parent: QWidget | None,
        options: Options,
        outcomes: list[Outcome],
        asked: int,
        stopped: bool,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Varios archivos a la vez"))
        self.setMinimumWidth(560)
        made = [outcome for outcome in outcomes if outcome.result == many_files.DONE]
        lines = [self.tr("Hechos {0} de {1} archivos.").format(len(made), asked)]
        saved = sum(outcome.before - outcome.after for outcome in made)
        if many_files.COMPRESS in options.works and saved > 0:
            lines.append(self.tr("Entre todos ocupan {0} menos.").format(compress.size_text(saved)))
        if stopped:
            lines.append(self.tr("Se paró antes de terminar; los demás no se han hecho."))
        self.failures = [self._failure(options, outcome) for outcome in outcomes]
        self.failures = [text for text in self.failures if text]
        self.warnings = [
            self._note(outcome, note) for outcome in outcomes for note in outcome.notes
        ]
        self.summary = "\n".join(lines)
        text = QLabel(self.summary)
        text.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(text)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setAccessibleName(self.tr("Archivos que conviene mirar"))
        self.numbers = [
            self._numbers(options, outcome) for outcome in made if outcome.numbers is not None
        ]
        self.list.addItems(self.failures + self.warnings + self.numbers)
        self.list.setVisible(self.list.count() > 0)
        layout.addWidget(self.list, 1)

        targets = [path for outcome in outcomes for path in outcome.targets]
        self.folder = options.folder or (targets[0].parent if targets else None)
        buttons = QDialogButtonBox()
        if self.numbers:
            copy = buttons.addButton(
                self.tr("Copiar la numeración"), QDialogButtonBox.ButtonRole.ActionRole
            )
            copy.setToolTip(self.tr("Qué números tiene cada documento, para pegarlo en un índice."))
            copy.clicked.connect(
                lambda _checked=False: QApplication.clipboard().setText("\n".join(self.numbers))
            )
        if self.folder is not None and targets:
            show = buttons.addButton(
                self.tr("Abrir la carpeta"), QDialogButtonBox.ButtonRole.ActionRole
            )
            show.clicked.connect(self.open_folder)
        close = buttons.addButton(self.tr("Cerrar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        enter_presses(self, close)

    def open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    def _failure(self, options: Options, outcome: Outcome) -> str:
        if outcome.result == many_files.FAILED and outcome.failed_at:
            return self.tr("«{0}»: no se ha podido hacer el paso «{1}».").format(
                outcome.source.name, step_name(outcome.failed_at)
            )
        texts = {
            many_files.PASSWORD: self.tr("tiene contraseña: ábrelo antes en el programa."),
            many_files.FAILED: self.tr("no se ha podido hacer: está dañado o no es un documento."),
            many_files.NO_WRITE: self.tr(
                "no se puede escribir en la carpeta (no deja, o el disco está lleno)."
            ),
            many_files.NO_FONTS: self.tr(
                "no puede ser PDF/A: usa un tipo de letra que no lleva dentro."
            ),
            many_files.PROTECTED: self.tr(
                "no puede ser PDF/A: su autor lo protegió contra cambios."
            ),
            many_files.ONLY_ADOBE: self.tr("es un formulario que solo abre Adobe Reader."),
            many_files.NO_TABLES: self.tr("no se ha encontrado ninguna tabla."),
            many_files.NO_PICTURES: self.tr("no lleva ninguna imagen."),
            many_files.NO_TEXT: self.tr("es un escaneado sin texto: reconócelo antes.")
            if options.work != many_files.READ
            else self.tr("no se han encontrado letras."),
        }
        if outcome.result == many_files.NOTHING:
            if options.work == many_files.TO_PDF:
                text = self.tr("ya es un PDF.")
            elif options.work == many_files.READ:
                text = self.tr("no tiene páginas escaneadas sin texto.")
            elif options.work == many_files.BLANK:
                text = self.tr("no tiene hojas en blanco.")
            elif options.work == many_files.STEPS:
                text = (
                    self.tr("no había nada que cambiar: se ha copiado tal cual.")
                    if outcome.targets
                    else self.tr("no había nada que cambiar: no se ha hecho copia.")
                )
            elif outcome.targets:
                text = self.tr("ya ocupaba casi lo mínimo: se ha copiado tal cual.")
            else:
                text = self.tr("ya ocupa casi lo mínimo: no se ha hecho copia.")
        else:
            text = texts.get(outcome.result, "")
        return f"«{outcome.source.name}»: {text}" if text else ""

    def _numbers(self, options: Options, outcome: Outcome) -> str:
        marks = many_files.marking(options).marks
        first, last = (str(number).zfill(marks.digits) for number in outcome.numbers)
        name = outcome.source.name
        if first == last:
            return self.tr("«{0}»: página {1}").format(name, first)
        return self.tr("«{0}»: páginas {1} a {2}").format(name, first, last)

    def _note(self, outcome: Outcome, note: str) -> str:
        text = {
            many_files.UNSIGNED: self.tr(
                "hecho, pero en la copia su firma con certificado ya no vale."
            ),
            many_files.SHORT: self.tr(
                "no llega a la página en la que empieza: la copia va sin nada puesto."
            ),
            many_files.UNLOCKED: self.tr("hecho; la copia ya no pide contraseña."),
            many_files.NO_LETTERS: self.tr(
                "hecho, pero en lo escaneado no se han encontrado letras."
            ),
            many_files.NO_TABLES: self.tr("hecho, pero sin Excel: no tiene ninguna tabla."),
            many_files.NO_PICTURES: self.tr("hecho, pero no lleva ninguna imagen que sacar."),
            many_files.NO_TEXT: self.tr(
                "hecho, pero sin pasarlo a otro formato: es un escaneado sin texto."
            ),
        }.get(note, self.tr("hecho, pero alguna página escaneada se ha quedado sin texto."))
        return f"«{outcome.source.name}»: {text}"
