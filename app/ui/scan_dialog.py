"""«Escanear»: the window that scans sheets from a scanner into a PDF.

The person picks the scanner, where the sheets come from (the glass, one at
a time, or the feeder, all of them, one side or both), the look and the
quality, and presses «Escanear». The pages appear in a list as they arrive
(they can be put in another order or taken out); with the glass, «Escanear
otra hoja» adds more. «Crear PDF» ends.

The scanner is asked in a thread of its own (``app.core.scanner``), so the
window never freezes while a sheet goes through.
"""

import shutil
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core import scanner
from app.core.i18n import N_
from app.core.scanner import ScanError, ScannedPage, Scanner
from app.core.settings import Settings
from app.ui.form_layout import FormLayout
from app.ui.photo_scan_dialog import LOOK_NAMES

SCANNER_SETTING = "escaner/dispositivo"
SOURCE_SETTING = "escaner/origen"
LOOK_SETTING = "escaner/aspecto"
DPI_SETTING = "escaner/ppp"
STRAIGHTEN_SETTING = "escaner/enderezar"
SKIP_BLANK_SETTING = "escaner/saltar_en_blanco"
RECOGNIZE_SETTING = "escaner/reconocer"
FOLDER_SETTING = "escaner/carpeta"

SOURCE_NAMES = {
    scanner.GLASS: N_("Cristal (una hoja cada vez)"),
    scanner.FEEDER: N_("Alimentador (todas las hojas seguidas)"),
    scanner.BOTH_SIDES: N_("Alimentador a doble cara"),
}
DPI_NAMES = {
    scanner.NORMAL_DPI: N_("Normal (200 ppp, recomendado)"),
    scanner.HIGH_DPI: N_("Alta (300 ppp, para letra muy pequeña)"),
}
REASONS = {
    scanner.NOT_AVAILABLE: N_(
        "Este Windows no tiene el servicio de escáneres (Adquisición de imágenes de "
        "Windows, WIA) o está parado."
    ),
    scanner.NO_SCANNER: N_(
        "El escáner no responde. Comprueba que está encendido y conectado, y pulsa «Buscar»."
    ),
    scanner.NO_PAPER: N_("No hay hojas en el alimentador. Pon las hojas y pulsa «Escanear»."),
    scanner.JAMMED: N_("Se ha atascado el papel. Sácalo con cuidado y vuelve a escanear."),
    scanner.BUSY: N_("Otro programa está usando el escáner. Ciérralo y vuelve a probar."),
    scanner.NEEDS_HAND: N_(
        "El escáner necesita que lo mires: la tapa abierta, el papel mal puesto o un "
        "aviso en su pantalla."
    ),
    scanner.WARMING_UP: N_(
        "El escáner se está calentando. Espera unos segundos y vuelve a probar."
    ),
    scanner.OFF: N_(
        "El escáner no responde. Comprueba que está encendido y conectado, y pulsa «Buscar»."
    ),
    scanner.OTHER: N_("El escáner no ha podido escanear."),
}
if scanner.USES_SANE:  # Linux (task 7.8)
    REASONS[scanner.NOT_AVAILABLE] = N_(
        "Falta SANE, la pieza de Linux para los escáneres. Instala el paquete «libsane1» "
        "(o «sane-backends», según tu Linux) y vuelve a probar."
    )
if scanner.ON_A_MAC:  # task 7.8
    REASONS[scanner.NOT_AVAILABLE] = N_(
        "Este Mac no deja usar los escáneres desde aquí. Escanea con la app «Captura de "
        "Imagen» y abre después el PDF."
    )
THUMB_SIDE = 96


class _Bridge(QObject):
    """Brings what the thread learns back to the window's thread."""

    found = Signal(object)  # list[Scanner] or ScanError
    page = Signal(object)  # ScannedPage or None (a blank side left out)
    ended = Signal(object)  # None or ScanError


class ScanDialog(QDialog):
    """After ``exec()`` returns ``Accepted``: ``pages`` (in order) and
    ``recognize`` (start reading the text after). ``cleanup()`` removes the
    pictures when the PDF is made (or not)."""

    def __init__(self, parent: QWidget | None, settings: Settings) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(self.tr("Escanear"))
        self.setMinimumSize(760, 520)
        self.folder = Path(tempfile.mkdtemp(prefix="papiro-pdf-escaner-"))
        self.scanners: list[Scanner] = []
        self.busy = False  # a sheet is going through
        self.searching = False
        self.blank_left_out = 0
        self._stop = threading.Event()
        self._closing: int | None = None  # the answer to give once the scanner stops
        self._bridge = _Bridge()
        self._bridge.found.connect(self._found)
        self._bridge.page.connect(self._page_ready)
        self._bridge.ended.connect(self._ended)

        explanation = QLabel(
            self.tr(
                "Pon las hojas en el escáner y pulsa «Escanear». Cada cara será una página "
                "del PDF; puedes cambiarlas de orden arrastrándolas."
            )
        )
        explanation.setWordWrap(True)

        self.scanner_box = QComboBox()
        self.scanner_box.setAccessibleName(self.tr("Escáner"))
        self.scanner_box.currentIndexChanged.connect(lambda *_args: self._scanner_changed())
        self.search_button = QPushButton(self.tr("&Buscar"))
        self.search_button.setToolTip(self.tr("Volver a buscar los escáneres conectados"))
        self.search_button.clicked.connect(self.search)
        scanner_row = QHBoxLayout()
        scanner_row.addWidget(self.scanner_box, 1)
        scanner_row.addWidget(self.search_button)

        self.source_box = QComboBox()
        self.source_box.setAccessibleName(self.tr("Hojas desde"))
        self.source_box.currentIndexChanged.connect(lambda *_args: self._update_buttons())
        self.look_box = QComboBox()
        self.look_box.setAccessibleName(self.tr("Aspecto"))
        for key, name in LOOK_NAMES.items():
            self.look_box.addItem(self.tr(name), key)
        look = settings.get(LOOK_SETTING, scanner.DOCUMENT)
        self.look_box.setCurrentIndex(max(0, self.look_box.findData(look)))
        self.dpi_box = QComboBox()
        self.dpi_box.setAccessibleName(self.tr("Calidad"))
        for key, name in DPI_NAMES.items():
            self.dpi_box.addItem(self.tr(name), key)
        dpi = settings.get(DPI_SETTING, scanner.NORMAL_DPI)
        self.dpi_box.setCurrentIndex(max(0, self.dpi_box.findData(dpi)))

        self.straighten_box = QCheckBox(self.tr("En&derezar las hojas torcidas"))
        self.straighten_box.setChecked(settings.get(STRAIGHTEN_SETTING, True) is not False)
        self.skip_blank_box = QCheckBox(self.tr("Quitar las caras en bla&nco"))
        self.skip_blank_box.setToolTip(
            self.tr("Al escanear a doble cara, no pone las caras de detrás que estén vacías")
        )
        self.skip_blank_box.setChecked(settings.get(SKIP_BLANK_SETTING, True) is not False)
        self.recognize_box = QCheckBox(self.tr("&Reconocer el texto para poder buscar en él"))
        self.recognize_box.setChecked(settings.get(RECOGNIZE_SETTING, True) is not False)

        form = FormLayout()
        for text, box, field in (
            (N_("E&scáner:"), self.scanner_box, scanner_row),
            (N_("&Hojas desde:"), self.source_box, self.source_box),
            (N_("&Aspecto:"), self.look_box, self.look_box),
            (N_("&Calidad:"), self.dpi_box, self.dpi_box),
        ):
            label = QLabel(self.tr(text))
            label.setBuddy(box)
            form.addRow(label, field)
        form.addRow(self.straighten_box)
        form.addRow(self.skip_blank_box)
        form.addRow(self.recognize_box)

        self.scan_button = QPushButton(self.tr("&Escanear"))
        self.scan_button.setMinimumHeight(40)
        self.scan_button.clicked.connect(self._scan_pressed)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setAccessibleName(self.tr("Estado del escáner"))

        left = QVBoxLayout()
        left.addLayout(form)
        left.addWidget(self.scan_button)
        left.addWidget(self.status)
        left.addStretch(1)

        self.list = QListWidget()
        self.list.setAccessibleName(self.tr("Páginas escaneadas, en orden"))
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setIconSize(QSize(THUMB_SIDE, THUMB_SIDE))
        self.list.setMovement(QListWidget.Movement.Snap)
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setSpacing(6)
        self.list.currentItemChanged.connect(lambda *_args: self._update_buttons())
        self.list.model().rowsMoved.connect(lambda *_args: self._renumber())
        self.remove_button = QPushButton(self.tr("&Quitar página"))
        self.remove_button.clicked.connect(self.remove_current)
        right = QVBoxLayout()
        right.addWidget(QLabel(self.tr("Páginas:")))
        right.addWidget(self.list, 1)
        right.addWidget(self.remove_button)

        columns = QHBoxLayout()
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.create_button = self.buttons.addButton(
            self.tr("Crear &PDF"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(explanation)
        layout.addLayout(columns, 1)
        layout.addWidget(self.buttons)

        self._update_buttons()
        self.search()

    # ---- the scanners ----

    def search(self) -> None:
        """Look for the scanners connected, in the background."""
        if self.busy or self.searching:
            return
        self.searching = True
        self.scanner_box.clear()
        self.scanner_box.addItem(self.tr("Buscando escáneres…"), None)
        self.status.setText(self.tr("Buscando escáneres…"))
        self._update_buttons()
        bridge = self._bridge

        def work() -> None:
            try:
                bridge.found.emit(scanner.scanners())
            except ScanError as error:
                bridge.found.emit(error)
            except Exception as error:  # never leave the window waiting
                bridge.found.emit(ScanError(scanner.OTHER, repr(error)))

        threading.Thread(target=work, name="buscar-escaneres", daemon=True).start()

    def _found(self, answer) -> None:
        self.searching = False
        self.scanner_box.blockSignals(True)
        self.scanner_box.clear()
        if isinstance(answer, ScanError):
            self.scanners = []
            self.status.setText(self.tr(REASONS.get(answer.reason, REASONS[scanner.OTHER])))
        else:
            self.scanners = list(answer)
            for found in self.scanners:
                self.scanner_box.addItem(found.name, found.id)
            if self.scanners:
                remembered = self.scanner_box.findData(self.settings.get(SCANNER_SETTING))
                self.scanner_box.setCurrentIndex(max(0, remembered))
                self.status.setText(
                    self.tr("Pon las hojas y pulsa «Escanear».") if not self.list.count() else ""
                )
            elif scanner.ON_A_MAC:
                self.status.setText(
                    self.tr(
                        "No se encuentra ningún escáner. Comprueba que está encendido y "
                        "conectado, y que el Mac lo ve en Ajustes del Sistema → Impresoras y "
                        "escáneres. Después pulsa «Buscar»."
                    )
                )
            elif scanner.USES_SANE:
                self.status.setText(
                    self.tr(
                        "No se encuentra ningún escáner. Comprueba que está encendido y "
                        "conectado (algunas marcas piden instalar su controlador para Linux). "
                        "Después pulsa «Buscar»."
                    )
                )
            else:
                self.status.setText(
                    self.tr(
                        "No se encuentra ningún escáner. Comprueba que está encendido y "
                        "conectado, y que tiene instalado su programa para Windows (el "
                        "controlador del fabricante). Después pulsa «Buscar»."
                    )
                )
        if not self.scanners:
            self.scanner_box.addItem(self.tr("Ningún escáner"), None)
        self.scanner_box.blockSignals(False)
        self._scanner_changed()

    @property
    def current_scanner(self) -> Scanner | None:
        wanted = self.scanner_box.currentData()
        return next((found for found in self.scanners if found.id == wanted), None)

    def _scanner_changed(self) -> None:
        chosen = self.current_scanner
        before = self.source_box.currentData() or self.settings.get(SOURCE_SETTING)
        self.source_box.blockSignals(True)
        self.source_box.clear()
        for source in chosen.sources if chosen else ():
            self.source_box.addItem(self.tr(SOURCE_NAMES[source]), source)
        self.source_box.setCurrentIndex(max(0, self.source_box.findData(before)))
        self.source_box.blockSignals(False)
        self._update_buttons()

    # ---- scanning ----

    @property
    def look(self) -> str:
        return self.look_box.currentData() or scanner.DOCUMENT

    @property
    def dpi(self) -> int:
        return self.dpi_box.currentData() or scanner.NORMAL_DPI

    @property
    def source(self) -> str:
        return self.source_box.currentData() or scanner.GLASS

    @property
    def recognize(self) -> bool:
        return self.recognize_box.isChecked()

    @property
    def pages(self) -> list[ScannedPage]:
        items = (self.list.item(row) for row in range(self.list.count()))
        return [item.data(Qt.ItemDataRole.UserRole) for item in items]

    def _scan_pressed(self) -> None:
        if self.busy:
            self.stop()
        else:
            self.scan()

    def scan(self) -> bool:
        """Scan from the scanner chosen, in the background."""
        chosen = self.current_scanner
        if chosen is None or self.busy or self.searching:
            return False
        self._remember()
        self.busy = True
        self.blank_left_out = 0
        self._stop.clear()
        self.status.setText(self.tr("Escaneando…"))
        self._update_buttons()
        bridge, stop = self._bridge, self._stop
        source, look, dpi, folder = self.source, self.look, self.dpi, self.folder
        straighten, skip_blank = self.straighten_box.isChecked(), self.skip_blank_box.isChecked()
        # A blank side is left out only when it may be the back of a sheet.
        skip_blank = skip_blank and source != scanner.GLASS

        def page_read(path: Path) -> bool:
            bridge.page.emit(scanner.make_ready(path, look, dpi, straighten, skip_blank))
            return not stop.is_set()

        def work() -> None:
            try:
                scanner.scan(chosen.id, source, look, dpi, folder, page_read)
            except ScanError as error:
                bridge.ended.emit(error)
                return
            except Exception as error:
                bridge.ended.emit(ScanError(scanner.OTHER, repr(error)))
                return
            bridge.ended.emit(None)

        threading.Thread(target=work, name="escanear", daemon=True).start()
        return True

    def stop(self) -> None:
        """Stop after the sheet that is going through."""
        if self.busy:
            self._stop.set()
            self.status.setText(self.tr("Parando después de esta hoja…"))

    def _page_ready(self, page: ScannedPage | None) -> None:
        if page is None:
            self.blank_left_out += 1
            return
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, page)
        picture = QPixmap(str(page.path))
        if not picture.isNull():
            item.setIcon(
                QIcon(
                    picture.scaled(
                        THUMB_SIDE,
                        THUMB_SIDE,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            )
        self.list.addItem(item)
        self.list.setCurrentItem(item)
        self._renumber()
        if self.busy:
            self.status.setText(self.tr("Escaneando… {0} páginas.").format(self.list.count()))

    def _ended(self, error: ScanError | None) -> None:
        self.busy = False
        count = self.list.count()
        if error is not None:
            text = self.tr(REASONS.get(error.reason, REASONS[scanner.OTHER]))
            if error.reason == scanner.OTHER and str(error) != error.reason:
                text += " " + self.tr("Detalle: {0}").format(str(error))
            if error.pages:
                text += " " + self.tr("Las páginas escaneadas antes se conservan.")
            self.status.setText(text)
        elif self.source == scanner.GLASS:
            self.status.setText(
                self.tr("Hecho. Pon la hoja siguiente y pulsa «Escanear otra hoja», o «Crear PDF».")
            )
        else:
            self.status.setText(self.tr("Hecho: {0} páginas.").format(count))
        if self.blank_left_out and error is None:
            self.status.setText(
                self.status.text()
                + " "
                + (
                    self.tr("Se ha quitado 1 cara en blanco.")
                    if self.blank_left_out == 1
                    else self.tr("Se han quitado {0} caras en blanco.").format(self.blank_left_out)
                )
            )
        self._update_buttons()
        if self._closing is not None:
            answer, self._closing = self._closing, None
            self.done(answer)

    # ---- the pages ----

    def remove_current(self) -> None:
        row = self.list.currentRow()
        if row >= 0:
            self.list.takeItem(row)
            self._renumber()
            self._update_buttons()

    def _renumber(self) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setText(self.tr("Página {0}").format(row + 1))
            item.setToolTip(self.tr("Página {0}").format(row + 1))

    def _update_buttons(self) -> None:
        idle = not self.busy and not self.searching
        ready = idle and self.current_scanner is not None
        self.scan_button.setEnabled(ready or self.busy)
        if self.busy:
            self.scan_button.setText(self.tr("&Parar"))
        elif self.list.count() and self.source == scanner.GLASS:
            self.scan_button.setText(self.tr("&Escanear otra hoja"))
        elif self.list.count():
            self.scan_button.setText(self.tr("&Escanear más hojas"))
        else:
            self.scan_button.setText(self.tr("&Escanear"))
        self.scan_button.setDefault(ready and not self.list.count())
        for widget in (self.scanner_box, self.search_button, self.source_box, self.look_box):
            widget.setEnabled(idle)
        self.dpi_box.setEnabled(idle)
        self.remove_button.setEnabled(idle and self.list.currentRow() >= 0)
        self.create_button.setEnabled(idle and self.list.count() > 0)
        self.create_button.setDefault(idle and self.list.count() > 0)

    def _remember(self) -> None:
        if self.current_scanner is not None:
            self.settings.set(SCANNER_SETTING, self.current_scanner.id)
        self.settings.set(SOURCE_SETTING, self.source)
        self.settings.set(LOOK_SETTING, self.look)
        self.settings.set(DPI_SETTING, self.dpi)
        self.settings.set(STRAIGHTEN_SETTING, self.straighten_box.isChecked())
        self.settings.set(SKIP_BLANK_SETTING, self.skip_blank_box.isChecked())
        self.settings.set(RECOGNIZE_SETTING, self.recognize_box.isChecked())

    # ---- ending ----

    def done(self, answer: int) -> None:
        if self.busy:  # wait for the sheet going through, then close
            self._closing = answer
            self.stop()
            return
        if answer == QDialog.DialogCode.Accepted:
            self._remember()
        super().done(answer)

    def cleanup(self) -> None:
        """Remove the pictures of the scan (once the PDF is made)."""
        shutil.rmtree(self.folder, ignore_errors=True)
