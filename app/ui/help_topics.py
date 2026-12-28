"""The built-in help: what every function does and how to use it.

Every function of ``app.ui.features`` has its page here (a test makes sure of
it), plus pages for what has no button: saving and recovering, tabs, settings,
keys, pen and touch… The help window (F1) shows them and finds them by what the
user wants to do, with the same rules as the search of the documents (no
accents, no capitals).

The text is written for someone who does not know the program: short steps,
the words of the buttons, nothing technical. A key is never written here: the
window says the key each function has now, because each person can change them.
"""

import datetime
import sys
from dataclasses import dataclass

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication

from app.core import plain_words
from app.core.settings import Settings
from app.core.text import normalize_for_search
from app.ui import everyday
from app.ui.features import FEATURES, MODES, Feature, Mode, menu_name, mode_words

_CONTEXT = "Help"

# Sections that are not a mode.
SAVING = "Guardar y no perder nada"
COMFORT = "Comodidad y ajustes"
SECTIONS = [mode.value for mode in MODES] + [SAVING, COMFORT]


def translate(text: str) -> str:
    """``text`` in the language of the interface (the names and descriptions of
    the functions are translated with the tool bars)."""
    done = QCoreApplication.translate(_CONTEXT, text)
    return done if done != text else QCoreApplication.translate("Features", text)


@dataclass(frozen=True)
class Topic:
    """One page of the help."""

    id: str
    section: str
    title: str
    summary: str
    steps: tuple[str, ...] = ()
    tips: tuple[str, ...] = ()
    keywords: str = ""
    # "Hazlo ahora" runs this function of the tool bars…
    feature: str | None = None
    # …or this command of the menus (an id of ``MainWindow.key_commands``).
    command: str | None = None
    # More words that find it, written apart from ``keywords`` (each is
    # translated as a whole).
    more_keywords: str = ""
    # The name of the button whose menu has the function ("" if it has a
    # button of its own): the first step says where it is (task R.3h).
    in_menu: str = ""


_FEATURES = {feature.id: feature for feature in FEATURES}

# What to say about each function, by its id: (steps, tips, more keywords).
# A function not built yet has no steps: the window says it is coming.
ON_LINUX = sys.platform.startswith("linux")

_SCAN_ON_WINDOWS = (
    (
        "Pon las hojas en el escáner o en la impresora multifunción y pulsa «Escanear» "
        "(en el modo Organizar).",
        "Elige el escáner y de dónde salen las hojas: el cristal (una hoja cada vez) o "
        "el alimentador (todas seguidas, por una cara o por las dos).",
        "Pulsa «Escanear». Con el cristal, pon la hoja siguiente y pulsa «Escanear otra "
        "hoja» tantas veces como haga falta.",
        "Arrastra las páginas para cambiarlas de orden o quita las que sobren, y pulsa "
        "«Crear PDF».",
    ),
    (
        "Las hojas torcidas se enderezan solas y, a doble cara, se quitan las caras de "
        "detrás que estén en blanco.",
        "Al crear el PDF se reconoce su texto, para que puedas buscar y subrayar en él "
        "(se puede desactivar en la misma ventana).",
        "«Normal (200 ppp)» basta para casi todo; «Alta (300 ppp)» es para la letra muy "
        "pequeña y ocupa más.",
        "Si tu escáner no aparece, instala su programa para Windows (el controlador del "
        "fabricante), enciéndelo y pulsa «Buscar». Sirve cualquier escáner que funcione "
        "con «Fax y Escáner de Windows».",
    ),
    "escáner scanner impresora multifunción alimentador doble cara digitalizar papel hojas",
)
# On the Mac the same window, with ImageCaptureCore instead of WIA (task 7.8).
_SCAN_ON_A_MAC = (
    _SCAN_ON_WINDOWS[0],
    (
        *_SCAN_ON_WINDOWS[1][:-1],
        QT_TRANSLATE_NOOP(
            "Help",
            "Si tu escáner no aparece, enciéndelo y pulsa «Buscar». Sirve cualquier escáner "
            "que el Mac vea en Ajustes del Sistema → Impresoras y escáneres, como con la app "
            "«Captura de Imagen».",
        ),
    ),
    _SCAN_ON_WINDOWS[2],
)
# On Linux the same window, with SANE instead of WIA (task 7.8).
_SCAN_ON_LINUX = (
    _SCAN_ON_WINDOWS[0],
    (
        *_SCAN_ON_WINDOWS[1][:-1],
        QT_TRANSLATE_NOOP(
            "Help",
            "Si tu escáner no aparece, enciéndelo y pulsa «Buscar». Sirve cualquier escáner "
            "que funcione en Linux, como con «Escáner de documentos»; algunas marcas piden "
            "instalar antes su controlador para Linux.",
        ),
    ),
    _SCAN_ON_WINDOWS[2],
)
# Both kept for the catalogs (tools/idiomas.py), whatever system makes them.
SCAN_TEXTS = tuple(
    text
    for steps, tips, words in (_SCAN_ON_A_MAC, _SCAN_ON_LINUX, _SCAN_ON_WINDOWS)
    for text in (*steps, *tips, words)
)

_HOW: dict[str, tuple[tuple[str, ...], tuple[str, ...], str]] = {
    # ---- Leer ----
    "open": (
        (
            "Pulsa «Abrir» y elige el PDF.",
            "También puedes arrastrar uno o varios PDF a la ventana: cada uno se abre "
            "en su pestaña.",
            "Para abrirlos con doble clic, haz que Papiro PDF sea tu programa de PDF "
            "(Ajustes → General → «Usar Papiro PDF para abrir los PDF…»).",
        ),
        (
            "Menú → Archivo → Abrir recientes guarda los 12 últimos; los 5 últimos "
            "salen también en la pantalla de bienvenida.",
            "Al abrir el programa vuelven las pestañas de la última vez, cada una en su página.",
            "Si el PDF tiene contraseña, la pide. La contraseña nunca se guarda.",
            "También abre documentos de Word (.docx y el antiguo .doc), Excel (.xlsx, "
            ".xls), PowerPoint (.pptx, .ppt), LibreOffice (.odt), RTF, libros "
            "electrónicos (ePub, MOBI, FB2), XPS, texto (.txt) e imágenes: se convierten "
            "en un PDF al abrirlos, con su formato (negritas, listas, tablas, imágenes), y "
            "puedes subrayarlos y anotarlos como cualquier otro. El original no se toca.",
            "Si tienes Office o LibreOffice instalados, el Word antiguo, el Excel y el "
            "PowerPoint los convierten ellos, y se ven exactamente igual. Sin ellos, el "
            "programa los lee solo: cada hoja de Excel sale como una tabla y cada "
            "diapositiva como una página (de un .ppt antiguo, solo su texto).",
            "Ese PDF es una copia: para conservarlo con tus cambios, «Guardar» o "
            "«Guardar como» lo guarda junto al original, con el mismo nombre y «.pdf».",
            "La pestaña lleva el nombre del original («Informe.doc», «Informe.docx»), para "
            "distinguirlos aunque se llamen igual.",
            QT_TRANSLATE_NOOP(
                "Help",
                "Esas copias se hacen en la carpeta temporal del Mac y el programa las borra "
                "solo al abrirse, cuando llevan un día sin usarse (nunca si tienen cambios sin "
                "guardar que se pueden recuperar).",
            )
            if sys.platform == "darwin"
            else QT_TRANSLATE_NOOP(
                "Help",
                "Esas copias se hacen en la carpeta temporal del sistema y el programa las borra "
                "solo al abrirse, cuando llevan un día sin usarse (nunca si tienen cambios sin "
                "guardar que se pueden recuperar).",
            )
            if ON_LINUX
            else QT_TRANSLATE_NOOP(
                "Help",
                "Esas copias se hacen en la carpeta temporal de Windows y el programa las borra "
                "solo al abrirse, cuando llevan un día sin usarse (nunca si tienen cambios sin "
                "guardar que se pueden recuperar).",
            ),
            "Lo que es cada archivo se mira por dentro, no por el nombre: un Word que "
            "alguien ha llamado «.pdf» se abre igual.",
            "Si un archivo está vacío (0 bytes), el programa lo dice: suele ser una "
            "descarga o una copia que no terminó. Vuelve a descargarlo.",
        ),
        "doble clic arrastrar soltar predeterminado contraseña recientes word docx doc "
        "excel xls xlsx hoja cálculo powerpoint ppt pptx presentación diapositivas office "
        "convertir epub libro electrónico xps txt texto imagen dañado vacío temporal",
    ),
    "search": (
        (
            "Escribe en la casilla «Buscar» de arriba.",
            "Intro va al siguiente resultado y Mayús+Intro al anterior (también las "
            "flechas abajo y arriba).",
            "A la izquierda sale la lista de resultados con la frase de cada uno: un "
            "clic te lleva a él.",
        ),
        (
            "No distingue tildes ni mayúsculas: «camion» encuentra «CAMIÓN». La ñ "
            "no es una n: «año» no encuentra «ano».",
            "Encuentra palabras partidas con guion al final de línea y frases que "
            "pasan a la línea o a la página siguiente.",
            "Opciones: «Palabra completa», «Coincidencia exacta» y «Aproximada, para "
            "escaneados» (para los fallos típicos del texto reconocido: 1 y l, 0 y o, "
            "rn y m).",
            "Para buscar en todos tus documentos a la vez, usa la «Carpeta de documentos» "
            "(modo Anotar).",
        ),
        "lupa palabra frase tildes aproximada escaneado resultados",
    ),
    "copy": (
        (
            "Arrastra el ratón sobre el texto para seleccionarlo.",
            "Pulsa «Copiar», o el botón derecho → Copiar, y pégalo donde quieras.",
        ),
        (
            "Doble clic selecciona una palabra; Mayús+clic, hasta ese punto; Ctrl+A, "
            "todo el documento. Esc quita la selección.",
            "Lo copiado sale como texto seguido: las líneas de un párrafo se unen y "
            "las palabras partidas con guion vuelven a estar enteras.",
            "En una página escaneada no hay texto que copiar: primero «Reconocer "
            "texto» (modo Anotar).",
        ),
        "seleccionar pegar portapapeles word apuntes",
    ),
    "zoom_in": (
        (
            "Pulsa «+» en la barra de abajo a la derecha (o Ctrl + «+»), o Ctrl + la rueda "
            "del ratón, o pellizca con dos dedos.",
            "Abajo a la derecha está el tamaño en % con una barra para cambiarlo.",
        ),
        ("Con mucho zoom solo se dibuja lo que se ve, así que sigue yendo fluido.",),
        "más grande lupa ampliar porcentaje",
    ),
    "zoom_out": (
        (
            "Pulsa «−» en la barra de abajo a la derecha (o Ctrl + «−»), o Ctrl + la rueda "
            "del ratón hacia atrás, o junta dos dedos.",
        ),
        ("Abajo a la derecha está el tamaño en % con una barra para cambiarlo.",),
        "más pequeño porcentaje",
    ),
    "fit_comfortable": (
        ("Pulsa «Tamaño inicial» y el documento vuelve al tamaño con el que se abrió.",),
        (
            "Los documentos se abren ajustados al ancho, pero nunca a más del 125 %, "
            "para que se lean cómodos.",
        ),
        "",
    ),
    "fit_width": (
        ("Pulsa «Ajustar al ancho»: la página ocupa todo el ancho de la ventana.",),
        ("Si abres un panel o cambias el tamaño de la ventana, se queda ajustada.",),
        "",
    ),
    "fit_page": (("Pulsa «Ver página entera»: cabe la hoja completa en la pantalla.",), (), ""),
    "two_pages": (
        (
            "Pulsa el botón de las dos hojas, abajo a la derecha junto al tamaño, o "
            "Menú → Ver → Dos páginas.",
            "Las páginas salen de dos en dos, como un libro abierto. El mismo botón "
            "vuelve a una debajo de otra.",
        ),
        (
            "Con «Portada aparte» (Menú → Ver) la primera página va sola, como la "
            "portada de un libro, y las pares quedan a la izquierda. Quítalo si el "
            "documento no tiene portada.",
            "«Ajustar al ancho» y «Ver página entera» encajan las dos páginas a la vez.",
            "Para leer página a página, elige «Ver página entera»: Av Pág, Re Pág y "
            "la barra espaciadora pasan a la página siguiente o a la anterior entera "
            "(o a las dos siguientes).",
            "El programa lo recuerda para los documentos que abras después. Solo "
            "cambia lo que ves: el PDF no cambia.",
        ),
        "libro abierto doble pantalla ancha",
    ),
    "rotate_view": (
        ("En el menú Ver, pulsa «Girar vista»: las páginas se giran solo en la pantalla.",),
        (
            "El archivo no cambia. Para girar las páginas de verdad, usa «Rotar» en el "
            "modo Organizar.",
        ),
        "dar la vuelta tumbar de lado",
    ),
    "reading_mode": (
        ("Pulsa «Modo lectura»: el papel pasa a un tono sepia, cálido, para leer muchas horas.",),
        (
            "Menú → Ver → Papel de las páginas elige Blanco, Sepia o Noche (papel oscuro "
            "y letra clara).",
            "Menú → Ver → Tema pone el programa claro u oscuro.",
            "Solo cambia lo que ves: el PDF y lo que se imprime no cambian.",
        ),
        "sepia noche oscuro cansancio ojos",
    ),
    "fullscreen": (
        ("Pulsa «Pantalla completa»: solo se ve el documento.",),
        ("Esc vuelve a la ventana normal.",),
        "",
    ),
    "go_to_page": (
        (
            "Abajo, en «Página [12] de 39», escribe el número y pulsa Intro.",
            "Si escribes el número de un apartado («3.2», «capítulo II»), te lleva a él.",
        ),
        (
            "Si el libro numera sus páginas a su manera (el prólogo en «i, ii, iii»), "
            "el cuadro dice ese número, con la hoja de verdad entre paréntesis: "
            "«Página [vii] (7 de 39)». Escribe el número del libro y te lleva allí.",
        ),
        "número saltar romanos libro",
    ),
    "snapshot": (
        (
            "Pulsa «Capturar zona» (modo Leer) y arrastra un recuadro sobre lo que quieras.",
            "Se copia como imagen: pégalo en Word, en un correo o en tus apuntes.",
        ),
        (
            "Se copia tal como se ve, con tus subrayados y notas, y al tamaño de la "
            "pantalla: acerca el zoom antes si lo quieres más nítido.",
            "Puedes capturar varias zonas seguidas; Esc o el botón otra vez lo deja.",
        ),
        "captura imagen pantallazo esquema",
    ),
    "properties": (
        (
            "Menú → Archivo → «Propiedades del documento».",
            "En «Descripción» cambia el título, el autor, el asunto o las palabras clave "
            "y pulsa «Aplicar»; el archivo cambia al guardar.",
        ),
        (
            "«Archivo y PDF» dice el tamaño de página (A4, Carta…), la versión y si "
            "tiene formulario, firmas o adjuntos.",
            "«Seguridad» dice qué deja hacer el autor; «Letras», si van dentro del archivo.",
            "El título es lo que enseñan Adobe y el navegador arriba al abrirlo.",
        ),
        "información metadatos título autor detalles",
    ),
    "reopen_tab": (
        (
            "Archivo → «Volver a abrir la pestaña cerrada», o clic derecho en una pestaña.",
            "Cada vez abre la anterior: hasta las 20 últimas cerradas.",
        ),
        (
            "Vuelve en la página donde estaba. Lo que no se guardó al cerrar está en "
            "Archivo → «Recuperar cambios descartados».",
            "Clic derecho en una pestaña: cerrar las demás o las de la derecha, abrir su "
            "carpeta o copiar la ruta del archivo.",
        ),
        "reabrir recuperar cerrar sin querer pestañas carpeta ruta",
    ),
    "go_back": (
        (
            "Haz clic en un enlace del documento, por ejemplo en una línea de su índice: "
            "te lleva a su página.",
            "Pulsa «Volver», abajo junto al número de página, y estás otra vez donde leías.",
        ),
        (
            "También vuelve después de ir a un apartado, a una página, a un marcador o al "
            "resultado de una búsqueda.",
            "Los botones laterales del ratón van atrás y adelante, como en un navegador.",
            "Un enlace a una web se abre en tu navegador, y uno a un correo, en tu programa "
            "de correo. Al pasar el ratón ves a dónde lleva de verdad.",
            "Por seguridad, los enlaces a programas o archivos del ordenador no se abren.",
        ),
        "enlace enlaces link hipervínculo web página internet pulsar atrás regresar",
    ),
    "go_forward": (
        ("Después de «Volver», te lleva de nuevo al sitio del que volviste.",),
        ("Si sigues otro enlace, se empieza desde ahí.",),
        "adelante enlace",
    ),
    "outline": (
        (
            "Pulsa «Índice»: se abre el panel de la izquierda con los apartados del documento.",
            "Un clic en un apartado te lleva allí.",
        ),
        (
            "Arriba del todo salen tus marcadores («Mis marcadores»).",
            "Si el PDF no trae índice, lo dice, y con «Añadir apartado» le haces uno. Para ir a "
            "un apartado por su número, usa «Ir a apartado».",
        ),
        "apartados capítulos panel lateral",
    ),
    "thumbnails": (
        ("Pulsa «Miniaturas»: el panel de la izquierda enseña las páginas en pequeño.",),
        (
            "Un clic en una te lleva a ella.",
            "Arrastrándolas se cambia el orden de las páginas (ver «Ordenar páginas»).",
        ),
        "panel lateral",
    ),
    "save": (
        (
            "Pulsa «Guardar»: tus cambios se escriben en el mismo PDF.",
            "Está apagado cuando no hay nada pendiente.",
        ),
        (
            "El PDF solo cambia cuando guardas. Abajo a la derecha siempre ves si está "
            "«Guardado» o con «Cambios sin guardar»; la pestaña lleva un punto.",
            "Si el archivo está ocupado (otro programa, OneDrive…), avisa y no pierdes nada.",
            "Si prefieres que guarde solo, actívalo en Ajustes → Guardado.",
        ),
        "",
    ),
    "save_as": (
        (
            "Pulsa «Guardar como» y elige nombre y carpeta: se crea una copia nueva.",
            "Sigues trabajando en la copia nueva; el original queda como estaba.",
        ),
        (),
        "copia duplicar otro nombre",
    ),
    "print": (
        (
            "Pulsa «Imprimir» y elige la impresora y el papel.",
            "En «Páginas» puedes poner todas, la que estás viendo o unas concretas, "
            "como «1-5, 8, 12-».",
            "A la derecha se ve cómo va a salir cada hoja: pasa de una a otra con las flechas. "
            "La raya de puntos es hasta donde llega la impresora.",
        ),
        (
            "La casilla «Con las anotaciones» decide si salen tus subrayados y notas.",
            "En «Tamaño» puedes ajustar la página al papel, encoger solo lo que no quepa, "
            "dejarla a su tamaño real o elegir el tanto por ciento.",
            "«Orientación» pone el papel vertical u horizontal; en «Automática», como es cada "
            "página.",
            "«Cuáles» imprime solo las impares o solo las pares: para las dos caras a "
            "mano, primero las impares, da la vuelta al papel y luego las pares.",
            "«En orden inverso» saca la última primero, para impresoras que dejan las "
            "hojas boca arriba.",
            "«Páginas por hoja» pone 2, 4, 6, 9 o 16 páginas en cada cara, más "
            "pequeñas, para gastar menos papel con los apuntes.",
            "«Folleto» pone dos páginas por cara en el orden justo: dobla las hojas "
            "por la mitad, grápalas y se leen como un libro. Se imprime por las dos "
            "caras; si tu impresora no puede, elige en «Cuáles» «Solo las caras de "
            "delante», da la vuelta al montón de hojas y luego «Solo las de detrás».",
            "«Póster» reparte una página grande en varias hojas. Está también en «Imprimir en "
            "póster».",
            "Se imprime en segundo plano: puedes seguir leyendo.",
        ),
        "papel tamaño A3 A4 vista previa escala orientación "
        "impresora pares impares folleto libro varias por hoja inverso dos caras poster",
    ),
    "layers": (
        (
            "Elige «Capas» (en la flecha de «Miniaturas», en Leer, o en el menú Ver). Se abre la "
            "lista a la izquierda.",
            "Quita la marca de lo que no quieras ver y vuelve a ponerla para verlo otra vez. Un "
            "título marca o quita todo lo que tiene debajo.",
            "Para ver una sola, haz clic derecho en ella y elige «Ver solo esta capa».",
            "«Como estaban» vuelve a lo que se ve al abrir el documento.",
        ),
        (
            "Solo tienen capas algunos documentos, sobre todo planos y mapas hechos con "
            "programas de dibujo. En los demás la pestaña «Capas» no sale.",
            "Ocultar una capa no la borra ni cambia el archivo. Al imprimir, al exportar y al "
            "extraer o dividir páginas sale lo que estás viendo.",
            "¿Quieres que el documento se abra siempre así, también en otros programas? Pulsa "
            "«Que se abra así» y guarda.",
            "Quien reciba el archivo puede volver a ver las capas ocultas. Lo que nadie deba "
            "ver, déjalo a la vista y bórralo con «Tapar datos».",
        ),
        "capa plano mapa autocad cad instalaciones muebles cotas ocultar mostrar activar "
        "desactivar niveles",
    ),
    "print_poster": (
        (
            "Ve a la página y elige «Imprimir en póster» (en la flecha de «Imprimir», en Leer, o "
            "en el menú Archivo).",
            "En «Tamaño del póster» di cuántas hojas quieres. También puede salir a su tamaño "
            "real, con el ancho en centímetros que escribas o agrandado.",
            "Mira a la derecha cómo se reparte y pulsa «Imprimir».",
            "Recorta el borde de arriba y el de la izquierda de cada hoja, por las marcas, y "
            "pégala encima de la anterior.",
        ),
        (
            "Lo que cada hoja repite de la de al lado (la franja azul) sirve para pegarlas. "
            "Cambia cuánto en «Se repite para pegar».",
            "Cada hoja lleva abajo su número, su fila y su columna. Si no quieres nada en los "
            "bordes, quita «Marcas para cortar y el número de cada hoja».",
            "Un plano A2 sale en cuatro hojas A4 un poco más pequeño, por los márgenes de la "
            "impresora. Para medir sobre el papel, elige «El tamaño real del documento».",
            "Se pone de pie o tumbado solo, como salga más grande o con menos hojas.",
        ),
        "cartel mural plano mapa grande a3 a2 a1 a0 varias hojas pegar trozos mosaico ampliar "
        "tamaño real escala solape marcas de corte",
    ),
    "email": (
        (
            "Pulsa «Enviar por correo» (en Leer, junto a «Imprimir», o en el menú Archivo).",
            "Si tienes un programa de correo como Outlook o Thunderbird, se abre un correo "
            "nuevo con el PDF ya adjunto y el nombre del documento como asunto: escribe a "
            "quién y pulsa «Enviar» en tu correo.",
            "Con Gmail u otro correo en el navegador, se abre un correo nuevo allí y la "
            "carpeta con el PDF marcado: arrástralo al correo.",
        ),
        (
            "La primera vez que no hay programa de correo, pregunta con qué correo escribes "
            "y lo recuerda. Se cambia en Ajustes → General → Enviar por correo.",
            "Si tienes cambios sin guardar, primero se guardan, para que vayan en el correo.",
            "Si el PDF ocupa más de 20 MB, ofrece enviar una copia más ligera, porque muchos "
            "correos no admiten adjuntos tan grandes. Tu documento no cambia.",
            "El programa no envía nada por su cuenta: el correo sale cuando tú pulsas «Enviar».",
            "Para una sede electrónica o para quitar datos ocultos antes de enviarlo, usa "
            "«Preparar para enviar» (en Organizar).",
        ),
        "email e-mail mail correo electrónico mandar adjuntar compartir gmail outlook "
        "hotmail thunderbird yahoo",
    ),
    "translate": (
        (
            "Pulsa «Traducir» (en Leer): al lado del documento sale la página que estás "
            "leyendo traducida a tu idioma.",
            "Para traducir solo un trozo, selecciónalo con el ratón, pulsa con el botón "
            "derecho y elige «Traducir».",
            "La primera vez con cada idioma, pulsa «Descargar»: se descarga una sola vez y "
            "después se traduce sin internet.",
        ),
        (
            "El idioma del documento se reconoce solo. Si no acierta, elígelo en «De».",
            "Se traduce al idioma del programa; puedes elegir otro en «A».",
            "Con «Traducir cada página al pasar», al cambiar de página se traduce la nueva.",
            "Se traduce entre español, inglés, francés, alemán, italiano, portugués, "
            "catalán, euskera y gallego.",
            "Todo se hace en tu ordenador: el texto nunca sale de él. El documento no cambia.",
            "Es una traducción automática: sirve para entender un texto; para algo "
            "importante, revísala.",
            "Una página escaneada no tiene texto: usa antes «Reconocer texto».",
            "Los idiomas descargados se pueden borrar en Ajustes → General → Traducir.",
        ),
        "traducción traductor idioma inglés francés alemán italiano portugués catalán "
        "euskera gallego english translate lengua extranjera",
    ),
    "read_aloud": (
        (
            "Pulsa «En voz alta»: la voz empieza por lo que se ve arriba en la página y se marcan "
            "la frase y la palabra que está leyendo.",
            "Para oír solo un trozo, selecciónalo antes. Para empezar en un punto, pulsa ahí con "
            "el botón derecho y elige «Leer en voz alta desde aquí».",
            "Abajo aparecen los mandos: pausar y seguir, párrafo anterior o siguiente, la "
            "velocidad y la voz.",
            "Para terminar, cierra los mandos o pulsa otra vez «En voz alta».",
        ),
        (
            "No lee cabeceras, pies ni números de página, y en las páginas con columnas lee una "
            "columna y después la otra.",
            "La página sigue a la voz. Si te vas a mirar otra parte, te deja allí: para volver, "
            "pulsa el número de página que hay en los mandos.",
            "Puedes subrayar o tomar notas mientras escuchas, y mirar otro documento sin que pare.",
            "La velocidad se recuerda, y la voz también: una para cada idioma.",
            "Las voces son las de tu ordenador: el texto no sale de él y no hace falta internet.",
            "Una página escaneada no tiene texto: usa antes «Reconocer texto».",
        ),
        "voz audio escuchar oír altavoz narrador audiolibro velocidad repasar leer en alto "
        "text to speech tts",
    ),
    "only_text": (
        (
            "En «Leer», abre la flecha de «Modo lectura» y elige «Ver solo el texto»: el documento "
            "sale con la letra grande y en una sola columna.",
            "Arriba tienes los mandos: letra más pequeña o más grande, «Letra de libro» y el "
            "color del papel (blanco, sepia o noche).",
            "Para volver, pulsa «Volver a las páginas»: sigues en el mismo sitio.",
        ),
        (
            "Las columnas se leen una detrás de otra, y no salen las cabeceras, los pies ni los "
            "números de página.",
            "Puedes seleccionar, copiar, subrayar, buscar, traducir y leer en voz alta igual que "
            "en la página: lo que subrayes aquí queda subrayado en el PDF.",
            "Las imágenes no se ven, y en las tablas salen las palabras seguidas: para eso, vuelve "
            "a las páginas.",
            "Una página escaneada no tiene texto: usa antes «Reconocer texto».",
            "Solo cambia lo que ves; el archivo no cambia. El tamaño y la letra se recuerdan.",
        ),
        "letra grande columna móvil libro electrónico vista cansada baja visión reflow lector "
        "inmersivo",
    ),
    "auto_scroll": (
        (
            "En «Leer», abre la flecha de «Modo lectura» y elige «Desplazamiento automático»: el "
            "documento empieza a bajar solo.",
            "Abajo eliges la velocidad, más despacio o más deprisa, sin que se pare.",
            "La barra espaciadora lo para y lo pone en marcha otra vez.",
            "Para terminar, cierra los mandos o pulsa Escape.",
        ),
        (
            "Puedes subir o bajar tú con la rueda del ratón: sigue desde donde lo dejes.",
            "Funciona también viendo solo el texto y a pantalla completa.",
            "La velocidad se recuerda. Al llegar al final, se para.",
        ),
        "bajar solo scroll velocidad teleprompter partitura manos libres",
    ),
    "word_count": (
        (
            "En «Leer», abre la flecha de «Modo lectura» y elige «Contar palabras».",
            "Sale una tabla con las palabras, los caracteres, los párrafos y el tiempo de lectura "
            "de lo seleccionado, de la página y de todo el documento.",
            "Deja la ventana abierta y selecciona otro trozo, o cambia de página: se cuenta solo.",
        ),
        (
            "También está al pulsar el botón derecho sobre la página.",
            "Cuenta todo lo escrito, también cabeceras, pies y números de página.",
            "El tiempo de lectura es aproximado: unas 230 palabras por minuto.",
            "Las páginas escaneadas sin texto no se cuentan: usa antes «Reconocer texto».",
        ),
        "número palabras caracteres letras extensión límite trabajo tiempo de lectura",
    ),
    "undo": (
        ("Pulsa «Deshacer» para quitar el último cambio; puedes ir hacia atrás sin límite.",),
        ("Cada documento tiene su propio deshacer.",),
        "atrás error equivocado",
    ),
    "redo": (("Pulsa «Rehacer» para volver a poner lo que deshiciste.",), (), ""),
    # ---- Anotar ----
    "highlight": (
        (
            "Selecciona el texto y pulsa «Resaltar».",
            "Sin nada seleccionado, el rotulador se queda en la mano: todo lo que "
            "selecciones queda resaltado. Esc lo suelta.",
            "La flecha de al lado elige el color (cualquiera) y la opacidad.",
        ),
        (
            "Con el rotulador en la mano, doble clic resalta una palabra.",
            "En una página escaneada, pasa el rotulador por encima de los renglones: se marcan "
            "aunque no haya texto que seleccionar. Con Ctrl, también sobre una imagen dentro de "
            "un texto.",
            "También resalta lo que tú has escrito en la página, como si fuera del documento.",
            "Haz clic en algo ya resaltado y sale una barra pequeña: cambia el color o la "
            "opacidad, bórralo o escribe un comentario.",
            "Lo que tiene comentario lleva un globito al final: pasa el ratón para leerlo y haz "
            "clic para cambiarlo. Sale también en «Anotaciones» y en el resumen.",
            "En la flecha también está «Guardar en favoritas».",
        ),
        "fosforito rotulador marcar amarillo comentar comentario opinar apuntar al lado",
    ),
    "underline": (
        (
            "Selecciona el texto y pulsa «Subrayar».",
            "Sin nada seleccionado, se queda en la mano hasta que pulses Esc.",
            "La flecha de al lado elige el color y la opacidad.",
        ),
        (
            "Haz clic en un subrayado para cambiarle el color, borrarlo o escribir un comentario "
            "sobre él.",
        ),
        "raya debajo",
    ),
    "squiggly": (
        (
            "Está en la flecha del botón «Subrayar».",
            "Selecciona el texto y pulsa «Subrayado ondulado». Sin nada seleccionado, se queda "
            "en la mano hasta que pulses Esc.",
        ),
        (
            "Sale con el mismo color y la misma opacidad que «Subrayar».",
            "También está en el botón derecho, sobre el texto seleccionado, y en la barra "
            "pequeña que sale al escribir un cuadro de texto.",
        ),
        "corregir falta ortografía error ondas zigzag",
    ),
    "strikeout": (
        (
            "Selecciona el texto y pulsa «Tachar».",
            "Sin nada seleccionado, se queda en la mano hasta que pulses Esc.",
        ),
        (),
        "",
    ),
    "note": (
        (
            "Pulsa «Nota» y haz clic en la página donde quieres dejarla.",
            "Escribe y pulsa Guardar (o Ctrl+Intro, Esc o un clic fuera). «Cancelar» la descarta.",
        ),
        (
            "Un clic en una nota la abre para leerla, cambiarla o borrarla. Al pasar el "
            "ratón por encima se lee.",
            "Una nota de otra persona (hecha con Adobe, Edge…) se abre igual: lees lo que "
            "dice, le respondes y firmas con tu nombre. La respuesta queda en el "
            "PDF para los programas que enseñan conversaciones; Edge solo enseña la nota.",
            "Si alguien comentó un subrayado, haz doble clic en él para leerlo y responder.",
            "Desde una nota puedes enlazar a otro documento (botón derecho).",
        ),
        "comentario post-it pósit adhesiva responder respuesta contestar nota de otro adobe",
    ),
    "text_box": (
        (
            "Pulsa «Cuadro de texto» y haz clic donde quieras escribir: se escribe en "
            "la propia página.",
            "Encima sale una barra pequeña: letra más grande o más pequeña (A+, A−), "
            "negrita (N), cursiva (I), resaltar (ab), subrayar (S), tachar (T) y colores.",
            "Ctrl+Intro, Esc, «Hecho» o un clic fuera lo dejan puesto. Deshacer (Ctrl+Z) lo quita.",
        ),
        (
            "Al escribir -> sale →, y => sale ⇒. El botón «→ ✓» tiene muchos más símbolos.",
            "Arrastrando el borde derecho del marco cambias el ancho.",
            "Para cambiar un texto ya puesto, haz doble clic en él. Con un clic lo eliges: "
            "«Aspecto» le cambia el tipo de letra y el tamaño sin abrirlo.",
            "Con el rotulador, el subrayado o el tachado en la mano marcas palabras de tu "
            "texto; el buscador también lo encuentra.",
            "La flecha del botón elige el tipo de letra, el tamaño y el color.",
        ),
        "escribir encima símbolos flecha negrita cursiva letra resaltar subrayar mis apuntes",
    ),
    "callout": (
        (
            "Está en la flecha del botón «Texto». También en el botón derecho, sobre la página.",
            "Pulsa en lo que quieres señalar y arrastra hasta donde irá el texto. Con un clic, "
            "el texto se coloca solo al lado.",
            "Escribe y pulsa «Hecho», o haz clic fuera.",
        ),
        (
            "Haz clic en él para elegirlo: arrastra el texto y la flecha sigue señalando el "
            "mismo sitio; arrastra la punta para que señale otra cosa.",
            "Para cambiar lo que dice, haz doble clic en el texto.",
            "La flecha y el recuadro salen con el color y el grosor de «Formas». Con el globo "
            "elegido, la barra pequeña les cambia el color.",
            "A un cuadro de texto ya puesto también se le puede poner una flecha, o quitársela, "
            "con el botón derecho.",
        ),
        "llamada bocadillo señalar indicar apuntar flecha comentario recuadro globo",
    ),
    "draw": (
        (
            "Pulsa «Dibujar» y dibuja con el ratón pulsado, con el lápiz o con el dedo.",
            "La flecha de al lado elige color, grosor y opacidad.",
        ),
        (
            "Con un lápiz que nota la presión, el trazo es más grueso donde aprietas.",
            "La goma del lápiz, o su botón, borran sin cambiar de herramienta.",
            "Haz clic en un trazo ya dibujado para cambiarle el color, el grosor («Aspecto») o "
            "escribir un comentario.",
        ),
        "mano alzada lápiz boli bolígrafo pintar",
    ),
    "shapes": (
        (
            "En la flecha del botón elige la forma: flecha, línea, recuadro, óvalo, "
            "triángulo, rombo, llave, línea de varios tramos, polígono, nube…",
            "Arrastra en la página para dibujarla.",
            "La línea de varios tramos y el polígono se dibujan con un clic en cada esquina y "
            "doble clic en la última. La nube, igual o arrastrando para rodear una zona.",
        ),
        (
            "Con Mayús, las líneas salen rectas, los recuadros cuadrados y los óvalos redondos.",
            "En el menú están «Relleno claro» y «Línea discontinua».",
            "Haz clic en una forma ya puesta y pulsa «Aspecto» para cambiarle el grosor, el "
            "relleno o la línea. «Hacer así los siguientes» deja la herramienta igual que ella.",
            "La forma recién hecha queda elegida: puedes ajustarla con sus tiradores "
            "sin soltar la herramienta.",
            "En las formas de varias esquinas, arrastra una esquina para moverla, o el punto "
            "redondo del medio de un lado para sacar otra. El botón derecho añade y quita puntos.",
            "Mientras la dibujas, «Deshacer» quita la última esquina, y puedes moverte por la "
            "página y acercarte entre un clic y otro.",
        ),
        "nube polígono varios tramos quebrada plano revisión esquema flecha recuadro círculo llave",
    ),
    "measure": (
        (
            "Está en la flecha del botón «Formas» y en «Más». Se abre un panel con «Distancia», "
            "«Perímetro» y «Superficie»: elige una.",
            "Haz clic en cada esquina del plano. La distancia acaba en el segundo clic; las "
            "otras, con doble clic en la última esquina.",
            "La primera vez te pide la escala: escríbela como la pone el plano (1:50) o pulsa "
            "«Medir algo que sé cuánto mide…», mide una pared o una cota y di lo que mide.",
            "Cada medida queda en la página con su número, y en el panel con lo que suman todas.",
        ),
        (
            "El puntero se pega solo a las esquinas y a las líneas del plano. Con Ctrl va libre, "
            "y se apaga del todo en «Ajustarse a las líneas del plano». Con Mayús sale recto.",
            "Si el plano se imprimió o se escaneó a otro tamaño, la escala que pone ya no vale: "
            "mide algo conocido.",
            "Haz clic en el número de una medida para elegirla: arrastra sus esquinas y se vuelve "
            "a medir sola. Con doble clic le pones nombre, como «Salón».",
            "Al cambiar la escala con «Escala…», las medidas ya puestas cambian con ella, y se "
            "puede poner la misma en todas las páginas.",
            "En el panel, elige varias para ver lo que suman esas. «Copiar la lista» la deja "
            "preparada para pegarla en Excel.",
            "Las medidas y la escala se guardan en el PDF como las de otros programas de planos.",
        ),
        "escala metros cuadrados plano obra reforma habitación pared cota terreno arquitecto área",
    ),
    "eraser": (
        ("Pulsa «Borrador» y toca lo que quieras quitar, o pasa por encima de varias cosas.",),
        (
            "Quita entero lo que toca (un trazo, una forma, un subrayado, una nota).",
            "Deshacer lo devuelve.",
            "En un recuadro o un óvalo hay que tocar el borde.",
        ),
        "goma quitar",
    ),
    "hide_annotations": (
        (
            "Pulsa «Ocultar anotaciones» para ver el documento limpio.",
            "Mientras están ocultas, el mismo sitio dice «Mostrar anotaciones»: púlsalo y vuelven.",
        ),
        (
            "No se borra nada: siguen ahí y se guardan igual.",
            "Al imprimir, la casilla «Con las anotaciones» decide si salen.",
            "Para pasar a alguien el documento sin tus anotaciones, usa «Copia sin "
            "anotaciones»: ocultarlas no las quita del archivo.",
        ),
        "limpio esconder mostrar",
    ),
    "bookmark": (
        (
            "Pulsa «Marcador» y se guarda el sitio que estás leyendo, con el nombre del "
            "primer título que se ve.",
            "Salen en el «Índice», dentro de «Mis marcadores»: un clic te devuelve allí.",
        ),
        (
            "Con el botón derecho sobre un marcador le cambias el nombre o lo quitas.",
            "Se guardan en el PDF como marcadores normales: Adobe y Edge también los ven.",
        ),
        "favorito señal marcar página",
    ),
    "go_to_article": (
        (
            "Pulsa «Ir a apartado» y escribe su número, por ejemplo «3.2», «capítulo II», "
            "«anexo 1» o «art. 14».",
        ),
        (
            "También funciona en la casilla de la página, abajo.",
            "Si lo escribes otra vez, te lleva al siguiente con ese número.",
            "Necesita el texto del documento: en un escaneado, primero «Reconocer texto».",
        ),
        "artículo apartado sección capítulo ley boe tema",
    ),
    "ocr": (
        (
            "Si el documento está escaneado, arriba sale una franja con «Reconocer texto». "
            "Púlsala (o el botón del modo Anotar).",
            "Se hace en segundo plano: puedes seguir leyendo. «Cancelar» lo para y "
            "conserva las páginas ya leídas.",
            "Después ya puedes buscar, subrayar y copiar. Guarda para que el texto quede "
            "en el PDF.",
        ),
        (
            "La página se sigue viendo igual: el texto va invisible encima.",
            "Lee español, inglés, catalán, euskera y gallego: cada página en su idioma.",
            "Todo se hace en tu ordenador.",
        ),
        "ocr escaneado escanear foto imagen sin texto",
    ),
    "ocr_again": (
        (
            "En la flecha de «Reconocer texto», elige «Volver a reconocer texto».",
            "Elige qué páginas: todas las escaneadas, la que lees o las que escribas.",
        ),
        ("Úsalo cuando un PDF escaneado trae un texto malo y la búsqueda no encuentra nada.",),
        "ocr malo repetir",
    ),
    "annotations": (
        (
            "Pulsa «Anotaciones»: el panel de la izquierda lista todo lo que has marcado "
            "y escrito, en orden de lectura.",
            "Arriba eliges un color o un tipo (subrayados, notas, dibujos).",
            "Un clic te lleva a su sitio.",
        ),
        (),
        "lista subrayados notas filtrar color",
    ),
    "review": (
        (
            "Pulsa «Modo repaso»: todo lo resaltado y subrayado queda tapado.",
            "Intenta recordarlo y haz clic en un trozo para destaparlo; otro clic lo "
            "vuelve a tapar.",
            "Esc o el mismo botón terminan el repaso.",
        ),
        ("No cambia nada del documento.",),
        "repasar estudiar memorizar tapar",
    ),
    "beside": (
        (
            "Pulsa «Ver dos documentos»: con dos documentos abiertos, el otro se pone a la "
            "derecha; con más, te pregunta cuál.",
            "La raya del medio se puede mover.",
            "Mientras lo ves, el mismo sitio dice «Dejar de ver dos documentos».",
        ),
        (
            "También está en Menú → Ver, en Anotar → «Más» y con el botón derecho sobre una "
            "pestaña («Ver al lado»).",
            "La X de la barra del de la derecha deja de verlo al lado sin cerrarlo.",
        ),
        "dos documentos a la vez tema y ley comparar",
    ),
    "add_image": (
        (
            "Pulsa «Poner imagen» y elige la foto o el dibujo (o varios).",
            "La imagen sale en la página que ves: arrástrala a su sitio y tira de una esquina "
            "para cambiar el tamaño. «Girar» le da un cuarto de vuelta.",
            "Guarda el documento.",
        ),
        (
            "También puedes pegar una captura de pantalla o una foto copiada (botón derecho → "
            "«Pegar aquí»), o arrastrar el archivo hasta la página.",
            "Para abrir una foto como documento en lugar de ponerla, usa «Abrir» o suéltala "
            "fuera de la página, sobre los botones.",
            "Para mover o quitar una imagen que el PDF ya traía, usa «Editar imágenes». Para "
            "poner a menudo el mismo logotipo, guárdalo en «Sellos».",
            "Se ve igual en Adobe y en los navegadores. «Preparar para enviar» puede dejarla "
            "fija, para que nadie la mueva.",
        ),
        "meter colocar girar rotar pantallazo fotografía escudo plano mapa portapapeles",
    ),
    "link": (
        (
            "Selecciona unas palabras, botón derecho → «Enlazar a…».",
            "Elige a dónde llevan: a una web o un correo (escribe la dirección), a otra página "
            "de este documento, o a otro documento.",
            "Con otro documento: elígelo (de los abiertos, de la Carpeta de documentos u otro) "
            "y, si lo sabes, el sitio («3.2», «capítulo II»). Se abre al lado: ajusta el sitio "
            "y pulsa «Enlazar aquí».",
            "Guarda el documento.",
        ),
        (
            "Un clic en el enlace abre la web en el navegador, va a la página, o abre el otro "
            "documento al lado, en ese sitio.",
            "Botón derecho sobre un enlace, también sobre los que ya traía el PDF: abrirlo, "
            "copiar la dirección, cambiarlo o quitarlo.",
            "Si el archivo de otro documento se ha movido, el programa lo busca o te pregunta "
            "dónde está y corrige todos los enlaces a él.",
            "Los enlaces a webs y a páginas funcionan en cualquier lector. Los que van a otro "
            "documento, en Adobe; los navegadores (Edge, Chrome) suelen bloquearlos.",
        ),
        "enlace vínculo otro documento dirección quitar cambiar",
    ),
    "library": (
        (
            "Pulsa «Carpeta de documentos» y elige la carpeta donde los tienes (solo la "
            "primera vez).",
            "Salen todos sus PDF con su progreso: leído, subrayados y repasado.",
            "Doble clic abre un documento.",
        ),
        (
            "«Buscar en todos los documentos» busca a la vez en todos, con las reglas "
            "del buscador.",
            "Sirve para cualquier carpeta: apuntes, contratos, facturas, manuales…",
        ),
        "biblioteca temario temas carpeta progreso buscar en todos",
    ),
    "summary": (
        (
            "Pulsa «Exportar resumen» y elige si lo quieres en PDF o en Word.",
            "Sale todo lo resaltado, subrayado y anotado, ordenado por página.",
        ),
        ("El PDF no cambia. Al terminar se abre el resumen.",),
        "resumen apuntes word docx sacar",
    ),
    "clean_copy": (
        (
            "Abre el documento y pulsa «Anotaciones» → «Copia sin anotaciones» (también "
            "está en el menú Archivo).",
            "La ventana dice lo que tiene: tus subrayados y notas, tus marcadores, los "
            "márgenes y hojas que añadiste y lo que pusieron otros programas.",
            "Elige qué quitar y pulsa «Guardar la copia». Propone el nombre "
            "«nombre (sin anotaciones).pdf», junto al documento.",
        ),
        (
            "Tu documento no cambia: sigues teniendo todo lo tuyo. Manda la copia.",
            "Se quita de verdad: no se puede recuperar de la copia, ni con otro programa.",
            "«Ocultar anotaciones» solo cambia lo que ves: lo que guardas sigue llevándolas. "
            "Para pasar el documento limpio, usa esta función.",
            "Los campos de formulario y lo escrito en ellos, el índice del documento y sus "
            "propios enlaces se quedan siempre. Tus firmas a mano y sellos se quedan, salvo "
            "que marques quitarlos.",
            "Si el documento está firmado con certificado, en la copia esa firma deja de "
            "valer (la copia es otro archivo).",
        ),
        "limpio limpia original compartir pasar mandar enviar temario quitar borrar "
        "eliminar subrayados notas marcas",
    ),
    "margins": (
        (
            "Pulsa «Añadir margen» y elige dónde (derecha, izquierda, los dos lados o "
            "abajo), cuánto y en qué páginas.",
            "En el espacio nuevo puedes escribir y dibujar tus apuntes.",
        ),
        ("El contenido no se mueve. Deshacer lo quita.",),
        "espacio apuntes blanco",
    ),
    "insert_sheet": (
        (
            "Pulsa «Insertar hoja»: se pone una hoja nueva después de la página que lees.",
            "La flecha elige en blanco, de rayas o cuadriculada.",
        ),
        ("Es una página normal: en ella puedes escribir, dibujar y hacer esquemas.",),
        "página en blanco rayas cuadros esquema",
    ),
    # ---- Rellenar y firmar ----
    "fill_form": (
        (
            "Los campos del formulario se ven en azul claro. Haz clic en uno y escribe.",
            "Tab guarda lo escrito y pasa al siguiente; Mayús+Tab, al anterior.",
            "Las casillas se marcan con un clic; los desplegables enseñan sus opciones.",
        ),
        (
            "Con «Mis datos» rellenas tu nombre, DNI, dirección… de una vez.",
            "En facturas y formularios con sumas, los totales se calculan solos.",
            "En una lista donde se pueden elegir varias opciones, cada clic pone o quita una.",
            "La flecha del botón vacía el formulario, guarda aparte sus datos o trae los de "
            "un archivo. También sale con el botón derecho sobre un campo.",
        ),
        "formulario campos casillas instancia solicitud",
    ),
    "clear_form": (
        (
            "En «Rellenar y firmar», en la flecha de «Rellenar campos», elige «Vaciar el "
            "formulario» (también está en Editar → Formulario y con el botón derecho sobre "
            "un campo).",
            "Todos los campos quedan en blanco de una vez. Si te equivocas, Deshacer los recupera.",
        ),
        (
            "Un campo que el propio formulario trae ya puesto, como el país, vuelve a ese valor.",
            "No se tocan los campos que el formulario no deja cambiar ni lo escrito encima con "
            "«Escribir».",
            "Para no perder los datos, usa antes «Guardar los datos».",
        ),
        "vaciar limpiar borrar formulario campos blanco empezar otra vez",
    ),
    "export_form": (
        (
            "En la flecha de «Rellenar campos», elige «Guardar los datos».",
            "Elige el tipo de archivo y dónde guardarlo. El documento no cambia.",
        ),
        (
            "«Libro de Excel» es lo más cómodo: una fila con los nombres de los campos y otra "
            "con lo que hay en cada uno. Los ceros de delante de un código postal no se "
            "pierden, como pasa al abrir un CSV en Excel.",
            "FDF y XFDF son los archivos de Acrobat para esto: elígelos si te los pide otro "
            "programa o una oficina.",
            "La misma tabla, con una fila más por cada persona, sirve para «Rellenar en serie».",
            "Los campos de contraseña no se guardan nunca en el archivo.",
        ),
        "sacar exportar datos formulario excel csv fdf xfdf tabla copiar",
    ),
    "import_form": (
        (
            "Abre el formulario. En la flecha de «Rellenar campos», elige «Traer datos».",
            "Elige el archivo: una tabla de Excel o CSV, un FDF o XFDF, u otro PDF con el "
            "mismo formulario relleno.",
            "Los campos que se llaman igual se rellenan de una vez; Deshacer lo quita. Si algún "
            "dato no se puede poner, te dice cuál y por qué.",
        ),
        (
            "Sirve para pasar tus datos de un impreso a su versión nueva, o para volver a "
            "empezar desde una copia.",
            "En una tabla, los nombres van en la primera fila (o en la primera columna) y no "
            "importan las mayúsculas ni las tildes. Una celda vacía no borra lo que haya.",
            "Si la tabla tiene varias filas, te pregunta cuál. Para un PDF por cada fila está "
            "«Rellenar en serie».",
            "Un archivo FDF o XFDF también se puede arrastrar sobre el formulario abierto.",
        ),
        "meter importar cargar datos formulario excel csv fdf xfdf rellenar otro pdf",
    ),
    "create_form": (
        (
            "Abre el PDF que quieres convertir en formulario (también uno escaneado) y "
            "pulsa «Crear formulario». Arriba sale su barra.",
            "Si el documento no tiene campos, el programa busca solo sus huecos (líneas "
            "para escribir, recuadros, tablas y casillas) y pone un campo en cada uno, con "
            "el nombre de lo que pone al lado («Nombre:», «DNI:»). Revísalos: quita los que "
            "sobren con Supr.",
            "Para poner otro, elige en la barra qué es (Texto, Casilla, Opción, "
            "Desplegable, Lista, Fecha o Firma) y haz clic donde va, o arrastra un "
            "recuadro del tamaño que quieras.",
            "Con «Seleccionar», haz clic en un campo para moverlo, tira de una esquina para "
            "cambiar su tamaño, o pulsa Intro (o doble clic) para cambiar su nombre, sus "
            "opciones, si es obligatorio y demás.",
            "Pulsa «Terminar» y guarda: cualquiera puede rellenarlo en Adobe Reader, Edge, "
            "el navegador o este programa.",
        ),
        (
            "Las opciones que pones seguidas forman un grupo: quien rellena solo puede "
            "marcar una (Sí o No, Hombre o Mujer…).",
            "«Probar» deja de crear y te deja rellenarlo para ver cómo queda; vuelve con "
            "«Crear formulario».",
            "Ctrl+D duplica el campo elegido; las flechas lo mueven (con Mayús, más); Tab "
            "pasa de un campo a otro.",
            "En un escaneado, reconocer antes el texto («Reconocer texto») hace que cada "
            "campo tome el nombre que pone al lado.",
            "Para un DNI, un código postal o una cuenta, marca «Una casilla para cada letra» "
            "en los datos del campo y di cuántas son.",
            "Una fecha se escribe y se ve como elijas (31/03/2026…), y la firma deja un "
            "hueco donde firmar con certificado.",
            "En Ajustes → Formularios eliges si busca los huecos solo, si los campos llevan "
            "borde, el tamaño de la letra y cómo se escriben las fechas.",
            "En un documento firmado con certificado, añadir campos quita la validez de las "
            "firmas (el programa avisa al guardar).",
        ),
        "crear formulario campos poner añadir diseñar plantilla rellenable casilla opción "
        "desplegable lista fecha firma huecos detectar escaneado",
    ),
    "type_text": (
        (
            "Pulsa «Escribir» y haz clic donde quieras poner el texto: se escribe en la "
            "propia página.",
            "Ctrl+Intro o un clic fuera lo dejan puesto. Después se puede mover.",
        ),
        ("Sirve en cualquier PDF, también escaneado o sin campos.",),
        "escribir encima texto sin campos",
    ),
    "my_data": (
        (
            "Pulsa «Mis datos». La primera vez te pide tus datos (nombre, DNI, "
            "dirección, teléfono, correo, IBAN…).",
            "Después, «Rellenar el formulario con mis datos» pone cada dato en su campo.",
            "En un PDF sin campos, elige un dato y haz clic donde va.",
            "¿Papeles de una empresa? En «Editar mis datos» pulsa «Añadir empresa» y "
            "escribe la razón social, el CIF, el domicilio fiscal, el IBAN y el "
            "representante. Puedes tener varias: la tuya y otra que gestiones.",
            "Con varios perfiles, «Mis datos» ofrece rellenar con cada uno: eliges "
            "con cuáles se rellena el formulario.",
        ),
        (
            "Tus datos se guardan solo en este ordenador; nunca se envían.",
            "Los campos que ya tienen algo no se tocan.",
            "Con un perfil de empresa, «Razón social», «CIF» o «NIF de la entidad» "
            "reciben los de la empresa, y «Nombre del representante» o «DNI del "
            "representante», los de quien la representa (al principio, tú).",
            "Si un DNI, un CIF o un IBAN no cuadra (una cifra mal escrita), te avisa "
            "al escribirlo. Se guarda igual.",
        ),
        "dni nie dirección teléfono correo nombre empresa cif nif razón social iban "
        "cuenta domicilio fiscal representante perfil",
    ),
    "my_data_edit": (
        (
            "Pulsa «Editar mis datos» para cambiar los datos guardados.",
            "A la izquierda están tus perfiles: «Yo» y los que añadas con «Añadir "
            "persona» o «Añadir empresa». «Quitar perfil» borra el elegido.",
        ),
        ("«Yo» siempre está: es el nombre que se propone al hacer tu firma.",),
        "perfil empresa añadir quitar",
    ),
    "stamps": (
        (
            "Pulsa «Sellos» y elige uno: ✓, ✗, ●, la fecha de hoy, «Recibido», PAGADO, COPIA… "
            "o uno tuyo. Lo ves debajo del ratón antes de ponerlo.",
            "Haz clic donde va. Sigue en la mano para poner más, hasta que pulses Esc.",
        ),
        (
            "«Nuevo sello…» guarda un sello con tus palabras, en rojo, azul, verde o negro, y "
            "con la fecha debajo si quieres. «Tamaño» elige lo grande que sale.",
            "Pulsa «Sellos» otra vez para cambiar de sello sin soltar el que llevas.",
            "«Nuevo sello con imagen…» guarda el sello de tinta o el logotipo de tu empresa.",
        ),
        "marca casilla visto bueno cruz fecha pagado copia aprobado borrador urgente anulado",
    ),
    "company_stamp": (
        (
            "Haz una foto o escanea el sello de tinta de tu empresa sobre un papel blanco "
            "(o usa su logotipo).",
            "Pulsa «Sellos» → «Nuevo sello con imagen (sello de empresa, logotipo)…» y "
            "elige la imagen.",
            "El papel blanco se quita solo. Ponle un nombre y pulsa «Guardar».",
            "Desde entonces sale en el menú «Sellos», con su dibujo: elígelo y haz clic donde va.",
        ),
        (
            "Se mueve y se cambia de tamaño como tu firma. «Tamaño» elige lo grande que sale.",
            "Si tu logotipo tiene un fondo de color que es parte de él, quita la marca "
            "de «Quitar el fondo blanco».",
            "Puedes guardar varios (uno por empresa). «Quitar un sello» borra el que ya no uses.",
            "El sello solo se guarda en este ordenador, nunca se envía.",
        ),
        "tampón cuño logo membrete",
    ),
    "received": (
        (
            "Pulsa «Sellos» → «Recibido».",
            "Haz clic donde va: pone RECIBIDO con la fecha, la hora y el número de entrada.",
            "Cada «Recibido» que pones lleva el número siguiente (2026/0001, 2026/0002…).",
        ),
        (
            "«Sello «Recibido»: número de entrada…» elige si lleva número y hora, el "
            "siguiente número y un nombre encima, como el de tu empresa.",
            "Si ya llevas un registro en papel, escribe ahí el número por el que vas.",
            "Los números empiezan otra vez en el 1 cada año, salvo que quites esa marca.",
            "Si pones uno sin querer, «Deshacer» lo quita, pero ese número ya se ha usado: "
            "cámbialo en «Siguiente número» si quieres aprovecharlo.",
        ),
        "registro entrada acuse cuño",
    ),
    "sign_drawn": (
        (
            "Pulsa «Firmar» → «Poner mi firma» y haz clic donde va.",
            "La primera vez te pide crear tu firma.",
            "Se mueve y se cambia de tamaño como cualquier dibujo.",
        ),
        (
            "Debajo se pone la fecha de hoy, que se mueve con la firma (se puede quitar en el "
            "menú de Firmar).",
            "Al guardar, propone el nombre con «-firmado» para no pisar el original.",
            "Para una firma con validez legal, usa «Firmar con certificado».",
        ),
        "firma manuscrita contrato",
    ),
    "initials_everywhere": (
        (
            "Pulsa «Firmar» → «Poner mis iniciales en todas las páginas».",
            "Haz clic donde van: se ponen en el mismo sitio de todas las hojas.",
        ),
        ("Deshacer las quita de todas de una vez.",),
        "rubricar rúbrica",
    ),
    "my_signature": (
        (
            "Crea tu firma de una de tres formas: dibujándola, escribiendo tu nombre "
            "con letra manuscrita o desde una foto de tu firma en papel.",
            "Haz lo mismo con las iniciales.",
        ),
        (
            "De la foto se quita el papel y queda solo la tinta.",
            "Se guarda solo en este ordenador.",
        ),
        "crear firma foto imagen iniciales",
    ),
    "sign_certificate": (
        (
            "Si el documento trae un hueco que dice «Firmar aquí», haz clic en él. Si no, "
            "pulsa «Firmar con certificado» y haz clic donde quieres el recuadro de la firma.",
            "Elige tu certificado (FNMT, DNIe…) o «Usar un archivo .p12 o .pfx…».",
            QT_TRANSLATE_NOOP("Help", "Pon el PIN o la contraseña cuando el Mac te lo pida.")
            if sys.platform == "darwin"
            else QT_TRANSLATE_NOOP(
                "Help", "Pon el PIN de la tarjeta o la contraseña de tu archivo de certificado."
            )
            if ON_LINUX
            else QT_TRANSLATE_NOOP("Help", "Pon el PIN o la contraseña cuando Windows te lo pida."),
        ),
        (
            "Se guarda una copia «-firmado» y se abre en una pestaña nueva.",
            QT_TRANSLATE_NOOP(
                "Help",
                "En Linux, el DNIe y otras tarjetas se leen con OpenSC (el paquete «opensc»): "
                "mete la tarjeta y pulsa «Actualizar» en la ventana del certificado. Si tu "
                "certificado está en Firefox o en Chrome, expórtalo desde allí como copia de "
                "seguridad (.p12).",
            )
            if ON_LINUX
            else QT_TRANSLATE_NOOP(
                "Help",
                "Con DNIe en un Mac: instala OpenSC (de opensc-project.org) la primera vez; "
                "después mete la tarjeta en el lector y pulsa «Actualizar» en la ventana del "
                "certificado. El PIN lo pide el Mac.",
            )
            if sys.platform == "darwin"
            else QT_TRANSLATE_NOOP(
                "Help",
                "Con DNIe: mete la tarjeta en el lector y pulsa «Actualizar» en la ventana "
                "del certificado.",
            ),
            *(
                (
                    QT_TRANSLATE_NOOP(
                        "Help",
                        "En un Mac, abre tu archivo .p12 o .pfx con doble clic para guardar "
                        "el certificado en el Llavero.",
                    ),
                )
                if sys.platform == "darwin"
                else ()
            ),
            "Ajustes → Firma: firma visible o invisible y sello de tiempo.",
            "El PIN y la contraseña nunca se guardan.",
        ),
        "firma digital electrónica fnmt dnie certificado validez legal pades autofirma",
    ),
    "sign_close": (
        (
            "Pulsa la flecha de «Firmar con certificado» y elige «Firmar y cerrar» (también "
            "en el menú Archivo).",
            "Haz clic donde quieres la firma y elige tu certificado, como siempre. La casilla "
            "«Cerrar el documento a cambios con esta firma» ya sale marcada.",
        ),
        (
            "Con cualquier firma se nota si alguien cambia el documento. Al cerrarlo, además, "
            "queda dicho que no se permite ningún cambio: Papiro y los demás programas que "
            "comprueban firmas darán la tuya por no válida si alguien lo rellena, lo anota o "
            "lo firma después.",
            "Ciérralo solo si no tiene que firmarlo nadie más.",
            "Si lo firman varias personas, lo cierra la última: las firmas de antes siguen "
            "valiendo.",
            "Cerrar no es poner una contraseña: el documento se sigue abriendo, imprimiendo y "
            "copiando igual.",
            "El original sin cerrar no se toca si guardas el firmado como copia.",
        ),
        "cerrar bloquear certificar lacre definitivo última firma sin cambios docmdp",
    ),
    "sign_many": (
        (
            "Pulsa «Firmar varios documentos» y añade los documentos.",
            "Elige dónde va la firma (o invisible) y el certificado, una sola vez.",
        ),
        (
            "Cada uno se guarda como «nombre-firmado.pdf»; los originales no se tocan.",
            "Con «Cerrar los documentos a cambios con esta firma», ya no se permite cambiarlos "
            "ni que los firme nadie más.",
            QT_TRANSLATE_NOOP(
                "Help", "El Mac pide permiso la primera vez; con «Permitir siempre», ya no."
            )
            if sys.platform == "darwin"
            else QT_TRANSLATE_NOOP(
                "Help",
                "El PIN de la tarjeta o la contraseña del archivo de certificado se pide una "
                "sola vez.",
            )
            if ON_LINUX
            else QT_TRANSLATE_NOOP(
                "Help", "Según el certificado, Windows pide el PIN una vez o en cada firma."
            ),
        ),
        "lote muchos a la vez",
    ),
    "check_signatures": (
        (
            "Pulsa «Comprobar firmas»: sale cada firma del documento, quién firmó, cuándo "
            "y si es válida.",
        ),
        (
            "Se comprueba sin internet. Para la comprobación oficial, usa VALIDe.",
            "Al abrir un PDF firmado, la barra de abajo lo dice.",
            "Si una firma cierra el documento, también se dice.",
        ),
        "validar verificar firma válida",
    ),
    # ---- Organizar ----
    "pages": (
        (
            "Pulsa «Ordenar páginas»: se abren las miniaturas, en varias columnas.",
            "Arrastra una página (o varias, con Ctrl o Mayús) a otro sitio: una raya dice "
            "dónde van a quedar.",
            "Con el botón derecho: girar, mover al principio o al final, eliminar, "
            "extraer, insertar.",
        ),
        (
            "Alt + las flechas mueven las páginas elegidas desde el teclado.",
            "Suelta un PDF, una foto o un Word entre dos miniaturas y sus páginas se insertan ahí.",
        ),
        "reordenar mover orden",
    ),
    "rotate": (
        (
            "Pulsa «Rotar»: gira las páginas elegidas en las miniaturas, o la que lees.",
            "La flecha ofrece otras direcciones y «todas las páginas».",
            "«Girar otras páginas» gira un tramo, o solo las pares o las impares: va bien para "
            "un montón escaneado por las dos caras.",
        ),
        ("Este giro sí cambia el archivo al guardar (al contrario que «Girar vista»).",),
        "girar dar la vuelta",
    ),
    "crop_pages": (
        (
            "Pulsa «Recortar páginas».",
            "Elige «Los márgenes blancos» para que quede solo lo impreso, con 6 mm de "
            "papel alrededor (cámbialo en «Dejar alrededor»; 0 lo deja pegado al texto).",
            "O marca en la página de la derecha la parte que queda: arrastra para dibujarla, y "
            "luego sus lados o la parte entera. También puedes escribir los milímetros. Con las "
            "flechas ves cómo queda en las demás páginas.",
            "Elige las páginas: la que lees, todas o unas concretas; y, en un libro escaneado, "
            "solo las pares o las impares.",
        ),
        (
            "Las páginas se ven más grandes en pantalla y en la tableta, y se imprimen "
            "recortadas. Se ve igual en Adobe, Edge y los demás lectores.",
            "Lo recortado solo se esconde: sigue dentro del archivo. Para borrar datos "
            "de verdad, usa «Tapar datos».",
            "«Nada: ver la página entera otra vez» quita el recorte, también uno hecho "
            "con otro programa. Deshacer lo deja como estaba.",
        ),
        "márgenes bordes cortar",
    ),
    "remove_blank_pages": (
        (
            "Pulsa «Quitar páginas en blanco»: el programa mira todas las páginas y "
            "dice cuáles están en blanco.",
            "Pulsa «Sí» para quitarlas.",
        ),
        (
            "Una hoja con un poco de polvo o el grano del papel cuenta como en blanco; "
            "una con texto, campos o notas, nunca.",
            "Deshacer las devuelve.",
        ),
        "vacías escaneo",
    ),
    "split_pages": (
        (
            "Pulsa «Partir páginas dobles» (en Organizar, en la flecha de «Ordenar páginas»).",
            "Elige si se parten todas las hojas que son más anchas que altas, solo la que "
            "estás viendo o las que escribas.",
            "Pulsa «Partir»: de cada hoja salen dos páginas, en orden.",
        ),
        (
            "Se corta por el pliegue del libro, que se busca en cada hoja; si no lo tiene, por "
            "el hueco entre los dos textos.",
            "Una portada escaneada sola, que es más alta que ancha, se queda como está.",
            "Si las hojas salen tumbadas, gíralas antes con «Rotar».",
            "Pártelas antes de «Reconocer texto»: lee mejor cada página por separado.",
        ),
        "libro escaneado abierto hoja mitad pliegue dividir",
    ),
    "interleave_pages": (
        (
            "Con un escáner que solo lee una cara: escanea todas las caras de delante, "
            "da la vuelta al montón y escanea las de detrás, en el mismo documento.",
            "Elige «Intercalar caras escaneadas» y pulsa «Ordenar»: quedan delante, "
            "detrás, delante, detrás…",
        ),
        (
            "Si al escanear las de detrás no diste la vuelta al montón, quita la casilla "
            "«Las de detrás van de la última a la primera».",
            "«Dar la vuelta al orden» pone la última página primero.",
            "Deshacer las deja como estaban.",
        ),
        "anverso reverso escáner",
    ),
    "duplicate_pages": (
        (
            "Elige las páginas en las miniaturas (o lee la que quieras) y pulsa "
            "«Duplicar páginas»: la copia queda justo detrás.",
        ),
        (
            "La copia lleva también tus notas y subrayados.",
            "En las miniaturas también está con el clic derecho. Deshacer quita la copia.",
        ),
        "copia repetir",
    ),
    "copy_pages": (
        (
            "Elige las páginas en las miniaturas y pulsa «Copiar páginas» (o Ctrl+C "
            "en las miniaturas).",
            "Ve a la pestaña del otro documento, elige dónde y pulsa «Pegar páginas» "
            "(o Ctrl+V en las miniaturas): quedan detrás de la página elegida.",
        ),
        (
            "Las páginas se copian con sus notas y subrayados, tal como están ahora, "
            "aunque no hayas guardado.",
            "Puedes pegarlas varias veces. Deshacer las quita del documento donde las pegaste.",
        ),
        "pasar mover otro documento pestaña",
    ),
    "paste_pages": (
        (
            "Primero copia páginas con «Copiar páginas», en este documento o en otro.",
            "Elige la página detrás de la que van y pulsa «Pegar páginas».",
        ),
        ("Deshacer (Ctrl+Z) las quita.",),
        "pegar traer",
    ),
    "replace_pages": (
        (
            "Elige el PDF con las páginas nuevas.",
            "Di qué páginas de tu documento se quitan y cuáles del otro se ponen en "
            "su lugar, y pulsa «Sustituir».",
        ),
        (
            "Sirve, por ejemplo, para cambiar la última hoja por la misma firmada a "
            "mano y escaneada, o un anexo por su versión nueva.",
            "Puedes poner más o menos páginas de las que quitas.",
            "Deshacer devuelve las páginas de antes, con sus notas y subrayados.",
        ),
        "reemplazar cambiar",
    ),
    "resize_pages": (
        (
            "Elige el papel (A4, A3, A5, Carta, Legal u «Otro tamaño…», en centímetros) y qué "
            "páginas cambian, y pulsa «Cambiar».",
        ),
        (
            "Cada página se hace más grande o más pequeña sin deformarse y se centra en "
            "el papel; las tumbadas siguen tumbadas.",
            "Tus notas, enlaces y campos se quedan sobre el mismo texto, y el texto se "
            "sigue pudiendo buscar y copiar.",
            "Sirve, por ejemplo, para dejar en A4 un documento que mezcla A3 y Carta "
            "antes de enviarlo o imprimirlo. Deshacer lo deja como estaba.",
        ),
        "a4 papel escalar",
    ),
    "delete_pages": (
        (
            "Pulsa «Eliminar páginas» y elige cuáles: las elegidas en las miniaturas, la que "
            "lees o las que escribas («3, 8-10»).",
        ),
        ("El archivo no cambia hasta que guardes. Deshacer las recupera.",),
        "borrar quitar páginas",
    ),
    "insert_pages": (
        (
            "Pulsa «Insertar páginas» y elige PDF, fotos, Word… (varios a la vez).",
            "Elige dónde van: después de la página que lees, al principio, al final o "
            "tras la página que digas.",
            "De un PDF puedes insertar solo algunas páginas: «Solo estas».",
        ),
        (
            "Cada imagen es una hoja A4 con la foto entera.",
            "También puedes arrastrar los archivos hasta las miniaturas.",
        ),
        "añadir meter páginas imagen foto",
    ),
    "merge": (
        (
            "Pulsa «Unir» y añade los documentos, o arrástralos a la lista; ordénalos subiendo, "
            "bajando o arrastrando.",
            "Valen PDF, fotos, Word, Excel, PowerPoint, texto y todo lo que abre el programa: "
            "lo que no es PDF se convierte solo.",
            "Se crea un PDF nuevo, que se abre. Los originales no se tocan.",
        ),
        (
            "«Por nombre» ordena la lista: «Tema 2» va antes que «Tema 10».",
            "Para que de un documento entren solo algunas páginas, elígelo en la lista y "
            "escribe cuáles en «Páginas del elegido».",
            "Cada documento queda como un apartado del índice, y los enlaces siguen funcionando.",
            "Si alguno tenía contraseña, el nuevo se abre sin ella: te lo dice y puedes ponérsela.",
            "Las páginas conservan su numeración (i, ii, iii…), y el nuevo, lo que el autor de "
            "alguno no deje hacer (imprimir, copiar o cambiar).",
            "Para enderezar fotos de papeles, usa antes «De foto a PDF».",
        ),
        "juntar combinar varios en uno fotos imágenes word",
    ),
    "new_document": (
        (
            "Pulsa «Nuevo PDF en blanco» y elige la hoja: lisa, de rayas o cuadriculada.",
            "Escribe, dibuja o pon imágenes con las herramientas de Anotar.",
            "Al guardar, eliges el nombre y la carpeta.",
        ),
        (
            "Para más hojas: Anotar → Más → «Insertar hoja».",
            "Para textos largos es más cómodo un programa de escribir: guárdalo desde allí en "
            "PDF o abre aquí el Word.",
        ),
        "nuevo crear blanco vacío hoja cuaderno",
    ),
    "split": (
        (
            "Pulsa «Dividir» y elige cómo: cada cierto número de páginas, por páginas "
            "(«1-3, 4-10, 11-»), por tamaño o por los apartados del índice.",
            "Por tamaño: escribe los megas que admite el correo o la web. En cada parte van "
            "todas las páginas que caben, sin pasarse.",
        ),
        (
            "Se crean archivos nuevos; nunca pisa uno que ya exista.",
            "Si el documento tiene contraseña, las partes la llevan también; quita la casilla "
            "si no la quieres.",
            "Las partes conservan la numeración de las páginas (i, ii, iii…) y lo que el autor "
            "no deje hacer (imprimir, copiar o cambiar).",
            "Si una sola página ya pasa del tamaño, va aparte y te lo dice. Prueba antes con "
            "«Comprimir».",
        ),
        "separar partir trocear tamaño megas MB grande pesa correo adjunto límite",
    ),
    "extract_pages": (
        (
            "Pulsa «Extraer páginas» y elige cuáles: las elegidas en las miniaturas, la que "
            "lees, todas o las que escribas, en el orden que quieras («5, 1-3»).",
            "Se crea un documento nuevo con ellas, que se abre; o uno por página, si marcas "
            "«Cada página en su propio documento».",
        ),
        (
            "Con «Quitarlas después de este documento» pasan de uno a otro. Deshacer las recupera.",
            "También con el botón derecho sobre las miniaturas → «Extraer a un documento nuevo…».",
        ),
        "sacar copiar páginas",
    ),
    "photo_to_pdf": (
        (
            "Pulsa «De foto a PDF» y elige una o varias fotos de documentos (del móvil, "
            "por ejemplo).",
            "El programa encuentra la hoja: si hace falta, arrastra sus esquinas.",
            "Elige el aspecto (Documento, Gris, Blanco y negro o Foto sin retocar) y se "
            "crea un PDF, una página por foto.",
        ),
        (
            "Queda recto y sin sombras, como un escaneado.",
            "Después puedes «Reconocer texto» para buscar y subrayar en él.",
        ),
        "escanear escáner móvil foto imagen convertir",
    ),
    "scan": _SCAN_ON_A_MAC
    if sys.platform == "darwin"
    else _SCAN_ON_LINUX
    if ON_LINUX
    else _SCAN_ON_WINDOWS,
    "export": (
        (
            "Pulsa «Exportar» y elige: las páginas como imagen (PNG o JPG), el texto "
            "en un archivo .txt, un documento de Word o una presentación de PowerPoint para "
            "editarlos, o sus tablas en Excel.",
            "Elige qué páginas: la que lees, las elegidas, todas o las que escribas.",
        ),
        ("Las imágenes pueden salir con o sin tus anotaciones.",),
        "imagen png jpg txt texto convertir word",
    ),
    "to_word": (
        (
            "Abre el PDF y elige «Pasar a Word» (en Organizar, en «Convertir»).",
            "Elige qué páginas: la que lees, las elegidas, todas o las que escribas.",
            "Pulsa «Exportar» y elige dónde guardarlo. El documento se abre en Word "
            "(o en el programa que abra los .docx) para editarlo.",
        ),
        (
            "Salen los párrafos enteros, con su letra, negritas, colores y sangrías; "
            "los títulos como títulos de Word (se ven en el panel de navegación), las "
            "tablas como tablas, las dos columnas como columnas, las imágenes, los "
            "enlaces y el encabezado y el pie con el número de página.",
            "Las viñetas y los números salen como listas de Word: al añadir una línea se "
            "numera sola. Un aviso en un recuadro de color o la columna de color de un "
            "currículum salen como una tabla sin líneas, con su texto para editar.",
            "Sin marcar «Cada página del PDF empieza una página de Word», el texto sigue "
            "de una página a otra y Word lo reparte al editarlo. Márcalo si quieres las "
            "mismas páginas que en el PDF.",
            "Tus subrayados y los textos que escribiste en la página pueden ir o no.",
            "Las páginas escaneadas van como imagen: reconoce antes el texto para poder editarlas.",
            "El PDF no cambia, y nada sale del ordenador.",
        ),
        "word docx convertir editar editable office documento cambiar texto libreoffice",
    ),
    "to_powerpoint": (
        (
            "Abre el PDF y elige «Pasar a PowerPoint» (en Organizar, en «Convertir»).",
            "Elige qué páginas y pulsa «Exportar». La presentación se abre en PowerPoint (o en el "
            "programa que abra los .pptx) para editarla.",
        ),
        (
            "Cada página es una diapositiva de su mismo tamaño. Los textos salen en cuadros que "
            "se pueden escribir, con su letra, colores, listas y enlaces; las imágenes, las "
            "tablas, las líneas y los recuadros salen sueltos, para moverlos o cambiarlos.",
            "Una página con muchísimos dibujos o con colores degradados lleva todo eso junto en "
            "una imagen de fondo, con los textos encima.",
            "Tus subrayados, textos y dibujos pueden ir o no.",
            "Si te falta en el ordenador la letra del PDF, PowerPoint pone otra parecida y "
            "alguna línea puede cambiar un poco de largo.",
            "Las páginas escaneadas van como imagen: reconoce antes el texto para poder editarlas.",
            "El PDF no cambia, y nada sale del ordenador.",
        ),
        "powerpoint ppt pptx presentación diapositivas convertir editar office impress",
    ),
    "to_excel": (
        (
            "Abre el PDF y elige «Pasar tablas a Excel» (en Organizar, en «Convertir»).",
            "Elige qué páginas y pulsa «Exportar». El libro se abre en Excel (o en el programa "
            "que abra los .xlsx).",
        ),
        (
            "Cada tabla va en una hoja. Una que sigue en la página siguiente sale entera en la "
            "misma, con sus títulos una sola vez.",
            "Los importes, porcentajes y fechas salen como números y fechas de Excel, listos para "
            "sumar y ordenar. Los códigos con ceros delante y los números de cuenta se quedan "
            "como texto, para que no pierdan nada.",
            "Encuentra las tablas con líneas y también las que solo tienen las columnas "
            "alineadas, como muchos extractos del banco. Repasa el resultado: en estas últimas "
            "alguna columna puede salir junta.",
            "En un escaneado, usa antes «Reconocer texto».",
        ),
        "excel xlsx tabla hoja cálculo números extracto banco csv calc",
    ),
    "extract_images": (
        (
            "Para una sola: clic derecho encima de la imagen y «Guardar la imagen…» o «Copiar "
            "la imagen».",
            "Para todas: elige «Sacar las imágenes» (en Organizar, en «Convertir»), las páginas "
            "y la carpeta.",
        ),
        (
            "Salen con la misma calidad que tienen dentro del PDF: las fotos JPG, idénticas; "
            "las demás, en PNG, que no pierde nada.",
            "Una que se repite, como un logotipo, sale una sola vez. Los puntos y rayitas no "
            "salen.",
            "Los dibujos hechos con líneas no son imágenes: para esos, «Exportar» (la página "
            "entera) o «Capturar zona» (un trozo).",
        ),
        "extraer foto fotos jpg png logotipo guardar copiar",
    ),
    "many_files": (
        (
            "Elige «Varios archivos a la vez» (en Archivo, o en Organizar, en «Convertir»).",
            "Di qué hacer: comprimir, reconocer el texto de los escaneados, o pasar a PDF, Word, "
            "PowerPoint, Excel, texto o imágenes.",
            "También puedes numerar las páginas de todos o ponerles una marca de agua: con "
            "«Elegir…» dices qué poner. O quitar las hojas en blanco y los datos ocultos, fijar "
            "lo rellenado, hacer un PDF/A o poner una contraseña.",
            "Pulsa «Añadir una carpeta…» o «Añadir archivos…», o arrástralos a la lista.",
            "Elige si las copias van junto a cada original o todas en una carpeta, y pulsa "
            "«Empezar».",
        ),
        (
            "Los originales no se tocan nunca. Si un nombre ya existe, la copia lleva un «(2)».",
            "Al terminar te dice cuántos ha hecho y enseña uno a uno los que no: con contraseña, "
            "dañados, sin tablas…",
            "Con «Con sus subcarpetas» entra también lo que hay dentro de las carpetas, y las "
            "copias se guardan en las mismas subcarpetas.",
            "Un documento con contraseña se puede hacer si lo tienes abierto en el programa.",
            "Para numerar un expediente, pon los documentos en orden: el segundo sigue donde "
            "acaba el primero. Al terminar te dice qué páginas tiene cada uno.",
            "«Parar» deja lo que ya está hecho.",
            "¿Varias de estas cosas con los mismos archivos? Elige «Varias tareas seguidas».",
        ),
        "lote masivo muchos carpeta entera todos comprimir convertir reconocer ocr word excel "
        "powerpoint imagenes texto numerar expediente marca de agua",
    ),
    "task_list": (
        (
            "Elige «Varias tareas seguidas» (en Archivo, o en Organizar, en «Convertir»).",
            "Escoge una lista ya hecha, o ponle tú los pasos con «Añadir un paso». Cada uno se "
            "coloca donde mejor queda; con «Antes» y «Después», o arrastrándolo, lo cambias.",
            "Debajo de los pasos di cómo se hace cada uno: cuánto comprimir, qué números poner…",
            "Añade los archivos o una carpeta entera, elige dónde se guardan las copias y pulsa "
            "«Empezar».",
            "¿Lo vas a repetir? «Guardar la lista…» la guarda con el nombre que quieras y otro "
            "día la eliges arriba.",
        ),
        (
            "Los originales no se tocan nunca. De cada uno sale una copia con todo hecho, no una "
            "por cada paso.",
            "Pasar a Word, Excel, imágenes… saca otro archivo tal como está el documento en ese "
            "momento. Si no quieres además el PDF, quita «Guardar también el PDF».",
            "Si un paso no se puede hacer con un documento, no se guarda nada de ese a medias; al "
            "final se dice cuál fue y los demás siguen.",
            "La contraseña no se guarda con la lista: se escribe cada vez.",
            "Si en la carpeta hay también Word o fotos, añade el paso «Pasar a PDF lo que no lo "
            "sea».",
        ),
        "lista pasos macro acción automatizar repetir lote carpeta reconocer numerar comprimir "
        "contraseña pdf/a word hojas en blanco datos ocultos",
    ),
    "edit_images": (
        (
            "En Organizar, abre el menú de «Editar texto» y elige «Editar imágenes»: cada imagen "
            "del documento sale con un marco.",
            "Haz clic en una para elegirla. Arrástrala para moverla, o tira de una esquina "
            "para hacerla más grande o más pequeña.",
            "La barra que sale encima la sustituye por otra, la gira, le da la vuelta, la recorta, "
            "la pone delante o detrás de lo demás, la copia, la guarda en un archivo o la borra.",
            "Para recortarla, pulsa «Recortar», arrastra los puntos del marco hasta dejar dentro "
            "lo que quieres que se vea y pulsa Intro (Esc: dejarla como estaba).",
        ),
        (
            "Una imagen recortada no pierde lo que se tapa: pulsa «Recortar» otra vez y estira "
            "el marco. Si no debe verlo nadie, cúbrelo con «Tapar datos» antes de recortar.",
            "Al tirar de una esquina no se deforma; con Mayús, sí. Al arrastrarla con Mayús va "
            "recta. No se sale de la página: se para en el borde.",
            "Las flechas la mueven poco a poco (con Mayús, más) y Supr la quita. Esc o el botón "
            "otra vez dejan la herramienta. El botón derecho ofrece lo mismo que la barra.",
            "La imagen nueva se pone derecha y del mismo tamaño, sin deformarse.",
            "Lo que estaba encima de la imagen sigue encima, y el texto no se toca.",
            "Algunas imágenes forman parte de un dibujo y no se pueden elegir.",
            "Deshacer lo deja como estaba. Si el documento está firmado con certificado, al "
            "guardar la firma deja de valer.",
        ),
        "foto logo mover quitar sustituir girar voltear recortar delante detrás copiar guardar",
    ),
    "edit_shapes": (
        (
            "En Organizar, abre el menú de «Editar texto» y elige «Editar líneas y recuadros».",
            "Haz clic en una línea, un recuadro o un fondo de color del documento.",
            "Arrástralo para moverlo, tira de sus puntos para alargarlo, o usa la barra: color "
            "de la línea, grosor, color de dentro y «Borrar» (o Supr).",
        ),
        (
            "Doble clic elige todo lo que está unido: una tabla entera, por ejemplo. «Todo lo "
            "unido» de la barra hace lo mismo.",
            "Muchas líneas están hechas a trozos. El primer clic elige la línea entera; otro "
            "clic en ella, solo ese trozo.",
            "Para elegir varias cosas, usa Mayús o Ctrl y haz clic en cada una, o arrastra un "
            "recuadro alrededor desde un sitio vacío.",
            "Con Mayús, al arrastrar va recto, y al tirar de una esquina no se deforma. Las "
            "flechas mueven poco a poco (con Mayús, más).",
            "Una línea alargada no engorda, y lo que estaba encima sigue encima. El texto no se "
            "mueve: para eso está «Editar texto».",
            "Las formas que añades tú en Anotar no son de aquí: se cambian con un clic en ellas. "
            "Las líneas de una página escaneada son parte de la foto.",
            "Deshacer lo deja como estaba. Si el documento está firmado con certificado, al "
            "guardar la firma deja de valer.",
        ),
        "raya borde marco tabla cuadrícula fondo color grosor caja vector dibujo",
    ),
    "replace": (
        (
            "Escribe lo que hay que buscar y, debajo, el texto nuevo.",
            "«Reemplazar todo» lo cambia en todo el documento y dice cuántos sitios son.",
            "«Reemplazar» cambia solo el resultado marcado y pasa al siguiente; la flecha "
            "abajo se lo salta.",
        ),
        (
            "Cada párrafo se vuelve a escribir: si el texto nuevo es más largo, las líneas se "
            "acomodan. La letra es la del documento.",
            "Respeta las mayúsculas: «JUAN» pasa a «LUIS» y «Juan», a «Luis». Con "
            "«Coincidencia exacta» solo cambia lo que está escrito igual.",
            "En un escaneado con el texto reconocido, cambia las palabras en la propia foto.",
            "Lo que no se puede cambiar (una foto que se lee mal, una casilla sin sitio) se queda "
            "como estaba, y te dice en qué página está.",
            "Déjalo vacío para quitar el texto. Deshacer (Ctrl+Z) lo devuelve todo de una vez.",
            "Para tapar un dato y que nadie pueda leerlo, usa «Tapar datos».",
        ),
        "buscar sustituir cambiar todos nombre contrato palabra repetida",
    ),
    "edit_text": (
        (
            "Pulsa «Editar texto» (en Organizar, o con el botón derecho): cada párrafo del "
            "documento sale con un marco.",
            "Haz clic en uno y escribe directamente en la página: cambia, añade o borra lo "
            "que quieras.",
            "Pulsa «Hecho» o haz clic fuera. Guarda para que el cambio quede en el archivo.",
        ),
        (
            "Las líneas se rehacen solas, con la misma letra, tamaño y color, y lo que hay "
            "debajo baja o sube para dejar el hueco justo. Si prefieres que no se mueva, "
            "quita la marca de «Mover lo de debajo».",
            "La primera fila de la barra cambia el tipo de letra, el tamaño, la negrita, la "
            "cursiva, el subrayado, el tachado, la separación entre letras y el color: de lo que "
            "tengas seleccionado o, si no hay nada, de todo el párrafo.",
            "Para escribir m² o H₂O, pulsa «x²» (arriba) o «x₂» (abajo), escribe el 2 y púlsalo "
            "otra vez para seguir como antes. Si ya está escrito, selecciona el 2 y pulsa el "
            "botón.",
            "La segunda fila es para el párrafo entero: alinearlo a la izquierda, al centro o a "
            "la derecha, justificarlo, separar o juntar sus líneas, hacer una lista y moverlo "
            "hacia dentro o hacia fuera (sangría).",
            "Listas: el botón de puntos o el de números pone uno delante de cada línea que "
            "separes con Intro. En una lista que ya está, Intro añade otro punto y los números "
            "de debajo se corrigen solos, también al quitar uno.",
            "Para mover un párrafo, arrástralo. Para quitarlo, haz clic en él y pulsa "
            "«Borrar». Con el punto de la derecha lo haces más ancho o más estrecho.",
            "También funciona en las tablas (la fila crece si hace falta), en las listas y "
            "en los textos con fondo de color.",
            "Si tienes unas palabras seleccionadas, se abre su párrafo con ellas elegidas.",
            "Para escribir algo nuevo, doble clic donde no haya nada: también en una casilla "
            "vacía. Sale con la letra del texto de al lado.",
            QT_TRANSLATE_NOOP(
                "Help",
                "Si la letra del documento no tiene alguno de los caracteres, se usa la misma "
                "letra del Mac o la más parecida, y te lo dice.",
            )
            if sys.platform == "darwin"
            else QT_TRANSLATE_NOOP(
                "Help",
                "Si la letra del documento no tiene alguno de los caracteres, se usa la misma "
                "letra instalada en el ordenador o la más parecida, y te lo dice.",
            )
            if ON_LINUX
            else QT_TRANSLATE_NOOP(
                "Help",
                "Si la letra del documento no tiene alguno de los caracteres, se usa la misma "
                "letra de Windows o la más parecida, y te lo dice.",
            ),
            "Cada página se edita por separado: si el texto ya no cabe en ella, te lo dice y "
            "no cambia nada. Para rehacer un documento entero, mejor «Pasar a Word».",
            "En las páginas giradas funciona igual. El texto que sube o baja por un lado de la "
            "página se escribe en un recuadro aparte; el inclinado, como una marca de agua en "
            "diagonal, no se puede editar.",
            "En una página escaneada (una foto), haz clic en el texto: tarda unos segundos en "
            "leerlo y se cambia igual. Lo nuevo se escribe en la propia foto, con una letra y un "
            "tono como los suyos.",
            "En una foto, lo que no toques se queda tal cual, aunque se haya leído mal alguna "
            "palabra. Lo escrito a mano no se puede cambiar, y si la página está tumbada o del "
            "revés, gírala primero.",
            "Deshacer lo devuelve como estaba. Si el documento está firmado con "
            "certificado, al guardar la firma deja de valer.",
        ),
        "editar pdf cambiar palabra párrafo errata error fecha nombre modificar sustituir "
        "reemplazar borrar quitar eliminar mover word negrita cursiva tamaño color letra "
        "fuente tipografía alinear centrar justificar interlineado subrayado escaneado foto",
    ),
    "redact": (
        (
            "Pulsa «Tapar datos» y arrastra un recuadro sobre lo que quieres borrar.",
            "La flecha ofrece tapar el texto seleccionado o «Buscar y tapar datos», que "
            "encuentra solo los DNI, teléfonos, cuentas y demás.",
            "Guarda para que quede borrado en el archivo.",
        ),
        (
            "Se borra de verdad: debajo de la caja negra no queda nada que copiar.",
            "La caja se ajusta a las líneas: una letra tapada a medias se tapa entera, y una "
            "línea que la caja solo roza se queda como estaba.",
            "Mientras el documento está abierto, Deshacer lo recupera. Te propone "
            "«Guardar como» para conservar el original.",
        ),
        "tachar ocultar censurar dni cuenta privado",
    ),
    "find_data": (
        (
            "En «Organizar», en la flecha de «Tapar datos», elige «Buscar y tapar datos» "
            "(también está en el menú Editar).",
            "A la derecha salen los DNI y NIE, teléfonos, correos, cuentas, tarjetas, "
            "números de la Seguridad Social y NIF de empresas del documento. Haz clic en "
            "uno para verlo en su página.",
            "Quita la marca de lo que no quieras tapar: uno, un tipo entero o todos los "
            "sitios donde sale el mismo dato.",
            "Para tapar también un nombre o una dirección, escríbelo en la casilla de arriba.",
            "Pulsa «Tapar lo marcado» y guarda.",
        ),
        (
            "Comprueba la letra de los DNI y los números de control de las cuentas y las "
            "tarjetas. Lo que se parece pero no cuadra sale en «Por comprobar», sin marcar: "
            "puede ser una errata o un número cualquiera.",
            "Los nombres y las direcciones no se encuentran solos: repasa el documento "
            "antes de enviarlo.",
            "En las páginas escaneadas hay que reconocer antes el texto.",
            "Nada se tapa hasta que lo pides, y Deshacer lo recupera mientras el documento "
            "esté abierto.",
        ),
        "dni nif nie cif iban teléfono correo email cuenta tarjeta seguridad social datos "
        "personales anonimizar rgpd protección ocultar censurar",
    ),
    "page_marks": (
        (
            "En «Organizar», pulsa «Números y marca de agua».",
            "Marca «Numerar las páginas» y elige dónde va el número y cómo se escribe, por "
            "ejemplo «Página 1 de 12».",
            "Si quieres, escribe un texto arriba (encabezado) o abajo (pie), como el nombre "
            "del contrato. Con «Añadir» pones el número de página, la fecha de hoy o el "
            "nombre del documento.",
            "Para una marca de agua, marca «Poner una marca de agua» y elige el texto "
            "(«COPIA», «BORRADOR», «CONFIDENCIAL»… o escribe otro), la dirección, el tamaño, "
            "el color y la intensidad.",
            "También puede ser una imagen, como tu logotipo: en el centro, en una esquina o en "
            "toda la página, como un papel con membrete.",
            "En «Color de fondo» eliges el color del papel. Vale también en las páginas "
            "escaneadas.",
            "A la derecha ves cómo queda cada página. Si los números caen encima de algo "
            "escrito, te avisa y «Buscarles un sitio libre» lo arregla. Pulsa «Poner» y guarda.",
        ),
        (
            "Se escriben en las propias páginas como texto normal: se ven igual en Adobe "
            "Reader, en el navegador y al imprimir.",
            "Para numerar un expediente, elige «Con un texto delante o detrás» y cuántas cifras: "
            "sale «EXP-000001». Con «En varios documentos…» la numeración sigue de uno a otro.",
            "Para no numerar la portada, elige «Desde la 2» y que la primera lleve el número 1.",
            "Si luego añades o quitas páginas, vuelve a ponerlos: los de antes se cambian por "
            "los nuevos, no se escriben encima.",
            "«Quitar los que hay» quita los números, el encabezado, el pie y la marca de agua "
            "puestos con este programa. Los que traía el documento de otro programa no se "
            "tocan.",
            "En un documento firmado con certificado, ponerlos quita la validez de las firmas "
            "(el programa avisa al guardar): ponlos antes de firmar.",
        ),
        "numerar numero pagina paginar encabezado pie cabecera marca de agua copia borrador "
        "confidencial original anulado fondo diagonal logotipo logo imagen membrete color papel "
        "expediente foliar folios cifras ceros bates",
    ),
    "fill_series": (
        (
            "Prepara la tabla en Excel: en la primera fila, los nombres de las columnas "
            "(Nombre, DNI, Dirección…); debajo, una fila por cada documento que quieras.",
            "Abre el formulario o la carta en este programa. En «Rellenar y firmar», abre "
            "«Rellenar en serie» (o búscalo con el buscador de funciones) y elige la tabla: "
            "el archivo de Excel (.xlsx) tal cual, o un CSV.",
            "Revisa qué columna va en cada campo o marca: las que se llaman igual ya vienen "
            "elegidas. Abajo eliges cómo se llama cada archivo y en qué carpeta se guardan.",
            "Con las flechas ‹ › miras los datos de cada fila antes de crear nada. Para hacer "
            "solo algunas, escribe sus números en «Filas»: «2-10, 15».",
            "Pulsa «Crear». Sale un PDF por fila en la carpeta; el documento no cambia.",
        ),
        (
            "Para una carta sin campos, escribe en el texto el nombre de la columna entre "
            "llaves: {Nombre}, {Dirección}. Se puede hacer en Word antes de guardarlo como "
            "PDF, o aquí con «Escribir». Las marcas de «Combinar correspondencia» de Word "
            "(«Nombre») también sirven.",
            "No importan las mayúsculas ni las tildes: {direccion} es la columna «Dirección».",
            "En una casilla, «sí», «x» o «1» la marcan; vacío o «no» la dejan sin marcar. En "
            "una lista, escribe la opción tal como sale en ella.",
            "Los totales y los importes de las facturas se calculan y se ponen con su "
            "formato, como al rellenar a mano.",
            "Si un dato no cabe en la línea de su marca, esa fila no se crea y te lo dice al "
            "terminar: deja más sitio detrás de la marca o acorta el dato.",
            "«Además, un PDF con todos juntos» sirve para imprimirlos de una vez.",
            "De un libro de Excel se usa la primera hoja, con los datos como se ven en "
            "Excel (los resultados de las fórmulas, las fechas como 31/12/2026). Si tus "
            "datos están en otra hoja, muévela al principio. Un archivo antiguo (.xls) o de "
            "LibreOffice (.ods) se guarda antes como .xlsx o CSV.",
            "Si hay que firmarlos, crea primero las copias y fírmalas después con «Firmar "
            "varios documentos».",
        ),
        "excel csv tabla lista clientes combinar correspondencia lote masivo varios "
        "plantilla carta circular recibos certificados diplomas serie",
    ),
    "edit_outline": (
        (
            "Pulsa «Cambiar el índice» (en Organizar, dentro de «Más»): se abre el panel con el "
            "índice del documento.",
            "Ve al sitio donde empieza un apartado, o selecciona su título, y pulsa «Añadir "
            "apartado…». Se coloca solo en el orden de las páginas.",
            "Para ordenarlos, arrástralos. Si sueltas uno encima de otro, queda dentro de él.",
            "Con el botón derecho les cambias el nombre, haces que lleven a otro sitio o los "
            "quitas.",
        ),
        (
            "Vale también para el índice que ya traía el PDF.",
            "Con el teclado: F2 cambia el nombre, Supr quita el apartado y Alt+flechas lo mueven.",
            "Quitar un apartado no borra ninguna página, y Deshacer lo devuelve.",
            "Se guarda en el PDF como un índice normal: Adobe, Edge y los demás lo enseñan.",
        ),
        "capítulos tabla de contenidos sumario crear apartado título",
    ),
    "attachments": (
        (
            "Si el PDF lleva archivos dentro, al abrirlo sale una franja arriba que lo dice: "
            "pulsa «Ver adjuntos». Si no, en «Organizar», pulsa «Adjuntos».",
            "En la lista ves cada archivo con su tamaño y su descripción. Los que están "
            "sujetos a una página (un clip dibujado en ella) dicen en qué página están.",
            "Para ver uno, elígelo y pulsa «Abrir» (o haz doble clic): se abre con su "
            "programa, por ejemplo el XML de una factura con el Bloc de notas o el navegador. "
            "Un PDF adjunto se abre aquí mismo, en otra pestaña.",
            "Para conservarlo, pulsa «Guardar…» y elige dónde. «Guardar todos…» los deja todos "
            "en una carpeta.",
            "Para meter un archivo dentro del PDF, pulsa «Añadir…» o arrástralo a la ventana. "
            "Guarda el documento para que se quede dentro.",
        ),
        (
            "Las facturas electrónicas en PDF (Factur-X, ZUGFeRD) llevan dentro su XML: es lo "
            "que piden algunos programas de contabilidad.",
            "Lo que abres es una copia: si la cambias, el PDF no cambia. Para cambiar un "
            "adjunto, guárdalo, cámbialo y vuelve a añadirlo. Esas copias se borran solas "
            "al día siguiente, al abrir el programa.",
            "Por seguridad, los programas (.exe, .js, .bat…) no se abren desde un PDF, igual "
            "que en Adobe Reader. Se pueden guardar: pásales el antivirus antes de abrirlos.",
            "«Quitar» saca el archivo del PDF; Deshacer (Ctrl+Z) lo devuelve. Un clip de una "
            "página se quita como cualquier nota: elígelo en la página y pulsa Supr.",
            "Los adjuntos se ven igual en Adobe Reader (el clip de la barra de la izquierda). "
            "«Preparar para enviar» puede quitarlos, si la sede no los quiere.",
            "En un documento firmado con certificado, añadir o quitar adjuntos se avisa al "
            "guardar, porque la firma no los cubre.",
            "Si no quieres el aviso al abrir, quítalo en Ajustes → General → Archivos adjuntos.",
        ),
        "adjunto adjuntos archivo dentro anexo clip factura electronica xml facturae "
        "factur-x zugferd incrustado embebido portafolio extraer sacar guardar añadir meter",
    ),
    "prepare_send": (
        (
            "Rellena el documento y guárdalo.",
            "En «Organizar», pulsa «Preparar para enviar». La ventana dice lo que tiene el "
            "documento: los campos rellenos, las notas y los datos ocultos (como el autor).",
            "Pon el tamaño máximo que admite la sede (suele decirlo junto al botón de "
            "adjuntar) y pulsa «Preparar».",
            "Se crea una copia «nombre_para_enviar.pdf» junto al documento; el original no "
            "cambia. Sube o adjunta esa copia.",
        ),
        (
            "Lo rellenado queda fijo en la página: se ve igual en cualquier programa y "
            "nadie lo cambia sin querer. Si hay que corregir algo, cámbialo en el original "
            "y prepáralo otra vez.",
            "Datos ocultos son lo que el PDF guarda sin que se vea: quién lo hizo, con qué "
            "programa, fechas y versiones anteriores del archivo guardadas dentro. Los "
            "adjuntos (como el XML de una factura electrónica) se quedan, salvo que pidas "
            "quitarlos.",
            "Si ocupa más del máximo, las fotos y los escaneados pierden nitidez poco a "
            "poco hasta que quepa. Si aun así no cabe, te lo dice: divídelo con «Dividir».",
            "El nombre propuesto no lleva tildes, eñes ni espacios: algunas sedes no los aceptan.",
            "Si hay que firmarlo con certificado, prepáralo primero y firma la copia: "
            "preparar un documento ya firmado quita la validez de las firmas.",
            "Si el PDF tiene contraseña, la copia no la pide: las sedes no aceptan "
            "documentos protegidos.",
            "Si el juzgado (LexNET) o la sede piden PDF/A, marca «Guardar como PDF/A». "
            "La copia lleva dentro sus letras y cómo son sus colores, para verse igual en "
            "cualquier ordenador dentro de muchos años, y sale sin lo que PDF/A no admite: "
            "programas (JavaScript), archivos adjuntos, sonidos o vídeos. Es PDF/A-2b, el "
            "que aceptan las sedes que piden PDF/A.",
            "Si el documento usa una fuente que no lleva dentro y este ordenador no "
            "tiene, la copia se crea igual pero no es PDF/A, y te dice qué fuente falta.",
            "Una copia PDF/A se puede firmar con certificado y sigue siendo PDF/A. Si "
            "luego le añades notas o cambios, vuelve a prepararla desde el original.",
        ),
        "sede electronica registro administracion subir adjuntar aplanar fijar formulario "
        "metadatos autor limpiar tamaño maximo megas rechaza no acepta pdf/a pdfa pdf-a "
        "archivar archivo lexnet juzgado procurador abogado iso 19005",
    ),
    "compress": (
        (
            "Pulsa «Comprimir» y elige el nivel: Normal (se ve exactamente igual) o "
            "Fuerte (las fotos y los escaneados en color ocupan menos).",
            "Se crea una copia «nombre (comprimido).pdf» junto al documento; el original "
            "no cambia.",
        ),
        (
            "Te dice cuánto ocupaba y cuánto ocupa ahora. Si apenas reduce, no crea la "
            "copia y te lo dice.",
            "Si el PDF tenía contraseña, la copia la conserva.",
        ),
        "reducir tamaño peso ocupa menos correo enviar adjuntar grande",
    ),
    "password": (
        (
            "Pulsa «Contraseña». Si el PDF no tiene, elige si la copia la pide para abrirla o si "
            "se abre sin ella pero no deja imprimir, copiar, cambiar o rellenar. Después "
            "escribe la contraseña dos veces.",
            "Si ya tiene, elige «Quitar la contraseña» o «Cambiarla por otra».",
            "Se crea una copia junto al documento («con contraseña» o «sin "
            "contraseña»); el original no cambia.",
        ),
        (
            "No dejar imprimir o copiar es una protección débil: Adobe Reader y los navegadores "
            "la respetan, pero otros programas no, tampoco este. Para algo privado, haz que "
            "pida la contraseña para abrirla.",
            "Para quitar esa protección, pulsa «Contraseña» y escribe la del autor.",
            "Si olvidas la contraseña, nadie podrá abrir la copia: apúntala.",
            "La abren Adobe, Edge, Chrome y cualquier lector, y después se puede firmar "
            "con certificado.",
        ),
        "proteger clave cifrar quitar contraseña bloquear impedir imprimir copiar permisos "
        "restringir autor",
    ),
    "compare": (
        (
            "Abre la versión nueva del documento.",
            "Pulsa «Comparar» y elige con qué: otro documento abierto, cómo estaba este mismo "
            "antes de guardarlo, u otro archivo.",
            "Las dos se ven una al lado de la otra, con una lista de diferencias debajo: lo "
            "añadido, lo quitado y lo cambiado, con la página y las palabras de alrededor.",
            "Elige una diferencia de la lista: se marca en las dos versiones y las dos van "
            "a ese sitio. «Anterior» y «Siguiente» pasan de una a otra.",
        ),
        (
            "Si la que elegiste era la nueva, pulsa «Intercambiar».",
            "No cuenta como cambio dónde se parten las líneas o las páginas, ni el tipo de "
            "comillas. Sí cuentan una letra, una tilde o una coma.",
            "Un documento escaneado necesita antes «Reconocer texto».",
            "Al cerrar la lista se quitan las marcas.",
        ),
        "diferencias cambios versiones ley modificada",
    ),
}

# Pages with no button of their own.
_EXTRA: list[Topic] = [
    Topic(
        "form_calculations",
        Mode.FILL_SIGN.value,
        "Totales e importes que se calculan solos",
        "En facturas y formularios con sumas, los totales se calculan al rellenar.",
        (
            "Rellena las cantidades y los precios como siempre: al pasar al campo "
            "siguiente, los importes, la base, el IVA y el total se calculan solos.",
            "Escribe las cantidades como quieras: «1234,5», «1.234,50» o «1234,50 €». "
            "El campo las enseña con su formato, por ejemplo «1.234,50 €».",
            "En las fechas vale «1/2/26», «01-02-2026», «1 feb 2026» o «hoy»: se "
            "escriben como pide el formulario, por ejemplo «01/02/2026».",
            "En un porcentaje, escribe el signo: «21 %».",
        ),
        (
            "Los campos que se calculan solos no se tiñen de azul y no se pueden "
            "escribir: cambian cuando cambias los campos de los que salen.",
            "Deshacer (Ctrl+Z) quita lo escrito y deja los totales como estaban.",
            "Se hacen los cálculos que pone Adobe Acrobat al crear el formulario: "
            "suma, producto, media, mínimo, máximo y operaciones como «precio × "
            "cantidad». Por seguridad, el programa nunca ejecuta programas metidos "
            "en el PDF; un cálculo hecho a medida no se hace, y ese campo se rellena "
            "a mano.",
            "Si escribes algo que no es una cantidad o una fecha, el campo se queda "
            "como estaba y abajo se explica qué va en él.",
        ),
        "calcular cálculo suma total subtotal base imponible iva importe factura "
        "presupuesto precio cantidad moneda euros fecha formato porcentaje media",
        feature="fill_form",
    ),
    Topic(
        "ocr_language",
        Mode.STUDY.value,
        "Reconocer texto en otros idiomas",
        "Los escaneados se leen en español, inglés, catalán, euskera o gallego.",
        (
            "Pulsa «Reconocer texto» como siempre: el programa mira en qué idioma está "
            "cada página y la lee con las letras y palabras de ese idioma.",
            "Después busca, subraya y copia como en cualquier documento.",
            "Si tus escaneados están siempre en un idioma, fíjalo en Ajustes → General → "
            "Documentos escaneados → «Idioma del texto».",
        ),
        (
            "Un documento con páginas en varios idiomas sale bien: cada página va aparte.",
            "Si una página corta sale en el idioma que no es, fija el idioma en los ajustes y usa "
            "«Volver a reconocer texto».",
            "Si un escaneado trae un texto malo de otro programa, usa «Volver a reconocer texto».",
        ),
        "inglés english catalán català valenciano euskera euskara vasco gallego galego idioma "
        "lengua conocimiento de embarque bill of lading manifiesto "
        "manifest naviera consignataria factura extranjera ocr escaneado",
        feature="ocr",
    ),
    Topic(
        "read_aloud_voices",
        Mode.READ.value,
        "Añadir voces para leer en voz alta",
        "Papiro lee con las voces de tu ordenador; se pueden añadir más, gratis, de otros idiomas.",
        (
            "En Windows: Configuración → Hora e idioma → Voz → «Agregar voces», y elige el idioma.",
            "En Mac: Ajustes del Sistema → Accesibilidad → la parte del contenido leído en voz "
            "alta → Voz del sistema → «Gestionar voces». Las «mejoradas» y «premium» suenan mejor.",
            "En Linux: instala los paquetes «speech-dispatcher» y «espeak-ng» con el programa de "
            "software de tu sistema. «RHVoice», si lo tiene, suena más natural.",
            "Vuelve a pulsar «En voz alta»: la voz nueva sale en la lista «Voz» de los mandos.",
        ),
        (
            "Si no hay voz en el idioma del documento, lee la de otro parecido y lo dice.",
            "Las voces «naturales» del Narrador de Windows 11 solo las puede usar el Narrador.",
            "Una vez añadida, la voz funciona sin internet.",
        ),
        "instalar voz descargar voces idioma catalán euskera gallego inglés hablar narrador "
        "speech dispatcher espeak rhvoice",
        feature="read_aloud",
    ),
    Topic(
        "xfa_forms",
        Mode.FILL_SIGN.value,
        "Formularios que solo rellena Adobe Reader",
        "Algunos formularios están hechos para Adobe y fuera de él salen vacíos.",
        (
            "Si un formulario sale en blanco o solo dice «Please wait…», está hecho con "
            "Adobe LiveCycle (se llaman formularios XFA). Te lo avisa una franja arriba.",
            "Pulsa «Abrir en Adobe Reader» en la franja: se abre allí para rellenarlo.",
            "Si no tienes Adobe Acrobat Reader, búscalo en la página de Adobe "
            "(get.adobe.com/es/reader). Es gratuito.",
            "Guárdalo y fírmalo en Adobe Reader, y envíalo como te pidan.",
        ),
        (
            "Hay formularios XFA que también traen campos normales. Esos se pueden "
            "rellenar aquí, pero en Adobe Reader, y para quien lo reciba, pueden salir "
            "vacíos. Si lo vas a enviar a la administración o a un banco, rellénalo en "
            "Adobe Reader.",
            "Leer, buscar, subrayar o imprimir un formulario XFA con campos funciona igual.",
            "Este programa no cambia estos formularios para que sigan sirviendo en Adobe.",
        ),
        "xfa livecycle adobe please wait espere formulario vacío en blanco no se ve "
        "hacienda seguridad social sede electrónica no puedo rellenar",
    ),
    Topic(
        "recover_crash",
        SAVING,
        "Tras un apagón o un cierre inesperado",
        "No pierdes lo que estabas haciendo.",
        (
            "Abre el programa otra vez: vuelven tus pestañas, cada una en su página.",
            "Te pregunta si quieres recuperar los cambios sin guardar. Pulsa «Recuperar».",
        ),
        (
            "Cada cambio se apunta al instante en un archivo aparte; el PDF no se toca.",
            "También se salva lo que estabas escribiendo en una nota o un texto.",
            "Si dices «Ahora no», siguen en «Recuperar cambios descartados» unos días.",
        ),
        "apagón luz cuelgue bloqueo perder trabajo recuperar",
    ),
    Topic(
        "recover_discarded",
        SAVING,
        "Recuperar cambios descartados",
        "Si dijiste «No guardar» con prisa, aún puedes recuperarlo.",
        ("Menú → Archivo → «Recuperar cambios descartados» y elige el documento.",),
        ("Se conservan 7 días (se cambia en Ajustes → Guardado).",),
        "no guardar sin querer perdido",
        command="recover_discarded",
    ),
    Topic(
        "versions",
        SAVING,
        "Versiones anteriores",
        "Vuelve a como estaba el PDF antes de guardarlo.",
        (
            "Menú → Archivo → «Versiones anteriores».",
            "«Ver» abre esa versión en otra pestaña; «Restaurar» deja el documento así.",
        ),
        (
            "La primera vez que guardas en cada sesión, se conserva una copia de cómo estaba.",
            "Restaurar también se puede deshacer.",
            "Cuántas se conservan se elige en Ajustes → Guardado.",
        ),
        "copia antigua restaurar volver atrás historial",
        command="versions",
    ),
    Topic(
        "revert",
        SAVING,
        "Volver a como estaba al abrirlo",
        "Quita de una vez todos los cambios de esta sesión.",
        ("Menú → Archivo → «Volver a como estaba al abrirlo».",),
        ("No se pierde nada: «Rehacer» los devuelve uno a uno.",),
        "descartar todo deshacer todo",
        command="revert",
    ),
    Topic(
        "autosave",
        SAVING,
        "Guardar solo y qué hacer al cerrar",
        "Elige si el programa pregunta al cerrar o guarda por su cuenta.",
        (
            "Abre Ajustes → Guardado.",
            "«Al cerrar con cambios»: Preguntar (lo normal), Guardar siempre o No "
            "guardar nunca sin que lo pida.",
            "«Guardar solo mientras trabajo» guarda tras un rato sin editar.",
        ),
        ("Un PDF firmado nunca se guarda solo.",),
        "automático autoguardado cerrar preguntar",
        command="settings",
    ),
    Topic(
        "tabs",
        COMFORT,
        "Pestañas",
        "Ten varios documentos abiertos a la vez.",
        (
            "Cada PDF se abre en su pestaña. Un clic en una pestaña la pone delante.",
            "Ctrl+Tab pasa a la siguiente; la X, Ctrl+W o un clic con la rueda la cierran.",
            "Arrastrando las pestañas cambias su orden.",
        ),
        (
            "Al abrir el programa vuelven las pestañas de la última vez.",
            "Las pestañas que llevan rato sin mirarse «duermen» para gastar menos memoria.",
        ),
        "varios documentos abiertos",
    ),
    Topic(
        "pick_and_move",
        COMFORT,
        "Elegir, mover y cambiar lo que has puesto",
        "Corrige una nota, un dibujo o un subrayado sin hacerlo otra vez.",
        (
            "Haz clic en lo que has puesto: queda elegido, con un marco y tiradores.",
            "Arrástralo para moverlo, o usa las flechas. Los tiradores cambian el tamaño.",
            "En la barra pequeña que sale encima puedes cambiarle el color o borrarlo.",
        ),
        (
            "Supr lo borra; Ctrl+C, Ctrl+V y Ctrl+D lo copian, pegan y duplican.",
            "Lo hecho con otros programas no se mueve: se puede borrar, y sus notas y "
            "comentarios se pueden responder y corregir.",
        ),
        "mover cambiar color tamaño borrar copiar pegar anotación",
    ),
    Topic(
        "favourites",
        COMFORT,
        "Herramientas favoritas",
        "Guarda tus combinaciones, como «rotulador amarillo fino».",
        (
            "Prepara una herramienta (color, grosor…) y, en la flecha de su botón, pulsa "
            "«Guardar en favoritas».",
            "Sale en una barra fina debajo de las herramientas del modo Anotar: un clic la coge.",
        ),
        (
            "Los números 1 a 9 cogen las favoritas en su orden.",
            "Con el botón derecho las renombras, mueves o quitas.",
        ),
        "favorita rápida combinación",
    ),
    Topic(
        "color_names",
        COMFORT,
        "Poner nombre a tus colores",
        "Si quieres, da un significado a cada color («Definiciones», «Plazos»…).",
        ("Botón derecho sobre un color → «Ponerle nombre a este color…».",),
        (
            "El nombre sale al pasar el ratón y en el panel de anotaciones.",
            "No viene nada de fábrica: si no los usas, son simplemente colores.",
        ),
        "código de colores significado",
    ),
    Topic(
        "finder",
        COMFORT,
        "Buscar una función",
        "Escribe lo que quieres hacer y te lleva a la función, esté donde esté.",
        (
            "Pulsa el botón «Funciones» de arriba y escribe, por ejemplo, «firmar», «unir» "
            "o «rotar».",
            "Elige la función con las flechas e Intro.",
        ),
        ("Con F1 sobre una función de la lista, ves cómo se usa.",),
        "buscador funciones dónde está",
        command="finder",
    ),
    Topic(
        "appearance",
        COMFORT,
        "Tema oscuro, tamaño de letra y botones",
        "Ajusta el programa a tu vista y a tu pantalla.",
        (
            "Abre Ajustes → General.",
            QT_TRANSLATE_NOOP(
                "Help",
                "Elige el tema (claro, oscuro o el del Mac), el papel de las páginas y el "
                "tamaño de la interfaz.",
            )
            if sys.platform == "darwin"
            else QT_TRANSLATE_NOOP(
                "Help",
                "Elige el tema (claro, oscuro o el del sistema), el papel de las páginas y el "
                "tamaño de la interfaz.",
            )
            if ON_LINUX
            else QT_TRANSLATE_NOOP(
                "Help",
                "Elige el tema (claro, oscuro o el de Windows), el papel de las páginas y el "
                "tamaño de la interfaz.",
            ),
        ),
        (
            "En «Barra de herramientas» puedes dejar solo los iconos para ganar sitio.",
            QT_TRANSLATE_NOOP(
                "Help",
                "En «Idioma» eliges el idioma del programa (español, inglés, catalán, euskera o "
                "gallego). Al principio es el del Mac. Se cambia al reiniciar, y tus pestañas "
                "vuelven solas.",
            )
            if sys.platform == "darwin"
            else QT_TRANSLATE_NOOP(
                "Help",
                "En «Idioma» eliges el idioma del programa (español, inglés, catalán, euskera o "
                "gallego). Al principio es el del sistema. Se cambia al reiniciar, y tus pestañas "
                "vuelven solas.",
            )
            if ON_LINUX
            else QT_TRANSLATE_NOOP(
                "Help",
                "En «Idioma» eliges el idioma del programa (español, inglés, catalán, euskera o "
                "gallego). Al principio es el de Windows. Se cambia al reiniciar, y tus pestañas "
                "vuelven solas.",
            ),
        ),
        "oscuro claro grande pequeño letra tamaño iconos accesibilidad idioma inglés "
        "english language catalán català euskera gallego galego",
        command="settings",
    ),
    Topic(
        "keys",
        COMFORT,
        "Cambiar las teclas",
        "Elige la tecla de cada función, como los controles de un videojuego.",
        (
            "Abre Ajustes → Teclado.",
            "Doble clic en una función y pulsa la tecla nueva.",
        ),
        (
            "Si la tecla ya era de otra función, te lo dice y se la quita.",
            "«Restablecer todas» vuelve a las de siempre.",
        ),
        "atajos teclado tecla combinación",
        command="settings",
    ),
    Topic(
        "spelling",
        COMFORT,
        "Faltas de ortografía",
        "Mientras escribes, las palabras mal escritas salen con una línea roja ondulada.",
        (
            "Escribe un texto en la página, una nota o un campo de un formulario.",
            "Al terminar una palabra mal escrita, sale subrayada en rojo.",
            "Botón derecho sobre ella: elige cómo se escribe, «Añadir al diccionario» u «Omitir».",
        ),
        (
            QT_TRANSLATE_NOOP(
                "Help", "Usa el corrector del Mac, el mismo de Pages y Mail, sin internet."
            )
            if sys.platform == "darwin"
            else QT_TRANSLATE_NOOP(
                "Help", "Usa los diccionarios del sistema, los mismos de LibreOffice, sin internet."
            )
            if ON_LINUX
            else QT_TRANSLATE_NOOP(
                "Help", "Usa el corrector de Windows, el mismo de Word, sin internet."
            ),
            "En Ajustes → Ortografía lo apagas, eliges el idioma y ves tus palabras.",
            "Las siglas en mayúsculas (BOE, DNI) y lo que lleva números no se marcan.",
        ),
        "ortografía corrector faltas palabras diccionario escribir mal escrita",
        command="settings",
    ),
    Topic(
        "pen_touch",
        COMFORT,
        "Lápiz y pantalla táctil",
        "Escribe y dibuja en una tableta o un Surface como en papel.",
        (
            "El lápiz hace todo lo que hace el ratón; la palma de la mano no pinta.",
            "Con un dedo mueves la página; con dos, la mueves y haces zoom.",
            "En Ajustes → Lápiz y dedo eliges si el dedo también dibuja.",
        ),
        ("La goma del lápiz, o su botón, borran.",),
        "tableta surface táctil dedo stylus presión",
        command="settings",
    ),
    Topic(
        "screen_reader",
        COMFORT,
        QT_TRANSLATE_NOOP("Help", "Lector de pantalla (VoiceOver)")
        if sys.platform == "darwin"
        else QT_TRANSLATE_NOOP("Help", "Lector de pantalla (Orca)")
        if ON_LINUX
        else QT_TRANSLATE_NOOP("Help", "Lector de pantalla (NVDA)"),
        QT_TRANSLATE_NOOP("Help", "El programa lee el texto de las páginas a VoiceOver.")
        if sys.platform == "darwin"
        else QT_TRANSLATE_NOOP("Help", "El programa lee el texto de las páginas a Orca.")
        if ON_LINUX
        else QT_TRANSLATE_NOOP(
            "Help", "El programa lee el texto de las páginas a NVDA, JAWS o Narrador."
        ),
        (
            "Con el lector de pantalla en marcha, entra en el documento: te lee la página.",
            "Muévete por líneas con las flechas; al cambiar de página te dice cuál es.",
        ),
        (
            "Se activa solo con un lector de pantalla; F7 lo activa a mano.",
            "Ajustes → General → Accesibilidad tiene sus casillas.",
        ),
        "ciego accesibilidad nvda jaws narrador voiceover orca leer en voz cursor",
    ),
    Topic(
        "updates",
        COMFORT,
        "Versiones nuevas",
        "Actualiza el programa con un clic.",
        (
            "Cuando hay una versión nueva, sale una franja arriba con «Actualizar ahora».",
            "Se descarga, se comprueba, se instala y el programa vuelve con tus pestañas.",
        ),
        (
            "Nunca se actualiza sin que lo pidas.",
            "Menú → Ayuda → «Buscar versiones nuevas…» lo mira a mano.",
            *(
                (
                    QT_TRANSLATE_NOOP(
                        "Help",
                        "En el Mac, el programa se cambia solo si está en Aplicaciones. Si "
                        "lo abres desde Descargas o desde el .dmg, la franja lleva a la "
                        "página de descarga.",
                    ),
                )
                if sys.platform == "darwin"
                else (
                    QT_TRANSLATE_NOOP(
                        "Help",
                        "En Linux, el programa se cambia solo si puedes cambiar su archivo "
                        ".AppImage (por ejemplo, si está en tu carpeta personal).",
                    ),
                )
                if ON_LINUX
                else ()
            ),
        ),
        "actualizar versión nueva",
        command="check_updates",
    ),
    Topic(
        "error_report",
        COMFORT,
        "Si algo falla",
        "Copia el informe de error para pegarlo donde quieras.",
        ("Menú → Ayuda → «Copiar informe de error» y pégalo con Ctrl+V donde quieras.",),
        ("Nunca se envía nada solo. Léelo antes: puede nombrar el documento abierto.",),
        "fallo error problema informe",
        command="copy_report",
    ),
    Topic(
        "support",
        COMFORT,
        "Apoyar el proyecto",
        "Papiro PDF es gratis y lo seguirá siendo. Si quieres ayudar, aquí ves cómo.",
        (
            "Pulsa «Apoyar», abajo a la derecha (o Menú → Ayuda → «Apoyar el proyecto»).",
            "Se abre en el navegador la página del proyecto: puedes contárselo a alguien, "
            "avisar de un fallo o, si quieres, hacer una donación.",
        ),
        (
            "Donar no da nada a cambio: el programa es el mismo para todo el mundo.",
            "Para quitar el botón de abajo: Ajustes → General → «Apoyar el proyecto».",
        ),
        "donar donación ayudar colaborar apoyar dinero ko-fi sponsors gracias",
        command="support",
    ),
]

# The tips shown on starting the program, with the page that explains each one.
TIPS: list[tuple[str, str]] = [
    ("Puedes convertir fotos de documentos en un PDF recto y limpio.", "photo_to_pdf"),
    (
        "Los documentos de Word, Excel o PowerPoint se abren aquí como un PDF: subráyalos "
        "como el resto.",
        "open",
    ),
    (
        "«Escanear» pasa todas las hojas del alimentador a un PDF en el que se puede buscar.",
        "scan",
    ),
    ("El modo repaso tapa lo subrayado para que intentes recordarlo.", "review"),
    (
        "«Enviar por correo» abre un correo nuevo con el PDF adjunto: solo escribes a quién.",
        "email",
    ),
    (
        "«Traducir» enseña al lado la página en tu idioma, sin enviar el texto a internet.",
        "translate",
    ),
    (
        "«En voz alta» te lee el documento mientras lo sigues con la vista, sin internet.",
        "read_aloud",
    ),
    (
        "«Ver solo el texto» enseña el documento con la letra grande y en una sola columna.",
        "only_text",
    ),
    (
        "«Pasar a PowerPoint» convierte un PDF en diapositivas con los textos y las imágenes "
        "sueltos, para cambiarlos.",
        "to_powerpoint",
    ),
    (
        "«Pasar tablas a Excel» saca las tablas de un PDF con sus números listos para sumar.",
        "to_excel",
    ),
    (
        "«Varios archivos a la vez» comprime o convierte una carpeta entera de una vez.",
        "many_files",
    ),
    (
        "«Pasar a Word» convierte un PDF en un documento de Word para cambiarlo a tu gusto.",
        "to_word",
    ),
    (
        "Escribe «3.2» o «capítulo II» en la casilla de la página y te lleva a ese apartado.",
        "go_to_article",
    ),
    (
        "¿Un PDF largo sin índice? Selecciona cada título, pulsa «Añadir apartado» y le haces uno.",
        "edit_outline",
    ),
    ("Si dijiste «No guardar» con prisa, aún puedes recuperar los cambios.", "recover_discarded"),
    ("«Ver dos», en Leer, pone dos documentos a la vez, uno al lado del otro.", "beside"),
    ("Guarda tu firma una vez y firma contratos con un clic.", "sign_drawn"),
    ("Con «Mis datos» rellenas tu DNI y tu dirección en un formulario de una vez.", "my_data"),
    (
        "«Mis datos» guarda también los de tu empresa (CIF, IBAN, representante).",
        "my_data_edit",
    ),
    ("La «Carpeta de documentos» busca a la vez en todos los PDF de una carpeta.", "library"),
    ("Exporta un resumen con todo lo que has subrayado, en PDF o en Word.", "summary"),
    ("Puedes añadir margen a las páginas para escribir tus apuntes.", "margins"),
    (
        "¿Vas a pasar un documento? «Copia sin anotaciones» lo guarda limpio, sin tus "
        "subrayados ni notas, y el tuyo no cambia.",
        "clean_copy",
    ),
    ("Mete una hoja de rayas o cuadriculada entre páginas para hacer esquemas.", "insert_sheet"),
    ("Los documentos escaneados se pueden reconocer para buscar y subrayar en ellos.", "ocr"),
    ("Guarda tus herramientas favoritas, como «rotulador amarillo fino».", "favourites"),
    ("Copia una captura de pantalla y pégala en la página con el botón derecho.", "add_image"),
    ("Un enlace puede abrir otro PDF justo en la página o el apartado que citas.", "link"),
    ("«Versiones anteriores» te deja volver a como estaba un PDF esta mañana.", "versions"),
    (
        "«Buscar y tapar datos» encuentra solo los DNI, teléfonos y cuentas de un "
        "documento, para taparlos de verdad antes de enviarlo.",
        "find_data",
    ),
    (
        "¿Una copia para entregar? «Números y marca de agua» numera las páginas y le pone "
        "«COPIA» en diagonal.",
        "page_marks",
    ),
    (
        "¿Haces siempre lo mismo con lo que escaneas? En «Varias tareas seguidas» guardas los "
        "pasos en una lista y los haces todos de una vez.",
        "task_list",
    ),
    (
        "¿Un plano con demasiadas cosas a la vez? En «Capas» puedes ocultar las que no "
        "necesites, sin cambiar el archivo.",
        "layers",
    ),
    (
        "¿Un plano o un cartel y solo tienes impresora de A4? «Imprimir en póster» lo saca en "
        "varias hojas para pegarlas.",
        "print_poster",
    ),
    (
        "¿Un expediente con varios PDF? «Números y marca de agua» → «En varios documentos…» "
        "sigue la numeración de uno a otro.",
        "page_marks",
    ),
    (
        "¿Un impreso en papel o en PDF sin campos? «Crear formulario» le pone cajas, "
        "casillas y listas para que otros lo rellenen en cualquier lector.",
        "create_form",
    ),
    (
        "¿El mismo formulario para 20 clientes? «Rellenar en serie» saca un PDF por cada "
        "fila de tu tabla de Excel.",
        "fill_series",
    ),
    (
        "¿Sale una versión nueva de un impreso que ya rellenaste? «Traer datos» copia lo que "
        "escribiste en el PDF antiguo.",
        "import_form",
    ),
    (
        "¿Una factura electrónica en PDF? «Adjuntos» te enseña el XML que lleva dentro y lo "
        "guarda en una carpeta.",
        "attachments",
    ),
    (
        "Antes de subir un formulario a una sede, «Preparar para enviar» lo deja fijo, "
        "limpio y del tamaño que piden.",
        "prepare_send",
    ),
    (
        "¿Quieres cambiar el texto de un PDF como si fuese un Word? «Editar texto», haz clic "
        "en un párrafo y escribe.",
        "edit_text",
    ),
    (
        "¿Un documento escaneado con un dato mal? «Editar texto» también cambia las palabras "
        "de una foto, con una letra como la suya.",
        "edit_text",
    ),
    (
        "¿Sobra una línea o el borde de una tabla? «Editar líneas y recuadros» los quita, los "
        "mueve o les cambia el color.",
        "edit_shapes",
    ),
    (
        "«Buscar y reemplazar» cambia una palabra en todo el documento de una vez.",
        "replace",
    ),
    (
        "«Editar imágenes» mueve, cambia o quita una foto que ya estaba en el PDF.",
        "edit_images",
    ),
    ("«Sacar las imágenes» guarda las fotos de un PDF con su calidad original.", "extract_images"),
    (
        "¿Un libro escaneado abierto? «Partir páginas dobles» deja cada página en su hoja.",
        "split_pages",
    ),
    (
        "«Nuevo PDF en blanco» te da una hoja lisa, de rayas o cuadriculada para tomar notas.",
        "new_document",
    ),
    ("«Comparar» te enseña qué ha cambiado entre dos versiones de un documento.", "compare"),
    ("Puedes firmar con tu certificado FNMT o tu DNIe, con validez legal.", "sign_certificate"),
    ("Puedes cambiar la tecla de cualquier función en Ajustes → Teclado.", "keys"),
    ("Con el modo lectura el papel se vuelve sepia, más cómodo para leer horas.", "reading_mode"),
    ("Haz clic en un subrayado para cambiarle el color sin hacerlo otra vez.", "pick_and_move"),
    ("Con «Globo con flecha» escribes un comentario que señala justo lo que dices.", "callout"),
    ("En «Formas» hay una nube para rodear lo que hay que revisar en un plano.", "shapes"),
    ("«Medir» te dice cuánto mide una pared o una habitación en un plano, a su escala.", "measure"),
    ("Puedes unir varios PDF en uno, o dividir uno en partes.", "merge"),
    (
        "En las facturas con campos, el total y el IVA se calculan solos al rellenar.",
        "form_calculations",
    ),
    ("Guarda el sello de tu empresa una vez y ponlo con un clic, sin fondo.", "company_stamp"),
    ("«Recibido» pone la fecha, la hora y el número de entrada, uno más cada vez.", "received"),
    (
        "«Reconocer texto» lee escaneados en español, inglés, catalán, euskera y gallego.",
        "ocr_language",
    ),
]

TIPS_SETTING = "ayuda/trucos"  # show a tip when the program opens
_LAST_TIP = "ayuda/ultimo_truco"  # index of the last tip shown
_TIP_DAY = "ayuda/dia_truco"  # day (ISO) the last tip was shown


IN_MENU_STEP = QT_TRANSLATE_NOOP("Help", "En la barra, abre «{0}» y elige «{1}».")


def _feature_topic(feature: Feature) -> Topic:
    steps, tips, keywords = _HOW.get(feature.id, ((), (), ""))
    return Topic(
        feature.id,
        feature.mode.value,
        feature.name,
        feature.description,
        steps,
        tips,
        feature.keywords,
        feature=feature.id,
        more_keywords=keywords,
        in_menu=menu_name(feature),
    )


def steps_of(item: Topic) -> list[str]:
    """The steps of a page, in the language of the interface."""
    steps = [translate(step) for step in item.steps]
    if item.in_menu:  # no button of its own: say where it is (task R.3h)
        first = translate(IN_MENU_STEP).format(translate(item.in_menu), translate(item.title))
        steps.insert(0, first)
    return steps


def keywords_of(item: Topic) -> str:
    """The words that find a page besides its text, in the language of the
    interface."""
    return " ".join(translate(words) for words in (item.keywords, item.more_keywords) if words)


TOPICS: list[Topic] = [_feature_topic(feature) for feature in FEATURES] + _EXTRA
_BY_ID = {topic.id: topic for topic in TOPICS}


def topic(topic_id: str) -> Topic | None:
    return _BY_ID.get(topic_id)


def topics_of(section: str) -> list[Topic]:
    return [item for item in TOPICS if item.section == section]


def _text_of(item: Topic) -> tuple[str, str, str]:
    """Title, the short line with its keywords, and all the rest, ready to match."""
    title = normalize_for_search(translate(item.title))
    short = normalize_for_search(f"{translate(item.summary)} {keywords_of(item)}")
    rest = normalize_for_search(
        " ".join((*steps_of(item), *(translate(text) for text in (*item.tips, item.section))))
    )
    mode = next((mode for mode in MODES if mode.value == item.section), None)
    if mode is not None:
        rest = f"{rest} {mode_words(mode)}"  # also its former name («Estudiar»)
    return title, short, rest


def search_topics(query: str) -> list[Topic]:
    """The pages for a request in everyday words («firmar pdf»), or that have
    every typed word that matters, the best first.

    Accents and capitals do not count ("firmar" finds "Firmar"; "ñ" is still
    not "n"). A word may be the start of a longer one ("escan" finds
    "escaneado"). If a long request finds nothing, the known ones are
    tried again without one of its words.
    """
    if not query.split():
        return list(TOPICS)
    return _find_topics(query) or everyday.nearly(query, TOPICS)


def _find_topics(query: str) -> list[Topic]:
    words = normalize_for_search(everyday.words_that_matter(query)).split()
    scored = []
    for position, item in enumerate(TOPICS):
        asked = everyday.fit(item.id, query)
        title, short, rest = _text_of(item)
        everything = f"{title} {short} {rest}"
        if asked == plain_words.EXACT:
            rank = 0
        elif all(word in title for word in words):
            rank = 1 if title.startswith(words[0]) else 2
        elif asked == plain_words.CLOSE:
            rank = 3
        elif all(word in title or word in short for word in words):
            rank = 4
        elif all(word in everything for word in words):
            rank = 5
        else:
            continue
        scored.append((rank, position, item))
    return [item for _, _, item in sorted(scored, key=lambda entry: entry[:2])]


def tips_wanted(settings: Settings) -> bool:
    return settings.get(TIPS_SETTING, True) is not False


def tip_for_today(settings: Settings, today: datetime.date | None = None) -> tuple[str, str] | None:
    """The tip to show on opening the program, or None.

    At most one a day (opening the program five times does not give five
    tips), each time the next one of the list, so they do not repeat.
    """
    if not tips_wanted(settings):
        return None
    day = (today or datetime.date.today()).isoformat()
    if settings.get(_TIP_DAY) == day:
        return None
    return next_tip(settings, day)


def next_tip(settings: Settings, day: str | None = None) -> tuple[str, str]:
    """The tip after the last one shown (for "Otro truco")."""
    last = settings.get(_LAST_TIP, -1)
    index = (last + 1) % len(TIPS) if isinstance(last, int) else 0
    settings.set(_LAST_TIP, index)
    settings.set(_TIP_DAY, day or datetime.date.today().isoformat())
    return TIPS[index]
