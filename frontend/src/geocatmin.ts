import { dynamicMapLayer } from "esri-leaflet";

// Direcciones de GEOCATMIN para las capas que el navegador pide directo (26/12/2026).
// INGEMMET tiene un segundo servidor, «geocatminnube», que respondió con el principal caído. Es un respaldo PARCIAL
// (probado consulta por consulta, igual que backend/geocatmin_rmi.EN_RESPALDO): geología 50K/100K, áreas reservadas,
// catastro forestal, cartografía base y comunidades SÍ; el CATASTRO MINERO no (esa capa sigue en el principal).
// Cuando /estado dice «principal caído y respaldo en línea», App llama a usarRespaldo(true) y las capas registradas
// cambian de servidor sin recrearse.

export const PRINCIPAL = "https://geocatmin.ingemmet.gob.pe/arcgis/rest/services";
export const RESPALDO = "https://geocatminnube.ingemmet.gob.pe/arcgis/rest/services";
const EN_RESPALDO = new Set([
  "SERV_GEOLOGIA_50K_INTEGRADA", "SERV_GEOLOGIA_100K_INTEGRADA", "SERV_AREA_RESERVADA", "SERV_OTRAS_FUENTES",
  "SERV_CATASTRO_FORESTAL", "SERV_CARTOGRAFIA_BASE_WGS84",
]);

let respaldo = false;
const capas = new Set<any>();

/** URL del MapServer de `servicio` en el servidor que toca ahora. */
export function urlServicio(servicio: string): string {
  return `${respaldo && EN_RESPALDO.has(servicio) ? RESPALDO : PRINCIPAL}/${servicio}/MapServer`;
}

export function enRespaldo(): boolean { return respaldo; }

function aplicar(capa: any) {
  const u = String(capa?.options?.url ?? "");
  const servicio = /\/services\/([^/]+)\/MapServer/.exec(u)?.[1];
  if (!servicio || !EN_RESPALDO.has(servicio)) return;
  const nueva = `${urlServicio(servicio)}/`;
  if (u === nueva) return;
  capa.options.url = nueva;                       // export de la imagen (f: "image")
  if (capa.service?.options) capa.service.options.url = nueva;   // identify / consultas de esri-leaflet
  if (capa._map) (capa.redraw ?? capa._update)?.call(capa);
}

/** Registra una capa de esri-leaflet para que siga al servidor activo. Devuelve la misma capa. */
export function registrar<T>(capa: T): T {
  capas.add(capa);
  aplicar(capa);
  return capa;
}

export function olvidar(capa: unknown) { capas.delete(capa); }

/** true = usar el respaldo para los servicios que lo tienen. */
export function usarRespaldo(si: boolean) {
  if (si === respaldo) return;
  respaldo = si;
  capas.forEach(aplicar);
}

/** dynamicMapLayer de esri-leaflet ya registrada para seguir al servidor activo. */
export function capaEsri(opciones: Record<string, unknown>) {
  return registrar(dynamicMapLayer(opciones as any));
}
