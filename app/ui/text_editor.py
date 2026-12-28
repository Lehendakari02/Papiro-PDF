"""Writing text straight on the page, where it will stay.

A click with the text tool puts the caret on the page itself: what is typed is
seen in its place, with its letter, size and colour, over whatever the page
has there. A small bar next to it changes the size, the weight and the colour,
and the right edge of the frame can be dragged to make the text narrower or
wider (its lines are then cut to fit). Intro starts another line; Ctrl+Intro
or a click outside keeps the text; Esc leaves everything as it was.
"""

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QKeySequence,
    QPainter,
    QPen,
    QRegion,
    QShortcut,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QTextOption,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from app.core import notes, symbols
from app.core.commands import (
    DEFAULT_COLORS,
    HIGHLIGHT,
    MARKUP_KINDS,
    SQUIGGLY,
    STRIKEOUT,
    UNDERLINE,
)
from app.core.marker_styles import QUICK_COLORS, TEXT_SIZES, clamp_size, same_color
from app.core.notes import MONO, SANS, SERIF
from app.ui import spelling as spell_marks
from app.ui import theme

Color = tuple[float, float, float]

# The fonts of the text, as the screen has them. The first of each list has
# the same widths as the one of the PDF, so the lines break in the same places.
SCREEN_FAMILIES = {
    SANS: ["Arial", "Liberation Sans", "Helvetica", "sans-serif"],
    SERIF: ["Times New Roman", "Liberation Serif", "Times", "serif"],
    MONO: ["Courier New", "Liberation Mono", "Courier", "monospace"],
}
# The engine writes the first line this far below the top of the box, and the
# next ones this far apart (both, of the size of the letter).
FIRST_BASELINE = 0.8
LINE_STEP = 1.2
INSET = 5  # between the frame and the text, on the screen
GRIP_WIDTH = 10
MOVER_SIZE = 20  # the handle that moves the text, on its left
BAR_GAP = 6
MIN_SHOWN_WIDTH = 60  # of an empty text, so that there is somewhere to see the caret
# The colours to write with that are one click away: black, blue, red, green.
INKS: tuple[Color, ...] = (QUICK_COLORS[9], QUICK_COLORS[7], QUICK_COLORS[6], QUICK_COLORS[8])
# Where the letters being written keep the colour of each kind of mark.
MARK_PROPERTIES = {
    HIGHLIGHT: QTextFormat.Property.UserProperty + 1,
    UNDERLINE: QTextFormat.Property.UserProperty + 2,
    STRIKEOUT: QTextFormat.Property.UserProperty + 3,
    SQUIGGLY: QTextFormat.Property.UserProperty + 4,
}


def on_paper(color: Color) -> QColor:
    """A colour of the page as the screen shows it with the tone chosen for reading."""
    tone = theme.paper()
    if tone is theme.Paper.WHITE:
        return QColor.fromRgbF(*color)
    if tone is theme.Paper.SEPIA:
        sepia = QColor(theme.SEPIA_TONE).getRgbF()
        return QColor.fromRgbF(*(part * sepia[i] for i, part in enumerate(color)))
    paper = QColor(theme.NIGHT_PAPER).getRgbF()
    ink = QColor(theme.NIGHT_INK).getRgbF()
    return QColor.fromRgbF(*((1 - part * (1 - paper[i])) * ink[i] for i, part in enumerate(color)))


_font_loaded = False


def load_symbol_font() -> None:
    """Let the screen use the font of the symbols (once)."""
    global _font_loaded
    if not _font_loaded:
        _font_loaded = True
        for bold in (False, True):
            QFontDatabase.addApplicationFont(str(symbols.font_file(bold)))


class _Grip(QWidget):
    """The right edge of the frame: dragged, it changes how wide the text is."""

    dragged = Signal(int)  # how far from where it was taken, in screen units
    released = Signal()
    reset = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setToolTip(
            self.tr("Arrastra para estrechar o ensanchar el texto. Doble clic: ancho automático.")
        )
        self._from: int | None = None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._from = round(event.globalPosition().x())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._from is not None:
            self.dragged.emit(round(event.globalPosition().x()) - self._from)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._from is not None:
            self._from = None
            self.released.emit()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self._from = None
        self.reset.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QPainter

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.colours().accent))
        side = 8
        painter.drawRoundedRect(
            (self.width() - side) // 2, (self.height() - side) // 2, side, side, 2, 2
        )


class _Mover(QWidget):
    """The handle on the top left corner of the frame: dragged, the text moves."""

    dragged = Signal(QPoint)  # how far it went since the last time, in screen units
    released = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setToolTip(self.tr("Arrastra para mover el texto"))
        self.setAccessibleName(self.tr("Mover el texto"))
        self._last: QPoint | None = None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._last = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._last is not None:
            now = event.globalPosition().toPoint()
            self.dragged.emit(now - self._last)
            self._last = now

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._last is not None:
            self._last = None
            self.released.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = QColor(theme.colours().accent)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 4, 4)
        # Four little arrows: "it moves every way".
        painter.setPen(QPen(QColor("white"), 1.6))
        middle = self.rect().center()
        reach = self.width() // 2 - 4
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            tip = middle + QPoint(dx * reach, dy * reach)
            painter.drawLine(middle, tip)
            side = QPoint(dy * 2, dx * 2)
            back = tip - QPoint(dx * 3, dy * 3)
            painter.drawLine(tip, back + side)
            painter.drawLine(tip, back - side)


class _Edit(QTextEdit):
    """Where the text is typed, always with the letter it will have on the page."""

    shown_font: QFont | None = None
    window_under: QWidget | None = None  # who gets the wheel
    paint_more = None  # called with the painter after the text is drawn

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.paint_more is not None:
            painter = QPainter(self.viewport())
            self.paint_more(painter)
            painter.end()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        # The style of the program gives every widget its own letter: not this one.
        if event.type() == QEvent.Type.FontChange and self.shown_font is not None:
            self.document().setDefaultFont(self.shown_font)

    def wheelEvent(self, event) -> None:  # noqa: N802
        # The wheel is for the page underneath (the editor lives on its viewport).
        page = self.window_under
        if page is not None:
            QApplication.sendEvent(page, event)
        event.accept()


class TextEditor(QWidget):
    """Write, change or remove one text of the page, in its place.

    ``saved`` carries the text to keep (its look is in ``font``, ``size``,
    ``color``, ``bold``, ``italic`` and ``width``); ``removed`` asks to take it away;
    ``closed`` comes whenever the editor goes, whatever the reason;
    ``style_chosen`` tells what was changed with the bar.
    """

    saved = Signal(str)
    removed = Signal()
    moved = Signal(float, float)  # dragged by its handle, by so many points of the page
    closed = Signal()
    arranged = Signal()  # what is written takes another room, or another place
    style_chosen = Signal(dict)

    kind = notes.TEXT_BOX
    editable = True
    line_step = LINE_STEP  # between the lines, of the size of the letter

    def __init__(
        self,
        text: str = "",
        existing: bool = False,
        font: str = SANS,
        size: float = notes.TEXT_SIZE,
        color: Color = notes.TEXT_COLOR,
        bold: bool = False,
        italic: bool = False,
        width: float = 0.0,
        parent: QWidget | None = None,
        typed_arrows: bool = True,
        marks: tuple = (),
        mark_colors: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.typed_arrows = typed_arrows
        # The colours of the marker, the underline and the strike, as their tools have them.
        self.mark_colors = {kind: DEFAULT_COLORS[kind] for kind in MARKUP_KINDS} | {
            kind: tuple(color) for kind, color in (mark_colors or {}).items() if color
        }
        self.mark_colors[SQUIGGLY] = self.mark_colors[UNDERLINE]  # the same tool, wavy
        self._changing_text = False
        self._one_typed = False
        load_symbol_font()
        self.existing = existing
        self.font_name = font
        self.size = float(size)
        self.color = tuple(color)
        self.bold = bool(bold)
        self.italic = bool(italic)
        self.width_chosen = notes.clamp_box_width(width)  # in points; 0: as wide as the text
        self._original = (
            text,
            font,
            self.size,
            self.color,
            self.bold,
            self.italic,
            self.width_chosen,
            notes.tidy_marks(marks, len(text.strip())),
        )
        self._done = False
        self._zoom = 1.0  # screen units per point of the page
        self._room = notes.MAX_BOX_WIDTH  # points up to the right edge of the page
        self._origin = QPoint(0, 0)  # where the box starts, in the parent
        self._drag_width = 0.0
        # An existing text covers its old look on the page until the page is
        # drawn without it.
        self._covering = existing
        self._shift = (0.0, 0.0)  # how far it was moved by its handle, in points

        self.box = QFrame(self)
        self.box.setObjectName("textEditorBox")
        self.edit = _Edit(self.box)
        self.edit.setAcceptRichText(False)
        self.edit.window_under = parent
        self.edit.setObjectName("textEditorEdit")
        self.edit.setFrameShape(QFrame.Shape.NoFrame)
        self.edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.edit.setWordWrapMode(QTextOption.WrapMode.WordWrap)
        self.edit.setTabChangesFocus(True)
        self.edit.document().setDocumentMargin(0)
        self.edit.viewport().setAutoFillBackground(False)
        self.edit.setAccessibleName(self.tr("Texto") if existing else self.tr("Texto nuevo"))
        self.edit.setAccessibleDescription(
            self.tr("Intro: otra línea. Ctrl+Intro: dejar el texto. Esc: cancelar.")
        )
        self.edit.setPlainText(text)
        self._show_marks(marks, len(text) - len(text.lstrip()))
        self.edit.document().contentsChange.connect(self._text_changed)
        self.spelling = spell_marks.attach(self.edit)
        self.edit.textChanged.connect(self._typed)
        self.edit.textChanged.connect(self._arrange)

        self.grip = _Grip(self)
        self.grip.dragged.connect(self._grip_dragged)
        self.grip.released.connect(self._grip_released)
        self.grip.reset.connect(lambda: self.set_width(0.0))
        self.mover = _Mover(self)
        self.mover.dragged.connect(self._mover_dragged)
        self.mover.released.connect(self.edit.setFocus)

        self.bar = QFrame(self)
        self.bar.setObjectName("textEditorBar")
        self.bar_rows = QVBoxLayout(self.bar)
        self.bar_rows.setContentsMargins(6, 4, 6, 4)
        self.bar_rows.setSpacing(4)
        self.bar_row = row = QHBoxLayout()
        row.setSpacing(4)
        self.bar_rows.addLayout(row)
        # Bigger on the left, smaller on the right (as Julen reads them).
        self.bigger_button = self._button("A+", self.tr("Letra más grande"), self.bigger)
        row.addWidget(self.bigger_button)
        self.size_label = QLabel()
        self.size_label.setObjectName("textEditorSize")
        self.size_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.size_label.setMinimumWidth(26)
        row.addWidget(self.size_label)
        self.smaller_button = self._button("A−", self.tr("Letra más pequeña"), self.smaller)
        row.addWidget(self.smaller_button)
        self.bold_button = self._button("N", self.tr("Negrita (Ctrl+B)"), self.set_bold)
        self.bold_button.setCheckable(True)
        self.bold_button.setObjectName("textEditorBold")
        row.addWidget(self.bold_button)
        self.italic_button = self._button("I", self.tr("Cursiva (Ctrl+I)"), self.set_italic)
        self.italic_button.setCheckable(True)
        self.italic_button.setObjectName("textEditorItalic")
        row.addWidget(self.italic_button)
        self.mark_buttons: dict[str, QToolButton] = {}
        for kind, label, tip in (
            (HIGHLIGHT, "ab", self.tr("Resaltar lo seleccionado")),
            (UNDERLINE, "S", self.tr("Subrayar lo seleccionado")),
            (SQUIGGLY, "S", self.tr("Subrayado ondulado en lo seleccionado")),
            (STRIKEOUT, "T", self.tr("Tachar lo seleccionado")),
        ):
            button = self._button(label, tip, lambda _c=False, k=kind: self.toggle_mark(k))
            button.setObjectName(f"textEditorMark{kind.capitalize()}")
            self._style_mark_button(button, kind)
            row.addWidget(button)
            self.mark_buttons[kind] = button
        row.addSpacing(4)
        self.ink_buttons: list[QToolButton] = []
        names = (self.tr("Negro"), self.tr("Azul"), self.tr("Rojo"), self.tr("Verde"))
        for ink, name in zip(INKS, names, strict=True):
            button = self._button("", name, lambda _checked=False, c=ink: self.set_color(c))
            button.setCheckable(True)
            tone = QColor.fromRgbF(*ink).name()
            button.setStyleSheet(
                f"QToolButton {{ background: {tone}; border: 3px solid {theme.colours().surface};"
                " min-width: 18px; max-width: 18px; min-height: 18px; max-height: 18px;"
                " border-radius: 12px; padding: 0; }"
                f"QToolButton:checked {{ border: 3px solid {theme.colours().accent}; }}"
            )
            row.addWidget(button)
            self.ink_buttons.append(button)
        self.symbols_button = self._button("→ ✓", self.tr("Flechas y símbolos"), None)
        self.symbols_button.setObjectName("textEditorSymbols")
        self.symbols_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.symbols_menu = self._symbols_menu()
        self.symbols_button.setMenu(self.symbols_menu)
        row.addWidget(self.symbols_button)
        row.addSpacing(4)
        self.remove_button = QPushButton(self.tr("Borrar"))
        self.remove_button.setToolTip(self.tr("Quitar el texto de la página"))
        self.remove_button.setVisible(existing)
        self.remove_button.clicked.connect(self.remove)
        row.addWidget(self.remove_button)
        self.save_button = QPushButton(self.tr("Hecho"))
        self.save_button.setToolTip(self.tr("Dejar el texto en la página (Ctrl+Intro)"))
        self.save_button.clicked.connect(self.save)
        row.addWidget(self.save_button)

        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            self._shortcut(keys, self.save)
        # As in Acrobat, Word or PowerPoint: Esc ends the writing, and what was
        # written stays (Deshacer takes it away). It used to be lost.
        self.escaped = False  # left with Esc: the box stays picked
        self._shortcut("Esc", self._escape)
        self._shortcut("Ctrl+B", lambda: self.set_bold(not self.bold))
        self._shortcut("Ctrl+I", lambda: self.set_italic(not self.italic))
        self._show_style()

    def _button(self, text: str, tip: str, action) -> QToolButton:
        button = QToolButton(self.bar)
        button.setText(text)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        if action is not None:
            button.clicked.connect(action)
        return button

    def _style_mark_button(self, button: QToolButton, kind: str) -> None:
        tone = QColor.fromRgbF(*self.mark_colors[kind]).name()
        if kind == HIGHLIGHT:
            look = f"background: {tone}; color: black; padding: 0 4px;"
        elif kind == UNDERLINE:
            look = f"text-decoration: underline; color: {tone};"
        elif kind == SQUIGGLY:
            look = f"color: {tone};"
            button.setText("S\u0330")  # an S with a wave under it
        else:
            look = f"text-decoration: line-through; color: {tone};"
        button.setStyleSheet(f"QToolButton {{ {look} font-weight: bold; }}")

    # ---- marks on one's own text ------------------------------------------------

    def _mark_format(self, kind: str, color: Color | None) -> QTextCharFormat:
        """How a kind of mark looks while writing (``color`` None: without it)."""
        look = QTextCharFormat()
        if color is None:
            look.setProperty(MARK_PROPERTIES[kind], None)
            if kind == HIGHLIGHT:
                look.setBackground(Qt.BrushStyle.NoBrush)
            elif kind in (UNDERLINE, SQUIGGLY):
                look.setUnderlineStyle(QTextCharFormat.UnderlineStyle.NoUnderline)
            else:
                look.setFontStrikeOut(False)
            return look
        tone = QColor.fromRgbF(*color)
        look.setProperty(MARK_PROPERTIES[kind], tone)
        if kind == HIGHLIGHT:
            look.setBackground(tone)
        elif kind == UNDERLINE:
            look.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
            look.setUnderlineColor(tone)
        elif kind == SQUIGGLY:
            look.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            look.setUnderlineColor(tone)
        else:
            look.setFontStrikeOut(True)
        return look

    def _show_marks(self, marks, lead: int = 0) -> None:
        """Show marks (on the text without the spaces before it) as formats."""
        length = len(self.edit.toPlainText())
        for mark in marks:
            start, end = mark.start + lead, min(mark.end + lead, length)
            if start >= end:
                continue
            cursor = QTextCursor(self.edit.document())
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(self._mark_format(mark.kind, mark.color))

    @property
    def marks(self) -> tuple:
        """The marks of the text as it is kept (without the spaces around it)."""
        raw = self.edit.toPlainText()
        lead = len(raw) - len(raw.lstrip())
        found = []
        block = self.edit.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                piece = it.fragment()
                look = piece.charFormat()
                for kind, key in MARK_PROPERTIES.items():
                    tone = look.property(key)
                    if isinstance(tone, QColor) and tone.isValid():
                        color = (
                            round(tone.redF(), 4),
                            round(tone.greenF(), 4),
                            round(tone.blueF(), 4),
                        )
                        start = piece.position() - lead
                        found.append(notes.BoxMark(start, start + piece.length(), kind, color))
                it += 1
            block = block.next()
        written = raw[lead:]
        joined: list = []
        for mark in sorted(found, key=lambda m: (m.kind, m.start)):
            last = joined[-1] if joined else None
            touching = (
                last is not None
                and (
                    last.end >= mark.start
                    # also across the end of a line
                    or (last.end == mark.start - 1 and written[last.end : last.end + 1] == "\n")
                )
            )
            if touching and last.kind == mark.kind and last.color == mark.color:
                end = max(last.end, mark.end)
                joined[-1] = notes.BoxMark(last.start, end, mark.kind, mark.color)
            else:
                joined.append(mark)
        return notes.tidy_marks(joined, len(raw.strip()))

    def toggle_mark(self, kind: str) -> None:
        """Mark the selection (or the word at the caret) with ``kind``; if it all
        has it already, take it away."""
        cursor = self.edit.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        if not cursor.hasSelection():
            self.edit.setFocus()
            return
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        has_all = True
        probe = QTextCursor(self.edit.document())
        for place in range(start, end):
            probe.setPosition(place + 1)  # the format of the letter before
            if self.edit.toPlainText()[place].isspace():
                continue
            tone = probe.charFormat().property(MARK_PROPERTIES[kind])
            if not (isinstance(tone, QColor) and tone.isValid()):
                has_all = False
                break
        color = None if has_all else self.mark_colors[kind]
        cursor.mergeCharFormat(self._mark_format(kind, color))
        self.edit.setFocus()

    def _symbols_menu(self) -> QMenu:
        """Every arrow and symbol, by groups: a click writes it where the caret is."""
        menu = QMenu(self)
        menu.setObjectName("textEditorSymbolsMenu")
        names = {
            "arrows": self.tr("Flechas"),
            "marks": self.tr("Marcas"),
            "bullets": self.tr("Puntos y figuras"),
            "numbers": self.tr("Números"),
            "maths": self.tr("Matemáticas"),
            "greek": self.tr("Letras griegas"),
        }
        holder = QWidget(menu)
        grid = QGridLayout(holder)
        grid.setContentsMargins(8, 6, 8, 8)
        grid.setSpacing(2)
        across = 12
        line = 0
        self.symbol_buttons: dict[str, QToolButton] = {}
        look = QFont()
        look.setFamilies([symbols.FONT_FAMILY])
        look.setPixelSize(18)
        for group, members in symbols.GROUPS:
            title = QLabel(names[group])
            title.setObjectName("textEditorSymbolsTitle")
            grid.addWidget(title, line, 0, 1, across)
            line += 1
            for index, symbol in enumerate(members):
                button = QToolButton(holder)
                button.setText(symbol)
                button.setFont(look)
                button.setAutoRaise(True)
                button.setFixedSize(28, 28)
                button.setAccessibleName(self.tr("Símbolo {0}").format(symbol))
                button.clicked.connect(lambda _checked=False, s=symbol: self.insert_symbol(s))
                grid.addWidget(button, line + index // across, index % across)
                self.symbol_buttons[symbol] = button
            line += (len(members) - 1) // across + 1
        if self.typed_arrows:
            hint = QLabel(self.tr("Truco: escribe -> o => y sale la flecha."))
            hint.setObjectName("textEditorSymbolsTitle")
            grid.addWidget(hint, line, 0, 1, across)
        action = QWidgetAction(menu)
        action.setDefaultWidget(holder)
        menu.addAction(action)
        return menu

    def insert_symbol(self, symbol: str) -> None:
        self.symbols_menu.close()
        self.edit.insertPlainText(symbol)
        self.edit.setFocus()

    def _text_changed(self, _place: int, removed: int, added: int) -> None:
        self._one_typed = added == 1 and removed == 0

    def _typed(self) -> None:
        """Keys that make an arrow ("->") turn into it as they are typed."""
        if not self.typed_arrows or self._changing_text or not self._one_typed:
            return  # only what the hand types: not a paste, not an undo
        cursor = self.edit.textCursor()
        if cursor.hasSelection():
            return
        before = cursor.block().text()[: cursor.positionInBlock()]
        found = symbols.typed_at(before)
        if found is None:
            return
        count, symbol = found
        keep = 1 if before and before[-1] not in "<>-=" else 0
        self._changing_text = True
        cursor.movePosition(cursor.MoveOperation.Left, cursor.MoveMode.MoveAnchor, keep)
        cursor.movePosition(cursor.MoveOperation.Left, cursor.MoveMode.KeepAnchor, count)
        cursor.insertText(symbol)
        cursor.movePosition(cursor.MoveOperation.Right, cursor.MoveMode.MoveAnchor, keep)
        self.edit.setTextCursor(cursor)
        self._changing_text = False

    def _shortcut(self, keys: str, action) -> None:
        shortcut = QShortcut(QKeySequence(keys), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(action)

    # ---- the look ------------------------------------------------------------

    def set_size(self, size: float) -> None:
        self._restyle(size=clamp_size(size))

    def smaller(self) -> None:
        below = [step for step in TEXT_SIZES if step < self.size - 0.01]
        self.set_size(below[-1] if below else self.size)

    def bigger(self) -> None:
        above = [step for step in TEXT_SIZES if step > self.size + 0.01]
        self.set_size(above[0] if above else self.size)

    def set_bold(self, bold: bool) -> None:
        self._restyle(bold=bool(bold))

    def set_italic(self, italic: bool) -> None:
        self._restyle(italic=bool(italic))

    def set_color(self, color: Color) -> None:
        self._restyle(color=tuple(color))

    def _restyle(self, **changes) -> None:
        """A change made with the bar or the keys: shown, and told."""
        told = self.give_style(**changes)
        self.edit.setFocus()
        if told:
            self.style_chosen.emit(told)

    def give_style(self, font=None, size=None, color=None, bold=None, italic=None) -> dict:
        """Take another look (only what is given). Returns what really changed."""
        changed: dict = {}
        if font is not None and font in SCREEN_FAMILIES and font != self.font_name:
            self.font_name = changed["font"] = font
        if size is not None and abs(float(size) - self.size) > 0.01:
            self.size = changed["size"] = float(size)
        if color is not None and not same_color(tuple(color), self.color):
            self.color = changed["color"] = tuple(color)
        if bold is not None and bool(bold) != self.bold:
            self.bold = changed["bold"] = bool(bold)
        if italic is not None and bool(italic) != self.italic:
            self.italic = changed["italic"] = bool(italic)
        if changed:
            self._show_style()
        return changed

    def set_width(self, width: float) -> None:
        """How wide the text is, in points of the page; 0: as wide as its lines."""
        self.width_chosen = notes.clamp_box_width(width)
        self._arrange()
        self.edit.setFocus()

    def _show_style(self) -> None:
        number = int(self.size) if float(self.size).is_integer() else round(self.size, 1)
        self.size_label.setText(str(number))
        self.size_label.setToolTip(self.tr("Tamaño de la letra: {0}").format(number))
        self.bold_button.setChecked(self.bold)
        self.italic_button.setChecked(self.italic)
        for ink, button in zip(INKS, self.ink_buttons, strict=True):
            button.setChecked(same_color(ink, self.color))
        self.smaller_button.setEnabled(self.size > TEXT_SIZES[0])
        self.bigger_button.setEnabled(self.size < TEXT_SIZES[-1])
        tone = on_paper(self.color)
        accent = theme.colours().accent
        paper = self._paper()
        self.box.setStyleSheet(
            f"QFrame#textEditorBox {{ background: {paper}; border: 1px dashed {accent}; }}"
            f"QTextEdit#textEditorEdit {{ background: transparent; color: {tone.name()}; }}"
        )
        self._arrange()

    def _paper(self) -> str:
        """What is seen behind the letters."""
        return on_paper((1.0, 1.0, 1.0)).name() if self._covering else "transparent"

    def set_covering(self, covering: bool) -> None:
        """Whether the frame hides the page under it (the old look of the text)."""
        if covering != self._covering:
            self._covering = covering
            self._show_style()

    def _mover_dragged(self, by: QPoint) -> None:
        if self._zoom > 0:
            dx, dy = by.x() / self._zoom, by.y() / self._zoom
            self._shift = (self._shift[0] + dx, self._shift[1] + dy)
            self.moved.emit(dx, dy)

    def _screen_font(self) -> QFont:
        font = QFont()
        # The symbols come from their own font, the same one the PDF will carry.
        font.setFamilies([*SCREEN_FAMILIES[self.font_name], symbols.FONT_FAMILY])
        font.setPixelSize(max(1, round(self.size * self._zoom)))
        font.setBold(self.bold)
        font.setItalic(self.italic)
        font.setKerning(False)  # the PDF does not bring the letters closer either
        return font

    # ---- the place -----------------------------------------------------------

    def put(self, origin: QPoint, zoom: float, room: float) -> None:
        """Where the box starts (in the parent), the zoom, and the points of
        page there are from there to its right edge."""
        self._origin, self._zoom, self._room = QPoint(origin), zoom, room
        self._arrange()

    def _lines_width(self) -> float:
        """How wide the lines are allowed to be, in points (as the page will cut them)."""
        outer = max(notes.MIN_BOX_WIDTH, self._room - notes.PAGE_MARGIN)
        if self.width_chosen > 0:
            outer = min(outer, self.width_chosen)
        return (outer - 2 * notes.PADDING - 2) / notes.WIDTH_SLACK

    def _shown_width(self, metrics: QFontMetricsF, step: float) -> int:
        """How wide the text is on the screen."""
        wrap = max(20, round(self._lines_width() * self._zoom))
        if self.width_chosen > 0:
            return wrap
        text = self.edit.toPlainText()
        longest = max((metrics.horizontalAdvance(line) for line in text.split("\n")), default=0)
        return min(wrap, max(MIN_SHOWN_WIDTH, round(longest + step * 0.6)))

    def _lift(self, metrics: QFontMetricsF) -> int:
        """How much higher than its place on the page the first line is shown."""
        return round(metrics.ascent() - FIRST_BASELINE * self.size * self._zoom)

    def _arrange(self) -> None:
        """Size and place every piece again: after typing, a new look or a move."""
        if self._done:
            return
        font = self._screen_font()
        metrics = QFontMetricsF(font)
        step = max(1.0, self.line_step * self.size * self._zoom)
        self.edit.blockSignals(True)
        self.edit.shown_font = font
        self.edit.document().setDefaultFont(font)
        document = self.edit.document()
        block, uneven = document.begin(), False
        while block.isValid() and not uneven:
            uneven = abs(block.blockFormat().lineHeight() - step) > 0.01
            block = block.next()
        if uneven:
            cursor = QTextCursor(document)
            # Part of what was just done: Ctrl+Z must not stop at this.
            cursor.joinPreviousEditBlock()
            cursor.select(QTextCursor.SelectionType.Document)
            spacing = QTextBlockFormat()
            spacing.setLineHeight(step, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
            cursor.mergeBlockFormat(spacing)
            cursor.endEditBlock()
        self.edit.blockSignals(False)

        shown = self._shown_width(metrics, step)
        self.edit.setFixedWidth(shown)
        self.edit.document().setTextWidth(shown)
        lines = max(1, round(self.edit.document().size().height() / step))
        high = round(lines * step + 2)
        self.edit.setFixedHeight(high)

        # The first line of the PDF sits FIRST_BASELINE below the top of the box.
        lift = self._lift(metrics)
        box = QRect(
            self._origin.x() - INSET,
            self._origin.y() - INSET - lift,
            shown + 2 * INSET,
            high + 2 * INSET,
        )
        self.bar.adjustSize()
        bar = QRect(QPoint(box.left(), box.top() - BAR_GAP - self.bar.height()), self.bar.size())
        parent = self.parentWidget()
        if parent is not None:
            if bar.top() < 4:  # no room above: below the text
                bar.moveTop(box.bottom() + 1 + BAR_GAP)
            if bar.right() > parent.width() - 4:
                bar.moveLeft(max(4, parent.width() - 4 - bar.width()))
        grip = QRect(box.right() + 1 - GRIP_WIDTH // 2, box.top(), GRIP_WIDTH, box.height())
        mover = QRect(
            box.left() - MOVER_SIZE - 2,
            box.top() + (box.height() - MOVER_SIZE) // 2,
            MOVER_SIZE,
            MOVER_SIZE,
        )
        whole = box.united(bar).united(grip).united(mover)
        self.setGeometry(whole)
        self.box.setGeometry(box.translated(-whole.topLeft()))
        self.edit.move(INSET, INSET)
        self.bar.move(bar.topLeft() - whole.topLeft())
        self.grip.setGeometry(grip.translated(-whole.topLeft()))
        self.grip.raise_()
        self.mover.setGeometry(mover.translated(-whole.topLeft()))
        self.mover.raise_()
        # Only its pieces take the clicks: between them, the page is still there.
        self.setMask(
            QRegion(self.box.geometry())
            .united(QRegion(self.bar.geometry()))
            .united(QRegion(self.grip.geometry()))
            .united(QRegion(self.mover.geometry()))
        )
        self.arranged.emit()

    def _grip_dragged(self, moved: int) -> None:
        if not self._drag_width:
            self._drag_width = self.box.width() - 2 * INSET
        wanted = (self._drag_width + moved) / self._zoom
        # What is seen is the room of the lines; the box is a little wider.
        outer = wanted * notes.WIDTH_SLACK + 2 * notes.PADDING + 2
        self.width_chosen = notes.clamp_box_width(max(notes.MIN_BOX_WIDTH, outer))
        self._arrange()

    def _grip_released(self) -> None:
        self._drag_width = 0.0
        self.edit.setFocus()

    # ---- starting and ending ---------------------------------------------------

    def start(self) -> None:
        self.show()
        self.raise_()
        self.edit.document().clearUndoRedoStacks()  # Ctrl+Z: only what is typed from now
        self.edit.setFocus()
        cursor = self.edit.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.edit.setTextCursor(cursor)

    @property
    def text(self) -> str:
        return self.edit.toPlainText().strip()

    def _look(self) -> tuple:
        return (
            self.text,
            self.font_name,
            self.size,
            self.color,
            self.bold,
            self.italic,
            self.width_chosen,
            self.marks,
        )

    @property
    def was_moved(self) -> bool:
        return abs(self._shift[0]) > 0.01 or abs(self._shift[1]) > 0.01

    @property
    def changed(self) -> bool:
        """Whether keeping it would change the document: its words, its look or
        its place."""
        if not self.existing:
            return bool(self.text)
        original = (self._original[0].strip(), *self._original[1:])
        return self._look() != original or self.was_moved

    def _escape(self) -> None:
        self.escaped = True
        self.save()

    def save(self) -> None:
        """Keep what is written. Emptied, an existing one is taken away."""
        if self._done:
            return
        if not self.text:
            self._finish(self.removed) if self.existing else self._finish()
        elif not self.changed:
            self._finish()
        else:
            self._finish(self.saved, self.text)

    def remove(self) -> None:
        if not self._done and self.existing:
            self._finish(self.removed)

    def cancel(self) -> None:
        if not self._done:
            self._finish()

    def _finish(self, signal=None, *values) -> None:
        self._done = True
        self.hide()
        if signal is not None:
            signal.emit(*values)
        self.closed.emit()
        self.deleteLater()
