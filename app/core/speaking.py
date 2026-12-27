"""The voice at work: it speaks in a thread of its own (task V.4).

The voices of a system may take a second to begin or to be listed, so the
window never waits for them: it leaves an order here and goes on. What the
voice does is told back through ``told(what, ticket, value)``, called from the
thread of the voice:

- ``VOICES``: the voices of the computer (``value``: the list);
- ``WORD``: it is in the word at ``value`` = (place, length) of the text;
- ``FINISHED``: it has said the whole text;
- ``FAILED``: it could not speak (``value``: the ``VoiceError``).

``ticket`` is the number ``speak`` gave: what is told about a text that is not
the last one asked for is old news.
"""

from __future__ import annotations

import contextlib
import queue
import threading
from collections.abc import Callable

from app.core import voices
from app.core.voices import DONE, Voice, VoiceError

VOICES, WORD, FINISHED, FAILED = "voices", "word", "finished", "failed"

LOOK_EVERY_S = 0.04  # how often the voice is asked where it is


class Speaker:
    """Says texts, one at a time, without making anybody wait."""

    def __init__(
        self,
        told: Callable[[str, int, object], None],
        make_engine: Callable[[], object | None] = voices.make_engine,
    ) -> None:
        self._told = told
        self._make_engine = make_engine
        self._orders: queue.Queue = queue.Queue()
        self._ticket = 0
        self._thread: threading.Thread | None = None

    # ---- orders (from the window) --------------------------------------------------

    def want_voices(self) -> None:
        """List the voices again (the person may have added one)."""
        self._order("voices")

    def speak(self, text: str, voice: Voice, speed: float) -> int:
        """Say a text, instead of what was being said. Its number."""
        self._ticket += 1
        self._order("speak", self._ticket, text, voice, speed)
        return self._ticket

    def pause(self) -> None:
        self._order("pause")

    def resume(self) -> None:
        self._order("resume")

    def stop(self) -> None:
        self._ticket += 1  # nothing more is wanted of what was being said
        self._order("stop")

    def close(self, wait: float = 2.0) -> None:
        """Be quiet and let the voices go."""
        thread, self._thread = self._thread, None
        if thread is not None:
            self._ticket += 1
            self._orders.put(("close",))
            thread.join(wait)

    def _order(self, *order) -> None:
        if self._thread is None:
            if order[0] in ("pause", "resume", "stop"):
                return  # nothing is being said
            self._orders = queue.Queue()
            self._thread = threading.Thread(
                target=self._work, args=(self._orders,), name="voice", daemon=True
            )
            self._thread.start()
        self._orders.put(order)

    # ---- the thread of the voice -----------------------------------------------------

    def _work(self, orders: queue.Queue) -> None:
        engine = None
        saying = 0  # the ticket of what is being said (0: nothing)
        paused = False
        last = None
        while True:
            try:
                order = orders.get(timeout=LOOK_EVERY_S if saying and not paused else None)
            except queue.Empty:
                order = None
            ticket = saying
            try:
                if order is None:
                    now = engine.poll()
                    if now.place is not None and (now.place, now.length) != last:
                        last = (now.place, now.length)
                        self._told(WORD, saying, last)
                    if now.state == DONE:
                        ticket, saying = saying, 0
                        self._told(FINISHED, ticket, None)
                    continue
                kind = order[0]
                if kind == "close":
                    break
                if kind == "speak":
                    ticket = order[1]
                if engine is None and kind in ("voices", "speak"):
                    engine = self._make_engine()
                    if engine is None:
                        raise VoiceError("this system has no voices")
                    if kind == "speak":
                        engine.voices()  # it speaks only with those it has listed
                if kind == "voices":
                    self._told(VOICES, 0, engine.voices())
                elif kind == "speak":
                    _kind, _ticket, text, voice, speed = order
                    saying, paused, last = 0, False, None
                    if ticket != self._ticket:
                        engine.stop()  # another one is already waiting
                        continue
                    engine.speak(text, voice, speed)
                    saying = ticket
                elif kind == "pause" and saying and not paused:
                    engine.pause()
                    paused = True
                elif kind == "resume" and saying and paused:
                    engine.resume()
                    paused = False
                elif kind == "stop" and engine is not None:
                    saying, paused = 0, False
                    engine.stop()
            except (VoiceError, OSError) as error:
                saying, paused = 0, False
                engine = self._let_go(engine)  # the next order begins from the start
                if not isinstance(error, VoiceError):
                    error = VoiceError(str(error))
                self._told(FAILED, ticket, error)
        self._let_go(engine)

    @staticmethod
    def _let_go(engine) -> None:
        if engine is not None:
            with contextlib.suppress(VoiceError, OSError):  # it had already gone
                engine.close()
