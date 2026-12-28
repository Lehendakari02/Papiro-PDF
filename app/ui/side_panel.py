"""The side panel: small pictures of every page, the outline of the document
and the list of what was put on it."""

from enum import Enum
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QDrag,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QStackedWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from app.core import other_formats, outline_orders, page_orders
from app.core.outline import OutlineEntry
from app.core.render_service import RenderedPage
from app.ui import icons
from app.ui.annotation_panel import AnnotationPanel
from app.ui.layer_panel import LayerPanel
from app.ui.measure_panel import MeasurePanel
from app.ui.measure_tool import MEASURE_TOOL
from app.ui.pdf_view import PdfView

THUMBNAIL_WIDTH = 132  # the box every small picture fits in
THUMBNAIL_HEIGHT = 176
DRAG_EDGE = 48  # near the edges, the list moves by itself while dragging
DRAG_SCROLL_MS = 16
MAX_COLUMNS = 8  # «Ordenar» opens the panel so wide at most
CELL = QSize(THUMBNAIL_WIDTH + 28, THUMBNAIL_HEIGHT + 36)
PICTURES_AHEAD = 12  # drawn before they are scrolled into sight
PICTURES_BEHIND = 6
MAX_PICTURES = 400  # the ones farthest from the page being read are forgotten
REQUEST_PAUSE_MS = 60  # while scrolling fast, do not ask for every row passed


class Tab(Enum):
    THUMBNAILS = "miniaturas"
    OUTLINE = "indice"
    ANNOTATIONS = "anotaciones"
    MEASURES = "medidas"
    LAYERS = "capas"  # only in documents that have them

    @classmethod
    def from_setting(cls, value: object) -> "Tab | None":
        return next((tab for tab in cls if tab.value == value), None)


class ThumbnailList(QListWidget):
    """Every page in small. Click one to go there.

    They also put the pages in order: drag one (or several, picked with Ctrl
    or Mayús) to another place, or use the right click (turn, move, take
    away). From the keyboard: Alt+arrows move the pages picked, Supr takes
    them away.
    """

    delete_wanted = Signal(object)  # the pages to take away, if the user agrees
    extract_wanted = Signal(object)  # the pages to put in a new document
    insert_wanted = Signal(int)  # put pages of other documents at that place
    duplicate_wanted = Signal(object)  # a copy of those pages after them
    copy_wanted = Signal(object)  # keep a copy of those pages to paste them
    paste_wanted = Signal(int)  # put the pages copied at that place
    files_dropped = Signal(object, int)  # files of the computer to insert, and where

    def __init__(self, view: PdfView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view = view
        self.setObjectName("thumbnailList")
        self.setAccessibleName(self.tr("Miniaturas de las páginas"))
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)  # Qt moves nothing by itself
        self.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)  # ``landing_line`` says it better
        self.setDragDropMode(QListView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        # ``setMovement(Static)`` closes the door to whatever is dragged over
        # the list, and it is the inside of the list who gets it.
        self.viewport().setAcceptDrops(True)
        self.setAutoScroll(False)  # done here: ``_scroll_dragging``
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.setUniformItemSizes(True)
        self.setIconSize(QSize(THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT))
        self.setGridSize(CELL)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._drawn: set[int] = set()
        self._picked_after: list[int] = []  # picked again once the list is made again
        self.can_paste = lambda: False  # whether there are pages copied (the window says)
        self._blank: dict[tuple[int, int], QIcon] = {}
        self._landing: int | None = None  # where what is being dragged would go
        self._dragged_at = QPoint()
        self._scrolling = QTimer(self)
        self._scrolling.setInterval(DRAG_SCROLL_MS)
        self._scrolling.timeout.connect(self._scroll_dragging)
        self._pause = QTimer(self)
        self._pause.setSingleShot(True)
        self._pause.setInterval(REQUEST_PAUSE_MS)
        self._pause.timeout.connect(self.request_pictures)

        self.verticalScrollBar().valueChanged.connect(lambda _value: self._pause.start())
        self.itemClicked.connect(self._go)
        self.itemActivated.connect(self._go)
        view.thumbnail_drawn.connect(self._store)
        view.page_changed.connect(lambda page, _count: self.follow(page - 1))
        view.rotation_changed.connect(lambda _degrees: self.rebuild())
        view.pages_reshaped.connect(self.rebuild)  # a sheet was put in or taken away
        view.pages_changed.connect(self._pages_changed)

    def rebuild(self) -> None:
        """Start again for the document (or the rotation) the view shows now."""
        self.clear()
        self._drawn.clear()
        for page in range(self.view.page_count):
            item = QListWidgetItem(self._blank_icon(page), str(page + 1))
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            item.setSizeHint(CELL)
            item.setToolTip(self.tr("Página {0}").format(page + 1))
            self.addItem(item)
        self.follow(self.view.current_page)
        self._repick()
        self._pause.start()

    def _pages_changed(self, pages: object) -> None:
        """Some pages look different now (a mark was made): draw them again."""
        self._drawn.difference_update(pages)
        self._pause.start()

    def drawn_pages(self) -> set[int]:
        """Pages whose picture is ready."""
        return set(self._drawn)

    def visible_pages(self) -> range:
        if not self.count():
            return range(0)
        per_row = max(1, self.viewport().width() // CELL.width())
        top = self.verticalScrollBar().value()
        first = (top // CELL.height()) * per_row
        last = ((top + self.viewport().height()) // CELL.height() + 1) * per_row
        return range(min(first, self.count() - 1), min(last, self.count()))

    def request_pictures(self) -> None:
        """Ask for the pictures in sight, and a few around them."""
        if not self.isVisible() or not self.count():
            return
        visible = self.visible_pages()
        order = list(visible)
        order += range(visible.stop, min(self.count(), visible.stop + PICTURES_AHEAD))
        order += range(max(0, visible.start - PICTURES_BEHIND), visible.start)
        ratio = self.devicePixelRatioF()
        self.view.want_thumbnails(
            [page for page in order if page not in self._drawn],
            round(THUMBNAIL_WIDTH * ratio),
            round(THUMBNAIL_HEIGHT * ratio),
        )

    def follow(self, page: int) -> None:
        """Mark the page being read, without moving the document.

        Several pages picked to be organised stay picked."""
        if not 0 <= page < self.count() or page == self.currentRow():
            return
        if len(self.selectedItems()) > 1:
            return
        self.blockSignals(True)
        self.setCurrentRow(page)
        self.blockSignals(False)
        self.scrollToItem(self.item(page), QListView.ScrollHint.EnsureVisible)

    def _go(self, item: QListWidgetItem) -> None:
        self.view.remember_place()
        self.view.scroll_to_page(self.row(item))

    # ---- organising the pages --------------------------------------------

    def picked_pages(self) -> list[int]:
        """The pages picked (counting from 0), in order."""
        return sorted(self.row(item) for item in self.selectedItems())

    def pick_pages(self, pages) -> None:
        self.clearSelection()
        for page in pages:
            if 0 <= page < self.count():
                self.item(page).setSelected(True)

    def width_for_all(self) -> int:
        """How wide the panel would have to be to see every page without
        scrolling, or a good number of them."""
        rows = max(1, self.viewport().height() // CELL.height())
        columns = min(MAX_COLUMNS, max(1, -(-self.count() // rows)))
        return columns * CELL.width() + 40  # the scroll bar and the margins

    def _columns(self) -> int:
        return max(1, self.viewport().width() // CELL.width())

    def drop_place(self, position) -> int:
        """Before which page the pages dropped at that point go (the number
        of pages: at the end). In one column, the upper or the lower half of a
        page decides; in several, its left or its right."""
        if not self.count():
            return 0
        columns = self._columns()
        first = self.visualItemRect(self.item(0))
        row = (position.y() - first.top()) // CELL.height()
        if row < 0:
            return 0
        if columns == 1:
            below = (position.y() - first.top()) % CELL.height() > CELL.height() / 2
            return min(self.count(), row + below)
        column = min(columns - 1, max(0, (position.x() - first.left()) // CELL.width()))
        after = position.x() - first.left() - column * CELL.width() > CELL.width() / 2
        return min(self.count(), row * columns + column + after)

    def landing_line(self, place: int) -> QRect:
        """The bar that says where the pages would go."""
        thick = 4
        columns = self._columns()
        before = place == 0 or (place < self.count() and place % columns != 0)
        # At the end of a row the bar goes after its last page, unless the
        # pointer is already on the next row.
        if not before and place < self.count():
            box = self.visualItemRect(self.item(place))
            before = columns > 1 and box.top() <= self._dragged_at.y()
        box = self.visualItemRect(self.item(place if before else place - 1))
        if columns == 1:
            y = box.top() if before else box.bottom()
            return QRect(box.left() + 6, max(0, y - thick // 2), box.width() - 12, thick)
        x = box.left() if before else box.right()
        return QRect(max(0, x - thick // 2), box.top() + 4, thick, box.height() - 12)

    @staticmethod
    def _files(event) -> list[Path]:
        endings = tuple(other_formats.open_suffixes())
        return [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if url.isLocalFile() and url.toLocalFile().lower().endswith(endings)
        ]

    def startDrag(self, _actions) -> None:  # noqa: N802
        """A small see-through picture, so that where it lands is seen."""
        pages = self.picked_pages()
        if not pages:
            return
        drag = QDrag(self)
        drag.setMimeData(self.model().mimeData(self.selectedIndexes()))
        picture = self._dragged_picture(pages)
        drag.setPixmap(picture)
        drag.setHotSpot(QPoint(-10, -10))
        drag.exec(Qt.DropAction.MoveAction)
        self._dragging_over(None)

    def _dragged_picture(self, pages: list[int]) -> QPixmap:
        ratio = self.devicePixelRatioF()
        size = QSize(THUMBNAIL_WIDTH // 2, THUMBNAIL_HEIGHT // 2)
        picture = QPixmap(size * ratio)
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(0.8)
        self.item(pages[0]).icon().paint(painter, QRect(QPoint(0, 0), size))
        painter.setOpacity(1.0)
        if len(pages) > 1:  # how many go
            colors = self.palette()
            badge = QRect(0, 0, 14 + 8 * len(str(len(pages))), 20)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colors.color(QPalette.ColorRole.Highlight))
            painter.drawRoundedRect(badge, 10, 10)
            painter.setPen(colors.color(QPalette.ColorRole.HighlightedText))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(len(pages)))
        painter.end()
        return picture

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.source() is self or (self.count() and self._files(event)):
            event.acceptProposedAction()
            self._dragging_over(event.position().toPoint())
        else:
            event.ignore()  # the window opens it

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self._landing is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self._dragging_over(event.position().toPoint())

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self._dragging_over(None)

    def _dragging_over(self, position: QPoint | None) -> None:
        """Show where it would land, and move the list near its edges."""
        if position is None:
            self._landing = None
            self._scrolling.stop()
        else:
            self._dragged_at = position
            self._landing = self.drop_place(position)
            if self._drag_speed():
                if not self._scrolling.isActive():
                    self._scrolling.start()
            else:
                self._scrolling.stop()
        self.viewport().update()

    def _drag_speed(self) -> int:
        """How far to move the list each time: more the nearer the edge."""
        y, height = self._dragged_at.y(), self.viewport().height()
        edge = min(DRAG_EDGE, height // 4)
        if y < edge:
            return -max(2, (edge - y) // 2)
        if y > height - edge:
            return max(2, (y - height + edge) // 2)
        return 0

    def _scroll_dragging(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + self._drag_speed())
        self._landing = self.drop_place(self._dragged_at)
        self.viewport().update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._landing is None or not self.count():
            return
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.palette().color(QPalette.ColorRole.Highlight))
        painter.drawRoundedRect(self.landing_line(self._landing), 2, 2)

    def dropEvent(self, event) -> None:  # noqa: N802
        to = self.drop_place(event.position().toPoint())
        self._dragging_over(None)
        files = self._files(event) if event.source() is not self else []
        if files:
            event.acceptProposedAction()
            # Once the other program is free: questions may come (a password).
            QTimer.singleShot(0, lambda: self.files_dropped.emit(files, to))
            return
        if event.source() is not self:
            event.ignore()
            return
        pages = self.picked_pages()
        # The list is not changed here (Qt would move the items by itself):
        # the document is, and the list is made again from it.
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        self.move_pages(pages, to)

    def move_pages(self, pages: list[int], to: int) -> None:
        if not self.view.move_pages(pages, to):
            return
        order = page_orders.moved_order(self.count(), pages, to)
        self._picked_after = [order.index(page) for page in pages]

    def _repick(self) -> None:
        picked, self._picked_after = self._picked_after, []
        if picked:
            self.pick_pages(picked)
            self.scrollToItem(self.item(picked[0]), QListView.ScrollHint.EnsureVisible)

    def move_by(self, step: int) -> None:
        """Move the pages picked one place earlier (-1) or later (1)."""
        pages = self.picked_pages()
        if not pages:
            return
        to = pages[0] - 1 if step < 0 else pages[-1] + 2
        if 0 <= to <= self.count():
            self.move_pages(pages, to)

    def rotate(self, by: int) -> None:
        pages = self.picked_pages()
        if self.view.rotate_pages(pages, by):
            self._picked_after = pages

    def keyPressEvent(self, event) -> None:  # noqa: N802
        alt = event.modifiers() & Qt.KeyboardModifier.AltModifier
        key = event.key()
        if alt and key in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self.move_by(-1)
            return
        if alt and key in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            self.move_by(1)
            return
        if key == Qt.Key.Key_Delete and self.picked_pages():
            self.delete_wanted.emit(self.picked_pages())
            return
        if event.matches(QKeySequence.StandardKey.Copy) and self.picked_pages():
            self.copy_wanted.emit(self.picked_pages())
            return
        if event.matches(QKeySequence.StandardKey.Paste) and self.can_paste():
            pages = self.picked_pages()
            self.paste_wanted.emit(pages[-1] + 1 if pages else self.count())
            return
        super().keyPressEvent(event)

    def event(self, event) -> bool:  # noqa: D102
        # Ctrl+C and Ctrl+V copy and paste pages here, not the text of the page,
        # and Alt+arrows move them ("Volver" has Alt+Left everywhere else).
        if event.type() == QEvent.Type.ShortcutOverride and (
            (
                event.modifiers() & Qt.KeyboardModifier.AltModifier
                and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right)
            )
            or event.matches(QKeySequence.StandardKey.Copy)
            or event.matches(QKeySequence.StandardKey.Paste)
        ):
            event.accept()
            return True
        return super().event(event)

    def _menu(self, position) -> None:
        item = self.itemAt(position)
        if item is None:
            return
        if not item.isSelected():
            self.pick_pages([self.row(item)])
        pages = self.picked_pages()
        several = len(pages) > 1
        menu = QMenu(self)
        menu.addAction(self.tr("Girar a la derecha"), lambda: self.rotate(90))
        menu.addAction(self.tr("Girar a la izquierda"), lambda: self.rotate(-90))
        menu.addAction(self.tr("Girar 180°"), lambda: self.rotate(180))
        menu.addSeparator()
        menu.addAction(self.tr("Mover al principio"), lambda: self.move_pages(pages, 0))
        menu.addAction(self.tr("Mover al final"), lambda: self.move_pages(pages, self.count()))
        menu.addSeparator()
        menu.addAction(
            self.tr("Extraer a un documento nuevo…"), lambda: self.extract_wanted.emit(pages)
        )
        menu.addAction(
            self.tr("Insertar páginas después…"), lambda: self.insert_wanted.emit(pages[-1] + 1)
        )
        menu.addSeparator()
        menu.addAction(
            self.tr("Duplicar páginas") if several else self.tr("Duplicar página"),
            lambda: self.duplicate_wanted.emit(pages),
        )
        copy = menu.addAction(
            self.tr("Copiar páginas") if several else self.tr("Copiar página"),
            lambda: self.copy_wanted.emit(pages),
        )
        copy.setShortcut(QKeySequence(QKeySequence.StandardKey.Copy))
        paste = menu.addAction(
            self.tr("Pegar páginas después"), lambda: self.paste_wanted.emit(pages[-1] + 1)
        )
        paste.setShortcut(QKeySequence(QKeySequence.StandardKey.Paste))
        paste.setEnabled(self.can_paste())
        menu.addSeparator()
        delete = menu.addAction(
            self.tr("Eliminar páginas…") if several else self.tr("Eliminar página…"),
            lambda: self.delete_wanted.emit(pages),
        )
        delete.setEnabled(len(pages) < self.count())
        menu.exec(self.viewport().mapToGlobal(position))

    def _store(self, result: RenderedPage) -> None:
        if result.page >= self.count() or result.rotation != self.view.rotation:
            return
        image = QImage(
            result.samples,
            result.width,
            result.height,
            result.stride,
            QImage.Format.Format_RGB888,
        )
        pixmap = QPixmap.fromImage(image)  # copies the pixels
        pixmap.setDevicePixelRatio(self.devicePixelRatioF())
        self.item(result.page).setIcon(_plain_icon(_framed(pixmap)))
        self._drawn.add(result.page)
        if len(self._drawn) > MAX_PICTURES:
            current = self.view.current_page
            farthest = max(self._drawn, key=lambda page: abs(page - current))
            self._drawn.discard(farthest)
            self.item(farthest).setIcon(self._blank_icon(farthest))

    def _blank_icon(self, page: int) -> QIcon:
        """An empty sheet with the shape of the page, shown until its picture is ready."""
        size = self.view.shown_page_size(page)
        scale = min(THUMBNAIL_WIDTH / size.width, THUMBNAIL_HEIGHT / size.height)
        shape = (max(1, round(size.width * scale)), max(1, round(size.height * scale)))
        if shape not in self._blank:
            ratio = self.devicePixelRatioF()
            pixmap = QPixmap(round(shape[0] * ratio), round(shape[1] * ratio))
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(QColor("white"))
            self._blank[shape] = _plain_icon(_framed(pixmap))
        return self._blank[shape]

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._pause.start()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._pause.start()


def _framed(pixmap: QPixmap) -> QPixmap:
    """Draw a thin line around a page, so that white pages stand out on white."""
    painter = QPainter(pixmap)
    ratio = pixmap.devicePixelRatio()
    pen = QPen(QColor(0, 0, 0, 70))
    pen.setWidthF(1)
    painter.setPen(pen)
    painter.drawRect(0, 0, round(pixmap.width() / ratio) - 1, round(pixmap.height() / ratio) - 1)
    painter.end()
    return pixmap


def _plain_icon(pixmap: QPixmap) -> QIcon:
    """An icon that looks the same when its row is selected (Qt would tint it)."""
    icon = QIcon()
    for mode in (QIcon.Mode.Normal, QIcon.Mode.Selected, QIcon.Mode.Active):
        icon.addPixmap(pixmap, mode)
    return icon


ENTRY_ROLE = Qt.ItemDataRole.UserRole + 1  # the OutlineEntry of a row


_STEPS = {
    Qt.Key.Key_Up: "up",
    Qt.Key.Key_Down: "down",
    Qt.Key.Key_Right: "in",
    Qt.Key.Key_Left: "out",
}


def _names_of(entry: OutlineEntry) -> set[tuple]:
    """What tells a section from the others after changing the index: its name
    or, if that is what changed, where it leads."""
    return {(entry.title, entry.page), (entry.page, entry.top, entry.bookmark, entry.group)}


class OutlineTree(QTreeWidget):
    """The sections of the document. Click one to go there.

    The user's own bookmarks come first, under "Mis marcadores": a right click
    (or Supr / F2) removes or renames one.

    The index itself can be changed too, also the one the PDF came with: drag a
    section to another place or onto another one, or use the right click. From
    the keyboard: F2, Supr and Alt+arrows (up, down, inside the one before, out).
    """

    said = Signal(str)  # what was done, for the status bar

    def __init__(self, view: PdfView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view = view
        self.setObjectName("outlineTree")
        self.setAccessibleName(self.tr("Índice del documento"))
        self.setHeaderHidden(True)
        self.setColumnCount(1)
        self.setUniformRowHeights(True)
        self.setIndentation(16)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._items: list[tuple[int, QTreeWidgetItem]] = []  # (page, item), in order
        self.itemClicked.connect(self._go)
        self.itemActivated.connect(self._go)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        # For the tests: what "Cambiar nombre…" answers, without showing the dialog.
        self.ask_title = self._ask_with_dialog
        # The same for a section: what the window says, and the title it has.
        self.ask_section = self._ask_section_with_dialog
        self._wanted: tuple[int, ...] = ()  # the section just put or moved
        view.page_changed.connect(lambda page, _count: self.follow(page - 1))

    def rebuild(self, entries: list[OutlineEntry], fresh: bool = False) -> None:
        """Show ``entries``. Unless they are of another document (``fresh``),
        what was open stays open."""
        before = [] if fresh else self._every_item()
        opened = {
            key for item in before if item.isExpanded() for key in _names_of(self._entry(item))
        }
        known_group = any(self._entry(item).group for item in before)
        self.clear()
        self._items = []
        parents: list[QTreeWidgetItem] = []  # the open section of every level
        for entry in entries:
            del parents[entry.level - 1 :]
            item = QTreeWidgetItem([entry.title])
            item.setData(0, Qt.ItemDataRole.UserRole, entry.page)
            item.setData(0, ENTRY_ROLE, entry)
            can_be_dragged = Qt.ItemFlag.ItemIsDragEnabled
            if entry.bookmark or entry.group or not entry.place:
                item.setFlags(item.flags() & ~can_be_dragged)
            else:
                item.setFlags(item.flags() | can_be_dragged)
            if entry.bookmark or entry.group:
                item.setIcon(0, icons.icon("bookmark", icons.MUTED))
            if entry.page >= 0:
                item.setToolTip(0, self.tr("{0} (página {1})").format(entry.title, entry.page + 1))
                if not entry.bookmark:  # the sections, in order, to follow the reading
                    self._items.append((entry.page, item))
            elif entry.group:
                item.setToolTip(0, self.tr("Tus marcadores. Clic derecho para cambiarlos."))
            else:
                item.setToolTip(0, entry.title)
            if parents:
                parents[-1].addChild(item)
            else:
                self.addTopLevelItem(item)
            parents.append(item)
        # Show the main sections. A single root (the title of the law) is opened
        # too, and so are the user's bookmarks.
        if before:
            for item in self._every_item():
                if not opened.isdisjoint(_names_of(self._entry(item))):
                    item.setExpanded(True)
        roots = [self.topLevelItem(index) for index in range(self.topLevelItemCount())]
        plain = [item for item in roots if not self._entry(item).group]
        if len(plain) == 1 and not before:
            plain[0].setExpanded(True)
        for item in roots:
            if self._entry(item).group and not (before and known_group):
                item.setExpanded(True)
        self.follow(self.view.current_page)
        self._show_wanted()

    def _every_item(self) -> list[QTreeWidgetItem]:
        found, places = [], QTreeWidgetItemIterator(self)
        while places.value() is not None:
            found.append(places.value())
            places += 1
        return found

    def _show_wanted(self) -> None:
        """Leave the section just put or moved in sight and picked."""
        wanted, self._wanted = self._wanted, ()
        if not wanted:
            return
        for item in self._every_item():
            if self._entry(item).place == wanted:
                parent = item.parent()
                while parent is not None:
                    parent.setExpanded(True)
                    parent = parent.parent()
                self.setCurrentItem(item)
                self.scrollToItem(item)
                return

    def follow(self, page: int) -> None:
        """Mark the section the page being read belongs to."""
        current = None
        for start, item in self._items:
            if start > page:
                break
            current = item
        if current is None:
            return
        # Never open sections on our own: mark the nearest one that is in sight.
        parent = current.parent()
        while parent is not None:
            if not parent.isExpanded():
                current = parent
            parent = parent.parent()
        if current is not self.currentItem():
            self.blockSignals(True)
            self.setCurrentItem(current)
            self.blockSignals(False)

    @staticmethod
    def _entry(item: QTreeWidgetItem | None) -> OutlineEntry | None:
        return None if item is None else item.data(0, ENTRY_ROLE)

    def _go(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        entry = self._entry(item)
        if entry is not None:
            self.view.go_to_outline(entry)

    def _can_change(self, entry: OutlineEntry | None) -> bool:
        """Whether it is a section of the document's own index."""
        return entry is not None and bool(entry.place) and not (entry.bookmark or entry.group)

    def event(self, event) -> bool:  # noqa: D102
        # Alt+arrows move the section here ("Volver" has Alt+Left everywhere else).
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.modifiers() & Qt.KeyboardModifier.AltModifier
            and event.key() in _STEPS
            and self._can_change(self._entry(self.currentItem()))
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        entry = self._entry(self.currentItem())
        own = self._can_change(entry)
        if entry is not None and (entry.bookmark or own):
            if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                self.remove(entry)
                return
            if event.key() == Qt.Key.Key_F2:
                self.rename(entry)
                return
        if own and event.modifiers() & Qt.KeyboardModifier.AltModifier and event.key() in _STEPS:
            self.step(entry, _STEPS[event.key()])
            return
        super().keyPressEvent(event)

    def _menu(self, position) -> None:
        menu = self.menu_for(self._entry(self.itemAt(position)))
        menu.exec(self.viewport().mapToGlobal(position))

    def menu_for(self, entry: OutlineEntry | None) -> QMenu:
        """What the right button offers on ``entry`` (None: below the last one)."""
        menu = QMenu(self)
        if entry is not None and entry.page >= 0:
            menu.addAction(self.tr("Ir allí"), lambda: self.view.go_to_outline(entry))
        if entry is not None and entry.bookmark:
            menu.addAction(self.tr("Cambiar nombre…"), lambda: self.rename(entry))
            menu.addAction(self.tr("Quitar marcador"), lambda: self.remove(entry))
            return menu
        if not self._can_change(entry):
            menu.addAction(self.tr("Añadir apartado…"), self.add)
            return menu
        *above, index = entry.place
        menu.addAction(
            self.tr("Añadir apartado debajo…"), lambda: self.add((*above, index + 1), entry)
        )
        inside = sum(1 for other in self.view.outline if other.place[:-1] == entry.place)
        menu.addAction(
            self.tr("Añadir apartado dentro…"), lambda: self.add((*entry.place, inside), entry)
        )
        menu.addSeparator()
        menu.addAction(self.tr("Cambiar nombre…"), lambda: self.rename(entry))
        menu.addAction(self.tr("Que lleve a donde estoy ahora"), lambda: self.point_here(entry))
        menu.addSeparator()
        near = outline_orders.places_near(self.view.outline, entry.place)
        for step, text, keys in (
            ("up", self.tr("Subir"), "Alt+Up"),
            ("down", self.tr("Bajar"), "Alt+Down"),
            ("in", self.tr("Meter dentro del anterior"), "Alt+Right"),
            ("out", self.tr("Sacar un nivel"), "Alt+Left"),
        ):
            action = menu.addAction(text, lambda step=step: self.step(entry, step))
            action.setShortcut(QKeySequence(keys))
            action.setEnabled(step in near)
        menu.addSeparator()
        menu.addAction(
            self.tr("Quitar apartado, con los de dentro") if inside else self.tr("Quitar apartado"),
            lambda: self.remove(entry),
        )
        return menu

    # ---- changing the index ---------------------------------------------------

    def add(self, place: tuple[int, ...] | None = None, near: OutlineEntry | None = None) -> None:
        """A new section that leads to where the reader is (or to the words
        selected), at ``place`` or where its page belongs."""
        title, page, top = self.view.section_here()
        if near is not None and title == near.title:
            title = ""  # already there: do not offer the same one again
        title = self.ask_section(
            self.tr("Añadir apartado al índice"),
            self.tr("Título (llevará a la página {0}, donde estás ahora):").format(page + 1),
            title,
        )
        self._wanted = self.view.add_section(title, page, top, place)
        if self._wanted:
            self.said.emit(
                self.tr("Apartado añadido al índice. Arrástralo para cambiarlo de sitio.")
            )

    def point_here(self, entry: OutlineEntry) -> None:
        _title, page, top = self.view.section_here()
        if self.view.point_section(entry, page, top):
            self._wanted = entry.place
            self.said.emit(
                self.tr("«{0}» lleva ahora a la página {1}.").format(entry.title, page + 1)
            )

    def step(self, entry: OutlineEntry, step: str) -> None:
        """Move a section one step: "up", "down", "in" or "out"."""
        target = outline_orders.places_near(self.view.outline, entry.place).get(step)
        if target is not None and self.view.move_section(entry, target):
            self._wanted = target

    def remove(self, entry: OutlineEntry) -> None:
        if entry.bookmark:
            self.view.remove_bookmark(entry)
        elif self.view.remove_section(entry):
            self.said.emit(
                self.tr(
                    "«{0}» ya no está en el índice; sus páginas siguen. Deshacer lo devuelve."
                ).format(entry.title)
            )

    def dropEvent(self, event) -> None:  # noqa: N802
        moved = self._entry(self.currentItem())
        onto = self.itemAt(event.position().toPoint())
        where = self.dropIndicatorPosition()
        event.setDropAction(Qt.DropAction.IgnoreAction)  # the tree is read again after it
        event.accept()
        self.setState(QAbstractItemView.State.NoState)
        self.drop(moved, self._entry(onto), where, onto is not None and onto.isExpanded())

    def drop(
        self,
        moved: OutlineEntry | None,
        onto: OutlineEntry | None,
        where: QAbstractItemView.DropIndicatorPosition,
        opened: bool = False,
    ) -> bool:
        """Leave a section above, below or inside another one (below them all
        without ``onto``). Below one that is ``opened``: the first inside it."""
        position = QAbstractItemView.DropIndicatorPosition
        if not self._can_change(moved):
            return False
        if onto is None or where == position.OnViewport:
            roots = [entry.place for entry in self.view.outline if len(entry.place) == 1]
            target = (roots[-1][0] + 1,)
        elif not onto.place or onto.bookmark or (onto.group and where == position.OnItem):
            return False  # only bookmarks go inside «Mis marcadores»
        elif where == position.OnItem:
            inside = sum(1 for other in self.view.outline if other.place[:-1] == onto.place)
            target = (*onto.place, inside)
        elif where == position.BelowItem and opened and not onto.group:
            target = (*onto.place, 0)
        else:
            target = (*onto.place[:-1], onto.place[-1] + (where == position.BelowItem))
        if target[: len(moved.place)] == moved.place and len(target) > len(moved.place):
            return False  # not inside itself
        target = outline_orders.without(target, moved.place)
        if not self.view.move_section(moved, target):
            return False
        self._wanted = target
        return True

    def rename(self, entry: OutlineEntry) -> None:
        if entry.bookmark:
            title = self.ask_title(entry.title)
            if title:
                self.view.rename_bookmark(entry, title)
            return
        title = self.ask_section(
            self.tr("Cambiar nombre del apartado"), self.tr("Título:"), entry.title
        )
        if title and self.view.rename_section(entry, title):
            self._wanted = entry.place

    def _ask_section_with_dialog(self, window: str, label: str, current: str) -> str:
        title, accepted = QInputDialog.getText(self, window, label, text=current)
        return title if accepted else ""

    def _ask_with_dialog(self, current: str) -> str:
        title, accepted = QInputDialog.getText(
            self, self.tr("Cambiar nombre del marcador"), self.tr("Nombre:"), text=current
        )
        return title if accepted else ""


class SidePanel(QWidget):
    """Thumbnails and outline, one at a time, with two buttons to switch."""

    closed = Signal()
    tab_changed = Signal(object)  # Tab

    def __init__(self, view: PdfView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidePanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.view = view

        self.thumbnails = ThumbnailList(view)
        self.outline = OutlineTree(view)
        self.annotations = AnnotationPanel(view)
        self.measures = MeasurePanel(view)
        self.layers = LayerPanel(view)
        self.no_outline = QLabel(
            self.tr(
                "Este documento no trae índice.\n\n"
                "Puedes moverte con las miniaturas o escribiendo el número de página. "
                "Con Marcador (Ctrl+M) guardas aquí los sitios a los que quieras volver, y con "
                "«Añadir apartado» le haces un índice."
            )
        )
        self.no_outline.setObjectName("panelEmpty")
        self.no_outline.setWordWrap(True)
        self.no_outline.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        self.tab_buttons: dict[Tab, QToolButton] = {}
        group = QButtonGroup(self)
        self._tab_rows = (QHBoxLayout(), QHBoxLayout())
        for row in self._tab_rows:
            row.setSpacing(4)
        names = {
            Tab.THUMBNAILS: self.tr("Miniaturas"),
            Tab.OUTLINE: self.tr("Índice"),
            Tab.ANNOTATIONS: self.tr("Anotaciones"),
            Tab.MEASURES: self.tr("Medidas"),
            Tab.LAYERS: self.tr("Capas"),
        }
        for tab, name in names.items():
            button = QToolButton()
            button.setObjectName("panelTab")
            button.setText(name)
            button.setCheckable(True)
            button.setMinimumHeight(36)
            button.clicked.connect(lambda _checked=False, t=tab: self.set_tab(t))
            group.addButton(button)
            self._tab_rows[0].addWidget(button)
            self.tab_buttons[tab] = button
        self._tab_rows[0].addStretch(1)
        self._tab_rows[1].addStretch(1)
        self._two_rows = False
        self.close_button = QToolButton()
        self.close_button.setObjectName("iconButton")
        self.close_button.setIcon(icons.icon("close", icons.MUTED))
        self.close_button.setIconSize(QSize(18, 18))
        self.close_button.setAccessibleName(self.tr("Cerrar"))
        self.close_button.setToolTip(self.tr("Cerrar el panel (F4)"))
        self.close_button.clicked.connect(self.closed)
        self._tab_rows[0].addWidget(self.close_button)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.thumbnails)
        self.stack.addWidget(self.outline)
        self.stack.addWidget(self.no_outline)
        self.stack.addWidget(self.annotations)
        self.stack.addWidget(self.measures)
        self.stack.addWidget(self.layers)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 0)
        layout.setSpacing(8)
        tabs = QVBoxLayout()
        tabs.setSpacing(2)
        for row in self._tab_rows:
            tabs.addLayout(row)
        layout.addLayout(tabs)
        layout.addWidget(self.stack, 1)
        self.add_section_button = QToolButton()
        self.add_section_button.setObjectName("panelTab")
        self.add_section_button.setText(self.tr("Añadir apartado…"))
        self.add_section_button.setIcon(icons.icon("plus", icons.MUTED))
        self.add_section_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.add_section_button.setMinimumHeight(36)
        self.add_section_button.setToolTip(
            self.tr(
                "Un apartado nuevo que lleva a donde estás leyendo; si seleccionas antes un "
                "título, lo usa"
            )
        )
        self.add_section_button.clicked.connect(lambda _checked=False: self.outline.add())
        layout.addWidget(self.add_section_button)

        self._tab = Tab.THUMBNAILS
        view.outline_changed.connect(lambda: self._outline_changed())
        view.markup_tool_changed.connect(lambda _tool: self._show_measures_tab())
        view.annotations_listed.connect(lambda _entries: self._show_measures_tab())
        view.notes_changed.connect(lambda _page: self._show_measures_tab())
        view.layers_changed.connect(self._layers_changed)
        self._layers_changed()
        self.set_tab(Tab.THUMBNAILS)

    @property
    def tab(self) -> Tab:
        return self._tab

    def set_tab(self, tab: Tab) -> None:
        changed = tab is not self._tab
        self._tab = tab
        self.tab_buttons[tab].setChecked(True)
        if tab is Tab.THUMBNAILS:
            self.stack.setCurrentWidget(self.thumbnails)
        elif tab is Tab.ANNOTATIONS:
            self.stack.setCurrentWidget(self.annotations)
        elif tab is Tab.MEASURES:
            self.stack.setCurrentWidget(self.measures)
        elif tab is Tab.LAYERS:
            self.stack.setCurrentWidget(self.layers)
        else:
            has_outline = self.outline.topLevelItemCount() > 0
            self.stack.setCurrentWidget(self.outline if has_outline else self.no_outline)
        self.add_section_button.setVisible(tab is Tab.OUTLINE and self.view.page_count > 0)
        self._show_measures_tab()
        if changed:
            self.tab_changed.emit(tab)

    def _show_measures_tab(self) -> None:
        """«Medidas» is only among the tabs when there is something measured, or
        while measuring: most documents have nothing to measure."""
        self.tab_buttons[Tab.MEASURES].setVisible(
            self._tab is Tab.MEASURES
            or self.view.markup_tool == MEASURE_TOOL
            or bool(self.measures.entries)
            or self.view.measures_seen()
        )
        self._share_out_tabs()

    def _share_out_tabs(self) -> None:
        """All the tabs in one row or, when their names do not fit, in two."""
        shown = [button for button in self.tab_buttons.values() if not button.isHidden()]
        needed = sum(button.sizeHint().width() + 4 for button in shown)
        needed += self.close_button.sizeHint().width() + 16  # the margins of the panel
        two_rows = len(shown) > 3 and needed > self.width()
        if two_rows == self._two_rows:
            return
        self._two_rows = two_rows
        for place, tab in enumerate((Tab.ANNOTATIONS, Tab.MEASURES, Tab.LAYERS)):
            button = self.tab_buttons[tab]
            self._tab_rows[0 if two_rows else 1].removeWidget(button)
            if two_rows:
                self._tab_rows[1].insertWidget(place, button)
            else:
                self._tab_rows[0].insertWidget(2 + place, button)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt name)
        super().resizeEvent(event)
        self._share_out_tabs()

    def document_changed(self) -> None:
        """The view shows another document: start again."""
        self.thumbnails.rebuild()
        self._outline_changed(fresh=True)
        self.annotations.document_changed()
        self.measures.document_changed()
        self._show_measures_tab()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt name)
        super().showEvent(event)
        self._fit_tabs()

    def _fit_tabs(self) -> None:
        """No name cut short: those that do not fit go in a second row."""
        for button in self.tab_buttons.values():
            button.ensurePolished()  # as wide as with its own letter
            button.setMinimumWidth(button.sizeHint().width())
        self._share_out_tabs()

    def _layers_changed(self) -> None:
        """«Capas» is there only for the documents with layers."""
        some = bool(self.view.layers)
        self.tab_buttons[Tab.LAYERS].setVisible(some)
        self._fit_tabs()
        if not some and self._tab is Tab.LAYERS:
            self.set_tab(Tab.THUMBNAILS)

    def _outline_changed(self, fresh: bool = False) -> None:
        self.outline.rebuild(self.view.outline, fresh)
        self.set_tab(self._tab)
