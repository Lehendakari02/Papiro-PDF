"""The voices of the computer, the same way on Windows, Mac and Linux (task V.4).

Every system brings its own voices and they speak inside the computer: the
text is never sent anywhere. Each one is reached by its own module
(``windows_voices``, ``mac_voices``, ``linux_voices``), whose engine has:

- ``voices()``: the voices there are;
- ``speak(text, voice, speed)``: begin to say a text, instead of the one before;
- ``pause()``, ``resume()`` and ``stop()``;
- ``poll()``: whether it is still speaking, and in which word;
- ``close()``.

An engine is always used from the same thread (see ``speaking``).
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from dataclasses import dataclass

SPEAKING, DONE = "speaking", "done"


class VoiceError(Exception):
    """The system could not speak. The message is for the error report."""


class NotInstalled(VoiceError):
    """The part of the system that speaks is not there (only on Linux)."""


class NoSound(VoiceError):
    """There are voices but nowhere to hear them: no speakers, or they are off."""


@dataclass(frozen=True)
class Voice:
    """One voice of the computer."""

    id: str
    name: str
    language: str  # «es-ES»
    quality: int = 0  # 1 and 2: the better ones a Mac can download

    @property
    def base(self) -> str:
        """Its language without the country: «es»."""
        return base_of(self.language)


@dataclass(frozen=True)
class Progress:
    """Where the voice is: the word that begins at ``place`` of the text."""

    state: str
    place: int | None = None
    length: int = 0


def base_of(language: str) -> str:
    return language.replace("_", "-").split("-")[0].lower()


def make_engine():
    """The voices of this system, or None if it has none that can be used."""
    if sys.platform == "win32":
        from app.core import windows_voices as here
    elif sys.platform == "darwin":
        from app.core import mac_voices as here
    else:
        from app.core import linux_voices as here
    return here.make_engine()


# ---- which voice reads a text ----------------------------------------------------

# When there is no voice for a language, the nearest one that reads it so that
# it is understood.
_NEAREST = {
    "ca": ("es",),
    "gl": ("es", "pt"),
    "eu": ("es",),
    "pt": ("gl", "es"),
    "es": ("gl", "ca"),
}


def choose(
    voices: Iterable[Voice],
    language: str | None,
    chosen: dict[str, str] | None = None,
    locale: str = "",
) -> Voice | None:
    """The voice to read a text in ``language``.

    The one the person chose for that language; otherwise one of it (first of
    the country of ``locale``, and the best); otherwise the nearest language.
    None: no voice at all.
    """
    voices = list(voices)
    if not voices:
        return None
    wanted = base_of(language or locale or "")
    kept = (chosen or {}).get(wanted)
    for voice in voices:
        if voice.id == kept:
            return voice

    def worth(voice: Voice) -> tuple:
        here = voice.language.replace("_", "-").lower() == locale.replace("_", "-").lower()
        home = voice.language.replace("_", "-").upper() in _HOME
        return (here, home, voice.quality)

    for base in (wanted, *_NEAREST.get(wanted, ()), base_of(locale), "en"):
        same = [voice for voice in voices if voice.base == base]
        if same:
            return max(same, key=worth)  # the first of the best ones
    return voices[0]


# Of a language spoken in many countries, the voices taken first when the
# computer is in none of them.
_HOME = {"ES-ES", "EN-US", "FR-FR", "DE-DE", "IT-IT", "PT-PT", "CA-ES", "GL-ES", "EU-ES"}


def speaks(voice: Voice | None, language: str | None) -> bool:
    """Whether a voice is of the language of the text."""
    return voice is not None and (not language or voice.base == base_of(language))
