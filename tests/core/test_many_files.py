"""«Varios archivos a la vez»: the same thing done to many documents."""

import shutil
import time
from pathlib import Path

import pymupdf
import pytest

from app.core import many_files
from app.core.many_files import (
    COMPRESS,
    DONE,
    FAILED,
    NO_TABLES,
    NO_TEXT,
    NO_WRITE,
    NOTHING,
    PASSWORD,
    READ,
    TO_EXCEL,
    TO_IMAGES,
    TO_PDF,
    TO_TEXT,
    TO_WORD,
    UNSIGNED,
    ManyFiles,
    Options,
    Stopped,
    Task,
    do_one,
    documents_in,
)
from app.core.page_marks import PAGE, TOTAL, PageMarks, Watermark

SAMPLES = Path(__file__).parents[1] / "ejemplos"


@pytest.fixture
def folder(tmp_path):
    place = tmp_path / "docs"
    place.mkdir()
    for name in ("boe.pdf", "escaneado.pdf", "con-contrasena.pdf", "firmado.pdf"):
        shutil.copy(SAMPLES / name, place)
    (place / "roto.pdf").write_bytes(b"%PDF-1.7\nnothing else")
    (place / "notas.txt").write_text("Una nota", encoding="utf-8")
    (place / "~$notas.docx").write_bytes(b"x")
    (place / "programa.exe").write_bytes(b"MZ")
    inner = place / "curso" / "tema"
    inner.mkdir(parents=True)
    shutil.copy(SAMPLES / "boe.pdf", inner / "tema 1.pdf")
    return place


def finish(work: ManyFiles, seconds: float = 90) -> ManyFiles:
    limit = time.monotonic() + seconds
    while not work.finished and time.monotonic() < limit:
        work.poll()
        time.sleep(0.02)
    assert work.finished
    return work


def left_over(folder: Path) -> list[Path]:
    return [path for path in folder.rglob(".*")]


def test_the_documents_of_a_folder(folder):
    names = [task.path.name for task in documents_in(folder, COMPRESS)]
    assert names == ["boe.pdf", "con-contrasena.pdf", "escaneado.pdf", "firmado.pdf", "roto.pdf"]
    inner = documents_in(folder, COMPRESS, subfolders=True)[-1]
    assert (inner.path.name, inner.inside) == ("tema 1.pdf", "curso/tema")
    assert [task.path.name for task in documents_in(folder, TO_PDF)] == ["notas.txt"]


def test_a_folder_with_too_many(folder, monkeypatch):
    monkeypatch.setattr(many_files, "MAX_FILES", 2)
    assert len(documents_in(folder, COMPRESS, subfolders=True)) == 2


def test_lighter_copies_beside_and_in_another_folder(folder, tmp_path):
    before = (folder / "boe.pdf").read_bytes()
    doc = pymupdf.open()
    for _ in range(3):
        page = doc.new_page()
        page.insert_text((72, 72), "Hola " * 300)
        page.clean_contents()
    doc.save(folder / "suelto.pdf", expand=255)
    beside = do_one(Task(folder / "suelto.pdf"), Options(COMPRESS))
    assert beside.result == DONE and beside.after < beside.before
    assert [path.name for path in beside.targets] == ["suelto (comprimido).pdf"]
    away = tmp_path / "salida"
    task = Task(folder / "suelto.pdf", inside="curso")
    assert do_one(task, Options(COMPRESS, away)).targets == (away / "curso" / "suelto.pdf",)
    # One that cannot be made smaller is there too, as it was.
    small = Task(away / "curso" / "suelto.pdf")
    assert do_one(small, Options(COMPRESS)).result == NOTHING
    other = do_one(small, Options(COMPRESS, tmp_path / "otra"))
    assert other.result == NOTHING
    assert other.targets[0].read_bytes() == small.path.read_bytes()
    assert (folder / "boe.pdf").read_bytes() == before
    assert not left_over(tmp_path)


def test_the_text_of_a_scan(folder):
    outcome = do_one(Task(folder / "escaneado.pdf"), Options(READ))
    assert outcome.result == DONE
    with pymupdf.open(outcome.targets[0]) as doc:
        assert len(doc[0].get_text().split()) > 20
    assert outcome.targets[0].name == "escaneado (con texto).pdf"
    assert do_one(Task(outcome.targets[0]), Options(READ)).result == NOTHING
    assert do_one(Task(folder / "boe.pdf"), Options(READ)).result == NOTHING


def test_a_photo_with_letters_becomes_a_pdf_with_text(folder):
    with pymupdf.open(folder / "escaneado.pdf") as doc:
        doc[0].get_pixmap(dpi=150).save(folder / "foto.png")
    outcome = do_one(Task(folder / "foto.png"), Options(READ))
    with pymupdf.open(outcome.targets[0]) as doc:
        assert len(doc[0].get_text().split()) > 20


def test_to_other_formats(folder):
    boe = Task(folder / "boe.pdf")
    for work, name in (
        (TO_WORD, "boe.docx"),
        (many_files.TO_POWERPOINT, "boe.pptx"),
        (TO_TEXT, "boe.txt"),
    ):
        outcome = do_one(boe, Options(work))
        assert outcome.result == DONE and outcome.targets == (folder / name,)
        assert outcome.targets[0].stat().st_size
    pictures = do_one(boe, Options(TO_IMAGES, kind="jpg", resolution=96))
    with pymupdf.open(folder / "boe.pdf") as doc:
        assert len(pictures.targets) == doc.page_count
    assert {path.parent for path in pictures.targets} == {folder / "boe"}
    inside = do_one(Task(folder / "escaneado.pdf"), Options(many_files.PICTURES))
    assert {path.parent for path in inside.targets} == {folder / "escaneado"}
    made = do_one(Task(folder / "notas.txt"), Options(TO_PDF))
    assert made.targets == (folder / "notas.pdf",)
    assert do_one(boe, Options(TO_PDF)).result == NOTHING


def test_what_cannot_be_done_is_said(folder, tmp_path):
    def result(name, work, **more):
        return do_one(Task(folder / name), Options(work, **more)).result

    assert result("con-contrasena.pdf", COMPRESS) == PASSWORD
    assert result("roto.pdf", COMPRESS) == FAILED
    assert result("programa.exe", TO_PDF) == FAILED
    assert result("no está.pdf", COMPRESS) == FAILED
    assert result("escaneado.pdf", TO_WORD) == NO_TEXT
    assert result("notas.txt", many_files.PICTURES) == many_files.NO_PICTURES
    assert result("notas.txt", TO_EXCEL) == NO_TABLES
    taken = tmp_path / "un archivo"
    taken.write_text("x")
    assert result("boe.pdf", COMPRESS, folder=taken) == NO_WRITE
    assert not left_over(folder)


def test_a_signed_document_tells_that_the_copy_loses_its_signature(folder):
    outcome = do_one(Task(folder / "firmado.pdf"), Options(COMPRESS, level="fuerte"))
    if outcome.result == DONE:
        assert outcome.notes == (UNSIGNED,)
    else:
        assert outcome.result == NOTHING


def test_stopping_in_the_middle_leaves_nothing_half_done(folder):
    before = sorted(folder.rglob("*"))
    for work in (TO_IMAGES, TO_WORD, TO_TEXT):
        with pytest.raises(Stopped):
            do_one(Task(folder / "boe.pdf"), Options(work), lambda _done, _total: False)
    with pytest.raises(Stopped):
        do_one(Task(folder / "escaneado.pdf"), Options(READ), lambda _done, _total: False)
    assert sorted(folder.rglob("*")) == before


def test_the_whole_batch_goes_on_after_the_bad_ones(folder):
    work = finish(ManyFiles(documents_in(folder, TO_TEXT), Options(TO_TEXT)))
    assert [(o.source.name, o.result) for o in work.outcomes] == [
        ("boe.pdf", DONE),
        ("con-contrasena.pdf", PASSWORD),
        ("escaneado.pdf", NO_TEXT),
        ("firmado.pdf", DONE),
        ("roto.pdf", FAILED),
    ]
    assert not work.stopped


def test_a_document_that_breaks_the_process_does_not_stop_the_rest(folder):
    tasks = [Task(folder / "boe.pdf"), Task(folder / "firmado.pdf")]
    work = ManyFiles(tasks, Options(TO_TEXT))
    work._process.kill()  # as if the first one had crashed the PDF reader
    finish(work)
    assert [(o.source.name, o.result) for o in work.outcomes] == [
        ("boe.pdf", FAILED),
        ("firmado.pdf", DONE),
    ]


def test_stopping_the_batch(folder):
    tasks = [Task(folder / "escaneado.pdf")] * 5
    work = ManyFiles(tasks, Options(READ))
    work.stop()
    finish(work, 30)
    assert work.stopped and len(work.outcomes) < 5
    assert not left_over(folder)


# ---- numbers that go on from one document to the next (task V.11) ----


def pages(path, count):
    with pymupdf.open() as doc:
        for number in range(count):
            doc.new_page().insert_text((72, 72), f"{path.stem} {number + 1}")
        doc.save(path)
    return path


def run_all(tasks, options):
    work = many_files.ManyFiles(tasks, options)
    deadline = time.monotonic() + 90
    while not work.finished and time.monotonic() < deadline:
        work.poll()
        time.sleep(0.02)
    assert work.finished
    return work.outcomes


def test_a_file_numbered_from_one_document_to_the_next(tmp_path, sample):
    one, two = pages(tmp_path / "uno.pdf", 3), pages(tmp_path / "dos.pdf", 2)
    locked = tmp_path / "cerrado.pdf"
    locked.write_bytes(sample("con-contrasena.pdf").read_bytes())
    out = tmp_path / "copias"
    marks = PageMarks(texts=(("bottom-center", f"EXP-{PAGE} de {TOTAL}"),), digits=6, start=1)
    outcomes = run_all(
        [Task(one), Task(locked), Task(two)],
        Options(many_files.MARKS, folder=out, marks=marks, continuous=True),
    )
    assert [outcome.numbers for outcome in outcomes] == [(1, 3), None, (4, 5)]
    assert outcomes[1].result == many_files.PASSWORD
    with pymupdf.open(out / "dos.pdf") as doc:
        assert "EXP-000004 de 5" in doc[0].get_text() and "EXP-000005 de 5" in doc[1].get_text()
    with pymupdf.open(one) as doc:
        assert "EXP" not in doc[0].get_text(), "the original is as it was"


def test_each_one_from_its_second_page_on_its_own(tmp_path):
    one, single = pages(tmp_path / "uno.pdf", 3), pages(tmp_path / "suelta.pdf", 1)
    marks = PageMarks(texts=(("bottom-center", f"{PAGE}/{TOTAL}"),), first=1)
    outcomes = run_all([Task(one), Task(single)], Options(many_files.MARKS, marks=marks))
    assert outcomes[0].targets == (tmp_path / "uno (numerado).pdf",)
    with pymupdf.open(outcomes[0].targets[0]) as doc:
        assert "/" not in doc[0].get_text() and "2/2" in doc[2].get_text()
    assert outcomes[1].notes == (many_files.SHORT,) and outcomes[1].numbers is None
    mark = PageMarks(watermark=Watermark("COPIA"))
    copy = do_one(Task(one), Options(many_files.MARKS, marks=mark))
    assert copy.targets == (tmp_path / "uno (con marca).pdf",) and copy.numbers is None
    assert do_one(Task(one), Options(many_files.MARKS, marks=PageMarks())).result == "fallo"
