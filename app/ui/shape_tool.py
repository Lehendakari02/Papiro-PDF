"""«Editar líneas y recuadros» on the page: the rules, boxes and drawings of
the document itself are picked with a click and moved, stretched, recoloured
or taken away.

The view (``PdfView``) hands the mouse, the keys and the painting of its pages
to this piece while the tool is in hand. A click picks a whole line, also if
the document has it in bits; another click on it picks only that bit; a
double click picks everything it touches (a whole table), and dragging from
an empty place, what is inside. What is done is an order of
``app.core.page_shapes``, and what was picked stays picked.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QToolButton,
    QWidget,
)

from app.core import page_shapes
from app.core.page_images import moved_box
from app.core.page_shapes import LINE, NONE, PageShape
from app.ui import theme

DRAG_START = 4.0  # screen units the pointer travels before a click is a drag
REACH = 5.0  # screen units around a line that still count as on it
HANDLE = 4.0  # half the side of a handle, in screen units
HANDLE_REACH = 8.0
NUDGE, BIG_NUDGE = 1.0, 10.0
SMALLEST = 1.0  # points: nothing is made shorter than this
WIDTHS = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0)
ROOM = 3.0  # screen units between what is picked and its frame
EMPTY, MANY = "empty", "many"  # why nothing can be picked on a page
# Which sides each handle moves: left/right (-1, 0, 1) and up/down.
CORNERS = ((-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0))


def _chip(color, size: int = 16) -> QIcon:
    """A little square of a colour; crossed out when there is none."""
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(theme.colours().border), 1))
    box = QRectF(1.5, 1.5, size - 3, size - 3)
    painter.setBrush(QColor.fromRgbF(*color) if color else Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(box, 3, 3)
    if not color:
        painter.setPen(QPen(QColor(theme.colours().text), 1.4))
        painter.drawLine(box.bottomLeft() + QPointF(2, -2), box.topRight() + QPointF(-2, 2))
    painter.end()
    return QIcon(pixmap)


class ShapeBar(QFrame):
    """What can be done with the lines and boxes picked."""

    line_chosen = Signal(object)  # a colour, or NONE
    fill_chosen = Signal(object)
    width_chosen = Signal(float)
    all_wanted = Signal()
    remove_wanted = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("textEditorBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # For the tests: what «Más colores…» answers, without the dialog.
        self.ask_color = self._ask_with_dialog
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(4)
        self.line_button = self._color_button(
            self.tr("Línea"), self.tr("Color de la línea"), self.tr("Sin línea"), self.line_chosen
        )
        self.width_box = QComboBox()
        self.width_box.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.width_box.setToolTip(self.tr("Grosor de la línea"))
        self.width_box.setAccessibleName(self.tr("Grosor de la línea"))
        for width in WIDTHS:
            self.width_box.addItem(self._said(width), width)
        self.width_box.activated.connect(
            lambda index: self.width_chosen.emit(float(self.width_box.itemData(index)))
        )
        self.fill_button = self._color_button(
            self.tr("Dentro"), self.tr("Color de dentro"), self.tr("Sin color"), self.fill_chosen
        )
        self.all_button = QPushButton(self.tr("Todo lo unido"))
        self.all_button.setToolTip(
            self.tr("Elegir también lo que toca, como una tabla entera (doble clic)")
        )
        self.all_button.clicked.connect(self.all_wanted)
        self.remove_button = QPushButton(self.tr("Borrar"))
        self.remove_button.setToolTip(self.tr("Quitarlo de la página (Supr)"))
        self.remove_button.clicked.connect(self.remove_wanted)
        for button in (self.line_button, self.fill_button, self.all_button, self.remove_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for widget in (
            self.line_button,
            self.width_box,
            self.fill_button,
            self.all_button,
            self.remove_button,
        ):
            row.addWidget(widget)
        self.hide()

    def _said(self, width: float) -> str:
        return self.tr("{0} pt").format(self.locale().toString(width, "g", 3))

    def _color_button(self, text: str, tip: str, without: str, chosen) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setIconSize(QSize(16, 16))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        for name, color in self._colors():
            menu.addAction(_chip(color), name).triggered.connect(
                lambda _checked=False, c=color: chosen.emit(c)
            )
        menu.addSeparator()
        menu.addAction(_chip(None), without).triggered.connect(
            lambda _checked=False: chosen.emit(NONE)
        )
        menu.addAction(self.tr("Más colores…")).triggered.connect(
            lambda _checked=False: self._other(button, chosen)
        )
        button.setMenu(menu)
        return button

    def _colors(self):
        return (
            (self.tr("Negro"), (0.0, 0.0, 0.0)),
            (self.tr("Gris oscuro"), (0.35, 0.35, 0.35)),
            (self.tr("Gris claro"), (0.85, 0.85, 0.85)),
            (self.tr("Blanco"), (1.0, 1.0, 1.0)),
            (self.tr("Rojo"), (0.8, 0.1, 0.1)),
            (self.tr("Naranja"), (0.95, 0.55, 0.1)),
            (self.tr("Amarillo"), (1.0, 0.92, 0.4)),
            (self.tr("Verde"), (0.13, 0.55, 0.25)),
            (self.tr("Azul"), (0.1, 0.35, 0.8)),
            (self.tr("Morado"), (0.45, 0.2, 0.6)),
        )

    def _other(self, button: QToolButton, chosen) -> None:
        color = self.ask_color(button.property("color") or (0.0, 0.0, 0.0))
        if color is not None:
            chosen.emit(color)

    def _ask_with_dialog(self, current):
        picked = QColorDialog.getColor(
            QColor.fromRgbF(*current), self.window(), self.tr("Elegir un color")
        )
        if not picked.isValid():
            return None
        return (picked.redF(), picked.greenF(), picked.blueF())

    def show_for(self, shapes: list[PageShape], more: bool) -> None:
        """Get ready for what is picked. ``more``: it touches something else."""
        lines = {shape.color for shape in shapes if shape.stroked or shape.rule}
        self._show_color(self.line_button, lines)
        inside = [shape for shape in shapes if shape.kind != LINE]
        self.fill_button.setVisible(bool(inside))
        self._show_color(self.fill_button, {shape.fill for shape in inside if shape.filled})
        widths = {round(shape.width, 2) for shape in shapes if shape.stroked or shape.rule}
        self.width_box.setVisible(bool(widths))
        while self.width_box.count() > len(WIDTHS):
            self.width_box.removeItem(self.width_box.count() - 1)
        if len(widths) == 1:
            width = widths.pop()
            at = self.width_box.findData(width)
            if at < 0:
                self.width_box.addItem(self._said(width), width)
                at = self.width_box.count() - 1
            self.width_box.setCurrentIndex(at)
        else:
            self.width_box.setCurrentIndex(-1)
        self.all_button.setVisible(more)
        self.adjustSize()

    @staticmethod
    def _show_color(button: QToolButton, colors: set) -> None:
        color = next(iter(colors)) if len(colors) == 1 else None
        button.setIcon(_chip(color))
        button.setProperty("color", color)


class ShapeTool(QObject):
    """The state of «Editar líneas y recuadros» for one view."""

    nothing_here = Signal(str)  # why nothing can be picked on that page
    picked_changed = Signal()

    def __init__(self, view) -> None:
        super().__init__(view)
        self.view = view
        self.on = False
        self._known: dict[int, list[PageShape] | None] = {}
        self._asked: set[int] = set()
        self._picked: tuple[int, tuple[int, ...]] | None = None  # (page, indexes)
        self._again: tuple[int, list] | None = None  # the boxes to pick once it is changed
        self._over: tuple[int, tuple[int, ...]] | None = None
        self._grab: dict | None = None
        self.bar = ShapeBar(view.viewport())
        self.bar.line_chosen.connect(lambda color: self.paint_picked(line=color))
        self.bar.fill_chosen.connect(lambda color: self.paint_picked(fill=color))
        self.bar.width_chosen.connect(lambda width: self.paint_picked(width=width))
        self.bar.all_wanted.connect(self.pick_joined)
        self.bar.remove_wanted.connect(self.remove_picked)

    # ---- in hand, or not ---------------------------------------------------------------

    def start(self) -> None:
        self.on = True
        self.view.viewport().update()

    def stop(self) -> None:
        self.on = False
        self._grab = self._over = self._again = None
        self.pick(None)
        self.view.viewport().update()

    def close(self) -> None:
        self._known.clear()
        self._asked.clear()
        self._grab = self._over = self._again = None
        self.pick(None)

    def changed(self) -> None:
        """The pages are different: they are read again when needed."""
        self._known.clear()
        self._asked.clear()
        self._over = None
        self._picked = None
        self.place_bar()

    # ---- what the pages draw ------------------------------------------------------------

    def of(self, page: int) -> list[PageShape] | None:
        """What a page draws, if it is known (None: asked)."""
        if page in self._known:
            return self._known[page] or []
        if page not in self._asked:
            self._asked.add(page)
            self.view.service.ask_page_shapes(page)
        return None

    def came(self, _ask_id: int, found: object) -> None:
        if not isinstance(found, tuple) or not self.view.page_count:
            return
        page, shapes = found
        if page not in self._asked:
            return  # asked before a change: it is asked again
        self._asked.discard(page)
        self._known[page] = shapes
        if self._again is not None and self._again[0] == page and not self.view._changing:
            _page, boxes = self._again
            self._again = None
            self._pick_boxes(page, boxes)
        self.view.viewport().update()

    def _pick_boxes(self, page: int, boxes) -> None:
        """Pick again what was changed: what is now in those places."""
        found = []
        left = list(self._known.get(page) or ())
        for box in boxes:
            near = min(
                left,
                key=lambda one: max(abs(a - b) for a, b in zip(one.box, box, strict=True)),
                default=None,
            )
            if near is not None and all(
                abs(a - b) < 1.0 for a, b in zip(near.box, box, strict=True)
            ):
                left.remove(near)
                found.append(near)
        self.pick((page, found) if found else None)

    # ---- picking ------------------------------------------------------------------------

    def picked(self) -> tuple[int, list[PageShape]] | None:
        if self._picked is None:
            return None
        page, indexes = self._picked
        chosen = [one for one in self._known.get(page) or () if one.index in indexes]
        return (page, chosen) if chosen else None

    def pick(self, found: tuple[int, list[PageShape]] | None) -> None:
        chosen = None
        if found is not None and found[1]:
            chosen = (found[0], tuple(sorted(one.index for one in found[1])))
        if chosen != self._picked:
            self._picked = chosen
            self.picked_changed.emit()
            self.view.viewport().update()
        self.place_bar()

    def pick_joined(self) -> None:
        """Also everything that touches what is picked."""
        found = self.picked()
        if found is None:
            return
        page, chosen = found
        every = self.of(page) or []
        whole: dict[int, PageShape] = {}
        for one in chosen:
            if one.index not in whole:
                whole |= {other.index: other for other in page_shapes.all_joined(every, one)}
        self.pick((page, list(whole.values())))

    def _touches_more(self, page: int, chosen: list[PageShape]) -> bool:
        every = self._known.get(page) or []
        if len(every) > 1500:
            return False
        picked = {one.index for one in chosen}
        return any(
            other.index not in picked
            for one in chosen[:1]
            for other in page_shapes.all_joined(every, one)
        )

    def _under(self, position: QPoint) -> tuple[int, list[PageShape]] | None:
        """What a click there would pick."""
        point = self.view._point_on_page(position)
        if point is None:
            return None
        page, x, y = point
        every = self.of(page)
        found = page_shapes.shapes_at(every, x, y, REACH / self.view._zoom)
        if not found:
            return None
        return page, page_shapes.whole_line(every, found[0])

    # ---- the mouse ----------------------------------------------------------------------

    def _sides(self, chosen: list[PageShape]) -> tuple:
        """The handles of what is picked: a line has one in each end."""
        if all(one.level for one in chosen) and self._flat(chosen, 1):
            return ((-1, 0), (1, 0))
        if all(one.kind == LINE and one.upright for one in chosen) and self._flat(chosen, 0):
            return ((0, -1), (0, 1))
        return CORNERS

    @staticmethod
    def _flat(chosen, side: int) -> bool:
        box = page_shapes.around(chosen)
        return box[side + 2] - box[side] <= page_shapes.RULE

    @staticmethod
    def _handle_at(box, sides) -> tuple[float, float]:
        x0, y0, x1, y1 = box
        across, down = sides
        return (
            x0 if across < 0 else x1 if across > 0 else (x0 + x1) / 2,
            y0 if down < 0 else y1 if down > 0 else (y0 + y1) / 2,
        )

    def _handle_under(self, position: QPoint):
        found = self.picked()
        if found is None:
            return None
        page, chosen = found
        _, x, y = self.view._page_point(position, page)
        reach = HANDLE_REACH / self.view._zoom
        box = page_shapes.around(chosen)
        for sides in self._sides(chosen):
            hx, hy = self._handle_at(box, sides)
            if abs(x - hx) <= reach and abs(y - hy) <= reach:
                return sides
        return None

    def press(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        view = self.view
        view.clear_selection()
        view.setFocus()
        adding = bool(
            modifiers & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier)
        )
        sides = None if adding else self._handle_under(position)
        now = self.picked()
        point = view._page_point(position)
        if point is None:
            return
        page, x, y = point
        under = self._under(position)
        single = None
        if sides is not None:
            page, chosen = now
        elif under is None:
            if view._point_on_page(position) is None:
                self.pick(None)
                return
            if self.of(page) is not None and not self._known.get(page):
                self.nothing_here.emit(MANY if self._known.get(page, []) is None else EMPTY)
                return
            if not adding:
                self.pick(None)
            self._grab = {"page": page, "from": (x, y), "to": (x, y), "area": True, "moved": False}
            self._grab["kept"] = now[1] if adding and now is not None and now[0] == page else []
            return
        elif adding:
            page, chosen = under
            kept = now[1] if now is not None and now[0] == page else []
            both = {one.index for one in kept} & {one.index for one in chosen}
            if len(both) == len(chosen):  # it was picked: let go
                self.pick((page, [one for one in kept if one.index not in both]))
                return
            more = [one for one in chosen if one.index not in both]
            self.pick((page, [*kept, *more]))
            return
        else:
            page, chosen = under
            mine = {one.index for one in chosen}
            if now is not None and now[0] == page and mine <= {one.index for one in now[1]}:
                # Already picked: it is dragged with the rest; a click alone picks less.
                first = page_shapes.shapes_at(self.of(page), x, y, REACH / view._zoom)[0]
                single = chosen if len(chosen) < len(now[1]) else [first]
                chosen = now[1]
            else:
                self.pick(under)
        page, x, y = view._page_point(position, page)
        self._grab = {
            "page": page,
            "from": (x, y),
            "area": False,
            "sides": sides,
            "box": page_shapes.around(chosen),
            "old": page_shapes.around(chosen),
            "single": single,
            "moved": False,
        }

    def double_click(self, position: QPoint) -> None:
        self._grab = None
        if self._under(position) is not None:
            if self.picked() is None:
                self.pick(self._under(position))
            self.pick_joined()

    def move(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> bool:
        """The pointer goes over the page. True if something is being dragged."""
        grab = self._grab
        view = self.view
        if grab is None:
            under = self._under(position)
            over = (under[0], tuple(one.index for one in under[1])) if under else None
            if over != self._over:
                self._over = over
                view.viewport().update()
            return False
        page = grab["page"]
        _, x, y = view._page_point(position, page)
        dx, dy = x - grab["from"][0], y - grab["from"][1]
        if not grab["moved"] and math.hypot(dx, dy) * view._zoom < DRAG_START:
            return True
        grab["moved"] = True
        straight = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if grab["area"]:
            grab["to"] = (x, y)
        elif grab["sides"] is None:
            if straight:  # with Mayús, only along or only down
                dx, dy = (dx, 0.0) if abs(dx) >= abs(dy) else (0.0, dy)
            grab["box"] = moved_box(grab["old"], dx, dy, view._page_size(page))
        else:
            grab["box"] = self._stretched(grab["old"], grab["sides"], x, y, page, straight)
        self.place_bar()
        view.viewport().update()
        return True

    def _stretched(self, old, sides, x: float, y: float, page: int, keep: bool):
        x0, y0, x1, y1 = old
        wide, tall = self.view._page_size(page)
        x, y = min(max(x, 0.0), wide), min(max(y, 0.0), tall)
        across, down = sides
        if keep and across and down and x1 - x0 > 0.1 and y1 - y0 > 0.1:  # not deformed
            times = max(
                (x1 - x if across < 0 else x - x0) / (x1 - x0),
                (y1 - y if down < 0 else y - y0) / (y1 - y0),
                0.02,
            )
            x = x1 - (x1 - x0) * times if across < 0 else x0 + (x1 - x0) * times
            y = y1 - (y1 - y0) * times if down < 0 else y0 + (y1 - y0) * times
        if across < 0:
            x0 = min(x, x1 - SMALLEST)
        elif across > 0:
            x1 = max(x, x0 + SMALLEST)
        if down < 0:
            y0 = min(y, y1 - SMALLEST)
        elif down > 0:
            y1 = max(y, y0 + SMALLEST)
        return (x0, y0, x1, y1)

    def release(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        if self._grab is None:
            return
        self.move(position, modifiers)
        grab, self._grab = self._grab, None
        page = grab["page"]
        if grab["area"]:
            if grab["moved"]:
                (ax, ay), (bx, by) = grab["from"], grab["to"]
                area = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
                inside = page_shapes.shapes_within(self.of(page), area)
                kept = {one.index: one for one in (*grab["kept"], *inside)}
                self.pick((page, list(kept.values())))
        elif grab["moved"]:
            self.put_picked(grab["box"])
        elif grab["single"] is not None:
            self.pick((page, grab["single"]))
        self.place_bar()
        self.view.viewport().update()

    def cancel_drag(self) -> None:
        if self._grab is not None:
            self._grab = None
            self.place_bar()
            self.view.viewport().update()

    def cursor(self, position: QPoint):
        sides = self._grab["sides"] if self._grab and not self._grab["area"] else None
        sides = sides or (self._handle_under(position) if self._grab is None else None)
        if sides is not None:
            across, down = sides
            if self.view._rotation in (90, 270):
                across, down = down, across
                if across and down:
                    down = -down
            if not down:
                return Qt.CursorShape.SizeHorCursor
            if not across:
                return Qt.CursorShape.SizeVerCursor
            return (
                Qt.CursorShape.SizeFDiagCursor if across == down else Qt.CursorShape.SizeBDiagCursor
            )
        if self._grab is not None and self._grab["area"]:
            return Qt.CursorShape.CrossCursor
        on_one = self._grab is not None or self._under(position) is not None
        return Qt.CursorShape.SizeAllCursor if on_one else Qt.CursorShape.ArrowCursor

    # ---- the keys -----------------------------------------------------------------------

    def key(self, event) -> bool:
        key = event.key()
        if key == Qt.Key.Key_Escape and (self._grab is not None or self._picked is not None):
            self._grab = None
            self.pick(None)
            return True
        if self.picked() is None:
            return False
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_picked()
            return True
        step = BIG_NUDGE if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else NUDGE
        seen = {
            Qt.Key.Key_Left: (-step, 0.0),
            Qt.Key.Key_Right: (step, 0.0),
            Qt.Key.Key_Up: (0.0, -step),
            Qt.Key.Key_Down: (0.0, step),
        }
        if key not in seen:
            return False
        turn = {0: lambda x, y: (x, y), 90: lambda x, y: (y, -x)}
        turn |= {180: lambda x, y: (-x, -y), 270: lambda x, y: (-y, x)}
        dx, dy = turn[self.view._rotation](*seen[key])
        page, chosen = self.picked()
        box = page_shapes.around(chosen)
        self.put_picked(moved_box(box, dx, dy, self.view._page_size(page)))
        return True

    # ---- the changes --------------------------------------------------------------------

    def _do(self, order, boxes) -> bool:
        if order is None or self.view._changing:
            return False
        page = order.page
        if not self.view._do(order):
            return False
        self._again = (page, boxes) if boxes else None
        return True

    def put_picked(self, box) -> bool:
        """Take what is picked to that place and size."""
        found = self.picked()
        if found is None:
            return False
        page, chosen = found
        old = page_shapes.around(chosen)
        change = page_shapes._stretch(old, box)

        def there(one) -> tuple:
            x0, y0, x1, y1 = one.box
            sx, _b, _c, sy, e, f = page_shapes._as_thick(one, change) if one.rule else change
            return (x0 * sx + e, y0 * sy + f, x1 * sx + e, y1 * sy + f)

        return self._do(page_shapes.place_shapes(page, chosen, box), [there(one) for one in chosen])

    def paint_picked(self, line=None, fill=None, width=None) -> bool:
        """Another colour or thickness for what is picked."""
        found = self.picked()
        if found is None:
            return False
        page, chosen = found
        if line == NONE and all(one.kind == LINE for one in chosen):
            return self.remove_picked()  # a line without line is nothing
        order = page_shapes.paint_shapes(page, chosen, line, fill, width)
        return self._do(order, [one.box for one in chosen])

    def remove_picked(self) -> bool:
        found = self.picked()
        if found is None:
            return False
        done = self._do(page_shapes.remove_shapes(*found), [])
        if done:
            self.pick(None)
        return done

    def fill_menu(self, menu, where: QPoint) -> bool:
        """What the right button offers on a line or a box."""
        under = self._under(where)
        if under is None:
            return False
        now = self.picked()
        mine = {one.index for one in under[1]}
        if now is None or now[0] != under[0] or not mine <= {one.index for one in now[1]}:
            self.pick(under)
        for button in (self.bar.line_button, self.bar.fill_button):
            if not button.isHidden():
                part = menu.addMenu(button.toolTip())
                part.addActions(button.menu().actions())
        if not self.bar.all_button.isHidden():
            menu.addAction(self.tr("Elegir todo lo unido")).triggered.connect(
                lambda _checked=False: self.pick_joined()
            )
        menu.addAction(self.tr("Quitar de la página")).triggered.connect(
            lambda _checked=False: self.remove_picked()
        )
        menu.addSeparator()
        return True

    # ---- on the screen ------------------------------------------------------------------

    def place_bar(self) -> None:
        """The bar just over what is picked (under it, when there is no room)."""
        view, bar = self.view, self.bar
        found = self.picked()
        dragging = self._grab is not None and self._grab["moved"]
        if not self.on or found is None or dragging or not view.page_count:
            bar.hide()
            return
        page, chosen = found
        bar.show_for(chosen, self._touches_more(page, chosen))
        zoom = view._render_zoom()
        x0, y0, x1, y1 = view._shown_rect(page, page_shapes.around(chosen))
        left = view._to_units(view._page_left(page) + x0 * zoom)
        top = view._to_units(view._tops[page] - view._scroll_y() + y0 * zoom)
        bottom = view._to_units(view._tops[page] - view._scroll_y() + y1 * zoom)
        gap = 12
        room = view.viewport()
        if bottom < 0 or top > room.height():
            bar.hide()  # what is picked is out of sight
            return
        y = top - bar.height() - gap
        if y < 4:
            y = bottom + gap
        if y > room.height() - bar.height() - 4:
            y = 4  # it fills the window: over it
        bar.move(max(4, min(left, room.width() - bar.width() - 4)), y)
        bar.show()
        bar.raise_()

    def paint(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        view = self.view
        every = self.of(page)
        if not every:
            return
        scale = view._scale()
        accent = QColor(theme.colours().accent)

        def frame(box, room: float = 0.0) -> QRectF:
            x0, y0, x1, y1 = box
            seen = QRectF(
                view._on_screen(page, (x0, y0), target, zoom),
                view._on_screen(page, (x1, y1), target, zoom),
            ).normalized()
            room *= scale
            return seen.adjusted(-room, -room, room, room)

        soft = QColor(accent)
        soft.setAlpha(60)
        painter.save()
        painter.setClipRect(target)
        by_index = {one.index: one for one in every}
        if self._over is not None and self._over[0] == page and self._grab is None:
            painter.setPen(QPen(accent, max(1.0, scale)))
            painter.setBrush(soft)
            for index in self._over[1]:
                if index in by_index:
                    painter.drawRect(frame(by_index[index].edge, 1.5))
        found = self.picked()
        grab = self._grab
        if found is not None and found[0] == page:
            chosen = found[1]
            for one in chosen[:400]:
                if one.kind == LINE:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(soft)
                else:  # its own colour is what has to be seen
                    painter.setPen(QPen(accent, max(1.0, scale)))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(frame(one.edge, 1.0))
            box = page_shapes.around(chosen)
            if grab is not None and grab["moved"] and not grab["area"]:
                self._paint_moving(
                    painter, chosen, box, grab["box"], frame, view, page, target, zoom
                )
                box = grab["box"]
            painter.setPen(QPen(accent, max(1.0, scale), Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(frame(box, ROOM))
            painter.setPen(QPen(accent, max(1.0, 1.5 * scale)))
            painter.setBrush(QColor("white"))
            half = HANDLE * scale
            for sides in self._sides(chosen):
                at = view._on_screen(page, self._handle_at(box, sides), target, zoom)
                painter.drawRect(QRectF(at.x() - half, at.y() - half, 2 * half, 2 * half))
        if grab is not None and grab["area"] and grab["moved"] and grab["page"] == page:
            painter.setPen(QPen(accent, max(1.0, scale)))
            painter.setBrush(soft)
            painter.drawRect(frame((*grab["from"], *grab["to"])))
        painter.restore()

    @staticmethod
    def _paint_moving(painter, chosen, old, new, frame, zoom) -> None:
        """What is being dragged, as it will be."""
        change = page_shapes._stretch(old, new)
        for one in chosen[:400]:
            sx, _b, _c, sy, e, f = page_shapes._as_thick(one, change) if one.rule else change
            x0, y0, x1, y1 = one.box
            there = frame((x0 * sx + e, y0 * sy + f, x1 * sx + e, y1 * sy + f))
            ink = one.color or (0.4, 0.4, 0.4)
            tone = QColor.fromRgbF(*(min(max(v, 0.0), 1.0) for v in ink))
            tone.setAlpha(170)
            if one.stroked:
                painter.setPen(QPen(tone, max(1.0, one.width * zoom)))
                painter.setBrush(Qt.BrushStyle.NoBrush)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(tone)
            if one.kind == LINE and one.stroked:
                painter.drawLine(there.topLeft(), there.bottomRight())
            else:
                painter.drawRect(there)
