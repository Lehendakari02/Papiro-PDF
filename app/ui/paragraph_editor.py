"""Writing in a paragraph of the document itself («Editar texto»).

It is the writer of the text boxes (``app.ui.text_editor``) put over the
paragraph: same letter, size, colour and place, as near as the screen can. Its
bar has two rows. The first is for the letters (of what is selected, or of all
of it if nothing is): font, size, bold, italics, underline and colour. The
second is for the paragraph: against which side its lines go, how far apart,
whether what lies under it makes room, taking it away, and «Hecho». Words in
bold, italics or another colour are seen so, and stay so where they are not
touched.
"""

from PySide6.QtCore import QPoint, QPointF, QSize, Qt, Signal
from PySide6.QtGui import (
    QActionGroup,
    QColor,
    QDoubleValidator,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QTextOption,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QHBoxLayout,
    QMenu,
    QToolButton,
)

from app.core.marker_styles import TEXT_SIZES, same_color
from app.core.paragraphs import (
    CENTRED,
    JUSTIFIED,
    LEFT,
    RIGHT,
    SMALLEST_WIDTH,
    Format,
    PageParagraph,
    clean,
    cleaned,
)
from app.core.text_edit import _family
from app.ui import theme
from app.ui.text_editor import FIRST_BASELINE, INKS, SCREEN_FAMILIES, TextEditor, on_paper

# How much the letters of the screen are drawn apart (or closer) to be as wide
# as the ones of the page.
NARROWEST, WIDEST = 80.0, 125.0
# Where the letters being written keep the look they were given here (what
# they do not say is as the document has it).
BOLD = QTextFormat.Property.UserProperty + 11
ITALIC = QTextFormat.Property.UserProperty + 12
COLOR = QTextFormat.Property.UserProperty + 13
SCALE = QTextFormat.Property.UserProperty + 14
FONT = QTextFormat.Property.UserProperty + 15
LINE = QTextFormat.Property.UserProperty + 16  # a line under it
GIVEN = (BOLD, ITALIC, COLOR, SCALE, FONT, LINE)

SIZES = (8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48, 72)
SMALLEST, BIGGEST = 4.0, 200.0
# How far apart the lines go, as word processors call it, and what one of those
# lines measures against its letter.
SPACINGS = (1.0, 1.15, 1.5, 2.0, 2.5, 3.0)
ONE_LINE = 1.2
SIDES = {
    LEFT: Qt.AlignmentFlag.AlignLeft,
    CENTRED: Qt.AlignmentFlag.AlignHCenter,
    RIGHT: Qt.AlignmentFlag.AlignRight,
    JUSTIFIED: Qt.AlignmentFlag.AlignJustify,
}


def known_fonts(families) -> list[str]:
    """The fonts the screen has, by the name people know, that the engine
    (``families``) can write with too."""
    can = set(families or ())
    return [
        name
        for name in QFontDatabase.families(QFontDatabase.WritingSystem.Latin)
        if not name.startswith(("@", ".")) and _family(name)[0] in can
    ]


def _side_icon(side: str) -> QIcon:
    """Four little lines against that side."""
    picture = QPixmap(32, 32)
    picture.setDevicePixelRatio(2)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setPen(QPen(QColor(theme.colours().text), 1.5))
    for row, wide in enumerate((12.0, 7.0, 12.0, 7.0)):
        wide = 12.0 if side == JUSTIFIED else wide
        start = {CENTRED: 2 + (12 - wide) / 2, RIGHT: 14 - wide}.get(side, 2.0)
        y = 3.0 + 3.3 * row
        painter.drawLine(QPointF(start, y), QPointF(start + wide, y))
    painter.end()
    return QIcon(picture)


class ParagraphEditor(TextEditor):
    """Write in, move or take away one paragraph of the document."""

    flow_changed = Signal(bool)
    keeps_look = True  # its look is the paragraph's: the text tool does not change it

    def __init__(self, paragraph: PageParagraph, paper: QColor, flow: bool, parent) -> None:
        self.paragraph = paragraph
        self.paper = QColor(paper)
        self._real_font = paragraph.font
        self._apart = 100.0
        self._usual_step = max(0.8, min(4.0, paragraph.step / max(1.0, paragraph.size)))
        self.line_step = self._usual_step
        self._leading = 0.0
        self._tallest = 1.0  # its biggest letters, against the ones of the document
        self._drawn_zoom = 0.0
        self._ready = False
        super().__init__(
            paragraph.text,
            existing=True,
            font=paragraph.family,
            size=paragraph.size,
            color=paragraph.color,
            bold=paragraph.bold,
            parent=parent,
            typed_arrows=False,
        )
        self.edit.setAccessibleName(self.tr("Párrafo del documento"))
        self._side = paragraph.align
        self._lines_against(self._side)
        self._show_looks()
        for piece in (self.symbols_button, *self.mark_buttons.values()):
            piece.hide()
        self.italic_button.setText("K")
        self._letters_row()
        self._paragraph_row(flow)
        self.edit.cursorPositionChanged.connect(self._show_bar)
        self.edit.selectionChanged.connect(self._show_bar)
        self.remove_button.setToolTip(self.tr("Quitar el párrafo de la página"))
        self.save_button.setToolTip(self.tr("Dejar el párrafo así (Ctrl+Intro)"))
        self._ready = True
        self._show_style()

    def _letters_row(self) -> None:
        """Font, size, bold, italics, underline and colour."""
        row = self.bar_row
        self.font_box = QComboBox(self.bar)
        self.font_box.setObjectName("textEditorFont")
        self.font_box.setToolTip(self.tr("Tipo de letra"))
        self.font_box.setAccessibleName(self.tr("Tipo de letra"))
        self.font_box.setFixedWidth(150)
        self.font_box.setMaxVisibleItems(14)
        self.font_box.activated.connect(self._font_picked)
        self.offer_fonts([])
        row.insertWidget(0, self.font_box)
        self.size_box = QComboBox(self.bar)
        self.size_box.setObjectName("textEditorSizes")
        self.size_box.setEditable(True)
        self.size_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.size_box.addItems([str(size) for size in SIZES])
        self.size_box.setMaxVisibleItems(len(SIZES))
        self.size_box.setValidator(QDoubleValidator(SMALLEST, BIGGEST, 1, self.size_box))
        self.size_box.setCompleter(None)
        self.size_box.setFixedWidth(66)
        self.size_box.setToolTip(self.tr("Tamaño de la letra"))
        self.size_box.setAccessibleName(self.tr("Tamaño de la letra"))
        self.size_box.activated.connect(self._size_picked)
        self.size_box.lineEdit().editingFinished.connect(self._size_picked)
        row.insertWidget(row.indexOf(self.size_label), self.size_box)
        self.size_label.hide()
        self.underline_button = self._button("S", self.tr("Subrayado (Ctrl+U)"), self.set_underline)
        self.underline_button.setCheckable(True)
        self.underline_button.setObjectName("textEditorUnderline")
        row.insertWidget(row.indexOf(self.italic_button) + 1, self.underline_button)
        self._shortcut("Ctrl+U", self.set_underline)
        self.more_colors_button = self._button("…", self.tr("Otro color"), self.pick_color)
        row.insertWidget(row.indexOf(self.ink_buttons[-1]) + 1, self.more_colors_button)
        self.ask_color = self._ask_with_dialog  # replaced in the tests
        row.addStretch(1)

    def _paragraph_row(self, flow: bool) -> None:
        """Where its lines go, how far apart, and what is done with it all."""
        row = QHBoxLayout()
        row.setSpacing(4)
        self.bar_rows.addLayout(row)
        self.side_buttons: dict[str, QToolButton] = {}
        for side, tip in (
            (LEFT, self.tr("Alinear a la izquierda")),
            (CENTRED, self.tr("Centrar")),
            (RIGHT, self.tr("Alinear a la derecha")),
            (JUSTIFIED, self.tr("Justificar")),
        ):
            button = self._button("", tip, lambda _checked=False, s=side: self.set_side(s))
            button.setCheckable(True)
            button.setIcon(_side_icon(side))
            button.setIconSize(QSize(16, 16))
            row.addWidget(button)
            self.side_buttons[side] = button
        self.spacing_button = self._button("↕", self.tr("Espacio entre líneas"), None)
        self.spacing_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.spacing_button)
        group = QActionGroup(menu)
        self.spacing_actions = {}
        for lines in SPACINGS:
            action = menu.addAction(self.locale().toString(lines, "f", 2 if lines == 1.15 else 1))
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, n=lines: self.set_spacing(n))
            group.addAction(action)
            self.spacing_actions[lines] = action
        group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        menu.aboutToShow.connect(self._show_spacing)
        self.spacing_button.setMenu(menu)
        row.addWidget(self.spacing_button)
        row.addSpacing(8)
        self.flow_box = QCheckBox(self.tr("Mover lo de debajo"), self.bar)
        self.flow_box.setToolTip(
            self.tr("Lo que hay debajo baja o sube para dejar el hueco justo, como en Word")
        )
        self.flow_box.setChecked(flow)
        self.flow_box.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.flow_box.toggled.connect(self._flow_toggled)
        row.addWidget(self.flow_box)
        row.addStretch(1)
        for button in (self.remove_button, self.save_button):
            self.bar_row.removeWidget(button)
            row.addWidget(button)

    # ---- the lines ------------------------------------------------------------

    @property
    def align(self) -> str:
        """Against which side its lines were put here ("": as they were)."""
        return "" if self._side == self.paragraph.align else self._side

    @property
    def leading(self) -> float:
        """How far apart its lines were put here, in sizes (0: as they were)."""
        return self._leading

    def _lines_against(self, side: str) -> None:
        option = self.edit.document().defaultTextOption()
        option.setAlignment(SIDES.get(side, Qt.AlignmentFlag.AlignLeft))
        option.setWrapMode(QTextOption.WrapMode.WordWrap)
        self.edit.document().setDefaultTextOption(option)

    def set_side(self, side: str) -> None:
        self._side = side
        self._lines_against(side)
        self._show_bar()
        self._arrange()
        self.edit.setFocus()

    def set_spacing(self, lines: float) -> None:
        """So many lines from one to the next, as word processors say it."""
        self._space_lines(lines * ONE_LINE)
        self.edit.setFocus()

    def _space_lines(self, leading: float) -> None:
        self._leading = self._usual_step = leading
        self._drawn_zoom = 0.0
        self._arrange()

    def _show_spacing(self) -> None:
        for lines, action in self.spacing_actions.items():
            action.setChecked(abs(self._usual_step / ONE_LINE - lines) < 0.04)

    def show_lines(self, align: str, leading: float) -> None:
        """Put back what was chosen before (after a change that failed)."""
        if align:
            self.set_side(align)
        if leading:
            self._space_lines(leading)

    # ---- the fonts --------------------------------------------------------------

    def offer_fonts(self, names: list[str]) -> None:
        """The fonts that can be chosen, each with its own letters. The one of
        the document goes first."""
        box = self.font_box
        box.clear()
        box.addItem(self._real_font)
        for name in names:
            if name != self._real_font:
                box.addItem(name)
                box.setItemData(box.count() - 1, QFont(name, 11), Qt.ItemDataRole.FontRole)
        box.setEnabled(box.count() > 1)
        self._show_bar()

    def _font_picked(self, index: int) -> None:
        self.set_font(self.font_box.itemText(index))

    def set_font(self, name: str) -> None:
        self._give(FONT, name)

    def _size_picked(self, _index: int = 0) -> None:
        size, good = self.locale().toDouble(self.size_box.currentText())
        if self._done or good and abs(size - self.size * self._now(SCALE)) < 0.06:
            return
        if good and size > 0:
            self.set_size(min(max(size, SMALLEST), BIGGEST))
        else:
            self._show_bar()

    def set_underline(self, _under: bool = False) -> None:
        self._give(LINE, not self._now(LINE))

    def pick_color(self) -> None:
        chosen = self.ask_color(self._now(COLOR))
        if chosen is not None:
            self.set_color(chosen)
        else:
            self.edit.setFocus()

    def _ask_with_dialog(self, current):
        picked = QColorDialog.getColor(
            QColor.fromRgbF(*current), self.window(), self.tr("Elegir un color")
        )
        return (picked.redF(), picked.greenF(), picked.blueF()) if picked.isValid() else None

    @property
    def flow(self) -> bool:
        return self.flow_box.isChecked()

    def _flow_toggled(self, flow: bool) -> None:
        self.flow_changed.emit(flow)
        self.edit.setFocus()

    # ---- its look -----------------------------------------------------------

    def _show_looks(self) -> None:
        """The words of another weight or colour, as they are on the page."""
        length = len(self.edit.toPlainText())
        for start, end, bold, italic, color in self.paragraph.looks:
            cursor = QTextCursor(self.edit.document())
            cursor.setPosition(min(start, length))
            cursor.setPosition(min(end, length), QTextCursor.MoveMode.KeepAnchor)
            look = QTextCharFormat()
            look.setFontWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
            look.setFontItalic(italic)
            look.setForeground(on_paper(color))
            cursor.mergeCharFormat(look)
        for start, end in self.paragraph.underlined:
            cursor = QTextCursor(self.edit.document())
            cursor.setPosition(min(start, length))
            cursor.setPosition(min(end, length), QTextCursor.MoveMode.KeepAnchor)
            look = QTextCharFormat()
            look.setFontUnderline(True)
            cursor.mergeCharFormat(look)

    def _stretch(self) -> QTextCursor:
        """What a button changes: what is selected or, if nothing is, all."""
        cursor = self.edit.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.Document)
        return cursor

    def _now(self, what):
        """How the letters are at the caret (or where the selection starts)."""
        cursor = self.edit.textCursor()
        if cursor.hasSelection():
            probe = QTextCursor(self.edit.document())
            probe.setPosition(cursor.selectionStart() + 1)
            cursor = probe
        look = cursor.charFormat()
        if what == SCALE:
            return look.property(SCALE) or 1.0
        if what == FONT:
            return look.property(FONT) or self._real_font
        if what == LINE:
            return look.fontUnderline()
        if what == BOLD:
            if look.hasProperty(QTextFormat.Property.FontWeight):
                return look.fontWeight() >= QFont.Weight.DemiBold
            return self.bold
        if what == ITALIC:
            if look.hasProperty(QTextFormat.Property.FontItalic):
                return look.fontItalic()
            return self.paragraph.italic
        tone = look.property(COLOR)
        if isinstance(tone, QColor):
            return (tone.redF(), tone.greenF(), tone.blueF())
        place = cursor.position()
        for start, end, _bold, _italic, color in self.paragraph.looks:
            if start < place <= end and self.text == self.paragraph.text:
                return color
        return self.color

    def _give(self, what, value) -> None:
        look = QTextCharFormat()
        look.setProperty(what, value)
        if what == BOLD:
            look.setFontWeight(QFont.Weight.Bold if value else QFont.Weight.Normal)
        elif what == ITALIC:
            look.setFontItalic(value)
        elif what == COLOR:
            look.setForeground(on_paper((value.redF(), value.greenF(), value.blueF())))
        elif what == LINE:
            look.setFontUnderline(value)
        elif what == FONT:
            look.setFontFamilies([value, *SCREEN_FAMILIES[self.font_name]])
            look.setFontLetterSpacingType(QFont.SpacingType.PercentageSpacing)
            # (The one of the document is drawn as wide as it is on the page.)
            look.setFontLetterSpacing(100.0 if value != self._real_font else self._apart)
        self._stretch().mergeCharFormat(look)
        if what == SCALE:
            self._drawn_zoom = 0.0
            self._arrange()
        self._show_bar()
        self.edit.setFocus()

    def set_bold(self, _bold: bool = False) -> None:
        self._give(BOLD, not self._now(BOLD))

    def set_italic(self, _italic: bool = False) -> None:
        self._give(ITALIC, not self._now(ITALIC))

    def set_color(self, color) -> None:
        self._give(COLOR, QColor.fromRgbF(*color))

    def set_size(self, size: float) -> None:
        self._give(SCALE, float(size) / self.size)

    def smaller(self) -> None:
        now = self.size * self._now(SCALE)
        below = [step for step in TEXT_SIZES if step < now - 0.3]
        if below:
            self.set_size(below[-1])

    def bigger(self) -> None:
        now = self.size * self._now(SCALE)
        above = [step for step in TEXT_SIZES if step > now + 0.3]
        if above:
            self.set_size(above[0])

    def _show_bar(self) -> None:
        """The buttons say how the letters are where the caret is."""
        if not self._ready or self._done:
            return
        size = self.size * self._now(SCALE)
        number = round(size) if abs(size - round(size)) < 0.05 else round(size, 1)
        self.size_label.setText(str(number))
        self.size_label.setToolTip(self.tr("Tamaño de la letra: {0}").format(number))
        self.smaller_button.setEnabled(size > TEXT_SIZES[0] + 0.3)
        self.bigger_button.setEnabled(size < TEXT_SIZES[-1] - 0.3)
        self.bold_button.setChecked(bool(self._now(BOLD)))
        self.italic_button.setChecked(bool(self._now(ITALIC)))
        self.underline_button.setChecked(bool(self._now(LINE)))
        self.size_box.setEditText(self.locale().toString(float(number), "g", 4))
        at = self.font_box.findText(self._now(FONT))
        self.font_box.setCurrentIndex(max(at, 0))
        for side, button in self.side_buttons.items():
            button.setChecked(side == self._side)
        color = self._now(COLOR)
        for ink, button in zip(INKS, self.ink_buttons, strict=True):
            button.setChecked(same_color(ink, color))

    def _show_style(self) -> None:
        super()._show_style()
        self._show_bar()

    def _pieces(self):
        """The letters with a look given here: (cursor over them, format)."""
        block = self.edit.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                piece = it.fragment()
                look = piece.charFormat()
                if any(look.hasProperty(what) for what in GIVEN):
                    yield piece.position(), piece.position() + piece.length(), look
                it += 1
            block = block.next()

    @property
    def formats(self) -> tuple[Format, ...]:
        """The looks given here, for the text as it is kept."""
        found: list[Format] = []
        for start, end, look in self._pieces():
            tone = look.property(COLOR)
            color = None
            if isinstance(tone, QColor):
                color = tuple(round(v, 4) for v in (tone.redF(), tone.greenF(), tone.blueF()))
            scale = look.property(SCALE)
            if scale is not None and abs(scale - 1) < 0.01:
                scale = None
            font = look.property(FONT)
            one = Format(
                start,
                end,
                look.property(BOLD),
                look.property(ITALIC),
                color,
                scale,
                font if font != self._real_font else None,
                look.property(LINE),
            )
            if not one.empty:
                found.append(one)
        return cleaned(self.edit.toPlainText(), found)

    def show_formats(self, formats) -> None:
        """Put back the looks given before (after a change that failed)."""
        for one in formats:
            cursor = QTextCursor(self.edit.document())
            cursor.setPosition(one.start)
            cursor.setPosition(one.end, QTextCursor.MoveMode.KeepAnchor)
            for what, value in (
                (BOLD, one.bold),
                (ITALIC, one.italic),
                (COLOR, QColor.fromRgbF(*one.color) if one.color else None),
                (SCALE, one.scale),
                (FONT, one.font),
                (LINE, one.underline),
            ):
                if value is not None:
                    self.edit.setTextCursor(cursor)
                    self._give(what, value)

    def _look(self) -> tuple:
        lines = (self.align, self.leading)
        return (*super()._look()[:-1], self.formats + (lines if any(lines) else ()))

    @property
    def text(self) -> str:
        return clean(self.edit.toPlainText())

    def give_style(self, font=None, size=None, color=None, bold=None) -> dict:
        return {}  # the look is the one of the document

    def _screen_font(self) -> QFont:
        font = QFont()
        font.setFamilies([self._real_font, *SCREEN_FAMILIES[self.font_name]])
        font.setPixelSize(max(1, round(self.size * self._zoom)))
        font.setBold(self.bold)
        font.setItalic(self.paragraph.italic)
        font.setKerning(False)
        letters, wide = self.paragraph.probe
        shown = QFontMetricsF(font).horizontalAdvance(letters) if letters else 0.0
        if shown > 0 and wide > 0:
            apart = 100.0 * wide * self._zoom / shown
            self._apart = max(NARROWEST, min(WIDEST, apart))
            font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, self._apart)
        return font

    def _paper(self) -> str:
        return self.paper.name()

    # ---- its place ------------------------------------------------------------

    def _shown_width(self, metrics: QFontMetricsF, step: float) -> int:
        wide = self.width_chosen or self.paragraph.width
        # A little more than the page: its letters are not exactly as wide.
        return max(24, round(wide * self._zoom) + 2)

    def set_width(self, width: float) -> None:
        self.width_chosen = max(SMALLEST_WIDTH, width) if width else 0.0
        self._arrange()
        self.edit.setFocus()

    def _grip_dragged(self, moved: int) -> None:
        if not self._drag_width:
            self._drag_width = self.width_chosen or self.paragraph.width
        wanted = self._drag_width + moved / self._zoom
        self.width_chosen = max(SMALLEST_WIDTH, min(self._room, wanted))
        self._arrange()

    def _lift(self, metrics: QFontMetricsF) -> int:
        layout = self.edit.document().begin().layout()
        line = layout.lineAt(0) if layout.lineCount() else None
        base = metrics.ascent() if line is None or not line.isValid() else line.y() + line.ascent()
        return round(base - FIRST_BASELINE * self.size * self._zoom * self._tallest)

    def _arrange(self) -> None:
        if not self._ready:
            return
        if abs(self._drawn_zoom - self._zoom) > 1e-6:
            self._size_letters()
        super()._arrange()

    def _size_letters(self) -> None:
        """The letters made bigger or smaller, at the zoom of the page."""
        self._drawn_zoom = self._zoom
        scales = []
        length = 0
        for start, end, look in list(self._pieces()):
            scale = look.property(SCALE)
            if not scale:
                continue
            scales.append(scale)
            length += end - start
            cursor = QTextCursor(self.edit.document())
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            size = QTextCharFormat()
            size.setProperty(
                QTextFormat.Property.FontPixelSize, max(1, round(self.size * scale * self._zoom))
            )
            cursor.mergeCharFormat(size)
        if length < len(self.edit.toPlainText().rstrip()):
            scales.append(1.0)  # some letters are as they were
        self._tallest = max(scales, default=1.0)
        self.line_step = self._usual_step * self._tallest

    # ---- starting ----------------------------------------------------------------

    def select_words(self, words: str) -> None:
        """The words picked before opening it are picked in it too."""
        flat = " ".join(words.split())
        at = self.edit.toPlainText().find(flat) if flat else -1
        if at >= 0:
            cursor = self.edit.textCursor()
            cursor.setPosition(at)
            cursor.setPosition(at + len(flat), QTextCursor.MoveMode.KeepAnchor)
            self.edit.setTextCursor(cursor)

    def caret_at(self, place: QPoint) -> None:
        """The caret where the click was (a place of the parent)."""
        inside = self.edit.viewport().mapFrom(self.parentWidget(), place)
        self.edit.setTextCursor(self.edit.cursorForPosition(inside))
