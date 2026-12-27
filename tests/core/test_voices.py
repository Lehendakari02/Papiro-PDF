"""Tests for the voices of the computer (task V.4)."""

import contextlib
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

from app.core import linux_voices, mac_voices, voices, windows_voices
from app.core.voices import DONE, SPEAKING, NoSound, NotInstalled, Voice, VoiceError, choose

HELENA = Voice("helena", "Helena", "es-ES")
SABINA = Voice("sabina", "Sabina", "es-MX")
ZIRA = Voice("zira", "Zira", "en-US")
MONTSE = Voice("montse", "Montse", "ca-ES")
ALL = [ZIRA, SABINA, HELENA, MONTSE]


# ---- which voice reads -----------------------------------------------------------


def test_the_voice_is_of_the_language_of_the_text():
    assert choose(ALL, "es", locale="es_ES") is HELENA
    assert choose(ALL, "es", locale="es_MX") is SABINA  # that of the country
    assert choose(ALL, "es", locale="en_US") is HELENA  # that of the language's home
    assert choose(ALL, "ca", locale="es_ES") is MONTSE
    assert choose(ALL, "en", locale="es_ES") is ZIRA


def test_the_best_voice_of_a_language_goes_first():
    better = Voice("monica", "Mónica", "es-ES", quality=2)
    robot = Voice("eddy", "Eddy", "es-ES", quality=-2)
    assert choose([robot, HELENA, better], "es", locale="es_ES") is better
    assert choose([robot, HELENA], "es", locale="es_ES") is HELENA


def test_the_voice_the_person_chose_for_a_language_is_kept():
    assert choose(ALL, "es", {"es": "sabina"}, "es_ES") is SABINA
    assert choose(ALL, "en", {"es": "sabina"}, "es_ES") is ZIRA
    assert choose(ALL, "es", {"es": "zira"}, "es_ES") is ZIRA  # even of another language
    assert choose(ALL, "es", {"es": "gone"}, "es_ES") is HELENA  # it is not there any more


def test_without_a_voice_the_nearest_language_reads():
    assert choose(ALL, "gl", locale="gl_ES") is HELENA
    assert not voices.speaks(HELENA, "gl")
    assert voices.speaks(HELENA, "es")
    assert choose(ALL, "de", locale="es_ES") is HELENA  # that of the computer
    assert choose([MONTSE], "de", locale="fr_FR") is MONTSE  # better than nothing
    assert choose([], "es") is None


def test_a_text_of_no_known_language_is_read_in_that_of_the_computer():
    assert choose(ALL, None, locale="ca_ES") is MONTSE


# ---- Windows ---------------------------------------------------------------------


def test_the_speed_in_windows():
    assert windows_voices.rate_for(1) == 0
    assert windows_voices.rate_for(3) == 10
    assert windows_voices.rate_for(1.5) == 4
    assert windows_voices.rate_for(0.5) == -6
    assert windows_voices.rate_for(50) == 10


def test_the_names_of_the_voices_of_windows():
    assert windows_voices.short_name("Microsoft Helena Desktop - Spanish (Spain)") == "Helena"
    assert windows_voices.short_name("Microsoft Pablo - Spanish (Spain)") == "Pablo"
    assert windows_voices.short_name("Vocalizer Mónica") == "Vocalizer Mónica"


def test_a_computer_without_speakers_is_told_apart():
    assert isinstance(windows_voices.error_of(0x8004503A - (1 << 32)), NoSound)
    assert isinstance(windows_voices.error_of(0x88890004), NoSound)
    assert not isinstance(windows_voices.error_of(0x80004005), NoSound)


@pytest.mark.skipif(sys.platform != "win32", reason="the voices of Windows")
def test_windows_lists_its_voices_and_speaks_or_says_why():
    engine = windows_voices.make_engine()
    try:
        found = engine.voices()
        assert all(voice.name and voice.language for voice in found)
        assert len({voice.id for voice in found}) == len(found)
        if found:
            with contextlib.suppress(NoSound):  # the computers of GitHub have no speakers
                engine.speak("Hello", found[0], 3)
                until = time.monotonic() + 20
                while engine.poll().state == SPEAKING and time.monotonic() < until:
                    time.sleep(0.02)
                assert engine.poll().state == DONE
    finally:
        engine.close()


# ---- Mac -------------------------------------------------------------------------


def test_the_speed_in_a_mac():
    assert mac_voices.rate_for(1) == 0.5
    assert mac_voices.rate_for(0.1) == mac_voices.RATES[0][1]
    assert mac_voices.rate_for(9) == mac_voices.RATES[-1][1]
    rates = [mac_voices.rate_for(speed / 10) for speed in range(5, 31)]
    assert rates == sorted(rates)


def test_the_joke_voices_of_a_mac_are_left_out():
    assert mac_voices.quality_of("com.apple.speech.synthesis.voice.Bells", 1) is None
    assert mac_voices.quality_of("com.apple.voice.compact.es-ES.Monica", 1) == 0
    assert mac_voices.quality_of("com.apple.voice.premium.es-ES.Monica", 3) == 2
    assert mac_voices.quality_of("com.apple.eloquence.es-ES.Eddy", 1) < 0


@pytest.mark.skipif(sys.platform != "darwin", reason="the voices of a Mac")
def test_a_mac_lists_its_voices():
    engine = mac_voices.make_engine()
    try:
        assert any(voice.base == "en" for voice in engine.voices())
    finally:
        engine.close()


# ---- Linux: a pretend Speech Dispatcher ------------------------------------------


def test_a_mark_goes_before_each_word():
    assert linux_voices.with_marks("a <b> & c") == (
        '<speak><mark name="0"/>a <mark name="2"/>&lt;b&gt; <mark name="6"/>&amp; '
        '<mark name="8"/>c</speak>'
    )


needs_sockets = pytest.mark.skipif(
    not hasattr(socket, "AF_UNIX") or sys.platform == "win32", reason="the sockets of Linux"
)


class Dispatcher:
    """A pretend service: it answers as Speech Dispatcher does and says a
    word each time ``say_word`` is called."""

    VOICES = {
        "espeak-ng": ["Spanish (Spain)\tes\tnone", "Spanish+whisper\tes\twhisper"],
        "rhvoice": ["Alba\tes-ES\tnone"],
        "dummy": ["dummy\tes\tnone"],
    }

    def __init__(self, path):
        self.lines = []
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(path))
        self.server.listen(1)
        self.messages = 0
        self.marks = []
        self.client = None
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _tell(self, *lines):
        self.client.sendall("".join(line + "\r\n" for line in lines).encode())

    def _event(self, code, name, *more):
        self._tell(f"{code}-{self.messages}", f"{code}-7", *(f"{code}-{m}" for m in more),
                   f"{code} {name}")  # fmt: skip

    def _serve(self):
        self.client, _ = self.server.accept()
        module, text = "", False
        for raw in self.client.makefile("rb"):
            line = raw.decode().rstrip("\r\n")
            self.lines.append(line)
            if text:
                if line == ".":
                    text = False
                    self._tell(f"225-{self.messages}", "225 OK MESSAGE QUEUED")
                    self._event("701", "BEGIN")
                else:
                    self.messages += 1
                    self.marks = re.findall(r'<mark name="(\d+)"/>', line)
            elif line == "SPEAK":
                text = True
                self._tell("230 OK RECEIVING DATA")
            elif line == "LIST OUTPUT_MODULES":
                self._tell(*(f"250-{name}" for name in self.VOICES), "250 OK MODULE LIST SENT")
            elif line.startswith("SET SELF OUTPUT_MODULE "):
                module = line.split()[-1]
                self._tell("216 OK OUTPUT MODULE SET")
            elif line == "LIST SYNTHESIS_VOICES":
                self._tell(*(f"249-{voice}" for voice in self.VOICES[module]), "249 OK VOICES SENT")
            elif line == "CANCEL SELF":
                self._event("703", "CANCELED")
                self._tell("210 OK CANCELED")
            elif line == "QUIT":
                return
            else:
                self._tell("208 OK SET")

    def say_word(self):
        self._event("700", "INDEX MARK", self.marks.pop(0))

    def finish(self):
        self._event("702", "END")


@pytest.fixture
def dispatcher(tmp_path):
    # (The path of a socket can only be short.)
    folder = tmp_path if len(str(tmp_path)) < 80 else None
    path = (folder or Path("/tmp")) / f"s{os.getpid()}.sock"
    path.unlink(missing_ok=True)
    service = Dispatcher(path)
    engine = linux_voices.LinuxEngine(path)
    yield service, engine
    engine.close()
    path.unlink(missing_ok=True)


def _until(engine, place):
    until = time.monotonic() + 5
    while (now := engine.poll()).place != place and time.monotonic() < until:
        time.sleep(0.005)
    return now


@needs_sockets
def test_linux_reads_with_the_voices_of_speech_dispatcher(dispatcher):
    service, engine = dispatcher
    found = engine.voices()
    # Without the pretend one nor the disguised ones.
    assert [(v.name, v.language) for v in found] == [("Spanish (Spain)", "es"), ("Alba", "es-ES")]
    engine.speak("Hola, buenas tardes", found[0], 1)
    assert engine.poll().state == SPEAKING
    service.say_word()
    service.say_word()
    now = _until(engine, 6)
    assert (now.place, now.length) == (6, 6)
    service.finish()
    until = time.monotonic() + 5
    while engine.poll().state != DONE and time.monotonic() < until:
        time.sleep(0.005)
    assert engine.poll().state == DONE
    assert "SET SELF SYNTHESIS_VOICE Spanish (Spain)" in service.lines


@needs_sockets
def test_linux_goes_on_from_the_word_where_it_was_paused(dispatcher):
    service, engine = dispatcher
    voice = engine.voices()[1]
    engine.speak("Hola, buenas tardes", voice, 2)
    service.say_word()
    service.say_word()
    _until(engine, 6)
    engine.pause()
    assert engine.poll().state == SPEAKING  # paused is not finished
    engine.resume()
    assert service.marks == ["0", "7"]  # «buenas tardes»
    service.say_word()
    service.say_word()
    assert _until(engine, 13).place == 13
    engine.stop()
    assert engine.poll().state == DONE


@needs_sockets
def test_linux_without_speech_dispatcher_says_so(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.delenv("SPEECHD_ADDRESS", raising=False)
    monkeypatch.setattr(linux_voices.shutil, "which", lambda _name: None)
    with pytest.raises(NotInstalled):
        linux_voices.LinuxEngine()


@needs_sockets
def test_linux_says_so_when_the_service_goes_away(dispatcher):
    service, engine = dispatcher
    voice = engine.voices()[0]
    engine.speak("Hola", voice, 1)
    service.client.shutdown(socket.SHUT_RDWR)
    with pytest.raises(VoiceError):
        for _ in range(100):
            engine.poll()
            time.sleep(0.01)
