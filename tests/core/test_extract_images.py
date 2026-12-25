"""«Sacar las imágenes»: every picture of a document, with its own quality."""

import pymupdf
import pytest

from app.core import extract_images
from app.core.combine import Source
from app.core.extract_images import (
    NoPictures,
    jpeg_the_right_way,
    orientation_of,
    picture_at,
    picture_of,
)
from app.core.page_images import page_images


def corners(width=60, height=40, alpha=False):
    """A picture with a different colour in each corner."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), alpha)
    w, h = width // 2, height // 2
    for x, y, colour in (
        (0, 0, (255, 0, 0)),
        (w, 0, (0, 255, 0)),
        (0, h, (0, 0, 255)),
        (w, h, (255, 255, 0)),
    ):
        pix.set_rect(pymupdf.IRect(x, y, x + w, y + h), colour + ((255,) if alpha else ()))
    return pix


def names_of(pix) -> str:
    """The colours of the four corners, reading them as text."""
    letters = {(1, 0, 0): "R", (0, 1, 0): "G", (0, 0, 1): "B", (1, 1, 0): "Y"}
    points = [(5, 5), (pix.width - 5, 5), (5, pix.height - 5), (pix.width - 5, pix.height - 5)]
    return "".join(letters[tuple(round(v / 255) for v in pix.pixel(x, y)[:3])] for x, y in points)


def opened(data: bytes):
    """How a picture file is seen by a program that follows EXIF."""
    doc = pymupdf.open(stream=data, filetype="img")
    return doc[0].get_pixmap(alpha=False)


def save(doc, tmp_path, name="doc.pdf"):
    path = tmp_path / name
    doc.save(path)
    return Source(path)


def test_a_photo_comes_out_byte_for_byte(tmp_path):
    photo = corners(200, 120).tobytes("jpeg")
    doc = pymupdf.open()
    doc.new_page().insert_image((50, 50, 250, 170), stream=photo)
    doc.new_page().insert_text((50, 50), "nothing")
    files = extract_images.extract_images(save(doc, tmp_path), [0, 1], tmp_path / "fotos")
    assert [path.name for path in files] == ["doc - página 1 - imagen 1.jpg"]
    assert files[0].read_bytes() == photo


def test_a_picture_repeated_comes_out_once_and_specks_do_not(tmp_path):
    doc = pymupdf.open()
    logo, dot = corners().tobytes("png"), corners(8, 8).tobytes("png")
    for _ in range(3):
        page = doc.new_page()
        page.insert_image((50, 50, 110, 90), stream=logo)
        page.insert_image((50, 150, 55, 155), stream=dot)
    files = extract_images.extract_images(save(doc, tmp_path), [0, 1, 2], tmp_path)
    assert len(files) == 1
    assert names_of(pymupdf.Pixmap(files[0])) == "RGBY"


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
@pytest.mark.parametrize("page_turn", [0, 90, 180, 270])
@pytest.mark.parametrize("kind", ["png", "jpeg"])
def test_it_comes_out_as_it_is_seen(turn, page_turn, kind):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image((100, 100, 400, 400), stream=corners().tobytes(kind), rotate=turn)
    page.set_rotation(page_turn)
    image = page_images(doc, 0)[0]
    shown = page.get_pixmap(clip=pymupdf.Rect(image.box) + (1, 1, -1, -1))
    picture = picture_at(doc, 0, image.xref, image.box)
    assert picture.kind == ("png" if kind == "png" else "jpg")
    assert names_of(opened(picture.data)) == names_of(shown)


@pytest.mark.parametrize(
    "matrix",
    [(1, 0, 0, 1), (-1, 0, 0, 1), (-1, 0, 0, -1), (1, 0, 0, -1)]
    + [(0, 1, 1, 0), (0, 1, -1, 0), (0, -1, -1, 0), (0, -1, 1, 0)],
)
def test_mirrored_ones_too(matrix):
    """The points moved here and the note of a JPEG say the same."""
    pix = corners()
    number = orientation_of(matrix)
    turned = extract_images._turned(pix, number)
    noted = opened(jpeg_the_right_way(pix.tobytes("jpeg"), number))
    assert names_of(turned) == names_of(noted)
    a, b, c, d = matrix
    # Where the red corner (the start of the rows and columns) has gone.
    right, down = a + c < 0, b + d < 0
    assert names_of(turned)[(1 if right else 0) + (2 if down else 0)] == "R"


def test_the_note_a_photo_had_does_not_turn_it_again():
    photo = corners().tobytes("jpeg")
    lying = jpeg_the_right_way(photo, 6)
    assert names_of(opened(lying)) != names_of(opened(photo))
    assert jpeg_the_right_way(lying, 1) == photo
    assert jpeg_the_right_way(lying, 6) == lying


def test_transparent_parts_stay(tmp_path):
    pix = corners(alpha=True)
    pix.set_rect(pymupdf.IRect(0, 0, 30, 20), (0, 0, 0, 0))
    doc = pymupdf.open()
    xref = doc.new_page().insert_image((50, 50, 110, 90), stream=pix.tobytes("png"))
    made = pymupdf.Pixmap(picture_of(doc, xref).data)
    assert made.alpha and made.pixel(5, 5)[3] == 0 and made.pixel(50, 30) == (255, 255, 0, 255)


def test_negatives_masks_and_cmyk_look_as_on_the_page():
    doc = pymupdf.open()
    page = doc.new_page()
    grey = pymupdf.Pixmap(pymupdf.csGRAY, corners())
    negative = page.insert_image((50, 50, 110, 90), stream=grey.tobytes("jpeg"))
    doc.xref_set_key(negative, "Decode", "[1 0]")
    cmyk = pymupdf.Pixmap(pymupdf.csCMYK, corners())
    inks = page.insert_image((50, 150, 110, 190), stream=cmyk.tobytes("jpeg"))
    mask = page.insert_image((50, 250, 114, 282), stream=grey.tobytes("png"))
    doc.update_object(
        mask,
        "<</Type/XObject/Subtype/Image/Width 64/Height 32/ImageMask true/BitsPerComponent 1>>",
    )
    doc.update_stream(mask, (b"\x00" * 4 + b"\xff" * 4) * 32)
    doc = pymupdf.open(stream=doc.tobytes(), filetype="pdf")
    page = doc[0]
    for image, box in zip(
        page_images(doc, 0),
        ((50, 50, 110, 90), (50, 150, 110, 190), (50, 250, 114, 282)),
        strict=True,
    ):
        shown = page.get_pixmap(clip=box)
        made = picture_at(doc, 0, image.xref, image.box)
        assert made.kind == "png"
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.Pixmap(made.data))
        for x, y in ((8, 8), (50, 8), (8, 25), (50, 25)):
            assert all(
                abs(p - q) < 30 for p, q in zip(pix.pixel(x, y), shown.pixel(x, y), strict=True)
            ), (image, x, y)
    assert inks


def test_a_scan_cut_in_strips_is_put_together(tmp_path):
    whole = corners(400, 300)
    doc = pymupdf.open()
    page = doc.new_page()
    for index in range(6):
        strip = pymupdf.Pixmap(pymupdf.csRGB, 400, 50, whole.samples[index * 60000 :][:60000], 0)
        page.insert_image((50, 50 + index * 25, 250, 75 + index * 25), stream=strip.tobytes("png"))
    files = extract_images.extract_images(save(doc, tmp_path), [0], tmp_path)
    assert len(files) == 1
    made = pymupdf.Pixmap(files[0])
    assert (made.width, made.height) == (400, 300) and made.samples == whole.samples


def test_a_picture_written_inside_the_page(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    pix = corners(32, 32)
    page.insert_text((50, 50), "a")
    content = b"q 100 0 0 100 50 50 cm BI /W 32 /H 32 /BPC 8 /CS /RGB /F /AHx ID "
    content += pix.samples.hex().encode() + b"> EI Q"
    doc.update_stream(page.get_contents()[0], content)
    files = extract_images.extract_images(save(doc, tmp_path), [0], tmp_path)
    assert names_of(pymupdf.Pixmap(files[0])) == "RGBY"


def test_no_pictures_or_stopped(tmp_path):
    doc = pymupdf.open()
    doc.new_page()
    source = save(doc, tmp_path)
    with pytest.raises(NoPictures):
        extract_images.extract_images(source, [0], tmp_path / "nada")
    assert not (tmp_path / "nada").exists()
    with pytest.raises(extract_images.ExportError):
        extract_images.extract_images(source, [0], tmp_path, lambda _d, _t: False)
