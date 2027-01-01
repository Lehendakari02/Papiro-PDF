# Plan de Papiro PDF

> El programa se llamó Lector-PDF hasta la versión 1.1.1 (ver la tarea R.12).

> Plan aprobado (revisado el 11/11/2026). Las instrucciones completas están en `CLAUDE.md`.
> Cada tarea va en su propio pull request con un `.exe` de prueba.

Estado: ⬜ pendiente · 🔄 en curso · ✅ hecho

**Dónde está el proyecto (30/12/2026):** la versión 1.4.1 está publicada para Windows, Mac y Linux, con
todo lo de este plan dentro. No queda nada por programar en el ordenador. Lo que sigue:
1. La **página web de Papiro** ya está en [papiro.julenuria.es](https://papiro.julenuria.es)
   ([`docs/pagina-web.md`](docs/pagina-web.md)). Es el enlace que se pasa a la gente en vez del de GitHub.
2. La **versión de Android**, en su repositorio, [`Papiro-PDF-movil`](https://github.com/Lehendakari02/Papiro-PDF-movil).
   Allí solo se termina la app y se publica su APK (Julen, 30/12/2026).
3. **Después de Android, y desde este repositorio**: el botón de Android en la web, actualizar las fichas y
   anunciarlo, y lo que respondan los sitios donde se ha mandado: [`docs/publicacion.md`](docs/publicacion.md).
4. **1 de marzo de 2027**, volver a pedir la firma gratuita de Windows (mismo archivo).

Las tareas de abajo con 🔶 están hechas y unidas: solo les falta una prueba con algo que Julen no
tiene a mano (un lector de DNIe, un Mac o un Linux de verdad, NVDA, un portátil viejo…). No frenan nada
y están todas en [`docs/pruebas-pendientes.md`](docs/pruebas-pendientes.md).

Cada tarea dice **cómo comprobar que está terminada** (lo prueba el usuario en su Windows).
Al acabar cada fase se publica una versión descargable en *Releases*.

---

## Fase 0 – Cimientos
| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 0.1 | Estructura del proyecto y dependencias | El código se organiza según `CLAUDE.md` |✅ |
| 0.2 | Creación automática del instalador y la versión portátil en GitHub | En cada pull request aparece un `.exe` de prueba descargable; al publicar una versión, el instalador y la portátil van a *Releases*; sé cuánto ocupan y cuánto tardan en abrir |✅ |
| 0.3 | PDFs de prueba en `tests/ejemplos/` (BOE, formulario, más de 500 páginas, escaneado, con OCR malo, con contraseña, firmado con certificado de prueba) | Existen y las pruebas automáticas los usan |✅ |
| 0.4 | Esqueleto de la interfaz: pestañas de modos (Leer, Estudiar, Rellenar y firmar, Organizar), Ctrl+1…4, buscador de funciones (Ctrl+K), modo claro/oscuro | Cambio de modo y cambian las herramientas visibles |✅ |
| 0.5 | Registro de errores local y botón "Copiar informe de error" | Provoco un error de prueba, copio el informe y lo pego |✅ |
| 0.6 | Prueba de concepto: rendimiento (PDF de 500 páginas, renderizado en segundo plano, pantallas al 125/150 %) | Hago scroll por todo el documento sin tirones y el texto se ve nítido | ✅ |
| 0.7 | Prueba de concepto: buscador (sin tildes, palabras partidas con guion, la ñ no es n) | "articulo" encuentra "Artícu-lo" partido; "año" no encuentra "ano" | ✅ |
| 0.8 | Prueba de concepto: firma con certificado del almacén de Windows (FNMT) con pyHanko | Firmo un PDF con mi certificado instalado y Adobe/VALIDe lo dan por válido; si no sale, tengo explicadas las alternativas | ✅ válido en Adobe con tu certificado FNMT (23/11) y en VALIDe (01/12) |
| 0.9 | Prueba de concepto: OCR con Tesseract incluido en el `.exe` | Reconozco una página escaneada en español sin instalar nada aparte; sé cuánto crece el instalador | ✅ |

Lo que queda por probar en Windows (de las fases 0 a 4 y de las mejoras) está
en [`docs/pruebas-pendientes.md`](docs/pruebas-pendientes.md).

**Medidas de la tarea 0.2** (programa casi vacío, 11/11/2026; crecerá con las funciones):
instalador 42 MB; versión portátil 59 MB en `.zip`. La portátil es una carpeta en `.zip`
y no un único `.exe`: la carpeta abre en menos de 1 segundo y el `.exe` único tarda
2,7 segundos cada vez, porque se descomprime en cada arranque.

**Resultado de la tarea 0.6** (rendimiento, 11/11/2026):
- Una página de texto se dibuja en 1 a 6 milésimas de segundo; una escaneada, en 30 a 150.
  Leer el tamaño de las 520 páginas del PDF largo cuesta 10 milésimas: abrir es inmediato.
- Hallazgo importante: mientras el motor PDF dibuja una página, el resto del programa
  se queda parado, aunque se dibuje "en segundo plano" de la forma habitual (un hilo).
  Con páginas escaneadas, la ventana daba tirones de 80 milésimas o más. Solución: las
  páginas se dibujan en un **proceso ayudante** aparte. Así la ventana no para nunca
  (parones medidos: unas 10 milésimas) y, si un PDF dañado tumba el motor, solo cae el
  ayudante, que se reinicia solo.
- Nitidez al 125 % y 150 %: cada punto de la página cae en un punto exacto de la
  pantalla, sin estirar la imagen. Lo comprueba una prueba automática punto por punto.
- Solo se dibujan las páginas a la vista y las vecinas; se guardan hasta 400 MB de
  páginas ya dibujadas y se olvidan las más lejanas.
- Queda para la Fase 1: dibujar por trozos con zoom muy alto (ahora una página nunca
  pasa de 60 millones de puntos y a partir de ahí se estira), y que el ayudante se
  entere de los cambios cuando haya anotaciones (Fase 2).

**Resultado de la tarea 0.7** (buscador, 11/11/2026):
- Funciona lo prometido: "articulo" encuentra "Artículo" y también "Artícu-lo" partido
  entre dos líneas; "camion" encuentra "CAMIÓN"; "año" no encuentra "ano" ni al revés.
  Las frases que siguen en la línea siguiente se encuentran, también en el BOE real.
- Cómo: el texto de cada página se convierte en una tira simplificada (sin tildes ni
  mayúsculas, con los saltos de línea como espacios y las palabras partidas unidas) y
  se recuerda de qué letra de la página sale cada carácter, para poder marcarlo.
- Un guion al final de línea solo une si sigue una minúscula. Si la palabra lleva guion
  de verdad ("físico-químico" partido justo ahí), se encuentra escrita con y sin guion.
- Rapidez: las 520 páginas del PDF largo, en 1 segundo la primera vez y al instante
  las siguientes. Se busca en el proceso ayudante y dibujar páginas tiene prioridad,
  así que buscar no frena el scroll. Los resultados van saliendo según se encuentran.
- Ya hay panel de búsqueda (Ctrl+F): lista con la frase alrededor, marcas en la página,
  Intro y Mayús+Intro, "Palabra completa" y "Coincidencia exacta". Como mucho 5.000
  resultados por búsqueda.
- Queda para la tarea 1.4: frases que saltan de una página a la siguiente, resaltar en
  negrita la palabra en la lista, y probar con columnas y tablas. La búsqueda
  aproximada para fallos de OCR (1/l, 0/O) es de la Fase 2B.

**Resultado de la tarea 0.8** (firma con certificado, 11/11/2026):
- El puente con Windows está hecho: el programa pide a Windows la lista de certificados
  instalados y le pide que firme; la clave nunca sale de Windows y la contraseña o el
  PIN los pide Windows en su propia ventana.
- Comprobado en las máquinas Windows de GitHub con certificados de prueba instalados en
  el almacén: clave RSA guardada a la manera moderna, RSA a la manera antigua (como
  muchos certificados FNMT instalados hace años) y clave de curva elíptica. Las tres
  firman y la firma se valida.
- La firma es PAdES (el estándar europeo), invisible, e incluye las autoridades que
  avalan el certificado cuando Windows las conoce. Se guarda siempre como copia nueva.
- **Lo que solo puede comprobar el usuario:** que funciona con su certificado FNMT real
  y que VALIDe y Adobe Reader dan la firma por válida. Está en la lista de pruebas.
- Hallazgo: los PDF del BOE tienen un detalle que pyHanko no sabe leer. Solución: si un
  documento no se deja preparar y no tiene firmas, se reescribe limpio antes de firmar.
  Si ya tuviera firmas, no se toca y se avisa.
- **Alternativas si el certificado instalado no funcionara** (plan B): 1) firmar con el
  archivo `.p12`/`.pfx` exportado, que ya funciona y está en la misma ventana; 2) apoyarse
  en AutoFirma (programa del Gobierno) para la firma, dejando el resto al Papiro PDF.
- Queda para la Fase 4: firma visible, sello de tiempo, DNIe con lector, firmar varios
  documentos, guardar sobre el mismo archivo y PDFs con contraseña.
- Aviso para la Fase 2 (guardado): mientras un PDF está abierto, Windows no deja
  sustituir el archivo. Para "guardar en el mismo archivo" habrá que soltarlo un momento.

**Resultado de la tarea 0.9** (reconocer texto, 11/11/2026):
- Funciona sin instalar nada aparte. El motor Tesseract ya viene dentro de PyMuPDF, así
  que no hace falta incluir otro programa: solo el archivo del idioma español (2,3 MB,
  versión "rápida" de Tesseract, licencia Apache 2.0), en `app/recursos/tessdata`.
- **El instalador crece 1 MB** (de 51,7 a 52,7 MB) por el reconocimiento de texto. (La firma de la
  tarea 0.8 lo había subido de 42 a 52 MB.)
- Calidad con el escaneado de prueba (torcido, gris y con ruido): lee bien más del 90 %
  de las palabras, con tildes y eñes. Tarda 1 segundo por página.
- Comprobada la cadena completa: página escaneada → texto reconocido → texto invisible
  encima de la página (PDF estándar; la página se ve igual) → el buscador de la tarea
  0.7 encuentra "articulo" y "camion" y los marca en su sitio.
- Se reconoce a la resolución del propio escaneado: agrandarlo empeoraba el resultado.
- Como dibujar páginas, reconocer va en un proceso aparte para no parar la ventana.
- Queda para la Fase 2B: guardar la capa de texto en el PDF, hacerlo con todo el
  documento con progreso y cancelar, enderezar y limpiar la imagen, rehacer un OCR malo
  y decidir si compensa la versión "mejor" del idioma (unos 13 MB, más lenta) viendo
  temarios escaneados de verdad.

**Aspecto del programa** (12/11/2026, a petición tuya: "se ve muy soso"):
- Diseño propio: color añil con un toque amarillo de rotulador, logotipo (una hoja con
  una línea subrayada), iconos dibujados para el programa (sin librerías de iconos),
  modos como pestañas redondeadas, herramientas con icono y nombre, agrupadas.
- Pantalla de bienvenida con botón "Abrir un PDF"; también se abre arrastrando un PDF
  a la ventana y con Ctrl+O. Menú Archivo.
- Panel de búsqueda y buscador de funciones rediseñados; la palabra encontrada sale
  marcada en la lista. Páginas con sombra. Claro y oscuro con el contraste comprobado.
- El programa y el instalador tienen ya su icono.
- "Formas y flechas" pasa a llamarse "Formas" para que quepan todas las herramientas.

**Primera prueba tuya en Windows** (12/11/2026) y lo que se ha corregido:
- La firma funciona, pero se firmó con un certificado que Windows crea para el
  ordenador (su nombre es un código), y por eso Adobe avisaba de "problemas". Ahora
  esos certificados se apartan y solo se puede firmar con los de personas.
  **Pendiente:** repetir la prueba con el certificado FNMT y validarlo en VALIDe.
- El buscador de funciones se cierra también con un clic fuera.
- El documento se abre a un tamaño cómodo (como mucho 125 %) y no ampliado a todo
  el ancho. Nuevo control de tamaño abajo a la derecha (barra, − y +, y el % con
  un menú) y nueva función "Ver página entera".
- En la búsqueda, flecha abajo y flecha arriba pasan al resultado siguiente y al
  anterior. (Izquierda y derecha no: mueven el cursor por la palabra escrita.)
- Las funciones que aún no están hechas se ven más apagadas y lo dicen al pasar
  el ratón (por ejemplo "Rotar", que llegará en la Fase 5).
- Escaneado girado y de mala calidad: el reconocimiento falla porque la hoja está
  tumbada. Girándola antes mejora mucho, pero no llega a ser bueno. Girar y
  enderezar solo es parte de la Fase 2B; con escaneados así de malos no se puede
  prometer un resultado perfecto.
- Apuntado para la Fase 3: firma manuscrita guardada y sellos, fáciles de usar, y
  proponer el nombre "-firmado" al guardar un documento firmado.

## Fase 1 – Lector
| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 1.1 | Abrir un PDF y verlo con scroll continuo | Abro un tema del BOE y paso páginas con la rueda sin tirones | ✅ |
| 1.2 | Zoom, ajustar a ancho/página, rotar, pantalla completa | Ctrl+rueda hace zoom; los botones ajustan la vista | ✅ |
| 1.3 | Panel lateral: miniaturas e índice | Clic en una miniatura o en un apartado del índice me lleva allí | ✅ |
| 1.4 | Buscador sin tildes ni mayúsculas, con palabras partidas por guion | Busco "articulo" y encuentra "Artículo", también si está partido entre líneas | ✅ |
| 1.5 | Lista de resultados con contexto, resaltado y siguiente/anterior | Veo todos los resultados con su frase y salto entre ellos con Intro | ✅ |
| 1.6 | Seleccionar y copiar texto | Copio un artículo y lo pego en otro programa | ✅ |
| 1.7 | Pestañas (varios PDFs a la vez) | Tengo 3 temas abiertos y cambio entre ellos | ✅ |
| 1.8 | Reabrir la sesión anterior, recordar página, archivos recientes | Cierro y reabro: vuelven mis pestañas, cada una en su página | ✅ |
| 1.9 | Modo oscuro, modo lectura (sepia), tamaño de interfaz | Cambio de modo y se ve bien | ✅ |
| 1.10 | Abrir con doble clic / "Abrir con" / arrastrar / programa predeterminado | Doble clic en un PDF lo abre en Papiro PDF | ✅ |
| 1.11 | PDFs con contraseña o dañados | Pide la contraseña; un PDF roto da un aviso y no cierra el programa | ✅ |
| 1.12 | Imprimir | Imprimo unas páginas concretas | ✅ |
| 1.13 | Aviso de nuevas versiones y **actualizar con un clic** (desactivable) | Si hay versión nueva en GitHub, me avisa; pulso "Actualizar ahora", se descarga, se instala y el programa se reinicia ya actualizado, sin perder ajustes ni pestañas (necesita el repositorio público) | ✅ |
| 1.14 | Versión 0.1 (instalador y portátil) y repositorio público | Lo instalo, o lo abro sin instalar, y funciona todo lo anterior | ✅ |
| 1.15 | Arreglos de la revisión del código de la Fase 1 | Abro tres PDFs a la vez y acaban en una sola ventana; busco con comillas y guiones del teclado; el zoom con el panel táctil va suave | ✅ |

Notas de la Fase 1:
- 1.1 quedó hecha con las pruebas de la Fase 0 (scroll continuo, páginas dibujadas
  en un proceso ayudante, abrir desde el menú, el botón o arrastrando).
- 1.2: "Girar vista" (Ctrl+R) gira las páginas solo en pantalla, sin tocar el
  archivo; girar páginas de verdad es de Organizar (Fase 5). Pantalla completa con
  F11 (Esc para salir). En la barra de abajo, "Página [12] de 39": se escribe un
  número y con Intro se va allí (Ctrl+G).
- 1.3: panel a la izquierda con dos pestañas, Miniaturas e Índice (botones de Leer
  o F4). Viene cerrado; el programa recuerda si lo dejaste abierto y en qué pestaña.
  Las miniaturas se dibujan solo para las páginas a la vista, después de las páginas
  que se están leyendo, así que no frenan la lectura ni con 500 páginas. El índice
  marca el apartado en el que estás. Si el PDF no trae índice, lo dice.
  De paso: al cambiar el ancho de la ventana (o abrir un panel) con la vista
  ajustada, el documento se queda en la página que se estaba leyendo (antes saltaba).
- 1.4 y 1.5: el buscador ya estaba hecho en la Fase 0; aquí se completa con lo que
  encontró la revisión y con las frases que pasan de página:
  - Letras unidas ("ﬁ", "ﬂ"): "oficina" se encuentra aunque el PDF la escriba con
    una sola pieza para "fi" (A1).
  - Tildes y "ñ" escritas en dos piezas (letra + acento): "año" sigue sin ser "ano" (A2).
  - Una frase que acaba en una página y sigue en la siguiente se encuentra, saltándose
    el pie y la cabecera que hay en medio (se reconocen porque se repiten a la misma
    altura en las dos páginas). En la lista sale como "Pág. 7-8" y se marca en las dos.
    Límite: hasta 6 líneas a cada lado del salto de página.
  - El texto de las páginas ocupa unas 7 veces menos memoria (A4) y el tope ya es
    por memoria (96 MB), no por número de páginas.
  - Si el resultado queda fuera por un lado (con mucho zoom), la vista se mueve
    también en horizontal (B7).
  - M4: con mucho zoom ya no se piden una y otra vez páginas que no caben en memoria.
    Sigue pendiente dibujar por trozos para que el zoom alto sea ligero de verdad
    (tarea P.3).
  - B3: los colores que quedan escritos en la vista son los del papel (blanco en
    claro y en oscuro), ahora con nombre; no dependen del aspecto.
- 1.6: se selecciona arrastrando el ratón sobre el texto (doble clic: una palabra;
  Mayús+clic: hasta ahí; Ctrl+A: todo; Esc o un clic: quitar). Se copia con Ctrl+C,
  con el botón Copiar, con el menú Editar o con el botón derecho. Lo copiado sale
  como texto seguido: las líneas de un párrafo se unen y las palabras partidas con
  guion vuelven a estar enteras, para pegarlo limpio en Word o en unos apuntes.
  La selección puede abarcar varias páginas (arrastrando más allá del borde, el
  documento avanza). En una página escaneada avisa de que no hay texto y propone
  "Reconocer texto".
- 1.7: cada PDF se abre en su pestaña, con su propio zoom, página, búsqueda y panel
  lateral. Se cierran con su X, con Ctrl+W o con un clic de la rueda; Ctrl+Tab pasa
  de una a otra; se pueden reordenar arrastrando. Abrir un PDF que ya está abierto
  lleva a su pestaña. Arrastrar varios PDFs a la ventana abre varias pestañas.
  Cada pestaña tiene su propio proceso ayudante: un PDF problemático no afecta a
  los demás. A cambio, cada pestaña abierta gasta algo de memoria aunque no se
  mire; si con muchas pestañas pesa, se podrán "dormir" las que no se usan.
  - M1: la ventana ya no deja el PDF abierto; lo lee y lo suelta. Queda apuntado
    para la Fase 2 que el ayudante sí lo tiene abierto y habrá que soltarlo al guardar.
  - B8: al arrancar el programa se prepara ya el ayudante del siguiente documento,
    así abrir un PDF no espera a que arranque.
- 1.8: al abrir el programa vuelven las pestañas de la última vez, cada una en su
  página y con la que estaba delante. Cualquier documento, al volver a abrirlo,
  aparece en la página y en el modo de trabajo en que se dejó. "Archivo → Abrir
  recientes" guarda los 12 últimos (con "Vaciar esta lista") y los 5 últimos salen
  también en la pantalla de bienvenida. Si un documento ya no está, se salta y se
  avisa abajo. Todo esto se guarda solo en el ordenador, en el archivo de ajustes.
  Volver a las pestañas se podrá desactivar en la ventana de Ajustes (tarea 1.9).
- 1.9: el **papel de las páginas** se elige aparte del tema claro u oscuro: blanco
  (como es el documento), sepia (tono cálido) o noche (papel oscuro y letra clara).
  Solo cambia lo que se ve en pantalla, nunca el PDF ni lo que se imprime. El botón
  "Modo lectura" del modo Leer pone y quita el sepia. "Ver → Tema" y "Ver → Papel
  de las páginas" lo cambian también. Nueva ventana **Archivo → Ajustes** (Ctrl+,)
  con tema, papel, tamaño de la interfaz (100, 110, 125, 150 o 175 %) y "Volver a
  las pestañas de la última vez". Todo se aplica al momento menos el tamaño, que
  necesita reiniciar: la ventana lo dice y ofrece "Reiniciar ahora" (vuelven las
  pestañas). El reinicio (`app/core/restart.py`) servirá también para la
  actualización con un clic (1.13).
  - En el papel "noche" los colores se invierten (el azul del BOE se ve anaranjado).
    Cuando haya subrayados de colores (Fase 2) habrá que cuidar que el amarillo
    siga viéndose amarillo.
  - Las pruebas de la interfaz tardaban cada vez más porque las ventanas de cada
    prueba no se destruían; ahora sí, y vuelven a tardar la mitad.
- 1.10: **una sola ventana**. Decidido por Julen el 13/11/2026: si el programa ya
  está abierto, un segundo PDF (doble clic, "Abrir con", arrastrado al icono) entra
  como pestaña nueva en esa ventana, que pasa al frente. La copia nueva le pasa el
  archivo a la que ya está abierta y termina; se hablan por un canal privado del
  propio ordenador y del propio usuario, nada pasa por la red
  (`app/core/single_instance.py`). Resuelve B2 de la revisión.
  - El instalador ofrece el programa a Windows para los PDF (sale en "Abrir con" y
    en la lista de programas predeterminados), solo para el usuario y sin permisos
    de administrador. Windows no deja que un programa se ponga él mismo como
    predeterminado: en Ajustes hay un botón "Usar Papiro PDF para abrir los PDF…"
    que abre la ventana de Windows donde se elige. En la versión portátil ese botón
    apunta el programa en Windows solo si se pulsa, y "Quitar de «Abrir con»" lo
    deshace.
  - La creación automática del programa comprueba ya, con el programa de verdad,
    que un segundo arranque se une a la ventana abierta, y limpia la carpeta
    `datos` de las pruebas antes de publicar (B4).
- 1.11: un PDF **con contraseña** la pide en una ventana propia (con "Mostrar la
  contraseña"); si no es correcta lo dice y deja probar otra vez. La contraseña no
  se guarda nunca: al volver las pestañas de la última vez, se pide de nuevo. Un PDF
  **dañado o a medio descargar** da un aviso claro y no abre pestaña (antes un
  archivo cortado se abría vacío, A3). Si solo está dañada **una página**, esa hoja
  lo dice y el resto del documento se lee con normalidad (antes, tres fallos daban
  el documento entero por perdido, M2). Si un documento ya abierto deja de poder
  mostrarse, se cierra su pestaña y se avisa (B5). Un fallo de la ventana al recibir
  una página ya no deja las demás sin dibujar; se apunta en el registro de errores
  (M3). M11 quedó resuelto con el cambio de la 1.7.
  - Pendiente para sus fases: reconocer texto (2B) y firmar (4) en PDFs con
    contraseña siguen sin poder hacerse; lo dicen con un aviso.
- 1.12: **Imprimir** (botón del modo Leer, Archivo → Imprimir, Ctrl+P) con una
  ventana propia y sencilla: impresora, páginas (todas, la que se está viendo o
  las que se escriban, como "1-5, 8, 12-"), copias, tamaño (ajustar al papel o
  tamaño real), dos caras y blanco y negro. Dice cuántas páginas saldrán y explica
  qué está mal si las páginas escritas no tienen sentido. Recuerda la impresora y
  la forma de imprimir; las páginas y las copias no. Cada hoja sale de pie o
  tumbada según su página. Se imprime en segundo plano, con progreso y "Cancelar",
  y se puede seguir leyendo. Una página dañada se salta y se avisa al final de
  cuáles faltan. Se imprime el documento tal cual: ni el giro de la vista ni el
  papel sepia o noche salen en el papel.
  - Usa la parte de impresión que ya trae Qt (QtPrintSupport); no añade ninguna
    dependencia. Las pruebas imprimen de verdad a un archivo PDF y lo comprueban;
    la creación del programa también lo comprueba con el programa empaquetado.
  - No comprobado con una impresora real (queda para la sesión de pruebas).
  - Para la Fase 2: al imprimir, opción de sacar o no las anotaciones.
- Revisión del código de la Fase 0 (`docs/revision-codigo-fase-0.md`): sus puntos
  se arreglan dentro de la tarea a la que pertenecen:
  - 1.4 buscador: A1, A2, A4, B7 (hechos).
  - 1.7 pestañas: M1, B8 (hechos).
  - 1.11 dañados: A3, M2, M3, M11, B5 (hechos).
  - B1 hecho en la 1.11: el aviso de error dice que el informe puede nombrar el
    documento abierto, para leerlo antes de enviarlo (M4 y B3 también hechos).
  - 1.14 versión 0.1: M8 (licencias incluidas), M9 (versiones fijadas). B2 y B4
    hechos en la 1.10.
  - Una decisión se consulta cuando llegue su tarea: en la 1.14, una ventana
    "Acerca de" con la licencia y los avisos de terceros (M8).
  - Fase 2B: M10, B6. Fase 4: M5, M6, M7.
- 1.13: **aviso de versiones nuevas y actualizar con un clic.** A los pocos segundos
  de abrir, el programa pregunta a GitHub cuál es la última versión publicada (no
  envía ningún dato). Si hay una más nueva sale una franja discreta encima de las
  pestañas: "Actualizar ahora", "Ver novedades", "Ahora no" (lo recuerda la próxima
  vez) y "Omitir esta versión" (no vuelve a avisar de esa). "Actualizar ahora"
  descarga con progreso y Cancelar, comprueba que la descarga es exactamente la
  publicada (huella SHA-256; si no coincide o no se puede comprobar, no se instala),
  cierra el programa, instala y lo abre de nuevo con sus pestañas. En la versión
  instalada lo hace el instalador en silencio; en la portátil, la versión nueva
  sustituye la carpeta conservando `datos` y, si algo falla, vuelve a poner la que
  había. "Ayuda → Buscar versiones nuevas…" lo consulta a mano. En Ajustes,
  "Avisarme cuando haya una versión nueva" (activado por defecto).
  - **No funcionará hasta que el repositorio sea público y exista una versión
    publicada (1.14).** Mientras tanto no dice nada. La prueba real con dos
    versiones publicadas queda para la sesión final de pruebas.
  - Las pruebas automáticas usan un GitHub simulado; además, en cada compilación se
    comprueba con el programa real que la portátil se sustituye a sí misma y
    conserva los ajustes (`packaging/check_update.py`).
  - En la portátil, durante los segundos que dura el cambio no hay ventana a la
    vista. Si se echa en falta, se puede añadir un aviso pequeño.
  - "Antes guarda lo pendiente": hoy no hay nada que guardar. En la Fase 2 la
    actualización pasa por la misma pregunta de cierre (Guardar / No guardar /
    Cancelar); si se cancela, no se instala (ya está previsto en el código).
  - Publicar una versión añade ahora el archivo `SHA256SUMS.txt` con las huellas.
- 1.14: **versión 0.1.0 publicada el 13/11/2026** y repositorio público. El código
  pasa a decir 0.1.1, que se publicará solo para probar de verdad la actualización
  con un clic desde la 0.1.0. **Probado por Julen el 13/11/2026 con la versión
  instalada: funcionó como debía.** Falta probarlo con la portátil.
  - **Acerca de** (Ayuda → Acerca de Papiro PDF): versión, que es software libre,
    enlace al código y lista en lenguaje llano de las piezas que usa con su
    licencia. La carpeta `licencias` del programa lleva el texto de todas (M8); la
    compilación las recoge sola y comprueba que están.
  - **Versiones fijadas** (M9): `packaging/versiones-fijadas.txt` fija todo lo que
    se instala para probar y compilar, también lo que traen las dependencias. Las
    acciones de GitHub van fijadas por commit. La versión de Inno Setup queda
    apuntada en el resumen de cada compilación (se usa la del servidor de GitHub).
  - El contador "Dibujo de página" y "Provocar un error de prueba" solo salen en
    las versiones de prueba, no en la publicada.
  - **Pasos que solo puede dar Julen:** hacer público el repositorio (Settings →
    General → Danger Zone → Change visibility) y crear la *Release* `v0.1.0`
    (Releases → Draft a new release → etiqueta `v0.1.0` → Publish). GitHub adjunta
    solo el instalador, la portátil y `SHA256SUMS.txt`.
  - Después de publicar: pedir la firma de código gratuita a SignPath (quita el
    aviso de Windows al instalar) y probar la actualización de verdad con una 0.1.1.
- **Arreglos tras las pruebas de Julen (13/11/2026):**
  - Ir a una página mayor que el total lleva a la última (antes Intro no hacía nada).
  - Buscar una frase copiada del documento que pasa de una página a la siguiente
    funciona aunque lleve en medio el pie y la cabecera de página, y aunque sea
    larga. Una palabra pegada con el guion de fin de línea ("artícu- lo") se
    encuentra junta. Los títulos que caen a la misma altura en dos páginas seguidas
    ("Artículo 21", "Artículo 27") ya no se confunden con cabeceras.
  - PDF con contraseña abierto con doble clic: primero viene la ventana al frente
    y luego pregunta; si se abre varias veces el mismo archivo, pregunta una sola vez.
  - Nuevo **"Tamaño inicial"** (botón del modo Leer, menú del % y Ctrl+0): vuelve al
    tamaño con el que se abrió el documento.
  - Prueba nueva con 16 PDFs rotos de formas distintas (cortados, con trozos
    cambiados, quitados o metidos): la ventana aguanta todos.
- **Barras de arriba más compactas (13/11/2026, decidido por Julen):** el documento
  es el protagonista, como en Edge.
  - Los menús (Archivo, Ver, Ayuda…) ya no ocupan una fila: están en el botón
    **Menú** de la esquina (Alt+M). Todos los atajos siguen funcionando igual.
  - El **buscador de palabras** está siempre a la vista arriba, junto al buscador
    de funciones (Ctrl+K), que ahora ocupa menos. Escribir ahí abre el panel de
    resultados; Intro, Mayús+Intro y las flechas pasan de uno a otro; Esc lo cierra.
  - Filas más bajas: en una pantalla de portátil (1366×768) las barras ocupaban
    237 puntos de alto y ahora 179. Con **"solo iconos"** (Ajustes → Barra de
    herramientas), 170; el nombre de cada botón sale al pasar el ratón.
  - Letra pequeña: la fila de modos mide 34 puntos de alto, algo menos que los 40
    recomendados para el dedo; los botones de herramientas siguen en 40 o más. Se
    revisará con una pantalla táctil de verdad en la tarea 2.11.
- **1.15, arreglos de la revisión del código de la Fase 1 (13/11/2026).** La lista
  completa está en `revision-codigo-fase-1.md` (archivos del proyecto). Hecho:
  - **Varios PDFs abiertos a la vez acaban en una sola ventana.** Antes, si se
    abrían tres de golpe, podían quedar dos ventanas, cada una guardando sus
    pestañas por su cuenta. Ahora el programa decide quién es la copia principal
    nada más arrancar, antes de crear la ventana; las demás le pasan sus archivos
    (insisten hasta 3 segundos) y terminan. Hay una prueba que lanza tres copias
    de verdad a la vez. De paso: alguien que se conecta y cuelga ya no deja a la
    copia principal sin escuchar.
  - **Buscador con comillas, apóstrofos y guiones tipográficos.** Los documentos
    traen “ ” « » ’ – — y el teclado escribe " ' -: ahora se encuentran igual
    ("d'hondt" encuentra «d’Hondt», "coste-beneficio" encuentra «coste–beneficio»).
    Con "Coincidencia exacta" se siguen distinguiendo.
  - **Zoom con Ctrl + rueda o pellizco del panel táctil:** sigue la cantidad
    movida (antes cada aviso pequeño era un paso entero y el zoom se disparaba) y
    deja quieto lo que hay bajo el puntero. Falta verlo en un portátil real.
  - **No se avisa de una versión nueva hasta que tiene su archivo** (instalador o
    portátil, según el caso) **y su huella.** GitHub tarda unos minutos en
    adjuntarlos después de publicar.
  - **Queda para la Fase 2** (cada cosa en la tarea que le toca):
    - guardar la página por la que se va también mientras se lee, no solo al
      cerrar; no perder pestañas si el programa se cierra mientras las restaura,
      ni olvidar las de un USB sin enchufar; si `ajustes.json` no se puede leer
      una vez, no pisarlo (**todo hecho el 14/11/2026**, ver notas de la Fase 2A);
    - tarea nueva de memoria: "dormir" las pestañas que llevan rato sin verse y un
      tope común de memoria (15 o 20 temas abiertos pasan de 1 GB): tarea P.2;
    - **decidido el 23/11/2026:** que NVDA lea el texto del documento (hoy lee
      menús y botones, no las páginas) es la tarea P.5;
    - detalles menores B1 a B9 de la revisión.

## Fase 2A – Anotar y guardado
| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 2.1 | Botones Guardar / Guardar como junto a Imprimir, con escritura segura (archivo temporal y sustitución) | Ctrl+S guarda en el mismo archivo; "Guardar como" crea otro; si el archivo está bloqueado, avisa y no pierdo nada | ✅ |
| 2.2 | Resaltar, subrayar, tachar | Selecciono texto y lo marco; tras guardar se ve igual en Edge o Adobe | ✅ |
| 2.3 | Paleta de colores completa, grosor y opacidad | Elijo cualquier color para cada herramienta | ✅ (el grosor llega con el dibujo, 2.8) |
| 2.4 | Deshacer / rehacer (cada cambio es una "orden", ver `docs/producto.md` §5) | Ctrl+Z y Ctrl+Y funcionan con todo | ✅ |
| 2.5 | **Diario de recuperación** | Apago el ordenador a la fuerza mientras subrayo, lo enciendo y no he perdido nada | ✅ |
| 2.6 | **Preguntar al cerrar** (Guardar / No guardar / Cancelar), "Volver a como estaba al abrirlo", recuperar cambios descartados, e indicador "Guardado / Cambios sin guardar" | Subrayo, cierro y me pregunta; si le doy a "No guardar" con prisa, aún puedo recuperarlo | ✅ |
| 2.6b | **Versiones anteriores** y avisos que salen siempre (firmado, cambios fuertes, no se puede guardar, cambiado por otro programa) | Vuelvo a como estaba el PDF esta mañana; un PDF firmado nunca se guarda solo | ✅ (el aviso de cambios fuertes llega con cada herramienta que borra páginas, tapa datos o cambia el texto) |
| 2.6c | **Ajustes de guardado**: qué hacer al cerrar (preguntar / guardar siempre), guardar solo mientras trabajo (desactivado por defecto), versiones y días que se conservan | Activo "guardar solo" y ya no me pregunta al cerrar | ✅ |
| 2.7 | Notas adhesivas y cuadros de texto | Escribo notas y texto con la fuente, tamaño y color que quiero | ✅ (tres tipos de letra; mover y cambiar de tamaño llega con la 2.9) |
| 2.8 | Dibujo a mano alzada, flechas, formas, borrador | Dibujo y borro sobre la página | ✅ (con ratón; lápiz y dedo llegan con la 2.11) |
| 2.9 | Seleccionar, mover, redimensionar, copiar y borrar anotaciones | Corrijo una anotación mal puesta sin rehacerla | ✅ (solo las hechas con este programa) |
| 2.10 | Herramientas favoritas | Guardo "rotulador amarillo fino" y lo uso con un clic | ✅ |
| 2.11 | Lápiz y pantalla táctil | Subrayo con lápiz en una tableta sin que la mano pinte | ✅ (hecho sin tableta: falta la prueba con un lápiz y una pantalla táctil de verdad) |
| 2.12 | Mostrar/ocultar anotaciones (también al imprimir/exportar) | Con un botón veo el documento limpio | ✅ (exportar llegará con la Fase 5) |
| 2.13 | Atajos de teclado para cada herramienta | Cambio de herramienta sin usar el ratón | ✅ |
| 2.13a | Escribir texto directamente sobre la página (tras la prueba del 15/11) | Hago clic y escribo ahí mismo; elijo tamaño, negrita, color y ancho sin salir del texto | ✅ |
| 2.13b | Símbolos y flechas dentro del texto | Pongo →, ⇒, ✓, • … mientras escribo, sin buscarlos fuera | ✅ |
| 2.13c | Más formas y más cómodas | Hago un esquema con flechas, llaves y recuadros con texto sin volver a coger la herramienta cada vez | ✅ (texto dentro de un recuadro: con el texto encima, por ahora) |
| 2.13d | Hoja en blanco, de rayas o cuadriculada (adelantada de la 2C) | Añado una hoja entre páginas y hago en ella un esquema | ✅ |
| 2.13e | Borrar anotaciones de otros programas | Quito un subrayado hecho con Edge, y Deshacer lo devuelve igual | ✅ |
| 2.14 | Versión 0.2 | Estudio un tema completo con el programa durante una sesión real | ✅ Release v0.2.0 publicada (16/11/2026); superada por las siguientes |


Notas de la Fase 2A:
- **2.1, Guardar y Guardar como (13/11/2026).**
  - Botones **Guardar** y **Guardar como** junto a Imprimir (modo Leer), en el menú
    Archivo y con Ctrl+S y Ctrl+Mayús+S desde cualquier modo. Guardar está apagado
    mientras no haya nada pendiente. Todavía no hay nada que cambie el documento
    (eso llega con la 2.2), así que de momento solo se puede usar "Guardar como".
  - **Escritura segura** (`app/core/saving.py`): el documento entero se escribe en
    un archivo temporal al lado (`.nombre.pdf.guardando`), se comprueba que es un
    PDF completo con las mismas páginas y solo entonces ocupa el sitio del
    original, de un golpe. Hay una prueba que mata el programa en seis momentos
    distintos mientras guarda: el archivo siempre queda entero.
  - **Si no se puede guardar** (otro programa lo tiene abierto, la nube lo está
    sincronizando, solo lectura, disco lleno) lo reintenta unos instantes, avisa
    con el motivo y ofrece "Guardar como". No se pierde nada: los cambios siguen
    en el documento abierto y el archivo del disco es el de antes, entero.
  - **Guardar como** sigue trabajando en el archivo nuevo (como Word): la pestaña
    cambia de nombre y el archivo original queda como estaba. No deja guardar
    encima de un archivo abierto en otra pestaña.
  - Un PDF con contraseña la conserva al guardarlo.
  - Cómo funciona por dentro: guarda el proceso ayudante, que es quien tiene el
    documento abierto con sus cambios. Para guardar encima de su propio archivo
    tiene que soltarlo un momento (Windows no deja sustituir un archivo en uso).
  - Decisión pequeña a revisar en la 2.2: los botones están solo en el modo Leer,
    junto a Imprimir, como pedía el plan. Cuando se pueda subrayar (modo Estudiar)
    habrá que verlos también allí.
  - Pendiente de sus tareas: preguntar al cerrar e indicador de estado (2.6),
    versiones anteriores y avisos de PDF firmado (2.6b), y que los cambios
    sobrevivan a una caída del ayudante (2.5, diario).
- **2.2 y 2.4, resaltar, subrayar, tachar, deshacer y rehacer (14/11/2026).**
  - En el modo Estudiar: **Resaltar** (amarillo), **Subrayar** y **Tachar** (rojo).
    Dos formas de usarlos: con texto ya seleccionado, el botón lo marca; sin nada
    seleccionado, el rotulador se queda "en la mano" (botón pulsado) y todo lo que
    se seleccione queda marcado, hasta pulsar Esc o el botón otra vez. Con el
    rotulador en la mano, doble clic marca una palabra. También con clic derecho.
  - Se ve al momento en la página y en la miniatura. **El PDF no cambia hasta
    Guardar.** El botón Guardar está ahora también al principio de las barras de
    Estudiar, Rellenar y Organizar.
  - **Deshacer y rehacer** (Ctrl+Z, Ctrl+Y o Ctrl+Mayús+Z, botones y menú Editar),
    sin límite, por documento. En el buscador, Ctrl+Z sigue deshaciendo lo escrito.
  - Lo guardado son anotaciones PDF normales. Comprobado abriendo el resultado con
    el motor de PDF de Chrome y Edge: se ve igual (`capturas/subrayar-en-chrome.png`).
    Falta verlo en Adobe Reader (prueba de Julen).
  - Las marcas caen en su sitio también en páginas guardadas giradas (90, 180 y
    270 grados), que es lo habitual en escaneados.
  - **Diseño interno** (`app/core/commands.py`, `docs/producto.md` §5.8): cada cambio es
    una "orden" con sus datos, que sabe aplicarse, deshacerse y escribirse como
    texto. El ayudante, que tiene el documento abierto, las ejecuta. Deshacer,
    rehacer y (tarea 2.5) el diario salen de esa misma pieza. **Toda herramienta
    nueva que cambie el documento tiene que ser una orden.**
  - Si el ayudante se cae, el nuevo recibe otra vez las órdenes sin guardar: las
    marcas no se pierden mientras el programa siga abierto. Que sobrevivan a un
    apagón es la tarea 2.5.
  - Todavía no: elegir color (2.3), quitar una marca suelta pinchando en ella o
    cambiarla (2.9; de momento, con Deshacer).
- **2.6, primera parte: preguntar al cerrar e indicador de guardado (14/11/2026).**
  - Al cerrar una pestaña con cambios sin guardar pregunta **Guardar / No guardar /
    Cancelar**. Al cerrar el programa, una sola ventana con la lista de los
    documentos pendientes y **Guardar todos**. Cerrar la pregunta con la X o con
    Esc es "Cancelar".
  - "Guardar" guarda y, cuando ha terminado bien, cierra. Si alguno no se puede
    guardar (archivo ocupado, solo lectura…) sale el aviso de siempre y nada se
    cierra: no se pierde nada.
  - **Indicador siempre a la vista**, abajo a la derecha: "Guardado", "Guardando…"
    o "Cambios sin guardar". Además, la pestaña con cambios pendientes lleva un
    punto (●) junto al nombre.
  - "Actualizar ahora" pasa por la misma pregunta: si se elige Guardar, guarda,
    cierra e instala; si se cancela, no se instala nada.
  - Recuperar lo que se cerró con "No guardar" llegó con el diario (2.5), y
    "Volver a como estaba al abrirlo" después (ver más abajo).
- **2.3, colores y opacidad (14/11/2026).**
  - Resaltar, Subrayar y Tachar llevan una **flecha al lado** que abre su color:
    paleta rápida de 10 colores (seis de rotulador y cuatro de bolígrafo), **"Más
    colores…"** para elegir cualquiera, los últimos colores propios usados (hasta
    5, comunes a las tres herramientas) y la **opacidad** (del 10 al 100 %).
  - Elegir un color lo usa al momento, como coger un rotulador del estuche: con
    texto seleccionado lo marca; sin nada seleccionado, el rotulador queda en la
    mano con ese color.
  - Cada herramienta recuerda su color y su opacidad, también al cerrar el
    programa. El botón enseña el color en una franja bajo el dibujo. Las marcas
    ya hechas no cambian al elegir otro color.
  - Los colores no significan nada ni traen nombres de uso ("importante",
    "repasar"…): eso es la tarea 2.26 y es opcional.
  - Comprobado en el motor de PDF de Chrome y Edge, también con opacidad
    (`capturas/colores-en-chrome.png`). Falta verlo en Adobe Reader.
  - **Grosor:** no se ha hecho aquí a propósito. Un subrayado o tachado estándar
    de PDF no guarda grosor (cada lector lo dibuja al suyo), así que ofrecerlo
    sería prometer algo que Adobe o Edge no respetarían. El grosor tiene sentido
    con el dibujo a mano y las formas (2.8) y se hará allí.
- **2.5, diario de recuperación (14/11/2026).**
  - **Cada cambio se apunta al instante** en un archivo pequeño aparte del PDF
    (carpeta `diario`, junto a los ajustes; en la portátil, dentro de `datos`).
    Uno por documento con cambios sin guardar. El PDF no se toca.
  - **Tras un apagón, un cuelgue o un cierre a la fuerza**, al abrir el programa
    vuelven las pestañas y pregunta: "Estos documentos tenían cambios sin
    guardar" con **Recuperar** / **Ahora no**. Recuperar los devuelve como
    cambios sin guardar (se pueden deshacer); el PDF solo cambia al pulsar Guardar.
  - **"No guardar" ya no pierde nada:** los cambios se apartan 7 días y se
    recuperan en **Archivo → Recuperar cambios descartados**. Lo mismo si se dice
    "Ahora no" tras un apagón. La pregunta de cerrar lo explica.
  - Al guardar bien, el diario de ese documento se vacía. Si guardar falla, se
    queda. Con "Guardar como", el diario sigue al archivo nuevo.
  - Lo deshecho no se recupera (deshacer y rehacer también se apuntan).
  - **Escritura segura:** cada cambio es una línea añadida y enviada al disco en
    el momento. Si la luz se va a mitad de una línea, esa línea se ignora y las
    demás valen. Hay una prueba que mata el programa en seis momentos mientras
    apunta sin parar: no se pierde ningún cambio ya apuntado.
  - Si el programa muere justo después de sustituir el PDF pero antes de vaciar
    el diario, recuperar no duplica las marcas (cada una lleva su nombre).
  - **La página por la que se va** se recuerda a los 2 segundos de cambiarla, no
    solo al cerrar: tras un apagón el documento vuelve donde estaba (era el punto
    M1 de la revisión de la Fase 1).
  - Diseño: el diario escribe las mismas "órdenes" que usa deshacer
    (`app/core/journal.py` sobre `commands.to_dict`). No hay un sistema aparte.
  - Queda para la 2.6c (ajustes): elegir cuántos días se conservan los cambios
    descartados (hoy, 7).
  - No probado con un apagón de verdad en Windows (prueba de Julen): solo
    simulado matando el programa.
- **2.6, final: "Volver a como estaba al abrirlo" (14/11/2026).**
  - **Archivo → Volver a como estaba al abrirlo** quita de una vez todos los
    cambios hechos desde que se abrió el documento, también los que ya se
    hubieran guardado en esta sesión (el PDF no cambia hasta pulsar Guardar).
  - No pregunta, porque no se pierde nada: **Rehacer** (Ctrl+Y) los devuelve uno
    a uno. Apagado mientras no haya cambios.
- **Dos arreglos pendientes de la revisión de la Fase 1 (14/11/2026).**
  - **Pestañas (M2):** mientras vuelven las pestañas de la última vez no se
    apunta nada, así que cerrar el programa a la fuerza en ese rato (por ejemplo
    con la ventana de contraseña a la vista) ya no olvida las demás. Y la pestaña
    de un archivo que hoy no está (USB sin enchufar, carpeta de red o de la nube
    aún no lista) se guarda hasta 30 días y vuelve sola cuando el archivo vuelve.
    Cancelar la contraseña al arrancar sí olvida esa pestaña (decisión: quien
    cancela no quiere abrirlo).
  - **Ajustes (M4):** si `ajustes.json` existe pero no se puede leer (un
    antivirus o la sincronización lo tienen cogido), se reintenta y **nunca se
    escribe encima sin haberlo leído**; lo que se cambie mientras tanto se añade
    cuando por fin se lee. Si está dañado se aparta como `ajustes.dañado.json` y
    se usa la última copia buena (`ajustes.copia.json`, que se renueva en cada
    arranque que lo lee bien). Si los ajustes no se pueden guardar (disco lleno,
    USB protegido) se avisa una vez abajo, no en silencio.
  - De paso: las pruebas automáticas de la interfaz tardaban cada vez más
    (ventanas de prueba que no se destruían y se iban acumulando). Ahora cada
    prueba limpia lo que deja; la tanda de interfaz pasa de 7 minutos y medio a
    menos de 3.
- **2.6b, primera parte: versiones anteriores (14/11/2026).**
  - **La primera vez que se guarda un PDF en cada sesión** se conserva antes una
    copia de cómo estaba (carpeta `versiones`, junto a los ajustes; en la
    portátil, dentro de `datos`). También si con "Guardar como" se va a pisar un
    archivo que ya existía.
  - **Archivo → Versiones anteriores:** lista con fecha y tamaño. **Ver** abre
    esa versión en otra pestaña sin cambiar nada (no cuenta como archivo
    reciente ni vuelve como pestaña). **Restaurar** deja el documento como
    estaba; antes guarda lo de ahora como una versión más, así que restaurar
    también se puede deshacer. Los cambios sin guardar que hubiera van al
    diario (recuperables 7 días).
  - Límites por defecto: 10 versiones por documento y 1 GB entre todas; se
    borran las más antiguas. La versión recién hecha nunca se borra por falta de
    sitio. Elegir estos límites será un ajuste (2.6c).
  - Si no se puede conservar la versión (disco lleno), se guarda igualmente y se
    avisa: lo importante es no perder los cambios.
  - Dos versiones idénticas seguidas no se guardan dos veces.
- **2.6b, final: avisos que salen siempre al guardar (14/11/2026).**
  - Antes de guardar en el mismo archivo el programa mira tres cosas: si el
    PDF está firmado con certificado, si otro programa ha cambiado el archivo
    desde que se abrió (o desde nuestro último guardado) y si está en una
    carpeta temporal (adjunto de correo). Si pasa alguna, pregunta: **Guardar
    como…** (lo recomendado), **Guardar aquí de todos modos** o **Cancelar**.
  - Sale también al cerrar eligiendo "Guardar"; si se cancela, no se cierra.
  - "Guardar aquí de todos modos" vale para el resto de la sesión en ese
    documento (no pregunta en cada guardado), salvo que otro programa vuelva a
    cambiar el archivo: entonces pregunta otra vez.
  - Tras "Guardar como" de un PDF firmado, la copia es el archivo de trabajo y
    ya no avisa: el original firmado queda intacto.
  - Lo que deja el otro programa no se pierde: queda en Versiones anteriores.
  - Cuando llegue "guardar solo" (2.6c), un documento con alguno de estos
    avisos nunca se guardará solo.
  - Pendiente a propósito: el aviso de "cambios fuertes"
    (borrar páginas, tapar datos, cambiar el texto) se hará con cada una de
    esas herramientas (Fases 5 y 6). El archivo de solo lectura ya ofrecía
    "Guardar como" desde la 2.1.
- **2.6c: ajustes de guardado (14/11/2026).**
  - La ventana de Ajustes tiene ahora dos pestañas, "General" y "Guardado",
    para que quepa en pantallas pequeñas.
  - **Al cerrar con cambios:** *Preguntar* (por defecto), *Guardar siempre* o
    *No guardar nunca sin que lo pida*. Con "No guardar nunca" cierra sin tocar
    el PDF y los cambios quedan en "Recuperar cambios descartados".
  - **Guardar solo mientras trabajo:** desactivado por defecto. Activado,
    guarda tras un rato sin cambios (10 s, 30 s, 1, 2 o 5 minutos; por defecto
    30 s) y al cambiar de pestaña. Cada cambio vuelve a empezar la cuenta, así
    que nunca guarda mientras se edita, ni mientras hay una pregunta abierta.
  - Con "guardar solo" activado, al cerrar también guarda sin preguntar (la
    otra opción queda apagada mientras tanto).
  - **Nunca se guarda solo** un PDF firmado, uno que otro programa ha cambiado
    o uno en carpeta temporal: lo dice abajo y espera a que el usuario pulse
    Guardar, que es cuando sale el aviso. "Guardar siempre" al cerrar también
    pasa por ese aviso.
  - Si un guardado automático falla (archivo bloqueado…), la ventana que lo
    explica sale una sola vez; luego lo reintenta tras el siguiente cambio y
    solo lo dice abajo. Los cambios siguen en el diario.
  - **Versiones anteriores:** cuántas por documento (3, 5, 10, 20 o 50) y
    cuánto pueden ocupar entre todas (250 MB a 5 GB). Bajar el límite no borra
    nada en el momento: se aplica en el siguiente guardado.
  - **Cambios descartados:** 1, 3, 7, 14 o 30 días.
  - Un valor raro en el archivo de ajustes cuenta como el valor por defecto.
- **2.7: notas adhesivas y cuadros de texto (15/11/2026).**
  - En el modo Estudiar, los botones **Nota** y **Cuadro de texto** se quedan
    "en la mano" como los rotuladores: un clic en la página abre un panel
    pequeño para escribir. Guardar (o Ctrl+Intro, o un clic fuera) lo pone en
    la página; Esc lo descarta.
  - Un clic en una nota la abre para leerla, cambiarla o borrarla. Un texto
    se abre con doble clic (o con un clic si se lleva la herramienta). El botón
    derecho ofrece Editar y Borrar. Al pasar el ratón por una nota se lee.
  - La flecha de cada botón elige el color; la del texto, además, el tipo de
    letra y el tamaño. Se recuerdan para la próxima vez.
  - Son anotaciones PDF estándar (nota = "Text", texto = "FreeText").
    Comprobado que se ven igual en el motor de Chrome/Edge; en Adobe Reader,
    pendiente de la prueba manual.
  - **Tipos de letra: solo tres** (sin remates, con remates y máquina de
    escribir), porque son los que cualquier lector de PDF trae y así el texto
    se ve igual en todas partes. Otras fuentes exigirían guardar el texto como
    dibujo (ver la "letra pequeña" de `docs/producto.md`); queda para más adelante si
    se echa de menos.
  - Se escribe en un panel, no directamente sobre la página. Es más sencillo y
    seguro; escribir sobre la propia página sería una mejora posterior.
  - Todo son "órdenes": deshacer, rehacer, diario de recuperación y versiones
    funcionan igual que con los subrayados.
  - Las notas hechas con otros programas se pueden leer, no cambiar ni borrar
    (llevan datos que este programa perdería). Se revisará en la 2.9.
  - Mover una nota o un texto ya puesto y cambiarle el tamaño llega con la 2.9.
  - El cuadro de texto nunca se sale de la página: si una línea no cabe, se
    parte por los espacios.
- **2.8: dibujo a mano, flechas, formas y borrador (15/11/2026).**
  - **Dibujar:** con el botón en la mano, se dibuja sobre la página con el
    ratón pulsado. El trazo se ve mientras se hace y no parpadea al soltarlo.
    Cada trazo es un paso de Deshacer. Un trazo no se sale de su página.
  - **Formas:** flecha, línea, recuadro y óvalo. Se elige cuál en la flecha del
    botón (empieza en "Flecha") y se pone arrastrando. Una forma diminuta (un
    clic sin querer) no se pone.
  - **Color, grosor y opacidad** de dibujo y de formas, cada uno el suyo, en la
    flecha de su botón: grosor Fino, Normal, Grueso o Muy grueso (1, 2, 4 y
    8 puntos). Se recuerdan. Con esto queda hecho el grosor aplazado en la 2.3.
  - **Borrador:** quita **entero** lo que toca (un trazo, una forma, un
    subrayado, una nota o un texto), con un clic o pasando por encima de
    varios. No borra trocitos de un trazo: en un PDF estándar eso obligaría a
    partirlo en pedazos, y con Deshacer se recupera cualquier cosa borrada.
    En un recuadro o un óvalo hay que tocar el borde, no el hueco, para no
    borrar sin querer lo que rodea.
  - El borrador solo quita lo hecho con este programa; lo dibujado con otros
    se respeta, como las notas (se revisará en la 2.9). De un subrayado que
    ocupa dos páginas quita la parte de la página que se toca.
  - Son anotaciones PDF estándar ("Ink", "Line", "Square" y "Circle").
    Comprobado que se ven igual en el motor de Chrome/Edge
    (`capturas/dibujo-en-chrome.png`); en Adobe Reader, pendiente de la prueba
    manual.
  - Con el dibujo, las formas o el borrador en la mano no se selecciona texto.
    Esc suelta la herramienta (y, a medio trazo, descarta ese trazo).
  - Pendiente para la 2.11: presión del lápiz, palma de la mano y dedos. Para
    la 2.9: mover o cambiar de tamaño un dibujo ya hecho.
- **2.9: elegir, mover, cambiar de tamaño, copiar y borrar (15/11/2026).**
  - **Elegir:** sin ninguna herramienta en la mano, un clic sobre una nota, un
    texto, un dibujo o una forma lo elige: sale un marco de puntos con
    tiradores en las esquinas. Un clic fuera (o Esc) lo suelta.
  - **Mover:** arrastrándolo, o con las flechas del teclado (un punto cada
    vez; diez con Mayús). Nunca se sale de su página.
  - **Cambiar de tamaño:** arrastrando un tirador. En una línea o una flecha,
    los tiradores son sus dos extremos. Un dibujo a mano se estira con su
    marco. Un texto cambia el tamaño de su letra. Una nota es un icono de
    tamaño fijo: se mueve, no se agranda.
  - **Borrar:** Supr (o Retroceso), o "Editar → Borrar anotación".
  - **Copiar, pegar y duplicar:** Ctrl+C, Ctrl+V y Ctrl+D. Pegar pone la copia
    donde está el ratón, o un poco más abajo del original; también vale en
    otro documento. Con nada elegido, Ctrl+C sigue copiando el texto
    seleccionado.
  - El botón derecho ofrece Copiar, Duplicar, Borrar y "Pegar aquí".
  - **Subrayados, resaltados y tachados:** un clic los elige y Supr los borra,
    pero no se mueven ni se copian, porque van con sus palabras. Arrastrar
    sobre ellos sigue seleccionando texto.
  - **Notas:** un clic sigue abriéndola; arrastrarla la mueve.
  - Cada movimiento es un paso de Deshacer y se apunta en el diario.
  - **Anotaciones de otros programas** (revisado, como se dijo en la 2.7):
    siguen sin poder moverse ni borrarse. Para deshacer bien un borrado hay
    que poder reconstruir la anotación exacta, y las de otros programas llevan
    datos que este no conoce. Se podría añadir un "borrar anotación ajena"
    más limitado si se echa de menos; queda apuntado como idea.
  - Pendiente: cambiar el color de una anotación ya puesta (ahora: borrar y
    volver a poner) y elegir varias a la vez.
- **2.10: herramientas favoritas (15/11/2026).**
  - En la flecha de cada herramienta (resaltar, subrayar, tachar, nota, texto,
    dibujar y formas) hay **"Guardar en favoritas"**: guarda esa herramienta
    tal como está en ese momento (color y, según la herramienta, opacidad,
    grosor, forma o letra).
  - Las favoritas salen en una **barra fina debajo de las herramientas**, solo
    en el modo Estudiar y solo cuando hay alguna (si no, no ocupa sitio). Un
    clic pone la herramienta así y la deja en la mano; con texto seleccionado,
    un rotulador favorito lo marca directamente.
  - Cada favorita lleva el nombre de lo que es ("Dibujar · rojo · grueso").
    Con el botón derecho se le puede **cambiar el nombre**, **moverla** a
    izquierda o derecha y **quitarla**.
  - La que se lleva en la mano se ve pulsada. La misma combinación no se
    guarda dos veces. Caben 12, para que siga siendo una barra rápida.
  - Se guardan en los ajustes del programa (no en el PDF) y valen para todos
    los documentos.
  - No trae ninguna favorita de fábrica: cada persona guarda las suyas.
- **2.11: lápiz y pantalla táctil (15/11/2026).**
  - **Aviso importante:** se ha hecho y probado sin tableta, fabricando a mano
    las señales que mandan un lápiz y unos dedos. Falta probarlo con un lápiz
    y una pantalla táctil de verdad (lista de pruebas a mano); es probable que
    ahí salgan ajustes finos.
  - **El lápiz hace todo lo que hace el ratón** (dibujar, formas, subrayar,
    notas, elegir y mover).
  - **Presión:** con la herramienta Dibujar, el trazo sale más grueso donde se
    aprieta más (entre un tercio y algo más de vez y media del grosor
    elegido; apretando a medias, el grosor elegido). Se ve así ya mientras se
    dibuja. Un lápiz que no nota la presión dibuja trazos normales.
  - **Cómo se guarda:** sigue siendo un trazo estándar ("Ink") con su grosor
    normal, y además lleva dibujado su aspecto con el grosor variable, que es
    lo que enseñan los demás lectores. Comprobado en el motor de Chrome/Edge;
    en Adobe Reader, pendiente de la prueba manual. La presión de cada punto
    se guarda también dentro de la anotación, para que al moverlo, cambiarlo
    de tamaño, copiarlo o deshacer un borrado vuelva idéntico.
  - **Borrar con el lápiz:** la goma del otro extremo, o el botón del lápiz
    apretado, borran sin cambiar de herramienta.
  - **Dedos:** un dedo mueve la página (y sigue deslizándose un poco si se
    empuja rápido); dos dedos la mueven y la amplían o reducen. Un toque es un
    clic. Dejar el dedo quieto medio segundo hace de ratón: arrastrar
    selecciona texto o mueve lo elegido, y levantarlo sin mover abre el menú
    del botón derecho.
  - **Dedo con una herramienta en la mano** (Ajustes → Lápiz y dedo):
    - *Automático* (de fábrica): el dedo usa la herramienta mientras no se
      haya usado nunca un lápiz en el programa. Desde la primera vez que se usa
      un lápiz, el dedo solo mueve la página.
    - *Dibuja y marca, como el lápiz*, o *Solo mueve la página*.
    - Si mientras un dedo dibuja se apoya un segundo dedo, ese trazo se
      descarta y los dos dedos mueven y amplían.
  - **La palma no pinta:** mientras el lápiz toca o está cerca de la pantalla,
    y durante 0,7 segundos después, lo que toque la pantalla se ignora hasta
    que se levante. Si un dedo estaba dibujando y llega el lápiz, manda el
    lápiz.
  - **Ajustes nuevos** (pestaña "Lápiz y dedo"): "Trazo más grueso al apretar
    más el lápiz" (activado) y qué hace el dedo.
  - Dos toques seguidos con el dedo o el lápiz son un doble clic (seleccionan
    la palabra, abren un texto).
  - Sin hacer: inclinación del lápiz. La fila de modos sigue midiendo 34
    puntos de alto (lo recomendado para el dedo son 40): se decide al probarla
    con el dedo.
- **2.12: mostrar y ocultar anotaciones (15/11/2026).**
  - Botón **"Ocultar anotaciones"** en el modo Estudiar (y en el menú Ver y en
    el buscador de funciones): enseña el documento limpio, sin subrayados,
    notas ni dibujos. El mismo botón los devuelve. **No se borra nada:**
    siguen en el documento y se guardan igual.
  - Se ocultan todas las anotaciones, también las hechas con otros programas.
    **Lo que es del propio documento se sigue viendo:** su texto, sus imágenes
    y los campos de formulario con lo que tengan escrito (y el dibujo de una
    firma).
  - Mientras están ocultas no se pueden elegir ni borrar (lo que no se ve no
    se toca). Si se anota algo nuevo, o se deshace o rehace un cambio, vuelven
    a verse solas, para no trabajar a ciegas.
  - Va por documento: ocultar en una pestaña no oculta en las demás. No se
    recuerda al cerrar: un documento siempre se abre con todo a la vista, para
    que nadie crea que ha perdido sus apuntes.
  - **Imprimir:** la ventana de imprimir tiene la casilla "Con las anotaciones
    (subrayados, notas y dibujos)". Viene marcada o no según cómo se esté
    viendo el documento, y se puede cambiar ahí mismo.
  - Las miniaturas del panel lateral siguen enseñando las anotaciones.
  - Pendiente: lo mismo al **exportar** páginas como imagen, cuando exista la
    exportación (Fase 5).
- **2.13: una tecla para cada herramienta (15/11/2026).**
  - Con el documento delante, una sola tecla coge cada herramienta: **R**
    resaltar, **S** subrayar, **T** tachar, **N** nota, **X** cuadro de texto
    (la T ya es de tachar), **D** dibujar, **F** formas, **B** borrador y
    **O** ocultar o mostrar las anotaciones. Es la inicial del nombre siempre
    que estaba libre.
  - Hacen lo mismo que su botón: con texto seleccionado, R, S y T lo marcan
    directamente; la misma tecla otra vez suelta la herramienta, igual que Esc.
  - Los **números 1 a 9** cogen las herramientas favoritas, en el orden de su
    barra.
  - Si se pulsan desde otro modo, se pasa a Estudiar para que se vea qué
    herramienta se lleva en la mano.
  - Solo valen cuando el teclado está en el documento: en el buscador o
    escribiendo una nota, una letra sigue siendo una letra.
  - La tecla de cada herramienta se dice en la ayuda que sale al dejar el ratón
    sobre su botón ("tecla R"), para no tener que aprenderse una lista.
  - **Ajuste nuevo** (Ajustes → General → Teclado): "Una tecla para cada
    herramienta", activado. Quien pulse teclas sin querer puede quitarlo.
  - Las teclas son fijas; elegir cada uno las suyas es la tarea P.4
    (decidido el 23/11/2026).
- **2.13a: escribir texto directamente sobre la página (15/11/2026).**
  Viene de la prueba de Julen: el cuadro de texto se escribía en un panel
  aparte, "como una nota", y no dejaba ajustar bien dónde, de qué tamaño ni
  con qué forma queda. Cambia la decisión de la 2.7 (escribir en un panel).
  - Con la herramienta de texto, un clic pone el cursor **en la propia
    página**: lo que se escribe se ve en su sitio, con su letra, su tamaño y su
    color, encima de lo que haya. La primera línea queda a la altura del clic.
  - **Intro** es otra línea. **Ctrl+Intro**, el botón "Hecho" o un clic fuera
    dejan el texto. **Esc** lo deja todo como estaba.
  - Un clic en otro sitio deja el texto y **empieza el siguiente ahí**: se
    anota a lo largo de la página sin volver a coger la herramienta.
  - **Siempre se puede volver a uno anterior:** con la herramienta en la mano,
    un clic sobre un texto ya puesto lo abre para seguir escribiendo o
    cambiarle el aspecto (sin la herramienta, doble clic o Intro).
  - Encima del texto hay una **barra pequeña**: letra más pequeña y más grande
    (A−, A+), **negrita** (N, o Ctrl+B), cuatro colores para escribir (negro,
    azul, rojo, verde) y, si el texto ya existía, "Borrar". El resto de colores
    y el tipo de letra siguen en la flecha del botón de la barra de arriba, y
    también cambian el texto que se está escribiendo.
  - Lo que se elige se recuerda: el siguiente texto sale igual, también otro
    día.
  - **Ancho a mano:** arrastrando el borde derecho del marco, el texto se
    estrecha o se ensancha y sus líneas se cortan solas. Doble clic en ese
    borde: vuelve al ancho de lo escrito. Sin tocarlo, el texto es tan ancho
    como su línea más larga y nunca se sale de la página.
  - Con un texto ya puesto y elegido (sin herramienta), además de las cuatro
    esquinas (que cambian el tamaño de la letra) hay **dos tiradores a los
    lados** que cambian el ancho sin tocar la letra. Doble clic, o Intro,
    vuelve a abrirlo para escribir.
  - **Negrita en PDF estándar:** se usa la variante negrita de las tres letras
    básicas (Helvetica, Times, Courier), que todos los lectores traen.
  - Dentro del PDF el texto se guarda tal como se escribió (sin los cortes de
    línea), y el ancho elegido y la negrita en dos datos propios del cuadro,
    para poder seguir cambiándolo después. Otros lectores lo ven igual.
  - Con la página girada (Ver → Girar) se sigue escribiendo en el panel de
    antes: es raro y así no hay que escribir de lado.
  - Las notas adhesivas no cambian: se escriben en su panel.
  - Sin probar en Adobe Reader ni con pantalla táctil real.
- **2.13b: flechas y símbolos dentro del texto (16/11/2026).**
  - En la barra del texto hay un botón **"→ ✓"** con 77 símbolos en grupos:
    flechas, marcas (✓ ✗ ★ ☐ ☑), puntos y figuras, números en círculo,
    matemáticas y letras griegas. Un clic lo escribe donde está el cursor.
  - **Tecleando sale la flecha:** `->` o `-->` da →, `<-` da ←, `<->` da ↔,
    `=>` da ⇒ y `<=>` da ⇔. Ctrl+Z justo después lo deja como se tecleó.
    **Ajuste nuevo** (Ajustes → General → Teclado), activado: "Al escribir
    un texto, -> se convierte en flecha".
  - **Dependencia nueva, aprobada por Julen el 15/11:** una letra libre. Las
    letras que todo lector de PDF trae (Helvetica, Times, Courier) no tienen
    flechas ni marcas. El programa lleva un archivo pequeño (10 KB) solo con
    esos símbolos, sacado de DejaVu Sans (licencia libre Bitstream Vera, con
    otro nombre como pide la licencia; aviso y licencia en "Acerca de"). La
    primera vez que se usa un símbolo en un documento, esa letra se guarda
    dentro del PDF (una sola vez), y así se ve en cualquier lector.
  - Se descartó dejar que el motor PDF eligiera la letra por su cuenta: metía
    varias letras enteras (casi 1 MB por documento), cambiaba el aspecto del
    texto con remates y perdía la negrita.
  - Las letras normales siguen con su letra de siempre; solo los símbolos
    usan la nueva. Dentro del PDF el texto es texto de verdad, con sus
    símbolos (otro lector lo puede copiar).
  - `packaging/make_symbol_font.py` rehace el archivo de la letra (solo hace
    falta si se añaden símbolos; usa fontTools, que el programa no lleva).
  - Las pruebas automáticas del programa empaquetado comprueban que la letra
    va dentro (`--check-symbols`).
  - De paso: Ctrl+Z dentro de un texto deshace lo tecleado (antes podía hacer
    falta pulsarlo dos veces).
  - Comprobado con el motor de Chrome. Sin probar en Adobe Reader.
- **2.13c: más formas y más cómodas (16/11/2026).**
  - **Formas nuevas** en el menú de Formas, cada una con su dibujito: flecha
    doble, flecha en codo (va en horizontal y luego baja o sube), triángulo,
    rombo y **llave** (arrastrando hacia la derecha sale "{", hacia la
    izquierda "}"; si es más ancha que alta, sale tumbada).
  - **Relleno claro** (casilla en el menú): recuadros, óvalos, triángulos y
    rombos se rellenan de un tono claro de su color, mezclado como un
    rotulador, así que el texto de debajo se sigue leyendo.
  - **Línea discontinua** (casilla en el menú), para cualquier forma.
  - **Mayús** mientras se suelta: líneas y flechas rectas (de 45 en 45
    grados), recuadros cuadrados y óvalos redondos.
  - **La forma recién dibujada queda elegida**, con sus tiradores, sin soltar
    la herramienta: se ajusta en el momento arrastrando un tirador, se mueve
    arrastrándola o se quita con Supr. Un arrastre en otro sitio empieza la
    siguiente.
  - Relleno y discontinua se recuerdan y van en las favoritas.
  - Todo es anotación PDF estándar (Line, PolyLine, Polygon, Square, Circle).
    Los polígonos guardan además qué forma son y entre qué dos puntos se
    dibujaron, para poder moverlos y cambiarlos de tamaño igual.
  - No hechas todavía: las marcas ✓ y ✗ como forma (ya se escriben como
    símbolo en el texto, en el tamaño y color que se quiera) y escribir texto
    dentro de un recuadro (de momento, texto encima del recuadro). Se
    retoman si se echan de menos.
  - Comprobado con el motor de Chrome. Sin probar en Adobe Reader.
- **2.13d: hoja en blanco, de rayas o cuadriculada (16/11/2026).**
  - Botón **Insertar hoja** (modo Estudiar): pone una hoja justo después de
    la página que se está leyendo, del mismo tamaño que ella, y la muestra.
    La flecha del botón ofrece **En blanco**, **De rayas** (renglones cada
    8 mm, como un cuaderno) y **Cuadriculada** (cuadros de 5 mm). Se recuerda
    la última elegida; por defecto, en blanco.
  - Las rayas y la cuadrícula son parte de la hoja (no anotaciones), en un
    azul claro que no estorba. Es una página PDF normal: cualquier lector la
    ve, y encima se puede escribir, dibujar y hacer formas como en cualquier
    otra.
  - Deshacer la quita y Rehacer la vuelve a poner; el diario la recupera tras
    un apagón. Miniaturas, número de páginas, búsqueda e índice siguen a las
    páginas movidas; las páginas ya dibujadas no parpadean.
  - Pendiente para la Fase 5 (Organizar): borrar o mover páginas sueltas.
    Una hoja añadida se quita, por ahora, con Deshacer.
  - Comprobado con el motor de Chrome. Sin probar en Adobe Reader.
- **2.13e: borrar anotaciones de otros programas (16/11/2026).**
  - Decidido por Julen: **solo borrar, con Deshacer**. Lo que otro programa
    puso (Edge, Adobe…) se puede elegir y quitar como lo propio: clic y
    Supr, el borrador, el botón derecho ("Borrar la anotación") o el botón
    Borrar de su nota. No se mueve, ni se cambia, ni se copia.
  - Vale para subrayados, resaltados, tachados, dibujos, líneas, recuadros,
    óvalos, notas, cuadros de texto, sellos, polígonos, ondulados e
    intercalados.
  - **Nunca se tocan** los campos de formulario, las firmas, los enlaces ni
    las zonas marcadas para tapar: no se ofrecen.
  - Una nota se va con su ventanita y con las respuestas que tenga.
  - Deshacer devuelve el mismo objeto, sin cambiar nada de él: se quita de
    la lista de anotaciones de la página y el objeto queda dentro del
    archivo. Sigue funcionando después de guardar.
  - Comprobado con anotaciones hechas por PyMuPDF imitando a otros
    programas. Sin probar con un PDF anotado de verdad en Edge o Adobe.

## Fase 2B – Documentos escaneados (OCR)
| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 2.15 | Detectar páginas escaneadas y ofrecer "Reconocer texto" | Abro un temario escaneado y me lo ofrece sin molestar | ✅ |
| 2.16 | OCR en español en segundo plano (progreso, cancelar), enderezando la imagen, guardado como capa de texto estándar | Reconozco un tema escaneado, sigo leyendo mientras tanto, y luego busco en él también en Adobe | ✅ |
| 2.17 | Rehacer el OCR de PDFs que ya traen uno malo (todo o páginas) | Un PDF con OCR malo pasa a buscarse bien | ✅ |
| 2.18 | Buscador y subrayado probados con texto de OCR real; búsqueda aproximada opcional | Subrayo y busco en un escaneado igual que en un PDF del BOE | ✅ |
| 2.19 | Versión 0.3 | Estudio un tema escaneado con el programa | ✅ Release v0.3.0 publicada (16/11/2026); superada por las siguientes |
| 2.19a | Textos tras la prueba del 16/11: moverlos después de ponerlos, A+ a la izquierda y A− a la derecha, sin fondo blanco al cambiarlos | Encajo un texto entre líneas del temario, lo muevo a su sitio y no tapa nada | ✅ |
| 2.19b | Elegir cualquier cosa con un clic (también con una herramienta en la mano) y borrarla con Supr | Hago clic en un subrayado, un dibujo o un texto y Supr lo borra | ✅ |
| 2.19c | Cambiar el color de lo ya puesto (subrayados, dibujos, formas, textos, notas) | Cambio un resaltado amarillo a verde sin borrarlo y hacerlo otra vez | ✅ |
| 2.19d | Arreglos de la revisión de la Fase 2: páginas giradas, texto a medio escribir, "Cambios sin guardar" tras guardar, lo borrado sigue en el archivo | Subrayo bien en una página guardada de lado y no pierdo un texto a medio escribir al cerrar | ✅ |
| 2.19e | Resto de la revisión de la Fase 2: Deshacer lo de otros programas tras guardar, recuperar texto reconocido, OCR a salvo de un apagón, letras de otros idiomas y menores | Quito una nota de Adobe, se guarda sola y Deshacer la devuelve; tras un apagón a mitad del OCR no empieza de cero | ✅ |

Notas de la Fase 2B:
- **2.15: detectar escaneados y ofrecer "Reconocer texto" (16/11/2026).**
  - Al abrir un documento, el ayudante mira todas sus páginas cuando no tiene
    nada que dibujar (de 10 en 10, sin frenar el desplazamiento). Una página es
    "escaneada" si casi no tiene texto y una imagen cubre al menos la mitad.
  - Si hay alguna, sale una franja encima del documento, sin interrumpir:
    "Este documento está escaneado…" (o "N de las M páginas…"), con
    **Reconocer texto**, **Ahora no** (vuelve a salir al abrirlo otra vez) y
    **No preguntar más en este documento** (se recuerda).
  - Ajuste: "Ofrecer reconocer el texto al abrir un documento escaneado"
    (activado por defecto).
  - Por ahora el botón reconoce la página que se está viendo (lo de la Fase 0).
    El documento entero, en segundo plano y guardado en el PDF, es la 2.16.
- **2.16: reconocer el documento entero (16/11/2026).**
  - "Reconocer texto" (en la franja o en el modo Estudiar) lee todas las páginas
    escaneadas, una tras otra, en un proceso aparte. Se sigue leyendo y
    desplazándose con normalidad: dibujar las páginas va siempre primero.
  - La franja muestra "Reconociendo el texto: página X de N" con una barra y
    **Cancelar**. Cancelar conserva las páginas ya leídas.
  - Antes de leer cada página se endereza: se mide la inclinación de las líneas
    (hasta 10°) y se gira la imagen; una página del revés o de lado se pone
    derecha (se reconoce porque al leerla no salen palabras comunes del español).
    "Limpiar" la imagen se queda en pasarla a gris: Tesseract ya separa la
    letra del fondo por su cuenta y con eso lee bien el ejemplo con ruido.
  - Lo leído se escribe como texto invisible estándar encima de cada palabra
    (la página se ve igual), con Helvetica y las letras de Windows, que tienen
    todas las del español; una letra que no esté sale como "?". Las palabras
    van rectas, no inclinadas como el escaneo: algunos lectores parten las
    líneas inclinadas incluso a mitad de palabra.
  - Todo se escribe al final como un solo cambio: Deshacer lo quita entero, se
    guarda en el PDF al guardar y va al diario (no se pierde con un apagón).
  - Si mientras tanto se mete o se quita una hoja, el texto sigue yendo a su página.
  - Arregla los fallos M10 (capa de texto mal en páginas giradas, palabras
    estrechas, letras que faltaban) y B6 (un proceso por página, sin contraseña)
    de la revisión de la Fase 0: ahora un solo proceso, y las imágenes las da el
    ayudante, así que funciona con contraseña y con cambios sin guardar.
  - Comprobado aquí con PyMuPDF y con Poppler (el motor de otros lectores): las
    palabras se encuentran en su sitio. **Sin probar en Adobe ni en Edge.**
  - Velocidad medida aquí: unos 2 segundos por página escaneada a 150 ppp.
- **2.17: volver a reconocer el texto (16/11/2026).**
  - El ayudante distingue también las páginas escaneadas que ya tienen texto
    (una imagen con texto invisible encima, de este programa o de otro).
  - "Volver a reconocer texto" está en la flecha de **Reconocer texto** (modo
    Estudiar) y en el buscador de funciones. Pregunta qué páginas: todas las
    escaneadas, la que se está leyendo o las que se escriban ("3-5, 8"). Solo
    se aceptan páginas escaneadas: el texto propio de un documento no se toca.
  - Si el documento no tiene páginas sin texto pero sí escaneadas con texto,
    **Reconocer texto** hace directamente esa pregunta.
  - Antes de escribir el texto nuevo se quita todo el texto invisible de esas
    páginas, el bueno y el malo. El texto visible y las imágenes no se tocan;
    solo se perdería un texto visible que esté justo debajo de una palabra
    invisible, cosa rara en un escaneo.
  - Deshacer devuelve exactamente el texto de antes (la página guarda una nota
    de cómo estaba). Funciona también después de guardar y si se reconoce dos
    veces seguidas.
  - No avisa solo de que un OCR es malo: medirlo bien sin un diccionario no es
    fiable. Se pide con el botón cuando la búsqueda falla.
- **2.18: buscar y subrayar en escaneados (16/11/2026).**
  - Pruebas automáticas con texto de OCR real (reconocido por el programa a
    partir de páginas escaneadas): tildes, la ñ que no es una n, frases que
    saltan de línea, palabra completa, y el resaltado cae sobre la palabra de
    la imagen.
  - Casilla nueva en el buscador: **Aproximada, para escaneados**. Trata como
    iguales las letras que el OCR suele confundir (1, l, | y !; 0 y o; rn y m;
    cl y d; 5 y s; 8 y b), no distingue la ñ y no tiene en cuenta los espacios
    (un OCR malo los pone y los quita). Con ella se apagan "Palabra completa" y
    "Coincidencia exacta". Por defecto está apagada.
  - Cuando una búsqueda no encuentra nada en un documento escaneado, el
    buscador sugiere probar la búsqueda aproximada.

- **2.19a–c: arreglos tras la prueba de Julen (16/11/2026).** Antes de la
  Fase 2C, como se hizo con la 2.13a–e.
  - 2.19a: el texto abierto lleva un asa a su izquierda (cuatro flechas) para
    moverlo; con la herramienta Texto en la mano, arrastrar un texto ya puesto
    lo mueve y un clic lo abre. En la barra, A+ va a la izquierda y A− a la
    derecha. Al cambiar un texto ya puesto, la página se dibuja sin él (el
    PDF no cambia) y el marco queda transparente: no tapa el temario. En el
    PDF guardado un texto nunca ha tenido fondo.
  - 2.19b: con el bolígrafo o las formas en la mano, un toque (sin arrastrar)
    sobre algo ya dibujado o escrito lo elige en vez de dibujar un punto; se
    puede arrastrar y Supr lo borra. Un trazo sigue dibujando, y un toque en
    un sitio vacío hace lo de siempre. Con un rotulador (resaltar, subrayar,
    tachar) en la mano, un clic sobre una marca la elige; arrastrar sigue
    marcando texto. Antes solo se podía elegir con las manos vacías.
  - 2.19c: sobre lo elegido sale una barra pequeña con los diez colores
    rápidos, "Más…" (cualquier color) y "Borrar". Un color cambia el de un
    resaltado, subrayado, tachado, dibujo, forma, nota o texto sin moverlo;
    Deshacer devuelve el de antes. Lo de otros programas solo ofrece Borrar.
    La barra se aparta mientras se arrastra y vuelve al soltar.
  - 2.19d: arreglos de la revisión de la Fase 2
    (`revision-codigo-fase-2.md`, A1, A2, M1 y M2). Las letras de una página
    guardada de lado (`/Rotate`) se leen ya en la página tal como se ve, así
    que seleccionar, buscar y subrayar caen en su sitio (comprobado contra los
    píxeles de la página, a 0, 90, 180 y 270 grados y con la página
    recortada). Guardar, Guardar como, cerrar la pestaña o el programa e
    imprimir guardan antes el texto o la nota que se está escribiendo.
    Guardar cuenta también el cambio que aún iba de camino. Al guardar se
    deja fuera lo que ya nada usa, así que lo borrado desaparece de verdad
    del archivo. Por eso, lo de otros programas borrado y luego guardado ya
    no se puede deshacer: el aviso lo dice y remite a Versiones anteriores.
    Pendiente de decidir con Julen: apuntar en el diario, cada pocos
    segundos, el texto a medio escribir (por un apagón mientras se escribe).
    Decidido el 22/11/2026 (sí, cada 3 segundos): tarea 2.26b.
  - 2.19e: el resto de la revisión de la Fase 2 (M3, M4, B1 a B6 de
    `revision-codigo-fase-2.md`), hecho en el hilo de la revisión (22/11/2026):
    - **Lo de otros programas se puede deshacer también después de guardar**
      (preocupación de Julen: con "Guardar solo mientras trabajo" se guardaba
      sin querer y ya no había vuelta). Al quitar una anotación de otro
      programa, la orden se lleva una copia de sus objetos (la anotación, su
      ventana, las respuestas y su aspecto; `Foreign.prepared`, que hace el
      ayudante justo antes de quitarla). Deshacer la vuelve a escribir con sus
      mismos números. Si es enorme (más de 4 MB o 64 objetos, por ejemplo un
      adjunto grande), no se copia: entonces nunca se guarda sola y, al
      guardar a mano, sale siempre el aviso "No se podrá deshacer".
    - Recuperar tras un apagón el texto reconocido que ya estaba guardado no
      da error: cada página apunta qué texto lleva (`/LectorPDFOCRId`) y
      aplicarlo otra vez no hace nada.
    - **Reconocer texto a salvo de un apagón:** cada página leída se guarda
      aparte al momento (carpeta `reconocido`, junto al diario; nunca en el
      PDF), por la huella de su imagen. Si se va la luz a mitad, al volver a
      pulsar "Reconocer texto" las páginas ya leídas no se leen otra vez. Al
      terminar bien se borran; lo que quede de una vez que no terminó, a los
      7 días.
    - Si el ayudante se cae con un cambio de camino, la ventana lo da por no
      hecho (antes podía quedarse pintado sin estar en el documento).
    - La copia de "Versiones anteriores" la hace el ayudante, no la ventana:
      un PDF enorme ya no la deja parada al guardar. Mirar si un PDF está
      firmado ya no recorre todas las páginas (en uno de 3.000, al instante).
    - Restaurar una versión deja la pestaña en su sitio (antes iba al final).
    - Textos con símbolos y letras de otros idiomas («Łódź», «Ştefan»,
      «Ελλάδα»): esas letras van con la fuente de los símbolos, que ahora
      las lleva (28 KB). Antes salían como «?».
    - Diario: quitar lo hecho y deshecho se hace de una pasada (con OCR de
      cientos de páginas, recuperar no se queda pensando).
    - B5 (pruebas circulares con páginas giradas) ya lo resolvió la 2.19d.

## Fase 2C – Herramientas de estudio
Ordenadas por uso diario.

| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 2.20 | Panel de anotaciones filtrable por color | Veo todos mis subrayados de un color y salto a cada uno | ✅ |
| 2.21 | Saltar a artículo, apartado o sección por su número | Escribo "art. 14" o "3.2" en cualquier documento y me lleva allí | ✅ |
| 2.22 | Marcadores propios | Marco artículos clave y vuelvo a ellos con un clic | ✅ |
| 2.23 | Modo repaso | Lo subrayado se tapa y lo descubro al hacer clic | ✅ |
| 2.24 | Márgenes ampliables | Añado margen a una página y escribo en él; se ve igual en Edge y Adobe | ✅ |
| 2.25 | Insertar hojas en blanco, de rayas o cuadriculadas | Meto una hoja cuadriculada para un esquema | ✅ (hecha en la 2.13d) |
| 2.26 | Código de colores propio (opcional, nada predefinido) | Si quiero, pongo nombre a mis colores; si no, no aparece nada | ✅ |
| 2.26b | Lo que se está escribiendo, a salvo de un apagón (decidido por Julen el 22/11) | Corto la luz a mitad de una nota y al volver la recupero | ✅ |
| 2.27 | Exportar resumen (PDF o Word) | Saco un documento con todo lo subrayado, ordenado por página | ✅ |
| 2.28 | Vista de dos documentos lado a lado | Veo el tema y la ley a la vez | ✅ |
| 2.29 | Biblioteca del temario | Elijo mi carpeta de temas, busco en todos y veo mi progreso | ✅ |
| 2.30 | Enlaces entre documentos (ver `docs/producto.md`) | Desde el tema 5, un clic abre la Constitución al lado en el artículo 14; si muevo el archivo, el programa lo encuentra o me deja corregirlo | ✅ |
| 2.31b | Arreglos de la revisión del código de la Fase 2C (todos los hallazgos) | Un enlace de otro programa a un archivo movido se corrige sin romperse | ✅ |
| 2.31 | Versión 0.4 | — | ✅ Release v0.4.0 publicada (22/11/2026) |

Notas de la Fase 2C:
- **2.20: panel de anotaciones (22/11/2026).**
  - Tercera pestaña del panel lateral (F4): **Anotaciones**, junto a
    Miniaturas e Índice. También con Ctrl+K → "Anotaciones" (modo Estudiar).
  - Lista todo lo puesto en el documento, en orden de lectura (página y de
    arriba abajo): resaltados, subrayados y tachados con las palabras que
    marcan, notas y textos con lo que dicen, dibujos y formas. También lo
    hecho con otros programas.
  - Arriba, un botón por cada color usado y "Todos"; debajo, qué ver: todo,
    subrayados y resaltados, notas y textos, o dibujos y formas.
  - Un clic lleva a su sitio y lo deja elegido, con su barra de color y
    Borrar. La lista se actualiza sola tras cada cambio.
  - El panel lateral es un poco más ancho (320 en vez de 222) para que quepan
    las tres pestañas; se puede estrechar arrastrando su borde.
  - Lo lee el ayudante de una vez (`core/annotation_list.py`); en un PDF de
    cientos de páginas solo se abren las que tienen anotaciones.
- **2.21: saltar a un artículo o apartado (22/11/2026).**
  - Se escribe en la casilla de la página (abajo, Ctrl+G) o con "Ir a
    artículo" (modo Estudiar, Ctrl+K). Un número solo sigue siendo una página.
  - Entiende "art. 14", "artículo 14 bis", "artículo único", "3.2" o
    "apartado 3", y "capítulo II" (o "2", o "segundo"), "título preliminar",
    "sección 1.ª", "disposición adicional primera" (o "DA 1"), "anexo",
    "tema 5", "libro", "parte"…
  - Busca el título al principio de una línea, que es donde están: "Artículo
    14." en el BOE, "3.2. Los derechos" en un temario. No se queda en el
    índice (líneas con puntos o con el número de página al final) ni en una
    frase que lo cita ("según el artículo 14"), salvo que no haya otra cosa.
  - Pone el título arriba de la pantalla. Escribir lo mismo otra vez lleva al
    siguiente con ese número (otra ley dentro del mismo documento) y, tras el
    último, vuelve al primero. Si no está, lo dice abajo.
  - Lo busca el ayudante, página a página, sin parar el dibujo
    (`core/places.py`). Necesita el texto del documento: en un escaneado,
    primero "Reconocer texto".
- **2.22: marcadores propios (22/11/2026).**
  - **Ctrl+M**, o el botón **Marcador** del modo Estudiar, guarda el sitio
    que se está leyendo (la parte de arriba de la pantalla). Se llama como el
    primer título que se ve ("Artículo 14.", "3.2 Los derechos…") o, si no
    hay ninguno, "Página N".
  - Salen los primeros en el **Índice** (F4), dentro de "Mis marcadores"; un
    clic vuelve al sitio exacto. Clic derecho (o F2 y Supr): cambiar nombre o
    quitar. Deshacer funciona como con todo.
  - Se guardan en el PDF como marcadores estándar, colgando de un apartado
    "Mis marcadores" al principio del índice del documento, que no se toca.
    Adobe y Edge los enseñan en su lista de marcadores. Una clave propia en
    cada uno (que los demás lectores no usan) permite cambiarlos después.
  - Se ordenan por su sitio en el documento, no por cuándo se pusieron.
- **2.23: modo repaso (22/11/2026).**
  - Botón **Modo repaso** del modo Estudiar (o Ctrl+K → "repaso"): todo lo
    resaltado y subrayado queda tapado con un bloque de su color. Un clic en
    un trozo lo destapa; otro clic lo vuelve a tapar. Esc o el mismo botón
    terminan, y al volver a empezar está todo tapado otra vez.
  - Lo tachado, las notas, los textos y los dibujos no se tapan.
  - No cambia nada del documento ni hace falta guardar: los bloques solo se
    pintan en la pantalla. Ocultar las anotaciones termina el repaso.
  - Posible mejora si Julen la echa en falta: repasar solo un color.
- **2.24: márgenes para apuntes (22/11/2026).**
  - Botón **Añadir margen** del modo Estudiar (o Ctrl+K → "margen"): dónde
    (a la derecha, a la izquierda, a los dos lados o abajo), cuánto
    (estrecho 3 cm, normal 5 cm o ancho 8 cm) y en qué páginas (la que se
    lee o todas). Recuerda la última elección; la primera vez, 5 cm a la
    derecha de esta página.
  - La página crece (se agrandan sus cajas estándar /MediaBox y /CropBox):
    el contenido no se mueve y el espacio nuevo queda en blanco. Notas,
    subrayados y enlaces siguen sobre su texto. En una página guardada de
    lado, "derecha" es la derecha tal como se ve.
  - Deshacer lo quita. Una página no puede pasar de 14 400 puntos (5 m), el
    máximo que aceptan los lectores.
  - Pendiente de comprobar en Edge y Adobe (prueba manual).
- **2.26: nombres propios para los colores (22/11/2026).**
  - No viene nada con nombre. Clic derecho sobre cualquier color (en el menú
    de colores de una herramienta, en la barra de lo elegido o en el panel de
    anotaciones) → **Ponerle nombre a este color…** ("Definiciones",
    "Plazos"…) o **Quitarle el nombre**.
  - El nombre sale al pasar el ratón ("Definiciones (amarillo)"), lo lee el
    lector de pantalla y aparece en cada fila del panel de anotaciones
    ("Pág. 3 · Resaltado · Definiciones").
  - Los nombres son de este ordenador (en los ajustes), valen para todos los
    documentos y no se guardan en el PDF: el PDF sigue siendo estándar.
- **2.26b: lo que se está escribiendo, a salvo de un apagón (22/11/2026).**
  - Mientras hay una nota o un texto abierto, cada 3 segundos se apunta en el
    diario cómo quedaría si se guardara ahora (solo si ha cambiado). Va en un
    archivo aparte del diario que se sustituye entero: nunca toca el PDF.
  - Tras un apagón, al abrir el programa se ofrece junto con el resto de
    cambios; recuperado, la nota o el texto aparecen puestos.
  - Al guardar la nota o cancelarla, ese apunte desaparece. Con "No guardar"
    se aparta con los demás cambios descartados.
- **2.27: exportar resumen (22/11/2026).**
  - Botón **Exportar resumen** del modo Estudiar (o Ctrl+K → "resumen"). Se
    elige dónde guardarlo y si es PDF o Word (.docx); recuerda el último
    formato. Propone "<tema> - resumen" junto al documento.
  - Dentro, página a página: lo resaltado (con su color de fondo), subrayado
    (subrayado y en su color) o tachado, las notas y los textos, cada uno con
    su tipo y el nombre propio de su color si lo tiene. Los dibujos no tienen
    palabras y no salen. Va todo el texto, sin cortar.
  - Incluye lo que se estaba escribiendo. No cambia el PDF. Al terminar se
    abre: el PDF en una pestaña, el Word con el programa del ordenador.
  - El .docx se escribe sin ninguna librería añadida; se ha comprobado que
    LibreOffice lo abre. Pendiente de abrirlo en Word (prueba manual).
- **2.28: dos documentos lado a lado (22/11/2026).**
  - Botón **Ver al lado** del modo Estudiar (o Ctrl+K → "lado", o clic
    derecho en una pestaña → "Ver al lado"). Con dos documentos abiertos pone
    el otro a la derecha; con más, pregunta cuál; con uno solo, pide abrir
    el segundo. La ventana se parte en dos mitades iguales (se puede mover la
    raya) y cada documento se ajusta a su mitad.
  - Cada documento sigue con su pestaña. Las herramientas, la barra de página
    y el zoom trabajan sobre la mitad en la que se hace clic; la de la derecha
    lo indica con su título en color ("Al lado: …").
  - La X de esa barra (o volver a pulsar el botón) deja de verlo al lado, sin
    cerrarlo. Cerrar uno de los dos vuelve a uno solo.
  - No se recuerda al cerrar el programa (las pestañas sí vuelven).
- **2.29: biblioteca del temario (22/11/2026).**
  - Botón **Biblioteca** del modo Estudiar (o Ctrl+K → "biblioteca"). La
    primera vez pide la carpeta del temario; se recuerda. Lista todos los PDF
    de la carpeta y sus subcarpetas, en orden natural ("Tema 2" antes que
    "Tema 10"). Doble clic abre el tema.
  - Progreso de cada tema: **leído** (hasta qué página se ha llegado, en %),
    **subrayados** (cuántos tiene guardados en el archivo) y **repasado**
    (cuándo se usó el modo repaso por última vez, o "Todavía no").
  - **Buscar en todos los temas** a la vez, con las reglas del buscador
    (tildes, ñ, palabras partidas…) y la opción "Palabra completa". Se ve el
    avance y se puede parar; doble clic en un resultado abre el tema en esa
    página con la búsqueda marcada.
  - Todo se lee en un proceso aparte, así que el programa no se queda
    parado. Como mucho 200 resultados por tema y 2000 temas por carpeta.
- **2.30: enlaces entre documentos (22/11/2026).**
  - **Crear:** selecciona unas palabras → clic derecho **"Enlazar a…"** (o el
    botón del modo Estudiar, o Ctrl+K → "enlazar"). También desde una nota
    (clic derecho → "Enlazar a otro documento…"). Se elige el documento entre
    los abiertos, los de la biblioteca u "Otro archivo…", y si se sabe, dónde
    ("art. 14", "3.2", o un número de página). El otro documento se abre al
    lado en ese sitio; se afina a mano y se pulsa **"Enlazar aquí"**.
  - Se guarda como enlace PDF estándar a otro archivo (GoToR) con la **ruta
    relativa** (p. ej. `../Leyes/Constitución.pdf`), la página y la altura.
    Las palabras enlazadas llevan una línea de puntos azul; al pasar el ratón
    dice a qué documento y página lleva. Se deshace con Ctrl+Z como todo.
  - **Abrir:** un clic en el enlace abre el otro documento **al lado**, en el
    sitio. Los enlaces a otros PDF hechos con otros programas también se abren.
  - **Archivo movido:** si no está donde dice el enlace, se busca por su
    nombre entre los abiertos y en la biblioteca; si aparece uno solo, se
    abre y se corrigen todos los enlaces a él (se puede deshacer). Si no,
    aviso **"Documento no encontrado"** con "¿Dónde está ahora?…" para
    elegirlo y corregir todos los enlaces de una vez.
  - Limitación: si el documento se guarda con "Guardar como" en otra carpeta,
    la ruta relativa ya no vale; al pulsar el enlace se busca como un archivo
    movido.

- **2.31b: arreglos de la revisión del código de la Fase 2C (22/11/2026).**
  Revisión completa en los archivos del proyecto (`revision-codigo-fase-2c.md`).
  - **A1:** corregir los enlaces a un archivo movido rompía los enlaces hechos
    con otros programas cuando su acción es un objeto aparte (pasaban a ir a
    «fitz: replace me!», y Deshacer no lo arreglaba). Ahora se cambia el
    archivo donde esté. Cada enlace corregido lleva una marca con el nombre
    del cambio (`/LectorPDFMended…`), y Deshacer solo vuelve atrás esos: los
    que ya iban al archivo nuevo se quedan como estaban.
  - **M1:** un margen en una página cuyas cajas (/MediaBox, /CropBox) vienen
    del árbol de páginas no se veía: ahora se leen de ahí.
  - **M2:** la altura de un enlace (/XYZ) se cuenta desde la parte de arriba
    de la página según sus cajas, no desde su alto: con un margen abajo, Adobe
    llevaba al sitio equivocado. En páginas guardadas de lado, solo la página.
  - **M3:** buscar los temas de la carpeta de la biblioteca mira como mucho
    50 000 archivos y carpetas (las más cercanas primero): una carpeta elegida
    por error (el disco entero) ya no deja el programa parado.
  - **B1:** la biblioteca actualiza cada tema sin recorrer la lista entera
    (con 2000 temas se notaba). **B2:** un tema que rompe el proceso que los
    lee se marca "No se puede abrir" y se sigue con los demás.
  - **B3:** el borrador del diario solo se escribe cuando cambia lo escrito
    (antes, cada 3 segundos aunque no cambiara). **B4:** una línea con solo
    "3.2" es un título, no una línea del índice. **B5:** el resumen puede
    sustituir a uno anterior abierto en una pestaña (se cierra y se vuelve a
    abrir); si esa pestaña tiene cambios sin guardar, no lo pisa.

## Fase 3 – Rellenar y firma manuscrita
| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 3.1 | Rellenar formularios PDF | Relleno un formulario oficial y se ve bien en otros lectores | ✅ |
| 3.2 | Escribir en PDFs sin campos | Escribo mis datos encima de un documento escaneado | ✅ |
| 3.3 | Mis datos (nombre, DNI, dirección…) | Pongo mi DNI en un formulario con un clic | ✅ |
| 3.4 | Sellos y marcas rápidas (✓, ✗, fecha, sellos propios) | Marco casillas de un documento sin campos | ✅ |
| 3.5 | Crear y guardar firma e iniciales (dibujar, escribir, importar imagen sin fondo) | Tengo mi firma guardada | ✅ |
| 3.6 | Firmar con un clic: colocar, mover, redimensionar, fecha automática | Firmo un contrato en segundos | ✅ |
| 3.7 | Iniciales en todas las páginas | Con un clic pongo iniciales en todas las hojas | ✅ |
| 3.8 | Versión 0.5 | — | ✅ Release v0.5.0 publicada (22/11/2026) |
| 3.8b | Arreglos de la revisión del código de la Fase 3 (todos los hallazgos) | Lo escrito en una casilla se guarda al pulsar Guardar; «Mis datos» pone cada dato en su campo | ✅ |

Notas de la Fase 3:
- **3.1: rellenar formularios PDF (22/11/2026).**
  - Al abrir un formulario lo dice en la barra de abajo. Los campos se ven con
    un tono azul claro para saber dónde rellenar (`PdfView.highlight_fields`).
  - **Clic en un campo de texto:** se escribe encima, con letras de su tamaño.
    Intro lo guarda; **Tab** lo guarda y pasa al siguiente (Mayús+Tab, al
    anterior); Esc lo deja como estaba; un clic fuera también lo guarda. En
    los de varias líneas, Intro es salto de línea y Ctrl+Intro termina.
  - **Casillas** y **opciones redondas:** un clic las marca o desmarca.
    **Desplegables y listas:** un clic muestra las opciones ("Dejar en
    blanco" para vaciar un desplegable). Los desplegables que admiten texto
    propio se escriben, con sugerencias.
  - Solo con el teclado: **Rellenar campos** (modo Rellenar y firmar, o
    Ctrl+K) lleva al primer campo; Tab recorre todos y Espacio marca o
    despliega.
  - Los campos de solo lectura no se cambian (lo dice al pulsarlos).
  - Cada campo rellenado es una orden (`core/forms.py`, `FillField`): se
    deshace, va al diario y lo que se está escribiendo entra en el borrador
    del diario cada pocos segundos. Se guarda como formulario PDF estándar y
    el aspecto del campo se dibuja de nuevo, así que Adobe y Edge lo ven.
  - Fuera por ahora: campos de firma (Fase 4), botones, cálculos y
    JavaScript de los formularios.
- **3.2: escribir en PDFs sin campos (22/11/2026).**
  - El botón **Escribir** del modo Rellenar y firmar coge la misma herramienta
    de texto del modo Estudiar (se escribe sobre la página, en el sitio del
    clic, con su letra, tamaño y color, y se mueve después). Sirve igual en
    escaneados y en cualquier PDF sin campos. Se guarda como texto PDF estándar.
  - No hacía falta otra herramienta: tener dos "escribir" distintos
    confundiría. Si al probarlo con documentos reales falta algo (por ejemplo,
    que el texto se ajuste solo a la línea), se añade.
- **3.3: Mis datos (22/11/2026).**
  - Botón **Mis datos** (modo Rellenar y firmar). La primera vez pide los
    datos: nombre, apellidos, DNI/NIE, fecha de nacimiento, dirección, código
    postal, localidad, provincia, teléfono y correo. Se guardan solo en los
    ajustes de este ordenador (`mis_datos`); nunca se envían. Se cambian con
    "Editar mis datos…" (en ese menú o con Ctrl+K).
  - El botón abre un menú: **"Rellenar el formulario con mis datos (N
    campos)"** pone cada dato en los campos vacíos que lo piden, reconocidos
    por su nombre ("D.N.I.", "N.I.F./N.I.E.", "Domicilio", "C.P.", "Nombre y
    apellidos"…; `core/my_data.py`). Es un solo cambio: Ctrl+Z lo quita todo.
    En los desplegables elige la opción que coincide ("bizkaia" → "Bizkaia").
  - Cada dato del menú se puede poner suelto: en un PDF sin campos, se elige
    y se hace clic donde va (queda como texto). Con clic derecho en un campo,
    "Poner mis datos" ofrece cualquiera.
  - Los campos que ya tienen algo no se tocan.
- **3.4: Sellos y marcas rápidas (22/11/2026).**
  - Botón **Sellos** (modo Rellenar y firmar, también con Ctrl+K). Abre un
    menú: ✓ Marca, ✗ Cruz, ● Punto, Fecha de hoy, «Recibido» y los sellos
    propios. Se elige uno y se hace clic donde va; sigue en la mano para
    marcar más casillas, hasta Esc o volver a pulsar el botón.
  - Las marcas son trazos dibujados (tinta PDF estándar), no letras: se ven
    igual en cualquier lector, tenga las fuentes que tenga. La fecha
    (dd/mm/aaaa, en negro) y los sellos (rojo, negrita) son texto PDF estándar.
    Todo se mueve, borra y deshace como cualquier dibujo o texto.
  - "Nuevo sello…" guarda un sello con las palabras que se quiera (hasta 12,
    en los ajustes `sellos/propios`); "Quitar un sello" lo olvida.
    "Tamaño" elige entre cuatro (12 puntos por defecto, el de una casilla) y
    se recuerda.
- **3.5: Crear y guardar la firma y las iniciales (22/11/2026).**
  - El botón **Firmar** la primera vez abre "Mi firma"; desde entonces da un
    menú para cambiarla, crear o cambiar las iniciales y quitarlas (en la 3.6
    se añade ponerla en el documento). También "Mi firma e iniciales" con
    Ctrl+K.
  - Tres formas, en pestañas: **Dibujar** (ratón, dedo o lápiz; con lápiz el
    trazo es más grueso donde se aprieta), **Escribir** (el nombre de Mis
    datos con una letra manuscrita de las que trae Windows: Segoe Script, Ink
    Free, Lucida Handwriting…; las iniciales salen solas, "A. E. G.") y
    **Desde una imagen** (una foto o un escaneado de la firma en papel).
    Tinta negra o azul.
  - De la foto se quita el papel: el tono más común de la parte clara se
    vuelve transparente y la tinta conserva su color, con bordes suaves. Todo
    se recorta a la tinta (`core/my_signature.py`, sin dependencias nuevas).
  - Se guarda como imagen PNG con fondo transparente en la carpeta de datos
    del programa (`firma/firma.png`, `firma/iniciales.png`), solo en este
    ordenador. Quitarla pregunta antes; lo ya firmado no cambia.
- **3.6: Firmar con un clic (22/11/2026).**
  - **Firmar** → "Poner mi firma" (o "Poner mis iniciales") y un clic donde
    va. La primera vez, después de crear la firma, ya queda en la mano. Sale a
    140 puntos de ancho (las iniciales, 48), centrada en el clic y siempre
    dentro de la página. Esc o el botón otra vez la dejan sin ponerla.
  - Se mueve y se cambia de tamaño como cualquier dibujo (sin deformarse: el
    tamaño crece por igual a lo ancho y a lo alto), se copia, se borra y se
    deshace. En el panel de anotaciones sale como "Firma".
  - **Fecha automática**: debajo de la firma se escribe la fecha de hoy
    (dd/mm/aaaa), en el mismo cambio (Ctrl+Z quita las dos). Se puede quitar
    en el menú de Firmar ("Poner la fecha de hoy debajo de la firma"); se
    recuerda (`firma/fecha`). Las iniciales van sin fecha. La fecha es un
    texto normal: se mueve aparte.
  - Se guarda como anotación de imagen estándar (sello con imagen y fondo
    transparente; `core/pictures.py`), que ven todos los lectores. En páginas
    giradas la imagen se gira por dentro para que se vea derecha.
  - **Al guardar lo recién firmado** (Ctrl+S) pregunta una vez: "Guardar como
    «contrato-firmado.pdf»" (lo propuesto) o "Guardar en el mismo". Si el
    nombre ya acaba en "-firmado" no pregunta. El guardado automático (si se
    activó) no pregunta; el original queda en "Versiones anteriores".
  - Limitación: como toda anotación, se oculta con "Ocultar anotaciones" (y
    al imprimir sin anotaciones).
- **3.7: Iniciales en todas las páginas (22/11/2026).**
  - **Firmar → "Poner mis iniciales en todas las páginas"** (o Ctrl+K,
    "Iniciales en todas las páginas"). Si aún no hay iniciales, primero se
    crean. Un clic en la página donde van y se ponen en el mismo sitio de
    todas.
  - "El mismo sitio" es a la misma distancia de los bordes más cercanos: unas
    iniciales en la esquina de abajo a la derecha quedan en esa esquina
    también en una página apaisada o de otro tamaño. Nunca se salen de la
    página.
  - Es un solo cambio: Ctrl+Z las quita de todas. Cada una se puede mover o
    borrar después por separado.
- **3.8b: arreglos de la revisión del código de la Fase 3 (22/11/2026).**
  Revisión completa en los archivos del proyecto (`revision-codigo-fase-3.md`).
  - **A1:** lo que se está escribiendo en una casilla del formulario cuenta al
    guardar, cerrar, imprimir o actualizar (`finish_writing` también cierra la
    casilla). Antes, Ctrl+S decía "No hay cambios" y cerrar lo perdía.
  - **A2:** «Mis datos» aparta primero los campos de otra persona o de otra
    cosa (representante, empresa, padre, madre, cónyuge…, "lugar/provincia/país
    de nacimiento", "tipo de…") y deja "solicitante, interesado, titular…" para
    el final: "DNI del solicitante" es el DNI. "Primer apellido" y "Segundo
    apellido" se reparten los apellidos (con "de la", "del"… unidos al que
    sigue); "Apellidos y nombre" se escribe "García López, Ana".
  - **A3:** casillas con un mismo nombre y un valor cada una (Sí / No) son una
    sola respuesta: se marca solo la elegida y el valor se escribe como nombre
    PDF (`/No`), como las opciones redondas.
  - **M1:** en los desplegables con código y nombre (`[(28) (Madrid)]`) se ve y
    se elige el nombre; se escribe el código (lo que pide el estándar) y la
    casilla se dibuja con el nombre.
  - **M2:** al abrir un documento, el ayudante lee los campos de todas las
    páginas de una vez (`RenderService.want_fields`, solo páginas con
    anotaciones): «Mis datos», Tab y "Rellenar campos" llegan a todo el
    formulario, no solo a las páginas vistas.
  - **M3:** la propuesta de guardar como "-firmado" sale en cualquier
    guardado pedido (también "Guardar" al cerrar, "Guardar todos" y "Al cerrar:
    Guardar siempre"), no solo con Ctrl+S. Si se cancela la ventana de elegir
    archivo, se vuelve a preguntar. Deshacer la firma quita la pregunta
    (`signed_by_hand` mira si queda alguna firma puesta sin deshacer).
  - **M4:** una foto del móvil se gira según su nota EXIF antes de quitarle el
    fondo (`upright_picture`); antes salía de lado.
  - **B1:** iniciales en todas las páginas es una orden `AddPictures` que
    guarda la imagen una vez (antes, una vez por página: 2 MB en el diario con
    100 páginas). **B2:** si la fecha no cabe bajo la firma, va encima.
    **B3:** un sello se coloca entero dentro de la página. **B4:** los campos
    de contraseña enseñan puntos. **B5:** los campos ocultos no se leen ni se
    tiñen. **B6:** una lista con varias opciones elegidas no se cambia (PyMuPDF
    solo sabe escribir una): lo explica en lugar de perder las otras.
  - **B7 (forma de trabajar):** GitHub añade «Co-authored-by: Claude» al
    fusionar con *squash* cuando los commits de la rama los firma "Claude"; el
    robot "Sin firmas" no lo ve. Regla nueva en CLAUDE.md, sección 8.

## Fase 4 – Firma con certificado digital
| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 4.1 | Firmar con certificado instalado en Windows (FNMT), partiendo de la prueba 0.8 | El PDF firmado sale válido en VALIDe y en Adobe | ✅ válido en Adobe con tu certificado FNMT real (23/11) y en VALIDe (01/12/2026) |
| 4.2 | Firmar con archivo .p12/.pfx | Ídem | 🔶 hecho; falta tu prueba con tu copia .pfx del certificado FNMT |
| 4.3 | Firma visible o invisible; sello de tiempo opcional; recordar preferencias | Firmar es elegir dónde y poner el PIN | ✅ visible, invisible y con sello de tiempo válidas en Adobe (23/11); visible válida en VALIDe (01/12) |
| 4.4 | Firmar varios documentos de una vez | Firmo 10 documentos poniendo el PIN una vez | ✅ probado con tu certificado FNMT el 23/11: 3 de 3 firmados sin volver a pedir el PIN |
| 4.5 | Firmar con DNIe y lector de tarjetas | Firmo con el DNIe (cuando tenga lector) | 🔶 hecho (PR 90); falta tu prueba con el DNIe y un lector |
| 4.6 | Ver y verificar firmas existentes | Abro un PDF firmado y me dice quién lo firmó y si es válido | 🔶 hecho (PR 91); falta tu prueba con PDFs firmados por otros (de la administración, de una empresa) |
| 4.7 | Versión 0.6 | — | ✅ Release v0.6.0 publicada (23/11/2026) |
| 4.8 | Arreglos de la revisión del código de la Fase 4 | Todo lo de la revisión arreglado y probado | ✅ hecho (PR 93); la firma en el hueco y anotar un PDF firmado, probados en tu ordenador el 23/11; lo que queda está en `docs/pruebas-pendientes.md` |

Notas de la Fase 4:
- **4.1: Firmar con el certificado instalado en Windows (22/11/2026).**
  - Parte de la prueba 0.8 (el puente con Windows: la clave nunca sale de
    Windows y el PIN o la contraseña los pide Windows en su ventana).
  - **Se firma lo que se ve:** si el documento tiene cambios sin guardar,
    pregunta "Guardar y firmar" y firma después de guardar.
  - **Dónde va:** propone una copia «nombre-firmado.pdf», que se abre en una
    pestaña nueva. Si el documento ya es un «-firmado» (por ejemplo, después
    de firmarlo a mano), se firma en su sitio: la pestaña suelta el archivo un
    momento, se guarda cómo estaba en "Versiones anteriores" y vuelve a abrirse
    en la misma página. Si otro programa lo tiene abierto, no se toca y se avisa.
  - El certificado usado la última vez sale elegido la próxima
    (`firma/certificado`, solo la huella del certificado; nunca el PIN).
  - El aviso final dice quién firma ("firmado por …").
  - Comprobado aquí con certificados de prueba. **Falta la prueba de Julen con
    el certificado FNMT real** y la validación en VALIDe y Adobe.
- **4.2: Firmar con un archivo .p12 o .pfx (22/11/2026).**
  - Ya funcionaba desde la prueba 0.8 ("Usar un archivo .p12 o .pfx…" en la
    misma ventana). Ahora el programa recuerda **dónde está** el archivo
    (`firma/archivo`) y la próxima vez ofrece un botón «Usar «mio.pfx»»: solo
    hay que poner la contraseña, que nunca se guarda.
  - Un certificado caducado (o que aún no vale) o que no sirve para firmar se
    rechaza al abrirlo, con una explicación, en vez de hacer una firma que
    VALIDe daría por mala.
- **4.3: Firma visible o invisible y sello de tiempo (22/11/2026).**
  - **Por defecto, visible:** al pulsar "Firmar con certificado", un recuadro
    azul discontinuo sigue al ratón y un clic dice dónde va (Esc cancela).
    Luego, el certificado y el PIN. El recuadro (6 × 2 cm) lleva la firma
    manuscrita guardada a la izquierda, si la hay, y "Firmado digitalmente
    por", el nombre del certificado y la fecha. Es el aspecto estándar del
    campo de firma (se ve igual en otros lectores) y sale derecho en páginas
    giradas.
  - **Ajustes → Firma** (pestaña nueva): visible o invisible, firma manuscrita
    en el recuadro sí/no, sello de tiempo sí/no y su servidor.
  - **Sello de tiempo: apagado por defecto**, para que nada salga del
    ordenador sin pedirlo (principio 1). Solo se envía una huella del
    documento. Servidor por defecto: DigiCert (gratuito, Adobe confía en él);
    se puede cambiar por otro, por ejemplo uno español cualificado. Sin
    conexión, avisa y ofrece firmar sin sello.
  - Sin dependencias nuevas: el sello se pide con la biblioteca estándar de
    Python.
- **4.4: Firmar varios documentos de una vez (23/11/2026).**
  - "Archivo → Firmar varios documentos…" (y Ctrl+K "firmar varios"): una
    lista de documentos (añadir del ordenador o los que están abiertos), y
    dónde va la firma: visible en una esquina de la primera o la última
    página (por defecto, abajo a la derecha de la última), o invisible. Se
    recuerda lo elegido.
  - El certificado se elige **una vez**. Con un certificado de Windows la
    clave se abre una sola vez para todo el lote, así Windows o la tarjeta
    pueden pedir el PIN una sola vez (depende de cómo esté protegido el
    certificado: con algunos, Windows lo pide en cada firma). Con un archivo
    .pfx, la contraseña se pone una vez.
  - Cada documento se guarda como «nombre-firmado.pdf» en su carpeta; si ese
    nombre ya existe, «nombre-firmado (2).pdf». Los originales no se tocan.
  - Si uno no se puede firmar (contraseña, dañado), se dice al final y los
    demás siguen. "Parar" o cancelar el PIN para el lote. Si falla el sello de
    tiempo, pregunta una vez si seguir sin él.
  - Los documentos abiertos con cambios sin guardar se firman como están
    guardados, y la ventana lo avisa.
- **4.5: Firmar con el DNIe y otras tarjetas (23/11/2026).**
  - **Sin dependencias nuevas:** en Windows, con el controlador del DNIe
    instalado (Windows Update lo suele poner solo; si no, el de
    dnielectronico.es), los certificados de la tarjeta aparecen en el almacén
    de Windows al meterla en el lector, y Windows pide el PIN en su ventana.
    Así se usa el mismo camino de la 4.1, en vez de PKCS#11 (que habría
    necesitado otra biblioteca y el módulo del DNIe aparte).
  - El DNIe trae dos certificados: «(FIRMA)» y «(AUTENTICACIÓN)». Se elige
    solo el de FIRMA; el otro sale apagado con la explicación "es el de
    identificarse". Los dos llevan la marca "DNIe".
  - Botón **Actualizar** en la ventana del certificado, para volver a mirar
    después de meter la tarjeta. Si no hay ninguno, la ventana lo sugiere.
  - Plan B si el DNIe no aparece en Windows: PKCS#11 con pyHanko (se
    decidiría entonces, porque añade una dependencia).
- **4.6: Ver y comprobar las firmas de un PDF (23/11/2026).**
  - Al abrir un PDF firmado, la barra de abajo lo dice. "Rellenar y firmar →
    Comprobar firmas" muestra cada firma en palabras sencillas: ✔ "Firma
    válida", ⚠ "Firma correcta, pero no se reconoce quién emitió el
    certificado" o ✖ "Firma rota" / "Se ha cambiado después". Debajo: quién
    firmó, quién emitió el certificado, la fecha (y si lleva sello de tiempo)
    y qué se añadió después (otras firmas, campos rellenados, notas). Las
    firmas visibles tienen "Ir a la firma".
  - **Sin internet** (principio 1): se comprueba que lo firmado no ha
    cambiado y que el certificado viene de una autoridad en la que confía
    Windows (la FNMT y la del DNIe lo están). No se mira si el certificado
    se ha anulado; la ventana lo dice y remite a VALIDe para la comprobación
    oficial.

- **4.8: Revisión del código de la Fase 4 (23/11/2026).** Informe completo en
  la carpeta del proyecto (`revision-codigo-fase-4.md`). Arreglado:
  - **Un problema con la clave para el lote** (PIN equivocado, tarjeta fuera,
    tarjeta bloqueada): antes seguía con los demás documentos pidiendo el PIN
    otra vez, y el DNIe se bloquea tras tres PIN mal. Los avisos lo dicen en
    palabras (`windows_store.WrongPin`, `CardBlocked`, `NoCard`).
  - **PDF con permisos y con contraseña:** se firman con la contraseña con la
    que se abrieron (ninguna si solo tienen permisos) y siguen protegidos. Si
    el autor no permite rellenar ni firmar, no se firma (`NotAllowed`), como
    en Adobe. Al firmar varios, los abiertos usan su contraseña.
  - **Limitación conocida:** los PDF con contraseña de apertura protegidos por
    PyMuPDF (y otros programas que guardan la protección dentro del final del
    archivo) no se firman: el resultado no lo podría leer PyMuPDF. Resuelto en
    la tarea 5.7 para lo que escribe este programa: lo que protege o guarda
    con contraseña se puede firmar después (`protection.protection_apart`).
  - Firma visible bien colocada en páginas giradas y recortadas; un campo de
    texto «Firma1» ya no impide firmar; la ventana del PIN va sobre la ventana
    principal; mientras se firman varios, la ventana principal espera; no se
    firma encima de otra pestaña con cambios; Comprobar firmas acepta
    certificados con solo "firma digital" y usa las autoridades intermedias
    de Windows; la cadena de un .p12 se completa con las de Windows; Intro
    coloca la firma visible sin ratón; reloj de espera al firmar.
  - **Dos ideas aprobadas por Julen (23/11/2026), hechas en la misma tarea:**
    - **Firmar dentro del hueco de firma** que trae el documento («Firma del
      trabajador»…), como Adobe: al pulsar Firmar con certificado el hueco se
      resalta y un clic dentro firma en él, con su tamaño (Intro: en el hueco).
      Un clic fuera hace una firma nueva. No se crea un segundo campo.
      (`signing.empty_signature_fields`, `Visible.field`.)
    - **Guardar un PDF firmado añadiendo los cambios al final**, como Adobe:
      notas, subrayados, dibujos, sellos y campos rellenados ya no rompen las
      firmas, y no se avisa. Se sigue avisando (y entonces sí la rompen) con
      márgenes, hojas añadidas, texto reconocido y marcadores, también si se
      deshacen antes de guardar. Un PDF firmado nunca se guarda solo.
      Comprobar firmas distingue "se añadieron notas" de "cambiado" mirando
      las páginas (pyHanko es demasiado estricto con lo que escribe MuPDF).
      Lo borrado después de firmar sigue dentro del archivo, en la parte
      firmada (así funciona la firma; Adobe hace lo mismo). Un archivo
      reparado al abrirlo se reescribe entero. (`saving.keeps_signatures`,
      `PdfView.breaks_signatures`, `signature_check._looked_at_by_hand`.)

## Pruebas con Adobe (23/11/2026)
Julen quiere desinstalar Adobe Reader: antes se hacen de una vez todas las
pruebas que necesitan Adobe, con PDF de muestra creados con el propio código
del programa (anotaciones, formulario, enlace a otro PDF, hueco de firma,
PDF protegido). Resultados y fallos se apuntan aquí.
- **Arreglado:** un trazo hecho con presión del lápiz y sin transparencia
  guardaba en su aspecto la orden «/H gs» sin el estado gráfico «H» al que
  se refiere (MuPDF avisa «cannot find ExtGState resource 'H'»; Adobe puede
  marcarlo como error de la página). Ahora solo se nombra si existe
  (`drawing._draw_pressed`). Los PDF ya guardados se siguen viendo bien en
  este programa y en Edge.
- **Resultado (23/11/2026, hecho por Claude en el ordenador de Julen con la
  0.7.0):** todo bien. Firma FNMT válida en Adobe; firma en el hueco de un
  contrato (con clic y con Intro) sin campo nuevo; subrayar y guardar un PDF
  firmado no pregunta y la firma sigue válida («cambios permitidos»); un margen
  en un PDF firmado avisa; el PDF protegido firmado sigue sin dejar imprimir;
  firma invisible con sello de tiempo; firmar varios (3 de 3, sin pedir PIN,
  abajo a la derecha de la última página); anotaciones, colores, trazo con
  presión, formas, sellos, firma manuscrita, margen, hoja de rayas, marcador,
  capa de OCR y enlace a otro PDF se ven igual en Adobe; una nota hecha en
  Adobe se borra en el programa; el formulario relleno se ve y se edita en
  Adobe; texto griego y ruso (también en negrita) igual en Adobe; un PDF
  abierto a la vez en Adobe avisa al guardar y no se pierde nada.
- **También probado en el programa:** saltar a página y a artículo
  (`art. 14`, `disposición transitoria quinta`, `art. 900` dice que no está),
  buscar sin tildes con la vista girada, la ñ no es n, copiar texto,
  pestañas, modo lectura, Ctrl+K, imprimir (la ventana y sus avisos),
  «Buscar versiones nuevas», índice y miniaturas, marcador con Ctrl+M, modo
  repaso, ver al lado, exportar resumen, versiones anteriores, enlace que abre
  la ley al lado, zoom al 600 % nítido, cursor de lectura (F7), lista de
  teclas, y al cerrar y abrir vuelven las pestañas.
- **Detalles pequeños vistos, arreglados (23/11/2026, Julen dijo que sí):**
  - al deshacer todo hasta como estaba guardado ya vuelve a poner «Guardado»
    y al cerrar no pregunta (`PdfView` cuenta los pasos desde lo guardado);
  - el recuadro de la firma visible tiene fondo blanco y se lee bien aunque
    caiga sobre texto (`signing.appearance`);
  - el programa recuerda el tamaño y el sitio de la ventana, también si
    estaba maximizada (ajuste `ventana`).
- **Barra de herramientas que se desliza (23/11/2026, pedido por Julen):**
  cuando las herramientas de un modo no caben, ya no se esconden tras una
  flechita que abre una segunda fila: siguen en una sola fila que se desliza
  hacia los lados, con una flecha clara a cada lado (mantenerla pulsada sigue
  deslizando), la rueda del ratón y el dedo. Con Tab, la herramienta a la que
  se llega se pone a la vista (`app/ui/tool_strip.py`).
- **Documentos de pruebas:** las listas de las fases 0 a 4 y de las mejoras
  se juntan en `docs/pruebas-pendientes.md`, solo con lo que falta. La de la
  Fase 5 sigue aparte.
- **Sin probar (necesitan a Julen o algo que no hay):** lápiz y pantalla
  táctil, NVDA, DNIe y lector de tarjetas, poner PIN o contraseñas (.pfx, PDF
  con contraseña), cerrar a la fuerza con el Administrador de tareas, Edge,
  exportar a Word, imprimir en papel, casillas Sí/No en Adobe (no había
  formulario con ellas), crear Mis datos o la firma manuscrita (son datos de
  Julen) y biblioteca del temario.

## Mejoras pendientes de fases anteriores (antes de la Fase 5)
Decididas por Julen el 23/11/2026: se hacen todas, una tarea por pull request,
antes de empezar la Fase 5. Cada una se fija en cómo lo hacen los programas
conocidos (Adobe Reader, Edge, Chrome, Foxit, Word), copia lo bueno, mejora lo
malo y trae sus ajustes con valores por defecto que sirven sin tocar nada.

| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| P.1 | Letras de cualquier idioma europeo en los cuadros de texto (griego antiguo, cirílico, vietnamita, subíndices como H₂O), también en negrita, con la fuente metida en el PDF | Escribo «Ἀθῆναι, Москва, H₂O» en la página, guardo y se ve igual en Edge y Adobe | ✅ hecho; letras de otros idiomas, vistas en Adobe (23/11) |
| P.2 | "Dormir" las pestañas que llevan rato sin verse, como Edge, con un tope de memoria; ajuste para apagarlo | Con 20 temas abiertos el programa gasta mucho menos; al volver a una pestaña dormida aparece en su página en un momento | ✅ hecho; con pruebas automáticas, publicado desde la 1.0 |
| P.3 | Zoom alto dibujado por trozos (solo lo que se ve), como Adobe y los mapas | Al 800 % una letra pequeña se ve nítida, sin esperas ni gastar cientos de MB | ✅ hecho; con pruebas automáticas, publicado desde la 1.0 |
| P.4 | Elegir la tecla de cada herramienta y función, como los controles de un videojuego | En Ajustes → Teclado cambio la tecla de Subrayar, me avisa si choca con otra y "Restablecer" vuelve a las de siempre | ✅ hecho; con pruebas automáticas, publicado desde la 1.0 |
| P.5 | El lector de pantalla (NVDA) lee el texto de las páginas, como en Adobe, Edge y Chrome | Con NVDA, entro en el documento y me lee la página; me muevo por líneas con las flechas | 🔶 hecho; falta tu prueba |

Lo que queda por probar en Windows está en
[`docs/pruebas-pendientes.md`](docs/pruebas-pendientes.md).

**Versión 0.7.0 (23/11/2026, decidido por Julen):** reúne los arreglos de la
revisión de la Fase 4 (tarea 4.8: firmar en el hueco, anotar un PDF firmado sin
romper la firma), las mejoras P.1–P.5 y el arreglo de los trazos con presión,
para probarlo todo en su ordenador antes de la Fase 5. Falta que Julen cree la
Release v0.7.0. (La Fase 5 no salió como 0.8: va directamente en la 1.0, tarea 5.9.)

Notas de las mejoras:
- **P.1: Letras de cualquier idioma europeo en los cuadros de texto (23/11/2026).**
  - Antes ya iban el griego moderno, el polaco o el rumano. Faltaban el griego
    antiguo («Ἀθῆναι»), el cirílico («Москва»), el vietnamita, el armenio, el
    georgiano y signos como H₂O, x², ½, ₽ o №; y mezclar algunos daba «?».
  - Cómo lo hace Adobe: mete en el PDF la parte de la fuente que hace falta.
    Aquí, igual: la fuente de los símbolos (sacada de DejaVu Sans, libre) lleva
    ahora todas esas letras y tiene **negrita** (antes un texto en negrita con
    estas letras salía en normal). Ocupa unos 95 KB dentro de cada PDF que la
    usa (antes 20 KB); los PDF sin estas letras no cambian.
  - Un acento escrito aparte (algunos teclados y textos copiados traen «e» +
    «´») se une a su letra, así se encuentra en las fuentes y se busca bien.
  - Lo que no lleva: hebreo y árabe (se escriben de derecha a izquierda y unen
    sus letras) ni chino, japonés o coreano (miles de signos). Un texto con
    ellos se escribe como sabe el motor: se ve en este programa y en los que
    tengan esa fuente. Antes, junto a una flecha, salían como «?»; ya no. Si
    lleva una flecha, el PDF crece bastante (el motor mete la fuente entera).
  - Los PDF escritos con la fuente anterior siguen igual: sus textos guardan
    la suya y los nuevos llevan la nueva.
- **P.2: Dormir las pestañas que no se miran (23/11/2026).**
  - Como Edge: una pestaña que lleva un rato sin mirarse (15 minutos por
    defecto) para su proceso ayudante, que es lo que más memoria gasta (unos
    60 MB cada uno, más las páginas dibujadas). La pestaña sigue ahí, con su
    página, su zoom, su búsqueda, deshacer y los cambios sin guardar. Al
    volver a ella se despierta sola: enseña al momento las páginas que tenía
    en pantalla y en un instante las dibuja de nuevo.
  - Además, al pasar a otra pestaña la que se deja olvida enseguida las
    páginas dibujadas que no estaba enseñando (hasta 400 MB cada una). Así el
    tope de memoria de las páginas vale para lo que se ve, no para cada
    pestaña abierta.
  - Nunca se duerme la pestaña que se ve (ni las dos de la vista lado a lado),
    ni una que está guardando, buscando, imprimiendo o reconociendo texto.
  - Por dentro es lo mismo que cuando el ayudante se cae y se reinicia (lo que
    ya estaba probado): el nuevo abre el documento y repite los cambios sin
    guardar, sin avisar de nada.
  - **Ajustes → General → Memoria:** "Dormir las pestañas que no miro tras"
    5, 15 (por defecto), 30 minutos, 1 o 2 horas; se puede apagar. Edge deja
    2 horas por defecto, pero en un navegador cada pestaña es más ligera; aquí
    15 temas abiertos pasaban de 1 GB.
- **P.3: Zoom alto dibujado por trozos (23/11/2026).**
  - Antes, con mucho zoom se dibujaba la página entera a ese tamaño aunque se
    viera un trocito: una página A4 al 800 % eran unos 170 MB y tardaba.
  - Ahora, como Adobe Reader o un mapa: cuando la página pasaría de unos 12
    millones de puntos (un A4 a partir del 300-400 %), se dibuja entera solo
    en ligero (4 millones de puntos, se ve un poco borrosa) y encima, nítidos,
    solo los trozos de 1024 × 1024 puntos que se ven y uno más alrededor. Al
    moverse, solo se piden los trozos nuevos.
  - Los trozos guardados tienen su propio tope (160 MB); se olvidan primero los
    de otro zoom y los más lejos de lo que se ve.
  - Al subrayar o escribir con mucho zoom, el trozo viejo sigue en pantalla
    hasta que llega el nuevo: no parpadea.
  - Comprobado punto por punto: cada trozo es igual que la misma zona de la
    página dibujada entera (sin costuras ni desplazamientos), también con la
    vista girada y en páginas giradas.
- **P.4: Elegir la tecla de cada función (23/11/2026).**
  - Pestaña nueva **Ajustes → Teclado**, como los controles de un videojuego
    o el teclado de Visual Studio Code: la lista de **todas** las funciones
    (herramientas, Archivo, Editar, Ver, Ayuda y cada botón de cada modo),
    agrupadas, con su tecla y **otra tecla**. Doble clic (o "Cambiar
    tecla…") y se pulsa la nueva. Un buscador encuentra por nombre o por tecla
    ("subrayar", "ctrl+s"). Lo cambiado sale en cursiva; "Restablecer" vuelve
    a la de siempre de una función y "Restablecer todas", a todas.
  - Lo que mejora sobre otros: Adobe no deja cambiar teclas; Foxit sí, pero
    deja poner la misma tecla en dos funciones y entonces no va ninguna. Aquí,
    al pulsar una tecla, la ventana dice al momento si está libre o de quién
    es; si se pone, se le quita a la otra y lo dice ("Se ha quitado de
    «Resaltar»"). Nunca quedan dos funciones con la misma tecla.
  - Las teclas sin Ctrl ni Alt (una letra, un número) valen solo con el
    documento delante, como las de las herramientas: en el buscador una letra
    sigue siendo una letra. Las combinaciones (Ctrl+…, Alt+…, F1…F12) valen en
    toda la ventana. Las de moverse por el documento (flechas, Espacio, Av Pág,
    Inicio, Fin, Esc, Intro, Tab) no se pueden dar.
  - Funciones con tecla nueva por defecto: **Acercar Ctrl++** (también Ctrl+=)
    y **Alejar Ctrl+-**, como en Adobe y los navegadores; antes no tenían.
  - Se guarda solo lo que se cambia (`teclas` en los ajustes), así una versión
    nueva puede traer teclas nuevas sin pisar las de cada uno.
  - La casilla "Una tecla para cada herramienta" pasa a esta pestaña como
    "Teclas sueltas en el documento" (el mismo ajuste), junto con la de las
    flechas al escribir.
- **P.5: El lector de pantalla lee las páginas: el cursor de lectura (23/11/2026).**
  - Un lector de pantalla no puede leer el dibujo de una página: necesita las
    palabras. Adobe, Edge y Chrome se las dan como un texto. Aquí lo hace el
    **cursor de lectura** (`app/ui/page_reader.py`): un texto invisible sobre
    la página con el texto de esa página en orden de lectura (las líneas de
    un párrafo unidas, las palabras partidas con guion enteras, como al
    copiar; `app/core/reading.py`). NVDA lo lee como cualquier texto de
    Windows: línea a línea con las flechas, palabra a palabra con Ctrl,
    "leer todo" (NVDA+flecha abajo)…; al cambiar de página dice «Página 2 de
    39».
  - Es también el **"caret browsing" de Edge, Chrome y Firefox (F7)**, útil
    sin lector de pantalla: con las flechas se mueve una barra roja fina por
    el texto, con Mayús se selecciona (y la selección sale en la página, así
    que **R** la resalta, **S** la subraya, Ctrl+C la copia). Pasar de la
    última línea lleva a la página siguiente; Av Pág y Re Pág cambian de
    página. Un clic lo pone donde se pulsa. La página se desplaza sola a lo
    que se lee.
  - **Se activa solo cuando hay un lector de pantalla** (NVDA, JAWS,
    Narrador), también si se abre con el programa ya en marcha, y se
    recuerda si se activa con F7 (en Edge hay que activarlo a mano cada vez
    que se quiere; Adobe solo lo hace con lector de pantalla). Ajustes →
    General → Accesibilidad tiene las dos casillas; F7 se puede cambiar en
    Ajustes → Teclado (`reading_cursor`). Desactivarlo con F7 mientras hay un
    lector de pantalla también quita que vuelva solo.
  - Páginas escaneadas sin texto: dice «La página 3 no tiene texto: es una
    imagen» y propone Reconocer texto. Tras reconocerlo, se lee.
  - Por qué así y no "a mano": la pieza de Qt para dar texto a un lector de
    pantalla no está completa en PySide6 (faltan las partes que leen por
    palabras y líneas). Un texto de Qt de verdad, invisible, las trae todas
    hechas y probadas.

## Fase 5 – Organizar y convertir
| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 5.1 | Reordenar, rotar, eliminar arrastrando miniaturas | Reorganizo un documento | ✅ |
| 5.2 | Unir y dividir PDFs, extraer páginas | Uno 3 PDFs en uno | ✅ |
| 5.3 | Insertar páginas de otro PDF o imágenes | Añado una imagen como página | ✅ |
| 5.4 | De foto a PDF (recortar, enderezar, mejorar) | Hago una foto a un papel y queda como escaneado | ✅ |
| 5.5 | Exportar páginas como imagen o el documento como texto | Saco una página en PNG | ✅ |
| 5.6 | Tapar datos de verdad | Tapo mi DNI y no se puede recuperar copiando el texto | ✅ |
| 5.7 | Comprimir, poner/quitar contraseña | El PDF ocupa menos / pide contraseña | ✅ |
| 5.8 | Comparar dos versiones de un documento | Veo qué ha cambiado entre dos versiones de una ley | ✅ |
| 5.8b | Ayuda dentro del programa (F1), pedida por Julen el 24/11 | Busco «foto» en la ayuda, leo cómo se hace y «Hazlo ahora» me lleva a la función | ✅ |
| 5.9 | Versión 1.0 | — | ✅ Release v1.0.0 publicada (24/11/2026) |

Notas de la Fase 5:
- **5.1 Ordenar, girar y eliminar páginas.** En las miniaturas (panel lateral):
  arrastrar una página o varias (Ctrl o Mayús para coger varias) a otro sitio;
  Alt+flechas las mueven desde el teclado; Supr las elimina; clic derecho:
  girar a la derecha / izquierda / 180°, mover al principio o al final,
  eliminar. En el modo Organizar, «Ordenar páginas» abre las miniaturas,
  «Rotar» gira las páginas cogidas (o la que se lee; la flecha ofrece las otras
  direcciones y «todas las páginas») y «Eliminar páginas» las quita.
  - Eliminar siempre pregunta (como Adobe) y nunca deja el documento sin
    páginas. Deshacer las recupera incluso después de guardar: la orden guarda
    antes una copia de las páginas, con lo escrito en ellas, sus campos (con su
    nombre), los enlaces a ellas y las entradas del índice que las señalaban.
  - Las tres órdenes (`core/page_orders.py`) dicen con `layout` dónde queda
    cada página; la vista mueve con ellas los dibujos ya hechos (sin parpadeo) y
    las miniaturas, la búsqueda y el OCR siguen los números nuevos
    (`pages_renumbered`). Girar, mover y eliminar invalidan las firmas con
    certificado (avisa al guardar).
- **5.2 Unir, dividir y extraer** (`core/combine.py`, `ui/organize_dialogs.py`).
  Siempre crean documentos nuevos; los originales no se tocan y nada queda a
  medias (se escribe aparte y luego se pone en su sitio).
  - **Unir**: lista con los documentos (añadir, los abiertos, subir/bajar,
    arrastrar). Cada uno queda como apartado del índice, con su propio índice
    dentro. Pide la contraseña de los protegidos. El resultado se abre.
  - **Dividir**: cada N páginas, por páginas («1-3, 4-10, 11-») o por los
    apartados principales del índice (si el índice tiene un solo título arriba,
    como una ley, los de dentro). Cada parte conserva su trozo del índice.
    Nombres «nombre - parte 1.pdf» o «nombre - 01 Título I.pdf»; nunca pisa
    archivos (añade « (2)»).
  - **Extraer páginas**: las elegidas en las miniaturas (clic derecho) o desde
    Ctrl+K, a un documento nuevo que se abre.
  - Con cambios sin guardar: «Guardar y seguir» (usan el archivo guardado).
- **5.3 Insertar páginas** (`page_orders.InsertPages`). Modo Organizar →
  «Insertar páginas» (o clic derecho en una miniatura → «Insertar páginas
  después…»): se eligen PDF e imágenes (varios a la vez) y dónde van (después
  de la página que se lee, al principio, al final o tras la página N). Cada
  imagen es una hoja A4 (tumbada si la foto es apaisada) con la foto entera.
  Pide la contraseña de los PDF protegidos. Deshacer las quita; invalidan las
  firmas con certificado (avisa al guardar).
- **5.4 De foto a PDF** (`core/photo_scan.py`, `ui/photo_scan_dialog.py`).
  Modo Organizar → «De foto a PDF» (o Ctrl+K «escanear»): se eligen fotos y
  cada una será una página de un PDF nuevo, que se abre (y, como cualquier
  escaneado, ofrece reconocer el texto).
  - **Encontrar la hoja**: la mancha clara más grande de la foto; sus
    esquinas, las puntas de la mancha. Si no sale (hoja clara en mesa clara),
    se pregunta al buscador de documentos de MuPDF, y si tampoco, la foto
    entera. Las esquinas se arrastran (ratón, dedo, lápiz) o se mueven con el
    teclado (Tab elige la esquina, flechas, Mayús más deprisa); nunca dejan
    que la hoja se doble.
  - **Enderezar**: MuPDF estira las cuatro esquinas a un rectángulo
    (`fz_warp_pixmap`). Si la forma se parece a un A4 (12 %), sale A4 exacto:
    vista de lado, una hoja parece más corta. Girar a izquierda/derecha. La
    foto se lee girada como dijo el móvil (EXIF).
  - **Aspecto** (se recuerda): *Documento* (recomendado: papel blanco sin
    sombras, letras oscuras, colores conservados), *Gris*, *Blanco y negro*
    (pequeño, como una fotocopia) y *Foto sin retocar*. Para quitar sombras se
    mide la luz del papel en una copia pequeña (lo más claro de cada zona,
    así no cuentan las letras) y se divide la foto entre ella; la división la
    hace MuPDF dibujando con el modo de mezcla «sobreexponer color», así que
    no hace falta ninguna librería de imagen nueva y tarda décimas.
  - Páginas de 595 puntos de ancho (A4); JPEG para color y gris, PNG para
    blanco y negro. Se escribe aparte y luego se pone en su sitio.
- **5.5 Exportar** (`core/export.py`, `ExportDialog` en
  `ui/organize_dialogs.py`). Modo Organizar → «Exportar»: las páginas como
  imagen (PNG nítida o JPG pequeña; 96, 150 o 300 ppp; con o sin las
  anotaciones) o el texto en un .txt (UTF-8, palabras partidas con guion
  unidas, «— Página N —» delante de cada página). Páginas: la que se lee, las
  elegidas en las miniaturas, todas o «1-3, 7». Una imagen se guarda donde se
  diga; varias, en una carpeta, «nombre - página 03.png». Nunca pisa archivos.
  Usa el archivo guardado (con cambios, «Guardar y seguir»). Avisa de las
  páginas sin texto (escaneadas sin reconocer). Recuerda lo elegido.
- **5.6 Tapar datos de verdad** (`core/redaction.py`). Modo Organizar →
  «Tapar datos»: se arrastra un recuadro sobre lo que se quiere tapar (queda
  en la mano para el siguiente; Esc lo deja). La flecha ofrece «Tapar el
  texto seleccionado» y «Buscar y tapar en todo el documento…» (un DNI, una
  cuenta: todas las veces que aparece, de una vez). Con texto seleccionado,
  el botón lo tapa directamente.
  - Se borra de verdad (redacción de MuPDF): las letras debajo (también las
    invisibles del OCR), la parte de las imágenes (pintada de negro), las
    líneas y formas cubiertas, y las notas, enlaces y campos que tocan la
    caja (pueden decir lo mismo). Queda una caja negra.
  - Deshacer lo recupera mientras el documento esté abierto: antes de tapar
    se guarda una copia de esas páginas (como al eliminar páginas).
  - La primera vez en cada documento explica qué hace y propone «Guardar
    como» para conservar el original (se puede quitar el aviso).
  - Un documento con algo tapado se escribe siempre entero, nunca «añadiendo
    al final» como uno firmado: la versión del principio seguiría teniendo
    lo tapado. La firma con certificado deja de valer (avisa al guardar).
  - Las «Versiones anteriores» del programa (en este ordenador) guardan cómo
    estaba antes de guardar, para poder volver.
- **5.7 Comprimir y contraseña** (`core/compress.py`, `core/protection.py`,
  `core/file_work.py`). Las dos crean una **copia** junto al documento («nombre
  (comprimido).pdf», «(con contraseña)», «(sin contraseña)»); el documento no
  cambia. Con cambios sin guardar, primero pregunta «Guardar y seguir». Se
  escriben en un proceso aparte, con «Cancelar», sin bloquear la ventana.
  - **Comprimir:** *Normal* (se escribe ordenado: fuera lo que no se usa, lo
    repetido una vez, todo empaquetado; se ve exactamente igual) o *Fuerte*
    (además, fotos y páginas escaneadas en color o gris de más de 200 ppp
    quedan a 150 ppp en JPEG, solo si ocupa menos; los escaneados en blanco y
    negro no se tocan, porque las letras se emborronarían). Dice el tamaño de
    antes y después; si apenas reduce (menos del 3 %), no crea la copia y lo
    dice. Recuerda el nivel elegido. Mantiene la contraseña si la tiene.
  - **Contraseña:** sin contraseña, pide la nueva dos veces (mínimo 4
    caracteres, «Mostrar lo que escribo»), avisa de que si se olvida nadie
    puede abrir la copia. Con contraseña: «Quitar la contraseña» o «Cambiarla
    por otra». AES-256, la del estándar que abren Adobe y los navegadores;
    quien la sabe puede hacer de todo (imprimir, copiar, rellenar, firmar).
    Un PDF que su autor protegió con permisos (se abre pero no deja imprimir o
    copiar) no se cambia: lo explica, como Adobe sin la contraseña de autor.
  - **Se puede firmar después:** PyMuPDF escribe la protección dentro del
    final del archivo y la librería de firma la necesita como objeto aparte.
    Al proteger, comprimir o guardar un PDF con contraseña se añade al final
    una pequeña parte con la misma protección como objeto
    (`protection_apart`): así lo protegido aquí se firma con certificado.
  - En un documento firmado, las dos avisan de que en la copia las firmas ya
    no valen.
- **5.8 Comparar dos versiones** (`core/compare.py`, `ui/compare_window.py`).
  Modo Organizar → **Comparar**: con la versión nueva abierta, se elige la
  anterior. Se comparan en un proceso aparte (con «Cancelar») y las dos se ven
  **una al lado de la otra** (anterior a la derecha), con una ventanita con la
  lista de diferencias: «Cambiado: «treinta» por «cuarenta»», «Añadido: …»,
  «Quitado: …», con la página y las palabras de alrededor. Elegir una (clic,
  flechas, «Anterior»/«Siguiente») la marca en las dos versiones y las lleva
  allí. «Intercambiar» por si la anterior era la otra. Al cerrar la lista se
  quitan las marcas.
  - Se compara palabra a palabra el texto en orden de lectura. No cuenta como
    cambio dónde se parten las líneas o las páginas, una palabra partida con
    guion ni el tipo de comillas o rayas; sí cuentan una letra, una tilde, una
    mayúscula o una coma. Dos cambios con solo una palabra igual en medio se
    muestran como uno («treinta días hábiles» → «cuarenta días naturales»).
  - Rápido con leyes largas: primero se alinean las palabras que salen una
    sola vez en cada parte (como el «patience diff» de git) y solo los trozos
    pequeños que quedan se comparan con `difflib`. 500 páginas, menos de 2 s.
  - Un documento sin texto (escaneado sin reconocer) lo dice y pide reconocer
    el texto antes. Con contraseña, la pide.
  - Limitación: las cabeceras y pies que cambian (número de página, fecha del
    BOE) salen como diferencias si cambian entre versiones.
- **5.9 Versión 1.0 (24/11/2026).** El programa dice 1.0.0. Reúne todo lo
  de la Fase 5 (5.1 a 5.8b) y los arreglos desde la 0.7.0. Las 64 funciones
  del buscador (Ctrl+K) ya hacen algo: ninguna dice «todavía no está
  disponible». Se pone al día `README.md`. La Fase 6 (cambiar el texto
  original) llegará después como 1.1. Las pruebas a mano de la Fase 5 siguen
  en `docs/pruebas-fase-5.md` y las de antes en `docs/pruebas-pendientes.md`.
  Julen publicó la Release v1.0.0 el 24/11/2026.
  Las pruebas en Windows ya tardan unos 14 minutos y se cortaban a los 15
  (también en `main` tras la 5.8): el límite sube a 30 (`pruebas.yml`).
- **Enlace para compartir (25/11/2026, pedido por Julen).** Cada versión
  publicada lleva además `Instalar-Papiro-PDF.exe` (el mismo instalador con
  nombre fijo), así que
  https://github.com/Lehendakari02/Papiro-PDF/releases/latest/download/Instalar-Papiro-PDF.exe
  baja siempre la última. El programa no lo usa para actualizarse (su nombre no
  acaba en `-instalador.exe`; lo comprueba una prueba). Funciona desde la
  primera versión publicada después de este cambio.
- **Firma de código, para más adelante (25/11/2026).** SignPath rechazó la
  solicitud gratuita: piden más visibilidad pública (estrellas, colaboradores,
  menciones). Julen no quiere pagar ni publicarlo en la Microsoft Store, así que
  se comparte con el aviso «Windows protegió su PC» (el README explica cómo
  pasarlo). Pendiente: volver a pedirlo en signpath.org/apply cuando el proyecto
  tenga más visibilidad (**recordatorio: 1 de marzo de 2027**; Julen, 29/12/2026: le
  importa mucho); entonces se vuelve a poner en `README.md` la política
  de firma que piden y se conecta la firma en `ejecutable.yml` (claves como
  secretos de GitHub, nunca aquí).
- **Para seguir (24/11):** Fase 5 terminada (5.1 a 5.9). Lo siguiente es la Fase 6. Desde ahora, una tarea por hilo (lo pidió Julen para
  gastar menos). Reglas que siguen valiendo: cada orden nueva que cambie
  páginas va en `_breaks_signatures` (`ui/pdf_view.py`); nunca
  `Document.select` (usar `page_orders._rearrange`); lo que escribe un PDF
  con contraseña pasa por `protection.protection_apart` para poder firmarse.
- **Arreglo pedido por Julen (23/11):** con un marcador o con «Texto» en la
  mano, un clic en tu propio texto lo coge (como en PowerPoint) y arrastrándolo
  se mueve; un segundo clic, doble clic o Intro lo abre para escribir.
- **Arreglos del tema 8 de Julen (23/11):**
  - Seleccionar cogía varias filas: la fuente Cambria de ese documento (hecho
    con Word) dice que sus letras miden unas cinco líneas. Las letras de una
    fuente con medidas absurdas se toman de la altura de su tamaño, como hace
    Adobe (`search.read_page_text`, `TALL_FONT`).
  - «Reconocer texto» no hacía nada: la última página es solo un logotipo
    grande (55 % de la hoja) y se tomaba por escaneada. Ahora una página es
    escaneada si la imagen cubre al menos el 75 % (`ocr.BIG_PICTURE`). Y si al
    reconocer no aparece ninguna letra, lo dice («No hay letras que
    reconocer…») en lugar de dar por reconocida la página.
  - Regla para el resto de la fase: cada orden nueva que cambie páginas se
    añade a `_breaks_signatures` (`ui/pdf_view.py`) y define `layout`.

- **5.8b Ayuda dentro del programa** (`ui/help_topics.py`, `ui/help_window.py`).
  Pedida y aprobada por Julen el 24/11/2026: «ni yo me acuerdo de todo lo que
  tiene», y de un programa propio no hay vídeos ni foros en internet. Se fija en
  la ayuda de Word y Adobe (buscar por lo que quieres hacer) y en los «consejos»
  de VS Code y Edge, sin internet.
  - **Ayuda (F1, botón «?» arriba a la derecha, Menú → Ayuda → Manual de
    ayuda…):** a la izquierda, «¿Qué quieres hacer?» y la lista de páginas por
    modo (Leer, Estudiar, Rellenar y firmar, Organizar), más «Guardar y no
    perder nada» y «Comodidad y ajustes». A la derecha, la página: en qué modo
    está, su tecla de ahora (cambia si se cambia en Ajustes → Teclado), «Cómo se
    hace» paso a paso y «Bueno saber». **«Hazlo ahora»** lleva a la función. No
    bloquea la ventana: se puede leer mientras se prueba.
  - Busca con las reglas del buscador (sin tildes ni mayúsculas, la ñ no es una
    n) en el título, la descripción, los pasos y palabras de la calle
    («juntar», «escanear», «apagón», «fosforito»).
  - **En Ctrl+K:** F1 sobre una función abre su página («F1 cómo se usa» en la
    línea de abajo). Si no encuentra ninguna función, «Buscarlo en la ayuda».
  - **Truco del día:** al abrir, una franja «¿Sabías que…?» (21 trucos, uno al
    día como mucho, sin repetir) con «Ver cómo se hace», «Otro truco», «No
    enseñar más trucos» y «Cerrar». Ajuste en General → Al abrir el programa
    (activado).
  - Hay una página por cada función (64) y 15 más para lo que no tiene botón
    (recuperar tras un apagón, versiones anteriores, pestañas, teclas, lápiz,
    lector de pantalla…). **Regla para lo que venga:** cada función nueva lleva
    su página en `help_topics.py`; una prueba falla si una función que ya
    funciona no tiene pasos. Las que aún no existen (Comparar, hasta la 5.8) dicen «Todavía no
    está disponible».
  - La tecla F1 se puede cambiar en Ajustes → Teclado («Manual de ayuda»).

## Fase 6 – Editar el texto original
| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 6.1 | Corregir texto puntual | Cambio una palabra del documento y se ve natural | ✅ hecho; ampliado en «Editar texto» y probado en el ordenador de Julen con la 1.4.0 (28/12) |
| 6.1b | Arreglos de la revisión del código de las Fases 5 y 6 | «Buscar y tapar» tapa todas las apariciones; una foto del móvil se inserta derecha | ✅ hecho; «Buscar y tapar», probado en el ordenador de Julen con la 1.4.0 (28/12) |
| 6.2 | Editar texto por párrafos, como en Word (pedido por Julen el 24/12/2026: a un familiar suyo le faltaba editar, borrar y mover el texto) | Hago clic en un párrafo, escribo en la página, y lo de debajo se recoloca; lo arrastro y se mueve; lo borro y se cierra el hueco | ✅ probado en Windows con un contrato con tabla, y visto en Edge, 25/12/2026 |
| 6.3 | Formato en «Editar texto»: negrita, cursiva, tamaño y color | Selecciono un título, lo pongo más grande y en negrita, y lo de debajo se recoloca | ✅ probado en Windows con un contrato con tabla, y visto en Edge, 25/12/2026 |
| 6.4 | «Editar texto» completo para la versión final (pedido por Julen el 25/12/2026): tipo de letra, tamaño exacto, subrayado, cualquier color, alineación y espacio entre líneas | Pongo un párrafo en Arial 14, centrado y con más espacio, y se ve igual en Edge | ✅ fusionado (PR 223, 25/12/2026) y probado a mano en Windows el 26/12/2026: tres fallos encontrados y arreglados en el PR 221 (unido) |

Notas de la Fase 6:
- **6.2 Editar texto (24/12/2026)** (`core/paragraphs.py`, `core/page_flow.py`,
  `ui/paragraph_tool.py`, `ui/paragraph_editor.py`). Sustituye al botón «Corregir texto».
  - **Cómo se usa:** «Editar texto» (Organizar, clic derecho o Ctrl+K) pone un marco
    a cada párrafo. Clic: se escribe en él sobre la propia página. Arrastrar: se
    mueve. «Borrar» o dejarlo vacío: se quita. El punto de la derecha cambia el ancho.
    Con palabras seleccionadas se abre su párrafo con ellas elegidas.
  - **Qué hace:** las líneas se rehacen desde la primera que cambia (las de antes no
    se tocan) con la letra del documento; lo que no cambia conserva negrita, cursiva,
    color, subrayado y enlaces, y los subrayados de colores siguen a sus palabras. Un
    párrafo justificado, centrado o a la derecha lo sigue siendo. Lo de debajo de la
    misma columna baja o sube; las filas de las tablas y los recuadros crecen; el pie
    de página no se mueve nunca. «Mover lo de debajo» se puede quitar (se recuerda).
  - **PDF hechos con Word** (probado con uno real de 16 páginas; pruebas en
    `tests/core/test_word_files.py`): Cambria dice medir el triple de lo que
    miden sus letras, y al quitar una palabra el motor se llevaba letras de los
    renglones vecinos. Pasaba también en «Corregir texto» y en **«Tapar datos»**
    (borraba de más, nunca de menos). Todo lo que quite letras va dentro de
    `font_heights.real_heights`. Además: la lista de medidas de una fuente puede
    estar en otro objeto, los acentos pueden ir dibujados aparte, y los
    subrayados y las notas no cuentan como dibujos de la página.
  - **Formato (6.3):** la barra cambia tamaño, negrita, cursiva y color de lo
    seleccionado, o de todo el párrafo si no hay nada seleccionado. La negrita y la cursiva
    usan la letra del documento si la página ya la tiene; si no, la misma del ordenador o
    la estándar más parecida (`paragraphs.Format`).
  - **Completo (6.4):** la barra tiene dos filas: lo de las letras (tipo, tamaño exacto,
    N, K, S y colores) y lo del párrafo entero (izquierda, centro, derecha, justificado y
    espacio entre líneas). Lo que no se toca sigue como estaba (`EditParagraph.align` y
    `.leading` vacíos). Un tipo de letra elegido va dentro del PDF solo con sus letras
    latinas (unos 50 KB en vez de casi 1 MB); si hace falta otra letra, va entero
    (`text_edit._lighten`). El subrayado es una línea dibujada, como la de Word, y se
    reconoce al volver a abrir el párrafo. Un clic donde no hay texto recomienda
    «Cuadro de texto».
  - **Fallo encontrado y arreglado de paso (6.4):** un párrafo largo alineado a la derecha
    se leía como dos al volver a abrirlo → sus líneas empiezan cada una en un sitio y
    parecían párrafos distintos → se reconoce por el borde derecho (`_Page._flush_right`).
  - **Otro fallo, visto por las pruebas de Windows y Mac antes de unirlo (6.4):** con
    Courier New el texto se leía «E l s e g u n d o» → esas fuentes dicen el ancho una sola
    vez para todas las letras, y al aligerarlas MuPDF lo dejaba a cero → se vuelve a poner
    (`text_edit._with_last_width`). De paso, los espacios son los de la letra elegida y la
    lista no ofrece fuentes sin letras normales (Wingdings).
  - **Fallos vistos al probar la 1.4.0 en Windows (26/12/2026, PR 221):**
    1) al cambiar la letra a Georgia, «finalidad» quedaba «fnalidad» → el PDF dibujaba «fi»
    como una sola letra y solo se escribía la primera → se escriben todas, separadas
    (`_Fonts.restyled` devuelve una lista). 2) Lo dibujado dos veces para parecer negrita
    dejaba debajo la copia con la letra de antes → las dos cambian. 3) Un párrafo centrado
    y subrayado se leía como tres al volver a abrirlo → sus dos primeras líneas medían casi
    lo mismo, y el subrayado de una línea larga sobre una corta parecía una raya de
    separación → `_goes_on` y `_fence` lo distinguen. Los 1.684 párrafos de los PDF de
    muestra se leen igual que antes.
  - **Comparado con Adobe (26/12/2026):** unos 1.500 cambios al azar (palabras, frases,
    borrar, negrita, letra, tamaño, alinear, partir) en 21 PDF nuevos hechos con el
    navegador, LibreOffice y ReportLab: contratos, revistas, tablas, listas, currículos y
    facturas. Fallos encontrados y arreglados, con su prueba (`navegador.pdf`):
    1) con las letras separadas desaparecían letras → la negrita parecía la letra buena,
    porque es más ancha, y no tenía esas letras → se descuenta la separación y no vale una
    fuente que no tiene esas letras (`text_edit._width_agreement`); además, si una letra no
    sale, el cambio se deshace y se dice. 2) En páginas a dos columnas no dejaba cambiar
    nada («otras letras cambiarían») → la última letra de cada renglón se movía con la otra
    columna → se mira hasta dónde llega de verdad cada texto (`_Change._runs`). 3) Los PDF
    impresos desde el navegador con fuentes modernas (Inter…) perdían su letra → el
    navegador las guarda como dibujos (Type3), y no se sabía escribir con ellas → ya sí
    (`_load_drawn_font`). 4) Una columna estrecha con otras al lado se leía en trozos, y las
    celdas muy juntas sin rayas se leían como una sola frase → el ancho lo dicen los
    renglones, y dónde empieza cada columna, las demás filas (`_full`, `_starting_at`).
    5) Una palabra más ancha que su celda se escribía encima de la de al lado → sigue en el
    renglón de abajo (`_broken`).
  - **Lo que tiene Adobe y aquí no:** superíndice y subíndice nuevos (los que hay se
    respetan), separación entre letras, y viñetas o números automáticos (se escriben a mano).
    Que el texto pase solo a la página siguiente tampoco lo hace Adobe.
  - **Seguro:** se hace en el proceso ayudante, se comprueba que ninguna otra letra ha
    cambiado y, si algo falla, la página se queda como estaba y lo escrito vuelve al
    editor para no teclearlo otra vez.
  - **Lo que no puede, y qué dice:** cada página va por separado (si no cabe,
    recomienda acortar o «Pasar a Word»); páginas escaneadas (reconocer y «Pasar a
    Word»); texto girado (se cambian las palabras seleccionadas, como antes hacía
    «Corregir texto», `core/text_edit.py`).
  - **Fallo encontrado y arreglado de paso:** una palabra corregida sobre un fondo de
    color desaparecía → se escribía antes que el fondo, que la tapaba → ahora se
    escribe después de lo que tenga debajo (`text_edit._drawn_under`).
  - **Mac y Linux:** el mismo código; las pruebas pasan en los tres. **Móvil:** apuntado
    en «Ideas para más adelante».
- **6.1 Corregir texto puntual (24/11/2026)** (`core/text_edit.py`,
  `core/pdf_content.py`). Se fija en «Editar texto» de Acrobat, en una línea.
  - **Cómo se usa:** seleccionar la palabra o la frase (una sola línea) y
    pulsar «Corregir texto» (modo Organizar, clic derecho o Ctrl+K). Una
    ventana con el texto de ahora para escribir cómo debe decir. Deshacer lo
    devuelve. Página de ayuda y lugar en Ctrl+K como las demás.
  - **Se ve natural:** se quitan solo esas letras (lo dibujado, las imágenes,
    las notas y el resto del texto siguen igual; se comprueba después que no
    falta ninguna otra letra) y el texto nuevo se escribe con **la misma
    fuente del documento**, su tamaño, su color y su escala. El resto de la
    línea se corre lo justo. Una línea justificada sigue llegando al margen
    (los huecos entre palabras crecen o encogen hasta la mitad), un título
    centrado sigue centrado y una línea normal puede crecer hasta el margen
    derecho de la página, nunca encima de otro texto. Si aun así no cabe, la
    letra nueva se estrecha como mucho un 7 %; si no, dice «no cabe» y no
    cambia nada (Acrobat pasaría palabras a la línea siguiente: no se hace
    en esta tarea).
  - **Fuentes recortadas:** los PDF suelen guardar la fuente solo con las
    letras usadas. Una letra se toma de la fuente del documento solo si el
    documento la usa en algún sitio (o si la fuente está entera). Si falta,
    se usa la misma fuente instalada en Windows (Arial, Times New Roman,
    Calibri, Cambria… también para Arimo, Tinos, Carlito y Caladea, que son
    sus gemelas) y, si no está, la estándar más parecida (Helvetica, Times o
    Courier). La barra de estado dice qué fuente se ha usado. Una fuente de
    Windows se mete entera en el PDF (puede añadir 1 o 2 MB, solo en ese caso).
  - **Se lee en su sitio:** el texto nuevo no se pone al final de la página
    sino entre las órdenes de dibujo, justo después del texto que lo precede
    (`pdf_content.insertion_point`). Así el buscador, la selección, copiar,
    el lector de pantalla y Edge lo leen dentro de su frase.
  - **No se toca:** páginas escaneadas o texto reconocido (es una foto), texto
    inclinado o vertical, letras de otras líneas encima (lo dice y no hace
    nada) y varias líneas a la vez.
  - **Como tapar datos:** guarda una copia de la página para deshacer aunque se
    haya guardado; está en `_breaks_signatures` (avisa si el PDF está firmado,
    y la ventana de corregir también lo dice).
  - Probado con el BOE y con los PDF de `tests/ejemplos` (más de 80 palabras
    al azar cambiadas sin fallos) y con fuentes recortadas como las de Word.

- **6.1b: revisión del código de las Fases 5 y 6 (29/11/2026).** Informe completo
  en los archivos del proyecto (`revision-codigo-fase-5-y-6.md`). Arreglado:
  - **«Buscar y tapar» busca como el buscador** (`redaction.find_text`): sin
    tildes ni mayúsculas, palabras partidas y frases que saltan de línea o de
    página (la ñ sigue siendo ñ), y además con `search_for` de PyMuPDF; se tapa
    todo lo que encuentre cualquiera de los dos. Antes «JOSÉ GARCÍA» solo tapaba
    las mayúsculas y «jose garcia» nada.
  - **Fotos del móvil derechas al insertarlas** (`page_orders._image_page`):
    `insert_image` no lee la orientación EXIF; ahora la foto se abre como
    documento, se pasa a PDF y se coloca con `show_pdf_page`.
  - **Corregir texto conserva los enlaces** sobre las palabras cambiadas
    (`apply_redactions` de MuPDF los borra; se devuelven a `/Annots`).
  - **Dividir y extraer conservan los enlaces entre páginas** de la misma parte
    (`combine._links_between`).
  - Elegir como destino un documento de origen da un mensaje claro
    (`combine.OverASource`).

## Trabajo de oficina (antes de la Fase 7)
Revisión del 29/11/2026 pensando en quien usa el programa en el trabajo
(empresas, consignatarias, papeleo con la administración), que rellena y firma
más que estudia. Julen eligió hacer todo el bloque A (pulir lo que hay) y del
bloque B las funciones 1 a 5. Cada tarea va en su hilo y su pull request; las
que añaden una dependencia se consultan antes de empezar.

| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| O.1 | Avisar de los formularios XFA (Adobe LiveCycle) | Abro un formulario XFA y el programa dice claro que solo se rellena en Adobe Reader, en vez de verse vacío | ✅ |
| O.2 | Cálculos de los formularios: sumas, medias, mínimo y máximo, y formato de importes y fechas, sin ejecutar programas del PDF | Relleno las líneas de una factura y el total se calcula solo | ✅ |
| O.3 | Nombres para todos: el modo «Estudiar» pasa a «Anotar» y la «Biblioteca del temario» a «Carpeta de documentos» (lo que hacen no cambia; Ctrl+K encuentra también los nombres viejos) | Alguien que revisa un contrato encuentra las notas y el resaltado sin buscar | ✅ |
| O.4 | Mis datos con datos de empresa (razón social, CIF, domicilio fiscal, IBAN, representante) y varios perfiles (yo, mi empresa, otra que gestiono) | Relleno un formulario de empresa con un clic eligiendo el perfil | ✅ |
| O.5 | Sello de empresa como imagen (sello de tinta escaneado o logo, sin fondo, como la firma) y «Recibido» con fecha, hora y número de entrada | Pongo el sello de la empresa y un «Recibido» numerado en un documento | ✅ |
| O.6 | Reconocer texto (OCR) también en inglés: archivo del idioma `eng.traineddata` (unos 4 MB, Apache 2.0) | Reconozco un conocimiento de embarque en inglés y lo encuentro con el buscador | ✅ |
| O.7 | «Preparar para enviar» (sede electrónica, correo): aplanar el formulario, quitar datos ocultos (autor, versiones viejas dentro del archivo) y dejarlo por debajo de un tamaño máximo; PDF/A opcional. Avisa si el PDF está firmado (aplanar quita la validez de las firmas: se firma después) | Preparo un formulario relleno y la sede lo acepta a la primera | ✅ |
| O.7b | «Guardar como PDF/A» en «Preparar para enviar» (decidido por Julen el 30/11/2026: lo piden LexNET y algunas sedes). PDF/A-2b de verdad, comprobado con veraPDF (solo en las pruebas) | Un escrito preparado con PDF/A pasa veraPDF y LexNET lo acepta | ✅ (falta probarlo en LexNET o una sede) |
| O.8 | Escanear desde el escáner o la impresora multifunción (Windows WIA), varias hojas seguidas, con enderezado y OCR. Sin dependencias nuevas (puente propio con Windows) | Escaneo 5 hojas y salen en un PDF que se puede buscar | ✅ |
| O.9 | Números de página, encabezado y pie, y marca de agua elegida («COPIA», «BORRADOR», «CONFIDENCIAL»…) | Numero un documento y le pongo «COPIA», y se ve igual en Adobe | ✅ |
| O.10 | Rellenar en serie: un formulario o una carta y una tabla (CSV; Excel con `openpyxl`, MIT, se consulta antes) → un PDF por fila | Con una tabla de 20 clientes salen 20 PDFs rellenos | ✅ |
| O.11 | Adjuntos dentro del PDF: ver, abrir, guardar y añadir archivos adjuntos (facturas electrónicas con su XML, anexos) | Veo el XML de una factura electrónica y lo guardo en una carpeta | ✅ |
| O.12 | Abrir otros documentos como PDF: Word (.docx) con su formato, libros electrónicos (ePub, MOBI, FB2), XPS, cómics (CBZ), texto e imágenes. Lo que es cada archivo se mira por dentro, no por el nombre | Abro el «ART. 36 CODIGO PENAL.docx.pdf» de la academia (un Word con nombre de PDF) y lo subrayo | ✅ (PR #130) |
| O.13 | Abrir LibreOffice (.odt) y RTF con su formato, sin dependencias nuevas | Abro unos apuntes en .odt y en .rtf y se ven como en su programa | ✅ (PR #130) |
| O.14 | Abrir Word antiguo (.doc), Excel (.xls, .xlsx) y PowerPoint (.ppt, .pptx): con el Office del ordenador si lo hay (como Acrobat y Foxit) y, sin Office, lo mejor posible sin hacer el programa pesado (si hace falta una librería, se consulta antes) | Abro un .doc de 2003, una hoja de cálculo y una presentación, con Office y sin él | ✅ (PR #134) |

Notas del trabajo de oficina:
- **O.12 (abrir otros documentos), decidido el 30/11/2026.** Julen descargó
  de su academia «ART. 36 CODIGO PENAL.docx.pdf»: un Word al que la academia
  añadió «.pdf» al nombre. Windows, Edge, Chrome y el lector lo daban por un
  PDF dañado. Julen eligió abrir «lo habitual y además Office antiguo»
  (O.12 a O.14), como hacen Acrobat, Foxit y PDF24.
  - `core/other_formats.py`: `kind_of` mira los primeros bytes (PDF, zip de
    Word/ePub/XPS/CBZ, PNG/JPEG/GIF/TIFF/BMP/WebP, MOBI, FB2; .txt por el
    nombre). Lo que no es PDF se convierte a un PDF en la carpeta temporal
    («Papiro PDF convertidos», una subcarpeta por original) y se abre ese.
    El original nunca se toca. La pestaña no vuelve al abrir el programa
    (es una copia), pero el original queda en «Recientes» y abrirlo otra vez
    lo convierte de nuevo. «Guardar» (Ctrl+S, aunque no haya cambios) y
    «Guardar como» proponen el nombre del original con «.pdf» junto a él
    (sin pisar ninguno); desde ahí la pestaña es un PDF normal.
  - `core/word_import.py`: Word propio, sin Word ni librerías. MuPDF lee
    .docx, pero pierde negritas, cursivas, justificación, bordes de tabla y
    el tamaño de página (probado con el archivo de Julen). Aquí se lee el
    XML (estilos con herencia, listas numeradas y viñetas, tablas con celdas
    unidas y sombreado, imágenes, enlaces, notas al pie, encabezado y pie con
    el número de página, saltos de página, tamaño y márgenes de cada sección)
    y se pasa a MuPDF como HTML (`pymupdf.Story`). Los títulos forman el
    índice. En Windows se usan las fuentes instaladas (lista del registro) y
    se meten solo las letras usadas; si falta una (p. ej. Aptos sin Office)
    se usa una parecida (Calibri, Arial). Se deja fuera: columnas, imágenes
    flotantes en un sitio exacto (van donde están ancladas), comentarios y
    cambios marcados (se ve el texto actual). Las notas al pie van al final.
    Un tabulador es un hueco fijo de unos 1,25 cm (MuPDF no hace paradas).
    400 páginas tardan unos 2,5 s (en la ventana, con el cursor de espera).
  - El resto (ePub, XPS, CBZ, texto, imágenes) lo convierte MuPDF, que ya los
    lee; los libros se maquetan en A4 y conservan su índice. El texto de
    Windows en «ANSI» (cp1252) se lee bien.
  - «Abrir con» de Windows ofrece el programa también para .docx, .odt, .rtf, .epub,
    .mobi, .fb2, .xps y .oxps (nunca como predeterminado).
- **O.13 (LibreOffice y RTF).** Igual que Word, sin librerías:
  `core/odt_import.py` lee el XML de un .odt (estilos con herencia, listas,
  tablas con celdas unidas, imágenes, enlaces, notas, encabezado y pie de su
  página maestra, tamaño y márgenes) y `core/rtf_import.py` lee el RTF
  (letras de cualquier página de códigos y `\u`, negrita, colores, tablas con
  celdas unidas y fondo, imágenes PNG y JPEG, enlaces, notas, encabezado y
  pie, saltos de página). Los dos escriben con la misma pieza que Word
  (`word_import.write_pages`). Las letras que una fuente une en un dibujo
  («ﬁ», «ﬂ») se dicen como letras sueltas, para que copiar y buscar en otros
  lectores encuentre «oficio». Probado con archivos guardados por LibreOffice.
- **O.14 (Word antiguo, Excel y PowerPoint).** Sin librerías nuevas.
  - Con **Office** instalado, Word, Excel o PowerPoint escriben el PDF (como
    Acrobat y Foxit): `core/office_apps.py`, por COM con el puente de `wia`,
    ocultos, de solo lectura y sin preguntar (un archivo con contraseña falla
    en vez de abrir una ventana). Si la persona los tiene abiertos con sus
    documentos, se quedan como estaban. Sin Office, **LibreOffice** si está
    (con un perfil propio, por si está abierto). Cada intento tiene 3 minutos.
  - Sin ninguno, lectores propios: `core/ole.py` lee el «archivo compuesto»
    de Office 97-2003; `core/doc_import.py` el .doc (texto por piezas,
    formato de letras y párrafos, estilos, listas numeradas, tablas con
    celdas unidas, imágenes PNG/JPEG, enlaces y notas al final; sin
    encabezado ni pie); `core/sheet_import.py` escribe las hojas de Excel
    como tablas (anchos, letra, relleno, bordes, celdas unidas, filas y
    columnas ocultas, y números y fechas con su formato en español, redondeando
    como Excel); lee .xlsx con openpyxl (ya estaba) y .xls con
    `core/xls_import.py`. Una hoja ancha va apaisada y, si aun así no cabe, por
    bloques de columnas. Una columna se ensancha hasta que se lee lo que tiene
    (Excel mostraría «####»). `core/pptx_import.py` dibuja cada diapositiva en
    su sitio (fondo, cuadros, textos con viñetas y números, imágenes, tablas;
    lo que no dice dónde va lo toma del diseño y el patrón, como PowerPoint);
    gráficos y SmartArt solo si guardan su imagen. Del .ppt antiguo
    (`core/ppt_import.py`) solo sale el texto de cada diapositiva.
  - La conversión va en un hilo aparte con la ventana pintándose (Word o
    Excel tardan unos segundos en arrancar). Los .docx, .odt y .rtf siguen
    con los conversores propios (más rápidos y siempre iguales).
  - Ejemplos en `tests/ejemplos/office/` (hechos con LibreOffice).
- **O.7b hecho (guardar como PDF/A).** Sin dependencias nuevas en el programa.
  `core/pdfa.py`; casilla «Guardar como PDF/A (para archivar)» en la ventana
  de «Preparar para enviar», apagada por defecto y recordada
  (`preparar_envio.pdfa`). Se hace **PDF/A-2b**: la parte 1 no admite
  transparencias (el resaltado las usa) y quien acepta PDF/A acepta la 2.
  Qué hace (`make_pdfa`, después de fijar y limpiar):
  - **Fuentes dentro.** Las 14 estándar, con las que trae MuPDF (Nimbus,
    mismas medidas; unos 33 kB cada una). Cualquier otra, la del ordenador
    (o su gemela de medidas: Carlito por Calibri) recortada a las letras
    usadas (`subset_fonts`), o la estándar con las mismas anchuras (Arial →
    Helvetica). Antes de usar una se comprueba que cada letra mide lo mismo
    (tolerancia 1/1000): **nunca se mueve una letra**. Si ninguna sirve, la
    copia se hace igual pero **no dice ser PDF/A** y la ventana nombra la
    fuente que falta (y cómo sacar el PDF/A desde Word). Las anchuras que
    faltan se miden con el propio MuPDF; Symbol y ZapfDingbats (las casillas
    de los formularios) llevan su tabla de letras escrita (`Differences`),
    porque si no otros programas no encuentran la marca.
  - **Colores.** Perfil sRGB hecho aquí (ICC 2.1, `srgb_profile`) como
    «output intent». Si hay colores de imprenta (CMYK), `DefaultCMYK` en cada
    página y dibujo con el perfil CMYK que usa MuPDF (190 kB, solo en esos
    documentos; así se ve exactamente igual que antes); si MuPDF no lo diera,
    uno sencillo hecho aquí (`cmyk_profile`). Al rebajar las imágenes para
    caber en el tamaño máximo se vuelve a poner (`rewrite_images` lo quita).
  - **Fuera** lo que PDF/A no admite: JavaScript (también el de los campos),
    acciones de abrir programas, sonidos, vídeos, `Interpolate`, funciones de
    transferencia, adjuntos (también los clips de página: en la ventana la
    casilla de quitar adjuntos se marca sola), `NeedAppearances`, XFA.
  - **Notas que se quedan**: imprimibles, visibles y con su dibujo (solo
    `AP/N`). **Capas**: con nombre y todas en `Order`.
  - **Metadatos XML** con `pdfaid` 2/B, iguales a la información del
    documento (título, autor, fechas) si se dejan; sin ella si se quitan
    los datos ocultos.
  - No se puede con un PDF protegido por su autor (`ProtectedPdfa`: PDF/A no
    admite cifrado y la protección no es nuestra para quitarla) ni con un XFA
    dinámico.
  - **Firmar después**: la firma con certificado de una copia PDF/A sigue
    siendo PDF/A; para eso el recuadro de la firma visible lleva su fuente
    dentro (`signing.appearance(whole_fonts=…)`, solo si el documento dice
    ser PDF/A, para no cambiar las demás firmas).
  - **Pruebas con veraPDF** (validador de la PDF Association, Java, versión
    fija 1.30.4 en `tests/verapdf/pom.xml`): en GitHub se descarga de Maven
    Central y `tests/core/test_pdfa.py` pasa por él las copias de todos los
    PDF de ejemplo (con las dos combinaciones de opciones), de un documento
    estudiado con todas nuestras marcas, Arial sin incluir, colores de
    imprenta, recursos heredados, transparencias, tamaño máximo y firmas
    visible e invisible. En un ordenador sin veraPDF esas pruebas se saltan;
    en GitHub (`CI`) faltar veraPDF es un fallo. También se comprueba que una
    copia normal no pasa (la prueba no es de adorno).
  - **Sin probar en LexNET ni en una sede de verdad**: lo tiene que probar
    Julen (o alguien que presente escritos).
  - Fallo de PyMuPDF encontrado de paso: `glyph_name_to_unicode` devuelve
    siempre 65533; se usa `pymupdf.mupdf.fz_unicode_from_glyph_name`.
- **O.11 hecho (adjuntos dentro del PDF).** Sin dependencias nuevas.
  `core/attachments.py`; ventana `ui/attachments_dialog.py`; franja
  `ui/attachments_banner.py`; botón «Adjuntos» en «Organizar». Dos clases de
  adjuntos, las dos del estándar: los del documento (la lista
  «EmbeddedFiles», el clip de Adobe; ahí van el XML de Factur-X/ZUGFeRD y
  los archivos de un portafolio) y los sujetos a un sitio de una página (la
  nota «FileAttachment», el clip dibujado). La ventana lista los dos (estos
  con «En la página N»), y permite abrir, guardar uno o varios, «Guardar
  todos…» en una carpeta, añadir (botón o arrastrando) y quitar (solo los
  del documento; el clip de una página se borra como cualquier nota).
  - **Lectura y escritura propias** de la lista del documento: las funciones
    `embfile_*` de PyMuPDF no saben de listas con ramas (`/Kids`, las de
    otros programas) y `embfile_del` cuenta mal (para cualquier adjunto que
    no sea el primero quita el nombre de uno y el archivo de otro). Se usan
    solo para crear el archivo nuevo (`embfile_add`); después se coloca en
    una rama propia si la lista tiene ramas, se quita la descripción vacía y
    se deja `/PageMode` como estaba (MuPDF lo cambia para que el documento
    se abra con la lista de adjuntos a la vista). «Preparar para enviar»
    usa ahora las mismas funciones para contar y quitar adjuntos.
  - **Añadir y quitar son órdenes** (`AddAttachment`, `RemoveAttachment`):
    van al diario, se guardan al guardar y Deshacer las devuelve. Quitar se
    prepara en el ayudante (`prepared`, se lleva una copia del archivo) para
    poder deshacer también después de guardar; al devolverlo se pierden las
    claves raras que tuviera (`/AFRelationship`). Máximo 100 MB por archivo
    añadido (viaja también en el diario). Un nombre repetido se guarda como
    «factura (2).xml». Avisan al guardar un PDF firmado
    (`_breaks_signatures`): la firma no cubre los adjuntos nuevos.
  - **Sacarlos:** lo escribe el ayudante (tiene los cambios sin guardar),
    entero o nada (temporal y cambio de nombre). El nombre que trae el PDF
    se limpia para Windows (`safe_name`: sin carpetas ni `..\`, sin letras
    prohibidas, `CON`/`NUL`… con `_` delante, cortado a 150 letras) y nunca
    se escribe encima de otro archivo salvo el que elige el usuario en
    «Guardar…» («factura (2).xml»). «Abrir» deja una copia de solo lectura
    en `%TEMP%\Papiro PDF adjuntos abiertos\<carpeta propia>` y la abre con
    su programa (avisa de que es una copia); las de hace más de un día se
    borran al abrir otra. Un PDF adjunto se abre en una pestaña propia (no
    va a recientes; al guardarlo se ofrece «Guardar como»). **Los programas
    no se abren nunca** (`PROGRAM_ENDINGS`: `.exe`, `.js`, `.bat`, `.vbs`,
    `.html`, macros de Office…, como Adobe): solo se guardan, con aviso.
  - **Al abrir** un PDF con adjuntos en el documento sale una franja que los
    nombra con «Ver adjuntos» y «Entendido» (los de página no, porque se ven
    en la propia página y habría que leer todas). Se quita en Ajustes →
    General → Archivos adjuntos (`avisar_adjuntos`). La ventana recuerda la
    última carpeta (`adjuntos/carpeta`). Ayuda F1 (`attachments`) y consejo
    del día. Sin probar en Windows de verdad abrir con su programa (el XML
    con el Bloc de notas o el navegador): lo tiene que probar Julen.
- **O.10 hecho (rellenar en serie), con tablas de Excel y CSV.**
  `core/series.py`; ventana `ui/series_dialog.py`; botón «Rellenar en serie» en
  «Rellenar y firmar». Trabaja sobre el archivo guardado (si hay cambios,
  ofrece guardarlos) y crea un PDF por fila en una carpeta («nombre -
  rellenos» junto al documento, se puede cambiar); el documento no cambia.
  - **La tabla:** CSV como lo guarda Excel en España (`;` y letras de
    Windows, cp1252), CSV UTF-8 (con o sin BOM), «Texto Unicode» (UTF-16 con
    tabuladores) y la línea `sep=;` de Excel. La primera fila son los nombres
    de las columnas; las filas vacías no cuentan; columnas sin nombre o
    repetidas se llaman «Columna N» o «Nombre (2)». Máximo 5.000 filas y 20 MB.
    Un libro de Excel (`.xlsx`, o un zip con otro nombre) se rechaza diciendo
    cómo guardarlo como CSV.
  - **Dónde van los datos:** campos del formulario (no los calculados, de solo
    lectura ni de contraseña) y **marcas** en el texto: `{Nombre}` escrito en
    el documento (una carta hecha en Word y pasada a PDF) o en un cuadro de
    texto de «Escribir». Las de «Combinar correspondencia» de Word (`«Nombre»`)
    también, pero solo si una columna se llama así (para no tocar comillas
    normales). Los nombres se comparan sin mayúsculas, tildes, espacios ni
    signos (`series.key`; la ñ sigue siendo ñ). Al abrir la ventana ya vienen
    elegidas las columnas que se llaman como el campo, su última parte
    («datos.nombre») o su descripción.
  - **Cómo se escribe:** en el texto del documento, como «Corregir texto»
    (`text_edit.change_text`, con la fuente del propio documento); si el dato
    no cabe en la línea, **esa fila no se crea** y se dice al terminar (nunca
    sale un PDF con una marca a medias). En los cuadros de texto propios, se
    cambia su texto (`notes.changed`). En los campos, como al rellenar a mano
    (`forms._set`, formatos de importe y fecha con `form_calc.typed_value`,
    totales recalculados una vez por copia). Casillas: «sí», «x», «1», «✓»…
    marcan; vacío o «no» no. Casillas «Sí»/«No» con un nombre y opciones:
    la que se llame como el dato. Listas: por su nombre o su código; si no
    está, se deja vacía y se avisa.
  - **Opciones** (se recuerdan en `rellenar_en_serie`): nombre de cada archivo
    («Solicitud - Ana García.pdf»; se propone la columna «Nombre», «Razón
    social», «Cliente»…; sin valor, «fila N»; nunca se escribe encima de un
    archivo que ya existe), fijar lo rellenado (por defecto no) y «Además, un
    PDF con todos juntos» para imprimir (en ese, siempre fijado: dos copias del
    mismo formulario en un PDF compartirían los campos).
  - Se hace en un proceso aparte (`file_work.SERIES`) que va contando
    («Rellenando 7 de 20…», mensajes `("progress", hechos, total)`); «Parar»
    deja los ya creados. Formulario XFA dinámico: no se puede (lo dice);
    híbrido: las copias pierden la copia XFA, para que Adobe enseñe lo
    rellenado. PDF firmado: avisa de que las copias pierden las firmas (se
    firman después con «Firmar varios documentos»). Con contraseña: las
    copias salen sin ella.
  - Ayuda F1 (`fill_series`) y consejo del día.
  - **Excel directo (`.xlsx`, `.xlsm`):** Julen lo aprobó el 30/11/2026. Nueva
    dependencia `openpyxl` 3.1.5 (MIT, Python puro; trae `et-xmlfile`, MIT),
    en `pyproject.toml`, `versiones-fijadas.txt`, la lista de licencias del
    programa (`build.DIRECT_DEPENDENCIES`) y `AVISOS.txt`. `series.read_book`:
    primera hoja (si hay varias, la ventana dice cuál: «clientes.xlsx (Hoja1)»),
    resultados de las fórmulas (los que guardó Excel) y los valores como los
    enseña Excel en España (`cell_text`: «1234,50» con el formato de dos
    decimales, «21%», «31/12/2026», «Sí»/«No»). Se reconoce por lo que tiene
    dentro, no por la extensión. Los formatos antiguos (`.xls`) y `.ods` se
    rechazan diciendo cómo guardarlos como `.xlsx` o CSV.
- **O.9 hecho (números de página y marca de agua).** Sin dependencias nuevas.
  `core/page_marks.py`: una orden (`PageMarks`) para todo el documento que
  primero quita los números y marcas que puso este programa (en cualquier
  página) y luego pone los nuevos; así, volver a ponerlos tras añadir o
  quitar páginas renumera en vez de escribir encima, y la orden vacía es
  «Quitar los que hay». Se escriben en la propia página como texto normal
  (Helvetica y Helvetica-Bold con las letras de Windows, que todo lector
  tiene; se ve igual en Adobe y al imprimir), cada uno marcado como
  `/Artifact /Pagination` (Header, Footer o Watermark), como hace Acrobat:
  los lectores de pantalla se lo saltan. Como el texto del OCR
  (`text_layer`), cada página lleva sus propios trozos de contenido y la
  nota de cuáles son nuestros (`/LectorPDFMarks`); cómo estaba antes se
  guarda aparte (`/LectorPDFMarksBefore`) y Deshacer lo devuelve exacto. Lo
  de otros programas (un pie de Acrobat) no se toca. Seis sitios (arriba o
  abajo; izquierda, centro o derecha); dos textos en el mismo sitio van uno
  al lado del otro; un texto demasiado largo se escribe más pequeño. Textos
  con `{página}` y `{total}` (también `{pagina}`); «Añadir» pone esos, la
  fecha de hoy o el nombre del documento. Marca de agua en diagonal (de la
  esquina de abajo a la izquierda a la de arriba a la derecha) u horizontal,
  tres tamaños, cuatro colores e intensidad (transparencia, 30 % por
  defecto), delante del contenido para que se vea también sobre escaneados.
  Páginas: todas o «desde … hasta …», y el número de la primera (para no
  numerar la portada). Las posiciones salen de la página como se ve: con
  `/Rotate` y `/CropBox` se calcula a mano porque
  `page.transformation_matrix` de PyMuPDF olvida el recorte en las páginas
  giradas. Rompe las firmas (`_breaks_signatures`). Ventana
  `ui/page_marks_dialog.py` con la primera página tal como quedará
  (`page_marks.preview`, sobre una copia en memoria) y que recuerda lo
  elegido (`numeros_y_marca`); botón «Números y marca de agua» en
  «Organizar», ayuda (F1) y consejo del día. Límite conocido: si después se
  tapan datos o se corrige texto en una página con números, MuPDF reescribe
  esa página y esos números ya no se pueden quitar con «Quitar los que hay».
- **O.8 hecho (escanear desde el escáner).** Sin dependencias nuevas: WIA
  (la parte de Windows que usa «Fax y Escáner de Windows») se alcanza con un
  puente propio por `ctypes` (`core/wia.py`: el objeto COM
  `WIA.DeviceManager` por su interfaz `IDispatch`, la de los scripts), igual
  que `windows_store.py`. Se descartaron `pywin32` (grande) y `comtypes`
  (genera código al usarse, delicado con PyInstaller). El puente se prueba en
  Windows en GitHub con `Scripting.Dictionary` (ese Windows no tiene escáner).
  `core/scanner.py`: lista de escáneres, escanear desde el cristal (una hoja)
  o el alimentador (todas, una cara o las dos; WIA 1 y WIA 2: elige la parte
  «Feeder»/«Flatbed» si el controlador las separa) y, en cada página,
  enderezar (mide la inclinación hasta 5° en una copia pequeña, por las filas
  más nítidas, y la gira con `fz_warp_pixmap`; la página conserva el tamaño
  del papel leído), limpiar con los aspectos de «De foto a PDF» y quitar las
  caras en blanco (solo con el alimentador; un punto suelto de polvo no
  cuenta). Los fallos de WIA (sin papel, atasco, ocupado, tapa abierta,
  apagado, sin servicio WIA) se dicen con palabras; las hojas ya leídas se
  conservan. Ventana `ui/scan_dialog.py`: escanea en un hilo aparte (la
  ventana no se congela), «Parar» tras la hoja en curso, páginas en miniatura
  que se reordenan arrastrando o se quitan; recuerda escáner, origen,
  aspecto, calidad (200 o 300 ppp), casillas y carpeta (`escaner/…`). Al
  crear el PDF lo abre y reconoce el texto (casilla, activada por defecto).
  Botón «Escanear» en «Organizar», ayuda (F1) y consejo del día. Escáner de
  mentira para las pruebas: `PAPIRO_PDF_TEST_SCANNER` (carpeta de imágenes).
  **Sin probar con un escáner de verdad**: lo tiene que probar Julen (o
  alguien con un escáner o una multifunción en Windows).
- **O.7 hecho (preparar para enviar).** `core/prepare_send.py`;
  ventana `ui/prepare_dialog.py`; botón «Preparar para enviar» en «Organizar».
  Trabaja sobre el archivo guardado (si hay cambios, ofrece guardarlos) y crea
  una copia en un proceso aparte (`file_work.PREPARE`, cancelable); el
  original no cambia. La ventana dice antes lo que encontró (`look`): campos,
  notas, adjuntos y qué datos ocultos tiene, con el autor por su nombre.
  Opciones (se recuerdan en `preparar_envio`, salvo fijar el formulario, que
  siempre se propone): fijar lo rellenado (`doc.bake`; un campo sin aspecto se
  dibuja antes y una firma invisible se quita, porque MuPDF no aplana un
  recuadro vacío); fijar también notas, marcas, firmas y sellos (por defecto
  sí; si se dejan, se les borra el nombre de quien las hizo); quitar datos
  ocultos (por defecto sí: autor, programa, título, fechas, metadatos XML,
  `PieceInfo`, JavaScript del documento y de las páginas, miniaturas y, al
  reescribir entero con `garbage=4`, las versiones anteriores guardadas
  dentro); quitar adjuntos (solo si se pide y si los hay: una factura
  electrónica necesita su XML); «Que no ocupe más de N MB» (por defecto sí,
  5 MB; 1 MB = 1.000.000 bytes, lo más estricto). Si pasa del límite, las
  imágenes en color y gris se rebajan por pasos (150, 120, 100, 80 y 72 ppp)
  hasta que quepa; si no cabe, deja la copia más pequeña y dice que se divida.
  Sin límite no se tocan las imágenes. No usa `doc.scrub()`: borraría el texto
  oculto del OCR (deja de poder buscarse) y falla con algunos PDF.
  Un PDF con contraseña de apertura sale sin ella (las sedes no aceptan
  protegidos); uno restringido conserva su protección, como en «Comprimir».
  Un formulario XFA dinámico no se puede preparar (lo dice y manda a Adobe);
  uno híbrido pierde su copia XFA, así que Adobe enseña lo que se ve aquí.
  Firmado: avisa de que la copia pierde las firmas y que se firma después (la
  copia se puede firmar con certificado; hay prueba). Nombre propuesto sin
  tildes, eñes, espacios ni signos (`portal_name`): «Solicitud_de_beca_para_
  enviar.pdf», con `_2`, `_3` si ya existe.
  Fallo encontrado de paso: preguntar a PyMuPDF `needs_pass` sobre un
  documento ya abierto con su contraseña prueba la vacía y estropea lo que se
  lee y guarda después. `xfa.xfa_kind` usa ahora `is_encrypted`.
  PDF/A: hecho después, en la tarea O.7b (ver arriba).
- **O.6 hecho (reconocer texto en inglés).** `core/ocr.py` y
  `app/recursos/tessdata/eng.traineddata` (tessdata_fast 4.1.0, 3,9 MB,
  Apache 2.0; huella en el `LEEME.md` de esa carpeta, comprobada por una prueba).
  Se sacó del paquete `tesseract-ocr-eng` 4.1.0 de Ubuntu porque desde el
  contenedor no se puede descargar de GitHub; es el mismo origen que el español
  (su huella coincide con la del `spa` que ya iba).
  Por defecto cada página se lee en español y, si lo leído tiene más palabras
  comunes inglesas que españolas (`language_of`), se vuelve a leer con el modelo
  inglés, que acierta más en inglés (en una prueba, 127 de 147 palabras frente a
  115). Dentro de un mismo reconocimiento se prueba primero el idioma de la
  página anterior, así que un documento en inglés solo cuesta una lectura más,
  en su primera página. No se usa `spa+eng` a la vez: tarda casi el doble en
  todas las páginas y no lee mejor.
  Ajustes → General → Documentos escaneados → «Idioma del texto»: «Español o
  inglés (lo averigua solo)» (por defecto), «Solo español» o «Solo inglés»
  (ajuste `reconocer_texto_idioma`). El idioma entra en la huella de lo
  reconocido a medias (`ocr_cache.picture_key`).
  Fallo arreglado de paso: para saber si una página estaba al revés se contaban
  solo palabras españolas, y una página en inglés salía leída boca abajo (letras
  sin sentido). Ahora cuentan también las inglesas (`COMMON_WORDS`).
  Ejemplo nuevo: `tests/ejemplos/escaneado-ingles.pdf` (conocimiento de embarque
  inventado, torcido y con ruido). Ayuda: página «Reconocer texto en inglés» y un
  truco del día.
- **O.5 hecho (sello de empresa y «Recibido» numerado).** `core/stamps.py`.
  «Sellos» → «Nuevo sello con imagen (sello de empresa, logotipo)…» toma una
  foto o un escaneado y le quita el papel como a la firma, pero mirando el
  canal más oscuro de cada punto y no su gris (`my_signature.clean(...,
  colours=True)`): el amarillo o el rojo claro de un logotipo no se borran. Se
  pueden guardar hasta 12, con nombre (se propone «Sello de» + la empresa de
  Mis datos); la lista va en el ajuste `sellos/imagenes` y las imágenes en la
  carpeta `sellos` de los datos del programa (solo nombres `[A-Za-z0-9_-].png`,
  nunca una ruta fuera). «Recibido» ya no es solo la palabra: es un sello
  rojo con marco doble, «RECIBIDO», fecha y hora y «N.º de entrada:
  2026/0001»; cada clic da el número siguiente. «Sello «Recibido»: número de
  entrada…» elige si lleva número y hora, si empieza en 1 cada año, el
  siguiente número y una línea encima (se proponen las empresas de Mis datos);
  ajuste `sellos/recibido`. Deshacer quita el sello pero no devuelve el número
  (como un registro de verdad; se corrige a mano en esa ventana). Los dos son
  imágenes (anotación estándar de sello con imagen, como la firma) para que
  se muevan y cambien de tamaño enteros; «Recibido» se dibuja con la Helvetica
  del PDF a 8 píxeles por punto. No cuentan como firma (`AddPicture.signs =
  False`): al guardar no se propone «-firmado» y no tocan las firmas con
  certificado (van al final, como las notas). Ayuda F1 (`company_stamp`,
  `received`) y dos consejos al abrir.
- **O.4 hecho (Mis datos de empresa y perfiles).** `core/my_data.py`. «Yo»
  (los datos de siempre, ajuste `mis_datos`, sin cambios para quien actualiza)
  siempre está y es el nombre que se propone al hacer la firma; los demás
  perfiles van en `mis_datos/perfiles` (lista de `{nombre, tipo, datos}`), de
  tipo `persona` o `empresa`. La empresa guarda razón social, CIF/NIF,
  domicilio fiscal (dirección, CP, localidad, provincia), teléfono, correo,
  IBAN, representante, su DNI y su cargo; al añadir una, el representante sale
  ya con el nombre y el DNI de «Yo». Las personas guardan también su IBAN.
  Cada tipo tiene sus reglas para reconocer los campos (`datum_for(..., kind=)`):
  con un perfil de empresa, «Razón social», «CIF», «NIF de la entidad»,
  «Domicilio fiscal», «IBAN», «Nombre/DNI del representante», «Cargo»; las
  palabras de persona («Nombre», «Apellidos», «DNI», «Fecha de nacimiento») y
  lo que no es de la empresa («Entidad bancaria», «DNI del trabajador»,
  «Domicilio del representante») se dejan vacíos. Con varios perfiles, el menú
  de «Mis datos» ofrece «Rellenar con «…»» para cada uno y un submenú con sus
  datos sueltos; el clic derecho en un campo, igual. La ventana avisa (sin
  impedir guardar) si un DNI, NIE, CIF o IBAN no cuadra por su letra o dígito
  de control; un pasaporte o un número extranjero no se juzga. Ayuda F1
  (`my_data`, `my_data_edit`) y consejo al abrir.
- **O.3 hecho (nombres para todos).** El modo «Estudiar» se llama «Anotar» y
  el botón «Biblioteca» (ventana «Biblioteca del temario») se llama «Carpeta de
  documentos»; su ventana habla de «documentos», no de «temas». Lo que hacen no
  cambia. Por dentro sigue siendo `Mode.STUDY` y el ajuste `biblioteca/carpeta`:
  el último modo de cada documento se guarda por su nombre interno (`STUDY`), así
  que nadie pierde nada al actualizar. `features.FORMER_NAMES` guarda los nombres
  viejos de los modos: Ctrl+K y la ayuda (F1) encuentran el modo Anotar
  escribiendo «estudiar», y «biblioteca» o «temario» llevan a la Carpeta de
  documentos. Las notas de tareas anteriores de este plan dicen «modo Estudiar»:
  es el mismo modo.
- **O.2 hecho (cálculos de los formularios).** `core/form_calc.py`. El
  programa **nunca ejecuta los programas (JavaScript) de un PDF**: reconoce los
  estándar que escribe Acrobat al crear el formulario y hace lo que dicen.
  Cálculos: `AFSimple_Calculate` (suma, producto, media, mínimo, máximo; un
  nombre «padre» como `linea` suma todos sus campos) y la *notación
  simplificada* de Acrobat (`/** BVCALC precio * cantidad EVCALC **/`, con
  + − × ÷ y paréntesis). Se calculan en el orden de `/AcroForm/CO`, como
  Acrobat, después de cada cambio de un campo (dentro de `FillField`, así que
  deshacer, el diario y la recuperación devuelven también los totales). Un
  cálculo hecho a medida no se hace: ese campo se rellena a mano. Formatos:
  `AFNumber_Format` (miles, decimales, moneda, negativos), `AFPercent_Format`
  y `AFDate_FormatEx`/`AFDate_Format`. Como en Acrobat, el valor se guarda
  limpio (`1234.5`) y se dibuja con formato (`1.234,50 €`); una fecha se
  guarda ya escrita como pide el campo. Lo escrito se entiende de muchas
  formas («1.234,5», «1234,50 €», «1/2/26», «1 feb 2026», «hoy»); si no es
  una cantidad o una fecha, el campo se queda como estaba y la barra de
  abajo dice qué va. Los campos calculados no se tiñen, no se escriben, Tab
  los salta y Mis datos no los toca. Detalles: los nombres de mes salen en
  inglés («mmm») como en Acrobat; los negativos «en rojo» (negStyle 1 y 3)
  llevan signo o paréntesis, sin color. Ayuda F1 `form_calculations` y
  consejo al abrir. Ejemplo: `tests/ejemplos/factura.pdf`.
- **O.1 hecho (formularios XFA).** `core/xfa.py` distingue dos tipos:
  *dinámico* (`/NeedsRendering` o sin campos normales: fuera de Adobe solo se ve
  «Please wait…») e *híbrido* (trae también campos normales: se rellena aquí,
  pero Adobe enseña su propia copia XFA de los datos, así que lo escrito aquí
  puede salir vacío en Adobe y para quien lo reciba). Al abrir, una franja lo
  dice (`ui/xfa_banner.py`) con «Abrir en Adobe Reader» (si Windows dice dónde
  está: registro *App Paths* `Acrobat.exe` / `AcroRd32.exe`), «Qué hago» (ayuda
  F1 `xfa_forms`) y «Entendido». «Rellenar campos» y «Mis datos» en uno
  dinámico explican por qué no. El programa **no toca el XFA** (ni lo rellena
  ni lo quita): quitarlo haría que Adobe enseñase los campos normales, pero las
  sedes que leen los datos XFA los recibirían vacíos; sería una decisión
  aparte de Julen. Sin consejo al abrir: la franja sale sola cuando hace falta.
  Ejemplos: `tests/ejemplos/formulario-xfa-dinamico.pdf` y `-hibrido.pdf`.
- **Para todas las tareas O.x (petición de Julen, 29/11/2026):** cada función
  nueva o cambiada lleva su página de ayuda (F1) y, si merece la pena que la
  gente la descubra, su **consejo al abrir el programa** (`TIPS` en
  `app/ui/help_topics.py`). Con calidad de programa de renombre: nada a medias,
  probada en Windows y con Adobe antes de darla por terminada.
- Lo que ya servía bien en oficina: rellenar formularios, Mis datos, firma
  manuscrita y con certificado (también varios documentos de una vez y los
  certificados de representante), unir, dividir, comprimir, contraseña y
  tapar datos.
- Propuesto y dejado para más adelante (no elegido el 29/11/2026): crear
  formularios (añadir campos), «Enviar por correo» con el programa de correo
  del ordenador, pasar Word o Excel a PDF con el Word instalado, dividir un
  escaneo largo por hojas en blanco e imprimir varias páginas por hoja.
- «Descartado: funciones de empresa» (docs/producto.md §6) se refiere a gestión de
  empresa y trabajo en equipo en línea, no al papeleo de oficina; aclarado
  allí.

## Revisión final de la versión de Windows (30/11/2026)
Antes de dar Windows por terminado (y empezar la Fase 7), Julen pidió revisar lo
nuevo (oficina O.1–O.11 y Excel) y comprobar que el programa entero está completo
y aguanta archivos raros, como su «X.docx.pdf» que era un Word. Informe completo:
[`docs/revision-final-windows.md`](docs/revision-final-windows.md).

| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| R.1 | Arreglos de la revisión: una foto o página web con nombre `.pdf` ya no cierra el programa, una lista de adjuntos dañada ya no lo cuelga, un PDF cortado reparable se abre, códigos postales con su cero desde Excel, «Imprimir» a la vista en el modo Leer, marca de internet en los adjuntos sacados | Abro esos archivos y el programa sigue abierto; relleno en serie con «08001» y sale «08001» | ✅ publicado en la 1.1.0 y probado en R.4 |
| R.2 | Revisar «Guardar como PDF/A» y «Abrir documentos de Word y otros formatos» cuando se unan | Revisados con los mismos archivos raros | ✅ |
| R.3 | Lo que falta comparado con otros programas: Julen eligió (30/11) G1–G7 y G10 del informe, una tarea y un pull request cada una | Las ocho, hechas | ✅ |
| R.3a | G5 Pestañas: clic derecho (ver al lado, cerrar, cerrar las demás y las de la derecha, abrir la carpeta, copiar la ruta) y volver a abrir la pestaña cerrada (Ctrl+Mayús+T) | Cierro una pestaña sin querer y Ctrl+Mayús+T la abre en su página | ✅ |
| R.3b | G6 Propiedades del documento, y cambiar título y autor | Veo la versión, el tamaño de página, las letras y la seguridad de un PDF | ✅ |
| R.3c | G7 Números de página del propio documento (i, ii, iii…) | En un libro con prólogo en romanos, «Página» dice «vii (7)» y puedo escribir «vii» | ✅ |
| R.3d | G4 Captura de una zona como imagen | Copio un esquema y lo pego en Word | ✅ |
| R.3e | G1 Vista de dos páginas (como un libro) y página a página | Leo un temario a doble página en una pantalla ancha | ✅ |
| R.3f | G2 Imprimir varias páginas por hoja, en folleto, solo pares o impares y en orden inverso | Imprimo 4 páginas por hoja | ✅ |
| R.3g | G3 Recortar páginas | Quito el margen blanco de un escaneo y se ve igual en Adobe | ✅ |
| R.3h | G10 Barras de Anotar y Organizar más cortas | En un portátil se ve todo sin deslizar la barra | ✅ |
| R.3i | E1 Sustituir páginas por las de otro PDF | Cambio la última hoja por la misma firmada y escaneada | ✅ |
| R.3j | E2 Duplicar páginas y pasar páginas de una pestaña a otra | Copio dos páginas de un PDF y las pego en otro | ✅ |
| R.3k | E3 Intercalar caras escaneadas (delante y detrás) | Escaneo las caras de delante y luego las de detrás y quedan en orden | ✅ |
| R.3l | E4 Quitar las páginas en blanco | Un escaneo pierde las hojas en blanco | ✅ |
| R.3m | E5 Cambiar el tamaño de las páginas | Un PDF en A3 y Carta queda todo en A4 | ✅ |
| R.3n | E6 Editar las imágenes del original (mover, borrar, cambiar) | Cambio el logotipo de un documento | ✅ |
| R.3o | «Copia sin anotaciones» (pedido por Julen el 01/12/2026: pasar un temario sin sus subrayados; «Ocultar anotaciones» solo cambia la vista). Una copia aparte sin lo suyo; el documento no cambia | Mando a alguien mi temario limpio y en Edge no se ve nada mío | ✅ |
| R.3p | Versión 1.1.0 (01/12/2026): reúne la Fase 6, el trabajo de oficina, la revisión final y la copia sin anotaciones, para instalarla en el ordenador de Julen antes de las pruebas R.4 | Actualizo con un clic a la 1.1.0 | ✅ (Release v1.1.0 publicada el 01/12/2026; actualizada con un clic en el ordenador de Julen) |
| R.3q | G9 Corrector ortográfico (pedido por Julen el 01/12/2026 al usar la 1.1.0; en la revisión del 30/11 se había dejado para más adelante) con el corrector de Windows, sin internet y sin dependencias: línea roja ondulada en los textos de la página, las notas, los campos de formulario y «Corregir texto»; botón derecho con sugerencias, «Añadir al diccionario» y «Omitir»; Ajustes → Ortografía | Escribo «artculo» en un texto y sale en rojo; con el botón derecho elijo «artículo» | ✅ |
| R.3r | Tratar los textos propios como parte del documento (pedido por Julen el 01/12/2026): resaltar, subrayar y tachar palabras de tus cuadros de texto con las mismas herramientas, y que el buscador los encuentre | Resalto en amarillo una palabra de mi propio texto y lo encuentro con Ctrl+F | ✅ |
| R.3s | Arreglo de R.3r (pedido por Julen el 01/12/2026): un resaltado o subrayado puesto en un texto propio con una versión anterior (sobre la página, no dentro del texto) se quedaba en su sitio al mover el texto. Ahora, al mover, cambiar o borrar el texto, se lo lleva dentro. Mover un texto con marcas dentro daba un error | Muevo un texto mío que resalté con la 1.1 y el resaltado va con él; Ctrl+Z lo deja todo como estaba | ✅ |
| R.4 | Pruebas en el ordenador de Julen (Claude) y las de sus manos | `docs/pruebas-pendientes.md`, apartado «Revisión final» | ✅ hechas el 01/12/2026 (resultados debajo) y repetidas con cada versión; lo que pide un aparato que no hay, en `docs/pruebas-pendientes.md` |
| R.4a | Arreglos de las pruebas R.4: los Word en Cambria salían en negrita; Excel, Word (.doc) y PowerPoint nunca se pasaban con Office (Office añadía «.pdf» al nombre temporal y no se encontraba); Ctrl+Z y Ctrl+Y no hacían nada tras un menú de la barra o una ventana hasta hacer clic en la página; los botones propios de Qt salían en inglés («Yes», «No», «OK») | Abro un Word en Cambria y se ve como en Word; abro un Excel y lo pasa Excel; Ordenar ▸ Duplicar y Ctrl+Z lo deshace; «Quitar páginas en blanco» pregunta «Sí / No» | ✅ |
| R.4b | Versión 1.1.1 (01/12/2026): lleva a Julen los arreglos de R.4a con «Actualizar ahora» | Actualizo con un clic a la 1.1.1 y un Word en Cambria se ve normal | ✅ Release v1.1.1 publicada |
| R.6 | Detalles de las pruebas R.4: el programa vacía solo las carpetas temporales «Papiro PDF convertidos» y «Papiro PDF adjuntos abiertos» (lo que tenga más de unos días); «Recortar márgenes blancos» deja un poco de aire; un logotipo no se sale de la página al agrandarlo; un .doc y un .docx con el mismo nombre no dan dos pestañas iguales; un archivo vacío dice que está vacío | Abro los mismos archivos de la prueba R.4 y todo se ve bien; las carpetas temporales no crecen | ✅ (ver notas de R.6) |
| R.7 | Interfaz en inglés (G8), y después catalán, euskera y gallego. Ajuste del idioma; por defecto, el de Windows | Pongo Windows en inglés y todo el programa, la ayuda y los consejos salen en inglés | ✅ Inglés (R.7a: Ajustes → Idioma, instalador en inglés). R.7b: catalán, euskera y gallego completos (2.675 textos cada uno, mismas pruebas que el inglés), activados el 06/12/2026 por decisión de Julen sin revisión de hablantes (proyecto gratuito); antes, repaso de términos, textos sin traducir y menús. Instalador también en catalán (Inno Setup no trae euskera ni gallego: pregunta el idioma); botones propios de Qt en los cinco idiomas. Los nombres «-firmado» y «_para_enviar» salen en el idioma de la interfaz |
| R.7c | Ayuda y consejos para cualquier persona (pedido por Julen el 04/12/2026): los consejos «¿Sabías que…?», la ayuda (F1), las descripciones de los botones y los textos de ejemplo dejan de hablar de temas, leyes y artículos y enseñan trucos generales; «Ir a artículo» pasa a llamarse «Ir a apartado» (sigue entendiendo «art. 14») | Abro el programa varias veces y los consejos sirven para cualquiera; en la ayuda no sale «el tema y la ley» | ✅ (ver notas de R.7c) |
| R.8 | Pasar un PDF a Word editable (G11, aprobado por Julen el 01/12/2026: «mucha gente lo usa»): párrafos, tablas, imágenes, negritas y columnas. Antes de elegir la pieza, comparar tamaño y resultado de las opciones; puede descargarse la primera vez que se usa | Paso un tema del BOE y un contrato a Word y los edito en Word sin rehacerlos | ✅ hecha (ver notas de R.8); probada en el ordenador de Julen con Word (07 y 28/12) |
| R.9 | Crear formularios (G12): añadir campos de texto, casillas, opciones, listas, fecha y hueco de firma a un PDF; detectar los huecos de un PDF plano | Convierto un impreso escaneado en un formulario que se rellena en Adobe y en Edge | ✅ hecha (ver notas de R.9); probada en el ordenador de Julen y en Edge (15/12) |
| R.10 | «Enviar por correo»: guarda y abre un correo nuevo con el PDF adjunto en Outlook o Correo de Windows; con Gmail u otro correo web, abre un correo nuevo y la carpeta con el PDF marcado para arrastrarlo | Pulso «Enviar por correo» y solo tengo que escribir a quién | ✅ hecha (ver notas de R.10); probada en el ordenador de Julen con Gmail (07/12) |
| R.11 | Traducir (excepción a «Sin IA» aceptada por Julen el 01/12/2026, ver CLAUDE.md §2.8): traducción dentro del ordenador con un modelo libre y gratuito (como el de Firefox), sin internet una vez descargado cada idioma (solo cuando se pide); traducir lo seleccionado y la página en un panel al lado, sin cambiar el PDF | Traduzco una página de un PDF en inglés sin internet y el texto no sale del ordenador | ✅ CTranslate2 + OPUS-MT (elegido por Julen el 06/12/2026): botón «Traducir» en Leer, panel al lado con la página o lo seleccionado, 9 idiomas descargables una sola vez desde la Release «modelos-traduccion-1»; ver «Notas de R.11» |
| R.12 | Cambiar el nombre a **Papiro PDF** (decidido por Julen el 06/12/2026: ya es un editor completo, y «Lector-PDF» se queda corto y no se distingue al buscarlo). Versión 1.2.0. El programa pasa a ser `Papiro-PDF.exe`, el repositorio `Lehendakari02/Papiro-PDF` y la carpeta de datos `%LOCALAPPDATA%\Papiro-PDF` (la antigua se renombra sola al arrancar). El instalador conserva el AppId, así que instalar Papiro encima de Lector-PDF es una actualización: se instala en `Programs\Papiro-PDF`, borra la carpeta y los accesos directos antiguos y quita las entradas antiguas de «Abrir con». Sin repositorio puente (decidido por Julen: solo lo tienen unos pocos amigos y familiares, que instalan la 1.2.0 a mano una vez; la 1.1.1 no encuentra versiones en el repositorio renombrado). No se renombran las marcas internas `LectorPDF…`/`lectorpdf-…` de los PDF ni el ProgId `LectorPDF.Documento` (ver CLAUDE.md §1). Logo nuevo con un rollo de papiro (elegido por Julen el 06/12/2026) y un icono propio para los archivos PDF (una hoja con «PDF», `documento-pdf.ico`, junto al programa) | Instalo la 1.2.0 encima de la 1.1.1: se llama Papiro PDF, vuelven mis pestañas y ajustes, el doble clic en un PDF sigue abriéndolo y en «Abrir con» no sale dos veces; los PDF se ven con la hoja «PDF» y el programa con el rollo | ✅ publicado en la 1.2.0 |
| R.13 | Versión 1.2.0, la versión final de Windows (07/12/2026): reúne R.3q–R.3s, R.6–R.12 (corrector, tus textos como parte del documento, idiomas, ayuda para cualquier documento, Pasar a Word, Crear formulario, Enviar por correo, Traducir y el nombre Papiro PDF). Novedades para la Release en [`docs/novedades-1.2.0.md`](docs/novedades-1.2.0.md). Quien tenga Lector-PDF 1.1.1 instala la 1.2.0 a mano una vez (sin repositorio puente, R.12); desde la 1.2.0, «Actualizar ahora» vuelve a funcionar | Julen crea la Release `v1.2.0` («Papiro PDF 1.2», con el texto de las novedades), GitHub adjunta el instalador y la portátil, y la instala encima de la 1.1.1 | ✅ Release v1.2.0 publicada el 07/12/2026 e instalada por Julen encima de la 1.1.1 |
| R.14 | Arreglo (07/12/2026, Julen con la 1.2.0): con un PDF abierto, otro programa (una automatización suya que añade notas) lo reescribió y cada página que Papiro volvía a dibujar salía en blanco, con los subrayados encima. Causa: MuPDF lee el archivo a trozos mientras está abierto y, en Windows, otro programa puede reescribirlo; los trozos salían del archivo nuevo. Ahora el proceso ayudante lee el PDF entero en memoria al abrirlo y al guardarlo (`render_service._open_pdf`; los de más de 512 MB se siguen leyendo del disco). Guardar encima avisa como siempre de que otro programa lo ha cambiado (`save_checks.CHANGED_OUTSIDE`). Recuperado su trabajo con «No guardar» + «Recuperar cambios descartados» | Otro programa cambia el PDF que tengo abierto y sigo viendo mis páginas bien | ✅ fusionado; publicado en la 1.3.0 |
| R.15 | Arreglo (07/12/2026, Julen con la 1.2.0): «Ocultar anotaciones» seguía diciendo «Ocultar» con las anotaciones ya ocultas. Revisados todos los botones que se encienden y se apagan. Regla (como Word, Adobe y Edge): lo que se nombra por lo que es (panel, modo, forma de ver) se queda hundido, con marca en los menús, mientras está puesto; lo que se nombra con un verbo que va en un sentido cambia el nombre a lo que hará. Ahora dicen «Mostrar anotaciones» y «Dejar de ver al lado» (con su descripción), también en el buscador de funciones (Ctrl+K) y en la ayuda; Miniaturas, Índice, Anotaciones, Modo lectura, Traducir y Pantalla completa se quedan hundidos mientras están abiertos (`MainWindow._refresh_toggles`). Ya iban bien: las herramientas, Dos páginas, Repaso y los del menú Ver | Oculto las anotaciones y el botón dice «Mostrar anotaciones» | ✅ fusionado; publicado en la 1.3.0 |
| R.16 | Pruebas de Claude en el ordenador de Julen con la 1.2.0 (07/12/2026): Pasar a Word (abierto en Word 2016), Crear formulario, Enviar por correo (su Outlook 2016 no tiene cuenta: sale la ventana para escribir en Gmail, bien), Traducir (descarga, página, selección y gallego pasando por el español), euskera y corrector: todo funciona. Resultados en `docs/pruebas-pendientes.md`. Arreglado ya (R.16a): en Word, una línea que se queda corta sin punto final («PREÁMBULO», «Y ENTENDIEREN,») ya no se pega al párrafo siguiente ni lo parte (`word_export._new_paragraph`); un título encima de dos columnas va antes de ellas y no dentro de la izquierda (`_above_columns`); el aviso «van como imagen» de un escaneado sale en una ventana, porque Word se abre encima de la barra de estado. **Arreglado en R.16b (14/12/2026)**, lo que Julen dejó para la semana siguiente: (b) Traducir no se refresca tras «Reconocer texto» (sigue diciendo que la página no tiene texto hasta pulsar «Traducir de nuevo»); (c) Traducir traduce cada línea de un texto reconocido por separado: hay que unir las líneas de un mismo párrafo antes de traducir; (d) el buscador de funciones (Ctrl+K) no encuentra «Ajustes» (ni el resto del menú Archivo); (e) la ventana de Ajustes es más alta que la pantalla (pestaña General) y «Cerrar» queda debajo de la barra de tareas: cada pestaña con barra de desplazamiento y la ventana a la altura de la pantalla; (f) en Abrir recientes el 11.º sale con el número «1» repetido. Cómo: (b) al terminar «Reconocer texto», el panel Traducir abierto en modo página traduce solo (`TranslatePanel.text_recognised`); (c) `translation.join_wrapped_lines` une una línea con la anterior si esa no acaba en punto (ni «:», «;», «?», «!», comillas) y la nueva empieza en minúscula; un guion al final de línea pega la palabra; (d) Ctrl+K busca también las órdenes del menú sin botón (Ajustes, Versiones anteriores, Recuperar cambios descartados, Volver a como estaba al abrirlo, Reabrir pestaña, Buscar actualizaciones, Copiar informe de error), solo cuando se escribe algo y si están disponibles, con «Menú Archivo» o «Menú Ayuda» en la etiqueta (`CommandPalette._menu_commands`); (e) ya lo arregló la tarea 7.9 (cada pestaña de Ajustes se desplaza); (f) como Word: 1…9, 10 con la tecla 0 y del 11 en adelante el número sin tecla (`recent_number`) | Pasar el BOE a Word: el preámbulo sale en sus párrafos. Ctrl+K y escribir «ajustes»: sale Ajustes | ✅ R.16a fusionado (PR 175); R.16b fusionado (PR 190); luego la versión final (R.17) |
| R.17 | Versión 1.3.0, la versión final de Windows, Mac y Linux a la vez (14/12/2026; Julen decidió el 08/12 publicar las tres juntas, tarea 7.7): reúne R.14–R.16 y la Fase 7. Se llama 1.3 y no 1.2.1 porque trae dos sistemas nuevos. Novedades para la Release en [`docs/novedades-1.3.0.md`](docs/novedades-1.3.0.md) | Julen crea la Release `v1.3.0` («Papiro PDF 1.3», con el texto de las novedades); GitHub adjunta el instalador y la portátil de Windows, los dos `.dmg` y el AppImage; en su Windows, «Actualizar ahora» pasa de la 1.2.0 a la 1.3.0 | ✅ Release v1.3.0 publicada por Julen el 14/12/2026 (el AppImage, en el segundo intento: la primera vez la comprobación de Linux se quedó parada) e instalada en su Windows con «Actualizar ahora» el 15/12 |
| R.18 | Arreglos tras la ronda de Claude en el ordenador de Julen con la 1.3.0 (15/12/2026; resultados en `docs/pruebas-pendientes.md`): (a) en un escaneado, una mota leída como «:» en su propia línea partía una frase al traducir y una letra suelta («z») salía traducida: esas líneas se dejan fuera (`translation._is_speck`); (b) en Ctrl+K, Ajustes y las demás órdenes del menú salían sin icono: Ajustes, Versiones anteriores y Buscar actualizaciones tienen uno propio, el resto toma el de una función parecida. Versión 1.3.1 con [`docs/novedades-1.3.1.md`](docs/novedades-1.3.1.md) | Traducir un escaneado: «vía pública» en la misma frase | ✅ fusionado (PR 192); Release v1.3.1 publicada por Julen el 15/12/2026. Julen probó en Edge un formulario creado con Papiro: funciona |
| R.5 | Preparar la publicación (decidido por Julen el 30/11, sin promoción personal y sin ánimo de lucro): página de GitHub con capturas, GitHub Sponsors y Ko-fi en la página y en «Acerca de», y subirlo a winget, AlternativeTo y Uptodown | Busco «Papiro PDF» en winget y en Uptodown y lo instalo desde allí | 🔶 hecho: página de GitHub con capturas y «Apoyar el proyecto», botón «Apoyar», subida automática a winget y versión final 1.4.0 preparada (novedades y capturas con V.1 a V.18); Release `v1.4.0` publicada el 29/12/2026 y enviada a winget (PR 520249 de `microsoft/winget-pkgs`); fichas de AlternativeTo (cola gratis, sin fecha) y Uptodown enviadas; faltan que las acepten los tres y que GitHub apruebe Sponsors (ver «Notas de R.5») |

### Resultados de las pruebas R.4 (01/12/2026, Claude en el ordenador de Julen)
Versión 1.1.0 instalada con «Actualizar ahora»: volvieron las pestañas y la
página. Todo lo de la lista «lo que puede hacer Claude» funciona, salvo los
cuatro fallos arreglados en R.4a:
- Archivos raros: foto, PNG y página web con nombre `.pdf`, adjuntos dañados,
  PDF cortado y archivo vacío → aviso o se abre; el programa nunca se cierra.
- Word con nombre `.docx.pdf` y los formatos doc, docx, xls, xlsx, ppt, odt,
  rtf, txt y epub se abren.
- Carpeta de red (`\\localhost\c$\…`) y ruta de más de 260 letras: abrir,
  subrayar y guardar.
- Barras en su pantalla (M28U al 125 %): en Leer y Rellenar y firmar no queda
  nada detrás de «Más»; en Anotar, Reconocer texto, Ver al lado, Enlazar a,
  Carpeta de documentos, Añadir margen e Insertar hoja; en Organizar,
  Adjuntos, Comprimir y Contraseña.
- Adjuntos, Rellenar en serie desde Excel («08001»), oficina (XFA, factura,
  perfiles con CIF, sellos, OCR en inglés, números y «COPIA», PDF/A-2b), las
  mejoras R.3 (dos páginas, 4 por hoja, folleto, recortar, duplicar, copiar y
  pegar entre pestañas, sustituir, intercalar, quitar blancas, A4, logotipo y
  Ctrl+Z de cada una), la copia sin anotaciones y «Copiar informe de error»
  (sin el nombre de usuario).
- En lugar de mirar en Edge (Claude solo puede verlo), se comprobaron los
  archivos guardados con PyMuPDF.
- VALIDe (con permiso de Julen): un PDF firmado con su certificado FNMT del
  almacén de Windows, sin pedir PIN, da «Firma válida» (con su nombre como
  firmante). VALIDe pide un código de seguridad que tiene que escribir Julen.
- Detalles menores: «Recortar márgenes blancos» deja el recorte muy pegado al
  texto; un logotipo se puede agrandar más allá del borde de la página; un .doc
  y un .docx con el mismo nombre dan dos pestañas iguales; el aviso de un
  archivo vacío es el general. Arreglados en R.6.

Notas de R.6 (decisiones de detalle de Claude):
- Carpetas temporales: al abrir el programa, en segundo plano, se borra lo que
  lleva más de un día sin usarse en «Papiro PDF convertidos» y «Papiro PDF
  adjuntos abiertos» (antes la segunda solo se vaciaba al abrir «Adjuntos» y
  la primera nunca). Un PDF convertido con cambios en el diario de recuperación
  (pendientes o descartados) no se borra. Lo que otro programa tiene abierto se
  queda hasta la próxima vez.
- «Los márgenes blancos» deja ahora 6 mm de papel alrededor (antes 3 mm), y la
  ventana tiene «Dejar alrededor» para elegirlo (0 = pegado al texto); se
  recuerda.
- Las imágenes del documento (E6) se paran en el borde de la página al moverlas
  y al agrandarlas, como las notas y las formas. Una que ya se salía (una
  página escaneada más grande) puede seguir igual de grande, pero no crecer.
- Un documento convertido (Word, RTF…) muestra en la pestaña y en el título de
  la ventana el nombre del original («Tema.doc», «Tema.docx»).
- Un archivo de 0 bytes dice «El archivo está vacío» y sugiere volver a
  descargarlo, en vez del aviso general.

Notas de R.7c (decisiones de detalle de Claude):
- Regla: la ayuda, los consejos y los textos de ejemplo se escriben para
  cualquier persona y cualquier documento (apuntes, contratos, facturas,
  manuales…), nunca pensando en un uso concreto. Las palabras que solo ayudan a
  encontrar una función (Ctrl+K y F1: «ley», «tema», «artículo») se quedan.
- «Ir a artículo» → «Ir a apartado» («Go to section»); los ejemplos empiezan por
  «3.2» y «capítulo II» y la casilla de la página propone «3.2».
- «Lee, estudia, rellena y firma» → «Lee, anota, rellena y firma» (bienvenida,
  «Abrir con…» de Windows e instalador), como el modo «Anotar».
- Consejos cambiados: ver dos documentos a la vez; pasar un documento limpio
  (antes «el temario»); ir a «3.2» o «capítulo II»; enlace a la página o el
  apartado; los documentos de Word…; el OCR en inglés sin «bill of lading».
  Ejemplos: «casa»/«casas», «camion»/«CAMIÓN», «Informe.doc», «una carta en
  español, un contrato en inglés».

Notas de R.8 (decisiones de detalle de Claude):
- **Pieza propia, sin dependencias.** Comparadas: pdf2docx (MIT) trae OpenCV y
  fontTools (unos 110 MB más en el instalador, y numpy, que el programa deja
  fuera) y la tabla de PyMuPDF con su análisis por modelo entrenado (no va en el
  programa; «Sin IA»). Se hace con lo que ya trae PyMuPDF (letras, dibujos,
  tablas por sus líneas con `find_tables(use_layout=False)`) y el .docx se
  escribe a mano, como el resumen (`core/word_export.py`). Una prueba comprueba
  que no se carga ningún modelo.
- **Dónde está:** Organizar → «Convertir» → «Pasar a Word», y «Exportar» tiene
  la opción «Un documento de Word». Se recuerda lo elegido; al terminar el
  documento se abre en Word (o en el programa de los .docx). El PDF no cambia.
- **Qué sale:** párrafos enteros (las líneas unidas, y las palabras partidas
  con guion juntas), con alineación, sangrías y espacio entre párrafos; letra,
  tamaño, negrita, cursiva, color, superíndices y enlaces; los títulos (más
  grandes, o cortos y en negrita) como «Título 1–3» de Word, para el panel de
  navegación; tablas con líneas (celdas unidas y de color); filas con huecos
  (impresos, facturas sin líneas) con tabulaciones; los índices con puntos
  («Título I ....... 4») con tabulación de puntos y el número a la derecha; dos
  columnas como columnas de Word; imágenes (cada una una sola vez, y nunca más
  nítida que 220 ppp a su tamaño en la página); dibujos con pocas letras
  (esquemas, gráficos) como imagen; lo escrito en los campos de un formulario;
  el encabezado y el pie que se repiten, una vez, con el número de página como
  campo de Word.
- **Por defecto el texto sigue de una página a otra** (como Adobe al exportar
  «con flujo»): un párrafo cortado por el final de la página o de la columna
  sale entero, y al editar Word reparte las páginas. «Cada página del PDF
  empieza una página de Word» deja las mismas páginas.
- **Lo propio:** tus subrayados, resaltados y tachados salen marcados igual en
  Word, y tus textos escritos en la página como texto (desmarcable). Las notas
  adhesivas y los dibujos a mano no salen.
- **Escaneados:** una página sin texto reconocido va como imagen (a 150 ppp, en
  JPEG si ocupa mucho menos) y el aviso dice que se reconozca el texto antes. Con
  texto reconocido sale el texto y no la imagen del escaneo.
- **Tamaño:** el BOE de ejemplo (39 páginas, 322 KB) da un Word de 58 KB en
  menos de un segundo; el tema escaneado de Julen (20 páginas, 6,4 MB, con texto
  reconocido), 31 KB.

Notas de R.9 (decisiones de detalle de Claude):
- **Dónde está:** Rellenar y firmar → «Crear formulario» (también con Ctrl+K y
  en la ayuda, F1). Sale una barra arriba, como «Preparar formulario» de
  Acrobat: Seleccionar, Texto, Casilla, Opción, Desplegable, Lista, Fecha y
  Firma; «Buscar huecos» (todo o esta página), «Cambiar…», «Quitar», «Probar»
  (deja de crear y lo rellenas para ver cómo queda) y «Terminar». Esc da un paso
  atrás y luego sale.
- **Poner y cambiar campos:** un clic pone el campo con su tamaño normal;
  arrastrar, del tamaño del recuadro (las casillas y opciones, cuadradas). Con
  Seleccionar: mover arrastrando o con las flechas (Mayús, más lejos), tirar de
  una esquina, Intro o doble clic abre «Cómo es el campo» (tipo, nombre, ayuda
  al pasar el ratón, obligatorio, solo lectura, varias líneas, máximo de letras,
  alineación, formato de fecha, opciones de la lista, valor de la casilla, letra
  y borde), Ctrl+D duplica, Supr quita, Tab pasa al siguiente, clic derecho da
  todo eso. Cada cosa es una orden: Deshacer, el diario y la recuperación valen
  igual que con lo demás (`core/form_design.py`).
- **Nombres:** cada campo toma el nombre de lo que pone a su izquierda o encima
  («Nombre:» → «Nombre»; si ya existe, «Nombre 2»); sin nada al lado,
  «Texto 1», «Casilla 1»… Las opciones puestas seguidas van al mismo grupo
  (solo se puede marcar una), con valores 1, 2, 3; los valores de casilla se
  guardan sin tildes (los lectores fallan con ellas).
- **Buscar huecos** (`core/form_detect.py`), como el «detectar campos» de
  Acrobat pero sin modelo entrenado (principio «Sin IA»): se mira la página
  dibujada en gris y se buscan líneas para escribir, recuadros, celdas vacías
  de tablas (las de encabezado se saltan), casillas pequeñas, «____» y
  «.......» en el texto, ☐ y recuadros de color claro. «Fecha» y «Firma» por la
  palabra de al lado; los recuadros altos, de varias líneas. No se toman: el
  texto subrayado, los puntos de un índice, las líneas de adorno de arriba y
  abajo de la página, ni las letras de un escaneado que parecen cajas. Vale en
  PDF escaneados (sin texto, sin nombres; con texto reconocido, con nombres).
  Funciona solo al empezar en un documento sin campos (hasta 50 páginas; más,
  con el botón) y todo lo puesto se quita con un Deshacer.
- **Cómo se guardan:** campos AcroForm estándar con su aspecto dibujado, en el
  orden de lectura de la página (Tab y lectores de pantalla), con letra Helvetica
  automática; la fecha con el formato y la comprobación de Acrobat (AFDate); la
  firma, un hueco de firma vacío que «Firmar con certificado» ya sabe usar. Los
  campos puestos en huecos van sin borde (el papel ya tiene su línea); los
  puestos a mano, con borde gris (ajuste). En un PDF firmado avisa al guardar,
  como con lo demás que invalida las firmas.
- **Ajustes → Formularios:** buscar los huecos al empezar (sí), borde en los
  campos puestos a mano (sí), letra de los campos nuevos (automática) y formato
  de las fechas (dd/mm/aaaa).

Notas de R.10 (decisiones de detalle de Claude):
- **Dónde está:** botón «Correo» en Leer, junto a «Imprimir» (con su nombre
  entero, «Enviar por correo», al pasar el ratón, en la ayuda y en Ctrl+K), y
  Archivo → «Enviar por correo…». Para que quepa en la barra de Leer de un
  portátil (prueba de 1280 de ancho), dos botones de Leer usan nombre corto:
  «Capturar» y «Página entera».
- **Con un programa de correo** (Outlook clásico, Thunderbird, eM Client… el
  que Windows tenga en `Software\Clients\Mail`), como Acrobat, Foxit y
  PDF-XChange: Simple MAPI (`MAPISendMailW` de `mapi32.dll`, con ctypes, sin
  dependencias) abre un correo nuevo con el PDF adjunto y su nombre de asunto.
  Se llama en un hilo aparte: Outlook no contesta hasta que el correo se envía
  o se cierra, y el programa sigue funcionando mientras. El programa nunca
  envía nada: el correo sale cuando la persona pulsa «Enviar».
- **Con un correo en el navegador** (Gmail, Outlook.com, Outlook de Microsoft
  365, Yahoo u «Otro», que usa `mailto:`): una página web no puede recibir un
  archivo, así que se abre un correo nuevo allí con el asunto y la carpeta con
  el PDF marcado (`explorer /select`) para arrastrarlo, como hace Acrobat con
  el correo web. Correo de Windows ya no existe (Microsoft lo cambió por el
  Outlook nuevo); si el Outlook nuevo no acepta Simple MAPI, el aviso de abajo
  lleva al navegador.
- **Qué pregunta:** si hay programa de correo, nada: se usa. Si no, la primera
  vez «¿Con qué correo escribes?» y lo recuerda. Si el programa falla, lo dice
  y ofrece el navegador (el fallo queda en el registro de errores local).
  Ajustes → General → «Enviar por correo»: con qué se escribe y «Ofrecer una
  copia más ligera si el PDF ocupa más de 20 MB» (sí).
- **Cambios sin guardar:** primero se guardan («Guardar y seguir»), como en
  Comprimir o Preparar para enviar, para que vayan en el correo.
- **PDF grandes:** pasados 20 MB (Gmail y Outlook.com admiten 25, muchos
  correos de empresa 20) ofrece «Enviar una copia más ligera» (Comprimir
  fuerte, en la carpeta `correo` de los datos del programa, con el mismo
  nombre; se borra a los 7 días), «Enviar así» o «Cancelar». Un PDF firmado va
  siempre tal cual (aligerarlo quitaría la validez de la firma). Si no se
  puede aligerar, va el original.

Notas de R.11 «Traducir» (decisiones de Julen y de detalle de Claude):
- **Motor y modelos (Julen, 06/12/2026, opción «motor dentro del programa»):**
  el motor de Firefox (Bergamot) no tiene versión para Windows que se pueda
  meter en el programa. Se usa **CTranslate2** 4.9.2 (MIT) con
  **SentencePiece** 0.2.3 (Apache 2.0), dentro del programa (unos 66 MB en la
  carpeta, 23 MB más en el instalador), y los modelos **OPUS-MT** de la
  Universidad de Helsinki (CC-BY 4.0), que no van en el programa.
- **Los idiomas:** español, inglés, francés, alemán, italiano, portugués,
  catalán, euskera y gallego. Cada par es un modelo de 50 a 90 MB que se
  descarga una sola vez, cuando la persona pulsa «Descargar», desde la Release
  `modelos-traduccion-1` del propio repositorio (marcada como *pre-release*
  para que el aviso de versiones nunca la tome por una versión). Sin modelo
  propio, el texto pasa por el español o el inglés (francés → gallego es
  francés → español → gallego; portugués → catalán, por los dos). Catalán,
  gallego y euskera van al inglés y vienen de él a través del español: sus
  modelos propios con el inglés traducían mucho peor con las frases de prueba.
  El portugués usa `en-ROMANCE` (con la palabra `>>pt<<`) y `ROMANCE-en`.
- **Hacer los modelos:** `tools/modelos_traduccion.py` (solo en GitHub, flujo
  «Modelos de traducción»): descarga cada modelo de Hugging Face, lo convierte
  a CTranslate2 con números de 8 bits, traduce una frase de prueba con el
  mismo código del programa y lo empaqueta con fechas fijas (mismo modelo,
  mismo archivo). Un archivo ya publicado nunca se sustituye. El programa solo
  acepta una descarga con el tamaño y la huella (SHA-256) escritos en
  `app/core/translation.py` (`MODELS`). Para añadir un idioma: añadirlo a
  `MODELS` sin tamaño, dejar que el flujo lo publique y escribir su tamaño y
  huella. En la Release quedan cuatro modelos que no se usan (`ca-en`, `gl-en`,
  `eu-en`, `en-eu`): esta sesión no puede borrar archivos de una Release;
  Julen puede borrarlos a mano si quiere, no molestan.
- **Dónde está:** botón «Traducir» en Leer (para que quepa, «Girar vista» pasa
  al menú Ver, con Ctrl+R), Ver → «Traducir», clic derecho sobre el texto
  seleccionado → «Traducir», y Ctrl+K. El panel sale a la derecha del
  documento (o de los dos documentos lado a lado) y sigue al de delante.
- **Qué hace:** traduce la página que se lee y, con «Traducir cada página al
  pasar» (sí), la nueva al cambiar de página; o lo seleccionado. El idioma se
  reconoce solo contando las palabras más comunes de cada idioma (sin modelo);
  unas pocas palabras seleccionadas toman el idioma de su página. Se traduce
  frase a frase (sin cortar en «art. 14» ni en iniciales) y los párrafos
  quedan como estaban. «Copiar la traducción», «Traducir de nuevo», «Detener».
  Las últimas 60 páginas traducidas se guardan para volver a ellas al momento.
  Una página escaneada ofrece «Reconocer texto». El documento nunca cambia.
- **Rapidez:** un hilo aparte (CTranslate2 deja trabajar al resto del
  programa mientras traduce), la mitad de los núcleos (hasta 4), 2 opciones
  por frase (`beam_size=2`). Los dos últimos modelos quedan cargados; a los
  5 minutos de cerrar el panel salen de la memoria.
- **Ajustes → General → Traducir:** a qué idioma («El idioma del programa»),
  «Traducir cada página al pasar» y la lista de idiomas descargados con lo
  que ocupan y «Borrar el idioma».
- **Comprobaciones en GitHub:** las pruebas traducen de verdad con el modelo
  inglés → español, y el programa de Windows se comprueba con
  `--check-translation` (que el motor y sus DLL van dentro).

Notas:
- **R.2 otros formatos:** los conversores (Word, LibreOffice, RTF, Word 97,
  Excel 97, Excel, PowerPoint y PowerPoint 97) aguantan 1.500 archivos
  estropeados a propósito sin colgarse ni cerrarse. Arreglado: un Excel con un
  valor escrito por error en la última celda (XFD1048576) intentaba dibujar
  diecisiete mil millones de celdas y se quedaba sin memoria. Ahora se leen solo
  las celdas que hay en el archivo y más de 50 filas o columnas vacías seguidas
  no se dibujan (`sheet_import._kept`); «Rellenar en serie» lee las filas solo
  hasta su última celda (`reset_dimensions`).
- **R.2 PDF/A:** «Preparar para enviar» con PDF/A funciona con todos los PDF de
  ejemplo (las pruebas de GitHub lo comprueban con veraPDF); con PDF estropeados
  a propósito no se cuelga: el fallo llega como aviso (`PrepareError`).
- **Dos páginas (R.3e):** botón de las dos hojas junto al tamaño (abajo a la
  derecha), Menú → Ver → «Dos páginas» y «Portada aparte» (la primera sola, como
  en Acrobat y Edge; las pares a la izquierda). Se recuerda para los documentos
  que se abren después. «Página a página» es «Ver página entera»: Av Pág, Re Pág
  y espacio pasan una página (o una pareja) entera, como la vista «Una página» de
  Acrobat, sin un modo aparte que esconda el desplazamiento continuo.
- **Imprimir (R.3f):** «Cuáles» (todas, impares o pares, por el número de
  página, como Acrobat), «En orden inverso» (se recuerda) y «Páginas por hoja»
  (1, 2, 4, 6, 9, 16 o Folleto; no se recuerda, para no llevarse una sorpresa la
  vez siguiente). El folleto se completa con páginas en blanco hasta múltiplo de
  4, va por las dos caras volteando por el lado corto, y en él «Cuáles» elige
  caras de delante o de detrás, para hacerlo a mano en impresoras sin dos caras.
  Las páginas se piden en el orden de las hojas, para no guardar en memoria más
  que las de una cara.
- **Recortar (R.3g):** cambia la /CropBox de cada página, como Acrobat: lo
  recortado se esconde en todos los lectores pero sigue en el archivo (para
  borrar datos, «Tapar datos»). El programa de ayuda calcula las cajas
  (mensaje `crop_boxes`) y la orden `CropPages` guarda las de antes y después,
  así Deshacer y el diario dejan exactamente lo que había. «Márgenes blancos»
  mira la página a 36 ppp y deja 8 puntos alrededor de lo impreso.
- **Barras más cortas (R.3h):** Anotar pasa de 23 botones a 16 y Organizar de 19 a
  15; las cuatro barras caben en 1280 de ancho (una pantalla de 1920 al 150 %).
  Lo menos usado va en el menú de un botón, como en Word: «Anotaciones ▾»
  (ocultar anotaciones, exportar resumen), «Más» de Anotar (reconocer texto, ver
  al lado, enlazar, carpeta de documentos, margen y hoja), «Convertir» (de foto
  a PDF, escanear, exportar) y «Más» de Organizar (adjuntos, comprimir,
  contraseña). Nombres cortos en el botón («Texto», «Repaso», «Ordenar»,
  «Recortar», «Eliminar», «Insertar», «Números»); el nombre completo sigue en el
  menú, en Ctrl+K y en la ayuda, que dice en qué botón está. `features.py`:
  `SHORT_NAMES`, `GROUPS`, `IN_MENU`; una prueba comprueba el ancho.
- **Edición de páginas (R.3i–R.3n):** Julen preguntó (30/11) si estaba todo lo
  de editar páginas; comparado con Acrobat y PDF24 faltaban E1–E6 y eligió las
  seis, una tarea y un pull request cada una. «Sustituir páginas» es la orden
  `ReplacePages` (quitar y poner como una sola, con Deshacer); no deja sustituir
  todas las páginas, porque un documento nunca se queda sin ninguna. Está en la
  flecha de «Insertar». «Intercalar caras escaneadas» (flecha de «Ordenar») es
  la orden `ReorderPages` con el orden entero de las páginas; también da la
  vuelta al orden. «Quitar páginas en blanco» (flecha de «Eliminar») mira cada
  página a 30 ppp en el programa de ayuda (`core/blank_pages.py`): en blanco si
  no tiene texto, campos ni notas y casi todo es papel (polvo y grano admitidos,
  0,2 %); pregunta antes con la lista y las quita con `DeletePages`.
  «Duplicar», «Copiar» y «Pegar páginas» (flecha de «Ordenar» y clic derecho
  en las miniaturas; Ctrl+C y Ctrl+V allí): la copia la hace el ayudante del
  documento como está ahora, con sus notas (`page_orders.kept_pages`), y se
  pega como `InsertPages` en cualquier pestaña. Arrastrar miniaturas de una
  pestaña a otra no se hace: solo se ve una pestaña a la vez, y copiar y pegar
  cubre lo mismo.
  «Editar imágenes» (flecha de «Corregir», `core/page_images.py`): cambia la
  propia orden `/Nombre Do` de la página, en su sitio entre las demás (lo que
  había encima sigue encima): mover o agrandar la envuelve en `q … cm … Q`,
  quitarla la borra y sustituirla dibuja otra imagen derecha y sin deformar en
  el mismo recuadro. Solo las imágenes que dibuja la página por sí misma; las
  que van dentro de un dibujo (XObject de formulario) o escritas dentro del
  contenido (`BI`…`EI`) no se ofrecen. Deshacer pone el /Contents de antes.
  «Cambiar el tamaño de las páginas» (flecha de «Recortar»,
  `core/page_size.py`): cada página pasa a A4, A3, A5, Carta o Legal; lo
  dibujado se envuelve en un cambio de escala (`cm` y un recorte a lo que se
  veía), sin deformar y centrado; las notas, enlaces y campos se mueven con
  ello. Una página apaisada sigue apaisada. El ayudante prepara la orden con lo
  que había (claves en bruto), así Deshacer lo deja igual.
- **Archivos que no son PDF:** MuPDF mira lo que lleva el archivo y abre una
  imagen o una página web aunque se le pida un PDF (`doc.is_pdf` falso).
  Pedirle a ese documento piezas de PDF (`page_xref`) cierra el programa. Por
  eso `PdfDocument`, `read_document_info`, el ayudante y `combine._open` dicen
  `NotPdfError`/«no es un PDF» antes de nada. Lo que se lee al abrir
  (`has_marks`, `xfa_kind`, `document_files`) nunca debe impedir abrir.
- **Árboles del PDF** (adjuntos, campos, índice): se recorren recordando lo ya
  visto; un tope de profundidad no basta (una rama que se señala dos veces a sí
  misma son 2³² ramas).
- **R.3a pestañas:** `MainWindow.tab_menu` (clic derecho en cualquier pestaña,
  también si solo hay una), `close_documents` (pregunta una sola vez por las que
  tienen cambios) y `reopen_closed_tab` (Ctrl+Mayús+T, las 20 últimas de la
  sesión; vuelve en su página porque al cerrar se recuerda el sitio).
- **R.3b propiedades:** `core/properties.py` (`read_properties`, orden
  `SetInfo`), ventana `ui/properties_dialog.py`, Archivo → «Propiedades del
  documento» (sin atajo: Ctrl+D es Duplicar anotación). Se piden al ayudante
  (mensaje `properties`), así salen con lo no guardado. Cambiar la descripción
  escribe `/Info` y, si el PDF tiene XMP, sus `dc:title`, `dc:creator`,
  `dc:description` y `pdf:Keywords` (Acrobat lee primero el XMP; el resto del
  XMP, como la marca PDF/A, no se toca). Avisa al guardar un PDF firmado.
- **R.3c números del libro:** `document.page_labels` (las reglas `/PageLabels`
  del PDF, construidas aquí sin cargar cada página). El cuadro de página enseña
  «[vii] (7 de 39)»; lo escrito busca primero un número del libro (como
  Acrobat) y si no, la hoja. Tras mover, quitar o añadir páginas se dejan de
  usar (ya no cuadran).
- **R.3d capturar zona:** herramienta `SNAPSHOT_TOOL` del visor (recuadro a
  rayas). Copia al portapapeles el trozo de la página ya dibujada
  (`PdfView.area_picture`), como se ve y al tamaño de la pantalla, como la
  instantánea de Acrobat. Botón «Capturar zona» en Leer, junto a «Copiar».
- **Copia sin anotaciones (R.3o):** `core/clean_copy.py`, ventana
  `ui/clean_dialog.py`; en «Anotaciones ▾» (junto a ocultar y resumen), en
  Archivo → «Guardar una copia sin anotaciones…» y en Ctrl+K. Como «Borrar
  todos los comentarios» + «Guardar como» de Acrobat o «Quitar todos los
  comentarios» de Foxit, en un paso y sobre una copia. Siempre quita lo propio
  (anotaciones `lectorpdf-…`, enlaces a otros documentos, «Mis marcadores»);
  con casillas, lo que traía el PDF de otros programas (apagada), las firmas a
  mano y sellos con imagen (apagada) y los márgenes y hojas añadidos
  (encendida). Nunca toca campos, firmas con certificado, el índice ni los
  enlaces del documento, ni el texto reconocido. La copia se escribe entera
  (`garbage=3`), así lo quitado no queda dentro como versión vieja; un PDF
  protegido sigue protegido. Para poder quitar márgenes, `AddMargin` apunta
  ahora en la página cuánto añadió (`/LectorPDFMarginRoom`); los márgenes de
  antes no lo tienen y la copia los deja, avisando de cuántas páginas.
  Va por `file_work` (proceso aparte, como «Preparar para enviar»); con
  cambios sin guardar, pide guardar primero. Se recuerda lo elegido
  (`copia_sin_anotaciones`).
- **Corrector ortográfico (R.3q):** `core/windows_spelling.py` habla con el
  corrector de Windows (ISpellCheckerFactory/ISpellChecker por COM con ctypes,
  como `windows_store.py`); `core/spelling.py` busca las palabras, elige el
  idioma (con «Español o inglés», el que acepta más palabras del texto; si
  empatan, español) y guarda las palabras propias en `diccionario.txt` de la
  carpeta de datos, **nunca en Windows**: la portátil no deja rastro y las
  palabras que se añadieron en Word o Edge valen igual porque Windows ya las
  tiene. `ui/spelling.py` (`attach`) pone las líneas: `QSyntaxHighlighter` en
  los cuadros de varias líneas y dibujadas encima en los de una (`QLineEdit`).
  La palabra que se está escribiendo no se marca hasta salir de ella, como en
  Word. No se miran siglas en mayúsculas, palabras con mayúsculas dentro
  (iPhone), ni lo que lleva números, arrobas o direcciones web. Si Windows no
  tiene el idioma, Ajustes dice dónde añadirlo. En Mac (Fase 7) toca hacer la
  pieza con el corrector del sistema (NSSpellChecker).
- **Tus textos como parte del documento (R.3r):** las marcas van **dentro del
  cuadro de texto** (`AddTextBox.marks`, lista de `BoxMark` con las letras de
  su texto, guardada en `/LectorPDFMarks`) y se dibujan en su aspecto debajo
  de las letras (el resaltado con «multiplicar», como un rotulador). Así se
  mueven, cambian de tamaño y de ancho con el texto, y Adobe y Edge las ven.
  Si alguien edita el texto **en Adobe**, Adobe rehace el aspecto y las
  marcas se pierden (el texto no). `notes.wrap_spans` sabe dónde empieza cada
  línea en el texto; `notes.line_places` lee del aspecto dónde la escribió el
  motor. `read_page_text` quita las letras que el motor lee de nuestros
  cuadros y las pone al final con su sitio en el texto (`PageText.own`,
  `page_end`, `own_place`): el buscador y la selección los ven como texto, sin
  duplicados, y «Comparar» y el salto de página de las frases no los mezclan
  (`own=False`, `page_line_spans`). Con el rotulador, el subrayado o el
  tachado en la mano, un clic en un texto propio ya no lo coge para moverlo:
  se seleccionan sus palabras (`notes.box_marks_for_selection`, junto con
  `markup_for_selection` en una sola orden). En la barra del texto, «ab», «S»
  y «T» marcan o quitan lo seleccionado (o la palabra del cursor) con el color
  de cada herramienta. Escribir en el panel (páginas giradas) mueve las
  marcas con sus letras (`marks_after_edit`). Estas órdenes llevan
  `own_text_change`: se vuelven a leer las letras de la página sin repetir el
  aviso de escaneado.
- **Marcas viejas sobre los textos propios (R.3s):** antes de R.3r el
  rotulador ponía sobre un texto propio una marca de la página, que se quedaba
  atrás al moverlo. Al mover, cambiar o borrar un texto propio
  (`PdfView._with_box_marks`), las marcas de la página hechas por el programa
  que caen enteras sobre él pasan dentro (`notes.adopt_page_marks`, con las
  letras situadas por `notes.box_letter_places` a partir de la orden, sin leer
  la página) y se quitan de la página, todo en una orden (`Together`): un
  Ctrl+Z lo deja como estaba. Una marca que también cubre letras de la página
  se queda donde está. Nada cambia en el PDF hasta que se toca el texto.
- **Marca de internet** (`attachments.mark_as_from_outside`): todo adjunto que
  sale del PDF lleva `:Zone.Identifier` con `ZoneId=3`, como en Outlook.

Notas de R.5 «Preparar la publicación» (15/12/2026):
- **La foto del enlace salía cortada en WhatsApp** (30/12/2026). Causa: se compartía `/releases/latest`, y a los
  enlaces de una versión GitHub les dibuja una foto suya, ancha y con letra pequeña, que WhatsApp recorta en cuadrado.
  Arreglo: foto propia (`docs/capturas/compartir.jpg`), compartir la dirección del repositorio y las descargas
  arriba del README. Cómo se pone y se cambia: `docs/publicacion.md`, «El enlace que se comparte».
- **Página de GitHub:** el README lleva una captura arriba, una sección
  «Capturas», «Apoyar el proyecto» y un resumen «In English» (para winget,
  AlternativeTo y quien llegue en inglés). Las capturas (`docs/capturas/`) se
  hicieron con documentos de ejemplo inventados, nunca con documentos de nadie.
  Para rehacerlas en otra versión: el programa en modo `offscreen` a 1280×800,
  con los mismos dos documentos de ejemplo (unas normas de biblioteca con
  subrayados y una solicitud rellenada y firmada).
- **Donaciones, sin ánimo de lucro:** el botón «Apoyar el proyecto» de «Acerca
  de» abre la sección `#apoyar-el-proyecto` del README (`about.SUPPORT_URL`; una
  prueba comprueba que existe), así que las formas de donar cambian sin sacar
  versión. GitHub Sponsors (`Lehendakari02`) y Ko-fi (`papiropdf`), también en
  `.github/FUNDING.yml` (botón «Sponsor» de GitHub). Donar no da nada a cambio:
  el programa es igual para todos.
- **«Apoyar» siempre a la vista (Julen, 16/12/2026):** en «Acerca de» no lo
  encontraba nadie, así que hay un botón pequeño «♡ Apoyar» en la esquina de abajo
  a la derecha, visible por defecto; se quita en Ajustes → General → «Apoyar el
  proyecto» (sigue en Menú → Ayuda, en Ctrl+K con «donar» y en la ayuda F1).
- **winget:** identificador `PapiroPDF.PapiroPDF`, instalador Inno Setup por
  usuario (`ProductCode` = AppId de `instalador.iss` + `_is1`; una prueba lo
  vigila). `.github/workflows/winget.yml` («Subir a winget») corre solo tras
  «Crear programa» de cada Release, o a mano: la primera vez manda los
  manifiestos de `packaging/winget.py` (`wingetcreate submit`); después,
  `wingetcreate update`. Necesita el secreto `WINGET_TOKEN` (token clásico de
  Julen con `public_repo`); sin él no hace nada y acaba en verde.
- **AlternativeTo y Uptodown:** fichas que crea Julen con su cuenta, con textos
  e imágenes preparados por Claude (fuera del repositorio). Uptodown recibe el
  `.exe` subido a mano; sus editores pueden subir las versiones nuevas.
- **Versión final 1.4.0 (25/12/2026):** la 1.3.2 no se publica aparte (decisión de Julen):
  todo va junto en la 1.4.0, con «Editar texto», H.1 a H.15 y los arreglos de la P.2. Sus
  novedades, [`docs/novedades-1.4.0.md`](docs/novedades-1.4.0.md), empiezan por el aviso de
  «Tapar datos», que no se quita: quien tapó datos con la 1.3.1 o anteriores en páginas
  numeradas tiene que volver a taparlos. Orden: Release `v1.4.0` (la crea Julen) → winget,
  AlternativeTo y Uptodown. Capturas rehechas con esta versión, a doble tamaño, y una nueva
  de «Editar texto».
- **Encontrar las funciones con el ratón (26/12/2026):** Julen no encontraba cómo ver dos PDF
  a la vez → «Ver al lado» solo estaba en Anotar → «Más» → ahora se llama «Ver dos
  documentos» y está en Leer («Ver dos»), en Menú → Ver y en Anotar → «Más». Una prueba
  (`test_every_function_is_found_without_the_finder`) falla si una función nueva se queda
  sin botón ni menú. «Extraer páginas» tampoco lo tenía: está en Organizar, con las de
  copiar y pegar páginas. Consejos nuevos para lo añadido en la 1.4.0.
- **Página de GitHub y novedades con todo lo de la 1.4.0 (27/12/2026):** las novedades recogen
  V.1 a V.17 y la auditoría V.18; las siete capturas son de la interfaz nueva, con dos más
  («Medir planos» y «Buscar y tapar datos»). Al hacerlas se vio que los cuatro modos quedaban
  un poco más altos que el resto de la fila de arriba → la pestaña era más baja que su barra →
  mide lo mismo (`theme`, `modeTabs`). Queda la ronda en el ordenador de Julen y la Release.
- **«Dos páginas» no se podía quitar (28/12/2026, visto por Julen):** el botón de abajo
  desaparecía al encenderlo → los iconos encendidos se pintaban con el color que va sobre un
  fondo de color fuerte, y ese botón no lo tiene → ahora se pintan con el color principal y el
  botón encendido tiene fondo; solo los cuatro modos piden el otro color. Pasaba igual en otros
  menús con marca. Al revisarlos todos salió otro: los dibujos de «Medir» se quedaban oscuros
  si se cambiaba al tema oscuro con el panel hecho → eran una foto fija → se pintan cada vez
  (`shape_icons`). Lo vigila `test_a_button_that_is_on_can_still_be_seen`, en los dos temas.
- **Ronda en el ordenador de Julen con la 1.4.0 (28/12/2026).** Probado con el ratón todo lo
  nuevo y un trabajo de verdad mezclando herramientas, con Word, Excel y PowerPoint de
  verdad. Lo que falló, por qué y cómo se arregló:
  - *Editar texto* no podía con currículos y páginas de algunos programas → la página entera
    iba dentro de una pieza (Form XObject) → se pasa a la página, y solo si se ve igual
    (`page_forms.unfold`). El segundo número de una lista no se veía → se escribía con la
    letra del documento, que ya no tenía ese dibujo aunque lo nombrara → se mira si dibuja
    algo (`_PageFonts._blank`). «x²» sin seleccionar cambiaba lo ya escrito → vale para lo
    que se escribe después. Un punto nuevo quedaba más separado → usa la distancia de los demás.
  - *Pasar a Word*: un párrafo con varios subrayados salía como imagen → contaban como un
    dibujo → solo cuentan los de la página (`page_dress.drawings_of`). Letras sueltas
    pequeñas en escaneados → el tesseract las daba por superíndices → se comparan con las de
    su línea. «Artículo 1», «Artículo 6» desaparecían → parecían un encabezado numerado →
    el número tiene que subir con la página. «____» se volvía una línea de puntos → se deja.
  - *Goma* dejaba trazos al ir deprisa → solo miraba los puntos que da el ratón → recorre el
    camino. *Buscar* reaparecía y movía la página al cambiar las hojas → no recordaba que se
    había cerrado → `SearchPanel.pages_changed`. *Dos páginas* no hacía nada con dos hojas →
    la portada iba sola → con dos van juntas.
  - *Aspecto*: opciones redondas casi invisibles en oscuro, números pegados al borde
    (`number_box`), nombres y casillas a distinta altura (`form_layout`), la ventana de
    imprimir apretada con «Póster», botones que se quedaban encendidos tras su menú y el
    aviso largo cortado cuando crecía lo de al lado. Tras Escape, el cuadro de texto queda
    elegido (Ctrl+C, flechas, Supr), y tras una ventana las teclas vuelven a la página.
  - *Repaso de los arreglos en su ordenador con el programa de la PR 251*: todos bien. Salieron
    tres detalles más. «Pasar a Word» y «Pasar tablas a Excel» empezaban con «La página que
    estás leyendo» y salía una sola página → solo PowerPoint e imágenes elegían todas → ahora
    los cuatro (`choose_all_pages`). Tras pulsar una herramienta o abrir su menú, AvPág y
    las flechas no movían la página → la fila de herramientas se quedaba con las teclas → las
    devuelve a la página (`ToolStrip.keys_left`).
    «Página 2 no tienen texto» → frase aparte para una sola página.
  - *Firmar con certificado* daba «No se ha podido firmar» («'NullObject' object has no
    attribute 'append'») en un PDF guardado tras deshacer un cambio → deshacer deja
    «/Annots null» en la página, que en un PDF es lo mismo que no tenerlo, y la librería de
    firma escribía dentro → se quita antes de firmar (`signing._without_nulls`), también en
    los PDF de otros programas. Lo encontró Julen con «Firmar y cerrar».
  - Imprimir dos por hoja y en póster: Julen no tiene impresora; mandarlo no da error.
  - *«Firmar y cerrar» con su certificado (FNMT)*: hecho por Julen el 28/12/2026 con el
    programa de la PR 252, bien.
  - *Búsqueda a fondo de más fallos como el de la firma* (todas las pruebas con PDF llenos de
    «null», y firmar tras cada orden y cada deshacer de las pruebas). Salieron dos:
    - Un PDF de otro programa con «null» en el documento (p. ej. «/Metadata null») no se podía
      firmar → solo se quitaban tres de ellos, y después del ensayo → se quitan todos los del
      documento, el formulario y la página, también en el ensayo.
    - En un PDF ya firmado, si un guardado fallaba (disco lleno, archivo ocupado), el
      siguiente perdía lo hecho antes del fallo → el motor da por guardado lo que ha escrito
      aunque el archivo no llegue a su sitio → se sigue desde la copia escrita
      (`saving.written_again_from`).
- **Release v1.4.0 publicada por Julen el 29/12/2026.** Al publicarla arrancó también
  «Modelos de traducción» y dejó la lista de huellas (`SHA256SUMS.txt`) de los modelos con uno
  solo → GitHub no mira los `paths` cuando se sube una etiqueta, y con torch 2.16 (sin versión
  fija) ya no se convertían → ahora no arranca con etiquetas, las versiones son fijas y la lista
  sale de lo que hay publicado. «Traducir» no se vio afectado: usa las huellas de su código.
- **Versión 1.4.1 (30/12/2026, pedida por Julen):** solo cambia el archivo de Mac, uno para
  todos (tarea 7.3d); novedades en [`docs/novedades-1.4.1.md`](docs/novedades-1.4.1.md).
  winget: el robot no manda la 1.4.1 mientras la petición de la 1.4.0 espere; cuando la
  acepten, lanzar «Subir a winget» a mano.
  - Al publicarla, el botón de Windows de la web dejó de descargar unos minutos → GitHub dio
    un error suyo al bajar los modelos de traducción de una prueba, y la versión ya era «la
    última» sin tener sus archivos → esa descarga se reintenta, y las versiones se publican
    como *pre-release* hasta que están todos los archivos (trabajo «Poner la versión como la
    última»; [`docs/publicacion.md`](docs/publicacion.md)).
- **Aviso de virus al descargar (28/12/2026, visto por Julen):** Firefox decía que el
  programa de prueba de la PR 249 «contiene un virus» → no era Papiro: Firefox pregunta a
  Google, y Google tenía marcado el almacén de GitHub Actions del que salía
  (`productionresultssa15.blob.core.windows.net`, compartido con otros proyectos). Con un
  Firefox de verdad, un zip solo con capturas del mismo almacén también salía como virus,
  y el mismo programa desde otra dirección, los de otros almacenes y la Release 1.3.1, no.
  El antivirus de Windows no encuentra nada → si pasa con un programa de prueba, se vuelve
  a crear (suele tocar otro almacén). Para lo que se publica, `comprobar-descarga.yml`
  baja con Firefox los archivos de Windows de cada Release: **si sale en rojo, no se
  comparte el enlace** hasta mirarlo y pedir a Google que lo revise. La alerta azul de
  Windows («Windows protegió su PC») es otra cosa: falta la firma de código.
- Cuando winget acepte el paquete, añadir al README `winget install PapiroPDF.PapiroPDF`
  y, cuando salgan, los enlaces de AlternativeTo y Uptodown.
- **El anuncio espera al móvil (Julen, 29/12/2026):** Papiro no se da a conocer hasta que la
  versión móvil esté completa, para presentar juntos Windows, Mac, Linux y móvil. Mientras,
  las fichas se van mandando, porque su revisión tarda. Antes de anunciarlo, de una vez:
  - README y descripción del repositorio: añadir el móvil y sus descargas.
  - AlternativeTo: añadir Android a la ficha. Uptodown: ficha nueva para Android.
  - Ko-fi y GitHub Sponsors: el texto que dice «Windows, Mac y Linux».
  - **Sin Google Play ni App Store (Julen, 29/12/2026):** no paga cuotas. En Android, un APK
    que se descarga de GitHub. En iPhone no hay nada parecido a un APK gratis para todo el
    mundo y una página web instalable se queda corta: descartado de momento.
  - **Ojo con el APK en 2027:** Google va a pedir que quien publica una app se identifique,
    también fuera de su tienda (empieza en enero de 2027 y se extiende por países; España sin
    fecha). Sin eso, para instalarla habrá que activar un modo avanzado y esperar un día. La
    cuenta gratis solo llega a 50 móviles; la completa cuesta 25 $ y pide el DNI. Lo decide
    Julen al publicar el APK: <https://developer.android.com/developer-verification>.
  - winget: nada, es solo para Windows y cada Release se manda sola.
- **Qué se espera de cada sitio, qué hacer cuando respondan y los textos de las fichas:**
  [`docs/publicacion.md`](docs/publicacion.md).
- **El primer envío a winget falló (29/12/2026):** «The format of value is invalid» → el
  secreto `WINGET_TOKEN` llevaba una nota pegada además de la llave → tiene que tener solo el
  código, en una línea. La primera vez, además, Microsoft pide aceptar su acuerdo (*CLA*) con
  un comentario en la petición: lo hace Julen.
- **Microsoft pidió cambiar los archivos de winget (01/01/2027):** el moderador no aceptó el
  esquema 1.10.0 → era el que escribía `packaging/winget.py` y el mínimo ya es el 1.12 → ahora
  es el 1.28.0, también en la petición ya enviada. Las versiones siguientes las hace
  `wingetcreate update` en vez de este archivo.

## Fase 7 – Versión para Mac (y Linux)
Decidido con Julen el 29/11/2026. **Orden:**
1. Terminar lo de «Adaptar el lector al trabajo de oficina» (hilo propio).
2. Una versión de Windows completa y pulida (pruebas pendientes de Windows y los
   arreglos que salgan).
3. Esta fase: Mac y Linux.
4. Después, Android e iPhone, como proyecto propio (ver «Ideas para más adelante»).

Empezada el 07/12/2026 a petición de Julen, en paralelo: otra cuenta termina
Windows (R.14–R.16, la Release final y R.5) y esta fase no toca esas tareas. Los
cambios en código compartido (`core/`, `app/ui/`) se hacen pequeños y se avisan
en su pull request para que no choquen con los arreglos de Windows.

Por qué sale razonable: PySide6 (Qt) y PyMuPDF funcionan igual en Mac y Linux, y
la lógica PDF (`core/`) no depende de Windows. Lo que hay que adaptar son las
piezas que hablan con el sistema: el almacén de certificados, las fuentes del
sistema, el instalador, la actualización con un clic, abrir con doble clic y
«una sola ventana». Hoy esas piezas están en `core/windows_store.py`,
`core/file_association.py`, `core/single_instance.py`, `core/updates.py`,
`core/restart.py`, `core/paths.py`, `core/saving.py`, `core/text_edit.py`
(fuentes de Windows) y `core/windows_spelling.py` (corrector ortográfico).

| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| 7.1 | Pruebas automáticas también en Mac y Linux (GitHub Actions) | Las pruebas de `core/` pasan en los tres sistemas en cada pull request; lo que es solo de Windows se salta con su motivo | ✅ (PR 176, 07/12/2026: unas 3.015 pruebas en Windows, macOS 15 con chip de Apple y Ubuntu 24.04; arreglados una sola ventana en Mac, la salida de los ayudantes y buscar ⌘S en Teclado) |
| 7.2 | Separar lo de Windows: cada pieza del sistema (carpeta de datos, fuentes, sustituir el archivo al guardar, una sola ventana, reiniciar) con su versión para Mac y Linux | El programa abre, lee, anota y guarda en Mac y Linux con las mismas pruebas que en Windows | ✅ (PR 177, 07/12/2026) Carpeta de datos de Mac; al guardar, el PDF conserva sus permisos y, en Mac, sus etiquetas de Finder; en Mac lo escrito se lleva de verdad al disco (`core/disk.py`, F_FULLFSYNC); fuentes de la carpeta del usuario del Mac |
| 7.3 | Programa de Mac: `.app` en un `.dmg` (chip de Apple; Intel en 7.3c), con icono, menú de Mac (Cmd en lugar de Ctrl) y abrir PDFs con doble clic / «Abrir con» | Descargo el `.dmg`, arrastro el programa a Aplicaciones, lo abro y abre un PDF con doble clic | 🔶 Hecho y publicado en la 1.3.0 (14/12/2026); falta solo probarlo en un Mac de verdad. GitHub crea el `.dmg` en cada pull request (`packaging/build.py` en Mac y `packaging/dmg.py`), firmado «ad hoc» sin cuenta de Apple, con icono de Mac, PDF en «Abrir con», Ajustes y Salir en el menú del programa (Cmd+, y Cmd+Q) y los PDF de Finder llegan a la ventana (`main._FilesFromTheSystem`); falta que lo prueben en un Mac |
| 7.3b | Lo que en Windows usa piezas de Windows, en Mac: corrector ortográfico (el del Mac), «Enviar por correo» (Mail y otros), abrir Word, Excel y PowerPoint (LibreOffice si está, si no los lectores propios; ver notas) | En un Mac, «artculo» sale en rojo, «Enviar por correo» abre un correo con el PDF y un .docx se abre | ✅ Corrector del Mac (`core/mac_spelling.py`, NSSpellChecker sin dependencias); correo con Mail u Outlook del Mac (el que abre los enlaces de correo; otros y correo web, por el navegador); Word y demás con LibreOffice (también en la carpeta Aplicaciones del usuario) o los lectores propios; «Escanear» explica en Mac cómo hacerlo con «Captura de Imagen» hasta la 7.8; teclas al estilo del Mac (⌘S en los textos, ⌃Tab entre pestañas, ⇧⌘F pantalla completa (⌃⌘F y el botón verde son la del Mac, con todo), ⌘? ayuda; `i18n.mac_keys`, `shortcuts.MAC_DEFAULTS`). Probado en el Mac de GitHub (corrector, correo y el programa instalado, PR 180) |
| 7.3c | Mac con Intel: GitHub compila las piezas que no vienen hechas para Intel (PyMuPDF, sentencepiece) y crea un `.dmg` también para Intel | En un Mac con Intel, el `.dmg` de Intel abre, anota y guarda | ✅ Trabajo «Crear programa para Mac con Intel» en el Mac con Intel de GitHub (`macos-15-intel`): `packaging/intel_pieces.py` compila PyMuPDF, sentencepiece, cryptography y PyInstaller y los guarda hasta que cambie una versión; sin las herramientas de maquetación de PyMuPDF (no existen para Intel y el programa no las usa). La actualización busca `-mac-intel.dmg` en un Mac con Intel (`updates.installer_suffix`). Aviso: GitHub deja de tener Macs con Intel en 2027 y Apple deja de sacar macOS para Intel tras macOS 26; cuando pase, esta versión se congela. Probado en el Mac con Intel de GitHub: instala, abre, sale y vuelve sin errores (programa de 228 MB, abre en unos 4 s; la primera compilación de las piezas tarda unos 25 min, luego se reutilizan; PR 181) |
| 7.3d | Un solo `.dmg` para todos los Mac, con chip de Apple y con Intel (Julen, 30/12/2026: la gente pone un solo archivo siempre; no importa que ocupe casi el doble) | El mismo `.dmg` se instala, abre, firma y se actualiza en los dos Mac de GitHub | ✅ (PR 258, versión 1.4.1; `.dmg` de 130 MB, 394 MB instalado, abre en 2-4 s con chip de Apple y 4-6 s con Intel) Los dos Mac de GitHub crean cada uno su mitad, `packaging/universal_mac.py` las junta con `lipo` (la herramienta de Apple) y el programa junto pasa todas las pruebas en los dos. Lo que no es código de máquina va una vez: si las dos mitades no llevan el mismo Python, se para. Por eso PyMuPDF para Intel se compila con el mismo SWIG (4.3.1) que usan sus autores. El programa busca siempre `-mac.dmg`; la versión publicada lleva también el mismo archivo con los nombres de Intel, que es lo que buscan las versiones hasta la 1.4.0. `README.md` y la web tienen un solo enlace de Mac desde la 1.4.1. Cuando GitHub deje de tener Mac con Intel (2027), se publica solo la mitad de Apple |
| 7.4 | Firma con certificado en Mac: certificado del Llavero (*Keychain*) de macOS, archivo `.p12` y DNIe o tarjeta (PKCS#11 con OpenSC) | Firmo con el certificado FNMT del Llavero y la firma vale en VALIDe y en Adobe | 🔶 Hecho y publicado en la 1.3.0; falta solo una firma real (DNIe o certificado FNMT en un Mac, VALIDe). Llavero: `core/mac_keychain.py` (funciones de Security del Mac, sin dependencias) lista los certificados con clave (también los de tarjetas cuyo controlador tiene el Mac) y firma; `windows_store` lo usa en Mac, así el resto del programa firma igual. El Mac pide permiso (o el PIN) con su propia ventana; «Permitir siempre» evita la pregunta. `.p12` ya funcionaba. Probado en el Mac de GitHub con un llavero y un certificado de prueba (RSA y EC, firma válida con pyHanko). DNIe (09/12/2026): no hace falta dependencia nueva; OpenSC trae para el Mac su pieza CryptoTokenKit y el DNIe sale entre las identidades de tarjetas que ya se leen (la ayuda dice que se instale OpenSC). Falta comprobar una firma real (DNIe en un Mac, VALIDe) |
| 7.5 | Actualización con un clic en Mac (instalado en Aplicaciones) | Con una versión vieja, «Actualizar ahora» descarga, comprueba, sustituye el programa y vuelve con las mismas pestañas | ✅ Hecho en el programa: descarga el `.dmg` de su tipo de Mac (`-mac.dmg` o `-mac-intel.dmg`), comprueba la huella publicada, saca el programa del `.dmg`, comprueba su firma (que no falte ni cambie un archivo), lo pone en el sitio del viejo (que queda aparte para volver atrás si algo falla) y lo abre como desde el Finder (`updates.apply_mac_update`). No se ofrece si el programa se abrió desde el `.dmg`, desde la copia escondida que hace el Mac de un programa sin mover a Aplicaciones, o desde una carpeta que la persona no puede cambiar: entonces abre la página de la versión. El trabajo de Mac lo prueba con el programa de verdad (`packaging/check_mac_update.py`). Los Releases llevan los `.dmg` desde la 7.7 |
| 7.6 | Linux: AppImage (un archivo que funciona sin instalar en casi cualquier Linux), firma con `.p12` y DNIe (PKCS#11), actualización con un clic | Abro el AppImage en Ubuntu, leo, anoto, guardo y firmo con `.p12` | 🔶 Hecho y publicado en la 1.3.0; falta solo probar un DNIe en un Ubuntu de verdad. Hecho: el AppImage (`packaging/appimage.py`; el programa de `build.py` con su arranque, su icono y su ficha de escritorio, empaquetado con las herramientas del proyecto AppImage, comprobadas por su huella), creado en Ubuntu 22.04 para que funcione en Linux de 2022 en adelante; prueba en el Linux de GitHub como en el Mac (`packaging/check_linux_app.py`: abrir, segunda copia, cerrar y volver a abrir con las pestañas, sin errores, actualizar y capturas); «Actualizar ahora» (el AppImage nuevo ocupa el sitio del viejo, que queda aparte; `updates.apply_appimage_update`); los textos que nombraban Windows dicen lo de Linux. Cada versión publicada lleva `Papiro-PDF-<versión>-linux.AppImage` y `Papiro-PDF-Linux.AppImage` (enlace fijo). También: corrector de ortografía con los diccionarios del sistema (Enchant y Hunspell, los de LibreOffice; `core/linux_spelling.py`, sin dependencias), «Usar Papiro PDF para abrir los PDF» en Ajustes (menú de aplicaciones y «Abrir con», `core/linux_desktop.py`; se corrige solo si el AppImage se mueve), «Enviar por correo» con Thunderbird, Evolution o KMail (`xdg-email`) y los programas que abre (navegador, correo, LibreOffice) usan sus propias bibliotecas (`restart.give_back_system_libraries`). Office: LibreOffice ya funcionaba. DNIe y otras tarjetas (09/12/2026, dependencia `python-pkcs11` aprobada por Julen el 08/12/2026, solo en Linux): se leen con OpenSC (`core/linux_card.py`, mismas funciones que el Llavero del Mac); el PIN lo pide el programa una vez por firma o por lote, solo va a la tarjeta y no se guarda; sin OpenSC, la ventana dice que se instale. Probado con una tarjeta de prueba (SoftHSM) en las pruebas y en el programa de Linux de GitHub. Falta comprobarlo en un Ubuntu de verdad con un DNIe |
| 7.8 | Escáner en Mac (*ImageCaptureCore*, la pieza de Apple para escáneres). Va al final: solo se puede usar desde el lenguaje de Apple, no desde Python sin una dependencia nueva o mucho código delicado; hasta entonces el botón no sale en Mac y la ayuda explica cómo escanear con «Captura de Imagen» o la cámara del iPhone y abrir el PDF | En un Mac con un escáner, «Escanear» crea el PDF como en Windows | 🔶 Hecho y publicado en la 1.3.0; falta solo probarlo con un escáner de verdad (Mac y Linux). **Linux hecho**: la misma ventana que en Windows, con SANE, la pieza de Linux para escáneres (`core/sane.py`, por ctypes, sin dependencias; cristal, alimentador y doble cara, en gris o color; si falta, dice que se instale «libsane1»). Probado con el escáner de prueba de SANE en las pruebas y en el AppImage de GitHub (escanea una hoja, crea el PDF y lo abre, con capturas). De paso: la primera vez, el PDF escaneado se proponía en la carpeta desde la que se abrió el programa; ahora en Documentos (o la carpeta personal). **Mac** (09/12/2026): la misma ventana con ImageCaptureCore, la pieza de «Captura de Imagen» (`core/mac_scanner.py`, por ctypes, sin dependencias; cristal, alimentador y doble cara, en gris o color). GitHub no tiene escáner: se prueba que busca escáneres desde la ventana sin colgarse (también en el programa del `.dmg`) y que oye lo que el Mac le dice. Falta probarlo con un escáner de verdad |
| 7.9 | Repaso de cada pantalla en Mac y Linux (cada modo, en claro y oscuro, Ajustes, ayuda) | Las capturas del Mac y del Linux de GitHub no tienen textos cortados ni nombres de Windows | ✅ 09/12/2026. El programa se fotografía a sí mismo (`--screen-tour`, `ui/screen_tour.py`: el Mac de GitHub no deja que otro programa pulse teclas ni capture la pantalla) y las pruebas del `.dmg` y del AppImage enseñan las capturas. Arreglado de paso, también en Windows: Ajustes era más alto que la pantalla de un portátil (1268 píxeles; «Cerrar» quedaba fuera): ahora cada pestaña se desplaza y la ventana cabe; y es lo bastante ancha para ver todas las pestañas sin flechas. En Mac y Linux, el lector de pantalla se llama VoiceOver y Orca en vez de NVDA, JAWS y Narrador. En Mac, la ayuda se nombra «⌘?» en vez de F1 (F1 sigue valiendo) y la pantalla de inicio enseña las teclas a la manera del Mac (⌘K, no Ctrl+K) |
| 7.7 | Publicar: los Releases llevan también el `.dmg` y el AppImage; ayuda (F1) y `README.md` con los pasos de Mac y Linux; repasar en la ayuda lo que nombra Windows (carpeta temporal, PIN del certificado, escáner, tema e idioma «de Windows») para que en Mac diga lo suyo | En *Releases* están los archivos de los tres sistemas y la ayuda explica cómo abrirlo la primera vez en Mac | ✅ Mac hecho: cada programa de Mac, cuando pasa todas sus pruebas, pone su `.dmg` en la versión publicada (`Papiro-PDF-<versión>-mac.dmg` y `-mac-intel.dmg`, los que busca «Actualizar ahora»; GitHub da su huella) y una copia con nombre fijo para enlazar (`Instalar-Papiro-PDF-Mac.dmg` y `-Mac-Intel.dmg`). Va en el trabajo de Mac, no en «Publicar»: si el Mac tarda o falla, los archivos de Windows salen igual. `README.md` con la descarga y los pasos de «Abrir igualmente»; la ayuda y los Ajustes dicen «Mac» donde decían «Windows» (carpeta temporal, tema, idioma, letra, impresora, palabras del corrector, actualizar solo desde Aplicaciones). Linux igual (PR 185): el trabajo de Linux pone en la versión publicada `Papiro-PDF-<versión>-linux.AppImage` y `Papiro-PDF-Linux.AppImage` (nombre fijo), y `README.md` dice cómo abrirlo. Publicadas las tres a la vez en la 1.3.0 (R.17, 14/12/2026) y en la 1.3.1 (15/12/2026, con los dos `.dmg` y el AppImage) |
| 7.10 | Revisión del código de la Fase 7, como al cerrar cada fase (en un hilo aparte) | Informe con los hallazgos y sus arreglos, como en las demás fases | ✅ 15/12/2026 (PR 196): informe en [`docs/revision-codigo-fase-7.md`](docs/revision-codigo-fase-7.md). Cinco fallos arreglados: en Linux, el DNIe no firmaba con el certificado de FIRMA, el AppImage se cerraba al reiniciarse y «Enviar por correo» con Thunderbird cerrado daba un falso error; en Mac y Linux quedaban textos con «Windows»; en el Mac, cancelar el PIN del DNIe salía como error. Con esto la Fase 7 está terminada; solo quedan las pruebas con aparatos de verdad (Mac, DNIe o FNMT, escáner) de las tareas 7.3, 7.4, 7.6 y 7.8 |

Notas de la Fase 7:
- **Cuenta de desarrollador de Apple: no** (decidido por Julen el 07/12/2026,
  el programa es gratis). Lo que se valoró:
  - **Sin la cuenta (gratis):** el programa se puede instalar y usar igual. La
    primera vez, el Mac lo bloquea con un aviso («Apple no puede comprobar…»).
    Se abre una vez así: Ajustes del Sistema → Privacidad y seguridad → «Abrir
    igualmente» (*Open Anyway*), y desde entonces abre normal. Es parecido al
    aviso azul de Windows («Windows protegió su PC» → «Ejecutar de todas
    formas»), solo que con un paso más. La ayuda y la página de descarga lo
    explicarán con capturas.
  - **Con la cuenta:** el programa va firmado y «notarizado» por Apple y abre a
    la primera sin avisos. Tiene sentido si se comparte con mucha gente que no
    sepa hacer el paso de arriba.
    Para Linux no hay nada parecido: es gratis y sin avisos.
  - **Actualización sin la cuenta:** la actualización con un clic se comprueba
    igual que en Windows (que la descarga está completa y es la publicada).
    Puede que el Mac pida otra vez «Abrir igualmente» tras actualizar; se
    comprobará en la tarea 7.5 y, si pasa, se dirá en la ayuda.
- **Qué Mac (07/12/2026):** PySide6 6.12 pide macOS 14 o más nuevo, y PyMuPDF
  2.1 y sentencepiece solo traen piezas hechas para chip de Apple. Primero chip
  de Apple; Intel después (7.3c), porque el programa es para el público.
- **Word, Excel y PowerPoint en Mac (decidido el 07/12/2026):** en Windows el
  programa pide el PDF a Office porque sale idéntico. En Mac, mandar a Word
  obliga a un permiso del sistema («Papiro PDF quiere controlar Microsoft
  Word») y Word, encerrado (*sandbox*), puede pedir permiso por cada archivo.
  Por eso en Mac: LibreOffice si está (sin avisos) y, si no, los lectores
  propios. Se prueba el Word de Mac y solo se añade si sale limpio.
- **Versiones que Julen no puede probar (decidido por Julen el 08/12/2026):**
  Mac, Linux y, más adelante, el móvil se prueban solos en GitHub en cada PR,
  en una máquina real de ese sistema: instalar como lo haría cualquiera, abrir
  PDF como desde el Finder (o el explorador de archivos), cerrar, volver a
  abrir, comprobar que no hay errores y sacar capturas de pantalla, que se
  enseñan a Julen en el hilo. En Mac lo hace `packaging/check_mac_app.py`
  (artefacto «Capturas-Mac-…»). Las pruebas de personas con ese sistema son
  un extra: si encuentran algo, Julen lo pasa.
- **Pasos para quien prueba en Mac:** [`docs/probar-en-mac.md`](docs/probar-en-mac.md)
  (instalar, el aviso de la primera vez y qué probar en cada tarea).
- **Fallos resueltos en la Fase 7** (síntoma → causa → arreglo):
  - Al abrir tres PDF a la vez en Mac salían dos ventanas → la cola de copias
    que esperan era de una plaza y en Mac una cola llena rechaza al momento;
    otra copia creía que no había nadie y borraba el canal → cola de 32
    (`single_instance.WAITING_COPIES`, PR 176).
  - En Linux Python abortaba al terminar las pruebas → un hilo que lee al
    ayudante de dibujo seguía vivo y escribía mientras Python se cerraba → se
    paran todos con `atexit` (`render_service._shut_down_all`, PR 176).
  - En Mac «Ctrl+S» no encontraba Guardar en Ajustes → Teclado → el Mac
    enseña ⌘S → la búsqueda mira también «Ctrl+S» y «Cmd+S» (PR 176).
  - La prueba de la carpeta de Mac fallaba en Windows → allí la carpeta
    personal sale de `USERPROFILE`, no de `HOME` → la prueba pone las dos (PR 177).
  - La firma del `.app` fallaba («No such file or directory») → al quitar las
    carpetas que no se usan quedaban enlaces rotos → se quitan también los
    enlaces (`build.remove_unused_folders`, PR 178).
  - El programa de Mac medía 423 MB → se contaban dos veces los archivos
    enlazados → `measure.size_mb` no cuenta enlaces: 173 MB, `.dmg` de 57 MB (PR 178).
  - Al cerrar el programa a la fuerza, el ayudante de dibujo escribía un error
    largo («Broken pipe») → seguía intentando mandar páginas a un programa que
    ya no estaba → termina en silencio (`render_service._worker_main`, PR 180).
  - Un Excel pasado a PDF en Mac copiaba «-15» como «\xad15» (guion
    invisible) → la Arial del Mac usa el mismo dibujo para el guion y el
    guion invisible, y el PDF lo devolvía como este → los lectores propios
    de Word y Excel siguen con sus fuentes de siempre fuera de Windows, no
    con las instaladas (PR 180).
  - En Mac las teclas salían como en Windows («Ctrl+F») y Ctrl+Tab no
    cambiaba de pestaña (⌘Tab es del Mac) → textos con ⌘ ⇧ ⌥ ⌃ y teclas
    propias del Mac (PR 180, visto en las capturas de la prueba automática).
  - Intel: pip no encontraba «pymupdf==2.1» para compilarlo → compilado desde
    su código se llama `pymupdf-lite` (sin las herramientas de maquetación) →
    se pide por su archivo y `build.SAME_PACKAGE` mantiene su licencia (PR 181).
  - Intel: PyInstaller no arrancaba («No module named macholib») → las
    versiones fijadas salen de Windows y no traen lo que solo pide un Mac →
    `intel_pieces.py` instala lo que `pip check` echa en falta (PR 181).
  - Intel: el programa no abría («Symbol not found: _SSL_get0_group») →
    cryptography usaba el OpenSSL de Homebrew, pero dentro del programa
    quedaba el de Python, más viejo y con el mismo nombre → cryptography
    lleva su OpenSSL dentro (`OPENSSL_STATIC`, PR 181).
  - Al crear el `.dmg`, a veces «hdiutil: create failed - Resource busy» → el
    Mac aún está mirando los archivos recién copiados → `dmg.py` espera y lo
    vuelve a intentar (PR 181).
  - La prueba del Llavero no veía el certificado recién puesto → un programa
    en marcha guarda la lista de llaveros que leyó primero, y la prueba creaba
    uno nuevo → la prueba lista y firma en un proceso nuevo, como al abrir el
    programa (el certificado de una persona va al llavero de inicio, PR 182).
  - En el Mac de GitHub fallaban las pruebas de «Actualizar ahora», que imitan
    las versiones de Windows → tomaban el camino del Mac → `updates.ON_A_MAC`,
    que las pruebas ponen a falso (PR 183).
  - En Windows, la prueba de la copia escondida del Mac no la reconocía → se
    buscaba «/AppTranslocation/» en el texto de la ruta, y Windows usa «\\» →
    se miran las partes de la ruta (PR 183).
  - En el Mac de GitHub, la prueba de los idiomas veía textos sin traducir o
    «que ya no se usan» → la ayuda de escanear es otra en Mac, y esa prueba
    lee la ayuda que hace el sistema en el que corre → las dos versiones van en
    `help_topics.SCAN_TEXTS`, que `tools/idiomas.py` lee siempre (PR 184).
    Comprobarlo antes de subir: la prueba con `sys.platform = "darwin"`.
  - En Linux el DNIe no firmaba con el certificado de FIRMA («la tarjeta ha
    rechazado firmar») → su clave pide el PIN antes de cada firma
    (`CKA_ALWAYS_AUTHENTICATE`) y no se le volvía a dar → se le da en cada
    firma y se olvida al cerrar la clave; la tarjeta de las pruebas se porta
    igual (revisión 7.10).
  - El AppImage se cerraba al reiniciarse (idioma, tamaño) → se reiniciaba
    desde el programa de dentro, que desaparece con la copia vieja → se
    reinicia desde el archivo AppImage (`restart.appimage_file`, revisión 7.10).
  - En Linux, «Enviar por correo» con Thunderbird cerrado daba un falso error al
    minuto → `xdg-email` espera a que se cierre Thunderbird → a los 10 segundos
    esperando, el correo está entregado (revisión 7.10).
  - Un solo `.dmg` (7.3d): las dos mitades no llevaban el mismo Python (`pymupdf.mupdf`
    y `pkcs11`) → PyMuPDF para Intel se compilaba con un SWIG más nuevo, y se
    instalaba la pieza del DNIe de Linux → SWIG fijado y esa pieza fuera
    (`intel_pieces.py`); `universal_mac.py` compara las mitades cada vez.
  - PyMuPDF para Intel no compilaba con ese SWIG («PyObject_AsReadBuffer») → para
    varios Python a la vez usa funciones que Python 3.13 ya no tiene → se compila
    solo para 3.13. Su pieza `_extra` cambia así de nombre, y en un Mac con chip de
    Apple Python cargaría la de Intel → `universal_mac.py` las junta en una.
- **Quién prueba en Mac:** el Mac de GitHub en cada PR (ver «Versiones que
  Julen no puede probar», 08/12/2026); las personas con Mac son un extra
  (antes, decidido el 29/11/2026, eran amigos de Julen). Lo que una máquina
  no puede hacer (firmar con la FNMT o el DNIe de verdad) queda para ellas.
  Cada tarea de Mac trae unos pasos de prueba cortos y claros para que los
  pueda seguir alguien que no conoce el proyecto.
- **Lo que en Mac funciona distinto (a cuidar en cada tarea):**
  - Teclas: Cmd en lugar de Ctrl (Cmd+S, Cmd+K, Cmd+1…4); F1 suele no estar a
    mano, así que la ayuda también va en el menú «Ayuda» de Mac.
  - El menú va arriba en la barra de Mac, no dentro de la ventana.
  - Carpeta de datos: `~/Library/Application Support/Papiro-PDF` (Mac) y
    `~/.local/share/Papiro-PDF` (Linux). Versión portátil: solo en Windows
    (en Mac no se usa).
  - Imprimir: se usa el diálogo de impresión del sistema a través de Qt.
  - Fuentes para «Corregir texto»: se buscan también en las carpetas de fuentes
    de Mac y Linux (Arial y Times suelen estar en Mac; en Linux, sus gemelas
    Liberation).
  - El OCR (Tesseract dentro de PyMuPDF) y el proceso ayudante de dibujo
    funcionan igual; el ayudante ya se arranca con *spawn*, que es lo que
    usa Mac.
  - Pantallas Retina: lo mismo que la escala 125 %/150 % de Windows, ya resuelto.
  - Actualizar: un Mac solo acepta un archivo que acabe en `-mac.dmg`
    (`updates.installer_suffix`; hasta la 1.4.0, con Intel, `-mac-intel.dmg`),
    nunca el instalador de Windows. Se publican desde la tarea 7.7.
  - Los PDF de Finder (doble clic, «Abrir con», soltarlos en el Dock) llegan
    como un evento, no en la línea de órdenes: `main._FilesFromTheSystem`.
  - Llevar lo escrito al disco: siempre con `disk.flush(…)` de `core/disk.py`,
    nunca `os.fsync` a secas. En Mac `fsync` deja los datos en la memoria del
    disco y un apagón los puede perder; `disk.flush` usa `F_FULLFSYNC` (07/12/2026).
  - Al guardar encima, el PDF nuevo conserva los permisos y, en Mac, las
    etiquetas y demás datos de Finder del antiguo (`saving._keep_details`).
- **No cambia nada de los principios:** todo en local, PDF estándar, sin IA.
  Las dependencias nuevas (si alguna, p. ej. para el Llavero o PKCS#11) se
  consultan antes, como siempre.

## Huecos frente a otros editores (24/12/2026)
Un familiar de Julen echó en falta editar el texto como en Word («Editar texto», en su
propia tarea), y Julen pidió revisar qué más falta: quiere un programa completo en todo
(leer, estudiar, editar, rellenar, firmar y organizar). Se comparó la 1.3.2 con PDFgear,
PDF-XChange, PDF24 y Smallpdf. **Julen eligió los tres bloques, en este orden**
(24/12/2026). Una tarea y un pull request cada una; cada función nueva, con su ayuda (F1),
sus palabras en el buscador de funciones y sus textos en los cinco idiomas.

| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| **Bloque 1** | **Lo básico** | | |
| H.1 | Abrir los enlaces del PDF: a una web o un correo (en el navegador o el programa de correo) y a otra página del mismo documento; y «Volver» al sitio de antes del salto | Pulso una línea del índice de un PDF y voy a su página; «Volver» me devuelve al índice; pulso una web y se abre en el navegador | ✅ fusionado (PR 206) y probado en Windows, 25/12/2026 |
| H.2 | El buscador de funciones (Ctrl+K) y la ayuda entienden las palabras de la calle | «firmar pdf» enseña «Firmar» la primera; «modo oscuro», «pdf a jpg» y «quitar permisos» encuentran algo útil | ✅ fusionado (PR 207, 25/12/2026) |
| H.3 | Poner una imagen en la página (elegirla, pegarla o arrastrarla), moverla y cambiarla de tamaño, sin guardarla antes como sello | Pego una captura en una página y Edge y Adobe la enseñan igual | ✅ fusionado (PR 208) y probado en Windows y en Edge, 25/12/2026 (Julen no tiene Adobe) |
| H.4 | Crear enlaces a una web y a otra página del mismo documento (hoy, solo a otro PDF), y cambiarlos o quitarlos | Selecciono unas palabras, pongo una dirección y en Adobe se abre al pulsarlas | ✅ fusionado (PR 209) y probado en Windows y en Edge, 25/12/2026 (Julen no tiene Adobe) |
| **Bloque 2** | **Editor y estudio completos** | | |
| H.5 | Buscar y reemplazar en todo el documento (después de «Editar texto») | Cambio un nombre en todo un contrato y cada sitio queda natural | ✅ fusionado (PR 220, 25/12/2026) |
| H.6 | Cambiar el índice del documento: añadir, renombrar, mover, anidar y quitar apartados, también los que ya traía | Un PDF sin índice sale con el suyo, y Adobe lo enseña | 🔶 fusionado (PR 210, 25/12/2026); falta verlo en Adobe |
| H.7 | Resaltar una zona en páginas escaneadas sin reconocer antes el texto | Paso el rotulador por una línea de un escaneo y queda marcada | ✅ fusionado (PR 211, 25/12/2026) |
| H.8 | Partir en dos los escaneos a doble página | Un libro escaneado de dos en dos queda página a página, en orden | ✅ fusionado (PR 212, 25/12/2026) |
| H.9 | Reconocer texto en catalán, euskera y gallego (antes, español e inglés) | Un escaneado en euskera se puede buscar | ✅ fusionado (PR 213, 25/12/2026) |
| H.10 | «Unir» acepta también fotos, Word y lo demás que abre el programa; «Nuevo PDF en blanco»; cursiva en los cuadros de texto | Uno un Word, dos fotos y un PDF de una vez | ✅ fusionado (PR 214, 25/12/2026) |
| **Bloque 3** | **Oficina** | | |
| H.11 | Pasar tablas a Excel (`openpyxl` ya está en el programa) | La tabla de un PDF sale en Excel con sus filas, columnas y números | ✅ fusionado (PR 215, 25/12/2026) |
| H.12 | Comprimir, convertir y reconocer texto de muchos archivos a la vez | Elijo una carpeta y salen todos hechos, con la lista de los que han fallado | ✅ fusionado (PR 216, 25/12/2026) |
| H.13 | Sacar las imágenes de un PDF, con su calidad original | Guardo en una carpeta las fotos de un documento | ✅ fusionado (PR 217, 25/12/2026) |
| H.14 | Proteger un PDF contra copiar, imprimir o cambiar, dejando que se abra sin contraseña (y decir que es una protección débil: hay programas que no la respetan) | En Adobe se abre y no deja imprimir | ✅ fusionado (PR 218), 25/12/2026; Edge lo abre y apaga su botón de imprimir (Julen no tiene Adobe) |
| H.15 | Responder y editar las notas hechas con otros programas. Cambia lo decidido en la 2.13e (16/11/2026: solo borrarlas) | Respondo a una nota de Adobe y Adobe enseña la respuesta | 🔶 fusionado (PR 219) y probado en Windows, 25/12/2026; Edge enseña la nota, pero no las respuestas (están guardadas como las de Adobe). Falta verlo en un Adobe: Julen no lo tiene |

Notas de la revisión:
- **Cómo se vio lo de los enlaces:** el programa solo lee los enlaces a otros PDF
  (`doc_links._target`, acción `GoToR`). Con un PDF de prueba, un clic en un enlace a una
  web o a otra página no hacía nada.
- **H.1 (enlaces y «Volver»)** (`core/page_links.py`, `PdfView.follow_link`,
  `remember_place`):
  - Un clic abre las webs en el navegador, los correos en el programa de correo y las
    páginas en su sitio exacto. Al pasar el ratón se ve a dónde lleva de verdad. Una
    dirección sin «https://» («www.boe.es») también se abre.
  - **Por seguridad** solo se abren webs y correos. Un enlace a un programa o a un archivo
    del ordenador no se abre, y lo dice.
  - **«Volver»** sale abajo, junto al número de página, solo después de un salto (enlace,
    índice, miniatura, marcador, número de página, apartado o búsqueda; pasar por los
    resultados de una búsqueda cuenta como un salto). Alt+Izquierda y Alt+Derecha (⌘[ y ⌘]
    en Mac) y los botones laterales del ratón. Cada documento recuerda los suyos (50).
  - Los sitios con nombre: `get_links` de PyMuPDF da su altura sin convertir (desde abajo
    y sin el giro de la página); se pide con `resolve_link`.
- **H.2 (palabras de la calle)** (`ui/everyday.py`, `core/plain_words.py`):
  - Cada función tiene una lista de peticiones enteras («firmar pdf», «jpg a pdf», «el pdf
    pesa mucho»), traducida entera a cada idioma con lo que se dice en él. Si lo escrito es
    una de ellas, su función sale la primera, en Ctrl+K y en la ayuda.
  - Las palabras que no dicen nada («de», «un», «pdf», «¿cómo…?») no cuentan, y «firmo»
    vale por «firmar». Una petición larga sin resultado se prueba quitándole una palabra.
  - Lo que el programa no hace no se apunta: «medir» sigue sin encontrar nada. **Cada
    función nueva apunta aquí las suyas.**
- **H.3 (poner una imagen)** (`ui/picture_input.py`, `PdfView.put_image`,
  `pictures.AddPicture(image=True)`):
  - En Anotar → Más → «Poner imagen», pegando (Ctrl+V o «Pegar aquí») o soltando el archivo
    sobre la página. Antes, una foto soltada sobre un documento abierto se abría aparte;
    ahora eso pasa solo al soltarla fuera de la página.
  - Es una imagen estándar del PDF, como la firma, con la marca `/LectorPDFImage` para no
    confundirla con ella: no pide guardar «-firmado», y sale como «Imagen» en la lista de
    anotaciones. «Copia sin anotaciones» la deja, como a la firma, salvo que se pida.
  - Una foto se queda en JPEG también al moverla (antes, las imágenes movidas pasaban a PNG,
    mucho más pesadas) y se reduce a 3508 puntos como mucho (un A4 a 300 por pulgada).
  - Ctrl+V pone lo último que se copió, sea imagen o anotación: copiar una anotación pasa
    ahora por el portapapeles del ordenador.
- **H.4 (hacer, cambiar y quitar enlaces)** (`core/link_orders.py`, `ui/link_dialog.py`):
  - «Enlazar a…» pregunta ahora a dónde: una web o un correo, una página o un apartado del
    índice de este documento, u otro documento (como antes, eligiendo el sitio al lado).
  - Botón derecho sobre cualquier enlace, también los que ya traía el PDF: abrirlo, copiar la
    dirección, cambiarlo o quitarlo. Un enlace ajeno de dos renglones son dos enlaces en el
    PDF: se cambian de uno en uno.
  - Las palabras llevan una raya azul (se puede quitar) que es parte del enlace estándar. Un
    enlace a una página apunta a la página misma: si se cambia el orden, sigue yendo a ella.
  - Se quitan como las anotaciones de otros programas (`foreign.Foreign`): Deshacer los
    devuelve también después de guardar. «Copia sin anotaciones» quita los hechos aquí.
- **H.5 (buscar y reemplazar)** (`core/replace_text.py`, plegado en el panel «Buscar»,
  Ctrl+H; en Mac, ⌥⌘F):
  - Usa lo de «Editar texto»: vuelve a escribir cada párrafo. Si no se puede (casilla sin
    sitio, página girada), cambia las palabras en su línea, y si tampoco, lo deja como estaba
    y dice cuántos son, en qué página y por qué. Vale también en los cuadros de texto propios.
  - Se prueba antes en una copia de cada página: al documento solo pasa lo que sale bien.
    Deshacer lo devuelve todo de una vez.
  - Respeta las mayúsculas de lo que encuentra («JUAN» → «LUIS»), salvo con «Coincidencia
    exacta». No se ofrece con la búsqueda aproximada: podría cambiar otra palabra.
  - Tarda cerca de un cuarto de segundo por párrafo; con más de 300 sitios, avisa antes.
- **H.6 (cambiar el índice)** (`core/outline_orders.py`, `OutlineTree` en `ui/side_panel.py`):
  - En el panel «Índice», «Añadir apartado…» pone uno que lleva a donde se lee, con el título
    seleccionado (o el primero que se ve) y colocado en el orden de las páginas. Arrastrar
    ordena y anida; el botón derecho y el teclado (F2, Supr, Alt+flechas) hacen lo demás.
  - Vale para el índice que ya traía el PDF: solo se escribe el apartado que cambia, así que
    los colores, los sitios con nombre y los enlaces de los otros se quedan como estaban.
    Deshacer lo devuelve también después de guardar.
  - **De paso:** un clic en el índice va ahora a la altura exacta del título («Artículo 5»),
    y no al principio de su página. Y el índice no se cierra al cambiarlo.
- **H.7 (marcar un escaneado)** (`core/zone_marks.py`):
  - Con Resaltar, Subrayar o Tachar en la mano, en una página sin texto el rotulador se pasa
    por el papel. Se buscan los renglones en la imagen y la marca cubre el renglón entero de
    alto, hasta donde acaba lo escrito, y torcida como él si el escaneado lo está
    (`Mark.slants`). Donde no hay renglones (una foto) se marca la zona tal cual.
  - En una página con texto, Ctrl y arrastrar marca una zona (una imagen, un esquema).
  - Es una marca estándar como las demás. En el resumen sale «(sobre una imagen: míralo en la
    página)»; si después se reconoce el texto, sale con sus palabras.
- **H.8 (partir páginas dobles)** (`core/split_pages.py`):
  - En Organizar → Ordenar páginas. Las hojas más anchas que altas (o solo la que se ve) salen
    como dos páginas, cortadas por el pliegue o por el hueco entre los textos.
  - Cada mitad es la misma página vista por otro recorte (`/CropBox`): la foto se guarda una
    vez, así que no pierde calidad ni engorda el archivo. Las notas van con su mitad.
  - **Cuidado al tocarlo:** cada mitad sigue teniendo dentro la otra, sin verse. Por eso las dos
    llevan la marca `/LectorPDFHalf`, y «Tapar datos» en una tapa también lo mismo en la otra.
- **H.9 (reconocer catalán, euskera y gallego)** (`core/ocr.py`, `LANGUAGES`, `FILE_OF`):
  - El programa averigua solo el idioma de cada página entre los cinco, o se fija uno en
    Ajustes → General. Un idioma parecido (gallego y español) solo gana si gana con claridad.
  - Van dentro del programa, sin descargas: el catalán ocupa 1,1 MB y el gallego 2,4 MB.
  - El euskera se lee con el archivo del español. El de Tesseract para euskera (4,9 MB) lee
    mucho peor: «hamabost» salía «barnabozi» en una página limpia, y con el del español salen
    bien todas las palabras de la prueba.
  - El punto de la «l·l» catalana salía como guion o apóstrofo: se corrige al leer.
- **H.10 («Unir» con fotos y Word, «Nuevo PDF en blanco», cursiva)**:
  - «Unir» acepta todo lo que abre el programa (también soltando archivos en la lista). Lo que
    no es PDF se convierte antes en la carpeta temporal (`MainWindow._as_pdfs`).
  - «Nuevo PDF en blanco» (Archivo, y Organizar → Convertir): hoja lisa, de rayas o cuadriculada,
    A4 (Carta donde se usa). El nombre se elige al guardar.
  - Cursiva en los cuadros de texto (botón «I», Ctrl+I), sola o con negrita. Los símbolos y las
    letras de otros alfabetos se inclinan también (`notes.ITALIC_LEAN`).
  - **Fallo encontrado y arreglado:** un cuadro de texto con una línea vacía enseñaba «?» en vez
    de sus símbolos (→, ✓), y uno con símbolos o líneas vacías no salía al buscar ni se podía
    marcar. Causa: las líneas se contaban por las letras escritas, y una vacía no tiene. Ahora se
    cuentan por sus saltos (`notes._written_lines`).
- **H.11 (pasar tablas a Excel)** (`core/excel_export.py`, opción nueva de «Exportar»):
  - Encuentra las tablas con líneas (las mismas que «Pasar a Word») y las que solo tienen las
    columnas alineadas, como los extractos del banco. Cada una va en una hoja; la que sigue en
    otra página va en la misma, con sus títulos una vez.
  - Importes, porcentajes y fechas salen como tales. «1.234» se lee según cómo escriba los
    números el resto del documento. Los códigos con ceros delante y las cuentas quedan como
    texto, y «=…» nunca es una fórmula.
  - Límite: en una tabla sin líneas con las columnas muy juntas, dos pueden salir en una.
- **H.12 (varios archivos a la vez)** (`core/many_files.py`, `ui/many_files_dialog.py`):
  - Una sola ventana, en Archivo y en Organizar → «Convertir»: comprimir, reconocer texto, o
    pasar a PDF, Word, Excel, texto o imágenes. Admite carpetas (con subcarpetas si se
    marca) y todo lo que abre el programa.
  - Siempre copias: junto a cada original o todas en una carpeta. Va en un proceso aparte;
    si un archivo lo rompe, se apunta ese y otro proceso sigue con los demás.
  - Los que piden contraseña solo se hacen si están abiertos en el programa.
- **H.13 (sacar las imágenes)** (`core/extract_images.py`): todas desde «Exportar» o «Sacar
  las imágenes», una sola con el botón derecho (guardar o copiar) y también en «Varios
  archivos a la vez». Un JPG sale idéntico; lo demás, en PNG. Salen derechas, sin repetir, y
  un escaneo cortado en tiras se junta. Los dibujos hechos con líneas no son imágenes.
- **H.14 (no dejar imprimir, copiar, cambiar o rellenar)** (`protection.restrict`, en
  «Contraseña»): la copia se abre sin contraseña y la del autor sirve para quitarlo. La
  ventana y la ayuda dicen que es una protección débil. También se quita, con su
  contraseña de autor, la que puso otro programa. Falta verlo en Adobe.
- **H.15 (responder y editar notas de otros programas)** (`core/conversations.py`,
  `ui/conversation_panel.py`): una nota ajena, o un subrayado o dibujo ajeno con comentario,
  se abre como una conversación: quién, cuándo y qué. Se responde (firmando con «Tu nombre»,
  que se recuerda) y se cambia o borra cualquier mensaje. La respuesta se escribe como las
  de Adobe (`/IRT`, oculta en la página). Los estados de Adobe («Aceptado») no se enseñan.
  - Un cuadro de texto ajeno se edita en su sitio y pasa a ser de los nuestros.
  - Una nota nuestra que alguien respondió conserva sus respuestas al cambiarla, pero ya no
    se mueve ni cambia de color.
  - Cambia la 2.13e (solo borrar). En Edge solo se ve la nota, sin sus respuestas; falta ver una en Adobe.
- **Fallos resueltos al unir H.1 a H.15** (síntoma → causa → arreglo):
  - «Pegar aquí» salía en el menú de una prueba que no lo esperaba → el portapapeles guardaba
    lo de la prueba anterior → cada ventana de prueba empieza con el portapapeles vacío.
  - GitHub en rojo por textos sin usar en los idiomas → al juntar dos tareas, los `.po`
    recuperaban textos ya borrados → tras juntar ramas se pasa siempre `python tools/idiomas.py`.
  - Una prueba de enlaces fallaba solo en Windows → guardaba encima de un archivo que ella
    misma tenía abierto, y Windows no lo deja → guarda en otro archivo.
  - «editar pdf» llevaba primero a «Cuadro de texto» → esas palabras estaban en las dos
    funciones → quedan solo en «Editar texto».
- **Fallos vistos al probar en el Windows de Julen** (25/12/2026, síntoma → causa → arreglo):
  - «meter una foto» solo encontraba «Insertar páginas» → faltaba esa forma de pedirlo →
    ya encuentra «Poner imagen».
  - «Editar texto» enseñaba «menti ra» → en «ti» dibujado como una sola letra, la caja de la
    «i» viene vacía y al principio de la «t», y parecía haber un hueco detrás → la letra
    acaba donde acaba la más ancha de las dos.
  - Un título sin remates salía en Times al ponerlo en negrita → el PDF no dice cómo es su
    letra, y MuPDF las da todas por letras con remates → se conocen por su nombre muchas más
    letras sin remates, en un solo sitio (`text_edit.has_serifs`).
  - Edge dibujaba un globito rojo sobre las imágenes, firmas y sellos → su descripción iba en
    `/Contents`, que es el texto de un comentario (y PyMuPDF pone uno si falta) → va en
    `/Subj`. Los PDF guardados antes siguen con el suyo.
- **Se dejan fuera** pasar a PowerPoint y una impresora virtual. Leer en voz alta, medir,
  lo que funciona en línea y la IA ya estaban descartados (`docs/producto.md`, sección 6).
- No salieron huecos grandes en firma, formularios ni organizar páginas, comparando
  funciones; no se volvió a probar cada una.

## Huecos frente a los programas de pago (27/12/2026)
Julen pidió cubrir todo lo que ofrecen los programas de pago y aquí falta, antes de publicar la
1.4.0. Se comparó Papiro con las listas de funciones de Adobe Acrobat Pro, Foxit PDF Editor,
PDF-XChange Editor y Power PDF. **Julen quiere todos los que encajen con los principios.** Leer
en voz alta, medir y pasar a PowerPoint estaban descartados: los aprobó el 27/12/2026.

| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| V.1 | «Editar texto»: superíndice, subíndice, tachado y separación entre letras | Escribo «m²» y «H₂O» en un párrafo y se ven bien en Edge |✅ en main; falta probarlo en el ordenador de Julen |
| V.2 | «Editar texto»: viñetas, números automáticos y sangrías | Convierto tres párrafos en una lista numerada y la quito |✅ en main; falta probarlo en el ordenador de Julen |
| V.3 | Pasar a PowerPoint | Un PDF de diapositivas sale en PowerPoint con sus textos editables y sus imágenes |✅ en main; falta probarlo en el ordenador de Julen |
| V.4 | Leer en voz alta, con las voces del ordenador y sin internet | Pulso «Leer en voz alta», oigo la página y veo por dónde va |✅ en main; falta oírlo en el ordenador de Julen |
| V.5 | Medir distancias, perímetros y superficies, con la escala del plano | Pongo la escala con una medida conocida y una pared sale en metros | ✅ en main; falta probarlo en el ordenador de Julen |
| V.6 | Buscar y tapar por tipo de dato: DNI/NIE, teléfonos, correos, cuentas y tarjetas | Un clic encuentra todos los DNI de un documento, los reviso y los tapo |✅ en main; falta probarlo en el ordenador de Julen |
| V.7 | Dividir por tamaño máximo | Un PDF de 40 MB sale en partes de menos de 10 MB | ✅ en main; falta probarlo en el ordenador de Julen |
| V.8 | Capas: verlas, ocultarlas e imprimir lo que se ve | En un plano apago la capa de electricidad | ✅ en main; falta probarlo en el ordenador de Julen |
| V.9 | Anotar: globo con flecha, nube, polígono, línea de varios tramos y subrayado ondulado | Edge enseña cada una igual | ✅ en main; falta probarlo en el ordenador de Julen |
| V.10 | Formularios: vaciarlos, y sacar o meter sus datos | Saco los datos de un formulario, lo vacío y los vuelvo a meter | ✅ en main; falta probarlo en el ordenador de Julen |
| V.11 | Imagen como marca de agua, color de fondo y numeración seguida entre varios documentos | Tres PDF de un expediente salen numerados del 000001 en adelante | ✅ en main; falta probarlo en el ordenador de Julen |
| V.12 | Imprimir una página grande en varias hojas (póster) | Un A2 sale en cuatro A4 con solape para pegarlas | ✅ en main; falta probarlo en el ordenador de Julen |
| V.13 | Firmar con certificado y cerrar el documento a cambios | Los validadores dicen que no se permiten cambios | ✅ en `main`; falta probarlo en el ordenador de Julen |
| V.14 | Mover, borrar y cambiar de color las líneas y los recuadros del propio PDF | Quito una raya de un impreso y lo demás no se mueve | ✅ en main; falta probarlo en el ordenador de Julen |
| V.15 | Vista de solo texto, desplazamiento automático y contar palabras | Leo un PDF de dos columnas con letra grande y en una sola |✅ en main; falta probarlo en el ordenador de Julen |
| V.16 | Encadenar varias tareas en muchos archivos | Una carpeta se reconoce, se numera y se comprime de una vez | ✅ en main; falta probarlo en el ordenador de Julen |
| V.17 | Editar el texto de una página escaneada, imitando su letra (Acrobat Pro y FineReader lo hacen). Julen dijo que sí si sale bien; si solo sale a medias, contárselo antes | Cambio una palabra en una página escaneada y no se nota el remiendo | ✅ en main; falta probarlo en el ordenador de Julen |
| V.18 | Auditoría completa del programa, justo antes de la Release (pedida por Julen el 27/12/2026), en un hilo propio cuando estén hechas las de arriba. Mira que todo funcione bien y, además, la interfaz de cada modo: ninguna función escondida ni en un solo sitio, todo a la vista y cómodo. Si con tantas funciones hace falta cambiar la interfaz, se cambia. Y las **interacciones**, como lo haría una persona trabajando: escribir un texto, moverlo, seleccionarlo, volver a editarlo, deshacer, cambiar de herramienta, girar la página, guardar y volver a abrir, con cada cosa que se pone en un PDF. Lo que esté hecho de forma básica se mejora | Cada función se ha probado y se encuentra sin ayuda en su modo, y lo que ha salido está arreglado | ✅ hecha, en `main` (PR 241 a 247); falta la ronda en el ordenador de Julen |

Notas:
- **Dónde va lo nuevo** (Julen, 27/12/2026): cada función, bien a la vista y no en un solo sitio:
  en la barra o el menú de su modo y también en el menú general o con el botón derecho.
- **Fuera** (decidido con Julen el 27/12/2026): revisar la accesibilidad de un PDF, lo que va en
  línea o con IA, la impresora virtual (Windows ya trae «Microsoft Print
  to PDF», decidido por Julen el 27/12/2026), el 3D y el vídeo dentro del PDF, las carteras de
  Adobe y la preparación para imprenta.
- **Listón** (Julen, 27/12/2026): hay tiempo de sobra; nada básico ni a medias. Todo pulido y
  probado como lo usaría una persona: mover, seleccionar, volver a editar, deshacer, guardar y
  volver a abrir. Cada función se une a `main` cuando sus pruebas están en verde, sin esperar;
  las pruebas en el ordenador de Julen y la auditoría van al final, con todo hecho.
- **Reparto en hilos** (27/12/2026):

  | Hilo | Tareas, en orden | Código que toca |
  |---|---|---|
  | Editar | V.1, V.2, V.3, V.17, V.14 | `paragraphs`, `paragraph_tool`, `text_edit`, `pptx_export` |
  | A, leer | V.4, V.15 | `pdf_view`, `reading`, `page_reader`, `page_flow` |
  | B, anotar | V.9, V.5 | `drawing`, `shape_icons`, `pdf_view`, `annotation_list` |
  | C, proteger y formularios | V.6, V.10, V.13 | `redaction`, `forms`, `signing`, `sign_dialog` |
  | D, organizar e imprimir | V.7, V.11, V.12, V.8, V.16 | `split_pages`, `page_marks`, `printing`, `many_files` |

  A y C pueden ir a la vez, y B y D también. La auditoría (V.18), en un hilo propio al final.
- **Archivos comunes** (`features.py`, `everyday.py`, `help_topics.py`, `icons.py`,
  `main_window.py`, los `.po` y este plan): una pull request por función, corta; antes de unir se
  trae `main` y se vuelve a pasar `python tools/idiomas.py`. Un choque en un `.po` se arregla
  quedándose con el de `main` y volviendo a poner las traducciones propias. No se tocan la
  versión, `docs/novedades-*.md` ni las capturas: es del hilo de publicación, al que se avisa al
  terminar con una línea por función.
- **Cada función lleva** su sitio en `features.py` y un botón o menú en su modo (lo comprueba
  `test_every_function_is_found_without_the_finder`), otro camino más (menú general o botón
  derecho), su icono, sus palabras de todos los días, su ayuda, consejo si ayuda, los cuatro
  catálogos, pruebas de `core` y de `ui`, y su nota aquí. Las barras de Leer y Organizar casi no
  tienen sitio en una pantalla de 1366: lo nuevo va en los menús que ya hay. Los nombres se
  tienen que entender solos («Ver solo el texto», «Imprimir en varias hojas»).

Lo decidido de cada una:
- **V.1 y V.2** (hecho): viven en `core/paragraphs.py` (`Format.strike`, `raised`, `apart`;
  `EditParagraph.mark`, `indent`) y sus botones en `ui/paragraph_editor.py`. Un párrafo sabe la
  viñeta o el número que lleva delante (`PageParagraph.marker`) y al añadir o quitar uno se
  corrigen los de debajo.
- **V.3** (hecho): `core/pptx_export.py`, escrito a mano como el de Word y con sus piezas, sin
  dependencias. Una página es una diapositiva de su tamaño: cuadros de texto, imágenes, tablas,
  líneas y formas sueltas, y la letra más grande de arriba como título. Con más de 300 dibujos o
  con degradados, todo lo dibujado va en una imagen detrás de los textos. Se elige en Exportar,
  en «Convertir» y en «Varios archivos a la vez». Comparado página a página con LibreOffice;
  falta verlo en PowerPoint. Fallos que salieron y también tenía «Pasar a Word», ya arreglados:
  - Lo escrito en un formulario salía dos veces → el texto de los campos ya viene con el de la
    página → cada cosa se pone una vez (`_with_written`).
  - En una página girada, algunas imágenes salían en blanco → se recortaba en las medidas de la
    página sin girar → se recorta como se ve (`_snapshot`).
  - El 2 de «H₂O» salía a la altura de las demás letras → ahora es un subíndice de Word.
- **V.4** (hecho): las voces del sistema, sin internet ni dependencias. `core/voices.py` elige la
  voz (la que se eligió para ese idioma, el idioma, el país, la calidad y, si no hay, el idioma
  más parecido, diciéndolo) y cada sistema tiene su puente: `windows_voices.py` (SAPI por COM,
  con las voces clásicas y las OneCore, que son las de casi todos los idiomas),
  `mac_voices.py` (AVSpeechSynthesizer) y `linux_voices.py` (Speech Dispatcher por su socket;
  si no está instalado, se dice qué paquetes poner). `core/speaking.py` es el hilo de la voz;
  `core/reading_order.py`, los párrafos de una página como los lee una persona (columnas, sin
  cabeceras, pies ni números; lo usa también V.15); `core/read_aloud.py`, qué se dice y desde
  dónde; `ui/read_aloud.py`, los mandos de abajo, únicos para toda la ventana: siguen leyendo su
  documento aunque se mire otro. Tecla Ctrl+Mayús+U, como en Edge, y Ctrl+Mayús+Espacio para
  pausar. «Página entera» pasó al menú de «Ajustar al ancho» para hacerle sitio en Leer.
  Lecciones: la pausa propia de Speech Dispatcher para donde quiere, así que pausar es callar y
  seguir desde la palabra; en el Mac la voz solo avanza con el bucle de Qt en marcha (sin él, en
  una prueba suelta, no arranca); la velocidad del Mac no es proporcional y va medida en
  `RATES`; los ordenadores de GitHub no tienen altavoces: SAPI da `8004503A`, que ahora es el
  aviso «No hay por dónde oír la voz». En GitHub se comprobó con voces de verdad que las tres
  dicen las palabras y su sitio (en Windows, hablando a la memoria). Las voces «naturales» del
  Narrador de Windows 11 no se dejan usar desde otros programas.
- **V.5** (hecha): distancia, perímetro y superficie. La escala se pone midiendo algo conocido o
  escribiéndola (1:50), y se guarda en el PDF como manda el estándar (`/Measure` en la
  anotación y `/VP` en la página), para que otros programas la entiendan. Cada medida se puede
  mover, cambiar por sus puntos y volver a editar, y hay una lista con el total.
  - «Medir» está en el menú de «Formas» y en «Más». Abre la pestaña «Medidas» del panel, que solo
    sale al medir o si el documento ya tiene medidas. Con cuatro pestañas, el panel las pone en
    dos filas cuando los nombres no caben.
  - La primera medida de una página sin escala abre la ventana de la escala y después se pone.
    Una escala nueva vuelve a calcular las medidas ya puestas (se puede quitar), y Deshacer lo
    devuelve todo de una vez.
  - El puntero va a los finales de las líneas del plano, a sus cruces y a las líneas
    (`core/plan_lines`, que las lee una vez por página en el proceso que tiene el documento).
    Sin eso, medir a ojo falla varios centímetros.
  - La medida recién hecha no queda elegida: así la siguiente puede empezar en la misma esquina.
    Se elige por su número, o por cualquier parte cuando «Medir» está soltado.
  - Cambiar el tamaño de las páginas cambia la escala con ellas, y copiar o extraer páginas se la
    lleva. Las medidas de otros programas se enseñan y se suman, pero no se les cambia el nombre.
  - Comprobado con los motores de MuPDF, Poppler y PDFium: el número y las líneas salen iguales,
    también en páginas giradas y recortadas.
  - Errores resueltos: `1:1.000` se leía como 1:1 → el punto se tomaba por decimal → en una
    escala, tres cifras detrás son miles. En páginas con `/UserUnit` todo caía fuera de su sitio
    → `page_marks._to_pdf` no la contaba → ya la cuenta.
  - Sin resolver: una página con `/UserUnit` que además está girada coloca mal cualquier
    anotación, también en PyMuPDF solo. Es muy raro y se deja así.
- **V.6** (hecho): «Buscar y tapar datos», en la flecha de «Tapar datos» y en el menú Editar.
  Abre un panel a la derecha, como el de buscar (`ui/data_panel.py`), que busca solo; en la
  página se ve marcado lo que se va a tapar. Encuentra DNI y NIE, teléfonos (también de otros
  países), correos, cuentas (IBAN de cualquier país y cuentas antiguas), tarjetas, números de la
  Seguridad Social y NIF de empresas, y además el texto que se escriba (`core/personal_data.py`).
  Se comprueban la letra del DNI/NIE y los números de control del IBAN, las tarjetas, la
  Seguridad Social y los NIF de empresa; lo que no cuadra sale en «Por comprobar», sin marcar.
  Recuerda los tipos sin marcar. Avisa de las páginas escaneadas sin texto. La Seguridad Social
  y los NIF de empresa los añadió Claude. No busca nombres ni direcciones (haría falta IA).
  - **Fallo resuelto:** al tapar algo en mitad de una línea, el resto de la línea se corría una
    letra a la izquierda y se metía bajo la caja → MuPDF olvida el ancho de la primera letra que
    quita si el texto va en una lista (`TJ`) → antes de tapar, cada trozo se escribe aparte
    (`pdf_content.strings_apart`). Pasaba desde siempre en «Tapar datos».
- **V.7** (hecha): `core/split_size.py`, otra forma en «Dividir». Cada parte se escribe, se mide y
  se vuelve a escribir con más o menos páginas hasta que no cabe ni una más, porque lo que pesa
  una página no se sabe antes (las letras y las fotos se comparten). Un MB son 1.000.000 bytes,
  como en «Preparar para enviar». Una página que sola pasa del máximo va aparte y se dice. Va en
  un proceso propio, con «Cancelar». También lo ofrece «Preparar para enviar» si la copia no baja
  del máximo (salvo en PDF/A: las partes no lo serían).
  - Error resuelto: las partes de «Dividir» pesaban de más (39 páginas del BOE, de 330 KB a
    2,3 MB) → cada página copiada llevaba su copia de las letras → se guarda con `garbage=4`,
    que las junta (`combine._save`).
  - Error resuelto (de antes, lo destapó una prueba al azar): una de cada varios cientos de
    copias protegidas salía con el final mal escrito, y otros programas y la firma no la leían →
    el número del archivo, hecho al azar, llevaba un «]» y se cortaba ahí → `protection_apart`
    lo pide entero.
- **V.8** (hecha): `core/layers.py` y la pestaña «Capas» del panel de la izquierda
  (`ui/layer_panel.py`), que solo sale en los documentos que las tienen.
  - Decidido: ver u ocultar no toca el archivo y se recuerda mientras está abierto, también al
    dormir la pestaña. «Que se abra así» lo guarda en el PDF y se puede deshacer. Se imprime, se
    extrae, se divide y se exporta lo que se ve (`combine.Source.layers`).
  - Una capa se conoce por su nombre y su puesto entre las que se llaman igual, porque su número
    cambia al guardar. Quien copie páginas usa `page_orders.copy_pages`, que lleva las capas.
  - Error resuelto: al dividir, extraer, unir o insertar páginas de un plano salía a la vista lo
    que estaba oculto → al copiar páginas se perdía la lista de capas del documento, y sin ella
    se ve todo → `layers.carry` la lleva con las páginas.
  - Error resuelto: con cuatro pestañas en el panel sus nombres se cortaban → el ancho se medía
    antes de tener su letra → se mide al enseñarlo, y las que no caben van en una segunda fila.
- **V.9** (hecha): anotaciones estándar (`FreeText` con `/CL`, `/BE` de nube, `Polygon`,
  `PolyLine`, `Squiggly`), que se mueven, se cambian por sus puntos y se vuelven a editar como
  las demás.
  - La línea de varios tramos, el polígono y la nube están en «Formas» (`drawing.AddPath`,
    `ui/path_tool`): un clic por esquina y doble clic al final; Intro, el botón derecho o cambiar
    de herramienta también la terminan, y Deshacer quita la última esquina. Ya puesta, cada
    esquina se arrastra, el punto redondo del medio de un lado saca otra, y el botón derecho
    añade y quita puntos. La nube arrastrada es un rectángulo que se estira por su marco.
  - El borde de la nube se dibuja aquí (`cloud_outline`), el mismo en la pantalla y en el PDF: el
    de MuPDF empieza con un trozo suelto, y otros visores no lo dibujan.
  - El globo es el cuadro de texto con punta de flecha (`AddTextBox.tip`, `core/callouts`), en el
    menú de «Texto»: así tiene ya negrita, símbolos, marcas y corrector. Al moverlo, la punta
    se queda. A un texto ya puesto se le pone o quita la flecha con el botón derecho.
  - El subrayado ondulado va en el menú de «Subrayar» y usa su color y su opacidad: así la barra
    no crece y no hay un color más que elegir.
  - Comprobado con los motores de MuPDF, Poppler y PDFium (el de Edge y Chrome): salen iguales,
    también en páginas giradas y recortadas.
  - Error resuelto: el globo caía fuera de su sitio en páginas giradas y recortadas →
    `page.transformation_matrix` olvida el recorte (y el aspecto de un texto girado tiene sus
    propios ejes) → se usa `page_marks._to_pdf` y la matriz del aspecto.
- **V.10** (hecho): «Vaciar el formulario», «Guardar los datos» y «Traer datos», en la flecha de
  «Rellenar campos», en Editar → Formulario y con el botón derecho sobre un campo
  (`core/form_data.py`, `ui/form_data_work.py`). Los datos salen a Excel, CSV, FDF o XFDF, y
  vuelven de cualquiera de ellos o de otro PDF con el mismo formulario relleno. Excel va primero
  porque un CSV abierto en Excel pierde los ceros de delante. La tabla es la misma que usa
  «Rellenar en serie». Vaciar deja cada campo con el valor que trae el formulario (`/DV`, como
  Acrobat) o en blanco. Las contraseñas y los campos ocultos no salen nunca al archivo.
  Fallos que ya estaban, encontrados y arreglados aquí:
  - Al elegir en una lista a la vista, la lista se quedaba en blanco y nunca se veía lo elegido →
    el motor busca las opciones solo en la casilla (no en el campo de encima) y no marca las
    elegidas → `forms.draw_list` la dibuja entera y con la marca, y se pueden elegir varias.
  - Una casilla cuyo nombre interno lleva tilde («Sí», como en muchos impresos españoles) no se
    marcaba o no se veía marcada → el motor da ese nombre unas veces leído y otras tal como está
    escrito → `forms.raw_name` los compara siempre escritos igual.
  - «Rellenar en serie» fallaba si el formulario tenía campos en más de una página → las casillas
    de una página dejan de servir cuando se suelta la página → `forms.put_values` las guarda.
  - El programa de Windows salía a veces sin poder traducir (lo paró su prueba en GitHub) → dos
    piezas traen una DLL con el mismo nombre (`msvcp140-…`) y PyInstaller se queda con la primera
    que encuentra, que cambia de una vez a otra → `packaging/build.py` pone las suyas a mano.
- **V.11** (hecha): `core/page_marks.py`, `ui/page_marks_dialog.py` (tres pestañas: números y
  textos, marca de agua, color de fondo) y «Varios archivos a la vez», que gana «Numerar las
  páginas o poner una marca de agua». Se llega también desde «En varios documentos…».
  - Decidido: el logotipo va en el centro, en una esquina o en toda la página (papel con
    membrete), y se le puede quitar el fondo blanco. Se guarda una sola vez en el PDF aunque
    salga en todas las páginas.
  - Decidido: en las páginas escaneadas el color de fondo se multiplica por encima, porque por
    detrás no se vería. Lo mismo con una marca de agua «detrás del texto».
  - Decidido: en varios documentos, el orden de la lista es el de la numeración. Un documento
    que falla no gasta números. Al terminar se dice qué páginas tiene cada uno y se puede copiar.
  - Error resuelto: al cambiar la numeración salían los números dos veces → «Editar texto» junta
    todo el contenido de la página en un trozo y el programa ya no reconocía el suyo → cada
    marca se busca también dentro del contenido, entre sus señales (`page_marks._PIECE`).
- **V.12** (hecha): «Póster» en «Páginas por hoja» del cuadro de imprimir, y «Imprimir en póster»
  en la flecha de «Imprimir» y en el menú Archivo. El reparto es de `core/printing.plan_poster`;
  las opciones y la vista previa, de `ui/poster_box`.
  - Decidido: el tamaño se dice por hojas (de ancho × de alto), a tamaño real, por centímetros
    de ancho o en tanto por ciento. De pie o tumbado lo elige el programa. Un A2 en cuatro A4
    sale al 87 %, porque los márgenes y lo que se repite quitan papel; se dice.
  - Decidido: las marcas y el número de hoja van fuera del dibujo, en un borde de 6 mm. Se
    recorta arriba y a la izquierda y cada hoja se pega sobre la franja de la anterior.
  - Cada hoja se dibuja por separado, solo su trozo: la página entera a ese tamaño no cabría en
    la memoria.
  - Error resuelto: todas las hojas menos la primera salían en blanco → el ayudante decía dónde
    empieza cada trozo, pero al imprimir se tiraba ese dato → `render_service` lo pasa también.
  - Error resuelto: «Pruebas en Windows» salía cancelada sin fallar ninguna → con tantas pruebas,
    una máquina lenta de GitHub pasa de los 30 minutos que tenía de límite → el límite es de 50.
- **V.13** (hecho): «Firmar y cerrar», en la flecha de «Firmar con certificado» y en Archivo;
  también una casilla en la ventana del certificado y en «Firmar varios documentos». Es la
  firma que certifica del estándar (DocMDP con `P 1`, `signing.sign_pdf(close=True)`). Una firma
  normal ya delata los cambios; esta, además, declara que no se permite ninguno, y así lo dicen
  la ayuda y la casilla.
  - Lo puede hacer cualquier firma, no solo la primera (pensado para quien firma el último: la
    empresa, el casero). Certificar solo se le permite a la primera (ISO 32000), así que las demás
    bloquean el documento (`signing._LockingSigner`: FieldMDP de todo con `/P 1`), como «Bloquear el
    documento tras firmar» de Acrobat. Las firmas anteriores no se tocan.
  - En un hueco que ya tenía el documento, el bloqueo va solo dentro de la firma: ponerle `/Lock` al
    campo es un cambio que los comprobadores estrictos cargan a quien firmó antes.
  La casilla nunca sale marcada sola ni se recuerda, y avisa si quedan huecos de firma para otros.
  - Con un documento cerrado (por Papiro o por otro programa): se dice al abrirlo, no se deja
    firmar otra vez, y guardar cambios avisa siempre, también con una nota o un campo relleno
    (que en un PDF solo firmado se guardan sin romper nada).
  - «Comprobar firmas» dice lo que cada firma permite, y da por no válida la que se ha
    incumplido (también las que solo permiten rellenar, `P 2`).
  - Fallo que ya estaba: «Comprobar firmas» decía que un PDF firmado y protegido (con
    contraseña o solo contra cambios) estaba dañado → se leía sin abrir antes su cifrado → ahora
    usa la contraseña con la que se abrió.
- **V.14** (hecha): «Editar líneas y recuadros», en el menú de «Editar texto», al lado de editar
  imágenes. `core/page_shapes` lee los trazos del contenido de la página y `ui/shape_tool` los
  elige y los cambia.
  - Decidido: un clic elige la línea entera aunque el PDF la tenga a trozos (Word y los
    navegadores dibujan las tablas celda a celda), otro clic solo el trozo, y el doble clic todo
    lo unido. Los recuadros muy finos llenos de color cuentan como líneas: su color es el de
    dentro y su grosor, su alto.
  - Se cambian los puntos y no la matriz: una línea alargada no engorda. Lo que no se toca se
    escribe igual que estaba, y Deshacer pone el contenido exacto de antes.
  - Límites: no entra en los dibujos aparte (form XObject), y en un mapa con más de 6.000 trazos
    dice que es demasiado.
  - Error resuelto: al borrar una línea, las siguientes perdían su color → PyMuPDF escribe el
    color en medio del trazo → esas órdenes se guardan delante.
- **V.15** (hecho): las tres están en la flecha de «Modo lectura» (Leer), en Menú → Ver y, las dos
  que sirven para estudiar, en «Más» de Anotar. Teclas F9 (como Edge), Ctrl+Mayús+H (como
  Acrobat) y Ctrl+Mayús+G (como Word).
  - «Ver solo el texto» (`ui/text_only.py`) va encima de las páginas, que siguen debajo en el
    mismo sitio: por eso el índice, «Volver», la búsqueda, la voz, copiar, traducir y subrayar
    funcionan igual y lo subrayado queda en el PDF. Los párrafos son los de V.4
    (`core/reading_order.py`). Escribe solo las páginas de alrededor (80 como mucho), así que un
    documento muy largo se abre igual de rápido. Coger una herramienta que trabaja sobre la
    página, o ir a Rellenar u Organizar, vuelve a las páginas. No enseña imágenes, y las tablas
    salen seguidas; se dice en la ayuda.
  - «Desplazamiento automático» (`ui/auto_scroll.py`): mandos abajo, velocidad de 1 a 20 que se
    recuerda, Espacio para y sigue, Escape lo quita. No va a la vez que la voz, que ya mueve la
    página.
  - «Contar palabras» (`core/word_count.py`): la ventana se queda abierta y cuenta otra vez al
    seleccionar o al cambiar de página.
  - Fallo que salió y también tenía V.4: «Tema 1», «Tema 2»… arriba de cada página se tomaba por
    cabecera y se callaba → con la letra más grande que la del texto, es un título.
- **V.16** (hecha): «Varias tareas seguidas», dentro de «Varios archivos a la vez»
  (`core/many_files.STEPS`, `ui/steps_box.py`), y también en el menú Archivo y en «Convertir».
  Las listas se guardan con nombre en los ajustes y hay cuatro ya hechas.
  - Decidido: de cada documento sale una copia con todo hecho («… (listo)»). Los pasos se hacen
    en una carpeta temporal: si uno falla no queda nada a medias y se dice cuál fue.
  - Decidido: pasar a Word, a imágenes… saca otro archivo como está el documento en ese punto y
    no cambia el PDF, que se guarda también si no se dice lo contrario.
  - Cada paso nuevo se coloca donde mejor queda. PDF/A y contraseña van después de los otros
    cambios (uno de los dos), porque lo que viniera detrás los estropearía; se avisa.
  - La contraseña no se guarda nunca con la lista.
  - Nuevas también sueltas en «Varios archivos a la vez»: quitar las hojas en blanco, fijar lo
    rellenado, quitar los datos ocultos, PDF/A y poner contraseña.
- **V.17** (hecha): `core/scan_read` lee la foto y `core/scan_edit` escribe en ella.
  - Cómo va: la foto enderezada se lee como palabras con su letra (se elige comparando el
    dibujo de cada fuente con la foto), su tamaño, su negrita y su color. Con eso se hace una
    hoja invisible con texto de verdad, líneas y manchas (sellos, firmas), y encima trabaja el
    mismo motor de «Editar texto» (`paragraphs._Change`). Lo que sale se pasa a los puntos de
    la foto: lo que se mueve se copia tal cual, el hueco se rellena con papel de alrededor y
    solo las palabras nuevas se dibujan, con el mismo desenfoque y grosor que las vecinas.
  - La página solo se reconoce al hacer clic en ella (unos segundos); una vez cambiada, guarda
    cómo son sus palabras (`LectorPDFScanLooks`) y ya se abre al momento. «Tapar datos» y copiar
    páginas quitan o llevan ese apunte.
  - El texto y la foto de antes no se quedan dentro del archivo. Una foto en blanco y negro lo
    sigue siendo, salvo que se escriba en color.
  - Límites: lo escrito a mano no se cambia; una página tumbada hay que girarla antes; dentro de
    una página doblada o en perspectiva, las líneas curvas se tratan como rectas.
  - Errores resueltos (síntoma → causa → arreglo):
    - Las letras nuevas salían de otro tamaño → `Font.glyph_bbox` da la caja de toda la fuente,
      no la de la letra → se miden dibujándolas.
    - Faltaban casi todas las celdas de una tabla → Tesseract se las salta cuando hay líneas
      alrededor → segunda lectura con lo que queda, sin líneas ni palabras ya leídas.
    - Las palabras nuevas salían estrechas junto a una palabra corta → se alineaban palabras de
      en medio que coincidían por casualidad con otras de encima → solo cuentan la primera y la
      última de cada línea.
    - «derechoa» en vez de «derecho a» → el reconocimiento junta palabras → se separan si en la
      foto hay sitio de un espacio.
    - Al crecer una fila quedaban muescas en las líneas verticales → se copiaba el cruce con la
      línea que se iba → se rellena con un trozo limpio de la misma línea.
    - Una palabra en rojo salía gris → la foto era de grises → pasa a color cuando hace falta.
    - Un garabato de firma se leía como letras → se compara cada palabra dudosa con su dibujo, y
      lo que no se parece se queda como dibujo.
- **V.18, interfaz, Leer y Anotar** (hilo principal de la auditoría):
  - **Interfaz.** Guardar, Deshacer y Rehacer están junto a «Menú» en los cuatro modos. «Menú →
    Herramientas» tiene todas las funciones, por temas (`features.TOOL_MENUS`). «Rellenar y firmar»
    tiene «Proteger» (tapar datos, contraseña, preparar para enviar). Los cuatro modos quedan a la
    vista aunque falte sitio: antes ceden la caja de buscar y «Funciones» (`ui/mode_bar.py`). Un
    aviso que no cabe abajo se lee entero encima (`ui/long_message.py`).
  - **Comentarios** en lo resaltado, subrayado y dibujado: se guardan en `/Contents`, donde los
    buscan los demás lectores. Un globito, solo en la pantalla, dice que hay uno.
  - **«Aspecto»** de lo ya puesto (grosor, opacidad, línea, relleno, letra y tamaño) y «Hacer así
    los siguientes» (`arrange.look_of`, `ui/picked_look.py`). Las imágenes puestas se giran.
  - «Rotar → Girar otras páginas»: un tramo, o solo las pares o las impares
    (`ui/rotate_dialog.py`). El aviso de que un documento tiene capas se pulsa para verlas
    (`LongMessage.offer`).
  - El botón derecho enseña solo lo que se puede usar. Esc conserva lo que se estaba escribiendo;
    «Cancelar» lo descarta. Cambiar de modo suelta la herramienta que no está en la barra nueva.
  - Errores resueltos (síntoma → causa → arreglo):
    - Al pulsar Intro en la escala del plano, «1:50» pasaba a «1:20» y se medía mal → la ayuda de
      Qt para completar elegía la primera de la lista → `setCompleter(None)` en las cajas donde
      se escribe (escala, marca de agua, sello, nombre de campo).
    - Un comentario puesto en Adobe sobre un subrayado nuestro no se veía, y se perdía al cambiarle
      el color → solo se leía en las anotaciones ajenas → va en la orden (`comment`).
    - Escribiendo un texto, al coger otra herramienta se perdía su primer gesto → ese clic solo
      cerraba el texto → se cierra al coger la herramienta.
    - Un texto al pie de la página perdía sus últimas líneas → seguía por debajo de la hoja → sube
      lo justo (`arrange.raised`).
    - La ventana no cabía en un portátil de 768 de alto → la página de bienvenida no se
      desplazaba → va en una zona que se desplaza. La primera vez se abre maximizada.
    - AvPág no hacía nada al abrir un documento desde fuera → el teclado estaba en los botones →
      va a la página.
    - Los títulos en negrita no se distinguían en «Ver solo el texto» → no se miraba si la línea
      iba en negrita → `PageText.bold_lines`.
- **V.18**, organizar, imprimir y exportar (hilo «Auditar organizar, imprimir y exportar»):
  - Organizar (primera PR). Decisiones: «Extraer», «Eliminar», «Cambiar el tamaño» y «Partir»
    preguntan qué páginas (las elegidas en las miniaturas, la que se lee, todas o las que se
    escriban, `app/ui/pages_dialog.py`); al unir y al insertar se puede coger solo una parte de
    cada documento; insertar admite Word, Excel… y soltar archivos entre las miniaturas; unir,
    dividir o extraer algo pesado va en un proceso aparte, con progreso y «Cancelar», y si falla
    o se cancela no queda ningún archivo a medias.
  - Fallos arreglados, cada uno con su prueba:
    - Arrastrar una miniatura no hacía nada → `setMovement(Static)` cierra el interior de la
      lista a lo que se suelta → lo gestiona `ThumbnailList`, con una raya que dice dónde cae.
    - Dividir, extraer o dividir por tamaño un PDF con contraseña dejaba las partes abiertas →
      no se pasaba la contraseña → la llevan (casilla marcada de fábrica), y al unir se avisa de
      que el nuevo se abre sin ella, con el botón para ponérsela.
    - Al unir, dividir, extraer o insertar se perdían los enlaces a un sitio con nombre (los del
      índice del BOE) y los de páginas en otro orden → el motor los rehace a su manera → se
      copian tal como están escritos (`app/core/carried_links.py`).
    - Dividir por tamaño no respetaba las capas ocultas → no se le pasaban → ya sí.
    - Las pruebas en Linux salían «cancelled» en GitHub → pasaban de los 30 minutos del límite en
      una máquina lenta → 50 minutos, como en Windows.
  - Imprimir (segunda PR). Decisiones: se elige el papel (los que admite la impresora, los de
    diario primero), la orientación, «Encoger solo lo que no quepa» y el tanto por ciento, y un
    marco con varias páginas por hoja. El papel y las páginas no se recuerdan, porque dependen
    del documento. La vista previa enseña cada hoja, y sale de las mismas cuentas que lo impreso
    (`Layout` en `app/core/printing.py`), para que no puedan ser distintas. No hay bandeja ni
    calidad: eso queda en las propiedades de la impresora del sistema.
  - Recortar y numerar (misma PR). Decisiones: la parte que queda se marca en la propia página
    (`app/ui/crop_preview.py`), y se puede recortar solo las pares o las impares.
  - Más fallos arreglados:
    - Los números nuevos se escribían encima de los que traía el documento, sin decirlo → no se
      miraba lo que había debajo → avisa, y busca la distancia libre más cercana
      (`page_marks.PageLook`; mira unas pocas páginas, no todas, para ir rápido, y con el archivo
      leído en memoria: en Windows, un archivo abierto no se puede guardar encima).
    - Al volver a numerar, la muestra enseñaba también los números viejos → en la copia de la
      página no se sabe cuáles son nuestros → se quitan antes de copiarla.
    - Quien solo quería una marca de agua ponía también números → vienen marcados en otra pestaña
      → al marcar la marca de agua o el fondo se quitan, si nadie los ha pedido.
    - «Comparar»: la lista tapaba lo que marcaba → va debajo de los dos documentos (`QDockWidget`).
      Pedía siempre un archivo → ofrece los abiertos y las versiones guardadas. No miraba los
      cambios sin guardar → los guarda antes, preguntando. Al quitar un apartado numerado salía
      cambiado todo lo que venía detrás → el número de un apartado ya no sirve para emparejar.
    - «Preparar para enviar» dejaba dentro del PDF los números, textos o logotipos que se habían
      cambiado por otros → se guardan para poder deshacer → en esa copia se quitan
      (`page_marks.forget_the_old`).
    - «Exportar» el texto de un escaneado hacía un archivo vacío → no lo hace y dice qué hacer.
    - «De foto a PDF»: textos cortados en los botones, y Intro añadía fotos en vez de crear el PDF →
      dos filas, y `theme.enter_presses` dice qué botón pulsa Intro.
  - Numeración y restricciones (tercera PR). Decisiones: el número que el documento da a cada
    página (i, ii, iii…) va con ella, porque es el que lleva impreso: a las partes, al documento
    unido y a su nuevo sitio al moverla (`app/core/page_numbers.py`). Una hoja nueva entre medias
    no lleva número y no cambia el de las demás; al unir, un documento sin numeración sigue la
    cuenta. Lo que el autor no deja hacer (imprimir, copiar, cambiar) pasa a lo que sale de dividir,
    extraer y unir, con su misma contraseña de autor; si hay varios autores se suma lo que prohíbe
    cada uno, y entonces la contraseña de autor es una al azar (`combine.Limits`). Se avisa.
    - Se perdía la numeración al dividir o unir, y al deshacer una eliminación volvía cambiada → el
      motor la guarda por posición, no por página → se lee antes de cada cambio y se escribe después.
      Tras un cambio, «Página» volvía a 1, 2, 3 hasta reabrir → la ventana la olvidaba → se la
      vuelve a decir el proceso que dibuja.
    - Las partes de un PDF con restricciones salían sin ellas → se hacían en un documento nuevo →
      se hacen en el mismo, vaciado, que es la única forma de conservar su protección.
    - Una parte con contraseña salía en blanco (visto en las pruebas) → preguntar `needs_pass` a un
      documento ya abierto le cambia la clave al motor → se pregunta a otra copia del archivo.
- **V.18, editar y convertir** (hilo propio, 27/12/2026). Usado con ratón y teclado de verdad:
  - Al arrastrar una línea o un recuadro salía «Ha ocurrido un error» → el dibujo de lo que se
    mueve se llamaba con datos de más, y las pruebas arrastraban sin pintar → arreglado, y la
    prueba ahora pinta a mitad de camino. Regla: una prueba de arrastrar pinta la ventana.
  - Ctrl+S no hacía nada mientras se escribía el primer cambio (párrafo, nota, texto o campo)
    → «Guardar» solo se encendía con cambios ya hechos → también mientras se escribe
    (`PdfView.has_draft`).
    Cuenta también un cambio de letra, de lado o de sitio con las mismas palabras
    (`TextEditor.changed`); abrir un párrafo sin tocarlo no enciende nada.
  - Las pruebas de ventanas se cerraban de golpe alguna vez → una prueba que contesta «Cancelar»
    destruía la ventana con su ayudante trabajando → `conftest.window` lo para siempre antes.
  - Para escribir algo nuevo había que ir a otro modo → con «Editar texto», doble clic donde no
    hay nada escribe ahí (también en una casilla vacía), con la letra del texto de al lado.
  - Al mover una imagen de un PDF hecho con Word, LibreOffice o Chrome, desaparecía o salía
    cortada → esos programas la dibujan dentro de una ventana (`re W n`) que no se movía con
    ella → `page_images` la saca de las ventanas que la cortarían y respeta las que son un
    recorte de verdad (`_Window`, `_drawn_again`).
  - «Editar imágenes» solo tenía el botón derecho → una barra encima de la elegida
    (`ui/image_tool.py`): sustituir, girar, voltear, recortar, delante, detrás, copiar,
    guardar y borrar. Al arrastrar se ve la imagen, y sigue elegida después de cada cambio.
    El recorte es una ventana del propio PDF: la imagen sigue entera en el archivo, se puede
    volver a estirar y la ayuda lo avisa.
  - En las páginas giradas (`/Rotate`: apaisadas, enderezadas, giradas en Organizar) no se podía
    editar ni reemplazar, y el texto en vertical tampoco → `core/page_level.py` presta la página
    puesta derecha para esas palabras y al acabar la deja como estaba (una sola vuelta, aunque se
    cambie muchas veces). `PageParagraph.level` dice cuánto hay que girar la página y `turned`
    cómo se ve; lo que no está derecho en pantalla se escribe en el panel. Lo inclinado sigue
    sin poder editarse.
  - Una línea del BOE, al moverla, desaparecía → la misma causa que las imágenes: cada una va
    por una ventana de su tamaño → `page_shapes` la saca de esa ventana (`_cut_there`).
  - «Editar texto» con Ctrl+A soltaba la herramienta sin decir nada → ahora sigue en la mano y
    explica que hay que pulsar un párrafo. El tamaño «10,6» se leía «0,6» → casilla más ancha.
  - «Pasar a Word» comparado página a página con el original (LibreOffice). `core/page_dress.py`
    dice qué es cada dibujo para el texto: punto de una lista, subrayado o tachado, marcador,
    recuadro de un aviso, columna de color de un currículum, línea bajo un título. Lo que no es
    nada de eso sigue siendo un dibujo (un diagrama se queda como imagen).
    - Las viñetas y los números son listas de Word (`numbering.xml`). Un número suelto se deja
      escrito: puede no ser una lista.
    - Los avisos y la columna lateral van como tablas sin líneas (`Table.layout`): sangrías y
      sombreados de párrafo no aguantan listas dentro.
    - Dos celdas con textos muy juntos salían como una (también en PowerPoint y Excel) → los
      textos se partían por el hueco y no por la celda → las tablas se buscan antes que las líneas
      y `_split_line` corta en el borde. También las tablas con línea solo bajo cada fila.
    - Las columnas no se veían si solo estaban en parte de la página; ahora, y también tres o más.
    - Las páginas giradas (`/Rotate` o escritas de lado) se enderezan con `levelled` antes de leer.
    - Texto reconocido: cada línea salía de un tamaño → se calcula por su anchura y se iguala.
    - Entre párrafos queda la separación del original, y la página más llena manda en el margen.
  - Excel: un teléfono («600 123 456») salía como número → se deja como texto.
- **V.18, rellenar, firmar y proteger** (hilo aparte de la auditoría):
  - Al escribir en un campo, la letra se ve ya como va a quedar (tamaño, tipo, color y lado), con
    una letra en cada casilla si el campo las tiene (`ui/field_editor.CellsBox`). Tab selecciona lo
    que había; un clic pone el cursor donde se pulsa. Los desplegables enseñan su flecha y se
    abren con las teclas de flecha; en los que dejan escribir, el clic enseña todas las opciones.
  - Un campo sin nombre de verdad («Texto1», «undefined_2») se llama como lo que pone impreso al
    lado: así «Mis datos», «Rellenar en serie» y «Guardar los datos» lo entienden
    (`forms.says_nothing`, `form_detect.printed_label`).
  - «Crear formulario»: «Una casilla para cada letra» para el DNI, el código postal o una cuenta.
  - «Rellenar en serie»: se eligen las filas («2-5, 8», con el número que se ve en Excel), se ve
    cada una antes de crear y los importes y las fechas salen como en la tabla (`series.Table`).
  - Sellos: los de palabras (PAGADO, COPIA… o propios) llevan marco y color, y el sello o la firma
    se ven bajo el ratón antes de ponerlos. La fecha va en la misma imagen que la firma a mano,
    para que se muevan juntas (`my_signature.with_date`).
  - Certificado: un hueco de firma vacío dice «Firmar aquí» y se firma con un clic. Tras firmar se
    enseña la firma, en el mismo modo. En un documento cerrado por su firma, el aviso sale con el
    primer cambio, no al guardar.
  - Tapar datos: lo que queda negro y lo que se borra es lo mismo (`redaction._fitted`): una letra
    cogida a medias se tapa entera y una línea que la caja solo roza (menos de un tercio de su
    alto) se queda como estaba. Sobre una imagen o texto inclinado, la caja no se ajusta.
  - Errores resueltos (síntoma → causa → arreglo):
    - Lo escrito en un campo salía pequeño mientras se escribía → el estilo general de los cuadros
      de texto ganaba al tamaño pedido → el campo lleva su propio estilo.
    - Un importe que va a la derecha se iba a la izquierda al rellenarlo → el motor solo mira el
      lado (`/Q`) en la casilla, no en el campo de encima ni en el formulario → se copia antes.
    - Al rellenar deprisa, un campo recién escrito se veía vacío un momento → llegaba después una
      lectura hecha antes → lo recién escrito manda hasta que acaba el cambio (`PdfView._filled`).
    - Tab saltaba de lado a lado en una fila → dos campos de la misma fila nunca están a la misma
      altura exacta → las filas se forman por lo que se solapan.
    - Un hueco de firma sin firmar salía con una bandera naranja «SIGN», también al imprimir → la
      pinta el motor, no está en el PDF → `forms.without_sign_flags` al dibujar.
    - Tapar una línea vaciaba también la de debajo, sin taparla → el motor quita una letra si la caja
      toca el espacio que la rodea → las letras y lo negro se quitan en dos pasos, cada uno con su
      caja.
    - Al tapar una sola letra, el resto de la línea se movía a su sitio, debajo de lo negro → el motor
      olvida su ancho si no es la primera de su cadena → `pdf_content.letters_apart`.
    - «Guardar» y Ctrl+S no hacían nada mientras se escribía → el cambio aún estaba en el cuadro →
      cuenta desde la primera letra (`PdfView.has_draft`).
    - Esc no dejaba de firmar → el teclado seguía en el botón → al elegir una herramienta pasa a la
      página. Lo mismo con Ctrl+Z tras «Buscar y tapar».
    - Intro en «Rellenar en serie» pulsaba «Cambiar…» → el botón principal se elige antes de estar en
      la ventana → se elige después.
    - En otros idiomas, «Firmar varios» prometía «-signed» y guardaba «-firmado» → el nombre estaba
      fijo → `batch_signing.signed_copy_name` usa el del idioma.

## Después de la publicación y de la Fase 7
Tareas que se harán cuando estén terminadas R.5 (publicación) y la Fase 7.

| # | Tarea | Terminado cuando… | Estado |
|---|-------|-------------------|--------|
| P.1 | Medir el rendimiento con PDFs reales (decidido por Julen el 17/12/2026): con documentos de verdad (un PDF largo de apuntes como el «Tema 6», un BOE, un escaneado), medir cuánto tarda en abrirse el programa, cuánto en abrir cada PDF, cómo van los saltos de página y el dibujado al desplazarse, y cuánta memoria usa con PDFs muy grandes. Se arregla solo lo que se note de verdad al usarlo | Hay una tabla con las medidas y, si algo se notaba, el arreglo con las medidas de antes y después; si no sale nada notable, se apunta así y la tarea se cierra sin cambios | 🔶 fusionado (publicado en la 1.4.0): medido con PDF muy pesados en un ordenador limitado a la velocidad de uno viejo, y arreglado lo que se notaba (26/12/2026, antes de la Release por decisión de Julen). Falta medir en un portátil viejo de verdad |
| P.2 | Arreglos de la auditoría de Windows, Mac y Linux (pedida por Julen el 24/12/2026; diez fallos, todos con su prueba, en `tests/core/test_undo_after_saving.py`, `test_answers_travel.py`, `test_signature_check.py`, `test_journal.py`, `test_saving.py` y `tests/ui/test_changes_on_their_way.py`) | Quito una imagen de una página, guardo y pulso Deshacer: la página vuelve entera. Tapo un dato en una página numerada, guardo y no queda en el archivo | ✅ fusionado (PR 202 y 203, 24/12/2026). Va en la versión 1.4.0 (la 1.3.2 no se publicó aparte, decidido por Julen el 25/12/2026) |

Notas de P.1:
- La idea salió de una comparación pública de lectores de PDF (pdf-arena). Papiro
  ya dibuja las páginas con MuPDF, uno de los motores más rápidos, así que no se
  trata de ganar en una prueba de laboratorio, sino de encontrar esperas que se
  noten en el uso normal (abrir, saltar de página, desplazarse, memoria).
- Se mide en Windows, en el ordenador de Julen si se puede, y con los PDFs de
  `tests/ejemplos/` para que cualquiera pueda repetir las medidas. Ningún
  documento de nadie se sube al repositorio.
- Si no sale nada notable, se queda como está (decisión de Julen).
- **Cambio de idea (26/12/2026):** Julen avisa de que su ordenador es muy potente y mucha
  gente usará portátiles viejos y PDF más pesados. Se midió en Linux dejando al programa
  0,6 de un núcleo, con PDF inventados (no están en el repositorio por su tamaño):

  | Qué | Antes | Después |
  |---|---|---|
  | Abrir el programa | 1,64 s | 1,30 s |
  | Abrir un formulario de 2.400 campos | 2,22 s | 0,60 s |
  | Abrir un libro de 3.000 páginas | 0,89 s | igual |
  | Saltar a otra página del libro | 0,2 s o menos | igual |
  | Buscar en las 3.000 páginas (el primer resultado sale al momento) | 11,5 s | igual; la segunda vez, 0,7 s |
  | Abrir un escaneado de 443 MB / saltar de página | 1,1 s / 0,5 s | igual |
  | Saltar a un plano de 120.000 líneas por página | 5,3 s | 4,15 s |

- **Qué se cambió:** la firma con certificado se carga al usarla y no al abrir el programa
  (`core/signing_base.py`); los campos de los formularios se leen página a página después
  de dibujar; una página muy cargada se dibuja a tiras y se deja a medias si ya no se mira
  (`render_service.render_in_strips`); la memoria que se usa para ir más rápido depende de
  la que tenga el ordenador (`core/computer.py`).
- **Lo que no baja:** una página con más de cien mil líneas tarda unos 2 s en ese ordenador;
  es lo que tarda el motor.

Notas de P.2 (síntoma → causa → arreglo):
- **Página en blanco** al deshacer un cambio de imagen ya guardado → la orden solo
  recordaba el número del contenido viejo, que al guardar desaparece → guarda el
  contenido (`page_images.ChangeImage.streams`).
- **«Comprobar firmas» daba por buena** una imagen o un texto cambiados después de
  firmar → solo se comparaban las órdenes de dibujo de la página → se compara
  también todo lo que dibujan (`signature_check._SameDrawing`).
- **Lo tapado seguía dentro del PDF** si la página tenía numeración, marca de agua o
  texto reconocido otra vez → la página guarda cómo era antes para poder deshacerlo →
  «Tapar datos» lo quita (`redaction._forget_how_it_was`). Los PDF tapados así con la
  1.3.1 o anteriores hay que taparlos de nuevo desde el original.
- **Deshacer fallaba** después de deshacer «Tapar datos», «Corregir texto» o «Eliminar
  páginas» → la página volvía como una copia nueva, sin las marcas del programa → al
  tapar y corregir sigue siendo la misma página, y las marcas viajan con la copia
  (`page_orders._keys_packed`, `_become`). También volvían mal los enlaces de las
  páginas giradas.
- **Un cambio recién hecho se perdía** al cerrar o guardar → no se contaban los que
  aún no había contestado el proceso ayudante → `PdfView.unsaved`.
- **Una página se eliminaba dos veces** tras un corte justo al guardar → el diario no
  sabía que el archivo ya tenía el cambio → un «sello» junto al diario
  (`journal.write_seal`), y el documento guardado se lee antes de ponerlo en su sitio.
- **Guardar a través de un enlace** (Mac y Linux) lo convertía en un archivo →
  `disk.real_file`. **Nombres larguísimos** → nombre temporal corto (`disk.beside`).
- **Rehacer el borrado de una nota de otro programa fallaba** si la página se había
  vuelto a poner desde una copia (deshacer «Tapar datos», rehacer páginas añadidas) →
  la nota se buscaba por su número, que en la copia es otro → si no está, se busca la
  que dice exactamente lo mismo (`foreign._on_the_page`). Las respuestas a una
  respuesta se van también con la nota.
- **Se perdían las respuestas a las notas y sus ventanitas** (las de Adobe, por ejemplo)
  al deshacer «Tapar datos», «Corregir texto» o «Eliminar páginas», al duplicar o
  añadir páginas y al unir o dividir PDF → el motor no las copia, y además las
  desata en el documento del que copia → `page_orders.copy_pages`, que se usa
  siempre en lugar de `insert_pdf`.

## Ideas para más adelante
- **«Editar texto» en el móvil** (pedido por Julen el 24/12/2026): la versión de móvil
  tiene que llevar también esta función. El motor (`core/paragraphs.py`) sirve tal cual;
  la interfaz hay que pensarla para el dedo (elegir el párrafo con un toque, escribir con
  el teclado en pantalla sin taparlo).
- **Lo nuevo de H.1 a H.15, también en el móvil** (Julen, 24/12/2026): la lógica está en
  `core/` y sirve tal cual; falta la interfaz para el dedo.
- **Móvil (Android e iPhone) y tableta: proyecto propio, después de Mac y
  Linux** (decidido con Julen el 29/11/2026). No es «la misma aplicación en
  pequeño»: la pantalla, el dedo, cómo se guardan los archivos y las tiendas
  de aplicaciones (Google Play, App Store; en iPhone la cuenta de Apple es
  obligatoria) cambian mucho. Se reutilizaría lo que se pueda de `core/`
  (buscador, anotaciones, firmas, guardado seguro) y se haría una interfaz
  nueva pensada para el móvil. Se planificará aparte cuando llegue el momento.
  - **Rápido y fluido ante todo, también en móviles modestos** (pedido por
    Julen el 18/12/2026): en el móvil se valorará mucho, sobre todo en
    teléfonos de gama media o con unos años, donde muchas aplicaciones tardan
    en abrir. Es un requisito de esa fase, no un extra: abrir la aplicación y
    un PDF al momento, desplazarse y hacer zoom sin tirones, poco consumo de
    memoria y batería, y nada pesado al arrancar (cada pieza se carga cuando
    hace falta). Al planificar la fase se eligen la tecnología y el diseño
    pensando en esto, y se fijan cifras concretas de tiempo (abrir la
    aplicación, abrir un PDF grande, pasar páginas) que hay que cumplir.
    **Criterio de terminado:** esas cifras se miden en al menos un móvil
    Android modesto (gama media o de varios años, como un Samsung no nuevo) y
    un iPhone no reciente, con los PDFs de `tests/ejemplos/` (también uno de
    cientos de páginas y uno escaneado); si no se cumplen, la fase no está
    terminada.

- **Botón "Traducir"** (idea de Julen, 16/11/2026): pasó a la tarea R.11 el
  01/12/2026, con la excepción a «Sin IA» que aceptó Julen.
