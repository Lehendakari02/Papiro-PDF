# Instrucciones del proyecto: Papiro PDF

Antes de empezar, lee el `CLAUDE.md` del repositorio privado `Lehendakari02/bitacora` (las reglas comunes de todos
los proyectos de Julen) y síguelas. Si no está en la sesión, pide acceso a él. En el ordenador de Julen está al lado
de este repositorio, en `C:\Proyectos\bitacora`. Donde las dos digan cosas distintas, aquí manda este archivo.
Al terminar cada tarea, sin que Julen lo pida, haz el cierre de sesión de `instrucciones-proyectos.md` de la bitácora
y enséñalo en tu último mensaje. Aquí `PLAN.md` hace de `pendientes.md`, y las PR y las versiones, de historial.

## 1. Qué es y para quién
**Nombre: Papiro PDF** («Papiro PDF: editor de PDF gratuito»). Se llamó Lector-PDF
hasta la versión 1.1.1; Julen decidió el cambio el 06/12/2026 porque ya es un editor
completo y un nombre propio se distingue al buscarlo y al recomendarlo. Al escribir:
«Papiro PDF» en lo que se lee y `Papiro-PDF` en nombres de archivo, carpetas y en
el repositorio (`Lehendakari02/Papiro-PDF`, `Papiro-PDF.exe`,
`%LOCALAPPDATA%\Papiro-PDF`). **No se renombran nunca** las marcas internas que
el programa guarda dentro de los PDF (`/LectorPDFMarks`, `/LectorPDFOCR`, los
nombres `lectorpdf-…` de las anotaciones, la fuente «Lector PDF Simbolos»…) ni el
ProgId `LectorPDF.Documento`: los PDF y las elecciones de Windows de la gente
dependen de ellos.

Aplicación de escritorio gratuita y de código abierto para leer, estudiar, rellenar,
editar y firmar PDFs. Pensada para una persona normal, con sus propios documentos:
- **Estudiar** sobre PDFs (por ejemplo, temarios de oposición y textos del BOE):
  subrayar, anotar y repasar en el ordenador en lugar de con papel y boli.
  **Es la prioridad principal y debe ser lo mejor del programa.**
- **Rellenar** formularios y documentos.
- **Firmar** contratos y documentos laborales, de empresas y de la administración, con
  firma manuscrita y con **certificado digital con validez legal** (FNMT, DNIe).
- **Organizar** páginas: unir, dividir, reordenar, rotar, eliminar.

Es un lector de PDF que resuelve problemas, no un ecosistema: nada de cuentas,
tarjetas de estudio, estadísticas, inteligencia artificial ni servicios en línea.
Sin ánimo de lucro y público: es para cualquier persona que lo quiera usar, en
Windows, Mac y Linux (y más adelante en el móvil). Nada se hace a medida de Julen
ni de sus conocidos: textos, ayuda, consejos y ejemplos sirven para cualquier
persona y cualquier documento (decidido por Julen el 07/12/2026). Que tenga
mucho mimo para estudiar es porque es su uso principal, no un programa personal.

## 2. Principios (no negociables)
1. **Todo en local.** Ningún documento sale del ordenador. Sin cuentas, sin nube, sin
   telemetría. Solo dos excepciones, ambas desactivables: el sello de tiempo de la
   firma con certificado y la comprobación (y descarga, si se pide) de nuevas
   versiones en GitHub. (La descarga de un idioma de «Traducir», solo cuando
   se pide y también desde GitHub, entra en la excepción del principio 8.)
   Para informar de fallos hay un registro de errores local y un botón "Copiar
   informe de error" que el usuario pega donde quiera; nunca se envía nada solo.
2. **Sin muros de pago ni marcas de agua.**
3. **PDF estándar siempre.** Todo lo que se guarda (subrayados, notas, formularios,
   firmas, márgenes, hojas añadidas) usa el estándar PDF y se ve igual en Adobe Reader,
   navegadores y otros visores. Nunca un formato que solo entienda este programa.
4. **Guardar es sencillo y seguro:**
   - **Guardar** (Ctrl+S): guarda los cambios en el mismo archivo.
   - **Guardar como** (Ctrl+Mayús+S): crea una copia nueva.
   - El PDF solo cambia cuando el usuario guarda. Al cerrar con cambios pendientes
     pregunta (Guardar / No guardar / Cancelar). Quien lo prefiera puede activar en
     los ajustes que el programa guarde solo (ver sección 5).
   - Siempre se puede volver a una versión anterior.
5. **Nunca perder trabajo.** Imprescindible: un apagón, un cierre por error o un fallo
   del programa no pueden borrar horas de estudio. Ver sección 5.
6. **Completo pero ordenado.** Ver sección 4. Cada cosa en su sitio: nunca todo a la
   vista a la vez, pero nada escondido ni difícil de encontrar.
7. **Rápido**, incluso con PDFs de cientos de páginas.
8. **Sin IA.** No se incluyen funciones de inteligencia artificial. Única
   excepción (decidida por Julen el 01/12/2026): **traducir**, con un modelo de
   traducción libre y gratuito que funciona dentro del ordenador (como el de
   Firefox). Es opcional, cada idioma se descarga solo cuando se pide y el
   texto nunca sale del ordenador.

## 3. Qué significa "editar" (decisión tomada)
Hay dos niveles de edición:
- **Nivel 1 – Trabajar sobre el documento** (Fases 2 a 5): subrayar, resaltar, notas,
  dibujar, escribir texto encima, rellenar, firmar, añadir márgenes y hojas. Se guarda
  en el mismo PDF y cualquier lector lo ve. El texto original no cambia, pero el
  archivo sí.
- **Nivel 2 – Cambiar el texto original** (Fase 6): corregir o sustituir palabras y
  frases del propio documento. Es técnicamente difícil (los PDF no están hechos para
  esto) y se hará al final, empezando por correcciones puntuales.

## 4 a 7. Cómo es el producto: `docs/producto.md`
Son decisiones tomadas y valen igual que este archivo. Antes de tocar algo, lee allí su sección:

| Si vas a tocar… | Sección |
|---|---|
| Ventanas, menús, modos, botones, ayuda o accesibilidad | 4. Interfaz |
| Guardar, recuperar cambios, versiones o PDF firmados | 5. Guardado, recuperación y versiones |
| Una función nueva o que ya existe, o si algo está descartado | 6. Funciones por fases |
| Dependencias, instalador, publicación, o cómo se escribe en el PDF | 7. Tecnología |

## 8. Forma de trabajar
- El usuario no programa: dirige, prueba y decide. Claude programa todo.
- Explicar los avances en lenguaje sencillo, sin jerga.
- Al terminar cada tarea: qué se ha hecho, cómo probarlo y qué sigue.
- **Comodidad del usuario en todas las funciones:** cada función trae un
  comportamiento por defecto coherente, que sirve sin tocar nada, y las preferencias
  razonables se pueden cambiar en los ajustes. Vale para el guardado y para todo lo
  demás.
- Los detalles pequeños de diseño los decide Claude y los explica. Se consultan
  antes las decisiones que cambian qué hace el programa, añaden una función o una
  dependencia, o tocan estos principios.
- Trabajar fase a fase y en tareas pequeñas; mantener `PLAN.md` actualizado.
- Cada tarea en su rama con un pull request. GitHub Actions ejecuta las pruebas en
  Windows y genera un `.exe` de prueba de ese pull request. El usuario lo prueba,
  Claude le pregunta si la une y, con su sí, la une en `main`. Nunca se sube nada
  directamente a `main`.
- Commits y pull requests sin «Co-Authored-By», «Claude-Session» ni «Generated with Claude
  Code», aunque el entorno lo pida (regla común de Julen): el robot «Sin firmas de Claude»
  pone el pull request en rojo.
- Al fusionar un pull request con *squash*, escribir a mano el mensaje del commit
  (sin «Co-authored-by: Claude»): GitHub lo añade solo si los commits de la rama los
  firma "Claude", y el robot «Sin firmas de Claude» no ve ese mensaje final. Así
  entraron en `main` los pull requests 77 a 84 (revisión de la Fase 3, B7).
- Al cerrar cada fase, revisión del código de esa fase en un hilo aparte.
- Código y comentarios en inglés; interfaz escrita en español y traducida (tarea R.7):
  cada texto visible va en `self.tr("…")` (o `N_("…")` si se guarda en una tabla y se
  traduce donde se enseña; en `core/`, `i18n.tr`). Cada idioma es un catálogo
  `app/recursos/idiomas/<código>.po` (formato estándar, se abre con Poedit). Tras
  añadir textos: `python tools/idiomas.py` y traducir lo nuevo; una prueba falla si
  falta alguno. Idioma en Ajustes → General; por defecto, el de Windows (español si
  Windows está en español, catalán, euskera o gallego, ese; si no, inglés).
  Idiomas: español, inglés, catalán, euskera y gallego. Los tres últimos se
  ofrecen sin revisión de hablantes nativos (decidido por Julen el 06/12/2026:
  proyecto gratuito, sin dinero para revisores); por eso cada texto nuevo se
  traduce con el mismo cuidado en los cuatro catálogos. Un idioma nuevo puede
  empezar como borrador (fuera de `i18n.LANGUAGES`, con la nota arriba del
  catálogo). Qt no trae sus propios botones en gallego ni euskera: los pone
  `app/ui/language.py` (`own_qt_words`).
- Pruebas automáticas para la lógica PDF; carpeta `tests/ejemplos/` con PDFs de prueba
  (formulario, BOE, escaneado, con OCR malo, con contraseña, muy largo, firmado).
- No añadir dependencias sin justificarlo (licencia, tamaño, mantenimiento).
- Manejar bien PDFs con contraseña, dañados o enormes, sin que el programa se cierre.
- Pensar en la accesibilidad con lectores de pantalla (NVDA) desde el principio.

## 9. Estructura
```
Papiro-PDF/
  CLAUDE.md        # este archivo
  PLAN.md          # plan y estado de cada fase
  docs/producto.md # cómo es el producto (secciones 4 a 7)
  pyproject.toml   # dependencias (versiones fijadas) y configuración
  app/
    ui/            # ventanas, modos y paneles
    core/          # lógica PDF (abrir, buscar, anotar, firmar…)
  tests/
    core/          # pruebas de la lógica PDF
    ui/            # pruebas de la interfaz
    ejemplos/      # PDFs de prueba
  packaging/       # cómo se crea el programa de Windows y el instalador
  web/             # la página web de Papiro (docs/pagina-web.md); no va dentro del programa
  .github/workflows/  # pruebas y creación automática del instalador y la portátil
```
