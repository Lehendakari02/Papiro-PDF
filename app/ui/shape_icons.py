"""Small pictures of the shapes, drawn the way the page will have them."""

from functools import cache

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPainterPath, QPen, QPolygonF

from app.core import drawing
from app.ui import icons

SIZE = 24


def _head(start: QPointF, end: QPointF) -> QPolygonF:
    dx, dy = end.x() - start.x(), end.y() - start.y()
    length = max((dx * dx + dy * dy) ** 0.5, 0.01)
    ux, uy = dx / length, dy / length
    back = QPointF(end.x() - ux * 5, end.y() - uy * 5)
    return QPolygonF(
        [
            QPointF(back.x() - uy * 3, back.y() + ux * 3),
            end,
            QPointF(back.x() + uy * 3, back.y() - ux * 3),
        ]
    )


# The corners of the shapes that are drawn one by one.
PATHS = {
    drawing.POLYLINE: ((3, 17), (8, 7), (14, 16), (21, 6)),
    drawing.POLYGON: ((4, 9), (12, 4), (20.5, 10), (17, 20), (6.5, 19)),
    # What is measured on a plan: a line with its ends, the walls, the floor.
    drawing.DISTANCE: ((3, 12), (21, 12)),
    drawing.PERIMETER: ((4, 18), (4, 5), (20, 5), (20, 18), (12, 18)),
    drawing.AREA: ((4, 5), (20, 5), (20, 19), (11, 19), (11, 12), (4, 12)),
}


def _cloud(painter: QPainter) -> None:
    """Seven puffs round, bigger than the ones of the page: it is very small."""
    path = QPainterPath(QPointF(6.5, 18))
    for control, end in (
        ((1.5, 17), (3.5, 12.5)),
        ((2, 7.5), (7.5, 7.5)),
        ((9.5, 2.5), (14.5, 5.5)),
        ((20, 5), (19.5, 10)),
        ((23.5, 13.5), (19, 17)),
        ((16.5, 21.5), (12.5, 18.5)),
        ((9, 21), (6.5, 18)),
    ):
        path.quadTo(QPointF(*control), QPointF(*end))
    painter.drawPath(path)


def _draw(painter: QPainter, kind: str, colour: QColor) -> None:
    pen = QPen(colour, 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if kind == drawing.CLOUD:
        return _cloud(painter)
    if kind in PATHS:
        shown = QPolygonF([QPointF(x, y) for x, y in PATHS[kind]])
        draw = painter.drawPolygon if kind in drawing.CLOSED_PATHS else painter.drawPolyline
        if kind == drawing.AREA:
            tint = QColor(colour)
            tint.setAlpha(60)
            painter.setBrush(tint)
        elif kind == drawing.DISTANCE:
            for x in (3, 21):
                painter.drawLine(QPointF(x, 7), QPointF(x, 17))
        draw(shown)
    if kind in (*drawing.PATH_SHAPES, *drawing.MEASURES):
        return None
    if kind in drawing.FRAMED_SHAPES:
        start, end = (4.0, 5.0), (20.0, 19.0)
        if kind == drawing.BRACE:
            start, end = (8.0, 3.0), (15.0, 21.0)
    elif kind == drawing.ELBOW:
        start, end = (3.0, 6.0), (18.0, 20.0)
    else:
        start, end = (3.0, 19.0), (21.0, 5.0)
    points = [QPointF(x, y) for x, y in drawing.shape_points(kind, start, end)]
    if kind == drawing.BOX:
        painter.drawRect(QRectF(points[0], points[2]))
    elif kind == drawing.OVAL:
        painter.drawEllipse(QRectF(points[0], points[2]))
    elif kind in (drawing.TRIANGLE, drawing.RHOMBUS):
        painter.drawPolygon(QPolygonF(points))
    else:
        painter.drawPolyline(QPolygonF(points))
    if kind in (drawing.ARROW, drawing.DOUBLE_ARROW, drawing.ELBOW):
        painter.drawPolyline(_head(points[-2], points[-1]))
    if kind == drawing.DOUBLE_ARROW:
        painter.drawPolyline(_head(points[1], points[0]))
    return None


class _ShapeIconEngine(icons.LineIconEngine):
    """Painted with the colours in use at that moment, like the other icons:
    a picture made once stayed dark when the program turned dark."""

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        side = min(rect.width(), rect.height())
        painter.translate(
            rect.x() + (rect.width() - side) / 2, rect.y() + (rect.height() - side) / 2
        )
        painter.scale(side / SIZE, side / SIZE)
        _draw(painter, self.name, QColor(self._colour(mode, state)))
        painter.restore()

    def clone(self) -> QIconEngine:
        return _ShapeIconEngine(self.name, self.role, self.chosen)


@cache
def shape_icon(kind: str) -> QIcon:
    """The shape, in the colour of the text of the program."""
    return QIcon(_ShapeIconEngine(kind, icons.TEXT, "accent"))
