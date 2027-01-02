"""RANKING POR ESTUDIOS LOCALES (31/12/2026, pedido del usuario: «ME interesa primero la parte local, haz el ranking en
base a la parte local»): cada mención de la búsqueda por palabras clave (scripts/lectura_palabras.py: documentos a
<= 300 km de la planta) se ubica en su cuadrícula 1:25 000 y las cuadrículas se ordenan por lo que DICEN los estudios
de ese lugar. La carta geológica solo desempata.

Uso (desde backend/, después de scripts/lectura_palabras.py):  python scripts/ranking_local.py
  → datos/ranking_local.json  (se sube; GET /ranking/local?materia=…, panel «Estudios locales» del ranking)

Ubicación de cada mención (nivel alta, media o baja; la mineralización metálica no cuenta):
  1. lugar nombrado (nomenclátor o coordenadas UTM escritas) en la MISMA oración o párrafo → ese punto   certeza alta
  2. informe técnico (estudia un sector de unos 5 km) sin lugar → su punto de estudio                   certeza alta
  3. carta local (Serie L 1:50 000, Serie A, estudios locales; <= 13 000 km², casi toda a <= 300 km) que nombra
     la unidad → las cuadrículas del área del documento donde aflora esa unidad según la carta 1:50 000 (la
     1:100 000 si la 1:50 000 no la tiene)                                                                certeza media
     (baja si la unidad aflora en más de MAX_CELDAS_UNIDAD cuadrículas del área: el texto no dice dónde)
  4. lugar nombrado solo en otra parte de la MISMA página (el anterior; en documentos regionales, solo si el párrafo
     habla de un sitio concreto: ocurrencia, cantera, afloramiento…) → ese punto                        certeza media
  5. sin lugar ni unidad ubicable (boletines regionales y nacionales que hablan en general) → no entra.
  Si la mención nombra su unidad y la carta NO la muestra cerca del lugar (<= 3 km) o del punto del informe
  (<= 5 km), la certeza baja un paso. Nivel efectivo = nivel de la lectura, un paso menos si la certeza es baja.
EL MÁS MODERNO MANDA EN EL MISMO LUGAR (regla del usuario, 24/12/2026): dos documentos de años distintos que
nombran el mismo lugar (misma localidad o puntos a <= 2 km): vale el más reciente; el anterior queda como antecedente.
Orden (lo arma ranking.local() al pedirlo, con los datos de la carta y la ruta al día): nivel efectivo → química
citada (que cumple) → certeza → documentos distintos que la describen alta o media → lectura de la carta → km por
carretera. Lectura automática del texto: verificar cada cita en su PDF y página.
PUNTOS (31/12/2026, pedido del usuario: «precisión: coordenadas de donde se tiene la información local, no solo un
cuadradito, aunque no coincida con la geología 50K»): cada mención con punto guarda la unidad que muestra la carta EN
ese punto («carta», 1:50 000 o, sin polígono 1:50 000, 1:100 000) y si coincide con la que nombra el documento
(«coincide»: punto · cerca · no · sin_carta); la que no coincide NO se descarta. Cada cuadrícula lleva además «puntos»
= todas sus menciones con coordenadas (sin la cita), para el informe PDF.
FOTOS (02/01/2027, pedido del usuario: «no me muestras imágenes de las zonas locales; quiero que también muestres»): cada
mención lleva «fotos» = las fotos y figuras del MISMO documento, en su página o en una contigua, cuya leyenda nombra la roca
de la materia prima, su unidad o su lugar (scripts/ubicaciones/figuras_boletines.py: `encaja`); la cuadrícula, todas las
suyas. Al terminar se publican (figuras_boletines.separar): las que no tienen lugar propio toman el punto de la mención
(capa de cámaras del mapa, GET /biblioteca/fotos_mapa). Las fotos no cambian el orden.
"""
import collections
import json
import math
import re
import sqlite3
import sys
import time
import unicodedata
from pathlib import Path

from shapely import wkb
from shapely.geometry import Point, box

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI / "scripts"))
sys.path.insert(0, str(AQUI / "scripts" / "ubicaciones"))
import evidencia_bib  # noqa: E402
import figuras_boletines as fb  # noqa: E402
import lectura_materias  # noqa: E402
import lectura_palabras as lp  # noqa: E402
import ranking  # noqa: E402
from concesion import celda  # noqa: E402

DATOS = AQUI / "datos"
ENTRADA = DATOS / "lectura_palabras.json"
SALIDA = DATOS / "ranking_local.json"
GEO = DATOS / "geologia.sqlite"

MATERIA_APP = {"silice": "arena_silicea", "caliza": "caliza", "dolomita": "dolomita",
               "feldespato_k": "feldespato_k", "feldespato_na": "feldespato_na"}
NOMBRE = {"arena_silicea": "Arena silícea", "caliza": "Caliza", "dolomita": "Dolomita",
          "feldespato_k": "Feldespato potásico", "feldespato_na": "Feldespato sódico"}
ORD = {"alta": 0, "media": 1, "baja": 2}
NIVEL_EF = ["alta", "media", "baja", "débil"]
CERTEZA = ["alta", "media", "baja"]
KM_UNIDAD_LUGAR = 3.0
KM_UNIDAD_INFORME = 5.0
KM_MISMO_LUGAR = 2.0
MAX_CELDAS_UNIDAD = 3
HA_MIN_CELDA = 1.0
MAX_EVID = 5
MAX_PUNTOS = 30                  # menciones con coordenadas por cuadrícula (informe PDF; sin la cita)
FIGURAS = DATOS / "figuras_biblioteca.json"
MAX_FOTOS_MENCION = 4
MAX_FOTOS_CELDA = 40
_ORDEN_ENCAJE = {"roca": 0, "unidad": 1, "lugar": 2}
CITA = 320


def km(a, b, c, d):
    return lp.km(a, b, c, d)


def plano(s):
    return evidencia_bib.plano(s or "")


def _plano_igual(s: str) -> str:
    """Minúsculas sin tildes con el MISMO largo que el texto (las posiciones sirven en el original)."""
    return "".join(unicodedata.normalize("NFD", ch.lower())[:1] or ch for ch in s)


def cita_centrada(cita: str, terminos, n: int = 320) -> str:
    """Hasta `n` caracteres de la oración. Si la palabra clave queda más allá (oraciones largas, sobre todo de OCR), la
    ventana empieza ~120 caracteres antes de ella, al inicio de una palabra y con «… »: en el informe se veían citas de
    los primeros 320 caracteres sin la palabra buscada (31/12/2026)."""
    t = (cita or "").strip()
    if len(t) <= n:
        return t
    p = _plano_igual(t)
    pos = [x for x in (p.find(_plano_igual(w)) for w in terminos or [] if w) if x >= 0]
    if not pos or min(pos) + 60 <= n:
        return t[:n]
    i = t.find(" ", max(0, min(pos) - 120)) + 1
    return "… " + t[i:i + n - 2]


# ------------------------------------------------------------------ carta geológica (geologia.sqlite)
class Carta:
    """Polígonos de la carta 1:50 000 y 1:100 000 (copia local) para ubicar una unidad nombrada."""

    def __init__(self, ruta: Path):
        self.db = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True) if ruta.exists() else None
        self._coincide: dict = {}
        self._cerca: dict = {}
        self._doc: dict = {}
        self._existe: dict = {}
        self._claves: set | None = None
        self._punto: dict = {}

    def filas(self, escala, o, s, e, n):
        """[(id, unidad, attrs_json, wkb)] que tocan el recuadro (sin leer la geometría)."""
        if not self.db:
            return []
        out = []
        for pid, attrs, blob in self.db.execute(
                # «+p.escala»: que SQLite entre por el R*Tree y no recorra toda la escala (0,3 s → 0,007 s por consulta)
                "SELECT p.id, p.attrs, p.wkb FROM pol p JOIN idx i ON i.id = p.id WHERE +p.escala = ? "
                "AND i.minx <= ? AND i.maxx >= ? AND i.miny <= ? AND i.maxy >= ?", (escala, e, o, n, s)):
            a = json.loads(attrs)
            out.append((pid, a.get("UNIDAD") or a.get("NAME") or "", blob))
        return out

    def existe(self, host):
        """¿El nombre de la unidad existe en la carta a <= 300 km de la planta? Si no existe (nombre local o mal leído),
        que la carta no la muestre cerca del lugar no dice nada."""
        if host in self._existe:
            return self._existe[host]
        if self._claves is None:
            self._claves = set()
            if self.db:
                o, s, e, n = lp.PLANTA[1] - 3, lp.PLANTA[0] - 3, lp.PLANTA[1] + 3, lp.PLANTA[0] + 3
                for esc in ("50K", "100K"):
                    for (uni,) in self.db.execute(
                            "SELECT DISTINCT json_extract(p.attrs, '$.UNIDAD') FROM pol p JOIN idx i ON i.id = p.id "
                            "WHERE +p.escala = ? AND i.minx <= ? AND i.maxx >= ? AND i.miny <= ? AND i.maxy >= ?", (esc, e, o, n, s)):
                        if uni:
                            self._claves |= _claves(uni)
        self._existe[host] = bool(_claves(host) & self._claves)
        return self._existe[host]

    def coincide(self, host, unidad):
        k = (host, unidad)
        if k not in self._coincide:
            self._coincide[k] = coincide(host, unidad)
        return self._coincide[k]

    def cerca(self, host, lat, lon, km_max):
        """¿La carta muestra la unidad «host» a <= km_max del punto? None si no hay copia de la carta."""
        if not self.db:
            return None
        k = (host, round(lat, 3), round(lon, 3), km_max)
        if k in self._cerca:
            return self._cerca[k]
        dlat = km_max / 111.0
        dlon = km_max / (111.0 * max(0.2, math.cos(math.radians(lat))))
        p = Point(lon, lat)
        res = False
        for esc in ("50K", "100K"):
            for _pid, uni, blob in self.filas(esc, lon - dlon, lat - dlat, lon + dlon, lat + dlat):
                if not self.coincide(host, uni):
                    continue
                g = wkb.loads(blob)
                if g.distance(p) * 111.0 <= km_max:
                    res = True
                    break
            if res:
                break
        self._cerca[k] = res
        return res

    def en_punto(self, lat, lon):
        """Unidad que muestra la carta EN el punto: {"unidad", "escala"} de la 1:50 000 o, donde la 1:50 000 no tiene
        polígono, de la 1:100 000. None sin copia de la carta o fuera de ella."""
        if not self.db:
            return None
        k = (round(lat, 5), round(lon, 5))
        if k in self._punto:
            return self._punto[k]
        p = Point(lon, lat)
        res = None
        for esc in ("50K", "100K"):
            for _pid, uni, blob in self.filas(esc, lon - 1e-6, lat - 1e-6, lon + 1e-6, lat + 1e-6):
                try:
                    dentro = wkb.loads(blob).covers(p)
                except Exception:  # noqa: BLE001 (geometría dañada de la copia)
                    dentro = False
                if dentro:
                    res = {"unidad": uni or "sin nombre", "escala": esc}
                    break
            if res:
                break
        self._punto[k] = res
        return res

    def celdas_unidad(self, cod_doc, forma, host):
        """{cuadrícula: ha} donde aflora «host» dentro del área del documento (1:50 000; la 1:100 000 si la 1:50 000
        no la tiene)."""
        if not self.db or forma is None:
            return {}
        if cod_doc not in self._doc:
            o, s, e, n = forma.bounds
            self._doc[cod_doc] = {esc: self.filas(esc, o, s, e, n) for esc in ("50K", "100K")}
        clave = (cod_doc, host)
        if clave in self._doc:
            return self._doc[clave]
        out: dict = collections.Counter()
        for esc in ("50K", "100K"):
            for _pid, uni, blob in self._doc[cod_doc][esc]:
                if not self.coincide(host, uni):
                    continue
                g = wkb.loads(blob)
                if not g.is_valid:
                    g = g.buffer(0)
                if not g.intersects(forma):
                    continue
                parte = g.intersection(forma)
                for cod, ha in por_celda(parte).items():
                    out[cod] += ha
            if out:
                break
        res = {c: round(h, 1) for c, h in out.items() if h >= HA_MIN_CELDA}
        self._doc[clave] = res
        return res


def por_celda(g) -> dict:
    """ha de la geometría en cada cuadrícula 1:25 000 (7′30″ alineadas a 81°30′ O y al ecuador)."""
    if g.is_empty:
        return {}
    o, s, e, n = g.bounds
    paso = 0.125
    out = {}
    y = math.floor(s / paso) * paso
    while y < n:
        x = -81.5 + math.floor((o + 81.5) / paso) * paso
        while x < e:
            caja = box(x, y, x + paso, y + paso)
            if caja.intersects(g):
                parte = g.intersection(caja)
                if not parte.is_empty:
                    ha = parte.area * (111.32 ** 2) * math.cos(math.radians(y + paso / 2)) * 100
                    cod = celda(y + paso / 2, x + paso / 2)
                    if cod and ha > 0:
                        out[cod] = out.get(cod, 0) + ha
            x += paso
        y += paso
    return out


def _deposito(nombre):
    return evidencia_bib.tipo_deposito(nombre)


def coincide(host, unidad):
    """¿La unidad de la carta es la que nombra el documento? Mismo nombre propio, grupo ↔ formación del grupo, o el
    mismo tipo de depósito («Depósitos eólicos» ↔ «Depósito eólico»). La regla está en evidencia_bib.coincide_unidad,
    que usa también el informe."""
    return evidencia_bib.coincide_unidad(host, unidad)


def coincide_punto(carta, host, la, lo, cp, km_max):
    """¿La carta muestra en el punto la unidad que nombra el documento? «punto» (el polígono del punto es esa unidad),
    «cerca» (aflora a <= km_max), «no» (no aflora cerca y la carta sí la tiene en otra parte) o «sin_carta» (la carta
    no tiene ese nombre: nombre local o mal leído). None si el documento no nombra la unidad o no hay copia de la carta."""
    if not host or not carta.db or la is None:
        return None
    if cp and carta.coincide(host, cp["unidad"]):
        return "punto"
    if carta.cerca(host, la, lo, km_max):
        return "cerca"
    return "no" if carta.existe(host) else "sin_carta"


# ------------------------------------------------------------------ química citada en la oración
def grado_quimica(mat, q):
    """buena / regular / baja según el óxido principal de la materia prima (lo escrito en la oración; revisar en el PDF)."""
    if not q:
        return None
    fe = q.get("Fe2O3")
    princ = {"silice": ("SiO2", 95, 90), "caliza": ("CaO", 54, 50), "dolomita": ("MgO", 19, 15),
             "feldespato_k": ("K2O", 10, 7), "feldespato_na": ("Na2O", 8, 6)}[mat]
    v = q.get(princ[0])
    if v is None:
        return None
    g = "buena" if v >= princ[1] else "regular" if v >= princ[2] else "baja"
    if g == "buena" and fe is not None and fe > 0.3:
        g = "regular"
    if fe is not None and fe > 1 and g != "baja":
        g = "regular" if g == "buena" else "baja"
    return g


ORD_Q = {"buena": 0, "regular": 1, "baja": 2, None: 2}
# para el orden, la química citada vale como la lectura: buena = alta, regular = media (la lectura del texto se muestra aparte)
NIVEL_Q = {"buena": 0, "regular": 1}

# lo que sube o baja, legible (los patrones de lectura_palabras son raíces y expresiones regulares)
ETIQUETA = {
    "blanc": "blanco", "lechos": "lechoso", "masiv": "masivo", "bien seleccionad": "bien seleccionado",
    "bien clasificad": "bien clasificado", "redondead": "redondeado", "subredondead": "subredondeado",
    "cemento siliceo": "cemento silíceo", "gris clar": "gris claro", "calcitic": "calcítica", "sacaroide": "sacaroideo",
    "cristalin": "cristalino", "leucocrat": "leucócrata", "sin maficos": "sin máficos", "escasos maficos": "escasos máficos",
    "pegmatit": "pegmatita", "cerami": "cerámica", "porcelan": "porcelana", "pur": "puro",
    "oxidos de hierro": "óxidos de hierro", "limonit": "limonita", "hematit": "hematita", "goethit": "goethita",
    "jarosit": "jarosita", "rojiz": "rojizo", "amarillent": "amarillento", "violace": "violáceo", "abigarrad": "abigarrado",
    "pirit": "pirita", "materia organica": "materia orgánica", "carbonos": "carbonoso", "glauconit": "glauconita",
    "micas": "micas", "biotit": "biotita", "feldespat": "feldespato", "arcos": "arcosa", "litico": "lítico",
    "cromit": "cromita", "circon": "circón", "andalucit": "andalucita", "sillimanit": "sillimanita", "ilmenit": "ilmenita",
    "magnetit": "magnetita", "silicificaci": "silicificación", "silicificad": "silicificado", "oro": "oro",
    "lutitas intercalad": "lutitas intercaladas", "intercala": "intercalaciones", "lavas": "lavas", "andesit": "andesita",
    "basalt": "basalto", "dacit": "dacita", "tobace": "tobáceo", "piroclast": "piroclástico", "volcanic": "volcánico",
    "dolomit": "dolomita", "margos": "margoso", "arcillos": "arcilloso", "lutace": "lutáceo", "limos": "limoso",
    "arenos": "arenoso", "silex": "sílex", "bituminos": "bituminoso", "negr": "negro", "fetid": "fétido",
    "ferrugin": "ferruginoso", "tablead": "tableado", "lutitas": "lutitas", "mineraliz": "mineralización",
    "ankerit": "ankerita", "siderit": "siderita", "ferros": "ferroso", "plomo": "plomo", "zinc": "zinc",
    "pb": "plomo", "zn": "zinc", "evaporit": "evaporita", "hornblend": "hornblenda", "piroxen": "piroxeno", "turmalin": "turmalina",
    "allanit": "allanita", "epidot": "epidota", "clorit": "clorita", "mesocrat": "mesócrata", "melanocrat": "melanócrata",
    "maficos abundantes": "máficos abundantes", "sericitizad": "sericitizado", "argilizad": "argilizado",
    "caolinizad": "caolinizado", "propilitic": "propilítico", "alteracion potasica": "alteración potásica",
    "labradorit": "labradorita", "anortit": "anortita", "oscur": "oscuro", "sucio": "sucio",
    "estratos delgad": "estratos delgados", "capas delgad": "capas delgadas", "baja pureza": "baja pureza",
}


def etiqueta(t):
    x = re.sub(r"\(\?<?[!=][^)]*\)", "", t)                 # (?<!sub), (?![a-z])…
    x = re.sub(r"\(\?:[^)]*\)\??", "", x)                   # estratos (?:muy )?delgad → estratos delgad
    x = x.replace("\\b", "").split("|")[0]
    x = re.sub(r"\[([a-z])[a-z]*\]", r"\1", x)              # pur[oa] → puro
    x = re.sub(r"(\w)\?", r"\1", x)                         # oxidos? → oxidos
    if x.startswith("pur"):
        x = "pur"
    return ETIQUETA.get(x, x)


# ------------------------------------------------------------------ ubicación de cada mención
def ubicaciones(h, doc, geom, carta):
    """[(cuadrícula, lat, lon, método, certeza, lugar, ha)] de una mención."""
    s = h.get("sitio")
    host = h.get("host")
    alc = doc.get("alcance") or ""
    out = []
    if s and s["en"] in ("oración", "párrafo"):
        cert = 0
        if host and carta.cerca(host, s["lat"], s["lon"], KM_UNIDAD_LUGAR) is False and carta.existe(host):
            cert = 1
        cod = celda(s["lat"], s["lon"])
        if cod:
            out.append((cod, s["lat"], s["lon"], "lugar nombrado en la misma oración" if s["en"] == "oración"
                        else "lugar nombrado en el mismo párrafo", cert, s["n"], None))
        return out
    if alc == "local (punto)" and geom.get("punto"):
        la, lo = geom["punto"]
        cert = 0
        if host and carta.cerca(host, la, lo, KM_UNIDAD_INFORME) is False and carta.existe(host):
            cert = 1
        cod = celda(la, lo)
        if cod:
            out.append((cod, la, lo, "punto de estudio del informe técnico", cert, None, None))
        return out
    if alc == "local (área)" and host and geom.get("forma") is not None:
        # la página nombra un lugar y la unidad aflora ahí: ese lugar (más preciso que toda la unidad)
        if s and s["en"] == "página" and carta.cerca(host, s["lat"], s["lon"], KM_UNIDAD_LUGAR):
            cod = celda(s["lat"], s["lon"])
            if cod:
                out.append((cod, s["lat"], s["lon"], "lugar nombrado en la página, donde aflora la unidad", 1, s["n"], None))
            return out
        cs = carta.celdas_unidad(h["doc"], geom["forma"], host)
        if cs:
            cert = 1 if len(cs) <= MAX_CELDAS_UNIDAD else 2
            for cod, ha in cs.items():
                out.append((cod, None, None, f"la unidad aflora aquí dentro del área del documento ({len(cs)} cuadrícula"
                            f"{'s' if len(cs) > 1 else ''})", cert, None, ha))
            return out
    if s and s["en"] == "página":
        cert = 1
        if host and carta.cerca(host, s["lat"], s["lon"], KM_UNIDAD_LUGAR) is False and carta.existe(host):
            cert = 2
        cod = celda(s["lat"], s["lon"])
        if cod:
            out.append((cod, s["lat"], s["lon"], "lugar nombrado en la misma página", cert, s["n"], None))
    return out


def _claves(nombre):
    """Claves de nombre propio de una unidad (sus partes, su grupo o sus formaciones) y el tipo de depósito."""
    ks = set(lectura_materias.claves_partes(nombre)) | set(evidencia_bib._misma(nombre))
    k = lectura_materias.clave_unidad(nombre)
    if k:
        ks.add(k)
    d = _deposito(nombre)
    if d:
        ks.add("dep:" + d)
    return ks - {"formacion", "grupo", "complejo", "miembro", "unidad", "super", "depositos", "deposito"}


# ------------------------------------------------------------------ fotos de cada mención (02/01/2027)
def cargar_figuras() -> dict:
    """(código del documento, página) → sus fotos y figuras (sin tablas, mapas, gráficos ni columnas)."""
    try:
        figs = json.loads(FIGURAS.read_text(encoding="utf-8"))["figuras"]
    except (OSError, ValueError, KeyError):
        return {}
    out = collections.defaultdict(list)
    for f in figs:
        if f.get("tipo") in ("foto", "figura"):
            out[(f["codigo"], int(f["pagina"]))].append(f)
    return out


_CLAVES: dict = {}


def fotos_mencion(figs: dict, mat: str, h: dict) -> list[str]:
    """Fotos del MISMO documento, en la página de la mención o en una contigua, cuya leyenda nombra la roca de la
    materia prima, la unidad o el lugar de la mención (figuras_boletines.encaja). Orden: por la roca → por la unidad →
    por el lugar; la misma página primero; fotos antes que figuras; las microfotografías (láminas delgadas) al final."""
    if not figs:
        return []
    host = h.get("host") or ""
    if host not in _CLAVES:
        _CLAVES[host] = fb.claves_unidad(host) if host else set()
    lugar = ((h.get("sitio") or {}).get("n") or "").lower()
    cand = []
    for dp in (0, -1, 1):
        for f in figs.get((h["doc"], int(h["pagina"]) + dp), ()):
            pl = fb.lb.plano(f.get("titulo") or "")
            como = fb.encaja(pl, mat, _CLAVES[host], lugar)
            if como:
                cand.append((bool(fb.RE_MICRO.search(pl)), _ORDEN_ENCAJE[como], abs(dp), f.get("tipo") != "foto", f["imagen"]))
    vistos, out = set(), []
    for x in sorted(cand):
        if x[-1] not in vistos:
            vistos.add(x[-1])
            out.append(x[-1])
    return out[:MAX_FOTOS_MENCION]


# ------------------------------------------------------------------ armado
def mismo_lugar(a, b):
    if a["lugar"] and b["lugar"] and a["lugar"] == b["lugar"]:
        return True
    if a["lat"] is None or b["lat"] is None:
        return False
    return km(a["lat"], a["lon"], b["lat"], b["lon"]) <= KM_MISMO_LUGAR


def armar(hall, docs, geoms, carta, figs=None):
    por = collections.defaultdict(list)          # (materia, cuadrícula) → evidencias
    sin_ubicar = collections.Counter()
    for h in hall:
        if h["nivel"] not in ORD:
            continue
        mat = MATERIA_APP.get(h["materia"])
        doc = docs.get(h["doc"])
        if not mat or not doc:
            continue
        ub = ubicaciones(h, doc, geoms.get(h["doc"]) or {}, carta)
        if not ub:
            sin_ubicar[mat] += 1
            continue
        fotos = fotos_mencion(figs or {}, mat, h)
        for cod, la, lo, metodo, cert, lugar, ha in ub:
            ca, co = ranking._centro(cod)
            if km(lp.PLANTA[0], lp.PLANTA[1], ca, co) > (lp.R_KM or 300) + 10:
                continue                         # el área de una carta que sale del círculo de 300 km
            nef = min(3, ORD[h["nivel"]] + (1 if cert == 2 else 0))
            # la unidad que muestra la carta EN el punto y si coincide con la del documento (no se descarta si no)
            cp = carta.en_punto(la, lo) if la is not None else None
            kmx = KM_UNIDAD_INFORME if metodo.startswith("punto de estudio") else KM_UNIDAD_LUGAR
            por[(mat, cod)].append({
                "doc": h["doc"], "anio": doc.get("anio"), "pagina": h["pagina"], "ocr": h["ocr"], "nivel": h["nivel"],
                "nivel_ef": nef, "certeza": cert, "metodo": metodo, "lugar": lugar,
                "lat": round(la, 5) if la is not None else None, "lon": round(lo, 5) if lo is not None else None, "ha": ha,
                "carta": cp["unidad"] if cp else None, "carta_escala": cp["escala"] if cp else None,
                "coincide": coincide_punto(carta, h.get("host"), la, lo, cp, kmx),
                "unidad": h.get("host"), "tipo": h.get("host_tipo"), "cita": cita_centrada(h["cita"], h.get("terminos"), CITA), "quimica": h.get("quimica") or {},
                "grado": grado_quimica(h["materia"], h.get("quimica")),
                "a_favor": [etiqueta(x) for x in h.get("sube", [])[:4]], "en_contra": [etiqueta(x) for x in h.get("baja", [])[:4]], "uso": h.get("uso"), "tabla": h.get("tabla"), "terminos": h.get("terminos", [])[:4],
                "fotos": fotos})
    out = collections.defaultdict(list)
    for (mat, cod), evs in por.items():
        # el más moderno manda en el MISMO lugar (solo lugares nombrados, entre documentos con año distinto)
        con_lugar = [e for e in evs if e["lugar"]]
        for e in con_lugar:
            for f in con_lugar:
                if f["doc"] != e["doc"] and e["anio"] and f["anio"] and f["anio"] > e["anio"] and mismo_lugar(e, f):
                    if not e.get("superada_por") or f["anio"] > e["superada_por"]["anio"]:
                        e["superada_por"] = {"doc": f["doc"], "anio": f["anio"], "pagina": f["pagina"], "nivel": f["nivel"]}
        vig = [e for e in evs if not e.get("superada_por")] or evs
        k1 = min(e["nivel_ef"] for e in vig)
        k_q = min(ORD_Q[e["grado"]] for e in vig)
        k2 = min(e["certeza"] for e in vig if e["nivel_ef"] == k1)
        buenos = {e["doc"] for e in vig if e["nivel_ef"] <= 1}
        orden = sorted(vig, key=lambda e: (e["nivel_ef"], ORD_Q[e["grado"]], e["certeza"], e["tabla"], -(e["anio"] or 0)))
        elegidas, vistos = [], set()
        for e in orden:                         # una por documento y página
            k = (e["doc"], e["pagina"])
            if k in vistos:
                continue
            vistos.add(k)
            elegidas.append(e)
            if len(elegidas) >= MAX_EVID:
                break
        ant = sorted((e for e in evs if e.get("superada_por")), key=lambda e: (e["nivel_ef"], e["certeza"]))[:2]
        # todas las menciones con coordenadas (una por documento, página y punto), también las que la carta no confirma
        pts, vistos_p = [], set()
        for e in sorted((e for e in evs if e["lat"] is not None),
                        key=lambda e: (bool(e.get("superada_por")), e["nivel_ef"], e["certeza"], -(e["anio"] or 0))):
            k = (e["doc"], e["pagina"], round(e["lat"], 4), round(e["lon"], 4))
            if k in vistos_p:
                continue
            vistos_p.add(k)
            x = {c: e.get(c) for c in ("doc", "anio", "pagina", "lat", "lon", "lugar", "metodo", "unidad", "carta",
                                       "carta_escala", "coincide", "fotos")}
            x.update(nivel_ef=NIVEL_EF[e["nivel_ef"]], certeza=CERTEZA[e["certeza"]])
            if e.get("superada_por"):
                x["superada_por"] = e["superada_por"]["doc"]
            pts.append({c: v for c, v in x.items() if v not in (None, "", [])})
            if len(pts) >= MAX_PUNTOS:
                break
        q = next((e for e in orden if e["grado"] in ("buena", "regular")), None)
        unidades = collections.Counter(e["unidad"] for e in vig if e["unidad"])
        lugares = collections.Counter(e["lugar"] for e in vig if e["lugar"] and not e["lugar"].startswith("UTM"))
        # fotos de la cuadrícula: primero las de las menciones con punto, luego las demás (vigentes antes que superadas)
        fotos_c = []
        for e in sorted(evs, key=lambda e: (e["lat"] is None, bool(e.get("superada_por")), e["nivel_ef"], e["certeza"],
                                            -(e["anio"] or 0))):
            for img in e.get("fotos") or []:
                if img not in fotos_c:
                    fotos_c.append(img)
        la, lo = ranking._centro(cod)
        out[mat].append({
            "codigo": cod, "lat": la, "lon": lo, "km_fabrica": round(km(lp.PLANTA[0], lp.PLANTA[1], la, lo)),
            "nivel": NIVEL_EF[k1], "certeza": CERTEZA[k2], "n_docs": len(buenos), "docs": sorted({e["doc"] for e in vig}),
            "n_menciones": len(vig), "grado_quimica": q["grado"] if q else None,
            "quimica": {"valores": q["quimica"], "doc": q["doc"], "pagina": q["pagina"]} if q else None,
            "unidades": [u for u, _ in unidades.most_common(4)], "lugares": [x for x, _ in lugares.most_common(4)],
            "k": [min(k1, NIVEL_Q.get(q["grado"], 9) if q else 9), k1, k_q, k2, -len(buenos)],
            "evidencias": [_limpia(e) for e in elegidas], "antecedentes": [_limpia(e) for e in ant], "puntos": pts,
            "fotos": fotos_c[:MAX_FOTOS_CELDA]})
    return out, sin_ubicar


def _limpia(e):
    x = {k: v for k, v in e.items() if v not in (None, [], {}, "") and k not in ("tabla",)}
    x["nivel_ef"] = NIVEL_EF[e["nivel_ef"]]
    x["certeza"] = CERTEZA[e["certeza"]]
    return x


def main():
    t0 = time.time()
    d = json.loads(ENTRADA.read_text(encoding="utf-8"))
    docs = {x["doc"]: x for x in d["documentos"]}
    lp.inventario()                               # llena lp._GEOM (punto o área de cada documento)
    carta = Carta(GEO)
    if not carta.db:
        print("AVISO: sin datos/geologia.sqlite: no se ubican unidades ni se verifica la carta", flush=True)
    figs = cargar_figuras()
    if not figs:
        print("AVISO: sin datos/figuras_biblioteca.json: las menciones van sin fotos", flush=True)
    out, sin_ubicar = armar(d["hallazgos"], docs, lp._GEOM, carta, figs)
    usados = sorted({c for fs in out.values() for f in fs for c in f["docs"]} |
                    {e["doc"] for fs in out.values() for f in fs for e in f["antecedentes"]} |
                    {e["superada_por"]["doc"] for fs in out.values() for f in fs for e in f["antecedentes"] if e.get("superada_por")} |
                    {x["doc"] for fs in out.values() for f in fs for x in f.get("puntos", [])})
    res = {"generado": time.strftime("%Y-%m-%d %H:%M"), "lectura": d.get("generado"), "radio_km": d.get("radio_km"),
           "planta": list(lp.PLANTA),
           "documentos": {c: {k: docs[c].get(k) for k in ("archivo", "titulo", "anio", "serie", "alcance", "km")} for c in usados if c in docs},
           "materias": {m: {"nombre": NOMBRE[m], "celdas": out.get(m, []), "sin_ubicar": sin_ubicar.get(m, 0)} for m in NOMBRE}}
    SALIDA.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for m in NOMBRE:
        fs = out.get(m, [])
        c = collections.Counter(f["nivel"] for f in fs)
        print(f"{m:14} {len(fs):5} cuadrículas · alta {c['alta']} · media {c['media']} · baja {c['baja']} · débil {c['débil']}"
              f" · con química {sum(1 for f in fs if f['grado_quimica'])} · sin ubicar {sin_ubicar.get(m, 0)}", flush=True)
    for m in NOMBRE:
        fs = out.get(m, [])
        con = [f for f in fs if f.get("fotos")]
        print(f"{m:14} con fotos {len(con)} de {len(fs)} cuadrículas · alta/media con fotos "
              f"{sum(1 for f in con if f['nivel'] in ('alta', 'media'))} de {sum(1 for f in fs if f['nivel'] in ('alta', 'media'))}",
              flush=True)
    print(f"{len(usados)} documentos · {SALIDA.stat().st_size / 1e6:.1f} MB · {(time.time() - t0):.0f} s")
    # publica las fotos unidas a las menciones (figuras_boletines.separar lee los enlaces que se acaban de escribir)
    try:
        fb.separar(json.loads(FIGURAS.read_text(encoding="utf-8"))["figuras"])
    except (OSError, ValueError, KeyError) as e:
        print("AVISO: no se pudieron publicar las fotos:", e, flush=True)


if __name__ == "__main__":
    main()
