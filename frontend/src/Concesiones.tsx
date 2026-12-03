// CONCESIÓN ELEGIDA (03/12/2026, pedido del usuario): UNA concesión minera del catastro de INGEMMET (titulada, en
// trámite, extinguida… metálica o no metálica), buscada por código o nombre en la caja de arriba. Su polígono se
// dibuja (solo el borde, cian) en el mapa y, si el usuario marca la casilla al generar, en las láminas y el informe PDF.
// Nada más cambia. Siempre en vivo: al abrir la app se vuelve a consultar si tiene más de 24 h.
import { MapPin, Pickaxe, RefreshCw, Trash2, X } from "lucide-react";
import type { ConcesionElegida } from "./api";

export const CLAVE_CONCESION = "prospector-rmi:concesion";

export function concesionGuardada(): ConcesionElegida | null {
  try { return JSON.parse(localStorage.getItem(CLAVE_CONCESION) || "null"); } catch { return null; }
}

/** ¿La concesión toca la cuadrícula? (solo entonces se ofrece en sus láminas) */
export const tocaCelda = (c: ConcesionElegida | null, codigo: string) => !!c && c.celdas.some((x) => x.codigo === codigo);

const COLOR_ESTADO: Record<string, string> = { titulado: "#60a5fa", "en trámite (petitorio)": "#a78bfa", extinguido: "#94a3b8" };
const num = (x: number | null | undefined) => (x == null ? "—" : x.toLocaleString("es-PE", { maximumFractionDigits: 1 }));

export default function PanelConcesion(p: {
  concesion: ConcesionElegida | null;
  actualizando: boolean;
  onQuitar: () => void;
  onActualizar: () => void;
  onEncuadrar: () => void;
  onIrCelda: (codigo: string) => void;
  onCerrar: () => void;
}) {
  const c = p.concesion;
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
        </div>
      )}
    </div>
  );
}
