// OBSERVACIONES DE CAMPO (31/12/2026, pedido del usuario: «en Zúñiga he encontrado dolomita en la Formación Atocongo,
// no obstante no se habla nada de ello allí»). Cada punto de campo guardado (PuntosGuardados.tsx) puede llevar una
// observación: materia prima, roca que se vio, unidad de la carta en el punto, fotos y, cuando llegue del laboratorio,
// la química. Vive SOLO en el dispositivo (localStorage + fotos en IndexedDB; entra en la copia de seguridad): el
// repositorio y el servidor son públicos y estos datos son del geólogo. Alimenta el mapa, los rankings (etiqueta y
// bloque «Tus observaciones»), la hoja de resultados y la página «Observaciones de campo» del informe.
import type { PuntoGuardado } from "./PuntosGuardados";
import { celdaEn } from "./geo";

export type Oxido = "SiO2" | "Al2O3" | "Fe2O3" | "CaO" | "MgO" | "K2O" | "Na2O" | "TiO2" | "PPC";
export const OXIDOS: Oxido[] = ["SiO2", "Al2O3", "Fe2O3", "CaO", "MgO", "K2O", "Na2O", "TiO2", "PPC"];
/** óxidos que deciden el grado de cada materia prima (los mismos del informe: informe.OXIDOS) */
export const OXIDOS_MATERIA: Record<string, Oxido[]> = {
  arena_silicea: ["SiO2", "Fe2O3", "Al2O3", "TiO2"], dolomita: ["MgO", "CaO", "Fe2O3", "SiO2"],
  caliza: ["CaO", "MgO", "Fe2O3", "SiO2"], feldespato_k: ["K2O", "Na2O", "Al2O3", "Fe2O3"],
  feldespato_na: ["Na2O", "K2O", "Al2O3", "Fe2O3"],
};
export const SUB: Record<Oxido, string> = { SiO2: "SiO₂", Al2O3: "Al₂O₃", Fe2O3: "Fe₂O₃", CaO: "CaO", MgO: "MgO", K2O: "K₂O",
  Na2O: "Na₂O", TiO2: "TiO₂", PPC: "PPC" };
export type Refractarios = "sin indicios" | "vigilar" | "riesgo" | "sin dato";
export type EstadoObs = "observado" | "muestreado" | "analizado";

export interface FotoObs { id: string; nombre: string; mini?: string }
export interface Observacion {
  materia: string;
  /** lo que se vio en el afloramiento («dolomía gris clara, masiva, en bancos de 1 m») */
  roca: string;
  /** unidad que reconoce el geólogo (por defecto, la de la carta en el punto) */
  unidad?: string;
  /** unidad de la carta en el punto (automática) y su escala */
  unidadCarta?: string;
  escalaCarta?: "1:50 000" | "1:100 000";
  descripcion?: string;
  estado: EstadoObs;
  muestra?: string;
  quimica?: Partial<Record<Oxido, number>>;
  /** caliza: Cr, Zr y TiO₂ del informe del laboratorio (sin descartarlos no hay grado «vidrio») */
  refractarios?: Refractarios;
  laboratorio?: string;
  fechaAnalisis?: string;
  fotos?: FotoObs[];
}

/** 0 = para vidrio · 1 = casi · 2 = intermedio · 3 = bajo · 4 = no sirve */
export interface Grado { grado: string; nivel: 0 | 1 | 2 | 3 | 4; nota?: string }

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** Grado químico con las MISMAS reglas que calificaron las muestras de INGEMMET del ranking de materias primas
 *  (reproducen las 102 de dolomita, las 472 de caliza y las 152 de feldespato de datos/quimica_materias.json).
 *  null = sin los óxidos que deciden o materia prima sin criterio químico (las que crea el usuario). */
export function gradoCampo(materia: string, q?: Partial<Record<Oxido, number>>, refr: Refractarios = "sin dato"): Grado | null {
  if (!q) return null;
  const si = num(q.SiO2), fe = num(q.Fe2O3), al = num(q.Al2O3), ca = num(q.CaO), mg = num(q.MgO), k = num(q.K2O), na = num(q.Na2O);
  if (materia === "arena_silicea") {
    if (si == null) return null;
    if (si >= 95 && fe != null && fe <= 0.3) return { grado: "buena", nivel: 0 };
    return si >= 90 ? { grado: "regular", nivel: 2 } : { grado: "baja", nivel: 3 };
  }
  if (materia === "dolomita") {
    if (mg == null) return null;
    if (mg >= 19 && fe != null && fe <= 0.1 && si != null && si <= 2) return { grado: "vidrio", nivel: 0 };
    if (mg >= 18 && fe != null && fe <= 0.3 && (si == null || si <= 5))
      return { grado: "casi", nivel: 1, nota: si == null ? "falta el SiO₂" : fe > 0.1 ? "Fe₂O₃ sobre 0,10 %" : undefined };
    if (mg >= 18) return { grado: "dolomítica", nivel: 2, nota: fe == null ? "falta el Fe₂O₃" : undefined };
    if (mg >= 15) return { grado: "dolomítica baja (15–18 % MgO)", nivel: 3 };
    return { grado: "caliza dolomítica (< 15 % MgO)", nivel: 4 };
  }
  if (materia === "caliza") {
    if (fe == null) return null;
    let c = fe <= 0.05 ? 1 : fe <= 0.1 ? 2 : fe <= 0.3 ? 3 : fe <= 0.5 ? 4 : 5;
    let nota: string | undefined;
    if (c === 1 && (refr !== "sin indicios" || (ca ?? 0) < 53.2 || (mg ?? 0) > 1.5)) {
      c = 2;
      nota = refr !== "sin indicios" ? "para «vidrio» falta descartar Cr, Zr y TiO₂" : (ca ?? 0) < 53.2 ? "CaO bajo 53,2 % (CaCO₃ < 95 %)" : "MgO sobre 1,5 %";
    }
    if (ca != null && ca < 50) { c = Math.max(c, 4); nota = "CaO bajo 50 %"; }
    const g = ["vidrio", "casi", "con beneficio", "beneficio fuerte", "no apta"][c - 1];
    return { grado: g, nivel: (c === 1 ? 0 : c === 2 ? 1 : c === 3 ? 2 : c === 4 ? 3 : 4) as Grado["nivel"], nota };
  }
  if (materia === "feldespato_k" || materia === "feldespato_na") {
    if (k == null && na == null) return null;
    const a = (k ?? 0) + (na ?? 0), fe_ = fe ?? 99;
    const tipo = (k ?? 0) >= (na ?? 0) ? "potásico" : "sódico";
    const otro = (materia === "feldespato_k") !== (tipo === "potásico") ? `es ${tipo}` : undefined;
    if (a >= 12 && (al ?? 0) >= 17 && fe_ <= 0.5) return { grado: "apta con beneficio", nivel: 0, nota: otro };
    if (a >= 8.5 && fe_ <= 0.5) return { grado: "prometedora (tipo aplita)", nivel: 1, nota: otro };
    if (a >= 8 && fe_ <= 1.5) return { grado: "regular (beneficio fuerte)", nivel: 2, nota: otro };
    return { grado: "baja", nivel: 3, nota: fe == null ? "falta el Fe₂O₃" : otro };
  }
  return null;
}

export const COLOR_NIVEL = ["#16a34a", "#65a30d", "#d97706", "#dc2626", "#64748b"];

/** «MgO 21,3 % · CaO 30,1 % · Fe₂O₃ 0,12 %» con los óxidos de la materia prima primero. */
export function textoQuimica(materia: string, q?: Partial<Record<Oxido, number>>): string {
  if (!q) return "";
  const orden = [...(OXIDOS_MATERIA[materia] ?? []), ...OXIDOS.filter((o) => !(OXIDOS_MATERIA[materia] ?? []).includes(o))];
  return orden.filter((o) => num(q[o]) != null).map((o) => `${SUB[o]} ${q[o]!.toLocaleString("es-PE", { maximumFractionDigits: 3 })} %`).join(" · ");
}

/** «0,12» = «0.12»; con los dos signos el último es el decimal (misma regla que las casillas de costos). */
export function leerNumero(t: string): number | undefined {
  let x = t.replace(/\s/g, "");
  if (!x) return undefined;
  if (x.includes(",") && x.includes(".")) {
    const dec = x.lastIndexOf(",") > x.lastIndexOf(".") ? "," : ".";
    x = x.split(dec === "," ? "." : ",").join("").replace(",", ".");
  } else x = x.replace(",", ".");
  const v = Number(x);
  return Number.isFinite(v) && v >= 0 ? v : undefined;
}

export interface ObsUbicada { punto: PuntoGuardado; obs: Observacion; n: number; codigo: string; grado: Grado | null }

/** Observaciones de los puntos guardados (numeradas como en «Mis puntos de campo»: la más antigua = 1). */
export function observaciones(puntos: PuntoGuardado[], materia?: string): ObsUbicada[] {
  return puntos.map((p, i) => ({ p, n: puntos.length - i })).filter(({ p }) => p.obs && (!materia || p.obs.materia === materia))
    .map(({ p, n }) => ({ punto: p, obs: p.obs!, n, codigo: celdaEn(p.lat, p.lon, "25K").codigo,
      grado: gradoCampo(p.obs!.materia, p.obs!.quimica, p.obs!.refractarios) }));
}
