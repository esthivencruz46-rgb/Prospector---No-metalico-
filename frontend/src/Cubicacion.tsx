/** TONELAJE POR SECCIONES DE UNA CONCESIÓN (31/12/2026, pedido del usuario: «una vez que selecciono la capa o las capas
 *  que quiero explotar, estimar cuántos metros cúbicos existe y cuánto pesa»). Solo en el análisis de UNA concesión
 *  (catastro, SIDEMCAT, UTM o «mi petitorio»), con las unidades elegidas en «Unidades en la Prioridad».
 *  El servidor (backend/cubicacion.py) da los m³ sobre el nivel 0 (cota de la vía más cercana) por secciones; las
 *  toneladas = m³ × peso específico promedio que pone el usuario (no hay valor de partida: depende de la roca). */
import { useMemo, useState } from "react";
import { Calculator, Download, TriangleAlert } from "lucide-react";
import { api, type Afloramiento, type Cubicacion as ResCub, type ParteCub } from "./api";
import { celdaComoPoligono, type Celda } from "./geo";
import { guardarArchivo } from "./guardar";
import { COLOR_CLASE } from "./Mapa";

const CLAVE_PE = "prospector-rmi:peso-especifico";   // {unidad: "2,65"} (vale para todas las concesiones)
const CLAVE_AJ = "prospector-rmi:cubicacion";        // {código del análisis: {espaciado, nivel0, espesor}}
const MEMORIA = new Map<string, { firma: string; r: ResCub }>();   // último resultado por análisis (esta sesión)

interface Ajustes { espaciado: number; nivel0: Record<string, number>; espesor: Record<string, number> }

function leer<T>(clave: string, defecto: T): T {
  try { return JSON.parse(localStorage.getItem(clave) || "null") ?? defecto; } catch { return defecto; }
}
function escribir(clave: string, v: unknown) {
  try { localStorage.setItem(clave, JSON.stringify(v)); } catch { /* sin almacenamiento */ }
}

/** «2,65» · «2.65» · «1.234,5» → número (con los dos signos, el último es el decimal). */
export function leerNum(t: string | undefined): number | null {
  const s = (t ?? "").trim().replace(/\s/g, "");
  if (!s) return null;
  const ic = s.lastIndexOf(","), ip = s.lastIndexOf(".");
  const limpio = ic >= 0 && ip >= 0 ? s.split(ic > ip ? "." : ",").join("").replace(",", ".") : s.replace(",", ".");
  const v = Number(limpio);
  return Number.isFinite(v) ? v : null;
}

const fmt = (v: number) => Math.round(v).toLocaleString("es-PE");
const dec = (v: number, n = 1) => v.toLocaleString("es-PE", { minimumFractionDigits: n, maximumFractionDigits: n });
const corto = (u: string) => u.replace(/^Grupo [^-]+ - /, "").replace(/^Formación /, "Fm. ").replace(/^Grupo /, "Gr. ");
/** rumbo (azimut) en el cuadrante norte, como se escribe en el campo: 109° → N71°O */
function rumboTexto(az: number): string {
  const a = ((az % 180) + 180) % 180;
  return a <= 90 ? `N${Math.round(a)}°E` : `N${Math.round(180 - a)}°O`;
}
const peValido = (v: number | null) => v != null && v >= 0.8 && v <= 5;

function textoNivel0(p: ParteCub): string {
  const n = p.nivel0;
  if (n.origen === "manual") return `${fmt(n.cota)} m (puesto a mano)`;
  if (n.origen === "sin vía") return `${fmt(n.cota)} m (cota más baja de la parte: no se halló vía)`;
  const v = n.via;
  const via = v ? `${v.tipo ?? "vía"}${v.nombre ? " " + v.nombre : ""}${v.superficie ? ` (${v.superficie})` : ""}` : "vía";
  const dist = n.m == null ? "" : n.m < 5 ? " · pasa por la parte" : ` · a ${n.m >= 1000 ? dec(n.m / 1000) + " km" : fmt(n.m) + " m"}`;
  return `${fmt(n.cota)} m · ${via}${dist}`;
}

function textoEstructura(p: ParteCub): string {
  const e = p.estructura;
  if (!e) return "Sin medidas de rumbo y buzamiento cerca";
  const de = e.origen === "misma unidad" ? "de la misma unidad" : "de unidades vecinas";
  return `Rumbo ${rumboTexto(e.rumbo)} · buzamiento ${e.buz}° al ${e.dir} · ${e.n} medida${e.n === 1 ? "" : "s"} ${de}`
    + (e.usada ? "" : " (no se usa para la base)");
}

/** CSV (; y BOM, coma decimal) con el resumen, las secciones y los tramos con su fórmula. */
export function csvCubicacion(r: ResCub, pe: Record<string, number | null>): string {
  const q = (t: unknown) => `"${String(t ?? "").replace(/"/g, '""')}"`;
  const n = (x: number | null | undefined, d = 2) => (x == null ? "" : String(Math.round(x * 10 ** d) / 10 ** d).replace(".", ","));
  const L: string[] = [];
  L.push([q("Concesión"), q(r.concesion.nombre ?? ""), q(r.concesion.codigo ?? ""), q(`${n(r.concesion.area_ha)} ha`)].join(";"));
  L.push([q("Método"), q(r.metodo)].join(";"));
  L.push([q("Fórmulas"), q(r.formulas)].join(";"));
  L.push([q("Nota"), q(r.nota)].join(";"));
  L.push("");
  L.push(["Unidad", "Tipo", "Parte", "ha", "ha sobre el nivel 0", "Cota mín. (m)", "Cota máx. (m)", "Nivel 0 (m)", "Origen del nivel 0",
    "Vía", "Distancia a la vía (m)", "Rumbo (az.)", "Buzamiento (°)", "Dirección de buzamiento", "N.º de medidas", "Medidas de",
    "Piso", "Espesor (m)", "Separación (m)", "N.º de secciones", "Volumen (m³)", "Volumen por prismas (m³)", "Diferencia (%)",
    "Peso específico (t/m³)", "Toneladas", "m³ en área prohibida", "m³ en área restringida"].map(q).join(";"));
  for (const u of r.unidades) for (const p of u.partes) {
    const v = p.nivel0.via, e = p.estructura, d = pe[u.unidad] ?? null;
    L.push([q(u.unidad), q(u.tipo_txt), n(p.n, 0), n(p.area_ha), n(p.area_sobre_nivel0_ha), n(p.cota_min, 0), n(p.cota_max, 0), n(p.nivel0.cota, 1),
      q(p.nivel0.origen), q(v ? `${v.tipo ?? ""} ${v.nombre ?? ""}`.trim() : ""), n(p.nivel0.m, 0), n(e?.rumbo, 0), n(e?.buz, 0), q(e?.dir ?? ""),
      n(e?.n, 0), q(e?.origen ?? ""), q(p.piso), n(u.espesor_m, 1), n(p.d_m, 1), n(p.n_secciones, 0), n(p.volumen_m3, 0),
      n(p.volumen_prismas_m3, 0), n(p.dif_pct, 1), n(d), d ? n(p.volumen_m3 * d, 0) : "", n(p.prohibido_m3, 0), n(p.restringido_m3, 0)].join(";"));
  }
  const tt = r.unidades.reduce((s, u) => s + (pe[u.unidad] ? u.volumen_m3 * (pe[u.unidad] as number) : 0), 0);
  L.push([q("TOTAL"), "", "", n(r.total.area_ha), "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", n(r.total.volumen_m3, 0),
    n(r.total.volumen_prismas_m3, 0), "", "", tt ? n(tt, 0) : "", n(r.total.prohibido_m3, 0), n(r.total.restringido_m3, 0)].join(";"));
  L.push("");
  L.push(["Unidad", "Parte", "Sección", "Posición (m)", "Área (m²)", "Ancho (m)", "Alto máx. (m)"].map(q).join(";"));
  for (const u of r.unidades) for (const p of u.partes) for (const s of p.secciones)
    L.push([q(u.unidad), n(p.n, 0), n(s.n, 0), n(s.posicion_m, 1), n(s.area_m2, 0), n(s.ancho_m, 0), n(s.alto_max_m, 1)].join(";"));
  L.push("");
  L.push(["Unidad", "Parte", "De la sección", "A la sección", "Distancia d (m)", "A1 (m²)", "A2 (m²)", "Diferencia (%)", "Fórmula", "Volumen (m³)"].map(q).join(";"));
  for (const u of r.unidades) for (const p of u.partes) for (const t of p.tramos)
    L.push([q(u.unidad), n(p.n, 0), n(t.de, 0), n(t.a, 0), n(t.d_m, 1), n(t.a1_m2, 0), n(t.a2_m2, 0), n(t.dif_pct, 1), q(t.formula), n(t.volumen_m3, 0)].join(";"));
  return "\ufeff" + L.join("\r\n");
}

export default function CubicacionConcesion(p: { area: Celda; zonas: Afloramiento[] }) {
  const clave = p.area.codigo;
  const [pe, setPe] = useState<Record<string, string>>(() => leer(CLAVE_PE, {}));
  const [aj, setAj] = useState<Ajustes>(() => ({ espaciado: 0, nivel0: {}, espesor: {}, ...(leer<Record<string, Partial<Ajustes>>>(CLAVE_AJ, {})[clave] ?? {}) }));
  const [espTxt, setEspTxt] = useState<Record<string, string>>(() => Object.fromEntries(Object.entries(aj.espesor).map(([k, v]) => [k, String(v).replace(".", ",")])));
  const [n0Txt, setN0Txt] = useState<Record<string, string>>(() => Object.fromEntries(Object.entries(aj.nivel0).map(([k, v]) => [k, String(v).replace(".", ",")])));
  const [hecho, setHecho] = useState(() => MEMORIA.get(clave) ?? null);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const unidades = useMemo(() => {
    const m = new Map<string, { ha: number; clase: string }>();
    for (const z of p.zonas) {
      const u = m.get(z.unidad);
      if (!u) m.set(z.unidad, { ha: z.area_ha, clase: z.clase });
      else { u.ha += z.area_ha; if (z.clase < u.clase) u.clase = z.clase; }
    }
    return [...m.entries()];
  }, [p.zonas]);
  const peNum = useMemo(() => Object.fromEntries(unidades.map(([u]) => [u, leerNum(pe[u])])), [unidades, pe]);
  const firma = JSON.stringify([unidades.map(([u]) => u).sort(), aj]);
  const r = hecho?.r ?? null;
  const vieja = !!hecho && hecho.firma !== firma;

  function guardarAj(n: Ajustes) {
    setAj(n);
    const todo = leer<Record<string, Ajustes>>(CLAVE_AJ, {});
    todo[clave] = n;
    escribir(CLAVE_AJ, todo);
  }
  function cambiarPe(u: string, t: string) {
    const n = { ...pe, [u]: t };
    setPe(n);
    escribir(CLAVE_PE, n);
  }
  function cambiarEspesor(u: string, t: string) {
    setEspTxt({ ...espTxt, [u]: t });
    const v = leerNum(t);
    const e = { ...aj.espesor };
    if (v != null && v >= 0.5 && v <= 3000) e[u] = v; else delete e[u];
    guardarAj({ ...aj, espesor: e });
  }
  function cambiarNivel0(k: string, t: string) {
    setN0Txt({ ...n0Txt, [k]: t });
    const v = leerNum(t);
    const n = { ...aj.nivel0 };
    if (v != null && v >= -500 && v <= 7000) n[k] = v; else delete n[k];
    guardarAj({ ...aj, nivel0: n });
  }

  async function calcular() {
    if (!p.zonas.length || cargando) return;
    setCargando(true);
    setError(null);
    const anillo = celdaComoPoligono(p.area).map(([x, y]) => [x, y]);
    const [a0, aN] = [anillo[0], anillo[anillo.length - 1]];
    if (a0[0] !== aN[0] || a0[1] !== aN[1]) anillo.push([a0[0], a0[1]]);
    const f = firma;
    try {
      const x = await api.cubicacion({
        concesion: { codigo: p.area.codigo, nombre: p.area.nombre, geometria: { type: "Polygon", coordinates: [anillo] } },
        zonas: p.zonas.map((z) => ({ id: z.id, unidad: z.unidad, clase: z.clase, escala: z.escala, geometria: z.geometria,
          litologia: z.litologia, descripcion: z.descripcion, roca_dominante: z.roca_dominante, area_ha: z.area_ha })),
        espaciado: aj.espaciado, nivel0: aj.nivel0, espesor: aj.espesor,
      });
      const h = { firma: f, r: x };
      MEMORIA.set(clave, h);
      setHecho(h);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCargando(false);
    }
  }

  async function excel() {
    if (!r) return;
    const nombre = `Tonelaje_${(p.area.nombre || p.area.codigo).replace(/\s+/g, "_")}.csv`;
    await guardarArchivo(new Blob([csvCubicacion(r, peNum)], { type: "text/csv;charset=utf-8" }), nombre);
  }

  const tonUnidad = (u: string, m3: number) => (peValido(peNum[u]) ? m3 * (peNum[u] as number) : null);
  const faltan = r ? r.unidades.filter((u) => u.volumen_m3 > 0 && !peValido(peNum[u.unidad])).map((u) => corto(u.unidad)) : [];
  const totalT = r ? r.unidades.reduce((s, u) => s + (tonUnidad(u.unidad, u.volumen_m3) ?? 0), 0) : 0;

  return (
    <details className="plegable cubicacion" open={!!r || undefined}>
      <summary><b><Calculator size={14} /> Tonelaje por secciones</b>
        <small>{r ? `${fmt(r.total.volumen_m3)} m³${totalT ? ` · ${fmt(totalT)} t` : ""}${vieja ? " · datos cambiados" : ""}` : "m³ y toneladas de las unidades elegidas, solo en la concesión"}</small></summary>
      {!p.zonas.length ? <small className="cub-nota">Elige al menos una unidad en «Unidades en la Prioridad».</small> : <>
        <div className="cub-unidades">
          {unidades.map(([u, d]) => {
            const v = peNum[u];
            return (
              <div key={u} className="cub-unidad">
                <span className="cub-nom"><span className="badge" style={{ background: COLOR_CLASE[d.clase as keyof typeof COLOR_CLASE] }}>{d.clase}</span>
                  {corto(u)} <small>{fmt(d.ha)} ha</small></span>
                <label>Peso específico promedio
                  <span className="cub-campo"><input inputMode="decimal" placeholder="ej. 2,6" title="Peso específico promedio de la roca o el depósito (t/m³): lo da el laboratorio o la bibliografía" value={pe[u] ?? ""}
                    className={pe[u] && !peValido(v) ? "mal" : ""} onChange={(e) => cambiarPe(u, e.target.value)} /> t/m³</span></label>
                <label>Espesor (opcional)
                  <span className="cub-campo"><input inputMode="decimal" placeholder="auto" title="Espesor verdadero de la capa (m). Vacío = el de la carta (GROSOR) o el típico del depósito; sin ninguno, toda la columna hasta el nivel 0" value={espTxt[u] ?? ""}
                    onChange={(e) => cambiarEspesor(u, e.target.value)} /> m</span></label>
              </div>
            );
          })}
        </div>
        <div className="cub-fila">
          <label>Secciones
            <select value={aj.espaciado} onChange={(e) => guardarAj({ ...aj, espaciado: Number(e.target.value) })}>
              <option value={0}>Automática (25–100 m)</option>
              <option value={25}>Cada 25 m</option>
              <option value={50}>Cada 50 m</option>
              <option value={100}>Cada 100 m</option>
            </select></label>
          <button className="primario" disabled={cargando} onClick={calcular}>
            <Calculator size={14} /> {cargando ? "Calculando… (hasta 1 min)" : r ? "Volver a calcular" : "Calcular tonelaje"}</button>
        </div>
        <small className="cub-nota">Nivel 0 = cota de la vía más cercana a cada parte: solo cuenta la roca que aflora por encima. Se cambia en el resultado.</small>
        {error && <small className="cub-error"><TriangleAlert size={13} /> {error}</small>}
      </>}
      {r && <div className={vieja ? "cub-res vieja" : "cub-res"}>
        {vieja && <small className="cub-aviso">Cambiaste las unidades o los datos: pulsa «Volver a calcular».</small>}
        <div className="cub-kpis">
          <span><b className="eti-kpi">Volumen</b><b className="cub-cifra">{fmt(r.total.volumen_m3)}</b><small>m³ sobre el nivel 0</small></span>
          <span><b className="eti-kpi">Tonelaje</b>
            {totalT ? <><b className="cub-cifra">{fmt(totalT)}</b><small>t</small></>
              : <small>Pon el peso específico promedio de cada unidad</small>}</span>
        </div>
        {faltan.length > 0 && totalT > 0 && <small className="cub-aviso">Falta el peso específico de {faltan.join(", ")}.</small>}
        {(r.total.prohibido_m3 > 0 || r.total.restringido_m3 > 0) && <small className="cub-aviso">
          {r.total.prohibido_m3 > 0 && <>{fmt(r.total.prohibido_m3)} m³ en área prohibida ({r.total.areas_prohibidas.join(", ")}): no se pueden explotar. </>}
          {r.total.restringido_m3 > 0 && <>{fmt(r.total.restringido_m3)} m³ en área restringida ({r.total.areas_restringidas.join(", ")}): necesitan permiso.</>}
        </small>}
        {r.avisos.map((a) => <small key={a} className="cub-aviso"><TriangleAlert size={12} /> {a}</small>)}
        {r.unidades.map((u) => {
          const t = tonUnidad(u.unidad, u.volumen_m3);
          return (
            <div key={u.unidad} className="cub-u">
              <div className="cub-u-tit"><b>{corto(u.unidad)}</b>
                <span className="cub-u-cifras">{fmt(u.volumen_m3)} m³{t != null ? ` · ${fmt(t)} t` : ""}</span></div>
              <small className="cub-u-sub">{u.tipo_txt} · {dec(u.area_ha)} ha en la concesión
                {u.espesor_m ? ` · espesor ${fmt(u.espesor_m)} m (${u.espesor_origen})` : ""}
                {u.omitidas_ha > 0 ? ` · ${dec(u.omitidas_ha)} ha en retazos no calculados` : ""}</small>
              {u.avisos.map((a) => <small key={a} className="cub-aviso"><TriangleAlert size={12} /> {a}</small>)}
              {u.partes.map((pt) => {
                const tp = tonUnidad(u.unidad, pt.volumen_m3);
                const formulas = pt.tramos.reduce<Record<string, number>>((s, x) => (x.formula === "—" ? s : { ...s, [x.formula]: (s[x.formula] ?? 0) + 1 }), {});
                return (
                  <div key={pt.clave} className="cub-parte">
                    {u.partes.length > 1 && <b className="cub-p-tit">Parte {pt.n}</b>}
                    <div className="cub-dato"><span>Área</span><span>{dec(pt.area_ha)} ha ({dec(pt.area_sobre_nivel0_ha)} ha sobre el nivel 0)
                      {pt.cota_min != null ? ` · cotas ${fmt(pt.cota_min)}–${fmt(pt.cota_max ?? pt.cota_min)} m` : ""}</span></div>
                    <div className="cub-dato"><span>Nivel 0</span><span>{textoNivel0(pt)}
                      <span className="cub-campo n0"><input inputMode="decimal" placeholder="a mano" title="Cota del nivel 0 puesta a mano (m); vacío = la de la vía más cercana" value={n0Txt[pt.clave] ?? ""}
                        onChange={(e) => cambiarNivel0(pt.clave, e.target.value)} /> m</span></span></div>
                    <div className="cub-dato"><span>Capas</span><span>{textoEstructura(pt)}</span></div>
                    <div className="cub-dato"><span>Piso</span><span>{pt.piso}</span></div>
                    <div className="cub-dato"><span>Volumen</span><span><b>{fmt(pt.volumen_m3)} m³</b>{tp != null ? <b> · {fmt(tp)} t</b> : null}
                      {" "}· {pt.n_secciones} secciones cada {dec(pt.d_m)} m · espesor medio {dec(pt.espesor_medio_m)} m</span></div>
                    {pt.avisos.map((a) => <small key={a} className="cub-aviso"><TriangleAlert size={12} /> {a}</small>)}
                    <details className="cub-tablas">
                      <summary>Secciones y fórmulas · comprobación por prismas: {fmt(pt.volumen_prismas_m3)} m³ (difiere {dec(pt.dif_pct)} %)</summary>
                      <small className="cub-nota">{Object.entries(formulas).map(([k, v]) => `${v} tramo${v === 1 ? "" : "s"} por ${k}`).join(" · ") || "Sin volumen sobre el nivel 0"}</small>
                      <div className="cub-scroll">
                        <table className="tabla-cub">
                          <thead><tr><th>Sección</th><th>Posición (m)</th><th>Área (m²)</th><th>Ancho (m)</th><th>Alto máx. (m)</th></tr></thead>
                          <tbody>{pt.secciones.map((s) => <tr key={s.n}><td>{s.n}</td><td>{dec(s.posicion_m)}</td><td>{fmt(s.area_m2)}</td><td>{fmt(s.ancho_m)}</td><td>{dec(s.alto_max_m)}</td></tr>)}</tbody>
                        </table>
                        <table className="tabla-cub">
                          <thead><tr><th>Tramo</th><th>d (m)</th><th>A1 (m²)</th><th>A2 (m²)</th><th>Dif. (%)</th><th>Fórmula</th><th>Volumen (m³)</th></tr></thead>
                          <tbody>{pt.tramos.map((x) => <tr key={x.de}><td>{x.de}–{x.a}</td><td>{dec(x.d_m)}</td><td>{fmt(x.a1_m2)}</td><td>{fmt(x.a2_m2)}</td>
                            <td>{dec(x.dif_pct)}</td><td className="nom">{x.formula === "—" ? "sin área" : x.formula}</td><td>{fmt(x.volumen_m3)}</td></tr>)}</tbody>
                        </table>
                      </div>
                    </details>
                  </div>
                );
              })}
            </div>
          );
        })}
        <small className="cub-metodo"><b>Método.</b> {r.metodo} {r.formulas}</small>
        <small className="cub-metodo"><b>Toneladas</b> = m³ × peso específico promedio que pones para cada unidad. {r.nota}</small>
        <small className="cub-metodo">Fuentes: {r.fuentes.join(" · ")} · {dec(r.segundos)} s</small>
        <div className="cub-fila"><button onClick={excel}><Download size={14} /> Excel (secciones y fórmulas)</button></div>
      </div>}
    </details>
  );
}
