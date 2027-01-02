import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import L from "leaflet";
import { CapaEstructuras } from "./estructuras";
import { CapaFotos, COLOR_MATERIA } from "./fotosMapa";
import { COLOR_NIVEL, gradoCampo, textoQuimica, type Observacion } from "./campo";
import { CapaZonas } from "./zonasEstudio";
import { CapaAureolas } from "./aureolas";
import "leaflet/dist/leaflet.css";
import "./esriParche"; // evita errores al apagar capas GEOCATMIN mientras cargan
import { CapaGeoHibrida, CapaGeoLocalHuecos } from "./geologiaLocal";
import { abrirVisorDoc, type FotoVista } from "./FotosDoc";
import { api, API_URL, urlFigura, type LugarLocal, type Ruta, type Afloramiento, type Formacion, type ResultadoSentinel, type StatSentinel } from "./api";
import type { ResultadoC100 } from "./cuadriculas100";
import { celda25, celdasEnVista, distanciaKm, esquinasC100, formatoKm, gms, utm, utmAGeo, type Celda, type Cuadricula100 } from "./geo";

/** Cuadrícula ya analizada (se marca en el mapa). */
export interface MarcaCelda {
  codigo: string;
  clase: "A" | "B" | "C" | null; // mejor clase encontrada
  etiqueta: string; // p. ej. "✓ A1 C2" o "★ A1" (★ = guardada en carpeta)
}

import { capaEsri, PRINCIPAL as GEOCATMIN } from "./geocatmin";
import { horaPeru, pedirAbrirMarca, rumboTexto, suscribirMapa } from "./recorrido";
export const COLOR_CLASE = { A: "#dc2626", B: "#f59e0b", C: "#facc15" } as const;
/** Opacidad por defecto de la geología de INGEMMET (24/11/2026: más transparente; el usuario la cambia con su deslizador). */
export const GEO_OPACIDAD: Partial<Record<IdCapa, number>> = { geo50: 0.3, geo100: 0.3, geo50_si: 0.5, geo100_si: 0.5 };
export type NivelVidrio = "alta" | "media" | "baja" | "no";
/** Área que estudia un documento (panel «Fuentes de información», 28/12/2026). */
export interface FuenteEnMapa {
  clave: string; codigo: string | null; titulo: string; color: string; descargado: boolean; km2: number | null;
  geom: { type: string; coordinates: unknown } | null; punto: [number, number] | null;
}
/** Estilo de una zona A/B/C: resaltada si es apta para vidrio, tenue si no; la elegida en celeste. */
function estiloZona(a: Afloramiento, nv: NivelVidrio | undefined, sel: string | null, soloBorde = false): L.PathOptions {
  const o = estiloZonaBase(a, nv, sel);
  // con un índice satelital a la vista (NDVI, BSI, ferruginosa, arcillas) las zonas van SIN relleno: el relleno
  // naranja/rojo de la clase teñía los colores del índice
  return soloBorde ? { ...o, fillOpacity: 0 } : o;
}
function estiloZonaBase(a: Afloramiento, nv: NivelVidrio | undefined, sel: string | null): L.PathOptions {
  const color = COLOR_CLASE[a.clase];
  if (sel === a.id) return { color: "#22d3ee", weight: 4.5, opacity: 1, fillColor: color, fillOpacity: 0.5, dashArray: undefined };
  const atenuar = sel ? 0.45 : 1;   // hay otra elegida: esta pasa a segundo plano
  if (!nv) return { color, weight: a.clase === "A" ? 2.5 : 1.8, opacity: atenuar, fillColor: color,
    fillOpacity: (a.clase === "C" ? 0.15 : 0.3) * atenuar, dashArray: a.clase === "C" ? "4 4" : undefined };
  if (nv === "alta") return { color, weight: 3.5, opacity: atenuar, fillColor: color, fillOpacity: 0.5 * atenuar, dashArray: undefined };
  if (nv === "media") return { color, weight: 2.8, opacity: atenuar, fillColor: color, fillOpacity: 0.36 * atenuar, dashArray: undefined };
  if (nv === "baja") return { color, weight: 1.2, opacity: 0.7 * atenuar, fillColor: color, fillOpacity: 0.1 * atenuar, dashArray: "3 4" };
  return { color: "#94a3b8", weight: 1, opacity: 0.55 * atenuar, fillColor: "#94a3b8", fillOpacity: 0.04 * atenuar, dashArray: "2 5" };
}

/** nombre corto para la etiqueta del mapa: «Grupo Goyllarisquizga - Formación Farrat» → «Fm. Farrat» */
const nombreCorto = (u: string) => u.replace(/^Grupo [^-]+ - /, "").replace(/^Formación /, "Fm. ").replace(/^Grupo /, "Gr. ")
  .replace(/^Depósitos? /, "Dep. ").replace(/ - Miembro /, " · Mb. ");

export type IdCapa =
  | "geo50" | "geo100" | "geo50_si" | "geo100_si" | "estructuras" | "catastro" | "restringidas"
  | "areas_libres" | "catastro_nm" | "comunidades"
  | "resultados" | "s2_arcillas"
  | "s2_prioridad_libre" | "s2_prioridad_ndvi" | "s2_natural" | "s2_swir" | "s2_ndvi" | "s2_bsi" | "s2_ferruginosas"
  | "fabrica" | "cuadricula" | "fotos_doc" | "zonas_est" | "aureolas";

/** Capas con interruptor, agrupadas por la pregunta que responden (las de Sentinel-2 se eligen
 *  aparte: ver App.tsx VISTAS_S2). */
export const CAPAS: { id: IdCapa; nombre: string; nota?: string; grupo: "geo" | "ref" | "derechos" | "s2" }[] = [
  { id: "resultados", nombre: "Zonas favorables A/B/C", nota: "de la cuadrícula analizada", grupo: "geo" },
  { id: "geo50_si", nombre: "Rocas silíceas · 1:50 000", nota: "cuarcita, arenisca y arena cuarzosa · donde no hay hoja 1:50 000, la 1:100 000", grupo: "geo" },
  { id: "geo100_si", nombre: "Rocas silíceas · 1:100 000", nota: "toda la 1:100 000, también bajo la 1:50 000 (para comparar)", grupo: "geo" },
  { id: "estructuras", nombre: "Rumbo y buzamiento · fallas", nota: "estratos de la carta 1:50 000 · zoom ≥ 11", grupo: "geo" },
  { id: "aureolas", nombre: "Aureolas de contacto", nota: "carbonato a ≤ 1 km de una ígnea MÁS JOVEN · verde = intrusivo · ámbar = posiblemente más joven · violeta = solo volcánico", grupo: "geo" },
  { id: "geo50", nombre: "Mapa geológico completo · 1:50 000", nota: "todas las rocas (contexto)", grupo: "geo" },
  { id: "geo100", nombre: "Mapa geológico completo · 1:100 000", grupo: "geo" },
  { id: "areas_libres", nombre: "Áreas libres", nota: "verde = se puede pedir · celeste = extinguida, falta publicarse · ámbar = libre pero chacra, pueblo, vía o río", grupo: "derechos" },
  { id: "restringidas", nombre: "Áreas protegidas y restringidas", nota: "ANP, arqueológicas, urbanas, forestales…", grupo: "derechos" },
  { id: "catastro", nombre: "Concesiones mineras", nota: "toca una para ver su ficha", grupo: "derechos" },
  { id: "catastro_nm", nombre: "Solo concesiones NO metálicas", nota: "indicio de canteras de arena, sílice, caliza…", grupo: "derechos" },
  { id: "comunidades", nombre: "Comunidades y pueblos indígenas", nota: "campesinas (rojo) · nativas (ámbar) · reservas PIACI (magenta) · ámbito de pueblo indígena (borde violeta, referencial) · capa oficial incompleta", grupo: "derechos" },
  { id: "fotos_doc", nombre: "Fotos de los documentos", nota: "cámara = foto, figura o tabla de un boletín, tesis o artículo en ese lugar · color = materia prima (dividido = varias) · filtra con los botones", grupo: "ref" },
  { id: "zonas_est", nombre: "Zonas estudiadas", nota: "área o punto que estudió cada boletín, carta, informe de peligros o estudio local · toca para ver qué estudió y qué dice de la materia prima · línea punteada = aún no descargado", grupo: "ref" },
  { id: "fabrica", nombre: "Fábrica", nota: "San Vicente de Cañete (fija)", grupo: "ref" },
  { id: "cuadricula", nombre: "Cuadrícula 1:25 000", nota: "tócala para analizarla · zoom ≥ 8", grupo: "ref" },
  { id: "s2_arcillas", nombre: "Arcillas", grupo: "s2" },
  { id: "s2_prioridad_libre", nombre: "Prioridad libre", grupo: "s2" },
  { id: "s2_prioridad_ndvi", nombre: "Prioridad geología + NDVI", grupo: "s2" },
  { id: "s2_ndvi", nombre: "NDVI", grupo: "s2" },
  { id: "s2_bsi", nombre: "BSI", grupo: "s2" },
  { id: "s2_ferruginosas", nombre: "Anomalías ferruginosas (férrico + ferroso)", grupo: "s2" },
  { id: "s2_natural", nombre: "Color natural", grupo: "s2" },
  { id: "s2_swir", nombre: "Geología SWIR", grupo: "s2" },
];

/** Capa satelital del mapa: claves posibles en ResultadoSentinel.capas (la primera que exista;
 *  así los análisis guardados antes de unir el hierro siguen mostrando sus óxidos), opacidad y
 *  orden de apilado (z): las fotos opacas abajo y lo pequeño y crítico (hierro, arcillas) arriba, para que al superponer nada importante quede tapado. */
export const CAPAS_SATELITE: Partial<Record<IdCapa, { claves: string[]; opacidad: number; z: number }>> = {
  s2_natural: { claves: ["natural"], opacidad: 1, z: 1 },
  s2_swir: { claves: ["swir"], opacidad: 1, z: 1 },
  // escala continua al 100 % de los datos: encima de las fotos y debajo de los índices; transparencia a elección
  s2_ndvi: { claves: ["ndvi"], opacidad: 0.6, z: 2 },
  s2_bsi: { claves: ["bsi"], opacidad: 0.6, z: 2 },
  s2_ferruginosas: { claves: ["ferruginosas"], opacidad: 0.6, z: 3 },
  // Prioridad libre: la compone la app (prioridadLibre.ts), no viene del backend; va encima de todo
  s2_prioridad_libre: { claves: ["prioridad_libre"], opacidad: 0.95, z: 10 },
  // Prioridad geología + NDVI (10/12/2026): unidades elegidas ∩ NDVI bajo, sin filtros de hierro ni arcilla
  s2_prioridad_ndvi: { claves: ["prioridad_ndvi"], opacidad: 0.95, z: 9 },
  s2_arcillas: { claves: ["arcillas"], opacidad: 0.9, z: 7 },
};

/** URL de la imagen de una capa satelital en un análisis (o undefined si no la trae). */
/** Colores de los tramos de ruta (iguales a COLOR_TRAMO de App.tsx). */
const COLOR_TRAMO_MAPA: Record<string, string> = { pista: "#3b82f6", trocha: "#b45309", a_pie: "#ec4899" };

export function urlSatelite(capas: Record<string, string> | undefined, id: IdCapa): string | undefined {
  for (const k of CAPAS_SATELITE[id]?.claves ?? []) if (capas?.[k]) return capas[k];
  return undefined;
}

export interface MapaHandle {
  irA: (afl: Afloramiento) => void;
  irAPunto: (lat: number, lon: number, zoom?: number) => void;
  /** Vuela a un lugar de los estudios locales (clave = «lat,lon» a 4 decimales) y abre su ficha; `tapa` = px del mapa
   *  que cubre la hoja de resultados (a la izquierda en la laptop, abajo en el celular): el punto queda en lo visible. */
  irALocal: (clave: string, tapa?: { izq: number; abajo: number }) => void;
  /** Marca un lugar buscado (ciudad, caserío…) con su nombre; null = quitar la marca. */
  marcarLugar: (l: { lat: number; lon: number; nombre: string; sub?: string } | null) => void;
  vistaComoPoligono: () => number[][];
  encuadrar: (poligono: number[][]) => void;
  cerrarFichas: () => void;
}

/** Capa «Áreas libres»: pide al backend una imagen de la vista actual cada vez que el mapa
 *  se mueve (con espera de 400 ms) y la cambia solo cuando la nueva terminó de cargar. */
const LIMITES_PERU = L.latLngBounds([-18.6, -81.6], [0.2, -68.4]);
class CapaLibres extends L.Layer {
  private imagen: L.ImageOverlay | null = null;
  private espera: number | undefined;
  private pedido = 0;
  private limite: L.LatLngBounds | null = null;
  /** Con «solo esta cuadrícula» se pide solo ese recuadro (menos datos, más rápido). */
  setLimite(b: L.LatLngBounds | null) {
    this.limite = b;
    if (this._map) this.actualizar();
  }
  onAdd(m: L.Map) {
    m.on("moveend", this.programar, this);
    this.actualizar();
    return this;
  }
  onRemove(m: L.Map) {
    m.off("moveend", this.programar, this);
    window.clearTimeout(this.espera);
    this.pedido++;
    if (this.imagen) m.removeLayer(this.imagen);
    this.imagen = null;
    m.getContainer().classList.remove("cargando-libres");
    return this;
  }
  private programar() {
    window.clearTimeout(this.espera);
    this.espera = window.setTimeout(() => this.actualizar(), 400);
  }
  private actualizar() {
    const m = this._map;
    if (!m) return;
    const vista = m.getBounds();
    const tope = this.limite ?? LIMITES_PERU;
    if (!vista.intersects(tope)) {
      if (this.imagen) { m.removeLayer(this.imagen); this.imagen = null; }
      return;
    }
    const b = L.latLngBounds(
      [Math.max(vista.getSouth(), tope.getSouth()), Math.max(vista.getWest(), tope.getWest())],
      [Math.min(vista.getNorth(), tope.getNorth()), Math.min(vista.getEast(), tope.getEast())]);
    const a = m.latLngToContainerPoint(b.getNorthWest()), z = m.latLngToContainerPoint(b.getSouthEast());
    const ancho = Math.round(z.x - a.x), alto = Math.round(z.y - a.y);
    if (ancho < 8 || alto < 8) return;
    const url = api.urlLibres({ oeste: b.getWest(), sur: b.getSouth(), este: b.getEast(), norte: b.getNorth() },
      Math.min(ancho, 2048), Math.min(alto, 2048));
    const n = ++this.pedido;
    m.getContainer().classList.add("cargando-libres");
    const nueva = L.imageOverlay(url, b, { pane: "libres", opacity: 0.7, interactive: false });
    const listo = (ok: boolean) => {
      if (n !== this.pedido || !this._map) { m.removeLayer(nueva); return; }
      m.getContainer().classList.remove("cargando-libres");
      if (!ok) { m.removeLayer(nueva); return; }
      if (this.imagen) m.removeLayer(this.imagen);
      this.imagen = nueva;
    };
    nueva.once("load", () => listo(true)).once("error", () => listo(false)).addTo(m);
  }
}

/** Rocas de interés de la 1:100 000 SOLO donde no hay geología 1:50 000 (imagen armada en el servidor:
 *  GEOCATMIN 100K con el filtro de la materia prima, recortada a lo que la 50K no cubre). Va junto a «Rocas de
 *  interés · 1:50 000» para que las zonas sin hoja 50K no queden vacías (pedido del usuario, 19/12/2026). */
class CapaComplemento100 extends L.Layer {
  private imagen: L.ImageOverlay | null = null;
  private espera: number | undefined;
  private pedido = 0;
  private version: string | undefined;
  constructor(private material: string | undefined, private opacidad: number, private panel = "geologiaSi") { super(); }
  /** `v` = firma del filtro: al EDITAR la materia prima (mismo nombre, otras palabras) cambia y la imagen se vuelve a
   *  pedir (28/12/2026: antes salía la anterior hasta 6 h, en caché del navegador y del servidor). */
  setMaterial(m: string | undefined, v?: string) {
    if (m === this.material && v === this.version) return;
    this.material = m;
    this.version = v;
    if (this._map) this.actualizar();
  }
  setOpacity(o: number) { this.opacidad = o; this.imagen?.setOpacity(o); return this; }
  onAdd(m: L.Map) { m.on("moveend", this.programar, this); this.actualizar(); return this; }
  onRemove(m: L.Map) {
    m.off("moveend", this.programar, this);
    window.clearTimeout(this.espera);
    this.pedido++;
    if (this.imagen) m.removeLayer(this.imagen);
    this.imagen = null;
    return this;
  }
  private programar() { window.clearTimeout(this.espera); this.espera = window.setTimeout(() => this.actualizar(), 350); }
  private actualizar() {
    const m = this._map;
    if (!m) return;
    const vista = m.getBounds();
    if (!vista.intersects(LIMITES_PERU)) { if (this.imagen) { m.removeLayer(this.imagen); this.imagen = null; } return; }
    const b = L.latLngBounds(
      [Math.max(vista.getSouth(), LIMITES_PERU.getSouth()), Math.max(vista.getWest(), LIMITES_PERU.getWest())],
      [Math.min(vista.getNorth(), LIMITES_PERU.getNorth()), Math.min(vista.getEast(), LIMITES_PERU.getEast())]);
    const a = m.latLngToContainerPoint(b.getNorthWest()), z = m.latLngToContainerPoint(b.getSouthEast());
    const ancho = Math.round(z.x - a.x), alto = Math.round(z.y - a.y);
    if (ancho < 8 || alto < 8) return;
    const url = api.urlComplemento100({ oeste: b.getWest(), sur: b.getSouth(), este: b.getEast(), norte: b.getNorth() },
      Math.min(ancho, 2048), Math.min(alto, 2048), this.material, this.version);
    const n = ++this.pedido;
    const nueva = L.imageOverlay(url, b, { pane: this.panel, opacity: this.opacidad, interactive: false });
    const listo = (ok: boolean) => {
      if (n !== this.pedido || !this._map || !ok) { m.removeLayer(nueva); return; }
      if (this.imagen) m.removeLayer(this.imagen);
      this.imagen = nueva;
    };
    nueva.once("load", () => listo(true)).once("error", () => listo(false)).addTo(m);
  }
}

/** Búsqueda («ortosa») o formación del catálogo dibujada por el SERVIDOR con su copia local de la geología
 *  (26/12/2026, «demora mucho»: con GEOCATMIN y `layerDefs` cada movimiento del mapa tardaba segundos —un LIKE sobre
 *  157 000 polígonos— y no salía nada con INGEMMET caído). Solo si /estado dice `geologia_texto`. */
class CapaFiltroLocal extends L.Layer {
  private imagen: L.ImageOverlay | null = null;
  private espera: number | undefined;
  private pedido = 0;
  constructor(private fid: string, private material: string, private panel = "geologia") { super(); }
  onAdd(m: L.Map) { m.on("moveend", this.programar, this); this.actualizar(); return this; }
  onRemove(m: L.Map) {
    m.off("moveend", this.programar, this);
    window.clearTimeout(this.espera);
    this.pedido++;
    if (this.imagen) m.removeLayer(this.imagen);
    this.imagen = null;
    return this;
  }
  private programar() { window.clearTimeout(this.espera); this.espera = window.setTimeout(() => this.actualizar(), 200); }
  private actualizar() {
    const m = this._map;
    if (!m) return;
    const vista = m.getBounds();
    if (!vista.intersects(LIMITES_PERU)) { if (this.imagen) { m.removeLayer(this.imagen); this.imagen = null; } return; }
    const b = L.latLngBounds(
      [Math.max(vista.getSouth(), LIMITES_PERU.getSouth()), Math.max(vista.getWest(), LIMITES_PERU.getWest())],
      [Math.min(vista.getNorth(), LIMITES_PERU.getNorth()), Math.min(vista.getEast(), LIMITES_PERU.getEast())]);
    const a = m.latLngToContainerPoint(b.getNorthWest()), z = m.latLngToContainerPoint(b.getSouthEast());
    const ancho = Math.round(z.x - a.x), alto = Math.round(z.y - a.y);
    if (ancho < 8 || alto < 8) return;
    const url = api.urlFiltroImagen(this.fid, this.material, { oeste: b.getWest(), sur: b.getSouth(), este: b.getEast(), norte: b.getNorth() },
      Math.min(ancho, 2048), Math.min(alto, 2048));
    const n = ++this.pedido;
    const nueva = L.imageOverlay(url, b, { pane: this.panel, opacity: 1, interactive: false, zIndex: 20 });
    const listo = (ok: boolean) => {
      if (n !== this.pedido || !this._map || !ok) { m.removeLayer(nueva); return; }
      if (this.imagen) m.removeLayer(this.imagen);
      this.imagen = nueva;
    };
    nueva.once("load", () => listo(true)).once("error", () => listo(false)).addTo(m);
  }
}

/** «Rocas de interés · 1:50 000» = la 1:50 000 (GEOCATMIN directo o copia de la app) + la 1:100 000 en los huecos
 *  sin hoja 50K (servidor en línea; sin internet, la copia de la app recortada en el navegador). */
class CapaInteres extends L.Layer {
  private huecosLocal: CapaGeoLocalHuecos;
  private local = false;
  constructor(public cincuenta: CapaGeoHibrida, private huecos: CapaComplemento100, opacidad: number) {
    super();
    this.huecosLocal = new CapaGeoLocalHuecos(opacidad, "geologiaSi");
  }
  private complemento(): L.Layer { return this.local ? this.huecosLocal : this.huecos; }
  onAdd(m: L.Map) { this.complemento().addTo(m); this.cincuenta.addTo(m); return this; }
  onRemove(m: L.Map) {
    for (const c of [this.cincuenta, this.huecos, this.huecosLocal] as L.Layer[]) if (m.hasLayer(c)) m.removeLayer(c);
    return this;
  }
  usarLocal(si: boolean) {
    this.cincuenta.usarLocal(si);
    if (si === this.local) return;
    const m = (this as any)._map as L.Map | undefined;
    if (m) m.removeLayer(this.complemento());
    this.local = si;
    if (m) this.complemento().addTo(m);
  }
  setOpacity(o: number) { this.cincuenta.setOpacity(o); this.huecos.setOpacity(o); this.huecosLocal.setOpacity(o); return this; }
  setLayerDefs(defs: unknown) { this.cincuenta.setLayerDefs(defs); return this; }
  setMaterial(id: string | undefined, v?: string) { this.huecos.setMaterial(id, v); }
  /** copia de la app (sin internet): rocas de interés de la materia prima elegida; null = clase de la arena silícea */
  setFiltroLocal(sql50: string | null, sql100: string | null) {
    this.cincuenta.setFiltroLocal(sql50);
    this.huecosLocal.setFiltro(sql100);
  }
}

/** Firma corta de un texto (FNV-1a): cambia cuando cambia el filtro de la materia prima. */
function firma(s: string | undefined): string | undefined {
  if (!s) return undefined;
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h.toString(36);
}

interface Props {
  /** filtro SQL de las «rocas de interés» de la materia prima elegida (sin él: las silíceas) */
  sqlInteres?: { sql50?: string; sql100?: string; id?: string };
  /** «Fotos de los documentos»: solo las de estas materias primas (vacío = todas) */
  fotosMaterias?: string[];
  /** capa «Zonas estudiadas»: radio desde la planta (0 = todo el Perú) y tipos de estudio */
  zonasRadio?: number;
  zonasGrupos?: string[];
  /** true = la geología se dibuja con la copia guardada en la app (sin internet o INGEMMET caído) */
  geologiaLocal?: boolean;
  /** sin internet: fondo con departamentos y provincias guardados en la app (el satélite no carga) */
  sinInternet?: boolean;
  area: number[][] | null; // [lng, lat] cuadrícula analizada
  afloramientos: Afloramiento[];
  sentinel: ResultadoSentinel | null;
  statsPorId: Record<string, StatSentinel>;
  /** aptitud para vidrio de cada zona según su descripción (vidrio.ts): resalta las aptas, atenúa las demás */
  vidrio?: Record<string, NivelVidrio>;
  /** zona elegida en la lista: se resalta en celeste y las demás se atenúan */
  zonaSel?: string | null;
  /** zonas solo con borde (hay un índice satelital a la vista) */
  zonasSoloBorde?: boolean;
  capas: Record<IdCapa, boolean>;
  /** opacidad (0–1) elegida por el usuario para cada capa satelital; sin valor = la de CAPAS_SATELITE */
  opacidades?: Partial<Record<IdCapa, number>>;
  base: "satelite" | "mapa" | "relieve";
  /** posición del cursor (laptop) o centro del mapa (celular), para la barra de coordenadas */
  onCursor?: (lat: number, lon: number) => void;
  ubicacion: [number, number] | null;
  /** SEGUIR MI UBICACIÓN (19/12/2026): rumbo en grados (0 = norte) para el cono, precisión del GPS (m) y destino de la guía */
  rumbo?: number | null;
  precision?: number | null;
  guia?: { lat: number; lon: number; nombre: string } | null;
  /** el usuario arrastró el mapa (deja de centrar en el GPS) */
  onArrastre?: () => void;
  formacion: Formacion | null; // formación elegida en el catálogo
  /** el servidor tiene la copia local de la geología (/estado → geologia_texto): la formación/búsqueda la dibuja él */
  filtroLocal?: boolean;
  /** punto consultado con «Ver información» (se marca en el mapa mientras la ficha está abierta) */
  puntoInfo?: { lat: number; lon: number } | null;
  fabrica: [number, number]; // [lat, lon]
  celdaSel: Celda | null;
  /** «Solo esta cuadrícula»: se oscurece todo lo que está fuera de ella. */
  foco: { codigo: string; sur: number; oeste: number; norte: number; este: number } | null;
  resaltado: { codigo: string; sur: number; oeste: number; norte: number; este: number } | null; // hoja buscada
  analizadas: MarcaCelda[];
  destino: { lat: number; lon: number } | null; // línea fábrica → destino
  ruta?: Ruta | null;                          // ruta fábrica → destino, por tramos (pista / trocha / a pie)
  /** canteras con química y lugares que citan los boletines en la cuadrícula (números de BoletinesCelda) */
  /** MEDIR (19/12/2026): punto elegido y la vía más cercana de cada fuente (la primera = la más cercana) */
  medicion?: { lat: number; lon: number; vias: { lat: number; lon: number; m: number; tipo: string; nombre: string }[] } | null;
  /** PERFIL GEOLÓGICO (28/12/2026): línea A–A' ([lon, lat]; 1 punto mientras se traza), corredor de las medidas (m a
   *  cada lado) y las medidas de rumbo y buzamiento que usó el corte, numeradas como en su tabla */
  perfil?: { puntos: number[][]; corredor: number; medidas: { n: number; lat: number; lon: number; origen: string; texto: string }[] } | null;
  /** puntos de campo guardados por el usuario (20/12/2026) */
  puntosGuardados?: { lat: number; lon: number; fecha: string; nota: string; analizado?: string; obs?: Observacion }[];
  puntosBoletin?: { n: number; clase: string; nombre: string; lat: number; lon: number; nivel: string | null; unidad: string;
    detalle: string; ref: string; cita: string }[];
  /** estudios locales del área (31/12/2026): un punto pequeño por lugar con los números de la tabla del informe PDF */
  puntosLocales?: LugarLocal[] | null;
  /** concesiones elegidas por el usuario (03/12/2026): solo el borde, cian, con su nombre */
  /** geología dentro de la concesión elegida (18/12/2026): un color por unidad, debajo de su borde */
  geoConcesion?: { color: string; unidad: string; simbolo: string; ha: number; pct: number; geometria: { type: string; coordinates: unknown } }[] | null;
  /** EMIT (NASA, 27/12/2026): mapa de minerales por píxel de 60 m de la cuadrícula (PNG en la grilla lat/lon de la NASA) */
  capaEmit?: { url: string; bbox: [number, number, number, number]; opacidad: number } | null;
  concesionesSel?: { codigo: string; nombre: string; estado: string; titular: string; ha_poligono: number; geometria: { type: string; coordinates: unknown } }[];
  /** derechos mineros de UN titular (28/12/2026, «pones TWYFORD y te aparecen las concesiones de dicha empresa»): borde
   *  fino (ámbar vigentes, gris punteado los demás), debajo de la concesión elegida; tocar uno = elegirlo */
  titularConc?: { codigo: string; nombre: string; estado: string; vigente: boolean; ha_total: number | null;
    geometria: { type: string; coordinates: unknown } | null }[] | null;
  onTitularConc?: (codigo: string) => void;
  /** FUENTES DE INFORMACIÓN (28/12/2026): áreas del Perú que estudia cada documento (color de su serie; punteado = aún
   *  no está en la biblioteca) y el documento elegido resaltado; tocar un área = qué documentos estudian ese punto */
  fuentes?: FuenteEnMapa[] | null;
  fuenteSel?: FuenteEnMapa | null;
  onFuenteClic?: (lat: number, lon: number, clave: string | null) => void;
  /** barrido de región: cuadrículas pintadas por puntaje (1 = la mejor) */
  barrido?: { codigo: string; sur: number; oeste: number; norte: number; este: number; puntaje: number | null; puesto: number | null }[];
  /** petitorio: grilla de cuadrículas de 100 ha (1 km UTM WGS84) y las elegidas */
  petitorio?: { activo: boolean; celdas: Cuadricula100[] };
  /** cuadrículas de 100 ha medidas sobre lo libre y petitorios propuestos (11/12/2026) */
  cuadriculas100?: ResultadoC100 | null;
  /** modo «Mi petitorio»: grilla completa de 1 km sobre la cuadrícula y los cuadrados que eligió el usuario */
  c100Eligiendo?: boolean;
  /** marcando un punto: el toque va directo al punto, sin abrir fichas de las capas */
  marcandoPunto?: boolean;
  c100Mios?: Cuadricula100[];
  /** curvas de nivel (Copernicus DEM) de la cuadrícula: imagen + límites */
  curvas?: { png: string; sur: number; oeste: number; norte: number; este: number } | null;
  // sobreResultado: el toque cayó sobre un afloramiento o cantera
  onClickMapa: (lat: number, lng: number, sobreResultado: boolean) => void;
  /** Clic derecho (laptop) o 2 toques (celular): ver solo la cuadrícula tocada y abrir su tarjeta (para analizarla). */
  onEnfocar: (lat: number, lng: number, sobreResultado: boolean) => void;
  /** 1 toque (celular, 26/12/2026): información del punto tocado; sin ella, 1 toque = onEnfocar como antes. */
  onToque?: (lat: number, lng: number, sobreResultado: boolean) => void;
  /** Clic izquierdo (laptop): volver a ver todo el mapa. */
  onVerTodo: () => void;
}

function lineaKm(fabrica: [number, number], lat: number, lon: number): string {
  return `<br/><b>Fábrica:</b> ${formatoKm(distanciaKm(fabrica[0], fabrica[1], lat, lon))} en línea recta`;
}

// GEOCATMIN no envía cabeceras CORS: f:"image" + useCors:false son
// OBLIGATORIOS (lección de MineLINK, errores_aprendidos.md 14/07/2026).
// Sin eso la capa desaparece en silencio.
const opcionesImagen = { f: "image", useCors: false, attribution: "GEOCATMIN · INGEMMET" };

// Filtro SQL que GEOCATMIN aplica en su servidor (layerDefs): solo polígonos
// cuya litología/descripción nombra una roca sedimentaria silícea. Términos
// sueltos como "cuarzo" o "sílice" NO entran: traerían "diorita cuarzosa",
// "andesita con cristales de cuarzo", "calizas silicificadas"… (verificado
// en los datos: 50K ≈ 16 mil de 157 mil polígonos; 100K ≈ 9.8 mil de 113 mil).
// Es un filtro VISUAL amplio; la clase A/B/C la decide materiales.py al buscar.
function sqlSilice(campos: string[]): string {
  // «ARENA%CUARZOS»: «arenas eólicas, cuarzosas…», «arenas de cuarzosas…» (depósitos eólicos de la 50K)
  const terminos = ["ARENISCA CUARZOSA", "ARENISCAS CUARZOSAS", "ARENA CUARZOSA", "ARENAS CUARZOSAS", "ARENA%CUARZOS",
    "CUARCIT", "CUARCÍT", "CUARZOARENIT", "ARENA SIL", "ARENAS SIL"];
  return campos.flatMap((c) => terminos.map((t) => `UPPER(${c}) LIKE '%${t}%'`)).join(" OR ");
}

function escapar(s: unknown): string {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
}

export function popupAfloramiento(a: Afloramiento, st: StatSentinel | undefined, fabrica: [number, number]): string {
  const satelite = (st?.anomalia_hierro_pct != null ? `<br/><b>Sentinel-2:</b> hierro ${st.anomalia_hierro_pct} % · arcilla ${st.anomalia_arcilla_pct ?? "—"} % de lo visible` : "")
    + (st?.limpia_pct != null ? ` · <b>${st.limpia_pct} % limpia</b>` : "")
    + (st?.ndvi_pct != null ? `<br/><b>NDVI</b> ${st.ndvi_pct} · <b>BSI</b> ${st.bsi_pct ?? "—"} · <b>ferruginosa</b> ${st.ferruginosa_pct ?? "—"} <small>(0–100 en la cuadrícula)</small>` : "")
;
  return `<div class="pop">
    <span class="badge" style="background:${COLOR_CLASE[a.clase]}">${a.clase}</span>
    <b>${escapar(a.unidad)}</b> <small>(${a.escala})</small><br/>
    ${a.litologia ? `<small>Litología:</small> <b>${escapar(a.litologia)}</b><br/>` : ""}
    ${((a.rocas?.length ? a.rocas : a.roca_dominante ? [a.roca_dominante] : []) as string[])
      .map((r, k) => `<small>${["Roca principal", "Roca secundaria", "Roca terciaria"][k]}:</small> <b>${escapar(r)}</b><br/>`).join("")}
    ${a.descripcion && a.descripcion !== a.litologia ? `<small>Descripción:</small> ${escapar(a.descripcion)}<br/>` : ""}
    <i>${escapar(a.motivo)}</i><br/>
    <b>Área en tu zona:</b> ${a.area_ha.toLocaleString("es-PE")} ha${satelite}${lineaKm(fabrica, a.centro[1], a.centro[0])}
  </div>`;
}

// fábrica: marcador sobrio (cobre) con el ícono de planta industrial
const ICONO_FABRICA = L.divIcon({
  className: "icono-fabrica", iconSize: [30, 38], iconAnchor: [15, 36],
  html: '<svg viewBox="0 0 30 38" width="30" height="38"><path d="M15 37 C15 37 2 22 2 14 a13 13 0 0 1 26 0 c0 8-13 23-13 23z" fill="#c08a4a" stroke="#1a1208" stroke-width="1.5"/>'
    + '<path d="M8 19 v-6 l4 2.5 v-2.5 l4 2.5 v-2.5 l4 2.5 v-5 h2 v8.5 z" fill="#1a1208"/></svg>',
});

const Mapa = forwardRef<MapaHandle, Props>(function Mapa(p, ref) {
  const divRef = useRef<HTMLDivElement>(null);
  const mapa = useRef<L.Map | null>(null);
  const bases = useRef<Record<string, L.Layer>>({});
  const capasRef = useRef<Partial<Record<IdCapa, L.Layer>>>({});
  const dibujo = useRef<L.LayerGroup | null>(null);
  const resultados = useRef<L.LayerGroup | null>(null);
  const capasAfl = useRef<Record<string, L.GeoJSON>>({});
  const marcaUbicacion = useRef<L.Layer | null>(null);
  const grilla = useRef<L.LayerGroup | null>(null);
  const seleccion = useRef<L.LayerGroup | null>(null);
  const marcaFabrica = useRef<L.Marker | null>(null);
  const capaFormacion = useRef<L.LayerGroup | null>(null);
  const capaAnalizadas = useRef<L.LayerGroup | null>(null);
  const fabricaRef = useRef(p.fabrica);
  fabricaRef.current = p.fabrica;
  const clicEnResultado = useRef(false);
  const onClickRef = useRef(p.onClickMapa);
  const verGrillaRef = useRef(p.capas.cuadricula);
  const eligiendoRef = useRef(false);
  onClickRef.current = p.onClickMapa;
  eligiendoRef.current = !!p.c100Eligiendo || !!p.marcandoPunto;
  const onEnfocarRef = useRef(p.onEnfocar);
  const onVerTodoRef = useRef(p.onVerTodo);
  onEnfocarRef.current = p.onEnfocar;
  const onToqueRef = useRef(p.onToque);
  onToqueRef.current = p.onToque;
  onVerTodoRef.current = p.onVerTodo;
  verGrillaRef.current = p.capas.cuadricula;
  const onCursorRef = useRef(p.onCursor);
  onCursorRef.current = p.onCursor;

  // ---- cuadrícula 50K (gruesa) / 25K (fina), solo lo visible
  function dibujarGrilla() {
    const m = mapa.current, g = grilla.current;
    if (!m || !g) return;
    g.clearLayers();
    const z = m.getZoom();
    if (!verGrillaRef.current || z < 8) return;
    const b = m.getBounds().pad(0.1);
    const s = b.getSouth(), o = b.getWest(), n = b.getNorth(), e = b.getEast();
    const rect = (c: Celda) => [[c.sur, c.oeste], [c.norte, c.este]] as L.LatLngBoundsExpression;
    const etiqueta = (c: Celda, clase: string) =>
      L.marker([c.norte, c.oeste], {
        pane: "cuadricula", interactive: false, keyboard: false,
        icon: L.divIcon({ className: `etq-celda ${clase}`, html: c.codigo, iconSize: undefined as any, iconAnchor: [-4, -4] }),
      }).addTo(g);
    if (z >= 10) {
      for (const c of celdasEnVista(s, o, n, e, "25K")) {
        L.rectangle(rect(c), { pane: "cuadricula", color: "#f8fafc", weight: 1, opacity: 0.55, dashArray: "4 6", fill: false, interactive: false }).addTo(g);
        if (z >= 11) etiqueta(c, "e25");
      }
    }
    for (const c of celdasEnVista(s, o, n, e, "50K")) {
      // líneas más finas y algo transparentes (25/12/2026, estética): se ve el terreno sin perder la grilla
      L.rectangle(rect(c), { pane: "cuadricula", color: "#f8fafc", weight: 1.75, opacity: 0.8, fill: false, interactive: false }).addTo(g);
      if (z >= 9 && z < 11) etiqueta(c, "e50");
    }
  }

  // ---- creación del mapa (una vez)
  useEffect(() => {
    if (!divRef.current || mapa.current) return;
    const m = L.map(divRef.current, { zoomControl: false, attributionControl: true, minZoom: 4 })
      .setView(p.fabrica, 10);
    L.control.zoom({ position: "bottomright" }).addTo(m);
    L.control.scale({ imperial: false, position: "bottomleft" }).addTo(m);
    m.createPane("geologia").style.zIndex = "350";
    // rocas silíceas en su propio panel: lleva un contorno oscuro (styles.css), porque INGEMMET pinta
    // las dunas y depósitos eólicos casi blancos y, semitransparentes, no se ven sobre la arena.
    m.createPane("geologiaSi").style.zIndex = "351";
    const paneGrilla = m.createPane("cuadricula");
    paneGrilla.style.zIndex = "360";
    paneGrilla.style.pointerEvents = "none";
    m.createPane("sentinel").style.zIndex = "370";
    m.createPane("catastro").style.zIndex = "380";
    m.createPane("fotosDoc").style.zIndex = "642";
    m.createPane("zonasEst").style.zIndex = "387";
    m.createPane("zonasEstMk").style.zIndex = "641";
    m.createPane("aureolas").style.zIndex = "356";     // aureolas de contacto: encima de la geología, debajo de la grilla

    bases.current.satelite = L.layerGroup([
      L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, attribution: "Esri World Imagery" }),
      L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19 }),
    ]);
    bases.current.mapa = L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", { maxZoom: 17, attribution: "OpenTopoMap · OSM" });
    // relieve sombreado (lectura geomorfológica) + límites y poblados
    bases.current.relieve = L.layerGroup([
      L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, attribution: "Esri World Hillshade" }),
      L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19 }),
    ]);

    const op = (id: IdCapa) => p.opacidades?.[id] ?? GEO_OPACIDAD[id] ?? 0.5;
    const geo100 = capaEsri({ url: `${GEOCATMIN}/SERV_GEOLOGIA_100K_INTEGRADA/MapServer`, layers: [6], opacity: op("geo100"), pane: "geologia", zIndex: 10, ...opcionesImagen } as any);
    const geo50 = capaEsri({ url: `${GEOCATMIN}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer`, layers: [7], opacity: op("geo50"), pane: "geologia", zIndex: 11, ...opcionesImagen } as any);
    const geo100_si = capaEsri({ url: `${GEOCATMIN}/SERV_GEOLOGIA_100K_INTEGRADA/MapServer`, layers: [6], layerDefs: { 6: sqlSilice(["DESCRIP"]) }, opacity: op("geo100_si"), pane: "geologiaSi", zIndex: 12, ...opcionesImagen } as any);
    const geo50_si = capaEsri({ url: `${GEOCATMIN}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer`, layers: [7], layerDefs: { 7: sqlSilice(["LITOLOGIA", "DESCRIP"]) }, opacity: op("geo50_si"), pane: "geologiaSi", zIndex: 13, ...opcionesImagen } as any);
    // Clic en la geología: ya NO se abre la ficha de INGEMMET (identify) sola (26/12/2026, pedido del usuario): la
    // tarjeta de la cuadrícula trae «Ver información» (GET /geologia/punto, copia local o GEOCATMIN). Así un clic
    // no dispara hasta 4 consultas lentas a GEOCATMIN y la ficha no tapa la tarjeta.
    // Áreas protegidas y restringidas para concesiones (mismas capas que consulta backend/restricciones.py).
    // INGEMMET las dibuja en colores muy claros (verde lima, menta, lila) y su servicio NO admite cambiar
    // la simbología (supportsDynamicLayers = false): se oscurecen en el navegador con un filtro CSS en
    // su propio panel, encima de la geología y del catastro.
    const panelRestr = m.createPane("restringidas");
    panelRestr.style.zIndex = "385";
    panelRestr.style.filter = "saturate(2.6) brightness(0.62) contrast(1.35)";
    const restringidas = capaEsri({
      url: `${GEOCATMIN}/SERV_AREA_RESERVADA/MapServer`,
      layers: [10, 11, 7, 1, 3, 4, 0, 6, 5, 8, 9, 19, 20, 13, 17, 14, 16, 12, 21, 18],
      opacity: 0.82, pane: "restringidas", ...opcionesImagen,
    } as any);
    (restringidas as any).bindPopup((err: unknown, fc: any) => {
      if (err) return false;
      const a = fc?.features?.[0]?.properties;
      if (!a) return false;
      const indirecto = String(a.USO ?? "").toUpperCase().includes("INDIRECTO");
      return `<div class="pop"><b>${escapar(a.NOMBRE)}</b><br/>${escapar(a.CATEGORI)}${a.USO ? ` · uso ${escapar(a.USO)}` : ""}`
        + `${indirecto ? "<br/><b style='color:#f87171'>⛔ ANP de uso indirecto: no se permite minería</b>" : ""}`
        + `<br/><small>${escapar(a.NORMA)}</small><br/><small>Área restringida · GEOCATMIN · INGEMMET</small></div>`;
    });
    // Concesiones forestales vigentes o suspendidas (catastro forestal; igual que backend/restricciones.FORESTAL).
    // Este servicio sí admite simbología propia: verde bosque con trama, para distinguirlas de las ANP.
    const forestales = capaEsri({
      url: `${GEOCATMIN}/SERV_CATASTRO_FORESTAL/MapServer`, opacity: 0.85, pane: "restringidas", ...opcionesImagen,
      // esri-leaflet 3 pasa dynamicLayers tal cual a la URL: debe ir ya como texto JSON
      dynamicLayers: JSON.stringify([{
        id: 0, source: { type: "mapLayer", mapLayerId: 0 }, definitionExpression: "ESTCON_DES <> 'EXTINGUIDO'",
        drawingInfo: { showLabels: false, renderer: { type: "simple", symbol: {
          type: "esriSFS", style: "esriSFSBackwardDiagonal", color: [22, 101, 52, 255],
          outline: { type: "esriSLS", style: "esriSLSSolid", color: [22, 101, 52, 255], width: 1.6 } } } },
      }]),
    } as any);
    (forestales as any).bindPopup((err: unknown, fc: any) => {
      if (err) return false;
      const a = fc?.features?.[0]?.properties;
      if (!a) return false;
      return `<div class="pop"><b>🌳 Concesión forestal</b> <small>${escapar(a.ESTCON_DES)}</small><br/>`
        + `${escapar(a.NOMTIT)}<br/>${escapar(a.TP_CONCE)} · contrato ${escapar(a.CONTRA)}`
        + `<br/>${Number(a.SUPSIG || 0).toLocaleString("es-PE", { maximumFractionDigits: 0 })} ha`
        + `<br/><small>Se puede pedir concesión minera encima, pero para operar hay que respetar el derecho forestal y obtener la opinión de SERFOR / autoridad regional.</small></div>`;
    });
    const restringidasYForestales = L.layerGroup([restringidas, forestales]);
    // CONDICIÓN SOCIAL (26/12/2026, pedido del usuario): comunidades campesinas (COFOPRI-MIDAGRI) y nativas, ámbito
    // referencial de pueblos indígenas y reservas PIACI (Ministerio de Cultura) de GEOCATMIN SERV_OTRAS_FUENTES
    // (mismas capas que backend/social.py). INGEMMET las pinta en tonos pastel: simbología propia con dynamicLayers
    // (la primera de la lista queda encima). El ámbito de pueblo indígena es enorme: solo su borde.
    m.createPane("social").style.zIndex = "386";
    const relleno = (id: number, color: number[], borde: number[], estilo = "esriSFSSolid", ancho = 1.4) => ({
      id, source: { type: "mapLayer", mapLayerId: id },
      drawingInfo: { showLabels: false, renderer: { type: "simple", symbol: {
        type: "esriSFS", style: estilo, color, outline: { type: "esriSLS", style: "esriSLSSolid", color: borde, width: ancho } } } },
    });
    const comunidades = capaEsri({
      url: `${GEOCATMIN}/SERV_OTRAS_FUENTES/MapServer`, opacity: 0.85, pane: "social", ...opcionesImagen,
      dynamicLayers: JSON.stringify([
        relleno(48, [219, 39, 119, 255], [190, 24, 93, 255], "esriSFSDiagonalCross", 1.6),
        relleno(47, [220, 38, 38, 70], [185, 28, 28, 255]),
        relleno(46, [217, 119, 6, 80], [180, 83, 9, 255]),
        relleno(45, [0, 0, 0, 0], [139, 92, 246, 255], "esriSFSNull", 2),
      ]),
    } as any);
    (comunidades as any).bindPopup((err: unknown, fc: any) => {
      if (err) return false;
      const f = fc?.features?.[0];
      if (!f) return false;
      const a: Record<string, any> = {};
      for (const [k, v] of Object.entries(f.properties ?? {})) a[k.toUpperCase()] = v;
      const lugar = [a.NOMDIS, a.NOMPRO, a.NOMDEP].filter(Boolean).map(escapar).join(", ");
      if (a.NOMRES) {
        return `<div class="pop"><b>Reserva o solicitud PIACI</b><br/>${escapar(a.NOMRES)}<br/>${escapar(a.CATRES ?? "")} ${escapar(a.ESTADO ?? "")}`
          + `<br/><small>${escapar(a.DOCLEG ?? "")}</small><br/><small>Pueblos en aislamiento o contacto inicial: intangible para actividades extractivas · Ministerio de Cultura</small></div>`;
      }
      if (a.NOMPIN && !a.NOMBRE) {
        return `<div class="pop"><b>Ámbito del pueblo indígena ${escapar(a.NOMPIN)}</b><br/>${escapar(a.TIPPIN ?? "")}`
          + `<br/><small>Área REFERENCIAL del Ministerio de Cultura (no es un territorio titulado). Si en el lugar hay una comunidad de este pueblo, el Estado hace consulta previa antes de autorizar la actividad.</small></div>`;
      }
      const ha = Number(a.AREHAS || a.ARESIG || 0);
      return `<div class="pop"><b>${escapar(a.NOMBRE ?? "Comunidad")}</b><br/>${lugar}`
        + (a.PINDIG ? `<br/>Pueblo: ${escapar(a.PINDIG)}` : "")
        + (ha ? `<br/>${ha.toLocaleString("es-PE", { maximumFractionDigits: 0 })} ha` : "")
        + `<br/><small>El terreno superficial es de la comunidad: explorar o explotar requiere su acuerdo, aprobado por la asamblea. Capa oficial incompleta (COFOPRI-MIDAGRI / GEOCATMIN): confirmar en la Dirección Regional Agraria.</small></div>`;
    });
    // Áreas libres: lámina del backend (catastro + áreas reservadas restados píxel a píxel), debajo
    // del catastro y de las restringidas para que sus bordes se sigan viendo encima
    m.createPane("libres").style.zIndex = "375";
    function popupCatastro(err: unknown, fc: any) {
          if (err) return false;
          const a = fc?.features?.[0]?.properties;
          if (!a) return false;
          // Derecho de Vigencia: US$ 3/ha régimen general, 1 PPM (CALIFICA «M»), 0,5 PMA («A»)
          const tarifa = a.CALIFICA === "M" ? 1 : a.CALIFICA === "A" ? 0.5 : 3;
          const vigente = ["TITULADO", "TRAMITE"].includes(String(a.LEYENDA ?? "").toUpperCase());
          const ha = Number(a.HECTAGIS) || 0;
          const fecha = (ms: unknown) => (ms ? new Date(Number(ms)).toISOString().slice(0, 10) : "");
          return `<div class="pop"><b>⛏ ${escapar(a.CONCESION)}</b> <small>${escapar(a.CODIGOU)}</small><br/>`
            + `${escapar(a.TIT_CONCES)}<br/><b>${escapar(a.D_ESTADO || a.LEYENDA)}</b><br/>`
            + `${ha.toLocaleString("es-PE")} ha · ${a.SUSTANCIA === "N" ? "no metálica" : a.SUSTANCIA === "M" ? "metálica" : escapar(a.SUSTANCIA)}`
            + ` · ${a.CALIFICA === "M" ? "PPM" : a.CALIFICA === "A" ? "PMA" : "régimen general"}<br/>`
            + `Petitorio: ${fecha(a.FEC_DENU)} ${escapar(a.HOR_DENU ?? "")}`
            + (vigente && ha ? `<br/>Derecho de Vigencia ≈ <b>US$ ${(ha * tarifa).toLocaleString("es-PE")}/año</b>` : "")
            + (a.RESOL_EXTI ? `<br/><b style="color:#f59e0b">⚠ Resolución de extinción ${escapar(a.RESOL_EXTI)} ${fecha(a.FECHA_RESOL_EXTI)}</b>` : "")
            + `<br/><small>El pago se verifica en SIDEMCAT (INGEMMET). Ficha completa: analiza la cuadrícula → Zonas → derechos mineros.</small></div>`;
    }
    capasRef.current = {
      // geología: GEOCATMIN con conexión, copia guardada en la app sin ella (geologiaLocal.ts)
      geo100: new CapaGeoHibrida(geo100, "100K", false, op("geo100")),
      geo50: new CapaGeoHibrida(geo50, "50K", false, op("geo50")),
      geo100_si: new CapaGeoHibrida(geo100_si, "100K", true, op("geo100_si"), "geologiaSi"),
      geo50_si: new CapaInteres(new CapaGeoHibrida(geo50_si, "50K", true, op("geo50_si"), "geologiaSi"),
        new CapaComplemento100(p.sqlInteres?.id, op("geo50_si")), op("geo50_si")),
      estructuras: new CapaEstructuras(),
      fotos_doc: new CapaFotos(),
      zonas_est: new CapaZonas(),
      aureolas: new CapaAureolas(),
      restringidas: restringidasYForestales,
      comunidades,
      areas_libres: new CapaLibres(),
      catastro: (capaEsri({ url: `${GEOCATMIN}/SERV_CATASTRO_MINERO_WGS84/MapServer`, layers: [0], opacity: 0.7, pane: "catastro", ...opcionesImagen } as any) as any)
        .bindPopup(popupCatastro),
      // Solo NO metálicas vigentes: relleno naranja (el catastro de INGEMMET solo dibuja bordes)
      catastro_nm: (capaEsri({
        url: `${GEOCATMIN}/SERV_CATASTRO_MINERO_WGS84/MapServer`, opacity: 0.8, pane: "catastro", ...opcionesImagen,
        dynamicLayers: JSON.stringify([{
          id: 0, source: { type: "mapLayer", mapLayerId: 0 },
          definitionExpression: "SUSTANCIA = 'N' AND LEYENDA IN ('TITULADO','TRAMITE')",
          drawingInfo: { showLabels: false, renderer: { type: "simple", symbol: {
            type: "esriSFS", style: "esriSFSSolid", color: [249, 115, 22, 90],
            outline: { type: "esriSLS", style: "esriSLSSolid", color: [234, 88, 12, 255], width: 1.5 } } } },
        }]),
      } as any) as any).bindPopup(popupCatastro),
    };

    grilla.current = L.layerGroup().addTo(m);
    seleccion.current = L.layerGroup().addTo(m);
    capaFormacion.current = L.layerGroup().addTo(m);
    capaAnalizadas.current = L.layerGroup().addTo(m);
    dibujo.current = L.layerGroup().addTo(m);
    resultados.current = L.layerGroup().addTo(m);
    marcaFabrica.current = L.marker(p.fabrica, { icon: ICONO_FABRICA, draggable: false, zIndexOffset: 1000, title: "Fábrica" });
    // Laptop: clic izquierdo = ver todo (y elegir la cuadrícula) · clic derecho = ver solo esa cuadrícula.
    // Celular (26/12/2026, pedido del usuario): 1 toque = información del punto (geología) · 2 toques seguidos = ver solo
    // esa cuadrícula y su tarjeta para analizarla (sin zoom con doble toque). «Ver todo» queda en la banda del enfoque.
    const tactil = window.matchMedia?.("(pointer: coarse)").matches ?? false;
    if (tactil) m.doubleClickZoom.disable();
    // barra de coordenadas: cursor en la laptop (máx. ~20 veces por segundo); centro del mapa en el celular
    let ultimoCursor = 0;
    if (!tactil) {
      m.on("mousemove", (e: L.LeafletMouseEvent) => {
        const t = performance.now();
        if (t - ultimoCursor < 50) return;
        ultimoCursor = t;
        onCursorRef.current?.(e.latlng.lat, e.latlng.lng);
      });
    }
    // (solo si este mapa sigue vivo: en desarrollo React lo monta y desmonta una vez)
    const alCentro = () => { if (mapa.current !== m) return; const c = m.getCenter(); onCursorRef.current?.(c.lat, c.lng); };
    m.on("moveend", () => { if (tactil) alCentro(); });
    m.whenReady(() => setTimeout(alCentro, 0));
    let espera: number | undefined;
    let ultimoToque = 0;
    let primerToque: [number, number] = [0, 0];
    m.on("contextmenu", (e: L.LeafletMouseEvent) => {
      if (tactil) return;
      e.originalEvent?.preventDefault();
      onEnfocarRef.current(e.latlng.lat, e.latlng.lng, false);
    });
    m.on("click", (e: L.LeafletMouseEvent) => {
      const sobre = clicEnResultado.current;
      clicEnResultado.current = false;
      // eligiendo cuadrados de 100 ha: cada toque cuenta al instante (sin esperar el doble toque)
      if (eligiendoRef.current) { onClickRef.current(e.latlng.lat, e.latlng.lng, false); return; }
      if (!tactil) {
        // tocar una zona A/B/C solo abre su ficha: no cambia el enfoque
        if (!sobre) onVerTodoRef.current();
        onClickRef.current(e.latlng.lat, e.latlng.lng, sobre);
        return;
      }
      const ahora = Date.now();
      window.clearTimeout(espera);
      if (ahora - ultimoToque < 320) {      // segundo toque: la cuadrícula (tarjeta «Analizar cuadrícula»)
        ultimoToque = 0;
        onEnfocarRef.current(primerToque[0], primerToque[1], sobre);
        return;
      }
      ultimoToque = ahora;
      const { lat, lng } = e.latlng;
      primerToque = [lat, lng];
      espera = window.setTimeout(() => (onToqueRef.current ?? onEnfocarRef.current)(lat, lng, sobre), 320);
    });
    m.on("moveend", dibujarGrilla);
    mapa.current = m;
    dibujarGrilla();
    setTimeout(() => m.invalidateSize(), 100);
    return () => {
      m.remove();
      mapa.current = null;
    };
  }, []);

  // ---- mapa base
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    for (const [k, l] of Object.entries(bases.current)) {
      if (k === p.base) l.addTo(m);
      else m.removeLayer(l);
    }
  }, [p.base]);

  // ---- capas GEOCATMIN encendidas/apagadas
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    for (const [id, capa] of Object.entries(capasRef.current) as [IdCapa, L.Layer][]) {
      if (p.capas[id] && !m.hasLayer(capa)) capa.addTo(m);
      if (!p.capas[id] && m.hasLayer(capa)) m.removeLayer(capa);
    }
    const f = marcaFabrica.current;
    if (f && p.capas.fabrica && !m.hasLayer(f)) f.addTo(m);
    if (f && !p.capas.fabrica && m.hasLayer(f)) m.removeLayer(f);
    dibujarGrilla();
  }, [p.capas]);

  // ---- formación elegida en el catálogo o búsqueda de texto: solo sus polígonos. Con la copia local del servidor
  //      los dibuja él (al instante, también con INGEMMET caído); si no, filtro `layerDefs` en GEOCATMIN.
  useEffect(() => {
    const g = capaFormacion.current;
    if (!g) return;
    g.clearLayers();
    const f = p.formacion;
    if (!f) return;
    if (p.filtroLocal) {
      g.addLayer(new CapaFiltroLocal(f.id, p.sqlInteres?.id ?? "arena_silicea"));
      return;
    }
    if (f.sql100) {
      g.addLayer(capaEsri({ url: `${GEOCATMIN}/SERV_GEOLOGIA_100K_INTEGRADA/MapServer`, layers: [6], layerDefs: { 6: f.sql100 }, opacity: 0.6, pane: "geologia", zIndex: 19, ...opcionesImagen } as any));
    }
    g.addLayer(capaEsri({ url: `${GEOCATMIN}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer`, layers: [7], layerDefs: { 7: f.sql50 }, opacity: 0.85, pane: "geologia", zIndex: 20, ...opcionesImagen } as any));
  }, [p.formacion, p.filtroLocal]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- punto de «Ver información»
  const marcaInfo = useRef<L.Marker | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (marcaInfo.current) { m.removeLayer(marcaInfo.current); marcaInfo.current = null; }
    const q = p.puntoInfo;
    if (!q) return;
    marcaInfo.current = L.marker([q.lat, q.lon], {
      interactive: false, keyboard: false, zIndexOffset: 900,
      icon: L.divIcon({ className: "marca-info", html: "<i></i>", iconSize: [22, 22], iconAnchor: [11, 11] }),
    }).addTo(m);
  }, [p.puntoInfo]);

  // ---- fábrica: posición y ficha
  useEffect(() => {
    const f = marcaFabrica.current;
    if (!f) return;
    f.setLatLng(p.fabrica);
    f.bindPopup(`<div class="pop"><b>🏭 Fábrica</b><br/>San Vicente de Cañete · Antigua Panamericana Sur<br/>
      ${gms(p.fabrica[0], true)} · ${gms(p.fabrica[1], false)}<br/>
      <small>${p.fabrica[0].toFixed(5)}, ${p.fabrica[1].toFixed(5)} · arrastra el ícono para corregirla</small></div>`);
  }, [p.fabrica]);

  // ---- cuadrículas ya analizadas: borde del color de la mejor clase + resumen
  useEffect(() => {
    const g = capaAnalizadas.current;
    if (!g) return;
    g.clearLayers();
    if (!p.capas.cuadricula) return;
    for (const a of p.analizadas) {
      const c = celda25(a.codigo);
      if (!c) continue;
      const color = a.clase ? COLOR_CLASE[a.clase] : "#94a3b8";
      L.rectangle([[c.sur, c.oeste], [c.norte, c.este]], {
        pane: "cuadricula", color, weight: 2, fillColor: color, fillOpacity: 0.07, interactive: false,
      }).addTo(g);
      L.marker([c.sur, c.este], {
        pane: "cuadricula", interactive: false, keyboard: false,
        // ancla de tamaño 0 en la esquina SE; el texto se dibuja hacia arriba-izquierda (dentro de la celda)
        icon: L.divIcon({ className: "etq-analizada", html: `<span>${escapar(a.etiqueta)}</span>`, iconSize: [0, 0], iconAnchor: [0, 0] }),
      }).addTo(g);
    }
  }, [p.analizadas, p.capas.cuadricula]);

  // ---- cuadrícula seleccionada + línea a la fábrica
  useEffect(() => {
    const g = seleccion.current;
    if (!g) return;
    g.clearLayers();
    const c = p.celdaSel;
    if (c) {
      L.rectangle([[c.sur, c.oeste], [c.norte, c.este]], {
        pane: "cuadricula", color: "#22d3ee", weight: 3, fillColor: "#22d3ee", fillOpacity: 0.12, interactive: false,
      }).addTo(g);
    }
    const h = p.resaltado;
    if (h) {
      L.rectangle([[h.sur, h.oeste], [h.norte, h.este]], {
        pane: "cuadricula", color: "#fde047", weight: 4, dashArray: "10 6", fill: false, interactive: false,
      }).addTo(g);
    }
    const d = p.destino;
    if (d && p.ruta?.bloques?.length) {
      // ruta por tramos: azul = pista asfaltada · café = trocha/afirmado · rosado punteado = a pie
      for (const b of p.ruta.bloques) {
        const pts = b.geometria.coordinates.map(([lon, lat]) => [lat, lon] as [number, number]);
        L.polyline(pts, { color: "#0f172a", weight: 8, opacity: 0.55, interactive: false }).addTo(g);
        L.polyline(pts, {
          color: COLOR_TRAMO_MAPA[b.tipo], weight: b.tipo === "a_pie" ? 4 : 5,
          dashArray: b.tipo === "a_pie" ? "6 8" : undefined,
        }).bindTooltip(`${b.km.toLocaleString("es-PE")} km · ${b.nombre}${b.vias.length ? ` — ${b.vias.slice(0, 2).join(", ")}` : ""}`, { sticky: true })
          .addTo(g);
      }
      L.circleMarker([d.lat, d.lon], { radius: 7, color: "#0f172a", weight: 2, fillColor: "#ec4899", fillOpacity: 1 })
        .bindTooltip(`Destino · ${p.ruta.km_total.toLocaleString("es-PE")} km desde la fábrica`).addTo(g);
    } else if (d && p.capas.fabrica) {
      L.polyline([p.fabrica, [d.lat, d.lon]], { color: "#fde047", weight: 3, dashArray: "8 6", interactive: false })
        .bindTooltip(formatoKm(distanciaKm(p.fabrica[0], p.fabrica[1], d.lat, d.lon)), { permanent: true, direction: "center", className: "etq-km" })
        .addTo(g);
    }
  }, [p.celdaSel, p.resaltado, p.destino, p.fabrica, p.capas.fabrica, p.ruta]);

  // ---- MEDIR: punto → vía más cercana (línea discontinua con los metros; la más cercana resaltada)
  const capaMedir = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("medir")) m.createPane("medir").style.zIndex = "655";
    capaMedir.current?.remove();
    const md = p.medicion;
    if (!md) { capaMedir.current = null; return; }
    const g = L.layerGroup();
    const fmt = (x: number) => (x >= 1000 ? `${(x / 1000).toLocaleString("es-PE", { maximumFractionDigits: 2 })} km` : `${x} m`);
    md.vias.forEach((v, i) => {
      const linea: L.LatLngExpression[] = [[md.lat, md.lon], [v.lat, v.lon]];
      L.polyline(linea, { pane: "medir", color: "#0b1118", weight: i === 0 ? 7 : 4, opacity: 0.8, interactive: false }).addTo(g);
      L.polyline(linea, { pane: "medir", color: i === 0 ? "#facc15" : "#e2e8f0", weight: i === 0 ? 4 : 2, dashArray: "8 6", interactive: false }).addTo(g);
      L.circleMarker([v.lat, v.lon], { pane: "medir", radius: i === 0 ? 6 : 4, color: "#0b1118", weight: 2, fillColor: i === 0 ? "#facc15" : "#e2e8f0", fillOpacity: 1 })
        .bindTooltip(`${v.tipo}${v.nombre ? ` ${v.nombre}` : ""} · ${fmt(v.m)}`).addTo(g);
      if (i === 0) {
        L.marker([(md.lat + v.lat) / 2, (md.lon + v.lon) / 2], { pane: "medir", interactive: false, keyboard: false,
          icon: L.divIcon({ className: "etq-medir", html: `<span>${fmt(v.m)}</span>`, iconSize: [0, 0] }) }).addTo(g);
      }
    });
    L.circleMarker([md.lat, md.lon], { pane: "medir", radius: 7, color: "#0b1118", weight: 2, fillColor: "#f97316", fillOpacity: 1, interactive: false }).addTo(g);
    g.addTo(m);
    capaMedir.current = g;
  }, [p.medicion]);

  // ---- PERFIL GEOLÓGICO A–A' (28/12/2026): la línea con A y A', el corredor de las medidas y las medidas usadas
  const capaPerfil = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("perfil")) m.createPane("perfil").style.zIndex = "656";
    capaPerfil.current?.remove();
    const pf = p.perfil;
    if (!pf || !pf.puntos.length) { capaPerfil.current = null; return; }
    const g = L.layerGroup();
    const ll = pf.puntos.map(([lon, lat]) => L.latLng(lat, lon));
    if (ll.length === 2) {
      // corredor: rectángulo a ±corredor m de la línea (donde se buscan las medidas que se proyectan)
      const [a, b] = ll;
      const latm = (a.lat + b.lat) / 2;
      const mx = 111320 * Math.cos((latm * Math.PI) / 180), my = 110540;
      const dx = (b.lng - a.lng) * mx, dy = (b.lat - a.lat) * my, L0 = Math.hypot(dx, dy) || 1;
      const ox = (-dy / L0) * pf.corredor, oy = (dx / L0) * pf.corredor;
      const lado = (q: L.LatLng, s: number) => L.latLng(q.lat + (s * oy) / my, q.lng + (s * ox) / mx);
      const esq = [lado(a, 1), lado(b, 1), lado(b, -1), lado(a, -1)];
      L.polygon(esq, { pane: "perfil", color: "#f8fafc", weight: 1, dashArray: "4 5", fill: true, fillColor: "#0b1118", fillOpacity: 0.08, interactive: false }).addTo(g);
      L.polyline(ll, { pane: "perfil", color: "#0b1118", weight: 7, opacity: 0.85, interactive: false }).addTo(g);
      L.polyline(ll, { pane: "perfil", color: "#ef4444", weight: 4, interactive: false }).addTo(g);
    }
    for (const md of pf.medidas) {
      L.circleMarker([md.lat, md.lon], { pane: "perfil", radius: 5, color: "#0b1118", weight: 2,
        fillColor: md.origen === "directa" ? "#f8fafc" : "#94a3b8", fillOpacity: 1 })
        .bindTooltip(`${md.n} · ${md.texto}`, { direction: "top" }).addTo(g);
      L.marker([md.lat, md.lon], { pane: "perfil", interactive: false, keyboard: false,
        icon: L.divIcon({ className: "etq-med-perfil", html: `<span>${md.n}</span>`, iconSize: [0, 0] }) }).addTo(g);
    }
    ll.forEach((q, i) => {
      L.marker(q, { pane: "perfil", interactive: false, keyboard: false,
        icon: L.divIcon({ className: "etq-perfil", html: `<span>${i === 0 ? "A" : "A'"}</span>`, iconSize: [0, 0] }) }).addTo(g);
    });
    g.addTo(m);
    capaPerfil.current = g;
  }, [p.perfil]);

  // ---- puntos de campo guardados (20/12/2026): banderita cobre numerada
  const capaMisPuntos = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("misPuntos")) m.createPane("misPuntos").style.zIndex = "650";
    capaMisPuntos.current?.remove();
    const pts = p.puntosGuardados ?? [];
    if (!pts.length) { capaMisPuntos.current = null; return; }
    const g = L.layerGroup();
    const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
    pts.forEach((q, i) => {
      // observación de campo (31/12/2026): color de su materia prima, anillo del grado químico y ficha con lo observado
      const o = q.obs;
      const gr = o ? gradoCampo(o.materia, o.quimica, o.refractarios) : null;
      const estilo = o ? ` style="background:${COLOR_MATERIA[o.materia] ?? "#c08a4a"};${gr ? `box-shadow:0 0 0 3px ${COLOR_NIVEL[gr.nivel]},0 2px 6px rgba(0,0,0,.5)` : ""}"` : "";
      const ficha = o ? `<div class="popup-obs"><b>Observación de campo</b> · ${esc(o.materia.replace(/_/g, " "))}`
        + (o.roca ? `<div>${esc(o.roca)}</div>` : "")
        + (o.unidad ? `<div><span class="eti">Unidad</span> ${esc(o.unidad)}${o.unidadCarta && o.unidadCarta !== o.unidad ? ` (carta: ${esc(o.unidadCarta)})` : ""}</div>` : "")
        + (o.quimica ? `<div>${esc(textoQuimica(o.materia, o.quimica))}</div>` : "")
        + (gr ? `<div style="color:${COLOR_NIVEL[gr.nivel]}">Grado: <b>${esc(gr.grado)}</b>${gr.nota ? ` · ${esc(gr.nota)}` : ""}</div>` : "")
        + (o.fotos?.length ? `<div class="tenue">${o.fotos.length} foto${o.fotos.length > 1 ? "s" : ""} (en Mis puntos de campo)</div>` : "") + "</div>" : "";
      L.marker([q.lat, q.lon], {
        pane: "misPuntos", keyboard: false,
        icon: L.divIcon({ className: `mi-punto ${q.analizado ? "hecho" : ""} ${o ? "obs" : ""}`, html: `<span${estilo}>${pts.length - i}</span>`, iconSize: [26, 26], iconAnchor: [13, 26] }),
      }).bindPopup(`<b>Punto ${pts.length - i}</b><br/>${q.lat.toFixed(6)}, ${q.lon.toFixed(6)}<br/><small>${new Date(q.fecha).toLocaleString("es-PE")}</small>${q.nota ? `<br/>${esc(q.nota)}` : ""}${ficha}`, { maxWidth: 320 })
        .addTo(g);
    });
    g.addTo(m);
    capaMisPuntos.current = g;
  }, [p.puntosGuardados]);

  // ---- RECORRIDO DE CAMPO (02/01/2027): el camino que se graba (o el que se abre) con sus fotos y videos. Se dibuja
  // desde recorrido.ts (suscribirMapa), sin pasar por App: así la app no se redibuja entera cada pocos segundos.
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("recorrido")) m.createPane("recorrido").style.zIndex = "648";
    const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
    let g: L.LayerGroup | null = null;
    const quitar = suscribirMapa((r) => {
      g?.remove();
      g = null;
      if (!r) return;
      g = L.layerGroup();
      const lineas = r.tramos.filter((t) => t.length);
      for (let i = 1; i < lineas.length; i++) {        // sin grabar (pausa): punteado gris
        const a = lineas[i - 1][lineas[i - 1].length - 1], b = lineas[i][0];
        L.polyline([a, b], { pane: "recorrido", color: "#9ca3af", weight: 3, dashArray: "6 7", interactive: false }).addTo(g);
      }
      for (const t of lineas) {
        L.polyline(t, { pane: "recorrido", color: "#ffffff", weight: 8, opacity: 0.9, interactive: false }).addTo(g);
        L.polyline(t, { pane: "recorrido", color: "#ff3385", weight: 4.5, interactive: false }).addTo(g);
      }
      const extremo = (ll: [number, number], cls: string, txt: string) => L.marker(ll, { pane: "recorrido", keyboard: false, interactive: false,
        icon: L.divIcon({ className: `rec-extremo ${cls}`, html: `<span>${txt}</span>`, iconSize: [22, 22], iconAnchor: [11, 11] }) }).addTo(g!);
      if (lineas.length) {
        extremo(lineas[0][0], "ini", "I");
        if (!r.vivo) { const u = lineas[lineas.length - 1]; extremo(u[u.length - 1], "fin", "F"); }
      }
      if (r.vivo && r.ultimo) L.marker(r.ultimo, { pane: "recorrido", keyboard: false, interactive: false,
        icon: L.divIcon({ className: "rec-vivo", html: "<span></span>", iconSize: [18, 18], iconAnchor: [9, 9] }) }).addTo(g);
      for (const q of r.marcas) {
        const flecha = q.rumbo != null ? `<i class="rumbo" style="transform:rotate(${Math.round(q.rumbo)}deg)"></i>` : "";
        const mk = L.marker([q.lat, q.lon], { pane: "recorrido", keyboard: false,
          icon: L.divIcon({ className: `rec-marca ${q.tipo}`, html: `${flecha}<span>${q.n}</span>`, iconSize: [26, 26], iconAnchor: [13, 13] }) });
        mk.bindPopup(`<div class="popup-rec">${q.mini ? `<img src="${q.mini}" alt=""/>` : ""}`
          + `<b>${q.tipo === "video" ? "Video" : "Foto"} N.º ${q.n}</b> · ${esc(horaPeru(q.t))}`
          + `<div class="mono">${q.lat.toFixed(6)}, ${q.lon.toFixed(6)}</div>`
          + `<div>Rumbo ${esc(rumboTexto(q.rumbo))}${q.prec != null ? ` · precisión ±${Math.round(q.prec)} m` : ""}${q.alt != null ? ` · alt. ${Math.round(q.alt)} m` : ""}</div>`
          + (q.nota ? `<div>${esc(q.nota)}</div>` : "")
          + `<button class="ver-marca">Ver ${q.tipo === "video" ? "el video" : "la foto"}</button></div>`, { maxWidth: 260 });
        mk.on("popupopen", (ev) => {
          ev.popup.getElement()?.querySelector(".ver-marca")?.addEventListener("click", () => { m.closePopup(); pedirAbrirMarca(q.id); });
        });
        mk.addTo(g);
      }
      g.addTo(m);
    });
    return () => { quitar(); g?.remove(); };
  }, []);

  // ---- lugares citados por los boletines (29/11/2026): círculo por aptitud para vidrio, cuadrado cobre = cantera
  const capaBol = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("boletines")) m.createPane("boletines").style.zIndex = "640";
    capaBol.current?.remove();
    const pts = p.puntosBoletin ?? [];
    if (!pts.length) { capaBol.current = null; return; }
    const g = L.layerGroup();
    const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
    for (const q of pts) {
      const cls = q.clase === "cantera" ? "cantera" : `nv-${q.nivel ?? "x"}`;
      L.marker([q.lat, q.lon], {
        pane: "boletines", keyboard: false,
        icon: L.divIcon({ className: `punto-bol ${cls}`, html: `<span>${q.n}</span>`, iconSize: [24, 24], iconAnchor: [12, 12] }),
      }).bindPopup(`<b>${q.n}. ${esc(q.nombre)}</b>${q.unidad ? `<br/>${esc(q.unidad)}` : ""}${q.detalle ? `<br/>${esc(q.detalle)}` : ""}`
        + `<br/><i>«${esc(q.cita.slice(0, 280))}${q.cita.length > 280 ? "…" : ""}»</i><br/><small>${esc(q.ref)}</small>`, { maxWidth: 320 })
        .addTo(g);
    }
    g.addTo(m);
    capaBol.current = g;
  }, [p.puntosBoletin]);

  // ---- estudios locales (31/12/2026, pedido del usuario: «no me aparece la ubicación; me sale luego, cuando ya estoy en
  // el PDF»): UN punto pequeño por lugar con los números de la tabla del informe («1–7, 12»); color = el mejor nivel del
  // lugar (blanco con borde = solo citas superadas); la ficha da las coordenadas y cada documento con su página
  const capaLoc = useRef<L.LayerGroup | null>(null);
  const marcasLoc = useRef<Record<string, L.Marker>>({});
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("locales")) m.createPane("locales").style.zIndex = "647";
    capaLoc.current?.remove();
    capaLoc.current = null;
    marcasLoc.current = {};
    const gs = p.puntosLocales ?? [];
    if (!gs.length) return;
    const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
    const clase: Record<string, string> = { alta: "alta", media: "media", baja: "baja", "débil": "no" };
    const g = L.layerGroup();
    const CAM = '<svg viewBox="0 0 24 24" width="10" height="10" fill="none" stroke="currentColor" stroke-width="2.4" '
      + 'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3z"/>'
      + '<circle cx="12" cy="13" r="3"/></svg>';
    for (const q of gs) {
      const u = q.pts[0].utm;
      // FOTOS de los documentos del lugar (02/01/2027): miniaturas en la ficha; tocar = el visor de la app
      const vistas = new Set<string>();
      const fotos: FotoVista[] = q.pts.flatMap((x) => (x.fotos ?? []).filter((f) => !vistas.has(f.imagen) && !!vistas.add(f.imagen))
        .map((f) => ({ ...f, quien: `N.º ${x.n}` })));
      const htmlFotos = fotos.length
        ? `<div class="pl-fotos">${fotos.slice(0, 3).map((f, k) => `<button type="button" data-i="${k}" title="${esc(`${f.quien} · ${f.doc} p. ${f.pagina ?? "—"}: ${f.titulo}`)}">`
          + `<img src="${esc(urlFigura(f.imagen))}" alt="" loading="lazy"/></button>`).join("")}`
          + (fotos.length > 3 ? `<button type="button" data-i="3" class="mas">+${fotos.length - 3}</button>` : "") + "</div>"
        : "";
      const filas = q.pts.map((x) => {
        const arch = q.docs[x.doc]?.archivo;
        const ref = `${x.doc}${x.anio ? ` (${x.anio})` : ""}, p. ${x.pagina ?? "—"}`;
        const enl = arch ? `<a href="${esc(`${API_URL}/biblioteca/pdf/${encodeURIComponent(arch)}#page=${x.pagina ?? 1}`)}" target="_blank" rel="noreferrer">${esc(ref)}</a>` : esc(ref);
        return `<li><b>${x.n}</b> ${enl} · ${esc(x.nivel ?? "—")}`
          + (x.unidad ? ` · ${esc(x.unidad)}` : "") + (x.superada_por ? ` · superada por ${esc(x.superada_por)}` : "") + "</li>";
      }).join("");
      const mk = L.marker([q.lat, q.lon], {
        pane: "locales", keyboard: false, title: `Estudios locales ${q.etiqueta}`,
        icon: L.divIcon({
          className: "punto-local",
          html: `<span class="pl-pt nv-${clase[q.nivel] ?? "no"}${q.soloSuperadas ? " sup" : ""}"></span><span class="pl-et">${esc(q.etiqueta)}${fotos.length ? ` ${CAM}` : ""}</span>`,
          iconSize: [14, 14], iconAnchor: [7, 7],
        }),
      }).bindPopup(`<b>Estudios locales · ${esc(q.etiqueta)}</b><br/>${esc(q.titulo)}`
        + `<br/><small>${q.lat.toFixed(5)}, ${q.lon.toFixed(5)} · ${u.este} E ${u.norte} N · zona ${u.zona} S</small>`
        + (q.pts[0].carta ? `<br/><small>Carta en el punto: ${esc(q.pts[0].carta)}</small>` : "")
        + `<ul class="pl-lista">${filas}</ul>` + htmlFotos, { maxWidth: 320, autoPanPaddingTopLeft: L.point(12, 76) });
      if (fotos.length) {
        mk.on("popupopen", (ev) => {
          ev.popup.getElement()?.querySelectorAll<HTMLButtonElement>(".pl-fotos button[data-i]").forEach((b) => {
            b.onclick = (e) => { e.stopPropagation(); abrirVisorDoc(fotos, Number(b.dataset.i)); };
          });
        });
      }
      mk.addTo(g);
      marcasLoc.current[q.clave] = mk;
    }
    g.addTo(m);
    capaLoc.current = g;
    // etiquetas que no se tapan: por orden de número, la que choca con otra etiqueta o con otro punto se oculta a ese
    // zoom (el punto queda y su ficha se abre al tocarlo); se recalcula al acercar o alejar
    const minN = (q: LugarLocal) => Math.min(...q.pts.map((x) => x.n));
    const lista = [...gs].sort((a, b) => minN(a) - minN(b));
    const ordenar = () => {
      const pts = lista.map((q) => m.latLngToContainerPoint([q.lat, q.lon]));
      const puestas: number[][] = [];
      lista.forEach((q, i) => {
        const el = marcasLoc.current[q.clave]?.getElement();
        if (!el) return;
        const w = (el.querySelector(".pl-et") as HTMLElement | null)?.offsetWidth ?? 40;
        const c = [pts[i].x + 9, pts[i].y - 8, pts[i].x + 9 + w, pts[i].y + 8];
        const choca = puestas.some((o) => c[0] < o[2] && o[0] < c[2] && c[1] < o[3] && o[1] < c[3])
          || pts.some((pt, j) => j !== i && pt.x + 7 > c[0] && pt.x - 7 < c[2] && pt.y + 7 > c[1] && pt.y - 7 < c[3]);
        el.classList.toggle("sin-et", choca);
        if (!choca) puestas.push(c);
      });
    };
    ordenar();
    m.on("zoomend", ordenar);
    return () => { m.off("zoomend", ordenar); };
  }, [p.puntosLocales]);

  // ---- concesiones elegidas (03/12/2026): borde cian con halo oscuro, encima de las zonas y de los boletines
  const capaConc = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("concesionesSel")) m.createPane("concesionesSel").style.zIndex = "645";
    capaConc.current?.remove();
    const cs = p.concesionesSel ?? [];
    if (!cs.length) { capaConc.current = null; return; }
    const g = L.layerGroup();
    const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
    for (const c of cs) {
      const gj = { type: "Feature", properties: {}, geometry: c.geometria } as unknown as GeoJSON.Feature;
      L.geoJSON(gj, { pane: "concesionesSel", interactive: false, style: { color: "#0b1118", weight: 7, opacity: 0.85, fill: false } }).addTo(g);
      const borde = L.geoJSON(gj, { pane: "concesionesSel", style: { color: "#00e5ff", weight: 3, opacity: 1, fill: false } });
      borde.bindTooltip(esc(c.nombre), { permanent: true, direction: "center", className: "etq-conc" });
      borde.bindPopup(`<b>${esc(c.nombre)}</b> · ${esc(c.codigo)}<br/>${esc(c.estado)} · ${c.ha_poligono} ha<br/>${esc(c.titular || "—")}`);
      borde.addTo(g);
    }
    g.addTo(m);
    capaConc.current = g;
  }, [p.concesionesSel]);

  // ---- derechos de un titular (28/12/2026): bordes finos en el pane «titular» (z 643, debajo de la elegida)
  const capaTit = useRef<L.LayerGroup | null>(null);
  const alTitular = useRef(p.onTitularConc);
  alTitular.current = p.onTitularConc;
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("titular")) m.createPane("titular").style.zIndex = "643";
    capaTit.current?.remove();
    capaTit.current = null;
    const cs = (p.titularConc ?? []).filter((c) => c.geometria);
    if (!cs.length) return;
    const g = L.layerGroup();
    const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
    for (const c of cs) {
      const col = c.vigente ? "#f59e0b" : "#94a3b8";
      const gj = { type: "Feature", properties: {}, geometry: c.geometria } as unknown as GeoJSON.Feature;
      L.geoJSON(gj, { pane: "titular", style: { color: col, weight: 1.8, opacity: 0.95, dashArray: c.vigente ? undefined : "5 4",
        fillColor: col, fillOpacity: 0.1 } })
        .bindTooltip(`<b>${esc(c.nombre)}</b> · ${esc(c.codigo)}<br/>${esc(c.estado)}${c.ha_total != null ? ` · ${c.ha_total.toLocaleString("es-PE")} ha` : ""}`, { sticky: true })
        .on("click", () => { clicEnResultado.current = true; alTitular.current?.(c.codigo); })
        .addTo(g);
    }
    g.addTo(m);
    capaTit.current = g;
  }, [p.titularConc]);

  // ---- FUENTES DE INFORMACIÓN (28/12/2026): áreas de los documentos en el pane «fuentes» (z 388, canvas: son ~1 400);
  //      las grandes debajo y las chicas y los puntos encima, para que se puedan tocar
  const capaFuentes = useRef<L.LayerGroup | null>(null);
  const rendFuentes = useRef<L.Canvas | null>(null);     // UN lienzo (si no, quedaba uno vacío por cada redibujo)
  const alFuente = useRef(p.onFuenteClic);
  alFuente.current = p.onFuenteClic;
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("fuentes")) m.createPane("fuentes").style.zIndex = "388";
    capaFuentes.current?.remove();
    capaFuentes.current = null;
    if (rendFuentes.current) m.removeLayer(rendFuentes.current);
    const xs = p.fuentes ?? [];
    if (!xs.length) return;
    const r = (rendFuentes.current ??= L.canvas({ pane: "fuentes", tolerance: 5 }));
    const g = L.layerGroup();
    const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
    const orden = [...xs].sort((a, b) => (b.punto ? -1 : b.km2 ?? 0) - (a.punto ? -1 : a.km2 ?? 0));
    for (const f of orden) {
      const clic = (e: L.LeafletMouseEvent) => { clicEnResultado.current = true; alFuente.current?.(e.latlng.lat, e.latlng.lng, f.punto ? f.clave : null); };
      const rot = `<b>${esc(f.codigo ?? "sin código")}</b> · ${esc(f.titulo.length > 90 ? f.titulo.slice(0, 88) + "…" : f.titulo)}`;
      if (f.geom) {
        const gj = { type: "Feature", properties: {}, geometry: f.geom } as unknown as GeoJSON.Feature;
        L.geoJSON(gj, { pane: "fuentes", renderer: r, style: { color: f.color, weight: 1.3, opacity: 0.85, dashArray: f.descargado ? undefined : "5 4",
          fillColor: f.color, fillOpacity: f.descargado ? 0.07 : 0.025 } } as L.GeoJSONOptions)
          .bindTooltip(rot, { sticky: true }).on("click", clic).addTo(g);
      } else if (f.punto) {
        L.circleMarker(f.punto, { pane: "fuentes", renderer: r, radius: 4.5, color: "#0b1118", weight: 1, fillColor: f.color,
          fillOpacity: f.descargado ? 1 : 0.7 }).bindTooltip(rot).on("click", clic).addTo(g);
      }
    }
    g.addTo(m);
    capaFuentes.current = g;
  }, [p.fuentes]);

  // ---- documento elegido en el panel de fuentes: borde grueso (pane «fuenteSel», z 389)
  const capaFuenteSel = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("fuenteSel")) m.createPane("fuenteSel").style.zIndex = "389";
    capaFuenteSel.current?.remove();
    capaFuenteSel.current = null;
    const f = p.fuenteSel;
    if (!f) return;
    const g = L.layerGroup();
    if (f.geom) {
      const gj = { type: "Feature", properties: {}, geometry: f.geom } as unknown as GeoJSON.Feature;
      L.geoJSON(gj, { pane: "fuenteSel", interactive: false, style: { color: "#0b1118", weight: 6, opacity: 0.55, fill: false } }).addTo(g);
      L.geoJSON(gj, { pane: "fuenteSel", interactive: false, style: { color: f.color, weight: 3, opacity: 1, fillColor: f.color, fillOpacity: 0.16 } }).addTo(g);
    } else if (f.punto) {
      L.circleMarker(f.punto, { pane: "fuenteSel", interactive: false, radius: 9, color: "#ffffff", weight: 3, fillColor: f.color, fillOpacity: 1 }).addTo(g);
    }
    g.addTo(m);
    capaFuenteSel.current = g;
  }, [p.fuenteSel]);

  // ---- geología de la concesión elegida (18/12/2026): un color por unidad, en el pane «geoConc» (z 644)
  const capaGeoConc = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("geoConc")) m.createPane("geoConc").style.zIndex = "644";
    capaGeoConc.current?.remove();
    capaGeoConc.current = null;
    const us = p.geoConcesion ?? [];
    if (!us.length) return;
    const g = L.layerGroup();
    const esc = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
    for (const u of us) {
      const gj = { type: "Feature", properties: {}, geometry: u.geometria } as unknown as GeoJSON.Feature;
      L.geoJSON(gj, { pane: "geoConc", style: { color: u.color, weight: 1, opacity: 0.9, fillColor: u.color, fillOpacity: 0.5 } })
        .bindTooltip(`${esc(u.simbolo ? `${u.simbolo} · ` : "")}${esc(u.unidad)}<br/>${u.ha.toLocaleString("es-PE")} ha · ${u.pct.toLocaleString("es-PE")} %`, { sticky: true })
        .addTo(g);
    }
    g.addTo(m);
    capaGeoConc.current = g;
  }, [p.geoConcesion]);

  // ---- EMIT (NASA): minerales por píxel de 60 m de la cuadrícula, en el pane «emit» (z 392: encima de la geología y
  // del catastro, debajo del velo del enfoque —que tiene el hueco justo en la cuadrícula— y de las zonas A/B/C)
  const capaEmitRef = useRef<{ capa: L.ImageOverlay; url: string } | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("emit")) m.createPane("emit").style.zIndex = "392";
    const c = p.capaEmit;
    const actual = capaEmitRef.current;
    if (actual && c && actual.url === c.url) { actual.capa.setOpacity(c.opacidad); return; }
    actual?.capa.remove();
    capaEmitRef.current = null;
    if (!c) return;
    const capa = L.imageOverlay(c.url, [[c.bbox[0], c.bbox[1]], [c.bbox[2], c.bbox[3]]],
      { pane: "emit", opacity: c.opacidad, interactive: false, className: "capa-emit" }).addTo(m);
    capaEmitRef.current = { capa, url: c.url };
  }, [p.capaEmit]);

  // ---- barrido de región: rectángulos coloreados por puntaje (violeta claro → oscuro) y puesto 1–10
  const capaBarrido = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("barrido")) m.createPane("barrido").style.zIndex = "366";
    capaBarrido.current?.remove();
    const celdas = p.barrido ?? [];
    if (!celdas.length) { capaBarrido.current = null; return; }
    const max = Math.max(1, ...celdas.map((c) => c.puntaje ?? 0));
    const g = L.layerGroup();
    for (const c of celdas) {
      const t = c.puntaje == null ? -1 : Math.sqrt(c.puntaje / max);   // raíz: que se distingan también las bajas
      const color = t < 0 ? "#94a3b8" : `rgb(${Math.round(245 - 111 * t)},${Math.round(208 - 183 * t)},${Math.round(254 - 111 * t)})`;
      L.rectangle([[c.sur, c.oeste], [c.norte, c.este]], {
        pane: "barrido", color: t < 0 ? "#94a3b8" : "#701a75", weight: 1, dashArray: c.puntaje == null ? "4 4" : undefined,
        fillColor: color, fillOpacity: t < 0 ? 0.1 : 0.25 + 0.45 * t, interactive: false,
      }).addTo(g);
      if (c.puesto != null && c.puesto <= 10) {
        L.marker([(c.sur + c.norte) / 2, (c.oeste + c.este) / 2], {
          pane: "barrido", interactive: false, keyboard: false,
          icon: L.divIcon({ className: "puesto-barrido", html: `<span>${c.puesto}</span>`, iconSize: [26, 26], iconAnchor: [13, 13] }),
        }).addTo(g);
      }
    }
    g.addTo(m);
    capaBarrido.current = g;
  }, [p.barrido]);

  // ---- curvas de nivel de la cuadrícula (encima del satélite, debajo de las áreas libres)
  const capaCurvas = useRef<L.ImageOverlay | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("curvas")) {
      const pc = m.createPane("curvas");
      pc.style.zIndex = "372";
      pc.style.pointerEvents = "none";
    }
    capaCurvas.current?.remove();
    capaCurvas.current = null;
    const c = p.curvas;
    if (!c) return;
    capaCurvas.current = L.imageOverlay(c.png, [[c.sur, c.oeste], [c.norte, c.este]], { pane: "curvas", opacity: 0.95, interactive: false }).addTo(m);
  }, [p.curvas]);

  // al trazar una ruta nueva, se encuadra completa (fábrica → destino)
  const ultimaRuta = useRef<Ruta | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m || !p.ruta || p.ruta === ultimaRuta.current) return;
    ultimaRuta.current = p.ruta;
    const pts = p.ruta.bloques.flatMap((b) => b.geometria.coordinates.map(([lon, lat]) => [lat, lon] as [number, number]));
    // se deja libre el espacio del panel de la ruta (a la derecha en la laptop, abajo en el celular)
    const ancho = m.getContainer().clientWidth, alto = m.getContainer().clientHeight;
    const abajoDerecha: [number, number] = ancho > 700 ? [400, 40] : [20, Math.round(alto * 0.58)];
    if (pts.length > 1) m.fitBounds(L.latLngBounds(pts), { paddingTopLeft: [40, 80], paddingBottomRight: abajoDerecha, maxZoom: 14 });
  }, [p.ruta]);

  // ---- «solo esta cuadrícula»: velo oscuro con un hueco en la cuadrícula, por encima de la
  // geología, el catastro, las áreas protegidas y la grilla, y por debajo de las zonas A/B/C
  const velo = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("foco")) {
      const panel = m.createPane("foco");
      panel.style.zIndex = "395";
      panel.style.pointerEvents = "none";
    }
    velo.current?.remove();
    velo.current = null;
    const f = p.foco;
    const libres = capasRef.current.areas_libres as CapaLibres | undefined;
    libres?.setLimite(f ? L.latLngBounds([f.sur, f.oeste], [f.norte, f.este]) : null);
    if (!f) return;
    const hueco: L.LatLngExpression[] = [[f.sur, f.oeste], [f.sur, f.este], [f.norte, f.este], [f.norte, f.oeste]];
    const mundo: L.LatLngExpression[] = [[-60, -150], [-60, -10], [30, -10], [30, -150]];
    velo.current = L.layerGroup([
      L.polygon([mundo, hueco], { pane: "foco", stroke: false, fillColor: "#0b1220", fillOpacity: 0.86, interactive: false }),
      L.rectangle([[f.sur, f.oeste], [f.norte, f.este]], { pane: "foco", color: "#22d3ee", weight: 3, fill: false, interactive: false }),
    ]).addTo(m);
  }, [p.foco?.codigo]);

  // ---- fondo sin internet: límites de departamentos y provincias (public/geologia/limites.json)
  const capaLimites = useRef<L.GeoJSON | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    m.getContainer().classList.toggle("sin-internet", !!p.sinInternet);
    if (!p.sinInternet) { capaLimites.current?.remove(); return; }
    if (capaLimites.current) { capaLimites.current.addTo(m); return; }
    if (!m.getPane("limitesOff")) { const pn = m.createPane("limitesOff"); pn.style.zIndex = "340"; }
    fetch(`${import.meta.env.BASE_URL}geologia/limites.json`).then((r) => r.json()).then((gj) => {
      capaLimites.current = L.geoJSON(gj, {
        pane: "limitesOff", interactive: false,
        style: (f) => (f?.properties?.nivel === 1
          ? { color: "#cbd5e1", weight: 1.6, fill: true, fillColor: "#1e293b", fillOpacity: 1 }
          : { color: "#64748b", weight: 0.7, fill: false, dashArray: "3 3" }),
      });
      if (p.sinInternet && mapa.current) capaLimites.current.addTo(mapa.current);
    }).catch(() => { /* la app sin el archivo: queda el fondo liso */ });
  }, [p.sinInternet]);

  // ---- geología sin internet: cambia a la copia guardada en la app
  useEffect(() => {
    const c = capasRef.current as Record<string, any>;
    for (const id of ["geo50", "geo100", "geo50_si", "geo100_si"]) c[id]?.usarLocal?.(!!p.geologiaLocal);
  }, [p.geologiaLocal]);

  // ---- capas «rocas de interés»: siguen a la materia prima elegida
  useEffect(() => {
    const c = capasRef.current as Record<string, any> | null;
    if (!c) return;
    c.geo50_si?.setLayerDefs?.({ 7: p.sqlInteres?.sql50 || sqlSilice(["LITOLOGIA", "DESCRIP"]) });
    c.geo100_si?.setLayerDefs?.({ 6: p.sqlInteres?.sql100 || sqlSilice(["DESCRIP"]) });
    c.geo50_si?.setMaterial?.(p.sqlInteres?.id, firma(p.sqlInteres?.sql100));
    // sin internet (copia de la app): la arena silícea usa su clase A/B/C guardada; las demás, su propio filtro
    const silice = !p.sqlInteres?.id || p.sqlInteres.id === "arena_silicea";
    c.geo50_si?.setFiltroLocal?.(silice ? null : p.sqlInteres?.sql50 ?? null, silice ? null : p.sqlInteres?.sql100 ?? null);
    c.geo100_si?.setFiltroLocal?.(silice ? null : p.sqlInteres?.sql100 ?? null);
    c.fotos_doc?.setActiva?.(p.sqlInteres?.id);
    c.zonas_est?.setActiva?.(p.sqlInteres?.id);
    c.aureolas?.setActiva?.(p.sqlInteres?.id);
  }, [p.sqlInteres?.sql50, p.sqlInteres?.sql100, p.sqlInteres?.id]);

  // ---- fotos de los documentos: botones de materia prima del panel de capas
  useEffect(() => {
    (capasRef.current as Record<string, any> | null)?.fotos_doc?.setFiltro?.(p.fotosMaterias ?? []);
  }, [(p.fotosMaterias ?? []).join("|")]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- zonas estudiadas: radio y tipos de estudio del panel de capas
  useEffect(() => {
    (capasRef.current as Record<string, any> | null)?.zonas_est?.setFiltro?.(p.zonasRadio ?? 300, p.zonasGrupos ?? []);
  }, [p.zonasRadio, (p.zonasGrupos ?? []).join("|")]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- cuadrículas de 100 ha sobre lo libre + petitorios propuestos (pane «petitorio»)
  const capaC100 = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("petitorio")) m.createPane("petitorio").style.zIndex = "397";
    if (!capaC100.current || !m.hasLayer(capaC100.current)) capaC100.current = L.layerGroup().addTo(m);
    const g = capaC100.current;
    g.clearLayers();
    // mientras el usuario elige cuadrados, las zonas y demás capas no toman el clic (Leaflet lo detiene al abrir su ficha)
    m.getContainer().classList.toggle("eligiendo-c100", !!p.c100Eligiendo || !!p.marcandoPunto);
    const sinFichas = () => m.closePopup();
    if (p.c100Eligiendo || p.marcandoPunto) { m.closePopup(); m.on("popupopen", sinFichas); }
    const r = p.cuadriculas100;
    if (!r) return () => { m.off("popupopen", sinFichas); };
    const eligiendo = !!p.c100Eligiendo;
    const en = new Map<string, string>();
    r.propuestas.forEach((x) => x.cuadriculas.forEach((c) => { if (!en.has(`${c.e}:${c.n}`)) en.set(`${c.e}:${c.n}`, x.nombre ?? `P${x.n}`); }));
    // grilla completa de 1 km sobre la cuadrícula mientras el usuario elige
    if (eligiendo) {
      const [o, s_, e_, n_] = r.bbox;
      const us = [utm(s_, o), utm(n_, e_), utm(s_, e_), utm(n_, o)].filter((u) => u.zona === r.zona);
      if (us.length) {
        const e0 = Math.floor(Math.min(...us.map((u) => u.este)) / 1000), e1 = Math.ceil(Math.max(...us.map((u) => u.este)) / 1000);
        const n0 = Math.floor(Math.min(...us.map((u) => u.norte)) / 1000), n1 = Math.ceil(Math.max(...us.map((u) => u.norte)) / 1000);
        const est = { pane: "petitorio", color: "#fdba74", weight: 1.2, opacity: 0.85, interactive: false };
        for (let k = e0; k <= e1; k++) L.polyline([utmAGeo(k * 1000, n0 * 1000, r.zona), utmAGeo(k * 1000, n1 * 1000, r.zona)], est).addTo(g);
        for (let k = n0; k <= n1; k++) L.polyline([utmAGeo(e0 * 1000, k * 1000, r.zona), utmAGeo(e1 * 1000, k * 1000, r.zona)], est).addTo(g);
      }
    }
    for (const c of r.celdas) {
      const ha = c.libre + c.libreR;
      if (ha < 1 && !en.has(`${c.e}:${c.n}`)) continue;
      L.polygon(esquinasC100(c), { pane: "petitorio", color: "#e5e7eb", weight: 1, opacity: 0.8, fillColor: "#16c55e",
        fillOpacity: Math.min(0.45, 0.06 + ha / 220), interactive: !eligiendo })
        .bindTooltip(`${en.has(`${c.e}:${c.n}`) ? `${en.get(`${c.e}:${c.n}`)} · ` : ""}E ${c.e * 1000} · N ${c.n * 1000}<br>${Math.round(c.libre)} ha libres${c.libreR >= 1 ? ` + ${Math.round(c.libreR)} con permiso` : ""} · ${Math.round(c.conc)} en concesión · ${Math.round(c.noApto)} no apto`, { sticky: true })
        .addTo(g);
      if (ha >= 1) L.marker(utmAGeo(c.e * 1000 + 500, c.n * 1000 + 500, c.zona), { pane: "petitorio", interactive: false,
        icon: L.divIcon({ className: "etq-c100", html: `${Math.round(ha)}`, iconSize: [30, 14] }) }).addTo(g);
    }
    // cuadrados elegidos por el usuario (naranja), aunque aún no formen un petitorio válido
    for (const c of p.c100Mios ?? []) {
      L.polygon(esquinasC100(c), { pane: "petitorio", color: "#ffffff", weight: 3, fillColor: "#f97316", fillOpacity: 0.6, interactive: false }).addTo(g);
    }
    for (const x of r.propuestas) {
      if (eligiendo) continue;   // mientras elige, solo sus cuadrados naranjas (sin los bordes de P1, P2…)
      const anillo = x.vertices.map((v) => utmAGeo(v.este, v.norte, r.zona));
      const col = x.propio ? "#f97316" : "#d946ef";
      L.polygon(anillo, { pane: "petitorio", color: "#111827", weight: 7, opacity: 0.8, fill: false, interactive: false }).addTo(g);
      L.polygon(anillo, { pane: "petitorio", color: col, weight: 3.5, fill: false, interactive: false }).addTo(g);
      // rótulo FUERA del petitorio, sobre su borde norte (13/12/2026: «Mío» tapaba la parte de interés)
      const nMax = Math.max(...x.cuadriculas.map((c) => c.n)) + 1;
      const enNorte = x.cuadriculas.filter((c) => c.n + 1 === nMax).map((c) => c.e);
      const eMed = (Math.min(...enNorte) + Math.max(...enNorte) + 1) / 2;
      const txt = `${x.propio ? "Mi petitorio" : `P${x.n}`} · ${x.cuadriculas.length * 100} ha`;
      L.marker(utmAGeo(eMed * 1000, nMax * 1000, r.zona), { pane: "petitorio", interactive: false,
        icon: L.divIcon({ className: x.propio ? "etq-pet propio" : "etq-pet", html: `<span>${txt}</span>`, iconSize: [0, 0] }) }).addTo(g);
    }
    return () => { m.off("popupopen", sinFichas); };
  }, [p.cuadriculas100, p.c100Eligiendo, p.c100Mios, p.marcandoPunto]);

  // ---- cuadrículas de petitorio (100 ha = 1 km × 1 km, vértices en múltiplos de 1 000 m UTM WGS84)
  const capaPetitorio = useRef<L.LayerGroup | null>(null);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("petitorio")) m.createPane("petitorio").style.zIndex = "397";
    // (si quedó enganchada a un mapa anterior —React monta y desmonta en desarrollo— se crea de nuevo)
    if (!capaPetitorio.current || !m.hasLayer(capaPetitorio.current)) capaPetitorio.current = L.layerGroup().addTo(m);
    const g = capaPetitorio.current;
    const dibujar = () => {
      g.clearLayers();
      const pt = p.petitorio;
      if (!pt || (!pt.activo && !pt.celdas.length)) return;
      // grilla de 1 km en la zona UTM del centro (solo con zoom suficiente)
      if (pt.activo && m.getZoom() >= 12) {
        const b = m.getBounds(), c = m.getCenter();
        const z = utm(c.lat, c.lng).zona;
        const esq = [utm(b.getSouth(), b.getWest()), utm(b.getNorth(), b.getEast()), utm(b.getSouth(), b.getEast()), utm(b.getNorth(), b.getWest())]
          .filter((u) => u.zona === z);
        if (esq.length) {
          const e0 = Math.floor(Math.min(...esq.map((u) => u.este)) / 1000) - 1, e1 = Math.ceil(Math.max(...esq.map((u) => u.este)) / 1000) + 1;
          const n0 = Math.floor(Math.min(...esq.map((u) => u.norte)) / 1000) - 1, n1 = Math.ceil(Math.max(...esq.map((u) => u.norte)) / 1000) + 1;
          if ((e1 - e0) * (n1 - n0) < 9000) {
            const estilo = { pane: "petitorio", color: "#e9c99c", weight: 1, opacity: 0.75, interactive: false };
            for (let e = e0; e <= e1; e++) L.polyline([utmAGeo(e * 1000, n0 * 1000, z), utmAGeo(e * 1000, n1 * 1000, z)], estilo).addTo(g);
            for (let n = n0; n <= n1; n++) L.polyline([utmAGeo(e0 * 1000, n * 1000, z), utmAGeo(e1 * 1000, n * 1000, z)], estilo).addTo(g);
          }
        }
      }
      for (const cd of pt.celdas) {
        L.polygon(esquinasC100(cd), { pane: "petitorio", color: "#c08a4a", weight: 2.5, fillColor: "#c08a4a", fillOpacity: 0.35, interactive: false })
          .bindTooltip(`E ${cd.e * 1000} · N ${cd.n * 1000}`, { direction: "center" })
          .addTo(g);
      }
    };
    dibujar();
    m.on("moveend", dibujar);
    return () => { m.off("moveend", dibujar); };
  }, [p.petitorio]);

  // ---- borde de la cuadrícula analizada
  useEffect(() => {
    const g = dibujo.current;
    if (!g) return;
    g.clearLayers();
    if (p.area) {
      L.polygon(p.area.map(([lng, lat]) => [lat, lng] as [number, number]), {
        color: "#22d3ee", weight: 2, dashArray: "6 4", fill: false, interactive: false,
      }).addTo(g);
    }
  }, [p.area]);

  // ---- resultados (afloramientos + RMI)
  useEffect(() => {
    const g = resultados.current;
    const m = mapa.current;
    if (!g || !m) return;
    g.clearLayers();
    capasAfl.current = {};
    if (!p.capas.resultados) return;
    // (24/11/2026, «resáltalas, me pierdo»): las APTAS para vidrio por su descripción van encima, gruesas, con halo
    // oscuro y etiqueta con el nombre de la formación; las no aptas, tenues y punteadas. Sin lectura: por clase.
    const R = { alta: 0, media: 1, baja: 2, no: 3 } as const;
    const nivel = (a: Afloramiento) => p.vidrio?.[a.id];
    const orden = [...p.afloramientos].sort((x, y) => (p.vidrio ? R[nivel(y) ?? "no"] - R[nivel(x) ?? "no"] : 0) || (x.clase < y.clase ? 1 : -1));
    for (const a of orden) {
      const nv = nivel(a);
      const apta = nv === "alta" || nv === "media";
      if (apta) {   // halo oscuro debajo del borde: separa la zona de la geología y de la foto
        L.geoJSON(a.geometria as any, { style: { color: "#0b1118", weight: nv === "alta" ? 7 : 6, opacity: 0.8, fill: false }, interactive: false }).addTo(g);
      }
      const capa = L.geoJSON(a.geometria as any, { style: estiloZona(a, nv, null, p.zonasSoloBorde) })
        .bindPopup(popupAfloramiento(a, p.statsPorId[a.id], p.fabrica));
      capa.on("click", () => { clicEnResultado.current = true; });
      capa.addTo(g);
      capasAfl.current[a.id] = capa;
      if (apta) {
        L.marker([a.centro[1], a.centro[0]], {
          interactive: false, keyboard: false,
          icon: L.divIcon({ className: `etq-zona ${nv}`, html: `<span>${escapar(nombreCorto(a.unidad))}</span>`, iconSize: undefined as any }),
        }).addTo(g);
      }
    }
  }, [p.afloramientos, p.statsPorId, p.capas.resultados, p.fabrica, p.vidrio]);

  // zona elegida en la lista: celeste y gruesa; las demás se atenúan (sin volver a crear las capas)
  useEffect(() => {
    for (const a of p.afloramientos) {
      capasAfl.current[a.id]?.setStyle(estiloZona(a, p.vidrio?.[a.id], p.zonaSel ?? null, p.zonasSoloBorde));
    }
    if (p.zonaSel) capasAfl.current[p.zonaSel]?.bringToFront();
  }, [p.zonaSel, p.afloramientos, p.vidrio, p.zonasSoloBorde]);

  // ---- capas satelitales de la cuadrícula (Sentinel-2).
  // Se crean una vez por análisis; el efecto de capas las prende/apaga.
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    for (const id of Object.keys(CAPAS_SATELITE) as IdCapa[]) {
      const vieja = capasRef.current[id];
      if (vieja) m.removeLayer(vieja);
      delete capasRef.current[id];
    }
    const s = p.sentinel;
    if (!s?.disponible || !s.bbox || !s.capas) return;
    const [x0, y0, x1, y1] = s.bbox;
    const limites: L.LatLngBoundsExpression = [[y0, x0], [y1, x1]];
    for (const [id, def] of Object.entries(CAPAS_SATELITE) as [IdCapa, { opacidad: number; z: number }][]) {
      const url = urlSatelite(s.capas, id);
      if (!url) continue;
      // zIndex: orden fijo al superponer (fotos abajo, hierro y arcillas arriba)
      const capa = L.imageOverlay(url, limites, { pane: "sentinel", opacity: p.opacidades?.[id] ?? def.opacidad, zIndex: def.z, interactive: false });
      capasRef.current[id] = capa;
      if (p.capas[id]) capa.addTo(m);
    }
  }, [p.sentinel]);

  // ---- transparencia elegida por el usuario (sin volver a crear las capas)
  useEffect(() => {
    for (const id of Object.keys(GEO_OPACIDAD) as IdCapa[]) {
      (capasRef.current[id] as any)?.setOpacity?.(p.opacidades?.[id] ?? GEO_OPACIDAD[id]);
    }
    for (const [id, def] of Object.entries(CAPAS_SATELITE) as [IdCapa, { opacidad: number }][]) {
      const c = capasRef.current[id] as L.ImageOverlay | undefined;
      c?.setOpacity?.(p.opacidades?.[id] ?? def.opacidad);
    }
  }, [p.opacidades]);

  // ---- mi ubicación: punto azul; siguiendo el GPS, cono hacia donde miras/te mueves + círculo de precisión
  //      y, con guía, línea discontinua hasta el destino
  const capaGps = useRef<L.LayerGroup | null>(null);
  const onArrastreRef = useRef(p.onArrastre);
  onArrastreRef.current = p.onArrastre;
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    const f = () => onArrastreRef.current?.();
    m.on("dragstart", f);
    return () => { m.off("dragstart", f); };
  }, []);
  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    if (!m.getPane("gps")) m.createPane("gps").style.zIndex = "660";
    marcaUbicacion.current?.remove();
    capaGps.current?.remove();
    if (!p.ubicacion) return;
    const g = L.layerGroup();
    if (p.precision && p.precision > 8)
      L.circle(p.ubicacion, { pane: "gps", radius: p.precision, color: "#2563eb", weight: 1, opacity: 0.5, fillColor: "#3b82f6", fillOpacity: 0.12, interactive: false }).addTo(g);
    if (p.guia)
      L.polyline([p.ubicacion, [p.guia.lat, p.guia.lon]], { pane: "gps", color: "#facc15", weight: 3, dashArray: "6 8", opacity: 0.9, interactive: false }).addTo(g);
    if (p.guia)
      L.circleMarker([p.guia.lat, p.guia.lon], { pane: "gps", radius: 7, color: "#0b1118", weight: 2, fillColor: "#facc15", fillOpacity: 1 }).bindTooltip(p.guia.nombre).addTo(g);
    const cono = p.rumbo != null
      ? `<svg class="cono-gps" viewBox="0 0 80 80" width="80" height="80" style="transform:rotate(${p.rumbo}deg)"><defs><radialGradient id="gcono" cx="50%" cy="100%" r="100%"><stop offset="0%" stop-color="#3b82f6" stop-opacity=".55"/><stop offset="100%" stop-color="#3b82f6" stop-opacity="0"/></radialGradient></defs><path d="M40 40 L18 4 A40 40 0 0 1 62 4 Z" fill="url(#gcono)"/></svg>`
      : "";
    marcaUbicacion.current = L.marker(p.ubicacion, {
      pane: "gps", interactive: false, keyboard: false,
      icon: L.divIcon({ className: "marca-gps", iconSize: [80, 80], iconAnchor: [40, 40], html: `${cono}<span class="punto-gps"></span>` }),
    }).addTo(m);
    g.addTo(m);
    capaGps.current = g;
  }, [p.ubicacion, p.rumbo, p.precision, p.guia]);

  const lugarCapa = useRef<L.LayerGroup | null>(null);
  useImperativeHandle(ref, () => ({
    irA(a) {
      const m = mapa.current;
      const capa = capasAfl.current[a.id] ?? L.geoJSON(a.geometria as any);
      if (!m) return;
      m.fitBounds(capa.getBounds(), { padding: [30, 30], maxZoom: 15 });
      if (capasAfl.current[a.id]) setTimeout(() => capasAfl.current[a.id]?.openPopup(L.latLng(a.centro[1], a.centro[0])), 400);
    },
    irAPunto(lat, lon, zoom = 14) {
      mapa.current?.flyTo([lat, lon], zoom, { duration: 1.2 });
    },
    irALocal(clave, tapa) {
      const mk = marcasLoc.current[clave], m = mapa.current;
      if (!mk || !m) return;
      const z = Math.max(m.getZoom(), 15);
      let abierta = false;
      const abrir = () => { if (!abierta) { abierta = true; mk.openPopup(); } };
      m.once("moveend", abrir);
      setTimeout(abrir, 1500);                 // por si el mapa no se mueve (ya estaba ahí)
      m.flyTo(m.unproject(m.project(mk.getLatLng(), z).add([-(tapa?.izq ?? 0) / 2, (tapa?.abajo ?? 0) / 2]), z), z, { duration: 1.2 });
    },
    vistaComoPoligono() {
      const b = mapa.current!.getBounds();
      const o = Math.max(b.getWest(), -81.5), e = Math.min(b.getEast(), -68.5);
      const s = Math.max(b.getSouth(), -18.5), n = Math.min(b.getNorth(), 0.2);
      return [[o, s], [e, s], [e, n], [o, n]];
    },
    encuadrar(poligono) {
      mapa.current?.fitBounds(L.latLngBounds(poligono.map(([lng, lat]) => [lat, lng] as [number, number])), { padding: [20, 20] });
    },
    cerrarFichas() {
      mapa.current?.closePopup();
    },
    marcarLugar(l) {
      const m = mapa.current;
      if (!m) return;
      lugarCapa.current?.remove();
      lugarCapa.current = null;
      if (!l) return;
      const g = L.layerGroup();
      L.circleMarker([l.lat, l.lon], { radius: 9, color: "#0b1118", weight: 3, fillColor: "#fbbf24", fillOpacity: 1, pane: "markerPane" }).addTo(g);
      L.marker([l.lat, l.lon], { opacity: 0, interactive: false })
        .bindTooltip(`<b>${l.nombre.replace(/</g, "&lt;")}</b>${l.sub ? `<br><small>${l.sub.replace(/</g, "&lt;")}</small>` : ""}`,
          { permanent: true, direction: "top", offset: [0, -8], className: "etq-lugar" })
        .addTo(g);
      g.addTo(m);
      lugarCapa.current = g;
    },
  }), []);

  return <div ref={divRef} className="mapa" />;
});

export default Mapa;
