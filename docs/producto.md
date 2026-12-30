# Papiro PDF: cómo es el producto

Las secciones 4 a 7 de las instrucciones del proyecto (`CLAUDE.md`), con su número de siempre: interfaz, guardado,
funciones y tecnología. Valen igual que el `CLAUDE.md`; están aparte para que se lean cuando la tarea las toca.

## 4. Interfaz: modos de trabajo
La interfaz no debe parecer la cabina de una nave espacial. Se organiza en **modos**,
y cada modo muestra solo sus herramientas:
- **Leer:** solo el documento y lo básico (buscar, zoom, índice). Por defecto.
- **Anotar** (antes «Estudiar»): subrayar, colores, notas, dibujo, márgenes,
  hojas en blanco, marcadores, panel de anotaciones, modo repaso, carpeta de
  documentos (antes «Biblioteca del temario»).
- **Rellenar y firmar:** campos, texto, datos guardados, sellos, firma manuscrita,
  firma con certificado.
- **Organizar:** páginas, unir, dividir, convertir, tapar datos, exportar.

Reglas:
- Botones que se encienden y se apagan (tarea R.15): si se nombran por lo que son
  (un panel, un modo, una forma de ver: «Miniaturas», «Modo repaso») se quedan
  hundidos, con marca en los menús, mientras están puestos; si se nombran con un
  verbo que va en un sentido («Ocultar anotaciones»), cambian el nombre a lo que
  harán al pulsarlos («Mostrar anotaciones»). Como Word, Adobe y Edge.
- Cambiar de modo con un clic (pestañas arriba) o un atajo (Ctrl+1…4). El programa
  recuerda el último modo usado en cada documento.
- **Guardar, Deshacer y Rehacer** están siempre a la vista arriba, junto a «Menú», en todos los
  modos (V.18). Los cuatro modos también: si falta sitio, antes se encogen la caja de buscar y
  «Funciones». Un aviso que no cabe en la barra de abajo se lee entero justo encima.
- **Nada en un solo sitio** (V.18, pedido por Julen el 27/12/2026): cada modo tiene en su barra lo
  suyo, y Menú → «Herramientas» tiene todas las funciones ordenadas por lo que se quiere hacer
  (`TOOL_MENUS` en `features.py`; una prueba falla si falta alguna). Elegir ahí lleva a su modo.
- Al cambiar de modo se conserva lo que se está escribiendo y se suelta la herramienta que no
  está en la barra nueva.
- **Buscador de funciones** (Ctrl+K): escribes "firmar", "unir", "rotar"… y aparece la
  función, esté en el modo que esté. Así nada queda escondido.
- **Ayuda dentro del programa** (F1): qué hace cada función y cómo se usa, con
  buscador y «Hazlo ahora». Toda función nueva lleva su página
  (`app/ui/help_topics.py`; una prueba lo comprueba).
  La ayuda y los consejos son para cualquier persona y cualquier documento,
  no pensados para un uso concreto como estudiar leyes (decidido por Julen el
  04/12/2026, tarea R.7c).
- Accesibilidad: botones grandes y con nombre (no solo iconos), descripción al pasar el
  ratón, todo usable con teclado, tamaño de la interfaz ajustable, buen contraste en
  modo claro y oscuro.
- Preparada para pantallas táctiles y lápiz (tabletas, Surface): botones con tamaño
  suficiente para el dedo.

## 5. Guardado, recuperación y versiones (obligatorio desde la Fase 2)
Dos cosas distintas que no se mezclan: **no perder trabajo** (lo hace el programa
solo, siempre) y **cambiar el PDF** (lo decide el usuario). Decidido el 12/11/2026.

1. **Diario de recuperación (al instante, invisible, siempre activo).** Archivo
   pequeño, aparte del PDF, en la carpeta de datos del programa. Cada cambio
   (subrayado, nota, texto, campo, página…) se apunta en el momento. Escritura
   segura: nunca queda a medias. No toca el PDF. Tras un apagón, un cuelgue o un
   cierre inesperado, al abrir el programa ofrece recuperar los cambios de cada
   documento, y vuelven las pestañas y la página donde se estaba (como Word).
   Cuando el PDF se guarda bien, esa parte se vacía.
2. **Guardar en el PDF lo decide el usuario (por defecto).**
   - Botones **Guardar** y **Guardar como** junto a Imprimir (Ctrl+S, Ctrl+Mayús+S).
     Guardar está apagado cuando no hay nada pendiente.
   - Al cerrar una pestaña o el programa con cambios pendientes, pregunta:
     **Guardar / No guardar / Cancelar**. Con varios documentos pendientes, una
     sola ventana con la lista y "Guardar todos".
   - **"No guardar" tampoco pierde nada al momento:** los cambios descartados se
     conservan unos días en el diario y se pueden recuperar ("Archivo → Recuperar
     cambios descartados"), por si se pulsó con prisa.
   - **"Volver a como estaba al abrirlo"**: descarta de una vez todos los cambios
     de la sesión.
3. **Ajustes de guardado** (con valores por defecto coherentes; nadie tiene que
   tocarlos):
   - "Al cerrar con cambios": *Preguntar* (por defecto) / *Guardar siempre* /
     *No guardar nunca sin que lo pida*.
   - "Guardar solo mientras trabajo": desactivado por defecto. Si se activa,
     guarda en el PDF tras un rato sin editar (30 segundos, ajustable) y al
     cambiar de pestaña. Nunca cada pocos segundos mientras se edita.
   - Cuántas versiones anteriores se conservan y cuánto espacio pueden ocupar.
   - Cuántos días se conservan los cambios descartados.
4. **Escritura segura del PDF.** Se escribe en un archivo temporal completo junto al
   original y luego se sustituye. Si falla (archivo bloqueado por otro programa,
   OneDrive/Dropbox sincronizando, sin permisos), no se pierde nada: los cambios
   siguen en el diario, se reintenta y se avisa.
5. **Versiones anteriores (red de seguridad).** La primera vez que se guarda un PDF
   en cada sesión se conserva una copia de cómo estaba. "Archivo → Versiones
   anteriores" permite ver y restaurar cualquiera. Así, si se guardó algo que no
   se quería, se puede volver.
6. **Avisos que salen siempre, con cualquier ajuste:**
   - el PDF está firmado: nunca se guarda solo. Al guardarlo, como hace Adobe,
     los cambios se añaden al final del archivo y las firmas siguen valiendo
     con notas, marcas y campos rellenados (sin aviso). Avisa cuando el cambio
     sí las invalida (márgenes, hojas añadidas, texto reconocido, marcadores);
   - hay cambios fuertes: borrar páginas, tapar datos, cambiar el texto original;
   - el archivo no se puede guardar en su sitio (adjunto de correo en carpeta
     temporal, solo lectura): ofrece "Guardar como";
   - otro programa ha cambiado el archivo mientras estaba abierto.
7. **Indicador visible:** siempre se ve el estado ("Guardado", "Guardando…",
   "Cambios sin guardar").
8. **Diseño interno:** cada cambio es una "orden" que sabe aplicarse, deshacerse y
   apuntarse en el diario. Deshacer/rehacer, diario y recuperación salen de esa misma
   pieza, no de tres sistemas separados.
9. **Pruebas obligatorias:** simular cierres a la fuerza a mitad de edición y a mitad
   de guardado, y comprobar que no se pierde nada ni se corrompe el PDF.

## 6. Funciones por fases
### Fase 1 – Lector
- Abrir PDF (menú, arrastrar y soltar, doble clic, "Abrir con…", programa predeterminado).
- **Pestañas** para tener varios PDFs abiertos; **al abrir el programa vuelven las
  pestañas de la última vez**, cada una en su página.
- Scroll continuo, miniaturas, ir a página, índice del documento.
- Zoom, ajustar a ancho/página, rotar, pantalla completa. El documento se abre a
  un tamaño cómodo de leer (ajustado al ancho, pero nunca más del 125 %). Abajo a
  la derecha, el tamaño en % con una barra para cambiarlo.
- **Buscador excelente:**
  - No distingue tildes ni mayúsculas: "articulo" encuentra "Artículo"; "camion",
    "CAMIÓN". **La ñ no es una n**: "año" no encuentra "ano".
  - Encuentra palabras partidas con guion al final de línea y frases que saltan de
    línea (muy habitual en el BOE).
  - Lista de resultados con la frase alrededor; resaltado de todos en la página;
    siguiente/anterior con Intro y Mayús+Intro o con las flechas abajo y arriba.
  - Opciones para palabra completa o coincidencia exacta.
- Seleccionar y copiar texto.
- Modo oscuro y modo lectura (tono sepia/cálido para leer muchas horas).
- **Leer en voz alta** (V.4, decidido por Julen el 27/12/2026): con las voces del ordenador, sin
  internet; se ve la frase y la palabra que se oye. Lee por columnas y se salta cabeceras, pies y
  números de página.
- **Ver solo el texto** (V.15): letra grande en una sola columna, con los colores de lectura; lo que
  se subraya ahí queda en el PDF. **Desplazamiento automático**, con velocidad y pausa. **Contar
  palabras** de lo seleccionado, de la página y del documento.
- Archivos recientes. Imprimir.
- **Instalador** y **versión portátil** (funciona sin instalar, por ejemplo en el
  ordenador del trabajo). La versión portátil guarda ajustes, diario y versiones
  junto al programa (carpeta `datos`), nunca en `%APPDATA%`. Formato: una carpeta
  en `.zip`, porque abre en menos de 1 segundo y un único `.exe` tarda casi 3.
- Páginas nítidas en pantallas con escala 125 %/150 %.
- **Aviso de nuevas versiones y actualización con un clic** (consulta GitHub
  Releases; desactivable). Al abrir, si hay versión nueva, avisa sin molestar y
  ofrece "Actualizar ahora": descarga la versión nueva, comprueba que la descarga
  está completa y es la publicada, la instala y reinicia el programa, que vuelve
  con las mismas pestañas. Nunca se actualiza sin que el usuario lo pida, y antes
  guarda lo pendiente. Funciona en la versión instalada y en la portátil (que
  conserva su carpeta `datos`). Si algo falla, sigue funcionando la versión que
  había. Requiere que el repositorio sea público (lo es).

### Fase 2 – Estudiar y anotar (prioridad principal)
Básico:
- Resaltar, subrayar y tachar texto seleccionándolo.
- **Todos los colores**: paleta rápida + selector de cualquier color, para subrayados,
  texto, notas, dibujos y formas. Grosor y opacidad ajustables.
- **Herramientas favoritas**: guardar combinaciones (p. ej. "rotulador amarillo fino",
  "bolígrafo rojo") en una barra rápida.
- Notas adhesivas, cuadros de texto (fuente, tamaño y color elegibles), flechas y
  formas, dibujo a mano alzada, borrador.
- **Lápiz y pantalla táctil**: presión del lápiz, ignorar la palma de la mano, el botón
  del lápiz borra, gestos de zoom y desplazamiento con los dedos.
- Seleccionar, mover, cambiar tamaño, copiar y borrar anotaciones fácilmente.
- Deshacer/rehacer ilimitado. Atajos de teclado para cada herramienta.
- **Mostrar/ocultar anotaciones** con un botón: ver el documento limpio o con todo lo
  propio. También al imprimir o exportar.

Para estudiar mejor:
- **Márgenes ampliables**: añadir espacio en blanco a los lados (o abajo) de una página
  o de todas, para escribir apuntes. Se guarda como PDF estándar.
- **Insertar hojas** en blanco, de rayas o cuadriculadas entre páginas, para esquemas.
- **Código de colores propio (opcional)**: no viene nada predefinido. Cada persona
  puede, si quiere, ponerle nombre a sus colores; si no, son simplemente colores.
- **Panel de anotaciones**: lista de todos los subrayados y notas del documento,
  filtrable por color, para saltar a cada uno.
- **Exportar resumen**: sacar todo lo subrayado y anotado a un documento de resumen.
- **Marcadores propios** para marcar artículos o páginas clave.
- **Saltar a un artículo, apartado o sección** escribiendo su número, en cualquier
  documento (leyes del BOE, temarios, contratos…).
- **Modo repaso**: tapar lo subrayado para intentar recordarlo; se destapa con un clic.
  Sin algoritmos ni programación de repasos.
- **Vista de dos documentos** lado a lado (p. ej. tema y ley).
- **Biblioteca del temario**: carpeta con todos los temas, búsqueda en todos a la vez
  (con las mismas reglas del buscador) y progreso por tema (leído / subrayado / repasado).
- **Enlaces entre documentos**: desde un texto o una nota, un enlace que abre otro
  PDF en el sitio exacto (p. ej. desde el tema 5, el artículo 14 de la Constitución).
  - Crear: seleccionar texto → clic derecho "Enlazar a…" → elegir documento (pestañas
    abiertas o biblioteca) → elegir destino escribiendo "art. 14" o yendo a la página
    y pulsando "Enlazar aquí".
  - Abrir: clic en el enlace → el destino se abre al lado (vista de dos documentos).
  - Se guarda como enlace PDF estándar a otro archivo (GoToR) con **ruta relativa**,
    para que funcione en cualquier ordenador con la misma estructura de carpetas.
  - Si el archivo se ha movido o renombrado: buscarlo en la biblioteca; si no aparece,
    preguntar "¿dónde está ahora?" y corregir de una vez todos los enlaces a él.
  - Si no existe (p. ej. el PDF se ha compartido sin el destino): aviso "documento no
    encontrado"; el subrayado y las notas se siguen viendo.
  - Limitación asumida: Adobe respeta estos enlaces; los navegadores (Edge, Chrome)
    suelen bloquearlos. El PDF sigue siendo válido en todos.
### Fase 2B – Documentos escaneados, OCR (fase fija, entre anotar y estudiar)
Muchos temarios son escaneados o traen un OCR de mala calidad. Todo lo de estudiar
(buscar, subrayar, saltar a artículo, modo repaso, resumen) depende del texto, así
que el OCR es una pieza central y se hace antes de las herramientas de estudio.
- Detectar páginas sin texto (escaneadas) y ofrecer "Reconocer texto" sin molestar.
- OCR en español (Tesseract, libre) que añade una capa de texto invisible: el PDF
  se ve igual y se guarda como PDF estándar (se puede buscar también en Adobe).
- En segundo plano, con progreso, cancelable, sin bloquear la lectura.
- Enderezar y limpiar la imagen antes de reconocer, para mejorar el resultado.
- Rehacer el OCR de PDFs que ya traen uno malo (todo o páginas concretas).
- El buscador y el subrayado se prueban con texto de OCR real, no solo con PDFs
  "limpios"; opción de búsqueda aproximada para fallos típicos (1/l, 0/O, rn/m).

### Fase 3 – Rellenar y firma manuscrita
- Rellenar formularios PDF (campos, casillas, desplegables) y escribir en PDFs sin campos.
- **Vaciar** un formulario, y **sacar o traer sus datos** en Excel, CSV, FDF y XFDF, o de otro
  PDF con el mismo formulario (tarea V.10). Las contraseñas nunca salen al archivo.
- **Mis datos**: guardar nombre, DNI, dirección, teléfono, correo… (solo en el ordenador)
  y ponerlos en un formulario con un clic. Con perfiles (tarea O.4): «Yo», otras
  personas y empresas (razón social, CIF, domicilio fiscal, IBAN, representante).
- **Sellos y marcas rápidas**: ✓, ✗, ●, fecha de hoy, "Recibido", sellos propios.
- **Firma guardada**: crear la firma una vez (dibujando, escribiendo el nombre o
  importando una imagen, quitando el fondo) y guardar también las iniciales.
- **Firmar con un clic**: se coloca la firma guardada; mover y redimensionar.
- Fecha automática junto a la firma; iniciales en todas las páginas con un clic.
- Al guardar un documento que se acaba de firmar (a mano o con certificado), el
  programa propone el nombre con "-firmado" al final, para no pisar el original.
- **Crear formularios** (tarea R.9): poner campos de texto, casillas, opciones,
  listas, fechas y huecos de firma en cualquier PDF, y buscar solos los huecos de
  un impreso sin campos (también escaneado). La búsqueda mira líneas, recuadros y
  palabras, sin modelos entrenados (principio «Sin IA»). Campos AcroForm estándar.

### Fase 4 – Firma con certificado digital (validez legal)
- Firmar con el certificado instalado en Windows (p. ej. FNMT), con archivo .p12/.pfx
  y con DNIe o tarjeta (lector de tarjetas). Solo se ofrecen certificados de
  personas: los que Windows crea para el propio ordenador (cuentas de trabajo o de
  Microsoft, con un código por nombre) se apartan, porque no identifican a nadie.
- Recordar el certificado y el aspecto de firma preferidos: firmar es elegir dónde y
  poner el PIN o la contraseña (que nunca se guarda).
- Formato PAdES (el estándar europeo/español), con sello de tiempo opcional.
- Firma visible (recuadro con nombre, fecha y la firma manuscrita si se quiere) o invisible.
- **Firmar varios documentos de una vez** (misma posición o firma invisible), pidiendo
  el PIN una sola vez si el certificado lo permite.
- **Firmar y cerrar** (tarea V.13): quien firma el último, o el único, puede declarar que no se
  permite ningún cambio después, ni otra firma. La primera firma lo hace certificando el PDF
  (DocMDP nivel 1); una posterior, bloqueándolo (FieldMDP con `/P 1`), y las de antes siguen valiendo. Se dice con
  exactitud: una firma normal ya delata los cambios; esta, además, no los permite. Nunca sale
  marcada sola ni se recuerda de una vez para otra.
- Ver y comprobar las firmas que ya tiene un PDF.
- Prueba de validez: los PDFs firmados deben validarse en VALIDe (Gobierno de España)
  y en Adobe Reader.
- Riesgo conocido: pyHanko no usa directamente el almacén de certificados de Windows
  (donde suele estar el certificado FNMT). Hace falta un puente propio con Windows.
  Se comprueba con una prueba de concepto en la Fase 0; plan B si no sale: usar el
  `.p12` exportado o apoyarse en AutoFirma.

### Fase 5 – Organizar y convertir
- Unir, dividir, reordenar (arrastrando miniaturas), rotar, eliminar, extraer páginas.
- Insertar páginas de otro PDF o imágenes.
- **De foto a PDF**: convertir fotos de documentos en un PDF recortado, enderezado y
  legible (estilo escáner).
- **Exportar** páginas como imagen (PNG/JPG) o el documento como texto.
- **Pasar a Word** (tarea R.8): un documento de Word editable, hecho sin
  dependencias nuevas (ver notas de R.8 en `PLAN.md`).
- **Tapar datos de verdad** (opcional, solo cuando se use): borrar definitivamente
  texto e imágenes de una zona (DNI, cuenta bancaria…) antes de enviar, de forma que
  no se pueda recuperar.
  «Buscar y tapar datos» encuentra solo los DNI, teléfonos, correos, cuentas y tarjetas; se
  revisan en una lista y nada se tapa sin pedirlo (tarea V.6).
- Comprimir, poner/quitar contraseña.
- **Comparar dos versiones** de un documento: muestra qué texto se ha añadido, quitado
  o cambiado (p. ej. cuando se modifica una ley del temario).

### Fase 6 – Editar el texto original
- **Editar texto por párrafos, como en Word** (pedido por Julen el 24/12/2026): se hace
  clic en un párrafo y se escribe en la propia página; se arrastra para moverlo y se
  borra; lo de debajo se recoloca. Tiene que servir para cualquier persona y cualquier
  documento. Lo que de verdad no se pueda (pasar texto de una página a otra), se dice
  y se recomienda «Pasar a Word».
- **También en páginas escaneadas** (decidido por Julen el 27/12/2026): se lee el texto
  de la foto y lo que cambia se escribe en la propia foto, imitando su letra, su tono y
  su nitidez. Lo que no se toca no cambia. El texto viejo no se queda dentro del archivo.
  Lo escrito a mano no se edita.
- **Líneas, recuadros y tablas dibujadas** (V.14): se mueven, se alargan, se borran o
  cambian de color y grosor, sin tocar lo demás.

### Trabajo de oficina (decidido el 29/11/2026)
El programa también es para quien lo usa en el trabajo (empresas, consignatarias,
papeleo con la administración). Tareas O.1 a O.11 de `PLAN.md`: avisar de formularios
XFA, cálculos de formularios, nombres neutros («Anotar», «Carpeta de documentos»),
Mis datos de empresa con perfiles, sello de empresa con imagen y «Recibido» numerado,
OCR en inglés, «Preparar para enviar», escanear, números de página y marca de agua
elegida, rellenar en serie y adjuntos dentro del PDF.
«Preparar para enviar» puede guardar la copia como **PDF/A-2b** (decidido el
30/11/2026: lo piden LexNET y algunas sedes), con las fuentes y los colores
dentro y sin mover nada; si una fuente no se puede incluir, la copia no dice
ser PDF/A. Se comprueba con veraPDF solo en las pruebas (tarea O.7b).

### Producto completo antes de la versión final (decidido el 01/12/2026)
Antes de la versión final de Windows y de publicarla (R.5), Julen quiere el
producto completo: arreglar los detalles de las pruebas R.4, interfaz en
inglés (y catalán, euskera y gallego), pasar un PDF a Word editable, crear
formularios, «Enviar por correo» y traducir (ver el principio 8). Tareas R.6 a
R.11 de `PLAN.md`. Cada una con su ayuda (F1) y, si conviene, su consejo.

### Huecos frente a otros editores (decidido el 24/12/2026)
Julen quiere un programa completo en todo. Tareas H.1 a H.15 de `PLAN.md`, en tres bloques
y en ese orden: lo básico (abrir y crear enlaces, un buscador de funciones que entienda
cualquier palabra, poner imágenes), el editor y el estudio (buscar y reemplazar, índice,
escaneados, más idiomas al reconocer) y la oficina (Excel, muchos archivos a la vez,
notas de otros programas, que ya no serán solo de borrar).

### Huecos frente a los programas de pago (decidido el 27/12/2026)
Todo lo que ofrecen los programas de pago y encaje con los principios. Tareas V.1 a V.17 de
`PLAN.md`: entre otras, pasar a PowerPoint, **leer en voz alta** (con las voces del ordenador,
sin internet) y **medir** en planos, que antes estaban descartadas.

### Fase 7 – Versión para Mac (y Linux)
Decidido el 29/11/2026. Orden: terminar lo de oficina y una versión de Windows
completa y pulida; después Mac y Linux; después Android e iPhone.
- Mismo programa (PySide6 y PyMuPDF funcionan igual); se adapta lo que habla con
  el sistema: certificados (Llavero de macOS, DNIe por PKCS#11), fuentes, carpeta
  de datos, instalador (`.dmg` en Mac, AppImage en Linux) y actualización con un clic.
- Es el mismo programa que el de Windows, con las mismas funciones: solo cambia
  lo que habla con el sistema.
- **Sin cuenta de desarrollador de Apple** (decidido por Julen el 07/12/2026: el
  programa es gratis). La primera vez hay que permitirlo en Ajustes del Sistema →
  Privacidad y seguridad → «Abrir igualmente», como el aviso azul de Windows.
- Primero Mac con chip de Apple (macOS 14 o más nuevo, lo que piden PySide6 6.12
  y PyMuPDF 2.1); después Mac con Intel, compilando en GitHub las piezas que no
  vienen hechas para Intel (tarea 7.3c).
- **Un solo archivo para todos los Mac** (decidido por Julen el 30/12/2026, tarea 7.3d):
  el mismo `.dmg` sirve con chip de Apple y con Intel, aunque ocupe casi el doble.
- Tareas y detalles en `PLAN.md` (Fase 7).

### Ideas para más adelante
- Versión para móvil y tableta (Android e iPhone): proyecto propio, después de Mac
  y Linux, reutilizando partes de `core/` (por eso la lógica PDF va separada de la
  interfaz). En el móvil la rapidez es prioridad (pedido por Julen el
  18/12/2026): que abra al momento y vaya fluido también en móviles modestos o
  con años; se mide en esos móviles para dar la fase por terminada (ver
  «Ideas para más adelante» en `PLAN.md`).

### Descartado
Inteligencia artificial, tarjetas de estudio/Anki, repaso espaciado,
estadísticas y temporizador, descarga de leyes del BOE, impresora virtual, funciones
de empresa o colaboración en línea. («Funciones de empresa» es gestión de empresa:
despliegue en muchos ordenadores, licencias, cuentas; el papeleo de oficina sí entra,
ver «Trabajo de oficina».)

## 7. Tecnología
- **Windows** es el objetivo principal. Se elige tecnología que también funcione en
  Mac/Linux sin esfuerzo extra. Hasta la Fase 7 solo se prueba y publica para
  Windows; en la Fase 7 se añaden Mac y Linux.
- **Python + PySide6 (Qt)**: interfaz de escritorio (con soporte de lápiz y táctil).
- **PyMuPDF**: mostrar, buscar, anotar, rellenar, organizar, tapar datos, exportar.
  Se usa la versión 2. Trae consigo componentes de inteligencia artificial (análisis
  de páginas con modelos) que el programa no usa: no se cargan ni se incluyen en el
  `.exe`. Usarlos algún día sería una decisión aparte (principio "Sin IA").
- **pyHanko**: firma con certificado (PAdES, sellos de tiempo, DNIe por PKCS#11).
- **openpyxl** (MIT): leer tablas de Excel (`.xlsx`) para «Rellenar en serie»
  (tarea O.10, aprobado por Julen el 30/11/2026) y para abrir libros de Excel
  sin Office (tarea O.14).
- Instalador `.exe` y versión portátil generados automáticamente en GitHub (GitHub
  Actions) y publicados en "Releases".
  Se crean con PyInstaller (empaquetado) e Inno Setup (instalador, sin pedir permisos
  de administrador). Para publicar una versión: poner el número en `app/__init__.py`
  y crear en GitHub una *Release* con la etiqueta `v` + ese número (p. ej. `v0.1.0`).
- Licencia: **AGPL-3.0** (software libre, obligatoria por usar PyMuPDF; compatible con
  compartirlo gratis o hacerlo público).
- **CTranslate2** (MIT) y **SentencePiece** (Apache 2.0): «Traducir» dentro
  del ordenador (tarea R.11, elegido por Julen el 06/12/2026). Los modelos
  OPUS-MT (CC-BY 4.0) no van en el programa: cada idioma se descarga cuando se
  pide desde la Release `modelos-traduccion-1` del repositorio, con tamaño y
  huella comprobados (ver «Notas de R.11» en `PLAN.md`).
- **veraPDF** (validador de PDF/A, Java): solo en las pruebas de GitHub, para
  comprobar «Guardar como PDF/A». Nunca va dentro del programa.
- **Tesseract** (Apache 2.0) con español, inglés, catalán, euskera y gallego, incluido en el
  instalador: OCR. Se usa el Tesseract que ya trae PyMuPDF dentro; solo se añaden los
  archivos de idioma (`app/recursos/tessdata/spa.traineddata`, 2 MB, y
  `eng.traineddata`, 4 MB, tarea O.6; `cat` 1,1 MB y `glg` 2,4 MB, tarea H.9; el euskera se
  lee con el del español, que lo hace mejor que el suyo). Cada página se lee en el idioma en que está.
- La lógica PDF (`core/`) no depende de la interfaz (`ui/`), para poder probarla sola
  y, en el futuro, reutilizarla en otra versión.
- Renderizado de páginas en segundo plano (sin bloquear la interfaz) y por partes,
  para que los PDFs enormes vayan fluidos. Las páginas se dibujan en un **proceso
  ayudante** aparte (`core/render_service.py`), no en un hilo: PyMuPDF para el resto
  de Python mientras dibuja (medido en la tarea 0.6). El ayudante abre su propia
  copia del documento, así que cuando haya cambios (anotaciones, Fase 2) hay que
  hacérselos llegar.
- Repositorio público (aviso de versiones, descargas para cualquiera, minutos de GitHub Actions ilimitados y opción de firma
  de código gratuita para proyectos libres con SignPath).

### Letra pequeña del "PDF estándar"
- Cuadros de texto: otros lectores solo garantizan unas pocas fuentes básicas; con
  otras fuentes hay que incluir el aspecto dibujado para que se vean igual.
- Trazos con presión del lápiz: el trazo estándar tiene un solo grosor; el grosor
  variable se guarda como aspecto dibujado (Adobe y Edge lo respetan).
- Márgenes ampliables y hojas añadidas cambian la geometría: cuidar que anotaciones
  y enlaces no se muevan.
- Por eso las pruebas de cada función que guarda algo incluyen abrir el resultado en
  Edge y en Adobe y comparar.
- Editar texto (Fase 6) escribe con la fuente del propio documento. Como los PDF
  suelen guardar la fuente solo con las letras usadas, una letra que el documento
  no usa se toma de la misma fuente de Windows (que se mete entera en el PDF) o de
  la estándar más parecida. El texto nuevo se pone entre las órdenes de dibujo de
  la página, detrás del texto que lo precede, para que todos lo lean en su sitio.
  Lo que se mueve para dejar sitio se mueve en su lugar entre esas mismas órdenes: el
  resultado es un PDF normal, sin anotaciones ni parches blancos encima.
