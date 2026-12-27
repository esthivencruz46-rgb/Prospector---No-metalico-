// COSTO PUESTO EN PLANTA (26/12/2026, pedido del usuario: «costo por tonelaje, fletes, transporte a planta; si antes hay
// una zona de almacén o acopio, también se suma ese costo»). Cálculo en el navegador con parámetros que el usuario
// edita (valores de partida REFERENCIALES; deben reemplazarse por cotizaciones reales):
//   extracción / rendimiento + beneficio + flete en trocha + flete en carretera + acopio (manipuleo y patio)
//   + acceso nuevo para el tramo sin vía (amortizado) + derecho de vigencia (US$ 3/ha/año) por tonelada.
// La ruta es la de rutas.py (planta → punto): km de pista, trocha y a pie.

export type TipoMaterial = "arena" | "roca";
export type Acopio = "ninguno" | "pie_carretera" | "planta";

export interface ParamCostos {
  extraccion: Record<TipoMaterial, number>;     // US$ por t extraída (carguío; en roca, perforación y voladura)
  beneficio: Record<TipoMaterial, number>;      // US$ por t de producto (zarandeo/lavado; en roca, chancado y molienda)
  rendimiento: Record<TipoMaterial, number>;    // % de producto por t extraída
  flete_pista: number;                          // US$ por t·km en carretera asfaltada (camión de 30 t)
  flete_trocha: number;                         // US$ por t·km en trocha o afirmado (volquete)
  acopio: Acopio;                               // dónde se juntan y transbordan las toneladas
  acopio_manipuleo: number;                     // US$/t: descarga, apilado y carga
  acopio_patio: number;                         // US$/t: alquiler del patio o almacén
  acceso_km: number;                            // US$ por km de trocha nueva (tramo sin vía)
  produccion: number;                           // t de producto por año
  anos: number;                                 // años para amortizar el acceso
  ha_derecho: number;                           // ha del derecho minero (vigencia US$ 3/ha/año)
  precio_actual: number;                        // US$/t puesto en planta que se paga hoy (0 = sin dato)
}

export const COSTOS_DEFECTO: ParamCostos = {
  extraccion: { arena: 2.0, roca: 5.0 },
  beneficio: { arena: 3.0, roca: 8.0 },
  rendimiento: { arena: 85, roca: 70 },
  flete_pista: 0.06,
  flete_trocha: 0.15,
  acopio: "pie_carretera",
  acopio_manipuleo: 1.0,
  acopio_patio: 0.5,
  acceso_km: 20000,
  produccion: 100000,
  anos: 10,
  ha_derecho: 300,
  precio_actual: 0,
};

const CLAVE = "prospector-rmi:costos";

export function leerCostos(): ParamCostos {
  try {
    const x = JSON.parse(localStorage.getItem(CLAVE) ?? "null");
    if (x && typeof x === "object") {
      return { ...COSTOS_DEFECTO, ...x,
        extraccion: { ...COSTOS_DEFECTO.extraccion, ...(x.extraccion ?? {}) },
        beneficio: { ...COSTOS_DEFECTO.beneficio, ...(x.beneficio ?? {}) },
        rendimiento: { ...COSTOS_DEFECTO.rendimiento, ...(x.rendimiento ?? {}) } };
    }
  } catch { /* sin almacenamiento */ }
  return COSTOS_DEFECTO;
}

export function guardarCostos(p: ParamCostos) {
  try { localStorage.setItem(CLAVE, JSON.stringify(p)); } catch { /* sin almacenamiento */ }
  window.dispatchEvent(new Event("prospector-costos"));
}

/** Km por tipo de vía de una ruta (planta → punto). */
export interface KmRuta { pista: number; trocha: number; a_pie: number; estimada?: boolean }

export interface Partida { concepto: string; usd_t: number; detalle: string }
export interface CostoPlanta {
  total: number; partidas: Partida[]; tipo: TipoMaterial; km: KmRuta;
  /** diferencia con el precio actual (negativo = más barato que hoy); null sin precio actual */
  frente_actual: number | null;
}

const r2 = (v: number) => Math.round(v * 100) / 100;
const n0 = (v: number) => v.toLocaleString("es-PE", { maximumFractionDigits: 0 });
const n1 = (v: number) => v.toLocaleString("es-PE", { maximumFractionDigits: 1 });
const n2 = (v: number) => v.toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 3 });

/** Arena suelta (depósito eólico o aluvial) o roca (arenisca, cuarcita, caliza, dolomía, feldespato…). */
export function tipoMaterial(texto: string | null | undefined, materia = "arena_silicea"): TipoMaterial {
  if (materia && materia !== "arena_silicea") return "roca";
  return /\barenas?\b|e[oó]lic|duna|dep[oó]sito/i.test(texto ?? "") && !/arenisca/i.test(texto ?? "") ? "arena" : "roca";
}

export function costoPlanta(km: KmRuta, tipo: TipoMaterial, p: ParamCostos = leerCostos()): CostoPlanta {
  const rend = Math.max(1, Math.min(100, p.rendimiento[tipo])) / 100;
  const prod = Math.max(1, p.produccion);
  const partidas: Partida[] = [
    { concepto: "Extracción", usd_t: p.extraccion[tipo] / rend,
      detalle: `US$ ${n2(p.extraccion[tipo])}/t extraída ÷ rendimiento ${n0(rend * 100)} %` },
    { concepto: tipo === "arena" ? "Beneficio (zarandeo y lavado)" : "Beneficio (chancado y molienda)", usd_t: p.beneficio[tipo],
      detalle: `US$ ${n2(p.beneficio[tipo])}/t de producto` },
  ];
  const trocha = km.trocha + km.a_pie;
  if (trocha > 0) {
    partidas.push({ concepto: "Flete en trocha", usd_t: trocha * p.flete_trocha,
      detalle: `${n1(trocha)} km × US$ ${n2(p.flete_trocha)}/t·km${km.a_pie > 0 ? ` (incluye ${n1(km.a_pie)} km hoy sin vía)` : ""}` });
  }
  if (km.pista > 0) {
    partidas.push({ concepto: "Flete en carretera", usd_t: km.pista * p.flete_pista,
      detalle: `${n1(km.pista)} km × US$ ${n2(p.flete_pista)}/t·km${km.estimada ? " (distancia estimada: recta × 1,35)" : ""}` });
  }
  if (p.acopio !== "ninguno") {
    partidas.push({ concepto: p.acopio === "planta" ? "Acopio en la planta" : "Acopio al pie de la carretera (transbordo)",
      usd_t: p.acopio_manipuleo + p.acopio_patio,
      detalle: `manipuleo US$ ${n2(p.acopio_manipuleo)}/t + patio US$ ${n2(p.acopio_patio)}/t` });
  }
  if (km.a_pie > 0 && p.acceso_km > 0) {
    partidas.push({ concepto: "Acceso nuevo (amortizado)", usd_t: (km.a_pie * p.acceso_km) / (prod * Math.max(1, p.anos)),
      detalle: `${n1(km.a_pie)} km × US$ ${n0(p.acceso_km)}/km ÷ (${n0(prod)} t/año × ${p.anos} años)` });
  }
  if (p.ha_derecho > 0) {
    partidas.push({ concepto: "Derecho de vigencia", usd_t: (p.ha_derecho * 3) / prod,
      detalle: `${n0(p.ha_derecho)} ha × US$ 3/año ÷ ${n0(prod)} t/año` });
  }
  const total = partidas.reduce((s, x) => s + x.usd_t, 0);
  return { total: r2(total), partidas: partidas.map((x) => ({ ...x, usd_t: r2(x.usd_t) })), tipo, km,
    frente_actual: p.precio_actual > 0 ? r2(total - p.precio_actual) : null };
}

/** Km por tipo de una ruta del ranking (o estimada con la línea recta × 1,35, todo en carretera). */
export function kmDeRanking(ruta: { km_pista: number; km_trocha: number; km_a_pie: number; km_sin_via?: number } | null | undefined,
  kmRecta: number): KmRuta {
  // ruta «desde la zona» (rutas_zona.py): el tramo sin vía de la zona a la vía cuenta como «a pie» (acceso nuevo)
  return ruta ? { pista: ruta.km_pista, trocha: ruta.km_trocha, a_pie: (ruta.km_a_pie ?? 0) + (ruta.km_sin_via ?? 0) }
    : { pista: kmRecta * 1.35, trocha: 0, a_pie: 0, estimada: true };
}

export const usd = (v: number) => `US$ ${v.toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
