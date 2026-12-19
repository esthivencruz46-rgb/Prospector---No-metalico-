// CONCESIÓN ELEGIDA (03/12/2026, pedido del usuario): UNA concesión minera del catastro de INGEMMET (titulada, en
// trámite, extinguida… metálica o no metálica), buscada por código o nombre en la caja de arriba. Su polígono se
// dibuja (solo el borde, cian) en el mapa y, si el usuario marca la casilla al generar, en las láminas y el informe PDF.
// Nada más cambia. Siempre en vivo: al abrir la app se vuelve a consultar si tiene más de 24 h.
import { Download, Layers, MapPin, Pickaxe, RefreshCw, Trash2, X } from "lucide-react";
import type { ConcesionElegida, GeologiaConcesion } from "./api";

export const CLAVE_CONCESION = "prospector-rmi:concesion";

export function concesionGuardada(): ConcesionElegida | null {
  try { return JSON.parse(localStorage.getItem(CLAVE_CONCESION) || "null"); } catch { return null; }
}

/** ¿La concesión toca la cuadrícula? (solo entonces se ofrece en sus láminas) */
export const tocaCelda = (c: ConcesionElegida | null, codigo: string) => !!c && c.celdas.some((x) => x.codigo === codigo);

const COLOR_ESTADO: Record<string, string> = { titulado: "#60a5fa", "en trámite (petitorio)": "#a78bfa", extinguido: "#94a3b8" };
const num = (x: number | null | undefined) => (x == null ? "—" : x.toLocaleString("es-PE", { maximumFractionDigits: 1 }));

/** un color distinto por unidad geológica dentro de la concesión (mismo en el panel y en el mapa) */
export const COLORES_GEO = ["#f59e0b", "#22c55e", "#3b82f6", "#ef4444", "#a855f7", "#14b8a6", "#eab308", "#ec4899",
  "#84cc16", "#6366f1", "#f97316", "#06b6d4", "#d946ef", "#10b981", "#facc15", "#8b5cf6"];
export const colorUnidad = (i: number) => COLORES_GEO[i % COLORES_GEO.length];
const ha2 = (x: number) => x.toLocaleString("es-PE", { maximumFractionDigits: 2 });
const km2 = (x: number) => x.toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 3 });

/** CSV (; y BOM, se abre bien en Excel) con la geología de la concesión */
export function csvGeologia(d: GeologiaConcesion): string {
  const q = (t: unknown) => `"${String(t ?? "").replace(/"/g, '""')}"`;
  const n = (x: number) => String(x).replace(".", ",");
  const filas = [["Concesión", "Código", "Escala", "Símbolo", "Unidad", "Litología", "Clase", "ha", "km2", "% de la concesión"].map(q).join(";")];
  for (const u of d.unidades) filas.push([d.nombre, d.codigo, u.escala === "50K" ? "1:50 000" : "1:100 000", u.simbolo, u.unidad, u.litologia, u.clase ?? "", n(u.ha), n(u.km2), n(u.pct)].map((x, i) => (i >= 7 ? x : q(x))).join(";"));
  if (d.sin_carta_ha) filas.push([d.nombre, d.codigo, "", "", "Sin unidad en la carta", "", "", n(d.sin_carta_ha), n(d.sin_carta_ha / 100), n(d.sin_carta_pct)].map((x, i) => (i >= 7 ? x : q(x))).join(";"));
  filas.push([d.nombre, d.codigo, "", "", "TOTAL", "", "", n(d.ha_total), n(d.km2_total), "100"].map((x, i) => (i >= 7 ? x : q(x))).join(";"));
  return "\ufeff" + filas.join("\r\n");
}

export default function PanelConcesion(p: {
  concesion: ConcesionElegida | null;
  actualizando: boolean;
  onQuitar: () => void;
  onActualizar: () => void;
  onEncuadrar: () => void;
  onIrCelda: (codigo: string) => void;
  onCerrar: () => void;
  /** geología de la concesión (18/12/2026, pedido del usuario: «% de cada geología y cuánto abarca en km² o ha») */
  geo: { estado: "cargando" | "ok" | "error"; datos?: GeologiaConcesion; error?: string } | null;
  materiaNombre: string;
  onGeologia: () => void;
  onCsvGeologia: (d: GeologiaConcesion) => void;
}) {
  const c = p.concesion;
  const d = p.geo?.estado === "ok" ? p.geo.datos : undefined;
  return (
    <div className="panel-ranking panel-conc">
      <div className="cab-pet"><b><Pickaxe size={17} /> Concesión</b><button onClick={p.onCerrar} aria-label="Cerrar"><X size={16} /></button></div>
      {!c ? (
        <p className="explica">
          Escribe en la caja de búsqueda el <b>código</b> (p. ej. 010126607) o el <b>nombre</b> de una concesión. Su borde se verá en el mapa
          y, si lo pides al generar, en las láminas y el informe PDF.
        </p>
      ) : (
        <div className="item-conc">
          <div className="fila-exp"><b>{c.nombre}</b><span className="mono">{c.codigo}</span></div>
          <div className="chips-conc">
            <span style={{ borderColor: COLOR_ESTADO[c.estado] ?? "#d946ef", color: COLOR_ESTADO[c.estado] ?? "#f0abfc" }}>{c.estado}</span>
            <span>{c.sustancia || "—"}</span>
            <span className="mono">{num(c.ha_poligono)} ha</span>
            {c.fecha_petitorio && <span>petitorio {c.fecha_petitorio}</span>}
          </div>
          <small>{c.titular || "—"}{c.ubicacion ? ` · ${c.ubicacion}` : ""}</small>
          <small>
            Cuadrícula{c.celdas.length > 1 ? "s" : ""}:{" "}
            {c.celdas.map((x, i) => (
              <span key={x.codigo}>{i > 0 && " · "}<a href="#" onClick={(e) => { e.preventDefault(); p.onIrCelda(x.codigo); }}>{x.codigo}</a> ({x.pct} %)</span>
            ))}
          </small>
          <small className="tenue">{c.fuente} · consultado {c.consultado}{c.actualizado_ingemmet ? ` · INGEMMET actualizó ${c.actualizado_ingemmet}` : ""}</small>
          <div className="fila-exp">
            <button onClick={p.onEncuadrar}><MapPin size={14} /> Ver en el mapa</button>
            <button onClick={p.onActualizar} disabled={p.actualizando}><RefreshCw size={14} className={p.actualizando ? "gira" : ""} /> {p.actualizando ? "Consultando…" : "Actualizar"}</button>
            <button onClick={p.onQuitar}><Trash2 size={14} /> Quitar</button>
          </div>

          <div className="geo-conc">
            <div className="fila-exp"><b><Layers size={14} /> Geología de la concesión</b>
              {d && <button onClick={() => p.onCsvGeologia(d)} title="Tabla para Excel"><Download size={14} /> Excel</button>}</div>
            {!p.geo ? <button className="primario" onClick={p.onGeologia}>Calcular % y área de cada unidad</button>
              : p.geo.estado === "cargando" ? <small className="nota">Cruzando el polígono con la carta geológica de INGEMMET…</small>
              : p.geo.estado === "error" ? <small className="nota alerta">{p.geo.error} <button className="enlace" onClick={p.onGeologia}>Reintentar</button></small>
              : d && (
                <>
                  <div className="total-geo">
                    <span><b className="mono">{ha2(d.ha_total)}</b> ha</span>
                    <span><b className="mono">{km2(d.km2_total)}</b> km²</span>
                    <small className="tenue">{d.unidades.length} unidad{d.unidades.length === 1 ? "" : "es"} · carta {d.escalas.map((e) => (e === "50K" ? "1:50 000" : "1:100 000")).join(" y ") || "—"}</small>
                  </div>
                  <div className="barra-geo">
                    {d.unidades.map((u, i) => <span key={i} style={{ width: `${u.pct}%`, background: colorUnidad(i) }} title={`${u.unidad}: ${u.pct} %`} />)}
                    {d.sin_carta_pct > 0 && <span style={{ width: `${d.sin_carta_pct}%`, background: "#475569" }} title="Sin unidad en la carta" />}
                  </div>
                  <table className="tabla-geo">
                    <thead><tr><th /><th>Unidad</th><th>ha</th><th>km²</th><th>%</th></tr></thead>
                    <tbody>
                      {d.unidades.map((u, i) => (
                        <tr key={i}>
                          <td><span className="cuadro-geo" style={{ background: colorUnidad(i) }} /></td>
                          <td>
                            <b>{u.simbolo ? `${u.simbolo} · ` : ""}{u.unidad}</b>
                            {u.clase && <span className={`clase-geo c-${u.clase}`} title={`Clase ${u.clase} para ${p.materiaNombre}`}>{u.clase}</span>}
                            {u.litologia && <small>{u.litologia}</small>}
                            {u.escala === "100K" && <small className="tenue">carta 1:100 000 (sin hoja 1:50 000 aquí)</small>}
                          </td>
                          <td className="mono">{ha2(u.ha)}</td>
                          <td className="mono">{km2(u.km2)}</td>
                          <td className="mono"><b>{u.pct.toLocaleString("es-PE", { maximumFractionDigits: 1 })}</b></td>
                        </tr>
                      ))}
                      {d.sin_carta_ha > 0 && (
                        <tr><td><span className="cuadro-geo" style={{ background: "#475569" }} /></td><td>Sin unidad en la carta<small>huecos o bordes de la carta</small></td>
                          <td className="mono">{ha2(d.sin_carta_ha)}</td><td className="mono">{km2(d.sin_carta_ha / 100)}</td><td className="mono">{d.sin_carta_pct}</td></tr>
                      )}
                    </tbody>
                    <tfoot><tr><td /><td>Total</td><td className="mono">{ha2(d.ha_total)}</td><td className="mono">{km2(d.km2_total)}</td><td className="mono">100</td></tr></tfoot>
                  </table>
                  {d.ha_titulo != null && Math.abs(d.ha_titulo - d.ha_total) / Math.max(1, d.ha_titulo) > 0.02 && (
                    <small className="nota">El título dice {ha2(d.ha_titulo)} ha; el polígono del catastro mide {ha2(d.ha_total)} ha.</small>
                  )}
                  <small className="tenue">Clase A/B/C = para {p.materiaNombre.toLowerCase()}. {d.nota} Fuente: {d.fuentes.join(" · ")}.</small>
                </>
              )}
          </div>
        </div>
      )}
    </div>
  );
}
