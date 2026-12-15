"""Starting the program again (after changing a setting that needs it, or an update).

The new copy is started when the old one has already saved everything and is
about to end, so the two never write the settings at the same time.
"""

import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

from app.core.paths import is_packaged

# Variables the running copy set for itself: the new copy must decide again.
OWN_VARIABLES_MARK = "PAPIRO_PDF_VARIABLES_PROPIAS"


def appimage_file(environ: Mapping[str, str] | None = None) -> Path | None:
    """The AppImage file this program runs from (Linux, task 7.6), or None.

    The AppImage's own starter says it in ``APPIMAGE``, with the full path of
    the file that was opened (wherever the person keeps it).
    """
    value = (os.environ if environ is None else environ).get("APPIMAGE", "")
    path = Path(value) if value else None
    return path if path is not None and path.is_absolute() and path.is_file() else None


def relaunch_command() -> list[str]:
    """The command that starts this program again, without any document.

    The tabs come back by themselves (the session is remembered). The
    AppImage is started from its file: the program inside lives in a folder
    the AppImage opens only while that copy runs, and it goes away with it.
    """
    if is_packaged():
        appimage = appimage_file()
        return [str(appimage)] if appimage is not None else [sys.executable]
    return [sys.executable, "-m", "app.main"]


def set_own_variable(environ: dict[str, str], name: str, value: str) -> None:
    """Set a variable for this copy only: a restarted copy will not inherit it."""
    environ[name] = value
    names = [n for n in environ.get(OWN_VARIABLES_MARK, "").split(os.pathsep) if n]
    if name not in names:
        environ[OWN_VARIABLES_MARK] = os.pathsep.join([*names, name])


def relaunch_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """The environment for the new copy: as this one found it when it started."""
    fresh = dict(environ)
    for name in fresh.pop(OWN_VARIABLES_MARK, "").split(os.pathsep):
        fresh.pop(name, None)
    # The packaged program must start as a new program, not as a helper of this one.
    fresh["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return fresh


def relaunch() -> bool:
    """Start the program again. Returns False if it could not be started."""
    try:
        subprocess.Popen(  # noqa: S603 (our own program)
            relaunch_command(),
            env=relaunch_environment(os.environ),
            cwd=None,
            close_fds=True,
        )
    except OSError:
        return False
    return True


# Where the built Linux program finds its own libraries. Set by PyInstaller's
# starter for this program only, which keeps the person's own value apart.
LIBRARY_VARIABLES = ("LD_LIBRARY_PATH",)


def give_back_system_libraries(environ: dict[str, str] | None = None) -> None:
    """Linux (task 7.6): let the programs this one opens use their own libraries.

    The built program finds its libraries through ``LD_LIBRARY_PATH``, which
    its starter sets. A system program started from here (the web browser for
    a link, the mail program, LibreOffice…) would inherit it and load the
    program's libraries instead of its own, and could fail. This program has
    read it already when it started, so it is put back as the person had it.
    """
    environ = os.environ if environ is None else environ
    if not (sys.platform.startswith("linux") and is_packaged()):
        return
    for name in LIBRARY_VARIABLES:
        original = environ.pop(f"{name}_ORIG", None)
        if original:
            environ[name] = original
        else:
            environ.pop(name, None)
