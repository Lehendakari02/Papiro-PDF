"""The whole of a message that does not fit in the status bar.

On a laptop, between the state of the document, the page and the zoom, long
hints were cut in the middle. When one does not fit it is also written just
over the bar, in as many lines as it needs, and goes away with it. It can also
offer to do what it talks about (``offer``).
"""

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtWidgets import QLabel, QStatusBar, QWidget

WIDEST = 560
OFFER_MS = 12000  # time to read it and go for it
ROOM = 14  # what the bar leaves around its message


class LongMessage(QLabel):
    def __init__(self, bar: QStatusBar, window: QWidget) -> None:
        super().__init__(window)
        self.setObjectName("longMessage")
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._bar = bar
        self._offered = None  # what a click on the message does
        self._offer_time = QTimer(self, singleShot=True, interval=OFFER_MS)
        self._offer_time.timeout.connect(self._withdraw)
        self._tip = ""  # what a button says of itself when the pointer passes over it
        self.hide()
        bar.messageChanged.connect(self._changed)
        bar.installEventFilter(self)
        window.installEventFilter(self)

    def room(self) -> int:
        """How wide a message can be in the bar without being cut."""
        inside = [
            child.x()
            for child in self._bar.findChildren(
                QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
            )
            if child.isVisible() and child.width() > 20
        ]
        return min(inside, default=self._bar.width()) - ROOM

    def offer(self, name: str, action) -> None:
        """The message now in the bar can be clicked: ``name`` says what for."""
        self._offered = action
        self._offer_time.start()
        self.setText(f"{self._bar.currentMessage()}  ›  {name}")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._place()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        action = self._offered
        if action is not None and self.rect().contains(event.position().toPoint()):
            self._withdraw()
            self._bar.clearMessage()
            action()

    def _withdraw(self) -> None:
        self._offer_time.stop()
        self._offered = None
        self.setText("")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.unsetCursor()
        self._place()

    def _changed(self, text: str) -> None:
        if self._offered is not None:
            if text == self._tip or not text:
                return  # passing over buttons on the way to it does not take it away
            self._withdraw()
        self.setText("" if text == self._tip else text)  # (that is in its own hint too)
        self._place()

    def _place(self) -> None:
        text = self.text()
        metrics = self._bar.fontMetrics()
        fits = self._offered is None and metrics.horizontalAdvance(text) <= self.room()
        if not text or not self._bar.isVisible() or fits:
            self.hide()
            return
        window = self.parentWidget()
        self.setMaximumWidth(min(WIDEST, window.width() - 16))
        self.setMinimumWidth(0)
        wide = min(metrics.horizontalAdvance(text) + 40, self.maximumWidth())
        self.resize(wide, self.heightForWidth(wide))
        corner = self._bar.mapTo(window, QPoint(8, 0))
        self.move(corner.x(), corner.y() - self.height() - 6)
        self.show()
        self.raise_()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if event.type() == QEvent.Type.StatusTip:
            self._tip = event.tip()
        elif (
            watched is self._bar
            and event.type() in (QEvent.Type.Resize, QEvent.Type.Hide)
            and self.text()
        ):
            self._place()
        elif watched is self._bar and event.type() == QEvent.Type.LayoutRequest and self.text():
            # What stands in the bar («Guardado», the page…) grows or shrinks
            # after the message came, and may cut it now.
            QTimer.singleShot(0, self, self._place)
        return super().eventFilter(watched, event)
