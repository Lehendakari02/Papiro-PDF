"""Tests for changing the document's own index (task H.6)."""

import pymupdf
import pytest

from app.core.bookmarks import AddBookmark, changes_outline
from app.core.commands import CommandError, command_from_dict
from app.core.outline import read_outline
from app.core.outline_orders import (
    AddSection,
    ChangeSection,
    MoveSection,
    RemoveSection,
    place_for,
    places_near,
    without,
)
from app.core.page_orders import copy_of_pages
from app.core.saving import save_to


def index(doc):
    return [(e.level, e.title, e.page) for e in read_outline(doc)]


def written(doc):
    """The index as any other program reads it, with where each item leads."""
    found = []
    for level, title, page, details in doc.get_toc(simple=False):
        found.append((level, title, page, str(details.get("to")), details.get("uri", "")))
    return found


@pytest.fixture
def paper():
    """Six pages, with an index of two levels."""
    with pymupdf.open() as doc:
        for number in range(6):
            doc.new_page().insert_text((72, 72), f"Page {number + 1}")
        doc.set_toc(
            [[1, "Uno", 1], [2, "Uno A", 2], [2, "Uno B", 3], [1, "Dos", 4], [1, "Tres", 5]]
        )
        yield doc


def do(doc, order):
    """As the program does it: kept, written in the journal and read again."""
    if hasattr(order, "prepared"):
        order = order.prepared(doc)
    order = command_from_dict(order.to_dict())
    order.apply(doc)
    return order


def well_built(doc) -> bool:
    """Every item knows its neighbours, and the counts are right."""

    def number(xref, key):
        kind, value = doc.xref_get_key(xref, key)
        return int(value.split()[0]) if kind == "xref" else 0

    def count(xref):
        kind, value = doc.xref_get_key(xref, "Count")
        return int(value) if kind == "int" else 0

    def right(parent, root):
        shown, before, item = 0, 0, number(parent, "First")
        while item:
            if number(item, "Parent") != parent or number(item, "Prev") != before:
                return False
            if not right(item, False):
                return False
            shown += 1 + max(0, count(item))
            before, item = item, number(item, "Next")
        said = count(parent)
        return number(parent, "Last") == before and (said if root else abs(said)) == shown

    return right(number(doc.pdf_catalog(), "Outlines"), True)


def test_a_document_without_index_gets_one(tmp_path):
    with pymupdf.open() as doc:
        for _ in range(3):
            doc.new_page()
        one = do(doc, AddSection((0,), "Introducción", 0, 40.0))
        do(doc, AddSection((1,), "Capítulo 1", 1, 200.0))
        do(doc, AddSection((1, 0), "Apartado", 2, 0.0))
        path = tmp_path / "con-indice.pdf"
        doc.save(path, garbage=1)
        with pymupdf.open(path) as saved:
            assert saved.get_toc() == [
                [1, "Introducción", 1],
                [1, "Capítulo 1", 2],
                [2, "Apartado", 3],
            ]
            tops = [entry.top for entry in read_outline(saved)]
            assert tops == pytest.approx([40.0, 200.0, 0.0], abs=0.5)
            assert well_built(saved)
        one.undo(doc)
        assert [title for _level, title, _page in index(doc)] == ["Capítulo 1", "Apartado"]


ORDERS = [
    AddSection((0, 1), "Nuevo", 1, 100.0),
    AddSection((3,), "Al final", 5, 10.0),
    ChangeSection((1,), "Dos", new_title="Segundo (bis) ñ"),
    ChangeSection((0, 0), "Uno A", page=5, top=300.0),
    MoveSection((0,), (2,), "Uno"),
    MoveSection((2,), (0, 0), "Tres"),
    MoveSection((0, 1), (1,), "Uno B"),
    RemoveSection((0,), "Uno"),
    RemoveSection((0, 1), "Uno B"),
]


@pytest.mark.parametrize("order", ORDERS, ids=lambda order: f"{type(order).__name__}{order.place}")
def test_every_change_is_undone_exactly_and_the_tree_stays_right(paper, order):
    before = written(paper)
    done = do(paper, order)
    after = written(paper)
    assert after != before and well_built(paper)
    done.undo(paper)
    assert written(paper) == before and well_built(paper)
    done.apply(paper)
    assert written(paper) == after and well_built(paper)
    assert changes_outline(done)


def test_what_moving_and_nesting_do(paper):
    do(paper, MoveSection((2,), (0, 0), "Tres"))
    assert index(paper) == [
        (1, "Uno", 0),
        (2, "Tres", 4),
        (2, "Uno A", 1),
        (2, "Uno B", 2),
        (1, "Dos", 3),
    ]
    do(paper, MoveSection((0,), (1,), "Uno"))  # with the ones inside it
    assert [level for level, _title, _page in index(paper)] == [1, 1, 2, 2, 2]


def test_undo_works_after_saving(paper, tmp_path):
    before = written(paper)
    done = do(paper, RemoveSection((0,), "Uno"))
    changed = do(paper, ChangeSection((0,), "Dos", new_title="2", page=0))
    save_to(paper, tmp_path / "guardado.pdf")
    changed.undo(paper)
    done.undo(paper)
    assert written(paper) == before


def test_a_section_taken_away_still_leads_to_its_page_after_the_pages_come_back(paper):
    """Deleting a page and bringing it back makes another object of it."""
    done = do(paper, RemoveSection((1,), "Dos"))
    pages = copy_of_pages(paper, [3])
    pages.apply(paper)
    pages.undo(paper)
    done.undo(paper)
    assert (1, "Dos", 3) in index(paper)


def test_what_other_programs_wrote_stays_as_it_was(paper):
    first, *_rest = paper.get_outline_xrefs()
    place = paper.get_new_xref()
    paper.update_object(place, f"[{paper.page_xref(4)} 0 R /XYZ null 500 null]")
    paper.xref_set_key(first, "A", f"<< /S /GoTo /D {place} 0 R >>")
    paper.xref_set_key(first, "C", "[1 0 0]")
    paper.xref_set_key(first, "F", "2")
    before = read_outline(paper)[0]
    assert before.page == 4 and before.top == pytest.approx(342.0, abs=0.5)
    do(paper, ChangeSection((0,), "Uno", new_title="Primero"))
    assert paper.xref_get_key(first, "C")[1] == "[1 0 0]"
    done = do(paper, RemoveSection((0,), "Primero"))
    done.undo(paper)
    after = read_outline(paper)[0]
    assert (after.page, after.top) == (before.page, before.top)
    (back, *_rest) = paper.get_outline_xrefs()
    assert paper.xref_get_key(back, "C")[1] == "[1 0 0]"
    assert paper.xref_get_key(back, "F")[1] == "2"


def test_a_closed_section_stays_closed(paper):
    root = paper.get_outline_xrefs()[0]
    paper.xref_set_key(root, "Count", "-2")
    do(paper, AddSection((0, 2), "Uno C", 3))
    assert paper.xref_get_key(root, "Count") == ("int", "-3")
    done = do(paper, RemoveSection((0,), "Uno"))
    done.undo(paper)
    assert paper.xref_get_key(paper.get_outline_xrefs()[0], "Count") == ("int", "-3")


def test_never_another_section_than_the_one_asked(paper):
    before = written(paper)
    for order in (
        RemoveSection((1,), "Uno"),
        RemoveSection((9,), "Uno"),
        MoveSection((0,), (0, 0, 0), "Uno"),
        MoveSection((1,), (7, 0), "Dos"),
        AddSection((0,), "Lejos", 99),
    ):
        with pytest.raises(CommandError):
            order.apply(paper)
        assert written(paper) == before


def test_an_index_written_inside_the_catalogue_is_not_lost(paper):
    catalog = paper.pdf_catalog()
    root = int(paper.xref_get_key(catalog, "Outlines")[1].split()[0])
    paper.xref_set_key(catalog, "Outlines", paper.xref_object(root, compressed=True))
    AddBookmark(0, 0.0, "Mío", "b").apply(paper)
    assert [title for _level, title, _page in index(paper)][2:4] == ["Uno", "Uno A"]


def test_the_law_is_read_with_the_height_of_every_article(sample):
    with pymupdf.open(sample("boe.pdf")) as doc:
        entry = next(entry for entry in read_outline(doc) if entry.title == "Artículo 5.")
        (words, *_rest) = doc[entry.page].search_for("Artículo 5.")
        assert entry.top == pytest.approx(words.y0, abs=3)
        done = do(doc, RemoveSection(entry.place, entry.title))
        done.undo(doc)
        assert entry in read_outline(doc)


@pytest.mark.parametrize("turn", [0, 90])
def test_a_place_with_a_name_also_says_its_height(turn):
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=600)
        page.set_rotation(turn)
        doc.set_toc([[1, "Capítulo", 1]])
        (item,) = doc.get_outline_xrefs()
        doc.xref_set_key(item, "A", "null")
        doc.xref_set_key(item, "Dest", "(cap.1)")
        doc.xref_set_key(
            doc.pdf_catalog(),
            "Names",
            f"<< /Dests << /Names [(cap.1) [{page.xref} 0 R /XYZ 50 450 null]] >> >>",
        )
        with pymupdf.open(stream=doc.tobytes()) as again:
            (entry,) = read_outline(again)
    assert (entry.page, entry.top) == (0, 150.0 if turn == 0 else 50.0)


def test_where_a_new_section_goes(paper):
    entries = read_outline(paper)
    assert place_for([], 0, 0.0) == (0,)
    assert place_for(entries, 5, 0.0) == (3,)
    assert place_for(entries, 0, 500.0) == (0, 0)  # before the ones inside «Uno»
    assert place_for(entries, 1, 500.0) == (0, 1)
    AddBookmark(0, 0.0, "Mío", "b").apply(paper)
    assert place_for(read_outline(paper), 1, 500.0) == (1, 1), "the user's bookmarks go first"


def test_where_a_section_can_go_with_one_step(paper):
    entries = read_outline(paper)
    assert places_near(entries, (0,)) == {"down": (1,)}
    assert places_near(entries, (1,)) == {"up": (0,), "in": (0, 2), "down": (2,)}
    assert places_near(entries, (0, 1)) == {"up": (0, 0), "in": (0, 0, 0), "out": (1,)}
    AddBookmark(0, 0.0, "Mío", "b").apply(paper)
    assert places_near(read_outline(paper), (1,)) == {"down": (2,)}, "never into the bookmarks"


def test_the_name_of_a_place_when_another_goes():
    assert without((3, 1), (0,)) == (2, 1)
    assert without((0, 2), (0, 1)) == (0, 1)
    assert without((0, 0), (0, 1)) == (0, 0)
    assert without((1,), (0, 0)) == (1,)
