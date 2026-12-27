"""Changes the text of a scanned page in its own picture.

The change is worked out by «Editar texto» on the sheet of real text that
``app.core.scan_read`` makes of the page. Here it goes to the picture:

- the words that stay the same but go to another place are cut out of the
  picture and put there, with their own ink;
- the words that are new are drawn with the font that looks most like the
  one of the page, as dark, as thick and as blurred as the words around;
- where a word was, the paper around it is put.

So the page is still the scan it was, and nothing of the old text is left
under the new one. The invisible words of the page, which are what is
searched and copied, are written again to say the same as the picture.

The picture is one image when it can be (the usual scan). A page made of
several (strips, or the letters apart from the paper) is first made one.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from dataclasses import dataclass, field, replace
from statistics import median

from app.core import page_flow, pdf_content, scan_read, text_edit, text_layer
from app.core.commands import CommandError
from app.core.scan_read import Box, Scan, ScanWord

CLEAN = 0.05  # paper this near the usual shade is clean paper
EDGE = 2  # dots around a word that are its blurred edge
JPEG_QUALITY = 93
MAX_FLAT_DPI = 300
REFERENCES = 10  # words looked at to draw the new ones alike
IMAGE_NAME = "LPdfScan"


# ---- the image ------------------------------------------------------------------


@dataclass
class _Image:
    """The picture of the page, shade by shade, ready to be written on."""

    planes: list[bytearray]  # one (grey) or three (red, green, blue)
    width: int
    height: int
    to_dots: object  # from the page as shown, in points, to its dots
    kind: str  # "jpeg", "bits" (black and white only) or "flat"
    colorspace: str
    name: str = ""  # how the page calls it ("": the page was made of several)
    xref: int = 0

    def bounds(self, box, more: int = 0) -> tuple[int, int, int, int]:
        x0, y0, x1, y1 = box
        return (
            max(0, math.floor(x0) - more),
            max(0, math.floor(y0) - more),
            min(self.width, math.ceil(x1) + more),
            min(self.height, math.ceil(y1) + more),
        )


def _single(doc, page) -> _Image | None:
    """The only image of the page, if it can be written on as it is."""
    import pymupdf

    infos = page.get_image_info(xrefs=True)
    items = [item for item in page.get_images(full=True)]
    if len(infos) != 1 or len(items) != 1:
        return None
    info, item = infos[0], items[0]
    xref = item[0]
    if info["xref"] != xref or item[1] or item[-1] != 0:  # with a mask, or inside a form
        return None
    for key in ("ImageMask", "Decode", "Mask", "SMask"):
        if doc.xref_get_key(xref, key)[0] not in ("null",):
            value = doc.xref_get_key(xref, key)[1]
            if not (key == "ImageMask" and value == "false"):
                return None
    space = doc.xref_get_key(xref, "ColorSpace")[1]
    if space.endswith(" 0 R"):
        try:
            space = doc.xref_object(int(space.split()[0]), compressed=True)
        except (ValueError, RuntimeError):
            return None
    if "Indexed" in space or "Separation" in space or "DeviceN" in space or "Lab" in space:
        return None
    try:
        pixmap = pymupdf.Pixmap(doc, xref)
    except Exception:
        return None
    if pixmap.alpha or pixmap.n not in (1, 3):
        return None
    transform = pymupdf.Matrix(info["transform"])
    to_page = (
        pymupdf.Matrix(1 / pixmap.width, 0, 0, 1 / pixmap.height, 0, 0)
        * transform
        * page.rotation_matrix
    )
    if abs(to_page.a * to_page.d - to_page.b * to_page.c) < 1e-9:
        return None
    filters = doc.xref_get_key(xref, "Filter")[1]
    kind = "jpeg" if "DCT" in filters or "JPX" in filters else "flat"
    if doc.xref_get_key(xref, "BitsPerComponent")[1] == "1":
        kind = "bits"
    kept = doc.xref_get_key(xref, "ColorSpace")
    usual = "/DeviceGray" if pixmap.n == 1 else "/DeviceRGB"
    return _Image(
        _planes(pixmap),
        pixmap.width,
        pixmap.height,
        ~to_page,
        kind,
        kept[1] if kept[0] in ("xref", "array", "name") and "JPX" not in filters else usual,
        item[7],
        xref,
    )


def _planes(pixmap) -> list[bytearray]:
    samples, n = pixmap.samples, pixmap.n
    if pixmap.stride != pixmap.width * n:
        rows = range(0, pixmap.stride * pixmap.height, pixmap.stride)
        samples = b"".join(samples[start : start + pixmap.width * n] for start in rows)
    return [bytearray(samples[part::n]) for part in range(n)]


def _whole(doc, page) -> _Image:
    """The page drawn as one image, without its text (which stays as text)."""
    import pymupdf

    from app.core import ocr
    from app.core.pptx_export import _bare

    alone = _bare(doc, page.number)
    try:
        there = alone[0]
        turn = page.rotation
        there.set_rotation(0)
        depths = [info.get("bpc", 8) for info in page.get_image_info()]
        inks = [info.get("colorspace") or 1 for info in page.get_image_info()]
        dpi = min(MAX_FLAT_DPI, max(200, ocr.best_dpi(page)))
        space = pymupdf.csRGB if any(ink > 1 for ink in inks) else pymupdf.csGRAY
        pixmap = there.get_pixmap(dpi=dpi, colorspace=space, alpha=False)
        box = there.rect
    finally:
        alone.close()
    del turn
    to_page = pymupdf.Matrix(box.width / pixmap.width, 0, 0, box.height / pixmap.height, 0, 0)
    shown = to_page * page.rotation_matrix
    kind = "bits" if depths and all(depth == 1 for depth in depths) else "jpeg"
    colorspace = "/DeviceGray" if pixmap.n == 1 else "/DeviceRGB"
    return _Image(_planes(pixmap), pixmap.width, pixmap.height, ~shown, kind, colorspace)


def _room_for_colours(image: _Image, colours: set[tuple[float, float, float]]) -> None:
    """A picture in greys, or in black and white, cannot hold a red word: it
    is made one that can."""
    if len(image.planes) == 3:
        return
    if any(max(one) - min(one) > 0.06 for one in colours):
        image.planes = [image.planes[0], bytearray(image.planes[0]), bytearray(image.planes[0])]
        image.colorspace = "/DeviceRGB"
        image.kind = "flat" if image.kind == "bits" else image.kind
    elif image.kind == "bits" and any(0.25 < one[0] < 0.75 for one in colours):
        image.colorspace, image.kind = "/DeviceGray", "flat"


def _store(doc, page, image: _Image) -> None:
    """Put the image, changed, where the old one was."""
    import pymupdf

    n = len(image.planes)
    if image.kind == "bits":
        table = bytes(1 if shade >= 128 else 0 for shade in range(256))
        padding = -image.width % 8
        rows = []
        for y in range(image.height):
            start = y * image.width
            row = image.planes[0][start : start + image.width].translate(table)
            digits = row.translate(_DIGITS) + b"0" * padding
            rows.append(int(digits, 2).to_bytes(len(digits) // 8, "big"))
        data, depth, packed, space = b"".join(rows), 1, True, "/DeviceGray"
    else:
        if n == 1:
            samples = bytes(image.planes[0])
        else:
            samples = bytearray(image.width * image.height * n)
            for part, plane in enumerate(image.planes):
                samples[part::n] = plane
            samples = bytes(samples)
        depth, packed, space, data = 8, True, image.colorspace, samples
        if image.kind == "jpeg":
            colors = pymupdf.csGRAY if n == 1 else pymupdf.csRGB
            pixmap = pymupdf.Pixmap(colors, image.width, image.height, samples, False)
            data, packed = pixmap.tobytes("jpeg", jpg_quality=JPEG_QUALITY), False
    xref = doc.get_new_xref()
    doc.update_object(
        xref,
        f"<</Type/XObject/Subtype/Image/Width {image.width}/Height {image.height}"
        f"/ColorSpace {space}/BitsPerComponent {depth}>>",
    )
    doc.update_stream(xref, data, compress=packed)
    if not packed:
        doc.xref_set_key(xref, "Filter", "/DCTDecode")
    if image.name:
        _put_resource(doc, page, image.name, xref)
        return
    # The page made of several: the new image under the letters it has.
    letters = _seen_letters(page)
    text = _only_text(doc, page) if letters else b""
    _own_resources(doc, page)
    # (What the old content used would stay in the file, with the old text.)
    doc.xref_set_key(page.xref, "Resources/XObject", "null")
    name = IMAGE_NAME
    _put_resource(doc, page, name, xref)
    unit = pymupdf.Matrix(image.width, 0, 0, -image.height, 0, image.height)
    place = unit * ~image.to_dots * page.derotation_matrix * ~page.transformation_matrix
    matrix = " ".join(pdf_content.number(value) for value in place)
    content = f"q {matrix} cm /{name} Do Q\n".encode() + text
    stream = doc.get_new_xref()
    doc.update_object(stream, "<<>>")
    doc.update_stream(stream, content)
    doc.xref_set_key(page.xref, "Contents", f"{stream} 0 R")
    if _seen_letters(doc[page.number]) != letters:
        raise CommandError(f"{text_edit.CROWDED}: there is text inside what is drawn")


def _seen_letters(page) -> int:
    return sum(
        len(span["chars"])
        for span in text_edit._own_trace(page)
        if span["type"] != text_layer.INVISIBLE
    )


_DIGITS = bytes(48 + (value & 1) for value in range(256))


def _only_text(doc, page) -> bytes:
    """The content of the page without what is not a letter that is seen."""
    data = page.read_contents()
    try:
        things = page_flow.drawn(data, page_flow.object_boxes(doc, page))
        gone = [one for one in things if one.kind in (page_flow.PATH, page_flow.OBJECT)]
        return b"q\n" + page_flow.rewritten(data, [], gone) + b"\nQ\n"
    except pdf_content.ContentError as error:
        raise CommandError(f"{text_edit.CROWDED}: {error}") from error


def _own_resources(doc, page) -> None:
    """The page with its resources written on it, if it takes them from others."""
    if doc.xref_get_key(page.xref, "Resources")[0] == "null":
        doc.xref_set_key(page.xref, "Resources", text_layer._inherited_resources(doc, page.xref))


def _put_resource(doc, page, name: str, xref: int) -> None:
    """``/name`` of this page, and only of this one, is that image: other
    pages may share its resources."""
    _own_resources(doc, page)
    kind, value = doc.xref_get_key(page.xref, "Resources")
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
        doc.xref_set_key(page.xref, "Resources", value)
    kind, value = doc.xref_get_key(page.xref, "Resources/XObject")
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
        doc.xref_set_key(page.xref, "Resources/XObject", value)
    doc.xref_set_key(page.xref, f"Resources/XObject/{name}", f"{xref} 0 R")


# ---- writing on it -----------------------------------------------------------------


class _Hand:
    """Takes ink off the picture and puts it on."""

    def __init__(self, image: _Image, to_dots) -> None:
        self.image = image
        self.to_dots = to_dots  # from the straightened page to the dots
        self.before = [bytes(plane) for plane in image.planes]
        self.chance = random.Random(7)  # (the same change gives the same page)

    def dots(self, box: Box, more: int = 0) -> tuple[int, int, int, int]:
        """The dots under a box of the straightened page."""
        import pymupdf

        return self.image.bounds(tuple(pymupdf.Rect(box) * self.to_dots), more)

    def paper(self, place, part: int) -> int:
        """The usual shade of the paper around a place."""
        x0, y0, x1, y1 = self.image.bounds(place, 6)
        plane, width = self.before[part], self.image.width
        shades: Counter = Counter()
        for y in range(y0, y1, max(1, (y1 - y0) // 40)):
            shades.update(plane[y * width + x0 : y * width + x1])
        if not shades:
            return 255
        # Noise spreads it: the middle of the most repeated shades.
        near = Counter()
        for shade, count in shades.items():
            for other in range(shade - 3, shade + 4):
                near[other] += count
        return min(255, max(0, max(near, key=near.__getitem__)))

    def erase(self, place) -> None:
        """Paper where the ink was, taken from around it."""
        x0, y0, x1, y1 = place
        if x1 <= x0 or y1 <= y0:
            return
        width = self.image.width
        papers = [self.paper(place, part) for part in range(len(self.image.planes))]
        ranges = [(paper * (1 - CLEAN) - 1.5, paper * (1 + CLEAN) + 1.5) for paper in papers]
        ax0, ay0, ax1, ay1 = self.image.bounds(place, 8)
        clean = []
        for y in range(ay0, ay1, max(1, (ay1 - ay0) // 60)):
            for x in range(ax0, ax1, max(1, (ax1 - ax0) // 80)):
                at = y * width + x
                if all(
                    low <= plane[at] <= high
                    for plane, (low, high) in zip(self.before, ranges, strict=True)
                ):
                    clean.append(at)
        choice = self.chance.choice
        tables = [
            bytes(0 if low <= shade <= high else 1 for shade in range(256)) for low, high in ranges
        ]
        for y in range(y0, y1):
            start = y * width
            marks = [
                bytes(plane[start + x0 : start + x1]).translate(table)
                for plane, table in zip(self.image.planes, tables, strict=True)
            ]
            dirty: set[int] = set()
            for mark in marks:
                at = mark.find(1)
                while at >= 0:
                    dirty.add(at)
                    at = mark.find(1, at + 1)
            for at in dirty:
                for near in (at - 1, at, at + 1):  # the pale edge of the ink too
                    if not 0 <= near < x1 - x0:
                        continue
                    source = choice(clean) if clean else -1
                    for part, plane in enumerate(self.image.planes):
                        shade = self.before[part][source] if clean else papers[part]
                        plane[start + x0 + near] = shade

    def carry(self, place, right: int, down: int) -> None:
        """The ink that was in ``place``, put so many dots away."""
        x0, y0, x1, y1 = place
        width, height = self.image.width, self.image.height
        x0, x1 = max(x0, -right), min(x1, width - right)
        y0, y1 = max(y0, -down), min(y1, height - down)
        if x1 <= x0 or y1 <= y0:
            return
        for part, plane in enumerate(self.image.planes):
            before = self.before[part]
            paper = self.paper(place, part)
            light = paper >= 110
            if light:  # dark ink: what is not ink lets see what is under it
                cut = paper * (1 - CLEAN) - 1.5
                table = bytes(shade if shade < cut else 255 for shade in range(256))
                put, nothing = min, 255
            else:
                cut = paper * (1 + CLEAN) + 1.5
                table = bytes(shade if shade > cut else 0 for shade in range(256))
                put, nothing = max, 0
            blank = bytes([nothing]) * (x1 - x0)
            for y in range(y0, y1):
                row = before[y * width + x0 : y * width + x1].translate(table)
                if row == blank:
                    continue
                start = (y + down) * width + x0 + right
                plane[start : start + x1 - x0] = bytes(
                    map(put, row, plane[start : start + x1 - x0])
                )

    def way(self, dx: float, dy: float) -> tuple[int, int]:
        """A distance on the straightened page, in dots."""
        matrix = self.to_dots
        return round(dx * matrix.a + dy * matrix.c), round(dx * matrix.b + dy * matrix.d)


@dataclass
class _Touch:
    """How the ink of the page is: how much it is blurred and how thick."""

    blur: int = 1
    gain: float = 1.0


def _seen(page, hand: _Hand, box: Box):
    """Part of the sheet drawn in the dots of the picture: where it starts,
    how wide it is, and its ink (each shade by its cover, and the cover)."""
    import pymupdf

    many = len(hand.image.planes)
    pixmap = page.get_pixmap(
        matrix=hand.to_dots,
        clip=pymupdf.Rect(box),
        colorspace=pymupdf.csGRAY if many == 1 else pymupdf.csRGB,
        alpha=True,
        annots=False,
    )
    planes = _planes(pixmap)
    return (pixmap.x, pixmap.y, pixmap.width, pixmap.height), planes


def _blurred(plane, width: int, height: int, times: int):
    values = list(plane)
    for _ in range(times):
        across = values[:]
        for y in range(height):
            start = y * width
            row = values[start : start + width]
            if any(row):
                for x in range(width):
                    left = row[x - 1] if x else 0
                    right = row[x + 1] if x + 1 < width else 0
                    across[start + x] = (left + 2 * row[x] + right) / 4
        values = across[:]
        for y in range(height):
            start = y * width
            above = across[start - width : start] if y else [0] * width
            below = across[start + width : start + 2 * width] if y + 1 < height else [0] * width
            here = across[start : start + width]
            if any(above) or any(here) or any(below):
                values[start : start + width] = [
                    (a + 2 * b + c) / 4 for a, b, c in zip(above, here, below, strict=True)
                ]
    return values


def _touch_of(scan: Scan, sheet, hand: _Hand, words: list[int]) -> _Touch:
    """How the words of the page are, against the same ones just drawn."""
    if hand.image.kind == "bits":
        return _Touch(1, 1.0)
    chosen = [at for at in words if len(scan.words[at].text) >= 3]
    chosen = sorted(chosen, key=lambda at: -len(scan.words[at].text))[:REFERENCES]
    page = sheet[0]
    width = hand.image.width
    seen_edges, seen_mass = [], []
    drawn: dict[int, list[tuple[float, list]]] = {0: [], 1: [], 2: [], 3: []}
    for at in chosen:
        word = scan.words[at]
        x0, y0, x1, y1 = word.ink
        box = (x0 - 1, y0 - 1, x1 + 1, y1 + 1)
        (px, py, wide, tall), planes = _seen(page, hand, box)
        if px < 0 or py < 0 or px + wide > width or py + tall > hand.image.height:
            continue
        paper = hand.paper((px, py, px + wide, py + tall), 0)
        ink = word.color[0] * 255
        if abs(paper - ink) < 40:
            continue
        real = []
        for y in range(py, py + tall):
            for shade in hand.before[0][y * width + px : y * width + px + wide]:
                cover = min(max((paper - shade) / (paper - ink), 0.0), 1.0)
                real.append(cover if cover > 0.08 else 0.0)
        mass = sum(real)
        if mass < 5:
            continue
        seen_mass.append(mass)
        seen_edges.append(sum(4 * one * (1 - one) for one in real) / mass)
        cover = [value / 255 for value in planes[-1]]
        for times, found in drawn.items():
            soft = _blurred(cover, wide, tall, times)
            total = sum(soft) or 1.0
            found.append((sum(4 * one * (1 - one) for one in soft) / total, soft))
    if not seen_mass:
        return _Touch()
    edges = median(seen_edges)
    blur = min(drawn, key=lambda times: abs(median(one[0] for one in drawn[times]) - edges))
    gains = []
    for mass, (_edges, soft) in zip(seen_mass, drawn[blur], strict=True):
        inked = [one for one in soft if one > 0.01]
        # As thick as the ones of the page (what is all ink cannot be more).
        gains.append(
            next(
                (
                    much / 20
                    for much in range(14, 44)
                    if sum(min(1.0, one * much / 20) for one in inked) >= mass
                ),
                2.2,
            )
        )
    return _Touch(blur, median(gains))


def _draw(page, hand: _Hand, box: Box, touch: _Touch) -> None:
    """Put on the picture what the sheet has in ``box``."""
    (px, py, wide, tall), planes = _seen(page, hand, box)
    if wide <= 0 or tall <= 0:
        return
    blur = 0 if hand.image.kind == "bits" else touch.blur
    soft = [_blurred(plane, wide, tall, blur) for plane in planes]
    cover = soft[-1]
    width, height = hand.image.width, hand.image.height
    bits = hand.image.kind == "bits"
    gain = touch.gain
    for y in range(max(0, -py), min(tall, height - py)):
        for x in range(max(0, -px), min(wide, width - px)):
            much = cover[y * wide + x]
            if much < 3:
                continue
            much = much / 255
            more = min(1.0, much * gain)
            if bits:
                more = 1.0 if much >= 0.5 else 0.0
            at = (py + y) * width + px + x
            for part, plane in enumerate(hand.image.planes):
                ink = soft[part][y * wide + x] / (much * 255) * 255
                plane[at] = min(255, max(0, round(plane[at] * (1 - more) + ink * more)))


# ---- the change --------------------------------------------------------------------


@dataclass
class _Outcome:
    """What a change on the sheet asks of the picture."""

    off: list[Box] = field(default_factory=list)  # ink that goes from there
    carried: list[tuple[Box, float, float]] = field(default_factory=list)
    drawn: list[Box] = field(default_factory=list)  # to draw as the sheet has it
    # The words of the page after it: the old ones that go on, in their place.
    words: dict[int, ScanWord] = field(default_factory=dict)
    lost: set[int] = field(default_factory=set)
    taller: list[tuple[Box, float]] = field(default_factory=list)  # lines made longer
    things: list[tuple[Box, float]] = field(default_factory=list)  # moved, and how far down


def _word_box(word: ScanWord) -> Box:
    x0, y0, x1, y1 = word.ink
    return (x0 - 0.35, y0 - 0.35, x1 + 0.35, y1 + 0.35)


def _outcome(scan: Scan, change, sheet) -> _Outcome:
    """Compare the sheet before and after a change (``paragraphs._Change``)."""
    glyphs = [glyph for glyph in change.read.glyphs if glyph.letter]
    if len(glyphs) != len(scan.glyphs):
        raise CommandError(f"{text_edit.CROWDED}: the sheet does not say what the page does")
    word_of = {id(glyph): at for glyph, at in zip(glyphs, scan.glyphs, strict=True)}
    letters_of: Counter = Counter(scan.glyphs)
    out = _Outcome()
    # What lies under it moves as it is.
    for things, down in change.moves:
        for kind, box, what in things:
            if kind == "line":
                for letter in (*what.marker, *what.letters):
                    at = word_of[id(letter.glyph)]
                    if at not in out.words:
                        word = scan.words[at]
                        out.words[at] = _moved(word, 0.0, down)
                        out.off.append(_word_box(word))
                        out.carried.append((_word_box(word), 0.0, down))
                out.things.append((box, down))
            elif kind == "drawing":
                out.off.append(box)
                out.carried.append((box, 0.0, down))
                out.things.append((box, down))
    for thing, more in change.stretched:
        x0, y0, x1, y1 = box = change._seen(thing.box)
        lines = [rule for rule in scan.rules if _same(rule, box)]
        if lines:
            out.taller.append((lines[0], more))
            continue
        piece = (x0, max(y0, y1 - more - 1.5), x1, y1)
        times = math.ceil(more / max(piece[3] - piece[1] - 1.0, 1.0))
        for number in range(1, times + 1):
            step = min(more, number * (piece[3] - piece[1] - 1.0))
            out.carried.append((piece, 0.0, step))
    # The letters of the paragraph: where each one is now.
    places: dict[int, list[tuple[float, float]]] = {}
    new: list[tuple[float, float, float, float]] = []  # x, end, baseline, size
    ends = {
        (round(glyph.x, 1), round(glyph.y, 1)): glyph.box[2]
        for glyph in text_edit._read_trace(sheet[0])[1]
        if glyph.letter.strip()
    }

    def end_of(x: float, y: float, size: float) -> float:
        for dx in (0, -0.1, 0.1):
            for dy in (0, -0.1, 0.1):
                end = ends.get((round(x + dx, 1), round(y + dy, 1)))
                if end is not None:
                    return end
        return x + 0.6 * size

    for y, row in getattr(change, "rows", None) or ():
        for glyph, x, style in row:
            if not glyph.letter.strip():
                continue
            at = word_of.get(id(glyph))
            if at is not None and style == glyph.style:
                places.setdefault(at, []).append((x - glyph.x, y - glyph.y, x, y, style[5]))
            else:
                new.append((x, end_of(x, y, style[5]), y, style[5]))
    out_of_place = {
        word_of[id(glyph)]
        for number, line in enumerate(change.paragraph.lines)
        for letter in change._leaving(number, line)
        for glyph in letter.all()
    }
    out_of_place |= {
        word_of[id(letter.glyph)] for line, _text in change.counted for letter in line.marker
    }
    kept: dict[int, tuple[float, float]] = {}
    for at in out_of_place:
        there = places.get(at, [])
        if len(there) >= letters_of[at]:
            right = [one[0] for one in there]
            down = [one[1] for one in there]
            if max(right) - min(right) < 0.35 and max(down) - min(down) < 0.35:
                kept[at] = (median(right), median(down))
    for at, there in places.items():
        if at not in kept:
            new += [(x, end_of(x, y, size), y, size) for _dx, _dy, x, y, size in there]
    # A word written half with the old ink and half with the new would show.
    changed = True
    while changed:
        changed = False
        for at, (dx, dy) in list(kept.items()):
            word = scan.words[at]
            start, end, base = word.x + dx, word.x + word.width + dx, word.base + dy
            for x, x1, y, size in new:
                near = -0.12 * size < x - end < 0.1 * size or -0.12 * size < start - x1 < 0.1 * size
                if near and abs(y - base) < 0.2 * size:
                    del kept[at]
                    new += [(x, end_of(x, y, size), y, size) for _dx, _dy, x, y, size in places[at]]
                    changed = True
                    break
    for at in out_of_place:
        word = scan.words[at]
        if at in kept:
            dx, dy = kept[at]
            if abs(dx) < 0.05 and abs(dy) < 0.05:
                out.words[at] = word
                continue
            out.words[at] = _moved(word, dx, dy)
            out.off.append(_word_box(word))
            out.carried = [one for one in out.carried if one[0] != _word_box(word)]
            out.carried.append((_word_box(word), dx, dy))
        else:
            out.words.pop(at, None)
            out.lost.add(at)
            out.off.append(_word_box(word))
            out.carried = [one for one in out.carried if one[0] != _word_box(word)]
    out.drawn = _spots(new)
    for line in getattr(change, "drawn_lines", ()):
        if line.get("found"):
            out.off.append(line["box"])
        for key in line["letters"]:
            if key in change.placed and (line["under"], key) not in change.bare:
                x, y, end = change.placed[key]
                middle = y + line["away"]
                thick = line["thick"] / 2 + 0.25
                out.drawn.append((x - 0.1, middle - thick, end + 0.1, middle + thick))
    for under, y, x0, x1, style in getattr(change, "ruled", ()):
        thick = max(0.4, 0.05 * style[5])
        middle = y + (0.12 if under else -0.28) * style[5]
        out.drawn.append((x0, middle - 0.3, x1, middle + thick + 0.3))
    return out


def _spots(new: list[tuple[float, float, float, float]]) -> list[Box]:
    """The places of the letters to draw, those of a word together."""
    spots: list[list[float]] = []
    for x, end, y, size in sorted(new, key=lambda one: (round(one[2], 1), one[0])):
        last = spots[-1] if spots else None
        if last and abs(last[2] - y) < 0.3 and x - last[1] < 0.15 * size:
            last[1] = max(last[1], end)
            last[3] = max(last[3], size)
        else:
            spots.append([x, end, y, size])
    return [
        (x - 0.12 * size, y - 0.98 * size, end + 0.1 * size, y + 0.27 * size)
        for x, end, y, size in spots
    ]


def _moved(word: ScanWord, dx: float, dy: float) -> ScanWord:
    x0, y0, x1, y1 = word.ink
    return replace(
        word,
        x=word.x + dx,
        base=word.base + dy,
        ink=(x0 + dx, y0 + dy, x1 + dx, y1 + dy),
    )


def _words_after(scan: Scan, sheet, change, out: _Outcome) -> list[ScanWord]:
    """What the page says now, in the order it is read."""
    spans, glyphs = text_edit._read_trace(sheet[0])
    # (The fonts of the sheet call themselves other names than the ones chosen.)
    looks = {
        change.read.spans[glyph.span].font_name: scan.words[at].look
        for glyph, at in zip(
            (glyph for glyph in change.read.glyphs if glyph.letter), scan.glyphs, strict=True
        )
    }
    stay = {at: out.words.get(at, word) for at, word in enumerate(scan.words) if at not in out.lost}
    corners: dict[tuple[int, int], list[int]] = {}
    for at, word in stay.items():
        corners.setdefault((round(word.x), round(word.base)), []).append(at)
    groups: list[list] = []
    for glyph in glyphs:
        if not glyph.letter.strip() or glyph.rider:
            if groups and glyph.rider and glyph.letter:
                groups[-1].append(glyph)
            continue
        last = groups[-1][-1] if groups else None
        tall = max(spans[glyph.span].height, 1.0)
        if (
            last is not None
            and abs(last.y - glyph.y) < 0.4 * tall
            and -0.2 * tall < glyph.x - last.box[2] < 0.16 * tall
            and spans[last.span].font_name == spans[glyph.span].font_name
        ):
            groups[-1].append(glyph)
        else:
            groups.append([glyph])
    words, done = [], set()
    for group in groups:
        first = group[0]
        text = "".join(glyph.letter for glyph in group)
        found = [
            at
            for dx in (0, -1, 1)
            for dy in (0, -1, 1)
            for at in corners.get((round(first.x) + dx, round(first.y) + dy), ())
            if at not in done
            and abs(stay[at].x - first.x) < 0.6
            and abs(stay[at].base - first.y) < 0.6
        ]
        if found:
            # (Words that touch on the sheet are one group: all those of it.)
            for at in _run_from(stay, found[0], group):
                if at not in done:
                    done.add(at)
                    words.append(stay[at])
            continue
        span = spans[first.span]
        look = looks.get(span.font_name) or text_edit._family(span.font_name)
        shape = scan_read.shape_of(look)
        size = span.height
        end = max(glyph.box[2] for glyph in group)
        left, low, _right, top = shape.ink(text)
        ink = (first.x + left * size, first.y - top * size, end, first.y - low * size)
        colour = [float(value) for value in text_edit_colour(span)]
        words.append(
            ScanWord(text, first.x, first.y, end - first.x, size, *look, tuple(colour), ink)
        )
    words += [word for at, word in stay.items() if at not in done]
    return words


def _run_from(stay: dict[int, ScanWord], at: int, group) -> list[int]:
    end = max(glyph.box[2] for glyph in group)
    found = [at]
    base = stay[at].base
    for other, word in stay.items():
        if other != at and abs(word.base - base) < 0.6 and stay[at].x < word.x < end - 0.5:
            found.append(other)
    return sorted(found, key=lambda one: stay[one].x)


def text_edit_colour(span) -> tuple[float, float, float]:
    from app.core.paragraphs import _color

    return _color(span)


def edit(doc, number: int, order) -> None:
    """Make on the picture of page ``number`` the change that ``order`` (an
    ``EditParagraph`` in the measures of the sheet) says."""
    import pymupdf

    from app.core.paragraphs import _Change

    scan = scan_read.read_scan(doc, number)
    if isinstance(scan, str):
        raise CommandError(f"{scan}: its text could not be read")
    page = doc[number]
    sheet, before = scan.sheet(), scan.sheet()
    try:
        change = _Change(sheet, order)
        near = {
            at
            for at, word in enumerate(scan.words)
            if word.ink[3] > change.paragraph.top - 60
            and word.ink[1] < change.paragraph.bottom + 60
        }
        change.carry_out()
        out = _outcome(scan, change, sheet)
        image = _single(doc, page) or _whole(doc, page)
        words = _words_after(scan, sheet, change, out)
        if out.drawn:
            _room_for_colours(image, {word.color for word in words})
        hand = _Hand(image, pymupdf.Matrix(*scan.matrix) * image.to_dots)
        touch = _touch_of(scan, before, hand, sorted(near)) if out.drawn else _Touch()
        _paint(scan, sheet[0], hand, out, touch)
    finally:
        sheet.close()
        before.close()
    _store(doc, page, image)
    _follow(doc, doc[number], scan, out, order)
    _say(doc, number, scan, words)


def _parts(box: Box) -> list[Box]:
    """A long line in bits: on a slanted picture, the box of the whole line
    would take what is beside it."""
    x0, y0, x1, y1 = box
    if min(x1 - x0, y1 - y0) > 4:
        return [box]
    across = x1 - x0 > y1 - y0
    long = x1 - x0 if across else y1 - y0
    count = max(1, math.ceil(long / 24))
    step = long / count
    if across:
        return [(x0 + at * step, y0, x0 + (at + 1) * step, y1) for at in range(count)]
    return [(x0, y0 + at * step, x1, y0 + (at + 1) * step) for at in range(count)]


def _same(one: Box, other: Box) -> bool:
    return all(abs(a - b) < 0.3 for a, b in zip(one, other, strict=True))


def _paint(scan: Scan, sheet_page, hand: _Hand, out: _Outcome, touch: _Touch) -> None:
    gone = [hand.dots(part, EDGE) for box in out.off for part in _parts(box)]
    for place in gone:
        hand.erase(place)
    # What stays and lay in one of those places (a word under a stamp).
    staying = [
        hand.dots(_word_box(word), 1)
        for at, word in enumerate(scan.words)
        if at not in out.words and at not in out.lost
    ]
    moving = [box for box, _dx, _dy in out.carried]
    taller = [rule for rule, _more in out.taller]
    staying += [  # and the lines they were across
        hand.dots(part)
        for rule in scan.rules
        if rule not in taller and not any(_same(rule, box) for box in (*moving, *out.off))
        for part in _parts(rule)
    ]
    for place in staying:
        if any(
            place[0] < other[2]
            and other[0] < place[2]
            and place[1] < other[3]
            and other[1] < place[3]
            for other in gone
        ):
            hand.carry(place, 0, 0)
    for rule, more in out.taller:
        _lengthen(hand, rule, more, [box for box in scan.rules if box != rule], moving)
    for box, dx, dy in out.carried:
        for part in _parts(box):
            hand.carry(hand.dots(part, EDGE), *hand.way(dx, dy))
    for box in out.drawn:
        _draw(sheet_page, hand, box, touch)


def _lengthen(hand: _Hand, rule: Box, more: float, others: list[Box], moving) -> None:
    """An upright line of a table, longer by ``more``. Where a line that
    moves away was across it, and in the new length, it is a clean bit of
    the same line; the rest is left as it was."""
    x0, y0, x1, y1 = rule
    room = (EDGE + 1) / math.hypot(hand.to_dots.a, hand.to_dots.b) + 0.5
    across = sorted(
        (box[1] - room, box[3] + room, any(_same(box, other) for other in moving))
        for box in others
        if box[0] < x1 + 1 and box[2] > x0 - 1 and box[3] - box[1] <= 4
        if box[1] < y1 + 1 and box[3] > y0 - 1
    )
    clean, at = [], y0
    for start, end, _moves in (*across, (y1, y1, False)):
        if start > at:
            clean.append((at, start))
        at = max(at, end)
    if not clean:
        clean = [(y0, y1)]
    first, last = max(clean, key=lambda piece: piece[1] - piece[0])
    for start, end in (*clean, *((start, end) for start, end, moves in across if not moves)):
        for part in _parts((x0, start, x1, end)):
            hand.carry(hand.dots(part, EDGE), 0, 0)
    missing = [(max(start, y0), min(end, y1)) for start, end, moves in across if moves]
    long = last - first
    for start, end in (*missing, (y1, y1 + more - room + 0.5)):  # (from top to bottom)
        start, end = start - 0.3, end + (0.3 if end < y1 else 0.0)
        while end - start > 0.05:
            tall = min(long, end - start)
            down = start - first
            for part in _parts((x0, first, x1, first + tall)):
                hand.carry(hand.dots(part, EDGE), *hand.way(0.0, down))
            start += max(tall - 0.3, 0.2) if end - start > tall else tall


def _follow(doc, page, scan: Scan, out: _Outcome, order) -> None:
    """The marks and notes over what moves go with it."""
    import pymupdf

    from app.core.paragraphs import _move_annotation

    if page.first_annot is None:
        return
    straight = ~pymupdf.Matrix(*scan.matrix)
    moved = [(box, 0.0, down) for box, down in out.things]
    if order.dx or order.dy:
        moved.append((order.box, order.dx, order.dy))
    turn = pymupdf.Matrix(*scan.matrix) * page.derotation_matrix
    for annot in list(page.annots() or ()):
        place = annot.rect
        middle = pymupdf.Point((place.x0 + place.x1) / 2, (place.y0 + place.y1) / 2) * straight
        wide, tall = place.width / 2, place.height / 2
        over: dict[tuple[float, float], pymupdf.Rect] = {}  # what it is on, by how it moves
        for box, dx, dy in moved:
            box = pymupdf.Rect(box)
            if (
                box.x0 < middle.x + wide
                and box.x1 > middle.x - wide
                and box.y0 < middle.y + tall
                and box.y1 > middle.y - tall
            ):
                over[(dx, dy)] = over.get((dx, dy), pymupdf.Rect(box)) | box
        for (dx, dy), (x0, y0, x1, y1) in over.items():
            if x0 - 2 <= middle.x <= x1 + 2 and y0 - 2 <= middle.y <= y1 + 2:
                right = dx * turn.a + dy * turn.c
                down = dx * turn.b + dy * turn.d
                _move_annotation(doc, annot.xref, right, -down)
                break


def _say(doc, number: int, scan: Scan, words: list[ScanWord]) -> None:
    """Write the invisible words again, as the picture has them now."""
    import pymupdf

    page = doc[number]
    if text_layer.has_layer(doc, number):
        text_layer.remove_layer(doc, number)
    if text_layer.has_invisible_text(doc[number]):
        text_layer.clear_invisible_text(doc, number)
    # How it was would keep the old text and the old picture in the file.
    doc.xref_set_key(page.xref, text_layer.BEFORE_KEY, "null")
    matrix = pymupdf.Matrix(*scan.matrix)
    slant = math.degrees(math.atan2(matrix.b, matrix.a))
    font = text_layer._helvetica()
    written = []
    for text, box in scan.aside:
        middle = pymupdf.Point((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) * matrix
        wide, tall = (box[2] - box[0]) / 2, (box[3] - box[1]) / 2
        place = (middle.x - wide, middle.y - tall, middle.x + wide, middle.y + tall)
        written.append((text, *(round(value, 1) for value in place)))
    for word in words:
        top = word.base - font.ascender * word.size
        bottom = word.base - font.descender * word.size
        middle = pymupdf.Point(word.x + word.width / 2, (top + bottom) / 2) * matrix
        wide, tall = word.width / 2, (bottom - top) / 2
        box = (middle.x - wide, middle.y - tall, middle.x + wide, middle.y + tall)
        written.append((word.text, *(round(value, 1) for value in box)))
    layer = text_layer.PageLayer(number, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), tuple(written))
    text_layer._write(doc, layer)
    scan_read.record(doc, page.xref, slant, words, scan.aside, layer.fingerprint)
