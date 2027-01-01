// Guía «¿para qué sirve cada capa?» — se muestra con ⓘ en el panel de capas y en
// la guía completa (📖). Escrita para un geólogo en campo: qué aporta, cómo
// usarla en la prospección de arena silícea y qué cuidar al interpretarla.

export interface Ayuda {
  para: string; // para qué sirve
  uso: string;  // cómo usarla en la prospección
  ojo?: string; // limitaciones / cuidado
}

export const AYUDA_CAPAS: Record<string, Ayuda> = {
  // ---------------------------------------------------------------- geología
  resultados: {
    para: "Te dice DÓNDE buscar dentro de la cuadrícula: los polígonos del mapa geológico que pueden tener arena silícea, ya clasificados en A, B o C.",
    uso: "A = DEPÓSITOS de arena silícea o cuarzosa (eólicos, dunas, mantos: arena suelta, la más fácil de extraer). B = ROCAS: arenisca cuarzosa o cuarcítica (sedimentaria) y cuarcita (metamórfica), incluidas las formaciones silíceas conocidas (Chimú, Marcavilca…). C = verificar: arenisca o arena eólica sin decir «cuarzosa». Empieza por las A, luego las B. Tócalas para ver unidad, litología, roca dominante, hectáreas y km a la fábrica: son tu lista de objetivos de campo.",
    ojo: "Es lo que dibujó INGEMMET a escala 1:50 000, no una medición: una zona puede mezclar capas de distinta calidad.",
  },
  geo50_si: {
    para: "Ver de un vistazo, en toda la región, dónde aflora roca silícea (cuarcita, arenisca o arena cuarzosa), ANTES de elegir qué cuadrícula analizar.",
    uso: "Aleja el zoom y busca manchas grandes cerca de la fábrica o de una vía; luego toca la cuadrícula que las contiene. Tócala para ver la unidad.",
    ojo: "Donde no hay hoja 1:50 000, la misma capa muestra sola la 1:100 000 (menos detalle; sin internet, desde zoom 10). Filtro amplio por texto: incluye unidades mixtas (p. ej. andesita con arenisca cuarzosa). Los colores son de INGEMMET, uno por unidad, no A/B/C.",
  },
  geo100_si: {
    para: "Toda la carta 1:100 000, también debajo de la 1:50 000.",
    uso: "Para comparar las dos escalas. Las zonas sin hoja 1:50 000 ya salen con la capa 1:50 000 (que completa con la 1:100 000).",
    ojo: "Menos detalle: los polígonos son más grandes y generalizados.",
  },
  estructuras: {
    para: "Rumbo y buzamiento de los estratos medidos por INGEMMET en la carta 1:50 000 (unos 120 000 datos en el Perú), más las fallas y pliegues de la misma carta.",
    uso: "Cada símbolo va girado según su rumbo: la línea larga es el rumbo y la marca corta apunta hacia donde buza el estrato, con el ángulo al lado. Toca uno para ver el rumbo (N…°), el buzamiento y la unidad. Sirve para saber cómo se dispone la capa de arenisca o cuarcita (si buza a favor o en contra de la ladera, si es vertical) antes de pensar en una cantera.",
    ojo: "Aparecen desde zoom 11 (se piden por vista). Rumbo por la regla de la mano derecha: el buzamiento va 90° a la derecha del rumbo. Círculo con cruz = estrato horizontal; marca a ambos lados = vertical; con gancho = invertido; rumbo punteado = fotointerpretado; triángulo morado = foliación; azul = diaclasa; rojo = plano de falla.",
  },
  aureolas: {
    para: "Dónde un carbonato (caliza, dolomía, mármol) está a ≤ 1 km de una roca ígnea MÁS JOVEN que él: ahí el magma o sus fluidos pudieron dolomitizarlo, recristalizarlo (mármol) o convertirlo en skarn. Las ígneas más antiguas que el carbonato no cuentan: no pudieron alterarlo.",
    uso: "Verde = intrusivo o subvolcánico más joven con certeza (su edad máxima es menor que la mínima del carbonato) · ámbar punteado = posiblemente más joven (las edades se superponen) · violeta tenue = solo un volcánico más joven (las lavas que cubren a una caliza la alteran poco). Con el mapa lejos se ve un cuadrado por cuadrícula 1:25 000 (tócalo para acercarte); cerca, toca un polígono para ver el carbonato y la ígnea con sus edades y la distancia. Sirve para buscar dolomita de contacto o mármol cerca de un batolito, como la Atocongo junto a la Súper Unidad Tiabaya.",
    ojo: "Edades de la carta 1:50 000 de INGEMMET (la 1:100 000 solo donde no hay 1:50 000). Es un indicio, no una prueba: la dolomita de contacto o hidrotermal suele ser FERROSA (en la química de INGEMMET, las pocas dolomías a ≤ 1 km de un intrusivo más joven tienen más Fe₂O₃ que las alejadas) y la dolomía del Grupo Pucará es sedimentaria (no depende de un intrusivo). Confirmar con química.",
  },
  zonas_est: {
    para: "El área (o el punto) que estudió cada documento LOCAL: cartas geológicas, cartas 1:50 000 (Serie L), boletines de peligros geológicos (Serie C), informes técnicos de peligros y riesgo, estudios locales (tesis, artículos). Los regionales y nacionales no se pintan porque cubrirían todo el mapa.",
    uso: "El color es el tipo de estudio (rosado = peligros y riesgo, azul = cartas, ámbar = geología económica, verde = estudios locales). Toca el libro en el centro de un área o el punto de un informe técnico: se listan TODOS los estudios de ese lugar con su año, lugar, si está en tu biblioteca (abrir el PDF en la laptop) o el enlace para descargarlo, y lo que dice de sílice, caliza, dolomita y feldespatos (nivel, unidades donde lo nombra y la mejor cita con su página). Con los botones eliges ≤ 300 km de la planta o todo el Perú, y qué tipos de estudio ver.",
    ojo: "Línea punteada = aún no descargado. Lo que dice de las materias primas sale de una lectura automática por palabras clave, solo de los documentos ya leídos a ≤ 300 km de la planta: verifica la cita en el PDF. Un informe técnico ubicado como punto estudia unos pocos kilómetros alrededor.",
  },
  fotos_doc: {
    para: "Las fotos, figuras y tablas de los boletines de INGEMMET, tesis y artículos de la biblioteca, puestas en el lugar que cita el documento (como la cámara de Google Maps).",
    uso: "Toca una cámara: se abre la imagen con su leyenda original, el documento, el año y la página; si el lugar tiene varias (el número de la cámara), pásalas con ‹ ›. Toca la imagen para verla grande. El color de la cámara es la materia prima: celeste = sílice, verde = caliza, rosado = dolomita, salmón = feldespato potásico, violeta = feldespato sódico; si el lugar tiene fotos de varias, el círculo va dividido en sus colores. Las de la materia prima elegida van encima. Sirve para ver cómo es el afloramiento o la cantera antes de ir y qué química reportó el estudio.",
    ojo: "El lugar sale del NOMBRE que cita el documento (cerro, quebrada, caserío… del nomenclátor del INEI y OpenStreetMap) o de sus coordenadas: puede estar corrido unos cientos de metros. Solo están las imágenes de sílice, caliza, dolomita y feldespatos que se pudieron ubicar.",
  },
  geo50: {
    para: "El mapa geológico completo: qué rocas rodean a la arena silícea (intrusivos, calizas, volcánicos) y cómo se disponen.",
    uso: "Sirve para entender el contexto: si una cuarcita está cortada por intrusivos o cubierta por volcánicos, su calidad o acceso puede cambiar. Toca un polígono para ver su descripción.",
  },
  geo100: {
    para: "El mapa geológico completo a 1:100 000.",
    uso: "Contexto regional, o donde no hay carta 1:50 000.",
  },
  // ---------------------------------------------------------------- referencia
  fabrica: {
    para: "El punto desde el que se miden todas las distancias (km en línea recta) y se ordenan las zonas «más cercanas».",
    uso: "Está fija en San Vicente de Cañete (Antigua Panamericana Sur); no se puede mover.",
    ojo: "La distancia por carretera siempre será mayor.",
  },
  cuadricula: {
    para: "Divide el Perú en cuadrículas 1:25 000 (cada hoja 1:50 000 de INGEMMET en 4; unos 190 km² cada una) para analizar y guardar por partes.",
    uso: "Toca una para analizarla. En el mapa: ✓ = ya analizada, ★ = guardada en una carpeta; el color del borde es su mejor clase.",
  },
  // ---------------------------------------------------------------- derechos
  restringidas: {
    para: "Dónde NO se puede o es difícil tener una concesión: áreas naturales protegidas (ANP de SERNANP) y sus zonas de amortiguamiento, propuestas de ANP, zonas arqueológicas, áreas de no admisión de petitorios (ANAP), defensa nacional, zonas urbanas, puertos y aeropuertos, proyectos especiales, reservas indígenas, Ramsar, ecosistemas frágiles, fajas marginales y las concesiones forestales vigentes (trama verde oscuro, catastro forestal de SERFOR).",
    uso: "Revísala ANTES de ir a campo. ⛔ No concesionable: ANP de uso indirecto (parques y santuarios nacionales), ANAP, zonas arqueológicas, defensa nacional. ⚠ Restringido: se puede pedir, pero con autorización u opinión previa (p. ej. compatibilidad de SERNANP en ANP de uso directo —reservas nacionales— y en zonas de amortiguamiento). Al analizar una cuadrícula, la app calcula qué % de ella y de cada zona favorable cae dentro.",
    ojo: "Información referencial de GEOCATMIN: los límites y la norma vigente se confirman con INGEMMET y SERNANP antes del petitorio.",
  },
  catastro: {
    para: "Las concesiones mineras otorgadas o en trámite: dice si el terreno ya tiene titular.",
    uso: "Revísala ANTES de ir a campo o de negociar: una zona A dentro de una concesión ajena no está disponible (habría que tratar con el titular).",
    ojo: "Información referencial; se confirma en INGEMMET.",
  },
  areas_libres: {
    para: "En VERDE, la tierra de TODO el Perú que hoy no tiene derecho minero (titulado, en trámite, extinguido sin publicar, canteras del Estado…), está fuera de toda área protegida o restringida y además sirve para una cantera. En CELESTE, lo mismo pero sobre un derecho minero EXTINGUIDO (gris en GEOCATMIN): ya no tiene titular, pero solo se puede pedir cuando INGEMMET publique su libre denunciabilidad. En ÍNDIGO, los derechos TITULADOS o EN TRÁMITE fuera de áreas protegidas y aptos para cantera: no son libres, pero se puede NEGOCIAR con el titular (compra, cesión, opción o contrato de explotación); canteras del Estado, bloqueados y lo que cae en áreas PROHIBIDAS quedan sin color. En TURQUESA, lo libre y apto dentro de un área RESTRINGIDA (ANP de uso directo, amortiguamiento, propuesta de ANP, faja marginal, concesión forestal, ecosistema frágil…): se puede pedir, pero para operar hace falta la opinión o autorización de SERNANP, ANA, SERFOR u otra autoridad. En VIOLETA, los derechos titulados o en trámite dentro de un área restringida (negociables, pero con ese mismo permiso). En ÁMBAR, lo que está libre en papel pero no sirve: chacras, zonas construidas, agua o bofedales (cobertura del suelo Sentinel-2 10 m), franja de carreteras (50 m nacional, 25 m departamental, 15 m vecinal), faja de ríos y lagunas (25–50 m) o a menos de 300 m de un centro poblado.",
    uso: "Para buscar dónde se podría pedir un petitorio: lo ideal es roca buena (zona A/B limpia: ver «Prioridad libre») en verde y cerca de la fábrica. Al analizar una cuadrícula se calcula el % libre exacto de ella y de cada zona favorable, con la lista de concesiones (titular, estado).",
    ojo: "Se consulta EN VIVO al catastro de INGEMMET (se actualiza a diario); los análisis guardados se vuelven a consultar cada 7 días o con «↻ Actualizar». Con el mapa muy alejado el borde es aproximado. Referencial: confirmar en GEOCATMIN antes del petitorio.",
  },
  catastro_nm: {
    para: "Solo las concesiones NO metálicas vigentes (tituladas o en trámite), en naranja: donde alguien ya pidió o explota arena, sílice, caliza, arcilla, agregados…",
    uso: "Es un indicio de dónde hay material no metálico de interés: si una no metálica cae sobre roca cuarzosa (zona A/B), es probable que sea arena silícea. Al analizar la cuadrícula, cada derecho trae «¿Qué extrae?»: material probable (por su nombre, titular o proyecto ambiental), la geología debajo y si hay señales de explotación (REINFO, certificación ambiental, pasivos).",
    ojo: "INGEMMET solo registra «no metálica», no el mineral: el material es una inferencia. Muchas concesiones son solo petitorios especulativos sin actividad.",
  },
  // ---------------------------------------------------------------- vistas satelitales de la cuadrícula

  s2_prioridad_libre: {
    para: "PRIORIDAD LIBRE = la geología silícea de interés (zonas A —depósitos de arena silícea— y B —arenisca cuarzosa o cuarcita— de la carta; la C «verificar» no entra) donde se cumplen LOS TRES filtros a la vez: NDVI bajo (sin vegetación o escasa, < P57) · anomalía ferruginosa baja (clases índigo, azul, celeste, < P30) · arcilla baja (< P30). Cada corte se ajusta con su histograma. MENOS las áreas PROHIBIDAS (parque o santuario nacional, zona arqueológica, defensa, ANAP, reserva indígena). Se pinta según lo que hay encima: VERDE = libre (se puede pedir) · AZUL = concesión titulada o en trámite (negociable) · TURQUESA = libre dentro de un área RESTRINGIDA (ANP de uso directo, amortiguamiento, propuesta de ANP, faja marginal, concesión forestal…: se puede pedir, pero operar requiere la opinión o autorización de SERNANP, ANA, SERFOR…) · VIOLETA = concesión dentro de un área restringida · AMARILLO = libre pero chacra, poblado, vía o río · CELESTE = derecho extinguido.",
    uso: "Es el mapa de «dónde ir»: lo verde se puede pedir; lo azul, negociar. Las hectáreas de cada color salen arriba en la pestaña Zonas y en cada zona; las zonas se ordenan por hectáreas libres.",
    ojo: "Los tres filtros son RELATIVOS a la cuadrícula (percentiles). Lo que Sentinel-2 no ve (vegetación densa, nubes, agua) no entra. Sin Sentinel-2 («Solo geología») se usa solo la geología. Las áreas libres son de la fecha de la consulta; confirmar en GEOCATMIN antes del petitorio.",
  },





  s2_prioridad_ndvi: {
    para: "PRIORIDAD GEOLOGÍA + NDVI = las unidades elegidas en «Unidades en la Prioridad» donde el NDVI es bajo (sin vegetación o escasa, bajo tu corte de NDVI, por percentil DENTRO de cada unidad), SIN descontar hierro ni arcilla, MENOS las áreas prohibidas. Mismos colores que la Prioridad libre: verde libre · azul concesión · turquesa/violeta con permiso · amarillo chacra, poblado, vía o río · celeste extinguido.",
    uso: "Muestra toda la roca elegida que aflora (sin vegetación), aunque tenga hierro o arcilla: sirve para ver dónde se puede muestrear y comparar con la Prioridad libre (la diferencia es lo que descartan el hierro y la arcilla).",
    ojo: "No descuenta hierro ni arcilla: no es «roca limpia». Necesita un análisis Sentinel-2 con NDVI (si es antiguo, «Nueva toma»).",
  },
  s2_ndvi: {
    para: "NDVI = (B8 − B4)/(B8 + B4): cuánta vegetación verde hay. Escala CONTINUA con el 100 % de los píxeles (sin corte ni histograma): pardo = sin vegetación (roca o suelo) → verde oscuro = vegetación densa. El color es la posición del píxel en la cuadrícula (0–100 %).",
    uso: "Lo pardo es donde se ve el terreno: ahí Sentinel-2 puede medir hierro y arcillas. Compárala con el BSI y bájale la transparencia sobre la foto RGB o SWIR.",
    ojo: "Relativa a la cuadrícula y a la fecha de la toma (en época de lluvias todo sale más verde). Solo quedan fuera las nubes y sus sombras.",
  },
  s2_bsi: {
    para: "BSI (índice de suelo desnudo) = ((B11 + B4) − (B8 + B2)) / ((B11 + B4) + (B8 + B2)). Escala CONTINUA con el 100 % de los píxeles: azul petróleo = cubierto o húmedo → BLANCO = suelo o roca desnuda.",
    uso: "Superponla a la Foto real (RGB 4-3-2) o a la Foto geológica (SWIR 12-11-2) y baja su transparencia: lo blanco continuo que sigue el rumbo de la formación es el afloramiento; los cortes en la continuidad son cobertura.",
    ojo: "Arena suelta, suelo arado, poblados y caminos también salen blancos: compara con la foto y con el NDVI.",
  },

  s2_ferruginosas: {
    para: "ANOMALÍAS FERRUGINOSAS = FÉRRICO + FERROSO. Férrico = B4/B2 + B4/B3 (Fe³⁺: hematita, goethita, limonita; lo rojizo-amarillento) y ferroso = B11/B8A (Fe²⁺: minerales oscuros, máficos, clorita, biotita); cada uno como percentil en la cuadrícula, sumados. En 10 CLASES fijas de igual número de píxeles: índigo = lo menos ferruginoso → granate = lo más.",
    uso: "Bájale la transparencia sobre la foto o sobre el BSI: un afloramiento blanco y continuo en las clases índigo, azul o celeste es el blanco ideal para arena de vidrio. Las 10 clases son fijas (deciles); el corte de su histograma decide cuántas pasan a la Prioridad libre (P30 = las tres primeras).",
    ojo: "Relativa a la cuadrícula: siempre hay un 10 % «más rojo», aunque toda sea limpia. Suelos rojizos, pátinas superficiales y arena muy clara del desierto (sube B11/B8A) también lo levantan.",
  },






  s2_arcillas: {
    para: "Cociente B11/B12 (arcillas, micas, sericita, sulfatos) en 10 CLASES fijas de igual número de píxeles: índigo = lo menos arcilloso → granate = lo más. La arcilla baja la calidad y obliga a lavar la arena.",
    uso: "A la Prioridad libre pasan las clases bajo tu corte (P30 = índigo, azul, celeste). Ajusta el corte con el histograma (botón junto a la capa).",
    ojo: "Relativo a la cuadrícula. La vegetación seca y algunos suelos también suben B11/B12: compárala con la Foto real.",
  },
  s2_natural: {
    para: "El terreno como lo verías desde un avión, en la toma más despejada sobre la cuadrícula de los últimos 18 meses (fecha, hora y % de nubes en la pestaña de satélite).",
    uso: "Planifica la visita: accesos, trochas, canteras existentes, poblados, cultivos y quebradas.",
  },
  s2_swir: {
    para: "La combinación clásica de los geólogos (bandas 12-11-2): cada tipo de roca toma un tono distinto.",
    uso: "Las cuarcitas y areniscas claras resaltan muy brillantes: ayuda a ver el límite REAL del afloramiento, que puede diferir del mapa geológico.",
  },
};

/** Orden de la guía completa: las 3 preguntas de la prospección (igual que el panel de capas). */
export const GUIA_PASOS: { titulo: string; ids: string[] }[] = [
  { titulo: "1 · ¿Dónde hay roca silícea?", ids: ["geo50_si", "geo100_si", "resultados", "geo50"] },
  { titulo: "2 · ¿Se puede pedir?", ids: ["areas_libres", "restringidas", "catastro", "catastro_nm", "comunidades"] },
  { titulo: "⭐ Resultado", ids: ["s2_prioridad_libre", "s2_prioridad_ndvi"] },
  { titulo: "3 · ¿Se ve limpia? (satélite)", ids: ["s2_ndvi", "s2_bsi", "s2_ferruginosas", "s2_arcillas", "s2_natural", "s2_swir"] },
  { titulo: "📍 Referencia", ids: ["cuadricula", "fabrica"] },
];
