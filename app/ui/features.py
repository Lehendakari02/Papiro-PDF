"""The work modes and the list of functions each one offers.

This list is the single source for the tool bar of every mode and for the
function finder (Ctrl+K). A function that is not built yet has no handler; the
window shows it and says it is not available yet.
"""

from dataclasses import dataclass, replace
from enum import Enum

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication

from app.core import plain_words
from app.core.text import normalize_for_search
from app.ui import everyday

_CONTEXT = "Features"


class Mode(Enum):
    """A work mode. The value is the visible Spanish name."""

    READ = QT_TRANSLATE_NOOP("Features", "Leer")
    STUDY = QT_TRANSLATE_NOOP("Features", "Anotar")
    FILL_SIGN = QT_TRANSLATE_NOOP("Features", "Rellenar y firmar")
    ORGANIZE = QT_TRANSLATE_NOOP("Features", "Organizar")


MODES = list(Mode)

# Names a mode had before (task O.3: «Estudiar» became «Anotar»). The finder
# (Ctrl+K) and the help still find a mode by them, for those used to them.
FORMER_NAMES = {Mode.STUDY: ("Estudiar",)}


def mode_words(mode: Mode) -> str:
    """The name of a mode, and the names it had before, ready to match."""
    return normalize_for_search(" ".join((translate(mode.value), *FORMER_NAMES.get(mode, ()))))


@dataclass(frozen=True)
class Feature:
    """One function of the program, as shown on a button and in the finder."""

    id: str
    mode: Mode
    name: str
    description: str
    keywords: str = ""
    # False: no button of its own (it is in the menu of another one); the
    # finder (Ctrl+K) still has it.
    toolbar: bool = True
    short: str = ""  # a shorter name for its button, when the name is long
    menu: str = ""  # the button it is in: a function's id or one of GROUPS


@dataclass(frozen=True)
class MenuCommand:
    """A command of the menu with no button (Ajustes, Versiones anteriores…),
    as the finder (Ctrl+K) shows it. Its texts are already translated."""

    id: str
    name: str
    place: str  # where it is: «Menú Archivo»
    description: str


def translate(text: str) -> str:
    """Return ``text`` in the language of the interface."""
    return QCoreApplication.translate(_CONTEXT, text)


def _f(
    feature_id: str,
    mode: Mode,
    name: str,
    description: str,
    keywords: str = "",
    toolbar: bool = True,
) -> Feature:
    return Feature(feature_id, mode, name, description, keywords, toolbar)


READ, STUDY, FILL, ORGANIZE = Mode.READ, Mode.STUDY, Mode.FILL_SIGN, Mode.ORGANIZE

FEATURES: list[Feature] = [
    # Leer
    _f(
        "open",
        READ,
        "Abrir",
        "Abrir un PDF, un Word, un Excel u otro documento del ordenador",
        "archivo documento cargar word docx doc excel xls powerpoint ppt presentación "
        "epub libro texto imagen",
    ),
    # Buscar, Acercar, Alejar and Ir a página are not on the bar: the search
    # box (top right), the zoom bar and the page box (bottom right) are always
    # there, and without them Imprimir fits on a laptop screen (1366 wide).
    _f(
        "search",
        READ,
        "Buscar",
        "Buscar palabras o frases en el documento",
        "encontrar texto",
        toolbar=False,
    ),
    _f(
        "copy",
        READ,
        "Copiar",
        "Copiar el texto seleccionado con el ratón (Ctrl+C)",
        "texto seleccionar portapapeles pegar",
    ),
    _f(
        "snapshot",
        READ,
        "Capturar zona",
        "Copiar como imagen la zona que arrastres (un esquema, una tabla) para pegarla "
        "en Word o en tus apuntes",
        "captura instantánea imagen foto recorte esquema tabla pantallazo copiar zona",
    ),
    _f(
        "translate",
        READ,
        "Traducir",
        "Ver la página o lo seleccionado en otro idioma, al lado; se traduce en tu "
        "ordenador, sin enviar el texto a internet",
        "traducción traductor idioma inglés francés alemán italiano portugués catalán "
        "euskera gallego english translate lengua extranjera",
    ),
    _f(
        "read_aloud",
        READ,
        "Leer en voz alta",
        "Oír el documento con una voz del ordenador, viendo por dónde va; empieza en lo "
        "seleccionado o en lo que se ve, y no necesita internet",
        "voz audio escuchar oír altavoz narrador lectura sonido hablar pronunciar repasar",
    ),
    _f(
        "zoom_in",
        READ,
        "Acercar",
        "Ver el documento más grande",
        "zoom ampliar aumentar lupa",
        toolbar=False,
    ),
    _f(
        "zoom_out",
        READ,
        "Alejar",
        "Ver el documento más pequeño",
        "zoom reducir disminuir",
        toolbar=False,
    ),
    _f(
        "fit_comfortable",
        READ,
        "Tamaño inicial",
        "Volver al tamaño con el que se abrió el documento (Ctrl+0)",
        "zoom predeterminado normal restablecer original cómodo",
    ),
    _f("fit_width", READ, "Ajustar al ancho", "La página ocupa todo el ancho", "zoom anchura"),
    _f(
        "fit_page", READ, "Ver página entera", "La página entera cabe en la ventana", "zoom ajustar"
    ),
    _f(
        "two_pages",
        READ,
        "Dos páginas",
        "Ver las páginas de dos en dos, como un libro abierto (no cambia el archivo)",
        "doble libro abierto lado a lado par impar vista pantalla ancha portada",
        toolbar=False,
    ),
    _f(
        "beside",
        READ,
        "Ver dos documentos",
        "Ver dos documentos a la vez, uno junto al otro",
        "dos pdf documentos lado a lado al lado izquierda derecha dividir partir pantalla comparar "
        "a la vez tema ley",
    ),
    _f(
        "rotate_view",
        READ,
        "Girar vista",
        "Girar las páginas para leerlas del derecho (no cambia el archivo)",
        "rotar voltear tumbado",
        # Task R.11: in the menu Ver (and Ctrl+R), to make room for «Traducir».
        toolbar=False,
    ),
    _f(
        "reading_mode",
        READ,
        "Modo lectura",
        "Papel en tono cálido (sepia) para leer muchas horas; no cambia el archivo",
        "sepia noche descanso vista ojos papel color fondo",
    ),
    _f(
        "only_text",
        READ,
        "Ver solo el texto",
        "Leer el documento con la letra grande y en una sola columna, sin ir de "
        "un lado a otro; no cambia el archivo",
        "texto letra grande columna reajustar reflow lector inmersivo vista cansada lectura "
        "fuente tamaño baja visión",
    ),
    _f(
        "auto_scroll",
        READ,
        "Desplazamiento automático",
        "El documento baja solo mientras lees, a la velocidad que elijas",
        "bajar solo velocidad manos libres teleprompter partitura leer desplazar scroll",
    ),
    _f(
        "word_count",
        READ,
        "Contar palabras",
        "Palabras, caracteres y tiempo de lectura de lo seleccionado, de la página y de todo "
        "el documento",
        "número palabras caracteres letras párrafos contar recuento extensión tiempo lectura",
    ),
    _f("fullscreen", READ, "Pantalla completa", "Ver solo el documento (F11)", "completa entera"),
    _f(
        "go_to_page",
        READ,
        "Ir a página",
        "Saltar a un número de página",
        "número saltar",
        toolbar=False,
    ),
    _f(
        "properties",
        READ,
        "Propiedades del documento",
        "Título, autor, versión, tamaño de página, letras y protección del PDF; "
        "cambiar el título y el autor",
        "información detalles metadatos título autor versión tamaño letras fuentes "
        "seguridad permisos",
        toolbar=False,
    ),
    _f(
        "reopen_tab",
        READ,
        "Volver a abrir la pestaña cerrada",
        "Abrir otra vez el último documento que se cerró, en la página donde estaba",
        "reabrir recuperar pestaña cerrada sin querer deshacer cerrar",
        toolbar=False,
    ),
    _f(
        "go_back",
        READ,
        "Volver a donde estabas",
        "Regresar al sitio que leías antes de seguir un enlace, el índice o una búsqueda",
        "atrás anterior regresar volver enlace salto vista página anterior historial",
        toolbar=False,
    ),
    _f(
        "go_forward",
        READ,
        "Ir adelante otra vez",
        "Después de «Volver a donde estabas», ir de nuevo al sitio del que volviste",
        "adelante siguiente enlace salto vista historial",
        toolbar=False,
    ),
    _f("outline", READ, "Índice", "Ver los apartados del documento y saltar a ellos", "esquema"),
    _f("thumbnails", READ, "Miniaturas", "Ver todas las páginas en pequeño", "páginas vista"),
    _f(
        "layers",
        READ,
        "Capas",
        "Ver u ocultar las capas de un plano o un mapa (instalaciones, muebles, cotas…)",
        "capa ocultar mostrar activar desactivar plano mapa autocad cad nivel ocg",
    ),
    _f(
        "save",
        READ,
        "Guardar",
        "Guardar los cambios en el mismo archivo (Ctrl+S)",
        "grabar salvar cambios archivo",
    ),
    _f(
        "save_as",
        READ,
        "Guardar como",
        "Guardar una copia con otro nombre o en otra carpeta (Ctrl+Mayús+S)",
        "grabar salvar copia nombre duplicar",
    ),
    _f("print", READ, "Imprimir", "Imprimir el documento o unas páginas", "impresora papel"),
    _f(
        "print_poster",
        READ,
        "Imprimir en póster",
        "Imprimir una página grande (un plano, un cartel) en varias hojas para pegarlas",
        "cartel mural plano mapa grande a3 a2 a1 a0 varias hojas pegar trozos mosaico ampliar "
        "tamaño real",
    ),
    _f(
        "email",
        READ,
        "Enviar por correo",
        "Abrir un correo nuevo con el documento adjunto",
        "email e-mail mail correo electrónico mandar adjuntar compartir gmail outlook "
        "hotmail thunderbird yahoo",
    ),
    # Anotar
    _f("undo", STUDY, "Deshacer", "Quitar el último cambio (Ctrl+Z)", "atrás quitar volver error"),
    _f("redo", STUDY, "Rehacer", "Volver a poner el cambio deshecho (Ctrl+Y)", "adelante repetir"),
    _f("highlight", STUDY, "Resaltar", "Marcar texto con rotulador", "fosforito marcar color"),
    _f("underline", STUDY, "Subrayar", "Poner una línea debajo del texto", "línea marcar"),
    _f(
        "squiggly",
        STUDY,
        "Subrayado ondulado",
        "Poner una línea ondulada, como la que señala una falta",
        "línea ondas marcar falta error zigzag",
    ),
    _f("strikeout", STUDY, "Tachar", "Tachar texto", "línea eliminar marcar"),
    _f("note", STUDY, "Nota", "Pegar una nota adhesiva en la página", "comentario apunte post-it"),
    _f("text_box", STUDY, "Cuadro de texto", "Escribir texto sobre la página", "escribir apunte"),
    _f(
        "callout",
        STUDY,
        "Globo con flecha",
        "Un texto en un recuadro, con una flecha que señala lo que comenta",
        "llamada callout bocadillo señalar indicar apuntar flecha texto comentario",
    ),
    _f("draw", STUDY, "Dibujar", "Dibujar a mano alzada", "lápiz bolígrafo trazo"),
    _f(
        "shapes",
        STUDY,
        "Formas",
        "Añadir flechas, líneas, recuadros y óvalos",
        "rectángulo círculo",
    ),
    _f(
        "measure",
        STUDY,
        "Medir",
        "Medir distancias, perímetros y superficies de un plano, a su escala",
        "escala metros distancia longitud perímetro superficie área metros cuadrados cota "
        "acotar regla plano obra reforma arquitecto",
    ),
    _f("eraser", STUDY, "Borrador", "Borrar dibujos y anotaciones", "goma eliminar quitar"),
    _f(
        "hide_annotations",
        STUDY,
        "Ocultar o mostrar anotaciones",
        "Ver el documento limpio, sin subrayados, notas ni dibujos; no se borra nada",
        "mostrar esconder limpio ver quitar original",
    ),
    _f(
        "bookmark",
        STUDY,
        "Marcador",
        "Guardar el sitio que lees para volver con un clic; sale en el Índice (Ctrl+M)",
        "favorito señal marcar página volver artículo clave",
    ),
    _f(
        "go_to_article",
        STUDY,
        "Ir a apartado",
        "Saltar a un apartado, capítulo o artículo escribiendo su número («3.2», «capítulo II»)",
        "saltar número apartado capítulo título sección artículo disposición ley boe tema",
    ),
    _f(
        "ocr",
        STUDY,
        "Reconocer texto",
        "Leer el texto de las páginas escaneadas para poder buscar, subrayar y copiar",
        "ocr escaneado foto imagen",
    ),
    _f(
        "ocr_again",
        STUDY,
        "Volver a reconocer texto",
        "Rehacer el texto de páginas escaneadas que se buscan mal o tienen fallos",
        "ocr escaneado repetir rehacer otra vez mal",
        toolbar=False,
    ),
    _f(
        "annotations",
        STUDY,
        "Anotaciones",
        "Lista de todos tus subrayados, notas y dibujos; por colores, y salta a cada uno",
        "panel resumen lista subrayados notas colores filtrar",
    ),
    _f(
        "review",
        STUDY,
        "Modo repaso",
        "Tapar lo resaltado y subrayado para intentar recordarlo; un clic lo destapa",
        "repasar estudiar memorizar tapar ocultar recordar examen",
    ),
    _f(
        "add_image",
        STUDY,
        "Poner imagen",
        "Poner una foto, una captura o un dibujo en la página, y moverlo o cambiar su tamaño",
        "añadir insertar imagen foto fotografía captura logo logotipo dibujo pegar arrastrar "
        "png jpg",
    ),
    _f(
        "link",
        STUDY,
        "Enlazar a…",
        "Unas palabras que llevan a una web, a un correo, a otra página o a otro documento",
        "enlace enlazar vincular web internet correo página otro documento artículo ley ir a "
        "remitir referencia hipervínculo url link",
    ),
    _f(
        "library",
        STUDY,
        "Carpeta de documentos",
        "Todos los documentos de una carpeta: buscar en todos a la vez y cuánto llevas de cada uno",
        "carpeta documentos biblioteca temario temas buscar en todos progreso leído repasado",
    ),
    _f(
        "summary",
        STUDY,
        "Exportar resumen",
        "Sacar en PDF o en Word todo lo subrayado y anotado, página a página",
        "resumen exportar subrayados notas apuntes word docx pdf imprimir",
    ),
    _f(
        "clean_copy",
        STUDY,
        "Copia sin anotaciones",
        "Guardar una copia limpia, sin tus subrayados, notas ni dibujos, para pasarla a "
        "otra persona; tu documento no cambia",
        "limpio limpia original quitar borrar eliminar anotaciones subrayados notas "
        "dibujos compartir pasar enviar mandar temario copia sin marcas apuntes",
    ),
    _f(
        "margins",
        STUDY,
        "Añadir margen",
        "Añadir espacio en blanco para apuntes",
        "márgenes ampliar",
    ),
    _f(
        "insert_sheet",
        STUDY,
        "Insertar hoja",
        "Añadir una hoja en blanco, de rayas o cuadriculada",
        "página rayas cuadrícula",
    ),
    # Rellenar y firmar
    _f(
        "fill_form",
        FILL,
        "Rellenar campos",
        "Escribir en los campos de un formulario, marcar casillas y elegir (Tab: el siguiente)",
        "formulario rellenar campos casilla solicitud impreso instancia",
    ),
    _f(
        "clear_form",
        FILL,
        "Vaciar el formulario",
        "Dejar en blanco todos los campos del formulario, para volver a empezar",
        "vaciar limpiar borrar quitar reiniciar restablecer campos datos formulario blanco",
    ),
    _f(
        "export_form",
        FILL,
        "Guardar los datos",
        "Guardar aparte lo que hay escrito en el formulario: en Excel, CSV, FDF o XFDF",
        "sacar exportar extraer datos campos formulario excel csv fdf xfdf tabla",
    ),
    _f(
        "import_form",
        FILL,
        "Traer datos",
        "Rellenar el formulario con los datos de un archivo: Excel, CSV, FDF, XFDF u otro PDF",
        "meter importar cargar poner datos campos formulario excel csv fdf xfdf pdf relleno",
    ),
    _f(
        "create_form",
        FILL,
        "Crear formulario",
        "Convertir un PDF en un formulario que se rellena: cajas para escribir, casillas, "
        "opciones, listas, fechas y huecos para firmar",
        "formulario crear campos añadir poner diseñar preparar plantilla rellenable "
        "interactivo editable casilla opción lista desplegable fecha firma acroform hacer "
        "convertir escaneado impreso modelo huecos detectar",
    ),
    _f(
        "type_text",
        FILL,
        "Escribir",
        "Escribir en cualquier parte, también en documentos escaneados o sin campos",
        "texto escribir encima rellenar escaneado sin campos datos",
    ),
    _f(
        "my_data",
        FILL,
        "Mis datos",
        "Poner tu nombre, DNI o dirección, o los de tu empresa, con un clic",
        "mis datos personales nombre dni nie dirección teléfono correo rellenar empresa "
        "cif razón social iban cuenta representante perfil",
    ),
    _f(
        "my_data_edit",
        FILL,
        "Editar mis datos",
        "Cambiar tus datos o añadir los de una empresa (CIF, IBAN, representante)",
        "mis datos personales editar cambiar perfil empresa añadir cif iban",
        toolbar=False,
    ),
    _f(
        "fill_series",
        FILL,
        "Rellenar en serie",
        "Un PDF relleno por cada fila de una tabla de Excel: cartas, formularios, recibos",
        "serie lote masivo combinar correspondencia tabla excel csv lista clientes "
        "trabajadores muchos plantilla carta circular",
    ),
    _f(
        "stamps",
        FILL,
        "Sellos",
        "Marcas rápidas: ✓, ✗, fecha, «Recibido», sellos propios y de empresa",
        "marca casilla sello empresa recibido",
    ),
    _f(
        "company_stamp",
        FILL,
        "Sello de empresa",
        "Guardar el sello de tinta o el logotipo de tu empresa y ponerlo con un clic",
        "sello empresa logotipo logo tampón tinta imagen cuño membrete",
        toolbar=False,
    ),
    _f(
        "received",
        FILL,
        "Recibido con número de entrada",
        "Poner «Recibido» con la fecha, la hora y el número de entrada",
        "recibido registro entrada número fecha hora sello cuño acuse",
        toolbar=False,
    ),
    _f("sign_drawn", FILL, "Firmar", "Poner tu firma manuscrita guardada", "firma rúbrica"),
    _f(
        "initials_everywhere",
        FILL,
        "Iniciales en todas las páginas",
        "Poner tus iniciales en el mismo sitio de todas las páginas, con un clic",
        "iniciales rubricar todas hojas páginas firma contrato",
        toolbar=False,
    ),
    _f(
        "my_signature",
        FILL,
        "Mi firma e iniciales",
        "Crear o cambiar tu firma guardada: dibujándola, escribiendo tu nombre o con una foto",
        "firma rúbrica iniciales crear dibujar foto imagen guardar",
        toolbar=False,
    ),
    _f(
        "sign_certificate",
        FILL,
        "Firmar con certificado",
        "Firma con validez legal: certificado digital, FNMT o DNIe",
        "firmar firma digital electrónica",
    ),
    _f(
        "sign_close",
        FILL,
        "Firmar y cerrar",
        "Firmar con certificado y que no se permita ningún cambio después, ni otra firma",
        "firmar cerrar bloquear certificar sellar lacre final definitivo cambios docmdp",
    ),
    _f(
        "sign_many",
        FILL,
        "Firmar varios documentos",
        "Firmar con certificado muchos documentos de una vez, poniendo el PIN una sola vez",
        "firmar lote varios muchos documentos certificado digital todos",
        toolbar=False,
    ),
    _f(
        "check_signatures",
        FILL,
        "Comprobar firmas",
        "Ver quién ha firmado y si es válido",
        "firma firmar verificar validar",
    ),
    # Organizar
    _f(
        "pages",
        ORGANIZE,
        "Ordenar páginas",
        "Cambiar el orden arrastrando las páginas",
        "reordenar",
    ),
    _f("rotate", ORGANIZE, "Rotar", "Girar páginas", "girar voltear"),
    _f(
        "crop_pages",
        ORGANIZE,
        "Recortar páginas",
        "Quitar los márgenes blancos o el borde negro de un escaneo; se ve igual en todos "
        "los lectores",
        "recortar márgenes bordes cortar cuadro escaneo blanco negro zona visible",
    ),
    _f(
        "remove_blank_pages",
        ORGANIZE,
        "Quitar páginas en blanco",
        "Buscar las hojas en blanco de un escaneo y quitarlas de una vez",
        "blanco vacías vacía escaneo eliminar borrar hojas sobrantes",
    ),
    _f(
        "interleave_pages",
        ORGANIZE,
        "Intercalar caras escaneadas",
        "Ordenar un escaneo hecho por una cara: las de delante y las de detrás en su sitio; "
        "o dar la vuelta al orden",
        "intercalar caras delante detrás anverso reverso escáner una cara invertir orden "
        "al revés dar la vuelta",
    ),
    _f(
        "split_pages",
        ORGANIZE,
        "Partir páginas dobles",
        "Un libro escaneado abierto, con dos páginas en cada hoja, queda página a página",
        "dividir cortar mitad doble libro escaneado hoja dos páginas pliegue separar",
    ),
    _f(
        "duplicate_pages",
        ORGANIZE,
        "Duplicar páginas",
        "Poner una copia de las páginas elegidas justo detrás de ellas",
        "duplicar copia repetir página igual otra vez",
    ),
    _f(
        "copy_pages",
        ORGANIZE,
        "Copiar páginas",
        "Copiar páginas, con sus notas, para pegarlas en este documento o en otro abierto",
        "copiar páginas pasar llevar otro documento pestaña mover entre pdf",
    ),
    _f(
        "paste_pages",
        ORGANIZE,
        "Pegar páginas",
        "Poner aquí las páginas copiadas, aunque vengan de otro documento",
        "pegar páginas traer otro documento pestaña",
    ),
    _f(
        "edit_outline",
        ORGANIZE,
        "Cambiar el índice",
        "Añadir, renombrar, ordenar y quitar apartados del índice del PDF, o hacerle uno si no "
        "tiene",
        "índice apartados capítulos tabla de contenidos sumario crear hacer poner esquema "
        "marcadores bookmarks títulos",
    ),
    _f(
        "replace_pages",
        ORGANIZE,
        "Sustituir páginas",
        "Cambiar unas páginas por las de otro PDF, como una hoja firmada y escaneada",
        "reemplazar cambiar cambio sustituir página firmada escaneada anexo nueva versión",
    ),
    _f(
        "resize_pages",
        ORGANIZE,
        "Cambiar el tamaño de las páginas",
        "Dejar todas las páginas en A4 (o A3, A5, Carta, Legal), sin deformarlas",
        "tamaño papel a4 a3 a5 carta legal escalar ajustar reducir ampliar hoja igual",
    ),
    _f(
        "delete_pages",
        ORGANIZE,
        "Eliminar páginas",
        "Quitar páginas del documento",
        "borrar quitar",
    ),
    _f(
        "insert_pages",
        ORGANIZE,
        "Insertar páginas",
        "Añadir páginas de otro PDF o imágenes",
        "añadir meter imagen foto pdf páginas",
    ),
    _f(
        "page_marks",
        ORGANIZE,
        "Números y marca de agua",
        "Numerar las páginas, poner encabezado y pie, una marca de agua como «COPIA» o tu "
        "logotipo, o un color de fondo",
        "numerar número de página paginar encabezado pie de página cabecera marca de agua "
        "copia borrador confidencial original anulado sello fondo logotipo imagen membrete "
        "color expediente foliar",
    ),
    _f(
        "attachments",
        ORGANIZE,
        "Adjuntos",
        "Ver, abrir y guardar los archivos que van dentro del PDF, o añadir otros",
        "adjunto adjuntos archivo dentro anexo clip factura electrónica xml facturae "
        "factur-x zugferd incrustado embebido portafolio extraer sacar guardar añadir meter",
    ),
    _f(
        "merge",
        ORGANIZE,
        "Unir",
        "Juntar en un PDF varios documentos: PDF, Word, fotos…",
        "juntar combinar fusionar varios en uno",
    ),
    _f(
        "split",
        ORGANIZE,
        "Dividir",
        "Separar el documento en varios: por páginas, por tamaño o por el índice",
        "separar extraer partir tamaño megas",
    ),
    _f(
        "extract_pages",
        ORGANIZE,
        "Extraer páginas",
        "Sacar las páginas elegidas a un documento nuevo",
        "sacar copiar separar páginas nuevo",
    ),
    _f(
        "new_document",
        ORGANIZE,
        "Nuevo PDF en blanco",
        "Empezar un documento vacío, con una hoja lisa, de rayas o cuadriculada",
        "nuevo crear blanco vacío hoja rayas cuadriculada cuaderno apuntes",
    ),
    _f(
        "photo_to_pdf",
        ORGANIZE,
        "De foto a PDF",
        "Convertir fotos de documentos en un PDF que parece escaneado",
        "escanear escáner foto móvil cámara imagen enderezar recortar",
    ),
    _f(
        "scan",
        ORGANIZE,
        "Escanear",
        "Escanear hojas desde el escáner o la impresora multifunción a un PDF",
        "escáner scanner impresora multifunción alimentador doble cara digitalizar wia papel",
    ),
    _f(
        "export",
        ORGANIZE,
        "Exportar",
        "Guardar páginas como imagen, como texto, como Word, como PowerPoint o sus tablas en Excel",
        "imagen png jpg texto txt word powerpoint",
    ),
    _f(
        "edit_text",
        ORGANIZE,
        "Editar texto",
        "Cambiar, borrar o mover el texto del propio documento, también en páginas escaneadas",
        "editar pdf cambiar modificar corregir texto original párrafo palabra frase errata "
        "error sustituir reemplazar borrar quitar eliminar mover escribir word negrita "
        "cursiva tamaño color letra tipo de letra fuente alinear centrar justificar interlineado "
        "escaneado foto imagen",
    ),
    _f(
        "replace",
        ORGANIZE,
        "Buscar y reemplazar",
        "Cambiar una palabra o un nombre por otro en todo el documento",
        "buscar reemplazar sustituir cambiar todo nombre palabra todas partes sitios editar texto",
    ),
    _f(
        "to_word",
        ORGANIZE,
        "Pasar a Word",
        "Convertir el PDF en un documento de Word que se puede editar",
        "word docx convertir editar editable office documento cambiar texto exportar "
        "libreoffice writer",
    ),
    _f(
        "to_powerpoint",
        ORGANIZE,
        "Pasar a PowerPoint",
        "Convertir el PDF en una presentación de PowerPoint que se puede editar",
        "powerpoint ppt pptx presentación diapositivas transparencias convertir editar editable "
        "office exportar libreoffice impress",
    ),
    _f(
        "to_excel",
        ORGANIZE,
        "Pasar tablas a Excel",
        "Sacar las tablas del PDF a un libro de Excel, con sus números listos para sumar",
        "excel xlsx tabla tablas hoja de cálculo números sumar columnas filas extracto banco "
        "libreoffice calc csv",
    ),
    _f(
        "extract_images",
        ORGANIZE,
        "Sacar las imágenes",
        "Guardar en una carpeta las fotos e imágenes que lleva el documento, con su calidad",
        "extraer imagen imágenes foto fotos fotografía logotipo logo sacar guardar bajar "
        "descargar jpg png original calidad",
    ),
    _f(
        "many_files",
        ORGANIZE,
        "Varios archivos a la vez",
        "Comprimir, convertir o reconocer el texto de muchos archivos o de una carpeta entera",
        "lote muchos varios archivos documentos carpeta entera todos masivo comprimir convertir "
        "reconocer pdf word excel imágenes",
    ),
    _f(
        "task_list",
        ORGANIZE,
        "Varias tareas seguidas",
        "Hacer varias cosas de una vez con un archivo o con una carpeta entera: reconocer, "
        "numerar, comprimir…",
        "lista pasos tareas seguidas automatizar automático repetir macro acción carpeta lote "
        "reconocer numerar comprimir contraseña word",
    ),
    _f(
        "edit_images",
        ORGANIZE,
        "Editar imágenes",
        "Mover, cambiar de tamaño, quitar o sustituir una imagen del propio documento",
        "imagen imágenes foto logotipo logo mover quitar borrar sustituir reemplazar cambiar "
        "tamaño editar",
    ),
    _f(
        "edit_shapes",
        ORGANIZE,
        "Editar líneas y recuadros",
        "Mover, alargar, borrar o cambiar de color las líneas, recuadros y tablas del documento",
        "línea líneas recuadro recuadros caja borde bordes marco tabla cuadrícula raya rayas "
        "subrayado fondo color grosor mover quitar borrar alargar vector dibujo editar",
    ),
    _f(
        "redact",
        ORGANIZE,
        "Tapar datos",
        "Borrar datos para siempre antes de enviar",
        "ocultar censurar",
    ),
    _f(
        "find_data",
        ORGANIZE,
        "Buscar y tapar datos",
        "Encontrar los DNI, teléfonos, correos, cuentas y tarjetas del documento, revisarlos "
        "y taparlos",
        "personales nif nie cif iban seguridad social email ocultar censurar anonimizar protección",
    ),
    _f(
        "prepare_send",
        ORGANIZE,
        "Preparar para enviar",
        "Una copia lista para una sede electrónica o el correo",
        "enviar sede electrónica registro administración subir adjuntar correo aplanar "
        "fijar formulario datos ocultos metadatos autor tamaño máximo limpiar "
        "pdf/a pdfa archivar lexnet juzgado",
    ),
    _f(
        "compress",
        ORGANIZE,
        "Comprimir",
        "Una copia del documento que ocupa menos",
        "reducir tamaño peso enviar correo",
    ),
    _f(
        "password",
        ORGANIZE,
        "Contraseña",
        "Una copia con contraseña, sin la que tiene, o que no deje imprimir ni copiar",
        "proteger clave cifrar quitar cambiar impedir imprimir copiar permisos restringir",
    ),
    _f("compare", ORGANIZE, "Comparar", "Ver qué ha cambiado entre dos versiones", "diferencias"),
]


# Functions that begin a new group in the tool bar of their mode (a thin line
# is drawn before them), so related tools stay together.
GROUP_STARTS = frozenset(
    {
        "more_study",
        "convert",
        "more_organize",
        "zoom_in",
        "reading_mode",
        "outline",
        "save",
        "highlight",
        "note",
        "hide_annotations",
        "bookmark",
        "annotations",
        "margins",
        "sign_drawn",
        "merge",
        "new_document",
        "photo_to_pdf",
        "edit_text",
        "compare",
    }
)


# Task R.3h (G10): the bars of Anotar and Organizar fit on a laptop (1280
# wide) by putting the less used functions in the menu of a button, as Word
# and Acrobat do. They keep their key, their help and the finder (Ctrl+K).
SHORT_NAMES = {
    "text_box": QT_TRANSLATE_NOOP("Features", "Texto"),
    "review": QT_TRANSLATE_NOOP("Features", "Repaso"),
    "pages": QT_TRANSLATE_NOOP("Features", "Ordenar"),
    "crop_pages": QT_TRANSLATE_NOOP("Features", "Recortar"),
    "delete_pages": QT_TRANSLATE_NOOP("Features", "Eliminar"),
    "insert_pages": QT_TRANSLATE_NOOP("Features", "Insertar"),
    "page_marks": QT_TRANSLATE_NOOP("Features", "Números"),
    # Task R.10: room in Leer for «Correo» beside «Imprimir».
    "snapshot": QT_TRANSLATE_NOOP("Features", "Capturar"),
    "fit_page": QT_TRANSLATE_NOOP("Features", "Página entera"),
    "email": QT_TRANSLATE_NOOP("Features", "Correo"),
    "read_aloud": QT_TRANSLATE_NOOP("Features", "En voz alta"),
    "add_image": QT_TRANSLATE_NOOP("Features", "Imagen"),
    "extract_pages": QT_TRANSLATE_NOOP("Features", "Extraer"),
}


@dataclass(frozen=True)
class Group:
    """A button of the bar that only opens a menu of functions."""

    id: str
    mode: Mode
    name: str
    description: str
    icon: str = ""  # its own name if ""


GROUPS = {
    group.id: group
    for group in (
        Group(
            "two_views",
            READ,
            QT_TRANSLATE_NOOP("Features", "Ver dos"),
            QT_TRANSLATE_NOOP("Features", "Dos documentos a la vez, o las páginas de dos en dos"),
            "beside",
        ),
        Group(
            "more_study",
            STUDY,
            QT_TRANSLATE_NOOP("Features", "Más"),
            QT_TRANSLATE_NOOP(
                "Features",
                "Ver al lado, ver solo el texto, leer en voz alta, contar palabras, medir, "
                "enlazar, carpeta de documentos, márgenes y hojas",
            ),
            "more_tools",
        ),
        Group(
            "protect",
            FILL,
            QT_TRANSLATE_NOOP("Features", "Proteger"),
            QT_TRANSLATE_NOOP(
                "Features", "Tapar datos, poner contraseña y preparar el documento para enviarlo"
            ),
            "password",
        ),
        Group(
            "convert",
            ORGANIZE,
            QT_TRANSLATE_NOOP("Features", "Convertir"),
            QT_TRANSLATE_NOOP(
                "Features",
                "PDF en blanco, de foto a PDF, escanear, exportar y pasar a Word, PowerPoint "
                "o Excel",
            ),
        ),
        Group(
            "more_organize",
            ORGANIZE,
            QT_TRANSLATE_NOOP("Features", "Más"),
            QT_TRANSLATE_NOOP("Features", "Índice, adjuntos, comprimir y contraseña"),
            "more_tools",
        ),
    )
}

# Functions wanted in the middle of other work: in that menu too.
# (Studying with two documents, with big letters, or listening to go over it;
# how long what one is reading is; and how much what a plan shows measures.)
ALSO_IN_MENU = {
    "beside": "more_study",
    "only_text": "more_study",
    "read_aloud": "more_study",
    "word_count": "more_study",
    "measure": "more_study",
    "ocr": "convert",
    # Whoever fills and signs a document is often about to send it.
    "redact": "protect",
    "find_data": "protect",
    "password": "protect",
    "prepare_send": "protect",
}

# Always in sight, in every mode, at the side of «Menú» (audit V.18): whoever
# fills a form or moves pages makes mistakes too.
QUICK = ("save", "undo", "redo")

IN_MENU = {
    "squiggly": "underline",
    "callout": "text_box",
    "measure": "shapes",
    "layers": "thumbnails",
    "print_poster": "print",
    "edit_images": "edit_text",
    "edit_shapes": "edit_text",
    "replace": "edit_text",
    "find_data": "redact",
    "sign_close": "sign_certificate",
    "sign_many": "sign_certificate",
    "clear_form": "fill_form",
    "export_form": "fill_form",
    "import_form": "fill_form",
    "resize_pages": "crop_pages",
    "remove_blank_pages": "delete_pages",
    "interleave_pages": "pages",
    "split_pages": "pages",
    "duplicate_pages": "pages",
    "copy_pages": "pages",
    "paste_pages": "pages",
    "replace_pages": "insert_pages",
    "hide_annotations": "annotations",
    "summary": "annotations",
    "clean_copy": "annotations",
    "fit_comfortable": "fit_width",
    "fit_page": "fit_width",
    "only_text": "reading_mode",
    "auto_scroll": "reading_mode",
    "word_count": "reading_mode",
    "beside": "two_views",
    "two_pages": "two_views",
    "link": "more_study",
    "library": "more_study",
    "margins": "more_study",
    "insert_sheet": "more_study",
    "new_document": "convert",
    "photo_to_pdf": "convert",
    "scan": "convert",
    "export": "convert",
    "to_word": "convert",
    "to_powerpoint": "convert",
    "to_excel": "convert",
    "extract_images": "convert",
    "many_files": "convert",
    "task_list": "convert",
    "edit_outline": "more_organize",
    "attachments": "more_organize",
    "compress": "more_organize",
    "password": "more_organize",
}

FEATURES = [
    replace(
        feature,
        short=SHORT_NAMES.get(feature.id, ""),
        menu=IN_MENU.get(feature.id, ""),
        toolbar=feature.toolbar
        and feature.id not in IN_MENU
        and (feature.id not in QUICK or feature.mode is READ),
    )
    for feature in FEATURES
]


def menu_name(feature: Feature) -> str:
    """The name of the button whose menu has ``feature`` ("" if it has its own)."""
    if feature.menu in GROUPS:
        return GROUPS[feature.menu].name
    host = next((item for item in FEATURES if item.id == feature.menu), None)
    return host.name if host is not None else ""


def features_of(mode: Mode) -> list[Feature]:
    """The functions with a button on the tool bar of a mode."""
    return [feature for feature in FEATURES if feature.mode is mode and feature.toolbar]


def search_features(query: str, features: list[Feature] | None = None) -> list[Feature]:
    """Find functions by what the user typed, ignoring accents and capitals.

    A function is found by what people call it («firmar pdf», «jpg a pdf», in
    ``everyday``), or when every typed word that matters is in its name, its
    description, its keywords or its mode. A known request comes first, then
    the matches in the name. If a long request finds nothing, the known ones
    are tried again without one of its words.
    """
    candidates = FEATURES if features is None else features
    if not query.split():
        return list(candidates)
    return _find_features(query, candidates) or everyday.nearly(query, candidates)


# «Menú → Herramientas»: every function that changes or reads the document, by
# what one wants to do, whatever the mode (audit V.18: nothing in one place
# only). "-" draws a line. What Archivo, Editar and Ver have is not repeated,
# except what one would look for here.
TOOL_MENUS = (
    (
        QT_TRANSLATE_NOOP("Features", "&Leer y estudiar"),
        (
            "read_aloud",
            "translate",
            "only_text",
            "snapshot",
            "-",
            "outline",
            "thumbnails",
            "annotations",
            "go_to_article",
            "-",
            "review",
            "summary",
            "library",
        ),
    ),
    (
        QT_TRANSLATE_NOOP("Features", "&Anotar"),
        (
            "highlight",
            "underline",
            "squiggly",
            "strikeout",
            "-",
            "note",
            "text_box",
            "callout",
            "draw",
            "shapes",
            "measure",
            "eraser",
            "-",
            "add_image",
            "link",
            "margins",
            "insert_sheet",
        ),
    ),
    (
        QT_TRANSLATE_NOOP("Features", "&Rellenar"),
        (
            "fill_form",
            "type_text",
            "my_data",
            "my_data_edit",
            "fill_series",
            "-",
            "clear_form",
            "export_form",
            "import_form",
            "-",
            "create_form",
        ),
    ),
    (
        QT_TRANSLATE_NOOP("Features", "&Firmar y sellar"),
        (
            "sign_drawn",
            "my_signature",
            "initials_everywhere",
            "-",
            "sign_certificate",
            "sign_close",
            "sign_many",
            "check_signatures",
            "-",
            "stamps",
            "company_stamp",
            "received",
        ),
    ),
    (
        QT_TRANSLATE_NOOP("Features", "&Páginas"),
        (
            "pages",
            "rotate",
            "crop_pages",
            "resize_pages",
            "split_pages",
            "-",
            "insert_pages",
            "replace_pages",
            "duplicate_pages",
            "copy_pages",
            "paste_pages",
            "-",
            "delete_pages",
            "remove_blank_pages",
            "interleave_pages",
            "-",
            "page_marks",
        ),
    ),
    (
        QT_TRANSLATE_NOOP("Features", "&Unir, dividir y comparar"),
        ("merge", "split", "extract_pages", "-", "compare", "-", "edit_outline", "attachments"),
    ),
    (
        QT_TRANSLATE_NOOP("Features", "&Cambiar el contenido"),
        ("edit_text", "replace", "edit_images", "edit_shapes", "-", "ocr", "ocr_again"),
    ),
    (
        QT_TRANSLATE_NOOP("Features", "C&onvertir y exportar"),
        (
            "to_word",
            "to_powerpoint",
            "to_excel",
            "export",
            "extract_images",
            "-",
            "photo_to_pdf",
            "scan",
            "-",
            "many_files",
            "task_list",
        ),
    ),
    (
        QT_TRANSLATE_NOOP("Features", "Prote&ger y enviar"),
        ("redact", "find_data", "password", "-", "prepare_send", "compress", "clean_copy"),
    ),
)


def _find_features(query: str, candidates: list[Feature]) -> list[Feature]:
    words = normalize_for_search(everyday.words_that_matter(query)).split()
    typed = " ".join(normalize_for_search(query).split())
    scored = []
    for position, feature in enumerate(candidates):
        asked = everyday.fit(feature.id, query)
        name = normalize_for_search(translate(feature.name))
        keywords = translate(feature.keywords) if feature.keywords else ""
        details = normalize_for_search(f"{translate(feature.description)} {keywords}")
        mode = mode_words(feature.mode)
        named = all(word in name or word in details or word in mode for word in words)
        if asked == plain_words.EXACT:
            rank = 0
        elif named and name.startswith(words[0]):
            rank = 1
        elif named and any(part.startswith(words[0]) for part in name.split()):
            rank = 2
        elif all(word in name for word in words):
            rank = 3
        elif asked == plain_words.CLOSE:
            rank = 4
        elif all(word in name or word in details for word in words):
            rank = 5
        elif named:
            rank = 6  # found only through the name of its mode
        else:
            continue
        # («pdf en blanco» is «Nuevo PDF en blanco» before «Quitar páginas en blanco».)
        scored.append((rank, typed not in name, position, feature))
    return [feature for *_, feature in sorted(scored, key=lambda item: item[:3])]
