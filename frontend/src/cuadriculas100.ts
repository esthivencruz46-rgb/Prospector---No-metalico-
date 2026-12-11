/**
 * CUADRÍCULAS DE 100 ha SOBRE LO LIBRE (pedido del usuario, 11/12/2026): simula la grilla del catastro de INGEMMET
 * (1 km × 1 km UTM WGS84, vértices en múltiplos de 1 000 m) sobre la Prioridad libre o la geología elegida libre
 * (PNG con los colores PRIO_* de backend/libres.py, en la grilla lineal de `bbox`), cuenta las hectáreas de cada
 * color dentro de cada cuadrado y propone hasta 3 petitorios (1 a 10 cuadrados colindantes por un lado) con las
 * cuadrículas de más hectáreas libres. Todo en el navegador, sin backend ni créditos.
 */
import { COLOR_PRIO } from "./prioridadLibre";
import { claveC100, utm, validarPetitorio, verticesPetitorio, type Cuadricula100 } from "./geo";

export interface C100 extends Cuadricula100 {
  libre: number;      // ha verdes (libre y utilizable)
  libreR: number;     // ha turquesa (libre en área restringida: se puede pedir, operar requiere permiso)
  conc: number;       // ha sobre concesión titulada / en trámite (azul + violeta): INGEMMET no las otorga
  ext: number;        // ha sobre derecho extinguido (celeste): falta que publiquen la libre denunciabilidad
  noApto: number;     // ha libres pero chacra, poblado, vía o río (amarillo)
}
export interface PetitorioPropuesto {
  n: number;
  nombre?: string;    // «Mi petitorio» (elegido por el usuario); sin nombre = «P1», «P2»…
  propio?: boolean;
  cuadriculas: C100[];
  libre: number; libreR: number; conc: number; ext: number; noApto: number;
  vertices: { este: number; norte: number }[];
}
export interface ResultadoC100 { zona: number; celdas: C100[]; propuestas: PetitorioPropuesto[]; minHa: number; base: string; url: string; bbox: number[] }

const parecido = (d: Uint8ClampedArray, i: number, c: readonly number[]) =>
  d[i + 3] > 100 && Math.abs(d[i] - c[0]) < 16 && Math.abs(d[i + 1] - c[1]) < 16 && Math.abs(d[i + 2] - c[2]) < 16;

function cargar(src: string): Promise<HTMLImageElement> {
  return new Promise((ok, mal) => {
    const im = new Image();
    im.onload = () => ok(im);
    im.onerror = () => mal(new Error("no se pudo leer la imagen"));
    im.src = src;
  });
}

const r1 = (x: number) => Math.round(x * 10) / 10;
const puntaje = (c: C100) => c.libre + c.libreR;

/** Hectáreas por color en cada cuadrícula de 100 ha + propuestas de petitorio. */
export async function cuadriculas100(url: string, bbox: number[], base: string, minHa = 5, maxPet = 3): Promise<ResultadoC100> {
  const im = await cargar(url);
  const w = im.naturalWidth, h = im.naturalHeight;
  const cv = document.createElement("canvas");
  cv.width = w; cv.height = h;
  const x = cv.getContext("2d", { willReadFrequently: true })!;
  x.drawImage(im, 0, 0);
  const D = x.getImageData(0, 0, w, h).data;
  const [oeste, sur, este, norte] = bbox;
  const latMed = ((sur + norte) / 2) * Math.PI / 180;
  const haPx = ((este - oeste) * 111320 * Math.cos(latMed) / w) * ((norte - sur) * 110540 / h) / 10000;
  const zona = utm((sur + norte) / 2, (oeste + este) / 2).zona;
  const mapa = new Map<string, C100>();
  for (let py = 0; py < h; py++) {
    const lat = norte - ((py + 0.5) / h) * (norte - sur);
    for (let px = 0; px < w; px++) {
      const i = (py * w + px) * 4;
      if (D[i + 3] <= 100) continue;
      const campo: keyof C100 | null = parecido(D, i, COLOR_PRIO.verde) ? "libre" : parecido(D, i, COLOR_PRIO.turquesa) ? "libreR"
        : parecido(D, i, COLOR_PRIO.azul) || parecido(D, i, COLOR_PRIO.violeta) ? "conc"
          : parecido(D, i, COLOR_PRIO.celeste) ? "ext" : parecido(D, i, COLOR_PRIO.amarillo) ? "noApto" : null;
      if (!campo) continue;
      const u = utm(lat, oeste + ((px + 0.5) / w) * (este - oeste));
      if (u.zona !== zona) continue;
      const c: Cuadricula100 = { zona, e: Math.floor(u.este / 1000), n: Math.floor(u.norte / 1000) };
      const k = claveC100(c);
      let r = mapa.get(k);
      if (!r) { r = { ...c, libre: 0, libreR: 0, conc: 0, ext: 0, noApto: 0 }; mapa.set(k, r); }
      (r[campo] as number) += haPx;
    }
  }
  // el área por píxel es aproximada (grilla en grados): ningún cuadrado pasa de 100 ha
  const celdas = [...mapa.values()].map((c) => {
    const f = Math.min(1, 100 / Math.max(1e-9, c.libre + c.libreR + c.conc + c.ext + c.noApto));
    return { ...c, libre: r1(c.libre * f), libreR: r1(c.libreR * f), conc: r1(c.conc * f), ext: r1(c.ext * f), noApto: r1(c.noApto * f) };
  })
    .sort((a, b) => puntaje(b) - puntaje(a));
  return { zona, celdas, propuestas: proponer(celdas, minHa, maxPet), minHa, base, url, bbox };
}

/** Petitorios propuestos: se parte de la cuadrícula con más ha libres y se agregan, una a una, las vecinas POR UN LADO
 *  con más ha libres (≥ minHa) hasta 10 (1 000 ha); luego lo mismo con las que quedan, hasta `maxPet` petitorios. */
export function proponer(celdas: C100[], minHa = 5, maxPet = 3): PetitorioPropuesto[] {
  const por = new Map(celdas.map((c) => [claveC100(c), c]));
  const usadas = new Set<string>();
  const out: PetitorioPropuesto[] = [];
  while (out.length < maxPet) {
    const semilla = celdas.find((c) => !usadas.has(claveC100(c)) && puntaje(c) >= minHa);
    if (!semilla) break;
    const grupo = [semilla];
    usadas.add(claveC100(semilla));
    while (grupo.length < 10) {
      let mejor: C100 | null = null;
      for (const g of grupo) for (const [de, dn] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const v = por.get(claveC100({ zona: g.zona, e: g.e + de, n: g.n + dn }));
        if (v && !usadas.has(claveC100(v)) && puntaje(v) >= minHa && (!mejor || puntaje(v) > puntaje(mejor))) mejor = v;
      }
      if (!mejor) break;
      grupo.push(mejor);
      usadas.add(claveC100(mejor));
    }
    const suma = (k: "libre" | "libreR" | "conc" | "ext" | "noApto") => r1(grupo.reduce((s, c) => s + c[k], 0));
    out.push({ n: out.length + 1, cuadriculas: grupo, libre: suma("libre"), libreR: suma("libreR"), conc: suma("conc"), ext: suma("ext"),
      noApto: suma("noApto"), vertices: verticesPetitorio(grupo) });
  }
  // P1 = el de más hectáreas libres
  return out.sort((x, y) => y.libre + y.libreR - x.libre - x.libreR).map((x, i) => ({ ...x, n: i + 1 }));
}

/** Etiqueta de un petitorio en el mapa, las láminas y el informe. */
export const etiquetaPet = (x: PetitorioPropuesto) => x.nombre ?? `P${x.n}`;

/** PETITORIO ELEGIDO POR EL USUARIO (11/12/2026): los cuadrados que tocó en el mapa, con las ha medidas en cada uno
 *  (0 si el cuadrado no tiene nada de la base o cae fuera de la cuadrícula analizada) y la validación de INGEMMET. */
export function petitorioPropio(cs: Cuadricula100[], medidas: C100[] | undefined): { pet: PetitorioPropuesto | null; errores: string[] } {
  const v = validarPetitorio(cs);
  if (!cs.length) return { pet: null, errores: v.errores };
  const por = new Map((medidas ?? []).map((c) => [claveC100(c), c]));
  const grupo = cs.map((c) => por.get(claveC100(c)) ?? { ...c, libre: 0, libreR: 0, conc: 0, ext: 0, noApto: 0 });
  const suma = (k: "libre" | "libreR" | "conc" | "ext" | "noApto") => r1(grupo.reduce((s, c) => s + c[k], 0));
  return { pet: { n: 0, nombre: "Mi petitorio", propio: true, cuadriculas: grupo, libre: suma("libre"), libreR: suma("libreR"), conc: suma("conc"),
    ext: suma("ext"), noApto: suma("noApto"), vertices: v.ok ? verticesPetitorio(grupo) : [] }, errores: v.errores };
}
