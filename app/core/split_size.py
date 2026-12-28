"""«Dividir» by size (task V.7): parts that take at most so many megabytes,
for a mail or a web page that does not admit more.

How much a page takes is only known once it is written (letters and pictures
are shared between pages), so each part is written, measured and written again
with more or fewer pages until not one more fits. A page that alone is over
the limit is a part of its own, and it is told.
"""

import contextlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.core.combine import (
    CombineError,
    Source,
    _open,
    _pages_apart,
    _save,
    free_name,
    limits_of,
    part_names,
)

MEGABYTE = 1_000_000  # as in «Preparar para enviar»: the stricter of the two


@dataclass(frozen=True)
class Parts:
    files: tuple[Path, ...]
    pages: tuple[tuple[int, int], ...]  # first and last of each part, from 0
    sizes: tuple[int, ...]  # bytes
    too_big: tuple[int, ...] = ()  # pages (from 0) that alone are over the limit


def split_by_size(
    source: Source,
    limit: int,
    folder: Path,
    progress: Callable[[int, int], bool | None] | None = None,
    stem: str | None = None,
    password: str | None = None,
) -> Parts:
    """The document cut into new ones of ``limit`` bytes at most, in
    ``folder``. ``progress(done, total)`` counts pages and stops it by
    answering False (``CombineError``); then nothing is left behind. With
    ``password``, the parts ask for it."""
    if limit <= 0:
        raise CombineError("the parts need a size")
    source = Source(Path(source.path), source.password, source.layers)
    folder = Path(folder)
    stem = stem or source.path.stem
    written: list[Path] = []  # each part, with a provisional name
    ranges: list[tuple[int, int]] = []
    sizes: list[int] = []
    too_big: list[int] = []
    made: list[Path] = []
    trial = _provisional(folder, stem, "prueba")
    doc = _open(source)
    try:
        count = doc.page_count
        limits = limits_of(doc, source, password)
        per_page = max(1.0, source.path.stat().st_size / count)
        start = 0

        def write(pages: int) -> int:
            if progress is not None and progress(start, count) is False:
                raise CombineError("stopped")
            part = _pages_apart(doc, list(range(start, start + pages)), limits)
            try:
                _save(part, trial, password, limits)
            finally:
                part.close()
            return trial.stat().st_size

        while start < count:
            kept = _provisional(folder, stem, str(len(written) + 1))
            written.append(kept)
            fits, over = 0, count - start + 1  # it holds `fits` pages and not `over`
            wanted = int(limit / per_page)
            size, tries = 0, 0
            while over - fits > 1:
                wanted = min(max(wanted, fits + 1), over - 1)
                now = write(wanted)
                tries += 1
                if now <= limit or wanted == 1:
                    os.replace(trial, kept)
                    size = now
                    if now > limit:
                        too_big.append(start)
                        fits = 1
                        break
                    fits = wanted
                else:
                    over = wanted
                # First by the weight of these pages; if they are very
                # different from one another, by halves.
                wanted = int(wanted * limit / max(1, now)) if tries < 4 else (fits + over) // 2
            ranges.append((start, start + fits - 1))
            sizes.append(size)
            per_page = max(1.0, size / fits)
            start += fits
        if progress is not None:
            progress(count, count)
        for kept, name in zip(written, part_names(stem, len(written)), strict=True):
            target = free_name(folder / name)
            os.replace(kept, target)
            made.append(target)
        return Parts(tuple(made), tuple(ranges), tuple(sizes), tuple(too_big))
    except CombineError:
        _forget(made)
        raise
    except Exception as error:  # PyMuPDF raises several unrelated error types
        _forget(made)
        raise CombineError(f"{source.path.name} cannot be cut by size: {error}") from error
    finally:
        doc.close()
        _forget([trial, *written])


def _provisional(folder: Path, stem: str, what: str) -> Path:
    # «.name.pdf.tmp»: what ``FileWork.stop`` takes away if it is cancelled.
    return folder / f".{stem} - {what}.pdf.tmp"


def _forget(paths: list[Path]) -> None:
    for path in paths:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)


def megabytes_text(size: int) -> str:
    """«9,8 MB», counted as the limit is and never less than it is."""
    return f"{max(1, -(-size * 10 // MEGABYTE)) / 10:.1f} MB".replace(".", ",")
