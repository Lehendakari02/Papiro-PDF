"""The settings window: the preferences of the program, in one place.

Every change is applied and saved at once; there is nothing to accept. The
only exception is the size of the interface, which needs a restart: the window
says so and offers to do it.

Several tabs, so that the window fits in a small screen: "General",
"Guardado", "Lápiz y dedo", "Firma", "Teclado" (the keys of every function) and
"Ortografía".
"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core import (
    attachments,
    certificate_settings,
    compress,
    file_association,
    form_calc,
    form_design,
    i18n,
    linux_desktop,
    mail,
    ocr,
    pen,
    reading,
    save_settings,
    spelling,
    tab_sleep,
    translation,
)
from app.core.history import RESTORE_SETTING
from app.core.interface_size import NORMAL_SIZE, SIZE_SETTING, SIZES, wanted_size
from app.core.paths import is_portable
from app.core.updates import CHECK_SETTING
from app.ui import help_topics
from app.ui import spelling as spell_marks
from app.ui.form_layout import FormLayout
from app.ui.keys_tab import KeysTab
from app.ui.language import restart_needed as language_restart_needed
from app.ui.language import system_languages
from app.ui.mail_dialog import choice_names
from app.ui.theme import Paper, Theme
from app.ui.when import days_text


class SettingsDialog(QDialog):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.window_ = window
        self.settings = window.settings
        self.setWindowTitle(self.tr("Ajustes"))
        self.setMinimumWidth(460)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(10)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        self.pages: list[QWidget] = []
        general = QWidget()
        self._add_page(general, self.tr("General"))
        self._add_page(self._build_saving(), self.tr("Guardado"))
        self._add_page(self._build_pen(), self.tr("Lápiz y dedo"))
        self._add_page(self._build_signing(), self.tr("Firma"))
        self._add_page(self._build_forms(), self.tr("Formularios"))
        self.keys_tab = KeysTab(window)
        self._add_page(self.keys_tab, self.tr("Teclado"))
        self._add_page(self._build_spelling(), self.tr("Ortografía"))
        # The two boxes about the keyboard live in that tab.
        self.tool_keys_box = self.keys_tab.tool_keys_box
        self.typed_arrows_box = self.keys_tab.typed_arrows_box

        layout = QVBoxLayout(general)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)

        # ---- appearance ----
        layout.addWidget(self._heading(self.tr("Aspecto")))
        form = FormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.theme_box = QComboBox()
        self.theme_box.setAccessibleName(self.tr("Tema"))
        for theme, name in (
            (Theme.SYSTEM, self.tr("Como el sistema")),
            (Theme.LIGHT, self.tr("Claro")),
            (Theme.DARK, self.tr("Oscuro")),
        ):
            self.theme_box.addItem(name, theme)
        self.theme_box.setCurrentIndex(self.theme_box.findData(window.theme))
        self.theme_box.activated.connect(
            lambda _index: window.set_theme(self.theme_box.currentData())
        )
        form.addRow(self.tr("&Tema:"), self.theme_box)

        self.paper_box = QComboBox()
        self.paper_box.setAccessibleName(self.tr("Papel de las páginas"))
        self.paper_box.setToolTip(
            self.tr("Solo cambia cómo se ven las páginas en pantalla, no el PDF ni lo impreso")
        )
        for paper, name in (
            (Paper.WHITE, self.tr("Blanco (como es el documento)")),
            (Paper.SEPIA, self.tr("Sepia (tono cálido para leer muchas horas)")),
            (Paper.NIGHT, self.tr("Noche (papel oscuro y letra clara)")),
        ):
            self.paper_box.addItem(name, paper)
        self.paper_box.setCurrentIndex(self.paper_box.findData(window.paper))
        self.paper_box.activated.connect(
            lambda _index: window.set_paper(self.paper_box.currentData())
        )
        form.addRow(self.tr("&Papel de las páginas:"), self.paper_box)

        self.size_box = QComboBox()
        self.size_box.setAccessibleName(self.tr("Tamaño de la interfaz"))
        self.size_box.setToolTip(self.tr("Tamaño de los botones, los menús y las letras"))
        for size in SIZES:
            name = self.tr("{0} %").format(size)
            if size == NORMAL_SIZE:
                name = self.tr("{0} % (normal)").format(size)
            self.size_box.addItem(name, size)
        self.size_box.setCurrentIndex(self.size_box.findData(wanted_size(self.settings)))
        self.size_box.activated.connect(self._size_chosen)
        self.toolbar_box = QComboBox()
        self.toolbar_box.setAccessibleName(self.tr("Barra de herramientas"))
        self.toolbar_box.setToolTip(
            self.tr(
                "Sin nombres la barra ocupa menos y el documento se ve más grande. "
                "El nombre de cada botón sale al dejar el ratón encima."
            )
        )
        self.toolbar_box.addItem(self.tr("Botones con nombre"), False)
        self.toolbar_box.addItem(self.tr("Solo iconos (más sitio para el documento)"), True)
        self.toolbar_box.setCurrentIndex(self.toolbar_box.findData(window.toolbar_icons_only))
        self.toolbar_box.activated.connect(
            lambda _index: window.set_toolbar_icons_only(self.toolbar_box.currentData())
        )
        form.addRow(self.tr("&Barra de herramientas:"), self.toolbar_box)

        form.addRow(self.tr("Tamaño de la &interfaz:"), self.size_box)

        self.language_box = QComboBox()
        self.language_box.setAccessibleName(self.tr("Idioma"))
        self.language_box.setToolTip(self.tr("El idioma de los menús, las ventanas y la ayuda"))
        system_code = i18n.choose(i18n.SYSTEM, system_languages())
        self.language_box.addItem(
            (
                self.tr("Como el Mac ({0})")
                if sys.platform == "darwin"
                else self.tr("Como Windows ({0})")
                if sys.platform == "win32"
                else self.tr("Como el sistema ({0})")
            ).format(i18n.LANGUAGES[system_code]),
            i18n.SYSTEM,
        )
        for code, name in i18n.LANGUAGES.items():
            self.language_box.addItem(name, code)
        chosen = self.settings.get(i18n.SETTING, i18n.SYSTEM)
        self.language_box.setCurrentIndex(max(0, self.language_box.findData(chosen)))
        self.language_box.activated.connect(self._language_chosen)
        form.addRow(self.tr("&Idioma:"), self.language_box)
        layout.addLayout(form)

        self.restart_row = QWidget()
        restart_layout = QHBoxLayout(self.restart_row)
        restart_layout.setContentsMargins(0, 0, 0, 0)
        note = QLabel(
            self.tr("El cambio se verá al reiniciar el programa. Tus pestañas vuelven solas.")
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        self.restart_button = QPushButton(self.tr("Reiniciar ahora"))
        self.restart_button.clicked.connect(self._restart)
        restart_layout.addWidget(note, 1)
        restart_layout.addWidget(self.restart_button)
        layout.addWidget(self.restart_row)

        # ---- scanned documents ----
        layout.addWidget(self._heading(self.tr("Documentos escaneados")))
        self.ocr_offer_box = QCheckBox(
            self.tr("Ofrecer &reconocer el texto al abrir un documento escaneado")
        )
        self.ocr_offer_box.setToolTip(
            self.tr(
                "Sale una franja encima del documento, sin interrumpir. "
                "«Reconocer texto» sigue siempre en el modo Anotar."
            )
        )
        self.ocr_offer_box.setChecked(ocr.offer_wanted(self.settings))
        self.ocr_offer_box.toggled.connect(lambda on: self.settings.set(ocr.OFFER_SETTING, on))
        layout.addWidget(self.ocr_offer_box)
        language_row = QHBoxLayout()
        language_label = QLabel(self.tr("&Idioma del texto:"))
        self.ocr_language_box = QComboBox()
        self.ocr_language_box.setAccessibleName(self.tr("Idioma del texto de los escaneados"))
        self.ocr_language_box.setToolTip(
            self.tr(
                "Con «Lo averigua solo» cada página se lee en el idioma en que está "
                "escrita: español, inglés, catalán, euskera o gallego."
            )
        )
        for choice, name in (
            (ocr.AUTOMATIC, self.tr("Lo averigua solo, página a página")),
            (ocr.SPANISH, self.tr("Solo español")),
            (ocr.ENGLISH, self.tr("Solo inglés")),
            (ocr.CATALAN, self.tr("Solo catalán")),
            (ocr.BASQUE, self.tr("Solo euskera")),
            (ocr.GALICIAN, self.tr("Solo gallego")),
        ):
            self.ocr_language_box.addItem(name, choice)
        self.ocr_language_box.setCurrentIndex(
            self.ocr_language_box.findData(ocr.language_choice(self.settings))
        )
        self.ocr_language_box.activated.connect(
            lambda _index: self.settings.set(
                ocr.LANGUAGE_SETTING, self.ocr_language_box.currentData()
            )
        )
        language_label.setBuddy(self.ocr_language_box)
        language_row.addWidget(language_label)
        language_row.addWidget(self.ocr_language_box, 1)
        layout.addLayout(language_row)

        # ---- files inside a PDF ----
        layout.addWidget(self._heading(self.tr("Archivos adjuntos")))
        self.attachments_box = QCheckBox(
            self.tr("Avisar al abrir un PDF que lleva archivos &dentro (el XML de una factura…)")
        )
        self.attachments_box.setToolTip(
            self.tr(
                "Sale una franja encima del documento, sin interrumpir. Los adjuntos están "
                "siempre en «Organizar → Adjuntos»."
            )
        )
        self.attachments_box.setChecked(attachments.notice_wanted(self.settings))
        self.attachments_box.toggled.connect(
            lambda on: self.settings.set(attachments.NOTICE_SETTING, on)
        )
        layout.addWidget(self.attachments_box)

        # ---- mail ----
        layout.addWidget(self._heading(self.tr("Enviar por correo")))
        mail_row = QHBoxLayout()
        mail_label = QLabel(self.tr("Escribir &con:"))
        self.mail_box = QComboBox()
        self.mail_box.setAccessibleName(self.tr("Correo con el que se envían los documentos"))
        self.mail_box.setToolTip(
            self.tr(
                "Con tu programa de correo, el PDF va ya adjunto. Con un correo en el "
                "navegador, se abre un correo nuevo y la carpeta con el PDF marcado, para "
                "arrastrarlo."
            )
        )
        program = window.find_mail_program()
        if not program:
            self.mail_box.addItem(self.tr("Preguntar la primera vez"), "")
        for how, name in choice_names(program).items():
            if how != mail.PROGRAM or program:
                self.mail_box.addItem(name, how)
        current = mail.choice(self.settings) or (mail.PROGRAM if program else "")
        self.mail_box.setCurrentIndex(max(0, self.mail_box.findData(current)))
        self.mail_box.activated.connect(self._mail_chosen)
        mail_label.setBuddy(self.mail_box)
        mail_row.addWidget(mail_label)
        mail_row.addWidget(self.mail_box, 1)
        layout.addLayout(mail_row)
        self.mail_lighter_box = QCheckBox(
            self.tr("Ofrecer una copia más &ligera si el PDF ocupa más de 20 MB")
        )
        self.mail_lighter_box.setToolTip(
            self.tr("Muchos correos no admiten adjuntos de más de 20 o 25 MB.")
        )
        self.mail_lighter_box.setChecked(mail.lighter_wanted(self.settings))
        self.mail_lighter_box.toggled.connect(
            lambda on: self.settings.set(mail.LIGHTER_SETTING, on)
        )
        layout.addWidget(self.mail_lighter_box)

        self._build_translation(layout)

        # ---- when the program opens ----
        layout.addWidget(self._heading(self.tr("Al abrir el programa")))
        self.restore_box = QCheckBox(self.tr("&Volver a las pestañas de la última vez"))
        self.restore_box.setChecked(window.history.restore_wanted)
        self.restore_box.toggled.connect(lambda on: self.settings.set(RESTORE_SETTING, on))
        layout.addWidget(self.restore_box)
        self.tips_box = QCheckBox(self.tr("Enseñar un &truco del programa (uno al día como mucho)"))
        self.tips_box.setToolTip(
            self.tr("Una franja pequeña con algo que el programa sabe hacer y cómo se hace")
        )
        self.tips_box.setChecked(help_topics.tips_wanted(self.settings))
        self.tips_box.toggled.connect(lambda on: self.settings.set(help_topics.TIPS_SETTING, on))
        layout.addWidget(self.tips_box)
        layout.addWidget(self._heading(self.tr("Apoyar el proyecto")))
        self.support_box = QCheckBox(self.tr("&Enseñar el botón «Apoyar» abajo a la derecha"))
        self.support_box.setToolTip(
            self.tr(
                "Un botón pequeño para quien quiera ayudar al proyecto. "
                "Sigue en Menú → Ayuda aunque lo quites de aquí"
            )
        )
        self.support_box.setChecked(window.support_button.isVisibleTo(window))
        self.support_box.toggled.connect(lambda on: window.show_support_button(on, remember=True))
        layout.addWidget(self.support_box)

        # ---- memory ----
        layout.addWidget(self._heading(self.tr("Memoria")))
        sleep_row = QHBoxLayout()
        self.sleep_box = QCheckBox(self.tr("&Dormir las pestañas que no miro tras"))
        self.sleep_box.setToolTip(
            self.tr(
                "Como en Edge: un documento que llevas un rato sin mirar deja de "
                "gastar memoria. La pestaña sigue ahí y al volver aparece en su página "
                "con todo lo hecho. Sirve si tienes muchos documentos abiertos."
            )
        )
        self.sleep_box.setChecked(tab_sleep.sleep_wanted(self.settings))
        self.sleep_minutes_box = QComboBox()
        self.sleep_minutes_box.setAccessibleName(self.tr("Tiempo sin mirar una pestaña"))
        for minutes in tab_sleep.MINUTE_CHOICES:
            name = (
                self.tr("{0} minutos").format(minutes)
                if minutes < 60
                else self.tr("{0} h").format(minutes // 60)
            )
            self.sleep_minutes_box.addItem(name, minutes)
        self._choose(self.sleep_minutes_box, tab_sleep.sleep_minutes(self.settings))
        self.sleep_minutes_box.setEnabled(self.sleep_box.isChecked())
        self.sleep_box.toggled.connect(self._sleep_chosen)
        self.sleep_minutes_box.activated.connect(
            lambda _index: self.settings.set(
                tab_sleep.MINUTES_SETTING, self.sleep_minutes_box.currentData()
            )
        )
        sleep_row.addWidget(self.sleep_box)
        sleep_row.addWidget(self.sleep_minutes_box)
        sleep_row.addStretch(1)
        layout.addLayout(sleep_row)

        # ---- accessibility ----
        layout.addWidget(self._heading(self.tr("Accesibilidad")))
        self.reading_cursor_box = QCheckBox(
            self.tr("Leer la página con el &cursor de lectura (F7)")
        )
        self.reading_cursor_box.setToolTip(
            self.tr(
                "Como en Edge y Chrome: con las flechas te mueves por el texto de la "
                "página, con Mayús seleccionas (y con R lo resaltas). Pasar de la última "
                "línea lleva a la página siguiente."
            )
        )
        self.reading_cursor_box.setChecked(reading.cursor_chosen(self.settings))
        self.reading_cursor_box.toggled.connect(self._reading_cursor_chosen)
        layout.addWidget(self.reading_cursor_box)
        self.screen_reader_box = QCheckBox(
            self.tr("Activarlo solo si uso un &lector de pantalla (VoiceOver)")
            if sys.platform == "darwin"
            else self.tr("Activarlo solo si uso un &lector de pantalla (Orca)")
            if sys.platform.startswith("linux")
            else self.tr("Activarlo solo si uso un &lector de pantalla (NVDA, JAWS, Narrador)")
        )
        self.screen_reader_box.setToolTip(
            self.tr(
                "Así el lector de pantalla lee el texto del documento línea a línea, "
                "palabra a palabra o entero, como en Adobe Reader."
            )
        )
        self.screen_reader_box.setChecked(reading.with_screen_reader(self.settings))
        self.screen_reader_box.toggled.connect(self._screen_reader_chosen)
        layout.addWidget(self.screen_reader_box)

        # ---- new versions ----
        layout.addWidget(self._heading(self.tr("Versiones nuevas")))
        self.updates_box = QCheckBox(self.tr("&Avisarme cuando haya una versión nueva"))
        self.updates_box.setToolTip(
            self.tr(
                "Al abrir el programa pregunta a GitHub si hay versión nueva. "
                "No envía ningún dato tuyo ni de tus documentos."
            )
        )
        self.updates_box.setChecked(window.updater.check_wanted)
        self.updates_box.toggled.connect(lambda on: self.settings.set(CHECK_SETTING, on))
        layout.addWidget(self.updates_box)
        updates_note = QLabel(
            self.tr(
                "Nunca se actualiza solo: siempre te pregunta antes. Versión actual: {0}."
            ).format(window.updater.current_version)
        )
        updates_note.setObjectName("dialogNote")
        updates_note.setWordWrap(True)
        layout.addWidget(updates_note)

        # ---- the program Windows uses for PDFs ----
        self.default_button: QPushButton | None = None
        self.forget_button: QPushButton | None = None
        if file_association.available():
            self._build_default_program(layout)
        elif linux_desktop.available():
            self._build_linux_desktop(layout)

        layout.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.tr("Cerrar"))
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self._refresh_restart_row()
        # Notes that take several lines make a page taller than it says: give
        # the tabs the height the tallest one really needs.
        # Wide enough to show every tab's name, and only as tall as the screen
        # lets it (a laptop's 768 pixels): a taller page scrolls, and «Cerrar»
        # is always in sight.
        screen = window.screen() if window is not None else None
        names = self.tabs.tabBar()
        names.ensurePolished()  # the theme's letter, as when it is shown
        every_tab = sum(names.tabSizeHint(i).width() for i in range(names.count())) + 2 * 14 + 8
        if screen is not None:
            every_tab = min(every_tab, screen.availableGeometry().width() - 40)
        self.setMinimumWidth(max(self.minimumWidth(), every_tab))
        inside = self.minimumWidth() - 40
        wanted = (
            max(page.layout().minimumHeightForWidth(inside) for page in self.pages)
            + self.tabs.tabBar().sizeHint().height()
            + 8
        )
        if screen is not None:
            room = screen.availableGeometry().height() - self.ROOM_AROUND_TABS
            wanted = max(min(wanted, room), 240)
        self.tabs.setMinimumHeight(wanted)
        bar = self.style().pixelMetric(self.style().PixelMetric.PM_ScrollBarExtent)
        for index, page in enumerate(self.pages):
            self.tabs.widget(index).setMinimumWidth(page.minimumSizeHint().width() + bar)

    # The title bar, the margins and the «Cerrar» row, around the tabs.
    ROOM_AROUND_TABS = 130

    def _add_page(self, page: QWidget, name: str) -> None:
        """A tab whose page scrolls when the screen is shorter than the page."""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.viewport().setAutoFillBackground(False)
        page.setAutoFillBackground(False)
        area.setWidget(page)
        self.pages.append(page)
        self.tabs.addTab(area, name)

    def _build_spelling(self) -> QWidget:
        """Ortografía: on or off, the language, and the person's own words."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        layout.addWidget(self._heading(self.tr("Mientras escribes")))
        speller = spelling.speller()
        row = QHBoxLayout()
        self.spelling_box = QCheckBox(self.tr("Marcar las &faltas mientras escribo"))
        if sys.platform == "darwin":
            tip = self.tr(
                "Una línea roja debajo de las palabras mal escritas en tus textos, notas "
                "y formularios. Con el botón derecho ves cómo se escriben. Usa el "
                "corrector del Mac, sin internet."
            )
        elif sys.platform.startswith("linux"):
            tip = self.tr(
                "Una línea roja debajo de las palabras mal escritas en tus textos, notas "
                "y formularios. Con el botón derecho ves cómo se escriben. Usa los "
                "diccionarios del sistema, sin internet."
            )
        else:
            tip = self.tr(
                "Una línea roja debajo de las palabras mal escritas en tus textos, notas "
                "y formularios. Con el botón derecho ves cómo se escriben. Usa el "
                "corrector de Windows, sin internet."
            )
        self.spelling_box.setToolTip(tip)
        self.spelling_box.setChecked(spelling.wanted(self.settings))
        self.spelling_box.toggled.connect(self._spelling_chosen)
        row.addWidget(self.spelling_box, 1)
        self.own_words_button = QPushButton(self.tr("&Mis palabras…"))
        self.own_words_button.setToolTip(
            self.tr("Las palabras que añadiste al diccionario, para quitar alguna")
        )
        self.own_words_button.clicked.connect(self._show_own_words)
        row.addWidget(self.own_words_button)
        layout.addLayout(row)
        language_row = QHBoxLayout()
        language_label = QLabel(self.tr("Idioma al e&scribir:"))
        self.spelling_language_box = QComboBox()
        self.spelling_language_box.setAccessibleName(self.tr("Idioma del corrector"))
        for choice, name in (
            (spelling.AUTOMATIC, self.tr("Español o inglés (lo averigua solo)")),
            (spelling.SPANISH, self.tr("Solo español")),
            (spelling.ENGLISH, self.tr("Solo inglés")),
        ):
            self.spelling_language_box.addItem(name, choice)
        self._choose(self.spelling_language_box, spelling.language_choice(self.settings))
        self.spelling_language_box.activated.connect(self._spelling_language_chosen)
        self.spelling_language_box.setEnabled(self.spelling_box.isChecked())
        language_label.setBuddy(self.spelling_language_box)
        language_row.addWidget(language_label)
        language_row.addWidget(self.spelling_language_box, 1)
        layout.addLayout(language_row)
        self.spelling_note = QLabel()
        self.spelling_note.setObjectName("dialogNote")
        self.spelling_note.setWordWrap(True)
        missing = self._missing_spelling(speller)
        self.spelling_note.setText(missing)
        self.spelling_note.setVisible(bool(missing))
        layout.addWidget(self.spelling_note)
        if sys.platform == "darwin":
            explained = self.tr(
                "Vale para los textos que escribes en la página, las notas, los campos de "
                "los formularios y «Editar texto». Usa el corrector del Mac, el mismo "
                "de Pages y Mail: funciona sin internet y ya conoce las palabras que le "
                "enseñaste allí. Las que añadas aquí se guardan solo en este programa."
            )
        elif sys.platform.startswith("linux"):
            explained = self.tr(
                "Vale para los textos que escribes en la página, las notas, los campos de "
                "los formularios y «Editar texto». Usa los diccionarios del sistema, los "
                "mismos de LibreOffice: funcionan sin internet. Las palabras que añadas "
                "aquí se guardan solo en este programa."
            )
        else:
            explained = self.tr(
                "Vale para los textos que escribes en la página, las notas, los campos de "
                "los formularios y «Editar texto». Usa el corrector de Windows, el mismo "
                "de Word: funciona sin internet y ya conoce las palabras que le añadiste "
                "allí. Las que añadas aquí se guardan solo en este programa."
            )
        about = QLabel(explained)
        about.setObjectName("dialogNote")
        about.setWordWrap(True)
        layout.addWidget(about)
        layout.addStretch(1)
        return page

    def _missing_spelling(self, speller) -> str:
        """What to say if the system lacks the checker of a language (or of both)."""
        if sys.platform.startswith("linux"):
            if speller.has(spelling.SPANISH):
                return ""
            return self.tr(
                "Falta el diccionario de español. Se añade instalando el paquete "
                "«hunspell-es» (en Ubuntu, también con el idioma español)."
            )
        if sys.platform != "win32":
            return ""
        how = self.tr("Se añade en Configuración de Windows → Hora e idioma → Idioma.")
        if not speller.available:
            return self.tr("Windows no tiene corrector de español ni de inglés.") + " " + how
        if not speller.has(spelling.SPANISH):
            return self.tr("Windows no tiene el corrector de español.") + " " + how
        return ""

    def _spelling_chosen(self, on: bool) -> None:
        self.settings.set(spelling.ON_SETTING, on)
        self.spelling_language_box.setEnabled(on)
        spell_marks.refresh_all()

    def _spelling_language_chosen(self, _index: int) -> None:
        self.settings.set(spelling.LANGUAGE_SETTING, self.spelling_language_box.currentData())
        spell_marks.refresh_all()

    def _show_own_words(self) -> None:
        OwnWordsDialog(self).exec()

    def _reading_cursor_chosen(self, on: bool) -> None:
        self.settings.set(reading.CURSOR_SETTING, on)
        self.window_.apply_pen_settings()

    def _screen_reader_chosen(self, on: bool) -> None:
        self.settings.set(reading.WITH_SCREEN_READER_SETTING, on)
        self.window_.apply_pen_settings()

    def _mail_chosen(self, _index: int) -> None:
        self.settings.set(mail.SETTING, self.mail_box.currentData() or None)

    def _sleep_chosen(self, on: bool) -> None:
        self.settings.set(tab_sleep.SLEEP_SETTING, on)
        self.sleep_minutes_box.setEnabled(on)

    # ---- pen and fingers ---------------------------------------------------

    def _build_pen(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        settings = self.settings

        intro = QLabel(
            self.tr(
                "Para pantallas táctiles y lápices. No hace falta tocar nada: con dos dedos "
                "se mueve y se amplía la página, y el lápiz dibuja con la herramienta elegida."
            )
        )
        intro.setObjectName("dialogNote")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        layout.addWidget(self._heading(self.tr("Lápiz")))
        self.pressure_box = QCheckBox(self.tr("Trazo más &grueso al apretar más el lápiz"))
        self.pressure_box.setToolTip(
            self.tr(
                "Solo con lápices que notan la presión. Sin esto, todo el trazo tiene "
                "el grosor elegido."
            )
        )
        self.pressure_box.setChecked(pen.pressure_wanted(settings))
        self.pressure_box.toggled.connect(lambda on: self._set_pen(pen.PRESSURE_SETTING, on))
        layout.addWidget(self.pressure_box)
        pen_note = QLabel(
            self.tr(
                "La goma del lápiz, o su botón apretado, borran sin tener que cambiar "
                "de herramienta."
            )
        )
        pen_note.setObjectName("dialogNote")
        pen_note.setWordWrap(True)
        layout.addWidget(pen_note)

        layout.addWidget(self._heading(self.tr("El dedo, con una herramienta en la mano")))
        self.finger_box = QComboBox()
        self.finger_box.setAccessibleName(self.tr("El dedo, con una herramienta en la mano"))
        for choice, name in (
            (pen.AUTO, self.tr("Automático: dibuja hasta que se use un lápiz")),
            (pen.DRAWS, self.tr("Dibuja y marca, como el lápiz")),
            (pen.MOVES, self.tr("Solo mueve la página")),
        ):
            self.finger_box.addItem(name, choice)
        self._choose(self.finger_box, pen.finger_mode(settings))
        self.finger_box.activated.connect(
            lambda _index: self._set_pen(pen.FINGER_SETTING, self.finger_box.currentData())
        )
        layout.addWidget(self.finger_box)
        self.finger_note = QLabel()
        self.finger_note.setObjectName("dialogNote")
        self.finger_note.setWordWrap(True)
        layout.addWidget(self.finger_note)

        layout.addStretch(1)
        self._refresh_pen()
        return page

    def _set_pen(self, name: str, value) -> None:
        self.settings.set(name, value)
        self.window_.apply_pen_settings()
        self._refresh_pen()

    def _refresh_pen(self) -> None:
        mode = pen.finger_mode(self.settings)
        if mode == pen.DRAWS:
            text = self.tr(
                "El dedo usa la herramienta elegida. Con dos dedos se mueve y se amplía la página."
            )
        elif mode == pen.MOVES:
            text = self.tr(
                "El dedo nunca pinta: se puede apoyar la mano en la pantalla al escribir "
                "con el lápiz."
            )
        elif pen.pen_seen(self.settings):
            text = self.tr(
                "Ya se ha usado un lápiz en este ordenador: el dedo solo mueve la página, "
                "para poder apoyar la mano al escribir."
            )
        else:
            text = self.tr(
                "Todavía no se ha usado ningún lápiz: el dedo usa la herramienta elegida. "
                "En cuanto se use un lápiz, el dedo solo moverá la página."
            )
        self.finger_note.setText(text)

    # ---- signing with a certificate ---------------------------------------

    def _build_signing(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        settings = self.settings

        layout.addWidget(self._heading(self.tr("Firma con certificado")))
        self.visible_box = QComboBox()
        self.visible_box.setAccessibleName(self.tr("Cómo se ve la firma con certificado"))
        self.visible_box.addItem(
            self.tr("Visible: un recuadro con el nombre y la fecha, donde hagas clic"), True
        )
        self.visible_box.addItem(
            self.tr("Invisible: solo se ve en el panel de firmas del lector"), False
        )
        self._choose(self.visible_box, certificate_settings.visible_wanted(settings))
        self.visible_box.activated.connect(
            lambda _index: self._set_signing(
                certificate_settings.VISIBLE_SETTING, self.visible_box.currentData()
            )
        )
        layout.addWidget(self.visible_box)
        self.handwritten_box = QCheckBox(self.tr("Poner mi &firma manuscrita en el recuadro"))
        self.handwritten_box.setToolTip(
            self.tr(
                "La firma guardada en «Mi firma e iniciales». Si no hay ninguna, solo va el texto."
            )
        )
        self.handwritten_box.setChecked(certificate_settings.handwritten_wanted(settings))
        self.handwritten_box.toggled.connect(
            lambda on: self._set_signing(certificate_settings.HANDWRITTEN_SETTING, on)
        )
        layout.addWidget(self.handwritten_box)

        layout.addWidget(self._heading(self.tr("Sello de tiempo")))
        self.timestamp_box = QCheckBox(self.tr("Añadir un &sello de tiempo (necesita internet)"))
        self.timestamp_box.setChecked(certificate_settings.timestamp_wanted(settings))
        self.timestamp_box.toggled.connect(
            lambda on: self._set_signing(certificate_settings.TIMESTAMP_SETTING, on)
        )
        layout.addWidget(self.timestamp_box)
        note = QLabel(
            self.tr(
                "Demuestra ante cualquiera la hora exacta de la firma. Se pide a un "
                "servidor de sellos de tiempo, al que solo se envía una huella del "
                "documento, nunca el documento. Sin él la firma vale igual."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        row = FormLayout()
        self.server_edit = QLineEdit(certificate_settings.timestamp_server(settings))
        self.server_edit.setAccessibleName(self.tr("Servidor de sellos de tiempo"))
        self.server_edit.editingFinished.connect(self._server_chosen)
        row.addRow(self.tr("Servidor:"), self.server_edit)
        layout.addLayout(row)

        layout.addStretch(1)
        self._refresh_signing()
        return page

    def _build_forms(self) -> QWidget:
        """«Crear formulario» (R.9): how new fields are made."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        settings = self.settings
        layout.addWidget(self._heading(self.tr("Crear formularios")))
        self.find_gaps_box = QCheckBox(
            self.tr("&Buscar los huecos al empezar un formulario en un documento sin campos")
        )
        self.find_gaps_box.setToolTip(
            self.tr("Pone un campo en cada línea, recuadro o casilla vacía, como Acrobat")
        )
        self.find_gaps_box.setChecked(form_design.find_on_start(settings))
        self.find_gaps_box.toggled.connect(
            lambda on: settings.set(form_design.FIND_ON_START_SETTING, on)
        )
        layout.addWidget(self.find_gaps_box)
        self.field_border_box = QCheckBox(self.tr("Los campos que pongo yo llevan &borde"))
        self.field_border_box.setToolTip(
            self.tr("Los que se ponen en los huecos no lo llevan: el papel ya tiene su línea")
        )
        self.field_border_box.setChecked(form_design.border_wanted(settings))
        self.field_border_box.toggled.connect(
            lambda on: settings.set(form_design.BORDER_SETTING, on)
        )
        layout.addWidget(self.field_border_box)
        rows = FormLayout()
        self.field_size_box = QComboBox()
        self.field_size_box.setAccessibleName(self.tr("Tamaño de la letra de los campos nuevos"))
        for size in form_design.FONT_SIZES:
            self.field_size_box.addItem(
                self.tr("Automático (se ajusta a la caja)") if not size else f"{size:g}", size
            )
        self._choose(self.field_size_box, form_design.font_size_wanted(settings))
        self.field_size_box.activated.connect(
            lambda _index: settings.set(
                form_design.FONT_SIZE_SETTING, self.field_size_box.currentData()
            )
        )
        rows.addRow(self.tr("&Letra de los campos nuevos:"), self.field_size_box)
        self.date_format_box = QComboBox()
        self.date_format_box.setAccessibleName(self.tr("Cómo se escriben las fechas"))
        for pattern in form_design.DATE_FORMATS:
            self.date_format_box.addItem(form_calc.DateFormat(pattern).example(), pattern)
        self._choose(self.date_format_box, form_design.date_format_wanted(settings))
        self.date_format_box.activated.connect(
            lambda _index: settings.set(
                form_design.DATE_FORMAT_SETTING, self.date_format_box.currentData()
            )
        )
        rows.addRow(self.tr("&Fechas:"), self.date_format_box)
        layout.addLayout(rows)
        note = QLabel(
            self.tr(
                "Cada campo se puede cambiar después: elígelo en «Crear formulario» y pulsa "
                "«Cambiar…»."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    def done(self, result: int) -> None:  # noqa: D102 - closing (also with Esc)
        if self.server_edit.text().strip() != certificate_settings.timestamp_server(self.settings):
            self._server_chosen()  # what was typed in the server is kept
        super().done(result)

    def _set_signing(self, name: str, value) -> None:
        self.settings.set(name, value)
        self._refresh_signing()

    def _server_chosen(self) -> None:
        text = self.server_edit.text().strip()
        self.settings.set(certificate_settings.TIMESTAMP_SERVER_SETTING, text)
        # Something that is not an address goes back to the one used.
        self.server_edit.setText(certificate_settings.timestamp_server(self.settings))

    def _refresh_signing(self) -> None:
        self.handwritten_box.setEnabled(certificate_settings.visible_wanted(self.settings))
        self.server_edit.setEnabled(certificate_settings.timestamp_wanted(self.settings))

    # ---- saving ------------------------------------------------------------

    def _build_saving(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        settings = self.settings

        intro = QLabel(
            self.tr(
                "No hace falta tocar nada: tal como viene, el programa nunca cambia un PDF "
                "sin que se lo pidas, y lo que haces no se pierde aunque se vaya la luz."
            )
        )
        intro.setObjectName("dialogNote")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        layout.addWidget(self._heading(self.tr("Al cerrar con cambios sin guardar")))
        self.close_box = QComboBox()
        self.close_box.setAccessibleName(self.tr("Al cerrar con cambios sin guardar"))
        for choice, name in (
            (save_settings.ASK, self.tr("Preguntar qué hacer")),
            (save_settings.SAVE, self.tr("Guardar siempre, sin preguntar")),
            (save_settings.DISCARD, self.tr("No guardar nunca sin que lo pida")),
        ):
            self.close_box.addItem(name, choice)
        self.close_box.setCurrentIndex(
            self.close_box.findData(save_settings.close_choice(settings))
        )
        self.close_box.activated.connect(
            lambda _index: self._set(save_settings.CLOSE_SETTING, self.close_box.currentData())
        )
        layout.addWidget(self.close_box)
        self.close_note = QLabel()
        self.close_note.setObjectName("dialogNote")
        self.close_note.setWordWrap(True)
        layout.addWidget(self.close_note)

        layout.addWidget(self._heading(self.tr("Guardar solo mientras trabajo")))
        self.autosave_box = QCheckBox(self.tr("&Guardar solo en el PDF cuando paro de editar"))
        self.autosave_box.setToolTip(
            self.tr(
                "Guarda tras un rato sin hacer cambios y al cambiar de pestaña; nunca "
                "mientras editas. Un PDF firmado no se guarda solo nunca."
            )
        )
        self.autosave_box.setChecked(save_settings.autosave_wanted(settings))
        self.autosave_box.toggled.connect(lambda on: self._set(save_settings.AUTOSAVE_SETTING, on))
        layout.addWidget(self.autosave_box)
        form = FormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.autosave_seconds_box = QComboBox()
        self.autosave_seconds_box.setAccessibleName(self.tr("Tiempo sin editar antes de guardar"))
        for seconds in save_settings.AUTOSAVE_SECONDS_CHOICES:
            name = (
                self.tr("{0} segundos").format(seconds)
                if seconds < 60
                else self.tr("1 minuto")
                if seconds == 60
                else self.tr("{0} minutos").format(seconds // 60)
            )
            self.autosave_seconds_box.addItem(name, seconds)
        self._choose(self.autosave_seconds_box, save_settings.autosave_seconds(settings))
        self.autosave_seconds_box.activated.connect(
            lambda _index: self._set(
                save_settings.AUTOSAVE_SECONDS_SETTING, self.autosave_seconds_box.currentData()
            )
        )
        form.addRow(self.tr("Guardar tras estar sin &editar:"), self.autosave_seconds_box)
        layout.addLayout(form)

        layout.addWidget(self._heading(self.tr("Versiones anteriores")))
        form = FormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.versions_count_box = QComboBox()
        self.versions_count_box.setAccessibleName(self.tr("Versiones de cada documento"))
        for count in save_settings.VERSIONS_COUNT_CHOICES:
            self.versions_count_box.addItem(self.tr("{0} versiones").format(count), count)
        self._choose(self.versions_count_box, save_settings.versions_count(settings))
        self.versions_count_box.activated.connect(
            lambda _index: self._set(
                save_settings.VERSIONS_COUNT_SETTING, self.versions_count_box.currentData()
            )
        )
        form.addRow(self.tr("De cada &documento se conservan:"), self.versions_count_box)
        self.versions_room_box = QComboBox()
        self.versions_room_box.setAccessibleName(self.tr("Espacio para las versiones"))
        for megabytes in save_settings.VERSIONS_ROOM_CHOICES:
            name = (
                self.tr("{0} MB").format(megabytes)
                if megabytes < 1024
                else self.tr("{0} GB").format(megabytes // 1024)
            )
            self.versions_room_box.addItem(name, megabytes)
        self._choose(self.versions_room_box, save_settings.versions_room_mb(settings))
        self.versions_room_box.activated.connect(
            lambda _index: self._set(
                save_settings.VERSIONS_ROOM_SETTING, self.versions_room_box.currentData()
            )
        )
        form.addRow(self.tr("Entre todas pueden &ocupar:"), self.versions_room_box)
        layout.addLayout(form)
        versions_note = QLabel(
            self.tr("Cuando se pasa de ahí, se borran las más antiguas la próxima vez que guardes.")
        )
        versions_note.setObjectName("dialogNote")
        versions_note.setWordWrap(True)
        layout.addWidget(versions_note)

        layout.addWidget(self._heading(self.tr("Cambios descartados")))
        form = FormLayout()
        form.setHorizontalSpacing(14)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.discarded_days_box = QComboBox()
        self.discarded_days_box.setAccessibleName(
            self.tr("Días que se conservan los cambios descartados")
        )
        self.discarded_days_box.setToolTip(
            self.tr(
                "Lo que dejas sin guardar al cerrar sigue en Archivo → Recuperar cambios "
                "descartados durante este tiempo."
            )
        )
        for days in save_settings.DISCARDED_DAYS_CHOICES:
            self.discarded_days_box.addItem(days_text(days), days)
        self._choose(self.discarded_days_box, save_settings.discarded_days(settings))
        self.discarded_days_box.activated.connect(
            lambda _index: self._set(
                save_settings.DISCARDED_DAYS_SETTING, self.discarded_days_box.currentData()
            )
        )
        form.addRow(self.tr("Se &conservan:"), self.discarded_days_box)
        layout.addLayout(form)

        layout.addStretch(1)
        self._refresh_saving()
        return page

    @staticmethod
    def _choose(box: QComboBox, value) -> None:
        box.setCurrentIndex(box.findData(value))

    def _set(self, name: str, value) -> None:
        """A saving preference has been chosen: keep it and follow it at once."""
        self.settings.set(name, value)
        self.window_.apply_save_settings()
        self._refresh_saving()

    def _refresh_saving(self) -> None:
        autosave = self.autosave_box.isChecked()
        # With saving by itself, closing saves too: there is nothing to choose.
        self.close_box.setEnabled(not autosave)
        self.autosave_seconds_box.setEnabled(autosave)
        days = days_text(save_settings.discarded_days(self.settings))
        if autosave:
            note = self.tr(
                "Con «Guardar solo» activado, al cerrar también se guarda sin preguntar."
            )
        elif self.close_box.currentData() == save_settings.SAVE:
            note = self.tr(
                "Si no querías guardar algo, está en Archivo → Versiones anteriores. "
                "Un PDF firmado sigue preguntando antes."
            )
        elif self.close_box.currentData() == save_settings.DISCARD:
            note = self.tr(
                "Cierra sin preguntar y sin tocar el PDF. Los cambios se conservan {0} en "
                "Archivo → Recuperar cambios descartados."
            ).format(days)
        else:
            note = self.tr("Te pregunta: Guardar / No guardar / Cancelar.")
        self.close_note.setText(note)

    def _build_translation(self, layout: QVBoxLayout) -> None:
        """«Traducir» (task R.11): into which language, and the languages downloaded."""
        from app.ui.translate_panel import language_name

        layout.addWidget(self._heading(self.tr("Traducir")))
        row = QHBoxLayout()
        label = QLabel(self.tr("Traducir &a:"))
        self.translate_target_box = QComboBox()
        self.translate_target_box.setAccessibleName(self.tr("Idioma al que se traduce"))
        self.translate_target_box.addItem(self.tr("El idioma del programa"), "")
        for code in translation.LANGUAGES:
            self.translate_target_box.addItem(language_name(code), code)
        current = self.settings.get(translation.TARGET_SETTING, "") or ""
        self.translate_target_box.setCurrentIndex(
            max(0, self.translate_target_box.findData(current))
        )
        self.translate_target_box.activated.connect(
            lambda _index: self.settings.set(
                translation.TARGET_SETTING, self.translate_target_box.currentData() or ""
            )
        )
        label.setBuddy(self.translate_target_box)
        row.addWidget(label)
        row.addWidget(self.translate_target_box, 1)
        layout.addLayout(row)
        self.translate_follow_box = QCheckBox(self.tr("Traducir cada &página al pasar"))
        self.translate_follow_box.setChecked(
            bool(self.settings.get(translation.FOLLOW_SETTING, True))
        )
        self.translate_follow_box.toggled.connect(
            lambda on: self.settings.set(translation.FOLLOW_SETTING, on)
        )
        layout.addWidget(self.translate_follow_box)
        self.translate_list = QListWidget()
        self.translate_list.setAccessibleName(self.tr("Idiomas descargados para traducir"))
        self.translate_list.setMaximumHeight(110)
        layout.addWidget(self.translate_list)
        bottom = QHBoxLayout()
        self.translate_space = QLabel()
        self.translate_space.setWordWrap(True)
        self.translate_remove_button = QPushButton(self.tr("&Borrar el idioma"))
        self.translate_remove_button.setToolTip(
            self.tr("Libera el espacio que ocupa. Si hace falta, se puede descargar otra vez.")
        )
        self.translate_remove_button.clicked.connect(self._remove_translation_model)
        bottom.addWidget(self.translate_space, 1)
        bottom.addWidget(self.translate_remove_button)
        layout.addLayout(bottom)
        self._refresh_translation_models()

    def _translation_folder(self):
        return self.settings.path.parent / translation.FOLDER

    def _refresh_translation_models(self) -> None:
        from PySide6.QtWidgets import QListWidgetItem

        from app.ui.translate_panel import language_name

        self.translate_list.clear()
        found = translation.installed(self._translation_folder())
        for model, size in found:
            item = QListWidgetItem(
                self.tr("{0} → {1} ({2})").format(
                    language_name(model.source),
                    language_name(model.target),
                    compress.size_text(size),
                )
            )
            item.setData(Qt.ItemDataRole.UserRole, model.name)
            self.translate_list.addItem(item)
        if found:
            self.translate_list.setCurrentRow(0)
            self.translate_space.setText(
                self.tr("Ocupan {0} en total.").format(
                    compress.size_text(sum(size for _model, size in found))
                )
            )
        else:
            self.translate_space.setText(
                self.tr(
                    "Ningún idioma descargado. Cada uno se descarga desde «Traducir» la "
                    "primera vez que hace falta."
                )
            )
        self.translate_list.setVisible(bool(found))
        self.translate_remove_button.setEnabled(bool(found))

    def _remove_translation_model(self) -> None:
        item = self.translate_list.currentItem()
        if item is None:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        model = next((m for m in translation.MODELS.values() if m.name == name), None)
        if model is not None:
            panel = getattr(self.window_, "translate_panel", None)
            if panel is not None:
                panel.translator.forget()  # Windows does not delete a file in use
            translation.remove(self._translation_folder(), model)
        self._refresh_translation_models()

    def _heading(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("settingsHeading")
        return label

    def _build_default_program(self, layout: QVBoxLayout) -> None:
        layout.addWidget(self._heading(self.tr("Abrir los PDF con Papiro PDF")))
        note = QLabel(
            self.tr(
                "Windows no deja que un programa se elija solo: se abrirá la ventana de "
                "Windows y allí eliges Papiro PDF para los archivos .pdf."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        row = QHBoxLayout()
        self.default_button = QPushButton(self.tr("Usar Papiro PDF para abrir los PDF…"))
        self.default_button.clicked.connect(self._make_default)
        row.addWidget(self.default_button)
        # The portable version leaves nothing behind unless asked: it can undo it.
        self.forget_button = QPushButton(self.tr("Quitar de «Abrir con»"))
        self.forget_button.setToolTip(
            self.tr("Windows deja de ofrecer este programa para abrir los PDF")
        )
        self.forget_button.clicked.connect(self._forget_default)
        row.addWidget(self.forget_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.default_status = QLabel()
        self.default_status.setObjectName("dialogNote")
        self.default_status.setWordWrap(True)
        layout.addWidget(self.default_status)
        self._refresh_default_program()

    def _build_linux_desktop(self, layout: QVBoxLayout) -> None:
        """Linux (task 7.6): the AppImage in the menu of applications and for PDFs."""
        layout.addWidget(self._heading(self.tr("Abrir los PDF con Papiro PDF")))
        note = QLabel(
            self.tr(
                "Pone Papiro PDF en el menú de aplicaciones y en «Abrir con», y lo elige "
                "para abrir los PDF. Si mueves el archivo .AppImage, ábrelo una vez desde "
                "su sitio nuevo y se corrige solo."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        row = QHBoxLayout()
        self.default_button = QPushButton(self.tr("Usar Papiro PDF para abrir los PDF"))
        self.default_button.clicked.connect(self._install_on_the_desktop)
        row.addWidget(self.default_button)
        self.forget_button = QPushButton(self.tr("Quitar del menú de aplicaciones"))
        self.forget_button.clicked.connect(self._remove_from_the_desktop)
        row.addWidget(self.forget_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.default_status = QLabel()
        self.default_status.setObjectName("dialogNote")
        self.default_status.setWordWrap(True)
        layout.addWidget(self.default_status)
        self.forget_button.setVisible(linux_desktop.is_installed())

    def _install_on_the_desktop(self) -> None:
        if linux_desktop.install():
            self.default_status.setText(
                self.tr("Hecho. Papiro PDF está en el menú de aplicaciones y abre los PDF.")
            )
        else:
            self.default_status.setText(
                self.tr("No se ha podido. Comprueba que puedes escribir en tu carpeta personal.")
            )
        self.forget_button.setVisible(linux_desktop.is_installed())

    def _remove_from_the_desktop(self) -> None:
        linux_desktop.uninstall()
        self.default_status.setText(self.tr("Papiro PDF ya no está en el menú de aplicaciones."))
        self.forget_button.setVisible(linux_desktop.is_installed())

    def _refresh_default_program(self) -> None:
        self.forget_button.setVisible(is_portable() and file_association.is_registered())

    def _make_default(self) -> None:
        if not file_association.register():
            self.default_status.setText(
                self.tr("No se ha podido avisar a Windows. Prueba desde «Abrir con» en un PDF.")
            )
            return
        opened = file_association.open_windows_default_programs()
        self.default_status.setText(
            self.tr("Hecho. En la ventana de Windows, busca Papiro PDF y elígelo para .pdf.")
            if opened
            else self.tr(
                "Hecho. Ahora, clic derecho en un PDF → Abrir con → Elegir otra aplicación "
                "→ Papiro PDF → Siempre."
            )
        )
        self._refresh_default_program()

    def _forget_default(self) -> None:
        file_association.unregister()
        self.default_status.setText(self.tr("Windows ya no ofrece Papiro PDF para los PDF."))
        self._refresh_default_program()

    def _size_chosen(self, _index: int) -> None:
        self.settings.set(SIZE_SETTING, self.size_box.currentData())
        self._refresh_restart_row()

    def _language_chosen(self, _index: int) -> None:
        self.settings.set(i18n.SETTING, self.language_box.currentData())
        self._refresh_restart_row()

    def _refresh_restart_row(self) -> None:
        """The restart is offered only while the size or the language chosen is
        not the one in use."""
        other_size = self.size_box.currentData() != self.window_.interface_size
        other_language = language_restart_needed(self.settings)
        self.restart_row.setVisible(other_size or other_language)

    def _restart(self) -> None:
        self.accept()
        self.window_.restart_program()


class OwnWordsDialog(QDialog):
    """The words the person added to the dictionary, to take some away."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Mis palabras"))
        self.setMinimumWidth(320)
        layout = QVBoxLayout(self)
        note = QLabel(
            self.tr(
                "Las palabras que añadiste con «Añadir al diccionario». Las que añadiste "
                "en Pages, Mail u otro programa del Mac también valen, pero se quitan allí."
            )
            if sys.platform == "darwin"
            else self.tr("Las palabras que añadiste con «Añadir al diccionario».")
            if sys.platform.startswith("linux")
            else self.tr(
                "Las palabras que añadiste con «Añadir al diccionario». Las que añadiste "
                "en Word o en Windows también valen, pero se quitan allí."
            )
        )
        note.setObjectName("dialogNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.words = QListWidget()
        self.words.setAccessibleName(self.tr("Mis palabras"))
        layout.addWidget(self.words, 1)
        row = QHBoxLayout()
        self.remove_button = QPushButton(self.tr("&Quitar"))
        self.remove_button.clicked.connect(self._remove)
        row.addWidget(self.remove_button)
        row.addStretch(1)
        close = QPushButton(self.tr("Cerrar"))
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)
        self._fill()

    def _fill(self) -> None:
        self.words.clear()
        own = spelling.speller().own_words()
        if own:
            self.words.addItems(own)
            self.words.setCurrentRow(0)
        else:
            self.words.addItem(self.tr("(Todavía ninguna)"))
            self.words.item(0).setFlags(Qt.ItemFlag.NoItemFlags)
        self.remove_button.setEnabled(bool(own))

    def _remove(self) -> None:
        item = self.words.currentItem()
        if item is None or not spelling.speller().own_words():
            return
        row = self.words.currentRow()
        spelling.speller().remove(item.text())
        self._fill()
        if self.words.count() and spelling.speller().own_words():
            self.words.setCurrentRow(min(row, self.words.count() - 1))
