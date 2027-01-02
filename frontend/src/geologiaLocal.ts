// Geología SIN INTERNET (08/12/2026, pedido del usuario: «la geología debe estar descargada»).
// La copia completa de INGEMMET (1:50 000 y 1:100 000, todo el Perú) va DENTRO de la app en
// public/geologia/ (backend/scripts/geologia_offline.py): un archivo por recuadro de 0,5°, polígonos
// en polilínea de Google y la ficha de cada unidad (nombre, símbolo, litología, descripción, color
// oficial del renderer de GEOCATMIN, clase A/B/C para «rocas silíceas»).
// `CapaGeoHibrida` = la capa de GEOCATMIN cuando hay conexión y esta copia cuando no la hay
// (o si el usuario pide usarla siempre). Se dibuja en canvas: cientos de polígonos sin trabar el celular.
import L from "leaflet";

type Unidad = [string, string, string, string, string, string]; // unidad, símbolo, litología, descripción, color, clase
interface Hoja { u: Unidad[]; p: [number, number, string[][]][] }
interface Indice { fecha: Record<string, string>; paso: number; hojas: Record<string, string[]> }

const BASE = `${import.meta.env.BASE_URL}geologia/`;
let indice: Promise<Indice | null> | null = null;
function leerIndice(): Promise<Indice | null> {
  if (!indice) indice = fetch(`${BASE}indice.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  return indice;
}
/** fecha de la copia descargada (para mostrarla) o null si la app no la trae */
export async function fechaGeologiaLocal(): Promise<string | null> {
  const i = await leerIndice();
  return i ? i.fecha.completo_50K || i.fecha.completo_100K || null : null;
}

const cacheHojas = new Map<string, Promise<Hoja | null>>();
function leerHoja(escala: string, h: string): Promise<Hoja | null> {
  const k = `${escala}/${h}`;
  let p = cacheHojas.get(k);
  if (!p) {
    p = fetch(`${BASE}${k}.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    cacheHojas.set(k, p);
    if (cacheHojas.size > 40) cacheHojas.delete(cacheHojas.keys().next().value as string);
  }
  return p;
}

export function decodificar(s: string): L.LatLngTuple[] {
  const out: L.LatLngTuple[] = [];
  let i = 0, lat = 0, lon = 0;
  while (i < s.length) {
    for (let c = 0; c < 2; c++) {
      let res = 0, sh = 0, b: number;
      do { b = s.charCodeAt(i++) - 63; res |= (b & 0x1f) << sh; sh += 5; } while (b >= 0x20);
      const d = res & 1 ? ~(res >> 1) : res >> 1;
      if (c === 0) lat += d; else lon += d;
    }
    out.push([lat / 1e5, lon / 1e5]);
  }
  return out;
}

const CAMPO_LOCAL: Record<string, number> = { UNIDAD: 0, NAME: 1, ETIQUETA: 1, LITOLOGIA: 2, LITO1: 2, DESCRIP: 3 };
const escRx = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** El filtro de la materia prima que recibe GEOCATMIN (`UPPER(CAMPO) LIKE '…'` unidos con OR, materias_primas.py)
 *  evaluado sobre la ficha guardada en la app (28/12/2026): sin internet, «rocas de interés» sigue a la materia prima
 *  elegida (antes mostraba siempre la arena silícea). null si no hay filtro que entender. */
export function predicadoSql(sql: string | null | undefined): ((u: Unidad) => boolean) | null {
  if (!sql) return null;
  const pruebas: [number, RegExp][] = [];
  for (const m of sql.matchAll(/UPPER\((\w+)\)\s+LIKE\s+'((?:[^']|'')*)'/gi)) {
    const i = CAMPO_LOCAL[m[1].toUpperCase()];
    if (i === undefined) continue;
    const patron = m[2].replace(/''/g, "'").split("%").map((t) => t.split("_").map(escRx).join(".")).join("[\\s\\S]*");
    pruebas.push([i, new RegExp(`^${patron}$`)]);
  }
  if (!pruebas.length) return null;
  return (u) => pruebas.some(([i, rx]) => rx.test((u[i] || "").toUpperCase()));
}

/** Copia local de una escala; `silicea` = solo rocas de interés: clase A/B/C guardada (arena silícea) o, con
 *  `setFiltro`, el filtro de otra materia prima. */
export class CapaGeoLocal extends L.Layer {
  private grupo = L.layerGroup();
  private porHoja = new Map<string, number[]>();
  private pols = new Map<number, { capa: L.Polygon; usos: number }>();
  private render: L.Canvas | null = null;
  private opacidad: number;
  private turno = 0;
  private filtro: ((u: Unidad) => boolean) | null = null;
  private claveFiltro = "";

  constructor(private escala: "50K" | "100K", private silicea: boolean, opacidad: number, private panel = "geologia") {
    super();
    this.opacidad = opacidad;
  }

  onAdd(m: L.Map): this {
    this.render = L.canvas({ pane: this.panel, padding: 0.3 });
    this.grupo.addTo(m);
    m.on("moveend", this.actualizar, this);
    this.actualizar();
    return this;
  }

  onRemove(m: L.Map): this {
    m.off("moveend", this.actualizar, this);
    this.grupo.clearLayers();
    m.removeLayer(this.grupo);
    this.porHoja.clear();
    this.pols.clear();
    return this;
  }

  setOpacity(o: number): this {
    this.opacidad = o;
    this.pols.forEach(({ capa }) => capa.setStyle({ fillOpacity: o, opacity: Math.min(1, o + 0.25) }));
    return this;
  }

  /** null = clase A/B/C guardada (arena silícea); con SQL = la materia prima elegida (`predicadoSql`). */
  setFiltro(sql: string | null): this {
    const clave = this.silicea ? (sql ?? "") : "";
    if (clave === this.claveFiltro) return this;
    this.claveFiltro = clave;
    this.filtro = this.silicea ? predicadoSql(sql) : null;
    this.grupo.clearLayers(); this.porHoja.clear(); this.pols.clear();   // se vuelve a armar con el filtro nuevo
    if ((this as any)._map) this.actualizar();
    return this;
  }

  private async actualizar() {
    const m = (this as any)._map as L.Map | undefined;
    if (!m) return;
    const turno = ++this.turno;
    const idx = await leerIndice();
    if (!idx || turno !== this.turno || !(this as any)._map) return;
    // la 1:50 000 desde zoom 10 y la 1:100 000 desde 8 (más lejos serían decenas de miles de polígonos)
    const z = m.getZoom();
    const visibles = new Set<string>();
    if (z >= (this.escala === "50K" ? 10 : 8)) {
      const b = m.getBounds().pad(0.15), paso = idx.paso;
      const hay = new Set(idx.hojas[this.escala] || []);
      for (let ix = Math.floor(b.getWest() / paso); ix <= Math.floor(b.getEast() / paso); ix++)
        for (let iy = Math.floor(b.getSouth() / paso); iy <= Math.floor(b.getNorth() / paso); iy++) {
          const h = `${ix}_${iy}`;
          if (hay.has(h)) visibles.add(h);
        }
    }
    for (const h of [...this.porHoja.keys()]) if (!visibles.has(h)) this.quitarHoja(h);
    const nuevas = [...visibles].filter((h) => !this.porHoja.has(h));
    const datos = await Promise.all(nuevas.map((h) => leerHoja(this.escala, h)));
    // si el mapa se movió mientras se leían, manda la lectura más reciente (las hojas quedan en caché)
    if (turno !== this.turno || !(this as any)._map) return;
    nuevas.forEach((h, k) => { const d = datos[k]; if (d && !this.porHoja.has(h)) this.ponerHoja(h, d); });
  }

  private ponerHoja(h: string, d: Hoja) {
    const ids: number[] = [];
    for (const [oid, iu, anillos] of d.p) {
      const u = d.u[iu];
      if (this.silicea && !(this.filtro ? this.filtro(u) : u[5])) continue;
      ids.push(oid);
      const ya = this.pols.get(oid);
      if (ya) { ya.usos++; continue; }
      // sin ficha emergente ni «hit-test» (26/12/2026): la ficha sale con «Ver información» de la tarjeta de la
      // cuadrícula (unidadesEnPunto), así el canvas no revisa cientos de polígonos en cada movimiento del ratón
      const capa = L.polygon(anillos.map((a) => a.map(decodificar)), {
        renderer: this.render!, pane: this.panel, color: "#3f3f46", weight: 0.6, interactive: false,
        opacity: Math.min(1, this.opacidad + 0.25), fillColor: u[4], fillOpacity: this.opacidad,
      });
      this.pols.set(oid, { capa, usos: 1 });
      this.grupo.addLayer(capa);
    }
    this.porHoja.set(h, ids);
  }

  private quitarHoja(h: string) {
    for (const oid of this.porHoja.get(h) || []) {
      const p = this.pols.get(oid);
      if (!p) continue;
      if (--p.usos <= 0) { this.grupo.removeLayer(p.capa); this.pols.delete(oid); }
    }
    this.porHoja.delete(h);
  }
}

/** Polígonos de la geología guardada en la app que tocan el recuadro (fondo del video del recorrido SIN internet,
 *  02/01/2027): primero la 1:100 000 y encima la 1:50 000, con el color oficial de cada unidad. [] si la app no trae
 *  la copia (la versión web no la trae). */
export async function poligonosEnRecuadro(o: number, s: number, e: number, n: number, max = 6000):
  Promise<{ anillos: L.LatLngTuple[][]; color: string }[]> {
  const idx = await leerIndice();
  if (!idx) return [];
  const out: { anillos: L.LatLngTuple[][]; color: string }[] = [];
  for (const escala of ["100K", "50K"] as const) {
    const hay = new Set(idx.hojas[escala] || []), paso = idx.paso;
    for (let ix = Math.floor(o / paso); ix <= Math.floor(e / paso); ix++)
      for (let iy = Math.floor(s / paso); iy <= Math.floor(n / paso); iy++) {
        const h = `${ix}_${iy}`;
        if (!hay.has(h)) continue;
        const d = await leerHoja(escala, h);
        if (!d) continue;
        for (const [, iu, anillos] of d.p) {
          const dec = anillos.flatMap((parte) => parte.map(decodificar));     // partes → anillos (se pintan con «evenodd»)
          let po = Infinity, ps = Infinity, pe = -Infinity, pn = -Infinity;
          for (const an of dec) for (const [la, lo] of an) { po = Math.min(po, lo); pe = Math.max(pe, lo); ps = Math.min(ps, la); pn = Math.max(pn, la); }
          if (pe < o || po > e || pn < s || ps > n) continue;
          out.push({ anillos: dec, color: d.u[iu][4] });
          if (out.length >= max) return out;
        }
      }
  }
  return out;
}

// ---- «Ver información» sin conexión (26/12/2026): unidades de la copia de la app en un punto
function dentroAnillo(a: L.LatLngTuple[], lat: number, lon: number): boolean {
  let c = false;
  for (let i = 0, j = a.length - 1; i < a.length; j = i++) {
    const [yi, xi] = a[i], [yj, xj] = a[j];
    if ((yi > lat) !== (yj > lat) && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
}

function contiene(partes: string[][], lat: number, lon: number): boolean {
  for (const parte of partes) {
    const ext = decodificar(parte[0]);
    let s = 90, n = -90, w = 180, e = -180;
    for (const [la, lo] of ext) { if (la < s) s = la; if (la > n) n = la; if (lo < w) w = lo; if (lo > e) e = lo; }
    if (lat < s || lat > n || lon < w || lon > e || !dentroAnillo(ext, lat, lon)) continue;
    if (parte.slice(1).some((h) => dentroAnillo(decodificar(h), lat, lon))) continue;
    return true;
  }
  return false;
}

export interface UnidadLocal { escala: "50K" | "100K"; unidad: string; simbolo: string; litologia: string; descripcion: string; clase: string }

/** Unidades 1:50 000 y 1:100 000 de la copia de la app en el punto (null si la app no trae la copia). */
export async function unidadesEnPunto(lat: number, lon: number): Promise<{ fecha: string; unidades: UnidadLocal[] } | null> {
  const idx = await leerIndice();
  if (!idx) return null;
  const h = `${Math.floor(lon / idx.paso)}_${Math.floor(lat / idx.paso)}`;
  const unidades: UnidadLocal[] = [];
  for (const escala of ["50K", "100K"] as const) {
    if (!(idx.hojas[escala] || []).includes(h)) continue;
    const d = await leerHoja(escala, h);
    if (!d) continue;
    for (const [, iu, partes] of d.p) {
      if (!contiene(partes, lat, lon)) continue;
      const u = d.u[iu];
      unidades.push({ escala, unidad: u[0], simbolo: u[1], litologia: u[2], descripcion: u[3], clase: u[5] });
      break;
    }
  }
  return { fecha: idx.fecha.completo_50K || idx.fecha.completo_100K || "", unidades };
}

/** SIN INTERNET: rocas de interés de la 1:100 000 (clase A/B/C guardada) SOLO donde no hay ningún polígono de la
 *  1:50 000 (19/12/2026: en las zonas sin hoja 50K la capa quedaba vacía). Se pinta en un canvas del tamaño de la
 *  vista: primero la 100K y luego se BORRA todo lo que cubre la 50K (relleno + borde de 4 px para cerrar resquicios).
 *  Desde zoom 10, como la 1:50 000 local. */
export class CapaGeoLocalHuecos extends L.Layer {
  private lienzo: HTMLCanvasElement | null = null;
  private turno = 0;
  private filtro: ((u: Unidad) => boolean) | null = null;
  private claveFiltro = "";
  constructor(private opacidad: number, private panel = "geologiaSi") { super(); }

  /** null = clase A/B/C de la arena silícea; con SQL = la 1:100 000 de la materia prima elegida. */
  setFiltro(sql: string | null): this {
    if ((sql ?? "") === this.claveFiltro) return this;
    this.claveFiltro = sql ?? "";
    this.filtro = predicadoSql(sql);
    if ((this as any)._map) this.dibujar();
    return this;
  }

  onAdd(m: L.Map): this {
    const c = L.DomUtil.create("canvas", "huecos-100k") as HTMLCanvasElement;
    c.style.position = "absolute";
    c.style.pointerEvents = "none";
    c.style.opacity = String(this.opacidad);
    m.getPane(this.panel)!.appendChild(c);
    this.lienzo = c;
    m.on("moveend", this.dibujar, this);
    m.on("zoomstart", this.ocultar, this);
    this.dibujar();
    return this;
  }

  onRemove(m: L.Map): this {
    m.off("moveend", this.dibujar, this);
    m.off("zoomstart", this.ocultar, this);
    this.turno++;
    this.lienzo?.remove();
    this.lienzo = null;
    return this;
  }

  setOpacity(o: number): this {
    this.opacidad = o;
    if (this.lienzo) this.lienzo.style.opacity = String(o);
    return this;
  }

  private ocultar() { if (this.lienzo) this.lienzo.style.visibility = "hidden"; }

  private async dibujar() {
    const m = (this as any)._map as L.Map | undefined;
    const c = this.lienzo;
    if (!m || !c) return;
    const turno = ++this.turno;
    if (m.getZoom() < 10) { c.style.visibility = "hidden"; return; }
    const idx = await leerIndice();
    if (!idx || turno !== this.turno) return;
    const b = m.getBounds().pad(0.05), paso = idx.paso;
    const hojas = (escala: string) => {
      const hay = new Set(idx.hojas[escala] || []), out: string[] = [];
      for (let ix = Math.floor(b.getWest() / paso); ix <= Math.floor(b.getEast() / paso); ix++)
        for (let iy = Math.floor(b.getSouth() / paso); iy <= Math.floor(b.getNorth() / paso); iy++)
          if (hay.has(`${ix}_${iy}`)) out.push(`${ix}_${iy}`);
      return out;
    };
    const [d100, d50] = await Promise.all([
      Promise.all(hojas("100K").map((h) => leerHoja("100K", h))),
      Promise.all(hojas("50K").map((h) => leerHoja("50K", h))),
    ]);
    if (turno !== this.turno || !this.lienzo) return;
    const tam = m.getSize(), r = Math.min(2, window.devicePixelRatio || 1);
    c.width = Math.round(tam.x * r); c.height = Math.round(tam.y * r);
    c.style.width = `${tam.x}px`; c.style.height = `${tam.y}px`;
    L.DomUtil.setPosition(c, m.containerPointToLayerPoint([0, 0]));
    const ctx = c.getContext("2d")!;
    ctx.setTransform(r, 0, 0, r, 0, 0);
    ctx.clearRect(0, 0, tam.x, tam.y);
    // cada polígono = lista de partes y cada parte = anillos (exterior + huecos), como en ponerHoja
    const trazar = (partes: string[][]) => {
      ctx.beginPath();
      for (const a of partes.flat()) {
        decodificar(a).forEach(([la, lo], i) => {
          const p = m.latLngToContainerPoint([la, lo]);
          if (i) ctx.lineTo(p.x, p.y); else ctx.moveTo(p.x, p.y);
        });
        ctx.closePath();
      }
    };
    const dentro = (partes: string[][]) => {   // descarte rápido por el recuadro de los anillos exteriores
      let s = 90, n = -90, w = 180, e = -180;
      for (const parte of partes)
        for (const [la, lo] of decodificar(parte[0])) { s = Math.min(s, la); n = Math.max(n, la); w = Math.min(w, lo); e = Math.max(e, lo); }
      return !(n < b.getSouth() || s > b.getNorth() || e < b.getWest() || w > b.getEast());
    };
    let hay = 0;
    ctx.globalCompositeOperation = "source-over";
    ctx.strokeStyle = "#3f3f46"; ctx.lineWidth = 0.6;
    for (const d of d100) {
      if (!d) continue;
      for (const [, iu, anillos] of d.p) {
        const u = d.u[iu];
        if (!(this.filtro ? this.filtro(u) : u[5]) || !dentro(anillos)) continue;
        trazar(anillos);
        ctx.fillStyle = u[4]; ctx.fill("evenodd"); ctx.stroke();
        hay++;
      }
    }
    if (hay) {
      ctx.globalCompositeOperation = "destination-out";
      ctx.fillStyle = "#000"; ctx.strokeStyle = "#000"; ctx.lineWidth = 4; ctx.lineJoin = "round";
      for (const d of d50) {
        if (!d) continue;
        for (const [, , anillos] of d.p) {
          if (!dentro(anillos)) continue;
          trazar(anillos); ctx.fill("evenodd"); ctx.stroke();
        }
      }
      ctx.globalCompositeOperation = "source-over";
    }
    c.style.visibility = "visible";
  }
}

/** Capa de geología que usa GEOCATMIN en línea y la copia de la app sin conexión. */
export class CapaGeoHibrida extends L.Layer {
  private local: CapaGeoLocal;
  private usandoLocal = false;

  constructor(public remota: L.Layer, escala: "50K" | "100K", silicea: boolean, opacidad: number, panel = "geologia") {
    super();
    this.local = new CapaGeoLocal(escala, silicea, opacidad, panel);
  }

  private activa(): L.Layer { return this.usandoLocal ? this.local : this.remota; }

  onAdd(m: L.Map): this { this.activa().addTo(m); return this; }
  onRemove(m: L.Map): this {
    if (m.hasLayer(this.remota)) m.removeLayer(this.remota);
    if (m.hasLayer(this.local)) m.removeLayer(this.local);
    return this;
  }

  /** true = copia de la app (sin internet) */
  usarLocal(si: boolean) {
    if (si === this.usandoLocal) return;
    const m = (this as any)._map as L.Map | undefined;
    if (m) m.removeLayer(this.activa());
    this.usandoLocal = si;
    if (m) this.activa().addTo(m);
  }

  setOpacity(o: number): this {
    (this.remota as any).setOpacity?.(o);
    this.local.setOpacity(o);
    return this;
  }

  setLayerDefs(defs: unknown): this {
    (this.remota as any).setLayerDefs?.(defs);
    return this;
  }

  /** filtro de la copia de la app (rocas de interés de otra materia prima); null = clase de la arena silícea */
  setFiltroLocal(sql: string | null): this {
    this.local.setFiltro(sql);
    return this;
  }
}

// ---- ¿hay conexión de verdad? En el APK `navigator.onLine` sigue en true con el modo avión (el WebView
// no se entera), así que se prueba: una petición «no-cors» se resuelve si el servidor contesta y falla si no.
async function alcanza(url: string, ms = 8000): Promise<boolean> {
  const ctl = new AbortController();
  const t = window.setTimeout(() => ctl.abort(), ms);
  try { await fetch(url, { mode: "no-cors", cache: "no-store", signal: ctl.signal }); return true; }
  catch { return false; }
  finally { window.clearTimeout(t); }
}

/** {internet, geocatmin}: se revisa al abrir, cada 30 s (15 s si falla) y con los eventos online/offline. */
export async function revisarConexion(): Promise<{ internet: boolean; geocatmin: boolean }> {
  if (typeof navigator !== "undefined" && navigator.onLine === false) return { internet: false, geocatmin: false };
  const [esri, geo] = await Promise.all([
    alcanza("https://server.arcgisonline.com/arcgis/rest/info?f=json"),
    alcanza("https://geocatmin.ingemmet.gob.pe/arcgis/rest/services?f=json"),
  ]);
  return { internet: esri || geo, geocatmin: geo };
}
