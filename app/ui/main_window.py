"""Main window: the work modes, their tools and the function finder."""

import contextlib
import difflib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path, PurePosixPath

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QEvent,
    QEventLoop,
    QLocale,
    QPoint,
    QProcess,
    QSize,
    QStandardPaths,
    Qt,
    QTimer,
    QUrl,
    Signal,
    qVersion,
)
from PySide6.QtGui import (
    QAccessible,
    QAction,
    QActionGroup,
    QCursor,
    QDesktopServices,
    QGuiApplication,
    QIcon,
    QImage,
    QImageReader,
    QKeyEvent,
    QKeySequence,
    QPixmap,
)
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME, BUILD_LABEL, __version__
from app.core import (
    about,
    arrange,
    attachments,
    batch_signing,
    certificate_settings,
    clean_copy,
    combine,
    compress,
    drawing,
    excel_export,
    export,
    extract_images,
    file_work,
    form_data,
    i18n,
    mail,
    many_files,
    my_data,
    my_signature,
    ocr,
    other_formats,
    page_orders,
    pen,
    photo_scan,
    pictures,
    pptx_export,
    prepare_send,
    protection,
    reading,
    save_checks,
    save_settings,
    saving,
    scanner,
    series,
    sheets,
    shortcuts,
    signature_check,
    split_pages,
    split_size,
    stamps,
    symbols,
    tab_sleep,
    text_edit,
    translation,
    word_export,
    xfa,
)
from app.core.annotation_list import Entry
from app.core.commands import (
    HIGHLIGHT,
    MARKUP_KINDS,
    SQUIGGLY,
    STRIKEOUT,
    UNDERLINE,
    CommandError,
    Together,
)
from app.core.compare import Comparison
from app.core.conversations import AUTHOR_SETTING
from app.core.doc_links import DocLink, relative_file, resolve
from app.core.document import PdfDocument, PdfOpenError, engine_version, read_document_info
from app.core.drawing import (
    ARROW,
    BOX,
    BRACE,
    CLOUD,
    DISTANCE,
    DOUBLE_ARROW,
    DRAW,
    ELBOW,
    ERASER,
    LINE,
    MEASURES,
    OVAL,
    PATH_SHAPES,
    POLYGON,
    POLYLINE,
    RHOMBUS,
    SHAPE_TOOL,
    TRIANGLE,
    WIDTHS,
)
from app.core.error_log import running_from_source_or_test_build
from app.core.favourites import MAX_FAVOURITES, Favourites, apply_to, favourite_of
from app.core.forms import COMBO
from app.core.forms import TEXT as FORM_TEXT
from app.core.history import History, file_key
from app.core.interface_size import NORMAL_SIZE
from app.core.journal import FOLDER_NAME as JOURNAL_FOLDER
from app.core.journal import Journal, Pending
from app.core.library import FOLDER_SETTING as LIBRARY_FOLDER_SETTING
from app.core.library import topics_in
from app.core.marker_styles import (
    LINE_KINDS,
    SEE_THROUGH_KINDS,
    STYLED_KINDS,
    TEXT_SIZES,
    MarkerStyles,
    from_hex,
    to_hex,
)
from app.core.measures import MEASURE_COLOR, AddMeasure, tidy_title
from app.core.my_data import MyData, Profiles, choice_for
from app.core.notes import CALLOUT, MONO, NOTE, SANS, SERIF, TEXT_BOX, AddTextBox, Remove, Replace
from app.core.ocr import OcrError
from app.core.ocr_cache import FOLDER_NAME as OCR_CACHE_FOLDER
from app.core.ocr_cache import OcrCache
from app.core.page_links import PageLink
from app.core.paragraphs import NO_ROOM, EditParagraph
from app.core.paths import data_dir, is_portable
from app.core.printing import BOOKLET
from app.core.replace_text import ACROSS, NOWHERE, ReplaceText, reason_said
from app.core.scan_read import LYING, UNREAD
from app.core.search import SearchHit
from app.core.settings import Settings
from app.core.signing_base import (
    DocumentClosed,
    NotAllowed,
    PasswordProtected,
    SigningError,
    TimestampFailed,
    Visible,
    empty_signature_fields,
    is_store_signer,
    sign_pdf,
)
from app.core.stamps import Stamp
from app.core.summary import summary_of, write_docx, write_pdf
from app.core.tool_keys import FAVOURITE_KEYS, TOOL_KEYS, tool_keys_wanted
from app.core.updates import Release
from app.core.versions import FOLDER_NAME as VERSIONS_FOLDER
from app.core.versions import Version, VersionError, Versions
from app.core.windows_store import CardBlocked, NoCard, SigningCancelled, StoreError, WrongPin
from app.core.xfa import XfaKind
from app.ui import (
    color_naming,
    help_topics,
    icons,
    paragraph_tool,
    picture_input,
    printer_papers,
    text_only,
)
from app.ui import spelling as spell_marks
from app.ui import theme as theme_module
from app.ui.about_dialog import AboutDialog
from app.ui.attachments_dialog import AttachmentsDialog
from app.ui.auto_scroll import AutoScrollBar
from app.ui.batch_sign_dialog import BatchSignDialog
from app.ui.clean_dialog import CleanDialog
from app.ui.color_menu import ColorMenu
from app.ui.command_palette import CommandPalette
from app.ui.compare_window import CompareChooser, CompareWindow
from app.ui.crop_dialog import SETTING as CROP_SETTING
from app.ui.crop_dialog import CropChoice, CropDialog
from app.ui.document_page import DocumentPage
from app.ui.error_reporting import ErrorReporter, ProvokedError
from app.ui.favourites_bar import FavouritesBar
from app.ui.features import (
    ALSO_IN_MENU,
    FEATURES,
    GROUP_STARTS,
    GROUPS,
    MODES,
    QUICK,
    TOOL_MENUS,
    Feature,
    Mode,
    translate,
)
from app.ui.form_data_work import FormDataWork
from app.ui.help_window import HelpWindow, TipBanner
from app.ui.key_names import KeyCommand, key_hint
from app.ui.library_window import LibraryWindow
from app.ui.link_dialog import LinkDialog, LinkTarget
from app.ui.long_message import LongMessage
from app.ui.mail_dialog import MailChoiceDialog
from app.ui.many_files_dialog import ManyFilesDialog, ManyFilesResult
from app.ui.margin_dialog import MarginChoice, MarginDialog
from app.ui.margin_dialog import remember as remember_margin
from app.ui.margin_dialog import remembered as remembered_margin
from app.ui.measure_tool import MAX_TIMES, MEASURE_TOOL, MIN_TIMES, Asked
from app.ui.mode_bar import ModeBar
from app.ui.my_data_dialog import MyDataDialog, datum_names, profile_title
from app.ui.organize_dialogs import (
    DEFAULT_PART_MB,
    EXCEL,
    IMAGES,
    INTERLEAVE,
    PICTURES,
    POWERPOINT,
    WORD,
    AuthorPasswordDialog,
    CompressDialog,
    ExportDialog,
    InsertWhereDialog,
    MergeDialog,
    ProtectDialog,
    ReorderDialog,
    ReplaceDialog,
    ResizeDialog,
    SplitDialog,
    SplitPagesDialog,
)
from app.ui.page_box import PageBox
from app.ui.page_marks_dialog import SETTING as PAGE_MARKS_SETTING
from app.ui.page_marks_dialog import PageMarksDialog
from app.ui.pages_dialog import DeletePagesDialog, ExtractPagesDialog
from app.ui.paragraph_tool import ELSEWHERE
from app.ui.password_dialog import PasswordDialog
from app.ui.pdf_view import (
    FORM_TOOL,
    IMAGE_TOOL,
    PARAGRAPH_TOOL,
    PLACE_TOOL,
    REDACT_TOOL,
    RULES_TOOL,
    SIGN_TOOL,
    SNAPSHOT_TOOL,
    STAMP_TOOL,
    PdfView,
)
from app.ui.photo_scan_dialog import LOOK_SETTING, PhotoScanDialog, photo_types
from app.ui.prepare_dialog import PrepareDialog
from app.ui.print_dialog import PrintChoices, PrintDialog
from app.ui.print_run import PrintRun, picture_of
from app.ui.properties_dialog import PropertiesDialog
from app.ui.read_aloud import ReadAloudBar
from app.ui.recognize_again_dialog import RecognizeAgainDialog
from app.ui.recovery_dialog import RecoveryDialog
from app.ui.rotate_dialog import RotateDialog
from app.ui.scale_dialog import ScaleChoice, ScaleDialog
from app.ui.scan_dialog import FOLDER_SETTING as SCAN_FOLDER_SETTING
from app.ui.scan_dialog import ScanDialog
from app.ui.search_panel import SearchPanel
from app.ui.series_dialog import SeriesDialog
from app.ui.settings_dialog import SettingsDialog
from app.ui.shape_icons import shape_icon
from app.ui.shape_tool import MANY
from app.ui.side_by_side import BesideArea
from app.ui.side_panel import SidePanel, Tab
from app.ui.sign_dialog import CertificateDialog
from app.ui.signature_dialog import SignatureDialog
from app.ui.signatures_dialog import SignaturesDialog
from app.ui.stamp_dialogs import PictureStampDialog, ReceivedDialog, WordsStampDialog
from app.ui.steps_box import step_name
from app.ui.text_recognition import TextRecognition
from app.ui.theme import PAPER_SETTING, THEME_SETTING, Paper, Theme, apply_theme
from app.ui.tool_strip import ToolStrip
from app.ui.translate_panel import TranslatePanel
from app.ui.unsaved_dialog import CANCEL, DISCARD, SAVE, UnsavedDialog
from app.ui.updater import UpdateBanner, Updater
from app.ui.versions_dialog import RESTORE, VIEW, VersionsDialog
from app.ui.when import when_text
from app.ui.word_count_dialog import WordCountDialog
from app.ui.zoom_control import ZoomControl


def signed_name(path: Path) -> Path:
    """The name proposed for a document just signed: "contrato-firmado.pdf"."""
    return path.with_name(f"{path.stem}{signed_suffix()}.pdf")


def signed_suffix() -> str:
    """«-firmado», in the language of the interface (only letters, a portal
    accepts it)."""
    return i18n.tr("-firmado")


EXPORT_SETTING = "exportar"  # what «Exportar» took out last time
TASK_LISTS_SETTING = "varios_archivos/listas"  # «Varias tareas seguidas», with their names
MANY_FILES_SETTING = "varios_archivos/opciones"  # what was chosen last time
COMPRESS_SETTING = "comprimir/nivel"  # the level «Comprimir» used last time
PREPARE_SETTING = "preparar_envio"  # what «Preparar para enviar» chose last time
SPLIT_SIZE_SETTING = "dividir/megas"  # the size of the parts «Dividir» made last time
CLEAN_SETTING = "copia_sin_anotaciones"  # what «Copia sin anotaciones» chose last time
# «Apoyar» in the corner of the bar below: shown unless turned off in Ajustes (task R.5).
SUPPORT_BUTTON_SETTING = "apoyar/boton"
SERIES_SETTING = "rellenar_en_serie"  # what «Rellenar en serie» chose last time
SERIES_TABLE_SETTING = "rellenar_en_serie/carpeta_tabla"  # where the last table was
DATA_KINDS_SETTING = "tapar/tipos_sin_marcar"  # kinds of data left unticked last time
COVER_WARNING_SETTING = "tapar/avisar"  # whether «Tapar datos» explains itself first
CERTIFICATE_SETTING = "firma/certificado"  # the certificate of Windows used last
CERTIFICATE_FILE_SETTING = "firma/archivo"  # the certificate file used last
DATE_SETTING = "firma/fecha"  # whether the date is written under the signature
# Big enough to press comfortably with a finger on a touch screen.
MIN_BUTTON_HEIGHT = 40
# The row with the menu, the modes and the search box is a little lower.
BAR_BUTTON_HEIGHT = 34
STATUS_MESSAGE_MS = 6000
LIGHT_WORK_BYTES = 3_000_000  # joining or cutting so little is done at once, with no window
PRINT_PREVIEW_PIXELS = 700  # of the longest side of the page in the print window
CLOSED_TABS_KEPT = 20  # documents Ctrl+Mayús+T can open again, the last first
STATUS_MESSAGE_LONG_MS = 12000  # a message with more to read
LAST_FOLDER_SETTING = "ultima_carpeta"
COMPARE_HEIGHT = 210  # of the list of changes, under the documents
WELCOME_RECENT = 5  # recent documents offered on the welcome page
# The tools of each mode with their names under the drawing, or only the drawings.
TOOLBAR_SETTING = "barra_herramientas"
# Where the button of each tool is; the ones not here are of Anotar.
MODES_OF_TOOLS = {
    SNAPSHOT_TOOL: (Mode.READ,),
    TEXT_BOX: (Mode.STUDY, Mode.FILL_SIGN),
    STAMP_TOOL: (Mode.FILL_SIGN,),
    SIGN_TOOL: (Mode.FILL_SIGN,),
    PLACE_TOOL: (Mode.FILL_SIGN,),
    FORM_TOOL: (Mode.FILL_SIGN,),
    PARAGRAPH_TOOL: (Mode.ORGANIZE,),
    IMAGE_TOOL: (Mode.ORGANIZE,),
    RULES_TOOL: (Mode.ORGANIZE,),
    REDACT_TOOL: (Mode.FILL_SIGN, Mode.ORGANIZE),
}
WINDOW_SETTING = "ventana"  # size, place and maximized, as Qt keeps them


def recent_number(number: int) -> str:
    """The number of a file in «Abrir recientes», as Word writes it: the
    first ten have a key (1…9, then 0 for the tenth); the rest only their
    number, never one already used (R.16 f)."""
    if number < 10:
        return f"&{number}"
    if number == 10:
        return "1&0"
    return str(number)


SAVE_AS, SAVE_HERE = "save_as", "save_here"  # answers to a warning before saving
# Something of another program taken away, too big to copy: saving makes it
# impossible to undo. Asked every time, whatever the settings say.
FOREIGN_LOST = "foreign_lost"
RESTORE_TRIES = 6
RESTORE_PAUSE = 0.25  # seconds
PLACE_DELAY_MS = 2000  # how long after turning the page it is remembered
SLEEP_CHECK_MS = 60_000  # how often the documents out of sight are looked at
MARKERS_SETTING = "rotuladores"  # colour and opacity of each marking tool
FAVOURITES_SETTING = "favoritas"  # the favourite tools, in the order of their bar
TOOLBAR_NAMES, TOOLBAR_ICONS = "nombres", "iconos"
TOP_SEARCH_WIDTH = 280
TOP_SEARCH_MIN_WIDTH = 110  # in a narrow window it gives up some width first
SIDE_PANEL_SETTING = "panel_lateral"  # "", "miniaturas", "indice" or "anotaciones"
SUMMARY_FORMAT_SETTING = "resumen/formato"  # "pdf" or "docx": the last one chosen
TWO_PAGES_SETTING = "vista/dos_paginas"  # {"on", "cover"}: how the last change left it
MEASURE_SCALE_SETTING = "medir/escala"  # what the scale dialog offers: the last one given
MEASURE_SETTING = "medir/como"  # what was measured last, and how: kind, colour, scale…
SHEET_SETTING = "hoja_nueva"  # the kind of sheet Insertar hoja puts: the last one chosen


def free_name_beside(path: Path, stem: str) -> Path:
    """«stem.pdf» in the folder of ``path``, with a number if it is taken."""
    return combine.free_name(Path(path).with_name(f"{stem}.pdf"))


def _portal_name_beside(path: Path) -> Path:
    """«Solicitud_de_beca_para_enviar.pdf» beside ``path``: a name every
    portal accepts, with a number if it is taken."""
    stem = prepare_send.portal_name(Path(path).stem) + i18n.tr("_para_enviar")
    found = Path(path).with_name(f"{stem}.pdf")
    number = 2
    while found.exists():
        found = found.with_name(f"{stem}_{number}.pdf")
        number += 1
    return found


def picture_file_bytes(path) -> bytes | None:
    """The bytes of a picture file to put in a PDF, as it is seen: a JPEG or
    PNG as it is, unless its note (EXIF) says to turn it; anything else (or a
    turned photo) as PNG. None if it cannot be read."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImageIOHandler, QImageReader

    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        return None
    plain = reader.transformation() == QImageIOHandler.Transformation.TransformationNone
    if plain and Path(path).suffix.lower() in (".jpg", ".jpeg", ".png"):
        try:
            return Path(path).read_bytes()
        except OSError:
            return None
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def pages_text(pages: list[int], tr=lambda text: text) -> str:
    """«Página 3» or «Páginas 2-4 y 7», counting from 1, for messages."""
    pages = sorted(set(pages))
    if len(pages) == 1:
        return tr("Página {0}").format(pages[0] + 1)
    runs: list[list[int]] = []
    for page in pages:
        if runs and page == runs[-1][-1] + 1:
            runs[-1].append(page)
        else:
            runs.append([page])
    parts = [str(run[0] + 1) if len(run) == 1 else f"{run[0] + 1}-{run[-1] + 1}" for run in runs]
    joined = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + tr(" y ") + parts[-1]
    return tr("Páginas {0}").format(joined)


class MainWindow(QMainWindow):
    """Top-level window of the program."""

    # Off in the automatic tests, whose documents all live in temporary folders.
    warn_about_temporary_folders = True

    def __init__(
        self, settings: Settings | None = None, reporter: ErrorReporter | None = None
    ) -> None:
        super().__init__()
        self.settings = settings if settings is not None else Settings()
        spell_marks.configure(self.settings)
        color_naming.install(self.settings)  # the user's own names for colours
        self.reporter = reporter if reporter is not None else ErrorReporter(parent=self)
        # Tests turn this off so that message boxes do not block them.
        self.show_problem_dialogs = True
        self.history = History(self.settings)
        self._told_settings_failed = False
        self._restoring = False  # True while the tabs of the last time are coming back
        self._absent_tabs: list[Path] = self.history.absent_tabs()
        # Every change is written down here at once, apart from the PDF, next to
        # the settings (so the portable version keeps it in its own folder).
        self.journal = Journal(self.settings.path.parent / JOURNAL_FOLDER)
        # Pages recognised in a run that has not ended yet (a power cut).
        self.ocr_cache = OcrCache(self.settings.path.parent / OCR_CACHE_FOLDER)
        # The safety net under "Guardar": how each PDF was before it was saved.
        self.versions = Versions(self.settings.path.parent / VERSIONS_FOLDER)
        # Saving by itself, only for whoever turns it on: after a while without
        # changes, never while editing.
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.timeout.connect(self._autosave)
        self._front_page: DocumentPage | None = None  # the one a tab change leaves
        self.apply_save_settings()
        self._version_not_kept = False
        self._versioned: set[str] = set()  # files whose version was kept in this session
        # For the tests: the answer to a warning before saving, without the question
        # (SAVE_AS, SAVE_HERE or CANCEL).
        self.save_warning_answer: str | None = None
        # For the tests: the answer to "restore this version?" without the question.
        self.restore_answer: bool | None = None
        # For the tests: the answer to "recover the changes?" without the question.
        self.recovery_answer: bool | None = None
        # The page being read is remembered a moment after it changes, not only
        # when closing: after a power cut the document comes back where it was.
        self._place_timer = QTimer(self)
        self._place_timer.setSingleShot(True)
        self._place_timer.setInterval(PLACE_DELAY_MS)
        self._place_timer.timeout.connect(self._remember_current_place)
        # Documents out of sight for a while give back their memory (sleeping tabs).
        self._sleep_timer = QTimer(self)
        self._sleep_timer.setInterval(SLEEP_CHECK_MS)
        self._sleep_timer.timeout.connect(self.sleep_unseen_tabs)
        self._sleep_timer.start()
        # How a protected PDF gets its password. Tests put their own answer here.
        self.ask_password = self._ask_password
        self._password_dialogs: bool | None = None  # None: as show_problem_dialogs
        self._password_questions: dict[str, PasswordDialog] = {}  # open ones, by file
        self._print_run: PrintRun | None = None
        # Set when a new version is ready: run after this program has closed.
        self.after_exit_command: list[str] | None = None
        self.updater = Updater(self.settings, self)
        self.updater.found.connect(self._new_version_found)
        self.updater.nothing_new.connect(self._no_new_version)
        self.updater.progress.connect(self._update_progress)
        self.updater.ready.connect(self._update_ready)
        self.updater.failed.connect(self._update_failed)
        self._printer: QPrinter | None = None  # kept alive while it prints
        self.setWindowTitle(APP_NAME)
        self.resize(1240, 800)
        self._restore_window_place()
        self.setAcceptDrops(True)  # a PDF dropped on the window is opened

        self._full_screen = False
        self._was_maximized = False
        self._docks_before: list[QWidget] = []
        self.feature_actions: dict[str, QAction] = {}
        self.mode_toolbars: dict[Mode, QToolBar] = {}
        self._toolbar_icons_only = False
        self.theme_actions: dict[Theme, QAction] = {}
        self.paper_actions: dict[Paper, QAction] = {}
        # The size of the interface this copy of the program started with.
        self.interface_size = NORMAL_SIZE
        # Set when the program must start again after this window closes.
        self.restart_wanted = False

        # Made before the actions it will show, so that when the window goes
        # the tools go first and never hear about actions already gone.
        self.tools_bar = QToolBar(self.tr("Herramientas"), self)
        self.tool_strip = ToolStrip(self.tools_bar)
        self.tool_strip.keys_left.connect(self._keys_to_the_page)
        self._build_feature_actions()
        self._build_tool_keys()
        self._build_mode_bar()
        self._build_tool_bars()
        self.form_work = FormDataWork(self)  # emptying a form, and its data (V.10)
        self._build_menus()
        self.welcome = self._build_welcome()
        # Every open document is a page of this stack, with a tab above it.
        self.documents: list[DocumentPage] = []
        self.document_tabs = DocumentTabBar()
        self.document_tabs.setObjectName("documentTabs")
        self.document_tabs.setAccessibleName(self.tr("Documentos abiertos"))
        self.document_tabs.setMovable(True)
        self.document_tabs.setExpanding(False)
        self.document_tabs.setDrawBase(False)
        self.document_tabs.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.document_tabs.setUsesScrollButtons(True)
        self.document_tabs.hide()
        self.pages = QStackedWidget()
        self.pages.addWidget(self.welcome)
        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        self.update_banner = UpdateBanner()
        central_layout.addWidget(self.update_banner)
        self.tip_banner = TipBanner()
        self.tip_banner.show_wanted.connect(self.open_help)
        self.tip_banner.another_wanted.connect(self.offer_another_tip)
        self.tip_banner.never_wanted.connect(self._no_more_tips)
        central_layout.addWidget(self.tip_banner)
        self.help_window: HelpWindow | None = None
        central_layout.addWidget(self.document_tabs)
        # Two documents at once: the one in front on the left, another beside it.
        self.beside = BesideArea()
        self.beside.close_asked.connect(self.stop_beside)
        self.beside.link_here.connect(self.finish_link)
        self.beside.link_cancelled.connect(self.cancel_link)
        self._pending_link: tuple | None = None  # (source, words area, target, old link)
        self.halves = QSplitter(Qt.Orientation.Horizontal)
        self.halves.setObjectName("documentHalves")
        self.halves.setChildrenCollapsible(False)
        self.halves.setHandleWidth(4)
        self.halves.addWidget(self.pages)
        self.halves.addWidget(self.beside)
        self.beside.hide()
        # «Traducir» (task R.11): the translation of the document in front, beside it.
        self.translate_panel = TranslatePanel(
            self.settings, self.settings.path.parent / translation.FOLDER
        )
        self.translate_panel.closed.connect(lambda: self.pdf_view.setFocus())
        self.translate_panel.closed.connect(self._refresh_toggles)
        self.translate_panel.recognise_wanted.connect(lambda: self.recognize_text())
        self.halves.addWidget(self.translate_panel)
        self.halves.setStretchFactor(2, 0)
        self.translate_panel.hide()
        central_layout.addWidget(self.halves, 1)
        # «Leer en voz alta» (task V.4): its controls, under the documents.
        self.read_aloud_bar = ReadAloudBar(self.settings)
        self.read_aloud_bar.closed.connect(lambda: self.pdf_view.setFocus())
        self.read_aloud_bar.state_changed.connect(self._refresh_toggles)
        self.read_aloud_bar.closed.connect(self._refresh_toggles)
        self.read_aloud_bar.recognise_wanted.connect(self._recognise_to_read)
        self.read_aloud_bar.help_wanted.connect(lambda: self.open_help("read_aloud_voices"))
        self.read_aloud_bar.show_wanted.connect(self._bring_view)
        self.read_aloud_bar.went_wrong.connect(
            lambda error: self.reporter.log.record(type(error), error, None, "leer en voz alta")
        )
        central_layout.addWidget(self.read_aloud_bar)
        # «Desplazamiento automático» (task V.15), in the same place.
        self.auto_scroll_bar = AutoScrollBar(self.settings)
        self.auto_scroll_bar.closed.connect(lambda: self.pdf_view.setFocus())
        self.auto_scroll_bar.closed.connect(self._refresh_toggles)
        self.auto_scroll_bar.ended.connect(
            lambda: self.statusBar().showMessage(
                self.tr("Has llegado al final del documento."), STATUS_MESSAGE_MS
            )
        )
        central_layout.addWidget(self.auto_scroll_bar)
        self.word_count_dialog = None
        self.setCentralWidget(central)
        # A click in one half makes the tools act on its document.
        QApplication.instance().focusChanged.connect(self._focus_moved)
        self._been_away = False
        # A page kept ready for the next document that is opened. While nothing
        # is open it also stands in as "the current document" (an empty one).
        self._spare = self._new_page()
        # Tests answer the properties window themselves (dialog → accepted?).
        self.properties_answer = None
        self._closed_tabs: list[Path] = []  # closed in this session, the last at the end
        self._warm_spares = False
        self.update_banner.update_wanted.connect(self.update_now)
        self.update_banner.cancel_wanted.connect(self.updater.cancel)
        self.update_banner.skip_wanted.connect(self._skip_new_version)
        self.document_tabs.currentChanged.connect(self._tab_changed)
        self.document_tabs.tabCloseRequested.connect(self.close_document)
        self.document_tabs.beside_asked.connect(self._beside_from_tab)
        self.document_tabs.menu_asked.connect(self._tab_menu)
        self.document_tabs.tabMoved.connect(self._tab_moved)

        self.statusBar().setSizeGripEnabled(True)
        self.page_box = PageBox(self.pdf_view)
        self.page_box.go_to.connect(lambda: self.pdf_view.setFocus())
        self.page_box.told.connect(
            lambda text: self.statusBar().showMessage(text, STATUS_MESSAGE_MS)
        )
        self.speed_label = QLabel()
        self.speed_label.setObjectName("speedLabel")
        self.speed_label.setVisible(running_from_source_or_test_build())
        # Always in sight: whether the document in front is saved.
        self.save_state_label = QLabel()
        self.save_state_label.setObjectName("saveStateLabel")
        self.save_state_label.setAccessibleName(self.tr("Estado de guardado"))
        self.statusBar().addPermanentWidget(self.save_state_label)
        # For the tests: the answer to "save the changes?" without showing the question.
        self.unsaved_answer: str | None = None
        # For the tests: the pages to recognise again, without asking.
        self.recognize_again_answer: list[int] | None = None
        self.margin_answer: MarginChoice | None = None  # the tests answer without asking
        self.crop_answer: CropChoice | None = None  # the tests answer without asking
        # Instead of the «Números de página y marca de agua» window: takes it
        # and says whether to go on.
        self.page_marks_answer = None
        # Tests replace this: given the window of attached files instead of showing it.
        self.attachments_answer = None
        # «Enviar por correo»: the tests answer «¿Con qué correo?» (given the
        # window, says whether to go on) and «¿Una copia más ligera?»
        # ("lighter", "as_is" or "" to cancel), and replace what reaches Windows.
        self.mail_choice_answer = None
        self.big_mail_answer: str | None = None
        self.find_mail_program = mail.default_program
        self.mail_program_send = mail.send_with_program
        self.open_web_address = lambda address: QDesktopServices.openUrl(QUrl(address))
        self.open_mail_address = lambda address: QDesktopServices.openUrl(QUrl(address))
        self.show_file_in_folder = mail.show_in_folder
        self.last_mail: tuple | None = None  # (how, file attached), for the tests
        self.summary_target: Path | None = None  # the tests choose the file without asking
        self.library: LibraryWindow | None = None
        self.library_asks_folder = True  # the first time, it asks for the folder at once
        self.open_exported = True  # a summary made is opened (not in the tests)
        # For the tests: the other document of a link and where, without the dialog;
        # and where a document that is not found is now ("" = not known).
        self.link_answer: LinkTarget | tuple[Path, str] | None = None
        self.where_is_answer: Path | str | None = None
        # For the tests: «Mis datos» as written in the dialog, without showing it.
        self.my_data_answer: MyData | Profiles | None = None
        self.my_data_menu: QMenu | None = None
        self.stamps_menu: QMenu | None = None
        # For the tests: the picture made (b"" to cancel), and the answer to
        # "¿Quitar tu firma?".
        self.signature_answer: bytes | None = None
        self.forget_signature_answer: bool | None = None
        self.signature_menu: QMenu | None = None
        # For the tests: "copy", "same" or "" (cancel) when saving what was just
        # signed, and what the "Guardar como" window answers, given its suggestion.
        self.signed_save_answer: str | None = None
        # For the tests, signing with a certificate: whether to save first, the
        # signer chosen, and where the signed document goes (given the proposal).
        self.sign_save_answer: bool | None = None
        self.signer_answer = None
        self.sign_target_answer = None
        # For the tests: whether to sign without a timestamp when the server fails.
        self.timestamp_failed_answer: bool | None = None
        # For the tests: the documents and the placement «Firmar varios» answers.
        self.sign_many_answer = None
        self.many_files_answer = None  # the tests fill the window in instead of a person
        if sys.platform.startswith("linux"):  # Linux asks no PIN for a card: we do (7.6)
            from app.core import linux_card

            linux_card.ask_pin = self._ask_card_pin
        self._sign_when_saved: DocumentPage | None = None
        # «Firmar aquí»: the place clicked, until the certificate is asked for.
        self._sign_in: tuple[DocumentPage, int, str, object] | None = None
        self._closing = False  # the signature being made closes the document
        # For the tests, Unir / Dividir / Extraer: whether to save first, the
        # documents to join, how to cut (parts, titles, folder; or a function that
        # fills the window in) and where the result goes (given the proposal).
        self.save_first_answer: bool | None = None
        self.merge_answer: list[Path] | None = None
        self.split_answer = None
        self.split_prepared_answer: bool | None = None  # cut the copy that is too big?
        # For the tests, Insertar páginas: the files chosen and where they go.
        self.insert_files_answer: list[Path] | None = None
        self.insert_where_answer: int | None = None
        # The tests answer «Sustituir páginas» without asking: (file, first, last, theirs).
        self.replace_answer: tuple | None = None
        self.reorder_answer: tuple[str, bool] | None = None  # (way, backs reversed)
        self.split_pages_answer: tuple[list[int], bool] | None = None  # (pages, by the fold)
        self.new_document_answer: str | None = None  # the tests choose the sheet
        self.blank_answer: bool | None = None  # the tests answer «¿Las quito?»
        self.resize_answer: tuple | None = None  # the tests answer (size, pages)
        # «Copiar páginas»: (PDF bytes, sizes, how many) to paste in any tab.
        self.copied_pages: tuple[bytes, tuple, int] | None = None
        self._copying_pages: list[int] = []
        self.swap_image_answer = None  # the tests give the picture's path
        self.photo_files_answer: list[Path] | None = None
        # Instead of the «Exportar» window: takes it and says whether to go on;
        # and instead of asking where: takes the proposal, gives the file or folder.
        self.export_answer = None
        # Instead of asking: whether to go on after the «Tapar datos» warning.
        self.cover_warning_answer: bool | None = None
        # For the tests: what «Corregir texto» writes, without asking.
        self.correct_text_answer: str | None = None
        self.export_target_answer = None
        # Instead of the «De foto a PDF» window: takes it and says whether to go on.
        self.photo_scan_answer = None
        # Instead of the «Escanear» window: takes it and says whether to go on.
        self.scan_answer = None
        self.organize_target_answer = None
        # Instead of the «Comprimir» and «Contraseña» windows: takes it and
        # says whether to go on.
        self.compress_answer = None
        self.protect_answer = None
        # Instead of the «Preparar para enviar» window: takes it and says
        # whether to go on.
        self.prepare_answer = None
        # Instead of the «Copia sin anotaciones» window: takes it and says
        # whether to go on.
        self.clean_answer = None
        # Instead of the «Rellenar en serie» windows: the table chosen, and a
        # function that takes the window and says whether to go on.
        self.series_table_answer: Path | None = None
        self.series_answer = None
        self.series_report: series.Report | None = None  # how the last one went
        # Instead of asking for the other version to compare with: its path.
        self.compare_answer: str | None = None
        self.compare_window: CompareWindow | None = None
        # The two documents being compared: (earlier, newer, result).
        self._compared: tuple[DocumentPage, DocumentPage, Comparison] | None = None
        self.last_file_work: tuple | None = None  # the answer of the last copy written
        self._file_work: file_work.FileWork | None = None
        self._then_when_saved = None  # (page, what to do) once it is saved
        self.save_as_answer = None
        self.new_stamp_answer: Stamp | None = None  # the tests answer without asking
        # The files of «Poner imagen», for the tests.
        self.add_image_answer: list[str] | None = None
        # (name, picture) of a new stamp made of a picture, and the settings of
        # «Recibido»: the tests answer without asking.
        self.picture_stamp_answer: tuple[str, bytes] | None = None
        self.received_answer: stamps.Received | None = None
        self._saving_to_close: list[DocumentPage] = []  # being saved before closing
        self._after_saving = None  # what to do once they are all saved
        self.statusBar().addPermanentWidget(self.speed_label)
        # Only there after a jump (a link, the index, a search…): task H.1.
        self.back_button = QToolButton()
        self.back_button.setObjectName("backButton")
        self.back_button.setText(self.tr("Volver"))
        self.back_button.setIcon(icons.icon("go_back"))
        self.back_button.setIconSize(QSize(16, 16))
        self.back_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.back_button.setToolTip(self.tr("Volver a donde estabas antes de saltar aquí"))
        self.back_button.setAccessibleName(self.tr("Volver a donde estabas"))
        self.back_button.clicked.connect(lambda _checked=False: self.go_back())
        self.back_button.hide()
        self.statusBar().addPermanentWidget(self.back_button)
        self.statusBar().addPermanentWidget(self.page_box)
        self.zoom_control = ZoomControl(self.pdf_view)
        self.statusBar().addPermanentWidget(self.zoom_control)
        # Discreet, always in the same corner, for whoever wants to help (task R.5).
        self.support_button = QToolButton()
        self.support_button.setObjectName("supportButton")
        self.support_button.setDefaultAction(self.support_action)
        self.support_button.setText(self.tr("Apoyar"))
        self.support_button.setIcon(icons.icon("support", icons.MUTED))
        self.support_button.setIconSize(QSize(14, 14))
        self.support_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.support_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.support_button.setToolTip(self.support_action.statusTip())
        self.support_button.setAccessibleName(self.tr("Apoyar el proyecto"))
        self.support_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.statusBar().addPermanentWidget(self.support_button)
        self.long_message = LongMessage(self.statusBar(), self)
        self.show_support_button(self.settings.get(SUPPORT_BUTTON_SETTING, True) is not False)

        # Functions that already work. Every other one says it is not built yet.
        self.feature_handlers = {
            "open": self.choose_and_open,
            "search": self.show_search,
            "sign_certificate": self.sign_with_certificate,
            "sign_close": self.sign_and_close,
            "sign_many": self.sign_many,
            "many_files": lambda: self.do_many_files(),
            "task_list": lambda: self.do_task_list(),
            "reopen_tab": self.reopen_closed_tab,
            "go_back": self.go_back,
            "go_forward": self.go_forward,
            "properties": self.show_properties,
            "check_signatures": self.check_signatures,
            "ocr": self.recognize_text,
            "ocr_again": self.recognize_again,
            "zoom_in": lambda: self.pdf_view.zoom_in(),
            "zoom_out": lambda: self.pdf_view.zoom_out(),
            "fit_comfortable": lambda: self.pdf_view.fit_comfortable(),
            "fit_width": lambda: self.pdf_view.fit_width(),
            "fit_page": lambda: self.pdf_view.fit_page(),
            "rotate_view": lambda: self.pdf_view.rotate_view(),
            "fullscreen": self.toggle_full_screen,
            "go_to_page": self.go_to_page,
            "go_to_article": lambda: self.go_to_page(place=True),
            "bookmark": self.add_bookmark,
            "copy": self.copy,
            "thumbnails": lambda: self.toggle_side_panel(Tab.THUMBNAILS),
            "outline": lambda: self.toggle_side_panel(Tab.OUTLINE),
            "edit_outline": self.edit_outline,
            "annotations": lambda: self.toggle_side_panel(Tab.ANNOTATIONS),
            "layers": lambda: self.toggle_layers(),
            "reading_mode": self.toggle_reading_mode,
            "print": self.print_document,
            "print_poster": lambda: self.print_document(poster=True),
            "email": lambda: self.send_by_mail(),
            "translate": lambda: self.toggle_translation(),
            "read_aloud": lambda: self.toggle_read_aloud(),
            "only_text": lambda: self.toggle_only_text(),
            "auto_scroll": lambda: self.toggle_auto_scroll(),
            "word_count": lambda: self.count_words(),
            "highlight": lambda: self.use_marker(HIGHLIGHT),
            "underline": lambda: self.use_marker(UNDERLINE),
            "squiggly": lambda: self.use_marker(SQUIGGLY),
            "strikeout": lambda: self.use_marker(STRIKEOUT),
            "note": lambda: self.use_writing_tool(NOTE),
            "text_box": lambda: self.use_writing_tool(TEXT_BOX),
            "callout": lambda: self.use_writing_tool(CALLOUT),
            # On a document without fields (a scan, a letter) one writes anywhere:
            # it is the same text, in the mode of filling.
            "type_text": lambda: self.use_writing_tool(TEXT_BOX),
            "create_form": self.create_form,
            "draw": lambda: self.use_writing_tool(DRAW),
            "shapes": lambda: self.use_writing_tool(SHAPE_TOOL),
            "measure": lambda: self.measure(),
            "eraser": lambda: self.use_writing_tool(ERASER),
            "hide_annotations": self.toggle_annotations,
            "two_pages": self.toggle_two_pages,
            "review": self.toggle_review,
            "summary": self.export_summary,
            "clean_copy": lambda: self.save_clean_copy(),
            "beside": self.toggle_beside,
            "library": self.show_library,
            "add_image": lambda: self.add_image(),
            "link": self.link_selection,
            "fill_form": self.fill_form,
            "clear_form": lambda: self.form_work.clear(),
            "export_form": lambda: self.form_work.export(),
            "import_form": lambda: self.form_work.bring(),
            "my_data": self.show_my_data,
            "my_data_edit": self.edit_my_data,
            "fill_series": lambda: self.fill_in_series(),
            "stamps": self.show_stamps,
            "company_stamp": self.new_picture_stamp,
            "received": self.put_received,
            "sign_drawn": self.show_signature,
            "my_signature": lambda: self.make_signature(my_signature.SIGNATURE),
            "initials_everywhere": self.initials_everywhere,
            "margins": self.add_margin,
            "page_marks": lambda: self.put_page_marks(),
            "attachments": lambda: self.show_attachments(),
            "undo": self.undo,
            "redo": self.redo,
            "save": self.save_document,
            "save_as": self.save_document_as,
            "insert_sheet": self.insert_sheet,
            "pages": self.organize_pages,
            "rotate": lambda: self.rotate_pages(90),
            "replace_pages": self.replace_pages,
            "interleave_pages": self.interleave_pages,
            "split_pages": self.split_pages,
            "duplicate_pages": lambda: self.duplicate_pages(),
            "copy_pages": lambda: self.copy_pages(),
            "paste_pages": lambda: self.paste_pages(),
            "remove_blank_pages": self.remove_blank_pages,
            "resize_pages": self.resize_pages,
            "crop_pages": self.crop_pages,
            "delete_pages": lambda: self.delete_pages(),
            "merge": self.merge_documents,
            "split": self.split_document,
            "extract_pages": lambda: self.extract_pages(),
            "insert_pages": lambda: self.insert_pages(),
            "new_document": self.new_document,
            "photo_to_pdf": lambda: self.photo_to_pdf(),
            "scan": lambda: self.scan_document(),
            "export": lambda: self.export_pages(),
            "to_word": lambda: self.export_pages(preset={"what": WORD}),
            "to_powerpoint": lambda: self.export_pages(preset={"what": POWERPOINT}),
            "to_excel": lambda: self.export_pages(preset={"what": EXCEL}),
            "extract_images": lambda: self.export_pages(preset={"what": PICTURES}),
            "edit_text": self.edit_text,
            "replace": self.show_replace,
            "edit_images": self.take_image_tool,
            "edit_shapes": self.take_shape_editor,
            "redact": lambda: self.cover_data(),
            "find_data": lambda: self.show_data_panel(),
            "snapshot": self.take_snapshot_tool,
            "prepare_send": lambda: self.prepare_to_send(),
            "compress": lambda: self.compress_document(),
            "password": lambda: self.change_password(),
            "compare": lambda: self.compare_versions(),
        }
        self._mark_pending_features()
        self._build_key_commands()
        self._refresh_save_actions()
        self._refresh_edit_actions()

        self.set_theme(Theme.from_setting(self.settings.get(THEME_SETTING)), remember=False)
        self.set_paper(Paper.from_setting(self.settings.get(PAPER_SETTING)), remember=False)
        # Follow Windows when it switches between light and dark.
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._system_theme_changed)
        self.set_mode(Mode.READ)
        self._refresh_welcome_recent()

    # ---- construction -------------------------------------------------

    def _build_feature_actions(self) -> None:
        # What the buttons that turn something on and off say now (R.15).
        self._live_tips: dict[str, str] = {}
        self._said_keys: dict[str, list[str]] = {}
        for feature in FEATURES:
            action = QAction(translate(feature.name), self)
            action.setObjectName(f"feature_{feature.id}")
            action.setToolTip(translate(feature.description))
            action.setStatusTip(translate(feature.description))
            if icons.has_icon(feature.id):
                action.setIcon(icons.icon(feature.id, chosen="accent"))
            if feature.short:
                action.setIconText(translate(feature.short))  # on its button
            action.triggered.connect(lambda _checked=False, f=feature: self.run_feature(f))
            self.feature_actions[feature.id] = action
        self._build_group_actions()
        open_action = self.feature_actions["open"]
        open_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Open))
        # Until a document says otherwise, the annotations are in sight.
        self.feature_actions["hide_annotations"].setText(self.tr("Ocultar anotaciones"))

    def _build_tool_keys(self) -> None:
        """A key for each tool and a digit for each favourite, while the page
        has the keyboard (every page gets them in ``_new_page``)."""
        self.tool_key_actions: dict[str, QAction] = {}
        for feature_id in TOOL_KEYS:
            action = QAction(translate(self._feature_named(feature_id).name), self)
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            action.triggered.connect(lambda _checked=False, f=feature_id: self.use_tool_key(f))
            self.tool_key_actions[feature_id] = action
        self.favourite_key_actions: list[QAction] = []
        for index, _key in enumerate(FAVOURITE_KEYS):
            action = QAction(self.tr("Herramienta favorita {0}").format(index + 1), self)
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            action.triggered.connect(lambda _checked=False, i=index: self.use_favourite_key(i))
            self.favourite_key_actions.append(action)

    def apply_tool_keys(self) -> None:
        """Follow what the settings say now about the keys (kept for callers)."""
        self.apply_shortcuts()

    # ---- the keys of every function ------------------------------------------

    def _build_key_commands(self) -> None:
        """Every function that can have a key, in the groups the settings show.

        Each one has the action that answers its keys. The keys without Ctrl
        or Alt only answer while the document has the keyboard: a function that
        answers everywhere gets, for those, a twin action on every document.
        """
        self.key_commands: dict[str, KeyCommand] = {}

        def add(command_id, name, group, action, page_only=False, twin=None):
            if not page_only and twin is None:
                twin = QAction(name, self)
                twin.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
                twin.triggered.connect(lambda _checked=False, a=action: a.trigger())
            self.key_commands[command_id] = KeyCommand(command_id, name, group, action, twin)

        def everywhere(name, run) -> QAction:
            action = QAction(name, self)
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
            action.triggered.connect(lambda _checked=False: run())
            self.addAction(action)
            return action

        # The tools: their letters on the document, a combination everywhere.
        tools = self.tr("Herramientas de Anotar")
        for feature_id in TOOL_KEYS:
            name = translate(self._feature_named(feature_id).name)
            run = everywhere(name, lambda f=feature_id: self.use_tool_key(f))
            add(feature_id, name, tools, run, twin=self.tool_key_actions[feature_id])
        for index, letters in enumerate(self.favourite_key_actions, start=1):
            run = everywhere(letters.text(), lambda i=index - 1: self.use_favourite_key(i))
            add(f"favourite_{index}", letters.text(), tools, run, twin=letters)

        file_group, edit_group, view_group = self.tr("Archivo"), self.tr("Editar"), self.tr("Ver")
        menu_commands = [
            ("open", self.open_menu_action, file_group),
            ("close_tab", self.close_tab_action, file_group),
            ("reopen_tab", self.reopen_tab_action, file_group),
            ("next_tab", self.next_tab_action, file_group),
            ("previous_tab", self.previous_tab_action, file_group),
            ("save", self.save_action, file_group),
            ("save_as", self.save_as_action, file_group),
            ("revert", self.revert_action, file_group),
            ("print", self.print_action, file_group),
            ("email", self.email_action, file_group),
            ("properties", self.properties_action, file_group),
            ("sign_many", self.sign_many_action, file_group),
            ("many_files", self.many_files_action, file_group),
            ("versions", self.versions_action, file_group),
            ("recover_discarded", self.recover_discarded_action, file_group),
            ("settings", self.settings_action, file_group),
            ("quit", self.quit_action, file_group),
            ("undo", self.undo_action, edit_group),
            ("redo", self.redo_action, edit_group),
            ("copy", self.copy_action, edit_group),
            ("paste", self.paste_action, edit_group),
            ("duplicate", self.duplicate_action, edit_group),
            ("delete", self.delete_action, edit_group),
            ("select_all", self.select_all_action, edit_group),
            *(
                (f"mode_{number}", self.mode_actions[mode], view_group)
                for number, mode in enumerate(MODES, start=1)
            ),
            ("search", self.search_action, view_group),
            ("fit_comfortable", self.initial_size_action, view_group),
            ("fullscreen", self.full_screen_action, view_group),
            ("reading_cursor", self.reading_cursor_action, view_group),
            ("go_to_page", self.go_to_page_action, view_group),
            ("bookmark", self.bookmark_action, view_group),
            ("go_back", self.go_back_action, view_group),
            ("go_forward", self.go_forward_action, view_group),
            ("rotate_view", self.rotate_view_action, view_group),
            ("read_aloud_pause", self.read_aloud_pause_action, view_group),
            ("side_panel", self.side_panel_action, view_group),
            ("help", self.help_action, self.tr("Ayuda")),
            ("finder", self.finder_action, self.tr("Ayuda")),
            ("check_updates", self.check_updates_action, self.tr("Ayuda")),
            ("copy_report", self.copy_report_action, self.tr("Ayuda")),
            ("support", self.support_action, self.tr("Ayuda")),
        ]
        # The actions of editing answer only on the document already (in a box
        # of text, Ctrl+C copies that text).
        on_the_page = {"undo", "redo", "copy", "paste", "duplicate", "delete", "select_all"}
        for command_id, action, group in menu_commands:
            name = action.text().replace("&", "").rstrip("…").strip()
            add(command_id, name, group, action, page_only=command_id in on_the_page)
        # Every other function of the tool bars, by its mode.
        for feature in FEATURES:
            if feature.id in self.key_commands or feature.id not in self.feature_handlers:
                continue
            action = everywhere(translate(feature.name), lambda f=feature: self.use_key_of(f))
            add(feature.id, translate(feature.name), translate(feature.mode.value), action)
        made_here = [
            command.twin
            for command in self.key_commands.values()
            if command.twin is not None
            and command.twin not in self.tool_key_actions.values()
            and command.twin not in self.favourite_key_actions
        ]
        for page in [*self.documents, self._spare]:
            page.view.addActions(made_here)
        self.apply_shortcuts()

    def use_key_of(self, feature: Feature) -> None:
        """The key of a function of a tool bar: the same as its button."""
        self.run_feature(feature)

    def apply_shortcuts(self) -> None:
        """Give every function the keys the settings say now."""
        plain_wanted = tool_keys_wanted(self.settings)
        for command in self.key_commands.values():
            keys = shortcuts.keys_of(self.settings, command.id)
            plain = [key for key in keys if shortcuts.is_plain(key)] if plain_wanted else []
            others = [key for key in keys if not shortcuts.is_plain(key)]
            if command.twin is None:  # it answers only on the document anyway
                command.action.setShortcuts([QKeySequence(key) for key in plain + others])
            else:
                command.action.setShortcuts([QKeySequence(key) for key in others])
                command.twin.setShortcuts([QKeySequence(key) for key in plain])
            self._say_key(command.id, plain + others)

    def _say_key(self, command_id: str, keys: list[str]) -> None:
        """The key of a function is said where its button is, so nobody has to
        learn a list."""
        action = self.feature_actions.get(command_id)
        if action is None:
            return
        self._said_keys[command_id] = keys
        tip = self._live_tips.get(command_id) or translate(
            self._feature_named(command_id).description
        )
        if command_id not in self.feature_handlers:
            tip = self.tr("{0} (todavía no disponible)").format(tip)
        elif keys:
            tip = self.tr("{0} ({1})").format(tip, key_hint(keys[0]))
        action.setToolTip(tip)

    def key_twins(self) -> list[QAction]:
        """The actions that answer plain keys on every document."""
        return [command.twin for command in self.key_commands.values() if command.twin]

    def use_tool_key(self, feature_id: str) -> None:
        """The key of a tool was pressed on the page: the same as its button,
        which is shown (the tools of Anotar come to sight)."""
        if self.documents and self._mode is not Mode.STUDY:
            self.set_mode(Mode.STUDY)
        self.feature_handlers[feature_id]()

    def use_favourite_key(self, index: int) -> None:
        if index >= len(self.favourites):
            return
        if self.documents and self._mode is not Mode.STUDY:
            self.set_mode(Mode.STUDY)
        self.use_favourite(index)

    def _mark_pending_features(self) -> None:
        """Functions that are not built yet look fainter and say so."""
        for feature in FEATURES:
            if feature.id in self.feature_handlers:
                continue
            action = self.feature_actions[feature.id]
            if icons.has_icon(feature.id):
                action.setIcon(icons.icon(feature.id, icons.PENDING))
            action.setToolTip(
                self.tr("{0} (todavía no disponible)").format(translate(feature.description))
            )
            button = self.mode_toolbars[feature.mode].widgetForAction(action)
            if button is not None:
                button.setProperty("pending", True)

    def _build_mode_bar(self) -> None:
        self.mode_tabs = QTabBar()
        self.mode_tabs.setObjectName("modeTabs")
        self.mode_tabs.setAccessibleName(self.tr("Modos de trabajo"))
        self.mode_tabs.setExpanding(False)
        self.mode_tabs.setDrawBase(False)
        self.mode_tabs.setMinimumHeight(BAR_BUTTON_HEIGHT)
        self.mode_tabs.setIconSize(QSize(20, 20))
        self.mode_tabs.setCursor(Qt.CursorShape.PointingHandCursor)
        for number, mode in enumerate(MODES, start=1):
            index = self.mode_tabs.addTab(
                icons.icon(f"mode_{mode.name.lower()}", icons.MUTED, chosen="on_accent"),
                translate(mode.value),
            )
            self.mode_tabs.setTabToolTip(
                index, self.tr("Modo {0} (Ctrl+{1})").format(translate(mode.value), number)
            )
        self.mode_tabs.currentChanged.connect(lambda index: self.set_mode(MODES[index]))

        # The menus (Archivo, Editar, Ver, Ayuda) live behind one button: a whole
        # row less above the document. Filled in _build_menus.
        self.menu_button = QToolButton()
        self.menu_button.setObjectName("menuButton")
        self.menu_button.setText(self.tr("&Menú"))
        self.menu_button.setIcon(icons.icon("menu"))
        self.menu_button.setIconSize(QSize(20, 20))
        self.menu_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_button.setToolTip(self.tr("Archivo, Editar, Ver, Herramientas y Ayuda (Alt+M)"))
        self.menu_button.setAccessibleName(self.tr("Menú del programa"))
        self.menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_button.setMinimumHeight(BAR_BUTTON_HEIGHT)

        # Always in view: typing here searches the document in front.
        self.search_box = QLineEdit()
        self.search_box.setObjectName("topSearch")
        self.search_box.setPlaceholderText(self.tr("Buscar en el documento…   Ctrl+F"))
        self.search_box.setAccessibleName(self.tr("Buscar en el documento"))
        self.search_box.setToolTip(
            self.tr(
                "Escribe una palabra o una frase. No hacen falta tildes ni mayúsculas. "
                "Intro: siguiente resultado."
            )
        )
        self.search_box.setClearButtonEnabled(True)
        self.search_box.addAction(
            icons.icon("search", icons.MUTED), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search_box.setMaximumWidth(TOP_SEARCH_WIDTH)
        self.search_box.setMinimumWidth(TOP_SEARCH_MIN_WIDTH)
        self.search_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.search_box.setMinimumHeight(BAR_BUTTON_HEIGHT)
        self.search_box.textEdited.connect(self._top_search_typed)
        self.search_box.returnPressed.connect(self._top_search_enter)
        self.search_box.installEventFilter(self)

        self.finder_button = QPushButton(self.tr("Funciones   Ctrl+K"))
        self.finder_button.setAccessibleName(self.tr("Buscar una función"))
        self.finder_button.setObjectName("finderButton")
        self.finder_button.setIcon(icons.icon("search", icons.MUTED))
        self.finder_button.setIconSize(QSize(18, 18))
        self.finder_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.finder_button.setToolTip(
            self.tr("Escribe lo que quieres hacer y te lleva a la función, esté donde esté")
        )
        self.finder_button.setMinimumHeight(BAR_BUTTON_HEIGHT)
        self.finder_button.clicked.connect(self.open_command_palette)

        self.help_button = QPushButton()
        self.help_button.setObjectName("finderButton")
        self.help_button.setIcon(icons.icon("help", icons.MUTED))
        self.help_button.setIconSize(QSize(18, 18))
        self.help_button.setAccessibleName(self.tr("Ayuda"))
        self.help_button.setToolTip(
            self.tr("Ayuda: qué hace el programa y cómo se usa cada función (F1)")
        )
        self.help_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.help_button.setMinimumSize(BAR_BUTTON_HEIGHT, BAR_BUTTON_HEIGHT)
        self.help_button.clicked.connect(lambda _checked=False: self.open_help())

        # Saving and undoing, at hand in every mode (audit V.18).
        self.quick_buttons: dict[str, QToolButton] = {}
        for feature_id in QUICK:
            button = QToolButton()
            button.setObjectName("quickButton")
            button.setDefaultAction(self.feature_actions[feature_id])
            button.setIconSize(QSize(20, 20))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumSize(BAR_BUTTON_HEIGHT, BAR_BUTTON_HEIGHT)
            self.quick_buttons[feature_id] = button

        bar = ModeBar(self.mode_tabs, self.search_box, self.finder_button)
        layout = bar.row
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(6)
        layout.addWidget(self.menu_button)
        quick = QHBoxLayout()
        quick.setSpacing(0)
        for button in self.quick_buttons.values():
            quick.addWidget(button)
        layout.addLayout(quick)
        layout.addWidget(self.mode_tabs)
        layout.addStretch(1)
        # The search box takes the free room first (up to its width), and gives
        # it back first when the window is narrow.
        layout.addWidget(self.search_box, 100)
        layout.addWidget(self.finder_button)
        layout.addWidget(self.help_button)

        holder = self.mode_bar = QToolBar(self.tr("Modos"))
        holder.setObjectName("modeBar")
        holder.setMovable(False)
        holder.setFloatable(False)
        holder.toggleViewAction().setEnabled(False)
        holder.addWidget(bar)
        bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, holder)
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)

    def _build_tool_bars(self) -> None:
        # The tools of every mode share one row that slides sideways when the
        # window is too narrow for them (instead of a hidden second row).
        holder = self.tools_bar
        holder.setObjectName("toolsBar")
        holder.setMovable(False)
        holder.setFloatable(False)
        holder.toggleViewAction().setEnabled(False)
        holder.addWidget(self.tool_strip)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, holder)
        for mode in MODES:
            toolbar = QToolBar(self.tr("Herramientas de {0}").format(translate(mode.value)))
            toolbar.setObjectName(f"tools_{mode.name.lower()}")
            toolbar.setMovable(False)
            toolbar.setFloatable(False)
            toolbar.toggleViewAction().setEnabled(False)
            toolbar.setProperty("tools", True)  # the style sheet looks for this
            toolbar.setIconSize(QSize(20, 20))
            self.tool_strip.add_tool_bar(toolbar)
            for item in self._bar_items(mode):
                if item in GROUP_STARTS and toolbar.actions():
                    toolbar.addSeparator()
                action = self.group_actions.get(item) or self.feature_actions[item]
                toolbar.addAction(action)
                button = toolbar.widgetForAction(action)
                button.setMinimumHeight(MIN_BUTTON_HEIGHT)
                if item in self.group_actions:
                    button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
                    button.setProperty("onlyMenu", True)
            self.mode_toolbars[mode] = toolbar
        self._build_group_menus()
        self._build_color_menus()
        self._build_sheet_menu()
        self._build_recognition_menu()
        self._build_rotate_menu()
        self._build_cover_menu()
        self._build_favourites_bar()
        self._free_buttons_with_menu()
        self.set_toolbar_icons_only(
            self.settings.get(TOOLBAR_SETTING) == TOOLBAR_ICONS, remember=False
        )

    def _bar_items(self, mode: Mode) -> list[str]:
        """What goes on the bar of ``mode``, in order: functions with a button
        of their own, and each group button where its last function was."""
        items: list[str] = []
        in_mode = [feature for feature in FEATURES if feature.mode is mode]
        for index, feature in enumerate(in_mode):
            if feature.toolbar:
                items.append(feature.id)
            elif feature.menu in GROUPS and not any(
                later.menu == feature.menu for later in in_mode[index + 1 :]
            ):
                items.append(feature.menu)
        hosts = {feature.menu for feature in FEATURES}
        # The menus of functions that have their button in another mode.
        items += [one.id for one in GROUPS.values() if one.mode is mode and one.id not in hosts]
        return items

    def _build_group_actions(self) -> None:
        """The buttons that only open a menu (task R.3h): «Más», «Convertir»."""
        self.group_actions: dict[str, QAction] = {}
        for group in GROUPS.values():
            action = QAction(translate(group.name), self)
            action.setObjectName(f"group_{group.id}")
            action.setToolTip(translate(group.description))
            action.setIcon(icons.icon(group.icon or group.id))
            menu = QMenu(self)
            menu.setObjectName(f"{group.id}Menu")
            menu.setToolTipsVisible(True)
            action.setMenu(menu)
            self.group_actions[group.id] = action

    def _build_group_menus(self) -> None:
        """Fill each menu: the functions that have no button of their own."""
        hosts: dict[str, QMenu] = {}
        for feature in FEATURES:
            if not feature.menu or feature.menu in STYLED_KINDS:
                continue  # (the menu of a marking tool is its colour menu)
            if feature.menu in self.group_actions:
                menu = self.group_actions[feature.menu].menu()
            else:
                if feature.menu not in hosts:
                    host = self._feature_named(feature.menu)
                    menu = QMenu(self)
                    menu.setObjectName(f"{host.id}Menu")
                    menu.setToolTipsVisible(True)
                    button = self.mode_toolbars[host.mode].widgetForAction(
                        self.feature_actions[host.id]
                    )
                    button.setMenu(menu)
                    button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
                    button.setProperty("withMenu", True)
                    hosts[feature.menu] = menu
                menu = hosts[feature.menu]
            if feature.id in GROUP_STARTS and not menu.isEmpty():
                menu.addSeparator()
            menu.addAction(self.feature_actions[feature.id])
        for feature_id, group in ALSO_IN_MENU.items():
            self.group_actions[group].menu().addAction(self.feature_actions[feature_id])

    def _menu_of(self, action: QAction, mode: Mode, menu: QMenu) -> None:
        """Give ``menu`` to the button of ``action``: in the arrow next to it,
        or, when it is in the menu of another button, as a menu inside it."""
        button = self.mode_toolbars[mode].widgetForAction(action)
        if button is None:
            action.setMenu(menu)
            return
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        button.setProperty("withMenu", True)

    def _build_color_menus(self) -> None:
        """Each marker carries, in the arrow next to it, its colour and opacity;
        the notes their colour; the text its colour, font and size; the pen
        and the shapes their colour, thickness and opacity."""
        self.marker_styles = MarkerStyles.from_setting(self.settings.get(MARKERS_SETTING))
        self.color_menus: dict[str, ColorMenu] = {}
        self.favourite_actions: dict[str, QAction] = {}
        toolbar = self.mode_toolbars[Mode.STUDY]
        for kind in STYLED_KINDS:
            action = self.feature_actions[kind]
            name = translate(self._feature_named(kind).name)
            menu = ColorMenu(name, self, with_opacity=kind in SEE_THROUGH_KINDS)
            if kind == TEXT_BOX:
                self._add_text_choices(menu)
            if kind == SHAPE_TOOL:
                self._add_shape_choices(menu)
            if kind in LINE_KINDS:
                self._add_width_choices(menu, kind)
            # The tools that are this one done another way go first.
            first = menu.actions()[0]
            others = [feature.id for feature in FEATURES if feature.menu == kind]
            for feature_id in others:
                menu.insertAction(first, self.feature_actions[feature_id])
            if others:
                menu.insertSeparator(first)
            menu.addSeparator()
            keep = menu.addAction(self.tr("Guardar en favoritas"))
            keep.setToolTip(
                self.tr("Deja esta herramienta, tal como está ahora, en la barra de favoritas")
            )
            keep.triggered.connect(lambda _checked=False, k=kind: self.add_favourite(k))
            self.favourite_actions[kind] = keep
            menu.color_chosen.connect(lambda color, k=kind: self.set_marker_color(k, color))
            menu.opacity_chosen.connect(lambda value, k=kind: self.set_marker_opacity(k, value))
            self.color_menus[kind] = menu
            button = toolbar.widgetForAction(action)
            button.setMenu(menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
            button.setProperty("withMenu", True)  # the style sheet makes room for the arrow
        self._show_marker_styles()

    def _build_sheet_menu(self) -> None:
        """Insertar hoja puts the kind of sheet chosen last; the arrow next to
        it offers the three."""
        menu = QMenu(self)
        menu.setObjectName("sheetMenu")
        self.sheet_actions: dict[str, QAction] = {}
        group = QActionGroup(menu)
        for kind, name, tip in (
            (sheets.PLAIN, self.tr("En blanco"), self.tr("Una hoja lisa")),
            (sheets.RULED, self.tr("De rayas"), self.tr("Con renglones, como un cuaderno")),
            (sheets.SQUARED, self.tr("Cuadriculada"), self.tr("Cuadrícula de 5 mm, para esquemas")),
        ):
            action = menu.addAction(name)
            action.setToolTip(tip)
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, k=kind: self.insert_sheet(k))
            group.addAction(action)
            self.sheet_actions[kind] = action
        menu.setToolTipsVisible(True)
        self.sheet_actions[self.sheet_kind].setChecked(True)
        self._menu_of(self.feature_actions["insert_sheet"], Mode.STUDY, menu)

    def _build_recognition_menu(self) -> None:
        """Reconocer texto reads the pages without text; the arrow next to it
        also offers to recognise again pages that already have it."""
        menu = QMenu(self)
        menu.setObjectName("recognitionMenu")
        new = menu.addAction(self.tr("Reconocer las páginas escaneadas sin texto"))
        new.triggered.connect(lambda _checked=False: self.recognize_text())
        menu.addAction(self.feature_actions["ocr_again"])
        menu.setToolTipsVisible(True)
        self._menu_of(self.feature_actions["ocr"], Mode.STUDY, menu)

    def _build_rotate_menu(self) -> None:
        """Rotar turns to the right; the arrow next to it offers the other ways."""
        menu = QMenu(self)
        menu.setObjectName("rotateMenu")
        for name, by in (
            (self.tr("Girar a la derecha"), 90),
            (self.tr("Girar a la izquierda"), -90),
            (self.tr("Girar 180°"), 180),
        ):
            menu.addAction(name).triggered.connect(
                lambda _checked=False, b=by: self.rotate_pages(b)
            )
        menu.addSeparator()
        menu.addAction(self.tr("Girar todas las páginas a la derecha")).triggered.connect(
            lambda _checked=False: self.rotate_pages(90, every=True)
        )
        menu.addAction(
            self.tr("Girar otras páginas (un tramo, pares, impares)…")
        ).triggered.connect(lambda _checked=False: self.rotate_some_pages())
        button = self.mode_toolbars[Mode.ORGANIZE].widgetForAction(self.feature_actions["rotate"])
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        button.setProperty("withMenu", True)

    def _build_cover_menu(self) -> None:
        """Tapar datos takes the box in hand; the arrow offers the other ways."""
        menu = QMenu(self)
        menu.setObjectName("coverMenu")
        menu.addAction(self.tr("Tapar una zona (arrastrando)")).triggered.connect(
            lambda _checked=False: self.cover_data(area=True)
        )
        menu.addAction(self.tr("Tapar el texto seleccionado")).triggered.connect(
            lambda _checked=False: self.cover_data(selection=True)
        )
        menu.addAction(self.feature_actions["find_data"])
        menu.setToolTipsVisible(True)
        action = self.feature_actions["redact"]
        button = self.mode_toolbars[Mode.ORGANIZE].widgetForAction(action)
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        button.setProperty("withMenu", True)

    def _cover_warned(self) -> bool:
        """The first time in each document, «Tapar datos» says what it does."""
        page = self.current_document
        if getattr(page, "cover_warned", False) or not self.settings.get(
            COVER_WARNING_SETTING, True
        ):
            return True
        if self.cover_warning_answer is not None:
            go_on = self.cover_warning_answer
        else:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle(self.tr("Tapar datos"))
            box.setText(
                self.tr(
                    "Lo que tapes se borra de verdad: el texto, la parte de las imágenes "
                    "y lo dibujado debajo, y también las notas y los enlaces que lo toquen. "
                    "Nadie podrá copiarlo ni encontrarlo."
                )
            )
            box.setInformativeText(
                self.tr(
                    "Mientras el documento esté abierto, Deshacer (Ctrl+Z) lo recupera. "
                    "Si lo guardas y lo cierras, ya no. Para no perder el original, usa "
                    "Guardar como."
                )
            )
            again = QCheckBox(self.tr("No volver a avisar"))
            box.setCheckBox(again)
            go = box.addButton(self.tr("Entendido"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(self.tr("Cancelar"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(go)
            box.exec()
            go_on = box.clickedButton() is go
            if go_on and again.isChecked():
                self.settings.set(COVER_WARNING_SETTING, False)
        if go_on:
            page.cover_warned = True
        return go_on

    def cover_data(self, area: bool = False, selection: bool = False) -> bool:
        """«Tapar datos»: with text selected, it is covered; without, the box
        is taken in hand (drag on the page to cover; Esc or the button again
        to leave it)."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if selection or (view.has_selection and not area):
            if not view.has_selection:
                self.statusBar().showMessage(
                    self.tr("Selecciona primero el texto que quieres tapar."), STATUS_MESSAGE_MS
                )
                return False
            if not self._cover_warned() or not view.cover_selection():
                return False
            self.statusBar().showMessage(
                self.tr("Texto tapado. Deshacer (Ctrl+Z) lo recupera."), STATUS_MESSAGE_MS
            )
            return True
        if view.markup_tool == REDACT_TOOL and not area:
            view.set_markup_tool("")
            self._refresh_edit_actions()
            return False
        if not self._cover_warned():
            self._refresh_edit_actions()
            return False
        view.clear_selection()
        view.set_markup_tool(REDACT_TOOL)
        self.statusBar().showMessage(
            self.tr("Arrastra sobre lo que quieras tapar (Esc: dejarlo)."), STATUS_MESSAGE_MS
        )
        self._refresh_edit_actions()
        return True

    def show_data_panel(self) -> bool:
        """«Buscar y tapar datos»: the panel that finds the personal data of
        the document, to look at them and cover the ticked ones."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        panel = self.current_document.data_panel
        hidden = self.settings.get(DATA_KINDS_SETTING, [])
        panel.off_kinds = set(hidden) if isinstance(hidden, list) else set()
        self.search_box.clear()
        self.current_document.show_data_panel()
        return True

    def _cover_data_found(self, page: DocumentPage, areas: list) -> None:
        """«Tapar lo marcado», in the panel of that document."""
        if self._cover_warned() and page.view.cover_areas(areas):
            page.data_panel.covering()

    def edit_text(self, leave: bool = True) -> bool:
        """«Editar texto»: the paragraphs of the document get a frame; a click
        writes in one and a drag moves it. With words selected, their
        paragraph is opened at once. The button again leaves it (``leave``)."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        place = view.selected_place()
        if view.markup_tool == PARAGRAPH_TOOL and leave and place is None:
            view.set_markup_tool("")
            self._refresh_edit_actions()
            return False
        view.set_annotations_shown(True)
        view.set_markup_tool(PARAGRAPH_TOOL)
        self.statusBar().showMessage(
            self.tr(
                "Haz clic en un párrafo para escribir en él, o arrástralo para moverlo "
                "(Esc: dejarlo)."
            ),
            STATUS_MESSAGE_MS * 2,
        )
        self._refresh_edit_actions()
        if place is not None:
            view.paragraph_tool.open_words(*place, missing=self._correct_words)
        return True

    def _correct_words(self) -> None:
        """Slanted text: the words selected are changed in a window."""
        view = self.pdf_view
        if view.selected_line() is None:  # (all the page, for one): the tool stays in hand
            page = view.selected_place()[0] if view.has_selection else view.current_page
            view.clear_selection()
            if not view.paragraph_tool.of(page):
                self._no_paragraph_here(view.paragraph_tool.why_none(page))
            return
        view.set_markup_tool("")
        self._refresh_edit_actions()
        self.correct_text()

    def _scan_is_read(self) -> None:
        self.statusBar().showMessage(
            self.tr(
                "Texto leído. Lo que cambies se escribe en la propia foto, con una letra como "
                "la suya."
            ),
            STATUS_MESSAGE_MS * 2,
        )

    def _no_paragraph_here(self, why: str) -> None:
        """A click with «Editar texto» on a page without text to write in."""
        if why == UNREAD:
            self.statusBar().showMessage(
                self.tr(
                    "Esta página es una foto (escaneada): leyendo su texto para poder "
                    "cambiarlo. Tarda unos segundos…"
                )
            )
            return
        if why == text_edit.SCANNED:
            message = self.tr(
                "Esta página es una foto (escaneada) y no se ha podido leer su texto. Puedes "
                "tapar lo que sobra y escribir encima."
            )
        elif why == LYING:
            message = self.tr(
                "Esta página es una foto y está tumbada o del revés: gírala primero (en "
                "Organizar) y podrás cambiar su texto."
            )
        elif why == text_edit.NOT_LEVEL:
            message = self.tr(
                "Ese texto está inclinado: no se puede editar. Puedes taparlo y escribir encima."
            )
        elif why == ELSEWHERE:
            message = self.tr("Ahí no hay texto. Doble clic para escribir algo nuevo.")
        else:
            message = self.tr(
                "En esta página no hay texto que editar. Doble clic para escribir algo nuevo."
            )
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS * 2)

    def correct_text(self, new: str | None = None) -> bool:
        """Write something else in place of the words selected (in one line),
        with the document's own font: the way of «Editar texto» for text that
        is turned or slanted."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if not view.has_selection:
            self.statusBar().showMessage(
                self.tr(
                    "Selecciona primero la palabra o la frase que quieres cambiar "
                    "(doble clic elige una palabra)."
                ),
                STATUS_MESSAGE_MS,
            )
            return False
        chosen = view.selected_line()
        if chosen is None:
            self.statusBar().showMessage(
                self.tr("Elige texto de una sola línea: se corrige línea a línea."),
                STATUS_MESSAGE_MS,
            )
            return False
        page, boxes, old = chosen
        if new is None:
            new = self.correct_text_answer
        if new is None:
            new, ok = self._ask_correction(old)
            if not ok:
                return False
        new = " ".join(new.split())
        if new == " ".join(old.split()):
            return False
        if not view.correct_text(page, boxes, old, new):
            return False
        self.statusBar().showMessage(self.tr("Cambiando el texto…"), STATUS_MESSAGE_MS)
        return True

    def _ask_correction(self, old: str) -> tuple[str, bool]:
        document = self.current_document
        label = self.tr(
            "Escribe cómo debe decir. Se escribe con la misma letra del documento y el "
            "resto de la línea se ajusta solo."
        )
        if document is not None and save_checks.is_signed(document.path, document.password):
            label += "\n\n" + self.tr(
                "Este documento está firmado con certificado: al guardar el cambio, la "
                "firma dejará de valer."
            )
        dialog = QInputDialog(self)
        dialog.setWindowTitle(self.tr("Editar texto"))
        dialog.setLabelText(label)
        dialog.setTextValue(old)
        typed = dialog.findChild(QLineEdit)
        if typed is not None:
            spell_marks.attach(typed)
        dialog.setOkButtonText(self.tr("Cambiar"))
        dialog.setCancelButtonText(self.tr("Cancelar"))
        dialog.resize(max(dialog.width(), 520), dialog.height())
        ok = bool(dialog.exec())
        return dialog.textValue(), ok

    def _text_corrected(self, order) -> None:
        look = order.look
        if isinstance(order, EditParagraph) and not order.text:
            message = self.tr("Párrafo quitado. Deshacer (Ctrl+Z) lo devuelve.")
        elif isinstance(order, EditParagraph) and order.only_moves:
            message = self.tr("Párrafo movido. Deshacer (Ctrl+Z) lo devuelve a su sitio.")
        elif isinstance(order, ReplaceText):
            message = self.search_panel.what_was_done(order).replace("\n", " ")
            message += " " + self.tr("Deshacer (Ctrl+Z) lo devuelve.")
        elif look:
            message = self.tr(
                "Texto cambiado. Alguna letra no está en la fuente del documento y se ha "
                "escrito con {0}. Deshacer (Ctrl+Z) lo devuelve."
            ).format(look)
        else:
            message = self.tr("Texto cambiado. Deshacer (Ctrl+Z) lo devuelve.")
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS * 2)

    # ---- organising pages --------------------------------------------------

    def _pages_picked(self) -> list[int]:
        """The pages picked in the miniatures, if they are in sight."""
        if self.side_dock.isVisible() and self.side_panel.tab is Tab.THUMBNAILS:
            return self.side_panel.thumbnails.picked_pages()
        return []

    def _pages_to_organize(self) -> list[int]:
        """The pages picked in the miniatures if they are in sight; if not,
        the page being read."""
        picked = self._pages_picked()
        if picked:
            return picked
        page = self.pdf_view.current_page
        return [page] if 0 <= page < self.pdf_view.page_count else []

    def organize_pages(self) -> None:
        """Ordenar páginas: the miniatures, ready to drag."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return
        self.show_side_panel(Tab.THUMBNAILS)
        self.current_document.widen_side_panel(self.side_panel.thumbnails.width_for_all())
        self.side_panel.thumbnails.setFocus()
        self.statusBar().showMessage(
            self.tr(
                "Arrastra las miniaturas para cambiar el orden (Ctrl o Mayús para coger "
                "varias). También puedes soltar aquí otros PDF. Clic derecho para más."
            ),
            STATUS_MESSAGE_MS * 2,
        )

    def rotate_some_pages(self) -> bool:
        """«Girar otras páginas»: a range, or only the odd or the even ones."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        dialog = RotateDialog(
            self,
            self.pdf_view.page_count,
            max(0, self.pdf_view.current_page),
            self._pages_picked(),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        return self.rotate_pages(dialog.by, pages=dialog.pages)

    def rotate_pages(self, by: int, every: bool = False, pages: list[int] | None = None) -> bool:
        """Turn the pages picked (or the one being read) ``by`` degrees."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if pages is None:
            pages = list(range(self.pdf_view.page_count)) if every else self._pages_to_organize()
        if not self.pdf_view.rotate_pages(pages, by):
            return False
        if self.side_dock.isVisible():
            self.side_panel.thumbnails._picked_after = [] if every else pages
        self.statusBar().showMessage(
            (
                self.tr("{0} girada. Deshacer (Ctrl+Z) la deja como estaba.")
                if len(pages) == 1
                else self.tr("{0} giradas. Deshacer (Ctrl+Z) las deja como estaban.")
            ).format(self.tr("Todas las páginas") if every else pages_text(pages, self.tr)),
            STATUS_MESSAGE_MS,
        )
        return True

    def delete_pages(self, pages: list[int] | None = None) -> bool:
        """Take away the pages picked (or the one being read), asking first."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        asked = pages is not None  # which ones is known: only whether is asked
        if pages is None and self.show_problem_dialogs and self.pdf_view.page_count > 1:
            dialog = DeletePagesDialog(
                self,
                self.pdf_view.page_count,
                max(0, self.pdf_view.current_page),
                self._pages_picked(),
            )
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return False
                pages, sure = sorted(dialog.pages), True
            finally:
                dialog.deleteLater()
        else:
            pages, sure = (sorted(pages) if asked else self._pages_to_organize()), False
        if not pages:
            return False
        if len(pages) >= self.pdf_view.page_count:
            self.statusBar().showMessage(
                self.tr("No se pueden eliminar todas las páginas: el documento se quedaría vacío."),
                STATUS_MESSAGE_MS,
            )
            return False
        if not sure and not self.ask_delete_pages(pages):
            return False
        if not self.pdf_view.delete_pages(pages):
            return False
        self.statusBar().showMessage(
            (
                self.tr("{0} eliminada. Deshacer (Ctrl+Z) la recupera.")
                if len(pages) == 1
                else self.tr("{0} eliminadas. Deshacer (Ctrl+Z) las recupera.")
            ).format(pages_text(pages, self.tr)),
            STATUS_MESSAGE_MS,
        )
        return True

    def _document_title(self) -> str:
        path = self.pdf_view.document_path
        return path.name if path is not None else ""

    def _ask_delete_pages(self, pages: list[int]) -> bool:
        if not self.show_problem_dialogs:
            return True
        answer = QMessageBox.question(
            self,
            self.tr("Eliminar páginas"),
            self.tr(
                "¿Eliminar de «{1}» {0}?\n\nEl archivo no cambia hasta que guardes, y "
                "Deshacer (Ctrl+Z) lo deja como estaba, incluso después de guardar."
            ).format(
                (self.tr("la {0}") if len(pages) == 1 else self.tr("las {0}")).format(
                    pages_text(pages, self.tr).lower()
                ),
                self._document_title(),
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Yes,
        )
        return answer == QMessageBox.StandardButton.Yes

    # ---- joining, cutting and taking pages out ------------------------------

    def _with_saved_file(self, page: DocumentPage, title: str, then) -> bool:
        """Whether the file of ``page`` has everything now. If it has changes
        not saved, offers to save them first and runs ``then`` once saved."""
        view = page.view
        view.finish_writing()
        if view.saving:
            return False
        if not view.unsaved:
            return True
        if self.save_first_answer is not None:
            wanted = self.save_first_answer
        else:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(title)
            box.setText(
                self.tr(
                    "«{0}» tiene cambios sin guardar. Para que entren, primero se guardan."
                ).format(page.title)
            )
            go = box.addButton(self.tr("Guardar y seguir"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(self.tr("Cancelar"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(go)
            box.exec()
            wanted = box.clickedButton() is go
        if not wanted:
            return False
        self._then_when_saved = (page, then)
        if not self.save_document(page):
            self._then_when_saved = None
        return False

    def _go_on_after_saving(self, page: DocumentPage, worked: bool) -> None:
        if self._then_when_saved is None or self._then_when_saved[0] is not page:
            return
        then = self._then_when_saved[1]
        self._then_when_saved = None
        if worked and page is self.current_document:
            QTimer.singleShot(0, then)

    def _source_of(self, page: DocumentPage) -> combine.Source:
        document = page.view._document
        password = document.password if document is not None else None
        return combine.Source(page.path, password, page.view.layers_seen())

    def _organize_target(self, suggested: Path, title: str) -> Path | None:
        """Where a new document goes: asked, with a proposal."""
        if self.organize_target_answer is not None:
            chosen = self.organize_target_answer(suggested)
        else:
            chosen, _filter = QFileDialog.getSaveFileName(
                self, title, str(suggested), self.tr("Documentos PDF (*.pdf)")
            )
        if not chosen:
            return None
        target = Path(chosen).absolute()
        if target.suffix.lower() != ".pdf":
            target = target.with_name(target.name + ".pdf")
        return target

    def _combine_failed(self, error: Exception, what: str) -> None:
        if isinstance(error, combine.OverASource):
            self._show_problem(
                self.tr("No se ha podido terminar"),
                self.tr(
                    "El documento nuevo no puede ocupar el lugar de uno de los que se usan "
                    "para hacerlo. Elige otro nombre. No se ha cambiado nada."
                ),
            )
            return
        self.reporter.log.record(type(error), error, error.__traceback__, what)
        self._show_problem(
            self.tr("No se ha podido terminar"),
            self.tr(
                "Algún documento está dañado o no se puede leer, o no se puede escribir en "
                "esa carpeta. No se ha cambiado nada."
            ),
        )

    def merge_documents(self) -> bool:
        """«Unir»: several documents into a new one, which is opened."""
        opened = [
            (page.converted_from or page.path, page.view.modified)
            for page in self.documents
            if page.path and (page.converted_from is None or page.converted_from.exists())
        ]
        chosen_pages: list[list[int] | None] | None = None
        if self.merge_answer is not None:
            paths = list(self.merge_answer)
        else:
            page = self.current_document
            current = (page.converted_from or page.path) if self.pdf_view.page_count else None
            there = current is not None and current in [path for path, _modified in opened]
            dialog = MergeDialog(self, opened, [current] if there else [])
            if dialog.exec() != MergeDialog.DialogCode.Accepted:
                return False
            paths, chosen_pages = dialog.paths, dialog.pages
        if len(paths) < 2:
            return False
        target = self._organize_target(
            free_name_beside(paths[0], self.tr("Unido")), self.tr("Guardar el documento unido como")
        )
        if target is None:
            return False
        passwords = {
            page.path: self._source_of(page).password for page in self.documents if page.path
        }
        files = self._as_pdfs(paths)
        if files is None:
            return False
        sources = [combine.Source(path, passwords.get(path)) for path in files]
        while True:
            asked = {
                "sources": [
                    [str(source.path), source.password, pages]
                    for source, pages in zip(
                        sources, chosen_pages or [None] * len(sources), strict=True
                    )
                ],
                "titles": [path.stem for path in paths],
            }
            answer = self._make_documents(
                file_work.MERGE, sources, target, asked, self.tr("Unir"), self.tr("Uniendo…")
            )
            if answer is None:
                return False
            if answer[0] != "needs_password":
                break
            locked = Path(answer[1])
            unlocked = self.ask_password(locked)
            if unlocked is None:
                return False
            sources = [
                combine.Source(source.path, unlocked.password) if source.path == locked else source
                for source in sources
            ]
        if answer[0] != "merged":
            self._work_failed(answer, "unir")
            return False
        self.open_document(target)
        message = self.tr("{0} documentos unidos en «{1}» ({2} páginas).").format(
            len(paths), target.name, answer[1]
        )
        message = f"{message} {self._limits_note(sources)}".strip()
        if any(source.password for source in sources):
            message += " " + self.tr(
                "Se abre sin contraseña: para ponérsela, usa «Contraseña» (en Más)."
            )
            self._tell_unlocked(message)
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)
        return True

    def _limits_note(self, sources: list[combine.Source]) -> str:
        """That the new documents ask for the same as the ones they come from,
        when their author does not let something be done with them."""
        if not any(map(combine.has_limits, sources)):
            return ""
        return self.tr(
            "Se conservan las restricciones del original: otros programas pueden no dejar "
            "imprimir, copiar o cambiar."
        )

    def _tell_unlocked(self, message: str) -> None:
        """A document made from one with a password does not ask for it: said
        where it is seen, with the way to give it one."""
        if not self.show_problem_dialogs:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(self.tr("Sin contraseña"))
        box.setText(message)
        put = box.addButton(self.tr("Poner contraseña…"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(self.tr("Cerrar"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is put:
            self.change_password()

    def _make_documents(
        self,
        what: str,
        sources: list[combine.Source],
        target: Path,
        asked: dict,
        title: str,
        label: str,
    ) -> tuple | None:
        """Join, cut or take pages out. A light work is done here at once; a
        heavy one, in a process of its own, with a window that can stop it.
        The answer is that of ``file_work.run`` (None: it was cancelled)."""
        extra = json.dumps(asked)
        first = sources[0]
        weight = sum(source.path.stat().st_size for source in sources if source.path.exists())
        if weight <= LIGHT_WORK_BYTES:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                return file_work.run(
                    what, str(first.path), first.password, str(target), extra, None, first.layers
                )
            finally:
                QApplication.restoreOverrideCursor()
        if self._file_work is not None and not self._file_work.finished:
            return None
        self._file_work = file_work.FileWork(
            what, first.path, first.password, target, extra, first.layers
        )
        return self._wait_for(self._file_work, title, label)

    def _work_failed(self, answer: tuple, what: str) -> None:
        if answer[0] == "over_a_source":
            error: Exception = combine.OverASource("the target is one of the documents used")
        else:
            error = combine.CombineError(str(answer[-1]))
        self._combine_failed(error, what)

    def _as_pdfs(self, paths: list[Path]) -> list[Path] | None:
        """The same documents as PDF files: the ones that are not PDF (Word,
        photos…) are written as one in the temporary folder. None: one of
        them cannot be read (the user has been told)."""
        files = []
        for path in paths:
            kind = other_formats.kind_of(path)
            if kind in (other_formats.PDF, other_formats.UNKNOWN):
                files.append(path)  # what is not a document is told when joining
                continue
            made = other_formats.converted_path(path)
            if not made.exists():  # (it does if it is open in a tab)
                self.statusBar().showMessage(self.tr("Convirtiendo «{0}»…").format(path.name))
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                try:
                    self._convert_waiting(path, made, kind)
                except other_formats.ConvertError as error:
                    self.reporter.log.record(type(error), error, None, f"unir {kind}")
                    self._show_problem(
                        self.tr("No se ha podido terminar"),
                        self.tr(
                            "«{0}» no se puede leer: está dañado o incompleto, o protegido con "
                            "contraseña. Quítalo de la lista o arréglalo. No se ha cambiado nada."
                        ).format(path.name),
                    )
                    return None
                finally:
                    QApplication.restoreOverrideCursor()
            files.append(made)
        return files

    def new_document(self, kind: str | None = None) -> bool:
        """«Nuevo PDF en blanco»: a document with one empty sheet, in a tab. It
        gets its name and its place when it is saved."""
        if kind is None:
            kind = self.new_document_answer or self._ask_sheet_kind()
        if kind not in sheets.SHEETS:
            return False
        documents = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
            or Path.home()
        )
        wanted = documents / (self.tr("Documento nuevo") + ".pdf")
        taken = {page.converted_from for page in self.documents}
        name, number = wanted, 2
        while name.exists() or name in taken:
            name = wanted.with_name(f"{wanted.stem} ({number}).pdf")
            number += 1
        letter = QLocale.system().measurementSystem() == QLocale.MeasurementSystem.ImperialUSSystem
        try:
            target = other_formats.new_document_path(name.name)
            sheets.new_document(target, kind, (612.0, 792.0) if letter else (595.0, 842.0))
        except Exception as error:  # no room or no temporary folder
            self._combine_failed(error, "nuevo")
            return False
        if not self.open_document(target, remember=False):
            return False
        page = self.current_document
        page.converted_from = name  # where «Guardar» proposes to put it
        index = self.documents.index(page)
        self.document_tabs.setTabText(index, self._tab_title(page))
        self.document_tabs.setTabToolTip(
            index, self.tr("Documento nuevo, sin guardar. Al guardar eliges el nombre.")
        )
        self.set_mode(Mode.STUDY)
        self.statusBar().showMessage(
            self.tr(
                "Documento nuevo. Escribe, dibuja o pon imágenes; con «Insertar hoja» añades "
                "más. Al guardar (Ctrl+S) eliges el nombre."
            ),
            STATUS_MESSAGE_MS * 2,
        )
        return True

    def _ask_sheet_kind(self) -> str | None:
        """Which sheet a new document starts with: a small menu under the mouse."""
        menu = QMenu(self)
        for kind, action in self.sheet_actions.items():
            choice = menu.addAction(action.text())
            choice.setData(kind)
        chosen = menu.exec(QCursor.pos())
        menu.deleteLater()
        return chosen.data() if chosen is not None else None

    def split_document(self) -> bool:
        """«Dividir»: the document in front, cut into several new ones."""
        page = self.current_document
        if self.pdf_view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if self.pdf_view.page_count < 2:
            self.statusBar().showMessage(
                self.tr("Un documento de una sola página no se puede dividir."), STATUS_MESSAGE_MS
            )
            return False
        if not self._with_saved_file(page, self.tr("Dividir"), self.split_document):
            return False
        source = self._source_of(page)
        try:
            sections = combine.outline_parts(source.path, source.password)
        except combine.CombineError:
            sections = []
        if self.split_answer is not None and not callable(self.split_answer):
            parts, titles, folder = self.split_answer
            keep_password = True
        else:
            remembered = self.settings.get(SPLIT_SIZE_SETTING)
            dialog = SplitDialog(
                self,
                page.path.name,
                self.pdf_view.page_count,
                page.path.parent,
                sections,
                weight=page.path.stat().st_size,
                megabytes=remembered if isinstance(remembered, (int, float)) else DEFAULT_PART_MB,
                has_password=bool(source.password),
            )
            if self.split_answer is not None:
                go_on = self.split_answer(dialog)
            else:
                go_on = dialog.exec() == SplitDialog.DialogCode.Accepted
            parts, titles, folder, limit = dialog.parts, dialog.titles, dialog.folder, dialog.limit
            megabytes, keep_password = dialog.megabytes_box.value(), dialog.keep_password
            dialog.deleteLater()
            if not go_on:
                return False
            if limit is not None:
                self.settings.set(SPLIT_SIZE_SETTING, megabytes)
                return self._split_by_size(source, limit, Path(folder), keep_password)
        if not parts:
            return False
        asked = {
            "parts": parts,
            "names": combine.part_names(page.path.stem, len(parts), titles),
            "password": source.password if keep_password else None,
        }
        answer = self._make_documents(
            file_work.SPLIT,
            [source],
            Path(folder),
            asked,
            self.tr("Dividir"),
            self.tr("Dividiendo…"),
        )
        if answer is None:
            return False
        if answer[0] != "files":
            self._work_failed(answer, "dividir")
            return False
        self._tell_split(list(answer[1]), Path(folder), note=self._limits_note([source]))
        return True

    def _split_by_size(
        self, source: combine.Source, limit: int, folder: Path, keep_password: bool = True
    ) -> bool:
        """Cut in parts of ``limit`` bytes at most, in a process of its own,
        with a window that counts the pages and can stop it."""
        if self._file_work is not None and not self._file_work.finished:
            return False
        work = file_work.FileWork(
            file_work.SPLIT_SIZE,
            source.path,
            source.password,
            folder,
            f"{limit} same" if keep_password else str(limit),
            source.layers,
        )
        self._file_work = work
        progress = QProgressDialog(self.tr("Dividiendo…"), self.tr("Cancelar"), 0, 0, self)
        progress.setWindowTitle(self.tr("Dividir"))
        progress.setMinimumDuration(400)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        answer = work.answer()
        while answer is None and not progress.wasCanceled():
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
            time.sleep(0.02)
            answer = work.answer()
            if work.progress is not None:
                done, count = work.progress
                progress.setMaximum(count)
                progress.setValue(min(done, count - 1))  # at the end it would close itself
        work.stop()
        progress.close()
        progress.deleteLater()
        if answer is None:
            self.last_file_work = ("cancelled",)
            self.statusBar().showMessage(
                self.tr("Cancelado: no se ha dividido."), STATUS_MESSAGE_MS
            )
            return False
        self.last_file_work = answer
        if answer[0] != "split":
            self._combine_failed(
                combine.CombineError(answer[-1] if answer[0] == "failed" else "needs password"),
                "dividir",
            )
            return False
        parts = answer[1]
        more = ""
        if parts.too_big:
            numbers = ", ".join(str(number + 1) for number in parts.too_big[:20])
            if len(parts.too_big) > 20:
                numbers += "…"
            limit_text = split_size.megabytes_text(limit)
            more = (
                self.tr(
                    "La página {0} pasa de {1} ella sola: va en un documento aparte. «Comprimir», "
                    "con el nivel «Fuerte», puede hacer que quepa."
                ).format(numbers, limit_text)
                if len(parts.too_big) == 1
                else self.tr(
                    "Las páginas {0} pasan de {1} cada una: van en documentos aparte. "
                    "«Comprimir», con el nivel «Fuerte», puede hacer que quepan."
                ).format(numbers, limit_text)
            )
        self._tell_split(list(parts.files), folder, more, self._limits_note([source]))
        return True

    def _tell_split(self, made: list[Path], folder: Path, more: str = "", note: str = "") -> None:
        """Say how «Dividir» went, with a way to the folder. ``more`` is a
        problem to look at; ``note``, only something to know."""
        message = (
            self.tr("Ha salido 1 documento, en «{0}».").format(folder.name)
            if len(made) == 1
            else self.tr("Dividido en {0} documentos, en «{1}».").format(len(made), folder.name)
        )
        said = " ".join(filter(None, (more, note)))
        self.statusBar().showMessage(f"{message} {said}".strip(), STATUS_MESSAGE_MS * 2)
        if self.show_problem_dialogs:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning if more else QMessageBox.Icon.Information)
            box.setWindowTitle(self.tr("Dividir"))
            box.setText(
                self.tr("Se ha creado 1 documento en {0}: «{1}».").format(folder, made[0].name)
                if len(made) == 1
                else self.tr("Se han creado {0} documentos en {1}, empezando por «{2}».").format(
                    len(made), folder, made[0].name
                )
            )
            box.setInformativeText(said)
            show = box.addButton(self.tr("Abrir la carpeta"), QMessageBox.ButtonRole.ActionRole)
            box.addButton(self.tr("Cerrar"), QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is show:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def resize_pages(self) -> bool:
        """«Cambiar el tamaño de las páginas»: every page (or this one) to one
        paper, content scaled and centred. Deshacer puts them back."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        answer = self.resize_answer
        if answer is None:
            dialog = ResizeDialog(
                self, view.page_count, max(0, view.current_page), self._pages_picked()
            )
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return False
                answer = (dialog.size, dialog.pages)
            finally:
                dialog.deleteLater()
        size, pages = answer
        slack = 3.0

        def fits(page: int) -> bool:
            shown = view.page_sizes()[page]
            width, height = sorted((shown.width, shown.height))
            return abs(width - min(size)) <= slack and abs(height - max(size)) <= slack

        pages = [page for page in pages if not fits(page)]
        if not pages:
            self.statusBar().showMessage(
                self.tr("Las páginas ya tienen ese tamaño."), STATUS_MESSAGE_MS
            )
            return False
        if not view.resize_pages(pages, size):
            return False
        self.statusBar().showMessage(
            self.tr("Tamaño cambiado en {0}. Deshacer (Ctrl+Z) lo deja como estaba.").format(
                self.tr("1 página")
                if len(pages) == 1
                else self.tr("{0} páginas").format(len(pages))
            ),
            STATUS_MESSAGE_MS,
        )
        return True

    def duplicate_pages(self, pages: list[int] | None = None) -> bool:
        """«Duplicar páginas»: a copy of the pages picked (or the one being
        read) right after them. Deshacer takes it away."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        pages = self._pages_to_organize() if pages is None else sorted(pages)
        if not pages or not self.pdf_view.duplicate_pages(pages):
            return False
        if self.side_dock.isVisible():
            count = len(pages)
            self.side_panel.thumbnails._picked_after = list(
                range(pages[-1] + 1, pages[-1] + 1 + count)
            )
        self.statusBar().showMessage(
            (
                self.tr("{0} duplicada. Deshacer (Ctrl+Z) quita la copia.")
                if len(pages) == 1
                else self.tr("{0} duplicadas. Deshacer (Ctrl+Z) quita las copias.")
            ).format(pages_text(pages, self.tr)),
            STATUS_MESSAGE_MS,
        )
        return True

    def copy_pages(self, pages: list[int] | None = None) -> bool:
        """«Copiar páginas»: keep a copy of the pages picked (or the one being
        read), with their notes, to paste them here or in another tab."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        pages = self._pages_to_organize() if pages is None else sorted(pages)
        if not pages:
            return False
        self._copying_pages = pages
        self.pdf_view.want_page_copy(pages)
        return True

    def _pages_copied(self, view: PdfView, found: object) -> None:
        if view is not self.pdf_view:
            return
        pages = getattr(self, "_copying_pages", [])
        if not found:
            self.statusBar().showMessage(
                self.tr("No se han podido copiar las páginas."), STATUS_MESSAGE_MS
            )
            return
        kept, sizes = found
        self.copied_pages = (kept, tuple(sizes), len(sizes))
        self.statusBar().showMessage(
            (
                self.tr("{0} copiada. Pégala con «Pegar páginas», aquí o en otra pestaña.")
                if len(sizes) == 1
                else self.tr("{0} copiadas. Pégalas con «Pegar páginas», aquí o en otra pestaña.")
            ).format(pages_text(pages, self.tr) if pages else self.tr("Página")),
            STATUS_MESSAGE_MS,
        )

    def paste_pages(self, at: int | None = None) -> bool:
        """«Pegar páginas»: the pages copied, after the page being read (or at
        ``at``). Deshacer takes them away."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if self.copied_pages is None:
            self.statusBar().showMessage(
                self.tr(
                    "Aún no has copiado páginas: elige «Copiar páginas» en el documento "
                    "del que las quieres coger."
                ),
                STATUS_MESSAGE_MS * 2,
            )
            return False
        kept, sizes, count = self.copied_pages
        if at is None:
            picked = self._pages_to_organize()
            at = (picked[-1] if picked else view.current_page) + 1
        at = max(0, min(at, view.page_count))
        if not view.paste_pages(at, kept, sizes):
            return False
        if self.side_dock.isVisible():
            self.side_panel.thumbnails._picked_after = list(range(at, at + count))
        self.statusBar().showMessage(
            (
                self.tr("1 página pegada. Deshacer (Ctrl+Z) la quita.")
                if count == 1
                else self.tr("{0} páginas pegadas. Deshacer (Ctrl+Z) las quita.").format(count)
            ),
            STATUS_MESSAGE_MS,
        )
        return True

    def remove_blank_pages(self) -> bool:
        """«Quitar páginas en blanco»: look for them, say which, and take
        them away when asked (Deshacer brings them back)."""
        view = self.pdf_view
        if view.page_count < 2:
            self.statusBar().showMessage(
                self.tr("Abre primero un documento de varias páginas."), STATUS_MESSAGE_MS
            )
            return False
        self.statusBar().showMessage(self.tr("Buscando páginas en blanco…"))
        view.want_blank_pages()
        return True

    def _blank_pages_found(self, view: PdfView, found: object) -> None:
        if view is not self.pdf_view:
            return
        if found is None:
            self.statusBar().showMessage(
                self.tr("No se han podido mirar las páginas."), STATUS_MESSAGE_MS
            )
            return
        pages = [page for page in found if 0 <= page < view.page_count]
        if not pages:
            self.statusBar().showMessage(
                self.tr("No hay ninguna página en blanco."), STATUS_MESSAGE_MS
            )
            return
        if len(pages) >= view.page_count:
            self.statusBar().showMessage(
                self.tr("Todas las páginas están en blanco: no se quita ninguna."),
                STATUS_MESSAGE_MS,
            )
            return
        listed = pages_text(pages, self.tr)
        if self.blank_answer is None:
            asked = QMessageBox.question(
                self,
                self.tr("Quitar páginas en blanco"),
                self.tr(
                    "Hay {0} en blanco: {1}.\n\n¿Las quito? Deshacer (Ctrl+Z) las devuelve."
                ).format(
                    self.tr("1 página")
                    if len(pages) == 1
                    else self.tr("{0} páginas").format(len(pages)),
                    listed,
                ),
            )
            if asked != QMessageBox.StandardButton.Yes:
                return
        elif not self.blank_answer:
            return
        if view.delete_pages(pages):
            self.statusBar().showMessage(
                self.tr(
                    "Quitadas las páginas en blanco ({0}). Deshacer (Ctrl+Z) las devuelve."
                ).format(listed),
                STATUS_MESSAGE_MS,
            )

    def interleave_pages(self) -> bool:
        """«Intercalar caras escaneadas»: fronts and backs of a one-sided
        scan in the order of the paper, or every page the other way round."""
        view = self.pdf_view
        if view.page_count < 2:
            self.statusBar().showMessage(
                self.tr("Abre primero un documento de varias páginas."), STATUS_MESSAGE_MS
            )
            return False
        answer = self.reorder_answer
        if answer is None:
            dialog = ReorderDialog(self, view.page_count)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return False
                answer = (dialog.way, dialog.backs_reversed.isChecked())
            finally:
                dialog.deleteLater()
        way, backs_reversed = answer
        order = (
            page_orders.interleaved(view.page_count, backs_reversed)
            if way == INTERLEAVE
            else page_orders.reversed_order(view.page_count)
        )
        if not view.reorder_pages(order):
            return False
        self.statusBar().showMessage(
            self.tr("Páginas ordenadas. Deshacer (Ctrl+Z) las deja como estaban."),
            STATUS_MESSAGE_MS,
        )
        return True

    def split_pages(self) -> bool:
        """«Partir páginas dobles»: a book scanned open, page by page."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        wide = [
            number
            for number, size in enumerate(view.page_sizes())
            if split_pages.two_on_it(size.width, size.height)
        ]
        answer = self.split_pages_answer
        if answer is None:
            dialog = SplitPagesDialog(self, wide, max(0, view.current_page), view.page_count)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return False
                answer = (dialog.pages, dialog.by_fold)
            finally:
                dialog.deleteLater()
        pages, by_fold = answer
        if not view.split_pages(pages, by_fold):
            return False
        self.statusBar().showMessage(
            self.tr("Páginas partidas. Deshacer (Ctrl+Z) las vuelve a juntar."),
            STATUS_MESSAGE_MS,
        )
        return True

    def replace_pages(self) -> bool:
        """«Sustituir páginas»: some pages swapped for those of another PDF
        (a page signed on paper and scanned, a corrected annex). Deshacer
        puts the old ones back."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if view.page_count < 2:
            self.statusBar().showMessage(
                self.tr("Un documento de una página no se sustituye: abre el otro."),
                STATUS_MESSAGE_MS,
            )
            return False
        answer = self.replace_answer
        if answer is None:
            folder = str(self.current_document.path.parent) if self.current_document.path else ""
            chosen, _filter = QFileDialog.getOpenFileName(
                self, self.tr("Elegir el PDF con las páginas nuevas"), folder, "PDF (*.pdf)"
            )
            if not chosen:
                return False
            path = Path(chosen)
        else:
            path = Path(answer[0])
        password = None
        try:
            info = read_document_info(path)
            count = info.page_count
            if info.needs_password:
                unlocked = self.ask_password(path)
                if unlocked is None:
                    return False
                password, count = unlocked.password, unlocked.page_count
                unlocked.close()
        except PdfOpenError:
            self._show_problem(
                self.tr("No se puede abrir el documento"),
                self.tr("«{0}» está dañado o no es un PDF.").format(path.name),
            )
            return False
        if answer is None:
            dialog = ReplaceDialog(
                self, path.name, view.page_count, max(0, view.current_page), count
            )
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return False
                first, last, theirs = dialog.first, dialog.last, dialog.theirs
            finally:
                dialog.deleteLater()
        else:
            first, last, theirs = answer[1], answer[2], list(answer[3])
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            done = view.replace_pages(first, last, [(path, password, theirs)])
        except CommandError as error:
            QApplication.restoreOverrideCursor()
            self._combine_failed(error, "sustituir páginas")
            return False
        QApplication.restoreOverrideCursor()
        if done:
            self.statusBar().showMessage(
                self.tr("Páginas sustituidas. Deshacer (Ctrl+Z) devuelve las de antes."),
                STATUS_MESSAGE_MS,
            )
        return done

    def _insertable(self, files: list[Path]) -> list[Path] | None:
        """The same files, those that are not a PDF or a picture (Word…) made
        into a PDF. None: one of them cannot be read (it has been told)."""
        found = []
        for path in files:
            if path.suffix.lower() == ".pdf" or page_orders.is_image(path):
                found.append(path)
                continue
            made = self._as_pdfs([path])
            if made is None:
                return None
            found += made
        return found

    def insert_pages(
        self, files: list[Path] | None = None, at: int | None = None, dropped: bool = False
    ) -> bool:
        """«Insertar páginas»: the pages of other documents, or pictures (one
        page each), put in the document in front. Deshacer takes them away.
        ``dropped`` on the miniatures: where they go is known, all of them."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if files is None:
            files = self.insert_files_answer
        if files is None:
            folder = str(self.current_document.path.parent) if self.current_document.path else ""
            chosen, _filter = QFileDialog.getOpenFileNames(
                self,
                self.tr("Elegir los documentos o las fotos que se insertan"),
                folder,
                self.tr("Documentos y fotos ({0});;PDF (*.pdf);;Todos los archivos (*)").format(
                    other_formats.open_filter()
                ),
            )
            files = [Path(name) for name in chosen]
        if not files:
            return False
        files = self._insertable([Path(name) for name in files])
        if files is None:
            return False
        theirs: list[int] | None = None
        password = None
        if at is None:
            at = self.insert_where_answer
        their_count = 0
        if len(files) == 1 and not page_orders.is_image(files[0]) and not dropped:
            try:
                info = read_document_info(files[0])
                their_count = info.page_count
                if info.needs_password:
                    unlocked = self.ask_password(files[0])
                    if unlocked is None:
                        return False
                    password, their_count = unlocked.password, unlocked.page_count
                    unlocked.close()
            except PdfOpenError:
                pass  # told below, as any other that cannot be read
        ask_which = their_count > 1 and self.insert_where_answer is None and not dropped
        if at is None or (ask_which and self.show_problem_dialogs):
            what = (
                self.tr("las páginas de «{0}»").format(Path(files[0]).name)
                if len(files) == 1
                else self.tr("las páginas de {0} archivos").format(len(files))
            )
            dialog = InsertWhereDialog(
                self, what, view.page_count, max(0, view.current_page), their_count, at
            )
            try:
                if dialog.exec() != InsertWhereDialog.DialogCode.Accepted:
                    return False
                at, theirs = dialog.at, dialog.theirs
            finally:
                dialog.deleteLater()
        sources: list = list(files)
        if theirs is not None or password:
            sources = [(files[0], password, theirs)]
        while True:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                done = view.insert_pages(at, sources)
            except page_orders.SourceNeedsPassword as locked:
                QApplication.restoreOverrideCursor()
                unlocked = self.ask_password(Path(locked.path))
                if unlocked is None:
                    return False
                sources = [
                    (source, unlocked.password) if source == Path(locked.path) else source
                    for source in sources
                ]
                continue
            except CommandError as error:
                QApplication.restoreOverrideCursor()
                self._combine_failed(error, "insertar páginas")
                return False
            QApplication.restoreOverrideCursor()
            break
        if done:
            self.statusBar().showMessage(
                self.tr(
                    "Páginas insertadas desde la página {0}. Deshacer (Ctrl+Z) las quita."
                ).format(at + 1),
                STATUS_MESSAGE_MS,
            )
        return done

    def photo_to_pdf(self, files: list[Path] | None = None) -> bool:
        """«De foto a PDF»: photos of paper, straightened and cleaned, as the
        pages of a new PDF, which is opened (and then offers to recognise the
        text, as any scanned document)."""
        if files is None:
            files = self.photo_files_answer
        if files is None:
            folder = str(self.current_document.path.parent) if self.current_document.path else ""
            chosen, _filter = QFileDialog.getOpenFileNames(
                self,
                self.tr("Elegir las fotos de los documentos"),
                folder,
                self.tr("Imágenes ({0})").format(photo_types()),
            )
            files = [Path(name) for name in chosen]
        if not files:
            return False
        look = self.settings.get(LOOK_SETTING, photo_scan.DOCUMENT)
        if look not in photo_scan.LOOKS:
            look = photo_scan.DOCUMENT
        dialog = PhotoScanDialog(self, [Path(name) for name in files], look)
        if dialog.problems:
            self._show_problem(
                self.tr("Alguna foto no se puede abrir"),
                self.tr("No se pueden leer como imagen: {0}.").format(", ".join(dialog.problems)),
            )
        if not dialog.photos:
            dialog.deleteLater()
            return False
        if self.photo_scan_answer is not None:
            go_on = self.photo_scan_answer(dialog)
        else:
            go_on = dialog.exec() == PhotoScanDialog.DialogCode.Accepted
        photos, look = dialog.photos, dialog.look
        dialog.deleteLater()
        if not go_on or not photos:
            return False
        self.settings.set(LOOK_SETTING, look)
        target = self._organize_target(
            free_name_beside(photos[0].path, self.tr("Escaneado")),
            self.tr("Guardar el PDF de las fotos como"),
        )
        if target is None:
            return False
        progress = QProgressDialog(self)
        progress.setWindowTitle(self.tr("De foto a PDF"))
        progress.setCancelButtonText(self.tr("Cancelar"))
        progress.setRange(0, len(photos))
        progress.setMinimumDuration(400)
        progress.setWindowModality(Qt.WindowModality.WindowModal)

        def step(done: int, total: int) -> bool:
            progress.setLabelText(
                self.tr("Preparando la página {0} de {1}…").format(done + 1, total)
            )
            progress.setValue(done)
            QApplication.processEvents()
            return not progress.wasCanceled()

        try:
            photo_scan.write_pdf(photos, target, look, step)
        except photo_scan.PhotoError as error:
            progress.close()
            if not progress.wasCanceled():
                self._combine_failed(error, "de foto a PDF")
            return False
        progress.close()
        self.open_document(target)
        self.statusBar().showMessage(
            self.tr("PDF creado con {0} páginas: «{1}».").format(len(photos), target.name)
            if len(photos) != 1
            else self.tr("PDF creado con 1 página: «{0}».").format(target.name),
            STATUS_MESSAGE_MS,
        )
        return True

    def scan_document(self) -> bool:
        """«Escanear»: sheets from a scanner or a multifunction printer as
        the pages of a new PDF, which is opened and, if wanted, has its text
        recognised so it can be searched."""
        if not scanner.is_available():
            if sys.platform == "darwin":  # ImageCaptureCore missing (task 7.8)
                why = self.tr(
                    "En el Mac, escanea con la app «Captura de Imagen» (en Aplicaciones) "
                    "o con la cámara del iPhone desde Finder, guárdalo como PDF y ábrelo "
                    "aquí."
                )
            else:  # a Linux without SANE (task 7.8)
                why = self.tr(
                    "Falta SANE, la pieza de Linux para los escáneres. Instala el paquete "
                    "«libsane1» (o «sane-backends», según tu Linux) y vuelve a probar."
                )
            self._show_problem(self.tr("No se puede escanear"), why)
            return False
        dialog = ScanDialog(self, self.settings)
        try:
            if self.scan_answer is not None:
                go_on = self.scan_answer(dialog)
            else:
                go_on = dialog.exec() == ScanDialog.DialogCode.Accepted
            pages, recognize = dialog.pages, dialog.recognize
            if not go_on or not pages:
                return False
            # (Path("") would be the folder the program was started from.)
            stored = self.settings.get(SCAN_FOLDER_SETTING, "") or ""
            folder = Path(stored) if stored else None
            if folder is None or not folder.is_dir():
                documents = QStandardPaths.writableLocation(
                    QStandardPaths.StandardLocation.DocumentsLocation
                )
                # A Linux may have no «Documentos» folder: then the home one.
                folder = Path(documents) if documents and Path(documents).is_dir() else Path.home()
            target = self._organize_target(
                combine.free_name(folder / f"{self.tr('Escaneado')}.pdf"),
                self.tr("Guardar el PDF escaneado como"),
            )
            if target is None:
                return False
            try:
                scanner.write_pdf(pages, target)
            except scanner.ScanError as error:
                self._show_problem(
                    self.tr("No se ha podido crear el PDF"),
                    self.tr("No se puede guardar en «{0}». Prueba en otra carpeta.\n\n{1}").format(
                        target.parent, error
                    ),
                )
                return False
        finally:
            dialog.cleanup()
            dialog.deleteLater()
        self.settings.set(SCAN_FOLDER_SETTING, str(target.parent))
        opened = self.open_document(target)
        self.statusBar().showMessage(
            self.tr("PDF escaneado con {0} páginas: «{1}».").format(len(pages), target.name)
            if len(pages) != 1
            else self.tr("PDF escaneado con 1 página: «{0}».").format(target.name),
            STATUS_MESSAGE_MS,
        )
        page = self.current_document
        if recognize and opened and page.path and Path(page.path).resolve() == target.resolve():
            self.recognize_text(page)
        return True

    def export_pages(self, choice: dict | None = None, preset: dict | None = None) -> bool:
        """«Exportar»: pages as pictures (PNG or JPG), the text as a text file
        a Word document or a PowerPoint presentation to edit, or its tables as
        an Excel book («Pasar a Word» and the like come with ``preset`` choosing it).
        Uses the saved file: with changes, offers to save them first."""
        page = self.current_document
        view = self.pdf_view
        if view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if choice is None:
            picked = (
                self.side_panel.thumbnails.picked_pages()
                if self.side_dock.isVisible() and self.side_panel.tab is Tab.THUMBNAILS
                else []
            )
            remembered = self.settings.get(EXPORT_SETTING)
            remembered = remembered if isinstance(remembered, dict) else {}
            dialog = ExportDialog(
                self,
                view.page_count,
                max(0, view.current_page),
                picked,
                {**remembered, **(preset or {})},
            )
            if choice is None and preset and preset.get("what") == WORD:
                dialog.setWindowTitle(self.tr("Pasar a Word"))
                dialog.choose_all_pages()
            elif preset and preset.get("what") == POWERPOINT:
                dialog.setWindowTitle(self.tr("Pasar a PowerPoint"))
                dialog.choose_all_pages()
            elif preset and preset.get("what") == EXCEL:
                dialog.setWindowTitle(self.tr("Pasar tablas a Excel"))
                dialog.choose_all_pages()
            elif preset and preset.get("what") == PICTURES:
                dialog.setWindowTitle(self.tr("Sacar las imágenes"))
                dialog.choose_all_pages()
            if self.export_answer is not None:
                go_on = self.export_answer(dialog)
                if go_on and not dialog.pages:
                    go_on = False
            else:
                go_on = dialog.exec() == ExportDialog.DialogCode.Accepted
            choice = {**dialog.remembered(), "pages": dialog.pages}
            dialog.deleteLater()
            if not go_on:
                return False
            self.settings.set(EXPORT_SETTING, {k: v for k, v in choice.items() if k != "pages"})
        if not self._with_saved_file(
            page, self.tr("Exportar"), lambda c=choice: self.export_pages(c)
        ):
            return False
        pages = list(choice["pages"])
        stem = page.path.stem
        images = choice["what"] == IMAGES
        pictures_inside = choice["what"] == PICTURES
        word = choice["what"] == WORD
        excel = choice["what"] == EXCEL
        slides = choice["what"] == POWERPOINT
        suffix = (
            "" if len(pages) in (1, view.page_count) else f" - {pages_text(pages, self.tr).lower()}"
        )
        if word:
            suggested = combine.free_name(page.path.with_name(f"{stem}{suffix}.docx"))
            target = self._export_target(
                suggested,
                self.tr("Guardar como documento de Word"),
                self.tr("Documento de Word (*.docx)"),
            )
            if target is None:
                return False
            if target.suffix.lower() != ".docx":
                target = target.with_name(target.name + ".docx")
        elif slides:
            suggested = combine.free_name(page.path.with_name(f"{stem}{suffix}.pptx"))
            target = self._export_target(
                suggested,
                self.tr("Guardar como presentación de PowerPoint"),
                self.tr("Presentación de PowerPoint (*.pptx)"),
            )
            if target is None:
                return False
            if target.suffix.lower() != ".pptx":
                target = target.with_name(target.name + ".pptx")
        elif excel:
            suggested = combine.free_name(page.path.with_name(f"{stem}{suffix}.xlsx"))
            target = self._export_target(
                suggested,
                self.tr("Guardar las tablas como libro de Excel"),
                self.tr("Libro de Excel (*.xlsx)"),
            )
            if target is None:
                return False
            if target.suffix.lower() != ".xlsx":
                target = target.with_name(target.name + ".xlsx")
        elif pictures_inside:
            target = self._export_target(page.path.parent, self.tr("Carpeta para las imágenes"))
            if target is None:
                return False
        elif images:
            names = export.image_names(stem, pages, view.page_count, choice["kind"])
            if len(pages) == 1:
                suggested = combine.free_name(page.path.with_name(names[0]))
                target = self._export_target(
                    suggested,
                    self.tr("Guardar la página como imagen"),
                    self.tr("Imágenes (*.{0})").format(choice["kind"]),
                )
                targets = [target] if target else []
            else:
                folder = self._export_target(page.path.parent, self.tr("Carpeta para las imágenes"))
                targets = [folder / name for name in names] if folder else []
            if not targets:
                return False
        else:
            suggested = combine.free_name(page.path.with_name(f"{stem}{suffix}.txt"))
            target = self._export_target(
                suggested, self.tr("Guardar el texto como"), self.tr("Texto (*.txt)")
            )
            if target is None:
                return False
            if target.suffix.lower() != ".txt":
                target = target.with_name(target.name + ".txt")
        progress = QProgressDialog(self)
        progress.setWindowTitle(self.tr("Exportar"))
        progress.setCancelButtonText(self.tr("Cancelar"))
        progress.setRange(0, len(pages) + (1 if word or excel or slides else 0))
        progress.setMinimumDuration(400)
        progress.setWindowModality(Qt.WindowModality.WindowModal)

        def step(done: int, total: int) -> bool:
            if word and done >= len(pages):
                progress.setLabelText(self.tr("Escribiendo el documento de Word…"))
            elif slides and done >= len(pages):
                progress.setLabelText(self.tr("Escribiendo la presentación…"))
            elif excel and done >= len(pages):
                progress.setLabelText(self.tr("Escribiendo el libro de Excel…"))
            else:
                progress.setLabelText(
                    self.tr("Página {0} de {1}…").format(min(done + 1, len(pages)), len(pages))
                )
            progress.setValue(done)
            QApplication.processEvents()
            return not progress.wasCanceled()

        source = self._source_of(page)
        tables = 0
        try:
            if images:
                written = export.export_images(
                    source,
                    pages,
                    targets,
                    choice["kind"],
                    choice["resolution"],
                    choice["annotations"],
                    step,
                )
                empty: list[int] = []
            elif word:
                word_file, empty = word_export.export_word(
                    source,
                    pages,
                    target,
                    choice.get("word_annotations", True),
                    choice.get("keep_pages", False),
                    step,
                )
                written = [word_file]
            elif pictures_inside:
                written = extract_images.extract_images(source, pages, target, step)
                empty = []
            elif slides:
                slides_file, empty = pptx_export.export_powerpoint(
                    source, pages, target, choice.get("slide_annotations", True), step
                )
                written = [slides_file]
            elif excel:
                excel_file, tables, empty = excel_export.export_excel(
                    source, pages, target, progress=step
                )
                written = [excel_file]
            else:
                text_file, empty = export.export_text(source, pages, target, step, even_empty=False)
                written = [text_file]
        except excel_export.NoTables as nothing:
            progress.close()
            self._no_tables(nothing.empty)
            return False
        except export.NoText:
            progress.close()
            self._show_problem(
                self.tr("No hay texto que sacar"),
                self.tr(
                    "Esas páginas son imágenes, sin texto dentro. Usa antes «Reconocer texto» y "
                    "vuelve a probar. No se ha creado ningún archivo."
                ),
            )
            return False
        except extract_images.NoPictures:
            progress.close()
            self._show_problem(
                self.tr("No se han encontrado imágenes"),
                self.tr(
                    "Esas páginas no llevan ninguna imagen dentro. Lo que se ve puede ser un "
                    "dibujo hecho con líneas: usa «Exportar» para guardar la página como imagen, "
                    "o «Capturar zona» para copiar un trozo."
                ),
            )
            return False
        except combine.CombineError as error:
            progress.close()
            if not progress.wasCanceled():
                self._combine_failed(error, "exportar")
            return False
        progress.close()
        self.last_export = written
        if (images or pictures_inside) and len(written) > 1:
            message = self.tr("{0} imágenes guardadas en «{1}».").format(
                len(written), written[0].parent.name
            )
        else:
            message = self.tr("Guardado «{0}».").format(written[0].name)
        if excel:
            message += " " + (
                self.tr("Lleva 1 tabla.")
                if tables == 1
                else self.tr("Lleva {0} tablas, cada una en su hoja.").format(tables)
            )
        if empty and (word or slides):
            message += " " + (
                self.tr(
                    "{0} no tiene texto: va como imagen. Reconoce el texto antes para "
                    "poder editarla."
                )
                if len(empty) == 1
                else self.tr(
                    "{0} no tienen texto: van como imagen. Reconoce el texto antes para "
                    "poder editarlas."
                )
            ).format(pages_text(empty, self.tr))
        elif empty:
            message += " " + (
                self.tr("{0} no tiene texto: es una imagen. Reconoce el texto antes de exportarlo.")
                if len(empty) == 1
                else self.tr(
                    "{0} no tienen texto: son imágenes. Reconoce el texto antes de exportarlo."
                )
            ).format(pages_text(empty, self.tr))
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)
        if empty and (word or slides) and self.open_exported:
            # The other program opens on top and hides the status bar: say it where it is seen.
            title = self.tr("Pasar a Word") if word else self.tr("Pasar a PowerPoint")
            QMessageBox.information(self, title, message)
        if (word or excel or slides) and self.open_exported:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(written[0])))
        return True

    def _no_tables(self, empty: list[int]) -> None:
        """Say that no table was found, and what to do about it."""
        text = self.tr(
            "En esas páginas no hay ninguna tabla que el programa sepa leer. No se ha creado "
            "ningún archivo."
        )
        if empty:
            text += " " + (
                self.tr(
                    "{0} no tiene texto: es una imagen. Usa antes «Reconocer texto» y vuelve "
                    "a probar."
                )
                if len(empty) == 1
                else self.tr(
                    "{0} no tienen texto: son imágenes. Usa antes «Reconocer texto» y vuelve "
                    "a probar."
                )
            ).format(pages_text(empty, self.tr))
        self._show_problem(self.tr("No se han encontrado tablas"), text)

    def compress_document(self, level: str | None = None) -> bool:
        """«Comprimir»: a copy of the document that takes less space. Uses
        the saved file: with changes, offers to save them first."""
        page = self.current_document
        if self.pdf_view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if not self._with_saved_file(
            page, self.tr("Comprimir"), lambda lv=level: self.compress_document(lv)
        ):
            return False
        source = self._source_of(page)
        if level is None:
            remembered = self.settings.get(COMPRESS_SETTING)
            dialog = CompressDialog(
                self,
                compress.size_text(page.path.stat().st_size),
                save_checks.is_signed(source.path, source.password),
                remembered if remembered in compress.LEVELS else compress.NORMAL,
            )
            if self.compress_answer is not None:
                go_on = self.compress_answer(dialog)
            else:
                go_on = dialog.exec() == CompressDialog.DialogCode.Accepted
            level = dialog.level
            dialog.deleteLater()
            if not go_on:
                return False
            self.settings.set(COMPRESS_SETTING, level)
        target = self._organize_target(
            free_name_beside(page.path, self.tr("{0} (comprimido)").format(page.path.stem)),
            self.tr("Guardar la copia comprimida como"),
        )
        if target is None:
            return False
        return self._write_copy_apart(
            file_work.COMPRESS, source, target, level, self.tr("Comprimiendo…")
        )

    def show_attachments(self, page: DocumentPage | None = None) -> bool:
        """«Archivos adjuntos»: the files inside the PDF, to open, save or add."""
        page = page or self.current_document
        if page is None or page.view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        dialog = AttachmentsDialog(self, page.view, self.settings, page.path)
        dialog.pdf_wanted.connect(self._open_attached_pdf)
        if self.attachments_answer is not None:
            self.attachments_answer(dialog)
        else:
            dialog.exec()
        dialog.deleteLater()
        return True

    def _open_attached_pdf(self, path: object) -> None:
        """A PDF that came inside another one: in a tab of its own. It lives
        in a temporary folder, so saving it offers «Guardar como»."""
        if self.open_document(Path(path), remember=False):
            self.statusBar().showMessage(
                self.tr("Abierto el PDF adjunto. Es una copia: para conservarlo, «Guardar como»."),
                STATUS_MESSAGE_MS,
            )

    def prepare_to_send(self, options: prepare_send.Options | None = None) -> bool:
        """«Preparar para enviar»: a copy for an e-government portal or the
        mail (form fixed, no hidden data, under a size). Uses the saved file:
        with changes, offers to save them first."""
        title = self.tr("Preparar para enviar")
        page = self.current_document
        if self.pdf_view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if not self._with_saved_file(page, title, lambda o=options: self.prepare_to_send(o)):
            return False
        source = self._source_of(page)
        if options is None:
            try:
                findings = prepare_send.look(source)
            except combine.CombineError as error:
                self._combine_failed(error, "preparar para enviar")
                return False
            if findings.xfa == "dynamic":
                self._dynamic_xfa_cannot_be_prepared()
                return False
            dialog = PrepareDialog(self, findings, self.settings.get(PREPARE_SETTING))
            if self.prepare_answer is not None:
                go_on = self.prepare_answer(dialog)
            else:
                go_on = dialog.exec() == PrepareDialog.DialogCode.Accepted
            options = dialog.options
            choice = dialog.remembered_choice()
            dialog.deleteLater()
            if not go_on:
                return False
            self.settings.set(PREPARE_SETTING, choice)
        target = self._organize_target(
            _portal_name_beside(page.path), self.tr("Guardar la copia para enviar como")
        )
        if target is None:
            return False
        return self._write_copy_apart(
            file_work.PREPARE, source, target, options.as_text(), self.tr("Preparando…")
        )

    def send_by_mail(self) -> bool:
        """«Enviar por correo»: a new mail with the document attached, as
        Acrobat does. Uses the saved file: with changes, offers to save them
        first. Nothing is sent without the person pressing «Enviar»."""
        title = self.tr("Enviar por correo")
        page = self.current_document
        if self.pdf_view.page_count == 0 or page is None or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if not self._with_saved_file(page, title, self.send_by_mail):
            return False
        path = page.path
        if not path.is_file():
            self._show_problem(
                title, self.tr("No se encuentra el archivo «{0}».").format(path.name)
            )
            return False
        folder = self.settings.path.parent / mail.FOLDER
        mail.tidy(folder)
        attached = self._lighter_for_mail(page, folder, title)
        if attached is None:
            return False
        program = self.find_mail_program()
        how = mail.choice(self.settings)
        if how is None and program:
            how = mail.PROGRAM
        if how is None or (how == mail.PROGRAM and not program):
            how = self._ask_how_to_mail(program, how)
            if how is None:
                return False
        if how == mail.PROGRAM:
            self._mail_with_program(program, attached)
        else:
            self._mail_on_the_web(how, attached)
        return True

    def _lighter_for_mail(self, page: DocumentPage, folder: Path, title: str) -> Path | None:
        """The file to attach: the document, or a lighter copy of it when it
        is too big for most mail (asked). None: cancelled."""
        path = page.path
        size = path.stat().st_size
        if size <= mail.BIG or not mail.lighter_wanted(self.settings):
            return path
        source = self._source_of(page)
        signed = save_checks.is_signed(source.path, source.password)
        text = self.tr(
            "«{0}» ocupa {1}. Muchos correos no admiten adjuntos de más de 20 o 25 MB."
        ).format(path.name, compress.size_text(size))
        if self.big_mail_answer is not None:
            answer = self.big_mail_answer
        else:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(title)
            if signed:
                box.setText(
                    text
                    + "\n\n"
                    + self.tr(
                        "Está firmado con certificado, así que va tal cual: una copia más "
                        "ligera ya no tendría la firma válida."
                    )
                )
                lighter = None
            else:
                box.setText(text)
                box.setInformativeText(
                    self.tr(
                        "La copia más ligera tiene las fotos y los escaneados a menos "
                        "resolución; se lee e imprime bien. Tu documento no cambia."
                    )
                )
                lighter = box.addButton(
                    self.tr("Enviar una copia más ligera"), QMessageBox.ButtonRole.AcceptRole
                )
            as_is = box.addButton(self.tr("Enviar así"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(self.tr("Cancelar"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(as_is if lighter is None else lighter)
            box.exec()
            clicked = box.clickedButton()
            answer = ""
            if lighter is not None and clicked is lighter:
                answer = "lighter"
            elif clicked is as_is:
                answer = "as_is"
            box.deleteLater()
        if not answer:
            return None
        if answer != "lighter" or signed:
            return path
        target = mail.copy_target(folder, path.name)
        if (
            self._write_copy_apart(
                file_work.COMPRESS,
                source,
                target,
                compress.STRONG,
                self.tr("Preparando una copia más ligera…"),
            )
            and target.is_file()
        ):
            return target
        if self.last_file_work and self.last_file_work[0] == "cancelled":
            return None
        return path  # it could not be made lighter: the document as it is

    def _ask_how_to_mail(
        self, program: str | None, current: str | None, reason: str = ""
    ) -> str | None:
        """«¿Con qué correo escribes?»; remembered if wanted. None: cancelled."""
        dialog = MailChoiceDialog(self, program, current, reason)
        if self.mail_choice_answer is not None:
            go_on = self.mail_choice_answer(dialog)
        else:
            go_on = dialog.exec() == MailChoiceDialog.DialogCode.Accepted
        how, remember = dialog.chosen, dialog.remember
        dialog.deleteLater()
        if not go_on:
            return None
        if remember:
            self.settings.set(mail.SETTING, how)
        return how

    def _mail_with_program(self, program: str, attached: Path) -> None:
        """Hand the file to the mail program. Outlook only answers once the
        mail is sent or closed, so it is asked apart and the window goes on."""
        self.last_mail = (mail.PROGRAM, attached)
        self.statusBar().showMessage(
            self.tr("Abriendo un correo nuevo en {0} con «{1}»…").format(program, attached.name),
            STATUS_MESSAGE_MS,
        )
        answer: list[int] = []
        subject = mail.subject_for(attached)
        sender = self.mail_program_send

        def send() -> None:
            try:
                answer.append(sender(attached, subject))
            except Exception:  # noqa: BLE001 - any failure: offer the web instead
                answer.append(-1)

        threading.Thread(target=send, daemon=True, name="correo").start()
        timer = QTimer(self)
        timer.setInterval(150)

        def look() -> None:
            if not answer:
                return
            timer.stop()
            timer.deleteLater()
            if answer[0] in (mail.SUCCESS, mail.USER_ABORT):
                return
            error = mail.MailError(f"mail program {program!r} answered {answer[0]}")
            self.reporter.log.record(type(error), error, None, "enviar por correo")
            how = self._ask_how_to_mail(
                None,
                mail.choice(self.settings),
                self.tr(
                    "{0} no ha podido abrir el correo nuevo. Puedes escribirlo en el "
                    "navegador y adjuntar el PDF arrastrándolo."
                ).format(program),
            )
            if how is not None:
                self._mail_on_the_web(how, attached)

        timer.timeout.connect(look)
        timer.start()

    def _mail_on_the_web(self, how: str, attached: Path) -> None:
        """A new mail in the browser (a web page cannot take a file) and the
        folder with the file picked, to drag it into the mail."""
        self.last_mail = (how, attached)
        self.open_mail_address(mail.compose_url(how, mail.subject_for(attached)))
        shown = self.show_file_in_folder(attached)
        message = (
            self.tr("Arrastra «{0}» desde la carpeta que se ha abierto hasta el correo nuevo.")
            if shown
            else self.tr("Adjunta «{0}» al correo nuevo con el clip de adjuntar.")
        )
        self.statusBar().showMessage(message.format(attached.name), STATUS_MESSAGE_MS * 2)

    # ---- reading aloud (task V.4) ----------------------------------------------

    def toggle_read_aloud(self) -> bool:
        """«Leer en voz alta»: read what is selected, or from what is seen; or
        stop reading."""
        bar = self.read_aloud_bar
        if bar.is_open:
            bar.close_bar()
            return False
        return self.read_aloud()

    def read_aloud(self, view: PdfView | None = None, start=None) -> bool:
        """Read ``view`` (the document in front) aloud from the letter
        ``start`` (page, letter), if it is given."""
        view = view or self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        self.auto_scroll_bar.close_bar()  # the page follows the voice
        self.read_aloud_bar.read(view, start)
        return True

    def pause_read_aloud(self) -> None:
        """The key to pause and go on. If nothing is being read, begin."""
        if self.read_aloud_bar.is_open:
            self.read_aloud_bar.play_or_pause()
        else:
            self.read_aloud()

    # ---- ways of reading (task V.15) -------------------------------------------

    def _nothing_open(self) -> bool:
        """Whether there is no document to work with; it is said."""
        if self.pdf_view.page_count:
            return False
        self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
        return True

    def toggle_only_text(self) -> bool:
        """«Ver solo el texto»: big letters in one column, or the pages again."""
        view = self.pdf_view
        if view.text_only is not None:
            view.close_text_only()
            return False
        if self._nothing_open():
            self._refresh_toggles()
            return False
        if self._mode not in (Mode.READ, Mode.STUDY):
            self.set_mode(Mode.READ)  # the others work on the pages
        if view.markup_tool not in MARKUP_KINDS:
            view.set_markup_tool("")
        scale = self.settings.get(text_only.SCALE_SETTING, text_only.DEFAULT_SCALE)
        if not isinstance(scale, (int, float)) or isinstance(scale, bool):
            scale = text_only.DEFAULT_SCALE
        view.open_text_only(scale, self.settings.get(text_only.FONT_SETTING, text_only.SANS))
        text = view.text_only
        text.closed.connect(view.close_text_only)
        text.paper_wanted.connect(self.set_paper)
        text.count_wanted.connect(self.count_words)
        text.look_changed.connect(lambda: self._remember_text_look(text))
        return True

    def _remember_text_look(self, text) -> None:
        self.settings.set(text_only.SCALE_SETTING, round(text.scale, 3))
        self.settings.set(text_only.FONT_SETTING, text.font_kind)

    def toggle_auto_scroll(self) -> bool:
        """«Desplazamiento automático»: the document goes down by itself."""
        if self.auto_scroll_bar.is_open:
            self.auto_scroll_bar.close_bar()
            return False
        if self._nothing_open():
            self._refresh_toggles()
            return False
        self.read_aloud_bar.close_bar()  # its voice moves the page too
        self.auto_scroll_bar.start(self.pdf_view)
        self.pdf_view.setFocus()  # Space and Esc answer at once
        self._refresh_toggles()
        return True

    def count_words(self) -> bool:
        """«Contar palabras»: a window with the counts, beside the document."""
        if self._nothing_open():
            return False
        dialog = self.word_count_dialog
        if dialog is not None and dialog.view is not self.pdf_view:
            dialog.close()
            dialog = None
        if dialog is None:
            dialog = WordCountDialog(self.pdf_view, self)
            dialog.finished.connect(lambda _how, d=dialog: self._word_count_closed(d))
            self.word_count_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return True

    def _word_count_closed(self, dialog) -> None:
        if self.word_count_dialog is dialog:
            self.word_count_dialog = None

    def _bring_view(self, view: PdfView) -> None:
        """Show the document of ``view``, if it is behind another one."""
        for index, page in enumerate(self.documents):
            if page.view is view and not view.isVisible():
                self.document_tabs.setCurrentIndex(index)

    def _recognise_to_read(self, view: PdfView) -> None:
        self._bring_view(view)
        self.recognize_text()

    # ---- translating (task R.11) ----------------------------------------------

    def toggle_translation(self) -> bool:
        """«Traducir»: show the translation of the page (or of what is
        selected) beside the document, or close it."""
        panel = self.translate_panel
        if panel.isVisible():
            panel.close_panel()
            return False
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        self._open_translation_panel(None)
        return True

    def translate_selection(self) -> bool:
        """«Traducir» in the right-click menu: the text selected, in the panel."""
        if self.pdf_view.page_count == 0:
            return False
        self._open_translation_panel("selection")
        return True

    def _open_translation_panel(self, what: str | None) -> None:
        panel = self.translate_panel
        panel.set_view(self.pdf_view)
        if not panel.isVisible():
            # A third of the window at most, never less than its own minimum.
            sizes = self.halves.sizes()
            wanted = max(panel.minimumWidth(), min(440, self.halves.width() // 3))
            panel.open_panel(what)
            sizes[2] = wanted
            sizes[0] = max(200, sizes[0] - wanted)
            self.halves.setSizes(sizes)
        else:
            panel.open_panel(what)
        self._refresh_toggles()

    def save_clean_copy(self, options: clean_copy.Options | None = None) -> bool:
        """«Copia sin anotaciones»: a copy without one's marks, notes and
        drawings, to pass it on; the document does not change. Uses the
        saved file: with changes, offers to save them first."""
        title = self.tr("Copia sin anotaciones")
        page = self.current_document
        if self.pdf_view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if not self._with_saved_file(page, title, lambda o=options: self.save_clean_copy(o)):
            return False
        source = self._source_of(page)
        if options is None:
            try:
                findings = clean_copy.look(source)
            except combine.CombineError as error:
                self._combine_failed(error, "copia sin anotaciones")
                return False
            dialog = CleanDialog(self, findings, self.settings.get(CLEAN_SETTING))
            if self.clean_answer is not None:
                go_on = self.clean_answer(dialog)
            else:
                go_on = dialog.exec() == CleanDialog.DialogCode.Accepted
            options = dialog.options
            choice = dialog.remembered_choice()
            dialog.deleteLater()
            if not go_on:
                return False
            self.settings.set(CLEAN_SETTING, choice)
        suggested = combine.free_name(clean_copy.clean_name(page.path, self.tr("sin anotaciones")))
        target = self._organize_target(suggested, self.tr("Guardar la copia sin anotaciones como"))
        if target is None:
            return False
        return self._write_copy_apart(
            file_work.CLEAN, source, target, options.as_text(), self.tr("Guardando la copia…")
        )

    def _cleaned(self, report: clean_copy.Report) -> None:
        """Say how «Copia sin anotaciones» went."""
        name = report.target.name
        if report.margins_left:
            self._show_problem(
                self.tr("Copia sin anotaciones"),
                self.tr(
                    "Se ha guardado «{0}» sin tus anotaciones, pero {1} páginas siguen con el "
                    "margen que les añadiste: se hizo con una versión anterior del programa, "
                    "que no apuntaba cuánto era. Si molesta, quítalo en tu documento con "
                    "Deshacer o «Recortar páginas» y vuelve a sacar la copia."
                ).format(name, report.margins_left),
            )
            return
        self.statusBar().showMessage(
            self.tr("Copia sin anotaciones guardada: «{0}». Tu documento no ha cambiado.").format(
                name
            ),
            STATUS_MESSAGE_MS,
        )

    def fill_in_series(self) -> bool:
        """«Rellenar en serie»: a copy of the document for each row of a
        table, with that row's data in its fields and in its marks
        ({Nombre}). Uses the saved file: with changes, offers to save them."""
        title = self.tr("Rellenar en serie")
        page = self.current_document
        if self.pdf_view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if not self._with_saved_file(page, title, self.fill_in_series):
            return False
        source = self._source_of(page)
        try:
            template = series.look(source)
        except combine.CombineError as error:
            self._combine_failed(error, "rellenar en serie")
            return False
        if template.xfa == "dynamic":
            self._dynamic_xfa_cannot_be_filled()
            return False
        if not template.places and not template.quoted:
            self._show_problem(title, self._nothing_to_fill_text())
            return False
        table_path = self._series_table(page.path)
        if table_path is None:
            return False
        try:
            table = series.read_table(table_path)
        except series.TableError as error:
            self._show_problem(title, self._table_problem(str(error)))
            return False
        template = series.with_columns(template, table)
        if not template.places:
            self._show_problem(title, self._nothing_to_fill_text())
            return False
        folder = page.path.with_name(self.tr("{0} - rellenos").format(page.path.stem))
        dialog = SeriesDialog(
            self, template, table, page.path.stem, folder, self.settings.get(SERIES_SETTING)
        )
        if self.series_answer is not None:
            go_on = self.series_answer(dialog)
        else:
            go_on = dialog.exec() == SeriesDialog.DialogCode.Accepted
        plan = dialog.plan()
        choice = dialog.remembered_choice()
        dialog.deleteLater()
        if not go_on:
            return False
        self.settings.set(SERIES_SETTING, choice)
        if not plan.folder:
            self._show_problem(title, self.tr("Elige la carpeta donde se guardan los PDF."))
            return False
        folder = Path(plan.folder).absolute()
        return self._fill_series_apart(source, table, replace(plan, folder=str(folder)))

    def _series_table(self, document: Path) -> Path | None:
        """The table to fill with, asked (it starts where the last one was)."""
        if self.series_table_answer is not None:
            return Path(self.series_table_answer)
        start = self.settings.get(SERIES_TABLE_SETTING)
        start = start if isinstance(start, str) and Path(start).is_dir() else str(document.parent)
        chosen, _filter = QFileDialog.getOpenFileName(
            self,
            self.tr("Elige la tabla con los datos (una fila por documento)"),
            start,
            self.tr("Tablas de Excel o CSV (*.xlsx *.xlsm *.csv *.txt);;Todos los archivos (*)"),
        )
        if not chosen:
            return None
        self.settings.set(SERIES_TABLE_SETTING, str(Path(chosen).parent))
        return Path(chosen)

    def _nothing_to_fill_text(self) -> str:
        return self.tr(
            "Este documento no tiene campos que rellenar ni marcas como {Nombre} en el "
            "texto. Escribe las marcas donde van los datos (con «Escribir» o en Word antes "
            "de pasarlo a PDF), con el nombre de la columna entre llaves, y vuelve a probar."
        )

    def _table_problem(self, error: str) -> str:
        if error.startswith(series.OLD_FORMAT):
            return self.tr(
                "Esta tabla está en un formato antiguo de Excel (.xls) o de LibreOffice "
                "(.ods). Ábrela y usa «Archivo → Guardar como» con el tipo «Libro de Excel "
                "(.xlsx)» o «CSV»; luego elige ese archivo."
            )
        if error.startswith(series.EMPTY):
            return self.tr("La tabla está vacía.")
        if error.startswith(series.NO_ROWS):
            return self.tr(
                "La tabla solo tiene una fila. La primera fila son los nombres de las "
                "columnas; los datos van debajo, una fila por documento."
            )
        if error.startswith(series.TOO_BIG):
            return self.tr(
                "La tabla es demasiado grande (más de {0} filas). Divídela en varias."
            ).format(series.MAX_ROWS)
        return self.tr(
            "No se ha podido leer la tabla. ¿Está abierta en otro programa o tiene "
            "contraseña? Ciérrala o quítale la contraseña y vuelve a probar."
        )

    def _dynamic_xfa_cannot_be_filled(self) -> None:
        self._show_problem(
            self.tr("Rellenar en serie"),
            self.tr(
                "Este formulario es de los que solo rellena Adobe Reader (XFA): aquí no se "
                "puede rellenar. Ábrelo en Adobe Reader."
            ),
        )

    def _fill_series_apart(self, source: combine.Source, table, plan: series.Plan) -> bool:
        """Make the copies in a process of their own, with a window that
        counts them and can stop it; then say how it went."""
        if self._file_work is not None and not self._file_work.finished:
            return False
        work = file_work.FileWork(
            file_work.SERIES,
            source.path,
            source.password,
            Path(plan.folder),
            plan.as_text(table),
            source.layers,
        )
        self._file_work = work
        total = len(table.rows) if plan.rows is None else len(plan.rows)
        progress = QProgressDialog(self.tr("Rellenando…"), self.tr("Parar"), 0, max(total, 1), self)
        progress.setWindowTitle(self.tr("Rellenar en serie"))
        progress.setMinimumDuration(400)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        answer = work.answer()
        while answer is None and not progress.wasCanceled():
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
            time.sleep(0.02)
            answer = work.answer()
            if work.progress is not None:
                done, count = work.progress
                progress.setValue(done)
                progress.setLabelText(self.tr("Rellenando {0} de {1}…").format(done, count))
        work.stop()
        progress.close()
        if answer is None:  # «Parar»: what was made stays
            self.last_file_work = ("cancelled",)
            made = work.progress[0] if work.progress else 0
            self.statusBar().showMessage(
                self.tr("Parado. Los PDF ya creados ({0}) se quedan en la carpeta.").format(made),
                STATUS_MESSAGE_MS,
            )
            return False
        self.last_file_work = answer
        if answer[0] == "series":
            self.series_report = answer[1]
            self._series_done(answer[1], table)
            return True
        if answer[0] == "dynamic_xfa":
            self._dynamic_xfa_cannot_be_filled()
            return False
        error = combine.CombineError(answer[-1] if answer[0] == "failed" else "needs password")
        self._combine_failed(error, "rellenar en serie")
        return False

    def _series_done(self, report: series.Report, table) -> None:
        """Say how «Rellenar en serie» went, with the problems row by row."""
        made = len(report.written)
        lines = [
            self.tr("Se ha creado 1 PDF.")
            if made == 1
            else self.tr("Se han creado {0} PDF.").format(made)
        ]
        if report.together is not None:
            lines.append(self.tr("Y «{0}», con todos juntos.").format(report.together.name))
        if report.left_out:
            lines.append(
                self.tr("{0} filas se han quedado sin PDF (lo dice abajo).").format(report.left_out)
            )
        details = []
        for problem in report.problems[:30]:
            row = self.tr("Fila {0} ({1})").format(table.number(problem.row), problem.label)
            if problem.what == series.NOT_FITTING:
                text = self.tr(
                    "no se ha creado: «{0}» no cabe donde está {1}. Deja más sitio en el "
                    "documento o acorta el texto."
                ).format(problem.value, problem.place)
            elif problem.what == series.NOT_A_CHOICE:
                text = self.tr(
                    "«{0}» no es una de las opciones de «{1}»: se ha dejado vacío."
                ).format(problem.value, problem.place)
            elif problem.what == series.NOT_A_NUMBER:
                text = self.tr(
                    "«{0}» no es un número o una fecha válida para «{1}»: se ha escrito tal cual."
                ).format(problem.value, problem.place)
            else:
                text = self.tr("no se ha podido guardar el PDF.")
            details.append(f"{row}: {text}")
        if len(report.problems) > 30:
            details.append(self.tr("… y {0} avisos más.").format(len(report.problems) - 30))
        self.statusBar().showMessage(" ".join(lines), STATUS_MESSAGE_MS)
        if not self.show_problem_dialogs:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning if report.problems else QMessageBox.Icon.Information)
        box.setWindowTitle(self.tr("Rellenar en serie"))
        box.setText("\n".join(lines))
        if details:
            box.setInformativeText("\n".join(details))
        folder = report.folder
        show = None
        if folder is not None:
            show = box.addButton(self.tr("Abrir la carpeta"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(self.tr("Cerrar"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if show is not None and box.clickedButton() is show:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _dynamic_xfa_cannot_be_prepared(self) -> None:
        self._show_problem(
            self.tr("Preparar para enviar"),
            self.tr(
                "Este formulario es de los que solo rellena Adobe Reader (XFA): aquí no se "
                "puede preparar sin que se pierda. Rellénalo y guárdalo en Adobe Reader."
            ),
        )

    def _prepared(self, report: prepare_send.Report, limit: int | None = None) -> None:
        """Say how «Preparar para enviar» went."""
        name = report.target.name
        size = compress.size_text(report.after)
        if report.over_limit:
            self._too_big_to_send(report, limit)
            return
        outcome = report.pdfa
        if outcome is not None and not outcome.done:
            fonts = "», «".join(outcome.missing_fonts)
            self._show_problem(
                self.tr("Preparar para enviar"),
                self.tr(
                    "Se ha creado «{0}», pero no es PDF/A: el documento usa la fuente «{1}» "
                    "sin llevarla dentro, y este ordenador no la tiene. Si la sede exige "
                    "PDF/A, instala esa fuente y vuelve a prepararlo, o pide el documento "
                    "a quien lo hizo con las fuentes incluidas (en Word: «Guardar como» → "
                    "PDF → Opciones → «Compatible con ISO 19005-1 (PDF/A)»)."
                ).format(name, fonts),
            )
            return
        message = self.tr("Listo para enviar: «{0}» ({1}).").format(name, size)
        if outcome is not None:
            message += " " + self.tr("Es PDF/A-2b.")
        if report.pictures_at is not None:
            message += " " + self.tr("Las imágenes se han dejado a {0} ppp para que quepa.").format(
                report.pictures_at
            )
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)

    def _too_big_to_send(self, report: prepare_send.Report, limit: int | None) -> None:
        """The copy is over the size asked for: say it, and offer to cut it in
        parts that are not."""
        title = self.tr("Preparar para enviar")
        text = self.tr(
            "Se ha creado «{0}», pero ocupa {1}: más de lo que pediste, aun con las "
            "fotos y los escaneados al mínimo que se lee bien."
        ).format(report.target.name, compress.size_text(report.after))
        with PdfDocument(report.target) as document:
            several = document.page_count > 1
        # The parts of a PDF/A are not PDF/A: there it is not offered.
        if limit is None or not several or report.pdfa is not None:
            text += " " + self.tr("Pregunta en la sede si admite más.")
            self._show_problem(title, text)
            return
        text += " " + self.tr("Puedes dividirlo en partes de hasta {0} y enviarlas por separado.")
        text = text.format(split_size.megabytes_text(limit))
        self.statusBar().showMessage(f"{title}. {text}", STATUS_MESSAGE_MS)
        cut = bool(self.split_prepared_answer)
        if self.split_prepared_answer is None and self.show_problem_dialogs:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle(title)
            box.setText(text)
            yes = box.addButton(self.tr("Dividir en partes"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(self.tr("Dejarlo así"), QMessageBox.ButtonRole.RejectRole)
            box.exec()
            cut = box.clickedButton() is yes
        if cut:
            self._split_by_size(combine.Source(report.target), limit, report.target.parent)

    def change_password(self, password: str | None = None) -> bool:
        """«Contraseña»: a copy with a password, or without the one it has
        (``password`` "" takes it off). Uses the saved file."""
        page = self.current_document
        if self.pdf_view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if not self._with_saved_file(
            page, self.tr("Contraseña"), lambda p=password: self.change_password(p)
        ):
            return False
        source = self._source_of(page)
        try:
            state = protection.state_of(source.path)
        except protection.ProtectionError as error:
            self._combine_failed(error, "contraseña")
            return False
        forbidden: tuple[str, ...] = ()
        if state == "restricted":
            # Only its author's password takes that protection off.
            dialog = AuthorPasswordDialog(
                self,
                lambda typed: protection.is_author(source.path, typed),
                save_checks.is_signed(source.path, source.password),
            )
            go_on = self._protect_answered(dialog)
            source = replace(source, password=dialog.password)
            password = ""
            dialog.deleteLater()
            if not go_on:
                return False
        if password is None:
            dialog = ProtectDialog(
                self, state == "password", save_checks.is_signed(source.path, source.password)
            )
            go_on = self._protect_answered(dialog)
            forbidden = dialog.forbidden
            password = dialog.password
            dialog.deleteLater()
            if not go_on:
                return False
        # What the name of the document says of its password is no longer so:
        # not «carta (con contraseña) (sin contraseña)».
        said = [self.tr("{0} (con contraseña)"), self.tr("{0} (sin contraseña)")]
        name = page.path.stem
        for ending in (one.format("") for one in [*said, self.tr("{0} (protegido)")]):
            name = name.removesuffix(ending) or name
        if forbidden:
            stem = self.tr("{0} (protegido)").format(name)
            title = self.tr("Guardar la copia protegida como")
        elif password:
            stem = self.tr("{0} (con contraseña)").format(name)
            title = self.tr("Guardar la copia con contraseña como")
        else:
            stem = self.tr("{0} (sin contraseña)").format(name)
            title = self.tr("Guardar la copia sin contraseña como")
        target = self._organize_target(free_name_beside(page.path, stem), title)
        if target is None:
            return False
        what = file_work.PROTECT if password else file_work.UNPROTECT
        if forbidden:
            what, password = file_work.RESTRICT, password + "\n" + " ".join(forbidden)
        return self._write_copy_apart(what, source, target, password, self.tr("Creando la copia…"))

    def _protect_answered(self, dialog) -> bool:
        """Whether the user goes on with one of the windows of «Contraseña»."""
        if self.protect_answer is None:
            return dialog.exec() == QDialog.DialogCode.Accepted
        if not self.protect_answer(dialog):
            return False
        dialog.accept()
        return dialog.result() == QDialog.DialogCode.Accepted

    # ---- «Comparar» ---------------------------------------------------------

    def compare_versions(self, other: str | Path | None = None) -> bool:
        """«Comparar»: what text changed between the document in front (taken
        as the newer one) and another version of it, picked here. Both are then
        seen side by side, with the list of changes in a window apart."""
        page = self.current_document
        if self.pdf_view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if not self._with_saved_file(
            page, self.tr("Comparar"), lambda: self.compare_versions(other)
        ):
            return False
        if other is None:
            if self.compare_answer is not None:
                other = self.compare_answer
            else:
                chosen = self._pick_to_compare(page)
                if chosen is None:
                    return False
                other = chosen
            if not other:
                other, _filter = QFileDialog.getOpenFileName(
                    self,
                    self.tr("Elige la versión anterior de «{0}»").format(page.title),
                    str(page.path.parent),
                    self.tr("Documentos PDF (*.pdf)"),
                )
            if not other:
                return False
        other = Path(other).absolute()
        if other.resolve() == page.path.resolve():
            self._show_problem(
                self.tr("Comparar"),
                self.tr("Es el mismo archivo. Elige la otra versión del documento."),
            )
            return False
        passwords = {
            open_page.path: self._source_of(open_page).password
            for open_page in self.documents
            if open_page.path
        }
        older = combine.Source(other, passwords.get(other))
        return self._compare(older, self._source_of(page))

    def _pick_to_compare(self, page: DocumentPage) -> Path | str | None:
        """What to compare ``page`` with: another open document or how it was
        before. "" to look for a file, None to leave it."""
        others = [
            (other.title, other.path)
            for other in self.documents
            if other is not page and other.path
        ]
        # Two versions of a document are called almost the same: that one, first.
        others.sort(
            key=lambda other: difflib.SequenceMatcher(None, other[0], page.title).ratio(),
            reverse=True,
        )
        versions = self.versions.of(page.path)
        if not others and not versions:
            return ""
        dialog = CompareChooser(page.title, others, versions, self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            chosen = dialog.chosen
        finally:
            dialog.deleteLater()
        if isinstance(chosen, Version):
            return self._copy_of_version(chosen)
        return chosen or ""

    def _compare(self, older: combine.Source, newer: combine.Source) -> bool:
        """Compare in a process of its own, then show both and the changes."""
        if self._file_work is not None and not self._file_work.finished:
            return False
        while True:
            work = file_work.FileWork(
                file_work.COMPARE, older.path, older.password, newer.path, newer.password
            )
            self._file_work = work
            answer = self._wait_for(work, self.tr("Comparar"), self.tr("Comparando…"))
            if answer is None:
                return False
            self.last_file_work = answer
            if answer[0] != "needs_password":
                break
            locked = Path(answer[1])
            unlocked = self.ask_password(locked)
            if unlocked is None:
                return False
            if locked == older.path:
                older = combine.Source(older.path, unlocked.password)
            else:
                newer = combine.Source(newer.path, unlocked.password)
        if answer[0] == "no_text":
            self._show_problem(
                self.tr("Comparar"),
                self.tr(
                    "«{0}» no tiene texto: sus páginas son imágenes. Reconoce el texto "
                    "(modo Anotar) y vuelve a comparar."
                ).format(Path(answer[1]).name),
            )
            return False
        if answer[0] != "compared":
            self._combine_failed(combine.CombineError(answer[-1]), "comparar")
            return False
        result: Comparison = answer[1]
        pages = []
        for source in (older, newer):
            # The earlier version, if not open yet, is only being looked at.
            if not self.open_document(source.path, remember=source is newer):
                return False
            pages.append(self.current_document)
        self._clear_compare_marks()
        self._compared = (pages[0], pages[1], result)
        self.document_tabs.setCurrentIndex(self.documents.index(pages[1]))
        self.show_beside(pages[0])
        if self.compare_window is None:
            self.compare_window = CompareWindow(self)
            self.compare_window.picked.connect(self.show_change)
            self.compare_window.swap_asked.connect(self._swap_compared)
            self.compare_window.closed.connect(self._clear_compare_marks)
            self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.compare_window)
            self.resizeDocks([self.compare_window], [COMPARE_HEIGHT], Qt.Orientation.Vertical)
        self.compare_window.show_result(result, pages[0].title, pages[1].title)
        self.compare_window.show()
        self.statusBar().showMessage(self.compare_window.summary.text(), STATUS_MESSAGE_MS)
        return True

    def _wait_for(self, work: file_work.FileWork, title: str, label: str) -> tuple | None:
        """Wait for work in a process of its own, with a window that can stop
        it. None if it was stopped."""
        progress = QProgressDialog(label, self.tr("Cancelar"), 0, 0, self)
        progress.setWindowTitle(title)
        progress.setMinimumDuration(400)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        answer = work.answer()
        while answer is None and not progress.wasCanceled():
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
            time.sleep(0.02)
            answer = work.answer()
            if work.progress is not None:
                done, count = work.progress
                progress.setMaximum(count)
                progress.setValue(min(done, count - 1))  # at the end it would close itself
        work.stop()
        progress.close()
        if answer is None:
            self.last_file_work = ("cancelled",)
            self.statusBar().showMessage(self.tr("Cancelado."), STATUS_MESSAGE_MS)
        return answer

    def show_change(self, index: int) -> None:
        """Mark one change on both versions and bring it into view."""
        if self._compared is None:
            return
        older, newer, result = self._compared
        if not 0 <= index < len(result.changes):
            return
        change = result.changes[index]
        for page, spots, at in (
            (older, change.old_spots, change.old_page),
            (newer, change.new_spots, change.new_page),
        ):
            if page not in self.documents:
                continue
            hits = [SearchHit(spot.page, spot.rects, "", "", "") for spot in spots]
            page.view.set_search_marks(hits, hits[0] if hits else None)
            if hits:
                page.view.show_search_hit(hits[0])
            elif 0 <= at < page.view.page_count:
                page.view.scroll_to_page(at)

    def _swap_compared(self) -> None:
        """«Intercambiar»: the one taken as newer was the earlier one."""
        if self._compared is None:
            return
        older, newer, _result = self._compared
        if older not in self.documents or newer not in self.documents:
            return
        self._compare(self._source_of(newer), self._source_of(older))

    def _clear_compare_marks(self, *_args) -> None:
        if self._compared is None:
            return
        for page in self._compared[:2]:
            if page in self.documents:
                page.view.set_search_marks([])
        self._compared = None

    def _write_copy_apart(
        self, what: str, source: combine.Source, target: Path, extra: str | None, label: str
    ) -> bool:
        """Write the copy in a process of its own, with a window that says it
        is working and can stop it; then say how it went."""
        if self._file_work is not None and not self._file_work.finished:
            return False
        if target.resolve() == source.path.resolve():
            self._show_problem(
                self.tr("No se ha podido terminar"),
                self.tr("La copia no puede ir encima del documento. Elige otro nombre."),
            )
            return False
        work = file_work.FileWork(what, source.path, source.password, target, extra, source.layers)
        self._file_work = work
        progress = QProgressDialog(label, self.tr("Cancelar"), 0, 0, self)
        progress.setWindowTitle(
            {
                file_work.COMPRESS: self.tr("Comprimir"),
                file_work.PREPARE: self.tr("Preparar para enviar"),
                file_work.CLEAN: self.tr("Copia sin anotaciones"),
            }.get(what, self.tr("Contraseña"))
        )
        progress.setMinimumDuration(400)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        # Waited for here, not in an event loop of its own: such a loop ends at
        # once if the application was ever told to quit.
        answer = work.answer()
        while answer is None and not progress.wasCanceled():
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
            time.sleep(0.02)
            answer = work.answer()
        if answer is None:  # «Cancelar»
            self.last_file_work = ("cancelled",)
            work.stop()
            progress.close()
            self.statusBar().showMessage(
                self.tr("Cancelado: no se ha creado la copia."), STATUS_MESSAGE_MS
            )
            return False
        work.stop()
        progress.close()
        self.last_file_work = answer
        if answer[0] == "prepared":
            self._prepared(answer[1], prepare_send.Options.from_text(extra).max_size)
            return True
        if answer[0] == "cleaned":
            self._cleaned(answer[1])
            return True
        if answer[0] == "dynamic_xfa":
            self._dynamic_xfa_cannot_be_prepared()
            return False
        if answer[0] == "done":
            _done, written, before, after = answer
            if what == file_work.COMPRESS:
                message = self.tr("Copia comprimida «{0}»: de {1} a {2}.").format(
                    Path(written).name, compress.size_text(before), compress.size_text(after)
                )
            elif what == file_work.RESTRICT:
                message = self.tr("Copia protegida guardada: «{0}».").format(Path(written).name)
            elif what == file_work.PROTECT:
                message = self.tr("Copia con contraseña guardada: «{0}».").format(
                    Path(written).name
                )
            else:
                message = self.tr("Copia sin contraseña guardada: «{0}».").format(
                    Path(written).name
                )
            self.statusBar().showMessage(message, STATUS_MESSAGE_MS)
            return True
        if answer[0] == "not_smaller":
            self._show_problem(
                self.tr("Comprimir"),
                self.tr(
                    "Este documento ya ocupa casi lo mínimo ({0}): comprimido apenas "
                    "cambiaría, así que no se ha creado la copia."
                ).format(compress.size_text(answer[1])),
            )
            return False
        error = combine.CombineError(answer[-1] if answer[0] == "failed" else "needs password")
        self._combine_failed(
            error,
            {
                file_work.COMPRESS: "comprimir",
                file_work.PREPARE: "preparar para enviar",
                file_work.CLEAN: "copia sin anotaciones",
            }.get(what, "contraseña"),
        )
        return False

    def _export_target(self, suggested: Path, title: str, kinds: str | None = None) -> Path | None:
        """Where the export goes: a file (``kinds`` given) or a folder."""
        if self.export_target_answer is not None:
            chosen = self.export_target_answer(suggested)
        elif kinds is None:
            chosen = QFileDialog.getExistingDirectory(self, title, str(suggested))
        else:
            chosen, _filter = QFileDialog.getSaveFileName(self, title, str(suggested), kinds)
        return Path(chosen).absolute() if chosen else None

    def extract_pages(self, pages: list[int] | None = None, how: dict | None = None) -> bool:
        """«Extraer páginas»: some pages into a new document, which is opened,
        or each one into its own. ``how``: "one_each", "take_away" (from this
        one, afterwards) and "keep_password"."""
        page = self.current_document
        if self.pdf_view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        how = how or {}
        if pages is None and self.show_problem_dialogs:
            document = page.view._document
            dialog = ExtractPagesDialog(
                self,
                self.pdf_view.page_count,
                max(0, self.pdf_view.current_page),
                self._pages_picked(),
                bool(document is not None and document.password),
            )
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return False
                pages = dialog.pages
                how = {
                    "one_each": dialog.one_each,
                    "take_away": dialog.take_away,
                    "keep_password": dialog.keep_password,
                }
            finally:
                dialog.deleteLater()
        elif pages is None:
            pages = self._pages_to_organize()
        if not pages:
            return False
        if not self._with_saved_file(
            page, self.tr("Extraer páginas"), lambda p=pages, h=how: self.extract_pages(p, h)
        ):
            return False
        source = self._source_of(page)
        asked = {"password": source.password if how.get("keep_password", True) else None}
        if how.get("one_each"):
            place = self._export_target(page.path.parent, self.tr("Carpeta para las páginas"))
            if place is None:
                return False
            width = len(str(self.pdf_view.page_count))
            asked["parts"] = [[number] for number in pages]
            asked["names"] = [
                self.tr("{0} - página {1}.pdf").format(page.path.stem, str(n + 1).zfill(width))
                for n in pages
            ]
        else:
            suggested = page.path.with_name(
                f"{page.path.stem} - {pages_text(pages, self.tr).lower()}.pdf"
            )
            target = self._organize_target(
                combine.free_name(suggested), self.tr("Guardar las páginas como")
            )
            if target is None:
                return False
            place = target.parent
            asked |= {"parts": [list(pages)], "names": [target.name], "overwrite": True}
        answer = self._make_documents(
            file_work.SPLIT,
            [source],
            place,
            asked,
            self.tr("Extraer páginas"),
            self.tr("Extrayendo…"),
        )
        if answer is None:
            return False
        if answer[0] != "files":
            self._work_failed(answer, "extraer páginas")
            return False
        if how.get("take_away") and len(pages) < page.view.page_count:
            page.view.delete_pages(sorted(pages))
        if how.get("one_each"):
            message = self.tr("{0} documentos nuevos en «{1}», uno por página.").format(
                len(pages), place.name
            )
        else:
            self.open_document(target)
            message = self.tr("{0} en un documento nuevo: «{1}».").format(
                pages_text(pages, self.tr), target.name
            )
        message = f"{message} {self._limits_note([source])}".strip()
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)
        return True

    @property
    def sheet_kind(self) -> str:
        """The kind of sheet Insertar hoja puts (the last one chosen)."""
        kind = self.settings.get(SHEET_SETTING)
        return kind if kind in sheets.SHEETS else sheets.DEFAULT_SHEET

    def insert_sheet(self, kind: str | None = None) -> bool:
        """Put a sheet to write on after the page being read."""
        if kind is not None and kind in sheets.SHEETS:
            self.settings.set(SHEET_SETTING, kind)
            self.sheet_actions[kind].setChecked(True)
        if not self.pdf_view.page_count:
            self.statusBar().showMessage(
                self.tr("Abre un documento para añadirle hojas."), STATUS_MESSAGE_MS
            )
            return False
        page = self.pdf_view.current_page
        if not self.pdf_view.insert_sheet(self.sheet_kind):
            return False
        self.statusBar().showMessage(
            self.tr("Hoja añadida después de la página {0}. Deshacer (Ctrl+Z) la quita.").format(
                max(page, 0) + 1
            ),
            STATUS_MESSAGE_MS,
        )
        return True

    # ---- favourite tools ---------------------------------------------------

    def _build_favourites_bar(self) -> None:
        """A second, thinner bar in the mode Anotar, with the favourite tools.
        It only takes room once there is one."""
        self.favourites = Favourites.from_setting(self.settings.get(FAVOURITES_SETTING))
        # For the tests: what the question for a name answers (None: cancelled).
        self.ask_favourite_name = self._ask_favourite_name
        self.ask_measure_name = self._ask_measure_name
        self.run_scale_dialog = self._run_scale_dialog
        # For the tests: whether to take pages away, without showing the question.
        self.ask_delete_pages = self._ask_delete_pages
        bar = self.favourites_bar = FavouritesBar(self)
        bar.used.connect(self.use_favourite)
        bar.removed.connect(self.remove_favourite)
        bar.rename_asked.connect(self.rename_favourite)
        bar.moved.connect(self.move_favourite)
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)
        self._show_favourites()

    def favourite_name(self, favourite) -> str:
        """The name of a favourite: the one it was given or what it is."""
        if favourite.name:
            return favourite.name
        kind = favourite.kind
        tool = translate(self._feature_named(kind).name)
        if kind == SHAPE_TOOL:
            tool = self.shape_actions[favourite.shape].text()
        parts = [tool, self.color_menus[kind].swatch_name(favourite.color).lower()]
        if kind == SHAPE_TOOL and favourite.fill:
            parts.append(self.tr("relleno"))
        if kind == SHAPE_TOOL and favourite.dashed:
            parts.append(self.tr("discontinua"))
        named = self.width_actions.get(kind, {})
        if favourite.width in named and favourite.width != WIDTHS[1]:
            parts.append(named[favourite.width].text().lower())
        if kind in SEE_THROUGH_KINDS and favourite.opacity < 0.995:
            parts.append(f"{round(favourite.opacity * 100)} %")
        if kind == TEXT_BOX:
            parts.append(f"{favourite.size:g}")
        return " · ".join(parts)

    def _current_favourite(self) -> int:
        """The favourite that is the tool in hand as it is set now, or -1."""
        if not hasattr(self, "documents"):
            return -1  # the window is still being built
        tool = self.pdf_view.markup_tool
        if tool not in STYLED_KINDS:
            return -1
        return self.favourites.find(favourite_of(self.marker_styles, tool))

    def _show_favourites(self) -> None:
        names = [self.favourite_name(favourite) for favourite in self.favourites]
        self.favourites_bar.show_favourites(self.favourites, names, self._current_favourite())
        self._place_favourites_bar()

    def _place_favourites_bar(self) -> None:
        if hasattr(self, "favourites_bar"):
            in_study = getattr(self, "_mode", None) is Mode.STUDY
            self.favourites_bar.setVisible(
                in_study and not self._full_screen and len(self.favourites) > 0
            )

    def _favourites_changed(self) -> None:
        self.settings.set(FAVOURITES_SETTING, self.favourites.to_setting())
        self._show_favourites()

    def add_favourite(self, kind: str) -> int:
        """Keep a tool, as it is set now, in the bar of favourites.

        Returns where it is in the bar, or -1 if the bar is full.
        """
        favourite = favourite_of(self.marker_styles, kind)
        already = self.favourites.find(favourite)
        index = self.favourites.add(favourite)
        if index < 0:
            message = self.tr(
                "La barra de favoritas está llena ({0}). Quita alguna con el botón derecho."
            ).format(MAX_FAVOURITES)
        elif already >= 0:
            message = self.tr("Ya estaba en favoritas: {0}.").format(self.favourite_name(favourite))
        else:
            message = self.tr("Guardada en favoritas: {0}.").format(self.favourite_name(favourite))
            self._favourites_changed()
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)
        return index

    def use_favourite(self, index: int) -> None:
        """Set a tool the way a favourite has it and take it in hand."""
        if not 0 <= index < len(self.favourites):
            return
        favourite = self.favourites[index]
        apply_to(self.marker_styles, favourite)
        # Choosing its colour is what takes the tool (or marks the selected text).
        self.set_marker_color(favourite.kind, favourite.color)
        self.favourites_bar.set_current(self._current_favourite())

    def remove_favourite(self, index: int) -> None:
        if self.favourites.remove(index):
            self._favourites_changed()

    def move_favourite(self, index: int, by: int) -> None:
        if self.favourites.move(index, by) != index:
            self._favourites_changed()

    def rename_favourite(self, index: int) -> None:
        """Ask for a name for a favourite. An empty one gives back its description."""
        if not 0 <= index < len(self.favourites):
            return
        name = self.ask_favourite_name(self.favourite_name(self.favourites[index]))
        if name is not None and self.favourites.rename(index, name):
            self._favourites_changed()

    def _ask_favourite_name(self, current: str) -> str | None:
        name, accepted = QInputDialog.getText(
            self,
            self.tr("Nombre de la favorita"),
            self.tr("Nombre (vacío: el que pone el programa):"),
            text=current,
        )
        return name if accepted else None

    def _add_text_choices(self, menu: ColorMenu) -> None:
        """Font and size of the text written on the page, under its colours."""
        menu.addSeparator()
        fonts = menu.addMenu(self.tr("Tipo de letra"))
        self.text_font_actions: dict[str, QAction] = {}
        group = QActionGroup(fonts)
        for font, name in (
            (SANS, self.tr("Sin remates (como Arial)")),
            (SERIF, self.tr("Con remates (como Times)")),
            (MONO, self.tr("Máquina de escribir (como Courier)")),
        ):
            action = fonts.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, f=font: self.set_text_font(f))
            group.addAction(action)
            self.text_font_actions[font] = action
        sizes = menu.addMenu(self.tr("Tamaño de letra"))
        self.text_size_actions: dict[int, QAction] = {}
        group = QActionGroup(sizes)
        for size in TEXT_SIZES:
            action = sizes.addAction(str(size))
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, n=size: self.set_text_size(n))
            group.addAction(action)
            self.text_size_actions[size] = action

    def _add_shape_choices(self, menu: ColorMenu) -> None:
        """Which shape is drawn: at the top of the menu of the shapes."""
        self.shape_actions: dict[str, QAction] = {}
        group = QActionGroup(menu)
        first = menu.actions()[0]
        for shape, name in (
            (ARROW, self.tr("Flecha")),
            (DOUBLE_ARROW, self.tr("Flecha doble")),
            (ELBOW, self.tr("Flecha en codo")),
            (LINE, self.tr("Línea")),
            (BOX, self.tr("Recuadro")),
            (OVAL, self.tr("Óvalo")),
            (TRIANGLE, self.tr("Triángulo")),
            (RHOMBUS, self.tr("Rombo")),
            (BRACE, self.tr("Llave { }")),
            (POLYLINE, self.tr("Línea de varios tramos")),
            (POLYGON, self.tr("Polígono")),
            (CLOUD, self.tr("Nube")),
        ):
            action = QAction(shape_icon(shape), name, menu)
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, k=shape: self.set_shape(k))
            group.addAction(action)
            menu.insertAction(first, action)
            self.shape_actions[shape] = action
        self.shape_actions[BRACE].setToolTip(
            self.tr("Arrastrando hacia la derecha sale {, hacia la izquierda }")
        )
        for shape in PATH_SHAPES:
            self.shape_actions[shape].setToolTip(self._path_hint(shape))
        menu.insertSeparator(first)
        self.shape_fill_action = QAction(self.tr("Relleno claro"), menu)
        self.shape_fill_action.setCheckable(True)
        self.shape_fill_action.setToolTip(
            self.tr(
                "Recuadros, óvalos, polígonos, nubes y las demás formas cerradas, rellenas de un "
                "tono claro que deja leer"
            )
        )
        self.shape_fill_action.toggled.connect(self.set_shape_fill)
        menu.insertAction(first, self.shape_fill_action)
        self.shape_dashed_action = QAction(self.tr("Línea discontinua"), menu)
        self.shape_dashed_action.setCheckable(True)
        self.shape_dashed_action.toggled.connect(self.set_shape_dashed)
        menu.insertAction(first, self.shape_dashed_action)
        note = QAction(self.tr("Con Mayús: líneas rectas, cuadrados y círculos"), menu)
        note.setEnabled(False)
        menu.insertAction(first, note)
        menu.insertSeparator(first)

    def _add_width_choices(self, menu: ColorMenu, kind: str) -> None:
        """How thick the line is, under the colours."""
        if not hasattr(self, "width_actions"):
            self.width_actions: dict[str, dict[float, QAction]] = {}
        menu.addSeparator()
        widths = menu.addMenu(self.tr("Grosor"))
        group = QActionGroup(widths)
        names = (self.tr("Fino"), self.tr("Normal"), self.tr("Grueso"), self.tr("Muy grueso"))
        self.width_actions[kind] = {}
        for width, name in zip(WIDTHS, names, strict=True):
            action = widths.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(
                lambda _checked=False, k=kind, w=width: self.set_line_width(k, w)
            )
            group.addAction(action)
            self.width_actions[kind][width] = action

    def set_shape(self, shape: str) -> None:
        """Choose the shape that is drawn (arrow, line, box or oval) and take it."""
        self.marker_styles.set_shape(shape)
        self._line_style_chosen(SHAPE_TOOL)
        if self.pdf_view.markup_tool == SHAPE_TOOL:  # each kind is drawn its way
            self.statusBar().showMessage(self._shape_hint(), STATUS_MESSAGE_MS)

    def _shape_hint(self) -> str:
        """How the shape in hand is drawn."""
        shape = self.marker_styles.shape
        if shape in PATH_SHAPES:
            return self._path_hint(shape)
        return self.tr("Arrastra sobre la página para poner la forma (Esc: dejarlo).")

    def _path_hint(self, shape: str) -> str:
        if shape == CLOUD:
            return self.tr(
                "Arrastra para rodear una zona, o un clic en cada esquina y doble clic al final."
            )
        return self.tr("Un clic en cada esquina y doble clic en la última (Esc: dejarlo).")

    def set_shape_fill(self, fill: bool) -> None:
        """Fill the closed shapes with a light tone, or not."""
        if fill != self.marker_styles.shape_fill:
            self.marker_styles.set_shape_fill(fill)
            self._line_style_chosen(SHAPE_TOOL)

    def set_shape_dashed(self, dashed: bool) -> None:
        """Draw the shapes with a dashed line, or not."""
        if dashed != self.marker_styles.shape_dashed:
            self.marker_styles.set_shape_dashed(dashed)
            self._line_style_chosen(SHAPE_TOOL)

    def set_line_width(self, kind: str, width: float) -> None:
        """Choose how thick the pen or the shapes draw, and take that tool."""
        self.marker_styles.set_width(kind, width)
        self._line_style_chosen(kind)

    def _line_style_chosen(self, kind: str) -> None:
        self.settings.set(MARKERS_SETTING, self.marker_styles.to_setting())
        self._show_marker_styles()
        if self.pdf_view.page_count and self.pdf_view.markup_tool != kind:
            self.use_writing_tool(kind)

    def set_text_font(self, font: str) -> None:
        self.marker_styles.set_text_font(font)
        self._text_style_chosen()

    def set_text_size(self, size: float) -> None:
        self.marker_styles.set_text_size(size)
        self._text_style_chosen()

    def set_text_bold(self, bold: bool) -> None:
        self.marker_styles.set_text_bold(bold)
        self._text_style_chosen()

    def set_text_italic(self, italic: bool) -> None:
        self.marker_styles.set_text_italic(italic)
        self._text_style_chosen()

    def text_style_used(self, look: dict) -> None:
        """The look given to a text while writing it is the one of the next texts."""
        if "color" in look:
            self.marker_styles.set_color(TEXT_BOX, look["color"])
        if "size" in look:
            self.marker_styles.set_text_size(look["size"])
        if "bold" in look:
            self.marker_styles.set_text_bold(look["bold"])
        if "italic" in look:
            self.marker_styles.set_text_italic(look["italic"])
        self.settings.set(MARKERS_SETTING, self.marker_styles.to_setting())
        self._show_marker_styles()

    def keep_look(self, order) -> None:
        """What is put from now on, with the colour and the look of something
        already on the page."""
        styles, look = self.marker_styles, arrange.look_of(order)
        shape = isinstance(order, drawing.AddShape | drawing.AddPath)
        kind = (
            TEXT_BOX
            if isinstance(order, AddTextBox)
            else DRAW
            if isinstance(order, drawing.AddInk)
            else SHAPE_TOOL
            if shape
            else UNDERLINE
            if order.kind == SQUIGGLY
            else order.kind
        )
        styles.set_color(kind, order.color)
        if "opacity" in look:
            styles.set_opacity(kind, look["opacity"])
        if "width" in look:
            styles.set_width(kind, look["width"])
        if shape:
            styles.set_shape_dashed(look["dashed"])
            if "fill" in look:
                styles.set_shape_fill(look["fill"])
        if kind == TEXT_BOX:
            styles.set_text_font(look["font"])
            styles.set_text_size(look["size"])
            styles.set_text_bold(look["bold"])
            styles.set_text_italic(look["italic"])
        self.settings.set(MARKERS_SETTING, styles.to_setting())
        self._show_marker_styles()
        self.statusBar().showMessage(
            self.tr("Los siguientes saldrán con este color y este aspecto."), STATUS_MESSAGE_MS
        )

    def _text_style_chosen(self) -> None:
        self.settings.set(MARKERS_SETTING, self.marker_styles.to_setting())
        self._show_marker_styles()
        if self.pdf_view.page_count and self.pdf_view.markup_tool not in (TEXT_BOX, CALLOUT):
            self.use_writing_tool(TEXT_BOX)

    def _show_marker_styles(self) -> None:
        """Put the styles in the buttons, the menus and every open document."""
        for font, action in self.text_font_actions.items():
            action.setChecked(font == self.marker_styles.text_font)
        for size, action in self.text_size_actions.items():
            action.setChecked(size == self.marker_styles.text_size)
        for shape, action in self.shape_actions.items():
            action.setChecked(shape == self.marker_styles.shape)
        for action, on in (
            (self.shape_fill_action, self.marker_styles.shape_fill),
            (self.shape_dashed_action, self.marker_styles.shape_dashed),
        ):
            action.blockSignals(True)
            action.setChecked(on)
            action.blockSignals(False)
        for kind, actions in self.width_actions.items():
            for width, action in actions.items():
                action.setChecked(width == self.marker_styles.width_of(kind))
        for kind in STYLED_KINDS:
            style = self.marker_styles.of(kind)
            name = translate(self._feature_named(kind).name)
            self.feature_actions[kind].setIcon(icons.marker_icon(kind, style.color))
            menu = self.color_menus[kind]
            menu.set_recent(self.marker_styles.recent)
            menu.set_style(style.color, style.opacity)
            button = self.mode_toolbars[Mode.STUDY].widgetForAction(self.feature_actions[kind])
            button.setAccessibleDescription(
                self.tr("Color de {0}: {1}. La flecha de al lado lo cambia.").format(
                    name, menu.swatch_name(style.color)
                )
            )
        if hasattr(self, "favourites_bar"):
            self.favourites_bar.set_current(self._current_favourite())
        # While the window is being built there are no documents yet.
        pages = [*getattr(self, "documents", []), getattr(self, "_spare", None)]
        for page in pages:
            if page is not None:
                self._give_marker_styles(page.view)

    def _give_marker_styles(self, view: PdfView) -> None:
        for kind in MARKUP_KINDS:  # (the wavy underline has the look of the straight one)
            style = self.marker_styles.of(kind)
            view.markup_colors[kind] = style.color
            view.markup_opacity[kind] = style.opacity
        view.note_color = self.marker_styles.of(NOTE).color
        look = {
            "color": self.marker_styles.of(TEXT_BOX).color,
            "font": self.marker_styles.text_font,
            "size": self.marker_styles.text_size,
            "bold": self.marker_styles.text_bold,
            "italic": self.marker_styles.text_italic,
        }
        before = {
            "color": view.text_color,
            "font": view.text_font,
            "size": view.text_size,
            "bold": view.text_bold,
            "italic": view.text_italic,
        }
        view.text_color, view.text_font = look["color"], look["font"]
        view.text_size, view.text_bold = look["size"], look["bold"]
        view.text_italic = look["italic"]
        changed = {name: value for name, value in look.items() if value != before[name]}
        if changed:
            view.text_style_given(**changed)  # a text being written takes it at once
        pen, shapes = self.marker_styles.of(DRAW), self.marker_styles.of(SHAPE_TOOL)
        view.draw_color, view.draw_opacity = pen.color, pen.opacity
        view.draw_width = self.marker_styles.width_of(DRAW)
        view.shape_color, view.shape_opacity = shapes.color, shapes.opacity
        view.shape_width = self.marker_styles.width_of(SHAPE_TOOL)
        view.choose_shape(self.marker_styles.shape)
        view.shape_fill = self.marker_styles.shape_fill
        view.shape_dashed = self.marker_styles.shape_dashed

    def set_marker_color(self, kind: str, color: tuple[float, float, float]) -> None:
        """Choose the colour of a marking tool and use it at once.

        Like choosing a marker from the case: the selected text gets marked
        with it or, with nothing selected, the marker stays in hand.
        """
        self.marker_styles.set_color(kind, color)
        self.settings.set(MARKERS_SETTING, self.marker_styles.to_setting())
        self._show_marker_styles()
        view = self.pdf_view
        if view.page_count == 0:
            return
        if kind == UNDERLINE and view.markup_tool == SQUIGGLY:
            kind = SQUIGGLY  # the same tool, the wavy way
        if kind not in MARKUP_KINDS:
            writing = kind == TEXT_BOX and view.markup_tool == CALLOUT
            if view.markup_tool != kind and not writing:
                self.use_writing_tool(kind)
        elif view.has_selection:
            view.mark_selection(kind)
        elif view.markup_tool != kind:
            self.use_marker(kind)
        self._refresh_edit_actions()

    def set_marker_opacity(self, kind: str, opacity: float) -> None:
        self.marker_styles.set_opacity(kind, opacity)
        self.settings.set(MARKERS_SETTING, self.marker_styles.to_setting())
        self._show_marker_styles()

    @property
    def toolbar_icons_only(self) -> bool:
        return self._toolbar_icons_only

    def set_toolbar_icons_only(self, icons_only: bool, remember: bool = True) -> None:
        """Show the tools with their names (the default) or only their drawings.

        Without names the bar is lower and the document gets more room; the
        name of every tool is still in its tooltip and for screen readers.
        """
        self._toolbar_icons_only = icons_only
        style = (
            Qt.ToolButtonStyle.ToolButtonIconOnly
            if icons_only
            else Qt.ToolButtonStyle.ToolButtonTextUnderIcon
        )
        for toolbar in self.mode_toolbars.values():
            toolbar.setToolButtonStyle(style)
            toolbar.setIconSize(QSize(22, 22) if icons_only else QSize(20, 20))
            for action in toolbar.actions():
                button = toolbar.widgetForAction(action)
                if isinstance(button, QToolButton) and not action.isSeparator():
                    button.setMinimumWidth(MIN_BUTTON_HEIGHT if icons_only else 0)
        self.favourites_bar.set_icons_only(icons_only)
        if remember:
            self.settings.set(TOOLBAR_SETTING, TOOLBAR_ICONS if icons_only else TOOLBAR_NAMES)

    def _build_menus(self) -> None:
        # Works in every mode, like the other shortcuts of the window.
        self.initial_size_action = QAction(self.tr("Tamaño inicial"), self)
        self.initial_size_action.setShortcut(QKeySequence("Ctrl+0"))
        self.initial_size_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.initial_size_action.triggered.connect(lambda _c=False: self.pdf_view.fit_comfortable())
        self.addAction(self.initial_size_action)
        file_menu = self.menuBar().addMenu(self.tr("&Archivo"))
        self.open_menu_action = QAction(self.tr("&Abrir…"), self)
        self.open_menu_action.setShortcut(self.feature_actions["open"].shortcut())
        self.open_menu_action.triggered.connect(self.choose_and_open)
        # The shortcut lives here: a tool bar button only answers while its mode is shown.
        self.feature_actions["open"].setShortcut(QKeySequence())
        file_menu.addAction(self.open_menu_action)
        file_menu.addAction(self.feature_actions["new_document"])
        self.recent_menu = file_menu.addMenu(self.tr("Abrir &recientes"))
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        self.close_tab_action = QAction(self.tr("&Cerrar pestaña"), self)
        self.close_tab_action.setShortcut(QKeySequence("Ctrl+W"))
        self.close_tab_action.triggered.connect(lambda _checked=False: self.close_document())
        self.next_tab_action = QAction(self.tr("Pestaña &siguiente"), self)
        self.next_tab_action.setShortcut(QKeySequence("Ctrl+Tab"))
        self.next_tab_action.triggered.connect(lambda _checked=False: self.step_tab(1))
        self.previous_tab_action = QAction(self.tr("Pestaña a&nterior"), self)
        self.previous_tab_action.setShortcut(QKeySequence("Ctrl+Shift+Tab"))
        self.previous_tab_action.triggered.connect(lambda _checked=False: self.step_tab(-1))
        self.reopen_tab_action = QAction(self.tr("Volver a abrir la pestaña &cerrada"), self)
        self.reopen_tab_action.setShortcut(QKeySequence("Ctrl+Shift+T"))
        self.reopen_tab_action.setStatusTip(
            self.tr("Abrir otra vez el último documento que se cerró, en su página")
        )
        self.reopen_tab_action.triggered.connect(lambda _checked=False: self.reopen_closed_tab())
        for action in (
            self.close_tab_action,
            self.reopen_tab_action,
            self.next_tab_action,
            self.previous_tab_action,
        ):
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
            self.addAction(action)
            file_menu.addAction(action)
        file_menu.addSeparator()
        self.save_action = QAction(self.tr("&Guardar"), self)
        self.save_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Save))
        self.save_action.triggered.connect(lambda _checked=False: self.save_document())
        self.save_as_action = QAction(self.tr("Guardar c&omo…"), self)
        self.save_as_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.save_as_action.triggered.connect(lambda _checked=False: self.save_document_as())
        for action in (self.save_action, self.save_as_action):
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
            self.addAction(action)
            file_menu.addAction(action)
        self.revert_action = QAction(self.tr("&Volver a como estaba al abrirlo"), self)
        self.revert_action.setStatusTip(
            self.tr("Quitar de una vez todos los cambios hechos desde que se abrió el documento")
        )
        self.revert_action.setEnabled(False)
        self.revert_action.triggered.connect(lambda _checked=False: self.revert_document())
        file_menu.addAction(self.revert_action)
        self.print_action = QAction(self.tr("&Imprimir…"), self)
        self.print_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Print))
        self.print_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.print_action.triggered.connect(lambda _checked=False: self.print_document())
        self.addAction(self.print_action)
        file_menu.addAction(self.print_action)
        file_menu.addAction(self.feature_actions["print_poster"])
        self.email_action = QAction(self.tr("Enviar por &correo…"), self)
        self.email_action.setStatusTip(self.tr("Abrir un correo nuevo con el documento adjunto"))
        self.email_action.triggered.connect(lambda _checked=False: self.send_by_mail())
        file_menu.addAction(self.email_action)
        self.clean_copy_action = QAction(self.tr("Guardar una copia &sin anotaciones…"), self)
        self.clean_copy_action.setStatusTip(
            self.tr("Una copia limpia para pasarla a otra persona; tu documento no cambia")
        )
        self.clean_copy_action.triggered.connect(lambda _checked=False: self.save_clean_copy())
        file_menu.addAction(self.clean_copy_action)
        self.properties_action = QAction(self.tr("&Propiedades del documento…"), self)
        self.properties_action.setStatusTip(
            self.tr("Título, autor, versión, tamaño de página, letras y protección")
        )
        self.properties_action.triggered.connect(lambda _checked=False: self.show_properties())
        file_menu.addAction(self.properties_action)
        self.sign_many_action = QAction(self.tr("&Firmar varios documentos…"), self)
        self.sign_many_action.setStatusTip(
            self.tr("Firmar con certificado muchos documentos de una vez")
        )
        self.sign_many_action.triggered.connect(lambda _checked=False: self.sign_many())
        file_menu.addAction(self.feature_actions["sign_close"])
        file_menu.addAction(self.sign_many_action)
        self.many_files_action = QAction(self.tr("&Varios archivos a la vez…"), self)
        self.many_files_action.setStatusTip(
            self.tr("Comprimir, convertir o reconocer el texto de muchos archivos de una vez")
        )
        self.many_files_action.triggered.connect(lambda _checked=False: self.do_many_files())
        file_menu.addAction(self.many_files_action)
        file_menu.addAction(self.feature_actions["task_list"])
        file_menu.addSeparator()
        self.versions_action = QAction(self.tr("Versiones &anteriores…"), self)
        self.versions_action.setStatusTip(
            self.tr("Ver o restaurar cómo estaba el documento antes de guardarlo")
        )
        self.versions_action.setEnabled(False)
        self.versions_action.triggered.connect(lambda _checked=False: self.choose_version())
        file_menu.addAction(self.versions_action)
        self.recover_discarded_action = QAction(self.tr("Recuperar cambios &descartados…"), self)
        self.recover_discarded_action.setStatusTip(
            self.tr("Volver a poner cambios que no se guardaron al cerrar")
        )
        self.recover_discarded_action.triggered.connect(
            lambda _checked=False: self.choose_discarded_changes()
        )
        file_menu.addAction(self.recover_discarded_action)
        file_menu.addSeparator()
        self.settings_action = QAction(self.tr("A&justes…"), self)
        self.settings_action.setShortcut(QKeySequence("Ctrl+,"))
        self.settings_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        # On a Mac, Ajustes and Salir go to the program's own menu (Cmd+, and
        # Cmd+Q, task 7.3); Salir still asks about the changes not saved.
        on_a_mac = sys.platform == "darwin"
        self.settings_action.setMenuRole(
            QAction.MenuRole.PreferencesRole if on_a_mac else QAction.MenuRole.NoRole
        )
        self.settings_action.triggered.connect(lambda _checked=False: self.open_settings())
        self.addAction(self.settings_action)
        file_menu.addAction(self.settings_action)
        file_menu.addSeparator()
        self.quit_action = QAction(self.tr("&Salir"), self)
        if on_a_mac:
            self.quit_action.setMenuRole(QAction.MenuRole.QuitRole)
            self.quit_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Quit))
        self.quit_action.triggered.connect(self.close)
        file_menu.addAction(self.quit_action)

        self.search_action = QAction(self.tr("Buscar en el documento"), self)
        self.search_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Find))
        self.search_action.triggered.connect(self.show_search)
        self.addAction(self.search_action)

        edit_menu = self.menuBar().addMenu(self.tr("&Editar"))
        self.undo_action = QAction(self.tr("&Deshacer"), self)
        self.undo_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Undo))
        self.undo_action.triggered.connect(lambda _checked=False: self.undo())
        self.redo_action = QAction(self.tr("&Rehacer"), self)
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.redo_action.triggered.connect(lambda _checked=False: self.redo())
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)
        edit_menu.addSeparator()
        self.copy_action = QAction(self.tr("&Copiar"), self)
        self.copy_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Copy))
        self.copy_action.triggered.connect(lambda _checked=False: self.copy())
        edit_menu.addAction(self.copy_action)
        self.paste_action = QAction(self.tr("&Pegar"), self)
        self.paste_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Paste))
        self.paste_action.triggered.connect(lambda _checked=False: self.paste())
        # A picture copied in another program can be pasted too.
        QApplication.clipboard().dataChanged.connect(self._clipboard_changed)
        edit_menu.addAction(self.paste_action)
        self.duplicate_action = QAction(self.tr("D&uplicar anotación"), self)
        self.duplicate_action.setShortcut(QKeySequence("Ctrl+D"))
        self.duplicate_action.triggered.connect(lambda _checked=False: self.duplicate_picked())
        edit_menu.addAction(self.duplicate_action)
        self.delete_action = QAction(self.tr("&Borrar anotación"), self)
        self.delete_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Delete))
        self.delete_action.triggered.connect(lambda _checked=False: self.delete_picked())
        edit_menu.addAction(self.delete_action)
        self.select_all_action = QAction(self.tr("&Seleccionar todo"), self)
        self.select_all_action.setShortcut(QKeySequence(QKeySequence.StandardKey.SelectAll))
        self.select_all_action.triggered.connect(lambda _checked=False: self.pdf_view.select_all())
        edit_menu.addAction(self.select_all_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.search_action)
        edit_menu.addAction(self.feature_actions["replace"])
        edit_menu.addAction(self.feature_actions["find_data"])
        form_menu = edit_menu.addMenu(self.tr("&Formulario"))
        self.form_work.add_to_menu(form_menu)

        view_menu = self.menuBar().addMenu(self.tr("&Ver"))
        self.mode_actions: dict[Mode, QAction] = {}
        mode_group = QActionGroup(self)
        for number, mode in enumerate(MODES, start=1):
            action = QAction(self.tr("Modo {0}").format(translate(mode.value)), self)
            action.setCheckable(True)
            action.setShortcut(QKeySequence(f"Ctrl+{number}"))
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
            action.triggered.connect(lambda _checked=False, m=mode: self.set_mode(m))
            mode_group.addAction(action)
            view_menu.addAction(action)
            self.mode_actions[mode] = action

        view_menu.addSeparator()
        self.full_screen_action = QAction(self.tr("&Pantalla completa"), self)
        self.full_screen_action.setCheckable(True)
        self.full_screen_action.setShortcut(QKeySequence("F11"))
        self.full_screen_action.triggered.connect(lambda _checked=False: self.toggle_full_screen())
        self.go_to_page_action = QAction(self.tr("&Ir a página…"), self)
        self.go_to_page_action.setShortcut(QKeySequence("Ctrl+G"))
        self.go_to_page_action.triggered.connect(lambda _checked=False: self.go_to_page())
        self.bookmark_action = QAction(self.tr("Poner un &marcador aquí"), self)
        self.bookmark_action.setShortcut(QKeySequence("Ctrl+M"))
        self.bookmark_action.triggered.connect(lambda _checked=False: self.add_bookmark())
        self.rotate_view_action = QAction(self.tr("&Girar vista"), self)
        self.rotate_view_action.setShortcut(QKeySequence("Ctrl+R"))
        self.rotate_view_action.triggered.connect(
            lambda _checked=False: self.pdf_view.rotate_view()
        )
        self.go_back_action = QAction(self.tr("&Volver a donde estabas"), self)
        self.go_back_action.triggered.connect(lambda _checked=False: self.go_back())
        self.go_forward_action = QAction(self.tr("Ir adelante &otra vez"), self)
        self.go_forward_action.triggered.connect(lambda _checked=False: self.go_forward())
        self.side_panel_action = QAction(
            self.tr("Panel &lateral (miniaturas, índice y anotaciones)"), self
        )
        self.side_panel_action.setCheckable(True)
        self.side_panel_action.setShortcut(QKeySequence("F4"))
        self.side_panel_action.triggered.connect(lambda _checked=False: self.toggle_side_panel())
        self.reading_cursor_action = QAction(self.tr("Cursor de &lectura"), self)
        self.reading_cursor_action.setCheckable(True)
        self.reading_cursor_action.setShortcut(QKeySequence("F7"))
        self.reading_cursor_action.setToolTip(
            self.tr(
                "Como en Edge y Chrome (F7): moverse por el texto de la página con las "
                "flechas y seleccionar con Mayús. Lo usan VoiceOver y los demás lectores "
                "de pantalla para leer el documento."
            )
            if sys.platform == "darwin"
            else self.tr(
                "Como en Edge y Chrome (F7): moverse por el texto de la página con las "
                "flechas y seleccionar con Mayús. Lo usan Orca y los demás lectores "
                "de pantalla para leer el documento."
            )
            if sys.platform.startswith("linux")
            else self.tr(
                "Como en Edge y Chrome (F7): moverse por el texto de la página con las "
                "flechas y seleccionar con Mayús. Lo usan NVDA y los demás lectores "
                "de pantalla para leer el documento."
            )
        )
        self.reading_cursor_action.triggered.connect(self.choose_reading_cursor)
        self._screen_reader_seen = QAccessible.isActive()
        self.reading_cursor_action.setChecked(
            reading.cursor_wanted(self.settings, self._screen_reader_seen)
        )
        for action in (
            self.side_panel_action,
            self.reading_cursor_action,
            self.full_screen_action,
            self.go_to_page_action,
            self.bookmark_action,
            self.go_back_action,
            self.go_forward_action,
            self.rotate_view_action,
        ):
            # They must also answer while the menu bar is hidden (full screen).
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
            self.addAction(action)
            view_menu.addAction(action)

        view_menu.addSeparator()
        size_menu = view_menu.addMenu(self.tr("&Tamaño en pantalla"))
        for feature_id in ("zoom_in", "zoom_out", "fit_comfortable", "fit_width", "fit_page"):
            size_menu.addAction(self.feature_actions[feature_id])
        view_menu.addSeparator()
        view_menu.addAction(self.feature_actions["read_aloud"])
        self.read_aloud_pause_action = QAction(self.tr("Pausar o seguir le&yendo"), self)
        self.read_aloud_pause_action.setStatusTip(
            self.tr("Parar un momento la lectura en voz alta, o seguir desde donde iba")
        )
        self.read_aloud_pause_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.read_aloud_pause_action.triggered.connect(
            lambda _checked=False: self.pause_read_aloud()
        )
        self.addAction(self.read_aloud_pause_action)
        view_menu.addAction(self.read_aloud_pause_action)
        view_menu.addAction(self.feature_actions["only_text"])
        view_menu.addAction(self.feature_actions["auto_scroll"])
        view_menu.addAction(self.feature_actions["word_count"])
        view_menu.addSeparator()
        view_menu.addAction(self.feature_actions["translate"])
        view_menu.addSeparator()
        view_menu.addAction(self.feature_actions["beside"])
        view_menu.addAction(self.feature_actions["two_pages"])
        self.cover_alone_action = QAction(self.tr("Portada &aparte"), self)
        self.cover_alone_action.setCheckable(True)
        self.cover_alone_action.setToolTip(
            self.tr("Con dos páginas, la primera va sola, como la portada de un libro")
        )
        self.cover_alone_action.triggered.connect(self.toggle_cover_alone)
        view_menu.addAction(self.cover_alone_action)
        view_menu.addAction(self.feature_actions["hide_annotations"])
        view_menu.addAction(self.feature_actions["layers"])
        theme_menu = view_menu.addMenu(self.tr("&Tema"))
        theme_group = QActionGroup(self)
        names = {
            Theme.SYSTEM: self.tr("Como el sistema"),
            Theme.LIGHT: self.tr("Claro"),
            Theme.DARK: self.tr("Oscuro"),
        }
        for theme, name in names.items():
            action = QAction(name, self)
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, t=theme: self.set_theme(t))
            theme_group.addAction(action)
            theme_menu.addAction(action)
            self.theme_actions[theme] = action
        paper_menu = view_menu.addMenu(self.tr("Pap&el de las páginas"))
        paper_group = QActionGroup(self)
        papers = {
            Paper.WHITE: self.tr("Blanco"),
            Paper.SEPIA: self.tr("Sepia (modo lectura)"),
            Paper.NIGHT: self.tr("Noche"),
        }
        for paper, name in papers.items():
            action = QAction(name, self)
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, p=paper: self.set_paper(p))
            paper_group.addAction(action)
            paper_menu.addAction(action)
            self.paper_actions[paper] = action

        self._build_tools_menu()

        help_menu = self.menuBar().addMenu(self.tr("A&yuda"))
        self.help_action = QAction(self.tr("&Manual de ayuda…"), self)
        self.help_action.setStatusTip(self.tr("Qué hace el programa y cómo se usa cada función"))
        self.help_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.help_action.triggered.connect(lambda _checked=False: self.open_help())
        help_menu.addAction(self.help_action)

        self.finder_action = QAction(self.tr("Buscar una función…"), self)
        self.finder_action.setShortcut(QKeySequence("Ctrl+K"))
        self.finder_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.finder_action.triggered.connect(self.open_command_palette)
        help_menu.addAction(self.finder_action)

        self.check_updates_action = QAction(self.tr("Buscar &versiones nuevas…"), self)
        self.check_updates_action.triggered.connect(lambda _checked=False: self.check_for_updates())
        help_menu.addAction(self.check_updates_action)

        help_menu.addSeparator()
        self.copy_report_action = QAction(self.tr("Copiar informe de error"), self)
        self.copy_report_action.setStatusTip(
            self.tr("Copia los últimos errores para que puedas pegarlos donde quieras")
        )
        self.copy_report_action.triggered.connect(self.copy_error_report)
        help_menu.addAction(self.copy_report_action)

        self.test_error_action = QAction(self.tr("Provocar un error de prueba"), self)
        self.test_error_action.setStatusTip(
            self.tr("Solo en versiones de prueba: comprueba que los errores se registran")
        )
        self.test_error_action.triggered.connect(self.raise_test_error)
        self.test_error_action.setVisible(running_from_source_or_test_build())
        help_menu.addAction(self.test_error_action)

        help_menu.addSeparator()
        self.support_action = QAction(self.tr("A&poyar el proyecto…"), self)
        self.support_action.setStatusTip(
            self.tr(
                "Papiro PDF es gratis y lo seguirá siendo. Abre en el navegador cómo "
                "ayudar, si quieres: una donación, contarlo o avisar de un fallo"
            )
        )
        self.support_action.triggered.connect(lambda _checked=False: self.open_support_page())
        help_menu.addAction(self.support_action)
        self.about_action = QAction(self.tr("&Acerca de {0}").format(APP_NAME), self)
        self.about_action.setMenuRole(QAction.MenuRole.AboutRole)
        self.about_action.triggered.connect(lambda _checked=False: self.show_about())
        help_menu.addAction(self.about_action)

        # The same menus, behind the "Menú" button. The classic bar stays hidden:
        # its row is given to the document.
        self.main_menu = QMenu(self.menu_button)
        for top_action in self.menuBar().actions():
            self.main_menu.addAction(top_action)
        self.menu_button.setMenu(self.main_menu)
        self.menuBar().hide()
        # A shortcut only works while its action belongs to something in view.
        waiting = list(self.menuBar().actions())
        while waiting:
            action = waiting.pop()
            if action.menu() is not None:
                waiting.extend(action.menu().actions())
            elif not action.shortcut().isEmpty() and action not in self.actions():
                self.addAction(action)

    def _build_tools_menu(self) -> None:
        """«Herramientas»: every function by what one wants to do, whatever
        the mode in front (audit V.18)."""
        tools_menu = self.menuBar().addMenu(self.tr("&Herramientas"))
        self.tool_menus: list[QMenu] = []
        for title, features in TOOL_MENUS:
            menu = tools_menu.addMenu(translate(title))
            menu.setToolTipsVisible(True)
            shown: dict[str, QAction] = {}
            for feature_id in features:
                if feature_id == "-":
                    menu.addSeparator()
                    continue
                feature = self._feature_named(feature_id)
                # Not the action of the button: this one goes to its mode too.
                action = QAction(translate(feature.name), self)
                action.setIcon(self.feature_actions[feature_id].icon())
                action.triggered.connect(lambda _c=False, f=feature: self._use_from_menu(f))
                menu.addAction(action)
                shown[feature_id] = action
            menu.aboutToShow.connect(lambda shown=shown: self._refresh_tools_menu(shown))
            self.tool_menus.append(menu)

    def _refresh_tools_menu(self, shown: dict[str, QAction]) -> None:
        """Say what the buttons say now: name, tip, key, and if it is on."""
        for feature_id, action in shown.items():
            like = self.feature_actions[feature_id]
            keys = self._said_keys.get(feature_id)
            # A plain letter is only a hint: said as the key of a menu it would
            # look as if it worked everywhere.
            key = f"\t{key_hint(keys[0])}" if keys and not shortcuts.is_plain(keys[0]) else ""
            action.setText(like.text() + key)
            action.setIcon(like.icon())
            action.setToolTip(like.toolTip())
            action.setEnabled(like.isEnabled())
            action.setCheckable(like.isCheckable())
            action.setChecked(like.isChecked())

    def _use_from_menu(self, feature: Feature) -> None:
        """A function chosen in «Herramientas»: its bar comes to sight, with
        its colours and choices (reading needs none)."""
        if feature.mode is not Mode.READ and feature.mode is not self._mode:
            self.set_mode(feature.mode)
        self.run_feature(feature)

    def _build_welcome(self) -> QWidget:
        """The page shown while no document is open."""
        self.welcome_logo = QLabel()
        self.welcome_logo.setFixedSize(84, 84)
        self.welcome_logo.setPixmap(icons.logo_pixmap(84, self.devicePixelRatioF()))

        title = QLabel(APP_NAME)
        title.setObjectName("welcomeTitle")
        tagline = QLabel(
            self.tr("Lee, anota, rellena y firma tus PDF.\nTodo se queda en tu ordenador.")
        )
        tagline.setObjectName("welcomeTagline")
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.open_button = QPushButton(self.tr("Abrir un PDF"))
        self.open_button.setObjectName("primaryButton")
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_button.setMinimumHeight(48)
        self.open_button.setToolTip(
            self.tr("Abrir un PDF, un Word u otro documento del ordenador (Ctrl+O)")
        )
        self.open_button.clicked.connect(self.choose_and_open)
        drop = QLabel(self.tr("o arrastra un PDF hasta esta ventana"))
        drop.setObjectName("welcomeDrop")

        hints = QGridLayout()
        hints.setHorizontalSpacing(10)
        hints.setVerticalSpacing(8)
        for row, (keys, what) in enumerate(
            (
                ("Ctrl+K", self.tr("Buscar cualquier función por su nombre")),
                ("Ctrl+F", self.tr("Buscar palabras dentro del documento")),
                ("Ctrl+1 … 4", self.tr("Cambiar de modo: leer, anotar, firmar, organizar")),
                ("F1", self.tr("Ayuda: qué sabe hacer el programa y cómo")),
            )
        ):
            key = QLabel(i18n.mac_keys(keys) if i18n.MAC_KEYS else keys)
            key.setObjectName("keyCap")
            key.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text = QLabel(what)
            text.setObjectName("keyHint")
            hints.addWidget(key, row, 0, Qt.AlignmentFlag.AlignRight)
            hints.addWidget(text, row, 1, Qt.AlignmentFlag.AlignLeft)

        self.welcome_card = QFrame()
        self.welcome_card.setObjectName("welcomeCard")
        self.welcome_card.setFixedWidth(560)
        card = QVBoxLayout(self.welcome_card)
        card.setContentsMargins(48, 40, 48, 36)
        card.setSpacing(0)
        centre = Qt.AlignmentFlag.AlignHCenter
        card.addWidget(self.welcome_logo, 0, centre)
        card.addSpacing(14)
        card.addWidget(title, 0, centre)
        card.addSpacing(4)
        card.addWidget(tagline, 0, centre)
        card.addSpacing(26)
        card.addWidget(self.open_button, 0, centre)
        card.addSpacing(8)
        card.addWidget(drop, 0, centre)
        self.welcome_recent = QWidget()
        self.welcome_recent.setObjectName("welcomeRecent")
        recent_layout = QVBoxLayout(self.welcome_recent)
        recent_layout.setContentsMargins(0, 22, 0, 0)
        recent_layout.setSpacing(2)
        card.addWidget(self.welcome_recent)
        card.addSpacing(28)
        card.addLayout(hints)
        card.setAlignment(hints, centre)

        build = QLabel(BUILD_LABEL)
        build.setObjectName("welcomeBuild")
        build.setVisible(bool(BUILD_LABEL))

        # Shown on purpose: when testing a build it proves the PDF engine and Qt
        # were packaged correctly, and where the data is kept.
        if is_portable():
            data_text = self.tr("Versión portátil. Los datos se guardan junto al programa: {0}")
        else:
            data_text = self.tr("Carpeta de datos del programa: {0}")
        details = QLabel(
            self.tr("Versión {0} · Motor PDF (PyMuPDF) {1} · Qt {2}").format(
                __version__, engine_version(), qVersion()
            )
            + "\n"
            + data_text.format(data_dir())
        )
        details.setObjectName("welcomeDetails")
        details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        central = QWidget()
        central.setObjectName("welcome")
        central.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(central)
        layout.addStretch(3)
        layout.addWidget(self.welcome_card, 0, centre)
        layout.addSpacing(16)
        layout.addWidget(build, 0, centre)
        layout.addSpacing(6)
        layout.addWidget(details, 0, centre)
        layout.addStretch(4)
        # It scrolls when it does not fit: its height was the least the window
        # could have, and on a laptop the bottom of it fell outside the screen.
        scroll = QScrollArea()
        scroll.setObjectName("welcomeScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(central)
        scroll.setMinimumWidth(central.minimumSizeHint().width())
        return scroll

    # ---- behaviour ----------------------------------------------------

    @property
    def mode(self) -> Mode:
        return self._mode

    def _refresh_welcome_recent(self) -> None:
        """The last few documents, one click away on the welcome page."""
        layout = self.welcome_recent.layout()
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        recent = self.history.recent()[:WELCOME_RECENT]
        self.welcome_recent.setVisible(bool(recent))
        if not recent:
            return
        heading = QLabel(self.tr("Abiertos hace poco"))
        heading.setObjectName("welcomeRecentTitle")
        layout.addWidget(heading)
        for path in recent:
            button = QPushButton(path.name)
            button.setObjectName("recentButton")
            button.setIcon(icons.icon("go_to_page", icons.MUTED))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(MIN_BUTTON_HEIGHT)
            button.setToolTip(str(path))
            button.clicked.connect(lambda _checked=False, p=path: self.open_document(p))
            layout.addWidget(button)

    def set_mode(self, mode: Mode) -> None:
        """Show the tools of ``mode`` and hide those of the other modes."""
        self._mode = mode
        if self.documents:
            if self.current_document.mode is not mode:
                self._leave_tool_behind(mode)
            self.current_document.mode = mode
            if mode is not Mode.ORGANIZE:
                self.current_document.narrow_side_panel()
            if mode not in (Mode.READ, Mode.STUDY):
                self.pdf_view.close_text_only()  # filling and arranging are done on the pages
        for other, toolbar in self.mode_toolbars.items():
            toolbar.setVisible(other is mode and not self._full_screen)
        self.tools_bar.setVisible(not self._full_screen)
        self._place_favourites_bar()
        self.mode_actions[mode].setChecked(True)
        index = MODES.index(mode)
        if self.mode_tabs.currentIndex() != index:
            self.mode_tabs.blockSignals(True)
            self.mode_tabs.setCurrentIndex(index)
            self.mode_tabs.blockSignals(False)

    def _leave_tool_behind(self, mode: Mode) -> None:
        """Changing mode keeps what is being written, and lets go of a tool
        whose button is not in the bar of ``mode``: it went on working (a click
        opened a text to be edited) with nothing in sight to say so."""
        view = self.pdf_view
        if view.note_panel is not None:
            view.close_note_panel(keep=True)
        if view.markup_tool and mode not in MODES_OF_TOOLS.get(view.markup_tool, (Mode.STUDY,)):
            view.set_markup_tool("")

    @property
    def theme(self) -> Theme:
        return self._theme

    def set_theme(self, theme: Theme, remember: bool = True) -> None:
        """Change the colours. ``remember`` saves the choice for next time."""
        self._theme = theme
        apply_theme(theme)
        self.theme_actions[theme].setChecked(True)
        if remember:
            self.settings.set(THEME_SETTING, theme.value)

    @property
    def paper(self) -> Paper:
        return self._paper

    def set_paper(self, paper: Paper, remember: bool = True) -> None:
        """Change the tone of the pages on screen (white, sepia or night)."""
        self._paper = paper
        theme_module.set_paper(paper)
        self.paper_actions[paper].setChecked(True)
        for page in [*self.documents, self._spare]:
            page.view.viewport().update()
            if page.view.text_only is not None:
                page.view.text_only.refresh_paper()
        if remember:
            self.settings.set(PAPER_SETTING, paper.value)
        self._refresh_toggles()

    def toggle_reading_mode(self) -> None:
        """Warm paper for long hours of reading; again, back to white."""
        reading = self._paper is not Paper.SEPIA
        self.set_paper(Paper.SEPIA if reading else Paper.WHITE)
        message = (
            self.tr("Modo lectura: papel en tono cálido. Pulsa otra vez para volver al blanco.")
            if reading
            else self.tr("Papel blanco, como es el documento.")
        )
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)

    def open_settings(self) -> SettingsDialog:
        """Show the settings window. Returned so that tests can use it."""
        dialog = SettingsDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()
        return dialog

    def open_support_page(self) -> None:
        """How to help: a section of the project page (donations are voluntary)."""
        QDesktopServices.openUrl(QUrl(about.SUPPORT_URL))

    def show_support_button(self, show: bool, remember: bool = False) -> None:
        self.support_button.setVisible(show)
        if remember:
            self.settings.set(SUPPORT_BUTTON_SETTING, show)

    def show_about(self) -> AboutDialog:
        """The window with the version, the licence and the software used."""
        dialog = AboutDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()
        return dialog

    # ---- new versions --------------------------------------------------

    def check_for_updates(self) -> None:
        """Asked by hand: look for a new version now and say what was found."""
        self.statusBar().showMessage(self.tr("Buscando versiones nuevas…"), STATUS_MESSAGE_MS)
        self.updater.check(by_hand=True)

    def _new_version_found(self, release: Release) -> None:
        self.update_banner.offer(release, self.updater.can_install)

    def _no_new_version(self, answered: bool) -> None:
        if answered:
            text = self.tr("Tienes la última versión ({0}).").format(self.updater.current_version)
        else:
            text = self.tr("No se ha podido consultar. Comprueba tu conexión a internet.")
        self.statusBar().showMessage(text, STATUS_MESSAGE_MS)

    def _skip_new_version(self) -> None:
        if self.updater.release is not None:
            self.updater.skip(self.updater.release)

    def update_now(self) -> None:
        """Download the new version; when it is ready the program restarts with it."""
        release = self.updater.release
        if release is None:
            return
        if not self.updater.start_update(release):
            self.update_banner.open_page()  # from the source code: nothing to replace
            return
        self.update_banner.downloading(0)

    def _update_progress(self, percent: int) -> None:
        self.update_banner.downloading(percent)

    def _update_failed(self, cancelled: bool) -> None:
        if cancelled:
            if self.updater.release is not None:
                self.update_banner.offer(self.updater.release, self.updater.can_install)
            return
        self.update_banner.problem(
            self.tr("No se ha podido descargar la versión nueva. Sigues con la de siempre.")
        )

    def _update_ready(self, command: list) -> None:
        """Everything is downloaded and checked: close, and let the new version in."""
        self.update_banner.installing()
        self.after_exit_command = [str(part) for part in command]
        self.close()
        if self._saving_to_close:
            return  # saving first; the program closes and installs when that is done
        if self.isVisible():  # closing was refused (something pending): do not install
            self.after_exit_command = None
            if self.updater.release is not None:
                self.update_banner.offer(self.updater.release, self.updater.can_install)

    # ---- printing -------------------------------------------------------

    # ---- marking text, undo and redo -------------------------------------

    def use_marker(self, kind: str) -> None:
        """Highlight, underline or strike out.

        With text selected, it is marked at once. With nothing selected, the
        marker stays in hand: every text selected from then on gets marked,
        until the button is pressed again (or Esc).
        """
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            self._refresh_edit_actions()
            return
        if view.has_selection:
            view.mark_selection(kind)
        elif view.markup_tool == kind:
            view.set_markup_tool("")
            self.statusBar().showMessage(self.tr("Rotulador guardado."), STATUS_MESSAGE_MS)
        else:
            view.set_markup_tool(kind)
            self.statusBar().showMessage(
                self.tr("{0}: selecciona texto y queda marcado. Esc para dejarlo.").format(
                    translate(self._feature_named(kind).name)
                ),
                STATUS_MESSAGE_MS,
            )
        self._refresh_edit_actions()

    def use_writing_tool(self, kind: str) -> None:
        """Notes, text, pen, shapes or eraser: taken in hand, to use on the page.

        With the notes or the text, a click starts one there; the pen and the
        shapes draw while the button is held; the eraser takes away what it is
        passed over. It stays in hand until the button is pressed again (or Esc).
        """
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
        elif view.markup_tool == kind:
            view.set_markup_tool("")
        else:
            view.clear_selection()
            view.set_markup_tool(kind)
            hints = {
                NOTE: self.tr("Haz clic donde quieras la nota (Esc: dejarlo)."),
                TEXT_BOX: self.tr("Haz clic donde quieras escribir (Esc: dejarlo)."),
                DRAW: self.tr("Dibuja sobre la página con el botón pulsado (Esc: dejarlo)."),
                CALLOUT: self.tr(
                    "Arrastra desde lo que señalas hasta donde irá el texto (Esc: dejarlo)."
                ),
                SHAPE_TOOL: self._shape_hint(),
                ERASER: self.tr(
                    "Pasa por encima de un dibujo, una marca o una nota para borrarlo "
                    "(Esc: dejarlo)."
                ),
            }
            self.statusBar().showMessage(hints[kind], STATUS_MESSAGE_MS)
        self._refresh_edit_actions()

    # ---- measuring on a plan ----------------------------------------------

    def measure(self, kind: str = "") -> None:
        """«Medir»: distances, perimeters and areas at the scale of the plan.

        The panel «Medidas» opens beside it, with what to measure, the scale
        and the list. Pressed again (with no kind said), it is put down.
        """
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            self._refresh_edit_actions()
            return
        tool = view.measure_tool
        again = view.markup_tool == MEASURE_TOOL and not tool.calibrating
        if again and kind in ("", tool.kind):
            view.set_markup_tool("")
            self._refresh_edit_actions()
            return
        if kind:
            tool.choose(kind)
        view.clear_selection()
        view.set_annotations_shown(True)
        view.set_markup_tool(MEASURE_TOOL)
        self.show_side_panel(Tab.MEASURES, remember=False)
        view.setFocus()
        self.statusBar().showMessage(self._measure_hint(), STATUS_MESSAGE_MS * 2)
        self._refresh_edit_actions()

    def _measure_hint(self) -> str:
        tool = self.pdf_view.measure_tool
        if tool.calibrating:
            return self.tr("Un clic en cada extremo de algo que sepas cuánto mide (Esc: dejarlo).")
        if tool.kind == DISTANCE:
            return self.tr(
                "Un clic en cada extremo (Mayús: recto; Ctrl: sin ajustarse a las líneas)."
            )
        return self.tr(
            "Un clic en cada esquina y doble clic en la última (Mayús: recto; Esc: dejarlo)."
        )

    def ask_scale(self, asked: Asked | None = None) -> bool:
        """Ask for the scale of the page: when it is needed to know what was
        just measured (``asked``), or to change it. Returns whether it was given."""
        view = self.pdf_view
        if view.page_count == 0:
            return False
        page = asked.page if asked is not None else view.current_page
        if not 0 <= page < view.page_count:
            return False
        tool = view.measure_tool
        dialog = ScaleDialog(
            view.page_size_of(page),
            view.page_count,
            asked.length if asked is not None else 0.0,
            tool.scale_at(page),
            self.settings.get(MEASURE_SCALE_SETTING),
            has_measures=bool(self.side_panel.measures.entries),
            known_first=asked is not None and not asked.keep,
            parent=self,
        )
        choice = self.run_scale_dialog(dialog)
        if choice is None:
            if dialog.wants_to_measure:
                tool.calibrate()
                view.set_markup_tool(MEASURE_TOOL)
                self.statusBar().showMessage(self._measure_hint(), STATUS_MESSAGE_MS * 3)
                self._refresh_edit_actions()
            return False
        self.settings.set(MEASURE_SCALE_SETTING, dialog.to_setting())
        pages = range(view.page_count) if choice.every_page else (page,)
        tool.answer(asked, choice.scale, pages, choice.remeasure)
        return True

    @staticmethod
    def _run_scale_dialog(dialog: ScaleDialog) -> ScaleChoice | None:
        dialog.exec()
        return dialog.choice

    def name_measure(self, item) -> bool:
        """Say what a measure is («Salón»): it is written with its number.
        ``item``: the one on the page, or its entry in the list."""
        order = item.order if isinstance(item, Entry) else self.pdf_view._order_of(item)
        if not isinstance(order, AddMeasure):
            self.statusBar().showMessage(
                self.tr("Esa medida es de otro programa: aquí no se le puede cambiar el nombre."),
                STATUS_MESSAGE_MS,
            )
            return False
        title = self.ask_measure_name(order.title)
        if title is None or tidy_title(title) == order.title:
            return False
        return self.pdf_view.do(Replace(order, replace(order, title=tidy_title(title))))

    def _ask_measure_name(self, current: str) -> str | None:
        name, accepted = QInputDialog.getText(
            self,
            self.tr("Nombre de la medida"),
            self.tr("Qué es, por ejemplo «Salón» (vacío: sin nombre):"),
            text=current,
        )
        return name if accepted else None

    def _remove_measures(self, entries) -> None:
        orders = tuple(Remove(entry.order) for entry in entries)
        if orders:
            self.pdf_view.do(orders[0] if len(orders) == 1 else Together(orders))

    def _measuring_changed(self, view: PdfView) -> None:
        """What is measured, its colour or its size was changed: the same in
        every document, and the next time."""
        tool = view.measure_tool
        look = {
            "kind": tool.kind,
            "color": to_hex(tool.color),
            "times": round(tool.times, 3),
            "snap": tool.snapping,
        }
        usual = {"kind": DISTANCE, "color": to_hex(MEASURE_COLOR), "times": 1.0, "snap": True}
        if self.settings.get(MEASURE_SETTING, usual) == look:
            return
        self.settings.set(MEASURE_SETTING, look)
        for page in self.documents:
            if page.view is not view:
                self._give_measuring(page.view)

    def _give_measuring(self, view: PdfView) -> None:
        look = self.settings.get(MEASURE_SETTING)
        if not isinstance(look, dict):
            return
        tool = view.measure_tool
        if look.get("kind") in MEASURES:
            tool.kind = look["kind"]
        tool.color = from_hex(look.get("color")) or tool.color
        times = look.get("times")
        if isinstance(times, int | float) and not isinstance(times, bool):
            tool.times = max(MIN_TIMES, min(MAX_TIMES, float(times)))
        tool.snapping = look.get("snap") is not False
        tool.changed.emit()

    def copy(self) -> None:
        """Copy the annotation that is picked or, without one, the selected text."""
        view = self.pdf_view
        if view.picked_item() is None:
            view.copy_selection()
        elif not view.copy_picked():
            self.statusBar().showMessage(
                self.tr("Una marca sobre el texto no se puede copiar: va con sus palabras."),
                STATUS_MESSAGE_MS,
            )
        self._refresh_edit_actions()

    def _clipboard_changed(self) -> None:
        view = self.pdf_view
        self.paste_action.setEnabled(view.page_count > 0 and view.can_paste())

    def add_image(self, paths: list[str] | None = None, at: QPoint | None = None) -> bool:
        """«Poner imagen»: pictures of files put on the page in sight (at a
        place of the document's window, if they were dropped there), as wide
        as they are seen on the screen. The last one stays picked."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        paths = self.add_image_answer if paths is None else paths
        if paths is None:
            endings = " ".join(f"*.{kind}" for kind in page_orders.IMAGE_TYPES)
            paths, _filter = QFileDialog.getOpenFileNames(
                self,
                self.tr("Elegir la imagen que quieres poner"),
                "",
                self.tr("Imágenes ({0})").format(endings),
            )
        put = 0
        for path in paths:
            picture = picture_input.from_file(path)
            if picture is not None and view.put_image(picture, at, put):
                put += 1
        if put < len(paths):
            self.statusBar().showMessage(
                self.tr("No se ha podido leer esa imagen."), STATUS_MESSAGE_MS
            )
        elif put:
            self._image_put()
        return put > 0

    def _image_put(self) -> None:
        self.statusBar().showMessage(
            self.tr(
                "Imagen puesta: arrástrala a su sitio y tira de una esquina para cambiar el "
                "tamaño (Supr la quita)."
            ),
            STATUS_MESSAGE_MS * 2,
        )

    def paste(self) -> None:
        """Put what was copied last, a picture or an annotation, where the
        pointer is, or on the page in sight."""
        view = self.pdf_view
        pointer = view.viewport().mapFromGlobal(QCursor.pos())
        at = pointer if view.viewport().underMouse() else None
        picture = picture_input.has_pictures(QApplication.clipboard().mimeData())
        if not view.paste_wanted(at):
            self.statusBar().showMessage(
                self.tr("No hay nada que pegar: copia antes una imagen o una anotación."),
                STATUS_MESSAGE_MS,
            )
        elif picture:
            self._image_put()

    def duplicate_picked(self) -> None:
        if not self.pdf_view.duplicate_picked():
            self.statusBar().showMessage(
                self.tr("Elige antes una nota, un texto o un dibujo haciendo clic en él."),
                STATUS_MESSAGE_MS,
            )

    def delete_picked(self) -> None:
        if not self.pdf_view.remove_picked():
            self.statusBar().showMessage(
                self.tr("Elige antes una anotación haciendo clic en ella."), STATUS_MESSAGE_MS
            )

    @staticmethod
    def _feature_named(feature_id: str) -> Feature:
        return next(feature for feature in FEATURES if feature.id == feature_id)

    def undo(self) -> None:
        if not self.pdf_view.undo():
            self.statusBar().showMessage(self.tr("No hay nada que deshacer."), STATUS_MESSAGE_MS)

    def redo(self) -> None:
        if not self.pdf_view.redo():
            self.statusBar().showMessage(self.tr("No hay nada que rehacer."), STATUS_MESSAGE_MS)

    def revert_document(self) -> int:
        """ "Volver a como estaba al abrirlo": take back every change of this session.

        Nothing is lost for good: Rehacer brings them back one by one, and the
        PDF itself does not change until it is saved. Returns how many changes.
        """
        count = self.pdf_view.undo_all()
        if count == 0:
            self.statusBar().showMessage(
                self.tr("El documento ya está como al abrirlo."), STATUS_MESSAGE_MS
            )
        else:
            self.statusBar().showMessage(
                self.tr("Documento como estaba al abrirlo. Rehacer (Ctrl+Y) devuelve los cambios."),
                STATUS_MESSAGE_MS,
            )
        return count

    def _edit_state_changed(self, page: DocumentPage) -> None:
        if page is self.current_document:
            self._refresh_edit_actions()

    def _refresh_edit_actions(self) -> None:
        """Undo and redo light up when there is something; the marker in hand stays pressed."""
        view = self.pdf_view
        for action in (self.undo_action, self.feature_actions["undo"]):
            action.setEnabled(view.can_undo)
        for action in (self.redo_action, self.feature_actions["redo"]):
            action.setEnabled(view.can_redo)
        self.revert_action.setEnabled(view.can_undo)
        picked = view.picked_item()
        self.delete_action.setEnabled(picked is not None)
        self.duplicate_action.setEnabled(picked is not None and picked.kind not in MARKUP_KINDS)
        if view.markup_tool == FORM_TOOL:  # a field of the form is picked instead
            field = view.form_designer.picked()
            self.delete_action.setEnabled(field is not None and not field.locked)
            self.duplicate_action.setEnabled(field is not None and field.editable)
        self.paste_action.setEnabled(view.page_count > 0 and view.can_paste())
        if hasattr(self, "favourites_bar"):
            self.favourites_bar.set_current(self._current_favourite())
        for kind in (*STYLED_KINDS, SQUIGGLY, CALLOUT, ERASER):
            action = self.feature_actions[kind]
            action.setCheckable(True)
            action.setChecked(view.markup_tool == kind)
        stamping = self.feature_actions["stamps"]
        stamping.setCheckable(True)
        stamping.setChecked(view.markup_tool == "stamp")
        signing = self.feature_actions["sign_drawn"]
        signing.setCheckable(True)
        signing.setChecked(view.markup_tool == SIGN_TOOL)
        covering = self.feature_actions["redact"]
        covering.setCheckable(True)
        covering.setChecked(view.markup_tool == REDACT_TOOL)
        snapping = self.feature_actions["snapshot"]
        snapping.setCheckable(True)
        snapping.setChecked(view.markup_tool == SNAPSHOT_TOOL)
        imaging = self.feature_actions["edit_images"]
        imaging.setCheckable(True)
        imaging.setChecked(view.markup_tool == IMAGE_TOOL)
        ruling = self.feature_actions["edit_shapes"]
        ruling.setCheckable(True)
        ruling.setChecked(view.markup_tool == RULES_TOOL)
        writing = self.feature_actions["edit_text"]
        writing.setCheckable(True)
        writing.setChecked(view.markup_tool == PARAGRAPH_TOOL)
        forming = self.feature_actions["create_form"]
        forming.setCheckable(True)
        forming.setChecked(view.markup_tool == FORM_TOOL)
        typing = self.feature_actions["type_text"]
        typing.setCheckable(True)
        typing.setChecked(view.markup_tool == TEXT_BOX)
        two = self.feature_actions["two_pages"]
        two.setCheckable(True)
        two.setChecked(view.two_pages)
        if hasattr(self, "cover_alone_action"):
            self.cover_alone_action.setChecked(view.cover_alone)
            self.cover_alone_action.setEnabled(view.two_pages)
        review = self.feature_actions["review"]
        review.setCheckable(True)
        review.setChecked(view.review)
        self._refresh_toggles()

    def _refresh_toggles(self) -> None:
        """Every button that is pressed once to turn something on and again
        to turn it off says the truth (R.15).

        Two ways, as Word, Adobe and Edge do: a function named by what it is
        (a mode, a panel, a way of seeing) stays pressed, with a tick in the
        menus, while it is on; a function named by a verb that goes one way
        («Ocultar anotaciones») changes its name to the way it goes now
        («Mostrar anotaciones»).
        """
        if not hasattr(self, "_paper") or not hasattr(self, "auto_scroll_bar"):
            return  # still being built
        view = self.pdf_view
        opened = bool(self.documents) and view.page_count > 0
        panel_open = opened and self.side_panel.isVisible() and not self._full_screen
        pressed = {
            "thumbnails": panel_open and self.side_panel.tab is Tab.THUMBNAILS,
            "outline": panel_open and self.side_panel.tab is Tab.OUTLINE,
            "annotations": panel_open and self.side_panel.tab is Tab.ANNOTATIONS,
            "measure": opened and view.markup_tool == MEASURE_TOOL,
            "layers": panel_open and self.side_panel.tab is Tab.LAYERS,
            "reading_mode": self._paper is Paper.SEPIA,
            "translate": opened and not self.translate_panel.isHidden(),
            "read_aloud": opened and self.read_aloud_bar.is_open,
            "only_text": opened and view.text_only is not None,
            "auto_scroll": opened and self.auto_scroll_bar.is_open,
            "fullscreen": self._full_screen,
        }
        for feature_id, on in pressed.items():
            action = self.feature_actions[feature_id]
            action.setCheckable(True)
            action.setChecked(on)
        hidden = opened and not view.annotations_shown
        self._say_state(
            "hide_annotations",
            self.tr("Mostrar anotaciones") if hidden else self.tr("Ocultar anotaciones"),
            self.tr("Volver a ver tus subrayados, notas y dibujos") if hidden else "",
        )
        beside = self.beside.page is not None
        self._say_state(
            "beside",
            self.tr("Dejar de ver dos documentos") if beside else translate("Ver dos documentos"),
            self.tr("Quitar el documento de la derecha, sin cerrarlo") if beside else "",
        )

    def _say_state(self, feature_id: str, name: str, tip: str) -> None:
        """Give a function the name (and the tip, "" for its own) of what it
        will do if pressed now."""
        action = self.feature_actions[feature_id]
        action.setText(name)
        if self._live_tips.get(feature_id, "") != tip:
            self._live_tips[feature_id] = tip
            self._say_key(feature_id, self._said_keys.get(feature_id, []))

    def take_snapshot_tool(self) -> bool:
        """«Capturar zona»: drag a box on the page and it is copied as a
        picture. The button again (or Esc) leaves it."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if view.markup_tool == SNAPSHOT_TOOL:
            view.set_markup_tool("")
            self._refresh_edit_actions()
            return False
        view.clear_selection()
        view.set_markup_tool(SNAPSHOT_TOOL)
        self.statusBar().showMessage(
            self.tr("Arrastra un recuadro sobre lo que quieras copiar como imagen (Esc: dejarlo)."),
            STATUS_MESSAGE_MS,
        )
        self._refresh_edit_actions()
        return True

    # ---- «Crear formulario» (R.9) ----------------------------------------------

    def create_form(self) -> bool:
        """«Crear formulario»: the fields of the document are shown to be
        picked, moved and changed, and new ones are put from the bar over the
        pages. On a document without fields its gaps are looked for at once
        (Ajustes → Formularios). The button again, «Terminar» or Esc leave it."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if view.markup_tool == FORM_TOOL:
            view.set_markup_tool("")
            self._refresh_edit_actions()
            return False
        view.clear_selection()
        view.form_designer.settings = self.settings
        view.set_markup_tool(FORM_TOOL)
        self.statusBar().showMessage(
            self.tr(
                "Elige en la barra qué campo poner y haz clic donde va. Con «Seleccionar», "
                "un clic elige un campo para moverlo o cambiarlo."
            ),
            STATUS_MESSAGE_MS * 2,
        )
        view.form_designer.find_on_start()
        self._refresh_edit_actions()
        return True

    def change_form_field(self, answer=None) -> bool:
        """«Cambiar…» the picked field of the form: what it is like, in a window.
        ``answer``: for the tests, the FieldSpec the window would give."""
        view = self.pdf_view
        designer = view.form_designer
        field = designer.picked()
        if field is None or not field.editable:
            self.statusBar().showMessage(
                self.tr("Elige antes un campo haciendo clic en él."), STATUS_MESSAGE_MS
            )
            return False
        if answer is None:
            from app.core.form_design import RADIO
            from app.ui.field_dialog import FieldDialog

            groups = sorted(name for name, kind in (designer.names or {}).items() if kind == RADIO)
            dialog = FieldDialog(
                field.spec, designer.taken_names(), groups, designer.kind_names(), self
            )
            if dialog.exec() != dialog.DialogCode.Accepted or dialog.spec is None:
                return False
            answer = dialog.spec
        return designer.change_picked(answer)

    def try_form(self) -> None:
        """«Probar»: leave «Crear formulario» and fill the form, to see it work."""
        view = self.pdf_view
        view.set_markup_tool("")
        self._refresh_edit_actions()
        self.statusBar().showMessage(
            self.tr(
                "Rellena el formulario para probarlo. Deshacer (Ctrl+Z) quita lo escrito; "
                "«Crear formulario» vuelve a la barra."
            ),
            STATUS_MESSAGE_MS * 2,
        )

    def _form_gaps_found(self, count: int) -> None:
        if count:
            text = self.tr(
                "Se han puesto {count} campos en los huecos. Revísalos: Supr quita el "
                "elegido y Deshacer (Ctrl+Z) los quita todos."
            ).format(count=count)
        else:
            text = self.tr(
                "No se han encontrado huecos. Pon los campos a mano: elige en la barra qué "
                "es y haz clic donde va."
            )
        self.statusBar().showMessage(text, STATUS_MESSAGE_MS * 2)

    def take_image_tool(self) -> bool:
        """«Editar imágenes»: the pictures of the document get a frame; one
        is picked with a click, dragged, resized by a corner, taken away
        (Supr) or swapped (right button). The button again (or Esc) leaves it."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if view.markup_tool == IMAGE_TOOL:
            view.set_markup_tool("")
            self._refresh_edit_actions()
            return False
        view.clear_selection()
        view.set_markup_tool(IMAGE_TOOL)
        self.statusBar().showMessage(
            self.tr(
                "Haz clic en una imagen para elegirla: arrástrala, tira de una esquina o usa "
                "su barra para girarla, recortarla o sustituirla (Esc: dejarlo)."
            ),
            STATUS_MESSAGE_MS * 2,
        )
        self._refresh_edit_actions()
        return True

    def take_shape_editor(self) -> bool:
        """«Editar líneas y recuadros»: the ones of the document itself are
        picked with a click, and moved, stretched, recoloured or taken away.
        The button again (or Esc) leaves it."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if view.markup_tool == RULES_TOOL:
            view.set_markup_tool("")
            self._refresh_edit_actions()
            return False
        view.clear_selection()
        view.set_markup_tool(RULES_TOOL)
        self.statusBar().showMessage(
            self.tr(
                "Haz clic en una línea o un recuadro del documento. Doble clic: todo lo que "
                "está unido, como una tabla (Esc: dejarlo)."
            ),
            STATUS_MESSAGE_MS * 2,
        )
        self._refresh_edit_actions()
        return True

    def _no_shape_here(self, why: str) -> None:
        if why == MANY:
            message = self.tr(
                "Esta página tiene un dibujo con miles de trazos (un mapa o un plano): sus "
                "líneas no se pueden cambiar una a una."
            )
        else:
            message = self.tr(
                "En esta página no hay líneas ni recuadros que se puedan cambiar. Los de una "
                "página escaneada son parte de la foto."
            )
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS * 2)

    def swap_picked_image(self, path=None) -> bool:
        """«Sustituir la imagen…»: choose a picture file and put it where the
        picked one is. A phone photo is put as it is seen (turned by its
        note, EXIF)."""
        view = self.pdf_view
        if view.image_tool.picked() is None:
            return False
        if path is None:
            path = self.swap_image_answer
        if path is None:
            folder = str(self.current_document.path.parent) if self.current_document.path else ""
            chosen, _filter = QFileDialog.getOpenFileName(
                self,
                self.tr("Elegir la imagen nueva"),
                folder,
                self.tr("Imágenes (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp)"),
            )
            if not chosen:
                return False
            path = chosen
        picture = picture_file_bytes(path)
        if picture is None:
            self.statusBar().showMessage(
                self.tr("No se ha podido leer esa imagen."), STATUS_MESSAGE_MS
            )
            return False
        if not view.image_tool.swap(picture):
            return False
        self.statusBar().showMessage(
            self.tr("Imagen sustituida. Deshacer (Ctrl+Z) la deja como estaba."),
            STATUS_MESSAGE_MS,
        )
        return True

    def _picture_taken(self, copy: bool, picture) -> None:
        """«Copiar la imagen» and «Guardar la imagen…», with the right button."""
        shown = QImage()
        if picture is None or (copy and not shown.loadFromData(picture.data)):
            self.statusBar().showMessage(
                self.tr("No se ha podido leer esa imagen."), STATUS_MESSAGE_MS
            )
            return
        if copy:
            buffer = QBuffer()
            buffer.setData(QByteArray(picture.data))
            buffer.open(QBuffer.OpenModeFlag.ReadOnly)
            reader = QImageReader(buffer)
            reader.setAutoTransform(True)  # a photo lying down with a note (EXIF)
            QApplication.clipboard().setImage(reader.read())
            self.statusBar().showMessage(
                self.tr("Imagen copiada. Pégala donde quieras con Ctrl+V."), STATUS_MESSAGE_MS
            )
            return
        page = self.current_document
        folder = page.path.parent if page is not None and page.path is not None else Path.home()
        stem = page.path.stem if page is not None and page.path is not None else ""
        name = self.tr("{0} - imagen").format(stem) if stem else self.tr("imagen")
        target = self._export_target(
            combine.free_name(folder / f"{name}.{picture.kind}"),
            self.tr("Guardar la imagen"),
            self.tr("Imágenes (*.{0})").format(picture.kind),
        )
        if target is None:
            return
        if target.suffix.lower() not in (f".{picture.kind}", ".jpeg"):
            target = target.with_name(f"{target.name}.{picture.kind}")
        try:
            target.write_bytes(picture.data)
        except OSError as error:
            self._combine_failed(combine.CombineError(str(error)), "guardar imagen")
            return
        self.statusBar().showMessage(
            self.tr("Guardado «{0}».").format(target.name), STATUS_MESSAGE_MS
        )

    def _no_image_here(self) -> None:
        self.statusBar().showMessage(
            self.tr(
                "En esta página no hay imágenes que se puedan cambiar (puede que formen "
                "parte de un dibujo)."
            ),
            STATUS_MESSAGE_MS,
        )

    def _area_captured(self, picture) -> None:
        QApplication.clipboard().setImage(picture)
        self.statusBar().showMessage(
            self.tr(
                "Zona copiada como imagen ({0} × {1}). Pégala donde quieras con Ctrl+V."
            ).format(picture.width(), picture.height()),
            STATUS_MESSAGE_MS,
        )

    def add_margin(self) -> bool:
        """Ask where and how much blank room to add for notes, and add it."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        choice = self.margin_answer
        if choice is None:
            dialog = MarginDialog(remembered_margin(self.settings), max(view.current_page, 0), self)
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.choice is None:
                return False
            choice = dialog.choice
        remember_margin(self.settings, choice)
        if not view.add_margin(*choice.room(), every_page=choice.every_page):
            self.statusBar().showMessage(
                self.tr("No cabe más margen: la página sería demasiado grande."), STATUS_MESSAGE_MS
            )
            return False
        return True

    def crop_pages(self) -> bool:
        """«Recortar páginas»: ask what to cut and from which pages, and cut it."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        choice = self.crop_answer
        if choice is None:
            dialog = CropDialog(
                max(view.current_page, 0),
                view.page_count,
                self.settings.get(CROP_SETTING),
                self,
                view.page_sizes(),
            )
            stop = self._draw_for(dialog)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted or dialog.choice is None:
                    return False
                choice = dialog.choice
                self.settings.set(CROP_SETTING, dialog.remembered())
            finally:
                stop()
                dialog.deleteLater()
        self.statusBar().showMessage(self.tr("Recortando…"))
        view.crop_pages(choice.pages, choice.how)
        return True

    def _draw_for(self, dialog) -> Callable[[], None]:
        """Draw for ``dialog`` the pages it asks for (``picture_wanted``, a
        page; ``set_picture``). Gives how to stop."""
        view, sizes = self.pdf_view, self.pdf_view.page_sizes()

        def want(number: int) -> None:
            longest = max(sizes[number].width, sizes[number].height, 1.0)
            view.want_print_pages([number], PRINT_PREVIEW_PIXELS / longest, True)

        def came(drawn) -> None:
            dialog.set_picture(drawn.page, picture_of(drawn))

        dialog.picture_wanted.connect(want)
        view.print_page_ready.connect(came)
        dialog.refresh()

        def stop() -> None:
            view.print_page_ready.disconnect(came)
            view.want_print_pages([], 1.0)

        return stop

    def _cropped(self, count: int) -> None:
        if count == 0:
            text = self.tr(
                "No hay nada que recortar: las páginas ya están así, o se quedarían "
                "demasiado pequeñas."
            )
        elif count == 1:
            text = self.tr("1 página recortada. Deshacer (Ctrl+Z) la deja como estaba.")
        else:
            text = self.tr("{0} páginas recortadas. Deshacer (Ctrl+Z) las deja como estaban.")
            text = text.format(count)
        self.statusBar().showMessage(text, STATUS_MESSAGE_MS)

    def put_page_marks(self) -> bool:
        """«Números de página y marca de agua»: ask what to put, showing how
        it looks, and put it (or take away the ones there are)."""
        view = self.pdf_view
        page = self.current_document
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        document = view._document
        dialog = PageMarksDialog(
            self,
            view.document_path,
            document.password if document is not None else None,
            view.page_count,
            view.has_page_marks(),
            self.settings.get(PAGE_MARKS_SETTING),
            page.path.stem if page.path is not None else "",
        )
        if self.page_marks_answer is not None:
            go_on = self.page_marks_answer(dialog)
        else:
            go_on = dialog.exec() == QDialog.DialogCode.Accepted
        order = dialog.order()
        choice, several = dialog.remembered_choice(), dialog.several_wanted
        if go_on and not dialog.removing:
            self.settings.set(PAGE_MARKS_SETTING, choice)
        dialog.deleteLater()
        if several:  # «En varios documentos…»: the same, with this one in the list
            here = page.converted_from or page.path
            return self.do_many_files(many_files.MARKS, [here] if here else [], choice)
        if not go_on:
            return False
        if not view.put_page_marks(order):
            return False
        self.statusBar().showMessage(
            self.tr("Quitados los números y la marca de agua.")
            if order.empty
            else self.tr("Puesto. Se guarda en el PDF al guardar; Deshacer lo quita."),
            STATUS_MESSAGE_MS,
        )
        return True

    def export_summary(self) -> bool:
        """Ask where to save the summary of the document (PDF or Word) and make it."""
        view = self.pdf_view
        source = view.document_path
        if view.page_count == 0 or source is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        view.finish_writing()  # what is being written goes in too
        target = self.summary_target
        if target is None:
            word = self.settings.get(SUMMARY_FORMAT_SETTING) == "docx"
            pdf_filter = self.tr("Documento PDF (*.pdf)")
            word_filter = self.tr("Documento de Word (*.docx)")
            suggested = source.with_name(
                self.tr("{0} - resumen").format(source.stem) + (".docx" if word else ".pdf")
            )
            chosen, picked = QFileDialog.getSaveFileName(
                self,
                self.tr("Guardar el resumen como"),
                str(suggested),
                f"{pdf_filter};;{word_filter}",
                word_filter if word else pdf_filter,
            )
            if not chosen:
                return False
            target = Path(chosen)
            if target.suffix.lower() not in (".pdf", ".docx"):
                target = target.with_name(
                    target.name + (".docx" if picked == word_filter else ".pdf")
                )
        target = Path(target)
        if target.suffix.lower() not in (".pdf", ".docx"):
            target = target.with_name(target.name + ".pdf")
        if target.resolve() == source.resolve():
            self._show_problem(
                self.tr("Elige otro nombre"),
                self.tr("El resumen no puede ocupar el lugar del documento."),
            )
            return False
        index = self.index_of_document(target)
        if index >= 0 and self.documents[index].view.modified:
            # A summary made before, still open, is replaced only when nothing is lost.
            self._show_problem(
                self.tr("Elige otro nombre"),
                self.tr(
                    "«{0}» está abierto y tiene cambios sin guardar: el resumen no puede "
                    "ocupar su lugar."
                ).format(target.name),
            )
            return False
        self.settings.set(
            SUMMARY_FORMAT_SETTING, "docx" if target.suffix.lower() == ".docx" else "pdf"
        )
        view.summary_listed.connect(
            lambda entries, v=view, t=target: self._summary_came(v, t, entries),
            Qt.ConnectionType.SingleShotConnection,
        )
        self.statusBar().showMessage(self.tr("Preparando el resumen…"), STATUS_MESSAGE_MS)
        view.want_summary()
        return True

    def _summary_came(self, view: PdfView, target: Path, entries: object) -> None:
        """The annotations came back: write the summary where it was asked."""
        if view.document_path is None:
            return
        made = summary_of(
            view.document_path.stem,
            entries,
            color_naming.name_of,
            {
                "title": self.tr("Resumen de {0}"),
                "made": self.tr("Lo subrayado y anotado, página a página."),
                "page": self.tr("Página {0}"),
                HIGHLIGHT: self.tr("Resaltado"),
                UNDERLINE: self.tr("Subrayado"),
                SQUIGGLY: self.tr("Subrayado ondulado"),
                STRIKEOUT: self.tr("Tachado"),
                NOTE: self.tr("Nota"),
                TEXT_BOX: self.tr("Texto"),
                "picture": self.tr("(sobre una imagen: míralo en la página)"),
                "empty": self.tr("Este documento no tiene nada subrayado ni anotado."),
            },
        )
        index = self.index_of_document(target)
        if index >= 0:
            if self.documents[index].view.modified:
                return  # changed since it was asked: it is not replaced
            self._close_page(self.documents[index])  # the old summary, opened again below
        try:
            if target.suffix.lower() == ".docx":
                write_docx(made, target)
            else:
                write_pdf(made, target)
        except Exception as error:  # a locked file, no room, no permission…
            self._show_problem(
                self.tr("No se ha podido guardar el resumen"),
                self.tr("Prueba con otro nombre o en otra carpeta. ({0})").format(error),
            )
            return
        self.statusBar().showMessage(
            self.tr("Resumen guardado: {0}").format(target.name), STATUS_MESSAGE_MS
        )
        if self.open_exported:
            if target.suffix.lower() == ".pdf":
                self.open_document(target)  # in a tab of its own
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def show_library(self) -> LibraryWindow:
        """The syllabus library: every topic of a folder, searched all at once."""
        if self.library is None:
            self.library = LibraryWindow(self)
        self.library.show()
        self.library.raise_()
        self.library.activateWindow()
        if not self.library.folder and self.library_asks_folder:
            self.library.choose_folder()
        return self.library

    def open_from_library(self, path: str | Path, page: int, query: str = "") -> bool:
        """Open a topic found in the library at the page of the result."""
        if not self.open_document(path):
            return False
        view = self.pdf_view
        if query:
            self.search_box.setText(query)
            self.search_dock.show()
            self.search_panel.box.setText(query)  # its results are marked on the pages
        view.scroll_to_page(page)
        view.setFocus()
        return True

    def toggle_review(self) -> None:
        """Cover what is highlighted and underlined, to try to remember it, or stop."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            self._refresh_edit_actions()
            return
        view.set_review(not view.review)
        if view.review and view.document_path is not None:
            self.history.mark_reviewed(view.document_path)  # the library shows it
        self.statusBar().showMessage(
            self.tr(
                "Modo repaso: lo resaltado y subrayado está tapado. Haz clic en un trozo "
                "para verlo y otra vez para taparlo. Esc para salir."
            )
            if view.review
            else self.tr("Modo repaso terminado."),
            STATUS_MESSAGE_MS,
        )

    def toggle_two_pages(self) -> None:
        """«Dos páginas»: the pages two by two, like an open book, or one under
        the other again."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            self._refresh_edit_actions()
            return
        view.set_two_pages(not view.two_pages)

    def toggle_cover_alone(self) -> None:
        """«Portada aparte»: with two pages, the first one by itself."""
        view = self.pdf_view
        view.set_two_pages(view.two_pages, cover_alone=not view.cover_alone)
        self._two_pages_changed(view)

    def _two_pages_changed(self, view: PdfView) -> None:
        """Remember the way of seeing the pages for the documents opened later."""
        self.settings.set(TWO_PAGES_SETTING, {"on": view.two_pages, "cover": view.cover_alone})
        self._refresh_edit_actions()

    def _give_two_pages(self, view: PdfView) -> None:
        wanted = self.settings.get(TWO_PAGES_SETTING)
        if isinstance(wanted, dict):
            view.set_two_pages(bool(wanted.get("on")), bool(wanted.get("cover", True)))

    def toggle_annotations(self) -> None:
        """See the document clean, or with what was put on it again."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            self._refresh_edit_actions()
            return
        view.set_annotations_shown(not view.annotations_shown)
        self.statusBar().showMessage(
            self.tr("Anotaciones a la vista.")
            if view.annotations_shown
            else self.tr(
                "Anotaciones ocultas: no se ha borrado nada. Para pasar el documento sin "
                "ellas: Archivo → «Guardar una copia sin anotaciones»."
            ),
            STATUS_MESSAGE_MS,
        )
        self._refresh_toggles()

    def _edit_failed(self, details: str) -> None:
        if details.startswith("replace:"):
            message = (
                self.tr("Ese texto no está en el documento: no se ha cambiado nada.")
                if details.startswith(NOWHERE)
                else reason_said(ACROSS)
            )
        elif details.startswith("text_edit:"):
            message = self._correction_failed(details)
        elif "no text" in details:
            message = self.tr("No se ha podido hacer el cambio: ahí no hay texto que marcar.")
        elif "text is not in the document" in details:
            message = self.tr("Ese texto no está en el documento: no se ha tapado nada.")
        elif "not in this document" in details:
            # Something of another program taken away and then saved: it is no
            # longer in the file. The copy kept before saving still has it.
            message = self.tr(
                "No se puede deshacer: ya se guardó sin eso. "
                "Está en Archivo → Versiones anteriores."
            )
        else:
            message = self.tr("No se ha podido hacer el cambio.")
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)

    def _correction_failed(self, details: str) -> str:
        reasons = {
            text_edit.NOT_THERE: self.tr(
                "El texto elegido ya no está ahí: vuelve a seleccionarlo."
            ),
            text_edit.NOT_ONE_LINE: self.tr("Elige texto de una sola línea."),
            text_edit.SCANNED: self.tr(
                "Esa página es una foto (escaneada) y no se ha podido leer su texto. Puedes "
                "taparlo o escribir encima."
            ),
            text_edit.NOT_LEVEL: self.tr(
                "Ese texto está inclinado: no se puede editar. Puedes taparlo y escribir encima."
            ),
            NO_ROOM: self.tr(
                "No cabe en esta página, así que no se ha cambiado nada. Acórtalo, haz sitio "
                "quitando algo de debajo o usa «Pasar a Word»."
            ),
            text_edit.TOO_LONG: self.tr(
                "El texto nuevo no cabe en esa línea. Prueba con uno más corto; no se ha "
                "cambiado nada."
            ),
            text_edit.NO_LETTER: self.tr(
                "Alguno de esos caracteres no está en ninguna letra del ordenador; no se ha "
                "cambiado nada."
            ),
            text_edit.CROWDED: self.tr(
                "Ahí hay letras de otras líneas encima: no se ha cambiado nada para no "
                "estropearlas."
            ),
        }
        for code, message in reasons.items():
            if details.startswith(code):
                return message
        return self.tr("No se ha podido cambiar el texto.")

    # ---- saving ---------------------------------------------------------

    def _refresh_save_actions(self) -> None:
        """ "Guardar" only lights up when the document in front has something to save."""
        view = self.pdf_view
        is_open = view.page_count > 0
        pending = is_open and (view.modified or view.has_draft)
        can_save = pending and not view.saving
        for action in (self.save_action, self.feature_actions["save"]):
            action.setEnabled(can_save)
        for action in (self.save_as_action, self.feature_actions["save_as"]):
            action.setEnabled(is_open and not view.saving)
        self.versions_action.setEnabled(is_open)
        self.clean_copy_action.setEnabled(is_open)
        if not is_open:
            state = ""
        elif view.saving:
            state = self.tr("Guardando…")
        elif pending:
            state = self.tr("Cambios sin guardar")
        else:
            state = self.tr("Guardado")
        self.save_state_label.setText(state)
        self.save_state_label.setProperty("pending", pending)
        self.save_state_label.style().unpolish(self.save_state_label)
        self.save_state_label.style().polish(self.save_state_label)

    def _writing_changed(self, page: DocumentPage) -> None:
        if page in self.documents and page is self.current_document:
            pending = page.view.has_draft or page.view.modified
            if pending != bool(self.save_state_label.property("pending")):
                self._refresh_save_actions()
                self._tell_if_closed(page, pending)

    def _modified_changed(self, page: DocumentPage) -> None:
        if page in self.documents:
            # A dot on the tab says "this one has changes not saved yet".
            index = self.documents.index(page)
            self.document_tabs.setTabText(index, self._tab_title(page))
        if page is self.current_document:
            self._refresh_save_actions()
            self._tell_if_closed(page, page.view.modified)

    def _tell_if_closed(self, page: DocumentPage, changed: bool) -> None:
        """With the first change of a document closed by a signature, not after
        an hour of work, when saving it."""
        if (
            changed
            and page.closed_by_signature
            and save_checks.SIGNED not in page.accepted_warnings
        ):
            self.statusBar().showMessage(
                self.tr(
                    "Documento cerrado por su firma: este cambio la anularía. Guárdalo en una "
                    "copia, o deshazlo con Ctrl+Z."
                ),
                STATUS_MESSAGE_MS * 2,
            )

    @staticmethod
    def _tab_title(page: DocumentPage) -> str:
        return f"{page.title} ●" if page.view.modified else page.title

    # ---- closing with changes not saved ------------------------------------

    def _ask_unsaved(self, pages: list[DocumentPage]) -> str:
        """Guardar / No guardar / Cancelar for these documents: what the user answers.

        Whoever chose in the settings to save always, or never to be asked, is
        not asked. The warnings before saving (a signed PDF…) come up all the same.
        """
        if self.unsaved_answer is not None:
            return self.unsaved_answer
        wanted = save_settings.when_closing(self.settings)
        if wanted == save_settings.SAVE:
            return SAVE
        if wanted == save_settings.DISCARD:
            return DISCARD  # kept some days in "Recuperar cambios descartados"
        if not self.show_problem_dialogs:
            return DISCARD  # nobody to ask (automatic checks)
        dialog = UnsavedDialog(
            [page.title for page in pages], self, save_settings.discarded_days(self.settings)
        )
        try:
            dialog.exec()
            return dialog.choice
        finally:
            dialog.deleteLater()

    def _save_then(self, pages: list[DocumentPage], then) -> None:
        """Save these documents and, once every one is saved, do ``then``.

        If one cannot be saved nothing else happens: its message is shown and
        the documents stay open with their changes.
        """
        self._saving_to_close = list(pages)
        self._after_saving = then
        for page in pages:
            if not page.view.saving and not self._save_checked(page):
                # Something had to be asked and the answer was not to save.
                self._saved_before_closing(page, False)
                return

    def _saved_before_closing(self, page: DocumentPage, worked: bool) -> None:
        if page not in self._saving_to_close:
            return
        if not worked:
            self._saving_to_close, self._after_saving = [], None
            self.restart_wanted = False
            self.after_exit_command = None
            return
        if page.view.unsaved:
            # Something changed after that saving had begun (it may have been
            # one the program does by itself): it goes in too before closing.
            if not self._save_checked(page):
                self._saved_before_closing(page, False)
            return
        self._saving_to_close.remove(page)
        if not self._saving_to_close and self._after_saving is not None:
            then, self._after_saving = self._after_saving, None
            then()

    def save_document(self, page: DocumentPage | None = None) -> bool:
        """Save the changes of a document (the one in front) in its own file.

        Returns True if the saving has started; the result comes a moment later.
        """
        page = page if page is not None else self.current_document
        if page.view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        page.view.finish_writing()  # what is being typed goes in too
        if page.view.saving:
            return False
        if not page.view.unsaved and page.converted_from is None:
            # (A PDF made from a Word document can be kept even unchanged.)
            self.statusBar().showMessage(self.tr("No hay cambios que guardar."), STATUS_MESSAGE_MS)
            return False
        return self._save_checked(page)

    def _signed_save_choice(self, page: DocumentPage) -> str | None:
        """ "copy" (a new file "-firmado"), "same" (this file) or None (cancel)."""
        if self.signed_save_answer is not None:
            return self.signed_save_answer or None
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(self.tr("Guardar el documento firmado"))
        box.setText(
            self.tr(
                "Acabas de firmar «{0}». ¿Lo guardas como un archivo nuevo, «{1}», para "
                "que el original quede como estaba?"
            ).format(page.path.name, signed_name(page.path).name)
        )
        copy = box.addButton(self.tr("Guardar como «-firmado»"), QMessageBox.ButtonRole.AcceptRole)
        same = box.addButton(self.tr("Guardar en el mismo"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(self.tr("Cancelar"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(copy)
        box.exec()
        clicked = box.clickedButton()
        return "copy" if clicked is copy else "same" if clicked is same else None

    def _save_checked(self, page: DocumentPage) -> bool:
        """Save a document in its own file, unless something deserves asking first.

        These warnings come up always, whatever the settings say: the PDF is
        signed, another program has changed the file, or it is in a temporary
        folder. Returns True if a saving has started.
        """
        if page.view.signed_by_hand and not page.path.stem.lower().endswith(
            signed_suffix().lower()
        ):
            # Just signed: a copy "-firmado" keeps the original as it was. Asked
            # however the saving is wanted (Ctrl+S, or "Guardar" when closing);
            # the saving by itself never asks (the original stays in "Versiones
            # anteriores").
            page.view.signed_by_hand = False  # asked once
            choice = self._signed_save_choice(page)
            if choice is None:
                page.view.signed_by_hand = True
                return False
            if choice == "copy":
                if page in self.documents:
                    self.document_tabs.setCurrentIndex(self.documents.index(page))
                if self.save_document_as(suggested=signed_name(page.path)):
                    return True
                page.view.signed_by_hand = True  # not saved: asked again next time
                return False
        if page.converted_from is not None:
            # A copy made from a Word document (or another): it is kept with a
            # name chosen by the user, beside the original.
            if page in self.documents:
                self.document_tabs.setCurrentIndex(self.documents.index(page))
            return self.save_document_as()
        reasons = [r for r in self._save_warnings(page) if r not in page.accepted_warnings]
        if reasons:
            answer = self._ask_save_warning(page, reasons[0])  # the gravest one
            if answer == SAVE_AS:
                if page in self.documents:
                    self.document_tabs.setCurrentIndex(self.documents.index(page))
                return self.save_document_as()
            if answer != SAVE_HERE:
                return False
            page.accepted_warnings.update(reasons)  # asked once, not at every save
        self._start_saving(page, None)
        return True

    def _save_warnings(self, page: DocumentPage, by_itself: bool = False) -> list[str]:
        if page.path is None:
            return []
        document = page.view._document
        password = document.password if document is not None else None
        found = save_checks.warnings_for(page.path, page.stamp, password)
        if (
            save_checks.SIGNED in found
            and not by_itself  # a signed PDF is never saved by itself
            and not page.view.breaks_signatures
            and not save_checks.is_closed(page.path, password)  # nothing is allowed
            and save_checks.signatures_kept(page.path, password)
        ):
            # Notes, marks and filled fields are added at the end of the file,
            # as Adobe does: the signatures stay valid, nothing to warn about.
            found.remove(save_checks.SIGNED)
        if not self.warn_about_temporary_folders and save_checks.TEMPORARY in found:
            found.remove(save_checks.TEMPORARY)
        if page.view.loses_undo_on_save:
            found.append(FOREIGN_LOST)
        return found

    def _ask_save_warning(self, page: DocumentPage, reason: str) -> str:
        """Explain why saving here deserves a thought, and what the user decides."""
        name = page.title
        texts = {
            save_checks.SIGNED: (
                self.tr("El documento está firmado"),
                self.tr(
                    "«{0}» está firmado con certificado. Si lo guardas con cambios, la firma "
                    "deja de ser válida.\n\nLo normal es guardar una copia y dejar el "
                    "original firmado como está."
                ),
            ),
            save_checks.CHANGED_OUTSIDE: (
                self.tr("Otro programa ha cambiado el archivo"),
                self.tr(
                    "«{0}» ha cambiado en el disco desde que lo abriste. Si guardas aquí, se "
                    "pierde lo que haya hecho ese otro programa (quedaría en Archivo → "
                    "Versiones anteriores).\n\nLo más seguro es guardar una copia."
                ),
            ),
            FOREIGN_LOST: (
                self.tr("No se podrá deshacer"),
                self.tr(
                    "En «{0}» has quitado algo hecho con otro programa que es demasiado "
                    "grande para guardar una copia. Si guardas, Deshacer ya no podrá "
                    "devolverlo (seguirá en Archivo → Versiones anteriores).\n\nSi no "
                    "estás seguro, guarda una copia."
                ),
            ),
            save_checks.TEMPORARY: (
                self.tr("El documento está en una carpeta temporal"),
                self.tr(
                    "«{0}» está en una carpeta temporal (por ejemplo, un adjunto abierto "
                    "desde el correo). Lo que guardes ahí puede borrarse solo.\n\nGuárdalo "
                    "en una carpeta tuya."
                ),
            ),
        }
        document = page.view._document
        if reason == save_checks.SIGNED and save_checks.is_closed(
            page.path, document.password if document is not None else None
        ):
            texts[reason] = (
                self.tr("El documento está firmado y cerrado"),
                self.tr(
                    "Quien firmó «{0}» lo cerró: no permite ningún cambio, ni siquiera rellenar "
                    "un campo o poner una nota. Si lo guardas con cambios, la firma deja de "
                    "ser válida.\n\nLo normal es guardar una copia para tus cambios y dejar el "
                    "original firmado como está."
                ),
            )
        title, text = texts[reason]
        text = text.format(name)
        if self.save_warning_answer is not None:
            return self.save_warning_answer
        if not self.show_problem_dialogs:
            # Nobody to ask: never saved by itself.
            self.statusBar().showMessage(f"{title}. " + self.tr("No se ha guardado."), 0)
            return CANCEL
        box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=self)
        save_as = box.addButton(self.tr("Guardar como…"), QMessageBox.ButtonRole.AcceptRole)
        here = box.addButton(
            self.tr("Guardar aquí de todos modos"), QMessageBox.ButtonRole.DestructiveRole
        )
        box.addButton(self.tr("Cancelar"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save_as)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()
        if clicked is save_as:
            return SAVE_AS
        return SAVE_HERE if clicked is here else CANCEL

    def save_document_as(
        self, target: str | Path | None = None, suggested: Path | None = None
    ) -> bool:
        """Save the document in front as another file and go on working in that one.

        Without ``target`` the user is asked where. Returns True if the saving
        has started.
        """
        page = self.current_document
        if page.view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        page.view.finish_writing()
        if page.view.saving:
            return False
        if target is None:
            if suggested is None and page.converted_from is not None:
                suggested = combine.free_name(
                    page.converted_from.with_name(
                        other_formats.suggested_pdf_name(page.converted_from)
                    )
                )
            if suggested is None:
                suggested = page.path.with_name(self.tr("{0} - copia.pdf").format(page.path.stem))
            if self.save_as_answer is not None:
                chosen = self.save_as_answer(suggested)
            else:
                chosen, _filter = QFileDialog.getSaveFileName(
                    self,
                    self.tr("Guardar como"),
                    str(suggested),
                    self.tr("Documentos PDF (*.pdf)"),
                )
            if not chosen:
                return False
            target = chosen
        target = Path(target).absolute()
        if target.suffix.lower() != ".pdf":
            target = target.with_name(target.name + ".pdf")
        if file_key(target) != file_key(page.path) and self.index_of_document(target) >= 0:
            self._show_problem(
                self.tr("Ese archivo está abierto"),
                self.tr(
                    "«{0}» está abierto en otra pestaña. Elige otro nombre o cierra antes "
                    "esa pestaña."
                ).format(target.name),
            )
            return False
        page.view.signed_by_hand = False  # a name of one's own was chosen: not asked again
        self._start_saving(page, target)
        return True

    # ---- the saving settings ---------------------------------------------------

    def apply_pen_settings(self) -> None:
        """Follow what the settings say now about the pen and the fingers."""
        pages = [*getattr(self, "documents", []), getattr(self, "_spare", None)]
        for page in pages:
            if page is not None:
                self._give_pen_settings(page.view)

    def _give_pen_settings(self, view: PdfView) -> None:
        view.pen_pressure = pen.pressure_wanted(self.settings)
        view.finger_mode = pen.finger_mode(self.settings)
        view.pen_seen = pen.pen_seen(self.settings)
        view.typed_arrows = symbols.typed_wanted(self.settings)  # the keyboard, while at it
        view.paragraph_tool.flow = bool(self.settings.get(paragraph_tool.SETTING, True))
        view.paragraph_tool.flow_changed = lambda flow: self.settings.set(
            paragraph_tool.SETTING, flow
        )
        on = reading.cursor_wanted(self.settings, QAccessible.isActive())
        view.set_reading_cursor(on)
        if hasattr(self, "reading_cursor_action"):
            self.reading_cursor_action.setChecked(on)

    def choose_reading_cursor(self, on: bool) -> None:
        """F7: the reading cursor on or off, in every document, and remembered.
        Off with a screen reader running also stops it coming on by itself."""
        self.settings.set(reading.CURSOR_SETTING, on)
        if not on and QAccessible.isActive():
            self.settings.set(reading.WITH_SCREEN_READER_SETTING, False)
        self.apply_pen_settings()
        self.statusBar().showMessage(
            self.tr("Cursor de lectura activado: flechas para moverse, Mayús para seleccionar")
            if on
            else self.tr("Cursor de lectura desactivado"),
            4000,
        )

    def _pen_was_seen(self) -> None:
        """A pen has been used: from now on the fingers leave the drawing to it
        (unless the settings say otherwise)."""
        if not pen.pen_seen(self.settings):
            self.settings.set(pen.PEN_SEEN_SETTING, True)
        self.apply_pen_settings()

    def apply_save_settings(self) -> None:
        """Follow what the settings say now about versions and saving by itself."""
        self.versions.max_per_document = save_settings.versions_count(self.settings)
        self.versions.max_total_bytes = save_settings.versions_room_bytes(self.settings)
        self._autosave_timer.setInterval(save_settings.autosave_seconds(self.settings) * 1000)
        if not save_settings.autosave_wanted(self.settings):
            self._autosave_timer.stop()
        elif any(page.view.modified for page in getattr(self, "documents", [])):
            self._autosave_timer.start()

    def sleep_unseen_tabs(self, now: float | None = None) -> int:
        """Put to sleep the documents out of sight for longer than the settings say.

        Returns how many went to sleep now."""
        now = time.monotonic() if now is None else now
        slept = 0
        for page in self.documents:
            if page.isVisible() or page.view is self.read_aloud_bar.view:
                page.last_seen = now  # seen, or being read aloud
            elif not page.asleep and tab_sleep.time_to_sleep(self.settings, now - page.last_seen):
                slept += page.sleep()
        return slept

    def _schedule_autosave(self) -> None:
        """A change has just been made: count the quiet time again from now."""
        if save_settings.autosave_wanted(self.settings):
            self._autosave_timer.start()

    def _autosave(self) -> None:
        """The quiet time has passed: save what is pending, without asking anything."""
        if QApplication.activeModalWidget() is not None or self._saving_to_close:
            self._autosave_timer.start()  # a question is open: later
            return
        for page in list(self.documents):
            self._autosave_page(page)

    def _autosave_page(self, page: DocumentPage) -> bool:
        """Save this document by itself if it is wanted and nothing advises against it.

        A signed PDF, a file changed by another program or one in a temporary
        folder is never saved by itself: that is asked when the user saves.
        """
        if not save_settings.autosave_wanted(self.settings):
            return False
        if page not in self.documents or page.path is None:
            return False
        if not page.view.modified or page.view.saving:
            return False
        reasons = [
            r for r in self._save_warnings(page, by_itself=True) if r not in page.accepted_warnings
        ]
        if reasons:
            if not page.autosave_told:
                page.autosave_told = True
                why = {
                    save_checks.SIGNED: self.tr("está firmado"),
                    save_checks.CHANGED_OUTSIDE: self.tr("otro programa ha cambiado el archivo"),
                    save_checks.TEMPORARY: self.tr("está en una carpeta temporal"),
                    FOREIGN_LOST: self.tr("Deshacer ya no podría devolver lo que has quitado"),
                }[reasons[0]]
                self.statusBar().showMessage(
                    self.tr("«{0}» no se guarda solo: {1}. Guárdalo tú con Guardar.").format(
                        page.title, why
                    ),
                    0,
                )
            return False
        self._start_saving(page, None, by_itself=True)
        return True

    def _start_saving(
        self, page: DocumentPage, target: Path | None, by_itself: bool = False
    ) -> None:
        page.saving_by_itself = by_itself
        keep = self._version_wanted(target if target is not None else page.path)
        self.statusBar().showMessage(self.tr("Guardando…"))
        page.view.save(target, keep)
        self._refresh_save_actions()

    def _version_wanted(self, file: Path | None) -> tuple | None:
        """Before a file is saved over for the first time in this session, a copy
        of how it was is kept: what the helper needs to make it, or None.

        The helper copies it, so that a big file never holds the window up.
        Not being able to must not stop the saving (``_version_failed``).
        """
        if file is None or file_key(file) in self._versioned:
            return None
        self._versioned.add(file_key(file))
        return (
            str(self.versions.folder),
            self.versions.max_per_document,
            self.versions.max_total_bytes,
        )

    def _version_failed(self, page: DocumentPage) -> None:
        self._version_not_kept = True  # said with the result of the saving
        if page.path is not None:
            self._versioned.discard(file_key(page.path))  # tried again next time

    # ---- earlier versions --------------------------------------------------

    def choose_version(self) -> None:
        """ "Archivo → Versiones anteriores": look at one or put it back."""
        page = self.current_document
        if not self.documents or page.path is None:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return
        dialog = VersionsDialog(page.title, self.versions.of(page.path), self)
        try:
            dialog.exec()
            action, chosen = dialog.action, dialog.chosen
        finally:
            dialog.deleteLater()
        if chosen is None:
            return
        if action == VIEW:
            self.view_version(chosen)
        elif action == RESTORE:
            self.restore_version(chosen)

    def _copy_of_version(self, version: Version) -> Path | None:
        """A copy of an earlier version with a name that says when it was, to
        open it without touching the one kept."""
        moment = datetime.fromtimestamp(version.when).strftime("%d-%m-%Y %H.%M")
        name = self.tr("{0} (versión del {1}).pdf").format(version.document.stem, moment)
        copy = Path(tempfile.gettempdir()) / "Papiro PDF versiones" / name
        try:
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(version.file, copy)
        except OSError:
            self._show_problem(
                self.tr("No se puede abrir esa versión"),
                self.tr("No se ha podido preparar la copia para verla."),
            )
            return None
        return copy

    def view_version(self, version: Version) -> bool:
        """Open an earlier version in its own tab, to look at it. Nothing changes."""
        copy = self._copy_of_version(version)
        return copy is not None and self.open_document(copy, remember=False)

    def restore_version(self, version: Version) -> bool:
        """Leave the document as it was in ``version``.

        How it is now is kept as one more version, and changes not saved are
        set aside in the journal: nothing is lost by restoring.
        """
        document = version.document
        if self.restore_answer is not None:
            wanted = self.restore_answer
        elif not self.show_problem_dialogs:
            wanted = False
        else:
            wanted = (
                QMessageBox.question(
                    self,
                    self.tr("Restaurar versión"),
                    self.tr(
                        "«{0}» quedará como estaba {1}.\n\nLo de ahora se guarda como una "
                        "versión más, por si quieres volver."
                    ).format(document.name, when_text(version.when)),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Yes,
                )
                == QMessageBox.StandardButton.Yes
            )
        if not wanted:
            return False
        index = self.index_of_document(document)
        place = -1
        if index >= 0:
            place = self.documents[index].view.current_page
            # Its helper lets go of the file; changes not saved go to the journal.
            self.close_document(index, ask=False)
        error = ""
        for _attempt in range(RESTORE_TRIES):
            try:
                self.versions.restore(version)
                error = ""
                break
            except VersionError as failed:
                error = str(failed)
                time.sleep(RESTORE_PAUSE)  # the helper may need a moment to let go
        self._versioned.add(file_key(document))
        reopened = index < 0 or self.open_document(document)
        if error:
            self._show_problem(
                self.tr("No se ha podido restaurar"),
                self.tr(
                    "«{0}» sigue como estaba. Puede que otro programa lo tenga abierto."
                ).format(document.name),
            )
            return False
        if reopened and index >= 0:
            # Back to its place among the tabs, not at the end.
            now = self.index_of_document(document)
            if 0 <= now != index and index < len(self.documents):
                self.document_tabs.moveTab(now, index)
                self.document_tabs.setCurrentIndex(index)
        if reopened and index >= 0 and 0 < place < self.pdf_view.page_count:
            self.pdf_view.scroll_to_page(place)
        self.statusBar().showMessage(
            self.tr("«{0}» ha vuelto a como estaba {1}.").format(
                document.name, when_text(version.when)
            ),
            STATUS_MESSAGE_MS,
        )
        return True

    def _document_saved(self, page: DocumentPage, _number: int, path: object) -> None:
        path = Path(path)
        if page.path is not None and file_key(path) != file_key(page.path):
            # "Guardar como": from now on this tab is the new file.
            page.path = path
            if page.converted_from is not None:
                # The PDF made from a Word document is now a file of the
                # user's own: a recent file and a tab that comes back.
                page.converted_from = None
                page.remembered = True
            # The copy is the user's own working file (and the signed original
            # is untouched): no more warnings about its signatures.
            page.accepted_warnings = {save_checks.SIGNED}
            self.history.add_recent(path)
            if page in self.documents:
                index = self.documents.index(page)
                self.document_tabs.setTabText(index, self._tab_title(page))
                self.document_tabs.setTabToolTip(index, str(path))
                self._save_session()
            if page is self.current_document:
                self.setWindowTitle(f"{page.title} – {APP_NAME}")
        page.saving_by_itself = page.autosave_failed = page.autosave_told = False
        page.stamp = save_checks.stamp_of(path)  # as we left it: ours, not another program's
        # If another program changes it again, that deserves asking again.
        page.accepted_warnings.discard(save_checks.CHANGED_OUTSIDE)
        page.accepted_warnings.discard(FOREIGN_LOST)  # asked again for the next one
        message = self.tr("Guardado en «{0}».").format(path.name)
        if self._version_not_kept:
            self._version_not_kept = False
            message += " " + self.tr("No se ha podido conservar la versión anterior.")
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)
        self._refresh_save_actions()
        self._saved_before_closing(page, True)
        self._sign_after_saving(page, True)
        self._go_on_after_saving(page, True)

    def _save_failed(self, page: DocumentPage, _number: int, kind: str) -> None:
        self._refresh_save_actions()
        self._saved_before_closing(page, False)
        self._sign_after_saving(page, False)
        self._go_on_after_saving(page, False)
        name = page.title
        reasons = {
            saving.LOCKED: self.tr(
                "Otro programa tiene abierto «{0}» (o se está sincronizando con la nube). "
                "Ciérralo en el otro programa y vuelve a guardar."
            ),
            saving.READ_ONLY: self.tr(
                "«{0}» o su carpeta no se pueden cambiar (es de solo lectura). "
                "Guárdalo en otro sitio con «Guardar como»."
            ),
            saving.NO_SPACE: self.tr(
                "No queda sitio en el disco para guardar «{0}». Libera espacio o guárdalo "
                "en otro sitio con «Guardar como»."
            ),
        }
        reason = reasons.get(
            kind,
            self.tr("No se ha podido guardar «{0}». Prueba a guardarlo en otro sitio."),
        ).format(name)
        text = self.tr("{0}\n\nNo se ha perdido nada: tus cambios siguen aquí.").format(reason)
        title = self.tr("No se ha podido guardar")
        self.statusBar().showMessage(f"{title}. {reason}", STATUS_MESSAGE_MS)
        if page.saving_by_itself:
            # Saving by itself tries again after the next change; the window
            # explaining it comes up the first time only.
            page.saving_by_itself = False
            again, page.autosave_failed = page.autosave_failed, True
            if again:
                return
        if not self.show_problem_dialogs:
            return
        box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=self)
        save_as = box.addButton(self.tr("Guardar como…"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self.tr("Cerrar"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is save_as and page in self.documents:
            self.document_tabs.setCurrentIndex(self.documents.index(page))
            self.save_document_as()

    def print_document(self, poster: bool = False) -> None:
        """Ask what to print of the document in front, and print it.

        With ``poster``, the window opens ready to share the page being seen
        out over several sheets."""
        self.pdf_view.finish_writing()  # printed as it is seen
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return
        if self._print_run is not None:
            self.statusBar().showMessage(
                self.tr("Espera a que termine lo que se está imprimiendo."), STATUS_MESSAGE_MS
            )
            return
        printers = QPrinterInfo.availablePrinterNames()
        if not printers:
            self._show_problem(
                self.tr("No hay ninguna impresora"),
                self.tr(
                    "El Mac no tiene ninguna impresora. Añádela en Ajustes del Sistema → "
                    "Impresoras y escáneres y vuelve aquí."
                )
                if sys.platform == "darwin"
                else self.tr(
                    "Windows no tiene ninguna impresora instalada. Añade una y vuelve aquí."
                )
                if sys.platform == "win32"
                else self.tr(
                    "El ordenador no tiene ninguna impresora. Añádela en la configuración del "
                    "sistema y vuelve aquí."
                ),
            )
            return
        dialog = PrintDialog(
            printers,
            QPrinterInfo.defaultPrinterName(),
            self.pdf_view.page_count,
            max(0, self.pdf_view.current_page),
            self.settings,
            self,
            annotations=self.pdf_view.annotations_shown,
            page_sizes=self.pdf_view.page_sizes(),
            paper_of=printer_papers.paper_of,
            papers_of=printer_papers.papers_of,
            poster=poster,
        )
        view, sizes = self.pdf_view, self.pdf_view.page_sizes()

        def want_pictures(numbers: list[int]) -> None:
            longest = max(1.0, *(max(sizes[n].width, sizes[n].height) for n in numbers))
            view.want_print_pages(
                numbers, PRINT_PREVIEW_PIXELS / longest, dialog.annotations_box.isChecked()
            )

        def show_picture(drawn) -> None:
            dialog.set_picture(drawn.page, picture_of(drawn))

        dialog.pictures_wanted.connect(want_pictures)
        view.print_page_ready.connect(show_picture)
        dialog.forget_pictures()
        dialog.refresh()
        try:
            if dialog.exec() != PrintDialog.DialogCode.Accepted or dialog.choices is None:
                return
            choices = dialog.choices
        finally:
            view.print_page_ready.disconnect(show_picture)
            view.want_print_pages([], 1.0)  # a preview still being drawn
            dialog.deleteLater()
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPrinterName(choices.printer)
        printer_papers.put_paper(printer, choices.paper)
        self.start_printing(printer, choices)

    def start_printing(self, printer: QPrinter, choices: PrintChoices) -> bool:
        """Send the chosen pages of the document in front to ``printer``."""
        page = self.current_document
        printer.setDocName(page.title)
        printer.setCopyCount(choices.copies)
        duplex = QPrinter.DuplexMode.DuplexNone
        if choices.both_sides:
            duplex = QPrinter.DuplexMode.DuplexAuto
        if choices.both_sides and choices.per_sheet == BOOKLET:
            # A booklet's paper goes sideways: it turns over by its short side.
            duplex = QPrinter.DuplexMode.DuplexShortSide
        printer.setDuplex(duplex)
        printer.setColorMode(
            QPrinter.ColorMode.GrayScale if choices.grey else QPrinter.ColorMode.Color
        )
        run = PrintRun(
            page.view,
            printer,
            choices.pages,
            choices.scaling,
            self,
            choices.annotations,
            per_sheet=choices.per_sheet,
            sides=choices.sides,
            reverse_sides=choices.reverse_sides,
            poster=choices.poster,
            percent=choices.percent,
            way=choices.way,
            frame=choices.frame,
        )
        progress = QProgressDialog(self)
        progress.setWindowTitle(self.tr("Imprimiendo"))
        progress.setLabelText(self.tr("Preparando «{0}»…").format(page.title))
        progress.setCancelButtonText(self.tr("Cancelar"))
        progress.setRange(0, run.total)
        progress.setMinimumDuration(400)  # a short job does not flash a window
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.canceled.connect(run.cancel)

        def step(done: int, total: int) -> None:
            text = (
                self.tr("Imprimiendo página {0} de {1}…")
                if choices.poster is None
                else self.tr("Imprimiendo hoja {0} de {1}…")
            )
            progress.setLabelText(text.format(done, total))
            progress.setValue(done)

        run.progress.connect(step)
        run.finished.connect(
            lambda failed, cancelled: self._printing_finished(run, progress, failed, cancelled)
        )
        self._print_run, self._printer = run, printer
        if not run.start():
            self._print_run = self._printer = None
            progress.deleteLater()
            run.deleteLater()
            self._show_problem(
                self.tr("No se puede imprimir"),
                self.tr("La impresora «{0}» no responde. Comprueba que está encendida.").format(
                    printer.printerName()
                ),
            )
            return False
        return True

    def _printing_finished(
        self, run: PrintRun, progress: QProgressDialog, failed: list, cancelled: bool
    ) -> None:
        self._print_run = self._printer = None
        progress.canceled.disconnect(run.cancel)
        progress.close()
        progress.deleteLater()
        run.deleteLater()
        sent = run.page_total - len(failed)
        if cancelled:
            self.statusBar().showMessage(self.tr("Impresión cancelada."), STATUS_MESSAGE_MS)
        elif failed:
            numbers = ", ".join(str(page + 1) for page in failed)
            self._show_problem(
                self.tr("Algunas páginas no se han impreso"),
                self.tr(
                    "Están dañadas y no se han podido imprimir: {0}. "
                    "Las demás ({1}) se han enviado a la impresora."
                ).format(numbers, sent),
            )
        elif run.poster is not None and run.total > 1:
            self.statusBar().showMessage(
                self.tr("{0} hojas enviadas a la impresora.").format(run.total), STATUS_MESSAGE_MS
            )
        elif sent == 1:
            self.statusBar().showMessage(
                self.tr("1 página enviada a la impresora."), STATUS_MESSAGE_MS
            )
        else:
            self.statusBar().showMessage(
                self.tr("{0} páginas enviadas a la impresora.").format(sent), STATUS_MESSAGE_MS
            )

    def restart_program(self) -> None:
        """Close the program and start it again (``main`` starts the new copy)."""
        self.restart_wanted = True
        self.close()

    def _system_theme_changed(self, _scheme: Qt.ColorScheme) -> None:
        if self._theme is Theme.SYSTEM:
            apply_theme(Theme.SYSTEM)

    def open_command_palette(self) -> None:
        palette = CommandPalette(self)
        if not palette.exec():
            return
        if palette.help_wanted is not None:  # F1: how is it used?
            self.open_help(palette.help_wanted.id)
        elif palette.help_topic is not None:
            self.open_help(palette.help_topic)
        elif palette.chosen_command is not None:  # Ajustes and the like
            self.key_commands[palette.chosen_command].action.trigger()
        elif palette.help_query is not None:  # nothing found: look in the help
            self.open_help(query=palette.help_query)
        elif palette.chosen is not None:
            self.go_to_feature(palette.chosen)

    # ---- forms only Adobe Reader fills (XFA) ----

    def adobe_reader(self) -> Path | None:
        """Adobe Reader on this computer, if it is there (tests replace it)."""
        return xfa.adobe_reader()

    def start_program(self, program: Path, arguments: list[str]) -> bool:
        """Start another program of the computer (tests replace it)."""
        return QProcess.startDetached(str(program), arguments)[0]

    def _say_only_adobe_fills(self) -> None:
        page = self.current_document
        page.xfa_banner.offer(page.xfa, self.adobe_reader() is not None)
        self.statusBar().showMessage(
            self.tr("Este formulario solo se rellena en Adobe Reader (formulario XFA)."),
            STATUS_MESSAGE_MS,
        )

    def open_in_adobe(self, page: DocumentPage | None = None) -> bool:
        """Open the document in Adobe Reader, which fills XFA forms."""
        page = page or self.current_document
        program = self.adobe_reader()
        if page.path is None or program is None:
            self.open_help("xfa_forms")
            return False
        if not self.start_program(program, [str(page.path)]):
            self.statusBar().showMessage(
                self.tr("No se ha podido abrir Adobe Reader."), STATUS_MESSAGE_MS
            )
            return False
        if page.view.modified:
            message = self.tr(
                "Abierto en Adobe Reader tal como está guardado: lo que no has guardado aquí no va."
            )
        else:
            message = self.tr("Abierto en Adobe Reader.")
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)
        return True

    # ---- help ----

    def open_help(self, topic_id: str | None = None, query: str | None = None) -> None:
        """The help window (F1), at a page or with a search already typed."""
        if self.help_window is None:
            self.help_window = HelpWindow(
                self, self._key_of_topic, self._topic_can_run, self._run_topic
            )
        window = self.help_window
        if query is not None:
            window.query.setText(query)
        elif topic_id is not None:
            window.show_topic(topic_id)
        window.show()
        window.raise_()
        window.activateWindow()
        window.query.setFocus(Qt.FocusReason.OtherFocusReason)

    def _key_of_topic(self, topic: help_topics.Topic) -> str | None:
        command_id = topic.feature or topic.command
        if command_id is None or command_id not in self.key_commands:
            return None
        keys = shortcuts.keys_of(self.settings, command_id)
        return key_hint(keys[0]) if keys else None

    def _topic_can_run(self, topic: help_topics.Topic) -> bool:
        if topic.feature is not None:
            return topic.feature in self.feature_handlers
        return topic.command in self.key_commands

    def _run_topic(self, topic: help_topics.Topic) -> None:
        if topic.feature is not None:
            self.go_to_feature(self._feature_named(topic.feature))
        elif topic.command in self.key_commands:
            self.key_commands[topic.command].action.trigger()

    def offer_tip(self) -> None:
        """The tip of the day, once a day, when the program opens."""
        tip = help_topics.tip_for_today(self.settings)
        if tip is not None:
            self.tip_banner.offer(tip)

    def offer_another_tip(self) -> None:
        self.tip_banner.offer(help_topics.next_tip(self.settings))

    def _no_more_tips(self) -> None:
        self.settings.set(help_topics.TIPS_SETTING, False)
        self.statusBar().showMessage(
            self.tr(
                "No saldrán más trucos. Se vuelven a activar en Ajustes → General → "
                "Al abrir el programa."
            ),
            STATUS_MESSAGE_MS,
        )

    def go_to_feature(self, feature: Feature) -> None:
        """Switch to the mode of ``feature``, point at its button and run it."""
        self.set_mode(feature.mode)
        button = self.mode_toolbars[feature.mode].widgetForAction(self.feature_actions[feature.id])
        if button is not None:
            button.setFocus(Qt.FocusReason.OtherFocusReason)
        self.run_feature(feature)

    def run_feature(self, feature: Feature) -> None:
        handler = self.feature_handlers.get(feature.id)
        if handler is not None:
            self._been_away = False
            handler()
            self._refresh_toggles()  # pressed only if it really went on
            self._back_to_the_page()
            return
        self.statusBar().showMessage(
            self.tr("«{0}» todavía no está disponible. {1}.").format(
                translate(feature.name), translate(feature.description)
            ),
            STATUS_MESSAGE_MS,
        )

    def _keys_to_the_page(self) -> None:
        """A click on the row of tools: AvPág, the arrows… move the page."""
        if self.pdf_view.page_count:
            self.pdf_view.setFocus()

    def _back_to_the_page(self) -> None:
        """After the window of a tool the keys are for the page again (arrows,
        Supr…), not for the button that opened it."""
        if not self._been_away or not self.pdf_view.page_count:
            return
        holder = self.focusWidget()
        if holder is None or holder is self or self.tool_strip.isAncestorOf(holder):
            self.pdf_view.setFocus()

    def _free_buttons_with_menu(self) -> None:
        """While a menu is open nobody tells its button that the pointer left:
        once closed it would stay lit."""

        def let_go(button: QToolButton) -> None:
            if not button.rect().contains(button.mapFromGlobal(QCursor.pos())):
                button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)
                button.setDown(False)
                button.update()

        for button in self.tool_strip.findChildren(QToolButton):
            menu = button.menu() or (button.defaultAction() and button.defaultAction().menu())
            if menu:
                menu.aboutToHide.connect(
                    lambda b=button: QTimer.singleShot(0, b, lambda: let_go(b))
                )

    def copy_error_report(self) -> None:
        self.reporter.copy_report()
        self.statusBar().showMessage(
            self.tr("Informe de error copiado. Pégalo donde quieras con Ctrl+V."),
            STATUS_MESSAGE_MS,
        )

    def raise_test_error(self) -> None:
        raise ProvokedError("Error de prueba provocado desde el menú Ayuda")

    # ---- documents ----------------------------------------------------

    def choose_and_open(self) -> None:
        start = str(self.settings.get(LAST_FOLDER_SETTING, ""))
        path, _filter = QFileDialog.getOpenFileName(
            self,
            self.tr("Abrir un documento"),
            start,
            self.tr(
                "Documentos ({0});;PDF (*.pdf);;Word (*.docx *.doc);;Excel (*.xlsx *.xls);;"
                "PowerPoint (*.pptx *.ppt);;LibreOffice (*.odt);;RTF (*.rtf);;"
                "Libros electrónicos (*.epub *.mobi *.fb2);;Todos los archivos (*)"
            ).format(other_formats.open_filter()),
        )
        if path:
            self.settings.set(LAST_FOLDER_SETTING, str(Path(path).parent))
            self.open_document(path)

    # The parts of the document in front. With nothing open they are those of
    # an empty page, so the rest of the window never has to ask "is there one?".

    @property
    def current_document(self) -> DocumentPage:
        index = self.document_tabs.currentIndex()
        return self.documents[index] if 0 <= index < len(self.documents) else self._spare

    @property
    def pdf_view(self) -> PdfView:
        return self.current_document.view

    @property
    def search_panel(self) -> SearchPanel:
        return self.current_document.search_panel

    @property
    def side_panel(self) -> SidePanel:
        return self.current_document.side_panel

    # The panels used to be docks of the window; they keep these names.
    search_dock = search_panel
    side_dock = side_panel

    def _new_page(self) -> DocumentPage:
        page = DocumentPage()
        view = page.view
        self._give_marker_styles(view)
        self._give_pen_settings(view)
        view.two_pages_changed.connect(lambda _on, v=view: self._two_pages_changed(v))
        view.pen_seen_changed.connect(self._pen_was_seen)
        view.text_style_chosen.connect(self.text_style_used)
        view.page_changed.connect(self._update_position)
        view.page_changed.connect(lambda *_args: self._place_timer.start())
        view.layers_changed.connect(lambda p=page: self._layers_came(p))
        view.zoom_changed.connect(self._update_position)
        view.page_drawn.connect(lambda number, seconds, p=page: self._page_drawn(p, seconds))
        view.document_failed.connect(self._document_failed)
        view.text_copied.connect(self._text_copied)
        view.no_text_to_select.connect(self._no_text_to_select)
        view.zone_marked.connect(self._zone_marked)
        view.scanned_found.connect(
            lambda pages, count, p=page: self._scanned_found(p, pages, count)
        )
        page.ocr_banner.recognize_wanted.connect(lambda p=page: self._recognize_offered(p))
        page.ocr_banner.never_wanted.connect(lambda p=page: self._ocr_declined(p))
        page.ocr_banner.cancel_wanted.connect(lambda p=page: self.cancel_text_recognition(p))
        page.xfa_banner.adobe_wanted.connect(lambda p=page: self.open_in_adobe(p))
        page.xfa_banner.help_wanted.connect(lambda: self.open_help("xfa_forms"))
        page.attachments_banner.show_wanted.connect(lambda p=page: self.show_attachments(p))
        view.modified_changed.connect(lambda _modified, p=page: self._modified_changed(p))
        view.writing_changed.connect(lambda p=page: self._writing_changed(p))
        view.saved.connect(lambda number, path, p=page: self._document_saved(p, number, path))
        view.save_failed.connect(
            lambda number, kind, details, p=page: self._save_failed(p, number, kind)
        )
        view.version_not_kept.connect(lambda _number, p=page: self._version_failed(p))
        page.search_panel.closed.connect(self.close_search)
        page.search_panel.box.textChanged.connect(self._panel_search_typed)
        page.data_panel.closed.connect(lambda p=page: p.view.setFocus())
        page.data_panel.cover_wanted.connect(lambda areas, p=page: self._cover_data_found(p, areas))
        page.data_panel.recognise_wanted.connect(lambda: self.recognize_text())
        page.data_panel.kinds_changed.connect(
            lambda off: self.settings.set(DATA_KINDS_SETTING, sorted(off))
        )
        page.side_panel.closed.connect(self.close_side_panel)
        self._give_measuring(view)
        view.measure_tool.scale_wanted.connect(self.ask_scale)
        view.measure_tool.title_wanted.connect(self.name_measure)
        view.measure_tool.told.connect(
            lambda text: self.statusBar().showMessage(text, STATUS_MESSAGE_MS * 2)
        )
        view.measure_tool.changed.connect(lambda v=view: self._measuring_changed(v))
        measured = page.side_panel.measures
        measured.kind_wanted.connect(self.measure)
        measured.scale_wanted.connect(lambda: self.ask_scale())
        measured.title_wanted.connect(self.name_measure)
        measured.remove_wanted.connect(self._remove_measures)
        measured.snapping_wanted.connect(view.measure_tool.set_snapping)
        measured.said.connect(lambda text: self.statusBar().showMessage(text, STATUS_MESSAGE_MS))
        page.side_panel.tab_changed.connect(self._side_tab_changed)
        page.side_panel.outline.said.connect(
            lambda text: self.statusBar().showMessage(text, STATUS_MESSAGE_MS)
        )
        page.side_panel.thumbnails.delete_wanted.connect(lambda pages: self.delete_pages(pages))
        page.side_panel.thumbnails.extract_wanted.connect(lambda pages: self.extract_pages(pages))
        page.side_panel.thumbnails.insert_wanted.connect(lambda at: self.insert_pages(at=at))
        page.side_panel.thumbnails.files_dropped.connect(
            lambda files, at: self.insert_pages(files, at, dropped=True)
        )
        page.side_panel.thumbnails.duplicate_wanted.connect(
            lambda pages: self.duplicate_pages(pages)
        )
        page.side_panel.thumbnails.copy_wanted.connect(lambda pages: self.copy_pages(pages))
        page.side_panel.thumbnails.paste_wanted.connect(lambda at: self.paste_pages(at))
        page.side_panel.thumbnails.can_paste = lambda: self.copied_pages is not None
        # Ctrl+C and Ctrl+A belong to the document only while it has the keyboard:
        # in the search box they must keep copying and selecting what is typed.
        # The same goes for Ctrl+Z: in a text box it undoes what was typed there.
        for action in (
            self.copy_action,
            self.paste_action,
            self.duplicate_action,
            self.delete_action,
            self.select_all_action,
            self.undo_action,
            self.redo_action,
        ):
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            view.addAction(action)
        if hasattr(self, "key_commands"):  # the spare page is made before them
            view.addActions(self.key_twins())
        else:
            view.addActions([*self.tool_key_actions.values(), *self.favourite_key_actions])
        view.history_changed.connect(lambda p=page: self._edit_state_changed(p))
        view.history_changed.connect(self._schedule_autosave)
        view.modified_changed.connect(lambda _modified: self._schedule_autosave())
        view.markup_tool_changed.connect(lambda _kind, p=page: self._edit_state_changed(p))
        view.area_captured.connect(self._area_captured)
        view.cropped.connect(self._cropped)
        view.blank_pages_found.connect(lambda found, v=view: self._blank_pages_found(v, found))
        view.pages_copied.connect(lambda found, v=view: self._pages_copied(v, found))
        view.image_tool.swap_wanted.connect(lambda: self.swap_picked_image())
        view.picture_came.connect(self._picture_taken)
        view.image_tool.nothing_here.connect(self._no_image_here)
        view.shape_tool.nothing_here.connect(self._no_shape_here)
        designer = view.form_designer
        designer.told.connect(
            lambda text: self.statusBar().showMessage(text, STATUS_MESSAGE_MS * 2)
        )
        designer.found.connect(self._form_gaps_found)
        designer.edit_wanted.connect(lambda: self.change_form_field())
        designer.picked_changed.connect(lambda p=page: self._edit_state_changed(p))
        page.form_bar.change_wanted.connect(lambda: self.change_form_field())
        page.form_bar.try_wanted.connect(self.try_form)
        page.form_bar.help_wanted.connect(lambda: self.open_help("create_form"))
        page.form_bar.done_wanted.connect(self._refresh_edit_actions)
        view.sign_here.connect(
            lambda number, name, rect, p=page: self._sign_in_place(p, number, name, rect)
        )
        view.certificate_place.connect(
            lambda number, rect, p=page: self._certificate_placed(p, number, rect)
        )
        view.selection_changed.connect(lambda _has, p=page: self._edit_state_changed(p))
        view.picked_changed.connect(lambda p=page: self._edit_state_changed(p))
        view.annotations_shown_changed.connect(lambda _on, p=page: self._edit_state_changed(p))
        view.review_changed.connect(lambda _on, p=page: self._edit_state_changed(p))
        view.item_copied.connect(self._refresh_edit_actions)
        view.look_kept.connect(self.keep_look)
        view.item_copied.connect(
            lambda: self.statusBar().showMessage(
                self.tr("Anotación copiada. Pégala con Ctrl+V, aquí o en otro documento."),
                STATUS_MESSAGE_MS,
            )
        )
        view.edit_failed.connect(self._edit_failed)
        view.form_found.connect(lambda p=page: self._form_found(p))
        view.form_read.connect(lambda found, v=view: self.form_work.form_read(v, found))
        view.form_menu_wanted.connect(self.form_work.add_to_menu)
        view.my_data_items = self._my_data_items
        view.note_author = str(self.settings.get(AUTHOR_SETTING, "") or "")
        view.author_chosen.connect(self._author_chosen)
        view.field_refused.connect(lambda why: self.statusBar().showMessage(why, STATUS_MESSAGE_MS))
        view.link_change_wanted.connect(
            lambda number, link, p=page: self._link_change_asked(p, number, link)
        )
        view.link_wanted.connect(lambda area, words, p=page: self._link_asked(p, area, words))
        view.correction_wanted.connect(lambda: self.edit_text(leave=False))
        view.paragraph_tool.nothing_here.connect(self._no_paragraph_here)
        view.paragraph_tool.scan_read.connect(self._scan_is_read)
        view.translation_wanted.connect(lambda: self.translate_selection())
        view.read_aloud_wanted.connect(lambda start, v=view: self.read_aloud(v, start))
        view.count_wanted.connect(lambda: self.count_words())
        view.text_only_changed.connect(lambda _on: self._refresh_toggles())
        view.text_corrected.connect(self._text_corrected)
        view.doc_link_clicked.connect(lambda link, p=page: self.follow_doc_link(p, link))
        view.address_clicked.connect(self.follow_address)
        view.places_changed.connect(self._refresh_places)
        self.pages.addWidget(page)
        return page

    def warm_up(self) -> None:
        """Start the helper of the next document now, so opening it is immediate."""
        self._warm_spares = True
        self._spare.view.service.warm_up()

    def index_of_document(self, path: str | Path) -> int:
        """The tab that shows the file at ``path``, or -1."""
        wanted = file_key(path)
        for index, page in enumerate(self.documents):
            if page.path is not None and file_key(page.path) == wanted:
                return index
            if page.converted_from is not None and file_key(page.converted_from) == wanted:
                return index  # a Word document (or another) shown as a PDF
        return -1

    def open_document(self, path: str | Path, remember: bool = True) -> bool:
        """Show the PDF at ``path`` in a new tab. Problems give a message, never a crash.

        With ``remember`` False the document is only being looked at (an
        earlier version): it is left out of the recent files and of the tabs
        that come back the next time.
        """
        already = self.index_of_document(path)
        if already >= 0:
            self.document_tabs.setCurrentIndex(already)  # it is open: go to its tab
            self.pdf_view.setFocus()
            return True
        if Path(path).suffix.lower() in (form_data.FDF, form_data.XFDF):
            return self.form_work.open_data(path)
        if other_formats.is_empty(path):
            self._show_problem(
                self.tr("El archivo está vacío"),
                self.tr(
                    "«{0}» está vacío: mide 0 bytes y no tiene nada dentro que enseñar. "
                    "Suele pasar cuando una descarga o una copia no terminó bien: vuelve a "
                    "descargarlo o a copiarlo."
                ).format(Path(path).name),
            )
            return False
        kind = other_formats.kind_of(path)
        if kind not in (other_formats.PDF, other_formats.UNKNOWN):
            return self._open_converted(Path(path), kind, remember)
        page = self._spare
        try:
            document = PdfDocument(path)
            if document.needs_password:
                document = self.ask_password(Path(path))
                if document is None:
                    return False  # the user gave up
            self._give_two_pages(page.view)  # as the last change left it
            page.view.set_document(document)
        except PdfOpenError:
            self._show_problem(
                self.tr("No se puede abrir el documento"),
                self.tr(
                    "El archivo «{0}» no existe, está dañado o incompleto, o no es un PDF "
                    "ni otro documento que este programa sepa abrir."
                ).format(Path(path).name),
            )
            return False
        page.path = Path(path).absolute()
        page.converted_from = None
        page.remembered = remember
        page.stamp = save_checks.stamp_of(page.path)
        page.accepted_warnings = set()
        page.xfa = document.xfa
        if page.xfa is not None:
            page.xfa_banner.offer(page.xfa, self.adobe_reader() is not None)
        if document.attachments and attachments.notice_wanted(self.settings):
            page.attachments_banner.offer(document.attachments)
        else:
            page.attachments_banner.hide()
        page.view.journal = self.journal.of(page.path)
        page.slowest_page = 0.0
        # Back to the page and the work mode where this document was left.
        place = self.history.place_of(page.path)
        page.mode = _mode_named(place.mode)
        if 0 < place.page < page.view.page_count:
            page.view.scroll_to_page(place.page)
        if remember:
            self.history.add_recent(page.path)
        page.search_panel.document_changed()
        page.side_panel.document_changed()
        self._spare = self._new_page()
        if self._warm_spares:
            self._spare.view.service.warm_up()
        self.documents.append(page)
        self.document_tabs.blockSignals(True)  # shown below, once everything is in place
        index = self.document_tabs.addTab(page.title)
        self.document_tabs.setTabToolTip(index, str(page.path))
        self.document_tabs.add_close_button(index, self.tr("Cerrar pestaña (Ctrl+W)"))
        self.document_tabs.setCurrentIndex(index)
        self.document_tabs.blockSignals(False)
        self.document_tabs.show()
        self._tab_changed(index)
        # The side panel comes back as it was left the last time.
        remembered = Tab.from_setting(self.settings.get(SIDE_PANEL_SETTING))
        if remembered is not None and not self._full_screen:
            self.show_side_panel(remembered, remember=False)
        self._save_session()
        page.closed_by_signature = save_checks.is_closed(page.path, document.password)
        if page.closed_by_signature:
            self.statusBar().showMessage(
                self.tr(
                    "Este documento está firmado y cerrado: su firma no permite cambios. Para "
                    "ver quién lo firmó: Rellenar y firmar → Comprobar firmas."
                ),
                STATUS_MESSAGE_MS * 2,
            )
        elif save_checks.is_signed(page.path, document.password):
            self.statusBar().showMessage(
                self.tr(
                    "Este documento está firmado con certificado. Para ver quién lo firmó: "
                    "Rellenar y firmar → Comprobar firmas."
                ),
                STATUS_MESSAGE_MS * 2,
            )
        return True

    def _convert_waiting(self, original: Path, target: Path, kind: str) -> None:
        """Convert in a thread of its own, keeping the window painted: Word,
        Excel or PowerPoint can take some seconds to start."""
        done: dict = {}

        def job() -> None:
            try:
                done["pages"] = other_formats.convert(original, target, kind)
            except BaseException as error:  # noqa: BLE001 - raised again below
                done["error"] = error

        worker = threading.Thread(target=job, name="convert", daemon=True)
        worker.start()
        while worker.is_alive():
            worker.join(0.03)
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        if "error" in done:
            raise done["error"]

    def _open_converted(self, original: Path, kind: str, remember: bool) -> bool:
        """A Word document, an e-book, a picture…: written as a PDF in a
        temporary folder and shown like any other. The original is not touched;
        «Guardar como» keeps the PDF, with the name of the original."""
        name = self.tr(other_formats.NAMES.get(kind, "documento"))
        target = other_formats.converted_path(original)
        self.statusBar().showMessage(self.tr("Abriendo «{0}»…").format(original.name))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._convert_waiting(original, target, kind)
        except other_formats.ConvertError as error:
            self.reporter.log.record(type(error), error, None, f"abrir {kind}")
            self._show_problem(
                self.tr("No se puede abrir el documento"),
                self.tr(
                    "«{0}» es un {1}, pero no se puede leer: está dañado o incompleto, "
                    "o protegido con contraseña."
                ).format(original.name, name),
            )
            return False
        finally:
            QApplication.restoreOverrideCursor()
        if not self.open_document(target, remember=False):
            return False
        page = self.current_document
        page.converted_from = original.absolute()
        if remember:
            self.history.add_recent(page.converted_from)  # opening it again converts it again
        index = self.documents.index(page)
        self.document_tabs.setTabText(index, self._tab_title(page))  # its own name
        self.setWindowTitle(f"{page.title} – {APP_NAME}")
        self.document_tabs.setTabToolTip(
            index,
            self.tr("{0}\nCopia en PDF. Para conservarla: «Guardar como».").format(original),
        )
        misnamed = original.suffix.lower() == ".pdf"
        self.statusBar().showMessage(
            (
                self.tr(
                    "«{0}» se llama .pdf pero es un {1}: se ha abierto como lo que es. "
                    "Para conservarlo como PDF de verdad, «Guardar como»."
                )
                if misnamed
                else self.tr(
                    "Abierto como PDF (es un {1}). Es una copia: para conservarla con tus "
                    "cambios, «Guardar como» (Ctrl+Mayús+S)."
                )
            ).format(original.name, name),
            STATUS_MESSAGE_MS * 2,
        )
        return True

    def restore_session(self) -> int:
        """Open again the documents of the last time. Returns how many came back."""
        if not self.history.restore_wanted:
            return 0
        paths, current = self.history.session()
        # The ones that were not there the last times are tried again too.
        waited = [path for path in self.history.absent_tabs() if path not in paths]
        asking = self.show_problem_dialogs
        self.show_problem_dialogs = False  # a file that is gone is not worth a dialog
        self._password_dialogs = asking  # but a protected one still asks for its password
        # Nothing is written down until all are back: closing by force half way
        # (say, with a password being asked) must not forget the rest.
        self._restoring = True
        try:
            opened = [
                path for path in [*paths, *waited] if path.is_file() and self.open_document(path)
            ]
        finally:
            self.show_problem_dialogs = asking
            self._password_dialogs = None
            self._restoring = False
        # A file that is not there now (a USB stick not plugged in, a network
        # folder not ready) keeps its place: its tab comes back when it does.
        self._absent_tabs = [path for path in [*paths, *waited] if not path.is_file()]
        if 0 <= current < len(paths) and paths[current] in opened:
            self.document_tabs.setCurrentIndex(self.index_of_document(paths[current]))
        missing = len(paths) - len([path for path in paths if path in opened])
        if missing:
            self.statusBar().showMessage(
                self.tr("No se han encontrado {0} de los documentos de la última vez.").format(
                    missing
                ),
                STATUS_MESSAGE_MS,
            )
        self._save_session()
        return len(opened)

    def _save_session(self) -> None:
        if self._restoring:
            return
        kept = [page for page in self.documents if page.path is not None and page.remembered]
        front = self.current_document if self.documents else None
        current = kept.index(front) if front in kept else -1
        self.history.save_session([page.path for page in kept], current, self._absent_tabs)
        if self.settings.save_failed and not self._told_settings_failed:
            self._told_settings_failed = True  # said once, not at every change
            self.statusBar().showMessage(
                self.tr(
                    "No se pueden guardar los ajustes (disco lleno o protegido): "
                    "las pestañas y preferencias no se recordarán."
                ),
                STATUS_MESSAGE_MS,
            )

    def _remember_place(self, page: DocumentPage) -> None:
        if page.path is not None and page.view.page_count and page.remembered:
            self.history.remember_place(page.path, max(page.view.current_page, 0), page.mode.name)

    def _remember_current_place(self) -> None:
        if self.documents:
            self._remember_place(self.current_document)

    # ---- recovering changes that were never saved --------------------------

    def forget_old_temporary(self) -> None:
        """Empty what the program leaves in the temporary folder of Windows
        (R.6): the PDFs made from Word documents and the attached files opened,
        once unused for a day. A PDF with changes still in the recovery journal
        stays. Run at start, in a thread of its own: it never slows opening."""
        journal = self.journal

        def job() -> None:
            try:
                waiting = [found.path for found in journal.pending() + journal.discarded()]
            except Exception:  # noqa: BLE001 - an odd journal: keep every PDF
                return
            other_formats.forget_converted(keep=waiting)
            attachments.forget_opened()

        threading.Thread(target=job, name="forget-temporary", daemon=True).start()

    def offer_recovery(self) -> int:
        """After a power cut, a hang or a forced close: offer the changes back.

        Called when the program starts. Returns how many documents got their
        changes back. Saying no does not lose them: they are set aside some days.
        """
        self.journal.forget_old(save_settings.discarded_days(self.settings))
        pending = self.journal.pending()
        if not pending:
            return 0
        if self.recovery_answer is not None:
            wanted = self.recovery_answer
        elif not self.show_problem_dialogs:
            return 0  # nobody to ask (automatic checks): they stay where they are
        else:
            dialog = RecoveryDialog(
                pending,
                crashed=True,
                parent=self,
                days=save_settings.discarded_days(self.settings),
            )
            try:
                dialog.exec()
                wanted = bool(dialog.chosen)
            finally:
                dialog.deleteLater()
        if not wanted:
            for found in pending:
                self._set_aside(found)
            self.statusBar().showMessage(
                self.tr(
                    "Cambios no recuperados. Siguen en Archivo → Recuperar cambios descartados."
                ),
                STATUS_MESSAGE_MS,
            )
            return 0
        return sum(1 for found in pending if self.recover_changes(found))

    def choose_discarded_changes(self) -> None:
        """ "Archivo → Recuperar cambios descartados": choose one and bring it back."""
        self.journal.forget_old(save_settings.discarded_days(self.settings))
        dialog = RecoveryDialog(
            self.journal.discarded(),
            crashed=False,
            parent=self,
            days=save_settings.discarded_days(self.settings),
        )
        try:
            dialog.exec()
            chosen = list(dialog.chosen)
        finally:
            dialog.deleteLater()
        for found in chosen:
            self.recover_changes(found)

    def recover_changes(self, found: Pending) -> bool:
        """Put the changes of ``found`` back in its document, as changes not saved.

        The document is opened if it is not. False if it cannot be opened; the
        changes are then kept for later.
        """
        name = found.path.name
        if not found.path.is_file() or not self.open_document(found.path):
            self._set_aside(found)  # not asked again at every start, but kept
            self.statusBar().showMessage(
                self.tr("No se encuentra «{0}»: sus cambios se conservan unos días.").format(name),
                STATUS_MESSAGE_MS,
            )
            return False
        view = self.documents[self.index_of_document(found.path)].view
        entries = list(found.entries)
        if view.journal is None:
            view.journal = self.journal.of(found.path)
        if found.file == view.journal.file and not view.modified:
            view.journal.restart(entries)  # the same journal goes on, tidied up
        else:
            # First written down in the journal of the open document, then the
            # old note is thrown away: at no moment are they in neither.
            for order, undone in entries:
                view.journal.record(order, undone)
            if found.file != view.journal.file:
                self.journal.forget(found)
        view.recover(entries)
        self.statusBar().showMessage(
            self.tr("Cambios de «{0}» recuperados. Están sin guardar: pulsa Guardar.").format(name),
            STATUS_MESSAGE_MS,
        )
        return True

    def _set_aside(self, found: Pending) -> None:
        """Keep these changes for some days without offering them at every start."""
        if found.discarded:
            return
        index = self.index_of_document(found.path)
        journal = self.documents[index].view.journal if index >= 0 else None
        if journal is not None and journal.file == found.file:
            journal.discard()  # the open document starts a clean journal
        else:
            self.journal.set_aside(found)

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        recent = self.history.recent()
        for number, path in enumerate(recent, start=1):
            action = self.recent_menu.addAction(
                f"{recent_number(number)}  {path.name.replace('&', '&&')}"
            )
            action.setToolTip(str(path))
            action.setStatusTip(str(path))
            action.triggered.connect(lambda _checked=False, p=path: self.open_document(p))
        if not recent:
            self.recent_menu.addAction(self.tr("(todavía no hay ninguno)")).setEnabled(False)
            return
        self.recent_menu.addSeparator()
        self.recent_menu.addAction(self.tr("Vaciar esta lista")).triggered.connect(
            self.forget_recent
        )

    def forget_recent(self) -> None:
        self.history.forget_recent()
        self._refresh_welcome_recent()

    def _ask_password(self, path: Path) -> PdfDocument | None:
        """Ask for the password of a protected PDF. None if the user gives up."""
        asking = self._password_dialogs
        if not (self.show_problem_dialogs if asking is None else asking):
            self.statusBar().showMessage(
                self.tr("«{0}» tiene contraseña y no se ha abierto.").format(path.name),
                STATUS_MESSAGE_MS,
            )
            return None
        unlocked: list[PdfDocument] = []

        def try_password(password: str) -> bool:
            document = PdfDocument(path, password)
            if document.needs_password:
                return False
            unlocked.append(document)
            return True

        # Asked to open the same file again while its password is being asked
        # (several double clicks): one question is enough, bring it to the front.
        key = str(path.absolute())
        waiting = self._password_questions.get(key)
        if waiting is not None:
            waiting.raise_()
            waiting.activateWindow()
            return None
        dialog = PasswordDialog(path.name, try_password, self)
        self._password_questions[key] = dialog
        try:
            accepted = dialog.exec() == PasswordDialog.DialogCode.Accepted
        finally:
            self._password_questions.pop(key, None)
            dialog.deleteLater()
        return unlocked[-1] if accepted and unlocked else None

    def open_from_another_copy(self, files: list[str]) -> None:
        """The program was started again while open: show its files here, in front."""
        # First the window, then the files: a file may ask something (a password)
        # and the question must come up in front, over a window that is in view.
        self.bring_to_front()
        for file in files:
            self.open_document(file)

    def bring_to_front(self) -> None:
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def close_document(self, index: int | None = None, ask: bool = True) -> None:
        """Close a tab (the one in front if none is given).

        With changes not saved it asks first: Guardar / No guardar / Cancelar.
        """
        if index is None:
            index = self.document_tabs.currentIndex()
        if not 0 <= index < len(self.documents):
            return
        page = self.documents[index]
        page.view.finish_writing()  # what is being typed is not lost unasked
        if ask and page.view.unsaved:
            self.document_tabs.setCurrentIndex(index)  # the one being asked about, in front
            answer = self._ask_unsaved([page])
            if answer == CANCEL:
                return
            if answer == SAVE:
                self._save_then([page], lambda p=page: self._close_page(p))
                return
        self._close_page(page)

    def _close_page(self, page: DocumentPage) -> None:
        if page not in self.documents:
            return
        index = self.documents.index(page)
        if page is self.beside.page:
            self.beside.take()
            self.beside.hide()
        self.documents.pop(index)
        self._remember_place(page)
        if page.path is not None and page.remembered:
            self._closed_tabs = [path for path in self._closed_tabs if path != page.path]
            self._closed_tabs = [*self._closed_tabs, page.path][-CLOSED_TABS_KEPT:]
        self._set_changes_aside(page)
        self.document_tabs.blockSignals(True)
        self.document_tabs.removeTab(index)
        self.document_tabs.blockSignals(False)
        page.shutdown()
        self.pages.removeWidget(page)
        page.deleteLater()
        if self._compared is not None and page in self._compared[:2]:
            self.compare_window.close()  # there is nothing left to compare
        self.document_tabs.setVisible(bool(self.documents) and not self._full_screen)
        self._tab_changed(self.document_tabs.currentIndex())
        self._save_session()

    @staticmethod
    def _set_changes_aside(page: DocumentPage) -> None:
        """A document is closed without saving: its changes are kept some days."""
        if page.view.unsaved and page.view.journal is not None:
            page.view.journal.discard()

    def show_properties(self) -> None:
        """Archivo → Propiedades: asks the helper for them (the document as it
        is now, with what is not saved yet) and shows them when they come."""
        if not self.documents:
            return
        view = self.pdf_view
        with contextlib.suppress(RuntimeError, TypeError):
            view.properties_listed.disconnect(self._properties_came)
        view.properties_listed.connect(self._properties_came)
        view.want_properties()

    def _properties_came(self, facts) -> None:
        view = self.sender() if isinstance(self.sender(), PdfView) else self.pdf_view
        with contextlib.suppress(RuntimeError, TypeError):
            view.properties_listed.disconnect(self._properties_came)
        if facts is None:
            self._show_problem(
                self.tr("Propiedades del documento"),
                self.tr("No se han podido leer las propiedades de este documento."),
            )
            return
        page = next((p for p in self.documents if p.view is view), None)
        editable = facts.permissions.get("change", True) or not facts.encrypted
        dialog = PropertiesDialog(facts, page.path if page else None, editable, self)
        if self.properties_answer is not None:
            go_on = self.properties_answer(dialog)
        else:
            go_on = dialog.exec() == QDialog.DialogCode.Accepted
        order = dialog.order() if go_on else None
        if order is not None and view.set_info(order):
            self.statusBar().showMessage(
                self.tr("Descripción cambiada. Se guarda en el archivo al guardar."),
                STATUS_MESSAGE_MS,
            )

    def reopen_closed_tab(self) -> bool:
        """Ctrl+Mayús+T: open again the last document closed (in its page,
        which is remembered on closing), as in a web browser."""
        while self._closed_tabs:
            path = self._closed_tabs.pop()
            if path.is_file():
                return self.open_document(path)
        self.statusBar().showMessage(
            self.tr("No hay ninguna pestaña cerrada que volver a abrir."), STATUS_MESSAGE_MS
        )
        return False

    def close_documents(self, pages: list[DocumentPage]) -> None:
        """Close several tabs at once, asking once about those with changes."""
        pages = [page for page in pages if page in self.documents]
        for page in pages:
            page.view.finish_writing()  # what is being typed is not lost unasked
        changed = [page for page in pages if page.view.unsaved]
        if changed:
            answer = self._ask_unsaved(changed)
            if answer == CANCEL:
                return
            if answer == SAVE:
                self._save_then(changed, lambda: self._close_pages(pages))
                return
        self._close_pages(pages)

    def _close_pages(self, pages: list[DocumentPage]) -> None:
        for page in pages:
            self._close_page(page)

    def _tab_menu(self, index: int, where: QPoint) -> None:
        """Right click on a tab: what can be done with that document."""
        menu = self.tab_menu(index)
        if menu is not None:
            menu.exec(where)

    def tab_menu(self, index: int) -> QMenu | None:
        """The menu of the tab ``index`` (right click on it)."""
        if not 0 <= index < len(self.documents):
            return None
        page = self.documents[index]
        menu = QMenu(self)
        if len(self.documents) > 1:
            shown = page is self.beside_page
            menu.addAction(
                self.tr("Dejar de verlo al lado") if shown else self.tr("Ver al lado"),
                lambda: self._beside_from_tab(index),
            )
            menu.addSeparator()
        menu.addAction(self.tr("Cerrar"), lambda: self.close_document(index))
        others = [other for other in self.documents if other is not page]
        close_others = menu.addAction(
            self.tr("Cerrar las demás"), lambda: self.close_documents(others)
        )
        close_others.setEnabled(bool(others))
        right = self.documents[index + 1 :]
        close_right = menu.addAction(
            self.tr("Cerrar las de la derecha"), lambda: self.close_documents(right)
        )
        close_right.setEnabled(bool(right))
        reopen = menu.addAction(self.reopen_tab_action.text(), self.reopen_closed_tab)
        reopen.setShortcut(self.reopen_tab_action.shortcut())
        reopen.setEnabled(bool(self._closed_tabs))
        if page.path is not None and page.remembered:
            menu.addSeparator()
            menu.addAction(self.tr("Abrir la carpeta"), lambda: show_in_folder(page.path))
            menu.addAction(
                self.tr("Copiar la ruta del archivo"),
                lambda: QApplication.clipboard().setText(str(page.path)),
            )
        return menu

    def step_tab(self, step: int) -> None:
        """Go to the next (1) or the previous (-1) tab, round and round."""
        if len(self.documents) > 1:
            index = (self.document_tabs.currentIndex() + step) % len(self.documents)
            self.document_tabs.setCurrentIndex(index)

    def _tab_moved(self, origin: int, destination: int) -> None:
        self.documents.insert(destination, self.documents.pop(origin))
        self._save_session()

    def _tab_changed(self, _index: int) -> None:
        """Another document is in front (or none): show it and follow it."""
        page = self.current_document
        left, self._front_page = self._front_page, page if self.documents else None
        if left is not None:
            left.last_seen = time.monotonic()  # out of sight from now
        if left is not None and left is not page:
            self._autosave_page(left)  # "guardar solo" also saves when leaving a tab
        if self.documents:
            if page is self.beside.page:
                self._keep_one_in_front()
            else:
                self.pages.setCurrentWidget(page)
            self.beside.set_active(page is self.beside.page)
            self.setWindowTitle(f"{page.title} – {APP_NAME}")
            page.view.setFocus()
            if page.mode is not self._mode:
                self.set_mode(page.mode)  # every document keeps its work mode
        else:
            self._refresh_welcome_recent()
            self.pages.setCurrentWidget(self.welcome)
            self.setWindowTitle(APP_NAME)
        self.page_box.set_view(page.view)
        self.zoom_control.set_view(page.view)
        self._refresh_places()
        self.translate_panel.set_view(page.view if self.documents else None)
        self.read_aloud_bar.front_changed(page.view)
        self.auto_scroll_bar.front_changed(page.view)
        if self.word_count_dialog is not None and self.word_count_dialog.view is not page.view:
            self.word_count_dialog.close()
        # The box at the top shows what is being searched in this document.
        searching = page.search_panel.isVisible()
        self.search_box.setText(page.search_panel.box.text() if searching else "")
        self.side_panel_action.setChecked(page.side_panel.isVisible())
        self._refresh_save_actions()
        self._refresh_edit_actions()
        self._show_speed(page)
        if self._full_screen:
            self._hide_panels_for_full_screen()

    # ---- two documents side by side ------------------------------------------

    @property
    def beside_page(self) -> DocumentPage | None:
        return self.beside.page

    def _front_half(self) -> DocumentPage | None:
        """The document shown on the left half."""
        widget = self.pages.currentWidget()
        return widget if widget in self.documents else None

    def _keep_one_in_front(self) -> None:
        """The left half always shows a document that is not the one beside."""
        if self._front_half() is not None:
            return
        others = [page for page in self.documents if page is not self.beside.page]
        if others:
            self.pages.setCurrentWidget(others[0])
        else:
            self.stop_beside()

    def toggle_beside(self) -> None:
        """See two documents at once, or stop: the button of the tool bar."""
        if self.beside.page is not None:
            self.stop_beside()
            return
        if not self.documents:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return
        front = self.current_document
        others = [page for page in self.documents if page is not front]
        if len(others) == 1:
            self.show_beside(others[0])
        elif others:
            menu = QMenu(self)
            menu.setTitle(self.tr("¿Qué documento quieres ver al lado?"))
            for page in others:
                menu.addAction(page.title, lambda p=page: self.show_beside(p))
            self.beside_menu = menu  # the tests pick from it
            menu.popup(QCursor.pos())
        else:
            self.statusBar().showMessage(
                self.tr("Elige el otro documento: se abrirá al lado."), STATUS_MESSAGE_MS
            )
            before = set(self.documents)
            self.choose_and_open()
            opened = [page for page in self.documents if page not in before]
            if opened:
                self.document_tabs.setCurrentIndex(self.documents.index(front))
                self.show_beside(opened[-1])

    def show_beside(self, page: DocumentPage) -> bool:
        """Put an open document on the right half, beside the one in front."""
        if page not in self.documents:
            return False
        if self.beside.page is page:
            return True
        if self.beside.page is not None:
            self.stop_beside()
        front = self._front_half()
        if front is page or front is None:  # another one goes to the left half
            others = [other for other in self.documents if other is not page]
            if not others:
                return False
            self.document_tabs.setCurrentIndex(self.documents.index(others[0]))
        self.pages.removeWidget(page)
        page.view.set_markup_tool("")  # it is there to be read: no boxes of a tool over it
        self.beside.put(page)
        self.beside.show()
        width = max(2, self.halves.width())
        self.halves.setSizes([width // 2, width - width // 2])
        # Each half is narrower now: both are shown at a comfortable size again.
        QTimer.singleShot(0, self, self._fit_halves)
        self.document_tabs.setTabToolTip(
            self.documents.index(page), self.tr("{0} (al lado)").format(page.path or page.title)
        )
        self._tab_changed(self.document_tabs.currentIndex())
        return True

    def _fit_halves(self) -> None:
        for page in (self._front_half(), self.beside.page):
            if page is not None and page.view.page_count:
                page.view.fit_comfortable()

    def stop_beside(self) -> None:
        """Back to one document at a time; the one beside keeps its tab."""
        self.cancel_link()
        page = self.beside.take()
        self.beside.hide()
        if page is None:
            return
        self.pages.addWidget(page)
        if page in self.documents:
            index = self.documents.index(page)
            self.document_tabs.setTabToolTip(index, str(page.path or page.title))
        self._tab_changed(self.document_tabs.currentIndex())
        QTimer.singleShot(0, self, self._fit_halves)

    def _beside_from_tab(self, index: int) -> None:
        """Right click on a tab: see it beside the one in front, or stop."""
        if not 0 <= index < len(self.documents):
            return
        page = self.documents[index]
        if page is self.beside.page:
            self.stop_beside()
        else:
            self.show_beside(page)

    def _focus_moved(self, _old, new) -> None:
        """A click or Tab into one half: the tools act on its document."""
        if new is None or self.beside.page is None:
            return
        if self.beside.isAncestorOf(new):
            wanted = self.beside.page
        elif self.pages.isAncestorOf(new):
            wanted = self._front_half()
        else:
            return
        if wanted is not None and wanted is not self.current_document:
            self.document_tabs.setCurrentIndex(self.documents.index(wanted))

    # ---- forms ------------------------------------------------------------------

    def fill_form(self) -> bool:
        """ "Rellenar campos": the keyboard goes to the first field of the form."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if view.focus_field(+1) is None:
            if self.current_document.xfa is not None:
                self._say_only_adobe_fills()
                return False
            self.statusBar().showMessage(
                self.tr("Este documento no tiene campos de formulario."),
                STATUS_MESSAGE_MS,
            )
            return False
        self.statusBar().showMessage(
            self.tr("Escribe y pulsa Tab para pasar al siguiente campo; Esc para terminar."),
            STATUS_MESSAGE_MS,
        )
        return True

    @property
    def my_data(self) -> MyData:
        """One's own data ("Yo")."""
        return self.my_profiles.mine

    @property
    def my_profiles(self) -> Profiles:
        return Profiles.from_settings(
            self.settings.get(my_data.SETTING), self.settings.get(my_data.PROFILES_SETTING)
        )

    def _author_chosen(self, author: str) -> None:
        """The name the answers to notes are signed with: the same everywhere."""
        self.settings.set(AUTHOR_SETTING, author)
        for page in self.documents:
            page.view.note_author = author

    def _my_data_items(self) -> list[tuple[str, list[tuple[str, str]]]]:
        """(profile, [(datum, value)…]) of the profiles with data."""
        return [
            (
                profile_title(self, profile),
                [(datum_names(self, profile.kind)[key], value) for key, value in profile.filled()],
            )
            for profile in self.my_profiles.filled
        ]

    def edit_my_data(self) -> bool:
        """Write or change «Mis datos» (kept only on this computer)."""
        answer = self.my_data_answer
        if answer is None:
            dialog = MyDataDialog(self.my_profiles, self)
            if not dialog.exec():
                return False
            answer = dialog.profiles
        if isinstance(answer, MyData):  # only one's own data, the rest as it was
            answer = Profiles((answer, *self.my_profiles.profiles[1:]))
        mine, others = answer.to_settings()
        self.settings.set(my_data.SETTING, mine)
        self.settings.set(my_data.PROFILES_SETTING, others)
        return True

    def _my_data_fills(self, data: MyData) -> list:
        """The empty fields of the form that ask for one of the data, with it."""
        view = self.pdf_view
        wanted = []
        for page in range(view.page_count):
            for field in view.fields_of(page) if page in view._fields else ():
                if field.read_only or field.value or field.kind not in (FORM_TEXT, COMBO):
                    continue
                key = data.datum_for(field.label, field.name)
                value = data.value(key) if key else ""
                if value and field.kind == COMBO and not field.editable:
                    value = choice_for(value, field.choices) or ""
                if value:
                    wanted.append((field, value))
        return wanted

    def show_my_data(self) -> QMenu | None:
        """«Mis datos»: put them all in the form at once, or one where it is
        clicked. With several profiles, each has its own entries."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return None
        if self.current_document.xfa is XfaKind.DYNAMIC:
            self._say_only_adobe_fills()  # its pages are only "Please wait…"
            return None
        if self.my_profiles.empty and not self.edit_my_data():
            return None
        profiles = self.my_profiles.filled
        if not profiles:
            return None
        several = len(profiles) > 1
        menu = QMenu(self)
        fills = [(profile, self._my_data_fills(profile)) for profile in profiles]
        fills = [(profile, found) for profile, found in fills if found]
        for profile, found in fills:
            if several:
                text = self.tr("Rellenar con «{0}» ({1} campos)").format(
                    profile_title(self, profile), len(found)
                )
            else:
                text = self.tr("Rellenar el formulario con mis datos ({0} campos)").format(
                    len(found)
                )
            menu.addAction(text).triggered.connect(
                lambda _checked=False, p=profile: self.fill_with_my_data(p)
            )
        if fills:
            menu.addSeparator()
        for profile in profiles:
            place = menu.addMenu(profile_title(self, profile)) if several else menu
            names = datum_names(self, profile.kind)
            for key, value in profile.filled():
                place.addAction(f"{names[key]}: {value}").triggered.connect(
                    lambda _checked=False, v=value: self.put_datum(v)
                )
        menu.addSeparator()
        menu.addAction(self.tr("Editar mis datos…")).triggered.connect(
            lambda _checked=False: self.edit_my_data()
        )
        self.my_data_menu = menu  # the tests pick from it
        menu.popup(QCursor.pos())
        return menu

    def fill_with_my_data(self, profile: MyData | None = None) -> int:
        """Every empty field that asks for one of the data of ``profile`` (one's
        own if not said) gets it, as one change."""
        profile = profile or self.my_data
        filled = self.pdf_view.fill_many(self._my_data_fills(profile))
        if filled:
            self.statusBar().showMessage(
                self.tr("Los datos se han puesto en {0} campos. Ctrl+Z lo deshace.").format(filled),
                STATUS_MESSAGE_MS,
            )
        else:
            self.statusBar().showMessage(
                self.tr("No hay campos vacíos que pidan estos datos."), STATUS_MESSAGE_MS
            )
        return filled

    def put_datum(self, value: str) -> None:
        """One datum, to put with a click where it goes (in a field: at once)."""
        view = self.pdf_view
        editor = view.field_editor
        if editor is not None:  # a field being written: the datum goes in it
            editor.box.setFocus()
            if hasattr(editor.box, "insert"):
                editor.box.insert(value)
            else:
                editor.box.insertPlainText(value)
            return
        view.clear_selection()
        view.set_markup_tool(TEXT_BOX)
        view.text_to_put = value
        self.statusBar().showMessage(
            self.tr("Haz clic donde quieras poner «{0}» (Esc: dejarlo).").format(value),
            STATUS_MESSAGE_MS,
        )
        self._refresh_edit_actions()

    # ---- stamps ------------------------------------------------------------------

    @property
    def stamp_size(self) -> float:
        size = self.settings.get(stamps.SIZE_SETTING)
        return float(size) if size in stamps.SIZES else stamps.DEFAULT_SIZE

    def show_stamps(self) -> QMenu | None:
        """«Sellos»: a mark or a stamp to put with a click wherever it goes."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            self._refresh_edit_actions()
            return None
        menu = QMenu(self)
        in_hand = view.stamp if view.markup_tool == "stamp" else None
        if in_hand is not None:  # pressed again: another one, or leave it
            menu.addAction(self.tr("Dejar de poner sellos")).triggered.connect(
                lambda _checked=False: self.leave_stamps()
            )
            menu.addSeparator()

        def offer(where: QMenu, stamp: Stamp, name: str):
            action = where.addAction(name)
            action.setCheckable(stamp == in_hand)
            action.setChecked(stamp == in_hand)
            action.triggered.connect(lambda _checked=False, s=stamp: self.use_stamp(s))
            return action

        today = Stamp(stamps.TODAY).text()
        for stamp, name in (
            (Stamp(stamps.CHECK), self.tr("✓  Marca")),
            (Stamp(stamps.CROSS), self.tr("✗  Cruz")),
            (Stamp(stamps.DOT), self.tr("●  Punto")),
            (Stamp(stamps.TODAY), self.tr("Fecha de hoy ({0})").format(today)),
            (Stamp(stamps.RECEIVED, self.tr("Recibido")), self._received_label()),
        ):
            offer(menu, stamp, name)
        ready = menu.addMenu(self.tr("Pagado, copia, aprobado…"))
        for words, color in (
            (self.tr("PAGADO"), stamps.GREEN),
            (self.tr("APROBADO"), stamps.GREEN),
            (self.tr("CONFORME"), stamps.GREEN),
            (self.tr("REVISADO"), stamps.GREEN),
            (self.tr("COPIA"), stamps.BLUE),
            (self.tr("BORRADOR"), stamps.BLUE),
            (self.tr("URGENTE"), stamps.RED),
            (self.tr("CONFIDENCIAL"), stamps.RED),
            (self.tr("ANULADO"), stamps.RED),
        ):
            offer(ready, stamps.own_stamp(words, color), words)
        own = stamps.own_stamps(self.settings.get(stamps.OWN_SETTING))
        if own:
            menu.addSeparator()
            for stamp in own:
                offer(menu, stamp, stamp.name)
        with_picture = self.picture_stamps
        if with_picture:
            menu.addSeparator()
            for name, file in with_picture:
                png = stamps.load_picture(self.stamps_folder, file)
                if png is None:
                    continue
                picture = QPixmap()
                picture.loadFromData(png, "PNG")
                offer(menu, Stamp(stamps.PICTURE, name, png), name).setIcon(QIcon(picture))
        menu.addSeparator()
        menu.addAction(self.tr("Nuevo sello…")).triggered.connect(
            lambda _checked=False: self.new_stamp()
        )
        menu.addAction(
            self.tr("Nuevo sello con imagen (sello de empresa, logotipo)…")
        ).triggered.connect(lambda _checked=False: self.new_picture_stamp())
        menu.addAction(self.tr("Sello «Recibido»: número de entrada…")).triggered.connect(
            lambda _checked=False: self.set_up_received()
        )
        if own or with_picture:
            forget = menu.addMenu(self.tr("Quitar un sello"))
            for stamp in own:
                forget.addAction(stamp.name).triggered.connect(
                    lambda _checked=False, s=stamp: self.forget_stamp(s)
                )
            for name, file in with_picture:
                forget.addAction(name).triggered.connect(
                    lambda _checked=False, f=file: self.forget_picture_stamp(f)
                )
        sizes = menu.addMenu(self.tr("Tamaño"))
        for size, name in zip(
            stamps.SIZES,
            (self.tr("Pequeño"), self.tr("Normal"), self.tr("Grande"), self.tr("Muy grande")),
            strict=True,
        ):
            action = sizes.addAction(name)
            action.setCheckable(True)
            action.setChecked(size == self.stamp_size)
            action.triggered.connect(lambda _checked=False, s=size: self.set_stamp_size(s))
        self.stamps_menu = menu  # the tests pick from it
        self._refresh_edit_actions()  # the button says whether one is in hand
        button = self.mode_toolbars[Mode.FILL_SIGN].widgetForAction(self.feature_actions["stamps"])
        if button is not None and button.isVisible() and button.underMouse():
            menu.popup(button.mapToGlobal(QPoint(0, button.height())))  # not over the bar
        else:
            menu.popup(QCursor.pos())
        return menu

    def set_stamp_size(self, size: float) -> None:
        """How big they are put, also the one in hand."""
        self.settings.set(stamps.SIZE_SETTING, size)
        self.pdf_view.stamp_size = self.stamp_size

    def leave_stamps(self) -> None:
        self.pdf_view.use_stamp(None)
        self._refresh_edit_actions()

    def use_stamp(self, stamp: Stamp) -> None:
        view = self.pdf_view
        view.stamp_size = self.stamp_size
        view.received_maker = self.make_received
        view.received_look = lambda: self.make_received(give_number=False)
        view.use_stamp(stamp)
        self.statusBar().showMessage(
            self.tr("Haz clic donde quieras ponerlo; cada clic pone otro (Esc: dejarlo)."),
            STATUS_MESSAGE_MS,
        )
        self._refresh_edit_actions()

    def new_stamp(self) -> bool:
        """A stamp with words of one's own («Pagado», «Copia»…), kept for next time."""
        stamp = self.new_stamp_answer
        if stamp is None:
            dialog = WordsStampDialog(self)
            if not dialog.exec():
                return False
            stamp = dialog.stamp()
        if not stamp.words:
            return False
        own = stamps.own_stamps(self.settings.get(stamps.OWN_SETTING))
        if stamp not in own:
            self._keep_own_stamps([*own, stamp][-stamps.MOST_OWN :])
        if self.pdf_view.page_count:
            self.use_stamp(stamp)
        return True

    def forget_stamp(self, stamp: Stamp) -> None:
        own = stamps.own_stamps(self.settings.get(stamps.OWN_SETTING))
        self._keep_own_stamps([kept for kept in own if kept != stamp])

    def _keep_own_stamps(self, own: list[Stamp]) -> None:
        self.settings.set(stamps.OWN_SETTING, [stamp.to_setting() for stamp in own])

    # ---- stamps made of a picture (company seal, logo) and «Recibido» -----------

    @property
    def stamps_folder(self) -> Path:
        return self.settings.path.parent / stamps.PICTURES_FOLDER

    @property
    def picture_stamps(self) -> list[tuple[str, str]]:
        """(name, file) of the stamps made of a picture."""
        return stamps.picture_stamps(self.settings.get(stamps.PICTURES_SETTING))

    def _company_names(self) -> list[str]:
        """The names of the companies of «Mis datos», to suggest them."""
        names = []
        for profile in self.my_profiles.profiles:
            name = profile.value(my_data.COMPANY_NAME) if profile.kind == my_data.COMPANY else ""
            if name and name not in names:
                names.append(name)
        return names

    def new_picture_stamp(self) -> bool:
        """«Nuevo sello con imagen…»: the company's seal or logo, kept for next
        time and taken in hand."""
        answer = self.picture_stamp_answer
        if answer is None:
            companies = self._company_names()
            dialog = PictureStampDialog(
                self.tr("Sello de {0}").format(companies[0]) if companies else "", self
            )
            if not dialog.exec():
                return False
            answer = (dialog.stamp_name, dialog.png)
        name, png = answer
        try:
            stored = stamps.add_picture_stamp(
                self.stamps_folder, self.settings.get(stamps.PICTURES_SETTING), name, png
            )
        except (OSError, ValueError):
            QMessageBox.warning(
                self,
                self.tr("Nuevo sello"),
                self.tr("No se ha podido guardar. Comprueba que queda sitio en el disco."),
            )
            return False
        self.settings.set(stamps.PICTURES_SETTING, stored)
        if self.pdf_view.page_count:
            self.use_stamp(Stamp(stamps.PICTURE, " ".join(name.split())[:60], png))
        return True

    def forget_picture_stamp(self, file: str) -> None:
        self.settings.set(
            stamps.PICTURES_SETTING,
            stamps.forget_picture_stamp(
                self.stamps_folder, self.settings.get(stamps.PICTURES_SETTING), file
            ),
        )

    @property
    def received(self) -> stamps.Received:
        return stamps.Received.from_setting(self.settings.get(stamps.RECEIVED_SETTING))

    def _received_label(self) -> str:
        received = self.received
        if not received.numbered:
            return self.tr("Recibido (con fecha)")
        now = datetime.now()
        return self.tr("Recibido (con fecha y n.º {0})").format(
            received.entry_text(received.number_now(now), now)
        )

    def put_received(self) -> bool:
        """«Recibido con número de entrada»: take it in hand."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        self.use_stamp(Stamp(stamps.RECEIVED, self.tr("Recibido")))
        return True

    def set_up_received(self) -> bool:
        """«Sello «Recibido»…»: its number, its time and its heading."""
        chosen = self.received_answer
        if chosen is None:
            dialog = ReceivedDialog(self.received, self._company_names(), self)
            if not dialog.exec():
                return False
            chosen = dialog.received()
        self.settings.set(stamps.RECEIVED_SETTING, chosen.to_setting())
        return True

    def make_received(self, give_number: bool = True) -> tuple[bytes, str] | None:
        """The picture of the next «Recibido» and its words; its number is
        given (the next one will be one more), unless it is only to see it."""
        received = self.received
        now = datetime.now()
        lines = stamps.received_lines(received, now, self.tr("RECIBIDO"))
        try:
            png = stamps.received_picture(lines, 1 if received.heading else 0)
        except Exception:
            return None
        if received.numbered and give_number:
            self.settings.set(stamps.RECEIVED_SETTING, received.given(now).to_setting())
        return png, " ".join(lines)

    # ---- the saved signature and initials ---------------------------------------

    @property
    def signature_folder(self) -> Path:
        return self.settings.path.parent / my_signature.FOLDER

    def saved_signature(self, kind: str) -> bytes | None:
        return my_signature.load(self.signature_folder, kind)

    def _suggested_words(self, kind: str) -> str:
        """What a written signature says at first: one's name, or its initials."""
        name = self.my_data.value(my_data.FULL_NAME)
        if kind == my_signature.SIGNATURE:
            return name
        return " ".join(f"{word[0].upper()}." for word in name.split() if word[0].isalpha())

    def make_signature(self, kind: str) -> bool:
        """Make (or make again) one's signature or initials and keep it."""
        png = self.signature_answer
        if png is None:
            dialog = SignatureDialog(kind, self._suggested_words(kind), self)
            if not dialog.exec():
                return False
            png = dialog.png
        if not png:
            return False
        try:
            my_signature.save(self.signature_folder, kind, png)
        except OSError:
            QMessageBox.warning(
                self,
                self.tr("Mi firma"),
                self.tr("No se ha podido guardar. Comprueba que queda sitio en el disco."),
            )
            return False
        self.statusBar().showMessage(
            self.tr("Iniciales guardadas.")
            if kind == my_signature.INITIALS
            else self.tr("Firma guardada."),
            STATUS_MESSAGE_MS,
        )
        return True

    def forget_signature(self, kind: str) -> bool:
        initials = kind == my_signature.INITIALS
        sure = self.forget_signature_answer
        if sure is None:
            sure = (
                QMessageBox.question(
                    self,
                    self.tr("Quitar mis iniciales") if initials else self.tr("Quitar mi firma"),
                    self.tr(
                        "¿Quitar tus iniciales guardadas? Los documentos ya firmados no cambian."
                    )
                    if initials
                    else self.tr(
                        "¿Quitar tu firma guardada? Los documentos ya firmados no cambian."
                    ),
                )
                == QMessageBox.StandardButton.Yes
            )
        if sure:
            my_signature.forget(self.signature_folder, kind)
        return bool(sure)

    @property
    def date_with_signature(self) -> bool:
        """Whether today's date is written under the signature (yes, unless said)."""
        return self.settings.get(DATE_SETTING) is not False

    def put_signature(self, kind: str = my_signature.SIGNATURE, every_page: bool = False) -> bool:
        """Take the signature (or the initials) in hand: a click puts it (with
        ``every_page``, on every page in the same place)."""
        view = self.pdf_view
        png = self.saved_signature(kind)
        if view.page_count == 0 or png is None:
            return False
        initials = kind == my_signature.INITIALS
        date = "" if initials or not self.date_with_signature else stamps.Stamp(stamps.TODAY).text()
        view.use_picture(
            png,
            self.tr("Iniciales") if initials else self.tr("Firma"),
            pictures.INITIALS_WIDTH if initials else pictures.SIGNATURE_WIDTH,
            date,
            every_page,
        )
        self.statusBar().showMessage(
            self.tr(
                "Haz clic donde van en esta página: se ponen en el mismo sitio de todas "
                "(Ctrl+Z las quita todas; Esc: dejarlo)."
            )
            if every_page
            else self.tr(
                "Haz clic donde va. Después puedes moverla y cambiar su tamaño (Esc: dejarlo)."
            ),
            STATUS_MESSAGE_MS,
        )
        self._refresh_edit_actions()
        return True

    def initials_everywhere(self) -> bool:
        """«Iniciales en todas las páginas»: made first if there are none yet."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if self.saved_signature(my_signature.INITIALS) is None and not self.make_signature(
            my_signature.INITIALS
        ):
            return False
        return self.put_signature(my_signature.INITIALS, every_page=True)

    def show_signature(self) -> QMenu | None:
        """«Firmar»: the first time, make the signature; then put it with a click."""
        view = self.pdf_view
        if view.markup_tool == SIGN_TOOL:
            view.use_picture(None)  # pressed again: leave it
            self._refresh_edit_actions()
            return None
        if self.saved_signature(my_signature.SIGNATURE) is None:
            if self.make_signature(my_signature.SIGNATURE) and view.page_count:
                self.put_signature()
            return None
        menu = QMenu(self)
        opened = view.page_count > 0
        for kind, put in (
            (my_signature.SIGNATURE, self.tr("Poner mi firma")),
            (my_signature.INITIALS, self.tr("Poner mis iniciales")),
        ):
            saved = self.saved_signature(kind)
            if saved is None:
                continue
            action = menu.addAction(put)
            picture = QPixmap()
            picture.loadFromData(saved, "PNG")
            action.setIcon(QIcon(picture))
            action.setEnabled(opened)
            action.triggered.connect(lambda _checked=False, k=kind: self.put_signature(k))
            if kind == my_signature.INITIALS:
                everywhere = menu.addAction(self.tr("Poner mis iniciales en todas las páginas"))
                everywhere.setEnabled(opened)
                everywhere.triggered.connect(lambda _checked=False: self.initials_everywhere())
        dated = menu.addAction(self.tr("Poner la fecha de hoy debajo de la firma"))
        dated.setCheckable(True)
        dated.setChecked(self.date_with_signature)
        dated.toggled.connect(lambda on: self.settings.set(DATE_SETTING, bool(on)))
        menu.addSeparator()
        for kind, change, make, forget in (
            (
                my_signature.SIGNATURE,
                self.tr("Cambiar mi firma…"),
                self.tr("Crear mi firma…"),
                self.tr("Quitar mi firma"),
            ),
            (
                my_signature.INITIALS,
                self.tr("Cambiar mis iniciales…"),
                self.tr("Crear mis iniciales…"),
                self.tr("Quitar mis iniciales"),
            ),
        ):
            saved = self.saved_signature(kind)
            menu.addAction(change if saved else make).triggered.connect(
                lambda _checked=False, k=kind: self.make_signature(k)
            )
            if saved:
                menu.addAction(forget).triggered.connect(
                    lambda _checked=False, k=kind: self.forget_signature(k)
                )
        self.signature_menu = menu  # the tests pick from it
        menu.popup(QCursor.pos())
        return menu

    def _form_found(self, page: DocumentPage) -> None:
        if page.closed_by_signature:
            return  # nothing to fill: it was told on opening it
        if page is self.current_document and page.view.markup_tool != FORM_TOOL:
            self.statusBar().showMessage(
                self.tr(
                    "Este documento es un formulario: haz clic en un campo para rellenarlo "
                    "(Tab pasa al siguiente)."
                ),
                STATUS_MESSAGE_MS,
            )

    # ---- links between documents ---------------------------------------------

    def link_selection(self) -> bool:
        """ "Enlazar a…": the words selected lead to a place of another document."""
        view = self.pdf_view
        if view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return False
        if not view.ask_link():
            self.statusBar().showMessage(
                self.tr(
                    "Selecciona primero las palabras que quieres enlazar "
                    "(o haz clic derecho en una nota)."
                ),
                STATUS_MESSAGE_MS,
            )
            return False
        return True

    def _link_change_asked(self, source: DocumentPage, number: int, link) -> bool:
        """«Cambiar el enlace…»: the same words lead to another place."""
        rects = tuple(rect for _xref, rect in link.parts)
        words = getattr(link, "address", "").removeprefix("mailto:")
        if isinstance(link, DocLink):
            words = Path(link.file).name
        elif not words:
            words = self.tr("Página {0}").format(link.page + 1)
        return self._link_asked(source, (number, rects), words, link)

    def _link_asked(self, source: DocumentPage, area: tuple, words: str, old=None) -> bool:
        """Where it leads: a web or a page of this document is linked at once;
        another document is shown beside, at the place written, until
        "Enlazar aquí". ``old``: the link that is changed."""
        answer = self.link_answer
        if answer is None:
            folder = str(self.settings.get(LIBRARY_FOLDER_SETTING) or "")
            opened = [
                (page.title, page.path)
                for page in self.documents
                if page is not source and page.path is not None
            ]
            mine = file_key(source.path) if source.path is not None else None
            topics = []
            for path in topics_in(folder):
                if file_key(path) == mine:
                    continue
                try:
                    name = str(path.relative_to(folder))
                except ValueError:
                    name = path.name
                topics.append((name, path))
            here = str(source.path.parent) if source.path is not None else ""
            dialog = LinkDialog(
                words,
                opened,
                topics,
                folder or here,
                self,
                source.view.page_count,
                source.view.outline,
                old,
            )
            if not dialog.exec() or dialog.answer is None:
                return False
            answer = dialog.answer
        if isinstance(answer, LinkTarget):
            if not source.view.add_page_link(answer, area, old):
                return False
            leads = answer.address or self.tr("Página {0}").format(answer.page + 1)
            self.statusBar().showMessage(
                self.tr("Enlace hecho: lleva a {0}.").format(leads), STATUS_MESSAGE_MS
            )
            return True
        if source.path is None:
            self.statusBar().showMessage(
                self.tr("Guarda antes este documento: el enlace cuenta desde su carpeta."),
                STATUS_MESSAGE_MS,
            )
            return False
        target_path, where = Path(answer[0]), answer[1].strip()
        if file_key(target_path) == file_key(source.path):
            self.statusBar().showMessage(
                self.tr("Para un sitio de este mismo documento, elige «A otra página»."),
                STATUS_MESSAGE_MS,
            )
            return False
        target = self._open_beside(source, target_path)
        if target is None:
            return False
        if where.isdigit():
            target.view.scroll_to_page(int(where) - 1)
        elif where:
            lost = self.tr("No se ha encontrado «{0}»: ve tú al sitio.").format(where)
            if target.view.go_to_place(where):
                target.view.place_answered.connect(
                    lambda found: found or self.statusBar().showMessage(lost, STATUS_MESSAGE_MS),
                    Qt.ConnectionType.SingleShotConnection,
                )
            else:
                self.statusBar().showMessage(lost, STATUS_MESSAGE_MS)
        self._pending_link = (source, area, target, old)
        self.beside.ask_link_place(words)
        return True

    def _open_beside(self, source: DocumentPage, path: Path) -> DocumentPage | None:
        """Open ``path`` (if it is not open yet) beside ``source``, which stays in front."""
        if self.index_of_document(path) < 0 and not self.open_document(path):
            return None
        target = self.documents[self.index_of_document(path)]
        if target is source or source not in self.documents:
            return None
        if self.beside.page is source:
            self.stop_beside()  # the one with the link goes to the left half
        self.document_tabs.setCurrentIndex(self.documents.index(source))
        self.show_beside(target)
        return target

    def finish_link(self) -> bool:
        """ "Enlazar aquí": the link leads to the place shown beside."""
        pending, self._pending_link = self._pending_link, None
        self.beside.end_link()
        if pending is None:
            return False
        source, area, target, old = pending
        if (
            source not in self.documents
            or target not in self.documents
            or source.path is None
            or target.path is None
        ):
            return False
        page, top = target.view.place_for_link()
        file = relative_file(source.path, target.path)
        if not source.view.add_doc_link(file, page, top, area, old):
            return False
        self.document_tabs.setCurrentIndex(self.documents.index(source))
        self.statusBar().showMessage(
            self.tr("Enlace hecho: lleva a {0}, página {1}.").format(target.title, page + 1),
            STATUS_MESSAGE_MS,
        )
        return True

    def cancel_link(self) -> None:
        self._pending_link = None
        self.beside.end_link()

    def follow_doc_link(self, source: DocumentPage, link: DocLink) -> bool:
        """A click on a link: the other document opens beside, at its place.
        If it is not where the link says, it is looked for (and the links mended)."""
        if source.path is None:
            return False
        path = resolve(source.path, link.file)
        if not path.is_file():
            found = self._find_moved(source, link.file)
            if found is None:
                found = self._ask_where_is(link.file)
            if found is None:
                return False
            source.view.change_link_file(link.file, relative_file(source.path, found))
            path = found
        target = self._open_beside(source, path)
        if target is None:
            return False
        # After both halves have taken their new size.
        QTimer.singleShot(0, target.view, lambda: target.view.go_to_link_place(link.page, link.top))
        return True

    def follow_address(self, link: PageLink) -> bool:
        """A click on a link to a web or an e-mail: it opens in the browser or
        in the mail program. Anything else (a program, a file) is never opened."""
        if link.blocked:
            self.statusBar().showMessage(
                self.tr(
                    "Ese enlace no lleva a una web ni a un correo: por seguridad, no se abre ({0})."
                ).format(link.address[:80]),
                STATUS_MESSAGE_MS * 2,
            )
            return False
        if not self.open_web_address(link.address):
            self.statusBar().showMessage(
                self.tr("No se ha podido abrir {0}.").format(link.address[:80]), STATUS_MESSAGE_MS
            )
            return False
        return True

    def go_back(self) -> bool:
        """«Volver»: where the reader was before the last jump."""
        return self._gone(self.pdf_view.go_back())

    def go_forward(self) -> bool:
        """Again to the place «Volver» came from."""
        return self._gone(self.pdf_view.go_forward())

    def _gone(self, done: bool) -> bool:
        if not done:
            self.statusBar().showMessage(
                self.tr("No hay ningún salto al que volver en este documento."), STATUS_MESSAGE_MS
            )
        self.pdf_view.setFocus()
        return done

    def _refresh_places(self) -> None:
        self.back_button.setVisible(self.pdf_view.can_go_back)

    def _find_moved(self, source: DocumentPage, file: str) -> Path | None:
        """The document of a link that is not there: an open one or a topic of
        the library with the same name, if there is only one."""
        name = PurePosixPath(file.replace("\\", "/")).name.lower()
        if not name:
            return None
        folder = str(self.settings.get(LIBRARY_FOLDER_SETTING) or "")
        found: dict[str, Path] = {}
        candidates = [page.path for page in self.documents if page.path is not None]
        for path in [*candidates, *topics_in(folder)]:
            if path.name.lower() == name and file_key(path) != file_key(source.path):
                found.setdefault(file_key(path), Path(path))
        if len(found) != 1:
            return None
        path = next(iter(found.values()))
        self.statusBar().showMessage(
            self.tr(
                "«{0}» se había movido: está en {1}. Los enlaces a él se han corregido."
            ).format(path.name, path.parent),
            STATUS_MESSAGE_MS,
        )
        return path

    def _ask_where_is(self, file: str) -> Path | None:
        """ "Documento no encontrado": the user may say where it is now."""
        name = PurePosixPath(file.replace("\\", "/")).name
        answer = self.where_is_answer
        if answer is None:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Information)
            box.setWindowTitle(self.tr("Documento no encontrado"))
            box.setText(self.tr("No se encuentra «{0}».").format(name))
            box.setInformativeText(
                self.tr(
                    "Puede que se haya movido o cambiado de nombre, o que este documento se "
                    "haya compartido sin él. Lo subrayado y las notas se siguen viendo."
                )
            )
            where = box.addButton(self.tr("¿Dónde está ahora?…"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(self.tr("Cerrar"), QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is not where:
                return None
            answer, _filter = QFileDialog.getOpenFileName(
                self,
                self.tr("¿Dónde está ahora «{0}»?").format(name),
                "",
                self.tr("Documentos PDF (*.pdf)"),
            )
        if not answer:
            self.statusBar().showMessage(
                self.tr("Documento no encontrado: «{0}».").format(name), STATUS_MESSAGE_MS
            )
            return None
        path = Path(answer)
        return path if path.is_file() else None

    def show_search(self) -> None:
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(
                self.tr("Abre un documento para poder buscar en él."), STATUS_MESSAGE_MS
            )
            return
        self.search_dock.show()
        self.search_panel.start()

    def show_replace(self) -> None:
        """«Buscar y reemplazar»: the search panel with the box of the new text."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return
        self.search_dock.show()
        self.search_panel.start_replacing()

    # ---- side panel: thumbnails and outline ------------------------------

    def show_side_panel(self, tab: Tab | None = None, remember: bool = True) -> None:
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            self.side_panel_action.setChecked(False)
            return
        if self._full_screen:
            self.set_full_screen(False)
        if tab is not None:
            self.side_panel.set_tab(tab)
        self.current_document.show_side_panel()
        self.side_panel_action.setChecked(True)
        if remember and self.side_panel.tab is not Tab.LAYERS:  # few documents have them
            self.settings.set(SIDE_PANEL_SETTING, self.side_panel.tab.value)
        self._refresh_toggles()

    def _layers_came(self, page: DocumentPage) -> None:
        """A document with layers has just been opened: say where they are."""
        first = bool(page.view.layers) and not page.has_layers
        page.has_layers = bool(page.view.layers)
        if first and page is self.current_document:
            self.statusBar().showMessage(
                self.tr("Este documento tiene capas (menú Ver)"),
                STATUS_MESSAGE_MS,
            )
            self.long_message.offer(self.tr("Ver las capas"), self.show_layers)

    def show_layers(self) -> None:
        if self.pdf_view.layers:
            self.show_side_panel(Tab.LAYERS)

    def toggle_layers(self) -> None:
        """«Capas»: the list of layers in the side panel, if there are any."""
        if self.pdf_view.page_count and not self.pdf_view.layers:
            self.statusBar().showMessage(
                self.tr("Este documento no tiene capas. Las tienen algunos planos y mapas."),
                STATUS_MESSAGE_MS,
            )
            self._refresh_toggles()
            return
        self.toggle_side_panel(Tab.LAYERS)

    def close_side_panel(self) -> None:
        self.side_dock.hide()
        self.side_panel_action.setChecked(False)
        self.settings.set(SIDE_PANEL_SETTING, "")
        self.pdf_view.setFocus()
        self._refresh_toggles()

    def add_bookmark(self) -> None:
        """Bookmark the place being read; it is listed first in the Índice."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return
        title = self.pdf_view.add_bookmark()
        if title:
            self.statusBar().showMessage(
                self.tr("Marcador «{0}» puesto. Lo tienes en el Índice (F4).").format(title),
                STATUS_MESSAGE_MS,
            )

    def edit_outline(self) -> None:
        """Open the index of the document, ready to be changed."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return
        self.show_side_panel(Tab.OUTLINE)
        self.side_panel.outline.setFocus()
        self.statusBar().showMessage(
            self.tr(
                "«Añadir apartado» pone uno nuevo. Arrástralos para ordenarlos; con el botón "
                "derecho les cambias el nombre o los quitas."
            ),
            STATUS_MESSAGE_MS,
        )

    def toggle_side_panel(self, tab: Tab | None = None) -> None:
        """Open the panel, or close it if it already shows what is asked."""
        showing = self.side_dock.isVisible()
        if showing and (tab is None or tab is self.side_panel.tab):
            self.close_side_panel()
        else:
            self.show_side_panel(tab)

    def _side_tab_changed(self, tab: Tab) -> None:
        if self.side_dock.isVisible() and tab is not Tab.LAYERS:
            self.settings.set(SIDE_PANEL_SETTING, tab.value)
        self._refresh_toggles()

    def close_search(self) -> None:
        self.search_dock.hide()
        self.search_box.clear()
        self.pdf_view.setFocus()

    # ---- the search box at the top ---------------------------------------

    def _top_search_typed(self, text: str) -> None:
        """Typed in the box at the top: the panel of the document searches it."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(
                self.tr("Abre un documento para poder buscar en él."), STATUS_MESSAGE_MS
            )
            return
        self.search_dock.show()  # the list of results; the cursor stays up here
        self.search_panel.box.setText(text)

    def _top_search_enter(self) -> None:
        if self.pdf_view.page_count and self.search_box.text():
            self.search_dock.show()
            self.search_panel.box.setText(self.search_box.text())
            self.search_panel.enter_pressed()

    def _panel_search_typed(self, text: str) -> None:
        """Typed in the panel of a document: the box at the top says the same."""
        if self.sender() is self.search_panel.box and self.search_box.text() != text:
            self.search_box.setText(text)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt naming)
        """In the search box at the top: arrows walk the results, Esc ends the search."""
        if watched is self.search_box and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) or (
                shift and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            ):
                if self.pdf_view.page_count:
                    if key == Qt.Key.Key_Down:
                        self.search_panel.go_next()
                    else:
                        self.search_panel.go_previous()
                return True
            if key == Qt.Key.Key_Escape:
                if self.pdf_view.page_count:
                    self.search_panel.close_search()
                else:
                    self.search_box.clear()
                return True
        return super().eventFilter(watched, event)

    # ---- text recognition (OCR) -----------------------------------------

    def recognize_text(self, page: DocumentPage | None = None) -> bool:
        """Read the text of the scanned pages of a document, in the background.

        Its pages go on being read meanwhile; the strip above them shows how far
        it has got, with Cancelar. A document whose scans already have their
        text asks which pages to recognise again. False if nothing starts.
        """
        page = self._page_for_recognition(page)
        if page is None:
            return False
        view = page.view
        if not view.scanned_known:
            # Still looking at the pages: it starts as soon as they are known.
            page.recognize_when_known = True
            self.statusBar().showMessage(
                self.tr("Buscando las páginas escaneadas…"), STATUS_MESSAGE_MS
            )
            return True
        if not view.scanned_pages:
            if view.recognised_pages:
                return self.recognize_again(page)
            page.ocr_banner.finish()
            self.statusBar().showMessage(
                self.tr("Este documento ya tiene texto: no hay páginas escaneadas que reconocer."),
                STATUS_MESSAGE_MS,
            )
            return False
        return self._start_recognition(page, view.scanned_pages)

    def recognize_again(self, page: DocumentPage | None = None) -> bool:
        """Recognise again scanned pages that already have text (a poor one,
        made by another program or here): all of them or the ones chosen."""
        page = self._page_for_recognition(page)
        if page is None:
            return False
        view = page.view
        if not view.scanned_known:
            self.statusBar().showMessage(
                self.tr("Todavía estoy mirando las páginas. Prueba otra vez en un momento."),
                STATUS_MESSAGE_MS,
            )
            return False
        pictures = sorted({*view.scanned_pages, *view.recognised_pages})
        if not pictures:
            self.statusBar().showMessage(
                self.tr("Este documento no tiene páginas escaneadas: su texto es el suyo propio."),
                STATUS_MESSAGE_MS,
            )
            return False
        if self.recognize_again_answer is not None:  # the tests answer without asking
            pages = [number for number in self.recognize_again_answer if number in pictures]
        else:
            dialog = RecognizeAgainDialog(
                pictures, max(view.current_page, 0), view.page_count, self
            )
            if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.pages:
                return False
            pages = dialog.pages
        if not pages:
            return False
        return self._start_recognition(page, pages, replace=True)

    def _page_for_recognition(self, page: DocumentPage | None) -> DocumentPage | None:
        page = page or self.current_document
        if page is None or page.view.page_count == 0:
            self.statusBar().showMessage(
                self.tr("Abre un documento escaneado para reconocer su texto."), STATUS_MESSAGE_MS
            )
            return None
        if page.text_recognition is not None:
            return None  # already at it
        missing = ocr.missing_language(ocr.language_choice(self.settings))
        if missing is not None:
            self._show_problem(
                self.tr("No se puede reconocer el texto"),
                {
                    ocr.SPANISH: self.tr(
                        "Falta el archivo del idioma español. Vuelve a instalar el programa."
                    ),
                    ocr.ENGLISH: self.tr(
                        "Falta el archivo del idioma inglés. Vuelve a instalar el programa."
                    ),
                }.get(
                    missing,
                    self.tr(
                        "Falta el archivo de ese idioma. Vuelve a instalar el programa o elige "
                        "otro en Ajustes → General."
                    ),
                ),
            )
            return None
        return page

    def _start_recognition(self, page: DocumentPage, pages: list[int], replace=False) -> bool:
        self.ocr_cache.forget_old()
        run = TextRecognition(
            page.view, pages, page, replace, self.ocr_cache, ocr.language_choice(self.settings)
        )
        page.text_recognition = run
        run.progressed.connect(page.ocr_banner.show_progress)
        run.finished.connect(
            lambda written, total, failed, cancelled, p=page, r=run: self._text_recognised(
                p, written, total, failed, cancelled, replace, r.empty
            )
        )
        run.failed.connect(self._text_recognition_failed)
        run.start()
        return True

    def _text_recognised(
        self,
        page: DocumentPage,
        written: int,
        total: int,
        failed: int,
        cancelled: bool,
        again: bool = False,
        empty: int = 0,
    ) -> None:
        page.text_recognition = None
        page.ocr_banner.finish()
        if cancelled:
            message = (
                self.tr(
                    "Reconocimiento cancelado. Las {0} páginas ya leídas tienen su texto."
                ).format(written)
                if written
                else self.tr("Reconocimiento cancelado.")
            )
        elif written == 0 and empty:
            message = (
                self.tr(
                    "No hay letras que reconocer: esa página es solo una imagen "
                    "(un logotipo o un dibujo)."
                )
                if empty == 1
                else self.tr(
                    "No hay letras que reconocer: esas {0} páginas son solo imágenes "
                    "(logotipos o dibujos)."
                ).format(empty)
            )
        elif written == 0:
            message = self.tr("No se ha podido reconocer el texto de ninguna página.")
        elif again:
            message = self.tr(
                "Texto reconocido de nuevo en {0} páginas. Con Deshacer vuelve el de antes. "
                "Se guarda en el PDF al guardar."
            ).format(written)
        else:
            message = self.tr(
                "Texto reconocido en {0} páginas: ya puedes buscar, subrayar y copiar. "
                "Se guarda en el PDF al guardar."
            ).format(written)
            if written == 1:
                message = self.tr(
                    "Texto reconocido en 1 página: ya puedes buscar, subrayar y copiar. "
                    "Se guarda en el PDF al guardar."
                )
            if failed:
                message += " " + self.tr("{0} no se han podido leer.").format(failed)
        self.statusBar().showMessage(message, STATUS_MESSAGE_LONG_MS)
        if written and page.search_panel.box.text():
            page.search_panel.pages_changed()  # what is found may be more now
        if written:
            self.translate_panel.text_recognised(page.view)
            self.read_aloud_bar.text_recognised(page.view)

    def cancel_text_recognition(self, page: DocumentPage | None = None) -> None:
        page = page or self.current_document
        if page is not None and page.text_recognition is not None:
            page.text_recognition.cancel()

    def _text_recognition_failed(self, details: str) -> None:
        error = OcrError(details)
        self.reporter.log.record(type(error), error, None, "reconocer texto")

    # ---- signing with a digital certificate -------------------------------

    def sign_and_close(self) -> bool:
        """«Firmar y cerrar»: the signature also says that no change is
        allowed afterwards, not even another signature."""
        return self.sign_with_certificate(close=True)

    def sign_with_certificate(self, close: bool = False) -> bool:
        """«Firmar con certificado»: the document in front, as it is saved.

        Changes not saved are saved first (asked), so that what is signed is
        what is seen. A visible signature (the default) needs a place: a click
        on the page says it. Then the certificate (the one used last time comes
        first) and where the signed document goes: a copy «-firmado» unless the
        document already is one. Returns True if it was signed (or the saving
        before signing, or choosing the place, has started).

        ``close``: what the window of the certificate proposes (see
        ``sign_and_close``); it can be changed there.
        """
        page = self.current_document
        view = page.view
        if view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(
                self.tr("Abre el documento que quieres firmar."), STATUS_MESSAGE_MS
            )
            return False
        view.finish_writing()
        if view.saving:
            return False
        self._closing = close
        if self._cannot_sign(page):
            return False
        if view.unsaved:
            if not self._save_before_signing(page):
                return False
            self._sign_when_saved = page
            if not self.save_document(page):
                self._sign_when_saved = None
                return False
            return True
        chosen, self._sign_in = self._sign_in, None
        if chosen is not None and chosen[0] is page:
            return self._sign_at(page, self._visible(*chosen[1:]))
        if certificate_settings.visible_wanted(self.settings):
            password = view._document.password if view._document is not None else None
            fields = empty_signature_fields(page.path, password)
            view.choose_certificate_place(fields=fields)
            if fields:
                text = self.tr(
                    "El documento tiene un hueco para la firma (resaltado): haz clic dentro "
                    "para firmar en él, o en otro sitio de la página (Intro: en el hueco). "
                    "Esc para cancelar."
                )
                view.show_box(*fields[0][1:])
            else:
                text = self.tr(
                    "Haz clic en la página donde quieres la firma (Intro: abajo a la "
                    "derecha). Esc para cancelar. (Firma invisible: en Ajustes → Firma.)"
                )
            self.statusBar().showMessage(text, STATUS_MESSAGE_MS * 3)
            return True
        return self._sign_at(page, None)

    def _certificate_placed(self, page: DocumentPage, number: int, rect) -> bool:
        """The place of a visible signature was chosen on ``page``."""
        if page.path is None or page.view.unsaved:
            # Changed after «Firmar con certificado» was pressed: start again.
            self.sign_with_certificate(self._closing)
            return False
        field = page.view.placed_field  # an empty signature field, if it was clicked
        return self._sign_at(page, self._visible(number, field, rect))

    def _visible(self, number: int, field: str, rect) -> Visible:
        png = None
        if certificate_settings.handwritten_wanted(self.settings):
            png = self.saved_signature(my_signature.SIGNATURE)
        return Visible(number, tuple(rect), png, field)

    def _sign_in_place(self, page: DocumentPage, number: int, name: str, rect) -> bool:
        """«Firmar aquí»: a place ready for a signature was clicked. The place
        is already said, so it asks for the certificate at once."""
        if page is not self.current_document:
            return False
        self._sign_in = (page, number, name, rect)
        started = self.sign_with_certificate()
        if self._sign_when_saved is None:
            self._sign_in = None  # done or let go: the next one starts afresh
        return started

    def _cannot_sign(self, page: DocumentPage) -> bool:
        """Say so at once, before asking for anything, when the document
        cannot be signed because a signature closed it."""
        document = page.view._document
        password = document.password if document is not None else None
        if save_checks.is_closed(page.path, password):
            self._say_closed(page.path.name)
            return True
        return False

    def _say_closed(self, name: str) -> None:
        self._show_problem(
            self.tr("Este documento está cerrado"),
            self.tr(
                "Una firma de «{0}» lo cerró: no permite cambios ni más firmas. Si lo "
                "firmaras, esa firma dejaría de ser válida.\n\nSi tiene que firmarlo alguien "
                "más, pide a quien lo cerró una copia sin cerrar."
            ).format(name),
        )

    def _sign_at(self, page: DocumentPage, visible: Visible | None) -> bool:
        signer = self._choose_signer(page, visible)
        if signer is None:
            return False
        target = self._signed_target(page.path)
        if target is None:
            return False
        return self.sign_document(page.path, target, signer, visible, self._closing)

    def _save_before_signing(self, page: DocumentPage) -> bool:
        if self.sign_save_answer is not None:
            return self.sign_save_answer
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(self.tr("Firmar con certificado"))
        box.setText(
            self.tr(
                "«{0}» tiene cambios sin guardar. Para que entren en la firma, primero se guardan."
            ).format(page.path.name)
        )
        go = box.addButton(self.tr("Guardar y firmar"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self.tr("Cancelar"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(go)
        box.exec()
        return box.clickedButton() is go

    def _sign_after_saving(self, page: DocumentPage, worked: bool) -> None:
        if self._sign_when_saved is not page:
            return
        self._sign_when_saved = None
        if worked and page is self.current_document:
            QTimer.singleShot(0, lambda: self.sign_with_certificate(self._closing))
        else:
            self._sign_in = None

    def check_signatures(self) -> SignaturesDialog | None:
        """«Comprobar firmas»: who signed the document in front, and whether it holds."""
        page = self.current_document
        if page.view.page_count == 0 or page.path is None:
            self.statusBar().showMessage(
                self.tr("Abre el documento cuyas firmas quieres ver."), STATUS_MESSAGE_MS
            )
            return None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            document = page.view._document
            reports = signature_check.check_signatures(
                page.path, password=document.password if document is not None else None
            )
        except (OSError, ValueError) as error:
            self.reporter.log.record(type(error), error, error.__traceback__, "comprobar firmas")
            self._show_problem(
                self.tr("No se han podido leer las firmas"),
                self.tr("El documento está dañado o no se puede leer."),
            )
            return None
        finally:
            QApplication.restoreOverrideCursor()
        dialog = SignaturesDialog(self, page.path.name, reports, unsaved=page.view.modified)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        view = page.view
        dialog.go_to_page.connect(view.scroll_to_page)
        dialog.open()
        return dialog

    def sign_many(self) -> bool:
        """«Firmar varios documentos»: the same certificate, the PIN once (when
        the key allows it), a «-firmado» copy of each beside it."""
        settings = self.settings
        if self.sign_many_answer is not None:
            paths, placement, *more = self.sign_many_answer
            closing = bool(more and more[0])
        else:
            dialog = BatchSignDialog(
                self,
                open_documents=[
                    (page.path, page.view.modified)
                    for page in self.documents
                    if page.path is not None
                ],
                page=certificate_settings.batch_page(settings),
                corner=certificate_settings.batch_corner(settings),
                visible=certificate_settings.visible_wanted(settings),
            )
            if dialog.exec() != BatchSignDialog.DialogCode.Accepted:
                return False
            paths, placement, closing = dialog.paths, dialog.placement, dialog.closing
        if not paths:
            return False
        if placement is not None:
            settings.set(certificate_settings.BATCH_PAGE_SETTING, placement.page)
            settings.set(certificate_settings.BATCH_CORNER_SETTING, placement.corner)
        signer = self._choose_signer()
        if signer is None:
            return False
        png = None
        if placement is not None and certificate_settings.handwritten_wanted(settings):
            png = self.saved_signature(my_signature.SIGNATURE)
        server = ""
        if certificate_settings.timestamp_wanted(settings):
            server = certificate_settings.timestamp_server(settings)

        self._ask_pin_over_this_window(signer)
        progress = QProgressDialog(self.tr("Firmando…"), self.tr("Parar"), 0, len(paths), self)
        progress.setWindowTitle(self.tr("Firmar varios documentos"))
        # Nothing else is done meanwhile (closing the program, another signing…).
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(500)

        def step(done: int, path: Path) -> bool:
            progress.setValue(done)
            progress.setLabelText(
                self.tr("Firmando «{0}» ({1} de {2})…").format(path.name, done + 1, len(paths))
            )
            QApplication.processEvents()
            return not progress.wasCanceled()

        passwords = {
            page.path: page.view._document.password
            for page in self.documents
            if page.path is not None
            and page.view._document is not None
            and page.view._document.password
        }
        cancelled = False
        key_problem = None
        try:
            outcomes = batch_signing.sign_many(
                paths,
                signer,
                placement,
                png,
                server,
                self._sign_without_timestamp,
                step,
                passwords=passwords,
                close=closing,
            )
        except SigningCancelled as stopped:
            outcomes, cancelled = list(getattr(stopped, "outcomes", [])), True
        except StoreError as error:  # the key, not one document: the batch stops
            outcomes, cancelled = list(getattr(error, "outcomes", [])), True
            key_problem = error
            self.reporter.log.record(type(error), error, error.__traceback__, "firmar varios")
        except SigningError as error:
            progress.close()
            self.reporter.log.record(type(error), error, error.__traceback__, "firmar varios")
            self._show_problem(
                self.tr("No se ha podido firmar"),
                self.tr("No se ha podido usar el certificado. Ningún documento se ha tocado."),
            )
            return False
        progress.close()
        if key_problem is not None:
            self._show_problem(self.tr("No se ha podido firmar"), self._key_problem(key_problem))
        for outcome in outcomes:
            if outcome.result == batch_signing.FAILED:
                self.reporter.log.record(
                    SigningError, SigningError(outcome.details), None, "firmar varios"
                )
        self._tell_batch(outcomes, len(paths), cancelled, closing)
        return any(outcome.result == batch_signing.SIGNED for outcome in outcomes)

    def do_task_list(self) -> bool:
        """«Varias tareas seguidas»: with the document that is open to begin
        with; others, or a whole folder, can be added."""
        page = self.current_document
        here = (page.converted_from or page.path) if page is not None else None
        return self.do_many_files(many_files.STEPS, [here] if here is not None else [])

    def do_many_files(
        self, work: str | None = None, first: list[Path] | None = None, marks: dict | None = None
    ) -> bool:
        """«Varios archivos a la vez»: compress, convert, number or recognise
        the text of many documents, each one into a copy. ``work`` is what is
        chosen at first, with the ``first`` documents and the ``marks`` to put."""
        remembered = self.settings.get(MANY_FILES_SETTING)
        remembered = dict(remembered) if isinstance(remembered, dict) else {}
        if work is not None:
            remembered["work"] = work
        if marks is not None:
            remembered["marcas"] = marks
        title = self.tr("Varios archivos a la vez")
        dialog = ManyFilesDialog(
            self,
            [
                (page.converted_from or page.path, page.view.modified)
                for page in self.documents
                if page.path is not None
            ],
            remembered,
            first,
            self.settings.get(TASK_LISTS_SETTING),
            lambda lists: self.settings.set(TASK_LISTS_SETTING, lists),
        )
        if self.many_files_answer is not None:
            go_on = self.many_files_answer(dialog)
        else:
            go_on = dialog.exec() == ManyFilesDialog.DialogCode.Accepted
        tasks = dialog.tasks
        language = ocr.language_choice(self.settings)
        options = dialog.options
        options = replace(
            options,
            language=language,
            steps=tuple(replace(one, language=language) for one in options.steps),
        )
        remembered = dialog.remembered()
        dialog.deleteLater()
        if not go_on or not tasks:
            return False
        self.settings.set(MANY_FILES_SETTING, remembered)
        passwords = {
            page.path: page.view._document.password
            for page in self.documents
            if page.path is not None and page.view._document is not None
        }
        tasks = [replace(task, password=passwords.get(task.path)) for task in tasks]

        progress = QProgressDialog(self.tr("Empezando…"), self.tr("Parar"), 0, len(tasks), self)
        progress.setWindowTitle(title)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        work = many_files.ManyFiles(tasks, options)
        while not work.finished:
            if progress.wasCanceled() and not work.stopped:
                work.stop()
                self.statusBar().showMessage(self.tr("Parando…"))
            elif not work.stopped and work.current is not None:
                done = len(work.outcomes)
                text = self.tr("«{0}» ({1} de {2})").format(
                    work.current.path.name, done + 1, len(tasks)
                )
                if work.step is not None:
                    text += "\n" + self.tr("Paso {0} de {1}: {2}").format(
                        work.step + 1, len(options.steps), step_name(options.works[work.step])
                    )
                if work.pages is not None and work.pages[1] > 1:
                    page_now, pages = min(work.pages[0] + 1, work.pages[1]), work.pages[1]
                    text += "\n" + self.tr("Página {0} de {1}").format(page_now, pages)
                progress.setLabelText(text)
                progress.setValue(done)
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
            time.sleep(0.02)
            work.poll()
        progress.close()
        progress.deleteLater()
        for outcome in work.outcomes:
            if outcome.result == many_files.FAILED:
                error = combine.CombineError(outcome.details)
                self.reporter.log.record(type(error), error, None, "varios archivos")
        result = ManyFilesResult(self, options, work.outcomes, len(tasks), work.stopped)
        # The tests read what it says.
        self.many_files_summary = "\n".join(
            [result.summary, *result.failures, *result.warnings, *result.numbers]
        )
        self.statusBar().showMessage(result.summary.replace("\n", " "), STATUS_MESSAGE_MS)
        if self.show_problem_dialogs:
            result.exec()
        result.deleteLater()
        return any(outcome.result == many_files.DONE for outcome in work.outcomes)

    def _tell_batch(self, outcomes, asked: int, cancelled: bool, closed: bool = False) -> None:
        signed = [outcome for outcome in outcomes if outcome.result == batch_signing.SIGNED]
        message = self.tr("Firmados {0} de {1} documentos.").format(len(signed), asked)
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)
        lines = [message]
        if signed:
            lines.append(self.tr("Cada uno está en su misma carpeta, como «…-firmado.pdf»."))
            if closed:
                lines.append(self.tr("Están cerrados: no se permiten cambios ni más firmas."))
        if cancelled or len(outcomes) < asked:
            lines.append(self.tr("Se paró antes de terminar; los demás no se han tocado."))
        for outcome in outcomes:
            if outcome.result == batch_signing.PASSWORD:
                lines.append(
                    self.tr("· «{0}»: tiene contraseña (ábrelo antes en el programa).").format(
                        outcome.source.name
                    )
                )
            elif outcome.result == batch_signing.CLOSED:
                lines.append(
                    self.tr("· «{0}»: está cerrado, no permite más firmas.").format(
                        outcome.source.name
                    )
                )
            elif outcome.result == batch_signing.NOT_ALLOWED:
                lines.append(
                    self.tr("· «{0}»: su autor no permite firmarlo.").format(outcome.source.name)
                )
            elif outcome.result == batch_signing.FAILED:
                lines.append(
                    self.tr("· «{0}»: no se ha podido firmar (dañado o no es un PDF).").format(
                        outcome.source.name
                    )
                )
        self.batch_summary = "\n".join(lines)  # the tests read it
        if self.show_problem_dialogs:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Information)
            box.setWindowTitle(self.tr("Firmar varios documentos"))
            box.setText(self.batch_summary)
            show = None
            if signed:
                show = box.addButton(self.tr("Abrir la carpeta"), QMessageBox.ButtonRole.ActionRole)
            box.setDefaultButton(
                box.addButton(self.tr("Cerrar"), QMessageBox.ButtonRole.RejectRole)
            )
            box.exec()
            if show is not None and box.clickedButton() is show:
                show_in_folder(signed[0].target)

    def _sign_without_timestamp(self) -> bool:
        if self.timestamp_failed_answer is not None:
            return self.timestamp_failed_answer
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(self.tr("Sin sello de tiempo"))
        box.setText(
            self.tr(
                "No se ha podido conseguir el sello de tiempo (puede que no haya conexión "
                "a internet). La firma es válida igualmente sin él."
            )
        )
        go = box.addButton(self.tr("Firmar sin sello de tiempo"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self.tr("Cancelar"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(go)
        box.exec()
        return box.clickedButton() is go

    def _choose_signer(self, page: DocumentPage | None = None, visible: Visible | None = None):
        """The certificate to sign with, ready (None: cancelled).

        ``page``: the document to sign, when it is only one: the window also
        offers closing it (``self._closing`` is how that was left).
        """
        if self.signer_answer is not None:
            return self.signer_answer
        dialog = CertificateDialog(
            self,
            preferred=str(self.settings.get(CERTIFICATE_SETTING) or ""),
            last_file=str(self.settings.get(CERTIFICATE_FILE_SETTING) or ""),
            **(self._closing_choices(page, visible) if page is not None else {}),
        )
        accepted = dialog.exec() == CertificateDialog.DialogCode.Accepted
        dialog.deleteLater()  # one window less each time (it is read just below)
        if not accepted or dialog.signer is None:
            return None
        if page is not None:
            self._closing = dialog.closing
        if dialog.chosen:
            self.settings.set(CERTIFICATE_SETTING, dialog.chosen)
        if dialog.chosen_file:  # where it is, never its password
            self.settings.set(CERTIFICATE_FILE_SETTING, dialog.chosen_file)
        return dialog.signer

    def _closing_choices(self, page: DocumentPage, visible: Visible | None) -> dict:
        """What the window of the certificate says about closing the document."""
        document = page.view._document
        password = document.password if document is not None else None
        signed_here = visible is not None and bool(visible.field)
        places = len(empty_signature_fields(page.path, password)) - signed_here
        return {"close": self._closing, "still_to_sign": max(0, places)}

    def _ask_pin_over_this_window(self, signer) -> None:
        """Windows shows its PIN window over the window it is given: this one,
        which stays open (not the closed window where the certificate was chosen)."""
        if is_store_signer(signer):
            signer.window_handle = int(self.winId())

    def _ask_card_pin(self, name: str, last_try: bool) -> str | None:
        """The PIN of a card on Linux (DNIe and others), asked by this
        window. It only goes to the card; it is never kept."""
        label = self.tr("Escribe el PIN de la tarjeta para firmar con «{0}».").format(name)
        if last_try:
            label += "\n\n" + self.tr(
                "Cuidado: es el último intento. Si el PIN no es correcto, la tarjeta se bloquea."
            )
        dialog = QInputDialog(self)
        dialog.setWindowTitle(self.tr("PIN de la tarjeta"))
        dialog.setLabelText(label)
        dialog.setTextEchoMode(QLineEdit.EchoMode.Password)
        dialog.setOkButtonText(self.tr("Firmar"))
        dialog.setCancelButtonText(self.tr("Cancelar"))
        accepted = bool(dialog.exec())
        pin = dialog.textValue()
        dialog.deleteLater()
        return pin if accepted and pin else None

    def _key_problem(self, error: StoreError) -> str:
        """What went wrong with the key of the certificate, in plain words."""
        if isinstance(error, WrongPin):
            return self.tr(
                "El PIN o la contraseña no es correcto. Cuidado: el DNIe y otras tarjetas "
                "se bloquean después de varios intentos fallidos."
            )
        if isinstance(error, CardBlocked):
            return self.tr(
                "La tarjeta está bloqueada por demasiados PIN equivocados. El DNIe se "
                "desbloquea en los puntos de actualización de las comisarías."
            )
        if isinstance(error, NoCard):
            return self.tr("Mete la tarjeta en el lector y vuelve a firmar.")
        if sys.platform == "darwin":
            return self.tr(
                "El Mac no ha dejado usar el certificado. Prueba otra vez (y pulsa "
                "«Permitir») o firma con la copia del certificado en un archivo .p12 o .pfx."
            )
        if sys.platform.startswith("linux"):
            return self.tr(
                "La tarjeta no ha dejado firmar. Comprueba que está bien metida en el lector y "
                "prueba otra vez, o firma con la copia del certificado en un archivo .p12 o .pfx."
            )
        return self.tr(
            "Windows no ha dejado usar el certificado. Prueba otra vez o firma con la copia "
            "del certificado en un archivo .p12 o .pfx."
        )

    def _signed_target(self, source: Path) -> Path | None:
        """Where the signed document goes: asked, «-firmado» proposed."""
        suggested = (
            source
            if source.stem.lower().endswith(("-firmado", signed_suffix()))
            else signed_name(source)
        )
        if self.sign_target_answer is not None:
            chosen = self.sign_target_answer(suggested)
        else:
            chosen, _filter = QFileDialog.getSaveFileName(
                self,
                self.tr("Guardar el documento firmado como"),
                str(suggested),
                self.tr("Documentos PDF (*.pdf)"),
            )
        if not chosen:
            return None
        target = Path(chosen).absolute()
        if target.suffix.lower() != ".pdf":
            target = target.with_name(target.name + ".pdf")
        return target

    def sign_document(
        self,
        source: Path,
        target: Path,
        signer,
        visible: Visible | None = None,
        close: bool = False,
    ) -> bool:
        """Sign ``source`` into ``target`` and tell how it went. The signed
        document is shown: in its own tab if it was open (``source`` itself,
        signed in its place), or in a new one. With a timestamp if the
        settings ask for one; if its server fails, signing without it is offered."""
        source, target = Path(source), Path(target)
        open_tab = self.index_of_document(target)
        in_place = open_tab >= 0 or (target.exists() and file_key(target) == file_key(source))
        if (
            open_tab >= 0
            and file_key(target) != file_key(source)
            and self.documents[open_tab].view.modified
        ):
            # Signing over another open document would throw its changes away.
            self._show_problem(
                self.tr("No se ha podido firmar"),
                self.tr(
                    "«{0}» está abierto con cambios sin guardar. Guárdalo o ciérralo "
                    "antes, o guarda el documento firmado con otro nombre."
                ).format(target.name),
            )
            return False
        source_tab = self.index_of_document(source)
        password = None
        if source_tab >= 0 and self.documents[source_tab].view._document is not None:
            password = self.documents[source_tab].view._document.password
        written = target
        if in_place:
            # The open file cannot be replaced while it is shown: sign beside it.
            try:
                handle, name = tempfile.mkstemp(
                    dir=target.parent, prefix=".firmado-", suffix=".pdf"
                )
            except OSError:
                self._show_problem(
                    self.tr("No se ha podido firmar"),
                    self.tr(
                        "No se puede escribir en la carpeta de «{0}». Firma una copia en "
                        "otro sitio (por ejemplo, en Documentos)."
                    ).format(target.name),
                )
                return False
            os.close(handle)
            written = Path(name)
        server = ""
        if certificate_settings.timestamp_wanted(self.settings):
            server = certificate_settings.timestamp_server(self.settings)
        self._ask_pin_over_this_window(signer)
        self.statusBar().showMessage(self.tr("Firmando…"))
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                sign_pdf(source, written, signer, visible, server, password, close=close)
            except TimestampFailed as error:
                self.reporter.log.record(type(error), error, error.__traceback__, "sello de tiempo")
                QApplication.restoreOverrideCursor()
                go_on = self._sign_without_timestamp()
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                if not go_on:
                    raise SigningCancelled() from error
                sign_pdf(source, written, signer, visible, password=password, close=close)
            finally:
                QApplication.restoreOverrideCursor()
        except SigningCancelled:
            self.statusBar().showMessage(self.tr("Firma cancelada."), STATUS_MESSAGE_MS)
            self._forget_file(written if in_place else None)
            return False
        except StoreError as error:
            self._forget_file(written if in_place else None)
            self.reporter.log.record(type(error), error, error.__traceback__, "firmar")
            self._show_problem(self.tr("No se ha podido firmar"), self._key_problem(error))
            return False
        except PasswordProtected:
            self._forget_file(written if in_place else None)
            self._show_problem(
                self.tr("Este PDF tiene contraseña"),
                self.tr("Ábrelo en el programa con su contraseña y vuelve a firmar."),
            )
            return False
        except DocumentClosed:
            self._forget_file(written if in_place else None)
            self._say_closed(source.name)
            return False
        except NotAllowed:
            self._forget_file(written if in_place else None)
            self._show_problem(
                self.tr("No se puede firmar"),
                self.tr("Quien hizo este PDF lo protegió para que no se pueda rellenar ni firmar."),
            )
            return False
        except SigningError as error:
            self._forget_file(written if in_place else None)
            self.reporter.log.record(type(error), error, error.__traceback__, "firmar")
            self._show_problem(
                self.tr("No se ha podido firmar"),
                self.tr(
                    "El documento original no se ha tocado. Con Ayuda → «Copiar informe "
                    "de error» puedes ver el detalle."
                ),
            )
            return False
        if in_place and not self._put_signed_in_place(written, target):
            return False
        mode = self._mode
        if self.index_of_document(target) < 0:
            self.open_document(target)
        self.set_mode(mode)  # go on where one was, with the signature in sight
        if visible is not None:
            self.pdf_view.show_box(visible.page, visible.rect)
        who = getattr(getattr(signer, "signing_cert", None), "subject", None)
        name = ""
        if who is not None:
            name = who.native.get("common_name", "") if hasattr(who, "native") else ""
        message = (
            self.tr("Documento firmado por {0} y guardado como «{1}».").format(name, target.name)
            if name
            else self.tr("Documento firmado y guardado como «{0}».").format(target.name)
        )
        if close:
            message += " " + self.tr("Está cerrado: no se permiten cambios ni más firmas.")
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)
        if self.show_problem_dialogs:
            QMessageBox.information(
                self,
                self.tr("Documento firmado"),
                message
                + "\n\n"
                + self.tr(
                    "«Comprobar firmas» te dice si todo está bien. Para comprobarla también "
                    "fuera, ábrelo con Adobe Reader o súbelo a VALIDe (valide.redsara.es)."
                ),
            )
        return True

    @staticmethod
    def _forget_file(path: Path | None) -> None:
        if path is not None:
            with contextlib.suppress(OSError):
                path.unlink()

    def _put_signed_in_place(self, signed: Path, target: Path) -> bool:
        """The signed copy takes the place of the open file ``target``: its tab
        lets go of it, how it was is kept among the earlier versions, and it
        opens again at the same page."""
        index = self.index_of_document(target)
        place = -1
        if index >= 0:
            place = self.documents[index].view.current_page
            self.close_document(index, ask=False)
        with contextlib.suppress(Exception):
            self.versions.keep(target)
        error = ""
        for _attempt in range(RESTORE_TRIES):
            try:
                os.replace(signed, target)
                error = ""
                break
            except OSError as failed:
                error = str(failed)
                time.sleep(RESTORE_PAUSE)  # the helper may need a moment to let go
        if error:
            self._forget_file(signed)
            if index >= 0:
                self.open_document(target)
            self._show_problem(
                self.tr("No se ha podido firmar"),
                self.tr(
                    "«{0}» sigue como estaba: otro programa lo tiene abierto. Ciérralo y "
                    "vuelve a firmar, o firma una copia con otro nombre."
                ).format(target.name),
            )
            return False
        if index >= 0 and self.open_document(target):
            now = self.index_of_document(target)
            if 0 <= now != index and index < len(self.documents):
                self.document_tabs.moveTab(now, index)
                self.document_tabs.setCurrentIndex(index)
            if 0 < place < self.pdf_view.page_count:
                self.pdf_view.scroll_to_page(place)
        return True

    def _document_failed(self, _message: str) -> None:
        """A document that was open cannot be shown after all: close its tab and say so."""
        view = self.sender()
        index = next((i for i, page in enumerate(self.documents) if page.view is view), -1)
        name = self.documents[index].title if index >= 0 else ""
        if index >= 0:
            self.close_document(index)  # back to the other tabs, or to the welcome page
        self._show_problem(
            self.tr("No se puede mostrar el documento"),
            self.tr("El archivo «{0}» está dañado o no es un PDF.").format(name)
            if name
            else self.tr("El archivo está dañado o no es un PDF."),
        )

    def _show_problem(self, title: str, text: str) -> None:
        self.statusBar().showMessage(f"{title}. {text}", STATUS_MESSAGE_MS)
        if self.show_problem_dialogs:
            QMessageBox.warning(self, title, text)

    def _update_position(self, *_args: object) -> None:
        self.page_box.refresh()

    def go_to_page(self, place: bool = False) -> None:
        """Put the cursor in the page number of the status bar (where an
        article or a section can be written too, ``place``)."""
        if self.pdf_view.page_count == 0:
            self.statusBar().showMessage(self.tr("Abre primero un documento."), STATUS_MESSAGE_MS)
            return
        if self._full_screen:
            self.set_full_screen(False)  # the page number lives in the status bar
        self.page_box.start(place)

    # ---- full screen ----------------------------------------------------

    @property
    def full_screen(self) -> bool:
        return self._full_screen

    def toggle_full_screen(self) -> None:
        self.set_full_screen(not self._full_screen)

    def set_full_screen(self, on: bool) -> None:
        """Only the document, on the whole screen. Esc or F11 comes back."""
        if on == self._full_screen:
            return
        self._full_screen = on
        self.full_screen_action.setChecked(on)
        self._refresh_toggles()
        if on:
            self._was_maximized = self.isMaximized()
            self._hide_panels_for_full_screen()
        else:
            for panel in self._docks_before:
                if panel.parent() is not None:  # its tab may have been closed meanwhile
                    panel.show()
            self._docks_before = []
        self.document_tabs.setVisible(not on and bool(self.documents))
        self.statusBar().setVisible(not on)
        self.mode_bar.setVisible(not on)
        self.set_mode(self._mode)  # shows or hides the tools of the mode
        if on:
            self.showFullScreen()
            self.pdf_view.setFocus()
        elif self._was_maximized:
            self.showMaximized()
        else:
            self.showNormal()

    def _hide_panels_for_full_screen(self) -> None:
        data_panel = self.current_document.data_panel
        for panel in (self.side_panel, self.search_panel, data_panel, self.translate_panel):
            if panel.isVisible():
                self._docks_before.append(panel)
                panel.hide()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and self._full_screen:
            self.set_full_screen(False)
            return
        # Ctrl+Z and Ctrl+Y belong to the document only while it has the
        # keyboard (a text box undoes its own typing), but after a menu of the
        # toolbar or a window the keyboard is on a button, which does nothing
        # with them: they reach here and undo or redo in the document.
        pressed = QKeySequence(event.keyCombination())
        for action in (self.undo_action, self.redo_action):
            if action.isEnabled() and any(
                key.matches(pressed) == QKeySequence.SequenceMatch.ExactMatch
                for key in action.shortcuts()
            ):
                action.trigger()
                event.accept()
                return
        super().keyPressEvent(event)

    def _text_copied(self, letters: int) -> None:
        if letters:
            message = self.tr("Texto copiado. Pégalo donde quieras con Ctrl+V.")
        elif self.pdf_view.page_count == 0:
            message = self.tr("Abre primero un documento.")
        elif self.pdf_view.has_selection:
            message = self.tr("En lo seleccionado no hay texto que copiar.")
        else:
            message = self.tr("Selecciona antes el texto arrastrando el ratón sobre él.")
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)

    def _scanned_found(self, page: DocumentPage, scanned: list[int], count: int) -> None:
        """The document has been looked at: offer to recognise the text of
        its scanned pages, unless the user said not to."""
        if page.text_recognition is not None:
            return  # being recognised: the strip shows how far it has got
        if page.recognize_when_known:
            page.recognize_when_known = False
            self.recognize_text(page)
            return
        wanted = bool(scanned) and ocr.offer_wanted(self.settings)
        if wanted and page.path is not None and ocr.declined(self.settings, page.path):
            wanted = False
        if wanted:
            page.ocr_banner.offer(len(scanned), count)
        else:
            page.ocr_banner.hide()

    def _recognize_offered(self, page: DocumentPage) -> None:
        page.ocr_banner.hide()
        if page in self.documents:
            self.document_tabs.setCurrentIndex(self.documents.index(page))
        self.recognize_text(page)

    def _ocr_declined(self, page: DocumentPage) -> None:
        if page.path is not None:
            ocr.decline(self.settings, page.path)
        self.statusBar().showMessage(
            self.tr(
                "No te lo volveré a ofrecer en este documento. «Reconocer texto» sigue "
                "en el modo Anotar."
            ),
            STATUS_MESSAGE_MS,
        )

    def _zone_marked(self) -> None:
        self.statusBar().showMessage(
            self.tr(
                "Marcado sobre la imagen. Para marcar palabra a palabra y poder buscar, usa "
                "«Reconocer texto»."
            ),
            STATUS_MESSAGE_MS,
        )

    def _no_text_to_select(self) -> None:
        self.statusBar().showMessage(
            self.tr(
                "Esta página es una imagen (un escaneado): no tiene texto que seleccionar. "
                "Prueba «Reconocer texto» en el modo Anotar."
            ),
            STATUS_MESSAGE_MS,
        )

    def _page_drawn(self, page: DocumentPage, seconds: float) -> None:
        page.slowest_page = max(page.slowest_page, seconds)
        if page is self.current_document:
            self._show_speed(page, seconds)

    def _show_speed(self, page: DocumentPage, seconds: float | None = None) -> None:
        if seconds is None:
            self.speed_label.setText("")
            return
        self.speed_label.setText(
            self.tr("Dibujo de página: {0} ms (la más lenta: {1} ms)").format(
                round(seconds * 1000), round(page.slowest_page * 1000)
            )
        )

    # ---- dropping a file on the window ----------------------------------

    @staticmethod
    def _dropped_pdfs(event) -> list[str]:
        """The files dropped that the program opens: PDF, Word, e-books…"""
        endings = (*other_formats.open_suffixes(), form_data.FDF, form_data.XFDF)
        return [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile() and url.toLocalFile().lower().endswith(endings)
        ]

    def _show_dropping(self, dropping: bool) -> None:
        self.welcome_card.setProperty("dropping", dropping)
        self.welcome_card.style().unpolish(self.welcome_card)
        self.welcome_card.style().polish(self.welcome_card)

    def _picture_place(self, event) -> QPoint | None:
        """Where on the document's window pictures are being dropped, or None
        if they are not pictures or not over a page: then they are opened."""
        view = self.pdf_view
        if view.page_count == 0 or not view.isVisible():
            return None
        if not picture_input.has_pictures(event.mimeData()):
            return None
        where = view.viewport().mapFrom(self, event.position().toPoint())
        return where if view.viewport().rect().contains(where) else None

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        pictures = picture_input.has_pictures(event.mimeData()) and self.pdf_view.page_count > 0
        if pictures or self._dropped_pdfs(event):
            self._show_dropping(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._show_dropping(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._show_dropping(False)
        where = self._picture_place(event)
        if where is not None:  # on the page, as in Word
            event.acceptProposedAction()
            if picture_input.files_of(event.mimeData()):
                self.add_image(picture_input.files_of(event.mimeData()), where)
            else:  # a picture dragged from a web
                for step, picture in enumerate(picture_input.from_data(event.mimeData())):
                    self.pdf_view.put_image(picture, where, step)
            return
        paths = self._dropped_pdfs(event)
        if paths:
            event.acceptProposedAction()
            for path in paths:  # each one in its own tab
                self.open_document(path)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            self._been_away = True  # another window (a dialog, too) is in front
        if event.type() == QEvent.Type.DevicePixelRatioChange and hasattr(self, "welcome_logo"):
            # Moved to a screen with another scale: draw the logo sharp again.
            self.welcome_logo.setPixmap(icons.logo_pixmap(84, self.devicePixelRatioF()))
        if (
            event.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
            and hasattr(self, "reading_cursor_action")
            and QAccessible.isActive() != self._screen_reader_seen
        ):
            # A screen reader was started (or closed) while the program was open.
            self._screen_reader_seen = QAccessible.isActive()
            self.apply_pen_settings()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        for page in self.documents:
            page.view.finish_writing()  # what is being typed is not lost unasked
        pending = [page for page in self.documents if page.view.unsaved]
        if pending:
            answer = self._ask_unsaved(pending)
            if answer != DISCARD:
                event.ignore()
                if answer == SAVE:
                    # Closing goes on by itself when every one is saved.
                    self._save_then(pending, self.close)
                else:
                    self.restart_wanted = False
                    self.after_exit_command = None
                return
        if self._print_run is not None:
            self._print_run.cancel()
        self.updater.cancel()
        self._place_timer.stop()
        self._autosave_timer.stop()
        for page in self.documents:
            self._remember_place(page)
            self._set_changes_aside(page)  # "No guardar": recoverable for some days
        self._save_session()
        self._remember_window_place()
        self.shutdown_documents()
        super().closeEvent(event)

    def _remember_window_place(self) -> None:
        """Size, place and whether it was maximized, for the next start."""
        if self._full_screen:
            return  # the place before full screen is not known here: keep the last one
        geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
        self.settings.set(WINDOW_SETTING, geometry)

    def _restore_window_place(self) -> None:
        """Back where it was the last time (maximized if it was); Qt keeps it
        inside the screens there are now."""
        geometry = self.settings.get(WINDOW_SETTING, "")
        if isinstance(geometry, str) and geometry:
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii")))

    def fit_the_first_time(self) -> None:
        """The first time, on the screen of a laptop, take the whole of it: the
        bottom of the window (the zoom, the page number) fell outside."""
        if self.settings.get(WINDOW_SETTING, ""):
            return  # it is where it was left
        room = self.screen().availableGeometry()
        borders = QSize(16, 40)  # the title and the frame, not known yet
        needed = self.size() + borders
        if needed.width() > room.width() or needed.height() > room.height():
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def shutdown_documents(self) -> None:
        """Stop the helper processes of every tab, and the voice. Safe to call
        more than once."""
        self.read_aloud_bar.shutdown()
        for page in [*self.documents, self._spare]:
            page.shutdown()


def _mode_named(name: str) -> Mode:
    """The work mode with that name; reading if it is unknown."""
    return next((mode for mode in MODES if mode.name == name), Mode.READ)


def show_in_folder(path: Path) -> None:
    """Open the folder of ``path`` with the file picked, as «Mostrar en la
    carpeta» of Edge does (on Windows; elsewhere the folder is opened)."""
    path = Path(path)
    if sys.platform == "win32" and path.exists():
        QProcess.startDetached("explorer.exe", [f"/select,{path}"])
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


class DocumentTabBar(QTabBar):
    """The tabs of the open documents, each with its button to close it.

    A click with the wheel on a tab closes it too.
    """

    def add_close_button(self, index: int, tip: str) -> None:
        button = QToolButton()
        button.setObjectName("tabCloseButton")
        button.setIcon(icons.icon("close", icons.MUTED))
        button.setIconSize(QSize(14, 14))
        button.setAccessibleName(tip)
        button.setToolTip(tip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(lambda: self._close_tab_of(button))
        self.setTabButton(index, QTabBar.ButtonPosition.RightSide, button)

    beside_asked = Signal(int)  # right click → "Ver al lado" on that tab
    menu_asked = Signal(int, QPoint)  # right click on a tab: its menu, there

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        index = self.tabAt(event.pos())
        if index >= 0:
            self.menu_asked.emit(index, event.globalPos())

    def _close_tab_of(self, button: QToolButton) -> None:
        for index in range(self.count()):
            if self.tabButton(index, QTabBar.ButtonPosition.RightSide) is button:
                self.tabCloseRequested.emit(index)
                return

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.button() == Qt.MouseButton.MiddleButton:
            index = self.tabAt(event.position().toPoint())
            if index >= 0:
                self.tabCloseRequested.emit(index)
                return
        super().mouseReleaseEvent(event)
