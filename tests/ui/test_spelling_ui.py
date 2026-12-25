"""The red wavy lines under badly written words, and the menu that fixes them."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QTextCharFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QTextEdit

from app.core import spelling
from app.core.forms import TEXT, FormField
from app.core.notes import NOTE
from app.core.spelling import SPANISH, Speller
from app.ui import spelling as spell_marks
from app.ui.field_editor import FieldEditor
from app.ui.note_panel import NotePanel
from app.ui.settings_dialog import OwnWordsDialog, SettingsDialog
from app.ui.text_editor import TextEditor

GOOD = {"el", "artículo", "de", "la", "constitución", "dice", "que", "hola", "mundo"}


class FakeChecker:
    def __init__(self, good):
        self.good = good

    def check(self, word):
        return word.lower() in self.good

    def suggest(self, word):
        return {"artculo": ["artículo"], "mudno": ["mundo"]}.get(word, [])


@pytest.fixture
def speller(monkeypatch, tmp_path, settings):
    fake = Speller({SPANISH: FakeChecker(GOOD)}, tmp_path / "diccionario.txt")
    monkeypatch.setattr(spelling, "_speller", fake)
    spell_marks.configure(settings)
    return fake


def marked(box) -> list[str]:
    """The words shown with the wavy line in a box with a QTextDocument."""
    found = []
    block = box.document().begin()
    while block.isValid():
        for item in block.layout().formats():
            style = item.format.underlineStyle()
            if style == QTextCharFormat.UnderlineStyle.SpellCheckUnderline:
                found.append(block.text()[item.start : item.start + item.length])
        block = block.next()
    return found


def test_a_badly_written_word_is_marked_once_the_cursor_leaves_it(qt_app, speller):
    box = QPlainTextEdit()
    spell_marks.attach(box)
    box.show()
    box.setFocus()
    QTest.keyClicks(box, "el artculo")
    assert marked(box) == []  # still being written
    QTest.keyClicks(box, " de")
    assert marked(box) == ["artculo"]
    QTest.keyClicks(box, " la mudno")
    assert marked(box) == ["artculo"]
    box.clearFocus()
    QTest.keyClick(box, Qt.Key.Key_Home)  # the cursor leaves «mudno»
    assert marked(box) == ["artculo", "mudno"]


def test_a_text_set_at_once_is_marked_entirely(qt_app, speller):
    box = QTextEdit()
    box.setPlainText("hola mudno\nel artculo")
    spell_marks.attach(box)
    assert marked(box) == ["mudno", "artculo"]


def test_the_menu_offers_suggestions_and_replaces_the_word(qt_app, speller):
    box = QPlainTextEdit()
    box.setPlainText("el artculo de la")
    checker = spell_marks.attach(box)
    box.resize(400, 100)
    box.show()
    qt_app.processEvents()
    cursor = box.textCursor()
    cursor.setPosition(5)
    where = box.cursorRect(cursor).center()
    menu = checker.menu_at(where)
    assert menu is not None
    names = [action.text() for action in menu.actions() if not action.isSeparator()]
    assert names[0] == "artículo"
    assert "Añadir «artculo» al diccionario" in names
    assert "Omitir" in names
    menu.actions()[0].trigger()
    assert box.toPlainText() == "el artículo de la"
    assert marked(box) == []
    # A right click on a good word gives the usual menu.
    cursor.setPosition(1)
    assert checker.menu_at(box.cursorRect(cursor).center()) is None


def test_adding_a_word_unmarks_it_everywhere(qt_app, speller):
    first, second = QPlainTextEdit(), QTextEdit()
    first.setPlainText("hola Lehendakari")
    second.setPlainText("el Lehendakari dice")
    spell_marks.attach(first)
    spell_marks.attach(second)
    assert marked(first) == marked(second) == ["Lehendakari"]
    speller.add("Lehendakari")
    assert marked(first) == marked(second) == []
    assert speller.own_words() == ["Lehendakari"]


def test_turning_it_off_takes_the_lines_away(qt_app, speller, settings):
    box = QPlainTextEdit()
    box.setPlainText("hola mudno")
    spell_marks.attach(box)
    assert marked(box) == ["mudno"]
    settings.set(spelling.ON_SETTING, False)
    spell_marks.refresh_all()
    assert marked(box) == []


def test_one_line_boxes_know_their_mistakes_and_password_boxes_have_none(qt_app, speller):
    box = QLineEdit("hola mudno")
    checker = spell_marks.attach(box)
    box.resize(300, 30)
    box.show()
    qt_app.processEvents()
    assert [word for _s, _e, word in checker.mistakes()] == ["mudno"]
    box.grab()  # draws the lines without failing
    x = round(checker._x_of(7))
    assert checker._x_of(5) < x < checker._x_of(10)
    menu = checker.menu_at(QPoint(x, box.height() // 2))
    assert menu is not None
    menu.actions()[0].trigger()
    assert box.text() == "hola mundo"
    secret = QLineEdit("mudno")
    secret.setEchoMode(QLineEdit.EchoMode.Password)
    assert spell_marks.attach(secret) is None


def test_every_box_where_one_writes_has_it(qt_app, speller):
    editor = TextEditor("hola mudno")
    assert marked(editor.edit) == ["mudno"]
    panel = NotePanel(NOTE, "hola mudno")
    assert marked(panel.edit) == ["mudno"]
    field = FieldEditor(
        FormField(page=0, xref=1, name="a", kind=TEXT, rect=(0, 0, 90, 20), value="mudno"),
        None,
    )
    assert isinstance(field.box, QLineEdit)
    assert [word for _s, _e, word in field.spelling.mistakes()] == ["mudno"]
    several = FieldEditor(
        FormField(
            page=0, xref=2, name="b", kind=TEXT, rect=(0, 0, 90, 60), value="mudno", multiline=True
        ),
        None,
    )
    assert marked(several.box) == ["mudno"]


def test_settings_turn_it_off_and_list_the_own_words(qt_app, speller, window, settings):
    dialog = SettingsDialog(window)
    assert dialog.spelling_box.isChecked()
    dialog.spelling_box.setChecked(False)
    assert settings.get(spelling.ON_SETTING) is False
    assert not dialog.spelling_language_box.isEnabled()
    speller.add("Lehendakari")
    words = OwnWordsDialog(dialog)
    assert words.words.item(0).text() == "Lehendakari"
    words.remove_button.click()
    assert speller.own_words() == []
    assert not words.remove_button.isEnabled()


def test_one_line_boxes_wait_for_the_word_being_typed(qt_app, speller):
    box = QLineEdit()
    checker = spell_marks.attach(box)
    box.show()
    box.setFocus()
    QTest.keyClicks(box, "hola mudno")
    assert checker.mistakes() == []
    QTest.keyClicks(box, " ")
    assert [word for _s, _e, word in checker.mistakes()] == ["mudno"]
