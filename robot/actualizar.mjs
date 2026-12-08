// Robot de seguimiento de ArtCraft.
//
// Lee los repositorios de storytold en GitHub, la web de ArtCraft y las noticias, y añade una
// «foto» con fecha a datos/historial.json, que la página index.html lee al abrirse.
//
// Qué mide: versión estable y su fecha, fase y porcentaje de la hoja de ruta (ROADMAP.md),
// incidencias abiertas y cerradas, commits de la última semana, si están integrados los arreglos
// que la auditoría vigila (claves «prNNN»), apps de la web, versión del lanzador y noticias.
//
// Qué NO hace: juzgar. Los semáforos, los veredictos y las señales los copia de la última
// auditoría que hay en index.html. Si no puede leer un dato, mantiene el anterior y lo dice en
// el resumen; nunca se inventa una cifra.
//
// Se ejecuta con Node 20 o posterior, sin dependencias: node robot/actualizar.mjs

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { pathToFileURL } from 'node:url';

const RAIZ = process.env.RAIZ || process.cwd();
const ORG = 'storytold';
const TOKEN = process.env.GITHUB_TOKEN || '';
const ARCHIVO = path.join(RAIZ, 'datos', 'historial.json');
const MAX_FOTOS_ROBOT = 120;
const DIAS_NOTICIAS = 14;
const MAX_NOTICIAS = 6;
const AHORA = new Date(process.env.FECHA_ROBOT || Date.now());
const FECHA = AHORA.toISOString().replace(/\.\d{3}Z$/, 'Z');

const avisos = [];
const pausa = ms => new Promise(r => setTimeout(r, ms));
const copia = x => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)));

/* ------------------------------------------------------------------ red */

async function pedir(url, { tipo = 'json', intentos = 3 } = {}) {
  const cab = { 'User-Agent': 'artcraft-seguimiento (robot de GitHub Actions)' };
  if (url.startsWith('https://api.github.com/')) {
    cab.Accept = 'application/vnd.github+json';
    cab['X-GitHub-Api-Version'] = '2022-11-28';
    if (TOKEN) cab.Authorization = `Bearer ${TOKEN}`;
  }
  let ultimoError = '';
  for (let i = 1; i <= intentos; i++) {
    let r;
    try {
      r = await fetch(url, { headers: cab, signal: AbortSignal.timeout(30000) });
    } catch (e) {
      ultimoError = e.message;
      await pausa(2000 * i);
      continue;
    }
    if (r.status === 404) return { status: 404, datos: null, cabeceras: r.headers };
    if (r.ok) {
      const datos = tipo === 'json' ? await r.json() : await r.text();
      return { status: r.status, datos, cabeceras: r.headers };
    }
    ultimoError = `HTTP ${r.status}`;
    if (r.status === 403 || r.status === 429 || r.status >= 500) {
      const espera = Number(r.headers.get('retry-after')) || 0;
      await pausa(Math.max(espera * 1000, 5000 * i));
      continue;
    }
    break;
  }
  throw new Error(`${url} → ${ultimoError}`);
}

const api = ruta => pedir(`https://api.github.com/${ruta}`);

// La búsqueda de GitHub admite 30 consultas por minuto: las llamadas se espacian.
let ultimaBusqueda = 0;
async function buscarTotal(consulta) {
  const falta = ultimaBusqueda + 2500 - Date.now();
  if (falta > 0) await pausa(falta);
  ultimaBusqueda = Date.now();
  const r = await api(`search/issues?q=${encodeURIComponent(consulta)}&per_page=1`);
  if (!r.datos || typeof r.datos.total_count !== 'number') throw new Error(`búsqueda sin total: ${consulta}`);
  return r.datos.total_count;
}

/* ------------------------------------------------------------ historial */

function leerHistorialDeLaPagina() {
  const html = fs.readFileSync(path.join(RAIZ, 'index.html'), 'utf8');
  const marca = 'const HISTORIAL_BASE = [';
  const ini = html.indexOf(marca);
  if (ini < 0) throw new Error('No encuentro HISTORIAL_BASE en index.html');
  const desde = ini + marca.length - 1;
  const fin = html.indexOf('\n];', desde);
  if (fin < 0) throw new Error('No encuentro el final de HISTORIAL_BASE en index.html');
  const lista = vm.runInNewContext('(' + html.slice(desde, fin + 2) + ')', Object.create(null), { timeout: 1000 });
  if (!Array.isArray(lista) || !lista.length) throw new Error('HISTORIAL_BASE está vacío');
  return lista;
}

function leerHistorialGuardado() {
  if (!fs.existsSync(ARCHIVO)) return [];
  const datos = JSON.parse(fs.readFileSync(ARCHIVO, 'utf8'));
  if (Array.isArray(datos)) return datos;
  if (datos && Array.isArray(datos.historial)) return datos.historial;
  throw new Error('datos/historial.json no tiene la forma esperada');
}

function unir(...listas) {
  const m = new Map();
  listas.flat().forEach(s => {
    if (s && typeof s.fecha === 'string' && s.apps && typeof s.apps === 'object') m.set(s.fecha, s);
  });
  return [...m.values()].sort((a, b) => (a.fecha < b.fecha ? -1 : a.fecha > b.fecha ? 1 : 0));
}

const ultimaCon = (lista, id, filtro = () => true) => {
  for (let i = lista.length - 1; i >= 0; i--) {
    const s = lista[i];
    if (filtro(s) && s.apps && s.apps[id]) return s.apps[id];
  }
  return null;
};

/* ------------------------------------------------------- hoja de ruta */

const FASES = {
  'pre-alpha': 'pre-alfa', 'pre alpha': 'pre-alfa', prealpha: 'pre-alfa',
  alpha: 'alfa', 'early alpha': 'alfa', 'late alpha': 'alfa',
  beta: 'beta', 'early beta': 'beta', 'open beta': 'beta', 'public beta': 'beta',
  stable: 'estable', release: 'estable', released: 'estable', ga: 'estable', '1.0': 'estable'
};

export function analizarHojaDeRuta(md) {
  const r = { fase: undefined, faseLeida: null, pct: null, revisado: null };
  const mf = md.match(/^[>\s*_-]*Stage:\s*\**\s*([A-Za-z0-9][A-Za-z0-9. -]*?)\s*(?:\*\*|\(|·|\||;|,|$)/im);
  if (mf) {
    r.faseLeida = mf[1].trim();
    r.fase = FASES[r.faseLeida.toLowerCase()];          // undefined: fase que el robot no reconoce
  } else {
    r.fase = null;                                     // la hoja de ruta no declara fase
  }
  for (const linea of md.split('\n')) {
    const t = linea.trim();
    if (!t.startsWith('|')) continue;
    const celdas = t.split('|').slice(1, -1).map(c => c.trim());
    if (celdas.length < 2 || !/ready[ -]for[ -]real[ -]work/i.test(celdas[0])) continue;
    const m = celdas[1].match(/(\d{1,3})(?:[.,]\d+)?\s*%/);
    if (m) { r.pct = Number(m[1]); break; }
  }
  if (r.pct == null) {
    const m = md.match(/ready[ -]for[ -]real[ -]work[^\n%]{0,40}?(\d{1,3})(?:[.,]\d+)?\s*%/i);
    if (m) r.pct = Number(m[1]);
  }
  if (r.pct != null && (r.pct < 0 || r.pct > 100)) r.pct = null;
  const mr = md.match(/Last reviewed:\**\s*(\d{4}-\d{2}-\d{2})/i);
  if (mr) r.revisado = mr[1];
  return r;
}

async function leerHojaDeRuta(repo) {
  const r = await pedir(`https://raw.githubusercontent.com/${ORG}/${repo}/main/ROADMAP.md`, { tipo: 'texto' });
  if (r.status === 404) return { existe: false };
  return { existe: true, ...analizarHojaDeRuta(r.datos) };
}

/* -------------------------------------------------------------- otros */

const versionDeEtiqueta = t => {
  const m = String(t || '').match(/\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?/);
  return m ? m[0] : null;
};

async function leerVersion(repo) {
  const r = await api(`repos/${ORG}/${repo}/releases/latest`);
  if (r.status === 404 || !r.datos) return null;
  const version = versionDeEtiqueta(r.datos.tag_name) || versionDeEtiqueta(r.datos.name);
  if (!version) return null;
  return { version, fecha: String(r.datos.published_at || r.datos.created_at || '').slice(0, 10) || null };
}

async function commitsSemana(repo) {
  const desde = new Date(AHORA.getTime() - 7 * 864e5).toISOString();
  const r = await api(`repos/${ORG}/${repo}/commits?since=${encodeURIComponent(desde)}&per_page=1`);
  if (r.status === 404) return null;
  const link = r.cabeceras.get('link') || '';
  const m = link.match(/[?&]page=(\d+)>;\s*rel="last"/);
  if (m) return Number(m[1]);
  return Array.isArray(r.datos) ? r.datos.length : 0;
}

async function estadoPR(repo, numero) {
  const r = await api(`repos/${ORG}/${repo}/pulls/${numero}`);
  if (r.status === 404 || !r.datos) throw new Error(`no existe el PR #${numero} de ${repo}`);
  if (r.datos.merged) return 'integrado';
  return r.datos.state === 'open' ? 'sin integrar' : 'cerrado sin integrar';
}

async function leerReposDeStorytold() {
  const nombres = [];
  for (let p = 1; p <= 5; p++) {
    const r = await api(`orgs/${ORG}/repos?per_page=100&type=public&page=${p}`);
    const lista = Array.isArray(r.datos) ? r.datos : [];
    lista.filter(x => !x.fork && !x.archived && /craft/i.test(x.name)).forEach(x => nombres.push(x.name));
    if (lista.length < 100) break;
  }
  return [...new Set(nombres)].sort();
}

async function contarAppsDeLaWeb() {
  const r = await pedir('https://getartcraft.com/apps', { tipo: 'texto' });
  if (!r.datos) return null;
  const slugs = new Set();
  for (const m of r.datos.matchAll(/href="(?:https?:\/\/(?:www\.)?getartcraft\.com)?\/apps\/([a-z0-9-]+)\/?"/gi)) slugs.add(m[1].toLowerCase());
  return slugs.size >= 5 ? slugs.size : null;
}

const entidades = s => String(s)
  .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, '$1')
  .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'")
  .replace(/&#(\d+);/g, (m, n) => String.fromCharCode(Number(n)))
  .replace(/&amp;/g, '&').trim();

async function leerNoticias() {
  const consultas = [
    ['"ArtCraft" Adobe', 'hl=es&gl=ES&ceid=ES:es'],
    ['"ArtCraft" Adobe', 'hl=en-US&gl=US&ceid=US:en'],
    ['"DesignCraft" InDesign', 'hl=en-US&gl=US&ceid=US:en']
  ];
  const limite = AHORA.getTime() - DIAS_NOTICIAS * 864e5;
  const vistas = new Map();
  let leidas = 0;
  for (const [q, idioma] of consultas) {
    let r;
    try {
      r = await pedir(`https://news.google.com/rss/search?q=${encodeURIComponent(q + ` when:${DIAS_NOTICIAS}d`)}&${idioma}`, { tipo: 'texto', intentos: 2 });
    } catch (e) { continue; }
    if (!r.datos || !/<rss[\s>]/.test(r.datos)) continue;  // una página de aviso no cuenta como «sin noticias»
    leidas++;
    for (const it of r.datos.matchAll(/<item>([\s\S]*?)<\/item>/g)) {
      const campo = n => { const m = it[1].match(new RegExp(`<${n}[^>]*>([\\s\\S]*?)<\\/${n}>`)); return m ? entidades(m[1]) : ''; };
      const fuente = campo('source');
      let titulo = campo('title');
      if (fuente && titulo.endsWith(' - ' + fuente)) titulo = titulo.slice(0, -(fuente.length + 3));
      const url = campo('link');
      const fecha = Date.parse(campo('pubDate'));
      if (!titulo || !/^https?:\/\//.test(url) || !(fecha >= limite)) continue;
      if (!/craft/i.test(titulo)) continue;                 // descarta lo que no nombra ninguna app
      const clave = titulo.toLowerCase();
      if (!vistas.has(clave)) vistas.set(clave, { titulo, url, fuente: fuente || undefined, fecha: new Date(fecha).toISOString().slice(0, 10) });
    }
  }
  if (!leidas) throw new Error('Google Noticias no respondió');
  return [...vistas.values()].sort((a, b) => (a.fecha < b.fecha ? 1 : -1)).slice(0, MAX_NOTICIAS);
}

/* --------------------------------------------------------------- foto */

const CAMPOS_DE_AUDITORIA = ['auditado', 'reqFuente', 'reqRevisado', 'veredicto', 'req', 'senales'];

async function fotoDeApp(id, nombre, previa, auditada) {
  const d = {};
  CAMPOS_DE_AUDITORIA.forEach(k => { if (auditada && auditada[k] !== undefined) d[k] = copia(auditada[k]); });
  let errores = 0;
  const mantener = (campos, motivo) => {
    campos.forEach(k => { if (previa && previa[k] !== undefined) d[k] = copia(previa[k]); });
    if (motivo) avisos.push(motivo);
  };

  // Versión estable
  try {
    const v = await leerVersion(id);
    if (v) { d.version = v.version; if (v.fecha) d.fechaVersion = v.fecha; }
    else mantener(['version', 'fechaVersion', 'versionNota']);
  } catch (e) {
    errores++;
    console.error(`  ${nombre}: versión → ${e.message}`);
    mantener(['version', 'fechaVersion', 'versionNota'], `la versión de ${nombre}`);
  }

  // Fase y porcentaje de la hoja de ruta
  try {
    const h = await leerHojaDeRuta(id);
    if (!h.existe) {
      mantener(['fase', 'faseTexto', 'pct', 'pctRevisado']);
      if (previa && previa.pct != null) { delete d.pct; delete d.pctRevisado; avisos.push(`${nombre} ya no publica hoja de ruta`); }
    } else {
      if (h.fase === undefined) {
        mantener(['fase', 'faseTexto'], `la fase de ${nombre} («${h.faseLeida}» no es una fase conocida)`);
      } else if (h.fase === null && previa && previa.fase) {
        mantener(['fase', 'faseTexto'], `la fase de ${nombre}`);
      } else {
        d.fase = h.fase;
        const ref = auditada || previa;
        if (ref && ref.faseTexto && (ref.fase || null) === h.fase) d.faseTexto = ref.faseTexto;
      }
      if (h.pct != null) { d.pct = h.pct; if (h.revisado) d.pctRevisado = h.revisado; }
      else if (previa && previa.pct != null) mantener(['pct', 'pctRevisado'], `el porcentaje de ${nombre}`);
      else d.pct = null;
    }
  } catch (e) {
    errores++;
    console.error(`  ${nombre}: hoja de ruta → ${e.message}`);
    mantener(['fase', 'faseTexto', 'pct', 'pctRevisado'], `la hoja de ruta de ${nombre}`);
  }

  // Incidencias
  try {
    d.incAbiertas = await buscarTotal(`repo:${ORG}/${id} is:issue is:open`);
    d.incCerradas = await buscarTotal(`repo:${ORG}/${id} is:issue is:closed`);
  } catch (e) {
    console.error(`  ${nombre}: incidencias → ${e.message}`);
    delete d.incAbiertas; delete d.incCerradas;
    mantener(['incAbiertas', 'incCerradas'], `las incidencias de ${nombre}`);
  }

  // Actividad de la última semana
  try { const c = await commitsSemana(id); if (c != null) d.commits7d = c; }
  catch (e) { console.error(`  ${nombre}: commits → ${e.message}`); }

  // Arreglos que vigila la auditoría (claves «prNNN»)
  const claves = auditada && auditada.claves;
  if (claves) {
    d.claves = copia(claves);
    for (const k of Object.keys(claves)) {
      const m = k.match(/^pr(\d+)$/i);
      if (!m) continue;
      try { d.claves[k].estado = await estadoPR(id, Number(m[1])); }
      catch (e) {
        console.error(`  ${nombre}: ${k} → ${e.message}`);
        if (previa && previa.claves && previa.claves[k]) d.claves[k].estado = previa.claves[k].estado;
        avisos.push(`el estado del PR #${m[1]} de ${nombre}`);
      }
    }
  }

  // Señal literal: el proyecto declara la beta
  if (d.fase === 'beta' || d.fase === 'estable') d.senales = { ...(d.senales || {}), beta: true };

  return { d, errores };
}

/* ------------------------------------------------------------ resumen */

const NOMBRES = {
  designcraft: 'DesignCraft', vectorcraft: 'VectorCraft', photocraft: 'PhotoCraft', pdfcraft: 'PdfCraft',
  lightcraft: 'LightCraft', filmcraft: 'FilmCraft', effectcraft: 'EffectCraft', anicraft: 'AniCraft',
  texturecraft: 'TextureCraft', materialcraft: 'MaterialCraft'
};
const nombreDe = id => NOMBRES[id] || id.charAt(0).toUpperCase() + id.slice(1);
const enumerar = l => (l.length <= 1 ? l.join('') : l.slice(0, -1).join(', ') + ' y ' + l[l.length - 1]);

function escribirResumen(foto, anterior, reposNuevos) {
  const frases = [];
  const fases = [], versiones = [], pcts = [], claves = [];
  for (const id of Object.keys(foto.apps)) {
    const a = (anterior && anterior.apps && anterior.apps[id]) || {}, b = foto.apps[id];
    const n = nombreDe(id);
    if ((a.fase || null) !== (b.fase || null) && anterior) fases.push(`${n} pasa de ${a.fase || 'sin fase'} a ${b.fase || 'sin fase'}`);
    if (b.version && b.version !== a.version) versiones.push(`${n} ${b.version}`);
    if (b.pct != null && a.pct != null && b.pct !== a.pct) pcts.push(`${n} ${a.pct} → ${b.pct} %`);
    if (b.claves) Object.keys(b.claves).forEach(k => {
      const ka = a.claves && a.claves[k];
      if (ka && ka.estado !== b.claves[k].estado) claves.push(`${b.claves[k].texto || k}: ${b.claves[k].estado}`);
    });
  }
  if (fases.length) frases.push(`Cambio de fase: ${enumerar(fases)}.`);
  if (claves.length) frases.push(`${enumerar(claves)}.`);
  if (versiones.length) frases.push(`Versiones nuevas: ${enumerar(versiones)}.`);
  if (pcts.length) frases.push(`Porcentaje según el proyecto: ${enumerar(pcts)}.`);
  if (!fases.length && !pcts.length) frases.push('Ninguna app cambia de fase ni de porcentaje.');
  const dc = foto.apps.designcraft;
  if (dc && dc.commits7d != null) frases.push(`DesignCraft suma ${dc.commits7d} commits en la última semana.`);
  if (reposNuevos.length) frases.push(`Repositorios nuevos en storytold: ${enumerar(reposNuevos)}.`);
  if (avisos.length) frases.push(`No se pudo leer ${enumerar([...new Set(avisos)])}; se mantiene el dato anterior.`);
  return frases.join(' ');
}

/* --------------------------------------------------------------- main */

async function main() {
  const base = leerHistorialDeLaPagina();
  const guardado = leerHistorialGuardado();
  const historial = unir(base, guardado);
  const anterior = historial[historial.length - 1];
  const ids = [...new Set(historial.flatMap(s => Object.keys(s.apps)))];
  const esAuditoria = s => s.origen !== 'robot';

  console.log(`Foto del ${FECHA} · ${ids.length} apps · ${guardado.length} fotos guardadas`);

  const foto = { fecha: FECHA, origen: 'robot', suite: {}, apps: {} };
  let conErrores = 0;
  for (const id of ids) {
    const nombre = nombreDe(id);
    const { d, errores } = await fotoDeApp(id, nombre, ultimaCon(historial, id), ultimaCon(historial, id, esAuditoria));
    foto.apps[id] = d;
    if (errores) conErrores++;
    console.log(`  ${nombre.padEnd(13)} v${d.version || '—'}  ${d.fase || 'sin fase'}  ${d.pct != null ? d.pct + ' %' : 'sin %'}  ${d.incAbiertas ?? '—'} abiertas  ${d.commits7d ?? '—'} commits/7d`);
  }
  if (conErrores > ids.length / 2) {
    throw new Error(`No se pudo leer GitHub en ${conErrores} de ${ids.length} apps; no se guarda ninguna foto.`);
  }

  // Suite: web de ArtCraft, lanzador y repositorios
  const sa = (anterior && anterior.suite) || {};
  try {
    const n = await contarAppsDeLaWeb();
    if (n != null) foto.suite.appsWeb = n;
    else { if (sa.appsWeb != null) foto.suite.appsWeb = sa.appsWeb; avisos.push('la lista de apps de la web de ArtCraft'); }
  } catch (e) {
    console.error(`  Web de ArtCraft → ${e.message}`);
    if (sa.appsWeb != null) foto.suite.appsWeb = sa.appsWeb;
    avisos.push('la web de ArtCraft');
  }
  try {
    const v = await leerVersion('craft-launcher');
    if (v) foto.suite.lanzador = v.version; else if (sa.lanzador) foto.suite.lanzador = sa.lanzador;
  } catch (e) {
    console.error(`  Lanzador → ${e.message}`);
    if (sa.lanzador) foto.suite.lanzador = sa.lanzador;
    avisos.push('la versión del lanzador');
  }
  let reposNuevos = [];
  try {
    foto.suite.repos = await leerReposDeStorytold();
    const previos = [...historial].reverse().find(s => s.suite && Array.isArray(s.suite.repos));
    if (previos) reposNuevos = foto.suite.repos.filter(r => !previos.suite.repos.includes(r));
  } catch (e) {
    console.error(`  Repositorios de storytold → ${e.message}`);
    avisos.push('la lista de repositorios de storytold');
  }

  // Noticias
  try { foto.noticias = await leerNoticias(); }
  catch (e) { console.error(`  Noticias → ${e.message}`); avisos.push('las noticias'); }

  foto.resumenIA = escribirResumen(foto, anterior, reposNuevos);
  if (avisos.length) foto.avisos = [...new Set(avisos)];
  console.log(`Resumen: ${foto.resumenIA}`);

  // Guardar: las fotos del robot, como mucho las últimas MAX_FOTOS_ROBOT
  const robot = unir(guardado.filter(s => s.origen === 'robot'), [foto]).slice(-MAX_FOTOS_ROBOT);
  fs.mkdirSync(path.dirname(ARCHIVO), { recursive: true });
  fs.writeFileSync(ARCHIVO, JSON.stringify({ formato: 1, actualizado: FECHA, historial: robot }, null, 1) + '\n');
  console.log(`Guardado en datos/historial.json (${robot.length} fotos del robot).`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main().catch(e => { console.error(`ERROR: ${e.message}`); process.exit(1); });
}
