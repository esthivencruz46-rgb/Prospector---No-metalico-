"""FIGURAS Y TABLAS DE LOS DOCUMENTOS DE LA BIBLIOTECA (24/12/2026, pedido del usuario: «si estás analizando boletines,
revistas, artículos, tesis, mínimo que también guardes información como imágenes y tablas que me puedan servir en el
informe PDF»).

Busca en cada página las LEYENDAS («Foto 12: Afloramiento de areniscas…», «Figura 3.4 Cantera…», «Tabla 21 Análisis
químico…», «Cuadro N.º 5…», «Lámina IV…») y se queda con las que tratan de una materia prima del usuario (sílice, caliza,
dolomita, feldespatos: palabras de la leyenda y del texto vecino; las tablas además deben traer óxidos, DRX o
granulometría) y no de minería metálica. Recorta:
  · FIGURA: la imagen de la página más cercana a la leyenda (≥ 4 % de la página); en páginas escaneadas o sin imagen
    cercana, la página entera.
  · TABLA: con capa de texto, desde la leyenda hacia abajo los bloques de la tabla (cifras, filas cortas) hasta un
    párrafo de prosa u otra leyenda; si la tabla es una imagen, la imagen más cercana; escaneada: la página entera.
Ubica cada una con los lugares que nombra la leyenda o el texto vecino (nomenclátor datos/toponimos.sqlite dentro del
área del documento, como lugares_boletines.py, o coordenadas UTM escritas) y anota las unidades geológicas nombradas.
Año del documento = biblioteca.anio o, si no lo tiene, el del índice de INGEMMET (fuentes.anio_indice; en el informe
manda el más reciente).
Salida: datos/figuras_biblioteca.json + datos/figuras_boletines/*.jpg (≤ 1400 px, JPEG 68).
Uso (desde backend/):  python scripts/ubicaciones/figuras_boletines.py [--contar | --separar | --anios]
  --anios = solo completa el año de las figuras ya extraídas que no lo tienen (sin volver a recortar)."""
import io
import json
import math
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import biblioteca as b  # noqa: E402
import evidencia_bib as ev  # noqa: E402
import fitz  # noqa: E402
import lugares_boletines as lb  # noqa: E402
from PIL import Image  # noqa: E402
from pyproj import Transformer  # noqa: E402
from shapely.geometry import Point  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

SALIDA = AQUI / "datos" / "figuras_biblioteca.json"
CARPETA = AQUI / "datos" / "figuras_boletines"
OTRAS = AQUI / "datos" / "figuras_boletines_otras"           # no usables por ninguna cuadrícula (gitignore)
LADO = 1150

RE_LEY = re.compile(r"(?im)^[ \t>*_#|]*((fotograf[ií]as?|fotos?|figuras?|fig\.|l[aá]minas?|tablas?|cuadros?)"
                    r"\s*(?:n[°º.o]*\s*)?([0-9IVXL]{1,5}(?:[.\-][0-9]{1,3}){0,2}[a-z]?)\b\s*[:.\-–—]?\s*([^\n]{6,220}))")
RE_INDICE = re.compile(r"relaci[oó]n de (mapas|figuras|fotos|fotograf|tablas|cuadros|ilustraciones|l[aá]minas)|"
                       r"[íi]ndice de (figuras|fotos|fotograf|tablas|cuadros|ilustraciones|l[aá]minas)|lista de (figuras|tablas|cuadros)", re.I)
RE_VER = re.compile(r"\b(ver|véase|vease|en la|de la|según la|segun la|y)\s*$", re.I)
TEMAS = {
    "arena_silicea": re.compile(r"silice|silicea|sio2|cuarcit|areniscas? cuarzos|arenas? (?:cuarzos|silice|blanc|eolic)|vidrio|cuarzoarenit"),
    "caliza": re.compile(r"caliz|calcare|travertin|carbonato de calcio|caco3|\bcao\b|marmol"),
    "dolomita": re.compile(r"dolom|marmol|\bmgo\b|magnesi"),
    "feldespato_k": re.compile(r"feldesp|pegmatit|sienit|aplit|ortosa|microclin|\bk2o\b|leucogranit"),
    "feldespato_na": re.compile(r"feldesp|pegmatit|albit|nefelin|sienita nefelin|\bna2o\b|trondhj|plagiogranit"),
}
RE_TABLA_DATO = re.compile(r"sio2|fe2o3|al2o3|\bcao\b|\bmgo\b|\bk2o\b|na2o|caco3|difracci|\bdrx\b|granulometr|"
                           r"malla|tamiz|ley(es)? de|analisis quimic|composicion quimic|resultados? de(l)? (analisis|laboratorio)")
RE_METAL = re.compile(r"\b(au|cu|ag|pb|zn|mo|sb|w)\b\s*(?:[,;/y-]\s*\b(au|cu|ag|pb|zn|mo)\b)|oro|plata|cobre|plomo|zinc|"
                      r"mineraliz|filon|veta|hidroterm|porfido de cobre|skarn")
RE_OTRA = re.compile(r"arcilla|puzolan|yeso|baritin|bentonit|caolin|diatomit|\bsal\b|salmuera|carbon|turba|pizarra para|"
                     r"pomez|bauxit|ignimbrit|sillar|talco|\bocres?\b|zeolit|fosfat|perlit|"
                     r"fosil|\bsp\.|ammonit|foraminifer|bivalv|gasteropod|braquiopod|microfosil|paleontolog")
RE_FOTO = re.compile(r"vista|afloramient|cantera|panoram|detalle|muestra|frente|labor|estrato|banco|contacto|niveles|"
                     r"secuencia|dunas?|deposito|textura|microfotograf|fotomicrograf|seccion delgada|lamina delgada")
RE_MAPA = re.compile(r"\bmapa|\bplano\b|ubicaci[oó]n|localizaci[oó]n|acceso")
RE_COLUMNA = re.compile(r"columna|estratigr")
RE_GRAF = re.compile(r"diagrama|grafic|histograma|curva|ternario|difractograma|espectro")
# mapas y gráficos aunque la leyenda diga «Figura» y no «Mapa» («Figura 2. Geología del sector…», «Susceptibilidad por
# movimientos en masa…», «Clasificación de pureza de las calizas», «Perfiles de los elementos traza…»): no son fotos
RE_MAPA2 = re.compile(r"susceptib|zonificac|inventario de|cartograf|\bdistribuci|bloques? geologic|google earth|"
                      r"imagen(?:es)? (?:satelital|de satelite)|ortofoto|"
                      r"^[^a-z]*(?:fig\w*|lamina)\W*(?:n\W*)?[\d.\s]*\W*"
                      r"(?:geologia|unidades (?:geologicas|litoestratigraficas))\b")
RE_GRAF2 = re.compile(r"clasificaci|temporalidad|geocronolog|elementos (?:traza|mayores|menores)|tierras raras|normaliz|"
                      r"\bcorrelacion\b|esquema|croquis|\bperfil|seccion (?:geologica|estructural|transversal|esquematica)|"
                      r"corte (?:geologico|esquematico)|\bmodelos?\b|"
                      # estadísticas y mercado («Principales países proveedores de mármol, año 2006»)
                      r"\bpaises\b|proveedor|exportac|importac|estadistic|\bmercado|\bprecios?\b|"
                      r"produccion (?:mundial|nacional)|\bconsumo\b|\bdemanda\b")
RE_INDICE_LINEA = re.compile(r"(?:\.\s?){6,}\s*\d{1,4}\b|…{2,}\s*\d{1,4}\b")   # entrada de un índice de figuras («……… 96»)

# FOTOS DE LOS ESTUDIOS LOCALES (02/01/2027, pedido del usuario: «no me muestras imágenes de las zonas locales; quiero que
# también muestres»). Además de las leyendas que nombran la materia prima, se sacan las fotos de la página de una mención
# de la lectura por palabras (lectura_palabras.json) o de una contigua cuya leyenda nombra la UNIDAD o el LUGAR de esa
# mención; scripts/ranking_local.py las une a sus puntos con `encaja` y las que une se publican (`separar`).
MENCIONES = AQUI / "datos" / "lectura_palabras.json"
ENLACES = AQUI / "datos" / "ranking_local.json"
MATERIA_APP = {"silice": "arena_silicea", "caliza": "caliza", "dolomita": "dolomita",
               "feldespato_k": "feldespato_k", "feldespato_na": "feldespato_na"}
# rocas que nombra una leyenda y las de cada materia prima: una foto unida por la unidad o el lugar no puede mostrar solo
# rocas de otra clase («calizas de la Fm. Chimú» no es una foto de las areniscas de la Fm. Chimú)
RE_ROCA = re.compile(r"caliz|calcare|dolom|marmol|travertin|arenisc|cuarcit|cuarzoarenit|\barenas?\b|duna|eolic|lutit|limolit|"
                     r"limoarcillit|lodolit|pizarr|esquist|filit|gneis|andesit|basalt|dacit|riolit|\btob[ao]s?\b|piroclast|"
                     r"brecha|conglomer|granit|granodiorit|diorit|tonalit|gabro|monzonit|monzogranit|sienit|sienogranit|"
                     r"pegmatit|aplit|granofelsit|intrusiv|pluton|\bmargas?\b|\byesos?\b|grauvac|volcanic|\blavas?\b|"
                     r"aluvi|coluvi|deluvi|proluvi|fluvioglac|morren|\bgravas?\b|bolones|\blimos?\b")
FAMILIA = {
    "arena_silicea": re.compile(r"arenisc|cuarcit|cuarzoarenit|\barenas?\b|duna|eolic|silice|silicea|cuarzos"),
    "caliza": re.compile(r"caliz|calcare|marmol|travertin|carbonat|dolom"),
    "dolomita": re.compile(r"dolom|caliz|calcare|marmol|carbonat|magnesi"),
    "feldespato_k": re.compile(r"feldesp|pegmatit|sienit|aplit|granit|sienogranit|monzogranit|granofelsit|ortosa|microclin|"
                               r"intrusiv|pluton"),
    "feldespato_na": re.compile(r"feldesp|pegmatit|albit|nefelin|sienit|aplit|tonalit|trondhj|plagiogranit|granit|intrusiv|"
                                r"pluton"),
}
# por el lugar solo cuenta una leyenda de geología, y nunca una de daños o de obras (informes de peligros geológicos).
# Palabras enteras desde el inicio: «unidad» no vale dentro de «comunidad», ni «formación» dentro de «información»,
# ni «secuencia» dentro de «consecuencia».
RE_GEO = re.compile(r"\bafloramient|\baflora|\brocas?\b|\bestrat(?!eg)|\bcapas?\b|\bbancos?\b|\bcantera|\bcerros?\b|\bladera|"
                    r"\btalud|\bescarpe|\bbloques?\b|\bdeposit|\bdunas?\b|\barenas?\b|\bsecuencia|\bcontacto|\bformacion|"
                    r"\bgrupo\b|\bunidad|\blitolog|\bmuestras?\b|\bmacizo|\bpliegue|\bfallas?\b|\bintrusiv|\bpluton|"
                    r"\bdiques?\b|\bpanoram|\bniveles\b")
RE_DANO = re.compile(r"vivienda|\bcasas?\b|colegio|escuela|iglesia|puente|\bcanal|reservorio|bocatoma|\bdanos?\b|colaps|"
                     r"agriet|afectad|poblador|taller|reunion|brigada|personal de|equipo de|tuberia|\bpostes?\b|\blosas?\b|"
                     r"\bmuros?\b|huaico|inundac|desborde|\baa\.?\s?hh\b|asentamientos? humanos?|urbanizaci|campamento|"
                     r"relave|\bpad\b|desmonte|botadero|concentradora")
# una leyenda de daños solo es foto de la roca si describe el afloramiento («vivienda afectada… sobre calizas» no)
RE_AFLORA = re.compile(r"\bafloramient|\baflora|\bestrat(?!eg)|\bsecuencia|\bcantera|\bbancos?\b|\bcapas?\b|\bniveles\b|"
                       r"\bmacizo|\bescarpe|\btalud")
RE_MICRO = re.compile(r"microfotograf|fotomicrograf|secci[oó]n(?:es)? delgada|l[aá]mina(?:s)? delgada|\bnicoles|\bxpl\b|\bppl\b|"
                      r"luz (?:polarizada|paralela|transmitida)|\baumento")
# una fotomicrografía sola no es una imagen del lugar; sí la lámina que además trae la vista del afloramiento
RE_VISTA = re.compile(r"afloramient|\bvista|panoram|cantera|\bcerros?\b|ladera|muestra de mano")
# tampoco: fotos tomadas de internet o de otro país, ni las de fósiles («calizas fosilíferas» sí es la roca)
RE_NO_FOTO = re.compile(r"https?:|www\.|\.com\b|\bespana\b|\bmexico\b|estados unidos|\bchina\b|\bindia\b|turquia|\bitalia\b|"
                        r"alemania|francia|canada|australia|fosil(?!ifer)|microfosil|ammonit|foraminifer|bivalv|"
                        r"gasteropod|braquiopod|palinomorf|paleontolog|\bsp\.")


def claves_unidad(nombre: str) -> set[str]:
    """Nombres propios de la unidad para buscarlos en una leyenda: sus partes, su grupo o sus formaciones y el tipo de
    depósito («dep:eolic»). «Grupo Goyllarisquizga - Formación Chimú» → {chimu, goyllarisquizga}."""
    import lectura_materias as lm
    ks = set(lm.claves_partes(nombre))
    k = lm.clave_unidad(nombre)
    if k:
        ks.add(k)
    for g, fms in ev.GRUPOS.items():
        if ks & fms:
            ks.add(g)
        elif g in ks:
            ks |= fms
    d = ev.tipo_deposito(nombre)
    if d:
        ks.add("dep:" + d)
    return {x for x in ks if len(x) >= 4}


def nombra_unidad(pl: str, clave: str) -> bool:
    """¿La leyenda (texto plano) nombra la unidad? Los nombres que también son palabras o lugares comunes («Santa»,
    «Inca») solo con «Formación», «Grupo», «Plutón»…; el depósito por su tipo («depósitos eólicos»)."""
    import lectura_materias as lm
    if clave.startswith("dep:"):
        return re.search(r"\bdeposit\w*\s+(?:\w+\s+){0,2}" + re.escape(clave[4:]), pl) is not None
    if lm.exige_prefijo(clave):
        # «\b»: «Comunidad Santa Rosa» no es la «Unidad Santa»
        return re.search(r"\b" + lm.PREFIJO + r"\s+(?:de\s+(?:la\s+|los\s+|las\s+)?)?" + re.escape(clave) + r"\b",
                         pl) is not None
    return re.search(r"\b" + re.escape(clave) + r"\b", pl) is not None


def anio_doc(c, cod: str):
    """Año del documento: biblioteca.anio y, si no lo halla, el del índice de INGEMMET (fuentes.anio_indice)."""
    a = b.anio(c, cod)
    if a:
        return a
    try:
        import fuentes
        return fuentes.anio_indice(cod)
    except Exception:  # noqa: BLE001
        return None


def completar_anios() -> int:
    """Pone el año a las figuras ya extraídas que no lo tienen (sin volver a recortar ni a separar)."""
    d = json.loads(SALIDA.read_text(encoding="utf-8"))
    c = sqlite3.connect(b.DB)
    n = 0
    try:
        for f in d["figuras"]:
            if not f.get("anio"):
                a = anio_doc(c, f["codigo"])
                if a:
                    f["anio"], n = a, n + 1
    finally:
        c.close()
    if n:
        SALIDA.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    print(f"año completado en {n} figuras · siguen sin año {sum(1 for f in d['figuras'] if not f.get('anio'))}")
    return n


def no_es_foto(pl: str) -> bool:
    """La leyenda (texto plano) no es una foto del lugar: mapa, gráfico o esquema (aunque diga «Figura»), imagen de
    satélite, foto de internet o de otro país, fósiles o una fotomicrografía sin la vista del afloramiento."""
    return bool(RE_NO_FOTO.search(pl) or RE_MAPA2.search(pl) or RE_GRAF2.search(pl)
                or (RE_MICRO.search(pl) and not RE_VISTA.search(pl)))


def encaja(pl: str, mat: str, claves, lugar: str | None) -> str | None:
    """Cómo se une una leyenda (texto plano) a una mención de la materia prima `mat`, con las claves de su unidad y su
    lugar: «roca» (nombra la roca de la materia prima), «unidad» o «lugar»; None si no. Nunca si no es una foto del
    lugar (`no_es_foto`). Por la unidad o el lugar: sin daños ni obras y sin nombrar solo rocas de otra clase (ni solo
    depósitos cuaternarios); por el lugar, además, con alguna palabra de geología."""
    if no_es_foto(pl):
        return None
    dano = RE_DANO.search(pl)
    if TEMAS[mat].search(pl):
        return None if dano and not RE_AFLORA.search(pl) else "roca"
    if dano or (RE_ROCA.search(pl) and not FAMILIA[mat].search(pl)):
        return None
    if any(nombra_unidad(pl, k) for k in claves):
        return "unidad"
    if lugar and len(lugar) >= 4 and not lugar.startswith("utm") and RE_GEO.search(pl) \
            and re.search(r"\b" + re.escape(lugar) + r"\b", pl):
        return "lugar"
    return None


def menciones_cercanas() -> dict:
    """(archivo, página) → {(materia, claves de la unidad, lugar)} de las menciones de la lectura por palabras en esa
    página o en una contigua (sin las de minería metálica ni las descartadas)."""
    try:
        hall = json.loads(MENCIONES.read_text(encoding="utf-8"))["hallazgos"]
    except (OSError, ValueError, KeyError):
        return {}
    out: dict = defaultdict(set)
    cache: dict = {}
    for h in hall:
        mat = MATERIA_APP.get(h.get("materia"))
        if not mat or h.get("nivel") not in ("alta", "media", "baja") or h.get("metalico") or not h.get("archivo"):
            continue
        host = h.get("host") or ""
        if host not in cache:
            cache[host] = tuple(sorted(claves_unidad(host))) if host else ()
        lugar = ((h.get("sitio") or {}).get("n") or "").lower()
        for dp in (-1, 0, 1):
            out[(h["archivo"], int(h["pagina"]) + dp)].add((mat, cache[host], lugar))
    return out


def mats_ley(pl: str) -> bool:
    """¿La leyenda nombra la materia prima (no solo la arcilla/fósil vecino)?"""
    return any(TEMAS[m].search(pl) for m in ("arena_silicea", "caliza", "dolomita", "feldespato_k", "feldespato_na"))


def tipo_de(clase: str, ley: str) -> str:
    if clase.startswith(("tabla", "cuadro")):
        return "tabla"
    if clase.startswith(("foto",)):
        return "foto"
    if RE_COLUMNA.search(ley):
        return "columna"
    if RE_GRAF.search(ley) or RE_GRAF2.search(ley):
        return "grafico"
    if RE_MAPA.search(ley) or RE_MAPA2.search(ley):
        return "mapa"
    if RE_FOTO.search(ley):
        return "foto"
    return "figura"


def leyendas(texto: str):
    """(inicio, fin, clase, número, leyenda completa) de las leyendas de la página; une la línea siguiente si la leyenda
    sigue (no termina en punto y la otra línea empieza en minúscula o es corta)."""
    out = []
    for m in RE_LEY.finditer(texto):
        if RE_VER.search(texto[max(0, m.start() - 12):m.start()]) or RE_INDICE_LINEA.search(m.group(1)):
            continue
        ley = m.group(1).strip()
        fin = m.end()
        sig = texto[fin + 1: fin + 160].split("\n", 1)[0].strip()
        if sig and not ley.rstrip().endswith(".") and (sig[:1].islower() or len(sig) < 70) and not RE_LEY.match(sig):
            ley = f"{ley} {sig}"
            fin += 1 + len(sig)
        out.append((m.start(), fin, m.group(2).lower(), m.group(3), re.sub(r"\s+", " ", ley)[:300]))
    return out


def _escala(r: fitz.Rect) -> float:
    return min(3.0, LADO / max(r.width, r.height, 1))


def _png(pg, clip) -> Image.Image:
    pix = pg.get_pixmap(matrix=fitz.Matrix(_escala(clip), _escala(clip)), clip=clip)
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def _rect_leyenda(pg, ley: str):
    for n in (40, 24, 14):
        frag = re.sub(r"\s+", " ", ley[:n]).strip()
        hits = pg.search_for(frag) if len(frag) >= 8 else []
        if hits:
            return hits[0]
    return None


def recorte(pg, ley: str, tipo: str, escaneada: bool):
    """(imagen, cómo): recorte de la figura/tabla de la leyenda o la página entera."""
    area = pg.rect.width * pg.rect.height
    if escaneada:
        return _png(pg, pg.rect), "página escaneada completa"
    rl = _rect_leyenda(pg, ley)
    imgs = [fitz.Rect(i["bbox"]) & pg.rect for i in pg.get_image_info()]
    imgs = [r for r in imgs if r.width * r.height >= 0.04 * area]
    if tipo == "tabla" and rl is not None:
        bloques = [(fitz.Rect(x[:4]), x[4]) for x in pg.get_text("blocks") if x[6] == 0]
        bloques.sort(key=lambda x: (x[0].y0, x[0].x0))
        caja = fitz.Rect(rl)
        n = 0
        for r, t in bloques:
            if r.y0 < rl.y1 - 2:
                continue
            tt = t.strip()
            dig = sum(ch.isdigit() for ch in tt) / max(1, len(tt))
            if RE_LEY.match(tt) and n:
                break
            if len(tt) > 260 and dig < 0.06:
                break                                      # párrafo de prosa: terminó la tabla
            caja |= r
            n += 1
        if n >= 2 and caja.height > 40:
            caja = fitz.Rect(pg.rect.x0 + 20, caja.y0 - 4, pg.rect.x1 - 20, min(caja.y1 + 6, pg.rect.y1))
            return _png(pg, caja), "tabla (capa de texto)"
    if imgs:
        if rl is not None:
            r = min(imgs, key=lambda r: min(abs(r.y1 - rl.y0), abs(r.y0 - rl.y1)) if not r.intersects(rl) else 0)
        else:
            r = max(imgs, key=lambda r: r.width * r.height)
        caja = fitz.Rect(r)
        if rl is not None and abs(r.y1 - rl.y0) < 60 or (rl is not None and abs(r.y0 - rl.y1) < 60):
            caja |= rl                                     # la leyenda pegada a la figura va en el recorte
        return _png(pg, caja), "imagen de la página"
    return _png(pg, pg.rect), "página completa"


def main() -> None:
    contar = "--contar" in sys.argv
    t0 = time.time()
    topo = sqlite3.connect(lb.TOPO)
    lugares = defaultdict(list)
    for nom, clave, tipo, fuente, lat, lon in topo.execute("SELECT nombre, clave, tipo, fuente, lat, lon FROM lugares"):
        if len(clave) >= 4:
            lugares[clave].append((nom, tipo, fuente, lat, lon))
    c = sqlite3.connect(b.DB)
    bols = {r[0]: r[1] for r in c.execute("SELECT archivo, codigo FROM boletines WHERE codigo IS NOT NULL")}
    cob = {k: unary_union(v) for k, v in ev.coberturas().items() if k in bols.values()}
    area = {k: v.buffer(0.1) for k, v in cob.items()}
    zona = {k: int((v.centroid.x + 180) // 6) + 1 for k, v in cob.items()}
    utm = {z: Transformer.from_crs(f"EPSG:327{z}", "EPSG:4326", always_xy=True) for z in set(zona.values())}

    def ubicar(cod, texto):
        """Lugares (nombre, lat, lon, celda) nombrados en el texto, dentro del área del documento."""
        out = []
        if cod not in area:
            return out
        for m in lb.RE_TOPO.finditer(texto):
            pref, nom = m.group(1).lower(), m.group(2).strip()
            clave = lb.plano(nom)
            if len(clave) < 4 or clave.split()[0] in lb.NO_NOMBRE:
                continue
            if lb.RE_ACCESO.search(lb.plano(texto[max(0, m.start() - 60):m.start()])):
                continue
            cands = [x for x in lugares.get(clave, []) if area[cod].contains(Point(x[4], x[3]))]
            quiere = lb.TIPOS.get(pref)
            if quiere:
                del_tipo = [x for x in cands if x[1] in quiere]
                cands = del_tipo or ([] if quiere is lb.AGUA else cands)
            if not cands:
                continue
            la, lo = sum(x[3] for x in cands) / len(cands), sum(x[4] for x in cands) / len(cands)
            if max(math.hypot((x[3] - la) * 111, (x[4] - lo) * 111 * math.cos(math.radians(la))) for x in cands) > 6:
                continue
            out.append({"nombre": f"{pref.capitalize()} {nom}", "lat": round(la, 5), "lon": round(lo, 5), "celda": lb.celda(la, lo)})
        for m in lb.RE_UTM.finditer(texto):
            e, n = float(re.sub(r"\s", "", m.group(1))), float(re.sub(r"\s", "", m.group(2)))
            lo, la = utm[zona[cod]].transform(e, n)
            if area[cod].contains(Point(lo, la)):
                out.append({"nombre": f"E {int(e)} · N {int(n)}", "lat": round(la, 5), "lon": round(lo, 5), "celda": lb.celda(la, lo)})
        vistos, uniq = set(), []
        for x in out:
            if x["celda"] and (x["nombre"], x["celda"]) not in vistos:
                vistos.add((x["nombre"], x["celda"]))
                uniq.append(x)
        return uniq[:8]

    cercanas = menciones_cercanas()
    cand = []
    for archivo, pag, texto, origen in c.execute("SELECT archivo, pagina, texto, origen FROM paginas"):
        cod = bols.get(archivo)
        if not cod or RE_INDICE.search(texto[:1500]):
            continue
        leys = leyendas(texto)
        if len(leys) >= 7:
            continue                                         # índice de figuras/tablas sin título reconocible
        for ini, fin, clase, num, ley in leys:
            pl = lb.plano(ley)
            contexto = lb.plano(texto[max(0, ini - 700): fin + 900])
            if RE_METAL.search(pl):
                continue
            tipo = tipo_de(clase, pl)
            if tipo == "tabla" and not RE_TABLA_DATO.search(pl + " " + lb.plano(texto[fin: fin + 1500])):
                continue
            mats = [m for m, rx in TEMAS.items() if rx.search(pl)]
            if not mats and tipo == "tabla" and not RE_OTRA.search(pl):
                debajo = lb.plano(texto[fin: fin + 900])           # la tabla misma (encabezados y nombres de muestra)
                mats = [m for m, rx in TEMAS.items() if rx.search(debajo)]
            if not mats and tipo in ("foto", "figura"):
                # foto de la página de una mención de un estudio local (o de una contigua) que nombra su unidad o su lugar
                mats = sorted({m for m, claves, lugar in cercanas.get((archivo, pag), ()) if encaja(pl, m, claves, lugar)})
            if not mats or (RE_OTRA.search(pl) and not mats_ley(pl)):
                continue
            cand.append((archivo, cod, pag, origen, ini, fin, clase, num, ley, tipo, mats, texto))
    print(f"{len(cand)} leyendas candidatas en {len({x[0] for x in cand})} documentos ({time.time() - t0:.0f} s)")
    print("por tipo:", Counter(x[9] for x in cand))
    print("por materia:", Counter(m for x in cand for m in x[10]))
    if contar:
        for x in cand[:: max(1, len(cand) // 25)]:
            print(f"  {x[1]:6} p{x[2]:<4} {x[9]:8} {x[8][:110]}")
        return
    CARPETA.mkdir(exist_ok=True)
    for viejo in CARPETA.glob("*.jpg"):
        viejo.unlink()
    out, vistos = [], set()
    docs: dict = {}
    for archivo, cod, pag, origen, ini, fin, clase, num, ley, tipo, mats, texto in cand:
        k = (archivo, pag, clase[:3], num)
        if k in vistos:
            continue
        vistos.add(k)
        if archivo not in docs:
            pdf = b.ruta_pdf(archivo)
            docs.clear()
            docs[archivo] = fitz.open(pdf) if pdf else None
        doc = docs[archivo]
        if doc is None or pag > doc.page_count:
            continue
        pg = doc[pag - 1]
        escaneada = origen == "ocr"
        try:
            img, como = recorte(pg, ley, tipo, escaneada)
        except Exception as e:  # noqa: BLE001
            print("no se pudo recortar", archivo, pag, e)
            continue
        if img.width < 120 or img.height < 80:
            continue
        nombre = f"{cod}_p{pag}_{re.sub(r'[^0-9A-Za-z]', '', clase[:4] + num)}.jpg"
        img.thumbnail((LADO, LADO))
        img.save(CARPETA / nombre, "JPEG", quality=62, optimize=True)
        tp = lb.plano(texto)
        vecino = texto[max(0, ini - 700): fin + 900]
        lug = ubicar(cod, ley) or ubicar(cod, vecino)
        out.append({"codigo": cod, "anio": anio_doc(c, cod), "archivo": archivo, "pagina": pag, "tipo": tipo,
                    "titulo": ley, "materias": mats, "lugares": lug, "lugar_en": "leyenda" if ubicar(cod, ley) else ("texto" if lug else None),
                    "unidades": lb.unidades_en(lb.plano(ley + " " + vecino)), "ocr": origen != "texto",
                    "recorte": como, "imagen": nombre, "ancho": img.width, "alto": img.height})
    SALIDA.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"), "figuras": out}, ensure_ascii=False),
                      encoding="utf-8")
    separar(out)
    peso = sum(p.stat().st_size for p in CARPETA.glob("*.jpg")) / 1e6
    print(f"{len(out)} figuras/tablas · {peso:.1f} MB · con lugar {sum(1 for x in out if x['lugares'])} · "
          f"por tipo {dict(Counter(x['tipo'] for x in out))} · {time.time() - t0:.0f} s")


def vinculadas() -> set[str]:
    """Imágenes que el ranking por estudios locales (ranking_local.json) une a sus menciones: se publican aunque no tengan
    lugar propio (el punto de la mención les da la ubicación)."""
    try:
        d = json.loads(ENLACES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    out: set[str] = set()
    for m in (d.get("materias") or {}).values():
        for c in m.get("celdas") or []:
            out.update(c.get("fotos") or [])
            for lista in ("evidencias", "antecedentes", "puntos"):
                for e in c.get(lista) or []:
                    out.update(e.get("fotos") or [])
    return out


def separar(out: list[dict]) -> None:
    """Deja en CARPETA (se sube a Render) solo las figuras que alguna cuadrícula puede usar: con lugar ubicado, con
    unidad nombrada en un documento LOCAL (los regionales exigen el lugar, ver evidencia_bib.figuras) o unidas a una
    mención del ranking por estudios locales. Las demás van a OTRAS (gitignore): no se muestran en ninguna cuadrícula y
    pesaban ~110 MB. La llaman este script y, después de unir las fotos a sus puntos, scripts/ranking_local.py."""
    import shutil
    import evidencia_bib as ev
    import localidad
    cob = ev.coberturas()
    enl = vinculadas()
    OTRAS.mkdir(parents=True, exist_ok=True)
    for f in out:
        usable = bool(f.get("lugares")) or f["imagen"] in enl or bool(f.get("unidades") and f["codigo"] in cob
                                                                       and not localidad.es_amplio(f["codigo"], cob[f["codigo"]]))
        f["publicada"] = usable
        de, a = (OTRAS, CARPETA) if usable else (CARPETA, OTRAS)
        if (de / f["imagen"]).exists():
            shutil.move(str(de / f["imagen"]), str(a / f["imagen"]))
    SALIDA.write_text(json.dumps({"actualizado": time.strftime("%Y-%m-%d %H:%M"), "figuras": out}, ensure_ascii=False),
                      encoding="utf-8")
    print(f"publicadas {sum(f['publicada'] for f in out)} · solo en esta PC {sum(not f['publicada'] for f in out)}")


if __name__ == "__main__":
    if "--separar" in sys.argv:
        separar(json.loads(SALIDA.read_text(encoding="utf-8"))["figuras"])
        raise SystemExit
    if "--anios" in sys.argv:
        completar_anios()
        raise SystemExit
    main()
