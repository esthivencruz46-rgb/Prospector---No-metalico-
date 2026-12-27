"""EMIT de la NASA (26/12/2026, pedido del usuario: «minerales con EMIT, para dolomita y caliza»; 27/12/2026: mapa de
minerales por píxel con la cuenta de Earthdata del usuario, «hacerlo todo online, sin descargar»).

EMIT (Earth Surface Mineral Dust Source Investigation, espectrómetro de 285 bandas en la Estación Espacial) publica el
producto L2B «Estimated Mineral Identification» a 60 m: por píxel, el mineral identificado (Tetracorder, biblioteca de
312 espectros) en dos grupos independientes —grupo 1 ≈ 1 µm, absorciones del hierro (hematita, goethita, jarosita,
Fe²⁺ de piroxenos, olivino, anfíboles, clorita…); grupo 2 ≈ 2 µm, vibraciones (calcita, dolomita, yeso, arcillas,
micas, clorita, talco…)— y la profundidad de su banda. Los DIEZ minerales que la misión valida son calcita, dolomita,
clorita, vermiculita, goethita, hematita, yeso, caolinita, illita+moscovita y montmorillonita; el resto de la
biblioteca (piroxenos, olivino, anfíboles, biotita, epidota, talco, serpentina…) se entrega «por transparencia», con
menos confianza.

1. `cobertura()`: CATÁLOGO público (CMR, sin cuenta): tomas sobre el recuadro, fecha, nubosidad de la escena, % del
   recuadro que cubre cada toma (polígono de CMR), vista previa y enlace a Earthdata Search.
2. `minerales()`: MAPA POR PÍXEL. Necesita `EARTHDATA_TOKEN` (token de la cuenta gratuita de Earthdata del usuario, en
   backend/.env y en el panel de Render; NUNCA en el repositorio; vence cada 60 días). El NetCDF (~45 MB) NO se baja
   entero: se lee por PARTES (pedidos HTTP con «Range» a la nube de la NASA) solo lo necesario —la tabla de
   ortorrectificación (GLT) y los dos mapas comprimidos de minerales, ~6–8 MB— y se arma la imagen del recuadro en la
   grilla lat/lon de la NASA (~0,00054° ≈ 60 m). Las latitudes/longitudes/elevación del archivo (~38 MB sin comprimir)
   no se leen. El número de cada píxel es el `index` de `mineral_metadata` (verificado: 213 de 213 ids coinciden con
   su grupo). La toma se lee ENTERA una sola vez (los mapas vienen en un solo bloque comprimido: cuesta lo mismo que
   la cuadrícula) y se guarda (memoria: 2; backend/cache_emit/tomas/, gitignore: 30): cuadrículas y concesiones
   vecinas de la misma toma salen al instante.
3. Con `poligono` (concesión de cualquier estado, petitorio, concesión por UTM) las cifras son SOLO de adentro (cada
   píxel pesa por la parte que cae dentro) y la imagen queda transparente fuera; con `zonas`, % de cada mineral
   dentro de cada UNIDAD geológica.
4. VELOCIDAD (27/12/2026, el usuario esperó > 2 min en la laptop): medido en 25m4-SE, la laptop bajaba la nube de la
   NASA a ~20–70 KB/s (5 MB en 274 s) y Render a ~1 MB/s (10 MB en 10 s). Por eso: (a) en la laptop `cobertura()` y
   `minerales()` se piden PRIMERO al servidor en internet (`EMIT_SERVIDOR`, por defecto Render; "" lo apaga) y solo
   baja el resultado; si no responde se lee aquí (y no se le vuelve a preguntar en 5 min); (b) los bloques de los
   mapas se piden EN PARALELO (`_Remoto.precargar`, posiciones de los bloques comprimidos con `get_chunk_info`);
   (c) al consultar la cobertura, la toma más despejada se empieza a leer EN SEGUNDO PLANO (`_precargar`): al tocar
   «Ver minerales» ya está o le falta poco.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import requests

CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
COLECCION = "C4079846859-LPCLOUD"          # EMITL2BMIN versión 002 (la 001 repite las mismas tomas)
_cache: dict = {}
_cerrojo = threading.Lock()
_cerrojo_lectura = threading.Lock()        # h5py con archivos de Python: una lectura a la vez
DURA = 24 * 3600
CACHE_DIR = Path(__file__).resolve().parent / "cache_emit"
MIN_CUBRE = 80                             # % del recuadro que debe cubrir la toma elegida sola
VERSION_CAPAS = 3                          # subir si cambian colores o clases (invalida la caché de disco)
SERVIDOR_NUBE = "https://prospector-rmi-api.onrender.com"
HILOS_NASA = 6                             # bloques de 1 MB pedidos a la vez
_srv = {"caido_hasta": 0.0}
_precarga = {"activa": False}


class _SinServidor(Exception):
    """El servidor en internet no respondió: se lee la NASA desde aquí."""


def _servidor_emit() -> str:
    """En la laptop, EMIT se pide al servidor en internet (Render): su enlace con la nube de la NASA es ~20 veces más
    rápido y aquí solo baja el resultado (0,1–0,5 MB). En Render (o en las pruebas) se lee directo."""
    if os.environ.get("RENDER") or "PYTEST_CURRENT_TEST" in os.environ:
        return ""
    if time.time() < _srv["caido_hasta"]:
        return ""
    return os.environ.get("EMIT_SERVIDOR", SERVIDOR_NUBE).strip().rstrip("/")


def _del_servidor(metodo: str, ruta: str, **kw) -> dict:
    srv = _servidor_emit()
    if not srv:
        raise _SinServidor("sin servidor")
    try:
        r = requests.request(metodo, srv + ruta, timeout=(10, 150), **kw)
    except requests.RequestException as e:
        _srv["caido_hasta"] = time.time() + 300
        raise _SinServidor(str(e)) from e
    if r.status_code == 422:              # datos inválidos o la toma no cubre el área: lo mismo pasaría aquí
        try:
            det = r.json().get("detail")
        except ValueError:
            det = None
        raise ValueError(det if isinstance(det, str) else "datos inválidos para EMIT")
    if r.status_code != 200:              # 424 (token del servidor vencido, NASA lenta), 5xx, durmiendo: se lee aquí
        if r.status_code >= 500:
            _srv["caido_hasta"] = time.time() + 300
        raise _SinServidor(f"HTTP {r.status_code}")
    d = r.json()
    d["via"] = "servidor en internet"
    return d


class SinCuenta(Exception):
    """Falta el token de Earthdata o venció."""


# ------------------------------------------------------------------ catálogo (sin cuenta)
def _enlaces(x: dict) -> dict:
    out = {}
    for l in x.get("links") or []:
        h = l.get("href") or ""
        if h.startswith("https://") and h.endswith(".png") and "lp-prod-public" in h:
            out["vista_previa"] = h
        elif h.startswith("https://") and h.endswith(".nc") and "MINUNCERT" not in h:
            out["nc"] = h
    return out


def _cubre(x: dict, sur: float, oeste: float, norte: float, este: float) -> float | None:
    """% del recuadro dentro del polígono de la toma (CMR da «lat lon lat lon …»)."""
    try:
        from shapely.geometry import Polygon, box
        caja = box(oeste, sur, este, norte)
        total = 0.0
        for pol in x.get("polygons") or []:
            v = [float(t) for t in pol[0].split()]
            anillo = [(v[i + 1], v[i]) for i in range(0, len(v) - 1, 2)]
            total += Polygon(anillo).buffer(0).intersection(caja).area
        return round(min(100.0, 100 * total / caja.area), 1)
    except Exception:  # noqa: BLE001
        return None


def token_info() -> dict:
    """¿Hay cuenta de Earthdata configurada? Fecha de vencimiento del token (sin mostrar el token)."""
    tok = (os.environ.get("EARTHDATA_TOKEN") or "").strip()
    if not tok:
        return {"con_cuenta": False}
    try:
        carga = json.loads(base64.urlsafe_b64decode(tok.split(".")[1] + "=="))
        vence = datetime.fromtimestamp(int(carga["exp"]), timezone.utc)
    except Exception:  # noqa: BLE001
        return {"con_cuenta": True, "token_vence": None}
    ahora = datetime.now(timezone.utc)
    # días que le quedan (la app avisa desde 7 días antes; negativo = ya venció)
    return {"con_cuenta": vence > ahora, "token_vence": vence.strftime("%Y-%m-%d"),
            "token_vencido": vence <= ahora, "dias": (vence.date() - ahora.date()).days}


def _token() -> str:
    inf = token_info()
    if not os.environ.get("EARTHDATA_TOKEN"):
        raise SinCuenta("Falta la cuenta de Earthdata en el servidor (variable EARTHDATA_TOKEN).")
    if inf.get("token_vencido"):
        raise SinCuenta(f"El token de Earthdata venció el {inf['token_vence']}: genera uno nuevo en "
                        "urs.earthdata.nasa.gov (Generate Token) y reemplázalo en el servidor.")
    return os.environ["EARTHDATA_TOKEN"].strip()


def cobertura(sur: float, oeste: float, norte: float, este: float) -> dict:
    """Tomas EMIT L2B de minerales sobre el recuadro, de la más despejada a la más nublada (y la más reciente).
    En la laptop se pregunta al servidor en internet (así ÉL empieza a leer la mejor toma); si no, aquí."""
    try:
        return _del_servidor("GET", "/emit/cobertura", params={"sur": sur, "oeste": oeste, "norte": norte, "este": este})
    except _SinServidor:
        pass
    clave = tuple(round(v, 4) for v in (sur, oeste, norte, este))
    with _cerrojo:
        c = _cache.get(clave)
    if c and time.time() - c[0] < DURA:
        _precargar(c[1].get("mejor"))     # FUERA del cerrojo: _precargar lo toma (threading.Lock no es reentrante)
        return {**c[1], **token_info()}
    tomas, pagina = [], 1
    while pagina <= 5:
        r = requests.get(CMR, params={"collection_concept_id": COLECCION, "bounding_box": f"{oeste},{sur},{este},{norte}",
                                      "page_size": 200, "page_num": pagina, "sort_key": "-start_date"}, timeout=30)
        r.raise_for_status()
        ent = r.json().get("feed", {}).get("entry") or []
        for x in ent:
            try:
                nubes = float(x.get("cloud_cover")) if x.get("cloud_cover") not in (None, "") else None
            except ValueError:
                nubes = None
            tomas.append({"fecha_utc": (x.get("time_start") or "")[:19], "nubes": nubes, "titulo": x.get("title"),
                          "mb": round(float(x.get("granule_size") or 0)), "cubre_pct": _cubre(x, sur, oeste, norte, este),
                          **_enlaces(x)})
        if len(ent) < 200:
            break
        pagina += 1
    vistas: set = set()
    unicas = []
    for t in tomas:                       # una por fecha y hora
        if t["fecha_utc"] in vistas:
            continue
        vistas.add(t["fecha_utc"])
        unicas.append(t)
    # la más despejada entre las que cubren casi todo el recuadro; si ninguna, entre todas
    def orden(t):
        return (t["nubes"], t["fecha_utc"])
    con_nubes = [t for t in unicas if t["nubes"] is not None]
    enteras = sorted((t for t in con_nubes if (t["cubre_pct"] or 0) >= MIN_CUBRE), key=orden)
    despejadas = enteras + sorted((t for t in con_nubes if (t["cubre_pct"] or 0) < MIN_CUBRE), key=orden)
    res = {
        "n_tomas": len(unicas),
        "n_despejadas": sum(1 for t in unicas if t["nubes"] is not None and t["nubes"] <= 20),
        "mejor": despejadas[0] if despejadas else None,
        "ultima": unicas[0] if unicas else None,
        "tomas": (despejadas[:8] if despejadas else unicas[:8]),
        "earthdata_search": f"https://search.earthdata.nasa.gov/search/granules?p={COLECCION}&sb={oeste}%2C{sur}%2C{este}%2C{norte}",
        "nota": "Nubosidad de la escena completa (~75 km), no de la cuadrícula. EMIT apunta sobre todo a zonas áridas.",
    }
    with _cerrojo:
        _cache[clave] = (time.time(), res)
    _precargar(res["mejor"])
    return {**res, **token_info()}


def _precargar(toma: dict | None) -> None:
    """Empieza a leer EN SEGUNDO PLANO la toma más despejada (una a la vez; no en las pruebas ni sin token)."""
    if not toma or not toma.get("nc") or "PYTEST_CURRENT_TEST" in os.environ:
        return
    try:
        _token()
    except SinCuenta:
        return
    tit = toma["titulo"]
    with _cerrojo:
        if tit in _ram or _precarga["activa"] or _archivo_toma(tit).exists():
            return
        _precarga["activa"] = True

    def leer():
        try:
            _toma(toma)
        except Exception:  # noqa: BLE001  (si falla, «Ver minerales» lo vuelve a intentar y muestra el error)
            pass
        finally:
            with _cerrojo:
                _precarga["activa"] = False
    threading.Thread(target=leer, daemon=True, name="emit-precarga").start()


# ------------------------------------------------------------------ clases para mostrar
# (clave, nombre, color RGB, grupo). Los colores de dolomita/calcita = los de las fotos por materia prima.
CLASES = [
    ("hematita", "Hematita (óxido de hierro rojo)", (185, 28, 28), 1),
    ("goetita", "Goethita / limonita (Fe³⁺)", (217, 119, 6), 1),
    ("jarosita", "Jarosita y sulfatos de hierro", (234, 179, 8), 1),
    ("fe2_mafico", "Piroxeno, olivino, anfíbol (Fe²⁺)", (22, 101, 52), 1),
    ("fe2_clorita", "Clorita / epidota (Fe²⁺)", (74, 222, 128), 1),
    ("feldespato", "Feldespato (banda de Fe²⁺)", (244, 114, 182), 1),
    ("fe_carbonato", "Siderita / rodocrosita", (161, 98, 7), 1),
    ("magnetita", "Magnetita / cromita (óxidos negros)", (55, 65, 81), 1),
    ("manganeso", "Óxidos de manganeso / barniz del desierto", (126, 34, 206), 1),
    ("cobre", "Minerales de cobre", (6, 182, 212), 1),
    ("sulfuros", "Pirita y otros sulfuros", (163, 163, 163), 1),
    ("dolomita", "Dolomita", (219, 39, 119), 2),
    ("calcita", "Calcita / aragonito", (22, 163, 74), 2),
    ("cal_dol", "Calcita + dolomita", (167, 139, 250), 2),
    ("otros_carb", "Otros carbonatos (magnesita, siderita…)", (251, 191, 36), 2),
    ("yeso", "Yeso y sulfatos", (254, 240, 138), 2),
    ("alunita", "Alunita / pirofilita (alteración argílica avanzada)", (244, 63, 94), 2),
    ("caolinita", "Caolinita (y halloysita, dickita)", (96, 165, 250), 2),
    ("illita", "Illita / moscovita (sericita)", (37, 99, 235), 2),
    ("esmectita", "Montmorillonita / esmectita", (13, 148, 136), 2),
    ("clorita", "Clorita / epidota / prehnita", (74, 222, 128), 2),
    ("ferromag", "Anfíbol, biotita, talco, serpentina", (22, 101, 52), 2),
    ("vermiculita", "Vermiculita", (132, 204, 22), 2),
    ("silice_h", "Sílice hidratada (calcedonia, ópalo)", (103, 232, 249), 2),
    ("vegetacion", "Vegetación seca (no es mineral; no se pinta)", (168, 162, 158), 2),
    ("otros", "Otros / materiales artificiales", (148, 163, 184), 0),
]
_IDX = {c[0]: i + 1 for i, c in enumerate(CLASES)}       # 0 = sin detección


def _tiene(n: str, *partes: str) -> bool:
    return any(p in n for p in partes)


def clase_de(nombre: str, grupo: int) -> str:
    """Clase para mostrar de un espectro de la biblioteca de EMIT (por su nombre; el orden de las reglas importa)."""
    n = nombre.lower()
    if grupo == 1:
        if n.startswith(("organic", "ree_")) or _tiene(n, "plastic", "sludge", "lazurite", "pectolite"):
            return "otros"
        if _tiene(n, "copper", "chrysocolla", "cuprite", "chalcopyrite", "malachite", "azurite"):
            return "cobre"
        if _tiene(n, "sulfide", "pyrite", "cinnabar") or n == "sulfur":
            return "sulfuros"
        if _tiene(n, "jarosite", "schwertmannite", "copiapite", "coquimbite", "butlerite", "amd"):
            return "jarosita"
        m = re.search(r"hematite\.(\d)\+goeth\w*\.(\d)", n)
        if m:
            return "hematita" if int(m.group(1)) >= int(m.group(2)) else "goetita"
        if "hematite" in n:
            return "hematita"
        if _tiene(n, "goeth", "lepidocro", "ferrihydrite", "fe3+bearing", "nontronite"):
            return "goetita"
        if _tiene(n, "maghemite", "magnetite", "chromite"):
            return "magnetita"
        if _tiene(n, "mn_", "mn-", "mn2+", "varnish"):
            return "manganeso"
        if "feldspar" in n:
            return "feldespato"
        if _tiene(n, "siderite", "rhodochrosite"):
            return "fe_carbonato"
        if _tiene(n, "chlor", "epidote"):
            return "fe2_clorita"
        if _tiene(n, "pyroxene", "olivine", "actinolite", "cummingtonite", "amphibole", "riebeckite", "jadeite",
                  "basalt", "almandine", "staurolite", "axinite", "fe2+"):
            return "fe2_mafico"
        return "otros"
    if n.startswith(("organic", "methane", "cyanide")) or "plastic" in n:
        return "vegetacion" if _tiene(n, "vegetation", "drygrass") else "otros"
    if _tiene(n, "chalcedony", "sioh"):
        return "silice_h"
    if "talc" in n:
        return "ferromag"
    if "calcite" in n and "dolom" in n:
        return "cal_dol"
    if "dolo" in n:
        return "dolomita"
    if _tiene(n, "calcite", "aragonite"):
        return "calcita"
    if _tiene(n, "magnesite", "siderite", "rhodochrosite", "witherite", "strontianite", "azurite", "malachite"):
        return "otros_carb"
    if _tiene(n, "alun", "pyroph", "diaspore", "zunyite", "topaz"):
        return "alunita"
    if _tiene(n, "gyp", "sulfate", "jarosite", "kieserite", "szomolnokite", "polyhalite", "bloedite", "syngenite",
              "starkeyite", "mascagnite", "mirabilite"):
        return "yeso"
    if _tiene(n, "kaol", "halloysite", "nacrite", "dick"):
        return "caolinita"
    if "vermiculite" in n:
        return "vermiculita"
    if _tiene(n, "biotite", "phlogopite", "actinolite", "amphibole", "hornblende", "tremolite", "richterite",
              "serpentine", "chrysotile", "saponite", "clintonite"):
        return "ferromag"
    if _tiene(n, "chlorite", "clinochlore", "thuringite", "cookeite", "epidote", "zoisite", "prehnite"):
        return "clorita"
    if _tiene(n, "illite", "musc", "paragonite", "micagrp", "margarite", "lepidolite", "roscoelite"):
        return "illita"
    if _tiene(n, "smectite", "mont", "beidellite", "nontronite", "hectorite", "sepiolite", "palygorskite"):
        return "esmectita"
    return "otros"


# ------------------------------------------------------------------ lectura por partes (HTTP Range)
class _Remoto(io.RawIOBase):
    """Archivo de la nube de la NASA leído por bloques de 1 MB con pedidos «Range» (h5py lo abre como archivo)."""
    BLOQUE = 1 << 20

    def __init__(self, url: str, token: str):
        super().__init__()
        self.ses = requests.Session()
        self.ses.mount("https://", requests.adapters.HTTPAdapter(pool_connections=2, pool_maxsize=HILOS_NASA + 2))
        self._lock = threading.Lock()
        for intento in range(3):          # la NASA a veces responde 502/503 un momento
            try:
                r = self.ses.get(url, headers={"Authorization": f"Bearer {token}", "Range": "bytes=0-1023"}, timeout=60)
                if r.status_code < 500 or intento == 2:
                    break
            except requests.RequestException:
                if intento == 2:
                    raise
            time.sleep(2 + 3 * intento)
        if r.status_code in (401, 403):
            raise SinCuenta("La NASA rechazó el token de Earthdata (¿venció o se revocó?): genera uno nuevo.")
        r.raise_for_status()
        rango = r.headers.get("Content-Range") or ""
        if "/" not in rango:
            raise RuntimeError("la NASA no aceptó leer el archivo por partes")
        self.url, self.total = r.url, int(rango.split("/")[1])     # URL firmada (CloudFront) tras la redirección
        self.pos, self.bloques, self.leidos = 0, {}, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.total + off
        return self.pos

    def _bloque(self, i: int) -> bytes:
        if i not in self.bloques:
            a = i * self.BLOQUE
            b = min(self.total, a + self.BLOQUE) - 1
            for intento in range(3):
                try:
                    r = self.ses.get(self.url, headers={"Range": f"bytes={a}-{b}"}, timeout=60)
                    r.raise_for_status()
                    break
                except requests.RequestException:
                    if intento == 2:
                        raise
                    time.sleep(2)
            with self._lock:
                self.bloques[i] = r.content
                self.leidos += len(r.content)
        return self.bloques[i]

    def precargar(self, rangos: list[tuple[int, int]]) -> None:
        """Pide A LA VEZ (HILOS_NASA) los bloques de 1 MB que cubren esos tramos del archivo."""
        from concurrent.futures import ThreadPoolExecutor
        faltan = sorted({i for a, n in rangos if a is not None and n and n > 0
                         for i in range(a // self.BLOQUE, (a + n - 1) // self.BLOQUE + 1)} - set(self.bloques))
        if len(faltan) > 1:
            with ThreadPoolExecutor(min(HILOS_NASA, len(faltan))) as ex:
                list(ex.map(self._bloque, faltan))

    def readinto(self, buf):
        n = min(len(buf), self.total - self.pos)
        if n <= 0:
            return 0
        out = bytearray()
        while len(out) < n:
            i, o = divmod(self.pos + len(out), self.BLOQUE)
            out += self._bloque(i)[o:o + n - len(out)]
        buf[:n] = out
        self.pos += n
        return n


def _png(rgba: np.ndarray) -> str:
    from PIL import Image
    b = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(b, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


# ------------------------------------------------------------------ una toma completa, UNA sola vez (27/12/2026)
# Los mapas de minerales y la GLT vienen en UN bloque comprimido cada uno: leer la cuadrícula o la toma entera cuesta
# lo mismo (~8 MB). Por eso se lee la toma COMPLETA (~75 km de franja) y se guarda: las cuadrículas y concesiones
# vecinas que caen en la misma toma salen al instante (memoria: las 2 últimas; disco: las 30 últimas, .npz).
TOMAS_RAM = 2
MAX_TOMAS_DISCO = 30
_ram: OrderedDict = OrderedDict()
_resultados: OrderedDict = OrderedDict()   # pedidos ya calculados (recuadro + polígono + zonas)


def _archivo_toma(titulo: str) -> Path:
    return CACHE_DIR / "tomas" / (re.sub(r"[^A-Za-z0-9_.-]", "_", titulo) + ".npz")


def _rangos(ds) -> list[tuple[int, int]]:
    """(posición, bytes) de cada bloque guardado de un dataset HDF5 (para pedirlos todos a la vez)."""
    try:
        n = ds.id.get_num_chunks()
        return [(ci.byte_offset, ci.size) for ci in (ds.id.get_chunk_info(k) for k in range(n))]
    except Exception:  # noqa: BLE001  (dataset contiguo o h5py sin esa función)
        try:
            off = ds.id.get_offset()
            return [(off, ds.id.get_storage_size())] if off is not None else []
        except Exception:  # noqa: BLE001
            return []


DATASETS = ("location/glt_x", "location/glt_y", "group_1_mineral_id", "group_1_band_depth",
            "group_2_mineral_id", "group_2_band_depth")


def _leer_toma(url: str) -> dict:
    import h5py
    f = _Remoto(url, _token())
    try:
        with h5py.File(f, "r") as h:
            if hasattr(f, "precargar"):   # los ~6–10 MB de los mapas, en paralelo antes de descomprimir
                rangos = []
                for nombre in DATASETS:
                    if nombre in h:
                        rangos += _rangos(h[nombre])
                f.precargar(rangos)
            md = h["mineral_metadata"]
            dec = [x.decode() if isinstance(x, bytes) else str(x) for x in md["name"][:]]
            meta = {int(i): (n, int(g)) for i, n, g in zip(md["index"][:], dec, md["group"][:])}
            gt = [float(v) for v in h.attrs["geotransform"]]
            gx = h["location/glt_x"][:]
            gy = h["location/glt_y"][:]
            ids = {}
            for g in (1, 2):
                a = h[f"group_{g}_mineral_id"][:].astype(np.int32)
                bd = h[f"group_{g}_band_depth"][:]
                a[(bd < 0) | ~np.isfinite(bd) | (a < 0)] = 0
                ids[g] = a.astype(np.int16)
            fecha = h.attrs.get("time_coverage_start")
    finally:
        f.close()
    return {"meta": meta, "gt": gt, "ids": ids,
            "gx": np.clip(gx, -1, 32767).astype(np.int16), "gy": np.clip(gy, -1, 32767).astype(np.int16),
            "fecha": fecha.decode() if isinstance(fecha, bytes) else str(fecha or ""), "mb": round(f.leidos / 1e6, 1)}


def _guardar_toma(titulo: str, t: dict) -> None:
    p = _archivo_toma(titulo)
    p.parent.mkdir(parents=True, exist_ok=True)
    info = json.dumps({"meta": {str(k): v for k, v in t["meta"].items()}, "gt": t["gt"], "fecha": t["fecha"]})
    tmp = p.parent / (p.name + ".tmp")
    with open(tmp, "wb") as fh:
        np.savez_compressed(fh, gx=t["gx"], gy=t["gy"], g1=t["ids"][1], g2=t["ids"][2],
                            info=np.frombuffer(info.encode("utf-8"), np.uint8))
    os.replace(tmp, p)
    viejas = sorted(p.parent.glob("*.npz"), key=lambda x: x.stat().st_mtime)
    for x in viejas[:-MAX_TOMAS_DISCO]:
        x.unlink(missing_ok=True)
    for x in CACHE_DIR.glob("*.json"):           # copias por cuadrícula del formato anterior (hasta el 27/12/2026)
        x.unlink(missing_ok=True)


def _de_disco(titulo: str) -> dict | None:
    p = _archivo_toma(titulo)
    if not p.exists():
        return None
    try:
        with np.load(p, allow_pickle=False) as z:
            info = json.loads(bytes(z["info"]).decode("utf-8"))
            t = {"meta": {int(k): (v[0], int(v[1])) for k, v in info["meta"].items()}, "gt": info["gt"],
                 "fecha": info["fecha"], "gx": z["gx"], "gy": z["gy"], "ids": {1: z["g1"], 2: z["g2"]}, "mb": 0.0}
        os.utime(p)                       # la más usada queda al final al limpiar
        return t
    except Exception:  # noqa: BLE001  (archivo cortado: se vuelve a leer de la NASA)
        return None


def _toma(toma: dict) -> tuple[dict, bool]:
    """(datos de la toma completa, ¿salió de la copia del servidor?)."""
    tit = toma["titulo"]
    with _cerrojo:
        if tit in _ram:
            _ram.move_to_end(tit)
            return _ram[tit], True
    with _cerrojo_lectura:                # h5py con archivos de Python: una lectura a la vez
        with _cerrojo:
            if tit in _ram:
                return _ram[tit], True
        t = _de_disco(tit)
        copia = t is not None
        if t is None:
            t = _leer_toma(toma["nc"])
            try:
                _guardar_toma(tit, t)
            except OSError:
                pass
        with _cerrojo:
            _ram[tit] = t
            while len(_ram) > TOMAS_RAM:
                _ram.popitem(last=False)
    return t, copia


def _ventana(t: dict, sur: float, oeste: float, norte: float, este: float):
    """Recorte del recuadro en la grilla lat/lon de la NASA: (hay dato, ids por grupo, caja exacta, (x0, y0))."""
    gt = t["gt"]
    ny, nx = t["gx"].shape
    def col(v, a, b):                     # redondeo previo: 9,9999999 / 10,0000001 son el borde 10, no 9 u 11
        return round((v - a) / b, 6)
    x0 = max(0, int(np.floor(col(oeste, gt[0], gt[1]))))
    x1 = min(nx, int(np.ceil(col(este, gt[0], gt[1]))))
    y0 = max(0, int(np.floor(col(norte, gt[3], gt[5]))))
    y1 = min(ny, int(np.ceil(col(sur, gt[3], gt[5]))))
    if x1 <= x0 or y1 <= y0:
        raise ValueError("la toma no cubre esta área")
    gx = t["gx"][y0:y1, x0:x1].astype(np.int32)
    gy = t["gy"][y0:y1, x0:x1].astype(np.int32)
    ok = (gx > 0) & (gy > 0)
    ids = {}
    for g in (1, 2):
        a = t["ids"][g]
        okg = ok & (gy <= a.shape[0]) & (gx <= a.shape[1])
        v = np.zeros(gx.shape, np.int32)
        v[okg] = a[gy[okg] - 1, gx[okg] - 1]
        ids[g] = v
    caja = {"oeste": gt[0] + x0 * gt[1], "este": gt[0] + x1 * gt[1], "norte": gt[3] + y0 * gt[5], "sur": gt[3] + y1 * gt[5]}
    return ok, ids, caja, (x0, y0)


# ------------------------------------------------------------------ polígonos → fracción de cada píxel de 60 m
def _geometria(g):
    """GeoJSON (Polygon, MultiPolygon, Feature, GeometryCollection) → shapely válida, o None."""
    from shapely.geometry import shape
    try:
        geo = shape(g.get("geometry") if g.get("type") == "Feature" else g)
    except Exception:  # noqa: BLE001
        return None
    if geo.is_empty:
        return None
    return geo if geo.is_valid else geo.buffer(0)


def _fraccion(geoms: list, gt: list, x0: int, y0: int, w: int, h: int, sub: int = 4) -> np.ndarray:
    """Parte (0–1) de cada píxel dentro de los polígonos: se prueban `sub`×`sub` puntos por píxel (centros de
    subpíxel, `shapely.contains_xy`), solo dentro del recuadro de cada polígono. Exacto en los bordes: en una
    concesión de 100 ha (~280 píxeles) el borde pesa."""
    import shapely
    dentro = np.zeros((h * sub, w * sub), bool)
    xs = gt[0] + (x0 + (np.arange(w * sub) + 0.5) / sub) * gt[1]
    ys = gt[3] + (y0 + (np.arange(h * sub) + 0.5) / sub) * gt[5]
    for g in geoms:
        geo = _geometria(g) if isinstance(g, dict) else None
        if geo is None:
            continue
        o, s_, e, n = geo.bounds
        cols = np.nonzero((xs >= o) & (xs <= e))[0]
        filas = np.nonzero((ys >= s_) & (ys <= n))[0]
        if not len(cols) or not len(filas):
            continue
        c0, c1, f0, f1 = cols[0], cols[-1] + 1, filas[0], filas[-1] + 1
        X, Y = np.meshgrid(xs[c0:c1], ys[f0:f1])
        shapely.prepare(geo)
        dentro[f0:f1, c0:c1] |= shapely.contains_xy(geo, X, Y)
    return dentro.reshape(h, sub, w, sub).mean(axis=(1, 3)).astype(np.float32)


def _cuenta(cl: np.ndarray, peso: np.ndarray, px_ha: float) -> tuple[list[dict], float]:
    """% y ha de cada clase con el peso de cada píxel (parte dentro del área × hay dato)."""
    tot = float(peso.sum()) or 1e-9
    c = np.bincount(cl.ravel(), weights=peso.ravel(), minlength=len(CLASES) + 1)
    clases = sorted(
        [{"clave": CLASES[k - 1][0], "nombre": CLASES[k - 1][1], "color": "#%02x%02x%02x" % CLASES[k - 1][2],
          "pct": round(100 * float(c[k]) / tot, 2), "ha": round(float(c[k]) * px_ha, 1)}
         for k in range(1, len(CLASES) + 1) if c[k] > 1e-6],
        key=lambda x: (x["clave"] in ("vegetacion", "otros"), -x["pct"]))
    return clases, round(100 * float(c[0]) / tot, 1)


def _clave_pedido(*partes) -> str:
    import hashlib
    return hashlib.sha1(json.dumps(partes, sort_keys=True, default=str).encode()).hexdigest()


def minerales(sur: float, oeste: float, norte: float, este: float, titulo: str | None = None,
              poligono: dict | None = None, zonas: list[dict] | None = None) -> dict:
    """Mapa de minerales EMIT del área: dos capas (grupo 1 hierro/ferromagnesianos y grupo 2 carbonatos/arcillas/
    sulfatos) como PNG en la grilla lat/lon de la NASA + % y ha de cada clase y los espectros más frecuentes.
    - Sin `titulo`: la toma más despejada que cubre ≥ 80 % del recuadro.
    - `poligono` (GeoJSON: concesión, petitorio…): cifras SOLO dentro y la imagen transparente fuera.
    - `zonas` [{unidad, clase, geometria}]: % de cada clase dentro de cada UNIDAD geológica."""
    zonas = [z for z in (zonas or []) if isinstance(z, dict) and z.get("geometria")]
    clave_srv = _clave_pedido("srv", VERSION_CAPAS, titulo, [round(v, 5) for v in (sur, oeste, norte, este)], poligono,
                              [(z.get("unidad"), z.get("clase"), z.get("geometria")) for z in zonas])
    with _cerrojo:
        if clave_srv in _resultados:
            _resultados.move_to_end(clave_srv)
            return _resultados[clave_srv]
    try:
        res = _del_servidor("POST", "/emit/minerales", json={"sur": sur, "oeste": oeste, "norte": norte, "este": este,
                                                             "titulo": titulo, "poligono": poligono, "zonas": zonas})
        with _cerrojo:
            _resultados[clave_srv] = res
            while len(_resultados) > 24:
                _resultados.popitem(last=False)
        return res
    except _SinServidor:
        pass
    _token()
    cob = cobertura(sur, oeste, norte, este)
    tomas = cob.get("tomas") or []
    toma = next((t for t in tomas if t.get("titulo") == titulo), None) if titulo else cob.get("mejor")
    if titulo and not toma:
        raise ValueError("esa toma no está entre las de esta área")
    if not toma or not toma.get("nc"):
        raise ValueError("no hay tomas EMIT sobre esta área")
    clave = _clave_pedido(VERSION_CAPAS, toma["titulo"], [round(v, 5) for v in (sur, oeste, norte, este)], poligono,
                          [(z.get("unidad"), z.get("clase"), z.get("geometria")) for z in zonas])
    with _cerrojo:
        if clave in _resultados:
            _resultados.move_to_end(clave)
            return _resultados[clave]
    t0 = time.time()
    t, copia = _toma(toma)
    ok, ids, caja, (x0, y0) = _ventana(t, sur, oeste, norte, este)
    h, w = ok.shape
    gt = t["gt"]
    lat_c = (sur + norte) / 2
    px_ha = abs(gt[1]) * 111320 * np.cos(np.radians(lat_c)) * abs(gt[5]) * 110574 / 1e4
    if poligono:
        fa = _fraccion([poligono], gt, x0, y0, w, h)
        if fa.sum() <= 0:
            raise ValueError("el polígono no cae dentro de la toma")
    else:
        fa = np.ones((h, w), np.float32)
    peso = fa * ok
    visible = fa >= 0.5
    capas, clases, espectros, cls = {}, {}, {}, {}
    for g in (1, 2):
        v = ids[g]
        maxid = max(int(v.max()), max(t["meta"]) if t["meta"] else 0)
        lut = np.zeros(maxid + 1, np.int16)            # id del espectro → clase (0 = sin detección)
        for i, (nombre, grupo) in t["meta"].items():
            if 0 < i <= maxid:
                lut[i] = _IDX[clase_de(nombre, grupo)]
        cl = lut[np.clip(v, 0, maxid)]
        cls[g] = cl
        rgba = np.zeros(v.shape + (4,), np.uint8)
        for k, (clave_c, _nom, color, _gr) in enumerate(CLASES, 1):
            m = (cl == k) & visible
            if m.any():
                rgba[m, :3] = color
                # la vegetación seca NO se pinta (cubría el satélite: 88 % de la puna en 24l3-SE); solo se cuenta
                rgba[m, 3] = 0 if clave_c == "vegetacion" else 150 if clave_c == "otros" else 235
        capas[f"g{g}"] = _png(rgba)
        clases[f"g{g}"], clases[f"g{g}_sin_deteccion_pct"] = _cuenta(cl, peso, px_ha)
        tot = float(peso.sum()) or 1e-9
        c_ids = np.bincount(v.ravel(), weights=peso.ravel())
        top = [int(i) for i in np.argsort(-c_ids) if i > 0 and c_ids[i] > 1e-6][:10]
        espectros[f"g{g}"] = [{"nombre": t["meta"].get(i, ("?", 0))[0], "clase": CLASES[lut[i] - 1][0] if lut[i] else "",
                               "pct": round(100 * float(c_ids[i]) / tot, 2)} for i in top]
    # minerales POR UNIDAD geológica (las zonas A/B/C de la misma unidad se juntan)
    grupos: dict[str, dict] = {}
    for z in zonas:
        u = str(z.get("unidad") or "Sin nombre")
        gr = grupos.setdefault(u, {"clase": str(z.get("clase") or "C"), "geoms": []})
        gr["clase"] = min(gr["clase"], str(z.get("clase") or "C"))
        gr["geoms"].append(z["geometria"])
    unidades = []
    for u, gr in grupos.items():
        fu = _fraccion(gr["geoms"], gt, x0, y0, w, h) * fa
        wu = fu * ok
        if wu.sum() < 0.5:                 # menos de medio píxel con dato: no se puede decir nada
            continue
        fila = {"unidad": u, "clase": gr["clase"], "ha": round(float(fu.sum()) * px_ha, 1),
                "ha_con_dato": round(float(wu.sum()) * px_ha, 1)}
        for g in (1, 2):
            cs, sin = _cuenta(cls[g], wu, px_ha)
            fila[f"g{g}"] = [c for c in cs if c["pct"] >= 0.1][:8]
            fila[f"g{g}_sin_deteccion_pct"] = sin
        unidades.append(fila)
    unidades.sort(key=lambda x: -x["ha"])
    n_area = float(fa.sum())
    res = {
        "titulo": toma["titulo"], "fecha_utc": toma["fecha_utc"], "nubes_escena": toma["nubes"],
        "cubre_pct": round(100 * float(peso.sum()) / max(n_area, 1e-9), 1),
        "bbox": [caja["sur"], caja["oeste"], caja["norte"], caja["este"]],
        "area": "poligono" if poligono else "recuadro", "ha_area": round(n_area * px_ha, 1),
        "capas": capas, "clases": clases, "espectros": espectros, "unidades": unidades[:20],
        "pixel_m": 60, "pixel_ha": round(float(px_ha), 3),
        "mb_leidos": 0.0 if copia else t["mb"], "desde_copia": copia, "segundos": round(time.time() - t0, 1),
        "nota": ("Identificación espectral de EMIT (NASA, Tetracorder): el mineral DOMINANTE de cada píxel de 60 m en "
                 "superficie (no en profundidad), en dos grupos independientes. Confiables: calcita, dolomita, clorita, "
                 "vermiculita, hematita, goethita, yeso, caolinita, illita/moscovita y montmorillonita; el resto "
                 "(piroxeno, olivino, anfíbol, biotita, epidota, talco…) con menos confianza. El cuarzo no tiene "
                 "absorciones en este rango: EMIT no lo ve. Vegetación y nubes tapan la señal."),
    }
    with _cerrojo:
        _resultados[clave] = res
        while len(_resultados) > 24:
            _resultados.popitem(last=False)
    return res
