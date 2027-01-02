// BRÚJULA DE LAS FOTOS Y VIDEOS DEL RECORRIDO (02/01/2027, pedido del usuario: «tanto foto como video sean
// georreferenciados, brújula»). Da el RUMBO hacia donde apunta la CÁMARA trasera: con el celular de pie la cámara mira
// por detrás (eje −z del aparato), así que se usa la orientación completa (alfa, beta, gamma), no solo «360 − alfa»
// (eso es la parte de arriba del celular, que con el celular de pie apunta al cielo). Con el celular acostado la
// cámara mira al suelo: entonces vale la parte de arriba. Es el norte MAGNÉTICO (el sensor del celular) y funciona sin
// señal ni internet. Se lee al tocar «Foto» o «Video» (con la cámara del sistema abierta la app no recibe el sensor).

export interface LecturaBrujula {
  rumbo: number;        // grados desde el norte magnético, 0–360
  inclin: number;       // cámara: + hacia arriba, − hacia abajo (grados)
  fuente: "camara" | "arriba" | "ios";
  t: number;
}

let ultima: LecturaBrujula | null = null;
let usuarios = 0;
let suave: number | null = null;
let evento = "";

const RAD = Math.PI / 180;
const norm = (g: number) => ((g % 360) + 360) % 360;

/** Rumbo de la cámara trasera (o de la parte de arriba si el celular está acostado) a partir de alfa, beta y gamma
 *  (W3C DeviceOrientation: rotación Z-X'-Y''; marco tierra x = este, y = norte, z = arriba). */
export function rumboCamara(alfa: number, beta: number, gamma: number, giroPantalla = 0): { rumbo: number; inclin: number; fuente: "camara" | "arriba" } {
  const ca = Math.cos(alfa * RAD), sa = Math.sin(alfa * RAD);
  const cb = Math.cos(beta * RAD), sb = Math.sin(beta * RAD);
  const cg = Math.cos(gamma * RAD), sg = Math.sin(gamma * RAD);
  // −(tercera columna de R): hacia donde mira la cámara trasera
  const ve = -ca * sg - sa * sb * cg;
  const vn = -sa * sg + ca * sb * cg;
  const vz = -cb * cg;
  const inclin = Math.asin(Math.max(-1, Math.min(1, vz))) / RAD;
  if (Math.hypot(ve, vn) >= 0.5) return { rumbo: norm(Math.atan2(ve, vn) / RAD), inclin, fuente: "camara" };
  // acostado (la cámara mira al suelo): la parte de arriba del celular, corregida por el giro de la pantalla
  const ye = -sa * cb, yn = ca * cb;
  return { rumbo: norm(Math.atan2(ye, yn) / RAD + giroPantalla), inclin, fuente: "arriba" };
}

function alLeer(ev: DeviceOrientationEvent & { webkitCompassHeading?: number }) {
  let r: { rumbo: number; inclin: number; fuente: LecturaBrujula["fuente"] } | null = null;
  if (typeof ev.webkitCompassHeading === "number") {            // iPhone: ya viene en grados desde el norte
    r = { rumbo: norm(ev.webkitCompassHeading), inclin: ev.beta != null ? ev.beta - 90 : 0, fuente: "ios" };
  } else if (ev.absolute && ev.alpha != null && ev.beta != null && ev.gamma != null) {
    r = rumboCamara(ev.alpha, ev.beta, ev.gamma, screen.orientation?.angle ?? 0);
  }
  if (!r) return;
  // suavizado circular (el sensor tiembla ±2–3°)
  suave = suave == null ? r.rumbo : norm(suave + ((((r.rumbo - suave) % 360) + 540) % 360 - 180) * 0.3);
  ultima = { rumbo: suave, inclin: r.inclin, fuente: r.fuente, t: Date.now() };
}

/** Empieza a escuchar el sensor (se puede llamar varias veces: cuenta cuántos lo usan). Devuelve cómo soltarlo. */
export function escucharBrujula(): () => void {
  if (typeof window === "undefined") return () => undefined;
  if (usuarios++ === 0) {
    evento = "ondeviceorientationabsolute" in window ? "deviceorientationabsolute" : "deviceorientation";
    window.addEventListener(evento, alLeer as EventListener, true);
  }
  let suelto = false;
  return () => {
    if (suelto) return;
    suelto = true;
    if (--usuarios === 0) {
      window.removeEventListener(evento, alLeer as EventListener, true);
      suave = null;
    }
  };
}

/** Última lectura si tiene menos de `maxEdad` ms (si no, null: sin brújula o sensor quieto sin avisar). */
export function lecturaBrujula(maxEdad = 3000): LecturaBrujula | null {
  return ultima && Date.now() - ultima.t <= maxEdad ? ultima : null;
}

/** iPhone pide permiso para el sensor (con un toque del usuario); Android no. */
export async function permisoBrujula(): Promise<void> {
  const D = (window as unknown as { DeviceOrientationEvent?: { requestPermission?: () => Promise<string> } }).DeviceOrientationEvent;
  try { if (D?.requestPermission) await D.requestPermission(); } catch { /* sin brújula: la foto queda sin rumbo */ }
}

const RUMBOS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO"];
/** 125 → «SE» (rosa de 16 rumbos, como backend/recorrido.py). */
export function cardinal(r: number): string {
  return RUMBOS[Math.floor((norm(r) + 11.25) / 22.5) % 16];
}
