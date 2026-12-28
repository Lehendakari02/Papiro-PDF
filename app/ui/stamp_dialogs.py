"""The windows of the stamps: a new stamp made of a picture (a company seal,
a logo) and how «Recibido» is put (its number, its time, its heading)."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from app.core import stamps
from app.core.my_signature import SignatureError
from app.core.stamps import Received
from app.ui.form_layout import FormLayout
from app.ui.number_box import NumberBox
from app.ui.signature_dialog import preview_pixmap, upright_picture

PREVIEW_SIZE = (420, 200)


class WordsStampDialog(QDialog):
    """A stamp with words of one's own: what it says, its colour and whether
    the date goes under it, seen as it will be."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Nuevo sello"))
        layout = QVBoxLayout(self)
        label = QLabel(self.tr("Lo que dirá el sello. La primera línea sale más grande:"))
        layout.addWidget(label)
        self.words = QPlainTextEdit()
        self.words.setPlaceholderText(self.tr("Por ejemplo: REGISTRADO"))
        self.words.setAccessibleName(self.tr("Lo que dirá el sello"))
        self.words.setTabChangesFocus(True)
        self.words.setFixedHeight(84)
        label.setBuddy(self.words)
        layout.addWidget(self.words)
        self.dated = QCheckBox(self.tr("Poner debajo la fecha del día en que se pone"))
        layout.addWidget(self.dated)
        form = FormLayout()
        self.color = QComboBox()
        for key, name in (
            (stamps.RED, self.tr("Rojo")),
            (stamps.BLUE, self.tr("Azul")),
            (stamps.GREEN, self.tr("Verde")),
            (stamps.BLACK, self.tr("Negro")),
        ):
            swatch = QPixmap(16, 16)
            swatch.fill(QColor.fromRgbF(*stamps.COLORS[key]))
            self.color.addItem(QIcon(swatch), name, key)
        form.addRow(self.tr("Color:"), self.color)
        layout.addLayout(form)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(PREVIEW_SIZE[0], 130)
        self.preview.setStyleSheet("QLabel { background: white; color: #444; }")
        self.preview.setAccessibleName(self.tr("Cómo queda el sello"))
        layout.addWidget(self.preview)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.save_button = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText(self.tr("Guardar"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr("Cancelar"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.words.textChanged.connect(self._refresh)
        self.dated.toggled.connect(self._refresh)
        self.color.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def stamp(self) -> stamps.Stamp:
        return stamps.own_stamp(
            self.words.toPlainText(), self.color.currentData(), self.dated.isChecked()
        )

    def _refresh(self, *_args) -> None:
        stamp = self.stamp()
        self.save_button.setEnabled(bool(stamp.words))
        if stamp.words:
            png, _words = stamps.own_picture(stamp)
            self.preview.setPixmap(preview_pixmap(png, PREVIEW_SIZE[0] - 20, 110))
        else:
            self.preview.setText(self.tr("Aquí verás cómo queda."))


class PictureStampDialog(QDialog):
    """A stamp made of a picture: a photo or a scan of the company's ink seal,
    or its logo. The paper goes away, as with one's signature."""

    def __init__(self, suggested_name: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Nuevo sello con imagen"))
        self.png = b""  # the cleaned picture, once saved
        self.image_answer: str | None = None  # the tests choose the file here
        self._data = b""
        layout = QVBoxLayout(self)
        intro = QLabel(
            self.tr(
                "Elige una foto o un escaneado del sello de tinta de tu empresa, o su "
                "logotipo. El papel blanco se quita solo y el sello queda guardado en "
                "este ordenador para ponerlo con un clic."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.choose_button = QPushButton(self.tr("Elegir imagen…"))
        self.choose_button.clicked.connect(lambda _checked=False: self.choose_picture())
        row = QHBoxLayout()
        row.addWidget(self.choose_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.preview = QLabel(self.tr("Todavía no has elegido ninguna imagen."))
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(*PREVIEW_SIZE)
        self.preview.setStyleSheet("QLabel { background: white; color: #444; }")
        self.preview.setAccessibleName(self.tr("Cómo queda el sello"))
        layout.addWidget(self.preview)
        self.no_background = QCheckBox(self.tr("Quitar el fondo blanco"))
        self.no_background.setChecked(True)
        self.no_background.setToolTip(
            self.tr("Quítalo si tu logotipo tiene un fondo de color que forma parte de él.")
        )
        self.no_background.toggled.connect(self._clean)
        layout.addWidget(self.no_background)
        form = FormLayout()
        self.name = QLineEdit(suggested_name or self.tr("Sello de empresa"))
        self.name.setMaxLength(60)
        self.name.textChanged.connect(self._refresh)
        form.addRow(self.tr("Nombre del sello:"), self.name)
        layout.addLayout(form)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.save_button = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText(self.tr("Guardar"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr("Cancelar"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._refresh()

    def choose_picture(self) -> bool:
        path = self.image_answer
        if path is None:
            path, _filter = QFileDialog.getOpenFileName(
                self,
                self.tr("Elegir la imagen del sello"),
                "",
                self.tr("Imágenes (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)"),
            )
        if not path:
            return False
        self._data = upright_picture(path)
        self._clean()
        return bool(self.png)

    def _clean(self, *_args) -> None:
        self.png = b""
        if self._data:
            try:
                self.png = stamps.clean_picture(self._data, self.no_background.isChecked())
            except SignatureError:
                self.preview.clear()
                self.preview.setText(
                    self.tr(
                        "No se ve ningún sello en esa imagen. Prueba con una foto del sello "
                        "sobre papel blanco, bien iluminada."
                    )
                )
        if self.png:
            self.preview.setPixmap(preview_pixmap(self.png, *PREVIEW_SIZE))
        self._refresh()

    @property
    def stamp_name(self) -> str:
        return " ".join(self.name.text().split())

    def _refresh(self, *_args) -> None:
        self.save_button.setEnabled(bool(self.png) and bool(self.stamp_name))

    def accept(self) -> None:
        if self.png and self.stamp_name:
            super().accept()


class ReceivedDialog(QDialog):
    """How «Recibido» is put: with an entry number or not, with the time or
    not, the numbers by year, the next number and a heading."""

    def __init__(self, received: Received, headings: list[str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Sello «Recibido»"))
        layout = QVBoxLayout(self)
        self.numbered = QCheckBox(self.tr("Poner número de entrada (uno más cada vez)"))
        self.numbered.setChecked(received.numbered)
        layout.addWidget(self.numbered)
        self.yearly = QCheckBox(self.tr("Empezar en el 1 cada año (2026/0001)"))
        self.yearly.setChecked(received.yearly)
        layout.addWidget(self.yearly)
        self.with_time = QCheckBox(self.tr("Poner la hora además de la fecha"))
        self.with_time.setChecked(received.with_time)
        layout.addWidget(self.with_time)
        form = FormLayout()
        self.next_number = NumberBox()
        self.next_number.setRange(1, 9_999_999)
        self.next_number.setValue(received.number_now(datetime.now()))
        self.next_number.setToolTip(
            self.tr("Cámbialo si ya llevas un registro de entrada en papel o en otro programa.")
        )
        form.addRow(self.tr("Siguiente número:"), self.next_number)
        self.heading = QComboBox()
        self.heading.setEditable(True)
        self.heading.setCompleter(None)  # what is written is what counts
        self.heading.addItem("")
        for name in headings:
            if name and self.heading.findText(name) < 0:
                self.heading.addItem(name)
        self.heading.setCurrentText(received.heading)
        self.heading.setToolTip(
            self.tr("Por ejemplo, el nombre de tu empresa. Puede quedar vacío.")
        )
        form.addRow(self.tr("Encima de «RECIBIDO»:"), self.heading)
        layout.addLayout(form)
        self.numbered.toggled.connect(self._refresh)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.tr("Aceptar"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr("Cancelar"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._received = received
        self._refresh()

    def _refresh(self, *_args) -> None:
        on = self.numbered.isChecked()
        self.yearly.setEnabled(on)
        self.next_number.setEnabled(on)

    def received(self, now: datetime | None = None) -> Received:
        """The settings as chosen here."""
        from dataclasses import replace

        now = now or datetime.now()
        return replace(
            self._received,
            numbered=self.numbered.isChecked(),
            yearly=self.yearly.isChecked(),
            with_time=self.with_time.isChecked(),
            next_number=self.next_number.value(),
            # The number written here is the next one for this year.
            year=now.year,
            heading=" ".join(self.heading.currentText().split())[:60],
        )
