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
   su grupo). Resultado en caché (memoria + backend/cache_emit/, gitignore): una toma no cambia.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import threading
import time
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
VERSION_CAPAS = 2                          # subir si cambian colores o clases (invalida la caché de disco)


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
    return {"con_cuenta": vence > datetime.now(timezone.utc), "token_vence": vence.strftime("%Y-%m-%d"),
            "token_vencido": vence <= datetime.now(timezone.utc)}


def _token() -> str:
    inf = token_info()
    if not os.environ.get("EARTHDATA_TOKEN"):
        raise SinCuenta("Falta la cuenta de Earthdata en el servidor (variable EARTHDATA_TOKEN).")
    if inf.get("token_vencido"):
        raise SinCuenta(f"El token de Earthdata venció el {inf['token_vence']}: genera uno nuevo en "
                        "urs.earthdata.nasa.gov (Generate Token) y reemplázalo en el servidor.")
    return os.environ["EARTHDATA_TOKEN"].strip()


def cobertura(sur: float, oeste: float, norte: float, este: float) -> dict:
    """Tomas EMIT L2B de minerales sobre el recuadro, de la más despejada a la más nublada (y la más reciente)."""
    clave = tuple(round(v, 4) for v in (sur, oeste, norte, este))
    with _cerrojo:
        c = _cache.get(clave)
        if c and time.time() - c[0] < DURA:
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
    return {**res, **token_info()}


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
        r = self.ses.get(url, headers={"Authorization": f"Bearer {token}", "Range": "bytes=0-1023"}, timeout=60)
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
            self.bloques[i] = r.content
            self.leidos += len(r.content)
        return self.bloques[i]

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


def _leer(url: str, sur: float, oeste: float, norte: float, este: float) -> dict:
    import h5py
    f = _Remoto(url, _token())
    try:
        with h5py.File(f, "r") as h:
            md = h["mineral_metadata"]
            dec = [x.decode() if isinstance(x, bytes) else str(x) for x in md["name"][:]]
            meta = {int(i): (n, int(g)) for i, n, g in zip(md["index"][:], dec, md["group"][:])}
            gt = [float(v) for v in h.attrs["geotransform"]]
            ny, nx = h["location/glt_x"].shape
            x0 = max(0, int(np.floor((oeste - gt[0]) / gt[1])))
            x1 = min(nx, int(np.ceil((este - gt[0]) / gt[1])))
            y0 = max(0, int(np.floor((norte - gt[3]) / gt[5])))
            y1 = min(ny, int(np.ceil((sur - gt[3]) / gt[5])))
            if x1 <= x0 or y1 <= y0:
                raise ValueError("la toma no cubre la cuadrícula")
            gx = h["location/glt_x"][y0:y1, x0:x1]
            gy = h["location/glt_y"][y0:y1, x0:x1]
            ok = (gx > 0) & (gy > 0)
            ids, bds = {}, {}
            for g in (1, 2):
                a = h[f"group_{g}_mineral_id"][:]
                bd = h[f"group_{g}_band_depth"][:]
                v = np.zeros(gx.shape, np.int32)
                d = np.zeros(gx.shape, np.float32)
                v[ok] = a[gy[ok] - 1, gx[ok] - 1]
                d[ok] = bd[gy[ok] - 1, gx[ok] - 1]
                v[(d < 0) | ~np.isfinite(d)] = 0
                ids[g], bds[g] = v, d
            fecha = h.attrs.get("time_coverage_start")
    finally:
        f.close()
    caja = {"oeste": gt[0] + x0 * gt[1], "este": gt[0] + x1 * gt[1], "norte": gt[3] + y0 * gt[5], "sur": gt[3] + y1 * gt[5]}
    return {"meta": meta, "ok": ok, "ids": ids, "bd": bds, "caja": caja, "mb": round(f.leidos / 1e6, 1),
            "fecha": fecha.decode() if isinstance(fecha, bytes) else str(fecha or "")}


def minerales(sur: float, oeste: float, norte: float, este: float, titulo: str | None = None) -> dict:
    """Mapa de minerales EMIT del recuadro (una cuadrícula 1:25 000): dos capas (grupo 1 hierro/ferromagnesianos y
    grupo 2 carbonatos/arcillas/sulfatos) como PNG en la grilla lat/lon de la NASA + % de cada clase y los espectros
    más frecuentes. Sin `titulo`, la toma más despejada que cubre ≥ 80 % del recuadro."""
    _token()
    cob = cobertura(sur, oeste, norte, este)
    tomas = cob.get("tomas") or []
    toma = next((t for t in tomas if t.get("titulo") == titulo), None) if titulo else cob.get("mejor")
    if titulo and not toma:
        raise ValueError("esa toma no está entre las de esta cuadrícula")
    if not toma or not toma.get("nc"):
        raise ValueError("no hay tomas EMIT sobre esta cuadrícula")
    clave = f"v{VERSION_CAPAS}|{toma['titulo']}|" + "|".join(f"{v:.4f}" for v in (sur, oeste, norte, este))
    archivo = CACHE_DIR / (re.sub(r"[^A-Za-z0-9_.-]", "_", clave) + ".json")
    with _cerrojo:
        if clave in _cache:
            return _cache[clave]
    if archivo.exists():
        try:
            res = json.loads(archivo.read_text(encoding="utf-8"))
            with _cerrojo:
                _cache[clave] = res
            return res
        except ValueError:
            pass
    t0 = time.time()
    with _cerrojo_lectura:
        d = _leer(toma["nc"], sur, oeste, norte, este)
    ok = d["ok"]
    n_ok = int(ok.sum())
    capas, clases, espectros = {}, {}, {}
    for g in (1, 2):
        v = d["ids"][g]
        # tabla id → clase (0 = sin detección)
        maxid = max(int(v.max()), max(d["meta"]) if d["meta"] else 0)
        lut = np.zeros(maxid + 1, np.int16)
        for i, (nombre, grupo) in d["meta"].items():
            if i <= maxid:
                lut[i] = _IDX[clase_de(nombre, grupo)]
        lut[0] = 0
        cl = lut[v]
        rgba = np.zeros(v.shape + (4,), np.uint8)
        for k, (clave_c, _nom, color, _gr) in enumerate(CLASES, 1):
            m = cl == k
            if m.any():
                rgba[m, :3] = color
                # la vegetación seca NO se pinta (cubría el satélite: 88 % de la puna en 24l3-SE); solo se cuenta
                rgba[m, 3] = 0 if clave_c == "vegetacion" else 150 if clave_c == "otros" else 235
        capas[f"g{g}"] = _png(rgba)
        tot = max(n_ok, 1)
        cuenta = np.bincount(cl[ok].ravel(), minlength=len(CLASES) + 1)
        clases[f"g{g}"] = sorted(
            [{"clave": CLASES[k - 1][0], "nombre": CLASES[k - 1][1], "color": "#%02x%02x%02x" % CLASES[k - 1][2],
              "pct": round(100 * int(cuenta[k]) / tot, 2), "ha": round(int(cuenta[k]) * 0.36, 1)}
             for k in range(1, len(CLASES) + 1) if cuenta[k] > 0],
            key=lambda c: (c["clave"] in ("vegetacion", "otros"), -c["pct"]))
        sin = round(100 * int(cuenta[0]) / tot, 1)
        ids, n = np.unique(v[ok & (v > 0)], return_counts=True)
        espectros[f"g{g}"] = [{"nombre": d["meta"].get(int(i), ("?", 0))[0], "clase": CLASES[lut[int(i)] - 1][0] if lut[int(i)] else "",
                               "pct": round(100 * int(c) / tot, 2)} for i, c in sorted(zip(ids, n), key=lambda x: -x[1])[:10]]
        clases[f"g{g}_sin_deteccion_pct"] = sin
    c = d["caja"]
    res = {
        "titulo": toma["titulo"], "fecha_utc": toma["fecha_utc"], "nubes_escena": toma["nubes"],
        "cubre_pct": round(100 * n_ok / ok.size, 1),
        "bbox": [c["sur"], c["oeste"], c["norte"], c["este"]],
        "capas": capas, "clases": clases, "espectros": espectros,
        "pixel_m": 60, "mb_leidos": d["mb"], "segundos": round(time.time() - t0, 1),
        "nota": ("Identificación espectral de EMIT (NASA, Tetracorder): el mineral DOMINANTE de cada píxel de 60 m en "
                 "superficie (no en profundidad), en dos grupos independientes. Confiables: calcita, dolomita, clorita, "
                 "vermiculita, hematita, goethita, yeso, caolinita, illita/moscovita y montmorillonita; el resto "
                 "(piroxeno, olivino, anfíbol, biotita, epidota, talco…) con menos confianza. El cuarzo no tiene "
                 "absorciones en este rango: EMIT no lo ve. Vegetación y nubes tapan la señal."),
    }
    CACHE_DIR.mkdir(exist_ok=True)
    archivo.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    with _cerrojo:
        _cache[clave] = res
    return res
