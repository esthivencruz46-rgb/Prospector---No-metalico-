// RANKING POR MATERIA PRIMA (09/12/2026): dolomita (con mármol), feldespato potásico y feldespato sódico; caliza (24/12/2026).
// GET /ranking/materia/{id} (backend ranking.materia ← datos/censo_materias.json): por cuadrícula 1:25 000, la lectura
// de la carta 1:50 000 (1:100 000 solo sin 1:50 000), lo que dicen los boletines de la biblioteca de esa unidad, la
// química de INGEMMET a ≤ 10 km y el catastro consultado en vivo. P1 = química de grado vidrio cerca · P2 = química
// «casi», o carta / boletín con lectura alta o media · P3 = solo mención. Dentro de cada prioridad, por distancia.
import { useCallback, useEffect, useMemo, useState } from "react";
import { Download, FlaskConical, Trophy, X } from "lucide-react";
import { API_URL, pedirCrudo } from "./api";
import { celda25 } from "./geo";
import Paginador, { usePaginas } from "./Paginador";
import { guardarArchivo } from "./guardar";
import type { CeldaCalor } from "./Ranking";
import ActualizacionRanking, { type Actualizacion } from "./ActualizacionRanking";
import { EditorCostos, useCostos } from "./CostoPlanta";
import { costoPlanta, hayCostos, kmDeRanking, soles } from "./costos";
import RankingLocal from "./RankingLocal";
import { EtiquetaObs, MisObservacionesRanking, obsPorCelda } from "./ObservacionCampo";
import { usePuntosLeidos } from "./PuntosGuardados";
import { CAB_CSV_CONTACTO, csvContacto, EtiquetaContacto, MATERIAS_CONTACTO, OPCIONES_CONTACTO, pasaContacto,
  type ContactoResumen, type FiltroContacto } from "./ContactoIgneo";

type Nivel = "alta" | "media" | "baja" | "no";
interface Cita { texto: string; codigo: string; archivo: string; pagina: number; ocr: boolean; nivel: Nivel; puntaje: number; a_favor: string[]; en_contra: string[];
  lugar?: string; anio?: number | null; sitios?: string[];
  superada_por?: { codigo: string; anio: number; pagina: number; nivel: Nivel } }   // año del documento: vale la cita del MÁS RECIENTE (24/12/2026)   // boletín regional: localidad de la cuadrícula nombrada junto a la mención
interface Estrato { texto: string; codigo: string; archivo: string; pagina: number; ocr: boolean }
interface Quimica {
  km: number; sitio: string; grado: string; celda: string | null; fuente: string; estudio: string;
  unidad?: string | null; unidad_como?: string | null;   // unidad geológica de la muestra (debe estar en la cuadrícula)
  anio?: number | null; superada_por?: string;            // mismo sitio analizado después: vale el más reciente
  MgO: number | null; CaO: number | null; Fe2O3: number | null; SiO2: number | null; Al2O3: number | null; K2O: number | null; Na2O: number | null;
  TiO2?: number | null; refractarios?: string;   // caliza: Cr / Zr / TiO2 (24/12/2026)
}
export interface FilaMateria {
  codigo: string; lat: number; lon: number; km_fabrica: number; prioridad: 1 | 2 | 3; motivo: string; nivel: Nivel;
  respaldo: Nivel | null; ha_nivel: Partial<Record<Nivel, number>>; puesto: number;
  mejor: { unidad: string; escala: string | null; roca: string; nivel: Nivel; p: number; favor: string[]; contra: string[]; ha: number; descripcion: string };
  otras: { unidad: string; roca: string; nivel: Nivel; p: number; ha: number; boletin: Nivel | null }[];
  quimica: Quimica[]; grado_quimica: number | null; boletines: string[];
  quimica_otra_unidad?: Quimica[];          // muestras cercanas de OTRA unidad: no cuentan
  quimica_superada?: Quimica[];             // el mismo sitio tiene un análisis más reciente: no cuentan
  ruta?: { km_total: number; km_pista: number; km_trocha: number; km_a_pie: number; km_recta: number;
    // «zona» (24/12/2026): desde el punto de la zona más cercano a una vía (km_sin_via en recta) + carretera a la planta
    metodo?: "zona"; km_sin_via?: number; km_carretera?: number; via?: { tipo: string; nombre: string; fuente: string } } | null;
  libre: { libre_pct: number | null; util_pct: number | null; por_liberarse_pct: number | null; negociable_pct: number | null;
    n_concesiones: number; ha_interes: number; ha_interes_util: number; restricciones: { nombre: string; tipo: string; nivel: string }[] } | null;
  boletin: { n_paginas: number; niveles: Partial<Record<Nivel, number>>; cita: Cita | null; boletines: string[]; antecedentes?: Cita[]; otras_citas?: Cita[];
    quimica: Record<string, number | string | boolean>[]; espesor: Estrato[]; contacto: Estrato[] } | null;
  contacto?: ContactoResumen | null;        // dolomita y caliza: ígnea MÁS JOVEN junto al carbonato (31/12/2026)
}
interface Datos { material: string; nombre: string; actualizado: string; actualizacion?: Actualizacion | null; filas: FilaMateria[] }

const corta = (u: string) => u.replace(/^Grupo [^-]+ - /, "").replace(/^(Formación|Grupo|Súper Unidad|Super Unidad)\s+/, "");

/** km por carretera a la planta (sin ruta trazada: recta × 1,35, solo para filtrar). */
const kmVia = (f: FilaMateria) => (f.ruta ? f.ruta.km_total : f.km_fabrica * 1.35);

export const MATERIAS_CON_RANKING = ["dolomita", "feldespato_k", "feldespato_na", "caliza"];
/** nombre corto para «Ranking de …» */
const CORTO: Record<string, string> = { dolomita: "dolomita", caliza: "caliza", feldespato_k: "feldespato", feldespato_na: "feldespato" };
const corto = (m: string) => CORTO[m] ?? m;
const LECTURA: Record<Nivel, string> = { alta: "Lectura alta", media: "Lectura media", baja: "Lectura baja", no: "No" };
const DIST = [100, 200, 300, 500, 0] as const;
const R_NIVEL: Record<Nivel, number> = { alta: 0, media: 1, baja: 2, no: 3 };

/** Análisis químico en texto según la materia prima (lo que decide el grado para vidrio). */
function textoQuimica(m: string, q: Quimica): string {
  const v = (x: number | null) => (x == null ? "—" : String(x).replace(".", ","));
  if (m === "caliza") return `CaO ${v(q.CaO)} · MgO ${v(q.MgO)} · Fe₂O₃ ${v(q.Fe2O3)} · SiO₂ ${v(q.SiO2)} %`
    + (q.refractarios && q.refractarios !== "sin indicios" && q.refractarios !== "sin dato" ? ` · refractarios: ${q.refractarios}` : "");
  return m === "dolomita"
    ? `MgO ${v(q.MgO)} · CaO ${v(q.CaO)} · Fe₂O₃ ${v(q.Fe2O3)} · SiO₂ ${v(q.SiO2)} %`
    : `K₂O ${v(q.K2O)} · Na₂O ${v(q.Na2O)} · Al₂O₃ ${v(q.Al2O3)} · Fe₂O₃ ${v(q.Fe2O3)} %`;
}
const claseGrado = (g: string) => (/^(vidrio|apta)/.test(g) ? "buena" : /^(casi|prometedora|con beneficio)/.test(g) ? "regular" : "baja");

export default function RankingMateria({ material, onIr, onMapa, onCerrar }: {
  material: string; onIr: (codigo: string) => void; onMapa: (celdas: CeldaCalor[]) => void; onCerrar: () => void;
}) {
  const [datos, setDatos] = useState<Datos | null>(null);
  const [error, setError] = useState<string | null>(null);
  // «Estudios locales» primero (31/12/2026, pedido del usuario): lo que dicen los documentos de ese lugar
  const [vista, setVista] = useState<"loc" | "carta">("loc");
  const [prio, setPrio] = useState<1 | 2 | 3>(2);
  const [dist, setDist] = useState<(typeof DIST)[number]>(0);
  const [soloLibre, setSoloLibre] = useState(false);
  const [soloBoletin, setSoloBoletin] = useState(false);
  const [soloQuimica, setSoloQuimica] = useState(false);
  const [filtroContacto, setFiltroContacto] = useState<FiltroContacto>("");
  const conContacto = MATERIAS_CONTACTO.includes(material);
  // COSTO PUESTO EN PLANTA (26/12/2026): roca (dolomía, caliza, feldespato) con la ruta de la fila (o la recta × 1,35)
  const pc = useCostos(material);
  const conCostos = hayCostos(pc);
  const [porCostoSel, setPorCosto] = useState(false);
  const porCosto = porCostoSel && conCostos;
  const costoDe = (f: FilaMateria) => costoPlanta(kmDeRanking(f.ruta, f.km_fabrica), pc);

  const [version, setVersion] = useState(0);
  const recargar = useCallback(() => setVersion((v) => v + 1), []);
  useEffect(() => {
    setDatos(null); setError(null);
    pedirCrudo(`${API_URL}/ranking/materia/${encodeURIComponent(material)}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`Error ${r.status}`))))
      .then((d: Datos) => setDatos(d)).catch((e) => setError((e as Error).message));
  }, [material, version]);

  const lista = useMemo(() => (datos?.filas ?? []).filter((f) => f.prioridad <= prio && (!dist || kmVia(f) <= dist)
    && (!soloLibre || (f.libre?.ha_interes_util ?? 0) > 0) && (!soloQuimica || f.quimica.length > 0)
    && (!soloBoletin || (!!f.boletin?.cita && R_NIVEL[f.boletin.cita.nivel] <= 1)) && (!conContacto || pasaContacto(f.contacto, filtroContacto)))
    .map((f) => ({ f, c: porCosto ? costoDe(f).total : 0 })).sort((a, b) => a.c - b.c).map((x) => x.f), // eslint-disable-line react-hooks/exhaustive-deps
  [datos, prio, dist, soloLibre, soloBoletin, soloQuimica, porCosto, pc, filtroContacto, conContacto]);
  const pag = usePaginas(lista);
  // observaciones de campo del geólogo (31/12/2026): etiqueta en su fila y bloque arriba; no cambian el orden
  const puntosCampo = usePuntosLeidos();
  const obsCelda = useMemo(() => obsPorCelda(puntosCampo, material), [puntosCampo, material]);
  const codigosRk = useMemo(() => (datos?.filas ?? []).map((f) => f.codigo), [datos]);

  useEffect(() => {   // mapa de calor: más fuerte = mejor prioridad y más cerca
    if (vista === "loc") return;   // lo pinta RankingLocal
    onMapa(lista.slice(0, Math.max(400, pag.fin)).flatMap((f, i) => {
      const c = celda25(f.codigo);
      return c ? [{ codigo: f.codigo, sur: c.sur, oeste: c.oeste, norte: c.norte, este: c.este, puntaje: 4 - f.prioridad, puesto: i + 1 }] : [];
    }));
  }, [lista, pag.fin, onMapa, vista]);

  function csv() {
    const cab = "puesto;prioridad;motivo;cuadricula;km_carretera;km_planta_recta;unidad;carta;roca;lectura_carta;a_favor;en_contra;ha_lectura_alta;ha_lectura_media;ha_lectura_baja;"
      + "boletin_lectura;boletin_cita;boletin_pagina;quimica_cercana;libre_pct;utilizable_pct;ha_interes_libre_utilizable;concesiones;areas_restringidas;descripcion;costo_puesto_planta_soles_t"
      + (conContacto ? ";" + CAB_CSV_CONTACTO : "");
    const t = (s: unknown) => String(s ?? "").replace(/[;\r\n]+/g, " ");
    const n = (v: number | null | undefined) => (v == null ? "" : String(Math.round(v * 10) / 10).replace(".", ","));
    const filas = lista.map((f, i) => [i + 1, f.prioridad, f.motivo, f.codigo, f.ruta ? n(f.ruta.km_total) : "", f.km_fabrica, f.mejor.unidad, f.mejor.escala === "100K" ? "1:100 000" : "1:50 000",
      f.mejor.roca, f.mejor.nivel, f.mejor.favor.join(", "), f.mejor.contra.join(", "), n(f.ha_nivel.alta), n(f.ha_nivel.media), n(f.ha_nivel.baja),
      f.boletin?.cita?.nivel ?? "", f.boletin?.cita?.texto ?? "",
      f.boletin?.cita ? `${f.boletin.cita.codigo} p. ${f.boletin.cita.pagina}${f.boletin.cita.lugar ? ` (cerca de ${f.boletin.cita.lugar})` : ""}` : "",
      f.quimica.map((q) => `${q.sitio} (${q.km} km, ${q.grado}, ${q.unidad ?? "—"}): ${textoQuimica(material, q)}`).join(" | "),
      n(f.libre?.libre_pct), n(f.libre?.util_pct), n(f.libre?.ha_interes_util), f.libre?.n_concesiones ?? "",
      (f.libre?.restricciones ?? []).map((r) => r.nombre).join(", "), f.mejor.descripcion, conCostos ? n(costoDe(f).total) : "",
      ...(conContacto ? csvContacto(f.contacto) : [])].map(t).join(";"));
    void guardarArchivo(new Blob(["﻿" + [cab, ...filas].join("\r\n")], { type: "text/csv" }), `ranking_${material}.csv`);
  }

  const seg = <T extends string | number>(val: T, set: (v: T) => void, ops: [T, string][]) => (
    <div className="seg-rk">{ops.map(([v, t]) => <button key={String(v)} className={val === v ? "on" : ""} onClick={() => set(v)}>{t}</button>)}</div>
  );
  const num = (v: number) => v.toLocaleString("es-PE", { maximumFractionDigits: 0 });
  const pdf = (archivo: string, pagina: number) => `${API_URL}/biblioteca/pdf/${encodeURIComponent(archivo)}#page=${pagina}`;

  return (
    <div className="panel-ranking">
      <div className="cab-pet"><b><Trophy size={17} /> Ranking · {datos?.nombre ?? material}</b><button onClick={onCerrar} aria-label="Cerrar"><X size={16} /></button></div>
      <div className="filtros-rk criterio-rk">
        <label>Criterio</label>{seg(vista, setVista, [["loc", "Estudios locales"], ["carta", "Carta y química (P1–P3)"]])}
      </div>
      {vista === "loc" ? <RankingLocal material={material} onIr={onIr} onMapa={onMapa} /> : <>
      <small className="explica"><b>P1</b> = análisis de grado vidrio a ≤ 10 km <b>de una unidad que está en la cuadrícula</b> ·
        <b> P2</b> = análisis «casi apto» de la misma unidad, o la carta o un boletín describen bien la roca · <b>P3</b> = solo la
        nombra. Dentro de cada prioridad, la más cercana a la planta POR CARRETERA. Carta 1:50 000 (la 1:100 000 solo donde no
        hay 1:50 000). Los boletines regionales solo cuentan si la cita nombra una localidad de la cuadrícula.</small>
      {error && <p className="error-mp">No se pudo leer el ranking: {error}</p>}
      {datos && <ActualizacionRanking act={datos.actualizacion} censo={datos.actualizado} onListo={recargar} />}
      {!datos && !error && <p className="explica">Cargando…</p>}
      {datos && (
        <>
          <div className="filtros-rk">
            <label>Prioridad</label>{seg(prio, setPrio, [[1, "Solo P1"], [2, "P1–P2"], [3, "Todas"]])}
            <label>Carretera</label>{seg(dist, setDist, DIST.map((d) => [d, d ? `≤ ${d} km` : "Todo"] as [typeof d, string]))}
          </div>
          {conContacto && (
            <div className="filtros-rk" title="Carbonato a ≤ 1 km de una roca ígnea MÁS JOVEN (posible dolomitización o mármol de contacto). No cambia P1–P3.">
              <label>Ígnea más joven a ≤ 1 km</label>{seg(filtroContacto, setFiltroContacto, OPCIONES_CONTACTO)}
            </div>
          )}
          <div className="checks-vf">
            <label className="exactas-rk"><input type="checkbox" checked={soloLibre} onChange={(e) => setSoloLibre(e.target.checked)} />
              Solo con terreno libre y utilizable (catastro consultado)</label>
            <label className="exactas-rk"><input type="checkbox" checked={soloBoletin} onChange={(e) => setSoloBoletin(e.target.checked)} />
              Solo si un boletín describe la roca (lectura alta o media)</label>
            <label className="exactas-rk"><input type="checkbox" checked={soloQuimica} onChange={(e) => setSoloQuimica(e.target.checked)} />
              Solo con análisis químico cerca</label>
            <label className="exactas-rk" title={conCostos ? "" : "Primero ingresa tus montos abajo"}>
              <input type="checkbox" checked={porCosto} disabled={!conCostos} onChange={(e) => setPorCosto(e.target.checked)} />
              Ordenar por costo puesto en planta (S/ por t, más barato primero){conCostos ? "" : " · ingresa tus montos"}</label>
            <details className="plegable param-costo">
              <summary><b>Costo puesto en planta: tus montos</b><small>pago por t, flete por t, pago por km · * = distancia estimada</small></summary>
              <EditorCostos materia={material} />
            </details>
          </div>
          <div className="resumen-rk">
            <span><b>{lista.length.toLocaleString("es-PE")}</b><small>cuadrículas</small></span>
            <span><b>{lista.filter((f) => f.prioridad === 1).length}</b><small>P1</small></span>
            <span><b>{lista.filter((f) => f.prioridad === 2).length}</b><small>P2</small></span>
            <button onClick={csv} title="Descargar la lista filtrada"><Download size={14} /> CSV</button>
          </div>
          <MisObservacionesRanking puntos={puntosCampo} material={material} codigos={codigosRk} onIr={onIr} />
          <Paginador p={pag} />
          <ol className="lista-rk lista-desc" ref={pag.ref} start={pag.inicio + 1}>
            {pag.items.map((f, i) => {
              const c = f.boletin?.cita;
              return (
                <li key={f.codigo} onClick={() => onIr(f.codigo)}>
                  <span className="puesto-rk">{pag.inicio + i + 1}</span>
                  <span className="cod-rk">{f.codigo}</span>
                  <span className="km2-rk">{corta(f.mejor.unidad)}</span>
                  <span className="tags-rk">
                    <i className={`p${f.prioridad}`} title={f.motivo}>P{f.prioridad}</i>
                    <i className={`nv-${f.nivel}`} title={`Carta ${f.mejor.escala === "100K" ? "1:100 000" : "1:50 000"} · puntaje ${f.mejor.p}`}>{LECTURA[f.nivel]}</i>
                    {f.respaldo && <i className={`nv-${f.respaldo}`} title="Un boletín de la biblioteca describe la roca en una unidad de la cuadrícula">Boletín: {f.respaldo}</i>}
                    {f.libre && <i title={`Libre ${f.libre.libre_pct ?? "—"} % · utilizable ${f.libre.util_pct ?? "—"} % · ${f.libre.n_concesiones} derechos mineros`}>
                      {num(f.libre.ha_interes_util)} ha libres útiles</i>}
                    <i className="tkm" title={f.ruta ? (f.ruta.metodo === "zona"
                        ? `Desde el punto de la zona (${f.mejor.unidad}) más cercano a una vía: ${(f.ruta.km_sin_via ?? 0).toLocaleString("es-PE", { maximumFractionDigits: 1 })} km sin vía hasta ${f.ruta.via?.tipo ?? "la vía"}${f.ruta.via?.nombre ? ` ${f.ruta.via.nombre}` : ""} + ${num(f.ruta.km_carretera ?? 0)} km por carretera a la planta (pista ${num(f.ruta.km_pista)} · trocha ${num(f.ruta.km_trocha)})`
                        : `Por carretera desde la planta: pista ${num(f.ruta.km_pista)} · trocha ${num(f.ruta.km_trocha)} · a pie ${num(f.ruta.km_a_pie)} km · recta ${f.km_fabrica} km`)
                      : "Sin ruta trazada: distancia en línea recta"}>{f.ruta ? `${Math.round(f.ruta.km_total)} km por carretera${f.ruta.metodo === "zona" ? " (desde la zona)" : ""}` : `${f.km_fabrica} km en recta`}</i>
                    {conCostos && (() => { const c = costoDe(f); return (
                      <i className="costo-rk" title={"Costo puesto en planta (con tus montos): " + c.partidas.map((x) => `${x.concepto} ${soles(x.soles_t)}`).join(" · ") + (c.km.estimada ? " · distancia estimada (recta × 1,35)" : "")}>
                        ≈ {soles(c.total)}/t{c.km.estimada ? "*" : ""}</i>); })()}
                  </span>
                  <small className="desc-rk"><b>{f.mejor.roca}</b>{f.mejor.descripcion ? ` — ${f.mejor.descripcion}` : ""}</small>
                  {(f.mejor.favor.length > 0 || f.mejor.contra.length > 0) && (
                    <small className="contra-rk">
                      {f.mejor.favor.length > 0 && <span className="favor-mt">A favor: {f.mejor.favor.join(" · ")}</span>}
                      {f.mejor.favor.length > 0 && f.mejor.contra.length > 0 && " · "}
                      {f.mejor.contra.length > 0 && <>En contra: {f.mejor.contra.join(" · ")}</>}
                    </small>
                  )}
                  {conContacto && <EtiquetaContacto c={f.contacto} material={material} />}
                  {obsCelda.has(f.codigo) && <EtiquetaObs obs={obsCelda.get(f.codigo)!} />}
                  {f.quimica.length > 0 && (
                    <small className="quim-mt">
                      {f.quimica.slice(0, 3).map((q, k) => (
                        <span key={k} className={`qrk ${claseGrado(q.grado)}`} title={`${q.estudio || q.fuente} · cuadrícula ${q.celda ?? "—"} · ${q.unidad_como ?? ""}`}>
                          <FlaskConical size={10} /> {q.sitio} ({q.km} km{q.anio ? `, ${q.anio}` : ""}, {corta(q.unidad ?? "—")}): {textoQuimica(material, q)} — <b>{q.grado}</b></span>
                      ))}
                    </small>
                  )}
                  {(f.quimica_superada ?? []).length > 0 && (
                    <small className="otras-mt">No cuentan (el mismo sitio tiene un análisis más reciente): {f.quimica_superada!.map((q) =>
                      `${q.sitio}${q.anio ? ` (${q.anio})` : ""} → ${q.superada_por}`).join(" · ")}</small>
                  )}
                  {(f.quimica_otra_unidad ?? []).length > 0 && (
                    <small className="otras-mt">No cuentan (muestra de otra unidad): {f.quimica_otra_unidad!.map((q) =>
                      `${q.sitio} (${q.km} km, ${q.grado}, ${q.unidad ? corta(q.unidad) : "sin unidad asignable"})`).join(" · ")}</small>
                  )}
                  {f.boletin && (
                    <small className="bol-rk" onClick={(e) => e.stopPropagation()}>
                      <span className="eti">Boletines</span> {f.boletin.n_paginas} {f.boletin.n_paginas === 1 ? "página nombra" : "páginas nombran"} la unidad
                      {" "}({(["alta", "media", "baja"] as const).filter((k) => f.boletin!.niveles[k]).map((k) => `${f.boletin!.niveles[k]} ${k}`).join(" · ") || "sin descripción de la roca"})
                      {c && (
                        <span className="cita-rk">
                          <i className={`nv-${c.nivel}`}>{LECTURA[c.nivel]}</i>{" "}
                          «{c.texto.length > 300 ? c.texto.slice(0, 300) + "…" : c.texto}»{" "}
                          <a href={pdf(c.archivo, c.pagina)} target="_blank" rel="noreferrer">{c.codigo}{c.anio ? ` (${c.anio})` : ""} p. {c.pagina}</a>
                          {c.lugar && <span className="ocr-bib" title="Boletín regional: la cita nombra esta localidad de la cuadrícula">cerca de {c.lugar}</span>}
                          {c.ocr && <span className="ocr-bib">leído de imagen · OCR</span>}
                        </span>
                      )}
                      {(f.boletin.antecedentes ?? []).length > 0 && (
                        <span className="antec-rk" title="Mismo lugar (misma localidad o ≤ 2 km) citado después por un documento más reciente: vale el más reciente">
                          Antecedente{f.boletin.antecedentes!.length > 1 ? "s" : ""} (mismo lugar): {f.boletin.antecedentes!.map((a) =>
                            `${a.codigo}${a.anio ? ` (${a.anio})` : ""} p. ${a.pagina} · ${LECTURA[a.nivel].toLowerCase()}` +
                            (a.superada_por ? ` → vale ${a.superada_por.codigo}${a.superada_por.anio ? ` (${a.superada_por.anio})` : ""}` : "")).join(" · ")}
                        </span>
                      )}
                      {(f.boletin.otras_citas ?? []).length > 0 && (
                        <span className="antec-rk" title="Citas de otros documentos sobre otro lugar de la unidad (o sin lugar nombrado): no se reemplazan; vale la mejor">
                          Otras citas: {f.boletin.otras_citas!.map((a) =>
                            `${a.codigo}${a.anio ? ` (${a.anio})` : ""} p. ${a.pagina} · ${LECTURA[a.nivel].toLowerCase()}`).join(" · ")}
                        </span>
                      )}
                      {f.boletin.espesor.slice(0, 1).map((e, k) => (
                        <span key={k} className="cita-rk">Espesor / estratos: «{e.texto.length > 220 ? e.texto.slice(0, 220) + "…" : e.texto}»{" "}
                          <a href={pdf(e.archivo, e.pagina)} target="_blank" rel="noreferrer">{e.codigo} p. {e.pagina}</a></span>
                      ))}
                    </small>
                  )}
                  {f.libre && f.libre.restricciones.length > 0 && (
                    <small className="contra-rk">Áreas reservadas: {f.libre.restricciones.slice(0, 3).map((r) => `${r.nombre} (${r.nivel})`).join(" · ")}</small>
                  )}
                  {f.otras.length > 0 && (
                    <small className="otras-mt">Otras unidades: {f.otras.slice(0, 3).map((o) => `${corta(o.unidad)} (${o.nivel}${o.boletin ? `, boletín ${o.boletin}` : ""})`).join(" · ")}</small>
                  )}
                </li>
              );
            })}
          </ol>
          <Paginador p={pag} />
          <small className="nota-pet">Lectura automática del texto de INGEMMET (carta y boletines), no análisis químico: la dolomía se confirma
            con MgO, la caliza con CaO, MgO y Fe₂O₃ (grado vidrio = CaO ≥ 54,5 %, MgO ≤ 1,5 %, Fe₂O₃ ≤ 0,05 % y sin refractarios) y el
            feldespato con K₂O + Na₂O, Al₂O₃ y Fe₂O₃. Hectáreas = polígonos que nombran la roca, libres y utilizables; catastro
            {datos.actualizacion ? `revisado al ${datos.actualizacion.fecha.slice(0, 10).split("-").reverse().join("/")}` : "consultado el 09/12/2026"} (cambia a diario). Química: solo muestras de una unidad que está en la cuadrícula (si la
            muestra cae sobre un depósito, la unidad de la roca más cercana a ≤ 1 km). Censo del {datos.actualizado}.</small>
        </>
      )}
      </>}
    </div>
  );
}


/** Tira de la hoja de resultados (dolomita / feldespatos): lo que sabe el ranking de ESTA cuadrícula — prioridad y
 *  motivo, análisis químicos cercanos y la mejor cita de los boletines. Plegada: una línea; se abre a pedido. */
export function MateriaCelda({ material, codigo, onRanking }: { material: string; codigo: string; onRanking: () => void }) {
  const [f, setF] = useState<(FilaMateria & { total: number }) | null>(null);
  useEffect(() => {
    let vivo = true;
    setF(null);
    pedirCrudo(`${API_URL}/ranking/materia/${encodeURIComponent(material)}/celda/${encodeURIComponent(codigo)}`)
      .then((r) => (r.ok ? r.json() : null)).then((x) => { if (vivo) setF(x); }).catch(() => { /* sin datos: no se muestra */ });
    return () => { vivo = false; };
  }, [material, codigo]);
  if (!f) return null;
  const c = f.boletin?.cita;
  const pdf = (archivo: string, pagina: number) => `${API_URL}/biblioteca/pdf/${encodeURIComponent(archivo)}#page=${pagina}`;
  const q0 = f.quimica[0];
  return (
    <details className="plegable materia-celda">
      <summary>
        <b>Ranking de {corto(material)}: <span className={`p${f.prioridad}`}>P{f.prioridad}</span> · puesto {f.puesto} de {f.total}</b>
        <small>{q0 ? <span className={`qrk ${claseGrado(q0.grado)}`}>{q0.sitio} ({q0.km} km): {q0.grado}</span> : "sin análisis químico cerca"}
          {f.respaldo ? ` · un boletín la describe (lectura ${f.respaldo})` : ""}</small>
      </summary>
      <small className="motivo-mt">{f.motivo}. Mejor unidad: <b>{f.mejor.unidad}</b> ({f.mejor.roca}, lectura {f.mejor.nivel}).</small>
      {f.quimica.length > 0 && (
        <small className="quim-mt">
          {f.quimica.slice(0, 4).map((q, k) => (
            <span key={k} className={`qrk ${claseGrado(q.grado)}`} title={`${q.estudio || q.fuente} · ${q.unidad_como ?? ""}`}>
              <FlaskConical size={10} /> {q.sitio} ({q.km} km{q.anio ? `, ${q.anio}` : ""}, {corta(q.unidad ?? "—")}): {textoQuimica(material, q)} — <b>{q.grado}</b></span>
          ))}
        </small>
      )}
      {c && (
        <small className="cita-rk">«{c.texto.length > 320 ? c.texto.slice(0, 320) + "…" : c.texto}»{" "}
          <a href={pdf(c.archivo, c.pagina)} target="_blank" rel="noreferrer">{c.codigo}{c.anio ? ` (${c.anio})` : ""} p. {c.pagina}</a>
          {c.lugar && <span className="ocr-bib">cerca de {c.lugar}</span>}
          {c.ocr && <span className="ocr-bib">leído de imagen · OCR</span>}</small>
      )}
      {f.boletin?.espesor.slice(0, 1).map((e, k) => (
        <small key={k} className="cita-rk">Espesor / estratos: «{e.texto.length > 220 ? e.texto.slice(0, 220) + "…" : e.texto}»{" "}
          <a href={pdf(e.archivo, e.pagina)} target="_blank" rel="noreferrer">{e.codigo} p. {e.pagina}</a></small>
      ))}
      <button className="enlace" onClick={onRanking}>Ver el ranking de {corto(material)}</button>
    </details>
  );
}
