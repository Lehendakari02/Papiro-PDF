"""What a field of a form is like, to change it («Crear formulario», R.9).

As the «Propiedades» of Acrobat, but with only what a person needs: the
kind of field, its name, the help readers show over it, whether it must be
filled, and what each kind has of its own (several lines, the most letters,
the choices of a list, the value of a check box, the format of a date…).
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.core import form_calc
from app.core import form_design as design
from app.core.form_design import CHECK, COMBO, DATE, LIST, RADIO, SIGNATURE, TEXT, FieldSpec
from app.ui.form_layout import FormLayout
from app.ui.number_box import NumberBox

CELLS = 9  # the cells offered to begin with: the ones of a DNI


class FieldDialog(QDialog):
    """``spec`` holds the answer (None if cancelled).

    ``taken``: the names of the other fields of the document (a field cannot
    take one of them, except an option that joins a group); ``groups``: the
    groups of options there are."""

    def __init__(
        self,
        spec: FieldSpec,
        taken: set[str],
        groups: list[str],
        kind_names: dict[str, str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.start = spec
        self.spec: FieldSpec | None = None
        self.taken = set(taken) - {spec.name}
        self.groups = [group for group in groups if group != spec.name]
        self.setWindowTitle(self.tr("Cómo es el campo"))
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        form = FormLayout()
        form.setSpacing(8)

        self.kind_box = QComboBox()
        self.kind_box.setAccessibleName(self.tr("Tipo de campo"))
        for kind, name in kind_names.items():
            self.kind_box.addItem(name, kind)
        self.kind_box.setCurrentIndex(max(0, self.kind_box.findData(spec.kind)))
        self.kind_box.currentIndexChanged.connect(self._refresh)
        form.addRow(self.tr("&Tipo:"), self.kind_box)

        self.name_box = QComboBox()
        self.name_box.setEditable(True)
        self.name_box.setCompleter(None)  # what is written is what counts
        self.name_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.name_box.setAccessibleName(self.tr("Nombre del campo"))
        self.name_box.setEditText(spec.name)
        self.name_label = QLabel(self.tr("&Nombre:"))
        self.name_label.setBuddy(self.name_box)
        form.addRow(self.name_label, self.name_box)

        self.label_edit = QLineEdit(spec.label)
        self.label_edit.setAccessibleName(self.tr("Texto de ayuda"))
        self.label_edit.setPlaceholderText(self.tr("Lo que se ve al pasar el ratón (opcional)"))
        form.addRow(self.tr("A&yuda:"), self.label_edit)

        self.required_box = QCheckBox(self.tr("&Obligatorio: hay que rellenarlo"))
        self.required_box.setChecked(spec.required)
        form.addRow("", self.required_box)
        self.read_only_box = QCheckBox(self.tr("Solo &lectura: no se puede cambiar"))
        self.read_only_box.setChecked(spec.read_only)
        form.addRow("", self.read_only_box)

        # Text and dates.
        self.multiline_box = QCheckBox(self.tr("&Varias líneas"))
        self.multiline_box.setChecked(spec.multiline)
        self.length_box = NumberBox()
        self.length_box.setRange(0, 9999)
        self.length_box.setSpecialValueText(self.tr("Sin límite"))
        self.length_box.setValue(spec.max_length)
        self.length_box.setAccessibleName(self.tr("Máximo de letras"))
        self.comb_box = QCheckBox(self.tr("Una &casilla para cada letra (DNI, código postal…)"))
        self.comb_box.setChecked(spec.comb)
        self.comb_box.toggled.connect(self._comb_changed)
        self.align_box = QComboBox()
        self.align_box.setAccessibleName(self.tr("Alineación"))
        for value, name in (
            (0, self.tr("A la izquierda")),
            (1, self.tr("Centrado")),
            (2, self.tr("A la derecha")),
        ):
            self.align_box.addItem(name, value)
        self.align_box.setCurrentIndex(max(0, self.align_box.findData(spec.align)))
        self.date_box = QComboBox()
        self.date_box.setAccessibleName(self.tr("Formato de la fecha"))
        for pattern in design.DATE_FORMATS:
            example = form_calc.DateFormat(pattern).example()
            self.date_box.addItem(example, pattern)
        self.date_box.setCurrentIndex(
            max(0, self.date_box.findData(spec.date_format or design.DATE_FORMATS[0]))
        )
        self.multiline_box.toggled.connect(
            lambda wanted: self.comb_box.setChecked(False) if wanted else None
        )
        self.length_box.valueChanged.connect(
            lambda letters: None if letters else self.comb_box.setChecked(False)
        )
        # Lists.
        self.choices_edit = QPlainTextEdit("\n".join(spec.choices))
        self.choices_edit.setAccessibleName(self.tr("Opciones de la lista, una por línea"))
        self.choices_edit.setTabChangesFocus(True)
        self.choices_edit.setMinimumHeight(90)
        self.editable_box = QCheckBox(self.tr("Se puede &escribir otra cosa"))
        self.editable_box.setChecked(spec.editable)
        # Check boxes and options.
        self.on_edit = QLineEdit(spec.on)
        self.on_edit.setAccessibleName(self.tr("Valor al marcarla"))
        self.on_edit.setToolTip(
            self.tr("Lo que el formulario guarda cuando está marcada (solo letras y números)")
        )
        # Every kind.
        self.size_box = QComboBox()
        self.size_box.setAccessibleName(self.tr("Tamaño de la letra"))
        for size in design.FONT_SIZES:
            self.size_box.addItem(self.tr("Automático") if not size else f"{size:g}", size)
        index = self.size_box.findData(float(spec.font_size))
        if index < 0:
            self.size_box.addItem(f"{spec.font_size:g}", float(spec.font_size))
            index = self.size_box.count() - 1
        self.size_box.setCurrentIndex(index)
        self.border_box = QCheckBox(self.tr("Con &borde"))
        self.border_box.setChecked(spec.border)

        self.rows: dict[str, tuple[QLabel | None, QWidget]] = {}
        for key, text, widget in (
            ("multiline", "", self.multiline_box),
            ("length", self.tr("&Máximo de letras:"), self.length_box),
            ("comb", "", self.comb_box),
            ("align", self.tr("&Alineación:"), self.align_box),
            ("date", self.tr("&Formato:"), self.date_box),
            ("choices", self.tr("O&pciones:"), self.choices_edit),
            ("editable", "", self.editable_box),
            ("on", self.tr("&Valor al marcarla:"), self.on_edit),
            ("size", self.tr("&Letra:"), self.size_box),
            ("border", "", self.border_box),
        ):
            label = QLabel(text) if text else None
            if label is not None:
                label.setBuddy(widget)
            form.addRow(label if label is not None else "", widget)
            self.rows[key] = (label, widget)
        layout.addLayout(form)
        self.problem = QLabel()
        self.problem.setObjectName("dialogNote")
        self.problem.setWordWrap(True)
        layout.addWidget(self.problem)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh()

    @property
    def kind(self) -> str:
        return self.kind_box.currentData()

    def _refresh(self) -> None:
        kind = self.kind
        shown = {
            "multiline": kind == TEXT,
            "length": kind in (TEXT, DATE),
            "comb": kind == TEXT,
            "align": kind in (TEXT, DATE),
            "date": kind == DATE,
            "choices": kind in (COMBO, LIST),
            "editable": kind == COMBO,
            "on": kind in (CHECK, RADIO),
            "size": kind != SIGNATURE,
            "border": True,
        }
        for key, (label, widget) in self.rows.items():
            widget.setVisible(shown[key])
            if label is not None:
                label.setVisible(shown[key])
        self.read_only_box.setVisible(kind != SIGNATURE)
        current = self.name_box.currentText()
        self.name_box.clear()
        if kind == RADIO:
            self.name_label.setText(self.tr("&Grupo:"))
            self.name_box.addItems(self.groups)
            self.name_box.setToolTip(
                self.tr("Las opciones de un mismo grupo se excluyen: solo se puede marcar una")
            )
        else:
            self.name_label.setText(self.tr("&Nombre:"))
            self.name_box.setToolTip(self.tr("Cada campo tiene un nombre distinto"))
        self.name_box.setEditText(current)
        if kind in (CHECK, RADIO) and not self.on_edit.text().strip():
            self.on_edit.setText(design.default_on(kind))
        if kind in (COMBO, LIST) and not self.choices_edit.toPlainText().strip():
            self.choices_edit.setPlainText(
                "\n".join((self.tr("Opción 1"), self.tr("Opción 2"), self.tr("Opción 3")))
            )
        self.adjustSize()

    def _comb_changed(self, wanted: bool) -> None:
        """Cells ask for how many there are, and for one line."""
        if wanted:
            self.multiline_box.setChecked(False)
            if not self.length_box.value():
                self.length_box.setValue(CELLS)
            self.border_box.setChecked(True)  # it draws the lines between cells

    def answer(self) -> FieldSpec | None:
        """The field as the dialog says it is, or None (saying why) when it
        cannot be so."""
        kind = self.kind
        name = design.clean_name(self.name_box.currentText())
        if not name:
            self.problem.setText(self.tr("Escribe un nombre para el campo."))
            return None
        joins = kind == RADIO and name in self.groups
        if name in self.taken and not joins:
            self.problem.setText(
                self.tr("Ya hay otro campo que se llama «{name}». Elige otro nombre.").format(
                    name=name
                )
            )
            return None
        choices = tuple(
            line.strip() for line in self.choices_edit.toPlainText().splitlines() if line.strip()
        )
        if kind in (COMBO, LIST) and not choices:
            self.problem.setText(self.tr("Escribe al menos una opción, una por línea."))
            return None
        on = design.state_name(self.on_edit.text()) if kind in (CHECK, RADIO) else ""
        spec = replace(
            self.start,
            kind=kind,
            name=name,
            label=self.label_edit.text().strip(),
            required=self.required_box.isChecked(),
            read_only=self.read_only_box.isChecked() and kind != SIGNATURE,
            multiline=kind == TEXT and self.multiline_box.isChecked(),
            comb=kind == TEXT and self.comb_box.isChecked() and self.length_box.value() > 0,
            max_length=self.length_box.value() if kind in (TEXT, DATE) else 0,
            font_size=float(self.size_box.currentData() or 0) if kind != SIGNATURE else 0.0,
            align=int(self.align_box.currentData()) if kind in (TEXT, DATE) else 0,
            choices=choices if kind in (COMBO, LIST) else (),
            editable=kind == COMBO and self.editable_box.isChecked(),
            on=on,
            date_format=self.date_box.currentData() if kind == DATE else "",
            border=self.border_box.isChecked(),
        )
        if kind != self.start.kind and kind in (CHECK, RADIO, SIGNATURE):
            spec = replace(spec, value="")
        if kind in (CHECK, RADIO) and self.start.kind not in (CHECK, RADIO):
            x0, y0, x1, y1 = spec.rect
            side = min(x1 - x0, y1 - y0, 14.0)  # a box is small and square
            spec = replace(spec, rect=(x0, y0, x0 + side, y0 + side))
        if kind not in (CHECK, RADIO) and self.start.kind in (CHECK, RADIO):
            x0, y0, x1, y1 = spec.rect
            width, height = design.DEFAULT_SIZES[kind]
            spec = replace(spec, rect=(x0, y0, x0 + width, y0 + height))
        return spec

    def accept(self) -> None:  # noqa: D102
        spec = self.answer()
        if spec is None:
            return
        self.spec = spec
        super().accept()
