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
    + `<small class="pf-nota">${esUtm(l) ? "Ubicada con las coordenadas que escribe el documento" : "Ubicada por el nombre del lugar que cita el documento"}: confirmar en el PDF.</small></div>`;
}

/** Capa «Fotos de los documentos»: un marcador con cámara por lugar; toca = la imagen. */
export class CapaFotos extends L.Layer {
  private grupo = L.layerGroup();
  private lugares: LugarFotos[] | null = null;
  private cargando = false;
  private materia = "";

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
    if (this.lugares) this.dibujar(); else this.cargar();
    return this;
  }

  onRemove(map: L.Map) {
    map.off("zoomend", this.dibujar, this);
    this.grupo.remove();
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

  private dibujar() {
    this.grupo.clearLayers();
    if (!this._map || !this.lugares) return;
    const conNombre = this._map.getZoom() >= 11;
    for (const l0 of this.lugares) {
      // con filtro: el lugar solo con las imágenes de las materias elegidas (y su color)
      const l = this.filtro.size ? { ...l0, fotos: l0.fotos.filter((f) => f.materias.some((m) => this.filtro.has(m))) } : l0;
      if (!l.fotos.length) continue;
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
      mk.addTo(this.grupo);
    }
  }
}
