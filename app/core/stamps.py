"""Quick marks and stamps for documents without fields: ✓, ✗, ●, today's date,
"Recibido" with its date, time and entry number, stamps with words («PAGADO»,
or one's own) and stamps made of a picture (a company seal, a logo).

The marks are drawn (standard ink annotations), not letters, so they look the
same in every reader whatever fonts it has. The date is a text (a standard free
text annotation). «Recibido», the stamps with words and the ones of a picture
are pictures (standard stamp annotations with an image, like one's
signature), so each one is a single piece that moves and resizes whole. Each
one is an order like any other drawing or text: moved, undone and saved in
the same way.

The pictures of the stamps are kept only on this computer, in the program's
own folder (``PICTURES_FOLDER``), never sent anywhere.
"""

from __future__ import annotations

import contextlib
import math
import os
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from app.core import disk, drawing, notes
from app.core.commands import Color
from app.core.i18n import tr

CHECK = "check"
CROSS = "cross"
DOT = "dot"
TODAY = "today"
RECEIVED = "received"
OWN = "own"  # a stamp with words of one's own
PICTURE = "picture"  # a stamp made of a picture: a company seal, a logo
MARKS = (CHECK, CROSS, DOT)

OWN_SETTING = "sellos/propios"
SIZE_SETTING = "sellos/tamano"
MARK_COLOR: Color = (0.1, 0.1, 0.1)
STAMP_COLOR: Color = (0.75, 0.1, 0.1)  # the red of a rubber stamp
RED, BLUE, GREEN, BLACK = "rojo", "azul", "verde", "negro"
COLORS: dict[str, Color] = {
    RED: STAMP_COLOR,
    BLUE: (0.1, 0.2, 0.65),
    GREEN: (0.05, 0.45, 0.2),
    BLACK: MARK_COLOR,
}
MOST_LINES = 4  # of the words of a stamp
DEFAULT_SIZE = 12.0  # points: about the size of a box of a form
SIZES = (9.0, 12.0, 16.0, 22.0)
MOST_OWN = 12

PICTURES_SETTING = "sellos/imagenes"  # [{"nombre": ..., "archivo": ...}]
PICTURES_FOLDER = "sellos"  # inside the program's data folder
MOST_PICTURES = 12
PICTURE_SIDE = 1200  # pixels: sharp when printed, small to keep
PICTURE_WIDTH = 110.0  # points (about 4 cm) at the normal size
RECEIVED_SETTING = "sellos/recibido"
_FILE = re.compile(r"[A-Za-z0-9_-]{1,64}\.png")  # never a path out of the folder


@dataclass(frozen=True)
class Stamp:
    kind: str
    words: str = ""  # for OWN, PICTURE (its name) and RECEIVED (as it is called)
    picture: bytes = b""  # for PICTURE: the PNG it puts
    color: str = RED  # for OWN: one of COLORS
    dated: bool = False  # for OWN: today's date goes under the words

    def text(self, today: date | None = None) -> str:
        """The words it puts ("" for a mark)."""
        if self.kind == TODAY:
            return (today or date.today()).strftime("%d/%m/%Y")
        if self.kind in (RECEIVED, OWN):
            return self.words
        return ""

    @property
    def name(self) -> str:
        """What it is called in a menu."""
        return " ".join(self.words.split())

    def to_setting(self) -> dict:
        return {"texto": self.words, "color": self.color, "fecha": self.dated}


def _circle(cx: float, cy: float, radius: float, steps: int = 24):
    return tuple(
        (
            cx + radius * math.cos(2 * math.pi * i / steps),
            cy + radius * math.sin(2 * math.pi * i / steps),
        )
        for i in range(steps + 1)
    )


def mark_order(kind: str, page: int, x: float, y: float, size: float = DEFAULT_SIZE):
    """The drawing of a mark centred at (x, y) of the page as shown, ``size``
    points high."""
    half = size / 2
    width = max(1.0, size * 0.14)
    if kind == CHECK:
        strokes = [
            (
                (x - half * 0.8, y),
                (x - half * 0.2, y + half * 0.7),
                (x + half * 0.9, y - half * 0.8),
            )
        ]
    elif kind == CROSS:
        reach = half * 0.75
        strokes = [
            ((x - reach, y - reach), (x + reach, y + reach)),
            ((x - reach, y + reach), (x + reach, y - reach)),
        ]
    elif kind == DOT:
        # A circle as wide as its radius covers it from the middle out: a full dot.
        radius = half * 0.55
        return drawing.new_ink(page, [_circle(x, y, radius / 2)], MARK_COLOR, radius)
    else:
        raise ValueError(kind)
    return drawing.new_ink(page, strokes, MARK_COLOR, width)


def own_stamp(words: str, color: str = RED, dated: bool = False) -> Stamp:
    """A stamp with words, its lines cleaned (no words: ``Stamp.words`` is "")."""
    lines = [" ".join(line.split())[:60] for line in words.splitlines()]
    kept = [line for line in lines if line][:MOST_LINES]
    return Stamp(OWN, "\n".join(kept), color=color if color in COLORS else RED, dated=dated)


def own_stamps(stored) -> list[Stamp]:
    """The stamps of one's own kept in the settings, cleaned. Until 1.4.0 each
    one was only its words."""
    found: list[Stamp] = []
    for item in stored if isinstance(stored, list) else ():
        if isinstance(item, str):
            stamp = own_stamp(item)
        elif isinstance(item, dict) and isinstance(item.get("texto"), str):
            stamp = own_stamp(item["texto"], item.get("color"), item.get("fecha") is True)
        else:
            continue
        if stamp.words and stamp not in found:
            found.append(stamp)
    return found[:MOST_OWN]


def own_picture(stamp: Stamp, today: date | None = None) -> tuple[bytes, str]:
    """The picture of a stamp with words, as a rubber stamp, and what it says."""
    lines = stamp.words.splitlines()
    if stamp.dated:
        lines.append((today or date.today()).strftime("%d/%m/%Y"))
    return received_picture(lines, 0, COLORS.get(stamp.color, STAMP_COLOR)), " ".join(lines)


def text_look(stamp: Stamp, size: float = DEFAULT_SIZE) -> dict:
    """How the words of a stamp are written: the date, like handwriting in black."""
    return {"font": notes.SANS, "size": size, "color": MARK_COLOR, "bold": False, "italic": False}


def stamp_width(text: str, size: float, bold: bool = False) -> float:
    """How wide the words of a stamp are on the page, in points (about: the
    letters of the PDF's own sans serif)."""
    import pymupdf

    return pymupdf.get_text_length(text, fontname="hebo" if bold else "helv", fontsize=size)


def scale(size: float) -> float:
    """How much bigger than at the normal size a stamp of ``size`` is."""
    return size / DEFAULT_SIZE


def quick_picture(stamp: Stamp, size: float = DEFAULT_SIZE) -> tuple[bytes, float]:
    """How a mark or the date will look, to show it under the mouse before
    the click: a picture and its width in points."""
    import pymupdf

    text = stamp.text()
    side = size * 1.6
    wide = stamp_width(text, size) if text else side
    with pymupdf.open() as doc:
        page = doc.new_page(width=wide, height=side)
        if text:
            page.insert_text((0, side / 2 + 0.35 * size), text, fontsize=size, color=MARK_COLOR)
        else:
            order = mark_order(stamp.kind, 0, side / 2, side / 2, size)
            for stroke in order.strokes:
                page.draw_polyline(stroke, color=MARK_COLOR, width=order.width, lineCap=1)
        zoom = pymupdf.Matrix(RECEIVED_ZOOM, RECEIVED_ZOOM)
        return page.get_pixmap(matrix=zoom, alpha=True).tobytes("png"), wide


# ---- stamps made of a picture: a company seal, a logo ---------------------------


def clean_picture(data: bytes, remove_background: bool = True) -> bytes:
    """A photo or a scan of a seal, or a logo, ready to keep: the paper
    see-through (a light colour of the seal or the logo is not paper), cut to
    what is printed. Raises ``my_signature.SignatureError``."""
    from app.core import my_signature

    return my_signature.clean(data, remove_background, colours=True, longest=PICTURE_SIDE)


def _safe_file(name: object) -> str | None:
    """A file name of a stamp as kept in the settings, or None if it is not
    one (it could point out of the folder)."""
    if not isinstance(name, str) or not _FILE.fullmatch(name):
        return None
    return name


def picture_stamps(stored) -> list[tuple[str, str]]:
    """The stamps of a picture kept in the settings, as (name, file), cleaned."""
    found: list[tuple[str, str]] = []
    for item in stored if isinstance(stored, list) else ():
        if not isinstance(item, dict):
            continue
        name = item.get("nombre")
        file = _safe_file(item.get("archivo"))
        if not isinstance(name, str) or not name.strip() or file is None:
            continue
        if all(file != kept for _name, kept in found):
            found.append((" ".join(name.split())[:60], file))
    return found[:MOST_PICTURES]


def _stored(stamps_list: list[tuple[str, str]]) -> list[dict]:
    return [{"nombre": name, "archivo": file} for name, file in stamps_list]


def load_picture(folder: Path, file: str) -> bytes | None:
    """The picture of a stamp, or None if it is not there."""
    safe = _safe_file(file)
    if safe is None:
        return None
    try:
        data = (folder / safe).read_bytes()
    except OSError:
        return None
    return data or None


def add_picture_stamp(folder: Path, stored, name: str, png: bytes) -> list[dict]:
    """Keep the picture of a new stamp (written whole or not at all) and
    return what the settings keep then. Raises OSError."""
    name = " ".join(name.split())[:60]
    if not name or not png:
        raise ValueError("a stamp needs a name and a picture")
    folder.mkdir(parents=True, exist_ok=True)
    file = f"sello-{uuid.uuid4().hex[:12]}.png"
    target = folder / file
    temporary = target.with_name(file + ".tmp")
    with open(temporary, "wb") as written:
        written.write(png)
        written.flush()
        disk.flush(written.fileno())
    os.replace(temporary, target)
    kept = picture_stamps(stored)
    return _stored([*kept, (name, file)][-MOST_PICTURES:])


def forget_picture_stamp(folder: Path, stored, file: str) -> list[dict]:
    """Take a stamp of a picture away (its picture too); documents already
    stamped do not change. Returns what the settings keep then."""
    kept = [(name, kept) for name, kept in picture_stamps(stored) if kept != file]
    safe = _safe_file(file)
    if safe is not None:
        with contextlib.suppress(OSError):
            (folder / safe).unlink()
    return _stored(kept)


# ---- «Recibido» with its date, time and entry number ----------------------------


@dataclass(frozen=True)
class Received:
    """How «Recibido» is put. Every field has a sensible default, so that
    nobody has to set anything."""

    numbered: bool = True  # an entry number, one more each time
    with_time: bool = True
    yearly: bool = True  # the numbers start again at 1 each year: "2026/0001"
    next_number: int = 1
    year: int = 0  # the year of the last number given (0: none yet)
    heading: str = ""  # a line over it, if wanted: the name of the company

    @classmethod
    def from_setting(cls, stored) -> Received:
        if not isinstance(stored, dict):
            return cls()

        def flag(key: str, default: bool) -> bool:
            value = stored.get(key)
            return value if isinstance(value, bool) else default

        def whole(key: str, default: int, lowest: int) -> int:
            value = stored.get(key)
            if isinstance(value, bool) or not isinstance(value, int):
                return default
            return max(lowest, min(value, 9_999_999))

        heading = stored.get("encabezado")
        return cls(
            flag("numerar", True),
            flag("hora", True),
            flag("cada_ano", True),
            whole("siguiente", 1, 1),
            whole("ano", 0, 0),
            " ".join(heading.split())[:60] if isinstance(heading, str) else "",
        )

    def to_setting(self) -> dict:
        return {
            "numerar": self.numbered,
            "hora": self.with_time,
            "cada_ano": self.yearly,
            "siguiente": self.next_number,
            "ano": self.year,
            "encabezado": self.heading,
        }

    def number_now(self, now: datetime) -> int:
        """The number the next entry gets (a new year starts again at 1)."""
        if self.yearly and self.year and self.year != now.year:
            return 1
        return self.next_number

    def entry_text(self, number: int, now: datetime) -> str:
        return f"{now.year}/{number:04d}" if self.yearly else f"{number:04d}"

    def given(self, now: datetime) -> Received:
        """The settings once the next number has been given."""
        from dataclasses import replace

        return replace(self, next_number=self.number_now(now) + 1, year=now.year)


def received_lines(received: Received, now: datetime, title: str = "RECIBIDO") -> list[str]:
    """What «Recibido» says, line by line (the number is the next one). The
    title is the first line, or the second with a heading."""
    lines = [received.heading] if received.heading else []
    lines.append(title)
    lines.append(
        now.strftime("%d/%m/%Y  %H:%M") if received.with_time else now.strftime("%d/%m/%Y")
    )
    if received.numbered:
        number = received.entry_text(received.number_now(now), now)
        lines.append(tr("N.º de entrada: {0}").format(number))
    return lines


RECEIVED_ZOOM = 8.0  # pixels for each point: sharp when printed


def received_picture(lines: list[str], title_at: int = 0, color: Color = STAMP_COLOR) -> bytes:
    """The picture of «Recibido», or of other words, as a rubber stamp, at the normal size: a
    frame with its lines centred in it (line ``title_at`` bigger and bold,
    the heading over it bold). The words are drawn with the PDF's own sans
    serif, so it looks the same everywhere. Its width in points is the
    width of the picture / ``RECEIVED_ZOOM``."""
    import pymupdf

    title_size, line_size, pad = 13.0, 9.5, 7.0
    looks = [
        (
            ("hebo", title_size)
            if index == title_at
            else ("hebo" if index < title_at else "helv", line_size)
        )
        for index in range(len(lines))
    ]
    widths = [
        pymupdf.get_text_length(line, fontname=font, fontsize=size)
        for line, (font, size) in zip(lines, looks, strict=True)
    ]
    heights = [size * 1.25 for _font, size in looks]
    width = max(widths, default=40.0) + 2 * pad + 6
    height = sum(heights) + 2 * pad
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    outer = pymupdf.Rect(1.2, 1.2, width - 1.2, height - 1.2)
    page.draw_rect(outer, color=color, width=1.8, radius=0.12)
    page.draw_rect(outer + (2.6, 2.6, -2.6, -2.6), color=color, width=0.6, radius=0.1)
    y = pad
    for line, (font, size), line_width, line_height in zip(
        lines, looks, widths, heights, strict=True
    ):
        y += line_height
        page.insert_text(
            ((width - line_width) / 2, y - 0.3 * size),
            line,
            fontname=font,
            fontsize=size,
            color=color,
        )
    pix = page.get_pixmap(matrix=pymupdf.Matrix(RECEIVED_ZOOM, RECEIVED_ZOOM), alpha=True)
    return pix.tobytes("png")
