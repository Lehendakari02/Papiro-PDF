"""Shows the pages of a PDF one below the other, with continuous scrolling.

Everything is laid out in real screen pixels, not in Qt's scaled units, so on
screens set to 125 % or 150 % every page pixel lands exactly on one screen
pixel and the text stays sharp.

Pages are drawn by ``RenderService`` in another process. This widget only
copies finished images to the screen, which is what keeps scrolling smooth.
"""

import bisect
import html
import math
import time
from collections import OrderedDict
from dataclasses import replace
from enum import Enum
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QEventLoop,
    QMimeData,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QCursor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QInputDevice,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPointingDevice,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QFrame,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QTextEdit,
    QToolTip,
    QWidget,
)

from app.core import (
    arrange,
    attachments,
    bookmarks,
    callouts,
    computer,
    conversations,
    crop,
    doc_links,
    drawing,
    extract_images,
    form_calc,
    form_design,
    layers,
    link_orders,
    margins,
    measures,
    notes,
    outline_orders,
    page_images,
    page_marks,
    page_orders,
    page_shapes,
    page_size,
    paragraphs,
    pen,
    pictures,
    places,
    properties,
    redaction,
    replace_text,
    sheets,
    split_pages,
    text_edit,
    zone_marks,
)
from app.core.batch_signing import Placement, corner_box
from app.core.commands import (
    DEFAULT_COLORS,
    HIGHLIGHT,
    MARKUP_KINDS,
    SQUIGGLY,
    STRIKEOUT,
    UNDERLINE,
    AddMarkup,
    Together,
    new_name,
)
from app.core.doc_links import DocLink
from app.core.document import PageSize, PdfDocument
from app.core.drawing import ARROW, BOX, DRAW, ERASER, INK, OVAL, SHAPE_TOOL, PageDrawing
from app.core.foreign import OTHER
from app.core.forms import (
    CHECK,
    COMBO,
    LIST,
    RADIO,
    TEXT,
    FillField,
    FillFields,
    FormField,
    choices_in,
)
from app.core.my_data import choice_for
from app.core.my_signature import with_date
from app.core.notes import CALLOUT, NOTE, TEXT_BOX, PageNote
from app.core.outline import OutlineEntry
from app.core.page_links import PageLink
from app.core.render_service import (
    MAX_PIXELS_PER_PAGE,
    RenderedPage,
    RenderRequest,
    RenderService,
)
from app.core.search import PageText, SearchHit
from app.core.selection import caret_at, is_on_text, selected_text, selection_rects, word_at
from app.core.signing_base import BOX_SIZE
from app.core.stamps import (
    MARKS,
    OWN,
    PICTURE,
    PICTURE_WIDTH,
    RECEIVED,
    RECEIVED_ZOOM,
    Stamp,
    mark_order,
    own_picture,
    quick_picture,
    scale,
    stamp_width,
    text_look,
)
from app.core.text_layer import AddTextLayer, PageLayer
from app.ui import picture_input, theme
from app.ui.conversation_panel import ConversationPanel
from app.ui.field_editor import FieldEditor
from app.ui.form_designer import FormDesigner
from app.ui.measure_tool import MEASURE_TOOL, MeasureTool
from app.ui.note_panel import COMMENT, NotePanel
from app.ui.page_reader import PageReader
from app.ui.paragraph_editor import ParagraphEditor
from app.ui.paragraph_tool import ParagraphTool
from app.ui.path_tool import PathTool
from app.ui.picked_bar import PickedBar
from app.ui.picked_look import LookMenu
from app.ui.shape_tool import ShapeTool
from app.ui.text_editor import TextEditor

PAGE_GAP = 12  # space between pages, in Qt units
SIDE_MARGIN = 16
MIN_ZOOM = 0.2  # screen pixels per point, before the screen scale
MAX_ZOOM = 8.0
ZOOM_STEP = 1.2
REVIEW_KINDS = (HIGHLIGHT, UNDERLINE, SQUIGGLY)  # what the review mode covers
COVER_MARGIN = 1.5  # points around a cover that a click still takes
PLACE_MARGIN = 24  # space left above a heading gone to, in Qt units
WRITING_WAIT_S = 3.0  # longest wait for the text being written to become a change
MAX_PLACES = 50  # jumps "Volver" remembers
DOC_LINK_COLOR = QColor(30, 90, 220)  # the line under a link to another document
FIELD_COLOR = QColor(40, 110, 230, 38)  # over the boxes of a form, to see where to fill
FIELD_FOCUS_COLOR = QColor(40, 110, 230)  # around the field the keyboard is on
PLACE_COLOR = QColor(40, 110, 230)  # where a signature with a certificate would go
PLACE_FILL = QColor(40, 110, 230, 28)
DRAFT_EVERY_MS = 3000  # the text being written goes to the journal this often
WHEEL_NOTCH = 120  # what one notch of a mouse wheel sends
# A document opens fitted to the width, but never bigger than this (1.0 = 100 %):
# on a wide screen the full width makes the letters far too big to read at ease.
COMFORTABLE_ZOOM = 1.25
POINT_TO_PIXEL = 96 / 72  # at 100 %, one point of the page is this many pixels


class Fit(Enum):
    """How the zoom follows the size of the window."""

    NONE = "none"  # a zoom chosen by hand: it stays
    WIDTH = "width"  # the page is as wide as the window
    PAGE = "page"  # the whole page is visible
    COMFORTABLE = "comfortable"  # as wide as the window, but not too big: on opening


PAGES_AHEAD = 3
PAGES_BEHIND = 1
CACHE_BYTES = computer.at_most(400 * 1024 * 1024)
# Very close, a page is not drawn whole: only the pieces ("tiles") in sight are
# drawn sharp, over a lighter picture of the whole page, like Adobe Reader or a
# map. A page bigger than this, in pixels, goes by pieces.
TILES_FROM_PIXELS = 12_000_000
TILE_SIZE = 1024  # pixels on each side of a piece
BASE_PIXELS = 4_000_000  # the lighter picture of the whole page under the pieces
TILE_CACHE_BYTES = 160 * 1024 * 1024
TILES_AROUND = 1  # pieces drawn ahead on each side of those in sight
# Search results: see-through, so the text stays readable in light and dark pages.
# Colours painted on the pages. They do not follow the light or dark appearance:
# a page is a white sheet in both.
PAPER_COLOR = QColor("white")
WAITING_TEXT_COLOR = QColor("#767676")  # "Página 7" on a sheet not drawn yet
MARK_COLOR = QColor(255, 213, 0, 110)
CURRENT_MARK_COLOR = QColor(255, 120, 0, 150)
SELECTION_COLOR = QColor(61, 79, 208, 80)
SPOKEN_COLOR = QColor(150, 70, 200, 45)  # the sentence being read aloud
SPOKEN_WORD_COLOR = QColor(150, 70, 200, 95)  # and its word, on top
READING_CARET_COLOR = QColor(200, 30, 30)  # where the reading cursor is
PAGE_TEXTS_KEPT = 40  # pages whose letters are kept ready for selecting
END_OF_PAGE = 10**9  # a caret after the last letter, whatever the page has
AUTOSCROLL_MS = 40  # while dragging a selection past the edge of the window
# What can be held in hand: a marker, the notes, the text, the pen, the shapes
# or the eraser.
# On the clipboard when what was copied last is an annotation of a page.
COPIED_HERE = "application/x-lectorpdf-annotation"
STAMP_TOOL = "stamp"  # a mark or a stamp goes where the page is clicked
SIGN_TOOL = "sign"  # one's signature (or initials) goes where the page is clicked
# Where a signature with a certificate goes: a click says it and nothing is
# put on the page (``certificate_place`` tells the window).
PLACE_TOOL = "certificate"
# «Tapar datos»: a box dragged on the page is covered for real.
REDACT_TOOL = "redact"
REDACT_COLOR = (0.0, 0.0, 0.0)
# «Capturar zona»: a box dragged on the page is copied as a picture.
SNAPSHOT_TOOL = "snapshot"
ZONE = "zone"  # what a marker draws on a page with no text to select
# «Editar imágenes»: the pictures of the document itself are picked, dragged,
# resized by a corner, taken away or swapped.
IMAGE_TOOL = "images"
# «Editar texto»: the paragraphs of the document are written in, moved or
# taken away (paragraph_tool).
CORRECTIONS = (text_edit.ChangeText, paragraphs.EditParagraph, replace_text.ReplaceText)
PARAGRAPH_TOOL = "edit_text"
# «Editar líneas y recuadros»: the ones of the document itself (shape_tool).
RULES_TOOL = "edit_shapes"
# «Crear formulario»: fields are put, picked, moved and changed (form_designer).
FORM_TOOL = "form"
TOOLS = (
    *MARKUP_KINDS,
    NOTE,
    TEXT_BOX,
    CALLOUT,
    DRAW,
    SHAPE_TOOL,
    MEASURE_TOOL,
    ERASER,
    STAMP_TOOL,
    SIGN_TOOL,
    PLACE_TOOL,
    REDACT_TOOL,
    SNAPSHOT_TOOL,
    IMAGE_TOOL,
    PARAGRAPH_TOOL,
    RULES_TOOL,
    FORM_TOOL,
)
WRITING = (TEXT_BOX, CALLOUT)  # the tools that write on the page itself
ERASER_REACH = 5.0  # screen units around the pointer that the eraser takes
PICK_REACH = 4.0  # screen units around the pointer that count as on a drawing
HANDLE_SIZE = 9.0  # side of the little squares that resize, in screen units
IMAGES_WAIT = 0.3  # seconds the right button waits to know the pictures of a page
HANDLE_REACH = 8.0  # how near a handle the pointer grabs it
# A side of a shape of several corners: dragged by its middle, a corner is born
# there. These handles are counted from here, one per side.
NEW_CORNER = 100_000
ROOM_FOR_MIDDLE = 40.0  # a side shorter than this on the screen has no such handle
DRAG_START = 3.0  # screen units the pointer travels before a click becomes a drag
NUDGE, BIG_NUDGE = 1.0, 10.0  # points an arrow key moves what is picked (with Shift)
ERASER_CURSOR_SIZE = 20
NOTE_REACH = 3.0  # points around a note that still count as on it
TIP_LETTERS = 400  # of a note, shown when the pointer rests on it
# Fingers on a touch screen.
TOUCH_SLOP = 8.0  # screen units a finger travels before it is moving the page
DOUBLE_TAP_REACH = 14.0  # screen units between two taps that are a double one
HOLD_MS = 500  # a finger resting this long acts like the mouse (select, drag)
FLING_MS = 16  # the page keeps gliding after a quick push, in steps this long
FLING_START = 0.35  # screen units per millisecond: slower than this, no glide
FLING_KEEPS = 0.94  # how much of its speed the glide keeps at each step
FLING_LOOKS_BACK = 0.1  # seconds of the finger's way that tell its speed
_TABLET = (
    QEvent.Type.TabletPress,
    QEvent.Type.TabletMove,
    QEvent.Type.TabletRelease,
)
_TOUCH = (
    QEvent.Type.TouchBegin,
    QEvent.Type.TouchUpdate,
    QEvent.Type.TouchEnd,
    QEvent.Type.TouchCancel,
)
_PEN_BUTTONS = Qt.MouseButton.RightButton | Qt.MouseButton.MiddleButton


def _engine_pixels(points: float, zoom: float) -> int:
    """Pixels the PDF engine uses for a length: it rounds up, with a tiny margin.

    The layout must use exactly the same number. With one pixel of difference
    the image would have to be stretched, and stretched text looks blurry.
    """
    return max(1, math.ceil(points * zoom - 0.001))


def _same_size(image: QImage, target: QRect) -> bool:
    """True if the image fits its place, give or take one pixel of rounding."""
    return abs(image.width() - target.width()) <= 1 and abs(image.height() - target.height()) <= 1


# How a change being made is told apart: put back from the journal, not new.
RECOVER, RECOVER_UNDO = "recover", "recover_undo"


def _arrow_head(start: QPointF, end: QPointF, width: float) -> list[QPointF]:
    """The two short lines at the end of an arrow, as the PDF viewers draw them."""
    length = math.hypot(end.x() - start.x(), end.y() - start.y())
    if length == 0:
        return [end]
    size = max(6.0, width * 4.5)
    ux, uy = (end.x() - start.x()) / length, (end.y() - start.y()) / length
    back = QPointF(end.x() - ux * size, end.y() - uy * size)
    side = size * 0.5
    return [
        QPointF(back.x() - uy * side, back.y() + ux * side),
        end,
        QPointF(back.x() + uy * side, back.y() - ux * side),
    ]


def _same_place(rect, size, other) -> tuple[float, float, float, float]:
    """Where ``rect`` of a page of ``size`` goes on a page of size ``other``:
    as far from the same sides (the nearer ones), so initials in the corner
    stay in the corner of a page of any size. Always inside the page."""
    x0, y0, x1, y1 = rect
    width, height = x1 - x0, y1 - y0
    left = x0 if (x0 + x1) / 2 <= size.width / 2 else other.width - (size.width - x0)
    top = y0 if (y0 + y1) / 2 <= size.height / 2 else other.height - (size.height - y0)
    left = max(0.0, min(other.width - width, left))
    top = max(0.0, min(other.height - height, top))
    return (left, top, left + width, top + height)


def _look_kind(kind: str) -> str:
    """The tool a marker takes its colour from: the wavy line, the straight one."""
    return UNDERLINE if kind == SQUIGGLY else kind


def _callout_strokes(box, tip, width: float) -> list:
    """The lines of a callout: its frame, its arrow and the head of the arrow."""
    x0, y0, x1, y1 = callouts.frame_of(box)
    strokes = [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]
    line = callouts.leader(box, tip)
    if line:
        strokes += [line, callouts.head(line, width)]
    return strokes


def _sketch_of(order, page_width: float) -> tuple | None:
    """What an order draws, to paint it before the engine does: page, kind,
    strokes, colour, thickness, opacity, for a stroke made with a pen that
    feels it the pressures and, for a shape, whether it is filled and dashed.
    None if it is not a drawing."""
    if isinstance(order, drawing.AddInk):
        strokes = [list(stroke) for stroke in order.strokes]
        pressures = order.pressures if order.pressed else ()
        return (
            order.page,
            INK,
            strokes,
            order.color,
            order.width,
            order.opacity,
            pressures,
            (False, False),
        )
    if isinstance(order, drawing.AddShape):
        ends = [[order.start, order.end]]
        return (
            order.page,
            order.kind,
            ends,
            order.color,
            order.width,
            order.opacity,
            (),
            (order.fill, order.dashed),
        )
    if isinstance(order, drawing.AddPath):
        return (
            order.page,
            order.kind,
            [list(order.points)],
            order.color,
            order.width,
            order.opacity,
            (),
            (order.fill, order.dashed),
        )
    if isinstance(order, measures.AddMeasure):  # painted whole, with its number
        points = [list(order.points)]
        return (order.page, order.kind, points, order.color, order.width, 1.0, (), order)
    if isinstance(order, notes.AddTextBox) and order.tip is not None:
        box = arrange.bounds(order, page_width)
        return (
            order.page,
            CALLOUT,
            _callout_strokes(box, order.tip, order.line_width),
            order.line_color,
            order.line_width,
            1.0,
            (),
            (False, False),
        )
    return None


_ERASER_CURSOR: QCursor | None = None


def _eraser_cursor() -> QCursor:
    """A small ring: what is inside it is what the eraser takes."""
    global _ERASER_CURSOR
    if _ERASER_CURSOR is None:
        pixmap = QPixmap(ERASER_CURSOR_SIZE, ERASER_CURSOR_SIZE)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        ring = QRectF(2.5, 2.5, ERASER_CURSOR_SIZE - 5, ERASER_CURSOR_SIZE - 5)
        painter.setPen(QPen(QColor("white"), 3))
        painter.drawEllipse(ring)
        painter.setPen(QPen(QColor("#202020"), 1.4))
        painter.drawEllipse(ring)
        painter.end()
        _ERASER_CURSOR = QCursor(pixmap)
    return _ERASER_CURSOR


# The little balloon over a mark or a drawing with a comment, in units of the screen.
COMMENT_SIGN = (14.0, 11.0)


def _short_tip(text: str) -> str:
    return text[:TIP_LETTERS] + ("…" if len(text) > TIP_LETTERS else "")


class PdfView(QAbstractScrollArea):
    """Continuous view of one document."""

    # Current page (1-based), page count.
    page_changed = Signal(int, int)
    zoom_changed = Signal(float)
    rotation_changed = Signal(int)
    # Seconds the helper needed for the last page, for the speed read-out.
    page_drawn = Signal(int, float)
    first_page_shown = Signal()
    document_failed = Signal(str)

    # Search results: (search number, list of SearchHit) and (number, too many).
    search_hits = Signal(int, object)
    search_finished = Signal(int, bool)

    # Carry results from the service's background thread to the interface thread.
    _rendered = Signal(object)
    # The outline of the document has arrived (or has been emptied).
    outline_changed = Signal()
    # A small picture asked with want_thumbnails is ready: RenderedPage.
    thumbnail_drawn = Signal(object)
    # Text is selected or not any more: bool.
    selection_changed = Signal(bool)
    # "Copy" has finished: number of letters put on the clipboard (0: nothing to copy).
    text_copied = Signal(int)
    # Text asked with request_text arrived: (the number it returned, the text).
    text_given = Signal(int, str)
    # «Traducir» in the right-click menu of the text selected.
    translation_wanted = Signal()
    letters_ready = Signal(int, object)  # the letters of a page (``PageText``) have come
    count_wanted = Signal()  # «Contar palabras»
    marks_changed = Signal()  # the results of the search that are marked are others
    hit_shown = Signal(object)  # a result of the search (SearchHit) is brought into sight
    spoken_changed = Signal()  # what is being read aloud is another word
    text_only_changed = Signal(bool)  # «Ver solo el texto» on or off
    document_gone = Signal()  # the document of this view was closed
    read_aloud_wanted = Signal(object)  # from (page, letter), or None: what is selected
    # Someone tried to select on a page that is only a picture (a scan).
    no_text_to_select = Signal()
    zone_marked = Signal()  # a marker was passed over a page with no text
    _open_failed = Signal(str)
    _outline_ready = Signal(object)
    _text_ready = Signal(int, object)
    _copied = Signal(int, str)
    _crashed = Signal()
    # A page asked with want_print_pages is ready (RenderedPage), cannot be drawn
    # (its number) or was lost when the helper restarted (its number: ask again).
    print_page_ready = Signal(object)
    print_page_failed = Signal(int)
    print_page_lost = Signal(int)
    _page_failed = Signal(int, float, str)
    # Saving: there are changes not saved yet (or no longer); the document was
    # saved (the number of the save and the file it lives in now); it could not
    # be saved (number, one of the kinds of ``app.core.saving``, details).
    modified_changed = Signal(bool)
    # Something is being written on the page, or not any more (see ``has_draft``).
    writing_changed = Signal()
    # The document was changed (a mark was made, undone or made again): the
    # pages that look different now. ``edit_failed`` says a change did not work.
    pages_changed = Signal(object)
    # Pages were put in or taken away: every page from there on has another number.
    pages_reshaped = Signal()
    pages_renumbered = Signal(object)  # for every page before: its number now, or None
    text_changed = Signal(object)  # the letters of these pages are different (OCR)
    # The place chosen for a signature with a certificate: page and rectangle
    # (as shown), see ``choose_certificate_place``.
    certificate_place = Signal(int, object)
    # A place ready for a signature was clicked: page, name of its field, box.
    sign_here = Signal(int, str, object)
    # The grey picture of a page, to read its text: page, width, height, dpi, bytes.
    reading_ready = Signal(int, int, int, int, object)
    reading_failed = Signal(int, str)
    # The pages that are only a picture (scanned), once the whole document has
    # been looked at: their numbers (from 0) and how many pages there are.
    scanned_found = Signal(object, int)
    _scanned_ready = Signal(object, int, object)
    edit_failed = Signal(str)
    history_changed = Signal()  # what can be undone or done again is different
    markup_tool_changed = Signal(str)  # the tool in hand ("" for none)
    notes_changed = Signal(int)  # the notes and text boxes of a page are known or different
    _notes_ready = Signal(int, object)
    _drawings_ready = Signal(int, object)
    _links_ready = Signal(int, object)
    _fields_ready = Signal(int, object)
    form_found = Signal()  # the document has fields to fill (said once)
    form_menu_wanted = Signal(object)  # the right button on a field: what can be added
    field_refused = Signal(str)  # a field that cannot be changed: why
    link_change_wanted = Signal(int, object)  # the page it is on, and the link
    doc_link_clicked = Signal(object)  # a link to another document (doc_links.DocLink)
    address_clicked = Signal(object)  # a link to a web or an e-mail (page_links.PageLink)
    places_changed = Signal()  # there is, or there is no longer, somewhere to go back to
    link_wanted = Signal(object, str)  # "Enlazar a…": (page, rects) and their words
    correction_wanted = Signal()  # "Editar texto" in the menu of the right button
    # The original text was corrected: the font borrowed for letters the
    # document's own font lacks ("" if none was needed).
    text_corrected = Signal(object)
    author_chosen = Signal(str)  # the name an answer to a note was signed with
    picked_changed = Signal()  # an annotation is picked, or not any more
    _images_ready = Signal(int, object)
    _paragraphs_ready = Signal(int, object)
    _shapes_ready = Signal(int, object)
    _lines_ready = Signal(int, object)
    _scales_ready = Signal(int, object)
    _sign_places_ready = Signal(int, object)
    _fonts_ready = Signal(object)
    _picture_ready = Signal(int, object)
    # A picture of the document asked for with the right button: whether to
    # copy it (or save it), and the ``extract_images.Picture`` (or None).
    picture_came = Signal(bool, object)
    _design_ready = Signal(int, object)
    image_picked_changed = Signal()  # «Editar imágenes»: a picture is picked, or not
    image_swap_wanted = Signal()  # the picked picture: choose another to put in its place
    no_image_here = Signal()  # «Editar imágenes»: a click on a page with no pictures to change
    look_kept = Signal(object)  # the next ones, with the look of this order
    item_copied = Signal()  # the picked annotation was copied, to paste it
    pen_seen_changed = Signal()  # a pen touched a page for the first time
    annotations_listed = Signal(object)  # every annotation of the document (list of Entry)
    summary_listed = Signal(object)  # the same, with what each says whole (for the summary)
    attachments_listed = Signal(object)  # the files inside the PDF (list of Attachment)
    # Attached files written out: (number asked with, files written, why not)
    attachments_exported = Signal(int, object, str)
    attachments_changed = Signal()  # a file was attached or taken away (or undone)
    _attachments_ready = Signal(int, object)
    layers_changed = Signal()  # the layers there are, or which are seen
    _layers_ready = Signal(object, bool)
    _properties_ready = Signal(int, object)
    _crop_ready = Signal(int, object)
    _blank_ready = Signal(int, object)
    blank_pages_found = Signal(object)  # the blank pages (from 0), or None if not known
    _form_data_ready = Signal(int, object)
    form_read = Signal(object)  # every field of the form (``form_data.Answer``)
    _copy_ready = Signal(int, object)
    pages_copied = Signal(object)  # «Copiar páginas»: (PDF bytes, sizes), or None
    cropped = Signal(int)  # «Recortar páginas»: how many pages were cut (0: none could be)
    two_pages_changed = Signal(bool)  # «Dos páginas» on or off
    area_captured = Signal(object)  # «Capturar zona»: the QImage of the box dragged
    properties_listed = Signal(object)  # Properties of the document as it is now (or None)
    _annotations_ready = Signal(int, object)
    # An article or section looked for (``go_to_place``): whether it was found.
    place_answered = Signal(bool)
    _place_ready = Signal(int, object)
    annotations_shown_changed = Signal(bool)  # what was put on the pages is seen, or hidden
    review_changed = Signal(bool)  # the review mode (what is marked, covered) on or off
    # The annotation copied last, for every document: the order that puts it.
    copied = None
    text_style_chosen = Signal(dict)  # the look given to a text while writing it
    _changed = Signal(int, object, object, bool)
    _change_failed = Signal(int, str)
    saved = Signal(int, object)
    save_failed = Signal(int, str, str)
    # From the helper; ``save_failed`` follows once ``saving`` is up to date.
    _save_failed_raw = Signal(int, str, str)
    version_not_kept = Signal(int)  # the copy of how the file was could not be made
    _saved = Signal(int, object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pdfView")
        self.setAccessibleName(self.tr("Documento"))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setBackgroundRole(QPalette.ColorRole.Dark)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.viewport().setAutoFillBackground(False)

        self._document: PdfDocument | None = None
        self._labels: tuple[str, ...] = ()  # the document's own page numbers
        # «Dos páginas»: pages side by side like an open book; with
        # ``_cover`` the first one goes alone (the cover), so that the even
        # pages are on the left as in the printed book.
        self._spread = False
        self._cover = True
        self._lefts: list[int] = []  # each page's place inside its row, in pixels
        self._row_widths: list[int] = []  # the width of each page's row
        self._sizes: list[PageSize] = []
        self._zoom = 1.0  # Qt units per point
        self._rotation = 0
        self._fit = Fit.WIDTH
        self._tops: list[int] = []  # top of every page, in screen pixels
        self._heights: list[int] = []
        self._widths: list[int] = []
        self._total_height = 0
        self._content_width = 0
        self._cache: OrderedDict[int, tuple[float, QImage]] = OrderedDict()
        # Pieces of pages seen very close, by (page, column, row): (zoom, picture,
        # left, top, edition). A piece is old when its page has changed since
        # (its edition went up): it stays on screen until the new one comes.
        self._tiles: dict[tuple[int, int, int], tuple[float, QImage, int, int, int]] = {}
        self._tile_bytes = 0
        self._editions: dict[int, int] = {}
        self._out_of_sight = False  # hidden behind another tab (keeps few pictures)
        self._cache_bytes = 0
        self._current_page = -1
        self._shown_first = False
        self._failed_pages: set[int] = set()  # pages that cannot be drawn
        self._wanted: list[RenderRequest] = []
        self._marks: dict[int, list[SearchHit]] = {}  # search results by page
        self._current_mark: SearchHit | None = None
        self._outline: list[OutlineEntry] = []
        self._texts: OrderedDict[int, PageText] = OrderedDict()  # letters, to select
        self._asked_texts: set[int] = set()
        # The selection: where it was started and where it ends, each (page, caret).
        self._anchor: tuple[int, int] | None = None
        self._focus: tuple[int, int] | None = None
        self._selecting = False
        self._drag_position = QPoint()
        self._copy_id = 0
        self._text_requests: set[int] = set()  # asked with request_text, not to copy
        self._autoscroll = QTimer(self)
        self._autoscroll.setInterval(AUTOSCROLL_MS)
        self._autoscroll.timeout.connect(self._autoscroll_step)
        self.viewport().setMouseTracking(True)  # to change the pointer over text

        self._rendered.connect(self._store_page)
        self._outline_ready.connect(self._store_outline)
        self._text_ready.connect(self._store_text)
        self._copied.connect(self._put_on_clipboard)
        self._open_failed.connect(self.document_failed)
        self._crashed.connect(self._helper_restarted)
        self._page_failed.connect(self._mark_failed)
        self.service = RenderService(
            on_page=self._rendered.emit,
            on_page_failed=self._page_failed.emit,
            on_open_failed=self._open_failed.emit,
            on_crashed=self._crashed.emit,
            on_hits=self.search_hits.emit,
            on_search_done=self.search_finished.emit,
            on_outline=self._outline_ready.emit,
            on_thumbnail=self.thumbnail_drawn.emit,
            on_text=self._text_ready.emit,
            on_copied=self._copied.emit,
            on_print=self.print_page_ready.emit,
            on_print_failed=self.print_page_failed.emit,
            on_print_lost=self.print_page_lost.emit,
            on_saved=self._saved.emit,
            on_save_failed=self._save_failed_raw.emit,
            on_version_failed=self.version_not_kept.emit,
            on_changed=self._changed.emit,
            on_change_failed=self._change_failed.emit,
            on_notes=self._notes_ready.emit,
            on_drawings=self._drawings_ready.emit,
            on_links=self._links_ready.emit,
            on_fields=self._fields_ready.emit,
            on_scanned=self._scanned_ready.emit,
            on_reading=self.reading_ready.emit,
            on_reading_failed=self.reading_failed.emit,
            on_annotations=self._annotations_ready.emit,
            on_place=self._place_ready.emit,
            on_attachments=self._attachments_ready.emit,
            on_layers=self._layers_ready.emit,
            on_properties=self._properties_ready.emit,
            on_crop_boxes=self._crop_ready.emit,
            on_blank_pages=self._blank_ready.emit,
            on_page_copy=self._copy_ready.emit,
            on_form_data=self._form_data_ready.emit,
            on_page_images=self._images_ready.emit,
            on_page_shapes=self._shapes_ready.emit,
            on_plan_lines=self._lines_ready.emit,
            on_scales=self._scales_ready.emit,
            on_sign_places=self._sign_places_ready.emit,
            on_form_design=self._design_ready.emit,
            on_page_paragraphs=self._paragraphs_ready.emit,
            on_font_families=self._fonts_ready.emit,
            on_picture=self._picture_ready.emit,
            on_attachments_exported=self.attachments_exported.emit,
        )
        self._attachments_id = 0
        self._attachments_ready.connect(self._attachments_came)
        self.layers: tuple[layers.Layer, ...] = ()  # of the document, as they are seen
        self._layers_ready.connect(self._layers_came)
        self._properties_ready.connect(self._properties_came)
        self._crop_ready.connect(self._crop_came)
        self._blank_ready.connect(self._blank_came)
        self._blank_id = 0
        self._form_data_ready.connect(self._form_data_came)
        self._form_data_id = 0
        self._copy_ready.connect(self._copy_came)
        self._images_ready.connect(self._images_came)
        self._picture_ready.connect(self._picture_arrived)
        self._picture_asked: tuple[int, bool] | None = None  # (its id, to copy it)
        # «Crear formulario»: what is on the pages and what is done with it.
        self.form_designer = FormDesigner(self)
        self._design_ready.connect(self.form_designer.came)
        self.paragraph_tool = ParagraphTool(self)
        self._paragraphs_ready.connect(self.paragraph_tool.came)
        self.shape_tool = ShapeTool(self)
        self.path_tool = PathTool(self)  # shapes drawn corner by corner
        self.measure_tool = MeasureTool(self)  # what is measured on a plan
        self._lines_ready.connect(self.measure_tool.lines_came)
        self._scales_ready.connect(self.measure_tool.scales_came)
        self._sign_places_ready.connect(self._store_sign_places)
        # The places of each page ready for a signature nobody has made yet:
        # (name, box as shown). A click on one signs there with a certificate.
        self._sign_places: dict[int, list[tuple[str, tuple]]] = {}
        self._callout: tuple | None = None  # of the one written: tip, colour, thickness
        self._shapes_ready.connect(self.shape_tool.came)
        self._fonts_ready.connect(self.paragraph_tool.fonts_came)
        self.page_drawn.connect(self.paragraph_tool.page_drawn)
        self._images: dict[int, list] = {}  # the pictures each page draws (page_images)
        self._asked_images: set[int] = set()
        self._image_picked: tuple[int, int] | None = None  # (page, index)
        self._image_grab: dict | None = None
        self._copy_id = 0
        self._crop_id = 0
        self._properties_id = 0
        self._list_id = 0
        self._summary_id = -1
        self._pick_when_read: tuple[int, str] | None = None
        self._annotations_ready.connect(self._annotations_came)
        self._place_ready.connect(self._place_came)
        self._place_asked: tuple[int, places.Wanted] | None = None
        # The place found last, (wanted, page, letter): the same text again goes on.
        self._place_shown: tuple[places.Wanted, int, int] | None = None
        self.scanned_pages: list[int] = []  # known once the helper has looked
        self.recognised_pages: list[int] = []  # scans that already have their text
        self.scanned_known = False  # whether it has looked at every page
        self._scanned_ready.connect(self._store_scanned)
        self._notes_ready.connect(self._store_notes)
        self._drawings_ready.connect(self._store_drawings)
        self._links_ready.connect(self._store_links)
        self._fields_ready.connect(self._store_fields)
        # What is drawn or marked on each page, for the eraser.
        self._drawings: dict[int, list[PageDrawing]] = {}
        self._erased: dict[int, set[str]] = {}  # taken away, until the page is read again
        self._erasing = False
        # The annotation picked to move, resize, copy or remove: (page, name).
        self._picked: tuple[int, str] | None = None
        # While it is dragged: what it was, from where, by which handle, and
        # the order that would leave it where the pointer is now.
        self._grab: dict | None = None
        # Over what is picked: its colour and Borrar, at hand.
        self.picked_bar = PickedBar(self.viewport())
        # The reading cursor (F7): the text of the page for screen readers and
        # the keyboard, unseen over the page.
        self.reader = PageReader(self.viewport())
        self.reader.text_of = self._texts.get
        self.reader.text_wanted.connect(self._want_text)
        self.reader.moved.connect(self._reader_moved)
        self.reader.page_changed.connect(self._reader_page_changed)
        self.reader.key_first = self._reader_key
        self._reading_caret: tuple[int, int] | None = None  # (page, letter)
        self._spoken: tuple[tuple, tuple] = ((), ())  # read aloud: sentence and word
        self._spoken_word: tuple[int, int, int] | None = None
        self.text_only = None  # the text over the pages (app.ui.text_only), when it is seen
        self.picked_bar.color_chosen.connect(self.recolor_picked)
        self.picked_bar.remove_wanted.connect(self.remove_picked)
        self.picked_bar.look_wanted.connect(self._show_look_menu)
        self.picked_bar.words_wanted.connect(self.open_words_of_picked)
        self.picked_changed.connect(self._place_picked_bar)
        # Orders just sent that leave an annotation somewhere else, by its name:
        # where it is now, until its page is read again.
        self._latest: dict[str, object] = {}
        # What is being drawn right now: (page, tool, points), all as the page is shown.
        self._sketch: tuple[int, str, list[tuple[float, float]]] | None = None
        self._sketch_from = QPoint()  # where the stroke being drawn started, in the window
        # Drawn and sent, still to appear in the picture of its page: by change
        # number while the helper puts it, then by page until it is drawn again.
        self._sent_sketches: dict[int, tuple] = {}
        self._settling: dict[int, list[tuple]] = {}
        # False: the pages are seen clean, without marks, notes or drawings.
        self._annotations_shown = True
        # The review mode: what is highlighted or underlined is covered, and a
        # click uncovers one (by its name) until the mode is left.
        self._review = False
        self._place_hover = None  # (page, box) where the certificate signature would go
        # Empty signature fields of the document, offered while choosing the
        # place: {page: [(name, box as shown)]}. ``placed_field``: the one chosen.
        self.signature_fields: dict[int, list[tuple[str, tuple]]] = {}
        self.placed_field = ""
        self._uncovered: set[str] = set()
        self._review_click = False  # the press uncovered something: its release does nothing
        # A text being changed in its editor: (page, its name). Its page is
        # drawn without it, so that only the editor shows it.
        self._hiding: tuple[int, str] | None = None
        # The pen and the fingers (the window gives what the user chose).
        self.pen_pressure = True  # a stroke is thicker where the pen presses more
        self.finger_mode = pen.AUTO
        self.pen_seen = False
        # How hard the pen pressed at each point of what is being drawn, if it
        # is the pen that draws it; and how hard it presses right now.
        self._sketch_pressures: list[float] | None = None
        self._pen_pressure: float | None = None
        self._pen_down = False
        self._pen_at = float("-inf")  # when the pen was last on or near the screen
        self._last_tap = (float("-inf"), QPoint())  # when and where it last went down
        # The fingers on the screen: what they are doing ("wait", "pan", "zoom",
        # "tool", "mouse" or "ignored") and where each one is.
        self._touch: dict | None = None
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.setInterval(HOLD_MS)
        self._hold.timeout.connect(self._finger_held)
        self._fling = QTimer(self)
        self._fling.setInterval(FLING_MS)
        self._fling.timeout.connect(self._fling_step)
        self._fling_speed = (0.0, 0.0)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, True)
        # How the pen and the shapes draw (the window gives what the user chose).
        self.draw_color = drawing.DRAW_COLOR
        self.draw_width = drawing.DEFAULT_WIDTH
        self.draw_opacity = 1.0
        self.shape_kind = drawing.DEFAULT_SHAPE
        self.shape_color = drawing.SHAPE_COLOR
        self.shape_width = drawing.DEFAULT_WIDTH
        self.shape_opacity = 1.0
        self.shape_fill = False  # a closed shape is filled with a light tone of its colour
        self.shape_dashed = False
        self._notes: dict[int, list[PageNote]] = {}  # notes and text boxes by page
        self._doc_links: dict[int, list[DocLink]] = {}  # links to other documents
        self._page_links: dict[int, list[PageLink]] = {}  # to webs and to its own pages
        self._link_pressed: DocLink | PageLink | None = None
        # Where the reader was before each jump, to go back ("Volver"), and
        # what was left by going back: (page, points down it).
        self._places_back: list[tuple[int, float]] = []
        self._places_forward: list[tuple[int, float]] = []
        self._search_landed: tuple[int, float] | None = None
        self._fields: dict[int, list[FormField]] = {}  # fields of a form, by page
        self._filled: dict[str, str] = {}  # written just now, on its way to the helper
        self._form_told = False
        self.highlight_fields = True  # the boxes of a form are tinted
        self.field_editor: FieldEditor | None = None
        self._field_focus: FormField | None = None  # the field the keyboard is on
        self.choice_menu: QMenu | None = None  # the choices of a list (the tests pick)
        # «Mis datos», for the menu of a field: (how it is called, value).
        self.my_data_items = lambda: []
        self.note_author = ""  # the name the answers to notes are signed with
        self.text_to_put = ""  # put as it is where the text tool clicks next (a datum)
        self.stamp: Stamp | None = None  # what the stamp tool puts
        # What the signing tool puts: the picture, how it is called and how
        # wide it goes, and the date written under it ("" for none).
        self.picture_in_hand: tuple[bytes, str, float] | None = None
        self.received_look = None  # -> its picture and words, without giving its number
        self._written_first = ""  # what the box being written in had at first
        self._ghost = None  # (page, box): where what is in hand would go
        self._ghost_look: tuple[object, QPixmap, bytes, float] | None = None
        # Saving what was just signed asks once about a copy "-firmado".
        self._signing_asked = False
        self.on_every_page = False  # the picture in hand goes on every page
        self.stamp_size = 12.0
        # «Recibido» with its number: asked for each time it is put, so that
        # every one gets the next number. Gives (picture, words) or None.
        self.received_maker = None
        self._asked_notes: set[int] = set()
        # Where one is being written: a panel, or the page itself for a text.
        self.note_panel: NotePanel | TextEditor | None = None
        self._editor_place: tuple[int, float, float] | None = None  # of that text
        # What is being written is put in the journal every few seconds, so
        # that a power cut does not take it (it is not a change until kept).
        self._draft_timer = QTimer(self)
        self._draft_timer.setInterval(DRAFT_EVERY_MS)
        self._draft_timer.timeout.connect(self.write_draft)
        self._draft_written: dict | None = None
        self._drafting: list | None = None  # orders caught instead of done
        # How new notes and text are made (the window gives what the user chose).
        self.note_color = notes.NOTE_COLOR
        self.text_font = notes.SANS
        self.text_size = notes.TEXT_SIZE
        self.text_bold = False
        self.text_italic = False
        self.typed_arrows = True  # "->" turns into an arrow while writing a text
        self.text_color = notes.TEXT_COLOR
        self._changed.connect(self._change_done)
        self._change_failed.connect(self._change_did_not_work)
        self._stale: set[int] = set()  # pages whose picture is from before a change
        self._undo: list = []  # orders carried out, the last one at the end
        self._redo: list = []  # orders undone, that can be carried out again
        self._changing: dict[int, str] = {}  # change number -> "do", "undo" or "redo"
        self._markup_tool = ""  # the marker in hand: every selection gets marked
        self.markup_colors: dict[str, tuple[float, float, float]] = {}
        self.markup_opacity: dict[str, float] = {}
        # Where every change is written down the moment it is made (the window
        # gives it when a document is opened). None: nothing is written down.
        self.journal = None
        self._saved.connect(self._document_saved)
        self._save_failed_raw.connect(self._save_did_not_work)
        self._changes = 0  # changes made to the document since it was opened
        self._saved_changes = 0  # how many of them are in the file
        self._breaking_change = 0  # the last one that breaks signatures
        # Where the history stands (one step per change done, one back per
        # change undone) and where it stood when the file was last written.
        # None: that state cannot be reached any more (a new change after
        # undoing past it). Undoing everything back to what is in the file
        # leaves the document not modified, as in Word.
        self._depth = 0
        self._saved_depth: int | None = 0
        self._saves: dict[int, int] = {}  # save number -> changes it carries
        # Things of other programs taken away since the last save that are too
        # big to keep a copy of: saving would make them impossible to undo.
        self._lost_on_save = 0
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.horizontalScrollBar().valueChanged.connect(self._scrolled)

    # ---- document -------------------------------------------------------

    def set_document(self, document: PdfDocument, password: str | None = None) -> None:
        """Show ``document``. The view takes charge of closing it."""
        self.close_document()
        self._labels = getattr(document, "page_labels", ())
        self._document = document
        self._sizes = document.page_sizes()
        self.service.open(document.path, password or document.password)
        self.service.want_fields()  # a whole form, not only the pages seen
        self._fit = Fit.COMFORTABLE
        self._rotation = 0
        self._layout()
        self.zoom_changed.emit(self.zoom)
        self.verticalScrollBar().setValue(0)
        self._scrolled()

    # ---- changing the document -------------------------------------------

    @property
    def markup_tool(self) -> str:
        """The tool in hand: a marker ("highlight", "underline", "strikeout"),
        the notes ("note"), the text ("text_box"), the pen ("draw"), the shapes
        ("shapes"), the eraser ("eraser") or ""."""
        return self._markup_tool

    def set_markup_tool(self, kind: str) -> None:
        """Take a tool. A marker marks every text selected from now on; with
        the notes or the text, a click on the page starts one there; the pen
        and the shapes draw while the button is held, and the eraser takes
        away what it is passed over."""
        kind = kind if kind in TOOLS else ""
        if kind != PLACE_TOOL and self._place_hover is not None:
            self._place_hover = None
            self.viewport().update()
        if kind != TEXT_BOX:
            self.text_to_put = ""  # a datum waiting for its place is let go too
        if kind != self._markup_tool:
            self.settle_path()  # what was half drawn is put, not lost
            if self._markup_tool == MEASURE_TOOL:
                self.measure_tool.stop()
            if self._markup_tool == FORM_TOOL:
                self.form_designer.stop()
            elif self._markup_tool == PARAGRAPH_TOOL:
                if isinstance(self.note_panel, ParagraphEditor):
                    self.close_note_panel(keep=True)
                self.paragraph_tool.stop()
            elif self._markup_tool == RULES_TOOL:
                self.shape_tool.stop()
            self._sketch = None
            self._erasing = False
            self._grab = None
            self._image_grab = None
            if self._image_picked is not None:
                self.pick_image(None)
            if kind:
                # What was being written stays, and the next gesture is already
                # of the new tool (it was lost closing the text).
                self.close_note_panel(keep=True)
                self.pick(None)
                if kind not in MARKUP_KINDS:
                    self.close_text_only()  # it works on the page itself
            self._markup_tool = kind
            if kind == FORM_TOOL:
                self._end_field_editing()
                self._field_focus = None
                self.form_designer.start()
            elif kind == PARAGRAPH_TOOL:
                self.paragraph_tool.start()
            elif kind == RULES_TOOL:
                self.shape_tool.start()
            self.markup_tool_changed.emit(kind)
            if kind and not self.hasFocus():
                # Taken from a button or a menu: Esc, Intro and the arrows are
                # for the page now, not for what was used before.
                self.setFocus(Qt.FocusReason.OtherFocusReason)
            self._update_pointer(self.viewport().mapFromGlobal(QCursor.pos()))

    def mark_selection(self, kind: str) -> bool:
        """Highlight, underline or strike out the selected text. False if there is none."""
        chosen = self.selection()
        if chosen is None or kind not in MARKUP_KINDS or self._document is None:
            return False
        self.set_annotations_shown(True)  # what is put now must be seen
        look = _look_kind(kind)
        number = self.service.mark_text(
            kind,
            chosen[0],
            chosen[1],
            self.markup_colors.get(look),
            self.markup_opacity.get(look, 1.0),
        )
        self._changing[number] = "do"
        self.clear_selection()
        return True

    def _zone_color(self, kind: str):
        look = _look_kind(kind)
        return self.markup_colors.get(look) or DEFAULT_COLORS.get(look, (1.0, 0.9, 0.2))

    def mark_zone(self, kind: str, page: int, start, stop) -> bool:
        """Mark what is between two points of a page, with no text to select
        (a scanned page): the lines of writing the marker went over."""
        if kind not in MARKUP_KINDS or self._document is None or not 0 <= page < self.page_count:
            return False
        order = zone_marks.MarkZone(
            kind,
            page,
            start,
            stop,
            self.markup_colors.get(_look_kind(kind)),
            self.markup_opacity.get(_look_kind(kind), 1.0),
        )
        if self._do(order):
            self.zone_marked.emit()
            return True
        return False

    @property
    def can_undo(self) -> bool:
        return bool(self._undo) or self.path_tool.active

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def annotations_shown(self) -> bool:
        return self._annotations_shown

    def set_annotations_shown(self, shown: bool) -> None:
        """See the pages with what was put on them, or clean.

        Nothing is taken away: hidden, the marks, notes and drawings stay in
        the document, they are just not drawn (and cannot be picked or erased).
        """
        shown = bool(shown)
        if shown == self._annotations_shown:
            return
        self._annotations_shown = shown
        if not shown:
            self.close_note_panel(keep=True)
            self._let_go()
            self.pick(None)
            self.set_review(False)  # nothing to cover on a clean page
        # Every picture is of the other kind: they stay until the new ones come.
        self._mark_stale(range(self.page_count))
        self._settling.clear()
        self._request_pages()
        self.viewport().update()
        self.annotations_shown_changed.emit(shown)

    def show_layers(self, wished: layers.Shown) -> None:
        """See or hide some layers of the document. Only what is seen changes
        (and what is printed and exported): the document stays as it is."""
        if self._document is not None and wished:
            self.service.show_layers(wished)

    def layers_seen(self) -> layers.Shown:
        """How the layers are seen, if it is not the way the document opens."""
        ours = [layer for layer in self.layers if layer.kind != layers.GROUP]
        if all(layer.on == layer.opens for layer in ours):
            return ()
        return tuple((layer.key, layer.on) for layer in ours)

    def open_with_these_layers(self) -> bool:
        """«Que se abra así»: a change of the document, that can be undone."""
        wished = self.layers_seen()
        return bool(wished) and self._do(layers.SetLayers(wished))

    def _layers_came(self, found: object, turned: bool) -> None:
        if self._document is None or not (found or self.layers):
            return
        self.layers = tuple(found)
        if turned:
            self.close_note_panel(keep=True)
            self._let_go()
            self.clear_selection()
            # As after a change of every page: other things are seen now.
            pages = range(self.page_count)
            self._texts.clear()
            self._asked_texts.clear()
            self._mark_stale(pages)
            self._request_pages()
            self.pages_changed.emit(list(pages))
            self.text_changed.emit(list(pages))
        self.layers_changed.emit()

    def undo(self) -> bool:
        """Take back the last change. False if there is nothing to take back.
        In the middle of a shape drawn corner by corner, its last corner."""
        if self.path_tool.drop_last():
            return True
        if not self._undo:
            return False
        self.set_annotations_shown(True)  # a change that is not seen would be a trap
        self._filled.clear()
        order = self._undo.pop()
        self._changing[self.service.apply(order, undo=True)] = "undo"
        self.history_changed.emit()
        return True

    def undo_all(self) -> int:
        """Take back every change made since the document was opened.

        Returns how many. They can be brought back one by one with ``redo``.
        """
        count = 0
        self.path_tool.cancel()
        while self.undo():
            count += 1
        return count

    def redo(self) -> bool:
        """Carry out again the last change taken back."""
        if not self._redo:
            return False
        self.set_annotations_shown(True)
        self._filled.clear()
        order = self._redo.pop()
        self._changing[self.service.apply(order)] = "redo"
        self.history_changed.emit()
        return True

    def _change_done(self, number: int, order: object, pages: object, _undone: bool) -> None:
        how = self._changing.pop(number, None)
        if how is None or self._document is None:
            return  # belongs to a document that is no longer open
        sketch = self._sent_sketches.pop(number, None)
        if sketch is not None:  # it stays painted until its page is drawn again
            self._settling.setdefault(sketch[0], []).append(sketch)
        undone = how in ("undo", RECOVER_UNDO)
        was_modified = self.modified
        if undone:
            self._redo.append(order)
            self._depth -= 1
        else:
            self._undo.append(order)
            if (
                how in ("do", RECOVER)
                and self._saved_depth is not None
                and (self._saved_depth > self._depth)
            ):
                self._saved_depth = None  # what is in the file is not in the history any more
            self._depth += 1
            if how == "do":
                self._redo.clear()  # a new change: the undone ones are gone
        if self.journal is not None and how not in (RECOVER, RECOVER_UNDO):
            # Written down at once: a power cut from here on does not lose it.
            self.journal.record(order, undone, (self.service.session, number))
            idle = self.note_panel is None and self.field_editor is None
            if idle and self._draft_written is not None:
                self._drop_draft()  # the text written is a change of its own now
        if hasattr(order, "page_change"):
            self._reshape(*order.page_change(undone), getattr(order, "size", None))
            if how in ("do", "redo"):
                self.scroll_to_page(order.page_change(False)[0])
        elif hasattr(order, "layout"):
            self._follow_layout(order, undone)
        grown = margins.size_change(order, undone)
        if grown:
            self._resize(grown)
        if self._images or self._asked_images:
            self._images.clear()  # where the pictures are is asked again
            self._asked_images.clear()
        if self._markup_tool == FORM_TOOL:
            self.form_designer.forget()  # the fields are read again
        self.paragraph_tool.changed()
        self.shape_tool.changed()
        if not _only_annotations(order):
            self.measure_tool.content_changed()
        # The pictures of those pages are old: they stay on screen until the
        # new ones arrive, so nothing blinks.
        self._mark_stale(page for page in pages if 0 <= page < self.page_count)
        for page in pages:
            self._want_notes(page, again=True)  # what is on those pages may be different
        if getattr(order, "text_change", False) or getattr(order, "own_text_change", False):
            for page in pages:  # their letters are read again when needed
                self._texts.pop(page, None)
                self._asked_texts.discard(page)
            if self.reading_cursor and self.reader.page in pages:
                self._want_text(self.reader.page)
        if _too_big_to_undo_after_saving(order):
            self._lost_on_save += -1 if undone else 1
        self.mark_modified(breaking=_breaks_signatures(order), was=was_modified)
        self._request_pages()
        self.history_changed.emit()
        self.pages_changed.emit(list(pages))
        if getattr(order, "text_change", False):
            self.text_changed.emit(list(pages))
        if how == "do" and isinstance(order, CORRECTIONS):
            self.text_corrected.emit(order)
        if getattr(order, "attachment_change", False):
            self.attachments_changed.emit()

    def _store_scanned(self, pages: object, count: int, recognised: object = ()) -> None:
        if self._document is None or count != self.page_count:
            return  # about another document, or before pages were put or taken
        self.scanned_pages = sorted(pages)
        self.recognised_pages = sorted(recognised)
        self.scanned_known = True
        self.scanned_found.emit(list(self.scanned_pages), count)

    def _reshape(self, at: int, by: int, size) -> None:
        """Follow a page put in at ``at`` (``by`` 1) or taken from there (-1)."""
        count = len(self._sizes)
        sizes = list(self._sizes)
        if by > 0:
            width, height = size if size else (self._sizes[min(at, count - 1)])
            sizes.insert(at, PageSize(float(width), float(height)))
            mapping = [page if page < at else page + 1 for page in range(count)]
        elif 0 <= at < count and count > 1:
            del sizes[at]
            mapping = [page if page < at else (None if page == at else page - 1)
                       for page in range(count)]  # fmt: skip
        else:
            return
        self._relayout(mapping, sizes, at)

    def _follow_layout(self, order, undone: bool) -> None:
        """Follow an order that turns, moves or takes away pages."""
        old = [(size.width, size.height) for size in self._sizes]
        mapping, sizes = order.layout(old, undone)
        if len(mapping) != len(old) or not sizes:
            return
        gone = [page for page, new in enumerate(mapping) if new is None]
        self._relayout(mapping, [PageSize(float(w), float(h)) for w, h in sizes],
                       gone[0] if gone else 0)  # fmt: skip

    def _relayout(self, mapping: list, sizes: list, near: int) -> None:
        """The pages are elsewhere now: ``mapping`` says, for every page before,
        where it is (None: gone); ``sizes`` are those of the pages after.

        The pictures already drawn move with their pages, so nothing blinks
        (unless the page changed shape); what was read from the pages
        (letters, notes, drawings) is read again. ``near``: where to stay if
        the page being read is gone.
        """
        self.path_tool.cancel()
        self.measure_tool.forget()  # the pages have other numbers
        old_sizes = self._sizes
        self._sizes = list(sizes)
        place = self._place()

        def moved(page: int) -> int | None:
            if 0 <= page < len(mapping):
                return mapping[page]
            return None

        cache, self._cache = self._cache, OrderedDict()
        self._cache_bytes = 0
        for page, kept in cache.items():
            new = moved(page)
            if new is not None and old_sizes[page] == self._sizes[new]:
                self._cache[new] = kept
                self._cache_bytes += kept[1].sizeInBytes()
        self._stale = {new for new in map(moved, self._stale) if new is not None}
        self._forget_tiles()
        self._failed_pages = {new for new in map(moved, self._failed_pages) if new is not None}
        self._marks = {}
        self._current_mark = None
        self._texts.clear()
        self._asked_texts.clear()
        self._notes.clear()
        self._doc_links.clear()
        self._page_links.clear()
        self._fields.clear()
        self._sign_places.clear()
        self._filled.clear()
        self._form_told = False
        self._end_field_editing()
        if self._document is not None:
            self.service.want_fields()  # the pages moved: read the form again
        self._asked_notes.clear()
        self._drawings.clear()
        self._erased.clear()
        self._sent_sketches.clear()
        self._settling.clear()
        self._latest.clear()
        self._place_shown = None  # its page may have moved
        self._grab = None
        self.pick(None)
        self.close_note_panel()
        self.clear_selection()
        page, inside = place
        moved_page = moved(page)
        reading = moved(self.reader.page) if self.reader.page >= 0 else None
        nearest = max(0, min(near, self.page_count - 1))
        self._layout()
        self._return_to((nearest if moved_page is None else moved_page, inside))
        self._current_page = -1  # told again, with the new count
        self._scrolled()
        if self.reading_cursor and self.page_count:
            self.reader.show_page(nearest if reading is None else reading, self.page_count, None)
        self._labels = ()  # the document's own numbers no longer fit the pages
        self.pages_renumbered.emit(list(mapping))
        self.pages_reshaped.emit()

    def _resize(self, grown: dict[int, tuple[float, float]]) -> None:
        """Some pages are bigger or smaller now (margins): lay them out again,
        keeping the place being read."""
        place = self._place()
        for page, (wider, taller) in grown.items():
            if 0 <= page < len(self._sizes):
                size = self._sizes[page]
                self._sizes[page] = PageSize(size.width + wider, size.height + taller)
        self._marks = {}
        self._current_mark = None
        self._place_shown = None  # the letters moved
        self.pick(None)
        self.clear_selection()
        for page in grown:
            self._texts.pop(page, None)
            self._asked_texts.discard(page)
        if self.reading_cursor and self.reader.page in grown:
            self._want_text(self.reader.page)
        self._layout()
        self._return_to(place)
        self._scrolled()
        self.pages_reshaped.emit()

    def recover(self, entries) -> int:
        """Put back changes read from the journal: (order, undone) pairs.

        They come back as changes not saved. They are not written down again:
        the journal already has them. Returns how many were asked for.
        """
        if self._document is None:
            return 0
        for order, undone in entries:
            number = self.service.apply(order, undo=undone)
            self._changing[number] = RECOVER_UNDO if undone else RECOVER
        return len(entries)

    def _change_did_not_work(self, number: int, details: str) -> None:
        if self._sent_sketches.pop(number, None) is not None:
            self.viewport().update()
        self._latest.clear()
        if self.note_panel is None and self._draft_written is not None:
            self._drop_draft()  # what was written could not be kept: not again
        if self._changing.pop(number, None) is not None:
            self.history_changed.emit()
            self.edit_failed.emit(details)
            self.paragraph_tool.failed(number)

    # ---- saving ---------------------------------------------------------

    @property
    def loses_undo_on_save(self) -> bool:
        """Whether saving now would make something of another program, taken
        away, impossible to bring back with Deshacer (it is too big to copy)."""
        return self._lost_on_save > 0

    @property
    def modified(self) -> bool:
        """True while the document has changes that are not in its file."""
        return self._depth != self._saved_depth

    @property
    def unsaved(self) -> bool:
        """``modified``, or about to be: a change is still on its way to the
        helper. What saving, closing and signing ask. Saving then keeps it
        too: the helper does what it is asked in order."""
        return self.modified or bool(self._changing)

    @property
    def saving(self) -> bool:
        return bool(self._saves)

    def mark_modified(self, breaking: bool = True, was: bool | None = None) -> None:
        """Called after every change made to the document (done or undone).

        ``breaking``: the change touches what a signature with a certificate
        covers. A change whose kind is not known counts as one.
        ``was``: whether the document was modified before this change (the
        history has already moved by then).
        """
        if was is None:  # a change outside the history: the file differs now
            was = self.modified
            self._saved_depth = None
        self._changes += 1
        if breaking:
            self._breaking_change = self._changes
        if was != self.modified:
            self.modified_changed.emit(self.modified)

    def save(self, target: str | Path | None = None, keep_version: tuple | None = None) -> int:
        """Save the document in its file, or in ``target`` ("Save as").

        The answer comes through ``saved`` or ``save_failed`` with the number
        returned here. After "Save as" the document lives in the new file.
        ``keep_version``: see ``RenderService.save``.
        """
        seal = self.journal.seal_file if self.journal is not None else None
        number = self.service.save(target, keep_version, seal)
        self._saves[number] = self._changes
        return number

    def _document_saved(self, number: int, path: object) -> None:
        was = self.modified
        if self._saves.pop(number, None) is not None:
            # The helper answers in the order it was asked: every change it has
            # answered so far was asked before this save, so it is in the file,
            # even one still on its way when Guardar was pressed.
            self._saved_changes = self._changes
            self._saved_depth = self._depth
            self._lost_on_save = 0
            if self.journal is not None:
                self.journal.saved(self.journal.count, path)  # it leaves the journal
        if self._document is not None:
            self._document.path = Path(path)
        if was and not self.modified:
            self.modified_changed.emit(False)
        self.saved.emit(number, path)

    def _save_did_not_work(self, number: int, kind: str, details: str) -> None:
        # Told on only now: whoever hears it (the window, saving by itself)
        # already sees the saving over, never half way.
        self._saves.pop(number, None)
        self.save_failed.emit(number, kind, details)

    def close_document(self) -> None:
        if self._document is not None:
            self._document.close()
            self.service.close_document()
        self.paragraph_tool.close()
        self.shape_tool.close()
        self.path_tool.cancel()
        self.measure_tool.forget()
        was_modified = self.modified
        if not self._annotations_shown:  # the next document opens with everything in sight
            self._annotations_shown = True
            self.annotations_shown_changed.emit(True)
        if self.layers:
            self.layers = ()
            self.layers_changed.emit()
        self.set_review(False)
        self._changes = self._saved_changes = self._breaking_change = 0
        self._depth = 0
        self._saved_depth = 0
        self._lost_on_save = 0
        self._place_asked = self._place_shown = None
        self._saves.clear()
        self.journal = None
        self._stale.clear()
        self._changing.clear()
        self._signing_asked = False
        if self._undo or self._redo:
            self._undo.clear()
            self._redo.clear()
            self.history_changed.emit()
        if was_modified:
            self.modified_changed.emit(False)
        had_document = self._document is not None
        self.close_text_only()
        self._document = None
        self.clear_spoken()
        self._labels = ()
        self._sizes = []
        self.reader.page = -1
        self._reading_caret = None
        self._cache.clear()
        self._cache_bytes = 0
        self._forget_tiles()
        self._failed_pages = set()
        self._current_page = -1
        self._shown_first = False
        self._marks = {}
        self._current_mark = None
        if self._outline:
            self._outline = []
            self.outline_changed.emit()
        self._texts.clear()
        self._asked_texts.clear()
        self._notes.clear()
        self._doc_links.clear()
        self._page_links.clear()
        self._forget_places()
        self._fields.clear()
        self._sign_places.clear()
        self._filled.clear()
        self._form_told = False
        self._end_field_editing()
        self._asked_notes.clear()
        self._drawings.clear()
        self.scanned_pages = []
        self.recognised_pages = []
        self.scanned_known = False
        self._erased.clear()
        self._erasing = False
        self._sketch = None
        self._drop_touch()
        self._fling.stop()
        self._sent_sketches.clear()
        self._settling.clear()
        self._grab = None
        self._latest.clear()
        self.pick(None)
        self.close_note_panel()
        self._selecting = False
        self._autoscroll.stop()
        self.clear_selection()
        self._layout()
        if had_document:
            self.document_gone.emit()

    @property
    def outline(self) -> list[OutlineEntry]:
        """Sections of the document. Arrives a moment after opening it."""
        return self._outline

    # ---- the user's bookmarks (app.core.bookmarks) ----------------------

    def _top_shown(self) -> tuple[int, float]:
        """The page at the top of the window and how far down it is seen (points)."""
        page = max(0, self._current_page)
        if self._rotation != 0 or not 0 <= page < self.page_count:
            return page, 0.0
        down = (self._scroll_y() - self._tops[page]) / self._render_zoom()
        return page, max(0.0, min(down, self._sizes[page].height))

    def add_bookmark(self, title: str = "") -> str:
        """Put a bookmark where the window is (the top of what is seen).

        Without ``title`` it is named after the first heading in sight
        ("Artículo 14. Igualdad…") or the page. Returns the title, or "".
        """
        if self._document is None or not self.page_count:
            return ""
        page, top = self._top_shown()
        if not title:
            text = self._texts.get(page)
            seen = self._to_pixels(self.viewport().height()) / self._render_zoom()
            title = places.heading_near(text, top, top + seen) if text is not None else ""
        title = title or self.tr("Página {0}").format(page + 1)
        order = bookmarks.AddBookmark(page, round(top, 1), title, new_name(), self._group_title())
        return title if self._do(order) else ""

    def add_margin(
        self, left: float, right: float, bottom: float, every_page: bool = False
    ) -> bool:
        """Blank room (points) on the sides or below the page being read, or
        every page. Deshacer takes it away again."""
        if self._document is None or not self.page_count:
            return False
        pages = tuple(range(self.page_count)) if every_page else (max(0, self._current_page),)
        largest = margins.LARGEST
        if any(
            self._sizes[page].width + left + right > largest
            or self._sizes[page].height + bottom > largest
            for page in pages
        ):
            return False
        return self._do(margins.AddMargin(pages, left, right, bottom, new_name()))

    def put_page_marks(self, order: page_marks.PageMarks) -> bool:
        """Page numbers, header, footer and watermark (or, with an empty
        order, none): those put before are taken away. Deshacer brings them back."""
        if self._document is None or not self.page_count:
            return False
        if order.empty and not self.has_page_marks():
            return False
        return self._do(replace(order, count=self.page_count))

    def has_page_marks(self) -> bool:
        """Whether the document has page numbers or a watermark put here."""
        for order in reversed(self._undo):
            if isinstance(order, page_marks.PageMarks):
                return not order.empty
        return bool(self._document is not None and self._document.page_marks)

    def _group_title(self) -> str:
        return self.tr("Mis marcadores")  # the item of the outline that holds them

    def _bookmark_order(self, entry: OutlineEntry) -> bookmarks.AddBookmark:
        return bookmarks.AddBookmark(
            entry.page, entry.top or 0.0, entry.title, entry.bookmark, self._group_title()
        )

    def remove_bookmark(self, entry: OutlineEntry) -> bool:
        if not entry.bookmark or self._document is None:
            return False
        return self._do(notes.Remove(self._bookmark_order(entry)))

    def rename_bookmark(self, entry: OutlineEntry, title: str) -> bool:
        title = " ".join(title.split())
        if not entry.bookmark or not title or title == entry.title or self._document is None:
            return False
        old = self._bookmark_order(entry)
        return self._do(notes.Replace(old, replace(old, title=title)))

    def section_here(self) -> tuple[str, int, float]:
        """What a new section of the index would be: the words selected or, if
        there are none, the first heading in sight. Its title ("" if there is
        nothing to name it after), page and height."""
        area = self.selected_link_area()
        words = self.selected_words()
        if area is not None and words and self._rotation == 0:
            page, rects = area
            return words, page, round(min(rect[1] for rect in rects), 1)
        page, top = self._top_shown()
        text = self._texts.get(page)
        seen = self._to_pixels(self.viewport().height()) / self._render_zoom()
        title = places.heading_near(text, top, top + seen) if text is not None else ""
        return words or title, page, round(top, 1)

    def add_section(self, title: str, page: int, top: float, place=None) -> tuple[int, ...]:
        """A new section in the document's own index, at ``place`` or, without
        it, where its page belongs. Returns its place, or ()."""
        title = " ".join(title.split())
        if self._document is None or not title or not 0 <= page < self.page_count:
            return ()
        place = place or outline_orders.place_for(self._outline, page, top)
        order = outline_orders.AddSection(tuple(place), title, page, top)
        return tuple(place) if self._do(order) else ()

    def rename_section(self, entry: OutlineEntry, title: str) -> bool:
        title = " ".join(title.split())
        if self._document is None or not entry.place or not title or title == entry.title:
            return False
        return self._do(outline_orders.ChangeSection(entry.place, entry.title, title))

    def point_section(self, entry: OutlineEntry, page: int, top: float) -> bool:
        """Make a section lead to another place."""
        if self._document is None or not entry.place or not 0 <= page < self.page_count:
            return False
        return self._do(outline_orders.ChangeSection(entry.place, entry.title, page=page, top=top))

    def move_section(self, entry: OutlineEntry, target: tuple[int, ...]) -> bool:
        """Take a section, with those inside it, to ``target`` (its place once there)."""
        if self._document is None or not entry.place or tuple(target) == entry.place:
            return False
        return self._do(outline_orders.MoveSection(entry.place, tuple(target), entry.title))

    def remove_section(self, entry: OutlineEntry) -> bool:
        """Take a section, and those inside it, out of the index. The pages stay."""
        if self._document is None or not entry.place:
            return False
        return self._do(outline_orders.RemoveSection(entry.place, entry.title))

    def go_to_outline(self, entry: OutlineEntry) -> None:
        """Go where an entry of the outline leads: its page, or the very place."""
        if 0 <= entry.page < self.page_count:
            self.remember_place()
            self._show_page_place(entry.page, entry.top)

    def _show_page_place(self, page: int, down: float | None) -> None:
        """Show a page from ``down`` points below its top (as it is shown)."""
        if not down or self._rotation != 0:
            self.scroll_to_page(page)
            return
        down = max(0.0, min(down, self._sizes[page].height))
        top = self._tops[page] + down * self._render_zoom()
        self.verticalScrollBar().setValue(self._to_units(top - self._to_pixels(PLACE_MARGIN)))

    def _store_outline(self, entries: list[OutlineEntry]) -> None:
        if self._document is None:
            return
        self._outline = entries
        self.outline_changed.emit()

    def page_sizes(self) -> list[PageSize]:
        """Sizes of the pages as the document has them (the view's turn not applied)."""
        return list(self._sizes)

    def want_print_pages(self, pages: list[int], zoom: float, annotations: bool = True) -> None:
        """Ask for ``pages`` drawn for a printer (an empty list cancels).

        They are drawn as the document is: the turn of the view and the tone of
        the paper are only for the screen. Without ``annotations``, clean.
        """
        if self._document is None:
            return
        self.service.want_prints([RenderRequest(page, zoom, 0, annotations) for page in pages])

    def want_print_piece(
        self, page: int, zoom: float, piece: tuple[int, int, int, int], annotations: bool = True
    ) -> None:
        """Ask for only a piece of a page for a printer: (left, top, right,
        bottom) in pixels of the whole page at that zoom. One sheet of a poster."""
        if self._document is None:
            return
        self.service.want_prints([RenderRequest(page, zoom, 0, annotations, piece)])

    def want_thumbnails(self, pages: list[int], width: int, height: int) -> None:
        """Ask for small pictures of ``pages`` that fit in ``width`` x ``height`` pixels.

        Replaces the previous list. They arrive one by one in ``thumbnail_drawn``.
        """
        if self._document is None:
            return
        sizes = self._shown_sizes()
        requests = []
        for page in pages:
            if 0 <= page < len(sizes):
                size = sizes[page]
                zoom = min(width / size.width, height / size.height)
                requests.append(RenderRequest(page, zoom, self._rotation))
        self.service.want_thumbnails(requests)

    def shutdown(self) -> None:
        """Close the document and stop the helper process."""
        self.close_document()
        self.service.shutdown()

    @property
    def document_path(self) -> Path | None:
        return self._document.path if self._document is not None else None

    @property
    def page_count(self) -> int:
        return len(self._sizes)

    def page_label(self, page: int) -> str:
        """The number the document itself gives ``page`` («vii», «A-3»), or ""
        when it gives none (or the pages were moved since it was opened)."""
        labels = self._labels
        return labels[page] if 0 <= page < len(labels) == self.page_count else ""

    def page_of_label(self, text: str) -> int | None:
        """The page whose own number is ``text`` (any case), if there is one."""
        wanted = text.strip().lower()
        labels = self._labels
        if not wanted or len(labels) != self.page_count:
            return None
        return next((n for n, label in enumerate(labels) if label.lower() == wanted), None)

    @property
    def current_page(self) -> int:
        """Page at the top of the window, counting from 0. -1 without document."""
        return self._current_page

    # ---- search results ---------------------------------------------------

    def set_search_marks(self, hits: list[SearchHit], current: SearchHit | None = None) -> None:
        """Mark these results on the pages; ``current`` stands out from the rest."""
        self._marks = {}
        self._current_mark = current
        self.add_search_marks(hits)

    def add_search_marks(self, hits: list[SearchHit]) -> None:
        for hit in hits:
            self._marks.setdefault(hit.page, []).append(hit)
            if hit.next_rects:  # a result that goes on to the next page
                self._marks.setdefault(hit.page + 1, []).append(hit)
        self.viewport().update()
        self.marks_changed.emit()

    def show_search_hit(self, hit: SearchHit) -> None:
        """Make ``hit`` the current result and bring it into view."""
        self._current_mark = hit
        if 0 <= hit.page < self.page_count and hit.rects:
            first = self._shown_rect(hit.page, hit.rects[0])
            last = self._shown_rect(hit.page, hit.rects[-1])
            # From one result to the next is still the same search: "Volver"
            # goes to where the reader was before it.
            landed = self._search_landed
            if landed is None or not _same_view(landed, self._place_now()):
                self.remember_place()
            self._bring_into_view(hit.page, first, last)
            self._search_landed = self._place_now()
        self.viewport().update()
        self.hit_shown.emit(hit)

    def want_annotations(self) -> None:
        """Ask for every annotation of the document. They arrive in
        ``annotations_listed``, as the document is when the helper reads them."""
        if self._document is not None:
            self._list_id = self.service.list_annotations()

    def want_properties(self) -> None:
        """Ask for the properties of the document as it is now (with what was
        changed and not saved yet): ``properties_listed``."""
        if self._document is not None:
            self._properties_id = self.service.ask_properties()

    def _properties_came(self, ask_id: int, found: object) -> None:
        if self._document is not None and ask_id == self._properties_id:
            self.properties_listed.emit(found)

    def want_blank_pages(self) -> None:
        """Ask which pages are blank, as the document is now: ``blank_pages_found``."""
        if self._document is None:
            self.blank_pages_found.emit(None)
            return
        self._blank_id = self.service.ask_blank_pages()

    def _blank_came(self, ask_id: int, found: object) -> None:
        if self._document is not None and ask_id == self._blank_id:
            self.blank_pages_found.emit(found)

    def want_page_copy(self, pages) -> None:
        """Ask for a copy of those pages, as they are now (with their notes):
        ``pages_copied``."""
        pages = sorted({page for page in pages if 0 <= page < self.page_count})
        if self._document is None or not pages:
            self.pages_copied.emit(None)
            return
        self._copy_id = self.service.ask_page_copy(pages)

    def _copy_came(self, ask_id: int, found: object) -> None:
        if self._document is not None and ask_id == self._copy_id:
            self.pages_copied.emit(found)

    def crop_pages(self, pages: list[int], how: tuple) -> None:
        """«Recortar páginas» (see ``app.core.crop``): the helper works out
        the boxes, then the order is done; ``cropped`` says how many pages."""
        if self._document is None or not pages:
            self.cropped.emit(0)
            return
        self._crop_id = self.service.ask_crop_boxes(pages, how)

    def _crop_came(self, ask_id: int, found: object) -> None:
        if self._document is None or ask_id != self._crop_id:
            return
        if not found:
            self.cropped.emit(0)
            return
        order = crop.CropPages(tuple(found))
        self.cropped.emit(len(order.pages()) if self._do(order) else 0)

    def set_info(self, order) -> bool:
        """Change the title, author, subject and key words. Deshacer puts them back."""
        return self._do(order)

    def want_attachments(self) -> None:
        """Ask for the files inside the PDF, as it is now (with what was
        attached or taken away and not saved yet): ``attachments_listed``."""
        if self._document is not None:
            self._attachments_id = self.service.list_attachments()

    def _attachments_came(self, list_id: int, found: object) -> None:
        if self._document is not None and list_id == self._attachments_id:
            self.attachments_listed.emit(list(found))

    def export_attachments(self, keys, folder=None, target=None, to_open: bool = False) -> int:
        """Write attached files out (see ``RenderService.export_attachments``).
        The answer comes in ``attachments_exported`` with the number returned."""
        if self._document is None:
            return 0
        return self.service.export_attachments(list(keys), folder, target, to_open)

    def attach(self, order: attachments.AddAttachment) -> bool:
        """Attach a file to the document. Deshacer takes it away again."""
        return self._do(order)

    def remove_attachment(self, name: str) -> bool:
        """Take a file of the document's list away. Deshacer puts it back."""
        if self._document is None or not name:
            return False
        return self._do(attachments.RemoveAttachment(name))

    def want_summary(self) -> None:
        """Ask for every annotation with what it says whole: ``summary_listed``."""
        if self._document is not None:
            self._summary_id = self.service.list_annotations(whole=True)

    def _annotations_came(self, list_id: int, entries: object) -> None:
        if self._document is None:
            return
        if list_id == self._summary_id:
            self._summary_id = -1
            self.summary_listed.emit(list(entries))
        elif list_id == self._list_id:
            self.annotations_listed.emit(list(entries))

    def go_to_place(self, typed: str) -> bool:
        """Go to an article, a section, a chapter… written as people write it
        ("art. 14", "3.2", "capítulo II"). False if the text is not one.

        The answer comes through ``place_answered``. The same text again goes
        on to the next place with that number (a second law in the document).
        """
        wanted = places.parse_wanted(typed)
        if wanted is None or self._document is None:
            return False
        after = None
        if self._place_shown is not None and self._place_shown[0] == wanted:
            after = self._place_shown[1:]
        self._place_asked = (self.service.find_place(wanted, after), wanted)
        return True

    def _place_came(self, place_id: int, place: object) -> None:
        asked, self._place_asked = self._place_asked, None
        if asked is None or asked[0] != place_id or self._document is None:
            if asked is not None and asked[0] != place_id:
                self._place_asked = asked  # an older answer: still waiting
            return
        if place is None or not 0 <= place.page < self.page_count:
            self.place_answered.emit(False)
            return
        self._place_shown = (asked[1], place.page, place.letter)
        self.remember_place()
        rect = self._shown_rect(place.page, place.rect)
        zoom = self._render_zoom()
        top = self._tops[place.page] + rect[1] * zoom
        margin = self._to_pixels(PLACE_MARGIN)
        self.verticalScrollBar().setValue(self._to_units(top - margin))
        self._bring_into_view(place.page, rect, rect)  # sideways, with a lot of zoom
        self.place_answered.emit(True)

    def show_annotation(self, page: int, rect, name: str = "") -> None:
        """Bring an annotation into view (``rect`` as the page is shown) and
        pick it, so it can be moved or removed at once."""
        if not 0 <= page < self.page_count:
            return
        self.remember_place()
        shown = self._shown_rect(page, tuple(rect))  # the view may be turned
        self._bring_into_view(page, shown, shown)
        if name and self._annotations_shown:
            item = self._item(page, name)
            if item is not None:
                self.pick(item)
            else:
                self._pick_when_read = (page, name)
                self._want_notes(page)
        self.viewport().update()

    def _bring_into_view(self, page: int, first, last) -> None:
        """Scroll, if needed, so that the part of a page from ``first`` to
        ``last`` (rectangles as the page is drawn) is seen."""
        zoom = self._render_zoom()
        top = self._tops[page] + min(first[1], last[1]) * zoom
        bottom = self._tops[page] + max(first[3], last[3]) * zoom
        view_top = self._scroll_y()
        view_height = self._to_pixels(self.viewport().height())
        if top < view_top or bottom > view_top + view_height:
            self.verticalScrollBar().setValue(self._to_units(top - view_height / 3))
        # With a lot of zoom the result can be off to one side.
        page_left = self._page_left(page) + self._scroll_x()
        left = page_left + min(first[0], last[0]) * zoom
        right = page_left + max(first[2], last[2]) * zoom
        view_left = self._scroll_x()
        view_width = self._to_pixels(self.viewport().width())
        if left < view_left or right > view_left + view_width:
            self.horizontalScrollBar().setValue(self._to_units(left - view_width / 3))

    def search_marks(self) -> dict[int, list[SearchHit]]:
        return self._marks

    # ---- zoom -----------------------------------------------------------

    @property
    def current_mark(self) -> SearchHit | None:
        return self._current_mark

    @property
    def zoom(self) -> float:
        """Zoom as people understand it: 1.0 means 100 %. While only the text
        is seen, the size of its letters."""
        if self.text_only is not None:
            return self.text_only.scale
        return self._zoom / POINT_TO_PIXEL

    @property
    def fit(self) -> Fit:
        return self._fit

    def set_zoom(self, zoom: float) -> None:
        if self.text_only is not None:
            self.text_only.set_scale(zoom)
            self.zoom_changed.emit(self.zoom)
            return
        self._fit = Fit.NONE
        self._apply_zoom(zoom * POINT_TO_PIXEL)

    def zoom_in(self) -> None:
        self.set_zoom(self.zoom * ZOOM_STEP)

    def zoom_out(self) -> None:
        self.set_zoom(self.zoom / ZOOM_STEP)

    def zoom_around(self, factor: float, position) -> None:
        """Multiply the zoom by ``factor`` keeping still what is under ``position``.

        ``position`` is a point of the visible area (where the pointer is): the
        spot of the page under it stays under it, like in a map.
        """
        x, y = self._to_pixels(position.x()), self._to_pixels(position.y())
        anchor = None
        if self._tops:
            height = self._scroll_y() + y
            page = self._page_at(height, x)
            if self._heights[page] and self._widths[page]:
                down = (height - self._tops[page]) / self._heights[page]
                across = (x - self._page_left(page)) / self._widths[page]
                anchor = (page, down, across)
        self.set_zoom(self.zoom * factor)
        if anchor is None or anchor[0] >= len(self._tops):
            return
        page, down, across = anchor
        top = self._tops[page] + down * self._heights[page] - y
        self.verticalScrollBar().setValue(self._to_units(top))
        left = self._page_left(page) + self._scroll_x() + across * self._widths[page] - x
        self.horizontalScrollBar().setValue(self._to_units(left))

    @property
    def rotation(self) -> int:
        """Quarter turns added for viewing, in degrees. The file is not changed."""
        return self._rotation

    def set_rotation(self, degrees: int) -> None:
        degrees %= 360
        if degrees == self._rotation or degrees % 90:
            return
        page = max(self._current_page, 0)
        self._rotation = degrees
        self._cache.clear()  # every picture was drawn the other way round
        self._cache_bytes = 0
        self._forget_tiles()
        self._layout()
        self.scroll_to_page(page)
        self.rotation_changed.emit(degrees)
        self.zoom_changed.emit(self.zoom)
        self._scrolled()

    def rotate_view(self) -> None:
        """Turn the pages a quarter turn to the right, only on screen."""
        self.close_text_only()
        self.set_rotation(self._rotation + 90)

    def _shown_sizes(self) -> list[PageSize]:
        """Page sizes as they are seen, with the viewing rotation applied."""
        if self._rotation in (90, 270):
            return [PageSize(size.height, size.width) for size in self._sizes]
        return self._sizes

    def shown_page_size(self, page: int) -> PageSize:
        """Size of a page in points, as it is seen (viewing rotation applied)."""
        return self._shown_sizes()[page]

    def _shown_rect(self, page: int, rect: tuple[float, float, float, float]):
        """Where a rectangle of the page is on the turned page (in points)."""
        x0, y0, x1, y1 = rect
        size = self._sizes[page]
        if self._rotation == 90:
            return (size.height - y1, x0, size.height - y0, x1)
        if self._rotation == 180:
            return (size.width - x1, size.height - y1, size.width - x0, size.height - y0)
        if self._rotation == 270:
            return (y0, size.width - x1, y1, size.width - x0)
        return rect

    def _usual_letters(self) -> bool:
        """While only the text is seen, its letters back to their usual size."""
        if self.text_only is None:
            return False
        from app.ui.text_only import DEFAULT_SCALE

        self.set_zoom(DEFAULT_SCALE)
        return True

    def fit_comfortable(self) -> None:
        """Back to the size a document has when it is opened."""
        if self._usual_letters():
            return
        self._fit = Fit.COMFORTABLE
        self._apply_zoom(self._zoom_for_fit())

    def fit_width(self) -> None:
        """Make the page as wide as the window."""
        if self._usual_letters():
            return
        self._fit = Fit.WIDTH
        self._apply_zoom(self._zoom_to_fit_width())

    def fit_page(self) -> None:
        """Make a whole page visible at once."""
        if self._usual_letters():
            return
        self._fit = Fit.PAGE
        self._apply_zoom(self._zoom_to_fit_page())

    def _zoom_to_fit_page(self) -> float:
        if not self._sizes:
            return self._zoom
        sizes = self._shown_sizes()
        tallest = max(max(sizes[page].height for page in row) for row in self._rows())
        available = self.viewport().height() - 2 * PAGE_GAP - 0.5
        return max(MIN_ZOOM, min(self._zoom_to_fit_width(), available / tallest))

    def _zoom_for_fit(self) -> float:
        if self._fit is Fit.PAGE:
            return self._zoom_to_fit_page()
        if self._fit is Fit.COMFORTABLE:
            return min(self._zoom_to_fit_width(), COMFORTABLE_ZOOM * POINT_TO_PIXEL)
        return self._zoom_to_fit_width()

    def _zoom_to_fit_width(self) -> float:
        if not self._sizes:
            return self._zoom
        sizes = self._shown_sizes()
        # Half a unit less, so that rounding up to whole pixels never makes
        # the page one pixel too wide (a sideways scroll bar would appear).
        available = self.viewport().width() - 2 * SIDE_MARGIN - 0.5
        # The widest row: one page, or two with the gap between them.
        fitted = min(
            (available - PAGE_GAP * (len(row) - 1)) / sum(sizes[page].width for page in row)
            for row in self._rows()
        )
        return max(MIN_ZOOM, min(MAX_ZOOM, fitted))

    def _apply_zoom(self, zoom: float) -> None:
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        if abs(zoom - self._zoom) < 1e-6 and self._tops:
            return
        place = self._place()
        self._zoom = zoom
        self._layout()
        self._return_to(place)
        self.zoom_changed.emit(self.zoom)
        self._scrolled()

    def _place(self) -> tuple[int, float]:
        """The page being read and how far down it the top of the window is."""
        page = max(self._current_page, 0)
        inside = 0.0
        if self._tops and self._heights[page]:
            inside = (self._scroll_y() - self._tops[page]) / self._heights[page]
        return page, inside

    def _return_to(self, place: tuple[int, float]) -> None:
        """Stay on the same spot of the same page after the sizes have changed."""
        page, inside = place
        if page < len(self._tops):
            self.verticalScrollBar().setValue(
                self._to_units(self._tops[page] + inside * self._heights[page])
            )

    # ---- geometry -------------------------------------------------------

    def _scale(self) -> float:
        return self.devicePixelRatioF()

    def _to_pixels(self, units: float) -> int:
        return round(units * self._scale())

    def _to_units(self, pixels: float) -> int:
        return round(pixels / self._scale())

    def _render_zoom(self) -> float:
        """Screen pixels per point: what the helper is asked to draw."""
        return round(self._zoom * self._scale(), 4)

    def _scroll_y(self) -> int:
        return self._to_pixels(self.verticalScrollBar().value())

    def _scroll_x(self) -> int:
        return self._to_pixels(self.horizontalScrollBar().value())

    # ---- two pages side by side ---------------------------------------------

    @property
    def two_pages(self) -> bool:
        return self._spread

    @property
    def cover_alone(self) -> bool:
        return self._cover

    def set_two_pages(self, on: bool, cover_alone: bool | None = None) -> None:
        """Show the pages two by two, like an open book (``cover_alone``: the
        first page by itself), or one under the other."""
        self.close_text_only()
        cover = self._cover if cover_alone is None else bool(cover_alone)
        if bool(on) == self._spread and cover == self._cover:
            return
        place = self._place()
        self._spread, self._cover = bool(on), cover
        self._layout()
        self._return_to(place)
        self._scrolled()
        self.two_pages_changed.emit(self._spread)

    def _rows(self) -> list[list[int]]:
        """The pages of each row: one each, or two by two."""
        count = len(self._sizes)
        if not self._spread:
            return [[page] for page in range(count)]
        rows: list[list[int]] = []
        page = 0
        if self._cover and count:
            rows.append([0])
            page = 1
        while page < count:
            rows.append(list(range(page, min(page + 2, count))))
            page += 2
        return rows

    def _row_start(self, page: int) -> int:
        """The first page of the row ``page`` is in."""
        if not self._spread or not self._tops:
            return page
        return bisect.bisect_left(self._tops, self._tops[page])

    def _turn_page(self, step: int) -> None:
        """Show the whole next (``step`` 1) or previous (-1) page or row."""
        gap = self._to_pixels(PAGE_GAP)
        tops = sorted(set(self._tops))
        now = self._scroll_y() + gap
        row = max(0, bisect.bisect_right(tops, now + 1) - 1)
        if step < 0 and tops[row] < now - 1:
            step = 0  # half way down a page: first back to its top
        row = max(0, min(len(tops) - 1, row + step))
        self.verticalScrollBar().setValue(self._to_units(max(0, tops[row] - gap)))

    def _page_at(self, y: int, x: int | None = None) -> int:
        """The page at the height ``y`` (in pixels of the whole document);
        with two pages a row, the one nearest ``x`` (pixels of the window)."""
        page = max(0, bisect.bisect_right(self._tops, y) - 1)
        if not self._spread or x is None:
            return self._row_start(page)
        first = self._row_start(page)

        def distance(candidate: int) -> int:
            left = self._page_left(candidate)
            return max(left - x, x - (left + self._widths[candidate]), 0)

        return min(range(first, page + 1), key=distance)

    def _layout(self) -> None:
        if self._fit is not Fit.NONE and self._sizes:
            fitted = self._zoom_for_fit()
            if abs(fitted - self._zoom) > 1e-6:
                self._zoom = fitted
                self.zoom_changed.emit(self.zoom)
        zoom = self._render_zoom()
        gap = self._to_pixels(PAGE_GAP)
        sizes = self._shown_sizes()
        self._widths = [_engine_pixels(size.width, zoom) for size in sizes]
        self._heights = [_engine_pixels(size.height, zoom) for size in sizes]
        self._tops = [0] * len(sizes)
        self._lefts = [0] * len(sizes)
        self._row_widths = [0] * len(sizes)
        top = gap
        for row in self._rows():
            across = 0
            for page in row:
                self._tops[page] = top
                self._lefts[page] = across
                across += self._widths[page] + gap
            for page in row:
                self._row_widths[page] = across - gap
            top += max(self._heights[page] for page in row) + gap
        self._total_height = top if self._sizes else 0
        self._content_width = (
            max(self._row_widths) + 2 * self._to_pixels(SIDE_MARGIN) if self._sizes else 0
        )
        view = self.viewport().size()
        vertical, horizontal = self.verticalScrollBar(), self.horizontalScrollBar()
        vertical.setRange(0, max(0, self._to_units(self._total_height) - view.height()))
        vertical.setPageStep(view.height())
        vertical.setSingleStep(48)
        horizontal.setRange(0, max(0, self._to_units(self._content_width) - view.width()))
        horizontal.setPageStep(view.width())
        horizontal.setSingleStep(48)
        self.viewport().update()

    def _visible_pages(self) -> range:
        if not self._tops:
            return range(0)
        top = self._scroll_y()
        bottom = top + self._to_pixels(self.viewport().height())
        first = self._row_start(max(0, bisect.bisect_right(self._tops, top) - 1))
        last = bisect.bisect_left(self._tops, bottom)
        return range(first, max(first + 1, last))

    def _page_left(self, page: int) -> int:
        view_width = self._to_pixels(self.viewport().width())
        width = max(view_width, self._content_width)
        if not self._spread:
            return (width - self._widths[page]) // 2 - self._scroll_x()
        return (width - self._row_widths[page]) // 2 + self._lefts[page] - self._scroll_x()

    # ---- drawing requests ----------------------------------------------

    def _scrolled(self) -> None:
        visible = self._visible_pages()
        current = visible.start if len(visible) else -1
        if len(visible) > 1:
            # The page that fills most of the window counts as the current one.
            middle = self._scroll_y() + self._to_pixels(self.viewport().height()) // 3
            current = self._row_start(max(0, bisect.bisect_right(self._tops, middle) - 1))
        if current != self._current_page:
            self._current_page = current
            self.page_changed.emit(current + 1, self.page_count)
        self._request_pages()
        self._place_editor()
        self._place_field_editor()
        self._place_picked_bar()
        self.shape_tool.place_bar()
        self.viewport().update()

    def _request_pages(self) -> None:
        if self._document is None or self._out_of_sight:
            return  # nothing to draw, or out of sight: drawn when it comes back
        visible = self._visible_pages()
        if not len(visible):
            return
        order = list(visible)
        order += range(visible.stop, min(self.page_count, visible.stop + PAGES_AHEAD))
        order += range(max(0, visible.start - PAGES_BEHIND), visible.start)
        zoom = self._render_zoom()
        # With a lot of zoom every page is a huge picture. Pages out of sight are
        # only drawn ahead of time while they fit in memory; otherwise they would
        # push out the ones being read and be asked for again, without end.
        self._wanted = []
        room = CACHE_BYTES
        for page in order:
            whole = self._page_zoom(page)
            pixels = self._widths[page] * self._heights[page] * (whole / zoom) ** 2
            room -= min(pixels, MAX_PIXELS_PER_PAGE) * 3
            if room < 0 and page not in visible:
                break
            if page in self._failed_pages:
                continue  # it cannot be drawn: asking again would only fail again
            if page not in self._cache or self._cache[page][0] != whole or page in self._stale:
                self._wanted.append(RenderRequest(page, whole, self._rotation, self._look(page)))
        # Very close: the pieces in sight, sharp, after the light whole pages.
        for page in visible:
            if self._tiled(page) and page not in self._failed_pages:
                self._wanted += self._wanted_tiles(page, zoom)
        self.service.want(self._wanted)
        for page in visible:
            self._want_notes(page)

    # ---- pages seen very close: by pieces ------------------------------------

    def _tiled(self, page: int) -> bool:
        """Whether this page is too big at this zoom to be drawn whole."""
        return self._widths[page] * self._heights[page] > TILES_FROM_PIXELS

    def _page_zoom(self, page: int) -> float:
        """The zoom the whole page is drawn at: the one on screen or, for a page
        seen by pieces, a lighter one that is shown stretched under them."""
        zoom = self._render_zoom()
        if not self._tiled(page):
            return zoom
        pixels = self._widths[page] * self._heights[page]
        return round(zoom * (BASE_PIXELS / pixels) ** 0.5, 4)

    def _tiles_in_sight(self, page: int, around: int = 0) -> list[tuple[int, int]]:
        """The (column, row) of the pieces of a page on screen, and ``around`` more
        on each side, the nearest to the middle of the window first."""
        width, height = self._widths[page], self._heights[page]
        left = self._page_left(page)
        top = self._tops[page] - self._scroll_y()
        view_w = self._to_pixels(self.viewport().width())
        view_h = self._to_pixels(self.viewport().height())
        columns = -(-width // TILE_SIZE)
        rows = -(-height // TILE_SIZE)
        first_col = max(0, (0 - left) // TILE_SIZE - around)
        last_col = min(columns - 1, (view_w - 1 - left) // TILE_SIZE + around)
        first_row = max(0, (0 - top) // TILE_SIZE - around)
        last_row = min(rows - 1, (view_h - 1 - top) // TILE_SIZE + around)
        middle_x, middle_y = view_w / 2 - left, view_h / 2 - top
        found = [
            (column, row)
            for row in range(first_row, last_row + 1)
            for column in range(first_col, last_col + 1)
        ]
        found.sort(
            key=lambda place: (
                ((place[0] + 0.5) * TILE_SIZE - middle_x) ** 2
                + ((place[1] + 0.5) * TILE_SIZE - middle_y) ** 2
            )
        )
        return found

    def _tile_fresh(self, key: tuple[int, int, int], zoom: float) -> bool:
        tile = self._tiles.get(key)
        return tile is not None and tile[0] == zoom and tile[4] == self._editions.get(key[0], 0)

    def _wanted_tiles(self, page: int, zoom: float) -> list[RenderRequest]:
        wanted = []
        for column, row in self._tiles_in_sight(page, TILES_AROUND):
            if self._tile_fresh((page, column, row), zoom):
                continue
            left, top = column * TILE_SIZE, row * TILE_SIZE
            right = min(left + TILE_SIZE, self._widths[page])
            bottom = min(top + TILE_SIZE, self._heights[page])
            wanted.append(
                RenderRequest(
                    page, zoom, self._rotation, self._look(page), (left, top, right, bottom)
                )
            )
        return wanted

    def _store_tile(self, result: RenderedPage) -> None:
        if result.zoom != self._render_zoom() or not self._tiled(result.page):
            return  # asked for at another zoom
        image = QImage(
            result.samples,
            result.width,
            result.height,
            result.stride,
            QImage.Format.Format_RGB888,
        ).copy()
        key = (result.page, result.tile[0] // TILE_SIZE, result.tile[1] // TILE_SIZE)
        old = self._tiles.pop(key, None)
        if old is not None:
            self._tile_bytes -= old[1].sizeInBytes()
        edition = self._editions.get(result.page, 0)
        self._tiles[key] = (result.zoom, image, result.left, result.top, edition)
        self._tile_bytes += image.sizeInBytes()
        self._trim_tiles()
        if result.page in self._settling and not self._waiting_tiles(result.page):
            self._settling.pop(result.page, None)  # every piece in sight has it now
        if result.page in self._visible_pages():
            self.viewport().update()

    def _waiting_tiles(self, page: int) -> bool:
        """Whether a piece of this page in sight is still missing or old."""
        zoom = self._render_zoom()
        return any(
            not self._tile_fresh((page, column, row), zoom)
            for column, row in self._tiles_in_sight(page)
        )

    def _trim_tiles(self) -> None:
        """Forget pieces drawn at another zoom first, then the farthest from sight."""
        if self._tile_bytes <= TILE_CACHE_BYTES:
            return
        zoom = self._render_zoom()
        visible = self._visible_pages()
        in_sight = {
            (page, *place)
            for page in visible
            if self._tiled(page)
            for place in self._tiles_in_sight(page)
        }

        def worth(key) -> tuple:
            page, column, row = key
            if key in in_sight:
                return (2, 0)
            same_zoom = self._tiles[key][0] == zoom
            distance = abs(page - self._current_page) * 1000 + column + row
            return (1 if same_zoom else 0, -distance)

        for key in sorted(self._tiles, key=worth):
            if self._tile_bytes <= TILE_CACHE_BYTES or key in in_sight:
                break
            self._tile_bytes -= self._tiles.pop(key)[1].sizeInBytes()

    def _forget_tiles(self, keep_in_sight: bool = False) -> None:
        kept: set[tuple[int, int, int]] = set()
        if keep_in_sight and self._tops:
            kept = {
                (page, *place)
                for page in self._visible_pages()
                if self._tiled(page)
                for place in self._tiles_in_sight(page)
            }
        for key in [key for key in self._tiles if key not in kept]:
            self._tile_bytes -= self._tiles.pop(key)[1].sizeInBytes()

    def _mark_stale(self, pages) -> None:
        """These pages have changed: their pictures are old. They stay on screen
        until the new ones arrive, so nothing blinks."""
        for page in pages:
            self._stale.add(page)
            self._editions[page] = self._editions.get(page, 0) + 1

    def tile_count(self) -> int:
        """How many pieces of pages seen very close are drawn and kept."""
        return len(self._tiles)

    def _look(self, page: int) -> bool | tuple[str, ...]:
        """What of the annotations a page is drawn with (see ``RenderRequest``)."""
        if self._hiding is not None and self._hiding[0] == page and self._annotations_shown:
            return (self._hiding[1],)
        return self._annotations_shown

    def _helper_restarted(self) -> None:
        """The helper died and a new one takes over: ask again for what was pending."""
        self._asked_texts = set(self._texts)  # letters asked for and never received
        for page in sorted(self._asked_notes):
            self.service.want_notes(page)
        self._request_pages()

    def failed_pages(self) -> set[int]:
        """Pages of this document that could not be drawn (damaged)."""
        return set(self._failed_pages)

    def _mark_failed(self, page: int, _zoom: float, _message: str) -> None:
        """A damaged page: say so on its sheet and go on with the others."""
        if self._document is None or not 0 <= page < self.page_count:
            return
        self._failed_pages.add(page)
        self.viewport().update()
        self._request_pages()

    def _store_page(self, result: RenderedPage) -> None:
        if self._document is None or result.page >= self.page_count:
            return
        if result.rotation != self._rotation:
            return  # drawn before the view was turned
        if result.annotations != self._look(result.page):
            return  # drawn before the annotations were hidden or shown
        if self._out_of_sight and result.page not in self._visible_pages():
            return  # asked for before another tab came in front
        if result.tile is not None:
            self._store_tile(result)
            return
        image = QImage(
            result.samples,
            result.width,
            result.height,
            result.stride,
            QImage.Format.Format_RGB888,
        ).copy()  # own copy: the bytes object will not outlive this call
        self._stale.discard(result.page)
        sketching = {sketch[0] for sketch in self._sent_sketches.values()}
        if result.page not in sketching and not (
            self._tiled(result.page) and self._waiting_tiles(result.page)
        ):
            self._settling.pop(result.page, None)  # the picture has it now
        old = self._cache.pop(result.page, None)
        if old is not None:
            self._cache_bytes -= old[1].sizeInBytes()
        self._cache[result.page] = (result.zoom, image)
        self._cache_bytes += image.sizeInBytes()
        self._trim_cache()
        self.page_drawn.emit(result.page, result.seconds)
        if isinstance(result.annotations, tuple) and isinstance(self.note_panel, TextEditor):
            # The page no longer shows the old text (a callout has its own paper).
            self.note_panel.set_covering(self._callout is not None)
        self._want_text(result.page)  # a page on screen can be selected at once
        if result.page in self._visible_pages():
            self.viewport().update()
            if not self._shown_first:
                self._shown_first = True
                self.first_page_shown.emit()

    def _trim_cache(self) -> None:
        """Forget the pages farthest from the one being read."""
        while self._cache_bytes > CACHE_BYTES and len(self._cache) > 1:
            farthest = max(self._cache, key=lambda page: abs(page - self._current_page))
            self._cache_bytes -= self._cache.pop(farthest)[1].sizeInBytes()

    def area_picture(self, page: int, box: tuple[float, float, float, float]) -> QImage | None:
        """The part ``box`` (in points of the page) of the drawn page, as it is
        seen (turned as it is shown, with the annotations), at the size it is
        drawn on screen: what «Capturar zona» copies, as Acrobat's snapshot.
        None if the page is not drawn yet."""
        kept = self._cache.get(page)
        if kept is None or not 0 <= page < self.page_count:
            return None
        image = kept[1]
        corners = [self._shown_point(page, (x, y)) for x in box[::2] for y in box[1::2]]
        size = self._sizes[page]
        shown_width = size.height if self._rotation in (90, 270) else size.width
        scale = image.width() / max(shown_width, 1.0)
        left = min(x for x, _y in corners) * scale
        top = min(y for _x, y in corners) * scale
        right = max(x for x, _y in corners) * scale
        bottom = max(y for _x, y in corners) * scale
        area = QRect(int(left), int(top), max(1, int(right - left)), max(1, int(bottom - top)))
        area = area.intersected(image.rect())
        if area.isEmpty():
            return None
        return image.copy(area)

    def cached_pages(self) -> dict[int, float]:
        """Pages that are drawn and ready, with the zoom they were drawn at."""
        return {page: zoom for page, (zoom, _image) in self._cache.items()}

    # ---- Qt events ------------------------------------------------------

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self.viewport())
        painter.fillRect(self.viewport().rect(), QColor(theme.colours().canvas))
        if not self._tops:
            return
        scale = self._scale()
        painter.scale(1 / scale, 1 / scale)  # from here on, real screen pixels
        scroll_y = self._scroll_y()
        zoom = self._render_zoom()
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * scale * 1.4)
        painter.setFont(font)
        for page in self._visible_pages():
            target = QRect(
                self._page_left(page),
                self._tops[page] - scroll_y,
                self._widths[page],
                self._heights[page],
            )
            # A soft shadow, so the page looks like a sheet lying on the desk.
            edge = max(1, round(scale))
            for step, alpha in ((3, 7), (2, 12), (1, 20)):
                grow = step * edge
                painter.fillRect(
                    target.adjusted(-grow, -grow + edge, grow, grow + edge), QColor(0, 0, 0, alpha)
                )
            cached = self._cache.get(page)
            if cached is None:
                painter.fillRect(target, PAPER_COLOR)
                painter.setPen(WAITING_TEXT_COLOR)
                painter.drawText(
                    target,
                    Qt.AlignmentFlag.AlignCenter,
                    self.tr("La página {0} está dañada y no se puede mostrar").format(page + 1)
                    if page in self._failed_pages
                    else self.tr("Página {0}").format(page + 1),
                )
            elif cached[0] == zoom and _same_size(cached[1], target):
                painter.drawImage(target.topLeft(), cached[1])  # exact, pixel for pixel
            else:
                # Drawn for another zoom: stretch it until the sharp one arrives.
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                painter.drawImage(target, cached[1])
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            if self._tiled(page):
                self._paint_tiles(painter, page, target, zoom)
            self._tint_paper(painter, target)
            for hit in self._marks.get(page, ()):
                color = CURRENT_MARK_COLOR if hit is self._current_mark else MARK_COLOR
                for rect in hit.rects if hit.page == page else hit.next_rects:
                    x0, y0, x1, y1 = self._shown_rect(page, rect)
                    mark = QRectF(x0 * zoom, y0 * zoom, (x1 - x0) * zoom, (y1 - y0) * zoom)
                    painter.fillRect(mark.translated(target.left(), target.top()), color)
            self._paint_spoken(painter, page, target, zoom)
            for rect in self._selection_rects(page):
                x0, y0, x1, y1 = self._shown_rect(page, rect)
                mark = QRectF(x0 * zoom, y0 * zoom, (x1 - x0) * zoom, (y1 - y0) * zoom)
                painter.fillRect(mark.translated(target.left(), target.top()), SELECTION_COLOR)
            if self._reading_caret is not None and self._reading_caret[0] == page:
                self._paint_reading_caret(painter, page, target, zoom, scale)
            if self._annotations_shown and (self._doc_links.get(page) or self._own_links(page)):
                self._paint_doc_links(painter, page, target, zoom)
            if self._fields.get(page) and self._markup_tool != FORM_TOOL:
                self._paint_fields(painter, page, target, zoom)
            if self._sign_places.get(page) and self.highlight_fields and not self._markup_tool:
                self._paint_sign_places(painter, page, target, zoom)
            if self._review:
                self._paint_covers(painter, page, target, zoom)
            elif self._annotations_shown:
                self._paint_comment_signs(painter, page, target)
            self._paint_sketches(painter, page, target, zoom)
            if self._markup_tool == IMAGE_TOOL:
                self._paint_images(painter, page, target, zoom)
            self.paragraph_tool.paint(painter, page, target, zoom)
            if self._markup_tool == RULES_TOOL:
                self.shape_tool.paint(painter, page, target, zoom)
            if self._markup_tool == FORM_TOOL:
                self.form_designer.paint(painter, page, target, zoom)
            if self._markup_tool == PLACE_TOOL:
                # The empty signature fields: a place ready for the signature.
                for _name, field in self.signature_fields.get(page, ()):
                    x0, y0, x1, y1 = self._shown_rect(page, field)
                    box = QRectF(x0 * zoom, y0 * zoom, (x1 - x0) * zoom, (y1 - y0) * zoom)
                    painter.setPen(QPen(PLACE_COLOR, max(1.0, 2 * scale)))
                    painter.setBrush(PLACE_FILL)
                    painter.drawRect(box.translated(target.left(), target.top()))
            self._paint_ghost(painter, page, target, zoom)
            if self._place_hover is not None and self._place_hover[0] == page:
                x0, y0, x1, y1 = self._shown_rect(page, self._place_hover[1])
                box = QRectF(x0 * zoom, y0 * zoom, (x1 - x0) * zoom, (y1 - y0) * zoom)
                painter.setPen(QPen(PLACE_COLOR, max(1.0, 1.5 * scale), Qt.PenStyle.DashLine))
                painter.setBrush(PLACE_FILL)
                painter.drawRect(box.translated(target.left(), target.top()))

    # ---- review mode ------------------------------------------------------

    @property
    def review(self) -> bool:
        return self._review

    def set_review(self, on: bool) -> None:
        """Cover what is highlighted or underlined, to try to remember it.

        Nothing changes in the document: the covers are only painted on the
        window. A click on one uncovers it; another click covers it again.
        """
        on = bool(on) and self._document is not None
        if on == self._review:
            return
        self._review = on
        self._uncovered.clear()
        if on:
            self.close_text_only()
            self.set_annotations_shown(True)  # the covers go where the marks are
            self.clear_selection()
            self.pick(None)
        self.viewport().update()
        self.review_changed.emit(on)

    def cover_all(self) -> None:
        """Cover again everything uncovered."""
        if self._uncovered:
            self._uncovered.clear()
            self.viewport().update()

    def covers_of(self, page: int) -> list[PageDrawing]:
        """The marks that are covered in the review mode on a page (all of
        them, uncovered or not), in reading order."""
        return [item for item in self._drawings.get(page, ()) if item.kind in REVIEW_KINDS]

    def uncovered(self, name: str) -> bool:
        return name in self._uncovered

    def _cover_under(self, position: QPoint) -> PageDrawing | None:
        point = self._point_on_page(position)
        if point is None:
            return None
        page, x, y = point
        for item in self.covers_of(page):
            for x0, y0, x1, y1 in item.rects:
                if x0 - COVER_MARGIN <= x <= x1 + COVER_MARGIN and (
                    y0 - COVER_MARGIN <= y <= y1 + COVER_MARGIN
                ):
                    return item
        return None

    def toggle_cover(self, name: str) -> None:
        if name in self._uncovered:
            self._uncovered.discard(name)
        else:
            self._uncovered.add(name)
        self.viewport().update()

    def _comment_signs(self, page: int) -> list[tuple[PageDrawing, QRectF]]:
        """The marks and drawings of a page with something written about them,
        and where the little sign that says so goes (a place of the window)."""
        zoom = self._render_zoom()
        found = []
        for item in self._drawings.get(page, ()):
            if not self._comment_of(item):
                continue
            x0, y0, x1, y1 = item.rects[-1] if item.rects else item.rect
            corners = [self._shown_point(page, p) for p in ((x0, y0), (x1, y1))]
            x = self._page_left(page) + max(c[0] for c in corners) * zoom
            y = self._tops[page] - self._scroll_y() + min(c[1] for c in corners) * zoom
            width, height = COMMENT_SIGN
            found.append(
                (
                    item,
                    QRectF(
                        self._to_units(x) - 2, self._to_units(y) - height / 2 - 2, width, height
                    ),
                )
            )
        return found

    def _comment_sign_under(self, position: QPoint) -> PageDrawing | None:
        point = self._page_point(position)
        if point is None or not self._annotations_shown or self._review:
            return None
        for item, box in self._comment_signs(point[0]):
            if box.adjusted(-2, -2, 2, 2).contains(QPointF(position)):
                return item
        return None

    def _paint_comment_signs(self, painter: QPainter, page: int, target: QRect) -> None:
        """A little balloon at the end of what has a comment. Only on the
        window: other readers have their own way of saying it."""
        signs = self._comment_signs(page)
        if not signs:
            return
        scale = self._scale()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.scale(scale, scale)
        for item, box in signs:
            balloon = QPainterPath()
            balloon.addRoundedRect(box, 3, 3)
            tail = QPolygonF(
                [
                    QPointF(box.left() + 3, box.bottom() - 1),
                    QPointF(box.left() + 3, box.bottom() + 4),
                    QPointF(box.left() + 8, box.bottom() - 1),
                ]
            )
            balloon.addPolygon(tail)
            color = QColor.fromRgbF(*item.color)
            painter.setPen(QPen(QColor(60, 60, 60), 1))
            painter.setBrush(color)
            painter.drawPath(balloon.simplified())
            dark = color.lightnessF() < 0.55
            painter.setPen(QPen(QColor("white") if dark else QColor(60, 60, 60), 1))
            for step in (1, 2):
                y = box.top() + step * box.height() / 3
                painter.drawLine(QPointF(box.left() + 3, y), QPointF(box.right() - 3, y))
        painter.restore()

    def _paint_tiles(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """The sharp pieces of a page seen very close, over its lighter picture."""
        for column, row in self._tiles_in_sight(page):
            tile = self._tiles.get((page, column, row))
            if tile is not None and tile[0] == zoom:
                painter.drawImage(target.left() + tile[2], target.top() + tile[3], tile[1])

    def _paint_doc_links(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """A dotted line under the words that open another document, and a
        plain one under the links to a web or a page made here."""
        scale = self._scale()
        painter.save()
        pen = QPen(DOC_LINK_COLOR, max(1.0, 1.2 * scale), Qt.PenStyle.DotLine)
        painter.setPen(pen)
        for link in (*self._doc_links.get(page, ()), *self._own_links(page)):
            if isinstance(link, PageLink):
                pen.setStyle(Qt.PenStyle.SolidLine)
                painter.setPen(pen)
            x0, y0, x1, y1 = self._shown_rect(page, link.rect)
            y = target.top() + y1 * zoom + scale
            painter.drawLine(
                QPointF(target.left() + x0 * zoom, y), QPointF(target.left() + x1 * zoom, y)
            )
        painter.restore()

    def _paint_covers(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """A block over every covered mark, in its colour, with no text seen."""
        scale = self._scale()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for item in self.covers_of(page):
            if item.name in self._uncovered:
                continue
            color = QColor.fromRgbF(*item.color)
            fill = QColor(color).darker(115) if color.lightnessF() > 0.85 else color
            painter.setPen(QPen(fill.darker(130), max(1.0, scale)))
            painter.setBrush(fill)
            for rect in item.rects:
                x0, y0, x1, y1 = self._shown_rect(page, rect)
                block = QRectF(x0 * zoom, y0 * zoom, (x1 - x0) * zoom, (y1 - y0) * zoom)
                block = block.adjusted(-scale, -scale, scale, scale)
                painter.drawRoundedRect(
                    block.translated(target.left(), target.top()), 2 * scale, 2 * scale
                )
        painter.restore()

    def _paint_sketches(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """What is being drawn or dragged on a page, and what was just put and
        is not in its picture yet (so that the line never blinks when it is
        let go). Then, the frame of what is picked."""
        waiting = [*self._settling.get(page, ()), *self._sent_sketches.values()]
        if self._sketch is not None:
            kind, color, width, opacity = self._sketch_style(self._sketch[1])
            strokes = [self._sketch[2]]
            if self._sketch[1] == CALLOUT:
                strokes = self._callout_being_placed(width)
            pressed = (self._sketch_pressures,) if self._sketch_pressures else ()
            look = (
                (self.shape_fill, self.shape_dashed)
                if kind not in (INK, CALLOUT)
                else (False, False)
            )
            if self._sketch[1] in (REDACT_TOOL, ZONE):
                look = (True, False)  # the black box, or the mark, it will be
            elif self._sketch[1] == SNAPSHOT_TOOL:
                look = (False, True)  # a dashed frame round what is copied
            waiting.append((self._sketch[0], kind, strokes, color, width, opacity, pressed, look))
        half_drawn = self.path_tool.shown_points()
        if self.path_tool.kind in drawing.MEASURES:
            half_drawn = []  # (painted apart, with its number)
        if len(half_drawn) > 1:
            waiting.append(
                (
                    self.path_tool.page,
                    self.path_tool.kind,
                    [half_drawn],
                    self.shape_color,
                    self.shape_width,
                    self.shape_opacity,
                    (),
                    (self.shape_fill, self.shape_dashed),
                )
            )
        written = self._written_callout()
        if written is not None:
            waiting.append(written)
        dragged = self._grab["change"].new if self._grab and self._grab["change"] else None
        if dragged is not None:
            shown = _sketch_of(dragged, self._sizes[dragged.page].width)
            waiting += [shown] if shown is not None else []
        waiting = [sketch for sketch in waiting if sketch[0] == page]
        painter.save()
        painter.setClipRect(target)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        try:
            for _page, kind, strokes, color, width, opacity, pressures, look in waiting:
                if kind in drawing.MEASURES:
                    self.measure_tool.paint(painter, look, target, zoom)
                    continue
                tone = QColor.fromRgbF(*color)
                tone.setAlphaF(max(0.05, min(1.0, opacity)))
                if len(pressures) == len(strokes) and all(
                    len(pressed) == len(points)
                    for pressed, points in zip(pressures, strokes, strict=True)
                ):
                    for points, pressed in zip(strokes, pressures, strict=True):
                        shown = [self._on_screen(page, point, target, zoom) for point in points]
                        self._paint_pressed(painter, shown, pressed, width * zoom, tone)
                    continue
                pen = QPen(tone, max(1.0, width * zoom))
                round_ends = kind in (
                    INK,
                    ARROW,
                    drawing.DOUBLE_ARROW,
                    drawing.ELBOW,
                    drawing.BRACE,
                    drawing.CLOUD,
                    CALLOUT,
                )
                pen.setCapStyle(Qt.PenCapStyle.RoundCap if round_ends else Qt.PenCapStyle.FlatCap)
                pen.setJoinStyle(
                    Qt.PenJoinStyle.RoundJoin if round_ends else Qt.PenJoinStyle.MiterJoin
                )
                filled, dashed = look
                if dashed:
                    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                    pen.setDashPattern([3.0, 2.0])  # as the PDF has it, in thicknesses
                painter.setPen(pen)
                for points in strokes:
                    if len(points) < 2:
                        continue
                    self._paint_shape(
                        painter, page, kind, points, target, zoom, width, tone, opacity, filled
                    )
        finally:
            # Whatever happens above, the painter is left as it was found.
            painter.restore()
        self.measure_tool.paint_half_drawn(painter, page, target, zoom)
        self.path_tool.paint_corners(painter, page, target, zoom)
        self.measure_tool.paint_aim(painter, page, target, zoom)
        self._paint_frame(painter, page, target, zoom)

    def _callout_being_placed(self, width: float) -> list:
        """The lines of a callout while its text is dragged to its place."""
        _page, _tool, points = self._sketch
        tip = points[0]
        if len(points) < 2 or self._is_tap(self._sketch[0], points):
            return []
        return _callout_strokes(self._callout_box(self._sketch[0], points[-1]), tip, width)

    def _callout_box(self, page: int, middle) -> tuple[float, float, float, float]:
        """An empty text whose first line is centred on a point, on the page."""
        across, high = 6 * self.text_size, self.text_size * notes.LINE_HEIGHT + 2 * notes.PADDING
        sheet = self._sizes[page]
        x = max(0.0, min(sheet.width - across, middle[0] - across / 2))
        y = max(0.0, min(sheet.height - high, middle[1] - high / 2))
        return (x, y, x + across, y + high)

    def _written_callout(self) -> tuple | None:
        """The frame and the arrow of the callout being written."""
        editor = self.note_panel
        if self._callout is None or self._editor_place is None:
            return None
        if not isinstance(editor, TextEditor):
            return None
        page, x, y = self._editor_place
        tip, color, width = self._callout
        order = notes.new_text_box(
            page,
            (x, y),
            editor.text or " " * 8,
            editor.font_name,
            editor.size,
            width=editor.width_chosen,
            bold=editor.bold,
            italic=editor.italic,
            tip=tip,
            line_color=color,
            line_width=width,
        )
        return _sketch_of(order, self._sizes[page].width)

    def _paint_shape(
        self, painter, page, kind, points, target, zoom, width, tone, opacity, filled
    ) -> None:
        """A shape (or a stroke) on the screen, as the PDF will have it."""
        if kind in drawing.PATH_SHAPES:
            self._paint_path(
                painter, page, kind, points, target, zoom, width, tone, opacity, filled
            )
            return
        if kind == INK or kind not in drawing.SHAPES:
            shown = [self._on_screen(page, point, target, zoom) for point in points]
            painter.drawPolyline(QPolygonF(shown))
            return
        start, end = points[0], points[-1]
        corners = drawing.shape_points(kind, start, end)
        shown = [self._on_screen(page, point, target, zoom) for point in corners]
        if filled and kind in drawing.FILLABLE:
            fill = QColor.fromRgbF(*drawing.fill_tone(tone.getRgbF()[:3]))
            fill.setAlphaF(max(0.05, min(1.0, opacity)))
            painter.save()
            # Like a highlighter: what is underneath still shows.
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            self._draw_outline(painter, kind, shown)
            painter.restore()
        self._draw_outline(painter, kind, shown)
        head = width * zoom
        if kind in (ARROW, drawing.DOUBLE_ARROW, drawing.ELBOW):
            painter.drawPolyline(QPolygonF(_arrow_head(shown[-2], shown[-1], head)))
        if kind == drawing.DOUBLE_ARROW:
            painter.drawPolyline(QPolygonF(_arrow_head(shown[1], shown[0], head)))

    def _paint_path(
        self, painter, page, kind, points, target, zoom, width, tone, opacity, filled
    ) -> None:
        """A shape of several corners, as the PDF will have it."""
        closed = kind in drawing.CLOSED_PATHS and len(points) >= 3
        outline = drawing.cloud_outline(points, width) if kind == drawing.CLOUD else points
        shown = QPolygonF([self._on_screen(page, point, target, zoom) for point in outline])
        if not closed:
            painter.drawPolyline(shown)
            return
        if filled:
            fill = QColor.fromRgbF(*drawing.fill_tone(tone.getRgbF()[:3]))
            fill.setAlphaF(max(0.05, min(1.0, opacity)))
            painter.save()
            # Like a highlighter: what is underneath still shows.
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawPolygon(shown, Qt.FillRule.WindingFill)
            painter.restore()
        painter.drawPolygon(shown)

    @staticmethod
    def _draw_outline(painter: QPainter, kind: str, shown: list[QPointF]) -> None:
        if kind == BOX:
            painter.drawRect(QRectF(shown[0], shown[2]).normalized())
        elif kind == OVAL:
            painter.drawEllipse(QRectF(shown[0], shown[2]).normalized())
        elif kind in (drawing.TRIANGLE, drawing.RHOMBUS):
            painter.drawPolygon(QPolygonF(shown))
        else:
            painter.drawPolyline(QPolygonF(shown))

    @staticmethod
    def _paint_pressed(painter: QPainter, shown, pressures, width: float, tone: QColor) -> None:
        """A stroke that is thicker where the pen pressed more, as it will be saved."""
        if len(shown) < 2:
            return
        spots = [(point.x(), point.y()) for point in shown]
        pieces, discs = drawing.pressed_shape(spots, drawing.half_widths(pressures, width))
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        for piece in pieces:
            path.addPolygon(QPolygonF([QPointF(x, y) for x, y in piece]))
            path.closeSubpath()
        for x, y, radius in discs:
            path.addEllipse(QPointF(x, y), radius, radius)
        painter.fillPath(path, tone)

    def _on_screen(self, page: int, point, target: QRect, zoom: float) -> QPointF:
        x, y = self._shown_point(page, point)
        return QPointF(target.left() + x * zoom, target.top() + y * zoom)

    def _paint_frame(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """A dashed frame around what is picked, with its handles."""
        if self._picked is None or self._picked[0] != page:
            return
        order = self._picked_order()
        if order is None:
            return
        width = self._sizes[page].width
        x0, y0, x1, y1 = arrange.bounds(order, width)
        frame = QRectF(
            self._on_screen(page, (x0, y0), target, zoom),
            self._on_screen(page, (x1, y1), target, zoom),
        ).normalized()
        scale = self._scale()
        accent = QColor(theme.colours().accent)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        margin = 3 * scale
        for color, style in (
            (QColor("white"), Qt.PenStyle.SolidLine),
            (accent, Qt.PenStyle.DashLine),
        ):
            painter.setPen(QPen(color, max(1.0, scale), style))
            painter.drawRect(frame.adjusted(-margin, -margin, margin, margin))
        half = HANDLE_SIZE * scale / 2
        painter.setPen(QPen(accent, max(1.0, 1.5 * scale)))
        painter.setBrush(QColor("white"))
        for grip in arrange.handles(order, width):
            centre = self._on_screen(page, grip, target, zoom)
            painter.drawRect(QRectF(centre.x() - half, centre.y() - half, 2 * half, 2 * half))
        if self._grab is None or not self._grab["moved"]:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            for _side, grip in self._middle_handles(order):
                centre = self._on_screen(page, grip, target, zoom)
                painter.drawEllipse(centre, half * 0.7, half * 0.7)
        painter.restore()

    def _middle_handles(self, order) -> list:
        """The sides of a shape that can get a new corner, and their middles:
        the ones long enough on the screen to be taken without a slip."""
        middles = arrange.side_middles(order)
        ends = [*order.points[1:], order.points[0]] if middles else []
        return [
            (side, middle)
            for side, (middle, end) in enumerate(zip(middles, ends, strict=False))
            if 2 * math.dist(middle, end) * self._zoom >= ROOM_FOR_MIDDLE
        ]

    def _sketch_style(self, tool: str):
        """Kind, colour, thickness and opacity of what a tool draws now."""
        if tool == DRAW:
            return INK, self.draw_color, self.draw_width, self.draw_opacity
        if tool == REDACT_TOOL:
            return drawing.BOX, REDACT_COLOR, 1.0, 0.6
        if tool == ZONE:
            kind = self._markup_tool
            return drawing.BOX, self._zone_color(kind), 1.0, 0.5
        if tool == SNAPSHOT_TOOL:
            return drawing.BOX, (0.15, 0.35, 0.85), 1.0, 1.0
        if tool == CALLOUT:
            return CALLOUT, self.shape_color, self.shape_width, 1.0
        return self.shape_kind, self.shape_color, self.shape_width, self.shape_opacity

    def _shown_point(self, page: int, point: tuple[float, float]) -> tuple[float, float]:
        """Where a point of the page is on the turned page (in points)."""
        x, y = point
        size = self._sizes[page]
        if self._rotation == 90:
            return (size.height - y, x)
        if self._rotation == 180:
            return (size.width - x, size.height - y)
        if self._rotation == 270:
            return (y, size.width - x)
        return (x, y)

    @staticmethod
    def _tint_paper(painter: QPainter, target: QRect) -> None:
        """Give the page the tone chosen for reading (sepia or night).

        Only what is seen on screen changes: the PDF and the printed pages stay
        as they are.
        """
        tone = theme.paper()
        if tone is theme.Paper.WHITE:
            return
        modes = QPainter.CompositionMode
        if tone is theme.Paper.SEPIA:
            steps = ((modes.CompositionMode_Multiply, theme.SEPIA_TONE),)
        else:
            steps = (
                (modes.CompositionMode_Difference, "#ffffff"),  # dark paper, light ink
                (modes.CompositionMode_Screen, theme.NIGHT_PAPER),
                (modes.CompositionMode_Multiply, theme.NIGHT_INK),
            )
        for mode, colour in steps:
            painter.setCompositionMode(mode)
            painter.fillRect(target, QColor(colour))
        painter.setCompositionMode(modes.CompositionMode_SourceOver)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.reader.setGeometry(self.viewport().rect())
        # With "fit to width" the pages change size with the window (for example
        # when a side panel opens): keep reading where we were.
        place = self._place()
        zoom = self._zoom
        self._layout()
        if abs(zoom - self._zoom) > 1e-6:
            self._return_to(place)
        self._scrolled()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._out_of_sight = False
        if self.service.asleep:
            self.wake()
        elif not event.spontaneous():
            self._request_pages()  # the pages forgotten while out of sight

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if not event.spontaneous():  # another tab in front, not the window minimised
            self._out_of_sight = True
            self.keep_only_shown()

    # ---- sleeping while out of sight ---------------------------------------

    def keep_only_shown(self) -> None:
        """Forget the drawn pages that are not on screen: a document out of sight
        keeps only the pictures it was showing, to show them again at once."""
        shown = set(self._visible_pages())
        for page in [page for page in self._cache if page not in shown]:
            self._cache_bytes -= self._cache.pop(page)[1].sizeInBytes()
        self._forget_tiles(keep_in_sight=True)

    @property
    def asleep(self) -> bool:
        return self.service.asleep

    def sleep(self) -> bool:
        """Stop the helper of a document out of sight, to free its memory (like
        the sleeping tabs of Edge). Nothing is lost: the document, its changes
        and its place stay, and it wakes up by itself when it is needed."""
        if self._document is None or self.isVisible() or self.saving:
            return False
        if not self.service.sleep():
            return False
        self.keep_only_shown()
        return True

    def wake(self) -> None:
        """Ask again for what the document needs; the first request starts a
        new helper, which opens the document with its changes."""
        if self._document is not None:
            self._helper_restarted()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            # Moved to a screen with another scale: lay out and draw again.
            self._layout()
            self._scrolled()

    # ---- selecting and copying text ---------------------------------------

    @property
    def has_selection(self) -> bool:
        return self._anchor is not None and self._anchor != self._focus

    def selection(self) -> tuple[tuple[int, int], tuple[int, int]] | None:
        """Where the selection starts and ends, each (page, caret), in reading order."""
        if not self.has_selection:
            return None
        return min(self._anchor, self._focus), max(self._anchor, self._focus)

    def select(self, start: tuple[int, int], stop: tuple[int, int]) -> None:
        """Select from one place to another, each (page, caret)."""
        had = self.has_selection
        self._anchor, self._focus = start, stop
        if had or self.has_selection:
            self.selection_changed.emit(self.has_selection)
        self.viewport().update()

    def select_all(self) -> None:
        if self.page_count:
            self.select((0, 0), (self.page_count - 1, END_OF_PAGE))

    def clear_selection(self) -> None:
        had = self.has_selection
        self._anchor = self._focus = None
        if had:
            self.selection_changed.emit(False)
            self.viewport().update()

    def copy_selection(self) -> None:
        """Put the selected text on the clipboard. ``text_copied`` tells when it is there."""
        chosen = self.selection()
        if chosen is None:
            self.text_copied.emit(0)
            return
        self._copy_id = self.service.copy_text(*chosen)

    def request_text(self, start: tuple[int, int], stop: tuple[int, int]) -> int:
        """Ask for the text between two places, each (page, caret), as it is
        copied (paragraphs on their own lines). It arrives in ``text_given``
        with the number returned; nothing goes to the clipboard."""
        request = self.service.copy_text(start, stop)
        self._text_requests.add(request)
        return request

    def request_whole_text(self) -> int | None:
        """The same for the whole document."""
        if not self.page_count:
            return None
        return self.request_text((0, 0), (self.page_count - 1, END_OF_PAGE))

    def request_page_text(self, page: int) -> int:
        """Ask for the whole text of a page (counting from 0); see ``request_text``."""
        return self.request_text((page, 0), (page, END_OF_PAGE))

    def request_selected_text(self) -> int | None:
        """Ask for the text selected (see ``request_text``). None: nothing selected."""
        chosen = self.selection()
        return None if chosen is None else self.request_text(*chosen)

    def _put_on_clipboard(self, copy_id: int, text: str) -> None:
        if copy_id in self._text_requests:
            self._text_requests.discard(copy_id)
            self.text_given.emit(copy_id, text)
            return
        if copy_id != self._copy_id:
            return  # an older request, or one of a document that is no longer open
        if text:
            QGuiApplication.clipboard().setText(text)
        self.text_copied.emit(len(text))

    # ---- the reading cursor -----------------------------------------------

    @property
    def reading_cursor(self) -> bool:
        """Whether the page is read with the keyboard (F7), as in Edge and Chrome."""
        return self.reader.wanted

    def set_reading_cursor(self, on: bool) -> None:
        """Turn the reading cursor on (it starts at the page in sight) or off."""
        if on == self.reading_cursor:
            return
        reading_now = self.reader.hasFocus()
        self.reader.wanted = on
        self.reader.setVisible(on)
        if not on:
            self._reading_caret = None
            if reading_now:
                self.setFocus()
            self.viewport().update()
            return
        self.reader.setGeometry(self.viewport().rect())
        if self._document is not None and self.page_count:
            page = max(0, self.current_page)
            self.reader.show_page(page, self.page_count, self._texts.get(page))
        if self.hasFocus():
            self.reader.setFocus()

    def _reader_moved(self, page: int, start: int, end: int) -> None:
        """The reading cursor moved: the page follows, and so does the selection."""
        self._reading_caret = (page, start if end == start else end)
        if start != end:
            self.select((page, start), (page, end))
        elif self.has_selection:
            self.clear_selection()
        text = self._texts.get(page)
        if text is not None and len(text) and 0 <= page < self.page_count:
            letter = min(self._reading_caret[1], len(text) - 1)
            rects = selection_rects(text, letter, letter + 1)
            if rects:
                shown = self._shown_rect(page, rects[0])
                self._bring_into_view(page, shown, shown)
        self.viewport().update()

    def _reader_page_changed(self, page: int) -> None:
        if not 0 <= page < self.page_count:
            return
        self._reading_caret = None
        if page not in self._visible_pages():
            self.scroll_to_page(page)

    def _paint_reading_caret(self, painter, page: int, target, zoom: float, scale) -> None:
        """A thin bar where the reading cursor is, like the caret of a text."""
        text = self._texts.get(page)
        if text is None or not len(text):
            return
        letter = self._reading_caret[1]
        after = letter >= len(text)  # after the last letter: on its right
        rects = selection_rects(text, min(letter, len(text) - 1), min(letter, len(text) - 1) + 1)
        if not rects:
            return
        x0, y0, x1, y1 = self._shown_rect(page, rects[0])
        x = (x1 if after else x0) * zoom + target.left()
        width = max(2.0, 2 * scale)
        bar = QRectF(x - width / 2, y0 * zoom + target.top(), width, (y1 - y0) * zoom)
        painter.fillRect(bar, READING_CARET_COLOR)

    def place_reader(self, position: QPoint) -> None:
        """A click with the reading cursor on: it goes where the click was."""
        caret = self._caret_at(position)
        if caret is None:
            return
        page, letter = caret
        if page != self.reader.page:
            self.reader.show_page(page, self.page_count, self._texts.get(page))
        selection = self.selection()
        self.reader.go_to_letter(letter)
        if selection is not None:  # what the mouse selected stays selected
            self.select(*selection)

    # ---- notes and text boxes ----------------------------------------------

    def _want_notes(self, page: int, again: bool = False) -> None:
        if not 0 <= page < self.page_count:
            return
        if again or (page not in self._notes and page not in self._asked_notes):
            self._asked_notes.add(page)
            self.service.want_notes(page)

    def _store_notes(self, page: int, found: object) -> None:
        if self._document is None:
            return
        self._asked_notes.discard(page)
        if self._pick_when_read is not None and self._pick_when_read[0] == page:
            name, self._pick_when_read = self._pick_when_read[1], None
            self._notes[page] = list(found)
            item = self._item(page, name)
            if item is not None:
                self.pick(item)
        QTimer.singleShot(0, self._place_picked_bar)  # what is picked may have changed
        self._notes[page] = list(found)
        self.notes_changed.emit(page)
        if not self._changing:
            self._latest.clear()  # what was read is how things are now
        if self._picked is not None and self._picked[0] == page:
            self.picked_changed.emit()  # it may have come, gone or changed
            self.viewport().update()

    def notes_of(self, page: int) -> list[PageNote]:
        """The notes and text boxes known of a page (asked for if not yet)."""
        self._want_notes(page)
        return list(self._notes.get(page, ()))

    def _store_links(self, page: int, found: object) -> None:
        if self._document is None:
            return
        had = self._own_links(page)
        self._page_links[page] = [link for link in found if isinstance(link, PageLink)]
        if had or self._own_links(page):
            self.viewport().update()
        links = [link for link in found if isinstance(link, DocLink)]
        if links or page in self._doc_links:
            self._doc_links[page] = links
            self.viewport().update()

    def doc_links_of(self, page: int) -> list[DocLink]:
        return list(self._doc_links.get(page, ()))

    def doc_link_under(self, position: QPoint) -> DocLink | None:
        """The link to another document under a place of the window."""
        point = self._point_on_page(position)
        if point is None or not self._annotations_shown:
            return None
        page, x, y = point
        for link in self._doc_links.get(page, ()):
            x0, y0, x1, y1 = link.rect
            if x0 <= x <= x1 and y0 <= y <= y1:
                return link
        return None

    def page_links_of(self, page: int) -> list[PageLink]:
        """The links of a page to webs, e-mails and pages of this document."""
        return list(self._page_links.get(page, ()))

    def _own_links(self, page: int) -> list[PageLink]:
        """The links to a web or a page made with this program, with a line."""
        return [link for link in self._page_links.get(page, ()) if link.name and link.line]

    def link_under(self, position: QPoint) -> DocLink | PageLink | None:
        """The link of any kind under a place of the window."""
        found = self.doc_link_under(position)
        point = self._point_on_page(position) if found is None else None
        if point is None:
            return found
        page, x, y = point
        for link in self._page_links.get(page, ()):
            x0, y0, x1, y1 = link.rect
            if x0 <= x <= x1 and y0 <= y <= y1:
                return link
        return None

    def follow_link(self, link: DocLink | PageLink) -> None:
        """A click on a link: a place of this document is shown here; the
        window opens the webs and the other documents."""
        if isinstance(link, DocLink):
            self.doc_link_clicked.emit(link)
        elif link.address:
            self.address_clicked.emit(link)
        else:
            self.remember_place()
            self._show_page_place(link.page, link.top)

    # ---- going back after a jump (task H.1) --------------------------------

    def _place_now(self) -> tuple[int, float]:
        """The page at the top of the window and how far down it (points)."""
        y = self._scroll_y() + 1  # a rounding never leaves it on the page before
        page = max(0, min(bisect.bisect_right(self._tops, y) - 1, self.page_count - 1))
        return page, (y - 1 - self._tops[page]) / self._render_zoom()

    def remember_place(self) -> None:
        """Called just before a jump, so that "Volver" comes back here."""
        if self._document is None or not self.page_count:
            return
        here = self._place_now()
        if not self._places_back or not _same_view(self._places_back[-1], here):
            self._places_back = [*self._places_back, here][-MAX_PLACES:]
        self._places_forward = []
        self.places_changed.emit()

    @property
    def can_go_back(self) -> bool:
        return bool(self._places_back)

    @property
    def can_go_forward(self) -> bool:
        return bool(self._places_forward)

    def go_back(self) -> bool:
        """Back to where the reader was before the last jump."""
        return self._travel(self._places_back, self._places_forward)

    def go_forward(self) -> bool:
        """Again to the place left by going back."""
        return self._travel(self._places_forward, self._places_back)

    def _travel(self, places: list, others: list) -> bool:
        if self._document is None or not self.page_count:
            return False
        here = self._place_now()
        while places:
            page, down = places.pop()
            page = min(page, self.page_count - 1)  # pages may have been taken away
            if _same_view((page, down), here):
                continue  # already there: the one before
            others.append(here)
            y = self._tops[page] + down * self._render_zoom()
            self.verticalScrollBar().setValue(self._to_units(y))
            self.places_changed.emit()
            return True
        self.places_changed.emit()
        return False

    def _forget_places(self) -> None:
        self._places_back, self._places_forward = [], []
        self._search_landed = None
        self.places_changed.emit()

    def selected_link_area(self) -> tuple[int, tuple] | None:
        """The words selected to be a link: their page and rectangles (on the
        page where the selection starts), or None."""
        chosen = self.selection()
        if chosen is None or self._document is None:
            return None
        page = chosen[0][0]
        rects = tuple(tuple(float(n) for n in rect) for rect in self._selection_rects(page))
        return (page, rects) if rects else None

    def selected_words(self) -> str:
        """The words selected, on the page where the selection starts (short)."""
        chosen = self.selection()
        if chosen is None:
            return ""
        (first, start), (last, stop) = chosen
        text = self._texts.get(first)
        if text is None:
            return ""
        words = " ".join(selected_text(text, start, stop if last == first else len(text)).split())
        return words if len(words) <= 60 else words[:57] + "…"

    def ask_link(self, note: PageNote | None = None) -> bool:
        """ "Enlazar a…" on the words selected (or on a note): the window asks where."""
        if note is not None:
            area, words = (note.page, (tuple(note.rect),)), note.text.split("\n")[0][:40]
        else:
            area, words = self.selected_link_area(), self.selected_words()
        if area is None:
            return False
        self.link_wanted.emit(area, words or self.tr("lo seleccionado"))
        return True

    def add_doc_link(
        self,
        file: str,
        target_page: int,
        target_top: float | None,
        area: tuple[int, tuple] | None = None,
        old: DocLink | PageLink | None = None,
    ) -> bool:
        """Link some words (``area``, or the ones selected) to a place of
        another document (``file`` as written in the link, relative), instead
        of the link ``old`` if there was."""
        area = area or self.selected_link_area()
        if area is None or self._document is None:
            return False
        page, rects = area
        order = doc_links.AddDocLink(page, rects, file, target_page, target_top, new_name())
        self.clear_selection()
        return self._do(link_orders.remove(page, old.parts, order) if old is not None else order)

    def add_page_link(
        self, target, area: tuple[int, tuple] | None = None, old: DocLink | PageLink | None = None
    ) -> bool:
        """Link some words (``area``, or the ones selected) to a web, an e-mail
        or a page (a ``LinkTarget``), instead of the link ``old`` if there was."""
        area = area or self.selected_link_area()
        if area is None or self._document is None:
            return False
        page, rects = area
        order = link_orders.AddPageLink(
            page, rects, new_name(), target.address, target.page, target.top, target.line
        )
        self.clear_selection()
        return self._do(link_orders.remove(page, old.parts, order) if old is not None else order)

    def remove_link(self, page: int, link: DocLink | PageLink) -> bool:
        """Take a link away from a page, whoever made it. Its words stay."""
        return bool(link.parts) and self._do(link_orders.remove(page, link.parts))

    def _link_menu(self, menu: QMenu, where: QPoint) -> None:
        """What the right button offers on a link."""
        link = self.link_under(where) if not self._markup_tool else None
        point = self._point_on_page(where)
        if link is None or point is None:
            return
        page = point[0]
        address = getattr(link, "address", "")
        if not getattr(link, "blocked", False):
            menu.addAction(self.tr("Abrir el enlace")).triggered.connect(
                lambda _checked=False: self.follow_link(link)
            )
        if address:
            menu.addAction(self.tr("Copiar la dirección")).triggered.connect(
                lambda _checked=False: QGuiApplication.clipboard().setText(
                    address.removeprefix("mailto:")
                )
            )
        if link.parts:
            menu.addAction(self.tr("Cambiar el enlace…")).triggered.connect(
                lambda _checked=False: self.link_change_wanted.emit(page, link)
            )
            menu.addAction(self.tr("Quitar el enlace")).triggered.connect(
                lambda _checked=False: self.remove_link(page, link)
            )
        menu.addSeparator()

    def _link_top(self, page: int) -> float:
        """Where the top of a page is for the height of a link (PDF points
        from the bottom); usually its height."""
        height = self._sizes[page].height
        if self._document is None:
            return height
        known = doc_links.page_top(self._document.path, page, self._document.password)
        return height if known is None else known

    def place_for_link(self) -> tuple[int, float | None]:
        """Where a link to this document leads if made now: the page at the
        top of the window and the height there (PDF points from the bottom)."""
        page, top = self._top_shown()
        if top > 0 or self._scroll_y() > self._tops[page]:
            top += self._to_pixels(PLACE_MARGIN) / self._render_zoom()  # as it is shown
        height = self._sizes[page].height
        return page, round(self._link_top(page) - min(max(0.0, top), height), 1)

    def go_to_link_place(self, page: int, top: float | None) -> None:
        """Show the place a link leads to (``top`` in PDF points from the bottom)."""
        if not self.page_count:
            return
        if not 0 <= page < self.page_count:
            page = max(0, min(page, self.page_count - 1))
        if top is None or self._rotation != 0:
            self.scroll_to_page(page)
            return
        height = self._sizes[page].height
        shown = max(0.0, min(height, self._link_top(page) - top))
        y = self._tops[page] + shown * self._render_zoom()
        self.verticalScrollBar().setValue(self._to_units(y - self._to_pixels(PLACE_MARGIN)))

    def change_link_file(self, old: str, new: str) -> bool:
        """Every link to ``old`` now goes to ``new`` (the other file moved)."""
        return old != new and self._do(doc_links.ChangeLinkFile(old, new, new_name()))

    # ---- filling a form ---------------------------------------------------------

    def _store_fields(self, page: int, found: object) -> None:
        if self._document is None:
            return
        fields = list(found)
        if not self._changing:
            self._filled.clear()  # what was read has everything
        # Read before the last changes: what was just written is not in it.
        fields = [
            self._with_value(field, self._filled[field.name])
            if field.name in self._filled
            else field
            for field in fields
        ]
        if fields or page in self._fields:
            self._fields[page] = fields
            self.viewport().update()
        if fields and not self._form_told:
            self._form_told = True
            self.form_found.emit()

    def _store_sign_places(self, page: int, found: object) -> None:
        if self._document is None or list(found) == self._sign_places.get(page, []):
            return
        self._sign_places[page] = list(found)
        self.viewport().update()

    def sign_place_under(self, position: QPoint) -> tuple[int, str, tuple] | None:
        """The place ready for a signature under a point of the window:
        (page, name, box), or None."""
        point = self._point_on_page(position)
        if point is None:
            return None
        page, x, y = point
        for name, box in self._sign_places.get(page, ()):
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                return page, name, box
        return None

    def _paint_sign_places(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """«Firmar aquí» in each place ready for a signature (only on the
        screen: the document does not have it)."""
        painter.save()
        for _name, place in self._sign_places.get(page, ()):
            x0, y0, x1, y1 = self._shown_rect(page, place)
            box = QRectF(x0 * zoom, y0 * zoom, (x1 - x0) * zoom, (y1 - y0) * zoom)
            box.translate(target.left(), target.top())
            painter.fillRect(box, FIELD_COLOR)
            words = self.tr("Firmar aquí")
            font = QFont(self.font())
            font.setPixelSize(max(1, round(min(11 * zoom, box.height() * 0.6))))
            wide = QFontMetricsF(font).horizontalAdvance(words)
            if wide > box.width() * 0.9:
                font.setPixelSize(max(1, int(font.pixelSize() * box.width() * 0.9 / wide)))
            if font.pixelSize() >= 6 * self._scale():
                painter.setFont(font)
                painter.setPen(PLACE_COLOR)
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, words)
        painter.restore()

    def fields_of(self, page: int) -> list[FormField]:
        """The fields of a form known on a page (asked for if not yet)."""
        self._want_notes(page)
        return list(self._fields.get(page, ()))

    @property
    def has_form(self) -> bool:
        return any(self._fields.values())

    def field_under(self, position: QPoint) -> FormField | None:
        point = self._point_on_page(position)
        if point is None:
            return None
        page, x, y = point
        for field in self._fields.get(page, ()):
            x0, y0, x1, y1 = field.rect
            if x0 <= x <= x1 and y0 <= y <= y1:
                return field
        return None

    def _field_value(self, field: FormField) -> str:
        """The value of the field now: for options, the one chosen of the group."""
        if field.kind != RADIO:
            known = next(
                (k for k in self._fields.get(field.page, ()) if k.xref == field.xref), None
            )
            return field.value if known is None else known.value
        for fields in self._fields.values():
            for other in fields:
                if other.name == field.name and other.checked:
                    return other.on
        return ""

    def fill(self, field: FormField, value: str) -> bool:
        """Give a field a value (a check box or an option: its "on" name, or "")."""
        if self._document is None or field.read_only or field.calculated:
            return False
        value = self._typed(field, value, quiet=self._drafting is not None)
        if value is None:
            return False
        before = self._field_value(field)
        if value == before:
            return False
        order = FillField(field.page, field.name, field.kind, before, value)
        if self._drafting is not None:
            self._drafting.append(order)
            return True
        self._show_filled(field, value)
        return self._do(order)

    def fill_many(self, wanted: list[tuple[FormField, str]]) -> int:
        """Fill several fields as one change (undone at once). How many changed."""
        fills, seen = [], set()
        wanted = [
            (field, form_calc.typed_value(field.format, value) or value)
            for field, value in wanted
            if not field.calculated
        ]
        for field, value in wanted:
            if field.read_only or field.name in seen or value == self._field_value(field):
                continue
            seen.add(field.name)
            fills.append(
                FillField(field.page, field.name, field.kind, self._field_value(field), value)
            )
        if not fills or self._document is None:
            return 0
        for field, value in wanted:
            if field.name in seen:
                self._show_filled(field, value)
        return len(fills) if self._do(FillFields(tuple(fills))) else 0

    def want_form_data(self) -> None:
        """Ask for every field of the form with what it has now: ``form_read``."""
        if self._document is None:
            self.form_read.emit([])
            return
        self.finish_writing()  # what is being written in a field counts
        self._form_data_id = self.service.ask_form_data()

    def _form_data_came(self, ask_id: int, found: object) -> None:
        if self._document is not None and ask_id == self._form_data_id:
            self.form_read.emit(found)

    def fill_all(self, order: FillFields) -> bool:
        """Do a change of many fields (the data of a file, emptying the form)."""
        self._end_field_editing()
        return self._do(order)

    def _typed(self, field: FormField, text: str, quiet: bool = False) -> str | None:
        """The value to keep for what was written in a field with a format
        (an amount, a date); None, saying why, when it is not one."""
        if field.kind != TEXT or field.format is None:
            return text
        value = form_calc.typed_value(field.format, text)
        if value is None and not quiet:
            if isinstance(field.format, form_calc.DateFormat):
                wanted = self.tr("una fecha, por ejemplo {example}")
            elif field.format.percent:
                wanted = self.tr("un porcentaje, por ejemplo {example}")
            else:
                wanted = self.tr("una cantidad, por ejemplo {example}")
            self.field_refused.emit(
                self.tr("En «{field}» va {wanted}. Se ha dejado como estaba.").format(
                    field=field.title, wanted=wanted.format(example=field.format.example())
                )
            )
        return value

    @staticmethod
    def _with_value(field: FormField, value: str) -> FormField:
        if field.kind in (CHECK, RADIO):
            value = field.on if value and value == field.on else ""
        return replace(field, value=value)

    def _show_filled(self, field: FormField, value: str) -> None:
        """Seen at once, before the engine answers (a second click must know it)."""
        self._filled[field.name] = value
        for page, fields in self._fields.items():
            self._fields[page] = [
                self._with_value(other, value) if other.name == field.name else other
                for other in fields
            ]
        self.viewport().update()

    def use_field(
        self, field: FormField, near: QPoint | None = None, clicked: QPoint | None = None
    ) -> bool:
        """What a click on a field does: write in it (where it was ``clicked``),
        tick it, or choose (the choices, ``near`` a point of the window)."""
        self._field_focus = field
        self.viewport().update()
        if field.read_only:
            self.field_refused.emit(self.tr("Este campo no se puede cambiar."))
            return False
        if field.calculated:
            self.field_refused.emit(
                self.tr("«{field}» se calcula solo con los demás campos.").format(field=field.title)
            )
            return False
        if field.kind == CHECK:
            return self.fill(field, "" if field.checked else field.on)
        if field.kind == RADIO:
            return self.fill(field, field.on)
        if field.kind == TEXT or (field.kind == COMBO and field.editable):
            self._open_field_editor(field, clicked)
            return True
        self._choose_in(field, near)
        return True

    def _choose_in(self, field: FormField, near: QPoint | None) -> None:
        """The choices of a list, under the field."""
        menu = QMenu(self)
        menu.setAccessibleName(field.title)
        taken = choices_in(field.value) if field.several else (field.value,)
        for choice in field.choices:
            action = menu.addAction(choice)
            action.setCheckable(True)
            action.setChecked(choice in taken)
            if field.several:
                action.triggered.connect(
                    lambda _checked=False, c=choice: self._choose_another(field, c, near)
                )
            else:
                action.triggered.connect(lambda _checked=False, c=choice: self.fill(field, c))
        if field.value and field.kind in (COMBO, LIST):
            menu.addSeparator()
            menu.addAction(self.tr("Dejar en blanco")).triggered.connect(
                lambda _checked=False: self.fill(field, "")
            )
        self.choice_menu = menu
        where = self._field_window_rect(field)
        menu.popup(self.viewport().mapToGlobal(where.bottomLeft() if near is None else near))

    def _choose_another(self, field: FormField, choice: str, near: QPoint | None) -> None:
        """A list where several can be taken: one more, or one less. The
        choices come back to go on with (Esc or a click outside ends it)."""
        taken = set(choices_in(self._field_value(field))) ^ {choice}
        value = "\n".join(name for name in field.choices if name in taken)
        if self.fill(field, value) and self.isVisible():
            self._choose_in(replace(field, value=value), near)

    def _field_window_rect(self, field: FormField) -> QRect:
        x0, y0, x1, y1 = self._shown_rect(field.page, field.rect)
        zoom = self._render_zoom()
        left = self._page_left(field.page) + x0 * zoom
        top = self._tops[field.page] - self._scroll_y() + y0 * zoom
        return QRect(
            self._to_units(left),
            self._to_units(top),
            max(8, self._to_units((x1 - x0) * zoom)),
            max(8, self._to_units((y1 - y0) * zoom)),
        )

    def _open_field_editor(self, field: FormField, clicked: QPoint | None = None) -> FieldEditor:
        self._end_field_editing()
        shown = form_calc.editing_text(field.format, self._field_value(field))
        editor = FieldEditor(replace(field, value=shown), self.viewport())
        self.field_editor = editor
        self._field_focus = field
        editor.finished.connect(lambda text, step: self._field_written(editor, text, step))
        editor.cancelled.connect(lambda: self._field_written(editor, None, 0))
        self._watch_writing(editor)
        self._draft_timer.start()
        self._place_field_editor()
        editor.start(None if clicked is None else clicked - editor.pos())
        return editor

    def _place_field_editor(self) -> None:
        editor = self.field_editor
        if editor is None:
            return
        field = editor.field
        if not 0 <= field.page < self.page_count:
            return
        where = self._field_window_rect(field)
        editor.put(where, max(0.01, self._zoom))

    def _field_written(self, editor: FieldEditor, text: str | None, step: int) -> None:
        if editor is not self.field_editor:
            return
        self.field_editor = None
        self.writing_changed.emit()
        self._draft_timer.stop()
        editor.hide()
        editor.deleteLater()
        kept = text is not None and self.fill(editor.field, text)
        if not kept:
            self._drop_draft()
        self.setFocus()
        if step:
            self.focus_field(step)

    def _end_field_editing(self) -> None:
        """Close the box being written in, keeping what was written."""
        editor = getattr(self, "field_editor", None)
        if editor is not None:
            editor.finish(0)
        self._field_focus = None

    def _fields_in_order(self) -> list[FormField]:
        return [field for page in sorted(self._fields) for field in self._fields[page]]

    def focus_field(self, step: int = 1) -> FormField | None:
        """Tab through a form: the keyboard goes to the next field (or the one
        before), which is shown; a box to write in opens at once."""
        fields = [
            field
            for field in self._fields_in_order()
            if not field.read_only and not field.calculated
        ]
        if not fields:
            return None
        here = self._field_focus
        keys = [(field.page, field.xref) for field in fields]
        if here is not None and (here.page, here.xref) in keys:
            index = (keys.index((here.page, here.xref)) + step) % len(fields)
        else:
            index = 0 if step >= 0 else len(fields) - 1
        field = fields[index]
        self._field_focus = field
        shown = self._shown_rect(field.page, field.rect)
        self._bring_into_view(field.page, shown, shown)
        if field.kind == TEXT or (field.kind == COMBO and field.editable):
            self._open_field_editor(field)
        else:
            self.setFocus()
        self.viewport().update()
        return field

    def _field_key(self, event) -> bool:
        """Keys while a field (not a box to write in) has the keyboard."""
        field = self._field_focus
        if field is None:
            return False
        key = event.key()
        if key == Qt.Key.Key_Tab:
            self.focus_field(+1)
        elif key == Qt.Key.Key_Backtab:
            self.focus_field(-1)
        elif key == Qt.Key.Key_Escape:
            self._field_focus = None
            self.viewport().update()
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) or (
            # The arrows open the list, as in any other one.
            key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and field.kind in (COMBO, LIST)
        ):
            current = next(
                (known for known in self._fields.get(field.page, ()) if known.xref == field.xref),
                field,
            )
            self.use_field(current)
        else:
            return False
        return True

    def event(self, event) -> bool:  # noqa: N802 (Qt naming)
        # Tab belongs to the form while one of its fields has the keyboard.
        if (
            event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
            and self._field_focus is not None
            and self._field_key(event)
        ):
            return True
        if (
            event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
            and self._markup_tool == FORM_TOOL
            and self.form_designer.key(event)
        ):
            return True  # Tab goes from field to field while making a form
        return super().event(event)

    def _paint_fields(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """A light tint over the boxes of a form, and a line around the one in use."""
        focus = self._field_focus
        painter.save()
        for field in self._fields.get(page, ()):
            x0, y0, x1, y1 = self._shown_rect(page, field.rect)
            box = QRectF(
                target.left() + x0 * zoom,
                target.top() + y0 * zoom,
                (x1 - x0) * zoom,
                (y1 - y0) * zoom,
            )
            if self.highlight_fields and not field.read_only and not field.calculated:
                painter.fillRect(box, FIELD_COLOR)
                if field.kind == COMBO and field.align != 2:
                    self._paint_list_arrow(painter, box)
            if focus is not None and (focus.page, focus.xref) == (page, field.xref):
                painter.setPen(QPen(FIELD_FOCUS_COLOR, max(1.0, 1.5 * self._scale())))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(box.adjusted(-1, -1, 1, 1))
        painter.restore()

    def _paint_list_arrow(self, painter: QPainter, box: QRectF) -> None:
        """A small arrow where a list opens (only on the screen)."""
        half = min(4.5 * self._scale(), box.height() * 0.25)
        if box.width() < box.height() * 2:
            return
        x, y = box.right() - half * 2.6, box.center().y()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(FIELD_FOCUS_COLOR, max(1.0, half * 0.4)))
        painter.drawPolyline(
            [
                QPointF(x - half, y - half / 2),
                QPointF(x, y + half / 2),
                QPointF(x + half, y - half / 2),
            ]
        )
        painter.restore()

    def note_under(self, position: QPoint) -> PageNote | None:
        """The note or text box under a place of the window."""
        point = self._point_on_page(position, reach=NOTE_REACH)
        if point is None or not self._annotations_shown:
            return None
        page, x, y = point
        found = self._notes.get(page, ())
        return notes.note_at(found, x, y) or next(
            (
                note
                for note in reversed(found)
                if note.kind == NOTE
                and note.rect[0] - NOTE_REACH <= x <= note.rect[2] + NOTE_REACH
                and note.rect[1] - NOTE_REACH <= y <= note.rect[3] + NOTE_REACH
            ),
            None,
        )

    def _point_on_page(
        self, position: QPoint, reach: float = 0.0
    ) -> tuple[int, float, float] | None:
        """Like ``_page_point``, but only when the place is on a page."""
        point = self._page_point(position)
        if point is None:
            return None
        page, x, y = point
        size = self._sizes[page]
        if -reach <= x <= size.width + reach and -reach <= y <= size.height + reach:
            return point
        return None

    def _do(self, order) -> bool:
        if self._document is None:
            return False
        if self._drafting is not None:  # only asked what it would be
            self._drafting.append(order)
            return True
        self.set_annotations_shown(True)  # what is put now must be seen
        order, shown = self._with_box_marks(order)
        number = self.service.apply(order)
        self._changing[number] = "do"
        # A drawing put or moved is painted on top until its page is drawn again.
        new = getattr(shown, "new", None)
        if new is not None:
            # A mark on the text is known by the name of each of its pieces.
            # (A text box has marks too, inside it: it goes by its own name.)
            pieces = new.marks if isinstance(new, AddMarkup) else ()
            names = [mark.name for mark in pieces] or [new.name]
            for name in names:
                self._latest[name] = new
        drawn = new or order
        page = getattr(drawn, "page", None)
        sketch = None
        if isinstance(page, int) and 0 <= page < self.page_count:
            sketch = _sketch_of(drawn, self._sizes[page].width)
        if sketch is not None:
            self._sent_sketches[number] = sketch
            self.viewport().update()
        return True

    def _with_box_marks(self, order):
        """When one's own text box is moved, changed or taken away, the marks
        of the page lying on its letters (made before they went inside the
        box, task R.3r) go with it. Returns the order to carry out and the
        one that changes the box (to paint it before its page is drawn)."""
        if isinstance(order, notes.Replace):
            old, new = order.old, order.new
        elif isinstance(order, notes.Remove):
            old, new = order.order, None
        else:
            return order, order
        if not isinstance(old, notes.AddTextBox) or not isinstance(new, notes.AddTextBox | None):
            return order, order
        if not 0 <= old.page < self.page_count:
            return order, order
        items = self._drawings.get(old.page, ())
        adopted, taken = notes.adopt_page_marks(old, self._sizes[old.page].width, items)
        if not taken:
            return order, order
        gone = tuple(notes.Remove(self._order_of(item)) for item in taken)
        if new is None:
            return Together((order, *gone)), order
        gained = [mark for mark in adopted.marks if mark not in old.marks]
        marks = new.marks
        for mark in notes.marks_after_edit(old.text, new.text, gained):
            marks = notes.with_mark(marks, mark.start, mark.end, mark.kind, mark.color)
        changed = notes.Replace(old, replace(new, marks=marks))
        return Together((changed, *gone)), changed

    def put_note(self, page: int, x: float, y: float, text: str) -> bool:
        """Stick a note on a page, its icon centred on that point."""
        if not text.strip() or not 0 <= page < self.page_count:
            return False
        size, half = self._sizes[page], notes.NOTE_SIZE / 2
        x = max(0.0, min(size.width - notes.NOTE_SIZE, x - half))
        y = max(0.0, min(size.height - notes.NOTE_SIZE, y - half))
        return self._do(notes.new_note(page, (x, y), text.strip(), self.note_color))

    def want_reading(self, page: int) -> None:
        """Ask for the picture of a page to read its text: ``reading_ready``."""
        if self._document is not None and 0 <= page < self.page_count:
            self.service.want_reading(page)

    def add_text_layer(self, recognised: list, replace: bool = False) -> bool:
        """Write the text read on some pages (``app.core.ocr.OcrPage``) as
        invisible text. One change: Deshacer takes all of it away.

        With ``replace`` the invisible text the pages had is taken away first
        (recognising them again); Deshacer brings it back.
        """
        layers = tuple(
            PageLayer.of(page) for page in recognised if 0 <= page.page < self.page_count
        )
        if not layers:
            return False
        return self._do(AddTextLayer(layers, replace))

    def insert_sheet(self, kind: str = sheets.DEFAULT_SHEET, after: int | None = None) -> bool:
        """Put a sheet to write on after a page (the one being read, if not
        said), the size of that page. Deshacer takes it away again."""
        if self._document is None or not self._sizes:
            return False
        page = self.current_page if after is None else after
        page = max(0, min(page, self.page_count - 1))
        size = self._sizes[page]
        return self._do(sheets.new_sheet(page + 1, kind, (size.width, size.height)))

    # ---- organising pages ----------------------------------------------

    def rotate_pages(self, pages, by: int) -> bool:
        """Turn those pages (counting from 0) ``by`` degrees, clockwise."""
        pages = [page for page in pages if 0 <= page < self.page_count]
        if self._document is None or not pages or by % 360 == 0:
            return False
        return self._do(page_orders.rotate_pages(pages, by))

    def move_pages(self, pages, to: int) -> bool:
        """Put those pages together before the page at ``to`` (``page_count``:
        at the end)."""
        pages = sorted({page for page in pages if 0 <= page < self.page_count})
        if self._document is None or not pages:
            return False
        to = max(0, min(to, self.page_count))
        if page_orders.moved_order(self.page_count, pages, to) == list(range(self.page_count)):
            return False  # they are there already
        return self._do(page_orders.move_pages(pages, to))

    def insert_pages(self, at: int, sources) -> bool:
        """Put the pages of other documents or pictures (see
        ``page_orders.insert_pages``) at place ``at``. Raises ``CommandError``
        if one cannot be read (``SourceNeedsPassword`` if it needs one)."""
        if self._document is None:
            return False
        at = max(0, min(at, self.page_count))
        return self._do(page_orders.insert_pages(at, sources))

    def duplicate_pages(self, pages) -> bool:
        """A copy of those pages right after the last of them."""
        pages = sorted({page for page in pages if 0 <= page < self.page_count})
        if self._document is None or not pages:
            return False
        return self._do(page_orders.duplicate_pages(pages))

    def paste_pages(self, at: int, kept: bytes, sizes) -> bool:
        """Put at ``at`` the pages copied (``pages_copied``), maybe from
        another document."""
        if self._document is None or not kept or not sizes:
            return False
        at = max(0, min(at, self.page_count))
        sizes = tuple((float(width), float(height)) for width, height in sizes)
        return self._do(page_orders.InsertPages(at, kept, sizes))

    def resize_pages(self, pages, size: tuple[float, float]) -> bool:
        """Pages to a paper ``size`` (points, upright), content scaled and
        centred (see ``app.core.page_size``). Deshacer puts them back."""
        pages = [page for page in pages if 0 <= page < self.page_count]
        if self._document is None or not pages:
            return False
        return self._do(page_size.resize_pages(pages, size))

    def split_pages(self, pages, by_fold: bool = True) -> bool:
        """Split pages with two on each one (a book scanned open). Deshacer
        puts them together again."""
        pages = tuple(sorted({page for page in pages if 0 <= page < self.page_count}))
        if self._document is None or not pages:
            return False
        return self._do(split_pages.SplitPages(pages, by_fold))

    def reorder_pages(self, order: list[int]) -> bool:
        """Every page to a new place: ``order`` has, for each place, the page
        that goes there. Deshacer puts them back."""
        if self._document is None or sorted(order) != list(range(self.page_count)):
            return False
        if list(order) == list(range(self.page_count)):
            return False  # they are there already
        return self._do(page_orders.reorder_pages(order))

    def replace_pages(self, first: int, last: int, sources) -> bool:
        """Swap pages ``first`` to ``last`` for those of ``sources`` (see
        ``page_orders.replace_pages``; never all the pages). Raises
        ``CommandError`` if a source cannot be read."""
        if self._document is None or not 0 <= first <= last < self.page_count:
            return False
        if last - first + 1 >= self.page_count:
            return False
        return self._do(page_orders.replace_pages(first, last, sources))

    def delete_pages(self, pages) -> bool:
        """Take those pages away (never all of them)."""
        pages = sorted({page for page in pages if 0 <= page < self.page_count})
        if self._document is None or not pages or len(pages) >= self.page_count:
            return False
        return self._do(page_orders.delete_pages(pages))

    def cover_areas(self, areas) -> bool:
        """Cover these boxes for real: ((page, (x0, y0, x1, y1)), …), in points
        of the page as seen. Deshacer brings them back until it is closed."""
        areas = [(page, box) for page, box in areas if 0 <= page < self.page_count]
        if self._document is None or not areas:
            return False
        return self._do(redaction.cover_areas(areas))

    def cover_selection(self) -> bool:
        """Cover the selected text for real. False if there is none (or its
        letters are not read yet)."""
        chosen = self.selection()
        if chosen is None:
            return False
        areas = []
        for page in range(chosen[0][0], chosen[1][0] + 1):
            if page not in self._texts:
                return False
            areas += [(page, tuple(box)) for box in self._selection_rects(page)]
        if not self.cover_areas(areas):
            return False
        self.clear_selection()
        return True

    def selected_place(self) -> tuple[int, tuple[float, float], str] | None:
        """Where the selected text starts: (page, a point of its first letter,
        what is selected of that page). None if nothing is selected."""
        chosen = self.selection()
        if chosen is None:
            return None
        (page, start), (last, stop) = chosen
        text = self._texts.get(page)
        if text is None:
            return None
        stop = min(stop, len(text)) if last == page else len(text)
        while start < stop and text.chars[start].isspace():
            start += 1
        boxes = selection_rects(text, start, min(start + 1, stop))
        if start >= stop or not boxes:
            return None
        x0, y0, x1, y1 = map(float, boxes[0])
        return page, ((x0 + x1) / 2, (y0 + y1) / 2), "".join(text.chars[start:stop])

    def selected_line(self) -> tuple[int, tuple, str] | None:
        """The text selected, if it is all in one line of one page (as
        «Corregir texto» needs it): (page, boxes as seen, text). None if not."""
        chosen = self.selection()
        if chosen is None:
            return None
        (first, start), (last, stop) = chosen
        text = self._texts.get(first)
        if first != last or text is None:
            return None
        stop = min(stop, len(text))
        while start < stop and text.chars[start].isspace():
            start += 1
        while stop > start and text.chars[stop - 1].isspace():
            stop -= 1
        if start >= stop or len({text.lines[at] for at in range(start, stop)}) != 1:
            return None
        if stop > text.page_end:
            return None  # a text box of one's own: it is changed by writing in it
        boxes = tuple(tuple(map(float, box)) for box in selection_rects(text, start, stop))
        return first, boxes, text.chars[start:stop]

    def correct_text(self, page: int, boxes, old: str, new: str) -> bool:
        """Write ``new`` in place of the original text ``old`` that lies in
        ``boxes`` of a page (one line). If it cannot be done, ``edit_failed``
        says why; when it is done, ``text_corrected``."""
        if self._document is None or not 0 <= page < self.page_count or not boxes:
            return False
        self.clear_selection()  # the letters of the page are different afterwards
        return self._do(text_edit.change_text(page, boxes, old, new))

    def replace_text(self, query: str, new: str, options, hit=None) -> bool:
        """Write ``new`` where ``query`` is found: everywhere, or only in
        ``hit``. ``text_corrected`` brings what was done."""
        if self._document is None or not query.strip():
            return False
        self.clear_selection()
        return self._do(replace_text.replace_text(query, new, options, hit))

    def put_text_box(
        self, page: int, x: float, y: float, text: str, width: float = 0.0, **look
    ) -> bool:
        """Write text on a page, starting at that point.

        It is written with the letter, size, colour and weight in use, unless
        ``look`` says otherwise (font, size, color, bold, italic). With ``width`` its
        lines are cut to fit in that many points. With ``tip`` it is a callout:
        framed, with an arrow to that point (line_color, line_width).
        """
        if not text.strip() or not 0 <= page < self.page_count:
            return False
        font = look.get("font", self.text_font)
        size = look.get("size", self.text_size)
        x, y = self._text_origin(page, x, y, size)
        order = notes.new_text_box(
            page,
            (x, y),
            text.strip(),
            font,
            size,
            look.get("color", self.text_color),
            width,
            look.get("bold", self.text_bold),
            look.get("italic", self.text_italic),
            look.get("tip"),
            look.get("line_color", self.shape_color),
            look.get("line_width", self.shape_width),
        )
        marks = look.get("marks", ())
        if marks:
            order = replace(order, marks=notes.tidy_marks(marks, len(order.text)))
        return self._do(arrange.raised(order, self._page_size(page)))

    def _text_origin(self, page: int, x: float, y: float, size: float) -> tuple[float, float]:
        """Where a text can start so that it begins inside its page."""
        sheet = self._sizes[page]
        x = max(0.0, min(sheet.width - notes.MIN_BOX_WIDTH, x))
        y = max(0.0, min(sheet.height - size * notes.LINE_HEIGHT, y))
        return x, y

    def change_note(self, note: PageNote, text: str, **look) -> bool:
        """Change what a note or a text box says.

        A text box can also change its look: font, size, color, bold, italic, width.
        One of another program becomes one of ours, in its place.
        """
        if not text.strip():
            return False
        if note.adoptable:
            adopted = note.adopted()
            new = replace(adopted, text=text.strip(), **look)
            if new == adopted:
                return False
            return self._do(notes.Replace(note.order(), new))
        if not note.ours or note.foreign is not None:
            return False
        old = self._order_of(note)
        if isinstance(old, notes.AddTextBox) and "marks" not in look:
            # Written in the panel, which does not show them: they follow their letters.
            look["marks"] = notes.marks_after_edit(old.text, text.strip(), old.marks)
        new = replace(old, text=text.strip(), **look)
        if isinstance(new, notes.AddTextBox):
            new = arrange.raised(new, self._page_size(note.page))
        if new == old:
            return False
        return self._do(notes.Replace(old, new))

    def remove_note(self, note: PageNote) -> bool:
        """Take a note or a text box away (one of another program too)."""
        return note.removable and self._do(notes.Remove(note.order()))

    def close_note_panel(self, keep: bool = False) -> None:
        """Close the panel where a note is being written, keeping the text or not."""
        panel = self.note_panel
        if panel is not None:
            if keep:
                panel.save()
            else:
                panel.cancel()

    def finish_writing(self, seconds: float = WRITING_WAIT_S) -> None:
        """Keep the text or note being written, before saving, closing or printing.

        Until the cursor leaves it, it is not a change yet: this makes it one
        and waits (a moment) for it to come back from the helper, so that
        ``modified`` already counts it. The same goes for any other change on
        its way: on a very heavy page the helper may take a while to answer
        (``unsaved`` counts the ones that are still on their way after that).
        """
        self.settle_path()  # a shape half drawn is put as it is
        if self.field_editor is not None:
            # A box of a form being written in: what it has is a change now.
            self.field_editor.finish(0)
        self.close_note_panel(keep=True)
        deadline = time.monotonic() + seconds
        while self._changing and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 20)
            time.sleep(0.002)

    def draft_order(self):
        """The change that what is being written would be if kept now, or None."""
        panel = self.note_panel
        if self.field_editor is not None and self._document is not None:
            self._drafting = []
            try:
                self.fill(self.field_editor.field, self.field_editor.text)
            finally:
                caught, self._drafting = self._drafting, None
            return caught[-1] if caught else None
        if panel is None or self._document is None:
            return None
        self._drafting = []
        try:
            if panel.text:
                panel.saved.emit(panel.text)  # the order is caught, not done
        finally:
            caught, self._drafting = self._drafting, None
        return caught[-1] if caught else None

    def write_draft(self) -> None:
        """Put what is being written in the journal, if it changed."""
        if self.journal is None:
            return
        order = self.draft_order()
        written = order.to_dict() if order is not None else None
        if written is not None:
            # A new note gets a new name each time it is asked for: that alone
            # is not a change of what is written.
            written.pop("name", None)
        if written != self._draft_written:
            self.journal.write_draft(order)
            self._draft_written = written

    def _drop_draft(self) -> None:
        self._draft_written = None
        if self.journal is not None:
            self.journal.clear_draft()

    def _panel_closed(self) -> None:
        self.note_panel = None
        self.writing_changed.emit()
        self._editor_place = None
        self._callout = None
        self._draft_timer.stop()
        if not self._changing:
            self._drop_draft()  # cancelled, or nothing to keep
        # (if it was kept, its draft goes once the change is in the journal)
        QTimer.singleShot(0, self._place_picked_bar)
        if self._hiding is not None:
            page, self._hiding = self._hiding[0], None
            self._mark_stale([page])  # drawn again with the text in its place
            self._request_pages()
        self.setFocus()

    def _hide_while_editing(self, page: int, name: str) -> None:
        self._hiding = (page, name)
        self._mark_stale([page])
        self._request_pages()

    def _editor_origin(self, origin: tuple[float, float]) -> tuple[float, float]:
        """Where the text being written starts now: it may have been moved."""
        if self._editor_place is None:
            return origin
        return self._editor_place[1], self._editor_place[2]

    def _editor_moved(self, dx: float, dy: float) -> None:
        """The text being written was dragged by its handle (points of the page)."""
        if self._editor_place is None:
            return
        page, x, y = self._editor_place
        size = self._sizes[page]
        x = max(0.0, min(size.width - notes.MIN_BOX_WIDTH, x + dx))
        y = max(0.0, min(size.height - 4.0, y + dy))
        self._editor_place = (page, x, y)
        self._place_editor()

    def start_callout(self, page: int, tip, at, near: QPoint) -> NotePanel | TextEditor | None:
        """Start writing a text with an arrow to ``tip``: with its first line
        centred on ``at`` or, without it, up and to the right of what it is
        about (or wherever there is room)."""
        if at is None:
            size = self._sizes[page]
            right = tip[0] + 150 <= size.width
            above = tip[1] - 60 >= 0
            at = (tip[0] + (85 if right else -85), tip[1] + (-45 if above else 45))
        x, y, _x1, _y1 = self._callout_box(page, at)
        return self.start_note(CALLOUT, page, x, y + 0.55 * self.text_size, near, tip)

    def start_note(
        self, kind: str, page: int, x: float, y: float, near: QPoint, tip=None
    ) -> NotePanel | TextEditor | None:
        """Start a new note or text at a point of a page (None: a datum was put).

        A note is written in a small panel. A text is written on the page
        itself, its first line at the height of the click. (With the pages
        turned, the text is written in the panel too.) ``tip`` is where the
        arrow of a callout points to.
        """
        self.close_note_panel(keep=True)
        if kind == TEXT_BOX and self.text_to_put:
            # A datum chosen to put: it goes there at once, the middle of its
            # line at the click; the tool is left.
            text, self.text_to_put = self.text_to_put, ""
            self.set_markup_tool("")
            self.put_text_box(page, x, y - 0.55 * self.text_size, text)
            return None
        line = {}
        if kind == CALLOUT:
            line = {"tip": tip, "line_color": self.shape_color, "line_width": self.shape_width}
        if kind in WRITING and self._rotation == 0:
            # The click is where the middle of the first line goes.
            x, y = self._text_origin(page, x, y - 0.55 * self.text_size, self.text_size)
            editor = TextEditor(
                font=self.text_font,
                size=self.text_size,
                color=self.text_color,
                bold=self.text_bold,
                italic=self.text_italic,
                parent=self.viewport(),
                typed_arrows=self.typed_arrows,
                mark_colors=self.markup_colors,
            )
            editor.saved.connect(
                lambda text: self.put_text_box(
                    page,
                    *self._editor_origin((x, y)),
                    text,
                    editor.width_chosen,
                    font=editor.font_name,
                    size=editor.size,
                    color=editor.color,
                    bold=editor.bold,
                    italic=editor.italic,
                    marks=editor.marks,
                    **line,
                )
            )
            if line:
                self._callout = (tip, self.shape_color, self.shape_width)
                editor.set_covering(True)  # a callout has white paper behind
            return self._show_editor(editor, page, x, y)
        panel = NotePanel(NOTE if kind == NOTE else TEXT_BOX, parent=self)
        if kind == NOTE:
            panel.saved.connect(lambda text: self.put_note(page, x, y, text))
        else:
            panel.show_text_style(self.text_font, self.text_size, self.text_color)
            panel.saved.connect(lambda text: self.put_text_box(page, x, y, text, **line))
        return self._show_panel(panel, near)

    def open_note(self, note: PageNote, near: QPoint | None = None) -> NotePanel | TextEditor:
        """Open a note or a text box that is on the page: read, change or remove it."""
        self.close_note_panel(keep=True)
        ours = note.ours and note.foreign is None
        if note.kind == TEXT_BOX and (ours or note.adoptable) and self._rotation == 0:
            # (one of ours may have just been moved or changed)
            now = self._order_of(note) if ours else note.adopted()
            editor = TextEditor(
                now.text,
                existing=True,
                font=now.font,
                size=now.size,
                color=now.color,
                bold=now.bold,
                italic=now.italic,
                width=now.width,
                parent=self.viewport(),
                typed_arrows=self.typed_arrows,
                marks=now.marks,
                mark_colors=self.markup_colors,
            )
            editor.saved.connect(
                lambda text: self.change_note(
                    note,
                    text,
                    font=editor.font_name,
                    size=editor.size,
                    color=editor.color,
                    bold=editor.bold,
                    italic=editor.italic,
                    width=editor.width_chosen,
                    origin=self._editor_origin(now.origin),
                    marks=editor.marks,
                )
            )
            editor.removed.connect(lambda: self.remove_note(note))
            self.pick(None)
            if now.tip is not None:
                self._callout = (now.tip, now.line_color, now.line_width)
            shown = self._show_editor(editor, now.page, *now.origin)
            self._hide_while_editing(note.page, note.name)
            return shown
        if note.thread:
            return self.open_conversation(note, near)
        panel = NotePanel(
            note.kind,
            note.text,
            existing=True,
            parent=self,
        )
        if note.kind == TEXT_BOX:
            panel.show_text_style(note.font, note.size, note.color)
        panel.saved.connect(lambda text: self.change_note(note, text))
        panel.removed.connect(lambda: self.remove_note(note))
        return self._show_panel(panel, near if near is not None else QPoint(40, 40))

    def open_conversation(self, item, near: QPoint | None = None) -> ConversationPanel:
        """What others have written in a note or on a mark, and their answers:
        read it, answer, correct it or take it away."""
        self.close_note_panel(keep=True)
        thread = item.thread
        is_note = item.kind == NOTE
        panel = ConversationPanel(
            thread,
            self.note_author,
            self.tr("Nota") if is_note else self.tr("Comentario"),
            self,
            self.tr("Borrar la nota") if is_note else self.tr("Borrar la anotación"),
        )

        def save(text: str) -> None:
            if panel.editing is not None:
                self._do(conversations.edited(item.page, panel.editing, text))
                return
            if self._drafting is None and panel.author != self.note_author:
                self.note_author = panel.author
                self.author_chosen.emit(panel.author)
            self._do(conversations.reply(item.page, thread, text, panel.author))

        panel.saved.connect(save)
        panel.removed.connect(lambda: self._do(notes.Remove(item.order())))
        panel.answer_removed.connect(
            lambda message: self._do(
                notes.Remove(conversations.answer_order(item.page, message, item.rect))
            )
        )
        return self._show_panel(panel, near if near is not None else QPoint(40, 40))

    def _show_panel(self, panel: NotePanel | ConversationPanel, near: QPoint) -> NotePanel:
        self.note_panel = panel
        self._watch_writing(panel)
        self._draft_timer.start()
        panel.closed.connect(self._panel_closed)
        panel.place_near(self.viewport().mapTo(self, near))
        panel.start()
        return panel

    def _show_editor(self, editor: TextEditor, page: int, x: float, y: float) -> TextEditor:
        self.note_panel = editor
        self._watch_writing(editor)
        self._draft_timer.start()
        self._editor_place = (page, x, y)
        editor.closed.connect(self._panel_closed)
        editor.style_chosen.connect(self.text_style_chosen)
        editor.moved.connect(self._editor_moved)
        if self._callout is not None:  # its frame and its arrow follow what is written
            editor.arranged.connect(self.viewport().update)
        self._place_editor()
        editor.start()
        return editor

    def _place_editor(self) -> None:
        """Keep the text being written on its place of the page (scroll, zoom)."""
        editor = self.note_panel
        if not isinstance(editor, TextEditor) or self._editor_place is None:
            return
        page, x, y = self._editor_place
        zoom = self._render_zoom()
        origin = QPoint(
            self._to_units(self._page_left(page) + x * zoom),
            self._to_units(self._tops[page] - self._scroll_y() + y * zoom),
        )
        editor.put(origin, self._zoom, self._sizes[page].width - x)

    def text_style_given(self, **changed) -> None:
        """The look of the text tool was changed: the text being written takes it."""
        if isinstance(self.note_panel, TextEditor):
            self.note_panel.give_style(**changed)

    # ---- drawing and erasing ------------------------------------------------

    def _store_drawings(self, page: int, found: object) -> None:
        if self._document is None:
            return
        self._drawings[page] = list(found)
        self._erased.pop(page, None)

    def drawings_of(self, page: int) -> list[PageDrawing]:
        """What is known to be drawn or marked on a page (asked for if not yet)."""
        self._want_notes(page)
        return list(self._drawings.get(page, ()))

    def measures_seen(self) -> bool:
        """Whether something is measured in the pages read until now."""
        return any(one.measure for drawings in self._drawings.values() for one in drawings)

    def _extend_sketch(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        page, tool, points = self._sketch
        _, x, y = self._page_point(position, page)
        if tool == SHAPE_TOOL and modifiers & Qt.KeyboardModifier.ShiftModifier:
            x, y = drawing.straightened(self.shape_kind, points[0], (x, y))
        size = self._sizes[page]
        point = (max(0.0, min(size.width, x)), max(0.0, min(size.height, y)))
        if tool == DRAW:
            if point != points[-1]:
                points.append(point)
                if self._sketch_pressures is not None:
                    # Lifting the pen tells no pressure: the last one stays.
                    now = self._pen_pressure
                    self._sketch_pressures.append(
                        self._sketch_pressures[-1] if now is None else now
                    )
        else:
            del points[1:]
            points.append(point)
        self.viewport().update()

    def _finish_sketch(self) -> None:
        page, tool, points = self._sketch
        self._sketch = None
        pressures, self._sketch_pressures = self._sketch_pressures, None
        if tool == ZONE:
            if len(points) < 2 or self._is_tap(page, points):
                self.pick(self.item_under(self._sketch_from))  # a click on a mark picks it
            else:
                self.mark_zone(self._markup_tool, page, points[0], points[1])
            self.viewport().update()
            return
        if tool == SNAPSHOT_TOOL:
            if len(points) == 2 and not self._is_tap(page, points):
                (x0, y0), (x1, y1) = points
                box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
                picture = self.area_picture(page, box)
                if picture is not None:
                    self.area_captured.emit(picture)
            self.viewport().update()
            return
        if tool == REDACT_TOOL:
            if len(points) == 2 and not self._is_tap(page, points):
                (x0, y0), (x1, y1) = points
                self.cover_areas([(page, (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))])
            self.viewport().update()
            return
        if tool != CALLOUT and self._is_tap(page, points):
            # A tap, not a stroke: on something already drawn or written, it
            # picks it (to move it, change it or take it away with Supr).
            item = self.item_under(self._sketch_from, marks=False)
            if item is not None:
                self.pick(item)
                self.viewport().update()
                return
        if tool == CALLOUT:
            at = None if self._is_tap(page, points) else points[-1]
            self.start_callout(page, points[0], at, self._sketch_from)
        elif tool == DRAW:
            self.draw_ink(page, [points], [pressures] if pressures else ())
        elif len(points) == 2:
            self.draw_shape(self.shape_kind, page, points[0], points[1])
        self.viewport().update()

    def _is_tap(self, page: int, points) -> bool:
        """Whether a stroke never went farther than a click goes."""
        first_x, first_y = points[0]
        reach = DRAG_START / self._zoom
        return all(math.hypot(x - first_x, y - first_y) <= reach for x, y in points)

    def draw_ink(self, page: int, strokes, pressures=()) -> bool:
        """Draw by hand on a page: each stroke, the points it goes through.

        ``pressures``, from a pen that feels it, has for each stroke how hard
        the pen pressed at each point (0 to 1): the stroke is thicker there.
        """
        strokes, pressures = list(strokes), list(pressures)
        with_pressure = (
            len(pressures) == len(strokes)
            and all(len(a) == len(b) for a, b in zip(strokes, pressures, strict=True))
            and all(drawing.felt(pressed) for pressed in pressures)
        )
        if with_pressure:
            both = [drawing.thinned_stroke(*pair) for pair in zip(strokes, pressures, strict=True)]
            both = [(stroke, pressed) for stroke, pressed in both if len(stroke) >= 2]
            strokes, pressures = [a for a, _ in both], [b for _, b in both]
        else:
            strokes = [drawing.thinned(stroke) for stroke in strokes]
            strokes, pressures = [stroke for stroke in strokes if len(stroke) >= 2], []
        if not strokes or not 0 <= page < self.page_count:
            return False
        return self._do(
            drawing.new_ink(
                page, strokes, self.draw_color, self.draw_width, self.draw_opacity, pressures
            )
        )

    @property
    def signed_by_hand(self) -> bool:
        """A signature or initials were put since it was opened (and are not
        undone), and saving it has not been asked about since."""
        return not self._signing_asked and any(map(pictures.puts_picture, self._undo))

    @property
    def breaks_signatures(self) -> bool:
        """Whether a change not saved yet touches what a signature with a
        certificate covers: margins, inserted sheets, recognised text, pages
        turned, moved or taken away (they change the pages) or bookmarks (the
        outline), done or taken back. Notes, marks, drawings, stamps and
        filled fields do not: saved at the end, they are allowed."""
        return self._breaking_change > self._saved_changes

    @signed_by_hand.setter
    def signed_by_hand(self, signed: bool) -> None:
        self._signing_asked = not signed

    def use_stamp(self, stamp: Stamp | None) -> None:
        """Take a mark or a stamp in hand (None: leave it): each click puts one."""
        self.stamp = stamp
        self.clear_selection()
        self.set_markup_tool(STAMP_TOOL if stamp is not None else "")

    def use_picture(
        self,
        png: bytes | None,
        description: str = "",
        width: float = 140.0,
        date: str = "",
        every_page: bool = False,
    ) -> None:
        """Take one's signature or initials in hand (None: leave it): the next
        click puts it, with ``date`` under it, all in one piece. With
        ``every_page`` it goes on every page, in the same place (see
        ``put_picture``)."""
        if png and date:
            png, description = with_date(png, date, width), f"{description}, {date}"
        self.picture_in_hand = (png, description, width) if png else None
        self.on_every_page = bool(png) and every_page
        self.clear_selection()
        self.set_markup_tool(SIGN_TOOL if png else "")

    def choose_certificate_place(self, choosing: bool = True, fields=None) -> None:
        """The next click on a page says where the signature with a
        certificate goes (``certificate_place``); Esc lets it go.

        ``fields``: the empty signature fields of the document, as
        ``(name, page, box as shown)``. They are shown, and a click inside one
        signs in it (``placed_field`` says which), as in Adobe Reader."""
        self.clear_selection()
        if choosing:
            self.placed_field = ""
            self.signature_fields = {}
            for name, page, box in fields or ():
                self.signature_fields.setdefault(page, []).append((name, tuple(box)))
        else:
            self.signature_fields = {}
        self.set_markup_tool(PLACE_TOOL if choosing else "")
        self.viewport().update()

    def _signature_field_at(self, page: int, x: float, y: float):
        """The empty signature field under a point of the page, or None."""
        for name, (x0, y0, x1, y1) in self.signature_fields.get(page, ()):
            if x0 <= x <= x1 and y0 <= y <= y1:
                return name, (x0, y0, x1, y1)
        return None

    def certificate_box(self, page: int, x: float, y: float) -> tuple[float, float, float, float]:
        """The box of a signature with a certificate centred at a point of the
        page as shown, kept inside the page."""
        size = self._sizes[page]
        width, height = min(BOX_SIZE[0], size.width), min(BOX_SIZE[1], size.height)
        x0 = max(0.0, min(size.width - width, x - width / 2))
        y0 = max(0.0, min(size.height - height, y - height / 2))
        return (x0, y0, x0 + width, y0 + height)

    def put_certificate_in_corner(self) -> bool:
        """Without a mouse (Intro): the signature goes in the first empty
        signature field of the document, if it has one; if not, at the bottom
        right of the page in view, like the corner chosen for several documents."""
        page = self.current_page
        if self._markup_tool != PLACE_TOOL or not 0 <= page < self.page_count:
            return False
        for number in sorted(self.signature_fields):
            _name, (x0, y0, x1, y1) = self.signature_fields[number][0]
            return self.put_certificate_place(number, (x0 + x1) / 2, (y0 + y1) / 2)
        size = self._sizes[page]
        box = corner_box(size.width, size.height, Placement(), page).rect
        return self.put_certificate_place(page, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2)

    def put_certificate_place(self, page: int, x: float, y: float) -> bool:
        """Say that the signature with a certificate goes here."""
        if self._markup_tool != PLACE_TOOL or not 0 <= page < self.page_count:
            return False
        field = self._signature_field_at(page, x, y)
        rect = field[1] if field is not None else self.certificate_box(page, x, y)
        self.choose_certificate_place(False)
        self.placed_field = field[0] if field is not None else ""
        self.certificate_place.emit(page, rect)
        return True

    def put_picture(self, page: int, x: float, y: float) -> bool:
        """The picture in hand, centred at a point of the page as shown (kept
        inside the page). One change."""
        if self.picture_in_hand is None or not 0 <= page < self.page_count:
            return False
        png, description, width = self.picture_in_hand
        size = self._sizes[page]
        rect = self._place_for(page, x, y, png, width)
        if rect is None:
            return False
        if self.on_every_page:
            order = pictures.AddPictures(
                png,
                tuple(
                    (number, _same_place(rect, size, other), new_name())
                    for number, other in enumerate(self._sizes)
                ),
                description,
            )
            if not self._do(order):
                return False
            self.signed_by_hand = True
            return True
        order = pictures.AddPicture(page, rect, png, new_name(), description)
        if not self._do(order):
            return False
        self.signed_by_hand = True
        return True

    def _place_for(self, page: int, x: float, y: float, png: bytes, width: float):
        """Where a picture ``width`` points wide goes, centred on a point of
        the page as shown but all of it inside the page; None if it is not one."""
        size = self._sizes[page]
        try:
            x0, y0, x1, y1 = pictures.fitted(png, x, y, min(width, size.width))
        except Exception:
            return None
        dx = max(-x0, min(size.width - x1, 0.0))
        dy = max(-y0, min(size.height - y1, 0.0))
        return (x0 + dx, y0 + dy, x1 + dx, y1 + dy)

    def _in_hand(self) -> tuple[object, bytes, float] | None:
        """What a click would put now: a key, its picture and its width."""
        if self._markup_tool == SIGN_TOOL and self.picture_in_hand is not None:
            png, _description, width = self.picture_in_hand
            return png, png, width
        stamp, size = self.stamp, self.stamp_size
        if self._markup_tool != STAMP_TOOL or stamp is None:
            return None
        key = (stamp, size)
        if self._ghost_look is not None and self._ghost_look[0] == key:
            return key, self._ghost_look[2], self._ghost_look[3]
        if stamp.kind == PICTURE:
            return key, stamp.picture, PICTURE_WIDTH * scale(size)
        if stamp.kind in (OWN, RECEIVED):
            made = own_picture(stamp) if stamp.kind == OWN else self.received_look()
            wide = pictures.size_of_picture(made[0])[0] / RECEIVED_ZOOM
            return key, made[0], wide * scale(size)
        return key, *quick_picture(stamp, size)

    def _show_ghost(self, position: QPoint | None) -> None:
        """What is in hand is seen under the mouse, where a click would put it."""
        point = self._point_on_page(position) if position is not None else None
        ghost = None
        if point is not None:
            try:
                held = self._in_hand()
            except Exception:  # only a help: the click still puts it
                held = None
            if held is not None:
                key, png, width = held
                if self._ghost_look is None or self._ghost_look[0] != key:
                    picture = QPixmap()
                    picture.loadFromData(png, "PNG")
                    self._ghost_look = (key, picture, png, width)
                rect = self._place_for(*point, png, width)
                ghost = (point[0], rect) if rect is not None else None
        if ghost != self._ghost:
            self._ghost = ghost
            self.viewport().update()

    def _paint_ghost(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        if self._ghost is None or self._ghost[0] != page or self._ghost_look is None:
            return
        x0, y0, x1, y1 = self._shown_rect(page, self._ghost[1])
        box = QRectF(x0 * zoom, y0 * zoom, (x1 - x0) * zoom, (y1 - y0) * zoom)
        picture = self._ghost_look[1]
        painter.save()
        painter.setOpacity(0.55)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        box.translate(target.left(), target.top())
        painter.drawPixmap(box, picture, QRectF(picture.rect()))
        painter.restore()

    def put_stamp(self, stamp: Stamp, page: int, x: float, y: float) -> bool:
        """A mark or a stamp centred at a point of the page as shown."""
        if not 0 <= page < self.page_count or self._document is None:
            return False
        size = self.stamp_size
        if stamp.kind in MARKS:
            return self._do(mark_order(stamp.kind, page, x, y, size))
        if stamp.kind == PICTURE and stamp.picture:
            return self._put_stamp_picture(
                page, x, y, stamp.picture, PICTURE_WIDTH * scale(size), stamp.words
            )
        if stamp.kind == RECEIVED and self.received_maker is not None:
            made = self.received_maker()
            self._ghost_look = None  # the next one has another number
            if not made:
                return False
            return self._put_words_picture(page, x, y, *made)
        if stamp.kind == OWN and stamp.words:
            return self._put_words_picture(page, x, y, *own_picture(stamp))
        text = stamp.text()
        if not text:
            return False
        look = text_look(stamp, size)
        # The middle of its line at the click, and all of it inside the page.
        width = stamp_width(text, size, look["bold"])
        start = max(0.0, min(self._sizes[page].width - width - 2.0, x - width / 2))
        return self.put_text_box(page, start, y - 0.55 * size, text, **look)

    def put_image(self, picture: bytes, at: QPoint | None = None, step: int = 0) -> bool:
        """Any picture («Poner imagen»), centred on a place of the window or,
        without one, in the middle of what is seen of the page. It stays
        picked, to move it or change its size at once. ``step``: how many
        were put there before it, not to cover them."""
        if self._document is None or not self.page_count:
            return False
        middle = self.viewport().rect().center()
        point = (self._point_on_page(at) if at is not None else None) or self._page_point(middle)
        if point is None:
            return False
        page, x, y = point
        size = self._sizes[page]
        try:
            width = pictures.first_size(picture, (size.width, size.height))
            away = step * arrange.PASTE_STEP
            x0, y0, x1, y1 = pictures.fitted(picture, x + away, y + away, width)
        except Exception:
            return False
        dx = max(-x0, min(size.width - x1, 0.0))
        dy = max(-y0, min(size.height - y1, 0.0))
        self.set_markup_tool("")
        self.clear_selection()
        return self._put_copy(
            pictures.AddPicture(
                page,
                (x0 + dx, y0 + dy, x1 + dx, y1 + dy),
                picture,
                new_name(),
                self.tr("Imagen"),
                signs=False,
                image=True,
            )
        )

    def _put_words_picture(self, page: int, x: float, y: float, png: bytes, words: str) -> bool:
        """A rubber stamp with words, at the size chosen for the stamps."""
        try:
            natural = pictures.size_of_picture(png)[0] / RECEIVED_ZOOM
        except Exception:
            return False
        width = natural * scale(self.stamp_size)
        return self._put_stamp_picture(page, x, y, png, width, words)

    def _put_stamp_picture(
        self, page: int, x: float, y: float, png: bytes, width: float, words: str
    ) -> bool:
        """A stamp made of a picture centred at a point of the page as shown,
        all of it inside the page. It is a stamp, not a signature."""
        rect = self._place_for(page, x, y, png, width)
        if rect is None:
            return False
        return self._do(pictures.AddPicture(page, rect, png, new_name(), words, signs=False))

    def draw_shape(self, kind: str, page: int, start, end) -> bool:
        """Put a line, an arrow, a box or an oval. False if it is too small."""
        if not 0 <= page < self.page_count:
            return False
        order = drawing.new_shape(
            kind,
            page,
            start,
            end,
            self.shape_color,
            self.shape_width,
            self.shape_opacity,
            self.shape_fill,
            self.shape_dashed,
        )
        return self._put_shape(order)

    def path_kind(self) -> str:
        """The shape the tool in hand draws corner by corner, or ""."""
        if self._markup_tool == SHAPE_TOOL and self.shape_kind in drawing.PATH_SHAPES:
            return self.shape_kind
        if self._markup_tool == MEASURE_TOOL:
            return self.measure_tool.kind_now
        return ""

    def path_is_whole(self, kind: str, corners: int) -> bool:
        """Whether a shape with so many corners cannot have more."""
        return kind == drawing.DISTANCE and corners >= 2

    def settle_path(self) -> None:
        """What is half drawn is put as it is, or dropped if it would need to
        ask something first (a measure with no scale yet)."""
        measuring = self.path_tool.kind in drawing.MEASURES
        if measuring and not self.measure_tool.can_finish():
            self.path_tool.cancel()
        else:
            self.path_tool.finish()

    def item_to_pick(self, position: QPoint):
        """What a click picks, instead of starting to draw there. Measuring,
        only the number of a measure: a new one may start on the line, or
        inside the area, of another."""
        if self._markup_tool == MEASURE_TOOL:
            return self.measure_tool.number_under(position)
        return self.item_under(position, marks=False)

    # What the tools that live in their own file need of a page.

    def page_size_of(self, page: int) -> tuple[float, float]:
        return self._page_size(page)

    def point_under(self, position: QPoint) -> tuple[int, float, float] | None:
        """The page and the point of it under a place of the window."""
        return self._point_on_page(position)

    def drawn_on(self, page: int) -> list[PageDrawing]:
        """What is known now to be drawn on a page, if it is seen."""
        return self._drawings.get(page, []) if self._annotations_shown else []

    def read_page_again(self, page: int) -> None:
        self._want_notes(page, again=True)

    def do(self, order) -> bool:
        """Carry an order out."""
        return self._do(order)

    def zoom_of_points(self) -> float:
        """Screen units each point of the page takes now."""
        return self._zoom

    def choose_shape(self, kind: str) -> None:
        """What the shapes tool draws from now on."""
        if kind != self.shape_kind:
            self.settle_path()  # the one half drawn is put as it is
            self.shape_kind = kind

    def draw_path(self, kind: str, page: int, points) -> bool:
        """Put a line of several stretches, a polygon or a cloud through some
        corners. False if they are too few or too near."""
        if not 0 <= page < self.page_count:
            return False
        if kind in drawing.MEASURES:
            return self.measure_tool.put(kind, page, points)
        order = drawing.new_path(
            kind,
            page,
            points,
            self.shape_color,
            self.shape_width,
            self.shape_opacity,
            self.shape_fill,
            self.shape_dashed,
        )
        return self._put_shape(order)

    def _put_shape(self, order) -> bool:
        if order is None or not self._do(order):
            return False
        page = order.page
        if self._markup_tool == SHAPE_TOOL:
            # It stays picked: its handles adjust it at once, Supr takes it away.
            self._picked = (page, order.name)
            self.picked_changed.emit()
        return True

    def erase_at(self, position: QPoint) -> bool:
        """Take away what is under a place of the window: a drawing, a shape,
        a mark on the text, a note or a text box, made here or by another
        program (Deshacer puts it back as it was)."""
        point = self._point_on_page(position)
        if point is None or self._document is None or not self._annotations_shown:
            return False  # what is not seen is not erased
        page, x, y = point
        gone = self._erased.setdefault(page, set())
        note = self.note_under(position)
        if note is not None and note.removable and note.name not in gone:
            gone.add(note.name)
            return self._do(notes.Remove(note.order()))
        reach = ERASER_REACH / self._zoom
        for item in reversed(self._drawings.get(page, ())):
            if item.removable and item.name not in gone and item.touches(x, y, reach):
                gone.add(item.name)
                return self._do(notes.Remove(item.order()))
        return False

    # ---- the pictures of the document itself («Editar imágenes») -------------

    def _want_images(self, page: int) -> None:
        if page not in self._images and page not in self._asked_images:
            self._asked_images.add(page)
            self.service.ask_page_images(page)

    def _images_came(self, _ask_id: int, found: object) -> None:
        if self._document is None or not isinstance(found, tuple):
            return
        page, images = found
        if page not in self._asked_images:
            return  # asked before a change: it is asked again
        self._asked_images.discard(page)
        self._images[page] = list(images)
        picked = self._image_picked
        if picked is not None and picked[0] == page and picked[1] >= len(images):
            self.pick_image(None)
        self.viewport().update()

    def page_images_of(self, page: int) -> list | None:
        """The pictures a page draws, if they are known (None: asked)."""
        images = self._images.get(page)
        if images is None:
            self._want_images(page)
        return images

    def image_to_take(self, position: QPoint):
        """The picture under the right button, as (page, PageImage), or None.
        Which ones the page has may have to be asked: it waits a moment."""
        point = self._point_on_page(position)
        if point is None:
            return None
        limit = time.monotonic() + IMAGES_WAIT
        while self.page_images_of(point[0]) is None and time.monotonic() < limit:
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 20)
            time.sleep(0.005)
        found = self._image_under(position)
        return (
            found if found is not None and min(found[1].pixels) >= extract_images.SMALLEST else None
        )

    def take_image(self, found, copy: bool) -> None:
        """Ask for a picture as a file, to copy it or to save it."""
        page, image = found
        self._picture_asked = (self.service.ask_picture(page, image.xref, image.box), copy)

    def _picture_arrived(self, ask_id: int, picture: object) -> None:
        if self._picture_asked is not None and self._picture_asked[0] == ask_id:
            copy, self._picture_asked = self._picture_asked[1], None
            self.picture_came.emit(copy, picture)

    def picked_image(self):
        """The picture picked with «Editar imágenes»: (page, PageImage), or None."""
        if self._image_picked is None:
            return None
        page, index = self._image_picked
        images = self._images.get(page) or ()
        return (page, images[index]) if index < len(images) else None

    def pick_image(self, found) -> None:
        """Pick a picture ((page, PageImage)), or none."""
        chosen = (found[0], found[1].index) if found is not None else None
        if chosen != self._image_picked:
            self._image_picked = chosen
            self.image_picked_changed.emit()
            self.viewport().update()

    def _image_under(self, position: QPoint):
        """The picture of the document under a place of the window (the one
        drawn last, on top), as (page, PageImage)."""
        point = self._point_on_page(position)
        if point is None:
            return None
        page, x, y = point
        images = self.page_images_of(page) or ()
        for image in reversed(images):
            x0, y0, x1, y1 = image.box
            if x0 <= x <= x1 and y0 <= y <= y1:
                return page, image
        return None

    @staticmethod
    def _corners(box) -> list[tuple[float, float]]:
        x0, y0, x1, y1 = box
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    def _image_corner_under(self, position: QPoint) -> int | None:
        found = self.picked_image()
        if found is None:
            return None
        page, image = found
        _, x, y = self._page_point(position, page)
        reach = HANDLE_REACH / self._zoom
        for index, (cx, cy) in enumerate(self._corners(image.box)):
            if abs(x - cx) <= reach and abs(y - cy) <= reach:
                return index
        return None

    def _image_cursor(self, position: QPoint):
        corner = self._image_corner_under(position)
        if corner is not None:
            falling = (corner in (0, 2)) != (self._rotation in (90, 270))
            return Qt.CursorShape.SizeFDiagCursor if falling else Qt.CursorShape.SizeBDiagCursor
        if self._image_under(position) is not None:
            return Qt.CursorShape.SizeAllCursor
        return Qt.CursorShape.ArrowCursor

    def _press_image(self, position: QPoint) -> None:
        self.clear_selection()
        corner = self._image_corner_under(position)
        found = self.picked_image() if corner is not None else self._image_under(position)
        if found is None:
            self.pick_image(None)
            point = self._point_on_page(position)
            if point is not None and self._images.get(point[0]) == []:
                self.no_image_here.emit()
            return
        self.pick_image(found)
        page, image = found
        _, x, y = self._page_point(position, page)
        self._image_grab = {
            "page": page,
            "image": image,
            "corner": corner,
            "from": (x, y),
            "box": image.box,
            "moved": False,
        }

    def _drag_image(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        grab = self._image_grab
        page, image = grab["page"], grab["image"]
        _, x, y = self._page_point(position, page)
        from_x, from_y = grab["from"]
        if not grab["moved"]:
            if math.hypot(x - from_x, y - from_y) * self._zoom < DRAG_START:
                return
            grab["moved"] = True
        # Never past the edge of the page (R.6), as the notes and shapes.
        size = self._page_size(page)
        if grab["corner"] is None:
            grab["box"] = page_images.moved_box(image.box, x - from_x, y - from_y, size)
        else:
            corners = self._corners(image.box)
            grab["box"] = page_images.resized_box(
                image.box,
                corners[(grab["corner"] + 2) % 4],
                (x, y),
                size,
                # Not deformed, as in Word: Mayús lets it stretch.
                keep_shape=not modifiers & Qt.KeyboardModifier.ShiftModifier,
            )
        self.viewport().update()

    def _end_image_grab(self) -> None:
        grab, self._image_grab = self._image_grab, None
        if grab["moved"]:
            self.move_picked_image(grab["box"])
        self.viewport().update()

    def move_picked_image(self, box) -> bool:
        """Put the picked picture in ``box`` (as seen on its page)."""
        found = self.picked_image()
        if found is None:
            return False
        page, image = found
        order = page_images.move_image(image, page, box)
        return order is not None and self._do(order)

    def remove_picked_image(self) -> bool:
        """Take the picked picture away from its page (Deshacer brings it back)."""
        found = self.picked_image()
        if found is None:
            return False
        page, image = found
        self.pick_image(None)
        return self._do(page_images.remove_image(image, page))

    def swap_picked_image(self, picture: bytes) -> bool:
        """Draw ``picture`` (a file's bytes) where the picked one is, upright
        and keeping its proportions."""
        found = self.picked_image()
        if found is None or not picture:
            return False
        page, image = found
        return self._do(page_images.swap_image(image, page, picture))

    def _image_key(self, event) -> bool:
        key = event.key()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_picked_image()
            return True
        if key == Qt.Key.Key_Escape:
            self._image_grab = None
            self.pick_image(None)
            return True
        step = BIG_NUDGE if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else NUDGE
        seen = {
            Qt.Key.Key_Left: (-step, 0.0),
            Qt.Key.Key_Right: (step, 0.0),
            Qt.Key.Key_Up: (0.0, -step),
            Qt.Key.Key_Down: (0.0, step),
        }
        if key not in seen:
            return False
        turn = {0: lambda x, y: (x, y), 90: lambda x, y: (y, -x)}
        turn |= {180: lambda x, y: (-x, -y), 270: lambda x, y: (-y, x)}
        dx, dy = turn[self._rotation](*seen[key])
        x0, y0, x1, y1 = self.picked_image()[1].box
        self.move_picked_image((x0 + dx, y0 + dy, x1 + dx, y1 + dy))
        return True

    def _paint_images(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """With «Editar imágenes»: a thin frame round each picture of the
        page, and the picked one (or the one being dragged) with its corners."""
        images = self.page_images_of(page)
        if not images:
            return
        scale = self._scale()
        accent = QColor(theme.colours().accent)
        picked = self.picked_image()
        grab = self._image_grab
        painter.save()
        painter.setClipRect(target)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        def frame(box) -> QRectF:
            x0, y0, x1, y1 = box
            return QRectF(
                self._on_screen(page, (x0, y0), target, zoom),
                self._on_screen(page, (x1, y1), target, zoom),
            ).normalized()

        faint = QColor(accent)
        faint.setAlpha(140)
        painter.setPen(QPen(faint, max(1.0, scale), Qt.PenStyle.DashLine))
        for image in images:
            painter.drawRect(frame(image.box))
        if picked is not None and picked[0] == page:
            box = grab["box"] if grab is not None and grab["moved"] else picked[1].box
            shown = frame(box)
            painter.setPen(QPen(accent, max(1.0, 2 * scale)))
            if grab is not None and grab["moved"]:
                fill = QColor(accent)
                fill.setAlpha(40)
                painter.setBrush(fill)
            painter.drawRect(shown)
            half = HANDLE_SIZE * scale / 2
            painter.setPen(QPen(accent, max(1.0, 1.5 * scale)))
            painter.setBrush(QColor("white"))
            for corner in self._corners(box):
                centre = self._on_screen(page, corner, target, zoom)
                painter.drawRect(QRectF(centre.x() - half, centre.y() - half, 2 * half, 2 * half))
        painter.restore()

    # ---- picking, moving, resizing and copying -------------------------------

    def _item(self, page: int, name: str):
        for item in (*self._notes.get(page, ()), *self._drawings.get(page, ())):
            if item.name == name:
                return item
        return None

    def picked_item(self):
        """The annotation that is picked (a ``PageNote`` or a ``PageDrawing``), or None."""
        return self._item(*self._picked) if self._picked is not None else None

    def _picked_order(self):
        """The order of what is picked, where the pointer is taking it."""
        if self._grab is not None and self._grab["change"] is not None:
            return self._grab["change"].new
        item = self.picked_item()
        return self._order_of(item) if item is not None else None

    def _order_of(self, item):
        """The order that puts an annotation where it is now (it may have just
        been moved, and its page not read again yet)."""
        return self._latest.get(item.name) or item.order()

    def pick(self, item) -> None:
        """Pick an annotation (or none), to move, copy or remove it. One made
        by another program can only be removed."""
        chosen = (item.page, item.name) if item is not None and item.removable else None
        if chosen != self._picked:
            self._picked = chosen
            self.picked_changed.emit()
            self.viewport().update()

    def item_under(self, position: QPoint, marks: bool = True):
        """The annotation that is under a place of the window (made here, or
        by another program).

        With ``marks`` false, the marks on the text do not count (a press on
        them starts selecting text).
        """
        note = self.note_under(position)
        if note is not None and note.removable:
            return note
        point = self._point_on_page(position, reach=NOTE_REACH)
        if point is None or not self._annotations_shown:
            return None
        page, x, y = point
        reach = PICK_REACH / self._zoom
        for item in reversed(self._drawings.get(page, ())):
            if not item.removable or (item.kind in MARKUP_KINDS and not marks):
                continue
            if item.touches(x, y, reach):
                return item
        return None

    def _handle_under(self, position: QPoint) -> int | None:
        """The handle of what is picked that is under a place of the window."""
        item = self.picked_item()
        if item is None:
            return None
        _, x, y = self._page_point(position, item.page)
        reach = HANDLE_REACH / self._zoom
        grips = arrange.handles(self._order_of(item), self._sizes[item.page].width)
        near = [
            (math.hypot(x - gx, y - gy), index)
            for index, (gx, gy) in enumerate(grips)
            if abs(x - gx) <= reach and abs(y - gy) <= reach
        ]
        if not near:
            near = [
                (math.hypot(x - gx, y - gy), NEW_CORNER + side)
                for side, (gx, gy) in self._middle_handles(self._order_of(item))
                if abs(x - gx) <= reach and abs(y - gy) <= reach
            ]
        return min(near)[1] if near else None

    def _page_size(self, page: int) -> tuple[float, float]:
        size = self._sizes[page]
        return (size.width, size.height)

    def _start_grab(self, item, handle: int | None, position: QPoint) -> None:
        self.clear_selection()
        self.pick(item)
        _, x, y = self._page_point(position, item.page)
        self._grab = {
            "item": item,
            "order": self._order_of(item),
            "handle": handle,
            "from": (x, y),
            "moved": False,
            "change": None,
        }

    def _drag_grab(self, position: QPoint) -> None:
        grab = self._grab
        item = grab["item"]
        _, x, y = self._page_point(position, item.page)
        from_x, from_y = grab["from"]
        if not grab["moved"]:
            if math.hypot(x - from_x, y - from_y) * self._zoom < DRAG_START:
                return
            grab["moved"] = True
            self.picked_bar.hide()  # back once it is let go
        size = self._page_size(item.page)
        if grab["handle"] is not None and item.kind in drawing.MEASURES:
            # The corners of a measure go to the lines of the plan too.
            stuck = self.measure_tool.snapped(item.page, (x, y), item.name)
            x, y = stuck[0] if stuck is not None else (x, y)
        if grab["handle"] is None:
            change = arrange.moved(grab["order"], x - from_x, y - from_y, size)
        elif grab["handle"] >= NEW_CORNER:
            change = arrange.with_corner(grab["order"], grab["handle"] - NEW_CORNER, (x, y), size)
        else:
            change = arrange.resized(grab["order"], grab["handle"], (x, y), size)
        grab["change"] = change
        self.viewport().update()

    def _end_grab(self, position: QPoint) -> None:
        grab, self._grab = self._grab, None
        if grab["change"] is not None:
            self._do(grab["change"])
        elif not grab["moved"] and (grab["item"].kind == NOTE or grab.get("open")):
            self.open_note(grab["item"], position)  # a plain click on a note opens it
        self._place_picked_bar()
        self.viewport().update()

    def move_picked(self, dx: float, dy: float) -> bool:
        """Move what is picked by so many points. False if it cannot move."""
        item = self.picked_item()
        if item is None:
            return False
        change = arrange.moved(self._order_of(item), dx, dy, self._page_size(item.page))
        return change is not None and self._do(change)

    def resize_picked(self, handle: int, x: float, y: float) -> bool:
        """Take a handle of what is picked to a point of its page."""
        item = self.picked_item()
        if item is None:
            return False
        change = arrange.resized(self._order_of(item), handle, (x, y), self._page_size(item.page))
        return change is not None and self._do(change)

    def recolor_picked(self, color) -> bool:
        """Give what is picked another colour. It stays picked."""
        item = self.picked_item()
        if item is None:
            return False
        change = arrange.recolored(self._order_of(item), color)
        if change is None or not self._do(change):
            return False
        if item.kind in drawing.MEASURES:  # the next ones, like this
            self.measure_tool.color = change.new.color
            self.measure_tool.changed.emit()
        self._place_picked_bar()
        return True

    def restyle_picked(self, **wanted) -> bool:
        """Change how what is picked looks (see ``arrange.look_of``). It stays picked."""
        item = self.picked_item()
        if item is None:
            return False
        change = arrange.with_look(self._order_of(item), self._page_size(item.page), **wanted)
        if change is None or not self._do(change):
            return False
        self._place_picked_bar()
        return True

    def look_menu(self, parent) -> LookMenu:
        """What can be changed of the look of what is picked."""
        order = self._picked_order()
        look = arrange.look_of(order)
        menu = LookMenu(self.tr("Aspecto"), look, self.restyle_picked, parent)
        if not isinstance(order, measures.AddMeasure):  # (their tool remembers by itself)
            menu.addSeparator()
            keep = menu.addAction(self.tr("Hacer así los siguientes"))
            keep.setToolTip(self.tr("Lo próximo que pongas saldrá con este color y este aspecto"))
            keep.triggered.connect(lambda _checked=False: self.look_kept.emit(order))
        return menu

    def turn_picked(self) -> bool:
        """Give a picked picture a quarter turn to the right."""
        item = self.picked_item()
        order = self._order_of(item) if item is not None else None
        if not isinstance(order, pictures.AddPicture):
            return False
        turned = pictures.quarter_turned(order, self._page_size(item.page))
        return self._do(notes.Replace(order, turned))

    def _show_look_menu(self, where: QPoint) -> None:
        menu = self.look_menu(self)
        menu.exec(where)
        menu.deleteLater()

    def _words_button_of(self, item, order) -> tuple[str, str]:
        """The name and the hint of the button that opens what is written in
        something picked, or about it ("" if nothing can be)."""
        if item.kind == NOTE:
            return self.tr("Abrir"), self.tr("Leer o cambiar la nota (Intro)")
        if isinstance(order, pictures.AddPicture):
            return self.tr("Girar"), self.tr("Girar un cuarto de vuelta a la derecha")
        if item.kind == TEXT_BOX:
            return self.tr("Editar"), self.tr("Cambiar lo que dice (Intro, o doble clic)")
        if self._can_say(item):
            if getattr(order, "comment", ""):
                return self.tr("Comentario ●"), self.tr("Leer o cambiar lo que has escrito (Intro)")
            return self.tr("Comentario"), self.tr("Escribir algo sobre esto (Intro)")
        if getattr(item, "thread", ()):
            return self.tr("Comentario"), self.tr("Leer el comentario y responder (Intro)")
        return "", ""

    @staticmethod
    def _can_say(item) -> bool:
        """Whether a comment of one's own can be written about it."""
        return isinstance(item, PageDrawing) and item.can_say

    def open_words_of_picked(self) -> None:
        """Open what is written in what is picked, or about it."""
        item = self.picked_item()
        if item is None or self.turn_picked():
            return
        page = item.page
        x0, _, x1, y1 = arrange.bounds(self._order_of(item), self._sizes[page].width)
        zoom = self._render_zoom()
        x, y = self._shown_point(page, ((x0 + x1) / 2, y1))
        near = QPoint(
            self._to_units(self._page_left(page) + x * zoom),
            self._to_units(self._tops[page] - self._scroll_y() + y * zoom),
        )
        if item.kind in (NOTE, TEXT_BOX):
            self.open_note(item, near)
        else:
            self.open_comment(item, near)

    def open_comment(self, item, near: QPoint) -> NotePanel | ConversationPanel | None:
        """Write something about a mark or a drawing, or read what is written."""
        if getattr(item, "thread", ()):
            return self.open_conversation(item, near)
        if not self._can_say(item):
            return None
        self.close_note_panel(keep=True)
        order = self._order_of(item)
        panel = NotePanel(COMMENT, order.comment, existing=bool(order.comment), parent=self)
        panel.saved.connect(lambda text: self._do(arrange.with_comment(order, text)))
        panel.removed.connect(lambda: self._do(arrange.with_comment(order, "")))
        return self._show_panel(panel, near)

    def _place_picked_bar(self) -> None:
        """Put the bar just over what is picked (under it, when there is no room)."""
        bar = self.picked_bar
        item = self.picked_item()
        order = self._picked_order() if item is not None else None
        busy = self.note_panel is not None or (self._grab is not None and self._grab["moved"])
        if order is None or busy or not self._annotations_shown:
            bar.hide()
            return
        page = item.page
        zoom = self._render_zoom()
        x0, y0, x1, y1 = arrange.bounds(order, self._sizes[page].width)
        label = (
            order.label(self._page_size(page)) if isinstance(order, measures.AddMeasure) else None
        )
        numbers = label.corners() if label is not None else []  # not over what it measures
        corners = [self._shown_point(page, p) for p in ((x0, y0), (x1, y1), *numbers)]
        left = self._page_left(page) + min(c[0] for c in corners) * zoom
        top = self._tops[page] - self._scroll_y() + min(c[1] for c in corners) * zoom
        bottom = self._tops[page] - self._scroll_y() + max(c[1] for c in corners) * zoom
        bar.show_for(
            arrange.color_of(order),
            arrange.can_recolor(order),
            bool(arrange.look_of(order)),
            self._words_button_of(item, order),
        )
        gap = 8
        x = max(4, min(self._to_units(left), self.viewport().width() - bar.width() - 4))
        y = self._to_units(top) - bar.height() - gap - 4
        if y < 4:
            y = self._to_units(bottom) + gap + 4
        if y > self.viewport().height() - bar.height() - 4 or self._to_units(bottom) < 0:
            bar.hide()  # what is picked is out of sight
            return
        bar.move(x, y)
        bar.show()
        bar.raise_()

    def remove_picked(self) -> bool:
        """Take away what is picked."""
        if self._markup_tool == FORM_TOOL:
            return self.form_designer.remove_picked()
        item = self.picked_item()
        if item is None:
            return False
        self.pick(None)
        return self._do(notes.Remove(self._order_of(item)))

    def copy_picked(self) -> bool:
        """Keep a copy of what is picked, to paste it here or in another
        document. It takes the place of what was on the clipboard, so Ctrl+V
        always puts what was copied last."""
        item = self.picked_item()
        if item is None or not arrange.can_move(item.order()):
            return False
        PdfView.copied = self._order_of(item)
        ours = QMimeData()
        ours.setData(COPIED_HERE, b"1")
        QGuiApplication.clipboard().setMimeData(ours)
        self.item_copied.emit()
        return True

    @staticmethod
    def can_paste() -> bool:
        """Whether there is something to paste on a page."""
        data = QGuiApplication.clipboard().mimeData()
        return PdfView.copied is not None or picture_input.has_pictures(data)

    def paste_wanted(self, at: QPoint | None = None) -> bool:
        """Ctrl+V: the picture on the clipboard, if one was copied after the
        last annotation (a screenshot, a photo of a folder); if not, that
        annotation."""
        found = picture_input.from_data(QGuiApplication.clipboard().mimeData())
        if not found:
            return self.paste(at)
        return any([self.put_image(picture, at, step) for step, picture in enumerate(found)])

    def paste(self, at: QPoint | None = None) -> bool:
        """Put the annotation copied last: centred on a place of the window or,
        without one, on the page being read, a little away from the original."""
        if PdfView.copied is None or self._document is None or not self.page_count:
            return False
        point = self._point_on_page(at) if at is not None else None
        if point is not None:
            page, x, y = point
            copy = arrange.copy_of(PdfView.copied, page, self._page_size(page), (x, y))
        else:
            page = max(0, self._current_page)
            copy = arrange.copy_of(PdfView.copied, page, self._page_size(page))
            PdfView.copied = copy  # the next one, a little further still
        return self._put_copy(copy)

    def duplicate_picked(self) -> bool:
        """Put a copy of what is picked next to it."""
        if self._markup_tool == FORM_TOOL:
            return self.form_designer.duplicate_picked()
        item = self.picked_item()
        if item is None:
            return False
        size = self._page_size(item.page)
        return self._put_copy(arrange.copy_of(self._order_of(item), item.page, size))

    def _put_copy(self, copy) -> bool:
        if copy is None or not self._do(copy):
            return False
        self._picked = (copy.page, copy.name)  # picked as soon as it is on the page
        self.picked_changed.emit()
        return True

    def _want_text(self, page: int) -> None:
        if page not in self._texts and page not in self._asked_texts:
            self._asked_texts.add(page)
            self.service.want_text(page)

    def _store_text(self, page: int, text: PageText) -> None:
        if self._document is None:
            return
        self._asked_texts.discard(page)
        self._texts[page] = text
        while len(self._texts) > PAGE_TEXTS_KEPT:
            self._texts.popitem(last=False)
        if self.reading_cursor:
            self.reader.text_came(page, text)
        self.letters_ready.emit(page, text)
        if self.has_selection:
            self.viewport().update()

    # ---- reading aloud (task V.4) ------------------------------------------

    def want_letters(self, page: int) -> None:
        """Ask for the letters of a page: they come in ``letters_ready`` (at
        once if they are known)."""
        text = self._texts.get(page)
        if text is not None:
            self.letters_ready.emit(page, text)
        elif self._document is not None and 0 <= page < self.page_count:
            self._want_text(page)

    def set_spoken(self, sentence, word, follow: bool = True) -> None:
        """Mark the sentence and the word being read aloud, each a list of
        (page, first letter, one past the last). The page follows the voice
        while the word before was in sight: who scrolls away to look at
        something else is left there."""
        was_seen = follow and (self._spoken_word is None or self._spoken_in_sight())
        self._spoken = (tuple(sentence), tuple(word))
        self._spoken_word = self._spoken[1][0] if word else self._spoken_word
        if was_seen:
            self.show_spoken()
        self.viewport().update()
        self.spoken_changed.emit()

    def clear_spoken(self) -> None:
        self._spoken = ((), ())
        self._spoken_word = None
        self.viewport().update()
        self.spoken_changed.emit()

    @property
    def spoken(self) -> tuple[tuple, tuple]:
        """The sentence and the word being read aloud, as ``set_spoken`` got them."""
        return self._spoken

    def _spoken_box(self):
        """The page and the rectangle (as drawn) of the word being read."""
        if self._spoken_word is None:
            return None
        page, start, stop = self._spoken_word
        text = self._texts.get(page)
        if text is None or page >= self.page_count:
            return None
        rects = selection_rects(text, start, stop)
        return (page, self._shown_rect(page, rects[0])) if rects else None

    def _spoken_in_sight(self) -> bool:
        found = self._spoken_box()
        if found is None:
            return True  # not known where it is: it has not been left behind
        page, box = found
        zoom = self._render_zoom()
        middle = self._tops[page] + (box[1] + box[3]) / 2 * zoom - self._scroll_y()
        return 0 <= middle <= self._to_pixels(self.viewport().height())

    def show_spoken(self) -> None:
        """Bring the word being read aloud into sight."""
        found = self._spoken_box()
        if found is not None:
            page, box = found
            self._bring_into_view(page, box, box)

    def _paint_spoken(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        for spans, color in zip(self._spoken, (SPOKEN_COLOR, SPOKEN_WORD_COLOR), strict=True):
            for its_page, start, stop in spans:
                if its_page != page:
                    continue
                text = self._texts.get(page)
                if text is None:
                    self._want_text(page)
                    return
                for rect in selection_rects(text, start, stop):
                    x0, y0, x1, y1 = self._shown_rect(page, rect)
                    mark = QRectF(x0 * zoom, y0 * zoom, (x1 - x0) * zoom, (y1 - y0) * zoom)
                    painter.fillRect(mark.translated(target.left(), target.top()), color)

    def put_at_top(self, page: int, height: float) -> None:
        """Show a page from a height of it (in points) downwards."""
        if 0 <= page < self.page_count:
            down = 0 if self._rotation else height * self._render_zoom()
            self.verticalScrollBar().setValue(self._to_units(self._tops[page] + down))

    def open_text_only(self, scale: float, font: str) -> None:
        """«Ver solo el texto»: put the text of the document over its pages."""
        from app.ui.text_only import TextOnlyView

        if self.text_only is None and self.page_count:
            self.text_only = TextOnlyView(self, scale, font)
            self.zoom_changed.emit(self.zoom)
            self.text_only_changed.emit(True)

    @property
    def units_a_point(self) -> float:
        """How much the scroll bar moves for a point of the document (while
        only the text is seen, whose lines are further apart, more)."""
        return 2 * self.text_only.scale if self.text_only is not None else self._zoom

    @property
    def writing(self) -> bool:
        """Whether something is being written on the page."""
        return self.note_panel is not None or self.field_editor is not None

    @property
    def has_draft(self) -> bool:
        """Whether what is being written is not what was there: it is not a
        change of the document yet, but saving keeps it (``finish_writing``)."""
        writer = self.field_editor if self.field_editor is not None else self.note_panel
        return writer is not None and writer.text != self._written_first

    def _watch_writing(self, writer: QWidget) -> None:
        """«Guardar» must light up with the first letter, not when it is put."""
        self._written_first = writer.text
        for kind in (QLineEdit, QPlainTextEdit, QTextEdit):
            for box in writer.findChildren(kind):
                box.textChanged.connect(lambda *_text: self.writing_changed.emit())

    def close_text_only(self) -> None:
        """Back to the pages, where the text was."""
        if self.text_only is not None:
            seen, self.text_only = self.text_only, None
            seen.finish()
            self.zoom_changed.emit(self.zoom)
            self.text_only_changed.emit(False)
            self.setFocus()

    def top_in_sight(self) -> tuple[int, float]:
        """Where what is seen begins: the page and how far down it, in points
        (0 if it is seen from its top, or if it is turned)."""
        page = max(0, self.current_page)
        if not self._tops or self._rotation:
            return page, 0.0
        return page, max(0.0, (self._scroll_y() - self._tops[page]) / self._render_zoom())

    def _selection_rects(self, page: int):
        chosen = self.selection()
        if chosen is None or not chosen[0][0] <= page <= chosen[1][0]:
            return ()
        text = self._texts.get(page)
        if text is None:
            self._want_text(page)  # painted as soon as its letters arrive
            return ()
        (first, start), (last, stop) = chosen
        return selection_rects(
            text, start if page == first else 0, stop if page == last else len(text)
        )

    def _page_point(
        self, position: QPoint, page: int | None = None
    ) -> tuple[int, float, float] | None:
        """The page under a place of the window and the point of that page, in points.

        Above, below or between pages it gives the nearest page. With ``page``,
        the point is given for that page, wherever the place is.
        """
        if not self._tops:
            return None
        y = self._to_pixels(position.y()) + self._scroll_y()
        if page is None:
            page = self._page_at(y, self._to_pixels(position.x()))
        zoom = self._render_zoom()
        shown_x = (self._to_pixels(position.x()) - self._page_left(page)) / zoom
        shown_y = (y - self._tops[page]) / zoom
        size = self._sizes[page]
        if self._rotation == 90:
            return page, shown_y, size.height - shown_x
        if self._rotation == 180:
            return page, size.width - shown_x, size.height - shown_y
        if self._rotation == 270:
            return page, size.width - shown_y, shown_x
        return page, shown_x, shown_y

    def _caret_at(self, position: QPoint) -> tuple[int, int] | None:
        """The place of the text nearest to a place of the window: (page, caret)."""
        point = self._page_point(position)
        if point is None:
            return None
        page, x, y = point
        text = self._texts.get(page)
        if text is None:
            self._want_text(page)
            return None
        caret = caret_at(text, x, y)
        return None if caret is None else (page, caret)

    def _letter_near(self, position: QPoint) -> tuple[int, int] | None:
        """The page and the letter nearest to a place of the window. If its
        letters are not known yet, the first one of the page."""
        point = self._page_point(position)
        if point is None:
            return None
        return self._caret_at(position) or (point[0], 0)

    def _is_picture_page(self, position: QPoint) -> bool:
        point = self._page_point(position)
        text = self._texts.get(point[0]) if point else None
        return text is not None and not text.page_end  # its own letters (not a text box)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.BackButton:  # the side buttons of the mouse
            self.go_back()
            return
        if event.button() == Qt.MouseButton.ForwardButton:
            self.go_forward()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._press(event.position().toPoint(), event.modifiers())
        if self.reading_cursor:
            self.place_reader(event.position().toPoint())

    def _press(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        """The mouse button, the pen or a finger goes down on a place of the window."""
        if self.field_editor is not None:
            self.field_editor.finish(0)  # a click elsewhere keeps what was written
        self.setFocus()
        self._fling.stop()
        self._review_click = False
        if self._review and self.note_panel is None:
            covered = self._cover_under(position)
            if covered is not None:
                self._review_click = True  # uncovered or covered again: nothing else
                self.toggle_cover(covered.name)
                return
        if self.note_panel is not None:
            # A click outside keeps what was written. After a text written on
            # the page, the same click goes on: the next text starts there.
            on_page = isinstance(self.note_panel, TextEditor)
            self.close_note_panel(keep=True)
            if not (on_page and self._markup_tool in (*WRITING, PARAGRAPH_TOOL)):
                return
        if self.path_tool.active:
            self.path_tool.press(position, modifiers)
            return
        if self._markup_tool in (DRAW, SHAPE_TOOL) and self._picked is not None:
            # What is picked (the shape just drawn, or one tapped) can be
            # adjusted by its handles or dragged.
            handle = self._handle_under(position)
            item = self.picked_item()
            if item is not None and (handle is not None or self.item_under(position) == item):
                self._start_grab(item, handle, position)
                return
            self.pick(None)
        if self._markup_tool == MEASURE_TOOL and self._picked is not None:
            # The one picked (by its number) is adjusted by its corners.
            handle, item = self._handle_under(position), self.picked_item()
            if item is not None and (handle is not None or self.item_to_pick(position) == item):
                self._start_grab(item, handle, position)
                return
            self.pick(None)
        if self._markup_tool == IMAGE_TOOL:
            self._press_image(position)
            return
        if self._markup_tool == PARAGRAPH_TOOL:
            self.paragraph_tool.press(position)
            return
        if self._markup_tool == RULES_TOOL:
            self.shape_tool.press(position, modifiers)
            return
        if self._markup_tool == FORM_TOOL:
            self.form_designer.press(position)
            return
        if self._markup_tool == STAMP_TOOL:
            point = self._point_on_page(position)
            if point is not None and self.stamp is not None:
                self.clear_selection()
                self.put_stamp(self.stamp, *point)
                self._show_ghost(None)  # until the mouse moves, only what was put
            return
        if self._markup_tool == PLACE_TOOL:
            point = self._point_on_page(position)
            if point is not None:
                self.put_certificate_place(*point)
            return
        if self._markup_tool == SIGN_TOOL:
            point = self._point_on_page(position)
            if point is not None and self.picture_in_hand is not None:
                self.clear_selection()
                if self.put_picture(*point):
                    self.use_picture(None)  # one signature per click on the button
            return
        if self.path_kind():
            self.path_tool.press(position, modifiers)
            return
        if self._markup_tool in (DRAW, SHAPE_TOOL, REDACT_TOOL, SNAPSHOT_TOOL):
            point = self._point_on_page(position)
            if point is not None:
                self.clear_selection()
                self._sketch = (point[0], self._markup_tool, [point[1:]])
                self._sketch_from = position
                feels = self._markup_tool == DRAW and self.pen_pressure
                feels = feels and self._pen_pressure is not None
                self._sketch_pressures = [self._pen_pressure] if feels else None
            return
        if self._markup_tool == ERASER:
            self._erasing = True
            self.erase_at(position)
            return
        if not self._markup_tool:
            # With nothing in hand, what is on the page can be picked and dragged.
            said = self._comment_sign_under(position)
            if said is not None:
                self.pick(said)
                self.open_comment(said, position)
                return
            handle = self._handle_under(position)
            item = self.picked_item() if handle is not None else None
            item = item or self.item_under(position, marks=False)
            if item is not None:
                self._start_grab(item, handle, position)
                return
            self.pick(None)
            field = self.field_under(position)
            if field is not None:
                self.clear_selection()
                self.use_field(field, clicked=position)  # write in it, tick it or choose
                return
            if self._field_focus is not None:
                self._field_focus = None
                self.viewport().update()
            place = self.sign_place_under(position)
            if place is not None and not self._review:
                self.clear_selection()
                self.sign_here.emit(*place)
                return
        note = self.note_under(position)
        writing = self._markup_tool in (NOTE, *WRITING)
        if self._markup_tool == CALLOUT:
            # The handle of the tip is away from the text.
            handle, picked = self._handle_under(position), self.picked_item()
            if handle is not None and picked is not None:
                self._start_grab(picked, handle, position)
                return
        # With a marker in hand, one's own text is marked like the page's: its
        # words are selected (and marked inside the box), not the box moved.
        ours = note is not None and note.ours and note.foreign is None
        if writing and ours and note.kind == TEXT_BOX:
            # One's own text, as in PowerPoint: a click picks it (then the
            # arrows, Supr or its bar work on it) and dragged it moves; a
            # second click on it, a double click or Intro opens it to write.
            picked = self.picked_item() == note
            self._start_grab(note, self._handle_under(position) if picked else None, position)
            self._grab["open"] = picked
            return
        if note is not None and (note.kind == NOTE or writing):
            self.open_note(note, position)
            return
        if writing:
            self.pick(None)
            point = self._point_on_page(position)
            if point is not None and self._markup_tool == CALLOUT:
                # From what it is about, dragged to where its text goes.
                self._sketch = (point[0], CALLOUT, [point[1:]])
                self._sketch_from = position
            elif point is not None:
                self.start_note(self._markup_tool, *point, position)
            return
        if self._markup_tool in MARKUP_KINDS:
            self.pick(None)  # a click on a mark picks it again when the button is let go
            point = self._point_on_page(position)
            zone = modifiers & Qt.KeyboardModifier.ControlModifier
            if point is not None and (zone or self._is_picture_page(position)):
                # No text to select (or Ctrl held down, for a picture in the
                # middle of the text): the marker goes over the paper.
                self.clear_selection()
                self._sketch = (point[0], ZONE, [point[1:]])
                self._sketch_from = position
                return
        # A link opens when the button is let go on it (a drag selects its words).
        self._link_pressed = None if self._markup_tool else self.link_under(position)
        place = self._caret_at(position)
        if place is None:
            self.clear_selection()
            if self._is_picture_page(position):
                self.no_text_to_select.emit()
            return
        if modifiers & Qt.KeyboardModifier.ShiftModifier and self._anchor is not None:
            self.select(self._anchor, place)  # Shift+click: up to here
        else:
            self.clear_selection()
            self._anchor = self._focus = place
        self._selecting = True
        self._drag_position = position

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._move(event.position().toPoint(), event.modifiers())

    def _move(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        """The mouse, the pen or a finger moves, held down or not."""
        if self._sketch is not None:
            self._extend_sketch(position, modifiers)
            return
        if self.path_tool.move(position, modifiers):
            self._update_pointer(position)
            return
        if self._erasing:
            self.erase_at(position)
            return
        if self._grab is not None:
            self._drag_grab(position)
            return
        if self._image_grab is not None:
            self._drag_image(position, modifiers)
            return
        if self._markup_tool == FORM_TOOL and self.form_designer.move(position, modifiers):
            return
        if self._markup_tool == RULES_TOOL and self.shape_tool.move(position, modifiers):
            self.viewport().setCursor(self.shape_tool.cursor(position))
            return
        if self._markup_tool == PARAGRAPH_TOOL and self.paragraph_tool.move(position):
            self.viewport().setCursor(self.paragraph_tool.cursor(position))
            return
        if not self._selecting:
            self._update_pointer(position)
            return
        self._drag_position = position
        self._extend_selection()
        outside = position.y() < 0 or position.y() > self.viewport().height()
        if outside and not self._autoscroll.isActive():
            self._autoscroll.start()
        elif not outside:
            self._autoscroll.stop()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._release(event.position().toPoint(), event.modifiers())
        super().mouseReleaseEvent(event)

    def _release(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        """The mouse button, the pen or a finger is lifted."""
        self._erasing = False
        if self._review_click:
            self._review_click = False
            return
        if self._sketch is not None:
            self._extend_sketch(position, modifiers)
            self._finish_sketch()
        self.path_tool.release(position, modifiers)
        if self._grab is not None:
            self._drag_grab(position)
            self._end_grab(position)
        if self._image_grab is not None:
            self._drag_image(position, modifiers)
            self._end_image_grab()
        if self._markup_tool == FORM_TOOL:
            self.form_designer.release(position, modifiers)
        elif self._markup_tool == PARAGRAPH_TOOL:
            self.paragraph_tool.release(position)
        elif self._markup_tool == RULES_TOOL:
            self.shape_tool.release(position, modifiers)
        was_selecting, self._selecting = self._selecting, False
        pressed_link, self._link_pressed = self._link_pressed, None
        self._autoscroll.stop()
        if was_selecting and self._markup_tool in MARKUP_KINDS and self.has_selection:
            self.mark_selection(self._markup_tool)  # the marker in hand marks it
        elif (
            pressed_link is not None
            and not self.has_selection
            and self.link_under(position) == pressed_link
        ):
            self.follow_link(pressed_link)
        elif (
            was_selecting
            and not self.has_selection
            and (not self._markup_tool or self._markup_tool in MARKUP_KINDS)
        ):
            # A plain click on a mark of the text picks it, with a marker in
            # hand too.
            self.pick(self.item_under(position))

    def _let_go(self) -> None:
        """Drop what the pointer was doing, leaving nothing done."""
        self._sketch = None
        self._sketch_pressures = None
        self._erasing = False
        self.path_tool.let_go()
        self._grab = None
        self._image_grab = None
        self.form_designer.cancel_drag()
        self.paragraph_tool.cancel_drag()
        self.shape_tool.cancel_drag()
        self._link_pressed = None
        if self._selecting:
            self._selecting = False
            self.clear_selection()
        self._autoscroll.stop()
        self.viewport().update()

    # ---- the pen ------------------------------------------------------------------

    def viewportEvent(self, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind == QEvent.Type.Leave and self._ghost is not None:
            self._show_ghost(None)
        if kind in _TABLET:
            self._pen_event(event)
            event.accept()
            return True
        if kind in _TOUCH and (
            event.pointingDevice().type() == QInputDevice.DeviceType.TouchScreen
        ):
            self._touch_event(event)
            event.accept()
            return True
        return super().viewportEvent(event)

    def _pen_event(self, event) -> None:
        """The pen does what the mouse does, and tells how hard it presses. Its
        other end, or its button held down, erases whatever tool is in hand."""
        kind = event.type()
        position = event.position().toPoint()
        self._pen_at = time.monotonic()
        self._drop_touch()  # what touches the screen now is the hand that holds the pen
        rubber = event.pointerType() == QPointingDevice.PointerType.Eraser or bool(
            event.buttons() & _PEN_BUTTONS or event.button() & _PEN_BUTTONS
        )
        try:
            if kind == QEvent.Type.TabletPress:
                if not self.pen_seen:
                    self.pen_seen = True
                    self.pen_seen_changed.emit()
                self._pen_down = True
                if rubber and self.note_panel is None and self.page_count:
                    self.setFocus()
                    self._erasing = True
                    self.erase_at(position)
                else:
                    self._pen_pressure = event.pressure()
                    if self._second_tap(position):
                        self._double_press(position, event.modifiers())
                    else:
                        self._press(position, event.modifiers())
            elif kind == QEvent.Type.TabletMove:
                if self._pen_down:
                    self._pen_pressure = event.pressure()
                self._move(position)
            else:
                self._pen_down = False
                self._release(position)
        finally:
            self._pen_pressure = None

    # ---- the fingers --------------------------------------------------------------

    def _finger_uses_tool(self) -> bool:
        return bool(self._markup_tool) and pen.finger_uses_tool(self.finger_mode, self.pen_seen)

    def _drop_touch(self) -> None:
        """Stop listening to the fingers on the screen until they are lifted."""
        touch = self._touch
        self._hold.stop()
        if touch is None or touch["mode"] == "ignored":
            return
        if touch["mode"] in ("tool", "mouse"):
            self._let_go()
        touch["mode"] = "ignored"

    def _touch_event(self, event) -> None:
        kind = event.type()
        if kind == QEvent.Type.TouchCancel:
            self._drop_touch()
            self._touch = None
            return
        began = kind == QEvent.Type.TouchBegin
        if began or self._touch is None:
            self._drop_touch()
            self._fling.stop()
            self._touch = {"mode": "wait", "fingers": {}, "moved": False, "trail": []}
            if not began or pen.palm(time.monotonic() - self._pen_at, self._pen_down):
                self._touch["mode"] = "ignored"
        touch = self._touch
        fingers = touch["fingers"]
        lifted = None
        for point in event.points():
            state = point.state()
            if state == point.State.Released:
                fingers.pop(point.id(), None)
                lifted = point.position()
            elif state != point.State.Stationary or point.id() not in fingers:
                fingers[point.id()] = point.position()
        if touch["mode"] != "ignored":
            if kind == QEvent.Type.TouchBegin:
                self._finger_down(touch)
            elif kind == QEvent.Type.TouchEnd:
                self._fingers_up(touch, lifted)
            else:
                self._fingers_moved(touch)
        if kind == QEvent.Type.TouchEnd:
            self._hold.stop()
            self._touch = None

    def _finger_down(self, touch: dict) -> None:
        where = next(iter(touch["fingers"].values()))
        touch["start"] = touch["last"] = where
        if self._finger_uses_tool():
            touch["mode"] = "tool"
            self._press(where.toPoint())
        elif not self._markup_tool:
            self._hold.start()  # resting on a place: like the mouse

    def _finger_held(self) -> None:
        touch = self._touch
        if touch is None or touch["mode"] != "wait" or len(touch["fingers"]) != 1:
            return
        touch["mode"] = "mouse"
        self._press(touch["last"].toPoint())

    def _fingers_moved(self, touch: dict) -> None:
        fingers = list(touch["fingers"].values())
        if not fingers:
            return
        if len(fingers) >= 2:
            first, second = fingers[0], fingers[1]
            centre = (first + second) / 2
            spread = math.hypot(first.x() - second.x(), first.y() - second.y())
            if touch["mode"] != "zoom":
                # A second finger: whatever the first was doing, now they move
                # the page and change its size.
                self._hold.stop()
                if touch["mode"] in ("tool", "mouse"):
                    self._let_go()
                touch["mode"] = "zoom"
            else:
                self._scroll_by(touch["centre"] - centre)
                if touch["spread"] > 1 and spread > 1:
                    self.zoom_around(spread / touch["spread"], centre)
            touch["centre"], touch["spread"], touch["moved"] = centre, spread, True
            return
        where = fingers[0]
        if touch["mode"] == "zoom":
            touch["mode"], touch["last"], touch["trail"] = "pan", where, []
            return
        if touch["mode"] in ("tool", "mouse"):
            if where != touch["last"]:
                touch["moved"] = True
            touch["last"] = where
            self._move(where.toPoint())
            return
        if touch["mode"] == "wait":
            gone = where - touch["start"]
            if math.hypot(gone.x(), gone.y()) < TOUCH_SLOP:
                return
            self._hold.stop()
            touch["mode"], touch["moved"] = "pan", True
        self._scroll_by(touch["last"] - where)
        touch["last"] = where
        now = time.monotonic()
        touch["trail"] = [spot for spot in touch["trail"] if now - spot[0] <= FLING_LOOKS_BACK]
        touch["trail"].append((now, where))

    def _fingers_up(self, touch: dict, where) -> None:
        mode = touch["mode"]
        where = (where or touch.get("last")).toPoint()
        if mode == "tool":
            self._release(where)
        elif mode == "mouse":
            self._release(where)
            if not touch["moved"]:
                # Resting a finger and lifting it is the right button of the mouse.
                self.setFocus()
                QApplication.postEvent(
                    self.viewport(),
                    QContextMenuEvent(
                        QContextMenuEvent.Reason.Other, where, self.viewport().mapToGlobal(where)
                    ),
                )
        elif mode == "wait" and not self._markup_tool:
            if self._second_tap(where):
                self._double_press(where)  # two taps are a double click
            else:
                self._press(where)  # a tap is a click
            self._release(where)
        elif mode == "pan" and len(touch["trail"]) >= 2:
            (then, start), (now, end) = touch["trail"][0], touch["trail"][-1]
            if time.monotonic() - now < FLING_LOOKS_BACK and now > then:
                speed = (start - end) / ((now - then) * 1000)
                if math.hypot(speed.x(), speed.y()) >= FLING_START:
                    self._fling_speed = (speed.x(), speed.y())
                    self._fling.start()

    def _scroll_by(self, way) -> None:
        """Move what is seen by so many screen units."""
        across, down = self.horizontalScrollBar(), self.verticalScrollBar()
        across.setValue(across.value() + round(way.x()))
        down.setValue(down.value() + round(way.y()))

    def _fling_step(self) -> None:
        x, y = self._fling_speed
        across, down = self.horizontalScrollBar(), self.verticalScrollBar()
        before = (across.value(), down.value())
        self._scroll_by(QPointF(x * FLING_MS, y * FLING_MS))
        self._fling_speed = (x * FLING_KEEPS, y * FLING_KEEPS)
        slow = math.hypot(x, y) * FLING_MS < 1
        if slow or before == (across.value(), down.value()):
            self._fling.stop()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._double_press(event.position().toPoint(), event.modifiers())
        elif self._markup_tool in (DRAW, SHAPE_TOOL, MEASURE_TOOL, ERASER):
            self.mousePressEvent(event)

    def _second_tap(self, position: QPoint) -> bool:
        """Whether the pen or a finger goes down a second time on the same
        place, quickly: what a double click is for the mouse."""
        now = time.monotonic()
        then, where = self._last_tap
        gone = position - where
        again = (
            now - then <= QApplication.doubleClickInterval() / 1000
            and math.hypot(gone.x(), gone.y()) <= DOUBLE_TAP_REACH
        )
        self._last_tap = (float("-inf"), position) if again else (now, position)
        return again

    def _double_press(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        """A double click, or the pen or a finger twice on the same place."""
        if self._markup_tool == FORM_TOOL:
            if not self.form_designer.double_click(position):
                self._press(position, modifiers)
            return
        if self._markup_tool == RULES_TOOL:
            self.shape_tool.double_click(position)
            return
        if self.path_tool.active and self.path_tool.enough():
            self.path_tool.finish()  # the last corner was put by the first click
            return
        if self._markup_tool == MEASURE_TOOL and not self.path_tool.active:
            measured = self.measure_tool.number_under(position)
            if measured is not None:
                self._grab = None
                self.measure_tool.title_wanted.emit(measured)
                return
        if self._markup_tool in (DRAW, SHAPE_TOOL, MEASURE_TOOL, ERASER):
            self._press(position, modifiers)  # a quick second stroke, not a double click
            return
        if not self._markup_tool and self.field_under(position) is not None:
            field = self.field_under(position)
            if field.kind == CHECK:
                self._press(position, modifiers)  # a quick second click ticks it again
            return
        note = self.note_under(position)
        marking_text = self._markup_tool in MARKUP_KINDS and note is not None
        opens = note is not None and (note.ours or note.adoptable or bool(note.thread))
        if opens and not (marking_text and note.kind == TEXT_BOX):
            self._grab = None
            self.open_note(note, position)  # a double click on a text opens it
            return
        item = self.item_under(position) if note is None and not self._markup_tool else None
        if item is not None and item.kind in drawing.MEASURES:
            self._grab = None
            self.measure_tool.title_wanted.emit(item)  # to say what it is
            return
        if item is not None and self._comment_of(item):
            self._grab = None
            self.open_comment(item, position)
            return
        place = self._caret_at(position)
        if place is None:
            return
        page, caret = place
        start, stop = word_at(self._texts[page], caret)
        self.select((page, start), (page, stop))
        if self._markup_tool in MARKUP_KINDS:
            self.mark_selection(self._markup_tool)  # a double click marks the word

    def _extend_selection(self) -> None:
        place = self._caret_at(self._drag_position)
        if place is not None and self._anchor is not None and place != self._focus:
            self.select(self._anchor, place)

    def _autoscroll_step(self) -> None:
        """Dragging past the top or the bottom moves the document along."""
        y, height = self._drag_position.y(), self.viewport().height()
        distance = y if y < 0 else y - height
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + max(-120, min(120, distance)))
        self._extend_selection()

    def _update_pointer(self, position: QPoint) -> None:
        """A hand over a note, a cross to put one, an I-beam over text, an arrow elsewhere."""
        if self._markup_tool == PLACE_TOOL or self._place_hover is not None:
            point = self._point_on_page(position) if self._markup_tool == PLACE_TOOL else None
            hover = None
            if point is not None:
                field = self._signature_field_at(*point)
                box = field[1] if field is not None else self.certificate_box(*point)
                hover = (point[0], box)
            if hover != self._place_hover:
                self._place_hover = hover
                self.viewport().update()
        if self._markup_tool == IMAGE_TOOL:
            self.viewport().setCursor(self._image_cursor(position))
            return
        if self._markup_tool == PARAGRAPH_TOOL:
            self.viewport().setCursor(self.paragraph_tool.cursor(position))
            return
        if self._markup_tool == RULES_TOOL:
            self.viewport().setCursor(self.shape_tool.cursor(position))
            return
        if self._markup_tool == FORM_TOOL:
            self.viewport().setCursor(self.form_designer.cursor(position))
            return
        if self._ghost is not None or self._markup_tool in (STAMP_TOOL, SIGN_TOOL):
            self._show_ghost(position)
        if self._markup_tool in (STAMP_TOOL, SIGN_TOOL, PLACE_TOOL):
            on_page = self._point_on_page(position) is not None
            shape = Qt.CursorShape.CrossCursor if on_page else Qt.CursorShape.ArrowCursor
            self.viewport().setCursor(shape)
            return
        if self._markup_tool in (
            DRAW,
            SHAPE_TOOL,
            MEASURE_TOOL,
            ERASER,
            REDACT_TOOL,
            SNAPSHOT_TOOL,
        ):
            shaping = self._markup_tool in (SHAPE_TOOL, MEASURE_TOOL) and not self.path_tool.active
            handle = self._handle_under(position) if shaping else None
            if handle is not None:
                self.viewport().setCursor(self._handle_cursor(handle))
            elif self._point_on_page(position) is None:
                self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
            elif self._markup_tool == ERASER:
                self.viewport().setCursor(_eraser_cursor())
            else:
                self.viewport().setCursor(Qt.CursorShape.CrossCursor)
            return
        if not self._markup_tool:
            handle = self._handle_under(position)
            item = self.item_under(position, marks=False) if handle is None else None
            if handle is not None:
                self.viewport().setCursor(self._handle_cursor(handle))
                return
            if item is not None and item.kind != NOTE:
                self.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
                return
        if self._markup_tool == CALLOUT and self._handle_under(position) is not None:
            self.viewport().setCursor(self._handle_cursor(self._handle_under(position)))
            return
        note = self.note_under(position)
        writing = self._markup_tool in (NOTE, *WRITING)
        link = self.link_under(position) if not self._markup_tool else None
        field = self.field_under(position) if not self._markup_tool and note is None else None
        if field is not None:
            writes = field.kind == TEXT or (field.kind == COMBO and field.editable)
            shape = Qt.CursorShape.IBeamCursor if writes else Qt.CursorShape.PointingHandCursor
            if field.read_only:
                shape = Qt.CursorShape.ForbiddenCursor
            tip = field.title + (self.tr(" (no se puede cambiar)") if field.read_only else "")
            QToolTip.showText(self.viewport().mapToGlobal(position), tip, self.viewport())
        elif not self._markup_tool and note is None and self.sign_place_under(position):
            shape = Qt.CursorShape.PointingHandCursor
            tip = self.tr("Firmar aquí con certificado")
            QToolTip.showText(self.viewport().mapToGlobal(position), tip, self.viewport())
        elif link is not None and note is None:
            shape = Qt.CursorShape.PointingHandCursor
            if isinstance(link, DocLink):
                tip = self.tr("Abre {0}, página {1}").format(Path(link.file).name, link.page + 1)
            elif link.address:  # where it really leads, whatever its words say
                tip = f"<qt>{html.escape(link.address[:TIP_LETTERS])}</qt>"
            else:
                tip = self.tr("Va a la página {0}").format(
                    self.page_label(link.page) or link.page + 1
                )
            QToolTip.showText(self.viewport().mapToGlobal(position), tip, self.viewport())
        elif note is not None and (note.kind == NOTE or writing):
            shape = Qt.CursorShape.PointingHandCursor
            tip = _short_tip(note.text + conversations.as_text(note.thread))
            if note.kind == NOTE and tip:
                QToolTip.showText(self.viewport().mapToGlobal(position), tip, self.viewport())
        elif writing and self._point_on_page(position) is not None:
            shape = Qt.CursorShape.CrossCursor
        else:
            over_text = False
            point = self._page_point(position)
            if point is not None:
                text = self._texts.get(point[0])
                over_text = text is not None and is_on_text(text, point[1], point[2])
            item = self.item_under(position) if self._comments_on(point) else None
            comment = self._comment_of(item) if item is not None else ""
            if comment:
                where = self.viewport().mapToGlobal(position)
                QToolTip.showText(where, _short_tip(comment), self.viewport())
            shape = Qt.CursorShape.IBeamCursor if over_text else Qt.CursorShape.ArrowCursor
        if self.viewport().cursor().shape() != shape:
            self.viewport().setCursor(shape)

    def _comments_on(self, point) -> bool:
        """Whether some mark of the page under the pointer has a comment."""
        return point is not None and any(
            self._comment_of(item) for item in self._drawings.get(point[0], ())
        )

    @staticmethod
    def _comment_of(item) -> str:
        """What is written on a mark or a drawing, with the answers ("" if nothing is)."""
        thread = getattr(item, "thread", ())
        if thread:
            return thread[0].text + conversations.as_text(thread)
        return getattr(item, "comment", "")

    def _handle_cursor(self, handle: int) -> Qt.CursorShape:
        item = self.picked_item()
        order = self._order_of(item)
        if handle >= NEW_CORNER or handle == arrange.TIP or arrange.corner_by_corner(order):
            return Qt.CursorShape.CrossCursor  # a corner or a tip goes anywhere
        if handle in (arrange.RIGHT_SIDE, arrange.LEFT_SIDE):
            sideways = self._rotation in (90, 270)
            return Qt.CursorShape.SizeVerCursor if sideways else Qt.CursorShape.SizeHorCursor
        if len(arrange.handles(order, self._sizes[item.page].width)) == 2:
            return Qt.CursorShape.CrossCursor  # an end of a line goes anywhere
        falling = handle in (arrange.TOP_LEFT, arrange.BOTTOM_RIGHT)
        if self._rotation in (90, 270):
            falling = not falling
        return Qt.CursorShape.SizeFDiagCursor if falling else Qt.CursorShape.SizeBDiagCursor

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if not self.page_count:
            return
        menu = self.context_menu(event.pos())
        menu.exec(event.globalPos())
        menu.deleteLater()

    def form_menu(self, menu: QMenu, where: QPoint) -> None:
        """What the right button offers while making a form."""
        self.form_designer.fill_menu(menu, where)

    def _take_image_menu(self, menu: QMenu, found) -> None:
        for name, copy in (
            (self.tr("Copiar la imagen"), True),
            (self.tr("Guardar la imagen…"), False),
        ):
            menu.addAction(name).triggered.connect(
                lambda _checked=False, c=copy: self.take_image(found, c)
            )

    def _shape_menu(self, menu: QMenu, item, where: QPoint) -> None:
        """What the right button adds for what can change its shape: a corner
        more or less, or the arrow of a text."""
        order = self._order_of(item)
        size = self._page_size(item.page)
        _, x, y = self._page_point(where, item.page)
        if isinstance(order, notes.AddTextBox):
            change = arrange.with_arrow_changed(order, size)
            name = self.tr("Ponerle una flecha")
            if order.tip is not None:
                name = self.tr("Quitar la flecha y el recuadro")
            menu.addAction(name).triggered.connect(lambda _checked=False: self._do(change))
            return
        if isinstance(order, measures.AddMeasure):
            menu.addAction(self.tr("Ponerle nombre…")).triggered.connect(
                lambda _checked=False: self.measure_tool.title_wanted.emit(item)
            )
            for name, times in (
                (self.tr("Número más grande"), 1.25),
                (self.tr("Número más pequeño"), 0.8),
            ):
                sized = arrange.with_number_sized(order, times)
                bigger = menu.addAction(name)
                bigger.setEnabled(sized is not None)
                bigger.triggered.connect(
                    lambda _checked=False, c=sized, t=times: self.measure_tool.resize(c, t)
                )
        elif not isinstance(order, drawing.AddPath):
            return
        side = arrange.side_near(order, (x, y), (PICK_REACH + 4) / self._zoom + order.width)
        corner = arrange.corner_near(order, (x, y), HANDLE_REACH / self._zoom)
        if corner is None and side is not None:
            menu.addAction(self.tr("Añadir un punto aquí")).triggered.connect(
                lambda _checked=False: self._do(arrange.with_corner(order, side, (x, y), size))
            )
        fewer = arrange.without_corner(order, corner) if corner is not None else None
        if fewer is not None:
            menu.addAction(self.tr("Quitar este punto")).triggered.connect(
                lambda _checked=False: self._do(fewer)
            )

    def context_menu(self, where: QPoint) -> QMenu:
        """What the right button offers at a place of the window."""
        menu = QMenu(self)
        if self.path_tool.active:
            self.path_tool.fill_menu(menu)
            return menu
        if self._markup_tool == FORM_TOOL:
            self.form_menu(menu, where)
            return menu
        if self._markup_tool == IMAGE_TOOL:
            found = self._image_under(where)
            if found is not None:
                self.pick_image(found)
                menu.addAction(self.tr("Sustituir la imagen…")).triggered.connect(
                    lambda _checked=False: self.image_swap_wanted.emit()
                )
                menu.addAction(self.tr("Quitar la imagen")).triggered.connect(
                    lambda _checked=False: self.remove_picked_image()
                )
                self._take_image_menu(menu, found)
                menu.addSeparator()
        if self._markup_tool == PARAGRAPH_TOOL:
            self.paragraph_tool.fill_menu(menu, where)
        if self._markup_tool == RULES_TOOL:
            self.shape_tool.fill_menu(menu, where)
        self._link_menu(menu, where)
        field = self.field_under(where) if not self._markup_tool else None
        if field is not None and not field.read_only and field.kind in (TEXT, COMBO):
            profiles = self.my_data_items()
            mine = menu.addMenu(self.tr("Poner mis datos"))
            mine.setEnabled(bool(profiles))
            for title, data in profiles:
                # With several profiles, each is a menu of its own.
                place = mine.addMenu(title) if len(profiles) > 1 else mine
                for name, value in data:
                    if field.kind == COMBO and not field.editable:
                        value = choice_for(value, field.choices)
                        if value is None:
                            continue
                    place.addAction(f"{name}: {value}").triggered.connect(
                        lambda _checked=False, v=value: self.fill(field, v)
                    )
        if field is not None:
            self.form_menu_wanted.emit(menu)
            menu.addSeparator()
        note = self.note_under(where)
        if note is not None:
            is_note = note.kind == NOTE
            if note.thread and not note.adoptable:
                name = self.tr("Leer y responder…")
            elif note.ours or note.adoptable:
                name = self.tr("Editar la nota…") if is_note else self.tr("Editar el texto…")
            else:
                name = self.tr("Leer la nota…") if is_note else self.tr("Leer el texto…")
            menu.addAction(name).triggered.connect(
                lambda _checked=False: self.open_note(note, where)
            )
            if note.adoptable:
                menu.addAction(self.tr("Responder…")).triggered.connect(
                    lambda _checked=False: self.open_conversation(note, where)
                )
            remove = menu.addAction(
                self.tr("Borrar la nota") if is_note else self.tr("Borrar el texto")
            )
            remove.setEnabled(note.removable)
            remove.triggered.connect(lambda _checked=False: self.remove_note(note))
            menu.addAction(self.tr("Enlazar a…")).triggered.connect(
                lambda _checked=False: self.ask_link(note)
            )
        item = self.item_under(where)
        if item is not None:
            self.pick(item)
            if note is None and self._can_say(item):
                name = (
                    self.tr("Leer o cambiar el comentario…")
                    if item.comment
                    else self.tr("Escribir un comentario…")
                )
                menu.addAction(name).triggered.connect(
                    lambda _checked=False: self.open_comment(item, where)
                )
            elif note is None and item.thread:
                name = (
                    self.tr("Leer el comentario y responder…")
                    if self._comment_of(item)
                    else self.tr("Responder…")
                )
                menu.addAction(name).triggered.connect(
                    lambda _checked=False: self.open_conversation(item, where)
                )
            if arrange.can_move(item.order()):
                menu.addAction(self.tr("Copiar la anotación")).triggered.connect(
                    lambda _checked=False: self.copy_picked()
                )
                menu.addAction(self.tr("Duplicar")).triggered.connect(
                    lambda _checked=False: self.duplicate_picked()
                )
            self._shape_menu(menu, item, where)
            if isinstance(self._order_of(item), pictures.AddPicture):
                menu.addAction(self.tr("Girar")).triggered.connect(
                    lambda _checked=False: self.turn_picked()
                )
            if arrange.look_of(self._order_of(item)):
                menu.addMenu(self.look_menu(menu))
            if note is None:
                name = (
                    self.tr("Borrar la marca")
                    if item.kind in MARKUP_KINDS
                    else self.tr("Borrar el dibujo")
                    if item.kind == INK
                    else self.tr("Borrar la imagen")
                    if item.kind == drawing.PICTURE and item.image
                    else self.tr("Borrar la firma")
                    if item.kind == drawing.PICTURE
                    else self.tr("Borrar la anotación")
                    if item.kind == OTHER
                    else self.tr("Borrar la medida")
                    if item.kind in drawing.MEASURES
                    else self.tr("Borrar la forma")
                )
                menu.addAction(name).triggered.connect(lambda _checked=False: self.remove_picked())
        if self.can_paste() and self._point_on_page(where) is not None:
            menu.addAction(self.tr("Pegar aquí")).triggered.connect(
                lambda _checked=False: self.paste_wanted(where)
            )
        if not menu.isEmpty():
            menu.addSeparator()
        if self.has_selection:
            menu.addAction(self.tr("Copiar")).triggered.connect(self.copy_selection)
        menu.addAction(self.tr("Seleccionar todo")).triggered.connect(self.select_all)
        found = self.image_to_take(where) if not self._markup_tool else None
        if found is not None:
            self._take_image_menu(menu, found)
        menu.addSeparator()
        if self.has_selection:  # without it, only what can be used is offered
            for kind, name in (
                (HIGHLIGHT, self.tr("Resaltar")),
                (UNDERLINE, self.tr("Subrayar")),
                (SQUIGGLY, self.tr("Subrayado ondulado")),
                (STRIKEOUT, self.tr("Tachar")),
            ):
                menu.addAction(name).triggered.connect(
                    lambda _checked=False, k=kind: self.mark_selection(k)
                )
            menu.addAction(self.tr("Enlazar a…")).triggered.connect(
                lambda _checked=False: self.ask_link()
            )
        correct = menu.addAction(self.tr("Editar texto"))
        correct.triggered.connect(lambda _checked=False: self.correction_wanted.emit())
        here = self._point_on_page(where)
        if here is not None and item is None and not self._markup_tool:
            menu.addAction(self.tr("Poner aquí un globo con flecha")).triggered.connect(
                lambda _checked=False: self.start_callout(here[0], here[1:], None, where)
            )
        if self.has_selection:
            menu.addAction(self.tr("Traducir")).triggered.connect(
                lambda _checked=False: self.translation_wanted.emit()
            )
        aloud = menu.addAction(
            self.tr("Leer en voz alta lo seleccionado")
            if self.has_selection
            else self.tr("Leer en voz alta desde aquí")
        )
        aloud.setEnabled(self.page_count > 0)
        start = None if self.has_selection else self._letter_near(where)
        aloud.triggered.connect(lambda _checked=False: self.read_aloud_wanted.emit(start))
        words = menu.addAction(self.tr("Contar palabras…"))
        words.setEnabled(self.page_count > 0)
        words.triggered.connect(lambda _checked=False: self.count_wanted.emit())
        menu.addSeparator()
        undo = menu.addAction(self.tr("Deshacer"))
        undo.setEnabled(self.can_undo)
        undo.triggered.connect(self.undo)
        return menu

    def wheelEvent(self, event) -> None:  # noqa: N802
        self._fling.stop()
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            # A mouse wheel sends whole notches (120); a touchpad pinch and fine
            # wheels send many small movements. The zoom follows the amount moved,
            # so a notch is one step whether it arrives whole or in pieces.
            moved = event.angleDelta().y()
            if moved:
                self.zoom_around(ZOOM_STEP ** (moved / WHEEL_NOTCH), event.position())
            event.accept()
            return
        super().wheelEvent(event)

    def actionEvent(self, event) -> None:  # noqa: N802
        """The keys of the document also answer while the reading cursor has
        the keyboard (R highlights what was selected with Mayús+arrows)."""
        super().actionEvent(event)
        if not hasattr(self, "reader"):
            return
        if event.type() == QEvent.Type.ActionAdded:
            self.reader.addAction(event.action())
        elif event.type() == QEvent.Type.ActionRemoved:
            self.reader.removeAction(event.action())

    def _reader_key(self, event) -> bool:
        """Keys that belong to the page before the reading cursor: those of
        a picked annotation or of a form field."""
        if self._field_focus is not None and self._field_key(event):
            return True
        return self.picked_item() is not None and self._picked_key(event)

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        if self.reading_cursor and self.field_editor is None:
            self.reader.setFocus()  # the keys move through the text

    def keyPressEvent(self, event) -> None:  # noqa: N802
        bar = self.verticalScrollBar()
        key = event.key()
        if self._field_focus is not None and self._field_key(event):
            return
        if self.path_tool.key(event):
            return
        if self._markup_tool == FORM_TOOL and self.form_designer.key(event):
            return
        if self.picked_item() is not None and self._picked_key(event):
            return
        if self.picked_image() is not None and self._image_key(event):
            return
        if self._markup_tool == RULES_TOOL and self.shape_tool.key(event):
            return
        if key in (Qt.Key.Key_PageDown, Qt.Key.Key_Space, Qt.Key.Key_PageUp) and (
            self._fit is Fit.PAGE and self._tops
        ):
            # «Ver página entera» reads page by page (or two by two): the
            # keys go to the next whole page, never half of it.
            self._turn_page(-1 if key == Qt.Key.Key_PageUp else 1)
        elif key in (Qt.Key.Key_PageDown, Qt.Key.Key_Space):
            bar.setValue(bar.value() + bar.pageStep() - 40)
        elif key == Qt.Key.Key_PageUp:
            bar.setValue(bar.value() - bar.pageStep() + 40)
        elif key == Qt.Key.Key_Home:
            bar.setValue(0)
        elif key == Qt.Key.Key_End:
            bar.setValue(bar.maximum())
        elif key == Qt.Key.Key_Down:
            bar.setValue(bar.value() + bar.singleStep())
        elif key == Qt.Key.Key_Up:
            bar.setValue(bar.value() - bar.singleStep())
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._markup_tool == PLACE_TOOL:
            self.put_certificate_in_corner()
        elif key == Qt.Key.Key_Escape and self._sketch is not None:
            self._sketch = None  # what was being drawn is dropped
            self._sketch_pressures = None
            self.viewport().update()
        elif key == Qt.Key.Key_Escape and self.has_selection:
            self.clear_selection()
        elif key == Qt.Key.Key_Escape and self._markup_tool:
            self.set_markup_tool("")  # put the marker down
        elif key == Qt.Key.Key_Escape and self._review:
            self.set_review(False)
        else:
            super().keyPressEvent(event)

    def _picked_key(self, event) -> bool:
        """What the keys do while an annotation is picked. False: not one of them."""
        key = event.key()
        step = BIG_NUDGE if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else NUDGE
        # As the page is seen; a turned view turns the arrows with it.
        seen = {
            Qt.Key.Key_Left: (-step, 0.0),
            Qt.Key.Key_Right: (step, 0.0),
            Qt.Key.Key_Up: (0.0, -step),
            Qt.Key.Key_Down: (0.0, step),
        }
        turn = {0: lambda x, y: (x, y), 90: lambda x, y: (y, -x)}
        turn |= {180: lambda x, y: (-x, -y), 270: lambda x, y: (-y, x)}
        moves = {arrow: turn[self._rotation](*way) for arrow, way in seen.items()}
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_picked()
        elif key == Qt.Key.Key_Escape:
            self._grab = None
            self.pick(None)
        elif (
            key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2)
            and self._words_button_of(self.picked_item(), self._picked_order())[0]
        ):
            self.open_words_of_picked()  # Intro on a text: write in it
        elif key in moves and arrange.can_move(self.picked_item().order()):
            self.move_picked(*moves[key])
        else:
            return False
        return True

    def show_box(self, page: int, box) -> None:
        """Scroll until a box of a page (as shown) is seen, in the middle of
        the window; not at all if it is already seen whole."""
        if not 0 <= page < self.page_count:
            return
        zoom = self._render_zoom()
        x0, y0, x1, y1 = self._shown_rect(page, box)
        top, bottom = self._tops[page] + y0 * zoom, self._tops[page] + y1 * zoom
        height = self._to_pixels(self.viewport().height())
        if top < self._scroll_y() or bottom > self._scroll_y() + height:
            middle = self._to_units((top + bottom - height) / 2)
            self.verticalScrollBar().setValue(middle)

    def scroll_to_page(self, page: int) -> None:
        """Put the top of ``page`` (counting from 0) at the top of the window."""
        if 0 <= page < self.page_count:
            gap = self._to_pixels(PAGE_GAP) // 2
            self.verticalScrollBar().setValue(self._to_units(self._tops[page] - gap))


def _same_view(one: tuple[int, float], other: tuple[int, float]) -> bool:
    return one[0] == other[0] and abs(one[1] - other[1]) < 2  # points


def _breaks_signatures(order) -> bool:
    """Whether a change of this kind touches what a signature with a
    certificate covers (see ``PdfView.breaks_signatures``)."""
    if isinstance(order, Together):
        return any(map(_breaks_signatures, order.orders))
    return isinstance(
        order,
        (
            margins.AddMargin,
            attachments.AddAttachment,
            attachments.RemoveAttachment,
            layers.SetLayers,
            page_marks.PageMarks,
            sheets.InsertSheet,
            AddTextLayer,
            bookmarks.AddBookmark,
            outline_orders.AddSection,
            outline_orders.ChangeSection,
            outline_orders.MoveSection,
            outline_orders.RemoveSection,
            split_pages.SplitPages,
            page_orders.RotatePages,
            page_orders.MovePages,
            page_orders.DeletePages,
            page_orders.InsertPages,
            page_orders.ReplacePages,
            redaction.CoverData,
            text_edit.ChangeText,
            paragraphs.EditParagraph,
            properties.SetInfo,
            crop.CropPages,
            page_size.ResizePages,
            page_images.ChangeImage,
            page_shapes.ChangeShapes,
            form_design.AddField,
            form_design.RemoveField,
            form_design.MoveField,
            form_design.EditField,
        ),
    )


def _only_annotations(order) -> bool:
    """Whether an order leaves what the pages themselves draw as it was."""
    if isinstance(order, Together):
        return all(_only_annotations(one) for one in order.orders)
    return isinstance(
        order,
        (
            notes.Replace,
            notes.Remove,
            notes.AddNote,
            notes.AddTextBox,
            AddMarkup,
            drawing.AddInk,
            drawing.AddShape,
            drawing.AddPath,
            pictures.AddPicture,
            measures.AddMeasure,
            measures.SetScale,
        ),
    )


def _too_big_to_undo_after_saving(order) -> bool:
    """Taking away something of another program of which no copy could be kept."""
    taken = getattr(order, "order", None)
    return isinstance(order, notes.Remove) and getattr(taken, "too_big", False)
