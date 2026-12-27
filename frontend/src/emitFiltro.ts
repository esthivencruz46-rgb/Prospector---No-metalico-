// Minerales EMIT elegidos (27/12/2026, pedido del usuario: «ver solo la capa de dolomita, solo yeso, calcita y
// dolomita…», en los dos grupos). La imagen del servidor pinta cada clase con un color único dentro de su grupo
// (emit.CLASES): aquí, en el navegador, se dejan transparentes los colores de las clases NO elegidas. Sin volver a
// la NASA ni al servidor. La elección se guarda por materia prima y la usan el mapa (EmitCelda) y las láminas.
export type GrupoEmit = "g1" | "g2";
/** clases elegidas por grupo; null = todas */
export type SelEmit = Record<GrupoEmit, string[] | null>;

const CLAVE = "prospector-rmi:emit-clases";
const TODAS: SelEmit = { g1: null, g2: null };

export function leerSel(materia: string): SelEmit {
  try {
    const x = JSON.parse(localStorage.getItem(`${CLAVE}:${materia}`) ?? "null") as Partial<SelEmit> | null;
    const ok = (v: unknown) => (Array.isArray(v) ? v.filter((s) => typeof s === "string") as string[] : null);
    return x ? { g1: ok(x.g1), g2: ok(x.g2) } : { ...TODAS };
  } catch {
    return { ...TODAS };
  }
}

export function guardarSel(materia: string, sel: SelEmit) {
  if (!sel.g1 && !sel.g2) localStorage.removeItem(`${CLAVE}:${materia}`);
  else localStorage.setItem(`${CLAVE}:${materia}`, JSON.stringify(sel));
}

const rgb = (hex: string) => parseInt(hex.replace("#", ""), 16);

/** las clases que se ven: todas (sel null) o las elegidas, en el orden de la lista */
export function clasesVisibles<T extends { clave: string }>(clases: T[], sel: string[] | null): T[] {
  return sel ? clases.filter((c) => sel.includes(c.clave)) : clases;
}

const cache = new Map<string, string>();

/** la imagen del grupo con SOLO los colores dados (los demás píxeles, transparentes) */
export async function filtrarPng(png: string, colores: string[]): Promise<string> {
  const k = `${colores.slice().sort().join(",")}|${png.length}|${png.slice(-48)}`;
  const c = cache.get(k);
  if (c) return c;
  const img = new Image();
  img.src = png;
  await img.decode();
  const cv = document.createElement("canvas");
  cv.width = img.naturalWidth;
  cv.height = img.naturalHeight;
  const ctx = cv.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(img, 0, 0);
  const d = ctx.getImageData(0, 0, cv.width, cv.height);
  const px = d.data;
  // el lienzo guarda los colores premultiplicados por la transparencia: al leerlos pueden variar ±1–2,
  // así que se compara con tolerancia (los colores de las clases de un grupo distan mucho más)
  const cs = colores.map(rgb).map((v) => [(v >> 16) & 255, (v >> 8) & 255, v & 255]);
  const TOL = 4;
  for (let i = 0; i < px.length; i += 4) {
    if (!px[i + 3]) continue;
    let si = false;
    for (const [r, g, b] of cs) {
      if (Math.abs(px[i] - r) <= TOL && Math.abs(px[i + 1] - g) <= TOL && Math.abs(px[i + 2] - b) <= TOL) { si = true; break; }
    }
    if (!si) px[i + 3] = 0;
  }
  ctx.putImageData(d, 0, 0);
  const url = cv.toDataURL("image/png");
  if (cache.size > 24) cache.delete(cache.keys().next().value!);
  cache.set(k, url);
  return url;
}
