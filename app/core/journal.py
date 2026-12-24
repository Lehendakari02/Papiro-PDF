"""The recovery journal: every change is written down the moment it is made.

It is a small file apart from the PDF, in the program's data folder, one per
document with changes not saved yet. It never touches the PDF. If the power
goes, the program hangs or it is closed by force, the changes are here and can
be put back the next time (``Journal.pending``). When the PDF is saved, what
was saved is taken out of the journal.

"No guardar" does not throw the changes away at once either: the journal of
that document is set aside for some days (``Journal.discarded``).

Writing is safe. A change is one line added at the end and pushed to the disk;
a line cut short by a power cut is simply not read. Whenever the file has to be
rewritten, it is written whole next to the old one and swapped in.

What is written are the orders of ``app.core.commands``, with ``to_dict``.

A note or a text being written is not a change until it is kept, but a power
cut must not take it either: every few seconds the change it would be is
written in a *draft* file next to the journal (``write_draft``), replaced
whole each time. It comes back with the rest of the changes.

Between the moment the saved PDF takes its place and the moment its changes
leave the journal the power can go too. Just before, a *seal* is written next
to the journal (``write_seal``): how the new file is and which changes it has.
If the PDF is that file, those changes are not done again.
"""

import contextlib
import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from app.core import disk
from app.core.commands import Command, CommandError, command_from_dict
from app.core.history import file_key

FOLDER_NAME = "diario"
LIVE_SUFFIX = ".jsonl"
DRAFT_SUFFIX = ".borrador.json"  # the note or text being written
SEAL_SUFFIX = ".guardado.json"  # what the saving going on puts in the PDF
SEAL_SECONDS = 2.0  # some disks (USB sticks) round the time of a file this much
DISCARDED_MARK = ".descartado"
KEEP_DISCARDED_DAYS = 7
VERSION = 1

Entry = tuple[Command, bool]  # an order and whether it was undone (True) or done


def net(entries: list[Entry]) -> list[Entry]:
    """What is left to do after cancelling each order with its own undoing.

    Doing an order and undoing it leaves nothing. An undoing with no doing
    before it stays: it takes away something that is already in the file.
    """
    # Each order is written out once, as text; the places where each one is
    # still left are kept by that text, so long journals (a whole document
    # recognised is one big order) are netted without comparing every pair.
    left: dict[int, tuple[Command, bool]] = {}
    places: dict[tuple[str, bool], list[int]] = {}
    for index, (order, undone) in enumerate(entries):
        written = json.dumps(order.to_dict(), sort_keys=True, ensure_ascii=False)
        opposite = places.get((written, not undone))
        if opposite:
            del left[opposite.pop()]
        else:
            left[index] = (order, undone)
            places.setdefault((written, undone), []).append(index)
    return list(left.values())


@dataclass(frozen=True)
class Pending:
    """The changes of one document waiting in the journal."""

    path: Path  # the PDF
    file: Path  # the journal file
    entries: tuple[Entry, ...]  # already netted: what has to be done to bring them back
    when: float  # time of the last change (seconds since 1970)
    discarded: bool  # set aside with "No guardar" (or not recovered after a failure)

    @property
    def count(self) -> int:
        return len(self.entries)


class DocumentJournal:
    """The journal of one open document."""

    def __init__(self, folder: Path, path: str | Path) -> None:
        self.folder = Path(folder)
        self.path = Path(path)
        self._settle()
        self._count = len(self._written()) if self.file.exists() else 0

    @property
    def file(self) -> Path:
        return self.folder / (_name_for(self.path) + LIVE_SUFFIX)

    @property
    def count(self) -> int:
        """How many changes are written down and not saved in the PDF yet."""
        return self._count

    @property
    def draft_file(self) -> Path:
        return self.folder / (_name_for(self.path) + DRAFT_SUFFIX)

    @property
    def seal_file(self) -> Path:
        """Where the saving of this document says what it saves."""
        return _seal_of(self.file)

    def _written(self) -> list[Entry]:
        """Every change in the file, also the ones a cut-short saving saved."""
        return _read(self.file)[1] if self.file.exists() else []

    def entries(self) -> list[Entry]:
        return _read(self.file, unsaved_only=True)[1] if self.file.exists() else []

    def _settle(self) -> None:
        """Take out the changes that are in the PDF already (see ``write_seal``)."""
        if not self.seal_file.exists():
            return
        left = self.entries()
        if len(left) == len(self._written()) or self._write(left):
            _remove(self.seal_file)

    def write_draft(self, order: Command | None) -> bool:
        """What the note or text being written would be if kept now (None:
        nothing is being written). Written whole, never left half done."""
        if order is None:
            self.clear_draft()
            return True
        line = {"what": "do", "t": time.time(), "order": order.to_dict()}
        return _write_whole(self.draft_file, [_header(self.path), line])

    def clear_draft(self) -> None:
        _remove(self.draft_file)

    def draft(self) -> Command | None:
        entries = _read(self.draft_file)[1] if self.draft_file.exists() else []
        return entries[-1][0] if entries else None

    def record(
        self, order: Command, undone: bool = False, number: tuple[str, int] | None = None
    ) -> bool:
        """Write down a change just made. False if it could not be written.

        ``number``: which change it is, for the seal of a saving: the
        ``session`` of the helper that made it and its number there.

        Not being able to write the journal never stops the work: the change is
        still in the open document and can be saved.
        """
        line = {"what": "undo" if undone else "do", "t": time.time(), "order": order.to_dict()}
        if number is not None:
            line["n"] = list(number)
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            with open(self.file, "ab+") as file:
                text = ""
                size = file.seek(0, os.SEEK_END)
                if size == 0:
                    text = _line(_header(self.path))
                else:
                    file.seek(size - 1)
                    if file.read(1) != b"\n":
                        # The last line was cut short (a power cut): close it,
                        # so that this one does not get stuck to it.
                        text = "\n"
                    file.seek(0, os.SEEK_END)
                file.write((text + _line(line)).encode("utf-8"))
                file.flush()
                disk.flush(file.fileno())
        except OSError:
            return False
        self._count += 1
        return True

    def saved(self, count: int, path: str | Path | None = None) -> None:
        """The first ``count`` changes are in the PDF now: take them out.

        ``path`` is the file the document lives in from now on (it changes
        with "Guardar como"); the changes made while it was being saved go on
        in the journal of that file.
        """
        rest = self._written()[max(0, count) :]
        old = self.file
        if path is not None and file_key(path) != file_key(self.path):
            self.path = Path(path)
        self._write(rest)
        if old != self.file:
            _remove(old)
        _remove(_seal_of(old))

    def restart(self, entries: list[Entry]) -> None:
        """Leave in the journal exactly these changes (used when recovering).

        A draft brought back is one of them now: its file goes."""
        self._write(list(entries))
        self.clear_draft()

    def discard(self) -> None:
        """ "No guardar": set the changes aside. They can be recovered for some days."""
        draft = self.draft()
        if draft is not None:  # kept with the rest
            self.record(draft)
            self.clear_draft()
        self._settle()
        if not self.file.exists():
            return
        if not net(self.entries()):
            self.forget()
            return
        aside = (
            self.folder
            / f"{_name_for(self.path)}.{int(time.time() * 1000)}{DISCARDED_MARK}{LIVE_SUFFIX}"
        )
        try:
            os.replace(self.file, aside)
        except OSError:
            return
        self._count = 0

    def forget(self) -> None:
        """Throw the journal of this document away."""
        _remove(self.file)
        _remove(self.seal_file)
        self.clear_draft()
        self._count = 0

    def _write(self, entries: list[Entry]) -> bool:
        self._count = len(entries)
        if not entries:
            _remove(self.file)
            return not self.file.exists()
        lines = [_header(self.path)] + [
            {"what": "undo" if undone else "do", "t": time.time(), "order": order.to_dict()}
            for order, undone in entries
        ]
        return _write_whole(self.file, lines)


class Journal:
    """The folder with the journals of every document."""

    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder)

    def of(self, path: str | Path) -> DocumentJournal:
        return DocumentJournal(self.folder, path)

    def pending(self) -> list[Pending]:
        """Documents with changes that were never saved nor set aside:
        the program was closed by force, hung or the power went."""
        return [found for found in self._all() if not found.discarded]

    def discarded(self) -> list[Pending]:
        """Changes set aside with "No guardar", the newest first."""
        return [found for found in self._all() if found.discarded]

    def forget(self, pending: Pending) -> None:
        _remove(pending.file)
        if not pending.discarded:
            _remove(_draft_of(pending.file))
            _remove(_seal_of(pending.file))

    def set_aside(self, pending: Pending) -> None:
        """Do not offer these changes at the start any more; keep them some days."""
        if not pending.discarded:
            DocumentJournal(self.folder, pending.path).discard()

    def forget_old(self, days: float = KEEP_DISCARDED_DAYS, now: float | None = None) -> int:
        """Delete the discarded changes kept for more than ``days``. Returns how many."""
        limit = (time.time() if now is None else now) - days * 86400
        gone = 0
        for found in self.discarded():
            if found.when < limit:
                _remove(found.file)
                gone += 1
        return gone

    def _all(self) -> list[Pending]:
        found = []
        try:
            files = sorted(self.folder.glob("*" + LIVE_SUFFIX))
        except OSError:
            return []
        try:
            drafts = set(self.folder.glob("*" + DRAFT_SUFFIX))
        except OSError:
            drafts = set()
        # A draft alone (nothing else changed yet) is pending too.
        files += sorted(
            draft.with_name(draft.name[: -len(DRAFT_SUFFIX)] + LIVE_SUFFIX)
            for draft in drafts
            if not draft.with_name(draft.name[: -len(DRAFT_SUFFIX)] + LIVE_SUFFIX).exists()
        )
        for file in files:
            header, entries, when = (
                _read(file, unsaved_only=True) if file.exists() else (None, [], 0.0)
            )
            discarded = file.name.endswith(DISCARDED_MARK + LIVE_SUFFIX)
            draft = _draft_of(file)
            if not discarded and draft in drafts:
                draft_header, draft_entries, draft_when = _read(draft)
                header = header or draft_header
                entries = entries + draft_entries[-1:]
                when = max(when, draft_when)
            left = net(entries)
            if header is None or not left:
                continue
            found.append(Pending(Path(header["path"]), file, tuple(left), when, discarded))
        return sorted(found, key=lambda pending: pending.when, reverse=True)


# ---- reading and writing the files ----------------------------------------


def _name_for(path: Path) -> str:
    return hashlib.sha256(file_key(path).encode("utf-8")).hexdigest()[:20]


def _draft_of(file: Path) -> Path:
    """The draft file that goes with a journal file."""
    return file.with_name(file.name[: -len(LIVE_SUFFIX)] + DRAFT_SUFFIX)


def _seal_of(file: Path) -> Path:
    """The seal that goes with a journal file."""
    return file.with_name(file.name[: -len(LIVE_SUFFIX)] + SEAL_SUFFIX)


def write_seal(copy: str | Path, seal: str | Path, session: str, last: int) -> None:
    """Say that ``copy``, about to take the place of its PDF, has every change
    of ``session`` up to number ``last`` and all those written down before.

    The new file is known by its size and time, which it keeps when it takes
    its place. Not being able to write this does not stop the saving."""
    with contextlib.suppress(OSError):
        status = os.stat(copy)
        data = {
            "size": status.st_size,
            "modified": status.st_mtime,
            "session": session,
            "last": last,
            "t": time.time(),
        }
        _write_whole(Path(seal), [data])


def _seal_in_force(file: Path, header: dict | None) -> dict | None:
    """The seal of a journal, if the PDF is the file that saving wrote."""
    if header is None:
        return None
    try:
        data = json.loads(_seal_of(file).read_text(encoding="utf-8"))
        status = os.stat(header["path"])
        same = (
            status.st_size == data["size"]
            and abs(status.st_mtime - float(data["modified"])) <= SEAL_SECONDS
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return data if same else None


def _is_in(line: dict, seal: dict | None) -> bool:
    """Whether a change of the journal is in the PDF according to its seal."""
    if seal is None:
        return False
    number = line.get("n")
    if isinstance(number, list) and len(number) == 2 and number[0] == seal.get("session"):
        return number[1] <= seal.get("last", 0)
    return _time(line, float("inf")) <= _time(seal, 0.0)


def _header(path: Path) -> dict:
    return {"what": "document", "v": VERSION, "path": str(Path(path).absolute()), "t": time.time()}


def _line(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"


def _read(file: Path, unsaved_only: bool = False) -> tuple[dict | None, list[Entry], float]:
    """The header, the changes and the time of the last one. With
    ``unsaved_only``, without the ones a saving cut short left in the PDF.

    Whatever cannot be read (a line cut short, an order of a newer version)
    is left out; the rest is still good.
    """
    header: dict | None = None
    entries: list[Entry] = []
    when = 0.0
    seal = None
    try:
        with open(file, encoding="utf-8", errors="replace") as lines:
            text = lines.read()
    except OSError:
        return None, [], 0.0
    for raw in text.split("\n"):
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            continue  # cut short by a power cut
        if not isinstance(data, dict):
            continue
        what = data.get("what")
        if what == "document" and isinstance(data.get("path"), str):
            if header is None:
                header = data
                when = _time(data, when)
                seal = _seal_in_force(file, header) if unsaved_only else None
        elif what in ("do", "undo") and isinstance(data.get("order"), dict):
            if _is_in(data, seal):
                continue
            try:
                order = command_from_dict(data["order"])
            except CommandError:
                continue
            entries.append((order, what == "undo"))
            when = _time(data, when)
    return header, entries, when


def _time(data: dict, default: float) -> float:
    value = data.get("t")
    return float(value) if isinstance(value, (int, float)) else default


def _write_whole(file: Path, lines: list[dict]) -> bool:
    temporary = file.with_name(file.name + ".tmp")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        with open(temporary, "w", encoding="utf-8") as out:
            out.writelines(_line(line) for line in lines)
            out.flush()
            disk.flush(out.fileno())
        os.replace(temporary, file)
    except OSError:
        _remove(temporary)
        return False
    return True


def _remove(file: Path) -> None:
    with contextlib.suppress(OSError):
        file.unlink()
