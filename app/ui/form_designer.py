"""«Crear formulario» on the page (task R.9): fields are put, picked,
dragged, resized and taken away, as in Acrobat's «Preparar formulario».

The view (``PdfView``) hands the mouse, the keys and the painting of its
pages to this piece while the tool is in hand:

- With a kind of field chosen (Texto, Casilla…), a click puts one of its
  usual size there and a drag puts one as big as the box dragged. It takes
  its name from the words beside it («Nombre:» → «Nombre»), and options put
  one after another make one group (only one of them can be chosen).
- With «Seleccionar», a click picks a field: it is dragged, resized by a
  corner, moved with the arrows (Mayús: further), taken away with Supr,
  copied with Ctrl+D, and Intro or a double click open what it is like.
- «Buscar huecos» looks for the gaps of a form without fields (lines,
  boxes, squares) and puts a field in each, as one change.

Every change is an order of ``app.core.form_design``.
"""

from __future__ import annotations

import math
from dataclasses import replace

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen

from app.core import form_design as design
from app.core.commands import Together
from app.core.form_design import (
    CHECK,
    COMBO,
    DATE,
    LIST,
    RADIO,
    SIGNATURE,
    TEXT,
    DesignField,
    FieldSpec,
)
from app.ui import theme

HANDLE = 8.0  # side of a corner handle, in screen units
HANDLE_REACH = 8.0
DRAG_START = 3.0
NUDGE, BIG_NUDGE = 1.0, 10.0
SELECT = ""  # the kind for picking what is there
LOCKED_COLOR = QColor(120, 120, 130)
MOST_PAGES_ON_START = 50  # beyond this, «Buscar huecos» starts with the page in view


class FormDesigner(QObject):
    """The state of «Crear formulario» for one view."""

    picked_changed = Signal()
    kind_changed = Signal(str)
    told = Signal(str)  # something to say on the status bar
    finding = Signal(int, int)  # pages looked at, out of how many
    found = Signal(int)  # fields put by «Buscar huecos»
    edit_wanted = Signal()  # open what the picked field is like

    def __init__(self, view) -> None:
        super().__init__(view)
        self.view = view
        self.kind = SELECT
        self.settings = None  # the window's settings (border, size, dates)
        self._fields: dict[int, list[DesignField]] = {}
        self._asked: set[int] = set()
        self.names: dict[str, str] | None = None  # every field of the document
        self._names_asked = False
        self._picked: tuple[int, int, str] | None = None  # (page, xref, name)
        self._pick_when_read: tuple[int, FieldSpec] | None = None
        self._grab: dict | None = None
        self._finding: list[int] = []  # pages still to look at
        self._finding_total = 0
        self._gaps: list = []
        self._find_when_named = False
        self.default_names: dict[str, str] = {}

    # ---- what is known of the pages ------------------------------------------

    def start(self) -> None:
        """The tool is taken: what is on the pages is read afresh."""
        self.kind = SELECT
        self.default_names = {**self.kind_names(), "group": self.tr("Opciones")}
        self.forget()
        for page in self.view._visible_pages():
            if page not in self.view._texts:
                self.view._want_text(page)  # its words name the fields put by hand
        self.kind_changed.emit(self.kind)

    def stop(self) -> None:
        """The tool is put down."""
        self.cancel_finding()
        self._grab = None
        self.pick(None)
        self._fields.clear()
        self._asked.clear()
        self.names = None
        self._names_asked = False

    def forget(self) -> None:
        """After a change: the fields are asked again (they may be different)."""
        self._asked.clear()
        self._names_asked = False
        self.names = None
        self._ask_names()
        for page in list(self._fields):
            self._want(page)

    def _ask_names(self) -> None:
        if not self._names_asked and self.view.page_count:
            self._names_asked = True
            self.view.service.ask_form_design("names", 0)

    def _want(self, page: int) -> None:
        if page not in self._asked and 0 <= page < self.view.page_count:
            self._asked.add(page)
            self.view.service.ask_form_design("fields", page)

    def fields_of(self, page: int) -> list[DesignField]:
        """The fields of a page as far as they are known (asked if not)."""
        if page not in self._asked:
            self._want(page)
        return self._fields.get(page, [])

    def came(self, _ask_id: int, found: object) -> None:
        """An answer of the helper (``RenderService.ask_form_design``)."""
        if not isinstance(found, tuple) or len(found) != 3:
            return
        what, page, items = found
        if what == "names":
            self.names = dict(items)
            if self._find_when_named:
                self._find_when_named = False
                if not self.names:
                    self.find_gaps(self._pages_on_start())
            return
        if what == "gaps":
            self._gaps_came(page, list(items))
            return
        self._fields[page] = list(items)
        if self._pick_when_read is not None and self._pick_when_read[0] == page:
            wanted = self._pick_when_read[1]
            for field in items:
                if field.spec.name == wanted.name and _near(field.spec.rect, wanted.rect):
                    self._pick_when_read = None
                    self.pick(field)
                    break
        picked = self.picked()
        if self._picked is not None and self._picked[0] == page and picked is None:
            self.pick(None)  # gone (undone)
        self.picked_changed.emit()
        self.view.viewport().update()

    def taken_names(self) -> set[str]:
        names = set(self.names or {})
        for fields in self._fields.values():
            names.update(field.spec.name for field in fields)
        return names

    # ---- picking ---------------------------------------------------------------

    def picked(self) -> DesignField | None:
        if self._picked is None:
            return None
        page, xref, name = self._picked
        for field in self._fields.get(page, ()):
            if field.xref == xref and field.spec.name == name:
                return field
        return None

    def pick(self, field: DesignField | None) -> None:
        wanted = (field.page, field.xref, field.spec.name) if field is not None else None
        if wanted != self._picked:
            self._picked = wanted
            self.picked_changed.emit()
            self.view.viewport().update()

    def set_kind(self, kind: str) -> None:
        """Take a kind of field to put (SELECT: pick what is there)."""
        if kind != SELECT and kind not in design.KINDS:
            return
        self.kind = kind
        self.kind_changed.emit(kind)
        if kind == SELECT:
            self.told.emit(
                self.tr(
                    "Haz clic en un campo para elegirlo: arrástralo, tira de una esquina o "
                    "pulsa Intro para cambiarlo."
                )
            )
        else:
            self.told.emit(
                self.tr(
                    "Haz clic donde va el campo, o arrastra un recuadro del tamaño que quieras "
                    "(Esc: dejarlo)."
                )
            )

    def field_under(self, position: QPoint) -> DesignField | None:
        point = self.view._point_on_page(position)
        if point is None:
            return None
        page, x, y = point
        reach = 2.0 / max(0.01, self.view._zoom)
        under = [
            field
            for field in self.fields_of(page)
            if field.spec.rect[0] - reach <= x <= field.spec.rect[2] + reach
            and field.spec.rect[1] - reach <= y <= field.spec.rect[3] + reach
        ]
        if not under:
            return None
        picked = self.picked()
        if picked in under:
            return picked
        return min(under, key=lambda f: _area(f.spec.rect))

    def _corner_under(self, position: QPoint) -> int | None:
        field = self.picked()
        if field is None or not field.editable and field.spec.kind != design.BUTTON:
            return None
        _, x, y = self.view._page_point(position, field.page)
        reach = HANDLE_REACH / max(0.01, self.view._zoom)
        for index, (cx, cy) in enumerate(_corners(field.spec.rect)):
            if abs(x - cx) <= reach and abs(y - cy) <= reach:
                return index
        return None

    def cursor(self, position: QPoint):
        corner = self._corner_under(position)
        if corner is not None:
            falling = (corner in (0, 2)) != (self.view._rotation in (90, 270))
            return Qt.CursorShape.SizeFDiagCursor if falling else Qt.CursorShape.SizeBDiagCursor
        if self.kind != SELECT:
            on_page = self.view._point_on_page(position) is not None
            return Qt.CursorShape.CrossCursor if on_page else Qt.CursorShape.ArrowCursor
        field = self.field_under(position)
        if field is not None and not field.locked:
            return Qt.CursorShape.SizeAllCursor
        return Qt.CursorShape.ArrowCursor

    # ---- the mouse ---------------------------------------------------------------

    def press(self, position: QPoint) -> None:
        view = self.view
        view.clear_selection()
        corner = self._corner_under(position)
        if corner is not None:
            field = self.picked()
            self._start_grab(field, position, corner)
            return
        if self.kind != SELECT:
            point = view._point_on_page(position)
            if point is None:
                return
            page, x, y = point
            self._grab = {"new": True, "page": page, "from": (x, y), "to": (x, y), "moved": False}
            return
        field = self.field_under(position)
        if field is None:
            self.pick(None)
            return
        self.pick(field)
        if not field.locked:
            self._start_grab(field, position, None)

    def _start_grab(self, field: DesignField, position: QPoint, corner: int | None) -> None:
        _, x, y = self.view._page_point(position, field.page)
        self._grab = {
            "new": False,
            "field": field,
            "page": field.page,
            "corner": corner,
            "from": (x, y),
            "rect": field.spec.rect,
            "moved": False,
        }

    def move(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> bool:
        """The pointer moves with the button down. False: nothing of this tool."""
        grab = self._grab
        if grab is None:
            return False
        page = grab["page"]
        _, x, y = self.view._page_point(position, page)
        from_x, from_y = grab["from"]
        if not grab["moved"]:
            if math.hypot(x - from_x, y - from_y) * self.view._zoom < DRAG_START:
                return True
            grab["moved"] = True
        size = self.view._page_size(page)
        if grab["new"]:
            grab["to"] = (max(0.0, min(size[0], x)), max(0.0, min(size[1], y)))
        elif grab["corner"] is None:
            x0, y0, x1, y1 = grab["field"].spec.rect
            dx, dy = x - from_x, y - from_y
            grab["rect"] = design.fitted_rect((x0 + dx, y0 + dy, x1 + dx, y1 + dy), size)
        else:
            corners = _corners(grab["field"].spec.rect)
            fixed = corners[(grab["corner"] + 2) % 4]
            rect = (fixed[0], fixed[1], max(0.0, min(size[0], x)), max(0.0, min(size[1], y)))
            spec = grab["field"].spec
            if spec.kind in (CHECK, RADIO) and not modifiers & Qt.KeyboardModifier.ShiftModifier:
                rect = _square(rect, fixed)  # boxes stay square (Mayús: free)
            grab["rect"] = design.fitted_rect(rect, size)
        self.view.viewport().update()
        return True

    def release(self, position: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> bool:
        grab = self._grab
        if grab is None:
            return False
        self.move(position, modifiers)
        self._grab = None
        if grab["new"]:
            self._put_new(grab)
        elif grab["moved"]:
            field = grab["field"]
            if not _near(grab["rect"], field.spec.rect):
                self.view._do(design.MoveField(field.page, field.xref, field.spec, grab["rect"]))
                self._expect(field.page, replace(field.spec, rect=grab["rect"]))
        self.view.viewport().update()
        return True

    def double_click(self, position: QPoint) -> bool:
        field = self.field_under(position)
        if field is None:
            return False
        self.pick(field)
        if field.editable:
            self.edit_wanted.emit()
        return True

    def cancel_drag(self) -> None:
        self._grab = None
        self.view.viewport().update()

    # ---- putting fields -------------------------------------------------------------

    def _put_new(self, grab: dict) -> None:
        page = grab["page"]
        size = self.view._page_size(page)
        x, y = grab["from"]
        if grab["moved"]:
            tx, ty = grab["to"]
            rect = design.fitted_rect((x, y, tx, ty), size)
            if self.kind in (CHECK, RADIO):
                rect = design.fitted_rect(_square(rect, (rect[0], rect[1])), size)
        else:
            rect = design.new_spec(self.kind, "x", x, y, size).rect
        self.put(self.kind, page, rect)

    def put(self, kind: str, page: int, rect) -> bool:
        """Put a new field of ``kind`` at ``rect`` of ``page`` (as shown)."""
        if kind not in design.KINDS or not 0 <= page < self.view.page_count:
            return False
        spec = self._new_spec(kind, page, rect)
        if not self.view._do(design.AddField(page, spec)):
            return False
        self._expect(page, spec)
        if kind == RADIO:
            self.told.emit(
                self.tr(
                    "Opción puesta en el grupo «{group}». Las siguientes que pongas van al mismo "
                    "grupo (solo se puede marcar una); para empezar otro, elige antes otro campo "
                    "o ninguno."
                ).format(group=spec.name)
            )
        else:
            self.told.emit(
                self.tr("Campo «{name}» puesto. Intro o doble clic: cambiar cómo es.").format(
                    name=spec.name
                )
            )
        return True

    def _new_spec(self, kind: str, page: int, rect) -> FieldSpec:
        from app.core.form_detect import label_near

        settings = self.settings
        taken = self.taken_names()
        label = label_near(self.view._texts.get(page), rect, kind)
        if label == "" and page not in self.view._texts:
            self.view._want_text(page)  # for the next one
        values = {
            "border": design.border_wanted(settings) or kind == SIGNATURE,
            "font_size": design.font_size_wanted(settings) if kind not in (CHECK, RADIO) else 0.0,
        }
        if kind == DATE:
            values["date_format"] = design.date_format_wanted(settings)
        if kind in (COMBO, LIST):
            values["choices"] = (self.tr("Opción 1"), self.tr("Opción 2"), self.tr("Opción 3"))
        if kind == CHECK:
            values["on"] = design.default_on(CHECK)
        if kind == RADIO:
            picked = self.picked()
            if picked is not None and picked.spec.kind == RADIO and picked.page == page:
                group = picked.spec.name
                used = {
                    field.spec.on
                    for fields in self._fields.values()
                    for field in fields
                    if field.spec.name == group
                }
                number = 1
                while str(number) in used:
                    number += 1
                return FieldSpec(kind, group, tuple(rect), on=str(number), **values)
            name = self._free(label or self.default_names.get("group", "Grupo") + " 1", taken)
            return FieldSpec(kind, name, tuple(rect), on="1", **values)
        name = self._free(label or self.default_names.get(kind, kind.title()) + " 1", taken)
        return FieldSpec(kind, name, tuple(rect), label="", **values)

    @staticmethod
    def _free(wanted: str, taken: set[str]) -> str:
        """``wanted`` if it is free; else «wanted 2», «wanted 3»…"""
        return design.free_name(wanted, taken)

    def _expect(self, page: int, spec: FieldSpec) -> None:
        """Pick the field as soon as it is read again."""
        self._pick_when_read = (page, spec)

    # ---- changing what is picked ----------------------------------------------------

    def remove_picked(self) -> bool:
        field = self.picked()
        if field is None or field.locked:
            return False
        self.pick(None)
        return self.view._do(design.RemoveField(field.page, field.xref, field.spec))

    def duplicate_picked(self) -> bool:
        """A copy of the picked field just below it, with a name of its own (an
        option: one more option of its group)."""
        field = self.picked()
        if field is None or not field.editable:
            return False
        spec = field.spec
        size = self.view._page_size(field.page)
        x0, y0, x1, y1 = spec.rect
        step = (y1 - y0) + 6
        rect = design.fitted_rect((x0, y0 + step, x1, y1 + step), size)
        if spec.kind == RADIO:
            used = {
                f.spec.on for fs in self._fields.values() for f in fs if f.spec.name == spec.name
            }
            number = 1
            while str(number) in used:
                number += 1
            copy = replace(spec, rect=rect, on=str(number))
        else:
            copy = replace(
                spec, rect=rect, name=self._free(spec.name, self.taken_names()), value=""
            )
        if not self.view._do(design.AddField(field.page, copy)):
            return False
        self._expect(field.page, copy)
        return True

    def change_picked(self, spec: FieldSpec) -> bool:
        """Make the picked field as ``spec`` says."""
        field = self.picked()
        if field is None or not field.editable or spec == field.spec:
            return False
        if not self.view._do(design.EditField(field.page, field.xref, field.spec, spec)):
            return False
        self._expect(field.page, spec)
        return True

    def nudge(self, dx: float, dy: float) -> bool:
        field = self.picked()
        if field is None or field.locked:
            return False
        x0, y0, x1, y1 = field.spec.rect
        size = self.view._page_size(field.page)
        rect = design.fitted_rect((x0 + dx, y0 + dy, x1 + dx, y1 + dy), size)
        if _near(rect, field.spec.rect):
            return False
        self._expect(field.page, replace(field.spec, rect=rect))
        return self.view._do(design.MoveField(field.page, field.xref, field.spec, rect))

    def step(self, forward: bool = True) -> DesignField | None:
        """Tab: pick the next field (or the one before), in the order of the pages."""
        every = [field for page in sorted(self._fields) for field in self._fields[page]]
        if not every:
            return None
        here = self.picked()
        index = every.index(here) if here in every else (-1 if forward else 0)
        field = every[(index + (1 if forward else -1)) % len(every)]
        self.pick(field)
        shown = self.view._shown_rect(field.page, field.spec.rect)
        self.view._bring_into_view(field.page, shown, shown)
        return field

    def key(self, event) -> bool:
        """The keys of the tool. False: not one of them."""
        key = event.key()
        modifiers = event.modifiers()
        if key == Qt.Key.Key_Escape:
            if self._grab is not None:
                self.cancel_drag()
            elif self.kind != SELECT:
                self.set_kind(SELECT)
            elif self.picked() is not None:
                self.pick(None)
            else:
                return False  # the view puts the tool down
            return True
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.step(key == Qt.Key.Key_Tab and not modifiers & Qt.KeyboardModifier.ShiftModifier)
            return True
        field = self.picked()
        if field is None:
            return False
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_picked()
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2):
            if field.editable:
                self.edit_wanted.emit()
            return True
        if key == Qt.Key.Key_D and modifiers & Qt.KeyboardModifier.ControlModifier:
            self.duplicate_picked()
            return True
        step = BIG_NUDGE if modifiers & Qt.KeyboardModifier.ShiftModifier else NUDGE
        seen = {
            Qt.Key.Key_Left: (-step, 0.0),
            Qt.Key.Key_Right: (step, 0.0),
            Qt.Key.Key_Up: (0.0, -step),
            Qt.Key.Key_Down: (0.0, step),
        }
        if key not in seen:
            return False
        turn = {0: lambda x, y: (x, y), 90: lambda x, y: (y, -x)}
        turn |= {180: lambda x, y: (-x, -y), 270: lambda x, y: (-y, x)}
        self.nudge(*turn[self.view._rotation](*seen[key]))
        return True

    def kind_names(self) -> dict[str, str]:
        """The name of each kind of field, in the language of the window."""
        return {
            TEXT: self.tr("Texto"),
            CHECK: self.tr("Casilla"),
            RADIO: self.tr("Opción"),
            COMBO: self.tr("Desplegable"),
            LIST: self.tr("Lista"),
            DATE: self.tr("Fecha"),
            SIGNATURE: self.tr("Firma"),
        }

    def fill_menu(self, menu, position: QPoint) -> None:
        """The right button: what can be done with the field under it, or
        what can be put there."""
        field = self.field_under(position)
        if field is not None:
            self.pick(field)
            change = menu.addAction(self.tr("Cambiar cómo es…"))
            change.setEnabled(field.editable)
            change.triggered.connect(lambda _checked=False: self.edit_wanted.emit())
            copy = menu.addAction(self.tr("Duplicar"))
            copy.setEnabled(field.editable)
            copy.triggered.connect(lambda _checked=False: self.duplicate_picked())
            gone = menu.addAction(self.tr("Quitar el campo"))
            gone.setEnabled(not field.locked)
            gone.triggered.connect(lambda _checked=False: self.remove_picked())
            return
        point = self.view._point_on_page(position)
        if point is None:
            return
        page, x, y = point
        put = menu.addMenu(self.tr("Poner aquí"))
        size = self.view._page_size(page)
        for kind, name in self.kind_names().items():
            rect = design.new_spec(kind, "x", x, y, size).rect
            put.addAction(name).triggered.connect(
                lambda _checked=False, k=kind, r=rect: self.put(k, page, r)
            )
        menu.addSeparator()
        menu.addAction(self.tr("Buscar huecos en esta página")).triggered.connect(
            lambda _checked=False: self.find_gaps([page])
        )

    # ---- «Buscar huecos» ---------------------------------------------------------------

    def find_on_start(self) -> None:
        """When the tool is taken on a document without fields, its gaps are
        looked for at once (as Acrobat does), if the settings say so."""
        if not design.find_on_start(self.settings):
            return
        if self.names is not None:
            if not self.names:
                self.find_gaps(self._pages_on_start())
        else:
            self._find_when_named = True
            self._ask_names()

    def _pages_on_start(self) -> list[int]:
        count = self.view.page_count
        if count <= MOST_PAGES_ON_START:
            return list(range(count))
        return [self.view.current_page]

    def find_gaps(self, pages: list[int]) -> bool:
        """Look for the gaps of these pages, one after another (the pages are
        still drawn meanwhile); the fields are put all at once at the end."""
        pages = [page for page in pages if 0 <= page < self.view.page_count]
        if not pages or self._finding:
            return False
        self._finding = list(pages)
        self._finding_total = len(pages)
        self._gaps = []
        self.finding.emit(0, self._finding_total)
        self.view.service.ask_form_design("gaps", self._finding[0])
        return True

    @property
    def is_finding(self) -> bool:
        return bool(self._finding)

    def cancel_finding(self) -> None:
        self._finding = []
        self._gaps = []

    def _gaps_came(self, page: int, gaps: list) -> None:
        if not self._finding or self._finding[0] != page:
            return
        self._finding.pop(0)
        self._gaps += [(page, gap) for gap in gaps]
        self.finding.emit(self._finding_total - len(self._finding), self._finding_total)
        if self._finding:
            self.view.service.ask_form_design("gaps", self._finding[0])
            return
        from app.core.form_detect import specs_for

        defaults = {kind: self.default_names.get(kind, kind.title()) for kind in design.KINDS}
        found = specs_for(self._gaps, self.taken_names(), defaults)
        self._gaps = []
        if not found:
            self.found.emit(0)
            return
        orders = tuple(design.AddField(page, spec) for page, spec in found)
        done = self.view._do(orders[0] if len(orders) == 1 else Together(orders))
        self.found.emit(len(found) if done else 0)

    # ---- painting -----------------------------------------------------------------------

    def paint(self, painter: QPainter, page: int, target: QRect, zoom: float) -> None:
        """A frame round every field of the page, with its name; the picked
        one with its corners; what is being dragged where it would go."""
        fields = self.fields_of(page)
        grab = self._grab
        if not fields and (grab is None or grab["page"] != page):
            return
        view = self.view
        scale = view._scale()
        accent = QColor(theme.colours().accent)
        picked = self.picked()
        painter.save()
        painter.setClipRect(target)
        font = QFont(painter.font())
        font.setPixelSize(max(9, round(10 * scale)))
        painter.setFont(font)

        def frame(rect) -> QRectF:
            x0, y0, x1, y1 = view._shown_rect(page, rect)
            return QRectF(
                target.left() + x0 * zoom,
                target.top() + y0 * zoom,
                (x1 - x0) * zoom,
                (y1 - y0) * zoom,
            )

        fill = QColor(accent)
        fill.setAlpha(28)
        for field in fields:
            moving = (
                grab is not None and not grab["new"] and grab["field"] == field and grab["moved"]
            )
            box = frame(grab["rect"] if moving else field.spec.rect)
            colour = LOCKED_COLOR if field.locked else accent
            is_picked = picked is not None and field == picked
            painter.setBrush(fill)
            pen = QPen(colour, max(1.0, (2.0 if is_picked else 1.0) * scale))
            if not is_picked:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(box)
            # (Over what the field already says, neither could be read.)
            free = not field.spec.value or field.spec.kind in (CHECK, RADIO)
            tall = box.height() >= font.pixelSize() + 2
            if free and tall and box.width() >= 3 * font.pixelSize():
                painter.setPen(colour)
                painter.drawText(
                    box.adjusted(3 * scale, 1, -2, -1),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                    _short(field),
                )
            if is_picked and not field.locked:
                painter.setPen(QPen(accent, max(1.0, scale)))
                painter.setBrush(QColor(theme.colours().surface))
                side = HANDLE * scale
                for cx, cy in _corners(grab["rect"] if moving else field.spec.rect):
                    point = view._on_screen(page, (cx, cy), target, zoom)
                    painter.drawRect(QRectF(point.x() - side / 2, point.y() - side / 2, side, side))
        if grab is not None and grab["new"] and grab["page"] == page and grab["moved"]:
            x, y = grab["from"]
            tx, ty = grab["to"]
            painter.setBrush(fill)
            painter.setPen(QPen(accent, max(1.0, 1.5 * scale), Qt.PenStyle.DashLine))
            painter.drawRect(frame((min(x, tx), min(y, ty), max(x, tx), max(y, ty))))
        painter.restore()


def _short(field: DesignField) -> str:
    spec = field.spec
    if spec.kind == RADIO:
        return f"{spec.name}: {spec.on}"
    return spec.name


def _area(rect) -> float:
    return max(0.0, rect[2] - rect[0]) * max(0.0, rect[3] - rect[1])


def _near(first, second) -> bool:
    return all(abs(a - b) <= 0.6 for a, b in zip(first, second, strict=True))


def _corners(rect) -> list[tuple[float, float]]:
    x0, y0, x1, y1 = rect
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _square(rect, fixed) -> tuple[float, float, float, float]:
    """``rect`` made square, keeping the corner ``fixed`` where it is."""
    x0, y0, x1, y1 = rect
    side = max(abs(x1 - x0), abs(y1 - y0))
    fx, fy = fixed
    other_x = x1 if abs(x1 - fx) > abs(x0 - fx) else x0
    other_y = y1 if abs(y1 - fy) > abs(y0 - fy) else y0
    sx = side if other_x >= fx else -side
    sy = side if other_y >= fy else -side
    return (fx, fy, fx + sx, fy + sy)


KIND_ORDER = (TEXT, CHECK, RADIO, COMBO, LIST, DATE, SIGNATURE)
