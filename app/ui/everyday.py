"""The everyday requests that find each function (Ctrl+K) and each page of the
help (F1), besides their names: what people type, in their own words.

Each text holds the requests of one function with «;» between them. They are
translated as a whole: a catalog has what is said in *its* language, not these
words one by one. Leave out what the program does not do: a request that leads
to something else is worse than none.
"""

from functools import lru_cache

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication

from app.core import plain_words

_CONTEXT = "Everyday"

# Words that say nothing about what is wanted.
_SMALL = QT_TRANSLATE_NOOP(
    "Everyday",
    "a al de del el la lo los las un una unos unas en con por para y o que mi mis tu tus su "
    "este esta ese esa como se me quiero puedo hacer pdf pdfs archivo documento",
)

# By the id of a function (features.py), a command of the menu
# (command_palette.py) or a page of the help (help_topics.py).
REQUESTS = {
    "open": QT_TRANSLATE_NOOP(
        "Everyday",
        "abrir pdf; ver pdf; leer pdf; word a pdf; pasar word a pdf; convertir word a pdf; "
        "excel a pdf; convertir excel a pdf; powerpoint a pdf; convertir a pdf; abrir word; "
        "abrir pdf con contraseña",
    ),
    "search": QT_TRANSLATE_NOOP(
        "Everyday", "buscar palabra; buscar texto; buscar en el pdf; encontrar palabra"
    ),
    "copy": QT_TRANSLATE_NOOP(
        "Everyday", "copiar texto; copiar párrafo; copiar y pegar; seleccionar texto"
    ),
    "snapshot": QT_TRANSLATE_NOOP(
        "Everyday",
        "captura de pantalla; hacer captura; copiar imagen; copiar tabla; copiar un trozo de "
        "página; recortar un trozo",
    ),
    "translate": QT_TRANSLATE_NOOP(
        "Everyday", "traducir pdf; traducir al español; traducir del inglés; pasar a otro idioma"
    ),
    "read_aloud": QT_TRANSLATE_NOOP(
        "Everyday",
        "que me lo lea; escuchar pdf; oír el pdf; leer en alto; voz que lee; audiolibro; "
        "pasar a audio; narrador; texto a voz",
    ),
    "zoom_in": QT_TRANSLATE_NOOP(
        "Everyday", "ver más grande; letra más grande; hacer más grande; no veo bien; agrandar"
    ),
    "zoom_out": QT_TRANSLATE_NOOP("Everyday", "ver más pequeño; hacer más pequeño; achicar"),
    "rotate_view": QT_TRANSLATE_NOOP(
        "Everyday", "se ve torcido; se ve de lado; está al revés; ver del derecho"
    ),
    "reading_mode": QT_TRANSLATE_NOOP(
        "Everyday", "modo noche; fondo amarillo; cansancio de ojos; cansar menos la vista"
    ),
    "only_text": QT_TRANSLATE_NOOP(
        "Everyday",
        "letra más grande; no veo la letra; leer en una columna; quitar las columnas; leer sin "
        "imágenes; leer como un libro electrónico; cambiar la letra para leer",
    ),
    "auto_scroll": QT_TRANSLATE_NOOP(
        "Everyday",
        "que baje solo; que pase solo; leer sin tocar el ratón; bajar la página solo",
    ),
    "word_count": QT_TRANSLATE_NOOP(
        "Everyday",
        "cuántas palabras tiene; cuántos caracteres; cuánto se tarda en leer; límite de palabras",
    ),
    "fullscreen": QT_TRANSLATE_NOOP(
        "Everyday", "presentación a pantalla completa; proyectar; modo presentación; presentar"
    ),
    "properties": QT_TRANSLATE_NOOP(
        "Everyday",
        "qué letra usa; qué fuente usa; cuántas páginas tiene; cuánto ocupa; quién lo hizo; "
        "cambiar autor; cambiar título",
    ),
    "go_back": QT_TRANSLATE_NOOP("Everyday", "volver atrás; página anterior; volver al sitio"),
    "outline": QT_TRANSLATE_NOOP(
        "Everyday", "ver índice; tabla de contenidos; sumario; ir a un capítulo; ver capítulos"
    ),
    "split_pages": QT_TRANSLATE_NOOP(
        "Everyday",
        "dividir página en dos; partir página por la mitad; separar páginas dobles; "
        "dos páginas en una hoja; libro escaneado; cortar página por la mitad",
    ),
    "edit_outline": QT_TRANSLATE_NOOP(
        "Everyday",
        "crear índice; hacer un índice; poner índice; añadir índice; añadir capítulo; "
        "editar índice; cambiar nombre de un capítulo; quitar índice; borrar índice; "
        "crear tabla de contenidos; crear sumario",
    ),
    "save": QT_TRANSLATE_NOOP("Everyday", "guardar pdf; guardar cambios"),
    "save_as": QT_TRANSLATE_NOOP(
        "Everyday", "guardar copia; hacer una copia; cambiar nombre; guardar en otra carpeta"
    ),
    "print": QT_TRANSLATE_NOOP(
        "Everyday",
        "imprimir pdf; imprimir folleto; imprimir a doble cara; imprimir por las dos caras; "
        "imprimir dos páginas por hoja; varias páginas por hoja; imprimir en blanco y negro; "
        "sacar por la impresora",
    ),
    "layers": QT_TRANSLATE_NOOP(
        "Everyday",
        "quitar cosas de un plano; ver solo una parte del plano; ocultar los muebles; "
        "ocultar las cotas; ver las instalaciones; activar y desactivar capas",
    ),
    "print_poster": QT_TRANSLATE_NOOP(
        "Everyday",
        "imprimir en grande; imprimir un cartel; imprimir un plano en varias hojas; "
        "imprimir un a3 en dos a4; hacer un mural; partir una página en varias hojas",
    ),
    "email": QT_TRANSLATE_NOOP(
        "Everyday", "enviar pdf; mandar por correo; mandar por email; enviar por gmail"
    ),
    "highlight": QT_TRANSLATE_NOOP(
        "Everyday",
        "marcar texto; subrayar con rotulador; subrayar en amarillo; pintar texto; "
        "marcar en un escaneado; resaltar sin reconocer texto",
    ),
    "squiggly": QT_TRANSLATE_NOOP(
        "Everyday",
        "subrayar con ondas; línea ondulada; marcar una falta; señalar un error",
    ),
    "strikeout": QT_TRANSLATE_NOOP("Everyday", "tachar texto; tachar palabra; ponerle una raya"),
    "note": QT_TRANSLATE_NOOP(
        "Everyday",
        "poner comentario; añadir comentario; añadir nota; poner nota; comentar; escribir nota; "
        "hacer una anotación; responder una nota; contestar un comentario",
    ),
    "text_box": QT_TRANSLATE_NOOP(
        "Everyday",
        "añadir texto; poner texto; insertar texto; meter texto; escribir en el pdf; "
        "escribir encima; cambiar letra; cambiar fuente; negrita; color de letra; "
        "tamaño de letra; poner fecha",
    ),
    "callout": QT_TRANSLATE_NOOP(
        "Everyday",
        "texto con flecha; comentario con flecha; señalar algo con un texto; bocadillo; "
        "poner una llamada; globo de texto; indicar algo en un plano",
    ),
    "draw": QT_TRANSLATE_NOOP("Everyday", "escribir a mano; pintar; hacer un dibujo; garabatear"),
    "shapes": QT_TRANSLATE_NOOP(
        "Everyday",
        "poner flecha; dibujar flecha; hacer un círculo; rodear; dibujar cuadrado; "
        "poner recuadro; hacer una línea; dibujar una nube; rodear con una nube; "
        "dibujar un polígono; línea con esquinas",
    ),
    "measure": QT_TRANSLATE_NOOP(
        "Everyday",
        "cuánto mide una pared; medir un plano; calcular metros cuadrados; medir una habitación; "
        "poner la escala; sacar los metros de una obra; medir un terreno; sumar superficies",
    ),
    "eraser": QT_TRANSLATE_NOOP(
        "Everyday",
        "borrar subrayado; quitar subrayado; quitar resaltado; borrar nota; borrar anotaciones; "
        "borrar dibujo; quitar comentario; goma de borrar",
    ),
    "bookmark": QT_TRANSLATE_NOOP(
        "Everyday",
        "añadir marcador; poner marcador; poner marcapáginas; guardar página; por dónde iba; "
        "guardar dónde me quedé",
    ),
    "ocr": QT_TRANSLATE_NOOP(
        "Everyday",
        "no me deja subrayar; no puedo copiar el texto; no puedo buscar; subrayar escaneado; "
        "resaltar escaneado; copiar texto de una foto; sacar texto de una imagen; foto a texto; "
        "imagen a texto; escaneado a texto; pasar escaneado a texto",
    ),
    "annotations": QT_TRANSLATE_NOOP(
        "Everyday", "ver mis notas; ver subrayados; lista de comentarios; ver comentarios"
    ),
    "review": QT_TRANSLATE_NOOP(
        "Everyday", "estudiar; preguntarme la lección; aprender de memoria; preparar examen"
    ),
    "beside": QT_TRANSLATE_NOOP(
        "Everyday",
        "ver dos pdf a la vez; dos pantallas; pantalla dividida; partir pantalla; "
        "dos documentos a la vez; abrir otra ventana; ventana nueva",
    ),
    "link": QT_TRANSLATE_NOOP(
        "Everyday",
        "poner enlace; añadir enlace; insertar enlace; crear enlace; enlace a una web; "
        "enlace a una página; quitar enlace; cambiar enlace; poner un link; hipervínculo",
    ),
    "library": QT_TRANSLATE_NOOP(
        "Everyday",
        "buscar en varios pdf; buscar en todos los pdf; buscar en una carpeta; mis documentos",
    ),
    "summary": QT_TRANSLATE_NOOP(
        "Everyday",
        "hacer resumen; sacar lo subrayado; copiar lo subrayado; imprimir solo lo subrayado; "
        "exportar notas",
    ),
    "clean_copy": QT_TRANSLATE_NOOP(
        "Everyday",
        "quitar todos los subrayados; borrar todas las anotaciones; quitar todas las notas; "
        "quitar todos los comentarios; pdf sin subrayar; dejar el pdf limpio",
    ),
    "margins": QT_TRANSLATE_NOOP(
        "Everyday", "poner margen; más sitio para escribir; espacio para notas; agrandar margen"
    ),
    "insert_sheet": QT_TRANSLATE_NOOP(
        "Everyday",
        "añadir página en blanco; insertar página en blanco; añadir hoja en blanco; "
        "poner hoja en blanco; añadir hoja",
    ),
    "fill_form": QT_TRANSLATE_NOOP(
        "Everyday", "rellenar pdf; rellenar formulario; rellenar solicitud; marcar casilla"
    ),
    "create_form": QT_TRANSLATE_NOOP(
        "Everyday",
        "hacer formulario; pdf rellenable; hacer pdf rellenable; poner casillas; "
        "campo para escribir; formulario editable",
    ),
    "type_text": QT_TRANSLATE_NOOP(
        "Everyday",
        "escribir en el pdf; rellenar escaneado; rellenar sin campos; rellenar un impreso; "
        "poner una cruz; poner una x",
    ),
    "my_data": QT_TRANSLATE_NOOP(
        "Everyday", "poner mi nombre; poner mi dni; rellenar con mis datos; rellenar solo"
    ),
    "clear_form": QT_TRANSLATE_NOOP(
        "Everyday",
        "borrar lo rellenado; borrar lo escrito en el formulario; empezar de nuevo; "
        "limpiar formulario; dejar en blanco; formulario en blanco; quitar lo rellenado",
    ),
    "export_form": QT_TRANSLATE_NOOP(
        "Everyday",
        "sacar datos del formulario; exportar datos; pasar formulario a excel; "
        "guardar lo rellenado; copiar datos de un formulario; exportar fdf",
    ),
    "import_form": QT_TRANSLATE_NOOP(
        "Everyday",
        "meter datos en el formulario; importar datos; rellenar desde un archivo; "
        "rellenar con otro formulario; abrir fdf; abrir xfdf; importar fdf; importar xfdf",
    ),
    "fill_series": QT_TRANSLATE_NOOP(
        "Everyday", "rellenar muchos pdf; rellenar desde excel; cartas a varios clientes"
    ),
    "stamps": QT_TRANSLATE_NOOP(
        "Everyday", "poner sello; poner tic; marcar casilla; poner visto bueno; sello de pagado"
    ),
    "company_stamp": QT_TRANSLATE_NOOP(
        "Everyday", "sello de la empresa; tampón de empresa; guardar logo; guardar sello"
    ),
    "add_image": QT_TRANSLATE_NOOP(
        "Everyday",
        "añadir imagen; insertar imagen; poner imagen; pegar imagen; meter imagen; poner foto; "
        "meter foto; insertar foto; añadir foto; pegar captura; poner logo; añadir logo; "
        "insertar logo; insertar foto en la página",
    ),
    "sign_drawn": QT_TRANSLATE_NOOP(
        "Everyday",
        "firmar pdf; firmar documento; firmar contrato; firmar a mano; poner mi firma; "
        "poner firma; añadir firma; insertar firma; firma escaneada; firmar con el ratón",
    ),
    "initials_everywhere": QT_TRANSLATE_NOOP(
        "Everyday", "firmar todas las páginas; firmar todas las hojas; rubricar contrato"
    ),
    "my_signature": QT_TRANSLATE_NOOP(
        "Everyday", "crear firma; hacer mi firma; cambiar mi firma; subir mi firma"
    ),
    "sign_certificate": QT_TRANSLATE_NOOP(
        "Everyday",
        "firmar pdf; firma digital; firma electrónica; firmar con dni; firmar con dnie; "
        "firmar digitalmente; autofirma; firma con validez legal; certificado digital",
    ),
    "sign_close": QT_TRANSLATE_NOOP(
        "Everyday",
        "cerrar documento; bloquear pdf; que nadie lo cambie; que no se pueda modificar; "
        "firmar y bloquear; última firma; proteger contra cambios",
    ),
    "check_signatures": QT_TRANSLATE_NOOP(
        "Everyday", "ver firma; firma válida; saber si está firmado; quién firma; validar firma"
    ),
    "pages": QT_TRANSLATE_NOOP(
        "Everyday",
        "mover página; cambiar orden; cambiar páginas de sitio; ordenar pdf; organizar páginas",
    ),
    "rotate": QT_TRANSLATE_NOOP(
        "Everyday", "girar página; girar pdf; poner en horizontal; poner en vertical; dar la vuelta"
    ),
    "crop_pages": QT_TRANSLATE_NOOP(
        "Everyday", "cortar página; recortar pdf; quitar márgenes; quitar bordes; borde negro"
    ),
    "resize_pages": QT_TRANSLATE_NOOP(
        "Everyday", "cambiar tamaño de página; pasar a a4; a3 a a4; cambiar tamaño del papel"
    ),
    "delete_pages": QT_TRANSLATE_NOOP(
        "Everyday", "borrar página; quitar página; eliminar hoja; quitar hoja; borrar hoja"
    ),
    "insert_pages": QT_TRANSLATE_NOOP(
        "Everyday", "añadir página; añadir pdf a otro; meter página; meter un pdf en otro"
    ),
    "page_marks": QT_TRANSLATE_NOOP(
        "Everyday",
        "numerar páginas; poner número de página; poner encabezado; poner pie de página; "
        "poner marca de agua; quitar marca de agua; poner mi logo en todas las páginas; "
        "papel con membrete; cambiar el color del fondo; foliar un expediente; "
        "numerar varios documentos seguidos",
    ),
    "attachments": QT_TRANSLATE_NOOP(
        "Everyday", "adjuntar archivo; ver adjuntos; meter un archivo dentro; sacar adjunto"
    ),
    "merge": QT_TRANSLATE_NOOP(
        "Everyday",
        "juntar pdf; unir pdf; combinar pdf; fusionar pdf; varios pdf en uno; "
        "hacer un solo pdf; pegar dos pdf; juntar archivos; unir fotos en un pdf; "
        "juntar word y pdf; unir imágenes",
    ),
    "new_document": QT_TRANSLATE_NOOP(
        "Everyday",
        "crear pdf; pdf vacío; documento nuevo; hoja en blanco; empezar de cero; "
        "escribir un pdf nuevo; cuaderno en blanco",
    ),
    "split": QT_TRANSLATE_NOOP(
        "Everyday",
        "separar pdf; dividir pdf; partir pdf; cortar pdf; separar páginas; dividir por tamaño; "
        "partir en trozos de 10 megas; el archivo es muy grande para el correo",
    ),
    "extract_pages": QT_TRANSLATE_NOOP(
        "Everyday",
        "sacar una página; guardar solo una página; guardar una página suelta; separar páginas; "
        "quedarme con unas páginas",
    ),
    "photo_to_pdf": QT_TRANSLATE_NOOP(
        "Everyday",
        "jpg a pdf; pasar jpg a pdf; convertir jpg a pdf; foto a pdf; pasar fotos a pdf; "
        "imagen a pdf; imágenes a pdf; convertir imagen a pdf; png a pdf; escanear con el móvil",
    ),
    "scan": QT_TRANSLATE_NOOP(
        "Everyday", "escanear pdf; escanear documento; escanear a pdf; usar el escáner"
    ),
    "export": QT_TRANSLATE_NOOP(
        "Everyday",
        "pdf a jpg; pasar pdf a jpg; convertir pdf a jpg; pdf a imagen; pdf a png; pdf a foto; "
        "convertir pdf a imagen; guardar como imagen; pdf a texto; pdf a txt; convertir pdf",
    ),
    "to_powerpoint": QT_TRANSLATE_NOOP(
        "Everyday",
        "pdf a powerpoint; pasar pdf a powerpoint; convertir pdf a powerpoint; pdf a ppt; "
        "pdf a pptx; pdf a presentación; pdf a diapositivas; editar una presentación en pdf",
    ),
    "to_excel": QT_TRANSLATE_NOOP(
        "Everyday",
        "pdf a excel; pasar pdf a excel; convertir pdf a excel; copiar una tabla; sacar una tabla; "
        "extraer tablas; pasar una tabla a excel; extracto del banco a excel",
    ),
    "extract_images": QT_TRANSLATE_NOOP(
        "Everyday",
        "sacar fotos de un pdf; sacar las fotos; extraer imágenes; guardar una foto del pdf; "
        "guardar las imágenes; copiar una foto del pdf; recuperar fotos",
    ),
    "task_list": QT_TRANSLATE_NOOP(
        "Everyday",
        "hacer varias cosas a la vez; hacer siempre lo mismo; reconocer y comprimir una carpeta; "
        "automatizar tareas; guardar una lista de tareas; hacer todo de una vez",
    ),
    "many_files": QT_TRANSLATE_NOOP(
        "Everyday",
        "comprimir varios pdf; comprimir muchos pdf; convertir varios archivos; "
        "convertir una carpeta; pasar muchos word a pdf; varias fotos a la vez; "
        "hacer lo mismo con todos; reconocer varios pdf; por lotes; numerar varios pdf",
    ),
    "to_word": QT_TRANSLATE_NOOP(
        "Everyday",
        "pdf a word; pasar pdf a word; convertir pdf a word; convertir a word; convertir pdf; "
        "abrir en word; editar en word; editar pdf",
    ),
    "edit_text": QT_TRANSLATE_NOOP(
        "Everyday",
        "editar pdf; editar texto; cambiar texto; modificar texto; modificar pdf; borrar texto; "
        "quitar texto; eliminar texto; borrar palabra; cambiar palabra; sustituir palabra; "
        "corregir error; corregir errata; superíndice; subíndice; letra pequeña arriba; "
        "metros cuadrados; poner viñetas; hacer una lista; lista numerada; numerar una lista; "
        "sangría; tachar una palabra del texto; separar las letras; editar un pdf escaneado; "
        "editar escaneado; cambiar el texto de una foto; cambiar texto de una imagen; "
        "corregir un documento escaneado",
    ),
    "replace": QT_TRANSLATE_NOOP(
        "Everyday",
        "cambiar una palabra en todo el documento; cambiar un nombre en todo el pdf; "
        "sustituir una palabra; reemplazar todo; cambiar todas las palabras; "
        "buscar y sustituir; cambiar el nombre de un contrato",
    ),
    "edit_images": QT_TRANSLATE_NOOP(
        "Everyday",
        "quitar imagen; borrar imagen; borrar foto; cambiar imagen; mover imagen; mover foto; "
        "quitar logo; girar imagen; voltear imagen; recortar imagen; recortar foto; traer al "
        "frente; enviar al fondo; editar pdf",
    ),
    "edit_shapes": QT_TRANSLATE_NOOP(
        "Everyday",
        "quitar una línea; borrar una raya; borrar una línea; quitar un recuadro; borrar un "
        "cuadro; mover una línea; quitar una tabla; borrar los bordes; cambiar el color de una "
        "tabla; cambiar el color de fondo; hacer una línea más gruesa; alargar una línea",
    ),
    "redact": QT_TRANSLATE_NOOP(
        "Everyday",
        "tapar dni; tachar dni; tachar datos; borrar datos; ocultar datos; ocultar texto; "
        "tapar texto; tapar nombre; poner negro; censurar pdf; típex; blanquear; anonimizar; "
        "protección de datos",
    ),
    "find_data": QT_TRANSLATE_NOOP(
        "Everyday",
        "buscar dni; buscar y tapar; tapar todos los dni; tapar teléfonos; tapar correos; "
        "tapar emails; tapar cuentas; tapar iban; tapar tarjetas; ocultar datos personales; "
        "tapar datos personales; borrar datos personales; quitar datos personales; "
        "encontrar datos personales; tapar un nombre en todo el documento; "
        "tapar cif; anonimizar un documento; rgpd",
    ),
    "prepare_send": QT_TRANSLATE_NOOP(
        "Everyday",
        "aplanar pdf; que no lo cambien; que no se pueda editar; no editable; bloquear edición; "
        "quitar metadatos; borrar metadatos; subir a la sede electrónica; pasar a pdf/a",
    ),
    "compress": QT_TRANSLATE_NOOP(
        "Everyday",
        "comprimir pdf; reducir pdf; reducir tamaño; reducir peso; bajar peso; pesa mucho; "
        "ocupa mucho; demasiado grande; hacer que pese menos; que ocupe menos; no me deja adjuntar",
    ),
    "password": QT_TRANSLATE_NOOP(
        "Everyday",
        "poner contraseña; quitar contraseña; que no se pueda imprimir; que no se pueda copiar; "
        "que no se pueda modificar; proteger pdf; proteger con contraseña; "
        "bloquear pdf; desbloquear pdf; desproteger pdf; quitar permisos; quitar restricciones; "
        "quitar protección; pdf protegido; no me deja imprimir; no me deja copiar",
    ),
    "compare": QT_TRANSLATE_NOOP(
        "Everyday", "comparar pdf; ver diferencias; ver cambios; comparar versiones; qué cambia"
    ),
    # Commands of the menu.
    "settings": QT_TRANSLATE_NOOP(
        "Everyday",
        "modo oscuro; tema oscuro; fondo negro; poner en negro; cambiar idioma; "
        "cambiar atajos; botones más grandes; ajustes",
    ),
    "versions": QT_TRANSLATE_NOOP(
        "Everyday",
        "recuperar versión; versión anterior; volver a la versión anterior; recuperar original; "
        "he guardado sin querer; copia de seguridad",
    ),
    "recover_discarded": QT_TRANSLATE_NOOP(
        "Everyday",
        "recuperar cambios; no guardé; se me olvidó guardar; cerré sin guardar; "
        "he perdido los cambios; recuperar lo no guardado",
    ),
    "check_updates": QT_TRANSLATE_NOOP(
        "Everyday", "actualizar programa; actualizar papiro; última versión; qué versión tengo"
    ),
    "copy_report": QT_TRANSLATE_NOOP("Everyday", "no funciona; da error; informar de un fallo"),
    # Pages of the help.
    "appearance": QT_TRANSLATE_NOOP(
        "Everyday",
        "modo oscuro; tema oscuro; fondo negro; cambiar idioma; botones más grandes; "
        "letra más grande",
    ),
    "keys": QT_TRANSLATE_NOOP("Everyday", "cambiar atajos; atajos de teclado; teclas rápidas"),
    "spelling": QT_TRANSLATE_NOOP("Everyday", "corregir faltas; revisar ortografía"),
    "screen_reader": QT_TRANSLATE_NOOP(
        "Everyday", "leer en voz alta; que me lo lea; escuchar pdf; pdf a voz"
    ),
    "updates": QT_TRANSLATE_NOOP("Everyday", "actualizar programa; última versión"),
    "pen_touch": QT_TRANSLATE_NOOP("Everyday", "escribir con el lápiz; escribir con el dedo"),
}


def _translate(text: str) -> str:
    return QCoreApplication.translate(_CONTEXT, text)


def small_words() -> frozenset[str]:
    """The words that do not count, in the language of the interface."""
    return _as_set(_translate(_SMALL))


@lru_cache(maxsize=4)
def _as_set(text: str) -> frozenset[str]:
    return frozenset(plain_words.words_of(text))


def fit(item_id: str, query: str) -> int | None:
    """How well ``query`` fits what people call the function, command or page
    ``item_id`` (see ``plain_words.fit``)."""
    requests = REQUESTS.get(item_id)
    return plain_words.fit(query, _translate(requests), small_words()) if requests else None


def words_that_matter(query: str) -> str:
    """``query`` without «de», «un», «pdf»… and without «¿?»."""
    words = [word for word in (part.strip("¿?¡!.,;:") for part in query.split()) if word]
    small = small_words()
    kept = [word for word in words if not set(plain_words.words_of(word)) <= small]
    return " ".join(kept or words or query.split())


def nearly(query: str, items: list) -> list:
    """The functions or pages for a long request that finds nothing whole: the
    ones that fit it without one of its words."""
    for shorter in plain_words.most_of(query, small_words()):
        found = [item for item in items if fit(item.id, shorter) is not None]
        if found:
            return found
    return []
