"""«Apoyar» in the corner of the bar below (task R.5)."""

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest

from app.core import about
from app.ui.command_palette import CommandPalette
from app.ui.main_window import SUPPORT_BUTTON_SETTING, MainWindow


def test_it_is_in_sight_from_the_start(window):
    assert window.support_button.isVisible()
    assert window.support_button.text() == "Apoyar"
    assert window.support_button.toolTip()


def test_it_opens_how_to_help(window, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(QUrl(url)))
    window.support_button.click()
    window.support_action.trigger()  # the same, from Menú → Ayuda
    assert [url.toString() for url in opened] == [about.SUPPORT_URL] * 2


def test_ajustes_hides_it_and_it_stays_hidden(window, settings, qt_app):
    dialog = window.open_settings()
    assert dialog.support_box.isChecked()
    dialog.support_box.setChecked(False)
    assert not window.support_button.isVisible()
    assert settings.get(SUPPORT_BUTTON_SETTING) is False
    dialog.close()
    again = MainWindow(settings)
    again.show()
    qt_app.processEvents()
    assert not again.support_button.isVisible()
    again.close()
    again.deleteLater()


def test_the_finder_finds_it(window):
    palette = CommandPalette(window)
    palette.show()
    QTest.keyClicks(palette.query, "apoyar")
    names = [
        palette.results.item(row).text().split("\n")[0] for row in range(palette.results.count())
    ]
    assert "Apoyar el proyecto" in names
    palette.query.clear()
    QTest.keyClicks(palette.query, "donar")
    assert palette.results.item(0).text().startswith("Apoyar el proyecto")
