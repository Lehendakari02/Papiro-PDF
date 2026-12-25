"""How tall the engine believes the letters are while it takes some out.

To take out the letters of an area, MuPDF compares the area with a box as tall
as the font says its letters can be. Some very common fonts (Cambria, among
those of Word) say three times what their letters take, because they also hold
mathematical signs: taking out one word would take out letters of the lines
above and below it too.
"""

from __future__ import annotations

from contextlib import contextmanager


@contextmanager
def real_heights(page, above: float = 1.2, below: float = 0.4):
    """While it lasts, no font of the page is taller than this (in parts of
    the size of the letter), as its letters really are."""
    from pymupdf import mupdf

    fonts: dict[int, tuple] = {}
    text = page.get_textpage()  # (keeps the fonts of the page in use)
    for block in text.this:
        if block.m_internal.type != mupdf.FZ_STEXT_BLOCK_TEXT:
            continue
        for line in block:
            for char in line:
                font = char.m_internal.font
                fonts.setdefault(int(font.this), (font, font.ascender, font.descender))
    try:
        for font, up, down in fonts.values():
            font.ascender, font.descender = min(up, above), max(down, -below)
        yield
    finally:
        for font, up, down in fonts.values():
            font.ascender, font.descender = up, down
        del text
