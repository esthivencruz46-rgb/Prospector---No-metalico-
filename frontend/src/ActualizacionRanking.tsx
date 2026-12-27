// Fecha de los datos del ranking y «Actualizar ahora» (26/12/2026, pedido del usuario: «que el ranking sea más dinámico,
// que se actualice cada cierto tiempo»). El backend (scripts/actualizar_ranking.py) revisa el catastro, las áreas
// reservadas y —cada 30 días— la geología, y recalcula SOLO las cuadrículas que tocan algo que cambió. En la laptop lo
// lanza «Abrir Prospector.bat» cada 7 días y aquí se puede lanzar a mano; en Render solo se muestra la fecha.
import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { API_URL, pedirCrudo } from "./api";

export interface Actualizacion {
  fecha: string; celdas_recalculadas: number; duracion_min: number; censo_inicial?: string | null; con_error?: number;
  pendientes?: number;
  catastro?: { nuevos?: number; quitados?: number; base?: boolean; desde?: string };
  reservadas?: { nuevos?: number; quitados?: number; base?: boolean };
  geologia?: { revisada?: boolean; fecha?: string; nuevos?: number; quitados?: number };
}

const fecha = (t?: string | null) => (t ? t.slice(0, 10).split("-").reverse().join("/") : "—");

export default function ActualizacionRanking({ act, censo, onListo }: { act?: Actualizacion | null; censo?: string; onListo: () => void }) {
  const [estado, setEstado] = useState<{ disponible: boolean; en_curso: boolean; registro: string[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let vivo = true;
    let t: number | undefined;
    let estaba = false;
    const mirar = () => pedirCrudo(`${API_URL}/ranking/actualizacion`, undefined, 15000)
      .then((r) => (r.ok ? r.json() : null)).then((d) => {
        if (!vivo || !d) return;
        setEstado(d);
        if (estaba && !d.en_curso) onListo();      // terminó: se vuelve a leer el ranking
        estaba = d.en_curso;
        if (d.en_curso) t = window.setTimeout(mirar, 10000);
      }).catch(() => { /* servidor viejo sin el endpoint */ });
    void mirar();
    return () => { vivo = false; window.clearTimeout(t); };
  }, [onListo]);

  async function actualizar() {
    setError(null);
    const r = await pedirCrudo(`${API_URL}/ranking/actualizar`, { method: "POST" }, 20000).catch(() => null);
    if (!r || !r.ok) { setError(r ? `No se pudo lanzar (${r.status})` : "Sin conexión con el servidor"); return; }
    setEstado((e) => (e ? { ...e, en_curso: true } : e));
    const seguir = async () => {
      const d = await pedirCrudo(`${API_URL}/ranking/actualizacion`, undefined, 15000).then((x) => (x.ok ? x.json() : null)).catch(() => null);
      if (!d) return;
      setEstado(d);
      if (d.en_curso) window.setTimeout(seguir, 10000); else onListo();
    };
    window.setTimeout(seguir, 4000);
  }

  const c = act?.catastro;
  const titulo = act
    ? `Catastro: ${c?.base ? `petitorios y extinciones desde el ${fecha(c.desde)}` : `${c?.nuevos ?? 0} derechos nuevos o cambiados, ${c?.quitados ?? 0} quitados`}`
      + ` · áreas reservadas: ${act.reservadas?.base ? "primera revisión" : `${act.reservadas?.nuevos ?? 0} nuevas o cambiadas, ${act.reservadas?.quitados ?? 0} quitadas`}`
      + ` · geología: ${act.geologia?.revisada ? `revisada (${act.geologia.nuevos ?? 0} polígonos nuevos, ${act.geologia.quitados ?? 0} quitados)` : act.geologia?.fecha ? `revisada el ${fecha(act.geologia.fecha)}` : "sin revisar"}`
      + ` · ${act.duracion_min} min`
    : "Datos del censo nacional completo";
  const ultima = estado?.registro?.length ? estado.registro[estado.registro.length - 1].slice(20) : "";
  return (
    <div className="actualizacion-rk" title={titulo}>
      <span>
        {act ? <>Datos al <b>{fecha(act.fecha)}</b> · {act.celdas_recalculadas.toLocaleString("es-PE")} cuadrículas recalculadas por cambios
          {act.censo_inicial ? <> (censo completo del {fecha(act.censo_inicial)})</> : null}
          {act.pendientes ? <> · <i className="pendientes-rk" title="INGEMMET no respondió durante la actualización: estas cuadrículas muestran sus datos anteriores y se reintentan al día siguiente">{act.pendientes.toLocaleString("es-PE")} pendientes (INGEMMET no respondió)</i></> : null}</>
          : <>Datos del censo del <b>{fecha(censo)}</b> · aún sin actualización incremental</>}
      </span>
      {estado?.disponible && (estado.en_curso
        ? <small className="en-curso"><RefreshCw size={12} className="girando" /> Actualizando… {ultima}</small>
        : <button className="enlace" onClick={() => void actualizar()} title="Revisa catastro, áreas reservadas y (cada 30 días) geología, recalcula solo lo que cambió y lo sube a Render">
            <RefreshCw size={12} /> Actualizar ahora</button>)}
      {error && <small className="error">{error}</small>}
    </div>
  );
}
