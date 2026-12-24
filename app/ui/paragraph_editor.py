"""Writing in a paragraph of the document itself («Editar texto»).

It is the writer of the text boxes (``app.ui.text_editor``) put over the
paragraph: same letter, size, colour and place, as near as the screen can. Its
bar only has what makes sense there: whether what lies under it makes room,
taking it away, and «Hecho». Words in bold, italics or another colour are seen
so, and stay so where they are not touched.
"""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QTextCharFormat, QTextCursor, QTextOption
from PySide6.QtWidgets import QCheckBox

from app.core.paragraphs import CENTRED, JUSTIFIED, RIGHT, SMALLEST_WIDTH, PageParagraph
from app.ui.text_editor import FIRST_BASELINE, SCREEN_FAMILIES, TextEditor, on_paper

# How much the letters of the screen are drawn apart (or closer) to be as wide
# as the ones of the page.
NARROWEST, WIDEST = 80.0, 125.0


class ParagraphEditor(TextEditor):
    """Write in, move or take away one paragraph of the document."""

    flow_changed = Signal(bool)
    keeps_look = True  # its look is the paragraph's: the text tool does not change it

    def __init__(self, paragraph: PageParagraph, paper: QColor, flow: bool, parent) -> None:
        self.paragraph = paragraph
        self.paper = QColor(paper)
        self._real_font = paragraph.font
        self._apart = 100.0
        self.line_step = max(0.8, min(4.0, paragraph.step / max(1.0, paragraph.size)))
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
        for piece in (
            self.bigger_button,
            self.size_label,
            self.smaller_button,
            self.bold_button,
            self.symbols_button,
            *self.mark_buttons.values(),
            *self.ink_buttons,
        ):
            piece.hide()
        self.flow_box = QCheckBox(self.tr("Mover lo de debajo"), self.bar)
        self.flow_box.setToolTip(
            self.tr("Lo que hay debajo baja o sube para dejar el hueco justo, como en Word")
        )
        self.flow_box.setChecked(flow)
        self.flow_box.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.flow_box.toggled.connect(self._flow_toggled)
        self.bar.layout().insertWidget(0, self.flow_box)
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
        return round(base - FIRST_BASELINE * self.size * self._zoom)

    def _arrange(self) -> None:
        if self._ready:
            super()._arrange()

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
