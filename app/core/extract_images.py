"""«Sacar las imágenes»: the photos, logos and scans that a document carries,
each one in a file, with the quality they have inside.

A photo kept as JPEG comes out byte for byte as it is, never compressed
again. Everything else (and what other programs open badly: JPEG 2000, CMYK,
pictures with a transparent part) is written as PNG, which loses nothing.
Pictures come out the way they are seen on the page: one that lies on its
side inside the file is turned (a JPEG, with the note cameras use, EXIF, so
that its data are not touched).

A picture used on many pages (a logo) comes out once. The ones of a few
points (dots, thin lines) are left out. A scan cut in strips, as some
scanners do, is put together again.
"""

import contextlib
import hashlib
import struct
from dataclasses import dataclass
from pathlib import Path

from app.core.combine import Source, _open, free_name, safe_name
from app.core.export import ExportError, Progress, _check, _replace
from app.core.i18n import tr

SMALLEST = 16  # points (pixels) of a side: less is a dot or a line, not a picture
STRIPS = 3  # so many pieces one under another, at least, to be a scan in strips
STRIP_SHAPE = 3  # each one, at least so many times wider than high


class NoPictures(ExportError):
    """The pages have no pictures."""

    def __init__(self) -> None:
        super().__init__("no pictures")


@dataclass(frozen=True)
class Picture:
    data: bytes
    kind: str  # "png" or "jpg"


# ---- which way up ------------------------------------------------------------

# How a picture lies, by the numbers of EXIF: where its rows and columns go
# on the page. (across?, right to left?, bottom to top?)
_WAYS = {
    1: (False, False, False),
    2: (False, True, False),
    3: (False, True, True),
    4: (False, False, True),
    5: (True, False, False),
    6: (True, True, False),
    7: (True, True, True),
    8: (True, False, True),
}
_NUMBER = {way: number for number, way in _WAYS.items()}


def orientation_of(matrix) -> int:
    """How a picture drawn with ``matrix`` (y down) lies, as an EXIF number."""
    a, b, c, d = tuple(matrix)[:4]
    if abs(a) + abs(d) >= abs(b) + abs(c):
        return _NUMBER[(False, a < 0, d < 0)]
    return _NUMBER[(True, c < 0, b < 0)]


def _turned(pix, orientation: int):
    """The points of ``pix`` moved so that it is seen upright."""
    import pymupdf

    across, mirrored, upside_down = _WAYS[orientation]
    if orientation == 1:
        return pix
    width, height, n, stride = pix.width, pix.height, pix.n, pix.stride
    points = pix.samples
    rows, columns = (width, height) if across else (height, width)
    result = bytearray(rows * columns * n)
    for row in range(rows):
        source = rows - 1 - row if upside_down else row
        for part in range(n):  # one colour (or the transparency) at a time
            if across:
                line = points[source * n + part :: stride][:height]
            else:
                line = points[source * stride + part : source * stride + width * n : n]
            start = row * columns * n + part
            result[start : (row + 1) * columns * n : n] = line[::-1] if mirrored else line
    return pymupdf.Pixmap(pix.colorspace, columns, rows, bytes(result), pix.alpha)


def _exif_place(data: bytes) -> tuple[int, int, int]:
    """Where the EXIF note of a JPEG begins and ends, and the way it says to
    turn it (0, 0, 1 if it has none)."""
    at = 2
    while at + 4 <= len(data) and data[at] == 0xFF and data[at + 1] not in (0xDA, 0xD9):
        size = struct.unpack(">H", data[at + 2 : at + 4])[0]
        end = at + 2 + size
        if data[at + 1] == 0xE1 and data[at + 4 : at + 10] == b"Exif\0\0":
            orientation = 1
            with contextlib.suppress(struct.error, IndexError):
                tiff = data[at + 10 : end]
                order = "<" if tiff[:2] == b"II" else ">"
                table = struct.unpack(order + "I", tiff[4:8])[0]
                count = struct.unpack(order + "H", tiff[table : table + 2])[0]
                for index in range(count):
                    entry = tiff[table + 2 + index * 12 :][:12]
                    if struct.unpack(order + "H", entry[:2])[0] == 0x0112:
                        orientation = struct.unpack(order + "H", entry[8:10])[0]
            return at, end, orientation if orientation in _WAYS else 1
        at = end
    return 0, 0, 1


def jpeg_the_right_way(data: bytes, orientation: int) -> bytes:
    """The same JPEG, saying how it has to be turned to be seen upright. A
    PDF does not look at that note, so the one it had may be wrong now."""
    start, end, said = _exif_place(data)
    if said == orientation:
        return data
    if end:
        data = data[:start] + data[end:]
    if orientation == 1:
        return data
    entry = struct.pack(">HHIHH", 0x0112, 3, 1, orientation, 0)
    note = b"Exif\0\0MM\0*\0\0\0\x08" + struct.pack(">H", 1) + entry + b"\0\0\0\0"
    return data[:2] + b"\xff\xe1" + struct.pack(">H", len(note) + 2) + note + data[2:]


# ---- one picture ---------------------------------------------------------------


def _plain_jpeg(doc, xref: int, info: dict) -> bool:
    """A JPEG that any program shows as the PDF does."""
    return (
        info.get("ext") in ("jpeg", "jpg")
        and info.get("colorspace") in (1, 3)
        and not info.get("smask")
        and all(doc.xref_get_key(xref, key)[0] == "null" for key in ("Mask", "Decode"))
    )


def _pixmap(doc, xref: int, info: dict | None = None):
    """The points of a picture, with its transparent part, in grey or RGB."""
    import pymupdf

    pix = pymupdf.Pixmap(doc, xref)
    if doc.xref_get_key(xref, "ImageMask") == ("bool", "true"):
        # A drawing of one colour painted through a mask: black on white.
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pix.width, pix.height, pix.samples, False)
        pix.invert_irect()
        return pix
    smask = (info or {}).get("smask")
    if smask:
        with contextlib.suppress(Exception):  # a mask that does not fit: without it
            mask = pymupdf.Pixmap(doc, smask)
            if (mask.width, mask.height) != (pix.width, pix.height):
                mask = pymupdf.Pixmap(mask, pix.width, pix.height, None)
            pix = pymupdf.Pixmap(pix, mask)
    if pix.colorspace is None or pix.colorspace.n not in (1, 3):
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    return pix


def picture_of(doc, xref: int, orientation: int = 1) -> Picture | None:
    """The picture ``xref`` as a file, with all its quality."""
    info = doc.extract_image(xref)
    if not info:
        return None
    if _plain_jpeg(doc, xref, info):
        return Picture(jpeg_the_right_way(info["image"], orientation), "jpg")
    return Picture(_turned(_pixmap(doc, xref, info), orientation).tobytes("png"), "png")


def _drawn(page) -> list[tuple]:
    """(box, size in points, xref, orientation) of the pictures of a page, as seen."""
    import pymupdf

    turn = page.rotation_matrix
    found = []
    for info in page.get_image_info(xrefs=True):
        box = (pymupdf.Rect(info["bbox"]) * turn).normalize()
        matrix = pymupdf.Matrix(*info["transform"]) * turn
        size = (info["width"], info["height"])
        found.append((box, size, info["xref"], orientation_of(matrix)))
    return found


def picture_at(doc, number: int, xref: int, box) -> Picture | None:
    """The picture ``xref`` as it is seen in ``box`` of a page."""
    import pymupdf

    same = [
        (abs((pymupdf.Rect(box) & seen).get_area() - seen.get_area()), way)
        for seen, _size, other, way in _drawn(doc[number])
        if other == xref
    ]
    return picture_of(doc, xref, min(same)[1] if same else 1)


def _strips(drawn: list[tuple]) -> list[list[tuple]]:
    """The pictures of a page, the pieces of one cut in strips together."""
    groups: list[list[tuple]] = []
    for item in drawn:
        box, size, xref, way = item
        if groups and xref and way == 1:
            last_box, last_size, last_xref, last_way = groups[-1][-1]
            if (
                last_xref
                and last_way == 1
                and size[0] == last_size[0]
                and abs(box.x0 - last_box.x0) < 0.5
                and abs(box.x1 - last_box.x1) < 0.5
                and abs(box.y0 - last_box.y1) < 0.5
                and size[1] * STRIP_SHAPE <= size[0]
                and last_size[1] * STRIP_SHAPE <= last_size[0]
            ):
                groups[-1].append(item)
                continue
        groups.append([item])
    result = []
    for group in groups:
        result.extend([group] if len(group) >= STRIPS else [[item] for item in group])
    return result


def _joined(doc, group: list[tuple]) -> Picture:
    import pymupdf

    parts = [_pixmap(doc, item[2], doc.extract_image(item[2])) for item in group]
    colour = pymupdf.csRGB if any(p.colorspace.n == 3 for p in parts) else pymupdf.csGRAY
    parts = [
        pymupdf.Pixmap(colour, pymupdf.Pixmap(part, 0) if part.alpha else part) for part in parts
    ]
    data = b"".join(part.samples for part in parts)
    height = sum(part.height for part in parts)
    whole = pymupdf.Pixmap(colour, parts[0].width, height, data, False)
    return Picture(whole.tobytes("png"), "png")


def _written_in_the_page(page) -> list[Picture]:
    """The pictures written inside the content itself, not apart."""
    import pymupdf

    apart = {info["number"] for info in page.get_image_info(xrefs=True) if info["xref"]}
    found = []
    for block in page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
        if block["type"] != 1 or block["number"] in apart:
            continue
        if min(block["width"], block["height"]) < SMALLEST:
            continue
        with contextlib.suppress(Exception):
            pix = pymupdf.Pixmap(block["image"])
            if pix.colorspace is None or pix.colorspace.n not in (1, 3):
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            way = orientation_of(pymupdf.Matrix(*block["transform"]) * page.rotation_matrix)
            found.append(Picture(_turned(pix, way).tobytes("png"), "png"))
    return found


def pictures_of(doc, number: int, seen: set) -> list[Picture]:
    """The pictures of a page that are not in ``seen`` (which gets them)."""
    page = doc[number]
    drawn = _drawn(page)
    found = []
    for group in _strips([item for item in drawn if item[2]]):
        _box, size, xref, way = group[0]
        if len(group) == 1 and min(size) < SMALLEST:
            continue
        if (xref, way) in seen:
            continue
        seen.add((xref, way))
        with contextlib.suppress(Exception):  # a damaged picture: the others go on
            picture = _joined(doc, group) if len(group) > 1 else picture_of(doc, xref, way)
            if picture is not None:
                found.append(picture)
    if any(not item[2] for item in drawn):
        found.extend(_written_in_the_page(page))
    fresh = []
    for picture in found:  # the same one kept twice in the document
        mark = hashlib.sha256(picture.data).digest()
        if mark not in seen:
            seen.add(mark)
            fresh.append(picture)
    return fresh


# ---- all of them -----------------------------------------------------------------


def extract_images(
    source: Source,
    pages: list[int],
    folder: Path,
    progress: Progress | None = None,
    stem: str | None = None,
) -> list[Path]:
    """Every picture of ``pages`` into ``folder`` (which is made if needed),
    as «name - página 03 - imagen 1.jpg». Raises NoPictures, ExportError or
    CombineError."""
    folder = Path(folder)
    stem = safe_name(stem if stem is not None else source.path.stem) or tr("documento")
    written: list[Path] = []
    seen: set = set()
    with _open(source) as doc:
        figures = len(str(doc.page_count))
        for done, number in enumerate(pages):
            _check(progress, done, len(pages))
            for index, picture in enumerate(pictures_of(doc, number, seen), start=1):
                name = tr("{0} - página {1} - imagen {2}").format(
                    stem, str(number + 1).zfill(figures), index
                )
                target = free_name(folder / f"{name}.{picture.kind}")
                temporary = target.with_name(f".{target.name}.tmp")
                try:
                    folder.mkdir(parents=True, exist_ok=True)
                    temporary.write_bytes(picture.data)
                except OSError as error:
                    temporary.unlink(missing_ok=True)
                    raise ExportError(f"{target.name} cannot be written: {error}") from error
                _replace(temporary, target)
                written.append(target)
    if not written:
        raise NoPictures
    if progress is not None:
        progress(len(pages), len(pages))
    return written
