"""«Leer en voz alta»: the bar of the voice, under the pages (task V.4).

The voices are those of the computer: the text is never sent anywhere
(``app.core.voices``). What is read, and in what order, is worked out by
``app.core.read_aloud``; the voice speaks in its own thread
(``app.core.speaking``). This bar joins the two: it starts, pauses and skips,
marks on the page the sentence and the word being said and, if something is
missing (a voice, the speakers, the text of a scanned page), says so and how
to put it right.

It is one for the whole window and goes on reading its document while the
person looks at another one.
"""

from __future__ import annotations

import contextlib

from PySide6.QtCore import QLocale, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core import i18n, read_aloud, speaking, voices
from app.core.read_aloud import Place, Script
from app.core.search import PageText
from app.core.settings import Settings
from app.core.translation import LANGUAGES, detect_language
from app.ui import icons

LETTERS_WAIT_MS = 20_000  # a page whose letters do not come is passed over
EMPTY_AT_START = 3  # pages without text passed over before saying there is none
EMPTY_IN_A_ROW = 50

OFF, READING, PAUSED = "off", "reading", "paused"

RECOGNISE, HOW_TO, AGAIN = "recognise", "how_to", "again"


def language_name(code: str) -> str:
    """The name of a language: in the language of the interface if it is one of
    those of «Traducir»; otherwise, in itself («Polski»)."""
    base = voices.base_of(code)
    if base in LANGUAGES:
        return i18n.tr(LANGUAGES[base])
    locale = QLocale(code.replace("-", "_"))
    name = locale.nativeLanguageName() if locale.language() != QLocale.Language.C else ""
    name = name.split("(")[0].strip()
    return name[:1].upper() + name[1:] if name else code


def country_name(code: str) -> str:
    parts = code.replace("_", "-").split("-")
    if len(parts) < 2:
        return ""
    locale = QLocale("_".join(parts))
    return locale.nativeTerritoryName() if locale.language() != QLocale.Language.C else ""


class _Bridge(QObject):
    """Carries what the thread of the voice says to the window."""

    told = Signal(str, int, object)


class ReadAloudBar(QFrame):
    """The controls of the voice, and what makes it go on."""

    closed = Signal()
    state_changed = Signal()
    recognise_wanted = Signal(object)  # the view whose pages have no text
    help_wanted = Signal()
    show_wanted = Signal(object)  # bring this view to the front
    went_wrong = Signal(object)  # the voice failed: for «Copiar informe de error»

    def __init__(
        self, settings: Settings, parent: QWidget | None = None, speaker=None, locale: str = ""
    ) -> None:
        super().__init__(parent)
        self.setObjectName("readAloudBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAccessibleName(self.tr("Leer en voz alta"))
        self.settings = settings
        self.locale = locale or QLocale.system().name()
        self._bridge = _Bridge(self)
        self._bridge.told.connect(self._told, Qt.ConnectionType.QueuedConnection)
        self.speaker = speaker or speaking.Speaker(self._bridge.told.emit)
        self.view = None
        self.state = OFF
        self.script: Script | None = None
        self.place = Place(0)
        self.voices: list[voices.Voice] | None = None  # None: not listed yet
        self.voice: voices.Voice | None = None
        self.message = ""
        self._language: str | None = None  # of the document
        self._passage = None  # what is being said
        self._begun_at = 0  # where in it the voice began
        self._stop_at = 0
        self._ticket = 0
        self._stale_voice = False  # paused, and then another speed or voice
        self._start = None  # how to find where to begin, until the letters come
        self._waiting_for = -1  # the page whose letters are waited for
        self._backwards = False  # looking for the last paragraph of the page
        self._empty = 0  # pages without text passed over in a row
        self._read_any = False
        self._told_nearest = ""  # the language whose lack of voice has been said
        self._recognisable = False

        self._build()
        self._wait_timer = QTimer(self)
        self._wait_timer.setSingleShot(True)
        self._wait_timer.setInterval(LETTERS_WAIT_MS)
        self._wait_timer.timeout.connect(self._letters_did_not_come)
        shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.close_bar)
        self.hide()

    def _button(self, icon: str, name: str, tip: str, size: int = 20) -> QToolButton:
        button = QToolButton()
        button.setObjectName("iconButton")
        button.setIcon(icons.icon(icon))
        button.setIconSize(QSize(size, size))
        button.setMinimumSize(36, 36)
        button.setAccessibleName(name)
        button.setToolTip(tip)
        return button

    def _build(self) -> None:
        self.previous_button = self._button(
            "previous_paragraph",
            self.tr("Párrafo anterior"),
            self.tr("Volver al principio del párrafo; otra vez, al anterior"),
        )
        self.play_button = self._button("pause", "", "", 24)
        self.next_button = self._button(
            "next_paragraph", self.tr("Párrafo siguiente"), self.tr("Saltar al párrafo siguiente")
        )
        self.where_button = QPushButton()
        self.where_button.setObjectName("linkButton")
        self.where_button.setFlat(True)
        self.where_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.where_button.setToolTip(self.tr("Ir a donde va la voz"))
        self.speed_box = QComboBox()
        self.speed_box.setAccessibleName(self.tr("Velocidad de la voz"))
        self.speed_box.setToolTip(self.tr("Lo deprisa que lee"))
        for speed in read_aloud.SPEEDS:
            self.speed_box.addItem(f"{QLocale().toString(speed, 'g', 3)}×", speed)
        self.speed_box.setCurrentIndex(self.speed_box.findData(self._kept_speed()))
        self.voice_box = QComboBox()
        self.voice_box.setAccessibleName(self.tr("Voz"))
        self.voice_box.setToolTip(
            self.tr("La voz que lee. Son las de tu ordenador; se recuerda una para cada idioma.")
        )
        self.voice_box.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.voice_box.setMinimumContentsLength(16)
        self.voice_box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.voice_box.view().setMinimumWidth(260)
        self.speed_label = QLabel(self.tr("Velocidad:"))
        self.voice_label = QLabel(self.tr("Voz:"))
        self.close_button = self._button(
            "close", self.tr("Dejar de leer en voz alta"), self.tr("Dejar de leer (Esc)")
        )
        self.note = QLabel()
        self.note.setObjectName("readAloudNote")
        self.note.setWordWrap(True)
        self.note.hide()
        self.note_button = QPushButton()
        self.note_button.hide()

        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(self.previous_button)
        row.addWidget(self.play_button)
        row.addWidget(self.next_button)
        row.addSpacing(8)
        row.addWidget(self.where_button)
        row.addStretch(1)
        row.addWidget(self.speed_label)
        row.addWidget(self.speed_box)
        row.addSpacing(8)
        row.addWidget(self.voice_label)
        row.addWidget(self.voice_box)
        row.addSpacing(4)
        row.addWidget(self.close_button)
        below = QHBoxLayout()
        below.addWidget(self.note, 1)
        below.addWidget(self.note_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 4, 8, 4)
        layout.setSpacing(2)
        layout.addLayout(row)
        layout.addLayout(below)

        self.previous_button.clicked.connect(lambda: self.previous_paragraph())
        self.play_button.clicked.connect(lambda: self.play_or_pause())
        self.next_button.clicked.connect(lambda: self.next_paragraph())
        self.where_button.clicked.connect(lambda: self.show_place())
        self.speed_box.currentIndexChanged.connect(lambda _index: self._speed_chosen())
        self.voice_box.activated.connect(lambda _index: self._voice_chosen())
        self.close_button.clicked.connect(lambda: self.close_bar())
        self.note_button.clicked.connect(lambda: self._note_pressed())

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        # In a narrow window the boxes stay and their names go.
        roomy = event.size().width() >= 720
        self.speed_label.setVisible(roomy)
        self.voice_label.setVisible(roomy)

    # ---- what the person asks for ----------------------------------------------------

    @property
    def speed(self) -> float:
        return self.speed_box.currentData() or 1.0

    @property
    def is_open(self) -> bool:
        return not self.isHidden()

    def read(self, view, start: tuple[int, int] | None = None) -> None:
        """Read the document of ``view``: from the letter ``start`` (page,
        letter), or what is selected, or from what is seen."""
        self._follow(view)
        self._in_front = True
        self.show()
        self._say_note("")
        self.speaker.stop()
        self.speaker.want_voices()  # the person may have just added one
        self.script = Script(view.page_count, lambda page: view.page_sizes()[page].height)
        self._language = None
        self._passage = None
        self._read_any = False
        self._told_nearest = ""
        self._stale_voice = False
        self._backwards = False
        self._empty = 0
        chosen = view.selection() if start is None else None
        if chosen is not None:
            (first, begin), (last, stop) = chosen
            for page in range(first, last + 1):
                self.script.only[page] = [
                    (begin if page == first else 0, stop if page == last else 1 << 30)
                ]
            self._start = None
            page = first
        elif start is not None:
            page = start[0]
            self._start = lambda: self.script.at_letter(*start)
        else:
            page, top = view.top_in_sight()
            self._start = (lambda: self.script.at_height(page, top)) if top else None
        self._set_state(READING)
        self._go(Place(page))

    def play_or_pause(self) -> None:
        if self.state == READING:
            self._set_state(PAUSED)
            self._wait_timer.stop()
            self.speaker.pause()
        elif self.state == PAUSED:
            self._set_state(READING)
            self._say_note("")
            if self.voices is None:
                self.speaker.want_voices()  # they were missing: perhaps they are there now
            if self._ticket and not self._stale_voice:
                self.speaker.resume()
            else:
                self._go(self.place)
        elif self.view is not None and self.view.page_count:
            self.read(self.view)

    def next_paragraph(self) -> None:
        if self.script is not None and self.state != OFF:
            self._backwards = False
            self._move_to(Place(self.place.page, self.place.paragraph + 1))

    def previous_paragraph(self) -> None:
        """To the beginning of this paragraph or, from its first sentence, to
        the one before."""
        if self.script is None or self.state == OFF:
            return
        place = self.place
        if self._passage is not None:
            first = read_aloud.sentence_at(self._passage.text, 0)[1]
            if place.offset >= first:
                self._move_to(Place(place.page, place.paragraph))
                return
        if place.paragraph > 0:
            self._move_to(Place(place.page, place.paragraph - 1))
            return
        before = [page for page in self.script.pages() if page < place.page]
        if before:
            self._backwards = True
            self._move_to(Place(before[-1]))
        else:
            self._move_to(Place(place.page))

    def _move_to(self, place: Place) -> None:
        self._start = None
        self._empty = 0
        self._say_note("")
        self.speaker.stop()
        self._ticket = 0
        self._go(place)

    def show_place(self) -> None:
        """Back to where the voice is."""
        if self.view is not None:
            self.show_wanted.emit(self.view)
            self.view.show_spoken()

    def close_bar(self) -> None:
        """Stop reading and put the bar away."""
        was_open = self.is_open
        self.speaker.stop()
        self._wait_timer.stop()
        self._ticket = 0
        self._set_state(OFF)
        self._follow(None)
        self.script = self._passage = None
        self.hide()
        if was_open:
            self.closed.emit()

    def shutdown(self) -> None:
        """The program closes: the voice too."""
        self.close_bar()
        self.speaker.close()

    def text_recognised(self, view) -> None:
        """«Reconocer texto» has given letters to the pages that had none."""
        if view is self.view and self.is_open and self._recognisable:
            self.read(view)

    # ---- the document ------------------------------------------------------------------

    def _follow(self, view) -> None:
        if view is self.view:
            return
        if self.view is not None:
            with contextlib.suppress(RuntimeError):
                self.view.clear_spoken()
            for signal, slot in self._view_links():
                with contextlib.suppress(RuntimeError, TypeError):
                    signal.disconnect(slot)
        self.view = view
        if view is not None:
            for signal, slot in self._view_links():
                signal.connect(slot)

    def _view_links(self):
        view = self.view
        return (
            (view.letters_ready, self._letters_came),
            (view.pages_renumbered, self._renumbered),
            (view.pages_reshaped, self._reshaped),
            (view.text_changed, self._text_changed),
            (view.document_gone, self.close_bar),
        )

    def _letters_came(self, page: int, text: PageText) -> None:
        if self.script is None:
            return
        self.script.give(page, text)
        if self._waiting_for >= 0 and not self.script.missing(self.place.page):
            self._waiting_for = -1
            self._wait_timer.stop()
            self._go(self.place)

    def _letters_did_not_come(self) -> None:
        """A page that cannot be read (it is damaged) counts as empty."""
        if self.script is None or self._waiting_for < 0:
            return
        self._waiting_for = -1
        for page in self.script.missing(self.place.page):
            self.script.give(page, PageText())
        self._go(self.place)

    def _renumbered(self, mapping: list) -> None:
        """Pages were put in, moved or taken away: go on where the voice was."""
        if self.script is None:
            return
        old = self.place.page
        new = mapping[old] if 0 <= old < len(mapping) else None
        chosen = {
            mapping[page]: spans
            for page, spans in self.script.only.items()
            if page < len(mapping) and mapping[page] is not None
        }
        if self.script.only and not chosen:
            self._finished()
            return
        self.script.only = chosen
        self.script.count = self.view.page_count
        self.script.forget()
        if new is None:
            near = min(old, self.view.page_count - 1)
            self.view.clear_spoken()
            self._move_to(Place(near))
            return
        self.place = Place(new, self.place.paragraph, self.place.offset)
        if self._passage is not None:
            for offset, page in enumerate(self._passage.pages):
                moved = mapping[page] if page < len(mapping) else None
                self._passage.pages[offset] = new if moved is None else moved
        self._show_where()

    def _reshaped(self) -> None:
        if self.script is not None:
            self.script.count = self.view.page_count
            self.script.forget()

    def _text_changed(self, pages) -> None:
        if self.script is not None:
            self.script.forget(pages)

    # ---- reading ---------------------------------------------------------------------

    def _go(self, place: Place) -> None:
        """Say what is at ``place``, or at the first place after it with text."""
        while True:
            self.place = place
            if place.page >= self.script.count:
                self._ended()
                return
            found = self.script.paragraphs(place.page)
            if found is None:
                self._show_where()
                self._waiting_for = place.page
                self._wait_timer.start()
                script = self.script
                for page in script.missing(place.page):
                    self.view.want_letters(page)
                    if self.script is not script or self._waiting_for < 0:
                        return  # they were at hand, and it has already gone on
                return
            start, self._start = self._start, None
            if start is not None:
                place = start() or Place(place.page, len(found))
                self.place = place
            elif self._backwards:
                self._backwards = False
                place = Place(place.page, max(0, len(found) - 1))
                self.place = place
            if place.paragraph < len(found):
                self._empty = 0
                self._say(found[place.paragraph])
                return
            self._empty = 0 if found else self._empty + 1
            if self._empty >= (EMPTY_IN_A_ROW if self._read_any else EMPTY_AT_START):
                self._no_text()
                return
            after = [page for page in self.script.pages() if page > place.page]
            if not after:
                self._ended()
                return
            place = Place(after[0])

    def _say(self, passage) -> None:
        self._passage = passage
        self._read_any = True
        self._show_where()
        if self.voices is None:
            return  # it goes on when the voices are known
        if not self.voices:
            self._no_voices()
            return
        self.voice = self._voice_for(passage)
        self._show_voice()
        offset = min(self.place.offset, len(passage.text) - 1)
        self._begun_at = offset
        self._stop_at = read_aloud.stretch(passage.text, offset)
        self._mark(offset, 0)
        self._stale_voice = False
        if self.state != READING:
            self._ticket = 0
            return  # skipping while paused: it begins from here with «Seguir»
        text = read_aloud.spoken(passage.text[offset : self._stop_at])
        self._ticket = self.speaker.speak(text, self.voice, self.speed)

    def _mark(self, offset: int, length: int) -> None:
        """Show on the page the sentence and the word at ``offset``."""
        passage = self._passage
        first, last = read_aloud.sentence_at(passage.text, offset)
        self.view.set_spoken(
            passage.spans(first, last), passage.spans(offset, offset + max(1, length))
        )

    def _told(self, what: str, ticket: int, value: object) -> None:
        """What the thread of the voice says."""
        if what == speaking.VOICES:
            self._voices_came(value)
            return
        if ticket != self._ticket or not ticket or self.state == OFF:
            if what == speaking.FAILED and self.state != OFF and self.voices is None:
                self._failed(value)  # not even the voices could be listed
            return
        if what == speaking.WORD:
            place, length = value
            offset = self._begun_at + place
            if self._passage is None or offset >= len(self._passage.text):
                return
            moved = self._page_of(offset) != self._page_of(self.place.offset)
            self.place = Place(self.place.page, self.place.paragraph, offset)
            self._mark(offset, length)
            if moved:
                self._show_where()
        elif what == speaking.FINISHED:
            self._ticket = 0
            if self._stop_at < len(self._passage.text):
                self._go(Place(self.place.page, self.place.paragraph, self._stop_at))
            else:
                self._go(Place(self.place.page, self.place.paragraph + 1))
        elif what == speaking.FAILED:
            self._ticket = 0
            self._failed(value)

    def _page_of(self, offset: int) -> int:
        if self._passage is None or not self._passage.text:
            return self.place.page
        return self._passage.place(offset)[0]

    def _ended(self) -> None:
        if not self._read_any:
            self._no_text()
            return
        self._finished()
        self._say_note(
            self.tr("Se ha leído todo lo seleccionado.")
            if self.script.only
            else self.tr("Fin del documento.")
        )

    def _finished(self) -> None:
        self._ticket = 0
        self._passage = None
        self._wait_timer.stop()
        self._set_state(OFF)
        self.view.clear_spoken()

    def _no_text(self) -> None:
        self._finished()
        self._say_note(
            self.tr(
                "Aquí no hay texto que leer: las páginas son imágenes (un documento escaneado). "
                "Con «Reconocer texto» se podrán leer."
            ),
            RECOGNISE,
        )
        self._recognisable = True

    # ---- the voices ------------------------------------------------------------------

    def _kept_speed(self) -> float:
        kept = self.settings.get(read_aloud.SPEED_SETTING, 1.0)
        return kept if kept in read_aloud.SPEEDS else 1.0

    def _kept_voices(self) -> dict[str, str]:
        kept = self.settings.get(read_aloud.VOICES_SETTING, {})
        return dict(kept) if isinstance(kept, dict) else {}

    def _language_of(self, passage) -> str | None:
        """The language of a paragraph: that of the document, unless it is
        clearly in another one there is a voice for."""
        if self._language is None and self.script is not None:
            self._language = detect_language(self.script.sample())
        text = passage.text
        if len(text.split()) >= read_aloud.FEWEST_WORDS:
            own = detect_language(text)
            if own is not None and any(voice.base == own for voice in self.voices or ()):
                return own
        return self._language

    def _voice_for(self, passage) -> voices.Voice | None:
        language = self._language_of(passage)
        self._spoken_language = voices.base_of(language or self.locale)
        voice = voices.choose(self.voices, language, self._kept_voices(), self.locale)
        chosen = self._kept_voices().get(self._spoken_language) == voice.id
        if chosen or voices.speaks(voice, language):
            return voice
        if self._told_nearest != language:  # said once, not at every paragraph
            self._told_nearest = language
            its_own = language_name(voice.language).lower()
            self._say_note(
                self.tr("No hay ninguna voz en {0} en este ordenador: lee {1}, en {2}.").format(
                    language_name(language).lower(), voice.name, its_own
                ),
                HOW_TO,
            )
        return voice

    def _voices_came(self, found: list) -> None:
        same = self.voices is not None and [v.id for v in self.voices] == [v.id for v in found]
        first_time = self.voices is None
        self.voices = found
        if not same:
            self._shown_for = None
        if first_time and self._passage is not None and self.state != OFF:
            self._say(self._passage)

    _spoken_language = ""
    _shown_for: str | None = None  # the language the box of voices is made for

    def _show_voice(self) -> None:
        """The box of voices: first those of the language being read."""
        if self._shown_for != self._spoken_language:
            self._shown_for = self._spoken_language
            self.voice_box.clear()
            own = [voice for voice in self.voices if voice.base == self._spoken_language]
            rest = [voice for voice in self.voices if voice.base != self._spoken_language]
            own.sort(key=lambda voice: (-voice.quality, voice.language, voice.name))
            rest.sort(key=lambda voice: (language_name(voice.base), -voice.quality, voice.name))
            for voice in own:
                country = country_name(voice.language)
                self.voice_box.addItem(
                    f"{voice.name} ({country})" if country else voice.name, voice.id
                )
            if own and rest:
                self.voice_box.insertSeparator(self.voice_box.count())
            for voice in rest:
                self.voice_box.addItem(f"{language_name(voice.base)}: {voice.name}", voice.id)
        self.voice_box.setCurrentIndex(self.voice_box.findData(self.voice.id))

    def _voice_chosen(self) -> None:
        voice_id = self.voice_box.currentData()
        if voice_id is None or not self._spoken_language:
            return
        kept = self._kept_voices()
        kept[self._spoken_language] = voice_id
        self.settings.set(read_aloud.VOICES_SETTING, kept)
        self._say_note("")
        self._say_again()

    def _speed_chosen(self) -> None:
        self.settings.set(read_aloud.SPEED_SETTING, self.speed)
        self._say_again()

    def _say_again(self) -> None:
        """Another voice or speed: from the word it was in."""
        if self._passage is None:
            return
        if self.state == READING and self._ticket:
            self._say(self._passage)
        elif self.state == PAUSED:
            self._stale_voice = True
            self.speaker.stop()

    # ---- what can go wrong -------------------------------------------------------------

    def _failed(self, error: object) -> None:
        self.went_wrong.emit(error)
        if isinstance(error, voices.NotInstalled):
            self._pause_with(
                self.tr(
                    "Para leer en voz alta, tu Linux necesita el programa de voces "
                    "«Speech Dispatcher», que es gratis. Instala los paquetes "
                    "«speech-dispatcher» y «espeak-ng» y pulsa «Seguir»."
                ),
                HOW_TO,
            )
        elif isinstance(error, voices.NoSound):
            self._pause_with(
                self.tr(
                    "No hay por dónde oír la voz: conecta o enciende los altavoces o los "
                    "auriculares y pulsa «Seguir»."
                )
            )
        else:
            self._pause_with(
                self.tr(
                    "La voz del ordenador no ha respondido. Pulsa «Seguir» para probar otra "
                    "vez, o elige otra voz."
                )
            )

    def _no_voices(self) -> None:
        self._pause_with(self.tr("Este ordenador no tiene ninguna voz instalada."), HOW_TO)

    def _pause_with(self, text: str, button: str = "") -> None:
        self._ticket = 0
        self.voices = self.voices or None  # they are looked for again
        self._set_state(PAUSED)
        self._say_note(text, button)

    def _say_note(self, text: str, button: str = "") -> None:
        self.message = text
        self._recognisable = False
        self.note.setText(text)
        self.note.setVisible(bool(text))
        self._note_action = button
        if button == RECOGNISE:
            self.note_button.setText(self.tr("Reconocer texto"))
        elif button == HOW_TO:
            self.note_button.setText(self.tr("Cómo añadir voces"))
        self.note_button.setVisible(bool(text and button))

    _note_action = ""

    def _note_pressed(self) -> None:
        if self._note_action == RECOGNISE:
            self.recognise_wanted.emit(self.view)
        elif self._note_action == HOW_TO:
            self.help_wanted.emit()

    # ---- what is shown -----------------------------------------------------------------

    def _set_state(self, state: str) -> None:
        self.state = state
        icon, name, tip = {
            READING: ("pause", self.tr("Pausar"), self.tr("Pausar la lectura")),
            PAUSED: ("play", self.tr("Seguir"), self.tr("Seguir leyendo desde donde iba")),
            OFF: ("play", self.tr("Leer"), self.tr("Leer desde lo que se ve en la página")),
        }[state]
        self.play_button.setIcon(icons.icon(icon))
        self.play_button.setAccessibleName(name)
        self.play_button.setToolTip(tip)
        for button in (self.previous_button, self.next_button):
            button.setEnabled(state != OFF)
        self.state_changed.emit()

    def front_changed(self, view) -> None:
        """Another document is in front: say which one is being read."""
        self._in_front = view is self.view
        self._show_where()

    _in_front = True

    def _show_where(self) -> None:
        if self.view is None:
            return
        page = self._page_of(self.place.offset)
        number = self.view.page_label(page) or page + 1
        path = self.view.document_path
        self.where_button.setText(
            self.tr("Página {0}").format(number)
            if self._in_front or path is None
            else self.tr("{0}, página {1}").format(path.name, number)
        )
