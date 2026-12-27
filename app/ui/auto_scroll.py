"""«Desplazamiento automático»: the document moves by itself while one reads,
at the speed one likes (task V.15). Its controls go under the pages, like
those of the voice; Space stops it and starts it again."""

from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSlider, QToolButton, QWidget

from app.core.settings import Settings
from app.ui import icons

SPEED_SETTING = "auto_scroll_speed"
SLOWEST, FASTEST, USUAL = 1, 20, 5
STEP_MS = 16


def points_a_second(speed: int) -> float:
    """How much of the page goes by, in points. The usual one is about a line
    every three seconds, the pace of a calm reader; each step, a quarter more."""
    return 1.7 * 1.25 ** (speed - 1)


class AutoScrollBar(QFrame):
    """The controls, and what makes the document move."""

    closed = Signal()
    state_changed = Signal()
    ended = Signal()  # there is no more document below

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("readAloudBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAccessibleName(self.tr("Desplazamiento automático"))
        self.settings = settings
        self.view = None
        self.moving = False
        self._left = 0.0  # less than a pixel, for the next time
        self._watched: list = []
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(STEP_MS)
        self._timer.timeout.connect(self._step)

        self.play_button = self._button("pause", "", 24)
        self.title = QLabel(self.tr("Desplazamiento automático"))
        self.title.setObjectName("formBarTitle")
        self.slower = self._button("minus", self.tr("Más despacio"))
        self.faster = self._button("plus", self.tr("Más deprisa"))
        for button in (self.slower, self.faster):
            button.setAutoRepeat(True)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("zoomSlider")
        self.slider.setRange(SLOWEST, FASTEST)
        self.slider.setFixedWidth(150)
        self.slider.setAccessibleName(self.tr("Velocidad del desplazamiento"))
        kept = settings.get(SPEED_SETTING, USUAL)
        self.slider.setValue(kept if isinstance(kept, int) else USUAL)
        self.figure = QLabel()
        self.figure.setMinimumWidth(24)
        self.close_button = self._button("close", self.tr("Dejar de desplazar (Esc)"))
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 4, 8, 4)
        row.setSpacing(4)
        row.addWidget(self.play_button)
        row.addSpacing(8)
        row.addWidget(self.title)
        row.addStretch(1)
        row.addWidget(QLabel(self.tr("Velocidad:")))
        row.addWidget(self.slower)
        row.addWidget(self.slider)
        row.addWidget(self.faster)
        row.addWidget(self.figure)
        row.addSpacing(4)
        row.addWidget(self.close_button)
        self.play_button.clicked.connect(lambda: self.play_or_pause())
        self.slower.clicked.connect(lambda: self.slider.setValue(self.speed - 1))
        self.faster.clicked.connect(lambda: self.slider.setValue(self.speed + 1))
        self.slider.valueChanged.connect(self._speed_chosen)
        self.close_button.clicked.connect(lambda: self.close_bar())
        self._show_state()
        self.hide()

    def _button(self, icon: str, name: str, size: int = 18) -> QToolButton:
        button = QToolButton()
        button.setObjectName("iconButton")
        button.setIcon(icons.icon(icon))
        button.setIconSize(QSize(size, size))
        button.setMinimumSize(36, 36)
        button.setAccessibleName(name)
        button.setToolTip(name)
        return button

    # ---- what the person asks for ------------------------------------------------------

    @property
    def is_open(self) -> bool:
        return not self.isHidden()

    @property
    def speed(self) -> int:
        return self.slider.value()

    def start(self, view) -> None:
        self._follow(view)
        self.show()
        self._set_moving(True)

    def front_changed(self, view) -> None:
        """Another document is in front: there is nobody reading this one."""
        if self.view is not None and view is not self.view:
            self.close_bar()

    def play_or_pause(self) -> None:
        self._set_moving(not self.moving)

    def close_bar(self) -> None:
        was_open = self.is_open
        self._set_moving(False)
        self._follow(None)
        self.hide()
        if was_open:
            self.closed.emit()

    def _speed_chosen(self) -> None:
        self.settings.set(SPEED_SETTING, self.speed)
        self._show_state()

    def _set_moving(self, moving: bool) -> None:
        self.moving = moving and self.view is not None
        if self.moving:
            self._left = 0.0
            self._clock.start()
            self._timer.start()
        else:
            self._timer.stop()
        self._show_state()
        self.state_changed.emit()

    def _show_state(self) -> None:
        name = self.tr("Parar (Espacio)") if self.moving else self.tr("Seguir (Espacio)")
        self.play_button.setIcon(icons.icon("pause" if self.moving else "play"))
        self.play_button.setAccessibleName(name)
        self.play_button.setToolTip(name)
        self.figure.setText(str(self.speed))

    # ---- moving ------------------------------------------------------------------------

    def _bar(self):
        text = self.view.text_only
        return (text.text if text is not None else self.view).verticalScrollBar()

    def _step(self) -> None:
        passed = min(self._clock.restart(), 200) / 1000  # (after a hiccup, no jump)
        self._left += points_a_second(self.speed) * self.view.units_a_point * passed
        whole = int(self._left)
        if whole:
            self._left -= whole
            bar = self._bar()
            if bar.value() < bar.maximum():
                bar.setValue(bar.value() + whole)
            elif self.view.text_only is None or self.view.text_only.is_whole_below:
                self._set_moving(False)
                self.ended.emit()

    def _follow(self, view) -> None:
        if self.view is not None:
            self.view.text_only_changed.disconnect(self._watch)
            self.view.document_gone.disconnect(self.close_bar)
        self.view = view
        if view is not None:
            view.text_only_changed.connect(self._watch)
            view.document_gone.connect(self.close_bar)
        self._watch()

    def _watch(self, *_on) -> None:
        """Space and Esc, while the document has the keyboard."""
        for widget in self._watched:
            widget.removeEventFilter(self)
        self._watched = []
        if self.view is not None:
            self._watched = [self.view]
            if self.view.text_only is not None:
                self._watched.append(self.view.text_only.text)
        for widget in self._watched:
            widget.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if event.type() == QEvent.Type.KeyPress and not self.view.writing:
            if event.key() == Qt.Key.Key_Space and not event.modifiers():
                if not event.isAutoRepeat():
                    self.play_or_pause()
                return True
            if event.key() == Qt.Key.Key_Escape:
                self.close_bar()
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close_bar()
        else:
            super().keyPressEvent(event)
