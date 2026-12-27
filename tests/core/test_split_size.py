"""Tests for «Dividir» by size (task V.7)."""

import random
import shutil
import time

import pymupdf
import pytest

from app.core import file_work
from app.core.combine import CombineError, NeedsPassword, Source, split
from app.core.split_size import split_by_size


def with_photos(path, sizes):
    """A document with a photo on each page that cannot be packed: about
    ``sizes`` thousand bytes each."""
    rng = random.Random(7)
    doc = pymupdf.open()
    for number, size in enumerate(sizes):
        page = doc.new_page()
        page.insert_text((72, 72), f"hoja {number + 1}")
        if size:
            noise = rng.randbytes(size * 1000)
            picture = pymupdf.Pixmap(pymupdf.csGRAY, 100, len(noise) // 100, noise, False)
            page.insert_image(pymupdf.Rect(72, 100, 300, 400), pixmap=picture)
    doc.set_toc([[1, "Primero", 1], [1, "Último", len(sizes)]])
    doc.save(path)
    doc.close()
    return path


def texts(path):
    with pymupdf.open(path) as doc:
        return [page.get_text().strip() for page in doc]


def test_no_part_is_over_the_size_and_no_page_is_lost(tmp_path):
    source = with_photos(tmp_path / "fotos.pdf", [40, 40, 40, 90, 10, 0, 0, 0, 60, 60])
    seen = []
    parts = split_by_size(
        Source(source), 130_000, tmp_path, lambda done, total: seen.append((done, total))
    )
    assert all(size <= 130_000 for size in parts.sizes)
    assert [path.stat().st_size for path in parts.files] == list(parts.sizes)
    assert [text for path in parts.files for text in texts(path)] == [
        f"hoja {number}" for number in range(1, 11)
    ]
    assert parts.pages == ((0, 2), (3, 7), (8, 9)), "as many pages in each as fit"
    assert parts.files[0].name == "fotos - parte 1.pdf"
    assert not parts.too_big and seen[-1] == (10, 10)
    assert len(list(tmp_path.iterdir())) == 4, "no provisional file is left"


def test_a_page_over_the_size_goes_alone_and_is_told(tmp_path):
    source = with_photos(tmp_path / "f.pdf", [10, 200, 10, 10])
    parts = split_by_size(Source(source), 100_000, tmp_path)
    assert parts.pages == ((0, 0), (1, 1), (2, 3))
    assert parts.too_big == (1,)


def test_shared_letters_count_once(tmp_path, sample):
    boe = tmp_path / "boe.pdf"
    shutil.copy(sample("boe.pdf"), boe)
    parts = split_by_size(Source(boe), 150_000, tmp_path)
    assert all(size <= 150_000 for size in parts.sizes)
    assert len(parts.files) <= 4


def test_the_parts_of_any_split_do_not_repeat_the_letters(tmp_path, sample):
    boe = sample("boe.pdf")
    with pymupdf.open(boe) as doc:
        count = doc.page_count
    whole = split(Source(boe), [list(range(count))], tmp_path, ["todo.pdf"])[0]
    assert whole.stat().st_size < boe.stat().st_size * 1.2


def test_stopping_leaves_nothing(tmp_path):
    source = with_photos(tmp_path / "f.pdf", [40] * 6)
    with pytest.raises(CombineError):
        split_by_size(Source(source), 100_000, tmp_path, lambda done, _total: done == 0)
    assert list(tmp_path.iterdir()) == [source]


def test_a_password_is_needed(tmp_path, sample):
    locked = sample("con-contrasena.pdf")
    with pytest.raises(NeedsPassword):
        split_by_size(Source(locked), 100_000, tmp_path)
    assert split_by_size(Source(locked, "lector"), 100_000, tmp_path, stem="x").files


def test_in_a_process_of_its_own(tmp_path):
    source = with_photos(tmp_path / "f.pdf", [40] * 4)
    work = file_work.FileWork(file_work.SPLIT_SIZE, source, None, tmp_path, "100000")
    deadline = time.monotonic() + 60
    while work.answer() is None and time.monotonic() < deadline:
        time.sleep(0.02)
    work.stop()
    assert work.answer()[0] == "split" and len(work.answer()[1].files) == 2


def test_the_parts_keep_the_password(tmp_path, sample):
    locked = Source(sample("con-contrasena.pdf"), "lector")
    parts = split_by_size(locked, 10_000_000, tmp_path, password="lector")
    with pymupdf.open(parts.files[0]) as doc:
        assert doc.needs_pass and doc.authenticate("lector")
