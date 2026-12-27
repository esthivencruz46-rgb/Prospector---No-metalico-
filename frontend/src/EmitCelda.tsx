// EMIT de la NASA en la cuadrícula (26/12/2026, pedido del usuario: «minerales con EMIT para dolomita y caliza»;
// 27/12/2026: mapa de minerales por píxel con su cuenta de Earthdata, «todo online, sin descargar»).
// GET /emit/cobertura (catálogo público CMR): cuántas tomas hay, la más despejada, % de la cuadrícula que cubre cada una.
// POST /emit/minerales: el servidor lee POR PARTES (~8 MB, no el archivo de ~45 MB) la toma elegida, UNA vez (queda
// guardada para las vecinas), y devuelve dos capas (grupo 1 ≈ 1 µm: hierro y ferromagnesianos; grupo 2 ≈ 2 µm:
// carbonatos, arcillas, sulfatos) + % y ha de cada clase. Con `poligono` (concesión o petitorio de cualquier estado) las
// cifras son solo de adentro y la imagen queda transparente fuera; con `zonas`, % de cada mineral por UNIDAD geológica.
// La capa elegida va al mapa con `onCapa` (pane «emit» de Mapa, z 392); el resultado va a las láminas con `onResultado`.
import { useEffect, useRef, useState } from "react";
import { Orbit, Layers } from "lucide-react";
import { API_URL, pedirCrudo, textoDetalle } from "./api";

interface Toma { fecha_utc: string; nubes: number | null; titulo: string; mb: number; cubre_pct?: number | null; vista_previa?: string; nc?: string }
interface Cobertura {
  n_tomas: number; n_despejadas: number; mejor: Toma | null; ultima: Toma | null; tomas: Toma[]; earthdata_search: string; nota: string;
  con_cuenta?: boolean; token_vence?: string | null; token_vencido?: boolean;
}
export interface ClaseEmit { clave: string; nombre: string; color: string; pct: number; ha: number }
export interface UnidadEmit {
  unidad: string; clase: string; ha: number; ha_con_dato: number;
  g1: ClaseEmit[]; g2: ClaseEmit[]; g1_sin_deteccion_pct: number; g2_sin_deteccion_pct: number;
}
export interface MineralesEmit {
  titulo: string; fecha_utc: string; nubes_escena: number | null; cubre_pct: number; bbox: [number, number, number, number];
  area: "poligono" | "recuadro"; ha_area: number; pixel_ha: number;
  capas: { g1: string; g2: string }; clases: Record<string, ClaseEmit[] | number>; espectros: Record<string, { nombre: string; clase: string; pct: number }[]>;
  unidades: UnidadEmit[]; mb_leidos: number; desde_copia: boolean; segundos: number; nota: string;
  /** (lo agrega la app) área + polígono + zonas con que se pidió: si cambian, el resultado ya no vale */
  claveArea: string;
}
export interface CapaEmit { url: string; bbox: [number, number, number, number]; opacidad: number }
export interface ZonaEmit { id: string; unidad: string; clase: string; geometria: unknown }

const cache = new Map<string, Cobertura>();
const cacheMin = new Map<string, MineralesEmit>();
const fecha = (t: string) => t.slice(0, 10).split("-").reverse().join("/");
const CLAVE_OPAC = "prospector-rmi:emit-opacidad";
const num = (v: number, d = 1) => v.toLocaleString("es-PE", { maximumFractionDigits: d });
const COLOR_CLASE: Record<string, string> = { A: "#dc2626", B: "#f59e0b", C: "#facc15" };
/** huella corta (FNV-1a) del polígono y las zonas, para la caché */
function huella(t: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < t.length; i++) { h ^= t.charCodeAt(i); h = Math.imul(h, 0x01000193); }
  return (h >>> 0).toString(36);
}
export const nombreCorto = (n: string) => n.split(" (")[0];

/** clases que interesan (o que estorban) según la materia prima elegida */
export function enfoqueEmit(materia: string): { buscar: string[]; ensucia: string[]; texto: string; grupo: "g1" | "g2" } {
  if (materia === "dolomita") return { buscar: ["dolomita", "cal_dol"], ensucia: ["hematita", "goetita", "illita", "esmectita"], texto: "la dolomita (rosado) y la calcita + dolomita (lila)", grupo: "g2" };
  if (materia === "caliza") return { buscar: ["calcita", "cal_dol"], ensucia: ["hematita", "goetita", "dolomita", "esmectita"], texto: "la calcita (verde) y la calcita + dolomita (lila)", grupo: "g2" };
  if (materia.startsWith("feldespato")) return { buscar: ["feldespato"], ensucia: ["hematita", "goetita", "fe2_mafico", "fe2_clorita", "magnetita"], texto: "lo que ensucia al feldespato: hierro y ferromagnesianos", grupo: "g1" };
  return { buscar: [], ensucia: ["hematita", "goetita", "jarosita", "caolinita", "illita", "esmectita"], texto: "lo que ensucia a la arena: óxidos de hierro y arcillas (el cuarzo no se ve en este rango)", grupo: "g1" };
}

export default function EmitCelda({ sur, oeste, norte, este, materia, poligono, zonas, inicial, onCapa, onResultado }: {
  sur: number; oeste: number; norte: number; este: number; materia: string;
  /** anillo [[lon, lat]…] de la concesión / petitorio analizado: cifras solo dentro */
  poligono?: number[][] | null;
  /** zonas A/B/C de la geología: % de cada mineral por unidad */
  zonas?: ZonaEmit[];
  /** resultado que la app ya tenía (al volver a abrir la hoja no se pierde) */
  inicial?: MineralesEmit | null;
  onCapa: (c: CapaEmit | null) => void;
  onResultado?: (m: MineralesEmit | null) => void;
}) {
  const clave = [sur, oeste, norte, este].map((v) => v.toFixed(4)).join(",");
  const claveZonas = (zonas ?? []).map((z) => `${z.id}${z.clase}`).join(",");
  const clavePol = poligono && poligono.length >= 3 ? huella(JSON.stringify(poligono)) : "";
  const claveArea = `${clave}|${clavePol}|${huella(claveZonas)}`;
  const [d, setD] = useState<Cobertura | null>(cache.get(clave) ?? null);
  const [error, setError] = useState<string | null>(null);
  const [min, setMin] = useState<MineralesEmit | null>(() => (inicial && inicial.claveArea === claveArea ? inicial : null));
  const [cargando, setCargando] = useState<string | null>(null);   // título de la toma que se está leyendo
  const [seg, setSeg] = useState(0);
  const [errMin, setErrMin] = useState<string | null>(null);
  const [ver, setVer] = useState<"g1" | "g2" | null>(null);
  const [opac, setOpac] = useState(() => Number(localStorage.getItem(CLAVE_OPAC)) || 0.85);
  const onCapaRef = useRef(onCapa);
  onCapaRef.current = onCapa;
  const onResRef = useRef(onResultado);
  onResRef.current = onResultado;
  const datosRef = useRef({ poligono, zonas });
  datosRef.current = { poligono, zonas };
  const foco = enfoqueEmit(materia);

  useEffect(() => {
    if (cache.has(clave)) { setD(cache.get(clave)!); return; }
    let vivo = true;
    setD(null); setError(null);
    pedirCrudo(`${API_URL}/emit/cobertura?sur=${sur}&oeste=${oeste}&norte=${norte}&este=${este}`, undefined, 40000)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status === 424 ? "el catálogo de la NASA no respondió" : `error ${r.status}`))))
      .then((x: Cobertura) => { cache.set(clave, x); if (vivo) setD(x); })
      .catch((e) => { if (vivo) setError((e as Error).message); });
    return () => { vivo = false; };
  }, [clave]); // eslint-disable-line react-hooks/exhaustive-deps
  // otra área, otro polígono u otras zonas: el mapa de minerales anterior ya no vale
  useEffect(() => {
    setMin((m) => (m && m.claveArea === claveArea ? m : null));
    setErrMin(null); setCargando(null);
  }, [claveArea]);

  // la capa en el mapa sigue a la elección; al cambiar de cuadrícula o cerrar, se quita
  useEffect(() => {
    onCapaRef.current(min && ver ? { url: min.capas[ver], bbox: min.bbox, opacidad: opac } : null);
  }, [min, ver, opac]);
  useEffect(() => { onResRef.current?.(min); }, [min]);
  useEffect(() => () => onCapaRef.current(null), []);
  useEffect(() => {
    if (!cargando) return;
    setSeg(0);
    const t = window.setInterval(() => setSeg((s) => s + 1), 1000);
    return () => window.clearInterval(t);
  }, [cargando]);

  async function leer(t: Toma) {
    const k = `${claveArea}|${t.titulo}`;
    setErrMin(null);
    if (cacheMin.has(k)) { setMin(cacheMin.get(k)!); setVer((v) => v ?? foco.grupo); return; }
    setCargando(t.titulo);
    try {
      const { poligono: pol, zonas: zs } = datosRef.current;
      const cuerpo = {
        sur, oeste, norte, este, titulo: t.titulo,
        poligono: pol && pol.length >= 3 ? { type: "Polygon", coordinates: [pol] } : null,
        zonas: (zs ?? []).map((z) => ({ unidad: z.unidad, clase: z.clase, geometria: z.geometria })),
      };
      const r = await pedirCrudo(`${API_URL}/emit/minerales`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo),
      }, 240000);
      if (!r.ok) {
        const j = await r.json().catch(() => null) as { detail?: unknown } | null;
        throw new Error(textoDetalle(j?.detail, r.status));
      }
      const x: MineralesEmit = { ...(await r.json()), claveArea };
      cacheMin.set(k, x);
      setMin(x);
      setVer((v) => v ?? foco.grupo);
    } catch (e) {
      setErrMin((e as Error).message);
    } finally {
      setCargando(null);
    }
  }

  if (error) return <small className="nota emit-error">EMIT (NASA): {error}.</small>;
  if (!d) return null;
  const clases = (g: "g1" | "g2") => (min?.clases[g] as ClaseEmit[] | undefined) ?? [];
  const sinDet = (g: "g1" | "g2") => (min?.clases[`${g}_sin_deteccion_pct`] as number | undefined) ?? 0;
  const conCuenta = !!d.con_cuenta;
  const enConc = min?.area === "poligono";
  const gTabla = ver ?? foco.grupo;
  const tono = (clave: string) => (foco.buscar.includes(clave) ? "busca" : foco.ensucia.includes(clave) ? "ensucia" : "");
  return (
    <details className="plegable emit-celda">
      <summary>
        <b><Orbit size={14} /> EMIT · NASA (minerales a 60 m): {d.n_tomas} toma{d.n_tomas === 1 ? "" : "s"}</b>
        <small>{d.mejor ? `la más despejada ${fecha(d.mejor.fecha_utc)} (${d.mejor.nubes} % de nubes)` : "sin tomas sobre esta área"}
          {min ? ` · mapa de minerales del ${fecha(min.fecha_utc)}` : ""}</small>
      </summary>
      <small className="explica">EMIT es un espectrómetro de 285 bandas en la Estación Espacial: identifica por píxel de 60 m el mineral
        dominante en superficie por la forma de su absorción infrarroja. Aquí mira {foco.texto}.
        {clavePol ? " Las cifras se calculan solo dentro de la concesión." : ""}</small>

      {conCuenta && d.mejor && !min && !cargando && (
        <button className="primario emit-ver" onClick={() => void leer(d.mejor!)}>
          <Layers size={14} /> Ver minerales en el mapa ({fecha(d.mejor.fecha_utc)}{d.mejor.cubre_pct != null ? `, cubre ${num(d.mejor.cubre_pct, 0)} %` : ""})
        </button>
      )}
      {cargando && <small className="nota en-curso">Leyendo la toma de la NASA por partes (~8 MB; la primera vez ~20–60 s, luego queda guardada)… {seg} s</small>}
      {errMin && <small className="nota emit-error">{errMin}</small>}
      {!conCuenta && (
        <small className="nota">{d.token_vencido
          ? <>El token de Earthdata venció el {d.token_vence ? fecha(d.token_vence) : "—"}: genera uno nuevo en urs.earthdata.nasa.gov (Generate Token) y reemplázalo en el servidor.</>
          : <>El servidor no tiene la cuenta de Earthdata configurada (variable EARTHDATA_TOKEN): sin ella solo se ve el catálogo.</>}</small>
      )}

      {min && (
        <div className="emit-resultado">
          <div className="seg-emit" role="group" aria-label="Capa EMIT en el mapa">
            <button className={ver === "g2" ? "activo" : ""} onClick={() => setVer("g2")}>Carbonatos y arcillas</button>
            <button className={ver === "g1" ? "activo" : ""} onClick={() => setVer("g1")}>Hierro y ferromagnesianos</button>
            <button className={ver === null ? "activo" : ""} onClick={() => setVer(null)}>Quitar del mapa</button>
          </div>
          {ver && (
            <label className="opac-emit">Opacidad
              <input type="range" min={0.2} max={1} step={0.05} value={opac}
                onChange={(e) => { const v = Number(e.target.value); setOpac(v); localStorage.setItem(CLAVE_OPAC, String(v)); }} />
            </label>
          )}
          {enConc && <small className="nota">Solo dentro de la concesión: {num(min.ha_area, 0)} ha (cada píxel cuenta por la parte que cae dentro).</small>}
          {(["g2", "g1"] as const).filter((g) => !ver || g === ver).map((g) => (
            <div key={g} className="leyenda-emit">
              <small className="tit-emit">{g === "g2" ? "Carbonatos, arcillas, sulfatos (≈ 2 µm)" : "Hierro y ferromagnesianos (≈ 1 µm)"} · sin detección {num(sinDet(g))} %</small>
              <ul>
                {clases(g).filter((c) => c.pct >= 0.05).map((c) => (
                  <li key={c.clave} className={tono(c.clave)}>
                    <i style={{ background: c.color }} />
                    <span>{c.nombre}</span>
                    <b className="mono">{num(c.pct, 2)} %</b>
                    <small className="mono">{num(c.ha, 0)} ha</small>
                  </li>
                ))}
              </ul>
            </div>
          ))}

          {min.unidades?.length > 0 && (
            <div className="emit-unidades">
              <small className="tit-emit">Por unidad geológica · {gTabla === "g2" ? "carbonatos y arcillas" : "hierro y ferromagnesianos"} (% de la unidad con dato)</small>
              <table className="tabla-emit">
                <thead><tr><th>Unidad</th><th>ha</th><th>Minerales</th></tr></thead>
                <tbody>
                  {min.unidades.map((u) => {
                    const ms = u[gTabla].filter((c) => c.clave !== "vegetacion" && c.clave !== "otros").slice(0, 4);
                    const veg = u.g2.find((c) => c.clave === "vegetacion");
                    return (
                      <tr key={u.unidad}>
                        <td><i className="clase-emit" style={{ background: COLOR_CLASE[u.clase] ?? "#94a3b8" }}>{u.clase}</i> {u.unidad.replace(/^Grupo [^-]+ - /, "")}</td>
                        <td className="mono">{num(u.ha, 0)}</td>
                        <td>
                          {ms.length ? ms.map((c) => (
                            <span key={c.clave} className={`min-u ${tono(c.clave)}`}><i style={{ background: c.color }} />{nombreCorto(c.nombre)} <b className="mono">{num(c.pct, 1)} %</b></span>
                          )) : <span className="min-u vacio">sin detección</span>}
                          {gTabla === "g2" && veg && veg.pct >= 1 && <small className="veg-u">pasto seco {num(veg.pct, 0)} %</small>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <small className="nota">Toma {fecha(min.fecha_utc)} {min.fecha_utc.slice(11, 16)} UTC · nubes de la escena {min.nubes_escena ?? "—"} % ·
            cubre {num(min.cubre_pct, 0)} % {enConc ? "de la concesión" : "de la cuadrícula"} · {min.desde_copia ? "desde la copia del servidor (sin volver a la NASA)" : `leídos ${num(min.mb_leidos)} MB`}. {min.nota}</small>
          <details className="plegable">
            <summary><small>Espectros más frecuentes (biblioteca de la NASA)</small></summary>
            {(["g2", "g1"] as const).map((g) => (
              <ul key={g} className="lista-emit">
                {(min.espectros[g] ?? []).map((e) => <li key={e.nombre}><span className="mono">{e.nombre}</span><span>{num(e.pct, 2)} %</span></li>)}
              </ul>
            ))}
          </details>
        </div>
      )}

      {d.tomas.length > 0 && (
        <ul className="lista-emit">
          {d.tomas.map((t) => (
            <li key={t.fecha_utc}>
              <span className="mono">{fecha(t.fecha_utc)} {t.fecha_utc.slice(11, 16)} UTC</span>
              <span>{t.nubes != null ? `${t.nubes} % nubes` : "—"}{t.cubre_pct != null ? ` · cubre ${num(t.cubre_pct, 0)} %` : ""}</span>
              {conCuenta
                ? <button className="enlace" disabled={!!cargando} onClick={() => void leer(t)}>{min?.titulo === t.titulo ? "en el mapa" : "ver minerales"}</button>
                : t.vista_previa && <a href={t.vista_previa} target="_blank" rel="noreferrer">vista previa</a>}
            </li>
          ))}
        </ul>
      )}
      <small className="nota">{d.nota} Todas las tomas en <a href={d.earthdata_search} target="_blank" rel="noreferrer">Earthdata Search</a>.
        {conCuenta && d.token_vence ? ` El token de Earthdata vence el ${fecha(d.token_vence)}.` : ""}</small>
    </details>
  );
}
