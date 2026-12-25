"""One's own text boxes treated as text of the document (task R.3r): marked
inside, searched and selected like the page's letters."""

from dataclasses import replace

import pymupdf
import pytest

from app.core import notes
from app.core.commands import (
    HIGHLIGHT,
    STRIKEOUT,
    UNDERLINE,
    AddMarkup,
    Mark,
    Together,
    command_from_dict,
    markup_for_selection,
    new_name,
)
from app.core.drawing import page_drawings
from app.core.notes import (
    BoxMark,
    box_marks_for_selection,
    marks_after_edit,
    new_text_box,
    page_notes,
    with_mark,
    without_mark,
    wrap_spans,
    wrap_text,
)
from app.core.search import find_in_page, read_page_text
from app.core.selection import caret_at, selected_text

YELLOW = (1.0, 0.92, 0.23)
RED = (0.85, 0.15, 0.15)


@pytest.fixture
def doc():
    document = pymupdf.open()
    page = document.new_page(width=400, height=300)
    page.insert_text((40, 60), "Texto del documento", fontsize=12)
    turned = document.new_page(width=400, height=300)
    turned.set_rotation(90)
    yield document
    document.close()


def letters_baked(doc, number):
    """The letters a viewer really draws, with their boxes as shown."""
    copy = pymupdf.open("pdf", doc.tobytes())
    copy.bake(annots=True)
    page = copy[number]
    found = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                for char in span["chars"]:
                    box = (pymupdf.Rect(char["bbox"]) * page.rotation_matrix).normalize()
                    found.append((char["c"], box))
    return found


# ---- where each line of a text box starts ------------------------------------


@pytest.mark.parametrize(
    "text, width",
    [
        ("Hola mundo bonito\nsegunda línea", 1000),
        ("palabra larga que se corta en varias líneas de un cuadro estrecho", 90),
        ("  dos  espacios\n\nlínea vacía arriba", 70),
        ("supercalifragilisticoespialidoso", 50),
    ],
)
def test_each_line_knows_where_it_starts(text, width):
    spans = wrap_spans(text, notes.SANS, 12, width)
    assert [line for _start, line in spans] == wrap_text(text, notes.SANS, 12, width)
    for start, line in spans:
        assert text[start : start + len(line)] == line


# ---- marks ----------------------------------------------------------------------


def test_marks_join_split_and_follow_their_letters():
    marks = with_mark((), 0, 4, HIGHLIGHT, YELLOW)
    marks = with_mark(marks, 3, 8, HIGHLIGHT, YELLOW)
    assert marks == (BoxMark(0, 8, HIGHLIGHT, YELLOW),)
    marks = with_mark(marks, 2, 5, HIGHLIGHT, RED)  # another colour takes its place
    assert marks == (
        BoxMark(0, 2, HIGHLIGHT, YELLOW),
        BoxMark(2, 5, HIGHLIGHT, RED),
        BoxMark(5, 8, HIGHLIGHT, YELLOW),
    )
    marks = with_mark(marks, 0, 8, UNDERLINE, RED)  # other kinds stay together
    assert len(marks) == 4
    assert without_mark(marks, 0, 8, HIGHLIGHT) == (BoxMark(0, 8, UNDERLINE, RED),)
    moved = marks_after_edit("Hola mundo", "Ay, hola mundo", (BoxMark(5, 10, HIGHLIGHT, RED),))
    assert moved == (BoxMark(9, 14, HIGHLIGHT, RED),)
    shrunk = marks_after_edit("Hola mundo", "Hola", (BoxMark(5, 10, HIGHLIGHT, RED),))
    assert shrunk == ()


@pytest.mark.parametrize("page_number", [0, 1])
def test_marks_are_drawn_where_their_letters_are(doc, page_number):
    text = "Hola mundo bonito\nsegunda línea y algo más"
    order = replace(
        new_text_box(page_number, (100, 100), text),
        marks=(BoxMark(5, 10, HIGHLIGHT, YELLOW), BoxMark(18, 25, STRIKEOUT, RED)),
    )
    order.apply(doc)
    (box,) = [n for n in page_notes(doc, page_number) if n.kind == notes.TEXT_BOX]
    assert box.marks == order.marks
    assert box.order() == order
    # The highlight is under «mundo», yellow, and the letters still black.
    page = doc[page_number]
    baked = letters_baked(doc, page_number)
    written = "".join(c for c, _r in baked)
    x0, y0, x1, y1 = baked[written.index("mundo")][1]
    pix = page.get_pixmap(dpi=72)
    column = [pix.pixel(int((x0 + x1) / 2), y) for y in range(int(y0), int(y1))]
    yellow = [p for p in column if p[0] > 200 and p[1] > 200 and p[2] < 120]
    assert len(yellow) > (y1 - y0) / 3, "yellow behind the «m»"
    assert any(sum(p) < 300 for p in column), "and the letter on top"
    plain = page.get_pixmap(dpi=72, annots=False)
    assert plain.pixel(int((x0 + x1) / 2), int((y0 + y1) / 2)) == (255, 255, 255)
    # Saved and opened again (as Adobe would), they are still there.
    again = pymupdf.open("pdf", doc.tobytes())
    assert page_notes(again, page_number)[-1].marks == order.marks


def test_marks_survive_the_journal_and_changes_of_look(doc):
    order = replace(
        new_text_box(0, (100, 100), "Hola mundo"), marks=(BoxMark(5, 10, UNDERLINE, RED),)
    )
    assert command_from_dict(order.to_dict()) == order
    order.apply(doc)
    (box,) = [n for n in page_notes(doc, 0) if n.kind == notes.TEXT_BOX]
    wider = notes.changed(box, size=20.0, bold=True)
    wider.apply(doc)
    (box,) = [n for n in page_notes(doc, 0) if n.kind == notes.TEXT_BOX]
    assert box.marks == order.marks
    assert wider.own_text_change
    wider.undo(doc)


def test_a_damaged_list_of_marks_leaves_the_text(doc):
    order = replace(new_text_box(0, (100, 100), "Hola"), marks=(BoxMark(0, 4, HIGHLIGHT, RED),))
    order.apply(doc)
    xref = doc[0].first_annot.xref
    doc.xref_set_key(xref, notes.MARKS_KEY, pymupdf.get_pdf_str("[[not json"))
    (box,) = [n for n in page_notes(doc, 0) if n.kind == notes.TEXT_BOX]
    assert box.text == "Hola" and box.marks == ()


# ---- searched and selected like the page --------------------------------------


@pytest.mark.parametrize("page_number", [0, 1])
def test_own_text_is_searched_and_selected(doc, page_number):
    new_text_box(page_number, (100, 150), "Mis apuntes del artículo catorce").apply(doc)
    text = read_page_text(doc[page_number])
    assert "apuntes" in text.chars[text.page_end :]
    (hit,) = find_in_page(text, "articulo", page=page_number)
    # The result is where the word is drawn.
    baked = letters_baked(doc, page_number)
    written = "".join(c for c, _r in baked)
    first = baked[written.index("artículo")][1]
    x0, y0, x1, y1 = hit.rects[0]
    assert abs(x0 - first.x0) < 1.0 and abs(y0 - first.y0) < 3
    # Selected and copied like the page's words; the box is a paragraph apart.
    start = text.page_end
    assert selected_text(text, 0, len(text)).endswith("Mis apuntes del artículo catorce")
    middle = text.box(start + 5)
    assert caret_at(text, middle[0] + 0.1, (middle[1] + middle[3]) / 2) in (start + 4, start + 5)
    assert text.own_place(start + 4) == (page_notes(doc, page_number)[-1].name, 4)
    # Not when only the document counts (comparing two versions).
    assert "apuntes" not in read_page_text(doc[page_number], own=False).chars


def test_a_text_box_over_the_page_wins_the_click(doc):
    new_text_box(0, (38, 48), "encima").apply(doc)
    text = read_page_text(doc[0])
    letter = text.box(text.page_end + 2)
    caret = caret_at(text, (letter[0] + letter[2]) / 2 - 0.1, (letter[1] + letter[3]) / 2)
    assert caret >= text.page_end


def test_marking_a_selection_marks_inside_the_box(doc):
    new_text_box(0, (100, 150), "Mis apuntes del artículo").apply(doc)
    text = read_page_text(doc[0])
    start = text.page_end + 4  # «apuntes»
    assert markup_for_selection(HIGHLIGHT, (0, start), (0, start + 7), lambda n: text) is None
    (order,) = box_marks_for_selection(
        HIGHLIGHT, (0, start), (0, start + 7), lambda n: text, YELLOW, doc
    )
    order.apply(doc)
    (box,) = [n for n in page_notes(doc, 0) if n.kind == notes.TEXT_BOX]
    assert box.marks == (BoxMark(4, 11, HIGHLIGHT, YELLOW),)
    assert not any(a.type[1] == "Highlight" for a in doc[0].annots())
    order.undo(doc)
    (box,) = [n for n in page_notes(doc, 0) if n.kind == notes.TEXT_BOX]
    assert box.marks == ()


def test_a_selection_of_page_and_box_marks_both(doc):
    new_text_box(0, (100, 150), "apuntes").apply(doc)
    text = read_page_text(doc[0])
    page_part = markup_for_selection(HIGHLIGHT, (0, 0), (0, len(text)), lambda n: text)
    box_part = box_marks_for_selection(
        HIGHLIGHT, (0, 0), (0, len(text)), lambda n: text, YELLOW, doc
    )
    together = Together((page_part, *box_part))
    together.apply(doc)
    kinds = [a.type[1] for a in doc[0].annots()]
    assert "Highlight" in kinds and "FreeText" in kinds
    (box,) = [n for n in page_notes(doc, 0) if n.kind == notes.TEXT_BOX]
    assert box.marks == (BoxMark(0, 7, HIGHLIGHT, YELLOW),)
    assert together.own_text_change


# ---- marks of the page left on one's own text by earlier versions -----------


def _old_mark(doc, number, kind, first, last, color=YELLOW, own=True):
    """A mark of the page on letters of a text box, as versions before R.3r
    put it: from the letters the engine reads on the page."""
    page = doc[number]
    letters = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                for char in span["chars"]:
                    box = (pymupdf.Rect(char["bbox"]) * page.rotation_matrix).normalize()
                    letters.append((char["c"], box))
    # The text box (below), or «Texto del documento» of the page itself.
    letters = [(c, box) for c, box in letters if (box.y0 > 90) == own]
    chosen = [box for _c, box in letters[first:last]]
    rows = {}
    for box in chosen:
        rows.setdefault(round(box.y0), []).append(box)
    rects = tuple(
        (
            min(b.x0 for b in row),
            min(b.y0 for b in row),
            max(b.x1 for b in row),
            max(b.y1 for b in row),
        )
        for row in rows.values()
    )
    order = AddMarkup(kind, (Mark(number, rects, new_name()),), color, 0.5)
    order.apply(doc)
    return order


@pytest.mark.parametrize("page_number", [0, 1])
@pytest.mark.parametrize("font", list(notes.FONTS))
def test_letters_are_where_the_engine_writes_them(doc, page_number, font):
    order = new_text_box(
        page_number,
        (60, 100),
        "La competencia para la extinción es del director",
        font,
        14,
        width=120,
        bold=font == notes.SERIF,
    )
    order.apply(doc)
    text = read_page_text(doc[page_number])
    real = {text.own_place(at)[1]: text.box(at) for at in range(text.page_end, len(text))}
    width = doc[page_number].rect.width
    for at, x, y in notes.box_letter_places(order, width):
        x0, y0, x1, y1 = real[at]
        assert x0 <= x <= x1 and y0 <= y <= y1, (at, x, y, real[at])


def test_moving_the_box_takes_the_old_marks_with_it(doc):
    order = new_text_box(0, (60, 100), "La competencia para la extinción", notes.SANS, 12)
    order.apply(doc)
    highlight = _old_mark(doc, 0, HIGHLIGHT, 0, 14)  # «La competencia»
    underline = _old_mark(doc, 0, UNDERLINE, 23, 32, RED)  # «extinción»
    items = page_drawings(doc, 0)
    assert len(items) == 2
    adopted, taken = notes.adopt_page_marks(order, doc[0].rect.width, items)
    assert {item.name for item in taken} == {
        highlight.marks[0].name,
        underline.marks[0].name,
    }
    assert adopted.marks == (
        BoxMark(0, 14, HIGHLIGHT, YELLOW),
        BoxMark(23, 32, UNDERLINE, RED),
    )


def test_a_mark_over_the_page_too_stays_on_the_page(doc):
    order = new_text_box(0, (60, 100), "apuntes", notes.SANS, 12)
    order.apply(doc)
    rects = ((30, 40, 300, 130),)  # from the page's own letters down to the box
    AddMarkup(HIGHLIGHT, (Mark(0, rects, new_name()),), YELLOW, 0.5).apply(doc)
    same, taken = notes.adopt_page_marks(order, doc[0].rect.width, page_drawings(doc, 0))
    assert taken == () and same is order


def test_a_box_with_nothing_on_it_is_left_as_it_is(doc):
    order = new_text_box(0, (60, 200), "apuntes", notes.SANS, 12)
    order.apply(doc)
    _old_mark(doc, 0, HIGHLIGHT, 0, 3, own=False)  # «Tex» of the page itself, far above
    same, taken = notes.adopt_page_marks(order, doc[0].rect.width, page_drawings(doc, 0))
    assert taken == () and same is order


@pytest.mark.parametrize("text", ["uno → dos", "uno\n\n→ dos", "uno\n \ndos", "✓ uno\n\n\ndos ✓"])
def test_text_with_symbols_or_blank_lines_is_found_too(text):
    """They came out as "?" after a blank line, and the finder and the marker
    did not see any of the box."""
    with pymupdf.open() as doc:
        doc.new_page()
        notes.new_text_box(0, (40, 40), text).apply(doc)
        look = int(doc.xref_get_key(doc[0].first_annot.xref, "AP/N")[1].split()[0])
        assert b"?" not in doc.xref_stream(look)
        said = "".join(
            letter for _name, _start, line in notes.own_box_lines(doc[0]) for letter, _rect in line
        )
        assert "uno" in said and "dos" in said
