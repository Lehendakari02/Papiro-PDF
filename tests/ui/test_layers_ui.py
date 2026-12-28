"""Tests for «Capas»: seeing and hiding the layers of a plan (task V.8)."""

import pymupdf
from PySide6.QtCore import Qt

from app.core import combine
from app.ui.side_panel import Tab
from tests.core.test_layers import make_plan, states, words


def open_plan(window, tmp_path, wait_until, choice=False):
    window.show_problem_dialogs = False
    path = make_plan(tmp_path / "plano.pdf", choice)
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages() and view.layers)
    return view, path


def box(window, name):
    items = window.side_panel.layers.items()
    return next(item for key, item in items.items() if item.text(0) == name)


def seen(view):
    return {layer.name: layer.on for layer in view.layers if layer.name != "Planta baja"}


def text_of(view, wait_until):
    view._want_text(0)
    wait_until(lambda: 0 in view._texts)
    text = view._texts[0]
    lines = {}
    for letter, line in zip(text.chars, text.lines, strict=True):
        lines[line] = lines.get(line, "") + letter
    return [line.strip() for line in lines.values()]


def test_the_tab_is_only_there_with_layers(window, tmp_path, wait_until):
    plain = tmp_path / "carta.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(plain)
    window.open_document(plain)
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    button = window.side_panel.tab_buttons[Tab.LAYERS]
    assert button.isHidden()
    window.feature_actions["layers"].trigger()
    assert "no tiene capas" in window.statusBar().currentMessage()
    open_plan(window, tmp_path, wait_until)
    window.feature_actions["layers"].trigger()
    button = window.side_panel.tab_buttons[Tab.LAYERS]
    assert not button.isHidden()
    assert window.side_panel.tab is Tab.LAYERS
    assert window.side_dock.isVisibleTo(window)


def test_unticking_hides_and_the_document_stays_as_it_was(window, tmp_path, wait_until):
    view, path = open_plan(window, tmp_path, wait_until)
    before = path.read_bytes()
    window.feature_actions["layers"].trigger()
    panel = window.side_panel.layers
    assert not panel.keep_button.isEnabled()
    box(window, "Agua").setCheckState(0, Qt.CheckState.Unchecked)
    wait_until(lambda: seen(view)["Agua"] is False)
    assert text_of(view, wait_until) == ["MUEBLES", "PARED"]
    assert not view.unsaved
    assert panel.keep_button.isEnabled() and panel.reset_button.isEnabled()
    panel.reset_button.click()
    wait_until(lambda: seen(view)["Agua"])
    assert not panel.reset_button.isEnabled()
    assert box(window, "Agua").checkState(0) == Qt.CheckState.Checked
    assert path.read_bytes() == before


def test_a_title_ticks_everything_under_it(window, tmp_path, wait_until):
    view, _path = open_plan(window, tmp_path, wait_until)
    title = box(window, "Planta baja")
    assert title.checkState(0) == Qt.CheckState.PartiallyChecked
    title.setCheckState(0, Qt.CheckState.Checked)
    wait_until(lambda: all(seen(view).values()))
    window.side_panel.layers.none_button.click()
    wait_until(lambda: not any(seen(view).values()))
    assert title.checkState(0) == Qt.CheckState.Unchecked


def test_of_the_layers_that_go_together_one_is_seen(window, tmp_path, wait_until):
    view, _path = open_plan(window, tmp_path, wait_until, choice=True)
    box(window, "Electricidad").setCheckState(0, Qt.CheckState.Checked)
    wait_until(lambda: seen(view)["Electricidad"])
    assert box(window, "Muebles").checkState(0) == Qt.CheckState.Unchecked


def test_the_menu_shows_one_alone(window, tmp_path, wait_until):
    view, _path = open_plan(window, tmp_path, wait_until)
    menu = window.side_panel.layers.menu_for(box(window, "Electricidad"))
    menu.actions()[0].trigger()
    wait_until(lambda: seen(view) == {"Muebles": False, "Electricidad": True, "Agua": False})


def test_opening_like_this_is_saved_and_undone(window, tmp_path, wait_until):
    view, path = open_plan(window, tmp_path, wait_until)
    panel = window.side_panel.layers
    panel.none_button.click()
    wait_until(lambda: not any(seen(view).values()))
    panel.keep_button.click()
    wait_until(lambda: view.unsaved and not panel.keep_button.isEnabled())
    view.undo()
    wait_until(lambda: panel.keep_button.isEnabled())
    assert not any(seen(view).values())  # they are still looked at the same way
    view.redo()
    wait_until(lambda: not panel.keep_button.isEnabled())
    window.save_document()
    wait_until(lambda: not view.unsaved)
    with pymupdf.open(path) as doc:
        assert not any(states(doc).values())
        assert words(doc) == ["PARED"]


def test_what_is_hidden_stays_hidden_after_other_changes_and_saving(window, tmp_path, wait_until):
    view, path = open_plan(window, tmp_path, wait_until)
    window.side_panel.layers.none_button.click()
    wait_until(lambda: not any(seen(view).values()))
    view.rotate_pages([0], 90)
    window.save_document()
    wait_until(lambda: not view.unsaved)
    assert text_of(view, wait_until) == ["PARED"]
    assert not any(seen(view).values())
    with pymupdf.open(path) as doc:  # the file opens as it did
        assert states(doc) == {"Muebles": True, "Electricidad": False, "Agua": True}


def test_a_new_helper_sees_the_same_layers(window, tmp_path, wait_until):
    view, _path = open_plan(window, tmp_path, wait_until)
    window.side_panel.layers.none_button.click()
    wait_until(lambda: not any(seen(view).values()))
    wait_until(view.service.sleep)  # as a tab not looked at for a while
    view.image_tool.forget()
    view._texts.clear()
    view._asked_texts.clear()
    assert text_of(view, wait_until) == ["PARED"]
    assert not any(seen(view).values())


def test_what_comes_out_is_what_is_seen(window, tmp_path, wait_until):
    view, _path = open_plan(window, tmp_path, wait_until)
    window.side_panel.layers.none_button.click()
    wait_until(lambda: not any(seen(view).values()))
    source = window._source_of(window.current_document)
    target = combine.extract(source, [0], tmp_path / "hoja.pdf")
    with pymupdf.open(target) as doc:
        assert words(doc) == ["PARED"]


def test_closing_takes_the_list_away(window, tmp_path, wait_until):
    open_plan(window, tmp_path, wait_until)
    window.feature_actions["layers"].trigger()
    panel = window.side_panel
    view = window.pdf_view
    view.close_document()
    assert view.layers == () and not panel.layers.items()
    assert panel.tab is not Tab.LAYERS and panel.tab_buttons[Tab.LAYERS].isHidden()


def test_no_tab_is_cut_short(window, tmp_path, wait_until):
    open_plan(window, tmp_path, wait_until)
    window.show()
    window.feature_actions["layers"].trigger()
    panel = window.side_panel
    wait_until(lambda: panel.isVisible() and panel.width() >= panel.minimumWidth())
    for button in panel.tab_buttons.values():
        assert button.width() >= button.sizeHint().width()
    assert panel.width() < 480


def test_a_click_on_the_message_shows_the_layers(window, tmp_path, wait_until):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    open_plan(window, tmp_path, wait_until)
    window.show()
    message = window.long_message
    wait_until(message.isVisible)
    window.statusBar().clearMessage()  # as when the pointer passes over a button
    assert message.isVisible()
    QTest.mouseClick(message, Qt.MouseButton.LeftButton)
    assert window.side_panel.tab is Tab.LAYERS and window.side_dock.isVisible()
    assert not message.isVisible()
    window.statusBar().showMessage("Guardado")
    assert not message.isVisible(), "the next one is an ordinary message"
