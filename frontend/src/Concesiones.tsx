// CONCESIÓN ELEGIDA (03/12/2026, pedido del usuario): UNA concesión minera del catastro de INGEMMET (titulada, en
// trámite, extinguida… metálica o no metálica), buscada por código o nombre en la caja de arriba. Su polígono se
// dibuja (solo el borde, cian) en el mapa y, si el usuario marca la casilla al generar, en las láminas y el informe PDF.
// Nada más cambia. Siempre en vivo: al abrir la app se vuelve a consultar si tiene más de 24 h.
import { useEffect, useMemo, useRef, useState } from "react";
import { Download, Layers, MapPin, PenLine, Pickaxe, RefreshCw, Trash2, X, Box, Scan, FileText, Search, Spline, Building2, Star } from "lucide-react";
import { api, type ConcesionElegida, type ConcesionesTitular, type GeologiaConcesion } from "./api";

export const CLAVE_CONCESION = "prospector-rmi:concesion";

export function concesionGuardada(): ConcesionElegida | null {
  try { return JSON.parse(localStorage.getItem(CLAVE_CONCESION) || "null"); } catch { return null; }
}

/** ¿La concesión toca la cuadrícula? (solo entonces se ofrece en sus láminas) */
export const tocaCelda = (c: ConcesionElegida | null, codigo: string) => !!c && c.celdas.some((x) => x.codigo === codigo);

/** segundos transcurridos mientras `activo` (para que se vea que SIDEMCAT sigue armando el reporte) */
function useSegundos(activo: boolean) {
  const [seg, setSeg] = useState(0);
  useEffect(() => {
    if (!activo) return;
    setSeg(0);
    const t0 = Date.now();
    const id = window.setInterval(() => setSeg(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => window.clearInterval(id);
  }, [activo]);
  return seg;
}
const esperaSid = (seg: number) => `${seg} s${seg >= 20 ? " (SIDEMCAT arma el PDF en el momento: puede tardar hasta 90 s)" : ""}`;
/** «2026-12-25T14:05:00+00:00» → «25/12/2026, 09:05» (hora del equipo) */
const fechaHora = (iso?: string) => {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? "" : d.toLocaleString("es-PE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
};
/** texto de «fuente» de una concesión dibujada con el reporte de SIDEMCAT (el servidor lo corta a 60 caracteres) */
const origenSid = (cache?: boolean, consultado?: string) =>
  cache && fechaHora(consultado) ? `SIDEMCAT (reporte guardado del ${fechaHora(consultado)})` : "SIDEMCAT (reporte del derecho minero)";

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

/** CSV (; y BOM) con todos los derechos de un titular */
export function csvTitular(d: ConcesionesTitular): string {
  const q = (t: unknown) => `"${String(t ?? "").replace(/"/g, '""')}"`;
  const n = (x: number | null | undefined) => (x == null ? "" : String(x).replace(".", ","));
  const filas = [["Titular", "Código", "Concesión", "Estado", "Vigente", "Sustancia", "ha (catastro)", "Fecha de petitorio", "Ubicación",
    "Cuadrícula 1:25 000", "Latitud", "Longitud"].map(q).join(";")];
  for (const c of d.concesiones) {
    filas.push([q(c.titular), q(c.codigo), q(c.nombre), q(c.estado), q(c.vigente ? "sí" : "no"), q(c.sustancia), n(c.ha_total),
      q(c.fecha_petitorio ?? ""), q(c.ubicacion), q(c.celda ?? ""), n(c.centro?.[0]), n(c.centro?.[1])].join(";"));
  }
  return "\ufeff" + filas.join("\r\n");
}

/** Derechos de UN titular (28/12/2026, pedido del usuario: «pones TWYFORD y te aparecen las concesiones de dicha
 *  empresa»): resumen, filtro por texto y vigentes, y la lista; tocar uno = elegirlo (su borde cian y su ficha). */
function ListaTitular(p: {
  titular: { nombre: string; estado: "cargando" | "ok" | "error"; datos?: ConcesionesTitular; error?: string };
  elegida: string | null;
  onElegir: (codigo: string) => void;
  onQuitar: () => void;
  onEncuadrar: () => void;
  onCsv: (d: ConcesionesTitular) => void;
}) {
  const t = p.titular.estado === "ok" ? p.titular.datos : undefined;
  const [soloVig, setSoloVig] = useState(false);
  const [filtro, setFiltro] = useState("");
  useEffect(() => { setSoloVig(false); setFiltro(""); }, [p.titular.nombre]);
  const lista = useMemo(() => {
    const f = filtro.trim().toUpperCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    return (t?.concesiones ?? []).filter((x) => (!soloVig || x.vigente)
      && (!f || `${x.nombre} ${x.codigo} ${x.ubicacion} ${x.celda ?? ""}`.toUpperCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").includes(f)));
  }, [t, soloVig, filtro]);
  const s = (n: number, uno: string, varios: string) => `${n.toLocaleString("es-PE")} ${n === 1 ? uno : varios}`;
  return (
    <details className="tit-conc" open>
      <summary><Building2 size={14} /> <b>{p.titular.nombre}</b>{t && <span className="mono"> · {s(t.total, "derecho", "derechos")}</span>}
        <button className="cerrar-tit" onClick={(e) => { e.preventDefault(); p.onQuitar(); }} aria-label="Quitar la lista del titular" title="Quitar la lista"><X size={14} /></button>
      </summary>
      {p.titular.estado === "cargando" ? <small className="nota">Buscando todos sus derechos mineros en el catastro de INGEMMET…</small>
        : p.titular.estado === "error" ? <small className="nota alerta">{p.titular.error}</small>
        : t && (
          <>
            <div className="total-geo">
              <span><b className="mono">{t.resumen.vigentes.toLocaleString("es-PE")}</b> vigente{t.resumen.vigentes === 1 ? "" : "s"}</span>
              <span><b className="mono">{num(t.resumen.ha_vigentes)}</b> ha vigentes</span>
              <span className="tenue">{num(t.resumen.ha_total)} ha en total</span>
            </div>
            <small className="tenue">
              {Object.entries(t.resumen.por_estado).map(([e, n]) => `${e} ${n}`).join(" · ")}
              {Object.keys(t.resumen.departamentos).length > 0 && <> · {Object.entries(t.resumen.departamentos).slice(0, 5).map(([d, n]) => `${d} ${n}`).join(" · ")}</>}
            </small>
            <div className="filtros-tit">
              <button className={soloVig ? "" : "activo"} onClick={() => setSoloVig(false)}>Todos</button>
              <button className={soloVig ? "activo" : ""} onClick={() => setSoloVig(true)}>Solo vigentes</button>
              <button onClick={p.onEncuadrar}><MapPin size={13} /> Ver todos</button>
              <button onClick={() => p.onCsv(t)}><Download size={13} /> Excel</button>
            </div>
            {t.concesiones.length > 8 && (
              <input className="filtro-tit" value={filtro} onChange={(e) => setFiltro(e.target.value)} placeholder="Filtrar por nombre, código, lugar o cuadrícula" />
            )}
            <ul className="lista-tit">
              {lista.map((x) => (
                <li key={x.codigo} className={p.elegida === x.codigo ? "sel" : ""}>
                  <button onClick={() => p.onElegir(x.codigo)}>
                    <span className="fila-exp"><b>{x.nombre}</b><span className="mono">{x.codigo}</span></span>
                    <small>
                      <span style={{ color: COLOR_ESTADO[x.estado] ?? "#f0abfc" }}>{x.estado}</span> · {x.sustancia || "—"} · {num(x.ha_total)} ha
                      {x.ubicacion ? ` · ${x.ubicacion}` : ""}{x.celda ? ` · ${x.celda}` : ""}
                    </small>
                  </button>
                </li>
              ))}
              {!lista.length && <li className="vacio"><small>Ningún derecho con ese filtro.</small></li>}
            </ul>
            {t.parcial && <small className="nota">Tiene {t.total.toLocaleString("es-PE")} derechos; se muestran los primeros {t.concesiones.length.toLocaleString("es-PE")} (vigentes primero).</small>}
            <small className="tenue">Ámbar en el mapa = vigente · gris punteado = extinguido. {t.fuente} · consultado {t.consultado}.</small>
          </>
        )}
    </details>
  );
}

// ---------------------------------------------------------------- CONCESIÓN POR COORDENADAS UTM (18/12/2026)
/** Vértices escritos o pegados de Excel: una fila por vértice, «Este Norte» (también «1 349000 8553000» con el
 *  número de vértice, «E 349000 N 8553000», tabulado, «;»). Coma decimal solo con «;» o tabulador. */
export function leerVertices(texto: string): { vertices: number[][]; error: string | null } {
  const vertices: number[][] = [];
  const lineas = texto.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  for (const [i, l0] of lineas.entries()) {
    let l = l0;
    if (/[;\t]/.test(l)) l = l.replace(/(\d),(\d)/g, "$1.$2");
    const nums = (l.match(/\d+(?:\.\d+)?/g) ?? []).map(Number);
    if (!nums.length) continue;                                   // encabezados («Vértice Este Norte»)
    if (nums.length < 2) return { vertices, error: `Fila ${i + 1}: falta Este o Norte («${l0}»).` };
    let [e, n] = nums.slice(-2);
    if (e > 1e6 && n < 1e6) [e, n] = [n, e];                      // Norte primero
    if (e < 1e5 || e > 9e5 || n < 7.9e6 || n > 1.01e7) return { vertices, error: `Fila ${i + 1}: «${l0}» no parece UTM del Perú (Este de 6 cifras, Norte de 7).` };
    vertices.push([e, n]);
  }
  if (vertices.length && vertices.length < 3) return { vertices, error: "Se necesitan al menos 3 vértices." };
  return { vertices, error: null };
}

function FormCoordenadas({ onDibujar, onCancelar }: {
  onDibujar: (d: { nombre: string; codigo: string; zona: number; datum: string; vertices: number[][]; estado?: string; origen?: string }) => Promise<void>;
  onCancelar: () => void;
}) {
  const [leyendo, setLeyendo] = useState(false);
  const [avisosPdf, setAvisosPdf] = useState<string[]>([]);
  const [deReporte, setDeReporte] = useState<{ estado: string } | null>(null);
  const [qSid, setQSid] = useState("");
  const [sid, setSid] = useState<{ estado: "buscando" | "ok" | "error"; lista?: { codigo: string; nombre: string; situacion: string; estado: string; tipo: string }[]; error?: string } | null>(null);
  const [trayendo, setTrayendo] = useState<string | null>(null);
  const seg = useSegundos(!!trayendo);
  /** el último reporte vino de lo guardado en el servidor (≤ 3 días): se puede pedir de nuevo */
  const [deCache, setDeCache] = useState<{ codigo: string; cuando: string } | null>(null);
  const buscarSid = async () => {
    if (qSid.trim().length < 2) return;
    setSid({ estado: "buscando" });
    try { setSid({ estado: "ok", lista: (await api.sidemcatBuscar(qSid.trim())).resultados }); }
    catch (e) { setSid({ estado: "error", error: (e as Error).message }); }
  };
  /** reporte de SIDEMCAT → si se leyó sin dudas se dibuja de una vez; si hay avisos, llena el formulario para revisar */
  const traerSid = async (codigo: string, nuevo = false) => {
    setTrayendo(codigo); setErr(null); setAvisosPdf([]); setDeCache(null);
    try {
      const d = await api.sidemcatReporte(codigo, nuevo);
      setNombre(d.nombre); setCodigo(d.codigo); setZona(d.zona); setDatum(d.datum);
      setTexto(d.vertices.map((v, i) => `${i + 1}  ${v[0]}  ${v[1]}`).join("\n"));
      setDeReporte({ estado: d.estado });
      if (d.cache) setDeCache({ codigo, cuando: fechaHora(d.consultado) });
      if (d.avisos.length || d.vertices.length < 3) setAvisosPdf([...d.avisos, "Revisa los datos y pulsa «Dibujar el borde»."]);
      else await onDibujar({ nombre: d.nombre, codigo: d.codigo, zona: d.zona, datum: d.datum, vertices: d.vertices,
        estado: d.estado || "según SIDEMCAT", origen: origenSid(d.cache, d.consultado) });
    } catch (e) { setErr((e as Error).message); }
    setTrayendo(null);
  };
  const leerPdf = async (f: File) => {
    setLeyendo(true); setErr(null); setAvisosPdf([]);
    try {
      if (f.size > 16 * 1024 * 1024) throw new Error("El PDF pasa de 16 MB.");
      const b64 = await new Promise<string>((ok, mal) => {
        const r = new FileReader();
        r.onload = () => ok(String(r.result)); r.onerror = () => mal(new Error("No se pudo leer el archivo."));
        r.readAsDataURL(f);
      });
      const d = await api.leerPdfSidemcat(b64);
      if (d.nombre) setNombre(d.nombre);
      if (d.codigo) setCodigo(d.codigo);
      setZona(d.zona); setDatum(d.datum);
      setTexto(d.vertices.map((v, i) => `${i + 1}  ${v[0]}  ${v[1]}`).join("\n"));
      setAvisosPdf(d.avisos);
      setDeReporte({ estado: d.estado });
    } catch (e) { setErr((e as Error).message); }
    setLeyendo(false);
  };
  const [nombre, setNombre] = useState("");
  const [codigo, setCodigo] = useState("");
  const [zona, setZona] = useState(18);
  const [datum, setDatum] = useState("WGS84");
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const v = leerVertices(texto);
  return (
    <div className="form-coord">
      <b><PenLine size={14} /> Concesión por coordenadas UTM</b>
      <small className="tenue">Para derechos que ya no están en GEOCATMIN: escribe o pega (de Excel) los vértices, uno por fila: <span className="mono">Este Norte</span>.</small>
      <div className="sid-busca">
        <input value={qSid} onChange={(e) => setQSid(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void buscarSid(); }}
          placeholder="Nombre o código en SIDEMCAT (también extinguidas)" aria-label="Buscar en SIDEMCAT" />
        <button className="primario" disabled={qSid.trim().length < 2 || sid?.estado === "buscando"} onClick={() => void buscarSid()}>
          <Search size={14} /> {sid?.estado === "buscando" ? "Buscando…" : "SIDEMCAT"}</button>
      </div>
      {sid?.estado === "error" && <small className="nota alerta">{sid.error}</small>}
      {sid?.estado === "ok" && (sid.lista!.length === 0 ? <small className="tenue">SIDEMCAT no encontró ese nombre o código.</small> : (
        <ul className="sid-lista">
          {sid.lista!.map((r) => (
            <li key={r.codigo}>
              <button disabled={!!trayendo} onClick={() => void traerSid(r.codigo)}>
                <b>{r.nombre}</b> <span className="mono">{r.codigo}</span>
                <small className={r.situacion === "EXTINGUIDO" ? "sid-ext" : "sid-vig"}>{r.situacion}</small>
                <small className="tenue">{r.estado}</small>
                {trayendo === r.codigo && <small> · leyendo el reporte… {esperaSid(seg)}</small>}
              </button>
            </li>
          ))}
        </ul>
      ))}
      <small className="tenue">Toca un derecho: la app pide su reporte a SIDEMCAT, toma los vértices y dibuja el borde con su nombre. Si no responde, descarga el reporte (lupa) y súbelo:</small>
      <label className={`btn-pdf-sidemcat ${leyendo ? "cargando" : ""}`}>
        <FileText size={14} /> {leyendo ? "Leyendo el PDF…" : "Leer el reporte PDF de SIDEMCAT"}
        <input type="file" accept="application/pdf,.pdf" hidden disabled={leyendo}
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) leerPdf(f); }} />
      </label>
      {avisosPdf.map((a, i) => <small key={i} className="nota alerta">{a}</small>)}
      {deCache && (
        <small className="nota">
          Reporte guardado{deCache.cuando ? ` del ${deCache.cuando}` : ""} (la app guarda cada reporte 3 días).{" "}
          <button className="enlace" disabled={!!trayendo} onClick={() => void traerSid(deCache.codigo, true)}>
            <RefreshCw size={12} /> Volver a consultar SIDEMCAT</button>
        </small>
      )}
      <div className="fila-coord">
        <input value={nombre} onChange={(e) => setNombre(e.target.value)} placeholder="Nombre (p. ej. SANTA ROSA I)" aria-label="Nombre" />
        <input value={codigo} onChange={(e) => setCodigo(e.target.value)} placeholder="Código (opcional)" aria-label="Código" />
      </div>
      <div className="fila-coord">
        <label>Zona <select value={zona} onChange={(e) => setZona(Number(e.target.value))}>{[17, 18, 19].map((z) => <option key={z} value={z}>{z} S</option>)}</select></label>
        <label>Datum <select value={datum} onChange={(e) => setDatum(e.target.value)}>
          <option value="WGS84">WGS84</option><option value="PSAD56">PSAD56 (títulos antiguos)</option></select></label>
      </div>
      <textarea rows={7} value={texto} onChange={(e) => setTexto(e.target.value)} className="mono"
        placeholder={"1  376000  8481000\n2  377000  8481000\n3  377000  8479000\n4  376000  8479000"} aria-label="Vértices UTM" />
      <small className={v.error ? "nota alerta" : "tenue"}>{v.error ?? (v.vertices.length ? `${v.vertices.length} vértices leídos` : "Sin vértices todavía")}</small>
      {err && <small className="nota alerta">{err}</small>}
      <div className="fila-exp">
        <button className="primario" disabled={enviando || !!v.error || v.vertices.length < 3}
          onClick={async () => {
            setEnviando(true); setErr(null);
            try {
              await onDibujar({ nombre, codigo, zona, datum, vertices: v.vertices,
                ...(deReporte ? { estado: deReporte.estado || "según reporte SIDEMCAT", origen: "Reporte SIDEMCAT (PDF) leído por la app" } : {}) });
            } catch (e) { setErr((e as Error).message); }
            setEnviando(false);
          }}>{enviando ? "Dibujando…" : "Dibujar el borde"}</button>
        <button onClick={onCancelar}>Cancelar</button>
      </div>
    </div>
  );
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
  /** concesión ingresada por sus vértices UTM */
  onManual: (d: { nombre: string; codigo: string; zona: number; datum: string; vertices: number[][]; estado?: string; origen?: string }) => Promise<void>;
  /** visor 3D de la concesión (19/12/2026) */
  onVer3D: () => void;
  /** perfil geológico A–A' de la concesión (28/12/2026) */
  onPerfil: () => void;
  /** analizar SOLO la concesión (su polígono), con o sin Sentinel-2 (19/12/2026) */
  onAnalizar: (conSentinel: boolean) => void;
  analizando: boolean;
  /** carpetas ★ que ya la tienen (28/12/2026: las concesiones también se guardan en carpetas) */
  enCarpetas: string[];
  onGuardarCarpeta: () => void;
  /** derechos de un titular (28/12/2026) */
  titular: { nombre: string; estado: "cargando" | "ok" | "error"; datos?: ConcesionesTitular; error?: string } | null;
  onElegirDeTitular: (codigo: string) => void;
  onQuitarTitular: () => void;
  onEncuadrarTitular: () => void;
  onCsvTitular: (d: ConcesionesTitular) => void;
}) {
  const c = p.concesion;
  const [form, setForm] = useState(false);
  // al elegir un derecho de la lista del titular, se muestra su ficha (está debajo de la lista)
  const tarjeta = useRef<HTMLDivElement>(null);
  const desdeLista = useRef(false);
  useEffect(() => {
    if (desdeLista.current) tarjeta.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    desdeLista.current = false;
  }, [c?.codigo]);
  /** concesión dibujada con el reporte de SIDEMCAT: «Volver a consultar» pide el reporte nuevo (sin lo guardado) */
  const deSid = !!c?.manual && /^SIDEMCAT/.test(c.fuente || "");
  const [reSid, setReSid] = useState<{ cargando: boolean; error?: string } | null>(null);
  const segRe = useSegundos(!!reSid?.cargando);
  useEffect(() => { setReSid(null); }, [c?.codigo]);
  const reconsultarSid = async () => {
    if (!c) return;
    setReSid({ cargando: true });
    try {
      const d = await api.sidemcatReporte(c.codigo, true);
      if (d.avisos.length || d.vertices.length < 3) {
        setReSid({ cargando: false, error: `El reporte nuevo trae avisos (${d.avisos.join(" ") || "menos de 3 vértices"}). Ábrelo con «Otra concesión por coordenadas UTM» para revisarlo.` });
        return;
      }
      await p.onManual({ nombre: d.nombre, codigo: d.codigo, zona: d.zona, datum: d.datum, vertices: d.vertices,
        estado: d.estado || "según SIDEMCAT", origen: origenSid(d.cache, d.consultado) });
      setReSid(null);
    } catch (e) { setReSid({ cargando: false, error: (e as Error).message }); }
  };
  const d = p.geo?.estado === "ok" ? p.geo.datos : undefined;
  return (
    <div className="panel-ranking panel-conc">
      <div className="cab-pet"><b><Pickaxe size={17} /> Concesión</b><button onClick={p.onCerrar} aria-label="Cerrar"><X size={16} /></button></div>
      {p.titular && !form && (
        <ListaTitular titular={p.titular} elegida={c?.codigo ?? null}
          onElegir={(cod) => { desdeLista.current = true; p.onElegirDeTitular(cod); }}
          onQuitar={p.onQuitarTitular} onEncuadrar={p.onEncuadrarTitular} onCsv={p.onCsvTitular} />
      )}
      {form ? (
        <FormCoordenadas onCancelar={() => setForm(false)} onDibujar={async (d) => { await p.onManual(d); setForm(false); }} />
      ) : (
        <button className="enlace btn-coord" onClick={() => setForm(true)}><PenLine size={13} /> {c ? "Otra concesión por coordenadas UTM" : "Ingresar una concesión por coordenadas UTM"}</button>
      )}
      {form ? null : !c ? (
        <p className="explica">
          Escribe en la caja de búsqueda el <b>código</b> (p. ej. 010126607), el <b>nombre</b> de una concesión o el de su <b>titular</b>{" "}
          (p. ej. TWYFORD: aparecen todas las de esa empresa). Su borde se verá en el mapa y, si lo pides al generar, en las láminas
          y el informe PDF.
        </p>
      ) : (
        <div className="item-conc" ref={tarjeta}>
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
          <small className="tenue">{c.fuente} · {c.manual ? "ingresada" : "consultado"} {c.consultado}{c.actualizado_ingemmet ? ` · INGEMMET actualizó ${c.actualizado_ingemmet}` : ""}</small>
          {c.manual && c.vertices && (
            <details className="vert-conc"><summary>{c.vertices.length} vértices UTM {c.datum} zona {c.zona} S</summary>
              <table className="tabla-geo"><tbody>{c.vertices.map(([e, n], i) => (
                <tr key={i}><td>{i + 1}</td><td className="mono">{e.toFixed(0)}</td><td className="mono">{n.toFixed(0)}</td></tr>))}</tbody></table>
            </details>
          )}
          <div className="fila-exp">
            <button onClick={p.onEncuadrar}><MapPin size={14} /> Ver en el mapa</button>
            <button className="btn-3d" onClick={p.onVer3D}><Box size={14} /> Ver en 3D</button>
            <button className="btn-perfil" onClick={p.onPerfil}><Spline size={14} /> Perfil geológico</button>
            <button className={p.enCarpetas.length ? "btn-carpeta on" : "btn-carpeta"} onClick={p.onGuardarCarpeta}
              title={p.enCarpetas.length ? `Guardada en: ${p.enCarpetas.join(", ")}` : "Guardar en una carpeta ★ (ficha, borde, análisis y adjuntos)"}>
              <Star size={14} /> {p.enCarpetas.length ? `En carpeta${p.enCarpetas.length > 1 ? "s" : ""}: ${p.enCarpetas.join(", ")}` : "Guardar en carpeta"}
            </button>
          </div>
          <div className="analizar-conc">
            <button className="primario" disabled={p.analizando} onClick={() => p.onAnalizar(true)}><Scan size={14} /> Analizar la concesión <small>geología + Sentinel-2</small></button>
            <button disabled={p.analizando} onClick={() => p.onAnalizar(false)}>Solo geología <small>sin créditos</small></button>
            {!c.manual && <button onClick={p.onActualizar} disabled={p.actualizando}><RefreshCw size={14} className={p.actualizando ? "gira" : ""} /> {p.actualizando ? "Consultando…" : "Actualizar"}</button>}
            {deSid && <button onClick={() => void reconsultarSid()} disabled={!!reSid?.cargando}>
              <RefreshCw size={14} className={reSid?.cargando ? "gira" : ""} /> {reSid?.cargando ? `Consultando SIDEMCAT… ${esperaSid(segRe)}` : "Volver a consultar SIDEMCAT"}</button>}
            <button onClick={p.onQuitar}><Trash2 size={14} /> Quitar</button>
          </div>

          {reSid?.error && <small className="nota alerta">{reSid.error}</small>}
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
