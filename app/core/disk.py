"""Pushing what was written all the way to the disk ("Nunca perder trabajo").

``os.fsync`` is enough on Windows and Linux. On a Mac it only hands the data
to the disk's own memory, which a power cut can still lose; Apple asks
programs that must not lose data (databases, editors) for ``F_FULLFSYNC``,
which waits until the data is really stored. If the disk does not know it
(some network or USB disks), the usual ``fsync`` is used.
"""

import hashlib
import os
import sys
from pathlib import Path


def flush(handle: int) -> None:
    """Make sure what was written to the open file ``handle`` is on the disk."""
    if sys.platform == "darwin":
        import fcntl  # not on Windows

        try:
            fcntl.fcntl(handle, fcntl.F_FULLFSYNC)
        except OSError:
            pass
        else:
            return
    os.fsync(handle)


def real_file(path: str | Path) -> Path:
    """The file itself, when ``path`` is a symbolic link to it (Mac and Linux).

    A file is saved by writing a new one that takes its place: done with the
    link, the link would become a file and the one it leads to stay old.
    """
    path = Path(path)
    return Path(os.path.realpath(path)) if path.is_symlink() else path


LONGEST_NAME = 255  # what the disks of every system take for one name
LONGEST_WINDOWS_PATH = 259


def beside(target: str | Path, suffix: str) -> Path:
    """A name for a file written next to ``target`` while it is made:
    ``.name + suffix``, or a short one if that would be too long."""
    target = Path(target)
    usual = target.with_name(f".{target.name}{suffix}")
    too_long = len(os.fsencode(usual.name)) > LONGEST_NAME or (
        os.name == "nt" and len(str(usual.absolute())) > LONGEST_WINDOWS_PATH
    )
    if not too_long:
        return usual
    mark = hashlib.sha256(os.fsencode(target.name)).hexdigest()[:6]
    return target.with_name(f".{mark}.g")
