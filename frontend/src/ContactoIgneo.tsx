// CONTACTO ÍGNEO (31/12/2026, pedido del usuario: «las dolomías se forman por metasomatismo… si la formación tiene a los
// alrededores roca intrusiva o volcánica, siempre y cuando haya sido DESPUÉS de la carbonatada»). Backend contacto.py
// (datos precalculados para todo el Perú por scripts/contacto_igneo.py con la edad de cada polígono de la carta
// 1:50 000): para cada unidad carbonatada, las ígneas MÁS JÓVENES a ≤ 3 km (tipo, código, edad, distancia) y las
// hectáreas a ≤ 1 km (aureola). Es un indicio para dolomita y caliza: NO cambia P1–P3 ni el orden de los rankings.
import { useEffect, useState } from "react";
import { Flame } from "lucide-react";
import { API_URL, pedirCrudo } from "./api";

export const MATERIAS_CONTACTO = ["dolomita", "caliza"];
type Clase = "seg" | "pos" | "vol";
export interface IgneaContacto {
  unidad: string; codigo: string; tipo: "intrusivo" | "subvolcanico" | "volcanico"; edad: [number | null, number | null] | null;
  relacion: "joven" | "posible" | "antiguo"; clase?: Clase; m: number; escala?: string; texto?: string; roca?: string;
}
export interface UnidadContacto {
  unidad: string; codigo: string; edad: [number, number] | null; ha: number; aureola: Record<Clase, number>; alteracion_ha: number;
  igneas: IgneaContacto[]; antiguas: IgneaContacto[]; huellas: string[]; dolomia_carta: boolean; pucara: boolean;
  escala: string; categoria?: "" | "A" | "B" | "C";
}
/** Resumen que el backend pone en cada fila del ranking de dolomita y caliza (`contacto`). */
export interface ContactoResumen {
  cat: "" | "A" | "B" | "C"; cat_celda: string; unidad: string; codigo_unidad: string; edad_unidad: [number, number] | null;
  misma_unidad: boolean; ha: number; aureola_ha: number; aureola_vol_ha: number; huellas: string[]; pucara: boolean;
  ignea?: string; codigo_ignea?: string; tipo?: string; edad_ignea?: [number, number] | null; relacion?: string; clase?: Clase;
  m?: number; texto?: string; aviso?: string;
}
interface HierroBanda { banda: string; dolomias: number; fe2o3_mediana: number | null; fe2o3_hasta_030: number; pucara: number }
interface CeldaContacto {
  codigo: string; carbonato_ha: number; aureola_ha: Record<Clase, number>; alteracion_ha: number; categoria: "" | "A" | "B" | "C";
  unidades: UnidadContacto[]; aviso: string; metodo: { fecha?: string; hierro_dolomias?: HierroBanda[] };
}

export type FiltroContacto = "" | "A" | "AB" | "ABC";
export const OPCIONES_CONTACTO: [FiltroContacto, string][] = [
  ["", "No filtrar"], ["A", "Intrusivo más joven"], ["AB", "Intrusivo (seguro o posible)"], ["ABC", "Intrusivo o volcánico"]];
export const pasaContacto = (c: ContactoResumen | null | undefined, filtro: FiltroContacto) =>
  !filtro || (!!c?.cat && filtro.includes(c.cat));

const corto = (u: string | undefined) => (u ?? "").replace(/^S[uú]per\s*Unidad\s+/i, "S.U. ").replace(/^Formaci[oó]n\s+/i, "Fm. ")
  .replace(/^Grupo\s+/i, "Gr. ");
const num = (v: number) => v.toLocaleString("es-PE", { maximumFractionDigits: 0 });
const edad = (e: [number | null, number | null] | null | undefined) => {
  if (!e || e[0] == null || e[1] == null) return "sin edad";
  const f = (x: number) => (x >= 10 ? x.toFixed(0) : x.toLocaleString("es-PE", { maximumFractionDigits: 1 }));
  return Math.abs(e[1] - e[0]) > 0.05 ? `${f(e[0])}–${f(e[1])} Ma` : `${f(e[0])} Ma`;
};
const distancia = (m: number) => (m <= 100 ? "en contacto" : m < 1000 ? `a ${Math.round(m / 10) * 10} m`
  : `a ${(m / 1000).toLocaleString("es-PE", { maximumFractionDigits: 1 })} km`);
export const NOMBRE_CLASE: Record<Clase, string> = {
  seg: "Intrusivo más joven", pos: "Intrusivo posiblemente más joven", vol: "Volcánico más joven" };
const TIPO: Record<string, string> = { intrusivo: "intrusivo", subvolcanico: "subvolcánico", volcanico: "volcánico" };
/** «Súper Unidad Tiabaya» → «S.U. Tiabaya»; las «Sin denominación», con su roca («Diorita sin nombre»). */
export const nombreIgnea = (i: { unidad: string; roca?: string; tipo?: string }) => /^(sin denominaci|unidad sin nombre|sin nombre)/i.test(i.unidad)
  ? (() => { const r = i.roca || TIPO[i.tipo ?? ""] || "cuerpo"; return r[0].toUpperCase() + r.slice(1) + " sin nombre"; })() : corto(i.unidad);
/** Aviso corto según la materia prima (el largo va en la tira de la cuadrícula). */
export const AVISO_CORTO: Record<string, string> = {
  dolomita: "suele ser dolomita con hierro: verificar el Fe₂O₃", caliza: "posible mármol o skarn: verificar la pureza" };

/** Columnas del CSV del ranking. */
export const CAB_CSV_CONTACTO = "ignea_mas_joven;codigo_ignea;tipo_ignea;edad_ignea_ma;relacion_edad;distancia_m;categoria_contacto;aureola_ha;unidad_carbonatada";
export const csvContacto = (c?: ContactoResumen | null) => !c || !c.ignea ? ["", "", "", "", "", "", c?.cat ?? "", "", c?.unidad ?? ""]
  : [c.ignea, c.codigo_ignea ?? "", TIPO[c.tipo ?? ""] ?? c.tipo ?? "", edad(c.edad_ignea), c.relacion ?? "", c.m ?? "", c.cat,
    c.aureola_ha || "", c.unidad];

/** Etiqueta de la fila del ranking: «Intrusivo más joven: S.U. Tiabaya, 72–100 Ma, en contacto». */
export function EtiquetaContacto({ c, material }: { c?: ContactoResumen | null; material: string }) {
  if (!c || !c.cat || !c.texto || !c.clase) return null;
  const titulo = `${c.unidad}${c.codigo_unidad ? ` [${c.codigo_unidad}]` : ""} (${edad(c.edad_unidad)}) junto a ${c.ignea}`
    + `${c.codigo_ignea ? ` [${c.codigo_ignea}]` : ""} (${TIPO[c.tipo ?? ""] ?? c.tipo}, ${edad(c.edad_ignea)}): la ígnea es `
    + (c.relacion === "joven" ? "más joven con certeza" : "posiblemente más joven (las edades se superponen)")
    + `. ${num(c.aureola_ha + c.aureola_vol_ha)} ha del carbonato a ≤ 1 km. Indicio de alteración de contacto, no prueba.`;
  return (
    <small className={`contacto-rk cat-${c.cat}`} title={titulo}>
      <Flame size={11} /> {NOMBRE_CLASE[c.clase]}: <b>{c.texto}</b>
      {c.misma_unidad ? "" : <> · en {corto(c.unidad)}</>}
      {c.aureola_ha > 0 && <> · {num(c.aureola_ha)} ha a ≤ 1 km</>}
      {c.aviso && AVISO_CORTO[material] && <span className="aviso-contacto"> · {AVISO_CORTO[material]}</span>}
    </small>
  );
}

interface AreaContacto {
  area_ha: number;
  unidades: { unidad: string; codigo: string; edad: [number, number] | null; aureola: Record<Clase, number>;
    igneas: (IgneaContacto & { nombre?: string })[] }[];
}

/** Tira de la hoja de resultados: unidades carbonatadas de la cuadrícula con sus ígneas más jóvenes (y las descartadas).
 *  En el análisis de una concesión o petitorio (`poligono`, anillo lon/lat) dice además cuánta aureola cae DENTRO. */
export function ContactoCelda({ codigo, material, poligono }: { codigo: string; material: string; poligono?: number[][] | null }) {
  const [d, setD] = useState<CeldaContacto | null>(null);
  const [area, setArea] = useState<AreaContacto | null>(null);
  const clavePol = poligono && poligono.length >= 3 ? JSON.stringify(poligono) : "";
  useEffect(() => {
    let vivo = true;
    setD(null);
    pedirCrudo(`${API_URL}/contacto/celda/${encodeURIComponent(codigo)}?materia=${encodeURIComponent(material)}`)
      .then((r) => (r.ok ? r.json() : null)).then((x) => { if (vivo) setD(x); }).catch(() => { /* sin datos: no se muestra */ });
    return () => { vivo = false; };
  }, [codigo, material]);
  useEffect(() => {
    let vivo = true;
    setArea(null);
    if (!clavePol) return;
    pedirCrudo(`${API_URL}/contacto/area`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ geometria: { type: "Polygon", coordinates: [JSON.parse(clavePol)] } }) })
      .then((r) => (r.ok ? r.json() : null)).then((x) => { if (vivo) setArea(x); }).catch(() => { /* sin datos */ });
    return () => { vivo = false; };
  }, [clavePol]);
  if (!d || !d.unidades.length) return null;
  const cat = d.categoria;
  const u0 = d.unidades[0];
  const i0 = u0.igneas[0];
  const fe = d.metodo.hierro_dolomias ?? [];
  const fe1 = fe.find((b) => b.banda.startsWith("≤ 1")), fe3 = fe.find((b) => b.banda.startsWith("3"));
  const aur = d.aureola_ha.seg + d.aureola_ha.pos;
  return (
    <details className={`plegable materia-celda contacto-celda cat-${cat || "0"}`}>
      <summary>
        <b><Flame size={12} /> Ígnea más joven: {cat === "A" ? "intrusivo en la aureola" : cat === "B" ? "intrusivo posiblemente más joven"
          : cat === "C" ? "solo volcánico más joven" : "ninguna a ≤ 1 km del carbonato"}</b>
        <small>{i0 ? `${corto(u0.unidad)} · ${i0.texto ?? ""}` : `${num(d.carbonato_ha)} ha de carbonato sin ígnea más joven a ≤ 3 km`}
          {aur >= 1 ? ` · ${num(aur)} ha en la aureola` : ""}</small>
      </summary>
      {area && (
        <small className="motivo-mt">{area.unidades.length
          ? <>Dentro del área analizada ({num(area.area_ha)} ha): {area.unidades.map((u) => {
              const h = u.aureola.seg + u.aureola.pos + u.aureola.vol;
              const i = u.igneas[0];
              return `${corto(u.unidad)} ${num(h)} ha a ≤ 1 km${i ? ` de ${i.nombre ?? corto(i.unidad)} (${edad(i.edad)})` : ""}`;
            }).join(" · ")}</>
          : <>Dentro del área analizada ({num(area.area_ha)} ha) ningún carbonato está a ≤ 1 km de una ígnea más joven.</>}</small>
      )}
      {d.unidades.slice(0, 6).map((u, k) => (
        <div key={k} className="unidad-contacto">
          <small className="motivo-mt"><b>{u.unidad}</b>{u.codigo ? ` [${u.codigo}]` : ""} · {edad(u.edad)} · {num(u.ha)} ha
            {u.escala === "100K" ? " · carta 1:100 000" : ""}{u.pucara ? " · Grupo Pucará (dolomía sedimentaria)" : ""}
            {u.dolomia_carta ? " · la carta nombra dolomía" : ""}</small>
          {(u.aureola.seg + u.aureola.pos + u.aureola.vol) >= 0.5 && (
            <small className="aur-contacto">A ≤ 1 km de la ígnea: {u.aureola.seg >= 0.5 && <span className="cat-A">{num(u.aureola.seg)} ha intrusivo más joven</span>}
              {u.aureola.pos >= 0.5 && <span className="cat-B">{num(u.aureola.pos)} ha posiblemente más joven</span>}
              {u.aureola.vol >= 0.5 && <span className="cat-C">{num(u.aureola.vol)} ha solo volcánico</span>}
              {u.alteracion_ha >= 0.5 && <span>{num(u.alteracion_ha)} ha junto a alteración hidrotermal cartografiada</span>}</small>
          )}
          {u.igneas.map((i, j) => (
            <small key={j} className={`ign-contacto cat-${i.clase === "seg" ? "A" : i.clase === "pos" ? "B" : "C"}`}>
              {nombreIgnea(i)}{i.codigo ? ` [${i.codigo}]` : ""} — {TIPO[i.tipo] ?? i.tipo}, {edad(i.edad)}, {distancia(i.m)}
              {" · "}{i.relacion === "joven" ? "más joven" : "posiblemente más joven"}{i.escala === "100K" ? " (1:100 000)" : ""}</small>
          ))}
          {u.antiguas.length > 0 && (
            <small className="otras-mt">Descartadas por ser más antiguas que el carbonato: {u.antiguas.map((i) =>
              `${nombreIgnea(i)} (${edad(i.edad)}, ${distancia(i.m)})`).join(" · ")}</small>
          )}
          {u.huellas.length > 0 && <small className="otras-mt">La carta menciona: {u.huellas.join(", ")}</small>}
        </div>
      ))}
      {d.aviso && <small className="aviso-contacto bloque">{d.aviso}</small>}
      {material === "dolomita" && fe1 && fe3 && fe1.fe2o3_mediana != null && fe3.fe2o3_mediana != null && (
        <small className="otras-mt">Química de INGEMMET (dolomías con MgO ≥ 15 %): a ≤ 1 km de un intrusivo más joven, Fe₂O₃ mediano
          {" "}{fe1.fe2o3_mediana.toLocaleString("es-PE")} % ({fe1.dolomias} muestras); a 3–10 km,
          {" "}{fe3.fe2o3_mediana.toLocaleString("es-PE")} % ({fe3.dolomias}).</small>
      )}
      <small className="nota-pet">Edades de la carta 1:50 000 de INGEMMET (GEOCATMIN; la 1:100 000 solo donde no hay 1:50 000).
        Solo cuentan las ígneas MÁS JÓVENES que el carbonato (las más antiguas no pudieron alterarlo). Aureola = carbonato a ≤ 1 km.
        Es un indicio para buscar en campo, no una prueba de dolomitización ni de mármol: confirmar con química.</small>
    </details>
  );
}
