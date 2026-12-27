"""What its author does not let be done with a document is not lost when
cutting it or joining it with others."""

import pymupdf
import pytest

from app.core import combine, file_work, protection
from app.core.combine import Source, extract, merge, split
from app.core.split_size import split_by_size

PRINT, COPY, CHANGE = (
    pymupdf.PDF_PERM_PRINT,
    pymupdf.PDF_PERM_COPY,
    pymupdf.PDF_PERM_MODIFY,
)
AES, OLDER, OLDEST = (
    pymupdf.PDF_ENCRYPT_AES_256,
    pymupdf.PDF_ENCRYPT_AES_128,
    pymupdf.PDF_ENCRYPT_RC4_128,
)


def limited(path, allowed, how=AES, opens="", pages=4, author="jefa1"):
    with pymupdf.open() as doc:
        for number in range(pages):
            doc.new_page().insert_text((72, 72), f"{path.stem} {number + 1}")
        doc.set_metadata({"title": "Original", "author": "Quien sea"})
        doc.save(path, encryption=how, owner_pw=author, user_pw=opens, permissions=allowed)
    return path


def can(path, password=None):
    with pymupdf.open(path) as doc:
        assert bool(doc.needs_pass) == bool(password)
        assert not password or doc.authenticate(password)
        assert doc[0].get_text().strip()
        return {
            name
            for name, bit in (("print", PRINT), ("copy", COPY), ("change", CHANGE))
            if doc.permissions & bit
        }


@pytest.mark.parametrize("how", [AES, OLDER, OLDEST])
def test_the_parts_keep_what_the_author_asks(tmp_path, how):
    path = limited(tmp_path / "a.pdf", PRINT, how)
    made = split(Source(path), [[0, 1], [3]], tmp_path, ["1.pdf", "2.pdf"])
    made.append(extract(Source(path), [2, 0], tmp_path / "3.pdf"))
    made += split_by_size(Source(path), 10**6, tmp_path).files
    for one in made:
        assert can(one) == {"print"}
        assert protection.state_of(one) == "restricted"
        assert protection.is_author(one, "jefa1")  # who can take it off, as before
    with pymupdf.open(made[2]) as doc:
        assert [page.get_text().strip() for page in doc] == ["a 3", "a 1"]
        assert not doc.metadata["title"]


def test_nothing_of_the_pages_left_out_stays_in_the_part(tmp_path):
    path = limited(tmp_path / "a.pdf", PRINT, pages=300)
    part = extract(Source(path), [0], tmp_path / "1.pdf")
    with pymupdf.open(part) as doc:
        assert doc.xref_length() < 20


def test_a_part_with_limits_can_be_signed(tmp_path):
    path = limited(tmp_path / "a.pdf", PRINT)
    part = extract(Source(path), [0], tmp_path / "1.pdf")
    with pymupdf.open(part) as doc:
        assert doc.xref_get_key(-1, "Encrypt")[0] == "xref"  # what signing needs


def test_with_a_password_to_open_and_limits_both_are_kept(tmp_path):
    path = limited(tmp_path / "a.pdf", COPY, opens="abre1")
    source = Source(path, "abre1")
    kept = extract(source, [0], tmp_path / "1.pdf", "abre1")
    assert can(kept, "abre1") == {"copy"}
    without = extract(source, [0], tmp_path / "2.pdf")  # the box was unticked
    assert can(without) == {"copy"}
    author = extract(Source(path, "jefa1"), [0], tmp_path / "3.pdf")
    assert protection.state_of(author) == "none"  # the author can take it all off


def test_joining_adds_up_what_each_author_asks(tmp_path):
    free = tmp_path / "libre.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "libre")
        doc.save(free)
    first = limited(tmp_path / "a.pdf", PRINT | COPY)
    second = limited(tmp_path / "b.pdf", PRINT)
    third = limited(tmp_path / "c.pdf", COPY)
    target = tmp_path / "unido.pdf"
    assert merge([Source(free), Source(first), Source(second)], target) == 9
    assert can(target) == {"print"} and protection.is_author(target, "jefa1")
    merge([Source(second), Source(third)], target)
    assert can(target) == set() and not protection.is_author(target, "jefa1")
    merge([Source(free), Source(first)], target, password="nueva1")
    assert can(target, "nueva1") == {"print", "copy"}
    merge([Source(free), Source(free)], target)
    assert protection.state_of(target) == "none"


def test_a_document_that_lets_everything_puts_no_limits(tmp_path):
    path = limited(tmp_path / "a.pdf", -1, opens="abre1", author="abre1")
    assert not combine.has_limits(Source(path, "abre1"))
    assert protection.state_of(extract(Source(path, "abre1"), [0], tmp_path / "1.pdf")) == "none"
    assert combine.has_limits(Source(limited(tmp_path / "b.pdf", PRINT)))
    assert not combine.has_limits(Source(tmp_path / "no está.pdf"))


def test_the_work_apart_keeps_them_too(tmp_path):
    path = limited(tmp_path / "a.pdf", PRINT)
    asked = '{"parts": [[0], [1, 2]], "names": ["1.pdf", "2.pdf"], "password": null}'
    answer = file_work.run(file_work.SPLIT, str(path), None, str(tmp_path), asked)
    assert answer[0] == "files" and all(can(one) == {"print"} for one in answer[1])
