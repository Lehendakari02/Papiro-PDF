"""Tests for «Editar texto» in the window: click in a paragraph and write,
drag it, take it away, and what is said when it cannot be done."""

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.core import text_edit
from app.core.paragraphs import CENTRED, LEFT, RIGHT, EditParagraph
from app.ui.features import search_features
from app.ui.main_window import Mode
from app.ui.paragraph_editor import ParagraphEditor, family_names
from app.ui.paragraph_tool import SETTING, ParagraphTool
from app.ui.pdf_view import PARAGRAPH_TOOL

FIRST = "El primer párrafo habla de la reunión y ocupa dos líneas en esta página de prueba."
SECOND = "El segundo párrafo va debajo."


@pytest.fixture(autouse=True)
def no_fonts_of_this_computer(monkeypatch):
    monkeypatch.setattr(text_edit, "font_folders", lambda: [])


@pytest.fixture
def opened(window, tmp_path, wait_until):
    window.show_problem_dialogs = False
    path = tmp_path / "carta.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=500)
        page.insert_textbox((50, 60, 350, 200), FIRST, fontsize=12)
        page.insert_text((50, 130), SECOND, fontsize=12)
        doc.new_page(width=400, height=500)
        doc.save(path)
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages() and 0 in view._texts)
    return view, path


def take(window, view, wait_until) -> None:
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["edit_text"].trigger()
    assert view.markup_tool == PARAGRAPH_TOOL
    wait_until(lambda: view.paragraph_tool.of(0))


def settle(view, wait_until) -> None:
    wait_until(lambda: not view._changing and not view.saving)
    wait_until(lambda: view.paragraph_tool.of(0) is not None)


def texts(view) -> list[str]:
    return [one.text for one in view.paragraph_tool.of(0)]


def place(view, x: float, y: float, page: int = 0) -> QPoint:
    zoom = view._render_zoom()
    return QPoint(
        view._to_units(view._page_left(page) + x * zoom),
        view._to_units(view._tops[page] - view._scroll_y() + y * zoom),
    )


def middle(view, index: int) -> QPoint:
    x0, y0, x1, _y1 = view.paragraph_tool.of(0)[index].box
    return place(view, (x0 + x1) / 2, y0 + 5)


def click(view, point: QPoint) -> None:
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=point)


def write(editor, text: str) -> None:
    editor.edit.selectAll()
    editor.edit.insertPlainText(text)


def test_a_click_writes_in_a_paragraph(window, opened, wait_until):
    view, path = opened
    take(window, view, wait_until)
    assert texts(view) == [FIRST, SECOND]
    before = view.paragraph_tool.of(0)[1].box
    click(view, middle(view, 0))
    editor = view.note_panel
    assert isinstance(editor, ParagraphEditor)
    assert editor.text == FIRST
    assert 0 < editor.edit.textCursor().position() < len(FIRST), "the caret, where the click was"
    longer = FIRST + " Y ahora tiene bastante más texto que antes, para que ocupe tres o cuatro."
    write(editor, longer)
    editor.save()
    settle(view, wait_until)
    assert "Texto cambiado" in window.statusBar().currentMessage()
    assert texts(view) == [longer, SECOND]
    assert view.paragraph_tool.of(0)[1].box[1] > before[1] + 10, "it made room"
    assert view.modified and view.breaks_signatures
    assert view.undo()
    settle(view, wait_until)
    assert texts(view) == [FIRST, SECOND]
    assert view.redo()
    settle(view, wait_until)
    assert window.save_document()
    settle(view, wait_until)
    with pymupdf.open(path) as doc:
        assert "tres o cuatro" in doc[0].get_text()


def test_it_is_dragged_and_taken_away(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    before = view.paragraph_tool.of(0)[1].box
    start = middle(view, 1)
    end = start + QPoint(0, round(100 * view._zoom))
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(view.viewport(), start + QPoint(0, 20))
    QTest.mouseMove(view.viewport(), end)
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=end)
    assert view.note_panel is None
    settle(view, wait_until)
    assert "movido" in window.statusBar().currentMessage()
    assert view.paragraph_tool.of(0)[1].box[1] == pytest.approx(before[1] + 100, abs=3)
    click(view, middle(view, 1))
    view.note_panel.remove_button.click()
    settle(view, wait_until)
    assert "quitado" in window.statusBar().currentMessage()
    assert texts(view) == [FIRST]


def test_a_click_in_another_paragraph_keeps_the_first(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 0))
    write(view.note_panel, "Ahora es corto.")
    click(view, middle(view, 1))
    wait_until(lambda: isinstance(view.note_panel, ParagraphEditor))
    assert view.note_panel.text == SECOND
    assert texts(view)[0] == "Ahora es corto."
    view.note_panel.cancel()


def test_the_words_selected_open_their_paragraph(window, opened, wait_until):
    view, _path = opened
    text = "".join(view._texts[0].chars)
    at = text.index("reunión")
    view.select((0, at), (0, at + len("reunión")))
    menu = view.context_menu(view.viewport().rect().center())
    next(action for action in menu.actions() if action.text() == "Editar texto").trigger()
    wait_until(lambda: isinstance(view.note_panel, ParagraphEditor))
    assert view.note_panel.edit.textCursor().selectedText() == "reunión"
    view.note_panel.cancel()
    assert not view.modified


def test_what_does_not_fit_comes_back_to_be_changed(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 0))
    long = " ".join([FIRST] * 30)
    write(view.note_panel, long)
    view.note_panel.save()
    wait_until(lambda: isinstance(view.note_panel, ParagraphEditor))
    assert "Pasar a Word" in window.statusBar().currentMessage()
    assert view.note_panel.text == long, "what was written is not lost"
    view.note_panel.cancel()
    assert not view.modified


def test_what_lies_under_it_can_be_left_alone(window, opened, wait_until, settings):
    view, _path = opened
    take(window, view, wait_until)
    before = view.paragraph_tool.of(0)[1].box
    click(view, middle(view, 0))
    view.note_panel.flow_box.setChecked(False)
    assert settings.get(SETTING) is False
    write(view.note_panel, "Corto.")
    view.note_panel.save()
    settle(view, wait_until)
    assert view.paragraph_tool.of(0)[1].box == pytest.approx(before, abs=0.1)


def test_the_bar_changes_the_look(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 1))
    editor = view.note_panel
    assert editor.size_label.text() == "12"
    editor.bigger_button.click()  # nothing selected: all of it
    editor.select_words("segundo")
    editor.bold_button.click()
    editor.ink_buttons[2].click()
    assert editor.bold_button.isChecked()
    draft = view.draft_order()
    assert draft.text == SECOND and draft.formats
    editor.save()
    settle(view, wait_until)
    assert "Texto cambiado" in window.statusBar().currentMessage()
    one = next(one for one in view.paragraph_tool.of(0) if one.text == SECOND)
    assert one.size > 12.5 and not one.bold
    ((start, end, bold, _italic, color),) = one.looks
    assert (one.text[start:end], bold) == ("segundo", True)
    assert color[0] > 0.7 and color[1] < 0.3
    click(view, middle(view, 1))
    view.note_panel.save()
    assert not view._changing, "opened and closed, nothing changes"


def test_the_second_row_is_for_the_paragraph(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 0))
    editor = view.note_panel
    assert editor.side_buttons[LEFT].isChecked()
    editor.side_buttons[CENTRED].click()
    editor.spacing_actions[1.5].trigger()
    editor.select_words("la reunión")
    editor.underline_button.click()
    editor.ask_color = lambda _now: (0.5, 0.0, 0.5)
    editor.more_colors_button.click()
    editor.size_box.setEditText("16")
    editor.size_box.lineEdit().editingFinished.emit()
    assert view.draft_order().align == CENTRED, "a power cut does not lose it"
    editor.save()
    settle(view, wait_until)
    one = next(one for one in view.paragraph_tool.of(0) if one.text == FIRST)
    assert one.align == CENTRED
    assert one.step > 1.5 * 12
    ((start, end),) = one.underlined
    assert one.text[start:end] == "la reunión"
    click(view, middle(view, 0))
    editor = view.note_panel
    editor.select_words("la reunión")
    assert editor.underline_button.isChecked() and editor.size_label.text() == "12"
    editor.underline_button.click()
    editor.save()
    settle(view, wait_until)
    assert not view.paragraph_tool.of(0)[0].underlined


def test_only_putting_it_against_another_side_is_a_change(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 1))
    view.note_panel.side_buttons[RIGHT].click()
    view.note_panel.save()
    settle(view, wait_until)
    assert view.paragraph_tool.of(0)[1].align == RIGHT


def test_a_font_of_the_computer(window, opened, wait_until, monkeypatch):
    monkeypatch.setattr(ParagraphTool, "fonts", ["Courier New"])
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 1))
    editor = view.note_panel
    assert editor.font_box.count() == 2 and editor.font_box.currentIndex() == 0
    editor.font_box.setCurrentIndex(1)
    editor.font_box.activated.emit(1)
    editor.save()
    settle(view, wait_until)
    one = view.paragraph_tool.of(0)[1]
    assert (one.text, one.family) == (SECOND, "mono")


def test_the_fonts_arrive_by_themselves(window, opened, wait_until, monkeypatch):
    monkeypatch.setattr(ParagraphTool, "fonts", None)
    view, _path = opened
    take(window, view, wait_until)
    wait_until(lambda: ParagraphTool.fonts is not None)


def test_a_page_without_text_says_so(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    view.scroll_to_page(1)
    wait_until(lambda: view.paragraph_tool.of(1) == [])
    click(view, place(view, 200, 60, page=1))
    assert "no hay texto" in window.statusBar().currentMessage()


def test_a_click_where_there_is_no_text_says_what_to_use(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, place(view, 200, 250))
    assert "Doble clic" in window.statusBar().currentMessage()


def a_scan(path, text: str = SECOND) -> None:
    """A page as a scanner gives it: a picture and nothing else."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=300)
        if text:
            page.insert_textbox((50, 60, 350, 200), FIRST, fontsize=12)
            page.insert_text((50, 130), text, fontsize=12)
        seen = page.get_pixmap(dpi=150)
        with pymupdf.open() as scan:
            scan.new_page(width=400, height=300).insert_image((0, 0, 400, 300), pixmap=seen)
            scan.save(path)


def open_scan(window, path, wait_until):
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    window.set_mode(Mode.ORGANIZE)
    window.feature_actions["edit_text"].trigger()
    wait_until(lambda: view.paragraph_tool.of(0) == [])
    return view


def test_a_scanned_page_is_read_and_written(window, tmp_path, wait_until):
    path = tmp_path / "escaneado.pdf"
    a_scan(path)
    view = open_scan(window, path, wait_until)
    click(view, place(view, 100, 127))
    assert "leyendo su texto" in window.statusBar().currentMessage()
    wait_until(lambda: isinstance(view.note_panel, ParagraphEditor), seconds=60)
    editor = view.note_panel
    assert editor.text == SECOND, "what was clicked, ready to be written"
    write(editor, "El segundo párrafo es otro.")
    editor.save()
    settle(view, wait_until)
    assert texts(view) == [FIRST, "El segundo párrafo es otro."]
    # Once read, a click opens it at once.
    click(view, middle(view, 0))
    wait_until(lambda: isinstance(view.note_panel, ParagraphEditor))
    assert view.note_panel.text == FIRST
    view.close_note_panel()
    assert view.undo()
    wait_until(lambda: not view._changing)
    assert view.redo()
    wait_until(lambda: not view._changing)
    assert window.save_document()
    settle(view, wait_until)
    with pymupdf.open(path) as doc:
        assert "es otro" in doc[0].get_text() and "va debajo" not in doc[0].get_text()


def test_a_scan_without_text_says_so(window, tmp_path, wait_until):
    path = tmp_path / "escaneado.pdf"
    a_scan(path, text="")
    view = open_scan(window, path, wait_until)
    click(view, place(view, 100, 127))
    wait_until(lambda: "no se ha podido leer" in window.statusBar().currentMessage(), seconds=60)
    assert view.note_panel is None


def test_what_is_being_written_survives_a_power_cut(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 1))
    write(view.note_panel, "A medio escribir")
    draft = view.draft_order()
    assert isinstance(draft, EditParagraph) and draft.text == "A medio escribir"
    assert not view.modified, "a draft is not a change"
    view.note_panel.cancel()


def test_the_button_again_leaves_it(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 1))
    write(view.note_panel, "Se queda escrito.")
    window.feature_actions["edit_text"].trigger()
    assert view.markup_tool == ""
    assert view.note_panel is None
    wait_until(lambda: view.modified)


@pytest.mark.parametrize(
    "words",
    ["editar texto", "editar pdf", "borrar texto", "quitar texto", "mover texto",
     "cambiar texto", "corregir texto", "modificar pdf", "borrar párrafo",
     "tipo de letra", "centrar texto", "justificar", "interlineado"],
)  # fmt: skip
def test_it_is_found_with_everyday_words(words):
    assert search_features(words)[0].id == "edit_text"


def pick(editor, word: str) -> None:
    editor.select_words(word)


def test_the_bar_crosses_out_raises_and_spreads(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 1))
    editor = view.note_panel
    pick(editor, "segundo")
    editor.strike_button.click()
    pick(editor, "va")
    editor.raise_button.click()
    assert editor.raise_button.isChecked() and not editor.lower_button.isChecked()
    pick(editor, "debajo.")
    editor.set_apart(0.06)
    editor.save()
    settle(view, wait_until)
    one = view.paragraph_tool.of(0)[1]
    assert one.text == SECOND
    assert [one.text[a:b] for a, b in one.struck] == ["segundo"]
    assert [one.text[a:b] for a, b, _kind in one.raised] == ["va"]
    # Opened again, it is seen as it is, and the button takes it away.
    click(view, middle(view, 1))
    editor = view.note_panel
    pick(editor, "va")
    assert editor.raise_button.isChecked()
    editor.raise_button.click()
    editor.save()
    settle(view, wait_until)
    assert view.paragraph_tool.of(0)[1].raised == ()


def test_small_letters_are_only_for_what_is_written_next(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 1))
    editor = view.note_panel
    caret = editor.edit.textCursor()
    caret.movePosition(caret.MoveOperation.End)
    editor.edit.setTextCursor(caret)
    editor.edit.insertPlainText(" Son 20 m")
    editor.raise_button.click()
    assert editor.raise_button.isChecked()
    editor.edit.insertPlainText("2")
    editor.raise_button.click()
    editor.bold_button.click()
    assert editor.bold_button.isChecked()
    editor.edit.insertPlainText(" justos")
    editor.save()
    settle(view, wait_until)
    one = view.paragraph_tool.of(0)[1]
    assert one.text == SECOND + " Son 20 m2 justos"
    assert [one.text[a:b] for a, b, _kind in one.raised] == ["2"]
    assert [one.text[a:b].strip() for a, b, bold, *_ in one.looks if bold] == ["justos"]


@pytest.mark.parametrize(
    ("name", "names"),
    [
        ("Calibri Regular", ["Calibri Regular", "Calibri"]),
        ("Arial", ["Arial"]),
        ("Times New Roman", ["Times New Roman"]),
    ],
)
def test_the_font_is_found_with_its_plain_name(name, names):
    assert family_names(name) == names


def test_a_list_from_the_bar(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 1))
    editor = view.note_panel
    write(editor, "Uno\nDos")
    editor.numbers_button.click()
    assert editor.numbers_button.isChecked()
    assert [text for text, _place, _font in editor.shown_marks()] == ["1.", "2."]
    view.viewport().grab()  # it is painted without a problem
    editor.save()
    settle(view, wait_until)
    those = view.paragraph_tool.of(0)[1:]
    assert [(one.marker, one.text) for one in those] == [("1.", "Uno"), ("2.", "Dos")]
    # Intro in a point: another one, and it is seen while writing.
    click(view, middle(view, 1))
    editor = view.note_panel
    write(editor, "Uno\nUno y medio")
    assert [text for text, _place, _font in editor.shown_marks()] == ["2."]
    editor.in_button.click()
    assert len(editor.shown_marks()) == 2, "all of it moves, with its number"
    view.viewport().grab()
    editor.save()
    settle(view, wait_until)
    those = view.paragraph_tool.of(0)[1:]
    assert [one.text for one in those] == ["Uno", "Uno y medio", "Dos"]
    click(view, middle(view, 1))
    editor = view.note_panel
    editor.numbers_button.click()
    assert editor.mark == ""
    editor.save()
    settle(view, wait_until)
    assert view.paragraph_tool.of(0)[1].marker == ""


def test_a_double_click_where_there_is_nothing_writes_something_new(window, opened, wait_until):
    view, _path = opened
    take(window, view, wait_until)
    empty = place(view, 200, 300)
    click(view, empty)
    assert "Doble clic" in window.statusBar().currentMessage() and view.note_panel is None
    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=empty)
    editor = view.note_panel
    assert editor is not None and not isinstance(editor, ParagraphEditor)
    assert editor.size == 12 and editor.font_name == "sans", "as the text beside it"
    write(editor, "Algo nuevo")
    editor.save()
    settle(view, wait_until)
    (new,) = view.notes_of(0)
    assert new.text == "Algo nuevo"
    assert view.markup_tool == PARAGRAPH_TOOL, "still in hand"


def test_saving_while_writing_keeps_what_is_written(window, opened, wait_until):
    view, path = opened
    take(window, view, wait_until)
    assert not window.save_action.isEnabled()
    click(view, middle(view, 1))
    assert not window.save_action.isEnabled(), "nothing has been changed yet"
    write(view.note_panel, "Guardado sin salir.")
    assert window.save_action.isEnabled(), "Ctrl+S works before leaving the writer"
    window.save_action.trigger()
    settle(view, wait_until)
    with pymupdf.open(path) as doc:
        assert "Guardado sin salir." in doc[0].get_text()
    assert not window.save_action.isEnabled()


@pytest.mark.parametrize("change", ["bold", "side", "place"])
def test_a_new_look_or_place_can_be_saved_while_writing(window, opened, wait_until, change):
    view, _path = opened
    take(window, view, wait_until)
    click(view, middle(view, 1))
    editor = view.note_panel
    assert not window.save_action.isEnabled()
    if change == "bold":
        editor.edit.selectAll()
        editor.set_bold()
    elif change == "side":
        editor.set_side("right")
    else:
        editor.set_indent(12)
    assert window.save_action.isEnabled(), "Ctrl+S must keep it, with the same words"
    editor.cancel()
    assert not window.save_action.isEnabled()


def test_words_up_the_side_are_written_in_a_panel(window, tmp_path, wait_until):
    from app.ui.note_panel import NotePanel

    path = tmp_path / "lateral.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=300)
        page.insert_text((60, 60), "Texto normal de la página", fontsize=11)
        page.insert_text((30, 250), "Referencia 2024", fontsize=9, rotate=90)
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    take(window, view, wait_until)
    index = texts(view).index("Referencia 2024")
    click(view, middle(view, index))
    panel = view.note_panel
    assert isinstance(panel, NotePanel)
    panel.edit.setPlainText("Referencia 2025")
    view.close_note_panel(keep=True)
    settle(view, wait_until)
    assert "Referencia 2025" in texts(view)
    assert view.rotation == 0


def test_a_selection_that_cannot_be_opened_leaves_the_tool_in_hand(window, tmp_path, wait_until):
    """Everything selected on a page of slanting text: the tool was dropped
    without a word."""
    path = tmp_path / "inclinado.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=300)
        for y in (150, 200):
            pivot = pymupdf.Point(100, y)
            page.insert_text(pivot, "Borrador", morph=(pivot, pymupdf.Matrix(30)))
        doc.save(path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages() and 0 in view._texts)
    window.set_mode(Mode.ORGANIZE)
    view.select_all()
    window.feature_actions["edit_text"].trigger()
    wait_until(lambda: view.paragraph_tool.of(0) is not None)
    wait_until(lambda: "inclinado" in window.statusBar().currentMessage())
    assert view.markup_tool == PARAGRAPH_TOOL and not view.has_selection
