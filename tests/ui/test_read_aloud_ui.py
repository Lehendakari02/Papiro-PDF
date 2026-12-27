"""Tests for «Leer en voz alta» in the window (task V.4).

A pretend voice says a word only when the test asks for it, so these tests
need neither voices nor speakers.
"""

import re

import pymupdf
import pytest
from PySide6.QtCore import QPoint

from app.core import read_aloud, speaking
from app.core.read_aloud import Place
from app.core.voices import NoSound, NotInstalled, Voice, VoiceError
from app.ui.features import Mode
from app.ui.read_aloud import OFF, PAUSED, READING

HELENA = Voice("helena", "Helena", "es-ES")
PABLO = Voice("pablo", "Pablo", "es-ES")
ZIRA = Voice("zira", "Zira", "en-US")


class FakeSpeaker:
    """In place of ``speaking.Speaker``: it notes what it is asked to say."""

    def __init__(self, bar):
        self.bar = bar
        self.voices = [HELENA, PABLO, ZIRA]
        self.said = []  # (text, voice, speed)
        self.ticket = 0
        self.paused = self.closed = False
        self.words = []

    def want_voices(self):
        self.bar._told(speaking.VOICES, 0, list(self.voices))

    def speak(self, text, voice, speed):
        self.ticket += 1
        self.said.append((text, voice.name, speed))
        self.words = [(m.start(), len(m.group())) for m in re.finditer(r"\S+", text)]
        self.paused = False
        return self.ticket

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def stop(self):
        self.words = []

    def close(self):
        self.closed = True

    # What the test makes it do.
    def say(self, words=1):
        for _ in range(words):
            self.bar._told(speaking.WORD, self.ticket, self.words.pop(0))

    def finish(self):
        self.bar._told(speaking.FINISHED, self.ticket, None)

    def fail(self, error):
        self.bar._told(speaking.FAILED, self.ticket, error)

    @property
    def text(self):
        return self.said[-1][0] if self.said else ""


def make_pdf(path, pages):
    doc = pymupdf.open()
    for paragraphs in pages:
        page = doc.new_page()
        for number, text in enumerate(paragraphs):
            box = pymupdf.Rect(72, 100 + 80 * number, 520, 175 + 80 * number)
            assert page.insert_textbox(box, text, fontsize=11) >= 0
    doc.save(path)
    doc.close()
    return path


PAGES = [
    ["Este es el contrato de la casa. Tiene dos partes.", "La renta se paga cada mes."],
    ["En la segunda página está la firma de las partes."],
    ["La tercera es la última página del documento."],
]


@pytest.fixture
def bar(window):
    bar = window.read_aloud_bar
    bar.speaker = FakeSpeaker(bar)
    bar.locale = "es_ES"
    return bar


@pytest.fixture
def reading(window, bar, tmp_path, wait_until):
    """The window with a document open and being read aloud."""
    assert window.open_document(make_pdf(tmp_path / "Contrato.pdf", PAGES))
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    window.feature_actions["read_aloud"].trigger()
    wait_until(lambda: bar.speaker.said)
    return bar


def test_the_page_is_heard_and_one_sees_where_it_is(window, reading, wait_until):
    bar, voice, view = reading, reading.speaker, window.pdf_view
    assert window.feature_actions["read_aloud"] in window.mode_toolbars[Mode.READ].actions()
    assert bar.isVisible() and bar.state == READING
    assert window.feature_actions["read_aloud"].isChecked()
    assert voice.said == [("Este es el contrato de la casa. Tiene dos partes.", "Helena", 1.0)]
    voice.say(4)
    text = view._texts[0]
    sentence, word = view._spoken
    assert "".join(text.chars[a:b] for _p, a, b in word) == "contrato"
    assert "".join(text.chars[a:b] for _p, a, b in sentence).strip() == (
        "Este es el contrato de la casa."
    )
    voice.finish()
    assert voice.text == "La renta se paga cada mes."
    assert bar.where_button.text() == "Página 1"
    voice.finish()
    wait_until(lambda: "segunda" in voice.text)
    assert bar.where_button.text() == "Página 2"
    voice.finish()
    wait_until(lambda: "tercera" in voice.text)
    voice.finish()
    assert bar.state == OFF
    assert bar.message == "Fin del documento."
    assert view._spoken == ((), ())
    # The document did not change.
    assert not view.can_undo and not view.modified


def test_the_page_follows_the_voice_unless_one_goes_elsewhere(window, reading, wait_until):
    bar, voice, view = reading, reading.speaker, window.pdf_view
    voice.say(2)
    voice.finish()
    voice.finish()
    wait_until(lambda: "segunda" in voice.text)
    voice.say(3)
    wait_until(lambda: view._spoken_in_sight())
    where = view.verticalScrollBar().value()
    assert where > 0  # it went with the voice
    view.scroll_to_page(0)
    top = view.verticalScrollBar().value()
    voice.say(3)
    assert view.verticalScrollBar().value() == top  # one is looking at something else
    bar.where_button.click()
    assert view.verticalScrollBar().value() > top
    voice.say(1)
    assert view._spoken_in_sight()


def test_pausing_and_going_on(window, reading):
    bar, voice = reading, reading.speaker
    voice.say(3)
    bar.play_button.click()
    assert bar.state == PAUSED and voice.paused
    assert bar.play_button.accessibleName() == "Seguir"
    bar.play_button.click()
    assert bar.state == READING and not voice.paused
    assert len(voice.said) == 1  # it goes on, it does not begin again
    window.read_aloud_pause_action.trigger()  # with the key
    assert bar.state == PAUSED


def test_another_speed_or_voice_goes_on_from_the_same_word(window, reading):
    bar, voice = reading, reading.speaker
    voice.say(4)
    bar.speed_box.setCurrentIndex(bar.speed_box.findData(1.5))
    assert voice.said[-1] == ("contrato de la casa. Tiene dos partes.", "Helena", 1.5)
    voice.say(2)
    word = window.pdf_view._spoken[1]
    text = window.pdf_view._texts[0]
    assert "".join(text.chars[a:b] for _p, a, b in word) == "de"
    bar.voice_box.setCurrentIndex(bar.voice_box.findData("pablo"))
    bar.voice_box.activated.emit(bar.voice_box.currentIndex())
    assert voice.said[-1] == ("de la casa. Tiene dos partes.", "Pablo", 1.5)
    # Both are remembered: the voice, for this language.
    assert window.settings.get(read_aloud.SPEED_SETTING) == 1.5
    assert window.settings.get(read_aloud.VOICES_SETTING) == {"es": "pablo"}
    # Paused, the change waits until it goes on.
    bar.play_button.click()
    before = len(voice.said)
    bar.speed_box.setCurrentIndex(bar.speed_box.findData(2.0))
    assert len(voice.said) == before
    bar.play_button.click()
    assert voice.said[-1] == ("de la casa. Tiene dos partes.", "Pablo", 2.0)


def test_skipping_paragraphs(reading, wait_until):
    bar, voice = reading, reading.speaker
    bar.next_button.click()
    assert voice.text == "La renta se paga cada mes."
    bar.next_button.click()
    wait_until(lambda: "segunda" in voice.text)
    bar.previous_button.click()  # in its first sentence: to the one before
    assert voice.text == "La renta se paga cada mes."
    bar.previous_button.click()
    assert voice.text.startswith("Este es el contrato")
    voice.say(9)  # in its second sentence: to its own beginning
    said = len(voice.said)
    bar.previous_button.click()
    assert len(voice.said) == said + 1 and voice.text.startswith("Este es el contrato")
    # Paused, one can choose where it will go on from.
    bar.play_button.click()
    bar.next_button.click()
    assert len(voice.said) == said + 1
    bar.play_button.click()
    assert voice.text == "La renta se paga cada mes."


def test_only_what_is_selected_is_read(window, reading, wait_until):
    bar, voice, view = reading, reading.speaker, window.pdf_view
    chars = view._texts[0].chars
    start = chars.index("Tiene")
    view.select((0, start), (0, start + len("Tiene dos partes.")))
    menu = view.context_menu(QPoint(200, 200))
    names = [action.text() for action in menu.actions()]
    assert "Leer en voz alta lo seleccionado" in names
    next(a for a in menu.actions() if a.text() == "Leer en voz alta lo seleccionado").trigger()
    assert voice.text == "Tiene dos partes."
    voice.finish()
    assert bar.state == OFF
    assert bar.message == "Se ha leído todo lo seleccionado."


def test_from_a_place_of_the_page(window, reading, wait_until):
    voice, view = reading.speaker, window.pdf_view
    box = view._texts[0].box(view._texts[0].chars.index("renta"))
    zoom = view._render_zoom()
    where = QPoint(
        round((view._page_left(0) + box[0] * zoom) / view._scale()) + 3,
        round((view._tops[0] + (box[1] + box[3]) / 2 * zoom - view._scroll_y()) / view._scale()),
    )
    menu = view.context_menu(where)
    next(a for a in menu.actions() if a.text() == "Leer en voz alta desde aquí").trigger()
    assert voice.text == "La renta se paga cada mes."


def test_it_begins_with_what_is_seen(window, bar, tmp_path, wait_until):
    assert window.open_document(make_pdf(tmp_path / "c.pdf", PAGES))
    view = window.pdf_view
    wait_until(lambda: 0 in view.cached_pages())
    view.scroll_to_page(1)
    window.feature_actions["read_aloud"].trigger()
    wait_until(lambda: bar.speaker.said)
    assert bar.speaker.text.startswith("En la segunda página")


def test_a_language_without_a_voice_is_said(window, bar, tmp_path, wait_until):
    bar.speaker.voices = [ZIRA]
    assert window.open_document(make_pdf(tmp_path / "c.pdf", PAGES))
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    window.feature_actions["read_aloud"].trigger()
    wait_until(lambda: bar.speaker.said)
    assert bar.message == "No hay ninguna voz en español en este ordenador: lee Zira, en inglés."
    bar.note_button.click()
    assert window.help_window is not None and window.help_window.isVisible()


@pytest.mark.parametrize(
    ("error", "says"),
    [
        (NotInstalled("no"), "Speech Dispatcher"),
        (NoSound("no"), "altavoces"),
        (VoiceError("no"), "no ha respondido"),
    ],
)
def test_what_goes_wrong_is_explained_and_can_be_tried_again(window, reading, error, says):
    bar, voice = reading, reading.speaker
    voice.say(4)
    voice.fail(error)
    assert bar.state == PAUSED
    assert says in bar.message and bar.note.isVisible()
    assert type(error).__name__ in window.reporter.log.build_report()
    bar.play_button.click()
    assert not bar.message
    assert voice.text == "contrato de la casa. Tiene dos partes."


def test_a_computer_without_voices(window, bar, tmp_path, wait_until):
    bar.speaker.voices = []
    assert window.open_document(make_pdf(tmp_path / "c.pdf", PAGES))
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    window.feature_actions["read_aloud"].trigger()
    wait_until(lambda: bar.message)
    assert bar.message == "Este ordenador no tiene ninguna voz instalada."
    bar.speaker.voices = [HELENA]  # one is added
    bar.play_button.click()
    assert bar.speaker.said


def test_a_scanned_document_offers_to_recognise_its_text(window, bar, sample, wait_until):
    asked = []
    window.recognize_text = lambda *_args: asked.append(True)
    assert window.open_document(sample("escaneado.pdf"))
    wait_until(lambda: 0 in window.pdf_view.cached_pages())
    window.feature_actions["read_aloud"].trigger()
    wait_until(lambda: bar.message)
    assert "Reconocer texto" in bar.message
    assert not bar.speaker.said
    bar.note_button.click()
    assert asked


def test_it_goes_on_while_one_works_or_looks_at_another_document(
    window, reading, tmp_path, wait_until
):
    bar, voice, view = reading, reading.speaker, window.pdf_view
    voice.say(2)
    view.select((0, 0), (0, 10))
    assert view.mark_selection("highlight")
    wait_until(lambda: view.can_undo)
    voice.say(1)
    assert bar.state == READING
    assert window.open_document(make_pdf(tmp_path / "Otro.pdf", [["Otra cosa."]]))
    assert window.pdf_view is not view
    assert bar.where_button.text() == "Contrato.pdf, página 1"  # which one it reads
    voice.finish()
    assert voice.text == "La renta se paga cada mes."
    # It does not go to sleep while it is being read.
    window.sleep_unseen_tabs(now=1e12)
    assert not view.asleep
    bar.where_button.click()  # back to it
    assert window.pdf_view is view
    assert bar.where_button.text() == "Página 1"


def test_the_voice_goes_with_its_page(window, reading, wait_until):
    bar, voice, view = reading, reading.speaker, window.pdf_view
    voice.finish()
    voice.finish()
    wait_until(lambda: "segunda" in voice.text)
    view.delete_pages([0])
    wait_until(lambda: view.page_count == 2)
    assert bar.where_button.text() == "Página 1"
    wait_until(lambda: 0 in view._texts)
    voice.say(3)
    text = view._texts[0]
    word = view._spoken[1]
    assert "".join(text.chars[a:b] for p, a, b in word if p == 0) == "segunda"
    voice.finish()
    wait_until(lambda: "tercera" in voice.text)
    view.undo()
    wait_until(lambda: view.page_count == 3)
    assert bar.where_button.text() == "Página 3"
    # The page being read is taken away: it goes on from the one that is there.
    bar._go(Place(1))
    wait_until(lambda: "segunda" in voice.text)
    view.delete_pages([1])
    wait_until(lambda: view.page_count == 2 and "tercera" in voice.text)
    assert bar.where_button.text() == "Página 2"


def test_closing_it(window, reading):
    bar = reading
    window.feature_actions["read_aloud"].trigger()  # the button again
    assert not bar.isVisible() and bar.state == OFF
    assert not window.feature_actions["read_aloud"].isChecked()
    assert window.pdf_view._spoken == ((), ())
    window.pause_read_aloud()  # its key, with nothing being read: begins
    assert bar.is_open
    window._close_page(window.documents[0])
    assert not bar.is_open  # its document was closed


def test_without_a_document_it_says_so(window, bar):
    window.feature_actions["read_aloud"].trigger()
    assert not bar.isVisible()
    assert "Abre primero" in window.statusBar().currentMessage()


def test_it_is_in_the_menus_too(window):
    action = window.feature_actions["read_aloud"]
    assert action in window.group_actions["more_study"].menu().actions()
    menus = [a.menu() for a in window.menuBar().actions() if a.menu()]
    assert any(action in menu.actions() for menu in menus)
