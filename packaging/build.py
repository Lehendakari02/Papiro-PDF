"""Create the Windows program, or the Mac one, with PyInstaller.

Usage (from the repository root):
    python packaging/build.py [--label TEXT] [--onefile]

Result on Windows: ``dist/Papiro-PDF/`` (a folder with ``Papiro-PDF.exe``
inside), or the single file ``dist/onefile/Papiro-PDF.exe`` with ``--onefile``.
Result on a Mac (Fase 7): ``dist/Papiro-PDF.app``, which ``packaging/dmg.py``
puts in a ``.dmg``.

The project ships the folder. ``--onefile`` is kept only to repeat the
comparison: measured in task 0.2, the single file took 2.7 s to open every
time (it unpacks itself on each start) against under 1 s for the folder.
"""

import argparse
import importlib.util
import os
import plistlib
import re
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_INFO = ROOT / "app" / "_build_info.py"
PROGRAM_NAME = "Papiro-PDF"

# Parts of Qt and Python the program does not use. Leaving them out makes the
# download smaller and the program quicker to start.
EXCLUDED_MODULES = [
    "PySide6.QtNetwork",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtOpenGL",
    "PySide6.QtDBus",
    # Machine-learning layout tools that come with PyMuPDF 2 (see pyproject.toml).
    "pymupdf.layout",
    "pymupdf4llm",
    "onnxruntime",
    "numpy",
    "networkx",
    # Only to make the translation models (tools/modelos_traduccion.py).
    "ctranslate2.converters",
    "ctranslate2.specs",
    "torch",
    "transformers",
    "tkinter",
    "unittest",
    "pydoc",
]


# Files the program reads while running; they keep the same path inside it.
DATA_FOLDERS = [
    "app/recursos/tessdata",  # the language files for text recognition
    "app/recursos/interfaz",  # small pictures of the interface
    "app/recursos/letras",  # the font of the arrows and symbols written on the pages
    "app/recursos/idiomas",  # the interface in other languages (English…)
]
ICON = ROOT / "packaging" / "papiro-pdf.ico"  # drawn by packaging/make_images.py
# The icon of PDF files opened with the program; goes next to the .exe, where
# the installer and app/core/file_association.py point Windows to it.
FILE_ICON = ROOT / "packaging" / "documento-pdf.ico"

IS_MAC = sys.platform == "darwin"
# The Mac program (task 7.3). The identifier says which program it is to macOS;
# the usual form for a program kept on GitHub, with nothing personal in it.
MAC_APP = ROOT / "dist" / f"{PROGRAM_NAME}.app"
MAC_BUNDLE_ID = "io.github.lehendakari02.papiro-pdf"
MAC_MINIMUM_SYSTEM = "14.0"  # what PySide6 6.12 asks for (macOS Sonoma)
MAC_ICON = ROOT / "build" / "papiro-pdf.icns"
# Apple's grid: the drawing of an icon takes 824 of 1024 pixels, centred.
MAC_ICON_DRAWING = 824 / 1024
MAC_LANGUAGES = ["es", "en", "ca", "eu", "gl"]  # so macOS shows its own words in them


def built_root() -> Path:
    """Where the built program's own files are."""
    return MAC_APP / "Contents" if IS_MAC else ROOT / "dist" / PROGRAM_NAME


def resources_root() -> Path:
    """Where the files that go along with the program go (see app/core/paths.py)."""
    return MAC_APP / "Contents" / "Resources" if IS_MAC else ROOT / "dist" / PROGRAM_NAME


def make_mac_icon(target: Path = MAC_ICON) -> Path:
    """Draw the logo as a Mac icon (``.icns``) with ``iconutil``, part of macOS."""
    sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]
    from make_images import png_bytes, render
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter

    from app.ui import icons

    app = QGuiApplication.instance() or QGuiApplication(["build", "-platform", "offscreen"])
    iconset = target.with_suffix(".iconset")
    shutil.rmtree(iconset, ignore_errors=True)
    iconset.mkdir(parents=True)
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            pixels = size * scale
            drawing = round(pixels * MAC_ICON_DRAWING)
            canvas = QImage(pixels, pixels, QImage.Format.Format_ARGB32)
            canvas.fill(Qt.GlobalColor.transparent)
            painter = QPainter(canvas)
            margin = (pixels - drawing) / 2
            painter.drawImage(QRectF(margin, margin, drawing, drawing), render(icons.LOGO, drawing))
            painter.end()
            name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
            (iconset / name).write_bytes(png_bytes(canvas))
    del app
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(target)], check=True)
    return target


def finish_mac_app(version: str) -> None:
    """What PyInstaller does not write in the Mac program's ``Info.plist``.

    PDF files: the program offers itself in «Abrir con» for them (like
    Preview, without taking them over). macOS draws their icon from the
    program's own. The program speaks the five languages of the interface.
    """
    info_file = MAC_APP / "Contents" / "Info.plist"
    with info_file.open("rb") as file:
        info = plistlib.load(file)
    info.update(
        {
            "CFBundleDisplayName": "Papiro PDF",
            "CFBundleName": "Papiro PDF",
            "CFBundleShortVersionString": version,
            "CFBundleVersion": version,
            "CFBundleDevelopmentRegion": "es",
            "CFBundleLocalizations": MAC_LANGUAGES,
            "LSMinimumSystemVersion": MAC_MINIMUM_SYSTEM,
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "AGPL-3.0",
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "PDF",
                    "CFBundleTypeRole": "Editor",
                    "LSHandlerRank": "Alternate",
                    "LSItemContentTypes": ["com.adobe.pdf"],
                    "CFBundleTypeIconSystemGenerated": 1,
                }
            ],
        }
    )
    with info_file.open("wb") as file:
        plistlib.dump(info, file)


def sign_mac_app() -> None:
    """Sign the program for itself ("ad hoc"), without a developer account.

    A Mac with an Apple chip does not run a program with no signature at all.
    This one is not checked by Apple (decided by Julen, 07/12/2026: no paid
    account), so the first time macOS asks to allow it (see the help).
    """
    subprocess.run(
        ["codesign", "--force", "--deep", "--sign", "-", str(MAC_APP)], check=True, cwd=ROOT
    )
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(MAC_APP)], check=True)


def write_build_info(label: str) -> None:
    BUILD_INFO.write_text(
        f'"""Generated by packaging/build.py. Do not edit."""\n\nBUILD_LABEL = {label!r}\n',
        encoding="utf-8",
    )


# Model files PyInstaller copies along with PyMuPDF although nothing can use them.
UNUSED_FOLDERS = ["_internal/pymupdf/layout", "_internal/pymupdf/mupdf-devel"]


def check_qt_spanish() -> None:
    """Qt's Spanish words (Sí/No/Aceptar on its own buttons) must be inside."""
    found = list(built_root().rglob("qtbase_es.qm"))
    if not found:
        raise SystemExit("qtbase_es.qm is missing: Qt's buttons would be in English")
    if not list(built_root().rglob("qtbase_ca.qm")):
        raise SystemExit("qtbase_ca.qm is missing: Qt's buttons would be in English in Catalan")
    for code in ("en", "ca", "eu", "gl"):
        if not list(built_root().rglob(f"idiomas/{code}.po")):
            raise SystemExit(f"idiomas/{code}.po is missing: the interface could not be in it")


def remove_unused_folders() -> None:
    if IS_MAC:
        # In a Mac program, PyInstaller splits "_internal" in two folders.
        # One of the two holds the files and the other links to them: both go,
        # and no link may be left pointing at nothing (the signature fails).
        for part in ("Frameworks", "Resources"):
            for folder in UNUSED_FOLDERS:
                path = built_root() / part / folder.removeprefix("_internal/")
                if path.is_symlink():
                    path.unlink()
                else:
                    shutil.rmtree(path, ignore_errors=True)
        for path in sorted(built_root().rglob("*"), reverse=True):
            if path.is_symlink() and not path.exists():
                path.unlink()
        return
    for folder in UNUSED_FOLDERS:
        shutil.rmtree(ROOT / "dist" / PROGRAM_NAME / folder, ignore_errors=True)


# The licence of the program and of everything inside it goes in plain view,
# next to the ``.exe`` (see app/core/about.py and the "Acerca de" window).
LICENCE_FOLDER = "licencias"
OWN_LICENCE_NAME = "AGPL-3.0.txt"
DIRECT_DEPENDENCIES = [
    "PySide6_Essentials",
    "PyMuPDF",
    "pyHanko",
    "openpyxl",
    "ctranslate2",
    "sentencepiece",
]
# Installed with PyMuPDF but left out of the program (EXCLUDED_MODULES).
NOT_SHIPPED = {"pymupdf-layout", "pymupdf4llm", "onnxruntime", "numpy", "networkx"}
LICENCE_WORDS = ("licen", "copying", "notice", "authors")
# Built from its source code (a Mac with Intel, task 7.3c), PyMuPDF is called
# «pymupdf-lite»: the same PyMuPDF, without the tools left out anyway.
SAME_PACKAGE = {"pymupdf": "pymupdf-lite"}


def _installed(name: str) -> bool:
    try:
        metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return False
    return True


def _plain_name(requirement: str) -> str:
    return re.split(r"[\s;<>=!~\[(]", requirement.strip(), maxsplit=1)[0].lower().replace("_", "-")


def shipped_packages() -> list[metadata.Distribution]:
    """The direct dependencies and everything they need, except what is left out."""
    found: dict[str, metadata.Distribution] = {}
    waiting = [_plain_name(name) for name in DIRECT_DEPENDENCIES]
    while waiting:
        name = waiting.pop()
        if name in found or name in NOT_SHIPPED:
            continue
        try:
            package = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            other = SAME_PACKAGE.get(name)
            if other is None or not _installed(other):
                continue  # only needed on another system, or for an optional extra
            package = metadata.distribution(other)
        found[name] = package
        for requirement in package.requires or []:
            if "extra ==" not in requirement:
                waiting.append(_plain_name(requirement))
    return [found[name] for name in sorted(found)]


def copy_licences(target: Path) -> int:
    """Put every licence text in ``target``. Returns how many packages gave one."""
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(ROOT / "app" / "recursos" / "licencias", target)
    shutil.copyfile(ROOT / "LICENSE", target / OWN_LICENCE_NAME)
    with_text = 0
    for package in shipped_packages():
        texts = [
            file
            for file in package.files or []
            if ".dist-info" in str(file) and any(w in file.name.lower() for w in LICENCE_WORDS)
        ]
        folder = target / "paquetes" / f"{package.name}-{package.version}"
        for file in texts:
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file.locate(), folder / file.name)
        with_text += bool(texts)
    return with_text


def windows_libraries(package: str) -> list[Path]:
    """The DLLs a package brings in its own ``<package>.libs`` folder (Windows).

    Named one by one: numpy brings one with the very same name, and PyInstaller
    keeps only the first it meets, whose order changes from one build to the
    next. When it was numpy's (which is not even shipped), the program was left
    without translation.
    """
    if os.name != "nt":
        return []
    found = importlib.util.find_spec(package)
    if found is None or found.origin is None:
        return []
    libraries = sorted((Path(found.origin).parents[1] / f"{package}.libs").glob("*.dll"))
    if not libraries:
        raise SystemExit(f"{package} has no DLLs of its own any more: look at build.py")
    return libraries


def run_pyinstaller(onefile: bool) -> None:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--icon",
        str(MAC_ICON if IS_MAC else ICON),
        "--name",
        PROGRAM_NAME,
        "--paths",
        str(ROOT),
        "--workpath",
        str(ROOT / "build" / ("onefile" if onefile else "onedir")),
        "--specpath",
        str(ROOT / "build"),
    ]
    if IS_MAC:
        command += ["--osx-bundle-identifier", MAC_BUNDLE_ID]
    for module in EXCLUDED_MODULES:
        command += ["--exclude-module", module]
    # CTranslate2 loads its DLLs by itself from its own folder (task R.11).
    command += ["--collect-binaries", "ctranslate2"]
    for library in windows_libraries("sentencepiece"):
        command += ["--add-binary", f"{library}{os.pathsep}{library.parent.name}"]
    for folder in DATA_FOLDERS:
        command += ["--add-data", f"{ROOT / folder}{os.pathsep}{folder}"]
    if onefile:
        command += ["--onefile", "--distpath", str(ROOT / "dist" / "onefile")]
    else:
        command += ["--onedir", "--distpath", str(ROOT / "dist")]
    command.append(str(ROOT / "packaging" / "launcher.py"))
    subprocess.run(command, check=True, cwd=ROOT)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", default="", help="text shown in the window for this build")
    parser.add_argument("--onefile", action="store_true", help="build a single .exe file")
    options = parser.parse_args()

    write_build_info(options.label)
    try:
        if IS_MAC:
            make_mac_icon()
        run_pyinstaller(options.onefile)
        if not options.onefile:
            remove_unused_folders()
            check_qt_spanish()
            copy_licences(resources_root() / LICENCE_FOLDER)
            if IS_MAC:
                from app import __version__

                finish_mac_app(__version__)
                sign_mac_app()  # the last step: any change after it breaks the signature
            else:
                shutil.copyfile(FILE_ICON, ROOT / "dist" / PROGRAM_NAME / FILE_ICON.name)
    finally:
        # Never leave the generated file behind in a working copy.
        BUILD_INFO.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
