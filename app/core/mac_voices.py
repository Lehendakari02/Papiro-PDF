"""Bridge to the voices of the Mac, to read aloud (task V.4).

macOS brings voices for many languages (Mónica, Jorge…), the ones «Contenido
leído» uses, and they speak without internet. They are reached through
AVFoundation (``AVSpeechSynthesizer``) with the Objective-C runtime and
ctypes, as ``mac_spelling`` does: nothing has to be installed.

The Mac says each word as it begins it, through a small object made here that
only takes note of it; ``poll`` then tells where the voice is.

Everything here works only on a Mac. Elsewhere ``make_engine()`` is None.
"""

from __future__ import annotations

import ctypes
import sys

from app.core.voices import DONE, SPEAKING, Progress, Voice, VoiceError

_NORMAL_RATE = 0.5  # AVSpeechUtteranceDefaultSpeechRate
_IMMEDIATE = 0  # AVSpeechBoundaryImmediate

# The rate of the Mac (0 to 1) is not a speed: these pairs (speed, rate) were
# measured on macOS 15; what is between two of them is worked out.
RATES = (
    (0.5, 0.1),
    (0.7, 0.25),
    (1.0, 0.5),
    (1.35, 0.55),
    (1.65, 0.6),
    (2.25, 0.7),
    (3.0, 0.82),
)


def rate_for(speed: float) -> float:
    """The rate of the Mac for a speed (1: normal; 2: twice as fast)."""
    if speed <= RATES[0][0]:
        return RATES[0][1]
    for (slow, low), (fast, high) in zip(RATES, RATES[1:], strict=False):
        if speed <= fast:
            return low + (high - low) * (speed - slow) / (fast - slow)
    return RATES[-1][1]


def quality_of(name: str, quality: int) -> int | None:
    """How good a voice is, by its identifier and the quality the Mac says (1 to
    3). The Mac also lists robotic voices for screen readers («eloquence»),
    offered after the others, and joke voices (Bells, Bubbles…): None."""
    if name.startswith("com.apple.speech.synthesis.voice."):
        return None
    if ".eloquence." in name:
        return -2
    if ".siri_" in name:
        return -1
    return max(0, quality - 1)


# What the Mac calls at each word: (self, selector, synthesizer, place, length,
# utterance). The range travels as two whole numbers, as its struct does.
_AT_WORD = ctypes.CFUNCTYPE(
    None,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_ulong,
    ctypes.c_ulong,
    ctypes.c_void_p,
)
_AT_END = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_LISTENER = b"PapiroPDFVoiceListener"

_listening: MacEngine | None = None  # the engine that is told of each word


@_AT_WORD
def _word(_self, _selector, _synthesizer, place, length, utterance) -> None:
    if _listening is not None and utterance == _listening.utterance:
        _listening.place = (place, length)


@_AT_END
def _finished(_self, _selector, _synthesizer, utterance) -> None:
    if _listening is not None and utterance == _listening.utterance:
        _listening.finished = True


class MacEngine:
    """AVSpeechSynthesizer, with the voices of this Mac."""

    def __init__(self) -> None:
        global _listening
        from app.core.mac_spelling import _get_runtime

        self._runtime = _get_runtime()
        if self._runtime is None:
            raise VoiceError("AppKit is missing")
        ctypes.CDLL("/System/Library/Frameworks/AVFoundation.framework/AVFoundation")
        self._objc = self._runtime.objc
        self._voice_class = self._objc.objc_getClass(b"AVSpeechSynthesisVoice")
        self._utterance_class = self._objc.objc_getClass(b"AVSpeechUtterance")
        synthesizer_class = self._objc.objc_getClass(b"AVSpeechSynthesizer")
        if not (self._voice_class and self._utterance_class and synthesizer_class):
            raise VoiceError("AVSpeechSynthesizer is missing")
        self._synthesizer = self._send(synthesizer_class, "new")
        self._listener = self._send(self._listener_class(), "new")
        self._send(
            self._synthesizer, "setDelegate:", self._listener, argtypes=(ctypes.c_void_p,)
        )
        self.utterance: int | None = None
        self.place: tuple[int, int] | None = None
        self.finished = False
        self._begun = False
        self._waited = 0
        _listening = self

    def _send(self, target, name: str, *args, **kinds):
        return self._runtime.send(target, name, *args, **kinds)

    def _listener_class(self) -> int:
        made = self._objc.objc_getClass(_LISTENER)
        if made:
            return made
        self._objc.objc_allocateClassPair.restype = ctypes.c_void_p
        self._objc.objc_allocateClassPair.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        self._objc.class_addMethod.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
        ]
        self._objc.objc_registerClassPair.argtypes = [ctypes.c_void_p]
        parent = self._objc.objc_getClass(b"NSObject")
        made = self._objc.objc_allocateClassPair(parent, _LISTENER, 0)
        for name, function, kinds in (
            (
                b"speechSynthesizer:willSpeakRangeOfSpeechString:utterance:",
                _word,
                b"v@:@{_NSRange=QQ}@",
            ),
            (b"speechSynthesizer:didFinishSpeechUtterance:", _finished, b"v@:@@"),
        ):
            self._objc.class_addMethod(
                made,
                self._objc.sel_registerName(name),
                ctypes.cast(function, ctypes.c_void_p),
                kinds,
            )
        self._objc.objc_registerClassPair(made)
        return made

    # ---- the voices --------------------------------------------------------------

    def voices(self) -> list[Voice]:
        pool = self._objc.objc_autoreleasePoolPush()
        try:
            listed = self._send(self._voice_class, "speechVoices")
            count = self._send(listed, "count", restype=ctypes.c_ulong) if listed else 0
            found = []
            for index in range(count):
                item = self._send(listed, "objectAtIndex:", index, argtypes=(ctypes.c_ulong,))
                name = self._runtime.python_text(self._send(item, "identifier"))
                quality = quality_of(name, self._send(item, "quality", restype=ctypes.c_long))
                if quality is None:
                    continue
                found.append(
                    Voice(
                        name,
                        self._runtime.python_text(self._send(item, "name")),
                        self._runtime.python_text(self._send(item, "language")),
                        quality=quality,
                    )
                )
            return found
        finally:
            self._objc.objc_autoreleasePoolPop(pool)

    # ---- speaking ------------------------------------------------------------------

    def speak(self, text: str, voice: Voice, speed: float) -> None:
        self.stop()
        pool = self._objc.objc_autoreleasePoolPush()
        try:
            chosen = self._send(
                self._voice_class,
                "voiceWithIdentifier:",
                self._runtime.text(voice.id),
                argtypes=(ctypes.c_void_p,),
            )
            if not chosen:
                raise VoiceError(f"the Mac cannot use the voice {voice.name}")
            utterance = self._send(self._utterance_class, "alloc")
            utterance = self._send(
                utterance,
                "initWithString:",
                self._runtime.text(text),
                argtypes=(ctypes.c_void_p,),
            )
            self._send(utterance, "setVoice:", chosen, argtypes=(ctypes.c_void_p,))
            self._send(utterance, "setRate:", rate_for(speed), argtypes=(ctypes.c_float,))
            self._forget_utterance()
            self.utterance = utterance
            self.place, self.finished, self._begun, self._waited = None, False, False, 0
            self._send(
                self._synthesizer, "speakUtterance:", utterance, argtypes=(ctypes.c_void_p,)
            )
        finally:
            self._objc.objc_autoreleasePoolPop(pool)

    def _forget_utterance(self) -> None:
        if self.utterance:
            old, self.utterance = self.utterance, None
            self._send(old, "release", restype=None)

    def pause(self) -> None:
        self._at_once("pauseSpeakingAtBoundary:")

    def resume(self) -> None:
        self._send(self._synthesizer, "continueSpeaking", restype=ctypes.c_bool)

    def stop(self) -> None:
        self._at_once("stopSpeakingAtBoundary:")

    def _at_once(self, name: str) -> None:
        self._send(
            self._synthesizer,
            name,
            _IMMEDIATE,
            argtypes=(ctypes.c_long,),
            restype=ctypes.c_bool,
        )

    def poll(self) -> Progress:
        speaking = self._send(self._synthesizer, "isSpeaking", restype=ctypes.c_bool)
        if speaking:
            self._begun = True
        elif not self.finished and not self._begun:
            self._waited += 1  # it takes a moment to begin
            if self._waited > 200:
                raise VoiceError("the Mac did not begin to speak")
            return Progress(SPEAKING)
        if self.finished or not speaking:
            return Progress(DONE)
        return Progress(SPEAKING, *self.place) if self.place else Progress(SPEAKING)

    def close(self) -> None:
        global _listening
        self.stop()
        _listening = None
        self._send(self._synthesizer, "setDelegate:", None, argtypes=(ctypes.c_void_p,))
        self._forget_utterance()
        self._send(self._synthesizer, "release", restype=None)
        self._send(self._listener, "release", restype=None)


def make_engine() -> MacEngine | None:
    if sys.platform != "darwin":
        return None
    return MacEngine()
