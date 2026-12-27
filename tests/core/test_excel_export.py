"""Tests for «Pasar tablas a Excel»: the tables of a PDF as an Excel book."""

from datetime import datetime

import openpyxl
import pymupdf
import pytest

from app.core import i18n
from app.core.combine import NeedsPassword, Source
from app.core.excel_export import Habits, NoTables, export_excel, habits_of, value_of

SPANISH, ENGLISH = Habits(",", True), Habits(".", None)
PROSE = (
    "La Administración sirve con objetividad los intereses generales y actúa de acuerdo con "
    "los principios de eficacia, jerarquía, descentralización y coordinación. "
)


def ruled(page, xs, ys, rows, size=10, horizontal=True):
    for x in xs:
        page.draw_line((x, ys[0]), (x, ys[-1]))
    for y in ys if horizontal else (ys[0], ys[1], ys[-1]):
        page.draw_line((xs[0], y), (xs[-1], y))
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            font = "hebo" if r == 0 else "helv"
            page.insert_text((xs[c] + 4, ys[r] + 14), text, fontsize=size, fontname=font)


def loose(page, xs, top, rows, size=9, step=15):
    """Words lined up in columns, the last ones by their right edge."""
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            x = xs[c]
            if c == len(row) - 1:
                x -= pymupdf.get_text_length(text, fontsize=size)
            page.insert_text((x, top + r * step), text, fontsize=size)


@pytest.fixture
def book(tmp_path):
    """Build a document, export it and give its sheets as lists of rows."""

    def made(draw, pages=1, **options):
        path = tmp_path / "tablas.pdf"
        with pymupdf.open() as doc:
            for _number in range(pages):
                doc.new_page()
            draw(doc)
            count = doc.page_count
            doc.save(path)
        file, tables, empty = export_excel(
            Source(path), list(range(count)), tmp_path / "tablas.xlsx", **options
        )
        read = openpyxl.load_workbook(file)
        assert len(read.sheetnames) == tables
        made.empty, made.book = empty, read
        return [[[cell.value for cell in row] for row in sheet.iter_rows()] for sheet in read]

    return made


# ---- numbers and dates ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "habits", "value", "shape"),
    [
        ("1.234,56", SPANISH, 1234.56, "#,##0.00"),
        ("1.234", SPANISH, 1234, "#,##0"),
        ("1,234", ENGLISH, 1234, "#,##0"),
        ("1,234.50", ENGLISH, 1234.5, "#,##0.00"),
        ("1 234 567,8", SPANISH, 1234567.8, "#,##0.0"),
        ("12,50 €", SPANISH, 12.5, '#,##0.00 "€"'),
        ("$1,200.00", ENGLISH, 1200, '"$"#,##0.00'),
        ("-3,10 EUR", SPANISH, -3.1, '#,##0.00 "€"'),
        ("(1.200,00)", SPANISH, -1200, "#,##0.00"),
        ("250,00-", SPANISH, -250, "0.00"),
        ("−7", SPANISH, -7, "0"),
        ("21 %", SPANISH, 0.21, "0%"),
        ("4,5%", SPANISH, 0.045, "0.0%"),
        ("3.50", SPANISH, 3.5, "0.00"),
        ("2026", SPANISH, 2026, "0"),
        ("0", SPANISH, 0, "0"),
        ("0,75", SPANISH, 0.75, "0.00"),
        ("05/03/2026", SPANISH, datetime(2026, 3, 5), "dd/mm/yyyy"),
        ("5-3-26", SPANISH, datetime(2026, 3, 5), "dd/mm/yyyy"),
        ("03/25/2026", Habits(".", False), datetime(2026, 3, 25), "mm/dd/yyyy"),
        ("2026-03-05", ENGLISH, datetime(2026, 3, 5), "yyyy-mm-dd"),
    ],
)
def test_what_is_a_number_or_a_date_is_written_as_such(text, habits, value, shape):
    found, given = value_of(text, habits)
    assert found == pytest.approx(value) if isinstance(value, float) else found == value
    assert given == shape


@pytest.mark.parametrize(
    "text",
    [
        "0012",  # a code
        "600 123 456",  # a phone
        "1.1.2",  # a section
        "12345678Z",
        "ES91 2100 0418 4502 0005 1332",
        "2100041845020005133212",  # longer than what Excel keeps exact
        "31/02/2026",
        "(12",
        "2 de mayo",
        "12/2026",
        "=1+1",
        "",
        "-",
    ],
)
def test_what_only_looks_like_a_number_stays_as_text(text):
    assert value_of(text, SPANISH) == (text, "")


def test_a_date_that_can_be_read_two_ways_stays_as_text_in_english():
    assert value_of("03/04/2026", ENGLISH) == ("03/04/2026", "")


def test_how_the_document_writes_its_numbers(monkeypatch):
    assert habits_of(["1.234,56", "10,20"]) == Habits(",", True)
    assert habits_of(["1,234.56", "10.20"]).decimal == "."
    assert habits_of(["1.234"]).decimal == ","
    assert habits_of(["10.20", "03/25/2026"]) == Habits(".", False)
    monkeypatch.setattr(i18n, "language", lambda: "en")
    assert habits_of(["1,234"]) == Habits(".", None)
    assert habits_of(["25/03/2026"]).day_first is True


# ---- tables -----------------------------------------------------------------------


def test_a_table_with_lines(book):
    def draw(doc):
        page = doc[0]
        page.insert_text((72, 90), PROSE[:80])
        page.draw_rect((72, 240, 460, 260), fill=(0.8, 0.9, 1), color=None)
        ruled(
            page,
            [72, 200, 330, 460],
            [240, 260, 280, 300],
            [
                ["Concepto", "Cantidad", "Precio"],
                ["Libros", "2", "1.030,50 EUR"],
                ["=A1", "10", "5"],
            ],
        )

    assert book(draw) == [
        [["Concepto", "Cantidad", "Precio"], ["Libros", 2, 1030.5], ["=A1", 10, 5]]
    ]
    sheet = book.book.active
    assert sheet.title == "Página 1"
    assert sheet["A3"].data_type == "s", "never a formula"
    assert sheet["A1"].font.bold and sheet["A1"].fill.start_color.rgb.endswith("CCE5FF")
    assert sheet["C2"].number_format == '#,##0.00 "€"' and sheet["C2"].border.left.style == "thin"
    assert sheet.freeze_panes == "A2"


def test_texts_close_to_each_other_in_two_cells(book):
    """A web page writes them so close that they were one text in one cell,
    and draws only the lines under the rows."""

    def draw(doc):
        page = doc[0]
        xs, ys = [72, 141, 175, 254], [240, 260, 280, 300]
        for y in ys:
            for a, b in zip(xs, xs[1:], strict=False):
                page.draw_rect((a, y - 0.5, b, y), color=None, fill=(0.7, 0.7, 0.7))
        for y, text in zip(
            ys, ("Partida      Antes   Ahora", "Suministros 1.100 1.420"), strict=False
        ):
            page.insert_text((76, y + 14), text, fontsize=12)
        page.insert_text((76, 294), "Luz", fontsize=12)

    ((_head, supplies, light),) = book(draw)
    assert supplies == ["Suministros", 1100, 1420]
    assert light == ["Luz", None, None]


def test_cells_that_were_joined_are_joined(book):
    def draw(doc):
        page = doc[0]
        for y in (200, 220, 240, 260):
            page.draw_line((72, y), (372, y))
        for x in (72, 372):
            page.draw_line((x, 200), (x, 260))
        for x in (172, 272):
            page.draw_line((x, 220), (x, 260))
        page.insert_text((180, 214), "Año 2026", fontsize=10)
        for c, words in enumerate((("Mes", "Enero"), ("Altas", "7"), ("Bajas", "3"))):
            for r, word in enumerate(words):
                page.insert_text((76 + 100 * c, 234 + 20 * r), word, fontsize=10)

    (rows,) = book(draw)
    assert rows == [["Año 2026", None, None], ["Mes", "Altas", "Bajas"], ["Enero", 7, 3]]
    assert [str(joined) for joined in book.book.active.merged_cells.ranges] == ["A1:C1"]


def test_rows_told_apart_when_only_the_columns_are_drawn(book):
    """An invoice: lines between the columns, none between the rows."""

    def draw(doc):
        page = doc[0]
        rows = [
            ["Concepto", "Uds.", "Importe"],
            ["Mesa de", "1", "120,00"],
            ["Silla", "4", "80,00"],
        ]
        ruled(page, [72, 250, 330, 460], [200, 220, 246, 272], rows, horizontal=False)
        page.insert_text((76, 245), "madera clara", fontsize=10)

    (rows,) = book(draw)
    assert rows == [
        ["Concepto", "Uds.", "Importe"],
        ["Mesa de madera clara", 1, 120],
        ["Silla", 4, 80],
    ]


def test_a_statement_without_lines_that_goes_on_in_the_next_page(book):
    head = ["Fecha", "Concepto", "Importe"]

    def draw(doc):
        for number, page in enumerate(doc):
            page.insert_text((60, 40), "Banco de Pruebas, extracto de la cuenta corriente")
            rows = [head] + [
                [f"{day:02d}/0{number + 1}/2026", f"Recibo de la luz {day}", f"-{day}.000,25"]
                for day in range(1, 6)
            ]
            loose(page, [60, 140, 500], 120, rows)

    (rows,) = book(draw, pages=3)
    assert rows[0] == head and len(rows) == 16, "one sheet, its headings once"
    assert rows[1] == [datetime(2026, 1, 1), "Recibo de la luz 1", -1000.25]
    assert rows[-1] == [datetime(2026, 3, 5), "Recibo de la luz 5", -5000.25]
    assert book.book.sheetnames == ["Páginas 1-3"]


def test_the_second_line_of_a_cell_goes_with_the_first(book):
    def draw(doc):
        loose(
            doc[0],
            [60, 140, 500],
            120,
            [
                ["Código", "Artículo", "Precio"],
                ["0012", "Lámpara de mesa", "35,00"],
                ["0013", "Estantería alta", "79,90"],
                ["0014", "Alfombra", "12,00"],
            ],
            step=26,
        )
        doc[0].insert_text((140, 157), "con pantalla blanca", fontsize=9)

    (rows,) = book(draw)
    assert rows[1] == ["0012", "Lámpara de mesa con pantalla blanca", 35]
    assert rows[2] == ["0013", "Estantería alta", 79.9]


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_a_turned_page(book, turn):
    rows = [["Mes", "Total"], ["Enero", "10"], ["Febrero", "20"]]

    def draw(doc):
        with pymupdf.open() as source:
            sheet = source.new_page(width=842, height=595)
            ruled(sheet, [72, 200, 330], [100, 120, 140, 160], rows)
            wide, high = (842, 595) if turn == 180 else (595, 842)
            page = doc.new_page(width=wide, height=high)
            doc.delete_page(0)
            page = doc[0]
            page.show_pdf_page(page.rect, source, 0, rotate=turn)
            page.set_rotation(turn)
            (word, *_rest) = page.get_text("words")
            seen = pymupdf.Rect(word[:4]) * page.rotation_matrix
            assert seen.y0 < 130, "the page is seen the right way up"

    assert book(draw) == [[["Mes", "Total"], ["Enero", 10], ["Febrero", 20]]]


def test_text_in_columns_and_lists_are_not_tables(tmp_path):
    path = tmp_path / "texto.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_textbox((60, 80, 285, 400), PROSE * 4, fontsize=10)
        page.insert_textbox((310, 80, 535, 400), PROSE * 4, fontsize=10)
        for number in range(6):
            page.insert_text((60, 450 + 15 * number), f"{number + 1}.", fontsize=10)
            page.insert_text((90, 450 + 15 * number), "Una cosa de la lista", fontsize=10)
        doc.new_page()
        doc.save(path)
    with pytest.raises(NoTables) as nothing:
        export_excel(Source(path), [0, 1], tmp_path / "nada.xlsx")
    assert nothing.value.empty == [1]
    assert not list(tmp_path.glob("*.xlsx")) and not list(tmp_path.glob("*.tmp"))


def test_two_tables_two_sheets_and_a_name_that_is_taken(book, tmp_path):
    (tmp_path / "tablas.xlsx").write_bytes(b"algo")

    def draw(doc):
        for top in (100, 400):
            ruled(
                doc[0], [72, 200, 330], [top, top + 20, top + 40], [["Mes", "Total"], ["Mayo", "1"]]
            )

    assert len(book(draw)) == 2
    assert book.book.sheetnames == ["Página 1", "Página 1 (2)"]
    assert (tmp_path / "tablas.xlsx").read_bytes() == b"algo"
    assert (tmp_path / "tablas (2).xlsx").exists()


@pytest.mark.parametrize("name", ["boe.pdf", "formulario.pdf", "texto-dificil.pdf"])
def test_documents_without_tables(sample, tmp_path, name):
    with pytest.raises(NoTables):
        export_excel(Source(sample(name)), [0], tmp_path / "x.xlsx")


def test_a_password(sample, tmp_path):
    with pytest.raises(NeedsPassword):
        export_excel(Source(sample("con-contrasena.pdf")), [0], tmp_path / "x.xlsx")
