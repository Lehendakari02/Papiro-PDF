"""How the pages will come out on the paper: the right side of the print
window. (A poster has its own, in ``poster_box``.)

The places come from ``core/printing.Layout``, the same one the printing uses.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from app.core.printing import BOOKLET, Layout
from app.ui.printer_papers import A4, PrinterPaper

PICTURES_KEPT = 48  # pages already drawn, to go back and forth


class SheetPicture(QWidget):
    """A sheet of paper with its pages, as small as it needs to be."""

    def __init__(self) -> None:
        super().__init__()
        self.paper = QRectF()  # the whole sheet, and what can be printed of it
        self.area = QRectF()
        self.boxes: list[tuple[int, QRectF]] = []
        self.pictures: dict[int, QImage] = {}
        self.grey = self.frame = self.fold = False
        self.setMinimumSize(280, 280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(330, 400)

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt's name)
        if self.paper.isEmpty() or not self.boxes:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        room = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        scale = min(room.width() / self.paper.width(), room.height() / self.paper.height())
        painter.translate(
            room.center().x() - self.paper.width() * scale / 2,
            room.center().y() - self.paper.height() * scale / 2,
        )
        painter.scale(scale, scale)
        painter.fillRect(self.paper, QColor(255, 255, 255))
        painter.save()
        painter.setClipRect(self.area)  # the printer reaches no further
        for page, box in self.boxes:
            picture = self.pictures.get(page)
            if picture is None:
                painter.fillRect(box, QColor(242, 243, 246))  # being drawn
                continue
            if self.grey:
                picture = picture.convertToFormat(QImage.Format.Format_Grayscale8)
            painter.drawImage(box, picture)
            if self.frame:
                painter.setPen(QPen(QColor(120, 120, 120), 0.5))
                painter.drawRect(box)
        painter.restore()
        line = QPen(QColor(150, 160, 180), 1, Qt.PenStyle.DashLine)
        line.setCosmetic(True)
        painter.setPen(line)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self.area)
        if self.fold:
            middle = self.area.center().x()
            painter.drawLine(middle, self.paper.top(), middle, self.paper.bottom())
        edge = QPen(QColor(120, 130, 150), 1)
        edge.setCosmetic(True)
        painter.setPen(edge)
        painter.drawRect(self.paper)


class SheetPreview(QWidget):
    """The sides of paper one by one, with what there is to know of each."""

    pictures_wanted = Signal(list)  # pages (from 0); they come through set_picture

    def __init__(self, page_sizes: list) -> None:
        super().__init__()
        self._sizes = page_sizes
        self._sides: list[list[int | None]] = []
        self._shown = 0
        self._asked: set[int] = set()
        self._layout, self._paper, self._both = Layout(), A4, False
        self.title = QLabel()
        self.before_button, self.after_button = QToolButton(), QToolButton()
        for button, text, name, step in (
            (self.before_button, "‹", self.tr("Hoja anterior"), -1),
            (self.after_button, "›", self.tr("Hoja siguiente"), 1),
        ):
            button.setText(text)
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.clicked.connect(lambda _checked=False, by=step: self._move(by))
        titles = QHBoxLayout()
        titles.addWidget(self.title)
        titles.addStretch(1)
        titles.addWidget(self.before_button)
        titles.addWidget(self.after_button)
        self.picture = SheetPicture()
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("dialogNote")
        self.note.setMinimumHeight(self.note.fontMetrics().height() * 2 + 4)  # it does not jump
        self.note.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(titles)
        layout.addWidget(self.picture, 1)
        layout.addWidget(self.note)

    def show_sides(
        self,
        sides: list[list[int | None]],
        layout: Layout,
        paper: PrinterPaper,
        both_sides: bool,
        grey: bool,
    ) -> None:
        """What is going to be printed, as it is chosen now."""
        if sides != self._sides:
            self._shown = min(self._shown, max(0, len(sides) - 1))
        self._sides, self._layout, self._paper, self._both = sides, layout, paper, both_sides
        self.picture.grey = grey
        self._refresh()

    def set_picture(self, page: int, picture: QImage) -> None:
        kept = self.picture.pictures
        kept.pop(page, None)
        kept[page] = picture
        while len(kept) > PICTURES_KEPT:
            kept.pop(next(iter(kept)))
        self._asked.discard(page)
        self.picture.update()

    def forget_pictures(self) -> None:
        self.picture.pictures.clear()
        self._asked.clear()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        self._move(-1 if event.angleDelta().y() > 0 else 1)
        event.accept()

    def _move(self, step: int) -> None:
        self._shown = max(0, min(self._shown + step, len(self._sides) - 1))
        self._refresh()

    def _size_of(self, page: int) -> tuple[float, float]:
        return self._sizes[page].width, self._sizes[page].height

    def _sideways(self, side: list[int | None]) -> bool:
        # Each sheet goes as its page is; with several, all go as the first.
        pages = side if self._layout.per_sheet == 1 else [p for s in self._sides for p in s]
        first = next((page for page in pages if page is not None), None)
        return first is not None and self._layout.sideways(*self._size_of(first))

    def _refresh(self) -> None:
        count = len(self._sides)
        for button in (self.before_button, self.after_button):
            button.setVisible(count > 1)
        self.before_button.setEnabled(self._shown > 0)
        self.after_button.setEnabled(self._shown < count - 1)
        view = self.picture
        view.boxes = []
        self.title.clear()
        self.note.clear()
        if count and self._sizes:
            self._fill(self._sides[self._shown], count)
        view.update()

    def _fill(self, side: list[int | None], count: int) -> None:
        view, paper = self.picture, self._paper
        sideways = self._sideways(side)
        width, height = reversed(paper.full) if sideways else paper.full
        left, top = paper.corner_sideways if sideways else paper.corner
        area = paper.sideways if sideways else paper.upright
        view.paper = QRectF(0, 0, width, height)
        view.area = QRectF(left, top, *area)
        view.fold = self._layout.per_sheet == BOOKLET
        view.frame = self._layout.frame and self._layout.per_sheet not in (1, BOOKLET)
        places = self._layout.boxes(side, self._size_of, *area)
        view.boxes = [(page, QRectF(*box).translated(left, top)) for page, box in places]
        self.title.setText(self._name(count))
        missing = [page for page, _box in places if page not in view.pictures]
        wanted = [page for page in missing if page not in self._asked]
        if wanted:
            self._asked.update(missing)
            self.pictures_wanted.emit(missing)
        self._explain(places, area)

    def _name(self, count: int) -> str:
        if not self._both:
            return self.tr("Hoja {0} de {1}").format(self._shown + 1, count)
        sheet, back = divmod(self._shown, 2)
        text = self.tr("Hoja {0} de {1}, por detrás") if back else self.tr("Hoja {0} de {1}")
        return text.format(sheet + 1, (count + 1) // 2)

    def _explain(self, places: list, area: tuple[float, float]) -> None:
        if not places:
            return
        page, (_left, _top, width, height) = places[0]
        percent = round(100 * width / max(self._size_of(page)[0], 1.0))
        text = self.tr("Papel {0}. La página sale al {1} % de su tamaño.").format(
            self._paper.name, percent
        )
        cut = width > area[0] + 1 or height > area[1] + 1
        if cut:
            text += " " + self.tr("No cabe entera: se cortan los bordes.")
        self.note.setText(text)
