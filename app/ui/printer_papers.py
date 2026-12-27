"""The papers of a printer: which ones it takes and what it can print of each."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QPageLayout, QPageSize
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo

# Those everybody uses go first, in this order.
_COMMON = ("A4", "A3", "A5", "Letter", "Legal")
_WAY = QPageLayout.Orientation


@dataclass(frozen=True)
class PrinterPaper:
    """A paper and what the printer can print of it, in points."""

    name: str
    upright: tuple[float, float]  # the printable width and height
    sideways: tuple[float, float]
    full: tuple[float, float] = (595.0, 842.0)  # the whole sheet, upright
    corner: tuple[float, float] = (14.0, 14.0)  # of the printable area, upright
    corner_sideways: tuple[float, float] = (14.0, 14.0)


A4 = PrinterPaper("A4", (567.0, 814.0), (814.0, 567.0))


@dataclass(frozen=True)
class PaperChoice:
    """A paper to choose. ``key`` finds it again in the same printer."""

    key: str
    name: str
    default: bool = False


def _key(size: QPageSize) -> str:
    return f"{size.key()}|{size.name()}"


def _name(size: QPageSize) -> str:
    """«A4 (210 × 297 mm)»: the names of the drivers alone say little."""

    def tr(text: str) -> str:
        return QCoreApplication.translate("PrintDialog", text)

    known = {
        "Letter": tr("Carta"),
        "Legal": tr("Legal"),
        "Executive": tr("Ejecutivo"),
        "EnvDL": tr("Sobre DL"),
        "EnvC5": tr("Sobre C5"),
        "Env10": tr("Sobre del n.º 10"),
    }
    name = known.get(size.key(), size.name())
    if "mm" in name or " x " in name or "×" in name:
        return name  # it says its measures already
    measures = size.size(QPageSize.Unit.Millimeter)
    return f"{name} ({measures.width():.0f} × {measures.height():.0f} mm)"


def papers_of(printer: str) -> list[PaperChoice]:
    """The papers the printer takes, those of every day first. Empty if it
    does not say: then it prints on the one it has."""
    info = QPrinterInfo.printerInfo(printer)
    if info.isNull():
        return []
    usual = _key(info.defaultPageSize())
    found: dict[str, PaperChoice] = {}
    for size in info.supportedPageSizes():
        if size.isValid():
            key = _key(size)
            found.setdefault(key, PaperChoice(key, _name(size), key == usual))

    def place(choice: PaperChoice) -> int:
        name = choice.key.partition("|")[0]
        return _COMMON.index(name) if name in _COMMON else len(_COMMON)

    return sorted(found.values(), key=place)  # the rest, in the order of the printer


def put_paper(printer: QPrinter, key: str | None) -> bool:
    """Make the printer use that paper. None: the one it has."""
    if not key:
        return True
    for size in QPrinterInfo.printerInfo(printer.printerName()).supportedPageSizes():
        if _key(size) == key:
            return printer.setPageSize(size)
    return False


def paper_in(printer: QPrinter) -> PrinterPaper:
    """The paper the printer has now, each way."""
    before = printer.pageLayout().orientation()
    areas, corners = [], []
    for way in (_WAY.Portrait, _WAY.Landscape):
        printer.setPageOrientation(way)
        area = printer.pageLayout().paintRect(QPageLayout.Unit.Point)
        areas.append((area.width(), area.height()))
        corners.append((area.left(), area.top()))
    printer.setPageOrientation(before)
    size = printer.pageLayout().pageSize()
    full = size.size(QPageSize.Unit.Point)
    return PrinterPaper(
        _name(size).partition(" (")[0], *areas, (full.width(), full.height()), *corners
    )


def paper_of(printer_name: str, key: str | None = None) -> PrinterPaper:
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setPrinterName(printer_name)
    put_paper(printer, key)
    return paper_in(printer)
