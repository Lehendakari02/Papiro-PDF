"""What this computer has, so that a modest one is not asked for too much."""

import ctypes
import os
import sys
from functools import cache

SHARE = 16  # what is kept of one kind takes at most this part of the memory
LEAST = 64 * 1024 * 1024
ORDINARY = 8 * 1024**3  # when it cannot be known


@cache
def memory_bytes() -> int:
    """How much memory (RAM) the computer has."""
    try:
        if sys.platform == "win32":

            class Status(ctypes.Structure):
                _fields_ = [
                    ("length", ctypes.c_ulong),
                    ("load", ctypes.c_ulong),
                    ("total", ctypes.c_ulonglong),
                    ("available", ctypes.c_ulonglong),
                    ("total_page", ctypes.c_ulonglong),
                    ("available_page", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong),
                    ("available_virtual", ctypes.c_ulonglong),
                    ("available_extended", ctypes.c_ulonglong),
                ]

            status = Status(length=ctypes.sizeof(Status))
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.total)
            return ORDINARY
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        return ORDINARY


def at_most(wanted: int) -> int:
    """``wanted`` bytes, or fewer in a computer with little memory: 256 MB
    with 4 GB of it."""
    return min(wanted, max(memory_bytes() // SHARE, LEAST))
