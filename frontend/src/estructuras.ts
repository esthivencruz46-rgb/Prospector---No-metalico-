// Rumbo y buzamiento de los estratos + fallas y pliegues (18/12/2026, pedido del usuario: «en el mapa geológico no
// están las fallas, rumbo y buzamiento; prioriza el rumbo y buzamiento de los estratos»).
// - Fallas y pliegues: GEOCATMIN SERV_GEOLOGIA_50K_INTEGRADA capas 2 y 3 (líneas: se dibujan tal cual).
// - Rumbo y buzamiento: capa 0 «Punto de observación» vía backend (GET /estructuras), porque INGEMMET dibuja el
//   símbolo SIN girarlo. Aquí cada símbolo se gira con su rumbo (regla de la mano derecha: el buzamiento va a
//   rumbo + 90°) y lleva el valor del buzamiento.
import L from "leaflet";
import { dynamicMapLayer } from "esri-leaflet";
import { api, type PuntoEstructural } from "./api";

const GEOCATMIN = "https://geocatmin.ingemmet.gob.pe/arcgis/rest/services";
export const ZOOM_ESTRUCTURAS = 11;

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));

/** SVG del símbolo con el norte arriba: rumbo vertical (N–S) y el buzamiento hacia el ESTE (= rumbo + 90°). */
function svgSimbolo(t: PuntoEstructural["tipo"]): string {
  const col = t === "falla" ? "#dc2626" : t === "diaclasa" ? "#2563eb" : t === "foliacion" ? "#7c3aed" : "#111";
  const halo = (d: string, extra = "") =>
    `<path d="${d}" stroke="#fff" stroke-width="5" fill="none" stroke-linecap="round" ${extra}/>` +
    `<path d="${d}" stroke="${col}" stroke-width="2.6" fill="none" stroke-linecap="round" ${extra}/>`;
  if (t === "horizontal")   // estrato horizontal: círculo con cruz
    return `<circle cx="16" cy="16" r="6" stroke="#fff" stroke-width="5" fill="none"/><circle cx="16" cy="16" r="6" stroke="${col}" stroke-width="2" fill="none"/>` + halo("M16 8 V24 M8 16 H24");
  const rumbo = "M16 4 V28";
  if (t === "vertical") return halo(rumbo) + halo("M11 16 H21");
  if (t === "invertido") return halo(rumbo) + halo("M16 16 H22 Q25 16 24 20");
  if (t === "foliacion")
    return halo(rumbo) + `<path d="M16 12 L23 16 L16 20 Z" fill="${col}" stroke="#fff" stroke-width="1.2"/>`;
  if (t === "foto") return halo(rumbo, 'stroke-dasharray="4 3"') + halo("M16 16 H23");
  return halo(rumbo) + halo("M16 16 H23");
}

function icono(p: PuntoEstructural): L.DivIcon {
  const giro = p.tipo === "horizontal" ? 0 : p.rumbo;
  const buz = p.buz != null && p.tipo !== "horizontal" && p.tipo !== "vertical" ? `${p.buz}` : "";
  // el número va del lado hacia donde buza (rumbo + 90°), sin girar
  const ang = ((p.rumbo + 90) * Math.PI) / 180;
  const dx = Math.round(Math.sin(ang) * 21), dy = Math.round(-Math.cos(ang) * 21);
  return L.divIcon({
    className: "simbolo-estructural",
    iconSize: [42, 42], iconAnchor: [21, 21],
    html: `<svg width="42" height="42" viewBox="0 0 32 32" style="transform:rotate(${giro}deg)">${svgSimbolo(p.tipo)}</svg>`
      + (buz ? `<span class="buz" style="left:${21 + dx}px;top:${21 + dy}px">${buz}</span>` : ""),
  });
}

/** Capa «Estructuras»: fallas y pliegues (GEOCATMIN) + rumbo y buzamiento girados (zoom ≥ 11). */
export class CapaEstructuras extends L.Layer {
  private lineas: L.Layer;
  private puntos = L.layerGroup();
  private temporizador = 0;
  private pedido = 0;
  private cache = new Map<string, PuntoEstructural[]>();
  onEstado?: (texto: string) => void;

  constructor() {
    super();
    this.lineas = dynamicMapLayer({
      url: `${GEOCATMIN}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer`, layers: [2, 3], opacity: 0.9, pane: "estructuras",
      f: "image", useCors: false, attribution: "GEOCATMIN · INGEMMET",
    } as any) as unknown as L.Layer;
  }

  onAdd(m: L.Map): this {
    if (!m.getPane("estructuras")) m.createPane("estructuras").style.zIndex = "353";
    if (!m.getPane("estructurasPts")) m.createPane("estructurasPts").style.zIndex = "402";
    this.lineas.addTo(m);
    this.puntos.addTo(m);
    m.on("moveend", this.programar, this);
    this.programar();
    return this;
  }

  onRemove(m: L.Map): this {
    m.off("moveend", this.programar, this);
    m.removeLayer(this.lineas);
    m.removeLayer(this.puntos);
    this.puntos.clearLayers();
    window.clearTimeout(this.temporizador);
    this.onEstado?.("");
    return this;
  }

  private programar() {
    window.clearTimeout(this.temporizador);
    this.temporizador = window.setTimeout(() => void this.cargar(), 350);
  }

  private async cargar() {
    const m = (this as any)._map as L.Map | undefined;
    if (!m) return;
    if (m.getZoom() < ZOOM_ESTRUCTURAS) {
      this.puntos.clearLayers();
      this.onEstado?.("Acércate (zoom 11) para ver el rumbo y buzamiento");
      return;
    }
    // recuadro redondeado a 0,05° para reutilizar lo ya pedido al moverse un poco
    const b = m.getBounds();
    const r = (v: number, f: (x: number) => number) => f(v * 20) / 20;
    const s = r(b.getSouth(), Math.floor), o = r(b.getWest(), Math.floor), n = r(b.getNorth(), Math.ceil), e = r(b.getEast(), Math.ceil);
    const clave = `${s},${o},${n},${e}`;
    const id = ++this.pedido;
    let pts = this.cache.get(clave);
    if (!pts) {
      this.onEstado?.("Cargando rumbo y buzamiento…");
      try {
        pts = (await api.estructuras(s, o, n, e)).puntos;
        if (this.cache.size > 60) this.cache.clear();
        this.cache.set(clave, pts);
      } catch (err) {
        if (id === this.pedido) this.onEstado?.(`Rumbo y buzamiento: ${(err as Error).message}`);
        return;
      }
    }
    if (id !== this.pedido || !(this as any)._map) return;
    this.puntos.clearLayers();
    for (const p of pts) {
      const t = `<b>${esc(p.nombre)}</b><br/>Rumbo <b>N${p.rumbo}°</b>`
        + (p.buz != null ? ` · Buzamiento <b>${p.buz}°</b>${p.dir ? ` al ${esc(p.dir)}` : ""}` : "")
        + (p.unidad ? `<br/>${esc(p.unidad)}` : "")
        + `<br/><small>Carta geológica 1:50 000 · INGEMMET (rumbo por la regla de la mano derecha)</small>`;
      L.marker([p.lat, p.lon], { icon: icono(p), pane: "estructurasPts", keyboard: false }).bindPopup(t).addTo(this.puntos);
    }
    this.onEstado?.(pts.length ? "" : "Sin datos de rumbo y buzamiento en esta vista");
  }
}
