import { useEffect, useMemo, useRef, useState, type ReactNode, lazy, Suspense } from "react";
import Mapa, {
  CAPAS, CAPAS_SATELITE, COLOR_CLASE, GEO_OPACIDAD, urlSatelite, type IdCapa, type MapaHandle, type MarcaCelda, type FuenteEnMapa,
} from "./Mapa";
import { COLOR_MATERIA, MATERIA as MATERIA_FOTO, ORDEN_MAT } from "./fotosMapa";
import { GRUPOS_ZONA } from "./zonasEstudio";
import {
  api, MATERIALES_RESPALDO,
  type Afloramiento, type Bibliografia, type Concesion, type Curvas, type FilaBarrido, type Formacion, type Ruta, type TipoTramo, type Tonelaje, type HojaFormacion, type Material,
  type ResultadoBusqueda, type ResultadoSentinel, type StatSentinel, API_URL, cambiarServidor,
  type ConcesionBreve, type ConcesionCerca, type DistanciaCarretera, type ViaCercana, type ConcesionElegida, type GeologiaConcesion, type LugarBuscado, type DatosPerfil, type ConcesionesTitular, type TitularBreve, type LugarLocal, lecturasZonas, codigoAnalisisConcesion, alFaltarMateria } from "./api";
import { reponerPropias } from "./materiasPropias";

// materias primas propias: si el servidor de internet las perdió (se reinició), se vuelven a subir y la consulta se repite
alFaltarMateria(() => reponerPropias());
import { AYUDA_CAPAS, GUIA_PASOS } from "./ayudaCapas";
import EditorMaterias from "./EditorMaterias";
import Laminas from "./Laminas";
import { aptitudVidrio, NIVEL_TEXTO, type AptitudVidrio } from "./vidrio";
import { fechaGeologiaLocal, revisarConexion } from "./geologiaLocal";
import { usarRespaldo as usarRespaldoGeocatmin } from "./geocatmin";
import CajaInfoPunto, { infoDeLaApp, type EstadoInfo } from "./InfoPunto";
import PanelPuntosGuardados, { leerGps, usePuntosGuardados, type PuntoGuardado } from "./PuntosGuardados";
import Recorridos, { type EstadoRec } from "./PanelRecorrido";
import ExportarSIG from "./ExportarSIG";
import CortesS2, { type CapaCorte, type FocoCorte } from "./CortesS2";
import { aplicarCortes, usarMateriaCortes, capasConCorte, conNdviBsi, siliceLimpiaPorUnidad, type ResultadoUnidad, cortesDe, cortesGuardados, guardarCortes, mismosCortes, recalculable, sinCapasViejas } from "./cortes";
import PanelPetitorio, { usePetitorio, type Expediente } from "./Petitorio";
import { cuadriculas100, etiquetaPet, petitorioPropio, type ResultadoC100 } from "./cuadriculas100";
import Ranking, { type CeldaCalor } from "./Ranking";
import RankingMateria, { MATERIAS_CON_RANKING, MateriaCelda } from "./RankingMateria";
import { LocalCelda, MATERIAS_LOCAL } from "./RankingLocal";
import { VisorGlobal } from "./FotosDoc";
import { ContactoCelda, MATERIAS_CONTACTO } from "./ContactoIgneo";
import { ObservacionesCelda } from "./ObservacionCampo";
import { observaciones as obsDePuntos } from "./campo";
import EmitCelda, { type CapaEmit, type MineralesEmit } from "./EmitCelda";
import Biblioteca from "./Biblioteca";
import Fuentes from "./Fuentes";
import Supermaduras, { SupermadurasCelda } from "./Supermaduras";
import BoletinesCelda, { type PuntoBoletin } from "./BoletinesCelda";
import SocialCelda from "./SocialCelda";
import CostoPlanta from "./CostoPlanta";
import PanelConcesion, { CLAVE_CONCESION, colorUnidad, concesionGuardada, csvGeologia, csvTitular, tocaCelda } from "./Concesiones";
import PanelVigilancia, { useVigilancia } from "./Vigilancia";
import Respaldo, { respaldoPendiente } from "./Respaldo";
import CubicacionConcesion from "./Cubicacion";
import PerfilGeologico, { AJUSTES_PERFIL, guardarPerfil, lineaEnArea, perfilGuardado, type AjustesPerfil } from "./PerfilGeologico";
import {
  Bell, BookOpen, BookText, ClipboardCheck, Eye, Factory, Gem, SlidersHorizontal, Trophy, FileImage, FlaskConical, Layers, Library, LocateFixed, Map as IconoMapa, Mountain, Radar, Route, Satellite,
  CalendarDays, Check, Cloud, FileText, Globe2, Leaf, MapPin, MapPinPlus, PanelLeftOpen, Ruler, Navigation, Pickaxe, RefreshCw, Save, Scan, Search, ShieldAlert, ShieldX, Star, Trash2, Truck, X, ChevronLeft, ChevronRight, MoreHorizontal, WifiOff, Grid3x3, Crosshair, MapPinned, Flame, FolderOpen, Folder, Paperclip, Hourglass, Image as IconoImagen, BookMarked, HardDrive, TriangleAlert, CircleCheck, Camera, BookmarkPlus, Info, DatabaseBackup, KeyRound, Spline, Building2, Download, Pencil, LibraryBig, Footprints } from "lucide-react";
import { componerPrioridadSilice, mascaraZonas, type PrioridadLibre } from "./prioridadLibre";
import {
  borrarAdjunto, borrarAnalisis, borrarTodosLosAnalisis, codigosConAnalisis, elegirRaiz, escritorApp, escritorLaptop,
  espacioUsadoMB, guardarAdjunto, guardarAnalisis, leerAdjunto, leerAnalisis, miniatura, nombreSeguro,
  olvidarRaiz, permiso, plataforma, raizGuardada, usarMateria, type Escritor,
} from "./almacen";

/** Clases nuevas (21/11/2026: A = depósitos de arena · B = rocas): los análisis guardados con la
 *  división anterior ya no sirven. Se borran UNA vez por dispositivo, antes de que la app lea nada:
 *  análisis guardados (IndexedDB), lista de cuadrículas analizadas y resultados del barrido.
 *  Las carpetas ★ (notas, fotos, adjuntos) NO se tocan. */
const VERSION_CLASES = "2026-11-23";   // 23/11: clasificación por descripción completa + solo 50K donde hay hoja
const migracionClases: Promise<void> = (() => {
  try {
    if (localStorage.getItem("prospector-rmi:version-clases") === VERSION_CLASES) return Promise.resolve();
    localStorage.removeItem("prospector-rmi:cuadriculas");
    localStorage.removeItem("prospector-rmi:barrido");
  } catch {
    return Promise.resolve();
  }
  return borrarTodosLosAnalisis().then(() => {
    try { localStorage.setItem("prospector-rmi:version-clases", VERSION_CLASES); } catch { /* sin almacenamiento */ }
  });
})();
import {
  FABRICA_INICIAL, celda25, celdaComoPoligono, celdaEn, celdasEnVista, distanciaKm, formatoKm, gms, hoja50, parsearUbicacion, utm, parsearCoordenadas, puntoYPoligono, type PuntoEscrito, cuadricula100En, claveC100, type Cuadricula100, validarPetitorio, verticesPetitorio,
  tieneTierra, vecina, type Celda, type Rumbo, type Ubicacion,
} from "./geo";
import { copiarTexto, guardarArchivo, informePendiente, recordarInforme, tomarInforme } from "./guardar";

// visor 3D de la concesión (three.js): se carga solo al abrirlo
const Visor3D = lazy(() => import("./Visor3D"));

type Fase = "inicio" | "area" | "buscando" | "resultado";
type Pestana = "afloramientos" | "sentinel" | "biblio";
type PestanaCatalogo = "carpetas" | "formaciones" | "mias";

/** Días tras los cuales un análisis guardado vuelve a consultar concesiones y áreas protegidas. */
const DIAS_LIBRES = 7;

/** Máximo de cuadrículas por barrido (= backend/barrido.MAX_CELDAS). */
const MAX_BARRIDO = 64;

/** Toneladas legibles: «725 Mt», «38 kt», «900 t». */
const fmtT = (t: number) => (t >= 1e9 ? `${(t / 1e9).toLocaleString("es-PE", { maximumFractionDigits: 1 })} Gt`
  : t >= 1e6 ? `${(t / 1e6).toLocaleString("es-PE", { maximumFractionDigits: 1 })} Mt`
    : t >= 1e3 ? `${Math.round(t / 1e3).toLocaleString("es-PE")} kt` : `${Math.round(t)} t`);
const fmtM3 = (v: number) => (v >= 1e6 ? `${(v / 1e6).toLocaleString("es-PE", { maximumFractionDigits: 1 })} Mm³`
  : `${Math.round(v).toLocaleString("es-PE")} m³`);

/** Colores de los tramos de una ruta (los mismos en el mapa, Mapa.tsx COLOR_TRAMO_MAPA). */
const COLOR_TRAMO: Record<TipoTramo, string> = { pista: "#3b82f6", trocha: "#b45309", a_pie: "#ec4899" };
const CORTO_TRAMO: Record<TipoTramo, string> = { pista: "pista", trocha: "trocha", a_pie: "a pie" };

// AL ABRIR LA APP SOLO FÁBRICA Y CUADRÍCULA (25/12/2026, pedido del usuario: menos pedidos a GEOCATMIN y al servidor
// = la app abre y se mueve más rápido). Al analizar se encienden solas las zonas, la geología de interés y la
// Prioridad libre (mostrarResultado / verVistaPorDefecto); lo demás, desde el panel de capas.
const CAPAS_INICIALES: Record<IdCapa, boolean> = {
  resultados: false, geo50: false, geo100: false, geo50_si: false, geo100_si: false, estructuras: false, fotos_doc: false, zonas_est: false, aureolas: false, catastro: false,
  areas_libres: false, catastro_nm: false, restringidas: false, comunidades: false, s2_arcillas: false,
  s2_prioridad_libre: false, s2_prioridad_ndvi: false, s2_natural: false, s2_swir: false, s2_ndvi: false, s2_bsi: false, s2_ferruginosas: false,
  fabrica: true, cuadricula: true,
};

const TIPOS_FORMACION: { tipo: Formacion["tipo"][]; titulo: string }[] = [
  { tipo: ["Formación", "Grupo"], titulo: "Formaciones geológicas silíceas" },
  { tipo: ["Roca"], titulo: "Tipos de roca (en cualquier formación)" },
  { tipo: ["Depósito"], titulo: "Depósitos de arena" },
];

const CLAVE_HISTORIAL = "prospector-rmi:cuadriculas";

/** Materia prima elegida (se recuerda en el dispositivo). Cada una tiene sus propios análisis
 *  guardados, lista de analizadas y barrido: la arena silícea con las claves de siempre, las demás
 *  con «:<id>» (localStorage) o «<id>|» (IndexedDB, almacen.ts). */
const CLAVE_MATERIA = "prospector-rmi:materia";
const SILICE = "arena_silicea";
function materiaGuardada(): string {
  try { return localStorage.getItem(CLAVE_MATERIA) || SILICE; } catch { return SILICE; }
}
const sufijoMateria = (id: string) => (id === SILICE ? "" : `:${id}`);
const claveHistorial = (id: string) => CLAVE_HISTORIAL + sufijoMateria(id);
const claveBarrido = (id: string) => "prospector-rmi:barrido" + sufijoMateria(id);
function leerBarrido(id: string): { celdas: Celda[]; res: Record<string, FilaBarrido> } {
  try {
    const v = JSON.parse(localStorage.getItem(claveBarrido(id)) || "{}");
    return { celdas: v.celdas ?? [], res: v.res ?? {} };
  } catch { return { celdas: [], res: {} }; }
}
usarMateria(materiaGuardada());
usarMateriaCortes(materiaGuardada());

/** Resumen de una cuadrícula ya analizada (se guarda en el navegador). */
interface ResumenCelda {
  codigo: string;
  fecha: string; // ISO
  A: number; B: number; C: number;
  muestras?: number;          // (antiguos)
  mejorSiO2?: number | null;  // (antiguos)
  mejorPureza?: number | null; // (antiguos: índice combinado, ya no se usa)
  haAB?: number;              // ha de zonas A + B
  haLibre?: number | null;    // Prioridad libre: ha verdes (libres)
  haNeg?: number | null;      // Prioridad libre: ha azules (concesión titulada / en trámite)
  sentinel: boolean;
  formaciones: string[];
}

function leerHistorial(id: string = materiaGuardada()): ResumenCelda[] {
  try {
    const v = JSON.parse(localStorage.getItem(claveHistorial(id)) || "[]");
    return Array.isArray(v) ? v.filter((x) => x && typeof x.codigo === "string") : [];
  } catch {
    return [];
  }
}

/** Vistas satelitales de la cuadrícula analizada. Colores = backend/sentinel_silice.py (`calcular`). */
// (24/11/2026, pedido del usuario) fuera: cuarzo ASTER, cocientes, hierro final, férrico y ferroso
type IdVista = "s2_prioridad_libre" | "s2_prioridad_ndvi" | "s2_arcillas" | "s2_natural" | "s2_swir" | "s2_ndvi" | "s2_bsi" | "s2_ferruginosas";
const VISTAS_S2: { id: IdVista; grupo: "resultado" | "continua" | "indice" | "bandas"; nombre: string; muestra: string; explica: string }[] = [
  { id: "s2_prioridad_libre", grupo: "resultado", nombre: "Prioridad libre", muestra: "linear-gradient(90deg, #16c55e 0 30%, #2563eb 30% 55%, #14b8a6 55% 70%, #a855f7 70% 82%, #facc15 82%)",
    explica: "Zonas A y B que pasan los TRES filtros a la vez (NDVI bajo · anomalía ferruginosa baja · arcilla baja; cortes por percentil en el histograma) − áreas protegidas. Verde = libre · azul = concesión titulada o en trámite · turquesa = libre en área restringida (con permiso) · violeta = concesión en área restringida · amarillo = chacra, poblado, vía o río · celeste = derecho extinguido. Lo prohibido (parque o santuario nacional, arqueológica, defensa) no se pinta." },
  { id: "s2_prioridad_ndvi", grupo: "resultado", nombre: "Prioridad geología + NDVI", muestra: "linear-gradient(90deg, #16c55e 0 30%, #2563eb 30% 55%, #14b8a6 55% 70%, #a855f7 70% 82%, #facc15 82%)",
    explica: "Unidades elegidas donde el NDVI es bajo (aflora, sin vegetación), SIN descontar hierro ni arcilla − áreas protegidas. Mismos colores que la Prioridad libre." },
  { id: "s2_ndvi", grupo: "continua", nombre: "NDVI (vegetación)", muestra: "linear-gradient(90deg, #784824, #d6c7a1, #86be5a, #14532d)",
    explica: "NDVI = (B8 − B4)/(B8 + B4), escala continua con el 100 % de los datos: pardo = sin vegetación (roca o suelo) → verde oscuro = vegetación densa." },
  { id: "s2_bsi", grupo: "continua", nombre: "BSI (suelo y roca desnuda)", muestra: "linear-gradient(90deg, #0f3c46, #96967d, #e2d6b4, #fffcf0)",
    explica: "BSI = ((B11 + B4) − (B8 + B2)) / ((B11 + B4) + (B8 + B2)), escala continua con el 100 % de los datos: azul petróleo = cubierto o húmedo → blanco = suelo o roca desnuda (afloramiento)." },
  { id: "s2_ferruginosas", grupo: "continua", nombre: "Anomalías ferruginosas (férrico + ferroso)", muestra: "linear-gradient(90deg, #3b2a98 0% 10%, #3f6fe0 10% 20%, #22a7f0 20% 30%, #14d0c4 30% 40%, #3ae57f 40% 50%, #a3f03a 50% 60%, #f2d93a 60% 70%, #fb9a2a 70% 80%, #e8461b 80% 90%, #8f0d0d 90% 100%)",
    explica: "Férrico (B4/B2 + B4/B3) + ferroso (B11/B8A) en 10 CLASES fijas de igual número de píxeles (deciles P0–P100), cada una de un color: índigo = lo menos ferruginoso → granate = lo más. A la Prioridad libre pasan las clases bajo tu corte (P30 = índigo, azul, celeste)." },
  { id: "s2_arcillas", grupo: "indice", nombre: "Arcillas", muestra: "linear-gradient(90deg, #3b2a98 0% 10%, #3f6fe0 10% 20%, #22a7f0 20% 30%, #14d0c4 30% 40%, #3ae57f 40% 50%, #a3f03a 50% 60%, #f2d93a 60% 70%, #fb9a2a 70% 80%, #e8461b 80% 90%, #8f0d0d 90% 100%)",
    explica: "B11/B12 (arcillas, micas, sulfatos) en 10 CLASES fijas de igual número de píxeles (deciles P0–P100): índigo = lo menos arcilloso → granate = lo más. A la Prioridad libre pasan las clases bajo tu corte (P30 = índigo, azul, celeste)." },
  { id: "s2_natural", grupo: "bandas", nombre: "Foto real (4-3-2)", muestra: "linear-gradient(90deg, #a8a29e, #78716c, #57534e)",
    explica: "Color natural: la toma más despejada de los últimos 18 meses." },
  { id: "s2_swir", grupo: "bandas", nombre: "Foto geológica (12-11-2)", muestra: "linear-gradient(90deg, #f9a8d4, #fde68a, #93c5fd)",
    explica: "SWIR: cada roca toma un tono distinto; areniscas y cuarcitas claras brillan." },
];

// ---------------------------------------------------------------- carpetas
const CLAVE_CARPETAS = "prospector-rmi:carpetas";

/** Lo que se recopila de una cuadrícula al guardarla (sin geometrías, para que pese poco). */
interface DatosCelda {
  fecha: string;
  escala: string | null;
  zonas: { clase: string; unidad: string; litologia: string; roca_dominante: string; area_ha: number;
           lat: number; lon: number; oxidos: number | null; arcillas: number | null;
           limpia?: number | null; cuarzo_aster?: number | null /* (antiguos) */ }[];
  muestras?: unknown[];   // (ya no se usa: análisis antiguos)
  sentinel: { periodo: string; pct_area_valida: number } | null;
  restricciones?: { nivel: "prohibido" | "restringido"; tipo: string; nombre: string; categoria: string; pct: number }[];
  libres?: { pct: number; ha: number; concesiones_pct: number; protegido_pct: number; consultado: string;
             util_pct?: number | null; util_ha?: number | null; no_apto?: { texto: string; ha: number }[];
             concesiones: { codigo: string; nombre: string; titular: string; estado: string; sustancia: string; ha: number }[] };
}

/** Foto, PDF u otro archivo adjunto. El archivo va en IndexedDB (clave `id`) y,
 *  si hay carpeta en el dispositivo, también como archivo real en …/adjuntos/. */
interface Adjunto {
  id: string;
  nombre: string;   // nombre del archivo en el dispositivo (único dentro de su carpeta)
  tipo: string;     // MIME
  tamano: number;   // bytes
  fecha: string;    // ISO
  miniatura?: string; // data URL JPEG pequeña (solo imágenes)
  copiadoEn?: string; // «donde» del Escritor al que ya se copió
}

interface CeldaGuardada {
  codigo: string;
  agregada: string; // ISO
  nota: string;
  datos: DatosCelda | null; // null = aún sin analizar
  adjuntos?: Adjunto[];
  biblio?: Bibliografia; // boletines y memorias de la zona (se recopila al guardar)
}

/** Concesión guardada en una carpeta (28/12/2026, pedido del usuario: «que las concesiones se puedan guardar en carpeta,
 *  así como las cuadrículas»): su ficha y su polígono (se abre sin volver a consultar el catastro; sirve también para las
 *  ingresadas por coordenadas y para «mi petitorio») y lo recopilado de su análisis (código «C-…», como sus láminas). */
interface ConcesionGuardada {
  clave: string;          // código del análisis de la concesión: C-<código> (C-<código>-<huella> si es ingresada)
  agregada: string;       // ISO
  nota: string;
  conc: ConcesionElegida;
  datos: DatosCelda | null; // null = aún sin analizar
  adjuntos?: Adjunto[];
}

interface Carpeta {
  id: string;
  nombre: string;
  creada: string;
  celdas: CeldaGuardada[];
  concesiones?: ConcesionGuardada[]; // derechos mineros guardados (28/12/2026)
  adjuntos?: Adjunto[]; // documentos generales de la carpeta
}

const MAX_ADJUNTO = 30 * 1024 * 1024; // 30 MB

/** Nº de tomas candidatas (Copernicus da un número; el respaldo AWS, la lista). */
const nCandidatas = (c: unknown) => (Array.isArray(c) ? c.length : c ?? "—");

/** Superficie de una cuadrícula en hectáreas (rectángulo en grados). */
function haCelda(c: Celda): number {
  const lat = ((c.norte + c.sur) / 2) * Math.PI / 180;
  return (c.norte - c.sur) * 111.32 * (c.este - c.oeste) * 111.32 * Math.cos(lat) * 100;
}

function pesoLegible(b: number): string {
  return b < 1024 * 1024 ? `${Math.max(1, Math.round(b / 1024))} KB` : `${(b / 1024 / 1024).toFixed(1)} MB`;
}

/** carpeta de una concesión guardada en el dispositivo: <carpeta>/Concesiones/<código> <nombre> */
const dirConcesion = (g: ConcesionGuardada) => ["Concesiones", `${g.conc.codigo} ${g.conc.nombre}`.slice(0, 80)];
/** Ruta del adjunto dentro de «Prospector RMI»: <carpeta>/<cuadrícula>/adjuntos, <carpeta>/Concesiones/<concesión>/adjuntos
 *  (código «C-…») o <carpeta>/adjuntos. */
const rutaAdjuntos = (k: Carpeta, codigo: string | null) => {
  const g = codigo?.startsWith("C-") ? k.concesiones?.find((x) => x.clave === codigo) : undefined;
  return g ? [k.nombre, ...dirConcesion(g), "adjuntos"] : codigo ? [k.nombre, codigo, "adjuntos"] : [k.nombre, "adjuntos"];
};

function leerCarpetas(): Carpeta[] {
  try {
    const v = JSON.parse(localStorage.getItem(CLAVE_CARPETAS) || "[]");
    return Array.isArray(v) ? v.filter((x) => x && typeof x.id === "string" && Array.isArray(x.celdas)) : [];
  } catch {
    return [];
  }
}

function datosDeAnalisis(r: ResultadoBusqueda, s: ResultadoSentinel | null): DatosCelda {
  const st = new Map((s?.afloramientos ?? []).map((x) => [x.id, x]));
  return {
    fecha: new Date().toISOString(),
    escala: r.escala_usada,
    zonas: r.afloramientos.map((a) => ({
      clase: a.clase, unidad: a.unidad, litologia: a.litologia || a.descripcion,
      roca_dominante: a.roca_dominante ?? "", area_ha: a.area_ha, lon: a.centro[0], lat: a.centro[1],
      // «oxidos» guarda el HIERRO total (férrico + ferroso); en análisis antiguos, solo el férrico
      oxidos: st.get(a.id)?.hierro_pct ?? st.get(a.id)?.oxidos_hierro_pct ?? null,
      arcillas: st.get(a.id)?.arcillas_pct ?? null,
      limpia: st.get(a.id)?.limpia_pct ?? null,
    })),
    sentinel: s?.disponible ? { periodo: s.periodo ?? "", pct_area_valida: s.pct_area_valida ?? 0 } : null,
    restricciones: (r.restricciones ?? []).map((x) => ({
      nivel: x.nivel, tipo: x.tipo, nombre: x.nombre, categoria: x.categoria, pct: x.pct_cuadricula,
    })),
    libres: r.libres ? {
      pct: r.libres.libre_pct, ha: r.libres.libre_ha, concesiones_pct: r.libres.concesiones_pct,
      protegido_pct: r.libres.protegido_pct, consultado: r.libres.consultado,
      util_pct: r.libres.util_pct ?? null, util_ha: r.libres.util_ha ?? null, no_apto: r.libres.no_apto ?? [],
      concesiones: r.libres.concesiones.map((k) => ({ codigo: k.codigo, nombre: k.nombre, titular: k.titular,
        estado: k.estado, sustancia: k.sustancia, ha: k.ha_en_cuadricula })),
    } : undefined,
  };
}

/** CSV (Excel en español: separador «;») con todo lo recopilado en una carpeta. */
function csvCarpeta(c: Carpeta, fabrica: [number, number]): string {
  const q = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const n = (v: number | null | undefined) => (v == null ? "" : String(v).replace(".", ","));
  const filas = [["cuadricula_o_concesion", "nota", "tipo", "clase", "nombre_o_unidad", "litologia", "roca_dominante",
    "area_ha", "limpia_S2_pct", "hierro_S2", "arcillas_S2",
    "lat", "lon", "km_fabrica"].join(";")];
  const agregar = (nombre: string, nota: string, d: DatosCelda | null) => {
    if (!d || !d.zonas.length) {
      filas.push([q(nombre), q(nota), q(d ? "sin hallazgos" : "sin analizar"), ...Array(11).fill("")].join(";"));
      return;
    }
    for (const z of d.zonas) {
      filas.push([q(nombre), q(nota), q("zona favorable"), q(z.clase), q(z.unidad), q(z.litologia), q(z.roca_dominante),
        n(z.area_ha), n(z.limpia), n(z.oxidos), n(z.arcillas),
        n(+z.lat.toFixed(6)), n(+z.lon.toFixed(6)),
        n(+distanciaKm(fabrica[0], fabrica[1], z.lat, z.lon).toFixed(1))].join(";"));
    }
  };
  for (const g of c.celdas) agregar(g.codigo, g.nota, g.datos);
  for (const g of c.concesiones ?? []) agregar(`concesión ${g.conc.codigo} ${g.conc.nombre}`, g.nota, g.datos);
  return "﻿" + filas.join("\r\n"); // BOM: Excel abre las tildes bien
}

/** Líneas del análisis (zonas, áreas protegidas, libres) para «ficha.txt» de una cuadrícula o de una concesión. */
function lineasAnalisis(d: DatosCelda, fabrica: [number, number], area: string): string[] {
  const L: string[] = [];
  L.push(`ANÁLISIS ${new Date(d.fecha).toLocaleString("es-PE")} · geología ${d.escala ?? "—"}`
    + (d.sentinel ? ` · Sentinel-2 ${d.sentinel.periodo} (${d.sentinel.pct_area_valida}% útil)` : " · sin Sentinel-2"), "");
  L.push(`ZONAS FAVORABLES (${d.zonas.length})`);
  for (const z of [...d.zonas].sort((a, b) => a.clase.localeCompare(b.clase) || b.area_ha - a.area_ha)) {
    L.push(`- [${z.clase}] ${z.unidad} · ${z.area_ha} ha · ${z.litologia}`
      + (z.roca_dominante ? ` · dominante: ${z.roca_dominante}` : ""));
    const m = [z.limpia != null && `${z.limpia} % limpia (S2)`, z.oxidos != null && `hierro ${z.oxidos}`,
      z.arcillas != null && `arcillas ${z.arcillas}`].filter(Boolean).join(" · ");
    L.push(`    ${m ? `${m} · ` : ""}${z.lat.toFixed(5)}, ${z.lon.toFixed(5)} · ${formatoKm(distanciaKm(fabrica[0], fabrica[1], z.lat, z.lon))} de la fábrica`);
  }
  L.push("", "ÁREAS PROTEGIDAS / RESTRINGIDAS PARA CONCESIONES (GEOCATMIN · referencial)");
  if (!d.restricciones?.length) L.push(`Ninguna registrada dentro de la ${area}.`);
  for (const r of d.restricciones ?? []) {
    L.push(`- [${r.nivel === "prohibido" ? "NO CONCESIONABLE" : "RESTRINGIDO"}] ${r.tipo}: ${r.nombre}`
      + `${r.categoria ? ` (${r.categoria.toLowerCase()})` : ""} · ${r.pct} % de la ${area}`);
  }
  if (d.libres) {
    L.push("", `ÁREAS LIBRES PARA CONCESIÓN (consultado el ${new Date(d.libres.consultado).toLocaleDateString("es-PE")} · referencial)`);
    L.push(`Libre: ${d.libres.pct} % (${d.libres.ha} ha) · con derecho minero: ${d.libres.concesiones_pct} % · protegida/restringida: ${d.libres.protegido_pct} %`);
    if (d.libres.util_pct != null) {
      L.push(`Libre y utilizable para cantera: ${d.libres.util_pct} % (${d.libres.util_ha} ha)`
        + (d.libres.no_apto?.length ? ` · no apto aunque libre: ${d.libres.no_apto.map((x) => `${x.texto} ${x.ha} ha`).join(", ")}` : ""));
    }
    for (const k of d.libres.concesiones) {
      L.push(`- ${k.nombre} (${k.codigo}) · ${k.titular || "—"} · ${k.estado} · ${k.sustancia || "—"} · ${k.ha} ha en la ${area}`);
    }
  }
  return L;
}

/** «ficha.txt» de una cuadrícula guardada: todo lo recopilado, legible sin la app. */
function fichaCelda(k: Carpeta, g: CeldaGuardada, fabrica: [number, number]): string {
  const c = celda25(g.codigo);
  const L: string[] = [`PROSPECTOR RMI · ${g.codigo}`, `Carpeta: ${k.nombre}`, ""];
  if (c) {
    L.push(`Cuadrícula 1:25 000 ${c.codigo} · hoja 1:50 000 ${c.codigo.split("-")[0]} · hoja 1:100 000 ${c.hoja100}`);
    L.push(`Límites: ${gms(c.norte, true)} a ${gms(c.sur, true)} · ${gms(c.oeste, false)} a ${gms(c.este, false)}`);
    L.push(`Centro a ${formatoKm(distanciaKm(fabrica[0], fabrica[1], (c.norte + c.sur) / 2, (c.oeste + c.este) / 2))} de la fábrica (línea recta)`);
  }
  L.push(`Guardada: ${new Date(g.agregada).toLocaleString("es-PE")}`, "", "NOTAS", g.nota || "(sin notas)", "");
  const d = g.datos;
  if (!d) {
    L.push("Aún sin analizar.");
    return L.join("\r\n");
  }
  L.push(...lineasAnalisis(d, fabrica, "cuadrícula"));
  if (g.biblio) {
    L.push("", "BIBLIOGRAFÍA DE LA ZONA (INGEMMET)");
    for (const b of g.biblio.boletines) L.push(`- ${b.cita}: ${b.titulo}`, `    ${b.url}`);
    if (g.biblio.hoja100k) {
      L.push(`- Mapa geológico integrado de la hoja ${g.biblio.hoja100k.codigo} ${g.biblio.hoja100k.nombre}: ${g.biblio.hoja100k.png}`,
        `    paquete completo (ZIP): ${g.biblio.hoja100k.zip}`);
    }
    for (const m of g.biblio.memorias) L.push(`- ${m.cita}`);
  }
  if (g.adjuntos?.length) {
    L.push("", `ADJUNTOS (${g.adjuntos.length}) · en la subcarpeta «adjuntos»`);
    for (const a of g.adjuntos) L.push(`- ${a.nombre} · ${pesoLegible(a.tamano)} · ${new Date(a.fecha).toLocaleString("es-PE")}`);
  }
  L.push("", "Imágenes satelitales en esta carpeta: satelite_*.png / .jpg (si se analizó con Sentinel-2 en esta sesión).",
    "Fuente: GEOCATMIN · INGEMMET (referencial) · Copernicus Sentinel-2.");
  return L.join("\r\n");
}

/** «ficha.txt» de una concesión guardada en una carpeta. */
function fichaConcGuardada(k: Carpeta, g: ConcesionGuardada, fabrica: [number, number]): string {
  const c = g.conc;
  const L: string[] = [`PROSPECTOR RMI · CONCESIÓN ${c.nombre} (${c.codigo})`, `Carpeta: ${k.nombre}`, ""];
  L.push(`Estado: ${c.estado} · ${c.sustancia || "—"} · ${c.ha_poligono} ha (polígono)${c.ha_total != null ? ` · ${c.ha_total} ha (título)` : ""}`);
  L.push(`Titular: ${c.titular || "—"}`);
  if (c.ubicacion) L.push(`Ubicación: ${c.ubicacion}`);
  if (c.fecha_petitorio) L.push(`Petitorio: ${c.fecha_petitorio}`);
  L.push(`Cuadrícula(s) 1:25 000: ${c.celdas.map((x) => `${x.codigo} (${x.pct} %)`).join(", ") || "—"}`);
  const [o, s, e, n] = c.bbox;
  L.push(`Centro a ${formatoKm(distanciaKm(fabrica[0], fabrica[1], (s + n) / 2, (o + e) / 2))} de la fábrica (línea recta)`);
  if (c.manual && c.vertices?.length) {
    L.push("", `VÉRTICES UTM ${c.datum ?? "WGS84"} · zona ${c.zona ?? "—"} S (Este · Norte)`);
    c.vertices.forEach(([ve, vn], i) => L.push(`${i + 1}\t${Math.round(ve)}\t${Math.round(vn)}`));
  }
  L.push(`Fuente: ${c.fuente} · ${c.manual ? "ingresada" : "consultada"} ${c.consultado}`);
  L.push(`Guardada: ${new Date(g.agregada).toLocaleString("es-PE")}`, "", "NOTAS", g.nota || "(sin notas)", "");
  if (g.datos) L.push(...lineasAnalisis(g.datos, fabrica, "concesión"));
  else L.push("Aún sin analizar (botón «Analizar la concesión» del panel de la concesión).");
  if (g.adjuntos?.length) {
    L.push("", `ADJUNTOS (${g.adjuntos.length}) · en la subcarpeta «adjuntos»`);
    for (const a of g.adjuntos) L.push(`- ${a.nombre} · ${pesoLegible(a.tamano)} · ${new Date(a.fecha).toLocaleString("es-PE")}`);
  }
  L.push("", "Fuente: catastro minero de INGEMMET (GEOCATMIN) · referencial.");
  return L.join("\r\n");
}

function descargar(nombre: string, contenido: string, tipo = "text/csv;charset=utf-8") {
  void guardarArchivo(new Blob([contenido], { type: tipo }), nombre);   // en el celular: Documentos/Prospector RMI
}

function etiquetaResumen(h: ResumenCelda): string {
  const p = [h.A && `A${h.A}`, h.B && `B${h.B}`, h.C && `C${h.C}`].filter(Boolean).join(" ");
  return p || "sin zonas";
}

function sinTildes(s: string) {
  return s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** Enlace de Google Maps «cómo llegar» SIN origen: Maps usa la ubicación de quien lo abre. */
function enlaceIr(lat: number, lon: number): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${lat.toFixed(6)},${lon.toFixed(6)}&travelmode=driving`;
}

/** Enlace de Google Maps «cómo llegar» de un punto a otro (p. ej. del punto marcado a la planta). */
function enlaceRuta(lat1: number, lon1: number, lat2: number, lon2: number): string {
  return `https://www.google.com/maps/dir/?api=1&origin=${lat1.toFixed(6)},${lon1.toFixed(6)}&destination=${lat2.toFixed(6)},${lon2.toFixed(6)}&travelmode=driving`;
}

/** rumbo (0 = norte, horario) de A a B */
function rumboEntre(la1: number, lo1: number, la2: number, lo2: number): number {
  const r = Math.PI / 180, f1 = la1 * r, f2 = la2 * r, dl = (lo2 - lo1) * r;
  const y = Math.sin(dl) * Math.cos(f2), x = Math.cos(f1) * Math.sin(f2) - Math.sin(f1) * Math.cos(f2) * Math.cos(dl);
  return (Math.atan2(y, x) / r + 360) % 360;
}
const PUNTOS_CARD = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"];

/** 36 → «36 min» · 153 → «2 h 33 min» */
function duracion(min: number): string {
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}


/** íconos de las sugerencias del buscador (antes emojis) → [ícono, tono] */
const ICONO_SUG: Record<string, [ReactNode, string]> = {
  "📍": [<Crosshair size={16} />, "t-azul"],
  "🪨": [<Mountain size={16} />, "t-cobre"],
  "🔎": [<Search size={16} />, "t-gris"],
  "📌": [<MapPinned size={16} />, "t-verde"],
  "⛏": [<Pickaxe size={16} />, "t-cian"],
  "🏢": [<Building2 size={16} />, "t-azul"],
};

/** Fuente del cursor del mapa: la barra de coordenadas se suscribe y guarda la última posición. */
interface FuenteCursor { fn: ((la: number, lo: number) => void) | null; ultimo: [number, number] | null }

/** Barra de coordenadas con su PROPIO estado (25/12/2026, la interfaz se sentía lenta): el cursor cambia hasta 20
 *  veces por segundo y, cuando estaba en App, cada movimiento del ratón volvía a dibujar TODA la app. */
function BarraCoord({ fuente }: { fuente: FuenteCursor }) {
  const [cursor, setCursor] = useState<[number, number] | null>(fuente.ultimo);
  useEffect(() => {
    fuente.fn = (la, lo) => setCursor([la, lo]);
    if (fuente.ultimo) setCursor(fuente.ultimo);
    return () => { fuente.fn = null; };
  }, [fuente]);
  if (!cursor) return null;
  const [la, lo] = cursor;
  const u = utm(la, lo);
  const c = celdaEn(la, lo, "25K");
  return (
    <div className="barra-coord" aria-label="Coordenadas">
      <span title="Coordenadas geográficas (WGS84)">{gms(la, true)} · {gms(lo, false)}</span>
      <span title="UTM WGS84 (como en las cartas de INGEMMET y el GPS)">UTM {u.zona}{u.hemisferio} · E {Math.round(u.este).toLocaleString("es-PE")} · N {Math.round(u.norte).toLocaleString("es-PE")}</span>
      {tieneTierra(c) && <span className="cod" title="Cuadrícula 1:25 000 bajo el cursor">{c.codigo}</span>}
    </div>
  );
}

/** lista vacía FIJA: un `[]` nuevo en cada dibujo hacía que el mapa borrara y volviera a pintar su capa */
const SIN_C100: Cuadricula100[] = [];

export default function App() {
  const mapaRef = useRef<MapaHandle>(null);
  const [materiales, setMateriales] = useState<Material[]>(MATERIALES_RESPALDO);
  const [texto, setTexto] = useState("");
  const [sugerir, setSugerir] = useState(false);
  const [hojas100, setHojas100] = useState<{ codigo: string; nombre: string }[]>([]);
  const [resaltado, setResaltado] = useState<Ubicacion | null>(null); // hoja 50K/100K buscada
  const [materiaId, setMateriaId] = useState<string>(materiaGuardada);
  const materiaSel: Material = materiales.find((x) => x.id === materiaId) ?? materiales.find((x) => x.id === SILICE) ?? materiales[0];
  const esSilice = materiaSel.id === SILICE;
  const conLectura = MATERIAS_CON_RANKING.includes(materiaSel.id);   // dolomita / feldespatos: lectura de aptitud del backend
  const [verMaterias, setVerMaterias] = useState(false);
  const [verLaminas, setVerLaminas] = useState<false | "laminas" | "informe">(false);
  const [verSIG, setVerSIG] = useState(false);
  // expediente de petitorio minero (pasos con check + cuadrículas de 100 ha)
  const pet = usePetitorio();
  const [verPetitorio, setVerPetitorio] = useState(false);
  // ranking nacional (censos guardados): mapa de calor reutiliza la capa del barrido
  const [verRanking, setVerRanking] = useState(false);
  // vigilancia del catastro de INGEMMET (cuadrículas y petitorios propios)
  const vig = useVigilancia();
  const [verVig, setVerVig] = useState(false);
  const [rankingMapa, setRankingMapa] = useState<CeldaCalor[]>([]);
  // unidades supermaduras (informe de boletines): mismo mecanismo que el ranking (mapa de calor = capa del barrido)
  const [verSuper, setVerSuper] = useState(false);
  const [verBiblio, setVerBiblio] = useState(false);
  // FUENTES DE INFORMACIÓN (28/12/2026): panel, áreas de los documentos en el mapa, el elegido y el punto tocado
  const [verFuentes, setVerFuentes] = useState(false);
  const [fuentesMapa, setFuentesMapa] = useState<FuenteEnMapa[] | null>(null);
  const [fuenteSel, setFuenteSel] = useState<FuenteEnMapa | null>(null);
  const [fuentePunto, setFuentePunto] = useState<{ lat: number; lon: number; clave: string | null; n: number } | null>(null);
  const [verResp, setVerResp] = useState(false);   // copia de seguridad (26/12/2026)
  const [capaEmit, setCapaEmit] = useState<CapaEmit | null>(null);   // EMIT: minerales por píxel (27/12/2026)
  // último mapa de minerales EMIT de la cuadrícula / concesión (para las láminas del informe)
  const [emitRes, setEmitRes] = useState<{ codigo: string; m: MineralesEmit } | null>(null);
  // CONCESIÓN ELEGIDA (03/12/2026): UNA; su borde en el mapa y, si se marca al generar, en las láminas / informe PDF
  const [concesion, setConcesion] = useState<ConcesionElegida | null>(concesionGuardada);
  const [verConc, setVerConc] = useState(false);
  const [actConc, setActConc] = useState(false);
  const [lugSug, setLugSug] = useState<{ q: string; lista: LugarBuscado[]; cargando: boolean }>({ q: "", lista: [], cargando: false });
  const [concSug, setConcSug] = useState<{ q: string; lista: ConcesionBreve[]; cargando: boolean; error?: string }>({ q: "", lista: [], cargando: false });   // biblioteca de boletines (lectura automática y búsqueda)
  // TITULARES (28/12/2026, pedido del usuario: «pones TWYFORD y te aparecen las concesiones de dicha empresa»)
  const [titSug, setTitSug] = useState<{ q: string; lista: TitularBreve[]; parcial: boolean; cargando: boolean }>({ q: "", lista: [], parcial: false, cargando: false });
  const [titular, setTitular] = useState<{ nombre: string; estado: "cargando" | "ok" | "error"; datos?: ConcesionesTitular; error?: string } | null>(null);
  const titularMapa = useMemo(() => (titular?.estado === "ok" ? titular.datos?.concesiones ?? null : null), [titular]);
  const [superMapa, setSuperMapa] = useState<CeldaCalor[]>([]);
  const [superUnidad, setSuperUnidad] = useState<string | null>(null);
  const petitorioMapa = useMemo(() => (verPetitorio && pet.activo ? { activo: pet.eligiendo, celdas: pet.activo.cuadriculas } : undefined),
    [verPetitorio, pet.activo, pet.eligiendo]);
  const [fase, setFase] = useState<Fase>("inicio");
  const [area, setArea] = useState<number[][] | null>(null);
  const [res, setRes] = useState<ResultadoBusqueda | null>(null);
  const [s2, setS2] = useState<ResultadoSentinel | null>(null);
  const [cargandoS2, setCargandoS2] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [capas, setCapas] = useState(CAPAS_INICIALES);
  const [verCapas, setVerCapas] = useState(false);
  const [base, setBase] = useState<"satelite" | "mapa" | "relieve">("satelite");
  // barra inferior: coordenadas del cursor (laptop) o del centro del mapa (celular); ver BarraCoord
  const fuenteCursor = useRef<FuenteCursor>({ fn: null, ultimo: null }).current;
  // indicadores de servicios (INGEMMET / Sentinel-2 / SIDEMCAT), revisados cada minuto (SIDEMCAT en el servidor cada 5 min)
  const [servicios, setServicios] = useState<{ geocatmin: boolean | null; sentinel: boolean | null; sidemcat: boolean | null; sidemcatMotivo: string | null; respaldo?: boolean | null }>(
    { geocatmin: null, sentinel: null, sidemcat: null, sidemcatMotivo: null });
  // el servidor tiene la copia local de la geología (laptop): búsqueda de texto y capa de formación sin GEOCATMIN
  const [geoTextoServidor, setGeoTextoServidor] = useState(false);
  // token de Earthdata (EMIT de la NASA): vence cada 60 días; aviso desde 7 días antes (27/12/2026, pedido del usuario)
  const [tokenNasa, setTokenNasa] = useState<{ vence: string; dias: number; vencido: boolean } | null>(null);
  const [tokenVisto, setTokenVisto] = useState(() => { try { return localStorage.getItem("prospector-rmi:aviso-token") ?? ""; } catch { return ""; } });
  // vigilancia: revisión automática (una vez al día por área) cuando INGEMMET responde
  useEffect(() => { if (servicios.geocatmin) vig.revisar(true).catch(() => { /* se reintenta otro día */ }); }, [servicios.geocatmin]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    let vivo = true;
    const revisar = () => api.estado().then((e) => {
      if (vivo) setServicios({ geocatmin: e.geocatmin, sentinel: e.sentinel, sidemcat: e.sidemcat ?? null, sidemcatMotivo: e.sidemcat_motivo ?? null, respaldo: e.geocatmin_respaldo ?? null });
      // INGEMMET principal caído pero su servidor de respaldo en línea: las capas que este tiene cambian de servidor
      usarRespaldoGeocatmin(e.geocatmin === false && !!e.geocatmin_respaldo);
      if (vivo) setGeoTextoServidor(!!e.geologia_texto);
      const tk = e.earthdata;
      if (vivo) setTokenNasa((v) => {
        const n = tk?.token_vence ? { vence: tk.token_vence, dias: tk.dias ?? 999, vencido: !!tk.token_vencido } : null;
        return v && n && v.vence === n.vence && v.dias === n.dias && v.vencido === n.vencido ? v : n;
      });
    }).catch(() => { if (vivo) { setServicios({ geocatmin: null, sentinel: null, sidemcat: null, sidemcatMotivo: null }); setGeoTextoServidor(false); } });
    revisar();
    const t = window.setInterval(revisar, 60000);
    return () => { vivo = false; window.clearInterval(t); };
  }, []);
  // Geología sin internet (08/12/2026): con conexión se dibuja la de GEOCATMIN; sin ella (o si el usuario
  // lo pide, útil con señal débil en el campo) la copia guardada en la app (geologiaLocal.ts)
  const [conexion, setConexion] = useState({ internet: true, geocatmin: true });
  const enLinea = conexion.internet;
  useEffect(() => {
    let vivo = true, t = 0;
    const revisar = () => {
      window.clearTimeout(t);
      revisarConexion().then((c) => {
        if (!vivo) return;
        setConexion((x) => (x.internet === c.internet && x.geocatmin === c.geocatmin ? x : c));
        t = window.setTimeout(revisar, c.internet && c.geocatmin ? 30000 : 15000);
      });
    };
    revisar();
    window.addEventListener("online", revisar); window.addEventListener("offline", revisar);
    document.addEventListener("visibilitychange", revisar);
    return () => { vivo = false; window.clearTimeout(t); window.removeEventListener("online", revisar); window.removeEventListener("offline", revisar); document.removeEventListener("visibilitychange", revisar); };
  }, []);
  const [geoSiempreLocal, setGeoSiempreLocal] = useState(() => { try { return localStorage.getItem("prospector-rmi:geo-local") === "1"; } catch { return false; } });
  useEffect(() => { try { localStorage.setItem("prospector-rmi:geo-local", geoSiempreLocal ? "1" : "0"); } catch { /* */ } }, [geoSiempreLocal]);
  const [fechaGeoLocal, setFechaGeoLocal] = useState<string | null>(null);
  useEffect(() => { fechaGeologiaLocal().then(setFechaGeoLocal); }, []);
  const geologiaLocal = !!fechaGeoLocal && (geoSiempreLocal || !enLinea || !conexion.geocatmin || servicios.geocatmin === false);
  // «Ver información» (26/12/2026, pedido del usuario): la tarjeta de la cuadrícula trae «Analizar cuadrícula» y «Ver
  // información» = geología del punto tocado (antes la ficha de INGEMMET salía sola, tarde o nunca, encima de la tarjeta)
  const [puntoClic, setPuntoClic] = useState<{ lat: number; lon: number } | null>(null);
  const [infoGeo, setInfoGeo] = useState<EstadoInfo | null>(null);
  const pedidoInfo = useRef(0);
  // true = la ficha se abrió con UN toque (celular) y va sola, abajo, sin la tarjeta de la cuadrícula
  const infoSuelta = useRef(false);
  const puntoInfoMapa = useMemo(() => (infoGeo ? { lat: infoGeo.lat, lon: infoGeo.lon } : null), [infoGeo?.lat, infoGeo?.lon]); // eslint-disable-line react-hooks/exhaustive-deps
  const [hoja, setHoja] = useState<"cerrada" | "media" | "abierta">("cerrada");
  // Cuadro de resultados: se puede cerrar (✕) y arrastrar por el tirador
  const [hojaOculta, setHojaOculta] = useState(false);
  const [actualizandoLibres, setActualizandoLibres] = useState<string | null>(null);
  // Cuadrícula enfocada: todo lo de afuera se oscurece (áreas protegidas, libres, geología…).
  // Laptop: clic derecho = enfocar, clic izquierdo = ver todo. Celular: 2 toques = enfocar (1 toque = información del punto).
  const [focoCelda, setFocoCelda] = useState<Celda | null>(null);
  const tactil = useMemo(() => window.matchMedia?.("(pointer: coarse)").matches ?? false, []);
  const [verConcesiones, setVerConcesiones] = useState(false);
  const [puntosBol, setPuntosBol] = useState<PuntoBoletin[]>([]);   // lugares citados por los boletines (mapa)
  const [lugaresLoc, setLugaresLoc] = useState<LugarLocal[] | null>(null);   // estudios locales del área (mapa)
  const [verCatastro, setVerCatastro] = useState(false);      // bloque «Catastro y áreas libres» (plegado)
  const [concesionAbierta, setConcesionAbierta] = useState<string | null>(null);
  /** Desde una zona A/B/C: abre la ficha del derecho minero en la lista de la cuadrícula. */
  function abrirConcesion(codigo: string) {
    setPestana("afloramientos");
    setVerCatastro(true);
    setVerConcesiones(true);
    setConcesionAbierta(codigo);
    setHoja((h) => (h === "cerrada" ? "media" : h));
    setTimeout(() => document.getElementById(`con-${codigo}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
  }

  /** Ficha completa de un derecho minero (lo que publica INGEMMET + cruces). */
  const fichaConcesion = (k: Concesion) => (
    <div className="ficha-con" onClick={(e) => e.stopPropagation()}>
      {k.estado_detalle == null ? (
        <p className="nota">Análisis guardado antes de las fichas: toca «↻ Actualizar» para traer el detalle.</p>
      ) : (
        <>
          <table>
            <tbody>
              <tr><td>Estado</td><td><b>{k.estado}</b>{k.estado_detalle ? <small> · {k.estado_detalle}</small> : null}</td></tr>
              <tr><td>Titular</td><td>{k.titular || "—"}</td></tr>
              <tr><td>Hectáreas</td><td>{k.ha_total?.toLocaleString("es-PE") ?? "—"} ha en total · {k.ha_en_cuadricula.toLocaleString("es-PE")} ha en esta cuadrícula</td></tr>
              <tr><td>Uso / sustancia</td><td>{k.sustancia || "—"}</td></tr>
              <tr><td>Calificación</td><td>{k.calificacion}</td></tr>
              <tr><td>Petitorio</td><td>{k.fecha_petitorio ?? "—"}{k.hora_petitorio ? ` · ${k.hora_petitorio} h` : ""}{k.carta ? ` · carta ${k.carta}` : ""}</td></tr>
              {k.ubicacion && <tr><td>Ubicación</td><td>{k.ubicacion}</td></tr>}
              {k.expediente_en && <tr><td>Expediente en</td><td>{k.expediente_en}</td></tr>}
              <tr><td>Derecho de Vigencia</td><td>{k.vigencia_usd_anual != null
                ? <><b>≈ US$ {k.vigencia_usd_anual.toLocaleString("es-PE")} al año</b> <small>({k.tarifa_usd_ha} US$/ha; más penalidad si no acredita producción mínima)</small></>
                : "no aplica"}</td></tr>
            </tbody>
          </table>
          {k.sustancia === "no metálica" && (
            <div className={`que-extrae ${k.indicio_silice?.nivel ?? ""}`}>
              <b>¿Qué extrae?</b>
              <small>INGEMMET solo registra «no metálica», no el mineral. Indicios:</small>
              {k.material_probable
                ? <span><Search size={12} /> Probable: <b>{k.material_probable.material}</b> <small>(por {k.material_probable.fuente}: «{k.material_probable.texto}»)</small></span>
                : <span><small>Sin pista en el nombre, titular ni proyectos.</small></span>}
              {k.indicio_silice && <span><i className={`punto-nivel ${k.indicio_silice.nivel}`} /> {k.indicio_silice.texto}</span>}
              {!!k.sobre_zonas?.length && (
                <small>Geología debajo: {k.sobre_zonas.map((z) => `${z.clase} ${z.unidad} (${z.pct} %)`).join(" · ")}</small>
              )}
              {k.actividad && (
                <small>Actividad: <b>{k.actividad.nivel}</b>{k.actividad.senales.length ? ` — ${k.actividad.senales.join("; ")}` : " (puede ser solo un petitorio especulativo)"}</small>
              )}
            </div>
          )}
          {k.indicio_pago && (
            <div className={`indicio ${k.indicio_pago.nivel}`}>
              {k.indicio_pago.nivel === "alerta" ? <TriangleAlert size={12} /> : k.indicio_pago.nivel === "ok" ? <Check size={12} /> : null} <b>¿Al día con el pago?</b> {k.indicio_pago.texto}
            </div>
          )}
          {!!k.alertas?.length && <ul className="alertas-con">{k.alertas.map((x) => <li key={x}>{x}</li>)}</ul>}
          {!!k.reinfo?.length && (
            <div className="sub-con"><b>Mineros en formalización (REINFO) declarados aquí</b>
              {k.reinfo.map((r, i) => <small key={i}>· {r.nombre} — {r.actividad}{r.origen ? ` (${r.origen})` : ""}</small>)}
            </div>
          )}
          {k.uea && <div className="sub-con"><b>UEA</b><small>{k.uea.nombre ?? k.uea.codigo}{k.uea.derechos ? ` · ${k.uea.derechos} derechos` : ""}</small></div>}
          {k.pasivos && <div className="sub-con"><b>Pasivos ambientales</b><small>{k.pasivos.n}: {k.pasivos.tipos.join(", ")}</small></div>}
          {!!k.certificaciones?.length && (
            <div className="sub-con"><b>Certificación ambiental</b>
              {k.certificaciones.map((c, i) => (
                <small key={i}>· {c.tipo} {c.etapa ? `(${c.etapa.toLowerCase()})` : ""} — {c.proyecto || c.titular} · {c.resolucion}{c.fecha ? ` · ${c.fecha}` : ""}
                  {c.url && <> · <a href={c.url} target="_blank" rel="noopener">ver</a></>}</small>
              ))}
            </div>
          )}
          <div className="enlaces-con">
            {k.enlaces?.map((e) => <a key={e.url} href={e.url} target="_blank" rel="noopener">{e.titulo} ↗</a>)}
          </div>
          {k.pago && <small className="nota-pago">{k.pago}</small>}
        </>
      )}
    </div>
  );
  const [posHoja, setPosHoja] = useState({ x: 0, y: 0 });
  const arrastre = useRef<{ px: number; py: number; x: number; y: number; movido: boolean } | null>(null);
  const hojaRef = useRef<HTMLDivElement>(null);
  useEffect(() => { setHojaOculta(false); }, [res]);   // un análisis nuevo vuelve a mostrar el cuadro
  const empezarArrastre = (e: React.PointerEvent) => {
    arrastre.current = { px: e.clientX, py: e.clientY, x: posHoja.x, y: posHoja.y, movido: false };
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  };
  const moverArrastre = (e: React.PointerEvent) => {
    const a = arrastre.current;
    if (!a) return;
    const dx = e.clientX - a.px, dy = e.clientY - a.py;
    if (!a.movido && Math.hypot(dx, dy) < 5) return;
    a.movido = true;
    // que el tirador nunca salga de la pantalla
    const r = hojaRef.current?.getBoundingClientRect();
    let x = a.x + dx, y = a.y + dy;
    if (r) {
      const baseX = r.left - posHoja.x, baseY = r.top - posHoja.y;
      x = Math.min(Math.max(x, -baseX - r.width + 80), window.innerWidth - baseX - 80);
      y = Math.min(Math.max(y, -baseY), window.innerHeight - baseY - 40);
    }
    setPosHoja({ x, y });
  };
  const terminarArrastre = () => {
    const a = arrastre.current;
    arrastre.current = null;
    if (a && !a.movido) setHoja((h) => (h === "cerrada" ? "media" : h === "media" ? "abierta" : "cerrada"));
  };
  const [pestana, setPestana] = useState<Pestana>("afloramientos");
  const [verCortes, setVerCortes] = useState(false);
  const [cortesFoco, setCortesFoco] = useState<FocoCorte | null>(null);   // índice con el que se abrió el histograma
  const [capaCorte, setCapaCorte] = useState<CapaCorte | null>(null);     // capa que se ve sola mientras se ajusta
  const [ubicacion, setUbicacion] = useState<[number, number] | null>(null);
  // la fábrica es FIJA (San Vicente de Cañete): no se mueve ni se guarda otra ubicación
  const fabrica = FABRICA_INICIAL;
  useEffect(() => { try { localStorage.removeItem("prospector-rmi:fabrica"); } catch { /* sin almacenamiento */ } }, []);
  const [celdaSel, setCeldaSel] = useState<Celda | null>(null);
  // sin tarjeta de cuadrícula no queda abierta la ficha del punto («Ver información»)
  // (la ficha SUELTA de 1 toque se cierra si se abre una tarjeta por otro camino, p. ej. el buscador)
  useEffect(() => {
    if (celdaSel ? infoSuelta.current : !infoSuelta.current) { pedidoInfo.current++; infoSuelta.current = false; setInfoGeo(null); }
  }, [celdaSel]);
  const [destino, setDestino] = useState<{ lat: number; lon: number } | null>(null);
  // (24/11/2026) por defecto: aptitud para vidrio flotado según la descripción litológica (vidrio.ts)
  const [orden, setOrden] = useState<"clase" | "distancia" | "oportunidad" | "vidrio">("vidrio");
  const [verNoAptas, setVerNoAptas] = useState(false);   // zonas «no aptas» para vidrio: ocultas en la lista
  // cuadrícula 1:25 000 que es el área actual (Sentinel-2 solo se analiza por cuadrícula)
  const [celdaArea, setCeldaArea] = useState<Celda | null>(null);
  const deArea = celdaArea?.escala === "CONC" ? "de la concesión" : "de la cuadrícula";
  // catálogo: formaciones de interés
  const [verCatalogo, setVerCatalogo] = useState(false);
  const [pestanaCat, setPestanaCat] = useState<PestanaCatalogo>("carpetas");
  const [formaciones, setFormaciones] = useState<Formacion[]>([]);
  const [formacionSel, setFormacionSel] = useState<Formacion | null>(null);
  const [hojasForm, setHojasForm] = useState<HojaFormacion[] | null>(null);
  const [cargandoHojas, setCargandoHojas] = useState(false);

  // memoria de cuadrículas analizadas: resultados completos (esta sesión) + resumen (guardado)
  const cacheCeldas = useRef(new Map<string, { res: ResultadoBusqueda; s2: ResultadoSentinel | null }>());
  const [historial, setHistorial] = useState<ResumenCelda[]>(leerHistorial);
  const [modoS2, setModoS2] = useState(true); // al pasar a la vecina, ¿también Sentinel-2?
  // carpetas de cuadrículas de interés
  const [carpetas, setCarpetas] = useState<Carpeta[]>(leerCarpetas);
  const [guardando, setGuardando] = useState<Celda | null>(null); // selector «Guardar en carpeta»
  const [guardandoConc, setGuardandoConc] = useState<ConcesionElegida | null>(null); // ídem, para una concesión
  const [carpetaAbierta, setCarpetaAbierta] = useState<string | null>(null);
  const [nombreNueva, setNombreNueva] = useState("");

  function guardarCarpetas(f: (cs: Carpeta[]) => Carpeta[]) {
    setCarpetas((cs) => {
      const n = f(cs);
      try { localStorage.setItem(CLAVE_CARPETAS, JSON.stringify(n)); } catch { setError("No se pudo guardar la carpeta en este navegador."); }
      return n;
    });
  }

  function datosActuales(codigo: string): DatosCelda | null {
    const x = cacheCeldas.current.get(codigo);
    return x ? datosDeAnalisis(x.res, x.s2) : null;
  }

  function crearCarpeta(nombre: string, conCelda?: Celda, conConc?: ConcesionElegida) {
    const id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
    const ahora = new Date().toISOString();
    guardarCarpetas((cs) => [...cs, {
      id, nombre: nombre.trim() || `Carpeta ${cs.length + 1}`, creada: ahora,
      celdas: conCelda ? [{ codigo: conCelda.codigo, agregada: ahora, nota: "", datos: datosActuales(conCelda.codigo) }] : [],
      concesiones: conConc ? [nuevaConcGuardada(conConc)] : [],
    }]);
    setNombreNueva("");
    if (conCelda) {
      setAviso(`${conCelda.codigo} guardada en «${nombre.trim() || "carpeta nueva"}».`);
      alGuardarEnCarpeta(id, conCelda);
    }
    if (conConc) setAviso(`Concesión ${conConc.nombre} guardada en «${nombre.trim() || "carpeta nueva"}».`);
    return id;
  }

  // ---- concesiones en las carpetas (28/12/2026): misma idea que las cuadrículas, con la clave de su análisis («C-…»)
  function nuevaConcGuardada(conc: ConcesionElegida): ConcesionGuardada {
    const clave = codigoAnalisisConcesion(conc);
    return { clave, agregada: new Date().toISOString(), nota: "", conc, datos: datosActuales(clave) };
  }

  function alternarConcEnCarpeta(id: string, conc: ConcesionElegida) {
    const clave = codigoAnalisisConcesion(conc);
    guardarCarpetas((cs) => cs.map((k) => {
      if (k.id !== id) return k;
      const lista = k.concesiones ?? [];
      return lista.some((g) => g.clave === clave) ? { ...k, concesiones: lista.filter((g) => g.clave !== clave) }
        : { ...k, concesiones: [...lista, nuevaConcGuardada(conc)] };
    }));
  }

  function quitarConcDeCarpeta(id: string, clave: string) {
    guardarCarpetas((cs) => cs.map((k) => (k.id !== id ? k : { ...k, concesiones: (k.concesiones ?? []).filter((g) => g.clave !== clave) })));
  }

  function notaDeConc(id: string, clave: string, nota: string) {
    guardarCarpetas((cs) => cs.map((k) => (k.id !== id ? k
      : { ...k, concesiones: (k.concesiones ?? []).map((g) => (g.clave === clave ? { ...g, nota } : g)) })));
  }

  /** «Abrir» una concesión de la carpeta: su borde y su ficha; si se analizó, su análisis guardado (sin créditos). */
  function abrirConcGuardada(g: ConcesionGuardada) {
    setVerCatalogo(false);
    setConcesion(g.conc);
    encuadrarConcesion(g.conc);
    const c = g.datos ? celdaDeConcesion(g.conc) : null;
    if (c) void analizarCelda(c, !!g.datos?.sentinel);
    else setVerConc(true);
  }

  function alternarEnCarpeta(id: string, c: Celda) {
    const agregando = !carpetas.find((k) => k.id === id)?.celdas.some((g) => g.codigo === c.codigo);
    guardarCarpetas((cs) => cs.map((k) => {
      if (k.id !== id) return k;
      if (k.celdas.some((g) => g.codigo === c.codigo)) return { ...k, celdas: k.celdas.filter((g) => g.codigo !== c.codigo) };
      return { ...k, celdas: [...k.celdas, { codigo: c.codigo, agregada: new Date().toISOString(), nota: "", datos: datosActuales(c.codigo) }] };
    }));
    if (agregando) alGuardarEnCarpeta(id, c);
  }

  /** Al guardar una cuadrícula en una carpeta: se recopila su bibliografía y se OFRECE
   *  (no se impone) descargar el mapa geológico como imagen. */
  function alGuardarEnCarpeta(carpetaId: string, c: Celda) {
    setOfertaMapa({ carpetaId, celda: c });
    obtenerBiblio(c).then((b) => {
      if (!b) return;
      guardarCarpetas((cs) => cs.map((k) => (k.id !== carpetaId ? k
        : { ...k, celdas: k.celdas.map((g) => (g.codigo === c.codigo ? { ...g, biblio: b } : g)) })));
    });
  }

  // ---- mapa geológico de la cuadrícula como imagen (lámina PNG con leyenda) → adjunto de la carpeta
  const [ofertaMapa, setOfertaMapa] = useState<{ carpetaId: string; celda: Celda } | null>(null);
  const [generandoMapa, setGenerandoMapa] = useState(false);

  async function generarMapa(carpetaId: string, c: Celda, escala: "50K" | "100K") {
    setGenerandoMapa(true);
    try {
      const png = await api.mapaGeologico(c, escala, c.codigo);
      const archivo = new File([png], `Mapa geológico ${escala === "50K" ? "1-50000" : "1-100000"} ${c.codigo}.png`, { type: "image/png" });
      const k = carpetasRef.current.find((x) => x.id === carpetaId);
      if (k) await adjuntar(k, c.codigo, [archivo]);
      setOfertaMapa(null);
      setAviso(`Mapa geológico ${escala === "50K" ? "1:50 000" : "1:100 000"} de ${c.codigo} guardado en la carpeta (adjuntos).`);
    } catch (e) {
      setError(`No se pudo armar el mapa geológico: ${(e as Error).message}`);
    } finally {
      setGenerandoMapa(false);
    }
  }

  function quitarDeCarpeta(id: string, codigo: string) {
    guardarCarpetas((cs) => cs.map((k) => (k.id !== id ? k : { ...k, celdas: k.celdas.filter((g) => g.codigo !== codigo) })));
  }

  function notaDeCelda(id: string, codigo: string, nota: string) {
    guardarCarpetas((cs) => cs.map((k) => (k.id !== id ? k
      : { ...k, celdas: k.celdas.map((g) => (g.codigo === codigo ? { ...g, nota } : g)) })));
  }

  function renombrarCarpeta(id: string, nombre: string) {
    if (!nombre.trim()) return;
    guardarCarpetas((cs) => cs.map((k) => (k.id === id ? { ...k, nombre: nombre.trim() } : k)));
  }

  function borrarCarpeta(id: string) {
    guardarCarpetas((cs) => cs.filter((k) => k.id !== id));
    setCarpetaAbierta(null);
  }

  // ---- carpetas REALES en el dispositivo (laptop: carpeta elegida · APK: Documentos)
  const plat = useMemo(plataforma, []);
  const [disp, setDisp] = useState<{ estado: "sin" | "pedir" | "listo" | "error"; donde?: string; msg?: string; hora?: string }>({ estado: "sin" });
  const escritor = useRef<Escritor | null>(null);
  const raizPendiente = useRef<FileSystemDirectoryHandle | null>(null);
  const imagenesEscritas = useRef(new Set<string>());

  async function activarEscritor(e: Escritor) {
    escritor.current = e;
    setDisp({ estado: "listo", donde: e.donde });
    // recuperar carpetas que existan en el dispositivo y no en este navegador
    try {
      const recuperadas: Carpeta[] = [];
      for (const txt of await e.leerJsons()) {
        try {
          const k = JSON.parse(txt) as Carpeta;
          if (k && typeof k.id === "string" && Array.isArray(k.celdas)) recuperadas.push(k);
        } catch { /* json dañado */ }
      }
      if (recuperadas.length) {
        let n = 0;
        guardarCarpetas((cs) => {
          const ids = new Set(cs.map((k) => k.id));
          const nuevas = recuperadas.filter((k) => !ids.has(k.id));
          n = nuevas.length;
          return [...cs, ...nuevas];
        });
        setTimeout(() => n && setAviso(`Se recuperaron ${n} carpeta(s) desde ${e.donde}.`), 0);
      }
    } catch { /* sin lectura: igual se escribe */ }
    sincronizarAhora();
  }

  useEffect(() => {
    (async () => {
      if (plat === "app") {
        try { await activarEscritor(await escritorApp()); } catch (e) { setDisp({ estado: "error", msg: (e as Error).message }); }
      } else if (plat === "laptop") {
        const h = await raizGuardada();
        if (!h) return;
        if (await permiso(h, false)) await activarEscritor(escritorLaptop(h));
        else { raizPendiente.current = h; setDisp({ estado: "pedir", donde: h.name }); }
      }
    })();
  }, []);

  async function conectarLaptop(cambiar = false) {
    try {
      let h = cambiar ? null : raizPendiente.current;
      if (h && !(await permiso(h, true))) h = null;
      if (!h) h = await elegirRaiz();
      raizPendiente.current = null;
      imagenesEscritas.current.clear();
      await activarEscritor(escritorLaptop(h));
    } catch (e) {
      if ((e as Error).name !== "AbortError") setDisp({ estado: "error", msg: (e as Error).message });
    }
  }

  async function desconectarLaptop() {
    await olvidarRaiz();
    escritor.current = null;
    setDisp({ estado: "sin" });
  }

  const carpetasRef = useRef(carpetas);
  carpetasRef.current = carpetas;
  const fabricaRef = useRef(fabrica);
  fabricaRef.current = fabrica;

  /** Escribe todas las carpetas en el dispositivo. Nunca borra nada allí. */
  async function sincronizarAhora() {
    const e = escritor.current;
    if (!e) return;
    try {
      // adjuntos que aún no están en este dispositivo (p. ej. se conectó la laptop después)
      const copiados = new Set<string>();
      for (const k of carpetasRef.current) {
        const grupos: [string | null, Adjunto[]][] = [[null, k.adjuntos ?? []], ...k.celdas.map((g) => [g.codigo, g.adjuntos ?? []] as [string, Adjunto[]]),
          ...(k.concesiones ?? []).map((g) => [g.clave, g.adjuntos ?? []] as [string, Adjunto[]])];
        for (const [codigo, lista] of grupos) {
          for (const a of lista.filter((x) => x.copiadoEn !== e.donde)) {
            const b = await leerAdjunto(a.id);
            if (!b) continue;
            await e.archivo(rutaAdjuntos(k, codigo), a.nombre, b);
            copiados.add(a.id);
          }
        }
      }
      if (copiados.size) {
        const marcar = (as?: Adjunto[]) => as?.map((a) => (copiados.has(a.id) ? { ...a, copiadoEn: e.donde } : a));
        guardarCarpetas((cs) => cs.map((k) => ({ ...k, adjuntos: marcar(k.adjuntos), celdas: k.celdas.map((g) => ({ ...g, adjuntos: marcar(g.adjuntos) })),
          concesiones: k.concesiones?.map((g) => ({ ...g, adjuntos: marcar(g.adjuntos) })) })));
      }
      for (const k of carpetasRef.current) {
        const dir = [k.nombre];
        await e.texto(dir, "carpeta.json", JSON.stringify(k, null, 1));
        await e.texto(dir, "Resumen (Excel).csv", csvCarpeta(k, fabricaRef.current));
        for (const g of k.celdas) {
          await e.texto([...dir, g.codigo], "ficha.txt", fichaCelda(k, g, fabricaRef.current));
          const s = cacheCeldas.current.get(g.codigo)?.s2;
          for (const [clave, url] of Object.entries(s?.capas ?? {})) {
            const marca = `${k.nombre}/${g.codigo}/${s?.periodo}/${clave}`;
            if (imagenesEscritas.current.has(marca)) continue;
            const ext = url.startsWith("data:image/jpeg") ? "jpg" : "png";
            await e.binario([...dir, g.codigo], `satelite_${clave}.${ext}`, url);
            imagenesEscritas.current.add(marca);
          }
        }
        for (const g of k.concesiones ?? []) {
          const dc = [...dir, ...dirConcesion(g)];
          await e.texto(dc, "ficha.txt", fichaConcGuardada(k, g, fabricaRef.current));
          const s = cacheCeldas.current.get(g.clave)?.s2;
          for (const [clave, url] of Object.entries(s?.capas ?? {})) {
            const marca = `${k.nombre}/${g.clave}/${s?.periodo}/${clave}`;
            if (imagenesEscritas.current.has(marca)) continue;
            const ext = url.startsWith("data:image/jpeg") ? "jpg" : "png";
            await e.binario(dc, `satelite_${clave}.${ext}`, url);
            imagenesEscritas.current.add(marca);
          }
        }
      }
      setDisp({ estado: "listo", donde: e.donde, hora: new Date().toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" }) });
    } catch (err) {
      const nombre = (err as Error).name;
      if (nombre === "NotAllowedError" || nombre === "SecurityError") {
        setDisp({ estado: "pedir", donde: e.donde, msg: "El navegador retiró el permiso." });
      } else {
        setDisp({ estado: "error", donde: e.donde, msg: (err as Error).message });
      }
    }
  }

  // cada cambio en las carpetas se copia al dispositivo (agrupado cada 1,2 s)
  useEffect(() => {
    if (!escritor.current) return;
    const t = setTimeout(sincronizarAhora, 1200);
    return () => clearTimeout(t);
  }, [carpetas]);

  // ---- adjuntos (fotos, PDF…) de una cuadrícula guardada o de la carpeta en general
  const [visor, setVisor] = useState<{ url: string; tipo: string; nombre: string } | null>(null);
  const [subiendo, setSubiendo] = useState<string | null>(null);

  function cambiarAdjuntos(id: string, codigo: string | null, f: (as: Adjunto[]) => Adjunto[]) {
    guardarCarpetas((cs) => cs.map((k) => (k.id !== id ? k
      : codigo == null ? { ...k, adjuntos: f(k.adjuntos ?? []) }
        : codigo.startsWith("C-") ? { ...k, concesiones: (k.concesiones ?? []).map((g) => (g.clave === codigo ? { ...g, adjuntos: f(g.adjuntos ?? []) } : g)) }
          : { ...k, celdas: k.celdas.map((g) => (g.codigo === codigo ? { ...g, adjuntos: f(g.adjuntos ?? []) } : g)) })));
  }

  function nombreUnico(nombre: string, existentes: Adjunto[]): string {
    const n = nombreSeguro(nombre);
    if (!existentes.some((a) => a.nombre === n)) return n;
    const i = n.lastIndexOf(".");
    const base = i > 0 ? n.slice(0, i) : n;
    const ext = i > 0 ? n.slice(i) : "";
    let k = 2;
    while (existentes.some((a) => a.nombre === `${base} (${k})${ext}`)) k++;
    return `${base} (${k})${ext}`;
  }

  async function adjuntar(k: Carpeta, codigo: string | null, archivos: FileList | File[] | null) {
    if (!archivos?.length) return;
    setSubiendo(`${k.id}/${codigo ?? ""}`);
    const previos = (codigo == null ? k.adjuntos : codigo.startsWith("C-") ? k.concesiones?.find((g) => g.clave === codigo)?.adjuntos
      : k.celdas.find((g) => g.codigo === codigo)?.adjuntos) ?? [];
    const nuevos: Adjunto[] = [];
    try {
      for (const f of Array.from(archivos)) {
        if (f.size > MAX_ADJUNTO) {
          setAviso(`«${f.name}» pesa ${pesoLegible(f.size)}; el máximo es 30 MB.`);
          continue;
        }
        const ahora = new Date();
        const a: Adjunto = {
          id: `${ahora.getTime().toString(36)}${Math.random().toString(36).slice(2, 7)}`,
          nombre: nombreUnico(f.name || `foto ${ahora.toISOString().slice(0, 19).replace(/:/g, "-")}.jpg`, [...previos, ...nuevos]),
          tipo: f.type || "application/octet-stream", tamano: f.size, fecha: ahora.toISOString(),
          miniatura: await miniatura(f),
        };
        await guardarAdjunto(a.id, f);
        const e = escritor.current;
        if (e) {
          try { await e.archivo(rutaAdjuntos(k, codigo), a.nombre, f); a.copiadoEn = e.donde; } catch { /* se reintenta al sincronizar */ }
        }
        nuevos.push(a);
      }
      if (nuevos.length) {
        cambiarAdjuntos(k.id, codigo, (as) => [...as, ...nuevos]);
        setAviso(`${nuevos.length} archivo(s) adjuntado(s)${nuevos.every((a) => a.copiadoEn) ? ` y copiado(s) a ${escritor.current?.donde}` : ""}.`);
      }
    } catch (err) {
      setError(`No se pudo adjuntar: ${(err as Error).message}`);
    } finally {
      setSubiendo(null);
    }
  }

  async function abrirAdjunto(k: Carpeta, codigo: string | null, a: Adjunto) {
    let b = await leerAdjunto(a.id);
    if (!b && escritor.current) {
      // el navegador perdió su copia: se recupera desde la carpeta del dispositivo
      b = await escritor.current.leerArchivo(rutaAdjuntos(k, codigo), a.nombre, a.tipo);
      if (b) await guardarAdjunto(a.id, b).catch(() => undefined);
    }
    if (!b) {
      setError(`No se encuentra «${a.nombre}» en este dispositivo.${plat === "laptop" && !escritor.current ? " Conecta la carpeta de la laptop para recuperarlo." : ""}`);
      return;
    }
    setVisor({ url: URL.createObjectURL(b), tipo: a.tipo || b.type, nombre: a.nombre });
  }

  function cerrarVisor() {
    if (visor) URL.revokeObjectURL(visor.url);
    setVisor(null);
  }

  async function quitarAdjunto(k: Carpeta, codigo: string | null, a: Adjunto) {
    if (!confirm(`¿Quitar «${a.nombre}» de la app?${a.copiadoEn ? " (la copia en la carpeta del dispositivo se conserva)" : ""}`)) return;
    cambiarAdjuntos(k.id, codigo, (as) => as.filter((x) => x.id !== a.id));
    await borrarAdjunto(a.id).catch(() => undefined);
  }

  const listaAdjuntos = (k: Carpeta, codigo: string | null, adjuntos: Adjunto[] = []) => (
    <div className="adjuntos">
      {adjuntos.map((a) => (
        <div key={a.id} className="adj" role="button" tabIndex={0} title={`${a.nombre} · ${pesoLegible(a.tamano)}`}
          onClick={() => abrirAdjunto(k, codigo, a)}>
          {a.miniatura ? <img src={a.miniatura} alt="" />
            : <span className="icono-adj">{a.tipo === "application/pdf" ? <FileText size={15} /> : a.tipo.startsWith("image/") ? <IconoImagen size={15} /> : <Paperclip size={15} />}</span>}
          <small>{a.nombre}</small>
          <button className="quitar" title="Quitar" onClick={(e) => { e.stopPropagation(); quitarAdjunto(k, codigo, a); }}>×</button>
        </div>
      ))}
      <label className="adj agregar" title="Fotos (también desde la cámara del celular), PDF, Word, Excel, KML…">
        <input type="file" multiple hidden
          accept="image/*,application/pdf,.pdf,.doc,.docx,.xls,.xlsx,.csv,.txt,.kml,.kmz"
          onChange={(e) => { adjuntar(k, codigo, e.target.files); e.target.value = ""; }} />
        <span className="icono-adj">{subiendo === `${k.id}/${codigo ?? ""}` ? <Hourglass size={15} /> : <Paperclip size={15} />}</span>
        <small>Adjuntar foto o PDF</small>
      </label>
    </div>
  );

  const carpetasDe = (codigo: string) => carpetas.filter((k) => k.celdas.some((g) => g.codigo === codigo)
    || (k.concesiones ?? []).some((g) => g.clave === codigo));
  /** RESULTADOS EN LA CARPETA DE LA CUADRÍCULA (25/11/2026): informe PDF, láminas y KMZ/shapefile se guardan como
   *  ADJUNTOS de la cuadrícula en cada carpeta ★ que la contiene (en el celular quedan en Documentos › Prospector RMI ›
   *  <carpeta> › <cuadrícula> › adjuntos). Sin carpeta: descarga normal (en el celular, Documentos › … › Descargas). */
  async function guardarResultado(blob: Blob, nombre: string, codigo: string) {
    const ks = carpetasDe(codigo);
    if (ks.length) {
      const f = new File([blob], nombre, { type: blob.type || "application/octet-stream" });
      for (const k of ks) await adjuntar(k, codigo, [f]);
      if (plat === "app") {
        window.alert(`Guardado en la carpeta «${ks.map((k) => k.nombre).join("», «")}».\n\nEn el celular: Documentos › Prospector RMI › ${rutaAdjuntos(ks[0], codigo).join(" › ")}`);
        return;
      }
    }
    await guardarArchivo(blob, nombre);   // PC: además se descarga; celular sin carpeta: Descargas
  }
  // INFORME PENDIENTE: si el celular se apagó o se cerró la app mientras el servidor armaba el PDF, se baja al volver
  useEffect(() => {
    let vivo = true, ocupado = false;
    const revisar = async () => {
      const x = informePendiente();
      if (!x || ocupado || document.visibilityState !== "visible") return;
      ocupado = true;
      try {
        const st = await api.informeEstado(x.id);
        if (st.estado === "listo") {
          if (!tomarInforme(x.id)) return;   // ya lo bajó la ventana del informe
          const pdf = await api.informePdf(x.id);
          recordarInforme(null);
          if (vivo) { await guardarResultado(pdf, x.nombre, x.codigo); setAviso(`El informe de ${x.codigo} quedó listo y se guardó.`); }
        } else if (st.estado === "cancelado") {
          recordarInforme(null);
        } else if (st.estado === "error") {
          recordarInforme(null);
          if (vivo) setError(`El informe de ${x.codigo} no se pudo armar: ${st.errores.join(" · ")}`);
        }
      } catch (e) {
        // 404 = el servidor se reinició y ya no lo tiene; otros errores (sin red): se reintenta luego
        if (/404|no encontrado/i.test(String((e as Error).message))) recordarInforme(null);
      } finally { ocupado = false; }
    };
    void revisar();
    const t = setInterval(revisar, 8000);
    document.addEventListener("visibilitychange", revisar);
    return () => { vivo = false; clearInterval(t); document.removeEventListener("visibilitychange", revisar); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const destinoResultados = (codigo: string) => {
    const ks = carpetasDe(codigo);
    if (ks.length) return `la carpeta «${ks.map((k) => k.nombre).join("», «")}» › ${codigo}${plat === "app" ? " (Documentos › Prospector RMI)" : " y en Descargas"}`;
    return `${plat === "app" ? "Documentos › Prospector RMI › Descargas" : "Descargas"}. Guarda la cuadrícula con ★ en una carpeta para tenerlo junto a ella.`;
  };
  const enCarpeta = useMemo(() => new Set(carpetas.flatMap((k) => k.celdas.map((g) => g.codigo))), [carpetas]);
  const concEnCarpeta = useMemo(() => new Set(carpetas.flatMap((k) => (k.concesiones ?? []).map((g) => g.clave))), [carpetas]);
  // la ficha guardada en las carpetas sigue a la concesión elegida cuando se vuelve a consultar («Actualizar», > 24 h)
  useEffect(() => {
    if (!concesion) return;
    const clave = codigoAnalisisConcesion(concesion);
    if (!carpetasRef.current.some((k) => (k.concesiones ?? []).some((g) => g.clave === clave && g.conc.consultado !== concesion.consultado))) return;
    guardarCarpetas((cs) => cs.map((k) => ({ ...k, concesiones: k.concesiones?.map((g) => (g.clave === clave ? { ...g, conc: concesion } : g)) })));
  }, [concesion]); // eslint-disable-line react-hooks/exhaustive-deps

  const km = (lat: number, lon: number) => distanciaKm(fabrica[0], fabrica[1], lat, lon);

  // ---- distancia POR CARRETERA fábrica → punto (OSRM · OpenStreetMap, vía backend /ruta).
  // Se guarda en el dispositivo (las vías cambian poco): no se vuelve a pedir la misma ruta.
  const claveRuta = (lat: number, lon: number) => `${fabrica[0].toFixed(4)},${fabrica[1].toFixed(4)}>${lat.toFixed(4)},${lon.toFixed(4)}`;
  const [rutas, setRutas] = useState<Record<string, Ruta | "cargando" | { error: string }>>(() => {
    try { return JSON.parse(localStorage.getItem("prospector-rmi:rutas3") || "{}"); } catch { return {}; }
  });
  const [verRuta, setVerRuta] = useState(false);      // panel de la ruta abierto
  const [modoRuta, setModoRuta] = useState(false);    // el próximo toque en el mapa = destino de la ruta
  // último destino de ruta trazado en cada cuadrícula (25/11/2026: el informe lo usa aunque se cierre el panel de ruta)
  const [destinosCelda, setDestinosCelda] = useState<Record<string, { lat: number; lon: number }>>(() => {
    try { return JSON.parse(localStorage.getItem("prospector-rmi:destino-celda") || "{}"); } catch { return {}; }
  });
  function recordarDestino(lat: number, lon: number) {
    const cod = celdaEn(lat, lon, "25K").codigo;
    setDestinosCelda((d) => {
      // al final = el más reciente: las láminas de una concesión o un petitorio toman el último trazado DENTRO de su área
      const n = { ...Object.fromEntries(Object.entries(d).filter(([k]) => k !== cod)), [cod]: { lat, lon } };
      try { localStorage.setItem("prospector-rmi:destino-celda", JSON.stringify(n)); } catch { /* sin almacenamiento */ }
      return n;
    });
  }
  async function calcularRuta(lat: number, lon: number, forzar = false) {
    const k = claveRuta(lat, lon);
    const ya = rutas[k];
    setVerRuta(true);
    if (!forzar && ya && ya !== "cargando" && !("error" in ya) && "bloques" in ya) { setDestino({ lat, lon }); recordarDestino(lat, lon); return; }
    setRutas((r) => ({ ...r, [k]: "cargando" }));
    try {
      const x = await api.ruta(fabrica, lat, lon);
      setRutas((r) => {
        const n = { ...r, [k]: x };
        // en el dispositivo: solo las rutas ya calculadas (las 150 más recientes)
        const listas = Object.entries(n).filter(([, v]) => v !== "cargando" && !("error" in v)).slice(-150);
        try { localStorage.setItem("prospector-rmi:rutas3", JSON.stringify(Object.fromEntries(listas))); } catch { /* lleno */ }
        return n;
      });
      setDestino({ lat, lon });
      recordarDestino(lat, lon);
    } catch (e) {
      setDestino({ lat, lon });
      setRutas((r) => ({ ...r, [k]: { error: (e as Error).message } }));
    }
  }
  /** «🚚 por carretera» → «🚚 164,6 km · 🔵 164,4 pista · 🟤 0,2 trocha · 🩷 1,7 a pie» (sin tiempos) */
  const botonRuta = (lat: number, lon: number) => {
    const r = rutas[claveRuta(lat, lon)];
    if (!r || (r !== "cargando" && "error" in r)) {
      return (
        <button className="enlace ruta-btn" onClick={(e) => { e.stopPropagation(); calcularRuta(lat, lon); }}
          title="Ruta desde la fábrica por tramos: pista asfaltada, trocha y a pie (OpenStreetMap)">
          <Truck size={13} /> {r ? "Reintentar ruta" : "Ruta por carretera"}
        </button>
      );
    }
    if (r === "cargando") return <span className="ruta-dato"><Truck size={13} /> Trazando la ruta…</span>;
    if (!("bloques" in r)) {   // ruta guardada con el formato anterior: se vuelve a pedir
      return <button className="enlace ruta-btn" onClick={(e) => { e.stopPropagation(); calcularRuta(lat, lon, true); }}><Truck size={13} /> Ruta por tramos</button>;
    }
    return (
      <span className="ruta-dato" onClick={(e) => { e.stopPropagation(); setDestino({ lat, lon }); setVerRuta(true); }}
        title="Ver la ruta en el mapa">
        <Truck size={13} /> <b>{r.km_total.toLocaleString("es-PE")} km</b>
        {(Object.keys(COLOR_TRAMO) as TipoTramo[]).filter((t) => r.resumen[t] >= 0.05).map((t) => (
          <span key={t} className="tramo-mini"> · <i style={{ background: COLOR_TRAMO[t] }} />{r.resumen[t].toLocaleString("es-PE")} {CORTO_TRAMO[t]}</span>
        ))}
      </span>
    );
  };
  // ---- BARRIDO DE REGIÓN: muchas cuadrículas de una vez (geología + áreas libres, sin Sentinel-2).
  // Cada cuadrícula terminada queda como análisis «Solo geología» guardado (abrirla es instantáneo).
  const [verBarrido, setVerBarrido] = useState(false);
  const [hojaBarrido, setHojaBarrido] = useState("");
  const [barridoCeldas, setBarridoCeldas] = useState<Celda[]>(() => {
    return leerBarrido(materiaGuardada()).celdas;
  });
  const [barridoRes, setBarridoRes] = useState<Record<string, FilaBarrido>>(() => {
    return leerBarrido(materiaGuardada()).res;
  });
  const [barridoTrabajo, setBarridoTrabajo] = useState<{ id: string; total: number; hechas: number; terminado: boolean; segundos: number } | null>(null);
  const sondeo = useRef<number | null>(null);
  useEffect(() => {
    try { localStorage.setItem(claveBarrido(materiaId), JSON.stringify({ celdas: barridoCeldas, res: barridoRes })); } catch { /* lleno */ }
  }, [barridoCeldas, barridoRes]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { if (sondeo.current) window.clearInterval(sondeo.current); }, []);

  /** Cuadrículas 1:25 000 con tierra de la vista actual o de una hoja (100K/50K) escrita. */
  function celdasDeRegion(modo: "vista" | "hoja"): Celda[] | string {
    let b: { sur: number; oeste: number; norte: number; este: number } | null = null;
    if (modo === "hoja") {
      const u = parsearUbicacion(hojaBarrido);
      if (!u) return "Escribe una hoja: 1:100 000 (27-k) o 1:50 000 (27k4).";
      b = u;
    } else {
      const v = mapaRef.current?.vistaComoPoligono();
      if (!v) return "El mapa aún no está listo.";
      b = { sur: Math.min(...v.map((x) => x[1])), norte: Math.max(...v.map((x) => x[1])),
            oeste: Math.min(...v.map((x) => x[0])), este: Math.max(...v.map((x) => x[0])) };
    }
    const e = 1e-6;
    const cs = celdasEnVista(b.sur + e, b.oeste + e, b.norte - e, b.este - e, "25K", 200);
    if (!cs.length) return "No hay cuadrículas con tierra en esa región.";
    if (cs.length > MAX_BARRIDO) return `Son ${cs.length} cuadrículas; el máximo por barrido es ${MAX_BARRIDO}: acerca el mapa o usa una hoja 1:100 000 (16).`;
    return cs;
  }

  async function iniciarBarrido(celdas: Celda[]) {
    if (sondeo.current) window.clearInterval(sondeo.current);
    try {
      const { id, total } = await api.barridoIniciar(celdas.map((c) => ({ codigo: c.codigo, sur: c.sur, oeste: c.oeste, norte: c.norte, este: c.este })), materiaId);
      setBarridoCeldas(celdas);
      setBarridoRes({});
      setBarridoTrabajo({ id, total, hechas: 0, terminado: false, segundos: 0 });
      let desde = 0;
      let ocupado = false;
      sondeo.current = window.setInterval(async () => {
        if (ocupado) return;
        ocupado = true;
        try {
          const e = await api.barridoEstado(id, desde);
          desde += e.resultados.length;
          const nuevos: Record<string, FilaBarrido> = {};
          for (const fila of e.resultados) {
            const { resultado, ...resumen } = fila;
            const c = celda25(fila.codigo);
            // queda como análisis guardado, salvo que ya hubiera uno (p. ej. con Sentinel-2): ese no se pisa
            if (fila.ok && resultado && c && !(await obtenerAnalisis(fila.codigo))) registrarCelda(c, resultado, null);
            nuevos[fila.codigo] = resumen;
          }
          if (e.resultados.length) setBarridoRes((r) => ({ ...r, ...nuevos }));
          setBarridoTrabajo({ id, total: e.total, hechas: e.hechas, terminado: e.terminado, segundos: e.segundos });
          if (e.terminado && sondeo.current) { window.clearInterval(sondeo.current); sondeo.current = null; }
        } catch (err) {
          setError(`Barrido: ${(err as Error).message}`);
          if (sondeo.current) { window.clearInterval(sondeo.current); sondeo.current = null; }
          setBarridoTrabajo((t) => (t ? { ...t, terminado: true } : t));
        } finally {
          ocupado = false;
        }
      }, 2000);
    } catch (e) {
      setError(`No se pudo iniciar el barrido: ${(e as Error).message}`);
    }
  }

  function cancelarBarrido() {
    if (barridoTrabajo && !barridoTrabajo.terminado) api.barridoCancelar(barridoTrabajo.id);
    if (sondeo.current) { window.clearInterval(sondeo.current); sondeo.current = null; }
    setBarridoTrabajo((t) => (t ? { ...t, terminado: true } : t));
  }

  const rankingBarrido = useMemo(() => Object.values(barridoRes)
    .filter((f) => f.ok && f.puntaje != null)
    .sort((a, b) => (b.puntaje ?? 0) - (a.puntaje ?? 0)), [barridoRes]);
  const puestoBarrido = useMemo(() => new Map(rankingBarrido.map((f, i) => [f.codigo, i + 1])), [rankingBarrido]);
  const barridoMapa = useMemo(() => barridoCeldas.map((c) => ({
    codigo: c.codigo, sur: c.sur, oeste: c.oeste, norte: c.norte, este: c.este,
    puntaje: barridoRes[c.codigo]?.ok ? barridoRes[c.codigo].puntaje ?? 0 : null,
    puesto: puestoBarrido.get(c.codigo) ?? null,
  })), [barridoCeldas, barridoRes, puestoBarrido]);

  // ---- TONELAJE por zona y CURVAS DE NIVEL de la cuadrícula (Copernicus DEM 30 m)
  const [tonelajes, setTonelajes] = useState<Record<string, Tonelaje | "cargando" | { error: string }>>({});
  const [paramTon, setParamTon] = useState<Record<string, { potencia_manto?: string; densidad?: string }>>({});
  const claveTon = (a: Afloramiento) => `${celdaArea?.codigo ?? ""}|${a.id}`;
  async function calcularTonelaje(a: Afloramiento) {
    const k = claveTon(a);
    const p = paramTon[k] ?? {};
    const num = (s?: string) => (s && Number(s.replace(",", ".")) > 0 ? Number(s.replace(",", ".")) : undefined);
    setTonelajes((t) => ({ ...t, [k]: "cargando" }));
    try {
      const x = await api.tonelaje(a, { libre: res?.libres?.geometria, potencia_manto: num(p.potencia_manto), densidad: num(p.densidad) });
      setTonelajes((t) => ({ ...t, [k]: x }));
    } catch (e) {
      setTonelajes((t) => ({ ...t, [k]: { error: (e as Error).message } }));
    }
  }
  const [curvas, setCurvas] = useState<Curvas | "cargando" | null>(null);
  const [curvasDe, setCurvasDe] = useState<string | null>(null);
  async function alternarCurvas() {
    if (curvas && curvasDe === celdaArea?.codigo) { setCurvas(null); setCurvasDe(null); return; }
    if (!celdaArea) return;
    setCurvas("cargando"); setCurvasDe(celdaArea.codigo);
    try {
      setCurvas(await api.curvas(celdaArea));
    } catch (e) {
      setCurvas(null); setCurvasDe(null);
      setError(`Curvas de nivel: ${(e as Error).message}`);
    }
  }
  // al cambiar de cuadrícula, las curvas de la anterior se quitan
  useEffect(() => { if (curvasDe && curvasDe !== celdaArea?.codigo) { setCurvas(null); setCurvasDe(null); } }, [celdaArea?.codigo]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- análisis guardados en este dispositivo (IndexedDB): sobreviven a cerrar la app
  const [guardados, setGuardados] = useState<Set<string>>(new Set());
  const [espacioMB, setEspacioMB] = useState<number | null>(null);
  useEffect(() => {
    migracionClases.then(() => codigosConAnalisis()).then((cs) => setGuardados(new Set(cs)));
    espacioUsadoMB().then(setEspacioMB);
  }, []);

  /** Guarda el análisis en memoria y en el dispositivo. */
  function recordar(codigo: string, r: ResultadoBusqueda, s: ResultadoSentinel | null) {
    cacheCeldas.current.set(codigo, { res: r, s2: s });
    guardarAnalisis(codigo, { res: r, s2: s, guardado: new Date().toISOString() }).then((ok) => {
      if (ok) {
        setGuardados((g) => new Set(g).add(codigo));
        espacioUsadoMB().then(setEspacioMB);
      } else {
        setAviso("No queda espacio en este navegador para guardar el análisis: solo durará esta sesión.");
      }
    });
  }

  /** Análisis de la cuadrícula: de la memoria o, si se cerró la app, del dispositivo. */
  async function obtenerAnalisis(codigo: string) {
    const enMemoria = cacheCeldas.current.get(codigo);
    if (enMemoria) return enMemoria;
    await migracionClases;
    const g = await leerAnalisis<ResultadoBusqueda, ResultadoSentinel>(codigo);
    if (!g) return undefined;
    // análisis guardados antes del 24/11/2026: se quitan las capas que ya no se usan (pureza, prioridad combinada)
    const a = { res: g.res, s2: g.s2 ? sinCapasViejas(g.s2) : g.s2 };
    // dolomita / feldespatos guardados antes del 09/12/2026 no traen la lectura de aptitud de cada zona: se pide al
    // servidor (solo texto, sin GEOCATMIN ni créditos) y se guarda; sin conexión queda para la próxima vez
    if (a.res && MATERIAS_CON_RANKING.includes(a.res.material) && a.res.afloramientos.some((z) => z.lectura === undefined)) {
      try {
        const lect = await lecturasZonas(a.res.material, a.res.afloramientos);
        a.res = { ...a.res, afloramientos: a.res.afloramientos.map((z) => (z.id in lect ? { ...z, lectura: lect[z.id] ?? null } : z)) };
        guardarAnalisis(codigo, { res: a.res, s2: g.s2, guardado: g.guardado }).catch(() => undefined);
      } catch { /* sin servidor: se completa la próxima vez */ }
    }
    cacheCeldas.current.set(codigo, a);
    return a;
  }

  async function olvidarAnalisis(codigo: string) {
    cacheCeldas.current.delete(codigo);
    await borrarAnalisis(codigo);
    setGuardados((g) => { const n = new Set(g); n.delete(codigo); return n; });
    espacioUsadoMB().then(setEspacioMB);
  }

  function registrarCelda(c: Celda, r: ResultadoBusqueda, s: ResultadoSentinel | null) {
    recordar(c.codigo, r, s);
    if (c.escala === "CONC") {   // las concesiones no van a «Mis cuadrículas»; si está en una carpeta, se actualiza lo recopilado
      const datos = datosDeAnalisis(r, s);
      guardarCarpetas((cs) => (cs.some((k) => (k.concesiones ?? []).some((g) => g.clave === c.codigo))
        ? cs.map((k) => ({ ...k, concesiones: k.concesiones?.map((g) => (g.clave === c.codigo ? { ...g, datos } : g)) }))
        : cs));
      return;
    }
    const resumen: ResumenCelda = {
      codigo: c.codigo, fecha: new Date().toISOString(),
      A: r.resumen.clase_A, B: r.resumen.clase_B, C: r.resumen.clase_C,
      haAB: Math.round(r.afloramientos.filter((a) => a.clase !== "C").reduce((t, a) => t + a.area_ha, 0)),
      // la Prioridad libre se calcula después (en el navegador) y la completa el efecto de prioLibre
      haLibre: historialPorCodigo.get(c.codigo)?.haLibre ?? null, haNeg: historialPorCodigo.get(c.codigo)?.haNeg ?? null,
      sentinel: !!s,
      formaciones: [...new Set(r.afloramientos.flatMap((a) => a.formaciones ?? []))],
    };
    setHistorial((h) => {
      const nuevo = [resumen, ...h.filter((x) => x.codigo !== c.codigo)].slice(0, 300);
      try { localStorage.setItem(claveHistorial(materiaId), JSON.stringify(nuevo)); } catch { /* sin almacenamiento */ }
      return nuevo;
    });
    // si la cuadrícula está en alguna carpeta, se actualiza lo recopilado. Se mira el estado
    // ACTUAL de las carpetas (no el del inicio del análisis): el usuario puede haberla guardado
    // con ★ mientras el análisis seguía en curso.
    const datos = datosDeAnalisis(r, s);
    guardarCarpetas((cs) => (cs.some((k) => k.celdas.some((g) => g.codigo === c.codigo))
      ? cs.map((k) => ({ ...k, celdas: k.celdas.map((g) => (g.codigo === c.codigo ? { ...g, datos } : g)) }))
      : cs));
  }

  function borrarHistorial() {
    setHistorial([]);
    cacheCeldas.current.clear();
    try { localStorage.removeItem(claveHistorial(materiaId)); } catch { /* sin almacenamiento */ }
  }

  // marcas del mapa: analizadas (✓ resumen) y guardadas en carpeta (★)
  const marcasAnalizadas: MarcaCelda[] = useMemo(() => {
    const marcas: MarcaCelda[] = historial.map((h) => ({
      codigo: h.codigo,
      clase: h.A ? "A" : h.B ? "B" : h.C ? "C" : null,
      etiqueta: `${enCarpeta.has(h.codigo) ? "★" : "✓"} ${etiquetaResumen(h)}`,
    }));
    const vistos = new Set(historial.map((h) => h.codigo));
    for (const codigo of enCarpeta) if (!vistos.has(codigo)) marcas.push({ codigo, clase: null, etiqueta: "★ sin analizar" });
    return marcas;
  }, [historial, enCarpeta]);

  const historialPorCodigo = useMemo(() => new Map(historial.map((h) => [h.codigo, h])), [historial]);

  /** Cambia la materia prima: cada una con sus análisis, analizadas, barrido y catálogo. */
  function cambiarMateria(id: string) {
    if (id === materiaId) return;
    usarMateria(id);
    usarMateriaCortes(id);
    try { localStorage.setItem(CLAVE_MATERIA, id); } catch { /* sin almacenamiento */ }
    setMateriaId(id);
    cacheCeldas.current.clear();
    setRes(null); setS2(null); setArea(null); setCeldaArea(null); setCeldaSel(null); setFase("inicio");
    setFormacionSel(null); setHojasForm(null);
    setHistorial(leerHistorial(id));
    const b = leerBarrido(id);
    setBarridoCeldas(b.celdas); setBarridoRes(b.res);
    codigosConAnalisis().then((cs) => setGuardados(new Set(cs)));
    setFormaciones([]);
    api.formaciones(id).then(setFormaciones).catch(() => { /* se reintenta al abrir el catálogo */ });
    setCapas((c) => ({ ...c, geo50_si: true, geo100_si: false }));
    if (id !== SILICE) { setVerSuper(false); setSuperUnidad(null); }   // supermaduras = solo sílice
  }

  async function elegirFormacion(f: Formacion | null) {
    setFormacionSel(f);
    setHojasForm(null);
    setResaltado(null);
    if (!f) {
      setCapas((c) => ({ ...c, geo50_si: true }));
      return;
    }
    // se ve SOLO la formación elegida (la capa silícea general se apaga)
    setCapas((c) => ({ ...c, geo50_si: false, geo100_si: false, geo50: false, geo100: false }));
    if (f.nota) setAviso(f.nota);
    setCargandoHojas(true);
    try {
      setHojasForm(await (f.id.startsWith("texto:") ? api.hojasTexto(f.id.slice(6)) : api.hojasFormacion(f.id, materiaId)));
    } catch (e) {
      setError(`No se pudieron cargar las hojas de ${f.nombre}: ${(e as Error).message}`);
    } finally {
      setCargandoHojas(false);
    }
  }

  function irAHoja(codigo: string) {
    const h = hoja50(codigo);
    if (!h) return;
    setVerCatalogo(false);
    mapaRef.current?.encuadrar(celdaComoPoligono(h));
  }

  // hojas de la formación: de la más cercana a la más lejana de la fábrica
  const hojasOrdenadas = useMemo(() => (hojasForm ?? [])
    .map((h) => {
      const c = hoja50(h.hoja);
      return { ...h, celda: c, km: c ? distanciaKm(fabrica[0], fabrica[1], (c.norte + c.sur) / 2, (c.oeste + c.este) / 2) : Infinity };
    })
    .sort((a, b) => a.km - b.km), [hojasForm, fabrica]);


  useEffect(() => {
    // las materias primas propias se guardan también en el dispositivo: el servidor de internet las pierde al reiniciarse
    (async () => {
      let lista = await api.materiales();
      if (await reponerPropias(lista).catch(() => false)) lista = await api.materiales();
      setMateriales(lista);
      if (!lista.some((m) => m.id === materiaId)) {
        setError("La materia prima que tenías elegida ya no está en el servidor (el servidor de internet borra sus archivos al reiniciarse): se volvió a la arena silícea. Vuelve a crearla con el editor de materias primas (botón del matraz, junto al buscador); desde ahora queda guardada también en este dispositivo y se repone sola.");
        cambiarMateria(SILICE);
      }
    })().catch(() => { /* respaldo local */ });
    const alVolver = () => { if (document.visibilityState === "visible") reponerPropias().catch(() => { /* sin conexión */ }); };
    document.addEventListener("visibilitychange", alVolver);
    api.formaciones(materiaId).then(setFormaciones).catch(() => { /* se reintenta al abrir el catálogo */ });
    api.hojas100().then(setHojas100).catch(() => { /* el buscador igual acepta códigos */ });
    return () => document.removeEventListener("visibilitychange", alVolver);
  }, []);

  useEffect(() => {
    if (!aviso) return;
    const t = setTimeout(() => setAviso(null), 3500);
    return () => clearTimeout(t);
  }, [aviso]);

  // ---- buscador universal: cuadrángulos (código o nombre de hoja) y geología (formación, roca)
  type Sugerencia = { clave: string; icono: string; titulo: string; sub: string; accion: () => void };

  function irAUbicacion(u: Ubicacion) {
    setSugerir(false);
    setTexto(u.codigo);
    setVerCatalogo(false);
    mapaRef.current?.encuadrar([[u.oeste, u.sur], [u.este, u.sur], [u.este, u.norte], [u.oeste, u.norte]]);
    if (u.nivel === "25K") {
      const c = celda25(u.codigo);
      setResaltado(null);
      if (c && tieneTierra(c)) setCeldaSel(c);
      else { setCeldaSel(null); setAviso(`${u.codigo} es solo mar o está fuera del Perú.`); }
    } else {
      setCeldaSel(null);
      setResaltado(u);
      setAviso(u.nota ?? `Hoja ${u.nivel === "100K" ? "1:100 000" : "1:50 000"} ${u.codigo}: toca una de sus cuadrículas para analizarla.`);
    }
  }

  async function filtrarPorTexto(t: string) {
    setSugerir(false);
    try {
      const f = await api.filtroTexto(t);
      setTexto(f.nombre.replace(/[«»]/g, ""));
      await elegirFormacion(f);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  // ---- concesión elegida: guardar, buscar mientras se escribe, elegir y mantener al día con INGEMMET
  useEffect(() => {
    try {
      if (concesion) localStorage.setItem(CLAVE_CONCESION, JSON.stringify(concesion));
      else localStorage.removeItem(CLAVE_CONCESION);
    } catch { /* sin almacenamiento */ }
  }, [concesion]);

  async function actualizarConcesion(solo_vieja = false) {
    const c = concesionGuardada();
    if (!c || c.manual) return;              // la ingresada por coordenadas no está en el catastro
    if (solo_vieja && Date.now() - new Date(c.consultado.replace(" ", "T")).getTime() < 24 * 3600e3) return;
    setActConc(true);
    try {
      const n = await api.concesion(c.codigo);
      setConcesion((x) => (x?.codigo === n.codigo ? n : x));
      if (!solo_vieja) setAviso(`${n.nombre}: al día con el catastro de INGEMMET.`);
    } catch {
      if (!solo_vieja) setAviso("No se pudo actualizar la concesión: INGEMMET no respondió.");
    }
    setActConc(false);
  }
  useEffect(() => { actualizarConcesion(true); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  // ---- GEOLOGÍA DE LA CONCESIÓN (18/12/2026, pedido del usuario: «% de cada geología y cuánto abarca en km² o
  // ha»): GET /concesiones/{código}/geologia con la materia prima activa; se calcula al abrir el panel de la
  // concesión y se pinta en el mapa (un color por unidad) mientras el panel está abierto.
  const [geoConc, setGeoConc] = useState<{ clave: string; estado: "cargando" | "ok" | "error"; datos?: GeologiaConcesion; error?: string } | null>(null);
  const claveGeoConc = concesion ? `${concesion.codigo}|${materiaId}|${concesion.consultado}` : "";
  function calcularGeoConc() {
    if (!concesion) return;
    const clave = claveGeoConc;
    setGeoConc({ clave, estado: "cargando" });
    (concesion.manual ? api.concesionGeologiaPoligono(concesion, materiaId) : api.concesionGeologia(concesion.codigo, materiaId))
      .then((d) => setGeoConc((v) => (v?.clave === clave ? { clave, estado: "ok", datos: d } : v)))
      .catch((e) => setGeoConc((v) => (v?.clave === clave ? { clave, estado: "error", error: (e as Error).message } : v)));
  }
  useEffect(() => {
    if (verConc && concesion && geoConc?.clave !== claveGeoConc) calcularGeoConc();
  }, [verConc, claveGeoConc]); // eslint-disable-line react-hooks/exhaustive-deps
  const geoConcVigente = geoConc && geoConc.clave === claveGeoConc ? geoConc : null;
  const geoConcMapa = useMemo(() => (verConc && geoConcVigente?.datos
    ? geoConcVigente.datos.unidades.map((u, i) => ({ color: colorUnidad(i), unidad: u.unidad, simbolo: u.simbolo, ha: u.ha, pct: u.pct, geometria: u.geometria }))
    : null), [verConc, geoConcVigente]);

  async function elegirConcesion(codigo: string, abrirFicha = true) {
    setSugerir(false);
    setTexto("");
    setAviso(`Consultando la concesión ${codigo} en el catastro de INGEMMET…`);
    try {
      const c = await api.concesion(codigo);
      setConcesion(c);
      if (abrirFicha) setVerConc(true);   // desde el panel del Punto no: taparía el panel
      encuadrarConcesion(c);
      setAviso(`${c.nombre}: ${c.celdas.length === 1 ? `cae en ${c.celdas[0].codigo}` : `toca ${c.celdas.map((x) => x.codigo).join(", ")}`}.`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function encuadrarConcesion(c: ConcesionElegida) {
    const [o, s_, e, n] = c.bbox;
    mapaRef.current?.encuadrar([[o, s_], [e, s_], [e, n], [o, n]]);
  }

  /** todos los derechos de un titular: lista en el panel de la concesión y sus bordes en el mapa (28/12/2026) */
  async function verTitular(nombre: string) {
    setSugerir(false);
    setTexto("");
    setTitular({ nombre, estado: "cargando" });
    setVerConc(true);
    try {
      const d = await api.concesionesTitular(nombre);
      setTitular((t) => (t?.nombre === nombre ? { nombre: d.titular || nombre, estado: "ok", datos: d } : t));
      if (d.bbox) {
        const [o, s_, e, n] = d.bbox;
        mapaRef.current?.encuadrar([[o, s_], [e, s_], [e, n], [o, n]]);
      }
      setAviso(d.total ? `${d.titular}: ${d.total} derecho${d.total === 1 ? "" : "s"} minero${d.total === 1 ? "" : "s"}, ${d.resumen.vigentes} vigente${d.resumen.vigentes === 1 ? "" : "s"}.`
        : `No se hallaron derechos mineros a nombre de ${nombre}.`);
    } catch (e) {
      setTitular((t) => (t?.nombre === nombre ? { nombre, estado: "error", error: (e as Error).message } : t));
    }
  }
  /** tocar en el mapa un derecho del titular = elegirlo (salvo en los modos que usan el toque) */
  function elegirDeTitular(codigo: string) {
    if (modoPunto || modoMedir || modoRuta || trazandoPerfil || eligiendoC100) return;
    void elegirConcesion(codigo);
  }

  useEffect(() => {
    const q = texto.trim();
    if (!sugerir || q.length < 3 || parsearUbicacion(q) || parsearCoordenadas(q)) { setConcSug({ q: "", lista: [], cargando: false }); return; }
    setConcSug((v) => ({ ...v, q, cargando: true }));
    const t = setTimeout(() => {
      api.concesionesBuscar(q)
        .then((r) => setConcSug((v) => (v.q === q ? { q, lista: r.resultados, cargando: false } : v)))
        .catch((e) => setConcSug((v) => (v.q === q ? { q, lista: [], cargando: false, error: (e as Error).message } : v)));
    }, 450);
    return () => clearTimeout(t);
  }, [texto, sugerir]);

  // TITULARES (28/12/2026): mismas reglas que las concesiones (un código no se busca como titular)
  useEffect(() => {
    const q = texto.trim();
    if (!sugerir || q.length < 3 || parsearUbicacion(q) || parsearCoordenadas(q) || /^[\d\s-]+$/.test(q)) { setTitSug({ q: "", lista: [], parcial: false, cargando: false }); return; }
    setTitSug((v) => ({ ...v, q, cargando: true }));
    const t = setTimeout(() => {
      api.titularesBuscar(q)
        .then((r) => setTitSug((v) => (v.q === q ? { q, lista: r.titulares, parcial: r.parcial, cargando: false } : v)))
        .catch(() => setTitSug((v) => (v.q === q ? { q, lista: [], parcial: false, cargando: false } : v)));
    }, 450);
    return () => clearTimeout(t);
  }, [texto, sugerir]);

  // LUGARES (13/12/2026, pedido del usuario: «poner ciudad, caserío, etc. en el buscador»)
  useEffect(() => {
    const q = texto.trim();
    if (!sugerir || q.length < 3 || parsearUbicacion(q) || parsearCoordenadas(q) || /^[\d\s-]+$/.test(q)) { setLugSug({ q: "", lista: [], cargando: false }); return; }
    setLugSug((v) => ({ ...v, q, cargando: true }));
    const t = setTimeout(() => {
      api.lugares(q, fabrica)
        .then((r) => setLugSug((v) => (v.q === q ? { q, lista: r.resultados, cargando: false } : v)))
        .catch(() => setLugSug((v) => (v.q === q ? { q, lista: [], cargando: false } : v)));
    }, 450);
    return () => clearTimeout(t);
  }, [texto, sugerir]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- PUNTO POR COORDENADAS (16/12/2026, pedido del usuario: «coordenadas de latitud y longitud para ubicar el
  // punto que yo deseo, o que esté cercano al punto de concesión»): la caja acepta grados decimales, GMS y UTM; el
  // punto se marca, se elige su cuadrícula y el panel dice en qué derecho minero cae o cuáles hay a ≤ 2 km (en vivo).
  const [punto, setPunto] = useState<(PuntoEscrito & { texto: string }) | null>(null);
  const [puntoConc, setPuntoConc] = useState<{ clave: string; estado: "cargando" | "ok" | "error"; lista: ConcesionCerca[]; error?: string } | null>(null);
  const [puntoKm, setPuntoKm] = useState(2);
  // MARCAR PUNTO (18/12/2026, pedido del usuario: «un botón para señalar el punto y que genere un enlace de Maps
  // para ir directo desde donde estoy, para copiarlo y pegarlo»): el próximo toque/clic en el mapa = el punto.
  const [modoPunto, setModoPunto] = useState(false);
  // puntos de campo guardados (20/12/2026): se guardan sin internet y se analizan después
  const misPuntos = usePuntosGuardados();
  const [verPuntos, setVerPuntos] = useState(false);
  // RECORRIDO DE CAMPO (02/01/2027): el panel se abre y se cierra; la grabación sigue aunque el panel esté cerrado
  const [verRec, setVerRec] = useState(false);
  const [estadoRec, setEstadoRec] = useState<EstadoRec>(null);
  const [leyendoGps, setLeyendoGps] = useState(false);
  async function guardarPuntoAqui() {
    setLeyendoGps(true);
    try {
      const pos = await leerGps();
      const n = misPuntos.agregar({ lat: pos.coords.latitude, lon: pos.coords.longitude, prec: pos.coords.accuracy,
        alt: pos.coords.altitude, origen: "gps" });
      setUbicacion([n.lat, n.lon]);
      setAviso(`Punto guardado: ${n.lat.toFixed(6)}, ${n.lon.toFixed(6)} (±${Math.round(pos.coords.accuracy)} m)${enLinea ? "" : " · sin internet: analízalo cuando tengas señal"}.`);
      setVerPuntos(true);
    } catch (e) {
      if (ubicacion) {
        misPuntos.agregar({ lat: ubicacion[0], lon: ubicacion[1], origen: "gps", nota: "última ubicación conocida (el GPS no respondió)" });
        setAviso(`${(e as Error).message} Se guardó tu última ubicación conocida.`);
        setVerPuntos(true);
      } else setAviso((e as Error).message);
    }
    setLeyendoGps(false);
  }
  function irAPuntoGuardado(x: PuntoGuardado) {
    setVerPuntos(false);
    irACoordenada({ lat: x.lat, lon: x.lon } as PuntoEscrito, `${x.lat.toFixed(6)}, ${x.lon.toFixed(6)}`);
  }
  function analizarPuntoGuardado(x: PuntoGuardado) {
    irAPuntoGuardado(x);
    const c = celdaEn(x.lat, x.lon, "25K");
    if (!c || !tieneTierra(c)) { setAviso("El punto está fuera de las cuadrículas del Perú."); return; }
    misPuntos.cambiar(x.id, { analizado: new Date().toISOString() });
    void analizarCelda(c, true);
  }
  const [ver3d, setVer3d] = useState(false);
  // MEDIR (19/12/2026, pedido del usuario: «medir la distancia desde el punto que yo deseo hasta una carretera cercana»)
  const [modoMedir, setModoMedir] = useState(false);
  const [medida, setMedida] = useState<{ lat: number; lon: number; estado: "cargando" | "ok" | "error"; vias: ViaCercana[]; error?: string } | null>(null);
  // para el mapa: objetos FIJOS mientras no cambien (uno nuevo en cada dibujo de la app borraba y repintaba la capa)
  const medicionMapa = useMemo(() => (medida?.estado === "ok" ? { lat: medida.lat, lon: medida.lon, vias: medida.vias }
    : medida ? { lat: medida.lat, lon: medida.lon, vias: [] } : null), [medida]);
  const concesionesMapa = useMemo(() => (concesion ? [concesion] : undefined), [concesion]);
  // PERFIL GEOLÓGICO A–A' (28/12/2026, pedido del usuario: «en la zona de petitorio o concesión… en base al perfil que yo
  // desee»): una línea por área (la concesión elegida o «libre»), guardada en el dispositivo con sus ajustes
  const [verPerfil, setVerPerfil] = useState(false);
  const [trazandoPerfil, setTrazandoPerfil] = useState<"A" | "B" | null>(null);
  const clavePerfil = concesion ? `c:${concesion.codigo}` : "libre";
  const [perfilPuntos, setPerfilPuntos] = useState<number[][]>(() => perfilGuardado(clavePerfil)?.linea ?? []);
  const [ajustesPerfil, setAjustesPerfil] = useState<AjustesPerfil>(() => perfilGuardado(clavePerfil)?.ajustes ?? AJUSTES_PERFIL);
  const [perfilDatos, setPerfilDatos] = useState<DatosPerfil | null>(null);
  const clavePerfilAntes = useRef(clavePerfil);
  useEffect(() => {        // otra concesión: su línea guardada (o ninguna)
    if (clavePerfilAntes.current === clavePerfil) return;
    clavePerfilAntes.current = clavePerfil;
    const g = perfilGuardado(clavePerfil);
    setPerfilPuntos(g?.linea ?? []);
    setAjustesPerfil(g?.ajustes ?? AJUSTES_PERFIL);
    setPerfilDatos(null);
    setTrazandoPerfil(null);
  }, [clavePerfil]);
  useEffect(() => {
    if (perfilPuntos.length === 2) guardarPerfil(clavePerfilAntes.current, perfilPuntos, ajustesPerfil);
  }, [perfilPuntos, ajustesPerfil]);
  /** toque en el mapa mientras se traza: primero A, luego A' (y se arma el corte) */
  function puntoPerfil(lat: number, lon: number) {
    if (trazandoPerfil === "A") {
      setPerfilPuntos([[lon, lat]]);
      setPerfilDatos(null);
      setTrazandoPerfil("B");
      return;
    }
    setPerfilPuntos((ps) => (ps.length ? [ps[0], [lon, lat]] : [[lon, lat]]));
    setTrazandoPerfil(null);
    setVerPerfil(true);
  }
  function cancelarTrazoPerfil() {
    setTrazandoPerfil(null);
    setPerfilPuntos((ps) => (ps.length === 2 ? ps : perfilGuardado(clavePerfil)?.linea ?? []));
  }
  function abrirPerfil(forzar = false) {
    if (verPerfil && !forzar) { setVerPerfil(false); setTrazandoPerfil(null); return; }
    setVerPerfil(true);
    setVerConc(false); setVerRanking(false); setVerSuper(false); setVerBiblio(false); setVerFuentes(false); setVerVig(false); setVerResp(false);
    setVerBarrido(false); setVerPetitorio(false);
    setModoMedir(false); setMedida(null); setModoPunto(false); setModoRuta(false);
  }
  // en el mapa solo con el panel abierto o mientras se traza (objeto FIJO mientras no cambie)
  const perfilMapa = useMemo(() => ((verPerfil || trazandoPerfil) && perfilPuntos.length ? {
    puntos: perfilPuntos, corredor: ajustesPerfil.corredor,
    medidas: (perfilDatos?.medidas ?? []).map((m) => ({ n: m.n, lat: m.lat, lon: m.lon, origen: m.origen,
      texto: `${String(Math.round(m.rumbo) % 360).padStart(3, "0")}°/${m.buz}° ${m.dir} · ${m.unidad || "—"}${m.origen === "misma" ? " (misma unidad, otro punto)" : ""}` })),
  } : null), [verPerfil, trazandoPerfil, perfilPuntos, ajustesPerfil.corredor, perfilDatos]);
  function medirEn(lat: number, lon: number) {
    setMedida({ lat, lon, estado: "cargando", vias: [] });
    api.viaCercana(lat, lon)
      .then((r) => setMedida((m) => (m && m.lat === lat && m.lon === lon ? { ...m, estado: "ok", vias: r.vias } : m)))
      .catch((e) => setMedida((m) => (m && m.lat === lat && m.lon === lon ? { ...m, estado: "error", error: (e as Error).message } : m)));
  }
  // km por carretera y tiempo (18/12/2026, pedido del usuario): de MI ubicación (GPS) al punto y del punto a la planta
  type EstDist = { estado: "cargando" } | { estado: "ok"; d: DistanciaCarretera } | { estado: "error"; texto: string };
  const [distPunto, setDistPunto] = useState<{ clave: string; yo: EstDist; planta: EstDist } | null>(null);
  function marcarPuntoMapa(lat: number, lon: number) {
    setModoPunto(false);
    setVerRuta(false);
    const u = utm(lat, lon);
    setPunto({ lat, lon, texto: "" } as PuntoEscrito & { texto: string });
    mapaRef.current?.marcarLugar({ lat, lon, nombre: "Punto", sub: `${gms(lat, true)} · ${gms(lon, false)} · UTM ${u.zona} S` });
  }
  function irACoordenada(p: PuntoEscrito, texto: string) {
    setSugerir(false);
    setTexto(texto);
    setVerCatalogo(false);
    setPunto({ ...p, texto });
    const u = utm(p.lat, p.lon);
    mapaRef.current?.marcarLugar({ lat: p.lat, lon: p.lon, nombre: "Punto", sub: `${gms(p.lat, true)} · ${gms(p.lon, false)} · UTM ${u.zona} S` });
    mapaRef.current?.irAPunto(p.lat, p.lon, 15);
    const c = celdaEn(p.lat, p.lon, "25K");
    setResaltado(null);
    if (c && tieneTierra(c)) setCeldaSel(c);
  }
  useEffect(() => {
    if (!punto) { setPuntoConc(null); return; }
    const clave = `${punto.lat.toFixed(6)},${punto.lon.toFixed(6)},${puntoKm}`;
    setPuntoConc({ clave, estado: "cargando", lista: [] });
    let vivo = true;
    api.concesionesCerca(punto.lat, punto.lon, puntoKm)
      .then((r) => { if (vivo) setPuntoConc({ clave, estado: "ok", lista: r.concesiones }); })
      .catch((e) => { if (vivo) setPuntoConc({ clave, estado: "error", lista: [], error: (e as Error).message }); });
    return () => { vivo = false; };
  }, [punto, puntoKm]);
  useEffect(() => {
    if (!punto) { setDistPunto(null); return; }
    const clave = `${punto.lat.toFixed(6)},${punto.lon.toFixed(6)}`;
    let vivo = true;
    const poner = (k: "yo" | "planta", v: EstDist) => { if (vivo) setDistPunto((d) => (d && d.clave === clave ? { ...d, [k]: v } : d)); };
    setDistPunto({ clave, yo: { estado: "cargando" }, planta: { estado: "cargando" } });
    api.distancia(punto.lat, punto.lon, fabrica[0], fabrica[1])
      .then((d) => poner("planta", { estado: "ok", d }))
      .catch((e) => poner("planta", { estado: "error", texto: (e as Error).message }));
    const desde = (la: number, lo: number) => api.distancia(la, lo, punto.lat, punto.lon)
      .then((d) => poner("yo", { estado: "ok", d }))
      .catch((e) => poner("yo", { estado: "error", texto: (e as Error).message }));
    if (!navigator.geolocation) poner("yo", { estado: "error", texto: "el dispositivo no da la ubicación" });
    else navigator.geolocation.getCurrentPosition(
      (p) => { setUbicacion([p.coords.latitude, p.coords.longitude]); void desde(p.coords.latitude, p.coords.longitude); },
      () => { if (ubicacion) void desde(ubicacion[0], ubicacion[1]); else poner("yo", { estado: "error", texto: "activa el GPS / permite la ubicación" }); },
      { enableHighAccuracy: false, timeout: 15000, maximumAge: 120000 },
    );
    return () => { vivo = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [punto]);

  function irALugar(l: LugarBuscado) {
    setSugerir(false);
    setTexto(l.nombre);
    setVerCatalogo(false);
    const sub = [l.tipo, l.provincia && l.provincia !== "—" ? l.provincia : null, l.departamento && l.departamento !== "—" ? l.departamento : null].filter(Boolean).join(" · ");
    mapaRef.current?.marcarLugar({ lat: l.lat, lon: l.lon, nombre: l.nombre, sub });
    mapaRef.current?.irAPunto(l.lat, l.lon, 13);
    const c = celdaEn(l.lat, l.lon, "25K");
    setResaltado(null);
    if (c && tieneTierra(c)) setCeldaSel(c);
    setAviso(`${l.nombre} (${sub}) cae en la cuadrícula ${c.codigo}${l.km_planta != null ? ` · ${formatoKm(l.km_planta)} en línea recta de la planta` : ""}.`);
  }

  const sugerencias: Sugerencia[] = useMemo(() => {
    const q = texto.trim();
    if (!q) return [];
    const out: Sugerencia[] = [];
    const pc = parsearCoordenadas(q);
    if (pc) {
      const uu = utm(pc.lat, pc.lon);
      const cc = celdaEn(pc.lat, pc.lon, "25K");
      out.push({ clave: "p:coord", icono: "📍", titulo: `Ir al punto ${pc.lat.toFixed(5)}, ${pc.lon.toFixed(5)}`,
        sub: `${gms(pc.lat, true)} · ${gms(pc.lon, false)} · UTM ${uu.zona} S E ${Math.round(uu.este)} N ${Math.round(uu.norte)} · cuadrícula ${cc.codigo}${pc.supuesto ? ` · ${pc.supuesto}` : ""}`,
        accion: () => irACoordenada(pc, q) });
      return out;
    }
    const u = parsearUbicacion(q);
    if (u) {
      const nombre100 = hojas100.find((h) => h.codigo === (u.nivel === "100K" ? u.codigo : `${u.codigo.match(/^\d+/)?.[0]}-${u.codigo.match(/^\d+([a-zñ])/)?.[1]}`))?.nombre;
      out.push({ clave: `u:${u.codigo}`, icono: "📍", titulo: `Ir a ${u.codigo}`,
        sub: `${u.nivel === "25K" ? "Cuadrícula 1:25 000" : u.nivel === "50K" ? "Hoja 1:50 000" : "Hoja 1:100 000"}${nombre100 ? ` · ${nombre100}` : ""}`,
        accion: () => irAUbicacion(u) });
    }
    const qs = sinTildes(q);
    if (qs.length >= 3) {
      for (const h of hojas100.filter((h) => sinTildes(h.nombre).includes(qs)).slice(0, 4)) {
        const uh = parsearUbicacion(h.codigo);
        if (uh) out.push({ clave: `h:${h.codigo}`, icono: "📍", titulo: `${h.nombre} (${h.codigo})`, sub: "Hoja 1:100 000", accion: () => irAUbicacion(uh) });
      }
      for (const f of formaciones.filter((f) => sinTildes(f.nombre).includes(qs)).slice(0, 4)) {
        out.push({ clave: `f:${f.id}`, icono: "🪨", titulo: f.nombre, sub: `Mostrar solo esto en el mapa · ${f.region}`,
          accion: () => { setSugerir(false); setTexto(f.nombre); elegirFormacion(f); } });
      }
      if (!u && !/^[\d\s-]+$/.test(q)) {     // un código de concesión no se busca en la geología
        out.push({ clave: "t", icono: "🔎", titulo: `Mostrar en el mapa todo lo que diga «${q}»`,
          sub: "Busca en unidad, litología y descripción de la geología 50K y 100K (sin importar tildes)",
          accion: () => filtrarPorTexto(q) });
      }
    }

    for (const l of (lugSug.q === q ? lugSug.lista : []).slice(0, 8)) {
      out.push({ clave: `l:${l.nombre}|${l.lat}|${l.lon}`, icono: "📌", titulo: l.nombre,
        sub: [l.tipo, l.provincia && l.provincia !== "—" ? l.provincia : null, l.departamento && l.departamento !== "—" ? l.departamento : null,
          l.km_planta != null ? `${formatoKm(l.km_planta)} de la planta` : null].filter(Boolean).join(" · "),
        accion: () => irALugar(l) });
    }
    if (lugSug.q === q && lugSug.cargando && q.length >= 3) {
      out.push({ clave: "l:cargando", icono: "📌", titulo: "Buscando ciudades, pueblos y caseríos…", sub: "centros poblados del INEI, capitales, lagunas, nevados", accion: () => undefined });
    }
    for (const c of (concSug.q === q ? concSug.lista : []).slice(0, 6)) {
      out.push({ clave: `c:${c.codigo}`, icono: "⛏", titulo: `${c.nombre} (${c.codigo})${concesion?.codigo === c.codigo ? " · elegida" : ""}`,
        sub: `Concesión ${c.estado} · ${c.sustancia || "—"} · ${c.ha_total ?? "—"} ha${c.ubicacion ? ` · ${c.ubicacion}` : ""}`,
        accion: () => elegirConcesion(c.codigo) });
    }
    for (const t of (titSug.q === q ? titSug.lista : []).slice(0, 4)) {
      out.push({ clave: `ti:${t.titular}`, icono: "🏢", titulo: `Titular: ${t.titular}`,
        sub: `${t.derechos}${titSug.parcial ? " o más" : ""} derecho${t.derechos === 1 ? "" : "s"} minero${t.derechos === 1 ? "" : "s"} · ${t.vigentes} vigente${t.vigentes === 1 ? "" : "s"} · ver todos en el mapa`,
        accion: () => void verTitular(t.titular) });
    }
    if (q.length >= 3 && ((concSug.q === q && concSug.cargando) || (titSug.q === q && titSug.cargando))) {
      out.push({ clave: "c:cargando", icono: "⛏", titulo: "Buscando concesiones en el catastro de INGEMMET…", sub: "por código, nombre o titular", accion: () => undefined });
    }
    // el filtro de texto libre al final: con un código o nombre de concesión, Enter elige la concesión
    const i = out.findIndex((x) => x.clave === "t");
    if (i >= 0 && out.some((x) => (x.clave.startsWith("c:") && x.clave !== "c:cargando") || x.clave.startsWith("ti:") || (x.clave.startsWith("l:") && x.clave !== "l:cargando")))
      out.push(...out.splice(i, 1));
    // con un lugar hallado, Enter va al lugar (las formaciones del catálogo siguen arriba solo si coinciden)
    const il = out.findIndex((x) => x.clave.startsWith("l:") && x.clave !== "l:cargando");
    if (il > 0 && !out.slice(0, il).some((x) => x.clave.startsWith("u:") || x.clave.startsWith("f:"))) out.unshift(...out.splice(il, 1));
    return out;
  }, [texto, hojas100, formaciones, concSug, titSug, concesion, lugSug]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- PRIORIDAD LIBRE (definición del usuario, 24/11/2026): geología silícea de interés (zonas A y B; la C es
  // «verificar») ∩ NDVI bajo ∩ ferruginosa baja ∩ arcilla baja (con SUS cortes, cortes.ts) − áreas
  // protegidas, pintada según el catastro y el suelo:
  // verde libre · azul concesión titulada o en trámite · amarillo chacra, poblado, vía o río · celeste extinguido.
  // Sin Sentinel-2: solo las zonas (sin limpiar). Se compone en el navegador (sin créditos), con caché.
  const [prioLibre, setPrioLibre] = useState<PrioridadLibre | null>(null);
  // % de cada unidad elegida que pasa los filtros calculados DENTRO de ella (siliceLimpiaPorUnidad)
  const [prioUnidades, setPrioUnidades] = useState<Record<string, ResultadoUnidad>>({});
  // capas Anomalías ferruginosas, Arcillas y NDVI SOLO de las unidades elegidas (percentiles dentro de cada una)
  const [capasUnidad, setCapasUnidad] = useState<Record<string, string> | null>(null);
  // las mismas con el corte a la vista (pleno = pasa, tenue = se descarta): lo que ve el MAPA mientras se ajusta
  const [capasUnidadCorte, setCapasUnidadCorte] = useState<Record<string, string> | null>(null);
  const cacheCapasUnidad = useRef(new Map<string, { capas: Record<string, string>; corte: Record<string, string>; unidades: Record<string, ResultadoUnidad> }>());
  const [indicesPorUnidad, setIndicesPorUnidad] = useState<boolean>(() => {
    try { return localStorage.getItem("prospector-rmi:indices-ambito") !== "cuadricula"; } catch { return true; }
  });
  function cambiarAmbito(porUnidad: boolean) {
    setIndicesPorUnidad(porUnidad);
    try { localStorage.setItem("prospector-rmi:indices-ambito", porUnidad ? "unidades" : "cuadricula"); } catch { /* sin almacenamiento */ }
  }
  const [errorPrioLibre, setErrorPrioLibre] = useState<string | null>(null);
  const cachePrioLibre = useRef(new Map<string, PrioridadLibre>());
  const zonasPrio = res && !res.soloSatelite ? res.afloramientos : [];
  // UNIDADES DE LA PRIORIDAD (pedido del usuario, 24/11/2026: «decidir qué formación, formaciones o formación y
  // depósito vamos a usar en prioridad»): por cuadrícula; por defecto, las unidades con alguna zona A o B.
  const [unidadesElegidas, setUnidadesElegidas] = useState<Record<string, string[]>>(() => {
    try { return JSON.parse(localStorage.getItem("prospector-rmi:unidades-prio") || "{}"); } catch { return {}; }
  });
  // por defecto: las unidades con alguna zona A o B; si la cuadrícula SOLO tiene zonas C (p. ej. 19k2-NE, Grupo Pucará
  // de la 1:100 000 para la dolomita), todas, para que se vean en el mapa y entren en la Prioridad (19/12/2026)
  const unidadesPorDefecto = useMemo(() => {
    const ab = [...new Set(zonasPrio.filter((a) => a.clase !== "C").map((a) => a.unidad))];
    return ab.length ? ab : [...new Set(zonasPrio.map((a) => a.unidad))];
  }, [zonasPrio]);
  const unidadesPrio = useMemo(() => {
    const g = celdaArea ? unidadesElegidas[celdaArea.codigo] : undefined;
    const presentes = new Set(zonasPrio.map((a) => a.unidad));
    return new Set((g ?? unidadesPorDefecto).filter((u) => presentes.has(u)));
  }, [unidadesElegidas, celdaArea, zonasPrio, unidadesPorDefecto]);
  function elegirUnidades(lista: string[] | null) {
    if (!celdaArea) return;
    const cod = celdaArea.codigo;
    setUnidadesElegidas((x) => {
      const n = { ...x };
      if (lista === null) delete n[cod]; else n[cod] = lista;
      try { localStorage.setItem("prospector-rmi:unidades-prio", JSON.stringify(n)); } catch { /* sin almacenamiento */ }
      return n;
    });
  }
  const zonasElegidas = zonasPrio.filter((a) => unidadesPrio.has(a.unidad));
  // unidades de los antecedentes del informe (Laminas: las elegidas o, si no hay, todas las del área): la app pide los
  // puntos de los estudios locales con la MISMA lista, así su numeración es la del PDF
  const unidadesInforme = useMemo(() => (unidadesPrio.size ? [...unidadesPrio] : [...new Set(zonasPrio.map((a) => a.unidad))]),
    [unidadesPrio, zonasPrio]);
  const clavePrioLibre = res?.libres && celdaArea && zonasElegidas.length
    ? `${celdaArea.codigo}|${res.libres.consultado}|${zonasElegidas.map((a) => a.id + a.clase).join(",")}|`
      + (s2?.disponible ? `${s2.imagen?.fecha_utc ?? s2.periodo ?? ""}|${s2.cortes ? Object.values(s2.cortes).join(",") : ""}` : "sin-s2")
    : null;
  useEffect(() => {
    setErrorPrioLibre(null);
    if (!clavePrioLibre || !celdaArea) { setPrioLibre(null); setPrioUnidades({}); setCapasUnidad(null); setCapasUnidadCorte(null); return; }
    const enCache = cachePrioLibre.current.get(clavePrioLibre);
    if (enCache) {
      setPrioLibre(enCache);
      const cu = cacheCapasUnidad.current.get(clavePrioLibre);
      setCapasUnidad(cu?.capas ?? null);
      setCapasUnidadCorte(cu?.corte ?? null);
      setPrioUnidades(cu?.unidades ?? {});
      return;
    }
    let vigente = true;
    setPrioLibre(null);
    (async () => {
      let bbox: [number, number, number, number] = [celdaArea.oeste, celdaArea.sur, celdaArea.este, celdaArea.norte];
      let url: string | undefined;
      if (s2?.disponible && s2.bbox) {
        // se recalcula en el navegador cuando se puede (así los análisis guardados siguen la regla vigente)
        // POR UNIDAD (24/11/2026): cada formación o depósito elegido se aísla y sus percentiles de NDVI, ferruginosa y
        // arcilla se calculan solo con sus píxeles (cortes.ts siliceLimpiaPorUnidad)
        if (recalculable(s2)) {
          const grupos = [...new Set(zonasElegidas.map((a) => a.unidad))].map((nombre) => ({ nombre, zonas: zonasElegidas.filter((a) => a.unidad === nombre) }));
          const pu = await siliceLimpiaPorUnidad(s2, cortesDe(s2) ?? cortesGuardados(), grupos);
          url = pu.url;
          const porNombre = Object.fromEntries(pu.unidades.map((u) => [u.nombre, u]));
          cacheCapasUnidad.current.set(clavePrioLibre, { capas: pu.capas, corte: pu.capasCorte, unidades: porNombre });
          if (vigente) { setPrioUnidades(porNombre); setCapasUnidad(pu.capas); setCapasUnidadCorte(pu.capasCorte); }
        } else { url = s2.capas?.silice_limpia; if (vigente) { setCapasUnidad(null); setCapasUnidadCorte(null); } }
        if (url) bbox = s2.bbox as [number, number, number, number];
      }
      const x = await componerPrioridadSilice(url ?? mascaraZonas(bbox, zonasElegidas), bbox, zonasElegidas, !url, zonasElegidas);
      cachePrioLibre.current.set(clavePrioLibre, x);
      if (vigente) setPrioLibre(x);
    })().catch((e) => { if (vigente) setErrorPrioLibre((e as Error).message); });
    return () => { vigente = false; };
  }, [clavePrioLibre]); // eslint-disable-line react-hooks/exhaustive-deps

  // PRIORIDAD GEOLOGÍA + NDVI (pedido del usuario, 10/12/2026: «prioridad solo de geología con NDVI» y en el informe):
  // las unidades elegidas ∩ NDVI bajo (percentil dentro de cada unidad, con el corte de NDVI del usuario), SIN los
  // filtros de hierro ni arcilla, − áreas protegidas; mismos colores que la Prioridad libre. Necesita el análisis
  // recalculable en el navegador (si no, «Nueva toma»); en análisis sin NDVI (formato < 3) sería solo la geología: no se da.
  const [prioNdvi, setPrioNdvi] = useState<PrioridadLibre | null>(null);
  const cachePrioNdvi = useRef(new Map<string, PrioridadLibre>());
  const conNdvi = !!(s2?.disponible && s2.bbox && recalculable(s2) && (s2.datos?.formato ?? 1) >= 3);
  useEffect(() => {
    if (!clavePrioLibre || !celdaArea || !conNdvi || !s2) { setPrioNdvi(null); return; }
    const c = cachePrioNdvi.current.get(clavePrioLibre);
    if (c) { setPrioNdvi(c); return; }
    let vigente = true;
    setPrioNdvi(null);
    (async () => {
      const grupos = [...new Set(zonasElegidas.map((a) => a.unidad))].map((nombre) => ({ nombre, zonas: zonasElegidas.filter((a) => a.unidad === nombre) }));
      const ct = cortesDe(s2) ?? cortesGuardados();
      // hierro y arcilla «pasan» siempre (corte por encima de P100): solo filtra el NDVI
      const pu = await siliceLimpiaPorUnidad(s2, { ...ct, p_ferruginosa: 2, arcilla: 2 }, grupos, true);
      const x = await componerPrioridadSilice(pu.url, s2.bbox as [number, number, number, number], zonasElegidas, false, zonasElegidas);
      cachePrioNdvi.current.set(clavePrioLibre, x);
      if (vigente) setPrioNdvi(x);
    })().catch(() => { /* queda no disponible */ });
    return () => { vigente = false; };
  }, [clavePrioLibre, conNdvi]); // eslint-disable-line react-hooks/exhaustive-deps

  // GEOLOGÍA ELEGIDA ∩ ZONAS LIBRES (pedido del usuario, 24/11/2026: lámina aparte de la Prioridad libre, solo con las
  // unidades elegidas y SIN los filtros satelitales): misma lámina de libres, recortada a las zonas de esas unidades
  const [geoLibre, setGeoLibre] = useState<PrioridadLibre | null>(null);
  const cacheGeoLibre = useRef(new Map<string, PrioridadLibre>());
  const claveGeoLibre = res?.libres && celdaArea && zonasElegidas.length
    ? `${celdaArea.codigo}|${res.libres.consultado}|${zonasElegidas.map((a) => a.id).join(",")}` : null;
  useEffect(() => {
    if (!claveGeoLibre || !celdaArea) { setGeoLibre(null); return; }
    const c = cacheGeoLibre.current.get(claveGeoLibre);
    if (c) { setGeoLibre(c); return; }
    let vigente = true;
    setGeoLibre(null);
    const bbox: [number, number, number, number] = [celdaArea.oeste, celdaArea.sur, celdaArea.este, celdaArea.norte];
    componerPrioridadSilice(mascaraZonas(bbox, zonasElegidas), bbox, zonasElegidas, true, zonasElegidas)
      .then((x) => { cacheGeoLibre.current.set(claveGeoLibre, x); if (vigente) setGeoLibre(x); })
      .catch(() => { /* la lámina queda no disponible */ });
    return () => { vigente = false; };
  }, [claveGeoLibre]); // eslint-disable-line react-hooks/exhaustive-deps
  // CUADRÍCULAS DE 100 ha SOBRE LO LIBRE (pedido del usuario, 11/12/2026): grilla del catastro de INGEMMET sobre la Prioridad
  // libre (o la geología elegida libre), ha libres por cuadrado y hasta 3 petitorios propuestos; van al mapa y al informe
  const [c100On, setC100On] = useState(() => { try { return localStorage.getItem("prospector-rmi:c100") === "si"; } catch { return false; } });
  const [c100Base, setC100Base] = useState<"prioridad" | "geologia">(() => { try { return localStorage.getItem("prospector-rmi:c100-base") === "geologia" ? "geologia" : "prioridad"; } catch { return "prioridad"; } });
  const [c100Min, setC100Min] = useState(5);
  const [c100, setC100] = useState<ResultadoC100 | null>(null);
  const fuenteC100 = c100Base === "geologia" ? geoLibre : prioLibre;
  useEffect(() => {
    try { localStorage.setItem("prospector-rmi:c100", c100On ? "si" : "no"); localStorage.setItem("prospector-rmi:c100-base", c100Base); } catch { /* sin almacenamiento */ }
    if (!c100On || !fuenteC100) { setC100(null); return; }
    let vigente = true;
    cuadriculas100(fuenteC100.url, fuenteC100.bbox, c100Base === "geologia" ? "Geología elegida en zona libre" : "Prioridad libre", c100Min)
      .then((r) => { if (vigente) setC100(r); }).catch(() => { if (vigente) setC100(null); });
    return () => { vigente = false; };
  }, [c100On, c100Base, c100Min, fuenteC100?.url]); // eslint-disable-line react-hooks/exhaustive-deps
  // PETITORIO ELEGIDO POR EL USUARIO (11/12/2026, «quiero YO elegir en qué espacio hacer las cuadrículas»): toca cuadrados
  // de 100 ha en el mapa; se guardan por cuadrícula 1:25 000 y van al mapa, a las láminas y al informe como «Mi petitorio»
  const [c100Auto, setC100Auto] = useState(() => { try { return localStorage.getItem("prospector-rmi:c100-auto") !== "no"; } catch { return true; } });
  const [eligiendoC100, setEligiendoC100] = useState(false);
  const [miC100, setMiC100] = useState<Record<string, Cuadricula100[]>>(() => { try { return JSON.parse(localStorage.getItem("prospector-rmi:c100-mio") || "{}"); } catch { return {}; } });
  useEffect(() => { try { localStorage.setItem("prospector-rmi:c100-mio", JSON.stringify(miC100)); localStorage.setItem("prospector-rmi:c100-auto", c100Auto ? "si" : "no"); } catch { /* lleno */ } }, [miC100, c100Auto]);
  const misC100 = celdaArea ? miC100[celdaArea.codigo] ?? SIN_C100 : SIN_C100;
  const miPet = useMemo(() => petitorioPropio(misC100, c100?.celdas), [misC100, c100]);
  function alternarMiC100(lat: number, lng: number) {
    if (!celdaArea) return;
    const c = cuadricula100En(lat, lng);
    const k = claveC100(c);
    setMiC100((m) => {
      const act = m[celdaArea.codigo] ?? [];
      const nuevo = act.some((x) => claveC100(x) === k) ? act.filter((x) => claveC100(x) !== k) : [...act, c];
      const r = { ...m };
      if (nuevo.length) r[celdaArea.codigo] = nuevo; else delete r[celdaArea.codigo];
      return r;
    });
  }
  useEffect(() => { setEligiendoC100(false); }, [celdaArea?.codigo]);
  /** lo que va al mapa, las láminas y el informe: mi petitorio (si es válido) + las propuestas automáticas (si están activas) */
  // 13/12/2026: «Mi petitorio» va a las láminas AUNQUE no estén generadas las cuadrículas de 100 ha (antes se perdía:
  // solo existía si c100 estaba calculado). Sin c100 no hay ha por cuadrado: va solo el contorno.
  const c100Final = useMemo(() => {
    const mio = miPet.pet && miPet.pet.vertices.length ? [miPet.pet] : [];
    if (c100) return { ...c100, propuestas: [...mio, ...(c100Auto ? c100.propuestas : [])] };
    if (!mio.length) return null;
    return { zona: misC100[0].zona, celdas: [], propuestas: mio, minHa: c100Min, base: c100Base, url: "", bbox: [] } as ResultadoC100;
  }, [c100, miPet, c100Auto, misC100, c100Min, c100Base]);
  /** MI PETITORIO COMO CONCESIÓN (19/12/2026, pedido del usuario: «una vez que tengo mi petitorio en un área libre,
   *  que se guarde y actúe como una concesión: analizar solo esa área y ver su mapa 3D»): los vértices UTM de las
   *  cuadrículas de 100 ha van a /concesiones/manual (como una concesión ingresada por coordenadas) y la concesión
   *  queda elegida: borde, geología con %, «Analizar la concesión», visor 3D, láminas e informe. */
  async function petitorioComoConcesion(cs: Cuadricula100[], nombre: string, codigo: string) {
    const v = validarPetitorio(cs);
    if (!v.ok) { setAviso(`El petitorio no es válido: ${v.errores[0] ?? ""}`); return; }
    const vert = verticesPetitorio(cs);
    try {
      const c0 = await api.concesionManual({ nombre, codigo, zona: cs[0].zona, datum: "WGS84", vertices: vert.map((x) => [x.este, x.norte]) });
      const c: ConcesionElegida = { ...c0, estado: "mi petitorio (simulado)", sustancia: "no metálica",
        fuente: `Mi petitorio: ${cs.length} cuadrícula${cs.length === 1 ? "" : "s"} de 100 ha (UTM WGS84 zona ${cs[0].zona} S)` };
      setConcesion(c);
      encuadrarConcesion(c);
      setVerConc(true);
      setVerPetitorio(false);
      setAviso(`${nombre} (${c.ha_poligono} ha) quedó como concesión: «Analizar la concesión» o «Ver en 3D».`);
    } catch (e) {
      setAviso(`No se pudo usar el petitorio como concesión: ${(e as Error).message}`);
    }
  }
  /** guarda «Mi petitorio» de la cuadrícula como expediente (si aún no lo está) y lo usa como concesión */
  function guardarYAnalizarMiPetitorio() {
    if (!celdaArea || !misC100.length) return;
    const clave = (cs: Cuadricula100[]) => cs.map((c) => claveC100(c)).sort().join(",");
    const k = clave(misC100);
    let e = pet.expedientes.find((x) => clave(x.cuadriculas) === k);
    if (!e) {
      e = { id: Math.random().toString(36).slice(2, 10), nombre: `Mi petitorio ${celdaArea.codigo}`, creado: new Date().toISOString(),
        sustancia: "no metálica", regimen: "general", cuadriculas: misC100.map((c) => ({ zona: c.zona, e: c.e, n: c.n })), pasos: {}, historial: [] };
      const nuevo = e;
      pet.setExpedientes((xs) => [nuevo, ...xs]);
    }
    void petitorioComoConcesion(e.cuadriculas, e.nombre, `PET-${celdaArea.codigo}`);
  }
  function llevarAPetitorio(k: number) {
    const x = c100Final?.propuestas[k];
    if (!x || !celdaArea) return;
    const e: Expediente = { id: Math.random().toString(36).slice(2, 10), nombre: `${celdaArea.codigo} ${etiquetaPet(x)}`, creado: new Date().toISOString(),
      sustancia: "no metálica", regimen: "general", cuadriculas: x.cuadriculas.map((c) => ({ zona: c.zona, e: c.e, n: c.n })), pasos: {}, historial: [] };
    pet.setExpedientes((xs) => [e, ...xs]);
    pet.setActivoId(e.id);
    setVerPetitorio(true);
  }
  // ---- transparencia de cada capa satelital (la elige el usuario; se recuerda en el dispositivo)
  // botones del panel de capas: fotos de los documentos de qué materias primas (vacío = todas; 24/12/2026)
  const [fotosMats, setFotosMats] = useState<string[]>(() => {
    try { const v = JSON.parse(localStorage.getItem("prospector-rmi:fotos-materias") || "[]"); return Array.isArray(v) ? v : []; } catch { return []; }
  });
  const elegirFotosMats = (v: string[]) => {
    const n = v.length === ORDEN_MAT.length ? [] : v;      // todas marcadas = «Todas»
    setFotosMats(n);
    try { localStorage.setItem("prospector-rmi:fotos-materias", JSON.stringify(n)); } catch { /* sin almacenamiento */ }
  };
  // capa «Zonas estudiadas» (31/12/2026): radio desde la planta (300 km o 0 = todo el Perú) y tipos de estudio
  const [zonasRadio, setZonasRadio] = useState<number>(() => {
    const v = Number(localStorage.getItem("prospector-rmi:zonas-radio") ?? "300");
    return Number.isFinite(v) ? v : 300;
  });
  const [zonasGrupos, setZonasGrupos] = useState<string[]>(() => {
    try { const v = JSON.parse(localStorage.getItem("prospector-rmi:zonas-grupos") || "[]"); return Array.isArray(v) ? v : []; } catch { return []; }
  });
  const elegirZonas = (radio: number, grupos: string[]) => {
    const g = grupos.length === GRUPOS_ZONA.length ? [] : grupos;      // todos marcados = «Todos»
    setZonasRadio(radio);
    setZonasGrupos(g);
    try {
      localStorage.setItem("prospector-rmi:zonas-radio", String(radio));
      localStorage.setItem("prospector-rmi:zonas-grupos", JSON.stringify(g));
    } catch { /* sin almacenamiento */ }
  };
  const [opac, setOpac] = useState<Partial<Record<IdCapa, number>>>(() => {
    try { return JSON.parse(localStorage.getItem("prospector-rmi:opacidad") || "{}"); } catch { return {}; }
  });
  function cambiarOpac(id: IdCapa, v: number) {
    setOpac((o) => {
      const n = { ...o, [id]: v };
      try { localStorage.setItem("prospector-rmi:opacidad", JSON.stringify(n)); } catch { /* sin almacenamiento */ }
      return n;
    });
  }
  const deslizador = (id: IdCapa) => {
    const v = opac[id] ?? CAPAS_SATELITE[id]?.opacidad ?? GEO_OPACIDAD[id] ?? 1;
    return (
      <label className="opac" onClick={(e) => e.stopPropagation()} title="Opacidad de la capa (a la izquierda = más transparente)">
        <span>Opacidad</span>
        <input type="range" min={0} max={100} step={5} value={Math.round(v * 100)} onChange={(e) => cambiarOpac(id, Number(e.target.value) / 100)} />
        <b>{Math.round(v * 100)} %</b>
      </label>
    );
  };
  // las ha de la Prioridad libre quedan en «Mis cuadrículas» (para ordenarlas por lo que importa)
  useEffect(() => {
    if (!prioLibre || !celdaArea) return;
    const cod = celdaArea.codigo;
    setHistorial((h) => {
      const i = h.findIndex((x) => x.codigo === cod);
      if (i < 0 || (h[i].haLibre === prioLibre.haLibre && h[i].haNeg === prioLibre.haNegociable)) return h;
      const nuevo = [...h];
      nuevo[i] = { ...h[i], haLibre: prioLibre.haLibre, haNeg: prioLibre.haNegociable };
      try { localStorage.setItem(claveHistorial(materiaId), JSON.stringify(nuevo)); } catch { /* sin almacenamiento */ }
      return nuevo;
    });
  }, [prioLibre]); // eslint-disable-line react-hooks/exhaustive-deps
  // CAPAS DE TODA LA CUADRÍCULA CON EL CORTE (ámbito «Toda la cuadrícula» o sin unidades): se redibujan al mover el
  // histograma, igual que las de las unidades (29/11/2026: «al modificar, la capa debe modificarse»)
  const [capasCeldaCorte, setCapasCeldaCorte] = useState<Record<string, string> | null>(null);
  const claveCeldaCorte = s2?.disponible && recalculable(s2) && !(indicesPorUnidad && capasUnidadCorte)
    ? `${s2.datos!.rangos.slice(-48)}|${Object.values(cortesDe(s2) ?? cortesGuardados()).join(",")}` : null;
  useEffect(() => {
    if (!claveCeldaCorte || !s2) { setCapasCeldaCorte(null); return; }
    let vigente = true;
    capasConCorte(s2, cortesDe(s2) ?? cortesGuardados()).then((x) => vigente && setCapasCeldaCorte(x)).catch(() => { /* quedan las del análisis */ });
    return () => { vigente = false; };
  }, [claveCeldaCorte]); // eslint-disable-line react-hooks/exhaustive-deps
  // lo que ve el mapa: el análisis Sentinel-2 + la Prioridad libre compuesta (sin Sentinel-2: solo ella, en la grilla de la cuadrícula)
  const s2Mapa = useMemo(() => {
    if (!s2?.disponible) {
      return prioLibre
        ? ({ disponible: true, bbox: prioLibre.bbox, capas: { prioridad_libre: prioLibre.url } } as unknown as ResultadoSentinel)
        : s2;
    }
    // ámbito de los índices: solo las unidades elegidas (por defecto) o toda la cuadrícula
    const capasS2 = { ...s2.capas, ...(indicesPorUnidad && capasUnidadCorte ? capasUnidadCorte : capasCeldaCorte ?? {}) };
    return { ...s2, capas: { ...capasS2, ...(prioLibre ? { prioridad_libre: prioLibre.url } : {}), ...(prioNdvi ? { prioridad_ndvi: prioNdvi.url } : {}) } };
  }, [s2, prioLibre, prioNdvi, capasUnidadCorte, capasCeldaCorte, indicesPorUnidad]);
  // lo mismo para las láminas (sin la Prioridad libre, que va aparte)
  const s2Laminas = useMemo(() => (s2?.disponible && indicesPorUnidad && capasUnidad
    ? { ...s2, capas: { ...s2.capas, ...capasUnidad } } : s2), [s2, capasUnidad, indicesPorUnidad]);

  const statsPorId = useMemo(() => {
    const o: Record<string, StatSentinel> = {};
    for (const s of s2?.afloramientos ?? []) o[s.id] = s;
    return o;
  }, [s2]);

  // con una formación elegida, solo se ven sus afloramientos (lista y mapa)
  const afloramientosVisibles = useMemo(() => (res?.afloramientos ?? []).filter((a) => {
    if (!formacionSel) return true;
    if (!formacionSel.id.startsWith("texto:")) return (a.formaciones ?? []).includes(formacionSel.id);
    // búsqueda libre: todas las palabras deben aparecer (sin tildes)
    const txt = sinTildes(`${a.unidad} ${a.litologia} ${a.descripcion}`).toUpperCase();
    return (formacionSel.palabras ?? []).every((w) => txt.includes(w));
  }), [res, formacionSel]);

  // EN EL MAPA solo la geología elegida en «Unidades en la Prioridad» (pedido del usuario, 29/11/2026: «cuando le doy
  // clic a la geología específica que aparezca y si no, que desaparezca»); la lista de zonas las sigue mostrando todas
  const afloramientosMapa = useMemo(() => (res && !res.soloSatelite
    ? afloramientosVisibles.filter((a) => unidadesPrio.has(a.unidad)) : afloramientosVisibles), [res, afloramientosVisibles, unidadesPrio]);

  // aptitud para vidrio de cada zona: sílice = vidrio.ts; dolomita/feldespatos = lectura del backend
  // (lectura_materias.py; los análisis guardados antes del 09/12/2026 la piden al abrirse: obtenerAnalisis);
  // otras materias primas = sin lectura
  const vidrioPorId = useMemo(() => Object.fromEntries((res?.afloramientos ?? []).flatMap((a) => {
    if (!res || res.material === SILICE) return [[a.id, aptitudVidrio(a.descripcion, a.litologia, a.roca_dominante)]];
    if (a.lectura === undefined) return [];
    const L = a.lectura;
    // la carta no nombra la roca (p. ej. Chambará = «calizas grises» en 23k2-NE, con dolomía «casi apta» medida):
    // NO se oculta; queda en «baja» para verificar con química
    return [[a.id, { puntaje: L?.p ?? 0, nivel: L?.nivel ?? "baja", roca: L?.roca ?? null, tramos: [], a_favor: ["", ...(L?.favor ?? [])],
      en_contra: L ? L.contra : ["la carta no nombra la roca de interés: verificar con análisis químico"], estratos: [], espesor: null } satisfies AptitudVidrio]];
  })) as Record<string, AptitudVidrio>, [res]);
  const nNoAptas = afloramientosVisibles.filter((a) => vidrioPorId[a.id]?.nivel === "no").length;
  // para el mapa: aptitud de cada zona (resalta las aptas) y la zona elegida en la lista
  const nivelesVidrio = useMemo(() => Object.fromEntries(Object.entries(vidrioPorId).map(([k, v]) => [k, v.nivel])), [vidrioPorId]);
  const [zonaSel, setZonaSel] = useState<string | null>(null);
  // «Unidades en la Prioridad» plegado por defecto (menos carga visual; el resumen se ve en la línea del título)
  const [unidadesAbiertas, setUnidadesAbiertas] = useState(false);
  // barra de herramientas de la derecha: se puede plegar para ver más mapa (se recuerda en el dispositivo)
  // leyenda flotante («qué estás viendo»): en el celular empieza PLEGADA como un botón chico (pedido del usuario,
  // 25/11/2026: «es molestoso, abarca espacio que queremos maximizar»); se recuerda en el dispositivo
  const [leyendaPlegada, setLeyendaPlegada] = useState<boolean>(() => {
    try { const v = localStorage.getItem("prospector-rmi:leyenda-plegada"); return v === null ? tactil : v === "1"; } catch { return tactil; }
  });
  function plegarLeyenda(v: boolean) {
    setLeyendaPlegada(v);
    try { localStorage.setItem("prospector-rmi:leyenda-plegada", v ? "1" : "0"); } catch { /* sin almacenamiento */ }
  }
  // celular: en la barra derecha solo van las herramientas de uso diario; el resto en «Más» (25/11/2026, «más sencillo»)
  const [masAbierto, setMasAbierto] = useState(false);
  // aviso de bienvenida: se puede cerrar y no vuelve a salir
  const [bienvenidaVista, setBienvenidaVista] = useState<boolean>(() => {
    try { return localStorage.getItem("prospector-rmi:bienvenida-vista") === "1"; } catch { return false; }
  });
  const [barraPlegada, setBarraPlegada] = useState<boolean>(() => {
    try { return localStorage.getItem("prospector-rmi:barra-plegada") === "1"; } catch { return false; }
  });
  function plegarBarra(v: boolean) {
    setBarraPlegada(v);
    try { localStorage.setItem("prospector-rmi:barra-plegada", v ? "1" : "0"); } catch { /* sin almacenamiento */ }
  }
  useEffect(() => { setZonaSel(null); }, [res]);

  const afloramientosOrdenados = useMemo(() => {
    const lista = afloramientosVisibles.filter((a) => verNoAptas || vidrioPorId[a.id]?.nivel !== "no");
    if (orden === "vidrio") {
      // aptitud de la descripción (alta → no); a igualdad de nivel, el puntaje y luego las ha libres
      const R = { alta: 0, media: 1, baja: 2, no: 3 };
      const libre = (a: Afloramiento) => prioLibre?.porZona[a.id]?.haLibre ?? 0;
      const nv = (a: Afloramiento) => R[vidrioPorId[a.id]?.nivel ?? "baja"];
      const pt = (a: Afloramiento) => vidrioPorId[a.id]?.puntaje ?? 0;
      lista.sort((a, b) => nv(a) - nv(b) || pt(b) - pt(a) || libre(b) - libre(a) || b.area_ha - a.area_ha);
    } else if (orden === "distancia") {
      const d = (a: Afloramiento) => distanciaKm(fabrica[0], fabrica[1], a.centro[1], a.centro[0]);
      lista.sort((a, b) => d(a) - d(b));
    } else if (orden === "oportunidad" && prioLibre) {
      // ha libres (verde); a igualdad, en concesión negociable y sobre extinguidos; la C al final
      const v = (a: Afloramiento) => {
        const z = prioLibre.porZona[a.id];
        return z ? z.haLibre + 0.1 * z.haNegociable + 0.01 * z.haExtinguido : -1;
      };
      lista.sort((a, b) => v(b) - v(a) || a.clase.localeCompare(b.clase) || b.area_ha - a.area_ha);
    }
    return lista;
  }, [afloramientosVisibles, orden, fabrica, prioLibre, vidrioPorId, verNoAptas]);

  // ---- áreas protegidas/restringidas: resumen para la cabecera
  const resumenRestr = useMemo(() => {
    const rs = res?.restricciones ?? [];
    if (!rs.length) return null;
    const pctProhibido = rs.filter((r) => r.nivel === "prohibido").reduce((s, r) => s + r.pct_cuadricula, 0);
    const mayor = [...rs].sort((a, b) => b.pct_cuadricula - a.pct_cuadricula)[0];
    return {
      prohibido: pctProhibido >= 0.5,
      texto: `${mayor.nombre.length > 18 ? mayor.nombre.slice(0, 17) + "…" : mayor.nombre} ${mayor.pct_cuadricula < 0.1 ? "<0,1" : mayor.pct_cuadricula} %`
        + (rs.length > 1 ? ` +${rs.length - 1}` : ""),
    };
  }, [res]);

  // ---- bibliografía por cuadrícula (boletines, memorias, mapa oficial), en memoria
  const [biblio, setBiblio] = useState<Record<string, Bibliografia>>({});
  async function obtenerBiblio(c: Celda): Promise<Bibliografia | null> {
    if (biblio[c.codigo]) return biblio[c.codigo];
    try {
      const b = await api.bibliografia(c);
      setBiblio((x) => ({ ...x, [c.codigo]: b }));
      return b;
    } catch (e) {
      setError(`No se pudo consultar la bibliografía: ${(e as Error).message}`);
      return null;
    }
  }
  function cargarBiblio() {
    if (celdaArea) obtenerBiblio(celdaArea);
  }

  // ---- qué se ve: geología (mapas de INGEMMET) y/o capas satelitales, que se SUPERPONEN:
  // varios índices a la vez (casillas) sobre, como máximo, una foto de fondo (natural/SWIR/infrarrojo)
  const hayVista = (id: IdVista, s = s2Mapa) => !!urlSatelite(s?.capas, id);
  const vistasActivas = s2Mapa?.disponible ? VISTAS_S2.filter((v) => capas[v.id] && hayVista(v.id)) : [];
  const geologiaVisible = capas.resultados || capas.geo50_si || capas.geo100_si || capas.geo50 || capas.geo100;
  const sentinelVisible = vistasActivas.length > 0;

  // ---- ayuda: ⓘ por capa + guía completa
  const [ayudaAbierta, setAyudaAbierta] = useState<string | null>(null);
  const [verGuia, setVerGuia] = useState(false);
  const nombreCapa = (id: string) => VISTAS_S2.find((v) => v.id === id)?.nombre ?? CAPAS.find((c) => c.id === id)?.nombre ?? id;
  const botonAyuda = (id: string) => AYUDA_CAPAS[id] && (
    <button className={ayudaAbierta === id ? "info on" : "info"} title="¿Para qué sirve?" aria-expanded={ayudaAbierta === id}
      onClick={() => setAyudaAbierta((a) => (a === id ? null : id))}>ⓘ</button>
  );
  const textoAyuda = (id: string) => {
    const a = AYUDA_CAPAS[id];
    return a && (
      <>
        <p><b>Para qué sirve:</b> {a.para}</p>
        <p><b>Cómo usarla:</b> {a.uso}</p>
        {a.ojo && <p className="ojo"><b>Cuidado:</b> {a.ojo}</p>}
      </>
    );
  };
  const bloqueAyuda = (id: string) => ayudaAbierta === id && <div className="ayuda-capa">{textoAyuda(id)}</div>;

  const explicaVista = (id: IdVista) => VISTAS_S2.find((v) => v.id === id)!.explica;
  // Vista por defecto: la Prioridad libre (hay geología); en «solo satélite», el hierro.
  const vistaPorDefecto = (s?: ResultadoSentinel | null): IdVista => (s?.solo_satelite ? "s2_bsi" : "s2_prioridad_libre");

  /** Deja encendida solo esa vista (o ninguna): para los valores por defecto. */
  const soloVista = (id: IdVista | null) =>
    Object.fromEntries(VISTAS_S2.map((v) => [v.id, v.id === id])) as Record<IdVista, boolean>;

  /** Histograma de hierro/arcillas: «todas» = hierro final + arcillas + Prioridad libre; si no, SOLO esa capa en el mapa. */
  function verCapaCorte(capa: CapaCorte) {
    setCapaCorte(capa);
    // la Prioridad libre queda SIEMPRE encendida mientras se ajusta: se ve cómo cambia con los cortes
    setCapas((x) => (capa === "todas" ? { ...x, ...soloVista("s2_natural"), resultados: false, s2_prioridad_libre: true }
      : { ...x, ...soloVista(capa), s2_prioridad_libre: !s2?.solo_satelite, resultados: false }));
  }
  function abrirCortes(foco: FocoCorte | null) {
    setVerCortes(true); setCortesFoco(foco);
    verCapaCorte(foco === "arcilla" ? "s2_arcillas" : foco === "ferruginosa" ? "s2_ferruginosas" : foco ? `s2_${foco}` : "todas");
  }

  /** Prende/apaga una vista. Los índices se suman; las fotos (grupo «bandas») son opacas,
   *  así que solo puede haber una de fondo a la vez. */
  function alternarVista(id: IdVista) {
    const esFoto = VISTAS_S2.find((v) => v.id === id)?.grupo === "bandas";
    setCapas((c) => {
      const prender = !c[id];
      const fotos = esFoto && prender
        ? Object.fromEntries(VISTAS_S2.filter((v) => v.grupo === "bandas").map((v) => [v.id, false]))
        : {};
      return { ...c, ...fotos, [id]: prender };
    });
  }

  function elegirFondo(id: IdVista | null) {
    setCapas((c) => ({
      ...c, ...Object.fromEntries(VISTAS_S2.filter((v) => v.grupo === "bandas").map((v) => [v.id, v.id === id])),
    }));
  }

  function vistaRapida(modo: "geo" | "s2" | "ambos") {
    const geo = modo !== "s2";
    const sat = modo !== "geo";
    setCapas((c) => ({
      ...c, resultados: geo, geo50: false, geo100: false,
      // la capa 1:50 000 ya trae la 1:100 000 en los huecos sin hoja 50K (19/12/2026)
      geo50_si: geo && !formacionSel,
      geo100_si: false,
      // satélite: se respeta lo que ya estaba superpuesto; si no había nada, la vista por defecto
      ...(!sat ? soloVista(null) : vistasActivas.length ? {} : soloVista(vistaPorDefecto(s2))),
    }));
    if (sat && !s2?.disponible) {
      setAviso("Aún no hay imagen Sentinel-2: toca una cuadrícula → «Analizar cuadrícula» (geología + Sentinel-2).");
    }
  }

  function mostrarResultado(r: ResultadoBusqueda) {
    setRes(r);
    setFase("resultado");
    setHoja("media");
    setPestana("afloramientos");
    // se ve la geología silícea de la escala usada (no todas las unidades: menos ruido);
    // con una formación elegida en el catálogo se deja solo esa
    // la Prioridad libre también (sin Sentinel-2 = zonas ∩ áreas libres): ya no está encendida al abrir la app
    setCapas((c) => ({ ...c, resultados: true, geo50: false, geo100: false,
      geo50_si: !formacionSel, geo100_si: false, ...(r.soloSatelite ? {} : { s2_prioridad_libre: true }) }));
  }

  async function buscar(areaBusqueda: number[][] | null = area): Promise<ResultadoBusqueda | null> {
    if (!areaBusqueda) return null;
    const m = materiaSel;
    setFase("buscando"); setError(null); setS2(null); setDestino(null);
    try {
      const r = await api.buscar(m.id, areaBusqueda);
      mostrarResultado(r);
      return r;
    } catch (e) {
      setError((e as Error).message);
      setFase("area");
      return null;
    }
  }

  /** si no había ninguna vista satelital elegida, se muestra la Prioridad libre (o el BSI en «solo satélite») */
  function verVistaPorDefecto(s: ResultadoSentinel | null | undefined) {
    if (!s?.disponible) return;
    setCapas((x) => (VISTAS_S2.some((v) => x[v.id] && v.id !== "s2_prioridad_libre" && hayVista(v.id, s))
      ? x : { ...x, ...soloVista(vistaPorDefecto(s)) }));
  }

  async function correrSentinel(pol: number[][], r: ResultadoBusqueda): Promise<ResultadoSentinel | null> {
    setCargandoS2(true);
    try {
      let s = await api.sentinel(pol, r.afloramientos);
      // los cortes de hierro/arcillas que el usuario eligió la última vez (el servidor usa P50/P50/P90)
      const preferidos = cortesGuardados();
      if (recalculable(s) && !mismosCortes(cortesDe(s), preferidos)) s = await aplicarCortes(s, preferidos).catch(() => s);
      setS2(s);
      if (s.disponible) verVistaPorDefecto(s);
      else setAviso(`Sentinel-2 no está activo: ${s.motivo ?? ""}`);
      return s.disponible ? s : null;
    } catch (e) {
      setError(`Geología lista, pero Sentinel-2 falló: ${(e as Error).message}`);
      return null;
    } finally {
      setCargandoS2(false);
    }
  }

  /** Flujo principal: analizar UNA cuadrícula 1:25 000 (geología
   *  y, si `conSentinel`, Sentinel-2). Lo ya analizado se reutiliza de la
   *  memoria: volver a una cuadrícula es instantáneo y no gasta créditos. */
  async function analizarCelda(c: Celda, conSentinel: boolean) {
    const pol = celdaComoPoligono(c);
    setModoS2(conSentinel); setVerCortes(false);
    setCeldaSel(null); setError(null); setDestino(null); setHojaOculta(false);
    setArea(pol); setCeldaArea(c);
    setFocoCelda((f) => (f ? c : f));   // con el enfoque puesto, las flechas lo pasan a la vecina
    mapaRef.current?.encuadrar(pol);
    const previo = await obtenerAnalisis(c.codigo);
    // un análisis «solo satélite» no tiene geología: se rehace completo (Sentinel por zonas incluido)
    const completo = previo && !previo.res.soloSatelite ? previo : null;
    let r = completo?.res ?? null;
    let s = completo?.s2 ?? null;
    if (r && !r.regla_carta && !r.soloSatelite) {
      // guardado con la regla anterior de la carta (19/12/2026: los huecos sin 1:50 000 ahora se completan con la
      // 1:100 000): se vuelve a buscar SOLO la geología; el Sentinel-2 guardado se conserva (sin créditos)
      const nuevo = await buscar(pol);
      if (nuevo) { r = nuevo; setS2(s); }
      else { mostrarResultado(r); setS2(s); }
      verVistaPorDefecto(s);
    } else if (r) {
      mostrarResultado(r);
      setS2(s);
      verVistaPorDefecto(s);
    } else {
      r = await buscar(pol);
      if (!r) return;
    }
    if (conSentinel && !s) s = await correrSentinel(pol, r);
    registrarCelda(c, r, s);
    // concesiones y áreas protegidas cambian con el tiempo: lo guardado hace más de una semana se
    // vuelve a consultar en segundo plano (no gasta créditos de Copernicus)
    if (completo && libresViejos(r)) refrescarLibres(c);
  }

  /** ANÁLISIS DE UNA CONCESIÓN (19/12/2026, pedido del usuario: «analizar solo una concesión, no todo el área de una
   *  geología; menos sobrecarga; sus láminas más locales»): el mismo flujo que una cuadrícula pero el área es el
   *  POLÍGONO de la concesión (geología recortada, Sentinel-2 con percentiles solo dentro, libres, láminas e informe). */
  function celdaDeConcesion(k: ConcesionElegida): Celda | null {
    const rings = (k.geometria.type === "Polygon" ? [k.geometria.coordinates as number[][][]]
      : k.geometria.type === "MultiPolygon" ? (k.geometria.coordinates as number[][][][]) : []).map((p) => p[0]).filter(Boolean);
    if (!rings.length) return null;
    // anillo exterior del polígono mayor (las concesiones casi siempre son un solo polígono)
    const area = (r: number[][]) => Math.abs(r.reduce((t, [x, y], i) => { const [x2, y2] = r[(i + 1) % r.length]; return t + x * y2 - x2 * y; }, 0));
    const anillo = rings.sort((a, b) => area(b) - area(a))[0].map(([x, y]) => [x, y]);
    const [o, s0, e, n] = k.bbox;
    const base = celdaEn((s0 + n) / 2, (o + e) / 2, "25K");
    // concesión ingresada por coordenadas o «mi petitorio»: el código lo pone el usuario y se repite al cambiar las
    // cuadrículas (PET-<cuadrícula>) → el análisis guardado lleva la huella del polígono para no reabrir uno viejo
    // de otra forma (20/12/2026: el petitorio salía con la geología y sin el Sentinel-2 de la versión anterior)
    const codigo = codigoAnalisisConcesion(k);
    return { codigo, hoja100: base.hoja100, escala: "CONC", sur: s0, oeste: o, norte: n, este: e,
      poligono: anillo, nombre: k.nombre, base: base.codigo };
  }
  async function analizarConcesion(conSentinel: boolean) {
    if (!concesion) return;
    const c = celdaDeConcesion(concesion);
    if (!c) return setAviso("La concesión no tiene polígono.");
    if (tactil) setVerConc(false);
    setHoja("media");
    await analizarCelda(c, conSentinel);
  }

  const libresViejos = (r: ResultadoBusqueda) => {
    const t = r.libres?.consultado ? Date.parse(r.libres.consultado) : NaN;
    return !(t > Date.now() - DIAS_LIBRES * 86400000);
  };

  /** Vuelve a consultar en vivo concesiones, áreas protegidas y % libre (cuadrícula y zonas)
   *  y lo guarda en el análisis de esa cuadrícula. */
  async function refrescarLibres(c: Celda) {
    setActualizandoLibres(c.codigo);
    try {
      const antes = cacheCeldas.current.get(c.codigo);
      const zonas = (antes?.res.afloramientos ?? []).map((a) => ({
        id: a.id, geometria: a.geometria, clase: a.clase, unidad: a.unidad, litologia: a.litologia || a.descripcion }));
      const x = await api.libres(celdaComoPoligono(c), zonas);
      const act = cacheCeldas.current.get(c.codigo);   // lo más reciente (Sentinel pudo terminar mientras tanto)
      if (!act) return;
      const nuevo: ResultadoBusqueda = {
        ...act.res, restricciones: x.restricciones, libres: x.libres,
        afloramientos: act.res.afloramientos.map((a) => x.zonas[a.id]
          ? { ...a, libre_pct: x.zonas[a.id].libre_pct, util_pct: x.zonas[a.id].util_pct, negociable_pct: x.zonas[a.id].negociable_pct ?? null,
              concesiones: x.zonas[a.id].concesiones, restriccion: x.zonas[a.id].restriccion } : a),
      };
      setRes((r) => (r === act.res || r === antes?.res ? nuevo : r));
      if (nuevo.soloSatelite) recordar(c.codigo, nuevo, act.s2);
      else registrarCelda(c, nuevo, act.s2);
    } catch (e) {
      setAviso(`No se pudo actualizar las áreas libres: ${(e as Error).message}`);
    } finally {
      setActualizandoLibres(null);
    }
  }

  /** Solo satélite: Sentinel-2 + ASTER (QICIMI de INGEMMET) de toda la cuadrícula, SIN consultar
   *  la geología. Útil para mirar rápido una cuadrícula o donde GEOCATMIN está lento. */
  async function analizarSoloSatelite(c: Celda) {
    const pol = celdaComoPoligono(c);
    setCeldaSel(null); setError(null); setDestino(null); setHojaOculta(false);
    setArea(pol); setCeldaArea(c);
    mapaRef.current?.encuadrar(pol);
    const previo = await obtenerAnalisis(c.codigo);
    const ancho = distanciaKm(c.sur, c.oeste, c.sur, c.este), alto = distanciaKm(c.sur, c.oeste, c.norte, c.oeste);
    const vacio: ResultadoBusqueda = previo?.res ?? {
      material: "arena_silicea", material_nombre: "Arena silícea", area_km2: Math.round(ancho * alto * 100) / 100,
      centro: [(c.oeste + c.este) / 2, (c.norte + c.sur) / 2], rmi: [], escala_usada: null,
      motivo_escala: "Solo satélite: no se consultó la geología de INGEMMET (sin zonas A/B/C).",
      cobertura_50k: false, afloramientos: [],
      resumen: { rmi: 0, clase_A: 0, clase_B: 0, clase_C: 0, ha_favorables: 0 },
      avisos: [], segundos: 0, fuente: "Copernicus Sentinel-2", soloSatelite: true,
    };
    mostrarResultado(vacio);
    setPestana("sentinel");
    // sin geología no hay /buscar: áreas protegidas/restringidas y áreas libres se consultan aparte, en paralelo
    const pRestr = vacio.soloSatelite && (vacio.libres === undefined || libresViejos(vacio))
      ? api.libres(pol)
        .then((x) => {
          vacio.restricciones = x.restricciones; vacio.libres = x.libres;
          setRes((r) => (r?.soloSatelite ? { ...vacio } : r));
          if (previo?.s2) recordar(c.codigo, { ...vacio }, previo.s2);
        })
        .catch(() => { vacio.restricciones = vacio.restricciones ?? null; })
      : Promise.resolve();
    if (previo?.s2) {
      setS2(previo.s2);
    } else {
      setS2(null);
      const s = await correrSentinel(pol, vacio);
      if (!s) return;
      await pRestr;
      if (vacio.soloSatelite) recordar(c.codigo, vacio, s);
      else registrarCelda(c, vacio, s); // ya tenía geología: queda como análisis completo
    }
    // se ve el satélite limpio, sin los colores de la geología
    setCapas((x) => ({ ...x, resultados: !vacio.soloSatelite, geo50_si: false, geo100_si: false, geo50: false, geo100: false,
      ...soloVista(vistaPorDefecto(cacheCeldas.current.get(c.codigo)?.s2)) }));
  }

  /** Reemplaza la imagen guardada por una toma nueva (gasta créditos de Copernicus). */
  async function nuevaToma() {
    if (!celdaArea || !res) return;
    const c = celdaArea;
    setS2(null); setVerCortes(false);
    const s = await correrSentinel(celdaComoPoligono(c), res);
    if (!s) return;
    if (res.soloSatelite) recordar(c.codigo, res, s);
    else registrarCelda(c, res, s);
  }

  function irAVecina(rumbo: Rumbo) {
    if (!celdaArea) return;
    const v = vecina(celdaArea, rumbo);
    if (!v) return setAviso("Hacia ese lado solo hay mar o ya no es Perú.");
    analizarCelda(v, modoS2);
  }

  // ---- SEGUIR MI UBICACIÓN Y GUIARME (19/12/2026, pedido del usuario: «como en Maps, una flechita que indique hacia
  // dónde me muevo y poco a poco me lleve al lugar que quiero ir»): GPS en vivo (watchPosition) + rumbo (el del GPS al
  // moverse; quieto, la brújula del celular) → cono azul en el mapa; con destino, flecha grande hacia él y la distancia.
  const [siguiendo, setSiguiendo] = useState(false);
  const [rumbo, setRumbo] = useState<number | null>(null);
  const [precision, setPrecision] = useState<number | null>(null);
  const [centrarGps, setCentrarGps] = useState(true);
  const [guia, setGuia] = useState<{ lat: number; lon: number; nombre: string } | null>(null);
  const rumboGps = useRef<{ v: number; t: number } | null>(null);
  useEffect(() => {
    if (!siguiendo || !navigator.geolocation) return;
    let primero = true;
    const id = navigator.geolocation.watchPosition(
      (p) => {
        const { latitude: la, longitude: lo, accuracy, heading, speed } = p.coords;
        setUbicacion([la, lo]);
        setPrecision(accuracy ?? null);
        // en movimiento (≥ 0,7 m/s) el rumbo del GPS es el real; quieto manda la brújula
        if (heading != null && !Number.isNaN(heading) && (speed ?? 0) >= 0.7) { rumboGps.current = { v: heading, t: Date.now() }; setRumbo(heading); }
        if (primero) { mapaRef.current?.irAPunto(la, lo, 16); primero = false; }
      },
      () => { setAviso("No se pudo seguir tu ubicación (activa el GPS y el permiso de ubicación)."); setSiguiendo(false); },
      { enableHighAccuracy: true, maximumAge: 2000, timeout: 20000 },
    );
    // brújula: deviceorientationabsolute (Android/Chrome) o webkitCompassHeading (iPhone)
    let suave: number | null = null;
    const brujula = (ev: DeviceOrientationEvent & { webkitCompassHeading?: number }) => {
      if (rumboGps.current && Date.now() - rumboGps.current.t < 4000) return;   // caminando: vale el GPS
      let h: number | null = null;
      if (typeof ev.webkitCompassHeading === "number") h = ev.webkitCompassHeading;
      else if (ev.absolute && ev.alpha != null) h = (360 - ev.alpha) % 360;
      if (h == null) return;
      const giro = (screen.orientation?.angle ?? 0);
      h = (h + giro + 360) % 360;
      suave = suave == null ? h : (suave + ((((h - suave) % 360) + 540) % 360 - 180) * 0.25 + 360) % 360;
      // la brújula avisa ~60 veces por segundo: se pasa a la app como máximo ~8 veces por segundo y solo si giró ≥ 2°
      // (25/12/2026: cada aviso redibujaba toda la app y el celular se ponía lento mientras seguía el GPS)
      const ahora = performance.now();
      const giroDesde = enviado == null ? 360 : Math.abs((((suave - enviado) % 360) + 540) % 360 - 180);
      if (ahora - tEnviado < 120 || giroDesde < 2) return;
      tEnviado = ahora; enviado = suave;
      setRumbo(Math.round(suave));
    };
    let enviado: number | null = null, tEnviado = 0;
    const evento = "ondeviceorientationabsolute" in window ? "deviceorientationabsolute" : "deviceorientation";
    window.addEventListener(evento, brujula as EventListener, true);
    return () => { navigator.geolocation.clearWatch(id); window.removeEventListener(evento, brujula as EventListener, true); };
  }, [siguiendo]);
  // centrar el mapa en cada posición mientras «Centrar» esté activo (se suelta al arrastrar el mapa)
  useEffect(() => { if (siguiendo && centrarGps && ubicacion) mapaRef.current?.irAPunto(ubicacion[0], ubicacion[1]); }, [ubicacion, siguiendo, centrarGps]);
  async function permisoBrujula() {
    const D = (window as unknown as { DeviceOrientationEvent?: { requestPermission?: () => Promise<string> } }).DeviceOrientationEvent;
    try { if (D?.requestPermission) await D.requestPermission(); } catch { /* sin brújula: solo el rumbo del GPS */ }
  }
  function miUbicacion() {
    if (!navigator.geolocation) return setAviso("Tu dispositivo no da la ubicación.");
    if (siguiendo) {   // 2.º toque: volver a centrar; si ya estaba centrado, dejar de seguir
      if (!centrarGps) { setCentrarGps(true); return; }
      setSiguiendo(false); setRumbo(null); setPrecision(null); setGuia(null);
      return;
    }
    void permisoBrujula();
    setCentrarGps(true);
    setSiguiendo(true);
  }
  function guiarA(lat: number, lon: number, nombre: string) {
    void permisoBrujula();
    setGuia({ lat, lon, nombre });
    setCentrarGps(true);
    setSiguiendo(true);
  }

  /** Cuánto del mapa tapa la hoja de resultados (px): a la izquierda en la laptop, abajo en el celular. */
  function tapaDeHoja(): { izq: number; abajo: number } {
    const r = hojaRef.current?.getBoundingClientRect();
    if (!r || hojaOculta) return { izq: 0, abajo: 0 };
    return r.width < window.innerWidth * 0.7 ? { izq: Math.max(0, r.right), abajo: 0 }
      : { izq: 0, abajo: Math.max(0, window.innerHeight - r.top) };
  }

  function irA(a: Afloramiento) {
    setZonaSel(a.id);
    setHoja("cerrada");
    setDestino({ lat: a.centro[1], lon: a.centro[0] });
    mapaRef.current?.irA(a);
  }

  /** Geología del punto: copia local del servidor (laptop, al instante) o GEOCATMIN en vivo; sin conexión o con
   *  INGEMMET caído, la copia guardada en la app. */
  async function verInformacion(lat: number, lon: number) {
    const n = ++pedidoInfo.current;
    setInfoGeo({ lat, lon, cargando: true });
    const fin = (x: Partial<EstadoInfo>) => { if (n === pedidoInfo.current) setInfoGeo({ lat, lon, cargando: false, ...x }); };
    if (geologiaLocal && !geoTextoServidor) {
      const d = await infoDeLaApp(lat, lon, materiaId, esSilice);
      if (d) { fin({ datos: d }); return; }
    }
    try {
      fin({ datos: await api.geologiaPunto(lat, lon, materiaId) });
    } catch (e) {
      const d = fechaGeoLocal ? await infoDeLaApp(lat, lon, materiaId, esSilice) : null;
      if (d) fin({ datos: { ...d, avisos: [`${(e as Error).message} Se muestra la copia guardada en la app.`] } });
      else fin({ error: (e as Error).message });
    }
  }

  function clicMapa(lat: number, lng: number, sobreResultado: boolean) {
    if (!sobreResultado) setZonaSel(null);   // clic fuera de las zonas: se suelta la zona elegida
    if (verPetitorio && pet.eligiendo && pet.activo) { pet.alternarCuadricula(cuadricula100En(lat, lng)); return; }
    if (eligiendoC100) { alternarMiC100(lat, lng); return; }
    if (modoPunto) { marcarPuntoMapa(lat, lng); return; }
    if (modoMedir) { medirEn(lat, lng); return; }
    if (trazandoPerfil) { puntoPerfil(lat, lng); return; }
    if (modoRuta) {
      setModoRuta(false);
      calcularRuta(lat, lng);
      return;
    }
    if (sobreResultado || !capas.cuadricula) return;
    const c = celdaEn(lat, lng, "25K");
    if (!tieneTierra(c)) {
      setCeldaSel(null);
      return;
    }
    setResaltado(null);
    setPuntoClic({ lat, lon: lng });
    if (infoGeo) {           // con «Ver información» abierta, cada clic muestra la geología del punto nuevo
      setCeldaSel(c);
      verInformacion(lat, lng);
      return;
    }
    setCeldaSel((actual) => (actual?.codigo === c.codigo ? null : c));
  }

  /** 1 toque en el celular (26/12/2026, pedido del usuario: «un toque, ver la geología o el lugar que deseo; dos toques,
   *  analizar la cuadrícula 1:25 000»): la ficha del punto sola, abajo, sin la tarjeta que tapaba la geología. */
  function toqueMapa(lat: number, lng: number, sobreResultado: boolean) {
    if ((verPetitorio && pet.eligiendo && pet.activo) || eligiendoC100 || modoPunto || modoMedir || modoRuta || trazandoPerfil) {
      enfocarEn(lat, lng, sobreResultado);    // los modos (petitorio, punto, medir, ruta) siguen igual
      return;
    }
    if (sobreResultado) return;              // tocó una zona o muestra: se abre su ficha
    setZonaSel(null);
    infoSuelta.current = true;
    setCeldaSel(null);
    setPuntoClic({ lat, lon: lng });
    verInformacion(lat, lng);
  }

  function cerrarInfo() {
    pedidoInfo.current++;
    infoSuelta.current = false;
    setInfoGeo(null);
  }

  /** Clic derecho / 2 toques: ver solo la cuadrícula tocada (y abrir su tarjeta). */
  function enfocarEn(lat: number, lng: number, sobreResultado: boolean) {
    if (verPetitorio && pet.eligiendo && pet.activo) { if (tactil) pet.alternarCuadricula(cuadricula100En(lat, lng)); return; }
    if (eligiendoC100) { if (tactil) alternarMiC100(lat, lng); return; }
    if (modoPunto) { if (tactil) marcarPuntoMapa(lat, lng); return; }
    if (modoMedir) { if (tactil) medirEn(lat, lng); return; }
    if (trazandoPerfil) { if (tactil) puntoPerfil(lat, lng); return; }
    if (modoRuta) {   // en el celular el toque simple llega aquí
      setModoRuta(false);
      calcularRuta(lat, lng);
      return;
    }
    if (!capas.cuadricula) return;
    const c = celdaEn(lat, lng, "25K");
    if (!tieneTierra(c)) return;
    setFocoCelda(c);
    if (sobreResultado) return;   // tocó una zona o muestra: se abre su ficha, sin tarjeta encima
    setResaltado(null);
    setPuntoClic({ lat, lon: lng });
    if (tactil) cerrarInfo();           // 2 toques = la cuadrícula para analizarla (sin la ficha del punto)
    else if (infoGeo) {      // laptop, clic derecho con «Ver información» abierta: la del punto nuevo, sin mover el mapa
      setCeldaSel(c);
      verInformacion(lat, lng);
      return;
    }
    mapaRef.current?.encuadrar(celdaComoPoligono(c));
    // si es la cuadrícula ya analizada, sus resultados siguen abiertos: no hace falta la tarjeta
    setCeldaSel(celdaArea?.codigo === c.codigo && res ? null : c);
  }


  // ruta del destino actual (la que se dibuja y se muestra en el panel)
  const rutaEstado = destino ? rutas[claveRuta(destino.lat, destino.lon)] : undefined;
  const rutaDestino = rutaEstado && rutaEstado !== "cargando" && !("error" in rutaEstado) && "bloques" in rutaEstado ? rutaEstado : null;

  const foco = focoCelda;

  return (
    <div className={`app${res ? " con-hoja" : ""}${estadoRec ? " grabando" : ""}`}>
      {eligiendoC100 && celdaArea && (
        <div className="banner-c100" role="status">
          <Grid3x3 size={16} />
          <span><b>Mi petitorio · {celdaArea.codigo}</b>
            <small>{!c100 ? "Preparando la grilla de 1 km…" : misC100.length ? `${misC100.length} cuadrado${misC100.length === 1 ? "" : "s"} · ${misC100.length * 100} ha · ${Math.round(miPet.pet?.libre ?? 0)} ha libres · toca más o «Listo»` : "Toca los cuadrados que quieres (tocar otra vez = quitar)"}</small>
            {miPet.errores.filter(() => misC100.length > 0).slice(0, 1).map((x) => <small key={x} className="error-mp">{x}</small>)}</span>
          {misC100.length > 0 && <button onClick={() => setMiC100((m) => { const r = { ...m }; delete r[celdaArea.codigo]; return r; })}>Borrar</button>}
          <button className="primario" onClick={() => { setEligiendoC100(false); setHoja("media"); setTimeout(() => document.getElementById("bloque-c100")?.scrollIntoView({ block: "center" }), 250); }}>Listo</button>
          {misC100.length > 0 && !miPet.errores.length && (
            <button title="Guardarlo y analizarlo como una concesión (geología, Sentinel-2, 3D, láminas)"
              onClick={() => { setEligiendoC100(false); guardarYAnalizarMiPetitorio(); }}>Como concesión</button>)}
        </div>
      )}
      {/* fotos de los estudios locales que se abren desde la ficha de un punto del mapa (02/01/2027) */}
      <VisorGlobal />
      {(() => {
        // AVISO DEL TOKEN DE EARTHDATA: una semana antes de vencer y después; «Entendido» lo calla hasta el día siguiente
        if (!tokenNasa || (!tokenNasa.vencido && tokenNasa.dias > 7)) return null;
        const hoy = new Date().toISOString().slice(0, 10);
        const marca = `${tokenNasa.vence}|${hoy}`;
        if (tokenVisto === marca) return null;
        const f = tokenNasa.vence.split("-").reverse().join("/");
        const sinInternet = !enLinea || (!conexion.geocatmin && !!fechaGeoLocal);
        return (
          <div className={`aviso-token${sinInternet ? " arriba" : ""}${tokenNasa.vencido ? " vencido" : ""}`} role="status">
            <div className="tit-token">
              <KeyRound size={14} />
              {tokenNasa.vencido
                ? <b>El token de Earthdata (EMIT de la NASA) venció el {f}: el mapa de minerales no funciona hasta reemplazarlo.</b>
                : <b>El token de Earthdata (EMIT de la NASA) vence el {f} ({tokenNasa.dias === 0 ? "hoy" : tokenNasa.dias === 1 ? "mañana" : `en ${tokenNasa.dias} días`}).</b>}
              <button onClick={() => { setTokenVisto(marca); try { localStorage.setItem("prospector-rmi:aviso-token", marca); } catch { /* sin almacenamiento */ } }}>Entendido</button>
            </div>
            <details>
              <summary>Cómo reemplazarlo (2 minutos)</summary>
              <ol>
                <li>Entra a <a href="https://urs.earthdata.nasa.gov" target="_blank" rel="noreferrer">urs.earthdata.nasa.gov</a> con tu usuario → «Generate Token» (si ya hay 2, revoca el viejo primero).</li>
                <li>Render: servicio <i>prospector-rmi-api</i> → «Environment» → <i>EARTHDATA_TOKEN</i> → pega el nuevo → «Save» (se reinicia solo; celular y web quedan listos).</li>
                <li>Laptop: abre <i>backend/.env</i> con el Bloc de notas, reemplaza lo que va después de <i>EARTHDATA_TOKEN=</i>, guarda, cierra la ventana «Prospector - servidor» y vuelve a abrir «Abrir Prospector.bat».</li>
              </ol>
            </details>
          </div>
        );
      })()}
      {(!enLinea || (!conexion.geocatmin && !!fechaGeoLocal)) && (
        <div className="aviso-sin-internet" role="status">
          <WifiOff size={14} /> {enLinea ? "INGEMMET no responde" : "Sin internet"}
          {fechaGeoLocal ? " · geología guardada en la app (1:50 000 desde zoom 10)" : ""}
          {!(capas.geo50 || capas.geo50_si || capas.geo100 || capas.geo100_si) && (
            <button onClick={() => setCapas((c) => ({ ...c, geo50: true }))}>Ver geología</button>
          )}
        </div>
      )}
      <Mapa
        ref={mapaRef}
        sqlInteres={{ sql50: materiaSel.sql50, sql100: materiaSel.sql100, id: materiaSel.id }}
        fotosMaterias={fotosMats}
        zonasRadio={zonasRadio}
        zonasGrupos={zonasGrupos}
        geologiaLocal={geologiaLocal}
        sinInternet={!enLinea}
        onCursor={(la, lo) => { fuenteCursor.ultimo = [la, lo]; fuenteCursor.fn?.(la, lo); }}
        petitorio={petitorioMapa}
        cuadriculas100={c100Final}
        c100Eligiendo={eligiendoC100}
        marcandoPunto={modoPunto || modoMedir || !!trazandoPerfil}
        puntosGuardados={misPuntos.puntos}
        medicion={medicionMapa}
        perfil={perfilMapa}
        c100Mios={misC100}
        area={area}
        afloramientos={afloramientosMapa}
        sentinel={s2Mapa}
        opacidades={opac}
        statsPorId={statsPorId}
        vidrio={esSilice || conLectura ? nivelesVidrio : undefined}
        zonaSel={zonaSel}
        zonasSoloBorde={vistasActivas.some((v) => v.id === "s2_ndvi" || v.id === "s2_bsi" || v.id === "s2_ferruginosas" || v.id === "s2_arcillas")}
        capas={capas}
        base={base}
        ubicacion={ubicacion}
        rumbo={siguiendo ? rumbo : null}
        precision={siguiendo ? precision : null}
        guia={guia}
        onArrastre={() => { if (siguiendo) setCentrarGps(false); }}
        formacion={formacionSel}
        filtroLocal={geoTextoServidor}
        puntoInfo={puntoInfoMapa}
        fabrica={fabrica}
        celdaSel={celdaSel}
        foco={foco}
        resaltado={resaltado}
        analizadas={marcasAnalizadas}
        destino={destino}
        ruta={rutaDestino}
        puntosBoletin={puntosBol}
        puntosLocales={lugaresLoc}
        concesionesSel={concesionesMapa}
        titularConc={titularMapa}
        onTitularConc={elegirDeTitular}
        fuentes={fuentesMapa}
        fuenteSel={fuenteSel}
        onFuenteClic={(lat, lon, clave) => setFuentePunto({ lat, lon, clave, n: Date.now() })}
        geoConcesion={geoConcMapa}
        capaEmit={capaEmit}
        barrido={verRanking ? rankingMapa : verSuper ? superMapa : verBarrido ? barridoMapa : undefined}
        curvas={curvas && curvas !== "cargando" && curvasDe === celdaArea?.codigo ? curvas : null}
        onClickMapa={clicMapa}
        onEnfocar={enfocarEn}
        onToque={toqueMapa}
        onVerTodo={() => { if (!modoRuta && !modoPunto && !modoMedir && !trazandoPerfil) setFocoCelda(null); }}
      />

      {foco && !celdaSel && !sugerir && (
        <div className="banda-foco">
          <span><Scan size={14} /> Viendo solo <b>{foco.codigo}</b> <small>· {tactil ? "1 toque = información" : "clic izquierdo = ver todo"}</small></span>
          <button onClick={() => setFocoCelda(null)}>Ver todo</button>
        </div>
      )}

      {/* ---------- cuadrícula 1:25 000 seleccionada ---------- */}
      {celdaSel && (
        <div className={infoGeo ? "tarjeta-celda con-info" : "tarjeta-celda"}>
          <button className="cerrar" aria-label="Cerrar" onClick={() => setCeldaSel(null)}><X size={16} /></button>
          <div className="eti">Cuadrícula 1:25 000</div>
          <div className="cod">{celdaSel.codigo}</div>
          <dl className="datos-celda">
            <div><dt>Hojas</dt><dd>50K {celdaSel.codigo.split("-")[0]} · 100K {celdaSel.hoja100}</dd></div>
            <div><dt>Latitud</dt><dd>{gms(celdaSel.norte, true)} – {gms(celdaSel.sur, true)}</dd></div>
            <div><dt>Longitud</dt><dd>{gms(celdaSel.oeste, false)} – {gms(celdaSel.este, false)}</dd></div>
            <div><dt>Fábrica</dt><dd>{formatoKm(km((celdaSel.norte + celdaSel.sur) / 2, (celdaSel.oeste + celdaSel.este) / 2))} en línea recta
              <span className="sep" />{botonRuta((celdaSel.norte + celdaSel.sur) / 2, (celdaSel.oeste + celdaSel.este) / 2)}</dd></div>
          </dl>
          {historialPorCodigo.get(celdaSel.codigo) && (() => {
            const h = historialPorCodigo.get(celdaSel.codigo)!;
            return (
              <div className="ya-analizada">
                <Check size={13} /> Ya analizada · {etiquetaResumen(h)}
                {h.haLibre != null && <> · <b>{Math.round(h.haLibre).toLocaleString("es-PE")} ha libres</b></>}
              </div>
            );
          })()}
          <div className="botones">
            <button className="primario" disabled={fase === "buscando" || cargandoS2} onClick={() => analizarCelda(celdaSel, true)}>
              {guardados.has(celdaSel.codigo) ? "Ver análisis guardado" : "Analizar cuadrícula"}
              <small>{guardados.has(celdaSel.codigo) ? "al instante, sin créditos" : "geología + Sentinel-2"}</small>
            </button>
            {(() => {
              const dentro = !!puntoClic && puntoClic.lat <= celdaSel.norte && puntoClic.lat >= celdaSel.sur
                && puntoClic.lon >= celdaSel.oeste && puntoClic.lon <= celdaSel.este;
              const q = dentro ? puntoClic! : { lat: (celdaSel.norte + celdaSel.sur) / 2, lon: (celdaSel.oeste + celdaSel.este) / 2 };
              return (
                <button className="btn-info" disabled={!!infoGeo?.cargando} onClick={() => verInformacion(q.lat, q.lon)}
                  title="Unidad geológica, litología, descripción y clase en el punto que tocaste">
                  <span><Info size={14} /> Ver información</span>
                  <small>{dentro ? "geología del punto tocado" : "geología del centro"}</small>
                </button>
              );
            })()}
            <button className="btn-solo" disabled={fase === "buscando" || cargandoS2} onClick={() => analizarCelda(celdaSel, false)}>
              Solo geología <small>sin créditos</small>
            </button>
            <button className="btn-solo" disabled={fase === "buscando" || cargandoS2} onClick={() => analizarSoloSatelite(celdaSel)}>
              Solo satélite <small>sin geología</small>
            </button>
          </div>
          {infoGeo && (
            <CajaInfoPunto estado={infoGeo} nombreMateria={materiaSel.nombre} esSilice={esSilice}
              onCerrar={() => { pedidoInfo.current++; setInfoGeo(null); }} />
          )}
          <div className="acciones-celda">
            <button className="enlace" onClick={() => setFocoCelda(focoCelda?.codigo === celdaSel.codigo ? null : celdaSel)}
              title={tactil ? "2 toques en una cuadrícula = ver solo ella y analizarla; 1 toque = información del punto" : "Clic derecho = ver solo esa cuadrícula; clic izquierdo = ver todo"}>
              <Scan size={13} /> {focoCelda?.codigo === celdaSel.codigo ? "Ver todo el mapa" : "Ver solo esta"}
            </button>
            <button className="enlace guardar" onClick={() => setGuardando(celdaSel)}>
              <Star size={13} /> {carpetasDe(celdaSel.codigo).length ? `En: ${carpetasDe(celdaSel.codigo).map((k) => k.nombre).join(", ")}` : "Guardar en carpeta"}
            </button>
          </div>
        </div>
      )}

      {/* ---------- 1 toque (celular): ficha del punto sola, con «Analizar cuadrícula» ---------- */}
      {infoGeo && !celdaSel && (() => {
        const c = celdaEn(infoGeo.lat, infoGeo.lon, "25K");
        const hayCelda = tieneTierra(c);
        return (
          <div className="tarjeta-celda con-info info-suelta">
            <CajaInfoPunto estado={infoGeo} nombreMateria={materiaSel.nombre} esSilice={esSilice} onCerrar={cerrarInfo} />
            {hayCelda && (
              <div className="acciones-info">
                <button className="primario" disabled={fase === "buscando" || cargandoS2} onClick={() => {
                  cerrarInfo();
                  setFocoCelda(c);
                  mapaRef.current?.encuadrar(celdaComoPoligono(c));
                  setCeldaSel(celdaArea?.codigo === c.codigo && res ? null : c);
                }}><Scan size={14} /> Cuadrícula {c.codigo}</button>
                <small>{tactil ? "o toca dos veces el mapa para analizar una cuadrícula" : "abrir la cuadrícula para analizarla"}</small>
              </div>
            )}
          </div>
        );
      })()}

      {/* ---------- ¿descargar el mapa geológico de la cuadrícula guardada? ---------- */}
      {ofertaMapa && !guardando && (() => {
        const previo = cacheCeldas.current.get(ofertaMapa.celda.codigo)?.res;
        const recomendada: "50K" | "100K" = previo?.escala_usada === "100K" || previo?.cobertura_50k === false ? "100K" : "50K";
        const carpeta = carpetas.find((k) => k.id === ofertaMapa.carpetaId);
        return (
          <div className="fondo-modal" onClick={() => !generandoMapa && setOfertaMapa(null)}>
            <div className="modal" onClick={(e) => e.stopPropagation()}>
              <div className="titulo"><span className="tit-ico"><IconoMapa size={16} /> ¿Guardar también el mapa geológico?</span> <button disabled={generandoMapa} onClick={() => setOfertaMapa(null)}>×</button></div>
              <p className="nota">
                Arma una lámina (imagen PNG) de <b>{ofertaMapa.celda.codigo}</b> con la geología de INGEMMET, su leyenda
                (unidades presentes, ordenadas por área), áreas protegidas, escala, norte y coordenadas, y la guarda en
                {carpeta ? <> «<b>{carpeta.nombre}</b>»</> : " la carpeta"} (adjuntos{disp.estado === "listo" ? " y en tu dispositivo" : ""}).
              </p>
              <div className="botones-celda">
                {(["50K", "100K"] as const).map((e) => (
                  <button key={e} className={e === recomendada ? "primario" : ""} disabled={generandoMapa}
                    onClick={() => generarMapa(ofertaMapa.carpetaId, ofertaMapa.celda, e)}>
                    {e === "50K" ? "1:50 000" : "1:100 000"}{e === recomendada ? " (recomendado)" : ""}
                  </button>
                ))}
                <button disabled={generandoMapa} onClick={() => setOfertaMapa(null)}>Ahora no</button>
              </div>
              {generandoMapa && <p className="nota"><Hourglass size={13} /> Pidiendo la geología a GEOCATMIN y armando la lámina (10–30 s)…</p>}
              <small className="explica">También puedes hacerlo después desde Carpetas ★ → «Mapa geológico».</small>
            </div>
          </div>
        );
      })()}

      {/* ---------- guía: para qué sirve cada capa ---------- */}
      {verGuia && (
        <div className="fondo-modal" onClick={() => setVerGuia(false)}>
          <div className="modal guia-capas" onClick={(e) => e.stopPropagation()}>
            <div className="titulo"><span className="tit-ico"><BookOpen size={16} /> Para qué sirve cada capa</span> <button onClick={() => setVerGuia(false)}>×</button></div>
            <p className="nota">
              Ordenadas según el trabajo de prospección. <b>Geología</b> = lo que dibujó INGEMMET (qué roca hay).
              <b>Satélite</b> = lo que se ve desde el espacio (vegetación, suelo desnudo, hierro y arcillas).
              Ninguna mide SiO₂: eso solo lo da el laboratorio.
            </p>
            {GUIA_PASOS.map((paso) => (
              <section key={paso.titulo}>
                <h3>{paso.titulo}</h3>
                {paso.ids.map((id) => (
                  <div key={id} className="entrada-guia">
                    <b>{nombreCapa(id)}</b>
                    {textoAyuda(id)}
                  </div>
                ))}
              </section>
            ))}
          </div>
        </div>
      )}

      {/* ---------- visor de adjuntos (fotos y PDF) ---------- */}
      {visor && (
        <div className="fondo-modal" onClick={cerrarVisor}>
          <div className="modal visor" onClick={(e) => e.stopPropagation()}>
            <div className="titulo"><span>{visor.nombre}</span> <button onClick={cerrarVisor}>×</button></div>
            {visor.tipo.startsWith("image/") ? <img src={visor.url} alt={visor.nombre} />
              : visor.tipo === "application/pdf" ? <iframe src={visor.url} title={visor.nombre} />
                : <p className="nota">Este tipo de archivo no se puede mostrar aquí.</p>}
            <a className="boton-enlace" href={visor.url} download={visor.nombre}>⬇ Descargar / abrir con otra app</a>
          </div>
        </div>
      )}

      {/* ---------- selector «Guardar en carpeta» ---------- */}
      {guardando && (
        <div className="fondo-modal" onClick={() => setGuardando(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="titulo">★ Guardar {guardando.codigo} en… <button onClick={() => setGuardando(null)}>×</button></div>
            {!carpetas.length && <p className="nota">Aún no tienes carpetas. Crea la primera:</p>}
            {carpetas.map((k) => {
              const dentro = k.celdas.some((g) => g.codigo === guardando.codigo);
              return (
                <label key={k.id} className="opcion-carpeta">
                  <input type="checkbox" checked={dentro} onChange={() => alternarEnCarpeta(k.id, guardando)} />
                  <span><b>{k.nombre}</b> <small>{k.celdas.length} cuadrícula(s)</small></span>
                </label>
              );
            })}
            <form className="nueva-carpeta" onSubmit={(e) => { e.preventDefault(); crearCarpeta(nombreNueva, guardando); }}>
              <input value={nombreNueva} onChange={(e) => setNombreNueva(e.target.value)}
                placeholder="Nueva carpeta (ej. Marcavilca – Cañete)" maxLength={60} />
              <button className="primario" type="submit">Crear y guardar</button>
            </form>
            {!datosActuales(guardando.codigo) && (
              <p className="nota">Esta cuadrícula aún no está analizada: se guarda vacía y se llena sola cuando la analices.</p>
            )}
            <button className="ancho" onClick={() => setGuardando(null)}>Listo</button>
          </div>
        </div>
      )}

      {/* ---------- selector «Guardar en carpeta» para una concesión (28/12/2026) ---------- */}
      {guardandoConc && (() => {
        const clave = codigoAnalisisConcesion(guardandoConc);
        return (
          <div className="fondo-modal" onClick={() => setGuardandoConc(null)}>
            <div className="modal" onClick={(e) => e.stopPropagation()}>
              <div className="titulo">★ Guardar la concesión {guardandoConc.nombre} en… <button onClick={() => setGuardandoConc(null)}>×</button></div>
              {!carpetas.length && <p className="nota">Aún no tienes carpetas. Crea la primera:</p>}
              {carpetas.map((k) => {
                const dentro = (k.concesiones ?? []).some((g) => g.clave === clave);
                return (
                  <label key={k.id} className="opcion-carpeta">
                    <input type="checkbox" checked={dentro} onChange={() => alternarConcEnCarpeta(k.id, guardandoConc)} />
                    <span><b>{k.nombre}</b> <small>{k.celdas.length} cuadrícula(s) · {(k.concesiones ?? []).length} concesión(es)</small></span>
                  </label>
                );
              })}
              <form className="nueva-carpeta" onSubmit={(e) => { e.preventDefault(); crearCarpeta(nombreNueva, undefined, guardandoConc); }}>
                <input value={nombreNueva} onChange={(e) => setNombreNueva(e.target.value)}
                  placeholder="Nueva carpeta (ej. Concesiones de Cañete)" maxLength={60} />
                <button className="primario" type="submit">Crear y guardar</button>
              </form>
              <p className="nota">
                Se guardan su ficha y su borde{datosActuales(clave) ? " y lo que ya analizaste" : "; cuando la analices («Analizar la concesión»), lo recopilado se agrega solo"}.
                El informe, las láminas y el SIG de su análisis quedan como adjuntos de la concesión en la carpeta.
              </p>
              <button className="ancho" onClick={() => setGuardandoConc(null)}>Listo</button>
            </div>
          </div>
        );
      })()}

      {/* ---------- formación elegida en el catálogo ---------- */}
      {formacionSel && !celdaSel && (
        <div className="franja-formacion">
          <span>Mostrando solo: <b>{formacionSel.nombre}</b></span>
          <button onClick={() => { setPestanaCat("formaciones"); setVerCatalogo(true); }}>Dónde aparece</button>
          <button onClick={() => elegirFormacion(null)}>Quitar</button>
        </div>
      )}

      {/* ---------- catálogo: carpetas y formaciones ---------- */}
      {verCatalogo && (
        <div className="panel-catalogo">
          <div className="titulo">
            Explorar {materiaSel.nombre.toLowerCase()} <button onClick={() => setVerCatalogo(false)}>×</button>
          </div>
          <div className="pestanas">
            <button className={pestanaCat === "carpetas" ? "on" : ""} onClick={() => setPestanaCat("carpetas")}>
              ★ Carpetas ({carpetas.length})
            </button>
            <button className={pestanaCat === "mias" ? "on" : ""} onClick={() => setPestanaCat("mias")}>
              Analizadas ({historial.length})
            </button>
            <button className={pestanaCat === "formaciones" ? "on" : ""} onClick={() => setPestanaCat("formaciones")}>
              Formaciones
            </button>
          </div>
          <div className="contenido-cat">
            {pestanaCat === "carpetas" && (
              <>
                <p className="nota">
                  Guarda aquí tus cuadrículas y concesiones de interés: cada una recopila sus zonas favorables, derechos mineros,
                  imágenes satelitales, adjuntos y tus notas de campo.
                </p>
                <div className={`dispositivo ${disp.estado}`}>
                  {plat === "ninguna" ? (
                    <>
                      <b><Folder size={14} /> Carpetas en este dispositivo: no disponible aquí</b>
                      <small>
                        Este navegador no permite crear carpetas. En el <b>celular</b>, instala la app (APK) y se crearán en
                        Documentos/Prospector RMI. En la <b>laptop</b>, abre la app con Chrome o Edge.
                        Mientras tanto, usa «⬇ Descargar Excel» en cada carpeta.
                      </small>
                    </>
                  ) : disp.estado === "listo" ? (
                    <>
                      <b><CircleCheck size={14} /> Guardando también en: {disp.donde}</b>
                      <small>
                        Cada carpeta de la app es una carpeta real con «Resumen (Excel).csv», «carpeta.json» y una subcarpeta por
                        cuadrícula (ficha.txt + imágenes satelitales). Se actualiza sola. Puedes poner tus fotos de campo
                        ahí: la app nunca borra nada.
                      </small>
                      {disp.hora && <small>Última copia: {disp.hora}</small>}
                      {plat === "laptop" && (
                        <div className="botones-celda">
                          <button onClick={() => sincronizarAhora()}>↻ Guardar ahora</button>
                          <button onClick={() => conectarLaptop(true)}>Cambiar ubicación</button>
                          <button onClick={desconectarLaptop}>Dejar de guardar aquí</button>
                        </div>
                      )}
                    </>
                  ) : disp.estado === "pedir" ? (
                    <>
                      <b><Folder size={14} /> Falta tu permiso para seguir guardando en «{disp.donde}»</b>
                      <small>Por seguridad, el navegador lo pide de nuevo cada vez que abres la app. {disp.msg ?? ""}</small>
                      <button className="primario" onClick={() => conectarLaptop()}>Dar permiso y guardar</button>
                    </>
                  ) : disp.estado === "error" ? (
                    <>
                      <b><TriangleAlert size={14} /> No se pudo guardar en el dispositivo</b>
                      <small>{disp.msg}</small>
                      {plat === "laptop" && <button onClick={() => conectarLaptop(true)}>Elegir otra ubicación</button>}
                    </>
                  ) : plat === "laptop" ? (
                    <>
                      <b><Folder size={14} /> Crear las carpetas también en esta laptop</b>
                      <small>
                        Elige dónde (por ejemplo <b>Documentos</b>): se creará la carpeta «Prospector RMI» y dentro, una carpeta
                        por cada carpeta de la app, que se actualiza sola.
                      </small>
                      <button className="primario" onClick={() => conectarLaptop()}>Elegir ubicación en la laptop</button>
                    </>
                  ) : (
                    <small>Preparando Documentos/Prospector RMI en este celular…</small>
                  )}
                </div>
                <form className="nueva-carpeta" onSubmit={(e) => { e.preventDefault(); setCarpetaAbierta(crearCarpeta(nombreNueva)); }}>
                  <input value={nombreNueva} onChange={(e) => setNombreNueva(e.target.value)}
                    placeholder="Nombre de la carpeta nueva" maxLength={60} />
                  <button className="primario" type="submit">Crear</button>
                </form>
                {!carpetas.length && (
                  <p className="vacio">Aún no hay carpetas. También puedes crearlas desde una cuadrícula con «★ Guardar en carpeta».</p>
                )}
                {carpetas.map((k) => {
                  const abierta = carpetaAbierta === k.id;
                  const zonas = [...k.celdas, ...(k.concesiones ?? [])].flatMap((g) => g.datos?.zonas ?? []);
                  return (
                    <div key={k.id} className={`carpeta ${abierta ? "abierta" : ""}`}>
                      <div className="cab" onClick={() => setCarpetaAbierta(abierta ? null : k.id)}>
                        <span className="icono">{abierta ? <FolderOpen size={17} /> : <Folder size={17} />}</span>
                        <div className="cuerpo">
                          <b>{k.nombre}</b>
                          <div className="meta">
                            {k.celdas.length} cuadrícula(s){k.concesiones?.length ? ` · ${k.concesiones.length} concesión(es)` : ""} · {zonas.filter((z) => z.clase === "A").length} zonas A · {zonas.filter((z) => z.clase === "B").length} zonas B
                            {(() => {
                              const n = (k.adjuntos?.length ?? 0) + k.celdas.reduce((s, g) => s + (g.adjuntos?.length ?? 0), 0)
                                + (k.concesiones ?? []).reduce((s, g) => s + (g.adjuntos?.length ?? 0), 0);
                              return n ? ` · ${n} adjunto${n === 1 ? "" : "s"}` : "";
                            })()}
                          </div>
                        </div>
                      </div>
                      {abierta && (
                        <div className="interior">
                          <div className="acciones-carpeta">
                            <button disabled={!k.celdas.length && !k.concesiones?.length} onClick={() => descargar(`${k.nombre.replace(/[\\/:*?"<>|]+/g, "-").replace(/\s+/g, " ").trim() || "carpeta"}.csv`, csvCarpeta(k, fabrica))}>
                              <Download size={13} /> Descargar Excel
                            </button>
                            <button onClick={() => { const n = prompt("Nuevo nombre de la carpeta:", k.nombre); if (n) renombrarCarpeta(k.id, n); }}><Pencil size={13} /> Renombrar</button>
                            <button onClick={() => { if (confirm(`¿Borrar la carpeta «${k.nombre}»? (las cuadrículas y concesiones no se borran del mapa)`)) borrarCarpeta(k.id); }}><Trash2 size={13} /> Borrar</button>
                          </div>
                          <div className="generales">
                            <small><FolderOpen size={13} /> Documentos generales de la carpeta (boletines, informes, contratos…)</small>
                            {listaAdjuntos(k, null, k.adjuntos)}
                          </div>
                          {!k.celdas.length && !k.concesiones?.length && (
                            <p className="vacio">Vacía. Toca una cuadrícula del mapa → «★ Guardar en carpeta», o elige una concesión → «Guardar en carpeta».</p>
                          )}
                          {k.celdas.map((g) => {
                            const c = celda25(g.codigo);
                            const d = g.datos;
                            const cuenta = (cl: string) => d?.zonas.filter((z) => z.clase === cl).length ?? 0;
                            return (
                              <div key={g.codigo} className="celda-guardada">
                                <div className="fila">
                                  <b>{g.codigo}</b>
                                  {c && <span className="km">{formatoKm(km((c.norte + c.sur) / 2, (c.oeste + c.este) / 2))}</span>}
                                </div>
                                <div className="meta">
                                  {!d ? "Sin analizar todavía"
                                    : `A${cuenta("A")} B${cuenta("B")} C${cuenta("C")}`
                                      + (d.sentinel ? "" : " · sin Sentinel-2")
                                      + (d.libres?.util_pct != null ? ` · ${d.libres.util_pct} % utilizable` : "")}
                                </div>
                                {d && d.zonas.filter((z) => z.clase !== "C").slice(0, 4).map((z, i) => (
                                  <div key={i} className="meta">
                                    <span className="btn-libres" style={{ background: COLOR_CLASE[z.clase as "A" | "B" | "C"] }}>{z.clase}</span>
                                    {z.unidad} · {z.area_ha} ha{z.limpia != null ? ` · ${z.limpia} % limpia` : ""}
                                  </div>
                                ))}
                                <textarea
                                  defaultValue={g.nota}
                                  placeholder="Notas: acceso, propietario, observaciones de campo, muestras tomadas…"
                                  onBlur={(e) => { if (e.target.value !== g.nota) notaDeCelda(k.id, g.codigo, e.target.value); }}
                                />
                                {d?.restricciones && d.restricciones.length > 0 && (
                                  <div className={`restr-zona ${d.restricciones.some((r) => r.nivel === "prohibido" && r.pct >= 0.5) ? "prohibido" : "restringido"}`}>
                                    {d.restricciones.slice(0, 2).map((r) => `${r.nivel === "prohibido" ? "⛔" : "⚠"} ${r.nombre} ${r.pct} %`).join(" · ")}
                                    {d.restricciones.length > 2 ? ` · +${d.restricciones.length - 2}` : ""}
                                  </div>
                                )}
                                {g.biblio && g.biblio.boletines.length > 0 && (
                                  <div className="meta">
                                    <BookMarked size={13} /> {g.biblio.boletines.slice(0, 2).map((b, i) => (
                                      <a key={i} href={b.url} target="_blank" rel="noopener noreferrer">{b.cita}</a>
                                    )).reduce<ReactNode[]>((acc, el, i) => (i ? [...acc, " · ", el] : [el]), [])}
                                    {g.biblio.memorias.length ? ` · ${g.biblio.memorias.length} memoria(s)` : ""}
                                  </div>
                                )}
                                {listaAdjuntos(k, g.codigo, g.adjuntos)}
                                <div className="botones-celda">
                                  <button className="primario" disabled={!c || fase === "buscando" || cargandoS2}
                                    onClick={() => { if (c) { setVerCatalogo(false); analizarCelda(c, d ? !!d.sentinel : modoS2); } }}>
                                    {d ? "Abrir" : "Analizar"}
                                  </button>
                                  <button disabled={!c} onClick={() => c && setOfertaMapa({ carpetaId: k.id, celda: c })}><IconoMapa size={13} /> Mapa geológico</button>
                                  <button onClick={() => quitarDeCarpeta(k.id, g.codigo)}>Quitar</button>
                                </div>
                              </div>
                            );
                          })}
                          {(k.concesiones?.length ?? 0) > 0 && <div className="sub-carpeta"><Pickaxe size={13} /> Concesiones ({k.concesiones!.length})</div>}
                          {(k.concesiones ?? []).map((g) => {
                            const d = g.datos;
                            const cuenta = (cl: string) => d?.zonas.filter((z) => z.clase === cl).length ?? 0;
                            const [o, s0, e0, n0] = g.conc.bbox;
                            return (
                              <div key={g.clave} className="celda-guardada conc-guardada">
                                <div className="fila">
                                  <b><Pickaxe size={13} /> {g.conc.nombre}</b>
                                  <span className="km">{formatoKm(km((s0 + n0) / 2, (o + e0) / 2))}</span>
                                </div>
                                <div className="meta">
                                  <span className="mono">{g.conc.codigo}</span> · {g.conc.estado} · {g.conc.ha_poligono.toLocaleString("es-PE")} ha
                                  {g.conc.titular ? ` · ${g.conc.titular}` : ""}{g.conc.celdas.length ? ` · ${g.conc.celdas.map((x) => x.codigo).join(", ")}` : ""}
                                </div>
                                <div className="meta">
                                  {!d ? "Sin analizar todavía" : `A${cuenta("A")} B${cuenta("B")} C${cuenta("C")}` + (d.sentinel ? "" : " · sin Sentinel-2")}
                                </div>
                                {d && d.zonas.filter((z) => z.clase !== "C").slice(0, 4).map((z, i) => (
                                  <div key={i} className="meta">
                                    <span className="btn-libres" style={{ background: COLOR_CLASE[z.clase as "A" | "B" | "C"] }}>{z.clase}</span>
                                    {z.unidad} · {z.area_ha} ha{z.limpia != null ? ` · ${z.limpia} % limpia` : ""}
                                  </div>
                                ))}
                                <textarea
                                  defaultValue={g.nota}
                                  placeholder="Notas: titular, negociación, visita de campo, muestras tomadas…"
                                  onBlur={(e) => { if (e.target.value !== g.nota) notaDeConc(k.id, g.clave, e.target.value); }}
                                />
                                {d?.restricciones && d.restricciones.length > 0 && (
                                  <div className={`restr-zona ${d.restricciones.some((r) => r.nivel === "prohibido" && r.pct >= 0.5) ? "prohibido" : "restringido"}`}>
                                    {d.restricciones.slice(0, 2).map((r) => `${r.nivel === "prohibido" ? "⛔" : "⚠"} ${r.nombre} ${r.pct} %`).join(" · ")}
                                    {d.restricciones.length > 2 ? ` · +${d.restricciones.length - 2}` : ""}
                                  </div>
                                )}
                                {listaAdjuntos(k, g.clave, g.adjuntos)}
                                <div className="botones-celda">
                                  <button className="primario" disabled={fase === "buscando" || cargandoS2} onClick={() => abrirConcGuardada(g)}>
                                    {d ? "Abrir" : "Ver en el mapa"}
                                  </button>
                                  <button onClick={() => quitarConcDeCarpeta(k.id, g.clave)}>Quitar</button>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  );
                })}
              </>
            )}
            {pestanaCat === "mias" && (
              <>
                <p className="nota">
                  Cuadrículas que ya analizaste, de la mejor a la peor: más hectáreas de Prioridad libre (verde), luego más zonas A y B.
                  En el mapa quedan marcadas con ✓. Las que dicen <b>guardado</b> se abren al instante y sin gastar créditos,
                  aunque cierres la app.
                </p>
                {guardados.size > 0 && (
                  <div className="guardado-s2">
                    <span><HardDrive size={13} /> {guardados.size} análisis guardado(s) en este dispositivo{espacioMB != null ? ` · la app usa ~${espacioMB} MB` : ""}.</span>
                    <div className="botones-celda">
                      <button onClick={() => {
                        if (confirm(`¿Borrar los ${guardados.size} análisis guardados (imágenes satelitales incluidas)? El historial y las carpetas se conservan.`)) {
                          [...guardados].forEach((c) => { olvidarAnalisis(c); });
                        }
                      }}><Trash2 size={13} /> Borrar todos los análisis guardados</button>
                    </div>
                  </div>
                )}
                {!historial.length && <p className="vacio">Aún no analizas ninguna. Toca una cuadrícula del mapa.</p>}
                {[...historial]
                  .sort((a, b) => ((b.haLibre ?? -1) - (a.haLibre ?? -1)) || (b.A - a.A) || (b.B - a.B) || ((b.haAB ?? 0) - (a.haAB ?? 0)))
                  .map((h) => {
                    const c = celda25(h.codigo);
                    const mejor = h.A ? "A" : h.B ? "B" : h.C ? "C" : null;
                    return (
                      <div key={h.codigo} className="item" onClick={() => { if (c) { setVerCatalogo(false); analizarCelda(c, h.sentinel); } }}>
                        <span className="badge" style={{ background: mejor ? COLOR_CLASE[mejor] : "#94a3b8" }}>{mejor ?? "–"}</span>
                        <div className="cuerpo">
                          <b>{h.codigo}</b> <small>{etiquetaResumen(h)}</small>
                          {c && <span className="km">{formatoKm(km((c.norte + c.sur) / 2, (c.oeste + c.este) / 2))}</span>}
                          <div className="meta">
                            {h.haLibre != null ? `★ ${Math.round(h.haLibre).toLocaleString("es-PE")} ha libres · ${Math.round(h.haNeg ?? 0).toLocaleString("es-PE")} ha en concesión` : "Prioridad libre: abre la cuadrícula para calcularla"}
                            {h.sentinel ? " · con Sentinel-2" : " · sin Sentinel-2 (sin descontar hierro ni arcilla)"}
                          </div>
                          {guardados.has(h.codigo) && (
                            <div className="meta">
                              <span className="chip-dato ok"><HardDrive size={11} /> guardado</span>{" "}
                              <button className="enlace" onClick={(e) => {
                                e.stopPropagation();
                                if (confirm(`¿Borrar el análisis guardado de ${h.codigo}?`)) olvidarAnalisis(h.codigo);
                              }}>borrar</button>
                            </div>
                          )}
                          {h.formaciones.length > 0 && (
                            <div className="meta">{h.formaciones.map((id) => formaciones.find((f) => f.id === id)?.nombre ?? id).join(" · ")}</div>
                          )}
                          <div className="meta">{new Date(h.fecha).toLocaleString("es-PE", { dateStyle: "short", timeStyle: "short" })}</div>
                        </div>
                      </div>
                    );
                  })}
                {historial.length > 0 && (
                  <button className="enlace" onClick={() => { if (confirm("¿Borrar el historial de cuadrículas analizadas?")) borrarHistorial(); }}>
                    Borrar historial
                  </button>
                )}
              </>
            )}
            {pestanaCat === "formaciones" && (
              <>
                <p className="nota">
                  Elige una: el mapa muestra <b>solo sus afloramientos</b> en todo el Perú (geología 1:50 000 de INGEMMET)
                  y, si ya buscaste, la lista de resultados se filtra a ella.
                </p>
                {formacionSel?.id.startsWith("texto:") && (
                  <div className="item formacion on">
                    <span className="check">✓</span>
                    <div className="cuerpo">
                      <b>Búsqueda: {formacionSel.nombre}</b>
                      <div className="lito">{formacionSel.descripcion}</div>
                      {formacionSel.nota && <div className="meta alerta">{formacionSel.nota}</div>}
                      <div className="hojas">
                        {cargandoHojas && <span className="meta">Buscando dónde aparece…</span>}
                        {hojasForm && (
                          <>
                            <div className="meta">Aparece en <b>{hojasForm.length}</b> hojas 1:50 000 · de la más cercana a la fábrica:</div>
                            <div className="chips">
                              {hojasOrdenadas.slice(0, 40).map((h) => (
                                <button key={h.hoja} onClick={() => irAHoja(h.hoja)} title={`${h.poligonos} polígonos`}>
                                  {h.celda?.codigo ?? h.hoja} <small>{formatoKm(h.km)}</small>
                                </button>
                              ))}
                            </div>
                          </>
                        )}
                        <button className="enlace" onClick={() => elegirFormacion(null)}>Quitar búsqueda</button>
                      </div>
                    </div>
                  </div>
                )}
                {!formaciones.length && <p className="vacio">Cargando catálogo…</p>}
                {TIPOS_FORMACION.map(({ tipo, titulo }) => (
                  <div key={titulo}>
                    <div className="grupo">{titulo}</div>
                    {formaciones.filter((f) => tipo.includes(f.tipo)).map((f) => {
                      const on = formacionSel?.id === f.id;
                      return (
                        <div key={f.id} className={`item formacion ${on ? "on" : ""}`} onClick={() => elegirFormacion(on ? null : f)}>
                          <span className="check">{on ? "✓" : ""}</span>
                          <div className="cuerpo">
                            <b>{f.nombre}</b>
                            <div className="meta">{[f.edad, f.region].filter(Boolean).join(" · ")}</div>
                            <div className="lito">{f.descripcion}</div>
                            {on && (
                              <div className="hojas" onClick={(e) => e.stopPropagation()}>
                                {cargandoHojas && <span className="meta">Buscando dónde aparece…</span>}
                                {hojasForm && (
                                  <>
                                    <div className="meta">
                                      Aparece en <b>{hojasForm.length}</b> hojas 1:50 000 · de la más cercana a la fábrica:
                                    </div>
                                    <div className="chips">
                                      {hojasOrdenadas.slice(0, 40).map((h) => (
                                        <button key={h.hoja} onClick={() => irAHoja(h.hoja)} title={`${h.poligonos} polígonos`}>
                                          {h.celda?.codigo ?? h.hoja} <small>{formatoKm(h.km)}</small>
                                        </button>
                                      ))}
                                    </div>
                                    {hojasOrdenadas.length > 40 && <div className="meta">…y {hojasOrdenadas.length - 40} más lejos.</div>}
                                  </>
                                )}
                              </div>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ))}
              </>
            )}

          </div>
        </div>
      )}

      {verLaminas && celdaArea && res && (
        <Laminas key={verLaminas} informe={verLaminas === "informe"} celda={celdaArea}
          concesion={celdaArea.escala === "CONC" || tocaCelda(concesion, celdaArea.codigo) ? concesion : null}
          concesion3d={concesion && (celdaArea.escala === "CONC" || tocaCelda(concesion, celdaArea.codigo)) ? concesion : null}
          analisis3d={obtenerAnalisis} geologia3d={geoConcVigente?.estado === "ok" ? geoConcVigente.datos : undefined} res={res} s2={s2Laminas} materia={materiaSel.nombre} materiaId={materiaSel.id}
          ambitoUnidades={indicesPorUnidad && capasUnidad ? [...unidadesPrio] : null} fabrica={fabrica} opacidades={opac}
          emit={emitRes?.codigo === celdaArea.codigo ? emitRes.m : null}
          observaciones={obsDePuntos(misPuntos.puntos)}
          nombreMateria={(id) => materiales.find((m) => m.id === id)?.nombre ?? id}
          mejorZona={(() => {
            if (!prioLibre) return null;
            const m = res.afloramientos.filter((a) => a.clase !== "C").map((a) => ({ unidad: a.unidad, ha: prioLibre.porZona[a.id]?.haLibre ?? 0 }))
              .sort((x, y) => y.ha - x.ha)[0];
            return m && m.ha > 0 ? m : null;
          })()}
          unidadesPrio={[...unidadesPrio].map((nombre) => {
            const zs = zonasElegidas.filter((a) => a.unidad === nombre);
            const suma = (k: "haLibre" | "haNegociable") => (prioLibre ? zs.reduce((s, a) => s + (prioLibre.porZona[a.id]?.[k] ?? 0), 0) : null);
            return { nombre, libre: suma("haLibre"), negociable: suma("haNegociable"), pasa: prioUnidades[nombre]?.pctPasa ?? null };
          })}
          petitorio100={c100Final}
          perfil={perfilPuntos.length === 2 && lineaEnArea(perfilPuntos, celdaArea) ? { linea: perfilPuntos, ...ajustesPerfil } : null}
          geologiaLibre={geoLibre ? { url: geoLibre.url, bbox: geoLibre.bbox, libre: geoLibre.haLibre, negociable: geoLibre.haNegociable,
            noApto: geoLibre.haNoApto, extinguido: geoLibre.haExtinguido, libreRestr: geoLibre.haLibreRestr, negRestr: geoLibre.haNegRestr, sinSatelite: true, unidades: [...unidadesPrio] } : null}
          prioridadNdvi={prioNdvi ? { url: prioNdvi.url, bbox: prioNdvi.bbox, libre: prioNdvi.haLibre, negociable: prioNdvi.haNegociable,
            noApto: prioNdvi.haNoApto, extinguido: prioNdvi.haExtinguido, libreRestr: prioNdvi.haLibreRestr, negRestr: prioNdvi.haNegRestr, sinSatelite: false, unidades: [...unidadesPrio] } : null}
          prioridadLibre={prioLibre ? { url: prioLibre.url, bbox: prioLibre.bbox, libre: prioLibre.haLibre, negociable: prioLibre.haNegociable,
            noApto: prioLibre.haNoApto, extinguido: prioLibre.haExtinguido, libreRestr: prioLibre.haLibreRestr, negRestr: prioLibre.haNegRestr, sinSatelite: prioLibre.sinSatelite, unidades: [...unidadesPrio] } : null}
          ruta={(() => {
            // 1) la ruta abierta · 2) la última trazada en esta cuadrícula (aunque se haya cerrado el panel) · 3) la última
            // trazada DENTRO del área (27/12/2026: al analizar una concesión o un petitorio el código del área no es el de
            // una cuadrícula 1:25 000 y el punto de la ruta no llegaba a sus láminas)
            const c = celdaArea;
            const dentro = (d: { lat: number; lon: number }) => d.lat >= c.sur && d.lat <= c.norte && d.lon >= c.oeste && d.lon <= c.este;
            const cands = [destino, destinosCelda[c.codigo], ...Object.values(destinosCelda).reverse().filter(dentro)]
              .filter(Boolean) as { lat: number; lon: number }[];
            for (const d of cands) {
              const r = rutas[claveRuta(d.lat, d.lon)];
              if (r && r !== "cargando" && !("error" in r) && "bloques" in r) {
                return { ruta: r, destino: { lat: d.lat, lon: d.lon, nombre: `Punto en ${celdaEn(d.lat, d.lon, "25K").codigo}` } };
              }
            }
            return null;
          })()}
          guardar={(b, n) => guardarResultado(b, n, celdaArea.codigo)} destino={destinoResultados(celdaArea.codigo)}
          rutaAuto={async () => {
            // 3) sin ruta trazada: desde la planta hasta la zona elegida con más ha libres (o el centro de la cuadrícula)
            const z = prioLibre ? [...zonasElegidas].sort((x, y) => (prioLibre.porZona[y.id]?.haLibre ?? 0) - (prioLibre.porZona[x.id]?.haLibre ?? 0))[0] : undefined;
            const lat = z ? z.centro[1] : (celdaArea.norte + celdaArea.sur) / 2;
            const lon = z ? z.centro[0] : (celdaArea.oeste + celdaArea.este) / 2;
            const k = claveRuta(lat, lon);
            const ya = rutas[k];
            const r = ya && ya !== "cargando" && !("error" in ya) && "bloques" in ya ? ya : await api.ruta(fabrica, lat, lon);
            setRutas((x) => ({ ...x, [k]: r }));
            recordarDestino(lat, lon);
            const nombre = z ? `${z.unidad.replace(/^Grupo [^-]+ - /, "").replace(/^Formación /, "Fm. ")} (${celdaArea.codigo})` : `Centro de ${celdaArea.codigo}`;
            return { ruta: r, destino: { lat, lon, nombre } };
          }}
          onCerrar={() => setVerLaminas(false)} />
      )}

      {verSIG && celdaArea && res && (
        <ExportarSIG celda={celdaArea} zonas={res.afloramientos} prioridad={prioLibre ? { url: prioLibre.url, bbox: prioLibre.bbox } : null}
          guardar={(b, n) => guardarResultado(b, n, celdaArea.codigo)} destino={destinoResultados(celdaArea.codigo)}
          onCerrar={() => setVerSIG(false)} />
      )}

      {verResp && <Respaldo onCerrar={() => setVerResp(false)} />}
      {verVig && (
        <PanelVigilancia st={vig} geocatmin={servicios.geocatmin} onCerrar={() => setVerVig(false)}
          onIr={(anillo) => mapaRef.current?.encuadrar(anillo)}
          onAgregarCarpetas={() => {
            let n = 0;
            for (const k of carpetas) for (const g of k.celdas) {
              const c = celda25(g.codigo);
              if (c && !vig.vigila(`c:${c.codigo}`)) { vig.agregar({ id: `c:${c.codigo}`, tipo: "cuadricula", nombre: c.codigo, anillo: celdaComoPoligono(c), propio: false }); n++; }
            }
            return n;
          }} />
      )}

      {verRanking && (() => {
        const irRanking = (codigo: string) => {
          const c = celda25(codigo);
          if (!c) return;
          setResaltado(null);
          mapaRef.current?.encuadrar(celdaComoPoligono(c));
          setCeldaSel(c);
          if (tactil) setVerRanking(false);
        };
        // dolomita / feldespatos: ranking propio (carta 1:50 000 + boletines + química + catastro)
        return MATERIAS_CON_RANKING.includes(materiaId)
          ? <RankingMateria material={materiaId} onCerrar={() => setVerRanking(false)} onMapa={setRankingMapa} onIr={irRanking} />
          : <Ranking onCerrar={() => setVerRanking(false)} onMapa={setRankingMapa} onIr={irRanking} />;
      })()}

      {verBiblio && <Biblioteca onCerrar={() => setVerBiblio(false)} materia={materiaId} nombreMateria={materiaSel?.nombre ?? "la materia prima"}
        onIrLugar={(l) => {
          // 14/12/2026: lugar citado por un boletín → marca, vuela al punto y elige su cuadrícula
          irALugar({ nombre: l.nombre, tipo: `Bol. ${l.codigo}, p. ${l.pagina}`, lat: l.lat, lon: l.lon });
          if (window.matchMedia("(max-width: 899px)").matches) setVerBiblio(false);
        }} onFuentes={() => { setVerBiblio(false); setFuentePunto(null); setVerFuentes(true); }} />}
      {verFuentes && <Fuentes onCerrar={() => { setVerFuentes(false); setFuentePunto(null); }} celda={celdaSel ?? celdaArea} punto={fuentePunto}
        vista={() => mapaRef.current?.vistaComoPoligono() ?? null} onMapa={setFuentesMapa} onSel={setFuenteSel}
        onVer={(d) => {
          if (d.punto) mapaRef.current?.irAPunto(d.punto[0], d.punto[1], 12);
          else if (d.bbox) { const [o, s_, e, n] = d.bbox; mapaRef.current?.encuadrar([[o, s_], [e, s_], [e, n], [o, n]]); }
        }} />}
      {ver3d && concesion && (
        <Suspense fallback={<div className="visor3d"><div className="visor3d-msg">Cargando el visor 3D…</div></div>}>
          <Visor3D concesion={concesion} analisis={obtenerAnalisis} onCerrar={() => setVer3d(false)}
            geologia={geoConcVigente?.estado === "ok" ? geoConcVigente.datos : undefined} />
        </Suspense>
      )}
      {verPerfil && !(tactil && trazandoPerfil) && (
        <PerfilGeologico linea={perfilPuntos} ajustes={ajustesPerfil} onAjustes={setAjustesPerfil} concesion={concesion}
          trazando={trazandoPerfil} onCancelarTrazo={cancelarTrazoPerfil}
          onTrazar={() => { setTrazandoPerfil("A"); setCeldaSel(null); setModoMedir(false); setMedida(null); setModoPunto(false); setModoRuta(false); }}
          onLinea={(l) => { setPerfilPuntos(l); setPerfilDatos(null); }} onResultado={setPerfilDatos}
          puntoRuta={destino ? { lat: destino.lat, lon: destino.lon, nombre: "Destino de la ruta" } : null}
          materiaId={materiaSel.id} materiaNombre={materiaSel.nombre} guardar={guardarResultado}
          onCerrar={() => { setVerPerfil(false); setTrazandoPerfil(null); }} />
      )}
      <Recorridos abierto={verRec} enLinea={enLinea} materiaId={materiaSel.id} materiaNombre={materiaSel.nombre}
        onAbrir={() => setVerRec(true)} onCerrar={() => setVerRec(false)} onEstado={setEstadoRec}
        onEncuadrar={(anillo) => mapaRef.current?.encuadrar(anillo)}
        onCentrar={(lat, lon) => mapaRef.current?.irAPunto(lat, lon, 16)} onAviso={setAviso} />
      {verPuntos && (
        <PanelPuntosGuardados puntos={misPuntos.puntos} enLinea={enLinea} guardando={leyendoGps}
          materiales={materiales} materiaActiva={materiaSel.id}
          onAgregar={(lat, lon, nota) => misPuntos.agregar({ lat, lon, nota, origen: "escrito" })}
          onGuardarAqui={() => void guardarPuntoAqui()} onIr={irAPuntoGuardado} onAnalizar={analizarPuntoGuardado}
          onCambiar={misPuntos.cambiar} onQuitar={misPuntos.quitar}
          onCopiar={(tx) => void copiarTexto(tx).then((ok) => setAviso(ok ? "Coordenadas copiadas." : "No se pudo copiar."))}
          onCerrar={() => setVerPuntos(false)} />
      )}
      {verConc && (
        <PanelConcesion concesion={concesion} actualizando={actConc}
          geo={geoConcVigente} materiaNombre={materiaSel.nombre} onGeologia={calcularGeoConc}
          onManual={async (d) => {
            const c = await api.concesionManual(d);
            setConcesion(c);
            encuadrarConcesion(c);
            setAviso(`${c.nombre} (${c.ha_poligono} ha): ${c.celdas.length === 1 ? `cae en ${c.celdas[0].codigo}` : `toca ${c.celdas.map((x) => x.codigo).join(", ")}`}.`);
          }}
          onCsvGeologia={(d) => void guardarArchivo(new Blob([csvGeologia(d)], { type: "text/csv;charset=utf-8" }), `Geologia_${d.codigo}_${d.nombre.replace(/[^\w-]+/g, "_")}.csv`)}
          onQuitar={() => setConcesion(null)}
          onVer3D={() => { setVer3d(true); if (tactil) setVerConc(false); }}
          onPerfil={() => abrirPerfil(true)}
          onAnalizar={(conS2) => void analizarConcesion(conS2)}
          analizando={fase === "buscando" || cargandoS2}
          onActualizar={() => actualizarConcesion(false)}
          onEncuadrar={() => { if (concesion) encuadrarConcesion(concesion); if (tactil) setVerConc(false); }}
          onIrCelda={(codigo) => {
            const c = celda25(codigo);
            if (!c) return;
            setResaltado(null);
            mapaRef.current?.encuadrar(celdaComoPoligono(c));
            setCeldaSel(c);
            if (tactil) setVerConc(false);
          }}
          onCerrar={() => setVerConc(false)}
          enCarpetas={concesion ? carpetas.filter((k) => (k.concesiones ?? []).some((g) => g.clave === codigoAnalisisConcesion(concesion))).map((k) => k.nombre) : []}
          onGuardarCarpeta={() => { if (concesion) setGuardandoConc(concesion); }}
          titular={titular}
          onElegirDeTitular={(cod) => void elegirConcesion(cod)}
          onQuitarTitular={() => setTitular(null)}
          onEncuadrarTitular={() => {
            const b = titular?.datos?.bbox;
            if (b) mapaRef.current?.encuadrar([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]]);
            if (tactil) setVerConc(false);
          }}
          onCsvTitular={(d) => void guardarArchivo(new Blob([csvTitular(d)], { type: "text/csv;charset=utf-8" }), `Concesiones_${d.titular.replace(/[^\w-]+/g, "_")}.csv`)} />
      )}
      {verSuper && (
        <Supermaduras onCerrar={() => setVerSuper(false)} onMapa={setSuperMapa} unidadInicial={superUnidad}
          onIr={(codigo) => {
            const c = celda25(codigo);
            if (!c) return;
            setResaltado(null);
            mapaRef.current?.encuadrar(celdaComoPoligono(c));
            setCeldaSel(c);
            if (tactil) setVerSuper(false);
          }} />
      )}

      {verPetitorio && (
        <PanelPetitorio st={pet} onCerrar={() => { setVerPetitorio(false); pet.setEligiendo(false); }}
          vigilado={pet.activo ? vig.vigila(`p:${pet.activo.id}`) : false}
          onVigilar={(nombre, anillo) => { if (pet.activo) vig.agregar({ id: `p:${pet.activo.id}`, tipo: "petitorio", nombre, anillo, propio: true }); }}
          onVerCatastro={() => setCapas((c) => ({ ...c, catastro: true, areas_libres: true, restringidas: true }))}
          onComoConcesion={(e) => e.cuadriculas.length && void petitorioComoConcesion(e.cuadriculas, e.nombre,
            `PET-${e.id}`)} />
      )}

      {verMaterias && (
        <EditorMaterias materiales={materiales} materiaId={materiaId}
          onElegir={(id) => { cambiarMateria(id); }}
          onCambio={(lista, elegir) => {
            setMateriales(lista);
            if (elegir && elegir !== materiaId) cambiarMateria(elegir);
            else api.formaciones(materiaId).then(setFormaciones).catch(() => { /* se reintenta al abrir el catálogo */ });
          }}
          onCerrar={() => setVerMaterias(false)} />
      )}

      {/* ---------- buscador ---------- */}
      <div className={sugerir ? "buscador abierto" : "buscador"}>
        <div className="marca" title="Prospector RMI · exploración de rocas y minerales industriales">
          <svg className="logo" viewBox="0 0 40 40" width="36" height="36" aria-hidden="true">
            <defs>
              <linearGradient id="lg-fondo" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#1d2c40" /><stop offset="1" stopColor="#0a121c" /></linearGradient>
              <linearGradient id="lg-borde" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#f3c98f" /><stop offset=".5" stopColor="#a8692f" /><stop offset="1" stopColor="#f3c98f" /></linearGradient>
              <linearGradient id="lg-cara1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#f4fbff" /><stop offset="1" stopColor="#9fd3ff" /></linearGradient>
              <linearGradient id="lg-cara2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#bfe3ff" /><stop offset="1" stopColor="#4f9be8" /></linearGradient>
              <linearGradient id="lg-cara3" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#7fbdf2" /><stop offset="1" stopColor="#2d6fc0" /></linearGradient>
              <clipPath id="lg-rec"><rect x="1.5" y="1.5" width="37" height="37" rx="10" /></clipPath>
            </defs>
            <rect x="1.5" y="1.5" width="37" height="37" rx="10" fill="url(#lg-fondo)" />
            <g clipPath="url(#lg-rec)">
              <path d="M0 29 C8 26.5 14 30 21 28 S33 25.5 40 27.5 L40 40 L0 40 Z" fill="#7a4b22" />
              <path d="M0 32.5 C9 30 15 33.5 22 31.5 S34 29.5 40 31 L40 40 L0 40 Z" fill="#a8692f" />
              <path d="M0 36 C8 34 16 37 23 35.2 S34 33.5 40 34.8 L40 40 L0 40 Z" fill="#d9a066" />
            </g>
            <path d="M9 17 L12 14 L14 16.5 L14 27.5 L11 29.5 L8.2 27.5 L8.2 18.5 Z" fill="url(#lg-cara3)" opacity=".85" />
            <path d="M9 17 L12 14 L11.6 18 L8.2 18.5 Z" fill="#cfe9ff" opacity=".8" />
            <path d="M28.5 15.5 L31.5 18.5 L31.5 27.5 L29 29.5 L26 27.5 L26 18 Z" fill="url(#lg-cara3)" opacity=".75" />
            <path d="M28.5 15.5 L31.5 18.5 L29.2 19.6 L28.5 16.8 Z" fill="#cfe9ff" opacity=".75" />
            <path d="M20 5.5 L25.5 11 L25.5 25 L20 29 L14.5 25 L14.5 11 Z" fill="url(#lg-cara2)" />
            <path d="M20 5.5 L25.5 11 L22 12.5 L20 7.5 Z" fill="url(#lg-cara1)" opacity=".9" />
            <path d="M14.5 11 L20 5.5 L20 7.5 L18 12.5 Z" fill="#e8f5ff" opacity=".85" />
            <path d="M18 12.5 L22 12.5 L22 27.6 L20 29 L18 27.6 Z" fill="url(#lg-cara1)" />
            <path d="M22 12.5 L25.5 11 L25.5 25 L22 27.6 Z" fill="url(#lg-cara3)" />
            <path d="M20 5.5 L25.5 11 L25.5 25 L20 29 L14.5 25 L14.5 11 Z" fill="none" stroke="#0b1a2b" strokeOpacity=".55" strokeWidth=".8" strokeLinejoin="round" />
            <circle cx="28.5" cy="8.5" r="1.1" fill="#fff" opacity=".9" />
            <rect x="1.5" y="1.5" width="37" height="37" rx="10" fill="none" stroke="url(#lg-borde)" strokeWidth="1.2" />
          </svg>
          <span className="marca-txt"><b>PROSPECTOR<em>RMI</em></b><small>Exploración de no metálicos</small></span>
        </div>
        <div className="busqueda">
        <div className="caja">
          <span className="lupa" aria-hidden="true"><svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg></span>
          <input
            value={texto}
            placeholder="Lugar, formación, cuadrícula o concesión (Huaral, Chimú, 25i1-NO, 010126607)"
            onFocus={() => setSugerir(true)}
            onChange={(e) => { setTexto(e.target.value); setSugerir(true); }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && sugerencias[0]) sugerencias[0].accion();
              if (e.key === "Escape") setSugerir(false);
            }}
          />
          {(texto || formacionSel || resaltado) && (
            <button className="limpiar" title="Limpiar búsqueda y filtro" onClick={() => {
              setTexto(""); setSugerir(true); setResaltado(null); mapaRef.current?.marcarLugar(null);
              if (formacionSel) elegirFormacion(null);
            }}>×</button>
          )}
          <button className="chip-materia" title="Materia prima: elegir o crear" onClick={() => { setSugerir(false); setVerMaterias(true); }}>
            <FlaskConical size={15} /> <span>{materiaSel.nombre}</span>
          </button>
        </div>
        {sugerir && (
          <div className="sugerencias">
            {sugerencias.map((s) => (
              <div key={s.clave} className="sug" onClick={s.accion}>
                <span className={`ico ${ICONO_SUG[s.icono]?.[1] ?? ""}`}>{ICONO_SUG[s.icono]?.[0] ?? s.icono}</span>
                <div><b>{s.titulo}</b><small>{s.sub}</small></div>
              </div>
            ))}
            {!texto.trim() && (
              <div className="tabla-rapida">
                <div className="grupo">Mostrar solo esto en el mapa</div>
                {TIPOS_FORMACION.map(({ tipo, titulo }) => (
                  <div key={titulo} className="fila-rapida">
                    <small>{titulo}</small>
                    <div className="chips">
                      {[...(tipo.includes("Roca") ? [{ id: "_silice", nombre: "Arena silícea (todo lo silíceo)" } as Formacion] : []),
                        ...formaciones.filter((f) => tipo.includes(f.tipo))].map((f) => (
                        <button key={f.id} className={formacionSel?.id === f.id ? "on" : ""} onClick={() => {
                          if (f.id === "_silice") { filtrarPorTexto("arena silícea"); return; }
                          setSugerir(false); setTexto(f.nombre); elegirFormacion(f);
                        }}>
                          {f.nombre.replace(/ \(.*\)$/, "")}
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
                <div className="grupo">Ir a un cuadrángulo</div>
                <small className="ayuda-cod">
                  Escribe el código: <b>27-k</b> (hoja 1:100 000), <b>27k4</b> (1:50 000), <b>27k4-NO</b> (cuadrícula 1:25 000),
                  {" "}<b>25i-NO</b> (cuadrante NO de 25-i) o el nombre de la hoja (<b>Chincha</b>, <b>Lima</b>…).
                </small>
              </div>
            )}
            <div className="cerrar-sug" onClick={() => setSugerir(false)}>cerrar</div>
          </div>
        )}
        </div>
        <div className="servicios" aria-label="Estado de los servicios" role="button" style={{ cursor: "pointer" }}
          title={`Servidor: ${API_URL} · tocar para cambiarlo`} onClick={cambiarServidor}>
          {([["INGEMMET", servicios.geocatmin, "GEOCATMIN de INGEMMET (geología, concesiones, áreas protegidas)"],
             ["Sentinel-2", servicios.sentinel, "Imágenes Sentinel-2 (Copernicus)"],
             ["SIDEMCAT", servicios.sidemcat, "SIDEMCAT de INGEMMET (derechos mineros y reporte con coordenadas)"]] as const).map(([n, ok, d]) => {
            // ámbar = INGEMMET principal caído con su servidor de respaldo en línea (geología y áreas protegidas sí; catastro no)
            const parcial = n === "INGEMMET" && ok === false && !!servicios.respaldo;
            return (
            <span key={n} className={`servicio ${ok === null ? "dudoso" : ok ? "ok" : parcial ? "parcial" : "caido"}`}
              title={parcial ? "GEOCATMIN de INGEMMET: el servidor principal NO responde; se usa su servidor de respaldo para la geología, las áreas protegidas y las comunidades. El catastro minero (concesiones y áreas libres) no está en el respaldo."
                : `${d}: ${ok === null ? "sin datos" : ok ? "en línea" : `NO responde${n === "SIDEMCAT" && servicios.sidemcatMotivo ? ` (${servicios.sidemcatMotivo})` : ""}`}`}>
              <i /> <span>{n}</span>
            </span>
            );
          })}
        </div>
      </div>

      {/* ---------- botones flotantes ---------- */}
      <div className={`flotantes${barraPlegada ? " plegada" : ""}${masAbierto ? " mas-abierto" : ""}`}
        onClick={(e) => {
          // en la hoja «Más» del celular: elegir una herramienta la cierra (salvo el propio botón Más/Cerrar)
          const b = (e.target as HTMLElement).closest("button");
          if (masAbierto && b && !b.classList.contains("solo-cel") && !b.classList.contains("plegar-barra")) setMasAbierto(false);
        }}>
        <button className="plegar-barra" title={barraPlegada ? "Mostrar herramientas" : "Plegar herramientas (más mapa a la vista)"}
          aria-label={barraPlegada ? "Mostrar herramientas" : "Plegar herramientas"} onClick={() => plegarBarra(!barraPlegada)}>
          {barraPlegada ? <ChevronLeft size={20} /> : <ChevronRight size={18} />}
        </button>
        {!barraPlegada && <>
        <button aria-label="Capas" data-desc="Geología, catastro, áreas protegidas y satélite" className={verCapas ? "activo" : ""} onClick={() => setVerCapas((v) => !v)}><Layers size={20} /></button>
        <button aria-label="Ranking nacional" data-desc="Las mejores cuadrículas del Perú para la materia prima"
          className={verRanking ? "activo" : ""}
          onClick={() => { setVerRanking((v) => !v); setVerSuper(false); setVerBiblio(false); setVerFuentes(false); setVerCapas(false); setVerBarrido(false); setVerPetitorio(false); }}><Trophy size={20} /></button>
        {esSilice && (
          <button aria-label="Unidades supermaduras" data-desc="Arenas y areniscas casi solo de cuarzo · 51 boletines"
            className={verSuper ? "activo" : ""}
            onClick={() => { setVerSuper((v) => !v); setSuperUnidad(null); setVerBiblio(false); setVerFuentes(false); setVerRanking(false); setVerCapas(false); setVerBarrido(false); setVerPetitorio(false); }}><Gem size={20} /></button>)}
        <button aria-label="Concesión" data-desc="Un derecho minero por código, nombre o coordenadas UTM"
          className={verConc ? "secundario activo campana" : "secundario campana"}
          onClick={() => { setVerConc((v) => !v); setVerBiblio(false); setVerFuentes(false); setVerSuper(false); setVerRanking(false); setVerCapas(false); setVerBarrido(false); setVerPetitorio(false); }}>
          <Pickaxe size={20} />{concesion && <span className="insignia">1</span>}
        </button>
        <button aria-label="Marcar punto" data-desc="Toca el mapa: enlaces de Google Maps y coordenadas"
          className={modoPunto ? "activo-ruta" : ""}
          onClick={() => { setModoPunto((v) => !v); setModoRuta(false); setModoMedir(false); setCeldaSel(null); }}><MapPinPlus size={20} /></button>
        <button aria-label="Guardar mi punto" data-desc="Guarda dónde estás (sirve sin internet) para analizarlo después"
          className={verPuntos ? "activo" : ""} onClick={() => setVerPuntos((v) => !v)}>
          <BookmarkPlus size={20} />{misPuntos.puntos.some((x) => !x.analizado) && <span className="insignia">{misPuntos.puntos.filter((x) => !x.analizado).length}</span>}
        </button>
        <button aria-label="Recorrido" data-desc="Graba tu camino con el GPS (sirve sin señal) y toma fotos y videos ubicados, con brújula"
          className={verRec ? "activo" : ""} onClick={() => { setVerRec((v) => !v); setVerPuntos(false); }}>
          <Footprints size={20} />{estadoRec && <span className={`insignia-rec ${estadoRec}`} aria-label={estadoRec === "grabando" ? "grabando" : "en pausa"} />}
        </button>
        <button aria-label="Medir distancia a la carretera" data-desc="Distancia en línea recta a la vía más cercana"
          className={modoMedir ? "activo-ruta" : ""}
          onClick={() => { setModoMedir((v) => { if (v) setMedida(null); return !v; }); setModoPunto(false); setModoRuta(false); setCeldaSel(null); }}><Ruler size={20} /></button>
        <button aria-label="Ruta por carretera" data-desc="Desde la planta: pista, trocha y a pie" className={modoRuta ? "activo-ruta" : ""}
          onClick={() => { setModoRuta((v) => !v); setModoPunto(false); setCeldaSel(null); }}><Route size={20} /></button>
        <button aria-label="Petitorio minero" data-desc="Pasos del trámite y cuadrículas de 100 ha" className={verPetitorio ? "secundario activo" : "secundario"}
          onClick={() => { setVerPetitorio((v) => !v); setVerSuper(false); setVerCapas(false); setVerBarrido(false); }}><ClipboardCheck size={20} /></button>
        <span className="sep secundario" />
        <button className="secundario" aria-label="Mapa base" data-desc={`Ahora: ${base === "satelite" ? "satélite" : base === "relieve" ? "relieve sombreado" : "topográfico"} · toca para cambiar`}
          onClick={() => {
            const sig = base === "satelite" ? "relieve" : base === "relieve" ? "mapa" : "satelite";
            setBase(sig);
            setAviso(`Mapa base: ${sig === "satelite" ? "satélite" : sig === "relieve" ? "relieve sombreado" : "topográfico"}`);
          }}>
          {base === "satelite" ? <Satellite size={20} /> : base === "relieve" ? <Mountain size={20} /> : <IconoMapa size={20} />}
        </button>
        <button
          aria-label="Mi ubicación" data-desc={siguiendo ? (centrarGps ? "Toca para dejar de seguir" : "Toca para volver a centrar") : "GPS en vivo con la dirección hacia donde miras"} className={siguiendo ? (centrarGps ? "activo-gps" : "activo-gps suelto") : ""} onClick={miUbicacion}><LocateFixed size={20} /></button>
        <button className="secundario" aria-label="Ir a la fábrica" data-desc="Planta de San Vicente de Cañete" onClick={() => {
          setCapas((c) => ({ ...c, fabrica: true }));
          mapaRef.current?.irAPunto(fabrica[0], fabrica[1], 12);
        }}><Factory size={20} /></button>
        {/* DE USO OCASIONAL (25/12/2026, pedido del usuario): ocultas en «Más», también en la laptop (ahí se abren en
            una columna al lado, para no alargar la barra); se ven solas mientras su panel está abierto */}
        <div className="grupo-oculto">
        <span className="sep oculto" />
        <button aria-label="Carpetas y formaciones" data-desc="Cuadrículas y concesiones guardadas ★ y catálogo de formaciones" className={verCatalogo ? "oculto activo" : "oculto"}
          onClick={() => { setVerCatalogo((v) => !v); setVerCapas(false); }}><Library size={20} /></button>
        <button aria-label="Vigilancia del catastro" data-desc="Avisos de petitorios nuevos y cambios de estado" className={verVig ? "oculto activo campana" : "oculto campana"}
          onClick={() => { setVerVig((v) => !v); setVerCapas(false); setVerRanking(false); setVerSuper(false); setVerPetitorio(false); setVerBarrido(false); }}>
          <Bell size={20} />{vig.noLeidas > 0 && <span className="insignia">{vig.noLeidas}</span>}
        </button>
        <button aria-label="Biblioteca de boletines" data-desc="Busca palabras en todos los boletines de INGEMMET"
          className={verBiblio ? "oculto activo" : "oculto"}
          onClick={() => { setVerBiblio((v) => !v); setVerFuentes(false); setFuentePunto(null); setVerSuper(false); setVerRanking(false); setVerCapas(false); setVerBarrido(false); setVerPetitorio(false); }}><BookText size={20} /></button>
        <button aria-label="Fuentes de información" data-desc="Documentos de donde sale la información y el área del Perú que estudia cada uno"
          className={verFuentes ? "oculto activo" : "oculto"}
          onClick={() => { setVerFuentes((v) => !v); setFuentePunto(null); setVerBiblio(false); setVerSuper(false); setVerRanking(false); setVerCapas(false); setVerBarrido(false); setVerPetitorio(false); setVerVig(false); }}><LibraryBig size={20} /></button>
        <button aria-label="Barrido de región" data-desc="Puntúa muchas cuadrículas a la vez, sin créditos" className={verBarrido ? "oculto activo-barrido" : "oculto"}
          onClick={() => { setVerBarrido((v) => !v); setVerSuper(false); setVerCapas(false); }}><Radar size={20} /></button>
        <button aria-label="Perfil geológico" data-desc="Corte A–A' con buzamiento aparente, fallas e intrusivos"
          className={verPerfil || trazandoPerfil ? "oculto activo" : "oculto"} onClick={() => abrirPerfil()}><Spline size={20} /></button>
        <button aria-label="Copia de seguridad" data-desc="Guarda carpetas, análisis y adjuntos en un archivo (para Google Drive)"
          className={verResp ? "oculto activo" : "oculto"}
          onClick={() => { setVerResp((v) => !v); setVerVig(false); setVerCapas(false); setVerRanking(false); setVerSuper(false); setVerPetitorio(false); }}>
          <DatabaseBackup size={20} />{!verResp && respaldoPendiente() && <span className="insignia punto" />}</button>
        </div>
        <button className={masAbierto ? "solo-cel mas-btn activo" : "solo-cel mas-btn"} aria-label={masAbierto ? "Cerrar" : "Más herramientas"}
          data-desc={masAbierto ? "Ocultar las herramientas de uso ocasional" : "Carpetas, vigilancia del catastro, biblioteca, fuentes de información, barrido de región, perfil geológico y copia de seguridad"}
          onClick={() => setMasAbierto((v) => !v)}>
          {masAbierto ? <X size={20} /> : <MoreHorizontal size={20} />}
          {!masAbierto && vig.noLeidas > 0 && <span className="insignia">{vig.noLeidas}</span>}
        </button>
        </>}
      </div>

      {/* ---------- barrido de región ---------- */}
      {verBarrido && (() => {
        const enCurso = barridoTrabajo && !barridoTrabajo.terminado;
        const elegir = (modo: "vista" | "hoja") => {
          const cs = celdasDeRegion(modo);
          if (typeof cs === "string") { setAviso(cs); return; }
          if (confirm(`¿Barrer ${cs.length} cuadrícula(s)? Tarda ~${Math.max(1, Math.round(cs.length * 2 / 60))} min y no gasta créditos de Copernicus.`)) iniciarBarrido(cs);
        };
        return (
          <div className="panel-barrido">
            <button className="cerrar" onClick={() => setVerBarrido(false)} aria-label="Cerrar">×</button>
            <b className="tit"><Flame size={16} /> Barrido de región</b>
            <small className="sub">Puntúa muchas cuadrículas de una vez: geología 1:50 000 / 1:100 000 + áreas libres y utilizables. Sin Sentinel-2 (no gasta créditos).</small>
            {!enCurso && (
              <div className="elegir-region">
                <button onClick={() => elegir("vista")}><IconoMapa size={14} /> La vista actual del mapa</button>
                <div className="fila-hoja">
                  <input value={hojaBarrido} placeholder="hoja: 27-k o 27k4" onChange={(e) => setHojaBarrido(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") elegir("hoja"); }} />
                  <button onClick={() => elegir("hoja")}>Barrer hoja</button>
                </div>
                <small>Máximo {MAX_BARRIDO} cuadrículas (una hoja 1:100 000 = 16). Cada una queda guardada como análisis «Solo geología».</small>
              </div>
            )}
            {barridoTrabajo && (
              <div className="avance-barrido">
                <div className="barra"><i style={{ width: `${100 * barridoTrabajo.hechas / Math.max(1, barridoTrabajo.total)}%` }} /></div>
                <small>{barridoTrabajo.hechas} de {barridoTrabajo.total} cuadrículas · {barridoTrabajo.segundos} s
                  {enCurso ? " · analizando…" : barridoTrabajo.hechas < barridoTrabajo.total ? " · detenido" : " · terminado"}</small>
                {enCurso && <button className="btn-libres" onClick={cancelarBarrido}>Detener</button>}
              </div>
            )}
            {rankingBarrido.length > 0 && (
              <>
                <small className="sub-grupo">Ranking (puntaje = ha libres y utilizables · A×1 + B×0,7 + C×0,4)</small>
                <ol className="ranking-barrido">
                  {rankingBarrido.slice(0, 20).map((f, i) => {
                    const c = barridoCeldas.find((x) => x.codigo === f.codigo) ?? celda25(f.codigo);
                    return (
                      <li key={f.codigo} onClick={() => { if (c) { setVerBarrido(false); analizarCelda(c, false); } }} title="Abrir esta cuadrícula">
                        <span className="puesto">{i + 1}</span>
                        <span className="cuerpo">
                          <b>{f.codigo}</b> <small>puntaje {(f.puntaje ?? 0).toLocaleString("es-PE")}</small>
                          <small>
                            A {f.ha_util?.A ?? 0} · B {f.ha_util?.B ?? 0} · C {f.ha_util?.C ?? 0} ha libres
                            {c ? ` · ${formatoKm(km((c.norte + c.sur) / 2, (c.oeste + c.este) / 2))}` : ""}
                            {f.prohibido ? " · ⛔ mayormente protegida" : ""}
                          </small>
                          {f.mejor_zona && <small>mejor: {f.mejor_zona.clase} {f.mejor_zona.unidad} ({f.mejor_zona.ha_util} ha)</small>}
                          {!!f.zonas_100k_A_ha && f.escala === "50K" && <small>+ {f.zonas_100k_A_ha} ha de arena cuarzosa según la 1:100 000</small>}
                        </span>
                      </li>
                    );
                  })}
                </ol>
                {Object.values(barridoRes).some((f) => !f.ok) && (
                  <small className="nota alerta">{Object.values(barridoRes).filter((f) => !f.ok).length} cuadrícula(s) no respondieron (GEOCATMIN); vuelve a barrer para reintentar.</small>
                )}
              </>
            )}
            {barridoCeldas.length > 0 && !enCurso && (
              <button className="btn-libres" onClick={() => { setBarridoCeldas([]); setBarridoRes({}); setBarridoTrabajo(null); }}>Quitar el barrido del mapa</button>
            )}
          </div>
        );
      })()}

      {/* ---------- modo ruta: el próximo toque es el destino ---------- */}
      {modoRuta && (
        <div className="banda-ruta">
          <Truck size={15} /> <b>Toca en el mapa el punto de destino</b> <small>(ruta desde la fábrica)</small>
          <button onClick={() => setModoRuta(false)}>Cancelar</button>
        </div>
      )}

      {guia && (() => {
        const yo = ubicacion;
        const d = yo ? distanciaKm(yo[0], yo[1], guia.lat, guia.lon) * 1000 : null;
        const az = yo ? rumboEntre(yo[0], yo[1], guia.lat, guia.lon) : null;
        const giro = az == null ? 0 : rumbo != null ? az - rumbo : az;   // con brújula: relativo a hacia donde miras
        const llegaste = d != null && d <= Math.max(15, (precision ?? 0) * 0.8);
        const txtD = d == null ? "—" : d >= 1000 ? `${(d / 1000).toLocaleString("es-PE", { maximumFractionDigits: 2 })} km` : `${Math.round(d)} m`;
        return (
          <div className="panel-guia" role="status">
            <div className="flecha-guia" style={{ transform: `rotate(${giro}deg)` }} aria-hidden>
              <svg viewBox="0 0 64 64" width="64" height="64"><path d="M32 4 L52 54 L32 42 L12 54 Z" fill={llegaste ? "#22c55e" : "#facc15"} stroke="#0b1118" strokeWidth="3" strokeLinejoin="round" /></svg>
            </div>
            <div className="texto-guia">
              <b>{llegaste ? "¡Llegaste!" : txtD}</b>
              <small>{guia.nombre}</small>
              <small className="tenue">{!yo ? "Esperando el GPS…" : az == null ? "" : `Rumbo ${PUNTOS_CARD[Math.round(az / 45) % 8]} (${Math.round(az)}°)`
                + (rumbo == null ? " · flecha con el norte arriba (sin brújula)" : "")}{precision != null ? ` · GPS ±${Math.round(precision)} m` : ""}</small>
            </div>
            <button onClick={() => setGuia(null)} aria-label="Terminar la guía">Terminar</button>
          </div>
        );
      })()}
      {trazandoPerfil && (tactil || !verPerfil) && (
        <div className="banda-ruta banda-punto">
          <Spline size={15} /> <b>{trazandoPerfil === "A" ? "Toca el punto A (inicio del perfil)" : "Ahora toca el punto A' (fin del perfil)"}</b>
          <small>(conviene cortar las capas en ángulo recto)</small>
          <button onClick={cancelarTrazoPerfil}>Cancelar</button>
        </div>
      )}
      {modoMedir && (
        <div className="banda-ruta banda-punto">
          <Ruler size={15} /> <b>Toca un punto</b> <small>(distancia a la carretera más cercana; cada toque mide de nuevo)</small>
          <button onClick={() => { setModoMedir(false); setMedida(null); }}>Terminar</button>
        </div>
      )}
      {medida && (() => {
        const fmt = (x: number) => (x >= 1000 ? `${(x / 1000).toLocaleString("es-PE", { maximumFractionDigits: 2 })} km` : `${x} m`);
        const u = utm(medida.lat, medida.lon);
        const v0 = medida.vias[0];
        return (
          <div className="panel-ruta panel-medir">
            <button className="cerrar" onClick={() => { setMedida(null); setModoMedir(false); }} aria-label="Cerrar medición">×</button>
            <b className="tit"><Ruler size={15} /> Distancia a la carretera</b>
            <small className="mono tenue">Punto {medida.lat.toFixed(6)}, {medida.lon.toFixed(6)} · UTM {u.zona}S {Math.round(u.este)} {Math.round(u.norte)}</small>
            {medida.estado === "cargando" ? <p className="nota">Buscando la vía más cercana (MTC y OpenStreetMap)…</p>
              : medida.estado === "error" ? <p className="nota alerta">No se pudo medir: {medida.error}</p>
              : !v0 ? <p className="nota">No hay ninguna vía a 5 km o menos.</p>
              : (
                <>
                  <div className="medida-kpi"><span className="mono">{fmt(v0.m)}</span><small>en línea recta hasta {v0.tipo.toLowerCase()}{v0.nombre ? ` ${v0.nombre}` : ""}</small></div>
                  <ul className="lista-vias">
                    {medida.vias.map((v, i) => (
                      <li key={i} className={i === 0 ? "mas-cerca" : ""}>
                        <span><b>{v.tipo}</b>{v.nombre ? ` · ${v.nombre}` : ""}<small>{[v.superficie, v.estado, v.fuente].filter(Boolean).join(" · ")}</small></span>
                        <span className="mono">{fmt(v.m)}</span>
                        <a href={`https://www.google.com/maps/dir/?api=1&origin=${medida.lat.toFixed(6)},${medida.lon.toFixed(6)}&destination=${v.lat.toFixed(6)},${v.lon.toFixed(6)}&travelmode=walking`}
                          target="_blank" rel="noopener noreferrer" title="Ver el tramo en Google Maps"><MapPin size={13} /></a>
                      </li>
                    ))}
                  </ul>
                  <button className="copiar-todo" onClick={() => guiarA(v0.lat, v0.lon, `${v0.tipo}${v0.nombre ? ` ${v0.nombre}` : ""} (vía más cercana)`)}><Navigation size={13} /> Guiarme a la vía</button>
                  <button className="copiar-todo" onClick={() => void copiarTexto(`Punto ${medida.lat.toFixed(6)}, ${medida.lon.toFixed(6)} (UTM ${u.zona}S ${Math.round(u.este)} ${Math.round(u.norte)})\n`
                    + medida.vias.map((v) => `${v.tipo}${v.nombre ? ` ${v.nombre}` : ""}: ${fmt(v.m)} en línea recta (${v.fuente})`).join("\n"))
                    .then((ok) => setAviso(ok ? "Medición copiada." : "No se pudo copiar."))}>Copiar</button>
                  <small className="nota">En línea recta hasta el tramo más cercano de cada vía, no por camino. Red vial oficial del MTC (GEOCATMIN) y OpenStreetMap (incluye trochas).</small>
                </>
              )}
          </div>
        );
      })()}
      {modoPunto && (
        <div className="banda-ruta banda-punto">
          <MapPinPlus size={15} /> <b>Toca en el mapa el punto</b> <small>(enlace de Google Maps para llegar)</small>
          <button onClick={() => setModoPunto(false)}>Cancelar</button>
        </div>
      )}

      {/* ---------- punto escrito por coordenadas (16/12/2026) ---------- */}
      {punto && !(verRuta && destino) && !medida && (() => {
        const u = utm(punto.lat, punto.lon);
        const c = celdaEn(punto.lat, punto.lon, "25K");
        const kmPlanta = distanciaKm(fabrica[0], fabrica[1], punto.lat, punto.lon);
        const rel = concesion ? puntoYPoligono(punto.lat, punto.lon, concesion.geometria) : null;
        const latlon = `${punto.lat.toFixed(6)}, ${punto.lon.toFixed(6)}`;
        const utmTxt = `${u.zona}S ${Math.round(u.este)} ${Math.round(u.norte)}`;
        const irAqui = enlaceIr(punto.lat, punto.lon);
        const aPlanta = enlaceRuta(punto.lat, punto.lon, fabrica[0], fabrica[1]);
        const copiar = (t: string, que: string) => void copiarTexto(t).then((ok) => setAviso(ok ? `${que} copiado.` : "No se pudo copiar: mantén presionado el texto y cópialo."));
        const textoDist = (e?: EstDist) => !e || e.estado === "cargando" ? "calculando km por carretera…"
          : e.estado === "error" ? `sin dato (${e.texto})`
          : `${e.d.km.toLocaleString("es-PE")} km por carretera · ≈ ${duracion(e.d.min)}${e.d.km_falta >= 0.2 ? ` + ${e.d.km_falta.toLocaleString("es-PE")} km sin vía` : ""}`;
        const fila = (eti: string, valor: string, que: string, abrir?: string, dist?: EstDist) => (
          <div className="fila-copia">
            <span className="eti">{eti}</span>
            {abrir && <span className={`dist-punto ${dist?.estado === "ok" ? "ok" : ""}`}>{textoDist(dist)}</span>}
            <input readOnly value={valor} onFocus={(e) => e.currentTarget.select()} aria-label={eti} />
            {abrir && <a href={abrir} target="_blank" rel="noopener noreferrer" title="Abrir en Google Maps"><MapPin size={14} /></a>}
            <button onClick={() => copiar(valor, que)}>Copiar</button>
          </div>
        );
        return (
          <div className="panel-ruta panel-punto">
            <button className="cerrar" onClick={() => { setPunto(null); mapaRef.current?.marcarLugar(null); }} aria-label="Quitar el punto">×</button>
            <b className="tit"><MapPin size={15} /> Punto</b>
            <button className="enlace guardar-marcado" onClick={() => {
              misPuntos.agregar({ lat: punto.lat, lon: punto.lon, origen: "mapa" });
              setAviso("Punto guardado en «Mis puntos de campo».");
            }}><BookmarkPlus size={13} /> Guardar este punto</button>
            <div className="copias-punto">
              {fila("Mi ubicación → punto", irAqui, "Enlace", irAqui, distPunto?.yo)}
              {fila("Punto → planta", aPlanta, "Enlace", aPlanta, distPunto?.planta)}
              {fila("Latitud, longitud", latlon, "Coordenada")}
              {fila(`UTM WGS84 (zona ${u.zona} S)`, utmTxt, "UTM")}
              <button className="copiar-todo" onClick={() => copiar(`Ir al punto: ${irAqui}${distPunto?.yo.estado === "ok" ? ` (${textoDist(distPunto.yo)})` : ""}\nDel punto a la planta: ${aPlanta}${distPunto?.planta.estado === "ok" ? ` (${textoDist(distPunto.planta)})` : ""}\nLat, lon: ${latlon}\nUTM WGS84: ${utmTxt}`, "Todo")}>Copiar todo</button>
            </div>
            <div className="coord-punto">
              <span><span className="eti">Cuadrícula</span> <button className="enlace mono" onClick={() => { if (tieneTierra(c)) setCeldaSel(c); mapaRef.current?.irAPunto(punto.lat, punto.lon, 14); }}>{c.codigo}</button>
                <span className="tenue"> · {formatoKm(kmPlanta)} en línea recta de la planta</span></span>
              {punto.supuesto && <small className="nota alerta">{punto.supuesto}</small>}
            </div>
            {concesion && rel && (
              <p className={`rel-conc ${rel.dentro ? "dentro" : ""}`}>
                {rel.dentro ? <>El punto está <b>dentro</b> de <b>{concesion.nombre}</b> ({concesion.codigo}).</>
                  : <>A <b>{rel.km < 1 ? `${Math.round(rel.km * 1000)} m` : formatoKm(rel.km)}</b> del borde de <b>{concesion.nombre}</b> ({concesion.codigo}).</>}
              </p>
            )}
            <div className="acciones-punto">
              <button className="primario" onClick={() => guiarA(punto.lat, punto.lon, `Punto ${punto.lat.toFixed(5)}, ${punto.lon.toFixed(5)}`)}><Navigation size={14} /> Guiarme hasta aquí</button>
              <button onClick={() => void calcularRuta(punto.lat, punto.lon)}><Truck size={14} /> Ruta desde la planta</button>
            </div>
            <div className="cab-conc-punto">
              <b>Derechos mineros en el punto o cerca</b>
              <div className="seg-rk seg-sm">{[1, 2, 5].map((k) => <button key={k} className={puntoKm === k ? "on" : ""} onClick={() => setPuntoKm(k)}>{k} km</button>)}</div>
            </div>
            {!puntoConc || puntoConc.estado === "cargando" ? <small className="nota">Consultando el catastro de INGEMMET…</small>
              : puntoConc.estado === "error" ? <small className="nota alerta">El catastro no respondió: {puntoConc.error}</small>
              : !puntoConc.lista.length ? <small className="nota">Ningún derecho minero a {puntoKm} km o menos: el punto está libre de concesiones.</small>
              : (
                <ul className="conc-punto">
                  {puntoConc.lista.map((k) => (
                    <li key={k.codigo} className={k.dentro ? "dentro" : ""}>
                      <span><b>{k.nombre}</b> <span className="mono tenue">{k.codigo}</span></span>
                      <small>{k.dentro ? "el punto cae DENTRO" : `a ${k.km < 1 ? `${Math.round(k.km * 1000)} m` : formatoKm(k.km)} del borde`} · {k.estado}{k.sustancia ? ` · ${k.sustancia}` : ""}{k.ha_total != null ? ` · ${k.ha_total} ha` : ""}</small>
                      <button className="enlace" onClick={() => void elegirConcesion(k.codigo, false)}>{concesion?.codigo === k.codigo ? "elegida" : "ver su borde"}</button>
                    </li>
                  ))}
                </ul>
              )}
            <small className="nota">Distancias en línea recta. Catastro en vivo de INGEMMET.</small>
          </div>
        );
      })()}

      {/* ---------- panel de la ruta: tramos por tipo de vía ---------- */}
      {verRuta && destino && rutaEstado && (
        <div className="panel-ruta">
          <button className="cerrar" onClick={() => { setVerRuta(false); setDestino(null); }} aria-label="Cerrar ruta">×</button>
          <b className="tit"><Truck size={16} /> Ruta desde la planta</b>
          <small className="sub">a {destino.lat.toFixed(5)}, {destino.lon.toFixed(5)}</small>
          {rutaEstado === "cargando" ? <p className="nota">Trazando la ruta…</p>
            : "error" in rutaEstado ? (
              <p className="nota alerta">No se pudo trazar: {rutaEstado.error}{" "}
                <button className="enlace" onClick={() => calcularRuta(destino.lat, destino.lon, true)}>Reintentar</button></p>
            ) : rutaDestino ? (
              <>
                <div className="total-ruta">
                  <b>{rutaDestino.km_total.toLocaleString("es-PE")} km</b>
                  <small>en total · {rutaDestino.km_carro.toLocaleString("es-PE")} km en carro · {rutaDestino.km_linea_recta.toLocaleString("es-PE")} km en línea recta</small>
                </div>
                {rutaDestino.camion && (
                  <div className={`camion-ruta ${rutaDestino.camion.veredicto}`}>
                    <b><Truck size={14} /> Camión: {rutaDestino.camion.nombre}</b>
                    <small>{rutaDestino.camion.texto}</small>
                    {rutaDestino.camion.aviso_perfil && <small className="aviso-perfil">{rutaDestino.camion.aviso_perfil}</small>}
                    {rutaDestino.camion.veredicto === "no" && rutaDestino.camion.llega && (
                      <small>Último punto con vía para camión: <span className="mono">{rutaDestino.camion.llega.lat.toFixed(5)}, {rutaDestino.camion.llega.lon.toFixed(5)}</span>{" "}
                        <a href={rutaDestino.camion.llega.maps} target="_blank" rel="noopener noreferrer">ver en Maps</a></small>
                    )}
                  </div>
                )}
                {/* COSTO PUESTO EN PLANTA (27/12/2026): en soles, con los km de la ruta y los montos del usuario */}
                <CostoPlanta km={{ pista: rutaDestino.resumen.pista, trocha: rutaDestino.resumen.trocha, a_pie: rutaDestino.resumen.a_pie }} materia={materiaId} />
                {rutaDestino.punto_destino && (
                  <div className="punto-ruta">
                    <span className="eti">Destino</span>
                    <span className="mono">{rutaDestino.punto_destino.lat.toFixed(6)}, {rutaDestino.punto_destino.lon.toFixed(6)}</span>
                    <span className="mono">UTM {rutaDestino.punto_destino.utm.este} E · {rutaDestino.punto_destino.utm.norte} N · {rutaDestino.punto_destino.utm.zona}</span>
                    <span className="acciones-punto">
                      {rutaDestino.punto_destino.como_llegar && <a className="btn-maps" href={rutaDestino.punto_destino.como_llegar} target="_blank" rel="noopener noreferrer"><MapPin size={13} /> Cómo llegar desde la planta</a>}
                      <a className="btn-maps" href={enlaceIr(rutaDestino.punto_destino.lat, rutaDestino.punto_destino.lon)} target="_blank" rel="noopener noreferrer"><MapPin size={13} /> Desde mi ubicación</a>
                      <button className="enlace" onClick={() => void copiarTexto(enlaceIr(rutaDestino.punto_destino!.lat, rutaDestino.punto_destino!.lon)).then((ok) => setAviso(ok ? "Enlace copiado (desde la ubicación de quien lo abra)." : "No se pudo copiar."))}>Copiar enlace</button>
                      <a className="enlace" href={rutaDestino.punto_destino.maps} target="_blank" rel="noopener noreferrer">Ver punto</a>
                      <button className="enlace" onClick={() => { const p = rutaDestino.punto_destino!; void navigator.clipboard?.writeText(`${p.lat.toFixed(6)}, ${p.lon.toFixed(6)} · UTM ${p.utm.texto} · ${p.como_llegar ?? p.maps}`); }}>Copiar</button>
                    </span>
                  </div>
                )}
                <div className="barra-ruta">
                  {(Object.keys(COLOR_TRAMO) as TipoTramo[]).map((t) => rutaDestino.resumen[t] > 0 && (
                    <i key={t} style={{ background: COLOR_TRAMO[t], width: `${100 * rutaDestino.resumen[t] / rutaDestino.km_total}%` }} />
                  ))}
                </div>
                <div className="leyenda-ruta">
                  {(Object.keys(COLOR_TRAMO) as TipoTramo[]).map((t) => (
                    <span key={t}><i className={t} style={{ background: COLOR_TRAMO[t] }} />{rutaDestino.tipos[t]}: <b>{rutaDestino.resumen[t].toLocaleString("es-PE")} km</b></span>
                  ))}
                </div>
                <small className="sub-grupo">Tramos (de la fábrica al punto)</small>
                <ol className="tramos">
                  {rutaDestino.bloques.map((b, i) => (
                    <li key={i}>
                      <i style={{ background: COLOR_TRAMO[b.tipo] }} className={b.tipo} />
                      <span><b>{b.km.toLocaleString("es-PE")} km</b> · {CORTO_TRAMO[b.tipo]}
                        {b.tipo !== "a_pie" && b.camion && b.camion !== "si" && <em className={`camion-tag ${b.camion}`}>{b.camion === "no" ? "no pasa camión" : "camión con precaución"}</em>}
                        {b.vias.length ? <small> — {b.vias.slice(0, 2).join(", ")}</small> : b.detalle ? <small> — {b.detalle}</small> : null}</span>
                    </li>
                  ))}
                </ol>
                {rutaDestino.avisos.map((a) => <p key={a} className="nota alerta">{a}</p>)}
                <small className="nota-ruta">{rutaDestino.nota} Fuente: {rutaDestino.fuente}.</small>
                <button className="btn-libres" onClick={() => setModoRuta(true)}><MapPin size={13} /> Elegir otro punto</button>
                {celdaArea && res && !res.soloSatelite && (
                  <button className="btn-libres" onClick={() => setVerLaminas("laminas")}><FileImage size={14} /> Lámina de la ruta</button>
                )}
              </>
            ) : null}
        </div>
      )}

      {verCapas && (
        <div className="panel-capas">
          <div className="titulo">Capas <span className="acciones-titulo"><button className="guia" onClick={() => setVerGuia(true)}><BookOpen size={15} /> Guía de capas</button><button onClick={() => setVerCapas(false)}>×</button></span></div>

          {/* vista rápida */}
          <div className="vista-rapida">
            <button className={geologiaVisible && !sentinelVisible ? "on" : ""} onClick={() => vistaRapida("geo")}><Mountain size={20} /><span>Geología</span></button>
            <button className={sentinelVisible && !geologiaVisible ? "on" : ""} onClick={() => vistaRapida("s2")}><Satellite size={20} /><span>Satélite</span></button>
            <button className={sentinelVisible && geologiaVisible ? "on" : ""} onClick={() => vistaRapida("ambos")}><Layers size={20} /><span>Ambos</span></button>
          </div>

          {/* resultado: lo que decide */}
          {hayVista("s2_prioridad_libre") && (
            <div className="seccion-capa resultado">
              <div className="grupo"><span className="paso estrella-paso"><Star size={11} /></span> Resultado: dónde ir</div>
              <div className="fila-capa">
                <label className={capas.s2_prioridad_libre ? "radio on" : "radio"}>
                  <input type="checkbox" checked={capas.s2_prioridad_libre} onChange={() => alternarVista("s2_prioridad_libre")} />
                  <i className="muestra" style={{ background: VISTAS_S2[0].muestra }} />
                  <span><b>Prioridad libre{celdaArea ? ` · ${celdaArea.codigo}` : ""}</b><small>verde libre · azul concesión · amarillo chacra/vía · celeste extinguido</small></span>
                </label>
                {botonAyuda("s2_prioridad_libre")}
              </div>
              {capas.s2_prioridad_libre && deslizador("s2_prioridad_libre")}
              {bloqueAyuda("s2_prioridad_libre")}
              {hayVista("s2_prioridad_ndvi") && (
                <>
                  <div className="fila-capa">
                    <label className={capas.s2_prioridad_ndvi ? "radio on" : "radio"}>
                      <input type="checkbox" checked={!!capas.s2_prioridad_ndvi} onChange={() => alternarVista("s2_prioridad_ndvi")} />
                      <i className="muestra" style={{ background: VISTAS_S2[1].muestra }} />
                      <span><b>Prioridad geología + NDVI</b><small>la roca elegida que aflora, sin descontar hierro ni arcilla</small></span>
                    </label>
                    {botonAyuda("s2_prioridad_ndvi")}
                  </div>
                  {capas.s2_prioridad_ndvi && deslizador("s2_prioridad_ndvi")}
                  {bloqueAyuda("s2_prioridad_ndvi")}
                </>
              )}
            </div>
          )}

          {/* geología */}
          <div className="seccion-capa">
            <div className="grupo"><span className="paso">1</span> {esSilice ? "¿Dónde hay roca silícea?" : `¿Dónde hay ${materiaSel.nombre.toLowerCase()}?`}</div>
            {CAPAS.filter((c) => c.grupo === "geo" && (c.id !== "aureolas" || MATERIAS_CONTACTO.includes(materiaSel?.id ?? ""))).map((c) => (
              <div key={c.id}>
                <div className="fila-capa">
                  <label>
                    <input type="checkbox" checked={capas[c.id]} onChange={(e) => setCapas((x) => ({ ...x, [c.id]: e.target.checked }))} />
                    <span>{!esSilice && (c.id === "geo50_si" || c.id === "geo100_si")
                      ? <>Rocas de interés · {c.id === "geo50_si" ? "1:50 000" : "1:100 000"}<small>{materiaSel.nombre}</small></>
                      : <>{c.nombre}{c.nota && <small>{c.nota}</small>}</>}</span>
                  </label>
                  {botonAyuda(c.id)}
                </div>
                {bloqueAyuda(c.id)}
                {capas[c.id] && c.id in GEO_OPACIDAD && <div className="opac-geo">{deslizador(c.id)}</div>}
              </div>
            ))}
            {fechaGeoLocal && (
              <div className="geo-local">
                <label>
                  <input type="checkbox" checked={geoSiempreLocal} onChange={(e) => setGeoSiempreLocal(e.target.checked)} />
                  <span>Usar siempre la geología guardada en la app<small>
                    {geologiaLocal ? "En uso: copia de INGEMMET del " : "Se usa sola sin internet · copia del "}{fechaGeoLocal}
                    {!esSilice && geologiaLocal ? " · «rocas de interés» = las silíceas" : ""}</small></span>
                </label>
              </div>
            )}
            <div className="leyenda-mini">
              <span><i style={{ background: COLOR_CLASE.A }} />A · depósito de arena silícea o cuarzosa</span>
              <span><i style={{ background: COLOR_CLASE.B }} />B · roca: arenisca cuarzosa/cuarcítica o cuarcita</span>
              <span><i style={{ background: COLOR_CLASE.C, opacity: 0.6 }} />C · verificar (arenisca o eólico sin decir «cuarzoso»)</span>
            </div>
          </div>

          {/* 2 · ¿está libre? */}
          <div className="seccion-capa">
            <div className="grupo"><span className="paso">2</span> ¿Se puede pedir? (libre o concesionado)</div>
            {CAPAS.filter((c) => c.grupo === "derechos").map((c) => (
              <div key={c.id}>
                <div className="fila-capa">
                  <label>
                    <input type="checkbox" checked={capas[c.id]} onChange={(e) => setCapas((x) => ({ ...x, [c.id]: e.target.checked }))} />
                    <span>{c.nombre}{c.nota && <small>{c.nota}</small>}</span>
                  </label>
                  {botonAyuda(c.id)}
                </div>
                {bloqueAyuda(c.id)}
              </div>
            ))}
          </div>

          {/* Sentinel-2 */}
          <div className="seccion-capa s2">
            <div className="grupo"><span className="paso">3</span> ¿Se ve limpia? (satélite)</div>
            {!s2?.disponible ? (
              <div className="s2-vacio">
                Aún no hay imagen. Toca una cuadrícula → <b>«Analizar cuadrícula»</b>.
                {celdaArea && !s2 && (
                  <button className="primario" disabled={cargandoS2} onClick={() => { setVerCapas(false); analizarCelda(celdaArea, true); }}>
                    {cargandoS2 ? "Procesando…" : `Agregar Sentinel-2 a ${celdaArea.codigo}`}
                  </button>
                )}
              </div>
            ) : (
              <>
                <small className="explica">Cuadrícula {celdaArea?.codigo ?? ""} · {s2.periodo}{s2.imagen?.nubes_cuadricula != null ? ` · ${s2.imagen.nubes_cuadricula.toLocaleString("es-PE")} % nubes` : ""}</small>
                {s2?.disponible && !s2.solo_satelite && !s2.capas?.ndvi && (
                      <div className="aviso-capas">
                        <span><b>NDVI</b>, <b>BSI</b> y <b>Anomalías ferruginosas</b> no están en este análisis (es anterior a esas capas).</span>
                        <button disabled={cargandoS2} onClick={() => { if (confirm("¿Buscar una toma nueva para generar NDVI, BSI y Anomalías ferruginosas? Reemplaza la imagen guardada y gasta créditos de Copernicus (o usa AWS gratis si no hay cupo).")) nuevaToma(); }}>
                          <RefreshCw size={13} /> Nueva toma</button>
                      </div>
                    )}
                {([["continua", "NDVI y BSI (escala continua, 100 % de los datos) · anomalías ferruginosas (con tu corte)"], ["indice", "Índices con tu corte (puedes marcar varios a la vez)"]] as const).map(([g, titulo]) => (
                  <div key={g}>
                    <small className="sub-grupo">{titulo}</small>
                    {VISTAS_S2.filter((v) => v.grupo === g && hayVista(v.id)).map((v) => (
                      <div key={v.id}>
                        <div className="fila-capa">
                          <label className={capas[v.id] ? "radio on" : "radio"}>
                            <input type="checkbox" checked={capas[v.id]} onChange={() => alternarVista(v.id)} />
                            <i className="muestra" style={{ background: v.muestra }} />
                            <span><b>{v.nombre}</b></span>
                          </label>
                          {botonAyuda(v.id)}
                        </div>
                        {capas[v.id] && deslizador(v.id)}
                        {bloqueAyuda(v.id)}
                      </div>
                    ))}
                  </div>
                ))}
                <small className="sub-grupo">Foto de fondo (una a la vez)</small>
                {[...VISTAS_S2.filter((v) => v.grupo === "bandas" && hayVista(v.id)), null].map((v) => (
                  <div key={v?.id ?? "sin-foto"}>
                    <div className="fila-capa">
                      <label className={(v ? capas[v.id] : !VISTAS_S2.some((x) => x.grupo === "bandas" && capas[x.id])) ? "radio on" : "radio"}>
                        <input type="radio" name="fondo-s2"
                          checked={v ? capas[v.id] : !VISTAS_S2.some((x) => x.grupo === "bandas" && capas[x.id])}
                          onChange={() => elegirFondo(v?.id ?? null)} />
                        {v && <i className="muestra" style={{ background: v.muestra }} />}
                        <span><b>{v ? v.nombre : "Sin foto (mapa base)"}</b></span>
                      </label>
                      {v && botonAyuda(v.id)}
                    </div>
                    {v && capas[v.id] && deslizador(v.id)}
                    {v && bloqueAyuda(v.id)}
                  </div>
                ))}
                <button className="enlace" onClick={() => setCapas((c) => ({ ...c, ...soloVista(null) }))}>Ocultar todas las capas satelitales</button>
              </>
            )}
          </div>

          {/* referencia */}
          <div className="seccion-capa">
            <div className="grupo"><MapPin size={13} /> Referencia</div>
            {CAPAS.filter((c) => c.grupo === "ref").map((c) => (
              <div key={c.id}>
                <div className="fila-capa">
                  <label>
                    <input type="checkbox" checked={capas[c.id]} onChange={(e) => setCapas((x) => ({ ...x, [c.id]: e.target.checked }))} />
                    <span>{c.nombre}{c.nota && <small>{c.nota}</small>}</span>
                  </label>
                  {botonAyuda(c.id)}
                </div>
                {bloqueAyuda(c.id)}
                {c.id === "zonas_est" && capas.zonas_est && (
                  <div className="filtro-fotos" role="group" aria-label="Zonas estudiadas: distancia y tipo de estudio">
                    <button type="button" className={zonasRadio === 300 ? "activo" : ""} aria-pressed={zonasRadio === 300}
                      onClick={() => elegirZonas(300, zonasGrupos)}>≤ 300 km de la planta</button>
                    <button type="button" className={zonasRadio === 0 ? "activo" : ""} aria-pressed={zonasRadio === 0}
                      onClick={() => elegirZonas(0, zonasGrupos)}>Todo el Perú</button>
                    <span className="sep-filtro" />
                    <button type="button" className={zonasGrupos.length ? "" : "activo"} onClick={() => elegirZonas(zonasRadio, [])}>Todos</button>
                    {GRUPOS_ZONA.map((g) => {
                      const on = !zonasGrupos.length || zonasGrupos.includes(g.id);
                      const base = zonasGrupos.length ? zonasGrupos : [];
                      return (
                        <button key={g.id} type="button" className={zonasGrupos.includes(g.id) ? "activo" : ""} aria-pressed={zonasGrupos.includes(g.id)}
                          onClick={() => elegirZonas(zonasRadio, on && base.length ? base.filter((x) => x !== g.id) : [...base, g.id])}>
                          {g.nombre}
                        </button>
                      );
                    })}
                  </div>
                )}
                {c.id === "fotos_doc" && capas.fotos_doc && (
                  <div className="filtro-fotos" role="group" aria-label="Imágenes por materia prima">
                    <button type="button" className={fotosMats.length ? "" : "activo"} onClick={() => elegirFotosMats([])}>Todas</button>
                    {ORDEN_MAT.map((m) => (
                      <button key={m} type="button" className={fotosMats.includes(m) ? "activo" : ""}
                        aria-pressed={fotosMats.includes(m)}
                        onClick={() => elegirFotosMats(fotosMats.includes(m) ? fotosMats.filter((x) => x !== m) : [...fotosMats, m])}>
                        <i style={{ background: COLOR_MATERIA[m] }} />{MATERIA_FOTO[m]}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="leyenda">
            <span><i style={{ background: "transparent", border: `2px solid ${COLOR_CLASE.A}` }} />✓ / ★ Cuadrícula analizada / guardada (color = mejor clase)</span>
            <b>Cuadrícula</b>
            <span><i className="linea gruesa" />Hoja 1:50 000 (p. ej. 27k4)</span>
            <span><i className="linea fina" />Cuadrícula 1:25 000 (27k4-NE…): tócala para analizarla</span>
            <small>Cuadrantes 50K como INGEMMET: 1 NE · 2 SE · 3 SO · 4 NO</small>
          </div>
        </div>
      )}

      {fase === "buscando" && (
        <div className="cargando">
          <div className="spinner" />
          Consultando INGEMMET: geología 1:50 000 y 1:100 000, concesiones y áreas protegidas…
          <small>La carta 50K puede tardar hasta 40 s.</small>
        </div>
      )}
      {error && <div className="error" onClick={() => setError(null)}>{error}<small>tocar para cerrar</small></div>}
      {aviso && <div className="aviso">{aviso}</div>}

      {/* ---------- leyenda flotante: qué estás viendo ahora ---------- */}
      {(geologiaVisible || sentinelVisible || formacionSel) && !verCapas && !verCatalogo && !sugerir
        && (!res || hoja === "cerrada") && (leyendaPlegada ? (
        <button className="viendo-mini" onClick={() => plegarLeyenda(false)} title="Mostrar la leyenda de lo que se ve en el mapa">
          <Layers size={14} /> Leyenda
        </button>
      ) : (
        <div className="viendo" onClick={() => setVerCapas(true)} title="Tocar para cambiar las capas">
          <button className="plegar-leyenda" aria-label="Plegar la leyenda" title="Plegar la leyenda"
            onClick={(e) => { e.stopPropagation(); plegarLeyenda(true); }}><X size={13} /></button>
          {sentinelVisible && (
            <>
              {/* de arriba hacia abajo, en el mismo orden en que se apilan en el mapa */}
              {[...vistasActivas].sort((a, b) => (CAPAS_SATELITE[b.id]?.z ?? 0) - (CAPAS_SATELITE[a.id]?.z ?? 0)).map((v) => (
                <div key={v.id} className="fila-viendo">
                  <i className="muestra" style={{ background: v.muestra }} />
                  <span>
                    <b>{v.nombre}</b>
                    {vistasActivas.length === 1 && <small>{explicaVista(v.id).split(".")[0]}.</small>}
                  </span>
                </div>
              ))}
              {s2?.imagen?.fecha_peru && vistasActivas.some((v) => v.id !== "s2_prioridad_libre") && (
                <small className="fecha-viendo"><CalendarDays size={12} /> Sentinel-2 {s2.imagen.fecha_peru} · <Cloud size={12} /> {s2.imagen.nubes_cuadricula?.toLocaleString("es-PE")} %</small>
              )}
            </>
          )}
          {formacionSel && (
            <div className="fila-viendo">
              <i className="muestra" style={{ background: "#94a3b8" }} />
              <span><b>Solo: {formacionSel.nombre}</b><small>colores de INGEMMET por unidad</small></span>
            </div>
          )}
          {capas.resultados && res && afloramientosVisibles.length > 0 && (
            <div className="fila-viendo">
              <span className="abc">
                <i style={{ background: COLOR_CLASE.A }}>A</i><i style={{ background: COLOR_CLASE.B }}>B</i><i style={{ background: COLOR_CLASE.C }}>C</i>
              </span>
              <span><b>Zonas favorables</b><small>{esSilice ? "gruesas y con nombre = aptas para vidrio · tenues = no aptas" : "de la geología de INGEMMET"}</small></span>
            </div>
          )}
          {!formacionSel && (capas.geo50_si || capas.geo100_si) && (
            <div className="fila-viendo">
              <i className="muestra" style={{ background: "linear-gradient(90deg,#86efac,#fdba74,#93c5fd)" }} />
              <span><b>{esSilice ? "Geología silícea" : `Rocas de interés · ${materiaSel.nombre}`}</b><small>un color por unidad (INGEMMET)</small></span>
            </div>
          )}
          <small className="cambiar">▤ cambiar capas</small>
        </div>
      ))}

      {/* ---------- hoja de resultados ---------- */}
      {res && hojaOculta && (
        <button className="reabrir-hoja" onClick={() => setHojaOculta(false)} title="Mostrar los resultados">
          <PanelLeftOpen size={15} /> {celdaArea?.codigo ?? "Resultados"}
        </button>
      )}
      {res && !hojaOculta && (
        <div ref={hojaRef} className={`hoja ${hoja}`}
          style={posHoja.x || posHoja.y ? { transform: `translate(${posHoja.x}px, ${posHoja.y}px)`, transition: "none" } : undefined}>
          <div className="cabecera-hoja">
            <div className="barra-hoja">
              <button className="tirador" title="Arrastra para mover · toca para agrandar o achicar"
                aria-label={hoja === "cerrada" ? "Abrir resultados" : "Cerrar resultados"}
                onPointerDown={empezarArrastre} onPointerMove={moverArrastre}
                onPointerUp={terminarArrastre} onPointerCancel={() => { arrastre.current = null; }}><span /></button>
              {(posHoja.x !== 0 || posHoja.y !== 0) && (
                <button className="btn-hoja" title="Volver a su lugar" onClick={() => setPosHoja({ x: 0, y: 0 })}>⤢</button>
              )}
              <button className="btn-hoja" title="Ocultar los resultados" aria-label="Cerrar resultados"
                onClick={() => setHojaOculta(true)}><X size={15} /></button>
            </div>
            {celdaArea && (
              <div className="nav-celda">
                <span className="cod">{celdaArea.escala === "CONC" ? <><Pickaxe size={14} /> {celdaArea.nombre}</> : celdaArea.codigo}</span>
                {celdaArea.escala !== "CONC" && <div className="flechas" role="group" aria-label="Ir a la cuadrícula vecina">
                  {([["O", "◀", "oeste"], ["N", "▲", "norte"], ["S", "▼", "sur"], ["E", "▶", "este"]] as const).map(([r, f, nombre]) => (
                    <button key={r} title={`Cuadrícula al ${nombre}`}
                      disabled={fase === "buscando" || cargandoS2 || !vecina(celdaArea, r)} onClick={() => irAVecina(r)}>{f}</button>
                  ))}
                </div>}
                {celdaArea.escala === "CONC" ? <>
                  <small className="tenue">análisis solo dentro de la concesión</small>
                  {concesion && codigoAnalisisConcesion(concesion) === celdaArea.codigo && (
                    <button title="Guardar la concesión en carpeta" className={concEnCarpeta.has(celdaArea.codigo) ? "estrella on" : "estrella"}
                      onClick={() => setGuardandoConc(concesion)}><Star size={15} /></button>
                  )}
                </>
                  : <button title="Guardar en carpeta" className={enCarpeta.has(celdaArea.codigo) ? "estrella on" : "estrella"}
                  onClick={() => setGuardando(celdaArea)}><Star size={15} /></button>}
              </div>
            )}
            {celdaArea && (
              <div className="acciones-hoja" role="toolbar" aria-label="Acciones de la cuadrícula">
                <button title={vig.vigila(`c:${celdaArea.codigo}`) ? "Vigilada: avisos si cambia el catastro (tocar para dejar de vigilar)" : "Vigilar el catastro de esta cuadrícula"}
                  className={vig.vigila(`c:${celdaArea.codigo}`) ? "interruptor on" : "interruptor"}
                  onClick={() => (vig.vigila(`c:${celdaArea.codigo}`) ? vig.quitar(`c:${celdaArea.codigo}`)
                    : vig.agregar({ id: `c:${celdaArea.codigo}`, tipo: "cuadricula", nombre: celdaArea.nombre ?? celdaArea.codigo, anillo: celdaComoPoligono(celdaArea), propio: false }))}>
                  <Eye size={15} /> <span>Vigilar</span>
                </button>
                {!res.soloSatelite && res.libres && (
                  <button title="Cuadrículas de 100 ha (1 km × 1 km, como el catastro de INGEMMET): elige tú los cuadrados en el mapa o mira los propuestos"
                    className={eligiendoC100 || misC100.length ? "interruptor c100-btn on" : "interruptor c100-btn"}
                    onClick={() => { setC100On(true); setEligiendoC100(true); setHoja("cerrada"); }}>
                    <Grid3x3 size={15} /> <span>{misC100.length ? `Mi petitorio (${misC100.length * 100} ha)` : "Elegir cuadrículas 100 ha"}</span></button>
                )}
                {!res.soloSatelite && (
                  <button title="Láminas para informe (A3): geología, Prioridad libre, áreas libres, imágenes, NDVI, BSI, anomalías ferruginosas, arcillas y ruta"
                    className="interruptor" onClick={() => setVerLaminas("laminas")}><FileImage size={15} /> <span>Láminas</span></button>
                )}
                {!res.soloSatelite && (
                  <button title="Informe de la cuadrícula en PDF o Word: portada, todas las láminas numeradas, antecedentes de boletines y análisis de las capas"
                    className="interruptor informe" onClick={() => setVerLaminas("informe")}><FileText size={15} /> <span>Informe PDF / Word</span></button>
                )}
                {!res.soloSatelite && (
                  <button title="Exportar capas SIG (KMZ para Google Earth / GPS o shapefile para QGIS)" className="interruptor"
                    onClick={() => setVerSIG(true)}><Globe2 size={15} /> <span>SIG</span></button>
                )}
                {(() => {
                  const on = focoCelda?.codigo === celdaArea.codigo;
                  return (
                    <button className={on ? "interruptor on" : "interruptor"} onClick={() => setFocoCelda(on ? null : celdaArea)}
                      title={on ? "Volver a ver todo el mapa" : "Oscurecer todo lo que está fuera de esta cuadrícula"}>
                      <Scan size={15} /> <span>{on ? "Solo esta" : "Todo"}</span>
                    </button>
                  );
                })()}
                <button className={modoS2 ? "interruptor on" : "interruptor"} onClick={() => setModoS2((v) => !v)}
                  title="Al pasar a la vecina, analizar también con Sentinel-2 (gasta créditos de Copernicus)">
                  <Satellite size={15} /> <span>{modoS2 ? "S2 sí" : "S2 no"}</span>
                </button>
              </div>
            )}
            {celdaArea && MATERIAS_LOCAL.includes(materiaSel?.id ?? "arena_silicea") && (
              <LocalCelda material={materiaSel?.id ?? "arena_silicea"} codigo={celdaArea.base ?? celdaArea.codigo}
                area={celdaArea} unidades={unidadesInforme} onLugares={setLugaresLoc}
                onIr={(g) => { setHoja("cerrada"); setTimeout(() => mapaRef.current?.irALocal(g.clave, tapaDeHoja()), 320); }}
                onRanking={() => { setVerRanking(true); setVerSuper(false); setVerBarrido(false); setVerPetitorio(false); setVerCapas(false); }} />
            )}
            {celdaArea && conLectura && (
              <MateriaCelda material={materiaSel.id} codigo={celdaArea.base ?? celdaArea.codigo}
                onRanking={() => { setVerRanking(true); setVerSuper(false); setVerBarrido(false); setVerPetitorio(false); setVerCapas(false); }} />
            )}
            {celdaArea && MATERIAS_CONTACTO.includes(materiaSel?.id ?? "") && (
              <ContactoCelda codigo={celdaArea.base ?? celdaArea.codigo} material={materiaSel.id}
                poligono={celdaArea.escala === "CONC" ? celdaArea.poligono : null} />
            )}
            {celdaArea && (
              <ObservacionesCelda puntos={misPuntos.puntos} codigo={celdaArea.codigo} materiales={materiales}
                poligono={celdaArea.escala === "CONC" ? celdaArea.poligono : null} onIr={irAPuntoGuardado} />
            )}
            {celdaArea && (
              <EmitCelda sur={celdaArea.sur} oeste={celdaArea.oeste} norte={celdaArea.norte} este={celdaArea.este}
                materia={materiaSel?.id ?? "arena_silicea"} onCapa={setCapaEmit}
                poligono={celdaArea.escala === "CONC" ? celdaArea.poligono : null}
                zonas={res && !res.soloSatelite ? res.afloramientos : undefined}
                inicial={emitRes?.codigo === celdaArea.codigo ? emitRes.m : null}
                onResultado={(m) => setEmitRes(m ? { codigo: celdaArea.codigo, m } : null)} />
            )}
            {celdaArea && esSilice && (
              <SupermadurasCelda codigo={celdaArea.base ?? celdaArea.codigo}
                onAbrir={(u) => { setSuperUnidad(u); setVerSuper(true); setVerRanking(false); setVerBarrido(false); setVerPetitorio(false); setVerCapas(false); }} />
            )}
            <div className="resumen" onClick={() => setHoja((h) => (h === "cerrada" ? "media" : "cerrada"))}>
              {res.soloSatelite ? <span className="chip-dato ok"><Satellite size={12} /> Solo satélite · sin geología</span> : <>
                {(["A", "B", "C"] as const).map((cl) => (
                  <span key={cl} className="chip-clase" style={{ background: COLOR_CLASE[cl] }}
                    title={cl === "A" ? "A · depósitos de arena silícea o cuarzosa" : cl === "B" ? "B · rocas: arenisca cuarzosa/cuarcítica o cuarcita" : "C · verificar"}>
                    {cl} {afloramientosVisibles.filter((a) => a.clase === cl).length}
                  </span>
                ))}
              </>}
              {res.escala_usada && <span className="chip-dato">{res.escala_usada}</span>}
              {cargandoS2 ? <span className="chip-dato vivo"><Satellite size={12} /> Buscando la toma más despejada…</span>
                : s2?.disponible ? (
                  <span className={s2.imagen?.despejada === false ? "chip-dato alerta" : "chip-dato ok"}
                    title={s2.imagen?.fecha_peru ? `Toma Sentinel-2 del ${s2.imagen.fecha_peru} (hora Perú)` : "Mosaico de varias fechas"}>
                    <CalendarDays size={12} /> {s2.imagen?.fecha_peru?.slice(0, 10) ?? "mosaico"}
                    {s2.imagen?.nubes_cuadricula != null && <> <Cloud size={12} /> {s2.imagen.nubes_cuadricula.toLocaleString("es-PE")} %</>}
                  </span>
                ) : null}
              {!celdaArea && <span className="chip-dato">{res.area_km2.toLocaleString("es-PE")} km²</span>}
              {resumenRestr?.prohibido && (
                <span className="chip-dato prohibido"
                  title="Áreas protegidas / restringidas para concesiones en la cuadrícula">
                  <ShieldX size={12} /> {resumenRestr.texto}
                </span>
              )}
            </div>
          </div>
          <div className="pestanas">
            <button className={pestana === "afloramientos" ? "on" : ""} onClick={() => setPestana("afloramientos")}>
              Zonas ({afloramientosVisibles.length})
            </button>
            <button className={pestana === "sentinel" ? "on" : ""} onClick={() => setPestana("sentinel")}>Satélite</button>
            <button className={pestana === "biblio" ? "on" : ""} onClick={() => { setPestana("biblio"); cargarBiblio(); }}>Bibliografía</button>
          </div>
          <div className="contenido">
            {pestana === "biblio" && (
              <>
                <p className="nota">
                  Boletines, memorias y mapas oficiales de INGEMMET que cubren {celdaArea ? `la cuadrícula ${celdaArea.codigo}` : "el área"}.
                  Los enlaces se abren en tu navegador (el repositorio de INGEMMET verifica que seas una persona).
                </p>
                {!celdaArea && <p className="vacio">La bibliografía se busca por cuadrícula: toca una en el mapa.</p>}
                {celdaArea && !biblio[celdaArea.codigo] && <p className="vacio">Buscando en el índice de boletines de INGEMMET…</p>}
                {celdaArea && biblio[celdaArea.codigo] && (() => {
                  const b = biblio[celdaArea.codigo];
                  return (
                    <div className="biblio">
                      {b.avisos.map((a) => <p key={a} className="nota alerta">{a}</p>)}
                      <h4><BookMarked size={14} /> Boletines de INGEMMET ({b.boletines.length})</h4>
                      {!b.boletines.length && <p className="nota">El índice no tiene boletines para esta zona.</p>}
                      {b.boletines.map((x) => (
                        <a key={x.url || x.titulo} className="ref" href={x.url} target="_blank" rel="noopener noreferrer">
                          <b>{x.titulo}</b>
                          <small>{x.cita} · {x.tipo}</small>
                        </a>
                      ))}
                      {b.hoja100k && (
                        <>
                          <h4><IconoMapa size={14} /> Mapa geológico integrado oficial · hoja {b.hoja100k.codigo} {b.hoja100k.nombre}</h4>
                          <div className="botones-celda">
                            {b.hoja100k.png && <a className="boton-enlace" href={b.hoja100k.png} target="_blank" rel="noopener noreferrer">Ver imagen (PNG)</a>}
                            {b.hoja100k.zip && <a className="boton-enlace" href={b.hoja100k.zip} target="_blank" rel="noopener noreferrer">Descargar paquete completo (ZIP, ~60 MB)</a>}
                          </div>
                        </>
                      )}
                      <h4><FileText size={14} /> Memorias citadas en la geología 1:50 000 ({b.memorias.length})</h4>
                      <p className="nota">Son las fuentes de los polígonos que ves en el mapa de esta cuadrícula.</p>
                      {b.memorias.map((m) => (
                        <a key={m.cita} className="ref" href={m.buscar} target="_blank" rel="noopener noreferrer">
                          <b>{m.cita}</b>
                          <small>{m.poligonos} polígono(s) · buscar en el repositorio ↗</small>
                        </a>
                      ))}
                      <h4><Search size={14} /> Búsquedas listas</h4>
                      {b.busquedas.map((x) => (
                        <a key={x.url} className="ref" href={x.url} target="_blank" rel="noopener noreferrer">
                          <b>{x.titulo}</b><small>en el repositorio de INGEMMET ↗</small>
                        </a>
                      ))}

                    </div>
                  );
                })()}
              </>
            )}
            {pestana === "afloramientos" && (
              <>
                {!res.soloSatelite && res.libres && zonasPrio.length > 0 && (() => {
                  // unidades presentes: mejor clase, ha y aptitud para vidrio de su descripción
                  const R = { alta: 0, media: 1, baja: 2, no: 3 } as const;
                  const uds = new Map<string, { clase: "A" | "B" | "C"; ha: number; nivel: AptitudVidrio["nivel"] }>();
                  for (const a of zonasPrio) {
                    const u = uds.get(a.unidad);
                    const nv = vidrioPorId[a.id]?.nivel ?? (res.material === SILICE ? "no" : "baja");
                    if (!u) uds.set(a.unidad, { clase: a.clase, ha: a.area_ha, nivel: nv });
                    else { u.ha += a.area_ha; if (a.clase < u.clase) u.clase = a.clase; if (R[nv] < R[u.nivel]) u.nivel = nv; }
                  }
                  const lista = [...uds.entries()].sort((a, b) => a[1].clase.localeCompare(b[1].clase) || R[a[1].nivel] - R[b[1].nivel] || b[1].ha - a[1].ha);
                  const propia = !!(celdaArea && unidadesElegidas[celdaArea.codigo]);
                  const aptas = lista.filter(([, u]) => u.nivel === "alta" || u.nivel === "media").map(([n]) => n);
                  return (
                    <details className="unidades-prio" open={unidadesAbiertas} onToggle={(e) => setUnidadesAbiertas((e.target as HTMLDetailsElement).open)}>
                      <summary className="up-cab"><span className="eti">Unidades en la Prioridad</span>
                        <small>{unidadesPrio.size} de {lista.length}{propia ? " · tu elección" : unidadesPorDefecto.length && zonasPrio.every((z) => z.clase === "C") ? " · todas (no hay A ni B)" : " · A y B (por defecto)"}</small></summary>
                      {s2?.disponible && <small className="up-nota">Cada unidad se analiza aislada: NDVI, anomalía ferruginosa y arcilla con percentiles de SUS píxeles.</small>}
                      <div className="up-chips">
                        {lista.map(([nombre, u]) => {
                          const on = unidadesPrio.has(nombre);
                          return (
                            <button key={nombre} className={on ? "up-chip on" : "up-chip"} aria-pressed={on}
                              title={`${nombre} · clase ${u.clase} · ${NIVEL_TEXTO[u.nivel]} · ${Math.round(u.ha).toLocaleString("es-PE")} ha en la cuadrícula`
                                + (on && prioUnidades[nombre] ? ` · pasa el ${prioUnidades[nombre].pctPasa} % de su parte visible (percentiles dentro de la unidad)` : "")}
                              onClick={() => {
                                const n = new Set(unidadesPrio);
                                if (on) n.delete(nombre); else n.add(nombre);
                                elegirUnidades([...n]);
                              }}>
                              <span className="badge" style={{ background: COLOR_CLASE[u.clase] }}>{u.clase}</span>
                              <span className="up-nom">{nombre.replace(/^Grupo [^-]+ - /, "").replace(/^Formación /, "Fm. ")}</span>
                              <i className={`up-nv ${u.nivel}`} title={NIVEL_TEXTO[u.nivel]} />
                              <small>{Math.round(u.ha).toLocaleString("es-PE")} ha{on && prioUnidades[nombre] ? ` · pasa ${prioUnidades[nombre].pctPasa} %` : ""}</small>
                            </button>
                          );
                        })}
                      </div>
                      <div className="up-atajos">
                        <button className="enlace" onClick={() => elegirUnidades(null)}>A y B</button>
                        {(esSilice || conLectura) && aptas.length > 0 && <button className="enlace" onClick={() => elegirUnidades(aptas)}>Solo aptas para vidrio</button>}
                        <button className="enlace" onClick={() => elegirUnidades(lista.map(([n]) => n))}>Todas</button>
                        <button className="enlace" onClick={() => elegirUnidades([])}>Ninguna</button>
                      </div>
                    </details>
                  );
                })()}
                {celdaArea?.escala === "CONC" && <CubicacionConcesion key={celdaArea.codigo} area={celdaArea} zonas={zonasElegidas} />}
                {prioLibre ? (() => {
                  const pl = prioLibre;
                  const lr = pl.haLibreRestr ?? 0, nr = pl.haNegRestr ?? 0;
                  const resto = Math.max(0, pl.haAlta - pl.haLibre - pl.haNegociable - pl.haNoApto - pl.haExtinguido - lr - nr);
                  const tot = Math.max(pl.haAlta, 1e-9);
                  const ct = s2?.disponible ? cortesDe(s2) : null;
                  const cats: [string, string, number][] = [["verde", "Libre", pl.haLibre], ["azul", "Concesión titulada / en trámite", pl.haNegociable],
                    ["turquesa", "Libre en área restringida (con permiso)", lr], ["violeta", "Concesión en área restringida (con permiso)", nr],
                    ["amarillo", "Chacra, poblado, vía o río", pl.haNoApto], ["celeste", "Derecho extinguido", pl.haExtinguido],
                    ["gris", "Área prohibida u otra concesión", resto]];
                  return (
                    <div className="prio-libre principal">
                      <div className="fila-prio-tit">
                        <span><b className="eti-kpi">Prioridad libre</b><small>{pl.haAlta.toLocaleString("es-PE")} ha de {unidadesPrio.size === 1 ? "la unidad elegida" : `las ${unidadesPrio.size} unidades elegidas`}{pl.sinSatelite ? " (sin limpiar)" : " que pasan los filtros"}</small></span>
                        <span className="cifra-prio"><b>{Math.round(pl.haLibre).toLocaleString("es-PE")}</b><small>ha libres{lr >= 1 ? ` + ${Math.round(lr).toLocaleString("es-PE")} con permiso` : ""}</small></span>
                        <button className={capas.s2_prioridad_libre ? "btn-libres on" : "btn-libres"} onClick={() => alternarVista("s2_prioridad_libre")}>
                          {capas.s2_prioridad_libre ? "Ocultar" : "Ver en el mapa"}</button>
                      </div>
                      <div className="barra-prio" aria-hidden>
                        {cats.map(([c, , v]) => v > 0 && <i key={c} className={c} style={{ width: `${(100 * v) / tot}%` }} />)}
                      </div>
                      <div className="cats-prio">
                        {cats.map(([c, t, v]) => (v >= 0.5 || c === "verde" || c === "azul") && (
                          <span key={c} className={`cat-p ${c}`}><i /> {t} <b>{(Math.round(v * 10) / 10).toLocaleString("es-PE")} ha</b></span>
                        ))}
                      </div>
                      <small className="criterio-prio">
                        {pl.sinSatelite
                          ? <>Sin Sentinel-2: <b>no descuenta hierro ni arcillas</b>. Activa «S2 sí» y vuelve a analizar para limpiarla.</>
                          : <>Filtros: NDVI &lt; P{Math.round((ct?.p_ndvi ?? 0.57) * 100)}
                            {" "}· ferruginosa &lt; P{Math.round((ct?.p_ferruginosa ?? 0.3) * 100)} · arcilla &lt; P{Math.round((ct?.arcilla ?? 0.3) * 100)}
                            {" "}(<button className="enlace" onClick={() => { setPestana("sentinel"); abrirCortes(null); }}>ajustar</button>).</>}
                        {" "}Carta {res.afloramientos.some((z) => z.escala === "100K") && res.afloramientos.some((z) => z.escala !== "100K") ? "1:50 000 y 1:100 000 (donde no hay 50K)" : res.escala_usada === "100K" ? "1:100 000" : "1:50 000"}; solo las unidades marcadas arriba.
                        {(lr >= 0.5 || nr >= 0.5) && <> <b>Con permiso</b> = dentro de un área restringida (ANP de uso directo, amortiguamiento, propuesta de ANP, faja marginal, concesión forestal…): se puede pedir o negociar, pero operar requiere la opinión o autorización de SERNANP, ANA, SERFOR u otra autoridad. Lo prohibido (parque o santuario nacional, arqueológica, defensa) queda fuera.</>}
                      </small>
                      {!pl.sinSatelite && s2?.disponible && pl.haLibre + pl.haNegociable < 0.5 && (() => {
                        // Sentinel-2 SÍ se analizó, pero nada pasa los filtros: decir por qué (en selva casi todo es vegetación)
                        const noVis = s2.celda?.pct_vegetacion_nubes_agua;
                        const veg = s2.imagen?.vegetacion_cuadricula;
                        return (
                          <p className="nota alerta por-que-cero">
                            <Leaf size={13} /> <span>Sentinel-2 sí se analizó{s2.imagen?.fecha_peru ? ` (toma ${s2.imagen.fecha_peru.slice(0, 10)})` : ""}, pero
                            {" "}ningún píxel {deArea} pasa los tres filtros
                            {noVis != null && noVis >= 30 ? <>: el <b>{noVis.toLocaleString("es-PE")} %</b> está cubierto de vegetación, nubes o agua{veg != null ? ` (vegetación ${veg.toLocaleString("es-PE")} %)` : ""} y el satélite no ve la roca</> : <>: casi todo queda sobre el corte de NDVI, ferruginosa o arcilla</>}.
                            {" "}Mira «Geología + NDVI» (sin hierro ni arcilla), sube el corte de NDVI con <button className="enlace" onClick={() => { setPestana("sentinel"); abrirCortes(null); }}>ajustar</button> o revisa las capas NDVI, BSI y ferruginosa en la pestaña Satélite.</span>
                          </p>
                        );
                      })()}
                      {prioNdvi && (
                        <div className="prio-ndvi">
                          <span><b className="eti">Geología + NDVI</b><small>sin descontar hierro ni arcilla</small></span>
                          <span className="cifra-prio"><b>{Math.round(prioNdvi.haLibre).toLocaleString("es-PE")}</b><small>ha libres · {Math.round(prioNdvi.haNegociable).toLocaleString("es-PE")} en concesión</small></span>
                          <button className={capas.s2_prioridad_ndvi ? "btn-libres on" : "btn-libres"} onClick={() => alternarVista("s2_prioridad_ndvi")}>
                            {capas.s2_prioridad_ndvi ? "Ocultar" : "Ver en el mapa"}</button>
                        </div>
                      )}
                      <div className="c100" id="bloque-c100">
                        <div className="fila-c100">
                          <span><b className="eti">Cuadrículas de 100 ha</b><small>grilla del catastro de INGEMMET · petitorio propuesto</small></span>
                          <button className={c100On ? "btn-libres on" : "btn-libres"} onClick={() => setC100On((v) => !v)}>{c100On ? "Quitar" : "Generar"}</button>
                        </div>
                        {c100On && (
                          <>
                            <div className="opciones-c100">
                              <label>Base <select value={c100Base} onChange={(e) => setC100Base(e.target.value as "prioridad" | "geologia")}>
                                <option value="prioridad">Prioridad libre</option><option value="geologia">Geología elegida libre (sin filtros satelitales)</option></select></label>
                              <label>Mínimo por cuadrado <select value={c100Min} onChange={(e) => setC100Min(Number(e.target.value))}>
                                {[1, 5, 10, 20, 40].map((v) => <option key={v} value={v}>{v} ha</option>)}</select></label>
                            </div>
                            <div className="mio-c100">
                              <div className="fila-c100">
                                <span><b className="eti">Mi petitorio</b><small>tú eliges los cuadrados de 100 ha en el mapa</small></span>
                                <button className={eligiendoC100 ? "btn-libres on" : "btn-libres"} onClick={() => { const v = !eligiendoC100; setEligiendoC100(v); if (v) setHoja("cerrada"); }}>
                                  {eligiendoC100 ? "Listo" : misC100.length ? "Editar" : "Elegir en el mapa"}</button>
                              </div>
                              {eligiendoC100 && <small className="nota"><b>Toca un cuadrado</b> del mapa para agregarlo; tócalo otra vez para quitarlo. De 1 a 10 cuadrados colindantes por un lado (100 a 1 000 ha). La cifra de cada cuadrado = ha libres de la base.</small>}
                              {misC100.length > 0 && (
                                <div className="prop-c100 propio">
                                  <span><b>Mío</b> {misC100.length} cuadrícula{misC100.length === 1 ? "" : "s"} · {(misC100.length * 100).toLocaleString("es-PE")} ha
                                    {miPet.pet && <small>{Math.round(miPet.pet.libre).toLocaleString("es-PE")} ha libres{miPet.pet.libreR >= 1 ? ` + ${Math.round(miPet.pet.libreR)} con permiso` : ""} · {Math.round(miPet.pet.conc)} en concesión · {Math.round(miPet.pet.noApto)} chacra/poblado/vía{miPet.pet.vertices.length ? ` · ${miPet.pet.vertices.length} vértices` : ""}</small>}
                                    {miPet.errores.map((x) => <small key={x} className="error-mp">✗ {x}</small>)}</span>
                                  <span className="acc-c100">
                                    {miPet.pet?.vertices.length ? <button className="enlace" onClick={() => llevarAPetitorio(0)}>Llevar al petitorio</button> : null}
                                    {!miPet.errores.length && <button className="enlace fuerte" title="Lo guarda como expediente y lo trata como una concesión: geología, análisis solo de él, visor 3D, láminas"
                                      onClick={guardarYAnalizarMiPetitorio}>Guardar y analizar como concesión</button>}
                                    <button className="enlace" onClick={() => celdaArea && setMiC100((m) => { const r = { ...m }; delete r[celdaArea.codigo]; return r; })}>Borrar</button>
                                  </span>
                                </div>
                              )}
                            </div>
                            <label className="auto-c100"><input type="checkbox" checked={c100Auto} onChange={(e) => setC100Auto(e.target.checked)} /> Mostrar también los propuestos automáticamente (P1, P2, P3)</label>
                            {!fuenteC100 ? <small className="nota">Esperando la {c100Base === "geologia" ? "geología libre" : "Prioridad libre"}…</small>
                              : !c100 ? <small className="nota">Midiendo cada cuadrado de 100 ha…</small>
                                : !c100.propuestas.length ? <small className="nota">Ningún cuadrado de 100 ha tiene ≥ {c100Min} ha libres de la base: baja el mínimo o usa «Geología elegida libre».</small>
                                  : !c100Auto ? null : c100.propuestas.map((x, k) => (
                                    <div key={x.n} className="prop-c100">
                                      <span><b>P{x.n}</b> {x.cuadriculas.length} cuadrícula{x.cuadriculas.length === 1 ? "" : "s"} · {(x.cuadriculas.length * 100).toLocaleString("es-PE")} ha
                                        <small>{Math.round(x.libre).toLocaleString("es-PE")} ha libres{x.libreR >= 1 ? ` + ${Math.round(x.libreR)} con permiso` : ""} · {Math.round(x.conc)} en concesión · {x.vertices.length} vértices</small></span>
                                      <button className="enlace" onClick={() => llevarAPetitorio(k + (miPet.pet?.vertices.length ? 1 : 0))}>Llevar al petitorio</button>
                                    </div>
                                  ))}
                            {c100 && c100.propuestas.length > 0 && <small className="nota">En el mapa: cifra = ha libres de cada cuadrado; contorno magenta = petitorio. Va en las láminas y el informe PDF («Cuadrículas de 100 ha» y «vértices»). Simulación: confirma en GEOCATMIN el día de presentar.</small>}
                          </>
                        )}
                      </div>
                      {s2?.disponible && (s2.pct_area_valida ?? 100) < 30 && (
                        <small className="nota alerta"><Leaf size={12} /> Sentinel-2 solo ve el <b>{s2.pct_area_valida} %</b> {deArea} (vegetación, nubes o agua):
                          lo que no se ve (vegetación densa, nubes, agua) no entra en la Prioridad libre.</small>
                      )}
                    </div>
                  );
                })() : clavePrioLibre ? (
                  <small className="nota">{errorPrioLibre ? `No se pudo cruzar la geología con las áreas libres (${errorPrioLibre}).` : "Calculando la Prioridad libre…"}</small>
                ) : !res.soloSatelite && res.libres && zonasPrio.length > 0 && !zonasElegidas.length ? (
                  <p className="nota">Ninguna unidad elegida: marca arriba la formación o el depósito que quieres en la Prioridad libre.</p>
                ) : null}
                {celdaArea && !res.soloSatelite && (
                  <BoletinesCelda codigo={celdaArea.base ?? celdaArea.codigo} materia={materiaId} unidades={[...new Set(res.afloramientos.map((a) => a.unidad))]}
                    onPuntos={setPuntosBol} onIr={(q) => mapaRef.current?.irAPunto(q.lat, q.lon, 15)} />
                )}
                {celdaArea && !res.soloSatelite && (
                  <SocialCelda codigo={celdaArea.codigo} poligono={celdaComoPoligono(celdaArea)} deArea={deArea}
                    zonas={res.afloramientos.map((z) => ({ id: z.id, geometria: z.geometria, clase: z.clase, unidad: z.unidad }))}
                    onVerCapa={() => setCapas((c) => ({ ...c, comunidades: true }))} />
                )}
                {res.libres ? (() => {
                  const L_ = res.libres;
                  const fecha = new Date(L_.consultado).toLocaleDateString("es-PE", { day: "2-digit", month: "short", year: "numeric" });
                  return (
                    <details className="libres-celda plegable" open={verCatastro} onToggle={(e) => setVerCatastro((e.target as HTMLDetailsElement).open)}>
                      <summary>
                        <b>{celdaArea?.escala === "CONC" ? "Catastro de la concesión y su entorno" : "Catastro de la cuadrícula"}</b>
                        <small>{(L_.util_pct ?? L_.libre_pct).toLocaleString("es-PE")} % utilizable · {L_.n_concesiones} derecho{L_.n_concesiones === 1 ? "" : "s"}
                          {L_.concesiones.some((k) => k.indicio_silice?.nivel === "alto") ? " · no metálica sobre roca cuarzosa" : ""}</small>
                      </summary>
                      {(() => {
                        const util = L_.util_pct ?? L_.libre_pct;
                        const noApto = Math.max(0, L_.libre_pct - util);
                        return (
                          <>
                            <div className="barra-libres" aria-hidden>
                              <i className="libre" style={{ width: `${util}%` }} />
                              <i className="noapto" style={{ width: `${noApto}%` }} />
                              <i className="neg" style={{ width: `${L_.negociable_util_pct ?? 0}%` }} />
                              <i className="con" style={{ width: `${Math.max(0, L_.concesiones_pct - (L_.negociable_util_pct ?? 0))}%` }} />
                              <i className="pro" style={{ width: `${Math.max(0, 100 - L_.libre_pct - L_.concesiones_pct)}%` }} />
                            </div>
                            <div className="leyenda-libres">
                              <span><i className="libre" />utilizable {util} %</span>
                              {L_.util_pct != null && <span><i className="noapto" />libre pero no apto {Math.round(noApto * 10) / 10} %</span>}
                              {L_.negociable_util_pct != null && <span><i className="neg" />concesionado negociable {L_.negociable_util_pct} %</span>}
                              <span><i className="con" />concesiones (resto) {Math.round(Math.max(0, L_.concesiones_pct - (L_.negociable_util_pct ?? 0)) * 10) / 10} %</span>
                              <span><i className="pro" />protegida/restringida {L_.protegido_pct} %</span>
                            </div>
                            {((L_.libre_restringido_pct ?? 0) >= 0.1 || (L_.negociable_restringido_pct ?? 0) >= 0.1) && (
                              <small className="nota-restr">De la parte protegida/restringida, <b>se puede pedir con permiso</b> el {L_.libre_restringido_pct ?? 0} % {deArea}
                                {" "}({(L_.libre_restringido_ha ?? 0).toLocaleString("es-PE")} ha libres){(L_.negociable_restringido_pct ?? 0) >= 0.1 ? ` y hay ${L_.negociable_restringido_pct} % concesionado (negociable con permiso)` : ""}:
                                {" "}área restringida (ANP de uso directo, amortiguamiento, propuesta de ANP, faja marginal…), no prohibida. Turquesa/violeta en el mapa.</small>
                            )}
                          </>
                        );
                      })()}
                      {!!L_.por_liberarse_pct && L_.por_liberarse_pct >= 0.1 && (
                        <div className="por-liberarse">
                          <b>{L_.por_liberarse_pct} % ({(L_.por_liberarse_ha ?? 0).toLocaleString("es-PE")} ha) de lo libre es derecho EXTINGUIDO</b>
                          <small>Observación: falta que INGEMMET publique su libre denunciabilidad; recién entonces se puede pedir. En el mapa se ve celeste.</small>
                        </div>
                      )}
                      {!!L_.no_apto?.length && (
                        <small className="no-apto">
                          No apto aunque libre: {L_.no_apto.map((x) => `${x.texto} ${x.ha.toLocaleString("es-PE")} ha`).join(" · ")}
                        </small>
                      )}
                      {(() => {
                        const sil = L_.concesiones.filter((k) => k.indicio_silice?.nivel === "alto");
                        return sil.length > 0 && (
                          <div className="nm-silice">
                            <Search size={13} /> <b>{sil.length} concesión(es) NO metálica(s) sobre roca cuarzosa</b>
                            <small>Indicio de que ya se busca o explota arena silícea aquí: {sil.slice(0, 3).map((k) => k.nombre).join(", ")}{sil.length > 3 ? "…" : ""}. Toca un derecho para ver la evidencia.</small>
                          </div>
                        );
                      })()}
                      {L_.n_concesiones > 0 && (
                        <button className="enlace" onClick={() => setVerConcesiones((v) => !v)}>
                          {verConcesiones ? "▾" : "▸"} {L_.n_concesiones} derecho{L_.n_concesiones === 1 ? "" : "s"} minero{L_.n_concesiones === 1 ? "" : "s"} en la cuadrícula
                        </button>
                      )}
                      {verConcesiones && (
                        <div className="lista-concesiones">
                          <small className="ayuda-con">Toca un derecho para ver su ficha (estado, pago, REINFO…).</small>
                          {L_.concesiones.slice(0, 40).map((k) => (
                            <div key={k.codigo} id={`con-${k.codigo}`}
                              className={`fila-con ${concesionAbierta === k.codigo ? "abierta" : ""} ${k.indicio_pago?.nivel === "alerta" ? "con-alerta" : ""}`}
                              onClick={() => setConcesionAbierta((c) => (c === k.codigo ? null : k.codigo))}>
                              <b>{k.nombre}</b> <small>{k.codigo}</small>
                              <span>{k.titular || "—"}</span>
                              <small>{k.estado} · {k.sustancia || "—"} · {k.ha_en_cuadricula.toLocaleString("es-PE")} ha aquí
                                {k.fecha_petitorio ? ` · petitorio ${k.fecha_petitorio}` : ""}
                                {k.indicio_pago?.nivel === "alerta" ? " · ⚠ posible caducidad" : ""}
                                {k.reinfo?.length ? ` · ${k.reinfo.length} REINFO` : ""}</small>
                              {k.sustancia === "no metálica" && (k.material_probable || k.indicio_silice) && (
                                <small className={`chip-nm ${k.indicio_silice?.nivel ?? ""}`}>
                                  {k.indicio_silice?.nivel === "alto" ? "probable sílice / arena silícea" : k.material_probable?.material ?? "posible arena"}
                                  {k.actividad?.nivel === "alta" ? " · en explotación" : ""}
                                </small>
                              )}
                              {concesionAbierta === k.codigo && fichaConcesion(k)}
                            </div>
                          ))}
                          {L_.concesiones.length > 40 && <small>…y {L_.concesiones.length - 40} más (ver capa «Catastro minero»).</small>}
                        </div>
                      )}
                      <div className="pie-libres">
                        <small title={L_.nota_uso ?? ""}>INGEMMET, {fecha}{L_.catastro_actualizado ? ` (catastro al ${L_.catastro_actualizado})` : ""} · se renueva cada {DIAS_LIBRES} días</small>
                        {celdaArea && (
                          <button className="btn-libres" disabled={actualizandoLibres === celdaArea.codigo}
                            onClick={() => refrescarLibres(celdaArea)}>
                            {actualizandoLibres === celdaArea.codigo ? "Actualizando…" : <><RefreshCw size={12} /> Actualizar</>}
                          </button>
                        )}
                        <button className="btn-libres" onClick={() => setCapas((x) => ({ ...x, areas_libres: !x.areas_libres }))}>
                          {capas.areas_libres ? "Ocultar en el mapa" : "Ver en el mapa"}
                        </button>
                      </div>
                    </details>
                  );
                })() : celdaArea && res.libres === undefined && !res.soloSatelite && (
                  <div className="libres-celda">
                    <small>Este análisis es anterior a las áreas libres.</small>
                    <button className="btn-libres" disabled={actualizandoLibres === celdaArea.codigo} onClick={() => refrescarLibres(celdaArea)}>
                      {actualizandoLibres === celdaArea.codigo ? "Consultando…" : "Calcular áreas libres"}
                    </button>
                  </div>
                )}
                {res.restricciones && res.restricciones.length > 0 && (
                  <details className={`restricciones plegable ${res.restricciones.some((r) => r.nivel === "prohibido") ? "prohibido" : ""}`}>
                    <summary>
                      <b>{res.restricciones.some((r) => r.nivel === "prohibido") ? <ShieldX size={13} /> : <ShieldAlert size={13} />} Áreas protegidas o restringidas ({res.restricciones.length})</b>
                      <small>{res.restricciones.reduce((t, r) => t + r.pct_cuadricula, 0).toLocaleString("es-PE", { maximumFractionDigits: 1 })} % {deArea} · ya descontadas de la Prioridad libre</small>
                    </summary>
                    {res.restricciones.filter((r) => r.pct_cuadricula >= 1 || r.nivel === "prohibido").slice(0, 8).map((r) => (
                      <div key={r.tipo + r.nombre} className="fila-restr">
                        <span className={r.nivel === "prohibido" ? "nivel prohibido" : "nivel restringido"}>
                          {r.nivel === "prohibido" ? "No concesionable" : "Restringido"}
                        </span>
                        <span>
                          <b>{r.nombre}</b> · {r.tipo}{r.categoria ? ` (${r.categoria.toLowerCase()})` : ""}
                          <small>{r.pct_cuadricula < 0.1 ? "<0,1" : r.pct_cuadricula} % {deArea}{r.norma ? ` · ${r.norma}` : ""}</small>
                        </span>
                      </div>
                    ))}
                    {res.restricciones.filter((r) => !(r.pct_cuadricula >= 1 || r.nivel === "prohibido")).length > 0 && (
                      <small>…y {res.restricciones.filter((r) => !(r.pct_cuadricula >= 1 || r.nivel === "prohibido")).length} áreas restringidas menores (ver capa en el mapa).</small>
                    )}
                    <small className="nota-legal">
                      No concesionable: no se otorgan derechos. Restringido: requiere opinión previa (SERNANP u otra). Referencial: confirmar con INGEMMET y SERNANP.
                    </small>
                  </details>
                )}
                {res.soloSatelite && celdaArea && (
                  <button className="primario ancho" disabled={fase === "buscando" || cargandoS2}
                    onClick={() => analizarCelda(celdaArea, true)}>
                    Agregar la geología (zonas A/B/C) a {celdaArea.codigo}
                  </button>
                )}
                {res.avisos.map((a) => <p key={a} className="nota alerta">{a}</p>)}
                {formacionSel && (
                  <p className="nota alerta">
                    Filtrado a <b>{formacionSel.nombre}</b>: {afloramientosVisibles.length} de {res.afloramientos.length} zonas.{" "}
                    <button className="enlace" onClick={() => elegirFormacion(null)}>Ver todas</button>
                  </p>
                )}
                {!afloramientosVisibles.length && <p className="vacio">Sin zonas favorables{formacionSel ? " de esta formación" : ""} en esta área.</p>}
                {(afloramientosVisibles.length > 1 || celdaArea) && (
                  <div className="orden">
                    {afloramientosVisibles.length > 1 && <>Ordenar:
                    <button className={orden === "vidrio" ? "on" : ""} onClick={() => setOrden("vidrio")}
                      title="Aptitud para vidrio flotado según la descripción: arena o arenisca cuarzosa, grano medio-grueso, clara, sin hierro ni rocas finas intercaladas">Vidrio</button>
                    {prioLibre && (
                      <button className={orden === "oportunidad" ? "on" : ""} onClick={() => setOrden("oportunidad")}>Ha libres</button>
                    )}
                    <button className={orden === "clase" || (orden === "oportunidad" && !prioLibre) ? "on" : ""} onClick={() => setOrden("clase")}>Clase</button>
                    <button className={orden === "distancia" ? "on" : ""} onClick={() => setOrden("distancia")}>Más cerca</button></>}
                    {celdaArea && (
                      <button className={curvas && curvasDe === celdaArea.codigo ? "curvas on" : "curvas"} onClick={alternarCurvas} disabled={curvas === "cargando"}
                        title={curvas && curvas !== "cargando" && curvasDe === celdaArea.codigo
                          ? `Curvas cada ${curvas.intervalo_m} m (gruesas cada ${curvas.intervalo_m * 5} m) · ${curvas.cota_min}–${curvas.cota_max} m s. n. m. · Copernicus DEM 30 m`
                          : "Curvas de nivel (Copernicus DEM 30 m; la 1.ª vez en una zona tarda ~1 min)"}>
                        <Mountain size={13} /> {curvas === "cargando" ? "…" : "Curvas"}
                      </button>
                    )}
                  </div>
                )}
                {nNoAptas > 0 && (
                  <p className="nota no-aptas">{verNoAptas
                    ? <>Se muestran también {nNoAptas} zona{nNoAptas > 1 ? "s" : ""} no apta{nNoAptas > 1 ? "s" : ""} para vidrio. <button className="enlace" onClick={() => setVerNoAptas(false)}>Ocultarlas</button></>
                    : <>{nNoAptas} zona{nNoAptas > 1 ? "s" : ""} no apta{nNoAptas > 1 ? "s" : ""} para vidrio por su descripción ({esSilice ? "limolitas, lutitas, calizas o rocas con hierro como roca principal" : "la roca de interés no aparece o la malogran volcánicas, máficos o hierro"}) oculta{nNoAptas > 1 ? "s" : ""}. <button className="enlace" onClick={() => setVerNoAptas(true)}>Ver</button></>}
                  </p>
                )}
                {afloramientosOrdenados.map((a) => {
                  const st = statsPorId[a.id];
                  const vd = vidrioPorId[a.id];
                  return (
                    <div key={a.id} className={zonaSel === a.id ? "item sel" : "item"} onClick={() => irA(a)}>
                      <span className="badge" style={{ background: COLOR_CLASE[a.clase] }}>{a.clase}</span>
                      <div className="cuerpo">
                        <b>{a.unidad}</b> <small>{a.area_ha.toLocaleString("es-PE")} ha</small>
                        <span className="km">{formatoKm(km(a.centro[1], a.centro[0]))}</span>
                        {(() => {
                          const k = claveTon(a);
                          const tn = tonelajes[k];
                          if (!tn) return null;
                          if (tn === "cargando") return <small className="ton-dato">Midiendo el relieve… (la 1.ª vez en una zona baja el DEM, ~1 min)</small>;
                          if ("error" in tn) {
                            return <button className="enlace ton-btn" onClick={(e) => { e.stopPropagation(); calcularTonelaje(a); }}><Mountain size={13} /> Reintentar tonelaje ({tn.error})</button>;
                          }
                          const rec = tn.metodos[tn.recomendado];
                          const p = paramTon[k] ?? {};
                          return (
                            <div className="tonelaje" onClick={(e) => e.stopPropagation()}>
                              <div className="ton-principal">
                                <Mountain size={13} /> <b>≈ {fmtT(rec.total.toneladas)}</b> <small>({fmtM3(rec.total.volumen_m3)} · espesor medio {rec.total.espesor_medio_m} m)</small>
                                {rec.libre && <div>en área libre: <b>≈ {fmtT(rec.libre.toneladas)}</b> <small>({rec.libre.area_ha.toLocaleString("es-PE")} ha)</small></div>}
                                <small>método: <b>{rec.metodo}</b> — {tn.por_que}</small>
                              </div>
                              <table className="ton-tabla">
                                <thead><tr><th>Método</th><th>Toda la zona</th>{rec.libre && <th>Solo libre</th>}<th>Esp. medio</th></tr></thead>
                                <tbody>
                                  {(["cerro", "dunas", "manto"] as const).map((m) => {
                                    const x = tn.metodos[m];
                                    return (
                                      <tr key={m} className={m === tn.recomendado ? "rec" : ""} title={x.explica}>
                                        <td>{m === tn.recomendado ? "★ " : ""}{x.metodo}</td>
                                        <td>{fmtT(x.total.toneladas)}</td>
                                        {rec.libre && <td>{x.libre ? fmtT(x.libre.toneladas) : "—"}</td>}
                                        <td>{x.total.espesor_medio_m} m</td>
                                      </tr>
                                    );
                                  })}
                                </tbody>
                              </table>
                              <div className="ton-params">
                                <label>Potencia del manto (m)
                                  <input inputMode="decimal" placeholder={String(tn.potencia_manto_m)} value={p.potencia_manto ?? ""}
                                    onChange={(e) => setParamTon((x) => ({ ...x, [k]: { ...x[k], potencia_manto: e.target.value } }))} /></label>
                                <label>Densidad (t/m³)
                                  <input inputMode="decimal" placeholder={String(tn.densidad_t_m3)} value={p.densidad ?? ""}
                                    onChange={(e) => setParamTon((x) => ({ ...x, [k]: { ...x[k], densidad: e.target.value } }))} /></label>
                                <button className="btn-libres" onClick={() => calcularTonelaje(a)}>Recalcular</button>
                              </div>
                              <small className="ton-nota">Cotas {tn.cota_min_m}–{tn.cota_max_m} m s. n. m. · {tn.dem}. {tn.nota}</small>
                            </div>
                          );
                        })()}
                        {vd && (
                          <div className={`vidrio-zona ${vd.nivel}`} title={`Lectura de la descripción de INGEMMET (no es análisis químico) · puntaje ${vd.puntaje}/100`}>
                            <div className="vz-cab"><span className="vz-nivel">{NIVEL_TEXTO[vd.nivel]}</span>
                              {vd.roca && <b>{vd.roca}</b>}
                              {vd.a_favor.length > 1 && <small className="vz-mas">{vd.a_favor.slice(1).join(" · ")}</small>}</div>
                            {!!vd.en_contra.length && <small className="vz-menos">En contra: {vd.en_contra.join(" · ")}</small>}
                            {vd.estratos.length
                              ? <div className="vz-estrato"><span className="eti">Estrato</span>{vd.estratos.map((e, i) => (
                                  <mark key={i} className={e.tipo} title={`${e.roca} · ${e.tipo === "potente" ? "estratos potentes: favorable para cantera" : e.tipo === "delgado" ? "estratos delgados: más mezcla con otras rocas" : "espesor medio"}`}>{e.texto}</mark>))}
                                  {vd.espesor && <small> · unidad ≈ {vd.espesor}</small>}</div>
                              : vd.roca && <small className="vz-sin">Estrato: la descripción no lo indica{vd.espesor ? ` · unidad ≈ ${vd.espesor}` : ""}</small>}
                          </div>
                        )}
                        {a.restriccion?.nivel === "prohibido" && (
                          <div className="restr-zona prohibido"><ShieldX size={12} /> {a.restriccion.pct} % en área NO concesionable: {a.restriccion.nombres.slice(0, 2).join(", ")}</div>
                        )}
                        {(() => {
                          const z = prioLibre?.porZona[a.id];
                          if (!z || z.haAlta <= 0) return null;
                          const t = Math.max(z.haAlta, 1e-9);
                          return (
                            <div className={`prio-zona ${z.haLibre > 0 ? "si" : "no"}`}>
                              <div title={`De ${z.haAlta.toLocaleString("es-PE")} ha${prioLibre?.sinSatelite ? "" : " limpias"} de la zona`}><b className="ha-libre">{Math.round(z.haLibre).toLocaleString("es-PE")} ha libres</b>
                                <small> · {Math.round(z.haNegociable).toLocaleString("es-PE")} concesión · {Math.round(z.haNoApto).toLocaleString("es-PE")} chacra/vía
                                  {z.haExtinguido >= 1 ? ` · ${Math.round(z.haExtinguido).toLocaleString("es-PE")} extinguidas` : ""}
                                  {(z.haLibreRestr ?? 0) >= 1 ? ` · ${Math.round(z.haLibreRestr).toLocaleString("es-PE")} libres con permiso` : ""}</small></div>
                              <div className="barra-prio mini" aria-hidden>
                                <i className="verde" style={{ width: `${(100 * z.haLibre) / t}%` }} />
                                <i className="azul" style={{ width: `${(100 * z.haNegociable) / t}%` }} />
                                <i className="amarillo" style={{ width: `${(100 * z.haNoApto) / t}%` }} />
                                <i className="celeste" style={{ width: `${(100 * z.haExtinguido) / t}%` }} />
                                <i className="turquesa" style={{ width: `${(100 * (z.haLibreRestr ?? 0)) / t}%` }} />
                                <i className="violeta" style={{ width: `${(100 * (z.haNegRestr ?? 0)) / t}%` }} />
                              </div>
                            </div>
                          );
                        })()}
                        {st && (
                          <div className="s2-zona" title={`De lo visible para Sentinel-2 (${st.pct_validos} % de la zona)`}>
                            <Satellite size={12} /> <b>{st.limpia_pct != null ? Math.round(st.limpia_pct) : "—"} % limpia</b>
                            <small> · Fe {st.anomalia_hierro_pct != null ? Math.round(st.anomalia_hierro_pct) : "—"} % · arcilla {st.anomalia_arcilla_pct != null ? Math.round(st.anomalia_arcilla_pct) : "—"} %
                              {st.ndvi_pct != null ? ` · NDVI ${Math.round(st.ndvi_pct)} · BSI ${Math.round(st.bsi_pct ?? 0)} · ferrug. ${Math.round(st.ferruginosa_pct ?? 0)}` : ""}</small>
                          </div>
                        )}
                        {!!a.concesiones?.length && (
                          <div className="con-zona" onClick={(e) => e.stopPropagation()}>
                            {(() => {
                              const act = a.concesiones.filter((k) => !k.extinguido);
                              const ext = a.concesiones.filter((k) => k.extinguido);
                              const lista = (ks: typeof act) => ks.slice(0, 2).map((k, i) => (
                                <span key={k.codigo}>{i > 0 && " · "}
                                  <button className="enlace" title={`${k.estado} · ${k.pct} % de la zona`} onClick={() => abrirConcesion(k.codigo)}>{k.nombre}</button>
                                </span>
                              ));
                              return (
                                <>
                                  {!!act.length && <div><Pickaxe size={12} /> {lista(act)}{act.length > 2 && <small> +{act.length - 2}</small>}</div>}
                                  {!!ext.length && <div className="ext-zona" title="Extinguido: libre con observación (falta publicar la libre denunciabilidad)">Extinguido: {lista(ext)}</div>}
                                </>
                              );
                            })()}
                          </div>
                        )}
                        <div className="acciones-zona" onClick={(e) => e.stopPropagation()}>
                          {botonRuta(a.centro[1], a.centro[0])}
                          {!tonelajes[claveTon(a)] && (
                            <button className="enlace" onClick={() => calcularTonelaje(a)} title="Volumen y toneladas con el relieve (Copernicus DEM 30 m)"><Mountain size={13} /> Tonelaje</button>
                          )}
                        </div>
                        <details className="geo-zona" onClick={(e) => e.stopPropagation()}>
                          <summary>{a.litologia || a.roca_dominante || "Geología"} <small>· {a.escala === "50K" ? "1:50 000" : "1:100 000"}</small></summary>
                          <div className="ficha-geo">
                            {((a.rocas?.length ? a.rocas : a.roca_dominante ? [a.roca_dominante] : []) as string[]).map((r, k) => (
                              <div key={k}><span>{["Roca principal", "Roca secundaria", "Roca terciaria"][k]}</span><b>{r}</b></div>
                            ))}
                            {a.descripcion && a.descripcion !== a.litologia && (
                              <div className="desc"><span>Descripción <small>(verde = roca silícea · rojo = no sirve para vidrio)</small></span>
                                {(vd?.tramos.length ? vd.tramos : [{ texto: a.descripcion, tono: "neutro" as const }]).map((t, i) => (
                                  <span key={i} className={`tramo ${t.tono}`} title={t.roca}>{t.texto}</span>
                                ))}
                              </div>
                            )}
                            <div className="desc"><span>Por qué es {a.clase}</span>{a.motivo}</div>
                          </div>
                        </details>
                      </div>
                    </div>
                  );
                })}
              </>
            )}
            {pestana === "sentinel" && (
              <>
                {res.soloSatelite ? (
                  <p className="nota">
                    <b>Solo satélite:</b> NDVI, BSI, anomalías ferruginosas, arcillas y fotos de toda la cuadrícula, sin la geología (no hay Prioridad libre).
                    Para saber qué formación es y dónde está libre, agrega la geología en la pestaña «Zonas». No mide SiO₂.
                  </p>
                ) : null}
                {!s2 && (celdaArea ? (
                  <button className="primario ancho" disabled={cargandoS2} onClick={() => analizarCelda(celdaArea, true)}>
                    {cargandoS2 ? "Procesando Sentinel-2…" : `Agregar Sentinel-2 a la cuadrícula ${celdaArea.codigo}`}
                  </button>
                ) : (
                  <p className="nota alerta">
                    Sentinel-2 se analiza por <b>cuadrícula 1:25 000</b> (~190 km², para cuidar los créditos de Copernicus).
                    Toca una cuadrícula en el mapa y usa «Analizar cuadrícula».
                  </p>
                ))}
                {cargandoS2 && s2 === null && celdaArea && <p className="nota">Buscando la toma Sentinel-2 más despejada sobre la cuadrícula (últimos 18 meses) y descargándola…</p>}
                {s2 && !s2.disponible && <p className="nota alerta">Sentinel-2 no está activo en el servidor: {s2.motivo}</p>}
                {s2?.disponible && (
                  <>
                    {capasUnidad && !res.soloSatelite && (
                      <div className="ambito-s2" role="radiogroup" aria-label="Ámbito de los índices">
                        <span className="eti">NDVI, BSI, ferruginosa y arcillas en</span>
                        <button className={indicesPorUnidad ? "on" : ""} onClick={() => cambiarAmbito(true)}
                          title="Solo dentro de las unidades elegidas para la Prioridad, con percentiles de cada unidad (coinciden con el corte)">Unidades elegidas ({unidadesPrio.size})</button>
                        <button className={!indicesPorUnidad ? "on" : ""} onClick={() => cambiarAmbito(false)}
                          title="Toda la cuadrícula, con percentiles de la cuadrícula (referencia)">Toda la cuadrícula</button>
                      </div>
                    )}
                    <div className="ver-s2">

                      {VISTAS_S2.filter((v) => hayVista(v.id)).map((v) => {
                        const foco = ({ s2_arcillas: "arcilla", s2_ferruginosas: "ferruginosa", s2_ndvi: "ndvi" } as Partial<Record<IdVista, FocoCorte>>)[v.id];
                        return (
                          <span key={v.id} className="grupo-btn">
                            <button className={capas[v.id] ? "on" : ""} aria-pressed={capas[v.id]}
                              title={v.grupo === "bandas" ? "Foto de fondo (una a la vez)" : "Se suma a las demás"}
                              onClick={() => alternarVista(v.id)}>
                              <i className="muestra" style={{ background: v.muestra }} />{v.nombre.replace(/ \(.*\)$/, "")}
                              {v.grupo === "bandas" && <small> <Camera size={11} /></small>}
                            </button>
                            {foco && recalculable(s2) && (
                              <button className="histo-capa" title={`Histograma de ${v.nombre.replace(/ \(.*\)$/, "").toLowerCase()}: mover el corte y ver la capa sola`}
                                onClick={() => abrirCortes(foco)} aria-label={`Histograma de ${v.nombre}`}><SlidersHorizontal size={14} /></button>
                            )}
                          </span>
                        );
                      })}
                      <button className={!sentinelVisible ? "on" : ""} onClick={() => setCapas((c) => ({ ...c, ...soloVista(null) }))}>Ninguna</button>
                    </div>
                    {s2?.disponible && !s2.solo_satelite && !s2.capas?.ndvi && (
                      <div className="aviso-capas">
                        <span><b>NDVI</b>, <b>BSI</b> y <b>Anomalías ferruginosas</b> no están en este análisis (es anterior a esas capas).</span>
                        <button disabled={cargandoS2} onClick={() => { if (confirm("¿Buscar una toma nueva para generar NDVI, BSI y Anomalías ferruginosas? Reemplaza la imagen guardada y gasta créditos de Copernicus (o usa AWS gratis si no hay cupo).")) nuevaToma(); }}>
                          <RefreshCw size={13} /> Nueva toma</button>
                      </div>
                    )}
                    {vistasActivas.length > 0 && (
                      <div className="opacidades">
                        <small className="eti">Opacidad</small>
                        {vistasActivas.map((v) => (
                          <div key={v.id} className="fila-opac"><i className="muestra" style={{ background: v.muestra }} /><span>{v.nombre.replace(/ \(.*\)$/, "")}</span>{deslizador(v.id)}</div>
                        ))}
                      </div>
                    )}
                    {verCortes && celdaArea ? (
                      <CortesS2 key={celdaArea.codigo} s2={s2} haCelda={haCelda(celdaArea)}
                        onVista={(x) => setS2(x)}
                        onListo={(x, c) => {
                          setS2(x); guardarCortes(c); setVerCortes(false);
                          if (res.soloSatelite) recordar(celdaArea.codigo, res, x); else registrarCelda(celdaArea, res, x);
                        }}
                        onCerrar={() => setVerCortes(false)}
                        foco={cortesFoco} capaVista={capaCorte} onVerCapa={verCapaCorte}
                        prioridad={res.soloSatelite ? undefined : prioLibre ? { libre: prioLibre.haLibre, negociable: prioLibre.haNegociable, total: prioLibre.haAlta } : null} />
                    ) : (
                      <div className="corte-actual">
                        {(() => {
                          const ct = cortesDe(s2);
                          const ce = s2.celda;
                          const c4 = ct ?? cortesGuardados();
                          const P = (x: number) => `P${Math.round(x * 100)}`;
                          return (
                            <span>
                              <b>Filtros de la Prioridad libre</b>: NDVI &lt; {P(c4.p_ndvi)} · ferruginosa &lt; {P(c4.p_ferruginosa)} · arcilla &lt; {P(c4.arcilla)}
                              <br /><small>Pasa los tres el <b>{ce?.pct_cumple ?? "—"} %</b> {deArea}
                                {!conNdviBsi(s2) && " (análisis anterior: sin NDVI; «Nueva toma» para los tres)"}</small>
                            </span>
                          );
                        })()}
                        <button onClick={() => abrirCortes(null)}>Ajustar con histograma</button>
                      </div>
                    )}
                    {s2.imagen && celdaArea && (
                      <details className={`toma plegable ${s2.imagen.despejada === false || s2.imagen.metodo === "mosaico" ? "alerta" : "ok"}`}>
                        <summary>
                          <b><CalendarDays size={13} /> Toma {s2.imagen.metodo === "una_fecha" ? s2.imagen.fecha_peru : "mosaico de varias fechas"}</b>
                          <small>{s2.imagen.nubes_cuadricula != null ? `nubes ${s2.imagen.nubes_cuadricula.toLocaleString("es-PE")} %` : ""}
                            {s2.imagen.vegetacion_cuadricula != null ? ` · vegetación ${s2.imagen.vegetacion_cuadricula.toLocaleString("es-PE")} %` : ""}
                            {guardados.has(celdaArea.codigo) ? " · guardado" : cacheCeldas.current.has(celdaArea.codigo) ? " · guardando…" : " · sin guardar"}</small>
                        </summary>
                        <small>
                          {s2.imagen.metodo === "una_fecha"
                            ? <>Sentinel-2 L2A, hora de Perú (UTC {s2.imagen.fecha_utc?.slice(0, 16).replace("T", " ")}). {s2.imagen.despejada
                              ? `La despejada con menos vegetación (época seca primero) entre ${nCandidatas(s2.imagen.candidatas)} tomas de 18 meses.`
                              : `Ninguna de las ${nCandidatas(s2.imagen.candidatas)} tomas estuvo despejada: se usó la de menos nubes (las nubes se excluyen).`}
                              {s2.fuente ? ` Fuente: ${s2.fuente}.` : ""}</>
                            : s2.imagen.nota}
                          {" "}Guardado en este dispositivo: se vuelve a abrir sin gastar créditos.
                        </small>
                        <div className="botones-celda">
                          {!guardados.has(celdaArea.codigo) && !cacheCeldas.current.has(celdaArea.codigo) && (
                            <button className="primario" onClick={() => recordar(celdaArea.codigo, res, s2)}><Save size={13} /> Guardar</button>
                          )}
                          <button disabled={cargandoS2} onClick={() => {
                            if (confirm("¿Buscar una toma nueva? Reemplaza la imagen guardada y gasta créditos de Copernicus.")) nuevaToma();
                          }}><RefreshCw size={13} /> Nueva toma</button>
                          <button disabled={!guardados.has(celdaArea.codigo)} onClick={() => {
                            if (confirm(`¿Borrar el análisis guardado de ${celdaArea.codigo}? Seguirás viéndolo hasta salir de la cuadrícula; después habría que analizarla de nuevo.`)) {
                              olvidarAnalisis(celdaArea.codigo);
                            }
                          }}><Trash2 size={13} /> Borrar</button>
                        </div>
                      </details>
                    )}
                    {s2.celda && (
                      <div className="resumen-celda">
                        <div className="cifras">
                          {s2.celda.pct_interes != null && <span><b>{s2.celda.pct_interes}% → {s2.celda.pct_silice_limpia}%</b><small>zonas A y B → pasan los filtros</small></span>}
                          <span><b>{s2.celda.pct_cumple ?? "—"}%</b><small>pasa los tres filtros</small></span>
                          <span><b>{s2.celda.pct_vegetacion_nubes_agua}%</b><small>no visible (vegetación, nubes, agua)</small></span>
                        </div>
                      </div>
                    )}
                    {!!s2.afloramientos?.length && (
                      <table className="tabla-s2">
                        <thead><tr><th /><th>Zona</th><th title="% de la zona que pasa los tres filtros (NDVI, ferruginosa, arcilla)">Pasa</th><th title="% de lo visible con hierro sobre el corte">Fe</th>
                          <th title="% de lo visible con arcilla sobre el corte">Arc.</th><th title="NDVI: vegetación (0–100 en la cuadrícula)">NDVI</th><th title="BSI: suelo o roca desnuda (0–100 en la cuadrícula)">BSI</th>
                          <th title="Ferruginosa B4/B2 + B4/B3 (0–100 en la cuadrícula)">Ferr.</th></tr></thead>
                        <tbody>
                          {(s2.afloramientos ?? []).map((st) => {
                            const a = res.afloramientos.find((x) => x.id === st.id);
                            if (!a) return null;
                            const n = (v?: number | null) => (v == null ? "—" : Math.round(v));
                            return (
                              <tr key={st.id} onClick={() => irA(a)} title={`${a.unidad} · ${a.area_ha.toLocaleString("es-PE")} ha · ${st.pct_validos} % visible`}>
                                <td><span className="badge" style={{ background: COLOR_CLASE[a.clase] }}>{a.clase}</span></td>
                                <td className="nom">{a.unidad.replace(/^Grupo [^-]+ - /, "")}</td>
                                <td className="bueno">{n(st.limpia_pct)}</td><td>{n(st.anomalia_hierro_pct)}</td><td>{n(st.anomalia_arcilla_pct)}</td>
                                <td>{n(st.ndvi_pct)}</td><td>{n(st.bsi_pct)}</td><td>{n(st.ferruginosa_pct)}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    )}
                  </>
                )}
              </>
            )}
            <p className="fuente">{res.fuente} · {res.segundos}s</p>
          </div>
        </div>
      )}

      <BarraCoord fuente={fuenteCursor} />

      {fase === "inicio" && !res && !area && !celdaSel && !formacionSel && !verCatalogo && !sugerir && !resaltado && !bienvenidaVista && (
        <div className="bienvenida">
          <button className="cerrar-bienvenida" aria-label="Cerrar" onClick={() => {
            setBienvenidaVista(true);
            try { localStorage.setItem("prospector-rmi:bienvenida-vista", "1"); } catch { /* sin almacenamiento */ }
          }}><X size={14} /></button>
          <span>{tactil
            ? <><b>Un toque</b> muestra la geología del punto · <b>dos toques</b> abren la cuadrícula para <b>«Analizar cuadrícula»</b>.</>
            : <><b>Toca una cuadrícula</b> del mapa o escribe su código arriba, y elige <b>«Analizar cuadrícula»</b> o <b>«Ver información»</b>.</>}</span>
          <small>{tactil ? "También puedes escribir el código de la cuadrícula arriba" : "Clic derecho enfoca la cuadrícula"} · ★ guarda en carpetas · la biblioteca reúne tus carpetas y las formaciones de interés.</small>
        </div>
      )}
    </div>
  );
}
