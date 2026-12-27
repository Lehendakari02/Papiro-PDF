"""A list of colours by name, and «Otro…» to choose any."""

from __future__ import annotations

from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QColorDialog, QComboBox

from app.core.commands import Color
from app.ui.color_menu import qcolor

OTHER = "otro"


def _icon(color: Color) -> QIcon:
    picture = QPixmap(32, 32)
    picture.fill(QColor(0, 0, 0, 0))
    painter = QPainter(picture)
    painter.setPen(QColor(128, 128, 128))
    painter.setBrush(qcolor(color))
    painter.drawRoundedRect(3, 3, 25, 25, 4, 4)
    painter.end()
    return QIcon(picture)


class ColorBox(QComboBox):
    """``colors`` are (key, name, colour). ``remembered()`` gives the key, or
    «#rrggbb» for another colour, and ``choose`` takes either."""

    def __init__(self, colors, chosen: object = None) -> None:
        super().__init__()
        self.ask = None  # the tests answer here instead of the window of colours
        self._colors: dict[str, Color] = {}
        for key, name, color in colors:
            self._colors[key] = color
            self.addItem(_icon(color), name, key)
        self.addItem(self.tr("Otro color…"), OTHER)
        self._last = 0
        self.choose(chosen)
        self.activated.connect(self._activated)

    @property
    def color(self) -> Color:
        return self._colors.get(self.currentData()) or next(iter(self._colors.values()))

    def remembered(self) -> str:
        key = self.currentData()
        return qcolor(self.color).name() if key == OTHER else key

    def choose(self, chosen: object) -> None:
        if isinstance(chosen, str) and chosen.startswith("#") and QColor(chosen).isValid():
            self._set_other(QColor(chosen))
            return
        index = self.findData(chosen)
        self.setCurrentIndex(index if index >= 0 and chosen != OTHER else 0)
        self._last = self.currentIndex()

    def _set_other(self, color: QColor) -> None:
        self._colors[OTHER] = (color.redF(), color.greenF(), color.blueF())
        index = self.findData(OTHER)
        self.setItemIcon(index, _icon(self._colors[OTHER]))
        self.setCurrentIndex(index)
        self._last = index

    def _activated(self, index: int) -> None:
        if self.itemData(index) != OTHER:
            self._last = index
            return
        start = qcolor(self._colors.get(OTHER) or self._colors[self.itemData(0)])
        ask = self.ask or (
            lambda color: QColorDialog.getColor(color, self, self.tr("Elegir un color"))
        )
        color = ask(start)
        if color.isValid():
            known = OTHER in self._colors
            self._set_other(color)
            if known:  # the same item with another colour: nobody else would tell
                self.currentIndexChanged.emit(index)
        else:
            self.setCurrentIndex(self._last)
