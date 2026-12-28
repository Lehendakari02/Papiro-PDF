"""The layers of a plan or a map, to see or hide each one."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGridLayout,
    QLabel,
    QMenu,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from app.core.layers import CHOICE, GROUP, Key, Layer
from app.ui.pdf_view import PdfView

_LAYER = Qt.ItemDataRole.UserRole


class LayerPanel(QWidget):
    """The list of layers with a box each. What is ticked is what is seen."""

    def __init__(self, view: PdfView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view = view
        self._filling = False
        self.tree = QTreeWidget()
        self.tree.setObjectName("outlineTree")
        self.tree.setAccessibleName(self.tr("Capas del documento"))
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemChanged.connect(lambda _item, _column: self._ticked())
        # A title ticks everything under it: one change for all of them.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._show_ticked)

        self.all_button = self._button(
            self.tr("Ver todas"), self.tr("Ver todas las capas"), lambda: self.show_every(True)
        )
        self.none_button = self._button(
            self.tr("Ocultar todas"),
            self.tr("Ocultar todas las capas: se ve solo lo que no está en ninguna"),
            lambda: self.show_every(False),
        )
        self.reset_button = self._button(
            self.tr("Como estaban"),
            self.tr("Volver a ver las capas con las que se abre el documento"),
            self.reset,
        )
        self.keep_button = self._button(
            self.tr("Que se abra así"),
            self.tr(
                "Guardar en el documento qué capas se ven al abrirlo, también en otros "
                "programas. Se puede deshacer"
            ),
            lambda: self.view.open_with_these_layers(),
        )
        self.note = QLabel(
            self.tr("Lo que ocultas no se borra. Se imprime y se exporta lo que ves.")
        )
        self.note.setObjectName("panelEmpty")
        self.note.setWordWrap(True)
        buttons = QGridLayout()
        buttons.setSpacing(4)
        buttons.addWidget(self.all_button, 0, 0)
        buttons.addWidget(self.none_button, 0, 1)
        buttons.addWidget(self.reset_button, 1, 0)
        buttons.addWidget(self.keep_button, 1, 1)
        buttons.setColumnStretch(2, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.note)
        layout.addLayout(buttons)
        view.layers_changed.connect(self.rebuild)
        self.rebuild()

    def _button(self, text: str, tip: str, action) -> QToolButton:
        button = QToolButton()
        button.setObjectName("panelTab")
        button.setText(text)
        button.setToolTip(tip)
        button.setMinimumHeight(32)
        button.clicked.connect(lambda _checked=False: action())
        return button

    # ---- the list ---------------------------------------------------------

    def items(self) -> dict[Key, QTreeWidgetItem]:
        found = {}
        walk = QTreeWidgetItemIterator(self.tree)
        while walk.value() is not None:
            item = walk.value()
            found[item.data(0, _LAYER).key] = item
            walk += 1
        return found

    def rebuild(self) -> None:
        """Say how the layers are now. The same ones keep what was folded."""
        layers = self.view.layers
        self._timer.stop()
        items = self.items()
        self._filling = True
        try:
            if list(items) != [layer.key for layer in layers]:
                self._fill(layers)
                items = self.items()
            for layer in layers:
                self._say(items[layer.key], layer)
        finally:
            self._filling = False
        chosen = [layer for layer in layers if layer.kind != GROUP]
        free = [layer for layer in chosen if not layer.locked]
        self.all_button.setEnabled(any(not layer.on for layer in free))
        self.none_button.setEnabled(any(layer.on for layer in free))
        changed = any(layer.on != layer.opens for layer in chosen)
        self.reset_button.setEnabled(changed)
        self.keep_button.setEnabled(changed)

    def _fill(self, layers: tuple[Layer, ...]) -> None:
        self.tree.clear()
        above: list[QTreeWidgetItem] = []  # the last one of each depth
        for layer in layers:
            item = QTreeWidgetItem([layer.name or self.tr("Sin nombre")])
            item.setData(0, _LAYER, layer)
            del above[layer.depth :]
            if above:
                above[-1].addChild(item)
            else:
                self.tree.addTopLevelItem(item)
            above.append(item)
        self.tree.expandAll()

    def _say(self, item: QTreeWidgetItem, layer: Layer) -> None:
        item.setData(0, _LAYER, layer)
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if layer.kind == GROUP:
            if item.childCount():
                item.setFlags(
                    flags | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate
                )
            else:
                item.setFlags(flags)
            return
        if layer.locked:
            item.setFlags(Qt.ItemFlag.ItemIsSelectable)
            item.setToolTip(0, self.tr("El documento no deja cambiar esta capa"))
        else:
            item.setFlags(flags | Qt.ItemFlag.ItemIsUserCheckable)
            item.setToolTip(
                0,
                self.tr("De estas capas se ve una cada vez") if layer.kind == CHOICE else "",
            )
        item.setCheckState(0, Qt.CheckState.Checked if layer.on else Qt.CheckState.Unchecked)

    # ---- seeing and hiding --------------------------------------------------

    def _ticked(self) -> None:
        if not self._filling:
            self._timer.start()

    def _show_ticked(self) -> None:
        items = self.items()
        wished = []
        for layer in self.view.layers:
            item = items.get(layer.key)
            if item is None or layer.kind == GROUP or layer.locked:
                continue
            on = item.checkState(0) == Qt.CheckState.Checked
            if on != layer.on:
                wished.append((layer.key, on))
        self.view.show_layers(tuple(wished))

    def _free(self) -> list[Layer]:
        return [layer for layer in self.view.layers if layer.kind != GROUP and not layer.locked]

    def show_every(self, on: bool) -> None:
        self.view.show_layers(tuple((layer.key, on) for layer in self._free() if layer.on != on))

    def show_only(self, key: Key) -> None:
        self.view.show_layers(tuple((layer.key, layer.key == key) for layer in self._free()))

    def reset(self) -> None:
        self.view.show_layers(tuple((layer.key, layer.opens) for layer in self._free()))

    def _menu(self, position: QPoint) -> None:
        menu = self.menu_for(self.tree.itemAt(position))
        menu.exec(self.tree.viewport().mapToGlobal(position))
        menu.deleteLater()

    def menu_for(self, item: QTreeWidgetItem | None) -> QMenu:
        menu = QMenu(self)
        layer = item.data(0, _LAYER) if item is not None else None
        if layer is not None and layer.kind != GROUP and not layer.locked:
            menu.addAction(self.tr("Ver solo esta capa"), lambda key=layer.key: self.show_only(key))
            menu.addAction(
                self.tr("Ocultar esta capa") if layer.on else self.tr("Ver esta capa"),
                lambda one=layer: self.view.show_layers(((one.key, not one.on),)),
            )
            menu.addSeparator()
        for button in (self.all_button, self.none_button, self.reset_button, self.keep_button):
            action = menu.addAction(button.text(), button.click)
            action.setEnabled(button.isEnabled())
        return menu
