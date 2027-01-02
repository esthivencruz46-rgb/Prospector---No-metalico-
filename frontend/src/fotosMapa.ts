// FOTOS EN EL MAPA, como la cámara de Google Maps (24/12/2026, pedido del usuario: «aparece una camarita, si le das
// clic aparece la imagen; aquí contamos con muchas imágenes y pertenecen a un cierto lugar»).
// GET /biblioteca/fotos_mapa: cada lugar donde un boletín, tesis o artículo de la biblioteca tiene una foto, figura o
// tabla ubicada (por el nombre del lugar o por coordenadas del texto). Un marcador con cámara por lugar; al tocarlo,
// la imagen con su leyenda original, documento, año y página (← → si el lugar tiene varias).
import L from "leaflet";
import { API_URL, pedirCrudo } from "./api";

export interface FotoLugar {
  imagen: string; titulo: string; tipo: string; codigo: string; anio: number | null; pagina: number;
  archivo?: string; materias: string[]; ocr?: boolean;
  /** sin lugar propio: va en el punto de la mención del estudio local a la que se une (02/01/2027) */
  estudio_local?: boolean;
}
export interface LugarFotos { lat: number; lon: number; nombre: string; celda: string | null; fotos: FotoLugar[] }

const esc = (s: string) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
const TIPO: Record<string, string> = { foto: "Foto", figura: "Figura", tabla: "Tabla", mapa: "Mapa", columna: "Columna", grafico: "Gráfico" };
export const MATERIA: Record<string, string> = {
  arena_silicea: "sílice", caliza: "caliza", dolomita: "dolomita", feldespato_k: "feldespato K", feldespato_na: "feldespato Na",
};
/** COLOR POR MATERIA PRIMA (24/12/2026, pedido del usuario): sin rojo/naranja-hierro ni los colores A/B/C;
 *  feldespato K = salmón (ortosa rosada). Mantener igual a la leyenda de Mapa.tsx (CAPAS «fotos_doc») y ayudaCapas. */
export const COLOR_MATERIA: Record<string, string> = {
  arena_silicea: "#0ea5e9", caliza: "#16a34a", dolomita: "#db2777", feldespato_k: "#f08a5d", feldespato_na: "#7c3aed",
};
export const ORDEN_MAT = ["arena_silicea", "caliza", "dolomita", "feldespato_k", "feldespato_na"];
const materiasDe = (l: LugarFotos) => ORDEN_MAT.filter((m) => l.fotos.some((f) => f.materias.includes(m)));
/** fondo del círculo: un color, o el círculo dividido en partes iguales si el lugar tiene fotos de varias materias */
function fondo(mats: string[]): string {
  if (!mats.length) return "#64748b";
  if (mats.length === 1) return COLOR_MATERIA[mats[0]];
  const paso = 360 / mats.length;
  return `conic-gradient(${mats.map((m, i) => `${COLOR_MATERIA[m]} ${i * paso}deg ${(i + 1) * paso}deg`).join(", ")})`;
}
const chip = (m: string) => `<span class="pf-mat" style="background:${COLOR_MATERIA[m] ?? "#64748b"}">${MATERIA[m] ?? m}</span>`;
const urlImg = (f: FotoLugar) => `${API_URL}/biblioteca/figura/${encodeURIComponent(f.imagen)}`;

const CAMARA = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="#fff" stroke-width="2.2" '
  + 'stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3z"/>'
  + '<circle cx="12" cy="13" r="3"/></svg>';

/** lugar ubicado por las coordenadas UTM que escribe el documento (nombre «E 453915 · N 9298948») */
const esUtm = (l: LugarFotos) => /^E \d+ · N \d+/.test(l.nombre);

function icono(l: LugarFotos, conNombre: boolean, mats: string[]): L.DivIcon {
  const n = l.fotos.length;
  return L.divIcon({
    className: "marca-foto",
    iconSize: [26, 26], iconAnchor: [13, 13],
    html: `<span class="cam-foto" style="background:${fondo(mats)}">${CAMARA}${n > 1 ? `<b>${n}</b>` : ""}</span>`
      + (conNombre && !esUtm(l) ? `<span class="nom-foto">${esc(l.nombre)}</span>` : ""),
  });
}

function htmlFoto(l: LugarFotos, i: number): string {
  const f = l.fotos[i];
  const n = l.fotos.length;
  const ref = `${esc(f.codigo)}${f.anio ? ` (${f.anio})` : ""}, p. ${f.pagina}`;
  const pdf = f.archivo ? `${API_URL}/biblioteca/pdf/${encodeURIComponent(f.archivo)}#page=${f.pagina}` : "";
  return `<div class="pop-foto">`
    + `<div class="pf-cab"><b>${esUtm(l) ? `Coordenadas del documento: ${esc(l.nombre)}` : esc(l.nombre)}</b>${l.celda ? ` <small>${esc(l.celda)}</small>` : ""}</div>`
    + `<a href="${urlImg(f)}" target="_blank" rel="noreferrer"><img src="${urlImg(f)}" alt="${esc(f.titulo)}"/></a>`
    + `<div class="pf-pie"><b>${TIPO[f.tipo] ?? "Figura"}</b> ${esc(f.titulo.length > 220 ? f.titulo.slice(0, 220) + "…" : f.titulo)}</div>`
    + `<div class="pf-ref">${pdf ? `<a href="${pdf}" target="_blank" rel="noreferrer">${ref}</a>` : ref}`
    + `${f.ocr ? " · leído de imagen" : ""}</div>`
    + `<div class="pf-mats">${f.materias.map(chip).join("")}</div>`
    + (n > 1 ? `<div class="pf-nav"><button type="button" data-paso="-1" aria-label="Anterior">‹</button>`
      + `<span>${i + 1} de ${n}</span><button type="button" data-paso="1" aria-label="Siguiente">›</button></div>` : "")
    + `<small class="pf-nota">${f.estudio_local ? "Ubicada en el lugar que el documento cita junto a la foto (estudio local)"
      : esUtm(l) ? "Ubicada con las coordenadas que escribe el documento" : "Ubicada por el nombre del lugar que cita el documento"}: confirmar en el PDF.</small></div>`;
}

/** marcador de un GRUPO de lugares cercanos (vista lejana): número de imágenes; tocar = acercarse */
function iconoGrupo(n: number, mats: string[]): L.DivIcon {
  const lado = n >= 100 ? 40 : n >= 20 ? 36 : 32;
  return L.divIcon({
    className: "marca-foto",
    iconSize: [lado, lado], iconAnchor: [lado / 2, lado / 2],
    html: `<span class="cam-foto grupo" style="width:${lado}px;height:${lado}px;background:${fondo(mats)}">`
      + `<i>${CAMARA}</i><em>${n}</em></span>`,
  });
}

/** px de pantalla dentro de los que se juntan lugares, y zoom desde el que cada lugar va suelto */
const CELDA_GRUPO = 56;
const ZOOM_SUELTOS = 11;

interface Elemento { pos: L.LatLng; crear: () => L.Marker; mk?: L.Marker }

/** Capa «Fotos de los documentos»: un marcador con cámara por lugar; toca = la imagen.
 *  RÁPIDA (25/12/2026): de lejos los lugares cercanos se JUNTAN en un círculo con el número de imágenes (tocar =
 *  acercarse) y solo se ponen en el mapa los marcadores que están a la vista (al mover el mapa se agregan/quitan sin
 *  volver a crearlos; el que tiene su ficha abierta no se quita). */
export class CapaFotos extends L.Layer {
  private grupo = L.layerGroup();
  private lugares: LugarFotos[] | null = null;
  private cargando = false;
  private materia = "";
  private elementos: Elemento[] = [];

  private activa = "arena_silicea";
  private filtro = new Set<string>();
  /** botones del panel de capas: solo las imágenes de estas materias primas (vacío = todas) */
  setFiltro(mats: string[] | undefined) {
    const n = new Set(mats ?? []);
    if (n.size === this.filtro.size && [...n].every((m) => this.filtro.has(m))) return;
    this.filtro = n;
    this.dibujar();
  }

  /** materia prima elegida en la app: sus cámaras van ENCIMA de las demás (se ven todas, cada una con su color) */
  setActiva(m: string | undefined) {
    const v = m || "arena_silicea";
    if (v === this.activa) return;
    this.activa = v;
    this.dibujar();
  }

  /** filtra por materia prima («» = todas) y vuelve a pedir */
  setMateria(m: string) {
    if (m === this.materia) return;
    this.materia = m;
    this.lugares = null;
    if (this._map) this.cargar();
  }

  onAdd(map: L.Map) {
    this.grupo.addTo(map);
    map.on("zoomend", this.dibujar, this);
    map.on("moveend", this.visibles, this);
    if (this.lugares) this.dibujar(); else this.cargar();
    return this;
  }

  onRemove(map: L.Map) {
    map.off("zoomend", this.dibujar, this);
    map.off("moveend", this.visibles, this);
    this.grupo.clearLayers();
    this.grupo.remove();
    this.elementos = [];
    return this;
  }

  private cargar() {
    if (this.cargando) return;
    this.cargando = true;
    const m = this.materia;
    pedirCrudo(`${API_URL}/biblioteca/fotos_mapa?materia=${encodeURIComponent(m)}`, {}, 60000)
      .then((r) => (r.ok ? r.json() : null))
      .then((x: { lugares: LugarFotos[] } | null) => {
        if (x && m === this.materia) { this.lugares = x.lugares; this.dibujar(); }
      })
      .catch(() => { /* sin servidor: la capa queda vacía */ })
      .finally(() => { this.cargando = false; if (m !== this.materia && this._map) this.cargar(); });
  }

  /** marcador de un lugar (con su ficha de imágenes) */
  private marcador(l: LugarFotos, conNombre: boolean): L.Marker {
    let i = 0;
    const mats = materiasDe(l).filter((m) => !this.filtro.size || this.filtro.has(m));
    const mk = L.marker([l.lat, l.lon], { icon: icono(l, conNombre, mats), pane: "fotosDoc",
      zIndexOffset: materiasDe(l).includes(this.activa) ? 1000 : 0, title: `${l.nombre} · ${l.fotos.length} imagen${l.fotos.length > 1 ? "es" : ""}` });
    mk.bindPopup(() => htmlFoto(l, i), { maxWidth: 360, minWidth: 260, className: "popup-foto", autoPanPadding: [20, 60] });
    mk.on("popupopen", (e: L.PopupEvent) => {
      const raiz = e.popup.getElement();
      if (!raiz) return;
      raiz.onclick = (ev) => {
        const b = (ev.target as HTMLElement).closest("button[data-paso]") as HTMLButtonElement | null;
        if (!b) return;
        ev.stopPropagation();
        i = (i + Number(b.dataset.paso) + l.fotos.length) % l.fotos.length;
        e.popup.setContent(htmlFoto(l, i));
      };
    });
    return mk;
  }

  /** arma los elementos (lugares sueltos o grupos) para el zoom actual; se ponen en el mapa solo los visibles */
  private dibujar() {
    this.grupo.clearLayers();
    this.elementos = [];
    const map = this._map;
    if (!map || !this.lugares) return;
    const z = map.getZoom();
    const conNombre = z >= ZOOM_SUELTOS;
    // con filtro: cada lugar solo con las imágenes de las materias elegidas (y su color)
    const lugares = this.lugares
      .map((l0) => (this.filtro.size ? { ...l0, fotos: l0.fotos.filter((f) => f.materias.some((m) => this.filtro.has(m))) } : l0))
      .filter((l) => l.fotos.length);
    if (z >= ZOOM_SUELTOS) {
      for (const l of lugares) this.elementos.push({ pos: L.latLng(l.lat, l.lon), crear: () => this.marcador(l, conNombre) });
    } else {
      // juntar por casillas de CELDA_GRUPO px en el plano del zoom actual (no depende de la vista: no salta al mover)
      const casillas = new Map<string, LugarFotos[]>();
      for (const l of lugares) {
        const pt = map.project([l.lat, l.lon], z);
        const k = `${Math.floor(pt.x / CELDA_GRUPO)}|${Math.floor(pt.y / CELDA_GRUPO)}`;
        const g = casillas.get(k);
        if (g) g.push(l); else casillas.set(k, [l]);
      }
      for (const g of casillas.values()) {
        if (g.length === 1) {
          const l = g[0];
          this.elementos.push({ pos: L.latLng(l.lat, l.lon), crear: () => this.marcador(l, false) });
          continue;
        }
        const lat = g.reduce((t, l) => t + l.lat, 0) / g.length, lon = g.reduce((t, l) => t + l.lon, 0) / g.length;
        const n = g.reduce((t, l) => t + l.fotos.length, 0);
        const mats = ORDEN_MAT.filter((m) => g.some((l) => materiasDe(l).includes(m)) && (!this.filtro.size || this.filtro.has(m)));
        const limites = L.latLngBounds(g.map((l) => [l.lat, l.lon] as [number, number]));
        this.elementos.push({
          pos: L.latLng(lat, lon),
          crear: () => {
            const mk = L.marker([lat, lon], { icon: iconoGrupo(n, mats), pane: "fotosDoc",
              zIndexOffset: mats.includes(this.activa) ? 1000 : 0,
              title: `${g.length} lugares · ${n} imágenes · toca para acercarte` });
            mk.on("click", () => {
              const m = this._map;
              if (!m) return;
              const zMax = Math.min(m.getMaxZoom(), Math.max(z + 2, ZOOM_SUELTOS));
              if (limites.getNorthEast().equals(limites.getSouthWest())) m.setView(limites.getCenter(), zMax);
              else m.fitBounds(limites.pad(0.3), { maxZoom: zMax });
            });
            return mk;
          },
        });
      }
    }
    this.visibles();
  }

  /** pone en el mapa solo lo que cae en la vista (+ un margen) y quita lo que salió */
  private visibles() {
    const map = this._map;
    if (!map) return;
    const vista = map.getBounds().pad(0.25);
    for (const e of this.elementos) {
      const dentro = vista.contains(e.pos);
      if (dentro && !e.mk) e.mk = e.crear();
      if (!e.mk) continue;
      const puesto = this.grupo.hasLayer(e.mk);
      if (dentro && !puesto) this.grupo.addLayer(e.mk);
      else if (!dentro && puesto && !e.mk.isPopupOpen()) this.grupo.removeLayer(e.mk);
    }
  }
}
