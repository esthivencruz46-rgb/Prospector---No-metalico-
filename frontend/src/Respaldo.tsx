// Panel «Copia de seguridad» (26/12/2026, pedido del usuario: respaldo en Google Drive). Ver copiaSeguridad.ts.
import { useEffect, useRef, useState } from "react";
import { DatabaseBackup, Loader2, Upload, X } from "lucide-react";
import { plataforma } from "./almacen";
import { cabecera, contar, crearRespaldo, guardarRespaldo, restaurar, ultimoRespaldo, type Contenido } from "./copiaSeguridad";

const DIAS_AVISO = 14;

/** true si nunca se hizo una copia o la última tiene ≥ 14 días (punto en el botón). */
export function respaldoPendiente(): boolean {
  const u = ultimoRespaldo();
  return !u || Date.now() - new Date(u.fecha).getTime() >= DIAS_AVISO * 86400000;
}

export default function Respaldo({ onCerrar }: { onCerrar: () => void }) {
  const [n, setN] = useState<Contenido | null>(null);
  const [conAnalisis, setConAnalisis] = useState(true);
  const [conAdjuntos, setConAdjuntos] = useState(true);
  const [trabajo, setTrabajo] = useState<{ texto: string; h: number; t: number } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; texto: string } | null>(null);
  const archivo = useRef<HTMLInputElement>(null);
  const ult = ultimoRespaldo();
  const app = plataforma() === "app";

  useEffect(() => { void contar().then(setN); }, []);

  async function copiar() {
    setMsg(null);
    setTrabajo({ texto: "Preparando la copia…", h: 0, t: 1 });
    try {
      const { blob, contenido } = await crearRespaldo({ analisis: conAnalisis, adjuntos: conAdjuntos },
        (h, t) => setTrabajo({ texto: "Preparando la copia…", h, t }));
      setTrabajo({ texto: app ? "Guardando en el celular…" : "Elige dónde guardarla…", h: 1, t: 1 });
      const donde = await guardarRespaldo(blob, contenido);
      setMsg({ ok: true, texto: `Copia guardada (${(blob.size / 1048576).toLocaleString("es-PE", { maximumFractionDigits: 1 })} MB) en ${donde}.` });
    } catch (e) {
      setMsg((e as Error).message === "Cancelado" ? null : { ok: false, texto: `No se pudo hacer la copia: ${(e as Error).message}` });
    } finally {
      setTrabajo(null);
    }
  }

  async function elegido(f: File | undefined) {
    if (!f) return;
    setMsg(null);
    try {
      const c = await cabecera(f);
      const fecha = new Date(c.fecha).toLocaleString("es-PE", { dateStyle: "long", timeStyle: "short" });
      if (!window.confirm(`Restaurar la copia del ${fecha}?\n\n${c.contenido.claves} ajustes y carpetas · ${c.contenido.analisis} análisis guardados · `
        + `${c.contenido.adjuntos} adjuntos.\n\nLo que está en la copia REEMPLAZA a lo de este dispositivo (por ejemplo, las carpetas ★); `
        + "lo que no está en la copia se conserva. Después la app se vuelve a abrir.")) return;
      setTrabajo({ texto: "Restaurando…", h: 0, t: 1 });
      const r = await restaurar(f, (h, t) => setTrabajo({ texto: "Restaurando…", h, t }));
      setMsg({ ok: true, texto: `Restaurado: ${r.claves} ajustes, ${r.analisis} análisis y ${r.adjuntos} adjuntos. Volviendo a abrir la app…` });
      window.setTimeout(() => window.location.reload(), 1500);
    } catch (e) {
      setMsg({ ok: false, texto: `No se pudo restaurar: ${(e as Error).message}` });
    } finally {
      setTrabajo(null);
      if (archivo.current) archivo.current.value = "";
    }
  }

  const pct = trabajo ? Math.round((100 * trabajo.h) / Math.max(1, trabajo.t)) : 0;
  return (
    <div className="panel-respaldo">
      <div className="cab-pet"><b><DatabaseBackup size={17} /> Copia de seguridad</b><button onClick={onCerrar} aria-label="Cerrar"><X size={16} /></button></div>
      <p className="explica">Todo lo que la app guarda en este {app ? "celular" : "navegador"} en un solo archivo: carpetas ★ con sus notas,
        expedientes de petitorio, puntos de campo, vigilancia, ajustes y, si lo marcas, los análisis guardados (con sus imágenes
        satelitales: abrirlos no gasta créditos) y los adjuntos (fotos, PDF, informes). Si se borra el navegador o cambias de
        {app ? " celular" : " laptop"}, con este archivo recuperas todo.</p>
      {n && (
        <div className="cifras-respaldo">
          <span><b>{n.claves}</b><small>ajustes y listas</small></span>
          <span><b>{n.analisis}</b><small>análisis guardados</small></span>
          <span><b>{n.adjuntos}</b><small>adjuntos</small></span>
        </div>
      )}
      <label className="exactas-rk"><input type="checkbox" checked={conAnalisis} onChange={(e) => setConAnalisis(e.target.checked)} />
        Incluir los análisis guardados (el archivo pesa más)</label>
      <label className="exactas-rk"><input type="checkbox" checked={conAdjuntos} onChange={(e) => setConAdjuntos(e.target.checked)} />
        Incluir los adjuntos (fotos, PDF, informes)</label>
      <div className="acciones-respaldo">
        <button className="primario" disabled={!!trabajo} onClick={() => void copiar()}>
          {trabajo ? <Loader2 size={15} className="girando" /> : <DatabaseBackup size={15} />} Hacer la copia</button>
        <button disabled={!!trabajo} onClick={() => archivo.current?.click()}><Upload size={15} /> Restaurar una copia</button>
        <input ref={archivo} type="file" accept=".prmi,.gz,application/gzip,application/octet-stream" hidden
          onChange={(e) => void elegido(e.target.files?.[0])} />
      </div>
      {trabajo && (
        <div className="avance-respaldo"><div style={{ width: `${pct}%` }} /><small>{trabajo.texto} {trabajo.t > 1 ? `${trabajo.h}/${trabajo.t}` : ""}</small></div>
      )}
      {msg && <p className={msg.ok ? "ok-respaldo" : "error-respaldo"}>{msg.texto}</p>}
      <small className="nota">
        {ult ? <>Última copia: {new Date(ult.fecha).toLocaleDateString("es-PE")} ({ult.mb.toLocaleString("es-PE")} MB, {ult.nombre}).</>
          : <>Aún no hay copias en este dispositivo.</>}{" "}
        {app
          ? <>Se guarda en Documentos › Prospector RMI › Respaldos y se abre «Compartir»: elige <b>Drive</b> para subirla. Para restaurar,
            «Restaurar una copia» → elige el archivo (también desde Drive).</>
          : <>Elige la carpeta de <b>Google Drive</b> (si tienes Google Drive para escritorio, «Mi unidad») o guárdala y súbela en
            drive.google.com. Para restaurar en otra laptop: «Restaurar una copia» y elige el archivo.</>}
        {" "}Conviene una copia cada {DIAS_AVISO} días: el botón muestra un punto cuando toca.
      </small>
    </div>
  );
}
