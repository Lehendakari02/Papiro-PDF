"""Red wavy lines under badly written words, and the right-click menu to fix them.

``attach(box)`` gives spell checking to a box where the person writes: the
texts written on the page, the sticky notes, the boxes of a form and the
window of «Editar texto». It works with QTextEdit, QPlainTextEdit and
QLineEdit (one-line boxes get their lines drawn on top, since they have no
QTextDocument).

The word being typed is not marked until the cursor leaves it, as in Word: a
half-written word is not a mistake yet. The right button on a marked word
offers the suggestions, «Añadir al diccionario» and «Omitir», above the usual
Cut, Copy and Paste.
"""

from __future__ import annotations

import weakref

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QPainter,
    QPen,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import QLineEdit, QMenu, QPlainTextEdit, QTextEdit, QWidget

from app.core import spelling
from app.core.settings import Settings

MISTAKE_COLOR = QColor(220, 30, 30)

_settings: Settings | None = None
_live: weakref.WeakSet = weakref.WeakSet()  # every checker attached, to refresh them


def configure(settings: Settings) -> None:
    """Read the choices (on or off, language) from these settings."""
    global _settings
    _settings = settings


def active() -> bool:
    return _settings is not None and spelling.wanted(_settings) and spelling.speller().available


def _choice() -> str:
    return spelling.language_choice(_settings) if _settings is not None else spelling.AUTOMATIC


def refresh_all() -> None:
    """The settings changed: mark again everything open."""
    for checker in list(_live):
        try:
            checker.refresh()
        except RuntimeError:  # its box was closed meanwhile
            _live.discard(checker)


def _added_word() -> None:
    refresh_all()


def attach(box: QWidget) -> _Base | None:
    """Spell checking for ``box`` (kept alive by it). None for a password box."""
    if isinstance(box, QLineEdit):
        if box.echoMode() != QLineEdit.EchoMode.Normal:
            return None
        checker: _Base = _LineChecker(box)
    elif isinstance(box, (QTextEdit, QPlainTextEdit)):
        checker = _DocumentChecker(box)
    else:
        return None
    speller = spelling.speller()
    if _added_word not in speller.changed:
        speller.changed.append(_added_word)
    _live.add(checker)
    return checker


class _Base(QObject):
    """What both kinds share: the menu of the right button."""

    def __init__(self, box: QWidget) -> None:
        super().__init__(box)
        self.box = box

    def refresh(self) -> None:  # pragma: no cover - each kind has its own
        raise NotImplementedError

    def text(self) -> str:  # pragma: no cover
        raise NotImplementedError

    def language(self) -> str | None:
        return spelling.speller().language_for(self.text(), _choice())

    def mistake_at(self, place: int) -> tuple[int, int, str] | None:
        """The marked word that ``place`` (a place in the text) is in."""
        if not active():
            return None
        found = spelling.word_at(self.text(), place)
        if found is None:
            return None
        start, end, word = found
        language = self.language()
        if language is None or not spelling.worth_checking(word):
            return None
        if spelling.speller().is_correct(word, language):
            return None
        return start, end, word

    def fill_menu(self, menu: QMenu, mistake: tuple[int, int, str]) -> None:
        """Put the suggestions and the two choices on top of ``menu``."""
        start, end, word = mistake
        speller = spelling.speller()
        language = self.language() or spelling.SPANISH
        first = menu.actions()[0] if menu.actions() else None
        added: list[QAction] = []
        offered = speller.suggestions(word, language)
        if offered:
            for suggestion in offered:
                action = QAction(suggestion, menu)
                bold = QFont(action.font())
                bold.setBold(True)
                action.setFont(bold)
                action.triggered.connect(lambda _c=False, s=suggestion: self.replace(start, end, s))
                added.append(action)
        else:
            none = QAction(self.tr("(Sin sugerencias)"), menu)
            none.setEnabled(False)
            added.append(none)
        separator = QAction(menu)
        separator.setSeparator(True)
        added.append(separator)
        add = QAction(self.tr("Añadir «{0}» al diccionario").format(word), menu)
        add.triggered.connect(lambda: speller.add(word))
        added.append(add)
        ignore = QAction(self.tr("Omitir"), menu)
        ignore.setToolTip(self.tr("No marcar esta palabra hasta cerrar el programa"))
        ignore.triggered.connect(lambda: speller.ignore(word))
        added.append(ignore)
        if first is not None:
            separator = QAction(menu)
            separator.setSeparator(True)
            added.append(separator)
        menu.insertActions(first, added)

    def replace(self, start: int, end: int, word: str) -> None:  # pragma: no cover
        raise NotImplementedError


class _Highlighter(QSyntaxHighlighter):
    def __init__(self, owner: _DocumentChecker) -> None:
        super().__init__(owner.box.document())
        self.owner = owner
        self.mark = QTextCharFormat()
        self.mark.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SpellCheckUnderline)
        self.mark.setUnderlineColor(MISTAKE_COLOR)

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt naming)
        if not active():
            return
        language = self.owner.language()
        if language is None:
            return
        block = self.currentBlock()
        typing = self.owner.typing_at - block.position()
        for start, end, _word in spelling.speller().mistakes(text, language=language):
            if end == typing:
                continue  # still being written
            self.setFormat(start, end - start, self.mark)


class _DocumentChecker(_Base):
    def __init__(self, box: QTextEdit | QPlainTextEdit) -> None:
        super().__init__(box)
        self.typing_at = -1
        self._language: str | None = None
        self._language_of = None
        # Before the highlighter: it must know where the typing is when it marks.
        box.document().contentsChange.connect(self._contents_change)
        self.highlighter = _Highlighter(self)
        box.textChanged.connect(self._text_changed)
        box.cursorPositionChanged.connect(self._cursor_moved)
        box.viewport().installEventFilter(self)
        box.installEventFilter(self)
        self.highlighter.rehighlight()  # what is there already, at once

    def text(self) -> str:
        return self.box.toPlainText()

    def language(self) -> str | None:
        text = self.text()
        if text != self._language_of:
            self._language_of = text
            self._language = spelling.speller().language_for(text, _choice())
        return self._language

    def refresh(self) -> None:
        self._language_of = None
        self.highlighter.rehighlight()

    def _contents_change(self, place: int, removed: int, added: int) -> None:
        if removed != added:  # written or deleted, not only restyled
            self.typing_at = place + added

    def _text_changed(self) -> None:
        before = self._language
        if self.language() != before:
            self.highlighter.rehighlight()

    def _cursor_moved(self) -> None:
        if self.typing_at < 0:
            return
        place = self.box.textCursor().position()
        word = spelling.word_at(self.text(), self.typing_at)
        if word is not None and word[0] <= place <= word[1]:
            return  # still in the word being written
        old = self.box.document().findBlock(self.typing_at)
        self.typing_at = -1
        if old.isValid():
            self.highlighter.rehighlightBlock(old)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if event.type() == QEvent.Type.FocusOut and watched is self.box:
            self._cursor_moved_away()
        if event.type() == QEvent.Type.ContextMenu and watched is self.box.viewport():
            menu = self.menu_at(event.pos())
            if menu is not None:
                menu.exec(event.globalPos())
                menu.deleteLater()
                return True
        return super().eventFilter(watched, event)

    def menu_at(self, pos: QPoint) -> QMenu | None:
        """The menu of the right button at ``pos`` (of the viewport), if a
        marked word is there."""
        mistake = self.mistake_at(self.box.cursorForPosition(pos).position())
        if mistake is None:
            return None
        self._cursor_moved_away()
        menu = self.box.createStandardContextMenu(pos)
        self.fill_menu(menu, mistake)
        return menu

    def _cursor_moved_away(self) -> None:
        if self.typing_at >= 0:
            old = self.box.document().findBlock(self.typing_at)
            self.typing_at = -1
            if old.isValid():
                self.highlighter.rehighlightBlock(old)

    def replace(self, start: int, end: int, word: str) -> None:
        cursor = QTextCursor(self.box.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(word)
        self.box.setTextCursor(cursor)
        self.box.setFocus(Qt.FocusReason.OtherFocusReason)


class _LineChecker(_Base):
    """A one-line box: the wavy lines are drawn on top of it."""

    def __init__(self, box: QLineEdit) -> None:
        super().__init__(box)
        self.typing_at = -1  # where the person is writing a word
        box.installEventFilter(self)
        box.textChanged.connect(lambda _text: box.update())
        box.textEdited.connect(lambda _text: setattr(self, "typing_at", box.cursorPosition()))
        box.cursorPositionChanged.connect(self._cursor_moved)

    def _cursor_moved(self, _old: int, new: int) -> None:
        if self.typing_at < 0 or new == self.typing_at:
            return
        word = spelling.word_at(self.text(), self.typing_at)
        if word is None or not word[0] <= new <= word[1]:
            self.typing_at = -1
            self.box.update()

    def text(self) -> str:
        return self.box.text()

    def refresh(self) -> None:
        self.box.update()

    def _x_of(self, place: int) -> float:
        """Where the letter at ``place`` starts, in the box."""
        box = self.box
        metrics = box.fontMetrics()
        text = box.text()
        # The cursor is the one place Qt tells; the rest is measured from it.
        here = box.cursorRect().center().x()
        cursor = box.cursorPosition()
        return (
            here
            + metrics.horizontalAdvance(text[:place])
            - metrics.horizontalAdvance(text[:cursor])
        )

    def mistakes(self) -> list[tuple[int, int, str]]:
        if not active():
            return []
        text = self.text()
        found = spelling.speller().mistakes(text, _choice())
        return [item for item in found if item[1] != self.typing_at]

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if watched is not self.box:
            return super().eventFilter(watched, event)
        kind = event.type()
        if kind == QEvent.Type.Paint:
            self.box.event(event)  # the box itself first
            self._draw()
            return True
        if kind == QEvent.Type.FocusOut:
            self.typing_at = -1
            self.box.update()
        if kind == QEvent.Type.ContextMenu:
            menu = self.menu_at(event.pos())
            if menu is not None:
                menu.exec(event.globalPos())
                menu.deleteLater()
                return True
        return super().eventFilter(watched, event)

    def menu_at(self, pos: QPoint) -> QMenu | None:
        mistake = self.mistake_at(self.box.cursorPositionAt(pos))
        if mistake is None:
            return None
        menu = self.box.createStandardContextMenu()
        self.fill_menu(menu, mistake)
        return menu

    def _draw(self) -> None:
        found = self.mistakes()
        if not found:
            return
        box = self.box
        metrics = box.fontMetrics()
        middle = box.cursorRect().center().y()
        base = middle + (metrics.ascent() - metrics.descent()) / 2 + 2
        painter = QPainter(box)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(MISTAKE_COLOR, 1))
        painter.setClipRect(box.rect().adjusted(2, 0, -2, 0))
        for start, end, _word in found:
            left, right = self._x_of(start), self._x_of(end)
            draw_wave(painter, left, right, base)
        painter.end()

    def replace(self, start: int, end: int, word: str) -> None:
        box = self.box
        box.setSelection(start, end - start)
        box.insert(word)
        box.setFocus(Qt.FocusReason.OtherFocusReason)


def draw_wave(painter: QPainter, left: float, right: float, y: float) -> None:
    """A small zigzag from ``left`` to ``right``, as Windows draws them."""
    step = 2.0
    points: list[QPoint] = []
    x, up = left, True
    while x <= right:
        points.append(QPoint(round(x), round(y - (step if up else 0))))
        x += step
        up = not up
    if len(points) > 1:
        painter.drawPolyline(points)
