"""The program's own icons and logo.

Every icon is a small line drawing written here as SVG, drawn for this
program (no icon library is used). They have no colour of their own: they are
painted with the colours of the current appearance, so they always match the
light or dark theme, and they stay sharp at any screen scale.
"""

from PySide6.QtCore import QByteArray, QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer

from app.ui import theme

_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{colour}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
    "{body}</svg>"
)

_MAGNIFIER = '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>'
_SHEET = (
    '<path d="M13 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9.5z"/>'
    '<path d="M13 3.5V8a1.5 1.5 0 0 0 1.5 1.5H19"/>'
)
_MARKER_PEN = '<path d="M14.5 4.5l5 5L11 18H6v-5z"/><path d="M6 18l-2.5 2.5M12 21h8"/>'
_GRID = (
    '<rect x="4" y="4" width="7" height="7" rx="1.5"/>'
    '<rect x="13" y="4" width="7" height="7" rx="1.5"/>'
    '<rect x="4" y="13" width="7" height="7" rx="1.5"/>'
    '<rect x="13" y="13" width="7" height="7" rx="1.5"/>'
)
_SIGNATURE = (
    '<path d="M3 16.5c2-4 3.5-9 5.2-9 2.2 0-.4 8.5 1.8 8.5 1.5 0 2-3.5 3.5-3.5 '
    '1.2 0 1 2.5 2.5 2.5H21"/><path d="M3 20.5h18"/>'
)

# Named after the function they stand for (see app/ui/features.py).
ICONS: dict[str, str] = {
    # Leer
    "open": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    ),
    "search": _MAGNIFIER,
    "help": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6"/>'
        '<path d="M12 17.2v.1"/>'
    ),
    "zoom_in": _MAGNIFIER + '<path d="M11 8.5v5M8.5 11h5"/>',
    "zoom_out": _MAGNIFIER + '<path d="M8.5 11h5"/>',
    "fit_comfortable": (
        '<rect x="5.5" y="3.5" width="13" height="17" rx="1.5"/>'
        '<path d="M9 9.5h6M9 12.5h6M9 15.5h3.5"/>'
    ),
    "fit_width": (
        '<path d="M3.5 5v14M20.5 5v14M7.5 12h9M10 9.5L7.5 12l2.5 2.5M14 9.5l2.5 2.5-2.5 2.5"/>'
    ),
    "fit_page": (
        '<rect x="6.5" y="3.5" width="11" height="17" rx="1.5"/>'
        '<path d="M2.5 7V3.5H5M21.5 7V3.5H19M2.5 17v3.5H5M21.5 17v3.5H19"/>'
    ),
    "rotate_view": ('<path d="M19.5 12a7.5 7.5 0 1 1-2.6-5.7"/><path d="M17.5 2.5v4.3h-4.3"/>'),
    "reading_mode": (
        '<path d="M12 6.5C10 5 7 4.5 3.5 5v13c3.5-.5 6.5 0 8.5 1.5 2-1.5 5-2 8.5-1.5V5'
        'C17 4.5 14 5 12 6.5z"/><path d="M12 6.5v13"/>'
    ),
    "only_text": (
        '<path d="M4 7V5h9v2M8.5 5v14M6.5 19h4"/><path d="M15 10h5.5M15 14h5.5M15 18h5.5"/>'
    ),
    "auto_scroll": ('<path d="M5 3.5h14M5 7.5h14"/><path d="M12 11v9.5M8 16.5l4 4 4-4"/>'),
    "word_count": (
        '<path d="M4 5h16M4 9.5h10"/><path d="M8.5 13.5L7 20.5M13.5 13.5L12 20.5'
        'M5.5 15.7h10M5 18.4h10"/>'
    ),
    "fullscreen": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "go_to_page": (
        '<path d="M6.5 3.5h7l4 4v13h-11z"/><path d="M9.5 14h5M12.5 11.5l2.5 2.5-2.5 2.5"/>'
    ),
    "snapshot": (
        '<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8'
        'M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/>'
        '<circle cx="12" cy="12" r="3"/>'
    ),
    "copy": (
        '<rect x="8.5" y="8.5" width="11" height="12" rx="1.5"/>'
        '<path d="M15.5 8.5v-3a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 5.5v9"/>'
        '<path d="M4.5 14.5A1.5 1.5 0 0 0 6 16h2.5"/>'
    ),
    "properties": (
        '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5"/><circle cx="12" cy="7.8" r=".6"/>'
    ),
    "go_back": '<path d="M19.5 12H5M11 6l-6 6 6 6"/>',
    "go_forward": '<path d="M4.5 12H19M13 6l6 6-6 6"/>',
    "reopen_tab": (
        '<path d="M4 18V9.5A1.5 1.5 0 0 1 5.5 8H10l1.5-2H18.5A1.5 1.5 0 0 1 20 7.5V18"/>'
        '<path d="M9 14.5a3 3 0 1 0 1-2.2"/><path d="M9 10.5v2.3h2.3"/>'
    ),
    # Commands of the menu that the finder (Ctrl+K) shows.
    "settings": (
        '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="7"/>'
        '<path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8'
        'M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"/>'
    ),
    "versions": '<circle cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>',
    "check_updates": '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19.5h14"/>',
    "support": (
        '<path d="M12 19.5s-7.5-4.6-7.5-10.1A4.1 4.1 0 0 1 12 7.1a4.1 4.1 0 0 1 7.5 2.3'
        'c0 5.5-7.5 10.1-7.5 10.1z"/>'
    ),
    "more_tools": (
        '<circle cx="6" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/>'
        '<circle cx="18" cy="12" r="1.3"/>'
    ),
    "convert": ('<path d="M4 8h13l-3.5-3.5M20 16H7l3.5 3.5"/>'),
    "two_pages": (
        '<rect x="3" y="5" width="8" height="14" rx="1"/>'
        '<rect x="13" y="5" width="8" height="14" rx="1"/>'
    ),
    "minus": '<path d="M6 12h12"/>',
    "plus": '<path d="M12 6v12M6 12h12"/>',
    "outline": (
        '<path d="M4 6h16M9 12h11M9 18h11"/>'
        '<circle cx="5" cy="12" r=".7"/><circle cx="5" cy="18" r=".7"/>'
    ),
    "edit_outline": (
        '<path d="M4 6h16M9 12h5M9 18h3"/><circle cx="5" cy="12" r=".7"/>'
        '<circle cx="5" cy="18" r=".7"/><path d="M15 18.8l5-5 1.7 1.7-5 5-2.2.5z"/>'
    ),
    "thumbnails": _GRID,
    "save": ('<path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4"/><path d="M8 20v-6h8v6"/>'),
    "save_as": (
        '<path d="M12 20H5V4h11l3 3v5"/>'
        '<path d="M8 4v5h7V4"/>'
        '<path d="M14 20l.5-2.5 5-5 2 2-5 5z"/>'
    ),
    "print": (
        '<path d="M7 9V4h10v5"/>'
        '<path d="M7 17H6a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-1"/>'
        '<path d="M7 14h10v6H7z"/>'
    ),
    "layers": (
        '<path d="M12 3.5l9 4.8-9 4.8-9-4.8z"/><path d="M4.5 12.2L12 16.2l7.5-4"/>'
        '<path d="M4.5 16L12 20l7.5-4"/>'
    ),
    "task_list": (
        '<path d="M10 6h10"/><path d="M10 12h10"/><path d="M10 18h10"/>'
        '<path d="M3.5 6l1.5 1.5L7.5 5"/><path d="M3.5 12l1.5 1.5L7.5 11"/>'
        '<path d="M3.5 18l1.5 1.5L7.5 17"/>'
    ),
    "print_poster": (
        '<path d="M4 3h16v18H4z"/><path d="M12 3v18M4 12h16"/>'
        '<path d="M7 17.5l3.5-4 3.5 4.5 2-2 2 2"/>'
    ),
    "translate": (
        '<path d="M3 5h10M8 3v2M5 5c0 4 3 7 7 8M11 5c-1 4-4 7-8 8"/>'
        '<path d="M13 21l4-10 4 10M14.5 17h5"/>'
    ),
    "read_aloud": (
        '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/>'
        '<path d="M15.5 9a4.2 4.2 0 0 1 0 6M18 6.5a7.8 7.8 0 0 1 0 11"/>'
    ),
    "play": '<path d="M8 5.5v13l10.5-6.5z"/>',
    "pause": '<path d="M9 6v12M15 6v12"/>',
    "previous_paragraph": '<path d="M18 6.5v11L9.5 12zM6 6.5v11"/>',
    "next_paragraph": '<path d="M6 6.5v11l8.5-5.5zM18 6.5v11"/>',
    "email": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.5 6.5L12 13l8.5-6.5"/>',
    # Anotar
    "undo": '<path d="M8 5L4 9l4 4"/><path d="M4 9h10a5 5 0 0 1 0 10h-3"/>',
    "redo": '<path d="M16 5l4 4-4 4"/><path d="M20 9H10a5 5 0 0 0 0 10h3"/>',
    "highlight": _MARKER_PEN,
    "underline": '<path d="M7 4v7a5 5 0 0 0 10 0V4M5 20h14"/>',
    "squiggly": (
        '<path d="M7 4v7a5 5 0 0 0 10 0V4"/>'
        '<path d="M4 20.5q1.35-3 2.7 0t2.7 0 2.7 0 2.7 0 2.7 0 2.5 0"/>'
    ),
    "strikeout": (
        '<path d="M4 12h16"/>'
        '<path d="M16.5 7.8C16 5.8 14.3 4.5 12 4.5c-2.5 0-4.3 1.3-4.3 3.3 0 .7.2 1.3.6 1.8"/>'
        '<path d="M7.3 16.2c.5 2 2.2 3.3 4.7 3.3 2.7 0 4.5-1.3 4.5-3.4 0-.4-.1-.8-.2-1.1"/>'
    ),
    "note": (
        '<path d="M5 4h14a1 1 0 0 1 1 1v9l-6 6H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/>'
        '<path d="M20 14h-5a1 1 0 0 0-1 1v5"/><path d="M8 9h8M8 13h3"/>'
    ),
    "text_box": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M9 9.5h6M12 9.5V15"/>',
    "callout": (
        '<rect x="8" y="3.5" width="13" height="10" rx="1.5"/><path d="M11.5 8.5h6"/>'
        '<path d="M8 9.5L3.5 20M3.2 15.2l.3 4.8 4-2.8"/>'
    ),
    "draw": ('<path d="M4 20l1-4.5L16.5 4a2.1 2.1 0 0 1 3 3L8.5 19z"/><path d="M14.5 6l3.5 3.5"/>'),
    "shapes": (
        '<rect x="3.5" y="10.5" width="10" height="10" rx="1.5"/><circle cx="15.5" cy="8.5" r="5"/>'
    ),
    "measure": (
        '<rect x="2.5" y="8" width="19" height="8.5" rx="1.2"/>'
        '<path d="M6.5 8v3.2M10.2 8v4.6M13.9 8v3.2M17.6 8v4.6"/>'
    ),
    "eraser": (
        '<path d="M8.5 20L4 15.5a1.5 1.5 0 0 1 0-2.1l9-9a1.5 1.5 0 0 1 2.1 0l5 5a1.5 '
        '1.5 0 0 1 0 2.1L12.5 20z"/><path d="M9 9l6.5 6.5M8.5 20H20"/>'
    ),
    "bookmark": '<path d="M7 4h10a1 1 0 0 1 1 1v15l-6-4-6 4V5a1 1 0 0 1 1-1z"/>',
    "hide_annotations": (
        '<path d="M3 12s3.3-6 9-6c1.6 0 3 .5 4.2 1.2M21 12s-3.3 6-9 6c-1.6 0-3-.5-4.2-1.2"/>'
        '<circle cx="12" cy="12" r="2.5"/><path d="M4.5 19.5l15-15"/>'
    ),
    "go_to_article": (
        '<path d="M5 4.5V11a3 3 0 0 0 3 3h11"/><path d="M15 10l4 4-4 4"/><path d="M5 19.5h6"/>'
    ),
    "ocr": (
        '<path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2'
        'M8 20H6a2 2 0 0 1-2-2v-2"/><path d="M9 9.5h6M12 9.5V15"/>'
    ),
    "ocr_again": (
        '<path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M8 20H6a2 2 0 0 1-2-2v-2"/>'
        '<path d="M9 9.5h6M12 9.5V14"/><path d="M20 15a4 4 0 1 1-1.2-2.8M19 10.5v2.2h-2.2"/>'
    ),
    "annotations": (
        '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M11 9h6M11 15h6"/>'
        '<circle cx="7.5" cy="9" r=".8"/><circle cx="7.5" cy="15" r=".8"/>'
    ),
    "review": (
        '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/>'
        '<circle cx="12" cy="12" r="3"/><path d="M4.5 4l15 16"/>'
    ),
    "library": (
        '<path d="M4.5 4h3v16h-3zM9.5 4h3v16h-3z"/><path d="M14.5 5.2l2.9-.8 3.6 14.4-2.9.8z"/>'
    ),
    "add_image": (
        '<rect x="3" y="4" width="13" height="13" rx="1.5"/><circle cx="7.5" cy="8.5" r="1.2"/>'
        '<path d="M3 14l3.5-3.5L13 17M19 14v7M15.5 17.5h7"/>'
    ),
    "link": (
        '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
        '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>'
    ),
    "beside": (
        '<rect x="3" y="4" width="8" height="16" rx="1.5"/>'
        '<rect x="13" y="4" width="8" height="16" rx="1.5"/><path d="M5.5 8h3M15.5 8h3"/>'
    ),
    "summary": (
        '<path d="M14 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8.5z"/>'
        '<path d="M14 3.5v5h5M8.5 12h7M8.5 15.5h4"/><path d="M8.5 8.5h2.5"/>'
    ),
    "clean_copy": (
        '<path d="M14 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8.5z"/>'
        '<path d="M14 3.5v5h5"/><path d="M9 16l2-2 1.5 1.5L16 12"/>'
    ),
    "margins": (
        '<rect x="4" y="3.5" width="16" height="17" rx="2"/>'
        '<path d="M15 4.5v15" stroke-dasharray="1.5 2.8"/><path d="M7 8h5M7 12h5M7 16h3"/>'
    ),
    "insert_sheet": _SHEET + '<path d="M12 12.5v5M9.5 15h5"/>',
    # Rellenar y firmar
    "fill_form": (
        '<rect x="4" y="3.5" width="16" height="17" rx="2"/>'
        '<rect x="7.5" y="7.5" width="9" height="3.5" rx="1"/><path d="M7.5 15h6"/>'
    ),
    "clear_form": (
        '<path d="M13 20.5H6a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2V13"/>'
        '<rect x="7.5" y="7.5" width="9" height="3.5" rx="1"/>'
        '<path d="M16 16l5 5M21 16l-5 5"/>'
    ),
    "export_form": (
        '<path d="M12 20.5H6a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2V11"/>'
        '<rect x="7.5" y="7.5" width="9" height="3.5" rx="1"/>'
        '<path d="M14 17.5h7M18.5 15l2.5 2.5-2.5 2.5"/>'
    ),
    "import_form": (
        '<path d="M12 20.5H6a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2V11"/>'
        '<rect x="7.5" y="7.5" width="9" height="3.5" rx="1"/>'
        '<path d="M21 17.5h-7M16.5 15L14 17.5l2.5 2.5"/>'
    ),
    "create_form": (
        '<rect x="3.5" y="3.5" width="12" height="15" rx="1.5"/>'
        '<path d="M6.5 7.5h6M6.5 11h3"/><rect x="6.5" y="14" width="3" height="2" rx=".4"/>'
        '<path d="M18 12v8M14 16h8"/>'
    ),
    "type_text": ('<path d="M4 6.5V5h10v1.5M9 5v12M7 17h4"/><path d="M17.5 9v11M16 9h3M16 20h3"/>'),
    "my_data": (
        '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.5" cy="10.5" r="2"/>'
        '<path d="M5.5 16c.5-1.7 1.6-2.5 3-2.5s2.5.8 3 2.5M14.5 10h4M14.5 14h3"/>'
    ),
    "my_data_edit": (
        '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.5" cy="10.5" r="2"/>'
        '<path d="M5.5 16c.5-1.7 1.6-2.5 3-2.5s2.5.8 3 2.5M14 15.5l4.5-4.5 1.5 1.5-4.5 4.5H14z"/>'
    ),
    "fill_series": (
        '<rect x="7" y="3.5" width="13" height="15" rx="1.5"/>'
        '<path d="M4 7v11.5A2 2 0 0 0 6 20.5h10M10 8h7M10 11.5h7M10 15h4"/>'
    ),
    "stamps": (
        '<path d="M9.5 10.5V7a2.5 2.5 0 0 1 5 0v3.5"/>'
        '<path d="M9.5 10.5l-3 2.5a2 2 0 0 0-.8 1.6V16h12.6v-1.4a2 2 0 0 0-.8-1.6'
        'l-3-2.5"/><path d="M5 20h14"/>'
    ),
    "company_stamp": (
        '<rect x="3.5" y="5" width="17" height="14" rx="3"/>'
        '<circle cx="12" cy="12" r="4"/><path d="M10.3 12h3.4"/>'
    ),
    "received": (
        '<rect x="3.5" y="6" width="17" height="12" rx="2"/><path d="M7 10h10M8 14h3M13 14h3"/>'
    ),
    "sign_drawn": _SIGNATURE,
    "initials_everywhere": (
        '<rect x="3" y="3" width="11" height="14" rx="1.5"/>'
        '<path d="M17 7h2.5A1.5 1.5 0 0 1 21 8.5V19.5A1.5 1.5 0 0 1 19.5 21H10a1.5 1.5 0 0 1'
        '-1.5-1.5V20"/><path d="M6 13c1-2 1.8-4 2.6-4 1 0-.2 3.5.8 3.5.7 0 1-1.3 1.6-1.3"/>'
    ),
    "my_signature": (
        '<path d="M3 14.5c2-4 3.5-8 5-8 2 0-.4 7.5 1.6 7.5 1.4 0 1.8-3 3.2-3"/>'
        '<path d="M3 20.5h9M14 19.5l5.5-5.5 1.5 1.5-5.5 5.5H14z"/>'
    ),
    "sign_certificate": (
        '<circle cx="12" cy="9" r="5.5"/><path d="M8.5 13.5L7 21l5-2.5 5 2.5-1.5-7.5"/>'
        '<path d="M9.8 9l1.6 1.6 2.9-3"/>'
    ),
    "sign_close": (
        '<circle cx="9.5" cy="8.5" r="5"/><path d="M6.5 12.5L5 20l4.5-2.3"/>'
        '<path d="M7.5 8.5l1.5 1.5 2.6-2.7"/>'
        '<rect x="12.5" y="15" width="8.5" height="6" rx="1"/>'
        '<path d="M14.5 15v-1.5a2.2 2.2 0 0 1 4.5 0V15"/>'
    ),
    "sign_many": (
        '<rect x="7" y="3" width="11" height="14" rx="1.5"/>'
        '<path d="M4 6.5V19.5A1.5 1.5 0 0 0 5.5 21H14"/>'
        '<circle cx="12.5" cy="9" r="2.6"/><path d="M11 11.2l-.7 3.3 2.2-1.1 2.2 1.1-.7-3.3"/>'
    ),
    "check_signatures": (
        '<path d="M12 3l7.5 3v5.5c0 4.5-3.2 8-7.5 9.5-4.3-1.5-7.5-5-7.5-9.5V6z"/>'
        '<path d="M8.8 12l2.3 2.3 4.2-4.3"/>'
    ),
    # Organizar
    "pages": (
        '<rect x="8" y="3.5" width="12" height="14" rx="2"/>'
        '<path d="M5 7.5a2 2 0 0 0-1 1.7v9.3a2 2 0 0 0 2 2h8.5a2 2 0 0 0 1.7-1"/>'
    ),
    "remove_blank_pages": ('<path d="M6 3h9l3 3v15H6z"/><path d="M9.5 11.5l5 5M14.5 11.5l-5 5"/>'),
    "interleave_pages": (
        '<path d="M4 6h7M4 12h7M4 18h7"/><path d="M14 9h6M14 15h6"/><path d="M11 6l3 3M11 12l3 3"/>'
    ),
    "split_pages": (
        '<rect x="3" y="5" width="18" height="14" rx="1.5"/>'
        '<path d="M12 3v3M12 8.5v2.5M12 13.5v2.5M12 18.5v2.5"/>'
    ),
    "duplicate_pages": (
        '<rect x="8" y="3" width="12" height="15" rx="1.5"/>'
        '<path d="M5 7v12a2 2 0 0 0 2 2h9M14 7.5v6M11 10.5h6"/>'
    ),
    "copy_pages": (
        '<rect x="8" y="3" width="12" height="15" rx="1.5"/><path d="M5 7v12a2 2 0 0 0 2 2h9"/>'
    ),
    "paste_pages": (
        '<path d="M9 4h6v3H9z"/><path d="M15 5h3v16H6V5h3"/><path d="M12 10v7M9 14l3 3 3-3"/>'
    ),
    "replace_pages": (
        '<path d="M5 4h7v9H5z"/><path d="M12 11h7v9h-7z"/>'
        '<path d="M15 4h3v3M18 4l-3 3M9 20H6v-3M6 20l3-3"/>'
    ),
    "resize_pages": (
        '<rect x="3" y="3" width="11" height="15" rx="1"/>'
        '<path d="M14 10h6v11H8v-3M16 18l4 3M16 21h4v-3"/>'
    ),
    "crop_pages": '<path d="M7 3v14h14"/><path d="M3 7h14v14"/>',
    "turn_left": '<path d="M4 11.5A8 8 0 1 1 6.3 17.7"/><path d="M4 5v6.5h6.5"/>',
    "mirror": '<path d="M12 3v18"/><path d="M9 6v12H3z"/><path d="M15 6v12h6z"/>',
    "upside": '<path d="M3 12h18"/><path d="M6 9h12V3z"/><path d="M6 15h12v6z"/>',
    "to_front": (
        '<rect x="7" y="7" width="13" height="13" rx="1.5" fill="{colour}" fill-opacity=".25"/>'
        '<path d="M4 14V5.5A1.5 1.5 0 0 1 5.5 4H14"/>'
    ),
    "to_back": (
        '<rect x="4" y="4" width="13" height="13" rx="1.5"/>'
        '<path d="M20 9.5v9a1.5 1.5 0 0 1-1.5 1.5h-9"/><path d="M10.5 7.5v6M8 11l2.5 2.5L13 11"/>'
    ),
    "rotate": '<path d="M20 11.5A8 8 0 1 0 17.7 17.7"/><path d="M20 5v6.5h-6.5"/>',
    "delete_pages": (
        '<path d="M4 7h16M9.5 7V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2M6.5 7l.8 11.2a2 2 0 0 0 '
        '2 1.8h5.4a2 2 0 0 0 2-1.8L17.5 7M10 11v5M14 11v5"/>'
    ),
    "merge": (
        '<path d="M5 4v3a5 5 0 0 0 5 5 2 2 0 0 1 2 2v6M19 4v3a5 5 0 0 1-5 5 2 2 0 0 0-2 2"/>'
        '<path d="M9 17.5l3 3 3-3"/>'
    ),
    "insert_pages": (
        '<rect x="4" y="3.5" width="12" height="15" rx="2"/><path d="M19 9v8M15 13h8"/>'
    ),
    "extract_pages": (
        '<rect x="3.5" y="3.5" width="11" height="14" rx="2"/>'
        '<path d="M13 13h7.5M17.5 10l3 3-3 3"/>'
    ),
    "split": (
        '<path d="M12 4v4a3 3 0 0 1-3 3 4 4 0 0 0-4 4v5M12 8a3 3 0 0 0 3 3 4 4 0 0 1 4 4v5"/>'
        '<path d="M2.5 17.5L5 20l2.5-2.5M16.5 17.5L19 20l2.5-2.5"/>'
    ),
    "new_document": _SHEET
    + '<path d="M12 10.6l1.1 2.5 2.7.2-2 1.8.6 2.7-2.4-1.5-2.4 1.5.6-2.7-2-1.8 2.7-.2z"/>',
    "photo_to_pdf": (
        '<path d="M4 8.5a2 2 0 0 1 2-2h1.5l1.5-2h6l1.5 2H18a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2'
        'H6a2 2 0 0 1-2-2z"/><circle cx="12" cy="12.5" r="3.2"/>'
    ),
    "scan": (
        '<path d="M4 11.5h16a1.5 1.5 0 0 1 1.5 1.5v4.5A1.5 1.5 0 0 1 20 19H4a1.5 1.5 0 0 1-1.5-1.5'
        'V13A1.5 1.5 0 0 1 4 11.5z"/><path d="M3.5 8.5l17-3M6.5 15.5h7"/>'
        '<circle cx="18" cy="15.5" r=".6" fill="{colour}"/>'
    ),
    "export": (
        '<path d="M12 15V4M8 8l4-4 4 4"/><path d="M5 13v5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5"/>'
    ),
    "to_powerpoint": (
        '<rect x="3.5" y="4.5" width="17" height="12" rx="1.5"/><path d="M12 16.5V20M8 20h8"/>'
        '<path d="M10 13.5v-6h2.4a1.9 1.9 0 0 1 0 3.8H10"/>'
    ),
    "to_excel": (
        '<rect x="4" y="4.5" width="16" height="15" rx="2"/>'
        '<path d="M4 9.5h16M4 14.5h16M10 4.5v15"/>'
    ),
    "extract_images": (
        '<rect x="3.5" y="4" width="14" height="11" rx="1.5"/><circle cx="7.5" cy="8" r="1.3"/>'
        '<path d="M4 13.5l4-3 3 2.5 2.5-2 3.5 3M19 12v8M16.2 17.3L19 20l2.8-2.7"/>'
    ),
    "many_files": (
        '<rect x="9" y="3" width="11" height="14" rx="1.5"/>'
        '<path d="M6.5 6v11.5A2 2 0 0 0 8.5 19.5H17M4 9v11a2 2 0 0 0 2 2h8"/>'
        '<path d="M12 10l2 2 3.5-4"/>'
    ),
    "to_word": (
        '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>'
        '<path d="M8.5 11l1.5 6 2-4.5 2 4.5 1.5-6"/>'
    ),
    "edit_images": (
        '<rect x="3" y="4" width="14" height="12" rx="1.5"/><path d="M3 13l4-4 4 4 2-2 4 4"/>'
        '<path d="M18 13.5l2.5 2.5-4.5 4.5H13.5V18z"/>'
    ),
    "edit_shapes": (  # a box with its handles, and a line
        '<rect x="5" y="5" width="11" height="8"/><path d="M4 18.5h16"/>'
        '<rect x="3.6" y="3.6" width="2.8" height="2.8" fill="currentColor"/>'
        '<rect x="14.6" y="11.6" width="2.8" height="2.8" fill="currentColor"/>'
        '<rect x="18.6" y="17.1" width="2.8" height="2.8" fill="currentColor"/>'
    ),
    "edit_text": (
        '<path d="M4 6.5h9M4 11h6M4 15.5h4"/>'
        '<path d="M17.5 6.5l2.5 2.5-7 7H10.5v-2.5z"/><path d="M4 20h16"/>'
    ),
    "replace": (  # a line of text, and an arrow round to the one that comes
        '<path d="M4 6h8M12 18h8"/><path d="M16 4.5a4 4 0 0 1 4 4V12"/>'
        '<path d="M17.5 9.8L20 12.3l2.5-2.5"/><path d="M8 19.5a4 4 0 0 1-4-4V12"/>'
        '<path d="M6.5 14.2L4 11.7l-2.5 2.5"/>'
    ),
    "redact": (
        '<path d="M5 6h14M5 18.5h9"/>'
        '<rect x="4" y="9.5" width="16" height="5.5" rx="1" fill="{colour}"/>'
    ),
    "find_data": (  # a datum covered, under the glass
        '<path d="M3 5h11M3 18.5h6"/><rect x="3" y="9" width="8" height="5" rx="1"'
        ' fill="{colour}"/><circle cx="16" cy="13" r="4.2"/><path d="M19 16.2l3 3.3"/>'
    ),
    "page_marks": (
        '<rect x="5" y="3" width="14" height="18" rx="2"/>'
        '<path d="M8.5 14.5l7-7" stroke-dasharray="2 2"/><path d="M10.5 18h3"/>'
    ),
    "prepare_send": '<path d="M21 3L10 14M21 3l-6.5 18-4.5-7-7-4.5z"/>',
    "attachments": (  # a paperclip
        '<path d="M20.5 11.5l-8.6 8.6a5.5 5.5 0 0 1-7.8-7.8l8.6-8.6a3.7 3.7 0 0 1 5.2 5.2'
        'l-8.6 8.6a1.8 1.8 0 0 1-2.6-2.6l7.9-7.9"/>'
    ),
    "compress": '<path d="M12 3v6M9 6.5l3 3 3-3M12 21v-6M9 17.5l3-3 3 3M4 12h16"/>',
    "password": (
        '<rect x="5" y="10.5" width="14" height="9.5" rx="2"/>'
        '<path d="M8 10.5V8a4 4 0 0 1 8 0v2.5M12 14.5v2"/>'
    ),
    "compare": (
        '<rect x="3.5" y="5" width="7" height="14" rx="1.5"/>'
        '<rect x="13.5" y="5" width="7" height="14" rx="1.5"/>'
        '<path d="M6 9.5h2M6 13h2M16 9.5h2M16 13h2"/>'
    ),
    # The modes
    "mode_read": (
        '<path d="M12 6.5C10.5 5 8 4.5 4 4.5V18c4 0 6.5.5 8 2 1.5-1.5 4-2 8-2V4.5'
        'c-4 0-6.5.5-8 2zM12 6.5V20"/>'
    ),
    "mode_study": _MARKER_PEN,
    "mode_fill_sign": _SIGNATURE,
    "mode_organize": _GRID,
    # Small controls
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "previous": '<path d="M6 14.5l6-6 6 6"/>',
    "menu": '<path d="M4.5 7h15M4.5 12h15M4.5 17h15"/>',
    "more": '<path d="M6 7l5 5-5 5M13 7l5 5-5 5"/>',
    "scroll_left": '<path d="M14.5 5.5L8 12l6.5 6.5"/>',
    "scroll_right": '<path d="M9.5 5.5L16 12l-6.5 6.5"/>',
    "next": '<path d="M6 9.5l6 6 6-6"/>',
}

# The logo: a papyrus scroll (the program is called Papiro PDF).
LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#5a6df0"/><stop offset="1" stop-color="#2f3da8"/>
</linearGradient>
<linearGradient id="p" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#fbf3dc"/><stop offset="1" stop-color="#f1e2b8"/>
</linearGradient>
<linearGradient id="r" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#e9d39a"/><stop offset=".5" stop-color="#fff6dc"/>
<stop offset="1" stop-color="#d7bb78"/>
</linearGradient></defs>
<rect x="3" y="3" width="58" height="58" rx="14" fill="url(#g)"/>
<rect x="17" y="15" width="30" height="34" fill="url(#p)"/>
<rect x="13" y="11" width="38" height="7" rx="3.5" fill="url(#r)"/>
<rect x="13" y="46" width="38" height="7" rx="3.5" fill="url(#r)"/>
<rect x="21" y="23" width="22" height="6" rx="1.6" fill="#ffd43b"/>
<rect x="22.5" y="25" width="19" height="2" rx="1" fill="#2f3da8"/>
<rect x="22.5" y="33" width="19" height="2" rx="1" fill="#b59a5e"/>
<rect x="22.5" y="38" width="13" height="2" rx="1" fill="#b59a5e"/>
</svg>"""

# The icon Windows shows on PDF files when this is their program: a page with
# "PDF" on it, so that the program and its documents look different.
# packaging/make_images.py turns it into packaging/documento-pdf.ico.
FILE_ICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#5a6df0"/><stop offset="1" stop-color="#2f3da8"/>
</linearGradient></defs>
<path d="M14 3h25l13 13v42a3 3 0 0 1-3 3H14a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3z"
 fill="#ffffff" stroke="#c9cde3" stroke-width="1.2"/>
<path d="M39 3v10a3 3 0 0 0 3 3h10z" fill="#dfe3f7"/>
<rect x="17" y="21" width="22" height="2" rx="1" fill="#c3c8de"/>
<rect x="17" y="26" width="28" height="2" rx="1" fill="#c3c8de"/>
<rect x="11" y="37" width="34" height="16" rx="3" fill="url(#g)"/>
<path d="M16.5 49.5v-9h3.2a2.6 2.6 0 0 1 0 5.2h-3.2
 M25 40.5v9h2.3a4.5 4.5 0 0 0 0-9zM34 49.5v-9h5M34 45h4"
 fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""

# Which colour of the appearance an icon is painted with.
TEXT, MUTED, ACCENT = "text", "muted", "accent"
PENDING = "disabled"  # a function that is not built yet

_renderers: dict[tuple[str, str], QSvgRenderer] = {}
_engines: list[QIconEngine] = []  # Qt does not keep the Python objects alive


def _renderer(name: str, colour: str) -> QSvgRenderer:
    key = (name, colour)
    if key not in _renderers:
        body = ICONS[name].replace("{colour}", colour)
        svg = _TEMPLATE.format(colour=colour, body=body)
        _renderers[key] = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    return _renderers[key]


class LineIconEngine(QIconEngine):
    """Paints one icon with the colours in use at the moment of painting."""

    def __init__(self, name: str, role: str, chosen: str = "accent") -> None:
        super().__init__()
        self.name = name
        self.role = role
        self.chosen = chosen
        _engines.append(self)

    def _colour(self, mode: QIcon.Mode, state: QIcon.State) -> str:
        c = theme.colours()
        if mode == QIcon.Mode.Disabled:
            return c.disabled
        if state == QIcon.State.On:
            return getattr(c, self.chosen)
        return getattr(c, self.role)

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        _renderer(self.name, self._colour(mode, state)).render(painter, QRectF(rect))

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.paint(painter, QRect(QPoint(0, 0), size), mode, state)
        painter.end()
        return pixmap

    def clone(self) -> QIconEngine:
        return LineIconEngine(self.name, self.role, self.chosen)


def icon(name: str, role: str = TEXT, chosen: str = "accent") -> QIcon:
    """The icon called ``name``, painted with the ``role`` colour of the theme,
    and with ``chosen`` while its button is on: a button that is on has a pale
    background, and only what is filled with the accent colour (a mode tab)
    needs "on_accent", which cannot be seen on any other background."""
    if name not in ICONS:
        raise KeyError(f"there is no icon called {name!r}")
    return QIcon(LineIconEngine(name, role, chosen))


class _MarkerIconEngine(LineIconEngine):
    """An icon with a strip under it, of the colour the tool paints with."""

    def __init__(self, name: str, role: str, strip: tuple[float, float, float]) -> None:
        super().__init__(name, role, "accent")
        self.strip = strip

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        box = QRectF(rect)
        bar = max(4.0, box.height() * 0.22)
        side = box.height() - bar
        drawing = QRectF(box.center().x() - side / 2, box.top(), side, side)
        _renderer(self.name, self._colour(mode, state)).render(painter, drawing)
        if mode == QIcon.Mode.Disabled:
            colour = QColor(theme.colours().disabled)
        else:
            colour = QColor.fromRgbF(*self.strip)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(theme.colours().border), 0.6))
        painter.setBrush(colour)
        strip = QRectF(box.left() + 1, box.bottom() - bar + 0.5, box.width() - 2, bar - 1)
        painter.drawRoundedRect(strip, 1.5, 1.5)
        painter.restore()

    def clone(self) -> QIconEngine:
        return _MarkerIconEngine(self.name, self.role, self.strip)


def marker_icon(name: str, colour: tuple[float, float, float], role: str = TEXT) -> QIcon:
    """The icon of a marking tool, showing the colour it is used with."""
    if name not in ICONS:
        raise KeyError(f"there is no icon called {name!r}")
    return QIcon(_MarkerIconEngine(name, role, colour))


def has_icon(name: str) -> bool:
    return name in ICONS


def logo_pixmap(size: int, scale: float = 1.0) -> QPixmap:
    """The logo, ``size`` points wide, sharp on a screen with ``scale``."""
    pixels = max(1, round(size * scale))
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    QSvgRenderer(QByteArray(LOGO.encode("utf-8"))).render(painter, QRectF(0, 0, pixels, pixels))
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def logo_icon() -> QIcon:
    """The logo in every size Windows asks for (title bar, task bar, Alt+Tab)."""
    result = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        result.addPixmap(logo_pixmap(size))
    return result
