"""A picture that comes from outside (a file, the clipboard, another window)
ready to put on a page («Poner imagen»).

It goes in as light as it can without showing: a photo stays a JPEG, and one
with more points than a printed page needs is made smaller.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QMimeData, Qt
from PySide6.QtGui import QImage, QImageIOHandler, QImageReader

from app.core.page_orders import IMAGE_TYPES

LONGEST = 3508  # points of the picture: an A4 page, printed at 300 per inch
_JPEG = 90  # quality, when a photo has to be written again
_HEAVY = 1_500_000  # bytes: a PNG over this is a photo, better as a JPEG


def is_picture_file(path: str | Path) -> bool:
    return Path(path).suffix.lower().lstrip(".") in IMAGE_TYPES


def _written(image: QImage, kind: str, quality: int = -1) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    return bytes(buffer.data()) if image.save(buffer, kind, quality) else b""


def from_image(image: QImage, photo: bool = False) -> bytes | None:
    """The bytes (JPEG or PNG) of a picture, or None if there is none."""
    if image.isNull() or image.width() < 2 or image.height() < 2:
        return None
    if max(image.width(), image.height()) > LONGEST:
        image = image.scaled(
            LONGEST,
            LONGEST,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    see_through = image.hasAlphaChannel()
    if photo and not see_through:
        return _written(image.convertToFormat(QImage.Format.Format_RGB32), "JPEG", _JPEG) or None
    png = _written(image, "PNG")
    if len(png) > _HEAVY and not see_through:
        jpeg = _written(image.convertToFormat(QImage.Format.Format_RGB32), "JPEG", _JPEG)
        if jpeg and len(jpeg) < len(png) / 2:
            return jpeg
    return png or None


def from_file(path: str | Path) -> bytes | None:
    """The bytes of a picture file as it is seen: a phone keeps many photos
    lying down with a note of how to turn them (EXIF). None if it cannot be
    read. One that is already good is taken as it is."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    kind = bytes(reader.format().data()).decode("ascii", "replace").lower()
    image = reader.read()
    if image.isNull():
        return None
    jpeg = kind in ("jpeg", "jpg")
    good = (
        reader.transformation() == QImageIOHandler.Transformation.TransformationNone
        and max(image.width(), image.height()) <= LONGEST
        and image.format() != QImage.Format.Format_CMYK8888
    )
    if good and jpeg:
        try:
            return Path(path).read_bytes()
        except OSError:
            return None
    return from_image(image, photo=jpeg)


def files_of(data: QMimeData | None) -> list[str]:
    """The files copied or dragged, by their paths."""
    if data is None or not data.hasUrls():
        return []
    return [url.toLocalFile() for url in data.urls() if url.isLocalFile()]


def has_pictures(data: QMimeData | None) -> bool:
    """Whether what was copied or dragged is only pictures."""
    if data is None:
        return False
    files = files_of(data)
    return all(map(is_picture_file, files)) if files else data.hasImage()


def from_data(data: QMimeData | None) -> list[bytes]:
    """The pictures copied or dragged: files, or a picture itself (a screenshot)."""
    if not has_pictures(data):
        return []
    files = files_of(data)
    found = [from_file(path) for path in files] if files else [from_image(QImage(data.imageData()))]
    return [picture for picture in found if picture]
