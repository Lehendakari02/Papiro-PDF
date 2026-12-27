"""Writing in a box of a form, on the page itself.

The editor sits exactly over the field, and what is written looks as it will:
the same kind of letter, size, colour and side, and a letter in each cell when
the box has cells (``CellsBox``). Intro (or leaving the box) keeps what was
written, Tab keeps it and goes on to the next field, Mayús+Tab to the one
before, and Esc leaves it as it was.
In a box of several lines Intro starts a new line and Ctrl+Intro keeps it.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QPalette
from PySide6.QtWidgets import (
    QCompleter,
    QFrame,
    QLineEdit,
    QPlainTextEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.core.forms import COMBO, FormField
from app.ui import spelling as spell_marks
from app.ui.text_editor import SCREEN_FAMILIES, on_paper

SMALLEST_LETTER_PX = 9
MULTILINE_LETTER = 12.0  # what the engine takes when the form gives no size
QT_SIDE_MARGIN = 2  # what a QLineEdit always leaves at each side


class CellsBox(QLineEdit):
    """A line where each letter has its cell (a DNI, a postcode, a bank account)."""

    def __init__(self, text: str, cells: int) -> None:
        super().__init__(text)
        self._cells = cells
        self._from = 0  # where the selection with the mouse starts

    def cell_at(self, position: QPoint) -> int:
        """The place between letters closest to a point."""
        return max(0, min(len(self.text()), round(position.x() * self._cells / self.width())))

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._from = self.cell_at(event.position().toPoint())
        self.setCursorPosition(self._from)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.buttons() & Qt.MouseButton.LeftButton:
            here = self.cell_at(event.position().toPoint())
            self.setSelection(self._from, here - self._from)

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        colours, wide = self.palette(), self.width() / self._cells
        painter.fillRect(self.rect(), colours.color(QPalette.ColorRole.Base))
        line = QPalette(colours).color(QPalette.ColorRole.Text)
        start, length = self.selectionStart(), len(self.selectedText())
        painter.setFont(self.font())
        for i in range(self._cells):
            cell = QRectF(i * wide, 0, wide, self.height())
            if i:
                line.setAlphaF(0.35)
                painter.fillRect(QRectF(cell.left(), 0, 1, self.height()), line)
            if i >= len(self.text()):
                continue
            taken = start <= i < start + length
            if taken:
                painter.fillRect(cell, colours.color(QPalette.ColorRole.Highlight))
            role = QPalette.ColorRole.HighlightedText if taken else QPalette.ColorRole.Text
            painter.setPen(colours.color(role))
            painter.drawText(cell, Qt.AlignmentFlag.AlignCenter, self.text()[i])
        if self.hasFocus() and not length:
            line.setAlphaF(1.0)
            at = min(self.cursorPosition() * wide + 1, self.width() - 2)
            painter.fillRect(QRectF(at, self.height() * 0.15, 1.5, self.height() * 0.7), line)


class FieldEditor(QFrame):
    """``finished(text, step)``: kept (step 0, or +1/-1 to go on with Tab);
    ``cancelled``: Esc."""

    finished = Signal(str, int)
    cancelled = Signal()

    def __init__(self, field: FormField, parent: QWidget) -> None:
        super().__init__(parent)
        self.field = field
        self.setObjectName("fieldEditor")
        self._done = False
        self._scale = 1.0
        self._look = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if field.multiline:
            self.box: QLineEdit | QPlainTextEdit = QPlainTextEdit(field.value)
            self.box.setFrameShape(QFrame.Shape.NoFrame)
            self.box.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
            self.box.setTabChangesFocus(True)
        else:
            cells = field.max_length if field.comb else 0
            self.box = CellsBox(field.value, cells) if cells else QLineEdit(field.value)
            self.box.setFrame(False)
            if field.max_length:
                self.box.setMaxLength(field.max_length)
            if field.password:
                self.box.setEchoMode(QLineEdit.EchoMode.Password)
            if field.kind == COMBO and field.choices:
                completer = QCompleter(list(field.choices), self.box)
                completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                completer.setFilterMode(Qt.MatchFlag.MatchContains)
                self.box.setCompleter(completer)
            side = (
                Qt.AlignmentFlag.AlignLeft,
                Qt.AlignmentFlag.AlignHCenter,
                Qt.AlignmentFlag.AlignRight,
            )[field.align]
            self.box.setAlignment(side | Qt.AlignmentFlag.AlignVCenter)
            if not field.font_size:
                self.box.textChanged.connect(lambda _text: self._dress())
        self.box.setAccessibleName(field.title)
        self.box.setToolTip(field.title)
        self.box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.box.installEventFilter(self)
        self.spelling = spell_marks.attach(self.box) if field.kind != COMBO else None
        layout.addWidget(self.box)

    @property
    def text(self) -> str:
        text = self.box.toPlainText() if isinstance(self.box, QPlainTextEdit) else self.box.text()
        if self.field.max_length:
            text = text[: self.field.max_length]
        return text

    def put(self, where: QRect, scale: float) -> None:
        """Over the field (``where`` in the window), ``scale`` pixels to a point."""
        self.setGeometry(where)
        self._scale = scale
        self._dress()

    def letter_size(self) -> float:
        """The size (in points) the engine will give to the letters: the one of
        the form or, if it gives none, what fits the box."""
        field = self.field
        if field.font_size:
            return field.font_size
        if field.multiline:
            return MULTILINE_LETTER
        room = self.height() / self._scale - (0 if field.comb else 4 * field.border)
        if not field.comb and self.text:
            font = QFont()
            font.setFamilies(SCREEN_FAMILIES[field.font])
            font.setPixelSize(100)
            wide = QFontMetricsF(font).horizontalAdvance(self.text) / 100
            room = min(room, (self.width() / self._scale - 4 * field.border) / max(wide, 0.01))
        return max(room, 1.0)

    def _dress(self) -> None:
        """The box as the page will show it (again as one writes: a text that
        no longer fits gets smaller)."""
        field = self.field
        letters = max(SMALLEST_LETTER_PX, round(self.letter_size() * self._scale))
        families = ", ".join(f'"{name}"' for name in SCREEN_FAMILIES[field.font])
        look = (
            "border: none; border-radius: 0; padding: 0;"
            f" background: {on_paper((1.0, 1.0, 1.0)).name()}; color: {on_paper(field.ink).name()};"
            f" font-family: {families}; font-size: {letters}px;"
        )
        if look != self._look:
            self._look = look
            # By its name: the menu of the box is left as every other menu.
            kind = "QPlainTextEdit" if field.multiline else "QLineEdit"
            self.box.setStyleSheet(f"{kind} {{ {look} }}")
        edge = 2 * field.border * self._scale
        if isinstance(self.box, QPlainTextEdit):
            if self.box.document().documentMargin() != edge:
                self.box.document().setDocumentMargin(edge)
        else:
            side = max(0, round(edge) - QT_SIDE_MARGIN)
            self.box.setTextMargins(side, 0, side, 0)

    def start(self, at: QPoint | None = None) -> None:
        """Begin to write: where the click was (``at``, on the box) or, coming
        with the keyboard, with everything selected, to write over it."""
        self.show()
        self.raise_()
        self.box.setFocus(Qt.FocusReason.OtherFocusReason)
        if isinstance(self.box, QPlainTextEdit):
            if at is None:
                self.box.moveCursor(self.box.textCursor().MoveOperation.End)
            else:
                self.box.setTextCursor(self.box.cursorForPosition(at))
            return
        if at is None or self.field.kind == COMBO:
            self.box.selectAll()
        elif isinstance(self.box, CellsBox):
            self.box.setCursorPosition(self.box.cell_at(at))
        else:
            self.box.setCursorPosition(self.box.cursorPositionAt(at))
        self.show_choices()

    def show_choices(self) -> bool:
        """The whole list of a drop-down where one can also write. False: it
        is not one."""
        completer = self.box.completer() if isinstance(self.box, QLineEdit) else None
        if completer is None:
            return False
        completer.setCompletionPrefix("")
        completer.complete()
        return True

    def finish(self, step: int = 0) -> None:
        """Keep what was written (once)."""
        if self._done:
            return
        self._done = True
        self.finished.emit(self.text, step)

    def cancel(self) -> None:
        if self._done:
            return
        self._done = True
        self.cancelled.emit()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if watched is self.box:
            if event.type() == QEvent.Type.KeyPress:
                key, modifiers = event.key(), event.modifiers()
                if key == Qt.Key.Key_Escape:
                    popup = self.box.completer() if isinstance(self.box, QLineEdit) else None
                    if popup is not None and popup.popup().isVisible():
                        return False
                    self.cancel()
                    return True
                if key == Qt.Key.Key_Down and self.show_choices():
                    return True
                if key == Qt.Key.Key_Tab:
                    self.finish(+1)
                    return True
                if key == Qt.Key.Key_Backtab:
                    self.finish(-1)
                    return True
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    multiline = isinstance(self.box, QPlainTextEdit)
                    if not multiline or modifiers & Qt.KeyboardModifier.ControlModifier:
                        self.finish(0)
                        return True
            elif event.type() == QEvent.Type.FocusOut:
                reason = event.reason()
                if reason != Qt.FocusReason.PopupFocusReason:  # the list of choices
                    self.finish(0)  # a click elsewhere keeps it
        return super().eventFilter(watched, event)
