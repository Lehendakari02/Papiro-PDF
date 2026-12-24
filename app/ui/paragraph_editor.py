"""Writing in a paragraph of the document itself («Editar texto»).

It is the writer of the text boxes (``app.ui.text_editor``) put over the
paragraph: same letter, size, colour and place, as near as the screen can. Its
bar has the size, the bold, the italics and the colours (of what is selected,
or of all of it if nothing is), whether what lies under it makes room, taking
it away, and «Hecho». Words in bold, italics or another colour are seen so, and
stay so where they are not touched.
"""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QTextOption,
)
from PySide6.QtWidgets import QCheckBox

from app.core.marker_styles import TEXT_SIZES, same_color
from app.core.paragraphs import (
    CENTRED,
    JUSTIFIED,
    RIGHT,
    SMALLEST_WIDTH,
    Format,
    PageParagraph,
    clean,
    cleaned,
)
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
        option = self.edit.document().defaultTextOption()
        option.setAlignment(
            {
                JUSTIFIED: Qt.AlignmentFlag.AlignJustify,
                CENTRED: Qt.AlignmentFlag.AlignHCenter,
                RIGHT: Qt.AlignmentFlag.AlignRight,
            }.get(paragraph.align, Qt.AlignmentFlag.AlignLeft)
        )
        option.setWrapMode(QTextOption.WrapMode.WordWrap)
        self.edit.document().setDefaultTextOption(option)
        self._show_looks()
        for piece in (self.symbols_button, *self.mark_buttons.values()):
            piece.hide()
        row = self.bar.layout()
        self.italic_button = self._button("K", self.tr("Cursiva (Ctrl+I)"), self.set_italic)
        self.italic_button.setCheckable(True)
        self.italic_button.setObjectName("textEditorItalic")
        row.insertWidget(row.indexOf(self.bold_button) + 1, self.italic_button)
        self._shortcut("Ctrl+I", lambda: self.set_italic(not self._now(ITALIC)))
        self.edit.cursorPositionChanged.connect(self._show_bar)
        self.edit.selectionChanged.connect(self._show_bar)
        self.flow_box = QCheckBox(self.tr("Mover lo de debajo"), self.bar)
        self.flow_box.setToolTip(
            self.tr("Lo que hay debajo baja o sube para dejar el hueco justo, como en Word")
        )
        self.flow_box.setChecked(flow)
        self.flow_box.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.flow_box.toggled.connect(self._flow_toggled)
        row.insertWidget(row.indexOf(self.remove_button), self.flow_box)
        self.remove_button.setToolTip(self.tr("Quitar el párrafo de la página"))
        self.save_button.setToolTip(self.tr("Dejar el párrafo así (Ctrl+Intro)"))
        self._ready = True
        self._show_style()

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
                if any(look.hasProperty(what) for what in (BOLD, ITALIC, COLOR, SCALE)):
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
            one = Format(start, end, look.property(BOLD), look.property(ITALIC), color, scale)
            if (one.bold, one.italic, one.color, one.scale) != (None,) * 4:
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
            ):
                if value is not None:
                    self.edit.setTextCursor(cursor)
                    self._give(what, value)

    def _look(self) -> tuple:
        return (*super()._look()[:-1], self.formats)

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
            font.setLetterSpacing(
                QFont.SpacingType.PercentageSpacing, max(NARROWEST, min(WIDEST, apart))
            )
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
