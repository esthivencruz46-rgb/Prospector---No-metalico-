"""EMIT de la NASA (26/12/2026, pedido del usuario: «minerales con EMIT, para dolomita y caliza»).

EMIT (Earth Surface Mineral Dust Source Investigation, espectrómetro de 285 bandas en la Estación Espacial) publica el
producto L2B «Estimated Mineral Identification» a 60 m: por píxel, el mineral identificado (Tetracorder) y la
profundidad de su banda de absorción; entre los diez minerales objetivo están CALCITA y DOLOMITA (además de yeso,
caolinita, illita/moscovita, montmorillonita, clorita, vermiculita, goethita y hematita).

Aquí solo se consulta el CATÁLOGO público de la NASA (CMR, sin cuenta): qué tomas hay sobre un recuadro, su fecha y
nubosidad, la vista previa pública (PNG) y el enlace a Earthdata Search. Bajar el NetCDF (~120 MB por toma) y dibujar
la calcita/dolomita por píxel necesita una cuenta GRATUITA de Earthdata (urs.earthdata.nasa.gov) del usuario: pendiente.
"""
from __future__ import annotations

import threading
import time

import requests

CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
COLECCION = "C4079846859-LPCLOUD"          # EMITL2BMIN versión 002 (la 001 repite las mismas tomas)
_cache: dict = {}
_cerrojo = threading.Lock()
DURA = 24 * 3600


def _enlaces(x: dict) -> dict:
    out = {}
    for l in x.get("links") or []:
        h = l.get("href") or ""
        if h.startswith("https://") and h.endswith(".png") and "lp-prod-public" in h:
            out["vista_previa"] = h
        elif h.startswith("https://") and h.endswith(".nc") and "MINUNCERT" not in h:
            out["nc"] = h
    return out


def cobertura(sur: float, oeste: float, norte: float, este: float) -> dict:
    """Tomas EMIT L2B de minerales sobre el recuadro, de la más despejada a la más nublada (y la más reciente)."""
    clave = tuple(round(v, 4) for v in (sur, oeste, norte, este))
    with _cerrojo:
        c = _cache.get(clave)
        if c and time.time() - c[0] < DURA:
            return c[1]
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
                          "mb": round(float(x.get("granule_size") or 0)), **_enlaces(x)})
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
    despejadas = sorted((t for t in unicas if t["nubes"] is not None), key=lambda t: (t["nubes"], t["fecha_utc"]))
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
    return res
