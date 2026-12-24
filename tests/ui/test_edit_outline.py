"""Tests for changing the document's index from the side panel (task H.6)."""

import pymupdf
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView

from app.ui.side_panel import Tab

At = QAbstractItemView.DropIndicatorPosition


def open_with(window, tmp_path, wait_until, toc=()):
    window.show_problem_dialogs = False
    path = tmp_path / "apuntes.pdf"
    with pymupdf.open() as doc:
        for number in range(6):
            page = doc.new_page()
            page.insert_text((72, 100), f"Tema {number + 1}. La historia", fontsize=16)
            page.insert_text((72, 140), "Un texto cualquiera.")
        doc.set_toc([list(entry) for entry in toc])
        doc.save(path)
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    window.edit_outline()
    assert window.side_panel.tab is Tab.OUTLINE
    return view, window.side_panel.outline, path


TOC = ((1, "Uno", 1), (2, "Uno A", 2), (1, "Dos", 4), (1, "Tres", 5))


def shown(view):
    return [(entry.level, entry.title, entry.page) for entry in view.outline]


def entry_of(view, title):
    return next(entry for entry in view.outline if entry.title == title)


def test_a_document_without_index_gets_one_from_its_titles(window, tmp_path, wait_until):
    view, tree, path = open_with(window, tmp_path, wait_until)
    panel = window.side_panel
    assert panel.stack.currentWidget() is panel.no_outline
    assert panel.add_section_button.isVisibleTo(panel)
    offered = []

    def answer(_window, label, title):
        offered.append((label, title))
        return title or "Sin título"

    tree.ask_section = answer
    view.scroll_to_page(3)
    wait_until(lambda: view.current_page == 3 and 3 in view._texts)
    panel.add_section_button.click()
    wait_until(lambda: [entry.page for entry in view.outline] == [3])
    assert "página 4" in offered[0][0]
    view.scroll_to_page(1)
    wait_until(lambda: view.current_page == 1 and 1 in view._texts)
    view.select((1, 0), (1, 6))  # the words selected are its title
    panel.add_section_button.click()
    wait_until(lambda: len(view.outline) == 2)
    assert offered[1][1] == "Tema 2"
    assert shown(view)[0] == (1, "Tema 2", 1), "in the order of the pages"
    assert view.outline[0].top is not None and 70 < view.outline[0].top < 100
    assert panel.stack.currentWidget() is tree
    window.save_document()
    wait_until(lambda: not view.saving)
    with pymupdf.open(path) as doc:
        assert [entry[2] for entry in doc.get_toc()] == [2, 4]


def test_cancelling_adds_nothing(window, tmp_path, wait_until):
    view, tree, _path = open_with(window, tmp_path, wait_until)
    tree.ask_section = lambda *_said: ""
    tree.add()
    assert not view._changing and not view.modified


def test_dragging_orders_and_nests_and_the_tree_stays_open(window, tmp_path, wait_until):
    view, tree, _path = open_with(window, tmp_path, wait_until, TOC)
    wait_until(lambda: tree.topLevelItemCount() == 3)
    tree.topLevelItem(0).setExpanded(True)
    assert tree.drop(entry_of(view, "Tres"), entry_of(view, "Dos"), At.OnItem)
    wait_until(lambda: (2, "Tres", 4) in shown(view))
    assert tree.topLevelItem(0).isExpanded(), "what was open stays open"
    assert tree.currentItem().text(0) == "Tres" and tree.topLevelItem(1).isExpanded()
    assert tree.drop(entry_of(view, "Dos"), entry_of(view, "Uno"), At.AboveItem)
    wait_until(lambda: [title for _level, title, _page in shown(view)][:2] == ["Dos", "Tres"])
    assert not tree.drop(entry_of(view, "Dos"), entry_of(view, "Tres"), At.OnItem), "inside itself"
    assert tree.drop(entry_of(view, "Dos"), None, At.OnViewport)
    wait_until(lambda: [title for _level, title, _page in shown(view)][-2:] == ["Dos", "Tres"])
    assert tree.drop(entry_of(view, "Tres"), entry_of(view, "Uno"), At.BelowItem, True)
    wait_until(lambda: shown(view)[1] == (2, "Tres", 4))
    for _ in range(4):
        assert view.undo()
        wait_until(lambda: not view._changing)
    wait_until(lambda: shown(view) == [(level, title, page - 1) for level, title, page in TOC])


def test_the_keyboard_renames_moves_and_takes_away(window, tmp_path, wait_until):
    view, tree, _path = open_with(window, tmp_path, wait_until, TOC)
    wait_until(lambda: tree.topLevelItemCount() == 3)
    tree.setCurrentItem(tree.topLevelItem(1))
    tree.ask_section = lambda _window, _label, title: f"{title} (bis)"
    QTest.keyClick(tree, Qt.Key.Key_F2)
    wait_until(lambda: tree.topLevelItem(1).text(0) == "Dos (bis)")
    assert tree.currentItem() is tree.topLevelItem(1)
    QTest.keyClick(tree, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: (2, "Dos (bis)", 3) in shown(view))
    QTest.keyClick(tree, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: (1, "Dos (bis)", 3) in shown(view))
    QTest.keyClick(tree, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: shown(view)[0] == (1, "Dos (bis)", 3))
    QTest.keyClick(tree, Qt.Key.Key_Delete)
    wait_until(lambda: len(view.outline) == 3)
    assert "ya no está en el índice" in window.statusBar().currentMessage()


def test_the_menu_offers_only_what_can_be_done(window, tmp_path, wait_until):
    view, tree, _path = open_with(window, tmp_path, wait_until, TOC)
    wait_until(lambda: tree.topLevelItemCount() == 3)
    can = {action.text(): action.isEnabled() for action in tree.menu_for(view.outline[0]).actions()}
    assert not can["Subir"] and can["Bajar"] and not can["Sacar un nivel"]
    assert "Quitar apartado, con los de dentro" in can
    assert [action.text() for action in tree.menu_for(None).actions()] == ["Añadir apartado…"]
    assert view.add_bookmark("Mío")
    wait_until(lambda: any(entry.bookmark for entry in view.outline))
    group, mine, *_rest = view.outline
    assert [action.text() for action in tree.menu_for(group).actions()] == ["Añadir apartado…"]
    assert "Quitar marcador" in [action.text() for action in tree.menu_for(mine).actions()]
    assert not tree.drop(mine, entry_of(view, "Dos"), At.OnItem)
    assert not tree.drop(entry_of(view, "Dos"), group, At.OnItem)


def test_a_section_can_lead_somewhere_else(window, tmp_path, wait_until):
    view, tree, _path = open_with(window, tmp_path, wait_until, TOC)
    wait_until(lambda: tree.topLevelItemCount() == 3)
    view.scroll_to_page(5)
    wait_until(lambda: view.current_page == 5)
    tree.point_here(entry_of(view, "Dos"))
    wait_until(lambda: entry_of(view, "Dos").page == 5)


def test_a_click_goes_to_the_very_place(window, sample, wait_until):
    window.open_document(sample("boe.pdf"))
    view = window.pdf_view
    wait_until(lambda: view.outline)
    entry = next(entry for entry in view.outline if entry.title == "Artículo 5.")
    view.go_to_outline(entry)
    page, top = view._top_shown()
    assert page == entry.page and 100 < top < entry.top
