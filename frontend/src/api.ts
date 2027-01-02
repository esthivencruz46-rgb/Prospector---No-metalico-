// Cliente del backend (FastAPI en Render). GEOCATMIN no permite que el
// navegador lea su JSON (no envía CORS), por eso las búsquedas pasan por
// el backend; las IMÁGENES del mapa sí se piden directo (ver Mapa.tsx).

// Servidor (backend): el de la compilación (VITE_API_URL) o el que el usuario escribió en la app (APK: si Render le
// asigna otro nombre al servicio, se cambia sin volver a compilar). Clave `prospector-rmi:api`.
const API_DEFECTO = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const CLAVE_API = "prospector-rmi:api";

/** Mensaje legible del error del servidor; en un 422 (datos rechazados) dice QUÉ campo y por qué. */
export function textoDetalle(det: unknown, status: number): string {
  if (typeof det === "string") return det;
  if (Array.isArray(det) && det.length) {
    const d = det[0] as { loc?: unknown[]; msg?: string };
    const campo = (d.loc ?? []).filter((x) => x !== "body").join(" › ");
    return `El servidor rechazó los datos (${status})${campo ? ` en «${campo}»` : ""}: ${d.msg ?? "dato no válido"}`;
  }
  return `Error ${status} del servidor`;
}

export const API_URL: string = (() => {
  try { return (localStorage.getItem(CLAVE_API) || API_DEFECTO).replace(/\/$/, ""); } catch { return API_DEFECTO; }
})();
/** Pide la dirección del servidor y recarga la app (vacío = volver a la de fábrica). */
export function cambiarServidor() {
  const v = window.prompt(`Dirección del servidor de la app (vacío = ${API_DEFECTO})`, API_URL);
  if (v === null) return;
  const limpio = v.trim().replace(/\/$/, "");
  try {
    if (!limpio || limpio === API_DEFECTO) localStorage.removeItem(CLAVE_API);
    else localStorage.setItem(CLAVE_API, /^https?:\/\//.test(limpio) ? limpio : `https://${limpio}`);
  } catch { /* sin almacenamiento */ }
  window.location.reload();
}

export type Clase = "A" | "B" | "C";

/** Lugar del buscador (GET /lugares): ciudad, caserío, capital, laguna, nevado, cerro… */
export interface LugarBuscado {
  nombre: string; tipo: string; lat: number; lon: number;
  departamento?: string; provincia?: string; km_planta?: number;
}

export interface Material {
  id: string;
  nombre: string;
  activo: boolean;
  sinonimos: string[];
  usuario?: boolean;  // creada en el editor (no de fábrica)
  sql50?: string;     // filtro del mapa «rocas de interés» (geología 1:50 000)
  sql100?: string;    // ídem 1:100 000
}

/** Definición de una materia prima en el editor (palabras por clase, formaciones, descartes, muestras). */
export interface DefMateria {
  id?: string;
  nombre: string;
  sinonimos: string[];
  clases: { A: string[]; B: string[]; C: string[] };
  formaciones: string[];
  descartar: string[];
  rmi: string[];
  nota: string;
  fabrica?: boolean;  // de fábrica: solo lectura (se puede duplicar)
}

/** Química de laboratorio de una muestra RMI ("Roca Total", %). */
export interface QuimicaRMI {
  SiO2?: number; Fe2O3?: number; Al2O3?: number; TiO2?: number; CaO?: number;
  MgO?: number; K2O?: number; Na2O?: number; LOI?: number;
  cuarzo_drx?: number;
}

/** Muestra del inventario RMI de INGEMMET (NO es una cantera: es un punto
 *  muestreado en un estudio regional, casi siempre con análisis químico). */
export interface RegistroRMI {
  tipo_capa: string; // "Arena Silícea" | "Sílice"
  nombre: string;
  lon: number;
  lat: number;
  codigo?: string;
  muestra?: string;
  ubicacion?: string;
  hoja?: string;
  proyecto?: string;
  quimica: QuimicaRMI;
  enlaces: { titulo: string; url: string }[];
  atributos: Record<string, unknown>;
}

export interface Formacion {
  id: string; // "chimu"… o "texto:…" para una búsqueda libre
  nombre: string;
  tipo: "Formación" | "Grupo" | "Roca" | "Depósito" | "Búsqueda";
  nota?: string; // aviso (p. ej. "arena silícea" no existe en los mapas de INGEMMET)
  palabras?: string[]; // búsqueda libre: palabras que deben aparecer (sin tildes)
  edad: string;
  region: string;
  descripcion: string;
  sql50: string;
  sql100: string | null;
}

export interface HojaFormacion {
  hoja: string; // CODHOJA, p. ej. "27k4" (a veces "08b3")
  poligonos: number;
}

/** Una unidad geológica en el punto tocado («Ver información» de la tarjeta de la cuadrícula). */
export interface UnidadPunto {
  escala: "50K" | "100K";
  unidad: string;
  simbolo: string;
  litologia: string;
  descripcion: string;
  rocas: string[];            // LITO1–3 (solo la 1:50 000)
  clase: Clase | null;        // para la materia prima elegida
  motivo: string | null;
  lectura: { nivel: string; roca?: string | null; a_favor: string[]; en_contra: string[]; espesor?: string | null } | null;
}
export interface InfoPunto {
  lat: number; lon: number; material: string;
  fuente: "local" | "geocatmin" | "app";   // copia de la laptop · GEOCATMIN en vivo · copia guardada en la app
  fecha: string | null;
  carta: "50K" | "100K" | null;            // la que manda en ese punto (1:50 000 si cubre)
  unidades: UnidadPunto[];
  avisos: string[];
}

/** Área protegida o restringida para concesiones (GEOCATMIN · SERV_AREA_RESERVADA). */
export interface Restriccion {
  tipo: string;        // «Área natural protegida (ANP)», «Zona arqueológica»…
  nivel: "prohibido" | "restringido";
  nombre: string;
  categoria: string;   // «RESERVA NACIONAL», «PARQUE NACIONAL»…
  uso: string;         // ANP: DIRECTO / INDIRECTO
  norma: string;
  ha_en_cuadricula: number;
  pct_cuadricula: number;
  nota: string;
}

/** Cuánto de una zona favorable cae en áreas prohibidas/restringidas. */
export interface RestriccionZona {
  nivel: "prohibido" | "restringido";
  pct: number;
  nombres: string[];
}

export interface Bibliografia {
  boletines: { tipo: string; serie: string; numero: string; titulo: string; url: string; cita: string }[];
  memorias: { cita: string; poligonos: number; buscar: string }[];
  hoja100k: { codigo: string; nombre: string; zip: string; png: string } | null;
  busquedas: { titulo: string; url: string }[];
  avisos: string[];
  nota: string;
}

export interface Afloramiento {
  id: string;
  clase: Clase;
  motivo: string;
  escala: "50K" | "100K";
  unidad: string;
  formaciones: string[]; // ids del catálogo
  roca_dominante: string; // LITO1 de la 50K ("" en 100K)
  rocas?: string[];        // LITO1–3 de la 50K: principal, secundaria, terciaria
  restriccion?: RestriccionZona | null; // parte de la zona en área protegida/restringida
  libre_pct?: number | null;            // % de la zona sin concesión y fuera de áreas restringidas
  util_pct?: number | null;             // % de la zona libre Y utilizable (sin chacras, pueblos, vías, ríos)
  negociable_pct?: number | null;       // % de la zona sobre concesión titulada / en trámite, apta (negociable)
  concesiones?: ConcesionEnZona[];      // derechos mineros que tocan la zona
  peso_geo?: number;                    // peso geológico (A 1 · B 0,7 · C 0,4): ≥ 0,6 entra en la Prioridad libre
  /** dolomita / feldespatos (backend lectura_materias): aptitud para vidrio leída de la descripción; null = no nombra la roca */
  lectura?: { p: number; nivel: "alta" | "media" | "baja" | "no"; roca: string; favor: string[]; contra: string[] } | null;

  litologia: string;
  descripcion: string;
  area_ha: number;
  partes: number;
  centro: [number, number];
  geometria: GeoJSON.Polygon | GeoJSON.MultiPolygon;
}

export interface ResultadoBusqueda {
  material: string;
  material_nombre: string;
  area_km2: number;
  centro: [number, number];
  rmi: RegistroRMI[];
  escala_usada: "50K" | "100K" | null;
  motivo_escala: string;
  /** versión de la regla de la carta (19/12/2026: 50K por área + 100K en los huecos); sin ella se vuelve a buscar */
  regla_carta?: string;
  cobertura_50k: boolean;
  afloramientos: Afloramiento[];
  resumen: { rmi: number; clase_A: number; clase_B: number; clase_C: number; ha_favorables: number };
  avisos: string[];
  segundos: number;
  fuente: string;
  /** resultado vacío del análisis «solo satélite» (no se consultó la geología) */
  soloSatelite?: boolean;
  /** áreas protegidas/restringidas dentro del área (null = no se pudo consultar) */
  restricciones?: Restriccion[] | null;
  libres?: Libres | null;
}

/** Resumen de una cuadrícula en un barrido de región (backend/barrido.py). */
export interface FilaBarrido {
  codigo: string; ok: boolean; error?: string;
  puntaje?: number;
  ha?: Record<Clase, number>; ha_util?: Record<Clase, number>;
  util_pct_celda?: number | null; libre_pct_celda?: number | null; n_concesiones?: number | null;
  prohibido?: boolean; escala?: string | null; muestras?: number; zonas_100k_A_ha?: number;
  mejor_zona?: { clase: Clase; unidad: string; ha_util: number; centro: [number, number] } | null;
  resultado?: ResultadoBusqueda;
}
export interface EstadoBarrido { total: number; hechas: number; terminado: boolean; cancelado: boolean; segundos: number; resultados: FilaBarrido[] }

/** Cifras de tonelaje de un método (en toda la zona o solo en lo libre). */
export interface CifrasTonelaje { area_ha: number; volumen_m3: number; toneladas: number; espesor_medio_m: number; espesor_max_m: number }
export interface Tonelaje {
  metodos: Record<"cerro" | "dunas" | "manto", { metodo: string; explica: string; total: CifrasTonelaje; libre?: CifrasTonelaje }>;
  recomendado: "cerro" | "dunas" | "manto"; por_que: string; tipo: string | null;
  densidad_t_m3: number; potencia_max_m: number | null; potencia_manto_m: number;
  cota_min_m: number; cota_max_m: number; dem: string; nota: string;
}
/** TONELAJE POR SECCIONES de una concesión (backend/cubicacion.py): m³ sobre el nivel 0 (cota de la vía más cercana);
 *  las toneladas las calcula la app con el peso específico que pone el usuario. */
export interface SeccionCub { n: number; posicion_m: number; area_m2: number; ancho_m: number; alto_max_m: number }
export interface TramoCub { de: number; a: number; d_m: number; a1_m2: number; a2_m2: number; dif_pct: number; formula: string; volumen_m3: number }
export interface ParteCub {
  clave: string; n: number; area_ha: number; centro: [number, number];
  nivel0: { cota: number; origen: "vía" | "manual" | "sin vía"; m: number | null; punto_via?: { lat: number; lon: number };
    via: { fuente?: string; tipo?: string; nombre?: string; superficie?: string } | null };
  estructura: { rumbo: number; buz: number; dir_az: number; dir: string; n: number; origen: string; coherencia: number; usada: boolean } | null;
  piso: string; d_m: number; espaciado_pedido_m: number; n_secciones: number; largo_m: number;
  secciones: SeccionCub[]; tramos: TramoCub[]; volumen_m3: number; volumen_prismas_m3: number; dif_pct: number;
  area_sobre_nivel0_ha: number; area_muestreada_ha: number; cota_min: number | null; cota_max: number | null;
  alto_max_m: number; espesor_medio_m: number; prohibido_m3: number; restringido_m3: number; avisos: string[];
}
export interface UnidadCub {
  unidad: string; escala: string; tipo: string; tipo_txt: string; espesor_m: number | null; espesor_origen: string | null;
  area_ha: number; volumen_m3: number; volumen_prismas_m3: number; partes: ParteCub[]; omitidas_ha: number; avisos: string[];
}
export interface Cubicacion {
  concesion: { codigo?: string | null; nombre?: string | null; area_ha: number };
  unidades: UnidadCub[];
  total: { volumen_m3: number; volumen_prismas_m3: number; area_ha: number; prohibido_m3: number; restringido_m3: number;
    areas_prohibidas: string[]; areas_restringidas: string[] };
  metodo: string; formulas: string; nota: string; avisos: string[]; fuentes: string[]; segundos: number;
}
export interface PeticionCubicacion {
  concesion: { codigo?: string; nombre?: string; geometria: unknown };
  zonas: Record<string, unknown>[];
  espaciado?: number; nivel0?: Record<string, number>; espesor?: Record<string, number>;
}
/** ESTUDIOS LOCALES CON SU UBICACIÓN (31/12/2026, pedido del usuario: «no me aparece la ubicación; me sale luego, cuando
 *  ya estoy en el PDF»): los MISMOS puntos numerados del informe (POST /ranking/local/area → informe.puntos_locales). */
/** Foto o figura de un documento de la biblioteca unida a una mención de los estudios locales (02/01/2027): misma
 *  página de la cita o contigua, leyenda que nombra la roca, la unidad o el lugar. Imagen en GET /biblioteca/figura/{imagen}. */
export interface FotoLocal {
  imagen: string; titulo: string; tipo: string; doc: string; anio?: number | null; pagina?: number | null;
  ancho?: number | null; alto?: number | null; ocr?: boolean; archivo?: string | null;
}
export const urlFigura = (imagen: string) => `${API_URL}/biblioteca/figura/${encodeURIComponent(imagen)}`;

export interface PuntoLocal {
  n: number; lat: number; lon: number; utm: { zona: number; este: number; norte: number };
  lugar: string | null; como: string; metodo?: string | null; doc: string; anio?: number | null; pagina?: number | null;
  ocr?: boolean; unidad?: string | null; no_analizada?: boolean; carta?: string | null; carta_escala?: string | null;
  coincide?: string | null; coincide_txt?: string | null; nivel?: string | null; certeza?: string | null;
  superada_por?: string | null; km_area?: number; celda?: string | null; tipo?: string | null; cita?: string | null;
  a_favor?: string[]; en_contra?: string[]; fotos?: FotoLocal[];
}
export interface AreaLocal {
  disponible: boolean; material: string; radio_km?: number; km_planta?: number;
  celdas: { codigo: string; puesto?: number | null; total?: number | null; nivel?: string | null; certeza?: string | null }[];
  puntos: PuntoLocal[]; resto: number;
  sin_punto: { doc: string; anio?: number | null; pagina?: number | null; unidad?: string | null; celda?: string | null;
    ha?: number | null; nivel?: string | null; cita?: string | null; fotos?: FotoLocal[] }[];
  otras: Record<string, number>;
  docs: Record<string, { titulo?: string; archivo?: string | null; anio?: number | null }>;
}
/** Un lugar en el mapa: los puntos de las mismas coordenadas (≈ 10 m), con la etiqueta de sus números («1–7, 12»). */
export interface LugarLocal {
  clave: string; lat: number; lon: number; titulo: string; etiqueta: string; nivel: string; soloSuperadas: boolean;
  pts: PuntoLocal[]; docs: AreaLocal["docs"];
}
export interface Curvas { png: string; sur: number; oeste: number; norte: number; este: number; intervalo_m: number; cota_min: number; cota_max: number }

/** Tipo de tramo de una ruta: pista asfaltada · trocha/afirmado (carro) · a pie (sin vía para carro). */
export type TipoTramo = "pista" | "trocha" | "a_pie";

/** Ruta de la fábrica a un punto, por bloques según el tipo de vía (Valhalla · OpenStreetMap). */
export interface Ruta {
  km_total: number; km_carro: number; km_linea_recta: number;
  resumen: Record<TipoTramo, number>;
  tipos: Record<TipoTramo, string>;
  bloques: { tipo: TipoTramo; nombre: string; km: number; vias: string[]; detalle?: string | null; geometria: GeoJSON.LineString;
    camion?: NivelCamion | null; km_camion?: Partial<Record<NivelCamion, number>> }[];
  destino: [number, number];
  /** Destino con coordenadas en grados y UTM y enlaces de Google Maps (ver el punto · cómo llegar). */
  punto_destino?: PuntoRuta;
  /** ¿Pasa un camión? (10/12/2026) */
  camion?: AccesoCamion;
  fuente: string; nota: string; avisos: string[];
}
export type NivelCamion = "si" | "cuidado" | "no";
export interface PuntoRuta {
  lat: number; lon: number; utm: { zona: string; este: number; norte: number; texto: string };
  maps: string; como_llegar?: string;
}
export interface AccesoCamion {
  veredicto: NivelCamion | "sin_dato"; nombre: string; texto: string;
  km?: Record<NivelCamion, number>; niveles?: Record<NivelCamion, string>;
  tramos_dudosos?: { nivel: NivelCamion; km: number; vias: string[]; desde_km: number; superficies: string[]; inicio: [number, number] }[];
  llega?: PuntoRuta; km_falta_recta?: number; perfil_camion_km?: number; aviso_perfil?: string;
}
/** Derecho minero (catastro de INGEMMET) dentro de la cuadrícula. */
export interface Concesion {
  codigo: string; nombre: string; titular: string;
  estado: string; sustancia: string;
  ha_total: number | null; ha_en_cuadricula: number; pct_cuadricula: number;
  fecha_petitorio: string | null;
  // ficha (análisis desde esta versión; los guardados antes no la traen hasta «↻ Actualizar»)
  estado_detalle?: string; vigente?: boolean; calificacion?: string;
  hora_petitorio?: string | null; carta?: string; ubicacion?: string; expediente_en?: string;
  resolucion_extincion?: string | null;
  vigencia_usd_anual?: number | null; tarifa_usd_ha?: number | null;
  pago?: string;
  indicio_pago?: { nivel: "ok" | "alerta" | "na"; texto: string };
  alertas?: string[];
  /** áreas protegidas o restringidas sobre las que cae el derecho (29/11/2026) */
  restricciones?: { nombre: string; tipo: string; nivel: "prohibido" | "restringido"; ha: number; pct: number }[];
  enlaces?: { titulo: string; url: string }[];
  reinfo?: { nombre: string; actividad: string; derecho_declarado: string; origen: string }[];
  uea?: { codigo: string; nombre: string | null; derechos?: number };
  pasivos?: { n: number; tipos: string[] };
  certificaciones?: { tipo: string; titular: string; proyecto: string; resolucion: string; fecha: string | null; etapa: string; url: string | null }[];
  // ¿qué extrae? (solo no metálicas: INGEMMET no registra el mineral)
  material_probable?: { material: string; fuente: string; texto: string } | null;
  sobre_zonas?: { clase: Clase; unidad: string; litologia: string; pct: number }[];
  indicio_silice?: { nivel: "alto" | "medio"; texto: string };
  actividad?: { nivel: "alta" | "posible" | "sin indicios"; senales: string[] };
}

/** Derecho minero que toca una zona favorable. */
export interface ConcesionEnZona { codigo: string; nombre: string; estado: string; titular: string; pct: number; extinguido?: boolean }

/** Tierra de la cuadrícula sin derecho minero y fuera de áreas protegidas/restringidas (en vivo). */
export interface Libres {
  consultado: string;                  // ISO UTC: cuándo se consultó GEOCATMIN
  catastro_actualizado: string | null; // fecha más reciente del catastro en la cuadrícula
  ha_tierra: number;
  libre_ha: number; libre_pct: number;
  concesiones_ha: number; concesiones_pct: number;
  protegido_ha: number; protegido_pct: number;
  n_concesiones: number;
  concesiones: Concesion[];
  util_pct?: number | null;            // libre Y utilizable para cantera
  util_ha?: number | null;
  no_apto?: { motivo: string; texto: string; ha: number }[] | null;  // libre en papel pero no apto
  cobertura_anio?: number | null;
  nota_uso?: string;
  por_liberarse_ha?: number;           // parte de lo libre que es derecho EXTINGUIDO (falta publicar la L.D.)
  por_liberarse_pct?: number;
  nota_por_liberarse?: string | null;
  /** titulados / en trámite fuera de áreas protegidas: no libres, pero negociables con el titular */
  negociable_ha?: number; negociable_pct?: number; negociable_util_ha?: number | null; negociable_util_pct?: number | null;
  /** (29/11/2026) dentro de un área RESTRINGIDA (no prohibida): libre / concesión, ambas «con permiso» */
  libre_restringido_ha?: number; libre_restringido_pct?: number; negociable_restringido_ha?: number; negociable_restringido_pct?: number;
  nota_restringido?: string | null;
  nota_negociable?: string | null;
  geometria: GeoJSON.Geometry | null;
  nota: string;
}

export interface StatSentinel {
  id: string;
  pixeles: number;
  pct_validos: number;
  /** % de la zona que pasa los tres filtros (NDVI, ferruginosa, arcilla; lo que no se ve no pasa) */
  limpia_pct?: number;
  /** % de los píxeles útiles de la zona excluidos por hierro o arcilla */
  excluido_pct?: number | null;
  oxidos_hierro_pct: number | null;
  arcillas_pct: number | null;
  brillo_pct: number | null;
  ferroso_pct?: number | null;       // hierro ferroso (B11/B8A), rango en la cuadrícula: menos = mejor
  hierro_pct?: number | null;        // hierro total = máx(férrico, ferroso) por píxel: menos = mejor
  cuarzo_aster?: number | null;      // (análisis antiguos: ASTER ya no se usa)
  anomalia_hierro_pct?: number | null;   // % de lo útil con anomalía ferruginosa sobre el corte
  anomalia_arcilla_pct?: number | null;
  /** escala continua 0–100 (posición media de la zona en la cuadrícula): NDVI, BSI y férrico + ferroso */
  ndvi_pct?: number | null;
  bsi_pct?: number | null;
  ferruginosa_pct?: number | null;
}

export interface HistogramaS2 {
  min: number; max: number; cuentas: number[]; percentiles: number[];
}

export interface ResultadoSentinel {
  disponible: boolean;
  motivo?: string;
  bbox?: [number, number, number, number];
  /** imágenes (data URL): silice_limpia, arcillas, ndvi, bsi, ferruginosas, natural, swir */
  capas?: Record<string, string>;
  /** La toma usada: UNA fecha (la más despejada sobre la cuadrícula) o, si el catálogo falla, un mosaico. */
  fuente?: string;              // «Copernicus (Sentinel Hub)» o «AWS · Earth Search (motivo)»
  imagen?: {
    metodo: "una_fecha" | "mosaico";
    fuente?: string;
    fecha_utc?: string;
    fecha_peru?: string;        // "04/04/2026 10:26" (UTC−5)
    nubes_cuadricula: number | null; // % de nubes DENTRO de la cuadrícula
    nubes_escena?: number;      // % de nubes de toda la escena (~110 km)
    despejada?: boolean;        // nubes_cuadricula ≤ nubes_max
    nubes_max?: number;
    revisadas?: number;
    candidatas?: number | unknown[]; // fechas con < 30 % de nubes en 18 meses
    vegetacion_cuadricula?: number;  // % de vegetación (SCL) en la toma elegida (se prefiere la época seca)
    nota?: string;
  };
  /** true = análisis «solo satélite» (sin zonas geológicas) */
  solo_satelite?: boolean;
  /** resumen de toda la cuadrícula (% de área) */
  celda?: {
    /** % de la cuadrícula en zonas A/B y lo que pasa los tres filtros (null en «solo satélite») */
    pct_interes?: number | null; pct_silice_limpia?: number | null;
    pct_oxidos_altos: number;
    pct_vegetacion_nubes_agua: number;
    pct_excluido_hierro_arcilla?: number; pct_hierro_alto?: number; pct_arcilla_alta?: number;
    /** % de la cuadrícula que cumple los tres filtros (NDVI, ferruginosa, arcilla) */
    pct_cumple?: number;
    /** % de los píxeles útiles marcados (sobre el percentil de corte) */
    anomalia_hierro_pct?: number; anomalia_arcilla_pct?: number;
  };
  /** cortes (percentil 0–1) desde los que hierro y arcilla excluyen de la Prioridad libre */
  cortes?: { p_ferruginosa?: number; arcilla: number; p_ndvi?: number; p_ferrico?: number; p_ferroso?: number };   // p_ferrico/p_ferroso: antiguos
  /** para recalcular en la app con otros cortes (cortes.ts): percentiles por píxel + histogramas reales */
  datos?: { formato?: number; rangos: string; base: string;
    hist: Partial<Record<"ferruginosa" | "arcilla" | "ndvi" | "bsi" | "ferrico" | "ferroso", HistogramaS2 | null>> };
  afloramientos?: StatSentinel[];
  pct_area_valida?: number;
  periodo?: string;
  nota?: string;
}

/** Derecho minero del catastro de INGEMMET (cualquier estado y sustancia) — concesiones elegidas, 03/12/2026 */
export interface ConcesionBreve {
  codigo: string; nombre: string; titular: string; estado: string; vigente: boolean; sustancia: string;
  ha_total: number | null; ubicacion: string; fecha_petitorio: string | null;
}
/** geología de un derecho minero: cada unidad de la carta con ha, km² y % (GET /concesiones/{código}/geologia) */
export interface UnidadConcesion {
  escala: "50K" | "100K"; unidad: string; simbolo: string; litologia: string; descripcion: string;
  clase: "A" | "B" | "C" | null; ha: number; km2: number; pct: number; geometria: { type: string; coordinates: unknown };
}
export interface GeologiaConcesion {
  codigo: string; nombre: string; estado: string; ha_total: number; km2_total: number; ha_titulo: number | null;
  material: string; unidades: UnidadConcesion[]; sin_carta_ha: number; sin_carta_pct: number; escalas: string[];
  fuentes: string[]; nota: string;
}
/** derecho minero donde cae un punto o cerca de él (GET /concesiones/cerca, 16/12/2026) */
export interface ConcesionCerca {
  codigo: string; nombre: string; titular: string; estado: string; vigente: boolean; sustancia: string;
  ha_total: number | null; fecha_petitorio: string | null; dentro: boolean; km: number;
}
/** titular de derechos mineros con cuántos tiene (GET /concesiones/titulares, 28/12/2026) */
export interface TitularBreve { titular: string; derechos: number; vigentes: number }
/** un derecho de la lista de un titular: ficha breve + centro, recuadro, cuadrícula 1:25 000 y borde generalizado */
export interface ConcesionDeTitular extends ConcesionBreve {
  centro: [number, number] | null; bbox: number[] | null; celda: string | null;
  geometria: { type: string; coordinates: unknown } | null;
}
/** todos los derechos de un titular (GET /concesiones/titular), vigentes primero */
export interface ConcesionesTitular {
  titular: string; total: number; parcial: boolean;
  resumen: { derechos: number; vigentes: number; ha_total: number; ha_vigentes: number;
    por_estado: Record<string, number>; departamentos: Record<string, number> };
  bbox: number[] | null; concesiones: ConcesionDeTitular[]; consultado: string; fuente: string;
}
/** FUENTES DE INFORMACIÓN (28/12/2026): documento del índice de INGEMMET (SERV_BOLETINES) o de la biblioteca local,
 *  con el área del Perú que estudia y lo que aporta a la app (GET /fuentes) */
export interface FuenteUso {
  cuadriculas_cita: number; cuadriculas_mencion: number; lugares: number; figuras: number; columnas: number;
  quimica: number; supermaduras: boolean; materias: string[];
}
export interface FuenteDoc {
  codigo: string | null; serie: string; tipo: string; capa: number | null; titulo: string; anio: number | null;
  link: string | null; punto: [number, number] | null; lugar: string | null; autor: string | null; tema?: string;
  hojas?: string[]; estado?: string; geom: { type: string; coordinates: unknown } | null;
  bbox: [number, number, number, number] | null; km2: number | null; centro: [number, number] | null; celda?: string | null;
  silicea_ab_km2: number | null; km_fabrica: number | null; nacional?: boolean; area: string | null; area_como?: string | null;
  descargado: boolean; archivo?: string; paginas?: number; ocr?: number; uso: FuenteUso | null;
}
export interface FuenteSerie { id: string; nombre: string; color: string; total: number; descargados: number }
export interface Fuentes {
  generado: string | null; fuente: string | null; biblioteca_en_vivo: boolean; total: number; descargados: number;
  series: FuenteSerie[]; documentos: FuenteDoc[]; nota: string;
}
export interface ConcesionElegida extends ConcesionBreve {
  ha_poligono: number;
  geometria: { type: string; coordinates: unknown };
  bbox: number[];                                   // [oeste, sur, este, norte]
  /** ingresada por el usuario con sus vértices UTM (18/12/2026): no se consulta en el catastro */
  manual?: boolean; datum?: string; zona?: number; vertices?: number[][];
  celdas: { codigo: string; ha: number; pct: number; sur: number; oeste: number; norte: number; este: number }[];
  actualizado_ingemmet: string | null;
  consultado: string;
  fuente: string;
}

/** Lectura de aptitud (dolomita/feldespatos) de zonas ya analizadas: completa análisis guardados sin «lectura». */
export async function lecturasZonas(material: string, zonas: Afloramiento[]): Promise<Record<string, Afloramiento["lectura"]>> {
  const r = await pedir<{ lecturas: Record<string, Afloramiento["lectura"]> }>("/lectura", {
    material, zonas: zonas.map((a) => ({ id: a.id, unidad: a.unidad, litologia: a.litologia, descripcion: a.descripcion,
      rocas: a.rocas ?? [], roca_dominante: a.roca_dominante ?? "" })),
  }, 30000);
  return r.lecturas;
}

// SERVIDOR DORMIDO (11/12/2026): Render gratis se duerme a los 15 min; al despertar (~1 min) o reiniciarse responde
// 502/503/504 o corta la conexión. Esas respuestas se REINTENTAN solas (cada 4–8 s) mientras dure el plazo de la
// petición, en vez de mostrar el error.
const TRANSITORIOS = new Set([502, 503, 504]);
const esperar = (ms: number, signal?: AbortSignal) => new Promise<void>((ok, mal) => {
  const t = setTimeout(ok, ms);
  signal?.addEventListener("abort", () => { clearTimeout(t); mal(new DOMException("cancelado", "AbortError")); }, { once: true });
});

/** fetch que espera al servidor dormido: reintenta 502/503/504 y fallas de red hasta `ms`. */
export async function pedirCrudo(url: string, init: RequestInit = {}, ms = 120000, cancelar?: AbortSignal): Promise<Response> {
  const fin = Date.now() + ms;
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), ms);
  const alCancelar = () => ctrl.abort();
  cancelar?.addEventListener("abort", alCancelar, { once: true });
  init.signal?.addEventListener("abort", alCancelar, { once: true });
  try {
    for (let intento = 0; ; intento++) {
      try {
        const r = await fetch(url, { ...init, signal: ctrl.signal });
        if (!TRANSITORIOS.has(r.status) || Date.now() + 5000 > fin) return r;
      } catch (e) {
        if ((e as Error).name === "AbortError" || !(e instanceof TypeError) || Date.now() + 5000 > fin) throw e;
      }
      await esperar(Math.min(4000 + intento * 1000, 8000), ctrl.signal);
    }
  } catch (e) {
    if ((e as Error).name === "AbortError" && cancelar?.aborted) throw new Error("Cancelado.");
    throw e;
  } finally {
    clearTimeout(t);
    cancelar?.removeEventListener("abort", alCancelar);
  }
}

/** Despierta el servidor (Render gratis) antes de un trabajo largo: espera hasta `ms` a que /health responda. */
export async function despertarServidor(ms = 120000, cancelar?: AbortSignal): Promise<void> {
  const r = await pedirCrudo(`${API_URL}/health`, {}, ms, cancelar).catch((e) => {
    if ((e as Error).message === "Cancelado.") throw e;
    throw new Error("El servidor no despertó. Revisa tu internet y vuelve a intentar en un minuto.");
  });
  if (!r.ok) throw new Error(`El servidor respondió ${r.status} al despertar. Vuelve a intentar en un minuto.`);
}

/** Las materias primas propias viven en el servidor, que en internet (Render) pierde sus archivos al reiniciarse:
 *  App registra aquí cómo volver a subirlas (materiasPropias.ts) y `pedir` reintenta UNA vez (28/12/2026). */
let reponerMaterias: (() => Promise<boolean>) | null = null;
export function alFaltarMateria(f: () => Promise<boolean>) { reponerMaterias = f; }
const SIN_MATERIA = /Material desconocido|No existe esa materia prima/i;

async function pedir<T>(ruta: string, cuerpo?: unknown, ms = 120000, sinReponer = false): Promise<T> {
  try {
    const r = await pedirCrudo(`${API_URL}${ruta}`, {
      method: cuerpo ? "POST" : "GET",
      headers: cuerpo ? { "Content-Type": "application/json" } : undefined,
      body: cuerpo ? JSON.stringify(cuerpo) : undefined,
    }, ms);
    const datos = await r.json().catch(() => ({}));
    if (!r.ok) {
      const det = (datos as { detail?: unknown }).detail;
      const msg = textoDetalle(det, r.status);
      if (!sinReponer && reponerMaterias && SIN_MATERIA.test(msg) && await reponerMaterias().catch(() => false))
        return await pedir<T>(ruta, cuerpo, ms, true);
      throw new Error(msg);
    }
    return datos as T;
  } catch (e) {
    if ((e as Error).name === "AbortError") {
      throw new Error("El servidor tardó demasiado. Si es la primera consulta del día, espera 1 minuto y reintenta (el servidor gratuito se despierta).");
    }
    if (e instanceof TypeError) {
      throw new Error("Sin conexión con el servidor. Revisa tu internet.");
    }
    throw e;
  }
}

/** Comunidad, ámbito de pueblo indígena o reserva PIACI que toca el área (backend/social.py). */
export interface ComunidadSocial {
  capa: number; clave: "campesina" | "nativa" | "pueblo" | "piaci"; tipo: string; fuente: string; nombre: string; lugar: string;
  pueblo: string; categoria: string; estado: string; norma: string; ha_total: number; ha: number; pct: number; partes?: number;
}
export interface ConflictoSocial { tipo: string; caso: string; ubicacion: string; actores: string; estado: string; fecha: string; km: number; lat: number; lon: number }
export interface Social {
  comunidades: ComunidadSocial[]; pueblos: ComunidadSocial[]; piaci: ComunidadSocial[]; conflictos: ConflictoSocial[];
  zonas: { id: string; unidad: string; clase: string; comunidades: { nombre: string; tipo: string; ha: number; pct: number }[] }[];
  departamento: string; campesinas_en_departamento: number | null; nota_campesinas: string; nota_conflictos: string;
  nota_legal: string; defensoria: string; km_conflictos: number; avisos: string[]; fuente: string; consultado: string;
}

export const api = {
  materiales: () => pedir<Material[]>("/materiales", undefined, 60000),
  estado: () => pedir<{ geocatmin: boolean | null; sentinel: boolean; sidemcat?: boolean | null; sidemcat_motivo?: string | null;
    geologia_local: Record<string, string>; geologia_texto?: boolean; geocatmin_respaldo?: boolean | null;
    earthdata?: { con_cuenta: boolean; token_vence?: string | null; token_vencido?: boolean; dias?: number } }>("/estado", undefined, 30000),
  /** «Ver información»: geología del punto (copia local del servidor o GEOCATMIN en vivo; 424 = no respondió) */
  geologiaPunto: (lat: number, lon: number, material: string) =>
    pedir<InfoPunto>(`/geologia/punto?lat=${lat.toFixed(6)}&lon=${lon.toFixed(6)}&material=${encodeURIComponent(material)}`, undefined, 45000),
  /** imagen de la vista con los polígonos de una búsqueda o formación (solo servidor con copia local) */
  urlFiltroImagen: (fid: string, material: string, b: { oeste: number; sur: number; este: number; norte: number }, ancho: number, alto: number) =>
    `${API_URL}/geologia/filtro/imagen?f=${encodeURIComponent(fid)}&material=${encodeURIComponent(material)}&oeste=${b.oeste.toFixed(5)}&sur=${b.sur.toFixed(5)}&este=${b.este.toFixed(5)}&norte=${b.norte.toFixed(5)}&ancho=${ancho}&alto=${alto}`,
  buscar: (material: string, poligono: number[][]) =>
    pedir<ResultadoBusqueda>("/buscar", { material, poligono }),
  sentinel: (poligono: number[][], afloramientos: Afloramiento[]) =>
    pedir<ResultadoSentinel>("/sentinel", {
      poligono,
      afloramientos: afloramientos.map((a) => ({ id: a.id, clase: a.clase, geometria: a.geometria })),
    }, 180000),
  materiaVer: (id: string) => pedir<DefMateria>(`/materias_primas/${encodeURIComponent(id)}`),
  /** sin volver a subir las materias propias (lo usa materiasPropias.ts, que es quien las sube) */
  materiaVerDirecto: (id: string) => pedir<DefMateria>(`/materias_primas/${encodeURIComponent(id)}`, undefined, 60000, true),
  materiaGuardar: (d: DefMateria) => pedir<DefMateria>("/materias_primas", d),
  materiaBorrar: (id: string) => fetch(`${API_URL}/materias_primas/${encodeURIComponent(id)}`, { method: "DELETE" })
    .then(async (r) => { if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `Error ${r.status}`); }),
  materiaProbar: (definicion: DefMateria, litologia: string, unidad = "", roca_dominante = "") =>
    pedir<{ clase: Clase | null; motivo: string }>("/materias_primas/probar", { definicion, litologia, unidad, roca_dominante }),
  formaciones: (material = "arena_silicea") =>
    pedir<Formacion[]>(`/formaciones?material=${encodeURIComponent(material)}`, undefined, 60000),
  hojasFormacion: (id: string, material = "arena_silicea") =>
    pedir<HojaFormacion[]>(`/formaciones/${encodeURIComponent(id)}/hojas?material=${encodeURIComponent(material)}`),
  filtroTexto: (texto: string) =>
    pedir<Formacion>(`/geologia/filtro?texto=${encodeURIComponent(texto)}`, undefined, 30000),
  hojasTexto: (texto: string) =>
    pedir<HojaFormacion[]>(`/geologia/hojas?texto=${encodeURIComponent(texto)}`),
  concesionesBuscar: (q: string) =>
    pedir<{ resultados: ConcesionBreve[] }>(`/concesiones/buscar?q=${encodeURIComponent(q)}`, undefined, 40000),
  /** titulares cuyo nombre contiene el texto, con cuántos derechos tiene cada uno (28/12/2026) */
  titularesBuscar: (q: string) =>
    pedir<{ titulares: TitularBreve[]; total: number; parcial: boolean }>(`/concesiones/titulares?q=${encodeURIComponent(q)}`, undefined, 40000),
  /** todos los derechos mineros de un titular (razón social completa), con su borde */
  concesionesTitular: (nombre: string) =>
    pedir<ConcesionesTitular>(`/concesiones/titular?nombre=${encodeURIComponent(nombre)}`, undefined, 120000),
  /** de dónde sale la información: documentos de INGEMMET y de la biblioteca, su área y su uso (28/12/2026) */
  fuentes: () => pedir<Fuentes>("/fuentes", undefined, 120000),
  estructuras: (sur: number, oeste: number, norte: number, este: number) =>
    pedir<{ puntos: PuntoEstructural[]; total: number; incompleto: boolean; fuente: string }>(
      `/estructuras?sur=${sur.toFixed(4)}&oeste=${oeste.toFixed(4)}&norte=${norte.toFixed(4)}&este=${este.toFixed(4)}`, undefined, 60000),
  visor3d: (geometria: unknown) => pedir<DatosVisor3D>("/visor3d", { geometria }, 180000),
  /** PERFIL GEOLÓGICO A–A' (28/12/2026): sección con buzamiento aparente (backend/perfil.py, método de PerfilGeo);
   *  la primera vez en un mosaico nuevo del relieve (1°×1°) el servidor lo descarga: puede pasar del minuto */
  perfil: (q: PeticionPerfil) => pedir<ResultadoPerfil>("/perfil", q, 240000),
  /** línea A–A' sugerida para la concesión: perpendicular al rumbo medio de las capas cercanas */
  perfilSugerir: (geometria: unknown) => pedir<SugerenciaPerfil>("/perfil/sugerir", { geometria }, 90000),
  viaCercana: (lat: number, lon: number, km = 5) =>
    pedir<{ lat: number; lon: number; km_busqueda: number; vias: ViaCercana[]; nota: string }>(`/via_cercana?lat=${lat.toFixed(6)}&lon=${lon.toFixed(6)}&km=${km}`, undefined, 60000),
  distancia: (lat1: number, lon1: number, lat2: number, lon2: number) =>
    pedir<DistanciaCarretera>(`/distancia?lat1=${lat1.toFixed(6)}&lon1=${lon1.toFixed(6)}&lat2=${lat2.toFixed(6)}&lon2=${lon2.toFixed(6)}`, undefined, 60000),
  concesionesCerca: (lat: number, lon: number, km = 2) =>
    pedir<{ celda: string | null; km: number; total: number; concesiones: ConcesionCerca[] }>(`/concesiones/cerca?lat=${lat}&lon=${lon}&km=${km}`, undefined, 60000),
  concesionManual: (d: { nombre: string; codigo: string; zona: number; datum: string; vertices: number[][]; estado?: string; origen?: string }) =>
    pedir<ConcesionElegida>("/concesiones/manual", d, 60000),
  /** consulta pública de SIDEMCAT (20/12/2026): derechos por nombre o código, también extinguidos */
  sidemcatBuscar: (q: string) =>
    pedir<{ resultados: { codigo: string; nombre: string; situacion: string; estado: string; tipo: string }[] }>(`/sidemcat/buscar?q=${encodeURIComponent(q)}`, undefined, 60000),
  /** reporte PDF de SIDEMCAT de un derecho → vértices. El servidor lo guarda 3 días por código (`cache`, `consultado` en
   *  ISO UTC); `nuevo` lo vuelve a pedir a SIDEMCAT (25/12/2026) */
  sidemcatReporte: (codigo: string, nuevo = false) =>
    pedir<{ nombre: string; codigo: string; zona: number; datum: string; vertices: number[][]; estado: string; avisos: string[];
      cache?: boolean; consultado?: string; segundos?: number }>(
      `/sidemcat/reporte/${encodeURIComponent(codigo)}${nuevo ? "?nuevo=1" : ""}`, undefined, 120000),
  /** lee el reporte PDF de SIDEMCAT que el usuario descargó (20/12/2026): solo llena el formulario */
  leerPdfSidemcat: (pdfBase64: string) =>
    pedir<{ nombre: string; codigo: string; zona: number; datum: string; vertices: number[][]; estado: string; avisos: string[] }>(
      "/concesiones/leer_pdf", { pdf: pdfBase64 }, 90000),
  concesionGeologiaPoligono: (c: ConcesionElegida, material: string) =>
    pedir<GeologiaConcesion>("/concesiones/geologia", { concesion: { codigo: c.codigo, nombre: c.nombre, estado: c.estado, ha_total: c.ha_total, geometria: c.geometria, fuente: c.fuente }, material }, 120000),
  concesionGeologia: (codigo: string, material: string) =>
    pedir<GeologiaConcesion>(`/concesiones/${encodeURIComponent(codigo)}/geologia?material=${encodeURIComponent(material)}`, undefined, 120000),
  concesion: (codigo: string) => pedir<ConcesionElegida>(`/concesiones/${encodeURIComponent(codigo)}`, undefined, 60000),
  lugares: (q: string, cerca?: [number, number]) =>
    pedir<{ resultados: LugarBuscado[] }>(`/lugares?q=${encodeURIComponent(q)}${cerca ? `&lat=${cerca[0]}&lon=${cerca[1]}` : ""}`, undefined, 40000),
  /** ZIP con la Carta Nacional del IGN recortada a la cuadrícula (JPG + .jgw + .prj, UTM WGS84) para QGIS/ArcGIS. */
  async cartaNacional(c: { codigo: string; sur: number; oeste: number; norte: number; este: number }): Promise<Blob> {
    const r = await pedirCrudo(`${API_URL}/carta_nacional?sur=${c.sur}&oeste=${c.oeste}&norte=${c.norte}&este=${c.este}&nombre=${encodeURIComponent(`Carta_Nacional_${c.codigo}`)}`, {}, 120000);
    if (!r.ok) {
      const det = (await r.json().catch(() => ({}))) as { detail?: unknown };
      throw new Error(textoDetalle(det.detail, r.status));
    }
    return r.blob();
  },
  hojas100: () => pedir<{ codigo: string; nombre: string }[]>("/hojas100", undefined, 60000),
  restricciones: (poligono: number[][]) => pedir<Restriccion[]>("/restricciones", { poligono }, 90000),
  barridoIniciar: (celdas: { codigo: string; sur: number; oeste: number; norte: number; este: number }[], material = "arena_silicea") =>
    pedir<{ id: string; total: number }>("/barrido", { celdas, material }, 30000),
  barridoEstado: (id: string, desde: number) => pedir<EstadoBarrido>(`/barrido/${id}?desde=${desde}`, undefined, 30000),
  barridoCancelar: (id: string) => fetch(`${API_URL}/barrido/${id}`, { method: "DELETE" }).catch(() => undefined),
  curvas: (b: { sur: number; oeste: number; norte: number; este: number }, intervalo = 0) =>
    pedir<Curvas>(`/curvas?sur=${b.sur}&oeste=${b.oeste}&norte=${b.norte}&este=${b.este}&intervalo=${intervalo}`, undefined, 300000),
  cubicacion: (q: PeticionCubicacion) => pedir<Cubicacion>("/cubicacion", q, 300000),
  localArea: (q: { material: string; celda: Record<string, unknown>; unidades: string[] }) =>
    pedir<AreaLocal>("/ranking/local/area", q, 60000),
  tonelaje: (a: Afloramiento, opciones: { libre?: unknown; densidad?: number; potencia_manto?: number; potencia_max?: number } = {}) =>
    pedir<Tonelaje>("/tonelaje", {
      geometria: a.geometria, libre: opciones.libre ?? null, densidad: opciones.densidad ?? null,
      potencia_manto: opciones.potencia_manto ?? null, potencia_max: opciones.potencia_max ?? null,
      zona: { unidad: a.unidad, litologia: a.litologia, descripcion: a.descripcion, roca_dominante: a.roca_dominante },
    }, 300000),
  ruta: (fabrica: [number, number], lat: number, lon: number) =>
    pedir<Ruta>(`/ruta?lat1=${fabrica[0]}&lon1=${fabrica[1]}&lat2=${lat}&lon2=${lon}`, undefined, 60000),
  libres: (poligono: number[][], zonas: { id: string; geometria: unknown; clase?: string; unidad?: string; litologia?: string }[] = []) =>
    pedir<{
      restricciones: Restriccion[]; libres: Libres;
      zonas: Record<string, { libre_pct: number | null; util_pct: number | null; negociable_pct?: number | null; concesiones: ConcesionEnZona[]; restriccion: RestriccionZona | null }>;
    }>("/libres", { poligono, zonas }, 120000),
  /** Condición social del área (26/12/2026): comunidades, pueblos indígenas, reservas PIACI y conflictos registrados. */
  social: (poligono: number[][], zonas: { id: string; geometria: unknown; clase?: string; unidad?: string }[] = []) =>
    pedir<Social>("/social", { poligono, zonas }, 120000),
  /** URL de la lámina de áreas libres de una vista del mapa (PNG transparente). */
  urlLibres: (b: { oeste: number; sur: number; este: number; norte: number }, ancho: number, alto: number, modo: "mapa" | "prioridad" = "mapa") =>
    `${API_URL}/libres/imagen?oeste=${b.oeste.toFixed(4)}&sur=${b.sur.toFixed(4)}&este=${b.este.toFixed(4)}&norte=${b.norte.toFixed(4)}&ancho=${ancho}&alto=${alto}${modo === "prioridad" ? "&modo=prioridad" : ""}`,
  /** Rocas de interés de la 1:100 000 solo donde la 1:50 000 no tiene geología (complemento de la capa del mapa). */
  urlComplemento100: (b: { oeste: number; sur: number; este: number; norte: number }, ancho: number, alto: number, material?: string, v?: string) =>
    `${API_URL}/geologia/complemento100?oeste=${b.oeste.toFixed(4)}&sur=${b.sur.toFixed(4)}&este=${b.este.toFixed(4)}&norte=${b.norte.toFixed(4)}&ancho=${ancho}&alto=${alto}${material ? `&material=${encodeURIComponent(material)}` : ""}${v ? `&v=${v}` : ""}`,
  bibliografia: (b: { sur: number; oeste: number; norte: number; este: number }) =>
    pedir<Bibliografia>(`/bibliografia?sur=${b.sur}&oeste=${b.oeste}&norte=${b.norte}&este=${b.este}`, undefined, 90000),
  /** Lámina PNG del mapa geológico de la cuadrícula (con leyenda). */
  /** Lámina cartográfica profesional (PNG A3): ver backend/laminas.py. */
  async lamina(p: Record<string, unknown>, cancelar?: AbortSignal): Promise<Blob> {
    try {
      const r = await pedirCrudo(`${API_URL}/lamina`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p),
      }, 240000, cancelar);
      if (!r.ok) {
        const det = (await r.json().catch(() => ({}))) as { detail?: unknown };
        throw new Error(textoDetalle(det.detail, r.status));
      }
      return await r.blob();
    } catch (e) {
      if ((e as Error).name === "AbortError") throw new Error("La lámina tardó demasiado. Intenta de nuevo.");
      if (e instanceof TypeError) throw new Error("Sin conexión con el servidor. Revisa tu internet.");
      throw e;
    }
  },
  /** INFORME en el servidor: todas las páginas en paralelo; se consulta el avance y se baja el archivo
   *  (PDF con texto seleccionable o Word .docx editable, según `formato`). */
  informeIniciar: (cuerpo: { titulo: string; nombre: string; paginas: Record<string, unknown>[]; formato?: "pdf" | "docx" }) =>
    pedir<{ id: string; total: number }>("/informe", cuerpo, 180000),
  informeEstado: (id: string) =>
    pedir<{ estado: "trabajando" | "listo" | "error" | "cancelado"; total: number; hechas: number; errores: string[]; mb: number | null }>(`/informe/${id}`, undefined, 30000),
  informeCancelar: (id: string) => fetch(`${API_URL}/informe/${id}`, { method: "DELETE" }).catch(() => undefined),
  /** El informe terminado (PDF o Word: el servidor manda el tipo que se pidió; la ruta /pdf sirve para los dos). */
  async informePdf(id: string): Promise<Blob> {
    const r = await pedirCrudo(`${API_URL}/informe/${id}/pdf`, {}, 180000);
    if (!r.ok) throw new Error(`Error ${r.status} al bajar el informe`);
    return r.blob();
  },
  /** Capas SIG de la cuadrícula (KMZ o shapefile en ZIP): ver backend/exportar_sig.py. */
  async exportar(cuerpo: Record<string, unknown>): Promise<Blob> {
    const r = await pedirCrudo(`${API_URL}/exportar`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo) }, 300000);
    if (!r.ok) {
      const det = (await r.json().catch(() => ({}))) as { detail?: unknown };
      throw new Error(textoDetalle(det.detail, r.status));
    }
    return r.blob();
  },
  /** Une láminas PNG (data URL) en un PDF de varias páginas. */
  async pdf(paginas: string[], titulo: string): Promise<Blob> {
    const r = await pedirCrudo(`${API_URL}/pdf`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ paginas, titulo }) }, 300000);
    if (!r.ok) {
      const det = (await r.json().catch(() => ({}))) as { detail?: unknown };
      throw new Error(textoDetalle(det.detail, r.status));
    }
    return r.blob();
  },
  async mapaGeologico(b: { sur: number; oeste: number; norte: number; este: number }, escala: "50K" | "100K", titulo: string): Promise<Blob> {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 180000);
    try {
      const r = await pedirCrudo(`${API_URL}/mapa_geologico?sur=${b.sur}&oeste=${b.oeste}&norte=${b.norte}&este=${b.este}`
        + `&escala=${escala}&titulo=${encodeURIComponent(titulo)}`, { signal: ctrl.signal });
      if (!r.ok) {
        const det = (await r.json().catch(() => ({}))) as { detail?: unknown };
        throw new Error(textoDetalle(det.detail, r.status));
      }
      return await r.blob();
    } catch (e) {
      if ((e as Error).name === "AbortError") throw new Error("GEOCATMIN tardó demasiado en entregar el mapa. Intenta de nuevo.");
      throw e;
    } finally {
      clearTimeout(t);
    }
  },
};

export const MATERIALES_RESPALDO: Material[] = [
  { id: "arena_silicea", nombre: "Arena silícea", activo: true, sinonimos: ["silice", "sílice", "cuarzo", "cuarcita", "arenisca cuarzosa", "vidrio"] },
];

/** Rumbo y buzamiento de la carta 1:50 000 (GET /estructuras). rumbo = AZIMUT por la regla de la mano derecha. */
export interface PuntoEstructural {
  lat: number; lon: number; rumbo: number; buz: number | null; dir: string;
  tipo: "estrato" | "horizontal" | "vertical" | "invertido" | "foto" | "foliacion" | "diaclasa" | "falla" | "otro";
  nombre: string; unidad: string;
}

/** GET /distancia: km por carretera y minutos aproximados en auto (Valhalla / OSRM). */
export interface DistanciaCarretera { km: number; min: number; km_recta: number; km_falta: number; motor: string }

/** POST /visor3d: relieve (DEM 30 m, filas × cols, norte → sur) y texturas en la misma grilla lat/lon. */
export interface DatosVisor3D {
  bbox: [number, number, number, number];
  filas: number; cols: number; z: number[]; zmin: number; zmax: number;
  ancho_m: number; alto_m: number; intervalo: number; escala_geologia: string; rumbos: number;
  texturas: { satelite?: string; geologia?: string; estructuras?: string; curvas?: string };
  avisos: string[]; fuente: string;
}

/** POST /perfil (28/12/2026): pedido de la sección A–A'. `linea` = [[lon, lat] de A, [lon, lat] de A']. */
export interface PeticionPerfil {
  linea: number[][];
  /** exageración vertical (1 = sin exagerar) */
  ev: number;
  /** profundidad bajo la cota más baja (m); null = automática */
  profundidad: number | null;
  /** ancho a cada lado de la línea dentro del cual se proyectan las medidas de rumbo y buzamiento (m) */
  corredor: number;
  letra: string;
  concesion?: { codigo: string; nombre: string; geometria: unknown } | null;
  punto_ruta?: { lat: number; lon: number; nombre: string } | null;
}
export interface UnidadPerfil {
  id: number; codigo: string; nombre: string; corto: string; tipo: string; tipo_txt: string; trama: string;
  color: string; edad: string; espesor: number | null; escala: string; lito: string;
}
/** medida de rumbo y buzamiento usada en el corte: «directa» (proyectada desde el corredor) o de la «misma» unidad */
export interface MedidaPerfil {
  n: number; tipo: string; unidad: string; rumbo: number; buz: number; dir: string; aparente: number;
  posicion_m: number; distancia_m: number; proyeccion: string; origen: "directa" | "misma"; invertido: boolean; lat: number; lon: number;
}
export interface FallaPerfil {
  n: number; etiqueta: string; tipo: string; certeza: string; posicion_m: number; buz: number; dir: string;
  aparente: number; criterio: string; sistema: string;
}
export interface ItemLeyendaPerfil {
  forma: string; texto: string; sub?: string; trama?: string; rgb?: string; certeza?: string;
  /** muestra de la trama de la unidad (PNG data URL, 54 × 24) */
  muestra?: string;
}
export interface DatosPerfil {
  letra: string; linea: number[][]; longitud_m: number; azimut: number; azimut_txt: string; cardinal_a: string; cardinal_b: string;
  cota_min: number; cota_max: number; cota_base: number; ev: number; escala_h: number; escala_v: number; corredor_m: number;
  zona: number; carta: string; unidades: UnidadPerfil[]; tramos: { desde: number; hasta: number; unidad: number }[];
  medidas: MedidaPerfil[]; fallas: FallaPerfil[]; pliegues: { tipo: string; nombre: string; posicion_m: number }[];
  n_medidas: { directas: number; misma_unidad: number; ejes: number }; fuentes: string[]; avisos: string[];
  /** GEOCATMIN no respondió en algo (carta, medidas, fallas o pliegues): conviene volver a intentar */
  fallo?: boolean;
  concesion: { nombre: string; tramos: number[][] } | null; punto_ruta: { posicion_m: number; distancia_m: number } | null;
  leyenda: ItemLeyendaPerfil[];
}
/** imagen del corte (data URL PNG) y sus datos */
export interface ResultadoPerfil { imagen: string; datos: DatosPerfil }
export interface SugerenciaPerfil { linea: number[][]; azimut: number; rumbo_medio: number | null; n_medidas: number; motivo: string; longitud_m: number }

/** GET /via_cercana: tramo más cercano de cada red (MTC por clase y OpenStreetMap), con la distancia en línea recta. */
export interface ViaCercana { fuente: string; tipo: string; nombre: string; superficie: string; estado: string; m: number; lat: number; lon: number }

/** huella corta (FNV-1a, base 36) de las coordenadas de un polígono, redondeadas a ~1 m */
function huellaGeom(coords: unknown): string {
  const s = JSON.stringify(coords, (_k, v) => (typeof v === "number" ? Math.round(v * 1e5) : v));
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h.toString(36).slice(0, 5).toUpperCase();
}

/** código con que se guarda el análisis de una concesión: las del catastro «C-<código>»; las ingresadas por UTM y
 *  «mi petitorio» llevan además la huella de su forma (si cambian las cuadrículas, es otro análisis). Lo usan App
 *  (al analizar) y el visor 3D (al buscar NDVI, BSI, ferruginosas y arcillas): deben coincidir. */
export function codigoAnalisisConcesion(k: { codigo: string; manual?: boolean; geometria: { coordinates: unknown } }): string {
  return k.manual ? `C-${k.codigo}-${huellaGeom(k.geometria.coordinates)}` : `C-${k.codigo}`;
}
