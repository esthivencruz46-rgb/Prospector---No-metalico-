// FUENTES DE INFORMACIÓN (28/12/2026, pedido del usuario: «un botón que me permita ver de dónde proviene la
// información, es decir, ver boletines y que me aparezcan qué áreas estudian del Perú; así podré saber de qué fuente se
// alimentan, revisar y ver la posibilidad de agregar»). GET /fuentes (backend fuentes.py): índice COMPLETO de documentos
// de INGEMMET en GEOCATMIN (SERV_BOLETINES: cartas Serie A y Serie L 1:50 000, geología económica Serie B, PELIGROS
// geológicos Serie C e informes técnicos, Serie D y otras series) + los documentos de la biblioteca local (estudios «L»,
// tesis), cada uno con el área del Perú que estudia y lo que aporta a la app (cita en el ranking, lugares, figuras,
// columnas, química). En el mapa van sus áreas (Mapa.tsx, pane «fuentes»); tocar un área = los documentos que estudian
// ese punto, del más local al más regional.
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { ChevronUp, Crosshair, Download, ExternalLink, LibraryBig, MapPin, Scan, X } from "lucide-react";
import { API_URL, api, type FuenteDoc, type FuenteUso, type Fuentes as RespFuentes } from "./api";
import { puntoYPoligono, type Celda } from "./geo";
import type { FuenteEnMapa } from "./Mapa";
import Paginador, { usePaginas } from "./Paginador";

const MATERIA: Record<string, string> = {
  arena_silicea: "sílice", silice: "sílice", caliza: "caliza", dolomita: "dolomita", feldespato_k: "feldespato K", feldespato_na: "feldespato Na",
};
const RADIO_KM = 5;            // un informe técnico (un punto) estudia su entorno (~5 km, como la cobertura de evidencia_bib)

export const claveFuente = (d: FuenteDoc) => d.codigo ?? `${d.capa ?? "bib"}|${d.titulo}`;

type Ambito = "peru" | "celda" | "vista" | "punto";
type Estado = "todos" | "tengo" | "faltan";
type Orden = "local" | "reciente" | "uso" | "planta";
interface Region { o: number; s: number; e: number; n: number }

const sinTildes = (t: string) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

function* vertices(geom: { type: string; coordinates: unknown }): Generator<number[]> {
  const polis = (geom.type === "Polygon" ? [geom.coordinates] : geom.type === "MultiPolygon" ? geom.coordinates : []) as number[][][][];
  for (const pol of polis) for (const anillo of pol) for (const v of anillo) yield v;
}

/** ¿el documento estudia algo de la región (cuadrícula o vista)? */
function cruza(d: FuenteDoc, r: Region): boolean {
  if (d.nacional) return true;
  if (d.punto) {
    const m = RADIO_KM / 111;
    const [la, lo] = d.punto;
    return la >= r.s - m && la <= r.n + m && lo >= r.o - m && lo <= r.e + m;
  }
  if (!d.geom || !d.bbox) return false;
  const [o, s, e, n] = d.bbox;
  if (e < r.o || o > r.e || n < r.s || s > r.n) return false;
  for (const [x, y] of vertices(d.geom)) if (x >= r.o && x <= r.e && y >= r.s && y <= r.n) return true;
  const ps: [number, number][] = [[(r.s + r.n) / 2, (r.o + r.e) / 2], [r.s, r.o], [r.s, r.e], [r.n, r.o], [r.n, r.e]];
  return ps.some(([la, lo]) => puntoYPoligono(la, lo, d.geom!).dentro);
}

/** ¿el documento estudia ese punto? */
function enPunto(d: FuenteDoc, lat: number, lon: number): boolean {
  if (d.nacional) return true;
  if (d.punto) {
    const kx = 111.32 * Math.cos(lat * Math.PI / 180);
    return Math.hypot((d.punto[1] - lon) * kx, (d.punto[0] - lat) * 111.32) <= RADIO_KM;
  }
  if (!d.geom || !d.bbox) return false;
  const [o, s, e, n] = d.bbox;
  if (lon < o || lon > e || lat < s || lat > n) return false;
  return puntoYPoligono(lat, lon, d.geom).dentro;
}

const pesoUso = (u: FuenteUso | null) => !u ? 0
  : u.cuadriculas_cita * 3 + u.cuadriculas_mencion + 2 * (u.lugares + u.figuras + u.columnas + u.quimica) + (u.supermaduras ? 5 : 0);
/** tamaño del área para ordenar «más local primero»: los puntos primero, todo el Perú al final */
const tamano = (d: FuenteDoc) => d.nacional ? 2e9 : d.punto ? 0 : d.km2 ?? 1e9;

const mil = (n: number) => n.toLocaleString("es-PE");

function textoArea(d: FuenteDoc): string {
  if (d.nacional) return "todo el Perú";
  if (d.punto) return d.area ?? "un punto";
  const xs: string[] = [];
  if (d.km2 != null && d.geom) xs.push(d.km2 >= 1 ? `${mil(d.km2)} km²` : "menos de 1 km²");
  if (d.hojas?.length) xs.push(`hoja${d.hojas.length > 1 ? "s" : ""} ${d.hojas.slice(0, 6).join(", ")}${d.hojas.length > 6 ? ` y ${d.hojas.length - 6} más` : ""}`);
  if (d.area) xs.push(d.area);
  return xs.join(" · ") || "sin área definida";
}

function textoUso(d: FuenteDoc): string | null {
  const u = d.uso;
  if (!u) return d.descargado ? "Leído: todavía no aporta citas, lugares, figuras ni química." : null;
  const xs: string[] = [];
  const n = (k: number, uno: string, varios: string) => { if (k) xs.push(`${mil(k)} ${k === 1 ? uno : varios}`); };
  if (u.cuadriculas_mencion) {
    xs.push(`aparece en ${mil(u.cuadriculas_mencion)} cuadrícula${u.cuadriculas_mencion === 1 ? "" : "s"} del ranking`
      + (u.cuadriculas_cita ? ` (cita principal en ${mil(u.cuadriculas_cita)})` : ""));
  } else n(u.cuadriculas_cita, "cuadrícula con su cita", "cuadrículas con su cita");
  n(u.lugares, "lugar citado", "lugares citados");
  n(u.figuras, "figura", "figuras");
  n(u.columnas, "columna estratigráfica", "columnas estratigráficas");
  n(u.quimica, "análisis químico", "análisis químicos");
  if (u.supermaduras) xs.push("informe de unidades supermaduras");
  const mats = [...new Set(u.materias.map((m) => MATERIA[m] ?? m))];
  return xs.length ? `Alimenta: ${xs.join(" · ")}${mats.length ? ` — ${mats.join(", ")}` : ""}` : null;
}

const OTRAS: [string, string][] = [
  ["Geología 1:50 000 y 1:100 000", "INGEMMET · GEOCATMIN (en la laptop, copia local)"],
  ["Catastro minero, áreas restringidas, comunidades", "INGEMMET · GEOCATMIN, en vivo"],
  ["Reporte de un derecho minero", "SIDEMCAT (INGEMMET), a pedido"],
  ["Imágenes Sentinel-2", "Copernicus (ESA) o el archivo público de AWS"],
  ["Minerales por píxel (EMIT)", "NASA · Earthdata"],
  ["Relieve y curvas de nivel", "Copernicus DEM GLO-30"],
  ["Cobertura del suelo", "Esri Sentinel-2 10 m · ESA WorldCover"],
  ["Rutas y vías", "OpenStreetMap (Valhalla, OSRM) · red vial del MTC"],
  ["Química de canteras", "Muestras de INGEMMET, tablas de los boletines y MRDS del USGS"],
  ["Límites y lugares", "geoBoundaries · INEI · OpenStreetMap"],
];

export default function Fuentes({ onCerrar, celda, punto, vista, onMapa, onSel, onVer }: {
  onCerrar: () => void;
  /** cuadrícula elegida o analizada */
  celda: Celda | null;
  /** punto tocado en el mapa (sobre un área); `clave` = documento puntual tocado; `n` cambia en cada toque */
  punto: { lat: number; lon: number; clave: string | null; n: number } | null;
  /** recuadro de la vista actual del mapa [[lon, lat]…] */
  vista: () => number[][] | null;
  onMapa: (fs: FuenteEnMapa[] | null) => void;
  onSel: (f: FuenteEnMapa | null) => void;
  onVer: (d: FuenteDoc) => void;
}) {
  const [datos, setDatos] = useState<RespFuentes | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ambito, setAmbito] = useState<Ambito>("peru");
  const [region, setRegion] = useState<Region | null>(null);
  const [estado, setEstado] = useState<Estado>("todos");
  const [orden, setOrden] = useState<Orden>("local");
  const [serie, setSerie] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [verMapa, setVerMapa] = useState(true);
  const [sel, setSel] = useState<string | null>(null);
  // la cuadrícula del filtro sigue a la elegida en el mapa; si se cierra su tarjeta, se queda la última
  const [ultimaCelda, setUltimaCelda] = useState<Celda | null>(celda);
  useEffect(() => { if (celda) setUltimaCelda(celda); }, [celda]);
  const celdaF = celda ?? ultimaCelda;
  // en el celular el panel tapa la mitad de abajo: «Ver en el mapa» lo pliega para que se vea el área
  const [plegado, setPlegado] = useState(false);
  // al tocar el mapa, el panel baja solo hasta la lista (en el celular quedaba debajo de las series y filtros)
  const refResumen = useRef<HTMLElement | null>(null);
  const [irLista, setIrLista] = useState(0);

  useEffect(() => {
    let vivo = true;
    api.fuentes().then((d) => { if (vivo) setDatos(d); }).catch((e) => { if (vivo) setError((e as Error).message); });
    return () => { vivo = false; };
  }, []);

  const color = useMemo(() => Object.fromEntries((datos?.series ?? []).map((s) => [s.id, s.color])), [datos]);
  const enMapa = (d: FuenteDoc): FuenteEnMapa => ({ clave: claveFuente(d), codigo: d.codigo, titulo: d.titulo, color: color[d.serie] ?? "#cbd5e1",
    descargado: d.descargado, km2: d.km2, geom: d.geom, punto: d.punto });

  // tocar un área en el mapa: los documentos que estudian ese punto (y el informe puntual tocado, elegido)
  useEffect(() => {
    if (!punto) return;
    setAmbito("punto");
    setOrden("local");
    setPlegado(false);
    setIrLista((x) => x + 1);
    if (punto.clave) setSel(punto.clave);
  }, [punto?.n]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (irLista && !plegado) refResumen.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [irLista, plegado, datos]);

  function elegirAmbito(a: Ambito) {
    if (a === "vista") {
      const v = vista();
      if (!v) return;
      setRegion({ o: Math.min(...v.map((x) => x[0])), e: Math.max(...v.map((x) => x[0])), s: Math.min(...v.map((x) => x[1])), n: Math.max(...v.map((x) => x[1])) });
    }
    setAmbito(a);
  }

  const lista = useMemo(() => {
    let xs = datos?.documentos ?? [];
    if (ambito === "celda" && celdaF) {
      const r = { o: celdaF.oeste, s: celdaF.sur, e: celdaF.este, n: celdaF.norte };
      xs = xs.filter((d) => cruza(d, r));
    } else if (ambito === "vista" && region) {
      xs = xs.filter((d) => cruza(d, region));
    } else if (ambito === "punto" && punto) {
      xs = xs.filter((d) => enPunto(d, punto.lat, punto.lon));
    }
    if (estado !== "todos") xs = xs.filter((d) => d.descargado === (estado === "tengo"));
    if (serie) xs = xs.filter((d) => d.serie === serie);
    const t = sinTildes(q.trim());
    if (t) {
      const ps = t.split(/\s+/);
      xs = xs.filter((d) => {
        const h = sinTildes([d.codigo, d.titulo, d.lugar, d.autor, d.tema, d.tipo, d.area, ...(d.hojas ?? [])].filter(Boolean).join(" "));
        return ps.every((p) => h.includes(p));
      });
    }
    const ys = [...xs];
    if (orden === "local") ys.sort((a, b) => tamano(a) - tamano(b));
    else if (orden === "reciente") ys.sort((a, b) => (b.anio ?? 0) - (a.anio ?? 0));
    else if (orden === "uso") ys.sort((a, b) => pesoUso(b.uso) - pesoUso(a.uso) || Number(b.descargado) - Number(a.descargado));
    else ys.sort((a, b) => (a.km_fabrica ?? 1e9) - (b.km_fabrica ?? 1e9));
    // el documento tocado en el mapa, primero
    if (sel) {
      const i = ys.findIndex((d) => claveFuente(d) === sel);
      if (i > 0) ys.unshift(...ys.splice(i, 1));
    }
    return ys;
  }, [datos, ambito, celdaF, region, punto, estado, serie, q, orden, sel]);
  const pag = usePaginas(lista);

  // áreas en el mapa (las del filtro) y el documento elegido
  useEffect(() => {
    onMapa(verMapa && datos ? lista.filter((d) => d.geom || d.punto).map(enMapa) : null);
  }, [lista, verMapa, datos]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const d = sel ? (datos?.documentos ?? []).find((x) => claveFuente(x) === sel) : null;
    onSel(d && (d.geom || d.punto) ? enMapa(d) : null);
  }, [sel, datos]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { onMapa(null); onSel(null); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const seg = <T extends string>(val: T, set: (v: T) => void, ops: [T, string][]) => (
    <div className="seg-rk seg-sm">{ops.map(([v, t]) => <button key={v} className={val === v ? "on" : ""} onClick={() => set(v)}>{t}</button>)}</div>
  );
  const opcionesLugar: [Ambito, string][] = [["peru", "Todo el Perú"]];
  if (celdaF) opcionesLugar.push(["celda", celdaF.escala === "CONC" ? (celdaF.nombre ? `Concesión ${celdaF.nombre}` : "La concesión") : `Cuadrícula ${celdaF.codigo}`]);
  opcionesLugar.push(["vista", "Vista del mapa"]);
  if (punto) opcionesLugar.push(["punto", "Punto tocado"]);
  const descargados = lista.filter((d) => d.descargado).length;
  const pdfLocal = !!datos?.biblioteca_en_vivo;
  const docSel = sel ? (datos?.documentos ?? []).find((x) => claveFuente(x) === sel) ?? null : null;

  if (plegado) {
    return (
      <div className="panel-ranking panel-fuentes plegado">
        <div className="cab-pet"><b><LibraryBig size={17} /> Fuentes de información</b><button onClick={onCerrar} aria-label="Cerrar"><X size={16} /></button></div>
        {docSel && <small className="tit-fuente"><b className="cod-fuente" style={{ "--c": color[docSel.serie] ?? "#cbd5e1" } as CSSProperties}>{docSel.codigo ?? "sin código"}</b> {docSel.titulo}</small>}
        <small className="explica">Toca un área en el mapa para ver qué documentos estudian ese lugar.</small>
        <button className="enlace" onClick={() => setPlegado(false)}><ChevronUp size={14} /> Ver la lista ({mil(lista.length)})</button>
      </div>
    );
  }

  return (
    <div className="panel-ranking panel-fuentes">
      <div className="cab-pet"><b><LibraryBig size={17} /> Fuentes de información</b><button onClick={onCerrar} aria-label="Cerrar"><X size={16} /></button></div>
      <small className="explica">
        De dónde sale lo que dice la app: los documentos de INGEMMET (índice de GEOCATMIN) y los de tu biblioteca, el área
        del Perú que estudia cada uno y qué aporta. Toca un área en el mapa para ver qué documentos estudian ese lugar.
      </small>
      {error && <p className="error-mp">No se pudo leer el índice de documentos: {error}</p>}
      {!datos && !error && <p className="explica">Cargando el índice de documentos…</p>}
      {datos && (
        <>
          <div className="series-fuentes">
            {datos.series.map((s) => (
              <button key={s.id} className={serie === s.id ? "on" : ""} style={{ "--c": s.color } as CSSProperties}
                onClick={() => setSerie(serie === s.id ? null : s.id)} title={serie === s.id ? "Mostrar todas las series" : `Solo ${s.nombre}`}>
                <i />{s.nombre}<em>{s.descargados}/{s.total}</em>
              </button>
            ))}
          </div>
          <div className="filtros-rk">
            <label>Lugar</label>{seg(ambito, elegirAmbito, opcionesLugar)}
            <label>Estado</label>{seg(estado, setEstado, [["todos", "Todos"], ["tengo", "En tu biblioteca"], ["faltan", "Por descargar"]])}
            <label>Orden</label>{seg(orden, setOrden, [["local", "Más local"], ["reciente", "Más reciente"], ["uso", "Más usados"], ["planta", "Cerca de la planta"]])}
          </div>
          <div className="busca-bib">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar en título, código, lugar o autor" />
            {q && <button className="enlace" onClick={() => setQ("")} aria-label="Borrar la búsqueda"><X size={14} /></button>}
          </div>
          <label className="casilla-fuentes"><input type="checkbox" checked={verMapa} onChange={(e) => setVerMapa(e.target.checked)} /> Ver sus áreas en el mapa
            <small> (punteado = aún no está en tu biblioteca)</small></label>
          <small className="explica resumen-fuentes" ref={refResumen}>
            <b>{mil(lista.length)}</b> documento{lista.length === 1 ? "" : "s"}
            {ambito === "punto" && punto && <> que estudian el punto {punto.lat.toFixed(4)}, {punto.lon.toFixed(4)}</>}
            {ambito === "celda" && celdaF && <> que estudian {celdaF.escala === "CONC" ? "la concesión" : `la cuadrícula ${celdaF.codigo}`}</>}
            {ambito === "vista" && <> en la vista del mapa (<button className="enlace" onClick={() => elegirAmbito("vista")}><Crosshair size={12} /> volver a tomar la vista</button>)</>}
            {" "}· {mil(descargados)} en tu biblioteca
          </small>
          <Paginador p={pag} />
          <ol ref={pag.ref} className="lista-bib lista-fuentes">
            {pag.items.map((d) => {
              const k = claveFuente(d);
              const uso = textoUso(d);
              return (
                <li key={k} className={sel === k ? "sel" : ""} onClick={() => setSel(sel === k ? null : k)}>
                  <div className="fila-q">
                    <b className="cod-fuente" style={{ "--c": color[d.serie] ?? "#cbd5e1" } as CSSProperties}>{d.codigo ?? "sin código"}</b>
                    <span className={d.descargado ? "estado-fuente tengo" : "estado-fuente"}>{d.descargado ? "En tu biblioteca" : "Por descargar"}</span>
                  </div>
                  <small className="tit-fuente">{d.titulo}{d.anio ? ` (${d.anio})` : ""}</small>
                  <small className="tipo-fuente">{d.tipo}{d.tema ? ` · ${d.tema}` : ""}{d.autor ? ` · ${d.autor}` : ""}</small>
                  <small className="area-fuente"><MapPin size={11} /> {textoArea(d)}
                    {d.km_fabrica != null && !d.nacional ? ` · a ${mil(d.km_fabrica)} km de la planta` : ""}
                    {!d.descargado && d.silicea_ab_km2 ? ` · ${mil(Math.round(d.silicea_ab_km2))} km² silíceos A/B en su área` : ""}</small>
                  {uso && <small className={d.uso ? "uso-fuente" : "uso-fuente nada"}>{uso}</small>}
                  <div className="acciones-fuente" onClick={(e) => e.stopPropagation()}>
                    {(d.bbox || d.punto) && <button className="enlace" onClick={() => {
                      setSel(k); onVer(d);
                      if (window.matchMedia("(max-width: 760px)").matches) setPlegado(true);
                    }}><Scan size={13} /> Ver en el mapa</button>}
                    {pdfLocal && d.archivo && <a href={`${API_URL}/biblioteca/pdf/${encodeURIComponent(d.archivo)}`} target="_blank" rel="noreferrer"><ExternalLink size={13} /> PDF{d.paginas ? ` · ${d.paginas} págs.` : ""}</a>}
                    {d.link && (d.descargado
                      ? <a href={d.link} target="_blank" rel="noreferrer" title="Página del documento en INGEMMET"><ExternalLink size={13} /> En INGEMMET</a>
                      : <a href={d.link} target="_blank" rel="noreferrer" title="Abre la página de INGEMMET en tu navegador para descargarlo"><Download size={13} /> Descargar</a>)}
                  </div>
                </li>
              );
            })}
          </ol>
          {!lista.length && <p className="explica">Ningún documento con esos filtros.</p>}
          <Paginador p={pag} />
          <small className="explica">{datos.nota} Después, en la laptop, «Leer boletines.bat» los incorpora a las citas, lugares y figuras.</small>
          <details className="plegable otras-fuentes">
            <summary>Otras fuentes de la app (servicios en vivo)</summary>
            <ul>{OTRAS.map(([a, b]) => <li key={a}><b>{a}</b><span>{b}</span></li>)}</ul>
          </details>
          <small className="explica pie-fuentes">Índice: {datos.fuente ?? "—"}{datos.generado ? ` · ${new Date(datos.generado).toLocaleDateString("es-PE")}` : ""}
            {!datos.biblioteca_en_vivo && " · biblioteca según la última lectura de la laptop"}</small>
        </>
      )}
    </div>
  );
}
