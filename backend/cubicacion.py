"""TONELAJE POR SECCIONES DE UNA CONCESIÓN (31/12/2026, pedido del usuario: «una vez que selecciono la capa o las capas
que quiero explotar, estimar la capacidad, el tonelaje: cuántos metros cúbicos y cuánto pesa»; el método que él conoce:
partir la capa en secciones, sacar el área de cada una y el volumen con una fórmula).

Solo para el análisis de UNA concesión (catastro, SIDEMCAT, coordenadas UTM o «mi petitorio»), no para cuadrículas.

Modelo, por cada parte de ≥ 1 ha de cada unidad elegida dentro de la concesión:
- NIVEL 0 (decisión del usuario) = cota de la vía más cercana a esa parte (red del MTC y trochas de OpenStreetMap:
  vias.cercana_a_zona), leída en el Copernicus DEM 30 m. Solo cuenta la roca POR ENCIMA del nivel 0. El usuario puede
  ponerlo a mano; sin vía a ≤ 25 km, la cota más baja de la parte (con aviso).
- Columna bajo cada punto del AFLORAMIENTO (la capa tapada por otra unidad no se cuenta): del terreno al piso, que es
  el más alto de: nivel 0 · base de la capa · terreno − espesor vertical.
  · Estratificadas (sedimentaria, volcánica, metamórfica) con rumbo y buzamiento: en cada sección, los dos contactos del
    afloramiento son planos que bajan con el buzamiento real (las secciones van en la dirección del buzamiento: el
    aparente = el real). Bajo el afloramiento la capa llega hasta el MÁS BAJO de los dos (casi siempre el del lado de
    arriba del buzamiento, pero si la ladera baja más empinada que las capas es el del otro lado). Un contacto que cae
    fuera de lo que se conoce de la carta no se usa. Orientación = media de las medidas de la carta 1:50 000
    (GEOCATMIN capa 0) de la MISMA unidad a ≤ 3 km; sin ellas, las de unidades vecinas a ≤ 2 km; medidas muy dispersas
    (posible pliegue) → sin base por buzamiento.
  · Depósitos cuaternarios: hasta su espesor (el del usuario o el típico del depósito, perfil.ESP_COBERTURA).
  · Intrusivos y subvolcánicos: toda la columna hasta el nivel 0.
  · Con espesor conocido (del usuario o GROSOR de la carta), ninguna columna pasa del espesor vertical (espesor / cos δ).
- SECCIONES perpendiculares al rumbo cada d m (25, 50 o 100 según el largo de la parte, o la del usuario), de un
  extremo al otro; área de cada sección = Σ columna × 5 m.
- VOLUMEN entre dos secciones consecutivas (regla de la cubicación de canteras): áreas medias d·(A1 + A2)/2 si sus
  áreas difieren ≤ 40 %; tronco de pirámide d/3·(A1 + A2 + √(A1·A2)) si difieren más.
- COMPROBACIÓN: prismas de 10 m × 5 m con el mismo modelo (la suma sin fórmulas); también separa lo que cae en áreas
  prohibidas y restringidas.
- Toneladas = m³ × peso específico aparente: lo pone el usuario en la app (aquí solo m³).
Es un RECURSO POTENCIAL: DEM de 30 m (±4 m), contactos de la carta 1:50 000 (±50 m); falta perforación y muestreo.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import Point, shape
from shapely.ops import unary_union

import geocatmin_rmi as g
import relieve

DS = 5.0                     # m entre puntos de una sección
PASO_PRISMAS = 10.0          # m entre las secciones finas de la comprobación
MAX_PRISMAS = 400
MAX_SECCIONES = 400
MARGEN_M = 1500.0            # m alrededor de la concesión: la carta para hallar los contactos de la capa
RADIO_MISMA_M = 3000.0       # m: medidas de la misma unidad
RADIO_OTRAS_M = 2000.0       # m: medidas de otras unidades (tendencia estructural local)
MIN_PARTE_HA = 1.0
MAX_PARTES = 6
MAX_AREA_HA = 20000.0
DIF_TRONCO = 0.40            # diferencia de áreas desde la que se usa el tronco de pirámide
R_MIN, R_AVISO = 0.6, 0.8    # coherencia de las medidas (1 = todas iguales)
BUZ_MAX = 89.0
KM_VIA_LEJOS = 5.0
TIPOS_ESTRATO = {"estrato", "horizontal", "vertical", "invertido", "foto"}
TIPO_TXT = {"sedimentario": "sedimentaria", "volcanico": "volcánica", "metamorfico": "metamórfica",
            "intrusivo": "intrusiva", "subvolcanico": "subvolcánica", "cobertura": "depósito cuaternario"}
FORMULAS = ("Entre dos secciones a d m: áreas medias V = d × (A1 + A2) / 2 si sus áreas difieren hasta 40 %; "
            "tronco de pirámide V = d / 3 × (A1 + A2 + √(A1 × A2)) si difieren más.")
NOTA = ("Recurso potencial, no reserva: relieve Copernicus DEM de 30 m (±4 m) y contactos de la carta 1:50 000 "
        "(±50 m). Solo cuenta la roca que aflora por encima del nivel 0; la capa tapada por otra unidad no se suma. "
        "Confirmar con topografía, calicatas, perforación y muestreo.")
_OCHO = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]
_CACHE: dict[str, tuple[float, dict]] = {}
_VIAS: dict[str, tuple[float, dict | None]] = {}
_CANDADO = threading.Lock()
TTL = 3600
TTL_VIAS = 24 * 3600


def _norm(s) -> str:
    return " ".join(g._sin_tildes(str(s or "")).upper().split())


def cardinal(az: float) -> str:
    return _OCHO[int(((az % 360) + 22.5) // 45) % 8]


def espaciado_auto(largo_m: float) -> float:
    """Separación entre secciones según el largo de la parte a lo largo del rumbo."""
    return 25.0 if largo_m <= 1000 else 50.0 if largo_m <= 3000 else 100.0


def volumen_entre(a1: float, a2: float, d: float) -> tuple[float, str, float]:
    """Volumen (m³) entre dos secciones de áreas a1, a2 (m²) separadas d m, la fórmula usada y la diferencia (0–1)."""
    amax, amin = max(a1, a2), min(a1, a2)
    if amax <= 0 or d <= 0:
        return 0.0, "—", 0.0
    dif = (amax - amin) / amax
    if dif <= DIF_TRONCO:
        return d * (a1 + a2) / 2, "áreas medias", dif
    return d / 3 * (a1 + a2 + math.sqrt(a1 * a2)), "tronco de pirámide", dif


BUZ_EMPINADO = 70.0          # ° desde el que una capa puede anotarse buzando a cualquiera de los dos lados


def orientacion(medidas: list[dict]) -> dict | None:
    """Rumbo y buzamiento medios (ponderados por «w») de planos {buz, dir_az}: media de las normales hacia arriba
    (= polos en el hemisferio inferior de la red estereográfica), así los flancos de un pliegue dan una media dispersa
    (R bajo). Solo entre capas casi verticales (≥ 70°) una normal opuesta se voltea: 86° al E y 86° al O son casi el
    mismo plano. R = coherencia (1 = todas iguales)."""
    if not medidas:
        return None
    V = np.array([(math.sin(math.radians(m["buz"])) * math.sin(math.radians(m["dir_az"])),
                   math.sin(math.radians(m["buz"])) * math.cos(math.radians(m["dir_az"])),
                   math.cos(math.radians(m["buz"]))) for m in medidas])
    W = np.array([float(m.get("w", 1.0)) for m in medidas])
    buz = np.array([float(m["buz"]) for m in medidas])
    i_ref = int(np.argmax(W))
    ref = V[i_ref]
    sg = np.where((V @ ref < 0) & (buz >= BUZ_EMPINADO) & (buz[i_ref] >= BUZ_EMPINADO), -1.0, 1.0)
    s = (V * (sg * W)[:, None]).sum(axis=0)
    norma = float(np.linalg.norm(s))
    if norma <= 1e-9:
        return None
    n = s / norma
    if n[2] < 0:
        n = -n
    buz = math.degrees(math.acos(min(1.0, max(-1.0, float(n[2])))))
    dir_az = math.degrees(math.atan2(float(n[0]), float(n[1]))) % 360 if buz > 1e-6 else 0.0
    return {"buz": buz, "dir_az": dir_az, "rumbo": (dir_az - 90) % 360, "R": norma / float(W.sum()), "n": len(medidas)}


def _misma_unidad(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if _norm(a) == _norm(b):
        return True
    try:
        import evidencia_bib as ev
        return ev.coincide_unidad(a, b)
    except Exception:  # noqa: BLE001
        return False


def _muestrear(z: np.ndarray, esq: tuple, lon, lat) -> np.ndarray:
    """Cota bilineal del DEM (grilla de 1″, esquina NO «esq») en los puntos; NaN fuera o sin dato."""
    n0, o0 = esq
    h, w = z.shape
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    r = (n0 - lat) / relieve.PX - 0.5
    c = (lon - o0) / relieve.PX - 0.5
    fuera = (r < -0.5) | (c < -0.5) | (r > h - 0.5) | (c > w - 0.5)
    r0 = np.clip(np.floor(r).astype(int), 0, max(h - 2, 0))
    c0 = np.clip(np.floor(c).astype(int), 0, max(w - 2, 0))
    fr, fc = np.clip(r - r0, 0, 1), np.clip(c - c0, 0, 1)
    r1, c1 = np.minimum(r0 + 1, h - 1), np.minimum(c0 + 1, w - 1)
    q = np.stack([z[r0, c0], z[r0, c1], z[r1, c0], z[r1, c1]]).astype(float)
    pes = np.stack([(1 - fr) * (1 - fc), (1 - fr) * fc, fr * (1 - fc), fr * fc])
    ok = ~np.isnan(q)
    num = np.sum(np.where(ok, q * pes, 0.0), axis=0)
    den = np.sum(np.where(ok, pes, 0.0), axis=0)
    out = np.where(den > 1e-9, num / np.maximum(den, 1e-9), np.nan)
    out[fuera] = np.nan
    return out


def _tramos_verdad(m: np.ndarray) -> list[tuple[int, int]]:
    """(inicio, fin) de cada tramo seguido de True."""
    if not m.any():
        return []
    d = np.diff(np.r_[0, m.astype(np.int8), 0])
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1) - 1))


def _a_utm(t: Transformer, geom):
    return shapely.transform(geom, lambda xy: np.column_stack(t.transform(xy[:, 0], xy[:, 1])))


def _nombre_unidad(a: dict) -> str:
    """Mismo criterio que geocatmin_rmi.buscar para el nombre de la zona: UNIDAD o, en la 1:100 000, NAME."""
    return str(a.get("UNIDAD") or "").strip() or str(a.get("NAME") or "").strip()


# ----------------------------------------------------------------- datos en vivo (se reemplazan en las pruebas)
def _carta(region, escalas: set[str]) -> tuple[list[tuple[str, dict, object]], list[str]]:
    """Polígonos de la carta alrededor de la concesión (todas las unidades): [(escala, atributos, geometría)]."""
    import perfil
    out, avisos = [], []
    for esc in sorted(escalas):
        serv, capa, to = (perfil.SERV50, 7, 40) if esc == "50K" else (perfil.SERV100, 6, 25)
        try:
            feats, _ = perfil._consultar(serv, capa, region, to, esc)
            out += [(esc, f["a"], f["g"]) for f in feats]
        except Exception:  # noqa: BLE001
            avisos.append(f"La carta {'1:50 000' if esc == '50K' else '1:100 000'} no respondió alrededor de la concesión: "
                          "sin sus contactos no se ubica la base de la capa (se usa el nivel 0 y el espesor).")
    return out, avisos


def _medidas_carta(s: float, o: float, n: float, e: float) -> tuple[list[dict], str | None]:
    import estructuras
    try:
        return estructuras.en_recuadro(s, o, n, e)["puntos"], None
    except Exception as ex:  # noqa: BLE001
        return [], f"No se pudieron leer las medidas de rumbo y buzamiento ({type(ex).__name__})."


def _restricciones(C) -> tuple[list[dict], str | None]:
    import restricciones
    try:
        return restricciones.consultar(C), None
    except Exception as ex:  # noqa: BLE001
        return [], f"No se pudo separar lo que cae en áreas protegidas o restringidas ({type(ex).__name__})."


def _via(clave: str, parte_geo) -> dict | None:
    ahora = time.time()
    with _CANDADO:
        c = _VIAS.get(clave)
        if c and ahora - c[0] < TTL_VIAS:
            return c[1]
    import vias
    try:
        r = vias.cercana_a_zona(parte_geo)
    except Exception:  # noqa: BLE001  (no se guarda: el siguiente pedido vuelve a buscar)
        return None
    with _CANDADO:
        if len(_VIAS) > 500:
            _VIAS.clear()
        _VIAS[clave] = (ahora, r)
    return r


def _cota_punto(lat: float, lon: float) -> float | None:
    try:
        z, esq = relieve.dem(lat - 0.002, lon - 0.002, lat + 0.002, lon + 0.002)
        v = float(_muestrear(z, esq, [lon], [lat])[0])
        return None if math.isnan(v) else v
    except Exception:  # noqa: BLE001
        return None


def _cota_min(parte_m, z, esq, a_geo) -> float:
    """Cota más baja de la parte (muestreo cada ~15 m del interior y del borde)."""
    x0, y0, x1, y1 = parte_m.bounds
    paso = max(15.0, math.sqrt(max((x1 - x0) * (y1 - y0), 1.0) / 40000))
    gx, gy = np.meshgrid(np.arange(x0, x1 + paso, paso), np.arange(y0, y1 + paso, paso))
    gx, gy = gx.ravel(), gy.ravel()
    dentro = shapely.contains_xy(parte_m, gx, gy)
    bx, by = np.asarray(parte_m.exterior.coords).T
    xs, ys = np.r_[gx[dentro], bx], np.r_[gy[dentro], by]
    zz = _muestrear(z, esq, *a_geo.transform(xs, ys))
    return float(np.nanmin(zz)) if np.isfinite(zz).any() else float(np.nanmin(z))


# ----------------------------------------------------------------- medidas de una parte
def _medidas_parte(puntos: list[dict], parte_m, unidad: str, tipo: str, a_utm: Transformer) -> tuple[list[dict], str]:
    import perfil
    misma, otras = [], []
    for p in puntos:
        t = p.get("tipo")
        if t not in TIPOS_ESTRATO and not (t == "foliacion" and tipo == "metamorfico"):
            continue
        buz = p.get("buz")
        if buz is None:
            buz = 0.0 if t == "horizontal" else 90.0 if t == "vertical" else None
        if buz is None or not 0 <= float(buz) <= 90:
            continue
        try:
            rumbo = float(p["rumbo"])
            x, y = a_utm.transform(float(p["lon"]), float(p["lat"]))
        except (KeyError, TypeError, ValueError):
            continue
        dist = float(parte_m.distance(Point(x, y)))
        m = {"rumbo": rumbo, "buz": float(buz), "dir_az": perfil.dir_buzamiento(rumbo, p.get("dir")), "dist_m": dist,
             "unidad": p.get("unidad") or "", "tipo": t, "w": 1.0 / (1.0 + dist / 500.0)}
        if dist <= RADIO_MISMA_M and _misma_unidad(m["unidad"], unidad):
            misma.append(m)
        elif dist <= RADIO_OTRAS_M:
            otras.append(m)
    if misma:
        return misma, "misma unidad"
    if otras:
        return otras, "unidades vecinas"
    return [], "sin medidas"


# ----------------------------------------------------------------- secciones de una parte
class _Parte:
    """Secciones de una parte: ejes (u a lo largo del rumbo, v en la dirección del buzamiento) y columna por punto."""

    def __init__(self, parte_m, region_m, unidad_m, z, esq, a_geo, nivel0: float, cap: float | None,
                 tan_buz: float | None, ori: dict | None, prohib_m=None, restr_m=None):
        self.parte, self.region, self.unidad = parte_m, region_m, unidad_m
        for geom in (parte_m, region_m, unidad_m, prohib_m, restr_m):
            if geom is not None:
                shapely.prepare(geom)
        self.prohib, self.restr = prohib_m, restr_m
        self.z, self.esq, self.a_geo = z, esq, a_geo
        self.nivel0, self.cap, self.tan = nivel0, cap, tan_buz
        c = parte_m.centroid
        self.ox, self.oy = c.x, c.y
        if ori is not None:
            a = math.radians(ori["dir_az"])
            self.ve, self.vn = math.sin(a), math.cos(a)
        else:   # sin orientación: secciones que cortan el eje largo de la parte
            cs = list(parte_m.minimum_rotated_rectangle.exterior.coords)
            (x0, y0), (x1, y1), (x2, y2) = cs[0], cs[1], cs[2]
            l1, l2 = math.hypot(x1 - x0, y1 - y0), math.hypot(x2 - x1, y2 - y1)
            ux, uy = ((x1 - x0) / l1, (y1 - y0) / l1) if l1 >= l2 and l1 > 0 else ((x2 - x1) / max(l2, 1e-9), (y2 - y1) / max(l2, 1e-9))
            self.ve, self.vn = uy, -ux
        self.ue, self.un = self.vn, -self.ve
        xs, ys = np.asarray(parte_m.exterior.coords if parte_m.geom_type == "Polygon" else
                            [p for q in parte_m.geoms for p in q.exterior.coords]).T
        u = (xs - self.ox) * self.ue + (ys - self.oy) * self.un
        self.u0, self.u1 = float(u.min()), float(u.max())
        rg = region_m if region_m is not None else parte_m
        rx, ry = np.asarray(rg.exterior.coords if rg.geom_type == "Polygon" else
                            [p for q in rg.geoms for p in q.exterior.coords]).T
        v = (rx - self.ox) * self.ve + (ry - self.oy) * self.vn
        self.vs = np.arange(float(v.min()) - DS, float(v.max()) + DS, DS)

    @property
    def largo(self) -> float:
        return self.u1 - self.u0

    def seccion(self, u: float, extra: bool = False) -> dict:
        vs = self.vs
        x = self.ox + u * self.ue + vs * self.ve
        y = self.oy + u * self.un + vs * self.vn
        dentro = shapely.contains_xy(self.parte, x, y)
        if not dentro.any():
            return {"area": 0.0, "ancho": 0.0, "alto": 0.0, "dentro": 0}
        lon, lat = self.a_geo.transform(x, y)
        z = _muestrear(self.z, self.esq, lon, lat)
        piso = np.full(len(vs), float(self.nivel0))
        if self.cap is not None:
            piso = np.maximum(piso, z - self.cap)
        if self.tan is not None and self.unidad is not None:
            en_u = shapely.contains_xy(self.unidad, x, y)
            conocido = shapely.contains_xy(self.region, x, y) if self.region is not None else np.ones(len(vs), bool)
            base = np.full(len(vs), -np.inf)
            for a, b in _tramos_verdad(en_u & np.isfinite(z)):
                idx = np.arange(a, b + 1)
                planos = []
                # el contacto está entre la última muestra fuera y la primera dentro: se toma a media distancia
                if a > 0 and conocido[a - 1]:                                  # contacto real en el borde de arriba
                    zc = (z[a] + z[a - 1]) / 2 if np.isfinite(z[a - 1]) else z[a]
                    planos.append(zc - (vs[idx] - (vs[a] - DS / 2)) * self.tan)
                if b < len(vs) - 1 and conocido[b + 1]:                        # contacto real en el borde de abajo
                    zc = (z[b] + z[b + 1]) / 2 if np.isfinite(z[b + 1]) else z[b]
                    planos.append(zc - (vs[idx] - (vs[b] + DS / 2)) * self.tan)
                if len(planos) == 2:
                    base[idx] = np.minimum(planos[0], planos[1])
                elif planos:          # un solo contacto conocido: es la base solo donde queda bajo el terreno
                    base[idx] = np.where(planos[0] < z[idx], planos[0], -np.inf)
            piso = np.maximum(piso, base)
        ok = dentro & np.isfinite(z)
        h = np.where(ok, np.clip(z - piso, 0, None), 0.0)
        out = {"area": float(h.sum() * DS), "ancho": float(dentro.sum() * DS), "alto": float(h.max()), "dentro": int(ok.sum())}
        if extra:
            zz = z[ok]
            out["sobre"] = int((ok & (z > self.nivel0)).sum())
            out["zmin"] = float(zz.min()) if zz.size else None
            out["zmax"] = float(zz.max()) if zz.size else None
            out["prohib"] = float(h[shapely.contains_xy(self.prohib, x, y)].sum() * DS) if self.prohib is not None else 0.0
            out["restr"] = float(h[shapely.contains_xy(self.restr, x, y)].sum() * DS) if self.restr is not None else 0.0
        return out


def cubicar(P: _Parte, espaciado: float = 0) -> dict:
    """Secciones con las fórmulas + la comprobación por prismas de una parte."""
    W = max(P.largo, 1e-6)
    d = float(espaciado) if espaciado and espaciado > 0 else espaciado_auto(W)
    d = max(min(d, W / 3), min(1.0, W / 3))
    eps = min(0.5, W / 20)
    n = int(min(MAX_SECCIONES, max(2, math.ceil((W - 2 * eps) / d))))
    d_eff = (W - 2 * eps) / n
    secciones, areas = [], []
    for k in range(n + 1):
        s = P.seccion(P.u0 + eps + k * d_eff)
        areas.append(s["area"])
        secciones.append({"n": k + 1, "posicion_m": round(k * d_eff, 1), "area_m2": round(s["area"]),
                          "ancho_m": round(s["ancho"]), "alto_max_m": round(s["alto"], 1)})
    total, tramos = 0.0, []
    for i in range(n):
        v, formula, dif = volumen_entre(areas[i], areas[i + 1], d_eff)
        total += v
        tramos.append({"de": i + 1, "a": i + 2, "d_m": round(d_eff, 1), "a1_m2": round(areas[i]), "a2_m2": round(areas[i + 1]),
                       "dif_pct": round(100 * dif, 1), "formula": formula, "volumen_m3": round(v)})
    # comprobación: prismas de PASO_PRISMAS × DS m
    m = int(min(MAX_PRISMAS, max(3, round(W / PASO_PRISMAS))))
    p = W / m
    vp = prohib = restr = 0.0
    sobre = dentro = 0
    zmin, zmax, alto = math.inf, -math.inf, 0.0
    for j in range(m):
        s = P.seccion(P.u0 + (j + 0.5) * p, extra=True)
        vp += s["area"] * p
        if s["dentro"]:
            prohib += s["prohib"] * p
            restr += s["restr"] * p
            sobre += s["sobre"]
            dentro += s["dentro"]
            zmin, zmax = min(zmin, s["zmin"]), max(zmax, s["zmax"])
            alto = max(alto, s["alto"])
    sobre_ha = sobre * DS * p / 1e4
    return {"d_m": round(d_eff, 1), "espaciado_pedido_m": round(d, 1), "n_secciones": n + 1, "largo_m": round(W),
            "secciones": secciones, "tramos": tramos, "volumen_m3": round(total), "volumen_prismas_m3": round(vp),
            "dif_pct": round(100 * abs(total - vp) / vp, 1) if vp > 0 else 0.0,
            "area_sobre_nivel0_ha": round(sobre_ha, 2), "area_muestreada_ha": round(dentro * DS * p / 1e4, 2),
            "cota_min": round(zmin) if zmin < math.inf else None, "cota_max": round(zmax) if zmax > -math.inf else None,
            "alto_max_m": round(alto, 1), "espesor_medio_m": round(vp / (sobre_ha * 1e4), 1) if sobre_ha > 0 else 0.0,
            "prohibido_m3": round(total * prohib / vp) if vp > 0 else 0, "restringido_m3": round(total * restr / vp) if vp > 0 else 0}


# ----------------------------------------------------------------- cálculo principal
def _validar(concesion: dict, zonas: list[dict]):
    try:
        C = g._limpiar(shape((concesion or {}).get("geometria")))
    except Exception as e:  # noqa: BLE001
        raise ValueError("La concesión no tiene un polígono válido.") from e
    if C is None or C.is_empty or C.geom_type not in ("Polygon", "MultiPolygon"):
        raise ValueError("La concesión no tiene un polígono válido.")
    c = C.representative_point()
    if not (-82 <= c.x <= -68 and -19 <= c.y <= 0.5):
        raise ValueError("La concesión debe estar en el Perú.")
    if g.area_ha(C) > MAX_AREA_HA:
        raise ValueError(f"El área pasa de {MAX_AREA_HA:,.0f} ha: el tonelaje por secciones es para una concesión.".replace(",", " "))
    if not zonas:
        raise ValueError("Elige al menos una unidad en «Unidades en la Prioridad».")
    return C


def calcular(concesion: dict, zonas: list[dict], espaciado: float = 0, nivel0: dict | None = None,
             espesor: dict | None = None) -> dict:
    t0 = time.time()
    nivel0 = {str(k): float(v) for k, v in (nivel0 or {}).items() if v is not None}
    espesor = {_norm(k): float(v) for k, v in (espesor or {}).items() if v}
    if espaciado and not 5 <= float(espaciado) <= 500:
        raise ValueError("La separación entre secciones debe estar entre 5 y 500 m.")
    if any(not -500 <= v <= 7000 for v in nivel0.values()):
        raise ValueError("El nivel 0 debe ser una cota entre -500 y 7 000 m.")
    if any(not 0.5 <= v <= 3000 for v in espesor.values()):
        raise ValueError("El espesor de una capa debe estar entre 0,5 y 3 000 m.")
    C = _validar(concesion, zonas)
    clave = hashlib.sha1(json.dumps({"c": C.wkt, "z": [(z.get("unidad"), z.get("escala"), json.dumps(z.get("geometria"), sort_keys=True))
                                                        for z in zonas], "d": espaciado, "n0": nivel0, "e": espesor},
                                    sort_keys=True, default=str).encode()).hexdigest()
    with _CANDADO:
        if clave in _CACHE and time.time() - _CACHE[clave][0] < TTL:
            return _CACHE[clave][1]
    avisos: list[str] = []
    fallo = False
    zona_utm = int((C.representative_point().x + 180) // 6) + 1
    a_utm = Transformer.from_crs(4326, 32700 + zona_utm, always_xy=True)
    a_geo = Transformer.from_crs(32700 + zona_utm, 4326, always_xy=True)
    # --- unidades y sus partes dentro de la concesión
    grupos: dict[str, dict] = {}
    for zn in zonas:
        try:
            gz = g._limpiar(shape(zn.get("geometria")))
        except Exception:  # noqa: BLE001
            continue
        if gz is None or gz.is_empty:
            continue
        gz = g._limpiar(gz.intersection(C))
        if gz is None or gz.is_empty:
            continue
        nombre = str(zn.get("unidad") or "").strip() or "Unidad sin nombre"
        gr = grupos.setdefault(nombre, {"geoms": [], "escalas": set(), "zonas": []})
        gr["geoms"].append(gz)
        gr["escalas"].add(zn.get("escala") or "50K")
        gr["zonas"].append(zn)
    if not grupos:
        raise ValueError("Las unidades elegidas no afloran dentro de la concesión.")
    unidades = []
    for nombre, gr in grupos.items():
        geo = g._limpiar(unary_union(gr["geoms"]))
        partes = sorted([p for p in getattr(geo, "geoms", [geo]) if p.geom_type == "Polygon"], key=lambda p: -g.area_ha(p))
        grandes = [p for p in partes if g.area_ha(p) >= MIN_PARTE_HA]
        usadas, resto = grandes[:MAX_PARTES], grandes[MAX_PARTES:] + [p for p in partes if g.area_ha(p) < MIN_PARTE_HA]
        unidades.append({"unidad": nombre, "escalas": gr["escalas"], "zonas": gr["zonas"], "partes": usadas,
                         "omitidas_ha": round(sum(g.area_ha(p) for p in resto), 2)})
    if not any(u["partes"] for u in unidades):
        raise ValueError(f"Las unidades elegidas no tienen afloramientos de al menos {MIN_PARTE_HA:g} ha dentro de la concesión.")
    # --- datos en vivo, en paralelo: carta alrededor, medidas, áreas protegidas y vía más cercana de cada parte
    mg_lat = MARGEN_M / 110574
    region = C.buffer(mg_lat)
    s, o, n, e = C.bounds[1], C.bounds[0], C.bounds[3], C.bounds[2]
    dl = RADIO_MISMA_M / 110574
    dlo = RADIO_MISMA_M / (111320 * math.cos(math.radians((s + n) / 2)))
    escalas = set().union(*(u["escalas"] for u in unidades))
    for u in unidades:
        u["claves"] = []
        for p in u["partes"]:
            c = p.representative_point()
            u["claves"].append(f"{u['unidad']}@{c.y:.4f},{c.x:.4f}")
    with ThreadPoolExecutor(max_workers=6) as ex:
        f_carta = ex.submit(_carta, region, escalas)
        f_med = ex.submit(_medidas_carta, s - dl, o - dlo, n + dl, e + dlo) if (n - s + 2 * dl) <= 0.6 and (e - o + 2 * dlo) <= 0.6 else None
        f_res = ex.submit(_restricciones, C)
        f_vias = {k: ex.submit(_via, k, p) for u in unidades for k, p in zip(u["claves"], u["partes"]) if k not in nivel0}
        carta, av = f_carta.result()
        avisos += av
        fallo |= bool(av)
        if f_med is None:
            puntos, av = [], "La concesión es muy grande para leer las medidas de rumbo y buzamiento."
        else:
            puntos, av = f_med.result()
        if av:
            avisos.append(av)
            fallo = True
        areas_r, av = f_res.result()
        if av:
            avisos.append(av)
            fallo = True
        vias_p = {k: f.result() for k, f in f_vias.items()}
    # --- relieve de la concesión y su margen
    rb = region.bounds
    import perfil
    try:
        z, esq = relieve.dem(rb[1], rb[0], rb[3], rb[2])
    except Exception as ex:  # noqa: BLE001
        raise perfil.SinRespuesta(f"No se pudo leer el relieve (Copernicus DEM): {type(ex).__name__}") from ex
    if not np.isfinite(z).any():
        if relieve.falta_descargar(rb[1], rb[0], rb[3], rb[2]):
            raise perfil.SinRespuesta("No se pudo bajar el relieve de la zona (Copernicus DEM en AWS).")
        raise ValueError("No hay datos de relieve en la concesión.")
    region_m = _a_utm(a_utm, region)
    prohib_m = restr_m = None
    nombres_r: dict[str, set] = {"prohibido": set(), "restringido": set()}
    geoms_r: dict[str, list] = {"prohibido": [], "restringido": []}
    for ar in areas_r:
        gg = ar.get("_geom")
        nv = ar.get("nivel") if ar.get("nivel") in ("prohibido", "restringido") else "prohibido"
        if gg is not None and not gg.is_empty:
            geoms_r[nv].append(gg)
            nombres_r[nv].add(str(ar.get("nombre") or ar.get("tipo") or "").strip())
    if geoms_r["prohibido"]:
        prohib_m = _a_utm(a_utm, g._limpiar(unary_union(geoms_r["prohibido"])))
    if geoms_r["restringido"]:
        restr_m = _a_utm(a_utm, g._limpiar(unary_union(geoms_r["restringido"])))
    salida, total, total_p, total_ha, prohib_t, restr_t = [], 0.0, 0.0, 0.0, 0.0, 0.0
    for u in unidades:
        nombre = u["unidad"]
        feats = [(esc, a, gg) for esc, a, gg in carta if _norm(_nombre_unidad(a)) == _norm(nombre)]
        z0 = max(u["zonas"], key=lambda q: float(q.get("area_ha") or 0))
        esc0 = sorted(u["escalas"])[0]
        if feats:
            f0 = max(feats, key=lambda f: f[2].area)
            info = perfil.clasificar(f0[1], f0[0])
        else:
            info = perfil.clasificar({"UNIDAD": nombre, "LITOLOGIA": z0.get("litologia") or "", "DESCRIP": z0.get("descripcion") or "",
                                      "LITO1": z0.get("roca_dominante") or ""}, esc0)
        tipo = info["tipo"]
        estrat = tipo in ("sedimentario", "volcanico", "metamorfico")
        T, T_origen = espesor.get(_norm(nombre)), "tu dato"
        if T is None and info.get("espesor"):
            T, T_origen = float(info["espesor"]), ("típico del depósito" if tipo == "cobertura" else "carta (grosor)")
        if T is None:
            T_origen = None
        unidad_m = None
        if estrat and feats:
            try:
                full = g._limpiar(unary_union([gg for _, _, gg in feats] + u["partes"]).intersection(region))
                unidad_m = _a_utm(a_utm, full) if full is not None and not full.is_empty else None
            except Exception:  # noqa: BLE001
                unidad_m = None
        av_u: list[str] = []
        if estrat and not feats and not any("carta" in a for a in avisos):
            av_u.append("La unidad no se encontró en la carta alrededor de la concesión: sin sus contactos, el piso es el nivel 0"
                        + (" y su espesor." if T else "."))
        partes_out, vol_u, vol_pu, ha_u = [], 0.0, 0.0, 0.0
        for k, (clave_p, parte) in enumerate(zip(u["claves"], u["partes"])):
            parte_m = _a_utm(a_utm, parte)
            av: list[str] = []
            c = parte.representative_point()
            # nivel 0
            if clave_p in nivel0:
                n0 = {"cota": round(nivel0[clave_p], 1), "origen": "manual", "via": None, "m": None}
            else:
                vr = vias_p.get(clave_p)
                cota_v = _cota_punto(vr["punto_via"]["lat"], vr["punto_via"]["lon"]) if vr else None
                if vr and cota_v is not None:
                    n0 = {"cota": round(cota_v, 1), "origen": "vía", "via": vr.get("via"), "m": vr.get("m"),
                          "punto_via": vr.get("punto_via")}
                    if "proyect" in _norm((vr.get("via") or {}).get("superficie")).lower():
                        av.append("La vía más cercana figura como «Proyecto» en el MTC (puede no estar construida): "
                                  "si no existe, pon el nivel 0 a mano con la cota del acceso real.")
                    if (vr.get("m") or 0) > KM_VIA_LEJOS * 1000:
                        av.append(f"La vía más cercana está a {vr['m'] / 1000:.1f} km: el nivel 0 sale de una vía lejana; "
                                  "cámbialo si piensas abrir otro acceso.")
                else:
                    n0 = {"cota": round(_cota_min(parte_m, z, esq, a_geo), 1), "origen": "sin vía", "via": None, "m": None}
                    av.append("No se halló una vía a menos de 25 km (o no respondió): el nivel 0 es la cota más baja de la parte. "
                              "Ponlo a mano si conoces el acceso.")
            # rumbo y buzamiento
            ori, estructura, tan_b = None, None, None
            if estrat:
                meds, origen = _medidas_parte(puntos, parte_m, nombre, tipo, a_utm)
                ori = orientacion(meds)
                if ori:
                    usable = ori["R"] >= R_MIN and unidad_m is not None
                    estructura = {"rumbo": round(ori["rumbo"]), "buz": round(ori["buz"]), "dir_az": round(ori["dir_az"]),
                                  "dir": cardinal(ori["dir_az"]), "n": ori["n"], "origen": origen, "coherencia": round(ori["R"], 2),
                                  "usada": usable}
                    if ori["R"] < R_MIN:
                        av.append(f"Las {ori['n']} medidas de rumbo y buzamiento están muy dispersas (posible pliegue): "
                                  "no se usa la base de la capa por buzamiento.")
                    elif ori["R"] < R_AVISO:
                        av.append(f"Las medidas de rumbo y buzamiento están algo dispersas (coherencia {ori['R']:.2f}): "
                                  "posible pliegue; revisa el resultado.")
                    if origen == "unidades vecinas":
                        av.append("No hay medidas de esta unidad a ≤ 3 km: se usó la tendencia de las unidades vecinas a ≤ 2 km.")
                    if ori["n"] < 3 and ori["R"] >= R_MIN:
                        av.append(f"Solo {'hay una medida' if ori['n'] == 1 else 'hay 2 medidas'} de rumbo y buzamiento: "
                                  "verifica la orientación de la capa en el campo.")
                    if usable:
                        tan_b = math.tan(math.radians(min(ori["buz"], BUZ_MAX)))
                    else:
                        ori = ori if ori["R"] >= R_MIN else None
                else:
                    av.append("Sin medidas de rumbo y buzamiento cerca: no se ubica la base de la capa"
                              + (f"; el piso es el nivel 0 con un espesor de {T:g} m." if T else "; se cuenta toda la columna hasta el nivel 0."))
            cap = None
            if tipo in ("intrusivo", "subvolcanico"):
                piso_txt = "nivel 0 (roca intrusiva: toda la columna)"
            elif tipo == "cobertura":
                cap = T
                piso_txt = f"nivel 0 y espesor del depósito ({T:g} m, {T_origen})" if T else "nivel 0"
            else:
                if T:   # espesor verdadero → vertical: T / cos δ si se conoce el buzamiento
                    cap = T / math.cos(math.radians(min(ori["buz"], 80.0))) if ori is not None else T
                if tan_b is not None:
                    piso_txt = "nivel 0 y base de la capa según su buzamiento" + (f" (espesor {T:g} m)" if T else "")
                else:
                    piso_txt = "nivel 0" + (f" y espesor de la capa ({T:g} m)" if T else "")
            con_base = tan_b is not None
            P = _Parte(parte_m, region_m if con_base else None, unidad_m if con_base else None,
                       z, esq, a_geo, n0["cota"], cap, tan_b, ori, prohib_m, restr_m)
            r = cubicar(P, espaciado)
            if r["cota_max"] is None:
                av.append("No hay datos de relieve en esta parte: no se pudo calcular su volumen.")
            elif r["volumen_m3"] == 0 and r["cota_max"] <= n0["cota"]:
                av.append(f"El nivel 0 ({n0['cota']:.0f} m) está por encima de toda la parte (cota máxima {r['cota_max']} m): "
                          "no hay volumen sobre él. Ponlo a mano si piensas abrir un acceso más abajo.")
            elif r["area_sobre_nivel0_ha"] < 0.25 * g.area_ha(parte):
                av.append("La mayor parte del afloramiento queda por debajo del nivel 0.")
            if r["dif_pct"] > 10:
                av.append(f"Las secciones y los prismas difieren {r['dif_pct']:.0f} %: la capa cambia mucho entre secciones; "
                          "prueba una separación menor.")
            ha = g.area_ha(parte)
            partes_out.append({"clave": clave_p, "n": k + 1, "area_ha": round(ha, 2), "centro": [round(c.y, 6), round(c.x, 6)],
                               "nivel0": n0, "estructura": estructura, "piso": piso_txt, **r, "avisos": av})
            vol_u += r["volumen_m3"]
            vol_pu += r["volumen_prismas_m3"]
            ha_u += ha
            prohib_t += r["prohibido_m3"]
            restr_t += r["restringido_m3"]
        total += vol_u
        total_p += vol_pu
        total_ha += ha_u
        salida.append({"unidad": nombre, "escala": esc0, "tipo": tipo, "tipo_txt": TIPO_TXT.get(tipo, tipo),
                       "espesor_m": T, "espesor_origen": T_origen, "area_ha": round(ha_u, 2), "volumen_m3": round(vol_u),
                       "volumen_prismas_m3": round(vol_pu), "partes": partes_out, "omitidas_ha": u["omitidas_ha"], "avisos": av_u})
    res = {
        "concesion": {"codigo": (concesion or {}).get("codigo"), "nombre": (concesion or {}).get("nombre"),
                      "area_ha": round(g.area_ha(C), 2)},
        "unidades": salida,
        "total": {"volumen_m3": round(total), "volumen_prismas_m3": round(total_p), "area_ha": round(total_ha, 2),
                  "prohibido_m3": round(prohib_t), "restringido_m3": round(restr_t),
                  "areas_prohibidas": sorted(x for x in nombres_r["prohibido"] if x),
                  "areas_restringidas": sorted(x for x in nombres_r["restringido"] if x)},
        "metodo": ("Secciones perpendiculares al rumbo de las capas, de un extremo al otro de cada parte; área de cada sección = "
                   "suma de las columnas de roca entre el terreno y el piso (nivel 0 = cota de la vía más cercana, base de la "
                   "capa según su buzamiento o espesor) cada 5 m."),
        "formulas": FORMULAS, "nota": NOTA, "avisos": avisos,
        "fuentes": ["Copernicus DEM GLO-30 (ESA, 30 m) · AWS Open Data",
                    "INGEMMET · GEOCATMIN: carta geológica " + " y ".join("1:50 000" if x == "50K" else "1:100 000" for x in sorted(escalas))
                    + " y medidas de rumbo y buzamiento (1:50 000)",
                    "Vías: MTC (GEOCATMIN) y OpenStreetMap"],
        "segundos": round(time.time() - t0, 1),
    }
    if not fallo:
        with _CANDADO:
            if len(_CACHE) > 24:
                _CACHE.clear()
            _CACHE[clave] = (time.time(), res)
    return res
