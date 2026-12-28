"""«Números de página y marca de agua»: what goes on the pages, seen before."""

from __future__ import annotations

import contextlib
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QRadioButton,
    QSlider,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core import page_marks, stamps
from app.core.my_signature import SignatureError
from app.core.page_marks import (
    BOTTOM_CENTER,
    CENTER,
    NUMBER_STYLES,
    PAGE,
    POINTS_PER_CM,
    TOTAL,
    WATERMARK_COLOR,
    WATERMARK_SIZES,
    WHOLE_PAGE,
    PageMarks,
    Watermark,
)
from app.ui.color_box import ColorBox
from app.ui.form_layout import FormLayout
from app.ui.number_box import DecimalBox, NumberBox
from app.ui.picture_input import from_file

SETTING = "numeros_y_marca"  # what was chosen last time
PREVIEW_WIDTH = 260

# Words offered for the watermark; any other can be written.
WATERMARK_WORDS = (
    "COPIA",
    "BORRADOR",
    "CONFIDENCIAL",
    "ORIGINAL",
    "NO VÁLIDO",
    "ANULADO",
    "MUESTRA",
    "URGENTE",
)
OWN_STYLE = "propio"  # the number with a text before and after it
TEXT_STRENGTH, PICTURE_STRENGTH = 30, 25  # what is read under it is still read
SIX = 6  # figures: how the pages of a file are numbered, «000001»


def _ink_colors(tr):
    return (
        ("gris", tr("Gris"), WATERMARK_COLOR),
        ("rojo", tr("Rojo"), (0.8, 0.1, 0.1)),
        ("azul", tr("Azul"), (0.1, 0.25, 0.75)),
        ("negro", tr("Negro"), (0.0, 0.0, 0.0)),
    )


def _paper_colors(tr):
    return (
        ("crema", tr("Crema"), (1.0, 0.96, 0.86)),
        ("amarillo", tr("Amarillo claro"), (1.0, 0.98, 0.72)),
        ("verde", tr("Verde claro"), (0.87, 0.96, 0.86)),
        ("azul", tr("Azul claro"), (0.86, 0.93, 1.0)),
        ("rosa", tr("Rosa claro"), (1.0, 0.9, 0.92)),
        ("gris", tr("Gris claro"), (0.93, 0.93, 0.93)),
    )


SIDES = ("left", "center", "right")


def _place_names(tr) -> dict[str, str]:
    return {
        "bottom-center": tr("Abajo, en el centro"),
        "bottom-right": tr("Abajo, a la derecha"),
        "bottom-left": tr("Abajo, a la izquierda"),
        "top-center": tr("Arriba, en el centro"),
        "top-right": tr("Arriba, a la derecha"),
        "top-left": tr("Arriba, a la izquierda"),
    }


class PageMarksDialog(QDialog):
    """After ``exec()`` returns ``Accepted``: ``order()`` is what to do
    (with ``removing`` True, take away the ones there are).

    ``path`` and ``password`` are those of the document, to show how a page
    will look; ``count`` is how many pages it has, ``page`` the one being read.
    With ``several`` it is for many documents at once: ``path`` is the first
    one, there is no last page, and ``continuous`` says whether the numbers go
    on from one to the next.
    """

    def __init__(
        self,
        parent: QWidget | None,
        path: Path | None,
        password: str | None,
        count: int,
        has_marks: bool,
        remembered: dict | None = None,
        name: str = "",
        several: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Números de página y marca de agua"))
        self.path, self.password, self.count, self.name = path, password, count, name
        self.several = several
        self.removing = False
        self.several_wanted = False  # «En varios documentos…» was pressed
        self.image_answer: str | None = None  # the tests choose the picture here
        remembered = remembered if isinstance(remembered, dict) else {}

        intro = QLabel(
            self.tr(
                "Se pone lo mismo en todos los documentos, cada uno en su copia. Se ve igual en "
                "cualquier programa, también al imprimir."
            )
            if several
            else self.tr(
                "Se escriben en las páginas y se ven igual en cualquier programa, también al "
                "imprimir. Si luego añades o quitas páginas, ponlos otra vez: se cambian los "
                "de antes, no se escriben encima. Deshacer los quita."
            )
        )
        intro.setWordWrap(True)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._numbers_tab(remembered), "")
        self.tabs.addTab(self._watermark_tab(remembered), "")
        self.tabs.addTab(self._paper_tab(remembered), "")
        pages_box = self._pages_box()

        # ---- how it looks
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setMinimumSize(PREVIEW_WIDTH, int(PREVIEW_WIDTH * 1.42))
        self.picture.setAccessibleName(self.tr("Cómo queda la página"))
        self.picture_title = QLabel()
        self.picture_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.before_button, self.after_button = QToolButton(), QToolButton()
        titles = QHBoxLayout()
        titles.addWidget(self.picture_title, 1)
        for button, text, name, step in (
            (self.before_button, "‹", self.tr("Página anterior"), -1),
            (self.after_button, "›", self.tr("Página siguiente"), 1),
        ):
            button.setText(text)
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.clicked.connect(lambda _checked=False, by=step: self._move(by))
            titles.addWidget(button)
        self._shown = 0  # the page seen, counting from the first that has them
        self._no_look = False  # it cannot be known: not tried again
        self._look: page_marks.PageLook | None = None  # to see if the numbers fall on something
        self.warning = QLabel()
        self.warning.setObjectName("dialogError")
        self.warning.setWordWrap(True)
        self.warning.setMaximumWidth(PREVIEW_WIDTH)
        self.move_button = QPushButton(self.tr("Buscarles un sitio libre"))
        self.move_button.setToolTip(
            self.tr("Cambia la distancia al borde a la más cercana donde no haya nada debajo")
        )
        self.move_button.clicked.connect(self._find_room)
        seen = QVBoxLayout()
        seen.addLayout(titles)
        seen.addWidget(self.picture, 1)
        seen.addWidget(self.warning)
        seen.addWidget(self.move_button)
        self.warning.hide()
        self.move_button.hide()

        left = QVBoxLayout()
        left.addWidget(self.tabs, 1)
        left.addWidget(pages_box)
        middle = QHBoxLayout()
        middle.addLayout(left, 1)
        middle.addLayout(seen)

        buttons = QDialogButtonBox()
        self.put_button = buttons.addButton(
            self.tr("Aceptar") if several else self.tr("&Poner"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        self.remove_button = QPushButton(self.tr("&Quitar los que hay"))
        self.remove_button.setToolTip(
            self.tr(
                "Quita los números, el encabezado, el pie, la marca de agua y el color de fondo "
                "puestos con este programa."
            )
        )
        self.remove_button.clicked.connect(self._remove)
        buttons.addButton(self.remove_button, QDialogButtonBox.ButtonRole.ResetRole)
        self.remove_button.setVisible(has_marks)
        self.several_button = QPushButton(self.tr("En &varios documentos…"))
        self.several_button.setToolTip(
            self.tr(
                "Ponerlo en muchos archivos a la vez, con la numeración seguida de uno a otro "
                "si quieres (por ejemplo, un expediente)."
            )
        )
        self.several_button.clicked.connect(self._several)
        buttons.addButton(self.several_button, QDialogButtonBox.ButtonRole.ResetRole)
        self.several_button.setVisible(not several)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addLayout(middle)
        layout.addWidget(buttons)

        for button in (
            self.move_button,
            self.remove_button,
            self.several_button,
            self.choose_button,
        ):
            button.setAutoDefault(False)  # Enter is always «Poner»
        self.put_button.setDefault(True)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._show_preview)
        for signal in (
            self.numbers.toggled,
            self.number_place.currentIndexChanged,
            self.number_style.currentIndexChanged,
            self.before.textChanged,
            self.after.textChanged,
            self.digits.currentIndexChanged,
            self.header.textChanged,
            self.footer.textChanged,
            self.header_side.currentIndexChanged,
            self.footer_side.currentIndexChanged,
            self.text_color.currentIndexChanged,
            self.watermark.toggled,
            self.with_text.toggled,
            self.word.currentTextChanged,
            self.diagonal.toggled,
            self.picture_place.currentIndexChanged,
            self.mark_size.currentIndexChanged,
            self.color.currentIndexChanged,
            self.strength.valueChanged,
            self.behind.toggled,
            self.paper.toggled,
            self.paper_color.currentIndexChanged,
            self.some_pages.toggled,
            self.first_page.valueChanged,
            self.last_page.valueChanged,
            self.start.valueChanged,
            self.font_size.valueChanged,
            self.distance.valueChanged,
        ):
            signal.connect(self._changed)
        # The numbers come ticked for those who want them. Who goes straight to
        # the watermark wants only that, and did not ask for them.
        self._offered = "numerar" not in remembered
        self.numbers.clicked.connect(self._numbers_asked)
        for widget in (self.number_place, self.number_style, self.digits):
            widget.activated.connect(self._numbers_asked)
        for widget in (self.start, self.font_size, self.distance):
            widget.valueChanged.connect(self._numbers_asked)
        for box in (self.watermark, self.paper):
            box.clicked.connect(self._other_asked)
        self._changed()
        self._show_preview()

    # ---- the tabs

    def _numbers_tab(self, remembered: dict) -> QWidget:
        self.numbers = QCheckBox(self.tr("&Numerar las páginas"))
        self.numbers.setChecked(remembered.get("numerar", True) is not False)
        self.number_place = QComboBox()
        for place, label in _place_names(self.tr).items():
            self.number_place.addItem(label, place)
        self._select(self.number_place, remembered.get("donde", BOTTOM_CENTER))
        self.number_style = QComboBox()
        styles = [self.tr(style) for style in NUMBER_STYLES]  # «Page {página} of {total}»
        for style in styles:
            self.number_style.addItem(page_marks.page_number_text(style), style)
        self.number_style.addItem(self.tr("Con un texto delante o detrás"), OWN_STYLE)
        self._select(
            self.number_style, remembered.get("como", OWN_STYLE if self.several else styles[2])
        )
        self.before = QLineEdit(str(remembered.get("delante", "")))
        self.before.setPlaceholderText(self.tr("Delante: EXP-"))
        self.before.setAccessibleName(self.tr("Texto delante del número"))
        self.after = QLineEdit(str(remembered.get("detras", "")))
        self.after.setPlaceholderText(self.tr("Detrás: /2026"))
        self.after.setAccessibleName(self.tr("Texto detrás del número"))
        self.own_row = QWidget()
        own = QHBoxLayout(self.own_row)
        own.setContentsMargins(0, 0, 0, 0)
        self.own_sample = QLabel()
        own.addWidget(self.before, 1)
        own.addWidget(self.own_sample)
        own.addWidget(self.after, 1)
        self.digits = QComboBox()
        self.digits.setAccessibleName(self.tr("Cifras del número"))
        self.digits.addItem("1, 2, 3…", 0)
        for figures in range(2, 9):
            self.digits.addItem("1".zfill(figures), figures)
        self._select(self.digits, remembered.get("cifras", SIX if self.several else 0))
        self.start = NumberBox()
        self.start.setRange(0, 99_999_999)
        self.start.setValue(1)
        self.start.setAccessibleName(self.tr("Número de la primera página"))
        self.continuous_box = QCheckBox(
            self.tr("&Numeración seguida: cada documento sigue donde acaba el anterior")
        )
        self.continuous_box.setChecked(remembered.get("seguida", True) is not False)
        self.continuous_box.setVisible(self.several)
        numbers_box = QGroupBox(self.tr("Números de página"))
        form = FormLayout(numbers_box)
        form.addRow(self.numbers)
        form.addRow(self.tr("&Dónde:"), self.number_place)
        form.addRow(self.tr("&Cómo:"), self.number_style)
        form.addRow("", self.own_row)
        figures_row = QHBoxLayout()
        figures_row.addWidget(self.digits)
        figures_row.addStretch(1)
        figures_row.addWidget(QLabel(self.tr("Empieza en:")))
        figures_row.addWidget(self.start)
        figures_label = QLabel(self.tr("Ci&fras:"))
        figures_label.setBuddy(self.digits)
        form.addRow(figures_label, figures_row)
        form.addRow(self.continuous_box)
        self.numbers_form = form

        # ---- header and footer
        self.header = QLineEdit(str(remembered.get("encabezado", "")))
        self.footer = QLineEdit(str(remembered.get("pie", "")))
        self.header_side = self._side_box(remembered.get("lado_encabezado", "left"))
        self.footer_side = self._side_box(remembered.get("lado_pie", "left"))
        texts_box = QGroupBox(self.tr("Encabezado y pie"))
        texts_grid = QGridLayout(texts_box)
        for row, (label, edit, side) in enumerate(
            (
                (self.tr("&Arriba:"), self.header, self.header_side),
                (self.tr("Aba&jo:"), self.footer, self.footer_side),
            )
        ):
            edit.setPlaceholderText(self.tr("Por ejemplo: Contrato de alquiler"))
            edit.setMinimumWidth(220)
            edit.setAccessibleName(label.replace("&", "").rstrip(":"))
            tag = QLabel(label)
            tag.setBuddy(edit)
            texts_grid.addWidget(tag, row, 0)
            texts_grid.addWidget(edit, row, 1)
            texts_grid.addWidget(side, row, 2)
            texts_grid.addWidget(self._insert_button(edit), row, 3)
        texts_grid.setColumnStretch(1, 1)

        # ---- letters
        self.font_size = NumberBox()
        self.font_size.setRange(6, 36)
        self.font_size.setSuffix(" pt")
        self.font_size.setValue(self._number(remembered.get("letra"), 10, 6, 36))
        self.font_size.setAccessibleName(self.tr("Tamaño de la letra"))
        self.text_color = ColorBox(
            sorted(_ink_colors(self.tr), key=lambda item: item[0] != "negro"),
            remembered.get("color_letra", "negro"),
        )
        self.text_color.setAccessibleName(self.tr("Color de la letra"))
        self.distance = DecimalBox()
        self.distance.setRange(0.3, 5.0)
        self.distance.setSingleStep(0.1)
        self.distance.setDecimals(1)
        self.distance.setSuffix(" cm")
        try:
            self.distance.setValue(float(remembered.get("distancia", 1.0)))
        except (TypeError, ValueError):
            self.distance.setValue(1.0)
        letters = QHBoxLayout()
        letters_label = QLabel(self.tr("L&etra:"))
        letters_label.setBuddy(self.font_size)
        distance_label = QLabel(self.tr("Distancia al b&orde:"))
        distance_label.setBuddy(self.distance)
        letters.addWidget(letters_label)
        letters.addWidget(self.font_size)
        letters.addWidget(self.text_color)
        letters.addStretch(1)
        letters.addWidget(distance_label)
        letters.addWidget(self.distance)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(numbers_box)
        layout.addWidget(texts_box)
        layout.addLayout(letters)
        layout.addStretch(1)
        return page

    def _watermark_tab(self, remembered: dict) -> QWidget:
        self.watermark = QCheckBox(self.tr("Poner una &marca de agua"))
        self.watermark.setChecked(remembered.get("marca", False) is True)
        self.with_text = QRadioButton(self.tr("Un te&xto"))
        self.with_picture = QRadioButton(self.tr("Una ima&gen (un logotipo)"))
        what = QButtonGroup(self)
        what.addButton(self.with_text)
        what.addButton(self.with_picture)

        self.word = QComboBox()
        self.word.setEditable(True)
        self.word.setCompleter(None)  # what is written is what counts
        self.word.addItems(WATERMARK_WORDS)
        self.word.setCurrentText(str(remembered.get("texto_marca", WATERMARK_WORDS[0])))
        self.word.setAccessibleName(self.tr("Texto de la marca de agua"))
        self.diagonal = QRadioButton(self.tr("En dia&gonal"))
        self.level = QRadioButton(self.tr("&Horizontal"))
        direction = QButtonGroup(self)
        for button in (self.diagonal, self.level):
            direction.addButton(button)
        (self.diagonal if remembered.get("diagonal", True) is not False else self.level).setChecked(
            True
        )
        directions = QHBoxLayout()
        directions.addWidget(self.diagonal)
        directions.addWidget(self.level)
        directions.addStretch(1)
        self.directions = QWidget()
        self.directions.setLayout(directions)
        directions.setContentsMargins(0, 0, 0, 0)
        self.color = ColorBox(_ink_colors(self.tr), remembered.get("color_marca", "gris"))

        self.image = b""  # as it goes on the page
        self.image_path = ""
        self.choose_button = QPushButton(self.tr("Elegir imagen…"))
        self.choose_button.clicked.connect(lambda _checked=False: self.choose_picture())
        self.image_name = QLabel(self.tr("Ninguna"))
        self.image_name.setTextFormat(Qt.TextFormat.PlainText)
        image_row = QHBoxLayout()
        image_row.setContentsMargins(0, 0, 0, 0)
        image_row.addWidget(self.choose_button)
        image_row.addWidget(self.image_name, 1)
        self.image_row = QWidget()
        self.image_row.setLayout(image_row)
        self.no_background = QCheckBox(self.tr("Quitar el fondo blanco de la imagen"))
        self.no_background.setChecked(remembered.get("sin_fondo", True) is not False)
        self.no_background.toggled.connect(lambda _on: self._read_picture())
        self.picture_place = QComboBox()
        self.picture_place.addItem(self.tr("En el centro de la página"), CENTER)
        for place, label in _place_names(self.tr).items():
            self.picture_place.addItem(label, place)
        self.picture_place.addItem(self.tr("En toda la página (papel con membrete)"), WHOLE_PAGE)
        self._select(self.picture_place, remembered.get("donde_imagen", CENTER))
        self.picture_place.activated.connect(self._place_chosen)

        self.mark_size = QComboBox()
        size_names = (self.tr("Pequeña"), self.tr("Mediana"), self.tr("Grande"))
        for label, value in zip(size_names, WATERMARK_SIZES, strict=True):
            self.mark_size.addItem(label, value)
        self._select(self.mark_size, remembered.get("tamano_marca", WATERMARK_SIZES[1]))
        self.strength = QSlider(Qt.Orientation.Horizontal)
        self.strength.setRange(10, 100)
        self.strength.setSingleStep(5)
        self.strength.setPageStep(10)
        self._strengths = {
            True: self._number(remembered.get("intensidad"), TEXT_STRENGTH, 10, 100),
            False: self._number(remembered.get("intensidad_imagen"), PICTURE_STRENGTH, 10, 100),
        }
        self.strength.setAccessibleName(self.tr("Intensidad de la marca de agua"))
        self.strength.setToolTip(
            self.tr("Más suave deja leer mejor lo que hay debajo; más fuerte se ve más.")
        )
        self.behind = QCheckBox(self.tr("De&trás del texto de la página"))
        self.behind.setChecked(remembered.get("detras_del_texto", False) is True)

        page = QWidget()
        form = FormLayout(page)
        form.addRow(self.watermark)
        kinds = QHBoxLayout()
        kinds.addWidget(self.with_text)
        kinds.addWidget(self.with_picture)
        kinds.addStretch(1)
        form.addRow(self.tr("Qué poner:"), kinds)
        form.addRow(self.tr("&Texto:"), self.word)
        form.addRow(self.tr("Dirección:"), self.directions)
        form.addRow(self.tr("Co&lor:"), self.color)
        form.addRow(self.tr("Imagen:"), self.image_row)
        form.addRow("", self.no_background)
        form.addRow(self.tr("&Dónde:"), self.picture_place)
        form.addRow(self.tr("Tama&ño:"), self.mark_size)
        form.addRow(self.tr("&Intensidad:"), self.strength)
        form.addRow(self.behind)
        self.mark_form = form
        image = remembered.get("imagen")
        if isinstance(image, str) and image and Path(image).is_file():
            self.image_path = image
            self._read_picture()
        with_picture = remembered.get("con_imagen") is True and bool(self.image)
        (self.with_picture if with_picture else self.with_text).setChecked(True)
        self.strength.setValue(self._strengths[not with_picture])
        self.with_text.toggled.connect(self._kind_changed)
        return page

    def _paper_tab(self, remembered: dict) -> QWidget:
        self.paper = QCheckBox(self.tr("Poner un color de &fondo en las páginas"))
        self.paper.setChecked(remembered.get("fondo", False) is True)
        self.paper_color = ColorBox(_paper_colors(self.tr), remembered.get("color_fondo", "crema"))
        self.paper_color.setAccessibleName(self.tr("Color de fondo"))
        note = QLabel(
            self.tr(
                "Como si el papel fuera de ese color. Vale también en las páginas escaneadas: "
                "el blanco toma el color y las letras no cambian. Se imprime. Si solo quieres "
                "leer más cómodo en la pantalla, usa «Modo lectura»."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        page = QWidget()
        form = FormLayout(page)
        form.addRow(self.paper)
        form.addRow(self.tr("Co&lor:"), self.paper_color)
        form.addRow(note)
        return page

    def _pages_box(self) -> QGroupBox:
        most = 99_999 if self.several else max(1, self.count)
        self.every_page = QRadioButton(self.tr("&Todas las páginas"))
        self.some_pages = QRadioButton(self.tr("De&sde la"))
        pages_group = QButtonGroup(self)
        pages_group.addButton(self.every_page)
        pages_group.addButton(self.some_pages)
        self.every_page.setChecked(True)
        self.first_page = NumberBox()
        self.first_page.setRange(1, most)
        self.last_page = NumberBox()
        self.last_page.setRange(1, most)
        self.last_page.setValue(most)
        self.first_page.setAccessibleName(self.tr("Primera página"))
        self.last_page.setAccessibleName(self.tr("Última página"))
        self.until = QLabel(self.tr("de cada documento") if self.several else self.tr("hasta la"))
        self.last_page.setVisible(not self.several)
        pages_box = QGroupBox(self.tr("En qué páginas"))
        row = QHBoxLayout(pages_box)
        row.addWidget(self.every_page)
        row.addSpacing(16)
        row.addWidget(self.some_pages)
        row.addWidget(self.first_page)
        row.addWidget(self.until)
        row.addWidget(self.last_page)
        row.addStretch(1)
        return pages_box

    # ---- the picture

    def choose_picture(self) -> bool:
        path = self.image_answer
        if path is None:
            path, _filter = QFileDialog.getOpenFileName(
                self,
                self.tr("Elegir la imagen de la marca de agua"),
                self.image_path,
                self.tr("Imágenes (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)"),
            )
        if not path:
            return False
        self.image_path = str(path)
        self._read_picture()
        self._changed()
        return bool(self.image)

    def _read_picture(self) -> None:
        """The picture as it goes on the page. A sheet with a letterhead goes
        whole: cutting its white would move what it has."""
        if not self.image_path:
            return
        data = from_file(self.image_path) or b""
        whole = self.picture_place.currentData() == WHOLE_PAGE
        if data and self.no_background.isChecked() and not whole:
            with contextlib.suppress(SignatureError):  # all white, or too faint: as it is
                data = stamps.clean_picture(data)
        self.image = data
        self.image_name.setText(
            Path(self.image_path).name if data else self.tr("Esa imagen no se puede leer.")
        )
        if hasattr(self, "_timer"):
            self._changed()

    def _kind_changed(self, text: bool) -> None:
        self._strengths[not text] = self.strength.value()
        self.strength.setValue(self._strengths[text])

    def _place_chosen(self, _index: int) -> None:
        """In the middle a logo is seen through; at a corner or as the paper of
        the page it is seen as it is."""
        middle = self.picture_place.currentData() == CENTER
        if self.strength.value() in (PICTURE_STRENGTH, 100):
            self.strength.setValue(PICTURE_STRENGTH if middle else 100)
        if self.picture_place.currentData() == WHOLE_PAGE:
            self.behind.setChecked(True)
        self._read_picture()

    # ---- pieces

    @staticmethod
    def _select(box: QComboBox, data) -> None:
        index = box.findData(data)
        if index >= 0:
            box.setCurrentIndex(index)

    @staticmethod
    def _number(value, default: int, lowest: int, highest: int) -> int:
        try:
            return max(lowest, min(highest, int(value)))
        except (TypeError, ValueError):
            return default

    def _side_box(self, side) -> QComboBox:
        box = QComboBox()
        for key, label in zip(
            SIDES,
            (self.tr("A la izquierda"), self.tr("En el centro"), self.tr("A la derecha")),
            strict=True,
        ):
            box.addItem(label, key)
        self._select(box, side)
        box.setAccessibleName(self.tr("Dónde va el texto"))
        return box

    def _insert_button(self, edit: QLineEdit) -> QToolButton:
        """«Añadir»: the number of the page, the total, today's date or the
        name of the document, put where the cursor is."""
        button = QToolButton()
        button.setObjectName("insertButton")
        button.setText(self.tr("Añadir"))
        button.setToolTip(self.tr("Añadir el número de página, la fecha o el nombre"))
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        for label, text in (
            (self.tr("Número de página"), PAGE),
            (self.tr("Número de páginas en total"), TOTAL),
            (self.tr("Fecha de hoy"), date.today().strftime("%d/%m/%Y")),
            (self.tr("Nombre del documento"), self.name),
        ):
            if text:
                action = menu.addAction(label)
                action.triggered.connect(lambda _=False, e=edit, t=text: e.insert(t))
        button.setMenu(menu)
        return button

    # ---- answers

    def _range(self) -> tuple[int, int]:
        if self.several:  # up to the last one of each
            first = self.first_page.value() - 1 if self.some_pages.isChecked() else 0
            return first, first
        if self.every_page.isChecked() or self.count <= 0:
            return 0, max(0, self.count - 1)
        first, last = self.first_page.value() - 1, self.last_page.value() - 1
        return min(first, last), max(first, last)

    def order(self) -> PageMarks:
        """What the choices put on the pages (empty when ``removing``)."""
        if self.removing:
            return page_marks.remove_all(self.count)
        pairs = []
        if self.numbers.isChecked():
            pairs.append((self.number_place.currentData(), self._number_text()))
        pairs.append((f"top-{self.header_side.currentData()}", self.header.text()))
        pairs.append((f"bottom-{self.footer_side.currentData()}", self.footer.text()))
        first, last = self._range()
        return PageMarks(
            texts=page_marks.place_texts(pairs),
            watermark=self._mark(),
            first=first,
            last=last,
            start=self.start.value(),
            font_size=float(self.font_size.value()),
            color=self.text_color.color,
            distance=self.distance.value() * POINTS_PER_CM,
            count=self.count,
            background=self.paper_color.color if self.paper.isChecked() else None,
            digits=self.digits.currentData(),
        )

    def _number_text(self) -> str:
        style = self.number_style.currentData()
        if style == OWN_STYLE:
            return f"{self.before.text()}{PAGE}{self.after.text()}"
        return style

    def _mark(self) -> Watermark | None:
        if not self.watermark.isChecked():
            return None
        word = " ".join(self.word.currentText().split())
        text = self.with_text.isChecked()
        if not (word if text else self.image):
            return None
        return Watermark(
            word if text else "",
            self.color.color,
            self.strength.value() / 100,
            self.diagonal.isChecked(),
            float(self.mark_size.currentData()),
            b"" if text else self.image,
            CENTER if text else self.picture_place.currentData(),
            self.behind.isChecked(),
        )

    def summary(self) -> str:
        """What is put, in a line."""
        order = self.order()
        parts = []
        if self.numbers.isChecked():
            number = str(order.start).zfill(order.digits)
            sample = self._number_text().replace(PAGE, number).replace(TOTAL, "…").strip()
            parts.append(
                self.tr("números seguidos desde «{0}»").format(sample)
                if self.continuous
                else self.tr("números («{0}»)").format(sample)
            )
        if self.header.text().strip() or self.footer.text().strip():
            parts.append(self.tr("encabezado o pie"))
        mark = order.watermark
        if mark is not None:
            parts.append(
                self.tr("la imagen «{0}»").format(Path(self.image_path).name)
                if mark.picture
                else self.tr("la marca de agua «{0}»").format(mark.text)
            )
        if order.background is not None:
            parts.append(self.tr("color de fondo"))
        text = ", ".join(parts)
        return text[:1].upper() + text[1:]

    @property
    def continuous(self) -> bool:
        return self.several and self.numbers.isChecked() and self.continuous_box.isChecked()

    def remembered_choice(self) -> dict:
        strengths = {**self._strengths, self.with_text.isChecked(): self.strength.value()}
        return {
            "numerar": self.numbers.isChecked(),
            "donde": self.number_place.currentData(),
            "como": self.number_style.currentData(),
            "delante": self.before.text(),
            "detras": self.after.text(),
            "cifras": self.digits.currentData(),
            "seguida": self.continuous_box.isChecked(),
            "encabezado": self.header.text(),
            "lado_encabezado": self.header_side.currentData(),
            "pie": self.footer.text(),
            "lado_pie": self.footer_side.currentData(),
            "marca": self.watermark.isChecked(),
            "texto_marca": self.word.currentText(),
            "diagonal": self.diagonal.isChecked(),
            "tamano_marca": self.mark_size.currentData(),
            "color_marca": self.color.remembered(),
            "intensidad": strengths[True],
            "con_imagen": self.with_picture.isChecked(),
            "imagen": self.image_path if self.image else "",
            "sin_fondo": self.no_background.isChecked(),
            "donde_imagen": self.picture_place.currentData(),
            "intensidad_imagen": strengths[False],
            "detras_del_texto": self.behind.isChecked(),
            "fondo": self.paper.isChecked(),
            "color_fondo": self.paper_color.remembered(),
            "color_letra": self.text_color.remembered(),
            "letra": self.font_size.value(),
            "distancia": self.distance.value(),
        }

    def _changed(self, *_args) -> None:
        numbers = self.numbers.isChecked()
        own = self.number_style.currentData() == OWN_STYLE
        for widget in (
            self.number_place, self.number_style, self.own_row, self.digits, self.continuous_box
        ):  # fmt: skip
            widget.setEnabled(numbers)
        self.numbers_form.setRowVisible(self.own_row, own)
        self.own_sample.setText(str(self.start.value()).zfill(self.digits.currentData()))
        mark, text = self.watermark.isChecked(), self.with_text.isChecked()
        whole = self.picture_place.currentData() == WHOLE_PAGE
        for widget, shown in (
            (self.word, text),
            (self.directions, text),
            (self.color, text),
            (self.image_row, not text),
            (self.no_background, not text and not whole),
            (self.picture_place, not text),
            (self.mark_size, text or not whole),
        ):
            self.mark_form.setRowVisible(widget, shown)
            widget.setEnabled(mark)
        for widget in (self.with_text, self.with_picture, self.strength, self.behind):
            widget.setEnabled(mark)
        self.paper_color.setEnabled(self.paper.isChecked())
        some = self.some_pages.isChecked()
        self.first_page.setEnabled(some)
        self.last_page.setEnabled(some)
        order = self.order()
        # What is put in each tab is seen without opening it.
        for index, (title, on) in enumerate(
            (
                (self.tr("Números y textos"), bool(order.texts)),
                (self.tr("Marca de agua"), order.watermark is not None),
                (self.tr("Color de fondo"), order.background is not None),
            )
        ):
            self.tabs.setTabText(index, f"✓ {title}" if on else title)
        self.put_button.setEnabled(not order.empty)
        self._timer.start()

    def _show_preview(self) -> None:
        order = self.order()
        last = order.first if self.several else order.last
        self._shown = max(0, min(self._shown, last - order.first))
        number = order.first + self._shown
        self.picture_title.setText(self.tr("Página {0}").format(number + 1))
        for button in (self.before_button, self.after_button):
            button.setVisible(last > order.first)
        self.before_button.setEnabled(number > order.first)
        self.after_button.setEnabled(number < last)
        self._warn(order)
        try:
            png = page_marks.preview(self.path, self.password, number, order, PREVIEW_WIDTH)
        except Exception as error:  # a damaged file: the window still works
            self.picture.setText(self.tr("No se puede enseñar la página."))
            self.picture.setToolTip(str(error))
            return
        picture = QPixmap()
        picture.loadFromData(png, "PNG")
        self.picture.setPixmap(picture)

    def _numbers_asked(self, *_what) -> None:
        self._offered = False

    def _other_asked(self, on: bool) -> None:
        if on and self._offered:
            self.numbers.setChecked(False)
            self._offered = False

    def _move(self, step: int) -> None:
        self._shown += step
        self._show_preview()

    def _warn(self, order: PageMarks) -> None:
        """Say it when the numbers or the texts fall on something written."""
        found = None
        if order.texts and self.path is not None and not self._no_look:
            try:
                if self._look is None:
                    self._look = page_marks.PageLook(self.path, self.password)
                found = self._look.first_taken(order)
            except Exception:  # a damaged file or a huge one: it is only a help
                found = None
                self._no_look = True
        self.warning.setVisible(found is not None)
        self.move_button.setVisible(found is not None)
        if found is not None:
            self.warning.setText(
                self.tr(
                    "En la página {0}, los números o textos caen encima de algo escrito."
                ).format(found + 1)
            )

    def _find_room(self) -> None:
        distance = self._look.free_distance(self.order()) if self._look is not None else None
        if distance is None:
            self.warning.setText(
                self.tr("A esa altura no hay sitio libre en todas. Prueba en otro lado de la hoja.")
            )
            self.move_button.hide()
            return
        self.distance.setValue(distance / POINTS_PER_CM)

    def done(self, result: int) -> None:
        if self._look is not None:
            self._look.close()
            self._look = None
        super().done(result)

    def _several(self) -> None:
        self.several_wanted = True
        self.reject()

    def _remove(self) -> None:
        self.removing = True
        self.accept()
