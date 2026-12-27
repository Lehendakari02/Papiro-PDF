"""Bridge to the voices of Linux, to read aloud (task V.4).

Linux desktops read aloud through Speech Dispatcher, the service Orca (the
screen reader of GNOME) and Firefox use, with whatever voices the system has:
eSpeak NG almost always, and others the person may have added (RHVoice,
Piper…). It works without internet. If it is not there, reading aloud says
so and which packages to install.

It is a service one talks to through a socket, in lines of text (its "SSIP"
protocol), so nothing goes inside the program and nothing is installed.

To know which word is being said, a mark goes before each one: the service
tells when it reaches it. Its own way to pause stops at places it chooses, so
a pause here is stopping, and going on is saying the rest from that word.

Everything here works only on Linux. Elsewhere ``make_engine()`` is None.
"""

from __future__ import annotations

import contextlib
import os
import re
import select
import shutil
import socket
import subprocess
import sys
import time
from html import escape
from pathlib import Path

from app.core.voices import DONE, SPEAKING, NotInstalled, Progress, Voice, VoiceError

PROGRAM = "speech-dispatcher"
ANSWER_WAIT_S = 10.0  # the first time, the service may be looking at its voices
_WORD = re.compile(r"\S+")

# Each event ends in a line with its number and a space.
_EVENT_MARK, _EVENT_BEGIN, _EVENT_END, _EVENT_CANCELLED = "700", "701", "702", "703"


def socket_path() -> Path:
    """Where the service listens (one of its own for each person)."""
    address = os.environ.get("SPEECHD_ADDRESS", "")
    if address.startswith("unix_socket:"):
        return Path(address.split(":", 1)[1])
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime) / "speech-dispatcher" / "speechd.sock"


def rate_for(speed: float) -> int:
    """The rate of the service (-100 to 100) for a speed (1: normal; 2: twice)."""
    rate = (speed - 1) / 0.55 * 100 if speed < 1 else (speed - 1) / 1.3 * 100
    return max(-100, min(100, round(rate)))


def with_marks(text: str) -> str:
    """The text with a mark before each word, named by its place."""
    out, last = [], 0
    for word in _WORD.finditer(text):
        out.append(escape(text[last : word.start()], quote=False))
        out.append(f'<mark name="{word.start()}"/>{escape(word.group(), quote=False)}')
        last = word.end()
    return f"<speak>{''.join(out)}</speak>".replace("\n", " ").replace("\r", " ")


class LinuxEngine:
    """Speech Dispatcher, with the voices of this Linux."""

    def __init__(self, path: Path | None = None) -> None:
        self._socket = self._connect(path)
        self._data = b""
        self._events: list[str] = []
        self._where: dict[str, tuple[str, str]] = {}  # voice id: its module and name
        self._module = ""
        self._message = ""  # the number of what is being said
        self._text, self._voice, self._speed = "", None, 1.0
        self._offset = 0  # what is being said begins here in the text
        self._place: int | None = None
        self._paused = False
        self._over = True
        name = re.sub(r"\W", "", os.environ.get("USER", "")) or "user"
        self._ask(f"SET SELF CLIENT_NAME {name}:papiro-pdf:main")
        self._ask("SET SELF NOTIFICATION ALL ON")
        self._ask("SET SELF SSML_MODE ON")

    # ---- talking to the service --------------------------------------------------

    @staticmethod
    def _connect(path: Path | None) -> socket.socket:
        where = path or socket_path()

        def try_it() -> socket.socket | None:
            made = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            made.settimeout(ANSWER_WAIT_S)
            try:
                made.connect(str(where))
                return made
            except OSError:
                made.close()
                return None

        found = try_it()
        if found is None and path is None:
            program = shutil.which(PROGRAM)
            if program is None:
                raise NotInstalled(f"{PROGRAM} is not installed")
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                subprocess.run(
                    [program, "--spawn"],
                    timeout=ANSWER_WAIT_S,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            for _ in range(40):  # it answers a moment after starting
                found = try_it()
                if found is not None:
                    break
                time.sleep(0.05)
        if found is None:
            raise VoiceError(f"{PROGRAM} does not answer")
        return found

    def _take_line(self, wait: float) -> str | None:
        """The next line of the service, or None if there is none in ``wait`` seconds."""
        limit = time.monotonic() + wait
        while b"\r\n" not in self._data:
            left = limit - time.monotonic()
            if not select.select([self._socket], [], [], max(0.0, left))[0]:
                return None
            try:
                came = self._socket.recv(65536)
            except OSError as error:
                raise VoiceError(f"{PROGRAM} went away") from error
            if not came:
                raise VoiceError(f"{PROGRAM} went away")
            self._data += came
        line, self._data = self._data.split(b"\r\n", 1)
        return line.decode("utf-8", "replace")

    def _answer(self) -> list[str]:
        """The lines of an answer. What it tells of the voice meanwhile is kept."""
        lines: list[str] = []
        while True:
            line = self._take_line(ANSWER_WAIT_S)
            if line is None:
                raise VoiceError(f"{PROGRAM} does not answer")
            if line[:1] == "7":
                self._events.append(line)
                continue
            if line[3:4] == "-":
                lines.append(line[4:])
                continue
            if line[:1] != "2":
                raise VoiceError(f"{PROGRAM} said {line}")
            return lines

    def _send(self, line: str) -> None:
        try:
            self._socket.sendall(line.encode("utf-8") + b"\r\n")
        except OSError as error:
            raise VoiceError(f"{PROGRAM} went away") from error

    def _ask(self, line: str) -> list[str]:
        self._send(line)
        return self._answer()

    # ---- the voices --------------------------------------------------------------

    def voices(self) -> list[Voice]:
        found: list[Voice] = []
        self._where.clear()
        for module in self._ask("LIST OUTPUT_MODULES"):
            if module == "dummy":  # it only says that there are no voices
                continue
            try:
                self._use_module(module)
                listed = self._ask("LIST SYNTHESIS_VOICES")
            except VoiceError:
                if self._closed():
                    raise
                continue
            for line in listed:
                name, language, variant = (line.split("\t") + ["", ""])[:3]
                # eSpeak offers each voice again a hundred times, disguised
                # («Spanish+whisper», «Spanish+robosoft»…).
                if variant.lower() not in ("", "none", "null") and "+" in name:
                    continue
                voice = Voice(f"{module}|{name}", name, language)
                if voice.id not in self._where:
                    self._where[voice.id] = (module, name)
                    found.append(voice)
        return found

    def _closed(self) -> bool:
        try:
            self._ask("GET OUTPUT_MODULE")
        except VoiceError:
            return True
        return False

    def _use_module(self, module: str) -> None:
        if module != self._module:
            self._ask(f"SET SELF OUTPUT_MODULE {module}")
            self._module = module

    # ---- speaking ------------------------------------------------------------------

    def speak(self, text: str, voice: Voice, speed: float) -> None:
        self.stop()
        self._text, self._voice, self._speed = text, voice, speed
        self._say_from(0)

    def _say_from(self, offset: int) -> None:
        module, name = self._where.get(self._voice.id, ("", ""))
        if not module:
            raise VoiceError(f"{PROGRAM} cannot use the voice {self._voice.name}")
        self._use_module(module)
        self._ask(f"SET SELF LANGUAGE {self._voice.language}")
        self._ask(f"SET SELF SYNTHESIS_VOICE {name}")
        self._ask(f"SET SELF RATE {rate_for(self._speed)}")
        self._ask("SPEAK")
        self._offset, self._place = offset, None
        self._send(with_marks(self._text[offset:]))
        self._message = (self._ask(".") or [""])[0]
        self._paused = self._over = False

    def pause(self) -> None:
        if self._paused or self._over:
            return
        self._read_events()
        self._paused = True
        self._ask("CANCEL SELF")

    def resume(self) -> None:
        if self._paused:
            self._say_from(self._place if self._place is not None else self._offset)

    def stop(self) -> None:
        self._paused = False
        if not self._over:
            self._over = True
            self._ask("CANCEL SELF")
        self._message = ""

    def _read_events(self) -> None:
        """Take note of what the service has told: lines «700-number»,
        «700-client» and, for a mark, «700-name», and then «700 INDEX MARK»."""
        while (line := self._take_line(0)) is not None:
            self._events.append(line)
        parts: list[str] = []
        waiting: list[str] = []
        for line in self._events:
            waiting.append(line)
            if line[3:4] == "-":
                parts.append(line[4:])
                continue
            kind, waiting = line[:3], []
            if parts and parts[0] == self._message and not self._paused:
                if kind == _EVENT_MARK and len(parts) > 2 and parts[2].isdigit():
                    self._place = self._offset + int(parts[2])
                elif kind in (_EVENT_END, _EVENT_CANCELLED):
                    self._over = True
            parts = []
        self._events = waiting  # the first lines of one not yet whole

    def poll(self) -> Progress:
        self._read_events()
        if self._over:
            return Progress(DONE)
        if self._place is None:
            return Progress(SPEAKING)
        word = _WORD.match(self._text, self._place)
        return Progress(SPEAKING, self._place, len(word.group()) if word else 0)

    def close(self) -> None:
        with contextlib.suppress(VoiceError):
            self.stop()
            self._send("QUIT")
        self._socket.close()


def make_engine() -> LinuxEngine | None:
    if not sys.platform.startswith("linux"):
        return None
    return LinuxEngine()
