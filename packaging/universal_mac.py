"""Join the program for a Mac with an Apple chip and the one for Intel in a single one.

Usage on a Mac (from the repository root), with PyInstaller installed:
    python packaging/universal_mac.py APPLE_CHIP.app INTEL.app dist/Papiro-PDF.app

People expect one file for every Mac (decided by Julen, 30/12/2026). Each half
is built and complete on a Mac of its kind (``packaging/build.py``); here every
piece with machine code is joined with ``lipo``, Apple's own tool, and macOS
starts the half that fits. Everything else is there once.

The two halves must say the same outside the machine code: the Python modules
are kept once, so a difference would be a program that works on one Mac and
fails on the other. Anything unexpected stops here instead of being published.
"""

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import CodeType

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = Path("Contents/MacOS/Papiro-PDF")
SIGNATURE = Path("Contents/_CodeSignature")
MACHINE_CODE = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")  # one kind of Mac, or several
# Only says how PyMuPDF was built (its date, its branch): nothing uses it.
MODULES_THAT_MAY_DIFFER = {"pymupdf._build"}
# Keeps, in a name nothing reads (Py_LIMITED_API), which Pythons it was compiled
# for: everything it defines is compared, but not its list of fixed values.
MODULE_WITH_ITS_KIND = "pymupdf.mupdf"

# How Python names a piece compiled for one version of it; for several, just ".so".
ONE_PYTHON = f".cpython-{sys.version_info.major}{sys.version_info.minor}-darwin.so"

Join = Callable[[Path, Path, Path], None]


class HalvesDiffer(Exception):
    """The two programs are not the same one built for two kinds of Mac."""


def is_machine_code(path: Path) -> bool:
    with path.open("rb") as file:
        return file.read(4) in MACHINE_CODE


def may_differ(relative: Path) -> bool:
    """Papers about how a package was installed, and Python's own library
    (the same files in another order)."""
    return relative.name == "base_library.zip" or relative.parts[2].endswith(".dist-info")


def lipo(apple: Path, intel: Path, target: Path) -> None:
    joined = target.with_name(target.name + ".joined")
    subprocess.run(["lipo", "-create", str(apple), str(intel), "-output", str(joined)], check=True)
    shutil.copymode(apple, joined)
    joined.replace(target)


def merge(apple: Path, intel: Path, target: Path, join: Join = lipo) -> int:
    """Make ``target`` out of the two halves. Returns how many pieces were joined."""
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(apple, target, symlinks=True)
    shutil.rmtree(target / SIGNATURE, ignore_errors=True)
    joined = set()
    problems = []
    for piece in sorted(intel.rglob("*")):
        relative = piece.relative_to(intel)
        if relative.is_relative_to(SIGNATURE):
            continue
        ours = target / relative
        plain = ours.with_name(ours.name.removesuffix(ONE_PYTHON) + ".so")
        if ours.name.endswith(ONE_PYTHON) and not ours.exists() and plain.is_file():
            # The same piece under its other name (PyMuPDF for Intel). Both kept,
            # Python would try the Intel one first on every Mac.
            ours = plain
            relative = ours.relative_to(target)
        if piece.is_symlink():
            # A folder can be a link in one half and hold the links in the other.
            if not ours.exists() and not ours.is_symlink():
                ours.symlink_to(piece.readlink())
        elif piece.is_dir():
            ours.mkdir(exist_ok=True)
        elif not ours.exists():
            shutil.copy2(piece, ours)  # only Intel needs it
        elif is_machine_code(piece) != is_machine_code(ours):
            problems.append(f"{relative}: machine code in only one of the two")
        elif is_machine_code(piece):
            join(apple / relative, piece, ours)
            joined.add(relative)
        elif piece.read_bytes() != ours.read_bytes() and not may_differ(relative):
            problems.append(f"{relative}: not the same file")
    for piece in sorted(target.rglob("*")):
        relative = piece.relative_to(target)
        if piece.is_symlink():
            if not piece.exists():
                problems.append(f"{relative}: a link to nothing")
        elif piece.is_file() and is_machine_code(piece) and relative not in joined:
            if (apple / relative).exists():
                problems.append(f"{relative}: missing for Intel")
            else:
                print(f"Only for Intel: {relative}")
    if problems:
        raise HalvesDiffer("\n".join(problems))
    return len(joined)


# ---- the Python inside the program -------------------------------------------


def meaning(value: object) -> object:
    """What a compiled module does, without the folders it was compiled in."""
    if isinstance(value, CodeType):
        return (
            value.co_name,
            value.co_code,
            value.co_names,
            value.co_varnames,
            tuple(meaning(constant) for constant in value.co_consts),
        )
    if isinstance(value, frozenset):
        return sorted(repr(meaning(item)) for item in value)
    return repr(value)


def definitions(module: CodeType) -> object:
    """Every class and function of a module, and every name it uses."""
    inside = [meaning(part) for part in module.co_consts if isinstance(part, CodeType)]
    return (module.co_names, tuple(inside))


def python_inside(program: Path) -> dict[str, object]:
    from PyInstaller.archive.readers import CArchiveReader

    archive = CArchiveReader(str(program))
    found: dict[str, object] = {
        f"start: {name}": archive.extract(name) for name in archive.toc if name != "PYZ.pyz"
    }
    modules = archive.open_embedded_archive("PYZ.pyz")
    for name in modules.toc:
        code = modules.extract(name)
        found[name] = definitions(code) if name == MODULE_WITH_ITS_KIND else meaning(code)
    return found


def check_same_python(apple: dict[str, object], intel: dict[str, object]) -> None:
    different = {
        name
        for name in apple.keys() | intel.keys()
        if name not in apple or name not in intel or apple[name] != intel[name]
    } - MODULES_THAT_MAY_DIFFER
    if different:
        raise HalvesDiffer("Python modules that differ: " + ", ".join(sorted(different)))


def sign(app: Path) -> None:
    """As build.sign_mac_app: joining the pieces broke each half's signature."""
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    apple, intel, target = (Path(argument).resolve() for argument in sys.argv[1:])
    try:
        check_same_python(python_inside(apple / PROGRAM), python_inside(intel / PROGRAM))
        joined = merge(apple, intel, target)
    except HalvesDiffer as problem:
        print(f"The two halves are not the same program:\n{problem}")
        return 1
    sign(target)
    print(f"{target}: {joined} pieces joined.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
