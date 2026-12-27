"""«Pasar a Word»: lists, notices, side columns, tables of web pages and what
the drawings of a page mean for its text (audit V.18)."""

import re
import zipfile
from xml.etree import ElementTree

import pymupdf
import pytest

from app.core.combine import Source
from app.core.word_export import export_word

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
LONG = (
    "La asociación ha crecido de forma constante durante los seis primeros meses del año, "
    "y el número de personas inscritas en los talleres ha pasado de ciento veinte a ciento "
    "setenta gracias a los nuevos horarios de tarde y de los sábados por la mañana. "
)


@pytest.fixture
def word(tmp_path):
    """Draw pages and get the body of their Word document."""

    def make(*drawers, size=(595, 842), pages=None, **options):
        with pymupdf.open() as doc:
            for draw in drawers:
                draw(doc.new_page(width=size[0], height=size[1]))
            doc.save(tmp_path / "x.pdf")
            count = len(doc)
        target, _empty = export_word(
            Source(tmp_path / "x.pdf"), pages or list(range(count)), tmp_path / "x.docx", **options
        )
        with zipfile.ZipFile(target) as package:
            parts = {name: package.read(name) for name in package.namelist()}
        for name, data in parts.items():
            if name.endswith((".xml", ".rels")):
                ElementTree.fromstring(data)
        return ElementTree.fromstring(parts["word/document.xml"]), parts

    return make


def said(node) -> str:
    return "".join(part.text or "" for part in node.iter(f"{W}t"))


def rows(table) -> list[list[str]]:
    return [[said(cell) for cell in row.findall(f"{W}tc")] for row in table.findall(f"{W}tr")]


def items(body) -> list[tuple[str, str]]:
    return [
        (para.find(f"{W}pPr/{W}numPr/{W}numId").get(f"{W}val"), said(para))
        for para in body.iter(f"{W}p")
        if para.find(f"{W}pPr/{W}numPr") is not None
    ]


def test_drawn_bullets_and_numbers_are_lists_of_word(word):
    def draw(page):
        for y, text in ((100, "Pan"), (116, "Leche"), (132, "Huevos")):
            page.draw_circle((80, y - 3.5), 1.6, color=None, fill=(0, 0, 0))
            page.insert_text((90, y), text, fontsize=11)
        for y, text in ((180, "1. Abrir"), (196, "2. Leer"), (212, "3. Cerrar")):
            page.insert_text((80, y), text, fontsize=11)
        page.insert_text((80, 260), "7. Solo hay uno, no es una lista", fontsize=11)

    body, parts = word(draw)
    found = items(body)
    assert [text for _number, text in found] == [
        "Pan",
        "Leche",
        "Huevos",
        "Abrir",
        "Leer",
        "Cerrar",
    ]
    assert len({number for number, _text in found}) == 2
    assert "7. Solo hay uno" in said(body)
    numbering = parts["word/numbering.xml"].decode()
    assert 'w:val="•"' in numbering and 'w:val="%1."' in numbering
    assert "<w:drawing>" not in parts["word/document.xml"].decode()


def test_a_list_that_starts_later_keeps_its_numbers(word):
    def draw(page):
        for y, text in ((100, "c) Tercera"), (116, "d) Cuarta")):
            page.insert_text((80, y), text, fontsize=11)

    body, parts = word(draw)
    assert [text for _number, text in items(body)] == ["Tercera", "Cuarta"]
    numbering = parts["word/numbering.xml"].decode()
    assert '<w:start w:val="3"/><w:numFmt w:val="lowerLetter"/>' in numbering


def test_drawn_underline_strike_and_marker(word):
    def draw(page):
        page.insert_text((72, 100), "nada subrayado tachado marcado", fontsize=12)
        for word_, share, fill in (("subrayado", 0.88, 0), ("tachado", 0.58, 0)):
            box = page.search_for(word_)[0]
            y = box.y0 + share * box.height
            page.draw_rect(pymupdf.Rect(box.x0, y, box.x1, y + 0.8), color=None, fill=(fill,) * 3)
        box = page.search_for("marcado")[0]
        page.draw_rect(box, color=None, fill=(1, 1, 0), overlay=False)

    body, _parts = word(draw)
    looks = {}
    for run in body.iter(f"{W}r"):
        kinds = {node.tag.removeprefix(W) for node in run.iterfind(f"{W}rPr/*")}
        looks[said(run).strip()] = kinds & {"u", "strike", "shd"}
    assert looks["nada"] == set()
    assert looks["subrayado"] == {"u"}
    assert looks["tachado"] == {"strike"}
    assert looks["marcado"] == {"shd"}


def test_a_row_of_a_table_is_cut_at_its_cells(word):
    """Texts close to each other in two cells were one text in one cell."""

    def draw(page):
        xs, ys = [72, 104, 300, 400], [100, 122, 144, 166]
        for x in xs:
            page.draw_line((x, ys[0]), (x, ys[-1]))
        for y in ys:
            page.draw_line((xs[0], y), (xs[-1], y))
        for r, (year, name) in enumerate(
            (("Año", "Título"), ("2016", "Grado superior"), ("2014", "Bachillerato"))
        ):
            page.insert_text((75, ys[r] + 15), f"{year}  {name}", fontsize=12)

    body, _parts = word(draw)
    (table,) = body.iter(f"{W}tbl")
    assert rows(table) == [
        ["Año", "Título", ""],
        ["2016", "Grado superior", ""],
        ["2014", "Bachillerato", ""],
    ]


def test_a_table_with_lines_only_under_its_rows(word):
    def draw(page):
        xs, ys = [72, 200, 280, 360], [100, 122, 144, 166]
        page.draw_rect(pymupdf.Rect(72, 100, 360, 122), color=None, fill=(0.1, 0.2, 0.4))
        for y in ys[1:]:
            for a, b in zip(xs, xs[1:], strict=False):
                page.draw_rect(pymupdf.Rect(a, y - 0.5, b, y), color=None, fill=(0.8, 0.8, 0.8))
        for r, texts in enumerate(
            (("Partida", "2023", "2024"), ("Luz", "10", "9"), ("Gas", "5", "6"))
        ):
            for c, text in enumerate(texts):
                white = (1, 1, 1) if r == 0 else (0, 0, 0)
                page.insert_text((xs[c] + 5, ys[r] + 15), text, fontsize=11, color=white)

    body, _parts = word(draw)
    (table,) = body.iter(f"{W}tbl")
    assert rows(table) == [["Partida", "2023", "2024"], ["Luz", "10", "9"], ["Gas", "5", "6"]]
    cell = next(table.iter(f"{W}tcPr"))
    assert cell.find(f"{W}shd").get(f"{W}fill") == "1A3366"
    borders = {side.tag.removeprefix(W): side.get(f"{W}val") for side in cell.find(f"{W}tcBorders")}
    assert borders["left"] == "nil" and borders["bottom"] == "single"


def test_a_notice_keeps_its_colour_and_its_bar(word):
    def draw(page):
        page.insert_text((72, 80), "Antes del aviso.", fontsize=11)
        page.draw_rect(pymupdf.Rect(72, 100, 520, 150), color=None, fill=(1, 0.95, 0.9))
        page.draw_rect(pymupdf.Rect(72, 100, 76, 150), color=None, fill=(0.8, 0.4, 0))
        page.insert_text((88, 120), "Importante: la asamblea es el día 15.", fontsize=11)
        page.insert_text((88, 136), "No faltes.", fontsize=11)

    body, _parts = word(draw)
    (table,) = body.iter(f"{W}tbl")
    assert "asamblea" in said(table) and "Antes" not in said(table)
    props = next(table.iter(f"{W}tcPr"))
    assert props.find(f"{W}shd").get(f"{W}fill") in ("FFF2E5", "FFF2E6")
    assert props.find(f"{W}tcBorders/{W}left").get(f"{W}color") == "CC6600"
    assert not list(body.iter(f"{W}drawing"))


def test_boxes_side_by_side_stay_side_by_side(word):
    def draw(page):
        for x, name in ((72, "Plan A"), (310, "Plan B")):
            page.draw_rect(pymupdf.Rect(x, 100, x + 220, 160), color=(0.5, 0.5, 0.5))
            page.insert_text((x + 10, 120), name, fontsize=11)
            page.insert_text((x + 10, 136), "Pintar el portal y la escalera.", fontsize=11)

    body, _parts = word(draw)
    (table,) = body.iter(f"{W}tbl")
    (row,) = rows(table)
    assert "Plan A" in row[0] and row[1] == "" and "Plan B" in row[2]


def test_a_diagram_of_boxes_and_arrows_is_still_a_picture(word):
    def draw(page):
        page.insert_text((72, 60), "El circuito de una solicitud:", fontsize=11)
        for x in (100, 250, 400):
            page.draw_rect(pymupdf.Rect(x, 100, x + 90, 140), color=(0, 0, 0))
            page.insert_text((x + 10, 122), "Paso", fontsize=11)
        for x in (190, 340):
            page.draw_line((x, 120), (x + 60, 120))
            page.draw_line((x + 52, 114), (x + 60, 120))
            page.draw_line((x + 52, 126), (x + 60, 120))
            page.draw_line((x + 52, 114), (x + 52, 126))

    body, _parts = word(draw)
    assert len(list(body.iter(f"{W}drawing"))) == 1
    assert not list(body.iter(f"{W}tbl"))


def test_a_side_column_is_a_page_in_two_cells(word):
    def draw(page):
        page.draw_rect(pymupdf.Rect(0, 0, 180, 842), color=None, fill=(0.1, 0.2, 0.4))
        for y, text in ((60, "Ana Pérez"), (90, "Contacto"), (106, "600 000 000")):
            page.insert_text((20, y), text, fontsize=11, color=(1, 1, 1))
        page.insert_text((200, 60), "Experiencia", fontname="hebo", fontsize=16)
        page.draw_line((200, 66), (560, 66), color=(0.1, 0.2, 0.4), width=1.5)
        page.insert_textbox(pymupdf.Rect(200, 76, 560, 300), LONG * 2, fontsize=11)

    body, _parts = word(draw)
    table = next(body.iter(f"{W}tbl"))
    ((left, right),) = rows(table)
    assert left == "Ana PérezContacto600 000 000"
    assert right.startswith("Experiencia") and "nuevos horarios" in right
    title = next(p for p in table.iter(f"{W}p") if said(p) == "Experiencia")
    assert title.find(f"{W}pPr/{W}pStyle").get(f"{W}val") == "Heading1"
    assert title.find(f"{W}pPr/{W}pBdr/{W}bottom") is not None
    height = int(next(table.iter(f"{W}trHeight")).get(f"{W}val")) / 20
    assert height < 842 - 40, "it has to fit in the page"


def test_two_columns_in_a_part_of_the_page(word):
    """Titles and lists after a stretch in columns hid that it had them."""

    def draw(page):
        page.insert_text((230, 60), "Informe del año", fontsize=16)
        page.insert_textbox(pymupdf.Rect(60, 90, 285, 300), LONG, fontsize=10, align=3)
        page.insert_textbox(
            pymupdf.Rect(310, 90, 535, 300), "Otra cosa. " + LONG, fontsize=10, align=3
        )
        page.draw_line((60, 320), (535, 320))
        for number in range(12):
            page.insert_text((60, 345 + 16 * number), f"Dato suelto {number}", fontsize=10)

    body, _parts = word(draw)
    columns = [cols.get(f"{W}num") for cols in body.iter(f"{W}cols")]
    assert columns.count("2") == 1
    texts = [said(para) for para in body.iter(f"{W}p")]
    assert any(text.startswith("La asociación") and "sábados" in text for text in texts)


def test_three_columns(word):
    def draw(page):
        page.insert_textbox(pymupdf.Rect(60, 30, 535, 100), LONG, fontsize=11)
        for x in (60, 225, 390):
            page.insert_textbox(pymupdf.Rect(x, 110, x + 145, 400), LONG, fontsize=9)

    body, _parts = word(draw)
    assert "3" in [cols.get(f"{W}num") for cols in body.iter(f"{W}cols")]
    whole = [said(p) for p in body.iter(f"{W}p") if said(p).startswith("La asociación")]
    assert len(whole) == 4 and all("sábados" in text for text in whole)


def test_a_page_written_sideways_comes_out_upright(word):
    def draw(page):
        for number, line in enumerate(("Una página apaisada", "que se lee de lado", "en papel")):
            page.insert_text((100 + 16 * number, 700), line, fontsize=11, rotate=90)

    body, _parts = word(draw)
    text = said(body)
    assert "Una página apaisada" in text and "en papel" in text
    size = next(body.iter(f"{W}pgSz"))
    assert int(size.get(f"{W}w")) > int(size.get(f"{W}h"))


def test_a_marked_turned_page_keeps_its_mark(word):
    def draw(page):
        page.insert_text((100, 700), "Texto con una palabra marcada", fontsize=11, rotate=90)
        page.set_rotation(90)
        page.add_highlight_annot(page.search_for("palabra", quads=True))

    body, parts = word(draw)
    marked = re.findall(
        r"<w:shd[^>]*/></w:rPr><w:t[^>]*>([^<]*)", parts["word/document.xml"].decode()
    )
    assert [text.strip() for text in marked] == ["palabra"]


def test_the_line_of_the_header_goes_with_the_header(word):
    def draw(page):
        page.insert_text((72, 40), "Boletín de prueba", fontsize=9)
        page.draw_line((40, 48), (555, 48), color=(0, 0, 1))
        page.insert_textbox(pymupdf.Rect(72, 120, 520, 300), LONG, fontsize=11)

    body, parts = word(draw, draw, draw)
    assert b"<w:pBdr><w:bottom" in parts["word/header1.xml"]
    assert not list(body.iter(f"{W}pBdr"))


def test_empty_fields_are_lines_to_write_on(word):
    def draw(page):
        page.insert_text((72, 100), "Nombre:", fontsize=11)
        widget = pymupdf.Widget()
        widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        widget.field_name = "nombre"
        widget.rect = pymupdf.Rect(130, 88, 300, 104)
        page.add_widget(widget)

    body, _parts = word(draw)
    assert re.search(r"Nombre:_{20,}", said(body))


def test_recognised_text_has_one_size(word):
    def draw(page):
        for number, size in enumerate((7, 11, 6, 8, 7)):
            line = "Una línea del papel reconocida con otro tamaño"
            wide = pymupdf.get_text_length(line, fontsize=size)
            shape = pymupdf.Point(72, 100 + 16 * number)
            page.insert_text(
                shape,
                line,
                fontsize=size,
                render_mode=3,
                morph=(shape, pymupdf.Matrix(250 / wide, 1)),
            )

    body, _parts = word(draw)
    sizes = {node.get(f"{W}val") for node in body.iter(f"{W}sz")}
    assert len(sizes) <= 1, "a guess for each line made each one different"


def test_pictures_side_by_side_keep_their_order(word):
    def draw(page):
        for x, y, color in ((80, 112, (200, 0, 0)), (300, 100, (0, 0, 200))):
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 80, 60), False)
            pix.set_rect(pix.irect, color)
            page.insert_image(pymupdf.Rect(x, y, x + 120, y + 90), pixmap=pix)
        page.insert_text((72, 240), "Debajo de las dos", fontsize=11)

    body, _parts = word(draw)
    para = next(p for p in body.iter(f"{W}p") if len(list(p.iter(f"{W}drawing"))) == 2)
    assert para.find(f"{W}pPr/{W}tabs") is not None
    ids = [
        node.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
        for node in para.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip")
    ]
    names = re.findall(
        r'Id="(rId\d+)"[^>]*Target="(media/[^"]+)"', _parts["word/_rels/document.xml.rels"].decode()
    )
    first = _parts["word/" + dict(names)[ids[0]]]
    pix = pymupdf.Pixmap(first)
    assert pix.pixel(5, 5)[0] > 150, "the red one is at the left"
