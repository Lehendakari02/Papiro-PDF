"""«Rellenar en serie»: which column of the table goes to each place of the
document, where the copies go and how they are named."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core import series
from app.core.printing import PageRangeError
from app.core.series import FIELD, Plan, Table, Template

LEAVE = -1  # a field nobody chose a column for: it stays as it is


class SeriesDialog(QDialog):
    """After ``exec()`` returns ``Accepted``: ``plan()``. ``remembered`` is
    what was chosen last time (``remembered_choice()`` gives it back)."""

    def __init__(
        self,
        parent: QWidget | None,
        template: Template,
        table: Table,
        stem: str,
        folder: Path,
        remembered: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Rellenar en serie"))
        self.setMinimumWidth(640)
        self.template = template
        self.table = table
        remembered = remembered if isinstance(remembered, dict) else {}
        guessed = series.guess(template, table)

        intro = QLabel(
            self.tr(
                "Tabla «{0}»: {1} filas. Se crea un PDF por fila, con los datos de esa fila; "
                "el documento no cambia. Elige qué columna va en cada sitio."
            ).format(table.name, len(table.rows))
        )
        intro.setWordWrap(True)

        self.shown_row = 0  # the row of the table shown as an example
        self.example = QLabel()
        self.example.setTextFormat(Qt.TextFormat.PlainText)
        self.example.setMaximumWidth(330)  # a very long name does not widen the window
        self.before = QToolButton()
        self.before.setText("‹")
        self.before.setToolTip(self.tr("Ver los datos de la fila anterior"))
        self.before.setAccessibleName(self.tr("Fila anterior"))
        self.before.clicked.connect(lambda: self._show_row(self.shown_row - 1))
        self.after = QToolButton()
        self.after.setText("›")
        self.after.setToolTip(self.tr("Ver los datos de la fila siguiente"))
        self.after.setAccessibleName(self.tr("Fila siguiente"))
        self.after.clicked.connect(lambda: self._show_row(self.shown_row + 1))
        self.rows_asked = QLineEdit()
        self.rows_asked.setPlaceholderText(self.tr("todas"))
        self.rows_asked.setFixedWidth(150)
        self.rows_asked.setAccessibleName(self.tr("Filas de la tabla"))
        self.rows_asked.setToolTip(
            self.tr(
                "Vacío, todas. Para hacer solo algunas, su número en Excel: «2», «2-10» o "
                "«2-10, 15». La fila 1 son los nombres de las columnas."
            )
        )
        self.rows_asked.textChanged.connect(self._show_count)
        rows_row = QHBoxLayout()
        rows_row.addWidget(QLabel(self.tr("Filas:")))
        rows_row.addWidget(self.rows_asked)
        rows_row.addStretch(1)
        rows_row.addWidget(self.example)
        rows_row.addWidget(self.before)
        rows_row.addWidget(self.after)

        self.places = QTableWidget(len(template.places), 3)
        self.places.setHorizontalHeaderLabels(
            [self.tr("En el documento"), self.tr("Columna de la tabla"), self.tr("Ejemplo")]
        )
        self.places.verticalHeader().setVisible(False)
        self.places.verticalHeader().setDefaultSectionSize(36)  # a chooser fits in it
        self.places.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.places.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        header = self.places.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.choosers: list[QComboBox] = []
        for row, place in enumerate(template.places):
            name = QTableWidgetItem(place.shown_name)
            name.setToolTip(
                self.tr("Campo «{0}» (página {1})").format(place.name, place.page + 1)
                if place.kind == FIELD
                else self.tr("Marca en el texto: se cambia por el valor de la columna")
            )
            self.places.setItem(row, 0, name)
            chooser = QComboBox()
            chooser.setAccessibleName(self.tr("Columna para {0}").format(place.shown_name))
            chooser.addItem(
                self.tr("(dejarlo como está)") if place.kind == FIELD else self.tr("(vacío)"),
                LEAVE,
            )
            for index, column in enumerate(table.columns):
                chooser.addItem(column, index)
            chosen = guessed.get(place.id)
            if chosen is not None:
                chooser.setCurrentIndex(chosen + 1)
            chooser.currentIndexChanged.connect(lambda _i, r=row: self._chosen(r))
            self.places.setCellWidget(row, 1, chooser)
            self.places.setItem(row, 2, QTableWidgetItem(""))
            self.choosers.append(chooser)
            self._show_example(row)
        self.places.setMinimumHeight(min(250, 40 + 36 * len(template.places)))

        self.unmatched = QLabel()
        self.unmatched.setWordWrap(True)
        self._say_unmatched()

        self.stem = QLineEdit(stem)
        self.stem.setAccessibleName(self.tr("Principio del nombre de cada archivo"))
        self.name_column = QComboBox()
        self.name_column.setAccessibleName(self.tr("Columna que da nombre a cada archivo"))
        for index, column in enumerate(table.columns):
            self.name_column.addItem(column, index)
        self.name_column.setCurrentIndex(series.name_column(table))
        self.example_name = QLabel()
        self.stem.textChanged.connect(self._show_name)
        self.name_column.currentIndexChanged.connect(self._show_name)
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel(self.tr("Nombre de cada archivo:")))
        name_row.addWidget(self.stem, 1)
        name_row.addWidget(QLabel(" - "))
        name_row.addWidget(self.name_column)

        self.folder = QLineEdit(str(folder))
        self.folder.setAccessibleName(self.tr("Carpeta donde se guardan"))
        change = QPushButton(self.tr("Cambiar…"))
        change.clicked.connect(self._choose_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(QLabel(self.tr("Carpeta:")))
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(change)

        self.flatten = QCheckBox(self.tr("&Fijar lo rellenado: ya no se podrá cambiar"))
        self.flatten.setChecked(remembered.get("fijar") is True)
        self.flatten.setToolTip(
            self.tr(
                "Lo escrito pasa a ser parte de la página: se ve igual en cualquier programa "
                "y nadie lo cambia sin querer."
            )
        )
        self.together = QCheckBox(self.tr("Además, &un PDF con todos juntos (para imprimir)"))
        self.together.setChecked(remembered.get("juntos") is True)

        warnings = []
        if template.signed:
            warnings.append(
                self.tr(
                    "Este documento está firmado con certificado: en las copias las firmas ya "
                    "no serán válidas. Firma después cada copia (con «Firmar varios "
                    "documentos», de una vez)."
                )
            )
        if template.xfa == "hybrid":
            warnings.append(
                self.tr(
                    "Es un formulario de Adobe (XFA): en las copias, también Adobe mostrará "
                    "lo que se ve aquí."
                )
            )
        self.warning = QLabel("\n\n".join(warnings))
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("color: palette(link);")
        self.warning.setVisible(bool(warnings))

        buttons = QDialogButtonBox()
        self.go = buttons.addButton(
            self.tr("Crear {0} PDF").format(len(table.rows)),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addLayout(rows_row)
        layout.addWidget(self.places, 1)
        layout.addWidget(self.unmatched)
        layout.addLayout(name_row)
        layout.addWidget(self.example_name)
        layout.addLayout(folder_row)
        layout.addWidget(self.flatten)
        layout.addWidget(self.together)
        layout.addWidget(self.warning)
        layout.addWidget(buttons)
        # Once it is in the window: before, «Cambiar…» answered to Enter.
        self.go.setDefault(True)
        self._show_row(0)
        self._show_count()

    # ---- what is shown ------------------------------------------------------

    def _show_example(self, row: int) -> None:
        column = self.choosers[row].currentData()
        value = ""
        if column is not None and column >= 0 and self.table.rows:
            value = self.table.rows[self.shown_row][column]
        item = self.places.item(row, 2)
        if item is not None:
            item.setText(value)

    def _chosen(self, row: int) -> None:
        self._show_example(row)
        self._say_unmatched()

    def _show_row(self, row: int) -> None:
        """Show the data of another row: a look at what will be made."""
        self.shown_row = max(0, min(row, len(self.table.rows) - 1))
        self.before.setEnabled(self.shown_row > 0)
        self.after.setEnabled(self.shown_row < len(self.table.rows) - 1)
        self.example.setText(
            self.tr("Ejemplo: fila {0} de la tabla").format(self.table.number(self.shown_row))
        )
        for place in range(len(self.choosers)):
            self._show_example(place)
        self._show_name()

    def _show_count(self) -> None:
        """How many are made, on the button; off when the rows are not understood."""
        try:
            rows = series.chosen_rows(self.table, self.rows_asked.text())
        except PageRangeError:
            self.go.setEnabled(False)
            self.go.setText(self.tr("Revisa las filas"))
            return
        self.go.setEnabled(True)
        count = len(self.table.rows) if rows is None else len(rows)
        self.go.setText(self.tr("Crear {0} PDF").format(count))
        if rows is not None and self.shown_row not in rows:
            self._show_row(rows[0])

    def _say_unmatched(self) -> None:
        """What happens with the places without a column, as they are now."""
        left = [
            place
            for place, chooser in zip(self.template.places, self.choosers, strict=True)
            if chooser.currentData() == LEAVE
        ]
        if not left:
            self.unmatched.setText(self.tr("Todos los sitios tienen su columna."))
            return
        fields = sum(place.kind == FIELD for place in left)
        marks = len(left) - fields
        parts = [self.tr("Sitios sin columna: {0}.").format(len(left))]
        if fields:
            parts.append(self.tr("Los campos se quedan como están."))
        if marks:
            parts.append(self.tr("Las marcas como {Nombre} se borran."))
        self.unmatched.setText(" ".join(parts))

    def _show_name(self) -> None:
        names = series.file_names(self.table, self._plan(rows=(self.shown_row,)))
        self.example_name.setText(self.tr("Por ejemplo: «{0}»").format(names[0] if names else ""))

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Carpeta para los PDF rellenos"), self.folder.text()
        )
        if chosen:
            self.folder.setText(chosen)

    # ---- the answer ---------------------------------------------------------------

    def _plan(self, rows: tuple[int, ...] | None = None) -> Plan:
        return Plan(
            places=self.template.places,
            columns=tuple(int(chooser.currentData()) for chooser in self.choosers),
            folder=self.folder.text().strip(),
            stem=series.safe_name(self.stem.text()),
            name_column=int(self.name_column.currentData() or 0),
            flatten=self.flatten.isChecked(),
            together=self.together.isChecked(),
            rows=rows,
        )

    def plan(self) -> Plan:
        try:
            rows = series.chosen_rows(self.table, self.rows_asked.text())
        except PageRangeError:  # the button is off: only when it was cancelled
            rows = ()
        return self._plan(rows)

    def choose(self, place_name: str, column: str | None) -> None:
        """Choose a column for a place (by its name), as a click would."""
        for chooser, place in zip(self.choosers, self.template.places, strict=True):
            if place.name == place_name:
                index = LEAVE if column is None else self.table.column(column)
                chooser.setCurrentIndex(0 if index in (None, LEAVE) else index + 1)

    def remembered_choice(self) -> dict:
        return {"fijar": self.flatten.isChecked(), "juntos": self.together.isChecked()}
