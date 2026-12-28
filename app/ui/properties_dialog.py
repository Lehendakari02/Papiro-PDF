"""«Propiedades del documento»: what a PDF says about itself, and changing its
title, author, subject and key words (see ``app.core.properties``)."""

from __future__ import annotations

import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.compress import size_text
from app.core.properties import INFO_KEYS, Properties, SetInfo
from app.ui.form_layout import FormLayout


class PropertiesDialog(QDialog):
    """Shows ``facts`` of the document at ``path``. After ``exec`` accepted,
    ``order()`` is the change asked for (None when nothing was changed)."""

    def __init__(
        self,
        facts: Properties,
        path: Path | None,
        editable: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.facts = facts
        self.setWindowTitle(self.tr("Propiedades del documento"))
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        # ---- Descripción: what can be changed ----
        described = QWidget()
        form = FormLayout(described)
        self.boxes: dict[str, QLineEdit] = {}
        names = {
            "title": self.tr("&Título:"),
            "author": self.tr("&Autor:"),
            "subject": self.tr("A&sunto:"),
            "keywords": self.tr("&Palabras clave:"),
        }
        for key in INFO_KEYS:
            box = QLineEdit(facts.info.get(key, ""))
            box.setReadOnly(not editable)
            box.setAccessibleName(names[key].replace("&", "").rstrip(":"))
            self.boxes[key] = box
            form.addRow(names[key], box)
        if not editable:
            form.addRow(self._note(self.tr("Este documento no deja cambiar su descripción.")))
        form.addRow(self.tr("Hecho con:"), self._value(facts.info.get("creator", "")))
        form.addRow(self.tr("Programa PDF:"), self._value(facts.info.get("producer", "")))
        form.addRow(self.tr("Creado:"), self._value(facts.created))
        form.addRow(self.tr("Modificado:"), self._value(facts.modified))
        tabs.addTab(described, self.tr("Descripción"))

        # ---- Archivo y PDF ----
        about = QWidget()
        form = FormLayout(about)
        if path is not None:
            form.addRow(self.tr("Nombre:"), self._value(path.name))
            form.addRow(self.tr("Carpeta:"), self._value(str(path.parent)))
            try:
                stat = path.stat()
                form.addRow(self.tr("Tamaño:"), self._value(size_text(stat.st_size)))
                when = datetime.datetime.fromtimestamp(stat.st_mtime)
                form.addRow(self.tr("Guardado:"), self._value(when.strftime("%d/%m/%Y %H:%M")))
            except OSError:
                pass
        form.addRow(self.tr("Páginas:"), self._value(str(facts.pages)))
        size = facts.page_size
        if facts.sizes_differ:
            size = self.tr("{0} (no todas iguales)").format(size)
        form.addRow(self.tr("Tamaño de página:"), self._value(size))
        form.addRow(self.tr("Versión de PDF:"), self._value(facts.version))
        if facts.pdfa:
            form.addRow(self.tr("Archivo de larga duración:"), self._value(facts.pdfa))
        form.addRow(
            self.tr("Accesible (etiquetado):"),
            self._value(self.tr("Sí") if facts.tagged else self.tr("No")),
        )
        if facts.fields or facts.xfa:
            kind = self.tr("{0} campos").format(facts.fields)
            if facts.xfa:
                kind += self.tr(" (formulario XFA de Adobe)")
            form.addRow(self.tr("Formulario:"), self._value(kind))
        form.addRow(self.tr("Firmas:"), self._value(str(facts.signatures)))
        form.addRow(self.tr("Archivos adjuntos:"), self._value(str(facts.attachments)))
        tabs.addTab(about, self.tr("Archivo y PDF"))

        # ---- Seguridad ----
        safety = QWidget()
        form = FormLayout(safety)
        if not facts.encrypted:
            form.addRow(self._note(self.tr("Sin protección: se puede hacer todo.")))
        else:
            form.addRow(self._note(self.tr("Protegido por su autor.")))
            names = {
                "print": self.tr("Imprimir:"),
                "copy": self.tr("Copiar texto:"),
                "change": self.tr("Cambiar el documento:"),
                "annotate": self.tr("Anotar:"),
                "fill": self.tr("Rellenar formularios:"),
            }
            for key, label in names.items():
                allowed = facts.permissions.get(key, True)
                form.addRow(label, self._value(self.tr("Sí") if allowed else self.tr("No")))
        tabs.addTab(safety, self.tr("Seguridad"))

        # ---- Letras ----
        letters = QPlainTextEdit()
        letters.setReadOnly(True)
        letters.setAccessibleName(self.tr("Letras que usa el documento"))
        if facts.fonts:
            lines = [
                f"{font.name}  ·  {font.kind}  ·  "
                + (self.tr("incluida") if font.embedded else self.tr("no incluida"))
                for font in facts.fonts
            ]
            missing = sum(1 for font in facts.fonts if not font.embedded)
            if missing:
                lines += [
                    "",
                    self.tr(
                        "Las letras no incluidas se toman del ordenador que abre el PDF: "
                        "en otro ordenador pueden verse algo distintas."
                    ),
                ]
            letters.setPlainText("\n".join(lines))
        else:
            letters.setPlainText(self.tr("Sin letras: las páginas son imágenes (escaneadas)."))
        tabs.addTab(letters, self.tr("Letras ({0})").format(len(facts.fonts)))

        buttons = QDialogButtonBox()
        if editable:
            self.save_button = buttons.addButton(
                self.tr("Aplicar"), QDialogButtonBox.ButtonRole.AcceptRole
            )
            self.save_button.setToolTip(
                self.tr("Cambia la descripción. El archivo cambia al guardar.")
            )
        buttons.addButton(self.tr("Cerrar"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _value(self, text: str) -> QLabel:
        label = QLabel(text or "—")
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setWordWrap(True)
        return label

    def _note(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        return label

    def wanted(self) -> tuple[str, str, str, str]:
        title, author, subject, keywords = (
            " ".join(self.boxes[key].text().split()) for key in INFO_KEYS
        )
        return (title, author, subject, keywords)

    def order(self) -> SetInfo | None:
        before = tuple(self.facts.info.get(key, "") for key in INFO_KEYS)
        after = self.wanted()
        if after == before:
            return None
        a, b, c, d = before
        return SetInfo((a, b, c, d), after, self.facts.xml)
