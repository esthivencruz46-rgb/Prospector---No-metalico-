// AUREOLAS DE CONTACTO (31/12/2026, pedido del usuario: la dolomía puede formarse por metasomatismo «siempre y cuando la
// roca volcánica o ígnea haya sido DESPUÉS de la carbonatada»): carbonato a ≤ 1 km de una roca ígnea MÁS JOVEN
// (backend contacto.py, precalculado para todo el Perú con la edad de cada polígono de la carta 1:50 000).
// Verde = intrusivo más joven con certeza · ámbar = posiblemente más joven (las edades se superponen) · violeta tenue =
// solo un volcánico más joven (las lavas que cubren a una caliza la alteran poco). Con el mapa lejos (zoom < 9), un
// cuadrado por cuadrícula 1:25 000 con su categoría (tocar = acercarse); cerca, los polígonos con su ficha al tocar.
import L from "leaflet";
import { API_URL, pedirCrudo } from "./api";
import { celda25 } from "./geo";
import { decodificar } from "./geologiaLocal";

type Clase = "seg" | "pos" | "vol";
interface Ignea { unidad: string; nombre?: string; codigo: string; tipo: string; tipo_txt?: string; roca?: string; edad: [number, number] | null; m: number }
interface Zona {
  id: number; clase: Clase; ha: number; g: string[][]; igneas: Ignea[];
  carbonato: { unidad: string; codigo: string; edad: [number, number] | null; escala: string };
}

export const COLOR_AUREOLA: Record<Clase, string> = { seg: "#16a34a", pos: "#f59e0b", vol: "#a78bfa" };
const NOMBRE: Record<Clase, string> = {
  seg: "Intrusivo más joven que el carbonato", pos: "Intrusivo posiblemente más joven (las edades se superponen)",
  vol: "Solo un volcánico más joven" };
const CAT_CLASE: Record<string, Clase> = { A: "seg", B: "pos", C: "vol" };
const ZOOM_POLIGONOS = 9;
const TESELA = 0.5;
const AVISO: Record<string, string> = {
  dolomita: "La dolomita de contacto o hidrotermal suele ser ferrosa: verificar el Fe₂O₃ con química.",
  caliza: "Junto a un intrusivo la caliza puede estar marmolizada o convertida en skarn (silicatos, hierro): verificar la pureza.",
};

const esc = (s: unknown) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
const mil = (n: number) => n.toLocaleString("es-PE", { maximumFractionDigits: 0 });
const edad = (e: [number | null, number | null] | null) => {
  if (!e || e[0] == null || e[1] == null) return "sin edad";
  const f = (x: number) => (x >= 10 ? x.toFixed(0) : x.toLocaleString("es-PE", { maximumFractionDigits: 1 }));
  return Math.abs(e[1] - e[0]) > 0.05 ? `${f(e[0])}–${f(e[1])} Ma` : `${f(e[0])} Ma`;
};
const dist = (m: number) => (m <= 100 ? "en contacto" : m < 1000 ? `a ${Math.round(m / 10) * 10} m`
  : `a ${(m / 1000).toLocaleString("es-PE", { maximumFractionDigits: 1 })} km`);

export class CapaAureolas extends L.Layer {
  private grupoZonas = L.layerGroup();
  private grupoCeldas = L.layerGroup();
  private render?: L.Renderer;
  private zonas = new Map<number, L.Layer>();
  private teselas = new Set<string>();
  private celdas: [string, string, number, number][] | null = null;
  private pidiendoCeldas = false;
  private materia = "";

  setActiva(m: string | undefined) { this.materia = m ?? ""; }

  onAdd(map: L.Map) {
    this.render = this.render ?? L.canvas({ pane: "aureolas", padding: 0.3 });
    this.grupoZonas.addTo(map);
    this.grupoCeldas.addTo(map);
    map.on("moveend", this.actualizar, this);
    this.actualizar();
    return this;
  }

  onRemove(map: L.Map) {
    map.off("moveend", this.actualizar, this);
    this.grupoZonas.remove();
    this.grupoCeldas.remove();
    map.closePopup();
    return this;
  }

  private actualizar() {
    const m = this._map;
    if (!m) return;
    if (m.getZoom() < ZOOM_POLIGONOS) {
      m.removeLayer(this.grupoZonas);
      if (!m.hasLayer(this.grupoCeldas)) this.grupoCeldas.addTo(m);
      this.dibujarCeldas();
      return;
    }
    m.removeLayer(this.grupoCeldas);
    if (!m.hasLayer(this.grupoZonas)) this.grupoZonas.addTo(m);
    const b = m.getBounds().pad(0.2);
    for (let x = Math.floor(b.getWest() / TESELA) * TESELA; x < b.getEast(); x += TESELA) {
      for (let y = Math.floor(b.getSouth() / TESELA) * TESELA; y < b.getNorth(); y += TESELA) {
        const k = `${x.toFixed(1)}|${y.toFixed(1)}`;
        if (this.teselas.has(k)) continue;
        this.teselas.add(k);
        void this.cargar(y, x, y + TESELA, x + TESELA).catch(() => this.teselas.delete(k));
      }
    }
  }

  private async cargar(sur: number, oeste: number, norte: number, este: number) {
    if (sur < -19 || norte > 0.5 || oeste < -82 || este > -68) return;
    const r = await pedirCrudo(`${API_URL}/contacto/zonas?sur=${sur}&oeste=${oeste}&norte=${norte}&este=${este}`);
    if (!r.ok) throw new Error(String(r.status));
    const d: { zonas: Zona[] } = await r.json();
    for (const z of d.zonas) {
      if (this.zonas.has(z.id)) continue;
      const col = COLOR_AUREOLA[z.clase];
      const capa = L.polygon(z.g.map((anillos) => anillos.map(decodificar)), {
        renderer: this.render, pane: "aureolas", color: col, weight: z.clase === "vol" ? 1 : 1.6,
        opacity: z.clase === "vol" ? 0.6 : 0.95, fillColor: col, fillOpacity: z.clase === "vol" ? 0.12 : 0.3,
        dashArray: z.clase === "pos" ? "5 3" : undefined,
      }).on("click", (e: L.LeafletMouseEvent) => { L.DomEvent.stopPropagation(e); this.abrir(e.latlng, z); });
      this.zonas.set(z.id, capa);
      this.grupoZonas.addLayer(capa);
    }
  }

  private dibujarCeldas() {
    if (this.celdas) {
      if (this.grupoCeldas.getLayers().length) return;
      for (const [cod, cat, ha, carb] of this.celdas) {
        const clase = CAT_CLASE[cat];
        const c = celda25(cod);
        if (!clase || !c) continue;
        const col = COLOR_AUREOLA[clase];
        L.rectangle([[c.sur, c.oeste], [c.norte, c.este]], {
          renderer: this.render, pane: "aureolas", color: col, weight: 1, opacity: 0.8, fillColor: col,
          fillOpacity: clase === "vol" ? 0.15 : 0.35,
        }).bindTooltip(`${cod} · ${NOMBRE[clase].toLowerCase()} · ${mil(ha)} ha de ${mil(carb)} ha de carbonato a ≤ 1 km`, { sticky: true })
          .on("click", (e: L.LeafletMouseEvent) => {
            L.DomEvent.stopPropagation(e);
            this._map?.fitBounds([[c.sur, c.oeste], [c.norte, c.este]], { maxZoom: 12 });
          })
          .addTo(this.grupoCeldas);
      }
      return;
    }
    if (this.pidiendoCeldas) return;
    this.pidiendoCeldas = true;
    pedirCrudo(`${API_URL}/contacto/celdas`).then((r) => (r.ok ? r.json() : null))
      .then((d: { celdas: [string, string, number, number][] } | null) => { if (d) { this.celdas = d.celdas; this.actualizar(); } })
      .catch(() => { /* sin datos: no se dibuja */ }).finally(() => { this.pidiendoCeldas = false; });
  }

  private abrir(ll: L.LatLng, z: Zona) {
    const c = z.carbonato;
    const igs = z.igneas.map((i) => `<li>${esc(i.nombre ?? i.unidad)}${i.codigo ? ` [${esc(i.codigo)}]` : ""} — ${esc(i.tipo_txt ?? i.tipo)}, `
      + `${edad(i.edad)}, ${dist(i.m)}</li>`).join("");
    const html = `<div class="popup-aureola">
      <b style="color:${COLOR_AUREOLA[z.clase]}">Aureola de contacto</b> · ${esc(NOMBRE[z.clase])}
      <div><span class="eti">Carbonato</span> ${esc(c.unidad)}${c.codigo ? ` [${esc(c.codigo)}]` : ""} · ${edad(c.edad)}${c.escala === "100K" ? " · carta 1:100 000" : ""}</div>
      <div><span class="eti">Ígnea a ≤ 1 km</span><ul>${igs}</ul></div>
      <div>${mil(z.ha)} ha de este carbonato a ≤ 1 km de la ígnea</div>
      ${AVISO[this.materia] ? `<div class="aviso-contacto">${AVISO[this.materia]}</div>` : ""}
      <small>Edades de la carta 1:50 000 de INGEMMET. Solo cuentan las ígneas más jóvenes que el carbonato. Indicio para
        buscar en campo, no prueba de dolomitización ni de mármol.</small></div>`;
    L.popup({ maxWidth: 360, minWidth: 260, className: "popup-zonas", autoPanPadding: [20, 60] }).setLatLng(ll).setContent(html).openOn(this._map!);
  }
}
