"""The panel «Medidas»: what to measure, the scale of the page and the list of
everything measured in the document, with what it adds up to (task V.5)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core import measures
from app.core.annotation_list import Entry
from app.core.drawing import AREA, DISTANCE, PERIMETER
from app.ui.annotation_panel import DOT, _dot
from app.ui.measure_tool import MEASURE_TOOL
from app.ui.shape_icons import shape_icon

REFRESH_MS = 250


class MeasurePanel(QWidget):
    """Everything about measuring, at hand beside the plan."""

    kind_wanted = Signal(str)  # take the tool and measure this
    scale_wanted = Signal()  # change the scale of the page
    title_wanted = Signal(object)  # the entry to be given a name
    remove_wanted = Signal(object)  # the entries to take away
    snapping_wanted = Signal(bool)
    said = Signal(str)

    def __init__(self, view, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view = view
        self.tool = view.measure_tool
        self.entries: list[Entry] = []
        self._old = True  # the list has to be read again when it is seen

        self.kind_names = {
            DISTANCE: self.tr("Distancia"),
            PERIMETER: self.tr("Perímetro"),
            AREA: self.tr("Superficie"),
        }
        tips = {
            DISTANCE: self.tr("Un clic en cada extremo"),
            PERIMETER: self.tr("Un clic en cada esquina y doble clic en la última"),
            AREA: self.tr("Un clic en cada esquina y doble clic en la última"),
        }
        kinds = QHBoxLayout()
        kinds.setSpacing(2)
        self.kind_group = QButtonGroup(self)
        self.kind_group.setExclusive(False)
        self.kind_buttons: dict[str, QToolButton] = {}
        for kind, name in self.kind_names.items():
            button = QToolButton()
            button.setObjectName("panelTab")
            button.setText(name)
            button.setIcon(shape_icon(kind))
            button.setIconSize(QSize(22, 22))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setCheckable(True)
            button.setToolTip(tips[kind])
            button.setMinimumWidth(button.sizeHint().width())
            button.clicked.connect(lambda _checked=False, k=kind: self._kind_clicked(k))
            self.kind_group.addButton(button)
            self.kind_buttons[kind] = button
            kinds.addWidget(button, 1)

        self.scale_label = QLabel()
        self.scale_label.setWordWrap(True)
        self.scale_button = QPushButton(self.tr("Escala…"))
        self.scale_button.setToolTip(
            self.tr("Poner o cambiar la escala: escribiéndola o midiendo algo conocido")
        )
        self.scale_button.clicked.connect(lambda _checked=False: self.scale_wanted.emit())
        scale = QHBoxLayout()
        scale.addWidget(self.scale_label, 1)
        scale.addWidget(self.scale_button)

        self.snap_box = QCheckBox(self.tr("Ajustarse a las líneas del plano"))
        self.snap_box.setToolTip(
            self.tr(
                "Cada punto va solo a la esquina o a la línea más cercana. Con Ctrl pulsado, no"
            )
        )
        self.snap_box.setChecked(self.tool.snapping)
        self.snap_box.toggled.connect(self.snapping_wanted)

        self.list = QListWidget()
        self.list.setObjectName("annotationList")
        self.list.setAccessibleName(self.tr("Medidas del documento"))
        self.list.setWordWrap(True)
        self.list.setIconSize(QSize(DOT, DOT))
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(self._go)
        self.list.itemDoubleClicked.connect(lambda item: self._name(item))
        self.list.itemSelectionChanged.connect(self._add_up)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        for keys, does in (
            (QKeySequence(Qt.Key.Key_Return), lambda: self._go(self.list.currentItem())),
            (QKeySequence(Qt.Key.Key_F2), lambda: self._name(self.list.currentItem())),
            (QKeySequence(Qt.Key.Key_Delete), self._remove),
            (QKeySequence(QKeySequence.StandardKey.Copy), self.copy_list),
        ):
            shortcut = QShortcut(keys, self.list)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(does)

        self.empty = QLabel(
            self.tr(
                "Aún no has medido nada.\n\n"
                "Elige qué medir y haz clic en el plano, de esquina a esquina. La primera vez "
                "te pide la escala. Aquí saldrá cada medida, y lo que suman."
            )
        )
        self.empty.setObjectName("panelEmpty")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        self.total_label = QLabel()
        self.total_label.setObjectName("measureTotals")
        self.total_label.setWordWrap(True)
        self.total_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.copy_button = QPushButton(self.tr("Copiar la lista"))
        self.copy_button.setToolTip(self.tr("Para pegarla en Excel o en un documento"))
        self.copy_button.clicked.connect(lambda _checked=False: self.copy_list())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.setSpacing(6)
        layout.addLayout(kinds)
        layout.addLayout(scale)
        layout.addWidget(self.snap_box)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.empty, 1)
        layout.addWidget(self.total_label)
        layout.addWidget(self.copy_button)

        self._pause = QTimer(self)
        self._pause.setSingleShot(True)
        self._pause.setInterval(REFRESH_MS)
        self._pause.timeout.connect(self.refresh)
        view.annotations_listed.connect(self._listed)
        view.pages_changed.connect(lambda _pages: self.list_changed())
        view.pages_reshaped.connect(self.list_changed)
        view.page_changed.connect(lambda _page, _count: self._show_scale())
        view.markup_tool_changed.connect(lambda _tool: self._show_tool())
        self.tool.changed.connect(self._tool_changed)
        self._tool_changed()
        self._fill()

    # ---- the tool and the scale ---------------------------------------------------

    def _kind_clicked(self, kind: str) -> None:
        self.kind_wanted.emit(kind)
        self._show_tool()

    def _tool_changed(self) -> None:
        self._show_tool()
        self._show_scale()
        self.snap_box.blockSignals(True)
        self.snap_box.setChecked(self.tool.snapping)
        self.snap_box.blockSignals(False)

    def _show_tool(self) -> None:
        in_hand = self.view.markup_tool == MEASURE_TOOL and not self.tool.calibrating
        for kind, button in self.kind_buttons.items():
            button.setChecked(in_hand and kind == self.tool.kind)

    def _show_scale(self) -> None:
        opened = self.view.page_count > 0
        self.scale_button.setEnabled(opened)
        for button in self.kind_buttons.values():
            button.setEnabled(opened)
        if not opened:
            self.scale_label.setText("")
            return
        page = self.view.current_page
        scale = self.tool.scale_at(page)
        if scale is None:
            text = self.tr("Página {0}: sin escala aún").format(page + 1)
        elif scale.on_paper:
            text = self.tr("Página {0}: medidas del papel").format(page + 1)
        else:
            text = self.tr("Página {0}: escala {1}").format(page + 1, scale.title(self.tool.comma))
        self.scale_label.setText(text)

    # ---- the list ----------------------------------------------------------------------

    def list_changed(self) -> None:
        self._old = True
        if self.isVisible():
            self._pause.start()

    def refresh(self) -> None:
        self._old = False
        self.view.want_annotations()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._tool_changed()
        if self._old:
            self.refresh()

    def document_changed(self) -> None:
        self.entries = []
        self._fill()
        self._show_scale()
        self.list_changed()

    def _listed(self, entries: object) -> None:
        self.entries = [entry for entry in entries if entry.measure is not None]
        self._fill()

    def _fill(self) -> None:
        chosen = {entry.name for entry in self.chosen()}
        self.list.blockSignals(True)
        self.list.clear()
        for entry in self.entries:
            reading = entry.measure
            first = f"{reading.title}: {reading.text}" if reading.title else reading.text
            second = self.tr("Pág. {0} · {1}").format(entry.page + 1, self.kind_names[reading.kind])
            if reading.kind == AREA:
                second += " · " + self.tr("contorno {0}").format(reading.around_text)
            item = QListWidgetItem(_dot(entry.color), f"{first}\n{second}")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(self.tr("Clic: ir a ella. Doble clic: ponerle nombre"))
            self.list.addItem(item)
            item.setSelected(entry.name in chosen)
        self.list.blockSignals(False)
        some = bool(self.entries)
        self.list.setVisible(some)
        self.empty.setVisible(not some)
        self.total_label.setVisible(some)
        self.copy_button.setVisible(some)
        self._add_up()

    def chosen(self) -> list[Entry]:
        return [item.data(Qt.ItemDataRole.UserRole) for item in self.list.selectedItems()]

    def _add_up(self) -> None:
        """What they add up to: all of them, or the ones picked if several."""
        chosen = self.chosen()
        several = len(chosen) > 1
        sums = measures.totals([entry.measure for entry in (chosen if several else self.entries)])
        names = {
            DISTANCE: self.tr("Distancias: {0}"),
            PERIMETER: self.tr("Perímetros: {0}"),
            AREA: self.tr("Superficies: {0}"),
        }
        title = (
            self.tr("Suman las {0} elegidas:").format(len(chosen))
            if several
            else self.tr("Suman todas:")
        )
        self.total_label.setText(
            "\n".join([title, *(names[kind].format(text) for kind, text in sums.items())])
        )

    def _go(self, item: QListWidgetItem | None) -> None:
        if item is not None and len(self.list.selectedItems()) <= 1:
            entry = item.data(Qt.ItemDataRole.UserRole)
            self.view.show_annotation(entry.page, entry.rect, entry.name)

    def _name(self, item: QListWidgetItem | None) -> None:
        if item is not None:
            self.title_wanted.emit(item.data(Qt.ItemDataRole.UserRole))

    def _remove(self) -> None:
        if self.chosen():
            self.remove_wanted.emit(self.chosen())

    def _menu(self, where) -> None:
        item = self.list.itemAt(where)
        if item is None:
            return
        menu = QMenu(self)
        menu.addAction(self.tr("Ponerle nombre…")).triggered.connect(
            lambda _checked=False: self._name(item)
        )
        menu.addAction(self.tr("Borrar")).triggered.connect(lambda _checked=False: self._remove())
        menu.exec(self.list.viewport().mapToGlobal(where))

    # ---- taking it elsewhere --------------------------------------------------------------

    def table(self) -> str:
        """The list as rows and columns, for a spreadsheet."""
        rows = [
            (
                self.tr("Página"),
                self.tr("Qué es"),
                self.tr("Nombre"),
                self.tr("Medida"),
                self.tr("Unidad"),
                self.tr("Contorno"),
            )
        ]

        def plain(value: float, reading) -> str:
            text = f"{value:.{reading.scale.decimals}f}"
            return text.replace(".", ",") if self.tool.comma else text

        for entry in self.chosen() if len(self.chosen()) > 1 else self.entries:
            reading = entry.measure
            area = reading.kind == AREA
            rows.append(
                (
                    str(entry.page + 1),
                    self.kind_names[reading.kind],
                    reading.title,
                    plain(reading.value, reading),
                    reading.scale.unit + (measures.SQUARED if area else ""),
                    plain(reading.around, reading) if area else "",
                )
            )
        return "\n".join("\t".join(row) for row in rows)

    def copy_list(self) -> None:
        if self.entries:
            QGuiApplication.clipboard().setText(self.table())
            self.said.emit(self.tr("Lista copiada: pégala en Excel o en un documento."))
