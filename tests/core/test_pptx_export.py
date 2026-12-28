"""Tests for «Pasar a PowerPoint»: the pages of a PDF as slides to edit."""

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pymupdf
import pytest

from app.core.combine import Source
from app.core.export import ExportError
from app.core.pptx_export import (
    Picture,
    Shape,
    TextBox,
    _Pictures,
    export_powerpoint,
    read_slide,
)
from app.core.pptx_import import convert as open_pptx
from app.core.word_export import Table, export_word

EJEMPLOS = Path(__file__).parents[1] / "ejemplos"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _photo(colour=(200, 30, 30)):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), False)
    pix.set_rect(pix.irect, (255, 255, 255))
    pix.set_rect(pymupdf.IRect(0, 0, 100, 100), colour)
    return pix


@pytest.fixture
def deck():
    """A slide like the usual ones."""
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.draw_rect(page.rect, color=None, fill=(0.95, 0.97, 1))
    page.draw_rect((0, 0, 960, 90), color=None, fill=(0.1, 0.25, 0.5))
    page.insert_text((40, 60), "Plan de 2026", fontsize=36, fontname="hebo", color=(1, 1, 1))
    for place, text in enumerate(("Objetivos del curso", "Calendario", "Evaluación")):
        page.insert_text((50, 150 + place * 40), "•", fontsize=22)
        page.insert_text((90, 150 + place * 40), text, fontsize=22)
    page.draw_circle((800, 250), 70, color=(0.8, 0.3, 0), fill=(1, 0.8, 0.3), width=3)
    page.insert_image(pymupdf.Rect(500, 120, 700, 220), pixmap=_photo())
    for row in range(4):
        page.draw_line((60, 330 + row * 30), (480, 330 + row * 30), color=(0, 0, 1))
    for column in range(4):
        page.draw_line((60 + column * 140, 330), (60 + column * 140, 420), color=(0, 0, 1))
    for row in range(3):
        for column in range(3):
            at = (66 + column * 140, 350 + row * 30)
            page.insert_text(at, f"Dato {row}{column}", fontsize=13)
    page.insert_text((940, 500), "De lado", fontsize=12, rotate=90)
    yield doc
    doc.close()


def _of(slide, kind):
    return [thing for thing in slide.things if isinstance(thing, kind)]


def _parts(path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as package:
        return {name: package.read(name) for name in package.namelist()}


def _made(doc, tmp_path, pages=None, **more):
    source = tmp_path / "origen.pdf"
    doc.save(source)
    pages = list(range(doc.page_count)) if pages is None else pages
    return export_powerpoint(Source(source), pages, tmp_path / "hecho.pptx", **more)


def test_each_thing_of_the_page_comes_apart(deck):
    slide = read_slide(deck, 0, _Pictures())
    assert slide.background == "F2F7FF"
    boxes = {box.text: box for box in _of(slide, TextBox)}
    assert boxes["Plan de 2026"].title
    # (The bullet of this font is read as «·».)
    assert "· Objetivos del curso\n· Calendario\n· Evaluación" in boxes
    assert boxes["De lado"].turn == pytest.approx(270)
    (table,) = _of(slide, Table)
    assert (len(table.columns), len(table.heights)) == (3, 3) and table.look[0] == "0000FF"
    assert len(_of(slide, Picture)) == 1
    band, circle = _of(slide, Shape)
    assert band.fill and band.line is None and circle.line == "CC4D00"
    kinds = [type(thing) for thing in slide.things]
    assert kinds.index(TextBox) > max(
        place for place, kind in enumerate(kinds) if kind in (Shape, Picture)
    ), "the texts, in front"


def test_the_file_is_well_formed_and_every_part_is_there(deck, tmp_path):
    made, empty = _made(deck, tmp_path)
    assert made.name == "hecho.pptx" and empty == []
    parts = _parts(made)
    listed = parts["[Content_Types].xml"].decode()
    for name, data in parts.items():
        if name.endswith((".xml", ".rels")):
            ElementTree.fromstring(data)
        if name.endswith(".xml") and name != "[Content_Types].xml":
            assert f'PartName="/{name}"' in listed
    for name, data in parts.items():
        if not name.endswith(".rels"):
            continue
        folder = Path(name).parent.parent
        for relation in ElementTree.fromstring(data):
            if relation.get("TargetMode") != "External":
                target = (folder / relation.get("Target")).as_posix()
                while "/../" in target:
                    target = re.sub(r"[^/]+/\.\./", "", target, count=1)
                assert target in parts
    slide = ElementTree.fromstring(parts["ppt/slides/slide1.xml"])
    names = [item.get("id") for item in slide.iter(f"{P}cNvPr")]
    assert len(names) == len(set(names)), "each thing with a number of its own"
    assert slide.find(f".//{P}ph").get("type") == "title"
    assert len(list(slide.iter(f"{A}buChar"))) == 3
    texts = "".join(node.text or "" for node in slide.iter(f"{A}t"))
    assert "Calendario" in texts and "Dato 22" in texts and "•" not in texts
    size = ElementTree.fromstring(parts["ppt/presentation.xml"]).find(f"{P}sldSz")
    assert (size.get("cx"), size.get("cy")) == ("12192000", "6858000")


def test_what_is_made_can_be_opened_again(deck, tmp_path):
    made, _empty = _made(deck, tmp_path)
    again = tmp_path / "vuelta.pdf"
    open_pptx(made, again)
    with pymupdf.open(again) as doc:
        assert doc.page_count == 1
        assert abs(doc[0].rect.width / doc[0].rect.height - 960 / 540) < 0.01
        text = doc[0].get_text()
        assert "Plan de 2026" in text and "Objetivos del curso" in text


@pytest.mark.parametrize("name", ["boe.pdf", "factura.pdf", "navegador.pdf", "texto-dificil.pdf"])
def test_no_letter_is_lost(name, tmp_path):
    source = Source(EJEMPLOS / name)
    with pymupdf.open(EJEMPLOS / name) as doc:
        pages = list(range(min(4, doc.page_count)))
        wanted = [sorted("".join(doc[page].get_text().split())) for page in pages]
    made, _empty = export_powerpoint(source, pages, tmp_path / "hecho.pptx")
    parts = _parts(made)
    for page, letters in zip(pages, wanted, strict=True):
        slide = ElementTree.fromstring(parts[f"ppt/slides/slide{page + 1}.xml"])
        found = "".join(node.text or "" for node in slide.iter(f"{A}t"))
        # (The bullets and the numbers of the lists are not letters there.)
        marks = len(list(slide.iter(f"{A}buChar"))) + 4 * len(list(slide.iter(f"{A}buAutoNum")))
        cut = found.count("-") + 4  # words cut at the end of a line are whole again
        assert abs(len(letters) - len("".join(found.split()))) <= marks + cut


def test_a_picture_cut_by_the_page_is_as_it_is_seen(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_text((40, 60), "Foto", fontsize=30)
    page.insert_image(pymupdf.Rect(100, 100, 500, 300), pixmap=_photo())
    content = page.get_contents()[-1]
    # only the lower half is seen
    doc.update_stream(content, b"q 100 240 400 100 re W n " + doc.xref_stream(content) + b" Q")
    media = _Pictures()
    (picture,) = _of(read_slide(doc, 0, media), Picture)
    pix = pymupdf.Pixmap(media.data[picture.media])
    top, bottom = pix.pixel(pix.width // 4, 5), pix.pixel(pix.width // 4, pix.height - 5)
    assert min(top[:3]) > 240, "what the page hides"
    assert bottom[0] > 180 and bottom[1] < 60


def test_a_turned_page_is_a_slide_as_it_is_seen():
    doc = pymupdf.open()
    page = doc.new_page(width=540, height=960)
    page.insert_image(pymupdf.Rect(300, 300, 400, 500), pixmap=_photo(), rotate=90)
    page.draw_rect((100, 200, 200, 500), fill=(1, 0.7, 0.7))
    page.set_rotation(90)
    page.insert_text(
        pymupdf.Point(100, 100) * page.derotation_matrix, "Derecho", fontsize=20, rotate=90
    )
    media = _Pictures()
    slide = read_slide(doc, 0, media)
    assert (slide.width, slide.height) == (960, 540)
    (box,) = _of(slide, TextBox)
    assert box.text == "Derecho" and not box.turn and abs(box.x0 - 100) < 2
    (picture,) = _of(slide, Picture)
    assert picture.x1 - picture.x0 == pytest.approx(200, abs=1)
    data = pymupdf.Pixmap(media.data[picture.media])
    reds = [data.pixel(x, data.height // 2)[1] < 60 for x in (5, data.width - 5)]
    assert reds == [True, False] or reds == [False, True], "the photo, not the paper beside it"


def test_texts_close_to_each_other_in_two_cells_of_a_table():
    doc = pymupdf.open()
    page = doc.new_page()
    xs, ys = [72, 104, 260], [100, 122, 144]
    for x in xs:
        page.draw_line((x, ys[0]), (x, ys[-1]))
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y))
    page.insert_text((75, 115), "Año  Curso", fontsize=12)
    page.insert_text((75, 137), "2016  Grado superior", fontsize=12)
    slide = read_slide(doc, 0, _Pictures())
    (table,) = _of(slide, Table)
    texts = [" ".join(para.text for para in cell.items) for cell in table.cells]
    assert texts == ["Año", "Curso", "2016", "Grado superior"]


def test_too_many_drawings_go_together_behind_the_text(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_text((40, 60), "Mapa", fontsize=30)
    shape = page.new_shape()
    for number in range(400):
        shape.draw_circle((20 + number * 2, 200 + number % 7 * 20), 5)
        shape.finish(fill=(0, 0.5, 1))
    shape.commit()
    media = _Pictures()
    slide = read_slide(doc, 0, media)
    assert [type(thing) for thing in slide.things] == [Picture, TextBox]
    pix = pymupdf.Pixmap(media.data[slide.things[0].media])
    letters = pymupdf.IRect(
        *(round(v * pix.width / 960) for v in (40, 30, 130, 66)),
    )
    assert all(
        min(pix.pixel(x, y)[:3]) > 250
        for x in range(letters.x0, letters.x1, 3)
        for y in range(letters.y0, letters.y1, 3)
    ), "the letters are not in the picture too"


def test_what_the_user_wrote_can_go_or_not(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_text((40, 60), "Anotado", fontsize=32)
    page.add_ink_annot([[(100, 100), (150, 180), (220, 120)]])
    page.add_highlight_annot(page.search_for("Anotado")[0])
    page.add_freetext_annot((500, 100, 800, 150), "Mi texto", fontsize=18)
    whole = read_slide(doc, 0, _Pictures())
    assert [box.text for box in _of(whole, TextBox)] == ["Anotado", "Mi texto"]
    assert _of(whole, TextBox)[0].paras[0].runs[0].look.fill
    assert len(_of(whole, Picture)) == 1, "the drawing, once"
    clean = read_slide(doc, 0, _Pictures(), annotations=False)
    assert [box.text for box in _of(clean, TextBox)] == ["Anotado"]
    assert len(clean.things) == 1 and not _of(clean, TextBox)[0].paras[0].runs[0].look.fill


def test_scanned_pages_are_their_picture_and_are_told(tmp_path):
    made, empty = export_powerpoint(
        Source(EJEMPLOS / "escaneado.pdf"), [0, 1], tmp_path / "hecho.pptx"
    )
    assert empty == [0, 1]
    parts = _parts(made)
    assert sum(name.startswith("ppt/media/") for name in parts) == 2
    assert b"<p:pic>" in parts["ppt/slides/slide1.xml"]


def test_pages_of_other_sizes_fit_in_the_slide(tmp_path):
    doc = pymupdf.open()
    for size in ((960, 540), (960, 540), (595, 842)):
        doc.new_page(width=size[0], height=size[1]).insert_text((40, 60), "Hola", fontsize=30)
    made, _empty = _made(doc, tmp_path)
    slide = ElementTree.fromstring(_parts(made)["ppt/slides/slide3.xml"])
    offset = slide.find(f".//{P}sp//{A}off")
    scale = 540 / 842
    assert int(offset.get("x")) == pytest.approx(
        ((960 - 595 * scale) / 2 + 40 * scale) * 12700, abs=12700
    )
    assert int(slide.find(f".//{A}rPr").get("sz")) == pytest.approx(3000 * scale, abs=2)


def test_links_raised_letters_and_odd_letters(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=960, height=540)
    page.insert_text((40, 100), "Agua H", fontsize=20)
    page.insert_text((40 + pymupdf.get_text_length("Agua H", fontsize=20), 104), "2", fontsize=12)
    page.insert_text((40, 300), "Ir <aquí> & ya", fontsize=20)
    where = pymupdf.Rect(36, 280, 200, 306)
    page.insert_link({"kind": 2, "from": where, "uri": "https://ejemplo.org/?a=1&b=2"})
    made, _empty = _made(doc, tmp_path)
    parts = _parts(made)
    slide = ElementTree.fromstring(parts["ppt/slides/slide1.xml"])
    lowered = [
        run.find(f"{A}t").text
        for run in slide.iter(f"{A}r")
        if int(run.find(f"{A}rPr").get("baseline", "0")) < 0
    ]
    assert lowered == ["2"]
    link = slide.find(f".//{A}hlinkClick").get(f"{R}id")
    relations = ElementTree.fromstring(parts["ppt/slides/_rels/slide1.xml.rels"])
    (target,) = [one.get("Target") for one in relations if one.get("Id") == link]
    assert target == "https://ejemplo.org/?a=1&b=2"


def test_a_picture_repeated_is_kept_once(tmp_path):
    doc = pymupdf.open()
    for _page in range(3):
        page = doc.new_page(width=960, height=540)
        page.insert_image(pymupdf.Rect(700, 20, 900, 120), pixmap=_photo())
    made, _empty = _made(doc, tmp_path)
    assert sum(name.startswith("ppt/media/") for name in _parts(made)) == 1


def test_stopping_leaves_nothing(tmp_path):
    with pytest.raises(ExportError):
        export_powerpoint(
            Source(EJEMPLOS / "boe.pdf"),
            [0, 1],
            tmp_path / "hecho.pptx",
            progress=lambda done, _total: done < 1,
        )
    assert not list(tmp_path.iterdir())


def test_what_is_in_a_field_goes_once_to_word_too(tmp_path):
    """The words of a field come among the letters of the page and as its value."""
    with pymupdf.open(EJEMPLOS / "formulario.pdf") as doc:
        for widget in doc[0].widgets():
            if widget.field_type == pymupdf.PDF_WIDGET_TYPE_TEXT:
                widget.field_value = "Leire"
                widget.update()
                break
        doc.save(tmp_path / "relleno.pdf")
    source = Source(tmp_path / "relleno.pdf")
    word, _empty = export_word(source, [0], tmp_path / "hecho.docx")
    slides, _empty = export_powerpoint(source, [0], tmp_path / "hecho.pptx")
    assert _parts(word)["word/document.xml"].count(b"Leire") == 1
    assert _parts(slides)["ppt/slides/slide1.xml"].count(b"Leire") == 1
