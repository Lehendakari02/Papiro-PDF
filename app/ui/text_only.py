"""«Ver solo el texto»: the document as running text, big and in one column
(task V.15), as «Reflow» of Acrobat or the reading view of Edge.

It lies over the pages of its document (``PdfView``), which stay below with
their place: scrolling the text scrolls the pages underneath, and whatever
moves the pages (the index, a search, «Volver», the page box) moves the text.
What is selected here is selected there too, so copying, marking, translating
and reading aloud work as on the page; the marks of the text are seen here.

The paragraphs come from ``read_aloud.Script`` (columns, headers and page
numbers sorted out). Only the pages around the one being read are written, and
more as one goes on, so a very long document opens at once.
"""

from __future__ import annotations

from bisect import bisect_right

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from app.core.commands import HIGHLIGHT, MARKUP_KINDS, STRIKEOUT, UNDERLINE
from app.core.read_aloud import Script
from app.core.search import PageText
from app.ui import icons, theme

BASE_POINTS = 12.0  # the letter at 100 %
DEFAULT_SCALE = 1.5
SMALLEST, BIGGEST = 0.6, 5.0
SCALE_SETTING = "text_only_scale"
FONT_SETTING = "text_only_font"  # SANS or SERIF
SANS, SERIF = "sans", "serif"
LINE_LETTERS = 64  # a line no longer than this: the eye does not get lost
LINE_HEIGHT = 150  # per cent
AHEAD = 3  # screens of text kept written below what is seen
MOST_PAGES = 80  # written at once; the furthest go
LETTERS_WAIT_MS = 10_000

COLOURS = {  # paper, ink, less important ink
    theme.Paper.WHITE: ("#ffffff", "#1d1f24", "#6b7080"),
    theme.Paper.SEPIA: (theme.SEPIA_TONE, "#3a2f1e", "#7d6f56"),
    theme.Paper.NIGHT: (theme.NIGHT_PAPER, theme.NIGHT_INK, "#8f95a3"),
}
_MARK_ALPHA = 110


class _Text(QTextEdit):
    """The text itself. The wheel never reaches the pages below."""

    size_wanted = Signal(float)
    let_go = Signal()
    menu_wanted = Signal(QPoint)

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.size_wanted.emit(1.1 if event.angleDelta().y() > 0 else 1 / 1.1)
        else:
            super().wheelEvent(event)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.let_go.emit()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self.menu_wanted.emit(event.pos())


class TextOnlyView(QFrame):
    """The text of the document of ``view``, over its pages."""

    closed = Signal()
    paper_wanted = Signal(object)  # theme.Paper
    count_wanted = Signal()
    look_changed = Signal()  # another size or letter: to remember it

    def __init__(self, view, scale: float = DEFAULT_SCALE, font: str = SANS) -> None:
        super().__init__(view)
        self.view = view
        self.setObjectName("textOnly")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.scale = max(SMALLEST, min(BIGGEST, scale))
        self.font_kind = font if font in (SANS, SERIF) else SANS
        self.script = Script(
            view.page_count, lambda page: view.page_sizes()[page].height, MOST_PAGES + 10
        )
        # What is written: for each block of the text, its page and its
        # passage (None: the line that names a page).
        self.blocks: list[tuple[int, object]] = []
        self.first = self.last = -1  # the pages written
        self._goal: tuple[int, float] | None = None  # (page, height) to show once written
        self._waiting = -1
        self._moving = False  # the text is being moved here, not by the person
        self._following = False  # the pages below are being moved from here
        self._selecting = False
        self._resizing = False
        self._spoken_at: int | None = None
        self._painted: list = []  # the marks and the results of a search
        self._under: dict[tuple, list] = {}  # the letters under each mark

        # Its scroll bars live in boxes of their own, that Qt puts on top at times.
        self._boxes = [
            bar.parentWidget() for bar in (view.verticalScrollBar(), view.horizontalScrollBar())
        ]
        self._build()
        self._wait_timer = QTimer(self)
        self._wait_timer.setSingleShot(True)
        self._wait_timer.setInterval(LETTERS_WAIT_MS)
        self._wait_timer.timeout.connect(self._letters_did_not_come)
        # After writing, the size of the text is known: is there more to write?
        self._more_timer = QTimer(self)
        self._more_timer.setSingleShot(True)
        self._more_timer.setInterval(0)
        self._more_timer.timeout.connect(self._write_more)
        self._marks_timer = QTimer(self)  # the marks come page by page
        self._marks_timer.setSingleShot(True)
        self._marks_timer.setInterval(20)
        self._marks_timer.timeout.connect(self._refresh_marks)
        view.installEventFilter(self)
        for box in self._boxes:
            box.installEventFilter(self)
        for signal, slot in self._links():
            signal.connect(slot)
        self.setGeometry(view.rect())
        self.show()
        self.raise_()
        self._stay_on_top()
        view.setFocusProxy(self.text)  # the keyboard of the document is here now
        self.text.setFocus()
        self.go_to(*view.top_in_sight())

    # ---- how it looks ------------------------------------------------------------------

    def _build(self) -> None:
        title = QLabel(self.tr("Solo el texto"))
        title.setObjectName("formBarTitle")
        self.smaller = QPushButton()
        self.smaller.setText("A−")
        self.smaller.setToolTip(self.tr("Letra más pequeña"))
        self.bigger = QPushButton()
        self.bigger.setText("A+")
        self.bigger.setToolTip(self.tr("Letra más grande"))
        for button in (self.smaller, self.bigger):
            button.setAccessibleName(button.toolTip())
            button.setAutoRepeat(True)
        self.serif_button = QPushButton()
        self.serif_button.setText(self.tr("Letra de libro"))
        self.serif_button.setToolTip(self.tr("Leer con una letra con remates, como en los libros"))
        self.serif_button.setCheckable(True)
        self.serif_button.setChecked(self.font_kind == SERIF)
        self.paper_group = QButtonGroup(self)
        self.paper_group.setExclusive(True)
        self.paper_buttons: dict[theme.Paper, QPushButton] = {}
        for paper, name in (
            (theme.Paper.WHITE, self.tr("Blanco")),
            (theme.Paper.SEPIA, self.tr("Sepia")),
            (theme.Paper.NIGHT, self.tr("Noche")),
        ):
            button = QPushButton()
            button.setText(name)
            button.setCheckable(True)
            button.setToolTip(self.tr("Color del papel: {0}").format(name.lower()))
            button.clicked.connect(lambda _checked=False, p=paper: self.paper_wanted.emit(p))
            self.paper_group.addButton(button)
            self.paper_buttons[paper] = button
        self.back_button = QPushButton(self.tr("Volver a las páginas"))
        self.back_button.setIcon(icons.icon("go_back"))
        self.back_button.setIconSize(QSize(16, 16))
        self.back_button.setToolTip(self.tr("Dejar de ver solo el texto (Esc)"))
        bar = QFrame()
        bar.setObjectName("formBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 4, 10, 4)
        row.setSpacing(4)
        self.title = title
        row.addWidget(title)
        row.addSpacing(8)
        for widget in (self.smaller, self.bigger, self.serif_button):
            row.addWidget(widget)
        row.addSpacing(8)
        for widget in self.paper_buttons.values():
            row.addWidget(widget)
        row.addStretch(1)
        row.addWidget(self.back_button)

        self.text = _Text()
        self.text.setObjectName("textOnlyText")
        self.text.setReadOnly(True)
        self.text.setUndoRedoEnabled(False)
        self.text.setFrameShape(QFrame.Shape.NoFrame)
        self.text.setAccessibleName(self.tr("Texto del documento"))
        # With the cursor of the keyboard, for screen readers and to select.
        self.text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        # The keys of the document (undo, the markers…) answer here too.
        self.text.addActions(self.view.actions())
        self.empty = QLabel()  # nothing to read: why
        self.empty.setObjectName("textOnlyEmpty")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar)
        layout.addWidget(self.text, 1)
        layout.addWidget(self.empty, 1)

        self.smaller.clicked.connect(lambda: self.view.zoom_out())
        self.bigger.clicked.connect(lambda: self.view.zoom_in())
        self.serif_button.toggled.connect(self._font_chosen)
        self.back_button.clicked.connect(lambda: self.closed.emit())
        self.text.size_wanted.connect(lambda by: self.view.set_zoom(self.scale * by))
        self.text.let_go.connect(self._selection_done)
        self.text.menu_wanted.connect(self._show_menu)
        self.text.selectionChanged.connect(self._selected_here)
        self.text.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.text.verticalScrollBar().rangeChanged.connect(lambda *_: self._more_timer.start())
        self.text.installEventFilter(self)
        self.refresh_paper()

    def refresh_paper(self) -> None:
        """The colours of reading: the same paper as the pages."""
        paper, ink, _faint = COLOURS[theme.paper()]
        self.text.setStyleSheet(
            f"QTextEdit#textOnlyText {{ background: {paper}; color: {ink}; border: none; }}"
        )
        self.empty.setStyleSheet(
            f"QLabel#textOnlyEmpty {{ background: {paper}; color: {ink};"
            " font-size: 13pt; padding: 40px; }"
        )
        self.paper_buttons[theme.paper()].setChecked(True)
        if self.blocks:
            self._write_again()

    def _family(self) -> QFont:
        font = QFont(self.font())
        if self.font_kind == SERIF:
            font.setFamilies(["Georgia", "Charter", "DejaVu Serif", "Noto Serif", "serif"])
            font.setStyleHint(QFont.StyleHint.Serif)
        return font

    def _letter(self, passage=None) -> QTextCharFormat:
        """How the letters of a paragraph are written (None: the name of a page)."""
        _paper, ink, faint = COLOURS[theme.paper()]
        made = QTextCharFormat()
        size = BASE_POINTS * self.scale
        font = self._family()
        if passage is None:
            font.setPointSizeF(max(8.0, size * 0.65))
            made.setFont(font)
            made.setForeground(QColor(faint))
            return made
        font.setPointSizeF(size * {0: 1.0, 1: 1.45, 2: 1.18, 3: 1.0}[passage.heading])
        font.setBold(passage.heading > 0)
        made.setFont(font)
        made.setForeground(QColor(ink))
        return made

    def _shape(self, passage=None) -> QTextBlockFormat:
        made = QTextBlockFormat()
        made.setLineHeight(LINE_HEIGHT, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        size = BASE_POINTS * self.scale
        made.setBottomMargin(size * 0.9)
        if passage is None:
            made.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            made.setTopMargin(size * 0.6)
        elif passage.heading:
            made.setTopMargin(size * 0.8)
        return made

    def _fit_column(self) -> None:
        """One column, no wider than is comfortable to read, in the middle."""
        font = self._family()
        font.setPointSizeF(BASE_POINTS * self.scale)
        self.text.document().setDocumentMargin(16)
        wanted = QFontMetricsF(font).averageCharWidth() * LINE_LETTERS + 32
        spare = max(0, self.width() - 20 - wanted)
        self.text.setViewportMargins(round(spare / 2), 0, round(spare / 2), 0)

    def set_scale(self, scale: float) -> None:
        scale = max(SMALLEST, min(BIGGEST, scale))
        if abs(scale - self.scale) > 1e-6:
            self.scale = scale
            self._write_again()
            self.look_changed.emit()

    def _font_chosen(self, serif: bool) -> None:
        self.font_kind = SERIF if serif else SANS
        self._write_again()
        self.look_changed.emit()

    # ---- writing the text ----------------------------------------------------------------

    def go_to(self, page: int, height: float = 0.0) -> None:
        """Show the text of a page from a height of it (in points)."""
        if not self.view.page_count:
            return
        page = max(0, min(page, self.view.page_count - 1))
        self._goal = (page, height)
        if not self.first <= page <= self.last or self.first < 0:
            self._clear(page)
        self._write_more()

    def _clear(self, page: int) -> None:
        """Begin again from a page, with nothing written yet."""
        self._moving = True
        self.text.clear()
        self.blocks = []
        self.first, self.last = page, page - 1
        self._spoken_at = None
        self._fit_column()
        self._moving = False

    def _write_again(self) -> None:
        """The same text, with another look, without losing the place."""
        place = self.place()
        if place is not None:
            page, letter = place
            text = self.script.letters(page)
            height = text.box(letter)[1] if text is not None and letter < len(text) else 0.0
            self._goal = None
            self._clear(page)
            self.go_to(page, height)

    def _write_more(self) -> None:
        """Write the pages that are needed: the one to show, and then those
        above and below what is seen."""
        while self.isVisible():
            page = self._next_to_write()
            if page is None:
                break
            found = self._paragraphs(page)
            if found is None:
                return  # it goes on when its letters come
            self._write(page, found)
        self._waiting = -1
        self._wait_timer.stop()
        if self._goal is not None:
            self._show_goal()
            self._cursor_here()
        self._marks_timer.start()

    def _next_to_write(self) -> int | None:
        count = self.view.page_count
        goal = self._goal[0] if self._goal is not None else None
        if self.last < self.first or (goal is not None and goal > self.last):
            return self.last + 1 if self.last + 1 < count else None
        bar = self.text.verticalScrollBar()
        screen = max(1, self.text.viewport().height())
        below = self.text.document().size().height() - bar.value()
        if self.last + 1 < count and below < (AHEAD + 1) * screen:
            return self.last + 1
        if self.first > 0 and (goal is not None or bar.value() < screen):
            # One page above is enough to go up; the rest, as one goes.
            if goal is not None and self.first < goal:
                return None
            return self.first - 1
        return None

    def _paragraphs(self, page: int):
        found = self.script.paragraphs(page)
        if found is None:
            self._waiting = page
            self._wait_timer.start()
            for wanted in self.script.missing(page):
                self.view.want_letters(wanted)
            found = self.script.paragraphs(page)  # (they were at hand)
        return found

    def _letters_came(self, page: int, text: PageText) -> None:
        self.script.give(page, text)
        if self._waiting >= 0 and not self.script.missing(self._waiting):
            self._waiting = -1
            self._wait_timer.stop()
            self._more_timer.start()

    def _letters_did_not_come(self) -> None:
        for page in self.script.missing(self._waiting):
            self.script.give(page, PageText())
        self._write_more()

    def _write(self, page: int, passages: list) -> None:
        """Put the paragraphs of a page before or after what is written."""
        self._moving = True
        document = self.text.document()
        bar = self.text.verticalScrollBar()
        label = self.view.page_label(page) or page + 1
        entries: list[tuple[int, object]] = [
            (page, None),
            *((page, one.without_leaders()) for one in passages),
        ]
        name = self.tr("Página {0}").format(label)
        if not passages and not self.script.letters_in(page):
            name = self.tr("Página {0}: es una imagen, no tiene texto").format(label)
        above = page < self.first
        cursor = QTextCursor(document)
        cursor.beginEditBlock()
        anchor = None
        if above:
            anchor = self._top_of(0), bar.value()
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            cursor.insertBlock()
            cursor.movePosition(QTextCursor.MoveOperation.Start)
        else:
            cursor.movePosition(QTextCursor.MoveOperation.End)
        for number, (_page, passage) in enumerate(entries):
            if (above and number) or (not above and (self.blocks or number)):
                cursor.insertBlock()
            cursor.setBlockFormat(self._shape(passage))
            letter = self._letter(passage)
            cursor.setBlockCharFormat(letter)
            # (Letters beyond the usual ones take two places in Qt: one here.)
            words = name if passage is None else _plain(passage.text)
            cursor.insertText(words, letter)
        cursor.endEditBlock()
        if above:
            self.blocks[:0] = entries
            self.first = page
            bar.setValue(anchor[1] + round(self._top_of(len(entries)) - anchor[0]))
        else:
            self.blocks.extend(entries)
            self.last = page
        self._moving = False
        self._drop_far(above)
        self._show_empty()

    def _drop_far(self, from_below: bool) -> None:
        """Too many pages written: the furthest from here go."""
        if self.last - self.first < MOST_PAGES:
            return
        self._moving = True
        page = self.last if from_below else self.first
        numbers = [n for n, entry in enumerate(self.blocks) if entry[0] == page]
        document = self.text.document()
        bar = self.text.verticalScrollBar()
        cursor = QTextCursor(document)
        if from_below:
            cursor.setPosition(document.findBlockByNumber(numbers[0]).position() - 1)
            cursor.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
            self.last -= 1
        else:
            after = document.findBlockByNumber(numbers[-1] + 1)
            before = self._top_of(numbers[-1] + 1), bar.value()
            cursor.setPosition(after.position(), QTextCursor.MoveMode.KeepAnchor)
            self.first += 1
        cursor.removeSelectedText()
        del self.blocks[numbers[0] : numbers[-1] + 1]
        if not from_below:
            # (The block that stays keeps the look of the first one removed.)
            first = QTextCursor(document)
            first.setBlockFormat(self._shape(self.blocks[0][1]))
            bar.setValue(before[1] - round(before[0] - self._top_of(0)))
        self._moving = False

    def _show_empty(self) -> None:
        """A document that is all pictures: say so instead of a list of pages."""
        everything = self.first == 0 and self.last == self.view.page_count - 1
        nothing = everything and not any(passage for _page, passage in self.blocks)
        self.empty.setText(
            self.tr(
                "Este documento no tiene texto: sus páginas son imágenes. Usa «Reconocer texto» "
                "y vuelve a probar."
            )
            if nothing
            else ""
        )
        self.empty.setVisible(nothing)
        self.text.setVisible(not nothing)

    def _top_of(self, number: int) -> float:
        document = self.text.document()
        block = document.findBlockByNumber(number)
        return document.documentLayout().blockBoundingRect(block).top()

    # ---- places: the text and the pages ----------------------------------------------------

    def position_of(self, page: int, letter: int) -> int | None:
        """Where in the text a letter of a page is (or the next one written)."""
        document = self.text.document()
        best = None
        for number in self._numbers_near(page):
            passage = self.blocks[number][1]
            if passage is None:
                continue
            offset = passage.offset_of(page, letter)
            if offset is None:
                continue
            far = passage.letters[offset] - letter
            if best is None or far < best[0]:
                best = (far, document.findBlockByNumber(number).position() + offset)
                if far == 0:
                    break
        return best[1] if best is not None else None

    def _numbers_near(self, page: int) -> range:
        """The blocks that can have letters of a page: its own, and the last
        ones of the page before."""
        pages = [entry[0] for entry in self.blocks]
        return range(bisect_right(pages, page - 2), bisect_right(pages, page))

    def letter_at(self, position: int, after: bool = False) -> tuple[int, int] | None:
        """The page and the letter of a place of the text."""
        block = self.text.document().findBlock(position)
        number, offset = block.blockNumber(), position - block.position()
        if not 0 <= number < len(self.blocks):
            return None
        page, passage = self.blocks[number]
        if passage is None:
            for near in range(number + 1, len(self.blocks)):
                if self.blocks[near][1] is not None:
                    return self.blocks[near][1].place(0)
            return page, 0
        if offset >= len(passage.text):
            last_page, letter = passage.place(len(passage.text) - 1)
            return last_page, letter + 1
        if after and offset:
            last_page, letter = passage.place(offset - 1)
            return last_page, letter + 1
        return passage.place(offset)

    @property
    def is_whole_below(self) -> bool:
        """Whether there is nothing left to write after what is written."""
        return self.last >= self.view.page_count - 1

    def place(self) -> tuple[int, int] | None:
        """The page and the letter at the top of what is seen."""
        if not self.blocks:
            return (self._goal[0], 0) if self._goal else None
        cursor = self.text.cursorForPosition(QPoint(4, 8))
        return self.letter_at(cursor.position())

    def _show_goal(self) -> None:
        goal, self._goal = self._goal, None
        if goal is None:
            return
        page, height = goal
        if height <= 0:
            pages = [entry[0] for entry in self.blocks]
            if page in pages:
                self._scroll_to(self._top_of(pages.index(page)))
            return
        place = self.script.at_height(page, height, sentence=False)
        found = self.script.passage(place) if place is not None else None
        if found is None:
            pages = [entry[0] for entry in self.blocks]
            after = bisect_right(pages, page)
            if after:
                self._scroll_to(self._top_of(min(after, len(pages) - 1)))
            return
        position = self.position_of(*found.place(place.offset))
        if position is not None:
            self._scroll_to(self._line_top(position))

    def _cursor_here(self) -> None:
        """The cursor of the keyboard goes where one is reading."""
        if not self.text.textCursor().hasSelection():
            self._moving = True
            cursor = self.text.cursorForPosition(QPoint(4, 8))
            self.text.setTextCursor(cursor)
            self._moving = False

    def _line_top(self, position: int) -> float:
        cursor = QTextCursor(self.text.document())
        cursor.setPosition(position)
        return self.text.cursorRect(cursor).top() + self.text.verticalScrollBar().value() - 8

    def _scroll_to(self, height: float) -> None:
        self._moving = True
        self.text.verticalScrollBar().setValue(max(0, round(height)))
        self._moving = False

    def _scrolled(self, _value: int) -> None:
        """The person moves through the text: the pages below go along."""
        if self._moving:
            return
        self._more_timer.start()
        place = self.place()
        if place is None:
            return
        page, letter = place
        text = self.script.letters(page)
        height = 0.0
        if text is not None and letter < len(text):
            height = max(0.0, text.box(letter)[1])
        self._following = True
        self.view.put_at_top(page, height if letter else 0.0)
        self._following = False

    def _pages_scrolled(self, _value: int) -> None:
        """The pages below went somewhere (the index, a link, «Volver»…)."""
        if not self._following and not self._resizing and self.isVisible():
            self.go_to(*self.view.top_in_sight())

    def show_letters(self, page: int, start: int, stop: int) -> bool:
        """Bring some letters into sight."""
        position = self.position_of(page, start)
        if position is None:
            self.go_to(page)
            return False
        cursor = QTextCursor(self.text.document())
        cursor.setPosition(position)
        box = self.text.cursorRect(cursor)
        screen = self.text.viewport().height()
        if box.top() < 0 or box.bottom() > screen:
            bar = self.text.verticalScrollBar()
            bar.setValue(bar.value() + box.top() - screen // 3)
        return True

    # ---- selecting ---------------------------------------------------------------------------

    def _selected_here(self) -> None:
        """What is selected in the text is selected on the pages too."""
        if self._moving or self._selecting:
            return
        cursor = self.text.textCursor()
        self._selecting = True
        if not cursor.hasSelection():
            self.view.clear_selection()
        else:
            start = self.letter_at(cursor.selectionStart())
            stop = self.letter_at(cursor.selectionEnd(), after=True)
            if start is not None and stop is not None and start < stop:
                self.view.select(start, stop)
        self._selecting = False

    def _selected_there(self, _has: bool) -> None:
        """Another part of the program selects, or lets go."""
        if self._selecting:
            return
        self._selecting = True
        cursor = self.text.textCursor()
        chosen = self.view.selection()
        if chosen is None:
            cursor.clearSelection()
        else:
            (first, begin), (last, stop) = chosen
            end = self.text.document().characterCount() - 1
            start = self.position_of(first, begin) if first >= self.first else 0
            after = self.position_of(last, stop - 1) if last <= self.last else end
            cursor.setPosition(start or 0)
            cursor.setPosition(
                end if after is None else min(end, after + 1), QTextCursor.MoveMode.KeepAnchor
            )
        self.text.setTextCursor(cursor)
        self._selecting = False

    def _selection_done(self) -> None:
        """With a marker in hand, what is selected is marked, as on the page."""
        if self.view.has_selection and self.view.markup_tool in MARKUP_KINDS:
            self.view.mark_selection(self.view.markup_tool)

    # ---- what is painted over the text -----------------------------------------------------------

    def _span_cursor(self, page: int, start: int, stop: int) -> QTextCursor | None:
        first = self.position_of(page, start)
        last = self.position_of(page, stop - 1)
        if first is None or last is None or last < first:
            return None
        cursor = QTextCursor(self.text.document())
        cursor.setPosition(first)
        cursor.setPosition(last + 1, QTextCursor.MoveMode.KeepAnchor)
        return cursor

    def _paint(self, spans, look: QTextCharFormat) -> list:
        found = []
        for page, start, stop in spans:
            if self.first <= page <= self.last + 1:
                cursor = self._span_cursor(page, start, stop)
                if cursor is not None:
                    one = QTextEdit.ExtraSelection()
                    one.cursor, one.format = cursor, look
                    found.append(one)
        return found

    def _letters_under(self, page: int, rects) -> list[tuple[int, int, int]]:
        """The letters of a page under some rectangles, in stretches."""
        text = self.script.letters(page)
        if text is None:
            return []
        known = self._under.get((page, tuple(rects)))
        if known is not None:
            return known
        found: list[list[int]] = []
        for letter in range(len(text)):
            x0, y0, x1, y1 = text.box(letter)
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            if any(a <= x <= c and b <= y <= d for a, b, c, d in rects):
                if found and found[-1][2] >= letter - 1:
                    found[-1][2] = letter + 1
                else:
                    found.append([page, letter, letter + 1])
        self._under[page, tuple(rects)] = [tuple(span) for span in found]
        return self._under[page, tuple(rects)]

    def _refresh_marks(self) -> None:
        """The marks of the text (highlights…) and the results of a search."""
        painted = []
        if self.view.annotations_shown:
            for page in range(max(0, self.first), self.last + 1):
                for item in self.view.drawings_of(page):
                    if item.kind not in MARKUP_KINDS or not item.rects:
                        continue
                    color = QColor.fromRgbF(*item.color)
                    look = QTextCharFormat()
                    if item.kind == HIGHLIGHT:
                        color.setAlpha(_MARK_ALPHA)
                        look.setBackground(color)
                    elif item.kind == UNDERLINE:
                        look.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
                        look.setUnderlineColor(color)
                    else:
                        look.setFontStrikeOut(True)
                    painted += self._paint(self._letters_under(page, item.rects), look)
        for look, spans in self._found_marks():
            painted += self._paint(spans, look)
        self._painted = painted
        self._show_painted()

    def _show_painted(self) -> None:
        """The marks and, over them, what is being read aloud."""
        spoken = []
        for spans, look in zip(self.view.spoken, self._spoken_looks(), strict=True):
            spoken += self._paint(spans, look)
        self.text.setExtraSelections([*self._painted, *spoken])

    def _found_marks(self):
        from app.ui.pdf_view import CURRENT_MARK_COLOR, MARK_COLOR

        for page, hits in self.view.search_marks().items():
            if not self.first <= page <= self.last:
                continue
            for hit in hits:
                look = QTextCharFormat()
                here = hit is self.view.current_mark
                look.setBackground(CURRENT_MARK_COLOR if here else MARK_COLOR)
                rects = hit.rects if hit.page == page else hit.next_rects
                yield look, self._letters_under(page, rects)

    @staticmethod
    def _spoken_looks() -> tuple[QTextCharFormat, QTextCharFormat]:
        from app.ui.pdf_view import SPOKEN_COLOR, SPOKEN_WORD_COLOR

        looks = QTextCharFormat(), QTextCharFormat()
        looks[0].setBackground(SPOKEN_COLOR)
        looks[1].setBackground(SPOKEN_WORD_COLOR)
        return looks

    def _spoken_changed(self) -> None:
        """The voice goes on: the text follows it while it was in sight."""
        word = self.view.spoken[1]
        if not word:
            self._spoken_at = None
        else:
            seen = self._spoken_at is None or self._in_sight(self._spoken_at)
            page, start, stop = word[0]
            if seen:
                self._moving = True
                self.show_letters(page, start, stop)
                self._moving = False
                self._more_timer.start()
            self._spoken_at = self.position_of(page, start)
        self._show_painted()

    def _in_sight(self, position: int) -> bool:
        cursor = QTextCursor(self.text.document())
        cursor.setPosition(min(position, self.text.document().characterCount() - 1))
        middle = self.text.cursorRect(cursor).center().y()
        return 0 <= middle <= self.text.viewport().height()

    def _hit_shown(self, hit) -> None:
        """A result of the search is shown: bring it into sight here."""
        text = self.script.letters(hit.page)
        spans = self._letters_under(hit.page, hit.rects) if text is not None else []
        if spans and self.first <= hit.page <= self.last:
            self._moving = True
            self.show_letters(*spans[0])
            self._moving = False
        else:
            height = hit.rects[0][1] if hit.rects else 0.0
            self.go_to(hit.page, max(0.0, height - 1))
        self._refresh_marks()

    # ---- the right button ------------------------------------------------------------------------

    def _show_menu(self, where: QPoint) -> None:
        menu = self.context_menu(where)
        menu.exec(self.text.viewport().mapToGlobal(where))
        menu.deleteLater()

    def context_menu(self, where: QPoint) -> QMenu:
        """What can be done with the text: the same words as on the page."""
        view, menu = self.view, QMenu(self)
        chosen = view.has_selection
        copy = menu.addAction(self.tr("Copiar"))
        copy.setEnabled(chosen)
        copy.triggered.connect(view.copy_selection)
        menu.addAction(self.tr("Seleccionar todo")).triggered.connect(view.select_all)
        menu.addSeparator()
        for kind, name in (
            (HIGHLIGHT, self.tr("Resaltar")),
            (UNDERLINE, self.tr("Subrayar")),
            (STRIKEOUT, self.tr("Tachar")),
        ):
            mark = menu.addAction(name)
            mark.setEnabled(chosen)
            mark.triggered.connect(lambda _checked=False, k=kind: view.mark_selection(k))
        translate = menu.addAction(self.tr("Traducir"))
        translate.setEnabled(chosen)
        translate.triggered.connect(lambda _checked=False: view.translation_wanted.emit())
        start = self.letter_at(self.text.cursorForPosition(where).position())
        aloud = menu.addAction(
            self.tr("Leer en voz alta lo seleccionado")
            if chosen
            else self.tr("Leer en voz alta desde aquí")
        )
        aloud.triggered.connect(
            lambda _checked=False: view.read_aloud_wanted.emit(None if chosen else start)
        )
        menu.addAction(self.tr("Contar palabras…")).triggered.connect(
            lambda _checked=False: self.count_wanted.emit()
        )
        menu.addSeparator()
        menu.addAction(self.tr("Volver a las páginas")).triggered.connect(
            lambda _checked=False: self.closed.emit()
        )
        return menu

    # ---- the document ----------------------------------------------------------------------------

    def _links(self):
        view = self.view
        return (
            (view.letters_ready, self._letters_came),
            (view.selection_changed, self._selected_there),
            (view.verticalScrollBar().valueChanged, self._pages_scrolled),
            # (The bars of the pages would come over the text when they appear.)
            (view.verticalScrollBar().rangeChanged, self._stay_on_top),
            (view.horizontalScrollBar().rangeChanged, self._stay_on_top),
            (view.pages_reshaped, self._document_changed),
            (view.text_changed, self._document_changed),
            (view.notes_changed, self._marks_changed),
            (view.pages_changed, self._marks_changed),
            (view.annotations_shown_changed, self._marks_changed),
            (view.marks_changed, self._marks_changed),
            (view.spoken_changed, self._spoken_changed),
            (view.hit_shown, self._hit_shown),
        )

    def _marks_changed(self, *_what) -> None:
        self._marks_timer.start()

    def _document_changed(self, *_what) -> None:
        """Pages or letters are different: write it again from the same place."""
        page, height = self.view.top_in_sight()
        self.script.count = self.view.page_count
        self.script.forget()
        self._under.clear()
        self._clear(max(0, min(page, self.view.page_count - 1)))
        self.go_to(page, height)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.view and event.type() == QEvent.Type.Resize:
            self._resizing = True  # (the pages below keep their own place)
            QTimer.singleShot(0, self, self._resized)
            place = self.place()
            self.setGeometry(self.view.rect())
            self._fit_column()
            if place is not None:
                position = self.position_of(*place)
                if position is not None:
                    self._scroll_to(self._line_top(position))
            self._more_timer.start()
        elif watched in self._boxes:
            if event.type() in (QEvent.Type.Show, QEvent.Type.ZOrderChange):
                self._stay_on_top()
        elif watched is self.text and event.type() == QEvent.Type.ShortcutOverride:
            # Copying and selecting everything are those of the document, whole.
            event.ignore()
            return True
        elif (
            watched is self.text
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
            and not self.view.markup_tool
        ):
            self.closed.emit()
            return True
        return super().eventFilter(watched, event)

    def _stay_on_top(self, *_range) -> None:
        QTimer.singleShot(0, self, self.raise_)

    def _resized(self) -> None:
        self._resizing = False
        self.raise_()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._more_timer.start()  # it may have been waiting out of sight

    def finish(self) -> None:
        """Back to the pages, at the place that was being read."""
        self.view.setFocusProxy(None)
        self._wait_timer.stop()
        self._more_timer.stop()
        self._marks_timer.stop()
        for widget in (self.view, *self._boxes):
            widget.removeEventFilter(self)
        for signal, slot in self._links():
            signal.disconnect(slot)
        self.hide()
        self.deleteLater()


def _plain(text: str) -> str:
    """The same text, each character taking one place in Qt (and none that
    would part the paragraph)."""
    return "".join(
        "\ufffd" if ord(char) > 0xFFFF else " " if char in "\r\n\u2028\u2029" else char
        for char in text
    )
