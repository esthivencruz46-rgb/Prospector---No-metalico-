// Piezas del 3D de la concesión que comparten el visor (Visor3D.tsx) y la lámina «Vista 3D» del PDF (Laminas.tsx):
// carga de datos (POST /visor3d + análisis Sentinel-2 guardados), la textura compuesta en un canvas, la malla del DEM y
// el render SIN pantalla de varias vistas en perspectiva (19/12/2026, pedido del usuario: «el visor 3D también en la
// lámina del PDF»).
import * as THREE from "three";
import { api, codigoAnalisisConcesion, type ConcesionElegida, type DatosVisor3D, type GeologiaConcesion, type ResultadoSentinel } from "./api";
import { colorUnidad } from "./Concesiones";
import { utm } from "./geo";

/** punto de destino de la ruta (27/12/2026): el mismo verde de las láminas 2D */
const COLOR_PUNTO = "#047857";

export type IdCapa3D = "geologia" | "ndvi" | "bsi" | "ferruginosas" | "arcillas" | "curvas" | "estructuras";
export const CAPAS_3D: { id: IdCapa3D; nombre: string; s2?: boolean; opac: number }[] = [
  { id: "geologia", nombre: "Geología (INGEMMET)", opac: 0.55 },
  { id: "ndvi", nombre: "NDVI (vegetación)", s2: true, opac: 0.7 },
  { id: "bsi", nombre: "BSI (suelo desnudo)", s2: true, opac: 0.7 },
  { id: "ferruginosas", nombre: "Anomalías ferruginosas", s2: true, opac: 0.7 },
  { id: "arcillas", nombre: "Arcillas", s2: true, opac: 0.7 },
  { id: "curvas", nombre: "Curvas de nivel", opac: 0.9 },
  { id: "estructuras", nombre: "Fallas · rumbo y buzamiento", opac: 1 },
];
export const CLAVE_3D = "prospector-rmi:visor3d";

export interface Recorte { img: HTMLImageElement; bbox: [number, number, number, number] }
export type Imgs3D = Partial<Record<"satelite" | "geologia" | "estructuras" | "curvas", HTMLImageElement>>;
export interface S2Recortes { capas: Partial<Record<IdCapa3D, Recorte[]>>; celdas: string[] }
export interface Opciones3D {
  fondo: "satelite" | "altitud";
  on: Record<IdCapa3D, boolean>;
  opac: Record<IdCapa3D, number>;
  atenuar: boolean;
  exag: number;
  colGeo: "tabla" | "ingemmet";
}

/** preferencias del visor (las mismas van a la lámina: «lo que ves en el visor») */
export function opcionesGuardadas(): Opciones3D {
  let g: Partial<Opciones3D> = {};
  try { g = JSON.parse(localStorage.getItem(CLAVE_3D) ?? "{}"); } catch { /* sin almacenamiento */ }
  return {
    fondo: g.fondo ?? "satelite",
    on: { geologia: true, ndvi: false, bsi: false, ferruginosas: false, arcillas: false, curvas: true, estructuras: true, ...(g.on ?? {}) },
    opac: Object.fromEntries(CAPAS_3D.map((k) => [k.id, g.opac?.[k.id] ?? k.opac])) as Record<IdCapa3D, number>,
    atenuar: g.atenuar ?? true,
    exag: g.exag ?? 1.5,
    colGeo: g.colGeo ?? "tabla",
  };
}

export function cargarImg(src: string): Promise<HTMLImageElement> {
  return new Promise((ok, mal) => { const i = new Image(); i.onload = () => ok(i); i.onerror = mal; i.src = src; });
}

/** color de altitud (verde → crema → café → blanco) */
export function hipso(t: number): [number, number, number] {
  const p: [number, [number, number, number]][] = [[0, [86, 140, 92]], [0.3, [170, 196, 128]], [0.55, [226, 214, 150]],
    [0.8, [176, 128, 86]], [1, [240, 236, 230]]];
  for (let i = 1; i < p.length; i++) {
    if (t <= p[i][0]) {
      const [a0, c0] = p[i - 1], [a1, c1] = p[i], u = (t - a0) / (a1 - a0);
      return [0, 1, 2].map((k) => Math.round(c0[k] + (c1[k] - c0[k]) * u)) as [number, number, number];
    }
  }
  return p[p.length - 1][1];
}

/** «50K» · «100K» · «50K+100K» (la 100K solo donde no hay hoja 1:50 000) → texto */
export function escalaGeo(e: string): string {
  return e === "50K" ? "1:50 000" : e === "100K" ? "1:100 000" : "1:50 000 y 1:100 000 donde no hay 50K";
}

export function anillos(geom: { type: string; coordinates: unknown }): number[][][] {
  const c = geom.coordinates as unknown;
  if (geom.type === "Polygon") return c as number[][][];
  if (geom.type === "MultiPolygon") return (c as number[][][][]).flat();
  return [];
}

/** texturas del servidor + recortes Sentinel-2 de los análisis guardados de las cuadrículas que toca la concesión */
export async function cargarDatos3D(c: ConcesionElegida, analisis: (codigo: string) => Promise<{ s2?: ResultadoSentinel | null } | undefined>):
  Promise<{ datos: DatosVisor3D; imgs: Imgs3D; s2: S2Recortes }> {
  const [d, s2] = await Promise.all([api.visor3d(c.geometria), recortesS2(c, analisis)]);
  const imgs: Imgs3D = {};
  for (const k of ["satelite", "geologia", "estructuras", "curvas"] as const) {
    const u = d.texturas[k];
    if (u) imgs[k] = await cargarImg(u).catch(() => undefined);
  }
  return { datos: d, imgs, s2 };
}

export async function recortesS2(c: ConcesionElegida, analisis: (codigo: string) => Promise<{ s2?: ResultadoSentinel | null } | undefined>): Promise<S2Recortes> {
  const capas: S2Recortes["capas"] = {};
  const usadas: string[] = [];
  // primero el análisis de LA CONCESIÓN (percentiles solo dentro de ella); si no hay, los de sus cuadrículas
  const propio = codigoAnalisisConcesion(c);
  const celdas = (await analisis(propio).catch(() => undefined))?.s2?.disponible ? [{ codigo: propio }] : (c.celdas ?? []);
  for (const cel of celdas) {
    const a = await analisis(cel.codigo).catch(() => undefined);
    const s = a?.s2;
    if (!s?.disponible || !s.capas || !s.bbox) continue;
    usadas.push(cel.codigo);
    for (const k of ["ndvi", "bsi", "ferruginosas", "arcillas"] as const) {
      const u = s.capas[k];
      if (!u) continue;
      const img = await cargarImg(u).catch(() => null);
      if (img) (capas[k] ??= []).push({ img, bbox: s.bbox as [number, number, number, number] });
    }
  }
  return { capas, celdas: usadas };
}

/** la textura: un canvas con el fondo y las capas encendidas, lo de afuera oscurecido y el borde de la concesión */
export function componerLienzo(datos: DatosVisor3D, imgs: Imgs3D, s2: S2Recortes, op: Opciones3D,
  geometria: { type: string; coordinates: unknown }, geologia?: GeologiaConcesion): HTMLCanvasElement {
  const base = imgs.satelite ?? imgs.geologia;
  const W = base?.naturalWidth ?? 1200, H = base?.naturalHeight ?? 1200;
  const cv = document.createElement("canvas");
  cv.width = W; cv.height = H;
  const g = cv.getContext("2d")!;
  const [o, s, e, n] = datos.bbox;
  const px = (lon: number, lat: number): [number, number] => [(lon - o) / (e - o) * W, (n - lat) / (n - s) * H];
  const ruta = (geom: { type: string; coordinates: unknown }) => {
    const r = new Path2D();
    for (const a of anillos(geom)) a.forEach(([lo, la], i) => { const [x, y] = px(lo, la); if (i) r.lineTo(x, y); else r.moveTo(x, y); });
    return r;
  };
  if (op.fondo === "satelite" && imgs.satelite) g.drawImage(imgs.satelite, 0, 0, W, H);
  else {
    const a = document.createElement("canvas");
    a.width = datos.cols; a.height = datos.filas;
    const ga = a.getContext("2d")!, id = ga.createImageData(datos.cols, datos.filas);
    const r = Math.max(1, datos.zmax - datos.zmin);
    datos.z.forEach((v, i) => { const [R, G, B] = hipso((v - datos.zmin) / r); id.data.set([R, G, B, 255], i * 4); });
    ga.putImageData(id, 0, 0);
    g.imageSmoothingEnabled = true;
    g.drawImage(a, 0, 0, W, H);
  }
  for (const k of CAPAS_3D) {
    if (!op.on[k.id]) continue;
    g.globalAlpha = op.opac[k.id];
    if (k.s2) {
      for (const r of s2.capas[k.id] ?? []) {
        const [x0, y0] = px(r.bbox[0], r.bbox[3]), [x1, y1] = px(r.bbox[2], r.bbox[1]);
        g.drawImage(r.img, x0, y0, x1 - x0, y1 - y0);
      }
    } else {
      const im = imgs[k.id as "geologia" | "curvas" | "estructuras"];
      if (im) g.drawImage(im, 0, 0, W, H);
      // unidades de la concesión con los colores de la tabla (INGEMMET pinta varias casi del mismo color)
      if (k.id === "geologia" && op.colGeo === "tabla" && geologia) {
        geologia.unidades.forEach((u, i) => {
          const r = ruta(u.geometria);
          g.globalAlpha = Math.min(1, op.opac.geologia + 0.15);
          g.fillStyle = colorUnidad(i); g.fill(r, "evenodd");
          g.globalAlpha = 0.9; g.strokeStyle = "rgba(20,20,20,0.9)"; g.lineWidth = 2; g.stroke(r);
        });
      }
    }
  }
  g.globalAlpha = 1;
  const camino = ruta(geometria);
  if (op.atenuar) {
    const velo = new Path2D();
    velo.rect(0, 0, W, H);
    velo.addPath(camino);
    g.fillStyle = "rgba(8, 12, 18, 0.55)";
    g.fill(velo, "evenodd");
  }
  g.lineJoin = "round";
  g.strokeStyle = "rgba(0,0,0,0.85)"; g.lineWidth = 9; g.stroke(camino);
  g.strokeStyle = "#22d3ee"; g.lineWidth = 4; g.stroke(camino);
  return cv;
}

/** malla del DEM: fila 0 = norte = −Z (lejos), este = +X; la altura (Y) con la exageración */
export function construirMalla(datos: DatosVisor3D, exag: number): THREE.BufferGeometry {
  const { filas, cols, ancho_m: Wm, alto_m: Hm } = datos;
  const pos = new Float32Array(filas * cols * 3), uv = new Float32Array(filas * cols * 2);
  for (let r = 0; r < filas; r++) for (let q = 0; q < cols; q++) {
    const i = r * cols + q;
    pos[i * 3] = -Wm / 2 + (q * Wm) / (cols - 1);
    pos[i * 3 + 1] = (datos.z[i] - datos.zmin) * exag;
    pos[i * 3 + 2] = -Hm / 2 + (r * Hm) / (filas - 1);
    uv[i * 2] = q / (cols - 1); uv[i * 2 + 1] = 1 - r / (filas - 1);
  }
  const ind: number[] = [];
  for (let r = 0; r < filas - 1; r++) for (let q = 0; q < cols - 1; q++) {
    const a = r * cols + q, b = a + 1, d = a + cols, e = d + 1;
    ind.push(a, d, b, b, d, e);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geo.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  geo.setIndex(ind);
  geo.computeVertexNormals();
  return geo;
}

export function luces(escena: THREE.Scene, Wm: number, Hm: number) {
  escena.add(new THREE.AmbientLight(0xffffff, 1.6));
  const sol = new THREE.DirectionalLight(0xffffff, 1.6);
  sol.position.set(-Wm, Math.max(Wm, Hm), -Hm);   // luz del noroeste, como el sombreado de los mapas
  escena.add(sol);
}

const RUMBOS: Record<string, number> = { N: 0, NE: 45, E: 90, SE: 135, S: 180, SO: 225, O: 270, NO: 315 };

/** Vistas en perspectiva SIN pantalla para la lámina: PNG (data URL) mirando desde cada rumbo (de dónde se mira). */
export async function vistas3D(c: ConcesionElegida, analisis: (codigo: string) => Promise<{ s2?: ResultadoSentinel | null } | undefined>,
  geologia: GeologiaConcesion | undefined, tomas: { desde: keyof typeof RUMBOS; w: number; h: number; elev?: number }[] = [
    { desde: "SO", w: 1800, h: 860 }, { desde: "NE", w: 880, h: 520 }, { desde: "NO", w: 880, h: 520 }],
  punto?: { lat: number; lon: number } | null) {
  const { datos, imgs, s2 } = await cargarDatos3D(c, analisis);
  const op = opcionesGuardadas();
  const lienzo = componerLienzo(datos, imgs, s2, op, c.geometria, geologia);
  // PUNTO DE DESTINO DE LA RUTA (27/12/2026, pedido del usuario: «en todas las láminas»): círculo verde sobre el terreno
  // y un poste con una esfera encima, para verlo desde cualquier lado
  const [bo, bs, be, bn] = datos.bbox;
  const pto = punto && punto.lon >= bo && punto.lon <= be && punto.lat >= bs && punto.lat <= bn ? punto : null;
  let zPto = datos.zmin;
  if (pto) {
    const g = lienzo.getContext("2d")!;
    const x = ((pto.lon - bo) / (be - bo)) * lienzo.width, y = ((bn - pto.lat) / (bn - bs)) * lienzo.height;
    const r = Math.max(7, lienzo.width / 110);
    g.globalAlpha = 1;
    g.beginPath(); g.arc(x, y, r + 3, 0, 2 * Math.PI); g.fillStyle = "#0a0a0a"; g.fill();
    g.beginPath(); g.arc(x, y, r, 0, 2 * Math.PI); g.fillStyle = COLOR_PUNTO; g.fill();
    g.lineWidth = Math.max(2, r / 4); g.strokeStyle = "#ffffff"; g.stroke();
    const q = Math.round(((pto.lon - bo) / (be - bo)) * (datos.cols - 1)), f = Math.round(((bn - pto.lat) / (bn - bs)) * (datos.filas - 1));
    const zz = datos.z[f * datos.cols + q];
    if (Number.isFinite(zz)) zPto = zz;
  }
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.setPixelRatio(1);
  const escena = new THREE.Scene();
  escena.background = new THREE.Color(0xffffff);
  const geo = construirMalla(datos, op.exag);
  const tex = new THREE.CanvasTexture(lienzo);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = renderer.capabilities.getMaxAnisotropy();
  const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ map: tex, roughness: 1, metalness: 0, side: THREE.DoubleSide }));
  escena.add(mesh);
  luces(escena, datos.ancho_m, datos.alto_m);
  const tam = Math.max(datos.ancho_m, datos.alto_m);
  const centroY = ((datos.zmax - datos.zmin) * op.exag) / 2;
  const extra: THREE.Mesh[] = [];
  const matPunto = new THREE.MeshStandardMaterial({ color: COLOR_PUNTO, emissive: COLOR_PUNTO, emissiveIntensity: 0.4, roughness: 0.5 });
  if (pto) {
    const x = -datos.ancho_m / 2 + ((pto.lon - bo) / (be - bo)) * datos.ancho_m;
    const z = -datos.alto_m / 2 + ((bn - pto.lat) / (bn - bs)) * datos.alto_m;
    const y0 = (zPto - datos.zmin) * op.exag, alto = tam * 0.08;
    const poste = new THREE.Mesh(new THREE.CylinderGeometry(tam * 0.0035, tam * 0.0035, alto, 12), matPunto);
    poste.position.set(x, y0 + alto / 2, z);
    const bola = new THREE.Mesh(new THREE.SphereGeometry(tam * 0.013, 24, 16), matPunto);
    bola.position.set(x, y0 + alto, z);
    extra.push(poste, bola);
    escena.add(poste, bola);
  }
  const vistas: { png: string; titulo: string }[] = [];
  for (const t of tomas) {
    renderer.setSize(t.w, t.h, false);
    const cam = new THREE.PerspectiveCamera(38, t.w / t.h, tam / 500, tam * 20);
    const az = (RUMBOS[t.desde] * Math.PI) / 180, elev = ((t.elev ?? 32) * Math.PI) / 180, dist = tam * 1.25;
    // norte = −Z, este = +X: mirar «desde el SO» = cámara al SO del centro
    cam.position.set(Math.sin(az) * Math.cos(elev) * dist, centroY + Math.sin(elev) * dist, -Math.cos(az) * Math.cos(elev) * dist);
    cam.lookAt(0, centroY * 0.6, 0);
    renderer.render(escena, cam);
    vistas.push({ png: renderer.domElement.toDataURL("image/png"), titulo: `Vista desde el ${t.desde} (exageración vertical ×${op.exag.toFixed(1).replace(".", ",")})` });
  }
  geo.dispose(); tex.dispose(); (mesh.material as THREE.Material).dispose(); renderer.dispose();
  for (const m of extra) m.geometry.dispose();
  matPunto.dispose();
  // leyenda y datos de la lámina (lo que tiene puesto el visor)
  const leyenda: { color: string; texto: string; forma?: string }[] = [
    { color: "#22d3ee", forma: "borde", texto: `Concesión ${c.nombre} (${c.codigo})` }];
  if (pto) leyenda.push({ color: COLOR_PUNTO, forma: "punto", texto: "Punto de destino de la ruta (poste verde)" });
  if (op.on.geologia && op.colGeo === "tabla" && geologia)
    geologia.unidades.slice(0, 8).forEach((u, i) => leyenda.push({ color: colorUnidad(i), texto: `${u.simbolo ? `${u.simbolo} · ` : ""}${u.unidad.replace(/^Grupo [^-]+ - /, "")} (${u.pct} %)` }));
  else if (op.on.geologia) leyenda.push({ color: "#94a3b8", texto: `Geología ${escalaGeo(datos.escala_geologia)} (colores de INGEMMET)` });
  if (op.on.curvas) leyenda.push({ color: "#ffd68c", forma: "linea", texto: `Curvas de nivel cada ${datos.intervalo} m (maestras ×5)` });
  if (op.on.estructuras) leyenda.push({ color: "#111111", forma: "linea", texto: "Fallas, pliegues y rumbo y buzamiento (INGEMMET)" });
  const s2on = CAPAS_3D.filter((k) => k.s2 && op.on[k.id] && s2.capas[k.id]?.length).map((k) => k.nombre);
  const datosLam: [string, string][] = [
    ["Concesión", `${c.nombre} · ${c.codigo}`],
    ...(pto ? [["Punto de destino", (() => { const u = utm(pto.lat, pto.lon); return `${Math.round(u.este)} E · ${Math.round(u.norte)} N (UTM ${u.zona}${u.hemisferio}) · cota ≈ ${Math.round(zPto).toLocaleString("es-PE")} m`; })()]] as [string, string][] : []),
    ["Cotas", `${datos.zmin.toLocaleString("es-PE")} – ${datos.zmax.toLocaleString("es-PE")} m s. n. m. (desnivel ${(datos.zmax - datos.zmin).toLocaleString("es-PE")} m)`],
    ["Fondo", op.fondo === "satelite" && imgs.satelite ? "Imagen satelital (Esri World Imagery)" : "Altitud (tintas hipsométricas)"],
    ["Capas", [op.on.geologia ? "geología" : "", ...s2on, op.on.curvas ? "curvas" : "", op.on.estructuras ? "fallas y rumbos" : ""].filter(Boolean).join(", ") || "—"],
    ["Índices Sentinel-2", s2.celdas.length ? (s2.celdas[0].startsWith("C-") ? "análisis de la concesión (percentiles solo dentro de ella)"
      : `de ${s2.celdas.join(", ")} (análisis guardado)`) : "sin análisis Sentinel-2"],
    ["Exageración vertical", `×${op.exag.toFixed(1).replace(".", ",")}`],
    ["Relieve", "Copernicus DEM GLO-30 (30 m)"],
  ];
  return { vistas, leyenda, datos: datosLam };
}
