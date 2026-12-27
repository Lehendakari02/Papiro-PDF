"""«Editar texto» on the page: the paragraphs of the document get a thin
frame; a click writes in one, a drag moves it.

The view (``PdfView``) hands the mouse and the painting of its pages to this
piece while the tool is in hand. What is written, moved or taken away is an
order of ``app.core.paragraphs``: the lines are made again and what lies under
them makes room.

A change takes a moment, and the page is read again after it. A click made
meanwhile is not lost: the paragraph is opened as soon as it is known where it
is now. And if a change cannot be done, the writer comes back with what was
written, so that nothing has to be typed twice.
"""

from __future__ import annotations

import math
import time
from collections import Counter

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen

from app.core import notes, paragraphs
from app.core.notes import TEXT_BOX
from app.core.paragraphs import PageParagraph
from app.core.scan_read import UNREAD
from app.core.text_edit import SCANNED
from app.ui import theme
from app.ui.note_panel import NotePanel
from app.ui.paragraph_editor import ParagraphEditor, known_fonts
from app.ui.text_editor import FIRST_BASELINE, on_paper

JUST_NOW = 0.4  # seconds
DRAG_START = 4.0  # screen units the pointer travels before a click is a drag
REACH = 3.0  # points around a paragraph that still count as on it
ELSEWHERE = "elsewhere"  # there is text on the page, but not where the click was
SETTING = "editar_texto_recolocar"  # what lies under it makes room


def _inside(editor: ParagraphEditor) -> QRect:
    """The letters of the writer, without its frame."""
    return editor.edit.geometry()


class ParagraphTool(QObject):
    """The state of «Editar texto» for one view."""

    nothing_here = Signal(str)  # why a page has no paragraphs to write in
    scan_read = Signal()  # the text of a scanned page is known now
    fonts: list[str] | None = None  # the ones of the computer (the same for every view)

    def __init__(self, view) -> None:
        super().__init__(view)
        self.view = view
        self.flow = True
        self.flow_changed = None  # told when the box of the bar changes (to keep it)
        self._known: dict[int, tuple[list[PageParagraph], str]] = {}
        self._asked: set[int] = set()
        self._over: tuple[int, int] | None = None  # (page, index) under the pointer
        self._reading: set[int] = set()  # scanned pages whose text is being recognised
        self._deep: set[int] = set()  # and the ones read to the last word
        self._grab: dict | None = None
        self._wanted: dict | None = None  # a paragraph to open once it is known
        self._cover: tuple[int, tuple, QColor] | None = None  # the text being rewritten
        self._left = 0.0  # when the writer was closed
        self._tried: dict | None = None  # the last change sent, in case it fails
        # What was written, painted until the page is drawn with it.
        self._ghost: tuple[int, tuple, tuple, QColor, object] | None = None

    # ---- what is known of the pages -----------------------------------------------

    def start(self) -> None:
        self.forget()
        if ParagraphTool.fonts is None:
            self.view.service.ask_font_families()

    def fonts_came(self, families: object) -> None:
        ParagraphTool.fonts = known_fonts(families)
        if isinstance(self.view.note_panel, ParagraphEditor):
            self.view.note_panel.offer_fonts(ParagraphTool.fonts)

    def stop(self) -> None:
        self.cancel_drag()
        self._wanted = None
        self._over = None
        self.view.viewport().update()

    def forget(self) -> None:
        """The pages may be different: they are read again when needed."""
        self._known.clear()
        self._asked.clear()
        self._reading.clear()
        self._deep.clear()
        self._over = None

    def close(self) -> None:
        """The document is closed."""
        self.forget()
        self._wanted = self._cover = self._grab = self._tried = self._ghost = None

    def changed(self) -> None:
        """Something of the document changed: where the text is may be other."""
        self.forget()
        if self._wanted is not None:
            self._want(self._wanted["page"])

    def page_drawn(self, page: int, _seconds: float) -> None:
        if self._ghost is not None and self._ghost[0] == page and not self.view._changing:
            self._ghost = None  # the page has the new text now
            self.view.viewport().update()

    def _want(self, page: int) -> None:
        if page not in self._known and page not in self._asked:
            self._asked.add(page)
            self.view.service.ask_page_paragraphs(page)

    def _read_scan(self, wanted: dict) -> None:
        """A click on a page that is a picture: its text is read now, and what
        was asked for is done as soon as it is known."""
        page = wanted["page"]
        self._wanted = wanted
        if page not in self._reading:
            self._reading.add(page)
            self._asked.add(page)
            self.view.service.ask_page_paragraphs(page, recognise=True)
            self.nothing_here.emit(UNREAD)

    def came(self, _ask_id: int, found: object) -> None:
        if not isinstance(found, tuple) or not self.view.page_count:
            return
        page, those, why = found
        if page not in self._asked:
            return  # asked before a change: it is asked again
        if page in self._reading and why == UNREAD:
            return  # the answer from before the click
        self._asked.discard(page)
        if page in self._reading:
            self._reading.discard(page)
            self._deep.add(page)
            self.scan_read.emit()
        self._known[page] = (list(those), why)
        wanted = self._wanted
        if wanted is not None and wanted["page"] == page and not self.view._changing:
            self._wanted = None
            self._carry_on(wanted)
        self.view.viewport().update()

    def of(self, page: int) -> list[PageParagraph] | None:
        """The paragraphs of a page, if they are known (None: asked)."""
        if page not in self._known:
            self._want(page)
            return None
        return self._known[page][0]

    def why_none(self, page: int) -> str:
        return self._known.get(page, ((), ""))[1]

    def at(self, page: int, x: float, y: float) -> int | None:
        """Which paragraph is at a point of a page: the smallest, if several."""
        best, size = None, 0.0
        for index, one in enumerate(self.of(page) or ()):
            x0, y0, x1, y1 = one.box
            if x0 - REACH <= x <= x1 + REACH and y0 - REACH <= y <= y1 + REACH:
                area = (x1 - x0) * (y1 - y0)
                if best is None or area < size:
                    best, size = index, area
        return best

    def _under(self, position: QPoint):
        point = self.view._point_on_page(position)
        if point is None:
            return None
        index = self.at(*point)
        return (point[0], index) if index is not None else None

    # ---- the pointer ----------------------------------------------------------------

    def press(self, position: QPoint) -> None:
        view = self.view
        view.clear_selection()
        point = view._point_on_page(position)
        if point is None:
            return
        item = view.item_under(position)
        if getattr(item, "kind", "") == TEXT_BOX and getattr(item, "ours", False):
            view.open_note(item, position)  # a text put with Papiro: it is written in too
            return
        page, x, y = point
        if self.of(page) is None:  # its paragraphs are on their way
            self._wanted = {"page": page, "point": (x, y), "click": position}
            return
        index = self.at(page, x, y)
        if index is None:
            if self.why_none(page) == UNREAD:
                self._read_scan({"page": page, "point": (x, y), "click": position})
            elif any(one.scan for one in self.of(page) or ()) and page not in self._deep:
                # The recognised text may lack some of what is in the picture.
                self._read_scan({"page": page, "point": (x, y), "click": position})
            elif not self.of(page):
                self.nothing_here.emit(self.why_none(page))
            elif time.monotonic() - self._left > JUST_NOW:  # not a click to leave the writer
                self.nothing_here.emit(ELSEWHERE)
            return
        self._grab = {
            "page": page,
            "paragraph": self._known[page][0][index],
            "from": (x, y),
            "click": position,
            "by": (0.0, 0.0),
            "moved": False,
        }

    def double_click(self, position: QPoint) -> bool:
        """Twice where there is no text: something new is written there, with
        the letter of the text nearest to it. False if it is not the case."""
        view = self.view
        point = view._point_on_page(position)
        if point is None or view._changing or view.item_under(position) is not None:
            return False
        page, x, y = point
        those, why = self._known.get(page, (None, ""))
        if those is None or why == UNREAD or page in self._reading:
            return True  # its text is on its way: nothing yet
        if self.at(page, x, y) is not None:
            return False
        self._grab = self._wanted = None
        view.start_note(TEXT_BOX, page, x, y, position, look=self._look_near(those, x, y))
        return True

    @staticmethod
    def _look_near(those: list[PageParagraph], x: float, y: float) -> dict:
        """The letter of the text nearest to a point of the page."""

        def away(one: PageParagraph) -> float:
            x0, y0, x1, y1 = one.box
            aside = max(x0 - x, 0.0, x - x1)
            return max(y0 - y, 0.0, y - y1) + 0.25 * aside  # what is on its line, first

        if not those:
            return {}
        near = min(those, key=away)
        return {
            "font": near.family,
            "size": min(max(round(near.size * 2) / 2, notes.MIN_SIZE), notes.MAX_SIZE),
            # (White letters are of a dark heading: here they would not be seen.)
            "color": tuple(near.color) if min(near.color) < 0.8 else notes.TEXT_COLOR,
            "bold": near.bold,
            "italic": near.italic,
        }

    def move(self, position: QPoint) -> bool:
        """The pointer goes over the page. True if something is being dragged."""
        grab = self._grab
        if grab is None:
            over = self._under(position)
            if over != self._over:
                self._over = over
                self.view.viewport().update()
            return False
        page, one = grab["page"], grab["paragraph"]
        _, x, y = self.view._page_point(position, page)
        dx, dy = x - grab["from"][0], y - grab["from"][1]
        if not grab["moved"] and math.hypot(dx, dy) * self.view._zoom < DRAG_START:
            return True
        grab["moved"] = True
        size = self.view._page_size(page)
        x0, y0, x1, y1 = one.box
        grab["by"] = (
            min(max(dx, -x0), max(0.0, size[0] - x1)),
            min(max(dy, -y0), max(0.0, size[1] - y1)),
        )
        self.view.viewport().update()
        return True

    def release(self, position: QPoint) -> None:
        if self._grab is None:
            return
        self.move(position)
        grab, self._grab = self._grab, None
        self.view.viewport().update()
        wanted = {
            "page": grab["page"],
            "paragraph": grab["paragraph"],
            "point": grab["from"],
            "click": grab["click"],
            "by": grab["by"] if grab["moved"] else None,
        }
        if self.view._changing:  # something is changing: once the page is read again
            self._wanted = wanted
        else:
            self._carry_on(wanted)

    def cancel_drag(self) -> None:
        if self._grab is not None:
            self._grab = None
            self.view.viewport().update()

    def cursor(self, position: QPoint):
        if self._grab is not None and self._grab["moved"]:
            return Qt.CursorShape.SizeAllCursor
        on_one = self._under(position) is not None
        return Qt.CursorShape.IBeamCursor if on_one else Qt.CursorShape.ArrowCursor

    # ---- opening one -------------------------------------------------------------------

    def _now(self, page: int, one: PageParagraph) -> PageParagraph | None:
        """That paragraph as it is now, if a change moved it."""
        same = [other for other in self.of(page) or () if other.text == one.text]
        if not same:
            return None
        return min(
            same,
            key=lambda other: abs(other.box[1] - one.box[1]) + abs(other.box[0] - one.box[0]),
        )

    def _carry_on(self, wanted: dict) -> None:
        page = wanted["page"]
        one = wanted.get("paragraph")
        click = wanted.get("click")
        if one is not None:
            now = self._now(page, one)
            if now is not None and now != one:
                click = None  # it is not where the click was any more
            one = now
        else:
            index = self.at(page, *wanted["point"])
            if index is None:
                why = self.why_none(page)
                if why == UNREAD:
                    self._read_scan(wanted)
                    return
                if wanted.get("missing") is not None and why != SCANNED:
                    wanted["missing"]()
                elif not self.of(page):
                    self.nothing_here.emit(why)
                elif page in self._deep:
                    self.nothing_here.emit(ELSEWHERE)
                return
            one = self._known[page][0][index]
        if one is None:
            return
        by = wanted.get("by")
        if by is not None:
            self._send(one, one.text, *by, 0.0, self.flow)
        else:
            self.open(one, click=click, words=wanted.get("words", ""))

    def open_words(self, page: int, point: tuple[float, float], words: str, missing) -> None:
        """Open the paragraph at ``point`` with those words picked in it.
        ``missing`` is called if there is none there."""
        wanted = {"page": page, "point": point, "words": words, "missing": missing}
        if self.of(page) is None or self.view._changing:
            self._wanted = wanted
        else:
            self._carry_on(wanted)

    def open(self, one: PageParagraph, click: QPoint | None = None, words: str = "", kept=None):
        """Write in a paragraph. ``kept``: what a change that failed had."""
        view = self.view
        view.close_note_panel(keep=True)
        view.clear_selection()
        if view.rotation or one.turned:  # not level on the screen: it is written in a panel
            panel = NotePanel(TEXT_BOX, one.text, existing=True, parent=view)
            if kept is not None:
                panel.edit.setPlainText(kept["text"])
            panel.saved.connect(lambda text: self._send(one, text, 0.0, 0.0, 0.0, self.flow))
            panel.removed.connect(lambda: self._send(one, "", 0.0, 0.0, 0.0, self.flow))
            return view._show_panel(panel, click if click is not None else QPoint(40, 40))
        paper = self._paper_under(one)
        editor = ParagraphEditor(one, paper, self.flow, view.viewport())
        editor.offer_fonts(ParagraphTool.fonts or [])
        editor.flow_changed.connect(self._flow_chosen)
        origin = (one.left, one.baseline - FIRST_BASELINE * one.size)

        def by() -> tuple[float, float]:
            x, y = view._editor_origin(origin)
            return x - origin[0] - editor.indent, y - origin[1]

        def keep(text: str) -> None:
            given = {
                "formats": editor.formats,
                "align": editor.align,
                "leading": editor.leading,
                "mark": editor.mark,
                "indent": editor.indent,
            }
            if self._send(one, text, *by(), editor.width_chosen, editor.flow, **given):
                self._leave_ghost(one, editor)

        editor.saved.connect(keep)
        editor.removed.connect(lambda: self._send(one, "", 0.0, 0.0, 0.0, editor.flow))
        editor.closed.connect(self._closed)
        editor.number_here = paragraphs.number_for(one, self.of(one.page) or [])
        editor.indented.connect(lambda by: view._editor_moved(by, 0.0))
        editor.marks_changed.connect(view.viewport().update)
        view.pick(None)
        self._cover = (one.page, one.box, paper)
        self._over = None
        view._show_editor(editor, one.page, *origin)
        if kept is not None:
            editor.width_chosen = kept["width"]
            editor.edit.selectAll()
            editor.edit.insertPlainText(kept["text"])
            editor.show_formats(kept["formats"])
            editor.show_lines(kept["align"], kept["leading"], kept["mark"], kept["indent"])
            if kept["dx"] or kept["dy"]:
                view._editor_moved(kept["dx"], kept["dy"])
                editor._shift = (kept["dx"], kept["dy"])
            editor._arrange()
        elif words:
            editor.select_words(words)
        elif click is not None:
            editor.caret_at(click)
        view.viewport().update()
        return editor

    def _leave_ghost(self, one: PageParagraph, editor: ParagraphEditor) -> None:
        """Keep showing what was written until the page is drawn with it."""
        view = self.view
        if view._drafting is not None:
            return
        corner = editor.edit.mapTo(view.viewport(), QPoint(0, 0))
        far = corner + QPoint(editor.edit.width(), editor.edit.height())
        start = view._page_point(corner, one.page)
        end = view._page_point(far, one.page)
        if start is None or end is None:
            return
        cursor = editor.edit.textCursor()
        cursor.clearSelection()
        editor.edit.setTextCursor(cursor)
        place = (*start[1:], *end[1:])
        self._ghost = (one.page, one.box, place, editor.paper, editor.box.grab(_inside(editor)))

    def _closed(self) -> None:
        self._cover = None
        self._left = time.monotonic()
        self.view.viewport().update()

    def _flow_chosen(self, flow: bool) -> None:
        self.flow = bool(flow)
        if self.flow_changed is not None:
            self.flow_changed(self.flow)

    def _paper_under(self, one: PageParagraph) -> QColor:
        """The colour of the page around the letters, as it is seen now."""
        view = self.view
        x0, y0, x1, y1 = one.box
        zoom = view._render_zoom()
        area = QRect(
            view._to_units(view._page_left(one.page) + x0 * zoom),
            view._to_units(view._tops[one.page] - view._scroll_y() + y0 * zoom),
            max(4, view._to_units((x1 - x0) * zoom)),
            max(4, view._to_units((y1 - y0) * zoom)),
        ).intersected(view.viewport().rect())
        white = QColor(theme.colours().surface) if area.isEmpty() else QColor("white")
        if area.isEmpty():
            return white
        over, self._over = self._over, None  # without the tint of the pointer
        seen = view.viewport().grab(area).toImage()
        self._over = over
        across, down = max(1, seen.width() // 60), max(1, seen.height() // 40)
        colours = Counter(
            seen.pixel(x, y)
            for x in range(0, seen.width(), across)
            for y in range(0, seen.height(), down)
        )
        return QColor(colours.most_common(1)[0][0]) if colours else white

    # ---- making the change --------------------------------------------------------------

    def _send(
        self,
        one: PageParagraph,
        text: str,
        dx: float,
        dy: float,
        width: float,
        flow: bool,
        **given,
    ) -> bool:
        """``given``: the looks and the lines asked for (``edit_paragraph``)."""
        order = paragraphs.edit_paragraph(one, text, dx, dy, width, flow, **given)
        if order is None or not self.view._do(order):
            return False
        if self.view._drafting is None:
            self._tried = {
                "number": next(reversed(self.view._changing), None),
                "paragraph": one,
                "text": text,
                "dx": dx,
                "dy": dy,
                "width": width,
                "formats": (),
                "align": "",
                "leading": 0.0,
                "mark": None,
                "indent": 0.0,
                **given,
            }
        return True

    def remove(self, one: PageParagraph) -> bool:
        return self._send(one, "", 0.0, 0.0, 0.0, self.flow)

    def failed(self, number: int) -> None:
        """A change could not be made: what was written is not lost."""
        tried = self._tried
        if tried is None or tried["number"] != number:
            return
        self._tried = self._ghost = None
        one = tried["paragraph"]
        written = tried["text"] and (
            tried["text"] != one.text
            or any(tried[what] for what in ("width", "formats", "align", "leading", "indent"))
            or tried["mark"] is not None
        )
        if written and self.view.note_panel is None:
            self.open(one, kept=tried)

    # ---- the menu and the painting ---------------------------------------------------------

    def fill_menu(self, menu, where: QPoint) -> bool:
        found = self._under(where)
        if found is None:
            return False
        one = self._known[found[0]][0][found[1]]
        menu.addAction(self.tr("Escribir en este párrafo")).triggered.connect(
            lambda _checked=False: self.open(one, click=where)
        )
        menu.addAction(self.tr("Quitar este párrafo")).triggered.connect(
            lambda _checked=False: self.remove(one)
        )
        menu.addSeparator()
        return True

    def paint(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        view = self.view

        def frame(box, by=(0.0, 0.0), room=REACH) -> QRectF:
            x0, y0, x1, y1 = box
            return QRectF(
                view._on_screen(page, (x0 + by[0] - room, y0 + by[1] - room), target, zoom),
                view._on_screen(page, (x1 + by[0] + room, y1 + by[1] + room), target, zoom),
            ).normalized()

        painter.save()
        painter.setClipRect(target)
        if self._cover is not None and self._cover[0] == page:
            painter.fillRect(frame(self._cover[1], room=0.5), self._cover[2])
            self._paint_marks(painter, page, frame)
        elif self._ghost is not None and self._ghost[0] == page and not view.rotation:
            _page, box, place, paper, picture = self._ghost
            painter.fillRect(frame(box, room=0.5), paper)
            painter.drawPixmap(frame(place, room=0.0), picture, QRectF(picture.rect()))
        if view._markup_tool != "edit_text":
            painter.restore()
            return
        scale = view._scale()
        accent = QColor(theme.colours().accent)
        faint = QColor(accent)
        faint.setAlpha(90)
        fill = QColor(accent)
        fill.setAlpha(28)
        for index, one in enumerate(self.of(page) or ()):
            if self._cover is not None and self._cover[:2] == (page, one.box):
                continue
            over = self._over == (page, index)
            painter.setPen(QPen(accent if over else faint, max(1.0, scale)))
            painter.setBrush(fill if over else Qt.BrushStyle.NoBrush)
            painter.drawRect(frame(one.box))
        grab = self._grab
        if grab is not None and grab["moved"] and grab["page"] == page:
            fill.setAlpha(50)
            painter.setPen(QPen(accent, max(1.0, 2 * scale)))
            painter.setBrush(fill)
            painter.drawRect(frame(grab["paragraph"].box, grab["by"]))
        painter.restore()

    def _paint_marks(self, painter: QPainter, page: int, frame) -> None:
        """The bullets and numbers of what is being written, as they will be."""
        editor = self.view.note_panel
        if not isinstance(editor, ParagraphEditor) or self.view.rotation:
            return
        one = editor.paragraph
        if not one.marker:
            return  # they are drawn with its text
        if editor.mark is not None or editor.indent:
            x0, y0, x1 = one.marker_left, one.box[1], one.left - 0.5
            old = (x0, y0, x1, y0 + 1.1 * one.size)
            painter.fillRect(frame(old, room=0.5), self._cover[2])
        painter.setPen(on_paper(one.color))
        for text, place, font in editor.shown_marks():
            painter.setFont(font)
            painter.drawText(place, text)
