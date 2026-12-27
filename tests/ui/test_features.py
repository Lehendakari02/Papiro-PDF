"""Tests for the list of functions and the search used by the finder."""

from app.ui.features import FEATURES, MODES, Mode, features_of, search_features


def ids(query: str) -> list[str]:
    return [feature.id for feature in search_features(query)]


def test_every_mode_has_tools_and_ids_are_unique():
    for mode in MODES:
        assert features_of(mode)
    all_ids = [feature.id for feature in FEATURES]
    assert len(all_ids) == len(set(all_ids))


def test_empty_search_lists_everything():
    assert len(search_features("")) == len(FEATURES)
    assert len(search_features("   ")) == len(FEATURES)


def test_finds_functions_whatever_their_mode():
    assert ids("firmar")[:2] == ["sign_drawn", "sign_certificate"]
    assert ids("unir")[0] == "merge"
    assert ids("rotar")[0] == "rotate"


def test_ignores_accents_and_capitals():
    assert ids("indice")[0] == "outline"
    assert ids("ÍNDICE")[0] == "outline"
    assert ids("contrasena") == []  # "ñ" is not "n"
    assert ids("contraseña")[0] == "password"


def test_finds_by_other_words_people_use():
    assert "merge" in ids("juntar")
    assert "highlight" in ids("fosforito")
    assert "sign_certificate" in ids("dnie")
    assert "redact" in ids("censurar")


def test_several_words_must_all_match():
    assert ids("firmar certificado") == ["sign_certificate", "sign_close", "sign_many"]
    assert ids("firmar varios") == ["sign_many"]
    assert ids("firmar zzz") == []


def test_typing_a_mode_name_lists_its_functions():
    found = search_features("organizar")
    assert found and all(feature.mode is Mode.ORGANIZE for feature in found)


def test_nothing_found_gives_an_empty_list():
    assert search_features("xyzxyz") == []


def test_old_names_still_find_the_new_ones():
    """Task O.3: «Estudiar» is now «Anotar» and the library is «Carpeta de
    documentos»; whoever types the old name still gets there."""
    assert Mode.STUDY.value == "Anotar"
    study = {feature.id for feature in FEATURES if feature.mode is Mode.STUDY}
    assert set(ids("estudiar")) >= study
    assert set(ids("anotar")) >= study
    assert ids("biblioteca")[0] == "library"
    assert ids("temario")[0] == "library"
    assert ids("carpeta de documentos")[0] == "library"


def test_a_name_typed_as_it_is_comes_first():
    assert search_features("pdf en blanco")[0].id == "new_document"
    assert search_features("páginas en blanco")[0].id == "remove_blank_pages"


# What has its place in the window and no button of the bars nor menu: the box
# to search, the zoom control below, and the menus that «Sellos», «Firmar» and
# «Mis datos» open when pressed.
ELSEWHERE = {
    "search",
    "zoom_in",
    "zoom_out",
    "company_stamp",
    "received",
    "initials_everywhere",
    "my_signature",
    "my_data_edit",
}


def test_every_function_is_found_without_the_finder(window):
    """Julen (26/12/2026) could not find how to see two PDFs at once."""
    found, texts = set(), set()

    def walk(menu):
        menu.aboutToShow.emit()
        for action in menu.actions():
            found.add(action)
            texts.add(action.text().replace("&", "").rstrip("…"))
            if action.menu():
                walk(action.menu())

    for action in window.menuBar().actions():
        walk(action.menu())
    for bar in window.mode_toolbars.values():
        for action in bar.actions():
            found.add(action)
            button = bar.widgetForAction(action)
            menu = action.menu() or (button.menu() if hasattr(button, "menu") else None)
            if menu:
                walk(menu)
    lost = {
        feature.id
        for feature in FEATURES
        if window.feature_actions[feature.id] not in found and feature.name not in texts
    }
    assert lost == ELSEWHERE
    beside = window.feature_actions["beside"]
    assert beside in window.group_actions["two_views"].menu().actions(), "in Leer"
    assert beside in window.group_actions["more_study"].menu().actions(), "in Anotar too"
