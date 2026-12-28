"""«Varias tareas seguidas»: a list of steps done to many documents (task V.16)."""

import shutil
from pathlib import Path

import pymupdf
import pytest
from test_many_files import finish

from app.core import many_files
from app.core.many_files import (
    BLANK,
    COMPRESS,
    DONE,
    FAILED,
    FIX,
    HIDDEN,
    MARKS,
    NO_TABLES,
    NOTHING,
    PASSWORD,
    PDFA,
    PROTECT,
    READ,
    STEPS,
    TO_EXCEL,
    TO_IMAGES,
    TO_PDF,
    TO_TEXT,
    TO_WORD,
    UNLOCKED,
    ManyFiles,
    Options,
    Stopped,
    Task,
    do_one,
    documents_in,
    place_for,
    problem_with,
)
from app.core.page_marks import PAGE, TOTAL, PageMarks

SAMPLES = Path(__file__).parents[1] / "ejemplos"


def steps(*works, folder=None, **more) -> Options:
    made = tuple(one if isinstance(one, Options) else Options(one) for one in works)
    return Options(STEPS, folder, steps=made, **more)


def numbering(text=f"{PAGE} de {TOTAL}", continuous=True, **more) -> Options:
    marks = PageMarks(texts=(("bottom-center", text),), count=0, **more)
    return Options(MARKS, marks=marks, continuous=continuous)


def make(path, *texts):
    """A document with one page for each text; "" is a blank one."""
    with pymupdf.open() as doc:
        for text in texts:
            page = doc.new_page()
            if text:
                page.insert_text((72, 200), text)
        doc.save(path)
    return path


def words(path, password=None):
    with pymupdf.open(path) as doc:
        if password:
            assert doc.authenticate(password)
        return [page.get_text().split() for page in doc]


def test_which_order_comes_out_right():
    assert problem_with([READ, MARKS, COMPRESS]) == ""
    assert problem_with([PDFA, TO_WORD]) == ""
    assert problem_with([PDFA, COMPRESS]) == many_files.PDFA_LAST
    assert problem_with([PROTECT, MARKS]) == many_files.PASSWORD_LAST
    assert problem_with([PDFA, PROTECT]) == many_files.PDFA_OR_PASSWORD


def test_a_new_step_goes_where_it_does_best():
    works = []
    for work in (COMPRESS, READ, PROTECT, MARKS, BLANK, TO_WORD):
        works.insert(place_for(work, works), work)
    assert works == [BLANK, READ, MARKS, TO_WORD, COMPRESS, PROTECT]
    assert place_for(BLANK, [COMPRESS, READ]) == 2  # put in an order of their own


def test_a_scan_is_read_numbered_and_made_lighter(tmp_path):
    path = shutil.copy(SAMPLES / "escaneado.pdf", tmp_path / "acta.pdf")
    before = Path(path).read_bytes()
    seen = []
    outcome = do_one(
        Task(Path(path)),
        steps(READ, numbering("folio " + PAGE), COMPRESS),
        at=seen.append,
    )
    assert outcome.result == DONE and seen == [0, 1, 2]
    assert [made.name for made in outcome.targets] == ["acta (listo).pdf"]
    found = words(outcome.targets[0])
    assert all("folio" in page and len(page) > 5 for page in found)
    assert outcome.numbers == (1, len(found))
    assert outcome.after == outcome.targets[0].stat().st_size
    assert Path(path).read_bytes() == before
    assert sorted(one.name for one in tmp_path.iterdir()) == ["acta (listo).pdf", "acta.pdf"]


def test_other_kinds_of_file_come_out_as_the_document_was_then(tmp_path):
    path = make(tmp_path / "carta.pdf", "hola", "adiós")
    out = tmp_path / "copias"
    outcome = do_one(Task(path), steps(TO_TEXT, numbering("folio"), TO_IMAGES, folder=out))
    assert sorted(made.relative_to(out).as_posix() for made in outcome.targets) == [
        "carta.pdf",
        "carta.txt",
        "carta/carta - página 1.png",
        "carta/carta - página 2.png",
    ]
    assert "folio" not in (out / "carta.txt").read_text(encoding="utf-8")
    assert all("folio" in page for page in words(out / "carta.pdf"))
    only = do_one(
        Task(path), steps(numbering("folio"), TO_TEXT, folder=tmp_path / "otra", keep_pdf=False)
    )
    assert [made.name for made in only.targets] == ["carta.txt"]
    assert "folio" in only.targets[0].read_text(encoding="utf-8")


def test_what_does_not_come_out_is_said_and_the_rest_does(tmp_path):
    path = make(tmp_path / "carta.pdf", "hola")
    outcome = do_one(Task(path), steps(numbering("folio"), TO_EXCEL))
    assert outcome.result == DONE and NO_TABLES in outcome.notes
    assert [made.name for made in outcome.targets] == ["carta (listo).pdf"]
    alone = do_one(Task(path), steps(READ, TO_EXCEL))
    assert alone.result == NO_TABLES and alone.targets == ()


def test_nothing_to_do_makes_no_copy_beside_but_one_in_the_folder(tmp_path):
    path = make(tmp_path / "carta.pdf", "hola")
    assert do_one(Task(path), steps(READ, BLANK)).result == NOTHING
    assert len(list(tmp_path.iterdir())) == 1
    outcome = do_one(Task(path), steps(READ, BLANK, folder=tmp_path / "copias"))
    assert outcome.result == NOTHING and outcome.targets[0].read_bytes() == path.read_bytes()


def test_a_step_that_fails_leaves_nothing(tmp_path, monkeypatch):
    path = make(tmp_path / "carta.pdf", "hola")

    def broken(*_args):
        raise ValueError("no")

    monkeypatch.setattr("app.core.many_files._prepare", broken)
    outcome = do_one(Task(path), steps(numbering("folio"), TO_WORD, HIDDEN))
    assert outcome.result == FAILED and outcome.failed_at == HIDDEN
    assert len(list(tmp_path.iterdir())) == 1


def test_stopping_between_steps(tmp_path):
    path = make(tmp_path / "carta.pdf", "hola")
    with pytest.raises(Stopped):
        do_one(Task(path), steps(numbering("folio"), COMPRESS), lambda _done, _total: False)
    assert len(list(tmp_path.iterdir())) == 1


def test_the_blank_pages_go(tmp_path):
    path = make(tmp_path / "carta.pdf", "uno", "", "dos", "")
    outcome = do_one(Task(path), Options(BLANK))
    assert outcome.targets[0].name == "carta (sin hojas en blanco).pdf"
    assert words(outcome.targets[0]) == [["uno"], ["dos"]]
    empty = make(tmp_path / "vacio.pdf", "", "")
    assert do_one(Task(empty), Options(BLANK)).result == NOTHING


def test_filled_in_hidden_data_and_pdfa(tmp_path):
    form = Path(shutil.copy(SAMPLES / "formulario.pdf", tmp_path / "ficha.pdf"))
    fixed = do_one(Task(form), Options(FIX))
    with pymupdf.open(fixed.targets[0]) as doc:
        assert fixed.result == DONE and not doc.is_form_pdf
    path = make(tmp_path / "carta.pdf", "hola")
    with pymupdf.open(path) as doc:
        doc.set_metadata({"author": "Ana"})
        doc.save(tmp_path / "de ana.pdf")
    clean = do_one(Task(tmp_path / "de ana.pdf"), Options(HIDDEN))
    with pymupdf.open(clean.targets[0]) as doc:
        assert not doc.metadata["author"]
    kept = do_one(Task(tmp_path / "de ana.pdf"), Options(PDFA))
    assert kept.result == DONE and kept.targets[0].name == "de ana (PDF-A).pdf"
    with pymupdf.open(kept.targets[0]) as doc:
        assert "pdfaid" in doc.get_xml_metadata()


def test_a_password_is_put_after_the_rest(tmp_path):
    path = make(tmp_path / "carta.pdf", "hola")
    outcome = do_one(
        Task(path), steps(numbering("folio"), Options(PROTECT, password="abcd"), TO_TEXT)
    )
    pdf = next(made for made in outcome.targets if made.suffix == ".pdf")
    with pymupdf.open(pdf) as doc:
        assert doc.needs_pass
    assert "folio" in words(pdf, "abcd")[0]
    assert any(made.suffix == ".txt" for made in outcome.targets)
    # One that already had a password.
    locked = Path(shutil.copy(SAMPLES / "con-contrasena.pdf", tmp_path / "con.pdf"))
    assert do_one(Task(locked), steps(numbering("folio"), COMPRESS)).result == PASSWORD
    opened = do_one(Task(locked, "lector"), steps(HIDDEN, numbering("folio")))
    assert UNLOCKED in opened.notes
    assert "folio" in words(opened.targets[0])[0]
    again = do_one(Task(locked, "lector"), steps(HIDDEN, Options(PROTECT, password="abcd")))
    assert UNLOCKED not in again.notes and words(again.targets[0], "abcd")


def test_a_folder_numbered_through_after_taking_the_blank_pages_out(tmp_path):
    folder = tmp_path / "docs"
    folder.mkdir()
    make(folder / "1.pdf", "uno", "", "dos")
    (folder / "2.txt").write_text("tres", encoding="utf-8")
    make(folder / "3.pdf", "cuatro")
    works = (TO_PDF, BLANK, MARKS)
    assert [task.path.name for task in documents_in(folder, STEPS)] == ["1.pdf", "3.pdf"]
    tasks = documents_in(folder, STEPS, steps=works)
    assert [task.path.name for task in tasks] == ["1.pdf", "2.txt", "3.pdf"]
    out = tmp_path / "copias"
    work = finish(ManyFiles(tasks, steps(TO_PDF, BLANK, numbering(), folder=out)))
    assert [outcome.result for outcome in work.outcomes] == [DONE] * 3
    assert [outcome.numbers for outcome in work.outcomes] == [(1, 2), (3, 3), (4, 4)]
    assert words(out / "1.pdf")[1][-3:] == ["2", "de", "4"]
    assert words(out / "3.pdf")[0][-3:] == ["4", "de", "4"]
    assert not Path(work._place).exists()
