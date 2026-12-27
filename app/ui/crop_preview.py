"""The page in «Recortar páginas», with the part that stays drawn on it.

The part is moved with the mouse: a side or a corner, the whole of it, or a new
one from any other place. ``cut`` says how much is taken off each side.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.core.crop import SMALLEST

GRIP = 9  # pixels: how near a side the mouse has to be to take it
_CURSORS = {
    frozenset("l"): Qt.CursorShape.SizeHorCursor,
    frozenset("r"): Qt.CursorShape.SizeHorCursor,
    frozenset("t"): Qt.CursorShape.SizeVerCursor,
    frozenset("b"): Qt.CursorShape.SizeVerCursor,
    frozenset("lt"): Qt.CursorShape.SizeFDiagCursor,
    frozenset("rb"): Qt.CursorShape.SizeFDiagCursor,
    frozenset("rt"): Qt.CursorShape.SizeBDiagCursor,
    frozenset("lb"): Qt.CursorShape.SizeBDiagCursor,
}
MOVE = frozenset("lrtb")


class CropPreview(QWidget):
    """``size`` and ``kept`` are in points of the page as it is seen."""

    cut = Signal(tuple)  # left, top, right, bottom: points off each side, by hand

    def __init__(self) -> None:
        super().__init__()
        self.size_points = (595.0, 842.0)
        self.kept = QRectF(0, 0, 595, 842)
        self.picture: QImage | None = None
        self.by_hand = True  # whether the mouse can change it
        self._held: frozenset | None = None
        self._from = QPointF()  # where the mouse was pressed, in points
        self._before = QRectF()
        self.setMouseTracking(True)
        self.setMinimumSize(260, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(340, 440)

    def show_page(self, size: tuple[float, float], picture: QImage | None) -> None:
        self.size_points, self.picture = size, picture
        self.update()

    def show_cut(self, left: float, top: float, right: float, bottom: float) -> None:
        width, height = self.size_points
        self.kept = QRectF(
            left, top, max(1.0, width - left - right), max(1.0, height - top - bottom)
        )
        self.update()

    # ---- points and pixels ------------------------------------------------

    def page_rect(self) -> QRectF:
        """The page, in pixels of this widget."""
        room = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        width, height = self.size_points
        scale = min(room.width() / width, room.height() / height)
        box = QRectF(0, 0, width * scale, height * scale)
        box.moveCenter(room.center())
        return box

    def _scale(self) -> float:
        return self.page_rect().width() / self.size_points[0]

    def _seen(self, box: QRectF) -> QRectF:
        page, scale = self.page_rect(), self._scale()
        return QRectF(
            page.left() + box.left() * scale,
            page.top() + box.top() * scale,
            box.width() * scale,
            box.height() * scale,
        )

    def _point(self, spot: QPointF) -> QPointF:
        """A place of the widget, in points of the page and never out of it."""
        page, scale = self.page_rect(), self._scale()
        width, height = self.size_points
        return QPointF(
            min(max(0.0, (spot.x() - page.left()) / scale), width),
            min(max(0.0, (spot.y() - page.top()) / scale), height),
        )

    def held_at(self, spot: QPointF) -> frozenset:
        """What the mouse would take there: some sides («l», «r», «t», «b»),
        all of them (the whole part moves) or none (a new one is drawn)."""
        box = self._seen(self.kept)
        if not box.adjusted(-GRIP, -GRIP, GRIP, GRIP).contains(spot):
            return frozenset()
        sides = {
            name
            for name, far in (
                ("l", abs(spot.x() - box.left())),
                ("r", abs(spot.x() - box.right())),
                ("t", abs(spot.y() - box.top())),
                ("b", abs(spot.y() - box.bottom())),
            )
            if far <= GRIP
        }
        if sides:
            return frozenset(sides)
        whole = QRectF(0, 0, *self.size_points)
        # With nothing cut yet there is nothing to move: a new part is drawn.
        same = abs(whole.width() - self.kept.width()) < 1
        same = same and abs(whole.height() - self.kept.height()) < 1
        return frozenset() if same else MOVE

    # ---- the mouse ----------------------------------------------------------

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        if event.button() != Qt.MouseButton.LeftButton or not self.by_hand:
            return
        self._held = self.held_at(event.position())
        self._from, self._before = self._point(event.position()), QRectF(self.kept)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        if self._held is None:
            held = self.held_at(event.position()) if self.by_hand else None
            if held is None:
                self.unsetCursor()
            elif held == MOVE:
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            else:
                self.setCursor(_CURSORS.get(held, Qt.CursorShape.CrossCursor))
            return
        self._drag_to(self._point(event.position()))

    def _drag_to(self, now: QPointF) -> None:
        width, height = self.size_points
        box = QRectF(self._before)
        if not self._held:
            box = QRectF(self._from, now).normalized()
        elif self._held == MOVE:
            across, down = now.x() - self._from.x(), now.y() - self._from.y()
            box.moveTo(
                min(max(0.0, box.left() + across), width - box.width()),
                min(max(0.0, box.top() + down), height - box.height()),
            )
        else:
            least = min(SMALLEST, width, height)
            if "l" in self._held:
                box.setLeft(min(now.x(), box.right() - least))
            if "r" in self._held:
                box.setRight(max(now.x(), box.left() + least))
            if "t" in self._held:
                box.setTop(min(now.y(), box.bottom() - least))
            if "b" in self._held:
                box.setBottom(max(now.y(), box.top() + least))
        if box.width() < SMALLEST or box.height() < SMALLEST:
            return  # a click, or too small to be a page
        self.kept = box
        self.update()
        self.cut.emit((box.left(), box.top(), width - box.right(), height - box.bottom()))

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802 (Qt's name)
        self._held = None

    # ---- how it is seen -------------------------------------------------------

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        page, kept = self.page_rect(), self._seen(self.kept)
        painter.fillRect(page, QColor(255, 255, 255))
        if self.picture is not None:
            painter.drawImage(page, self.picture)
        away = QPainterPath()
        away.addRect(page)
        stays = QPainterPath()
        stays.addRect(kept)
        painter.fillPath(away.subtracted(stays), QColor(60, 70, 95, 130))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(150, 160, 180), 1))
        painter.drawRect(page)
        blue = QColor(59, 76, 210)
        painter.setPen(QPen(blue, 1.6))
        painter.drawRect(kept)
        if not self.by_hand:
            return
        painter.setPen(QPen(QColor(255, 255, 255), 1))
        painter.setBrush(blue)
        middle = kept.center()
        for x in (kept.left(), middle.x(), kept.right()):
            for y in (kept.top(), middle.y(), kept.bottom()):
                if (x, y) != (middle.x(), middle.y()):
                    painter.drawEllipse(QPointF(x, y), 4.5, 4.5)
