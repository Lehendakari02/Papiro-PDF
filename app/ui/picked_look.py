"""How something on a page looks, besides its colour: the menu that changes it.

It hangs from "Aspecto", in the small bar over what is picked, and is also in
the menu of the right button: the thickness, the opacity, the dashes and the
fill of a drawing, or the letter of a text, without making it again.
"""

from collections.abc import Callable

from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QMenu, QWidget

from app.core.drawing import WIDTHS
from app.core.marker_styles import TEXT_SIZES
from app.core.notes import MONO, SANS, SERIF

OPACITIES = (1.0, 0.75, 0.5, 0.25)


class LookMenu(QMenu):
    """What can be chosen (``look``, from ``arrange.look_of``).
    ``change(name=value)`` is called with what is chosen."""

    def __init__(
        self,
        title: str,
        look: dict,
        change: Callable[..., object],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(title, parent)
        if "font" in look:
            fonts = (
                (SANS, self.tr("Sin remates (como Arial)")),
                (SERIF, self.tr("Con remates (como Times)")),
                (MONO, self.tr("Máquina de escribir (como Courier)")),
            )
            self._choices(self.tr("Tipo de letra"), look["font"], fonts, lambda v: change(font=v))
        if "size" in look:
            sizes = [(float(size), str(size)) for size in TEXT_SIZES]
            self._choices(self.tr("Tamaño de letra"), look["size"], sizes, lambda v: change(size=v))
        names = (self.tr("Fino"), self.tr("Normal"), self.tr("Grueso"), self.tr("Muy grueso"))
        widths = list(zip(WIDTHS, names, strict=True))
        if "width" in look:
            self._choices(self.tr("Grosor"), look["width"], widths, lambda v: change(width=v))
        if "line_width" in look:
            self._choices(
                self.tr("Grosor de la flecha y el recuadro"),
                look["line_width"],
                widths,
                lambda v: change(line_width=v),
            )
        if "opacity" in look:
            levels = [(level, f"{round(level * 100)} %") for level in OPACITIES]
            self._choices(self.tr("Opacidad"), look["opacity"], levels, lambda v: change(opacity=v))
        for key, name in (
            ("bold", self.tr("Negrita")),
            ("italic", self.tr("Cursiva")),
            ("dashed", self.tr("Línea discontinua")),
            ("fill", self.tr("Relleno claro")),
        ):
            if key in look:
                action = self.addAction(name)
                action.setCheckable(True)
                action.setChecked(bool(look[key]))
                action.toggled.connect(lambda on, k=key: change(**{k: on}))

    def _choices(self, name: str, now, offered, change: Callable) -> None:
        """A menu with one ticked choice. A value that is not among those
        offered is added, so that what it has now is always seen."""
        inside = self.addMenu(name)
        group = QActionGroup(inside)
        if not any(_same(value, now) for value, _ in offered):
            falling = offered[0][0] > offered[-1][0]
            shown = f"{round(now * 100)} %" if falling else f"{now:g}".replace(".", ",")
            offered = sorted([*offered, (now, shown)], reverse=falling)
        for value, text in offered:
            action = inside.addAction(text)
            action.setCheckable(True)
            action.setChecked(_same(value, now))
            group.addAction(action)
            action.triggered.connect(lambda _checked=False, v=value: change(v))


def _same(one, other) -> bool:
    if isinstance(one, str) or isinstance(other, str):
        return one == other
    return abs(one - other) < 0.02
