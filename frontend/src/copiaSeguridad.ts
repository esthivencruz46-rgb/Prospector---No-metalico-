// COPIA DE SEGURIDAD (26/12/2026, pedido del usuario: «copia de seguridad en el Drive, que tiene 15 GB»).
// Todo lo que la app guarda en ESTE dispositivo va en un solo archivo «Prospector-respaldo-AAAA-MM-DD.prmi»:
//   · localStorage «prospector-rmi…»: carpetas ★ y notas, expedientes de petitorio, puntos de campo, vigilancia,
//     cuadrículas analizadas, cortes, costos, materias primas elegidas, preferencias…
//   · IndexedDB «analisis» (resultados completos con las imágenes Sentinel-2: abrirlos no gasta créditos)
//   · IndexedDB «adjuntos» (fotos, PDF, informes y láminas guardados en las carpetas; fotos y videos de los recorridos)
//     El camino de cada recorrido de campo (`rec-<id>`) va siempre, aunque no se elijan los adjuntos.
// Formato: una línea JSON por registro (la 1.ª = cabecera), comprimido con gzip. Se escribe y se lee POR PARTES
// (streams), así un respaldo de cientos de MB no llena la memoria del celular.
// Dónde: laptop = el usuario elige la carpeta (la de Google Drive para escritorio, si la tiene); celular (APK) = se
// guarda en Documentos/Prospector RMI/Respaldos y se abre «Compartir» → Drive. Restaurar: elegir el archivo.
import { clavesDe, escribirEn, leerDe, plataforma } from "./almacen";
import { guardarArchivo } from "./guardar";

export const FORMATO = "prospector-rmi-respaldo";
const PREFIJO = "prospector-rmi";
const ULTIMO = "prospector-rmi:ultimo-respaldo";
const NO_COPIAR = new Set(["prospector-rmi:ultimo-error", "prospector-rmi:informe-pendiente"]);

export interface Contenido { claves: number; analisis: number; adjuntos: number }
export interface OpcionesRespaldo { analisis: boolean; adjuntos: boolean }

export function ultimoRespaldo(): { fecha: string; nombre: string; mb: number } | null {
  try { return JSON.parse(localStorage.getItem(ULTIMO) ?? "null"); } catch { return null; }
}

function clavesLocales(): string[] {
  const out: string[] = [];
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i);
    if (k && k.startsWith(PREFIJO) && !NO_COPIAR.has(k) && k !== ULTIMO) out.push(k);
  }
  return out.sort();
}

export async function contar(): Promise<Contenido> {
  return { claves: clavesLocales().length, analisis: (await clavesDe("analisis")).length, adjuntos: (await clavesDe("adjuntos")).length };
}

const base64 = (b: Blob) => new Promise<string>((ok, mal) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result).replace(/^data:[^,]*,/, ""));
  r.onerror = () => mal(r.error);
  r.readAsDataURL(b);
});

/** Arma el archivo de respaldo (Blob gzip). `avance(hechos, total)` para la barra. */
export async function crearRespaldo(op: OpcionesRespaldo, avance?: (h: number, t: number) => void): Promise<{ blob: Blob; contenido: Contenido }> {
  const ls = clavesLocales();
  const kA = op.analisis ? await clavesDe("analisis") : [];
  // los RECORRIDOS de campo (02/01/2027: el camino, JSON chico) van SIEMPRE; sus fotos y videos, con los adjuntos
  const kJ = (await clavesDe("adjuntos")).filter((k) => op.adjuntos || /^rec-[a-z0-9]+$/.test(k));
  const contenido = { claves: ls.length, analisis: kA.length, adjuntos: kJ.length };
  const total = 1 + kA.length + kJ.length;
  let hechos = 0;
  const pasos: (() => Promise<string | null>)[] = [
    async () => JSON.stringify({ formato: FORMATO, version: 1, fecha: new Date().toISOString(), contenido }),
    async () => JSON.stringify({ t: "ls", v: Object.fromEntries(ls.map((k) => [k, localStorage.getItem(k)])) }),
    ...kA.map((k) => async () => { const v = await leerDe("analisis", k); return v === undefined ? null : JSON.stringify({ t: "analisis", k, v }); }),
    ...kJ.map((k) => async () => {
      const v = await leerDe("adjuntos", k);
      return v instanceof Blob ? JSON.stringify({ t: "adjunto", k, tipo: v.type, b64: await base64(v) }) : null;
    }),
  ];
  let i = 0;
  const texto = new ReadableStream<string>({
    async pull(ctl) {
      while (i < pasos.length) {
        const linea = await pasos[i++]();
        if (i > 2) avance?.(++hechos, total);
        if (linea !== null) { ctl.enqueue(linea + "\n"); return; }
      }
      ctl.close();
    },
  });
  const comprimido = texto.pipeThrough(new TextEncoderStream()).pipeThrough(new CompressionStream("gzip"));
  const blob = await new Response(comprimido).blob();
  return { blob: new Blob([blob], { type: "application/gzip" }), contenido };
}

type ConPicker = { showSaveFilePicker?: (o: unknown) => Promise<FileSystemFileHandle> };

/** Guarda el respaldo: laptop = carpeta que elija el usuario (p. ej. Google Drive); celular = Documentos + Compartir. */
export async function guardarRespaldo(blob: Blob, contenido: Contenido): Promise<string> {
  const nombre = `Prospector-respaldo-${new Date().toISOString().slice(0, 10)}.prmi`;
  const mb = Math.round((blob.size / 1048576) * 10) / 10;
  let donde: string;
  if (plataforma() === "app") {
    const { Filesystem, Directory } = await import("@capacitor/filesystem");
    try { await Filesystem.requestPermissions(); } catch { /* Android ≥ 11 no lo necesita */ }
    const ruta = `Prospector RMI/Respaldos/${nombre}`;
    const PARTE = 3 * 1024 * 1024;          // múltiplo de 3: cada trozo en base64 se decodifica solo
    for (let o = 0; o < blob.size || o === 0; o += PARTE) {
      const data = await base64(blob.slice(o, o + PARTE));
      if (o === 0) await Filesystem.writeFile({ path: ruta, data, directory: Directory.Documents, recursive: true });
      else await Filesystem.appendFile({ path: ruta, data, directory: Directory.Documents });
      if (blob.size === 0) break;
    }
    donde = `Documentos › Prospector RMI › Respaldos › ${nombre}`;
    try {
      const { uri } = await Filesystem.getUri({ path: ruta, directory: Directory.Documents });
      const { Share } = await import("@capacitor/share");
      await Share.share({ title: "Copia de seguridad de Prospector RMI", text: `Respaldo del ${new Date().toLocaleDateString("es-PE")}`,
        files: [uri], dialogTitle: "Guardar la copia en Drive" });
    } catch { /* el usuario cerró «Compartir»: la copia ya quedó en Documentos */ }
  } else if ((window as unknown as ConPicker).showSaveFilePicker) {
    try {
      const h = await (window as unknown as ConPicker).showSaveFilePicker!({ suggestedName: nombre, startIn: "documents",
        types: [{ description: "Copia de seguridad de Prospector RMI", accept: { "application/gzip": [".prmi"] } }] });
      const w = await (h as unknown as { createWritable: () => Promise<WritableStream> }).createWritable();
      await blob.stream().pipeTo(w);
      donde = `la carpeta elegida › ${h.name}`;
    } catch (e) {
      if ((e as Error).name === "AbortError") throw new Error("Cancelado");
      await guardarArchivo(blob, nombre);
      donde = `Descargas › ${nombre}`;
    }
  } else {
    await guardarArchivo(blob, nombre);
    donde = `Descargas › ${nombre}`;
  }
  try { localStorage.setItem(ULTIMO, JSON.stringify({ fecha: new Date().toISOString(), nombre, mb, contenido })); } catch { /* lleno */ }
  return donde;
}

async function* lineas(f: Blob): AsyncGenerator<string> {
  const cab = new Uint8Array(await f.slice(0, 2).arrayBuffer());
  // (los tipos de TS 5.7 para streams de bytes no casan entre sí: se pasan como `BufferSource`)
  let s = f.stream() as unknown as ReadableStream<BufferSource>;
  if (cab[0] === 0x1f && cab[1] === 0x8b) s = s.pipeThrough(new DecompressionStream("gzip")) as unknown as ReadableStream<BufferSource>;
  const r = s.pipeThrough(new TextDecoderStream()).getReader();
  let resto = "";
  for (;;) {
    const { value, done } = await r.read();
    if (done) break;
    resto += value;
    let i: number;
    while ((i = resto.indexOf("\n")) >= 0) {
      const l = resto.slice(0, i);
      resto = resto.slice(i + 1);
      if (l.trim()) yield l;
    }
  }
  if (resto.trim()) yield resto;
}

const deBase64 = (b64: string, tipo: string) => fetch(`data:${tipo || "application/octet-stream"};base64,${b64}`).then((r) => r.blob());

/** Lee solo la cabecera (fecha y contenido) para confirmar antes de restaurar. */
export async function cabecera(f: Blob): Promise<{ fecha: string; contenido: Contenido }> {
  for await (const l of lineas(f)) {
    const c = JSON.parse(l);
    if (c.formato !== FORMATO) throw new Error("No es una copia de seguridad de Prospector RMI");
    return { fecha: c.fecha, contenido: c.contenido };
  }
  throw new Error("Archivo vacío");
}

/** Restaura: lo que está en la copia reemplaza a lo del dispositivo; lo que no está en la copia se conserva. */
export async function restaurar(f: Blob, avance?: (h: number, t: number) => void): Promise<Contenido> {
  const n: Contenido = { claves: 0, analisis: 0, adjuntos: 0 };
  let total = 0;
  let primera = true;
  for await (const l of lineas(f)) {
    const x = JSON.parse(l);
    if (primera) {
      if (x.formato !== FORMATO) throw new Error("No es una copia de seguridad de Prospector RMI");
      total = (x.contenido?.analisis ?? 0) + (x.contenido?.adjuntos ?? 0);
      primera = false;
      continue;
    }
    if (x.t === "ls") {
      for (const [k, v] of Object.entries(x.v as Record<string, string | null>)) {
        if (!k.startsWith(PREFIJO) || v == null) continue;
        try { localStorage.setItem(k, v); n.claves++; } catch { /* sin espacio */ }
      }
    } else if (x.t === "analisis") {
      await escribirEn("analisis", x.k, x.v); n.analisis++;
      avance?.(n.analisis + n.adjuntos, total);
    } else if (x.t === "adjunto") {
      await escribirEn("adjuntos", x.k, await deBase64(x.b64, x.tipo)); n.adjuntos++;
      avance?.(n.analisis + n.adjuntos, total);
    }
  }
  if (primera) throw new Error("Archivo vacío");
  return n;
}
