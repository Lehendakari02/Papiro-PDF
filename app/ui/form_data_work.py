"""«Vaciar el formulario», «Guardar los datos» y «Traer datos» (task V.10): what
the window does with the data of a form.

The fields are read by the helper process, as the form is at that moment with
the changes not saved (``PdfView.want_form_data``), and each function goes on
when they arrive. What changes the form is one change, undone at once.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QLocale, QObject
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMenu

from app.core import form_data, i18n, saving, series
from app.core.xfa import XfaKind

MESSAGE_MS = 10_000
KIND_SETTING = "formularios/datos_formato"  # the kind of file chosen last time
FOLDER_SETTING = "formularios/datos_carpeta"
SHOWN = 8  # names of a list in a message


class FormDataWork(QObject):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self._going_on: tuple[object, Callable] | None = None
        # The tests answer instead of a person.
        self.target_answer: Path | str | None = None
        self.source_answer: Path | str | None = None
        self.row_answer: int | None = None
        self.outcome: form_data.Outcome | None = None  # of the last data brought

    # ---- the three functions ------------------------------------------------

    def clear(self) -> bool:
        return self._read_form(self._clear)

    def export(self) -> bool:
        return self._read_form(self._export)

    def bring(self, path: str | Path | None = None) -> bool:
        """``path``: a file of data opened or dropped on the window."""
        if not self._can_go_on():
            return False
        if path is None:
            path = self._ask_source()
            if path is None:
                return False
        try:
            found = form_data.read(Path(path))
        except form_data.DataError as error:
            self._cannot_read(str(error))
            return False
        except series.TableError as error:
            self.window._show_problem(
                self.tr("No se han podido traer los datos"), self._table_problem(str(error))
            )
            return False
        return self._read_form(lambda answers: self._bring(answers, found, Path(path).name))

    def open_data(self, path: str | Path) -> bool:
        """A file of data (FDF, XFDF) opened as if it were a document: its data
        go in the form in front, if there is one."""
        if self.window.pdf_view.page_count == 0:
            self.window._show_problem(
                self.tr("Son los datos de un formulario"),
                self.tr(
                    "«{0}» lleva solo los datos, no el formulario. Abre antes el PDF del "
                    "formulario y después este archivo."
                ).format(Path(path).name),
            )
            return False
        return self.bring(path)

    def add_to_menu(self, menu: QMenu) -> None:
        """The three functions, in the menu of the right button on a field."""
        for name in ("clear_form", "export_form", "import_form"):
            menu.addAction(self.window.feature_actions[name])

    # ---- reading the form first -----------------------------------------------

    def _can_go_on(self) -> bool:
        window = self.window
        if window.pdf_view.page_count == 0:
            self._say(self.tr("Abre primero un documento."))
            return False
        if window.current_document.xfa is XfaKind.DYNAMIC:
            window._say_only_adobe_fills()
            return False
        return True

    def _read_form(self, go_on: Callable) -> bool:
        if not self._can_go_on():
            return False
        view = self.window.pdf_view
        self._going_on = (view, go_on)
        view.want_form_data()
        return True

    def form_read(self, view, answers: list[form_data.Answer]) -> None:
        """The fields asked for are here (``PdfView.form_read``)."""
        going_on, self._going_on = self._going_on, None
        if going_on is None or going_on[0] is not view or view is not self.window.pdf_view:
            return  # another document is in front now
        if not answers:
            self._say(self.tr("Este documento no tiene campos de formulario."))
            return
        going_on[1](answers)

    # ---- emptying ----------------------------------------------------------------

    def _clear(self, answers: list[form_data.Answer]) -> None:
        order = form_data.emptying(answers)
        if order is None:
            self._say(self.tr("El formulario ya está vacío."))
            return
        self.window.pdf_view.fill_all(order)
        text = self.tr("Formulario vacío. Campos borrados: {0}. Ctrl+Z lo deshace.").format(
            len(order.fills)
        )
        back = sum(1 for fill in order.fills if fill.after)
        if back:
            text = self.tr(
                "Formulario vacío. Campos borrados: {0}; de ellos, con el valor que trae el "
                "propio formulario: {1}. Ctrl+Z lo deshace."
            ).format(len(order.fills), back)
        self._say(text)

    # ---- taking the data out --------------------------------------------------------

    def _export(self, answers: list[form_data.Answer]) -> None:
        window = self.window
        if not form_data.filled(answers):
            self._say(self.tr("El formulario está vacío: no hay datos que guardar."))
            return
        page = window.current_document
        target = self._ask_target(page.path or Path(page.title))
        if target is None:
            return
        # Between columns, what the Excel of this computer expects.
        comma = QLocale().decimalPoint() == ","
        try:
            count = form_data.write(
                answers, target, page.path.name if page.path else "", ";" if comma else ","
            )
        except saving.SaveError as error:
            reasons = {
                saving.LOCKED: self.tr(
                    "Otro programa tiene abierto «{0}». Ciérralo y vuelve a probar."
                ),
                saving.NO_SPACE: self.tr("No queda sitio en el disco para guardar «{0}»."),
            }
            reason = reasons.get(
                error.kind,
                self.tr("«{0}» no se puede escribir ahí. Prueba en otra carpeta."),
            )
            window._show_problem(
                self.tr("No se han podido guardar los datos"), reason.format(target.name)
            )
            return
        window.settings.set(KIND_SETTING, target.suffix.lower())
        window.settings.set(FOLDER_SETTING, str(target.parent))
        text = self.tr("Datos guardados en «{0}». Campos rellenos: {1}.").format(target.name, count)
        if any(answer.password and answer.value for answer in answers):
            text += " " + self.tr("Las contraseñas no se guardan.")
        self._say(text)

    def _kinds(self) -> dict[str, str]:
        return {
            form_data.XLSX: self.tr("Libro de Excel (*.xlsx)"),
            form_data.CSV: self.tr("Tabla CSV (*.csv)"),
            form_data.FDF: self.tr("Datos de formulario de Acrobat (*.fdf)"),
            form_data.XFDF: self.tr("Datos de formulario en XML (*.xfdf)"),
        }

    def _ask_target(self, document: Path) -> Path | None:
        if self.target_answer is not None:
            return Path(self.target_answer)
        kinds = self._kinds()
        kind = self.window.settings.get(KIND_SETTING)
        kind = kind if kind in kinds else form_data.XLSX
        name = self.tr("{0} - datos").format(document.stem) + kind
        chosen, picked = QFileDialog.getSaveFileName(
            self.window,
            self.tr("Guardar los datos del formulario"),
            str(document.with_name(name)),
            ";;".join(kinds.values()),
            kinds[kind],
        )
        if not chosen:
            return None
        return with_kind(Path(chosen).absolute(), next(k for k in kinds if kinds[k] == picked))

    # ---- bringing data in ---------------------------------------------------------------

    def _ask_source(self) -> Path | None:
        if self.source_answer is not None:
            return Path(self.source_answer)
        window = self.window
        start = window.settings.get(FOLDER_SETTING)
        document = window.current_document.path
        if not isinstance(start, str) or not Path(start).is_dir():
            start = str(document.parent) if document else ""
        chosen, _picked = QFileDialog.getOpenFileName(
            window,
            self.tr("Elige el archivo con los datos"),
            start,
            self.tr(
                "Datos de formulario (*.xlsx *.xlsm *.csv *.txt *.fdf *.xfdf *.pdf);;"
                "Todos los archivos (*)"
            ),
        )
        if not chosen:
            return None
        window.settings.set(FOLDER_SETTING, str(Path(chosen).parent))
        return Path(chosen)

    def _bring(self, answers: list[form_data.Answer], found, name: str) -> None:
        if isinstance(found, series.Table):
            data = form_data.standing(found, answers)
            if data is None:
                row = self._ask_row(found)
                if row is None:
                    return
                data = form_data.from_row(found, row)
        else:
            data = found
        outcome = form_data.bring(answers, data)
        self.outcome = outcome
        if outcome.order is not None:
            self.window.pdf_view.fill_all(outcome.order)
        self._say_brought(outcome, name)

    def _ask_row(self, table: series.Table) -> int | None:
        """A table with several rows: which one goes in this form."""
        if self.row_answer is not None:
            return self.row_answer
        column = series.name_column(table)
        names = [f"{n}. {row[column]}" for n, row in enumerate(table.rows, 1)]
        name, accepted = QInputDialog.getItem(
            self.window,
            self.tr("Traer datos"),
            self.tr(
                "La tabla tiene {0} filas. Elige cuál va en este formulario.\n"
                "(Para hacer un PDF por cada fila está «Rellenar en serie».)"
            ).format(len(table.rows)),
            names,
            0,
            False,
        )
        return names.index(name) if accepted else None

    def _say_brought(self, outcome: form_data.Outcome, name: str) -> None:
        if outcome.order is None and not outcome.problems:
            if outcome.same:
                self._say(self.tr("El formulario ya tenía esos datos: no cambia nada."))
            else:
                self.window._show_problem(
                    self.tr("Ningún dato es de este formulario"),
                    self.tr(
                        "Los nombres de «{0}» no coinciden con los campos de este documento. "
                        "En una tabla, la primera fila lleva los nombres de los campos: "
                        "«Guardar los datos» hace una con todos los de este formulario."
                    ).format(name),
                )
            return
        done = self.tr("Datos puestos. Campos rellenados: {0}. Ctrl+Z lo deshace.").format(
            outcome.changed
        )
        if not outcome.problems and not outcome.unknown:
            self._say(done)
            return
        parts = [done if outcome.changed else self.tr("No se ha puesto ningún dato.")]
        reasons = {
            form_data.NOT_A_CHOICE: self.tr("«{0}»: «{1}» no es una de sus opciones."),
            form_data.NOT_VALID: self.tr("«{0}»: «{1}» no es la cantidad o la fecha que pide."),
            form_data.TOO_LONG: self.tr("«{0}»: «{1}» no cabe en el campo."),
            form_data.LOCKED: self.tr("«{0}»: el formulario no deja cambiar este campo."),
        }
        lines = [
            reasons[why].format(field, value if len(value) <= 60 else value[:59] + "…")
            for why, field, value in outcome.problems
        ]
        if lines:
            parts.append("\n".join([self.tr("Estos se han dejado como estaban:"), *_first(lines)]))
        if outcome.unknown:
            parts.append(
                self.tr("En este formulario no hay campos para: {0}.").format(
                    ", ".join(_first(list(outcome.unknown)))
                )
            )
        self.window._show_problem(self.tr("Traer datos"), "\n\n".join(parts))

    # ---- what went wrong --------------------------------------------------------------------

    def _cannot_read(self, error: str) -> None:
        title = self.tr("No se han podido traer los datos")
        if error.startswith(form_data.NO_DATA):
            text = self.tr("Ese archivo no tiene datos de un formulario.")
        else:
            text = self.tr(
                "No se ha podido leer el archivo: está dañado, tiene contraseña o no es de "
                "los que se pueden usar (Excel, CSV, FDF, XFDF o un PDF con el formulario "
                "relleno)."
            )
        self.window._show_problem(title, text)

    def _table_problem(self, error: str) -> str:
        if error.startswith(series.NO_ROWS):
            return self.tr(
                "La tabla solo tiene una fila. La primera fila son los nombres de los campos; "
                "los datos van debajo."
            )
        return self.window._table_problem(error)

    def _say(self, text: str) -> None:
        self.window.statusBar().showMessage(text, MESSAGE_MS)


def with_kind(target: Path, kind: str) -> Path:
    """The name chosen, with the end of the kind of file picked: some windows
    for saving do not change it when another kind is picked."""
    if target.suffix.lower() == kind:
        return target
    if target.suffix.lower() in form_data.KINDS:
        changed = target.with_suffix(kind)
    else:
        changed = target.with_name(target.name + kind)
    number = 2
    free = changed
    while free.exists():  # nobody has asked about writing over this one
        free = changed.with_name(f"{changed.stem} ({number}){kind}")
        number += 1
    return free


def _first(names: list[str]) -> list[str]:
    if len(names) <= SHOWN:
        return names
    more = i18n.tr("y {0} más").format(len(names) - SHOWN)
    return [*names[:SHOWN], more]
