"""Choose the certificate to sign with: one installed in Windows or a file."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core import windows_store
from app.core.signing_base import (
    CertificateExpired,
    NotForSigning,
    SigningError,
    load_p12_signer,
    store_signer,
)
from app.core.windows_store import StoreCertificate, StoreError


def describe_certificate(certificate: StoreCertificate, tr=str) -> str:
    """One line for the list: who, issued by whom, until when."""
    text = tr("{0}\nEmitido por {1} · Caduca el {2}").format(
        certificate.name, certificate.issuer, certificate.valid_until.strftime("%d/%m/%Y")
    )
    if certificate.dnie:
        text += tr(" · DNIe")
    if not certificate.is_valid_now():
        text += tr(" · CADUCADO o todavía no válido")
    elif not certificate.personal:
        text += tr(" · Es del ordenador, no identifica a una persona")
    elif not certificate.for_signing and certificate.dnie:
        text += tr(" · Es el de identificarse; para firmar se usa el de FIRMA")
    elif not certificate.for_signing:
        text += tr(" · No sirve para firmar")
    return text


def closing_explained(tr=str) -> str:
    """What closing a document with the signature does, and when to do it."""
    return tr(
        "Con cualquier firma se nota si alguien cambia el documento. Al cerrarlo, además, "
        "queda dicho que no se permite ningún cambio: si alguien lo rellena, lo anota o "
        "añade otra firma, la tuya saldrá como no válida. Las firmas que ya tenga siguen "
        "valiendo. Ciérralo solo si no tiene que firmarlo nadie más. No se puede deshacer en "
        "el archivo cerrado."
    )


ON_A_MAC = sys.platform == "darwin"  # the Keychain instead of the store of Windows
ON_LINUX = sys.platform.startswith("linux")  # the cards, with OpenSC (task 7.6)


class CertificateDialog(QDialog):
    """Lists the certificates of Windows; a file can be used instead.

    After ``exec()`` returns ``Accepted``, ``signer`` is ready to sign.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        certificates: list[StoreCertificate] | None = None,
        preferred: str = "",
        last_file: str = "",
        lister=None,
        close: bool | None = None,
        still_to_sign: int = 0,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Firmar con certificado"))
        self.setMinimumSize(560, 380)
        self.signer = None
        self.problem = ""
        self.chosen = ""  # the thumbprint of the certificate of Windows chosen
        self.chosen_file = ""  # or the certificate file used
        # ``close``: whether to propose closing the document with this
        # signature (None: not offered here). ``still_to_sign``: how many
        # empty places for a signature it has left.
        self.close_box = QCheckBox(self.tr("&Cerrar el documento a cambios con esta firma"))
        self.close_box.setVisible(False)
        self.close_note = QLabel()
        self.close_note.setObjectName("dialogNote")
        self.close_note.setWordWrap(True)
        self._still_to_sign = still_to_sign
        # For the tests: the password the window would ask for (None: cancel).
        self.password_answer: str | None = None
        self.last_file = last_file if last_file and Path(last_file).is_file() else ""

        # Where the certificates of Windows come from: read again with
        # «Actualizar», for example after putting the DNIe in its reader.
        if lister is None and certificates is None and windows_store.is_available():
            lister = windows_store.list_certificates
        self._lister = lister
        self.certificates: list[StoreCertificate] = []
        self.explanation = QLabel()
        self.explanation.setWordWrap(True)
        self.list = QListWidget()
        self.list.setAccessibleName(
            self.tr("Certificados del Llavero")
            if ON_A_MAC
            else self.tr("Certificados de las tarjetas")
            if ON_LINUX
            else self.tr("Certificados instalados en Windows")
        )
        self.list.setSpacing(4)
        self.list.itemDoubleClicked.connect(lambda _item: self.use_selected())
        self.list.currentRowChanged.connect(lambda _row: self._update_buttons())

        self.buttons = QDialogButtonBox()
        self.sign_button = self.buttons.addButton(
            self.tr("Firmar con este"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.file_button = QPushButton(self.tr("Usar un archivo .p12 o .pfx…"))
        self.buttons.addButton(self.file_button, QDialogButtonBox.ButtonRole.ActionRole)
        self.last_file_button = QPushButton(self.tr("Usar «{0}»").format(Path(self.last_file).name))
        self.last_file_button.setToolTip(self.last_file)
        self.buttons.addButton(self.last_file_button, QDialogButtonBox.ButtonRole.ActionRole)
        self.last_file_button.setVisible(bool(self.last_file))  # after: adding shows it
        self.last_file_button.clicked.connect(lambda: self.ask_password(self.last_file))
        self.refresh_button = QPushButton(self.tr("&Actualizar"))
        self.refresh_button.setToolTip(
            self.tr("Volver a mirar los certificados (después de meter el DNIe en el lector)")
        )
        self.buttons.addButton(self.refresh_button, QDialogButtonBox.ButtonRole.ActionRole)
        self.refresh_button.setVisible(self._lister is not None)
        self.refresh_button.clicked.connect(lambda: self.refresh())
        self.buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        self.sign_button.clicked.connect(self.use_selected)
        self.file_button.clicked.connect(self.choose_file)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.explanation)
        layout.addWidget(self.list, 1)
        layout.addStretch()  # without a list, the texts stay together
        layout.addWidget(self.close_box)
        layout.addWidget(self.close_note)
        layout.addWidget(self.buttons)

        self.close_box.setVisible(close is not None)
        self.close_box.setChecked(bool(close))
        self.close_box.toggled.connect(lambda _on: self._tell_closing())
        self._tell_closing()

        self.preferred = preferred
        self._show(certificates if certificates is not None else self._read())

    @property
    def closing(self) -> bool:
        """Whether the signature closes the document."""
        return self.close_box.isChecked()

    def _tell_closing(self) -> None:
        """What closing means, once it is wanted."""
        text = ""
        if self.closing:
            text = closing_explained(self.tr)
            if self._still_to_sign:
                text += " " + self.tr(
                    "Ojo: le quedan huecos de firma sin firmar ({0}). Si los tienen que firmar "
                    "otras personas, no lo cierres todavía."
                ).format(self._still_to_sign)
        self.close_note.setText(text)
        self.close_note.setVisible(bool(text))

    def _read(self) -> list[StoreCertificate]:
        if self._lister is None:
            return []
        try:
            return list(self._lister())
        except StoreError as error:
            self.problem = str(error)
            return []

    def refresh(self) -> None:
        """Read the certificates of Windows again."""
        if self._lister is not None:
            chosen = self.selected()
            if chosen is not None:
                self.preferred = chosen.thumbprint
            self._show(self._read())

    def _show(self, certificates: list[StoreCertificate]) -> None:
        self.certificates = certificates
        self.list.clear()
        for certificate in certificates:
            item = QListWidgetItem(describe_certificate(certificate, self.tr))
            if not certificate.usable:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.list.addItem(item)
        self.list.setVisible(bool(certificates))
        if certificates:
            text = (
                self.tr(
                    "Elige el certificado con el que quieres firmar. El Mac te pedirá "
                    "permiso o su contraseña; el programa nunca la ve. Si pulsas "
                    "«Permitir siempre», no vuelve a preguntar."
                )
                if ON_A_MAC
                else self.tr(
                    "Elige el certificado con el que quieres firmar. Al firmar, el programa "
                    "te pedirá el PIN de la tarjeta: solo va a la tarjeta y no se guarda."
                )
                if ON_LINUX
                else self.tr(
                    "Elige el certificado con el que quieres firmar. Si está protegido, "
                    "Windows te pedirá su contraseña o PIN; el programa nunca la ve."
                )
            )
            if any(certificate.dnie for certificate in certificates):
                text += " " + (
                    self.tr(
                        "Con el DNIe, elige el de FIRMA y deja la tarjeta en el lector hasta "
                        "que termine; el PIN lo pide el Mac."
                    )
                    if ON_A_MAC
                    else self.tr(
                        "Con el DNIe, elige el de FIRMA y deja la tarjeta en el lector hasta "
                        "que termine."
                    )
                    if ON_LINUX
                    else self.tr(
                        "Con el DNIe, elige el de FIRMA y deja la tarjeta en el lector hasta "
                        "que termine; el PIN lo pide Windows."
                    )
                )
        elif self._lister is not None:
            text = (
                self.tr(
                    "No hay ningún certificado con clave en el Llavero del Mac. Para tenerlo "
                    "ahí, abre con doble clic tu archivo de certificado (.p12 o .pfx) y pulsa "
                    "«Actualizar». Si usas el DNIe u otra tarjeta, métela en el lector y pulsa "
                    "«Actualizar». También puedes firmar directamente con el archivo."
                )
                if ON_A_MAC
                else self.tr(
                    "No hay ninguna tarjeta con certificado en el lector. Si usas el DNIe u "
                    "otra tarjeta, métela en el lector y pulsa «Actualizar». También puedes "
                    "firmar con un archivo de certificado (.p12 o .pfx)."
                )
                if ON_LINUX
                else self.tr(
                    "No hay ningún certificado con clave instalado en Windows. Si usas el DNIe "
                    "u otra tarjeta, métela en el lector y pulsa «Actualizar». También puedes "
                    "firmar con un archivo de certificado (.p12 o .pfx)."
                )
            )
        else:
            text = self.tr(
                "Aquí se firma con un archivo de certificado (.p12 o .pfx). Si tu "
                "certificado está en Firefox o en Chrome, expórtalo desde allí como copia "
                "de seguridad. Para firmar con el DNIe u otra tarjeta, instala OpenSC (el "
                "paquete «opensc») y vuelve a abrir esta ventana."
            )
        self.explanation.setText(text)
        usable = [row for row, certificate in enumerate(certificates) if certificate.usable]
        # The one used last time first, if it is still there and good.
        remembered = [row for row in usable if certificates[row].thumbprint == self.preferred]
        self.list.setCurrentRow((remembered or usable or [-1])[0])
        self._update_buttons()

    def selected(self) -> StoreCertificate | None:
        row = self.list.currentRow()
        if 0 <= row < len(self.certificates):
            certificate = self.certificates[row]
            if certificate.usable:
                return certificate
        return None

    def _update_buttons(self) -> None:
        self.sign_button.setEnabled(self.selected() is not None)
        # What Enter does, and what stands out: signing with the one chosen or,
        # without any, the file (the one used last time, if there is one).
        if self.selected() is not None:
            self.sign_button.setDefault(True)
        elif self.last_file:
            self.last_file_button.setDefault(True)
        else:
            self.file_button.setDefault(True)

    def use_selected(self) -> None:
        certificate = self.selected()
        if certificate is None:
            return
        try:
            self.signer = store_signer(certificate, window_handle=int(self.winId()))
            self.chosen = certificate.thumbprint
        except Exception as error:
            self.problem = str(error)
            self.explanation.setText(
                self.tr(
                    "No se ha podido preparar ese certificado. Prueba con otro o con un archivo."
                )
            )
            return
        self.accept()

    def choose_file(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self,
            self.tr("Elegir el archivo del certificado"),
            "",
            self.tr("Certificados (*.p12 *.pfx)"),
        )
        if path:
            self.ask_password(path)

    def ask_password(self, path: str) -> bool:
        if self.password_answer is not None:
            password, accepted = self.password_answer, True
        else:
            password, accepted = QInputDialog.getText(
                self,
                self.tr("Contraseña del certificado"),
                self.tr("Contraseña de «{0}» (no se guarda):").format(Path(path).name),
                QLineEdit.EchoMode.Password,
            )
        return bool(accepted) and self.use_file(path, password)

    def use_file(self, path: str, password: str) -> bool:
        try:
            self.signer = load_p12_signer(path, password)
        except CertificateExpired as error:
            self.problem = str(error)
            self.explanation.setText(
                self.tr(
                    "El certificado de ese archivo está caducado (o todavía no es válido): "
                    "una firma con él no sería válida. Renuévalo y vuelve a exportarlo."
                )
            )
            return False
        except NotForSigning as error:
            self.problem = str(error)
            self.explanation.setText(self.tr("El certificado de ese archivo no sirve para firmar."))
            return False
        except SigningError as error:
            self.problem = str(error)
            self.explanation.setText(
                self.tr(
                    "No se ha podido abrir ese archivo de certificado. "
                    "Comprueba la contraseña e inténtalo otra vez."
                )
            )
            return False
        self.chosen_file = str(path)
        self.accept()
        return True
