// CONCESIONES ELEGIDAS (03/12/2026, pedido del usuario): una o varias concesiones mineras del catastro de INGEMMET
// (titulada, en trámite, extinguida… metálica o no metálica), buscadas por código o nombre en la caja de arriba.
// Su polígono COMPLETO se dibuja (solo el borde, cian) en el mapa y en TODAS las láminas e informes de la cuadrícula.
// Agrupación en informes: cada concesión va a la cuadrícula 1:25 000 donde tiene más hectáreas; las que caen en la
// MISMA cuadrícula salen en UN solo informe; si están dispersas, un informe por cuadrícula.
// Siempre en vivo: al abrir la app se vuelven a consultar las de más de 24 h (estado y polígono de INGEMMET al día).
import { useMemo } from "react";
import { FileText, MapPin, Pickaxe, RefreshCw, Trash2, X } from "lucide-react";
import type { ConcesionElegida } from "./api";

export const CLAVE_CONCESIONES = "prospector-rmi:concesiones";

export function concesionesGuardadas(): ConcesionElegida[] {
  try { return JSON.parse(localStorage.getItem(CLAVE_CONCESIONES) || "[]"); } catch { return []; }
}

/** Grupos de informe: cuadrícula principal (la de más ha de cada concesión) → concesiones. */
export function gruposInforme(cons: ConcesionElegida[]) {
  const g = new Map<string, { codigo: string; concesiones: ConcesionElegida[]; tocan: ConcesionElegida[] }>();
  for (const c of cons) {
    const p = c.celdas[0];
    if (!p) continue;
    if (!g.has(p.codigo)) g.set(p.codigo, { codigo: p.codigo, concesiones: [], tocan: [] });
    g.get(p.codigo)!.concesiones.push(c);
  }
  // concesiones de otro grupo que también asoman en la cuadrícula (su borde sale igual en las láminas)
  for (const gr of g.values()) {
    gr.tocan = cons.filter((c) => !gr.concesiones.includes(c) && c.celdas.some((x) => x.codigo === gr.codigo));
  }
  return [...g.values()].sort((a, b) => b.concesiones.length - a.concesiones.length || a.codigo.localeCompare(b.codigo));
}

/** Las concesiones que se ven en una cuadrícula (para sus láminas): todas las que la tocan. */
export function concesionesEnCelda(cons: ConcesionElegida[], codigo: string) {
  return cons.filter((c) => c.celdas.some((x) => x.codigo === codigo));
}

const COLOR_ESTADO: Record<string, string> = { titulado: "#60a5fa", "en trámite (petitorio)": "#a78bfa", extinguido: "#94a3b8" };
const num = (x: number | null | undefined) => (x == null ? "—" : x.toLocaleString("es-PE", { maximumFractionDigits: 1 }));

export default function PanelConcesiones(p: {
  concesiones: ConcesionElegida[];
  actualizando: boolean;
  celdaActual: string | null;
  onQuitar: (codigo: string) => void;
  onQuitarTodas: () => void;
  onActualizar: () => void;
  onEncuadrar: (c: ConcesionElegida) => void;
  onIrCelda: (codigo: string) => void;
  onCerrar: () => void;
}) {
  const grupos = useMemo(() => gruposInforme(p.concesiones), [p.concesiones]);
  return (
    <div className="panel-ranking panel-conc">
      <div className="cab-pet"><b><Pickaxe size={17} /> Concesiones elegidas</b><button onClick={p.onCerrar} aria-label="Cerrar"><X size={16} /></button></div>
      {!p.concesiones.length ? (
        <p className="explica">
          Escribe en la caja de búsqueda el <b>código</b> (p. ej. 010126607) o el <b>nombre</b> de una concesión: titulada, en trámite,
          extinguida, metálica o no metálica. Puedes elegir varias. Su borde (cian) sale en el mapa y en todas las láminas e informes.
        </p>
      ) : (
        <>
          <div className="eti">Informes ({grupos.length})</div>
          <p className="explica">
            {grupos.length === 1
              ? "Todas caen en la misma cuadrícula 1:25 000: sale UN solo informe."
              : "Están en cuadrículas 1:25 000 distintas: un informe por cuadrícula. Cada concesión va a la cuadrícula donde tiene más hectáreas."}
            {" "}Entra a la cuadrícula, analízala y pide «Informe PDF».
          </p>
          {grupos.map((g, i) => (
            <div key={g.codigo} className={`grupo-conc${p.celdaActual === g.codigo ? " actual" : ""}`}>
              <div className="fila-exp">
                <b className="mono">Informe {i + 1} · {g.codigo}</b>
                <button onClick={() => p.onIrCelda(g.codigo)}><FileText size={14} /> {p.celdaActual === g.codigo ? "Estás aquí" : "Ir a la cuadrícula"}</button>
              </div>
              <small>{g.concesiones.map((c) => c.nombre).join(" · ")}{g.tocan.length ? ` · también asoma: ${g.tocan.map((c) => c.nombre).join(", ")}` : ""}</small>
            </div>
          ))}
          <div className="eti">Concesiones ({p.concesiones.length})</div>
          {p.concesiones.map((c) => (
            <div key={c.codigo} className="item-conc">
              <div className="fila-exp">
                <b>{c.nombre}</b>
                <span className="mono">{c.codigo}</span>
              </div>
              <div className="chips-conc">
                <span style={{ borderColor: COLOR_ESTADO[c.estado] ?? "#d946ef", color: COLOR_ESTADO[c.estado] ?? "#f0abfc" }}>{c.estado}</span>
                <span>{c.sustancia || "—"}</span>
                <span className="mono">{num(c.ha_poligono)} ha</span>
                {c.fecha_petitorio && <span>petitorio {c.fecha_petitorio}</span>}
              </div>
              <small>{c.titular || "—"}{c.ubicacion ? ` · ${c.ubicacion}` : ""}</small>
              <small>Cuadrículas: {c.celdas.map((x) => `${x.codigo} (${x.pct} %)`).join(" · ")}</small>
              <small className="tenue">{c.fuente} · consultado {c.consultado}{c.actualizado_ingemmet ? ` · INGEMMET actualizó ${c.actualizado_ingemmet}` : ""}</small>
              <div className="fila-exp">
                <button onClick={() => p.onEncuadrar(c)}><MapPin size={14} /> Ver en el mapa</button>
                <button onClick={() => p.onQuitar(c.codigo)}><Trash2 size={14} /> Quitar</button>
              </div>
            </div>
          ))}
          <div className="fila-exp">
            <button onClick={p.onActualizar} disabled={p.actualizando}><RefreshCw size={14} className={p.actualizando ? "gira" : ""} /> {p.actualizando ? "Consultando INGEMMET…" : "Actualizar desde INGEMMET"}</button>
            <button onClick={p.onQuitarTodas}><Trash2 size={14} /> Quitar todas</button>
          </div>
        </>
      )}
    </div>
  );
}
