"""The panel of a note that others have written or answered: what each one
says, and a place to answer (or to correct what is written).

It floats over the document like the panel of one's own notes, and closes
the same way: "Responder" (or Ctrl+Intro, or a click outside) keeps what was
written; Esc leaves everything as it was.
"""

from datetime import datetime

from PySide6.QtCore import QLocale, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core.conversations import MAX_AUTHOR, Message
from app.ui import spelling as spell_marks

PANEL_WIDTH = 360
MESSAGES_HEIGHT = 260  # at most: then they scroll
EDIT_HEIGHT = 70


def when_said(when: str) -> str:
    """«25/12/2026 10:30», as this computer writes dates ("" if not known)."""
    try:
        moment = datetime.fromisoformat(when)
    except ValueError:
        return ""
    return QLocale().toString(moment, QLocale.FormatType.ShortFormat)


class ConversationPanel(QFrame):
    """``saved`` carries what was written: an answer, or (``editing`` not
    None) the new words of that message. ``removed`` takes the note away
    with its answers and ``answer_removed`` only one of them."""

    saved = Signal(str)
    removed = Signal()
    answer_removed = Signal(object)
    closed = Signal()

    def __init__(
        self,
        thread: tuple[Message, ...],
        author: str = "",
        title: str = "",
        parent: QWidget | None = None,
        remove_text: str = "",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("notePanel")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAutoFillBackground(True)
        self.setFixedWidth(PANEL_WIDTH)
        self.thread = thread
        self.editing: Message | None = None
        self._answer = ""  # what was being answered when a message was opened to change it
        self._done = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.title = QLabel(title or self.tr("Nota"))
        self.title.setObjectName("notePanelTitle")
        self.title.setWordWrap(True)
        layout.addWidget(self.title)

        inside = QWidget()
        messages = QVBoxLayout(inside)
        messages.setContentsMargins(0, 0, 6, 0)
        messages.setSpacing(10)
        self.edit_buttons: list[QToolButton] = []
        for index, message in enumerate(thread):
            if index or message.text or message.author:
                messages.addWidget(self._message(message, index > 0))
        messages.addStretch(1)
        self.messages = QScrollArea()
        self.messages.setWidgetResizable(True)
        self.messages.setFrameShape(QFrame.Shape.NoFrame)
        self.messages.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.messages.setWidget(inside)
        self._inside = inside
        layout.addWidget(self.messages)

        self.edit = QPlainTextEdit()
        self.spelling = spell_marks.attach(self.edit)
        self.edit.setTabChangesFocus(True)
        self.edit.setFixedHeight(EDIT_HEIGHT)
        layout.addWidget(self.edit)

        self.author_row = QWidget()
        signed = QHBoxLayout(self.author_row)
        signed.setContentsMargins(0, 0, 0, 0)
        label = QLabel(self.tr("Tu &nombre:"))
        self.author_edit = QLineEdit(author)
        self.author_edit.setMaxLength(MAX_AUTHOR)
        self.author_edit.setPlaceholderText(self.tr("para que se sepa quién responde"))
        self.author_edit.setToolTip(
            self.tr("Se guarda en el PDF junto a tu respuesta. Puedes dejarlo vacío.")
        )
        label.setBuddy(self.author_edit)
        signed.addWidget(label)
        signed.addWidget(self.author_edit, 1)
        layout.addWidget(self.author_row)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.remove_button = QPushButton(remove_text or self.tr("Borrar la nota"))
        self.remove_button.setToolTip(self.tr("Quitarla de la página, con sus respuestas"))
        self.remove_button.clicked.connect(self.remove)
        row.addWidget(self.remove_button)
        row.addStretch(1)
        self.cancel_button = QPushButton(self.tr("Cerrar"))
        self.cancel_button.clicked.connect(self._close_or_back)
        row.addWidget(self.cancel_button)
        self.save_button = QPushButton()
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.save)
        row.addWidget(self.save_button)
        layout.addLayout(row)
        self.edit.textChanged.connect(self._update)

        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(self.save)
        escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        escape.activated.connect(self._close_or_back)
        self._update()

    def _message(self, message: Message, answer: bool) -> QWidget:
        """Who, when and what, with its small buttons."""
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(16 if answer else 0, 0, 0, 0)
        column.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(4)
        who = message.author or self.tr("Sin nombre")
        when = when_said(message.when)
        about = QLabel(f"{who}  ·  {when}" if when else who)
        about.setObjectName("dialogNote")
        about.setTextFormat(Qt.TextFormat.PlainText)
        about.setWordWrap(True)
        head.addWidget(about, 1)
        if message.text:
            change = QToolButton()
            change.setText(self.tr("Cambiar"))
            change.setAutoRaise(True)
            change.setAccessibleName(self.tr("Cambiar lo que dice {0}").format(who))
            change.clicked.connect(lambda _checked=False: self.change(message))
            self.edit_buttons.append(change)
            head.addWidget(change)
        if answer:
            remove = QToolButton()
            remove.setText(self.tr("Borrar"))
            remove.setAutoRaise(True)
            remove.setAccessibleName(self.tr("Borrar la respuesta de {0}").format(who))
            remove.clicked.connect(lambda _checked=False: self._remove_answer(message))
            head.addWidget(remove)
        column.addLayout(head)
        if message.text:
            text = QLabel(message.text)
            text.setTextFormat(Qt.TextFormat.PlainText)  # what others write is never code
            text.setWordWrap(True)
            text.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
                | Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
            column.addWidget(text)
        return box

    # ---- answering or changing -------------------------------------------------

    def _update(self) -> None:
        changing = self.editing is not None
        name = self.tr("Cambiar la nota") if changing else self.tr("Escribe tu respuesta…")
        self.edit.setPlaceholderText("" if changing else name)
        self.edit.setAccessibleName(name)
        self.author_row.setVisible(not changing)
        self.cancel_button.setText(self.tr("Cancelar") if changing else self.tr("Cerrar"))
        self.save_button.setText(self.tr("Guardar") if changing else self.tr("Responder"))
        self.save_button.setToolTip(
            self.tr("Guardar (Ctrl+Intro)") if changing else self.tr("Responder (Ctrl+Intro)")
        )
        self.save_button.setEnabled(bool(self.text))

    def change(self, message: Message) -> None:
        """Open a message in the box below, to write it in another way."""
        if self.editing is None:
            self._answer = self.edit.toPlainText()
        self.editing = message
        self.edit.setPlainText(message.text)
        self._update()
        self.edit.setFocus()
        self.edit.selectAll()

    def _close_or_back(self) -> None:
        if self.editing is None:
            self.cancel()
            return
        self.editing = None  # back to the answer, as it was
        self.edit.setPlainText(self._answer)
        self._update()

    # ---- as the panel of one's own notes -----------------------------------------

    @property
    def text(self) -> str:
        return self.edit.toPlainText().strip()

    @property
    def author(self) -> str:
        return " ".join(self.author_edit.text().split())

    def place_near(self, point: QPoint) -> None:
        """Next to a place of the parent, without leaving it."""
        width = PANEL_WIDTH - 24
        wanted = max(self._inside.layout().heightForWidth(width - 6), 20) + 4
        self.messages.setFixedHeight(min(MESSAGES_HEIGHT, wanted))
        self.adjustSize()
        parent = self.parentWidget()
        if parent is None:
            self.move(point)
            return
        x = min(point.x() + 14, parent.width() - self.width() - 8)
        y = min(point.y() + 14, parent.height() - self.height() - 8)
        self.move(max(8, x), max(8, y))

    def start(self) -> None:
        self.show()
        self.raise_()
        self.edit.setFocus()
        bar = self.messages.verticalScrollBar()
        QTimer.singleShot(0, self, lambda: bar.setValue(bar.maximum()))  # the last answer

    def save(self) -> None:
        if self._done:
            return
        same = self.editing is not None and self.text == self.editing.text.strip()
        if self.text and not same:
            self._finish(self.saved, self.text)
        else:
            self._finish()

    def remove(self) -> None:
        if not self._done:
            self._finish(self.removed)

    def _remove_answer(self, message: Message) -> None:
        if not self._done:
            self._finish(self.answer_removed, message)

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
