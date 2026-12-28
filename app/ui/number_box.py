"""The boxes for a number, with room before it.

Qt leaves out, in a box with its own arrows, the space on the left that the
style sheet asks for: the number was stuck to the frame.
"""

from PySide6.QtWidgets import QDoubleSpinBox, QSpinBox, QWidget

ROOM = 7


class NumberBox(QSpinBox):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.lineEdit().setTextMargins(ROOM, 0, 0, 0)


class DecimalBox(QDoubleSpinBox):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.lineEdit().setTextMargins(ROOM, 0, 0, 0)
