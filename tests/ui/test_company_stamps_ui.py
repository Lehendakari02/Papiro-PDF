"""Tests for the company seal made of a picture and the numbered «Recibido» (O.5)."""

import shutil
from datetime import datetime

import pymupdf
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from app.core import stamps
from app.core.drawing import PICTURE
from app.ui.stamp_dialogs import PictureStampDialog, ReceivedDialog
from tests.core.test_stamps import seal_scan
from tests.ui.test_forms_ui import place, settle

LEFT = Qt.MouseButton.LeftButton
NO_KEYS = Qt.KeyboardModifier.NoModifier


def opened(window, sample, tmp_path, wait_until):
    path = tmp_path / "escaneado.pdf"
    shutil.copy(sample("escaneado.pdf"), path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    return view


def test_the_dialog_cleans_the_seal_and_asks_for_a_name(qt_app, tmp_path):
    path = tmp_path / "sello.png"
    path.write_bytes(seal_scan())
    dialog = PictureStampDialog("Sello de Naviera, S.L.")
    assert not dialog.save_button.isEnabled(), "no picture yet"
    dialog.image_answer = str(path)
    assert dialog.choose_picture()
    assert dialog.save_button.isEnabled()
    assert pymupdf.Pixmap(dialog.png).pixel(0, 0)[3] == 0, "no paper"
    dialog.no_background.setChecked(False)
    assert pymupdf.Pixmap(dialog.png).pixel(0, 0)[3] == 255, "the background kept"
    dialog.name.setText("   ")
    assert not dialog.save_button.isEnabled(), "a stamp needs a name"


def test_a_company_seal_is_kept_and_put_with_a_click(window, sample, tmp_path, wait_until):
    view = opened(window, sample, tmp_path, wait_until)
    png = stamps.clean_picture(seal_scan())
    window.picture_stamp_answer = ("Sello de Naviera", png)
    assert window.new_picture_stamp()
    assert [name for name, _file in window.picture_stamps] == ["Sello de Naviera"]
    assert view.markup_tool == "stamp", "taken in hand at once"
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 200, 300))
    settle(view, wait_until)
    wait_until(lambda: [d.kind for d in view.drawings_of(0)] == [PICTURE])
    seal = view.drawings_of(0)[0]
    assert seal.description == "Sello de Naviera"
    assert seal.rect[0] < 200 < seal.rect[2] and seal.rect[1] < 300 < seal.rect[3]
    assert abs((seal.rect[2] - seal.rect[0]) - stamps.PICTURE_WIDTH) < 1
    assert not view.signed_by_hand, "a seal is not a signature: no «-firmado»"
    # It is in the menu, with its picture, from then on.
    window.pdf_view.use_stamp(None)
    menu = window.show_stamps()
    action = next(a for a in menu.actions() if a.text() == "Sello de Naviera")
    assert not action.icon().isNull()
    menu.close()
    window.forget_picture_stamp(window.picture_stamps[0][1])
    assert window.picture_stamps == []
    assert not list((window.stamps_folder).glob("*.png"))


def test_each_received_gets_the_next_number(window, sample, tmp_path, wait_until):
    view = opened(window, sample, tmp_path, wait_until)
    year = datetime.now().year
    window.received_answer = stamps.Received(next_number=7, year=year, heading="Naviera, S.L.")
    assert window.set_up_received()
    menu = window.show_stamps()
    label = f"Recibido (con fecha y n.º {year}/0007)"
    action = next(a for a in menu.actions() if a.text() == label)
    action.trigger()
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 150, 150))
    QTest.mouseClick(view.viewport(), LEFT, NO_KEYS, place(view, 0, 150, 400))
    settle(view, wait_until)
    wait_until(lambda: len(view.drawings_of(0)) == 2)
    words = sorted(d.description for d in view.drawings_of(0))
    assert all(w.startswith("Naviera, S.L. RECIBIDO ") for w in words)
    assert [w[-9:] for w in words] == [f"{year}/0007", f"{year}/0008"]
    assert window.received.number_now(datetime.now()) == 9
    assert not view.signed_by_hand


def test_the_received_window_keeps_what_is_chosen(qt_app):
    now = datetime(2026, 11, 30, 10, 0)
    dialog = ReceivedDialog(stamps.Received(next_number=3, year=2026), ["Naviera, S.L."])
    assert dialog.heading.findText("Naviera, S.L.") > 0, "the companies of «Mis datos»"
    dialog.next_number.setValue(120)
    dialog.with_time.setChecked(False)
    dialog.heading.setCurrentText("  Naviera,   S.L. ")
    chosen = dialog.received(now)
    assert (chosen.next_number, chosen.year, chosen.with_time) == (120, 2026, False)
    assert chosen.heading == "Naviera, S.L."
    dialog.numbered.setChecked(False)
    assert not dialog.next_number.isEnabled()


def test_what_is_in_hand_is_seen_under_the_mouse(window, sample, tmp_path, wait_until):
    path = tmp_path / "hoja.pdf"
    shutil.copy(sample("escaneado.pdf"), path)
    window.show_problem_dialogs = False
    assert window.open_document(path)
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    for stamp in (
        stamps.Stamp(stamps.CHECK),
        stamps.Stamp(stamps.TODAY),
        stamps.own_stamp("COPIA", stamps.BLUE),
    ):
        window.use_stamp(stamp)
        view._show_ghost(place(view, 0, 200, 300))
        page, (x0, y0, x1, y1) = view._ghost
        assert page == 0 and x0 < 200 < x1 and y0 < 300 < y1, stamp.kind
    window.put_received()
    view._show_ghost(place(view, 0, 200, 300))
    assert view._ghost is not None and window.received.next_number == 1, "only looking"
    view.put_stamp(view.stamp, 0, 200, 300)
    assert window.received.next_number == 2 and view._ghost_look is None
    view.use_stamp(None)
    assert view._ghost is None
