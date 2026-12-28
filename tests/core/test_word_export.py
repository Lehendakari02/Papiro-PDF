"""Tests for «Pasar a Word»: a PDF made into a Word document to edit (R.8)."""

import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pymupdf
import pytest

from app.core.combine import NeedsPassword, Source
from app.core.export import ExportError
from app.core.word_export import export_word, font_name

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TEXT = (
    "La Administración pública sirve con objetividad los intereses generales y actúa de "
    "acuerdo con los principios de eficacia, jerarquía, descentralización, desconcentración "
    "y coordinación, con sometimiento pleno a la ley y al Derecho. "
)


def _rich(path: Path) -> Path:
    """Three pages: a header and a footer repeated, a heading, a justified
    paragraph, a table with lines, a picture, a link, a highlight, and two
    columns on the second page."""
    doc = pymupdf.open()
    for number in range(3):
        page = doc.new_page()
        page.insert_text((72, 40), "Ministerio de Pruebas", fontsize=9)
        page.insert_text((480, 40), f"Página {number + 1}", fontsize=9)
        page.insert_text(
            (72, 90),
            f"Tema {('Uno', 'Dos', 'Tres')[number]}. Título del tema",
            fontname="hebo",
            fontsize=18,
        )
        page.insert_textbox(pymupdf.Rect(72, 110, 523, 220), TEXT * 2, fontsize=11, align=3)
        if number == 0:
            xs, ys = [72, 200, 330, 460], [240, 260, 280, 300]
            page.draw_rect(pymupdf.Rect(72, 240, 460, 260), fill=(0.8, 0.9, 1), color=None)
            for x in xs:
                page.draw_line((x, ys[0]), (x, ys[-1]))
            for y in ys:
                page.draw_line((xs[0], y), (xs[-1], y))
            rows = [
                ["Concepto", "Cantidad", "Precio"],
                ["Libros", "2", "30"],
                ["Lápices", "10", "5"],
            ]
            for r, row in enumerate(rows):
                for c, word in enumerate(row):
                    page.insert_text((xs[c] + 4, ys[r] + 14), word, fontsize=10)
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), False)
            pix.set_rect(pix.irect, (200, 30, 30))
            page.insert_image(pymupdf.Rect(72, 320, 272, 420), pixmap=pix)
            page.insert_text((72, 450), "Más información en la web del BOE.", fontsize=11)
            page.insert_link(
                {
                    "kind": pymupdf.LINK_URI,
                    "from": pymupdf.Rect(170, 440, 260, 453),
                    "uri": "https://www.boe.es",
                }
            )
            page.add_highlight_annot(page.search_for("objetividad")[0])
        if number == 1:
            page.insert_textbox(pymupdf.Rect(72, 240, 290, 700), TEXT * 5, fontsize=10, align=3)
            page.insert_textbox(
                pymupdf.Rect(305, 240, 523, 700),
                ("Segunda columna. " + TEXT) * 5,
                fontsize=10,
                align=3,
            )
        page.insert_text((72, 810), "Documento de prueba", fontsize=8)
    doc.save(path)
    return path


def _parts(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as package:
        return {name: package.read(name) for name in package.namelist()}


def _paragraphs(xml: bytes) -> list[str]:
    root = ElementTree.fromstring(xml)
    found = []
    for para in root.iter(f"{W}p"):
        text = "".join(
            node.text or ("\t" if node.tag == f"{W}tab" else "")
            for run in para.iter(f"{W}r")
            for node in run
            if node.tag in (f"{W}t", f"{W}tab")
        )
        found.append(text)
    return found


@pytest.fixture(scope="module")
def rich(tmp_path_factory):
    folder = tmp_path_factory.mktemp("word")
    source = _rich(folder / "rico.pdf")
    target, empty = export_word(Source(source), [0, 1, 2], folder / "rico.docx")
    return target, empty, _parts(target)


def test_every_part_is_well_formed_and_listed(rich):
    target, empty, parts = rich
    assert target.name == "rico.docx" and empty == []
    for name, data in parts.items():
        if name.endswith((".xml", ".rels")):
            ElementTree.fromstring(data)  # raises if broken
    types = parts["[Content_Types].xml"].decode()
    for name in parts:
        if name.startswith("word/media/"):
            assert f'Extension="{name.rsplit(".", 1)[1]}"' in types
    relations = parts["word/_rels/document.xml.rels"].decode()
    for name in parts:
        if name.startswith("word/") and name.count("/") >= 1 and name.endswith(("png", "jpeg")):
            assert name.removeprefix("word/") in relations


def test_paragraphs_are_whole_and_headings_are_headings(rich):
    document = rich[2]["word/document.xml"]
    paragraphs = _paragraphs(document)
    joined = [text for text in paragraphs if text.startswith("La Administración")]
    assert any(text.count("sometimiento pleno a la ley y al Derecho.") == 2 for text in joined), (
        "the lines of a paragraph are one paragraph"
    )
    root = ElementTree.fromstring(document)
    headings = [
        "".join(t.text or "" for t in para.iter(f"{W}t"))
        for para in root.iter(f"{W}p")
        if para.find(f"{W}pPr/{W}pStyle") is not None
    ]
    assert "Tema Uno. Título del tema" in headings
    assert b'w:jc w:val="both"' in document, "justified as in the PDF"


def test_the_table_keeps_its_cells_and_colour(rich):
    root = ElementTree.fromstring(rich[2]["word/document.xml"])
    tables = list(root.iter(f"{W}tbl"))
    assert len(tables) == 1
    rows = tables[0].findall(f"{W}tr")
    cells = [
        ["".join(t.text or "" for t in cell.iter(f"{W}t")) for cell in row.findall(f"{W}tc")]
        for row in rows
    ]
    assert cells == [
        ["Concepto", "Cantidad", "Precio"],
        ["Libros", "2", "30"],
        ["Lápices", "10", "5"],
    ]
    first = rows[0].find(f"{W}tc/{W}tcPr/{W}shd")
    assert first is not None and first.get(f"{W}fill") in ("CCE5FF", "CCE6FF")


def test_picture_link_and_highlight(rich):
    parts = rich[2]
    media = [name for name in parts if name.startswith("word/media/")]
    assert len(media) == 1
    assert b"<w:drawing>" in parts["word/document.xml"]
    assert b"https://www.boe.es" in parts["word/_rels/document.xml.rels"]
    assert b"<w:hyperlink" in parts["word/document.xml"]
    assert (
        b'w:fill="FFFF00"' in parts["word/document.xml"] or b"<w:shd" in parts["word/document.xml"]
    )


def test_header_and_footer_once_with_the_page_number(rich):
    parts = rich[2]
    header = parts["word/header1.xml"].decode()
    assert "Ministerio de Pruebas" in header and "PAGE" in header
    assert "Documento de prueba" in parts["word/footer1.xml"].decode()
    body = parts["word/document.xml"].decode()
    assert "Ministerio de Pruebas" not in body and "Documento de prueba" not in body


def test_two_columns_are_word_columns(rich):
    body = rich[2]["word/document.xml"].decode()
    assert 'w:num="2"' in body
    assert 'w:type="column"' in body
    assert "Segunda columna." in body


def test_pages_kept_and_marks_left_out(tmp_path):
    source = _rich(tmp_path / "rico.pdf")
    target, _empty = export_word(
        Source(source), [0, 1, 2], tmp_path / "rico.docx", annotations=False, keep_pages=True
    )
    body = _parts(target)["word/document.xml"].decode()
    assert body.count("<w:pageBreakBefore/>") == 2
    assert "<w:shd" not in body.split("<w:tbl>")[0], "no highlight before the table"


def test_hyphen_at_the_end_of_a_line_is_joined(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Los interesados podrán presentar alega-", fontsize=11)
    page.insert_text((72, 114), "ciones en el plazo de diez días hábiles.", fontsize=11)
    doc.save(tmp_path / "guion.pdf")
    target, _ = export_word(Source(tmp_path / "guion.pdf"), [0], tmp_path / "guion.docx")
    paragraphs = _paragraphs(_parts(target)["word/document.xml"])
    assert "Los interesados podrán presentar alegaciones en el plazo de diez días hábiles." in (
        paragraphs
    )


def test_a_line_that_stops_short_ends_its_paragraph(tmp_path):
    """The BOE preamble (found on Julen's PC, 07/12/2026): a centred title,
    and a short line without a full stop, are not glued to the next
    paragraph, and the paragraph after them stays whole."""
    paragraphs = _paragraphs(_boe_page_three(tmp_path))
    assert "PREÁMBULO" in paragraphs
    assert any(p.startswith("La Nación española, deseando establecer") for p in paragraphs)
    assert any(
        p.startswith("SABED:") and p.endswith("LA SIGUIENTE CONSTITUCIÓN:") for p in paragraphs
    )
    assert "Establecer una sociedad democrática avanzada, y" in paragraphs
    assert any(
        p.startswith("Colaborar") and p.endswith("pueblos de la Tierra.") for p in paragraphs
    )


def _boe_page_three(tmp_path: Path) -> bytes:
    sample = Path(__file__).parents[1] / "ejemplos" / "boe.pdf"
    target, _ = export_word(Source(sample), [2], tmp_path / "boe.docx")
    return _parts(target)["word/document.xml"]


def test_ragged_lines_of_a_narrow_column_stay_one_paragraph(tmp_path):
    """Text aligned left in a narrow column leaves lines short when a long
    word does not fit: that is no new paragraph."""
    text = (
        "Las administraciones públicas desarrollarán procedimientos interadministrativos "
        "de colaboración, especialmente electrónicos, internacionalización, "
        "responsabilidades extraordinariamente complejas e interdepartamentales. "
    ) * 3
    doc = pymupdf.open()
    doc.new_page().insert_textbox(pymupdf.Rect(72, 72, 232, 800), text, fontsize=9)
    doc.save(tmp_path / "estrecho.pdf")
    target, _ = export_word(Source(tmp_path / "estrecho.pdf"), [0], tmp_path / "estrecho.docx")
    paragraphs = [p for p in _paragraphs(_parts(target)["word/document.xml"]) if p]
    assert len(paragraphs) == 1


def test_a_title_over_two_columns_goes_before_them(tmp_path):
    """A title narrower than one column, above both (found on Julen's PC):
    it comes first, and both columns start below it."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 70), "CONTRATO DE ALQUILER", fontsize=15, fontname="hebo")
    for left in (72, 310):
        page.insert_textbox(
            pymupdf.Rect(left, 100, left + 218, 760), TEXT * 6, fontsize=10, align=3
        )
    doc.save(tmp_path / "contrato.pdf")
    target, _ = export_word(Source(tmp_path / "contrato.pdf"), [0], tmp_path / "contrato.docx")
    body = _parts(target)["word/document.xml"].decode()
    title = body.index("CONTRATO DE ALQUILER")
    paragraph = body[body.rfind("<w:p>", 0, title) : title]
    assert "<w:sectPr>" in paragraph, "the title ends a section of its own"
    assert 'w:num="2"' not in paragraph
    assert 'w:num="2"' in body[title:], "the clauses still go in two columns"


def test_an_index_keeps_its_dots_and_numbers_in_line(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    for row, (title, number) in enumerate(
        [("Preámbulo", "3"), ("Título I. De los derechos", "12")]
    ):
        y = 100 + row * 20
        page.insert_text((72, y), title + " " + ". " * 30, fontsize=10)
        page.insert_text((515, y), number, fontsize=10)
    doc.save(tmp_path / "indice.pdf")
    target, _ = export_word(Source(tmp_path / "indice.pdf"), [0], tmp_path / "indice.docx")
    body = _parts(target)["word/document.xml"].decode()
    assert 'w:leader="dot"' in body
    paragraphs = _paragraphs(_parts(target)["word/document.xml"])
    assert "Preámbulo\t3" in paragraphs


def test_a_scan_without_text_is_a_small_picture(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 2480, 3508), False)
    pix.clear_with(255)
    for y in range(200, 3300, 60):  # lines of «text»
        pix.set_rect(pymupdf.IRect(200, y, 2200, y + 25), (0,))
    page.insert_image(page.rect, pixmap=pix)
    doc.save(tmp_path / "escaneado.pdf")
    target, empty = export_word(Source(tmp_path / "escaneado.pdf"), [0], tmp_path / "e.docx")
    assert empty == [0], "said, so the text can be recognised first"
    media = [data for name, data in _parts(target).items() if name.startswith("word/media/")]
    assert len(media) == 1
    picture = pymupdf.Pixmap(media[0])
    assert picture.width <= 1300, "no sharper than needed to be seen"


def test_samples_convert_and_stay_small(sample, tmp_path):
    for name in ("boe.pdf", "factura.pdf", "formulario.pdf", "texto-dificil.pdf", "firmado.pdf"):
        doc = pymupdf.open(sample(name))
        pages = list(range(doc.page_count))
        doc.close()
        target, _empty = export_word(Source(sample(name)), pages, tmp_path / f"{name}.docx")
        assert target.stat().st_size < max(sample(name).stat().st_size, 20_000)
        _paragraphs(_parts(target)["word/document.xml"])
    body = _parts(tmp_path / "boe.pdf.docx")["word/document.xml"].decode()
    assert "Constitución Española" in body and "Artículo 14" in body
    assert "oficina" in _parts(tmp_path / "texto-dificil.pdf.docx")["word/document.xml"].decode()


def test_a_turned_page_reads_straight(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.set_rotation(90)  # a landscape page, with the text upright on it
    where = pymupdf.Point(72, 100) * page.derotation_matrix
    page.insert_text(where, "Una línea en una página girada.", fontsize=12, rotate=90)
    doc.save(tmp_path / "girada.pdf")
    target, _ = export_word(Source(tmp_path / "girada.pdf"), [0], tmp_path / "girada.docx")
    assert "Una línea en una página girada." in _paragraphs(_parts(target)["word/document.xml"])
    assert 'w:orient="landscape"' in _parts(target)["word/document.xml"].decode()


def test_form_values_go_in(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Nombre:", fontsize=11)
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    widget.field_name = "nombre"
    widget.rect = pymupdf.Rect(130, 88, 300, 104)
    widget.field_value = "Julia Pérez"
    page.add_widget(widget)
    doc.save(tmp_path / "formulario.pdf")
    target, _ = export_word(Source(tmp_path / "formulario.pdf"), [0], tmp_path / "f.docx")
    assert "Julia Pérez" in _parts(target)["word/document.xml"].decode()


def test_a_taken_name_is_never_written_over(tmp_path):
    source = _rich(tmp_path / "rico.pdf")
    taken = tmp_path / "rico.docx"
    taken.write_bytes(b"mine")
    target, _ = export_word(Source(source), [0], taken)
    assert target.name == "rico (2).docx" and taken.read_bytes() == b"mine"


def test_stopping_leaves_nothing(tmp_path):
    source = _rich(tmp_path / "rico.pdf")
    with pytest.raises(ExportError):
        export_word(Source(source), [0, 1, 2], tmp_path / "rico.docx", progress=lambda d, t: d < 1)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["rico.pdf"]


def test_a_password_is_asked_for(sample, tmp_path):
    with pytest.raises(NeedsPassword):
        export_word(Source(sample("con-contrasena.pdf")), [0], tmp_path / "x.docx")


def test_font_names_word_knows():
    assert font_name("ABCDEF+TimesNewRomanPS-BoldMT") == "Times New Roman"
    assert font_name("Arimo-Regular") == "Arial"
    assert font_name("Helvetica-Bold") == "Arial"
    assert font_name("ArialNarrow-Bold") == "Arial Narrow"
    assert font_name("Calibri,Bold") == "Calibri"
    assert font_name("GlyphLessFont") == "Arial"


def test_no_page_analysis_with_trained_models(sample, tmp_path):
    """Tables are found from the lines drawn, never with PyMuPDF's page
    analysis (a trained model the program does not include)."""
    code = (
        "import sys; from pathlib import Path\n"
        "from app.core.combine import Source\n"
        "from app.core.word_export import export_word\n"
        f"export_word(Source(Path(r'{sample('boe.pdf')}')), list(range(5)), "
        f"Path(r'{tmp_path / 'b.docx'}'))\n"
        "bad = [m for m in ('numpy', 'onnxruntime', 'pymupdf4llm', 'pymupdf.layout') "
        "if m in sys.modules]\n"
        "print(bad)\n"
    )
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


def _exported(doc, tmp_path) -> dict[str, bytes]:
    source, target = tmp_path / "origen.pdf", tmp_path / "salida.docx"
    doc.save(source)
    export_word(Source(source), list(range(doc.page_count)), target)
    return _parts(target)


def test_several_highlights_are_not_a_picture(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(72, 80, 523, 260), TEXT * 2, fontsize=11)
    for word in ("objetividad", "eficacia", "coordinación", "sometimiento"):
        for place in page.search_for(word):
            page.add_highlight_annot(place)
    parts = _exported(doc, tmp_path)
    body = parts["word/document.xml"]
    assert b"<w:drawing>" not in body and "objetividad" in "".join(_paragraphs(body))


def test_places_to_fill_in_a_row_stay_as_they_are(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "En Bilbao, a ____ de __________ de 20__", fontsize=11)
    parts = _exported(doc, tmp_path)
    said = "".join(_paragraphs(parts["word/document.xml"]))
    assert "a ____ de __________ de 20__" in said


def test_articles_at_the_top_of_each_page_are_not_headers(tmp_path):
    doc = pymupdf.open()
    for number in (1, 6):
        page = doc.new_page()
        page.insert_text((72, 60), f"Artículo {number}. De lo que trata.", fontsize=11)
        page.insert_textbox(pymupdf.Rect(72, 90, 523, 300), TEXT, fontsize=11)
        page.insert_text((280, 810), f"Página {doc.page_count}", fontsize=9)
    parts = _exported(doc, tmp_path)
    said = "".join(_paragraphs(parts["word/document.xml"]))
    assert "Artículo 1." in said and "Artículo 6." in said
    assert "Página 1" not in said, "the number of the page is a footer"
