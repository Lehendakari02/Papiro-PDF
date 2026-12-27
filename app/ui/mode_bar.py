"""The row of the top: the menu, saving, the modes, the search and the help.

The four modes are always in sight. When there is no room for everything (a
small window, a large interface, a language with long words) the rest gives
way first: the search box, the words of the finder of functions and, last,
the drawings of the modes.
"""

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QTabBar, QWidget

FEWEST = 120  # what the modes can be left with: then they slide with arrows


class ModeBar(QWidget):
    def __init__(self, tabs: QTabBar, search: QLineEdit, finder: QPushButton) -> None:
        super().__init__()
        self._tabs, self._search, self._finder = tabs, search, finder
        self._words = finder.text()
        self._icons = tabs.iconSize()
        self._level = 0
        self.row = QHBoxLayout(self)

    def _show(self, level: int) -> None:
        self._level = level
        name = self._words.split("   ")[0]  # without its keys
        self._finder.setText((self._words, name, "", "")[level])
        self._tabs.setIconSize(QSize(0, 0) if level == 3 else self._icons)

    def _needed(self) -> int:
        """The width with the search box at its smallest and everything else whole."""
        margins = self.row.contentsMargins()
        total, shown = margins.left() + margins.right(), 0
        for index in range(self.row.count()):
            item = self.row.itemAt(index)
            if item.spacerItem() is not None:
                continue
            whole = self._search.minimumWidth() if item.widget() is self._search else None
            total += item.sizeHint().width() if whole is None else whole
            shown += 1
        return total + self.row.spacing() * (shown - 1)

    def arrange(self) -> None:
        self._tabs.setMinimumWidth(0)
        for level in range(4):
            self._show(level)
            if self._needed() <= self.width():
                self._tabs.setMinimumWidth(self._tabs.sizeHint().width())
                return

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self.arrange()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        """What it can be made as narrow as, whatever it shows now."""
        hint = super().minimumSizeHint()
        less = max(0, self._tabs.minimumWidth() - FEWEST)
        drawing = self._finder.iconSize().width() + 30
        less += max(0, self._finder.minimumSizeHint().width() - drawing)
        return QSize(hint.width() - less, hint.height())
