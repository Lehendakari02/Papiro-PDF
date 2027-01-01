# Publicación de Papiro PDF: dónde está, qué se espera y qué hacer después

Para que cualquiera pueda seguir sin preguntar. Decisiones y fallos, en [`PLAN.md`](../PLAN.md), «Notas de R.5».
Las cuentas son de Julen y sus claves están en Bitwarden; aquí nunca van claves ni datos de nadie.

## Qué se espera (29/12/2026)
| Sitio | Estado | Dónde se mira | Cuando respondan |
|---|---|---|---|
| Release 1.4.1 | Publicada, comprobada la descarga | [Releases](https://github.com/Lehendakari02/Papiro-PDF/releases/latest) | Nada |
| winget | Enviada; acuerdo de Microsoft (*CLA*) aceptado. El 01/01/2027 pidieron el esquema 1.28.0 en los cuatro archivos: corregido, a la espera | [Petición 520249](https://github.com/microsoft/winget-pkgs/pull/520249) | Si piden un cambio, hacerlo en `packaging/winget.py` y en la petición (rama `PapiroPDF.PapiroPDF-1.4.0-…` de `Lehendakari02/winget-pkgs`). Aceptada: lanzar «Subir a winget» a mano para la 1.4.1 y poner `winget install PapiroPDF.PapiroPDF` en las descargas del README |
| AlternativeTo | Enviada, en la cola gratis: sin fecha, y avisan de que puede no llegar | Menú de la cuenta → *My submissions* | Poner el enlace en el README. No se paga la revisión rápida |
| Uptodown | Enviada a revisión; dicen que unos días | [Consola](https://www.uptodown.dev/apps/1001061720/) | Poner el enlace en el README |
| GitHub Sponsors | Pedido el 25/12/2026 | [Panel](https://github.com/sponsors/Lehendakari02/dashboard) | Julen pone las cantidades: 3 $ y 5 $ al mes |
| Ko-fi | Funciona | [ko-fi.com/papiropdf](https://ko-fi.com/papiropdf) | Nada |

**1 de marzo de 2027:** volver a pedir la firma gratuita a [SignPath](https://signpath.org/apply), que quita la
pantalla azul de Windows. La rechazaron porque el proyecto era poco conocido: contar entonces dónde está publicado.

## Cuando la versión móvil esté completa
Papiro no se anuncia hasta entonces. La sesión del móvil solo termina la app de Android y publica su APK; lo de aquí
se hace **desde este repositorio**, de una vez (Julen, 30/12/2026). De allí hace falta: enlace del APK, versión,
Android mínimo, qué hace y qué no frente a la de ordenador, capturas y cómo se instala.
0. La página web: el botón de Android ([`pagina-web.md`](pagina-web.md)). Es el enlace del anuncio.
1. README y descripción del repositorio: el móvil y su descarga (un APK desde GitHub, sin Google Play).
2. AlternativeTo: añadir Android a la ficha. Uptodown: ficha nueva para Android.
3. Ko-fi y GitHub Sponsors: el texto que dice «Windows, Mac y Linux».
4. winget: nada, es solo para Windows.
5. Mirar la identificación que pide Google desde 2027 (`PLAN.md`, «Notas de R.5»): lo decide Julen.

iPhone no llega de momento: exige una cuota anual y una página web instalable se queda corta (Julen, 29/12/2026).

## El enlace que se comparte
**`https://github.com/Lehendakari02/Papiro-PDF`**, no el de `/releases/latest`. GitHub dibuja solo la foto de los
enlaces a una versión (número y notas en letra pequeña), y WhatsApp la recorta en cuadrado: salía un trozo de texto
cortado (Julen, 30/12/2026). La foto del enlace del repositorio sí se puede elegir.
- La foto es [`capturas/compartir.jpg`](capturas/compartir.jpg): 1280 × 640, menos de 300 KB y con todo lo que se lee
  en el cuadrado central. Se pone a mano en GitHub: *Settings* → *General* → *Social preview* → *Edit* → *Upload an image*.
- Para cambiarla (por ejemplo, al añadir el móvil): `capturas/compartir.html` abierto en Chromium a 1280 × 640, con el
  icono de 512 al lado como `icono-512.png`, guardado como JPG; mirarla entera y recortada, y volver a subirla.
- WhatsApp guarda la foto vieja unos días: para verla nueva, mandar el enlace con `?v=2` detrás.

## Con cada versión nueva del ordenador
- **Se publica marcada como *pre-release*** («Set as a pre-release»; el enlace que da Claude ya lo lleva). GitHub crea los
  archivos en una hora más o menos y, cuando están todos y han pasado sus pruebas, la pone solo como la última. Así los
  botones de la web nunca llevan a un archivo que aún no existe. Si algo falla, sigue la versión anterior.
- winget: sola, al publicar la Release (necesita el secreto `WINGET_TOKEN`).
- Uptodown: la pueden subir sus editores; si no, consola → *Files* → *Add new version* → *Use url*, con la dirección
  del instalador de la Release.
- AlternativeTo: nada, salvo que cambie lo que hace el programa.

## Textos de las fichas
Capturas: [`docs/capturas/`](capturas).

**Corto, español:** Editor de PDF gratuito: lee, anota, edita y firma tus PDF

**Corto, inglés:** Free and open-source PDF editor: read, annotate, edit, fill in and sign PDFs, offline and without ads.

**Largo, español:**

> Papiro PDF es un editor de PDF gratuito, sin anuncios y de código abierto. Sirve para leer con pestañas, modo oscuro, en voz alta y con un buscador que no distingue tildes ni mayúsculas; subrayar, resaltar, poner notas y dibujar; cambiar el texto como en Word, también en páginas escaneadas, buscar y reemplazar y poner imágenes y enlaces; rellenar formularios y crear formularios nuevos; firmar a mano o con certificado digital (FNMT, DNIe) con validez legal; reconocer el texto de documentos escaneados (OCR) sin internet; y unir, dividir, ordenar, comprimir y comparar PDFs, medir planos, encontrar y tapar datos personales y pasarlos a Word, Excel o PowerPoint. Todo se guarda como PDF estándar y funciona sin conexión: sin cuentas y sin enviar tus documentos a ningún sitio. Está en español, inglés, catalán, euskera y gallego.

**Largo, inglés:**

> Papiro PDF is a free, open-source PDF editor for Windows, Mac and Linux. Read with tabs, dark mode, read aloud and a search that ignores accents; highlight, underline, add notes, draw with pen pressure and review your highlights; edit the text as in Word, even on scanned pages, find and replace, and add images and links; fill in forms and create new ones; sign by hand or with a digital certificate (PAdES); recognise the text of scanned documents (OCR, offline); merge, split, reorder, compress and compare PDFs, measure plans to scale, find and redact personal data, and convert to Word, Excel and PowerPoint. Everything is saved as standard PDF and works offline: no accounts, no ads, no telemetry. Available in English, Spanish, Catalan, Basque and Galician.
