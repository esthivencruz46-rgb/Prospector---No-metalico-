// RECORRIDO DE CAMPO (02/01/2027, pedido del usuario: «un botón de inicio y uno de finalizar; que se grabe el recorrido;
// en el punto donde estoy, poner una foto o un video —p. ej. 10 fotos en todo el recorrido, ubicadas—; al final un
// video decente y una lámina aparte»; «en los lugares no habrá señal»; «foto y video georreferenciados, brújula»).
//
// TODO se guarda en el celular y funciona sin señal: el GPS no necesita telefonía ni internet.
//   · IndexedDB «adjuntos»: el recorrido completo (`rec-<id>`, JSON) y cada foto o video tal cual (`rec-<id>-<n>`).
//   · localStorage «prospector-rmi:recorridos»: la lista (nombre, fecha, km, fotos) y el recorrido en curso.
//   Entran en la copia de seguridad (.prmi); los datos del camino SIEMPRE (son chicos), las fotos con los adjuntos.
// Son datos del geólogo: al servidor solo viajan dentro de la petición de la lámina (no se guardan allí).
//
// Cada foto/video lleva la posición del GPS al tocar el botón (si la última tiene más de 30 s, la siguiente que llegue,
// marcada «tomada después»), la altitud y la precisión del GPS, y el rumbo de la brújula (hacia dónde apuntaba la
// cámara, norte magnético: brujula.ts). Al exportar, las fotos salen con esos datos DENTRO del JPEG (EXIF GPS +
// GPSImgDirection), con el camino en GPX y KML y un cuadro CSV.
import { borrarAdjunto, guardarAdjunto, leerAdjunto, plataforma } from "./almacen";
import { cardinal } from "./brujula";
import { distanciaKm, utm } from "./geo";
import type { Fix } from "./gpsVivo";
import { guardarArchivo } from "./guardar";

/** [t ms, lat, lon, altitud GPS | null, precisión m | null] */
export type Punto = [number, number, number, number | null, number | null];

export type Ubic = "gps" | "ultima" | "pendiente" | "sin";

export interface Marca {
  id: string;                 // clave del archivo en IndexedDB: rec-<recorrido>-<n>
  n: number;
  tipo: "foto" | "video";
  t: number;                  // al tocar el botón
  lat: number | null;
  lon: number | null;
  alt: number | null;
  prec: number | null;
  rumbo: number | null;       // brújula: hacia dónde apuntaba la cámara (norte magnético)
  inclin: number | null;      // cámara: + arriba, − abajo
  ubic: Ubic;                 // gps = posición de ≤ 30 s · ultima = más vieja · pendiente = la siguiente que llegó · sin
  retraso?: number;           // s entre la toma y la posición usada (ultima / pendiente)
  nota: string;
  mini?: string;              // JPEG 160 px (data URL)
  nombre: string;             // nombre original del archivo
  tam: number;
  mime: string;
  dur?: number;               // s (videos)
}

export interface Recorrido {
  v: 1;
  id: string;
  nombre: string;
  nota: string;
  inicio: number;
  fin: number | null;
  estado: "grabando" | "pausado" | "terminado";
  pausas: [number, number | null][];
  tramos: Punto[][];          // cada pausa empieza un tramo nuevo
  marcas: Marca[];
  fuente: "app" | "navegador";
}

export interface ResumenRec {
  id: string;
  nombre: string;
  inicio: number;
  fin: number | null;
  estado: Recorrido["estado"];
  km: number;
  seg: number;
  fotos: number;
  videos: number;
  puntos: number;
}

const INDICE = "prospector-rmi:recorridos";
const ACTIVO = "prospector-rmi:recorrido-activo";
export const EVENTO = "prospector-recorridos";

// ------------------------------------------------------------------ guardar y leer
export function listarRecorridos(): ResumenRec[] {
  try {
    const x = JSON.parse(localStorage.getItem(INDICE) || "[]");
    return Array.isArray(x) ? x : [];
  } catch { return []; }
}

function guardarIndice(l: ResumenRec[]) {
  try { localStorage.setItem(INDICE, JSON.stringify(l)); } catch { /* lleno: el recorrido sigue en IndexedDB */ }
  window.dispatchEvent(new Event(EVENTO));
}

export function resumen(r: Recorrido): ResumenRec {
  const e = estadisticas(r);
  return { id: r.id, nombre: r.nombre, inicio: r.inicio, fin: r.fin, estado: r.estado, km: e.km, seg: e.grabadoSeg,
           fotos: e.fotos, videos: e.videos, puntos: e.puntos };
}

/** Guarda el recorrido completo en IndexedDB y su resumen en la lista. */
export async function guardarRecorrido(r: Recorrido): Promise<void> {
  await guardarAdjunto(`rec-${r.id}`, new Blob([JSON.stringify(r)], { type: "application/json" }));
  const l = listarRecorridos().filter((x) => x.id !== r.id);
  l.unshift(resumen(r));
  l.sort((a, b) => b.inicio - a.inicio);
  guardarIndice(l);
}

export async function leerRecorrido(id: string): Promise<Recorrido | null> {
  const b = await leerAdjunto(`rec-${id}`);
  if (!b) return null;
  try { return JSON.parse(await b.text()) as Recorrido; } catch { return null; }
}

export async function borrarRecorrido(id: string): Promise<void> {
  const r = await leerRecorrido(id);
  for (const m of r?.marcas ?? []) await borrarAdjunto(m.id).catch(() => undefined);
  await borrarAdjunto(`rec-${id}`).catch(() => undefined);
  if (activo() === id) marcarActivo(null);
  guardarIndice(listarRecorridos().filter((x) => x.id !== id));
}

export function activo(): string | null {
  try { return localStorage.getItem(ACTIVO); } catch { return null; }
}
export function marcarActivo(id: string | null) {
  try { if (id) localStorage.setItem(ACTIVO, id); else localStorage.removeItem(ACTIVO); } catch { /* sin almacenamiento */ }
}

export function nuevoRecorrido(): Recorrido {
  const ahora = Date.now();
  return {
    v: 1, id: "r" + ahora.toString(36), nombre: `Recorrido ${fechaPeru(ahora, true)}`, nota: "", inicio: ahora, fin: null,
    estado: "grabando", pausas: [], tramos: [[]], marcas: [], fuente: plataforma() === "app" ? "app" : "navegador",
  };
}

// ------------------------------------------------------------------ puntos del GPS
const distM = (la1: number, lo1: number, la2: number, lo2: number) => distanciaKm(la1, lo1, la2, lo2) * 1000;

/** ¿Se guarda esta posición? Limpia el camino: sin saltos del GPS, sin posiciones malas (±35 m; ±80 m si no llega
 *  nada mejor en 1 min) y sin miles de puntos cuando uno está quieto o va en carro. */
export function aceptarPunto(ult: Punto | null, f: Fix, inicioGrabacion: number): boolean {
  const prec = f.prec ?? 999;
  if (prec > 80) return false;
  if (!ult) return prec <= 35 || f.t - inicioGrabacion >= 60_000;
  const edad = (f.t - ult[0]) / 1000;
  if (edad <= 0) return false;
  if (prec > 35 && edad < 60) return false;
  const d = distM(ult[1], ult[2], f.lat, f.lon);
  if (d / edad > 70) return false;                       // salto del GPS (> 250 km/h)
  const v = f.vel ?? d / edad;
  const minimo = Math.min(40, Math.max(5, 0.6 * prec, v * 2));
  return d >= minimo || (edad >= 300 && d >= 2);
}

/** ¿Esta posición está a más de 70 m/s del último punto guardado? (salto del GPS) */
export function esSalto(ult: Punto, f: Fix): boolean {
  const edad = (f.t - ult[0]) / 1000;
  return edad > 0 && distM(ult[1], ult[2], f.lat, f.lon) / edad > 70;
}

/** Suma la posición al tramo en curso si pasa el filtro. `saltos` (se modifica) guarda las posiciones rechazadas por
 *  salto: si llegan 3 seguidas, precisas y coherentes entre sí, el equivocado era lo grabado (p. ej. la posición vieja
 *  que da el GPS al encenderse; en el emulador, la de fábrica en California, y todo lo demás se rechazaba para
 *  siempre): si el tramo tenía ≤ 3 puntos se descarta; si no, se abre un tramo nuevo (sin una línea falsa entre los dos). */
export function sumarPosicion(r: Recorrido, f: Fix, saltos: Fix[]): boolean {
  if (r.estado !== "grabando") return false;
  if (!r.tramos.length) r.tramos.push([]);
  const tr = r.tramos[r.tramos.length - 1];
  const desde = r.pausas.length ? (r.pausas[r.pausas.length - 1][1] ?? r.inicio) : r.inicio;
  const ult = tr.length ? tr[tr.length - 1] : null;
  if (aceptarPunto(ult, f, desde)) {
    tr.push(puntoDe(f));
    saltos.length = 0;
    return true;
  }
  if (!ult || (f.prec ?? 999) > 35 || !esSalto(ult, f)) return false;
  if (saltos.length && esSalto(puntoDe(saltos[saltos.length - 1]), f)) saltos.length = 0;   // tampoco sigue a la anterior
  saltos.push(f);
  if (saltos.length < 3) return false;
  if (tr.length <= 3) r.tramos.pop();
  r.tramos.push(saltos.map(puntoDe));
  saltos.length = 0;
  return true;
}

export const puntoDe = (f: Fix): Punto => [
  Math.round(f.t), Math.round(f.lat * 1e6) / 1e6, Math.round(f.lon * 1e6) / 1e6,
  f.alt == null ? null : Math.round(f.alt * 10) / 10, f.prec == null ? null : Math.round(f.prec * 10) / 10,
];

export function ultimoPunto(r: Recorrido): Punto | null {
  for (let i = r.tramos.length - 1; i >= 0; i--) {
    const t = r.tramos[i];
    if (t.length) return t[t.length - 1];
  }
  return null;
}

// ------------------------------------------------------------------ estadísticas (como backend/recorrido.py)
export interface Estad {
  km: number; seg: number; pausaSeg: number; grabadoSeg: number; altMin: number | null; altMax: number | null;
  sube: number; baja: number; puntos: number; fotos: number; videos: number; precMedia: number | null;
}

export function segundosPausa(r: Recorrido, ahora = Date.now()): number {
  return r.pausas.reduce((s, [a, b]) => s + Math.max(0, ((b ?? (r.fin ?? ahora)) - a) / 1000), 0);
}

export function estadisticas(r: Recorrido, ahora = Date.now()): Estad {
  let km = 0, puntos = 0, sube = 0, baja = 0, sp = 0, np = 0;
  let altMin: number | null = null, altMax: number | null = null;
  for (const tr of r.tramos) {
    puntos += tr.length;
    let ref: number | null = null;
    for (let i = 0; i < tr.length; i++) {
      const p = tr[i];
      if (i) km += distanciaKm(tr[i - 1][1], tr[i - 1][2], p[1], p[2]);
      if (p[4] != null) { sp += p[4]; np++; }
      const a = p[3];
      if (a == null) continue;
      altMin = altMin == null ? a : Math.min(altMin, a);
      altMax = altMax == null ? a : Math.max(altMax, a);
      if (ref == null) ref = a;
      else if (a - ref >= 5) { sube += a - ref; ref = a; }
      else if (ref - a >= 5) { baja += ref - a; ref = a; }
    }
  }
  const seg = Math.max(0, ((r.fin ?? ahora) - r.inicio) / 1000);
  const pausaSeg = segundosPausa(r, ahora);
  return {
    km, seg, pausaSeg, grabadoSeg: Math.max(0, seg - pausaSeg), altMin, altMax, sube, baja, puntos,
    fotos: r.marcas.filter((m) => m.tipo === "foto").length, videos: r.marcas.filter((m) => m.tipo === "video").length,
    precMedia: np ? sp / np : null,
  };
}

// ------------------------------------------------------------------ textos
export function fechaPeru(ms: number, conHora = false): string {
  return new Date(ms).toLocaleString("es-PE", {
    timeZone: "America/Lima", day: "2-digit", month: "2-digit", year: "numeric",
    ...(conHora ? { hour: "2-digit", minute: "2-digit", hour12: false } : {}),
  }).replace(",", "");
}
export const horaPeru = (ms: number, seg = false) => new Date(ms).toLocaleTimeString("es-PE", {
  timeZone: "America/Lima", hour: "2-digit", minute: "2-digit", ...(seg ? { second: "2-digit" } : {}), hour12: false });

export function duracion(seg: number): string {
  seg = Math.round(seg);
  const h = Math.floor(seg / 3600), m = Math.floor((seg % 3600) / 60), s = seg % 60;
  if (h) return `${h} h ${String(m).padStart(2, "0")} min`;
  if (m) return `${m} min ${String(s).padStart(2, "0")} s`;
  return `${s} s`;
}

export const km = (v: number) => (v < 10 ? v.toFixed(2) : v.toFixed(1)).replace(".", ",") + " km";

export function rumboTexto(r: number | null): string {
  return r == null ? "sin brújula" : `${Math.round(r) % 360}° ${cardinal(r)}`;
}

export function utmTexto(lat: number, lon: number): string {
  const u = utm(lat, lon);
  return `${u.zona} S ${Math.round(u.este)} E ${Math.round(u.norte)} N`;
}

export function ubicTexto(m: Marca): string {
  if (m.lat == null) return "sin posición del GPS";
  const partes = [m.prec != null ? `precisión ±${Math.round(m.prec)} m` : ""];
  if (m.ubic === "pendiente") partes.push(`posición tomada ${Math.round(m.retraso ?? 0)} s después`);
  if (m.ubic === "ultima") partes.push(`última posición (de hace ${Math.round(m.retraso ?? 0)} s)`);
  return partes.filter(Boolean).join(" · ");
}

// ------------------------------------------------------------------ mapa (sin redibujar toda la app)
export interface RecMapa {
  id: string;
  vivo: boolean;
  tramos: [number, number][][];      // [lat, lon]
  marcas: { id: string; n: number; tipo: "foto" | "video"; lat: number; lon: number; rumbo: number | null;
            mini?: string; t: number; nota: string; alt: number | null; prec: number | null }[];
  ultimo: [number, number] | null;
}
let mapaActual: RecMapa | null = null;
const oyentesMapa = new Set<(m: RecMapa | null) => void>();
export function publicarMapa(m: RecMapa | null) {
  mapaActual = m;
  oyentesMapa.forEach((f) => f(m));
}
export function suscribirMapa(f: (m: RecMapa | null) => void): () => void {
  oyentesMapa.add(f);
  f(mapaActual);
  return () => { oyentesMapa.delete(f); };
}
export function paraMapa(r: Recorrido, vivo: boolean): RecMapa {
  const u = ultimoPunto(r);
  return {
    id: r.id, vivo,
    tramos: r.tramos.filter((t) => t.length).map((t) => t.map((p) => [p[1], p[2]] as [number, number])),
    marcas: r.marcas.filter((m) => m.lat != null && m.lon != null).map((m) => ({
      id: m.id, n: m.n, tipo: m.tipo, lat: m.lat!, lon: m.lon!, rumbo: m.rumbo, mini: m.mini, t: m.t, nota: m.nota,
      alt: m.alt, prec: m.prec })),
    ultimo: u ? [u[1], u[2]] : null,
  };
}
// tocar una foto en el mapa → abrirla en el panel del recorrido
const oyentesMarca = new Set<(id: string) => void>();
export function pedirAbrirMarca(id: string) { oyentesMarca.forEach((f) => f(id)); }
export function alPedirMarca(f: (id: string) => void): () => void {
  oyentesMarca.add(f);
  return () => { oyentesMarca.delete(f); };
}

/** Recuadro [oeste, sur, este, norte] del camino y las fotos (null si no hay nada ubicado). */
export function recuadro(r: Recorrido): [number, number, number, number] | null {
  let o = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
  const ver = (la: number, lo: number) => { o = Math.min(o, lo); e = Math.max(e, lo); s = Math.min(s, la); n = Math.max(n, la); };
  r.tramos.forEach((t) => t.forEach((p) => ver(p[1], p[2])));
  r.marcas.forEach((m) => { if (m.lat != null && m.lon != null) ver(m.lat, m.lon); });
  return Number.isFinite(o) ? [o, s, e, n] : null;
}

// ------------------------------------------------------------------ archivos de las fotos y videos
const pad = (n: number, k = 2) => String(n).padStart(k, "0");
export function extension(m: Marca): string {
  const n = (m.nombre.match(/\.([a-z0-9]{2,4})$/i)?.[1] || "").toLowerCase();
  if (n) return n === "jpeg" ? "jpg" : n;
  if (m.mime.includes("png")) return "png";
  if (m.mime.includes("webm")) return "webm";
  if (m.mime.includes("quicktime")) return "mov";
  if (m.mime.includes("3gpp")) return "3gp";
  return m.tipo === "video" ? "mp4" : "jpg";
}
export function nombreArchivo(m: Marca): string {
  const h = horaPeru(m.t, true).replace(/:/g, "");
  return `${m.tipo === "video" ? "videos" : "fotos"}/${pad(m.n)}_${m.tipo}_${h}.${extension(m)}`;
}

/** Miniatura (160 px) y fotograma (≤ 1000 px, JPEG) del primer segundo de un video, con la misma técnica en el
 *  navegador y en el celular (<video> + canvas). null si el formato no se puede leer aquí. */
export async function fotogramaVideo(b: Blob, lado = 1000): Promise<{ img: string; mini: string; dur: number } | null> {
  const url = URL.createObjectURL(b);
  try {
    const v = document.createElement("video");
    v.muted = true; v.playsInline = true; v.preload = "auto"; v.src = url;
    await new Promise<void>((ok, mal) => {
      const t = window.setTimeout(() => mal(new Error("tiempo")), 15000);
      v.onloadeddata = () => { window.clearTimeout(t); ok(); };
      v.onerror = () => { window.clearTimeout(t); mal(new Error("formato")); };
    });
    const dur = Number.isFinite(v.duration) ? v.duration : 0;
    await new Promise<void>((ok) => {
      const t = window.setTimeout(ok, 4000);
      v.onseeked = () => { window.clearTimeout(t); ok(); };
      v.currentTime = Math.min(0.8, dur / 3 || 0);
    });
    const dibujar = (max: number) => {
      const k = Math.min(1, max / Math.max(v.videoWidth, v.videoHeight, 1));
      const c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(v.videoWidth * k)); c.height = Math.max(1, Math.round(v.videoHeight * k));
      c.getContext("2d")!.drawImage(v, 0, 0, c.width, c.height);
      return c.toDataURL("image/jpeg", max > 200 ? 0.82 : 0.6);
    };
    return { img: dibujar(lado), mini: dibujar(160), dur };
  } catch {
    return null;
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** Foto reducida (≤ lado px, JPEG, ya enderezada según su EXIF) como data URL: para la lámina y el video. */
export async function fotoReducida(b: Blob, lado = 1000, calidad = 0.82): Promise<string | null> {
  try {
    const im = await createImageBitmap(b, { imageOrientation: "from-image" } as ImageBitmapOptions);
    const k = Math.min(1, lado / Math.max(im.width, im.height, 1));
    const c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(im.width * k)); c.height = Math.max(1, Math.round(im.height * k));
    c.getContext("2d")!.drawImage(im, 0, 0, c.width, c.height);
    im.close();
    return c.toDataURL("image/jpeg", calidad);
  } catch { return null; }
}

// ------------------------------------------------------------------ EXIF GPS dentro del JPEG
function leerOrientacion(tiff: DataView): number | null {
  try {
    const le = tiff.getUint16(0) === 0x4949;
    const ifd = tiff.getUint32(4, le);
    const n = tiff.getUint16(ifd, le);
    for (let i = 0; i < n; i++) {
      const e = ifd + 2 + i * 12;
      if (tiff.getUint16(e, le) === 0x0112) return tiff.getUint16(e + 8, le);
    }
  } catch { /* EXIF raro: sin orientación */ }
  return null;
}

type Entrada = { tag: number; tipo: 1 | 2 | 3 | 4 | 5; valor: number[] | string };

/** IFD en formato TIFF little-endian: devuelve los bytes (entradas + datos) para la posición `base`. */
function armarIfd(ents: Entrada[], base: number, siguiente = 0): Uint8Array {
  ents.sort((a, b) => a.tag - b.tag);
  const cab = 2 + ents.length * 12 + 4;
  const buf = new DataView(new ArrayBuffer(cab));
  buf.setUint16(0, ents.length, true);
  const extra: Uint8Array[] = [];
  let extraLen = 0;
  ents.forEach((en, i) => {
    const o = 2 + i * 12;
    const bytes: number[] = [];
    let cuenta: number;
    if (en.tipo === 2) {
      const s = (en.valor as string) + "\0";
      for (let k = 0; k < s.length; k++) bytes.push(s.charCodeAt(k) & 0x7f);
      cuenta = s.length;
    } else {
      const v = en.valor as number[];
      cuenta = en.tipo === 5 ? v.length / 2 : v.length;
      for (const x of v) {
        if (en.tipo === 1) bytes.push(x & 0xff);
        else if (en.tipo === 3) bytes.push(x & 0xff, (x >> 8) & 0xff);
        else bytes.push(x & 0xff, (x >>> 8) & 0xff, (x >>> 16) & 0xff, (x >>> 24) & 0xff);
      }
    }
    buf.setUint16(o, en.tag, true);
    buf.setUint16(o + 2, en.tipo, true);
    buf.setUint32(o + 4, cuenta, true);
    if (bytes.length <= 4) {
      for (let k = 0; k < bytes.length; k++) buf.setUint8(o + 8 + k, bytes[k]);
    } else {
      buf.setUint32(o + 8, base + cab + extraLen, true);
      const b = new Uint8Array(bytes.length + (bytes.length % 2));
      b.set(bytes);
      extra.push(b);
      extraLen += b.length;
    }
  });
  buf.setUint32(cab - 4, siguiente, true);
  const out = new Uint8Array(cab + extraLen);
  out.set(new Uint8Array(buf.buffer), 0);
  let o = cab;
  for (const b of extra) { out.set(b, o); o += b.length; }
  return out;
}

const racional = (v: number, den = 1000000): number[] => [Math.round(Math.abs(v) * den), den];
function gmsRacional(g: number): number[] {
  const a = Math.abs(g);
  const d = Math.floor(a), mf = (a - d) * 60, m = Math.floor(mf), s = (mf - m) * 60;
  return [d, 1, m, 1, Math.round(s * 10000), 10000];
}

/** El JPEG con un EXIF nuevo: posición (GPSLatitude/Longitude/Altitude), precisión (GPSHPositioningError), fecha y
 *  hora (UTC en GPS, hora del Perú en DateTimeOriginal) y rumbo de la cámara (GPSImgDirection, norte magnético «M»).
 *  Conserva la orientación del EXIF original (si no, la foto saldría girada). Si no es un JPEG, lo devuelve igual. */
export async function conExifGps(foto: Blob, m: Marca): Promise<Blob> {
  if (m.lat == null || m.lon == null) return foto;
  const buf = new Uint8Array(await foto.arrayBuffer());
  if (buf[0] !== 0xff || buf[1] !== 0xd8) return foto;
  let orient: number | null = null;
  const quedan: Uint8Array[] = [];
  let i = 2;
  let app0: Uint8Array | null = null;
  while (i + 4 <= buf.length && buf[i] === 0xff) {
    const marca = buf[i + 1];
    if (marca === 0xda || marca === 0xd9) break;            // inicio de la imagen: lo demás va tal cual
    const largo = (buf[i + 2] << 8) | buf[i + 3];
    const seg = buf.subarray(i, i + 2 + largo);
    const esExif = marca === 0xe1 && largo > 8 && String.fromCharCode(...seg.subarray(4, 8)) === "Exif";
    if (esExif) orient ??= leerOrientacion(new DataView(seg.buffer, seg.byteOffset + 10, seg.length - 10));
    else if (marca === 0xe0 && !app0) app0 = seg;
    else quedan.push(seg);
    i += 2 + largo;
  }
  const d = new Date(m.t);
  const p2 = (n: number) => String(n).padStart(2, "0");
  const peru = new Date(m.t - 5 * 3600_000);
  const local = `${peru.getUTCFullYear()}:${p2(peru.getUTCMonth() + 1)}:${p2(peru.getUTCDate())} ${p2(peru.getUTCHours())}:${p2(peru.getUTCMinutes())}:${p2(peru.getUTCSeconds())}`;
  const gps: Entrada[] = [
    { tag: 0x0000, tipo: 1, valor: [2, 3, 0, 0] },
    { tag: 0x0001, tipo: 2, valor: m.lat < 0 ? "S" : "N" },
    { tag: 0x0002, tipo: 5, valor: gmsRacional(m.lat) },
    { tag: 0x0003, tipo: 2, valor: m.lon < 0 ? "W" : "E" },
    { tag: 0x0004, tipo: 5, valor: gmsRacional(m.lon) },
    { tag: 0x0007, tipo: 5, valor: [d.getUTCHours(), 1, d.getUTCMinutes(), 1, d.getUTCSeconds(), 1] },
    { tag: 0x0012, tipo: 2, valor: "WGS-84" },
    { tag: 0x001d, tipo: 2, valor: `${d.getUTCFullYear()}:${p2(d.getUTCMonth() + 1)}:${p2(d.getUTCDate())}` },
  ];
  if (m.alt != null) gps.push({ tag: 0x0005, tipo: 1, valor: [m.alt < 0 ? 1 : 0] }, { tag: 0x0006, tipo: 5, valor: racional(m.alt, 100) });
  if (m.rumbo != null) gps.push({ tag: 0x0010, tipo: 2, valor: "M" }, { tag: 0x0011, tipo: 5, valor: racional(((m.rumbo % 360) + 360) % 360, 100) });
  if (m.prec != null) gps.push({ tag: 0x001f, tipo: 5, valor: racional(m.prec, 100) });
  // IFD0 → Exif IFD → GPS IFD (posiciones desde el inicio del TIFF)
  const ifd0Tmp: Entrada[] = [
    { tag: 0x0131, tipo: 2, valor: "Prospector RMI" },
    { tag: 0x0132, tipo: 2, valor: local },
    { tag: 0x8769, tipo: 4, valor: [0] },
    { tag: 0x8825, tipo: 4, valor: [0] },
  ];
  if (orient != null) ifd0Tmp.push({ tag: 0x0112, tipo: 3, valor: [orient] });
  const exifEnt: Entrada[] = [
    { tag: 0x9003, tipo: 2, valor: local },
    { tag: 0x9011, tipo: 2, valor: "-05:00" },
  ];
  const largo0 = armarIfd(ifd0Tmp.map((e) => ({ ...e })), 8).length;
  const exifPos = 8 + largo0;
  const exifBytes = armarIfd(exifEnt, exifPos);
  const gpsPos = exifPos + exifBytes.length;
  const ifd0 = armarIfd(ifd0Tmp.map((e) => e.tag === 0x8769 ? { ...e, valor: [exifPos] } : e.tag === 0x8825 ? { ...e, valor: [gpsPos] } : { ...e }), 8);
  const gpsBytes = armarIfd(gps, gpsPos);
  const tiff = new Uint8Array(8 + ifd0.length + exifBytes.length + gpsBytes.length);
  tiff.set([0x49, 0x49, 0x2a, 0x00, 0x08, 0x00, 0x00, 0x00], 0);
  tiff.set(ifd0, 8); tiff.set(exifBytes, exifPos); tiff.set(gpsBytes, gpsPos);
  const app1 = new Uint8Array(4 + 6 + tiff.length);
  const L = 2 + 6 + tiff.length;
  app1.set([0xff, 0xe1, (L >> 8) & 0xff, L & 0xff, 0x45, 0x78, 0x69, 0x66, 0, 0], 0);
  app1.set(tiff, 10);
  const partes: BlobPart[] = [new Uint8Array([0xff, 0xd8])];
  if (app0) partes.push(app0.slice());
  partes.push(app1);
  for (const q of quedan) partes.push(q.slice());
  partes.push(buf.slice(i));
  return new Blob(partes, { type: "image/jpeg" });
}

// ------------------------------------------------------------------ GPX, KML y CSV
const esc = (s: string) => s.replace(/[<>&"']/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;", "'": "&apos;" }[c]!));
const iso = (ms: number) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");

export function gpx(r: Recorrido): string {
  const l: string[] = [`<?xml version="1.0" encoding="UTF-8"?>`,
    `<gpx version="1.1" creator="Prospector RMI" xmlns="http://www.topografix.com/GPX/1/1">`,
    `<metadata><name>${esc(r.nombre)}</name><time>${iso(r.inicio)}</time></metadata>`];
  for (const m of r.marcas) {
    if (m.lat == null || m.lon == null) continue;
    const desc = [`${m.tipo === "video" ? "Video" : "Foto"} N.º ${m.n}`, `rumbo ${rumboTexto(m.rumbo)} (magnético)`,
                  m.prec != null ? `±${Math.round(m.prec)} m` : "", m.nota].filter(Boolean).join(" · ");
    l.push(`<wpt lat="${m.lat.toFixed(6)}" lon="${m.lon.toFixed(6)}">${m.alt != null ? `<ele>${m.alt.toFixed(1)}</ele>` : ""}`
      + `<time>${iso(m.t)}</time><name>${m.tipo === "video" ? "Video" : "Foto"} ${m.n}</name><desc>${esc(desc)}</desc>`
      + `<link href="${esc(nombreArchivo(m))}"><text>${esc(nombreArchivo(m))}</text></link>`
      + `<sym>${m.tipo === "video" ? "Movie" : "Photo"}</sym></wpt>`);
  }
  l.push(`<trk><name>${esc(r.nombre)}</name>`);
  for (const t of r.tramos) {
    if (!t.length) continue;
    l.push("<trkseg>");
    for (const p of t) l.push(`<trkpt lat="${p[1].toFixed(6)}" lon="${p[2].toFixed(6)}">${p[3] != null ? `<ele>${p[3].toFixed(1)}</ele>` : ""}<time>${iso(p[0])}</time></trkpt>`);
    l.push("</trkseg>");
  }
  l.push("</trk>", "</gpx>");
  return l.join("\n");
}

export function kml(r: Recorrido): string {
  const l: string[] = [`<?xml version="1.0" encoding="UTF-8"?>`, `<kml xmlns="http://www.opengis.net/kml/2.2"><Document>`,
    `<name>${esc(r.nombre)}</name>`,
    `<Style id="camino"><LineStyle><color>ff8533ff</color><width>4</width></LineStyle></Style>`,
    `<Style id="pausa"><LineStyle><color>ffafa39c</color><width>2</width></LineStyle></Style>`,
    `<Style id="foto"><IconStyle><color>ffeb6325</color><Icon><href>http://maps.google.com/mapfiles/kml/shapes/camera.png</href></Icon></IconStyle></Style>`,
    `<Style id="video"><IconStyle><color>ffed3a7c</color><Icon><href>http://maps.google.com/mapfiles/kml/shapes/movies.png</href></Icon></IconStyle></Style>`,
    `<Folder><name>Camino</name>`];
  r.tramos.filter((t) => t.length > 1).forEach((t, k) => l.push(`<Placemark><name>Tramo ${k + 1}</name><styleUrl>#camino</styleUrl>`
    + `<LineString><tessellate>1</tessellate><coordinates>${t.map((p) => `${p[2]},${p[1]}${p[3] != null ? "," + p[3] : ""}`).join(" ")}</coordinates></LineString></Placemark>`));
  l.push(`</Folder><Folder><name>Fotos y videos</name>`);
  for (const m of r.marcas) {
    if (m.lat == null || m.lon == null) continue;
    const arch = nombreArchivo(m);
    const html = (m.tipo === "foto" ? `<img src="${esc(arch)}" width="480"/><br/>` : `<a href="${esc(arch)}">${esc(arch)}</a><br/>`)
      + `${fechaPeru(m.t, true)} · rumbo ${rumboTexto(m.rumbo)} (norte magnético)`
      + `${m.alt != null ? ` · alt. GPS ${Math.round(m.alt)} m` : ""}${m.prec != null ? ` · ±${Math.round(m.prec)} m` : ""}`
      + `<br/>UTM ${utmTexto(m.lat, m.lon)}${m.nota ? `<br/>${esc(m.nota)}` : ""}`;
    l.push(`<Placemark><name>${m.tipo === "video" ? "Video" : "Foto"} ${m.n}</name><styleUrl>#${m.tipo}</styleUrl>`
      + `<description><![CDATA[${html}]]></description>`
      + `<ExtendedData><Data name="rumbo_magnetico"><value>${m.rumbo == null ? "" : m.rumbo.toFixed(0)}</value></Data>`
      + `<Data name="archivo"><value>${esc(arch)}</value></Data></ExtendedData>`
      + `<Point><coordinates>${m.lon},${m.lat}</coordinates></Point></Placemark>`);
  }
  l.push(`</Folder></Document></kml>`);
  return l.join("\n");
}

export function csv(r: Recorrido): string {
  const cab = ["n", "tipo", "archivo", "fecha_hora_peru", "latitud", "longitud", "zona_utm", "este", "norte", "altitud_gps_m",
               "precision_m", "rumbo_magnetico", "rumbo_cardinal", "inclinacion_camara", "ubicacion", "duracion_s", "nota"];
  const filas = [cab.join(";")];
  for (const m of r.marcas) {
    const u = m.lat != null && m.lon != null ? utm(m.lat, m.lon) : null;
    filas.push([m.n, m.tipo, nombreArchivo(m), fechaPeru(m.t, true), m.lat?.toFixed(6) ?? "", m.lon?.toFixed(6) ?? "",
      u ? `${u.zona}S` : "", u ? Math.round(u.este) : "", u ? Math.round(u.norte) : "", m.alt?.toFixed(1) ?? "",
      m.prec?.toFixed(1) ?? "", m.rumbo?.toFixed(0) ?? "", m.rumbo != null ? cardinal(m.rumbo) : "",
      m.inclin?.toFixed(0) ?? "", m.ubic, m.dur?.toFixed(1) ?? "", `"${m.nota.replace(/"/g, '""')}"`].join(";"));
  }
  return "\ufeff" + filas.join("\r\n");
}

// ------------------------------------------------------------------ ZIP (sin comprimir: las fotos ya lo están)
const TABLA_CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();
async function crc32(b: Blob): Promise<number> {
  let c = 0xffffffff;
  const PASO = 4 << 20;                    // por partes: un video de 200 MB no entra entero en la memoria del celular
  for (let i = 0; i < b.size; i += PASO) {
    const a = new Uint8Array(await b.slice(i, i + PASO).arrayBuffer());
    for (let j = 0; j < a.length; j++) c = TABLA_CRC[(c ^ a[j]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

export async function zip(archivos: { nombre: string; datos: Blob }[], avance?: (k: number, n: number) => void): Promise<Blob> {
  const partes: BlobPart[] = [];
  const central: Uint8Array<ArrayBuffer>[] = [];
  let off = 0;
  const ahora = new Date();
  const hora = (ahora.getHours() << 11) | (ahora.getMinutes() << 5) | (ahora.getSeconds() >> 1);
  const dia = ((ahora.getFullYear() - 1980) << 9) | ((ahora.getMonth() + 1) << 5) | ahora.getDate();
  for (let k = 0; k < archivos.length; k++) {
    const a = archivos[k];
    avance?.(k, archivos.length);
    const nom = new TextEncoder().encode(a.nombre);
    const crc = await crc32(a.datos);
    const tam = a.datos.size;
    const loc = new DataView(new ArrayBuffer(30));
    loc.setUint32(0, 0x04034b50, true); loc.setUint16(4, 20, true); loc.setUint16(6, 0x0800, true); loc.setUint16(8, 0, true);
    loc.setUint16(10, hora, true); loc.setUint16(12, dia, true); loc.setUint32(14, crc, true);
    loc.setUint32(18, tam, true); loc.setUint32(22, tam, true); loc.setUint16(26, nom.length, true); loc.setUint16(28, 0, true);
    partes.push(loc.buffer, nom, a.datos);
    const cen = new DataView(new ArrayBuffer(46));
    cen.setUint32(0, 0x02014b50, true); cen.setUint16(4, 20, true); cen.setUint16(6, 20, true); cen.setUint16(8, 0x0800, true);
    cen.setUint16(10, 0, true); cen.setUint16(12, hora, true); cen.setUint16(14, dia, true); cen.setUint32(16, crc, true);
    cen.setUint32(20, tam, true); cen.setUint32(24, tam, true); cen.setUint16(28, nom.length, true);
    cen.setUint32(42, off, true);
    central.push(new Uint8Array(cen.buffer), nom);
    off += 30 + nom.length + tam;
  }
  const tamCentral = central.reduce((s, b) => s + b.length, 0);
  const fin = new DataView(new ArrayBuffer(22));
  fin.setUint32(0, 0x06054b50, true); fin.setUint16(8, archivos.length, true); fin.setUint16(10, archivos.length, true);
  fin.setUint32(12, tamCentral, true); fin.setUint32(16, off, true);
  avance?.(archivos.length, archivos.length);
  return new Blob([...partes, ...central, fin.buffer], { type: "application/zip" });
}

// ------------------------------------------------------------------ guardar archivos grandes
function base64(b: Blob): Promise<string> {
  return new Promise((ok, mal) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(",", 2)[1] ?? "");
    r.onerror = () => mal(r.error);
    r.readAsDataURL(b);
  });
}

/** Celular: Documentos/Prospector RMI/Recorridos/<nombre> escrito por partes (videos de cientos de MB) y la hoja
 *  «Compartir» (WhatsApp, Drive…). Laptop: descarga normal. Devuelve dónde quedó. */
export async function guardarGrande(blob: Blob, nombre: string, compartir = true): Promise<string> {
  const limpio = nombre.replace(/[\\/:*?"<>|]+/g, "_");
  if (plataforma() !== "app") {
    await guardarArchivo(blob, limpio);
    return `Descargas › ${limpio}`;
  }
  const { Filesystem, Directory } = await import("@capacitor/filesystem");
  try { await Filesystem.requestPermissions(); } catch { /* Android ≥ 11 no lo necesita */ }
  const ruta = `Prospector RMI/Recorridos/${limpio}`;
  const PARTE = 3 * 1024 * 1024;              // múltiplo de 3: cada trozo en base64 se decodifica solo
  for (let o = 0; o < blob.size || o === 0; o += PARTE) {
    const data = await base64(blob.slice(o, o + PARTE));
    if (o === 0) await Filesystem.writeFile({ path: ruta, data, directory: Directory.Documents, recursive: true });
    else await Filesystem.appendFile({ path: ruta, data, directory: Directory.Documents });
    if (blob.size === 0) break;
  }
  if (compartir) {
    try {
      const { uri } = await Filesystem.getUri({ path: ruta, directory: Directory.Documents });
      const { Share } = await import("@capacitor/share");
      await Share.share({ title: limpio, files: [uri], dialogTitle: "Enviar o guardar" });
    } catch { /* cerró «Compartir»: el archivo ya quedó en Documentos */ }
  }
  return `Documentos › Prospector RMI › Recorridos › ${limpio}`;
}

/** ZIP con todo lo del recorrido: fotos con GPS y rumbo dentro (EXIF), videos, camino en GPX y KML, cuadro CSV. */
export async function exportarZip(r: Recorrido, avance?: (txt: string) => void): Promise<{ blob: Blob; faltan: number }> {
  const arch: { nombre: string; datos: Blob }[] = [];
  let faltan = 0;
  for (const m of r.marcas) {
    avance?.(`Preparando ${m.tipo === "video" ? "el video" : "la foto"} N.º ${m.n}…`);
    const b = await leerAdjunto(m.id);
    if (!b) { faltan++; continue; }
    const datos = m.tipo === "foto" && /jpe?g/i.test(b.type || m.mime || "jpeg") ? await conExifGps(b, m) : b;
    arch.push({ nombre: nombreArchivo(m), datos });
  }
  arch.push({ nombre: "recorrido.gpx", datos: new Blob([gpx(r)], { type: "application/gpx+xml" }) });
  arch.push({ nombre: "recorrido.kml", datos: new Blob([kml(r)], { type: "application/vnd.google-earth.kml+xml" }) });
  arch.push({ nombre: "fotos_y_videos.csv", datos: new Blob([csv(r)], { type: "text/csv" }) });
  const blob = await zip(arch, (k, n) => avance?.(`Armando el ZIP (${k} de ${n})…`));
  return { blob, faltan };
}

export function nombreSeguroRec(r: Recorrido): string {
  return r.nombre.replace(/[\\/:*?"<>|]+/g, "-").replace(/\s+/g, "_").slice(0, 60) || "recorrido";
}

/** Lo que va al servidor para la lámina: tramos [lon, lat, t, alt, prec] y marcas con su foto reducida (≤ 1000 px). */
export async function paraServidor(r: Recorrido, conImagenes: boolean): Promise<Record<string, unknown>> {
  const marcas = [];
  for (const m of r.marcas) {
    if (m.lat == null || m.lon == null) continue;
    let img: string | null = null;
    if (conImagenes) {
      const b = await leerAdjunto(m.id);
      if (b) img = m.tipo === "video" ? (await fotogramaVideo(b))?.img ?? null : await fotoReducida(b);
    }
    marcas.push({ n: m.n, tipo: m.tipo, lat: m.lat, lon: m.lon, t: m.t, alt: m.alt, prec: m.prec, rumbo: m.rumbo,
                  inclin: m.inclin, ubic: m.ubic, nota: m.nota, dur: m.dur, archivo: nombreArchivo(m), img });
  }
  return {
    nombre: r.nombre, nota: r.nota, inicio: r.inicio, fin: r.fin ?? Date.now(), pausa_seg: segundosPausa(r),
    tramos: r.tramos.filter((t) => t.length).map((t) => t.map((p) => [p[2], p[1], p[0], p[3], p[4]])),
    marcas,
  };
}
