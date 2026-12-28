"""Tests for «Editar texto»: whole paragraphs are found, rewritten, moved and
taken away, and what lies under them makes room."""

import json
import struct
from pathlib import Path

import pymupdf
import pytest

from app.core import paragraphs, scan_read, text_edit
from app.core.commands import CommandError, command_from_dict
from app.core.paragraphs import (
    CENTRED,
    JUSTIFIED,
    LEFT,
    LEVEL,
    LOWERED,
    RAISED,
    RIGHT,
    Format,
    cleaned,
    counted,
    edit_paragraph,
    next_marker,
    number_for,
    page_paragraphs,
)

EJEMPLOS = Path(__file__).parents[1] / "ejemplos"
LONG = (
    "La duración del contrato será de cinco años desde la fecha de la firma. Llegado el "
    "vencimiento, el contrato se prorrogará por plazos anuales hasta un máximo de tres años."
)
ALIGN = {LEFT: 0, CENTRED: 1, RIGHT: 2, JUSTIFIED: 3}


@pytest.fixture(autouse=True)
def no_fonts_of_this_computer(monkeypatch):
    monkeypatch.setattr(text_edit, "font_folders", lambda: [])
    monkeypatch.setattr(text_edit, "_installed", None)


def new_doc(*pieces, width=400, height=400):
    """A page with pieces of text: (text, top, align) or (text, box, align)."""
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    for text, where, align in pieces:
        box = where if isinstance(where, tuple) else (50, where, width - 50, height)
        left = page.insert_textbox(box, text, fontsize=11, fontname="helv", align=ALIGN[align])
        assert left >= 0, "the test writes more than fits"
    return doc


def found(doc, start, page=0):
    everything, _why = page_paragraphs(doc, page)
    return next(one for one in everything if one.text.startswith(start))


def texts(doc, page=0):
    return [one.text for one in page_paragraphs(doc, page)[0]]


def change(doc, start, text, page=0, **more):
    order = edit_paragraph(found(doc, start, page), text, **more).prepared(doc)
    order.apply(doc)
    return order


# ---- finding them ------------------------------------------------------------


def test_the_lines_of_a_paragraph_go_together():
    doc = new_doc(("Un título corto", 40, LEFT), (LONG, 70, JUSTIFIED), ("Otro más.", 150, LEFT))
    assert texts(doc) == ["Un título corto", LONG, "Otro más."]
    assert found(doc, "La duración").align == JUSTIFIED


@pytest.mark.parametrize("align", [LEFT, CENTRED, JUSTIFIED])
def test_how_it_is_aligned(align):
    doc = new_doc((LONG, 60, align))
    assert [one.align for one in page_paragraphs(doc, 0)[0]] == [align]


def test_a_line_against_the_right_margin():
    doc = new_doc((LONG, 60, JUSTIFIED), ("En Vitoria, a 3 de mayo", 150, RIGHT))
    assert found(doc, "En Vitoria").align == RIGHT


def test_two_columns_do_not_mix():
    left = "Texto de la columna de la izquierda, que ocupa varias líneas seguidas."
    right = "Texto de la columna de la derecha, que también ocupa varias líneas."
    doc = new_doc((left, (50, 60, 190, 200), LEFT), (right, (210, 60, 350, 200), LEFT))
    assert sorted(texts(doc)) == sorted([left, right])


def test_a_word_cut_by_a_hyphen_is_whole():
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((50, 60), "los interesados podrán presentar alega-", fontsize=11)
    page.insert_text((50, 74), "ciones en diez días.", fontsize=11)
    assert texts(doc) == ["los interesados podrán presentar alegaciones en diez días."]


def test_a_bullet_is_not_part_of_the_text():
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_text((50, 60), "1.", fontsize=11)
    page.insert_text((70, 60), "Primer punto", fontsize=11)
    assert texts(doc) == ["Primer punto"]
    change(doc, "Primer", "")
    assert not doc[0].get_text().strip(), "taken away, its number goes too"


def test_scanned_pages_say_why_there_is_nothing(sample):
    with pymupdf.open(sample("escaneado.pdf")) as doc:
        assert page_paragraphs(doc, 0) == ([], scan_read.UNREAD)


# ---- writing them again --------------------------------------------------------


def test_the_lines_are_made_again():
    doc = new_doc((LONG, 60, JUSTIFIED))
    new = LONG.replace("cinco años", "diez años enteros y seguidos")
    before = found(doc, "La duración")
    change(doc, "La duración", new)
    after = found(doc, "La duración")
    assert after.text == new
    assert after.align == JUSTIFIED
    assert after.box[0] == pytest.approx(before.box[0], abs=0.5)
    assert after.box[2] == pytest.approx(before.box[2], abs=1)


def test_the_lines_before_the_change_are_not_touched():
    doc = new_doc((LONG, 60, JUSTIFIED))
    first = doc[0].get_text("dict")["blocks"][0]["lines"][0]
    change(doc, "La duración", LONG.replace("tres años", "dos años"))
    again = doc[0].get_text("dict")["blocks"][0]["lines"][0]
    assert again["bbox"] == pytest.approx(first["bbox"], abs=0.01)


def test_only_the_new_words_change_their_look():
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_htmlbox((50, 40, 350, 150), "<p>Se firma a <b>tres de marzo</b> en Bilbao.</p>")
    change(doc, "Se firma", "Se firma siempre a tres de abril en Bilbao.")
    bold = "".join(
        span["text"]
        for block in doc[0].get_text("dict")["blocks"]
        for line in block["lines"]
        for span in line["spans"]
        if "Bold" in span["font"] or span["flags"] & 16
    )
    assert "".join(bold.split()) == "tresdeabril"


def test_what_is_under_it_makes_room_and_comes_back():
    doc = new_doc((LONG, 60, JUSTIFIED), ("Lo que sigue.", 125, LEFT))
    before = found(doc, "Lo que sigue").box
    order = change(doc, "La duración", LONG + " " + LONG)
    after = found(doc, "Lo que sigue").box
    assert after[1] > before[1] + 20
    assert found(doc, "La duración").box[3] < after[1]
    order.undo(doc)
    assert found(doc, "Lo que sigue").box == pytest.approx(before, abs=0.01)
    assert found(doc, "La duración").text == LONG


def test_taking_it_away_closes_the_gap():
    doc = new_doc(("Antes.", 40, LEFT), (LONG, 65, JUSTIFIED), ("Después.", 130, LEFT))
    before = found(doc, "Después").box
    change(doc, "La duración", "")
    after = found(doc, "Después").box
    assert texts(doc) == ["Antes.", "Después."]
    assert after[1] < before[1] - 30
    assert after[1] > found(doc, "Antes").box[3], "it does not touch what is above"


def test_nothing_else_moves_if_it_is_not_wanted():
    doc = new_doc(("Antes.", 40, LEFT), (LONG, 65, JUSTIFIED), ("Después.", 130, LEFT))
    before = found(doc, "Después").box
    change(doc, "La duración", "", flow=False)
    assert found(doc, "Después").box == before
    doc = new_doc((LONG, 65, JUSTIFIED), ("Después.", 130, LEFT))
    with pytest.raises(CommandError, match=paragraphs.NO_ROOM):
        change(doc, "La duración", LONG + " " + LONG, flow=False)


def test_the_foot_of_the_page_never_moves():
    doc = new_doc((LONG, 60, JUSTIFIED), ("Página 1", 380, LEFT))
    foot = found(doc, "Página").box
    change(doc, "La duración", LONG + " " + LONG)
    assert found(doc, "Página").box == foot
    change(doc, "La duración", "")
    assert found(doc, "Página").box == foot


def test_what_does_not_fit_in_the_page_is_refused():
    doc = new_doc((LONG, 250, JUSTIFIED), ("Página 1", 380, LEFT))
    before = doc[0].get_text()
    with pytest.raises(CommandError, match=paragraphs.NO_ROOM):
        change(doc, "La duración", " ".join([LONG] * 5))
    assert doc[0].get_text() == before


def test_it_is_moved_and_made_narrower():
    doc = new_doc((LONG, 60, LEFT))
    before = found(doc, "La duración")
    change(doc, "La duración", LONG, dx=20, dy=100)
    after = found(doc, "La duración")
    assert after.box[0] == pytest.approx(before.box[0] + 20, abs=0.1)
    assert after.box[1] == pytest.approx(before.box[1] + 100, abs=0.1)
    change(doc, "La duración", LONG, width=150)
    narrow = found(doc, "La duración")
    assert narrow.box[2] - narrow.box[0] <= 151
    assert narrow.box[3] > after.box[3] + 20


def test_it_cannot_leave_the_page():
    doc = new_doc((LONG, 60, LEFT))
    with pytest.raises(CommandError, match=paragraphs.NO_ROOM):
        change(doc, "La duración", LONG, dy=-300)


def test_a_line_broken_on_purpose():
    doc = new_doc(("Uno dos tres cuatro", 60, LEFT))
    change(doc, "Uno", "Uno dos\ntres cuatro")
    lines = [line for line in doc[0].get_text().splitlines() if line.strip()]
    assert [line.strip() for line in lines] == ["Uno dos", "tres cuatro"]


# ---- tables and frames ------------------------------------------------------------


def table_doc():
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=400)
    for y in (50, 80, 110):
        page.draw_line((50, y), (350, y))
    for x in (50, 200, 350):
        page.draw_line((x, 50), (x, 110))
    for x, y, text in ((55, 70, "Folios"), (205, 70, "4,20"), (55, 100, "Carpetas"),
                       (205, 100, "1,10"), (50, 140, "Debajo de la tabla.")):  # fmt: skip
        page.insert_text((x, y), text, fontsize=11)
    return doc


def rules(doc):
    return sorted(
        tuple(round(value) for value in drawing["rect"]) for drawing in doc[0].get_drawings()
    )


def test_each_cell_is_apart():
    assert sorted(texts(table_doc())) == sorted(
        ["Folios", "4,20", "Carpetas", "1,10", "Debajo de la tabla."]
    )


def test_a_row_of_a_table_grows_with_its_text():
    doc = table_doc()
    change(doc, "Folios", "Folios de papel reciclado blanco para la oficina de abajo")
    down = found(doc, "Carpetas").box[1] - found(table_doc(), "Carpetas").box[1]
    assert down > 10
    assert found(doc, "1,10").box[1] == pytest.approx(found(doc, "Carpetas").box[1], abs=0.1)
    assert found(doc, "4,20").box == found(table_doc(), "4,20").box
    assert found(doc, "Folios").box[2] < 200, "it does not leave its cell"
    across = [rule[1] for rule in rules(doc) if rule[1] == rule[3]]
    assert sorted(across) == pytest.approx([50, 80 + down, 110 + down], abs=1)
    upright = [rule for rule in rules(doc) if rule[0] == rule[2]]
    assert all(rule[1] == 50 and rule[3] == pytest.approx(110 + down, abs=1) for rule in upright)


def test_a_box_with_a_background_grows_and_does_not_hide_the_text():
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.draw_rect((50, 50, 350, 75), fill=(0.8, 0.9, 1), color=(0, 0, 0))
    page.insert_text((55, 67), "Un aviso dentro de un recuadro.", fontsize=11)
    change(doc, "Un aviso", "Un aviso dentro de un recuadro, bastante más largo que antes.")
    assert found(doc, "Un aviso").box[3] < rules(doc)[0][3]
    picture = doc[0].get_pixmap(clip=(55, 55, 345, 90))
    assert min(picture.samples) < 90, "the letters are seen over the background"


# ---- the rest --------------------------------------------------------------------


def test_links_go_with_their_words():
    doc = new_doc(("Consulta la ley de contratos en la red.", 60, LEFT))
    rect = doc[0].search_for("contratos")[0]
    doc[0].insert_link({"kind": pymupdf.LINK_URI, "from": rect, "uri": "https://example.org"})
    change(doc, "Consulta", "Consulta siempre antes la ley de contratos en la red.")
    link = doc[0].get_links()[0]
    now = doc[0].search_for("contratos")[0]
    assert link["from"].x0 == pytest.approx(now.x0, abs=1)
    assert link["uri"] == "https://example.org"


def marked(doc):
    page = doc[0]
    (annot,) = page.annots()
    return pymupdf.Rect(annot.vertices[0], annot.vertices[3])


def test_a_highlight_goes_with_its_words():
    doc = new_doc((LONG, 60, JUSTIFIED))
    page = doc[0]
    page.add_highlight_annot(page.search_for("vencimiento"))
    order = change(doc, "La duración", LONG.replace("cinco años", "cinco años enteros y seguidos"))
    now = doc[0].search_for("vencimiento")[0]
    box = marked(doc)
    assert (box.x0, box.x1) == pytest.approx((now.x0, now.x1), abs=1)
    assert (box.y0, box.y1) == pytest.approx((now.y0, now.y1), abs=1)
    order.undo(doc)
    change(doc, "La duración", LONG, dy=100)
    box = marked(doc)
    assert box.y0 == pytest.approx(doc[0].search_for("vencimiento")[0].y0, abs=1)
    change(doc, "La duración", "")
    assert not list(doc[0].annots())


def test_letters_drawn_joined_are_read_apart():
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_htmlbox((50, 40, 350, 150), "<p>Se firma en la oficina de Bilbao.</p>")
    assert texts(doc) == ["Se firma en la oficina de Bilbao."]
    change(doc, "Se firma", "Se firma en la oficina de Vitoria.")
    assert texts(doc) == ["Se firma en la oficina de Vitoria."]


def test_a_joined_letter_ends_where_it_is_drawn(monkeypatch):
    """In «ti» drawn as one, the box of the «i» is empty and at the start of
    the «t»: a space came out after it («menti ra»)."""
    read = text_edit._read_trace

    def joined(page):
        spans, glyphs = read(page)
        for one, other in zip(glyphs, glyphs[1:], strict=False):
            if one.letter + other.letter == "ti":
                one.box = (*one.box[:2], other.box[2], one.box[3])
                other.gid, other.x = -1, one.x
                other.box = (one.box[0], one.box[1], one.box[0], one.box[3])
        return spans, glyphs

    monkeypatch.setattr(text_edit, "_read_trace", joined)
    assert texts(new_doc(("Es una mentira repartida.", 50, LEFT))) == ["Es una mentira repartida."]


@pytest.mark.parametrize(
    ("name", "serifs"),
    [("Inter-Regular", False), ("Lato", False), ("Garamond", True), ("LiberationSerif", True)],
)
def test_the_serifs_of_a_font_that_says_nothing_of_them(name, serifs):
    family = paragraphs._kind_of(f"ABCDEF+{name}", text_edit.SERIF)
    assert family == ("serif" if serifs else "sans")
    spare = text_edit._spare_font(name, text_edit.SERIF).label
    assert spare == ("Times" if serifs else "Helvetica")


def test_an_underline_goes_with_its_words():
    doc = new_doc(("Lee la palabra subrayada ahora.", 60, LEFT))
    rect = doc[0].search_for("subrayada")[0]
    doc[0].draw_line((rect.x0, rect.y1 - 1.5), (rect.x1, rect.y1 - 1.5), width=0.6)
    change(doc, "Lee", "Lee con calma la palabra subrayada ahora.")
    now = doc[0].search_for("subrayada")[0]
    (line,) = doc[0].get_drawings()
    assert (line["rect"].x0, line["rect"].x1) == pytest.approx((now.x0, now.x1), abs=1)


def test_the_new_text_is_read_in_its_place():
    doc = new_doc(("Uno.", 40, LEFT), (LONG, 60, LEFT), ("Tres.", 150, LEFT))
    change(doc, "La duración", "Dos, muy corto.")
    words = [word[4] for word in doc[0].get_text("words", sort=False)]
    assert words == ["Uno.", "Dos,", "muy", "corto.", "Tres."]


def test_the_order_is_written_down_and_read_back():
    doc = new_doc((LONG, 60, LEFT))
    order = edit_paragraph(found(doc, "La"), "Otra cosa.", dx=5, dy=5, width=120).prepared(doc)
    again = command_from_dict(json.loads(json.dumps(order.to_dict())))
    assert again == order
    again.apply(doc)
    assert texts(doc) == ["Otra cosa."]
    again.undo(doc)
    assert texts(doc) == [LONG]


def test_nothing_changed_is_no_order():
    doc = new_doc((LONG, 60, LEFT))
    assert edit_paragraph(found(doc, "La"), LONG + "  ") is None


def test_a_paragraph_that_is_not_there_any_more():
    doc = new_doc((LONG, 60, LEFT))
    order = edit_paragraph(found(doc, "La"), "Otra")
    with pytest.raises(CommandError, match=text_edit.NOT_THERE):
        order.prepared(new_doc(("Nada que ver.", 60, LEFT)))


def test_a_real_law(sample):
    """Every paragraph of a page of the BOE can be changed and put back."""
    with pymupdf.open(sample("boe.pdf")) as doc:
        before = doc[5].get_text("words")
        everything, _why = page_paragraphs(doc, 5)
        assert len(everything) > 20
        for one in everything[3:15:4]:
            new = one.text + " " + one.text.split()[0]  # letters its font has
            order = edit_paragraph(one, new).prepared(doc)
            assert order.look == text_edit.LOOK_SAME
            order.apply(doc)
            assert new in texts(doc, 5)
            order.undo(doc)
            assert doc[5].get_text("words") == before


# ---- another look ------------------------------------------------------------------


def looks_of(doc) -> dict:
    """What each word looks like: (bold, italics, size, colour)."""
    found = {}
    for block in doc[0].get_text("dict")["blocks"]:
        for line in block["lines"]:
            for span in line["spans"]:
                for word in span["text"].split():
                    found[word] = (
                        "Bold" in span["font"],
                        "Oblique" in span["font"] or "Italic" in span["font"],
                        round(span["size"], 1),
                        span["color"],
                    )
    return found


def test_some_words_get_another_look():
    doc = new_doc((LONG, 60, JUSTIFIED))
    at = LONG.index("cinco años")
    looks = (
        Format(at, at + 10, bold=True, color=(1.0, 0.0, 0.0)),
        Format(at, at + 5, italic=True),
    )
    order = change(doc, "La duración", LONG, formats=looks)
    now = looks_of(doc)
    assert now["cinco"] == (True, True, 11.0, 0xFF0000)
    assert now["años"][:2] in ((True, False), (False, False))
    assert now["contrato"] == (False, False, 11.0, 0)
    assert texts(doc) == [LONG]
    again = command_from_dict(json.loads(json.dumps(order.to_dict())))
    assert again == order
    order.undo(doc)
    assert looks_of(doc)["cinco"] == (False, False, 11.0, 0)


def test_a_bigger_title_makes_room():
    doc = new_doc(("Un título", 40, CENTRED), (LONG, 60, JUSTIFIED))
    title, below = found(doc, "Un título"), found(doc, "La duración")
    change(doc, "Un título", "Un título", formats=(Format(0, 9, scale=2.0),))
    now = found(doc, "Un título")
    assert now.size == pytest.approx(22, abs=0.1)
    assert now.box[1] == pytest.approx(title.box[1], abs=0.5), "it grows downwards"
    middle = (title.box[0] + title.box[2]) / 2
    assert (now.box[0] + now.box[2]) / 2 == pytest.approx(middle, abs=1), "still centred"
    assert found(doc, "La duración").box[1] > below.box[1] + 8


def test_bold_is_taken_away():
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_text((50, 60), "Todo en negrita", fontsize=11, fontname="hebo")
    change(doc, "Todo", "Todo en negrita", formats=(Format(8, 15, bold=False),))
    now = looks_of(doc)
    assert now["Todo"][0] and not now["negrita"][0]


def test_the_looks_follow_the_letters_when_spaces_are_tidied():
    raw = "  uno   dos tres "
    (one,) = cleaned(raw, [Format(8, 11, bold=True)])
    assert "uno dos tres"[one.start : one.end] == "dos"


# ---- alignment, line spacing, underline and font ---------------------------------


@pytest.mark.parametrize("side", [CENTRED, RIGHT, JUSTIFIED])
def test_it_is_put_against_another_side_and_back(side):
    doc = new_doc((LONG, 50, LEFT), ("Debajo de todo.", 200, LEFT))
    before = found(doc, "La duración")
    change(doc, "La duración", LONG, align=side)
    after = found(doc, "La duración")
    assert (after.text, after.align) == (LONG, side)
    assert after.box[0] >= before.box[0] - 0.5 and after.box[2] <= 351
    change(doc, "La duración", LONG, align=LEFT)
    assert found(doc, "La duración").align == LEFT


def test_the_lines_go_further_apart_and_what_is_under_makes_room():
    doc = new_doc((LONG, 50, LEFT), ("Debajo de todo.", 102, LEFT))
    before, under = found(doc, "La duración"), found(doc, "Debajo")
    order = change(doc, "La duración", LONG, leading=2.0)
    after = found(doc, "La duración")
    assert after.step == pytest.approx(2.0 * after.size, abs=0.1)
    assert after.baseline == pytest.approx(before.baseline, abs=0.1)
    assert found(doc, "Debajo").box[1] > under.box[1] + 10
    order.undo(doc)
    assert found(doc, "La duración").step == pytest.approx(before.step, abs=0.01)


def test_words_are_underlined_and_not_any_more():
    doc = new_doc((LONG, 50, LEFT))
    at = LONG.index("cinco años")
    change(doc, "La", LONG, formats=(Format(at, at + 10, underline=True),))
    ((start, end),) = found(doc, "La").underlined
    assert LONG[start:end] == "cinco años"
    change(doc, "La", LONG.replace("La duración", "El plazo"))
    ((start, end),) = found(doc, "El plazo").underlined
    assert found(doc, "El plazo").text[start:end] == "cinco años", "it goes with its words"
    text = found(doc, "El plazo").text
    at = text.index("cinco")
    change(doc, "El plazo", text, formats=(Format(at, at + 5, underline=False),))
    ((start, end),) = found(doc, "El plazo").underlined
    assert text[start:end].strip() == "años"


def test_another_font():
    doc = new_doc((LONG, 50, LEFT))
    at = LONG.index("firma")
    looks = (
        Format(0, 2, font="Courier New"),
        Format(at, at + 5, font="Times New Roman", bold=True),
    )
    change(doc, "La", LONG, formats=looks)
    assert found(doc, "La").text == LONG
    names = {span["font"] for block in doc[0].get_text("dict")["blocks"]
             for line in block["lines"] for span in line["spans"]}  # fmt: skip
    assert names == {"Helvetica", "Courier", "Times-Bold"}


def test_letters_drawn_joined_keep_them_all_in_another_font():
    """«finalidad», with its «fi» drawn as one, came out as «fnalidad»."""
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    said = "Su finalidad es la oficina."
    page.insert_htmlbox((50, 40, 350, 150), f"<p>{said}</p>")
    joined = [c for s in page.get_texttrace() for c in s["chars"] if c[1] < 0 or c[0] == 0xFB01]
    assert joined, "the sample must have its «fi» joined"
    for look in (
        Format(0, len(said), font="Times New Roman"),
        Format(0, len(said), bold=True, scale=1.5, underline=True),
        Format(3, 12, font="Courier New", color=(1.0, 0.0, 0.0)),
    ):
        order = change(doc, "Su", said, formats=(look,))
        assert texts(doc) == [said]
        order.undo(doc)
    change(doc, "Su", said, formats=(Format(3, 12, font="Courier New"),))
    ends = [c[3][2] for s in doc[0].get_texttrace() for c in s["chars"] if chr(c[0]).strip()]
    assert ends == sorted(ends), "no letter over the one before it"


def test_letters_drawn_twice_to_look_bold_go_to_the_other_font_twice():
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    for x in (50, 50.3):
        page.insert_text((x, 60), "Camino", fontname="helv", fontsize=12)
    assert texts(doc) == ["Camino"]
    change(doc, "Cam", "Camino", formats=(Format(0, 6, font="Times New Roman"),))
    letters = [(s["font"], chr(c[0])) for s in page.get_texttrace() for c in s["chars"]]
    assert {font for font, _letter in letters} == {"Times-Roman"}, "none left in the one before"
    assert texts(doc) == ["Camino"]


def test_centred_and_underlined_it_is_still_one_paragraph():
    """It came back in three: the first lines were as wide as each other, and
    the underline of the last but one was taken for a rule."""
    said = (
        "Estas normas regulan el servicio de la sala de lectura y de los ordenadores "
        "que hay en la planta baja, y las firma la dirección del centro municipal ahora."
    )
    doc = new_doc((said, 50, LEFT), width=360)
    for extra in ("", " Fin", " Fin de todo", " Fin de todo lo que se dice"):
        whole = said + extra
        order = edit_paragraph(
            found(doc, "Estas"),
            whole,
            formats=(Format(0, len(whole), font="Times New Roman", scale=1.2, underline=True),),
            align=CENTRED,
            leading=1.5,
        ).prepared(doc)
        order.apply(doc)
        assert texts(doc) == [whole]
        order.undo(doc)


def test_the_new_things_are_written_down_and_old_journals_are_read():
    doc = new_doc((LONG, 50, LEFT))
    look = Format(0, 2, font="Arial", underline=True)
    order = edit_paragraph(found(doc, "La"), LONG, formats=(look,), align=RIGHT, leading=1.5)
    assert not order.only_moves
    assert command_from_dict(json.loads(json.dumps(order.to_dict()))) == order
    assert Format.from_list([0, 2, True, None, None, 1.5]) == Format(0, 2, bold=True, scale=1.5)


def test_a_font_of_the_computer_goes_in_light(monkeypatch):
    """Only with the usual letters; one out of them brings the font whole."""
    monkeypatch.undo()
    monkeypatch.setattr(text_edit, "_installed", None)
    path = text_edit._installed_fonts().get(("dejavusans", False, False))
    if path is None:
        pytest.skip("DejaVu Sans is not in this computer")
    doc = new_doc((LONG, 50, LEFT))

    def heaviest():
        return max(len(doc.extract_font(one[0])[3]) for one in doc[0].get_fonts(full=True))

    change(doc, "La", LONG, formats=(Format(0, len(LONG), font="DejaVu Sans"),))
    assert 0 < heaviest() < 0.7 * path.stat().st_size
    text = LONG.replace("cinco", "ñandú")
    change(doc, "La", text)
    assert found(doc, "La").text == text
    change(doc, "La", text.replace("ñandú", "Ω"))
    assert "Ω" in found(doc, "La").text
    again = pymupdf.open("pdf", doc.tobytes())
    again[0].clean_contents()
    assert "Ω" in found(again, "La").text


def test_a_light_font_keeps_the_width_all_its_letters_share(monkeypatch):
    """Courier New says the width of its letters once: made light, it was lost."""
    monkeypatch.undo()
    monkeypatch.setattr(text_edit, "_installed", None)
    path = text_edit._installed_fonts().get(("dejavusansmono", False, False))
    if path is None:
        pytest.skip("DejaVu Sans Mono is not in this computer")
    whole = bytearray(path.read_bytes())
    tables = text_edit._tables(whole)
    entry, start, _length = tables[b"hmtx"]
    count = tables[b"hhea"][1] + 34
    (metrics,) = struct.unpack_from(">H", whole, count)
    (glyphs,) = struct.unpack_from(">H", whole, tables[b"maxp"][1] + 4)
    (width,) = struct.unpack_from(">H", whole, start + 4 * (metrics - 1))
    # Three widths, as Courier New has: the last one is of a letter nobody writes.
    struct.pack_into(">H", whole, count, 3)
    struct.pack_into(f">{3 * 2 + glyphs - 3}H", whole, start, *[width, 0] * 3, *[0] * (glyphs - 3))
    struct.pack_into(">I", whole, entry + 12, 4 * 3 + 2 * (glyphs - 3))
    light = text_edit._light_file(bytes(whole))
    assert light is not None and len(light) < 0.7 * len(whole)
    written = struct.unpack_from(">H", light, text_edit._tables(light)[b"hmtx"][1] + 4 * 2)
    assert written == (width,)


@pytest.mark.parametrize("family", ["Liberation Mono", "DejaVu Sans Mono", "Courier New"])
def test_a_typewriter_font_has_its_own_spaces(monkeypatch, family):
    monkeypatch.undo()
    monkeypatch.setattr(text_edit, "_installed", None)
    if family == "DejaVu Sans Mono" and "dejavusansmono" not in text_edit.font_families():
        pytest.skip("that font is not in this computer")  # (nor is it offered then)
    doc = new_doc((LONG, 50, LEFT))
    change(doc, "La", LONG, formats=(Format(0, len(LONG), font=family),))
    one = found(doc, "La")
    assert one.text == LONG and one.family == "mono"
    letters = [c for s in doc[0].get_texttrace() for c in s["chars"] if chr(c[0]).strip()]
    first, following = letters[1][2][0], letters[2][2][0]  # «La duración»
    assert following - first == pytest.approx(2 * (first - letters[0][2][0]), abs=0.2)


# ---- pages printed by a browser ------------------------------------------------


def test_letters_written_apart_keep_their_own_font(sample):
    """The bold font was taken for theirs, and the letters it lacks vanished."""
    with pymupdf.open(sample("navegador.pdf")) as doc:
        text = found(doc, "previsto").text
        change(doc, "previsto", "Bien " + text)
        assert found(doc, "Bien previsto").text == "Bien " + text
        assert {font for _page, _at, font in fonts_of(doc, 0, "vigente")} == {"LiberationSans"}


def fonts_of(doc, page, word):
    for span in doc[page].get_texttrace():
        text = "".join(chr(char[0]) for char in span["chars"])
        if word in text:
            yield page, text.find(word), span["font"]


def test_a_letter_that_was_not_written_is_an_error(sample, monkeypatch):
    with pymupdf.open(sample("navegador.pdf")) as doc:
        order = edit_paragraph(found(doc, "El texto normal"), "El texto normal ahora").prepared(doc)
        before = doc[0].get_text()
        monkeypatch.setattr(text_edit._Font, "code_for_new", lambda self, letter: b"\x01\x23")
        with pytest.raises(CommandError, match=text_edit.NO_LETTER):
            order.apply(doc)
        assert doc[0].get_text() == before, "the page stays as it was"


def test_the_first_of_three_narrow_columns_is_read_whole(sample):
    with pymupdf.open(sample("navegador.pdf")) as doc:
        one = found(doc, "Quien suscribe")
        assert one.text.endswith("siguientes y, en lo no"), "it goes on in the next one"


def test_a_font_drawn_by_the_document_is_written_with(sample):
    """The fonts of today are kept by browsers as drawings (Type3)."""
    with pymupdf.open(sample("navegador.pdf")) as doc:
        one = found(doc, "Una carta", page=1)
        assert one.font == "Inter" and not one.bold
        assert found(doc, "Título", page=1).bold
        fonts = len(doc[1].get_fonts())
        order = change(doc, "Una carta", one.text.replace("ahora", "antes de ahora"), page=1)
        assert order.look in ("", text_edit.LOOK_SAME)
        assert len(doc[1].get_fonts()) == fonts, "nothing is borrowed"
        assert "de las de antes de ahora, que" in " ".join(doc[1].get_text().split())


def test_the_end_of_a_column_does_not_move_with_the_next_one(sample):
    with pymupdf.open(sample("navegador.pdf")) as doc:
        before = texts(doc, 2)
        change(doc, "Aviso", "", page=2)
        assert sorted(texts(doc, 2)) == sorted(text for text in before if text != "Aviso")


def test_cells_close_together_do_not_mix():
    """A table without lines, with little room between its columns."""
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    names = ["Uno", "Dos", "Partida 10", "Tres"]
    for at, name in enumerate(names):
        page.insert_text((50, 60 + 30 * at), name, fontsize=11)
        page.insert_text((112, 60 + 30 * at), "La jornada será de lunes a viernes", fontsize=11)
    assert "Partida 10" in texts(doc)
    assert texts(doc).count("La jornada será de lunes a viernes") == 4


def test_a_word_wider_than_its_cell_goes_on_below(sample):
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    for x in (45, 95, 350):
        page.draw_line((x, 40), (x, 160))
    for y in (40, 100, 160):
        page.draw_line((45, y), (350, y))
    page.insert_text((50, 60), "Uno", fontsize=11)
    page.insert_text((100, 60), "La jornada será de lunes a viernes", fontsize=11)
    change(doc, "Uno", "Modificaciones")
    letters = [w for w in doc[0].get_text("words") if w[0] < 95]
    assert "".join(word[4] for word in letters) == "Modificaciones" and len(letters) == 2
    assert max(word[2] for word in letters) < 95


def test_letters_written_apart_are_not_a_stretched_line(sample):
    with pymupdf.open(sample("navegador.pdf")) as doc:
        assert found(doc, "La persona").align == LEFT
        assert found(doc, "previsto").align == LEFT
        assert found(doc, "Ambas partes", page=2).align == JUSTIFIED


def test_a_wide_title_in_the_middle_is_centred():
    title = "Un título centrado casi tan ancho como el texto"
    doc = new_doc((title, 40, CENTRED), (LONG, 80, JUSTIFIED), (LONG, 200, JUSTIFIED))
    assert found(doc, "Un título").align == CENTRED


# ---- small letters above and under the line, crossed out, apart ----------------


def look(text, word, **what):
    at = text.index(word)
    return Format(at, at + len(word), **what)


def test_letters_go_above_and_under_the_line_and_back():
    said = "El local mide 90 m2 y usa H2O cada mes."
    doc = new_doc((said, 60, LEFT), ("Debajo.", 90, LEFT))
    formats = (
        Format(said.index("m2") + 1, said.index("m2") + 2, raised=RAISED),
        Format(said.index("H2") + 1, said.index("H2") + 2, raised=LOWERED),
    )
    change(doc, "El local", said, formats=formats)
    one = found(doc, "El local")
    assert one.text == said
    assert [said[a:b] + kind for a, b, kind in one.raised] == ["2super", "2sub"]
    # One turns into the other, and the other goes back to the line.
    formats = (
        Format(*one.raised[0][:2], raised=LEVEL),
        Format(*one.raised[1][:2], raised=RAISED),
    )
    change(doc, "El local", said, formats=formats)
    one = found(doc, "El local")
    assert one.text == said
    assert [said[a - 1 : b] + kind for a, b, kind in one.raised] == ["H2super"]
    change(doc, "El local", said, formats=(Format(*one.raised[0][:2], raised=LEVEL),))
    assert found(doc, "El local").raised == ()


def test_words_are_crossed_out_and_not_any_more():
    said = "El precio es de cien euros al mes."
    doc = new_doc((said, 60, LEFT))
    change(doc, "El precio", said, formats=(look(said, "cien euros", strike=True),))
    one = found(doc, "El precio")
    assert [said[a:b] for a, b in one.struck] == ["cien euros"]
    assert one.underlined == ()
    # Both lines, each its own way.
    change(doc, "El precio", said, formats=(look(said, "cien", underline=True),))
    one = found(doc, "El precio")
    assert [said[a:b] for a, b in one.struck] == ["cien euros"]
    assert [said[a:b] for a, b in one.underlined] == ["cien"]
    change(doc, "El precio", said, formats=(look(said, "cien euros", strike=False),))
    one = found(doc, "El precio")
    assert one.struck == () and [said[a:b] for a, b in one.underlined] == ["cien"]


@pytest.mark.parametrize("apart", [-0.05, 0.05, 0.1])
def test_letters_go_apart_and_back(apart):
    doc = new_doc((LONG, 60, LEFT))
    wide = found(doc, "La duración").probe[1]
    change(doc, "La duración", LONG, formats=(Format(0, len(LONG), apart=apart),))
    one = found(doc, "La duración")
    assert one.text == LONG
    assert one.apart == pytest.approx(apart, abs=0.01)
    # What is written now goes as far apart as the rest.
    longer = LONG.replace("cinco años", "veinticinco años")
    change(doc, "La duración", longer)
    one = found(doc, "La duración")
    assert one.text == longer
    assert one.apart == pytest.approx(apart, abs=0.01)
    change(doc, "La duración", LONG, formats=(Format(0, len(LONG), apart=0.0),))
    one = found(doc, "La duración")
    assert one.text == LONG and one.apart == 0
    assert one.probe[1] == pytest.approx(wide, rel=0.2)


def test_what_a_journal_says_of_a_look_is_read_back():
    whole = Format(1, 4, strike=True, raised=RAISED, apart=0.05)
    assert Format.from_list(json.loads(json.dumps(whole.to_list()))) == whole
    assert Format.from_list([1, 4, True, None, None, None]) == Format(1, 4, bold=True)


# ---- lists ---------------------------------------------------------------------


def marks(doc) -> list[tuple[str, str]]:
    return [(one.marker, one.text) for one in page_paragraphs(doc, 0)[0]]


def test_the_numbers_of_a_list():
    assert [next_marker(one) for one in ("1.", "9)", "(c)", "iv.", "i)", "IX.", "•", "z)")] == [
        "2.",
        "10)",
        "(d)",
        "v.",
        "ii)",
        "X.",
        "•",
        "27)",
    ]
    assert counted("•") == [] and counted("hola.") == []


def test_lines_turn_into_a_list_and_back():
    doc = new_doc(("Uno Dos Tres", 60, LEFT), ("Debajo.", 90, LEFT))
    left = found(doc, "Uno").left
    under = found(doc, "Debajo.").box[1]
    change(doc, "Uno", "Uno\nDos\nTres", mark="1.")
    assert marks(doc) == [("1.", "Uno"), ("2.", "Dos"), ("3.", "Tres"), ("", "Debajo.")]
    assert found(doc, "Debajo.").box[1] > under + 20
    first = found(doc, "Uno")
    assert first.marker_left == pytest.approx(left, abs=0.5)
    assert first.left > left + 10
    # The one in the middle is taken away: the last one is the second now.
    change(doc, "Dos", "")
    assert marks(doc) == [("1.", "Uno"), ("2.", "Tres"), ("", "Debajo.")]
    # Intro in a point starts another one.
    change(doc, "Uno", "Uno\nUno y medio")
    assert marks(doc)[:3] == [("1.", "Uno"), ("2.", "Uno y medio"), ("3.", "Tres")]
    # Out of the list: the rest is counted without it.
    change(doc, "Uno y medio", "Uno y medio", mark="")
    assert marks(doc)[:3] == [("1.", "Uno"), ("", "Uno y medio"), ("2.", "Tres")]
    assert found(doc, "Uno y medio").left == pytest.approx(left, abs=0.5)


def test_a_long_point_keeps_its_lines_under_its_text():
    doc = new_doc((LONG, 60, LEFT))
    change(doc, "La duración", LONG, mark="•")
    assert marks(doc) == [("•", LONG)]
    lefts = {
        round(line["bbox"][0])
        for block in doc[0].get_text("dict")["blocks"]
        for line in block["lines"]
        if len(line["spans"][0]["text"]) > 3
    }
    assert len(lefts) <= 2
    change(doc, "La duración", LONG, mark="–")
    assert marks(doc) == [("–", LONG)]
    change(doc, "La duración", LONG, mark="")
    assert marks(doc) == [("", LONG)]


def test_a_new_point_continues_the_list_above():
    doc = new_doc(("Uno Dos", 60, LEFT), ("Suelto.", 90, LEFT), ("Lejos.", 300, LEFT))
    change(doc, "Uno", "Uno\nDos", mark="a)")
    everything = page_paragraphs(doc, 0)[0]
    assert number_for(found(doc, "Suelto."), everything) == "c)"
    assert number_for(found(doc, "Lejos."), everything) == "1."
    change(doc, "Suelto.", "Suelto.", mark="c)")
    assert marks(doc)[:3] == [("a)", "Uno"), ("b)", "Dos"), ("c)", "Suelto.")]


def test_it_goes_further_in_and_out_with_its_bullet():
    doc = new_doc((LONG, 60, LEFT), ("Debajo.", 150, LEFT))
    before = found(doc, "La duración")
    change(doc, "La duración", LONG, indent=36)
    one = found(doc, "La duración")
    assert one.text == LONG and one.left == pytest.approx(before.left + 36, abs=0.5)
    assert one.box[2] <= before.left + before.width + 1
    change(doc, "La duración", LONG, mark="•")
    was = found(doc, "La duración")
    order = change(doc, "La duración", LONG, indent=-18)
    now = found(doc, "La duración")
    assert now.marker == "•"
    assert now.marker_left == pytest.approx(was.marker_left - 18, abs=0.5)
    assert now.left == pytest.approx(was.left - 18, abs=0.5)
    order.undo(doc)
    assert found(doc, "La duración").left == pytest.approx(was.left, abs=0.5)
    again = command_from_dict(json.loads(json.dumps(order.to_dict())))
    assert again.indent == -18 and again.mark is None


def test_a_justified_paragraph_made_a_list_item_is_still_one_paragraph() -> None:
    """Its words are as far apart as the number is from the first one."""
    with pymupdf.open(EJEMPLOS / "firmado.pdf") as doc:
        paragraph = next(
            one for one in page_paragraphs(doc, 0)[0] if one.text.startswith("La Administración")
        )
        order = paragraphs.EditParagraph(
            0, paragraph.box, paragraph.text, paragraph.text, mark="1."
        )
        order.prepared(doc).apply(doc)
        again = next(one for one in page_paragraphs(doc, 0)[0] if one.marker)
        assert again.marker == "1."
        assert again.text == paragraph.text


@pytest.mark.parametrize("where", [(0, 9), (10, 19), (37, 41)])
@pytest.mark.parametrize("way", [RAISED, LOWERED])
def test_several_raised_letters_stay_in_their_paragraph(where, way) -> None:
    with pymupdf.open(EJEMPLOS / "no-se-firma.pdf") as doc:
        paragraph = next(
            one for one in page_paragraphs(doc, 0)[0] if one.text.startswith("Texto inventado")
        )
        look = Format(*where, raised=way)
        order = paragraphs.EditParagraph(
            0, paragraph.box, paragraph.text, paragraph.text, formats=(look,)
        )
        order.prepared(doc).apply(doc)
        again = next(
            one for one in page_paragraphs(doc, 0)[0] if one.text.startswith("Texto inventado")
        )
        assert again.text == paragraph.text
        assert again.raised == ((*where, way),)


# ---- pages as other programs leave them --------------------------------------


def test_a_letter_the_font_no_longer_draws_is_known():
    """A font kept with only the letters in use still names the others: written
    with them nothing was seen (the number of the second point of a list)."""
    import app

    file = Path(app.__file__).parent / "recursos" / "letras" / "simbolos.ttf"
    font = pymupdf.Font(fontbuffer=file.read_bytes())
    used, gone = "→", "⇒"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname="Signos", fontbuffer=file.read_bytes())
    page.insert_text((80, 60), used, fontname="Signos", fontsize=12)
    doc.subset_fonts()
    doc = pymupdf.open("pdf", doc.tobytes(garbage=3))
    fonts = text_edit._PageFonts(doc, doc[0], *text_edit._read_trace(doc[0]))
    xref = doc[0].get_fonts()[0][0]
    assert not fonts._blank(xref, font.has_glyph(ord(used)).to_bytes(2, "big"))
    assert fonts._blank(xref, font.has_glyph(ord(gone)).to_bytes(2, "big"))


def inside_a_form(pieces):
    """A page all in one piece (a form), as many programs write them."""
    inner = new_doc(*pieces)
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=400)
    page.show_pdf_page(page.rect, inner, 0)
    return pymupdf.open("pdf", doc.tobytes())


def test_what_is_inside_a_form_can_be_edited_too():
    doc = inside_a_form([("Un párrafo suelto.", 60, LEFT), ("Otro que va debajo.", 120, LEFT)])
    before = doc[0].get_pixmap().samples
    order = change(doc, "Un párrafo", "Un párrafo suelto y más largo.\nCon otra línea.")
    assert "Con otra línea" in " ".join(texts(doc))
    assert "Otro que va debajo." in texts(doc)
    order.undo(doc)
    assert doc[0].get_pixmap().samples == before


def test_another_point_goes_as_far_as_the_others():
    doc = new_doc(("Un texto aparte.", 200, LEFT))
    for at, text in enumerate(("Uno de la lista.", "Dos de la lista.", "Tres de la lista.")):
        doc[0].insert_text((50, 60 + 13 * at), f"{at + 1}.", fontsize=11)
        doc[0].insert_text((68, 60 + 13 * at), text, fontsize=11)
    # Two lines far apart of the same size, which are not a list.
    doc[0].insert_text((250, 60), "600 123 456", fontsize=11)
    doc[0].insert_text((250, 84), "ana@ejemplo.com", fontsize=11)
    change(doc, "Dos", "Dos de la lista.\nDos y medio.")
    tops = [one.box[1] for one in page_paragraphs(doc, 0)[0] if one.marker]
    steps = [b - a for a, b in zip(tops, tops[1:], strict=False)]
    assert len(steps) == 3 and max(steps) - min(steps) < 0.5
