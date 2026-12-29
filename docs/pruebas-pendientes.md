# Pruebas que quedan por hacer

Puesta al día el 29/12/2026, con la 1.4.0 publicada. La lista larga de antes se quitó porque casi todo se probó en el
ordenador de Julen, en las rondas de la 0.7, 1.1, 1.2, 1.3 y 1.4 (resultados abajo y en `PLAN.md`: «Pruebas con
Adobe», R.4 y «Notas de R.5»). Sigue entera en el historial de este archivo.

**Nada de esto frena nada.** Tiene pruebas automáticas, pero nadie lo ha probado a mano porque falta el aparato o el
programa. Quien lo tenga, que lo pruebe; si algo falla, se arregla y se apunta en `PLAN.md`.

| Qué | Qué hace falta | Qué debe pasar |
|---|---|---|
| Firmar con DNIe | DNIe y lector de tarjetas (Windows, Mac o Linux) | Sale con la marca «DNIe», pide el PIN y la firma es válida en VALIDe |
| Firmar con un archivo `.p12` o `.pfx` | Una copia de un certificado de verdad | Firma válida; con la contraseña mal, no firma |
| Comprobar firmas de otros | PDF firmados por una administración o una empresa | Dice quién firmó y si es válida |
| Imprimir en papel | Impresora | Por las dos caras, folleto, dos por hoja y póster salen bien (enviar a imprimir ya se probó) |
| Escanear | Escáner o multifunción (Windows, Mac o Linux) | Varias hojas quedan en un PDF en el que se puede buscar |
| Lápiz y dedo | Pantalla táctil o tableta con lápiz | Pellizcar, dibujar con presión y apoyar la palma sin pintar |
| Lector de pantalla | NVDA | Lee la página por líneas y todo seguido; en un escaneado avisa de que no hay texto |
| Mac y Linux | Un Mac y un Linux de verdad ([pasos para Mac](probar-en-mac.md)) | Lo mismo que en Windows |
| Portátil viejo | Un ordenador lento | Abre y pasa páginas sin esperas (medido solo con un ordenador frenado a propósito) |
| Adobe Reader | Adobe instalado | Se ven el índice cambiado (H.6) y las respuestas a notas (H.15) |
| Correo con Outlook o Thunderbird | Una cuenta puesta en ese programa | Se abre un correo con el PDF adjunto (con Gmail ya se probó) |
| Traducir sin internet | Un idioma descargado y el wifi apagado | Traduce igual |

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
