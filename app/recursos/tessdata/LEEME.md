# Datos de idioma para reconocer texto (OCR)

Son los modelos de Tesseract, versión "fast" 4.1.0, tal como los publica el
proyecto Tesseract (https://github.com/tesseract-ocr/tessdata_fast).
Licencia: Apache License 2.0.

| Archivo | Idioma | Tamaño | SHA-256 |
|---|---|---|---|
| `spa.traineddata` | español | 2,2 MB | `6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464` |
| `eng.traineddata` | inglés | 3,9 MB | `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2` |
| `cat.traineddata` | catalán | 1,1 MB | `250db73cd5b380d2798581295dc12f20d0828cdb335a65d833d12dfdbf57117d` |
| `glg.traineddata` | gallego | 2,4 MB | `7947619c5544d86849f563bd737ad90dbea9f5319fbd838c4747a7a1cd40b260` |

El motor de reconocimiento (Tesseract) ya viene dentro de PyMuPDF; estos
archivos son lo único que hay que añadir para que funcione en cada
idioma. Los del español y el inglés son los mismos que trae el paquete `tesseract-ocr-spa` /
`tesseract-ocr-eng` 4.1.0 de Debian y Ubuntu (se comprobó que la huella del
español coincide con la publicada).
Los de catalán y gallego (tarea H.9) se bajaron de la versión 4.1.0 de ese mismo
repositorio.

El euskera se lee con el archivo del español: tiene las mismas letras, y el
`eus.traineddata` de Tesseract (4,9 MB) lee mucho peor (probado en la tarea H.9:
«hamabost» sale «barnabozi»). Por eso no se incluye.
