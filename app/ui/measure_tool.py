"""«Medir» on a page: distances, perimeters and areas at the scale of the plan
(task V.5).

The corners are put by ``path_tool``, as those of any shape drawn corner by
corner. Here is the rest: the scale each page says, sticking to the lines of
the plan, how much is being measured while the pointer moves, and how a
measure looks before the engine draws it.

A page with no scale is not a problem to solve beforehand: the first thing
that is measured is kept waiting while the window asks for the scale
(``scale_wanted``), and then it is put.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QLocale, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF

from app.core import measures
from app.core.drawing import AREA, DISTANCE, MEASURES, fewest_corners, fill_tone
from app.core.measures import AddMeasure, PageScale, Scale, SetScale
from app.core.plan_lines import END, ON_LINE, PlanLines
from app.ui import theme

MEASURE_TOOL = "measure"
STICKS = 10.0  # screen units around the pointer that the lines of the plan pull from
MARK = 5.0  # half of the little sign of where it sticks, in screen units
MIN_TIMES, MAX_TIMES = 0.5, 4.0


@dataclass(frozen=True)
class Asked:
    """What waits for a scale: something measured, or only a known length."""

    page: int
    kind: str
    points: tuple[tuple[float, float], ...]
    keep: bool  # whether it is put on the page once there is a scale

    @property
    def length(self) -> float:
        """The length that can be said to know the scale (0: an area has none)."""
        return 0.0 if self.kind == AREA else measures.length_of(self.points)


class MeasureTool(QObject):
    """What measuring needs to know of a ``PdfView``."""

    scale_wanted = Signal(object)  # Asked: the window asks for the scale
    changed = Signal()  # the scales, or how it measures, are others
    told = Signal(str)  # something to say in the status bar
    title_wanted = Signal(object)  # the measure (PageDrawing) to be given a name

    def __init__(self, view) -> None:
        super().__init__(view)
        self.view = view
        self.kind = DISTANCE
        self.color = measures.MEASURE_COLOR
        self.times = 1.0  # how much bigger the numbers are than the usual
        self.snapping = True
        self.calibrating = False  # the next length is only to know the scale
        self._scales: dict[int, list[PageScale]] = {}
        self._lines: dict[int, PlanLines | None] = {}  # None: asked, still to come
        self._waiting: list[tuple] = []  # measured before knowing the scales of the page
        self.aim: tuple[int, tuple[float, float], str] | None = None  # where it sticks now

    # ---- the tool -------------------------------------------------------------

    @property
    def in_hand(self) -> bool:
        return self.view.markup_tool == MEASURE_TOOL

    @property
    def kind_now(self) -> str:
        """What the next clicks measure."""
        return DISTANCE if self.calibrating else self.kind

    @property
    def comma(self) -> bool:
        return QLocale().decimalPoint() == ","

    def choose(self, kind: str) -> None:
        """Measure distances, perimeters or areas from now on."""
        if kind in MEASURES and (kind != self.kind or self.calibrating):
            self.view.settle_path()
            self.kind, self.calibrating = kind, False
            self.changed.emit()

    def calibrate(self) -> None:
        """The next thing measured is something whose length is known."""
        self.view.path_tool.cancel()
        self.calibrating = True
        self.changed.emit()

    def stop(self) -> None:
        """The tool was put down."""
        self.calibrating, self.aim = False, None
        self.changed.emit()

    def forget(self) -> None:
        """Another document, or none."""
        self._scales.clear()
        self._lines.clear()
        self._waiting.clear()
        self.aim, self.calibrating = None, False
        self.changed.emit()

    # ---- the scale --------------------------------------------------------------

    def scales_came(self, page: int, found: object) -> None:
        scales = list(found)
        if self._scales.get(page) != scales:
            self._scales[page] = scales
            self.changed.emit()
        waiting = [one for one in self._waiting if one[1] == page]
        self._waiting = [one for one in self._waiting if one[1] != page]
        for kind, number, points in waiting:
            self.put(kind, number, points)

    def scale_at(self, page: int, point=None) -> Scale | None:
        """The scale at a place of a page (None: not known, or it has none)."""
        return measures.scale_at(self._scales.get(page, ()), point)

    def sure_of(self, page: int) -> bool:
        """Whether what the page says of its scale has been read."""
        return page in self._scales

    def set_scale(self, scale: Scale | None, pages, remeasure: bool = True) -> bool:
        pages = tuple(sorted(set(pages)))
        if not self.view.do(SetScale(pages, scale, remeasure, self.comma)):
            return False
        for page in pages:  # used at once, before the helper says it
            kept = [one for one in self._scales.get(page, ()) if not one.ours]
            if scale is not None:
                kept.append(PageScale((0.0, 0.0, 0.0, 0.0), scale, True))
            self._scales[page] = kept
        self.changed.emit()
        return True

    def answer(self, asked: Asked | None, scale: Scale, pages, remeasure: bool) -> None:
        """The scale was given: use it, and put what was waiting for it."""
        page = asked.page if asked is not None else self.view.current_page
        others = tuple(pages)
        if self.scale_at(page) != scale or len(others) > 1:
            self.set_scale(scale, others, remeasure)
        if asked is not None and asked.keep:
            self._put(asked.kind, asked.page, asked.points, scale)

    # ---- measuring ---------------------------------------------------------------

    def order(self, kind: str, page: int, points, scale: Scale) -> AddMeasure | None:
        size = self.view.page_size_of(page)
        letters = measures.text_size_for(size) * self.times
        return measures.new_measure(
            kind, page, points, scale, self.color, max(1.0, letters / 11), letters, self.comma
        )

    def put(self, kind: str, page: int, points) -> bool:
        """Something was measured on a page."""
        points = tuple(points)
        if self.calibrating:
            self.calibrating = False
            if measures.length_of(points) < 1:
                self.changed.emit()
                return False
            self.changed.emit()
            self._ask(Asked(page, DISTANCE, points, False))
            return True
        if not self.sure_of(page):
            self._waiting.append((kind, page, points))
            self.view.read_page_again(page)
            return True
        scale = self.scale_at(page, points[0])
        if scale is not None:
            return self._put(kind, page, points, scale)
        if self.order(kind, page, points, measures.PAPER) is None:
            return False  # a slip of the hand
        self._ask(Asked(page, kind, points, True))
        return True

    def _put(self, kind: str, page: int, points, scale: Scale) -> bool:
        order = self.order(kind, page, points, scale)
        if order is None or not self.view.do(order):
            return False
        if kind == AREA and measures.crossed(order.points):
            self.told.emit(
                self.tr("Los lados se cruzan: así la superficie no es fiable. Mueve sus esquinas.")
            )
        else:
            self.told.emit(self.tr("Medida: {0}").format(order.text))
        return True

    def resize(self, change, times: float) -> None:
        """Make a number bigger or smaller; the next ones are written like it."""
        if self.view.do(change):
            self.times = max(MIN_TIMES, min(MAX_TIMES, self.times * times))
            self.changed.emit()

    def _ask(self, asked: Asked) -> None:
        # Once the mouse is done with: the window opens a question.
        QTimer.singleShot(0, lambda: self.scale_wanted.emit(asked))

    def can_finish(self) -> bool:
        """Whether what is half drawn can be put without asking anything."""
        path = self.view.path_tool
        return (
            not self.calibrating
            and path.active
            and self.scale_at(path.page, path.points[0]) is not None
        )

    # ---- sticking to the plan ----------------------------------------------------------

    def set_snapping(self, on: bool) -> None:
        if on != self.snapping:
            self.snapping, self.aim = on, None
            self.view.viewport().update()
            self.changed.emit()

    def want_lines(self, page: int) -> None:
        if self.snapping and page not in self._lines:
            self._lines[page] = None
            self.view.service.ask_plan_lines(page)

    def lines_came(self, page: int, found: object) -> None:
        if page in self._lines:
            self._lines[page] = found

    def content_changed(self) -> None:
        """What the pages draw may be another thing: read again when needed."""
        self._lines.clear()

    def snapped(self, page: int, point, but: str = "") -> tuple[tuple[float, float], str] | None:
        """Where a point goes by itself: a corner of another measure, or the
        end of a line of the plan, a crossing or the line itself. ``but``: the
        name of the measure that is being changed, which does not count."""
        if not self.snapping:
            return None
        self.want_lines(page)
        reach = STICKS / self.view.zoom_of_points()
        near = [
            (math.dist(point, corner), corner)
            for drawn in self.view.drawn_on(page)
            if drawn.measure is not None and drawn.strokes and drawn.name != but
            for corner in drawn.strokes[0]
        ]
        found = self._lines.get(page)
        stuck = found.snap(point, reach) if found else None
        if near and min(near)[0] <= reach:
            away, corner = min(near)
            if stuck is None or stuck[1] == ON_LINE or away <= math.dist(point, stuck[0]):
                return corner, END
        return stuck

    def aim_at(self, page: int, point, stuck) -> None:
        """Keep where the pointer sticks, to show it."""
        aim = (page, stuck[0], stuck[1]) if stuck is not None else None
        if aim != self.aim:
            self.aim = aim
            self.view.viewport().update()

    # ---- what is under the pointer --------------------------------------------------------

    def number_under(self, position):
        """The measure whose number is under a place of the window: with the
        tool in hand, a click there picks it, and not the start of another."""
        point = self.view.point_under(position)
        if point is None:
            return None
        page, x, y = point
        for drawn in reversed(self.view.drawn_on(page)):
            if drawn.measure is not None and drawn.removable and drawn.on_label(x, y):
                return drawn
        return None

    # ---- on the screen ---------------------------------------------------------------------

    def being_drawn(self) -> AddMeasure | None:
        """What is being measured now, with what it measures so far."""
        path = self.view.path_tool
        points = path.shown_points()
        if path.kind not in MEASURES or len(points) < 2:
            return None
        kind = path.kind
        if len(points) < fewest_corners(kind):
            kind = DISTANCE
        scale = None if self.calibrating else self.scale_at(path.page, points[0])
        order = self.order(kind, path.page, points, scale or measures.PAPER)
        return order

    def paint_half_drawn(self, painter: QPainter, page: int, target, zoom: float) -> None:
        order = self.being_drawn()
        if order is None or order.page != page:
            return
        known = not self.calibrating and self.scale_at(page, order.points[0]) is not None
        self.paint(painter, order, target, zoom, number=known)

    def paint(self, painter: QPainter, order: AddMeasure, target, zoom: float, number=True):
        """A measure, as the PDF will have it."""
        page = order.page
        view = self.view

        def shown(points) -> QPolygonF:
            return QPolygonF([view._on_screen(page, point, target, zoom) for point in points])

        tone = QColor.fromRgbF(*order.color)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        outline = shown(order.points)
        if order.kind == AREA:
            painter.save()
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor.fromRgbF(*fill_tone(order.color)))
            painter.drawPolygon(outline, Qt.FillRule.WindingFill)
            painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(tone, max(1.0, order.width * zoom))
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        if order.kind == AREA:
            painter.drawPolygon(outline)
        else:
            painter.drawPolyline(outline)
        for mark in measures.end_marks(order.kind, order.points, order.size):
            painter.drawPolyline(shown(mark))
        label = order.label(view.page_size_of(page)) if number else None
        if label is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 204))
            painter.drawPolygon(shown(label.corners()))
            font = QFont("Helvetica")
            font.setStyleHint(QFont.StyleHint.SansSerif)
            font.setPixelSize(max(1, round(label.size * zoom)))
            painter.setFont(font)
            painter.setPen(tone)
            origin, along = shown([(0.0, 0.0), label.along])
            angle = math.degrees(math.atan2(along.y() - origin.y(), along.x() - origin.x()))
            widths = dict(label.lines)
            for text, start in label.baselines():
                painter.save()
                painter.translate(shown([start])[0])
                painter.rotate(angle)
                wide = painter.fontMetrics().horizontalAdvance(text)
                if wide:  # the letters of this computer, as wide as those of the PDF
                    painter.scale(widths[text] * zoom / wide, 1.0)
                painter.drawText(QPointF(0, 0), text)
                painter.restore()
        painter.restore()

    def paint_aim(self, painter: QPainter, page: int, target, zoom: float) -> None:
        """A little sign where the pointer sticks: a square on the end of a
        line, a cross where two cross, a circle along one."""
        if self.aim is None or self.aim[0] != page or not self.in_hand:
            return
        _page, point, how = self.aim
        centre = self.view._on_screen(page, point, target, zoom)
        scale = self.view._scale()
        half = MARK * scale
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for color, width in ((QColor("white"), 4.0), (QColor(theme.colours().accent), 2.0)):
            painter.setPen(QPen(color, width * scale))
            box = QRectF(centre.x() - half, centre.y() - half, 2 * half, 2 * half)
            if how == END:
                painter.drawRect(box)
            elif how == ON_LINE:
                painter.drawEllipse(box)
            else:
                painter.drawLine(box.topLeft(), box.bottomRight())
                painter.drawLine(box.topRight(), box.bottomLeft())
        painter.restore()
