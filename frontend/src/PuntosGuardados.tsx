// Puntos guardados en el campo (20/12/2026, pedido del usuario: «guardar el punto en el que estoy, tenga o no
// señal, para analizarlo luego con internet»). El GPS del celular funciona sin señal y la lista vive en el
// dispositivo (localStorage), así que guardar no necesita internet; analizar sí.
// OBSERVACIONES DE CAMPO (31/12/2026): cada punto puede llevar lo que se vio (roca, unidad, fotos) y, después, la
// química del laboratorio (campo.ts, ObservacionCampo.tsx). También se agregan puntos escribiendo sus coordenadas.
import { useCallback, useEffect, useState } from "react";
import { BookmarkPlus, ClipboardList, Copy, MapPin, Plus, Scan, Trash2, Wifi, WifiOff, X } from "lucide-react";
import { gms, parsearCoordenadas, utm } from "./geo";
import { COLOR_NIVEL, gradoCampo, type Observacion } from "./campo";
import { FormObservacion } from "./ObservacionCampo";
import type { Material } from "./api";
import { borrarAdjunto } from "./almacen";

export interface PuntoGuardado {
  id: string;
  lat: number;
  lon: number;
  /** precisión del GPS en metros */
  prec?: number;
  alt?: number | null;
  /** ISO local */
  fecha: string;
  nota: string;
  /** de dónde salió: GPS del celular, punto marcado en el mapa o coordenadas escritas */
  origen: "gps" | "mapa" | "escrito";
  /** cuándo se analizó su cuadrícula (si ya se hizo) */
  analizado?: string;
  sinSenal?: boolean;
  /** observación de campo (roca, unidad, fotos, química) */
  obs?: Observacion;
}

export const CLAVE_PUNTOS = "prospector-rmi:puntos-guardados";
/** aviso a los paneles que muestran las observaciones (rankings, hoja de resultados) */
export const EVENTO_PUNTOS = "prospector-puntos";

export function leerPuntos(): PuntoGuardado[] {
  try { return JSON.parse(localStorage.getItem(CLAVE_PUNTOS) || "[]") as PuntoGuardado[]; } catch { return []; }
}

export function usePuntosGuardados() {
  const [puntos, setPuntos] = useState<PuntoGuardado[]>(leerPuntos);
  useEffect(() => {
    try { localStorage.setItem(CLAVE_PUNTOS, JSON.stringify(puntos)); } catch { /* sin espacio */ }
    window.dispatchEvent(new Event(EVENTO_PUNTOS));
  }, [puntos]);
  const agregar = useCallback((p: Omit<PuntoGuardado, "id" | "fecha" | "nota"> & { nota?: string }) => {
    const n: PuntoGuardado = { ...p, nota: p.nota ?? "", id: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`, fecha: new Date().toISOString(),
      sinSenal: typeof navigator !== "undefined" && navigator.onLine === false };
    setPuntos((ps) => [n, ...ps]);
    return n;
  }, []);
  const cambiar = useCallback((id: string, c: Partial<PuntoGuardado>) => setPuntos((ps) => ps.map((p) => (p.id === id ? { ...p, ...c } : p))), []);
  const quitar = useCallback((id: string) => setPuntos((ps) => ps.filter((p) => p.id !== id)), []);
  return { puntos, agregar, cambiar, quitar };
}

/** Solo lectura, para los paneles que no guardan (rankings): se actualiza cuando cambia la lista. */
export function usePuntosLeidos(): PuntoGuardado[] {
  const [puntos, setPuntos] = useState<PuntoGuardado[]>(leerPuntos);
  useEffect(() => {
    const f = () => setPuntos(leerPuntos());
    window.addEventListener(EVENTO_PUNTOS, f);
    window.addEventListener("storage", f);
    return () => { window.removeEventListener(EVENTO_PUNTOS, f); window.removeEventListener("storage", f); };
  }, []);
  return puntos;
}

/** lee el GPS una vez (alta precisión; sirve sin señal de datos) */
export function leerGps(): Promise<GeolocationPosition> {
  return new Promise((ok, mal) => {
    if (!navigator.geolocation) { mal(new Error("Este equipo no tiene GPS o el navegador no lo permite.")); return; }
    navigator.geolocation.getCurrentPosition(ok, (e) => mal(new Error(
      e.code === 1 ? "Permiso de ubicación denegado: actívalo en los ajustes de la app."
        : e.code === 3 ? "El GPS tardó demasiado: sal a cielo abierto y vuelve a intentar." : "No se pudo leer el GPS.")),
    { enableHighAccuracy: true, timeout: 45000, maximumAge: 5000 });
  });
}

function fechaCorta(iso: string) {
  const d = new Date(iso);
  return d.toLocaleString("es-PE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

const ORIGEN = { gps: "", mapa: " · marcado en el mapa", escrito: " · coordenadas escritas" } as const;

export default function PanelPuntosGuardados(p: {
  puntos: PuntoGuardado[];
  enLinea: boolean;
  guardando: boolean;
  materiales: Material[];
  materiaActiva: string;
  onGuardarAqui: () => void;
  onAgregar: (lat: number, lon: number, nota: string) => PuntoGuardado;
  onIr: (pt: PuntoGuardado) => void;
  onAnalizar: (pt: PuntoGuardado) => void;
  onCambiar: (id: string, c: Partial<PuntoGuardado>) => void;
  onQuitar: (id: string) => void;
  onCopiar: (texto: string) => void;
  onCerrar: () => void;
}) {
  const [confirmar, setConfirmar] = useState<string | null>(null);
  const [abierta, setAbierta] = useState<string | null>(null);
  const [coord, setCoord] = useState("");
  const [errCoord, setErrCoord] = useState("");
  const pendientes = p.puntos.filter((x) => !x.analizado).length;
  const nObs = p.puntos.filter((x) => x.obs).length;
  function agregarEscrito() {
    const c = parsearCoordenadas(coord);
    if (!c) { setErrCoord("No reconozco esas coordenadas (grados, GMS o UTM WGS84) o están fuera del Perú."); return; }
    const n = p.onAgregar(c.lat, c.lon, "");
    setCoord(""); setErrCoord(""); setAbierta(n.id);
  }
  return (
    <div className="panel-puntos">
      <div className="titulo">
        <b><BookmarkPlus size={16} /> Mis puntos de campo</b>
        <button className="cerrar" onClick={p.onCerrar} aria-label="Cerrar"><X size={16} /></button>
      </div>
      <button className="primario guardar-aqui" disabled={p.guardando} onClick={p.onGuardarAqui}>
        <MapPin size={15} /> {p.guardando ? "Leyendo el GPS…" : "Guardar el punto donde estoy"}
      </button>
      <div className="coord-punto">
        <input value={coord} placeholder="o escribe coordenadas: -12.8125, -76.0625 · 18 349551 8553516"
          onChange={(e) => { setCoord(e.target.value); setErrCoord(""); }} onKeyDown={(e) => { if (e.key === "Enter") agregarEscrito(); }} />
        <button disabled={!coord.trim()} onClick={agregarEscrito}><Plus size={14} /> Agregar</button>
      </div>
      {errCoord && <small className="error-mp">{errCoord}</small>}
      <small className="tenue">
        {p.enLinea ? <><Wifi size={12} /> Con internet</> : <><WifiOff size={12} /> Sin internet</>}: el GPS y la lista funcionan igual; se guardan en este celular.
        {pendientes > 0 && <> {pendientes} {pendientes === 1 ? "punto por analizar" : "puntos por analizar"}{p.enLinea ? "." : " cuando tengas señal."}</>}
        {nObs > 0 && <> {nObs} con observación de campo.</>}
      </small>
      {p.puntos.length === 0 && <p className="tenue">Aún no hay puntos. En el campo, toca «Guardar el punto donde estoy».</p>}
      <ul className="lista-puntos">
        {p.puntos.map((x, i) => {
          const u = utm(x.lat, x.lon);
          const coordTxt = `${x.lat.toFixed(6)}, ${x.lon.toFixed(6)}`;
          const g = x.obs ? gradoCampo(x.obs.materia, x.obs.quimica, x.obs.refractarios) : null;
          const nomMat = x.obs ? p.materiales.find((m) => m.id === x.obs!.materia)?.nombre ?? x.obs.materia : "";
          return (
            <li key={x.id} className={x.analizado ? "hecho" : ""}>
              <div className="cab-punto">
                <span className="n-punto">{p.puntos.length - i}</span>
                <span className="mono">{coordTxt}</span>
                <small className="tenue">{fechaCorta(x.fecha)}{x.sinSenal ? " · sin señal" : ""}{ORIGEN[x.origen] ?? ""}</small>
              </div>
              <small className="mono tenue">UTM {Math.round(u.este)} E · {Math.round(u.norte)} N · {u.zona}{u.hemisferio} · {gms(x.lat, true)} {gms(x.lon, false)}
                {x.prec != null ? ` · ±${Math.round(x.prec)} m` : ""}{x.alt != null ? ` · ${Math.round(x.alt)} m s.n.m.` : ""}</small>
              <input className="nota-punto" value={x.nota} placeholder="Nota (p. ej. afloramiento de arenisca blanca)" onChange={(e) => p.onCambiar(x.id, { nota: e.target.value })} />
              {x.obs && abierta !== x.id && (
                <small className="resumen-obs">
                  <ClipboardList size={12} /> <b>{nomMat}</b>{x.obs.roca ? `: ${x.obs.roca}` : ""}{x.obs.unidad ? ` · ${x.obs.unidad}` : ""}
                  {g && <span className="grado-obs" style={{ borderColor: COLOR_NIVEL[g.nivel], color: COLOR_NIVEL[g.nivel] }}>{g.grado}</span>}
                  {x.obs.fotos?.length ? ` · ${x.obs.fotos.length} foto${x.obs.fotos.length > 1 ? "s" : ""}` : ""}
                </small>
              )}
              <div className="acc-punto">
                <button onClick={() => p.onIr(x)}><MapPin size={13} /> Ver</button>
                <button className={x.analizado ? "" : "primario"} disabled={!p.enLinea} title={p.enLinea ? "" : "Necesita internet"}
                  onClick={() => p.onAnalizar(x)}><Scan size={13} /> {x.analizado ? "Analizar de nuevo" : "Analizar"}</button>
                <button className={abierta === x.id ? "activo" : ""} onClick={() => setAbierta((a) => (a === x.id ? null : x.id))}>
                  <ClipboardList size={13} /> {x.obs ? "Observación" : "Registrar observación"}</button>
                <button onClick={() => p.onCopiar(`${coordTxt}\nUTM ${Math.round(u.este)} E ${Math.round(u.norte)} N zona ${u.zona}${u.hemisferio}${x.nota ? `\n${x.nota}` : ""}`)}><Copy size={13} /> Copiar</button>
                {confirmar === x.id
                  ? <button className="peligro" onClick={() => {
                      for (const f of x.obs?.fotos ?? []) void borrarAdjunto(f.id).catch(() => undefined);   // sus fotos también
                      p.onQuitar(x.id); setConfirmar(null);
                    }}>¿Borrar?</button>
                  : <button onClick={() => setConfirmar(x.id)} aria-label="Borrar el punto"><Trash2 size={13} /></button>}
              </div>
              {abierta === x.id && (
                <FormObservacion punto={x} materiales={p.materiales} materiaActiva={p.materiaActiva} enLinea={p.enLinea}
                  onGuardar={(obs) => { p.onCambiar(x.id, { obs }); setAbierta(null); }}
                  onQuitar={() => { p.onCambiar(x.id, { obs: undefined }); setAbierta(null); }}
                  onCerrar={() => setAbierta(null)} />
              )}
              {x.analizado && <small className="tenue">Analizado el {fechaCorta(x.analizado)}</small>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
