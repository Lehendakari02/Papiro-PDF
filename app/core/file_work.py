"""Writing a whole copy of a document («Comprimir», «Contraseña», «Preparar
para enviar») in a process of its own.

PyMuPDF stops the rest of Python while it works, and making the pictures of
a long scanned document lighter takes a while: in its own process the window
keeps answering, and «Cancelar» ends it at once (its temporary file is taken
away; the original is never touched).
"""

import contextlib
import json
import multiprocessing
from pathlib import Path

COMPRESS = "compress"
PROTECT = "protect"
UNPROTECT = "unprotect"
# A copy that opens but is not to be printed, copied…: `extra` is the password
# of the author and the actions («clave\nprint copy»).
RESTRICT = "restrict"
# «Preparar para enviar»: `extra` is ``prepare_send.Options.as_text()``.
PREPARE = "prepare"
# «Guardar una copia sin anotaciones»: `extra` is ``clean_copy.Options.as_text()``.
CLEAN = "clean"
# «Comparar» reads two documents here too: `path` is the old version and
# `target` the new one (nothing is written), `extra` the password of the new.
COMPARE = "compare"
# «Rellenar en serie»: `target` is the folder, `extra` ``series.Plan.as_text()``.
# Messages ("progress", done, total) come before the answer.
SERIES = "series"
# «Dividir» by size: `target` is the folder, `extra` the bytes of each part at
# most and whether they keep the password («10000000 same»). It also counts
# the pages as it goes.
SPLIT_SIZE = "split_size"
# «Dividir» and «Extraer»: `target` is the folder and `extra` a JSON with the
# "parts" (pages from 0), their "names", whether to "overwrite" and "password".
SPLIT = "split"
# «Unir»: `path` is the first one and `extra` a JSON with the "sources" (path,
# password and pages, or null for all of them), "titles" and "password".
MERGE = "merge"


def run(
    what: str,
    path: str,
    password: str | None,
    target: str,
    extra: str | None,
    progress=None,
    layers: tuple = (),
):
    """Do the work here, in this process. Returns the message the window gets:
    ("done", target, before, after), ("not_smaller", before, after),
    ("prepared", Report), ("cleaned", clean_copy.Report), ("series", Report),
    ("split", split_size.Parts), ("files", paths), ("merged", pages),
    ("dynamic_xfa",), ("needs_password", path), ("over_a_source",) or
    ("failed", description)."""
    from app.core.combine import CombineError, NeedsPassword, OverASource, Source, merge, split
    from app.core.compress import NotSmaller, compress
    from app.core.prepare_send import DynamicXfa, Options, prepare
    from app.core.protection import protect, restrict, unprotect

    source = Source(Path(path), password, layers)
    if what == COMPARE:
        return _compare(source, Source(Path(target), extra))
    before = Path(path).stat().st_size if Path(path).exists() else 0
    try:
        if what == SERIES:
            from app.core.series import Plan, SeriesError, fill

            plan, table = Plan.from_text(extra or "")
            try:
                return ("series", fill(source, table, plan, progress))
            except SeriesError as error:
                if "XFA" in str(error):
                    return ("dynamic_xfa",)
                raise
        if what == SPLIT_SIZE:
            from app.core.split_size import split_by_size

            limit, _, same = (extra or "0").partition(" ")
            keep = password if same else None
            parts = split_by_size(source, int(limit), Path(target), progress, password=keep)
            return ("split", parts)
        if what == SPLIT:
            asked = json.loads(extra or "{}")
            made = split(
                source,
                asked["parts"],
                Path(target),
                asked["names"],
                bool(asked.get("overwrite")),
                asked.get("password"),
                progress,
            )
            return ("files", tuple(made))
        if what == MERGE:
            asked = json.loads(extra or "{}")
            count = merge(
                [Source(Path(one), its_password) for one, its_password, _pages in asked["sources"]],
                Path(target),
                asked.get("titles"),
                [pages for _path, _password, pages in asked["sources"]],
                asked.get("password"),
                progress,
            )
            return ("merged", count)
        if what == CLEAN:
            from app.core.clean_copy import Options as CleanOptions
            from app.core.clean_copy import clean

            return ("cleaned", clean(source, Path(target), CleanOptions.from_text(extra)))
        if what == PREPARE:
            return ("prepared", prepare(source, Path(target), Options.from_text(extra)))
        if what == COMPRESS:
            result = compress(source, Path(target), extra or "normal")
            return ("done", str(result.target), result.before, result.after)
        if what == PROTECT:
            written = protect(source, Path(target), extra or "")
        elif what == RESTRICT:
            author, _, forbidden = (extra or "").rpartition("\n")
            written = restrict(source, Path(target), author, forbidden.split())
        elif what == UNPROTECT:
            written = unprotect(source, Path(target))
        else:
            return ("failed", f"unknown work {what}")
        return ("done", str(written), before, written.stat().st_size)
    except DynamicXfa:
        return ("dynamic_xfa",)
    except NotSmaller as small:
        return ("not_smaller", small.before, small.after)
    except NeedsPassword as locked:
        return ("needs_password", str(locked.path))
    except OverASource:
        return ("over_a_source",)
    except CombineError as error:
        return ("failed", str(error))
    except Exception as error:  # nothing may stop the answer from arriving
        return ("failed", f"{type(error).__name__}: {error}")


def _compare(old, new) -> tuple:
    """("compared", Comparison), ("needs_password", path), ("no_text", path)
    or ("failed", description)."""
    from app.core.combine import CombineError, NeedsPassword
    from app.core.compare import NoText, compare_files

    try:
        return ("compared", compare_files(old, new))
    except NeedsPassword as locked:
        return ("needs_password", str(locked.path))
    except NoText as empty:
        return ("no_text", str(empty.path))
    except CombineError as error:
        return ("failed", str(error))
    except Exception as error:  # nothing may stop the answer from arriving
        return ("failed", f"{type(error).__name__}: {error}")


def _main(connection, what, path, password, target, extra, layers=()) -> None:
    try:

        def progress(done: int, total: int) -> None:
            connection.send(("progress", done, total))

        connection.send(run(what, path, password, target, extra, progress, layers))
    except (BrokenPipeError, EOFError, OSError):
        pass  # stopped from the other side
    finally:
        connection.close()


class FileWork:
    """One copy being written in a process of its own. ``answer()`` gives the
    message once it has arrived (None until then); ``stop()`` ends it."""

    def __init__(
        self,
        what: str,
        path: Path,
        password: str | None,
        target: Path,
        extra: str | None = None,
        layers: tuple = (),
    ) -> None:
        context = multiprocessing.get_context("spawn")
        self._connection, sender = context.Pipe(duplex=False)
        self._process = context.Process(
            target=_main,
            args=(sender, what, str(path), password, str(target), extra, tuple(layers)),
            daemon=True,
        )
        self._process.start()
        sender.close()
        self._answer: tuple | None = None
        self.progress: tuple[int, int] | None = None  # (done, total), if it says
        self._target = Path(target)
        self.finished = False

    def answer(self) -> tuple | None:
        if self._answer is None and not self.finished:
            try:
                while self._connection.poll():
                    message = self._connection.recv()
                    if message and message[0] == "progress":
                        self.progress = (message[1], message[2])
                        continue
                    self._answer = message
                    self.finished = True
                    break
                if not self.finished and not self._process.is_alive():
                    # It may have answered just before ending.
                    while self._connection.poll():
                        message = self._connection.recv()
                        if not (message and message[0] == "progress"):
                            self._answer = message
                    if self._answer is None:
                        self._answer = ("failed", "the process stopped")
                    self.finished = True
            except (EOFError, OSError):
                self._answer = ("failed", "the process stopped")
                self.finished = True
        return self._answer

    def stop(self) -> None:
        self.finished = True
        if self._process.is_alive():
            self._process.terminate()
        self._process.join(timeout=2)
        with contextlib.suppress(OSError):
            self._connection.close()
        with contextlib.suppress(OSError):
            self._target.with_name(f".{self._target.name}.tmp").unlink(missing_ok=True)
        if self._target.is_dir():  # a folder: the copies it was writing
            for left in self._target.glob(".*.pdf.tmp"):
                with contextlib.suppress(OSError):
                    left.unlink()
