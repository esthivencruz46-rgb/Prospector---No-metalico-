// VIDEO DEL RECORRIDO (02/01/2027, pedido del usuario: «al final se le tiene que generar un video decente»).
// Se arma EN EL CELULAR, sin servidor: mediabunny (MPL-2.0) + WebCodecs codifican MP4 H.264 (o WebM VP9/VP8 si el
// celular no codifica H.264). Fondo: imagen satelital de Esri si hay internet; SIN SEÑAL, la geología de INGEMMET
// guardada en la app (la misma del mapa sin conexión); si tampoco está, un fondo liso con la grilla.
// Guion: portada (nombre, fecha, km, tiempo, fotos) → el camino se dibuja con la cámara siguiendo el avance; al llegar
// a cada foto o video, la toma a pantalla completa con su N.º, hora, coordenadas, altitud, precisión y la brújula →
// resumen con todo el camino y las cifras → cierre.
import { leerAdjunto } from "./almacen";
import { cardinal } from "./brujula";
import { poligonosEnRecuadro } from "./geologiaLocal";
import { distanciaKm } from "./geo";
import { duracion, estadisticas, fechaPeru, fotogramaVideo, horaPeru, km, recuadro, utmTexto, type Marca, type Recorrido } from "./recorrido";

export interface OpcionesVideo { vertical: boolean; segFoto: number; clips: boolean }
export interface VideoHecho { blob: Blob; ext: "mp4" | "webm"; seg: number; fondo: "satelite" | "geologia" | "liso" }

const FPS = 30;
const TESELA = 256;
const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services";
const ROSA = "#ff3385";
const AZUL = "#2563eb";
const VIOLETA = "#7c3aed";
const FUENTE = '"Inter Variable", "Inter", system-ui, sans-serif';
const MONO = '"JetBrains Mono", ui-monospace, monospace';

const mx = (lon: number) => (lon + 180) / 360;
const my = (lat: number) => { const s = Math.sin(lat * Math.PI / 180); return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI); };
const lonDe = (x: number) => x * 360 - 180;
const latDe = (y: number) => Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180 / Math.PI;
const suave = (t: number) => (t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t));
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

// ------------------------------------------------------------------ fondo
interface Fondo {
  lienzo: HTMLCanvasElement;
  ox: number; oy: number; mundo: number;     // px del mosaico = normalizado × mundo − origen
  tipo: VideoHecho["fondo"];
  atrib: string;
}

async function teselas(ctx: CanvasRenderingContext2D, capa: string, lista: [number, number][], z: number, ox: number, oy: number,
                       signal?: AbortSignal, ms = 9000): Promise<number> {
  let ok = 0, i = 0;
  const una = async () => {
    while (i < lista.length) {
      if (signal?.aborted) return;
      const [tx, ty] = lista[i++];
      const ctl = new AbortController();
      const t = window.setTimeout(() => ctl.abort(), ms);
      try {
        const r = await fetch(`${ESRI}/${capa}/MapServer/tile/${z}/${ty}/${tx}`, { signal: ctl.signal });
        if (!r.ok) continue;
        const bm = await createImageBitmap(await r.blob());
        ctx.drawImage(bm, tx * TESELA - ox, ty * TESELA - oy);
        bm.close();
        ok++;
      } catch { /* sin señal o tesela que no existe */ } finally { window.clearTimeout(t); }
    }
  };
  await Promise.all(Array.from({ length: 6 }, una));
  return ok;
}

async function armarFondo(r: Recorrido, W: number, H: number, avance: (t: string) => void, signal?: AbortSignal): Promise<Fondo> {
  let [o, s, e, n] = recuadro(r)!;
  const pLon = Math.max((e - o) * 0.2, 0.003), pLat = Math.max((n - s) * 0.2, 0.003);
  o -= pLon; e += pLon; s -= pLat; n += pLat;
  let X0 = mx(o), X1 = mx(e), Y0 = my(n), Y1 = my(s);
  const asp = W / H;
  if ((X1 - X0) / (Y1 - Y0) < asp) { const c = (X0 + X1) / 2, w = (Y1 - Y0) * asp; X0 = c - w / 2; X1 = c + w / 2; }
  else { const c = (Y0 + Y1) / 2, h = (X1 - X0) / asp; Y0 = c - h / 2; Y1 = c + h / 2; }
  // el mosaico mide entre 1,2 y 2,4 veces el cuadro: la cámara se acerca (× 1,45) sin que se vea borroso
  let z = Math.ceil(Math.log2((W * 1.2) / ((X1 - X0) * TESELA)));
  z = Math.max(3, Math.min(17, z));
  const mundo = TESELA * 2 ** z;
  const ancho = Math.max(1, Math.round((X1 - X0) * mundo)), alto = Math.max(1, Math.round((Y1 - Y0) * mundo));
  const ox = X0 * mundo, oy = Y0 * mundo;
  const c = document.createElement("canvas");
  c.width = ancho; c.height = alto;
  const ctx = c.getContext("2d")!;
  const g = ctx.createLinearGradient(0, 0, 0, alto);
  g.addColorStop(0, "#1e2a36"); g.addColorStop(1, "#121a23");
  ctx.fillStyle = g; ctx.fillRect(0, 0, ancho, alto);
  let tipo: VideoHecho["fondo"] = "liso", atrib = "";
  const lista: [number, number][] = [];
  for (let tx = Math.floor(ox / TESELA); tx <= Math.floor((ox + ancho) / TESELA); tx++)
    for (let ty = Math.floor(oy / TESELA); ty <= Math.floor((oy + alto) / TESELA); ty++) lista.push([tx, ty]);
  if (navigator.onLine !== false && lista.length <= 160) {
    avance("Bajando la imagen satelital…");
    // una tesela de prueba primero: sin señal no se espera por todas
    const prueba = await teselas(ctx, "World_Imagery", lista.slice(0, 1), z, ox, oy, signal, 7000);
    if (prueba) {
      const ok = await teselas(ctx, "World_Imagery", lista.slice(1), z, ox, oy, signal) + 1;
      if (ok / lista.length >= 0.7) {
        tipo = "satelite";
        atrib = "Imagen: Esri World Imagery";
        await teselas(ctx, "Reference/World_Boundaries_and_Places", lista, z, ox, oy, signal);
      }
    }
  }
  if (tipo === "liso") {
    ctx.fillStyle = g; ctx.fillRect(0, 0, ancho, alto);
    avance("Sin internet: fondo con la geología guardada en la app…");
    const pols = await poligonosEnRecuadro(lonDe(X0), latDe(Y1), lonDe(X1), latDe(Y0)).catch(() => []);
    if (pols.length) {
      tipo = "geologia";
      atrib = "Geología: INGEMMET (copia guardada en la app)";
      ctx.lineWidth = 0.8;
      ctx.strokeStyle = "rgba(20,20,20,.35)";
      for (const p of pols) {
        ctx.beginPath();
        for (const an of p.anillos) {
          an.forEach(([la, lo], k) => { const x = mx(lo) * mundo - ox, y = my(la) * mundo - oy; if (k) ctx.lineTo(x, y); else ctx.moveTo(x, y); });
          ctx.closePath();
        }
        ctx.globalAlpha = 0.82;
        ctx.fillStyle = p.color || "#8a8f98";
        ctx.fill("evenodd");
        ctx.globalAlpha = 1;
        ctx.stroke();
      }
    }
    // grilla en grados (4–8 líneas por lado)
    const paso = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1].find((p) => (lonDe(X1) - lonDe(X0)) / p <= 8) ?? 1;
    ctx.strokeStyle = "rgba(255,255,255,.16)";
    ctx.lineWidth = 1;
    for (let lo = Math.ceil(lonDe(X0) / paso) * paso; lo < lonDe(X1); lo += paso) {
      const x = mx(lo) * mundo - ox; ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, alto); ctx.stroke();
    }
    for (let la = Math.ceil(latDe(Y1) / paso) * paso; la < latDe(Y0); la += paso) {
      const y = my(la) * mundo - oy; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(ancho, y); ctx.stroke();
    }
    if (!atrib) atrib = "Sin internet: fondo sin imagen";
  }
  return { lienzo: c, ox, oy, mundo, tipo, atrib };
}

// ------------------------------------------------------------------ camino
interface PuntoPx { x: number; y: number; t: number; alt: number | null; d: number }     // d = m desde el inicio

function camino(r: Recorrido, f: Fondo): { pts: PuntoPx[]; cortes: number[]; total: number } {
  const pts: PuntoPx[] = [];
  const cortes: number[] = [];                 // índice donde empieza cada tramo (después de una pausa)
  let d = 0, ant: [number, number] | null = null;
  for (const t of r.tramos) {
    if (!t.length) continue;
    if (pts.length) cortes.push(pts.length);
    for (const p of t) {
      if (ant) d += distanciaKm(ant[0], ant[1], p[1], p[2]) * 1000;
      ant = [p[1], p[2]];
      pts.push({ x: mx(p[2]) * f.mundo - f.ox, y: my(p[1]) * f.mundo - f.oy, t: p[0], alt: p[3], d });
    }
  }
  return { pts, cortes, total: d };
}

/** Posición en el camino a `d` metros del inicio (interpolada). */
function enCamino(pts: PuntoPx[], d: number): { x: number; y: number; t: number; alt: number | null; i: number } {
  if (!pts.length) return { x: 0, y: 0, t: 0, alt: null, i: 0 };
  let lo = 0, hi = pts.length - 1;
  if (d <= pts[0].d) return { ...pts[0], i: 0 };
  if (d >= pts[hi].d) return { ...pts[hi], i: hi };
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (pts[m].d <= d) lo = m; else hi = m; }
  const a = pts[lo], b = pts[hi], k = b.d > a.d ? (d - a.d) / (b.d - a.d) : 0;
  return { x: lerp(a.x, b.x, k), y: lerp(a.y, b.y, k), t: lerp(a.t, b.t, k), alt: a.alt == null || b.alt == null ? (a.alt ?? b.alt) : lerp(a.alt, b.alt, k), i: lo };
}

// ------------------------------------------------------------------ dibujo
function caja(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

function circuloMarca(ctx: CanvasRenderingContext2D, x: number, y: number, r: number, color: string, txt: string, rumbo: number | null) {
  if (rumbo != null) {                          // la flecha: hacia dónde apuntaba la cámara
    const a = rumbo * Math.PI / 180, ux = Math.sin(a), uy = -Math.cos(a), vx = -uy, vy = ux;
    const tri = (k: number) => {
      ctx.beginPath();
      ctx.moveTo(x + ux * (r + 13 + k), y + uy * (r + 13 + k));
      ctx.lineTo(x + ux * r * 0.5 + vx * (r * 0.62 + k), y + uy * r * 0.5 + vy * (r * 0.62 + k));
      ctx.lineTo(x + ux * r * 0.5 - vx * (r * 0.62 + k), y + uy * r * 0.5 - vy * (r * 0.62 + k));
      ctx.closePath();
    };
    tri(2.5); ctx.fillStyle = "#fff"; ctx.fill();
    tri(0); ctx.fillStyle = color; ctx.fill();
  }
  ctx.beginPath(); ctx.arc(x, y, r + 2, 0, Math.PI * 2); ctx.fillStyle = "rgba(0,0,0,.75)"; ctx.fill();
  ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fillStyle = color; ctx.fill();
  ctx.lineWidth = 2.5; ctx.strokeStyle = "#fff"; ctx.stroke();
  ctx.fillStyle = "#fff"; ctx.font = `700 ${Math.round(r * 1.05)}px ${FUENTE}`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(txt, x, y + 1);
}

function brujula(ctx: CanvasRenderingContext2D, cx: number, cy: number, R: number, rumbo: number | null) {
  ctx.save();
  ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2);
  ctx.fillStyle = "rgba(10,16,24,.72)"; ctx.fill();
  ctx.lineWidth = 2; ctx.strokeStyle = "rgba(255,255,255,.55)"; ctx.stroke();
  ctx.font = `700 ${Math.round(R * 0.26)}px ${FUENTE}`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  [["N", 0], ["E", 90], ["S", 180], ["O", 270]].forEach(([t, g]) => {
    const a = (g as number) * Math.PI / 180;
    ctx.fillStyle = t === "N" ? "#ff6b6b" : "rgba(255,255,255,.8)";
    ctx.fillText(t as string, cx + Math.sin(a) * R * 0.74, cy - Math.cos(a) * R * 0.74);
  });
  for (let k = 0; k < 16; k++) {
    const a = k * 22.5 * Math.PI / 180, r0 = R * (k % 4 ? 0.9 : 0.86);
    ctx.beginPath(); ctx.moveTo(cx + Math.sin(a) * r0, cy - Math.cos(a) * r0); ctx.lineTo(cx + Math.sin(a) * R * 0.97, cy - Math.cos(a) * R * 0.97);
    ctx.strokeStyle = "rgba(255,255,255,.45)"; ctx.lineWidth = 1.5; ctx.stroke();
  }
  if (rumbo != null) {
    const a = rumbo * Math.PI / 180, ux = Math.sin(a), uy = -Math.cos(a), vx = -uy, vy = ux;
    ctx.beginPath();
    ctx.moveTo(cx + ux * R * 0.62, cy + uy * R * 0.62);
    ctx.lineTo(cx - ux * R * 0.2 + vx * R * 0.16, cy - uy * R * 0.2 + vy * R * 0.16);
    ctx.lineTo(cx - ux * R * 0.2 - vx * R * 0.16, cy - uy * R * 0.2 - vy * R * 0.16);
    ctx.closePath(); ctx.fillStyle = "#facc15"; ctx.fill();
    ctx.lineWidth = 1.5; ctx.strokeStyle = "rgba(0,0,0,.6)"; ctx.stroke();
  } else {
    ctx.fillStyle = "rgba(255,255,255,.75)"; ctx.font = `600 ${Math.round(R * 0.2)}px ${FUENTE}`;
    ctx.fillText("sin", cx, cy - R * 0.1); ctx.fillText("brújula", cx, cy + R * 0.14);
  }
  ctx.restore();
}

// ------------------------------------------------------------------ tomas (fotos y videos)
interface Toma {
  m: Marca;
  dm: number;                  // m del camino donde se tomó
  dur: number;                 // s en el video
  foto?: HTMLCanvasElement;    // foto (o fotograma) ya reducida
  fondo?: HTMLCanvasElement;   // la misma, desenfocada, para rellenar los lados
  clip?: { siguiente: () => Promise<HTMLCanvasElement | OffscreenCanvas | null>; cerrar: () => void };
}

async function lienzoDe(fuente: ImageBitmap | HTMLImageElement, max: number): Promise<HTMLCanvasElement> {
  const w = fuente instanceof HTMLImageElement ? fuente.naturalWidth : fuente.width;
  const h = fuente instanceof HTMLImageElement ? fuente.naturalHeight : fuente.height;
  const k = Math.min(1, max / Math.max(w, h, 1));
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(h * k));
  c.getContext("2d")!.drawImage(fuente, 0, 0, c.width, c.height);
  return c;
}

function desenfocado(foto: HTMLCanvasElement, W: number, H: number): HTMLCanvasElement {
  const c = document.createElement("canvas");
  c.width = Math.round(W / 4); c.height = Math.round(H / 4);          // chico y estirado = desenfoque barato
  const x = c.getContext("2d")!;
  const k = Math.max(c.width / foto.width, c.height / foto.height) * 1.1;
  x.filter = "blur(6px)";
  x.drawImage(foto, (c.width - foto.width * k) / 2, (c.height - foto.height * k) / 2, foto.width * k, foto.height * k);
  x.filter = "none";
  x.fillStyle = "rgba(8,12,18,.5)"; x.fillRect(0, 0, c.width, c.height);
  return c;
}

async function prepararToma(t: Toma, W: number, H: number, op: OpcionesVideo) {
  const b = await leerAdjunto(t.m.id);
  if (!b) return;
  if (t.m.tipo === "foto") {
    try {
      const bm = await createImageBitmap(b, { imageOrientation: "from-image" } as ImageBitmapOptions);
      t.foto = await lienzoDe(bm, 1600);
      bm.close();
    } catch { /* formato que este navegador no lee (HEIC…) */ }
  } else {
    if (op.clips) {
      try {
        const mb = await import("mediabunny");
        const input = new mb.Input({ formats: mb.ALL_FORMATS, source: new mb.BlobSource(b) });
        const pista = await input.getPrimaryVideoTrack();
        if (pista && await pista.canDecode()) {
          const dur = Math.min(6, Math.max(0.5, (await pista.computeDuration()) - 0.05));
          const lado = Math.min(1280, Math.max(pista.displayWidth, pista.displayHeight));
          // poolSize 2: solo se usan dos lienzos a la vez (el que se muestra y el siguiente), no uno por fotograma
          const sink = new mb.CanvasSink(pista, { ...(pista.displayWidth >= pista.displayHeight ? { width: lado } : { height: lado }), poolSize: 2 });
          const it = sink.canvases(0, dur);
          let actual: HTMLCanvasElement | OffscreenCanvas | null = null;
          let prox = await it.next();
          let tc = 0;
          t.dur = dur + 0.9;
          t.clip = {
            siguiente: async () => {
              while (!prox.done && prox.value.timestamp <= tc + 1e-6) { actual = prox.value.canvas; prox = await it.next(); }
              tc += 1 / FPS;
              return actual;
            },
            cerrar: () => { void it.return(undefined).catch(() => undefined).finally(() => { try { input.dispose(); } catch { /* ya cerrado */ } }); },
          };
        }
      } catch { /* códec que este celular no decodifica: se usa el fotograma */ }
    }
    if (!t.clip) {
      const f = await fotogramaVideo(b, 1600);
      if (f) {
        const im = new Image();
        im.src = f.img;
        await im.decode().catch(() => undefined);
        t.foto = await lienzoDe(im, 1600);
      }
    }
  }
  if (t.foto) t.fondo = desenfocado(t.foto, W, H);
}

// ------------------------------------------------------------------ principal
export async function crearVideo(r: Recorrido, op: OpcionesVideo, avance: (f: number, txt: string) => void, signal?: AbortSignal): Promise<VideoHecho> {
  if (!recuadro(r)) throw new Error("El recorrido no tiene puntos GPS ni fotos ubicadas.");
  if (typeof VideoEncoder === "undefined") throw new Error("Este navegador no puede crear videos (falta WebCodecs). Actualiza Chrome o el WebView del celular.");
  const W = op.vertical ? 720 : 1280, H = op.vertical ? 1280 : 720;
  avance(0, "Preparando…");
  const mb = await import("mediabunny");
  const codec = await mb.getFirstEncodableVideoCodec(["avc", "vp9", "vp8"], { width: W, height: H });
  if (!codec) throw new Error("Este celular no tiene un codificador de video que sirva (H.264, VP9 o VP8).");
  await Promise.all([document.fonts.load(`700 30px ${FUENTE}`), document.fonts.load(`400 20px ${MONO}`)]).catch(() => undefined);
  const fondo = await armarFondo(r, W, H, (t) => avance(0.02, t), signal);
  if (signal?.aborted) throw new Error("Cancelado");
  const { pts, cortes, total } = camino(r, fondo);
  const est = estadisticas(r);
  const P = (lat: number, lon: number) => ({ x: mx(lon) * fondo.mundo - fondo.ox, y: my(lat) * fondo.mundo - fondo.oy });

  // tomas en el orden del camino (por la hora: el punto del GPS más cercano en el tiempo)
  const tomas: Toma[] = r.marcas.filter((m) => m.lat != null && m.lon != null).map((m) => {
    let dm = 0;
    if (pts.length) {
      let best = 0, mejor = Infinity;
      for (let i = 0; i < pts.length; i++) { const dt = Math.abs(pts[i].t - m.t); if (dt < mejor) { mejor = dt; best = i; } }
      dm = pts[best].d;
    }
    return { m, dm, dur: Math.max(1.5, op.segFoto) };
  }).sort((a, b) => a.dm - b.dm || a.m.t - b.m.t);
  for (let k = 0; k < tomas.length; k++) {
    if (signal?.aborted) throw new Error("Cancelado");
    avance(0.03 + 0.05 * (k / Math.max(1, tomas.length)), `Preparando ${tomas[k].m.tipo === "video" ? "el video" : "la foto"} N.º ${tomas[k].m.n}…`);
    await prepararToma(tomas[k], W, H, op);
  }

  // guion: portada → viajes y tomas → resumen → cierre
  type Escena = { tipo: "portada" | "resumen" | "cierre"; dur: number } | { tipo: "viaje"; d0: number; d1: number; dur: number }
    | { tipo: "toma"; toma: Toma; dur: number };
  const escenas: Escena[] = [{ tipo: "portada", dur: 3.2 }];
  const tViaje = pts.length > 1 ? Math.min(24, Math.max(8, 7 + 0.9 * est.km)) : 0;
  let d = 0;
  const viaje = (d1: number) => {
    const dur = total > 0 ? tViaje * (d1 - d) / total : 0;
    if (dur >= 0.05) escenas.push({ tipo: "viaje", d0: d, d1, dur });
    d = d1;
  };
  for (const t of tomas) {
    viaje(t.dm);
    if (t.foto || t.clip) escenas.push({ tipo: "toma", toma: t, dur: t.dur });
  }
  viaje(total);
  escenas.push({ tipo: "resumen", dur: 4.8 }, { tipo: "cierre", dur: 1.6 });
  const inicios: number[] = [];
  let tt = 0;
  for (const e of escenas) { inicios.push(tt); tt += e.dur; }
  const duracionVideo = tt;
  const cuadros = Math.round(duracionVideo * FPS);
  const tRuta0 = escenas[0].dur, tResumen = inicios[escenas.findIndex((e) => e.tipo === "resumen")];

  // ---- lienzos
  const lienzo = document.createElement("canvas");
  lienzo.width = W; lienzo.height = H;
  const ctx = lienzo.getContext("2d")!;
  const mosW = fondo.lienzo.width, mosH = fondo.lienzo.height;
  const recorte = (cx: number, cy: number, zoom: number) => {
    const sw = mosW / zoom, sh = mosH / zoom;
    const sx = Math.min(Math.max(0, cx - sw / 2), mosW - sw), sy = Math.min(Math.max(0, cy - sh / 2), mosH - sh);
    return { sx, sy, sw, sh, k: W / sw };
  };
  // mapa chico (esquina de las tomas): todo el camino sobre el fondo
  // cabe en una caja de la esquina (en vertical el fondo es alto y un 30 % del ancho lo hacía enorme)
  const cajaW = op.vertical ? W * 0.36 : W * 0.3, cajaH = op.vertical ? H * 0.22 : H * 0.3;
  const escMini = Math.min(cajaW / mosW, cajaH / mosH);
  const mini = document.createElement("canvas");
  mini.width = Math.max(1, Math.round(mosW * escMini)); mini.height = Math.max(1, Math.round(mosH * escMini));
  {
    const x = mini.getContext("2d")!;
    x.drawImage(fondo.lienzo, 0, 0, mini.width, mini.height);
    const k = mini.width / mosW;
    x.lineJoin = "round"; x.lineCap = "round";
    for (const [w, c] of [[5, "#fff"], [2.6, ROSA]] as [number, string][]) {
      x.lineWidth = w; x.strokeStyle = c; x.beginPath();
      pts.forEach((p, i) => { if (i === 0 || cortes.includes(i)) x.moveTo(p.x * k, p.y * k); else x.lineTo(p.x * k, p.y * k); });
      x.stroke();
    }
  }

  const dibujarRuta = (v: { sx: number; sy: number; k: number }, hasta: number, tenue: boolean) => {
    const X = (x: number) => (x - v.sx) * v.k, Y = (y: number) => (y - v.sy) * v.k;
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    if (tenue && pts.length > 1) {
      ctx.lineWidth = 3; ctx.strokeStyle = "rgba(255,255,255,.38)"; ctx.setLineDash([2, 7]); ctx.beginPath();
      pts.forEach((p, i) => { if (i === 0 || cortes.includes(i)) ctx.moveTo(X(p.x), Y(p.y)); else ctx.lineTo(X(p.x), Y(p.y)); });
      ctx.stroke(); ctx.setLineDash([]);
    }
    const fin = enCamino(pts, hasta);
    for (const [w, c] of [[10, "rgba(255,255,255,.95)"], [5.5, ROSA]] as [number, string][]) {
      ctx.lineWidth = w; ctx.strokeStyle = c; ctx.beginPath();
      for (let i = 0; i <= fin.i && i < pts.length; i++) {
        const p = pts[i];
        if (i === 0 || cortes.includes(i)) ctx.moveTo(X(p.x), Y(p.y)); else ctx.lineTo(X(p.x), Y(p.y));
      }
      if (pts.length) ctx.lineTo(X(fin.x), Y(fin.y));
      ctx.stroke();
    }
    return { X, Y, fin };
  };

  const hud = (v: { k: number }, lat: number, lineas: string[]) => {
    // recuadro arriba a la izquierda
    ctx.font = `700 ${op.vertical ? 30 : 28}px ${FUENTE}`;
    const w1 = ctx.measureText(r.nombre).width;
    ctx.font = `500 ${op.vertical ? 24 : 21}px ${FUENTE}`;
    const w2 = Math.max(0, ...lineas.map((l) => ctx.measureText(l).width));
    const bw = Math.min(W - 48, Math.max(w1, w2) + 40), bh = 56 + lineas.length * (op.vertical ? 32 : 28);
    caja(ctx, 24, 24, bw, bh, 14); ctx.fillStyle = "rgba(10,16,24,.72)"; ctx.fill();
    ctx.fillStyle = ROSA; ctx.fillRect(24, 24, 6, bh);
    ctx.textAlign = "left"; ctx.textBaseline = "alphabetic";
    ctx.fillStyle = "#fff"; ctx.font = `700 ${op.vertical ? 30 : 28}px ${FUENTE}`;
    ctx.fillText(r.nombre, 44, 24 + 40, bw - 30);
    ctx.font = `500 ${op.vertical ? 24 : 21}px ${FUENTE}`; ctx.fillStyle = "rgba(255,255,255,.85)";
    lineas.forEach((l, i) => ctx.fillText(l, 44, 24 + 40 + (i + 1) * (op.vertical ? 32 : 28), bw - 30));
    // escala gráfica (abajo a la izquierda)
    const mpp = Math.cos(lat * Math.PI / 180) * 2 * Math.PI * 6378137 / fondo.mundo / v.k;
    const objetivo = mpp * W * 0.18;
    const largo = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000].reduce((a, b) => (Math.abs(b - objetivo) < Math.abs(a - objetivo) ? b : a));
    const px = largo / mpp;
    const by = H - (op.vertical ? 80 : 44);
    caja(ctx, 24, by - 34, px + 40, 50, 10); ctx.fillStyle = "rgba(10,16,24,.62)"; ctx.fill();
    ctx.fillStyle = "#fff"; ctx.fillRect(44, by, px, 5);
    ctx.fillRect(44, by - 7, 2, 12); ctx.fillRect(44 + px - 2, by - 7, 2, 12);
    ctx.font = `600 17px ${FUENTE}`; ctx.textAlign = "center";
    ctx.fillText(largo >= 1000 ? `${largo / 1000} km` : `${largo} m`, 44 + px / 2, by - 10);
    // norte
    const nx = W - 52, ny = 60;
    ctx.beginPath(); ctx.arc(nx, ny, 26, 0, Math.PI * 2); ctx.fillStyle = "rgba(10,16,24,.62)"; ctx.fill();
    ctx.beginPath(); ctx.moveTo(nx, ny - 18); ctx.lineTo(nx + 9, ny + 10); ctx.lineTo(nx, ny + 4); ctx.lineTo(nx - 9, ny + 10); ctx.closePath();
    ctx.fillStyle = "#fff"; ctx.fill();
    ctx.font = `700 14px ${FUENTE}`; ctx.fillText("N", nx, ny + 24);
    // fuente del fondo y marca
    ctx.font = `500 14px ${FUENTE}`; ctx.textAlign = "right"; ctx.fillStyle = "rgba(255,255,255,.8)";
    ctx.fillText(`${fondo.atrib} · Prospector RMI`, W - 20, H - (op.vertical ? 30 : 16));
  };

  const mapa = (seg: number, hasta: number, vista: { cx: number; cy: number; zoom: number }, tenue: boolean, pulso: number) => {
    const v = recorte(vista.cx, vista.cy, vista.zoom);
    ctx.drawImage(fondo.lienzo, v.sx, v.sy, v.sw, v.sh, 0, 0, W, H);
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, "rgba(0,0,0,.18)"); g.addColorStop(0.5, "rgba(0,0,0,0)"); g.addColorStop(1, "rgba(0,0,0,.22)");
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    const { X, Y, fin } = dibujarRuta(v, hasta, tenue);
    // tramos sin grabar: punteado gris
    ctx.setLineDash([9, 8]); ctx.lineWidth = 3; ctx.strokeStyle = "rgba(210,214,220,.9)";
    for (const c of cortes) if (pts[c].d <= hasta) { ctx.beginPath(); ctx.moveTo(X(pts[c - 1].x), Y(pts[c - 1].y)); ctx.lineTo(X(pts[c].x), Y(pts[c].y)); ctx.stroke(); }
    ctx.setLineDash([]);
    if (pts.length) circuloMarca(ctx, X(pts[0].x), Y(pts[0].y), 14, "#15803d", "I", null);
    if (pts.length && hasta >= total - 0.5 && total > 0) circuloMarca(ctx, X(pts[pts.length - 1].x), Y(pts[pts.length - 1].y), 14, "#b91c1c", "F", null);
    for (const t of tomas) if (t.dm <= hasta + 0.5) {
      const q = P(t.m.lat!, t.m.lon!);
      circuloMarca(ctx, X(q.x), Y(q.y), 14, t.m.tipo === "video" ? VIOLETA : AZUL, String(t.m.n), t.m.rumbo);
    }
    if (pts.length && hasta < total - 0.5) {            // el que avanza
      const x = X(fin.x), y = Y(fin.y);
      ctx.beginPath(); ctx.arc(x, y, 16 + 8 * pulso, 0, Math.PI * 2); ctx.fillStyle = `rgba(255,51,133,${0.35 * (1 - pulso)})`; ctx.fill();
      ctx.beginPath(); ctx.arc(x, y, 10, 0, Math.PI * 2); ctx.fillStyle = "#fff"; ctx.fill();
      ctx.beginPath(); ctx.arc(x, y, 6.5, 0, Math.PI * 2); ctx.fillStyle = ROSA; ctx.fill();
    }
    const lat = pts.length ? latDe((fin.y + fondo.oy) / fondo.mundo) : (tomas[0]?.m.lat ?? -12);
    const lineas = tenue
      ? [`${horaPeru(fin.t || r.inicio)} · ${km(Math.max(0, hasta) / 1000)}${fin.alt != null ? ` · ${Math.round(fin.alt)} m s. n. m. (GPS)` : ""}`]
      : [`${fechaPeru(r.inicio)} · ${km(est.km)} · ${duracion(est.grabadoSeg)}`];
    hud(v, lat, lineas);
    void seg;
  };

  const vistaCompleta = { cx: mosW / 2, cy: mosH / 2, zoom: 1 };
  let suaveX = vistaCompleta.cx, suaveY = vistaCompleta.cy;

  const tarjeta = async (t: Toma, p: number, dur: number) => {
    // fondo desenfocado + la foto entera (leve acercamiento) + datos abajo + brújula + mapa chico
    const alfa = Math.min(1, p * dur / 0.45, (1 - p) * dur / 0.45);
    let img: CanvasImageSource | null = t.foto ?? null, iw = t.foto?.width ?? 0, ih = t.foto?.height ?? 0;
    if (t.clip) {
      const c = await t.clip.siguiente();
      if (c) { img = c; iw = c.width; ih = c.height; }
      if (c && !t.fondo) { const tmp = document.createElement("canvas"); tmp.width = c.width; tmp.height = c.height; tmp.getContext("2d")!.drawImage(c, 0, 0); t.fondo = desenfocado(tmp, W, H); }
    }
    ctx.save();
    ctx.globalAlpha = alfa;
    if (t.fondo) ctx.drawImage(t.fondo, 0, 0, W, H); else { ctx.fillStyle = "#0b1118"; ctx.fillRect(0, 0, W, H); }
    const barra = op.vertical ? 300 : 168;
    if (img && iw && ih) {
      const kb = t.clip ? 1 : 1 + 0.05 * p;
      const s = Math.min(W / iw, (H - barra) / ih) * kb;
      const w = iw * s, h = ih * s;
      ctx.drawImage(img, (W - w) / 2, (H - barra - h) / 2, w, h);
    }
    // franja de datos
    const g = ctx.createLinearGradient(0, H - barra - 50, 0, H);
    g.addColorStop(0, "rgba(8,12,18,0)"); g.addColorStop(0.25, "rgba(8,12,18,.82)"); g.addColorStop(1, "rgba(8,12,18,.95)");
    ctx.fillStyle = g; ctx.fillRect(0, H - barra - 50, W, barra + 50);
    const m = t.m;
    const R = op.vertical ? 70 : 58;
    const bx = W - R - 28, byC = H - barra / 2 - (op.vertical ? 30 : 0);
    brujula(ctx, bx, byC, R, m.rumbo);
    ctx.textAlign = "center"; ctx.textBaseline = "alphabetic"; ctx.fillStyle = "#fff";
    ctx.font = `700 ${op.vertical ? 24 : 20}px ${FUENTE}`;
    ctx.fillText(m.rumbo != null ? `${Math.round(m.rumbo) % 360}° ${cardinal(m.rumbo)}` : "—", bx, byC + R + (op.vertical ? 30 : 24));
    const x0 = 32, ancho = bx - R - 40 - x0;
    ctx.textAlign = "left";
    const y0 = H - barra + (op.vertical ? 46 : 38);
    ctx.fillStyle = m.tipo === "video" ? "#c4b5fd" : "#93c5fd";
    ctx.font = `700 ${op.vertical ? 34 : 30}px ${FUENTE}`;
    ctx.fillText(`${m.tipo === "video" ? "Video" : "Foto"} N.º ${m.n} · ${horaPeru(m.t)}`, x0, y0, ancho);
    ctx.fillStyle = "#fff";
    ctx.font = `500 ${op.vertical ? 23 : 20}px ${MONO}`;
    const lat = m.lat!, lon = m.lon!;
    const l2 = `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
    const l3 = `UTM ${utmTexto(lat, lon)}`;
    const l4 = [m.alt != null ? `Alt. GPS ${Math.round(m.alt)} m` : "", m.prec != null ? `Precisión ±${Math.round(m.prec)} m` : ""].filter(Boolean).join(" · ");
    const paso = op.vertical ? 34 : 28;
    ctx.fillText(l2, x0, y0 + paso, ancho);
    ctx.fillText(l3, x0, y0 + 2 * paso, ancho);
    ctx.font = `500 ${op.vertical ? 23 : 20}px ${FUENTE}`;
    if (l4) ctx.fillText(l4, x0, y0 + 3 * paso, ancho);
    if (m.nota) {
      ctx.fillStyle = "#fde68a";
      ctx.font = `italic 500 ${op.vertical ? 23 : 19}px ${FUENTE}`;
      ctx.fillText(m.nota.length > 90 ? m.nota.slice(0, 88) + "…" : m.nota, x0, y0 + (l4 ? 4 : 3) * paso, ancho);
    }
    // mapa chico con la posición de la toma
    const mw = mini.width, mh = mini.height, mx0 = W - mw - 24, my0 = 24;
    ctx.save();
    caja(ctx, mx0, my0, mw, mh, 12); ctx.clip();
    ctx.drawImage(mini, mx0, my0);
    const q = P(lat, lon), kk = mw / mosW;
    circuloMarca(ctx, mx0 + q.x * kk, my0 + q.y * kk, 9, m.tipo === "video" ? VIOLETA : AZUL, String(m.n), m.rumbo);
    ctx.restore();
    caja(ctx, mx0, my0, mw, mh, 12); ctx.lineWidth = 2; ctx.strokeStyle = "rgba(255,255,255,.7)"; ctx.stroke();
    if (m.tipo === "video") {                          // marca de video
      ctx.beginPath(); ctx.arc(52, 52, 24, 0, Math.PI * 2); ctx.fillStyle = "rgba(124,58,237,.85)"; ctx.fill();
      ctx.beginPath(); ctx.moveTo(45, 40); ctx.lineTo(64, 52); ctx.lineTo(45, 64); ctx.closePath(); ctx.fillStyle = "#fff"; ctx.fill();
    }
    ctx.restore();
  };

  const portada = (p: number) => {
    const v = recorte(vistaCompleta.cx, vistaCompleta.cy, 1 + 0.04 * p);
    ctx.drawImage(fondo.lienzo, v.sx, v.sy, v.sw, v.sh, 0, 0, W, H);
    dibujarRuta(v, 0, true);
    ctx.fillStyle = "rgba(8,12,18,.62)"; ctx.fillRect(0, 0, W, H);
    const a = suave(p / 0.25);
    ctx.globalAlpha = a;
    ctx.textAlign = "center"; ctx.textBaseline = "alphabetic";
    ctx.fillStyle = "#d39c5f"; ctx.font = `700 ${op.vertical ? 24 : 22}px ${FUENTE}`;
    ctx.fillText("RECORRIDO DE CAMPO", W / 2, H / 2 - 70);
    ctx.fillStyle = "#fff"; ctx.font = `800 ${op.vertical ? 48 : 52}px ${FUENTE}`;
    ctx.fillText(r.nombre, W / 2, H / 2 - 10, W - 80);
    ctx.font = `500 ${op.vertical ? 26 : 26}px ${FUENTE}`; ctx.fillStyle = "rgba(255,255,255,.88)";
    ctx.fillText(`${fechaPeru(r.inicio)} · ${horaPeru(r.inicio)}–${horaPeru(r.fin ?? r.inicio)}`, W / 2, H / 2 + 38, W - 80);
    const cifras = `${km(est.km)} · ${duracion(est.grabadoSeg)} · ${est.fotos} foto${est.fotos === 1 ? "" : "s"}${est.videos ? ` · ${est.videos} video${est.videos === 1 ? "" : "s"}` : ""}`;
    ctx.fillText(cifras, W / 2, H / 2 + 78, W - 80);
    ctx.font = `500 16px ${FUENTE}`; ctx.fillStyle = "rgba(255,255,255,.6)";
    ctx.fillText(`Prospector RMI · ${fondo.atrib}`, W / 2, H - 36);
    ctx.globalAlpha = 1;
  };

  const resumenFinal = (p: number, tEnResumen: number) => {
    const w = suave(tEnResumen / 1.0);
    const vista = { cx: lerp(suaveX, vistaCompleta.cx, w), cy: lerp(suaveY, vistaCompleta.cy, w), zoom: lerp(1.45, 1, w) };
    mapa(0, total, vista, false, 0);
    const a = suave((tEnResumen - 0.8) / 0.6);
    if (a <= 0) return;
    ctx.globalAlpha = a;
    const filas = [["Distancia", km(est.km)], ["Tiempo", duracion(est.grabadoSeg) + (est.pausaSeg >= 60 ? ` (pausa ${duracion(est.pausaSeg)})` : "")],
                   ...(est.altMin != null ? [["Altitud GPS", `${Math.round(est.altMin)}–${Math.round(est.altMax!)} m`], ["Desnivel", `+${Math.round(est.sube)} m / −${Math.round(est.baja)} m`]] : []),
                   ["Fotos · videos", `${est.fotos} · ${est.videos}`]];
    const bw = op.vertical ? W - 48 : 420, fh = 38, bh = 60 + filas.length * fh;
    const bx = op.vertical ? 24 : W - bw - 24, by = op.vertical ? H - bh - 110 : H - bh - 64;
    caja(ctx, bx, by, bw, bh, 16); ctx.fillStyle = "rgba(10,16,24,.82)"; ctx.fill();
    ctx.fillStyle = "#d39c5f"; ctx.fillRect(bx, by, bw, 5);
    ctx.textAlign = "left"; ctx.fillStyle = "#fff"; ctx.font = `700 22px ${FUENTE}`;
    ctx.fillText("Resumen del recorrido", bx + 22, by + 40);
    filas.forEach(([k, v], i) => {
      const y = by + 40 + (i + 1) * fh;
      ctx.font = `500 19px ${FUENTE}`; ctx.fillStyle = "rgba(255,255,255,.7)"; ctx.textAlign = "left"; ctx.fillText(k, bx + 22, y);
      ctx.font = `700 19px ${FUENTE}`; ctx.fillStyle = "#fff"; ctx.textAlign = "right"; ctx.fillText(v, bx + bw - 22, y);
    });
    ctx.globalAlpha = 1;
    void p;
  };

  const cierre = (p: number) => {
    resumenFinal(1, 99);
    ctx.fillStyle = `rgba(8,12,18,${suave(p / 0.7)})`; ctx.fillRect(0, 0, W, H);
    const a = suave((p - 0.35) / 0.4);
    if (a > 0) {
      ctx.globalAlpha = a; ctx.textAlign = "center"; ctx.fillStyle = "#fff"; ctx.font = `800 40px ${FUENTE}`;
      ctx.fillText("PROSPECTOR RMI", W / 2, H / 2);
      ctx.font = `500 20px ${FUENTE}`; ctx.fillStyle = "#d39c5f";
      ctx.fillText("Exploración de no metálicos", W / 2, H / 2 + 36);
      ctx.globalAlpha = 1;
    }
  };

  // ---- codificar
  const output = new mb.Output({
    format: codec === "avc" ? new mb.Mp4OutputFormat({ fastStart: "in-memory" }) : new mb.WebMOutputFormat(),
    target: new mb.BufferTarget(),
  });
  const fuenteVideo = new mb.CanvasSource(lienzo, {
    codec,
    bitrate: codec === "avc" ? 3_500_000 : 3_000_000,   // ~13 MB por 30 s a 720p (QUALITY_HIGH daba 31 MB)
    keyFrameInterval: 2,
  });
  output.addVideoTrack(fuenteVideo, { frameRate: FPS });
  await output.start();
  try {
    let escena = 0;
    for (let f = 0; f < cuadros; f++) {
      if (signal?.aborted) throw new Error("Cancelado");
      const seg = f / FPS;
      while (escena < escenas.length - 1 && seg >= inicios[escena + 1]) {
        const e = escenas[escena];
        if (e.tipo === "toma") e.toma.clip?.cerrar();
        escena++;
      }
      const e = escenas[escena];
      const enEscena = seg - inicios[escena];
      const p = Math.min(1, enEscena / e.dur);
      const pulso = (seg * 1.2) % 1;
      // cámara: se acerca al empezar el camino y sigue el avance
      const zoomSeg = suave((seg - tRuta0) / 1.0);
      const sigue = (x: number, y: number) => {
        suaveX = lerp(suaveX, x, 0.12); suaveY = lerp(suaveY, y, 0.12);
        return { cx: lerp(vistaCompleta.cx, suaveX, zoomSeg), cy: lerp(vistaCompleta.cy, suaveY, zoomSeg), zoom: lerp(1, 1.45, zoomSeg) };
      };
      if (e.tipo === "portada") portada(p);
      else if (e.tipo === "viaje") {
        const dd = lerp(e.d0, e.d1, p);
        const q = enCamino(pts, dd);
        mapa(seg, dd, sigue(q.x, q.y), true, pulso);
      } else if (e.tipo === "toma") {
        const q = P(e.toma.m.lat!, e.toma.m.lon!);
        mapa(seg, e.toma.dm, sigue(pts.length ? enCamino(pts, e.toma.dm).x : q.x, pts.length ? enCamino(pts, e.toma.dm).y : q.y), true, pulso);
        await tarjeta(e.toma, p, e.dur);
      } else if (e.tipo === "resumen") resumenFinal(p, seg - tResumen);
      else cierre(p);
      await fuenteVideo.add(seg, 1 / FPS);
      if (f % 10 === 0) avance(0.08 + 0.9 * (f / cuadros), `Creando el video… ${Math.round((f / cuadros) * 100)} %`);
    }
    await output.finalize();
  } catch (err) {
    await output.cancel().catch(() => undefined);
    for (const t of tomas) t.clip?.cerrar();
    throw err;
  }
  const buf = (output.target as InstanceType<typeof mb.BufferTarget>).buffer;
  if (!buf) throw new Error("No se pudo terminar el video.");
  avance(1, "Listo");
  const ext = codec === "avc" ? "mp4" : "webm";
  return { blob: new Blob([buf], { type: ext === "mp4" ? "video/mp4" : "video/webm" }), ext, seg: duracionVideo, fondo: fondo.tipo };
}
