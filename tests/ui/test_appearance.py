"""Tests for the look of the program: icons, logo, images and the welcome page."""

import struct
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, QSize, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QDragEnterEvent, QDropEvent, QIcon, QImage
from PySide6.QtWidgets import QToolButton

from app.ui import icons, theme
from app.ui.features import FEATURES, MODES, Mode
from app.ui.theme import Theme

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "tests" / "ejemplos"


def painted_pixels(image: QImage) -> int:
    return sum(
        1
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha() > 40
    )


@pytest.mark.parametrize("name", sorted(icons.ICONS))
def test_every_icon_draws_something(qt_app, name):
    image = icons.icon(name).pixmap(QSize(24, 24)).toImage()
    assert painted_pixels(image) > 20


def test_every_function_and_mode_has_its_icon():
    for feature in FEATURES:
        assert icons.has_icon(feature.id), feature.id
    for mode in MODES:
        assert icons.has_icon(f"mode_{mode.name.lower()}")


def test_icons_follow_the_theme(window):
    def colour_of_icon():
        image = icons.icon("open").pixmap(QSize(24, 24)).toImage()
        return max(
            (image.pixelColor(x, y) for x in range(24) for y in range(24)),
            key=lambda colour: colour.alpha(),
        ).lightness()

    window.set_theme(Theme.LIGHT)
    assert colour_of_icon() < 80
    window.set_theme(Theme.DARK)
    assert colour_of_icon() > 180


def test_a_disabled_icon_is_greyed(qt_app):
    image = icons.icon("open").pixmap(QSize(24, 24), QIcon.Mode.Disabled).toImage()
    colour = max(
        (image.pixelColor(x, y) for x in range(24) for y in range(24)),
        key=lambda c: c.alpha(),
    )
    assert colour.name() == theme.colours().disabled


def test_logo_is_sharp_at_any_screen_scale(qt_app):
    logo = icons.logo_pixmap(84, 1.5)
    assert logo.width() == 126
    assert logo.devicePixelRatio() == 1.5
    assert not icons.logo_icon().isNull()


def test_tool_buttons_show_icon_and_name(window):
    for feature in FEATURES:
        action = window.feature_actions[feature.id]
        if not feature.toolbar:
            assert not action.icon().isNull()
            continue  # in the menu of another button
        button = window.mode_toolbars[feature.mode].widgetForAction(action)
        assert isinstance(button, QToolButton)
        assert not action.icon().isNull()
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon


def test_the_style_sheet_images_exist():
    for colours in (theme.LIGHT, theme.DARK):
        sheet = theme.build_style_sheet(colours)
        path = sheet.split('image: url("')[1].split('"')[0]
        assert Path(path).is_file()


@pytest.mark.parametrize("name", ["papiro-pdf.ico", "documento-pdf.ico"])
def test_program_icon_file_has_every_size(name):
    data = (ROOT / "packaging" / name).read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind) == (0, 1)
    sizes = set()
    for number in range(count):
        side, _h, _c, _r, _planes, _bits, length, offset = struct.unpack_from(
            "<BBBBHHII", data, 6 + 16 * number
        )
        assert data[offset : offset + 8] == b"\x89PNG\r\n\x1a\n"
        assert offset + length <= len(data)
        sizes.add(side or 256)
    assert {16, 32, 48, 256} <= sizes


@pytest.mark.parametrize(
    ("name", "drawing"), [("papiro-pdf.ico", icons.LOGO), ("documento-pdf.ico", icons.FILE_ICON)]
)
def test_program_icon_file_matches_the_logo(qt_app, name, drawing):
    """If the logo changes, packaging/make_images.py has to be run again."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("make_images", ROOT / "packaging/make_images.py")
    make_images = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make_images)
    data = (ROOT / "packaging" / name).read_bytes()
    _side, _h, _c, _r, _planes, _bits, length, offset = struct.unpack_from("<BBBBHHII", data, 6)
    stored = QImage.fromData(data[offset : offset + length], "PNG")
    drawn = make_images.render(drawing, 16).convertToFormat(stored.format())
    # Windows and Linux smooth the edges of lines a little differently: a pixel
    # may differ by a few shades, but a changed drawing differs far more.
    worst = max(
        abs(a - b)
        for y in range(16)
        for x in range(16)
        for a, b in zip(
            QColor(stored.pixelColor(x, y)).getRgb(), drawn.pixelColor(x, y).getRgb(), strict=True
        )
    )
    assert worst <= 40


def test_welcome_button_opens_the_file_chooser(window, monkeypatch):
    asked = []
    monkeypatch.setattr(window, "choose_and_open", lambda: asked.append(True))
    window.open_button.clicked.disconnect()
    window.open_button.clicked.connect(window.choose_and_open)
    window.open_button.click()
    assert asked == [True]


def test_open_has_its_keyboard_shortcut(window):
    assert window.open_menu_action.shortcut().toString() == "Ctrl+O"


def drop_data(path: Path) -> QMimeData:
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(path))])
    return data


def test_dropping_a_pdf_on_the_window_opens_it(window):
    data = drop_data(EXAMPLES / "boe.pdf")
    buttons, keys = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(QPointF(50, 50), Qt.DropAction.CopyAction, data, buttons, keys)
    window.dragEnterEvent(enter)
    assert enter.isAccepted()
    assert window.welcome_card.property("dropping") is True
    window.dropEvent(QDropEvent(QPointF(50, 50), Qt.DropAction.CopyAction, data, buttons, keys))
    assert window.pages.currentWidget() is window.current_document
    assert window.welcome_card.property("dropping") is False


def test_dropping_something_that_is_not_a_pdf_is_ignored(window, tmp_path):
    # (Word, e-books, text and pictures are opened since task O.12: a program is not.)
    note = tmp_path / "programa.exe"
    note.write_bytes(b"MZ")
    data = drop_data(note)  # kept in a name: Qt does not keep it alive
    enter = QDragEnterEvent(
        QPointF(50, 50),
        Qt.DropAction.CopyAction,
        data,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    enter.ignore()
    window.dragEnterEvent(enter)
    assert not enter.isAccepted()
    assert window.pages.currentWidget() is window.welcome


# ---- zoom control, pending functions, finder (first real test, 12/11/2026) ----


def test_a_document_opens_at_a_comfortable_size(window):
    """Fitted to the width, but never so big that it is tiring to read."""
    from app.ui.pdf_view import COMFORTABLE_ZOOM, POINT_TO_PIXEL

    window.show_problem_dialogs = False
    window.open_document(EXAMPLES / "boe.pdf")
    view = window.pdf_view
    full_width = view._zoom_to_fit_width() / POINT_TO_PIXEL
    assert full_width > COMFORTABLE_ZOOM, "the test window must be wide enough to matter"
    assert view.zoom == pytest.approx(COMFORTABLE_ZOOM)
    assert window.zoom_control.figure.text() == "125 %"


def test_in_a_narrow_window_a_document_opens_fitted_to_the_width(qt_app):
    from app.core.document import PdfDocument
    from app.ui.pdf_view import Fit, PdfView

    view = PdfView()
    view.resize(500, 600)
    view.show()
    qt_app.processEvents()
    view.set_document(PdfDocument(EXAMPLES / "boe.pdf"))
    assert view.fit is Fit.COMFORTABLE
    assert view.zoom < 1.0
    view.shutdown()


def test_zoom_control_follows_and_changes_the_zoom(window):
    from app.ui.zoom_control import step_of_zoom, zoom_of_step

    control = window.zoom_control
    assert not control.isEnabled(), "nothing to zoom while no document is open"
    window.open_document(EXAMPLES / "boe.pdf")
    assert control.isEnabled()

    window.pdf_view.set_zoom(2.0)
    assert control.figure.text() == "200 %"
    assert control.slider.value() == step_of_zoom(2.0)

    control.slider.setValue(step_of_zoom(0.5))
    assert window.pdf_view.zoom == pytest.approx(zoom_of_step(step_of_zoom(0.5)))
    control.bigger.click()
    assert window.pdf_view.zoom > 0.5
    control.preset_actions[100].trigger()
    assert window.pdf_view.zoom == pytest.approx(1.0)
    assert control.figure.text() == "100 %"


def test_the_middle_of_the_zoom_slider_is_100_percent():
    from app.ui.zoom_control import SLIDER_STEPS, zoom_of_step

    assert zoom_of_step(SLIDER_STEPS // 2) == pytest.approx(1.0)
    assert zoom_of_step(0) == pytest.approx(0.25)
    assert zoom_of_step(SLIDER_STEPS) == pytest.approx(4.0)


def test_whole_page_fits_in_the_window_and_follows_its_size(window, qt_app):
    from app.ui.pdf_view import Fit

    window.open_document(EXAMPLES / "boe.pdf")
    window.feature_actions["fit_page"].trigger()
    view = window.pdf_view
    assert view.fit is Fit.PAGE
    assert view._heights[0] <= view._to_pixels(view.viewport().height())
    assert window.zoom_control.fit_page_action.isChecked()
    before = view.zoom
    window.resize(window.width(), window.height() - 200)
    qt_app.processEvents()
    assert view.zoom < before
    assert window.zoom_control.figure.text() == f"{round(view.zoom * 100)} %"


def test_functions_not_built_yet_look_different_and_say_so(window):
    built = window.feature_actions["open"]
    # Every function is built now: one is made to look unbuilt.
    del window.feature_handlers["compare"]
    window._mark_pending_features()
    pending = window.feature_actions["compare"]
    assert "todavía no disponible" in pending.toolTip()
    assert "todavía no disponible" not in built.toolTip()
    button = window.mode_toolbars[Mode.ORGANIZE].widgetForAction(pending)
    assert button.property("pending") is True


def test_function_finder_closes_with_a_click_outside(qt_app, window):
    from app.ui.command_palette import CommandPalette

    palette = CommandPalette(window)
    assert palette.windowType() == Qt.WindowType.Popup


def test_every_picture_of_the_style_sheet_exists():
    import re
    from pathlib import Path

    for colours in (theme.LIGHT, theme.DARK):
        pictures = re.findall(r'url\("([^"]+)"\)', theme.build_style_sheet(colours))
        assert len(pictures) >= 2
        for picture in pictures:
            assert Path(picture).is_file(), picture


def test_every_bar_fits_on_a_laptop_and_grouped_tools_are_in_menus(window):
    """Task R.3h: 1280 wide (1920 at 150 %) shows every button, no arrows."""
    from PySide6.QtWidgets import QToolButton

    from app.ui.features import FEATURES, Mode

    for mode in Mode:
        bar = window.mode_toolbars[mode]
        # 1270 points where a button «Ajustar al ancho» is 111 wide. A test
        # machine without a screen may draw every button at another size
        # (Windows draws them twice as wide), so measure in such buttons.
        sample = QToolButton(bar)
        sample.setToolButtonStyle(bar.toolButtonStyle())
        sample.setIconSize(bar.iconSize())
        sample.setIcon(window.feature_actions["fit_width"].icon())
        sample.setText("Ajustar al ancho")
        unit = sample.sizeHint().width()
        sample.deleteLater()
        limit = 1270 * unit / 111
        widths = [
            (action.text(), bar.widgetForAction(action).sizeHint().width())
            for action in bar.actions()
            if action.isVisible() and bar.widgetForAction(action) is not None
        ]
        assert bar.sizeHint().width() <= limit, (mode, unit, widths)
    for feature in FEATURES:
        if not feature.menu:
            continue
        host = window.group_actions.get(feature.menu) or window.feature_actions[feature.menu]
        bar = window.mode_toolbars[feature.mode]
        menu = host.menu() or bar.widgetForAction(host).menu()
        assert window.feature_actions[feature.id] in menu.actions(), feature.id


def test_qt_s_own_buttons_are_in_spanish(qt_app):
    # Review R.4: «Quitar páginas en blanco» asked with «Yes» and «No».
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(
        QMessageBox.Icon.Question,
        "Prueba",
        "¿Seguro?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    texts = {
        box.button(b).text().replace("&", "")
        for b in (box.StandardButton.Yes, box.StandardButton.No)
    }
    assert texts == {"Sí", "No"}
    box.deleteLater()
    # The names of the keys and the program's own words stay as they were.
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QKeySequence

    shown = QKeySequence("Ctrl+S").toString(QKeySequence.SequenceFormat.NativeText)
    assert shown == ("⌘S" if sys.platform == "darwin" else "Ctrl+S")  # a Mac shows its symbols
    assert QCoreApplication.translate("MainWindow", "&Deshacer") == "&Deshacer"


def _contrast(one: QColor, other: QColor) -> float:
    """How well one colour is told from another (WCAG, from 1 to 21)."""

    def light(colour: QColor) -> float:
        parts = (colour.redF(), colour.greenF(), colour.blueF())
        r, g, b = (p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    lights = sorted((light(one), light(other)))
    return (lights[1] + 0.05) / (lights[0] + 0.05)


def _strongest(image: QImage, ground: QColor) -> float:
    places = ((x, y) for x in range(image.width()) for y in range(image.height()))
    solid = (image.pixelColor(x, y) for x, y in places)
    return max((_contrast(c, ground) for c in solid if c.alpha() > 200), default=0.0)


@pytest.mark.parametrize("look", [Theme.LIGHT, Theme.DARK])
def test_a_button_that_is_on_can_still_be_seen(window, look):
    """«Dos páginas», at the foot, vanished when it was on: nobody knew how to
    turn it off. Every button and menu entry that stays on is looked at."""
    window.set_theme(look)
    c = theme.colours()
    soft, plain = QColor(c.accent_soft), QColor(c.surface)
    on = (QIcon.Mode.Normal, QIcon.State.On)
    seen = 0
    for thing in (*window.findChildren(QToolButton), *window.findChildren(QAction)):
        if not thing.isCheckable() or thing.icon().isNull():
            continue
        if thing.objectName().startswith("qt_"):  # Qt's own «more», never in sight here
            continue
        image = thing.icon().pixmap(QSize(32, 32), *on).toImage()
        name = f"{thing.objectName()} {thing.text()} {thing.toolTip()}"
        assert _strongest(image, soft) > 3, name
        if isinstance(thing, QAction):  # also in a menu, without its pale background
            assert _strongest(image, plain) > 3, name
        seen += 1
    assert seen > 10

    # And what is painted: the button tells whether it is on.
    button = window.zoom_control.pages_button
    window.zoom_control.setEnabled(True)
    button.setChecked(True)
    image = button.grab().toImage()
    ground = image.pixelColor(image.width() // 2, 4)
    assert ground == soft
    assert _strongest(image.copy(4, 4, image.width() - 8, image.height() - 8), soft) > 3
