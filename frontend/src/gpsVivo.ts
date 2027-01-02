// GPS DEL RECORRIDO (02/01/2027). El GPS recibe los satélites y funciona SIN señal de telefonía ni internet (pedido del
// usuario: «en los lugares no habrá señal»); sin datos móviles la primera posición puede tardar 1–3 min a cielo abierto.
//   · App (APK): plugin @capacitor-community/background-geolocation = servicio en primer plano con aviso fijo en la
//     barra del celular: sigue grabando con la pantalla apagada o con otra app abierta (la cámara). Necesita
//     `android.useLegacyBridge` en capacitor.config.ts (si no, Android corta los avisos a los 5 min en segundo plano).
//   · Navegador: watchPosition + pantalla encendida (el navegador no graba con la pantalla apagada).
import { registerPlugin } from "@capacitor/core";
import type { BackgroundGeolocationPlugin } from "@capacitor-community/background-geolocation";
import { plataforma } from "./almacen";

export interface Fix {
  lat: number;
  lon: number;
  alt: number | null;      // altitud del GPS (elipsoide WGS 84: referencial)
  prec: number | null;     // m
  vel: number | null;      // m/s
  rumbo: number | null;    // rumbo de avance del GPS (no la brújula)
  t: number;               // ms
}
export interface ErrorGps { codigo: "permiso" | "apagado" | "otro"; mensaje: string }

let plugin: BackgroundGeolocationPlugin | null = null;
const bg = () => (plugin ??= registerPlugin<BackgroundGeolocationPlugin>("BackgroundGeolocation"));

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
/** Hora de la posición: la del GPS si coincide con el reloj del celular (±10 min); si no (reloj o GPS desfasado), la
 *  del celular, porque las fotos se comparan con ese reloj. Las posiciones que llegan tarde conservan su hora real. */
const horaFix = (t: unknown): number => {
  const g = num(t), ahora = Date.now();
  return g != null && Math.abs(g - ahora) < 600_000 ? g : ahora;
};

/** Empieza a recibir posiciones; devuelve cómo detenerlas. */
export async function vigilarGps(alFix: (f: Fix) => void, alError: (e: ErrorGps) => void): Promise<() => void> {
  if (plataforma() === "app") {
    try {
      const id = await bg().addWatcher({
        backgroundTitle: "Prospector RMI · grabando el recorrido",
        backgroundMessage: "El GPS sigue grabando. Toca aquí para volver a la app.",
        requestPermissions: true, stale: false, distanceFilter: 0,
      }, (loc, err) => {
        if (err) {
          alError({ codigo: err.code === "NOT_AUTHORIZED" ? (/disabled/i.test(err.message) ? "apagado" : "permiso") : "otro", mensaje: err.message });
          return;
        }
        if (loc) alFix({ lat: loc.latitude, lon: loc.longitude, alt: num(loc.altitude), prec: num(loc.accuracy),
                         vel: num(loc.speed), rumbo: num(loc.bearing), t: horaFix(loc.time) });
      });
      return () => { void bg().removeWatcher({ id }).catch(() => undefined); };
    } catch {
      /* APK anterior sin el plugin: como en el navegador */
    }
  }
  if (!navigator.geolocation) {
    alError({ codigo: "otro", mensaje: "Este dispositivo no da la ubicación." });
    return () => undefined;
  }
  const id = navigator.geolocation.watchPosition(
    (p) => alFix({ lat: p.coords.latitude, lon: p.coords.longitude, alt: num(p.coords.altitude), prec: num(p.coords.accuracy),
                   vel: num(p.coords.speed), rumbo: num(p.coords.heading), t: horaFix(p.timestamp) }),
    // el tiempo agotado (3) NO detiene la vigilancia: solo avisa que aún no hay satélites
    (e) => alError({ codigo: e.code === 1 ? "permiso" : "otro", mensaje: e.code === 3 ? "Buscando satélites…" : e.message }),
    { enableHighAccuracy: true, maximumAge: 0, timeout: 60000 },
  );
  return () => navigator.geolocation.clearWatch(id);
}

/** Abre los ajustes de la app (permiso de ubicación) en el celular. */
export function abrirAjustesUbicacion() {
  if (plataforma() === "app") void bg().openSettings().catch(() => undefined);
}
