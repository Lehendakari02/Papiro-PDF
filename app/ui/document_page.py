"""One open document: its pages, its search panel and its side panel.

Every tab of the window is one of these. Each has its own helper process to
draw the pages, so a document that gives trouble never disturbs the others.
"""

import time
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from app.ui.attachments_banner import AttachmentsBanner
from app.ui.data_panel import DataPanel
from app.ui.features import Mode
from app.ui.form_bar import FormBar
from app.ui.ocr_banner import OcrBanner
from app.ui.pdf_view import PdfView
from app.ui.search_panel import SearchPanel
from app.ui.side_panel import SidePanel
from app.ui.xfa_banner import XfaBanner

SIDE_PANEL_WIDTH = 320  # one column of thumbnails, the scroll bar and room for the three tabs
SEARCH_PANEL_WIDTH = 320


class DocumentPage(QWidget):
    """Side panel on the left, the document in the middle, search on the right."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.path: Path | None = None
        # False for a document that is only being looked at (an earlier
        # version): it is not a recent file nor a tab to bring back.
        self.remembered = True
        # The Word document (or e-book, picture…) this PDF was made from, in a
        # temporary folder; None for a PDF opened as it is.
        self.converted_from: Path | None = None
        # How the file was when it was opened or last saved from here, to
        # notice if another program writes it meanwhile.
        self.stamp = None
        # Warnings about saving already answered with "save here anyway".
        self.accepted_warnings: set[str] = set()
        # Saving by itself ("guardar solo"): whether the saving going on was
        # started by the program, whether the last one failed (said once, not
        # at every try) and whether it has been said why it is not done.
        self.saving_by_itself = False
        self.autosave_failed = False
        self.autosave_told = False
        self.slowest_page = 0.0  # seconds, for the drawing figure of test builds
        self.mode = Mode.READ  # the work mode this document is used in
        self.last_seen = time.monotonic()  # when it was last on screen (sleeping tabs)
        self.has_layers = False  # said when it was opened
        # A signature allows no change after it («Firmar y cerrar»): said when
        # it was opened, and with the first change, before working in vain.
        self.closed_by_signature = False
        self.view = PdfView()
        self.search_panel = SearchPanel(self.view)
        self.search_panel.setMinimumWidth(SEARCH_PANEL_WIDTH)
        # «Buscar y tapar datos»: in the place of the search, one or the other.
        self.data_panel = DataPanel(self.view)
        self.data_panel.setMinimumWidth(SEARCH_PANEL_WIDTH)
        self.side_panel = SidePanel(self.view)
        self.side_panel.setMinimumWidth(SIDE_PANEL_WIDTH)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("documentSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)
        for widget, stretch in (
            (self.side_panel, 0),
            (self.view, 1),
            (self.search_panel, 0),
            (self.data_panel, 0),
        ):
            self.splitter.addWidget(widget)
            self.splitter.setStretchFactor(self.splitter.count() - 1, stretch)
        self.side_panel.hide()
        self.search_panel.hide()
        self.data_panel.hide()
        self.search_panel.installEventFilter(self)
        self._side_panel_sized = False
        self._width_before: int | None = None  # of the side panel, while «Ordenar» widens it

        # Offers to recognise the text when the document turns out to be scanned.
        self.ocr_banner = OcrBanner()
        self.text_recognition = None  # reading the text of its scanned pages
        self.recognize_when_known = False  # asked before the pages were looked at
        # Says it when the document is a form only Adobe Reader fills (XFA).
        self.xfa_banner = XfaBanner()
        self.xfa = None  # its kind of XFA form (app.core.xfa.XfaKind), if it is one
        # Says it when the PDF carries files inside (an invoice with its XML).
        self.attachments_banner = AttachmentsBanner()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.xfa_banner)
        layout.addWidget(self.ocr_banner)
        layout.addWidget(self.attachments_banner)
        # «Crear formulario»: its tools, while it is in hand.
        self.form_bar = FormBar()
        layout.addWidget(self.form_bar)
        layout.addWidget(self.splitter, 1)
        self._wire_form_bar()

    def _wire_form_bar(self) -> None:
        from app.ui.pdf_view import FORM_TOOL

        bar, view = self.form_bar, self.view
        designer = view.form_designer
        view.markup_tool_changed.connect(lambda kind: bar.setVisible(kind == FORM_TOOL))
        designer.kind_changed.connect(bar.show_kind)
        designer.picked_changed.connect(lambda: bar.show_picked(designer.picked()))
        designer.finding.connect(bar.show_finding)
        bar.kind_chosen.connect(designer.set_kind)
        bar.find_wanted.connect(
            lambda whole: designer.find_gaps(
                list(range(view.page_count)) if whole else [view.current_page]
            )
        )
        bar.remove_wanted.connect(designer.remove_picked)
        bar.done_wanted.connect(lambda: view.set_markup_tool(""))

    @property
    def title(self) -> str:
        # A Word document (or another) shown as a PDF keeps its own name, so
        # «Tema.doc» and «Tema.docx» are two different tabs (R.6).
        if self.converted_from is not None:
            return self.converted_from.name
        return self.path.name if self.path is not None else ""

    def show_side_panel(self) -> None:
        self.side_panel.show()
        if not self._side_panel_sized:
            # Start narrow: one column of thumbnails. The edge can be dragged.
            self._side_panel_sized = True
            sizes = self.splitter.sizes()
            extra = sizes[0] - SIDE_PANEL_WIDTH
            self.splitter.setSizes([SIDE_PANEL_WIDTH, sizes[1] + extra, *sizes[2:]])

    def widen_side_panel(self, wanted: int) -> None:
        """Room to see many miniatures at once, as «Ordenar» needs: up to
        ``wanted``, leaving the document at least a third of the width."""
        sizes = self.splitter.sizes()
        room = sizes[0] + sizes[1]
        width = min(wanted, room * 2 // 3)
        if width <= sizes[0]:
            return
        if self._width_before is None:
            self._width_before = sizes[0]
        self.splitter.setSizes([width, room - width, *sizes[2:]])

    def narrow_side_panel(self) -> None:
        """As it was before ``widen_side_panel``."""
        before, self._width_before = self._width_before, None
        if before is None or self.side_panel.isHidden():
            return
        sizes = self.splitter.sizes()
        self.splitter.setSizes([before, sizes[1] + sizes[0] - before, *sizes[2:]])

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        if watched is self.search_panel and event.type() == QEvent.Type.Show:
            self.data_panel.hide()  # both mark what they find on the pages
        return super().eventFilter(watched, event)

    def show_data_panel(self) -> None:
        """«Buscar y tapar datos», in the place of the search."""
        self.search_panel.forget()
        self.search_panel.hide()
        self.data_panel.show()
        self.data_panel.start()

    @property
    def asleep(self) -> bool:
        return self.view.asleep

    def sleep(self) -> bool:
        """Free the memory of a document out of sight (see ``app.core.tab_sleep``).
        Not while its scanned pages are being read."""
        if self.text_recognition is not None:
            return False
        return self.view.sleep()

    def shutdown(self) -> None:
        """Close the document and stop its helper process."""
        if self.text_recognition is not None:
            self.text_recognition.stop()
            self.text_recognition = None
        self.view.shutdown()
