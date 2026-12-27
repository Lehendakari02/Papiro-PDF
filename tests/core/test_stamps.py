"""Tests for quick marks and stamps."""

import json
from datetime import date, datetime

import pymupdf
import pytest

from app.core import pictures, stamps
from app.core.commands import command_from_dict
from app.core.drawing import AddInk
from app.core.stamps import CHECK, CROSS, DOT, OWN, TODAY, Stamp, mark_order, own_stamps


def test_marks_are_drawings_centred_at_the_click(tmp_path):
    doc = pymupdf.open()
    doc.new_page()
    for kind in (CHECK, CROSS, DOT):
        order = mark_order(kind, 0, 100, 200, 12)
        assert isinstance(order, AddInk)
        xs = [x for stroke in order.strokes for x, _ in stroke]
        ys = [y for stroke in order.strokes for _, y in stroke]
        assert min(xs) > 93 and max(xs) < 107 and min(ys) > 193 and max(ys) < 207, kind
        order.apply(doc)
    doc.save(tmp_path / "marcas.pdf")
    with pymupdf.open(tmp_path / "marcas.pdf") as saved:
        assert [a.type[1] for a in saved[0].annots()] == ["Ink", "Ink", "Ink"]


def test_the_words_of_a_stamp():
    assert Stamp(TODAY).text(date(2026, 11, 22)) == "22/11/2026"
    assert Stamp(OWN, "Pagado").text() == "Pagado"
    assert Stamp(CHECK).text() == ""
    kept = own_stamps(["Pagado", " Pagado ", "", 3, "Copia", {"texto": 3}, {"color": "azul"}])
    assert [stamp.words for stamp in kept] == ["Pagado", "Copia"], "also the ones of before"
    blue = stamps.own_stamp("Conforme\n\n  Ana   Ruiz", stamps.BLUE, dated=True)
    assert own_stamps([blue.to_setting()]) == [blue] and blue.name == "Conforme Ana Ruiz"
    assert own_stamps([{"texto": "A", "color": "fucsia"}])[0].color == stamps.RED


def test_a_stamp_with_words_is_a_framed_picture_in_its_colour():
    blue = stamps.own_stamp("COPIA", stamps.BLUE, dated=True)
    png, words = stamps.own_picture(blue, date(2026, 12, 27))
    assert words == "COPIA 27/12/2026"
    picture = pymupdf.Pixmap(png)
    red, _green, blue_ink, alpha = picture.pixel(picture.width // 2, round(1.2 * 8))
    assert alpha == 255 and blue_ink > red, "the frame, in blue"
    taller = pymupdf.Pixmap(stamps.own_picture(stamps.own_stamp("COPIA"))[0])
    assert taller.height < picture.height, "without the date it is shorter"


def test_nothing_kept_gives_no_stamps():
    assert own_stamps(None) == []


# ---- stamps made of a picture (O.5) ---------------------------------------------


def seal_scan(paper=235, ink=(200, 30, 40), logo=(250, 200, 0)) -> bytes:
    """A scan of a red ink seal with a yellow mark (a logo) on white paper."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 2400, 1600), 0)
    pix.clear_with(paper)
    pix.set_rect(pymupdf.IRect(800, 600, 1600, 640), ink)
    pix.set_rect(pymupdf.IRect(800, 900, 1600, 940), ink)
    pix.set_rect(pymupdf.IRect(1100, 700, 1300, 850), logo)
    return pix.tobytes("png")


def test_a_seal_loses_its_paper_but_keeps_its_light_colours():
    clean = pymupdf.Pixmap(stamps.clean_picture(seal_scan()))
    assert clean.alpha
    assert max(clean.width, clean.height) <= stamps.PICTURE_SIDE
    assert clean.pixel(0, 0)[3] == 0, "the paper is see-through"
    # The yellow of the logo is not paper (by its grey alone it would fade).
    assert (clean.width, clean.height) == (808, 348), "cut to what is printed"
    x, y = 400, 175
    red, green, blue, alpha = clean.pixel(x, y)
    assert alpha == 255 and red > 200 and blue < 60
    # The red ink keeps its colour.
    red, green, blue, alpha = clean.pixel(400, 22)
    assert alpha == 255 and red > 150 and green < 80


def test_a_blank_picture_is_no_seal():
    from app.core.my_signature import SignatureError

    blank = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), 0)
    blank.clear_with(240)
    with pytest.raises(SignatureError):
        stamps.clean_picture(blank.tobytes("png"))


def test_picture_stamps_are_kept_and_forgotten(tmp_path):
    folder = tmp_path / "sellos"
    png = stamps.clean_picture(seal_scan())
    stored = stamps.add_picture_stamp(folder, None, "  Sello de  Naviera  ", png)
    stored = stamps.add_picture_stamp(folder, stored, "Logotipo", png)
    found = stamps.picture_stamps(json.loads(json.dumps(stored)))
    assert [name for name, _file in found] == ["Sello de Naviera", "Logotipo"]
    assert stamps.load_picture(folder, found[0][1]) == png
    assert not list(folder.glob("*.tmp")), "written whole"
    stored = stamps.forget_picture_stamp(folder, stored, found[0][1])
    assert [name for name, _file in stamps.picture_stamps(stored)] == ["Logotipo"]
    assert not (folder / found[0][1]).exists(), "its picture goes too"


def test_picture_stamps_never_point_out_of_their_folder(tmp_path):
    (tmp_path / "secreto.png").write_bytes(b"x")
    folder = tmp_path / "sellos"
    bad = [
        {"nombre": "a", "archivo": "../secreto.png"},
        {"nombre": "b", "archivo": "C:\\x.png"},
        {"nombre": "c", "archivo": "sello.exe"},
        {"nombre": "", "archivo": "sello-1.png"},
        "nada",
        {"nombre": "d", "archivo": "sello-1.png"},
    ]
    assert stamps.picture_stamps(bad) == [("d", "sello-1.png")]
    assert stamps.load_picture(folder, "../secreto.png") is None
    stamps.forget_picture_stamp(folder, bad, "../secreto.png")
    assert (tmp_path / "secreto.png").exists()


def test_a_stamp_picture_is_not_a_signature(tmp_path):
    png = stamps.clean_picture(seal_scan())
    doc = pymupdf.open()
    doc.new_page()
    order = pictures.AddPicture(0, (100, 100, 210, 150), png, "papiro-pdf-sello", "Sello", False)
    assert not pictures.puts_picture(order), "saving does not propose «-firmado»"
    again = command_from_dict(json.loads(json.dumps(order.to_dict())))
    assert again == order, "the journal keeps it as it is"
    signature = pictures.AddPicture(0, (100, 100, 210, 150), png, "papiro-pdf-firma", "Firma")
    assert pictures.puts_picture(signature)
    assert "signs" not in signature.to_dict(), "journals written before read the same"
    order.apply(doc)
    doc.save(tmp_path / "sellado.pdf")
    with pymupdf.open(tmp_path / "sellado.pdf") as saved:
        page = saved[0]
        found = [(a.type[1], a.info["subject"], a.info["content"]) for a in page.annots()]
    assert found == [("Stamp", "Sello", "")], "a comment would show a balloon over it in Edge"


# ---- «Recibido» with its date, time and number ----------------------------------

NOW = datetime(2026, 11, 30, 9, 5)


def test_received_says_date_time_and_entry_number():
    received = stamps.Received()
    assert stamps.received_lines(received, NOW) == [
        "RECIBIDO",
        "30/11/2026  09:05",
        "N.º de entrada: 2026/0001",
    ]
    received = received.given(NOW).given(NOW)
    assert stamps.received_lines(received, NOW)[-1] == "N.º de entrada: 2026/0003"
    plain = stamps.Received(numbered=False, with_time=False, heading="Naviera, S.L.")
    assert stamps.received_lines(plain, NOW) == ["Naviera, S.L.", "RECIBIDO", "30/11/2026"]
    running = stamps.Received(yearly=False, next_number=41)
    assert stamps.received_lines(running, NOW)[-1] == "N.º de entrada: 0041"


def test_the_numbers_start_again_each_new_year():
    received = stamps.Received(next_number=57, year=2026)
    new_year = datetime(2027, 1, 2, 8, 0)
    assert received.number_now(NOW) == 57
    assert received.number_now(new_year) == 1
    assert received.given(new_year).number_now(new_year) == 2
    always = stamps.Received(yearly=False, next_number=57, year=2026)
    assert always.number_now(new_year) == 57


def test_received_settings_survive_anything_stored():
    received = stamps.Received(False, False, False, 12, 2026, "Empresa")
    assert stamps.Received.from_setting(json.loads(json.dumps(received.to_setting()))) == received
    assert stamps.Received.from_setting(None) == stamps.Received()
    broken = {"numerar": "sí", "siguiente": -4, "ano": True, "encabezado": 7}
    assert stamps.Received.from_setting(broken) == stamps.Received()


def test_received_picture_is_a_framed_red_stamp():
    lines = stamps.received_lines(stamps.Received(heading="Naviera Ejemplo, S.L."), NOW)
    pix = pymupdf.Pixmap(stamps.received_picture(lines, 1))
    assert pix.alpha
    width, height = pix.width / stamps.RECEIVED_ZOOM, pix.height / stamps.RECEIVED_ZOOM
    assert 100 < width < 200 and 40 < height < 90, "about 4 to 6 cm wide"
    assert pix.pixel(pix.width - 1, 0)[3] == 0, "round corners: see-through"
    red, green, blue, alpha = pix.pixel(round(1.2 * stamps.RECEIVED_ZOOM), pix.height // 2)
    assert alpha > 200 and red > 150 and green < 60, "the frame, in red"
