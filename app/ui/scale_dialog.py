"""The scale of a plan: how many metres each centimetre of the paper is.

Three ways to give it: the one written on the plan (1:50), something measured
on it whose real length is known, or none (then the paper itself is measured).
It opens by itself the first time something is measured on a page that does
not say its scale.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from app.core.measures import (
    MAX_DECIMALS,
    PAPER,
    UNITS,
    Scale,
    new_scale,
    number_text,
    read_number,
    read_ratio,
    scale_from_known,
)
from app.core.properties import known_paper
from app.ui.number_box import NumberBox

USUAL = ("1:20", "1:25", "1:50", "1:75", "1:100", "1:200", "1:500", "1:1000", "1:2000")
WRITTEN, KNOWN, NONE = "written", "known", "none"


@dataclass(frozen=True)
class ScaleChoice:
    scale: Scale
    every_page: bool
    remeasure: bool


class ScaleDialog(QDialog):
    """``choice`` holds the answer after ``exec`` accepted; ``wants_to_measure``,
    that the user goes to the page to measure something known first."""

    def __init__(
        self,
        size: tuple[float, float],
        page_count: int = 1,
        length: float = 0.0,
        now: Scale | None = None,
        remembered: object = None,
        has_measures: bool = False,
        known_first: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._length = length  # of what was measured, in points
        self._comma = QLocale().decimalPoint() == ","
        stored = remembered if isinstance(remembered, dict) else {}
        self.choice: ScaleChoice | None = None
        self.wants_to_measure = False
        self.setWindowTitle(self.tr("Escala del plano"))
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)

        self.ways = QButtonGroup(self)
        self.written_button = QRadioButton(self.tr("La que pone en el &plano:"))
        self.known_button = QRadioButton(self.tr("Lo que he medido &mide:"))
        self.none_button = QRadioButton(self.tr("&Sin escala: medir el papel, en centímetros"))
        for button in (self.written_button, self.known_button, self.none_button):
            self.ways.addButton(button)

        row = QHBoxLayout()
        row.addWidget(self.written_button)
        self.ratio_box = QComboBox()
        self.ratio_box.setEditable(True)
        # Without it: Intro would choose the first one of the list, not what is written.
        self.ratio_box.setCompleter(None)
        self.ratio_box.addItems(USUAL)
        self.ratio_box.setAccessibleName(self.tr("Escala, por ejemplo 1:50"))
        self.ratio_box.setMinimumWidth(120)
        row.addWidget(self.ratio_box)
        row.addStretch(1)
        layout.addLayout(row)
        self.paper_label = self._hint(self._paper_said(size))
        layout.addWidget(self.paper_label)

        layout.addSpacing(4)
        row = QHBoxLayout()
        row.addWidget(self.known_button)
        self.real_box = QLineEdit()
        self.real_box.setAccessibleName(self.tr("Lo que mide en realidad"))
        self.real_box.setPlaceholderText(number_text(3.5, 2, self._comma))
        self.real_box.setMaximumWidth(110)
        self.real_unit = self._units()
        self.real_unit.setAccessibleName(self.tr("Unidad de lo que mide en realidad"))
        row.addWidget(self.real_box)
        row.addWidget(self.real_unit)
        row.addStretch(1)
        layout.addLayout(row)
        self.measure_button = QPushButton(self.tr("Medir algo que sé cuánto mide…"))
        self.measure_button.setToolTip(
            self.tr("Un clic en cada extremo de una pared, una puerta o una cota del plano")
        )
        self.measure_button.clicked.connect(self._go_and_measure)
        row = QHBoxLayout()
        row.setContentsMargins(24, 0, 0, 0)
        row.addWidget(self.measure_button)
        row.addStretch(1)
        layout.addLayout(row)
        measured = length > 0
        self.measure_button.setVisible(not measured)
        if not measured:
            self.known_button.setText(self.tr("La saco &midiendo algo conocido:"))
            self.known_button.setEnabled(False)
            self.real_box.hide()
            self.real_unit.hide()

        layout.addSpacing(4)
        layout.addWidget(self.none_button)

        layout.addSpacing(8)
        row = QHBoxLayout()
        label = QLabel(self.tr("&Dar las medidas en"))
        self.unit_box = self._units()
        label.setBuddy(self.unit_box)
        row.addWidget(label)
        row.addWidget(self.unit_box)
        self.decimals_label = QLabel(self.tr("&con"))
        self.decimals_box = NumberBox()
        self.decimals_box.setRange(0, MAX_DECIMALS)
        self.decimals_box.setSuffix(self.tr(" decimales"))
        self.decimals_box.setAccessibleName(self.tr("Decimales"))
        self.decimals_label.setBuddy(self.decimals_box)
        row.addWidget(self.decimals_label)
        row.addWidget(self.decimals_box)
        row.addStretch(1)
        layout.addLayout(row)

        self.every_page = QCheckBox(self.tr("La misma escala en &todas las páginas"))
        self.every_page.setVisible(page_count > 1)
        self.every_page.setChecked(bool(stored.get("every_page")) and page_count > 1)
        layout.addWidget(self.every_page)
        self.remeasure = QCheckBox(self.tr("Cambiar también las medidas &ya puestas"))
        self.remeasure.setChecked(True)
        self.remeasure.setVisible(has_measures)
        layout.addWidget(self.remeasure)

        self.preview = QLabel()
        self.preview.setObjectName("scalePreview")
        self.preview.setWordWrap(True)
        self.preview.setMinimumHeight(self.preview.fontMetrics().height() * 2 + 6)
        layout.addWidget(self.preview)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self._start(now, stored, known_first and measured)
        self.ratio_box.editTextChanged.connect(lambda _text: self._typed(self.written_button))
        self.real_box.textEdited.connect(lambda _text: self._typed(self.known_button))
        self.real_unit.currentIndexChanged.connect(lambda _index: self._typed(self.known_button))
        self.unit_box.currentIndexChanged.connect(lambda _index: self._unit_chosen())
        self.decimals_box.valueChanged.connect(lambda _value: self._show())
        self.ways.buttonToggled.connect(lambda _button, _on: self._show())
        self._show()

    # ---- how it starts ---------------------------------------------------------

    def _hint(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("hintLabel")
        label.setWordWrap(True)
        label.setContentsMargins(24, 0, 0, 0)
        return label

    def _units(self) -> QComboBox:
        box = QComboBox()
        for unit, name in (
            ("m", self.tr("metros (m)")),
            ("cm", self.tr("centímetros (cm)")),
            ("mm", self.tr("milímetros (mm)")),
            ("km", self.tr("kilómetros (km)")),
            ("ft", self.tr("pies (ft)")),
            ("in", self.tr("pulgadas (in)")),
            ("yd", self.tr("yardas (yd)")),
            ("mi", self.tr("millas (mi)")),
        ):
            box.addItem(name, unit)
        return box

    def _paper_said(self, size: tuple[float, float]) -> str:
        width, height = (number_text(side * 2.54 / 72, 1, self._comma) for side in size)
        name = known_paper(*size)
        paper = self.tr("{0} × {1} cm").format(width, height)
        paper = f"{name}, {paper}" if name else paper
        return self.tr(
            "Suele estar en una esquina. Sirve si esta página ({0}) es del tamaño del plano "
            "original; si se redujo o se amplió, mide algo conocido."
        ).format(paper)

    def _start(self, now: Scale | None, stored: dict, known: bool) -> None:
        unit = str(stored.get("unit", "m"))
        decimals = stored.get("decimals")
        ratio = stored.get("ratio") if isinstance(stored.get("ratio"), str) else "1:50"
        if now is not None and not now.on_paper:
            unit, decimals, ratio = now.unit, now.decimals, now.title(self._comma)
        unit = unit if unit in UNITS else "m"
        self.ratio_box.setCurrentText(ratio)
        for box in (self.unit_box, self.real_unit):
            box.setCurrentIndex(box.findData(unit))
        good = isinstance(decimals, int) and not isinstance(decimals, bool)
        self.decimals_box.setValue(decimals if good else UNITS[unit][1])
        if known:
            self.known_button.setChecked(True)
            self.real_box.setFocus()
        elif now is not None and now.on_paper:
            self.none_button.setChecked(True)
        else:
            self.written_button.setChecked(True)
            self.ratio_box.setFocus()
            self.ratio_box.lineEdit().selectAll()

    # ---- while it is filled in ------------------------------------------------------

    def _typed(self, way: QRadioButton) -> None:
        way.setChecked(True)
        self._show()

    def _unit_chosen(self) -> None:
        self.decimals_box.setValue(UNITS[self.unit_box.currentData()][1])
        self._show()

    @property
    def way(self) -> str:
        if self.known_button.isChecked():
            return KNOWN
        return NONE if self.none_button.isChecked() else WRITTEN

    def scale(self) -> Scale | None:
        """The scale as it is filled in now, or None if it cannot be one."""
        unit, decimals = self.unit_box.currentData(), self.decimals_box.value()
        try:
            if self.way == NONE:
                return PAPER
            if self.way == WRITTEN:
                ratio = read_ratio(self.ratio_box.currentText())
                return new_scale(ratio, unit, decimals) if ratio else None
            real = read_number(self.real_box.text())
            if not real:
                return None
            known = scale_from_known(self._length, real, self.real_unit.currentData())
            return new_scale(known.ratio, unit, decimals)
        except ValueError:
            return None

    def _show(self) -> None:
        paper = self.way == NONE
        for widget in (self.unit_box, self.decimals_box):
            widget.setEnabled(not paper)
        scale = self.scale()
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(scale is not None)
        if scale is None:
            if self.way == WRITTEN:
                text = self.tr("Escribe la escala como en el plano: 1:50, 1:100…")
            else:
                text = self.tr("Escribe cuánto mide en realidad lo que acabas de medir.")
        elif self.way == KNOWN:
            text = self.tr("La escala sale {0}.").format(scale.title(self._comma))
        else:
            one = number_text(scale.length(72 / 2.54), max(scale.decimals, 1), self._comma)
            text = self.tr("1 cm del papel son {0} {1}.").format(one, scale.unit)
            if self._length:
                measured = number_text(scale.length(self._length), scale.decimals, self._comma)
                text += " " + self.tr("Lo que acabas de medir: {0} {1}.").format(
                    measured, scale.unit
                )
        self.preview.setText(text)

    def _go_and_measure(self) -> None:
        self.wants_to_measure = True
        self.reject()

    def _accept(self) -> None:
        scale = self.scale()
        if scale is None:
            return
        self.choice = ScaleChoice(scale, self.every_page.isChecked(), self.remeasure.isChecked())
        self.accept()

    def to_setting(self) -> dict:
        """What is offered the next time."""
        return {
            "ratio": self.ratio_box.currentText(),
            "unit": self.unit_box.currentData(),
            "decimals": self.decimals_box.value(),
            "every_page": self.every_page.isChecked(),
        }
