// RANKING POR ESTUDIOS LOCALES (31/12/2026, pedido del usuario: «ME interesa primero la parte local, haz el ranking en
// base a la parte local»). GET /ranking/local?materia= (backend ranking.local ← datos/ranking_local.json de
// scripts/ranking_local.py): cada mención de la búsqueda por palabras clave en los documentos a ≤ 300 km de la planta
// (informes técnicos, cartas 1:50 000, boletines, estudios locales) ubicada en su cuadrícula 1:25 000 por el lugar que
// nombra, el punto del informe técnico o, en una carta local, donde aflora la unidad. Orden: nivel efectivo → química
// citada → certeza de la ubicación → documentos que coinciden → la carta (desempate) → km por carretera.
import { useEffect, useMemo, useState } from "react";
import { Download, FlaskConical, MapPin } from "lucide-react";
import { API_URL, pedirCrudo } from "./api";
import { celda25 } from "./geo";
import Paginador, { usePaginas } from "./Paginador";
import { guardarArchivo } from "./guardar";
import { EtiquetaObs, MisObservacionesRanking, obsPorCelda } from "./ObservacionCampo";
import { usePuntosLeidos } from "./PuntosGuardados";
import type { CeldaCalor } from "./Ranking";
import { EditorCostos, useCostos } from "./CostoPlanta";
import { costoPlanta, hayCostos, kmDeRanking, soles } from "./costos";
import { CAB_CSV_CONTACTO, csvContacto, EtiquetaContacto, MATERIAS_CONTACTO, OPCIONES_CONTACTO, pasaContacto,
  type ContactoResumen, type FiltroContacto } from "./ContactoIgneo";

type NivelL = "alta" | "media" | "baja" | "débil";
type Cert = "alta" | "media" | "baja";
interface EvidLocal {
  doc: string; anio?: number; pagina: number; ocr?: boolean; nivel: "alta" | "media" | "baja"; nivel_ef: NivelL; certeza: Cert;
  metodo: string; lugar?: string; lat?: number; lon?: number; ha?: number; unidad?: string; tipo?: string; cita: string;
  quimica?: Record<string, number>; grado?: "buena" | "regular" | "baja"; a_favor?: string[]; en_contra?: string[];
  uso?: boolean; terminos?: string[];
  superada_por?: { doc: string; anio: number; pagina: number; nivel: string };
}
interface FilaLocal {
  codigo: string; lat: number; lon: number; km_fabrica: number; nivel: NivelL; certeza: Cert; n_docs: number; docs: string[];
  n_menciones: number; grado_quimica: "buena" | "regular" | "baja" | null;
  quimica: { valores: Record<string, number>; doc: string; pagina: number } | null;
  unidades: string[]; lugares: string[]; evidencias: EvidLocal[]; antecedentes: EvidLocal[]; puesto: number;
  carta: { nivel: string; unidad?: string | null; puesto?: number; km2_libre?: number; selva?: boolean; prioridad?: number;
    ha_libre_util?: number | null; libre_pct?: number | null } | null;
  ruta?: { km_total: number; km_pista: number; km_trocha: number; km_a_pie: number; km_recta?: number; metodo?: string;
    km_sin_via?: number } | null;
  libre?: { util_pct: number | null; libre_pct: number | null } | null;
  contacto?: ContactoResumen | null;        // dolomita y caliza: ígnea MÁS JOVEN junto al carbonato (31/12/2026)
}
interface DocLocal { archivo?: string; titulo?: string; anio?: number | null; serie?: string; alcance?: string; km?: number }
interface DatosLocal {
  material: string; nombre: string; generado: string; lectura: string; radio_km: number; sin_ubicar: number;
  documentos: Record<string, DocLocal>; filas: FilaLocal[];
}

const R_NIV: Record<NivelL, number> = { alta: 0, media: 1, baja: 2, "débil": 3 };
const CLASE: Record<string, string> = { alta: "alta", media: "media", baja: "baja", "débil": "no", no: "no" };
const CARRETERA = [100, 200, 300, 0] as const;
const corta = (u: string) => u.replace(/^Grupo [^-]+ - /, "").replace(/^(Formación|Formacion|Grupo|Súper Unidad|Super Unidad|Complejo)\s+/, "");
const kmVia = (f: FilaLocal) => (f.ruta?.km_total ? f.ruta.km_total : f.km_fabrica * 1.35);
const OX: Record<string, string> = { SiO2: "SiO₂", Fe2O3: "Fe₂O₃", CaO: "CaO", MgO: "MgO", K2O: "K₂O", Na2O: "Na₂O" };
const textoQ = (q?: Record<string, number>) => Object.entries(q ?? {}).map(([k, v]) => `${OX[k] ?? k} ${String(v).replace(".", ",")} %`).join(" · ");

export default function RankingLocal({ material, onIr, onMapa }: {
  material: string; onIr: (codigo: string) => void; onMapa: (celdas: CeldaCalor[]) => void;
}) {
  const [datos, setDatos] = useState<DatosLocal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [nivelMin, setNivelMin] = useState<"alta" | "media" | "baja" | "todas">("media");
  const [certMin, setCertMin] = useState<"alta" | "media" | "todas">("todas");
  const [carretera, setCarretera] = useState<(typeof CARRETERA)[number]>(0);
  const [soloQuimica, setSoloQuimica] = useState(false);
  const [soloVarios, setSoloVarios] = useState(false);
  const [soloLibre, setSoloLibre] = useState(false);
  const [texto, setTexto] = useState("");
  const [filtroContacto, setFiltroContacto] = useState<FiltroContacto>("");
  const conContacto = MATERIAS_CONTACTO.includes(material);
  const pc = useCostos(material);
  const conCostos = hayCostos(pc);
  const costoDe = (f: FilaLocal) => costoPlanta(kmDeRanking(f.ruta, f.km_fabrica), pc);

  useEffect(() => {
    let vivo = true;
    setDatos(null); setError(null);
    pedirCrudo(`${API_URL}/ranking/local?materia=${encodeURIComponent(material)}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status === 404 ? "todavía no hay ranking por estudios locales para esta materia prima" : `Error ${r.status}`))))
      .then((d: DatosLocal) => { if (vivo) setDatos(d); }).catch((e) => { if (vivo) setError((e as Error).message); });
    return () => { vivo = false; };
  }, [material]);

  const lista = useMemo(() => {
    const t = texto.trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const R_CERT = { alta: 0, media: 1, baja: 2 } as const;
    return (datos?.filas ?? []).filter((f) => (nivelMin === "todas" || R_NIV[f.nivel] <= R_NIV[nivelMin])
      && (certMin === "todas" || R_CERT[f.certeza] <= R_CERT[certMin]) && (!carretera || kmVia(f) <= carretera)
      && (!soloQuimica || !!f.grado_quimica) && (!soloVarios || f.n_docs >= 2) && (!soloLibre || (f.libre?.util_pct ?? 0) >= 1)
      && (!conContacto || pasaContacto(f.contacto, filtroContacto))
      && (!t || [f.codigo, ...f.unidades, ...f.lugares, ...f.docs, f.carta?.unidad ?? ""].join(" ").toLowerCase()
        .normalize("NFD").replace(/[\u0300-\u036f]/g, "").includes(t)));
  }, [datos, nivelMin, certMin, carretera, soloQuimica, soloVarios, soloLibre, texto, filtroContacto, conContacto]);
  const pag = usePaginas(lista);
  // observaciones de campo del geólogo (31/12/2026): etiqueta en su fila y bloque arriba; no cambian el orden
  const puntosCampo = usePuntosLeidos();
  const obsCelda = useMemo(() => obsPorCelda(puntosCampo, material), [puntosCampo, material]);
  const codigosRk = useMemo(() => (datos?.filas ?? []).map((f) => f.codigo), [datos]);

  useEffect(() => {   // mapa de calor: más fuerte = mejor nivel (y si varios documentos coinciden)
    onMapa(lista.slice(0, Math.max(400, pag.fin)).flatMap((f, i) => {
      const c = celda25(f.codigo);
      return c ? [{ codigo: f.codigo, sur: c.sur, oeste: c.oeste, norte: c.norte, este: c.este,
        puntaje: 4 - R_NIV[f.nivel] + (f.n_docs > 1 ? 0.5 : 0), puesto: i + 1 }] : [];
    }));
  }, [lista, pag.fin, onMapa]);

  const doc = (c: string) => datos?.documentos[c];
  const ref = (e: { doc: string; anio?: number | null; pagina: number }) => `${e.doc}${e.anio ? ` (${e.anio})` : ""} p. ${e.pagina}`;
  const pdf = (c: string, pagina: number) => {
    const a = doc(c)?.archivo;
    return a ? `${API_URL}/biblioteca/pdf/${encodeURIComponent(a)}#page=${pagina}` : undefined;
  };

  function csv() {
    const t = (s: unknown) => String(s ?? "").replace(/[;\r\n]+/g, " ");
    const n = (v: number | null | undefined) => (v == null ? "" : String(Math.round(v * 10) / 10).replace(".", ","));
    const cab = "puesto;cuadricula;nivel_estudios;certeza_ubicacion;documentos_alta_media;menciones;quimica_citada;quimica;unidades;lugares;"
      + "mejor_cita;documento;pagina;como_se_ubico;lugar;otros_documentos;antecedentes;carta_lectura;carta_unidad;libre_utilizable_pct;km_carretera;km_recta;costo_puesto_planta_soles_t"
      + (conContacto ? ";" + CAB_CSV_CONTACTO : "");
    const filas = lista.map((f, i) => {
      const e = f.evidencias[0];
      return [i + 1, f.codigo, f.nivel, f.certeza, f.n_docs, f.n_menciones, f.grado_quimica ?? "", f.quimica ? `${textoQ(f.quimica.valores)} (${f.quimica.doc} p. ${f.quimica.pagina})` : "",
        f.unidades.join(", "), f.lugares.join(", "), e?.cita ?? "", e ? `${e.doc}${e.anio ? ` (${e.anio})` : ""}` : "", e?.pagina ?? "", e?.metodo ?? "", e?.lugar ?? "",
        f.docs.filter((d) => d !== e?.doc).join(", "),
        f.antecedentes.map((a) => `${ref(a)}${a.superada_por ? ` → vale ${a.superada_por.doc} (${a.superada_por.anio})` : ""}`).join(" | "),
        f.carta?.nivel ?? "", f.carta?.unidad ?? "", n(f.libre?.util_pct), f.ruta ? n(f.ruta.km_total) : "", f.km_fabrica, conCostos ? n(costoDe(f).total) : "",
        ...(conContacto ? csvContacto(f.contacto) : [])].map(t).join(";");
    });
    void guardarArchivo(new Blob(["\ufeff" + [cab, ...filas].join("\r\n")], { type: "text/csv" }), `ranking_estudios_locales_${material}.csv`);
  }

  const seg = <T extends string | number>(val: T, set: (v: T) => void, ops: [T, string][]) => (
    <div className="seg-rk">{ops.map(([v, tx]) => <button key={String(v)} className={val === v ? "on" : ""} onClick={() => set(v)}>{tx}</button>)}</div>
  );
  const num = (v: number) => v.toLocaleString("es-PE", { maximumFractionDigits: 0 });
  const fecha = (s?: string) => (s ? s.slice(0, 10).split("-").reverse().join("/") : "—");

  const evid = (e: EvidLocal, principal = false, key?: number) => {
    const enlace = pdf(e.doc, e.pagina);
    return (
      <span key={key} className={principal ? "cita-rk" : "cita-rk otra-loc"}>
        <i className={`nv-${CLASE[e.nivel_ef]}`} title={`Lectura ${e.nivel}${e.nivel_ef !== e.nivel ? ` (cuenta como ${e.nivel_ef}: ubicación poco segura)` : ""}`}>{e.nivel_ef}</i>{" "}
        «{e.cita.length > (principal ? 300 : 180) ? e.cita.slice(0, principal ? 300 : 180) + "…" : e.cita}»{" "}
        {enlace ? <a href={enlace} target="_blank" rel="noreferrer" onClick={(ev) => ev.stopPropagation()} title={doc(e.doc)?.titulo}>{ref(e)}</a>
          : <span title={doc(e.doc)?.titulo}>{ref(e)}</span>}
        <span className="ocr-bib" title={`Certeza de la ubicación: ${e.certeza}`}><MapPin size={9} /> {e.metodo}{e.lugar ? `: ${e.lugar}` : ""}{e.ha ? ` · ${num(e.ha)} ha de la unidad` : ""}</span>
        {e.unidad && <span className="ocr-bib">{corta(e.unidad)}{e.tipo && e.tipo !== "sin unidad" ? ` · ${e.tipo}` : ""}</span>}
        {e.grado && <span className={`qrk ${e.grado}`}> <FlaskConical size={9} /> {textoQ(e.quimica)} (revisar en el PDF)</span>}
        {e.ocr && <span className="ocr-bib">leído de imagen · OCR</span>}
      </span>
    );
  };

  return (
    <>
      <small className="explica"><b>Por estudios locales</b>: cada cuadrícula según lo que dicen de <b>ese lugar</b> los informes técnicos,
        las cartas 1:50 000, los boletines y los estudios locales a ≤ {datos?.radio_km ?? 300} km de la planta. Cada mención se ubica por el
        lugar que nombra (o sus coordenadas), por el punto de estudio del informe técnico o, en una carta local, donde aflora la unidad
        que nombra. Con ubicación poco segura cuenta un nivel menos; la química citada buena ordena como alta; si dos documentos de años
        distintos hablan del mismo lugar, vale el más reciente. La carta geológica solo desempata.</small>
      {error && <p className="error-mp">No se pudo leer el ranking por estudios locales: {error}</p>}
      {!datos && !error && <p className="explica">Cargando…</p>}
      {datos && (
        <>
          <small className="actualizacion-rk">Lectura de los documentos: {fecha(datos.lectura)} · ranking: {fecha(datos.generado)}
            {datos.sin_ubicar > 0 ? ` · ${datos.sin_ubicar.toLocaleString("es-PE")} menciones generales sin lugar (no entran)` : ""}</small>
          <div className="filtros-rk">
            <label>Estudios</label>{seg(nivelMin, setNivelMin, [["alta", "Solo alta"], ["media", "Alta + media"], ["baja", "+ baja"], ["todas", "Todas"]])}
            <label>Ubicación</label>{seg(certMin, setCertMin, [["alta", "Segura"], ["media", "Segura + media"], ["todas", "Todas"]])}
            <label>Carretera</label>{seg(carretera, setCarretera, CARRETERA.map((d) => [d, d ? `≤ ${d} km` : "Todo"] as [typeof d, string]))}
          </div>
          {conContacto && (
            <div className="filtros-rk" title="Carbonato a ≤ 1 km de una roca ígnea MÁS JOVEN (posible dolomitización o mármol de contacto). No cambia el orden.">
              <label>Ígnea más joven a ≤ 1 km</label>{seg(filtroContacto, setFiltroContacto, OPCIONES_CONTACTO)}
            </div>
          )}
          <div className="checks-vf">
            <label className="exactas-rk"><input type="checkbox" checked={soloQuimica} onChange={(e) => setSoloQuimica(e.target.checked)} />
              Solo con análisis químico citado en el documento</label>
            <label className="exactas-rk"><input type="checkbox" checked={soloVarios} onChange={(e) => setSoloVarios(e.target.checked)} />
              Solo si dos o más documentos la describen (alta o media)</label>
            <label className="exactas-rk"><input type="checkbox" checked={soloLibre} onChange={(e) => setSoloLibre(e.target.checked)} />
              Solo con área libre y utilizable (≥ 1 % de la cuadrícula)</label>
            <input className="buscar-rk" type="search" placeholder="Filtrar por unidad, lugar o documento" value={texto}
              onChange={(e) => setTexto(e.target.value)} />
            <details className="plegable param-costo">
              <summary><b>Costo puesto en planta: tus montos</b><small>pago por t, flete por t, pago por km · * = distancia estimada</small></summary>
              <EditorCostos materia={material} />
            </details>
          </div>
          <div className="resumen-rk">
            <span><b>{lista.length.toLocaleString("es-PE")}</b><small>cuadrículas</small></span>
            <span><b>{lista.filter((f) => f.nivel === "alta").length}</b><small>alta</small></span>
            <span><b>{lista.filter((f) => f.nivel === "media").length}</b><small>media</small></span>
            <span><b>{lista.filter((f) => !!f.grado_quimica).length}</b><small>con química</small></span>
            <button onClick={csv} title="Descargar la lista filtrada"><Download size={14} /> CSV</button>
          </div>
          <MisObservacionesRanking puntos={puntosCampo} material={material} codigos={codigosRk} onIr={onIr} />
          <Paginador p={pag} />
          <ol className="lista-rk lista-desc" ref={pag.ref} start={pag.inicio + 1}>
            {pag.items.map((f, i) => {
              const [e0, ...resto] = f.evidencias;
              return (
                <li key={f.codigo} onClick={() => onIr(f.codigo)}>
                  <span className="puesto-rk">{pag.inicio + i + 1}</span>
                  <span className="cod-rk">{f.codigo}</span>
                  <span className="km2-rk">{f.unidades[0] ? corta(f.unidades[0]) : f.lugares[0] ?? ""}</span>
                  <span className="tags-rk">
                    <i className={`nv-${CLASE[f.nivel]}`} title="Lo que dicen los estudios de este lugar (con ubicación poco segura cuenta un nivel menos)">Estudios: {f.nivel}</i>
                    <i title="Certeza de la ubicación: alta = lugar nombrado en la oración o el párrafo, o punto del informe técnico; media = la unidad en el área de una carta local o un lugar de la misma página">Ubicación {f.certeza}</i>
                    <i title={f.docs.map((d) => `${d}${doc(d)?.anio ? ` (${doc(d)!.anio})` : ""}: ${doc(d)?.titulo ?? ""}`).join("\n")}>
                      {f.n_docs} {f.n_docs === 1 ? "documento" : "documentos"}</i>
                    {f.grado_quimica && <i className={`qrk ${f.grado_quimica}`} title={f.quimica ? `${textoQ(f.quimica.valores)} · ${f.quimica.doc} p. ${f.quimica.pagina} (lectura automática: revisar en el PDF)` : ""}>
                      Química citada: {f.grado_quimica}</i>}
                    {f.libre && f.libre.util_pct != null && (f.libre.util_pct < 1
                      ? <i className="nv-no" title="Según el catastro de los rankings: casi toda la cuadrícula tiene derechos mineros, áreas protegidas, ciudad, chacras o vías">Sin área libre</i>
                      : <i title={`Libre ${num(f.libre.libre_pct ?? 0)} % · libre y utilizable (sin ciudad, chacras ni vías) ${num(f.libre.util_pct)} % de la cuadrícula`}>
                        Libre y utilizable {num(f.libre.util_pct)} %</i>)}
                    {f.carta && <i className={`nv-${CLASE[f.carta.nivel] ?? "no"}`} title={`Lectura de la carta (desempate)${f.carta.unidad ? `: ${f.carta.unidad}` : ""}`}>
                      Carta: {f.carta.nivel}{f.carta.prioridad ? ` · P${f.carta.prioridad}` : ""}</i>}
                    <i className="tkm" title={f.ruta ? `Por carretera desde la planta: pista ${num(f.ruta.km_pista)} · trocha ${num(f.ruta.km_trocha)} km · recta ${f.km_fabrica} km`
                      : "Sin ruta trazada: distancia en línea recta"}>{f.ruta ? `${Math.round(f.ruta.km_total)} km por carretera` : `${f.km_fabrica} km en recta`}</i>
                    {conCostos && (() => { const c = costoDe(f); return (
                      <i className="costo-rk" title={"Costo puesto en planta (con tus montos): " + c.partidas.map((x) => `${x.concepto} ${soles(x.soles_t)}`).join(" · ") + (c.km.estimada ? " · distancia estimada (recta × 1,35)" : "")}>
                        ≈ {soles(c.total)}/t{c.km.estimada ? "*" : ""}</i>); })()}
                  </span>
                  {e0 && (
                    <small className="bol-rk" onClick={(ev) => ev.stopPropagation()}>
                      {evid(e0, true)}
                      {((e0.a_favor ?? []).length > 0 || (e0.en_contra ?? []).length > 0) && (
                        <span className="antec-rk">
                          {(e0.a_favor ?? []).length > 0 && <span className="favor-mt">A favor: {e0.a_favor!.join(" · ")}</span>}
                          {(e0.a_favor ?? []).length > 0 && (e0.en_contra ?? []).length > 0 && " · "}
                          {(e0.en_contra ?? []).length > 0 && <>En contra: {e0.en_contra!.join(" · ")}</>}
                        </span>
                      )}
                      {resto.length > 0 && (
                        <details className="mas-loc">
                          <summary>{resto.length} {resto.length === 1 ? "cita más" : "citas más"} de este lugar</summary>
                          {resto.map((e, k) => evid(e, false, k))}
                        </details>
                      )}
                      {f.antecedentes.length > 0 && (
                        <span className="antec-rk" title="El mismo lugar (misma localidad o ≤ 2 km) descrito después por un documento más reciente: vale el más reciente">
                          Antecedente{f.antecedentes.length > 1 ? "s" : ""} (mismo lugar): {f.antecedentes.map((a) =>
                            `${ref(a)} · ${a.nivel}${a.superada_por ? ` → vale ${a.superada_por.doc} (${a.superada_por.anio})` : ""}`).join(" · ")}
                        </span>
                      )}
                    </small>
                  )}
                  {conContacto && <EtiquetaContacto c={f.contacto} material={material} />}
                  {obsCelda.has(f.codigo) && <EtiquetaObs obs={obsCelda.get(f.codigo)!} />}
                  {f.lugares.length > 0 && <small className="otras-mt">Lugares nombrados: {f.lugares.join(" · ")}</small>}
                </li>
              );
            })}
          </ol>
          <Paginador p={pag} />
          <small className="nota-pet">Lectura automática del texto (búsqueda por palabras clave aprobada; sin yeso ni sulfato de sodio): cada
            cita debe verificarse en su PDF y página. La química es la que escribe el documento junto a la mención (puede ser de una
            muestra cercana). En el servidor de internet los PDF no están: el enlace abre solo en la laptop.</small>
        </>
      )}
    </>
  );
}


/** Materias primas con ranking por estudios locales (scripts/ranking_local.py). */
export const MATERIAS_LOCAL = ["arena_silicea", "caliza", "dolomita", "feldespato_k", "feldespato_na"];

/** Tira de la hoja de resultados: lo que dicen los estudios locales de ESTA cuadrícula (nivel, puesto, citas con su
 *  documento y página, cómo se ubicó cada una). Plegada: una línea; sin estudios locales no se muestra. */
export function LocalCelda({ material, codigo, onRanking }: { material: string; codigo: string; onRanking: () => void }) {
  const [f, setF] = useState<(FilaLocal & { total: number; documentos: Record<string, DocLocal> }) | null>(null);
  useEffect(() => {
    let vivo = true;
    setF(null);
    pedirCrudo(`${API_URL}/ranking/local/celda/${encodeURIComponent(codigo)}?materia=${encodeURIComponent(material)}`)
      .then((r) => (r.ok ? r.json() : null)).then((x) => { if (vivo) setF(x); }).catch(() => { /* sin datos: no se muestra */ });
    return () => { vivo = false; };
  }, [material, codigo]);
  if (!f) return null;
  const pdf = (c: string, pagina: number) => {
    const a = f.documentos[c]?.archivo;
    return a ? `${API_URL}/biblioteca/pdf/${encodeURIComponent(a)}#page=${pagina}` : undefined;
  };
  return (
    <details className="plegable materia-celda">
      <summary>
        <b>Estudios locales: <span className={`nv-${CLASE[f.nivel]}`}>{f.nivel}</span> · puesto {f.puesto} de {f.total}</b>
        <small>{f.n_docs} {f.n_docs === 1 ? "documento" : "documentos"} · ubicación {f.certeza}
          {f.grado_quimica ? ` · química citada ${f.grado_quimica}` : ""}</small>
      </summary>
      {f.evidencias.map((e, k) => {
        const enlace = pdf(e.doc, e.pagina);
        const r = `${e.doc}${e.anio ? ` (${e.anio})` : ""} p. ${e.pagina}`;
        return (
          <small key={k} className="cita-rk">
            <i className={`nv-${CLASE[e.nivel_ef]}`}>{e.nivel_ef}</i> «{e.cita.length > 260 ? e.cita.slice(0, 260) + "…" : e.cita}»{" "}
            {enlace ? <a href={enlace} target="_blank" rel="noreferrer" title={f.documentos[e.doc]?.titulo}>{r}</a> : <span title={f.documentos[e.doc]?.titulo}>{r}</span>}
            <span className="ocr-bib"><MapPin size={9} /> {e.metodo}{e.lugar ? `: ${e.lugar}` : ""}</span>
            {e.unidad && <span className="ocr-bib">{corta(e.unidad)}</span>}
            {e.grado && <span className={`qrk ${e.grado}`}> <FlaskConical size={9} /> {textoQ(e.quimica)}</span>}
          </small>
        );
      })}
      {f.antecedentes.length > 0 && (
        <small className="otras-mt">Antecedente (mismo lugar): {f.antecedentes.map((a) =>
          `${a.doc}${a.anio ? ` (${a.anio})` : ""} p. ${a.pagina} · ${a.nivel}${a.superada_por ? ` → vale ${a.superada_por.doc} (${a.superada_por.anio})` : ""}`).join(" · ")}</small>
      )}
      <button className="enlace" onClick={onRanking}>Ver el ranking por estudios locales</button>
    </details>
  );
}
