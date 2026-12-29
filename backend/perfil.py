"""PERFIL GEOLÓGICO A–A' (28/12/2026).

Pedido del usuario: «en la zona de petitorio o concesión puedas realizar un perfil geológico … tienes las curvas de nivel,
la geología, los datos de rumbo y buzamiento, intrusivos, fallas … ten en cuenta las definiciones de rumbo y buzamiento
aparente: las rocas sedimentarias se basan en eso, tanto como las metamórficas; las plutónicas no tanto: tienen una forma
irregular que poco a poco se mete en la roca». Guía: su programa PerfilGeo (corte con buzamientos aparentes, pliegue
similar y fallas planas), que aquí se replica con los datos de INGEMMET.

DATOS (en vivo, como el resto de la app):
  · topografía: Copernicus DEM 30 m (`relieve.dem`) muestreada a lo largo de A–A';
  · geología de la superficie: carta 1:50 000 (capa 7: TIPO_UNIDAD, edades, grosor, litología); la 1:100 000 solo en los
    tramos sin 1:50 000; la copia local de la laptop si GEOCATMIN no responde;
  · rumbo y buzamiento (capa 0), fallas (capa 2) y pliegues (capa 3) de la carta 1:50 000.

CONSTRUCCIÓN (como PerfilGeo):
  1. buzamiento APARENTE de cada medida: tan δa = tan δ · |cos(dirección de buzamiento − azimut del perfil)|, positivo si
     buza hacia A' y negativo hacia A;
  2. medidas a ≤ `corredor` de la línea: se proyectan a lo largo de su RUMBO (si el rumbo forma ≥ 20° con el perfil; si no,
     en perpendicular). Un tramo estratificado sin medidas toma la más cercana de la MISMA unidad (≤ 6 km), invertida si
     entre ambas hay un número impar de ejes de pliegue;
  3. ejes de pliegue que cruzan la línea: charnela (δa = 0) y flanco espejo si a un lado le faltan medidas;
  4. fallas = planos rectos (buzamiento típico de su tipo; sentido por la vergencia de INGEMMET o por las edades a cada
     lado) que separan BLOQUES independientes;
  5. en cada bloque, PLIEGUE SIMILAR: con θ(x) interpolado entre las medidas, el nivel estratigráfico de (x, z) es
     c = z − f(x), f(x) = −∫ tan θ dx; el punto toma la unidad del contacto de la superficie de IGUAL nivel más cercano en x;
     lo que queda fuera del rango expuesto se completa con la COLUMNA (orden por edad y grosor de la carta) en tono claro;
  6. intrusivos y subvolcánicos: cuerpo que se ensancha con la profundidad (contacto ~78°; subvolcánicos ~85°), borde
     irregular, APÓFISIS que se meten en la roca encajonante siguiendo la estratificación y AUREOLA de contacto;
  7. cobertura cuaternaria: lente delgada bajo la topografía.
Es una construcción PRELIMINAR (lo dice la lámina): verificar en campo antes de usarla.
"""
from __future__ import annotations

import base64
import hashlib
import math
import re
import threading
import time
from io import BytesIO

import numpy as np
import shapely
from PIL import Image, ImageDraw
from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, Point, shape
from shapely.ops import transform as sh_transform

import estructuras
import geocatmin_rmi as g
import laminas as lm
import relieve
from mapa_geologico import _exportar, _fuente, _opacidad

SERV50, SERV100 = "SERV_GEOLOGIA_50K_INTEGRADA", "SERV_GEOLOGIA_100K_INTEGRADA"
L_MIN, L_MAX = 100.0, 30000.0          # m: largo de la línea A–A'
CORREDOR_DEF = 1500.0                  # m a cada lado: medidas que se proyectan directo (PerfilGeo dist_max_proy)
RADIO_UNIDAD = 6000.0                  # m: medida de la MISMA unidad para un tramo sin medidas
BETA_MIN = 20.0                        # ° entre rumbo y perfil para proyectar por el rumbo
MAX_TH = 85.0                          # ° tope del buzamiento aparente en la construcción
INTRUSIVO_BUZ, SUBVOLC_BUZ = 78.0, 85.0
IRREG, IRREG_SUBV = 0.5, 0.3
AUREOLA_M = 80.0
PPM = 150 / 0.0254                     # px por metro de papel a 150 ppp
ESCALAS = (500, 1000, 2000, 2500, 4000, 5000, 7500, 10000, 15000, 20000, 25000, 40000, 50000, 75000, 100000,
           150000, 200000, 250000)
ANCHO_MAX, ALTO_MAX = 1596, 742        # área del corte (px) en la lámina A3 y en la app
ML, MR, MT, MB = 96, 96, 104, 100      # márgenes del panel (ejes, A–A', escala)
SS = 2                                 # sobremuestreo del dibujo (antialias al reducir)


class SinRespuesta(Exception):
    """GEOCATMIN o el relieve no respondieron (→ 424)."""


# ------------------------------------------------------------------ tablas oficiales de INGEMMET (capas 2 y 3)
FALLAS = {
    1101: "Falla inversa de alto ángulo definida", 1102: "Falla inversa de alto ángulo activa",
    1103: "Falla inversa de alto ángulo inferida", 1104: "Falla inversa de alto ángulo cubierta",
    1105: "Falla inversa de bajo ángulo definida", 1106: "Falla inversa de bajo ángulo activa",
    1107: "Falla inversa de bajo ángulo inferida", 1108: "Falla inversa de bajo ángulo cubierta",
    1109: "Falla normal de alto ángulo definida", 1110: "Falla normal de alto ángulo activa",
    1111: "Falla normal de alto ángulo inferida", 1112: "Falla normal de alto ángulo cubierta",
    1113: "Falla normal de bajo ángulo definida", 1114: "Falla normal de bajo ángulo activa",
    1115: "Falla normal de bajo ángulo inferida", 1116: "Falla normal de bajo ángulo cubierta",
    1117: "Falla de rumbo dextral definida", 1118: "Falla de rumbo dextral activa",
    1119: "Falla de rumbo dextral inferida", 1120: "Falla de rumbo dextral cubierta",
    1121: "Falla de rumbo sinestral definida", 1122: "Falla de rumbo sinestral activa",
    1123: "Falla de rumbo sinestral inferida", 1124: "Falla de rumbo sinestral cubierta",
    1125: "Falla con movimiento indefinido", 1126: "Falla activa con movimiento indefinido",
    1127: "Falla con movimiento indefinido inferida", 1128: "Falla con movimiento indefinido cubierta",
    1129: "Lineamiento",
}
PLIEGUES = {
    1201: "Anticlinal definido", 1202: "Anticlinal inferido", 1203: "Anticlinal cubierto",
    1204: "Anticlinal definido con inmersión", 1205: "Anticlinal inferido con inmersión", 1206: "Anticlinal cubierto con inmersión",
    1207: "Anticlinal definido con doble inmersión", 1208: "Anticlinal inferido con doble inmersión",
    1209: "Anticlinal cubierto con doble inmersión",
    1210: "Anticlinal volcado definido", 1211: "Anticlinal volcado inferido", 1212: "Anticlinal volcado cubierto",
    1213: "Anticlinal volcado definido con inmersión", 1214: "Anticlinal volcado inferido con inmersión",
    1215: "Anticlinal volcado cubierto con inmersión", 1216: "Anticlinal volcado definido con doble inmersión",
    1217: "Anticlinal volcado inferido con doble inmersión", 1218: "Anticlinal volcado cubierto con doble inmersión",
    1219: "Anticlinal acostado definido", 1220: "Anticlinal acostado inferido", 1221: "Anticlinal acostado cubierto",
    1222: "Anticlinal invertido definido", 1223: "Anticlinal invertido inferido", 1224: "Anticlinal invertido cubierto",
    1225: "Sinclinal definido", 1226: "Sinclinal inferido", 1227: "Sinclinal cubierto",
    1228: "Sinclinal definido con inmersión", 1229: "Sinclinal inferido con inmersión", 1230: "Sinclinal cubierto con inmersión",
    1231: "Sinclinal definido con doble inmersión", 1232: "Sinclinal inferido con doble inmersión",
    1233: "Sinclinal cubierto con doble inmersión",
    1234: "Sinclinal volcado definido", 1235: "Sinclinal volcado inferido", 1236: "Sinclinal volcado cubierto",
    1237: "Sinclinal volcado definido con inmersión", 1238: "Sinclinal volcado inferido con inmersión",
    1239: "Sinclinal volcado cubierto con inmersión", 1240: "Sinclinal volcado definido con doble inmersión",
    1241: "Sinclinal volcado inferido con doble inmersión", 1242: "Sinclinal volcado cubierto con doble inmersión",
    1243: "Sinclinal acostado definido", 1244: "Sinclinal acostado inferido", 1245: "Sinclinal acostado cubierto",
    1246: "Sinclinal invertido definido", 1247: "Sinclinal invertido inferido", 1248: "Sinclinal invertido cubierto",
    1249: "Monoclinal definido", 1250: "Monoclinal inferido", 1251: "Monoclinal cubierto",
    1252: "Replegamiento definido", 1253: "Replegamiento inferido", 1254: "Replegamiento cubierto",
    1255: "Pliegues chevron definido", 1256: "Pliegues chevron inferido",
}
# buzamiento típico del plano (PerfilGeo TIPOS_FALLA)
BUZ_FALLA = {"normal": 65, "normal_bajo": 35, "inversa": 60, "inversa_bajo": 30, "dextral": 85, "sinestral": 85,
             "normal_dextral": 70, "normal_sinestral": 70, "inversa_dextral": 65, "inversa_sinestral": 65,
             "indeterminada": 80}
NOMBRE_FALLA = {"normal": "Falla normal", "normal_bajo": "Falla normal de bajo ángulo", "inversa": "Falla inversa",
                "inversa_bajo": "Falla inversa de bajo ángulo (corrimiento)", "dextral": "Falla de rumbo dextral",
                "sinestral": "Falla de rumbo sinestral", "normal_dextral": "Falla normal dextral",
                "normal_sinestral": "Falla normal sinestral", "inversa_dextral": "Falla inversa dextral",
                "inversa_sinestral": "Falla inversa sinestral", "indeterminada": "Falla de movimiento indefinido"}
COLOR_FALLA = (176, 0, 0)
COLOR_PLIEGUE = (109, 40, 217)
COLOR_AUREOLA = (122, 46, 31)
VERGENCIA_AZ = {"1": 0, "2": 45, "3": 90, "4": 135, "5": 180, "6": 225, "7": 270, "8": 315}

# ------------------------------------------------------------------ utilidades


def _txt(v) -> str:
    s = str(v if v is not None else "").strip()
    return "" if s.upper() in ("<NULL>", "NULL", "NONE", "-") else s


def _norm(s) -> str:
    return re.sub(r"\s+", " ", g._sin_tildes(str(s or "")).lower()).strip()


def _num(v: float, dec: int = 0) -> str:
    s = f"{v:,.{dec}f}"
    return s.replace(",", "\u00a0").replace(".", ",")


def _dif(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return min(d, 360 - d)


def _semilla(*partes) -> int:
    return int(hashlib.md5("|".join(map(str, partes)).encode()).hexdigest()[:8], 16)


_OCHO = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]
_CARD = {"N": 0, "NNE": 22.5, "NE": 45, "ENE": 67.5, "E": 90, "ESE": 112.5, "SE": 135, "SSE": 157.5, "S": 180,
         "SSO": 202.5, "SO": 225, "OSO": 247.5, "O": 270, "ONO": 292.5, "NO": 315, "NNO": 337.5}


def cardinal(az: float) -> str:
    return _OCHO[int(((az % 360) + 22.5) // 45) % 8]


def cuadrante(az: float) -> str:
    """Azimut → notación de cuadrante (N60°E, S30°O…)."""
    a = az % 360
    if a <= 90:
        return f"N{a:.0f}°E"
    if a <= 180:
        return f"S{180 - a:.0f}°E"
    if a <= 270:
        return f"S{a - 180:.0f}°O"
    return f"N{360 - a:.0f}°O"


def dir_buzamiento(rumbo: float, texto) -> float:
    """Azimut hacia donde buza: vacío → regla de la mano derecha (rumbo + 90); número → ese azimut; letras (NE, SO…)
    → la perpendicular al rumbo más cercana a ese punto cardinal (PerfilGeo leer_direccion_buz)."""
    t = str(texto or "").strip().upper().replace("W", "O")
    if not t:
        return (rumbo + 90) % 360
    try:
        return float(t.replace(",", ".")) % 360
    except ValueError:
        pass
    t = re.sub(r"[^NSEO]", "", t)
    if t not in _CARD:
        return (rumbo + 90) % 360
    c1, c2 = (rumbo + 90) % 360, (rumbo - 90) % 360
    return c1 if _dif(c1, _CARD[t]) <= _dif(c2, _CARD[t]) else c2


def buz_aparente(buz: float, dir_buz: float, az: float) -> float:
    """Buzamiento aparente en un corte de azimut `az` (PerfilGeo geo.buz_aparente): tan δa = tan δ · |cos(dir − az)|;
    positivo si la capa buza hacia A' (el final del perfil), negativo hacia A."""
    c = math.cos(math.radians(dir_buz - az))
    if buz >= 89.99:
        return 90.0 if abs(c) < 1e-6 else math.copysign(90.0, c)
    da = math.degrees(math.atan(math.tan(math.radians(max(buz, 0.0))) * abs(c)))
    return da if c >= 0 else -da


def _beta(rumbo: float, az: float) -> float:
    """Ángulo agudo entre el rumbo y la línea del perfil (0 = paralelos, 90 = perpendiculares)."""
    d = abs(rumbo - az) % 180
    return min(d, 180 - d)


def _tramos(v) -> list[tuple[int, int, int]]:
    v = np.asarray(v)
    if not len(v):
        return []
    cambios = np.flatnonzero(v[1:] != v[:-1]) + 1
    ini = np.r_[0, cambios]
    fin = np.r_[cambios - 1, len(v) - 1]
    return [(int(a), int(b), int(v[a])) for a, b in zip(ini, fin)]


# ------------------------------------------------------------------ línea del perfil
class Linea:
    def __init__(self, coords):
        try:
            pts = [(float(p[0]), float(p[1])) for p in coords]
        except Exception as e:  # noqa: BLE001
            raise ValueError("La línea del perfil necesita dos puntos [longitud, latitud].") from e
        if len(pts) != 2:
            raise ValueError("La línea del perfil necesita exactamente dos puntos (A y A').")
        for lo, la in pts:
            if not (-82 <= lo <= -68 and -19 <= la <= 0.5):
                raise ValueError("Los puntos del perfil deben estar dentro del Perú.")
        (lo1, la1), (lo2, la2) = pts
        self.coords = pts
        self.zona = int((((lo1 + lo2) / 2) + 180) // 6) + 1
        self.epsg = 32700 + self.zona
        self.a_utm = Transformer.from_crs(4326, self.epsg, always_xy=True)
        self.a_geo = Transformer.from_crs(self.epsg, 4326, always_xy=True)
        self.E1, self.N1 = self.a_utm.transform(lo1, la1)
        self.E2, self.N2 = self.a_utm.transform(lo2, la2)
        self.L = math.hypot(self.E2 - self.E1, self.N2 - self.N1)
        if self.L < L_MIN:
            raise ValueError(f"La línea mide {self.L:.0f} m; el perfil necesita al menos {L_MIN:.0f} m.")
        if self.L > L_MAX:
            raise ValueError(f"La línea mide {self.L / 1000:.1f} km; el máximo es {L_MAX / 1000:.0f} km.")
        self.az = math.degrees(math.atan2(self.E2 - self.E1, self.N2 - self.N1)) % 360
        self.ue, self.un = math.sin(math.radians(self.az)), math.cos(math.radians(self.az))
        self.utm = LineString([(self.E1, self.N1), (self.E2, self.N2)])

    def punto(self, d):
        return self.E1 + self.ue * np.asarray(d), self.N1 + self.un * np.asarray(d)

    def geo(self, d):
        return self.a_geo.transform(*self.punto(d))

    def proyectar(self, E, N):
        """(d a lo largo de A→A', s perpendicular: + a la derecha)."""
        vE, vN = np.asarray(E) - self.E1, np.asarray(N) - self.N1
        return vE * self.ue + vN * self.un, self.un * vE - self.ue * vN

    def a_utm_geom(self, geom):
        return sh_transform(lambda x, y, z=None: self.a_utm.transform(x, y), geom)

    def a_geo_geom(self, geom):
        return sh_transform(lambda x, y, z=None: self.a_geo.transform(x, y), geom)

    def corredor(self, ancho_m: float):
        """Franja de `ancho_m` a cada lado de la línea, en grados (para consultar GEOCATMIN)."""
        return self.a_geo_geom(self.utm.buffer(ancho_m, cap_style="flat" if ancho_m < 200 else "round"))


# ------------------------------------------------------------------ datos
def _topografia(lin: Linea, n: int):
    xs = np.linspace(0.0, lin.L, n)
    lon, lat = lin.geo(xs)
    lon, lat = np.asarray(lon), np.asarray(lat)
    o, s, e, nn = lon.min() - 0.003, lat.min() - 0.003, lon.max() + 0.003, lat.max() + 0.003
    try:
        z, (n0, o0) = relieve.dem(s, o, nn, e)
    except Exception as ex:  # noqa: BLE001
        raise SinRespuesta(f"No se pudo leer el relieve (Copernicus DEM): {type(ex).__name__}") from ex
    h, w = z.shape
    r = (n0 - lat) / relieve.PX - 0.5
    c = (lon - o0) / relieve.PX - 0.5
    r0 = np.clip(np.floor(r).astype(int), 0, max(h - 2, 0))
    c0 = np.clip(np.floor(c).astype(int), 0, max(w - 2, 0))
    fr, fc = np.clip(r - r0, 0, 1), np.clip(c - c0, 0, 1)
    r1, c1 = np.minimum(r0 + 1, h - 1), np.minimum(c0 + 1, w - 1)
    q = np.stack([z[r0, c0], z[r0, c1], z[r1, c0], z[r1, c1]])
    pes = np.stack([(1 - fr) * (1 - fc), (1 - fr) * fc, fr * (1 - fc), fr * fc])
    zt = np.sum(q * pes, axis=0)
    malo = np.isnan(zt)
    if malo.any():
        ok = ~np.isnan(q)
        alt = np.where(ok.any(axis=0), np.nansum(np.where(ok, q * pes, 0), axis=0) / np.maximum(np.sum(np.where(ok, pes, 0), axis=0), 1e-9), np.nan)
        zt[malo] = alt[malo]
    malo = np.isnan(zt)
    if malo.mean() > 0.2:
        if relieve.falta_descargar(s, o, nn, e):
            raise SinRespuesta("No se pudo bajar el relieve de la zona (Copernicus DEM en AWS).")
        raise ValueError("La línea pasa por el mar o por una zona sin datos de relieve.")
    if malo.any():
        zt[malo] = np.interp(xs[malo], xs[~malo], zt[~malo])
    return xs, lon, lat, zt.astype(float)


def _consultar(servicio: str, capa: int, pol, timeout: int, escala: str | None):
    """[{a, g}] de la capa que tocan `pol` (GEOCATMIN; copia local de la laptop si no responde)."""
    try:
        feats = g.query_en_poligono(servicio, capa, g._anillo_esri(pol), "*", timeout=timeout, max_obj=12000)
        out = []
        for f in feats:
            ge = f.get("geometry") or {}
            geom = _lineas_esri(ge) if "paths" in ge else g.esri_a_shapely(ge)
            if geom is not None and not geom.is_empty:
                out.append({"a": f.get("attributes") or {}, "g": geom})
        return out, "GEOCATMIN en vivo"
    except Exception as e:  # noqa: BLE001
        if escala:
            try:
                import geologia_local as gl
                if gl.disponible(escala):
                    return [{"a": f["attributes"], "g": f["_shapely"]} for f in gl.features(escala, pol)], "copia local de la carta"
            except Exception:  # noqa: BLE001
                pass
        raise SinRespuesta(f"GEOCATMIN no respondió ({servicio} capa {capa}): {type(e).__name__}") from e


def _lineas_esri(geom: dict):
    ls = [LineString(p) for p in (geom or {}).get("paths") or [] if len(p) >= 2]
    return MultiLineString(ls) if ls else None


def _rotular(feats: list[dict], lon, lat) -> np.ndarray:
    idx = np.full(len(lon), -1, int)
    for k, f in enumerate(feats):
        ge = f["g"]
        o, s, e, n = ge.bounds
        cand = np.flatnonzero((idx < 0) & (lon >= o) & (lon <= e) & (lat >= s) & (lat <= n))
        if not len(cand):
            continue
        shapely.prepare(ge)
        dentro = shapely.intersects_xy(ge, lon[cand], lat[cand])
        idx[cand[dentro]] = k
    return idx


def _rellenar(idx: np.ndarray, xs: np.ndarray, max_m: float) -> np.ndarray:
    """Huecos cortos sin polígono (generalización de los bordes): se reparten entre los vecinos."""
    idx = idx.copy()
    n = len(idx)
    for a, b, val in _tramos(idx):
        if val != -1:
            continue
        largo = xs[b] - xs[a] + (xs[1] - xs[0])
        borde = a == 0 or b == n - 1
        if largo > (2 * max_m if borde else max_m):
            continue
        izq = idx[a - 1] if a > 0 else -1
        der = idx[b + 1] if b + 1 < n else -1
        if izq >= 0 and der >= 0:
            m = (a + b + 1) // 2
            idx[a:m] = izq
            idx[m:b + 1] = der
        elif izq >= 0 or der >= 0:
            idx[a:b + 1] = max(izq, der)
    return idx


def _hay_hueco(mask: np.ndarray, xs: np.ndarray, L: float) -> bool:
    if not mask.any():
        return False
    paso = xs[1] - xs[0]
    largo = mask.sum() * paso
    mayor = max((b - a + 1) * paso for a, b, v in _tramos(mask.astype(int)) if v == 1)
    return largo >= max(60.0, 0.01 * L) and mayor >= 40.0


# --- clasificación de las unidades (TIPO_UNIDAD / CTG_UNIDAD de la carta 1:50 000; palabras si no los trae)
_ROCAS = [
    ("plutonica", r"granit|granodiorit|tonalit|diorit|monzonit|monzogranit|sienit|gabro|norit|adamelit|trondhjemit|aplit|pegmatit|batolit"),
    ("subvolcanica", r"porfid|subvolc|hipabis|dique|microdiorit|microgranit|domo"),
    ("volcanica", r"andesit|basalt|riolit|dacit|traquit|toba|ignimbrit|volcan|piroclast|lava|aglomerad"),
    ("metamorfica", r"esquist|gneis|filit|pizarr|marmol|migmatit|anfibolit|metamorf|metased|milonit|corneana|hornfels|serpentinit"),
    ("sedimentaria", r"arenisc|cuarcit|cuarzoarenit|lutit|limolit|limoarcill|lodolit|caliz|calcar|marga|conglomer|brecha|dolom|arcillit|chert|yeso|evaporit|grauvac"),
    ("deposito", r"grava|arena|limo|bloque|aluvi|coluvi|morren|eolic|fluvi|deposito"),
]
_TRAMAS = [
    ("caliza", r"calcar|caliz|dolom|marmol"),
    ("marga", r"marg"),
    ("lutita", r"lutit|limolit|limoarcill|arcillit|lodolit|pizarr|arcill"),
    ("arenisca", r"arenisc|cuarcit|cuarzoarenit|grauvac"),
    ("conglomerado", r"conglomer|brecha"),
    ("intrusivo", r"granit|granod|diorit|tonalit|monzon|gabro|porfid|sienit"),
    ("volcanico", r"andesit|basalt|riolit|dacit|toba|volcan|piroclas|ignimbrit|traquit|lava"),
    ("esquisto", r"esquist|gneis|filit|migmatit"),
    ("aluvial", r"grava|arena|aluvi|coluvi|morren|fluvi|limo|bloque"),
]
PALETA = {"caliza": (125, 180, 230), "marga": (170, 205, 150), "lutita": (165, 165, 180), "arenisca": (240, 210, 130),
          "conglomerado": (230, 190, 140), "aluvial": (250, 240, 190), "intrusivo": (235, 90, 100),
          "volcanico": (190, 150, 200), "esquisto": (180, 140, 110), "ninguna": (205, 205, 205)}
TIPO_TXT = {"sedimentario": "Sedimentaria", "volcanico": "Volcánica", "metamorfico": "Metamórfica",
            "intrusivo": "Intrusiva (plutónica)", "subvolcanico": "Subvolcánica", "cobertura": "Depósito cuaternario"}
ESP_COBERTURA = [(r"eolic", 15), (r"aluvi", 30), (r"fluvi", 15), (r"coluvi", 10), (r"glaci|morren", 40),
                 (r"lacustr|palustr", 10), (r"marin", 10), (r"bofedal", 5)]


def _primera(texto: str, tabla) -> str | None:
    mejor, pos = None, 10 ** 9
    for clase, rx in tabla:
        m = re.search(rx, texto)
        if m and m.start() < pos:
            mejor, pos = clase, m.start()
    return mejor


def _es_codigo(s: str) -> bool:
    s = s.strip()
    return bool(s) and " " not in s and "-" in s and len(s) <= 18 and bool(re.match(r"^[A-Za-zÑñ]", s))


# Códigos de edad de la carta de INGEMMET (1:50 000 y 1:100 000 integradas), verificados el 28/12/2026 con las edades que
# sí trae la capa: T = TRIÁSICO (Ts-ch = Fm. Chambará, TsJi-p = Gr. Pucará), P = Paleógeno (Pe = Eoceno, Po = Oligoceno),
# N = Neógeno, PE = Pérmico (PEc, PEl…), Cm/Cp = Carbonífero Misisipiano/Pensilvaniano, CA = Cámbrico, NP/MP/PP = Neo-,
# Meso- y Paleoproterozoico. Las MAYÚSCULAS importan (Np = Plioceno, NP = Neoproterozoico). Un código compuesto
# (TsJi, PoNm, CpPEc…) va de la edad más joven de sus partes a la más antigua.
_EDAD_TOK = {
    "Qh": (0.0, 0.0117), "Qp": (0.0117, 2.58), "Q": (0.0, 2.58),
    "Nmp": (2.58, 23.03), "Nm": (5.33, 23.03), "Np": (2.58, 5.33), "N": (2.58, 23.03),
    "Peo": (23.03, 56.0), "Pp": (56.0, 66.0), "Pe": (33.9, 56.0), "Po": (23.03, 33.9), "P": (23.03, 66.0),
    "Kis": (66.0, 145.0), "Ki": (100.5, 145.0), "Ks": (66.0, 100.5), "K": (66.0, 145.0),
    "Jim": (163.5, 201.3), "Jms": (145.0, 174.1), "Ji": (174.1, 201.3), "Jm": (163.5, 174.1), "Js": (145.0, 163.5),
    "J": (145.0, 201.3),
    "Ti": (247.2, 251.9), "Tm": (237.0, 247.2), "Ts": (201.3, 237.0), "T": (201.3, 251.9),
    "PEc": (272.95, 298.9), "PEi": (272.95, 298.9), "PEg": (259.51, 272.95), "PEm": (259.51, 272.95),
    "PEl": (251.9, 259.51), "PEs": (251.9, 259.51), "PE": (251.9, 298.9),
    "Cm": (323.2, 358.9), "Cp": (298.9, 323.2), "CA": (485.4, 538.8), "C": (298.9, 358.9),
    "Di": (393.3, 419.2), "Dm": (382.7, 393.3), "Ds": (358.9, 382.7), "D": (358.9, 419.2),
    "S": (419.2, 443.8),
    "Oms": (443.8, 470.0), "Oi": (470.0, 485.4), "Om": (458.4, 470.0), "Os": (443.8, 458.4), "O": (443.8, 485.4),
    "MNP": (538.8, 1600.0), "NP": (538.8, 1000.0), "MP": (1000.0, 1600.0), "PP": (1600.0, 2500.0),
}
_TOKS = sorted(_EDAD_TOK, key=len, reverse=True)


def _edad_codigo(cod: str):
    """(edad mínima, máxima) en Ma desde el código de la unidad («Ts-ch3» → Triásico superior 201,3–237)."""
    pref = re.match(r"^([A-Za-z]+)", (cod or "").strip())
    if not pref:
        return None, None
    p, i, rangos = pref.group(1), 0, []
    while i < len(p):
        t = next((t for t in _TOKS if p.startswith(t, i)), None)
        if not t:
            break
        rangos.append(_EDAD_TOK[t])
        i += len(t)
    if not rangos:
        return None, None
    return min(a for a, _ in rangos), max(b for _, b in rangos)


def _espesor(a: dict) -> float | None:
    for k in ("GROSOR_M", "GROSOR_I"):
        nums = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", _txt(a.get(k)))]
        nums = [v for v in nums if 1 <= v <= 15000]
        if nums:
            return float(sum(nums) / len(nums))
    return None


def _corto(nombre: str) -> str:
    s = nombre.split(" - ")[-1].strip() if " - " in nombre else nombre.strip()
    for a, b in (("Formación ", "Fm. "), ("Grupo ", "Gr. "), ("Depósito ", "Dep. "), ("Depósitos ", "Dep. "),
                 ("Súper Unidad ", "S.U. "), ("Superunidad ", "S.U. "), ("Miembro ", "Mb. "), ("Complejo ", "Cpo. ")):
        s = s.replace(a, b)
    return s


def clasificar(a: dict, escala: str = "50K") -> dict:
    """Tipo de la unidad para el corte: sedimentario · volcanico · metamorfico (estratificadas: siguen el buzamiento)
    · intrusivo · subvolcanico (cuerpos que cortan) · cobertura (lente cuaternaria)."""
    t = lambda k: _txt(a.get(k))  # noqa: E731
    cands = [t("ETIQUETA"), t("NAME"), t("UNIDAD")]
    codigo = next((c for c in cands if _es_codigo(c)), "") or t("ETIQUETA")
    nombre = next((c for c in (t("UNIDAD"), t("NAME")) if c and not _es_codigo(c)), "") or t("UNIDAD") or codigo or "Unidad sin nombre"
    lito1, lito, desc = t("LITO1"), t("LITOLOGIA"), t("DESCRIP")
    tipo_u, ctg, modo = _norm(t("TIPO_UNIDAD")), _norm(t("CTG_UNIDAD")), _norm(t("MODO_EMPLA"))
    prim = next((p for p in (_primera(_norm(x), _ROCAS) for x in (lito1, lito, desc) if x) if p), None)
    nom = _norm(nombre)
    es_q = bool(re.match(r"^q", codigo.strip().lower())) or nom.startswith("deposito") or ctg.startswith("deposito") or tipo_u == "sedimento"
    volc = tipo_u.startswith("volc") or "volc" in modo or (not tipo_u and prim == "volcanica")
    if es_q and not tipo_u.startswith("plut"):
        tipo = "cobertura"
    elif tipo_u.startswith("plut") or "plut" in modo or ctg in ("super unidad", "superunidad", "pluton", "batolito", "stock") or (not tipo_u and prim == "plutonica"):
        tipo = "intrusivo"
    elif tipo_u.startswith("subvolc") or "subvolc" in modo or (not tipo_u and prim == "subvolcanica"):
        tipo = "subvolcanico"
    elif volc:
        tipo = "volcanico"
    elif tipo_u.startswith("meta") or t("GRADO_META") or t("TIPO_META") or (not tipo_u and prim == "metamorfica"):
        tipo = "metamorfico"
    else:
        tipo = "sedimentario"
    texto = _norm(" . ".join(x for x in (lito1, lito, desc) if x))
    trama = _primera(texto, _TRAMAS) or "ninguna"
    espesor = _espesor(a)
    if tipo == "cobertura":
        if volc or prim == "volcanica":
            trama, espesor = "volcanico", espesor or 60.0
        else:
            trama = "aluvial"
            espesor = next((v for rx, v in ESP_COBERTURA if re.search(rx, nom + " " + texto)), 20.0)
    elif tipo in ("intrusivo", "subvolcanico"):
        trama = "intrusivo"
    elif tipo == "volcanico" and trama not in ("arenisca", "lutita", "caliza", "conglomerado", "marga"):
        trama = "volcanico"
    elif tipo == "metamorfico" and trama not in ("arenisca", "caliza", "lutita"):
        trama = "esquisto"
    edad_cod = False
    try:
        emin, emax = float(a.get("E_MIN_MA")), float(a.get("E_MAX_MA"))
        # 0/0 = la hoja no trae la edad (≈ 20 % de los polígonos de la 1:50 000): NO es «actual»
        if not (0 <= emin <= 5000 and 0 <= emax <= 5000) or (emin == 0 and emax == 0):
            raise ValueError
        emin, emax = min(emin, emax), max(emin, emax)
    except (TypeError, ValueError):
        emin, emax = _edad_codigo(codigo)
        edad_cod = emin is not None
    return {"escala": escala, "codigo": codigo, "nombre": nombre, "corto": _corto(nombre), "tipo": tipo,
            "trama": trama, "emin": emin, "emax": emax, "edad_cod": edad_cod, "espesor": espesor,
            "lito": lito1 or lito or desc[:140], "estrat": tipo in ("sedimentario", "volcanico", "metamorfico")}


def tipo_falla(a: dict) -> dict:
    try:
        codi = int(float(a.get("CODI") or a.get("TIPO") or 0))
    except (TypeError, ValueError):
        codi = 0
    s = _norm(FALLAS.get(codi, ""))
    if "lineamiento" in s:
        return {"tipo": "lineamiento", "v": 0, "h": 0, "certeza": "inferida", "codi": codi}
    v = 1 if "inversa" in s else -1 if "normal" in s else 0
    h = 1 if "dextral" in s else -1 if "sinestral" in s else 0
    bajo = "bajo angulo" in s
    cin = _norm(_txt(a.get("CINEMATICA"))).replace(" ", "")
    partes = re.findall(r"nx|ix|dx|sx|normal|inversa|dextral|sinestral", cin)
    if partes:
        v2 = h2 = 0
        for pt in partes:
            pt = {"normal": "nx", "inversa": "ix", "dextral": "dx", "sinestral": "sx"}.get(pt, pt)
            dv, dh = {"nx": (-1, 0), "ix": (1, 0), "dx": (0, 1), "sx": (0, -1)}[pt]
            v2, h2 = v2 or dv, h2 or dh
        v, h = v2 or v, h2 or h
    if v and h:
        tipo = ("normal" if v < 0 else "inversa") + ("_dextral" if h > 0 else "_sinestral")
    elif v:
        tipo = ("normal" if v < 0 else "inversa") + ("_bajo" if bajo else "")
    elif h:
        tipo = "dextral" if h > 0 else "sinestral"
    else:
        tipo = "indeterminada"
    certeza = "cubierta" if "cubiert" in s else "inferida" if "inferid" in s else "observada"
    return {"tipo": tipo, "v": v, "h": h, "certeza": certeza, "activa": "activa" in s, "codi": codi}


def tipo_pliegue(a: dict) -> dict:
    try:
        codi = int(float(a.get("CODI") or a.get("TIPO") or 0))
    except (TypeError, ValueError):
        codi = 0
    nom = PLIEGUES.get(codi, "")
    s = _norm(nom)
    tipo = ("anticlinal" if "anticlinal" in s else "sinclinal" if "sinclinal" in s else "monoclinal" if "monoclinal" in s
            else "otro")
    mod = next((m for m in ("volcado", "acostado", "invertido") if m in s), None)
    certeza = "cubierto" if "cubiert" in s else "inferido" if "inferid" in s else "definido"
    return {"tipo": tipo, "mod": mod, "certeza": certeza, "codi": codi, "nombre_tipo": nom or "Pliegue"}


# ------------------------------------------------------------------ colores de las unidades
def _paleta(u: dict) -> tuple:
    base = PALETA.get(u["trama"], PALETA["ninguna"])
    h = _semilla(u["nombre"])
    return tuple(int(np.clip(c + ((h >> (8 * i)) & 0xFF) / 255 * 36 - 18, 0, 255)) for i, c in enumerate(base))


def _colores(lin: Linea, unidades: list[dict]):
    """Color de cada unidad = el que GEOCATMIN DIBUJA (mediana alrededor de puntos interiores cerca de la línea);
    si no hay imagen (sin conexión, pruebas), la paleta por tipo de roca."""
    for esc, serv, capa in (("50K", SERV50, 7), ("100K", SERV100, 6)):
        us = [u for u in unidades if u["escala"] == esc]
        if not us:
            continue
        X0, Y0 = min(lin.E1, lin.E2) - 400, min(lin.N1, lin.N2) - 400
        X1, Y1 = max(lin.E1, lin.E2) + 400, max(lin.N1, lin.N2) + 400
        esc_px = max(X1 - X0, Y1 - Y0) / 1100
        W, H = max(64, int((X1 - X0) / esc_px)), max(64, int((Y1 - Y0) / esc_px))
        img = _exportar(f"{g.BASE}/{serv}/MapServer/export", (X0, Y0, X1, Y1), lin.epsg, (W, H), layers=f"show:{capa}")
        if img is None:
            continue
        a = np.asarray(img)
        franja = lin.utm.buffer(250)
        for u in us:
            vals = []
            for ge in u["geoms"][:8]:
                try:
                    pz = lin.a_utm_geom(ge).intersection(franja)
                except Exception:  # noqa: BLE001
                    continue
                piezas = list(getattr(pz, "geoms", [pz]))
                for p in sorted(piezas, key=lambda q: -q.area)[:4]:
                    if p.is_empty or p.area < 1:
                        continue
                    pt = p.representative_point()
                    cx, cy = int((pt.x - X0) / esc_px), int((Y1 - pt.y) / esc_px)
                    ven = a[max(0, cy - 4):cy + 5, max(0, cx - 4):cx + 5].reshape(-1, 4)
                    ven = ven[ven[:, 3] > 200]
                    if len(ven) >= 6:
                        vals.append(np.median(ven[:, :3], axis=0))
            if vals:
                u["rgb"] = tuple(int(v) for v in np.median(np.array(vals), axis=0))


def _distinguir(unidades: list[dict]):
    """INGEMMET pinta varias unidades casi del mismo color (Chimú, Santa, Carhuaz y Farrat en verde): en el corte se
    aclara u oscurece el tono de las que se parecen a otra ya pintada, conservando el matiz de la carta."""
    puestos: list[np.ndarray] = []
    orden = sorted(unidades, key=lambda u: (_edad(u) is None, -(_edad(u) or 0)))
    for u in orden:
        base = np.array(u["rgb"], float)
        elegido = base
        for f in (0.0, 0.32, -0.28, 0.55, -0.45, 0.72, 0.18, -0.15):
            c = base + (255 - base) * f if f >= 0 else base * (1 + f)
            if all(np.linalg.norm(c - p) >= 38 for p in puestos):
                elegido = c
                break
        u["rgb"] = tuple(int(round(v)) for v in np.clip(elegido, 0, 255))
        puestos.append(np.array(u["rgb"], float))


# ------------------------------------------------------------------ recopilación (con caché)
_CACHE: dict[tuple, tuple[float, dict]] = {}
_CANDADO = threading.Lock()
_TTL = 3600


def _datos(lin: Linea) -> dict:
    clave = tuple(round(v, 6) for p in lin.coords for v in p)
    ahora = time.time()
    with _CANDADO:
        if clave in _CACHE and ahora - _CACHE[clave][0] < _TTL:
            return _CACHE[clave][1]
    D = _recopilar(lin)
    if D.get("fallo"):            # GEOCATMIN no respondió en algo: no se guarda (el siguiente pedido vuelve a consultar)
        return D
    with _CANDADO:
        if len(_CACHE) >= 6:
            for k in sorted(_CACHE, key=lambda k: _CACHE[k][0])[:len(_CACHE) - 5]:
                _CACHE.pop(k, None)
        _CACHE[clave] = (ahora, D)
    return D


def _recopilar(lin: Linea) -> dict:
    avisos: list[str] = []
    fallo = False
    n = int(np.clip(lin.L / 8.0, 300, 2400)) + 1
    xs, lon, lat, zt = _topografia(lin, n)
    corr = lin.corredor(25.0)
    fuentes = []
    try:
        f50, fu = _consultar(SERV50, 7, corr, 40, "50K")
        fuentes.append(f"INGEMMET 1:50 000 ({fu})")
    except SinRespuesta:
        f50 = []
        fallo = True
        avisos.append("La carta 1:50 000 no respondió: la geología sale de la 1:100 000.")
    idx = _rotular(f50, lon, lat)
    feats = [("50K", f) for f in f50]
    if _hay_hueco(idx < 0, xs, lin.L):
        try:
            f100, fu = _consultar(SERV100, 6, corr, 25, "100K")
            i100 = _rotular(f100, lon, lat)
            sel = (idx < 0) & (i100 >= 0)
            if sel.any():
                idx[sel] = i100[sel] + len(feats)
                feats += [("100K", f) for f in f100]
                fuentes.append(f"INGEMMET 1:100 000 ({fu}) en los tramos sin 1:50 000")
        except SinRespuesta:
            if not f50:
                raise SinRespuesta("GEOCATMIN no respondió (geología 1:50 000 y 1:100 000).") from None
            fallo = True
            avisos.append("Un tramo sin carta 1:50 000 quedó sin geología (la 1:100 000 no respondió).")
    idx = _rellenar(idx, xs, 80.0)
    claves: dict[tuple, int] = {}
    unidades: list[dict] = []
    f2u = np.full(max(len(feats), 1), -1, int)
    for k, (esc, f) in enumerate(feats):
        if not (idx == k).any():
            continue
        info = clasificar(f["a"], esc)
        cl = (esc, info["codigo"], _norm(info["nombre"]))
        if cl not in claves:
            claves[cl] = len(unidades)
            unidades.append({**info, "id": len(unidades), "geoms": []})
        u = claves[cl]
        f2u[k] = u
        unidades[u]["geoms"].append(f["g"])
    usup = np.where(idx >= 0, f2u[np.maximum(idx, 0)], -1)
    if (usup < 0).mean() > 0.5:
        avisos.append("Más de la mitad de la línea no tiene carta geológica.")
    for u in unidades:
        u["rgb"] = _paleta(u)
    try:
        _colores(lin, unidades)
    except Exception:  # noqa: BLE001  (sin imagen: paleta)
        pass
    _distinguir(unidades)
    # estructuras de la carta 1:50 000
    puntos, fallas, pliegues = [], [], []
    try:
        f0, _ = _consultar(SERV50, 0, lin.corredor(RADIO_UNIDAD), 40, None)
        for f in f0:
            ge = f["g"]
            p = estructuras.punto(f["a"], {"x": ge.x, "y": ge.y} if ge.geom_type == "Point" else None)
            if p:
                puntos.append(p)
    except SinRespuesta:
        fallo = True
        avisos.append("No se pudieron leer las medidas de rumbo y buzamiento de INGEMMET (GEOCATMIN).")
    try:
        fallas = [f for f in _consultar(SERV50, 2, lin.corredor(60.0), 40, None)[0] if f["g"].geom_type.endswith("LineString")]
    except SinRespuesta:
        fallo = True
        avisos.append("No se pudieron leer las fallas de la carta (GEOCATMIN).")
    try:
        pliegues = [f for f in _consultar(SERV50, 3, lin.corredor(RADIO_UNIDAD), 40, None)[0] if f["g"].geom_type.endswith("LineString")]
    except SinRespuesta:
        fallo = True
        avisos.append("No se pudieron leer los ejes de pliegue de la carta (GEOCATMIN).")
    return {"xs": xs, "lon": lon, "lat": lat, "zt": zt, "usup": usup, "unidades": unidades, "puntos": puntos,
            "fallas": fallas, "pliegues": pliegues, "fuentes": fuentes, "avisos": avisos, "fallo": fallo}


# ------------------------------------------------------------------ estructuras en el corte
def _cruces(items: list[dict], lin: Linea) -> list[dict]:
    out = []
    for it in items:
        try:
            gu = lin.a_utm_geom(it["g"])
            inter = gu.intersection(lin.utm)
        except Exception:  # noqa: BLE001
            continue
        pts = [p for p in getattr(inter, "geoms", [inter]) if p.geom_type == "Point" and not p.is_empty]
        vistos: list[float] = []
        for p in pts:
            d = float(lin.proyectar(p.x, p.y)[0])
            if any(abs(d - v) < 5 for v in vistos):
                continue
            vistos.append(d)
            out.append({**it, "d": min(max(d, 0.0), lin.L), "E": p.x, "N": p.y, "az_traza": _rumbo_local(gu, p),
                        "gu": gu})
    return sorted(out, key=lambda c: c["d"])


def _rumbo_local(gu, p) -> float:
    mejor, dist = 0.0, 1e18
    for ls in getattr(gu, "geoms", [gu]):
        cs = list(ls.coords)
        for (x0, y0), (x1, y1) in zip(cs[:-1], cs[1:]):
            seg = LineString([(x0, y0), (x1, y1)])
            dd = seg.distance(p)
            if dd < dist and (x1 != x0 or y1 != y0):
                dist, mejor = dd, math.degrees(math.atan2(x1 - x0, y1 - y0)) % 180
    return mejor


def _edad(u: dict) -> float | None:
    return None if u.get("emin") is None else (u["emin"] + (u["emax"] if u.get("emax") is not None else u["emin"])) / 2


class Seccion:
    """Construcción del corte (ver el encabezado del módulo)."""

    def __init__(self, q: dict, ancho_max: int = ANCHO_MAX, alto_max: int = ALTO_MAX):
        self.lin = Linea(q.get("linea") or [])
        self.ev = float(np.clip(float(q.get("ev") or 1), 1, 10))
        self.corredor = float(np.clip(float(q.get("corredor") or CORREDOR_DEF), 100, 5000))
        prof = q.get("profundidad")
        self.prof = None if prof in (None, "", 0, "0") else float(np.clip(float(prof), 50, 20000))
        self.letra = (re.sub(r"[^A-Z]", "", str(q.get("letra") or "A").upper()) or "A")[:1]
        D = _datos(self.lin)
        self.D = D
        self.avisos = list(D["avisos"])
        self.U = [dict(u) for u in D["unidades"]]
        self.xs, self.zt, self.usup = D["xs"], D["zt"], D["usup"]
        self.estrat = np.array([u["estrat"] for u in self.U] + [False], bool)
        self._escala(ancho_max, alto_max)
        self._estructuras()
        self._construir()

    # --- escala y grilla
    def _escala(self, Wmax: int, Hmax: int):
        L, zt, ev = self.lin.L, self.zt, self.ev
        zmin, ztop = float(zt.min()), float(zt.max())
        rel = max(ztop - zmin, 1.0)
        zmax = ztop + max(0.08 * rel, 0.01 * L, 10.0)
        prof = self.prof or max(500.0, 0.3 * L)
        base = math.floor((zmin - prof) / 100) * 100
        elegido = None
        for N in ESCALAS:
            w, h = L * PPM / N, (zmax - base) * ev * PPM / N
            if w > Wmax:
                continue
            if h <= Hmax:
                elegido = (N, base)
                break
            if not self.prof:     # profundidad automática: se acorta para que quepa a esta escala
                b2 = zmax - Hmax * N / (ev * PPM)
                if zmin - b2 >= max(150.0, 0.12 * L):
                    elegido = (N, math.ceil(b2 / 10) * 10)
                    break
        if elegido is None:
            N = max(L * PPM / Wmax, (zmax - base) * ev * PPM / Hmax)
            N = math.ceil(N / 1000) * 1000 if N > 5000 else math.ceil(N / 100) * 100
            elegido = (N, base)
        self.N, self.base, self.zmax = elegido[0], float(elegido[1]), float(zmax)
        self.ppm = PPM / self.N
        self.Wp = max(int(round(L * self.ppm)), 50)
        self.Hp = max(int(round((self.zmax - self.base) * ev * self.ppm)), 50)
        self.W2, self.H2 = self.Wp * SS, self.Hp * SS
        self.X = (np.arange(self.W2) + 0.5) / self.W2 * L
        self.Z = self.zmax - (np.arange(self.H2) + 0.5) / self.H2 * (self.zmax - self.base)
        self.zt_c = np.interp(self.X, self.xs, self.zt)
        self.sx = self.W2 / L                    # px (2×) por metro horizontal
        self.sy = self.H2 / (self.zmax - self.base)
        self.dz = (self.zmax - self.base) / self.H2

    def zs(self, d):
        return np.interp(d, self.xs, self.zt)

    # --- medidas, fallas y pliegues
    def _estructuras(self):
        lin, L, az, U = self.lin, self.lin.L, self.lin.az, self.U
        D = self.D
        self.fallas = []
        n_lin = 0
        for c in _cruces(D["fallas"], lin):
            tf = tipo_falla(c["a"])
            if tf["tipo"] == "lineamiento":
                n_lin += 1
                continue
            self.fallas.append({**c, **tf})
        if n_lin:
            self.avisos.append(f"{n_lin} lineamiento(s) de la carta cruzan la línea: no se dibujan como fallas.")
        self.pliegues = []
        for c in _cruces(D["pliegues"], lin):
            tp = tipo_pliegue(c["a"])
            self.pliegues.append({**c, **tp})
        self.pl_utm = [lin.a_utm_geom(p["g"]) for p in D["pliegues"]]
        self._buz_fallas()
        self.cod_s = self.codigos(self.xs, self.zt)
        self._actitudes()

    def _lado(self, k: int, X, Z):
        F = self.fallas[k]
        t = math.radians(F["theta"])
        return (math.cos(t) * (np.asarray(Z) - F["z"]) + math.sin(t) * (np.asarray(X) - F["d"])) > 0

    def codigos(self, X, Z):
        c = np.zeros(np.broadcast(np.asarray(X), np.asarray(Z)).shape, np.int64)
        for k in range(len(self.fallas)):
            c |= self._lado(k, X, Z).astype(np.int64) << k
        return c

    def _buz_fallas(self):
        lin, az = self.lin, self.lin.az
        pts_falla = [p for p in self.D["puntos"] if p["tipo"] == "falla" and p.get("buz") is not None]
        for k, F in enumerate(self.fallas):
            F["n"] = k + 1
            F["z"] = float(self.zs(F["d"]))
            rf = F["az_traza"]
            perp = [(rf + 90) % 360, (rf + 270) % 360]
            buz, dirb, criterio = None, None, ""
            # 1) plano de falla medido por INGEMMET a ≤ 800 m, con rumbo parecido a la traza
            Ep, Np = None, None
            if pts_falla:
                Ep, Np = lin.a_utm.transform([p["lon"] for p in pts_falla], [p["lat"] for p in pts_falla])
                dd = np.hypot(np.asarray(Ep) - F["E"], np.asarray(Np) - F["N"])
                for i in np.argsort(dd):
                    if dd[i] > 800:
                        break
                    p = pts_falla[i]
                    if _dif(p["rumbo"] % 180, rf) <= 30 or _dif(p["rumbo"] % 180 + 180, rf) <= 30:
                        buz, dirb = float(p["buz"]), dir_buzamiento(p["rumbo"], p["dir"])
                        criterio = f"plano de falla medido a {dd[i]:.0f} m"
                        break
            if buz is None:
                buz = float(BUZ_FALLA.get(F["tipo"], 80))
                # la vergencia solo sirve en fallas de tipo conocido (en las indefinidas INGEMMET la anota igual)
                ver = VERGENCIA_AZ.get(_txt(F["a"].get("VERGENCIA"))) if F["v"] else None
                if ver is not None:
                    cand = (ver + 180) % 360 if F["v"] > 0 else ver
                    mejor = min(perp, key=lambda p_: _dif(p_, cand))
                    if _dif(mejor, cand) <= 45:
                        dirb, criterio = mejor, "vergencia de INGEMMET"
                if dirb is None:
                    jl, jd = self._edad_lados(F["d"])
                    if jl is not None and jd is not None and abs(jl - jd) > 0.5:
                        joven_der = jd < jl
                        # normal (o sin dato): el bloque colgante es el lado más joven; inversa: el más antiguo
                        hacia_der = joven_der if F["v"] <= 0 else not joven_der
                        dirb = max(perp, key=lambda p_: math.cos(math.radians(p_ - az)) * (1 if hacia_der else -1))
                        criterio = "edades a cada lado (" + ("colgante más joven" if F["v"] <= 0 else "colgante más antiguo") + ")"
                if dirb is None:
                    if F["tipo"] == "indeterminada" or F["h"]:
                        buz, dirb, criterio = 90.0, perp[0], "sin dato del sentido: vertical"
                    else:
                        dirb, criterio = perp[0], "sentido supuesto"
            F["buz"], F["dir_buz"], F["criterio"] = buz, dirb, criterio
            ap = buz_aparente(buz, dirb, az)
            F["theta"] = float(np.clip(ap, -90, 90)) if abs(ap) < 89.5 else math.copysign(90.0, ap if ap else 1)
            F["aparente"] = ap
            F["etiqueta"] = f"F{k + 1}"
            F["nombre_tipo"] = NOMBRE_FALLA.get(F["tipo"], "Falla")
            F["sistema"] = _txt(F["a"].get("NOMBRE")) or _txt(F["a"].get("SISTEMA"))

    def _edad_lados(self, d: float):
        xs, U = self.xs, self.U
        res = []
        for m in ((xs >= d - 500) & (xs < d - 20), (xs > d + 20) & (xs <= d + 500)):
            eds = [_edad(U[u]) for u in self.usup[m] if u >= 0 and _edad(U[u]) is not None]
            res.append(float(np.median(eds)) if eds else None)
        return res[0], res[1]

    def _actitudes(self):
        lin, L, az, U, D = self.lin, self.lin.L, self.lin.az, self.U, self.D
        por_nombre: dict[str, int] = {}
        for u in U:
            por_nombre.setdefault(_norm(u["nombre"]), u["id"])
        pts = [p for p in D["puntos"] if p["tipo"] in ("estrato", "horizontal", "vertical", "invertido", "foto", "foliacion")]
        self.medidas, cands = [], []
        if pts:
            E, N = lin.a_utm.transform([p["lon"] for p in pts], [p["lat"] for p in pts])
            dd, ss = lin.proyectar(np.asarray(E), np.asarray(N))
        for i, p in enumerate(pts):
            uid = por_nombre.get(_norm(p["unidad"]))
            if uid is not None and U[uid]["tipo"] in ("intrusivo", "subvolcanico", "cobertura"):
                continue
            buz = 0.0 if p["tipo"] == "horizontal" else 90.0 if p["tipo"] == "vertical" else p.get("buz")
            if buz is None:
                continue
            buz = float(buz)
            dirb = dir_buzamiento(p["rumbo"], p["dir"])
            d, s = float(dd[i]), float(ss[i])
            beta = _beta(p["rumbo"], az)
            if p["tipo"] == "horizontal" or buz == 0 or beta < BETA_MIN:
                dp, proy = d, "perpendicular"
            else:
                a_ = math.radians(p["rumbo"] - az)
                dp, proy = d - s * math.cos(a_) / math.sin(a_), "por el rumbo"
            rec = {"tipo": p["tipo"], "nombre_tipo": p["nombre"], "unidad": p["unidad"], "uid": uid, "rumbo": p["rumbo"],
                   "buz": buz, "dir_txt": p["dir"], "dir_az": dirb, "aparente": buz_aparente(buz, dirb, az),
                   "d0": d, "s": s, "proy": proy, "lat": p["lat"], "lon": p["lon"], "E": float(E[i]), "N": float(N[i]),
                   "invertido": p["tipo"] == "invertido"}
            cands.append(rec)
            if abs(s) <= self.corredor and -0.02 * L <= dp <= 1.02 * L:
                if p["tipo"] == "foliacion":
                    us = self.usup[int(np.clip(np.searchsorted(self.xs, dp), 0, len(self.xs) - 1))]
                    if not ((uid is not None and U[uid]["tipo"] == "metamorfico") or (us >= 0 and U[us]["tipo"] == "metamorfico")):
                        continue
                self.medidas.append({**rec, "d": float(np.clip(dp, 0, L)), "origen": "directa"})
        # tramos estratificados sin medidas → la más cercana de la MISMA unidad (≤ 6 km)
        for a, b, u in _tramos(self.usup):
            if u < 0 or not U[u]["estrat"]:
                continue
            d0, d1 = self.xs[a], self.xs[b]
            if d1 - d0 < max(150.0, 0.02 * L) or any(d0 <= m["d"] <= d1 for m in self.medidas):
                continue
            mid = (d0 + d1) / 2
            Em, Nm = lin.punto(mid)
            mejor, dist = None, RADIO_UNIDAD
            for r in cands:
                if r["uid"] != u or r["tipo"] == "foliacion" and U[u]["tipo"] != "metamorfico":
                    continue
                dk = math.hypot(r["E"] - float(Em), r["N"] - float(Nm))
                if dk < dist:
                    mejor, dist = r, dk
            if mejor is None:
                continue
            seg = LineString([(mejor["E"], mejor["N"]), (float(Em), float(Nm))])
            cortes = 0
            for pg in self.pl_utm:
                try:
                    it = seg.intersection(pg)
                except Exception:  # noqa: BLE001
                    continue
                cortes += len([x for x in getattr(it, "geoms", [it]) if x.geom_type == "Point" and not x.is_empty])
            dirb = (mejor["dir_az"] + 180) % 360 if cortes % 2 else mejor["dir_az"]
            self.medidas.append({**mejor, "dir_az": dirb, "aparente": buz_aparente(mejor["buz"], dirb, az), "d": float(mid),
                                 "origen": "misma", "km": dist / 1000, "volteada": bool(cortes % 2),
                                 "proy": f"misma unidad a {_num(dist / 1000, 1)} km" + (", invertida (eje de pliegue)" if cortes % 2 else "")})
        self.medidas.sort(key=lambda m: m["d"])
        for k, m in enumerate(self.medidas):
            m["n"] = k + 1
        # ejes de pliegue: charnela y flanco espejo
        self.ejes = []
        for P in self.pliegues:
            if P["tipo"] not in ("anticlinal", "sinclinal"):
                continue
            cod = self.cod_s[int(np.clip(np.searchsorted(self.xs, P["d"]), 0, len(self.xs) - 1))]
            mism = [m for m in self.medidas if self.cod_d(m["d"]) == cod]
            otros = sorted([q["d"] for q in self.pliegues if q is not P] + self._bordes_bloque(cod))
            izq = max([v for v in otros if v < P["d"] - 1] + [0.0])
            der = min([v for v in otros if v > P["d"] + 1] + [L])
            li = [m["aparente"] for m in mism if izq < m["d"] < P["d"]]
            ld = [m["aparente"] for m in mism if P["d"] < m["d"] < der]
            sg = -1.0 if P["tipo"] == "anticlinal" else 1.0       # flanco izquierdo: anticlinal buza hacia A (−)
            delta = max(min(max(300.0, 0.05 * L), (P["d"] - izq) / 2, (der - P["d"]) / 2), 1.0)
            if not P["mod"]:
                self.ejes.append({"d": P["d"], "aparente": 0.0, "origen": "eje", "cod": cod})
            if not li:
                mag = float(np.median(np.abs(ld))) if ld else 25.0
                self.ejes.append({"d": max(P["d"] - delta, 0.0), "aparente": sg * mag, "origen": "eje", "cod": cod})
            if not ld:
                mag = float(np.median(np.abs(li))) if li else 25.0
                self.ejes.append({"d": min(P["d"] + delta, L), "aparente": -sg * mag, "origen": "eje", "cod": cod})
        if not self.medidas and not self.ejes:
            self.avisos.append("No hay medidas de rumbo y buzamiento cerca de la línea: las capas se dibujan horizontales (supuesto).")

    def cod_d(self, d: float) -> int:
        return int(self.cod_s[int(np.clip(np.searchsorted(self.xs, d), 0, len(self.xs) - 1))])

    def _bordes_bloque(self, cod: int) -> list[float]:
        dentro = self.cod_s == cod
        cambios = np.flatnonzero(dentro[1:] != dentro[:-1])
        return [float(self.xs[i]) for i in cambios]

    # --- pliegue similar por bloque
    def _theta(self, cod) -> np.ndarray:
        """θ(x) (°) en las columnas del corte para el bloque `cod` (None = todas las medidas)."""
        act = [(m["d"], m["aparente"]) for m in self.medidas if cod is None or self.cod_d(m["d"]) == cod]
        act += [(e["d"], e["aparente"]) for e in self.ejes if cod is None or e["cod"] == cod]
        if not act and cod is not None:
            return self._theta(None)
        if not act:
            return np.zeros(self.W2)
        act.sort()
        d = np.array([a for a, _ in act])
        v = np.clip(np.array([b for _, b in act]), -MAX_TH, MAX_TH)
        # posiciones repetidas: promedio
        du, inv = np.unique(np.round(d, 1), return_inverse=True)
        vm = np.bincount(inv, weights=v) / np.bincount(inv)
        return np.interp(self.X, du, vm)

    def _bloque(self, cod):
        if cod in self._bloques:
            return self._bloques[cod]
        th = self._theta(cod)
        pend = np.tan(np.radians(th))
        f = np.zeros_like(pend)
        f[1:] = -np.cumsum(0.5 * (pend[1:] + pend[:-1]) * np.diff(self.X))
        f -= np.interp(0.0, self.X, f)
        fs = np.interp(self.xs, self.X, f)
        B = {"id": len(self._bloques), "cod": cod, "th": th, "f": f, "fs": fs}
        B["entradas"], B["propias"] = self._entradas(cod, fs)
        B["capas"] = self._columna(cod, fs)
        self._bloques[cod] = B
        return B

    def _entradas(self, cod, fs):
        """Contactos de la superficie (en nivel c = z − f) del bloque, agrupados por franjas de nivel."""
        xs, usup = self.xs, self.usup
        es = (usup >= 0) & self.estrat[np.where(usup >= 0, usup, -1)]
        dentro = es & ((self.cod_s == cod) if cod is not None else True)
        propias = bool(dentro.any())
        if not propias:
            dentro = es
        G = self.zt - fs
        i = np.flatnonzero(dentro)
        if len(i) < 2:
            return None, propias
        # pares consecutivos dentro del bloque (y puentes sobre coberturas, intrusivos o huecos ≤ 25 % del perfil)
        j = i[1:]
        i0 = i[:-1]
        ok = (xs[j] - xs[i0]) <= max(0.25 * self.lin.L, 3 * (xs[1] - xs[0]))
        if cod is not None and propias:
            ok &= (self.cod_s[i0] == cod) & (self.cod_s[j] == cod)
        i0, j = i0[ok], j[ok]
        if not len(i0):
            return None, propias
        G0, G1, U0, U1, x0, x1 = G[i0], G[j], usup[i0], usup[j], xs[i0], xs[j]
        lo, hi = np.minimum(G0, G1), np.maximum(G0, G1)
        c0 = self.base - 2e5
        b_lo = np.floor((lo - c0) / self.dz).astype(np.int64)
        b_hi = np.floor((hi - c0) / self.dz).astype(np.int64)
        cnt = b_hi - b_lo + 1
        if cnt.sum() > 8_000_000:          # salvaguarda de memoria (no pasa con líneas de ≤ 30 km)
            raise ValueError("La sección es demasiado detallada para dibujarla: acorte la línea o baje la exageración vertical.")
        rep = np.repeat(np.arange(len(i0)), cnt)
        off = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        bins = b_lo[rep] + off
        cb = c0 + (bins + 0.5) * self.dz
        den = (G1 - G0)[rep]
        frac = np.where(np.abs(den) > 1e-9, (cb - G0[rep]) / np.where(np.abs(den) > 1e-9, den, 1.0), 0.5)
        frac = np.clip(frac, 0, 1)
        U = np.where(frac < 0.5, U0[rep], U1[rep])
        Xe = x0[rep] + frac * (x1 - x0)[rep]
        KX = 4.0 * self.lin.L + 10.0
        keys = bins.astype(np.float64) * KX + Xe
        orden = np.argsort(keys, kind="stable")
        return {"keys": keys[orden], "bins": bins[orden], "X": Xe[orden], "U": U[orden], "c0": c0, "KX": KX}, propias

    def _buscar(self, E, c, X):
        """Unidad del contacto de igual nivel más cercano en x (−2 = ninguno)."""
        if E is None or not len(c):
            return np.full(len(c), -2, np.int32)
        b = np.floor((c - E["c0"]) / self.dz).astype(np.int64)
        k = b.astype(np.float64) * E["KX"] + X
        pos = np.searchsorted(E["keys"], k)
        n = len(E["keys"])
        pl, pr = np.clip(pos - 1, 0, n - 1), np.clip(pos, 0, n - 1)
        okl, okr = E["bins"][pl] == b, E["bins"][pr] == b
        dl = np.where(okl, np.abs(E["X"][pl] - X), np.inf)
        dr = np.where(okr, np.abs(E["X"][pr] - X), np.inf)
        use = np.where(dl <= dr, pl, pr)
        return np.where(okl | okr, E["U"][use], -2).astype(np.int32)

    def _orden(self) -> list[int]:
        """Unidades estratificadas de la más joven a la más antigua (edad de la carta; contactos para desempatar)."""
        if hasattr(self, "_orden_c"):
            return self._orden_c
        U = self.U
        ids = sorted({int(u) for u in self.usup if u >= 0 and U[u]["estrat"]})
        votos: dict[tuple[int, int], int] = {}
        th = self._theta(None)
        pend = np.tan(np.radians(th))
        f = np.zeros_like(pend)
        f[1:] = -np.cumsum(0.5 * (pend[1:] + pend[:-1]) * np.diff(self.X))
        G = self.zt - np.interp(self.xs, self.X, f)
        for a, b, u in _tramos(self.usup):
            if b + 1 < len(self.usup):
                v = int(self.usup[b + 1])
                if u >= 0 and v >= 0 and u != v and U[u]["estrat"] and U[v]["estrat"]:
                    ga = float(np.median(G[max(a, b - 8):b + 1]))
                    gb = float(np.median(G[b + 1:b + 10]))
                    arriba, abajo = (u, v) if ga > gb else (v, u)
                    votos[(arriba, abajo)] = votos.get((arriba, abajo), 0) + 1
        con = [i for i in ids if _edad(U[i]) is not None]
        sin = [i for i in ids if _edad(U[i]) is None]
        orden = sorted(con, key=lambda i: (_edad(U[i]), U[i].get("emax") or 0))
        for i in sin:     # sin edad: junto a la unidad con la que hace contacto
            pos = len(orden)
            for (ar, ab), n_ in votos.items():
                if ar == i and ab in orden:
                    pos = min(pos, orden.index(ab))
                elif ab == i and ar in orden:
                    pos = min(pos, orden.index(ar) + 1)
            orden.insert(pos, i)
        for _ in range(len(orden)):     # edades que se pisan (p. ej. Pariatambo / Chúlec): mandan los contactos
            cambio = False
            for k in range(len(orden) - 1):
                a_, b_ = orden[k], orden[k + 1]
                if votos.get((b_, a_), 0) > votos.get((a_, b_), 0) and abs((_edad(U[a_]) or 0) - (_edad(U[b_]) or 0)) < 8:
                    orden[k], orden[k + 1] = b_, a_
                    cambio = True
            if not cambio:
                break
        self._orden_c = orden
        return orden

    def _columna(self, cod, fs):
        """Capas (lo, hi, unidad) en nivel c para completar lo que no se proyecta (fuera del rango expuesto)."""
        U, usup = self.U, self.usup
        es = (usup >= 0) & self.estrat[np.where(usup >= 0, usup, -1)]
        m = es & ((self.cod_s == cod) if cod is not None else True)
        if not m.any():
            m = es
        if not m.any():
            return []
        G = self.zt - fs
        pres = sorted({int(u) for u in usup[m]}, key=lambda u: -float(np.median(G[m & (usup == u)])))
        rango = {u: (float(G[m & (usup == u)].min()), float(G[m & (usup == u)].max())) for u in pres}
        lim = []      # límites entre unidades consecutivas (de arriba hacia abajo)
        for a, b in zip(pres[:-1], pres[1:]):
            lim.append((rango[a][0] + rango[b][1]) / 2)
        capas = []
        for k, u in enumerate(pres):
            hi = lim[k - 1] if k > 0 else math.inf
            lo = lim[k] if k < len(lim) else -math.inf
            capas.append([lo, hi, u])
        orden = self._orden()
        esp = lambda u: U[u].get("espesor")  # noqa: E731
        # hacia abajo: base de la última unidad y las más antiguas
        ub = pres[-1]
        if esp(ub):
            techo = lim[-1] if lim else rango[ub][1]
            capas[-1][0] = min(techo - esp(ub), rango[ub][0])
            nivel = capas[-1][0]
            sig = [u for u in (orden[orden.index(ub) + 1:] if ub in orden else []) if u not in pres]
            for u in sig:
                e = esp(u)
                capas.append([nivel - e if e else -math.inf, nivel, u])
                if not e:
                    break
                nivel -= e
            capas[-1][0] = -math.inf
        # hacia arriba
        ut = pres[0]
        if esp(ut):
            piso = lim[0] if lim else rango[ut][0]
            capas[0][1] = max(piso + esp(ut), rango[ut][1])
            nivel = capas[0][1]
            ant = [u for u in (orden[:orden.index(ut)][::-1] if ut in orden else []) if u not in pres]
            arriba = []
            for u in ant:
                e = esp(u)
                arriba.append([nivel, nivel + e if e else math.inf, u])
                if not e:
                    break
                nivel += e
            if arriba:
                arriba[-1][1] = math.inf
                capas = arriba[::-1] + capas
            else:
                capas[0][1] = math.inf
        return capas

    @staticmethod
    def _por_columna(capas, c):
        out = np.full(len(c), -2, np.int32)
        if not capas:
            return out
        libre = np.ones(len(c), bool)
        for lo, hi, u in capas:
            m = libre & (c >= lo) & (c < hi)
            out[m] = u
            libre &= ~m
        if libre.any():
            dist = np.stack([np.where(c[libre] < lo, lo - c[libre], np.where(c[libre] >= hi, c[libre] - hi, 0)) for lo, hi, _ in capas])
            out[libre] = np.array([u for _, _, u in capas])[np.argmin(dist, axis=0)]
        return out

    # --- construcción completa
    def _construir(self):
        H2, W2, X, Z = self.H2, self.W2, self.X, self.Z
        self._bloques: dict = {}
        lab = np.full((H2, W2), -1, np.int16)
        bid = np.zeros((H2, W2), np.uint8)
        inf = np.zeros((H2, W2), bool)
        CH = 160
        for c0 in range(0, W2, CH):
            c1 = min(W2, c0 + CH)
            Xc, ztc = X[c0:c1], self.zt_c[c0:c1]
            deb = Z[:, None] <= ztc[None, :]
            if not deb.any():
                continue
            cod = self.codigos(Xc[None, :], Z[:, None]) if self.fallas else np.zeros((H2, c1 - c0), np.int64)
            for cv in np.unique(cod[deb]):
                m = deb & (cod == cv)
                B = self._bloque(int(cv))
                rr, cc = np.nonzero(m)
                xv = Xc[cc]
                c = Z[rr] - B["f"][c0 + cc]
                u = self._buscar(B["entradas"], c, xv)
                sin = u < 0
                if sin.any():
                    u[sin] = self._por_columna(B["capas"], c[sin])
                lab[rr, c0 + cc] = u
                bid[rr, c0 + cc] = min(B["id"], 255)
                inf[rr, c0 + cc] = sin | (not B["propias"])
        self.lab, self.bid, self.inf = lab, bid, inf
        self.bloques = sorted(self._bloques.values(), key=lambda b: b["id"])
        self._intrusivos()
        self.bloques = sorted(self._bloques.values(), key=lambda b: b["id"])
        self._coberturas()
        self.lab[Z[:, None] > self.zt_c[None, :]] = -1
        self.inf &= self.lab >= 0

    def _intrusivos(self):
        """Cuerpos que se ensanchan con la profundidad, borde irregular, apófisis y aureola (PerfilGeo + apófisis)."""
        H2, W2, X, Z, L = self.H2, self.W2, self.X, self.Z, self.lin.L
        intr = np.zeros((H2, W2), bool)
        Htot = self.zmax - self.base
        xs, usup = self.xs, self.usup
        paso = xs[1] - xs[0]
        self.cuerpos = []
        apofisis = []          # (filas, columnas, unidad): se ponen al final y solo en la roca encajonante
        for a, b, u in _tramos(usup):
            if u < 0 or self.U[u]["tipo"] not in ("intrusivo", "subvolcanico"):
                continue
            subv = self.U[u]["tipo"] == "subvolcanico"
            d0 = max(xs[a] - paso / 2, 0.0)
            d1 = min(xs[b] + paso / 2, L)
            ancho = max(d1 - d0, paso)
            w = 1 / math.tan(math.radians(max(SUBVOLC_BUZ if subv else INTRUSIVO_BUZ, 30)))
            amp = (IRREG_SUBV if subv else IRREG) * max(0.07 * ancho, 0.012 * L)
            rng = np.random.default_rng(_semilla(round(d0), self.U[u]["codigo"], self.U[u]["nombre"]))
            fases = rng.uniform(0, 2 * math.pi, size=(2, 4))

            def ruido(h, lado):
                s = np.zeros_like(h)
                for k, (lam, pes) in enumerate(((0.55, 1.0), (0.23, 0.55), (0.11, 0.3), (0.05, 0.15))):
                    s += pes * np.sin(2 * math.pi * h / (lam * Htot) + fases[lado, k])
                return amp * s * (1 - np.exp(-h / (0.04 * Htot)))

            hL = np.maximum(self.zs(d0) - Z, 0)
            hR = np.maximum(self.zs(d1) - Z, 0)
            xL = d0 - w * hL + ruido(hL, 0)
            xR = d1 + w * hR + ruido(hR, 1)
            xL = np.minimum(xL, xR)
            m = (X[None, :] >= xL[:, None]) & (X[None, :] <= xR[:, None])
            intr[m] = True
            self.lab[m] = u
            self.inf[m] = False
            # APÓFISIS: lenguas que se meten en la roca encajonante siguiendo la estratificación del bloque
            n_ap = 1 + int(rng.random() < 0.6) + int(ancho > 0.15 * L and rng.random() < 0.5)
            for lado, xw_f in ((0, xL), (1, xR)):
                for _ in range(n_ap if not subv else max(1, n_ap - 1)):
                    zw = self.zs((d0 + d1) / 2) - rng.uniform(0.12, 0.7) * (self.zs((d0 + d1) / 2) - self.base)
                    fila = int(np.clip((self.zmax - zw) / self.dz, 0, H2 - 1))
                    xw = float(xw_f[fila])
                    if not (0 <= xw <= L):
                        continue
                    largo = float(np.clip(rng.uniform(0.25, 0.6) * ancho, 0.025 * L, 0.1 * L))
                    grosor = float(rng.uniform(0.012, 0.024) * Htot)
                    cod = int(self.codigos(xw, zw)) if self.fallas else 0
                    B = self._bloque(cod)
                    fw = float(np.interp(xw, X, B["f"]))
                    c0n = zw - fw
                    if lado == 0:
                        cols = np.flatnonzero((X >= xw - largo) & (X <= xw))
                        sl = (xw - X[cols]) / largo
                    else:
                        cols = np.flatnonzero((X >= xw) & (X <= xw + largo))
                        sl = (X[cols] - xw) / largo
                    if not len(cols):
                        continue
                    medio = grosor / 2 * (1 - sl) ** 1.3
                    ondula = 0.25 * grosor * np.sin(2 * math.pi * sl * rng.uniform(1.0, 2.2) + rng.uniform(0, 6.28))
                    cen = c0n + B["f"][cols] + ondula
                    mm = np.abs(Z[:, None] - cen[None, :]) <= medio[None, :]
                    mm &= Z[:, None] <= self.zt_c[cols][None, :]
                    rr, cc = np.nonzero(mm)
                    apofisis.append((rr, cols[cc], u))
            self.cuerpos.append({"u": u, "d0": d0, "d1": d1, "subv": subv})
        ya = intr.copy()
        for rr, cc, u in apofisis:
            m = ~ya[rr, cc]
            rr, cc = rr[m], cc[m]
            intr[rr, cc] = True
            self.lab[rr, cc] = u
            self.inf[rr, cc] = False
        # AUREOLA de contacto: franja alrededor del intrusivo, en la roca encajonante
        aur = np.zeros_like(intr)
        if intr.any():
            rx = max(int(round(AUREOLA_M * self.sx)), 2)
            ry = max(int(round(AUREOLA_M * self.sy)), 2)
            cs = np.cumsum(np.pad(intr, ((0, 0), (rx + 1, rx)), constant_values=False), axis=1, dtype=np.int32)
            hx = (cs[:, 2 * rx + 1:] - cs[:, :-2 * rx - 1]) > 0
            cs = np.cumsum(np.pad(hx, ((ry + 1, ry), (0, 0)), constant_values=False), axis=0, dtype=np.int32)
            aur = (cs[2 * ry + 1:, :] - cs[:-2 * ry - 1, :]) > 0
            aur &= ~intr
        self.intr, self.aur = intr, aur

    def _coberturas(self):
        xs, usup, X, Z = self.xs, self.usup, self.X, self.Z
        paso = xs[1] - xs[0]
        minimo = 2.5 / (self.ppm * self.ev)       # espesor mínimo visible: 2,5 px
        self.cob = np.zeros_like(self.intr)
        for a, b, u in _tramos(usup):
            if u < 0 or self.U[u]["tipo"] != "cobertura":
                continue
            d0, d1 = max(xs[a] - paso / 2, 0), min(xs[b] + paso / 2, self.lin.L)
            cols = np.flatnonzero((X >= d0) & (X <= d1))
            if not len(cols):
                continue
            srel = (X[cols] - d0) / max(d1 - d0, 1e-6)
            esp = max(self.U[u]["espesor"] or 20.0, minimo) * np.sqrt(np.clip(np.sin(math.pi * srel), 0, 1))
            esp = np.maximum(esp, minimo * 0.6)
            tope = self.zt_c[cols]
            mm = (Z[:, None] <= tope[None, :]) & (Z[:, None] >= (tope - esp)[None, :])
            rr, cc = np.nonzero(mm)
            self.lab[rr, cols[cc]] = u
            self.inf[rr, cols[cc]] = False
            self.cob[rr, cols[cc]] = True
        self.aur &= ~self.cob

    # --- resultado para la app
    def resumen(self) -> dict:
        lin, U = self.lin, self.U
        usados = sorted({int(v) for v in np.unique(self.lab) if v >= 0} | {int(u) for u in self.usup if u >= 0})
        tramos = [{"desde": round(float(self.xs[a]), 1), "hasta": round(float(self.xs[b]), 1), "unidad": int(u)}
                  for a, b, u in _tramos(self.usup)]
        return {
            "letra": self.letra,
            "linea": [list(p) for p in lin.coords],
            "longitud_m": round(lin.L, 1), "azimut": round(lin.az, 1), "azimut_txt": f"{cuadrante(lin.az)} ({lin.az:03.0f}°)",
            "cardinal_a": cardinal(lin.az + 180), "cardinal_b": cardinal(lin.az),
            "cota_min": round(float(self.zt.min()), 1), "cota_max": round(float(self.zt.max()), 1),
            "cota_base": round(self.base, 1), "ev": self.ev, "escala_h": int(self.N), "escala_v": int(round(self.N / self.ev)),
            "corredor_m": self.corredor, "zona": lin.zona,
            "carta": " y ".join(dict.fromkeys(("1:50 000" if U[u]["escala"] == "50K" else "1:100 000") for u in usados)) or "—",
            "unidades": [{"id": u, "codigo": U[u]["codigo"], "nombre": U[u]["nombre"], "corto": U[u]["corto"],
                          "tipo": U[u]["tipo"], "tipo_txt": TIPO_TXT.get(U[u]["tipo"], U[u]["tipo"]), "trama": U[u]["trama"],
                          "color": "#%02x%02x%02x" % tuple(U[u]["rgb"]), "edad": _edad_txt(U[u]), "espesor": U[u]["espesor"],
                          "escala": U[u]["escala"], "lito": U[u]["lito"]} for u in usados],
            "tramos": tramos,
            "medidas": [{"n": m["n"], "tipo": m["nombre_tipo"], "unidad": m["unidad"], "rumbo": m["rumbo"], "buz": m["buz"],
                         "dir": cardinal(m["dir_az"]), "aparente": round(m["aparente"], 1), "posicion_m": round(m["d"]),
                         "distancia_m": round(abs(m["s"])), "proyeccion": m["proy"], "origen": m["origen"],
                         "invertido": m["invertido"], "lat": m["lat"], "lon": m["lon"]} for m in self.medidas],
            "fallas": [{"n": F["n"], "etiqueta": F["etiqueta"], "tipo": F["nombre_tipo"], "certeza": F["certeza"],
                        "posicion_m": round(F["d"]), "buz": round(F["buz"]), "dir": cardinal(F["dir_buz"]),
                        "aparente": round(F["aparente"], 1), "criterio": F["criterio"], "sistema": F["sistema"]}
                       for F in self.fallas],
            "pliegues": [{"tipo": P["tipo"], "nombre": P["nombre_tipo"], "posicion_m": round(P["d"])} for P in self.pliegues],
            "n_medidas": {"directas": sum(m["origen"] == "directa" for m in self.medidas),
                          "misma_unidad": sum(m["origen"] == "misma" for m in self.medidas),
                          "ejes": len(self.ejes)},
            "fuentes": self.D["fuentes"] + ["Copernicus DEM 30 m (relieve)"],
            "avisos": self.avisos,
            "fallo": bool(self.D.get("fallo")),          # GEOCATMIN no respondió en algo: conviene volver a intentar
        }


def _edad_txt(u: dict) -> str:
    """«113–120 Ma»; «≈ 201–237 Ma» si la edad sale del código de la unidad (la hoja no la trae)."""
    if u.get("emin") is None:
        return ""
    c = "≈ " if u.get("edad_cod") else ""
    if (u.get("emax") if u.get("emax") is not None else u["emin"]) <= 2.6:      # «0,0–0,0 Ma» no dice nada
        return "Holoceno" if (u.get("emax") or 0) < 0.05 else "Cuaternario (< 2,6 Ma)"
    if u.get("emax") is None or abs(u["emax"] - u["emin"]) < 0.01:
        return f"{c}{_num(u['emin'], 1 if u['emin'] < 10 else 0)} Ma"
    return f"{c}{_num(u['emin'], 1 if u['emin'] < 10 else 0)}–{_num(u['emax'], 1 if u['emax'] < 10 else 0)} Ma"


# ------------------------------------------------------------------ tramas (PerfilGeo tramas.py, en píxeles)
def _h2(i, j):
    v = (i.astype(np.int64) * 73856093) ^ (j.astype(np.int64) * 19349663)
    return ((v ^ (v >> 13)) & 0xFFFF) / 65536.0


def _dseg(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    t = np.clip(((px - ax) * vx + (py - ay) * vy) / (vx * vx + vy * vy), 0, 1)
    return np.hypot(px - (ax + t * vx), py - (ay + t * vy))


TRAMAS_LINEA = ("caliza", "marga", "lutita", "esquisto")     # siguen la estratificación; las demás, la pantalla


def tinta(trama: str, u, v, k, U: float, w: float = 2.0, esc=1.0):
    """Máscara de la trama en (u = x de pantalla, v = coordenada que sigue la estratificación, k = compensación del
    grosor por la pendiente) con módulo U px; `esc` agranda el alto de las filas en las capas inclinadas (así la
    separación PERPENDICULAR a las capas se mantiene y no se amontonan las rayas)."""
    if trama == "caliza":
        h = 0.95 * U * esc
        fila = np.floor(v / h)
        return ((v - fila * h) < w * k) | (((u + (fila % 2) * 1.2 * U) % (2.4 * U)) < w)
    if trama == "marga":
        h = 0.95 * U * esc
        fila = np.floor(v / h)
        linea = ((v - fila * h) < w * k) & (((u + (fila % 2) * 0.8 * U) % (1.6 * U)) < 0.9 * U)
        return linea | ((fila % 2 == 0) & ((u % (4.8 * U)) < w))
    if trama == "lutita":
        h = 0.7 * U * esc
        fila = np.floor(v / h)
        return ((v - fila * h) < w * k) & (((u + fila * 0.95 * U) % (1.9 * U)) < 1.1 * U)
    if trama == "arenisca":
        sx_, sy_ = 1.1 * U, 0.85 * U
        i, j = np.floor(u / sx_), np.floor(v / sy_)
        cx = (i + 0.5) * sx_ + (_h2(i, j) - 0.5) * 0.45 * sx_
        cy = (j + 0.5) * sy_ + (_h2(j + 7, i) - 0.5) * 0.35 * sy_
        return (u - cx) ** 2 + (v - cy) ** 2 < (0.12 * U) ** 2
    if trama == "conglomerado":
        s_ = 1.3 * U
        i, j = np.floor(u / s_), np.floor(v / s_)
        cx = (i + 0.5) * s_ + (_h2(i, j) - 0.5) * 0.3 * s_
        cy = (j + 0.5) * s_ + (_h2(j + 3, i) - 0.5) * 0.25 * s_
        r = np.hypot(u - cx, v - cy)
        ra = (0.24 + 0.12 * _h2(i + 11, j)) * U
        dot = (u - (cx + 0.5 * s_)) ** 2 + (v - (cy + 0.45 * s_)) ** 2 < (0.08 * U) ** 2
        return (np.abs(r - ra) < w * 0.6) | dot
    if trama == "aluvial":
        s_ = 0.9 * U
        j = np.floor(v / (0.7 * U))
        uu = u + (j % 2) * 0.45 * U
        i = np.floor(uu / s_)
        cx, cy = (i + 0.5) * s_, (j + 0.5) * 0.7 * U
        r = np.hypot(uu - cx, v - cy)
        circ = (_h2(i, j) < 0.45) & (np.abs(r - 0.17 * U) < w * 0.55)
        dot = (_h2(i, j) >= 0.45) & (r < 0.07 * U)
        return circ | dot
    if trama == "intrusivo":
        j = np.floor(v / (1.6 * U))
        off = (j % 2) * 0.9 * U
        i = np.floor((u + off) / (1.8 * U))
        du = u + off - (i + 0.5) * 1.8 * U
        dv = v - (j + 0.5) * 1.6 * U
        a = 0.38 * U
        return ((np.abs(du) <= w * 0.6) & (np.abs(dv) <= a)) | ((np.abs(dv) <= w * 0.6) & (np.abs(du) <= a))
    if trama == "volcanico":
        j = np.floor(v / (1.5 * U))
        off = (j % 2) * 0.9 * U
        i = np.floor((u + off) / (1.8 * U))
        du = u + off - (i + 0.5) * 1.8 * U
        dv = v - (j + 0.5) * 1.5 * U
        a, hv = 0.28 * U, 0.34 * U
        d1 = _dseg(du, dv, -a, -hv / 2, 0, hv / 2)
        d2 = _dseg(du, dv, a, -hv / 2, 0, hv / 2)
        return np.minimum(d1, d2) < w * 0.6
    if trama == "esquisto":
        h = 0.8 * U * esc
        vv = v + 0.18 * U * esc * np.sin(2 * math.pi * u / (1.6 * U))
        return (vv % h) < w * k
    return np.zeros(np.shape(u), bool)


def muestra(trama: str, rgb, w: int, h: int, escala: int = 2, U: float = 18) -> Image.Image:
    """Recuadro de leyenda con el color y la trama de la unidad."""
    W, H = w * escala, h * escala
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    img = np.empty((H, W, 3), np.uint8)
    img[:] = rgb
    ink = tinta(trama, xx + 3, yy + 2, np.ones_like(xx), U * escala / 2, 2.0)
    img[ink] = (np.array(rgb) * 0.38).astype(np.uint8)
    return Image.fromarray(img, "RGB").resize((w, h), Image.LANCZOS)


# ------------------------------------------------------------------ dibujo del corte
def _px(S: Seccion, d, z, ss: int = SS):
    return np.asarray(d) / S.lin.L * S.Wp * ss, (S.zmax - np.asarray(z)) / (S.zmax - S.base) * S.Hp * ss


def _linea_disc(dr, p0, p1, on, off, fill, width):
    (x0, y0), (x1, y1) = p0, p1
    L_ = math.hypot(x1 - x0, y1 - y0)
    if L_ < 1:
        return
    ux, uy = (x1 - x0) / L_, (y1 - y0) / L_
    t = 0.0
    while t < L_:
        t2 = min(t + on, L_)
        dr.line([(x0 + ux * t, y0 + uy * t), (x0 + ux * t2, y0 + uy * t2)], fill=fill, width=width)
        t = t2 + off


def _paso(rango: float, objetivo: int, pasos=(5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000)):
    for p in pasos:
        if rango / p <= objetivo:
            return p
    return pasos[-1]


def dibujar(S: Seccion, concesion: dict | None = None, punto_ruta: dict | None = None) -> tuple[Image.Image, list, dict]:
    """Panel del corte (con ejes, A–A', etiquetas). Devuelve (imagen, texto anotado, información para la leyenda)."""
    lab, H2, W2, U = S.lab, S.H2, S.W2, S.U
    nU = len(U)
    pal = np.array([u["rgb"] for u in U] + [(237, 237, 237), (255, 255, 255)], np.uint8)
    idx = np.where(lab >= 0, lab, np.where(lab == -2, nU, nU + 1)).astype(np.int32)
    img = pal[idx]
    oscuro = (pal.astype(np.float32) * 0.38).astype(np.uint8)
    Umod = 12.0 * SS
    tramas = [u["trama"] for u in U]
    # tramas: estratificadas siguen el nivel c (= z − f) del bloque; las demás, la pantalla
    F_tab = np.stack([b["f"] for b in S.bloques]) if S.bloques else np.zeros((1, W2))
    T_tab = np.stack([b["th"] for b in S.bloques]) if S.bloques else np.zeros((1, W2))
    K_tab = np.sqrt(1 + (np.tan(np.radians(T_tab)) * S.ev) ** 2)
    # alto de fila de referencia por (unidad, bloque): mediana de la inclinación en pantalla donde aparece
    nb = max(len(S.bloques), 1)
    k_ref = np.ones((nU + 1, nb), np.float32)
    lab_ok = (lab >= 0) & S.estrat[np.where(lab >= 0, lab, -1)]
    if lab_ok.any():
        par = np.where(lab_ok, lab.astype(np.int64) * nb + np.minimum(S.bid, nb - 1), -1)
        for pv in np.unique(par[par >= 0]):
            cols = np.flatnonzero((par == pv).any(axis=0))
            uu_, bb_ = divmod(int(pv), nb)
            k_ref[uu_, bb_] = float(np.clip(np.median(K_tab[bb_, cols]), 1.0, 8.0))
    for c0 in range(0, W2, 256):
        c1 = min(W2, c0 + 256)
        sub = lab[:, c0:c1]
        for tr in sorted(set(tramas)):
            if tr == "ninguna":
                continue
            ids = [k for k, t in enumerate(tramas) if t == tr]
            sel = np.isin(sub, ids)
            if not sel.any():
                continue
            rr, cc = np.nonzero(sel)
            cc = cc + c0
            uu = cc.astype(np.float32)
            bb = np.minimum(S.bid[rr, cc], nb - 1)
            if tr in TRAMAS_LINEA:
                es_e = S.estrat[lab[rr, cc]] & ~S.intr[rr, cc] & ~S.cob[rr, cc]
                nivel = (S.Z[rr] - F_tab[bb, cc]) * S.sy
                vv = np.where(es_e, -nivel, rr).astype(np.float32)
                kk = np.where(es_e, K_tab[bb, cc], 1.0).astype(np.float32)
                esc = np.where(es_e, k_ref[lab[rr, cc], bb], 1.0).astype(np.float32)
                ink = tinta(tr, uu, vv, np.minimum(kk, 8.0), Umod, esc=esc)
            else:
                ink = tinta(tr, uu, rr.astype(np.float32), np.ones(len(rr), np.float32), Umod)
            img[rr[ink], cc[ink]] = oscuro[lab[rr[ink], cc[ink]]]
    # sin datos: rayado gris
    rr, cc = np.nonzero(lab == -2)
    if len(rr):
        m = ((rr + cc) % 16) < 2
        img[rr[m], cc[m]] = (170, 170, 170)
    # tono claro = extrapolado con la columna
    if S.inf.any():
        img[S.inf] = ((img[S.inf].astype(np.uint16) * 159 + 97 * 255) >> 8).astype(np.uint8)
    # aureola de contacto: tinte + cruces
    if S.aur.any():
        a = S.aur
        img[a] = (img[a].astype(np.float32) * 0.82 + np.array(COLOR_AUREOLA) * 0.18).astype(np.uint8)
        rr, cc = np.nonzero(a)
        s_ = 2.6 * Umod
        du = cc % s_ - s_ / 2
        dv = (rr + (np.floor(cc / s_) % 2) * s_ / 2) % s_ - s_ / 2
        x_ = (np.abs(np.abs(du) - np.abs(dv)) < 1.6) & (np.maximum(np.abs(du), np.abs(dv)) < 0.22 * Umod)
        img[rr[x_], cc[x_]] = COLOR_AUREOLA
        borde = a & ~np.roll(a, 1, 0) | a & ~np.roll(a, -1, 0) | a & ~np.roll(a, 1, 1) | a & ~np.roll(a, -1, 1)
        borde &= ~S.intr & ~np.roll(S.intr, 1, 1) & ~np.roll(S.intr, -1, 1) & ~np.roll(S.intr, 1, 0) & ~np.roll(S.intr, -1, 0)
        rr, cc = np.nonzero(borde)
        m = ((rr + cc) % 14) < 8
        img[rr[m], cc[m]] = COLOR_AUREOLA
    # contactos
    dif_h = lab[:, 1:] != lab[:, :-1]
    dif_v = lab[1:, :] != lab[:-1, :]
    cont = np.zeros_like(S.intr)
    cont[:, 1:] |= dif_h
    cont[:, :-1] |= dif_h
    cont[1:, :] |= dif_v
    cont[:-1, :] |= dif_v
    ci = cont & (S.intr | np.roll(S.intr, 1, 0) | np.roll(S.intr, -1, 0) | np.roll(S.intr, 1, 1) | np.roll(S.intr, -1, 1))
    ci = ci | np.roll(ci, 1, 1) | np.roll(ci, 1, 0)
    cont = (cont | ci) & (lab != -1)
    img[cont] = (25, 25, 25)
    img[lab == -1] = (255, 255, 255)
    im = Image.fromarray(img, "RGB")
    dr = ImageDraw.Draw(im)
    # topografía
    xp, yp = _px(S, S.X, S.zt_c)
    pts = list(zip(xp[::2].tolist(), yp[::2].tolist())) + [(float(xp[-1]), float(yp[-1]))]
    dr.line(pts, fill=(10, 10, 10), width=4, joint="curve")
    # fallas
    for F in S.fallas:
        x0, y0 = _px(S, F["d"], F["z"])
        th = F["theta"]
        if abs(th) >= 89.5:
            x1, y1 = x0, H2
        else:
            dx = (F["z"] - S.base) / math.tan(math.radians(abs(th))) * (1 if th > 0 else -1)
            dfin = F["d"] + dx
            zfin = S.base
            if dfin < 0 or dfin > S.lin.L:
                dfin = min(max(dfin, 0.0), S.lin.L)
                zfin = F["z"] - abs(dfin - F["d"]) * math.tan(math.radians(abs(th)))
            x1, y1 = _px(S, dfin, zfin)
        F["px"] = (float(x0), float(y0), float(x1), float(y1))
        estilo = {"observada": (None, None), "inferida": (26, 14), "cubierta": (7, 9)}[F["certeza"]]
        for wdt, col in ((11, (255, 255, 255)), (5, COLOR_FALLA)):
            if estilo[0] is None:
                dr.line([(x0, y0), (x1, y1)], fill=col, width=wdt)
            else:
                _linea_disc(dr, (x0, y0), (x1, y1), estilo[0] + (4 if wdt > 6 else 0), estilo[1] - (4 if wdt > 6 else 0), col, wdt)
        _sentido_falla(dr, F)
    # pliegues: traza axial
    for P in S.pliegues:
        if P["tipo"] not in ("anticlinal", "sinclinal"):
            continue
        z0 = float(S.zs(P["d"]))
        x0, y0 = _px(S, P["d"], z0)
        y1 = min(y0 + 0.16 * H2, H2 - 2)
        _linea_disc(dr, (x0, y0), (x0, y1), 14, 10, COLOR_PLIEGUE, 3)
        P["px"] = (float(x0), float(y0))
    # medidas: buzamiento aparente en la superficie
    largo = max(44.0, 0.016 * W2)
    for m in S.medidas:
        x0, y0 = _px(S, m["d"], float(S.zs(m["d"])))
        ap = m["aparente"]
        if abs(ap) >= 89.5:
            vx, vy = 0.0, 1.0
        else:
            al = math.atan(math.tan(math.radians(abs(ap))) * S.ev)
            vx, vy = math.cos(al) * (1 if ap >= 0 else -1), math.sin(al)
        col = (15, 15, 15) if m["origen"] == "directa" else (90, 90, 90)
        x1, y1 = x0 + vx * largo, y0 + vy * largo
        dr.line([(x0, y0), (x1, y1)], fill=(255, 255, 255), width=9)
        if m["origen"] == "directa":
            dr.line([(x0, y0), (x1, y1)], fill=col, width=4)
        else:
            _linea_disc(dr, (x0, y0), (x1, y1), 9, 6, col, 4)
        m["px"] = (float(x0), float(y0))
    im = im.resize((S.Wp, S.Hp), Image.LANCZOS)
    # --- panel con ejes y textos
    W, H = ML + S.Wp + MR, MT + S.Hp + MB
    panel = Image.new("RGB", (W, H), (255, 255, 255))
    panel.paste(im, (ML, MT))
    anot: list = []
    d = lm._Lienzo(panel, anot)
    f_eje, f_eti, f_b, f_A, f_card = _fuente(15), _fuente(15, True), _fuente(14, True), _fuente(30, True), _fuente(17, True)
    x_0, y_0, x_1, y_1 = ML, MT, ML + S.Wp, MT + S.Hp
    d.rectangle([x_0 - 1, y_0 - 1, x_1, y_1], outline=lm.TINTA, width=2)
    # eje de cotas (izquierda y derecha)
    pz = _paso(S.zmax - S.base, 9)
    z = math.ceil(S.base / pz) * pz
    while z <= S.zmax:
        y = MT + (S.zmax - z) / (S.zmax - S.base) * S.Hp
        for xa, sg, anc in ((x_0, -1, "rm"), (x_1, 1, "lm")):
            d.line([(xa, y), (xa + 8 * sg, y)], fill=lm.TINTA, width=2)
            d.text((xa + 12 * sg, y), _num(z), font=f_eje, fill=lm.TINTA, anchor=anc)
        z += pz
    d.text((6, y_0 - 14), "Cota (m s.n.m.)", font=_fuente(14, True), fill=lm.TINTA_S, anchor="lb")
    # eje de distancias
    L = S.lin.L
    pd = _paso(L, 10, (10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000))
    x = 0.0
    while x <= L + 1e-6:
        xx = ML + x / L * S.Wp
        d.line([(xx, y_1), (xx, y_1 + 8)], fill=lm.TINTA, width=2)
        d.text((xx, y_1 + 12), _num(x), font=f_eje, fill=lm.TINTA, anchor="mt")
        x += pd
    d.text(((x_0 + x_1) / 2, y_1 + 36), "Distancia desde A (m)", font=_fuente(14, True), fill=lm.TINTA_S, anchor="mt")
    # escala gráfica
    lg = _paso(0.22 * L, 1, (10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000))
    lpx = lg / L * S.Wp
    xe, ye = x_1 - lpx, y_1 + 70
    for k in range(4):
        d.rectangle([xe + k * lpx / 4, ye, xe + (k + 1) * lpx / 4, ye + 8], fill=lm.TINTA if k % 2 == 0 else (255, 255, 255), outline=lm.TINTA)
    d.text((xe, ye + 12), "0", font=_fuente(13), fill=lm.TINTA, anchor="mt")
    d.text((xe + lpx, ye + 12), f"{_num(lg)} m", font=_fuente(13), fill=lm.TINTA, anchor="mt")
    d.text((xe - 14, ye + 4), f"H 1:{_num(S.N)} · V 1:{_num(round(S.N / S.ev))} (EV ×{_num(S.ev, 0 if S.ev == int(S.ev) else 1)})",
           font=_fuente(13, True), fill=lm.TINTA, anchor="rm")
    # A y A'
    za, zb = float(S.zt[0]), float(S.zt[-1])
    ya = MT + (S.zmax - za) / (S.zmax - S.base) * S.Hp
    yb = MT + (S.zmax - zb) / (S.zmax - S.base) * S.Hp
    let = S.letra
    d.text((x_0, MT - 46), let, font=f_A, fill=lm.TINTA, anchor="mb")
    d.text((x_0 + 22, MT - 50), f"({cardinal(S.lin.az + 180)})", font=f_card, fill=lm.TINTA_S, anchor="lb")
    d.text((x_1, MT - 46), let + "'", font=f_A, fill=lm.TINTA, anchor="mb")
    d.text((x_1 - 26, MT - 50), f"({cardinal(S.lin.az)})", font=f_card, fill=lm.TINTA_S, anchor="rb")
    d.line([(x_0, MT - 40), (x_0, ya)], fill=lm.TINTA_S, width=1)
    d.line([(x_1, MT - 40), (x_1, yb)], fill=lm.TINTA_S, width=1)
    cajas: list[tuple] = []
    # concesión / petitorio: tramos de la línea dentro del polígono
    info_conc = None
    if concesion and concesion.get("geometria"):
        try:
            pol = S.lin.a_utm_geom(shape(concesion["geometria"]).buffer(0))
            inter = S.lin.utm.intersection(pol)
            segs = [ls for ls in getattr(inter, "geoms", [inter]) if ls.geom_type == "LineString" and ls.length > 1]
            yb_ = MT - 22
            tramos_c = []
            for ls in segs:
                ds = [float(S.lin.proyectar(x_, y_)[0]) for x_, y_ in ls.coords]
                a_, b_ = max(min(ds), 0), min(max(ds), L)
                xa_, xb_ = ML + a_ / L * S.Wp, ML + b_ / L * S.Wp
                d.line([(xa_, yb_), (xb_, yb_)], fill=(10, 10, 10), width=9)
                d.line([(xa_, yb_), (xb_, yb_)], fill=lm.COLOR_CONC_SEL, width=5)
                for xv, zv in ((xa_, float(S.zs(a_))), (xb_, float(S.zs(b_)))):
                    yv = MT + (S.zmax - zv) / (S.zmax - S.base) * S.Hp
                    _linea_disc(d, (xv, yb_), (xv, yv), 5, 5, (0, 150, 170), 2)
                tramos_c.append((a_, b_))
            if tramos_c:
                nom = concesion.get("nombre") or concesion.get("codigo") or "Concesión"
                a_, b_ = max(tramos_c, key=lambda t: t[1] - t[0])
                xc = ML + (a_ + b_) / 2 / L * S.Wp
                d.text((xc, yb_ - 8), nom[:60], font=_fuente(14, True), fill=(0, 110, 130), anchor="mb",
                       stroke_width=3, stroke_fill=(255, 255, 255))
                info_conc = {"nombre": nom, "tramos": tramos_c}
        except Exception:  # noqa: BLE001
            info_conc = None
    # punto de destino de la ruta (si está en el corredor)
    info_pr = None
    pr = lm.punto_ruta({"punto_ruta": punto_ruta}) if punto_ruta else None
    if pr:
        E, N = S.lin.a_utm.transform(pr["lon"], pr["lat"])
        dd, sd = S.lin.proyectar(E, N)
        if abs(sd) <= S.corredor and 0 <= dd <= L:
            xv = ML + float(dd) / L * S.Wp
            yv = MT + (S.zmax - float(S.zs(dd))) / (S.zmax - S.base) * S.Hp
            lm.dibujar_punto_ruta(d, xv, yv, r=9)
            info_pr = {"posicion_m": round(float(dd)), "distancia_m": round(abs(float(sd)))}
    # rótulos de unidades (donde son más gruesas)
    _rotulos_unidades(S, d, cajas)
    # rótulos de medidas
    ult = -1e9
    for m in S.medidas:
        x0, y0 = m["px"]
        x0, y0 = ML + x0 / SS, MT + y0 / SS
        if x0 - ult < 0.028 * S.Wp:
            continue
        txt = f"{abs(m['aparente']):.0f}°" + ("*" if m["invertido"] else "")
        d.text((x0, y0 - 8), txt, font=_fuente(14, True), fill=(15, 15, 15) if m["origen"] == "directa" else (90, 90, 90),
               anchor="mb", stroke_width=3, stroke_fill=(255, 255, 255))
        ult = x0
    # fallas: etiqueta arriba y «?» en las inferidas
    for F in S.fallas:
        x0, y0, x1, y1 = (v / SS for v in F["px"])
        x0, y0, x1, y1 = ML + x0, MT + y0, ML + x1, MT + y1
        ty = max(MT - 4, y0 - 34)
        d.line([(x0, y0 - 4), (x0, ty + 4)], fill=COLOR_FALLA, width=2)
        tx = F["etiqueta"]
        bb = d.textbbox((x0, ty), tx, font=f_b, anchor="mb")
        d.rectangle([bb[0] - 4, bb[1] - 3, bb[2] + 4, bb[3] + 3], fill=(255, 255, 255), outline=COLOR_FALLA, width=2)
        d.text((x0, ty), tx, font=f_b, fill=COLOR_FALLA, anchor="mb")
        if F["certeza"] != "observada":
            qx, qy = x0 + (x1 - x0) * 0.9, y0 + (y1 - y0) * 0.9
            d.text((qx + 10, qy), "?", font=_fuente(20, True), fill=COLOR_FALLA, anchor="lm", stroke_width=3, stroke_fill=(255, 255, 255))
    # pliegues: símbolo y nombre
    for P in S.pliegues:
        if "px" not in P:
            continue
        x0, y0 = ML + P["px"][0] / SS, MT + P["px"][1] / SS
        yt = max(y0 - 30, MT + 8)
        d.line([(x0, y0 - 3), (x0, yt)], fill=COLOR_PLIEGUE, width=2)
        for sg in (-1, 1):
            xa_, xb_ = x0 + sg * 4, x0 + sg * 16
            d.line([(xa_, yt), (xb_, yt)], fill=COLOR_PLIEGUE, width=2)
            pun = xb_ if P["tipo"] == "anticlinal" else xa_
            dirp = sg if P["tipo"] == "anticlinal" else -sg
            d.polygon([(pun + dirp * 5, yt), (pun - dirp * 1, yt - 4), (pun - dirp * 1, yt + 4)], fill=COLOR_PLIEGUE)
        nombre = ("Anticl." if P["tipo"] == "anticlinal" else "Sincl.") + (f" {P['mod']}" if P["mod"] else "")
        d.text((x0, yt - 6), nombre, font=_fuente(13, True), fill=COLOR_PLIEGUE, anchor="mb", stroke_width=3, stroke_fill=(255, 255, 255))
    info = {"concesion": info_conc, "punto_ruta": info_pr}
    return panel, anot, info


def _sentido_falla(dr: ImageDraw.ImageDraw, F: dict):
    """Medias flechas (normal / inversa) a 1/3 del plano y ⊙/⊗ (rumbo) a 0,62 (PerfilGeo)."""
    x0, y0, x1, y1 = F["px"]
    Lf = math.hypot(x1 - x0, y1 - y0)
    if Lf < 40:
        return
    ux, uy = (x1 - x0) / Lf, (y1 - y0) / Lf          # hacia abajo por el plano
    n1, n2 = (uy, -ux), (-uy, ux)
    nh = n1 if n1[1] < n2[1] else n2                     # hacia el bloque colgante (arriba)
    if abs(nh[1]) < 1e-3:
        nh = n1
    col = COLOR_FALLA
    if F["v"]:
        px_, py_ = x0 + ux * Lf * 0.33, y0 + uy * Lf * 0.33
        sentido = 1 if F["v"] < 0 else -1                # normal: el colgante baja
        for lado, sg in ((1, sentido), (-1, -sentido)):
            cx, cy = px_ + nh[0] * 26 * lado, py_ + nh[1] * 26 * lado
            a = (cx - ux * 36 * sg, cy - uy * 36 * sg)
            b = (cx + ux * 36 * sg, cy + uy * 36 * sg)
            bx, by = b[0] - ux * 18 * sg + nh[0] * 13 * lado, b[1] - uy * 18 * sg + nh[1] * 13 * lado
            for wdt, cc in ((10, (255, 255, 255)), (4, col)):
                dr.line([a, b], fill=cc, width=wdt)
                dr.line([b, (bx, by)], fill=cc, width=wdt)
    if F["h"]:
        px_, py_ = x0 + ux * Lf * 0.62, y0 + uy * Lf * 0.62
        der = (1.0, 0.0) if abs(ux) < 0.999 else (0.0, -1.0)
        if der[0] * nh[0] + der[1] * nh[1] < 0:
            lados = ((-1, "der"), (1, "izq"))
        else:
            lados = ((1, "der"), (-1, "izq"))
        for lado, cual in lados:
            cx, cy = px_ + nh[0] * 28 * lado, py_ + nh[1] * 28 * lado
            hacia = (cual == "der") == (F["h"] > 0)       # dextral: el bloque derecho se acerca al observador
            dr.ellipse([cx - 13, cy - 13, cx + 13, cy + 13], fill=(255, 255, 255), outline=col, width=3)
            if hacia:
                dr.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=col)
            else:
                dr.line([(cx - 8, cy - 8), (cx + 8, cy + 8)], fill=col, width=3)
                dr.line([(cx - 8, cy + 8), (cx + 8, cy - 8)], fill=col, width=3)


def _rotulos_unidades(S: Seccion, d, cajas: list):
    lab1 = S.lab[::SS, ::SS]
    H, W = lab1.shape
    f = _fuente(14, True)
    for u in sorted({int(v) for v in np.unique(lab1) if v >= 0}, key=lambda u: -(lab1 == u).sum()):
        m = lab1 == u
        cnt = m.sum(axis=0)
        maxn = 1 if S.U[u]["tipo"] in ("intrusivo", "subvolcanico", "cobertura") else 3
        txt = S.U[u]["codigo"] or S.U[u]["corto"][:18]
        puestos = 0
        for col in np.argsort(-cnt):
            if puestos >= maxn or cnt[col] < 20:
                break
            if any(abs(col - cx) < 0.16 * W for cx, uu in [(c[4], c[5]) for c in cajas if len(c) > 5] if uu == u):
                continue
            filas = np.flatnonzero(m[:, col])
            # tramo continuo más largo de la columna
            cortes = np.flatnonzero(np.diff(filas) > 1)
            ini = np.r_[0, cortes + 1]
            fin = np.r_[cortes, len(filas) - 1]
            k = int(np.argmax(fin - ini))
            if fin[k] - ini[k] < 20:
                continue
            cy = (filas[ini[k]] + filas[fin[k]]) / 2
            x, y = ML + col, MT + cy
            bb = d.textbbox((x, y), txt, font=f, anchor="mm")
            caja = (bb[0] - 5, bb[1] - 3, bb[2] + 5, bb[3] + 3)
            if caja[0] < ML + 2 or caja[2] > ML + S.Wp - 2:
                continue
            if any(not (caja[2] < c[0] or caja[0] > c[2] or caja[3] < c[1] or caja[1] > c[3]) for c in cajas):
                continue
            d.rectangle(caja, fill=(255, 255, 255), outline=tuple(int(v * 0.5) for v in S.U[u]["rgb"]), width=1)
            d.text((x, y), txt, font=f, fill=(20, 24, 31), anchor="mm")
            cajas.append((*caja, col, u))
            puestos += 1


def leyenda(S: Seccion, info: dict) -> list[dict]:
    """Elementos de la leyenda (unidades de la más joven a la más antigua, luego estructuras)."""
    vis = {int(v) for v in np.unique(S.lab) if v >= 0}
    orden = S._orden()                       # estratificadas de la más joven a la más antigua (edad y contactos)
    grupo = {"cobertura": 0, "intrusivo": 2, "subvolcanico": 2}

    def clave(u):
        g_ = grupo.get(u["tipo"], 1)
        pos = orden.index(u["id"]) if u["id"] in orden else len(orden)
        return (g_, pos if g_ == 1 else 0, _edad(u) is None, _edad(u) or 0)
    us = sorted((S.U[u] for u in vis), key=clave)
    out = []
    for u in us:
        txt = (f"{u['codigo']} · " if u["codigo"] else "") + u["nombre"]
        sub = " · ".join(x for x in (TIPO_TXT.get(u["tipo"], ""), _edad_txt(u), (u["lito"] or "")[:70]) if x)
        out.append({"forma": "unidad", "trama": u["trama"], "rgb": u["rgb"], "texto": txt, "sub": sub})
    tipos = {}
    for F in S.fallas:
        tipos.setdefault(F["nombre_tipo"], set()).add(F["certeza"])
    for nom, cs in tipos.items():
        for c in sorted(cs):
            out.append({"forma": "falla", "certeza": c, "texto": f"{nom} ({c})"})
    if any(P["tipo"] == "anticlinal" for P in S.pliegues):
        out.append({"forma": "anticlinal", "texto": "Eje de anticlinal (traza axial)"})
    if any(P["tipo"] == "sinclinal" for P in S.pliegues):
        out.append({"forma": "sinclinal", "texto": "Eje de sinclinal (traza axial)"})
    if S.aur.any():
        out.append({"forma": "aureola", "texto": f"Aureola de contacto (~{AUREOLA_M:.0f} m)"})
    if any(m["origen"] == "directa" for m in S.medidas):
        out.append({"forma": "buz", "texto": "Buzamiento aparente proyectado (medida de INGEMMET)"})
    if any(m["origen"] == "misma" for m in S.medidas):
        out.append({"forma": "buz2", "texto": "Buzamiento tomado de la misma unidad (otro punto)"})
    if S.inf.any():
        out.append({"forma": "inferido", "texto": "Tono claro: extrapolado con la columna"})
    if (S.lab == -2).any():
        out.append({"forma": "sindato", "texto": "Sin datos geológicos"})
    if info.get("concesion"):
        out.append({"forma": "concesion", "texto": f"Tramo dentro de: {info['concesion']['nombre']}"})
    if info.get("punto_ruta"):
        out.append({"forma": "punto", "texto": "Punto de destino de la ruta"})
    return out


def _dibujar_item(lam: Image.Image, d, x: int, y: int, it: dict, f, f2, ancho: int):
    """Un elemento de la leyenda (muestra de 54 × 24 px y texto)."""
    fo = it["forma"]
    if fo == "unidad":
        lam.paste(muestra(it["trama"], it["rgb"], 54, 24), (x, y))
        d.rectangle([x, y, x + 54, y + 24], outline=lm.TINTA_S, width=1)
    elif fo == "falla":
        on, off = {"observada": (None, None), "inferida": (13, 7), "cubierta": (4, 5)}[it["certeza"]]
        if on is None:
            d.line([(x, y + 12), (x + 54, y + 12)], fill=COLOR_FALLA, width=3)
        else:
            _linea_disc(d, (x, y + 12), (x + 54, y + 12), on, off, COLOR_FALLA, 3)
    elif fo in ("anticlinal", "sinclinal"):
        _linea_disc(d, (x + 27, y), (x + 27, y + 24), 6, 4, COLOR_PLIEGUE, 2)
        for sg in (-1, 1):
            xa_, xb_ = x + 27 + sg * 4, x + 27 + sg * 18
            d.line([(xa_, y + 6), (xb_, y + 6)], fill=COLOR_PLIEGUE, width=2)
            pun = xb_ if fo == "anticlinal" else xa_
            dirp = sg if fo == "anticlinal" else -sg
            d.polygon([(pun + dirp * 5, y + 6), (pun - dirp, y + 2), (pun - dirp, y + 10)], fill=COLOR_PLIEGUE)
    elif fo == "aureola":
        d.rectangle([x, y, x + 54, y + 24], fill=(236, 222, 214), outline=COLOR_AUREOLA, width=1)
        for cx in (x + 14, x + 40):
            d.line([(cx - 4, y + 8), (cx + 4, y + 16)], fill=COLOR_AUREOLA, width=2)
            d.line([(cx - 4, y + 16), (cx + 4, y + 8)], fill=COLOR_AUREOLA, width=2)
    elif fo in ("buz", "buz2"):
        d.line([(x + 4, y + 20), (x + 54, y + 20)], fill=(10, 10, 10), width=2)
        if fo == "buz":
            d.line([(x + 22, y + 20), (x + 36, y + 6)], fill=(15, 15, 15), width=3)
        else:
            _linea_disc(d, (x + 22, y + 20), (x + 36, y + 6), 4, 3, (90, 90, 90), 3)
    elif fo == "inferido":
        d.rectangle([x, y, x + 54, y + 24], fill=(232, 214, 186), outline=lm.TINTA_S, width=1)
    elif fo == "sindato":
        d.rectangle([x, y, x + 54, y + 24], fill=(237, 237, 237), outline=lm.TINTA_S, width=1)
        for k in range(-24, 54, 8):
            d.line([(x + max(k, 0), y + max(0, -k)), (x + min(k + 24, 54), y + min(24, 54 - k))], fill=(170, 170, 170), width=1)
    elif fo == "concesion":
        d.line([(x, y + 12), (x + 54, y + 12)], fill=(10, 10, 10), width=8)
        d.line([(x, y + 12), (x + 54, y + 12)], fill=lm.COLOR_CONC_SEL, width=4)
    elif fo == "punto":
        lm.dibujar_punto_ruta(d, x + 27, y + 12, r=8)
    lin = lm._envolver(it["texto"], f, ancho - 70, d)[:1]
    for l_ in lin:
        d.text((x + 64, y + (1 if it.get("sub") else 5)), l_, font=f, fill=lm.NEGRO)
    if it.get("sub"):
        s_ = lm._envolver(it["sub"], f2, ancho - 70, d)[:1]
        for l_ in s_:
            d.text((x + 64, y + 18), l_, font=f2, fill=lm.GRIS)


# ------------------------------------------------------------------ API
def _png_url(im: Image.Image) -> str:
    b = BytesIO()
    im.save(b, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def calcular(q: dict) -> dict:
    """POST /perfil → imagen del corte (data URL) + datos (unidades, medidas, fallas, pliegues, avisos)."""
    S = Seccion(q)
    panel, _, info = dibujar(S, q.get("concesion"), q.get("punto_ruta"))
    datos = S.resumen()
    datos.update(info)
    ley = []
    for it in leyenda(S, info):
        x = {k: (("#%02x%02x%02x" % tuple(v)) if k == "rgb" else v) for k, v in it.items()}
        if it["forma"] == "unidad":          # la trama real de la unidad (la app la muestra en su leyenda)
            x["muestra"] = _png_url(muestra(it["trama"], it["rgb"], 54, 24))
        ley.append(x)
    datos["leyenda"] = ley
    return {"imagen": _png_url(panel), "datos": datos}


def sugerir(geometria: dict) -> dict:
    """Línea A–A' sugerida para una concesión/petitorio: por su centro y PERPENDICULAR al rumbo medio de las capas
    cercanas (así el corte muestra buzamientos reales); largo = la concesión + 15 % (600 m a 12 km)."""
    try:
        pol = shape(geometria).buffer(0)
    except Exception as e:  # noqa: BLE001
        raise ValueError("Geometría inválida.") from e
    if pol.is_empty:
        raise ValueError("Geometría vacía.")
    c = pol.centroid
    if not (-82 <= c.x <= -68 and -19 <= c.y <= 0.5):
        raise ValueError("La concesión debe estar dentro del Perú.")
    zona = int((c.x + 180) // 6) + 1
    a_utm = Transformer.from_crs(4326, 32700 + zona, always_xy=True)
    a_geo = Transformer.from_crs(32700 + zona, 4326, always_xy=True)
    pu = sh_transform(lambda x, y, z=None: a_utm.transform(x, y), pol)
    cu = pu.centroid
    caja = pu.buffer(3000).envelope
    rumbos = []
    try:
        feats, _ = _consultar(SERV50, 0, sh_transform(lambda x, y, z=None: a_geo.transform(x, y), caja), 40, None)
        for f in feats:
            ge = f["g"]
            p = estructuras.punto(f["a"], {"x": ge.x, "y": ge.y} if ge.geom_type == "Point" else None)
            if p and p["tipo"] in ("estrato", "invertido", "foto", "vertical", "foliacion") and (p.get("buz") or 0) >= 5:
                rumbos.append(p["rumbo"])
    except SinRespuesta:
        pass
    if rumbos:
        a2 = np.radians(np.array(rumbos, float) * 2)
        rm = (math.degrees(math.atan2(np.sin(a2).mean(), np.cos(a2).mean())) / 2) % 180
        az = (rm + 90) % 180
        motivo = f"perpendicular al rumbo medio de {len(rumbos)} medidas de INGEMMET ({cuadrante(rm)})"
    else:
        rect = pu.minimum_rotated_rectangle
        cs = list(rect.exterior.coords)
        lados = [(math.hypot(x1 - x0, y1 - y0), math.degrees(math.atan2(x1 - x0, y1 - y0)) % 180)
                 for (x0, y0), (x1, y1) in zip(cs[:-1], cs[1:])]
        az = max(lados)[1] if lados else 90.0
        rm = None
        motivo = "sin medidas de rumbo cerca: a lo largo del lado mayor del área"
    ue, un = math.sin(math.radians(az)), math.cos(math.radians(az))
    proy = [(x - cu.x) * ue + (y - cu.y) * un for x, y in pu.exterior.coords] if pu.geom_type == "Polygon" else \
        [(x - cu.x) * ue + (y - cu.y) * un for gm in pu.geoms for x, y in gm.exterior.coords]
    a_, b_ = min(proy), max(proy)
    medio = (a_ + b_) / 2
    semi = float(np.clip((b_ - a_) / 2 * 1.15, 600, 12000))
    E0, N0 = cu.x + ue * (medio - semi), cu.y + un * (medio - semi)
    E1, N1 = cu.x + ue * (medio + semi), cu.y + un * (medio + semi)
    (lo0, la0), (lo1, la1) = a_geo.transform(E0, N0), a_geo.transform(E1, N1)
    return {"linea": [[round(lo0, 6), round(la0, 6)], [round(lo1, 6), round(la1, 6)]], "azimut": round(az, 1),
            "rumbo_medio": None if rm is None else round(rm, 1), "n_medidas": len(rumbos), "motivo": motivo,
            "longitud_m": round(2 * semi)}


# ------------------------------------------------------------------ LÁMINA A3
def _mapa_ubicacion(S: Seccion, W: int, H: int, concesion: dict | None, punto_ruta: dict | None) -> Image.Image:
    lin = S.lin
    (lo1, la1), (lo2, la2) = lin.coords
    o, s, e, n = min(lo1, lo2), min(la1, la2), max(lo1, lo2), max(la1, la2)
    lado = max(e - o, n - s, 0.012)
    cx, cy = (o + e) / 2, (s + n) / 2
    mr = lm.Marco(cx - lado / 2, cy - lado / 2, cx + lado / 2, cy + lado / 2, W, H, margen=0.12)
    base = lm._fondo(mr, "relieve")
    geo = _exportar(f"{g.BASE}/{SERV50}/MapServer/export", mr.bbox, mr.epsg, (mr.W, mr.H), layers="show:7")
    if geo is not None:
        base = Image.alpha_composite(base, _opacidad(geo, 0.62))
    est = _exportar(f"{g.BASE}/{SERV50}/MapServer/export", mr.bbox, mr.epsg, (mr.W, mr.H), layers="show:2,3")
    if est is not None:
        base = Image.alpha_composite(base, est)
    capa = Image.new("RGBA", (mr.W, mr.H), (0, 0, 0, 0))
    dc = ImageDraw.Draw(capa)
    # corredor de proyección
    for sg in (-1, 1):
        a = mr.px(lin.E1 + lin.un * S.corredor * sg * 1, lin.N1 - lin.ue * S.corredor * sg)
        b = mr.px(lin.E2 + lin.un * S.corredor * sg * 1, lin.N2 - lin.ue * S.corredor * sg)
        _linea_disc(dc, a, b, 10, 8, (60, 60, 60, 200), 2)
    if concesion and concesion.get("geometria"):
        try:
            lm._dibujar_concesiones(dc, mr, [concesion], None)
        except Exception:  # noqa: BLE001
            pass
    pts = [p for p in S.D["puntos"] if p["tipo"] in ("estrato", "horizontal", "vertical", "invertido", "foto", "foliacion", "falla")]
    o2, s2, e2, n2 = mr.a_geo.transform(mr.X0, mr.Y0) + mr.a_geo.transform(mr.X1, mr.Y1)
    lm._dibujar_rumbos(dc, mr, pts, (o2, s2, e2, n2))
    a, b = mr.px(lin.E1, lin.N1), mr.px(lin.E2, lin.N2)
    dc.line([a, b], fill=(255, 255, 255, 255), width=10)
    dc.line([a, b], fill=(200, 16, 46, 255), width=5)
    f = _fuente(26, True)
    for (x, y), t in ((a, S.letra), (b, S.letra + "'")):
        dc.ellipse([x - 7, y - 7, x + 7, y + 7], fill=(200, 16, 46, 255), outline=(255, 255, 255, 255), width=2)
        dc.text((x, y - 12), t, font=f, fill=(200, 16, 46, 255), anchor="mb", stroke_width=4, stroke_fill=(255, 255, 255, 255))
    pr = lm.punto_ruta({"punto_ruta": punto_ruta}) if punto_ruta else None
    if pr:
        x, y = mr.geo_px(pr["lon"], pr["lat"])
        if 0 <= x <= mr.W and 0 <= y <= mr.H:
            lm.dibujar_punto_ruta(dc, x, y, r=9)
    base = Image.alpha_composite(base, capa)
    # norte y escala
    dn = ImageDraw.Draw(base)
    dn.polygon([(W - 30, 16), (W - 40, 44), (W - 30, 38), (W - 20, 44)], fill=(20, 24, 31, 255))
    dn.text((W - 30, 50), "N", font=_fuente(16, True), fill=(20, 24, 31, 255), anchor="mt")
    ancho_m = (mr.X1 - mr.X0)
    lg = _paso(0.3 * ancho_m, 1, (50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000))
    lpx = lg / ancho_m * W
    dn.rectangle([14, H - 24, 14 + lpx, H - 16], fill=(255, 255, 255, 230), outline=(20, 24, 31, 255))
    dn.rectangle([14, H - 24, 14 + lpx / 2, H - 16], fill=(20, 24, 31, 255))
    dn.text((14 + lpx + 8, H - 20), f"{_num(lg)} m", font=_fuente(14, True), fill=(20, 24, 31, 255), anchor="lm",
            stroke_width=3, stroke_fill=(255, 255, 255, 255))
    return base.convert("RGB")


def lamina(p: dict) -> bytes:
    """Lámina A3 «Perfil geológico A–A'» (tipo «perfil» de /lamina): corte, ubicación, leyenda, datos, medidas usadas."""
    q = dict(p.get("perfil") or {})
    if not q.get("linea"):
        raise ValueError("Falta la línea del perfil.")
    conc = q.get("concesion") or next(iter(p.get("concesiones") or []), None)
    pr = p.get("punto_ruta") or q.get("punto_ruta")
    S = Seccion(q)
    panel, anot_p, info = dibujar(S, conc, pr)
    W, H = lm.LW, lm.LH
    M, COL, MEM = lm.M, lm.COL, lm.MEMBRETE
    lam = Image.new("RGB", (W, H), (255, 255, 255))
    anot: list = []
    d = lm._Lienzo(lam, anot)
    nombre_area = (conc or {}).get("nombre") or p.get("titulo") or ""
    let = S.letra
    titulo = f"PERFIL GEOLÓGICO {let}–{let}'" + (f" · {nombre_area.upper()}" if nombre_area else "")
    d.rectangle([M, M, W - M, M + 64], fill=lm.TINTA)
    d.rectangle([M, M + 64, W - M, M + 69], fill=lm.COBRE)
    d.text((W / 2, M + 32), titulo[:120], font=_fuente(26, True), fill=(255, 255, 255), anchor="mm")
    x0, y0, x1, y1 = M, M + 90, W - M - COL - 24, H - M - MEM - 20
    # corte
    px_ = x0 + (x1 - x0 - panel.width) // 2
    lam.paste(panel, (px_, y0))
    for t in anot_p:
        anot.append([t[0] + px_, t[1] + y0, *t[2:]])
    d.rectangle([x0, y0 - 6, x1, y0 + panel.height + 4], outline=lm.LINEA, width=1)
    y = y0 + panel.height + 18
    # leyenda en 3 columnas
    items = leyenda(S, info)
    ncol = 3
    max_filas = max(1, int((y1 - y - 60) // 32))
    filas = min(math.ceil(len(items) / ncol), max_filas)
    if len(items) > ncol * filas:
        resto = len(items) - (ncol * filas - 1)
        items = items[:ncol * filas - 1] + [{"forma": "nada", "texto": f"… y {resto} elementos más"}]
    alto_ley = 52 + 32 * filas
    lm._panel(d, x0, y, x1, y + alto_ley, "LEYENDA", _fuente(17, True))
    anc = (x1 - x0 - 24) // ncol
    f_it, f_sub = _fuente(14), _fuente(12)
    for k, it in enumerate(items):
        cx = x0 + 14 + (k // filas) * anc
        cy = y + 48 + (k % filas) * 32
        _dibujar_item(lam, d, cx, cy, it, f_it, f_sub, anc)
    y += alto_ley + 14
    # medidas usadas
    meds = S.medidas
    if meds and y < y1 - 90:
        alto_t = y1 - y
        lm._panel(d, x0, y, x1, y + alto_t, "MEDIDAS ESTRUCTURALES USADAS (CARTA 1:50 000 DE INGEMMET)", _fuente(17, True))
        cols = [("N.º", 0.04), ("Tipo", 0.14), ("Unidad", 0.22), ("Rumbo / buz. / dir.", 0.14), ("Buz. aparente", 0.1),
                ("Posición en el perfil", 0.12), ("Proyección", 0.24)]
        fx, fh = _fuente(13), _fuente(13, True)
        xx = x0 + 12
        yy = y + 46
        for cab, fr in cols:
            d.text((xx, yy), cab, font=fh, fill=lm.TINTA_S)
            xx += (x1 - x0 - 24) * fr
        yy += 24
        d.line([(x0 + 10, yy - 4), (x1 - 10, yy - 4)], fill=lm.LINEA, width=1)
        caben = max(int((y + alto_t - yy - 8) // 22), 1)
        lista = meds if len(meds) <= caben else meds[:caben - 1]
        for m in lista:
            vals = [str(m["n"]), m["nombre_tipo"] + (" *" if m["invertido"] else ""), _corto(m["unidad"] or "—"),
                    f"{m['rumbo']:03.0f}° / {m['buz']:.0f}° / {cardinal(m['dir_az'])}",
                    f"{abs(m['aparente']):.0f}° hacia {let if m['aparente'] < 0 else let + chr(39)}",
                    f"{_num(m['d'])} m", ("directa a " + _num(abs(m['s'])) + " m, " + m["proy"]) if m["origen"] == "directa" else m["proy"]]
            xx = x0 + 12
            for (cab, fr), v in zip(cols, vals):
                txt = lm._envolver(v, fx, (x1 - x0 - 24) * fr - 8, d)[:1]
                d.text((xx, yy), txt[0] if txt else "", font=fx, fill=lm.NEGRO)
                xx += (x1 - x0 - 24) * fr
            yy += 22
        if len(lista) < len(meds):
            d.text((x0 + 12, yy), f"… y {len(meds) - len(lista)} medidas más", font=fx, fill=lm.GRIS)
    elif not meds and y < y1 - 60:
        d.text((x0 + 8, y + 10), "Sin medidas de rumbo y buzamiento de INGEMMET cerca de la línea: las capas se dibujan con la "
               "geometría de los ejes de pliegue o horizontales (supuesto).", font=_fuente(14), fill=lm.GRIS)
    # columna derecha
    cx0, cx1 = W - M - COL, W - M
    yc = M + 90
    alto_map = 560
    lm._panel(d, cx0, yc, cx1, yc + alto_map, "UBICACIÓN DEL PERFIL", _fuente(17, True))
    try:
        mapa = _mapa_ubicacion(S, COL - 24, alto_map - 52, conc, pr)
        lam.paste(mapa, (cx0 + 12, yc + 44))
    except Exception:  # noqa: BLE001
        d.text(((cx0 + cx1) / 2, yc + alto_map / 2), "Mapa de ubicación no disponible", font=_fuente(15), fill=lm.GRIS, anchor="mm")
    yc += alto_map + 14
    r = S.resumen()
    nm = r["n_medidas"]
    datos = [
        ("Azimut de A a A'".replace("A'", let + "'").replace("A ", let + " "), r["azimut_txt"]),
        ("Longitud del perfil", f"{_num(r['longitud_m'])} m"),
        ("Cotas de la superficie", f"{_num(r['cota_min'])} – {_num(r['cota_max'])} m s.n.m."),
        ("Escalas", f"H 1:{_num(r['escala_h'])} · V 1:{_num(r['escala_v'])} (EV ×{_num(S.ev, 0 if S.ev == int(S.ev) else 1)})"),
        ("Carta geológica", f"INGEMMET {r['carta']}"),
        ("Medidas usadas", f"{nm['directas']} directas · {nm['misma_unidad']} de la misma unidad · {nm['ejes']} de ejes"),
        ("Corredor de proyección", f"{_num(S.corredor / 1000, 1)} km a cada lado de la línea"),
        ("Fallas y pliegues", f"{len(S.fallas)} falla(s) · {sum(P['tipo'] in ('anticlinal', 'sinclinal') for P in S.pliegues)} eje(s) de pliegue"),
        (f"Punto {let} · {let}' (UTM {S.lin.zona} S)", f"{S.lin.E1:.0f} E {S.lin.N1:.0f} N · {S.lin.E2:.0f} E {S.lin.N2:.0f} N"),
    ]
    alto_d = 52 + 46 * len(datos)
    lm._panel(d, cx0, yc, cx1, yc + alto_d, "DATOS", _fuente(17, True))
    dy = yc + 48
    for k, v in datos:
        d.text((cx0 + 16, dy), k, font=_fuente(14), fill=lm.GRIS)
        for l_ in lm._envolver(v, _fuente(15, True), COL - 32, d)[:1]:
            d.text((cx0 + 16, dy + 18), l_, font=_fuente(15, True), fill=lm.NEGRO)
        dy += 46
    yc += alto_d + 14
    fallas_txt = [f"{F['etiqueta']}: {F['nombre_tipo'].lower()} {F['certeza']}, {F['buz']:.0f}° hacia el {cardinal(F['dir_buz'])} "
                  f"({F['criterio']})" for F in S.fallas]
    nota = ("Construcción PRELIMINAR (método de PerfilGeo): capas proyectadas con buzamientos aparentes (pliegue similar), "
            "fallas planas e intrusivos con forma referencial. Verificar en campo antes de usarla. "
            + (" ".join(fallas_txt) + " " if fallas_txt else "")
            + " ".join(S.avisos))
    fn = _fuente(13)
    for i, l_ in enumerate(lm._envolver(nota, fn, COL - 12, d)):
        if yc + 18 * i < H - M - MEM - 26:
            d.text((cx0 + 4, yc + 18 * i), l_, font=fn, fill=lm.GRIS)
    # cajetín
    la, lo = (S.lin.coords[0][1] + S.lin.coords[1][1]) / 2, (S.lin.coords[0][0] + S.lin.coords[1][0]) / 2
    try:
        q_ = lm.lugar(la, lo)
        lug = f"{q_['provincia']}, {q_['departamento']}" if q_["provincia"] != "—" else q_["departamento"]
    except Exception:  # noqa: BLE001
        lug = "—"
    p2 = {**p, "fuente": p.get("fuente") or "INGEMMET (carta geológica, estructuras) · Copernicus DEM 30 m"}
    lm._cajetin(lam, p2, f"PERFIL GEOLÓGICO {let}–{let}'", lug, S.lin.zona,
                f"H 1:{_num(S.N)} · V 1:{_num(round(S.N / S.ev))}")
    return lm.png_con_texto([lam], [anot])
