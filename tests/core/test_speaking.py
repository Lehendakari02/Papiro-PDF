"""Tests for the thread of the voice (task V.4), with a pretend engine."""

import re
import threading
import time

import pytest

from app.core import speaking
from app.core.speaking import FAILED, FINISHED, VOICES, WORD, Speaker
from app.core.voices import DONE, SPEAKING, NoSound, Progress, Voice

VOICE = Voice("helena", "Helena", "es-ES")


class FakeEngine:
    """Says a word every time it is asked, unless it is held."""

    def __init__(self):
        self.did = []
        self.words = []
        self.hold = threading.Event()
        self.fail = None
        self.threads = set()

    def voices(self):
        self.threads.add(threading.get_ident())
        return [VOICE]

    def speak(self, text, voice, speed):
        if self.fail:
            raise self.fail
        self.did.append(("speak", text, voice.id, speed))
        self.words = [(m.start(), len(m.group())) for m in re.finditer(r"\S+", text)]

    def pause(self):
        self.did.append("pause")

    def resume(self):
        self.did.append("resume")

    def stop(self):
        self.did.append("stop")
        self.words = []

    def poll(self):
        if self.hold.is_set():
            return Progress(SPEAKING)
        if not self.words:
            return Progress(DONE)
        return Progress(SPEAKING, *self.words.pop(0))

    def close(self):
        self.did.append("close")


@pytest.fixture
def talk(monkeypatch):
    monkeypatch.setattr(speaking, "LOOK_EVERY_S", 0.002)
    engine, told = FakeEngine(), []
    speaker = Speaker(lambda *what: told.append(what), lambda: engine)
    yield speaker, engine, told
    speaker.close()


def until(ready):
    limit = time.monotonic() + 5
    while not ready():
        assert time.monotonic() < limit
        time.sleep(0.002)


def test_it_tells_the_voices_each_word_and_the_end(talk):
    speaker, engine, told = talk
    speaker.want_voices()
    ticket = speaker.speak("Hola y adiós", VOICE, 1.5)
    until(lambda: (FINISHED, ticket, None) in told)
    assert told == [
        (VOICES, 0, [VOICE]),
        (WORD, ticket, (0, 4)),
        (WORD, ticket, (5, 1)),
        (WORD, ticket, (7, 5)),
        (FINISHED, ticket, None),
    ]
    assert engine.did[0] == ("speak", "Hola y adiós", "helena", 1.5)
    assert engine.threads != {threading.get_ident()}  # never in the window's


def test_paused_it_says_nothing_until_it_goes_on(talk):
    speaker, engine, told = talk
    engine.hold.set()
    ticket = speaker.speak("Hola", VOICE, 1)
    speaker.pause()
    until(lambda: "pause" in engine.did)
    engine.hold.clear()
    time.sleep(0.05)
    assert not told
    speaker.resume()
    until(lambda: (FINISHED, ticket, None) in told)


def test_another_text_takes_the_place_of_the_first(talk):
    speaker, engine, told = talk
    engine.hold.set()
    speaker.speak("Uno", VOICE, 1)
    second = speaker.speak("Dos", VOICE, 1)
    engine.hold.clear()
    until(lambda: (FINISHED, second, None) in told)
    assert {ticket for _what, ticket, _value in told} == {second}


def test_a_failure_is_told_and_the_next_text_begins_again(talk):
    speaker, engine, told = talk
    engine.fail = NoSound("no speakers")
    ticket = speaker.speak("Hola", VOICE, 1)
    until(lambda: told)
    assert told[0][:2] == (FAILED, ticket)
    assert isinstance(told[0][2], NoSound)
    assert engine.did == ["close"]
    engine.fail = None
    again = speaker.speak("Hola", VOICE, 1)
    until(lambda: (FINISHED, again, None) in told)


def test_a_system_without_voices_is_told():
    told = []
    speaker = Speaker(lambda *what: told.append(what), lambda: None)
    speaker.want_voices()
    until(lambda: told)
    assert told[0][0] == FAILED
    speaker.close()


def test_closing_lets_the_voice_go(talk):
    speaker, engine, _told = talk
    speaker.pause()  # nothing is being said: nothing begins
    assert speaker._thread is None
    engine.hold.set()
    speaker.speak("Hola", VOICE, 1)
    speaker.close()
    assert engine.did[-1] == "close"
