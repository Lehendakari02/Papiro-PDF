"""The replies to a note and its pop-up go wherever its page goes, and an
annotation of another program is still found when its page was put back."""

import pymupdf
import pytest

from app.core.combine import Source, merge
from app.core.commands import command_from_dict
from app.core.conversations import answer_order, edited, reply
from app.core.drawing import page_drawings
from app.core.notes import Remove, page_notes
from app.core.page_orders import delete_pages, duplicate_pages, insert_pages
from app.core.redaction import cover_areas

FAR = (300, 300, 320, 320)  # an area with nothing in it


def annotated() -> bytes:
    """A page with a mark, a note answered twice (one answer to the other)
    and a stamp, as Adobe writes them; and a page with nothing."""
    doc = pymupdf.open()
    doc.new_page()
    doc.new_page()
    page = doc[0]
    page.insert_text((72, 100), "Texto de prueba")
    page.add_highlight_annot(pymupdf.Rect(70, 88, 300, 104))
    last = None
    for text in ("Nota", "Respuesta", "Otra respuesta"):
        note = page.add_text_annot((400, 500), text)
        note.set_popup(pymupdf.Rect(420, 500, 500, 560))
        if last is not None:
            doc.xref_set_key(note.xref, "IRT", f"{last} 0 R")
        last = note.xref
    page.add_stamp_annot(pymupdf.Rect(100, 600, 250, 650), stamp=0)
    return doc.tobytes()


@pytest.fixture
def doc():
    with pymupdf.open("pdf", annotated()) as document:
        yield document


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "notas.pdf"
    file.write_bytes(annotated())
    return file


def tied(doc, number=0):
    """Every annotation of a page in order: what it is, what it says, and
    which one it answers, has as its pop-up or belongs to."""
    xrefs = [item[0] for item in doc[number].annot_xrefs()]
    page = f"{doc.page_xref(number)} 0 R"
    found = []
    for xref in xrefs:
        ties = []
        for key in ("IRT", "Popup", "Parent"):
            kind, value = doc.xref_get_key(xref, key)
            ties.append(xrefs.index(int(value.split()[0])) if kind == "xref" else None)
        kind, value = doc.xref_get_key(xref, "P")
        assert kind == "null" or value == page, "it belongs to the page it is on"
        found.append(
            (doc.xref_get_key(xref, "Subtype")[1], doc.xref_get_key(xref, "Contents")[1], *ties)
        )
    return found


def test_preparing_a_copy_leaves_the_document_as_it_is(doc):
    before = [doc.xref_object(item[0]) for item in doc[0].annot_xrefs()]
    cover_areas([(0, FAR)]).prepared(doc)
    after = [doc.xref_object(item[0]) for item in doc[0].annot_xrefs()]
    assert [sorted(text.split()) for text in after] == [sorted(text.split()) for text in before]


@pytest.mark.parametrize("order", [cover_areas([(0, FAR)]), delete_pages([0])])
def test_undoing_brings_the_answers_and_the_popups_back(doc, order):
    before = tied(doc)
    order = order.prepared(doc)
    order.apply(doc)
    order.undo(doc)
    assert tied(doc) == before


def test_the_page_kept_does_not_bring_the_rest_of_the_document(doc):
    order = cover_areas([(0, FAR)]).prepared(doc)
    with pymupdf.open("pdf", order.copy.kept) as kept:
        pages = [
            xref
            for xref in range(1, kept.xref_length())
            if kept.xref_get_key(xref, "Type")[1] == "/Page"
        ]
    assert len(pages) == 1


def test_pages_put_in_and_duplicated_have_them(doc, path):
    before = tied(doc)
    insert_pages(1, [path]).apply(doc)
    assert tied(doc, 1) == before
    duplicate_pages([0]).prepared(doc).apply(doc)
    assert tied(doc, 1) == before
    assert tied(doc, 0) == before


def test_joined_documents_have_them(doc, path, tmp_path):
    merge([Source(path), Source(path)], tmp_path / "juntos.pdf")
    with pymupdf.open(tmp_path / "juntos.pdf") as joined:
        assert tied(joined, 0) == tied(joined, 2) == tied(doc)


def items(doc, number):
    """The order of everything that can be taken away, the answers too."""
    found = [*page_notes(doc, number), *page_drawings(doc, number)]
    return [item.order() for item in found] + [
        answer_order(number, answer, item.rect) for item in found for answer in item.thread[1:]
    ]


@pytest.mark.parametrize("which", range(5))
@pytest.mark.parametrize("how", ["cover", "insert"])
@pytest.mark.parametrize("written", [False, True])
def test_taking_one_away_can_be_redone_on_a_page_put_back(doc, path, how, which, written):
    if how == "cover":
        number, first = 0, cover_areas([(0, FAR)]).prepared(doc)
    else:
        number, first = 1, insert_pages(1, [path])
    first.apply(doc)
    before = tied(doc, number)
    second = Remove(items(doc, number)[which]).prepared(doc)
    if written:
        second = command_from_dict(second.to_dict())
    second.apply(doc)
    without = tied(doc, number)
    assert len(without) < len(before)
    for _ in range(2):
        second.undo(doc)
        assert len(tied(doc, number)) == len(before)
        first.undo(doc)
        first.apply(doc)
        second.apply(doc)
        assert tied(doc, number) == without


@pytest.mark.parametrize("which", range(3))
@pytest.mark.parametrize("answer", [False, True])
def test_answering_and_correcting_can_be_redone_on_a_page_put_back(doc, which, answer):
    first = cover_areas([(0, FAR)]).prepared(doc)
    first.apply(doc)
    (note,) = page_notes(doc, 0)
    before = tied(doc)
    message = note.thread[which]
    second = reply(0, note.thread, "Más") if answer else edited(0, message, "Otras palabras")
    second.apply(doc)
    after = tied(doc)
    assert after != before
    for _ in range(2):
        second.undo(doc)
        assert tied(doc) == before
        first.undo(doc)
        first.apply(doc)
        second.apply(doc)
        assert tied(doc) == after
