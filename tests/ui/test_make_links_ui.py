"""«Enlazar a…» a web or another page, and changing or taking away links (task H.4)."""

import pymupdf
import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialogButtonBox

from app.core.doc_links import DocLink
from app.core.outline import OutlineEntry
from app.core.page_links import PageLink
from app.ui.link_dialog import DOCUMENT, PAGE, WEB, LinkDialog, LinkTarget
from tests.ui.test_forms_ui import settle
from tests.ui.test_page_links_ui import INSIDE, place_of, view  # noqa: F401
from tests.ui.test_page_links_ui import WEB as WEB_BOX


def addresses(view) -> list[str]:  # noqa: F811
    return sorted(link.address for link in view.page_links_of(0))


def actions(view, box) -> dict:  # noqa: F811
    return {action.text(): action for action in view.context_menu(place_of(view, box)).actions()}


def test_words_are_linked_to_a_web_and_to_a_page(window, view, wait_until, tmp_path):  # noqa: F811
    view.select((0, 0), (0, 8))
    window.link_answer = LinkTarget("https://www.ejemplo.es")
    assert window.link_selection()
    settle(view, wait_until)
    wait_until(lambda: "https://www.ejemplo.es" in addresses(view))
    made = next(link for link in view.page_links_of(0) if link.name)
    assert made.line, "with its blue line"
    view.select((0, 0), (0, 8))
    window.link_answer = LinkTarget(page=4)
    assert window.link_selection()
    settle(view, wait_until)
    wait_until(lambda: any(link.page == 4 for link in view.page_links_of(0)))
    assert "5" in window.statusBar().currentMessage()
    assert view.undo() and view.undo()
    settle(view, wait_until)
    wait_until(lambda: len(view.page_links_of(0)) == 3)


def test_the_right_button_changes_and_takes_away_any_link(window, view, wait_until):  # noqa: F811
    offered = actions(view, WEB_BOX)
    window.link_answer = LinkTarget("https://nueva.es")
    offered["Cambiar el enlace…"].trigger()
    settle(view, wait_until)
    wait_until(lambda: "https://nueva.es" in addresses(view))
    assert "https://www.boe.es" not in addresses(view)
    assert view.undo()
    settle(view, wait_until)
    wait_until(lambda: "https://www.boe.es" in addresses(view))
    actions(view, INSIDE)["Quitar el enlace"].trigger()
    settle(view, wait_until)
    wait_until(lambda: len(view.page_links_of(0)) == 2)
    assert view.undo()
    settle(view, wait_until)
    wait_until(lambda: len(view.page_links_of(0)) == 3)


def test_the_address_is_copied_and_the_link_opened(window, view):  # noqa: F811
    offered = actions(view, WEB_BOX)
    offered["Copiar la dirección"].trigger()
    assert QGuiApplication.clipboard().text() == "https://www.boe.es"
    offered["Abrir el enlace"].trigger()
    assert window.opened == ["https://www.boe.es"]
    assert "Quitar el enlace" not in actions(view, pymupdf.Rect(72, 350, 200, 370))


@pytest.fixture
def ask(window):
    made = []

    def make(words="unas palabras", now=None, outline=None):
        made.append(LinkDialog(words, [], [], "", window, 10, outline, now))
        return made[-1]

    yield make
    for dialog in made:
        dialog.deleteLater()


def test_an_address_is_asked_until_it_is_one(ask):
    dialog = ask()
    assert dialog.kinds.checkedId() == WEB
    dialog.accept()
    assert dialog.answer is None and not dialog.wrong.isHidden()
    dialog.address.setText("www.ejemplo.es")
    assert dialog.wrong.isHidden()
    dialog.line.setChecked(False)
    dialog.accept()
    assert dialog.answer == LinkTarget("https://www.ejemplo.es", line=False)


def test_words_that_are_an_address_are_offered(ask):
    assert ask("www.boe.es").address.text() == "www.boe.es"
    assert ask("el BOE").address.text() == ""


def test_a_page_or_a_section_of_the_index(ask):
    outline = [OutlineEntry(1, "Uno", 2), OutlineEntry(2, "Dentro", 5, 120.0)]
    dialog = ask(outline=outline)
    dialog.kinds.button(PAGE).setChecked(True)
    dialog.page.setValue(4)
    dialog.accept()
    assert dialog.answer == LinkTarget(page=3)
    dialog = ask(outline=outline)
    dialog.kinds.button(PAGE).setChecked(True)
    dialog.section.setCurrentIndex(2)
    dialog.section.activated.emit(2)
    dialog.accept()
    assert dialog.answer == LinkTarget(page=5, top=120.0)
    assert dialog.page.maximum() == 10


def test_changing_starts_with_where_it_goes_now(ask):
    box = (0.0, 0.0, 1.0, 1.0)
    dialog = ask(now=PageLink(box, "mailto:ana@ejemplo.es"))
    assert dialog.kinds.checkedId() == WEB and dialog.address.text() == "ana@ejemplo.es"
    dialog = ask(now=PageLink(box, page=6))
    assert dialog.kinds.checkedId() == PAGE and dialog.page.value() == 7
    dialog = ask(now=DocLink("", box, "otro.pdf", 0, None))
    assert dialog.kinds.checkedId() == DOCUMENT
    assert dialog.line.isHidden(), "it has a dotted line of its own"
    assert dialog.findChild(QDialogButtonBox) is not None
