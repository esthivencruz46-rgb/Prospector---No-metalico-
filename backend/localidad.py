"""LOCALIDAD DE LAS CITAS (10/12/2026, pedido del usuario: «con respecto a cita de boletines tienes que tener en cuenta
las localidades que abarca, no puedes colocar generalizado»).

Un boletín de CARTA (Serie A de 1 a 4 hojas 1:100 000) describe la unidad en su propia área: su cita vale para las
cuadrículas que cubre. Un boletín REGIONAL (Serie B: rocas industriales de un departamento, franjas, el compendio
nacional) o una Serie A muy grande habla de muchos lugares a la vez: su cita solo vale para una cuadrícula si cerca de
la mención (±1 200 caracteres) nombra una LOCALIDAD que está a ≤ 15 km de la cuadrícula (poblado del INEI, cerro,
quebrada, laguna, cantera… de datos/toponimos.sqlite) y ese nombre no se repite en otro sitio a más de 30 km (si se
repite, no se sabe de cuál habla → no cuenta), o escribe COORDENADAS UTM que caen a ≤ 15 km. Además del nomenclátor
valen los nombres de los sitios de muestreo (datos/quimica_materias.json). Sin el nomenclátor (Render) los boletines
regionales no aportan cita.
"""
from __future__ import annotations

import functools
import math
import re
import sqlite3
from pathlib import Path

import biblioteca as b

AQUI = Path(__file__).resolve().parent
TOPO = AQUI / "datos" / "toponimos.sqlite"
AREA_LOCAL_KM2 = 13000          # Serie A hasta ~4 hojas 1:100 000: su descripción es de su área
RADIO_KM = 15                   # la localidad nombrada debe estar a ≤ 15 km del centro de la cuadrícula
AMBIGUO_KM = 30                 # el mismo nombre a > 30 km en otro sitio → ambiguo
VENTANA = 1200

_PREF_TOPO = re.compile(r"^(?:cerros?|c[°º]|co\.|nevado|laguna|lomas?|quebrada|qda\.|rio|pampas?|isla|punta|cantera|"
                        r"mina|hacienda|caserio|anexo|sector|centro poblado)\s+(?:(?:de\s+(?:la\s+|los\s+|las\s+)?)|del\s+)?")
_PREF_UNIDAD = re.compile(r"(?:formaci[oó]n(?:es)?|fms?\.|grupo|gpo\.|miembro|complejo|serie|unidad|superunidad|"
                          r"plut[oó]n|batolito|stock)\s+(?:de\s+)?$")
# palabras que también son nombres de lugar pero se usan en cualquier texto geológico
COMUNES = {"grande", "chico", "blanco", "blanca", "negro", "negra", "colorado", "colorada", "verde", "alto", "bajo",
           "nuevo", "nueva", "union", "progreso", "libertad", "esperanza", "victoria", "porvenir", "pampa", "punta",
           "cerro", "puente", "central", "norte", "sur", "oeste", "este", "playa", "puerto", "salinas", "calera",
           "cantera", "caliza", "calizas", "yeso", "arena", "arenal", "pucara", "cuarzo", "granito", "dolomita",
           "marmol", "inca", "santa", "santo", "sector", "anexo", "estrella", "molino", "molinos", "huerta",
           # rocas y minerales que el nomenclátor trae como nombre de algún sitio (24/12/2026: «arenisca» salía como
           # lugar de una cita y unía citas de sitios distintos)
           "arenisca", "areniscas", "pizarra", "pizarras", "pirita", "piritas", "carbon", "carbones", "marga", "margas",
           "caolin", "talco", "greda", "gredas", "calera", "caleras", "yesera", "yeseras", "arcilla", "arcillas",
           "cuarcita", "cuarcitas", "lutita", "lutitas", "grupo", "formacion", "miembro"}
_idx: dict | None = None


def _plano(s: str) -> str:
    return b.sin_tildes(s or "").lower().strip()


def _cargar() -> dict:
    """{nombre: [(lat, lon)…]} + rejilla de 0,1° → nombres. Una sola vez por proceso."""
    global _idx
    if _idx is not None:
        return _idx
    nombres: dict[str, list] = {}
    rejilla: dict[tuple, set] = {}
    if TOPO.exists():
        with sqlite3.connect(TOPO) as c:
            for nombre, lat, lon in c.execute("SELECT nombre, lat, lon FROM lugares WHERE lat IS NOT NULL"):
                n = _PREF_TOPO.sub("", _plano(nombre)).strip()
                n = re.sub(r"[^a-zñ ]", "", n).strip()
                if len(n) < 5 or n in COMUNES or n.startswith(("san ", "santa ", "santo ")) and len(n) < 12:
                    continue
                nombres.setdefault(n, []).append((lat, lon))
                rejilla.setdefault((math.floor(lat * 10), math.floor(lon * 10)), set()).add(n)
    q = AQUI / "datos" / "quimica_materias.json"           # sitios de muestreo de INGEMMET (con coordenadas)
    if q.exists():
        import json
        for ms in json.loads(q.read_text(encoding="utf-8")).values():
            for m in ms:
                if m.get("lat") is None:
                    continue
                n = _PREF_TOPO.sub("", _plano(re.sub(r"^\s*c\s*[°º]\s*", "cerro ", str(m.get("sitio", "")).lower())))
                n = re.sub(r"\s+(i{1,3}|iv|v|vi{0,3}|[a-d]|\d+)$", "", re.sub(r"[^a-zñ ]", " ", n)).strip()
                n = re.sub(r"\s+", " ", n)
                if len(n) >= 5 and n not in COMUNES:
                    nombres.setdefault(n, []).append((m["lat"], m["lon"]))
                    rejilla.setdefault((math.floor(m["lat"] * 10), math.floor(m["lon"] * 10)), set()).add(n)
    # nombre repartido en un recuadro de más de ~AMBIGUO_KM·1,5 de diagonal = ambiguo en cualquier cuadrícula
    for n in [n for n, pts in nombres.items() if len(pts) > 1]:
        las, los = [p[0] for p in nombres[n]], [p[1] for p in nombres[n]]
        if _km(min(las), min(los), max(las), max(los)) > AMBIGUO_KM * 1.5:
            del nombres[n]
    rejilla = {k: {n for n in v if n in nombres} for k, v in rejilla.items()}
    _idx = {"nombres": nombres, "rejilla": rejilla}
    return _idx


def disponible() -> bool:
    return bool(_cargar()["nombres"])


def _km(a, b_, c, d) -> float:
    r = math.radians
    return 6371 * 2 * math.asin(math.sqrt(math.sin(r(c - a) / 2) ** 2 + math.cos(r(a)) * math.cos(r(c)) * math.sin(r(d - b_) / 2) ** 2))


@functools.lru_cache(maxsize=256)
def nombres_cerca(lat: float, lon: float) -> list[str]:
    """Localidades a ≤ RADIO_KM del punto cuyo nombre no se repite a más de AMBIGUO_KM."""
    idx = _cargar()
    out = set()
    pasos = math.ceil(RADIO_KM / 11) + 1
    for i in range(-pasos, pasos + 1):
        for j in range(-pasos, pasos + 1):
            for n in idx["rejilla"].get((math.floor(lat * 10) + i, math.floor(lon * 10) + j), ()):
                if n in out:
                    continue
                pts = idx["nombres"][n]
                if any(_km(lat, lon, p[0], p[1]) <= RADIO_KM for p in pts) and \
                        all(_km(lat, lon, p[0], p[1]) <= AMBIGUO_KM for p in pts):
                    out.add(n)
    return sorted(out, key=len, reverse=True)


def es_amplio(codigo: str, polys: list) -> bool:
    """Boletín regional (Serie B, compendio) o Serie A de más de ~4 hojas: su cita necesita una localidad.
    28/12/2026: un INFORME TÉCNICO de peligros («A7173») estudia un sector (un pueblo, una ladera): es local; las cartas
    1:50 000 de la Serie L de INGEMMET («7-SL») y las series H, I, N, según su área; la Serie C (peligros por región),
    la D (geología regional) y la E (minería por región), regionales como la B."""
    if re.fullmatch(r"A\d{4}", codigo or ""):
        return False
    if not (codigo or "").endswith(("-A", "-L", "-SL", "-H", "-I", "-N")):   # Serie A y estudios locales: según su área
        return True
    try:
        area = sum(p.area * (111.32 ** 2) * math.cos(math.radians(p.centroid.y)) for p in polys)
    except Exception:  # noqa: BLE001
        return True
    return area > AREA_LOCAL_KM2


# coordenadas UTM escritas en el texto, en cualquier orden («8722991 N y 443532 E», «E 449 759 / N 9 232 795»)
_RE_E = re.compile(r"(?<![\d.,])([1-8]\d{2}[\s.]?\d{3})(?![\d])")
_RE_N = re.compile(r"(?<![\d.,])([7-9][\s.]?\d{3}[\s.]?\d{3})(?![\d])")


def _zona_utm(lon: float) -> int:
    return int((lon + 180) // 6) + 1


@functools.lru_cache(maxsize=8)
def _transformador(zona: int):
    from pyproj import Transformer
    return Transformer.from_crs(f"EPSG:327{zona:02d}", "EPSG:4326", always_xy=True)


@functools.lru_cache(maxsize=4096)
def _pares_utm(tp: str) -> tuple:
    """Pares (posición, lat, lon, rótulo) de coordenadas UTM escritas en la página (una vez por página). Se prueban la
    zona de la página y las vecinas; se guardan todas las lecturas posibles."""
    ns_m = list(_RE_N.finditer(tp))
    # un Este no puede estar DENTRO de un Norte ya leído: «8 428 445 N» no es además el Este «428 445» (31/12/2026: ese
    # par falso, en las 3 zonas, era el 7 % de las localidades UTM de la evidencia y el 30 % de la lectura por palabras)
    dentro_n = [m.span(1) for m in ns_m]
    es = [(m.start(), int(re.sub(r"\D", "", m.group(1)))) for m in _RE_E.finditer(tp)
          if not any(a <= m.start(1) < z for a, z in dentro_n)]
    if not es:
        return ()
    ns = [(m.start(), int(re.sub(r"\D", "", m.group(1)))) for m in ns_m]
    out = []
    for pe, e in es:
        for pn, n in ns:
            if abs(pe - pn) > 60 or not 8_000_000 <= n <= 10_000_000 or not 100_000 <= e <= 900_000:
                continue
            for zz in (17, 18, 19):
                lo, la = _transformador(zz).transform(e, n)
                out.append((min(pe, pn), la, lo, f"UTM {e} E {n} N"))
    return tuple(out)


def _utm_cerca(tp: str, a: int, z: int, lat: float, lon: float) -> str | None:
    for pos, la, lo, rot in _pares_utm(tp):
        if a <= pos < z and abs(la - lat) < 0.2 and abs(lo - lon) < 0.2 and _km(lat, lon, la, lo) <= RADIO_KM:
            return rot
    return None


@functools.lru_cache(maxsize=4096)
def _palabras(tp: str) -> frozenset:
    return frozenset(re.findall(r"[a-zñ]+", tp))


def filtro(lat: float, lon: float, excluir: set[str] | None = None):
    """Función (texto_plano, posición) → localidad cercana citada alrededor de la mención (nombre o UTM), o None."""
    return _filtro(lat, lon, frozenset(_plano(x) for x in excluir or ()))


_RE_ACCESO = re.compile(r"(desde|hacia|acceso|accede|carretera|trocha|ruta|camino|llega\w*|via|km|kilometros|partiendo|"
                        r"pasando por|direccion a)[^.]{0,40}$")


@functools.lru_cache(maxsize=None)
def _frecuente(nombre: str) -> bool:
    """¿El nombre es una frase común y no un lugar? («la cima», «la mina», «agua blanca»: todas sus palabras van en
    minúscula en los boletines)."""
    if not b.DB.exists():
        return False
    # «la cima», «la mina», «tres puertas»: todas sus palabras son comunes en los boletines → no identifica un lugar
    palabras = [w for w in nombre.split() if w not in ("la", "el", "los", "las", "de", "del", "y")]
    return bool(palabras) and all(_palabra_comun(w) for w in palabras)


@functools.lru_cache(maxsize=None)
def _palabra_comun(w: str) -> bool:
    """Palabra común = en los boletines va casi siempre en minúscula (un nombre propio va con mayúscula: «Chacapalpa»,
    no «cima»). Se miran hasta 40 páginas."""
    try:
        with sqlite3.connect(b.DB) as c:
            textos = [r[0] for r in c.execute("SELECT texto FROM paginas WHERE paginas MATCH ? LIMIT 40", (f'"{w}"',))]
    except sqlite3.Error:
        return False
    rx = re.compile(r"(?<![a-zñ])(" + re.escape(w) + r")(?![a-zñ])")
    total = mayus = 0
    for t in textos:                 # sin_tildes conserva el largo: la posición vale en el texto original
        for m in rx.finditer(b.sin_tildes(t)):
            total += 1
            mayus += t[m.start()].isupper()
    return total >= 3 and mayus / total < 0.5


@functools.lru_cache(maxsize=1024)
def _filtro(lat: float, lon: float, excluir: frozenset):
    nombres = [n for n in nombres_cerca(lat, lon) if n not in excluir and not any(n in e or e in n for e in excluir if e)]
    por_palabra: dict[str, list] = {}            # nombre indexado por su palabra más larga
    for n in nombres:
        por_palabra.setdefault(max(re.findall(r"[a-zñ]+", n) or [n], key=len), []).append(n)

    def buscar(tp: str, pos: int) -> str | None:
        a, z = max(0, pos - VENTANA), min(len(tp), pos + VENTANA)
        cand = [n for w in (_palabras(tp) & por_palabra.keys()) for n in por_palabra[w]]
        rx = re.compile(r"(?<![a-zñ])(" + "|".join(re.escape(n) for n in sorted(cand, key=len, reverse=True)) + r")(?![a-zñ])") if cand else None
        for m in (rx.finditer(tp, a, z) if rx else ()):
            if _PREF_UNIDAD.search(tp[max(0, m.start() - 30):m.start()]):
                continue                     # «Formación Chambará» no es el pueblo de Chambará
            if _RE_ACCESO.search(tp[max(0, m.start() - 60):m.start()]):
                continue                     # «se accede desde Huancayo…»: punto de partida, no el afloramiento
            if _frecuente(m.group(1)):
                continue                     # frase común («la cima»), no un lugar
            return m.group(1)
        return _utm_cerca(tp, a, z, lat, lon)
    return buscar


def filtros(lat: float, lon: float, boletines: list[str], coberturas: dict, excluir: set[str] | None = None) -> dict:
    """{código de boletín amplio: función de localidad} para la cuadrícula de centro (lat, lon)."""
    amplios = [k for k in boletines if es_amplio(k, coberturas.get(k, []))]
    if not amplios:
        return {}
    f = filtro(lat, lon, excluir)
    return {k: f for k in amplios}


# ── LUGAR DE UNA CITA (24/12/2026, regla del usuario «el más moderno manda» SOLO en el mismo lugar: dos citas son del
# mismo lugar si nombran la misma localidad o puntos a ≤ 2 km; si no, vale la mejor cita y las demás van aparte) ──
_RE_ADMIN = re.compile(r"(departamento|provincia|distrito|region|regional|cuadrangulo|hoja|ciudad)\s+"
                       r"(?:(?:de\s+(?:la\s+|los\s+|las\s+)?)|del\s+)?$")
KM_MISMO_LUGAR = 2.0
_pp: dict | None = None


def _por_palabra() -> dict:
    """Nombres del nomenclátor (no ambiguos) indexados por su palabra más larga, para todo el Perú."""
    global _pp
    if _pp is None:
        d: dict[str, list] = {}
        for n in _cargar()["nombres"]:
            d.setdefault(max(re.findall(r"[a-zñ]+", n) or [n], key=len), []).append(n)
        _pp = d
    return _pp


def sitios(tp: str, excluir=()) -> dict:
    """Lugares que nombra un párrafo (texto plano, sin tildes y en minúscula), SIN depender de la cuadrícula:
    {"nombres": [...], "puntos": [(lat, lon)…]} con los nombres del nomenclátor (no ambiguos; fuera «Formación X»,
    puntos de partida del acceso, divisiones administrativas y frases comunes) y las coordenadas UTM escritas
    (con las zonas 17, 18 y 19: solo la correcta puede coincidir con otro punto)."""
    idx = _cargar()
    ex = {_plano(x) for x in excluir if x}
    pp = _por_palabra()
    cand = {n for w in (_palabras(tp) & pp.keys()) for n in pp[w]
            if n not in ex and not any(n in e or e in n for e in ex if e)}
    nombres: list[str] = []
    puntos: list[tuple] = []
    if cand:
        rx = re.compile(r"(?<![a-zñ])(" + "|".join(re.escape(n) for n in sorted(cand, key=len, reverse=True)) + r")(?![a-zñ])")
        for m in rx.finditer(tp):
            n = m.group(1)
            if n in nombres:
                continue
            if _PREF_UNIDAD.search(tp[max(0, m.start() - 30):m.start()]) or _RE_ACCESO.search(tp[max(0, m.start() - 60):m.start()]) \
                    or _RE_ADMIN.search(tp[max(0, m.start() - 35):m.start()]) or _frecuente(n):
                continue
            nombres.append(n)
            puntos.extend(idx["nombres"][n])
    puntos.extend((la, lo) for _pos, la, lo, _rot in _pares_utm(tp))
    return {"nombres": nombres, "puntos": puntos}


def con_lugar(s: dict, lugar: str | None) -> dict:
    """Agrega a los sitios de una cita la localidad con que pasó el filtro de los boletines regionales (nombre o UTM)."""
    if not lugar:
        return s
    n = _plano(lugar)
    if n.startswith("utm "):
        return {"nombres": s["nombres"], "puntos": s["puntos"] + [(la, lo) for _p, la, lo, _r in _pares_utm(n)]}
    if n in s["nombres"]:
        return s
    return {"nombres": s["nombres"] + [n], "puntos": s["puntos"] + list(_cargar()["nombres"].get(n, ()))}


def mismo_lugar(a: dict, b_: dict, km_max: float = KM_MISMO_LUGAR) -> bool:
    """¿Dos citas hablan del mismo lugar? Misma localidad nombrada, o algún par de puntos a ≤ km_max."""
    if set(a.get("nombres") or ()) & set(b_.get("nombres") or ()):
        return True
    return any(abs(p[0] - q[0]) < 0.05 and abs(p[1] - q[1]) < 0.05 and _km(p[0], p[1], q[0], q[1]) <= km_max
               for p in a.get("puntos") or () for q in b_.get("puntos") or ())
