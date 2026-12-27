"""Drawing a shape corner by corner: a line of several stretches, a polygon or
a cloud (task V.9).

Each click puts a corner and the line follows the pointer until the next one.
A double click, a click on the last corner (or on the first one, to close it),
Intro or the right button end it; Retroceso and Deshacer take the last corner
away; Esc drops it. Dragging works too: a cloud comes out as a rectangle, as
the rest of the shapes, and the others start with that stretch.

The corners are places of the page, so the page can be scrolled and zoomed in
the middle of it to reach a far one.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QMenu

from app.core import drawing
from app.ui import theme

DOT = 7.0  # side of the little squares on the corners, in screen units
NEAR = 8.0  # how near a corner a click counts as on it, in screen units
DRAG = 4.0  # screen units the pointer travels before a click becomes a drag


class PathTool(QObject):
    """What is being drawn corner by corner on a ``PdfView``."""

    def __init__(self, view) -> None:
        super().__init__(view)
        self.view = view
        self.page = -1
        self.kind = ""
        self.points: list[tuple[float, float]] = []
        self.hover: tuple[float, float] | None = None
        self._pressed: tuple[float, float] | None = None  # where the button went down

    @property
    def active(self) -> bool:
        """Whether a shape is half drawn."""
        return bool(self.points)

    @property
    def closed(self) -> bool:
        return self.kind in drawing.CLOSED_PATHS

    def enough(self) -> bool:
        """Whether what there is can be a shape already."""
        return len(self.points) >= drawing.fewest_corners(self.kind)

    # ---- the pointer ----------------------------------------------------------

    def press(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> bool:
        """The button goes down. False if it is not on a page."""
        if not self.active:
            place = self.view._point_on_page(position)
            if place is None:
                return False
            self.page, self.kind = place[0], self.view.path_kind()
            self.view.clear_selection()
        self._pressed = self.hover = self._place(position, modifiers)
        self.view.viewport().update()
        return True

    def move(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> bool:
        if self._pressed is None and not self.active:
            if self.view.path_kind() in drawing.MEASURES:
                self._look_for_a_place(position, modifiers)
            return False
        self.hover = self._place(position, modifiers)
        self.view.viewport().update()
        return True

    def release(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        if self._pressed is None:
            return
        pressed, self._pressed = self._pressed, None
        place = self._place(position, modifiers)
        self.hover = place
        if not self.active:
            if not self._apart(pressed, place, DRAG):
                item = self.view.item_to_pick(position)
                if item is not None:  # a click on something drawn picks it
                    self._forget()
                    self.view.pick(item)
                    return
                self.points = [pressed]
            elif self.kind == drawing.CLOUD:
                self.points = list(drawing.frame_corners(pressed, place))
                self.finish()
                return
            else:
                self.points = [pressed, place]
        elif self._ends_at(place):
            if self._comes_back(place):
                self.points.append(self.points[0])
            self.finish()
            return
        elif self._apart(place, self.points[-1], NEAR / 2):
            self.points.append(place)
        if self.view.path_is_whole(self.kind, len(self.points)):
            self.finish()
            return
        self.view.history_changed.emit()  # Deshacer takes corners away now
        self.view.viewport().update()

    def _ends_at(self, place) -> bool:
        """Whether a click there ends the shape: on its last corner, or on the
        first one of one that closes."""
        if not self.enough():
            return False
        back = self.closed or self._comes_back(place)
        ends = [self.points[-1]] + ([self.points[0]] if back else [])
        return any(not self._apart(place, end, NEAR) for end in ends)

    def _comes_back(self, place) -> bool:
        """Whether a perimeter goes all the way round, to where it started."""
        if self.kind != drawing.PERIMETER or len(self.points) < 3:
            return False
        return not self._apart(place, self.points[0], NEAR)

    def _look_for_a_place(self, position: QPoint, modifiers) -> None:
        """Before the first click of a measure: show where it would start."""
        place = self.view.point_under(position)
        tool = self.view.measure_tool
        if place is None or modifiers & Qt.KeyboardModifier.ControlModifier:
            tool.aim = None
            return
        page, *point = place
        tool.aim_at(page, point, tool.snapped(page, tuple(point)))

    def _apart(self, one, other, reach: float) -> bool:
        return math.dist(one, other) * self.view.zoom_of_points() > reach

    def _place(self, position: QPoint, modifiers) -> tuple[float, float]:
        _, x, y = self.view._page_point(position, self.page)
        last = self.points[-1] if self.points else self._pressed
        if last is not None and modifiers & Qt.KeyboardModifier.ShiftModifier:
            straight = drawing.LINE if self.points or self.kind != drawing.CLOUD else drawing.BOX
            x, y = drawing.straightened(straight, last, (x, y))
            self.view.measure_tool.aim = None
        elif self.kind in drawing.MEASURES:
            # It sticks to the lines of the plan, unless Ctrl is held.
            tool = self.view.measure_tool
            free = modifiers & Qt.KeyboardModifier.ControlModifier
            stuck = tool.snapped(self.page, (x, y)) if not free else None
            tool.aim_at(self.page, (x, y), stuck)
            if stuck is not None:
                x, y = stuck[0]
        width, height = self.view._page_size(self.page)
        return (max(0.0, min(width, x)), max(0.0, min(height, y)))

    # ---- ending ----------------------------------------------------------------

    def finish(self) -> bool:
        """Put what is drawn on the page, or drop it if it is not enough."""
        page, kind, points = self.page, self.kind, self.points
        enough = self.active and self.enough()
        self.cancel()
        return enough and self.view.draw_path(kind, page, points)

    def cancel(self) -> None:
        was = self.active
        self._forget()
        if was:
            self.view.history_changed.emit()
        self.view.viewport().update()

    def _forget(self) -> None:
        self.points, self.hover, self._pressed = [], None, None
        self.page = -1

    def let_go(self) -> None:
        """The pointer was taken away: the corner it was putting is not put."""
        self._pressed = None
        if not self.active:
            self._forget()

    def drop_last(self) -> bool:
        """Take the last corner away."""
        if not self.active:
            return False
        if len(self.points) == 1:
            self.cancel()
            return True
        self.points.pop()
        self.view.history_changed.emit()
        self.view.viewport().update()
        return True

    def key(self, event) -> bool:
        """The keys while something is half drawn. False: not one of them."""
        if not self.active:
            return False
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.enough():
                self.finish()
        elif key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self.drop_last()
        elif key == Qt.Key.Key_Escape:
            self.cancel()
        else:
            return False
        return True

    def fill_menu(self, menu: QMenu) -> None:
        """What the right button offers in the middle of it."""
        measuring = self.kind in drawing.MEASURES
        end = menu.addAction(
            self.tr("Terminar la medida") if measuring else self.tr("Terminar la forma")
        )
        end.setEnabled(self.enough())
        end.triggered.connect(lambda _checked=False: self.finish())
        menu.addAction(self.tr("Quitar el último punto")).triggered.connect(
            lambda _checked=False: self.drop_last()
        )
        menu.addAction(self.tr("Dejarlo sin poner")).triggered.connect(
            lambda _checked=False: self.cancel()
        )

    # ---- on the screen -----------------------------------------------------------

    def shown_points(self) -> list[tuple[float, float]]:
        """The corners as they are seen now, the pointer being the next one."""
        if not self.active:
            if self._pressed is None or self.hover is None:
                return []
            if self.kind == drawing.CLOUD and self._apart(self._pressed, self.hover, DRAG):
                return list(drawing.frame_corners(self._pressed, self.hover))
            return [self._pressed, self.hover]
        points = list(self.points)
        if self.hover is not None and self._apart(self.hover, points[-1], 1):
            points.append(self.hover)
        return points

    def paint_corners(self, painter: QPainter, page: int, target, zoom: float) -> None:
        """A little square on each corner put; a bigger ring where a click ends it."""
        if not self.active or page != self.page:
            return
        scale = self.view._scale()
        accent = QColor(theme.colours().accent)
        ending = self.hover is not None and self._ends_at(self.hover)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(accent, max(1.0, 1.5 * scale)))
        painter.setBrush(QColor("white"))
        for point in self.points:
            centre: QPointF = self.view._on_screen(page, point, target, zoom)
            half = DOT * scale / 2
            painter.drawRect(QRectF(centre.x() - half, centre.y() - half, 2 * half, 2 * half))
            if ending and not self._apart(point, self.hover, NEAR):
                painter.save()
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(centre, 2.4 * half, 2.4 * half)
                painter.restore()
        painter.restore()
