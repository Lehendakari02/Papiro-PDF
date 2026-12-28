"""Rows of «name: box» with the name at the height of its box.

Qt's own layout leaves the names a few points higher than boxes as tall as the
ones of this program, and lower than a slider.
"""

from PySide6.QtWidgets import QFormLayout, QLabel, QLayout, QWidget

TALLEST = 46  # over this it is a list or a text of several lines: the name goes at its top


class FormLayout(QFormLayout):
    def addRow(self, *row) -> None:  # noqa: N802 (Qt naming)
        super().addRow(*row)
        if len(row) != 2:
            return
        field = row[1]
        label = self.labelForField(field)
        if not isinstance(label, QLabel) or not label.text() or label.wordWrap():
            return
        for widget in (label, *_widgets(field)):
            widget.ensurePolished()
        if isinstance(field, QLayout):
            field.invalidate()
        name, box = label.sizeHint().height(), field.sizeHint().height()
        if box > TALLEST:
            return
        if box >= name * 7 // 4:
            label.setMinimumHeight(box)
        elif isinstance(field, QWidget):
            field.setMinimumHeight(name * 7 // 4)  # what Qt gives to the name


def _widgets(field) -> list[QWidget]:
    """The box, or the ones of a row of them."""
    if isinstance(field, QWidget):
        return [field, *field.findChildren(QWidget)]
    if not isinstance(field, QLayout):
        return []
    found = []
    for at in range(field.count()):
        item = field.itemAt(at)
        found += _widgets(item.widget() or item.layout())
    return found
