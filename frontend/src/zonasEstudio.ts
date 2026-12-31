// ZONAS ESTUDIADAS (31/12/2026, pedido del usuario: «así como la cámara, que le das clic y aparece la imagen, pintar la
// zona del boletín que se ha estudiado, o donde se hizo un análisis de riesgo, de ese punto»).
// GET /fuentes/zonas: cada documento LOCAL del índice de INGEMMET y de la biblioteca (informes técnicos de peligros =
// punto; cartas, Serie L 1:50 000, peligros geológicos Serie C, estudios locales… = su área). Al tocar el mapa se
// listan TODOS los estudios de ese punto: qué estudiaron, año, lugar, si está en tu biblioteca y lo que dice de las
// materias primas (búsqueda por palabras clave, documentos a <= 300 km de la planta), con la mejor cita y su página.
import L from "leaflet";
import { API_URL, pedirCrudo } from "./api";

interface Cita {
  unidad: string | null; nivel: string; pagina: number; ocr: boolean; cita: string;
  quimica: Record<string, number>; lugar: string | null; a_favor: string[]; en_contra: string[];
}
interface InteresMateria {
  n: number; alta: number; media: number; baja: number; mineralizacion: number; mejor: string;
  unidades: { unidad: string; tipo: string; nivel: string; pagina: number; n: number }[]; citas: Cita[];
}
interface Interes { archivo: string; paginas: number; menciones: number; materias: Record<string, InteresMateria> }
export interface ZonaEstudio {
  codigo: string | null; serie: string; tipo: string | null; titulo: string; anio: number | null; tema: string | null;
  lugar: string | null; autor: string | null; link: string | null; punto: [number, number] | null;
  geom: { type: string; coordinates: any } | null; km2: number | null; km: number | null; descargado: boolean;
  archivo?: string | null; paginas?: number | null; uso: Record<string, any> | null; interes: Interes | null;
}
interface Respuesta {
  zonas: ZonaEstudio[]; series: Record<string, { nombre: string; color: string }>; biblioteca_en_vivo: boolean;
  lectura: { generado: string | null; radio_km: number | null; documentos: number };
}

/** grupos de los botones del panel de capas */
export const GRUPOS_ZONA: { id: string; nombre: string; series: string[] }[] = [
  { id: "peligros", nombre: "Peligros y riesgo", series: ["IT", "C"] },
  { id: "cartas", nombre: "Cartas geológicas", series: ["A", "SL"] },
  { id: "economica", nombre: "Geología económica", series: ["B"] },
  { id: "otros", nombre: "Estudios locales y otros", series: ["L", "D", "OT", "?"] },
];
const NOMBRE_MAT: Record<string, string> = {
  silice: "Sílice", caliza: "Caliza", dolomita: "Dolomita", feldespato_k: "Feldespato potásico", feldespato_na: "Feldespato sódico",
};
/** id de la materia prima de la app → id de la búsqueda por palabras */
const MAT_LECTURA: Record<string, string> = { arena_silicea: "silice" };
const COLOR_NIVEL: Record<string, string> = { alta: "#16a34a", media: "#ca8a04", baja: "#64748b", "no (mineralización)": "#dc2626" };

const esc = (s: unknown) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
const mil = (n: number) => n.toLocaleString("es-PE", { maximumFractionDigits: 0 });

/** punto dentro de un Polygon / MultiPolygon de GeoJSON ([lon, lat]) */
function dentro(geom: ZonaEstudio["geom"], lat: number, lon: number): boolean {
  if (!geom) return false;
  const polis = geom.type === "Polygon" ? [geom.coordinates] : geom.type === "MultiPolygon" ? geom.coordinates : [];
  for (const pol of polis) {
    let ins = false;
    pol.forEach((anillo: [number, number][], k: number) => {
      let c = false;
      for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i++) {
        const [xi, yi] = anillo[i], [xj, yj] = anillo[j];
        if ((yi > lat) !== (yj > lat) && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) c = !c;
      }
      if (k === 0) ins = c; else if (c) ins = false;      // agujero
    });
    if (ins) return true;
  }
  return false;
}

/** centro del área: el promedio de su anillo mayor (si cae fuera del polígono, el centro del recuadro) */
function centro(geom: ZonaEstudio["geom"]): [number, number] | null {
  if (!geom) return null;
  const polis: [number, number][][][] = geom.type === "Polygon" ? [geom.coordinates] : geom.type === "MultiPolygon" ? geom.coordinates : [];
  let mejor: [number, number][] | null = null, area = -1;
  for (const pol of polis) {
    const r = pol[0];
    let a = 0;
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) a += (r[j][0] + r[i][0]) * (r[j][1] - r[i][1]);
    if (Math.abs(a) > area) { area = Math.abs(a); mejor = r; }
  }
  if (!mejor?.length) return null;
  const lon = mejor.reduce((t, q) => t + q[0], 0) / mejor.length, lat = mejor.reduce((t, q) => t + q[1], 0) / mejor.length;
  if (dentro(geom, lat, lon)) return [lat, lon];
  const xs = mejor.map((q) => q[0]), ys = mejor.map((q) => q[1]);
  return [(Math.min(...ys) + Math.max(...ys)) / 2, (Math.min(...xs) + Math.max(...xs)) / 2];
}

const LIBRO = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="#fff" stroke-width="2.2" '
  + 'stroke-linecap="round" stroke-linejoin="round"><path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/>'
  + '<path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/></svg>';
function iconoLibro(color: string, descargado: boolean): L.DivIcon {
  return L.divIcon({
    className: "marca-zona", iconSize: [22, 22], iconAnchor: [11, 11],
    html: `<span class="libro-zona${descargado ? "" : " falta"}" style="background:${color}">${LIBRO}</span>`,
  });
}

export class CapaZonas extends L.Layer {
  private grupo = L.layerGroup();
  private datos: Respuesta | null = null;
  private cargando = false;
  private radio = 300;
  private grupos = new Set(GRUPOS_ZONA.map((g) => g.id));
  private activa = "silice";
  private render: L.Canvas | null = null;
  private visibles: ZonaEstudio[] = [];

  /** botones del panel: radio (300 km de la planta o 0 = todo el Perú) y qué tipos de estudio */
  setFiltro(radio: number, grupos: string[]) {
    const g = new Set(grupos.length ? grupos : GRUPOS_ZONA.map((x) => x.id));
    if (radio === this.radio && g.size === this.grupos.size && [...g].every((x) => this.grupos.has(x))) return;
    this.radio = radio;
    this.grupos = g;
    this.dibujar();
  }

  /** materia prima elegida en la app: su interés va primero en la ficha */
  setActiva(m: string | undefined) {
    this.activa = MAT_LECTURA[m || "arena_silicea"] ?? (m || "silice");
  }

  onAdd(map: L.Map) {
    this.render = this.render ?? L.canvas({ pane: "zonasEst", padding: 0.3 });
    this.grupo.addTo(map);
    if (this.datos) this.dibujar(); else this.cargar();
    return this;
  }

  onRemove() {
    this.grupo.clearLayers();
    this.grupo.remove();
    return this;
  }

  private cargar() {
    if (this.cargando) return;
    this.cargando = true;
    pedirCrudo(`${API_URL}/fuentes/zonas`, {}, 90000)
      .then((r) => (r.ok ? r.json() : null))
      .then((x: Respuesta | null) => { if (x) { this.datos = x; this.dibujar(); } })
      .catch((e) => { console.warn("Zonas estudiadas:", e); /* sin servidor: la capa queda vacía */ })
      .finally(() => { this.cargando = false; });
  }

  private color(z: ZonaEstudio) { return this.datos?.series[z.serie]?.color ?? "#94a3b8"; }

  private dibujar() {
    this.grupo.clearLayers();
    if (!this._map || !this.datos) return;
    const series = new Set(GRUPOS_ZONA.filter((g) => this.grupos.has(g.id)).flatMap((g) => g.series));
    this.visibles = this.datos.zonas.filter((z) => series.has(z.serie) && (!this.radio || (z.km != null && z.km <= this.radio)));
    // El ÁREA se pinta sin tomar los toques (una carta cubre todo y taparía el resto del mapa); cada área lleva un
    // marcador con libro en su centro y cada informe técnico un punto: tocarlos = todos los estudios de ese lugar.
    for (const z of this.visibles) {
      const col = this.color(z);
      const titulo = esc(`${z.codigo ?? ""} · ${z.titulo}`);
      if (z.punto) {
        L.circleMarker(z.punto, {
          renderer: this.render!, pane: "zonasEst", radius: 6, color: "#fff", weight: 1.5,
          fillColor: col, fillOpacity: z.descargado ? 0.95 : 0.45,
        }).bindTooltip(titulo, { direction: "top", offset: [0, -6] })
          .on("click", (e: L.LeafletMouseEvent) => { L.DomEvent.stopPropagation(e); this.abrir(e.latlng, z); })
          .addTo(this.grupo);
      } else if (z.geom) {
        L.geoJSON(z.geom as any, {
          interactive: false,
          style: { renderer: this.render!, pane: "zonasEst", color: col, weight: 2.2, opacity: 0.95, fillColor: col,
            fillOpacity: z.descargado ? 0.16 : 0.06, dashArray: z.descargado ? undefined : "5 4" } as any,
        }).addTo(this.grupo);
        const c = centro(z.geom);
        if (c) {
          L.marker(c, { pane: "zonasEstMk", icon: iconoLibro(col, z.descargado), title: `${z.codigo ?? ""} · ${z.titulo}` })
            .on("click", (e: L.LeafletMouseEvent) => { L.DomEvent.stopPropagation(e); this.abrir(e.latlng, z); })
            .addTo(this.grupo);
        }
      }
    }
  }

  /** todos los estudios del punto tocado (áreas que lo contienen + informes técnicos a pocos píxeles) */
  private abrir(ll: L.LatLng, tocado: ZonaEstudio) {
    const map = this._map;
    if (!map) return;
    const p0 = map.latLngToContainerPoint(ll);
    const otros = this.visibles.filter((z) => z !== tocado && (z.punto
      ? map.latLngToContainerPoint(L.latLng(z.punto[0], z.punto[1])).distanceTo(p0) <= 12
      : dentro(z.geom, ll.lat, ll.lng)));
    otros.sort((a, b) => (a.punto ? 0 : 1) - (b.punto ? 0 : 1) || (a.km2 ?? 0) - (b.km2 ?? 0));
    const aqui = [tocado, ...otros];
    const html = `<div class="pop-zonas"><div class="pz-cab"><b>${aqui.length === 1 ? "1 estudio" : `${aqui.length} estudios`} en este punto</b></div>`
      + aqui.slice(0, 12).map((z) => this.ficha(z)).join("")
      + (aqui.length > 12 ? `<small class="pz-nota">… y ${aqui.length - 12} más: acércate o filtra por tipo.</small>` : "")
      + `<small class="pz-nota">Lo que dice de las materias primas sale de una lectura automática por palabras clave (documentos a ≤ ${this.datos?.lectura.radio_km ?? 300} km de la planta): verifica la cita en el PDF.</small></div>`;
    L.popup({ maxWidth: 400, minWidth: 280, maxHeight: 420, className: "popup-zonas", autoPanPadding: [20, 60] })
      .setLatLng(ll).setContent(html).openOn(map);
  }

  private ficha(z: ZonaEstudio): string {
    const s = this.datos!.series[z.serie];
    const pdfLocal = !!this.datos?.biblioteca_en_vivo && !!z.archivo;
    const pdf = (pag?: number) => `${API_URL}/biblioteca/pdf/${encodeURIComponent(z.archivo!)}${pag ? `#page=${pag}` : ""}`;
    const estado = z.descargado
      ? `<span class="pz-ok">En tu biblioteca${z.paginas ? ` · ${mil(z.paginas)} págs` : ""}</span>${pdfLocal ? ` · <a href="${pdf()}" target="_blank" rel="noreferrer">abrir PDF</a>` : ""}`
      : `<span class="pz-falta">No descargado</span>${z.link ? ` · <a href="${esc(z.link)}" target="_blank" rel="noreferrer">${/tramite\.ingemmet/.test(z.link) ? "descargar (GEODOC)" : "ver en INGEMMET"}</a>` : ""}`;
    const area = z.punto ? `punto${z.lugar ? ` en ${esc(z.lugar)}` : ""}` : `${z.km2 != null ? `${mil(z.km2)} km²` : "área"}${z.lugar ? ` · ${esc(z.lugar)}` : ""}`;
    let interes = "";
    const it = z.interes;
    if (it) {
      const mats = Object.entries(it.materias).sort(([a], [b]) => (a === this.activa ? -1 : b === this.activa ? 1 : 0));
      interes = mats.length
        ? `<div class="pz-int">${mats.map(([m, x]) => {
            const us = x.unidades.filter((u) => u.nivel !== "baja").slice(0, 3)
              .map((u) => `${esc(u.unidad)} (${esc(u.nivel)}, p. ${u.pagina})`).join(", ");
            const c = x.citas[0];
            const q = c ? Object.entries(c.quimica).map(([k, v]) => `${k} ${String(v).replace(".", ",")} %`).join(" · ") : "";
            const ref = c ? (pdfLocal ? `<a href="${pdf(c.pagina)}" target="_blank" rel="noreferrer">p. ${c.pagina}</a>` : `p. ${c.pagina}`) : "";
            return `<div class="pz-mat"><b style="color:${COLOR_NIVEL[x.mejor] ?? "#64748b"}">${NOMBRE_MAT[m] ?? m}: ${esc(x.mejor)}</b>`
              + ` <small>${x.n} mención${x.n > 1 ? "es" : ""} (${x.alta} alta, ${x.media} media${x.mineralizacion ? `, ${x.mineralizacion} en mineralización metálica` : ""})</small>`
              + (us ? `<div class="pz-us">${us}</div>` : "")
              + (c ? `<details><summary>ver cita${c.unidad ? ` · ${esc(c.unidad)}` : ""}</summary><q>${esc(c.cita)}</q> <small>${ref}${c.ocr ? " · leído de imagen" : ""}${q ? ` · ${q}` : ""}${c.lugar ? ` · ${esc(c.lugar)}` : ""}</small></details>` : "")
              + `</div>`;
          }).join("")}</div>`
        : `<div class="pz-int"><small>Leído: no menciona sílice, caliza, dolomita ni feldespatos.</small></div>`;
    } else if (z.descargado) {
      interes = `<div class="pz-int"><small>${z.km != null && z.km > (this.datos?.lectura.radio_km ?? 300) ? "Fuera de los 300 km: todavía no se buscó en él por palabras clave." : "Aún sin la búsqueda por palabras clave (se hace al terminar de leer los documentos nuevos)."}</small></div>`;
    }
    const u = z.uso;
    const usa = u ? [u.cuadriculas_cita ? `citas en ${u.cuadriculas_cita} cuadrículas del ranking` : "",
      u.lugares ? `${u.lugares} lugar${u.lugares > 1 ? "es" : ""}` : "", u.figuras ? `${u.figuras} figura${u.figuras > 1 ? "s" : ""}` : "", u.columnas ? `${u.columnas} columna${u.columnas > 1 ? "s" : ""}` : "",
      u.quimica ? `${u.quimica} análisis químico${u.quimica > 1 ? "s" : ""}` : ""].filter(Boolean).join(" · ") : "";
    return `<div class="pz-doc" style="border-left-color:${s?.color ?? "#94a3b8"}">`
      + `<div class="pz-tit"><span class="pz-serie" style="background:${s?.color ?? "#94a3b8"}">${esc(z.codigo ?? "s/c")}</span>`
      + `${z.anio ? ` <small>${z.anio}</small>` : ""} <small>${esc(s?.nombre ?? z.serie)}</small></div>`
      + `<div class="pz-nom">${esc(z.titulo)}</div>`
      + `<small class="pz-dat">${z.tema ? `${esc(z.tema)} · ` : ""}${area}${z.km != null ? ` · ${z.km === 0 ? "incluye la planta" : `a ${mil(z.km)} km de la planta`}` : ""}</small>`
      + `<div class="pz-est">${estado}</div>${interes}`
      + (usa ? `<small class="pz-uso">Alimenta: ${usa}</small>` : "")
      + `</div>`;
  }
}
