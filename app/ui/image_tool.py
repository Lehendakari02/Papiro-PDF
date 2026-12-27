"""«Editar imágenes» on the page: the pictures of the document itself get a
thin frame; a click picks one, and then it is dragged, resized by a corner,
turned, mirrored, cropped, swapped, put over or under the rest, or taken away.

The view (``PdfView``) hands the mouse, the keys and the painting of its pages
to this piece while the tool is in hand. Each change is an order of
``app.core.page_images``. A small bar over the picked picture has it all: the
keys and the right button do the same.

While cropping, the whole picture is seen again behind a veil, with a frame
round the part that stays. Its corners and its sides are dragged; Intro, the
button again or a click outside do it, and Esc leaves the picture as it was.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import (
    QCoreApplication,
    QEventLoop,
    QObject,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QToolButton, QWidget

from app.core import extract_images, page_images
from app.core.page_images import BACK, FRONT, LEFT, MIRROR, RIGHT, UPSIDE, PageImage
from app.ui import theme
from app.ui.icons import icon

HANDLE = 4.5  # half the side of the little squares, in screen units
HANDLE_REACH = 8.0  # how near a handle the pointer grabs it
DRAG_START = 3.0  # screen units the pointer travels before a click becomes a drag
NUDGE, BIG_NUDGE = 1.0, 10.0  # points an arrow key moves it (with Shift)
WAIT = 0.3  # seconds the right button waits to know the pictures of a page
# Which sides each handle moves: left/right (-1, 0, 1) and up/down.
CORNERS = ((-1, -1), (1, -1), (1, 1), (-1, 1))
SIDES = ((0, -1), (1, 0), (0, 1), (-1, 0))


class ImageBar(QFrame):
    """What can be done with the picked picture."""

    swap_wanted = Signal()
    turn_wanted = Signal(str)  # RIGHT, LEFT, MIRROR or UPSIDE
    order_wanted = Signal(str)  # FRONT or BACK
    crop_wanted = Signal()
    take_wanted = Signal(bool)  # True to copy it, False to save it as a file
    remove_wanted = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("textEditorBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(2)
        self.swap_button = self._words(
            self.tr("Sustituir…"),
            self.tr("Poner otra imagen en su lugar, sin deformarla"),
            self.swap_wanted,
        )
        row.addWidget(self.swap_button)
        row.addSpacing(4)
        self.turns = {}
        for how, name, tip in (
            (LEFT, "turn_left", self.tr("Girar a la izquierda")),
            (RIGHT, "rotate", self.tr("Girar a la derecha")),
            (MIRROR, "mirror", self.tr("Voltear: lo de la izquierda, a la derecha")),
            (UPSIDE, "upside", self.tr("Voltear: lo de arriba, abajo")),
        ):
            self.turns[how] = self._drawing(name, tip)
            self.turns[how].clicked.connect(lambda _checked=False, h=how: self.turn_wanted.emit(h))
            row.addWidget(self.turns[how])
        row.addSpacing(4)
        self.crop_button = self._drawing(
            "crop_pages", self.tr("Recortar: elegir qué parte de la imagen se ve")
        )
        self.crop_button.setCheckable(True)
        self.crop_button.clicked.connect(lambda _checked=False: self.crop_wanted.emit())
        row.addWidget(self.crop_button)
        row.addSpacing(4)
        self.orders = {}
        for how, name, tip in (
            (FRONT, "to_front", self.tr("Traer delante de todo")),
            (BACK, "to_back", self.tr("Llevar detrás de todo")),
        ):
            self.orders[how] = self._drawing(name, tip)
            self.orders[how].clicked.connect(
                lambda _checked=False, h=how: self.order_wanted.emit(h)
            )
            row.addWidget(self.orders[how])
        row.addSpacing(4)
        self.copy_button = self._drawing("copy", self.tr("Copiar la imagen"))
        self.copy_button.clicked.connect(lambda _checked=False: self.take_wanted.emit(True))
        self.save_button = self._drawing("save", self.tr("Guardar la imagen…"))
        self.save_button.clicked.connect(lambda _checked=False: self.take_wanted.emit(False))
        row.addWidget(self.copy_button)
        row.addWidget(self.save_button)
        row.addSpacing(4)
        self.remove_button = self._words(
            self.tr("Borrar"), self.tr("Quitarla de la página (Supr)"), self.remove_wanted
        )
        row.addWidget(self.remove_button)
        self.hide()

    @staticmethod
    def _words(text: str, tip: str, wanted) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(lambda _checked=False: wanted.emit())
        return button

    @staticmethod
    def _drawing(name: str, tip: str) -> QToolButton:
        button = QToolButton()
        button.setIcon(icon(name, chosen="accent"))
        button.setIconSize(QSize(20, 20))
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button


class ImageTool(QObject):
    """The pictures of the pages, and the state of «Editar imágenes» for one view."""

    picked_changed = Signal()
    swap_wanted = Signal()  # choose a file to put in the place of the picked one
    nothing_here = Signal()  # a click on a page with no pictures to change

    def __init__(self, view) -> None:
        super().__init__(view)
        self.view = view
        self.on = False
        self._known: dict[int, list[PageImage]] = {}
        self._asked: set[int] = set()
        self._picked: tuple[int, int] | None = None  # (page, index)
        self._again: tuple | None = None  # the box to pick once it is changed
        self.grab: dict | None = None  # what is being dragged
        self.crop: tuple | None = None  # the part that stays, while cropping
        self._look: QImage | None = None  # the picture, to see it while it moves
        self.bar = ImageBar(view.viewport())
        self.bar.swap_wanted.connect(self.swap_wanted)
        self.bar.turn_wanted.connect(self.turn)
        self.bar.order_wanted.connect(self.put_in_order)
        self.bar.crop_wanted.connect(self.crop_or_done)
        self.bar.take_wanted.connect(self._take_picked)
        self.bar.remove_wanted.connect(self.remove)

    # ---- in hand, or not ----------------------------------------------------------------

    def start(self) -> None:
        self.on = True
        self.view.viewport().update()

    def stop(self) -> None:
        self.end_crop()
        self.on = False
        self.grab = self._again = None
        self.pick(None)

    def close(self) -> None:
        """The document is closed."""
        self.crop = self.grab = self._again = None
        self.forget()
        self.pick(None)

    def forget(self) -> None:
        """The pages may be different: they are asked again when needed."""
        self._known.clear()
        self._asked.clear()

    def changed(self) -> None:
        found = self.picked()
        if self._again is None and found is not None:  # undone, or another change
            self._again = (found[0], found[1].box, found[1].index)
        self.forget()
        self.crop = None
        if self._again is not None:
            self.of(self._again[0])
        self.place_bar()

    # ---- what the pages draw ------------------------------------------------------------

    def of(self, page: int) -> list[PageImage] | None:
        """The pictures a page draws, if they are known (None: asked)."""
        found = self._known.get(page)
        if found is None and page not in self._asked:
            self._asked.add(page)
            self.view.service.ask_page_images(page)
        return found

    def came(self, _ask_id: int, found: object) -> None:
        if not isinstance(found, tuple) or not self.view.page_count:
            return
        page, images = found
        if page not in self._asked:
            return  # asked before a change: it is asked again
        self._asked.discard(page)
        self._known[page] = list(images)
        if self._again is not None and self._again[0] == page and not self.view._changing:
            _page, box, index = self._again
            self._again = None
            near = min(images, key=lambda one: _apart(one.box, box), default=None)
            if near is None or _apart(near.box, box) >= 2:
                # Not where it was expected: the same one of the list, if known.
                near = images[index] if index is not None and index < len(images) else None
            self.pick((page, near) if near is not None else None)
        elif self._picked is not None and self._picked[0] == page and self.picked() is None:
            self.pick(None)
        self.place_bar()
        self.view.viewport().update()

    # ---- picking ------------------------------------------------------------------------

    def picked(self) -> tuple[int, PageImage] | None:
        if self._picked is None:
            return None
        page, index = self._picked
        images = self._known.get(page) or ()
        return (page, images[index]) if index < len(images) else None

    def pick(self, found: tuple[int, PageImage] | None) -> None:
        chosen = (found[0], found[1].index) if found is not None else None
        if chosen != self._picked:
            self.crop = None
            self._picked = chosen
            self.picked_changed.emit()
            self.view.viewport().update()
        self.place_bar()

    def under(self, position: QPoint) -> tuple[int, PageImage] | None:
        """The picture under a place of the window (the one drawn last, on top)."""
        point = self.view._point_on_page(position)
        if point is None:
            return None
        page, x, y = point
        for image in reversed(self.of(page) or ()):
            x0, y0, x1, y1 = image.box
            if x0 <= x <= x1 and y0 <= y <= y1:
                return page, image
        return None

    def to_take(self, position: QPoint) -> tuple[int, PageImage] | None:
        """The picture under the right button, or None. Which ones the page
        has may have to be asked: it waits a moment."""
        point = self.view._point_on_page(position)
        if point is None:
            return None
        limit = time.monotonic() + WAIT
        while self.of(point[0]) is None and time.monotonic() < limit:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 20)
            time.sleep(0.005)
        found = self.under(position)
        big = found is not None and min(found[1].pixels) >= extract_images.SMALLEST
        return found if big else None

    def _take_picked(self, copy: bool) -> None:
        found = self.picked()
        if found is not None:
            self.view.take_image(found, copy)

    # ---- the mouse ----------------------------------------------------------------------

    def _handles(self) -> tuple:
        return (*CORNERS, *SIDES) if self.crop is not None else CORNERS

    def _box(self, image: PageImage) -> tuple:
        """The box with the handles now."""
        if self.grab is not None and self.grab["moved"]:
            return self.grab["box"]
        return self.crop if self.crop is not None else image.box

    def _handle_under(self, position: QPoint):
        found = self.picked()
        if found is None:
            return None
        page, image = found
        _, x, y = self.view._page_point(position, page)
        reach = HANDLE_REACH / self.view._zoom
        box = self._box(image)
        for sides in self._handles():
            hx, hy = _place(box, sides)
            if abs(x - hx) <= reach and abs(y - hy) <= reach:
                return sides
        return None

    def cursor(self, position: QPoint):
        sides = self.grab["sides"] if self.grab is not None else self._handle_under(position)
        if sides is not None:
            across, down = sides
            if self.view.rotation in (90, 270):
                across, down = (down, -across) if across and down else (down, across)
            if not down:
                return Qt.CursorShape.SizeHorCursor
            if not across:
                return Qt.CursorShape.SizeVerCursor
            falling = across == down
            return Qt.CursorShape.SizeFDiagCursor if falling else Qt.CursorShape.SizeBDiagCursor
        if self.under(position) is not None:
            return Qt.CursorShape.SizeAllCursor
        return Qt.CursorShape.ArrowCursor

    def press(self, position: QPoint) -> None:
        view = self.view
        view.clear_selection()
        view.setFocus()
        sides = self._handle_under(position)
        found = self.picked() if sides is not None else self.under(position)
        if self.crop is not None:
            page, image = self.picked()
            _, x, y = view._page_point(position, page)
            x0, y0, x1, y1 = self.crop
            if sides is None and not (x0 <= x <= x1 and y0 <= y <= y1):
                self.end_crop()  # a click outside does it
                return
            found = (page, image)
        if found is None:
            self.pick(None)
            point = view._point_on_page(position)
            if point is not None and self._known.get(point[0]) == []:
                self.nothing_here.emit()
            return
        self.pick(found)
        page, image = found
        _, x, y = view._page_point(position, page)
        self.grab = {
            "page": page,
            "sides": sides,
            "from": (x, y),
            "old": self._box(image),
            "box": self._box(image),
            "moved": False,
        }

    def move(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> bool:
        """The pointer goes over the page. True if something is being dragged."""
        grab, view = self.grab, self.view
        found = self.picked()
        if grab is None or found is None:
            return False
        page, image = found
        _, x, y = view._page_point(position, page)
        dx, dy = x - grab["from"][0], y - grab["from"][1]
        if not grab["moved"]:
            if math.hypot(dx, dy) * view._zoom < DRAG_START:
                return True
            if self.crop is None:
                self._look = view.area_picture(page, image.box)
            grab["moved"] = True
            self.place_bar()
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        old, sides, size = grab["old"], grab["sides"], view._page_size(page)
        if self.crop is not None:
            grab["box"] = self._cropped_to(old, sides, dx, dy, image.whole or image.box)
        elif sides is None:
            if shift:  # with Mayús, only along or only down
                dx, dy = (dx, 0.0) if abs(dx) >= abs(dy) else (0.0, dy)
            # Never past the edge of the page (R.6), as the notes and shapes.
            grab["box"] = page_images.moved_box(old, dx, dy, size)
        else:
            fixed = _place(old, (-sides[0], -sides[1]))
            # Not deformed, as in Word: Mayús lets it stretch.
            grab["box"] = page_images.resized_box(old, fixed, (x, y), size, keep_shape=not shift)
        view.viewport().update()
        return True

    @staticmethod
    def _cropped_to(old, sides, dx: float, dy: float, whole) -> tuple:
        x0, y0, x1, y1 = old
        least = page_images.SMALLEST
        if sides is None:  # the frame moves over the picture
            dx = min(max(dx, whole[0] - x0), whole[2] - x1)
            dy = min(max(dy, whole[1] - y0), whole[3] - y1)
            return (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        across, down = sides
        if across < 0:
            x0 = min(max(x0 + dx, whole[0]), x1 - least)
        elif across > 0:
            x1 = max(min(x1 + dx, whole[2]), x0 + least)
        if down < 0:
            y0 = min(max(y0 + dy, whole[1]), y1 - least)
        elif down > 0:
            y1 = max(min(y1 + dy, whole[3]), y0 + least)
        return (x0, y0, x1, y1)

    def release(self) -> None:
        grab, self.grab, self._look = self.grab, None, None
        if grab is None:
            return
        if grab["moved"]:
            if self.crop is not None:
                self.crop = grab["box"]
            else:
                self.move_to(grab["box"])
        self.place_bar()
        self.view.viewport().update()

    def cancel_drag(self) -> None:
        if self.grab is not None:
            self.grab = self._look = None
            self.place_bar()
            self.view.viewport().update()

    # ---- the keys -----------------------------------------------------------------------

    def key(self, event) -> bool:
        key, view = event.key(), self.view
        found = self.picked()
        if found is None:
            return False
        if key == Qt.Key.Key_Escape:
            self.grab = self._look = None
            if self.crop is not None:
                self.crop = None  # as it was, and still picked
                self.place_bar()
                view.viewport().update()
            else:
                self.pick(None)
            return True
        if self.crop is not None and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.end_crop()
            return True
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove()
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
        dx, dy = turn[view.rotation](*seen[key])
        page, image = found
        if self.crop is not None:
            self.crop = self._cropped_to(self.crop, None, dx, dy, image.whole or image.box)
            view.viewport().update()
            return True
        self.move_to(page_images.moved_box(image.box, dx, dy, view._page_size(page)))
        return True

    # ---- the changes --------------------------------------------------------------------

    def _do(self, order, box) -> bool:
        if order is None or self.view._changing or not self.view._do(order):
            return False
        self._again = (order.page, box, None) if box is not None else None
        return True

    def move_to(self, box) -> bool:
        """Put the picked picture in ``box`` (as seen on its page)."""
        found = self.picked()
        if found is None:
            return False
        return self._do(page_images.move_image(found[1], found[0], box), box)

    def remove(self) -> bool:
        """Take the picked picture away from its page (Deshacer brings it back)."""
        found = self.picked()
        if found is None or self.view._changing:
            return False
        self.pick(None)
        return self._do(page_images.remove_image(found[1], found[0]), None)

    def swap(self, picture: bytes) -> bool:
        """Draw ``picture`` (a file's bytes) where the picked one is, upright
        and keeping its proportions."""
        found = self.picked()
        if found is None or not picture:
            return False
        self.crop = None
        page, image = found
        size = QImage.fromData(picture).size()
        box = page_images.fitted(image.box, (size.width(), size.height()))
        return self._do(page_images.swap_image(image, page, picture), box)

    def turn(self, how: str) -> bool:
        """A quarter to the right or to the left, or mirrored, as it is seen."""
        found = self.picked()
        if found is None:
            return False
        page, image = found
        if self.view.rotation in (90, 270) and how in (MIRROR, UPSIDE):
            how = UPSIDE if how == MIRROR else MIRROR
        order, box = page_images.turn_image(image, page, how, self.view._page_size(page))
        return self._do(order, box)

    def put_in_order(self, how: str) -> bool:
        """Over everything else of the page, or under it."""
        found = self.picked()
        if found is None:
            return False
        return self._do(page_images.order_image(found[1], found[0], how), found[1].box)

    def crop_or_done(self) -> None:
        """«Recortar»: choose the part that is seen; the button again does it."""
        found = self.picked()
        if self.crop is not None:
            self.end_crop()
        elif found is not None:
            self.crop = found[1].box
        self.place_bar()
        self.view.viewport().update()

    def end_crop(self) -> bool:
        """Crop the picture as the frame says."""
        box, found = self.crop, self.picked()
        self.crop = None
        self.place_bar()
        self.view.viewport().update()
        if box is None or found is None or _apart(box, found[1].box) < 0.1:
            return False
        return self._do(page_images.crop_image(found[1], found[0], box), box)

    def fill_menu(self, menu, where: QPoint) -> bool:
        """What the right button offers on a picture."""
        found = self.under(where)
        if found is None:
            return False
        if self._picked != (found[0], found[1].index):
            self.pick(found)

        def add(text: str, what) -> None:
            menu.addAction(text).triggered.connect(lambda _checked=False: what())

        add(self.tr("Sustituir la imagen…"), self.swap_wanted.emit)
        for how in (LEFT, RIGHT, MIRROR, UPSIDE):
            add(self.bar.turns[how].toolTip(), lambda h=how: self.turn(h))
        add(self.tr("Recortar la imagen"), self.crop_or_done)
        for how in (FRONT, BACK):
            add(self.bar.orders[how].toolTip(), lambda h=how: self.put_in_order(h))
        add(self.tr("Quitar la imagen"), self.remove)
        self.view._take_image_menu(menu, found)
        menu.addSeparator()
        return True

    # ---- on the screen ------------------------------------------------------------------

    def place_bar(self) -> None:
        """The bar just over the picked picture (under it, when there is no room)."""
        view, bar = self.view, self.bar
        found = self.picked()
        dragging = self.grab is not None and self.grab["moved"]
        if not self.on or found is None or dragging or not view.page_count:
            bar.hide()
            return
        page, image = found
        bar.crop_button.setChecked(self.crop is not None)
        zoom = view._render_zoom()
        shown = image.whole if self.crop is not None and image.whole else image.box
        x0, y0, _x1, y1 = view._shown_rect(page, shown)
        left = view._to_units(view._page_left(page) + x0 * zoom)
        top = view._to_units(view._tops[page] - view._scroll_y() + y0 * zoom)
        bottom = view._to_units(view._tops[page] - view._scroll_y() + y1 * zoom)
        room = view.viewport()
        if bottom < 0 or top > room.height():
            bar.hide()  # it is out of sight
            return
        bar.adjustSize()
        gap = 12
        y = top - bar.height() - gap
        if y < 4:
            y = bottom + gap
        if y > room.height() - bar.height() - 4:
            y = 4  # it fills the window: over it
        bar.move(max(4, min(left, room.width() - bar.width() - 4)), y)
        bar.show()
        bar.raise_()

    def paint(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """A thin frame round each picture of the page, and the picked one (or
        the one being dragged) with its handles."""
        images = self.of(page)
        if not images:
            return
        view = self.view
        scale = view._scale()
        accent = QColor(theme.colours().accent)

        def frame(box) -> QRectF:
            x0, y0, x1, y1 = box
            return QRectF(
                view._on_screen(page, (x0, y0), target, zoom),
                view._on_screen(page, (x1, y1), target, zoom),
            ).normalized()

        painter.save()
        painter.setClipRect(target)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        faint = QColor(accent)
        faint.setAlpha(140)
        painter.setPen(QPen(faint, max(1.0, scale), Qt.PenStyle.DashLine))
        for image in images:
            painter.drawRect(frame(image.box))
        found = self.picked()
        if found is not None and found[0] == page:
            image = found[1]
            box = self._box(image)
            shown = frame(box)
            if self.crop is not None:
                self._paint_veil(painter, frame(image.whole or image.box), shown)
            elif self.grab is not None and self.grab["moved"]:
                if self._look is not None:
                    painter.setOpacity(0.7)
                    painter.drawImage(shown, self._look)
                    painter.setOpacity(1.0)
                else:
                    fill = QColor(accent)
                    fill.setAlpha(40)
                    painter.fillRect(shown, fill)
            painter.setPen(QPen(accent, max(1.0, 2 * scale)))
            painter.drawRect(shown)
            painter.setPen(QPen(accent, max(1.0, 1.5 * scale)))
            painter.setBrush(QColor("white"))
            half = HANDLE * scale
            for sides in self._handles():
                at = view._on_screen(page, _place(box, sides), target, zoom)
                painter.drawRect(QRectF(at.x() - half, at.y() - half, 2 * half, 2 * half))
        painter.restore()

    @staticmethod
    def _paint_veil(painter: QPainter, whole: QRectF, stays: QRectF) -> None:
        """What will not be seen, darker."""
        veil = QColor(30, 30, 40, 130)
        for part in (
            QRectF(whole.left(), whole.top(), whole.width(), stays.top() - whole.top()),
            QRectF(whole.left(), stays.bottom(), whole.width(), whole.bottom() - stays.bottom()),
            QRectF(whole.left(), stays.top(), stays.left() - whole.left(), stays.height()),
            QRectF(stays.right(), stays.top(), whole.right() - stays.right(), stays.height()),
        ):
            if part.width() > 0 and part.height() > 0:
                painter.fillRect(part, veil)


def _apart(one, other) -> float:
    return max(abs(a - b) for a, b in zip(one, other, strict=True))


def _place(box, sides) -> tuple[float, float]:
    """Where the handle that moves those sides is."""
    x0, y0, x1, y1 = box
    across, down = sides
    return (
        x0 if across < 0 else x1 if across > 0 else (x0 + x1) / 2,
        y0 if down < 0 else y1 if down > 0 else (y0 + y1) / 2,
    )
