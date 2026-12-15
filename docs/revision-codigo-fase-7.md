# Revisión del código de la Fase 7 (Mac y Linux)

Fecha: 15/12/2026. Revisado: `main` en el commit `41884d1` (versión 1.3.1), con
todo lo de las tareas 7.1 a 7.9 (pull requests 176 a 189). Es la tarea 7.10 de
`PLAN.md`, la revisión que se hace al cerrar cada fase.

## Resumen para Julen

**Mac y Linux están bien construidos.** Cada pieza que habla con el sistema
(Llavero, tarjetas, escáner, corrector, correo, «Abrir con», actualizar) tiene
su versión para Mac y para Linux, sin dependencias nuevas salvo `python-pkcs11`
(aprobada el 08/12/2026), con sus pruebas en las máquinas de GitHub de los tres
sistemas, y los programas de Mac y Linux se prueban solos ya instalados, con
capturas. Las pruebas de la 1.3.1 pasan en Windows, Mac y Linux.

Pero al probar en un Linux de verdad lo que las pruebas automáticas no tocan
salieron **tres fallos de Linux**, uno de ellos serio:

1. **El DNIe no firmaba con el certificado de FIRMA** (el que la propia ventana
   recomienda). La clave de firma del DNIe pide el PIN antes de cada firma y el
   programa no se lo volvía a dar. Con el de AUTENTICACIÓN sí funcionaba.
2. **El programa se cerraba al reiniciarse** después de cambiar el idioma o el
   tamaño de la interfaz (se reiniciaba desde dentro del AppImage, que
   desaparece al cerrarse la copia vieja).
3. **«Enviar por correo» con Thunderbird cerrado** abría bien el correo, pero al
   minuto decía que había fallado y ofrecía el navegador.

Y dos detalles: en Linux y en el Mac quedaban algunos textos que decían
«Windows», y en el Mac cancelar el PIN del DNIe o equivocarse salía como un
error genérico. **Todo arreglado** en esta revisión, con su prueba.

---

## Cómo se ha revisado

- **Código** de todo lo nuevo de la Fase 7 (unas 8.100 líneas): `core/updates.py`
  (actualizar en Mac y Linux), `core/mac_keychain.py`, `core/linux_card.py`,
  `core/sane.py`, `core/mac_scanner.py`, `core/mac_spelling.py`,
  `core/linux_spelling.py`, `core/linux_desktop.py`, `core/mail.py`,
  `core/saving.py`, `core/disk.py`, `core/restart.py`, `main.py` y las ventanas
  que los usan; los textos que ve la persona en Mac y Linux.
- **El AppImage publicado (1.3.1)** abierto en un Ubuntu 24.04 con escritorio
  (Xvfb + openbox), como lo abre cualquiera (con FUSE).
- **Firmar con una tarjeta** (SoftHSM) que se porta como el DNIe con OpenSC: la
  clave de firma pide el PIN antes de cada firma (`CKA_ALWAYS_AUTHENTICATE`).
- **`xdg-email`**, la pieza de Linux que usa «Enviar por correo», leída por
  dentro para ver qué hace con Thunderbird cerrado.
- Las pruebas automáticas de lo tocado (tarjetas, correo, reinicio, Llavero,
  idiomas y las ventanas de firmar, escanear y adjuntos).

---

## Hallazgos y arreglos

| # | Gravedad | Dónde | Qué pasaba | Arreglo |
|---|----------|-------|------------|---------|
| 1 | Alta | Linux, firmar con DNIe | La clave del certificado de FIRMA del DNIe pide el PIN antes de cada firma (OpenSC la marca `CKA_ALWAYS_AUTHENTICATE`). El programa entraba en la tarjeta con el PIN una vez y luego la tarjeta contestaba «no has entrado» (`UserNotLoggedIn`): «La tarjeta ha rechazado firmar». La prueba no lo veía porque su tarjeta no pedía el PIN cada vez | El PIN escrito al abrir la clave se vuelve a dar a la tarjeta en cada firma (un lote sigue pidiéndolo una sola vez) y se olvida al cerrarla (`linux_card._asks_each_time`). Decir «No» en la ventana de confirmación de OpenSC es cancelar. La tarjeta de las pruebas se porta ahora como el DNIe: sin el arreglo, dos pruebas fallan |
| 2 | Alta | Linux, AppImage | Al cambiar el idioma o el tamaño de la interfaz, el programa se reinicia. Lo hacía desde el programa de dentro del AppImage, que vive en una carpeta que el AppImage solo abre mientras corre la copia vieja: al cerrarse esta, la nueva se quedaba sin sus archivos y se cerraba en cuanto abría algo (comprobado con la 1.3.1) | Se reinicia desde el propio archivo AppImage (`restart.appimage_file`, que también usa `updates`). Comprobado igual: la copia nueva sigue abierta |
| 3 | Media | Linux, «Enviar por correo» | Con Thunderbird (o Evolution) cerrado, `xdg-email` lo abre y espera hasta que se cierre. El programa esperaba como mucho un minuto y luego decía «Thunderbird no ha podido abrir el correo nuevo» con el correo ya en pantalla | Si a los 10 segundos `xdg-email` sigue esperando, el correo está entregado; se le deja terminar solo (`mail._send_on_linux`) |
| 4 | Baja | Linux y Mac, textos | En Linux, un fallo de la tarjeta decía «Windows no ha dejado usar el certificado» y la lista de certificados se llamaba «Certificados instalados en Windows» para el lector de pantalla; en Mac y Linux, un adjunto sin programa decía «Windows no tiene un programa…»; en el Mac sin ImageCaptureCore, «Escanear» hablaba de WIA | Textos propios de cada sistema, traducidos a los cuatro idiomas |
| 5 | Baja | Mac, firmar con DNIe | El DNIe en el Mac (OpenSC por CryptoTokenKit) contesta con sus propios códigos: cancelar la ventana del PIN o un PIN equivocado salían como «El Mac no ha dejado usar el certificado» | Los códigos se miran junto a su origen (`mac_keychain._kind_of`): cancelar no dice nada y un PIN equivocado avisa de que la tarjeta se bloquea |

## Lo que está bien (y se ha mirado a propósito)

- **Actualizar en Mac y Linux**: se comprueba la huella que da GitHub de cada
  archivo; en Mac, además, la firma del programa nuevo; el viejo queda aparte y
  vuelve si algo falla; no se ofrece desde el `.dmg`, la copia escondida del Mac
  ni una carpeta que la persona no puede cambiar.
- **Guardar**: en Mac lo escrito llega de verdad al disco (`F_FULLFSYNC`) y el PDF
  conserva permisos y etiquetas de Finder.
- **Tarjetas**: el PIN nunca se guarda; se distinguen PIN equivocado, tarjeta
  bloqueada, tarjeta fuera y cancelar.
- **Escáner** (SANE y ImageCaptureCore, por ctypes): las estructuras coinciden
  con las del sistema y todo se cierra aunque falle a mitad.

## Observaciones sin cambio

- `SHA256SUMS.txt` de cada versión solo trae los dos archivos de Windows. No
  afecta: «Actualizar ahora» usa la huella que GitHub da de cada archivo, también
  de los `.dmg` y del AppImage.
- Tras «Actualizar ahora» en Linux, el archivo conserva su nombre
  (`Papiro-PDF-1.3.0-linux.AppImage` con la 1.3.1 dentro). Es a propósito: así no
  se rompe «Abrir con» ni los accesos que la persona tenga.
- **Lo que solo se puede probar con aparatos de verdad** (sigue en las tareas
  7.3, 7.4, 7.6 y 7.8): un Mac real (el aviso de «Abrir igualmente» también tras
  actualizar), una firma con el DNIe o el certificado FNMT en Mac y en Linux
  validada en VALIDe, y un escáner de verdad en Mac y en Linux.
