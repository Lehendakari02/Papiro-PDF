# Pruebas que quedan por hacer

Esta lista sustituye a las de las fases 0 a 4 y a la de las mejoras. Solo
quedan las pruebas que **no** se hicieron el 23/11/2026, cuando Claude probó
la versión 0.7.0 en el ordenador de Julen (resultados en `PLAN.md`, apartado
«Pruebas con Adobe»). Las de la Fase 5 siguen en `docs/pruebas-fase-5.md`.

Casi todo lo que queda necesita algo que Claude no puede hacer: el lápiz o la
pantalla táctil, NVDA, el DNIe, escribir un PIN o una contraseña, cerrar el
programa a la fuerza, Edge, Word, papel, o tus propios datos. Cada paso: lo
que haces → lo que debe pasar.

## Revisión final de Windows (30/11/2026): lo que puede hacer Claude

**Hechas por Claude el 01/12/2026** con la versión 1.1.0 (resultados en
`PLAN.md`, tarea R.4). La 8 también: un PDF firmado con tu certificado FNMT
desde Lector-PDF da «Firma válida» en VALIDe (01/12/2026).

Julen da acceso a su ordenador y Claude lo hace con el programa instalado (la
versión que salga de la revisión). Los archivos de prueba los copia Claude en
una carpeta propia de Descargas y los borra al acabar. Cada paso: lo que se
hace → lo que debe pasar.

1. **Archivos raros** (A1–A3): abrir una foto, un PNG y una página web con
   nombre `.pdf` → aviso «no es un PDF» (o se abre como imagen, con el hilo de
   Word), nunca se cierra el programa; un PDF con la lista de adjuntos dañada
   → se abre al momento; un PDF cortado que se puede reparar → se abre; uno
   vacío → aviso. El programa sigue abierto con las demás pestañas.
2. **Word con nombre de PDF** (tu caso de la academia) y los formatos del hilo
   de Word, cuando esté unido.
3. **Carpetas de red y rutas largas:** abrir, anotar y guardar un PDF por
   `\\localhost\...` y uno dentro de carpetas con una ruta de más de 260
   letras → todo funciona como en el escritorio.
4. **Barras en tu pantalla:** en cada modo se ve qué botones quedan detrás de
   la flecha (Leer: ninguno).
5. **Adjuntos** (O.11): «Abrir» un Word adjunto → Word lo abre en «Vista
   protegida» (marca de internet); un `.exe` adjunto no se abre, solo se
   guarda con aviso.
6. **Rellenar en serie desde Excel** (O.10): una tabla con un código postal
   «08001» → los PDF dicen «08001».
7. **Oficina, una vez cada una:** formulario XFA (franja y «Abrir en Adobe
   Reader» si está), factura con totales (O.2), perfiles de Mis datos (O.4),
   sello de empresa y «Recibido» numerado (O.5), reconocer un escaneo en
   inglés (O.6), números y «COPIA» (O.9) y preparar para enviar (O.7) → todo
   se ve igual en Edge.
8. **VALIDe:** subir a valide.redsara.es un PDF de prueba firmado con tu
   certificado (solo con tu permiso: el documento sale del ordenador) → válido.

9. **Mejoras de la revisión** (R.3), una vez cada una y abriendo el resultado
   en Edge: dos páginas y Av Pág; imprimir 4 por hoja y en folleto a «Microsoft
   Print to PDF»; recortar márgenes blancos; sustituir, duplicar, copiar y pegar
   páginas entre pestañas; intercalar caras; quitar páginas en blanco; pasar a
   A4; mover, agrandar, quitar y sustituir un logotipo; y Ctrl+Z de cada una
   → todo se ve igual en Edge y Deshacer lo deja como estaba.

10. **Copia sin anotaciones** (R.3o): en un temario con subrayados, notas, un
    dibujo, un margen y una hoja de rayas, «Anotaciones» → «Copia sin
    anotaciones» → la copia se abre en Edge sin nada de eso y con el mismo
    número y tamaño de páginas; el temario original sigue con todo.

## Revisión final de Windows: lo que necesita tus manos

1. **Escanear** (O.8) con tu escáner o multifunción, si tienes: 5 hojas
   seguidas → un PDF en el que se puede buscar.
2. **Imprimir** de verdad en tu impresora: por las dos caras, en blanco y
   negro y un folleto doblado por la mitad.
3. Lo que ya estaba abajo: PIN y contraseñas, DNIe, lápiz y pantalla táctil,
   NVDA y cerrar a la fuerza.

## Lo que ya está probado (no hace falta repetirlo)

Abrir, girar la vista, pantalla completa, ir a una página, índice y
miniaturas, buscador (tildes, ñ, mayúsculas, «fi», vista girada), copiar
texto, pestañas, modo lectura, Ctrl+K, la ventana de imprimir y sus avisos,
aviso de versiones y actualizar con un clic, Acerca de, volver a las pestañas
al abrir, Guardar y avisos al guardar (archivo abierto en Adobe, PDF firmado),
saltar a un artículo, marcadores, modo repaso, ver al lado, exportar resumen
en PDF, versiones anteriores, enlaces entre documentos, zoom al 600 %, cursor
de lectura con el teclado, lista de teclas, y todo lo que se mira en Adobe
(anotaciones, colores, formas, sellos, márgenes, hojas, OCR, formulario,
letras de otros idiomas, firmas con certificado: hueco, invisible, sello de
tiempo, varias a la vez, PDF protegido, anotar un PDF firmado).

## Con tus manos (ratón y teclado)

1. **Resaltar con el rotulador en la mano:** Anotar → Resaltar sin nada
   seleccionado → cada frase que selecciones queda resaltada; doble clic
   resalta una palabra; Esc suelta el rotulador.
2. **Colores:** la flechita de Resaltar → otro color, «Más colores…» y
   opacidad al 40 % → se ven al momento; al cerrar y abrir cada herramienta
   sigue con su color.
3. **Deshacer hasta como estaba guardado** (arreglado el 23/11): resalta algo
   y pulsa Ctrl+Z → abajo vuelve a poner «Guardado», la pestaña pierde el ● y
   al cerrarla no pregunta.
4. **Notas y textos:** Nota → clic → escribe con ñ y tildes → se lee al pasar
   el ratón; clic para cambiarla; Borrar y Ctrl+Z la devuelve. Texto → clic →
   escribe dos líneas, A+, N y rojo → al hacer clic fuera se queda igual.
   `->` se convierte en →; el botón «→ ✓» pone símbolos.
5. **Dibujar, formas y borrador:** dibuja, cambia color y grosor, haz una
   flecha, un recuadro con relleno claro, un rombo con línea discontinua y una
   llave; Mayús deja la línea recta. El borrador quita un trazo entero.
6. **Elegir y mover:** sin herramienta, clic en una forma → tiradores;
   arrastra, cambia el tamaño, flechas del teclado, Supr, Ctrl+D, Ctrl+C y
   Ctrl+V (también en otro PDF). Clic en un resaltado → barra de colores para
   cambiarle el color.
7. **Favoritas:** guarda «Dibujar · rojo · grueso» en favoritas; úsala,
   cámbiale el nombre, muévela y quítala; al cerrar y abrir siguen.
8. **Ocultar anotaciones** (tecla O): la página queda limpia y al imprimir la
   casilla «Con las anotaciones» sale sin marcar.
9. **Una tecla para cada herramienta:** D dibujar, B borrador, R, S, T, N, X,
   F; 1 y 2 cogen las favoritas; escribiendo en el buscador las letras no
   cogen nada.
10. **Elegir otra tecla:** Ajustes → Teclado → doble clic en «Subrayar» → U →
    funciona; «Restablecer todas» lo deja como estaba. Ctrl++ y Ctrl+−
    acercan y alejan.
11. **Hoja en blanco:** Insertar hoja → Cuadriculada y De rayas; haz un
    esquema; Ctrl+Z quita el esquema y luego la hoja.
12. **Márgenes:** Añadir margen a la izquierda y abajo, en todas las páginas;
    el subrayado se va con el texto; Deshacer lo quita.
13. **Panel de anotaciones** (F4 → Anotaciones): filtra por color; un clic
    lleva a cada una; cambia solo al resaltar o borrar.
14. **Nombres para tus colores:** clic derecho en el amarillo → «Ponerle
    nombre…» → sale en el panel y en el resumen; «Quitarle el nombre».
15. **Volver a como estaba al abrirlo** (Archivo): quita todo de una vez;
    Ctrl+Y lo devuelve uno a uno.
16. **Recuperar cambios descartados:** resalta, cierra la pestaña → No
    guardar → Archivo → Recuperar cambios descartados → vuelven.
17. **Ajustes → Guardado:** «Guardar siempre», «No guardar nunca sin que lo
    pida» y «Guardar solo mientras trabajo» (10 segundos) hacen lo que dicen;
    al acabar, déjalo en «Preguntar» y sin guardar solo.
18. **Otro programa cambia el archivo** mientras está abierto (gíralo en Edge
    y guarda) → al guardar aquí avisa.
19. **Adjunto de correo** abierto sin descargar → al guardar ofrece guardarlo
    en una carpeta tuya.
20. **Carpeta de documentos:** elige la carpeta de tus documentos → salen en orden
    («Tema 2» antes que «Tema 10»), con leído, subrayados y repaso; «Buscar en
    todos los documentos» y doble clic en un resultado; se acuerda de la carpeta.
21. **Crear un enlace** desde un tema: selecciona «artículo 14», clic derecho
    → Enlazar a… → la ley → `art. 14` → «Enlazar aquí»; mueve la ley de
    carpeta y comprueba «Documento no encontrado» y «¿Dónde está ahora?…».
22. **Escaneados:** abre un escaneado sin texto → franja «Reconocer texto» →
    progreso, Cancelar, buscar y subrayar después; «Volver a reconocer texto»
    con `tests/ejemplos/ocr-malo.pdf` y la búsqueda «Aproximada, para
    escaneados».
23. **Ventana** (arreglado el 23/11): maximiza el programa, ciérralo y ábrelo
    → vuelve maximizado. Con otro tamaño, vuelve con ese tamaño y en su sitio.
24. **Imprimir de verdad:** una página, `1-3, 7`, por las dos caras, en blanco
    y negro y con una página apaisada; Cancelar a medias para.
25. **Barra que se desliza:** estrecha la ventana en Anotar → las
    herramientas siguen en una fila, con una flecha a cada lado; cada clic
    desliza, mantenerla pulsada sigue deslizando, la rueda del ratón también;
    con la ventana ancha no salen flechas.
26. **PDF dañado o que no es PDF:** cambia la extensión de una foto a `.pdf`
    → avisa y el programa sigue abierto.
27. **Copiar informe de error** (Ayuda): se pega en el Bloc de notas sin tu
    nombre de usuario.

## Editar texto (Fase 6, tareas 6.1 y 6.2)

Con una copia de un PDF hecho con Word (un contrato, un tema) y con el BOE:

1. **Escribir:** Organizar → «Editar texto» → cada párrafo sale con un marco. Haz clic
   en uno, añade una frase larga y pulsa «Hecho» → se ve como si siempre hubiera
   estado ahí (misma letra, tamaño y color) y lo de debajo baja.
2. **Borrar:** clic en un párrafo → «Borrar» → desaparece y lo de debajo sube.
3. **Mover:** arrastra un párrafo a otro sitio de la página → se queda ahí.
4. **Una tabla:** escribe en una casilla algo que no quepa en una línea → la fila crece
   y el resto de la tabla baja.
5. **Formato:** clic en un título → A+ dos veces y «N» → sale más grande y en negrita, y
   lo de debajo baja. Selecciona unas palabras y ponlas en rojo → solo cambian esas.
   Con la segunda fila de la barra: céntralo, justifícalo y separa sus líneas; con la
   primera, elige otro tipo de letra de la lista y subráyalo → al guardar queda igual.
6. **Una letra que el documento no usa** (por ejemplo una «Ñ» o una «Q» mayúscula) →
   abajo dice qué letra de Windows ha usado; ¿se nota?
7. **No cabe:** pega un texto larguísimo → dice que no cabe, no cambia nada y el texto
   sigue ahí para acortarlo.
8. **Deshacer, guardar y Edge:** Ctrl+Z lo devuelve; vuelve a cambiarlo, guarda y abre
   el PDF en Edge y en Adobe → se ve igual, se puede buscar y copiar en su orden.
9. **Escaneado:** en una página escaneada dice que es una foto y recomienda «Pasar a Word».

## Revisión de las Fases 5 y 6 (tarea 6.1b)

1. **Buscar y tapar:** en un PDF donde salga tu nombre varias veces (en
   mayúsculas y en minúsculas), Organizar → flecha de «Tapar datos» → «Buscar y
   tapar en todo el documento…» → escríbelo sin tildes → desaparece en todas
   partes. Guarda con «Guardar como» y busca el nombre con Ctrl+F en Edge →
   no lo encuentra.
2. **Foto del móvil:** pasa al ordenador una foto vertical hecha con el móvil →
   Organizar → «Insertar páginas» → elige la foto → la página sale derecha y
   ocupando la hoja.
3. **Editar una palabra con enlace:** en un tema con un enlace a la ley sobre
   una palabra, corrige esa palabra → el enlace sigue funcionando.
4. **Extraer páginas con enlaces:** extrae unas páginas del BOE cuyo índice
   tenga enlaces a artículos de esas mismas páginas → en el documento nuevo los
   enlaces siguen llevando a su artículo.

## Formularios y firma a mano (con tus datos)

1. **Rellenar** un formulario oficial: Tab y Mayús+Tab, casillas, opciones
   Sí/No (solo una marcada, también en Adobe y Edge), desplegables con
   nombres, Ctrl+Intro en un campo de varias líneas, Ctrl+Z.
2. **Escribir en un PDF sin campos** (Rellenar y firmar → Escribir).
3. **Mis datos:** guárdalos una vez y usa «Rellenar el formulario con mis
   datos» en formularios reales; dime qué campos no reconoce.
4. **Sellos:** ✓, ✗, ●, fecha de hoy, Recibido y un sello propio.
5. **Tu firma y tus iniciales:** dibujada, escrita y desde una foto (también
   en vertical); firmar con un clic, la fecha encima si va abajo del todo,
   iniciales en todas las páginas; Ctrl+S propone «-firmado».
6. **Firma visible** (arreglado el 23/11): ponla encima de texto → el recuadro
   es blanco y se lee bien, aquí y en Adobe.

7. **Preparar para enviar** (tarea O.7): rellena un formulario oficial,
   guárdalo → Organizar → «Preparar para enviar» → la ventana dice los campos
   y los datos ocultos que tiene → «Preparar» → sale
   «nombre_para_enviar.pdf» junto al original. Ábrelo en Adobe: lo rellenado
   se ve igual y ya no se puede cambiar; Archivo → Propiedades no dice autor.
   Súbelo a una sede (o adjúntalo a un correo) → lo acepta a la primera.

8. **Números y marca de agua** (tarea O.9): abre un contrato → Organizar →
   «Números y marca de agua» → deja «Página 1 de 12» abajo, escribe arriba
   «Contrato de alquiler», marca «Poner una marca de agua» con «COPIA» → a
   la derecha se ve cómo queda → «Poner» → Guardar. Ábrelo en Adobe y en
   Edge: números, encabezado y «COPIA» en diagonal, iguales; imprímelo y
   salen. Vuelve a la ventana → «Quitar los que hay» → desaparecen.

## Firma con certificado (con tu PIN o contraseña)

1. **Archivo .p12/.pfx:** Firmar con certificado → «Usar un archivo .p12 o
   .pfx…» → contraseña → válido en VALIDe; contraseña mala → no firma.
2. **Cancelar el PIN** de Windows → «Firma cancelada» y no se crea nada.
3. **DNIe** con lector de tarjetas: sale con la marca «DNIe»; firma una y
   varias (¿cuántas veces pide el PIN?); sin tarjeta → «Mete la tarjeta».
4. **PDF con contraseña:** se abre con ella y el firmado la sigue pidiendo.
5. **Sin internet y con sello de tiempo** → ofrece «Firmar sin sello de
   tiempo».
6. **VALIDe** (valide.redsara.es): sube un firmado por el programa.

## Cerrar a la fuerza (Administrador de tareas)

1. Resalta, escribe una nota a medias o pon una hoja, **sin guardar**, y
   Finalizar tarea → al abrir ofrece recuperarlo todo, en su página.
2. «Ahora no» → luego está en Archivo → Recuperar cambios descartados.
3. A mitad de «Reconocer texto» → al volver a pulsarlo, avanza rápido.

## Lápiz y pantalla táctil (Surface o tableta)

Arrastrar y pellizcar, mantener el dedo para seleccionar o para el menú,
dibujar con presión, apoyar la palma sin pintar, goma y botón del lápiz,
Ajustes → Lápiz y dedo, y pellizcar en el panel táctil de un portátil.

## NVDA (lector de pantalla)

Con NVDA el cursor de lectura se enciende solo: lee «Página 1 de 39», línea a
línea, palabra a palabra y todo seguido; en un escaneado avisa de que no hay
texto.

## Memoria y pestañas dormidas

Abre 15 o 20 PDF, pon «Dormir las pestañas» en 5 minutos y mira en el
Administrador de tareas que baja la memoria; al volver a una pestaña aparece
al momento y lo escrito sin guardar sigue ahí. Déjalo en 15 minutos.

## Instalar, portátil y Windows

1. **Portátil:** se descomprime, abre sin instalar y crea su carpeta `datos`;
   al actualizarla la conserva.
2. **«Abrir con» y doble clic:** con el programa abierto, otro PDF entra como
   pestaña nueva; tres PDF a la vez quedan en una sola ventana.
3. **Pantalla al 125 % o 150 %:** todo nítido y del tamaño adecuado.
4. **Edge:** lo que se mira en Adobe debería verse igual en Edge (marcas,
   notas, formas, textos, hojas, márgenes, sellos y firmas).
5. **Exportar resumen a Word:** se abre en Word, con colores, y se puede
   editar.

## Corrector ortográfico (R.3q, 01/12/2026)

Lo puede hacer Claude en tu ordenador. Cada paso: lo que haces → lo que debe
pasar.

1. Anotar → Texto, clic en la página y escribir «El artculo de la Constitucion
   dice» → al pulsar espacio tras «artculo» sale con línea roja ondulada; la
   palabra que estás escribiendo no se marca hasta que acabas.
2. Botón derecho sobre «artculo» → arriba sale «artículo» en negrita; al
   elegirla se cambia. «Constitucion» ofrece «Constitución».
3. Escribir «Lehendakari», botón derecho → «Añadir al diccionario» → deja de
   estar en rojo, también en otros textos. Ajustes → Ortografía →
   «Mis palabras…» la lista y «Quitar» la quita.
4. Un texto en inglés («The bill of lading says») → sin rojo con «Español o
   inglés»; con «Solo español», todo en rojo.
5. Lo mismo en una nota adhesiva, en un campo de un formulario (de una línea y
   de varias) y en «Editar texto» → la línea roja sale en todos.
6. Ajustes → quitar «Marcar las faltas mientras escribo» → desaparecen las
   líneas al momento.
7. Siglas («BOE», «DNI»), «art. 14» y un correo electrónico → no se marcan.

## Tus textos como parte del documento (R.3r, 01/12/2026)

1. Anotar → Texto, escribir «Mis apuntes del artículo 14» y dejarlo. Coger
   Resaltar y hacer doble clic en «apuntes» → se resalta en amarillo dentro
   del texto (el texto no se mueve ni se abre). Ctrl+Z lo quita.
2. Con Subrayar en la mano, arrastrar sobre «artículo 14» → subrayado.
3. Doble clic en el texto para abrirlo, seleccionar «Mis» y pulsar «ab», «S» y
   «T» de su barra → resaltado, subrayado y tachado; pulsar «T» otra vez lo
   quita. Escribir algo delante → las marcas siguen en sus palabras.
4. Mover el texto, hacerlo más grande o más estrecho → las marcas van con él.
5. Ctrl+F «apuntes» → lo encuentra.
6. Guardar y abrir en Edge y en Adobe → las marcas se ven igual.


## Pasar a Word (R.8, 06/12/2026)

1. Abrir un tema del BOE → Organizar → Convertir → «Pasar a Word» → Todas →
   Exportar → se abre en Word. Los artículos son párrafos enteros (no una
   línea cada uno), los títulos salen en el panel de navegación (Vista → Panel
   de navegación) y el encabezado del BOE está una vez, con el número de página.
2. Escribir una frase en medio de un párrafo → el resto se mueve solo, sin
   saltos raros.
3. Un PDF con una tabla con líneas → en Word es una tabla (se puede añadir una
   fila con Tab en la última celda).
4. Un contrato a dos columnas → dos columnas en Word.
5. Un tema con subrayados tuyos → en Word siguen resaltados. Con la casilla
   «Con mis subrayados…» quitada, no.
6. Un escaneado sin reconocer → aviso «van como imagen»; tras «Reconocer
   texto», sale el texto.
7. Abrir el .docx también en LibreOffice Writer → se ve igual.


## Crear formulario (R.9, 06/12/2026)

1. Abrir un impreso sin campos (una solicitud del ayuntamiento, por ejemplo) →
   Rellenar y firmar → «Crear formulario» → sale la barra arriba y, en unos
   segundos, un campo en cada línea, recuadro y casilla, con el nombre de lo
   que pone al lado. Quitar los que sobren con Supr; Deshacer los quita todos.
2. Elegir «Texto» y hacer clic junto a «Nombre:» → campo «Nombre». Arrastrarlo,
   tirar de una esquina, Intro → cambiar el nombre y marcar «Obligatorio».
3. Poner dos «Opción» seguidas → solo se puede marcar una. Una «Fecha» y una
   «Firma».
4. «Probar» → rellenarlo; guardar. Abrirlo en Adobe Reader y en Edge → se
   rellena igual, Tab va en orden, la fecha pide el formato y la firma deja
   firmar con certificado.
5. Un impreso escaneado: «Reconocer texto» y luego «Crear formulario» → los
   campos salen en las líneas y con nombre.


## Enviar por correo (R.10, 06/12/2026)

1. Con Outlook (o Thunderbird) instalado: abrir un PDF → Leer → «Correo» → se
   abre un correo nuevo con el PDF adjunto y su nombre de asunto. El programa
   sigue funcionando mientras el correo está abierto. Cerrar el correo sin
   enviarlo → no sale ningún aviso.
2. Subrayar algo y, sin guardar, «Correo» → pregunta «Guardar y seguir»; el
   PDF adjunto lleva el subrayado.
3. Ajustes → General → Enviar por correo → «Gmail, en el navegador» →
   «Correo» → se abre Gmail con un correo nuevo y la carpeta con el PDF
   marcado; arrastrarlo al correo → se adjunta.
4. Un PDF de más de 20 MB (un escaneado en color) → ofrece «Enviar una copia
   más ligera»: el adjunto ocupa menos y el PDF original no cambia.
5. Con el Outlook nuevo: si no adjunta el PDF, dice que no ha podido y ofrece
   el navegador.


## Traducir (R.11, 07/12/2026)

1. Abrir un PDF en inglés → Leer → «Traducir» → sale el panel a la derecha y
   pide descargar el idioma (unos 80 MB). «Descargar» → al terminar sale la
   página traducida al español y dice «Página 1: Inglés (detectado) →
   Español».
2. Desconectar el wifi → pasar de página → se traduce la nueva sin internet.
3. Seleccionar un párrafo → clic derecho → «Traducir» → solo ese trozo.
4. En «A» elegir Gallego → descarga el otro idioma y lo traduce pasando por
   el español.
5. Un PDF escaneado → «Traducir» → ofrece «Reconocer texto».
6. Ajustes → General → Traducir → aparecen los idiomas descargados con lo que
   ocupan; «Borrar el idioma» los quita.
7. Comprobar que el programa va igual de rápido al abrir que antes (el motor
   solo se carga al traducir) y cuánto tarda en traducir una página llena en
   tu ordenador.


## Resultados de Claude en tu ordenador con la 1.2.0 (07/12/2026)

Hecho por Claude controlando tu Windows. Lo que queda para ti va al final.

- **Pasar a Word:** BOE de 39 páginas → Word: artículos en párrafos enteros, títulos
  en el panel de navegación, encabezado una vez y «Página N» abajo ✅. Tabla con
  líneas → tabla de Word, Tab en la última celda añade fila ✅. Contrato a dos
  columnas → dos columnas ✅ (el título iba dentro de la columna izquierda:
  arreglado, R.16a). Subrayado tuyo → resaltado en Word ✅. Escaneado → va como
  imagen ✅ (el aviso solo salía abajo, tapado por Word: ahora sale en una ventana,
  R.16a). Preámbulo del BOE partido en sitios raros: arreglado (R.16a).
- **Crear formulario:** impreso sin campos → 11 campos solos con su nombre
  (5 líneas, 3 casillas, Observaciones, Fecha y Firma) ✅; Probar, Tab en orden,
  casilla y Guardar ✅; el PDF guardado es un formulario estándar (comprobado por
  dentro) ✅.
- **Enviar por correo:** tu Outlook 2016 no tiene cuenta → el programa lo detecta y
  ofrece escribir en Gmail; abre Gmail y la carpeta con el PDF marcado ✅.
- **Traducir:** escaneado en inglés → ofrece «Reconocer texto» ✅; descarga del
  idioma (78,7 MB) en segundos y traduce ✅; pasar de página traduce la nueva ✅;
  «Traducir» con clic derecho sobre una selección ✅; Gallego (47 MB más, pasando por
  el español) ✅; Ajustes → Traducir lista lo que ocupa y «Borrar el idioma» lo quita
  ✅. Detalles para la semana que viene: R.16 (b) y (c).
- **Idiomas:** euskera puesto y quitado con «Reiniciar ahora», vuelven las pestañas ✅.
- **Corrector:** línea roja en «artculo» y «Constitucion», «BOE» y «DNI» sin marcar,
  clic derecho propone «artículo» ✅. Resaltar dentro de tu propio texto ✅.
- **No probado con la 1.2.0:** R.14 y R.15 (llegan en la siguiente versión).

Para ti (necesita tus manos o tu programa):
1. El formulario creado, abierto en **Adobe Reader y en Edge**: se rellena igual, la
   fecha pide el formato y la firma deja firmar (paso 4 de «Crear formulario»).
2. **Traducir sin internet** (paso 2 de «Traducir»): desconectar el wifi y pasar de
   página.
3. **Correo con Outlook con cuenta** o Thunderbird, si algún día lo usas.

## Resultados de Claude en tu ordenador con la 1.3.0 (15/12/2026)

- **Actualizar ahora:** de la 1.2.0 a la 1.3.0 con un clic; volvieron tus pestañas
  y la página ✅ («Acerca de» dice 1.3.0).
- **Ctrl+K «ajustes»:** sale Ajustes (Menú Archivo) e Intro lo abre ✅. Salía sin
  icono: ahora tiene uno (R.18).
- **Ajustes:** cabe en la pantalla, cada pestaña se desplaza y «Cerrar» se ve ✅.
- **Abrir recientes:** 1…10 y el 11.º con su número ✅.
- **Traducir tras «Reconocer texto»:** la traducción sale sola y por párrafos ✅.
  Una mota del escaneado leída como «:» en su propia línea aún partía una frase y
  una «z» suelta salía traducida: arreglado (R.18).
- **Pasar a Word** (BOE, páginas 1 a 5): el preámbulo en sus párrafos ✅.
- **Resaltar y Guardar** en una copia ✅.

Hecho por ti (15/12/2026): carpeta de prueba borrada; un formulario creado con
Papiro se rellena en **Edge**, Tab en orden, una sola opción a la vez y se guarda ✅.
Queda, cuando lo uses: **Traducir sin internet** (si falla, avisas). Adobe Reader no
lo tienes instalado: Edge basta, el formulario es estándar.
