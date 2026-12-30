"""The one Mac program made of two halves (packaging/universal_mac.py)."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packaging"))
import universal_mac  # noqa: E402

pytestmark = pytest.mark.skipif(os.name == "nt", reason="a Mac program is full of links")

CODE = b"\xcf\xfa\xed\xfe"


def half(folder: Path, kind: bytes) -> Path:
    app = folder / "Papiro-PDF.app"
    for name, content in {
        "Contents/MacOS/Papiro-PDF": CODE + kind,
        "Contents/Frameworks/pymupdf/_mupdf.so": CODE + kind,
        "Contents/Resources/idiomas/ca.po": b"same",
        "Contents/Resources/attrs-1.dist-info/RECORD": kind,
        "Contents/_CodeSignature/CodeResources": kind,
    }.items():
        path = app / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return app


@pytest.fixture
def halves(tmp_path):
    apple, intel = half(tmp_path / "apple", b"apple"), half(tmp_path / "intel", b"intel")
    # As PyInstaller leaves them: a folder of links in one, one link in the other.
    links = apple / "Contents/Resources/pymupdf"
    links.mkdir()
    (links / "_mupdf.so").symlink_to("../../Frameworks/pymupdf/_mupdf.so")
    (intel / "Contents/Resources/pymupdf").symlink_to("../Frameworks/pymupdf")
    return apple, intel, tmp_path / "dist" / "Papiro-PDF.app"


def join(apple: Path, intel: Path, target: Path) -> None:
    target.write_bytes(apple.read_bytes() + intel.read_bytes())


def test_machine_code_is_joined_and_the_rest_is_there_once(halves):
    apple, intel, target = halves
    only_intel = intel / "Contents/Frameworks/libiomp5.dylib"
    only_intel.write_bytes(CODE + b"intel")
    assert universal_mac.merge(apple, intel, target, join) == 2
    joined = CODE + b"apple" + CODE + b"intel"
    assert (target / universal_mac.PROGRAM).read_bytes() == joined
    assert (target / "Contents/Resources/pymupdf/_mupdf.so").read_bytes() == joined
    assert (target / "Contents/Frameworks/libiomp5.dylib").is_file()
    assert not (target / "Contents/_CodeSignature").exists()  # it is signed again


def test_a_piece_with_another_name_is_the_same_piece(halves):
    apple, intel, target = halves
    piece = intel / "Contents/Frameworks/pymupdf/_mupdf.so"
    piece.rename(piece.with_name("_mupdf" + universal_mac.ONE_PYTHON))
    assert universal_mac.merge(apple, intel, target, join) == 2
    folder = target / "Contents/Frameworks/pymupdf"
    assert [path.name for path in folder.iterdir()] == ["_mupdf.so"]
    assert (folder / "_mupdf.so").read_bytes() == CODE + b"apple" + CODE + b"intel"


@pytest.mark.parametrize(
    "change",
    [
        lambda apple, intel: (intel / "Contents/Resources/idiomas/ca.po").write_bytes(b"other"),
        lambda apple, intel: (intel / "Contents/Frameworks/pymupdf/_mupdf.so").unlink(),
        lambda apple, intel: (intel / universal_mac.PROGRAM).write_bytes(b"#!/bin/sh"),
    ],
)
def test_two_different_programs_are_not_joined(halves, change):
    apple, intel, target = halves
    change(apple, intel)
    with pytest.raises(universal_mac.HalvesDiffer):
        universal_mac.merge(apple, intel, target, join)


def test_the_python_inside_must_be_the_same():
    def module(text, folder):
        return universal_mac.meaning(compile(text, folder, "exec"))

    apple = {"app.main": module("x = {1, 2}", "/a"), "pymupdf._build": 1}
    universal_mac.check_same_python(
        apple, {"app.main": module("x = {1, 2}", "/b"), "pymupdf._build": 2}
    )
    with pytest.raises(universal_mac.HalvesDiffer, match="app.main"):
        universal_mac.check_same_python(apple, dict(apple, **{"app.main": module("x = 3", "/a")}))
    with pytest.raises(universal_mac.HalvesDiffer, match="pkcs11"):
        universal_mac.check_same_python(apple, dict(apple, pkcs11=1))


def test_only_the_kind_noted_in_mupdf_may_differ():
    def module(text):
        return universal_mac.definitions(compile(text, "mupdf.py", "exec"))

    apple = module("KIND = '0x030b0000'\ndef f(): return 1")
    assert module("KIND = None\ndef f(): return 1") == apple
    assert module("KIND = None\ndef f(): return 2") != apple
    assert module("KIND = None\ndef f(): return 1\ndef g(): pass") != apple
