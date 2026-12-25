"""Making, changing and taking away links to webs and pages (task H.4)."""

import pymupdf
import pytest

from app.core.commands import command_from_dict
from app.core.link_orders import AddPageLink, address_written, remove
from app.core.page_links import page_links
from app.core.saving import save_to

BOX = (100.0, 100.0, 200.0, 115.0)
SECOND = (72.0, 118.0, 150.0, 133.0)


@pytest.fixture
def doc():
    with pymupdf.open() as made:
        for _ in range(4):
            made.new_page()
        yield made


@pytest.mark.parametrize(
    ("typed", "address"),
    [
        ("www.boe.es", "https://www.boe.es"),
        (" https://boe.es/a b ", "https://boe.es/a%20b"),
        ("http://viejo.es", "http://viejo.es"),
        ("ana@ejemplo.es", "mailto:ana@ejemplo.es"),
        ("mailto:ana@ejemplo.es", "mailto:ana@ejemplo.es"),
        ("https://", None),
        ("mailto:ana", None),
        ("hola", None),
        ("", None),
        ("C:\\programa.exe", None),
        ("file:///etc/passwd", None),
        ("javascript:alert(1)", None),
    ],
)
def test_the_address_for_what_is_typed(typed, address):
    assert address_written(typed) == address


def test_a_web_link_is_standard_and_can_be_undone(doc, tmp_path):
    order = AddPageLink(0, (BOX, SECOND), "uno", "https://www.boe.es/ñ")
    order.apply(doc)
    order.apply(doc)  # recovered twice: put once
    path = tmp_path / "a.pdf"
    doc.save(path, garbage=3)
    with pymupdf.open(path) as saved:
        links = page_links(saved, 0)
        assert [link.address for link in links] == ["https://www.boe.es/ñ"] * 2
        assert [link.name for link in links] == ["uno"] * 2
        assert links[0].rect == pytest.approx(BOX, abs=0.1)
        assert len(links[0].parts) == 2, "its two lines are one link"
    order.undo(doc)
    assert page_links(doc, 0) == []


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_a_link_to_a_page_lands_at_its_height_as_shown(doc, rotation):
    doc[2].set_rotation(rotation)
    doc[0].set_rotation(rotation)
    AddPageLink(0, (BOX,), "uno", target_page=2, target_top=150.0).apply(doc)
    link = page_links(doc, 0)[0]
    assert link.page == 2 and link.rect == pytest.approx(BOX, abs=0.1)
    if rotation in (0, 180):
        assert link.top == pytest.approx(150, abs=1)


def test_a_link_to_a_page_follows_it_when_the_order_changes(doc):
    AddPageLink(0, (BOX,), "uno", target_page=2).apply(doc)
    doc.move_page(2, 0)  # the page linked is now the first
    assert page_links(doc, 1)[0].page == 0


def test_nowhere_to_go_is_refused(doc):
    from app.core.commands import CommandError

    with pytest.raises(CommandError):
        AddPageLink(0, (BOX,), "uno", target_page=9).apply(doc)
    with pytest.raises(CommandError):
        AddPageLink(0, (), "uno", "https://a.es").apply(doc)


def test_the_journal_brings_it_back():
    for order in (
        AddPageLink(0, (BOX, SECOND), "uno", "https://a.es", line=False),
        AddPageLink(1, (BOX,), "dos", target_page=3, target_top=12.5),
    ):
        assert command_from_dict(order.to_dict()) == order


@pytest.mark.parametrize("instead", [True, False])
def test_a_link_of_another_program_goes_and_comes_back_after_saving(doc, tmp_path, instead):
    doc[0].insert_link(
        {"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(BOX), "uri": "https://viejo.es"}
    )
    path = tmp_path / "a.pdf"
    doc.save(path)
    with pymupdf.open(path) as opened:
        old = page_links(opened, 0)[0]
        new = [AddPageLink(0, (BOX,), "n", "https://nuevo.es")] if instead else []
        change = command_from_dict(remove(0, old.parts, *new).prepared(opened).to_dict())
        change.apply(opened)
        now = ["https://nuevo.es"] if instead else []
        assert [link.address for link in page_links(opened, 0)] == now
        saved = tmp_path / "b.pdf"  # Windows does not let a file held open be replaced
        save_to(opened, saved)
    with pymupdf.open(saved) as opened:
        assert b"viejo.es" not in saved.read_bytes(), "really gone from the file"
        change.undo(opened)
        assert [link.address for link in page_links(opened, 0)] == ["https://viejo.es"]


def test_taking_away_one_made_here_takes_all_its_lines(doc):
    AddPageLink(0, (BOX, SECOND), "uno", "https://a.es").apply(doc)
    AddPageLink(0, (BOX,), "dos", "https://b.es").apply(doc)
    link = next(link for link in page_links(doc, 0) if link.name == "uno")
    change = remove(0, link.parts).prepared(doc)
    change.apply(doc)
    assert [link.name for link in page_links(doc, 0)] == ["dos"]
    change.undo(doc)
    assert sorted(link.name for link in page_links(doc, 0)) == ["dos", "uno", "uno"]
