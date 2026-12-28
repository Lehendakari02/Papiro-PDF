"""«Buscar y tapar datos»: the personal data of the document, to cover it.

It looks by itself for DNI, telephones, e-mail addresses, accounts, cards…
(``app.core.personal_data``) and, if wanted, for the words typed. What passes
its check comes ticked; what only looks like it goes apart, without a tick.
What is ticked is marked on the pages, and nothing is covered until «Tapar lo
marcado» is pressed.
"""

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core import personal_data
from app.core.personal_data import DataHit
from app.ui import icons
from app.ui.item_delegates import page_range
from app.ui.pdf_view import PdfView

TYPING_PAUSE_MS = 400
REBUILD_MS = 150  # results arrive page by page: the list is not made again for each
CHANGED_MS = 600  # after a change in the document, it is looked at again
CONTEXT = 24  # letters shown before a datum in the list
PAGES_SHOWN = 6
DOUBTS = "doubts"

HIT = Qt.ItemDataRole.UserRole  # the places of a row (list of DataHit)
KIND = Qt.ItemDataRole.UserRole + 1  # the kind, in the rows that head a group


class DataPanel(QWidget):
    """The list of what was found in one document, with a tick each."""

    closed = Signal()
    cover_wanted = Signal(object)  # what is ticked: [(page, box), …]
    recognise_wanted = Signal()
    kinds_changed = Signal(object)  # the kinds left without a tick, to remember them

    def __init__(self, view: PdfView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dataPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.view = view
        self.hits: list[DataHit] = []
        self.off_kinds: set[str] = set()  # they come without a tick
        self._ticks: dict[tuple, bool] = {}  # what the person ticked or not, by place
        self._search_id = 0
        self._searching = False
        self._too_many = False
        self._to_save = False  # it is asking for the document to be saved
        self._covering = 0  # places being covered now
        self._filling = False
        self._current: DataHit | None = None

        title = QLabel(self.tr("Buscar y tapar datos"))
        title.setObjectName("panelTitle")
        self.close_button = QToolButton()
        self.close_button.setObjectName("iconButton")
        self.close_button.setIcon(icons.icon("close"))
        self.close_button.setIconSize(QSize(20, 20))
        self.close_button.setMinimumSize(36, 36)
        self.close_button.setAccessibleName(self.tr("Cerrar"))
        self.close_button.setToolTip(self.tr("Cerrar sin tapar nada más (Esc)"))
        self.close_button.clicked.connect(self.close_panel)

        intro = QLabel(
            self.tr("Quita la marca de lo que no quieras tapar. Haz clic en uno para verlo.")
        )
        intro.setObjectName("dialogNote")
        intro.setWordWrap(True)

        self.box = QLineEdit()
        self.box.setPlaceholderText(self.tr("Buscar también un nombre, una dirección…"))
        self.box.setAccessibleName(self.tr("Otro texto que tapar"))
        self.box.setToolTip(
            self.tr("Lo que escribas aquí se busca en todo el documento y se puede tapar")
        )
        self.box.setClearButtonEnabled(True)
        self.box.setMinimumHeight(40)

        self.tree = QTreeWidget()
        self.tree.setAccessibleName(self.tr("Datos encontrados"))
        self.tree.setHeaderHidden(True)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.tree.setIndentation(16)
        self.tree.itemChanged.connect(self._ticked)
        self.tree.currentItemChanged.connect(lambda item, _before: self._show(item))
        self.tree.itemClicked.connect(lambda item, _column: self._show(item))

        self.status = QLabel()
        self.status.setObjectName("searchStatus")
        self.status.setWordWrap(True)
        # A page that is a picture has no letters: what it says is not found.
        self.scanned = QLabel()
        self.scanned.setObjectName("dialogNote")
        self.scanned.setWordWrap(True)
        self.recognise_button = QPushButton(self.tr("Reconocer texto"))
        self.recognise_button.setToolTip(
            self.tr("Lee el texto de las páginas escaneadas, para poder buscar en ellas")
        )
        self.recognise_button.clicked.connect(lambda _checked=False: self.recognise_wanted.emit())
        self.outcome = QLabel()
        self.outcome.setObjectName("dialogNote")
        self.outcome.setWordWrap(True)
        self.outcome.hide()
        self.cover_button = QPushButton()
        self.cover_button.setObjectName("bannerMainButton")
        self.cover_button.setMinimumHeight(40)
        self.cover_button.setToolTip(
            self.tr("Borra de verdad lo marcado y deja una caja negra. Deshacer lo recupera.")
        )
        self.cover_button.clicked.connect(self.cover_ticked)

        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 12, 12)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(intro)
        layout.addWidget(self.box)
        layout.addWidget(self.status)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.scanned)
        layout.addWidget(self.recognise_button)
        layout.addWidget(self.outcome)
        layout.addWidget(self.cover_button)

        self._pause = QTimer(self)
        self._pause.setSingleShot(True)
        self._pause.timeout.connect(self.search_now)
        self._rebuild = QTimer(self)
        self._rebuild.setSingleShot(True)
        self._rebuild.setInterval(REBUILD_MS)
        self._rebuild.timeout.connect(self._fill)
        self.box.textChanged.connect(lambda _text: self._pause.start(TYPING_PAUSE_MS))
        self.box.returnPressed.connect(self.search_now)
        escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        escape.activated.connect(self.close_panel)

        view.search_hits.connect(self._hits_arrived)
        view.search_finished.connect(self._finished)
        view.pages_changed.connect(lambda _pages: self._document_changed())
        view.pages_reshaped.connect(self._document_changed)
        view.edit_failed.connect(self._failed)
        view.modified_changed.connect(self._saved)
        view.scanned_found.connect(lambda _pages, _count: self._update())
        self._update()

    # ---- searching ------------------------------------------------------

    def start(self) -> None:
        """The panel was opened: what the document has now, from the start."""
        self._ticks.clear()
        self._say("")
        self.search_now()
        self.tree.setFocus()

    def search_now(self) -> None:
        self._pause.stop()
        self._rebuild.stop()
        self.hits = []
        self._too_many = False
        self._searching = self.view.page_count > 0
        if self._searching:
            self._search_id = self.view.service.find_data(self.box.text().strip())
        self._update()

    def _hits_arrived(self, search_id: int, hits: list) -> None:
        if search_id == self._search_id and self._searching:
            self.hits.extend(hits)
            if not self._rebuild.isActive():
                self._rebuild.start()

    def _finished(self, search_id: int, too_many: bool) -> None:
        if search_id != self._search_id or not self._searching:
            return
        self._searching = False
        self._too_many = too_many
        self._rebuild.stop()
        self._fill()

    def _document_changed(self) -> None:
        """The document is different (also after covering): look again."""
        if not self.isVisible():
            return
        if self._covering:
            done, self._covering = self._covering, 0
            self._say(
                self.tr("Tapado 1 sitio. Guarda para que quede borrado en el archivo.")
                if done == 1
                else self.tr(
                    "Tapados {0} sitios. Guarda para que queden borrados en el archivo."
                ).format(done),
                to_save=True,
            )
            self.search_now()
        else:
            self._pause.start(CHANGED_MS)

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().hideEvent(event)
        self._pause.stop()
        self._rebuild.stop()
        if self._searching:
            self._searching = False
            self.view.service.cancel_search()

    def close_panel(self) -> None:
        self.view.set_search_marks([])
        self.hide()
        self.closed.emit()

    # ---- the list -------------------------------------------------------

    def kind_name(self, kind: str) -> str:
        return {
            personal_data.TEXT: self.tr("El texto escrito arriba"),
            personal_data.ID: self.tr("DNI y NIE"),
            personal_data.PHONE: self.tr("Teléfonos"),
            personal_data.EMAIL: self.tr("Correos electrónicos"),
            personal_data.ACCOUNT: self.tr("Cuentas bancarias"),
            personal_data.CARD: self.tr("Tarjetas"),
            personal_data.SOCIAL: self.tr("Seguridad Social"),
            personal_data.COMPANY: self.tr("NIF de empresas (CIF)"),
        }[kind]

    def doubt_said(self, hit: DataHit) -> str:
        """What it looks like, and why it is not sure."""
        if hit.doubt == personal_data.NO_LETTER:
            return self.tr("Parece un DNI sin la letra")
        if hit.doubt == personal_data.TWO_LINES:
            return self.tr("Puede ser un teléfono partido en dos líneas")
        return {
            personal_data.ID: self.tr("Parece un DNI, pero la letra no cuadra"),
            personal_data.ACCOUNT: self.tr("Parece una cuenta, pero sus números no cuadran"),
            personal_data.CARD: self.tr("Parece una tarjeta, pero sus números no cuadran"),
            personal_data.SOCIAL: self.tr(
                "Parece de la Seguridad Social, pero sus números no cuadran"
            ),
        }.get(hit.kind, self.tr("Parece el NIF de una empresa, pero no cuadra"))

    @staticmethod
    def _place(hit: DataHit) -> tuple:
        """To know a place again after looking once more."""
        x0, y0, *_rest = hit.rects[0]
        return hit.kind, hit.value, hit.page, round(x0), round(y0)

    def _is_ticked(self, hit: DataHit) -> bool:
        chosen = self._ticks.get(self._place(hit))
        return hit.sure and hit.kind not in self.off_kinds if chosen is None else chosen

    def _fill(self) -> None:
        """Make the list again with what is known now."""
        opened = {
            item.data(0, KIND): item.isExpanded()
            for item in (self.tree.topLevelItem(n) for n in range(self.tree.topLevelItemCount()))
        }
        here = self._place(self._current) if self._current is not None else None
        scrolled = self.tree.verticalScrollBar().value()
        self._filling = True
        self.tree.clear()
        groups: dict[str, dict[tuple, list[DataHit]]] = {}
        for kind in (personal_data.TEXT, *personal_data.KINDS, DOUBTS):
            groups[kind] = {}
        for hit in self.hits:
            values = groups[hit.kind if hit.sure else DOUBTS]
            values.setdefault((hit.kind, hit.value, hit.doubt), []).append(hit)
        chosen = None
        for kind, values in groups.items():
            if not values:
                continue
            count = sum(map(len, values.values()))
            name = self.tr("Por comprobar") if kind == DOUBTS else self.kind_name(kind)
            top = QTreeWidgetItem(self.tree, [f"{name} ({count})"])
            top.setData(0, KIND, kind)
            top.setFlags(top.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            font = top.font(0)
            font.setBold(True)
            top.setFont(0, font)
            if kind == DOUBTS:
                top.setToolTip(
                    0, self.tr("Se parecen a un dato, pero no pasan la comprobación. Míralos.")
                )
            for places in values.values():
                row = self._row(top, places)
                if len(places) > 1:
                    for hit in places:
                        one = self._row(row, [hit])
                        if here == self._place(hit):
                            chosen = one
                elif here == self._place(places[0]):
                    chosen = row
            top.setExpanded(opened.get(kind, True))
        self._tick_the_groups()
        if chosen is not None:
            self.tree.setCurrentItem(chosen)
        self.tree.verticalScrollBar().setValue(scrolled)
        self._filling = False
        self._update()

    def _row(self, parent: QTreeWidgetItem, places: list[DataHit]) -> QTreeWidgetItem:
        first = places[0]
        shown = " ".join(first.match.split())
        if len(places) > 1:
            pages = sorted({hit.page + 1 for hit in places})
            listed = ", ".join(map(str, pages[:PAGES_SHOWN])) + ("…" if pages[PAGES_SHOWN:] else "")
            detail = self.tr("{0} sitios · pág. {1}").format(len(places), listed)
        else:
            before = first.before[-CONTEXT:]
            if len(first.before) > CONTEXT:
                before = before.partition(" ")[2]
            around = f"{before}[…]{first.after}" if before.strip() else f"[…]{first.after}"
            detail = self.tr("Pág. {0} · {1}").format(page_range(first), " ".join(around.split()))
        if first.doubt:
            detail = self.doubt_said(first) + "\n" + detail
        row = QTreeWidgetItem(parent, [f"{shown}\n{detail}"])
        row.setToolTip(0, f"{shown}\n{detail}")
        row.setData(0, HIT, places)
        row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        self._set_tick(row, places)
        return row

    def _set_tick(self, row: QTreeWidgetItem, places: list[DataHit]) -> None:
        ticked = sum(self._is_ticked(hit) for hit in places)
        row.setCheckState(
            0,
            Qt.CheckState.Checked
            if ticked == len(places)
            else Qt.CheckState.PartiallyChecked
            if ticked
            else Qt.CheckState.Unchecked,
        )

    def _tick_the_groups(self) -> None:
        """Every row says how what it holds is ticked."""
        for number in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(number)
            held = []
            for at in range(top.childCount()):
                row = top.child(at)
                places = row.data(0, HIT)
                held += places
                self._set_tick(row, places)
                for inside in range(row.childCount()):
                    self._set_tick(row.child(inside), row.child(inside).data(0, HIT))
            self._set_tick(top, held)

    def _ticked(self, item: QTreeWidgetItem, _column: int) -> None:
        """A tick put or taken away by hand: all that the row holds follows."""
        if self._filling:
            return
        on = item.checkState(0) == Qt.CheckState.Checked
        kind = item.data(0, KIND)
        if kind is None:
            places = item.data(0, HIT)
        else:
            places = [hit for at in range(item.childCount()) for hit in item.child(at).data(0, HIT)]
        for hit in places:
            self._ticks[self._place(hit)] = on
        if kind in personal_data.KINDS:  # a whole kind: remembered for other documents
            (self.off_kinds.discard if on else self.off_kinds.add)(kind)
            self.kinds_changed.emit(set(self.off_kinds))
        self._filling = True
        self._tick_the_groups()
        self._filling = False
        self._update()

    def _show(self, item: QTreeWidgetItem | None) -> None:
        """Bring the place of a row into view (the first, if it has several)."""
        places = item.data(0, HIT) if item is not None else None
        if self._filling or not places:
            return
        self._current = places[0]
        self.view.show_search_hit(places[0])

    # ---- covering -------------------------------------------------------

    def ticked(self) -> list[DataHit]:
        return [hit for hit in self.hits if self._is_ticked(hit)]

    def cover_ticked(self) -> None:
        chosen = self.ticked()
        if chosen and not self._searching and not self._covering:
            self.cover_wanted.emit([area for hit in chosen for area in hit.areas()])

    def covering(self) -> None:
        """What was asked is being done."""
        self._covering = len(self.ticked())
        # On the page, so that Ctrl+Z brings back what was covered (and not the
        # words typed in the box of this panel).
        self.view.setFocus()
        self._say(self.tr("Tapando…"))
        self._update()

    def _failed(self, _details: str) -> None:
        if self._covering:  # the window says why
            self._covering = 0
            self._say("")
            self._update()

    def _saved(self, modified: bool) -> None:
        """Saved: what was asked for is done."""
        if not modified and self._to_save:
            self._say(
                self.tr("Guardado: lo tapado ya está borrado en el archivo."),
            )

    def _say(self, text: str, to_save: bool = False) -> None:
        self._to_save = to_save
        self.outcome.setText(text)
        self.outcome.setVisible(bool(text))

    def _update(self) -> None:
        chosen = self.ticked()
        if self.isVisible():
            self.view.set_search_marks(chosen, self._current)
        free = bool(chosen) and not self._searching and not self._covering
        self.cover_button.setEnabled(free)
        self.cover_button.setText(
            self.tr("Tapar lo marcado ({0})").format(len(chosen))
            if chosen
            else self.tr("Tapar lo marcado")
        )
        if self._searching:
            text = self.tr("Buscando…")
            if self.hits:
                text = self.tr("Encontrados: {0}").format(len(self.hits)) + " · " + text
        elif not self.hits:
            text = self.tr("No se ha encontrado ningún dato de estos.")
        else:
            text = self.tr("Encontrados: {0}. Marcados: {1}.").format(len(self.hits), len(chosen))
            if self._too_many:
                text += " " + self.tr("Hay más: tapa estos y saldrán los demás.")
        self.status.setText(text)
        count = len(self.view.scanned_pages)
        self.scanned.setText(
            self.tr("Hay 1 página escaneada: lo que pone en ella no se puede buscar todavía.")
            if count == 1
            else self.tr(
                "Hay {0} páginas escaneadas: lo que pone en ellas no se puede buscar todavía."
            ).format(count)
        )
        self.scanned.setVisible(count > 0)
        self.recognise_button.setVisible(count > 0)
