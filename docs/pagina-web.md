# La página web de Papiro PDF

`https://papiro.julenuria.es`: una sola página para quien no usa GitHub, con la foto del programa, qué hace y un botón
de descarga para cada sistema. Está en español, inglés, catalán, euskera y gallego. Decidido por Julen el 30/12/2026.

## Dónde está cada cosa
- `web/texts/<idioma>.json`: los textos. Todos los idiomas llevan los mismos; una prueba falla si falta alguno.
- `web/template.html`, `web/static/`: la página, su estilo, las fotos, los iconos y la letra (Inter, licencia OFL).
- `web/build.py`: hace la web en `web/site/` (no se guarda en el repositorio). `python web/build.py --preview` la hace
  para abrirla con doble clic, sin servidor.
- `web/test_site.py`: `python -m unittest discover web`.
- Robots: «Web» prueba la página en cada pull request que la toca (también la accesibilidad, en claro y oscuro) y, al
  unirse en `main`, la publica. Sin los *Secrets* del servidor no publica nada y lo dice.

## Decisiones
- **Los botones llevan siempre a la última versión** (`releases/latest/download/…`): publicar una versión no obliga a
  tocar la web. Solo el tamaño (75 MB…) está escrito en `web/template.html`; se corrige si cambia mucho.
- **Se marca en amarillo el sistema de quien entra**. Al pulsar, empieza la descarga y la página baja a los pasos: el
  aviso azul de Windows y el del Mac son donde la gente se pierde. Hay un solo botón de
  Mac, el del chip de Apple; el de Intel va en un enlace debajo, porque el navegador no sabe decir cuál es y dos
  botones confundían («siempre es Windows, Mac y Linux y punto», Julen, 30/12/2026).
- **En el móvil**, lo primero es un botón para pasarse el enlace al ordenador: un `.exe` en el móvil no sirve.
- **No pide nada a nadie**: ni letra ni contador de fuera, ni cookies. La página lo promete y una prueba lo vigila.
- El pie lleva «Hecho por Julen». GitHub solo sale en el pie.
- Google puede enseñarla desde el primer día (tarda semanas); `INDEXED = False` en `web/build.py` lo impide.
- Los nombres de los botones de Windows y del Mac van en español en catalán, euskera y gallego, como los enseña un
  sistema en español.

## Cambios que vendrán
- **Fotos nuevas**: son recortes de `docs/capturas/` a 1120 × 747, y la grande a 1800 y 960 de ancho, en WebP.
- **Botón de Android**, cuando esté el APK: otro enlace en `DOWNLOADS`, su botón arriba, su columna con los pasos y, en
  `web.js`, marcarlo para quien entra con Android en vez de ofrecerle pasarse el enlace.
- **La foto al compartir**: `web/share.html` explica cómo rehacerla. Todo lo que se lee cabe en el cuadrado central,
  porque WhatsApp la recorta. Guarda la vieja unos días: para verla nueva, mandar el enlace con `?v=2` detrás.
