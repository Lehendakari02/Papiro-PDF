"""Tests for asking less of a modest computer."""

import subprocess
import sys

from app.core import computer

GIGABYTE = 1024**3
MEGABYTE = 1024**2


def test_the_memory_is_known():
    assert computer.memory_bytes() > GIGABYTE


def test_a_computer_with_little_memory_keeps_less(monkeypatch):
    monkeypatch.setattr(computer, "memory_bytes", lambda: 16 * GIGABYTE)
    assert computer.at_most(400 * MEGABYTE) == 400 * MEGABYTE
    monkeypatch.setattr(computer, "memory_bytes", lambda: 4 * GIGABYTE)
    assert computer.at_most(400 * MEGABYTE) == 256 * MEGABYTE
    monkeypatch.setattr(computer, "memory_bytes", lambda: GIGABYTE // 2)
    assert computer.at_most(400 * MEGABYTE) == 64 * MEGABYTE


def test_what_signs_is_not_loaded_to_open_the_program():
    """It was a third of the time the window takes to appear (task P.1)."""
    code = (
        "import sys, app.main; print([m for m in ('pyhanko', 'cryptography') if m in sys.modules])"
    )
    said = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert said.stdout.strip() == "[]"
