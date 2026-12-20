// Puntos guardados en el campo (20/12/2026, pedido del usuario: «guardar el punto en el que estoy, tenga o no
// señal, para analizarlo luego con internet»). El GPS del celular funciona sin señal y la lista vive en el
// dispositivo (localStorage), así que guardar no necesita internet; analizar sí.
import { useCallback, useEffect, useState } from "react";
import { BookmarkPlus, Copy, MapPin, Scan, Trash2, Wifi, WifiOff, X } from "lucide-react";
import { gms, utm } from "./geo";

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
  /** de dónde salió: GPS del celular o punto marcado en el mapa */
  origen: "gps" | "mapa";
  /** cuándo se analizó su cuadrícula (si ya se hizo) */
  analizado?: string;
  sinSenal?: boolean;
}

const CLAVE = "prospector-rmi:puntos-guardados";

function leer(): PuntoGuardado[] {
  try { return JSON.parse(localStorage.getItem(CLAVE) || "[]") as PuntoGuardado[]; } catch { return []; }
}

export function usePuntosGuardados() {
  const [puntos, setPuntos] = useState<PuntoGuardado[]>(leer);
  useEffect(() => { try { localStorage.setItem(CLAVE, JSON.stringify(puntos)); } catch { /* sin espacio */ } }, [puntos]);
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

export default function PanelPuntosGuardados(p: {
  puntos: PuntoGuardado[];
  enLinea: boolean;
  guardando: boolean;
  onGuardarAqui: () => void;
  onIr: (pt: PuntoGuardado) => void;
  onAnalizar: (pt: PuntoGuardado) => void;
  onCambiar: (id: string, c: Partial<PuntoGuardado>) => void;
  onQuitar: (id: string) => void;
  onCopiar: (texto: string) => void;
  onCerrar: () => void;
}) {
  const [confirmar, setConfirmar] = useState<string | null>(null);
  const pendientes = p.puntos.filter((x) => !x.analizado).length;
  return (
    <div className="panel-puntos">
      <div className="titulo">
        <b><BookmarkPlus size={16} /> Mis puntos de campo</b>
        <button className="cerrar" onClick={p.onCerrar} aria-label="Cerrar"><X size={16} /></button>
      </div>
      <button className="primario guardar-aqui" disabled={p.guardando} onClick={p.onGuardarAqui}>
        <MapPin size={15} /> {p.guardando ? "Leyendo el GPS…" : "Guardar el punto donde estoy"}
      </button>
      <small className="tenue">
        {p.enLinea ? <><Wifi size={12} /> Con internet</> : <><WifiOff size={12} /> Sin internet</>}: el GPS y la lista funcionan igual; se guardan en este celular.
        {pendientes > 0 && <> {pendientes} {pendientes === 1 ? "punto por analizar" : "puntos por analizar"}{p.enLinea ? "." : " cuando tengas señal."}</>}
      </small>
      {p.puntos.length === 0 && <p className="tenue">Aún no hay puntos. En el campo, toca «Guardar el punto donde estoy».</p>}
      <ul className="lista-puntos">
        {p.puntos.map((x, i) => {
          const u = utm(x.lat, x.lon);
          const coord = `${x.lat.toFixed(6)}, ${x.lon.toFixed(6)}`;
          return (
            <li key={x.id} className={x.analizado ? "hecho" : ""}>
              <div className="cab-punto">
                <span className="n-punto">{p.puntos.length - i}</span>
                <span className="mono">{coord}</span>
                <small className="tenue">{fechaCorta(x.fecha)}{x.sinSenal ? " · sin señal" : ""}{x.origen === "mapa" ? " · marcado en el mapa" : ""}</small>
              </div>
              <small className="mono tenue">UTM {Math.round(u.este)} E · {Math.round(u.norte)} N · {u.zona}{u.hemisferio} · {gms(x.lat, true)} {gms(x.lon, false)}
                {x.prec != null ? ` · ±${Math.round(x.prec)} m` : ""}{x.alt != null ? ` · ${Math.round(x.alt)} m s.n.m.` : ""}</small>
              <input className="nota-punto" value={x.nota} placeholder="Nota (p. ej. afloramiento de arenisca blanca)" onChange={(e) => p.onCambiar(x.id, { nota: e.target.value })} />
              <div className="acc-punto">
                <button onClick={() => p.onIr(x)}><MapPin size={13} /> Ver</button>
                <button className={x.analizado ? "" : "primario"} disabled={!p.enLinea} title={p.enLinea ? "" : "Necesita internet"}
                  onClick={() => p.onAnalizar(x)}><Scan size={13} /> {x.analizado ? "Analizar de nuevo" : "Analizar"}</button>
                <button onClick={() => p.onCopiar(`${coord}\nUTM ${Math.round(u.este)} E ${Math.round(u.norte)} N zona ${u.zona}${u.hemisferio}${x.nota ? `\n${x.nota}` : ""}`)}><Copy size={13} /> Copiar</button>
                {confirmar === x.id
                  ? <button className="peligro" onClick={() => { p.onQuitar(x.id); setConfirmar(null); }}>¿Borrar?</button>
                  : <button onClick={() => setConfirmar(x.id)} aria-label="Borrar el punto"><Trash2 size={13} /></button>}
              </div>
              {x.analizado && <small className="tenue">Analizado el {fechaCorta(x.analizado)}</small>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
