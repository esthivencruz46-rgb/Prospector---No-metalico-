// COSTO PUESTO EN PLANTA (27/12/2026, definición del usuario; REEMPLAZA al modelo en US$ del 26/12/2026): en SOLES y con
// los montos que el USUARIO ingresa (empiezan vacíos; nada de valores de partida):
//   pago por tonelada + flete por tonelada + pago por km de transporte + acopio o almacén (opcional) = total por t
//   y, con la cantidad de toneladas, el total aproximado.
// El pago por km se cobra por tonelada (S/ por t·km × km) o por km del camión (S/ por km × km ÷ t por camión, con o sin
// el regreso). Los km son los de la ruta planta → punto (rutas.py): pista + trocha + tramo sin vía.
// Se guarda por materia prima (el pago por tonelada de la caliza no es el de la arena).

export type ModoKm = "tonelada" | "camion";

export interface ParamCostos {
  pago_t: number;        // S/ por t: lo que se paga por el material (compra, regalía o extracción en la fuente)
  flete_t: number;       // S/ por t
  pago_km: number;       // S/ por km (por t·km o por km del camión, según modo_km)
  modo_km: ModoKm;
  camion_t: number;      // t por viaje (solo modo «camion»)
  ida_vuelta: boolean;   // modo «camion»: se pagan también los km de regreso
  acopio_t: number;      // S/ por t (opcional)
  toneladas: number;     // t para el total aproximado (0 = solo por tonelada)
}

export const COSTOS_VACIOS: ParamCostos = {
  pago_t: 0, flete_t: 0, pago_km: 0, modo_km: "tonelada", camion_t: 30, ida_vuelta: false, acopio_t: 0, toneladas: 0,
};

const CLAVE = "prospector-rmi:costos-soles";
const clave = (materia?: string | null) => `${CLAVE}:${materia || "arena_silicea"}`;

export function leerCostos(materia?: string | null): ParamCostos {
  try {
    const x = JSON.parse(localStorage.getItem(clave(materia)) ?? "null");
    if (x && typeof x === "object") return { ...COSTOS_VACIOS, ...x };
  } catch { /* sin almacenamiento */ }
  return COSTOS_VACIOS;
}

export function guardarCostos(p: ParamCostos, materia?: string | null) {
  try { localStorage.setItem(clave(materia), JSON.stringify(p)); } catch { /* sin almacenamiento */ }
  window.dispatchEvent(new Event("prospector-costos"));
}

/** ¿El usuario ya puso algún monto? Sin montos no se muestra ningún total. */
export const hayCostos = (p: ParamCostos) => p.pago_t > 0 || p.flete_t > 0 || p.pago_km > 0 || p.acopio_t > 0;

/** Km por tipo de vía de una ruta (planta → punto). */
export interface KmRuta { pista: number; trocha: number; a_pie: number; estimada?: boolean }
export const kmTotal = (k: KmRuta) => k.pista + k.trocha + k.a_pie;

export interface Partida { concepto: string; soles_t: number; detalle: string }
export interface CostoPlanta {
  total: number;                 // S/ por t
  partidas: Partida[];
  km: KmRuta;
  km_total: number;
  toneladas: number;
  total_cantidad: number | null; // S/ para «toneladas» (null sin cantidad)
  vacio: boolean;                // sin montos ingresados
}

const r2 = (v: number) => Math.round(v * 100) / 100;
const n1 = (v: number) => v.toLocaleString("es-PE", { maximumFractionDigits: 1 });
const n2 = (v: number) => v.toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 3 });
const n0 = (v: number) => v.toLocaleString("es-PE", { maximumFractionDigits: 0 });

export function costoPlanta(km: KmRuta, p: ParamCostos): CostoPlanta {
  const k = kmTotal(km);
  const partidas: Partida[] = [];
  if (p.pago_t > 0) partidas.push({ concepto: "Pago por tonelada", soles_t: p.pago_t, detalle: `S/ ${n2(p.pago_t)} por t` });
  if (p.flete_t > 0) partidas.push({ concepto: "Flete por tonelada", soles_t: p.flete_t, detalle: `S/ ${n2(p.flete_t)} por t` });
  if (p.pago_km > 0) {
    const est = km.estimada ? " (distancia estimada: recta × 1,35)" : "";
    if (p.modo_km === "camion") {
      const kmPag = k * (p.ida_vuelta ? 2 : 1);
      const cap = Math.max(1, p.camion_t);
      partidas.push({ concepto: "Pago por km (transporte)", soles_t: (p.pago_km * kmPag) / cap,
        detalle: `${n1(kmPag)} km${p.ida_vuelta ? " ida y vuelta" : ""} × S/ ${n2(p.pago_km)} por km del camión ÷ ${n0(cap)} t por viaje${est}` });
    } else {
      partidas.push({ concepto: "Pago por km (transporte)", soles_t: p.pago_km * k,
        detalle: `${n1(k)} km × S/ ${n2(p.pago_km)} por t·km${est}` });
    }
  }
  if (p.acopio_t > 0) partidas.push({ concepto: "Acopio o almacén", soles_t: p.acopio_t, detalle: `S/ ${n2(p.acopio_t)} por t` });
  const total = r2(partidas.reduce((s, x) => s + x.soles_t, 0));
  return { total, partidas: partidas.map((x) => ({ ...x, soles_t: r2(x.soles_t) })), km, km_total: r2(k), toneladas: p.toneladas,
    total_cantidad: p.toneladas > 0 && partidas.length ? r2(total * p.toneladas) : null, vacio: !partidas.length };
}

/** Km por tipo de una ruta del ranking (o estimada con la línea recta × 1,35, todo en carretera). */
export function kmDeRanking(ruta: { km_pista: number; km_trocha: number; km_a_pie: number; km_sin_via?: number } | null | undefined,
  kmRecta: number): KmRuta {
  // ruta «desde la zona» (rutas_zona.py): el tramo sin vía de la zona a la vía también se recorre
  return ruta ? { pista: ruta.km_pista, trocha: ruta.km_trocha, a_pie: (ruta.km_a_pie ?? 0) + (ruta.km_sin_via ?? 0) }
    : { pista: kmRecta * 1.35, trocha: 0, a_pie: 0, estimada: true };
}

export const soles = (v: number) => `S/ ${v.toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** Resumen en texto de los montos (para el informe). */
export function textoParametros(p: ParamCostos): string[] {
  const t: string[] = [];
  if (p.pago_t > 0) t.push(`pago por tonelada S/ ${n2(p.pago_t)}`);
  if (p.flete_t > 0) t.push(`flete por tonelada S/ ${n2(p.flete_t)}`);
  if (p.pago_km > 0) t.push(p.modo_km === "camion"
    ? `pago por km S/ ${n2(p.pago_km)} por km del camión de ${n0(Math.max(1, p.camion_t))} t${p.ida_vuelta ? " (ida y vuelta)" : ""}`
    : `pago por km S/ ${n2(p.pago_km)} por t·km`);
  if (p.acopio_t > 0) t.push(`acopio o almacén S/ ${n2(p.acopio_t)} por t`);
  if (p.toneladas > 0) t.push(`cantidad ${n0(p.toneladas)} t`);
  return t;
}
