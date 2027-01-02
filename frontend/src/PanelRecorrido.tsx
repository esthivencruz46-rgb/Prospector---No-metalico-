// RECORRIDO DE CAMPO (02/01/2027, pedido del usuario: «botón de inicio y de finalizar, que se grabe el recorrido; en el
// punto donde estoy poner una foto o un video, ubicados; al final un video decente y una lámina aparte»; «no habrá
// señal»; «foto y video georreferenciados, brújula»).
// Este archivo es el panel, la barra de grabación y el motor (GPS → camino, fotos y videos → marcas). Los datos y las
// exportaciones están en recorrido.ts; el GPS en gpsVivo.ts (en el APK sigue con la pantalla apagada o con la cámara
// abierta); la brújula en brujula.ts; el video se arma en el celular (videoRecorrido.ts). Todo funciona SIN señal; solo
// la lámina PDF necesita internet (se arma en el servidor y no se guarda allí).
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { Camera, ChevronLeft, ChevronRight, Clapperboard, Compass, EyeOff, FileArchive, FileDown, Footprints, MapPin, Pause, Play,
  RotateCcw, Square, Trash2, Video, X } from "lucide-react";
import { borrarAdjunto, guardarAdjunto, leerAdjunto, miniatura, plataforma } from "./almacen";
import { escucharBrujula, lecturaBrujula, permisoBrujula, type LecturaBrujula } from "./brujula";
import { abrirAjustesUbicacion, vigilarGps, type ErrorGps, type Fix } from "./gpsVivo";
import * as R from "./recorrido";
import { api, despertarServidor } from "./api";
import { pantallaEncendida } from "./guardar";
import { datosCajetin } from "./Laminas";
import { crearVideo, type OpcionesVideo, type VideoHecho } from "./videoRecorrido";

export type EstadoRec = "grabando" | "pausado" | null;

interface Props {
  abierto: boolean;
  enLinea: boolean;
  materiaId: string;
  materiaNombre: string;
  onAbrir: () => void;
  onCerrar: () => void;
  onEstado: (e: EstadoRec) => void;
  /** encuadrar el mapa: anillo [lon, lat] */
  onEncuadrar: (anillo: [number, number][]) => void;
  /** centrar el mapa en la primera posición del GPS de un recorrido nuevo */
  onCentrar: (lat: number, lon: number) => void;
  onAviso: (t: string) => void;
}

const reloj = (seg: number) => {
  seg = Math.max(0, Math.round(seg));
  const h = Math.floor(seg / 3600), m = Math.floor((seg % 3600) / 60), s = seg % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
};
const mb = (b: number) => (b / 1048576 < 10 ? (b / 1048576).toFixed(1) : Math.round(b / 1048576).toString()).replace(".", ",") + " MB";
const dataUrl = (b: Blob) => new Promise<string>((ok, mal) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result));
  r.onerror = () => mal(r.error);
  r.readAsDataURL(b);
});
const esCelular = () => window.innerWidth < 760;

const CLAVE_VIDEO = "prospector-rmi:recorrido-video";
function opcionesGuardadas(): OpcionesVideo {
  try {
    const x = JSON.parse(localStorage.getItem(CLAVE_VIDEO) || "null");
    if (x && typeof x === "object") return { vertical: !!x.vertical, segFoto: [3, 4, 6].includes(x.segFoto) ? x.segFoto : 4, clips: x.clips !== false };
  } catch { /* nada guardado */ }
  return { vertical: false, segFoto: 4, clips: true };
}

/** Dónde se tomó la foto: la posición del GPS al tocar el botón si tiene ≤ 30 s; si no, la primera que llegó después
 *  (≤ 2 min, con la cámara abierta el GPS sigue); si no, la última conocida (≤ 2 min); si no, la próxima que llegue. */
function posicion(t: number, alTocar: Fix | null, ahora: Fix | null): { f: Fix | null; ubic: R.Ubic; retraso?: number } {
  if (alTocar && t - alTocar.t <= 30_000) return { f: alTocar, ubic: "gps" };
  if (ahora && ahora.t >= t - 1000 && ahora.t - t <= 120_000 && (ahora.prec ?? 999) <= 80)
    return { f: ahora, ubic: "pendiente", retraso: Math.max(0, Math.round((ahora.t - t) / 1000)) };
  if (alTocar && t - alTocar.t <= 120_000) return { f: alTocar, ubic: "ultima", retraso: Math.round((t - alTocar.t) / 1000) };
  return { f: null, ubic: "pendiente" };
}

export default function Recorridos(p: Props) {
  const pRef = useRef(p);
  pRef.current = p;
  // ---- motor: el recorrido en curso vive en una referencia (se modifica en el sitio) y la barra se redibuja 1 vez/s
  const recRef = useRef<R.Recorrido | null>(null);
  const [, setTick] = useState(0);
  const refrescar = () => setTick((t) => (t + 1) % 1e9);
  const fixRef = useRef<Fix | null>(null);
  const [gpsErr, setGpsErr] = useState<ErrorGps | null>(null);
  const pararGps = useRef<(() => void) | null>(null);
  const arrancando = useRef(false);
  const pararBrujula = useRef<(() => void) | null>(null);
  const sucio = useRef(false);
  const mapaSucio = useRef(false);
  const centrar = useRef(false);
  const saltos = useRef<Fix[]>([]);
  const ultPub = useRef(0);
  const mostrando = useRef<string | null>(null);
  const captura = useRef<{ tipo: "foto" | "video"; t: number; fix: Fix | null; br: LecturaBrujula | null } | null>(null);
  const inFoto = useRef<HTMLInputElement>(null);
  const inVideo = useRef<HTMLInputElement>(null);
  const [tarjeta, setTarjeta] = useState<string | null>(null);
  const [guardandoArchivo, setGuardandoArchivo] = useState(false);
  const [confirmarFin, setConfirmarFin] = useState(false);
  const [interrumpido, setInterrumpido] = useState(false);
  // ---- panel
  const [lista, setLista] = useState<R.ResumenRec[]>(R.listarRecorridos);
  const [detalle, setDetalle] = useState<R.Recorrido | null>(null);
  const [verMarca, setVerMarca] = useState<string | null>(null);
  const [enMapa, setEnMapa] = useState<string | null>(null);

  useEffect(() => {
    const f = () => setLista(R.listarRecorridos());
    window.addEventListener(R.EVENTO, f);
    window.addEventListener("storage", f);
    return () => { window.removeEventListener(R.EVENTO, f); window.removeEventListener("storage", f); };
  }, []);

  function publicar(r: R.Recorrido | null, vivo: boolean) {
    ultPub.current = Date.now();
    mapaSucio.current = false;
    mostrando.current = r?.id ?? null;
    setEnMapa(r?.id ?? null);
    R.publicarMapa(r ? R.paraMapa(r, vivo) : null);
  }
  /** el camino en vivo: como máximo cada 3 s (y solo si el mapa muestra el recorrido en curso) */
  function publicarVivo(forzar = false) {
    const r = recRef.current;
    if (!r || (mostrando.current && mostrando.current !== r.id)) return;
    if (!forzar && Date.now() - ultPub.current < 3000) { mapaSucio.current = true; return; }
    publicar(r, true);
  }
  async function guardarAhora() {
    const r = recRef.current;
    if (!r) return;
    sucio.current = false;
    try { await R.guardarRecorrido(r); } catch { sucio.current = true; }
  }

  // ---- GPS
  const alFix = (f: Fix) => {
    fixRef.current = f;
    setGpsErr(null);
    const r = recRef.current;
    if (!r) return;
    if (centrar.current && (f.prec ?? 999) <= 80) { centrar.current = false; pRef.current.onCentrar(f.lat, f.lon); }
    let cambio = false;
    for (const m of r.marcas) {          // fotos que esperaban la posición
      if (m.ubic !== "pendiente" || m.lat != null || f.t < m.t - 1000 || (f.prec ?? 999) > 80) continue;
      m.lat = f.lat; m.lon = f.lon; m.alt = f.alt; m.prec = f.prec;
      m.retraso = Math.max(0, Math.round((f.t - m.t) / 1000));
      cambio = true;
    }
    if (R.sumarPosicion(r, f, saltos.current)) cambio = true;
    if (cambio) { sucio.current = true; publicarVivo(); }
  };
  const alError = (e: ErrorGps) => {
    if (e.codigo === "otro" && /sat[eé]lites/i.test(e.mensaje)) return;   // navegador: aún sin posición
    setGpsErr(e);
    if (e.codigo !== "otro") { pararGps.current?.(); pararGps.current = null; }
  };
  const alFixRef = useRef(alFix);
  alFixRef.current = alFix;
  const alErrorRef = useRef(alError);
  alErrorRef.current = alError;

  async function arrancarSensores() {
    pararBrujula.current ??= escucharBrujula();
    if (plataforma() !== "app") void pantallaEncendida(true);     // el navegador no graba con la pantalla apagada
    if (pararGps.current || arrancando.current) return;
    arrancando.current = true;
    setGpsErr(null);
    try {
      const parar = await vigilarGps((f) => alFixRef.current(f), (e) => alErrorRef.current(e));
      if (recRef.current) pararGps.current = parar; else parar();
    } finally { arrancando.current = false; }
  }
  function pararSensores() {
    pararGps.current?.(); pararGps.current = null;
    pararBrujula.current?.(); pararBrujula.current = null;
    void pantallaEncendida(false);
  }

  // ---- la app se cerró con un recorrido en curso: queda en pausa desde lo último guardado
  useEffect(() => {
    const id = R.activo();
    if (!id) return;
    let vale = true;
    void R.leerRecorrido(id).then((r) => {
      if (!vale || recRef.current) return;
      if (!r || r.estado === "terminado") { R.marcarActivo(null); return; }
      if (r.estado === "grabando") {
        const u = R.ultimoPunto(r);
        const desde = Math.max(r.inicio, u?.[0] ?? 0, ...r.marcas.map((m) => m.t));
        r.estado = "pausado";
        r.pausas.push([desde, null]);
        setInterrumpido(true);
      }
      recRef.current = r;
      publicar(r, true);
      void R.guardarRecorrido(r);
      refrescar();
    });
    return () => { vale = false; };
  }, []);
  useEffect(() => () => pararSensores(), []);

  const estado: EstadoRec = recRef.current ? (recRef.current.estado === "grabando" ? "grabando" : "pausado") : null;
  useEffect(() => { pRef.current.onEstado(estado); }, [estado]);

  // reloj de la barra, camino en el mapa y guardado periódico
  useEffect(() => {
    if (!estado) return;
    const t1 = window.setInterval(() => {
      refrescar();
      if (mapaSucio.current && Date.now() - ultPub.current >= 3000) publicarVivo(true);
    }, 1000);
    const t2 = window.setInterval(() => { if (sucio.current) void guardarAhora(); }, 5_000);   // si el celular cierra la app se pierden ≤ 5 s
    const alSalir = () => { if (sucio.current) void guardarAhora(); };
    const alOcultar = () => { if (document.visibilityState === "hidden") alSalir(); };
    document.addEventListener("visibilitychange", alOcultar);
    window.addEventListener("pagehide", alSalir);
    return () => {
      window.clearInterval(t1); window.clearInterval(t2);
      document.removeEventListener("visibilitychange", alOcultar);
      window.removeEventListener("pagehide", alSalir);
    };
  }, [!!estado]);

  // tocar una foto en el mapa → abrirla aquí
  useEffect(() => R.alPedirMarca((id) => {
    const rid = mostrando.current;
    if (!rid) return;
    const abrir = (r: R.Recorrido) => { setDetalle(r); setVerMarca(id); pRef.current.onAbrir(); };
    if (recRef.current?.id === rid) abrir(recRef.current);
    else void R.leerRecorrido(rid).then((r) => { if (r) abrir(r); });
  }), []);

  // ---- acciones de la barra
  async function iniciar() {
    if (recRef.current) return;
    await permisoBrujula();
    const r = R.nuevoRecorrido();
    recRef.current = r;
    fixRef.current = null;
    centrar.current = true;
    saltos.current = [];
    R.marcarActivo(r.id);
    setInterrumpido(false);
    setDetalle(null);
    publicar(r, true);
    refrescar();
    await guardarAhora();
    void arrancarSensores();
    void navigator.storage?.persist?.().catch(() => false);
    if (esCelular()) p.onCerrar();
  }
  function tomar(tipo: "foto" | "video") {
    if (!recRef.current) return;
    captura.current = { tipo, t: Date.now(), fix: fixRef.current, br: lecturaBrujula(2500) };
    if (!pararGps.current) void arrancarSensores();
    void guardarAhora();                 // por si Android cierra la app mientras la cámara está abierta
    (tipo === "foto" ? inFoto : inVideo).current?.click();
  }
  async function alElegir(e: ChangeEvent<HTMLInputElement>, tipo: "foto" | "video") {
    const file = e.target.files?.[0];
    e.target.value = "";
    const c = captura.current;
    captura.current = null;
    const r = recRef.current;
    if (!file || !r) return;
    const t = c && c.tipo === tipo ? c.t : Date.now();
    const id = `rec-${r.id}-${t.toString(36)}`;
    setGuardandoArchivo(true);
    try {
      try { await guardarAdjunto(id, file); } catch {
        p.onAviso(`No se pudo guardar ${tipo === "foto" ? "la foto" : "el video"} en el celular (¿sin espacio?).`);
        return;
      }
      let mini: string | undefined, dur: number | undefined;
      try {
        if (tipo === "foto") mini = await miniatura(file);
        else { const f = await R.fotogramaVideo(file, 320); mini = f?.mini; dur = f?.dur || undefined; }
      } catch { /* sin miniatura */ }
      const pos = posicion(t, c?.fix ?? null, fixRef.current);
      const br = c?.br ?? null;
      const m: R.Marca = {
        id, n: r.marcas.reduce((mx, x) => Math.max(mx, x.n), 0) + 1, tipo, t,
        lat: pos.f?.lat ?? null, lon: pos.f?.lon ?? null, alt: pos.f?.alt ?? null, prec: pos.f?.prec ?? null,
        rumbo: br ? Math.round(br.rumbo) % 360 : null, inclin: br ? Math.round(br.inclin) : null, ubic: pos.ubic,
        ...(pos.retraso ? { retraso: pos.retraso } : {}), nota: "", mini,
        nombre: file.name || `${tipo}.${tipo === "foto" ? "jpg" : "mp4"}`, tam: file.size, mime: file.type,
        ...(dur ? { dur } : {}),
      };
      r.marcas.push(m);
      sucio.current = true;
      await guardarAhora();
      publicarVivo(true);
      setTarjeta(id);
    } finally {
      setGuardandoArchivo(false);
      refrescar();
    }
  }
  function pausar() {
    const r = recRef.current;
    if (!r || r.estado !== "grabando") return;
    r.estado = "pausado";
    r.pausas.push([Date.now(), null]);
    sucio.current = true;
    void guardarAhora();
    refrescar();
  }
  function seguir() {
    const r = recRef.current;
    if (!r || r.estado !== "pausado") return;
    const u = r.pausas[r.pausas.length - 1];
    if (u && u[1] == null) u[1] = Date.now();
    if (!r.tramos.length || r.tramos[r.tramos.length - 1].length) r.tramos.push([]);
    r.estado = "grabando";
    saltos.current = [];
    setInterrumpido(false);
    sucio.current = true;
    void guardarAhora();
    void arrancarSensores();
    refrescar();
  }
  async function finalizar() {
    const r = recRef.current;
    if (!r) return;
    setConfirmarFin(false);
    const ahora = Date.now();
    const u = r.pausas[r.pausas.length - 1];
    if (u && u[1] == null) u[1] = ahora;
    r.fin = ahora;
    r.estado = "terminado";
    r.tramos = r.tramos.filter((t) => t.length);
    const f = fixRef.current;
    for (const m of r.marcas) {
      if (m.lat != null) continue;
      if (f) { m.lat = f.lat; m.lon = f.lon; m.alt = f.alt; m.prec = f.prec; m.ubic = "ultima"; m.retraso = Math.round(Math.abs(m.t - f.t) / 1000); }
      else m.ubic = "sin";
    }
    pararSensores();
    recRef.current = null;
    R.marcarActivo(null);
    try { await R.guardarRecorrido(r); } catch { p.onAviso("No se pudo guardar el recorrido en el celular."); }
    publicar(r, false);
    setTarjeta(null);
    setInterrumpido(false);
    setDetalle(r);
    p.onAbrir();
    refrescar();
  }

  // ---- cambios en un recorrido (el en curso o uno terminado)
  async function cambiar(r: R.Recorrido, fn: (x: R.Recorrido) => void) {
    const x = recRef.current?.id === r.id ? recRef.current : r;
    fn(x);
    try { await R.guardarRecorrido(x); } catch { p.onAviso("No se pudo guardar el cambio."); }
    if (mostrando.current === x.id) publicar(x, recRef.current?.id === x.id);
    if (detalle?.id === x.id) setDetalle({ ...x });
    refrescar();
  }
  async function borrarMarca(r: R.Recorrido, id: string) {
    await borrarAdjunto(id).catch(() => undefined);
    await cambiar(r, (x) => {
      x.marcas = x.marcas.filter((m) => m.id !== id).sort((a, b) => a.t - b.t);
      x.marcas.forEach((m, i) => { m.n = i + 1; });     // sin huecos en la numeración
    });
    setVerMarca(null);
    if (tarjeta === id) setTarjeta(null);
  }
  function verEnMapa(r: R.Recorrido) {
    const b = R.recuadro(r);
    publicar(r, recRef.current?.id === r.id);
    if (b) {
      const [o, s, e, n] = b, d = 0.0008;
      p.onEncuadrar([[o - d, s - d], [e + d, s - d], [e + d, n + d], [o - d, n + d]]);
    }
    if (esCelular()) p.onCerrar();
  }
  function quitarDelMapa() {
    const r = recRef.current;
    if (r) publicar(r, true); else publicar(null, false);
  }
  async function abrirDetalle(id: string) {
    const r = recRef.current?.id === id ? recRef.current : await R.leerRecorrido(id);
    if (!r) { p.onAviso("No se encontró ese recorrido en este celular."); return; }
    setDetalle(r);
  }

  // ---- lo que se ve
  const r = recRef.current;
  const est = r ? R.estadisticas(r) : null;
  const fix = fixRef.current;
  const edadFix = fix ? (Date.now() - fix.t) / 1000 : Infinity;
  const br = r ? lecturaBrujula(2500) : null;
  const tarjetaM = r && tarjeta ? r.marcas.find((m) => m.id === tarjeta) ?? null : null;
  const det = detalle && recRef.current?.id === detalle.id ? recRef.current : detalle;
  const marcaDet = det && verMarca ? det.marcas.find((m) => m.id === verMarca) ?? null : null;

  let gpsTxt: string;
  if (gpsErr) gpsTxt = gpsErr.codigo === "apagado" ? "La ubicación del celular está apagada" : gpsErr.codigo === "permiso" ? "Sin permiso de ubicación" : gpsErr.mensaje;
  else if (!fix || edadFix > 30) gpsTxt = "Buscando satélites…";
  else gpsTxt = `GPS ±${Math.round(fix.prec ?? 0)} m`;

  return (
    <>
      <input ref={inFoto} type="file" accept="image/*" capture="environment" hidden onChange={(e) => void alElegir(e, "foto")} />
      <input ref={inVideo} type="file" accept="video/*" capture="environment" hidden onChange={(e) => void alElegir(e, "video")} />

      {r && est && (
        <div className={`barra-rec ${r.estado}`}>
          {interrumpido && <div className="rec-interrumpido">La app se cerró durante el recorrido: quedó en pausa. Toca <b>Seguir</b> para continuar o <b>Fin</b> para terminarlo.</div>}
          {gpsErr && (
            <div className="rec-error-gps">
              {gpsTxt}.{" "}
              {gpsErr.codigo !== "otro" && plataforma() === "app" && <button onClick={abrirAjustesUbicacion}>Ajustes</button>}
              <button onClick={() => { setGpsErr(null); void arrancarSensores(); }}>Reintentar</button>
            </div>
          )}
          <button className="info-rec" onClick={() => (p.abierto ? p.onCerrar() : (setDetalle(r), p.onAbrir()))} aria-label="Ver el recorrido en curso">
            <span className="punto-rec" aria-hidden="true" />
            <b>{r.estado === "grabando" ? "REC" : "PAUSA"}</b>
            <span className="mono">{reloj(est.grabadoSeg)}</span>
            <span className="mono">{R.km(est.km)}</span>
            <small className={!fix || edadFix > 30 || gpsErr ? "gps-buscando" : ""}>{gpsTxt}</small>
            {br && <small className="rec-rumbo"><Compass size={11} /> {R.rumboTexto(br.rumbo)}</small>}
          </button>
          {confirmarFin ? (
            <div className="botones-rec confirmar">
              <span>¿Terminar el recorrido?</span>
              <button className="primario" onClick={() => void finalizar()}>Sí, terminar</button>
              <button onClick={() => setConfirmarFin(false)}>No</button>
            </div>
          ) : (
            <div className="botones-rec">
              <button onClick={() => tomar("foto")} disabled={guardandoArchivo}><Camera size={20} /><span>Foto</span></button>
              <button onClick={() => tomar("video")} disabled={guardandoArchivo}><Video size={20} /><span>Video</span></button>
              {r.estado === "grabando"
                ? <button onClick={pausar}><Pause size={20} /><span>Pausa</span></button>
                : <button className="seguir" onClick={seguir}><Play size={20} /><span>Seguir</span></button>}
              <button className="fin" onClick={() => setConfirmarFin(true)}><Square size={18} /><span>Fin</span></button>
            </div>
          )}
          {guardandoArchivo && <div className="rec-guardando">Guardando en el celular…</div>}
          {tarjetaM && (
            <TarjetaCaptura m={tarjetaM} onNota={(nota) => { tarjetaM.nota = nota; sucio.current = true; refrescar(); }}
              onRumbo={() => {
                const l = lecturaBrujula(1500);
                if (!l) { p.onAviso("La brújula no responde: mueve el celular en forma de 8 y vuelve a intentar."); return; }
                tarjetaM.rumbo = Math.round(l.rumbo) % 360; tarjetaM.inclin = Math.round(l.inclin);
                sucio.current = true; void guardarAhora(); publicarVivo(true); refrescar();
              }}
              onCerrar={() => { setTarjeta(null); void guardarAhora(); }} />
          )}
        </div>
      )}

      {p.abierto && (
        <div className={`panel-recorrido ${r ? "con-barra" : ""}`}>
          <div className="titulo">
            {det ? <button className="volver" onClick={() => { setDetalle(null); setVerMarca(null); }} aria-label="Volver a la lista"><ChevronLeft size={16} /></button> : null}
            <b><Footprints size={16} /> {det ? "Recorrido" : "Recorridos de campo"}</b>
            <button className="cerrar" onClick={p.onCerrar} aria-label="Cerrar"><X size={16} /></button>
          </div>
          {det ? (
            <Detalle r={det} activo={recRef.current?.id === det.id} enMapa={enMapa === det.id} enLinea={p.enLinea}
              materiaId={p.materiaId} materiaNombre={p.materiaNombre} grabando={!!recRef.current}
              onCambiar={(fn) => void cambiar(det, fn)} onVerMapa={() => verEnMapa(det)} onQuitarMapa={quitarDelMapa}
              onVerMarca={setVerMarca} onAviso={p.onAviso}
              onBorrar={async () => { await R.borrarRecorrido(det.id); if (mostrando.current === det.id) quitarDelMapa(); setDetalle(null); }} />
          ) : (
            <>
              {!r && (
                <button className="primario iniciar-rec" onClick={() => void iniciar()}><Play size={16} /> Iniciar recorrido</button>
              )}
              {r && (
                <button className="rec-en-curso" onClick={() => setDetalle(r)}>
                  <span className="punto-rec" /> {r.estado === "grabando" ? "Grabando" : "En pausa"}: <b>{r.nombre}</b>
                </button>
              )}
              <small className="tenue ayuda-rec">
                Graba tu camino con el GPS del celular: funciona <b>sin señal ni internet</b> (sin datos la primera posición
                puede tardar 1–3 min a cielo abierto). Con <b>Foto</b> y <b>Video</b> cada toma guarda dónde estabas, la altitud,
                la precisión y el <b>rumbo de la brújula</b> (hacia dónde apuntaba la cámara). Todo queda en este celular.
                {plataforma() === "app"
                  ? " Sigue grabando con la pantalla apagada (verás el aviso fijo en la barra del celular)."
                  : " En el navegador deja la pantalla encendida: apagada, el navegador deja de grabar (la app del celular sí sigue)."}
              </small>
              {lista.length === 0 && <p className="tenue">Aún no hay recorridos guardados.</p>}
              <ul className="lista-rec">
                {lista.map((x) => (
                  <li key={x.id}>
                    <button onClick={() => void abrirDetalle(x.id)}>
                      <b>{x.nombre}</b>
                      <small className="tenue">
                        {R.fechaPeru(x.inicio)} · {R.km(x.km)} · {R.duracion(x.seg)} · {x.fotos} foto{x.fotos === 1 ? "" : "s"}
                        {x.videos ? ` · ${x.videos} video${x.videos === 1 ? "" : "s"}` : ""}
                        {x.estado !== "terminado" ? " · en curso" : ""}
                      </small>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}

      {det && marcaDet && (
        <VisorMarca r={det} m={marcaDet} activo={recRef.current?.id === det.id}
          onIr={(id) => setVerMarca(id)} onCerrar={() => setVerMarca(null)}
          onNota={(nota) => void cambiar(det, (x) => { const m = x.marcas.find((y) => y.id === marcaDet.id); if (m) m.nota = nota; })}
          onBorrar={() => void borrarMarca(det, marcaDet.id)} />
      )}
    </>
  );
}

// ------------------------------------------------------------------ tarjeta de la última foto o video
function TarjetaCaptura({ m, onNota, onRumbo, onCerrar }: { m: R.Marca; onNota: (t: string) => void; onRumbo: () => void; onCerrar: () => void }) {
  return (
    <div className="rec-captura">
      {m.mini ? <img src={m.mini} alt="" /> : <span className="sin-mini">{m.tipo === "video" ? <Video size={22} /> : <Camera size={22} />}</span>}
      <div className="datos-captura">
        <b>{m.tipo === "video" ? "Video" : "Foto"} N.º {m.n} guardad{m.tipo === "video" ? "o" : "a"} · {R.horaPeru(m.t)}</b>
        <small>
          {m.lat != null ? [`${m.lat.toFixed(5)}, ${m.lon!.toFixed(5)}`, R.ubicTexto(m)].filter(Boolean).join(" · ") : <>Esperando la posición del GPS…</>}
        </small>
        <small>
          <Compass size={11} /> {m.rumbo != null ? `${R.rumboTexto(m.rumbo)} (norte magnético)` : "sin brújula"}{" "}
          <button className="enlace" onClick={onRumbo}><RotateCcw size={11} /> medir de nuevo</button>
        </small>
        <input value={m.nota} placeholder="Nota (p. ej. afloramiento de arenisca blanca)" onChange={(e) => onNota(e.target.value)} />
      </div>
      <button className="cerrar" onClick={onCerrar} aria-label="Listo"><X size={15} /></button>
    </div>
  );
}

// ------------------------------------------------------------------ detalle de un recorrido
function Detalle(p: {
  r: R.Recorrido; activo: boolean; enMapa: boolean; enLinea: boolean; grabando: boolean; materiaId: string; materiaNombre: string;
  onCambiar: (fn: (x: R.Recorrido) => void) => void; onVerMapa: () => void; onQuitarMapa: () => void; onVerMarca: (id: string) => void;
  onBorrar: () => Promise<void>; onAviso: (t: string) => void;
}) {
  const { r } = p;
  const e = R.estadisticas(r);
  const [nombre, setNombre] = useState(r.nombre);
  const [nota, setNota] = useState(r.nota);
  const [confirmar, setConfirmar] = useState(false);
  const [zip, setZip] = useState<string | null>(null);
  useEffect(() => { setNombre(r.nombre); setNota(r.nota); }, [r.id]);
  const sinPos = r.marcas.filter((m) => m.lat == null).length;
  async function exportar() {
    try {
      setZip("Preparando…");
      const { blob, faltan } = await R.exportarZip(r, setZip);
      setZip("Guardando…");
      const donde = await R.guardarGrande(blob, `${R.nombreSeguroRec(r)}.zip`);
      setZip(`Guardado en ${donde}${faltan ? ` (faltaron ${faltan} archivo${faltan > 1 ? "s" : ""} que ya no están en el celular)` : ""}.`);
    } catch (err) {
      setZip(null);
      p.onAviso((err as Error).message || "No se pudo exportar.");
    }
  }
  return (
    <div className="detalle-rec">
      <input className="nombre-rec" value={nombre} onChange={(ev) => setNombre(ev.target.value)}
        onBlur={() => { const v = nombre.trim() || r.nombre; if (v !== r.nombre) p.onCambiar((x) => { x.nombre = v; }); }} />
      <small className="tenue">{R.fechaPeru(r.inicio, true)}{r.fin ? ` – ${R.horaPeru(r.fin)}` : " · en curso"}
        {r.fuente === "navegador" ? " · grabado en el navegador" : ""}</small>
      <div className="cifras-rec">
        <div><span className="eti">Distancia</span><b className="mono">{R.km(e.km)}</b></div>
        <div><span className="eti">Tiempo</span><b className="mono">{R.duracion(e.grabadoSeg)}</b></div>
        <div><span className="eti">Fotos · videos</span><b className="mono">{e.fotos} · {e.videos}</b></div>
        {e.altMin != null && <div><span className="eti">Altitud GPS</span><b className="mono">{Math.round(e.altMin)}–{Math.round(e.altMax!)} m</b></div>}
        {e.altMin != null && <div><span className="eti">Desnivel</span><b className="mono">+{Math.round(e.sube)} / −{Math.round(e.baja)} m</b></div>}
        {e.pausaSeg >= 60 && <div><span className="eti">En pausa</span><b className="mono">{R.duracion(e.pausaSeg)}</b></div>}
      </div>
      {e.puntos === 0 && <small className="aviso-rec">Todavía sin puntos del GPS{p.activo ? ": espera a que encuentre los satélites (cielo abierto)." : "."}</small>}
      {sinPos > 0 && <small className="aviso-rec">{sinPos} foto{sinPos > 1 ? "s" : ""} o video{sinPos > 1 ? "s" : ""} sin posición del GPS{p.activo ? " (se ubicarán con la próxima posición)" : ""}.</small>}
      <textarea className="nota-rec" rows={2} value={nota} placeholder="Nota del recorrido (objetivo, acompañantes, clima…)"
        onChange={(ev) => setNota(ev.target.value)} onBlur={() => { if (nota !== r.nota) p.onCambiar((x) => { x.nota = nota; }); }} />
      <div className="acc-rec">
        <button onClick={p.onVerMapa}><MapPin size={14} /> Ver en el mapa</button>
        {p.enMapa && !p.activo && <button onClick={p.onQuitarMapa}><EyeOff size={14} /> Quitar del mapa</button>}
      </div>
      {r.marcas.length > 0 && (
        <div className="galeria-rec">
          {r.marcas.map((m) => (
            <button key={m.id} className={`mini-rec ${m.tipo}`} onClick={() => p.onVerMarca(m.id)} title={m.nota || undefined}>
              {m.mini ? <img src={m.mini} alt="" /> : <span className="sin-mini">{m.tipo === "video" ? <Video size={18} /> : <Camera size={18} />}</span>}
              <span className="n-rec">{m.n}</span>
              {m.tipo === "video" && <Video size={12} className="ico-video" />}
            </button>
          ))}
        </div>
      )}
      {!p.activo && (
        <>
          <SeccionVideo r={r} grabando={p.grabando} />
          <SeccionLamina r={r} enLinea={p.enLinea} materiaId={p.materiaId} materiaNombre={p.materiaNombre} />
          <div className="bloque-rec">
            <div className="tit-bloque"><FileArchive size={15} /> Fotos, videos y camino (ZIP)</div>
            <small className="tenue">Fotos con la posición y el rumbo DENTRO del archivo (EXIF GPS), videos, el camino en GPX y KML
              (Google Earth, QGIS, ArcGIS) y un cuadro CSV.</small>
            <button onClick={() => void exportar()} disabled={!!zip && !zip.startsWith("Guardado")}><FileArchive size={14} /> Exportar</button>
            {zip && <small className={zip.startsWith("Guardado") ? "ok-rec" : "tenue"}>{zip}</small>}
          </div>
          <div className="acc-rec">
            {confirmar
              ? <><span className="tenue">¿Borrar el recorrido y sus fotos y videos de este celular?</span>
                  <button className="peligro" onClick={() => void p.onBorrar()}>Sí, borrar</button>
                  <button onClick={() => setConfirmar(false)}>No</button></>
              : <button className="peligro" onClick={() => setConfirmar(true)}><Trash2 size={14} /> Borrar</button>}
          </div>
        </>
      )}
      {p.activo && <small className="tenue">El video, la lámina y la exportación se arman al terminar el recorrido (botón <b>Fin</b>).</small>}
    </div>
  );
}

// ------------------------------------------------------------------ video del recorrido (en el celular)
function SeccionVideo({ r, grabando }: { r: R.Recorrido; grabando: boolean }) {
  const [op, setOp] = useState<OpcionesVideo>(opcionesGuardadas);
  const [avance, setAvance] = useState<{ f: number; txt: string } | null>(null);
  const [hecho, setHecho] = useState<(VideoHecho & { url: string }) | null>(null);
  const [error, setError] = useState("");
  const [donde, setDonde] = useState("");
  const ctl = useRef<AbortController | null>(null);
  useEffect(() => () => ctl.current?.abort(), []);
  useEffect(() => () => { if (hecho) URL.revokeObjectURL(hecho.url); }, [hecho]);
  useEffect(() => { setHecho(null); setError(""); setDonde(""); }, [r.id]);
  function cambiarOp(c: Partial<OpcionesVideo>) {
    const n = { ...op, ...c };
    setOp(n);
    try { localStorage.setItem(CLAVE_VIDEO, JSON.stringify(n)); } catch { /* sin almacenamiento */ }
  }
  async function crear() {
    setError(""); setHecho(null); setDonde("");
    const c = new AbortController();
    ctl.current = c;
    void pantallaEncendida(true);            // con la pantalla apagada el celular frena el video a medio hacer
    try {
      const v = await crearVideo(r, op, (f, txt) => setAvance({ f, txt }), c.signal);
      setHecho({ ...v, url: URL.createObjectURL(v.blob) });
    } catch (e) {
      if (!c.signal.aborted) {
        const msg = (e as Error).message || "";
        setError(/dynamically imported|Failed to fetch|Importing a module/i.test(msg)
          ? "Hubo una versión nueva de la app: recarga la página y vuelve a intentar."
          : msg || "No se pudo crear el video.");
      }
    } finally {
      setAvance(null);
      ctl.current = null;
      if (!grabando) void pantallaEncendida(false);
    }
  }
  async function guardar() {
    if (!hecho) return;
    try {
      setDonde("Guardando…");
      setDonde(`Guardado en ${await R.guardarGrande(hecho.blob, `${R.nombreSeguroRec(r)}.${hecho.ext}`)}.`);
    } catch (e) { setDonde(""); setError((e as Error).message || "No se pudo guardar el video."); }
  }
  return (
    <div className="bloque-rec">
      <div className="tit-bloque"><Clapperboard size={15} /> Video del recorrido</div>
      <small className="tenue">Se arma en este celular, sin internet: el camino se dibuja sobre la imagen satelital (sin señal,
        sobre la geología guardada en la app) y en cada foto o video se muestran su número, hora, coordenadas y brújula.</small>
      <div className="op-video">
        <label><input type="radio" checked={!op.vertical} onChange={() => cambiarOp({ vertical: false })} /> Horizontal</label>
        <label><input type="radio" checked={op.vertical} onChange={() => cambiarOp({ vertical: true })} /> Vertical (celular)</label>
        <label>Cada foto <select value={op.segFoto} onChange={(e) => cambiarOp({ segFoto: Number(e.target.value) })}>
          {[3, 4, 6].map((s) => <option key={s} value={s}>{s} s</option>)}</select></label>
        <label><input type="checkbox" checked={op.clips} onChange={(e) => cambiarOp({ clips: e.target.checked })} /> Incluir los videos (hasta 6 s)</label>
      </div>
      {avance ? (
        <div className="avance-rec">
          <div className="barra-avance"><span style={{ width: `${Math.round(avance.f * 100)}%` }} /></div>
          <small>{avance.txt}</small>
          <button onClick={() => ctl.current?.abort()}>Cancelar</button>
        </div>
      ) : (
        <button className="primario" onClick={() => void crear()}><Clapperboard size={14} /> {hecho ? "Crear de nuevo" : "Crear video"}</button>
      )}
      {error && <small className="error-mp">{error}</small>}
      {hecho && (
        <>
          <video className="vista-video" src={hecho.url} controls playsInline />
          <small className="tenue">{hecho.ext.toUpperCase()} · {Math.round(hecho.seg)} s · {mb(hecho.blob.size)}
            {hecho.fondo === "geologia" ? " · fondo: geología guardada (sin internet)" : hecho.fondo === "liso" ? " · sin fondo (sin internet ni geología guardada)" : ""}</small>
          <button onClick={() => void guardar()}><FileDown size={14} /> {plataforma() === "app" ? "Guardar y compartir" : "Descargar"}</button>
          {donde && <small className={donde.startsWith("Guardado ") ? "ok-rec" : "tenue"}>{donde}</small>}
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ lámina PDF (en el servidor: necesita internet)
function SeccionLamina({ r, enLinea, materiaId, materiaNombre }: { r: R.Recorrido; enLinea: boolean; materiaId: string; materiaNombre: string }) {
  const [txt, setTxt] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [donde, setDonde] = useState("");
  const ctl = useRef<AbortController | null>(null);
  useEffect(() => () => ctl.current?.abort(), []);
  useEffect(() => { setError(""); setDonde(""); }, [r.id]);
  const ubicadas = r.marcas.filter((m) => m.lat != null).length;
  async function crear() {
    setError(""); setDonde("");
    const c = new AbortController();
    ctl.current = c;
    try {
      setTxt("Despertando el servidor…");
      await despertarServidor(120000, c.signal);
      const caj = datosCajetin(materiaId, materiaNombre);
      const base = {
        titulo: `Recorrido de campo · ${r.nombre.replace(/^recorrido\s+(de campo\s+)?/i, "") || r.nombre}`, autor: caj.autor, empresa: caj.empresa, proyecto: caj.proyecto,
        fuente: "GPS del celular (Prospector RMI) · Imagen: Esri World Imagery", lamina: "01", total: "01",
      };
      setTxt("Armando el mapa del recorrido…");
      const mapa = await api.lamina({ ...base, tipo: "recorrido", recorrido: await R.paraServidor(r, false) }, c.signal);
      const paginas = [await dataUrl(mapa)];
      if (ubicadas) {
        setTxt("Armando las hojas de fotos…");
        const fotos = await api.lamina({ ...base, tipo: "recorrido_fotos", recorrido: await R.paraServidor(r, true) }, c.signal);
        paginas.push(await dataUrl(fotos));
      }
      setTxt("Uniendo el PDF…");
      const pdf = await api.pdf(paginas, base.titulo);
      setTxt("Guardando…");
      setDonde(`Guardado en ${await R.guardarGrande(pdf, `${R.nombreSeguroRec(r)}_lamina.pdf`)}.`);
    } catch (e) {
      if (!c.signal.aborted) setError((e as Error).message || "No se pudo armar la lámina.");
    } finally {
      setTxt(null);
      ctl.current = null;
    }
  }
  return (
    <div className="bloque-rec">
      <div className="tit-bloque"><FileDown size={15} /> Lámina del recorrido (PDF)</div>
      <small className="tenue">Mapa A3 con el camino, el inicio y el fin, cada foto y video numerado con la flecha de su rumbo,
        escala, norte y cuadro de datos; después, las hojas con las fotos y sus coordenadas (grados y UTM).
        {!enLinea && <b> Necesita internet: ármala cuando tengas señal (el recorrido ya quedó guardado).</b>}</small>
      {txt ? (
        <div className="avance-rec"><small>{txt}</small><button onClick={() => ctl.current?.abort()}>Cancelar</button></div>
      ) : (
        <button className="primario" disabled={!enLinea || R.recuadro(r) == null} onClick={() => void crear()}><FileDown size={14} /> Crear lámina PDF</button>
      )}
      {error && <small className="error-mp">{error}</small>}
      {donde && <small className="ok-rec">{donde}</small>}
    </div>
  );
}

// ------------------------------------------------------------------ visor de una foto o video
function VisorMarca({ r, m, activo, onIr, onCerrar, onNota, onBorrar }: {
  r: R.Recorrido; m: R.Marca; activo: boolean; onIr: (id: string) => void; onCerrar: () => void; onNota: (t: string) => void; onBorrar: () => void;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [falta, setFalta] = useState(false);
  const [nota, setNota] = useState(m.nota);
  const [confirmar, setConfirmar] = useState(false);
  useEffect(() => {
    let u: string | null = null, vale = true;
    setUrl(null); setFalta(false); setNota(m.nota); setConfirmar(false);
    void leerAdjunto(m.id).then((b) => {
      if (!vale) return;
      if (!b) { setFalta(true); return; }
      u = URL.createObjectURL(b);
      setUrl(u);
    });
    return () => { vale = false; if (u) URL.revokeObjectURL(u); };
  }, [m.id]);
  const i = r.marcas.findIndex((x) => x.id === m.id);
  const ant = r.marcas[i - 1], sig = r.marcas[i + 1];
  const guardarNota = () => { if (nota !== m.nota) onNota(nota); };
  return (
    <div className="visor-rec" onClick={(e) => { if (e.target === e.currentTarget) { guardarNota(); onCerrar(); } }}>
      <div className="caja-visor-rec">
        <div className="titulo">
          <b>{m.tipo === "video" ? <Video size={15} /> : <Camera size={15} />} {m.tipo === "video" ? "Video" : "Foto"} N.º {m.n}</b>
          <button className="cerrar" onClick={() => { guardarNota(); onCerrar(); }} aria-label="Cerrar"><X size={16} /></button>
        </div>
        <div className="medio-visor">
          {falta ? <p className="tenue">El archivo ya no está en este celular.</p>
            : !url ? <p className="tenue">Abriendo…</p>
            : m.tipo === "video" ? <video src={url} controls playsInline /> : <img src={url} alt={`Foto ${m.n}`} />}
          {ant && <button className="nav-visor izq" onClick={() => { guardarNota(); onIr(ant.id); }} aria-label="Anterior"><ChevronLeft size={22} /></button>}
          {sig && <button className="nav-visor der" onClick={() => { guardarNota(); onIr(sig.id); }} aria-label="Siguiente"><ChevronRight size={22} /></button>}
        </div>
        <div className="datos-visor">
          <span>{R.fechaPeru(m.t)} · {R.horaPeru(m.t, true)}{m.dur ? ` · ${Math.round(m.dur)} s` : ""}</span>
          {m.lat != null && m.lon != null ? (
            <>
              <span className="mono">{m.lat.toFixed(6)}, {m.lon.toFixed(6)}</span>
              <span className="mono">UTM {R.utmTexto(m.lat, m.lon)}</span>
              <span>{[m.alt != null ? `Altitud GPS ${Math.round(m.alt)} m` : "", R.ubicTexto(m)].filter(Boolean).join(" · ")}</span>
            </>
          ) : <span>{activo ? "Esperando la posición del GPS…" : "Sin posición del GPS"}</span>}
          <span><Compass size={12} /> Rumbo {R.rumboTexto(m.rumbo)}{m.rumbo != null ? " (norte magnético)" : ""}
            {m.inclin != null ? ` · cámara ${m.inclin > 0 ? "+" : ""}${m.inclin}°` : ""}</span>
        </div>
        <input className="nota-visor" value={nota} placeholder="Nota" onChange={(e) => setNota(e.target.value)} onBlur={guardarNota} />
        <div className="acc-rec">
          {confirmar
            ? <><span className="tenue">¿Quitar {m.tipo === "video" ? "este video" : "esta foto"} del recorrido?</span>
                <button className="peligro" onClick={onBorrar}>Sí, quitar</button><button onClick={() => setConfirmar(false)}>No</button></>
            : <button className="peligro" onClick={() => setConfirmar(true)}><Trash2 size={14} /> Quitar</button>}
        </div>
      </div>
    </div>
  );
}
