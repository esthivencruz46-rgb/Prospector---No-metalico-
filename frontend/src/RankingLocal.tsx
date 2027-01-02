// RANKING POR ESTUDIOS LOCALES (31/12/2026, pedido del usuario: «ME interesa primero la parte local, haz el ranking en
// base a la parte local»). GET /ranking/local?materia= (backend ranking.local ← datos/ranking_local.json de
// scripts/ranking_local.py): cada mención de la búsqueda por palabras clave en los documentos a ≤ 300 km de la planta
// (informes técnicos, cartas 1:50 000, boletines, estudios locales) ubicada en su cuadrícula 1:25 000 por el lugar que
// nombra, el punto del informe técnico o, en una carta local, donde aflora la unidad. Orden: nivel efectivo → química
// citada → certeza de la ubicación → documentos que coinciden → la carta (desempate) → km por carretera.
import { useEffect, useMemo, useRef, useState, type MouseEvent as EventoRaton } from "react";
import { Camera, Copy, Download, FlaskConical, Map as IconoMapa, MapPin } from "lucide-react";
import { api, API_URL, pedirCrudo, urlFigura, type AreaLocal, type FotoLocal, type LugarLocal, type PuntoLocal } from "./api";
import { MiniFotos, VisorDoc, type FotoVista } from "./FotosDoc";
import { celda25, type Celda } from "./geo";
import Paginador, { usePaginas } from "./Paginador";
import { copiarTexto, guardarArchivo } from "./guardar";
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
  uso?: boolean; terminos?: string[]; fotos?: string[];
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
  n_fotos?: number; foto?: string | null;   // fotos de los documentos unidas a sus menciones (02/01/2027)
  fotos?: FotoLocal[];                      // solo en /ranking/local/celda: el detalle de cada foto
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
  const [soloFotos, setSoloFotos] = useState(false);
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
      && (!soloFotos || (f.n_fotos ?? 0) > 0)
      && (!conContacto || pasaContacto(f.contacto, filtroContacto))
      && (!t || [f.codigo, ...f.unidades, ...f.lugares, ...f.docs, f.carta?.unidad ?? ""].join(" ").toLowerCase()
        .normalize("NFD").replace(/[\u0300-\u036f]/g, "").includes(t)));
  }, [datos, nivelMin, certMin, carretera, soloQuimica, soloVarios, soloLibre, soloFotos, texto, filtroContacto, conContacto]);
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
      + "mejor_cita;documento;pagina;como_se_ubico;lugar;otros_documentos;antecedentes;carta_lectura;carta_unidad;libre_utilizable_pct;km_carretera;km_recta;costo_puesto_planta_soles_t;fotos_documentos"
      + (conContacto ? ";" + CAB_CSV_CONTACTO : "");
    const filas = lista.map((f, i) => {
      const e = f.evidencias[0];
      return [i + 1, f.codigo, f.nivel, f.certeza, f.n_docs, f.n_menciones, f.grado_quimica ?? "", f.quimica ? `${textoQ(f.quimica.valores)} (${f.quimica.doc} p. ${f.quimica.pagina})` : "",
        f.unidades.join(", "), f.lugares.join(", "), e?.cita ?? "", e ? `${e.doc}${e.anio ? ` (${e.anio})` : ""}` : "", e?.pagina ?? "", e?.metodo ?? "", e?.lugar ?? "",
        f.docs.filter((d) => d !== e?.doc).join(", "),
        f.antecedentes.map((a) => `${ref(a)}${a.superada_por ? ` → vale ${a.superada_por.doc} (${a.superada_por.anio})` : ""}`).join(" | "),
        f.carta?.nivel ?? "", f.carta?.unidad ?? "", n(f.libre?.util_pct), f.ruta ? n(f.ruta.km_total) : "", f.km_fabrica, conCostos ? n(costoDe(f).total) : "",
        f.n_fotos ?? 0,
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
            <label className="exactas-rk"><input type="checkbox" checked={soloFotos} onChange={(e) => setSoloFotos(e.target.checked)} />
              Solo con fotos de los documentos de ese lugar</label>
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
            <span><b>{lista.filter((f) => (f.n_fotos ?? 0) > 0).length}</b><small>con fotos</small></span>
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
                  {!!f.n_fotos && f.foto && <FotosFila material={material} codigo={f.codigo} foto={f.foto} n={f.n_fotos} />}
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


/** Fotos de los documentos de una cuadrícula en su fila del ranking: la miniatura de la primera y, al tocarla, todas en
 *  el visor (se piden a /ranking/local/celda solo entonces). */
function FotosFila({ material, codigo, foto, n }: { material: string; codigo: string; foto: string; n: number }) {
  const [fotos, setFotos] = useState<FotoVista[] | null>(null);
  const [abierta, setAbierta] = useState(false);
  const [cargando, setCargando] = useState(false);
  async function abrir(ev: EventoRaton) {
    ev.stopPropagation();
    if (fotos) { setAbierta(true); return; }
    setCargando(true);
    try {
      const r = await pedirCrudo(`${API_URL}/ranking/local/celda/${encodeURIComponent(codigo)}?materia=${encodeURIComponent(material)}`);
      const x = r.ok ? await r.json() : null;
      const fs_: FotoVista[] = x?.fotos ?? [];
      setFotos(fs_);
      setAbierta(fs_.length > 0);
    } catch { /* sin conexión: no se abre */ } finally { setCargando(false); }
  }
  return (
    <small className="fotos-fila-rk" onClick={(ev) => ev.stopPropagation()}>
      <button onClick={(ev) => void abrir(ev)} title="Fotos y figuras de los documentos, en la página de la cita o en una contigua">
        <img src={urlFigura(foto)} alt="" loading="lazy" />
        <span><Camera size={11} /> {cargando ? "Cargando…" : `${n} ${n === 1 ? "foto" : "fotos"} de los documentos de este lugar`}</span>
      </button>
      {abierta && fotos && fotos.length > 0 && <VisorDoc fotos={fotos} inicio={0} onCerrar={() => setAbierta(false)} />}
    </small>
  );
}

/** Materias primas con ranking por estudios locales (scripts/ranking_local.py). */
export const MATERIAS_LOCAL = ["arena_silicea", "caliza", "dolomita", "feldespato_k", "feldespato_na"];

/** [1, 2, 3, 7, 9, 10] → «1–3, 7, 9, 10»: tres o más seguidos van como rango (igual que la etiqueta del plano del
 *  informe, informe._rangos en el servidor). */
export function rangos(nums: number[]): string {
  const ns = [...new Set(nums)].sort((a, b) => a - b);
  const out: string[] = [];
  for (let i = 0; i < ns.length;) {
    let j = i;
    while (j + 1 < ns.length && ns[j + 1] === ns[j] + 1) j++;
    if (j - i >= 2) out.push(`${ns[i]}–${ns[j]}`);
    else for (let k = i; k <= j; k++) out.push(String(ns[k]));
    i = j + 1;
  }
  return out.join(", ");
}

/** Puntos de los estudios locales juntados por lugar (mismas coordenadas a ≈ 10 m), en el orden de su número; color =
 *  el mejor nivel de lo vigente del lugar (si todo está superado, el mejor de lo superado, en blanco con borde). */
export function lugaresLocales(a: AreaLocal): LugarLocal[] {
  const m = new Map<string, LugarLocal>();
  for (const p of [...a.puntos].sort((x, y) => x.n - y.n)) {
    const clave = `${p.lat.toFixed(4)},${p.lon.toFixed(4)}`;
    let g = m.get(clave);
    if (!g) {
      g = { clave, lat: p.lat, lon: p.lon, titulo: "", etiqueta: "", nivel: "débil", soloSuperadas: true, pts: [], docs: {} };
      m.set(clave, g);
    }
    g.pts.push(p);
    if (a.docs[p.doc]) g.docs[p.doc] = a.docs[p.doc];
  }
  for (const g of m.values()) {
    const vig = g.pts.filter((p) => !p.superada_por);
    g.soloSuperadas = !vig.length;
    g.nivel = (vig.length ? vig : g.pts).map((p) => (p.nivel ?? "débil") as NivelL)
      .sort((x, y) => (R_NIV[x] ?? 9) - (R_NIV[y] ?? 9))[0];
    g.etiqueta = rangos(g.pts.map((p) => p.n));
    const conNombre = g.pts.find((p) => p.lugar && !/^utm/i.test(p.lugar));
    g.titulo = conNombre?.lugar ?? (String(g.pts[0].metodo ?? "").startsWith("punto de estudio")
      ? "Punto de estudio del informe técnico" : /^utm/i.test(g.pts[0].lugar ?? "") ? "UTM escrita en el texto" : g.pts[0].como);
  }
  return [...m.values()];
}

/** Dónde nombra el documento el lugar respecto de la mención («misma oración», «mismo párrafo»…); el punto de estudio
 *  del informe técnico solo si el título del lugar no lo dice ya. */
function donde(p: PuntoLocal, titulo: string): string {
  if (String(p.metodo ?? "").startsWith("punto de estudio")) return titulo.startsWith("Punto de estudio") ? "" : "punto de estudio";
  return p.como.match(/\(([^()]*)\)\s*$/)?.[1] ?? "";
}

const CLAVE_MAPA_LOCAL = "prospector-rmi:locales-en-mapa";
const VISIBLES = 5;

/** Tira de la hoja de resultados: lo que dicen los estudios locales de ESTA cuadrícula (nivel, puesto, citas con su
 *  documento y página) y la UBICACIÓN de sus puntos (31/12/2026, pedido del usuario: «no me aparece la ubicación; me sale
 *  luego, cuando ya estoy en el PDF»): cada lugar con coordenadas en grados y UTM, la unidad de la carta en el punto y
 *  sus menciones, numeradas como en el informe (se piden con las mismas unidades), y los puntos en el mapa. En una
 *  concesión, los de todas las cuadrículas que toca. Sin estudios locales no se muestra. */
export function LocalCelda({ material, codigo, onRanking, area, unidades, onLugares, onIr }: {
  material: string; codigo: string; onRanking: () => void;
  /** área analizada (cuadrícula o concesión) y unidades del informe, para pedir los puntos numerados como en el PDF */
  area?: Celda | null; unidades?: string[];
  onLugares?: (g: LugarLocal[] | null) => void; onIr?: (g: LugarLocal) => void;
}) {
  const [f, setF] = useState<(FilaLocal & { total: number; documentos: Record<string, DocLocal> }) | null>(null);
  const [a, setA] = useState<AreaLocal | null>(null);
  const [errA, setErrA] = useState<string | null>(null);
  const [enMapa, setEnMapa] = useState(() => { try { return localStorage.getItem(CLAVE_MAPA_LOCAL) !== "0"; } catch { return true; } });
  const [todos, setTodos] = useState(false);
  const [copiado, setCopiado] = useState<string | null>(null);
  const caja = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    let vivo = true;
    setF(null);
    pedirCrudo(`${API_URL}/ranking/local/celda/${encodeURIComponent(codigo)}?materia=${encodeURIComponent(material)}`)
      .then((r) => (r.ok ? r.json() : null)).then((x) => { if (vivo) setF(x); }).catch(() => { /* sin datos: no se muestra */ });
    return () => { vivo = false; };
  }, [material, codigo]);
  const claveUn = (unidades ?? []).join("|");
  useEffect(() => {
    if (!area) { setA(null); return; }
    let vivo = true;
    setA(null); setErrA(null); setTodos(false);
    const conc = area.escala === "CONC" && area.poligono ? { poligono: area.poligono, nombre: area.nombre, base: area.base } : {};
    api.localArea({ material, unidades: unidades ?? [],
      celda: { codigo: area.codigo, sur: area.sur, oeste: area.oeste, norte: area.norte, este: area.este, ...conc } })
      .then((x) => { if (vivo) setA(x); }).catch((e) => { if (vivo) setErrA((e as Error).message); });
    return () => { vivo = false; };
  }, [material, area?.codigo, claveUn]);   // eslint-disable-line react-hooks/exhaustive-deps
  const lugares = useMemo(() => (a?.disponible ? lugaresLocales(a) : []), [a]);
  useEffect(() => { onLugares?.(enMapa && lugares.length ? lugares : null); }, [lugares, enMapa]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onLugares?.(null), []);   // eslint-disable-line react-hooks/exhaustive-deps
  if (!f && !lugares.length) return null;
  const docs = { ...(f?.documentos ?? {}), ...(a?.docs ?? {}) } as Record<string, DocLocal>;
  const pdf = (c: string, pagina?: number | null) => {
    const ar = docs[c]?.archivo;
    return ar ? `${API_URL}/biblioteca/pdf/${encodeURIComponent(ar)}#page=${pagina ?? 1}` : undefined;
  };
  function alternarMapa() {
    const v = !enMapa;
    setEnMapa(v);
    try { localStorage.setItem(CLAVE_MAPA_LOCAL, v ? "1" : "0"); } catch { /* sin almacenamiento */ }
  }
  function ver(g: LugarLocal) {
    if (!enMapa) alternarMapa();
    if (caja.current) caja.current.open = false;          // la tira plegada deja ver el mapa (también en el celular)
    setTimeout(() => onIr?.(g), 80);
  }
  async function copiar(g: LugarLocal) {
    const u = g.pts[0].utm;
    const ok = await copiarTexto(`${g.titulo}: ${g.lat.toFixed(5)}, ${g.lon.toFixed(5)} · UTM WGS 84 zona ${u.zona} S: ${u.este} E ${u.norte} N`);
    if (ok) { setCopiado(g.clave); setTimeout(() => setCopiado((c) => (c === g.clave ? null : c)), 1500); }
  }
  const nPts = a?.puntos.length ?? 0;
  const otras = Object.values(a?.otras ?? {}).reduce((s, n) => s + n, 0);
  // FOTOS (02/01/2027): las de cada lugar con el número de su punto; las de las menciones sin punto, con su unidad
  const fotosDe = (g: LugarLocal): FotoVista[] => {
    const vistas = new Set<string>();
    return g.pts.flatMap((p) => (p.fotos ?? []).filter((x) => !vistas.has(x.imagen) && !!vistas.add(x.imagen))
      .map((x) => ({ ...x, quien: `N.º ${p.n}` })));
  };
  const fotosSinPunto: FotoVista[] = (() => {
    const vistas = new Set<string>(a ? a.puntos.flatMap((p) => (p.fotos ?? []).map((x) => x.imagen)) : []);
    return (a?.sin_punto ?? []).flatMap((e) => (e.fotos ?? []).filter((x) => !vistas.has(x.imagen) && !!vistas.add(x.imagen))
      .map((x) => ({ ...x, quien: e.unidad ? corta(e.unidad) : "sin punto" })));
  })();
  const nFotos = a ? new Set([...a.puntos.flatMap((p) => (p.fotos ?? []).map((x) => x.imagen)), ...fotosSinPunto.map((x) => x.imagen)]).size
    : f?.fotos?.length ?? 0;
  return (
    <details className="plegable materia-celda" ref={caja}>
      <summary>
        {f ? <b>Estudios locales: <span className={`nv-${CLASE[f.nivel]}`}>{f.nivel}</span> · puesto {f.puesto} de {f.total}</b>
          : <b>Estudios locales de las cuadrículas que toca</b>}
        <small>{f ? `${f.n_docs} ${f.n_docs === 1 ? "documento" : "documentos"} · ubicación ${f.certeza}` : (a?.celdas ?? []).map((c) => `${c.codigo} ${c.nivel ?? ""}`).join(" · ")}
          {f?.grado_quimica ? ` · química citada ${f.grado_quimica}` : ""}
          {lugares.length ? ` · ${lugares.length} ${lugares.length === 1 ? "lugar" : "lugares"} con coordenadas` : ""}
          {nFotos ? ` · ${nFotos} ${nFotos === 1 ? "foto" : "fotos"}` : ""}</small>
      </summary>
      {lugares.length > 0 && a && (
        <div className="ubic-local">
          <div className="ubic-cab">
            <span className="eti">Ubicación de los puntos</span>
            <small>{nPts}{a.resto ? ` de ${nPts + a.resto}` : ""} {nPts === 1 ? "punto" : "puntos"} · {lugares.length} {lugares.length === 1 ? "lugar" : "lugares"}</small>
            <button className={enMapa ? "enlace on" : "enlace"} onClick={alternarMapa}>
              <IconoMapa size={12} /> {enMapa ? "Quitar del mapa" : "Mostrar en el mapa"}</button>
          </div>
          {(todos ? lugares : lugares.slice(0, VISIBLES)).map((g) => {
            const u = g.pts[0].utm, p0 = g.pts[0];
            return (
              <div key={g.clave} className="lugar-local">
                <div className="lugar-cab">
                  <span className={`pto-local nv-${CLASE[g.nivel] ?? "no"}${g.soloSuperadas ? " sup" : ""}`} aria-hidden />
                  <b className="nums">{g.etiqueta}</b>
                  <span className="tit">{g.titulo}</span>
                </div>
                <div className="coord-local">
                  <code>{g.lat.toFixed(5)}, {g.lon.toFixed(5)}</code>
                  <code>{u.este} E {u.norte} N · zona {u.zona} S</code>
                </div>
                {p0.carta && <small className="carta-local">Carta en el punto: {corta(p0.carta)} ({p0.carta_escala === "100K" ? "1:100 000" : "1:50 000"})</small>}
                <ul className="menciones-local">
                  {g.pts.map((p) => {
                    const enl = pdf(p.doc, p.pagina);
                    const r = `${p.doc}${p.anio ? ` (${p.anio})` : ""}, p. ${p.pagina ?? "—"}`;
                    const dn = donde(p, g.titulo);
                    return (
                      <li key={p.n}>
                        <b>{p.n}</b>{" "}
                        {enl ? <a href={enl} target="_blank" rel="noreferrer" title={docs[p.doc]?.titulo}>{r}</a> : <span title={docs[p.doc]?.titulo}>{r}</span>}
                        {dn && <> · {dn}</>}
                        {" · "}<i className={`nv-${CLASE[p.nivel ?? "débil"] ?? "no"}`}>{p.nivel ?? "—"}</i>
                        {p.unidad ? <> · {corta(p.unidad)}{p.no_analizada ? " (no analizada)" : ""}{p.coincide_txt ? ` (${p.coincide_txt})` : ""}</> : " · no nombra la unidad"}
                        {p.superada_por && <> · superada por {p.superada_por}</>}
                        {(p.km_area ?? 0) > 0.05 && <> · fuera del área, a {String(p.km_area).replace(".", ",")} km</>}
                      </li>
                    );
                  })}
                </ul>
                <MiniFotos fotos={fotosDe(g)} max={4} />
                <div className="acc-local">
                  <button onClick={() => ver(g)}><MapPin size={12} /> Ver en el mapa</button>
                  <button onClick={() => void copiar(g)}><Copy size={12} /> {copiado === g.clave ? "Copiado" : "Copiar coordenadas"}</button>
                </div>
              </div>
            );
          })}
          {lugares.length > VISIBLES && (
            <button className="enlace" onClick={() => setTodos((v) => !v)}>
              {todos ? "Ver menos lugares" : `Ver los ${lugares.length - VISIBLES} lugares restantes`}</button>
          )}
          {fotosSinPunto.length > 0 && (
            <div className="lugar-local">
              <div className="lugar-cab"><Camera size={13} /> <span className="tit">Fotos de menciones sin punto</span></div>
              <MiniFotos fotos={fotosSinPunto} max={4} />
            </div>
          )}
          <small className="nota">Los números son los del informe PDF (antecedentes, «Puntos de los estudios locales»). Coordenadas
            WGS 84 del lugar que nombra el documento (o del punto de estudio del informe técnico), no de una muestra medida en
            campo.{a.resto ? ` Hay ${a.resto} puntos más que no entran en la lista del informe.` : ""}
            {otras ? ` No se incluyen ${otras} ${otras === 1 ? "mención" : "menciones"} de unidades que no se analizan.` : ""}</small>
        </div>
      )}
      {errA && !lugares.length && <small className="nota">No se pudo traer la ubicación de los puntos ({errA}).</small>}
      {!a && !!f?.fotos?.length && (
        <div className="lugar-local">
          <div className="lugar-cab"><Camera size={13} /> <span className="tit">Fotos de los documentos de este lugar</span></div>
          <MiniFotos fotos={f.fotos} max={6} />
        </div>
      )}
      {f?.evidencias.map((e, k) => {
        const enlace = pdf(e.doc, e.pagina);
        const r = `${e.doc}${e.anio ? ` (${e.anio})` : ""} p. ${e.pagina}`;
        return (
          <small key={k} className="cita-rk">
            <i className={`nv-${CLASE[e.nivel_ef]}`}>{e.nivel_ef}</i> «{e.cita.length > 260 ? e.cita.slice(0, 260) + "…" : e.cita}»{" "}
            {enlace ? <a href={enlace} target="_blank" rel="noreferrer" title={docs[e.doc]?.titulo}>{r}</a> : <span title={docs[e.doc]?.titulo}>{r}</span>}
            <span className="ocr-bib"><MapPin size={9} /> {e.metodo}{e.lugar ? `: ${e.lugar}` : ""}</span>
            {e.unidad && <span className="ocr-bib">{corta(e.unidad)}</span>}
            {e.grado && <span className={`qrk ${e.grado}`}> <FlaskConical size={9} /> {textoQ(e.quimica)}</span>}
          </small>
        );
      })}
      {f && f.antecedentes.length > 0 && (
        <small className="otras-mt">Antecedente (mismo lugar): {f.antecedentes.map((x) =>
          `${x.doc}${x.anio ? ` (${x.anio})` : ""} p. ${x.pagina} · ${x.nivel}${x.superada_por ? ` → vale ${x.superada_por.doc} (${x.superada_por.anio})` : ""}`).join(" · ")}</small>
      )}
      <button className="enlace" onClick={onRanking}>Ver el ranking por estudios locales</button>
    </details>
  );
}
