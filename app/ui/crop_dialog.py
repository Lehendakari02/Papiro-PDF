"""«Recortar páginas»: what to cut off and from which pages (see ``app.core.crop``)."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core.crop import SMALLEST, white_room
from app.core.printing import PageRangeError, Subset, choose_pages, parse_pages
from app.ui.crop_preview import CropPreview
from app.ui.number_box import DecimalBox

SETTING = "recortar"  # the way and the measures chosen last time
POINTS_PER_MM = 72 / 25.4
AUTO, ROOM, WHOLE = "auto", "room", "whole"
SIDES = ("izquierda", "arriba", "derecha", "abajo")  # in this order in ``CropChoice.how``
PICTURES_KEPT = 24
AIR_MM = 6  # paper left around what is printed, unless chosen otherwise


@dataclass(frozen=True)
class CropChoice:
    pages: list[int]  # counting from 0
    how: tuple  # ("auto", room), ("room", left, top, right, bottom) in points, or ("whole",)


class CropDialog(QDialog):
    """``choice`` holds the answer after ``exec`` accepted, or None. With the
    ``sizes`` of the pages, one is seen with what stays of it marked."""

    picture_wanted = Signal(int)  # the page (from 0) to draw; it comes to set_picture

    def __init__(
        self,
        page: int,
        page_count: int,
        remembered: object = None,
        parent: QWidget | None = None,
        sizes: list | None = None,
    ) -> None:
        super().__init__(parent)
        self._sizes = sizes or []
        self._shown = page
        self._pictures: dict[int, QImage] = {}
        self._page, self._page_count = page, page_count
        self.choice: CropChoice | None = None
        self.setWindowTitle(self.tr("Recortar páginas"))
        self.setMinimumWidth(460)
        stored = remembered if isinstance(remembered, dict) else {}
        whole = QVBoxLayout(self)
        whole.setContentsMargins(22, 18, 22, 18)
        whole.setSpacing(10)
        halves = QHBoxLayout()
        halves.setSpacing(24)
        whole.addLayout(halves, 1)
        layout = QVBoxLayout()
        layout.setSpacing(8)
        halves.addLayout(layout)
        self.side = self._page_side()
        self.side.setVisible(bool(self._sizes))
        halves.addWidget(self.side, 1)

        layout.addWidget(QLabel(self.tr("<b>Qué quitar</b>")))
        self.way_group = QButtonGroup(self)
        self.auto_button = QRadioButton(self.tr("Los márgenes &blancos (hasta lo impreso)"))
        self.room_button = QRadioButton(self.tr("Lo que marques en la página, o esta &medida:"))
        self.whole_button = QRadioButton(self.tr("&Nada: ver la página entera otra vez"))
        for button in (self.auto_button, self.room_button, self.whole_button):
            self.way_group.addButton(button)
            layout.addWidget(button)
            if button is self.auto_button:
                layout.addLayout(self._air(stored))
            if button is self.room_button:
                layout.addLayout(self._measures(stored))
        way = stored.get("modo")
        (self.room_button if way == ROOM else self.auto_button).setChecked(True)

        layout.addWidget(QLabel(self.tr("<b>Páginas</b>")))
        self.page_group = QButtonGroup(self)
        self.this_page = QRadioButton(self.tr("Solo es&ta página ({0})").format(page + 1))
        self.all_pages = QRadioButton(self.tr("&Todas ({0})").format(page_count))
        self.some_pages = QRadioButton(self.tr("&Estas páginas:"))
        self.pages_edit = QLineEdit()
        self.pages_edit.setAccessibleName(self.tr("Páginas que se recortan"))
        self.pages_edit.setPlaceholderText(self.tr("Por ejemplo: 1-5, 8, 12-"))
        self.pages_edit.textEdited.connect(lambda _text: self.some_pages.setChecked(True))
        for button in (self.this_page, self.all_pages, self.some_pages):
            self.page_group.addButton(button)
        self.all_pages.setChecked(True)
        layout.addWidget(self.this_page)
        layout.addWidget(self.all_pages)
        row = QHBoxLayout()
        row.addWidget(self.some_pages)
        row.addWidget(self.pages_edit, 1)
        layout.addLayout(row)
        self.subset_box = QComboBox()
        self.subset_box.setAccessibleName(self.tr("Cuáles de ellas"))
        self.subset_box.addItem(self.tr("Todas"), Subset.ALL)
        self.subset_box.addItem(self.tr("Solo las impares (1, 3, 5…)"), Subset.ODD)
        self.subset_box.addItem(self.tr("Solo las pares (2, 4, 6…)"), Subset.EVEN)
        self.subset_box.setToolTip(
            self.tr("En un libro escaneado, el margen cambia de lado de una página a otra")
        )
        subset_label = QLabel(self.tr("C&uáles:"))
        subset_label.setBuddy(self.subset_box)
        subset_row = QHBoxLayout()
        subset_row.addWidget(subset_label)
        subset_row.addWidget(self.subset_box, 1)
        layout.addLayout(subset_row)

        note = QLabel(
            self.tr(
                "Lo recortado se esconde en todos los lectores, al ver y al imprimir, "
                "pero sigue dentro del archivo. Para quitar datos de verdad, usa "
                "«Tapar datos». Deshacer lo vuelve a enseñar."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        self.problem = QLabel()
        self.problem.setObjectName("dialogError")
        self.problem.setWordWrap(True)
        self.problem.hide()
        layout.addWidget(self.problem)
        layout.addStretch(1)
        whole.addWidget(note)

        buttons = QDialogButtonBox()
        buttons.addButton(self.tr("Recortar"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        whole.addWidget(buttons)
        for button in (self.auto_button, self.room_button, self.whole_button):
            button.toggled.connect(lambda on: on and self.refresh())
        self.air_box.valueChanged.connect(lambda _value: self.refresh())
        for box in self.measure_boxes.values():
            box.valueChanged.connect(lambda _value: self.refresh())

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        wanted = super().sizeHint()
        return wanted.expandedTo(QSize(760, 620)) if self._sizes else wanted

    # ---- the page ---------------------------------------------------------

    def _page_side(self) -> QWidget:
        side = QWidget()
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel()
        self.before_button, self.after_button = QToolButton(), QToolButton()
        titles = QHBoxLayout()
        titles.addWidget(self.title)
        titles.addStretch(1)
        for button, text, name, step in (
            (self.before_button, "‹", self.tr("Página anterior"), -1),
            (self.after_button, "›", self.tr("Página siguiente"), 1),
        ):
            button.setText(text)
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.setVisible(self._page_count > 1)
            button.clicked.connect(lambda _checked=False, by=step: self._move(by))
            titles.addWidget(button)
        column.addLayout(titles)
        self.preview = CropPreview()
        self.preview.setAccessibleName(self.tr("La página, con la parte que queda"))
        self.preview.cut.connect(self._cut_by_hand)
        column.addWidget(self.preview, 1)
        self.told = QLabel()
        self.told.setObjectName("dialogNote")
        self.told.setWordWrap(True)
        self.told.setMinimumHeight(self.told.fontMetrics().height() * 2 + 4)
        self.told.setAlignment(Qt.AlignmentFlag.AlignTop)
        column.addWidget(self.told)
        return side

    def _move(self, step: int) -> None:
        self._shown = max(0, min(self._shown + step, self._page_count - 1))
        self.refresh()

    def set_picture(self, page: int, picture: QImage) -> None:
        self._pictures[page] = picture
        while len(self._pictures) > PICTURES_KEPT:
            self._pictures.pop(next(iter(self._pictures)))
        if page == self._shown:
            self.refresh()

    def _cut_by_hand(self, cut: tuple) -> None:
        """What is marked on the page goes to the measures, and is used."""
        for key, points in zip(SIDES, cut, strict=True):
            box = self.measure_boxes[key]
            box.blockSignals(True)
            box.setValue(points / POINTS_PER_MM)
            box.blockSignals(False)
        self.room_button.blockSignals(True)  # the page shows it already
        self.room_button.setChecked(True)
        self.room_button.blockSignals(False)
        self._tell(cut)

    def _white(self) -> tuple[float, float, float, float] | None:
        """The white margins of the page being seen, as they will be cut."""
        picture = self._pictures.get(self._shown)
        if picture is None:
            return None
        grey = picture.convertToFormat(QImage.Format.Format_Grayscale8)
        width, stride = grey.width(), grey.bytesPerLine()
        scale = self._sizes[self._shown].width / max(1, width)
        room = self.air_box.value() * POINTS_PER_MM
        return white_room(bytes(grey.constBits()), width, grey.height(), stride, scale, room)

    def refresh(self) -> None:
        """Show the page and what stays of it, as it is chosen now."""
        if not self._sizes:
            return
        size = self._sizes[self._shown]
        picture = self._pictures.get(self._shown)
        if picture is None:
            self.picture_wanted.emit(self._shown)
        self.title.setText(self.tr("Página {0} de {1}").format(self._shown + 1, self._page_count))
        self.before_button.setEnabled(self._shown > 0)
        self.after_button.setEnabled(self._shown < self._page_count - 1)
        self.preview.by_hand = not self.whole_button.isChecked()
        self.preview.show_page((size.width, size.height), picture)
        if self.auto_button.isChecked():
            cut = self._white() or (0.0, 0.0, 0.0, 0.0)
        elif self.room_button.isChecked():
            cut = tuple(self.measure_boxes[key].value() * POINTS_PER_MM for key in SIDES)
        else:
            cut = (0.0, 0.0, 0.0, 0.0)
        self.preview.show_cut(*cut)
        self._tell(cut)

    def _tell(self, cut: tuple) -> None:
        if self.whole_button.isChecked():
            self.told.setText(self.tr("Se vuelve a ver todo lo que estaba recortado."))
            return
        size = self._sizes[self._shown]
        width = (size.width - cut[0] - cut[2]) / POINTS_PER_MM
        height = (size.height - cut[1] - cut[3]) / POINTS_PER_MM
        if min(width, height) * POINTS_PER_MM < SMALLEST:
            self.told.setText(self.tr("No queda casi nada: esta página no se recortará."))
            return
        self.told.setText(
            self.tr(
                "Queda de {0:.0f} × {1:.0f} mm. Arrastra en la página para marcar la parte "
                "que queda."
            ).format(width, height)
        )

    def _air(self, stored: dict) -> QHBoxLayout:
        """How much paper stays around what is printed (6 mm unless changed)."""
        row = QHBoxLayout()
        row.setContentsMargins(28, 0, 0, 4)
        label = QLabel(self.tr("Dejar alrededor:"))
        self.air_box = DecimalBox()
        self.air_box.setRange(0, 100)
        self.air_box.setDecimals(0)
        self.air_box.setSuffix(" mm")
        self.air_box.setAccessibleName(self.tr("Margen que se deja alrededor de lo impreso"))
        self.air_box.setToolTip(
            self.tr("Papel blanco que queda alrededor del texto. 0 lo deja pegado al texto.")
        )
        value = stored.get("aire", AIR_MM)
        self.air_box.setValue(float(value) if isinstance(value, int | float) else AIR_MM)
        self.air_box.valueChanged.connect(lambda _value: self.auto_button.setChecked(True))
        label.setBuddy(self.air_box)
        row.addWidget(label)
        row.addWidget(self.air_box)
        row.addStretch(1)
        return row

    def _measures(self, stored: dict) -> QGridLayout:
        grid = QGridLayout()
        grid.setContentsMargins(28, 0, 0, 4)
        grid.setHorizontalSpacing(10)
        self.measure_boxes: dict[str, QDoubleSpinBox] = {}
        sides = (
            ("izquierda", self.tr("Izquierda:")),
            ("arriba", self.tr("Arriba:")),
            ("derecha", self.tr("Derecha:")),
            ("abajo", self.tr("Abajo:")),
        )
        for index, (key, name) in enumerate(sides):
            box = DecimalBox()
            box.setRange(0, 1000)
            box.setDecimals(1)
            box.setSuffix(" mm")
            box.setAccessibleName(name.rstrip(":"))
            value = stored.get(key, 10)
            box.setValue(float(value) if isinstance(value, int | float) else 10.0)
            box.valueChanged.connect(lambda _value: self.room_button.setChecked(True))
            self.measure_boxes[key] = box
            grid.addWidget(QLabel(name), index // 2, (index % 2) * 2)
            grid.addWidget(box, index // 2, (index % 2) * 2 + 1)
        return grid

    def remembered(self) -> dict:
        """What to keep for the next time: the way and the measures."""
        kept = {key: box.value() for key, box in self.measure_boxes.items()}
        kept["modo"] = ROOM if self.room_button.isChecked() else AUTO
        kept["aire"] = self.air_box.value()
        return kept

    def pages(self) -> list[int]:
        return choose_pages(self._asked_pages(), self.subset_box.currentData())

    def _asked_pages(self) -> list[int]:
        if self.this_page.isChecked():
            return [self._page]
        if self.all_pages.isChecked():
            return list(range(self._page_count))
        return parse_pages(self.pages_edit.text(), self._page_count)

    def accept(self) -> None:
        try:
            pages = self.pages()
        except PageRangeError:
            self.problem.setText(
                self.tr("No entiendo esas páginas. Escribe, por ejemplo: 1-5, 8, 12-")
            )
            self.problem.show()
            return
        if not pages:
            self.problem.setText(self.tr("Entre esas páginas no hay ninguna de las que pides."))
            self.problem.show()
            return
        if self.whole_button.isChecked():
            how: tuple = (WHOLE,)
        elif self.auto_button.isChecked():
            how = (AUTO, self.air_box.value() * POINTS_PER_MM)
        else:
            sizes = [self.measure_boxes[key].value() * POINTS_PER_MM for key in SIDES]
            if not any(sizes):
                self.problem.setText(self.tr("Pon cuántos milímetros quitar de algún lado."))
                self.problem.show()
                return
            how = (ROOM, *sizes)
        self.choice = CropChoice(pages, how)
        super().accept()
