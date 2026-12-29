// PERFIL GEOLÓGICO A–A' (28/12/2026, pedido del usuario: «en la zona de petitorio o concesión puedas realizar un perfil
// geológico… en base al perfil que yo desee… ten en cuenta rumbo y buzamiento aparente: las sedimentarias y las
// metamórficas se basan en eso; las plutónicas no tanto, tienen forma irregular que poco a poco se mete en la roca»).
// El usuario traza A–A' en el mapa (o pide la línea sugerida: perpendicular al rumbo medio de las capas cercanas); el
// servidor arma la sección (backend/perfil.py, método de PerfilGeo) y aquí se ve con su leyenda, fallas y medidas
// usadas. «Lámina A3» la baja con ubicación, datos y cajetín; la misma lámina va en el informe si la línea pasa por el
// área analizada (Laminas.tsx, tipo «perfil»).
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowLeftRight, Download, Loader2, Maximize2, Minus, PenLine, Plus, RefreshCw, Spline, Wand2, X } from "lucide-react";
import { api, type ConcesionElegida, type DatosPerfil, type ItemLeyendaPerfil, type ResultadoPerfil } from "./api";
import { celdaEn, distanciaKm, utm } from "./geo";
import { datosCajetin } from "./Laminas";

export interface AjustesPerfil { ev: number; profundidad: number | null; corredor: number }
export const AJUSTES_PERFIL: AjustesPerfil = { ev: 1, profundidad: null, corredor: 1500 };
const CLAVE_PERFILES = "prospector-rmi:perfiles";
interface Guardado { linea: number[][]; ajustes: AjustesPerfil; fecha: string }

/** línea y ajustes guardados de un área («c:<código>» de la concesión o «libre») */
export function perfilGuardado(clave: string): Guardado | null {
  try { return (JSON.parse(localStorage.getItem(CLAVE_PERFILES) || "{}") as Record<string, Guardado>)[clave] ?? null; } catch { return null; }
}
export function guardarPerfil(clave: string, linea: number[][], ajustes: AjustesPerfil) {
  try {
    const t = JSON.parse(localStorage.getItem(CLAVE_PERFILES) || "{}") as Record<string, Guardado>;
    t[clave] = { linea, ajustes, fecha: new Date().toISOString() };
    for (const k of Object.keys(t).sort((a, b) => t[b].fecha.localeCompare(t[a].fecha)).slice(30)) delete t[k];   // 30 áreas
    localStorage.setItem(CLAVE_PERFILES, JSON.stringify(t));
  } catch { /* sin espacio: solo se pierde la línea guardada */ }
}

/** largo (m) y azimut (°) de A a A' */
export function medidaLinea(l: number[][]): { m: number; az: number } {
  const [[lo1, la1], [lo2, la2]] = l;
  const r = Math.PI / 180;
  const y = Math.sin((lo2 - lo1) * r) * Math.cos(la2 * r);
  const x = Math.cos(la1 * r) * Math.sin(la2 * r) - Math.sin(la1 * r) * Math.cos(la2 * r) * Math.cos((lo2 - lo1) * r);
  return { m: distanciaKm(la1, lo1, la2, lo2) * 1000, az: (Math.atan2(y, x) / r + 360) % 360 };
}
const CARD = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"];
const cardinal = (az: number) => CARD[Math.round(az / 45) % 8];

/** ¿la línea pasa por el recuadro (con ~1 km de margen)? Solo entonces su lámina va en el informe de esa área. */
export function lineaEnArea(l: number[][] | null | undefined, b: { sur: number; oeste: number; norte: number; este: number }): boolean {
  if (!l || l.length < 2) return false;
  const m = 0.01;
  for (let i = 0; i <= 50; i++) {
    const t = i / 50, lon = l[0][0] + (l[1][0] - l[0][0]) * t, lat = l[0][1] + (l[1][1] - l[0][1]) * t;
    if (lon >= b.oeste - m && lon <= b.este + m && lat >= b.sur - m && lat <= b.norte + m) return true;
  }
  return false;
}

const clave = (l: number[][], a: AjustesPerfil, conc: string) =>
  JSON.stringify([l.map(([x, y]) => [x.toFixed(6), y.toFixed(6)]), a.ev, a.profundidad, a.corredor, conc]);
/** perfiles ya calculados en esta sesión (cerrar y abrir el panel no repite el pedido) */
const HECHOS = new Map<string, ResultadoPerfil>();

const n0 = (x: number) => Math.round(x).toLocaleString("es-PE");
const km = (m: number) => (m >= 1000 ? `${(m / 1000).toLocaleString("es-PE", { maximumFractionDigits: 2 })} km` : `${Math.round(m)} m`);
const utmTxt = ([lon, lat]: number[]) => { const u = utm(lat, lon); return `${u.zona}S ${Math.round(u.este)} ${Math.round(u.norte)}`; };
const az3 = (x: number) => String(Math.round(x) % 360).padStart(3, "0");

export default function PerfilGeologico(p: {
  /** 0, 1 o 2 puntos [lon, lat] (A y A') */
  linea: number[][];
  ajustes: AjustesPerfil;
  onAjustes: (a: AjustesPerfil) => void;
  concesion: ConcesionElegida | null;
  /** esperando el toque del punto A o del A' en el mapa */
  trazando: "A" | "B" | null;
  onTrazar: () => void;
  onCancelarTrazo: () => void;
  onLinea: (l: number[][]) => void;
  /** datos del perfil para el mapa (medidas usadas); null = sin perfil */
  onResultado: (d: DatosPerfil | null) => void;
  puntoRuta?: { lat: number; lon: number; nombre: string } | null;
  materiaId: string;
  materiaNombre: string;
  /** guarda la lámina (en la carpeta de la cuadrícula si la tiene, o en Descargas) */
  guardar: (b: Blob, nombre: string, codigo: string) => Promise<void>;
  onCerrar: () => void;
}) {
  const { linea, ajustes, concesion: conc } = p;
  const completa = linea.length === 2;
  const k = completa ? clave(linea, ajustes, conc?.codigo ?? "") : "";
  const [res, setRes] = useState<ResultadoPerfil | null>(() => (k ? HECHOS.get(k) ?? null : null));
  const [estado, setEstado] = useState<"" | "cargando" | "error">("");
  const [error, setError] = useState("");
  const [t0, setT0] = useState(0);
  const [seg, setSeg] = useState(0);
  const [intento, setIntento] = useState(0);
  const pedido = useRef(0);
  const alResultado = useRef(p.onResultado);
  alResultado.current = p.onResultado;
  const ruta = useRef(p.puntoRuta);
  ruta.current = p.puntoRuta;
  const [sug, setSug] = useState<{ cargando: boolean; texto?: string; error?: string } | null>(null);
  const [lam, setLam] = useState<{ cargando: boolean; error?: string; ok?: boolean } | null>(null);
  const [ampliar, setAmpliar] = useState(false);

  // pedir el perfil al servidor; 600 ms de espera: si el usuario cambia varios ajustes seguidos, sale un solo pedido
  useEffect(() => {
    const n = ++pedido.current;
    if (!k) { setRes(null); setEstado(""); alResultado.current(null); return; }
    const hecho = HECHOS.get(k);
    if (hecho) { setRes(hecho); setEstado(""); alResultado.current(hecho.datos); return; }
    setEstado("cargando");
    setError("");
    setT0(Date.now());
    setSeg(0);
    const t = window.setTimeout(() => {
      api.perfil({ linea, ev: ajustes.ev, profundidad: ajustes.profundidad, corredor: ajustes.corredor, letra: "A",
        concesion: conc ? { codigo: conc.codigo, nombre: conc.nombre, geometria: conc.geometria } : null,
        punto_ruta: ruta.current ?? null })
        .then((r) => {
          if (n !== pedido.current) return;
          if (!r.datos.fallo) HECHOS.set(k, r);       // con INGEMMET a medias no se guarda: el próximo pedido reintenta
          setRes(r);
          setEstado("");
          alResultado.current(r.datos);
        })
        .catch((e) => {
          if (n !== pedido.current) return;
          setEstado("error");
          setError((e as Error).message);
        });
    }, 600);
    return () => window.clearTimeout(t);
  }, [k, intento]);
  useEffect(() => {
    if (estado !== "cargando") return;
    const id = window.setInterval(() => setSeg(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => window.clearInterval(id);
  }, [estado, t0]);
  useEffect(() => { setLam(null); }, [k]);

  const reintentar = () => { if (k) HECHOS.delete(k); setIntento((i) => i + 1); };

  async function sugerir() {
    if (!conc) return;
    setSug({ cargando: true });
    try {
      const r = await api.perfilSugerir(conc.geometria);
      p.onLinea(r.linea);
      setSug({ cargando: false, texto: `Línea sugerida (${km(r.longitud_m)}): ${r.motivo}.` });
    } catch (e) {
      setSug({ cargando: false, error: (e as Error).message });
    }
  }

  async function bajarLamina(formato: "pdf" | "png") {
    if (!completa) return;
    setLam({ cargando: true });
    try {
      const c = celdaEn((linea[0][1] + linea[1][1]) / 2, (linea[0][0] + linea[1][0]) / 2, "25K");
      const q: Record<string, unknown> = {
        tipo: "perfil", ...datosCajetin(p.materiaId, p.materiaNombre), material: p.materiaId,
        celda: { codigo: c.codigo, sur: c.sur, oeste: c.oeste, norte: c.norte, este: c.este },
        subtitulo: conc ? `Concesión ${conc.nombre}` : `Cuadrícula ${c.codigo}`, titulo: conc?.nombre ?? "",
        perfil: { linea, ev: ajustes.ev, profundidad: ajustes.profundidad, corredor: ajustes.corredor, letra: "A",
          concesion: conc ? { codigo: conc.codigo, nombre: conc.nombre, geometria: conc.geometria } : null },
        punto_ruta: p.puntoRuta ?? null,
      };
      const png = await api.lamina(q);
      const nombre = `Perfil_A-A_${(conc?.nombre ?? c.codigo).replace(/[^\w-]+/g, "_")}`;
      if (formato === "png") await p.guardar(png, `${nombre}.png`, c.codigo);
      else {
        const url = await new Promise<string>((ok, mal) => {
          const fr = new FileReader();
          fr.onload = () => ok(String(fr.result));
          fr.onerror = () => mal(new Error("No se pudo leer la lámina."));
          fr.readAsDataURL(png);
        });
        await p.guardar(await api.pdf([url], "Perfil geológico A–A'"), `${nombre}.pdf`, c.codigo);
      }
      setLam({ cargando: false, ok: true });
    } catch (e) {
      setLam({ cargando: false, error: (e as Error).message });
    }
  }

  const med = completa ? medidaLinea(linea) : null;
  const d = res?.datos;
  return (
    <div className="panel-ranking panel-perfil">
      <div className="cab-pet"><b><Spline size={17} /> Perfil geológico A–A'</b><button onClick={p.onCerrar} aria-label="Cerrar"><X size={16} /></button></div>
      {conc && <small className="tenue">{conc.manual && /petitorio/i.test(conc.estado) ? "Petitorio" : "Concesión"} {conc.nombre}</small>}
      {p.trazando ? (
        <div className="explica trazo-perfil">
          <span><b>{p.trazando === "A" ? "Toca en el mapa el punto A (inicio)" : "Ahora toca el punto A' (fin)"}</b></span>
          <button onClick={p.onCancelarTrazo}>Cancelar</button>
        </div>
      ) : !completa ? (
        <p className="explica">
          Traza la línea del corte: toca en el mapa el punto <b>A</b> y luego <b>A'</b>. Conviene cortar las capas en ángulo
          recto (perpendicular al rumbo) para ver sus buzamientos reales. El corte usa la carta geológica, las medidas de rumbo y
          buzamiento, las fallas y los pliegues de INGEMMET y el relieve (Copernicus 30 m).
        </p>
      ) : med && (
        <small className="mono linea-perfil">A {utmTxt(linea[0])} → A' {utmTxt(linea[1])} · {km(med.m)} · {cardinal(med.az)} ({az3(med.az)}°)</small>
      )}
      <div className="fila-perfil">
        <button className={!completa && !p.trazando ? "primario" : ""} onClick={p.onTrazar} disabled={!!p.trazando}>
          <PenLine size={14} /> {completa ? "Trazar otra línea" : "Trazar en el mapa"}
        </button>
        {conc && (
          <button onClick={() => void sugerir()} disabled={!!sug?.cargando || !!p.trazando} title="Perpendicular al rumbo medio de las capas cercanas">
            {sug?.cargando ? <Loader2 size={14} className="gira" /> : <Wand2 size={14} />} Sugerir línea
          </button>
        )}
        {completa && <button onClick={() => p.onLinea([linea[1], linea[0]])} disabled={!!p.trazando}><ArrowLeftRight size={14} /> Invertir A–A'</button>}
      </div>
      {sug?.texto && <small className="nota">{sug.texto}</small>}
      {sug?.error && <small className="nota alerta">{sug.error}</small>}
      {completa && (
        <div className="ajustes-perfil">
          <label><span>Exageración vertical</span>
            <span className="chips-perfil">
              {[1, 2, 3, 5].map((v) => (
                <button key={v} className={ajustes.ev === v ? "activo" : ""} onClick={() => p.onAjustes({ ...ajustes, ev: v })}>×{v}</button>
              ))}
            </span>
          </label>
          <label><span>Profundidad bajo la cota más baja</span>
            <select value={ajustes.profundidad ?? ""} onChange={(e) => p.onAjustes({ ...ajustes, profundidad: e.target.value ? Number(e.target.value) : null })}>
              <option value="">Automática</option>
              {[250, 500, 1000, 2000, 3000].map((v) => <option key={v} value={v}>{n0(v)} m</option>)}
            </select>
          </label>
          <label><span>Medidas a proyectar</span>
            <select value={ajustes.corredor} onChange={(e) => p.onAjustes({ ...ajustes, corredor: Number(e.target.value) })}>
              {[500, 1000, 1500, 3000].map((v) => <option key={v} value={v}>hasta {km(v)} de la línea</option>)}
            </select>
          </label>
        </div>
      )}
      {estado === "cargando" && (
        <p className="nota"><Loader2 size={13} className="gira" /> Armando el perfil… {seg} s
          {seg >= 20 ? " · la primera vez en una zona nueva el servidor descarga el relieve (≈ 40 MB): puede tardar 1–2 min" : ""}</p>
      )}
      {estado === "error" && (
        <p className="nota alerta">{error} <button className="enlace" onClick={reintentar}>Volver a intentar</button></p>
      )}
      {res && d && (
        <>
          <button className={`img-perfil${estado === "cargando" ? " viejo" : ""}`} onClick={() => setAmpliar(true)} aria-label="Ampliar el perfil">
            <img src={res.imagen} alt="Perfil geológico A–A'" />
            <span><Maximize2 size={13} /> Ampliar</span>
          </button>
          <div className="kpi-perfil">
            <span><small>Longitud</small><b className="mono">{km(d.longitud_m)}</b></span>
            <span><small>Azimut A → A'</small><b className="mono">{d.azimut_txt}</b></span>
            <span><small>Cotas</small><b className="mono">{n0(d.cota_min)}–{n0(d.cota_max)} m</b></span>
            <span><small>Escala</small><b className="mono">H 1:{n0(d.escala_h)}</b><b className="mono">V 1:{n0(d.escala_v)}</b></span>
          </div>
          <small className="tenue">
            Carta {d.carta} · medidas: {d.n_medidas.directas} directas, {d.n_medidas.misma_unidad} de la misma unidad, {d.n_medidas.ejes} de ejes de pliegue
            {d.concesion ? ` · tramo dentro de ${d.concesion.nombre}` : ""}
            {d.punto_ruta ? ` · punto de la ruta a ${km(d.punto_ruta.posicion_m)} de A` : ""}
          </small>
          {d.avisos.length > 0 && <ul className="avisos-perfil">{d.avisos.map((a, i) => <li key={i}>{a}</li>)}</ul>}
          {d.fallo && <button onClick={reintentar}><RefreshCw size={14} /> Volver a consultar INGEMMET</button>}
          <details className="plegable" open>
            <summary><b>Leyenda</b></summary>
            <ul className="ley-perfil">
              {d.leyenda.map((it, i) => (
                <li key={i}><Muestra it={it} /><span>{it.texto}{it.sub && <small>{it.sub}</small>}</span></li>
              ))}
            </ul>
          </details>
          {d.fallas.length > 0 && (
            <details className="plegable">
              <summary><b>Fallas que corta ({d.fallas.length})</b></summary>
              <ul className="fallas-perfil">
                {d.fallas.map((f) => (
                  <li key={f.n}>
                    <span><b>{f.etiqueta}</b> {f.tipo} ({f.certeza}): {f.buz}° al {f.dir}, aparente {Math.abs(f.aparente)}° · a {km(f.posicion_m)} de A</span>
                    <small>{f.criterio}{f.sistema ? ` · ${f.sistema}` : ""}</small>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {d.medidas.length > 0 && (
            <details className="plegable">
              <summary><b>Medidas de rumbo y buzamiento usadas ({d.medidas.length})</b></summary>
              <table className="tabla-geo tabla-perfil">
                <thead><tr><th>N.º</th><th>Unidad · proyección</th><th>Rumbo/buz.</th><th>Aparente</th><th>En el perfil</th></tr></thead>
                <tbody>
                  {d.medidas.map((m) => (
                    <tr key={m.n} className={m.origen === "misma" ? "tenue" : ""}>
                      <td>{m.n}</td>
                      <td>{m.unidad || "—"}<small>{m.proyeccion}</small></td>
                      <td className="mono">{az3(m.rumbo)}°/{m.buz}° {m.dir}</td>
                      <td className="mono">{Math.abs(m.aparente)}° → {m.aparente < 0 ? "A" : "A'"}{m.invertido ? " *" : ""}</td>
                      <td className="mono">{km(m.posicion_m)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <small className="tenue">Los números se ven en el mapa sobre cada medida. * = capa invertida. En gris: medida de la misma unidad en otro punto.</small>
            </details>
          )}
          <small className="nota">
            Construcción preliminar (método de PerfilGeo): las capas sedimentarias y metamórficas se prolongan con su buzamiento
            aparente, tan δa = tan δ · |cos(dirección de buzamiento − azimut del perfil)|, como pliegue similar; las fallas, como
            planos; los intrusivos, como cuerpos de borde irregular que se ensanchan en profundidad, con aureola de contacto.
            Verificar en campo.
          </small>
          <div className="fila-perfil">
            <button className="primario" onClick={() => void bajarLamina("pdf")} disabled={!!lam?.cargando || estado === "cargando"}>
              {lam?.cargando ? <Loader2 size={14} className="gira" /> : <Download size={14} />} Lámina A3 (PDF)
            </button>
            <button onClick={() => void bajarLamina("png")} disabled={!!lam?.cargando || estado === "cargando"}>PNG</button>
          </div>
          {lam?.error && <small className="nota alerta">{lam.error}</small>}
          {lam?.ok && <small className="nota">Lámina guardada. También va en el informe de la cuadrícula o de la concesión si la línea pasa por esa área.</small>}
        </>
      )}
      {ampliar && res && createPortal(<Ampliado src={res.imagen} onCerrar={() => setAmpliar(false)} />, document.body)}
    </div>
  );
}

/** muestra de la leyenda: la trama real (PNG del servidor) en las unidades; símbolos simples en lo demás */
function Muestra({ it }: { it: ItemLeyendaPerfil }) {
  if (it.muestra) return <img className="m-perfil" src={it.muestra} alt="" />;
  return <i className={`m-perfil m-${it.forma}${it.forma === "falla" && it.certeza !== "observada" ? " m-disc" : ""}`}
    style={it.forma === "unidad" && it.rgb ? { background: it.rgb } : undefined} />;
}

/** el corte a pantalla completa, con acercar/alejar (en el celular se desliza con el dedo) */
function Ampliado({ src, onCerrar }: { src: string; onCerrar: () => void }) {
  const niveles = [0, 1, 1.5, 2];                 // 0 = ajustado al ancho; luego veces el tamaño real
  const [i, setI] = useState(0);
  const [nat, setNat] = useState(0);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onCerrar(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onCerrar]);
  const z = niveles[i];
  return (
    <div className="perfil-ampliado" role="dialog" aria-label="Perfil geológico ampliado">
      <div className="barra-ampliado">
        <b><Spline size={16} /> Perfil geológico A–A'</b>
        <span className="zoom-ampliado">
          <button onClick={() => setI((x) => Math.max(x - 1, 0))} disabled={i === 0} aria-label="Alejar"><Minus size={16} /></button>
          <span className="mono">{z ? `${Math.round(z * 100)} %` : "Ajustado"}</span>
          <button onClick={() => setI((x) => Math.min(x + 1, niveles.length - 1))} disabled={i === niveles.length - 1} aria-label="Acercar"><Plus size={16} /></button>
        </span>
        <button onClick={onCerrar} aria-label="Cerrar"><X size={18} /></button>
      </div>
      <div className="lienzo-ampliado">
        <img src={src} alt="Perfil geológico A–A'" onLoad={(e) => setNat((e.target as HTMLImageElement).naturalWidth)}
          style={z && nat ? { width: nat * z, maxWidth: "none" } : { width: "100%" }} />
      </div>
    </div>
  );
}
