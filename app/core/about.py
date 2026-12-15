"""What the program says about itself: its licence and the software it is built on."""

from pathlib import Path

from app.core.paths import is_packaged, resources_dir

SOURCE_URL = "https://github.com/Lehendakari02/Papiro-PDF"
# How to help (donations are voluntary): a section of the project page, so the
# ways to donate can change without a new version of the program.
SUPPORT_URL = SOURCE_URL + "#apoyar-el-proyecto"
OWN_LICENCE_NAME = "AGPL-3.0.txt"
NOTICES_NAME = "AVISOS.txt"
# In the built program the licences sit in plain view, next to the ``.exe``
# (in ``Contents/Resources`` on a Mac).
BUILT_FOLDER_NAME = "licencias"

_SOURCE_FOLDER = Path(__file__).resolve().parents[1] / "recursos" / "licencias"


def licence_folder() -> Path:
    """Folder with the notices and the text of every licence."""
    if is_packaged():
        return resources_dir() / BUILT_FOLDER_NAME
    return _SOURCE_FOLDER


def own_licence_file() -> Path:
    """The licence of Papiro PDF itself."""
    if is_packaged():
        return licence_folder() / OWN_LICENCE_NAME
    return _SOURCE_FOLDER.parents[2] / "LICENSE"


def notices_text() -> str:
    """The list of third-party software, in plain words. Empty if it is missing."""
    try:
        return (licence_folder() / NOTICES_NAME).read_text(encoding="utf-8")
    except OSError:
        return ""
