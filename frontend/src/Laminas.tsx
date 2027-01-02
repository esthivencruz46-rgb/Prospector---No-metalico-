// Láminas cartográficas profesionales de una cuadrícula (y de la ruta): la app arma el contenido con lo
// que ya tiene del análisis y el servidor dibuja la lámina A3 (backend/laminas.py): marco UTM, norte,
// escalas, ubicación por departamento, leyenda, datos y membrete.
import { useEffect, useRef, useState } from "react";
import { CheckSquare, Download, FileImage, Loader2, Square, X } from "lucide-react";
import { CLASES_COLOR, conNdviBsi, cortesDe, cortesGuardados, recalculable, recalcular } from "./cortes";

/** Leyenda de 10 clases (tramos de percentil del rango mostrado). */
const leyendaClases = (p0: number, menos: string, mas: string) => CLASES_COLOR.map((color, i) => {
  const a = Math.round(100 * (p0 + ((1 - p0) * i) / 10)), b = Math.round(100 * (p0 + ((1 - p0) * (i + 1)) / 10));
  return { color, texto: `Clase ${i + 1} · P${a}–P${b}${i === 0 ? ` (${menos})` : i === 9 ? ` (${mas})` : ""}` };
});
import { api, API_URL, despertarServidor, pedirCrudo, type Afloramiento, type ConcesionElegida, type GeologiaConcesion, type ResultadoBusqueda, type ResultadoSentinel, type Ruta } from "./api";
import { gms, puntoYPoligono, utm, type Celda } from "./geo";
import { costoPlanta, hayCostos, leerCostos, soles, textoParametros } from "./costos";
import { etiquetaPet, type ResultadoC100 } from "./cuadriculas100";
import { guardarArchivo, pantallaEncendida, recordarInforme, tomarInforme } from "./guardar";
import { enfoqueEmit, nombreCorto, type ClaseEmit, type MineralesEmit } from "./EmitCelda";
import { filtrarPng, leerSel } from "./emitFiltro";
import type { ObsUbicada } from "./campo";
import { leerAdjunto } from "./almacen";

type Tipo = "natural" | "swir" | "ndvi" | "bsi" | "ferruginosas" | "arcillas" | "emit_g2" | "emit_g1" | "protegidas" | "concesiones" | "libres"
  | "geologia_completa" | "geologia_desc" | "topografia" | "vista3d" | "carta_nacional" | "geologia_libre" | "prioridad" | "prioridad_ndvi" | "petitorio" | "petitorio_vertices" | "ruta" | "antecedentes" | "unidades" | "lugares" | "estratigrafia" | "figuras" | "analisis" | "geologia"
  | "introduccion" | "metodos" | "referencias" | "coordenadas" | "social" | "perfil" | "contacto" | "campo";
/** páginas de texto del informe (pie «Página N de T» y título de capítulo); las demás son LÁMINAS con cajetín */
const TEXTO = new Set<Tipo>(["introduccion", "metodos", "coordenadas", "petitorio_vertices", "antecedentes", "unidades", "estratigrafia",
  "figuras", "analisis", "referencias", "social", "contacto", "campo"]);
/** solo tienen sentido dentro del informe (no como lámina suelta) */
const SOLO_INFORME = new Set<Tipo>(["introduccion", "metodos", "referencias"]);
/** INFORME DE INVESTIGACIÓN (25/12/2026, pedido del usuario: «más presentable, que sea de investigación»): capítulos en
 *  orden; los que quedan sin páginas se saltan y se renumeran. Resultados va en subcapítulos con título. */
const CAPITULOS: { titulo: string; subs: { titulo?: string; tipos: Tipo[] }[] }[] = [
  { titulo: "Introducción y área de estudio", subs: [{ tipos: ["introduccion", "carta_nacional", "coordenadas", "ruta"] }] },
  { titulo: "Materiales y métodos", subs: [{ tipos: ["metodos"] }] },
  { titulo: "Resultados", subs: [
    { titulo: "Geología y relieve", tipos: ["geologia_completa", "geologia_desc", "contacto", "perfil", "topografia", "vista3d"] },
    { titulo: "Observaciones de campo", tipos: ["campo"] },
    { titulo: "Teledetección Sentinel-2", tipos: ["natural", "swir", "ndvi", "bsi", "ferruginosas", "arcillas", "emit_g2", "emit_g1"] },
    { titulo: "Condición legal y social del área", tipos: ["protegidas", "concesiones", "libres", "social"] },
    { titulo: "Áreas prioritarias y petitorio", tipos: ["geologia_libre", "prioridad", "prioridad_ndvi", "petitorio", "petitorio_vertices"] }] },
  { titulo: "Antecedentes bibliográficos", subs: [{ tipos: ["antecedentes", "unidades", "lugares", "estratigrafia", "figuras"] }] },
  { titulo: "Síntesis, conclusiones y recomendaciones", subs: [{ tipos: ["analisis"] }] },
  { titulo: "Referencias", subs: [{ tipos: ["referencias"] }] },
];
/** título de cada página de texto en el índice */
const TITULO_TEXTO: Partial<Record<Tipo, string>> = {
  introduccion: "Introducción", metodos: "Materiales y métodos", antecedentes: "Antecedentes bibliográficos",
  unidades: "Análisis bibliográfico de las unidades elegidas", estratigrafia: "Estratigrafía y lugares citados",
  figuras: "Figuras y tablas de los documentos", analisis: "Síntesis, conclusiones y recomendaciones", referencias: "Referencias",
  petitorio_vertices: "Petitorio: cuadrículas y vértices UTM",
  social: "Condición social: comunidades y conflictos",
  contacto: "Carbonatos junto a rocas ígneas más jóvenes",
  campo: "Observaciones de campo y química",
};
/** nombre de cada lámina en el índice del informe */
const TITULO_LAMINA: Partial<Record<Tipo, string>> = {
  carta_nacional: "Carta Nacional 1:100 000 (IGN)", ruta: "Ruta y acceso desde la planta",
  geologia_completa: "Mapa geológico", geologia_desc: "Descripción de las unidades geológicas", topografia: "Mapa topográfico",
  vista3d: "Vista 3D de la concesión", natural: "Imagen en color natural Sentinel-2 (4-3-2)",
  swir: "Imagen geológica Sentinel-2 (12-11-2)", ndvi: "Índice de vegetación (NDVI)", bsi: "Índice de suelo desnudo (BSI)",
  ferruginosas: "Anomalías ferruginosas", arcillas: "Arcillas, micas y sulfatos (B11/B12)",
  emit_g2: "Minerales EMIT (NASA): carbonatos, arcillas y sulfatos", emit_g1: "Minerales EMIT (NASA): óxidos de hierro y ferromagnesianos",
  protegidas: "Áreas protegidas y restringidas", concesiones: "Concesiones mineras", libres: "Zonas libres y aptas para cantera",
  geologia_libre: "Geología elegida en zonas libres", prioridad: "Prioridad libre", prioridad_ndvi: "Prioridad geología + NDVI",
  petitorio: "Cuadrículas de 100 ha y petitorio", lugares: "Lugares citados en los boletines",
  perfil: "Perfil geológico A–A'",
};
const MAX_PAGINAS = 40;          // límite de POST /informe (PeticionInforme.paginas)
interface Props {
  celda: Celda;
  /** concesión elegida que toca la cuadrícula (03/12/2026): si el usuario marca la casilla, su borde va en las láminas */
  concesion?: { codigo: string; nombre: string; estado: string; geometria: unknown } | null;
  res: ResultadoBusqueda;
  s2: ResultadoSentinel | null;
  materia: string;                          // nombre de la materia prima
  /** id de la materia prima activa: los lugares citados por los boletines son los de esa roca (14/12/2026) */
  materiaId?: string;
  /** Prioridad libre ya compuesta (PNG en la grilla de `bbox`) y sus hectáreas por color. */
  prioridadLibre?: { url: string; bbox: number[]; libre: number; negociable: number; noApto: number; extinguido: number; libreRestr?: number; negRestr?: number;
                     sinSatelite: boolean; unidades?: string[] } | null;
  /** Prioridad geología + NDVI: unidades elegidas ∩ NDVI bajo, sin filtros de hierro ni arcilla (lámina «prioridad_ndvi») */
  prioridadNdvi?: { url: string; bbox: number[]; libre: number; negociable: number; noApto: number; extinguido: number; libreRestr?: number; negRestr?: number;
                    sinSatelite: boolean; unidades?: string[] } | null;
  /** las unidades elegidas recortadas a las zonas libres, SIN los filtros satelitales (lámina «geologia_libre») */
  geologiaLibre?: { url: string; bbox: number[]; libre: number; negociable: number; noApto: number; extinguido: number; libreRestr?: number; negRestr?: number;
                    sinSatelite: boolean; unidades?: string[] } | null;
  /** cuadrículas de 100 ha sobre lo libre y petitorios propuestos (láminas «petitorio» y «petitorio_vertices») */
  petitorio100?: ResultadoC100 | null;
  /** PERFIL GEOLÓGICO A–A' trazado por el usuario (28/12/2026), solo si la línea pasa por el área analizada */
  perfil?: { linea: number[][]; ev: number; profundidad: number | null; corredor: number } | null;
  ruta?: { ruta: Ruta; destino: { lat: number; lon: number; nombre: string } } | null;
  /** si no hay ruta trazada, la lámina de ruta la calcula sola (planta → zona con más ha libres o centro de la cuadrícula) */
  rutaAuto?: () => Promise<{ ruta: Ruta; destino: { lat: number; lon: number; nombre: string } }>;
  /** dónde se guarda lo generado (carpeta de la cuadrícula o Descargas) y el texto que lo explica */
  guardar?: (b: Blob, nombre: string) => Promise<void>;
  destino?: string;
  /** modo «Informe PDF»: todas las láminas en orden + portada, antecedentes y análisis, numeradas, en un solo PDF */
  informe?: boolean;
  /** NDVI, ferruginosa y arcillas solo dentro de estas unidades (percentiles de cada una); null = toda la cuadrícula */
  ambitoUnidades?: string[] | null;
  /** unidades elegidas para la Prioridad libre con su resultado (página «Análisis bibliográfico de las unidades elegidas») */
  unidadesPrio?: { nombre: string; libre: number | null; negociable: number | null; pasa: number | null }[];
  /** unidad con más hectáreas libres en la Prioridad libre (para la síntesis del informe) */
  mejorZona?: { unidad: string; ha: number } | null;
  /** opacidad elegida por el usuario en el mapa (0–1) para las capas continuas */
  opacidades?: Partial<Record<string, number>>;
  /** lámina «Vista 3D» (19/12/2026): concesión completa (polígono y cuadrículas), análisis guardados y su geología */
  concesion3d?: ConcesionElegida | null;
  analisis3d?: (codigo: string) => Promise<{ s2?: ResultadoSentinel | null } | undefined>;
  geologia3d?: GeologiaConcesion;
  fabrica: [number, number];
  /** mapa de minerales EMIT (NASA) ya leído en la hoja de resultados (27/12/2026): láminas «emit_g2» / «emit_g1» */
  emit?: MineralesEmit | null;
  /** observaciones de campo del dispositivo (31/12/2026): la página «campo» usa las que caen dentro del área */
  observaciones?: ObsUbicada[];
  nombreMateria?: (id: string) => string;
  onCerrar: () => void;
}

/** Foto de una observación para el informe: JPEG de máx. 1100 px (el original puede pesar varios MB). */
async function fotoInforme(id: string): Promise<string | null> {
  const b = await leerAdjunto(id);
  if (!b) return null;
  try {
    const img = await createImageBitmap(b);
    const k = Math.min(1, 1100 / Math.max(img.width, img.height, 1));
    const c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(img.width * k));
    c.height = Math.max(1, Math.round(img.height * k));
    c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height);
    img.close();
    return c.toDataURL("image/jpeg", 0.72);
  } catch {
    return null;   // formato que el navegador no sabe dibujar (p. ej. HEIC en Windows)
  }
}

const CLAVE_AUTOR = "prospector-rmi:autor";
const CLAVE_EMPRESA = "prospector-rmi:empresa";
const CLAVE_PROYECTO = "prospector-rmi:proyecto";
/** materias primas del vidrio flotado (las de fábrica de la planta); las que cree el usuario van sin «para vidrio flotado» */
const VIDRIO = new Set(["arena_silicea", "dolomita", "caliza", "feldespato_k", "feldespato_na"]);
/** PROYECTO POR MATERIA PRIMA (27/12/2026): con la dolomita, la portada y el cajetín decían «arena silícea» */
const claveProyecto = (id?: string) => (!id || id === "arena_silicea" ? CLAVE_PROYECTO : `${CLAVE_PROYECTO}:${id}`);
const proyectoDefecto = (id: string | undefined, nombre: string) =>
  `Prospección de ${nombre.toLowerCase()}${!id || VIDRIO.has(id) ? " para vidrio flotado" : ""}`;
function proyectoGuardado(id: string | undefined, nombre: string): string {
  try {
    const x = localStorage.getItem(claveProyecto(id));
    if (x) return x;
    // otra materia prima sin proyecto propio: el general solo si no habla de la sílice (el de fábrica sí)
    const g = id && id !== "arena_silicea" ? localStorage.getItem(CLAVE_PROYECTO) : null;
    return g && !/s[ií]lic|cuarz/i.test(g) ? g : proyectoDefecto(id, nombre);
  } catch { return proyectoDefecto(id, nombre); }
}
const EMPRESA_DEFECTO = "KEDA Perú Building Materials Company";
/** cajetín de una lámina suelta fuera de esta ventana (perfil geológico, 28/12/2026): los mismos datos guardados */
export function datosCajetin(materiaId: string | undefined, materia: string): { autor: string; empresa: string; proyecto: string } {
  let autor = "", empresa = EMPRESA_DEFECTO;
  try { autor = localStorage.getItem(CLAVE_AUTOR) ?? ""; empresa = localStorage.getItem(CLAVE_EMPRESA) ?? EMPRESA_DEFECTO; } catch { /* sin almacenamiento */ }
  return { autor, empresa, proyecto: proyectoGuardado(materiaId, materia) };
}
/** «UTM 404640 E · 8555560 N (zona 18S)» (sin separador de miles, como el formulario de INGEMMET) */
const utmTexto = (lat: number, lon: number) => {
  const u = utm(lat, lon);
  return `UTM ${Math.round(u.este)} E · ${Math.round(u.norte)} N (zona ${u.zona}${u.hemisferio})`;
};
const FABRICA_NOMBRE = "Planta KEDA Perú · San Vicente de Cañete";
// ORDEN del informe (pedido del usuario, 24/11/2026)
// ORDEN del informe (pedido del usuario, 24/11/2026); «geologia» (zonas A/B/C) queda fuera del informe
const NOMBRES: Record<Tipo, string> = {
  introduccion: "Introducción y área de estudio (objetivo, ubicación, marco geológico)",
  carta_nacional: "Carta Nacional 1:100 000 del IGN (GEOCATMIN)",
  coordenadas: "Ficha de coordenadas de la concesión y del petitorio (vértices UTM y plano)",
  metodos: "Materiales y métodos (fuentes, índices y criterios)",
  natural: "Imagen real · Sentinel-2 (4-3-2): fecha, hora y nubosidad",
  swir: "Imagen geológica · Sentinel-2 (12-11-2): bandas y motivo",
  ndvi: "NDVI · vegetación", bsi: "BSI · suelo y roca desnuda",
  ferruginosas: "Anomalías ferruginosas (férrico + ferroso) al 100 %", arcillas: "Arcillas, micas y sulfatos (B11/B12) al 100 %",
  emit_g2: "Minerales EMIT (NASA, 60 m): carbonatos, arcillas y sulfatos, con % por unidad",
  emit_g1: "Minerales EMIT (NASA, 60 m): óxidos de hierro y ferromagnesianos, con % por unidad",
  protegidas: "Áreas protegidas y restringidas", concesiones: "Concesiones mineras (catastro de INGEMMET)",
  libres: "Zonas libres para petitorio y aptas para cantera",
  social: "Condición social: comunidades campesinas y nativas, pueblos indígenas y conflictos", geologia_completa: "Mapa geológico de la cuadrícula",
  geologia_desc: "Descripción de las unidades geológicas", topografia: "Mapa topográfico",
  contacto: "Carbonatos junto a rocas ígneas más jóvenes (aureolas de contacto, edades y qué verificar)",
  campo: "Observaciones de campo (tus puntos: roca, unidad, química del laboratorio y fotos)",
  vista3d: "Vista 3D de la concesión (relieve con la geología y las capas del visor)",
  perfil: "Perfil geológico A–A' (corte con buzamiento aparente, fallas e intrusivos)",
  geologia_libre: "Geología elegida en zonas libres (sin filtros satelitales)",
  prioridad: "Prioridad libre de la geología elegida (∩ NDVI · ferruginosa · arcilla)",
  prioridad_ndvi: "Prioridad geología + NDVI (sin filtros de hierro ni arcilla)",
  petitorio: "Cuadrículas de 100 ha y petitorio propuesto (simulación del catastro de INGEMMET)",
  petitorio_vertices: "Petitorio propuesto: cuadrículas y vértices UTM", ruta: "Ruta desde la planta KEDA",
  antecedentes: "Antecedentes bibliográficos (boletines de INGEMMET)",
  unidades: "Análisis bibliográfico de las unidades elegidas",
  lugares: "Lugares citados en los boletines y canteras con química",
  estratigrafia: "Estratigrafía y columna de los boletines",
  figuras: "Figuras y tablas de los documentos (fotos, química, DRX)",
  analisis: "Síntesis, conclusiones y recomendaciones",
  referencias: "Referencias bibliográficas",
  geologia: "Geología de interés (zonas A/B/C)",
};

export default function Laminas({ concesion3d, analisis3d, geologia3d, celda, concesion, res, s2, materia, materiaId, prioridadLibre, prioridadNdvi, geologiaLibre, petitorio100, perfil, ruta, rutaAuto, guardar, destino, fabrica, opacidades, informe, mejorZona, unidadesPrio, ambitoUnidades, emit, observaciones, nombreMateria, onCerrar }: Props) {
  const porUnidad = !!ambitoUnidades?.length;
  const listaUds = (ambitoUnidades ?? []).map((u) => u.replace(/^Grupo [^-]+ - /, "")).join(", ");
  const [autor, setAutor] = useState(() => { try { return localStorage.getItem(CLAVE_AUTOR) ?? ""; } catch { return ""; } });
  const [proyecto, setProyecto] = useState(() => proyectoGuardado(materiaId, materia));
  const [empresa, setEmpresa] = useState(() => { try { return localStorage.getItem(CLAVE_EMPRESA) ?? EMPRESA_DEFECTO; } catch { return EMPRESA_DEFECTO; } });
  const [estado, setEstado] = useState<Partial<Record<Tipo | "pdf" | "portada", "generando" | "listo" | string>>>({});
  const cancelarRef = useRef<AbortController | null>(null);
  const [cancelando, setCancelando] = useState(false);
  const [fase, setFase] = useState("");
  const [avance, setAvance] = useState<{ hechas: number; total: number; mb?: number | null; errores?: string[] } | null>(null);
  const bbox = s2?.bbox;
  // cuántas figuras/tablas de los documentos hay para esta zona (null = aún no se sabe o sin servidor)
  const [nFiguras, setNFiguras] = useState<number | null>(null);
  const codFig = (celda.escala === "CONC" ? celda.base : celda.codigo) ?? celda.codigo;
  const udsFig = (unidadesPrio?.length ? unidadesPrio.map((u) => u.nombre) : [...new Set(res.afloramientos.map((a) => a.unidad))]).join("|");
  useEffect(() => {
    let vivo = true;
    pedirCrudo(`${API_URL}/biblioteca/figuras/${encodeURIComponent(codFig)}?unidades=${encodeURIComponent(udsFig)}&materia=${encodeURIComponent(materiaId ?? "arena_silicea")}`, undefined, 20000)
      .then((r) => (r.ok ? r.json() : null))
      .then((x: { figuras: unknown[] } | null) => { if (vivo && x) setNFiguras(x.figuras.length); })
      .catch(() => { /* sin servidor: se deja elegir */ });
    return () => { vivo = false; };
  }, [codFig, udsFig, materiaId]);
  // FICHAS DE COORDENADAS (25/12/2026, pedido del usuario): una página por la concesión elegida (catastro, SIDEMCAT o
  // ingresada por UTM) y por el petitorio (el del usuario o, si no hay, los propuestos P1–P2)
  const petsCoord = (() => {
    const ps = petitorio100?.propuestas ?? [];
    return ps.some((x) => x.propio) ? ps.filter((x) => x.propio) : ps.slice(0, 2);
  })();
  // «mi petitorio analizado como concesión» es el mismo polígono: basta la ficha del petitorio (trae sus cuadrículas)
  const concCoord = concesion3d && !(concesion3d.manual && /petitorio/i.test(concesion3d.estado) && petsCoord.some((x) => x.propio))
    ? concesion3d : null;
  const objetosCoord: Record<string, unknown>[] = [
    ...(concCoord ? [{ tipo: "concesion", codigo: /^(MANUAL|PET)-/i.test(concCoord.codigo) ? "" : concCoord.codigo,
      nombre: concCoord.nombre, estado: concCoord.estado, titular: concCoord.titular, ha_titulo: concCoord.ha_total,
      fecha: concCoord.fecha_petitorio, sustancia: concCoord.sustancia, manual: !!concCoord.manual, datum: concCoord.datum,
      zona: concCoord.zona, vertices: concCoord.vertices, fuente: concCoord.fuente, geometria: concCoord.geometria }] : []),
    ...petsCoord.map((x) => ({ tipo: "petitorio", nombre: x.propio ? (x.nombre ?? "Mi petitorio") : `Petitorio propuesto ${etiquetaPet(x)}`,
      propio: !!x.propio, zona: petitorio100!.zona, vertices: x.vertices, libre: x.libre, libreR: x.libreR, conc: x.conc,
      cuadriculas: x.cuadriculas.map((c) => ({ e: c.e, n: c.n, libre: c.libre, libreR: c.libreR, conc: c.conc })) })),
  ];
  // observaciones de campo dentro del área analizada (cuadrícula o polígono de la concesión)
  const obsArea = (observaciones ?? []).filter((x) => (celda.escala === "CONC" && celda.poligono && celda.poligono.length >= 3
    ? puntoYPoligono(x.punto.lat, x.punto.lon, { type: "Polygon", coordinates: [celda.poligono] }).dentro
    : x.punto.lat >= celda.sur && x.punto.lat <= celda.norte && x.punto.lon >= celda.oeste && x.punto.lon <= celda.este));
  const disponible: Record<Tipo, string | null> = {
    introduccion: res.soloSatelite ? "necesita la geología" : null, metodos: null, referencias: null,
    coordenadas: objetosCoord.length ? null : "elige una concesión o arma un petitorio (cuadrículas de 100 ha)",
    geologia: res.afloramientos.length ? null : "sin zonas favorables en esta cuadrícula",
    arcillas: s2?.capas?.arcillas && bbox ? null : "necesita el análisis Sentinel-2",
    emit_g2: emit ? null : "abre «EMIT · NASA» en la hoja de resultados y toca «Ver minerales en el mapa»",
    emit_g1: emit ? null : "abre «EMIT · NASA» en la hoja de resultados y toca «Ver minerales en el mapa»",
    libres: res.libres ? null : "necesita las áreas libres (INGEMMET)",
    prioridad: prioridadLibre ? null : "necesita zonas A/B y las áreas libres (INGEMMET)",
    geologia_libre: geologiaLibre ? null : "elige unidades y espera las áreas libres (INGEMMET)",
    prioridad_ndvi: prioridadNdvi ? null : "necesita unidades elegidas, áreas libres y un análisis Sentinel-2 con NDVI («Nueva toma» si es antiguo)",
    petitorio: petitorio100?.propuestas.length ? null : "genera las cuadrículas de 100 ha (tarjeta Prioridad libre)",
    petitorio_vertices: petitorio100?.propuestas.length ? null : "genera las cuadrículas de 100 ha (tarjeta Prioridad libre)",
    natural: s2?.capas?.natural && bbox ? null : "necesita el análisis Sentinel-2",
    swir: s2?.capas?.swir && bbox ? null : "necesita el análisis Sentinel-2",
    ndvi: s2?.capas?.ndvi && bbox ? null : "necesita un análisis Sentinel-2 nuevo («Nueva toma»)",
    bsi: s2?.capas?.bsi && bbox ? null : "necesita un análisis Sentinel-2 nuevo («Nueva toma»)",
    ferruginosas: s2?.capas?.ferruginosas && bbox ? null : "necesita un análisis Sentinel-2 nuevo («Nueva toma»)",
    ruta: ruta || rutaAuto ? null : "primero traza una ruta (botón de ruta)",
    protegidas: null, concesiones: null, social: null,          // los consulta el servidor en GEOCATMIN
    geologia_completa: res.soloSatelite ? "necesita la geología" : null,
    geologia_desc: res.soloSatelite ? "necesita la geología" : null,
    // contacto con rocas ígneas más jóvenes (31/12/2026): solo dolomita y caliza (datos precalculados en el servidor)
    contacto: materiaId !== "dolomita" && materiaId !== "caliza" ? "solo con dolomita o caliza"
      : res.soloSatelite ? "necesita la geología" : null,
    campo: obsArea.length ? null : "no hay observaciones de campo en el área («Mis puntos de campo» → Registrar observación)",
    topografia: null, carta_nacional: null,
    perfil: perfil ? null : "traza el perfil A–A' (botón «Perfil geológico» de la concesión o en «Más»)",
    vista3d: concesion3d && analisis3d ? null : "elige una concesión (el 3D es de la concesión)",     // la Carta Nacional la baja el servidor de GEOCATMIN
    antecedentes: res.soloSatelite ? "necesita la geología" : null,
    unidades: res.soloSatelite ? "necesita la geología" : !unidadesPrio?.length ? "elige unidades para la Prioridad libre" : null,
    lugares: null, estratigrafia: res.soloSatelite ? "necesita la geología" : null,   // los arma el servidor (boletines)
    figuras: nFiguras === 0 ? "ningún documento de la biblioteca trae figuras de esta zona" : null,
    analisis: s2?.disponible && !res.soloSatelite ? null : "necesita geología + Sentinel-2",
  };
  useEffect(() => {          // ¿hay figuras o tablas de los documentos para esta cuadrícula? (24/12/2026)
    if (nFiguras !== 0) return;
    setElegidas((e) => { if (!e.has("figuras")) return e; const n = new Set(e); n.delete("figuras"); return n; });
  }, [nFiguras]);
  const [conBorde, setConBorde] = useState(() => { try { return localStorage.getItem("prospector-rmi:lamina-concesion") !== "no"; } catch { return true; } });
  const usarConc = !!concesion && conBorde;
  const petsLamina = (petitorio100?.propuestas ?? []).some((x) => x.propio)
    ? (petitorio100?.propuestas ?? []).filter((x) => x.propio) : (petitorio100?.propuestas ?? []);
  const [conPet, setConPet] = useState(() => { try { return localStorage.getItem("prospector-rmi:lamina-petitorio") !== "no"; } catch { return true; } });
  const usarPet = conPet && petsLamina.length > 0;
  const [formato, setFormato] = useState<"pdf" | "png">(() => { try { return localStorage.getItem("prospector-rmi:formato-lamina") === "png" ? "png" : "pdf"; } catch { return "pdf"; } });
  // INFORME EN PDF O WORD (27/12/2026, pedido del usuario: «que se pueda copiar el texto y darme la opción si quiero PDF o Word»)
  const [formatoInf, setFormatoInf] = useState<"pdf" | "docx">(() => { try { return localStorage.getItem("prospector-rmi:formato-informe") === "docx" ? "docx" : "pdf"; } catch { return "pdf"; } });
  const extInf = formatoInf === "docx" ? "docx" : "pdf";
  const nombreInf = formatoInf === "docx" ? "Word" : "PDF";
  const [elegidas, setElegidas] = useState<Set<Tipo>>(() => new Set((Object.keys(NOMBRES) as Tipo[])
    .filter((t) => !disponible[t] && (informe ? t !== "geologia" : !SOLO_INFORME.has(t))
      // en el informe la ficha de coordenadas ya trae los vértices del petitorio
      && !(informe && t === "petitorio_vertices" && !disponible.coordenadas))));
  // PUNTO DE DESTINO DE LA RUTA EN TODAS LAS LÁMINAS (27/12/2026, pedido del usuario: «si pongo el punto de ruta, este
  // punto debe estar en todas las láminas»): el destino de la ruta trazada o, sin ruta trazada, el que calcula la
  // lámina de ruta (o la síntesis) del mismo juego: así el punto verde de las láminas es la «B» de la lámina de ruta
  const [conPunto, setConPunto] = useState(() => { try { return localStorage.getItem("prospector-rmi:lamina-punto-ruta") !== "no"; } catch { return true; } });
  const usaRuta = (["ruta", "analisis"] as Tipo[]).some((t) => elegidas.has(t) && !disponible[t]);

  const zonas = (relleno: number) => res.afloramientos.map((a: Afloramiento) => ({ clase: a.clase, unidad: a.unidad, geometria: a.geometria, relleno }));
  const leyendaZonas = [
    { color: "#dc2626", texto: "Zona A · depósito (lo mejor)" },
    { color: "#f59e0b", texto: "Zona B · roca / formación de interés" },
    { color: "#facc15", texto: "Zona C · verificar en campo" },
  ].filter((_, i) => res.afloramientos.some((a) => a.clase === "ABC"[i]));
  // SOLO las unidades elegidas para la Prioridad (pedido del usuario: «solo debe estar la geología que selecciono»)
  const selUds = new Set(unidadesPrio?.map((u) => u.nombre) ?? []);
  const zonasElegidas = (relleno: number) => res.afloramientos.filter((a) => !selUds.size || selUds.has(a.unidad))
    .map((a: Afloramiento) => ({ clase: a.clase, unidad: a.unidad, geometria: a.geometria, relleno }));
  const leyendaElegidas = [...new Map(res.afloramientos.filter((a) => selUds.has(a.unidad)).map((a) => [a.unidad, a])).values()]
    .map((a) => ({ color: a.clase === "A" ? "#dc2626" : a.clase === "B" ? "#f59e0b" : "#facc15", forma: "borde",
      texto: `Unidad analizada: ${a.unidad.replace(/^Grupo [^-]+ - /, "")}` }));
  // ANÁLISIS POR CONCESIÓN (19/12/2026): el área es el polígono de la concesión, no la cuadrícula
  const esConc = celda.escala === "CONC" && !!celda.poligono;
  const areaTxt = esConc ? `concesión ${celda.nombre}` : `cuadrícula ${celda.codigo}`;
  const celdaReq = { codigo: celda.codigo, sur: celda.sur, oeste: celda.oeste, norte: celda.norte, este: celda.este,
    ...(esConc ? { poligono: celda.poligono, nombre: celda.nombre, base: celda.base } : {}) };
  const ha = (cl: string) => Math.round(res.afloramientos.filter((a) => a.clase === cl).reduce((s, a) => s + a.area_ha, 0));
  const kmFab = Math.round(Math.hypot((celda.norte + celda.sur) / 2 - fabrica[0], ((celda.oeste + celda.este) / 2 - fabrica[1]) * Math.cos(fabrica[0] * Math.PI / 180)) * 111.2);
  const datosBase: [string, string][] = [
    ...(esConc ? [["Área analizada", `Concesión ${celda.nombre} (${celda.codigo.replace(/^C-/, "")})`], ["Hoja 1:100 000", celda.hoja100]] as [string, string][]
      : [["Cuadrícula 1:25 000", celda.codigo], ["Hoja 1:50 000 · 1:100 000", `${celda.codigo.split("-")[0]} · ${celda.hoja100}`]] as [string, string][]),
    ["Límite norte · sur", `${gms(celda.norte, true)} · ${gms(celda.sur, true)}`],
    ["Límite oeste · este", `${gms(celda.oeste, false)} · ${gms(celda.este, false)}`],
    ["Materia prima", materia],
    ["Carta geológica usada", new Set(res.afloramientos.map((z) => z.escala)).size > 1 ? "1:50 000 y 1:100 000 (donde la 50K no cubre)"
      : res.escala_usada ? `1:${res.escala_usada === "50K" ? "50 000" : "100 000"}` : "—"],
    ["Zonas A · B · C (ha)", `${ha("A")} · ${ha("B")} · ${ha("C")}`],
    ["Distancia a la fábrica", `≈ ${kmFab} km en línea recta`],
  ];
  const toma = s2?.imagen?.fecha_peru ? `${s2.imagen.fecha_peru} (hora de Perú)` : s2?.periodo ?? "—";
  const capa = (png: string, opacidad = 0.9) => ({ png, crs: "4326", bbox, opacidad });
  const ct = s2 ? cortesDe(s2) : null;
  const P = (x?: number) => `P${Math.round((x ?? 0) * 100)}`;
  const c4 = ct ?? cortesGuardados();
  // FILTROS QUE SE USARON DE VERDAD (27/12/2026): un corte en P100 no filtra nada (la dolomita y la caliza van sin
  // arcilla: el carbonato también sube B11/B12); los textos de las láminas y del informe nombran solo los activos
  const activo = (x?: number) => (x ?? 0) < 0.995;
  const filtrosS2 = [
    { k: "ndvi", v: c4.p_ndvi, txt: "NDVI", bajo: "NDVI bajo" },
    { k: "ferruginosa", v: c4.p_ferruginosa, txt: "ferruginosa", bajo: "ferruginosa baja" },
    { k: "arcilla", v: c4.arcilla, txt: "arcilla", bajo: "arcilla baja" },
  ].filter((f) => activo(f.v));
  const filtros = filtrosS2.map((f) => `${f.txt} < ${P(f.v)}`).join(" · ");
  const carbonato = materiaId === "dolomita" || materiaId === "caliza";
  const feldespato = materiaId === "feldespato_k" || materiaId === "feldespato_na";
  const sinArcilla = !activo(c4.arcilla);
  const notaArcilla = carbonato
    ? `No se usa como filtro en la ${materia.toLowerCase()}: el carbonato también absorbe cerca de 2,3 µm (borde de B12) y sube el cociente con la propia roca`
    : "No se usó como filtro en este análisis (corte en P100)";
  const pasaTxt = filtrosS2.length === 0 ? "LIBRE" : filtrosS2.length === 1 ? `que pasa el filtro de ${filtrosS2[0].txt} y está LIBRE`
    : `que pasa los ${filtrosS2.length} filtros y está LIBRE`;
  /** nombre de cada lámina en la lista, según la materia prima y los filtros usados */
  const nombreTipo = (t: Tipo): string =>
    t === "prioridad" ? `Prioridad libre de la geología elegida${filtrosS2.length ? ` (∩ ${filtrosS2.map((f) => f.txt).join(" · ")})` : ""}`
      : t === "prioridad_ndvi" ? `Prioridad geología + NDVI (sin filtro de ${sinArcilla ? "hierro" : "hierro ni arcilla"})`
      : t === "arcillas" && carbonato ? "Cociente B11/B12 (arcillas, micas y carbonatos) al 100 %: referencia, no filtra la Prioridad"
      : t === "lugares" && materiaId && materiaId !== "arena_silicea" ? "Lugares citados en los boletines y muestras con química"
      : NOMBRES[t];
  const tituloLamina = (t: Tipo): string | undefined =>
    t === "arcillas" && carbonato ? "Cociente B11/B12: arcillas y carbonatos" : TITULO_LAMINA[t];
  /** qué se ve en la imagen SWIR 12-11-2 según la roca que se busca */
  const filasSwir = (): [string, string][] => carbonato ? [
    ["Caliza, dolomía, mármol", "Muy reflectantes; el carbonato absorbe cerca de 2,3 µm (borde de B12): B12 queda algo por debajo de B11"],
    ["Arcillas, micas, yeso", "También absorben en B12 (2,2 µm): Sentinel-2 no los separa bien del carbonato; para eso, EMIT (calcita y dolomita por píxel)"],
  ] : feldespato ? [
    ["Granito, sienita, pegmatita, aplita", "Rocas claras: reflejan alto en B11 y B12 (el feldespato fresco no tiene absorción fuerte en el SWIR)"],
    ["Feldespato alterado (caolín, sericita)", "Absorbe a 2,2 µm (B12): la alteración le quita álcalis y se ve como arcilla"],
    ["Rocas con máficos (diorita, gabro, andesita)", "Más oscuras: los ferromagnesianos bajan la reflectancia"],
  ] : !materiaId || materiaId === "arena_silicea" ? [
    ["Arenisca, cuarcita, arena", "Reflejan alto y parejo en B11 y B12: tonos claros"],
    ["Arcillas, micas, carbonatos", "Absorben a 2,2 µm (B12): cambian de tono frente a la roca cuarzosa"],
  ] : [
    ["Rocas claras sin alteración", "Reflejan alto y parejo en B11 y B12: tonos claros"],
    ["Arcillas, micas, carbonatos", "Absorben a 2,2–2,3 µm (B12): cambian de tono"],
  ];

  async function peticion(t: Tipo): Promise<Record<string, unknown>> {
    const q0: Record<string, unknown> = { ...(await peticionBase(t)), material: materiaId ?? "" };
    // el PETITORIO (el del usuario o, si no hay, los propuestos) va en TODAS las láminas, solo el contorno (11/12/2026)
    const q1 = usarPet && t !== "petitorio" && q0.tipo !== "texto"
      ? { ...q0, petitorios: petsLamina.map((x) => ({ ...x, zona: petitorio100!.zona })) } : q0;
    // y el PUNTO DE DESTINO DE LA RUTA (27/12/2026); en la lámina de ruta ya es la «B»
    const pr = t !== "ruta" && q0.tipo !== "texto" ? await puntoRuta() : null;
    const q = pr ? { ...q1, punto_ruta: pr } : q1;
    return usarConc
      ? { ...q, concesiones: [{ codigo: concesion!.codigo, nombre: concesion!.nombre, estado: concesion!.estado, geometria: concesion!.geometria }] }
      : q;
  }

  /** peticiones de un tipo: la ficha de coordenadas da una página por objeto (concesión, petitorio); las demás, una */
  async function paginasDe(t: Tipo): Promise<Record<string, unknown>[]> {
    if (t !== "coordenadas") return [await peticion(t)];
    const q = await peticion(t);
    return objetosCoord.map((o) => ({ ...q, objeto: o }));
  }

  /** datos comunes de las páginas de texto del informe (resumen, introducción, métodos, referencias): las cifras del
   *  análisis + la geología de la carta por unidad + criterios usados */
  async function datosInforme(): Promise<Record<string, unknown>> {
    const a = await peticionBase("analisis");
    const porU = new Map<string, { unidad: string; clase: string; ha: number; escala: string }>();
    for (const z of res.afloramientos) {
      const x = porU.get(z.unidad);
      if (x) { x.ha += z.area_ha; if (z.clase < x.clase) x.clase = z.clase; }
      else porU.set(z.unidad, { unidad: z.unidad, clase: z.clase, ha: z.area_ha, escala: z.escala });
    }
    const escalas = new Set(res.afloramientos.map((z) => z.escala));
    return { ...a, materia, material: materiaId ?? "", hoja100: celda.hoja100,
      geologia_resumen: [...porU.values()].sort((p, q) => q.ha - p.ha),
      unidades: (unidadesPrio ?? []).map((u) => ({ nombre: u.nombre })),
      extra: { filtros, km_fabrica: kmFab, fuente_s2: (s2?.fuente ?? "").replace(/ \(.*\)$/, ""), sin_satelite: !s2?.disponible,
        carta: escalas.size > 1 ? "1:50 000 y 1:100 000" : res.escala_usada === "100K" ? "1:100 000" : "1:50 000",
        unidades_elegidas: (unidadesPrio ?? []).map((u) => u.nombre),
        // el perfil geológico en métodos y referencias, solo si su lámina va en el informe (28/12/2026)
        perfil: perfil && elegidas.has("perfil") ? { linea: perfil.linea, corredor: perfil.corredor, ev: perfil.ev } : null,
        // contacto con rocas ígneas más jóvenes en métodos y referencias, solo si su página va en el informe
        contacto: elegidas.has("contacto") && (materiaId === "dolomita" || materiaId === "caliza"),
        // observaciones de campo del geólogo (31/12/2026) en métodos, solo si su página va en el informe
        campo: elegidas.has("campo") && obsArea.length > 0,
        // EMIT (NASA) en métodos y referencias, solo si sus láminas van en el informe
        emit: emit && (elegidas.has("emit_g2") || elegidas.has("emit_g1"))
          ? { fecha: emit.fecha_utc.slice(0, 10).split("-").reverse().join("/"), nubes: emit.nubes_escena, area: emit.area } : null } };
  }

  // la MISMA ruta para la lámina «ruta» y el costo de la página «analisis» (sin ruta trazada se calcula una sola vez)
  const rutaMemo = useRef<Promise<{ ruta: Ruta; destino: { lat: number; lon: number; nombre: string } }> | null>(null);
  const rutaInforme = () => (ruta ? Promise.resolve(ruta) : rutaAuto ? (rutaMemo.current ??= rutaAuto()) : Promise.resolve(null));
  /** el punto de destino de la ruta para TODAS las láminas (null: sin ruta o el usuario lo desmarcó) */
  async function puntoRuta(): Promise<{ lat: number; lon: number; nombre: string } | null> {
    if (!conPunto) return null;
    if (ruta) return ruta.destino;
    if (rutaAuto && usaRuta) return (await rutaInforme().catch(() => null))?.destino ?? null;
    return null;
  }

  async function peticionBase(t: Tipo): Promise<Record<string, unknown>> {
    const base = { tipo: t, autor, empresa, proyecto, celda: celdaReq, subtitulo: esConc ? `Concesión ${celda.nombre}` : `Cuadrícula ${celda.codigo}` };
    switch (t) {
      case "introduccion":
      case "metodos":
      case "referencias":
        // páginas de texto del informe de investigación (backend/informe.py)
        return { ...(await datosInforme()), tipo: t };
      case "coordenadas":
        // ficha de coordenadas: identificación, plano y cuadro de vértices UTM WGS 84 (informe.coordenadas)
        return { ...base, objeto: objetosCoord[0] ?? {} };
      case "geologia":
        return { ...base, titulo: `Mapa de geología de interés · ${materia}`, zonas: zonas(95), leyenda: leyendaZonas,
          datos: datosBase, fuente: "INGEMMET · geología integrada (GEOCATMIN)" };
      case "arcillas": {
        // AL 100 % (pedido del usuario): se dibuja con el corte en 0, todo el suelo visible
        // 10 clases fijas: en los análisis nuevos ya viene así; en los anteriores se redibuja en el navegador
        const img = (!porUnidad && recalculable(s2!) && !conNdviBsi(s2!) ? (await recalcular(s2!, c4)).capas.arcillas : undefined) ?? s2!.capas!.arcillas;
        const op = opacidades?.s2_arcillas ?? 0.8;
        const queMide = carbonato ? "Arcillas, micas y carbonatos" : "Arcillas, micas y sulfatos";
        return { ...base, titulo: porUnidad ? `${queMide} en las unidades elegidas (Sentinel-2 B11/B12)`
            : `${queMide} al 100 % (Sentinel-2 B11/B12)`, capas: [capa(s2!.capas!.natural, 1), capa(img, op)],
          leyenda: carbonato ? leyendaClases(0, "menor absorción", "máxima absorción a 2,2–2,3 µm") : leyendaClases(0, "menos arcilla", "máxima absorción a 2,2 µm"),
          datos: [...datosBase.slice(0, 2), ["Toma Sentinel-2", toma], ["Cociente", carbonato
            ? "B11 / B12 (absorción a 2,2–2,3 µm: arcillas, micas, sulfatos y también el carbonato de la propia roca)"
            : "B11 / B12 (absorción a 2,2 µm: arcillas, micas, sericita, sulfatos)"],
            ["Escala", porUnidad ? "10 clases (deciles) dentro de cada unidad elegida, de su suelo visible" : "10 clases de igual número de píxeles (deciles), 100 % del suelo visible"],
            ...(porUnidad ? [["Unidades", listaUds] as [string, string]] : []),
            ["Filtro de la Prioridad libre", sinArcilla ? notaArcilla : `Pasan las clases bajo ${P(c4.arcilla)}`],
            ["Presentación", `Sobre la imagen real 4-3-2, opacidad ${Math.round(op * 100)} %`], ["Excluido", "Vegetación, nubes y agua (no se mide)"]],
          fuente: "Sentinel-2 L2A (ESA Copernicus) · INGEMMET" };
      }
      case "emit_g2":
      case "emit_g1": {
        // MINERALES EMIT (NASA, 27/12/2026): la capa del grupo sobre la imagen real; leyenda con % y ha; % por unidad
        const m = emit!;
        const g = t === "emit_g2" ? "g2" : "g1";
        const foco = enfoqueEmit(materiaId ?? "arena_silicea");
        const nf = (v: number, d = 1) => v.toLocaleString("es-PE", { maximumFractionDigits: d });
        // minerales elegidos en la hoja EMIT (27/12/2026): la lámina muestra lo mismo que el mapa
        const selG = leerSel(materiaId ?? "arena_silicea")[g];
        const todasG = (m.clases[g] as ClaseEmit[] | undefined) ?? [];
        const elegidos = selG ? todasG.filter((c) => selG.includes(c.clave) && c.clave !== "vegetacion") : null;
        const png = elegidos ? await filtrarPng(m.capas[g], elegidos.map((c) => c.color)) : m.capas[g];
        const cls = (elegidos ?? todasG.filter((c) => c.pct >= 0.1 && c.clave !== "vegetacion")).slice(0, 10);
        const nomEleg = (elegidos ?? []).map((c) => nombreCorto(c.nombre));
        const sin = (m.clases[`${g}_sin_deteccion_pct`] as number | undefined) ?? 0;
        const veg = ((m.clases.g2 as ClaseEmit[] | undefined) ?? []).find((c) => c.clave === "vegetacion");
        const marca = (c: ClaseEmit) => (foco.buscar.includes(c.clave) ? " · de interés" : foco.ensucia.includes(c.clave) ? " · ensucia" : "");
        const filasU = m.unidades.slice(0, 4).map((u) => {
          const ms = u[g].filter((c) => c.clave !== "vegetacion" && (selG ? selG.includes(c.clave) : c.clave !== "otros")).slice(0, 3);
          return [`${u.unidad.replace(/^Grupo [^-]+ - /, "")} (${u.clase}, ${nf(u.ha, 0)} ha)`,
            ms.length ? ms.map((c) => `${nombreCorto(c.nombre)} ${nf(c.pct)} %`).join(" · ") : selG ? "sin los minerales elegidos" : "sin detección", "lista"];
        });
        const op = Number(localStorage.getItem("prospector-rmi:emit-opacidad")) || 0.85;
        return { ...base,
          titulo: elegidos && nomEleg.length && nomEleg.length <= 3
            ? `Minerales EMIT (NASA): ${nomEleg.join(", ").toLowerCase()}`
            : (g === "g2" ? "Minerales EMIT (NASA): carbonatos, arcillas y sulfatos" : "Minerales EMIT (NASA): óxidos de hierro y ferromagnesianos")
              + (elegidos ? " (selección)" : ""),
          capas: [...(s2?.capas?.natural && bbox ? [capa(s2.capas.natural, 1)] : []),
            { png, crs: "4326", bbox: [m.bbox[1], m.bbox[0], m.bbox[3], m.bbox[2]], opacidad: op }],
          leyenda: cls.length ? cls.map((c) => ({ color: c.color, texto: `${nombreCorto(c.nombre)} · ${nf(c.pct, 2)} % · ${nf(c.ha, 0)} ha${marca(c)}` }))
            : [{ color: "#94a3b8", texto: elegidos ? "Los minerales elegidos no aparecen en esta área" : "Sin minerales detectados en este grupo" }],
          datos: [...datosBase.slice(0, 2),
            ["Toma EMIT", `${m.fecha_utc.slice(0, 10).split("-").reverse().join("/")} ${m.fecha_utc.slice(11, 16)} UTC · nubes de la escena ${m.nubes_escena ?? "—"} %`],
            ["Sensor · píxel", "EMIT L2B MIN v002 (Estación Espacial Internacional) · 60 m"],
            ["Grupo espectral", g === "g2" ? "≈ 2 µm: carbonatos, arcillas, micas y sulfatos" : "≈ 1 µm: óxidos de hierro (Fe³⁺) y Fe²⁺ (piroxeno, anfíbol, clorita)"],
            m.area === "poligono" ? ["Área (solo la concesión)", `${nf(m.ha_area, 0)} ha · ${nf(m.cubre_pct, 0)} % con dato`]
              : ["Área con dato", `${nf(m.cubre_pct, 0)} % de la cuadrícula`],
            ...(elegidos ? [["Minerales mostrados", nomEleg.length
              ? `${nomEleg.join(" + ")}: ${nf(elegidos.reduce((a, c) => a + c.ha, 0), 0)} ha · ${nf(elegidos.reduce((a, c) => a + c.pct, 0), 2)} % del área con dato (los demás del grupo no se pintan)`
              : "ninguno de los elegidos aparece en esta área", "lista"] as [string, string, string]] : []),
            ["Sin detección", `${nf(sin)} % del área con dato`],
            ...(g === "g2" && veg ? [["Pasto seco (no se pinta)", `${nf(veg.pct)} %`]] : []),
            ["Lo que se mira", foco.texto],
            ...filasU],
          fuente: "NASA EMIT L2B MIN v002 (LP DAAC, Tetracorder)" + (s2?.capas?.natural ? " · Sentinel-2 L2A (ESA)" : "") + " · INGEMMET" };
      }
      case "natural": {
        const im = s2?.imagen;
        const [fecha, hora] = (im?.fecha_peru ?? "").split(" ");
        return { ...base, titulo: "Imagen real · Sentinel-2 (bandas 4-3-2)",
          capas: [capa(s2!.capas!.natural, 1)],
          datos: [...datosBase.slice(0, 2),
            ["Fecha de la toma", fecha || (s2?.periodo ?? "—")], ["Hora de la toma", hora ? `${hora} (hora de Perú, UTC−5)` : "—"],
            ["Hora UTC", im?.fecha_utc ? im.fecha_utc.slice(11, 16) : "—"],
            [esConc ? "Nubosidad en la concesión" : "Nubosidad en la cuadrícula", im?.nubes_cuadricula != null ? `${im.nubes_cuadricula} %` : "—"],
            ["Nubosidad de la escena (~110 km)", im?.nubes_escena != null ? `${im.nubes_escena} %` : "—"],
            ["Vegetación en la toma", im?.vegetacion_cuadricula != null ? `${im.vegetacion_cuadricula} %` : "—"],
            ["Combinación", "R = B4 (rojo) · G = B3 (verde) · B = B2 (azul): color natural"],
            ["Satélite · resolución", "Sentinel-2 L2A · 10 m"], ["Fuente de la imagen", (s2?.fuente ?? "Copernicus").replace(/ \(.*\)$/, "")]],
          fuente: "Sentinel-2 L2A (ESA Copernicus) · INGEMMET" };
      }
      case "swir":
        return { ...base, titulo: "Imagen geológica · Sentinel-2 (bandas 12-11-2)",
          capas: [capa(s2!.capas!.swir, 1)],
          datos: [...datosBase.slice(0, 2), ["Toma Sentinel-2", toma],
            ["Rojo = B12", "SWIR 2 · 2,19 µm (20 m)"], ["Verde = B11", "SWIR 1 · 1,61 µm (20 m)"], ["Azul = B2", "Azul · 0,49 µm (10 m)"],
            ["Motivo", "El infrarrojo de onda corta separa las rocas por su mineralogía mejor que el color visible"],
            ...filasSwir(),
            ["Vegetación · agua", "Vegetación en verde (B11 > B12); agua y humedad oscuras"],
            ["Ventaja", "El SWIR atraviesa mejor la bruma que el visible"]],
          fuente: "Sentinel-2 L2A (ESA Copernicus) · INGEMMET" };
      case "ndvi":
      case "bsi":
      case "ferruginosas": {
        const op = opacidades?.[`s2_${t}`] ?? 0.6;
        // anomalía ferruginosa AL 100 % (pedido del usuario): se dibuja con el corte en 0
        const img = t === "ferruginosas" && !porUnidad && recalculable(s2!) && s2!.datos?.formato === 2
          ? (await recalcular(s2!, c4)).capas.ferruginosas ?? s2!.capas!.ferruginosas
          : s2!.capas![t];
        const T = {
          ndvi: { titulo: "NDVI · vegetación (Sentinel-2)", indice: "NDVI = (B8 − B4) / (B8 + B4)",
            ley: [["#784824", "Sin vegetación: roca o suelo (percentil 0)"], ["#d6c7a1", "Vegetación escasa"], ["#86be5a", "Vegetación media"], ["#14532d", "Vegetación densa (percentil 100)"]] },
          bsi: { titulo: "BSI · suelo y roca desnuda (Sentinel-2)", indice: "BSI = ((B11 + B4) − (B8 + B2)) / ((B11 + B4) + (B8 + B2))",
            ley: [["#0f3c46", "Cubierto o húmedo (percentil 0)"], ["#96967d", "Cobertura parcial"], ["#e2d6b4", "Suelo o roca poco cubierta"], ["#fffcf0", "Suelo o roca desnuda (percentil 100)"]] },
          ferruginosas: { titulo: "Anomalías ferruginosas al 100 % (férrico + ferroso)",
            indice: "Férrico (B4/B2 + B4/B3: hematita, goethita, limonita) + ferroso (B11/B8A: máficos, clorita, biotita)",
            ley: leyendaClases(0, "menos hierro", "lo más ferruginoso").map((x) => [x.color, x.texto]) },
        }[t];
        const enUds = porUnidad;   // también el BSI: recortado a las unidades (percentiles por unidad desde el formato 4)
        const bsiSoloRecorte = t === "bsi" && (s2?.datos?.formato ?? 0) < 4;
        return { ...base, titulo: enUds ? T.titulo.replace(" al 100 %", "").replace(/ \(Sentinel-2\)$/, "") + " · unidades elegidas" : T.titulo,
          capas: [capa(s2!.capas!.natural, 1), capa(img, op)],
          leyenda: T.ley.map(([color, texto]) => ({ color, texto })),
          datos: [...datosBase.slice(0, 2), ["Toma Sentinel-2", toma], ["Índice", T.indice],
            ["Escala", enUds ? (t === "ferruginosas" ? "10 clases (deciles) dentro de cada unidad elegida"
              : bsiSoloRecorte ? `Continua: percentil en la ${esConc ? "concesión" : "cuadrícula"}, mostrada solo dentro de las unidades elegidas`
              : "Continua: percentil de cada píxel dentro de su unidad")
              : t === "ferruginosas" ? "10 clases de igual número de píxeles (deciles), 100 % de los datos"
              : `Continua, 100 % de los datos: percentil de cada píxel en la ${esConc ? "concesión" : "cuadrícula"} (sin corte)`],
            ...(enUds ? [["Unidades", listaUds] as [string, string]] : []),
            ["Filtro de la Prioridad libre", t === "ferruginosas" ? `Pasan las clases bajo ${P(c4.p_ferruginosa)}`
              : t === "ndvi" ? `Pasa lo que está bajo ${P(c4.p_ndvi)} (sin vegetación y escasa)` : "No entra en la Prioridad libre (solo referencia)"],
            ["Presentación", `Sobre la imagen real 4-3-2, opacidad ${Math.round(op * 100)} %`],
            ["Excluido", "Solo nubes y sombras de nube"]],
          fuente: "Sentinel-2 L2A (ESA Copernicus) · INGEMMET" };
      }
      case "carta_nacional":
        // CARTA NACIONAL del IGN (13/12/2026): base oficial del catastro minero; la concesión elegida y el petitorio
        // se dibujan encima como en las demás láminas
        return { ...base, titulo: esConc ? "Carta Nacional de la concesión" : "Carta Nacional de la cuadrícula", subtitulo: "IGN 1:100 000 · escaneada y georreferenciada por INGEMMET",
          fuente: "IGN · INGEMMET-GEOCATMIN (SERV_CARTA_IGN)", leyenda: [],
          datos: [...datosBase.slice(0, 2), ["Base", "Carta Nacional 1:100 000 del IGN (actualizada al 2011), referencia oficial del catastro minero"]] };
      case "vista3d": {
        // las vistas las dibuja el navegador con el mismo motor del visor 3D (three.js, sin pantalla)
        const { vistas3D } = await import("./render3d");
        const r = await vistas3D(concesion3d!, analisis3d!, geologia3d, undefined, await puntoRuta());
        return { ...base, titulo: `Vista 3D · concesión ${concesion3d!.nombre}`, subtitulo: "", vistas: r.vistas, leyenda: r.leyenda, datos: r.datos,
          fuente: "Copernicus DEM 30 m · INGEMMET (GEOCATMIN) · Esri · Sentinel-2" };
      }
      case "perfil":
        // PERFIL GEOLÓGICO A–A' (28/12/2026): el servidor arma el corte y la lámina completa (backend/perfil.py)
        return { ...base, titulo: esConc ? celda.nombre ?? "" : `Cuadrícula ${celda.codigo}`, perfil: { ...perfil!, letra: "A" } };
      case "topografia":
        return { ...base, titulo: esConc ? "Mapa topográfico de la concesión" : "Mapa topográfico de la cuadrícula", fuente: "Copernicus DEM GLO-30 (ESA) · INGEMMET",
          datos: datosBase.slice(0, 2) };
      case "antecedentes":
        // unidades analizadas (las elegidas o, si no hay, todas): el servidor no cita boletines ni química de otras
        // unidades, y con otra materia prima no pone supermaduras ni lectura para vidrio (27/12/2026)
        return { ...base, materia, unidades: (unidadesPrio?.length ? unidadesPrio.map((u) => u.nombre)
          : [...new Set(res.afloramientos.map((a) => a.unidad))]).map((nombre) => ({ nombre })) };
      case "unidades":
        // análisis bibliográfico de las unidades elegidas para la Prioridad libre (informe.unidades en el servidor)
        return { ...base, escala: res.escala_usada === "100K" ? "1:100 000" : "1:50 000", extra: { filtros },
          unidades: (unidadesPrio ?? []).map((u) => {
            const zs = res.afloramientos.filter((a) => a.unidad === u.nombre);
            const porTexto = new Map<string, { texto: string; litologia: string; roca: string; ha: number }>();
            for (const a of zs) {
              const k = a.descripcion || a.litologia;
              const x = porTexto.get(k);
              if (x) x.ha += a.area_ha; else porTexto.set(k, { texto: a.descripcion, litologia: a.litologia, roca: a.roca_dominante, ha: a.area_ha });
            }
            return { nombre: u.nombre, clase: zs.reduce((m, a) => (a.clase < m ? a.clase : m), "C"), ha: zs.reduce((s, a) => s + a.area_ha, 0),
              descripciones: [...porTexto.values()], libre: u.libre, negociable: u.negociable, pasa: u.pasa };
          }) };
      case "lugares":
        // canteras con química y lugares que los boletines citan en la cuadrícula (los numera el servidor)
        return { ...base, titulo: "Lugares citados en los boletines", zonas: zonasElegidas(0), leyenda: leyendaElegidas,
          fuente: "INGEMMET · boletines (biblioteca: texto y OCR) · INEI · OpenStreetMap" };
      case "estratigrafia":
      case "figuras":
        // estratigrafía: espesor, contactos y edad + lugares + columna; figuras: fotos y tablas de los documentos.
        // Las fotos de los estudios locales ya van en «Antecedentes» (con el número de su punto): si esa página va en
        // el mismo informe, «Figuras» no las repite (02/01/2027)
        return { ...base, unidades: (unidadesPrio?.length ? unidadesPrio.map((u) => u.nombre)
          : [...new Set(res.afloramientos.map((a) => a.unidad))]).map((nombre) => ({ nombre })),
          ...(t === "figuras" ? { extra: { sin_fotos_locales: !!informe && elegidas.has("antecedentes") && !disponible.antecedentes } } : {}) };
      case "analisis": {
        const st = new Map((s2?.afloramientos ?? []).map((x) => [x.id, x]));
        const rr = await rutaInforme().catch(() => null);
        const r_ = rr?.ruta;
        // COSTO PUESTO EN PLANTA (27/12/2026): en soles, km de la ruta + montos del usuario (solo si los ingresó)
        const pcos = leerCostos(materiaId);
        const cos = r_ && hayCostos(pcos) ? costoPlanta({ pista: r_.resumen.pista, trocha: r_.resumen.trocha, a_pie: r_.resumen.a_pie }, pcos) : null;
        return { ...base, extra: { filtros },
          zonas_s2: res.afloramientos.filter((a) => st.get(a.id)?.ndvi_pct != null).map((a) => {
            const x = st.get(a.id)!;
            return { unidad: a.unidad, clase: a.clase, ha: a.area_ha, ndvi: x.ndvi_pct, bsi: x.bsi_pct, ferr: x.ferruginosa_pct, arcilla: x.anomalia_arcilla_pct ?? 0 };
          }),
          imagen: { fecha: s2?.imagen?.fecha_peru ?? s2?.periodo ?? "", nubes: s2?.imagen?.nubes_cuadricula ?? null, vegetacion: s2?.imagen?.vegetacion_cuadricula ?? null },
          libres: res.libres ? { n_concesiones: res.libres.n_concesiones, concesiones_pct: res.libres.concesiones_pct, util_pct: res.libres.util_pct,
            libre_pct: res.libres.libre_pct, no_apto: res.libres.no_apto ?? [] } : {},
          restricciones: (res.restricciones ?? []).map((r) => ({ nombre: r.nombre, tipo: r.tipo, nivel: r.nivel, pct: r.pct_cuadricula })),
          prioridad: prioridadLibre ? { libre: prioridadLibre.libre, negociable: prioridadLibre.negociable, mejor: mejorZona ?? null } : {},
          prioridad_ndvi: prioridadNdvi ? { libre: prioridadNdvi.libre, negociable: prioridadNdvi.negociable, corte: P(c4.p_ndvi) } : {},
          petitorios: (petitorio100?.propuestas ?? []).map((x) => ({ n: x.n, nombre: etiquetaPet(x), propio: !!x.propio, zona: petitorio100!.zona, cuadriculas: x.cuadriculas.map((c) => ({ e: c.e, n: c.n })), libre: x.libre, libreR: x.libreR, conc: x.conc })),
          pct_valida: s2?.pct_area_valida ?? 0,
          ha_celda: esConc && celda.poligono
            ? Math.abs(celda.poligono.reduce((t, [x, y], i, r) => { const [x2, y2] = r[(i + 1) % r.length]; return t + x * y2 - x2 * y; }, 0)) / 2
              * 111.32 * 111.32 * Math.cos(((celda.norte + celda.sur) / 2) * Math.PI / 180) * 100
            : (celda.norte - celda.sur) * 111.32 * (celda.este - celda.oeste) * 111.32 * Math.cos(((celda.norte + celda.sur) / 2) * Math.PI / 180) * 100,
          ...(r_ ? { ruta_km: r_.km_total, ruta_pista: r_.resumen.pista, ruta_trocha: r_.resumen.trocha,
            ruta_camion: r_.camion ? `${r_.camion.nombre}. ${r_.camion.texto}` : "",
            ruta_inicio: `${FABRICA_NOMBRE}: ${fabrica[0].toFixed(5)}, ${fabrica[1].toFixed(5)} · UTM ${(() => { const u = utm(fabrica[0], fabrica[1]); return `${Math.round(u.este)} E · ${Math.round(u.norte)} N · zona ${u.zona}${u.hemisferio} (WGS84)`; })()}`,
            costo: cos ? { moneda: "PEN", total: cos.total, destino: rr!.destino.nombre, km_total: cos.km_total,
              toneladas: cos.toneladas, total_cantidad: cos.total_cantidad,
              partidas: cos.partidas.map((x) => ({ concepto: x.concepto, soles_t: x.soles_t, detalle: x.detalle })),
              texto: `≈ ${soles(cos.total)} por t`, parametros: textoParametros(pcos) } : {},
            ruta_destino: r_.punto_destino ? `${r_.punto_destino.lat.toFixed(5)}, ${r_.punto_destino.lon.toFixed(5)} · UTM ${r_.punto_destino.utm.texto} · ${r_.punto_destino.como_llegar ?? r_.punto_destino.maps}` : "" } : {}) };
      }
      case "protegidas":
        return { ...base, titulo: "Áreas protegidas y restringidas para concesiones",
          datos: datosBase.slice(0, 2), fuente: "INGEMMET · áreas reservadas (GEOCATMIN) · SERNANP" };
      case "campo": {
        // observaciones de campo (31/12/2026): las del área, con hasta 2 fotos cada una y 6 en total (JPEG reducido)
        let nf = 0;
        const obs = [];
        for (const x of obsArea.slice(0, 12)) {
          const fotos: string[] = [];
          for (const f of (x.obs.fotos ?? []).slice(0, 2)) {
            if (nf >= 6) break;
            const u = await fotoInforme(f.id);
            if (u) { fotos.push(u); nf++; }
          }
          obs.push({ n: x.n, lat: x.punto.lat, lon: x.punto.lon, fecha: x.punto.fecha, prec: x.punto.prec ?? null, alt: x.punto.alt ?? null,
            materia: x.obs.materia, materia_nombre: nombreMateria?.(x.obs.materia) ?? x.obs.materia, roca: x.obs.roca,
            unidad: x.obs.unidad ?? "", unidad_carta: x.obs.unidadCarta ?? "", escala_carta: x.obs.escalaCarta ?? "",
            descripcion: x.obs.descripcion ?? "", estado: x.obs.estado, muestra: x.obs.muestra ?? "", quimica: x.obs.quimica ?? {},
            laboratorio: x.obs.laboratorio ?? "", fecha_analisis: x.obs.fechaAnalisis ?? "", refractarios: x.obs.refractarios ?? "",
            grado: x.grado ? { grado: x.grado.grado, nivel: x.grado.nivel, nota: x.grado.nota ?? "" } : null, fotos });
        }
        return { ...base, observaciones: obs };
      }
      case "contacto":
        // carbonatos junto a rocas ígneas MÁS JÓVENES (31/12/2026, informe.contacto): las unidades analizadas
        return { ...base, unidades: (unidadesPrio?.length ? unidadesPrio.map((u) => u.nombre)
          : [...new Set(res.afloramientos.map((z) => z.unidad))]).map((nombre) => ({ nombre })) };
      case "social":
        // condición social (26/12/2026): el servidor consulta comunidades, pueblos, PIACI y conflictos (informe.social)
        return { ...base, zonas: res.afloramientos.map((z) => ({ clase: z.clase, unidad: z.unidad, geometria: z.geometria })) };
      case "concesiones":
        return { ...base, titulo: "Concesiones mineras (catastro de INGEMMET)",
          datos: datosBase.slice(0, 1), fuente: "INGEMMET · catastro minero (GEOCATMIN)" };
      case "geologia_completa":
        return { ...base, titulo: `Mapa geológico de la ${esConc ? "concesión" : "cuadrícula"} (1:${res.escala_usada === "100K" ? "100 000" : "50 000"})`,
          escala: res.escala_usada === "100K" ? "100K" : "50K", fuente: "INGEMMET · geología integrada (GEOCATMIN)" };
      case "geologia_desc":
        return { ...base, escala: res.escala_usada === "100K" ? "100K" : "50K" };
      case "libres":
        // leyenda y datos los arma el servidor (mismas áreas protegidas que su lámina y cada motivo de «no apto»)
        return { ...base, titulo: "Zonas libres para petitorio y aptas para cantera", datos: datosBase.slice(0, 2),
          fuente: "INGEMMET (catastro, áreas reservadas) · SERFOR · cobertura del suelo Sentinel-2" };
      case "geologia_libre": {
        const gl = geologiaLibre!;
        const fha = (x: number) => `${Math.round(x).toLocaleString("es-PE")} ha`;
        return { ...base, titulo: "Geología elegida en zonas libres",
          capas: [{ png: gl.url, crs: "4326", bbox: gl.bbox, opacidad: 0.95 }], zonas: zonasElegidas(0),
          leyenda: [{ color: "#16c55e", texto: "Unidad elegida LIBRE y utilizable" },
            { color: "#2563eb", texto: "En concesión titulada o en trámite (negociable)" },
            { color: "#facc15", texto: "Libre, pero chacra, poblado, vía o río" },
            { color: "#7dd3fc", texto: "Sobre derecho extinguido" },
            { color: "#14b8a6", texto: "Libre en área restringida (se puede pedir; operar requiere permiso)" },
            { color: "#a855f7", texto: "En concesión dentro de un área restringida (con permiso)" }, ...leyendaElegidas],
          datos: [...datosBase.slice(0, 2),
            ["Criterio", "Unidades elegidas ∩ áreas libres − áreas prohibidas (las restringidas, aparte: con permiso; sin filtros satelitales)"],
            ...(gl.unidades?.length ? [["Unidades usadas", gl.unidades.map((u) => u.replace(/^Grupo [^-]+ - /, "")).join(", ")] as [string, string]] : []),
            ["Libre (verde)", fha(gl.libre)], ["En concesión (azul)", fha(gl.negociable)],
            ["Chacra, poblado, vía (amarillo)", fha(gl.noApto)], ["Derecho extinguido (celeste)", fha(gl.extinguido)],
            ["Libre con permiso (turquesa)", fha(gl.libreRestr ?? 0)], ["Concesión con permiso (violeta)", fha(gl.negRestr ?? 0)],
            ["Distancia a la fábrica", `≈ ${kmFab} km en línea recta`]],
          fuente: "INGEMMET (geología, catastro, áreas reservadas) · ESA WorldCover" };
      }
      case "prioridad": {
        const pl = prioridadLibre!;
        const fha = (x: number) => `${Math.round(x).toLocaleString("es-PE")} ha`;
        return { ...base, titulo: "Mapa de prioridad libre",
          capas: [{ png: pl.url, crs: "4326", bbox: pl.bbox, opacidad: 0.95 }], zonas: zonasElegidas(0),
          leyenda: [{ color: "#16c55e", texto: pl.sinSatelite ? "Unidad elegida LIBRE" : `Unidad elegida ${pasaTxt}` },
            { color: "#2563eb", texto: "En concesión titulada o en trámite (negociable)" },
            { color: "#facc15", texto: "Libre, pero chacra, poblado, vía o río" },
            { color: "#7dd3fc", texto: "Sobre derecho extinguido" },
            { color: "#14b8a6", texto: "Libre en área restringida (se puede pedir; operar requiere permiso)" },
            { color: "#a855f7", texto: "En concesión dentro de un área restringida (con permiso)" }, ...leyendaElegidas],
          datos: [...datosBase.slice(0, 2),
            ["Criterio", pl.sinSatelite ? "Unidades elegidas − áreas prohibidas (sin Sentinel-2: no descuenta hierro ni arcillas)"
              : `Unidades elegidas${filtrosS2.map((f) => ` ∩ ${f.bajo}`).join("")} − áreas prohibidas (restringidas aparte: con permiso)`],
            ...(pl.unidades?.length ? [["Unidades usadas", pl.unidades.map((u) => u.replace(/^Grupo [^-]+ - /, "")).join(", ")] as [string, string]] : []),
            ...(!pl.sinSatelite ? [["Filtros (percentil dentro de cada unidad)", filtros || "ninguno (cortes en P100)"] as [string, string]] : []),
            ...(!pl.sinSatelite && sinArcilla ? [["Arcilla", notaArcilla] as [string, string]] : []),
            ["Libre (verde)", fha(pl.libre)], ["En concesión (azul)", fha(pl.negociable)],
            ["Chacra, poblado, vía (amarillo)", fha(pl.noApto)], ["Derecho extinguido (celeste)", fha(pl.extinguido)],
            ["Libre con permiso (turquesa)", fha(pl.libreRestr ?? 0)], ["Concesión con permiso (violeta)", fha(pl.negRestr ?? 0)],
            ...(pl.sinSatelite ? [] : [["Toma Sentinel-2", toma] as [string, string]]),
            ["Distancia a la fábrica", `≈ ${kmFab} km en línea recta`]],
          fuente: pl.sinSatelite ? "INGEMMET (geología, catastro, áreas reservadas) · ESA WorldCover"
            : "INGEMMET · Sentinel-2 L2A (ESA Copernicus) · ESA WorldCover" };
      }
      case "prioridad_ndvi": {
        const pn = prioridadNdvi!;
        const fha = (x: number) => `${Math.round(x).toLocaleString("es-PE")} ha`;
        return { ...base, titulo: "Mapa de prioridad: geología + NDVI",
          capas: [{ png: pn.url, crs: "4326", bbox: pn.bbox, opacidad: 0.95 }], zonas: zonasElegidas(0),
          leyenda: [{ color: "#16c55e", texto: "Unidad elegida con NDVI bajo (aflora) y LIBRE" },
            { color: "#2563eb", texto: "En concesión titulada o en trámite (negociable)" },
            { color: "#facc15", texto: "Libre, pero chacra, poblado, vía o río" },
            { color: "#7dd3fc", texto: "Sobre derecho extinguido" },
            { color: "#14b8a6", texto: "Libre en área restringida (se puede pedir; operar requiere permiso)" },
            { color: "#a855f7", texto: "En concesión dentro de un área restringida (con permiso)" }, ...leyendaElegidas],
          datos: [...datosBase.slice(0, 2),
            ["Criterio", `Unidades elegidas ∩ NDVI bajo − áreas prohibidas (SIN descontar ${sinArcilla ? "el hierro" : "hierro ni arcilla"}; restringidas aparte: con permiso)`],
            ...(pn.unidades?.length ? [["Unidades usadas", pn.unidades.map((u) => u.replace(/^Grupo [^-]+ - /, "")).join(", ")] as [string, string]] : []),
            ["Filtro (percentil dentro de cada unidad)", `NDVI < ${P(c4.p_ndvi)}`],
            ["Libre (verde)", fha(pn.libre)], ["En concesión (azul)", fha(pn.negociable)],
            ["Chacra, poblado, vía (amarillo)", fha(pn.noApto)], ["Derecho extinguido (celeste)", fha(pn.extinguido)],
            ["Libre con permiso (turquesa)", fha(pn.libreRestr ?? 0)], ["Concesión con permiso (violeta)", fha(pn.negRestr ?? 0)],
            ["Toma Sentinel-2", toma],
            ["Distancia a la fábrica", `≈ ${kmFab} km en línea recta`]],
          fuente: "INGEMMET · Sentinel-2 L2A (ESA Copernicus) · ESA WorldCover" };
      }
      case "petitorio": {
        const pc = petitorio100!;
        const fha = (x: number) => `${Math.round(x).toLocaleString("es-PE")} ha`;
        return { ...base, titulo: "Cuadrículas de 100 ha y petitorio propuesto",
          capas: [{ png: pc.url, crs: "4326", bbox: pc.bbox, opacidad: 0.9 }], zonas: zonasElegidas(0),
          cuadriculas100: pc.celdas, petitorios: pc.propuestas.map((x) => ({ ...x, zona: pc.zona })),
          leyenda: [...(pc.propuestas.some((x) => x.propio) ? [{ color: "#f97316", forma: "borde", texto: "Mi petitorio (cuadrados elegidos por el usuario)" }] : []),
            ...(pc.propuestas.some((x) => !x.propio) ? [{ color: "#d946ef", forma: "borde", texto: "Petitorio propuesto (P1, P2…) con sus vértices numerados" }] : []),
            { color: "#374151", forma: "borde", texto: "Cuadrícula de 100 ha (1 km UTM WGS84); cifra = ha libres de la base" },
            { color: "#16c55e", texto: `${pc.base}: libre` }, { color: "#2563eb", texto: "En concesión titulada o en trámite" },
            { color: "#14b8a6", texto: "Libre en área restringida (con permiso)" }, { color: "#facc15", texto: "Libre, pero chacra, poblado, vía o río" },
            { color: "#7dd3fc", texto: "Sobre derecho extinguido" }, ...leyendaElegidas],
          datos: [...datosBase.slice(0, 1),
            ["Base", pc.base], ["Datum · zona", `WGS 84 · UTM ${pc.zona} S`],
            ...(pc.propuestas.some((x) => !x.propio) ? [] : [["Criterio", "Cuadrados de 100 ha elegidos por el usuario sobre el mapa"] as [string, string]]),
            ...(!pc.propuestas.some((x) => !x.propio) ? [] : [["Criterio (P1, P2…)", `Cuadrícula con más ha libres y, una a una, sus vecinas por un lado con ≥ ${pc.minHa} ha libres, hasta 10 (1 000 ha)`] as [string, string]]),
            ...pc.propuestas.map((x) => [`${etiquetaPet(x)} · ${x.cuadriculas.length} cuadrícula${x.cuadriculas.length === 1 ? "" : "s"} · ${fha(x.cuadriculas.length * 100)}`,
              `${fha(x.libre)} libres${x.libreR >= 1 ? ` + ${fha(x.libreR)} con permiso` : ""} · ${fha(x.conc)} en concesión · ${fha(x.noApto)} chacra/poblado/vía · ${x.vertices.length} vértices`, "lista"]),
            ["Nota", "Simulación: confirma en GEOCATMIN el mismo día de presentar; INGEMMET solo otorga la parte libre."]],
          fuente: "INGEMMET (catastro, áreas reservadas, geología) · ESA WorldCover · Sentinel-2" };
      }
      case "petitorio_vertices": {
        const pc = petitorio100!;
        return { tipo: "texto", autor, empresa, proyecto, celda: base.celda, subtitulo: base.subtitulo,
          titulo: `Petitorio propuesto en la ${areaTxt}: cuadrículas y vértices`,
          secciones: [
            { titulo: "Cómo se armó", parrafos: [
              `Sobre la base «${pc.base}» se trazó la grilla del catastro minero de INGEMMET: cuadrados de 1 km × 1 km (100 ha) con vértices en múltiplos de 1 000 m, UTM WGS 84 zona ${pc.zona} S. En cada cuadrado se midieron las hectáreas libres (verde), libres en área restringida (turquesa), sobre concesiones, sobre derechos extinguidos y sobre chacras, poblados, vías o ríos.`,
              ...(pc.propuestas.some((x) => x.propio) ? ["«Mi petitorio» son los cuadrados que el usuario eligió en el mapa (1 a 10, colindantes por un lado)."] : []),
              ...(pc.propuestas.some((x) => !x.propio) ? [`Los propuestos (P1, P2…) parten del cuadrado con más hectáreas libres y suman, uno a uno, los vecinos por un lado con al menos ${pc.minHa} ha libres, hasta 10 cuadrados (1 000 ha), como exige el Reglamento de Procedimientos Mineros.`] : []),
              "Los vértices van en sentido horario desde el noroeste, listos para el formulario.",
              "Es una simulación: el catastro cambia a diario. Verifica en GEOCATMIN el mismo día de presentar; INGEMMET otorga solo la parte libre de cada cuadrado."] },
            ...pc.propuestas.flatMap((x, i) => [
              { titulo: `${etiquetaPet(x)} · ${x.cuadriculas.length * 100} ha · vértices (UTM WGS 84 zona ${pc.zona} S)`, nueva_columna: i === 1,
                tabla: { cab: ["Vértice", "Este (m)", "Norte (m)"], anchos: [0.24, 0.38, 0.38],
                  filas: x.vertices.map((v, k) => [String(k + 1), String(v.este), String(v.norte)]) },
                parrafos: [`${Math.round(x.libre).toLocaleString("es-PE")} ha libres${x.libreR >= 1 ? ` + ${Math.round(x.libreR)} con permiso` : ""} · ${Math.round(x.conc)} ha en concesión · ${Math.round(x.ext)} ha sobre extinguidos · vigencia US$ ${x.cuadriculas.length * 300}/año (régimen general). Cuadrículas (esquina SO, E-N en km · ha libres): ${x.cuadriculas.map((c) => `${c.e}-${c.n} · ${Math.round(c.libre + c.libreR)}`).join("; ")}.`] }]),
          ] };
      }
      case "ruta": {
        const r = (await rutaInforme())!;   // sin ruta trazada: se calcula hasta la mejor zona libre
        return { tipo: "ruta", autor, empresa, proyecto, titulo: "Mapa de ruta y distancias", subtitulo: `Planta KEDA → ${r.destino.nombre}`,
          ruta: { origen: { lat: fabrica[0], lon: fabrica[1], nombre: FABRICA_NOMBRE },
            destino: r.destino, bloques: r.ruta.bloques, km_total: r.ruta.km_total, km_linea_recta: r.ruta.km_linea_recta,
            camion: r.ruta.camion ?? null },
          fuente: `${r.ruta.fuente} · Esri World Imagery` };
      }
    }
  }

  const bajar = (blob: Blob, nombre: string) => { void (guardar ? guardar(blob, nombre) : guardarArchivo(blob, nombre)); };
  const aDataUrl = (b: Blob) => new Promise<string>((ok, mal) => {
    const r = new FileReader(); r.onload = () => ok(r.result as string); r.onerror = () => mal(r.error); r.readAsDataURL(b);
  });

  async function generar() {
    try { localStorage.setItem(CLAVE_AUTOR, autor); localStorage.setItem(CLAVE_EMPRESA, empresa); localStorage.setItem(claveProyecto(materiaId), proyecto); localStorage.setItem("prospector-rmi:formato-lamina", formato); localStorage.setItem("prospector-rmi:formato-informe", formatoInf); localStorage.setItem("prospector-rmi:lamina-concesion", conBorde ? "si" : "no"); localStorage.setItem("prospector-rmi:lamina-petitorio", conPet ? "si" : "no"); localStorage.setItem("prospector-rmi:lamina-punto-ruta", conPunto ? "si" : "no"); } catch { /* sin almacenamiento */ }
    const paginas: string[] = [];
    const juego = (Object.keys(NOMBRES) as Tipo[]).filter((x) => elegidas.has(x) && !disponible[x]);
    const ctrl = new AbortController();
    cancelarRef.current = ctrl;
    const cancelado = () => ctrl.signal.aborted;
    setCancelando(false);
    if (informe) {
      // INFORME EN EL SERVIDOR (24/11/2026): se arman las peticiones aquí y el servidor genera todas las páginas en paralelo
      setEstado({ pdf: "generando" });
      setAvance({ hechas: 0, total: juego.length + 1 });
      let id = "";
      try {
        // 11/12/2026: primero se DESPIERTA el servidor (Render gratis duerme): sin esto la primera petición daba error
        setFase("Despertando el servidor (hasta 1 min si estaba dormido)…");
        await despertarServidor(150000, ctrl.signal);
        setFase("Preparando las páginas…");
        // INFORME DE INVESTIGACIÓN (25/12/2026): portada · resumen e índice · capítulos (los vacíos se saltan y se
        // renumeran). Las páginas de texto llevan su capítulo; las láminas, su número de lámina; todas, «página N de T».
        type Ent = { t: Tipo; q: Record<string, unknown>; texto: string; lamina: boolean };
        const caps: { titulo: string; subs: { titulo?: string; ents: Ent[] }[] }[] = [];
        for (const cap of CAPITULOS) {
          const subs: { titulo?: string; ents: Ent[] }[] = [];
          for (const sb of cap.subs) {
            const ents: Ent[] = [];
            for (const t of sb.tipos) {
              if (!juego.includes(t)) continue;
              if (cancelado()) throw new Error("Cancelado.");
              for (const q of await paginasDe(t)) {
                const ob = q.objeto as { nombre?: string } | undefined;
                ents.push({ t, q, lamina: !TEXTO.has(t),
                  texto: t === "coordenadas" ? `Ficha de coordenadas · ${ob?.nombre ?? ""}` : TITULO_TEXTO[t] ?? nombreTipo(t) });
              }
            }
            // con EMIT el subcapítulo de teledetección lo dice en el título
            const conEmit = ents.some((e) => e.t.startsWith("emit")), conS2 = ents.some((e) => !e.t.startsWith("emit"));
            if (ents.length) subs.push({ titulo: !conEmit ? sb.titulo : conS2 ? "Teledetección: Sentinel-2 y EMIT (NASA)" : "Teledetección: minerales EMIT (NASA)", ents });
          }
          if (subs.length) caps.push({ titulo: cap.titulo, subs });
        }
        const todas = caps.flatMap((c) => c.subs.flatMap((x) => x.ents));
        const nPag = todas.length + 2;
        if (nPag > MAX_PAGINAS) throw new Error(`el informe tendría ${nPag} páginas (máximo ${MAX_PAGINAS}): desmarca algunas`);
        const nLam = todas.filter((e) => e.lamina).length;
        const pad = (n: number) => String(n).padStart(2, "0");
        const indice: { nivel: number; texto: string; pagina: number }[] = [];
        const cuerpo: Record<string, unknown>[] = [];
        let pag = 3, lam = 0;
        caps.forEach((cap, i) => {
          const n = i + 1;
          indice.push({ nivel: 0, texto: `${n}. ${cap.titulo}`, pagina: pag });
          const conTitulos = cap.subs.some((x) => x.titulo);
          const unaSola = !conTitulos && cap.subs.length === 1 && cap.subs[0].ents.length === 1;
          let k = 0;
          for (const sb of cap.subs) {
            if (conTitulos) { k++; indice.push({ nivel: 1, texto: `${n}.${k} ${sb.titulo}`, pagina: pag }); }
            for (const e of sb.ents) {
              if (!conTitulos) k++;
              const sub = unaSola ? undefined : `${n}.${k}`;
              if (e.lamina) lam++;
              const etiqueta = e.lamina ? `Lámina ${lam}. ${tituloLamina(e.t) ?? nombreTipo(e.t)}` : e.texto;
              if (conTitulos) indice.push({ nivel: 2, texto: etiqueta, pagina: pag });
              else if (!unaSola) indice.push({ nivel: 1, texto: `${sub} ${etiqueta}`, pagina: pag });
              cuerpo.push({ ...e.q, pagina: pag, paginas: nPag,
                ...(e.lamina ? { lamina: pad(lam), total: pad(nLam) } : { capitulo: { n, titulo: cap.titulo, sub } }) });
              pag++;
            }
          }
        });
        const prPortada = await puntoRuta();
        const lista: Record<string, unknown>[] = [
          { tipo: "portada", autor, empresa, proyecto, materia, material: materiaId ?? "", hoja100: celda.hoja100, celda: celdaReq,
            toma: s2?.imagen?.fecha_peru ? `del ${s2.imagen.fecha_peru} (hora de Perú), ${s2.imagen.nubes_cuadricula ?? "—"} % de nubes` : "—",
            contenido: todas.map((e) => e.texto), total: pad(nLam), pagina: 1, paginas: nPag,
            concesiones: usarConc ? [{ codigo: concesion!.codigo, nombre: concesion!.nombre, estado: concesion!.estado, geometria: concesion!.geometria }] : [],
            petitorios: usarPet ? petsLamina.map((x) => ({ ...x, zona: petitorio100!.zona })) : [],
            ...(prPortada ? { punto_ruta: prPortada } : {}) },
          { ...(await datosInforme()), tipo: "resumen", indice, pagina: 2, paginas: nPag },
          ...cuerpo,
        ];
        setAvance({ hechas: 0, total: lista.length });
        const nombrePdf = `Informe_${celda.codigo}.${extInf}`;
        const iniciar = async () => {
          if (cancelado()) throw new Error("Cancelado.");
          const r = await api.informeIniciar({ titulo: `Informe técnico de investigación · ${areaTxt}`, nombre: nombrePdf, paginas: lista, formato: formatoInf });
          id = r.id;
          // el servidor sigue aunque el celular se apague: se recuerda para bajarlo al volver (App lo revisa al abrir)
          recordarInforme({ id, nombre: nombrePdf, codigo: celda.codigo, t: Date.now() });
        };
        await iniciar();
        await pantallaEncendida(true);
        setFase("");
        const limite = Date.now() + 30 * 60e3;
        let fallos = 0, relanzado = 0;
        for (;;) {
          await new Promise((ok) => setTimeout(ok, 3000));
          if (cancelado()) throw new Error("Cancelado.");
          let st;
          try { st = await api.informeEstado(id); fallos = 0; } catch (e) {
            if (cancelado()) throw new Error("Cancelado.");
            // el servidor se REINICIÓ (se durmió o se quedó sin memoria) y perdió el informe: se vuelve a pedir solo (2 veces)
            if (/no encontrado|404/i.test((e as Error).message) && relanzado < 2) {
              relanzado++;
              setFase(`El servidor se reinició; volviendo a pedir el informe (intento ${relanzado + 1})…`);
              setAvance({ hechas: 0, total: lista.length });
              await despertarServidor(150000, ctrl.signal);
              await iniciar();
              setFase("");
              continue;
            }
            // sin conexión un momento (pantalla apagada, cambio de red): se sigue esperando
            if (++fallos > 100 || Date.now() > limite) throw e;
            continue;
          }
          setAvance({ hechas: st.hechas, total: st.total, mb: st.mb, errores: st.errores });
          if (st.estado === "error") throw new Error(st.errores.join(" · ") || "no se pudo armar el informe");
          if (st.estado === "cancelado") throw new Error("Cancelado.");
          if (st.estado === "listo") break;
          if (Date.now() > limite) throw new Error("el informe tardó demasiado; se bajará solo al volver a abrir la app si el servidor lo termina");
        }
        if (tomarInforme(id)) bajar(await api.informePdf(id), nombrePdf);
        recordarInforme(null);
        setEstado({ pdf: "listo" });
      } catch (err) {
        if (cancelado()) {
          if (id) void api.informeCancelar(id);
          recordarInforme(null);
          setEstado({ pdf: "Cancelado." });
        } else setEstado({ pdf: (err as Error).message });
      } finally {
        setFase("");
        cancelarRef.current = null;
        void pantallaEncendida(false);
      }
      return;
    }
    // láminas sueltas: también se despierta antes el servidor (si dormía, la primera lámina fallaba)
    setEstado({ pdf: "" });
    setFase("Despertando el servidor (hasta 1 min si estaba dormido)…");
    try { await despertarServidor(150000, ctrl.signal); } catch (err) {
      cancelarRef.current = null; setFase("");
      setEstado({ pdf: cancelado() ? "Cancelado." : (err as Error).message }); return;
    }
    setFase("");
    // láminas sueltas en orden; la ficha de coordenadas puede dar varias páginas (concesión y petitorio)
    const nTot = juego.reduce((s, t) => s + (t === "coordenadas" ? objetosCoord.length : 1), 0);
    let num = 0;
    for (const t of juego) {
      if (cancelado()) break;
      setEstado((e) => ({ ...e, [t]: "generando" }));
      try {
        const qs = await paginasDe(t);
        for (const [i, q] of qs.entries()) {
          if (cancelado()) break;
          num++;
          const blob = await api.lamina({ ...q, lamina: String(num).padStart(2, "0"), total: String(nTot).padStart(2, "0") }, ctrl.signal);
          if (formato === "png") bajar(blob, `${celda.codigo}_${t}${qs.length > 1 ? `_${i + 1}` : ""}.png`);
          else paginas.push(await aDataUrl(blob));
        }
        setEstado((e) => ({ ...e, [t]: cancelado() ? "" : "listo" }));
      } catch (err) {
        setEstado((e) => ({ ...e, [t]: cancelado() ? "" : (err as Error).message }));
      }
    }
    cancelarRef.current = null;
    if (cancelado()) { setEstado((e) => ({ ...e, pdf: "Cancelado." })); return; }
    if (formato === "pdf" && paginas.length) {
      setEstado((e) => ({ ...e, pdf: "generando" }));
      try {
        bajar(await api.pdf(paginas, `Láminas · ${areaTxt}`), `${celda.codigo}_laminas.pdf`);
        setEstado((e) => ({ ...e, pdf: "listo" }));
      } catch (err) {
        setEstado((e) => ({ ...e, pdf: (err as Error).message }));
      }
    }
  }

  const ocupado = Object.values(estado).includes("generando") || !!fase;
  const fila = (t: Tipo) => {
    if (t === "contacto" && !carbonato) return null;        // solo dolomita y caliza
    const no = disponible[t];
    const st = estado[t];
    const n = t === "coordenadas" && !no ? objetosCoord.length : 1;
    return (
      <li key={t} className={no ? "no" : ""}>
        <label>
          <input type="checkbox" disabled={!!no || ocupado} checked={!no && elegidas.has(t)}
            onChange={() => setElegidas((s) => { const x = new Set(s); if (x.has(t)) x.delete(t); else x.add(t); return x; })} />
          <span><b>{nombreTipo(t)}</b>{no ? <small>{no}</small>
            : n > 1 ? <small>{n} páginas: {objetosCoord.map((o) => String(o.nombre ?? "")).join(" · ")}</small> : null}</span>
        </label>
        <span className="estado-lam">
          {st === "generando" ? <Loader2 size={16} className="gira" /> : st === "listo" ? "✓ descargada" : st ? <small className="error-mp">{st}</small> : null}
        </span>
      </li>
    );
  };
  return (
    <div className="fondo-modal" onClick={() => (!ocupado || informe) && onCerrar()}>
      <div className="modal laminas" onClick={(e) => e.stopPropagation()}>
        <div className="titulo-mp"><b><FileImage size={18} /> {informe ? "Informe" : "Láminas"} · {celda.codigo}</b><button onClick={onCerrar} disabled={ocupado && !informe}
          title={ocupado && informe ? "Cerrar: el servidor sigue armando el informe y se guardará solo al terminar" : "Cerrar"}>×</button></div>
        <small className="explica">{informe
          ? "Informe técnico de investigación en un solo archivo, PDF (texto seleccionable y copiable) o Word (.docx, editable): el texto en hojas A4 verticales (portada, resumen e índice, capítulos) y los mapas en láminas A3 apaisadas. Capítulos: Introducción y área de estudio (con la ficha de coordenadas de la concesión y del petitorio), Materiales y métodos, Resultados (láminas numeradas y la condición social: comunidades y conflictos), Antecedentes bibliográficos, Síntesis con conclusiones y recomendaciones, y Referencias. Lo arma el servidor (≈ 2–6 min): la pantalla se mantiene encendida y, si el celular se apaga o cierras la app, el informe se baja solo al volver a abrirla."
          : "Láminas A3 listas para informe: cuadrícula UTM, norte, escalas, ubicación por departamento, leyenda, datos y membrete. Las páginas de texto salen en hojas A4 verticales."}</small>
        <label className="campo-mp">
          <span><b>Proyecto</b><small>aparece en el cajetín</small></span>
          <input value={proyecto} onChange={(e) => setProyecto(e.target.value)} />
        </label>
        <label className="campo-mp">
          <span><b>Empresa</b><small>aparece en el cajetín</small></span>
          <input value={empresa} onChange={(e) => setEmpresa(e.target.value)} />
        </label>
        <label className="campo-mp">
          <span><b>Elaborado por</b><small>aparece en el membrete</small></span>
          <input value={autor} placeholder="Nombre del profesional o empresa" onChange={(e) => setAutor(e.target.value)} />
        </label>
        {concesion && (
          <label className="campo-conc">
            <input type="checkbox" checked={conBorde} disabled={ocupado} onChange={(e) => setConBorde(e.target.checked)} />
            <span><b>Mostrar el borde de la concesión {concesion.nombre}</b><small>{concesion.codigo} · {concesion.estado} · en todas las láminas{informe ? " del informe" : ""}</small></span>
          </label>
        )}
        {petsLamina.length > 0 && (
          <label className="campo-conc">
            <input type="checkbox" checked={conPet} disabled={ocupado} onChange={(e) => setConPet(e.target.checked)} />
            <span><b>Mostrar {petsLamina.some((x) => x.propio) ? "mi petitorio" : `los petitorios propuestos (${petsLamina.map((x) => `P${x.n}`).join(", ")})`} en todas las láminas</b>
              <small>{petsLamina.map((x) => `${etiquetaPet(x)}: ${x.cuadriculas.length * 100} ha`).join(" · ")} · contorno {petsLamina.some((x) => x.propio) ? "naranja" : "magenta"}{informe ? " en todo el informe" : ""}</small></span>
          </label>
        )}
        {(ruta || (rutaAuto && usaRuta)) && (
          <label className="campo-conc">
            <input type="checkbox" checked={conPunto} disabled={ocupado} onChange={(e) => setConPunto(e.target.checked)} />
            <span><b>Mostrar el punto de destino de la ruta en todas las láminas</b>
              <small>{ruta ? `${ruta.destino.nombre} · ${utmTexto(ruta.destino.lat, ruta.destino.lon)}`
                : "el que calcule la lámina de ruta (zona elegida con más ha libres)"} · punto verde{informe ? " en todo el informe" : ""}</small></span>
          </label>
        )}
        {(() => {
          // «Seleccionar todo» / «Ninguna» (26/12/2026, pedido del usuario: para dejar una sola había que quitar una a una)
          const visibles = informe ? CAPITULOS.flatMap((c) => c.subs.flatMap((sb) => sb.tipos))
            : (Object.keys(NOMBRES) as Tipo[]).filter((t) => !SOLO_INFORME.has(t));
          // en el informe la ficha de coordenadas ya trae los vértices del petitorio (igual que la selección inicial)
          const todas = visibles.filter((t) => !disponible[t] && !(informe && t === "petitorio_vertices" && !disponible.coordenadas));
          const n = visibles.filter((t) => !disponible[t] && elegidas.has(t)).length;
          return (
            <div className="seleccion-lam">
              <span>{n} {informe ? (n === 1 ? "página elegida" : "páginas elegidas") : (n === 1 ? "lámina elegida" : "láminas elegidas")}</span>
              <button type="button" disabled={ocupado || todas.every((t) => elegidas.has(t))}
                onClick={() => setElegidas(new Set(todas))}><CheckSquare size={14} /> Seleccionar todo</button>
              <button type="button" disabled={ocupado || n === 0}
                onClick={() => setElegidas(new Set())}><Square size={14} /> Ninguna</button>
            </div>
          );
        })()}
        <ul className="lista-laminas">
          {informe
            // el informe se elige por CAPÍTULOS, en el orden en que sale en el PDF
            ? CAPITULOS.flatMap((cap, i) => [
              <li key={`cap-${i}`} className="cap-lam">{cap.titulo}</li>,
              ...cap.subs.flatMap((sb, j) => [
                ...(sb.titulo ? [<li key={`sub-${i}-${j}`} className="sub-lam">{sb.titulo}</li>] : []),
                ...sb.tipos.map(fila),
              ]),
            ])
            : (Object.keys(NOMBRES) as Tipo[]).filter((t) => !SOLO_INFORME.has(t)).map(fila)}
        </ul>
        {informe && <div className="formato-lam" role="radiogroup" aria-label="Formato del informe">
          <span>Formato:</span>
          <label><input type="radio" checked={formatoInf === "pdf"} disabled={ocupado} onChange={() => setFormatoInf("pdf")} /> PDF <small>(para leer e imprimir; el texto se puede seleccionar y copiar)</small></label>
          <label><input type="radio" checked={formatoInf === "docx"} disabled={ocupado} onChange={() => setFormatoInf("docx")} /> Word <small>(.docx editable; al abrirlo, responde «Sí» a «¿Actualizar los campos?» para que el índice tome los números de página)</small></label>
        </div>}
        {!informe && <div className="formato-lam" role="radiogroup" aria-label="Formato">
          <span>Formato:</span>
          <label><input type="radio" checked={formato === "pdf"} disabled={ocupado} onChange={() => setFormato("pdf")} /> PDF <small>(un archivo, una lámina por página)</small></label>
          <label><input type="radio" checked={formato === "png"} disabled={ocupado} onChange={() => setFormato("png")} /> PNG <small>(una imagen por lámina)</small></label>
        </div>}
        {estado.pdf === "Cancelado." ? <p className="aviso-lam">Cancelado. Puedes cambiar las láminas y volver a generar.</p>
          : estado.pdf && estado.pdf !== "generando" && estado.pdf !== "listo" && <p className="error-mp">{informe ? "Informe" : "PDF"}: {estado.pdf}</p>}
        {!informe && fase && <small className="explica">{fase}</small>}
        {informe && avance && estado.pdf === "generando" && (
          <div className="avance-informe">
            <div className="barra"><i style={{ width: `${(100 * avance.hechas) / Math.max(avance.total, 1)}%` }} /></div>
            <small>{fase || `${avance.hechas} de ${avance.total} páginas listas en el servidor`}</small>
          </div>
        )}
        {informe && !!avance?.errores?.length && <small className="error-mp">Páginas que no se pudieron generar (van en el informe como «no disponible», con su número; vuelve a generar el informe cuando el servicio responda): {avance.errores.join(" · ")}</small>}
        {estado.pdf === "listo" && <small className="ok-pet">✓ {informe ? `Informe ${nombreInf} descargado: Informe_${celda.codigo}.${extInf}` : `PDF descargado: ${celda.codigo}_laminas.pdf`}
          {informe && avance?.mb ? ` · ${String(avance.mb).replace(".", ",")} MB` : ""}</small>}
        {destino && <small className="destino-guardado">Se guardará en {destino}</small>}
        <div className="botones-lam">
          <button className="primario" disabled={ocupado || ![...elegidas].some((t) => !disponible[t])} onClick={generar}>
            {ocupado ? <Loader2 size={16} className="gira" /> : <Download size={16} />}{" "}
            {ocupado ? (estado.pdf === "generando" ? (informe ? `Armando el informe ${nombreInf}…` : "Armando el PDF…") : "Generando… (≈ 15–25 s cada una)")
              : informe ? `Generar y descargar el informe ${nombreInf}` : `Generar y descargar ${formato.toUpperCase()}`}
          </button>
          {ocupado && (
            <button className="cancelar-lam" disabled={cancelando}
              onClick={() => { setCancelando(true); cancelarRef.current?.abort(); }}>
              <X size={16} /> {cancelando ? "Cancelando…" : "Cancelar"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
