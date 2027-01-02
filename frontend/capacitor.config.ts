import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "pe.prospector.rmi",
  appName: "Prospector RMI",
  webDir: "dist",
  // RECORRIDO DE CAMPO (02/01/2027): el GPS sigue grabando con la pantalla apagada (plugin
  // @capacitor-community/background-geolocation). Con el puente nuevo, Android deja de entregar las posiciones a la
  // app a los ~5 min en segundo plano; el puente «legacy» las sigue entregando.
  android: { useLegacyBridge: true },
};

export default config;
