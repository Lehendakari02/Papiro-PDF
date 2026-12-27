"""How a poster is shared out: its size, the glued part and a preview.

It is the right side of the print window when «Póster» is chosen. The
arithmetic is in ``core/printing``; here it is asked and drawn.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core.printing import (
    MAX_OVERLAP_MM,
    MAX_POSTER_SHEETS,
    POINTS_PER_MM,
    Poster,
    PosterPlan,
    PosterSize,
    plan_poster,
)

MAX_SIDE = 20  # sheets across or down
_CM = POINTS_PER_MM * 10


@dataclass(frozen=True)
class PosterPaper:
    """The paper of a printer and what it can print of it, in points."""

    name: str
    upright: tuple[float, float]
    sideways: tuple[float, float]


A4 = PosterPaper("A4", (567.0, 814.0), (814.0, 567.0))


class PosterPreview(QWidget):
    """The poster put together: the page, and over it the sheets it comes out in."""

    def __init__(self) -> None:
        super().__init__()
        self._plan: PosterPlan | None = None
        self._picture: QImage | None = None
        self.setMinimumSize(300, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(340, 330)

    def show_plan(self, plan: PosterPlan | None, picture: QImage | None) -> None:
        self._plan, self._picture = plan, picture
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt's name)
        plan = self._plan
        if plan is None or not plan.sheets:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        across, down = plan.cell_width - plan.overlap, plan.cell_height - plan.overlap
        # All the paper, with what is left over of the last sheets.
        whole_width = across * plan.columns + plan.overlap
        whole_height = down * plan.rows + plan.overlap
        room = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        scale = min(room.width() / whole_width, room.height() / whole_height)
        painter.translate(
            room.left() + (room.width() - whole_width * scale) / 2,
            room.top() + (room.height() - whole_height * scale) / 2,
        )
        paper = QRectF(0, 0, whole_width * scale, whole_height * scale)
        painter.fillRect(paper, QColor(236, 236, 236))
        page = QRectF(0, 0, plan.width * scale, plan.height * scale)
        painter.fillRect(page, QColor(255, 255, 255))
        if self._picture is not None:
            painter.drawImage(page, self._picture)
        # What two sheets repeat, to glue one on the other.
        glued = QColor(20, 110, 220, 70)
        for column in range(1, plan.columns):
            strip = QRectF(column * across * scale, 0, plan.overlap * scale, paper.height())
            painter.fillRect(strip, glued)
        for row in range(1, plan.rows):
            strip = QRectF(0, row * down * scale, paper.width(), plan.overlap * scale)
            painter.fillRect(strip, glued)
        pen = QPen(QColor(20, 110, 220), 1.6)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for column in range(1, plan.columns):
            x = column * across * scale
            painter.drawLine(QPointF(x, 0), QPointF(x, paper.height()))
        for row in range(1, plan.rows):
            y = row * down * scale
            painter.drawLine(QPointF(0, y), QPointF(paper.width(), y))
        painter.drawRect(paper)
        cell = min(across, down) * scale
        if cell < 14:
            return  # so many sheets that the numbers would hide the page
        font = QFont(self.font())
        font.setPixelSize(int(min(30, max(9, cell * 0.35))))
        font.setBold(True)
        for number, sheet in enumerate(plan.sheets, start=1):
            box = QRectF(
                sheet.column * across * scale,
                sheet.row * down * scale,
                across * scale,
                down * scale,
            )
            path = QPainterPath()
            path.addText(QPointF(0, 0), font, str(number))
            path.translate(box.center() - path.boundingRect().center())
            halo = QPen(QColor(255, 255, 255), 5)
            halo.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(halo)
            painter.drawPath(path)
            painter.fillPath(path, QColor(20, 90, 190))


class PosterBox(QWidget):
    """The options of a poster. ``poster()`` gives them."""

    changed = Signal()
    # The picture of a page is wanted for the preview (its number, from 0).
    # It comes back through ``set_picture``.
    picture_wanted = Signal(int)

    def __init__(
        self,
        page_sizes: list,
        paper_of: Callable[[str], PosterPaper] | None,
        remembered: object,
    ) -> None:
        super().__init__()
        self._sizes = page_sizes
        self._paper_of = paper_of or (lambda _printer: A4)
        self._papers: dict[str, PosterPaper] = {}
        self.paper = A4
        self._pages: list[int] = []
        self._shown = 0  # position in self._pages
        self._pictures: dict[int, QImage] = {}
        self._asked = -1  # the page whose picture was asked for last
        stored = remembered if isinstance(remembered, dict) else {}

        def number(key: str, low: float, high: float, default: float) -> float:
            value = stored.get(key)
            good = isinstance(value, int | float) and not isinstance(value, bool)
            return value if good and low <= value <= high else default

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.form = QFormLayout()
        self.form.setHorizontalSpacing(14)
        self.form.setVerticalSpacing(8)
        self.size_box = QComboBox()
        self.size_box.setAccessibleName(self.tr("Tamaño del póster"))
        self.size_box.addItem(self.tr("Lo que quepa en estas hojas"), PosterSize.SHEETS)
        self.size_box.addItem(self.tr("El tamaño real del documento"), PosterSize.ACTUAL)
        self.size_box.addItem(self.tr("Con este ancho"), PosterSize.WIDTH)
        self.size_box.addItem(self.tr("Agrandar o encoger"), PosterSize.PERCENT)
        wanted = PosterSize.from_setting(stored.get("tamano"))
        self.size_box.setCurrentIndex(self.size_box.findData(wanted))
        self.form.addRow(self.tr("Tamaño del póster:"), self.size_box)

        self.columns_box = QSpinBox()
        self.columns_box.setRange(1, MAX_SIDE)
        self.columns_box.setValue(int(number("ancho_hojas", 1, MAX_SIDE, 2)))
        self.columns_box.setAccessibleName(self.tr("Hojas de ancho"))
        self.rows_box = QSpinBox()
        self.rows_box.setRange(1, MAX_SIDE)
        self.rows_box.setValue(int(number("alto_hojas", 1, MAX_SIDE, 2)))
        self.rows_box.setAccessibleName(self.tr("Hojas de alto"))
        self.sheets_row = QWidget()
        row = QHBoxLayout(self.sheets_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.columns_box)
        row.addWidget(QLabel(self.tr("de ancho  ×")))
        row.addWidget(self.rows_box)
        row.addWidget(QLabel(self.tr("de alto")))
        row.addStretch(1)
        self.form.addRow(self.tr("Hojas:"), self.sheets_row)

        self.width_box = QDoubleSpinBox()
        self.width_box.setRange(5, 1000)
        self.width_box.setDecimals(1)
        self.width_box.setSuffix(" cm")
        self.width_box.setValue(number("ancho_cm", 5, 1000, 60.0))
        self.width_box.setAccessibleName(self.tr("Ancho del póster"))
        self.form.addRow(self.tr("Ancho del póster:"), self.width_box)
        self.percent_box = QSpinBox()
        self.percent_box.setRange(10, 2000)
        self.percent_box.setSuffix(" %")
        self.percent_box.setValue(int(number("porcentaje", 10, 2000, 200)))
        self.percent_box.setAccessibleName(self.tr("Tanto por ciento"))
        self.percent_box.setToolTip(self.tr("100 % es el tamaño real; 200 %, el doble de ancho"))
        self.form.addRow(self.tr("Tanto por ciento:"), self.percent_box)

        self.overlap_box = QSpinBox()
        self.overlap_box.setRange(0, int(MAX_OVERLAP_MM))
        self.overlap_box.setSuffix(" mm")
        self.overlap_box.setValue(int(number("solape", 0, MAX_OVERLAP_MM, 10)))
        self.overlap_box.setAccessibleName(self.tr("Parte que se repite para pegar"))
        self.overlap_box.setToolTip(
            self.tr("Lo que cada hoja repite de la de al lado, para pegar una encima de otra")
        )
        self.form.addRow(self.tr("Se repite para pegar:"), self.overlap_box)
        layout.addLayout(self.form)
        self.marks_box = QCheckBox(self.tr("Marcas para cortar y el número de cada hoja"))
        self.marks_box.setChecked(stored.get("marcas") is not False)
        layout.addWidget(self.marks_box)

        self.title = QLabel()
        self.before_button = QToolButton()
        self.before_button.setText("‹")
        self.before_button.setAccessibleName(self.tr("Página anterior"))
        self.after_button = QToolButton()
        self.after_button.setText("›")
        self.after_button.setAccessibleName(self.tr("Página siguiente"))
        self.before_button.clicked.connect(lambda _checked=False: self._move(-1))
        self.after_button.clicked.connect(lambda _checked=False: self._move(1))
        titles = QHBoxLayout()
        titles.addWidget(self.title)
        titles.addStretch(1)
        titles.addWidget(self.before_button)
        titles.addWidget(self.after_button)
        layout.addLayout(titles)
        self.preview = PosterPreview()
        layout.addWidget(self.preview, 1)
        self.note = QLabel()
        self.note.setObjectName("dialogNote")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)

        self.size_box.currentIndexChanged.connect(lambda _index: self._changed())
        self.marks_box.toggled.connect(lambda _on: self._changed())
        for box in (
            self.columns_box,
            self.rows_box,
            self.width_box,
            self.percent_box,
            self.overlap_box,
        ):
            box.valueChanged.connect(lambda _value: self._changed())
        self._show_fields()

    # ---- what it says ---------------------------------------------------

    def poster(self) -> Poster:
        return Poster(
            self.size_box.currentData(),
            self.columns_box.value(),
            self.rows_box.value(),
            self.width_box.value(),
            self.percent_box.value(),
            float(self.overlap_box.value()),
            self.marks_box.isChecked(),
        )

    def to_remember(self) -> dict:
        poster = self.poster()
        return {
            "tamano": poster.size.value,
            "ancho_hojas": poster.columns,
            "alto_hojas": poster.rows,
            "ancho_cm": poster.width_cm,
            "porcentaje": poster.percent,
            "solape": int(poster.overlap_mm),
            "marcas": poster.marks,
        }

    def plan(self, page: int) -> PosterPlan:
        size = self._sizes[page]
        return plan_poster(
            size.width, size.height, self.paper.upright, self.paper.sideways, self.poster()
        )

    def sheets_of(self, pages: list[int]) -> int:
        """How many sheets these pages take; 0 if one of them takes too many."""
        total = 0
        known: dict[tuple[float, float], int] = {}  # most documents have one size
        for page in pages:
            size = (self._sizes[page].width, self._sizes[page].height)
            if size not in known:
                known[size] = len(self.plan(page).sheets)
            if not known[size]:
                return 0
            total += known[size]
        return total

    # ---- what it is told ------------------------------------------------

    def set_printer(self, printer: str) -> None:
        if printer not in self._papers:
            self._papers[printer] = self._paper_of(printer)
        self.paper = self._papers[printer]

    def set_pages(self, pages: list[int]) -> None:
        """The pages to print: the preview goes through them."""
        shown = self._pages[self._shown] if self._pages else None
        self._pages = list(pages)
        self._shown = self._pages.index(shown) if shown in self._pages else 0
        self.refresh()

    def set_picture(self, page: int, picture: QImage) -> None:
        self._pictures[page] = picture
        if self._pages and page == self._pages[self._shown]:
            self.refresh()

    def forget_pictures(self) -> None:
        """They are not as the pages will be printed any more."""
        self._pictures.clear()
        self._asked = -1

    def refresh(self) -> None:
        several = len(self._pages) > 1
        for button in (self.before_button, self.after_button):
            button.setVisible(several)
        self.before_button.setEnabled(self._shown > 0)
        self.after_button.setEnabled(self._shown < len(self._pages) - 1)
        if not self._pages:
            self.title.clear()
            self.note.clear()
            self.preview.show_plan(None, None)
            return
        page = self._pages[self._shown]
        plan = self.plan(page)
        picture = self._pictures.get(page)
        if picture is None and page != self._asked:
            self._asked = page  # once: a big plan takes a while
            self.picture_wanted.emit(page)
        self.title.setText(self.tr("Así se reparte la página {0}").format(page + 1))
        self.preview.show_plan(plan, picture)
        if not plan.sheets:
            self.note.setText(
                self.tr("Saldrían {0} hojas de esa página, y el máximo es {1}.").format(
                    plan.columns * plan.rows, MAX_POSTER_SHEETS
                )
            )
            return
        # The decimal comma or point of the language, as in the box above.
        width, height = (
            self.locale().toString(length / _CM, "f", 1) for length in (plan.width, plan.height)
        )
        count = len(plan.sheets)
        how = (
            self.tr("{0} hoja {1}.")
            if count == 1
            else self.tr("{0} hojas {1}: {2} de ancho y {3} de alto.")
        ).format(count, self._paper_name(plan.landscape), plan.columns, plan.rows)
        self.note.setText(
            how
            + " "
            + self.tr("El póster mide {0} × {1} cm, al {2} % de su tamaño.").format(
                width, height, round(plan.scale * 100)
            )
            + (" " + self._how_to_glue(plan) if count > 1 else "")
        )

    def _paper_name(self, landscape: bool) -> str:
        return (self.tr("{0} tumbadas") if landscape else self.tr("{0} de pie")).format(
            self.paper.name
        )

    def _how_to_glue(self, plan: PosterPlan) -> str:
        if plan.overlap <= 0:
            return self.tr("Recorta los bordes blancos y pega las hojas una al lado de otra.")
        return self.tr(
            "Recorta el borde de arriba y el de la izquierda de cada hoja y pégala encima de "
            "la franja azul de la anterior."
        )

    # ---- internals ------------------------------------------------------

    def _move(self, step: int) -> None:
        self._shown = min(max(0, self._shown + step), len(self._pages) - 1)
        self.refresh()

    def _show_fields(self) -> None:
        size = self.size_box.currentData()
        self.form.setRowVisible(self.sheets_row, size is PosterSize.SHEETS)
        self.form.setRowVisible(self.width_box, size is PosterSize.WIDTH)
        self.form.setRowVisible(self.percent_box, size is PosterSize.PERCENT)

    def _changed(self) -> None:
        self._show_fields()
        self.refresh()
        self.changed.emit()
