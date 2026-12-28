"""Where «Mis datos» are written: kept only on this computer.

One's own data ("Yo") and as many other profiles as wanted, of a person or of
a company, each with its own page.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.my_data import (
    ADDRESS,
    BIRTH,
    COMPANY,
    COMPANY_ID,
    COMPANY_NAME,
    EMAIL,
    FULL_NAME,
    IBAN,
    ID,
    NAME,
    PERSON,
    PHONE,
    POSTCODE,
    PROVINCE,
    REP_ID,
    REP_NAME,
    REP_ROLE,
    SURNAMES,
    TOWN,
    MyData,
    Profiles,
    iban_looks_wrong,
    id_looks_wrong,
    keys_of,
)
from app.ui.form_layout import FormLayout


def datum_names(widget: QWidget, kind: str = PERSON) -> dict[str, str]:
    """How each datum is called to the user."""
    if kind == COMPANY:
        return {
            COMPANY_NAME: widget.tr("Razón social"),
            COMPANY_ID: widget.tr("CIF / NIF"),
            ADDRESS: widget.tr("Domicilio fiscal"),
            POSTCODE: widget.tr("Código postal"),
            TOWN: widget.tr("Localidad"),
            PROVINCE: widget.tr("Provincia"),
            PHONE: widget.tr("Teléfono"),
            EMAIL: widget.tr("Correo electrónico"),
            IBAN: widget.tr("IBAN"),
            REP_NAME: widget.tr("Representante"),
            REP_ID: widget.tr("DNI del representante"),
            REP_ROLE: widget.tr("Cargo"),
        }
    return {
        NAME: widget.tr("Nombre"),
        SURNAMES: widget.tr("Apellidos"),
        ID: widget.tr("DNI / NIE"),
        BIRTH: widget.tr("Fecha de nacimiento"),
        ADDRESS: widget.tr("Dirección"),
        POSTCODE: widget.tr("Código postal"),
        TOWN: widget.tr("Localidad"),
        PROVINCE: widget.tr("Provincia"),
        PHONE: widget.tr("Teléfono"),
        EMAIL: widget.tr("Correo electrónico"),
        IBAN: widget.tr("IBAN (cuenta)"),
    }


def profile_title(widget: QWidget, profile: MyData) -> str:
    """What a profile is called to the user: "Yo" for one's own."""
    return profile.title or widget.tr("Yo")


class ProfilePage(QWidget):
    """The boxes of one profile."""

    def __init__(self, profile: MyData, own: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = profile.kind
        form = FormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.title: QLineEdit | None = None
        if not own:
            self.title = QLineEdit(profile.title)
            self.title.setAccessibleName(self.tr("Nombre del perfil"))
            self.title.setPlaceholderText(self.tr("Por ejemplo, «Mi empresa»"))
            form.addRow(self.tr("Nombre del perfil"), self.title)
        self.boxes: dict[str, QLineEdit] = {}
        self.warnings: dict[str, QLabel] = {}
        names = datum_names(self, self.kind)
        for key in keys_of(self.kind):
            box = QLineEdit(profile.values.get(key, ""))
            box.setAccessibleName(names[key])
            if key == BIRTH:
                box.setPlaceholderText(self.tr("dd/mm/aaaa"))
            elif key == IBAN:
                box.setPlaceholderText(self.tr("ES00 0000 0000 0000 0000 0000"))
            elif key == REP_ROLE:
                box.setPlaceholderText(self.tr("Administrador único, gerente…"))
            form.addRow(names[key], box)
            self.boxes[key] = box
            if key in (ID, COMPANY_ID, REP_ID, IBAN):
                # A gentle note, never a wall: it can be a passport or a
                # foreign number, and it is saved all the same.
                warning = QLabel()
                warning.setWordWrap(True)
                warning.setVisible(False)
                form.addRow("", warning)
                self.warnings[key] = warning
                box.textChanged.connect(lambda _text, k=key: self._check(k))
                self._check(key)

    def _check(self, key: str) -> None:
        text = self.boxes[key].text()
        if key == IBAN:
            wrong = iban_looks_wrong(text)
            say = self.tr("Revisa el IBAN: los números no cuadran.")
        else:
            wrong = id_looks_wrong(text)
            say = self.tr("Revisa el número: la letra o el dígito de control no cuadra.")
        warning = self.warnings[key]
        warning.setText(say if wrong else "")
        warning.setVisible(wrong)

    def warns(self, key: str) -> bool:
        """Whether the box of ``key`` says its number does not add up."""
        return key in self.warnings and not self.warnings[key].isHidden()

    def profile(self, fallback: str) -> MyData:
        title = self.title.text().strip() or fallback if self.title is not None else ""
        values = {key: box.text() for key, box in self.boxes.items()}
        return MyData.from_setting(values, self.kind, title)


class MyDataDialog(QDialog):
    """``profiles`` is what was written once it is accepted. ``data`` is one's
    own data among them."""

    def __init__(self, data: MyData | Profiles, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        profiles = data if isinstance(data, Profiles) else Profiles((data,))
        self.profiles = profiles
        self.setWindowTitle(self.tr("Mis datos"))
        self.setMinimumWidth(640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        intro = QLabel(
            self.tr(
                "Escríbelos una vez y ponlos en los formularios con un clic. Se guardan "
                "solo en este ordenador y nunca se envían a ningún sitio. Deja en blanco "
                "lo que no quieras guardar. Si rellenas papeles de una empresa, añade "
                "un perfil de empresa."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        middle = QHBoxLayout()
        side = QVBoxLayout()
        self.list = QListWidget()
        self.list.setAccessibleName(self.tr("Perfiles"))
        self.list.setMaximumWidth(200)
        side.addWidget(self.list, 1)
        self.add_person = QPushButton(self.tr("Añadir persona"))
        self.add_person.setToolTip(self.tr("Los datos de otra persona: un familiar, un cliente…"))
        self.add_company = QPushButton(self.tr("Añadir empresa"))
        self.add_company.setToolTip(
            self.tr("Razón social, CIF, domicilio fiscal, IBAN y representante")
        )
        self.remove = QPushButton(self.tr("Quitar perfil"))
        for button in (self.add_person, self.add_company, self.remove):
            side.addWidget(button)
        middle.addLayout(side)
        self.pages = QStackedWidget()
        middle.addWidget(self.pages, 1)
        layout.addLayout(middle)
        for index, profile in enumerate(profiles.profiles):
            self._add_page(profile, own=index == 0)
        self.list.currentRowChanged.connect(self._show)
        self.list.setCurrentRow(0)
        self.add_person.clicked.connect(lambda: self.add_profile(PERSON))
        self.add_company.clicked.connect(lambda: self.add_profile(COMPANY))
        self.remove.clicked.connect(self.remove_profile)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(self.tr("Guardar"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr("Cancelar"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def data(self) -> MyData:
        return self.profiles.mine

    @property
    def boxes(self) -> dict[str, QLineEdit]:
        """The boxes of the profile on show."""
        return self.page(self.list.currentRow()).boxes

    def page(self, index: int) -> ProfilePage:
        return self.pages.widget(index)

    def _add_page(self, profile: MyData, own: bool) -> None:
        page = ProfilePage(profile, own)
        self.pages.addWidget(page)
        self.list.addItem(profile_title(self, profile))
        if page.title is not None:
            page.title.textChanged.connect(lambda text, p=page: self._retitle(p, text))

    def _retitle(self, page: ProfilePage, text: str) -> None:
        row = self.pages.indexOf(page)
        if row >= 0:
            self.list.item(row).setText(text.strip() or self._fallback(page.kind))

    def _fallback(self, kind: str) -> str:
        return self.tr("Mi empresa") if kind == COMPANY else self.tr("Otra persona")

    def _show(self, row: int) -> None:
        if row >= 0:
            self.pages.setCurrentIndex(row)
        self.remove.setEnabled(row > 0)  # "Yo" stays

    def add_profile(self, kind: str) -> ProfilePage:
        """A new empty profile, shown at once to be written."""
        titles = {self.list.item(row).text() for row in range(self.list.count())}
        title, number = self._fallback(kind), 2
        while title in titles:
            title, number = f"{self._fallback(kind)} {number}", number + 1
        values = {}
        if kind == COMPANY:
            # Who represents one's company is most often oneself.
            mine = self.page(0).profile("")
            values = {REP_NAME: mine.value(FULL_NAME), REP_ID: mine.value(ID)}
        self._add_page(MyData.from_setting(values, kind, title), own=False)
        self.list.setCurrentRow(self.list.count() - 1)
        page = self.page(self.list.count() - 1)
        page.title.setFocus()
        page.title.selectAll()
        return page

    def remove_profile(self) -> None:
        row = self.list.currentRow()
        if row <= 0:
            return
        page = self.page(row)
        self.pages.removeWidget(page)
        page.deleteLater()
        self.list.takeItem(row)
        self.list.setCurrentRow(min(row, self.list.count() - 1))

    def accept(self) -> None:
        found = []
        for row in range(self.pages.count()):
            page = self.page(row)
            found.append(page.profile(self._fallback(page.kind)))
        self.profiles = Profiles(tuple(found))
        super().accept()
