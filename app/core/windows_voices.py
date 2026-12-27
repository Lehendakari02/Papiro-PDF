"""Bridge to the voices of Windows, to read aloud (task V.4).

Windows brings voices for the languages added in Settings → Time and language,
and they speak without internet. They are reached through SAPI, the speech
interface every Windows has, called here with ctypes (as ``windows_spelling``
does), so nothing has to be installed.

Windows keeps its voices in two places: the classic ones and the newer ones
(«OneCore», those of the Narrator, where most languages only have theirs).
SAPI can speak with both; the ones that are in both places are shown once.

The engine is used from one thread only (see ``speaking``). It is never asked
to call back: while it speaks, ``poll`` asks it where it is.

Everything here works only on Windows. Elsewhere ``make_engine()`` is None.
"""

from __future__ import annotations

import ctypes
import math
import re
import sys

from app.core.voices import DONE, SPEAKING, NoSound, Progress, Voice, VoiceError
from app.core.windows_spelling import _call, _guid, _release

_CLSID_VOICE = "{96749377-3391-11D2-9EE3-00C04F797396}"
_IID_VOICE = "{6C44DF74-72B9-4992-A1EC-EF996E0422D4}"
_CLSID_CATEGORY = "{A910187F-0C7A-45AC-92CC-59EDAFB77B53}"
_IID_CATEGORY = "{2D3D3845-39AF-4850-BBF9-40B49780011D}"
_CLSCTX_ALL = 0x17
_COINIT_MULTITHREADED = 0x0
_S_OK = 0

# The two places where Windows keeps voices, the newer one first.
CATEGORIES = (
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices",
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices",
)

# Places of the functions in each interface.
_KEY_GET_STRING = 6  # ISpDataKey
_KEY_OPEN = 9
_TOKEN_GET_ID = 16  # ISpObjectToken
_CATEGORY_SET_ID = 15  # ISpObjectTokenCategory
_CATEGORY_ENUM = 18
_ENUM_NEXT = 3  # IEnumSpObjectTokens
_VOICE_PAUSE = 16  # ISpVoice
_VOICE_RESUME = 17
_VOICE_SET_VOICE = 18
_VOICE_SPEAK = 20
_VOICE_STATUS = 22
_VOICE_SET_RATE = 28

_ASYNC, _PURGE, _NOT_XML = 0x1, 0x2, 0x10
_RUN_DONE = 1

_MOST_VOICES = 200


class _Status(ctypes.Structure):
    """SPVOICESTATUS."""

    _fields_ = [
        ("current_stream", ctypes.c_ulong),
        ("last_stream", ctypes.c_ulong),
        ("last_result", ctypes.c_long),
        ("running", ctypes.c_ulong),
        ("word_start", ctypes.c_ulong),
        ("word_length", ctypes.c_ulong),
        ("sentence_start", ctypes.c_ulong),
        ("sentence_length", ctypes.c_ulong),
        ("bookmark", ctypes.c_long),
        ("phoneme", ctypes.c_wchar),
        ("viseme", ctypes.c_int),
        ("reserved1", ctypes.c_ulong),
        ("reserved2", ctypes.c_ulong),
    ]


def rate_for(speed: float) -> int:
    """The rate of SAPI (-10 to 10) for a speed (1: normal; 2: twice as fast).

    Each step is the tenth root of three: 10 is three times as fast."""
    return max(-10, min(10, round(10 * math.log(max(speed, 0.01), 3))))


def language_of(codes: str) -> str:
    """The language (``es-ES``) of the codes SAPI gives (``C0A``, ``409;9``)."""
    first = codes.split(";")[0].strip()
    try:
        number = int(first, 16)
    except ValueError:
        return ""
    if sys.platform != "win32":
        return ""
    name = ctypes.create_unicode_buffer(85)
    if ctypes.windll.kernel32.LCIDToLocaleName(number, name, len(name), 0):
        return name.value
    return ""


def short_name(description: str) -> str:
    """«Microsoft Helena Desktop - Spanish (Spain)» is «Helena»."""
    name = description.split(" - ")[0].strip()
    name = re.sub(r"^Microsoft\s+(?=\S)", "", name)
    return re.sub(r"\s+(Desktop|Mobile)$", "", name)


# What SAPI answers when there is nowhere to hear it: nothing found, the device
# busy, not supported or not there; and every error of the sound of Windows
# (0x8889…): unplugged, taken by another program…
_NO_SOUND = {0x8004503A, 0x80045006, 0x80045007, 0x80070490}
_SOUND_OF_WINDOWS = 0x8889


def error_of(result: int) -> VoiceError:
    """The error for what SAPI answered."""
    code = result & 0xFFFFFFFF
    if code in _NO_SOUND or code >> 16 == _SOUND_OF_WINDOWS:
        return NoSound(f"SAPI said {code:08X}")
    return VoiceError(f"SAPI said {code:08X}")


class WindowsEngine:
    """SAPI, with the voices of this Windows."""

    def __init__(self) -> None:
        self._ole32 = ctypes.windll.ole32
        self._ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        self._ole32.CoInitializeEx(None, _COINIT_MULTITHREADED)
        self._voice = self._create(_CLSID_VOICE, _IID_VOICE)
        if not self._voice:
            raise VoiceError("SAPI is missing")
        self._tokens: dict[str, list[int]] = {}  # voice id: its tokens, the best first
        self._chosen = ""
        self._paused = False
        self._stream = 0

    def _create(self, clsid: str, iid: str) -> int | None:
        out = ctypes.c_void_p()
        wanted, face = _guid(clsid), _guid(iid)
        result = self._ole32.CoCreateInstance(
            ctypes.byref(wanted), None, _CLSCTX_ALL, ctypes.byref(face), ctypes.byref(out)
        )
        return out.value if result == _S_OK else None

    # ---- the voices --------------------------------------------------------------

    def voices(self) -> list[Voice]:
        for tokens in self._tokens.values():
            for token in tokens:
                _release(token)
        self._tokens.clear()
        self._chosen = ""
        found: dict[tuple[str, str], Voice] = {}
        for category in CATEGORIES:
            for token in self._tokens_in(category):
                name = short_name(self._string(token, None))
                language = self._language(token)
                if not name or not language:
                    _release(token)
                    continue
                voice = found.get((name, language))
                if voice is None:
                    voice = Voice(self._id(token) or f"{name} {language}", name, language)
                    found[(name, language)] = voice
                self._tokens.setdefault(voice.id, []).append(token)
        return list(found.values())

    def _tokens_in(self, category: str) -> list[int]:
        holder = self._create(_CLSID_CATEGORY, _IID_CATEGORY)
        if not holder:
            return []
        tokens: list[int] = []
        listed = ctypes.c_void_p()
        try:
            result = _call(
                holder,
                _CATEGORY_SET_ID,
                category,
                0,
                argtypes=(ctypes.c_wchar_p, ctypes.c_int),
            )
            if result != _S_OK:
                return []
            result = _call(
                holder,
                _CATEGORY_ENUM,
                None,
                None,
                ctypes.byref(listed),
                argtypes=(ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p),
            )
            if result != _S_OK or not listed.value:
                return []
            while len(tokens) < _MOST_VOICES:
                token, fetched = ctypes.c_void_p(), ctypes.c_ulong(0)
                result = _call(
                    listed.value,
                    _ENUM_NEXT,
                    1,
                    ctypes.byref(token),
                    ctypes.byref(fetched),
                    argtypes=(ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p),
                )
                if result != _S_OK or not token.value:
                    break
                tokens.append(token.value)
        finally:
            _release(listed.value)
            _release(holder)
        return tokens

    def _taken(self, out: ctypes.c_void_p) -> str:
        """The text Windows left at ``out`` (and let it go)."""
        if not out.value:
            return ""
        text = ctypes.wstring_at(out.value)
        self._ole32.CoTaskMemFree(out)
        return text

    def _string(self, key: int, name: str | None) -> str:
        out = ctypes.c_void_p()
        result = _call(
            key,
            _KEY_GET_STRING,
            name,
            ctypes.byref(out),
            argtypes=(ctypes.c_wchar_p, ctypes.c_void_p),
        )
        return self._taken(out) if result == _S_OK else ""

    def _id(self, token: int) -> str:
        out = ctypes.c_void_p()
        result = _call(token, _TOKEN_GET_ID, ctypes.byref(out), argtypes=(ctypes.c_void_p,))
        return self._taken(out) if result == _S_OK else ""

    def _language(self, token: int) -> str:
        out = ctypes.c_void_p()
        result = _call(
            token,
            _KEY_OPEN,
            "Attributes",
            ctypes.byref(out),
            argtypes=(ctypes.c_wchar_p, ctypes.c_void_p),
        )
        if result != _S_OK or not out.value:
            return ""
        try:
            return language_of(self._string(out.value, "Language"))
        finally:
            _release(out.value)

    # ---- speaking ------------------------------------------------------------------

    def speak(self, text: str, voice: Voice, speed: float) -> None:
        self.stop()
        if voice.id != self._chosen:
            for token in self._tokens.get(voice.id, ()):
                if _call(self._voice, _VOICE_SET_VOICE, token, argtypes=(ctypes.c_void_p,)) >= 0:
                    self._chosen = voice.id
                    break
            else:
                raise VoiceError(f"Windows cannot use the voice {voice.name}")
        _call(self._voice, _VOICE_SET_RATE, rate_for(speed), argtypes=(ctypes.c_long,))
        stream = ctypes.c_ulong(0)
        result = _call(
            self._voice,
            _VOICE_SPEAK,
            text,
            _ASYNC | _NOT_XML,
            ctypes.byref(stream),
            argtypes=(ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_void_p),
        )
        if result < 0:
            raise error_of(result)
        self._stream = stream.value

    def pause(self) -> None:
        if not self._paused:
            self._paused = True
            _call(self._voice, _VOICE_PAUSE)

    def resume(self) -> None:
        if self._paused:
            self._paused = False
            _call(self._voice, _VOICE_RESUME)

    def stop(self) -> None:
        # What is waiting goes first: a voice paused with words left would say them.
        _call(
            self._voice,
            _VOICE_SPEAK,
            None,
            _ASYNC | _PURGE,
            None,
            argtypes=(ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_void_p),
        )
        self.resume()

    def poll(self) -> Progress:
        status = _Status()
        result = _call(
            self._voice,
            _VOICE_STATUS,
            ctypes.byref(status),
            None,
            argtypes=(ctypes.c_void_p, ctypes.c_void_p),
        )
        if result < 0:
            raise error_of(result)
        if status.last_result < 0:
            raise error_of(status.last_result)
        if status.running == _RUN_DONE:
            return Progress(DONE)
        if status.current_stream != self._stream or not status.word_length:
            return Progress(SPEAKING)
        return Progress(SPEAKING, status.word_start, status.word_length)

    def close(self) -> None:
        self.stop()
        for tokens in self._tokens.values():
            for token in tokens:
                _release(token)
        self._tokens.clear()
        _release(self._voice)
        self._voice = None
        self._ole32.CoUninitialize()


def make_engine() -> WindowsEngine | None:
    if sys.platform != "win32":
        return None
    return WindowsEngine()
