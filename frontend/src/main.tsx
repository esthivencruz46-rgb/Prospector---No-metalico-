import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import Falla from "./Falla";
import "@fontsource-variable/inter";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/600.css";
import "./styles.css";
import "./diseno.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Falla>
      <App />
    </Falla>
  </StrictMode>,
);

// Promesas sin atrapar (p. ej. una petición que falla mientras el servidor despierta): se registran y NO tumban la app
window.addEventListener("unhandledrejection", (ev) => {
  console.warn("Petición sin respuesta:", ev.reason);
  ev.preventDefault();
});

// PWA: solo en la web publicada (no en desarrollo ni dentro del APK de Capacitor)
const esCapacitor = (window as unknown as { Capacitor?: unknown }).Capacitor !== undefined;
// 14/12/2026: la web publicada en el servidor de Render (VITE_SIN_SW) va sin service worker: comparte origen con el
// API y el service worker guardaría sus respuestas
// 25/12/2026: la laptop abre la versión COMPILADA en localhost:5173 (con service worker); si alguna vez se vuelve a
// abrir la de desarrollo en esa dirección, se quita para que no sirva archivos guardados de la otra
if ((import.meta.env.VITE_SIN_SW || import.meta.env.DEV) && "serviceWorker" in navigator) {
  navigator.serviceWorker.getRegistrations().then((rs) => rs.forEach((r) => void r.unregister())).catch(() => undefined);
}
if (import.meta.env.PROD && !import.meta.env.VITE_SIN_SW && "serviceWorker" in navigator && !esCapacitor) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => { /* sin PWA, la app igual funciona */ });
  });
}
