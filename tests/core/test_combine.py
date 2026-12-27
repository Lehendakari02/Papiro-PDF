"""Tests for joining, cutting and taking pages out into new documents."""

import json

import pymupdf
import pytest

from app.core import file_work
from app.core.combine import (
    CombineError,
    NeedsPassword,
    Source,
    every,
    extract,
    free_name,
    merge,
    outline_parts,
    parse_ranges,
    part_names,
    safe_name,
    split,
)


def make(path, name, count, outline=None):
    doc = pymupdf.open()
    for number in range(count):
        page = doc.new_page()
        page.insert_text((72, 72), f"{name} {number + 1}")
    doc[0].add_text_annot((100, 100), f"nota de {name}")
    if outline:
        doc.set_toc(outline)
    doc.save(path)
    doc.close()
    return path


def texts(path) -> list[str]:
    with pymupdf.open(path) as doc:
        return [page.get_text().strip() for page in doc]


def outline(path):
    with pymupdf.open(path) as doc:
        return doc.get_toc()


@pytest.fixture
def three(tmp_path):
    return [
        make(tmp_path / "tema1.pdf", "A", 2, [[1, "Intro", 1], [2, "Detalle", 2]]),
        make(tmp_path / "tema2.pdf", "B", 1),
        make(tmp_path / "tema3.pdf", "C", 3),
    ]


def test_joining_puts_every_page_in_order(three, tmp_path):
    target = tmp_path / "unido.pdf"
    assert merge([Source(path) for path in three], target) == 6
    assert texts(target) == ["A 1", "A 2", "B 1", "C 1", "C 2", "C 3"]
    with pymupdf.open(target) as doc:
        assert [annot.info["content"] for annot in doc[2].annots()] == ["nota de B"]


def test_each_document_is_an_entry_of_the_outline(three, tmp_path):
    target = tmp_path / "unido.pdf"
    merge([Source(path) for path in three], target)
    assert outline(target) == [
        [1, "tema1", 1],
        [2, "Intro", 1],
        [3, "Detalle", 2],
        [1, "tema2", 3],
        [1, "tema3", 4],
    ]


def test_a_document_with_a_password_needs_it(tmp_path, sample):
    locked = sample("con-contrasena.pdf")
    other = make(tmp_path / "a.pdf", "A", 1)
    with pytest.raises(NeedsPassword) as told:
        merge([Source(other), Source(locked)], tmp_path / "u.pdf")
    assert told.value.path == locked
    assert merge([Source(other), Source(locked, "lector")], tmp_path / "u.pdf") >= 2


def test_a_damaged_document_is_told_and_nothing_is_left(tmp_path):
    bad = tmp_path / "roto.pdf"
    bad.write_bytes(b"esto no es un pdf")
    good = make(tmp_path / "a.pdf", "A", 1)
    with pytest.raises(CombineError):
        merge([Source(good), Source(bad)], tmp_path / "u.pdf")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["a.pdf", "roto.pdf"]


def test_the_result_never_goes_over_a_document_used(three):
    with pytest.raises(CombineError):
        merge([Source(path) for path in three], three[1])
    assert texts(three[1]) == ["B 1"]


def test_ranges_as_people_write_them():
    assert parse_ranges("1-3, 5, 7-", 9) == [[0, 1, 2], [4], [6, 7, 8]]
    assert parse_ranges("-2; 3–4", 4) == [[0, 1], [2, 3]]
    for wrong in ("", "0", "3-1", "1-12", "a", "-"):
        with pytest.raises(ValueError):
            parse_ranges(wrong, 10)


def test_parts_of_so_many_pages():
    assert every(7, 3) == [[0, 1, 2], [3, 4, 5], [6]]
    assert every(2, 5) == [[0, 1]]


def test_file_names_of_the_parts():
    assert part_names("ley", 2) == ["ley - parte 1.pdf", "ley - parte 2.pdf"]
    assert part_names("ley", 10)[0] == "ley - parte 01.pdf"
    assert part_names("ley", 2, ["Título I: ¿qué?", ""]) == [
        "ley - 1 Título I ¿qué.pdf",
        "ley - parte 2.pdf",
    ]
    assert safe_name('a/b\\c:"d"*?') == "a b c d"


def test_cutting_into_parts_keeps_their_sections(tmp_path):
    source = make(
        tmp_path / "ley.pdf",
        "L",
        6,
        [[1, "Título I", 1], [2, "Art 1", 2], [1, "Título II", 4], [2, "Art 5", 5]],
    )
    made = split(Source(source), [[0, 1, 2], [3, 4, 5]], tmp_path, part_names("ley", 2))
    assert [path.name for path in made] == ["ley - parte 1.pdf", "ley - parte 2.pdf"]
    assert texts(made[1]) == ["L 4", "L 5", "L 6"]
    assert outline(made[0]) == [[1, "Título I", 1], [2, "Art 1", 2]]
    assert outline(made[1]) == [[1, "Título II", 1], [2, "Art 5", 2]]
    assert texts(source) == [f"L {n}" for n in range(1, 7)], "the original is not touched"


def test_parts_never_go_over_files_already_there(tmp_path):
    source = make(tmp_path / "ley.pdf", "L", 2)
    (tmp_path / "ley - parte 1.pdf").write_bytes(b"mio")
    made = split(Source(source), [[0], [1]], tmp_path, part_names("ley", 2))
    assert made[0].name == "ley - parte 1 (2).pdf"
    assert (tmp_path / "ley - parte 1.pdf").read_bytes() == b"mio"
    assert free_name(tmp_path / "otro.pdf") == tmp_path / "otro.pdf"


def test_the_main_sections_of_the_outline(tmp_path):
    source = make(
        tmp_path / "ley.pdf",
        "L",
        6,
        [[1, "Preámbulo", 2], [1, "Título I", 3], [2, "Art 1", 3], [1, "Título II", 5]],
    )
    assert outline_parts(source) == [
        ("Preámbulo", [0, 1]),
        ("Título I", [2, 3]),
        ("Título II", [4, 5]),
    ]
    assert outline_parts(make(tmp_path / "sin.pdf", "S", 3)) == []


def test_taking_pages_out_into_a_new_document(tmp_path):
    source = make(tmp_path / "doc.pdf", "D", 5)
    target = tmp_path / "trozo.pdf"
    target.write_bytes(b"viejo")
    assert extract(Source(source), [3, 0], target) == target
    assert texts(target) == ["D 4", "D 1"]
    with pytest.raises(CombineError):
        extract(Source(source), [0], source)


def test_under_a_single_title_the_sections_inside_it(tmp_path):
    source = make(
        tmp_path / "ley.pdf",
        "L",
        5,
        [[1, "Ley", 1], [2, "Preámbulo", 2], [2, "Título I", 2], [2, "Título II", 4]],
    )
    assert outline_parts(source) == [("Preámbulo", [0, 1, 2]), ("Título II", [3, 4])]


def test_the_boe_is_cut_by_its_titles(sample):
    parts = outline_parts(sample("boe.pdf"))
    assert len(parts) > 5
    assert parts[0][0] == "[Preámbulo]"
    assert any(title.startswith("TÍTULO I") for title, _pages in parts)


def test_links_between_pages_of_a_part_stay(tmp_path):
    """Review of phases 5 and 6, B2: copying the pages one by one lost the
    links from one to another («ver el artículo 14»)."""
    path = tmp_path / "ley.pdf"
    make(path, "Ley", 5)
    with pymupdf.open(path) as doc:
        for source, target in ((1, 3), (3, 3), (1, 0)):
            doc[source].insert_link(
                {
                    "kind": pymupdf.LINK_GOTO,
                    "from": pymupdf.Rect(72, 100 + target * 20, 200, 115 + target * 20),
                    "page": target,
                    "to": pymupdf.Point(0, 0),
                }
            )
        doc.saveIncr()
    made = extract(Source(path), [1, 2, 3], tmp_path / "parte.pdf")
    with pymupdf.open(made) as part:
        assert [link["page"] for link in part[0].get_links()] == [2], "to page 4, now the third"
        assert [link["page"] for link in part[2].get_links()] == [2], "to itself, once"


def test_links_to_a_place_with_a_name_stay(tmp_path):
    """The index of a law points to places with a name, and joining, cutting or
    taking pages out left it dead (57 links of the sample of the BOE)."""
    path = make(tmp_path / "ley.pdf", "Ley", 4)
    with pymupdf.open(path) as doc:
        names = doc.get_new_xref()
        doc.update_object(names, f"<</Dests <</Names [(art3) [{doc.page_xref(2)} 0 R /Fit]]>>>>")
        doc.xref_set_key(doc.pdf_catalog(), "Names", f"{names} 0 R")
        link = doc.get_new_xref()
        doc.update_object(
            link,
            "<</Type/Annot/Subtype/Link/Rect[72 700 200 715]/Border[0 0 0]/A<</S/GoTo/D(art3)>>>>",
        )
        doc.xref_set_key(doc.page_xref(0), "Annots", f"[{link} 0 R]")
        doc.save(tmp_path / "con-nombre.pdf")
    source = Source(tmp_path / "con-nombre.pdf")
    made = extract(source, [2, 0], tmp_path / "parte.pdf")
    with pymupdf.open(made) as part:
        assert texts(made) == ["Ley 3", "Ley 1"], "in the order asked"
        assert [found["page"] for found in part[1].get_links()] == [0]
    alone = extract(source, [0], tmp_path / "sola.pdf")
    with pymupdf.open(alone) as part:
        assert part[0].get_links() == [], "it would lead nowhere"


def test_the_parts_keep_the_password_if_asked(tmp_path, sample):
    """Audit V.18: the parts of a document with a password were left open."""
    locked = Source(sample("con-contrasena.pdf"), "lector")
    closed = extract(locked, [0], tmp_path / "cerrado.pdf", password="lector")
    with pymupdf.open(closed) as doc:
        assert doc.needs_pass and doc.authenticate("lector")
        assert doc.page_count == 1
    freed = extract(locked, [0], tmp_path / "abierto.pdf")
    with pymupdf.open(freed) as doc:
        assert not doc.needs_pass


def test_joining_only_some_pages(three, tmp_path):
    target = tmp_path / "junto.pdf"
    steps = []
    count = merge(
        [Source(path) for path in three],
        target,
        pages=[[1], None, [2, 0]],
        progress=lambda done, total: steps.append((done, total)),
    )
    assert count == 4 and texts(target) == ["A 2", "B 1", "C 3", "C 1"]
    assert [title for level, title, _page in outline(target) if level == 1] == [
        "tema1",
        "tema2",
        "tema3",
    ]
    assert steps[0] == (0, 4) and steps[-1] == (3, 4)
    with pytest.raises(CombineError):
        merge([Source(three[0]), Source(three[1])], tmp_path / "mal.pdf", pages=[[9], None])
    assert not (tmp_path / "mal.pdf").exists()


def test_if_a_part_fails_none_is_left(tmp_path):
    path = make(tmp_path / "libro.pdf", "L", 3)
    folder = tmp_path / "partes"
    folder.mkdir()

    def stop(done, _total):
        if done == 2:
            raise CombineError("stopped")

    with pytest.raises(CombineError):
        split(Source(path), [[0], [1], [2]], folder, ["1.pdf", "2.pdf", "3.pdf"], progress=stop)
    assert list(folder.iterdir()) == []


def test_a_process_of_its_own_joins_and_cuts(three, tmp_path, sample):
    """What ``FileWork`` runs for the heavy ones, and how it answers."""
    asked = {
        "sources": [[str(three[0]), None, None], [str(three[2]), None, [0]]],
        "titles": ["Uno", "Dos"],
    }
    target = tmp_path / "junto.pdf"
    answer = file_work.run(file_work.MERGE, str(three[0]), None, str(target), json.dumps(asked))
    assert answer == ("merged", 3) and texts(target) == ["A 1", "A 2", "C 1"]
    locked = str(sample("con-contrasena.pdf"))
    asked["sources"][1] = [locked, None, None]
    answer = file_work.run(file_work.MERGE, str(three[0]), None, str(target), json.dumps(asked))
    assert answer == ("needs_password", locked)
    asked["sources"][1] = [str(target), None, None]
    answer = file_work.run(file_work.MERGE, str(three[0]), None, str(target), json.dumps(asked))
    assert answer == ("over_a_source",)
    cut = json.dumps({"parts": [[1], [0]], "names": ["b.pdf", "a.pdf"], "overwrite": True})
    answer = file_work.run(file_work.SPLIT, str(three[0]), None, str(tmp_path), cut)
    assert answer == ("files", (tmp_path / "b.pdf", tmp_path / "a.pdf"))
    assert texts(tmp_path / "b.pdf") == ["A 2"]
