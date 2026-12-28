"""«Preparar para enviar»: what the copy for a portal or the mail gets."""

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app.core import prepare_send
from app.core.compress import size_text
from app.core.prepare_send import MEGABYTE, Findings, Options
from app.ui.number_box import NumberBox

DEFAULT_MAX_MB = 5  # a usual limit of e-government portals
MAX_MB = 100


class PrepareDialog(QDialog):
    """After ``exec()`` returns ``Accepted``: ``options``. ``remembered`` is
    what was chosen last time (``remembered_choice()`` gives it back)."""

    def __init__(
        self, parent: QWidget | None, findings: Findings, remembered: dict | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Preparar para enviar"))
        self.findings = findings
        remembered = remembered if isinstance(remembered, dict) else {}
        intro = QLabel(
            self.tr(
                "Ahora ocupa {0}. Se crea una copia lista para subirla a una sede "
                "electrónica o mandarla por correo; el documento no cambia."
            ).format(size_text(findings.size))
        )
        intro.setWordWrap(True)

        self.form = QCheckBox(
            self.tr("Fijar lo &rellenado en la página ({0} campos): ya no se podrá cambiar").format(
                findings.fields
            )
        )
        self.form.setChecked(True)
        self.form.setVisible(findings.fields > 0)
        self.form.setToolTip(
            self.tr(
                "Lo escrito en el formulario pasa a ser parte de la página: se ve igual en "
                "cualquier programa y nadie lo cambia sin querer."
            )
        )
        self.notes = QCheckBox(
            self.tr("Fijar también las &notas, marcas, firmas y sellos ({0})").format(
                findings.annotations
            )
        )
        self.notes.setChecked(remembered.get("anotaciones", True) is not False)
        self.notes.setVisible(findings.annotations > 0)
        self.notes.setToolTip(
            self.tr(
                "Se ven igual, pero ya no se pueden mover ni borrar. De las notas "
                "adhesivas queda el icono, no el texto de dentro."
            )
        )
        self.hidden = QCheckBox(self.tr("Quitar los &datos ocultos"))
        self.hidden.setChecked(remembered.get("ocultos", True) is not False)
        self.hidden_note = QLabel(self._hidden_text())
        self.hidden_note.setWordWrap(True)
        self.hidden_note.setContentsMargins(24, 0, 0, 0)
        self.attachments = QCheckBox(
            self.tr("Quitar también los &archivos adjuntos ({0})").format(findings.attachments)
        )
        self.attachments.setChecked(False)  # an e-invoice needs its XML
        self.attachments.setVisible(findings.attachments > 0)

        self.limit = QCheckBox(self.tr("Que no ocupe más de"))
        self.limit.setChecked(remembered.get("limite", True) is not False)
        self.megabytes = NumberBox()
        self.megabytes.setRange(1, MAX_MB)
        self.megabytes.setSuffix(" MB")
        megabytes = remembered.get("mb", DEFAULT_MAX_MB)
        self.megabytes.setValue(megabytes if isinstance(megabytes, int) else DEFAULT_MAX_MB)
        self.megabytes.setAccessibleName(self.tr("Tamaño máximo en megas"))
        self.megabytes.setEnabled(self.limit.isChecked())
        self.limit.toggled.connect(self.megabytes.setEnabled)
        limit_row = QHBoxLayout()
        limit_row.addWidget(self.limit)
        limit_row.addWidget(self.megabytes)
        limit_row.addStretch()
        limit_note = QLabel(
            self.tr(
                "Si ocupa más, las fotos y las páginas escaneadas pierden nitidez poco a "
                "poco hasta que quepa. La sede suele decir su límite junto al botón de "
                "adjuntar."
            )
        )
        limit_note.setWordWrap(True)
        limit_note.setContentsMargins(24, 0, 0, 0)

        self.pdfa = QCheckBox(self.tr("Guardar como &PDF/A (para archivar)"))
        self._pdfa_remembered = remembered.get("pdfa", False) is True
        self.pdfa.setChecked(self._pdfa_remembered)
        self.pdfa.setToolTip(
            self.tr(
                "PDF/A es el PDF para archivar: lleva dentro sus letras y cómo son sus "
                "colores, así que se ve igual en cualquier ordenador, hoy y dentro de "
                "muchos años. Lo piden los juzgados (LexNET) y algunas sedes."
            )
        )
        self.pdfa_note = QLabel()
        self.pdfa_note.setWordWrap(True)
        self.pdfa_note.setContentsMargins(24, 0, 0, 0)
        if findings.protection == "restricted":
            self.pdfa.setChecked(False)
            self.pdfa.setEnabled(False)
            self.pdfa_note.setText(
                self.tr(
                    "No se puede: quien hizo este documento lo protegió, y un PDF/A no "
                    "puede llevar protección."
                )
            )
        else:
            self.pdfa_note.setText(
                self.tr(
                    "Lo piden los juzgados (LexNET) y algunas sedes; si la sede no lo dice, "
                    "no hace falta."
                )
            )
        self.pdfa.toggled.connect(self._pdfa_changed)
        self._pdfa_changed(self.pdfa.isChecked())

        warnings = []
        if findings.signed:
            warnings.append(
                self.tr(
                    "Este documento está firmado con certificado: en la copia las firmas ya "
                    "no serán válidas. Si hay que enviarlo firmado, prepáralo primero y "
                    "firma la copia."
                )
            )
        if findings.protection == "password":
            warnings.append(
                self.tr(
                    "La copia no pedirá contraseña: las sedes electrónicas no aceptan "
                    "documentos protegidos."
                )
            )
        if findings.xfa == "hybrid":
            warnings.append(
                self.tr(
                    "Es un formulario de Adobe (XFA): en la copia, también Adobe mostrará lo "
                    "que ves aquí."
                )
            )
        self.warning = QLabel("\n\n".join(warnings))
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("color: palette(link);")
        self.warning.setVisible(bool(warnings))

        buttons = QDialogButtonBox()
        go = buttons.addButton(self.tr("Preparar"), QDialogButtonBox.ButtonRole.AcceptRole)
        go.setDefault(True)
        buttons.addButton(self.tr("Cancelar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.form)
        layout.addWidget(self.notes)
        layout.addWidget(self.hidden)
        layout.addWidget(self.hidden_note)
        layout.addWidget(self.attachments)
        layout.addLayout(limit_row)
        layout.addWidget(limit_note)
        layout.addWidget(self.pdfa)
        layout.addWidget(self.pdfa_note)
        layout.addWidget(self.warning)
        layout.addWidget(buttons)

    def _pdfa_changed(self, on: bool) -> None:
        """A PDF/A copy cannot carry attached files: they go."""
        if self.findings.attachments == 0:
            return
        self.attachments.setEnabled(not on)
        if on:
            self._attachments_wanted = self.attachments.isChecked()
            self.attachments.setChecked(True)
            self.attachments.setToolTip(self.tr("Un PDF/A no puede llevar archivos adjuntos."))
        else:
            self.attachments.setChecked(getattr(self, "_attachments_wanted", False))
            self.attachments.setToolTip("")

    def _hidden_text(self) -> str:
        """What hidden data the document has, said plainly."""
        found = self.findings.hidden
        if not found:
            return self.tr("No se ha visto ninguno, pero se revisa igual al preparar.")
        parts = []
        if prepare_send.AUTHOR in found:
            parts.append(self.tr("el autor («{0}»)").format(self.findings.author))
        if prepare_send.PROGRAM in found:
            parts.append(self.tr("el programa con el que se hizo"))
        if prepare_send.TITLE in found:
            parts.append(self.tr("el título y el asunto guardados"))
        if prepare_send.DATES in found:
            parts.append(self.tr("las fechas en que se creó y se cambió"))
        if prepare_send.OLD_VERSIONS in found:
            count = self.findings.old_versions
            parts.append(
                self.tr("1 versión anterior guardada dentro")
                if count == 1
                else self.tr("{0} versiones anteriores guardadas dentro").format(count)
            )
        if prepare_send.XML_METADATA in found or prepare_send.PRIVATE_DATA in found:
            parts.append(self.tr("datos de otros programas"))
        if prepare_send.SCRIPTS in found:
            parts.append(self.tr("programas dentro del PDF (JavaScript)"))
        if prepare_send.THUMBNAILS in found:
            parts.append(self.tr("miniaturas guardadas"))
        if prepare_send.ANNOTATION_AUTHORS in found:
            parts.append(self.tr("el nombre de quien hizo cada nota"))
        listed = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + self.tr(" y ") + parts[-1]
        return self.tr("Tiene {0}.").format(listed)

    @property
    def options(self) -> Options:
        findings = self.findings
        return Options(
            flatten_form=findings.fields > 0 and self.form.isChecked(),
            flatten_annotations=findings.annotations > 0 and self.notes.isChecked(),
            hidden_data=self.hidden.isChecked(),
            attachments=findings.attachments > 0 and self.attachments.isChecked(),
            max_size=self.megabytes.value() * MEGABYTE if self.limit.isChecked() else None,
            pdfa=self.pdfa.isEnabled() and self.pdfa.isChecked(),
        )

    def remembered_choice(self) -> dict:
        """What to propose next time (the form is always fixed: it is the point)."""
        return {
            "anotaciones": self.notes.isChecked(),
            "ocultos": self.hidden.isChecked(),
            "limite": self.limit.isChecked(),
            "mb": self.megabytes.value(),
            "pdfa": self.pdfa.isChecked() if self.pdfa.isEnabled() else self._pdfa_remembered,
        }
