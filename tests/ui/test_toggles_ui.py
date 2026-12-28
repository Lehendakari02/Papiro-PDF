"""The buttons that turn something on and off say the truth (task R.15).

A function named by what it is (a panel, a mode, a way of seeing) stays
pressed while it is on; one named by a verb that goes one way («Ocultar
anotaciones», «Ver dos documentos») changes its name to what it will do now.
"""

from app.ui.command_palette import CommandPalette
from app.ui.side_panel import Tab
from app.ui.theme import Paper


def open_samples(window, sample, *names):
    window.show_problem_dialogs = False
    for name in names:
        assert window.open_document(sample(name))


def test_the_panel_buttons_stay_pressed_while_their_panel_is_open(window, sample):
    open_samples(window, sample, "boe.pdf")
    thumbnails, outline = window.feature_actions["thumbnails"], window.feature_actions["outline"]
    assert not thumbnails.isChecked() and not outline.isChecked()
    thumbnails.trigger()
    assert thumbnails.isChecked() and not outline.isChecked()
    outline.trigger()
    assert outline.isChecked() and not thumbnails.isChecked()
    window.side_panel.set_tab(Tab.ANNOTATIONS)  # its own tabs, inside the panel
    assert window.feature_actions["annotations"].isChecked() and not outline.isChecked()
    window.side_panel.close_button.click()
    assert not any(
        window.feature_actions[name].isChecked()
        for name in ("thumbnails", "outline", "annotations")
    )


def test_without_a_document_nothing_stays_pressed(window):
    action = window.feature_actions["thumbnails"]
    action.trigger()  # «Abre primero un documento»
    assert not action.isChecked()
    window.feature_actions["translate"].trigger()
    assert not window.feature_actions["translate"].isChecked()


def test_reading_mode_is_pressed_while_the_paper_is_warm(window):
    action = window.feature_actions["reading_mode"]
    window.set_paper(Paper.WHITE, remember=False)
    assert not action.isChecked()
    action.trigger()
    assert window.paper is Paper.SEPIA and action.isChecked()
    window.set_paper(Paper.NIGHT, remember=False)  # from the menu Ver → Papel
    assert not action.isChecked()


def test_seeing_beside_says_how_to_stop(window, sample):
    open_samples(window, sample, "boe.pdf", "largo.pdf")
    action = window.feature_actions["beside"]
    assert action.text() == "Ver dos documentos"
    action.trigger()
    assert window.beside_page is not None
    assert action.text() == "Dejar de ver dos documentos"
    assert "sin cerrarlo" in action.toolTip()
    action.trigger()
    assert window.beside_page is None and action.text() == "Ver dos documentos"
    assert "dos documentos" in action.toolTip()


def test_the_finder_says_what_the_function_will_do_now(window, sample):
    open_samples(window, sample, "boe.pdf")
    window.toggle_annotations()
    palette = CommandPalette(window)
    palette.query.setText("mostrar anotaciones")
    assert palette.results.item(0).text().startswith("Mostrar anotaciones")
    window.toggle_annotations()
    palette = CommandPalette(window)
    palette.query.setText("ocultar anotaciones")
    assert palette.results.item(0).text().startswith("Ocultar anotaciones")
