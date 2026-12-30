// Accesibilidad antes de publicar (auditoría del 12-nov, D10). El mismo fichero en las tres webs.
//
// Abre cada página de la web (todas las .html de la carpeta) en el móvil y en el ordenador, en modo claro y oscuro,
// y pasa axe-core con las normas WCAG 2.2 A y AA.
// Criterio: un fallo «serio» o «crítico» para la publicación (sale en rojo y dice cuál, en qué página y un ejemplo);
// los «moderados» y «menores» salen como aviso y se publica igual.
// Nada sale de la máquina: solo se cargan archivos de la propia carpeta (el contador de visitas y cualquier otra
// web de fuera se bloquean, para no contar visitas falsas).
//
// Uso:  node .github/accesibilidad.js <carpeta de la web>
// Necesita: npm install playwright@1.63.0 axe-core@4.14.1  y  npx playwright install --with-deps chromium
const http = require('http');
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');
const AXE = fs.readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8');

const RAIZ = path.resolve(process.argv[2] || '.');
const IGNORAR = new Set(['node_modules', 'tests', 'redes', 'herramientas', 'plantillas', '.git', '.github']);
const TIPOS = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json',
  '.svg': 'image/svg+xml', '.webp': 'image/webp', '.png': 'image/png', '.jpg': 'image/jpeg', '.woff2': 'font/woff2',
  '.webmanifest': 'application/manifest+json', '.ics': 'text/calendar', '.xml': 'application/xml', '.txt': 'text/plain' };
const VISTAS = [
  { nombre: 'móvil', viewport: { width: 390, height: 844 } },
  { nombre: 'ordenador', viewport: { width: 1280, height: 900 } },
];

function paginas(dir, base = '') {
  const lista = [];
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (IGNORAR.has(e.name)) continue;
    const ruta = base + '/' + e.name;
    if (e.isDirectory()) lista.push(...paginas(path.join(dir, e.name), ruta));
    else if (e.name.endsWith('.html')) lista.push(ruta.replace(/index\.html$/, ''));
  }
  return lista.sort();
}

function servidor() {
  return http.createServer((pet, res) => {
    let ruta = decodeURIComponent(pet.url.split('?')[0]);
    let archivo = path.join(RAIZ, ruta);
    if (!archivo.startsWith(RAIZ)) { res.writeHead(403); return res.end(); }
    if (fs.existsSync(archivo) && fs.statSync(archivo).isDirectory()) archivo = path.join(archivo, 'index.html');
    if (!fs.existsSync(archivo)) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { 'Content-Type': TIPOS[path.extname(archivo)] || 'application/octet-stream' });
    fs.createReadStream(archivo).pipe(res);
  });
}

(async () => {
  const srv = servidor();
  await new Promise(ok => srv.listen(0, '127.0.0.1', ok));
  const BASE = `http://127.0.0.1:${srv.address().port}`;
  const lista = paginas(RAIZ);
  const navegador = await chromium.launch();
  const serios = {}, avisos = {};
  for (const ruta of lista) for (const vista of VISTAS) for (const tema of ['light', 'dark']) {
    const ctx = await navegador.newContext({ viewport: vista.viewport, colorScheme: tema, serviceWorkers: 'block' });
    await ctx.route('**/*', r => (r.request().url().startsWith(BASE) ? r.continue() : r.abort()));
    const p = await ctx.newPage();
    await p.goto(BASE + ruta, { waitUntil: 'load' });
    await p.waitForTimeout(150);   // lo que pinta JavaScript al cargar (el Ortuella pinta casi todo así)
    // Y que acaben las transiciones que haya empezado (como mucho 2 s; las que se repiten sin fin no cuentan). A medio
    // camino, axe ve el texto medio transparente y da un fallo de contraste que no existe: le pasó el 14-nov a la barra
    // del móvil de Web-Personal, que se esconde al cargar (en GitHub, más lento, se publicaba o no según el día).
    await p.evaluate(() => Promise.race([new Promise(ok => setTimeout(ok, 2000)), Promise.all(document.getAnimations()
      .filter(a => a.effect && a.effect.getComputedTiming().endTime !== Infinity).map(a => a.finished.catch(() => {})))]));
    await p.addScriptTag({ content: AXE });
    const fallos = await p.evaluate(async () => (await axe.run(document, {
      runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] })).violations
      .map(v => ({ id: v.id, impacto: v.impact, ayuda: v.help, n: v.nodes.length, ejemplo: v.nodes[0].target.join(' ') })));
    for (const f of fallos) {
      const donde = `${ruta} (${vista.nombre}, ${tema === 'light' ? 'claro' : 'oscuro'})`;
      const grupo = ['serious', 'critical'].includes(f.impacto) ? serios : avisos;
      (grupo[f.id] = grupo[f.id] || { ayuda: f.ayuda, impacto: f.impacto, casos: [] }).casos.push(`${donde}: ${f.n} × ${f.ejemplo}`);
    }
    await ctx.close();
  }
  await navegador.close();
  srv.close();

  console.log(`Revisadas ${lista.length} páginas × ${VISTAS.length} anchos × claro y oscuro.`);
  for (const [id, f] of Object.entries(avisos))
    console.log(`::warning::Accesibilidad (${f.impacto}): ${id} — ${f.ayuda}. ${f.casos.length} casos; p. ej. ${f.casos[0]}`);
  for (const [id, f] of Object.entries(serios))
    console.log(`::error::Accesibilidad (${f.impacto}): ${id} — ${f.ayuda}. ${f.casos.length} casos; p. ej. ${f.casos[0]}`);
  if (Object.keys(serios).length) {
    console.log('Hay fallos serios de accesibilidad: no se publica. La web de antes sigue igual.');
    process.exit(1);
  }
  console.log(Object.keys(avisos).length ? 'Sin fallos serios (hay avisos, arriba).' : 'Sin fallos de accesibilidad.');
})().catch(e => { console.error(e); process.exit(1); });
